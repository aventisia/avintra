"""The turn's system prompt is built from the request, never from stored messages."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from app.features.langgraph.graphs.message_builder import build_messages
from app.features.langgraph.nodes.model_node import create_model_node
from app.features.langgraph.schemas.graph_state import ChatState
from app.features.langgraph.services import chat_service as chat_service_module
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest

CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"
USER = SimpleNamespace(access_token="jwt", env_type=None, tenant_id=None, space_id=None)
MODEL_CALLS: list[list] = []


class _RecordingModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "recording"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        MODEL_CALLS.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages)


def _graph_input(prompt, text):
    return {
        "messages": [HumanMessage(content=text)],
        "system_prompt": prompt,
        "metadata": {},
    }


def test_two_real_turns_send_one_current_prompt_each():
    MODEL_CALLS.clear()
    builder = StateGraph(ChatState)
    builder.add_node("model", create_model_node(_RecordingModel(), stream=False))
    builder.add_edge(START, "model")
    builder.add_edge("model", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": CONVERSATION_ID}}

    asyncio.run(graph.ainvoke(_graph_input("prompt A", "hi"), config))
    asyncio.run(graph.ainvoke(_graph_input("prompt B", "again"), config))

    first, second = MODEL_CALLS
    assert [message.type for message in first] == ["system", "human"]
    assert first[0].content == "prompt A"
    assert [message.type for message in second] == ["system", "human", "ai", "human"]
    assert second[0].content == "prompt B"


def _pause(state):
    interrupt("approval")
    return {}


def test_resume_keeps_the_paused_prompt_then_a_new_turn_replaces_it():
    MODEL_CALLS.clear()
    builder = StateGraph(ChatState)
    builder.add_node("before", create_model_node(_RecordingModel(), stream=False))
    builder.add_node("pause", _pause)
    builder.add_node("after", create_model_node(_RecordingModel(), stream=False))
    builder.add_edge(START, "before")
    builder.add_edge("before", "pause")
    builder.add_edge("pause", "after")
    builder.add_edge("after", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": CONVERSATION_ID}}

    asyncio.run(graph.ainvoke(_graph_input("prompt A", "hi"), config))
    asyncio.run(
        graph.ainvoke(
            Command(resume="approve", update={"metadata": {"request": None}}),
            config,
        )
    )

    assert len(MODEL_CALLS) == 2
    for call in MODEL_CALLS:
        assert [message.type for message in call].count("system") == 1
        assert call[0].content == "prompt A"

    asyncio.run(graph.ainvoke(_graph_input("prompt B", "next"), config))

    assert len(MODEL_CALLS) == 3
    assert MODEL_CALLS[2][0].content == "prompt B"
    assert [message.type for message in MODEL_CALLS[2]].count("system") == 1


class _HistoryService:
    def __init__(self, history):
        self.history = history

    def build_request_messages(self, request):
        messages = build_messages(request)
        for message in messages:
            message.id = str(uuid4())
        return messages

    async def load_history(self, db_session, conversation_id):
        return list(self.history)

    def extract_persisted_ids(self, messages):
        return {message.id for message in messages}


class _EmptyGraph:
    async def aget_state(self, _config):
        return SimpleNamespace(values={"messages": []})

    async def astream_events(self, *_args, **_kwargs):
        return
        yield


def _request(prompt, text):
    return LLMRequest(
        provider="openai",
        model="gpt-test",
        input=[{"role": "system", "content": prompt}, {"role": "user", "content": text}],
        conversation_id=CONVERSATION_ID,
        action="LandingChat",
        is_temp_chat=False,
    )


def _prepare_input(request, history=None):
    service = ChatService(ToolRegistry(), SkillRegistry(), _HistoryService(history or []))
    return asyncio.run(
        service._prepare_input(
            request=request,
            graph=_EmptyGraph(),
            config=service._thread_config(CONVERSATION_ID),
            db_session=object(),
        )
    )


def test_prompt_edit_replaces_the_turn_prompt():
    first = _prepare_input(_request("prompt A", "hi"))
    second = _prepare_input(_request("prompt B", "again"))

    assert first[3] == "prompt A"
    assert second[3] == "prompt B"
    assert not any(isinstance(message, SystemMessage) for message in second[0])


def test_restart_drops_stored_system_prompts_and_keeps_the_current_one():
    messages, _, _, system_prompt = _prepare_input(
        _request("current instructions", "third"),
        history=[
            HumanMessage(content="hi"),
            AIMessage(content="hello"),
            SystemMessage(content="legacy instructions"),
        ],
    )

    assert system_prompt == "current instructions"
    assert [message.type for message in messages] == ["human", "ai", "human"]


def test_voice_persona_and_introduction_join_the_single_prompt():
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hello",
        conversation_id=CONVERSATION_ID,
        is_voice_agent=True,
        voice_system_prompt="Goal:\nHelp the caller.",
        introduction_text="Hello, how can I help?",
    )

    messages, _, _, system_prompt = _prepare_input(request)

    assert system_prompt is not None
    assert "Goal:\nHelp the caller." in system_prompt
    assert "Hello, how can I help?" in system_prompt
    assert not any(isinstance(message, SystemMessage) for message in messages)


def _collect(service, request, **kwargs):
    async def collect():
        return [chunk async for chunk in service._stream_normalized_impl(request, USER, None, **kwargs)]

    with (
        patch.object(service, "_create_final_response", return_value=SimpleNamespace(output="done")),
        patch.object(chat_service_module, "pending_approval_tool_calls", return_value=[]),
    ):
        return asyncio.run(collect())


def test_normal_turn_seeds_the_single_system_prompt():
    seen = {}
    graph = _EmptyGraph()

    async def capture(graph_input, *_args, **_kwargs):
        seen["input"] = graph_input
        return
        yield

    graph.astream_events = capture
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        conversation_id=CONVERSATION_ID,
        action="LandingChat",
        is_temp_chat=True,
    )

    with (
        patch.object(service, "_graph", return_value=graph),
        patch.object(
            service,
            "_prepare_input",
            AsyncMock(return_value=([HumanMessage(content="hi")], [HumanMessage(content="hi")], set(), "prompt")),
        ),
    ):
        _collect(service, request)

    assert seen["input"]["system_prompt"] == "prompt"


def test_resume_keeps_the_paused_system_prompt():
    seen = {}
    graph = _EmptyGraph()

    async def capture(graph_input, *_args, **_kwargs):
        seen["input"] = graph_input
        return
        yield

    graph.astream_events = capture
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        conversation_id=CONVERSATION_ID,
        action="LandingChat",
    )

    with patch.object(service, "_graph_for_conversation", return_value=graph):
        _collect(service, request, resume_decisions={"call-1": "approve"})

    assert isinstance(seen["input"], Command)
    assert "system_prompt" not in (seen["input"].update or {})
