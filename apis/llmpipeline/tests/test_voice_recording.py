"""Consent-gated call recording contracts and egress request shape."""

from __future__ import annotations

import asyncio
import logging
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from azure.core.exceptions import ResourceNotFoundError
from livekit.api import EncodedFileType

from app.core.config import settings
from app.features.redaction import RedactionPolicy
from voice_agent import recording, recording_redaction, session_runtime
from voice_agent.events import VoiceSessionEvents
from voice_agent.consent import ConsentGrant
from voice_agent.consent.state import PURPOSE_AUDIO
from voice_agent.metadata import VoiceJobClaims
from voice_agent.recording_redaction_batcher import RecordingRedactionBatcher

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"
TENANT_CONTAINER = "voice-tenant"


def _claims(recording_enabled: bool = False) -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        space_id="",
        env_type="dev",
        worker_token="token",
        recording_enabled=recording_enabled,
        tenant_container=TENANT_CONTAINER,
    )


def _grant(
    *,
    conversation_id: str = CONVERSATION_ID,
    purpose: str = PURPOSE_AUDIO,
) -> ConsentGrant:
    return ConsentGrant(
        conversation_id=conversation_id,
        purpose=purpose,
        method="voice",
    )


def test_recording_requires_both_the_setting_and_a_grant():
    assert recording.should_record({"callRecording": True}, _claims(), _grant()) is True
    assert recording.should_record({"callRecording": True}, _claims(), None) is False
    assert recording.should_record({"callRecording": False}, _claims(), _grant()) is False
    assert recording.should_record({}, _claims(), _grant()) is False
    assert (
        recording.should_record(
            {"callRecording": True}, _claims(), _grant(conversation_id="another-call")
        )
        is False
    )
    assert (
        recording.should_record(
            {"callRecording": True},
            _claims(),
            _grant(purpose="other_purpose"),
        )
        is False
    )


def test_recording_announcement_is_the_waiver_notice():
    assert (
        recording.recording_announcement({})
        == recording.QUALITY_RECORDING_ANNOUNCEMENT
    )


def test_recording_blob_matches_the_workspace_path():
    assert (
        recording.recording_blob_name(_claims())
        == "recordings/55555555-5555-5555-5555-555555555555.ogg"
    )


class _RecordingBatcher:
    def __init__(self) -> None:
        self.windows: list[tuple[float, float, str]] = []

    def add_window(self, start_s: float, end_s: float, text: str) -> None:
        self.windows.append((start_s, end_s, text))


def _recording_policy():
    return RedactionPolicy.from_settings(
        {
            "recording": {"enabled": True},
            "categories": [{"name": "email"}],
            "ai": {"provider": "openai", "model": "gpt-4o-mini"},
        }
    )


def test_pipeline_assistant_speech_is_captured_for_recording():
    events = VoiceSessionEvents(CONVERSATION_ID)
    batcher = _RecordingBatcher()
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        started_at=time.perf_counter(),
        events=events,
        lifecycle=SimpleNamespace(),
        caller_identity="user",
        recording_started_at=time.perf_counter(),
        recording_redaction_active=True,
        recording_redaction_batcher=batcher,
        redaction_policy=_recording_policy(),
    )
    events.assistant_speech = session.on_assistant_speech

    turn_id = events.begin_turn()
    session.on_agent_state_changed(
        SimpleNamespace(old_state="listening", new_state="speaking")
    )
    events.assistant_delta(turn_id, "Your email is jane@example.com.")
    events.finish_turn(turn_id, persist=False)
    session.on_agent_state_changed(
        SimpleNamespace(old_state="speaking", new_state="listening")
    )

    [(start_s, end_s, text)] = batcher.windows
    assert start_s >= 0
    assert end_s > start_s
    assert text == "Your email is jane@example.com."


def test_pending_assistant_text_is_captured_without_a_speaking_timer():
    batcher = _RecordingBatcher()
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        started_at=time.perf_counter(),
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user",
        recording_started_at=time.perf_counter() - 60.0,
        recording_redaction_active=True,
        recording_redaction_batcher=batcher,
        redaction_policy=_recording_policy(),
        pending_assistant_text="Your email is jane@example.com.",
    )

    session._capture_pending_assistant_text()

    [(start_s, end_s, text)] = batcher.windows
    assert start_s >= 0
    assert end_s > start_s
    assert text == "Your email is jane@example.com."


