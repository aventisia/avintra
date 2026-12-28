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
import hashlib
import hmac
import socket
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID

import httpx
import pytest
from fastapi import BackgroundTasks

from app.features.custom_tools.url_guard import UnsafeUrlError
from app.features.langgraph.graphs import langraph_routes
from app.features.langgraph.services import transcript_webhook_service
from app.features.langgraph.services.transcript_webhook_service import (
    WEBHOOK_DELIVERY_ID_HEADER,
    WEBHOOK_EVENT_HEADER,
    WEBHOOK_IDEMPOTENCY_HEADER,
    WEBHOOK_SIGNATURE_HEADER,
    compose_transcript_ready_payload,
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
        "https://127.0.0.1/hook",
        "https://10.0.0.5/hook",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/hook",
    ):
        with pytest.raises(UnsafeUrlError):
            asyncio.run(validate_webhook_url(url))


def test_validate_webhook_url_rejects_malformed_and_credential_urls():
    for url in (
        "/relative/path",
        "ftp://example.com",
        "http://93.184.216.34/hook",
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


def test_compose_transcript_ready_payload_includes_event_metadata_without_transcript():
    created_on = datetime(2026, 1, 2, 3, 0, tzinfo=timezone.utc)
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
        voice_source="Widget",
        created_on=created_on,
    )

    payload = compose_transcript_ready_payload(conversation, ended_at=created_on)

    assert payload == {
        "event": "transcript.ready",
        "phase": "final",
        "final": True,
        "conversation_id": "11111111-1111-1111-1111-111111111111",
        "room_name": "voice-11111111-1111-1111-1111-111111111111",
        "call_type": "widget",
        "agent": {
            "ref_type": "Agent",
            "ref_id": "22222222-2222-2222-2222-222222222222",
            "ref_name": None,
        },
        "mode": "live",
        "created_at": created_on.isoformat(),
        "ended_at": created_on.isoformat(),
    }
    assert "transcript" not in payload
    assert "transcriptUrl" not in payload
    assert "message_count" not in payload
    assert "redaction" not in payload


@pytest.mark.parametrize(
    ("voice_source", "expected"),
    [
        ("Studio", "studio"),
        ("PhoneInbound", "phone_inbound"),
        ("PhoneOutbound", "phone_outbound"),
        ("Widget", "widget"),
        (None, "studio"),
    ],
)
def test_compose_transcript_ready_payload_normalizes_call_type(voice_source, expected):
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
        voice_source=voice_source,
    )

    payload = compose_transcript_ready_payload(conversation)

    assert payload["call_type"] == expected


def test_compose_transcript_ready_payload_carries_stable_ended_at_agent_and_mode():
    created_on = datetime(2026, 1, 2, 3, 0, tzinfo=timezone.utc)
    conversation = SimpleNamespace(
        id="11111111-1111-1111-1111-111111111111",
        flow_version_id="22222222-2222-2222-2222-222222222222",
        voice_source="PhoneInbound",
        created_on=created_on,
    )
    kwargs = {
        "ended_at": "2026-01-02T03:04:05+00:00",
        "agent_identity": {
            "id": "33333333-3333-3333-3333-333333333333",
            "name": "Support Agent",
            "versionId": "22222222-2222-2222-2222-222222222222",
        },
        "mode": "test",
    }

    payload = compose_transcript_ready_payload(conversation, **kwargs)
    second = compose_transcript_ready_payload(conversation, **kwargs)

    assert payload == second
    assert payload["created_at"] == created_on.isoformat()
    assert payload["ended_at"] == "2026-01-02T03:04:05+00:00"
    assert payload["call_type"] == "phone_inbound"
    assert payload["mode"] == "test"
    assert payload["agent"] == {
        "ref_type": "Agent",
        "ref_id": "22222222-2222-2222-2222-222222222222",
        "ref_name": "Support Agent",
        "id": "33333333-3333-3333-3333-333333333333",
        "name": "Support Agent",
        "versionId": "22222222-2222-2222-2222-222222222222",
    }


class _RecordingClient:
    def __init__(self, *responses: int | Exception):
        self._responses = list(responses)
        self.calls: list[dict] = []

    async def post(self, url, content=None, headers=None, **kwargs):
        self.calls.append(
            {
                "url": url,
                "content": content,
                "headers": headers or {},
                "follow_redirects": kwargs.get("follow_redirects"),
            }
        )
        outcome = self._responses[min(len(self.calls) - 1, len(self._responses) - 1)]
        if isinstance(outcome, Exception):
            raise outcome
        return httpx.Response(outcome)


