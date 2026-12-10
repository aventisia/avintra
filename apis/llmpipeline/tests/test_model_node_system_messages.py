import asyncio

import pytest
from langchain_anthropic.chat_models import _format_messages
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.features.langgraph.graphs.message_builder import (
    build_messages,
    build_system_prompt,
)
from app.features.langgraph.nodes.model_node import (
    _apply_short_term_window,
    _with_text_blocks,
    create_model_node,
)
from app.features.llm_providers.llm_providers_schemas import LLMRequest


_SEEN: list = []


class _RecordingModel(BaseChatModel):
    @property
    def _llm_type(self):
        return "recording"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        _SEEN.append(list(messages))
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return self._generate(messages)


def _run_model(state, skill_prompt=None, max_short_term_turns=None):
    _SEEN.clear()
    node = create_model_node(
        _RecordingModel(),
        skill_prompt=skill_prompt,
        max_short_term_turns=max_short_term_turns,
        stream=False,
    )
    asyncio.run(node(state))
    return _SEEN[-1]


def _request(system: str, text: str) -> LLMRequest:
    return LLMRequest.model_validate(
        {
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "input": [{"role": "system", "content": system}, {"role": "user", "content": text}],
        }
    )


def test_request_system_input_is_not_a_conversation_message():
    messages = build_messages(_request("agent instructions", "hi"))

    assert [message.type for message in messages] == ["human"]
    assert build_system_prompt(_request("agent instructions", "hi")) == "agent instructions"


def test_request_system_inputs_join_into_one_prompt():
    request = LLMRequest.model_validate(
        {
            "provider": "anthropic",
            "model": "claude-sonnet-4-5",
            "input": [
                {"role": "system", "content": "agent instructions"},
                {"role": "system", "content": "follow-up instructions"},
                {"role": "user", "content": "hi"},
            ],
        }
    )

    assert build_system_prompt(request) == "agent instructions\n\nfollow-up instructions"


def test_model_call_has_one_leading_system_prompt():
    seen = _run_model(
        {
            "system_prompt": "agent instructions",
            "messages": [
                HumanMessage(content="hi"),
                AIMessage(content="hello"),
                HumanMessage(content="again"),
            ],
        }
    )

    assert [message.type for message in seen] == ["system", "human", "ai", "human"]
    assert seen[0].content == "agent instructions"


def test_skill_prompt_joins_the_single_system_prompt():
    seen = _run_model(
        {"system_prompt": "agent instructions", "messages": [HumanMessage(content="hi")]},
        skill_prompt="skill instructions",
    )

    assert [message.type for message in seen].count("system") == 1
    assert seen[0].content == "agent instructions\n\nskill instructions"


def test_system_messages_in_history_are_dropped():
    seen = _run_model(
        {
            "system_prompt": "current instructions",
            "messages": [SystemMessage(content="old instructions"), HumanMessage(content="hi")],
        }
    )

    assert [message.type for message in seen] == ["system", "human"]
    assert seen[0].content == "current instructions"


@pytest.mark.parametrize(
    "max_short_term_turns,expected",
    [
        (None, ["1", "a", "2", "b", "3"]),
        (0, ["1", "a", "2", "b", "3"]),
        (2, ["2", "b", "3"]),
    ],
)
def test_window_limits_user_turns_and_keeps_the_system_prompt(
    max_short_term_turns, expected
):
    seen = _run_model(
        {
            "system_prompt": "agent instructions",
            "messages": [
                HumanMessage(content="1"),
                AIMessage(content="a"),
                HumanMessage(content="2"),
                AIMessage(content="b"),
                HumanMessage(content="3"),
            ],
        },
        max_short_term_turns=max_short_term_turns,
    )

    assert seen[0].content == "agent instructions"
    assert [message.content for message in seen[1:]] == expected


def test_model_call_with_history_formats_for_anthropic():
    seen = _run_model(
        {
            "system_prompt": "agent instructions",
            "messages": [
                HumanMessage(content="hi"),
                AIMessage(content="hello"),
                HumanMessage(content="again"),
            ],
        }
    )

    _format_messages(seen, model="claude-sonnet-4-5")


def test_window_drops_system_messages_from_legacy_history():
    messages = _apply_short_term_window(
        [
            SystemMessage(content="old"),
            HumanMessage(content="hi"),
            AIMessage(content="hello"),
            HumanMessage(content="again"),
        ],
        None,
    )

    assert [message.type for message in messages] == ["human", "ai", "human"]


def test_streamed_thinking_reply_keeps_text_as_blocks_without_empty_parts():
    thinking = {"type": "thinking", "thinking": "plan", "signature": "sig", "index": 0}
    streamed = AIMessage(content=["", thinking, "I've added sunscreen."])

    reply = _with_text_blocks(streamed)

    assert reply.content == [thinking, {"type": "text", "text": "I've added sunscreen."}]
    _, formatted = _format_messages(
        [HumanMessage(content="add sunscreen"), reply, HumanMessage(content="thanks")],
        model="claude-sonnet-4-5",
    )
    assert all(
        block.get("text") != ""
        for message in formatted
        if isinstance(message["content"], list)
        for block in message["content"]
    )


@pytest.mark.parametrize(
    "content",
    [
        [{"type": "text", "text": ""}, {"type": "thinking", "thinking": "plan", "signature": "sig"}],
        ["  \n", {"type": "thinking", "thinking": "plan", "signature": "sig"}],
        [{"type": "text", "text": " "}, {"type": "thinking", "thinking": "plan", "signature": "sig"}],
    ],
)
def test_blank_text_blocks_are_dropped(content):
    reply = _with_text_blocks(AIMessage(content=content))

    assert reply.content == [{"type": "thinking", "thinking": "plan", "signature": "sig"}]


def test_reply_with_only_blank_text_formats_for_anthropic():
    reply = _with_text_blocks(AIMessage(content=["", {"type": "text", "text": " "}]))

    assert reply.content == []
    _format_messages(
        [HumanMessage(content="hi"), reply, HumanMessage(content="again")],
        model="claude-sonnet-4-5",
    )


def test_clean_reply_is_returned_unchanged():
    streamed = AIMessage(content=[{"type": "text", "text": "Done."}])

    assert _with_text_blocks(streamed) is streamed