def test_empty_assistant_item_keeps_the_speaking_window():
    batcher = SimpleNamespace(add_window=lambda *args: pytest.fail("no window expected"))
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        started_at=100.0,
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user",
        recording_started_at=100.0,
        recording_redaction_active=True,
        recording_redaction_batcher=batcher,
    )
    session.agent_speaking_started_at = 105.0
    session.agent_spoken_at = 110.0

    session._capture_assistant_text("")

    assert session.agent_speaking_started_at == 105.0
    assert session.agent_spoken_at == 110.0


def test_blob_wait_budget_fits_the_finalize_timeout():
    assert (
        sum(recording_redaction.RECORDING_BLOB_WAIT_DELAYS)
        < session_runtime.RECORDING_FINALIZE_TIMEOUT_SECONDS
    )


class _BlobClient:
    def __init__(self, error: Exception) -> None:
        self.error = error

    def get_blob_client(self, **_kwargs):
        return self

    def download_blob(self):
        raise self.error


def test_missing_recording_blob_is_expected_while_egress_finalizes(
    monkeypatch, caplog
):
    missing = _BlobClient(
        ResourceNotFoundError("The specified blob does not exist.")
    )
    monkeypatch.setattr(
        recording_redaction, "_blob_service_client", lambda _claims: missing
    )

    with caplog.at_level(logging.ERROR):
        assert (
            recording_redaction._download_blob(_claims(), "recordings/x.ogg") is None
        )

    assert caplog.records == []


def test_unexpected_recording_download_error_is_logged(monkeypatch, caplog):
    broken = _BlobClient(RuntimeError("storage down"))
    monkeypatch.setattr(
        recording_redaction, "_blob_service_client", lambda _claims: broken
    )

    with caplog.at_level(logging.ERROR):
        assert (
            recording_redaction._download_blob(_claims(), "recordings/x.ogg") is None
        )

    assert len(caplog.records) == 1
    assert "failed to download recording" in caplog.records[0].getMessage()


def test_discard_recording_waits_for_the_audio_then_removes_the_status(monkeypatch):
    deleted: list[str] = []
    audio_attempts = 0

    def fake_delete(_claims, blob_name):
        nonlocal audio_attempts
        deleted.append(blob_name)
        if blob_name.endswith(".ogg"):
            audio_attempts += 1
            return audio_attempts > 1
        return True

    monkeypatch.setattr(recording_redaction, "_delete_blob", fake_delete)
    monkeypatch.setattr(recording_redaction, "DISCARD_BLOB_WAIT_DELAYS", (0.0, 0.0))

    asyncio.run(recording_redaction.discard_recording(_claims()))

    audio_blob = recording.recording_blob_name(_claims())
    assert deleted.count(audio_blob) == 2
    assert deleted[-1].endswith(".status.json")


def test_recording_window_is_captured_with_its_playout_times():
    batcher = _RecordingBatcher()
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        started_at=100.0,
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user",
        recording_started_at=100.0,
        recording_redaction_active=True,
        recording_redaction_batcher=batcher,
        redaction_policy=_recording_policy(),
    )

    session._capture_recording_window(
        110.0,
        120.0,
        "Hello there. Your email is jane@example.com. Thanks.",
    )

    assert batcher.windows == [
        (
            10.0,
            20.0,
            "Hello there. Your email is jane@example.com. Thanks.",
        )
    ]


class _DetectFake:
    def __init__(self, values=None, *, error=None):
        self.values = values or {}
        self.error = error
        self.calls: list[list[str]] = []

    async def detect(self, texts):
        self.calls.append(list(texts))
        if self.error is not None:
            raise self.error
        return [tuple(self.values.get(text, [])) for text in texts]


def _recording_batcher(detector) -> RecordingRedactionBatcher:
    batcher = RecordingRedactionBatcher(
        _claims(recording_enabled=True),
        {},
        _recording_policy(),
    )
    batcher._detector = detector
    return batcher


def test_recording_batcher_maps_detected_values_to_mute_segments():
    detector = _DetectFake(
        {"Your email is jane@example.com.": [("email", "jane@example.com")]}
    )
    batcher = _recording_batcher(detector)
    batcher.add_window(10.0, 20.0, "Your email is jane@example.com.")

    async def run():
        batcher.start()
        return await batcher.aclose(flush=True)

    [segment] = asyncio.run(run())

    assert 10.0 <= segment.start_s < segment.end_s <= 20.0
    assert detector.calls == [["Your email is jane@example.com."]]


