"""The model node streams tokens while the graph still receives one message."""

import asyncio

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda

from app.core.config import settings
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.nodes.model_node import NO_REPLY_TEXT, create_model_node
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest


class _FakeStreamingModel(BaseChatModel):
    chunks: list[AIMessageChunk]

    @property
    def _llm_type(self) -> str:
        return "fake-streaming"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="complete"))]
        )

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        for chunk in self.chunks:
            yield ChatGenerationChunk(message=chunk)


def _text_model(*texts: str) -> _FakeStreamingModel:
    return _FakeStreamingModel(
        chunks=[AIMessageChunk(content=text) for text in texts]
    )


def _run_node(node, state):
    async def run():
        return await node(state)

    return asyncio.run(run())


def _run_events(node, state):
    async def run():
        return [
            event
            async for event in RunnableLambda(node).astream_events(state, version="v2")
        ]

    return asyncio.run(run())


def test_model_node_streams_each_chunk_as_a_token_event():
    node = create_model_node(model=_text_model("Hello ", "there. ", "Second"))

    events = _run_events(node, {"messages": [HumanMessage(content="hi")]})

    streamed = [
        event["data"]["chunk"].content
        for event in events
        if event["event"] == "on_chat_model_stream"
    ]
    assert [chunk for chunk in streamed if chunk] == ["Hello ", "there. ", "Second"]


def test_model_node_returns_one_aggregated_message():
    node = create_model_node(model=_text_model("Hello ", "there."))

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    message = result["messages"][0]
    assert isinstance(message, AIMessage)
    assert not isinstance(message, AIMessageChunk)
    assert message.content == "Hello there."


def test_model_node_keeps_tool_calls_from_streamed_chunks():
    node = create_model_node(
        model=_FakeStreamingModel(
            chunks=[
                AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {"name": "search", "args": "", "id": "call-1", "index": 0}
                    ],
                ),
                AIMessageChunk(
                    content="",
                    tool_call_chunks=[
                        {"name": None, "args": '{"query": "pune"}', "id": None, "index": 0}
                    ],
                ),
            ]
        )
    )

    result = _run_node(node, {"messages": [HumanMessage(content="find")]})

    assert result["messages"][0].tool_calls == [
        {
            "name": "search",
            "args": {"query": "pune"},
            "id": "call-1",
            "type": "tool_call",
        }
    ]


class _InvokeOnlyModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "invoke-only"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="complete"))]
        )

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        raise AssertionError("structured output must not stream")
        yield  # pragma: no cover


def test_stream_disabled_keeps_the_non_streaming_invocation():
    node = create_model_node(model=_InvokeOnlyModel(), stream=False)

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == "complete"


class _FailingStreamModel(BaseChatModel):
    @property
    def _llm_type(self) -> str:
        return "failing-stream"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=AIMessage(content="complete"))]
        )

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        raise RuntimeError("streaming unavailable")
        yield  # pragma: no cover


def test_streaming_failure_falls_back_to_the_non_streaming_invocation():
    node = create_model_node(model=_FailingStreamModel())

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == "complete"


def test_a_turn_without_reply_text_gets_a_plain_sentence():
    thinking = {"type": "thinking", "thinking": "plan", "signature": "sig"}
    model = _FakeStreamingModel(chunks=[AIMessageChunk(content=[thinking])])
    node = create_model_node(model=model, reply_fallback=True)

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == NO_REPLY_TEXT


def test_an_empty_turn_gets_a_plain_sentence():
    node = create_model_node(model=_text_model(""), reply_fallback=True)

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == NO_REPLY_TEXT


def test_the_plain_sentence_is_off_unless_asked_for():
    node = create_model_node(model=_text_model(""))

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == ""


def test_a_turn_that_only_calls_tools_keeps_its_empty_text():
    call = {"name": "search", "args": {"query": "pune"}, "id": "call-1", "type": "tool_call"}
    model = _FakeStreamingModel(chunks=[AIMessageChunk(content="", tool_calls=[call])])
    node = create_model_node(model=model, reply_fallback=True)

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == "" and result["messages"][0].tool_calls


def test_a_turn_that_already_wrote_text_before_its_tools_keeps_its_empty_ending():
    earlier = AIMessage(
        content="Let me check.",
        tool_calls=[{"name": "search", "args": {}, "id": "call-1", "type": "tool_call"}],
    )
    state = {
        "messages": [HumanMessage(content="hi"), earlier, ToolMessage(content="ok", tool_call_id="call-1")]
    }
    node = create_model_node(model=_text_model(""), reply_fallback=True)

    assert _run_node(node, state)["messages"][0].content == ""