def test_deliver_transcript_webhook_signs_with_avintra_signature_and_idempotency_key():
    client = _RecordingClient(200)
    payload = {"conversation_id": "conv-1", "message_count": 1}
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            payload,
            client=client,
            secret="super-secret-signing-key",
        )
    )

    assert result.delivered is True
    assert result.outcome == "delivered"
    assert result.http_status == 200
    assert len(client.calls) == 1
    call = client.calls[0]
    assert call["follow_redirects"] is False
    headers = {key.lower(): value for key, value in call["headers"].items()}
    signature = headers[WEBHOOK_SIGNATURE_HEADER.lower()]
    assert signature.startswith("t=")
    assert ",v1=" in signature
    timestamp = signature.split(",", 1)[0].removeprefix("t=")
    assert timestamp.isdigit()
    assert headers[WEBHOOK_EVENT_HEADER.lower()] == "transcript.ready"
    delivery_id = headers[WEBHOOK_DELIVERY_ID_HEADER.lower()]
    assert len(delivery_id) == 32
    assert all(char in "0123456789abcdef" for char in delivery_id)
    assert headers[WEBHOOK_IDEMPOTENCY_HEADER.lower()] == "voice-transcript-conv-1"
    assert "x-avintra-timestamp" not in headers
    assert "x-avintra-nonce" not in headers
    assert verify_transcript_webhook_signature(
        "super-secret-signing-key", call["content"], signature
    )
    assert verify_transcript_webhook_signature(
        "super-secret-signing-key",
        call["content"],
        signature,
        max_age_seconds=300,
    )
    assert not verify_transcript_webhook_signature(
        "super-secret-signing-key",
        call["content"] + b" ",
        signature,
    )
    assert not verify_transcript_webhook_signature(
        "super-secret-signing-key",
        call["content"],
        "",
    )
    assert not verify_transcript_webhook_signature(
        "wrong-secret-signing-key", call["content"], signature
    )


def test_sign_transcript_webhook_is_hmac_sha256_of_timestamp_and_body():
    expected = sign_transcript_webhook("secret-key", "1700000000", b'{"a":1}')
    assert len(expected) == 64
    assert expected == hmac.new(
        b"secret-key", b'1700000000.{"a":1}', hashlib.sha256
    ).hexdigest()
    assert expected != sign_transcript_webhook(
        "secret-key", "1700000001", b'{"a":1}'
    )


def test_verify_transcript_webhook_signature_checks_stale_timestamp_and_header_format():
    digest = sign_transcript_webhook("secret-key", "1700000000", b"{}")
    signature = f"t=1700000000,v1={digest}"

    assert verify_transcript_webhook_signature(
        "secret-key", b"{}", signature, max_age_seconds=300, now=1700000100
    )
    assert not verify_transcript_webhook_signature(
        "secret-key", b"{}", signature, max_age_seconds=300, now=1700000301
    )
    assert not verify_transcript_webhook_signature("secret-key", b"{}", "sha256=" + digest)
    assert not verify_transcript_webhook_signature(
        "secret-key", b"{}", f"t=not-a-timestamp,v1={digest}"
    )
    assert not verify_transcript_webhook_signature(
        "secret-key", b"{}", f"t=1700000000,v1={'0' * 64}"
    )
    assert not verify_transcript_webhook_signature(
        "secret-key", b"{}", f"t=\u00b2,v1={digest}", max_age_seconds=300, now=1700000000
    )
    assert not verify_transcript_webhook_signature(
        "secret-key", b"{}", "t=1700000000,v1=\u00e9"
    )
    assert not verify_transcript_webhook_signature(
        "secret-key",
        b"{}",
        f"t={'1' * 4301},v1={digest}",
        max_age_seconds=300,
        now=1700000000,
    )


def test_deliver_transcript_webhook_sends_unsigned_without_a_secret():
    client = _RecordingClient(200)
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
        )
    )
    assert result.delivered is True
    assert result.outcome == "delivered"
    assert result.http_status == 200
    assert len(client.calls) == 1
    headers = {key.lower(): value for key, value in client.calls[0]["headers"].items()}
    assert WEBHOOK_SIGNATURE_HEADER.lower() not in headers
    assert headers[WEBHOOK_EVENT_HEADER.lower()] == "transcript.ready"
    assert headers[WEBHOOK_DELIVERY_ID_HEADER.lower()]
    assert headers[WEBHOOK_IDEMPOTENCY_HEADER.lower()] == "voice-transcript-x"