def test_recording_batcher_batches_queued_windows():
    detector = _DetectFake()
    batcher = _recording_batcher(detector)
    batcher.add_window(1.0, 2.0, "first")
    batcher.add_window(3.0, 4.0, "second")

    async def run():
        batcher.start()
        return await batcher.aclose(flush=True)

    assert asyncio.run(run()) == []
    assert detector.calls == [["first", "second"]]


def test_recording_batcher_fails_closed_after_a_detection_error(monkeypatch):
    async def no_sleep(_seconds):
        return None

    monkeypatch.setattr(
        "voice_agent.recording_redaction_batcher.asyncio.sleep", no_sleep
    )
    monkeypatch.setattr(settings, "VOICE_PII_MAX_ATTEMPTS", 1)
    detector = _DetectFake(error=RuntimeError("provider down"))
    batcher = _recording_batcher(detector)
    batcher.add_window(1.0, 2.0, "Call Jane Doe")

    async def run():
        batcher.start()
        return await batcher.aclose(flush=True)

    [segment] = asyncio.run(run())

    assert segment.start_s < 0


def test_abandoned_close_returns_the_failed_sentinel():
    batcher = _recording_batcher(_DetectFake())

    async def run():
        batcher.start()
        return await batcher.aclose(flush=False)

    [segment] = asyncio.run(run())

    assert segment.start_s < 0


def test_a_window_arriving_after_close_fails_the_recording():
    batcher = _recording_batcher(_DetectFake())
    asyncio.run(batcher.aclose(flush=True))

    batcher.add_window(1.0, 2.0, "late")

    assert batcher._failed is True


def test_finalize_without_ai_fails_closed(monkeypatch):
    written = []
    monkeypatch.setattr(
        recording_redaction,
        "write_recording_status",
        lambda *args, **kwargs: written.append((args[1], kwargs)) or True,
    )

    asyncio.run(
        recording_redaction.finalize_recording(
            _claims(recording_enabled=True),
            {
                "redaction": {
                    "recording": {"enabled": True},
                    "categories": [{"name": "email"}],
                }
            },
            [],
            had_recording=True,
        )
    )

    assert written == [
        (
            recording_redaction.STATUS_FAILED,
            {"reason": "redaction_unavailable", "started_at": None},
        )
    ]


def test_finish_waits_for_the_start_status_before_finalizing(monkeypatch):
    order: list[str] = []

    async def noop(*_args, **_kwargs):
        return None

    async def finalize(*_args, **_kwargs):
        order.append("finalize")

    async def start_status():
        await asyncio.sleep(0.01)
        order.append("status")

    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(session_runtime, "delete_room", noop)

    session = SimpleNamespace(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        recording=SimpleNamespace(stop=noop),
        recording_uncertain=False,
        recording_segments=[],
        redaction_policy=RedactionPolicy.from_settings(
            {"recording": {"enabled": True}, "categories": [{"name": "email"}]}
        ),
        lifecycle=SimpleNamespace(finish=noop),
        events=SimpleNamespace(close=lambda *_args, **_kwargs: None, aclose=noop),
        agent_session=None,
        pipeline_bridge=None,
        knowledge_prefetcher=None,
        realtime_transcript=None,
        realtime_usage=None,
        stt_usage=None,
        failed=False,
        close_reason="participant_disconnected",
        close_failed=False,
        close_code=None,
    )

    async def run() -> None:
        session.recording_status_task = asyncio.create_task(start_status())
        await session_runtime._finish(session)

    asyncio.run(run())

    assert order == ["status", "finalize"]


def test_consent_resolution_failure_demotes_and_marks_the_recording_failed(monkeypatch):
    statuses = []
    demoted = []

    class _Consent:
        audio_granted = True

        async def demote(self, purpose):
            demoted.append(purpose)

    async def failing_start():
        raise RuntimeError("egress failed")

    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )

    session = SimpleNamespace(
        consent=_Consent(),
        claims=_claims(),
        _start_recording=failing_start,
        publish_consent_state=lambda: None,
    )

    active = asyncio.run(
        session_runtime.VoiceSession.apply_consent_resolution(session)
    )

    assert active == set()
    assert demoted == [PURPOSE_AUDIO]
    assert statuses == [
        (session_runtime.STATUS_FAILED, {"reason": "recording_start_error"})
    ]