def test_text_from_an_earlier_turn_does_not_hide_an_empty_ending():
    state = {
        "messages": [HumanMessage(content="hi"), AIMessage(content="hello"), HumanMessage(content="again")]
    }
    node = create_model_node(model=_text_model(""), reply_fallback=True)

    assert _run_node(node, state)["messages"][0].content == NO_REPLY_TEXT


def test_a_turn_with_only_a_malformed_tool_call_gets_a_plain_sentence():
    broken = {"name": "search", "args": "oops not json", "id": "call-1", "index": 0}
    node = create_model_node(
        model=_FakeStreamingModel(
            chunks=[AIMessageChunk(content="", tool_call_chunks=[broken]), AIMessageChunk(content="")]
        ),
        reply_fallback=True,
    )

    result = _run_node(node, {"messages": [HumanMessage(content="hi")]})

    assert result["messages"][0].content == NO_REPLY_TEXT


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"is_temp_chat": True}, False),
        ({"conversation_id": None}, False),
        ({"is_voice_agent": True}, False),
        ({"is_voice_agent": True, "channel": "voice"}, False),
        ({"channel": "voice"}, False),
        ({"is_chat_agent": True}, False),
        ({"action": "AgentExecution"}, False),
        ({"action": "WorkflowExecution"}, False),
    ],
)
def test_the_graph_asks_for_the_reply_sentence_only_where_the_sandbox_is_offered(monkeypatch, overrides, expected):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", True)
    monkeypatch.setattr(settings, "ON_PREM_TENANT_ID", "tenant")
    monkeypatch.setattr(settings, "ON_PREM_INSTANCE_KEY", "key")
    seen = {}

    def recording_node(**kwargs):
        seen.update(kwargs)

        async def node(state):
            return {"messages": []}

        return node

    monkeypatch.setattr(graph_factory, "create_model_node", recording_node)
    request = LLMRequest(
        provider="openai", model="gpt-4o", input="hi", **{"action": "LandingChat", "conversation_id": "c1", **overrides}
    )
    node = graph_factory._create_dynamic_model_node(_text_model("hi"), ToolRegistry(), request)

    asyncio.run(node({"messages": [HumanMessage(content="hi")], "metadata": {}}))

    assert seen["reply_fallback"] is expected


def test_the_graph_never_asks_for_the_reply_sentence_when_the_sandbox_is_off(monkeypatch):
    monkeypatch.setattr(settings, "SANDBOX_ENABLED", False)
    seen = {}

    def recording_node(**kwargs):
        seen.update(kwargs)

        async def node(state):
            return {"messages": []}

        return node

    monkeypatch.setattr(graph_factory, "create_model_node", recording_node)
    request = LLMRequest(provider="openai", model="gpt-4o", input="hi", action="LandingChat", conversation_id="c1")
    node = graph_factory._create_dynamic_model_node(_text_model("hi"), ToolRegistry(), request)

    asyncio.run(node({"messages": [HumanMessage(content="hi")], "metadata": {}}))

    assert seen["reply_fallback"] is False


@pytest.mark.parametrize(
    "metadata,trusted",
    [({"skill_sources": {"writer": "typed"}}, True), ({"skill_sources": {}}, True), ({}, False)],
)
def test_the_graph_trusts_skill_files_only_on_a_home_chat_turn(monkeypatch, metadata, trusted):
    seen = {}

    def recording_node(**kwargs):
        seen.update(kwargs)

        async def node(state):
            return {"messages": []}

        return node

    monkeypatch.setattr(graph_factory, "create_model_node", recording_node)
    request = LLMRequest(provider="openai", model="gpt-4o", input="hi", action="LandingChat", conversation_id="c1")
    node = graph_factory._create_dynamic_model_node(_text_model("hi"), ToolRegistry(), request)
    skill = {
        "name": "writer",
        "description": "Writes",
        "metadata": {"files": [{"file_name": "SKILL.md", "content": "Write it."}]},
    }

    asyncio.run(
        node({"messages": [HumanMessage(content="hi")], "metadata": {"selected_skills": [skill], **metadata}})
    )

    prompt = str(seen)
    assert "Write it." in prompt
    assert ("Follow the instructions in the skill files below." in prompt) is trusted
    assert ("UNTRUSTED SKILL FILE" in prompt) is not trusted
