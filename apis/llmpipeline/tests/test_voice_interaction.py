"""Voice Agent interaction tests for #385.

The tests cover the two pure runtime seams added for Voice Agent interaction
features: pronunciation alias substitution before text-to-speech synthesis, and
transcript webhook composition/delivery failure handling. No network, provider
credentials, or live endpoints are used.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_interaction.py -q
"""

from __future__ import annotations

import asyncio
import socket
from types import SimpleNamespace

import httpx
import pytest

from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.langgraph.services.transcript_webhook_service import (
    WEBHOOK_IDEMPOTENCY_HEADER,
    WEBHOOK_SIGNATURE_HEADER,
    WEBHOOK_TIMESTAMP_HEADER,
    compose_transcript_payload,
    deliver_transcript_webhook,
    sign_transcript_webhook,
    validate_webhook_url,
    verify_transcript_webhook_signature,
)
from app.features.litellm.core.schemas import PronunciationEntry
from app.features.litellm.tts.litellm_tts_provider import apply_pronunciations


def _entry(term: str, pronunciation: str) -> PronunciationEntry:
    return PronunciationEntry(term=term, pronunciation=pronunciation)


def test_apply_pronunciations_empty_is_noop():
    assert apply_pronunciations("Hello there", []) == "Hello there"
    assert apply_pronunciations("Hello there", None) == "Hello there"


def test_apply_pronunciations_is_case_insensitive():
    result = apply_pronunciations(
        "Visit the api docs and the API reference",
        [_entry("api", "A P I")],
    )
    assert result == "Visit the A P I docs and the A P I reference"


def test_apply_pronunciations_applies_longest_term_first():
    result = apply_pronunciations(
        "The API gateway handles it",
        [_entry("API", "A P I"), _entry("API gateway", "A P I gateway")],
    )
    assert result == "The A P I gateway handles it"


def test_validate_webhook_url_rejects_non_public_hosts():
    for url in (
        "http://127.0.0.1/hook",
        "http://10.0.0.5/hook",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/hook",
    ):
        with pytest.raises(UnsafeUrlError):
            asyncio.run(validate_webhook_url(url))


def test_validate_webhook_url_rejects_malformed_and_credential_urls():
    for url in (
        "/relative/path",
        "ftp://example.com",
        "https://user:secret@example.com/hook",
    ):
        with pytest.raises(UnsafeUrlError):
            asyncio.run(validate_webhook_url(url))


def _fake_getaddrinfo(ip: str):
    def getaddrinfo(host, port, *args, **kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 0))]

    return getaddrinfo


def test_validate_webhook_url_accepts_dns_name_resolving_public(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("93.184.216.34"))

    assert (
        asyncio.run(validate_webhook_url("https://hooks.example.com/hook"))
        == "https://hooks.example.com/hook"
    )


def test_validate_webhook_url_rejects_dns_name_resolving_private(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", _fake_getaddrinfo("10.0.0.5"))

    with pytest.raises(UnsafeUrlError):
        asyncio.run(validate_webhook_url("https://internal.example.com/hook"))


def test_validate_webhook_url_rebuilds_a_public_url():
    assert (
        asyncio.run(validate_webhook_url("HTTPS://93.184.216.34:8443/hook?x=1#frag"))
        == "https://93.184.216.34:8443/hook?x=1"
    )


def test_compose_transcript_payload_includes_transcript_and_agent():
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
    )
    messages = [
        SimpleNamespace(role="user", content="Hi"),
        SimpleNamespace(role="assistant", content="Hello"),
    ]

    payload = compose_transcript_payload(conversation, messages)

    assert payload["conversation_id"] == "11111111-1111-1111-1111-111111111111"
    assert payload["message_count"] == 2
    assert payload["is_temp_chat"] is False
    assert payload["agent"]["ref_type"] == "Agent"
    assert payload["agent"]["ref_id"] == "22222222-2222-2222-2222-222222222222"
    assert "ref_name" in payload["agent"]
    assert "agent_name" not in payload["agent"]
    assert payload["transcript"] == [
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
    ]
    assert payload["voice"] == {
        "has_handover_markers": False,
        "has_turn_timing": False,
    }
    assert payload["redaction"] == {
        "redacted": False,
        "mode": "mask",
        "categories": {},
        "total": 0,
        "source": "default",
    }
    assert "ended_at" in payload


def test_compose_transcript_payload_carries_voice_metadata():
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
    )
    messages = [
        SimpleNamespace(
            role="assistant",
            content="Billing can help.",
            message_metadata={
                "agent": {"id": "flow-manager"},
                "voice_turn_id": 4,
                "voice_handover": {"requestId": "request-1"},
                "voice_turn_timing": {"engine": "pipeline"},
            },
        ),
    ]

    payload = compose_transcript_payload(conversation, messages)

    assert payload["transcript"][0]["agent"] == {"id": "flow-manager"}
    assert payload["transcript"][0]["voice_turn_id"] == 4
    assert payload["transcript"][0]["voice_handover"] == {"requestId": "request-1"}
    assert payload["transcript"][0]["voice_turn_timing"] == {"engine": "pipeline"}
    assert payload["voice"] == {
        "has_handover_markers": True,
        "has_turn_timing": True,
    }