def test_finish_does_not_restore_the_status_after_a_withdrawal(monkeypatch):
    statuses = []

    async def noop(*_args, **_kwargs):
        return None

    async def finalize(*_args, **_kwargs):
        raise AssertionError("a withdrawn recording must not be finalized")

    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda *args, **kwargs: statuses.append((args, kwargs)),
    )
    monkeypatch.setattr(session_runtime, "delete_room", noop)

    session = SimpleNamespace(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        recording=None,
        recording_uncertain=False,
        recording_withdrawn=True,
        withdrawal_task=None,
        recording_status_task=None,
        introduction_task=None,
        consent_turn=None,
        consent_timeout=None,
        consent=None,
        consent_resolution_task=None,
        recording_segments=[],
        redaction_policy=RedactionPolicy(),
        lifecycle=SimpleNamespace(finish=noop),
        events=SimpleNamespace(close=lambda *_args, **_kwargs: None, aclose=noop),
        agent_session=None,
        pipeline_bridge=None,
        knowledge_prefetcher=None,
        realtime_transcript=None,
        realtime_usage=None,
        stt_usage=None,
        failed=False,
        close_reason="participant_disconnected",
        close_failed=False,
        close_code=None,
    )

    asyncio.run(session_runtime._finish(session))

    assert statuses == []


def test_recording_finalize_timeout_writes_a_terminal_status(monkeypatch):
    statuses = []

    async def hang(*_args, **_kwargs):
        await asyncio.Event().wait()

    async def noop(*_args, **_kwargs):
        return None

    monkeypatch.setattr(session_runtime, "RECORDING_FINALIZE_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "finalize_recording", hang)
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )
    monkeypatch.setattr(session_runtime, "delete_room", noop)

    session = SimpleNamespace(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        recording=SimpleNamespace(stop=noop),
        recording_uncertain=False,
        recording_segments=[],
        redaction_policy=RedactionPolicy.from_settings(
            {"recording": {"enabled": True}, "categories": [{"name": "email"}]}
        ),
        lifecycle=SimpleNamespace(finish=noop),
        events=SimpleNamespace(close=lambda *_args, **_kwargs: None, aclose=noop),
        agent_session=None,
        pipeline_bridge=None,
        knowledge_prefetcher=None,
        realtime_transcript=None,
        realtime_usage=None,
        stt_usage=None,
        failed=False,
        close_reason="participant_disconnected",
        close_failed=False,
        close_code=None,
    )

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "redaction_timeout", "started_at": None},
        )
    ]


def test_recording_status_keeps_when_audio_started(monkeypatch):
    payloads = []
    monkeypatch.setattr(
        recording_redaction,
        "_upload_json",
        lambda _claims, _name, payload: payloads.append(payload) or True,
    )
    started_at = datetime(2026, 11, 30, 10, 20, tzinfo=UTC)

    recording_redaction.write_recording_status(
        _claims(), recording_redaction.STATUS_PROCESSING, started_at=started_at
    )
    recording_redaction.write_recording_status(
        _claims(), recording_redaction.STATUS_REDACTED, started_at=started_at
    )

    assert [payload["startedAt"] for payload in payloads] == [
        started_at.isoformat(),
        started_at.isoformat(),
    ]


def test_finalize_keeps_the_start_time_when_redaction_is_disabled(monkeypatch):
    written = []
    monkeypatch.setattr(
        recording_redaction,
        "write_recording_status",
        lambda *args, **kwargs: written.append((args[1], kwargs)) or True,
    )
    started_at = datetime(2026, 11, 30, 10, 20, tzinfo=UTC)

    asyncio.run(
        recording_redaction.finalize_recording(
            _claims(),
            {"redaction": {"recording": {"enabled": False}}},
            [],
            had_recording=True,
            started_at=started_at,
        )
    )

    assert written == [
        (
            recording_redaction.STATUS_NOT_REQUIRED,
            {"reason": "disabled", "started_at": started_at},
        )
    ]


def test_azure_destination_reads_a_connection_string(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "DefaultEndpointsProtocol=https;AccountName=voice;AccountKey=secret;EndpointSuffix=core.windows.net",
    )

    upload = recording.azure_upload(TENANT_CONTAINER)

    assert upload is not None
    assert upload.account_name == "voice"
    assert upload.account_key == "secret"
    assert upload.container_name == TENANT_CONTAINER


