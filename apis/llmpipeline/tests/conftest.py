import pytest

from voice_agent import session_runtime


@pytest.fixture(autouse=True)
def stub_transcript_webhook_trigger(monkeypatch):
    async def noop(_claims) -> None:
        return None

    monkeypatch.setattr(session_runtime, "notify_transcript_webhook_ready", noop)
