"""The model node streams tokens while the graph still receives one message."""

import asyncio

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.runnables import RunnableLambda

from app.features.langgraph.nodes.model_node import create_model_node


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