def test_azure_upload_rejects_an_invalid_container_name():
    assert recording.azure_upload("") is None
    assert recording.azure_upload("../other-tenant") is None


def test_azure_upload_rejects_custom_endpoint(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret;EndpointSuffix=core.chinacloudapi.cn",
    )
    assert recording.azure_upload(TENANT_CONTAINER) is None

    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret;BlobEndpoint=http://127.0.0.1:10000/devstoreaccount1",
    )
    assert recording.azure_upload(TENANT_CONTAINER) is None

    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )
    assert recording.azure_upload(TENANT_CONTAINER) is not None


def test_missing_storage_keeps_calls_usable(monkeypatch):
    monkeypatch.setattr(settings, "AZURE_BLOB_STORAGE_CONNECTION_STRING", "")

    assert recording.build_egress_request("voice-room", _claims()) is None


def test_egress_request_records_audio_only_at_the_conversation_path(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )

    request = recording.build_egress_request("voice-room", _claims())

    assert request is not None
    assert request.room_name == "voice-room"
    assert request.audio_only is True
    assert request.file.file_type == EncodedFileType.OGG
    assert request.file.filepath == recording.recording_blob_name(_claims())
    assert request.file.azure.container_name == TENANT_CONTAINER


def test_start_recording_skips_without_a_grant(monkeypatch):
    monkeypatch.setattr(
        recording,
        "build_egress_request",
        lambda *_args: pytest.fail("egress must not start without a grant"),
    )

    assert (
        asyncio.run(
            recording.start_recording(
                "voice-room",
                _claims(),
                {"callRecording": True},
                None,
            )
        )
        is None
    )


def test_start_recording_stops_without_the_setting(monkeypatch):
    monkeypatch.setattr(
        recording,
        "build_egress_request",
        lambda *_args: pytest.fail("egress must not start when the setting is off"),
    )

    assert (
        asyncio.run(
            recording.start_recording(
                "voice-room",
                _claims(),
                {"callRecording": False},
                _grant(),
            )
        )
        is None
    )


class _FakeEgressService:
    def __init__(self) -> None:
        self.started = []
        self.active = []

    async def list_egress(self, _request):
        return SimpleNamespace(items=self.active)

    async def start_room_composite_egress(self, request):
        self.started.append(request)
        return SimpleNamespace(egress_id="egress-1")

    async def stop_egress(self, request):
        self.stopped = request
        return SimpleNamespace()


class _FakeLiveKitAPI:
    last_instance: "_FakeLiveKitAPI | None" = None

    def __init__(self, **_kwargs) -> None:
        self.egress = _FakeEgressService()
        _FakeLiveKitAPI.last_instance = self

    async def __aenter__(self) -> "_FakeLiveKitAPI":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False


def test_start_recording_uses_egress_after_a_grant(monkeypatch):
    monkeypatch.setattr(recording, "LiveKitAPI", _FakeLiveKitAPI)
    monkeypatch.setattr(recording, "build_egress_request", lambda *_args: "egress-request")
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "secret")

    active = asyncio.run(
        recording.start_recording(
            "voice-room",
            _claims(),
            {"callRecording": True},
            _grant(),
        )
    )

    assert active is not None
    assert active.egress_id == "egress-1"
    assert _FakeLiveKitAPI.last_instance is not None
    assert _FakeLiveKitAPI.last_instance.egress.started == ["egress-request"]


def test_start_recording_reuses_an_active_egress(monkeypatch):
    monkeypatch.setattr(recording, "LiveKitAPI", _FakeLiveKitAPI)
    monkeypatch.setattr(recording, "build_egress_request", lambda *_args: "egress-request")
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "secret")

    def _api(**_kwargs):
        api = _FakeLiveKitAPI()
        api.egress.active = [SimpleNamespace(egress_id="egress-existing")]
        return api

    monkeypatch.setattr(recording, "LiveKitAPI", _api)

    active = asyncio.run(
        recording.start_recording(
            "voice-room",
            _claims(),
            {"callRecording": True},
            _grant(),
        )
    )

    assert active is not None
    assert active.egress_id == "egress-existing"
    assert _FakeLiveKitAPI.last_instance.egress.started == []
