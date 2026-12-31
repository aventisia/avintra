import asyncio
import uuid
from types import SimpleNamespace

from langchain_core.messages import AIMessage, ToolMessage

from app.features.langgraph.checkpoint.persistence import _message_metadata, load_messages


class _Session:
    def __init__(self, records):
        self._records = records

    async def execute(self, _statement):
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: self._records))


def test_assistant_row_with_null_tool_calls_loads():
    record = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="Mango",
        message_metadata={"message_id": "a1", "tool_calls": None},
    )
    messages = asyncio.run(load_messages(_Session([record]), str(uuid.uuid4())))
    assert isinstance(messages[0], AIMessage) and messages[0].tool_calls == []


def test_assistant_row_with_legacy_empty_usage_metadata_loads():
    record = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="Hi there",
        message_metadata={"message_id": "a1", "usage_metadata": {}},
    )
    messages = asyncio.run(load_messages(_Session([record]), str(uuid.uuid4())))
    assert isinstance(messages[0], AIMessage) and messages[0].usage_metadata is None


def test_assistant_row_keeps_its_stored_usage_metadata():
    usage = {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}
    record = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="Hi there",
        message_metadata={"message_id": "a1", "usage_metadata": usage},
    )
    messages = asyncio.run(load_messages(_Session([record]), str(uuid.uuid4())))
    assert messages[0].usage_metadata == usage


def test_message_without_usage_is_stored_without_usage_metadata():
    assert "usage_metadata" not in _message_metadata(AIMessage(content="Welcome"))


def test_message_with_usage_is_stored_with_usage_metadata():
    usage = {"input_tokens": 4, "output_tokens": 2, "total_tokens": 6}

    assert _message_metadata(AIMessage(content="Hi", usage_metadata=usage))[
        "usage_metadata"
    ] == usage


def test_failed_tool_message_status_is_stored():
    message = ToolMessage(
        content="duration_seconds must be positive",
        tool_call_id="call-1",
        name="hold_call",
        status="error",
    )

    assert _message_metadata(message)["status"] == "error"


def test_default_tool_message_status_is_stored():
    message = ToolMessage(content="ok", tool_call_id="call-1", name="hold_call")

    assert _message_metadata(message)["status"] == "success"


def test_load_messages_skips_internal_carrier_but_keeps_annotations():
    carrier = SimpleNamespace(
        id=uuid.uuid4(),
        role="system",
        content="",
        message_metadata={"voice_history": {"internal": True, "kind": "session"}},
    )
    annotated = SimpleNamespace(
        id=uuid.uuid4(),
        role="assistant",
        content="Half an answer",
        message_metadata={
            "message_id": "a1",
            "voice_history": {"kind": "annotations", "interrupted": True},
        },
    )
    tool_row = SimpleNamespace(
        id=uuid.uuid4(),
        role="tool",
        content="demo-result",
        message_metadata={
            "message_id": "t1",
            "tool_call_id": "call-1",
            "name": "demo_lookup",
            "voice_history": {"kind": "annotations", "toolArgs": {"q": "hi"}},
        },
    )
    messages = asyncio.run(
        load_messages(_Session([carrier, annotated, tool_row]), str(uuid.uuid4()))
    )

    assert len(messages) == 2
    assert messages[0].content == "Half an answer"
    assert messages[1].content == "demo-result"


def test_load_messages_skips_human_leg_rows_but_keeps_prompt_messages():
    human_leg = SimpleNamespace(
        id=uuid.uuid4(),
        role="user",
        content="I can take it from here.",
        message_metadata={
            "message_id": "human-leg:transfer-1:track-human:1",
            "voice_speaker": "human",
            "voice_handoff_transcript": {
                "transferId": "transfer-1",
                "speaker": "human",
                "participant": "human-transfer-1",
            },
        },
    )
    caller_leg = SimpleNamespace(
        id=uuid.uuid4(),
        role="user",
        content="Sorry, wrong button.",
        message_metadata={
            "message_id": "human-leg:transfer-1:track-caller:1",
            "voice_speaker": "caller",
            "voice_handoff_transcript": {
                "transferId": "transfer-1",
                "speaker": "caller",
                "participant": "user-1",
            },
        },
    )
    normal = SimpleNamespace(
        id=uuid.uuid4(),
        role="user",
        content="Hello again",
        message_metadata={"message_id": "u1"},
    )
    messages = asyncio.run(
        load_messages(
            _Session([human_leg, caller_leg, normal]), str(uuid.uuid4())
        )
    )

    assert [message.content for message in messages] == ["Hello again"]
