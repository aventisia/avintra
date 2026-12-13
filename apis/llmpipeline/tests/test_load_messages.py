import asyncio
import uuid
from types import SimpleNamespace

from langchain_core.messages import AIMessage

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