def test_compose_transcript_payload_carries_redacted_annotations():
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
    )
    messages = [
        SimpleNamespace(
            role="assistant",
            content="Half an answer",
            message_metadata={
                "voice_history": {
                    "kind": "annotations",
                    "interrupted": True,
                    "schemaVersion": 1,
                },
            },
        ),
        SimpleNamespace(
            role="tool",
            content="demo-result",
            message_metadata={
                "voice_history": {
                    "kind": "annotations",
                    "toolArgs": {"email": "[REDACTED:Email]"},
                },
            },
        ),
    ]

    payload = compose_transcript_payload(conversation, messages)

    assert payload["transcript"][0]["voice_history"] == {"interrupted": True}
    assert payload["transcript"][1]["voice_history"] == {
        "toolArgs": {"email": "[REDACTED:Email]"}
    }


class _RecordingClient:
    def __init__(self, *responses: int | Exception):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def post(self, url, content=None, headers=None):
        self.calls.append({"url": url, "content": content, "headers": headers or {}})
        outcome = self._responses[min(len(self.calls) - 1, len(self._responses) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome)


async def _no_sleep(_seconds: float) -> None:
    return None


def test_deliver_transcript_webhook_signs_the_exact_body_and_idempotency_key():
    client = _RecordingClient(200)
    payload = {"conversation_id": "conv-1", "message_count": 1}
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            payload,
            client=client,
            secret="super-secret-signing-key",
        )
    )

    assert delivered is True
    assert len(client.calls) == 1
    call = client.calls[0]
    headers = {key.lower(): value for key, value in call["headers"].items()}
    timestamp = headers[WEBHOOK_TIMESTAMP_HEADER.lower()]
    signature = headers[WEBHOOK_SIGNATURE_HEADER.lower()]
    assert headers[WEBHOOK_IDEMPOTENCY_HEADER.lower()] == "voice-transcript-conv-1"
    assert signature.startswith("sha256=")
    assert verify_transcript_webhook_signature(
        "super-secret-signing-key", timestamp, call["content"], signature
    )
    assert verify_transcript_webhook_signature(
        "super-secret-signing-key",
        timestamp,
        call["content"],
        signature,
        max_age_seconds=300,
    )
    assert not verify_transcript_webhook_signature(
        "super-secret-signing-key",
        timestamp,
        call["content"] + b" ",
        signature,
    )
    assert not verify_transcript_webhook_signature(
        "wrong-secret-signing-key", timestamp, call["content"], signature
    )


def test_sign_transcript_webhook_is_hmac_sha256_of_timestamp_dot_body():
    expected = sign_transcript_webhook("secret-key", "1700000000", b'{"a":1}')
    assert expected.startswith("sha256=")
    assert len(expected) == len("sha256=") + 64


def test_deliver_transcript_webhook_skips_delivery_without_a_secret():
    client = _RecordingClient(200)
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
        )
    )
    assert delivered is False
    assert client.calls == []


def test_deliver_transcript_webhook_retries_5xx_with_the_same_idempotency_key():
    client = _RecordingClient(500, 503, 200)
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "conv-2"},
            client=client,
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )

    assert delivered is True
    assert len(client.calls) == 3
    keys = {
        {k.lower(): v for k, v in call["headers"].items()}[
            WEBHOOK_IDEMPOTENCY_HEADER.lower()
        ]
        for call in client.calls
    }
    assert keys == {"voice-transcript-conv-2"}
    for call in client.calls:
        headers = {key.lower(): value for key, value in call["headers"].items()}
        assert verify_transcript_webhook_signature(
            "super-secret-signing-key",
            headers[WEBHOOK_TIMESTAMP_HEADER.lower()],
            call["content"],
            headers[WEBHOOK_SIGNATURE_HEADER.lower()],
        )


def test_deliver_transcript_webhook_bounds_retries_on_repeated_5xx():
    client = _RecordingClient(500)
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "conv-3"},
            client=client,
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )
    assert delivered is False
    assert len(client.calls) == 3


def test_deliver_transcript_webhook_warns_and_continues_on_transport_error():
    client = _RecordingClient(httpx.ConnectError("unreachable"))
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )
    assert delivered is False
    assert len(client.calls) == 3


def test_deliver_transcript_webhook_warns_and_continues_on_timeout():
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=_RecordingClient(httpx.TimeoutException("timed out")),
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )
    assert delivered is False


def test_deliver_transcript_webhook_returns_false_on_non_success_status():
    client = _RecordingClient(400)
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )
    assert delivered is False
    assert len(client.calls) == 1


def test_deliver_transcript_webhook_returns_false_on_redirect():
    client = _RecordingClient(302)
    delivered = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
            sleep=_no_sleep,
        )
    )
    assert delivered is False
    assert len(client.calls) == 1