def test_deliver_transcript_webhook_preserves_the_signing_secret_exactly():
    client = _RecordingClient(200)
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="  padded-secret-key  ",
        )
    )
    assert result.delivered is True
    headers = {key.lower(): value for key, value in client.calls[0]["headers"].items()}
    signature = headers[WEBHOOK_SIGNATURE_HEADER.lower()]
    assert verify_transcript_webhook_signature(
        "  padded-secret-key  ", client.calls[0]["content"], signature
    )
    assert not verify_transcript_webhook_signature(
        "padded-secret-key", client.calls[0]["content"], signature
    )


async def _no_sleep(_seconds: float) -> None:
    return None


@pytest.fixture(autouse=True)
def skip_retry_backoff(monkeypatch):
    monkeypatch.setattr(transcript_webhook_service.asyncio, "sleep", _no_sleep)


def test_deliver_transcript_webhook_stops_after_three_temporary_failures():
    client = _RecordingClient(503)
    delays: list[float] = []

    async def record_delay(seconds: float) -> None:
        delays.append(seconds)

    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "conv-2"},
            client=client,
            secret="super-secret-signing-key",
            sleep=record_delay,
        )
    )

    assert result.delivered is False
    assert result.outcome == "retryable"
    assert result.http_status == 503
    assert result.error_code == "http_retryable"
    assert len(client.calls) == 3
    assert delays == [0.5, 1.5]
    keys = {call["headers"][WEBHOOK_IDEMPOTENCY_HEADER] for call in client.calls}
    assert keys == {"voice-transcript-conv-2"}


def test_deliver_transcript_webhook_returns_retryable_on_transport_error():
    client = _RecordingClient(httpx.ConnectError("unreachable"))
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "retryable"
    assert result.error_code == "transport_error"
    assert len(client.calls) == 3


def test_deliver_transcript_webhook_returns_retryable_on_timeout():
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=_RecordingClient(httpx.TimeoutException("timed out")),
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "retryable"
    assert result.error_code == "timeout"


def test_deliver_transcript_webhook_returns_terminal_on_client_error():
    client = _RecordingClient(400)
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "terminal"
    assert result.http_status == 400
    assert result.error_code == "http_client_error"
    assert len(client.calls) == 1


def test_deliver_transcript_webhook_never_follows_redirects():
    client = _RecordingClient(302)
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "terminal"
    assert result.http_status == 302
    assert result.error_code == "redirect_blocked"
    assert len(client.calls) == 1
    assert client.calls[0]["follow_redirects"] is False


def test_deliver_transcript_webhook_returns_terminal_when_connect_guard_blocks():
    client = _RecordingClient(UnsafeUrlError("blocked at connect"))
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=client,
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "terminal"
    assert result.error_code == "blocked_target"


@pytest.mark.parametrize("status", [408, 429, 500, 503])
def test_deliver_transcript_webhook_marks_temporary_statuses_retryable(status):
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "x"},
            client=_RecordingClient(status),
            secret="super-secret-signing-key",
        )
    )
    assert result.delivered is False
    assert result.outcome == "retryable"
    assert result.http_status == status
    assert result.error_code == "http_retryable"


def test_deliver_transcript_webhook_retries_with_stable_key_and_body_and_fresh_delivery_id():
    client = _RecordingClient(503, 200)
    result = asyncio.run(
        deliver_transcript_webhook(
            "https://example.com/hook",
            {"conversation_id": "conv-retry", "message_count": 1},
            client=client,
            secret="super-secret-signing-key",
        )
    )

    assert result.outcome == "delivered"
    headers = [call["headers"] for call in client.calls]
    assert [h[WEBHOOK_IDEMPOTENCY_HEADER] for h in headers] == ["voice-transcript-conv-retry"] * 2
    assert [h[WEBHOOK_EVENT_HEADER] for h in headers] == ["transcript.ready"] * 2
    assert headers[0][WEBHOOK_DELIVERY_ID_HEADER] != headers[1][WEBHOOK_DELIVERY_ID_HEADER]
    assert all(
        verify_transcript_webhook_signature(
            "super-secret-signing-key",
            call["content"],
            call["headers"][WEBHOOK_SIGNATURE_HEADER],
        )
        for call in client.calls
    )
    assert client.calls[0]["content"] == client.calls[1]["content"]


def test_transcript_webhook_route_answers_before_delivering(monkeypatch):
    payload = {"conversation_id": "conv-route"}
    session_context = MagicMock()
    session_context.__aenter__ = AsyncMock()
    session_context.__aexit__ = AsyncMock(return_value=False)
    deliver = AsyncMock()
    monkeypatch.setattr(
        langraph_routes, "validate_webhook_url", AsyncMock(return_value="https://example.com/hook")
    )
    monkeypatch.setattr(langraph_routes, "get_db_session_context", lambda _name: session_context)
    monkeypatch.setattr(
        langraph_routes, "load_transcript_ready_payload", AsyncMock(return_value=payload)
    )
    monkeypatch.setattr(langraph_routes, "deliver_transcript_webhook", deliver)
    background_tasks = BackgroundTasks()

    response = asyncio.run(
        langraph_routes.deliver_transcript_webhook_route(
            "conv-route",
            langraph_routes.TranscriptWebhookRequest(
                webhook_url="https://example.com/hook",
                webhook_secret="super-secret-signing-key",
                idempotency_key="voice-transcript-conv-route",
            ),
            background_tasks,
            user=SimpleNamespace(),
        )
    )

    assert response == {"accepted": True}
    deliver.assert_not_awaited()
    asyncio.run(background_tasks())
    deliver.assert_awaited_once_with(
        "https://example.com/hook",
        payload,
        secret="super-secret-signing-key",
        idempotency_key="voice-transcript-conv-route",
    )


def test_notify_transcript_webhook_ready_signals_the_worker_conversation():
    from voice_agent import settings_client
    from voice_agent.metadata import VoiceJobClaims

    calls = []

    class StubClient:
        async def post(self, url, headers=None, timeout=None):
            calls.append({"url": url, "headers": headers or {}, "timeout": timeout})
            return httpx.Response(200, json={"data": {"accepted": True}})

    claims = VoiceJobClaims(
        room_name="room-1",
        flow_version_id=UUID("22222222-2222-2222-2222-222222222222"),
        flow_id=UUID("33333333-3333-3333-3333-333333333333"),
        tenant_id=UUID("44444444-4444-4444-4444-444444444444"),
        user_id=UUID("55555555-5555-5555-5555-555555555555"),
        conversation_id="11111111-1111-1111-1111-111111111111",
        mode="live",
        space_id="space-1",
        env_type="Dev",
        worker_token="worker-token",
    )

    with (
        patch.object(settings_client, "async_httpx_client", return_value=StubClient()),
        patch.object(settings_client, "workspace_api_url", return_value="http://api"),
    ):
        asyncio.run(settings_client.notify_transcript_webhook_ready(claims))

    assert len(calls) == 1
    assert calls[0]["url"] == (
        "http://api/assist/voice/conversations/"
        "11111111-1111-1111-1111-111111111111/transcript-webhook"
    )
    assert calls[0]["headers"]["Authorization"] == "Bearer worker-token"
    assert calls[0]["headers"]["X-Env-Type"] == "Dev"
    assert calls[0]["headers"]["X-Space-Id"] == "space-1"
    assert calls[0]["timeout"] == 5


def test_notify_transcript_webhook_ready_never_raises_on_failure():
    from voice_agent import settings_client
    from voice_agent.metadata import VoiceJobClaims

    class FailingClient:
        async def post(self, *args, **kwargs):
            raise httpx.ConnectError("unreachable")

    claims = VoiceJobClaims(
        room_name="room-1",
        flow_version_id=UUID("22222222-2222-2222-2222-222222222222"),
        flow_id=UUID("33333333-3333-3333-3333-333333333333"),
        tenant_id=UUID("44444444-4444-4444-4444-444444444444"),
        user_id=UUID("55555555-5555-5555-5555-555555555555"),
        conversation_id="11111111-1111-1111-1111-111111111111",
        mode="live",
        space_id="",
        env_type="Dev",
        worker_token="worker-token",
    )

    with (
        patch.object(settings_client, "async_httpx_client", return_value=FailingClient()),
        patch.object(settings_client, "workspace_api_url", return_value="http://api"),
    ):
        asyncio.run(settings_client.notify_transcript_webhook_ready(claims))
