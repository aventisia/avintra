"""Consent-gated in-worker call recording, upload, and redaction contracts."""

from __future__ import annotations

import asyncio
import inspect
import logging
import time
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import UUID

import pytest
from azure.core.exceptions import ResourceNotFoundError

from app.core.config import settings
from app.features.redaction import RedactionPolicy
from voice_agent import recording, recording_redaction, session_runtime
from voice_agent.events import VoiceSessionEvents
from voice_agent.consent import ConsentGrant
from voice_agent.consent.state import PURPOSE_AUDIO
from voice_agent.metadata import VoiceJobClaims
from voice_agent.recording_redaction_batcher import RecordingRedactionBatcher
from voice_agent.usage import RealtimeCallTokens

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


async def _noop(*_args, **_kwargs) -> None:
    return None


def _fake_recording(tmp_path, *, path=None, create=True):
    path = path or tmp_path / recording.recording_filename(_claims())
    if create:
        path.write_bytes(b"ogg")
    return SimpleNamespace(
        path=path,
        started_at=datetime(2026, 11, 30, 10, 20, tzinfo=UTC),
        stop=_noop,
    )


def _finish_session(recording_manager=None, *, uncertain=False, withdrawn=False):
    return SimpleNamespace(
        ctx=SimpleNamespace(),
        claims=_claims(),
        agent_settings={},
        recording=recording_manager,
        recording_uncertain=uncertain,
        recording_withdrawn=withdrawn,
        withdrawal_task=None,
        recording_status_task=None,
        introduction_task=None,
        consent_turn=None,
        consent_timeout=None,
        consent=None,
        consent_resolution_task=None,
        redaction_policy=RedactionPolicy(),
        lifecycle=SimpleNamespace(finish=_noop, record_end=_noop),
        realtime_tokens=RealtimeCallTokens(),
        events=SimpleNamespace(close=lambda *_args, **_kwargs: None, aclose=_noop),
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


def test_missing_recording_blob_is_expected_while_the_worker_uploads(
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


def test_discard_recording_deletes_the_audio_then_the_status(monkeypatch):
    deleted: list[str] = []

    def fake_delete(_claims, blob_name):
        deleted.append(blob_name)
        return True

    monkeypatch.setattr(recording_redaction, "_delete_blob", fake_delete)

    asyncio.run(recording_redaction.discard_recording(_claims()))

    assert deleted == [
        recording.recording_blob_name(_claims()),
        recording_redaction.status_blob_name(_claims()),
    ]


def test_discard_recording_retries_a_transient_delete_failure(monkeypatch):
    attempts: list[str] = []
    audio_blob = recording.recording_blob_name(_claims())

    def fake_delete(_claims, blob_name):
        attempts.append(blob_name)
        return not (blob_name == audio_blob and attempts.count(blob_name) == 1)

    monkeypatch.setattr(recording_redaction, "_delete_blob", fake_delete)
    monkeypatch.setattr(recording_redaction, "DISCARD_RETRY_DELAY_SECONDS", 0)

    asyncio.run(recording_redaction.discard_recording(_claims()))

    assert attempts.count(audio_blob) == 2
    assert attempts.count(recording_redaction.status_blob_name(_claims())) == 1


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


def test_finalize_reads_the_local_recording_without_downloading(monkeypatch, tmp_path):
    path = tmp_path / "call.ogg"
    path.write_bytes(b"local-ogg")
    uploaded: list[bytes] = []

    monkeypatch.setattr(
        recording_redaction,
        "_download_blob",
        lambda *_args: pytest.fail("must not download the file it already has"),
    )
    monkeypatch.setattr(
        recording_redaction,
        "_upload_blob",
        lambda _claims, _name, data: uploaded.append(data) or True,
    )
    monkeypatch.setattr(
        recording_redaction, "write_recording_status", lambda *_args, **_kwargs: True
    )
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )

    asyncio.run(
        recording_redaction.finalize_recording(
            _claims(recording_enabled=True),
            {
                "redaction": {
                    "recording": {"enabled": True},
                    "categories": [{"name": "email"}],
                    "ai": {"provider": "openai", "model": "gpt-4o-mini"},
                }
            },
            [],
            had_recording=True,
            local_path=path,
        )
    )

    assert uploaded == [b"local-ogg"]


def test_finish_survives_an_uncertain_recording_without_a_manager(monkeypatch):
    finalized: list[dict] = []

    async def finalize(*_args, **kwargs):
        finalized.append(kwargs)

    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_args, **_kwargs: True
    )
    monkeypatch.setattr(session_runtime, "delete_room", _noop)

    session = _finish_session(None, uncertain=True)

    asyncio.run(session_runtime._finish(session))

    assert finalized == [
        {"had_recording": False, "started_at": None, "local_path": None}
    ]


def test_finish_waits_for_the_start_status_before_finalizing(monkeypatch, tmp_path):
    order: list[str] = []

    async def noop(*_args, **_kwargs):
        return None

    async def finalize(*_args, **_kwargs):
        order.append("finalize")

    async def uploaded(*_args, **_kwargs):
        return True

    async def start_status():
        await asyncio.sleep(0.01)
        order.append("status")

    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(session_runtime, "upload_raw_recording", uploaded)
    monkeypatch.setattr(session_runtime, "delete_room", noop)

    session = _finish_session(_fake_recording(tmp_path))
    session.redaction_policy = RedactionPolicy.from_settings(
        {"recording": {"enabled": True}, "categories": [{"name": "email"}]}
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
        raise RuntimeError("recorder failed")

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
        lifecycle=SimpleNamespace(finish=noop, record_end=noop),
        realtime_tokens=RealtimeCallTokens(),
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


def test_recording_finalize_timeout_writes_a_terminal_status(monkeypatch, tmp_path):
    statuses = []

    async def hang(*_args, **_kwargs):
        await asyncio.Event().wait()

    async def uploaded(*_args, **_kwargs):
        return True

    monkeypatch.setattr(session_runtime, "RECORDING_FINALIZE_TIMEOUT_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "finalize_recording", hang)
    monkeypatch.setattr(session_runtime, "upload_raw_recording", uploaded)
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )
    monkeypatch.setattr(session_runtime, "delete_room", _noop)

    session = _finish_session(_fake_recording(tmp_path))
    session.redaction_policy = RedactionPolicy.from_settings(
        {"recording": {"enabled": True}, "categories": [{"name": "email"}]}
    )
    started_at = session.recording.started_at

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "redaction_timeout", "started_at": started_at},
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


def test_recording_storage_needs_a_container_and_connection_string(monkeypatch):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )
    assert recording.recording_storage_configured(TENANT_CONTAINER) is True
    assert recording.recording_storage_configured("") is False
    assert recording.recording_storage_configured("../other-tenant") is False

    monkeypatch.setattr(settings, "AZURE_BLOB_STORAGE_CONNECTION_STRING", "")
    assert recording.recording_storage_configured(TENANT_CONTAINER) is False


def test_sdk_exposes_the_recorder_contract():
    # IMPORTANT NOTE: RecorderIO is an internal SDK module; an upgrade that moves
    # it must fail here instead of in a live call.
    from livekit.agents.voice.recorder_io import RecorderIO

    for name in ("record_input", "record_output", "start", "aclose"):
        assert callable(getattr(RecorderIO, name))

    parameters = inspect.signature(RecorderIO.__init__).parameters
    for name in ("agent_session", "sample_rate", "constant_bit_rate"):
        assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
    assert (
        inspect.signature(RecorderIO.start).parameters["output_path"].kind
        is inspect.Parameter.KEYWORD_ONLY
    )
    assert isinstance(RecorderIO.recording_started_at, property)


class _FakeRecorderIO:
    instances: list["_FakeRecorderIO"] = []
    fail_start = False

    def __init__(self, **options) -> None:
        self.options = options
        self.recording_started_at = 1_764_500_000.0
        self.started_path = None
        self.closed = False
        self.input = None
        self.output = None
        _FakeRecorderIO.instances.append(self)

    def record_input(self, audio):
        self.input = audio
        return ("recorded-input", audio)

    def record_output(self, audio):
        self.output = audio
        return ("recorded-output", audio)

    async def start(self, *, output_path):
        if _FakeRecorderIO.fail_start:
            raise RuntimeError("encoder unavailable")
        self.started_path = output_path

    async def aclose(self):
        self.closed = True


class _FakeRoom:
    def __init__(self) -> None:
        self.remote_participants: dict = {}
        self.handlers: dict[str, list] = {}

    def on(self, event: str, handler) -> None:
        self.handlers.setdefault(event, []).append(handler)

    def off(self, event: str, handler) -> None:
        handlers = self.handlers.get(event, [])
        if handler in handlers:
            handlers.remove(handler)


def _fake_agent_session():
    return SimpleNamespace(
        input=SimpleNamespace(audio="caller-audio"),
        output=SimpleNamespace(audio="agent-audio"),
    )


@pytest.fixture
def fake_recorder(monkeypatch):
    _FakeRecorderIO.instances = []
    _FakeRecorderIO.fail_start = False
    monkeypatch.setattr(
        "livekit.agents.voice.recorder_io.RecorderIO", _FakeRecorderIO
    )
    return _FakeRecorderIO


def test_room_audio_input_mixes_caller_and_human_on_one_continuous_channel(monkeypatch):
    import struct

    from livekit import rtc

    def frame(value: int) -> rtc.AudioFrame:
        data = struct.pack("<h", value) * 960
        return rtc.AudioFrame(
            data=data, sample_rate=48_000, num_channels=1, samples_per_channel=960
        )

    frames = {
        "track-caller": frame(1000),
        "track-human": frame(2000),
        "track-other": frame(4000),
    }

    class _FakeAudioStream:
        def __init__(self, track, **_kwargs) -> None:
            self._track = track
            self._remaining = 2
            self.closed = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._remaining <= 0:
                await asyncio.Event().wait()
            self._remaining -= 1
            return SimpleNamespace(frame=frames[self._track.sid])

        async def aclose(self) -> None:
            self.closed = True

    class _Track:
        def __init__(self, sid: str) -> None:
            self.sid = sid
            self.kind = rtc.TrackKind.KIND_AUDIO

    def participant(identity: str, sid: str):
        track = _Track(sid)
        return SimpleNamespace(
            identity=identity,
            track_publications={
                sid: SimpleNamespace(track=track, subscribed=True)
            },
        )

    room = _FakeRoom()
    room.remote_participants = {
        "user-1": participant("user-1", "track-caller"),
        "human-transfer-1": participant("human-transfer-1", "track-human"),
        "other-observer": participant("other-observer", "track-other"),
    }
    monkeypatch.setattr(
        recording,
        "rtc",
        SimpleNamespace(
            AudioStream=_FakeAudioStream,
            TrackKind=rtc.TrackKind,
            AudioFrame=rtc.AudioFrame,
        ),
    )

    async def run():
        room_input = recording._RoomAudioInput(room, caller_identity="user-1")
        room_input.attach_room()
        first = await asyncio.wait_for(room_input.__anext__(), timeout=1.0)
        second = await asyncio.wait_for(room_input.__anext__(), timeout=1.0)
        third = await asyncio.wait_for(room_input.__anext__(), timeout=1.0)
        await room_input.aclose()
        return first, second, third

    first, second, third = asyncio.run(run())

    def sample(frame: rtc.AudioFrame, index: int = 0) -> int:
        return struct.unpack_from("<h", bytes(frame.data), index * 2)[0]

    assert sample(first) == 3000
    assert sample(first, 959) == 3000
    assert sample(second) == 3000
    assert sample(third) == 0
    assert room.handlers.get("track_subscribed") == []


def test_room_audio_input_reattaches_a_track_after_its_reader_ends(monkeypatch):
    import struct

    from livekit import rtc

    def frame(value: int) -> rtc.AudioFrame:
        data = struct.pack("<h", value) * 960
        return rtc.AudioFrame(
            data=data, sample_rate=48_000, num_channels=1, samples_per_channel=960
        )

    reader_count = 0

    class _EndingAudioStream:
        def __init__(self, _track, **_kwargs) -> None:
            nonlocal reader_count
            reader_count += 1
            self._value = 1111 if reader_count == 1 else 3333
            self._ended = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._ended:
                raise StopAsyncIteration
            self._ended = True
            return SimpleNamespace(frame=frame(self._value))

        async def aclose(self) -> None:
            return None

    class _Track:
        def __init__(self, sid: str) -> None:
            self.sid = sid
            self.kind = rtc.TrackKind.KIND_AUDIO

    monkeypatch.setattr(
        recording,
        "rtc",
        SimpleNamespace(
            AudioStream=_EndingAudioStream,
            TrackKind=rtc.TrackKind,
            AudioFrame=rtc.AudioFrame,
        ),
    )
    room = _FakeRoom()
    track = _Track("track-caller")
    participant = SimpleNamespace(identity="user-1")

    async def run():
        room_input = recording._RoomAudioInput(room, caller_identity="user-1")
        room_input.attach_room()
        subscribe = room.handlers["track_subscribed"][0]

        async def next_mixed_value(expected: int) -> None:
            for _ in range(30):
                mixed = await asyncio.wait_for(room_input.__anext__(), timeout=1.0)
                if struct.unpack_from("<h", bytes(mixed.data), 0)[0] == expected:
                    return
            pytest.fail(f"mixed output never contained {expected}")

        subscribe(track, SimpleNamespace(), participant)
        await next_mixed_value(1111)
        for _ in range(100):
            await asyncio.sleep(0.01)
            if "track-caller" not in room_input._readers:
                break
        assert "track-caller" not in room_input._readers

        subscribe(track, SimpleNamespace(), participant)
        await next_mixed_value(3333)
        await room_input.aclose()

    asyncio.run(run())

    assert reader_count == 2


def test_recording_manager_taps_both_streams_and_starts_the_encoder(
    fake_recorder, tmp_path
):
    session = _fake_agent_session()
    path = tmp_path / recording.recording_filename(_claims())
    manager = recording.RecordingManager(
        session, path, room=_FakeRoom(), caller_identity="user-1"
    )

    async def run():
        await manager.start()
        await manager.stop()

    asyncio.run(run())

    [recorder] = fake_recorder.instances
    assert recorder.options["agent_session"] is session
    assert recorder.options["sample_rate"] == 48_000
    assert recorder.options["constant_bit_rate"] is True
    # IMPORTANT NOTE: caller input belongs to the agent session untouched; the
    # room mixer is the recorder's own input channel.
    assert session.input.audio == "caller-audio"
    assert isinstance(recorder.input, recording._RoomAudioInput)
    assert session.output.audio == ("recorded-output", "agent-audio")
    assert recorder.started_path == path
    assert manager.started_at == datetime.fromtimestamp(
        recorder.recording_started_at, UTC
    )
    assert recorder.closed is True


def test_recording_manager_discard_removes_the_local_file(fake_recorder, tmp_path):
    path = tmp_path / recording.recording_filename(_claims())
    path.write_bytes(b"ogg")
    manager = recording.RecordingManager(
        _fake_agent_session(), path, room=_FakeRoom(), caller_identity="user-1"
    )

    async def run():
        await manager.start()
        await manager.discard()

    asyncio.run(run())

    assert path.exists() is False
    assert fake_recorder.instances[0].closed is True


def test_recording_manager_rejects_a_half_wired_session(fake_recorder, tmp_path):
    session = SimpleNamespace(
        input=SimpleNamespace(audio="caller-audio"),
        output=SimpleNamespace(audio=None),
    )
    manager = recording.RecordingManager(
        session, tmp_path / "call.ogg", room=_FakeRoom(), caller_identity="user-1"
    )

    with pytest.raises(RuntimeError):
        asyncio.run(manager.start())

    assert fake_recorder.instances == []


def test_recording_manager_rejects_a_missing_room(fake_recorder, tmp_path):
    manager = recording.RecordingManager(
        _fake_agent_session(), tmp_path / "call.ogg", caller_identity="user-1"
    )

    with pytest.raises(RuntimeError):
        asyncio.run(manager.start())

    assert fake_recorder.instances == []


def test_room_recorder_accepts_caller_and_human_identities_only():
    assert recording._recording_participant("user-1", "user-1") is True
    assert recording._recording_participant("human", "user-1") is True
    assert recording._recording_participant("human-transfer-1", "user-1") is True
    assert recording._recording_participant("user-2", "user-1") is False
    assert recording._recording_participant("other-participant", "user-1") is False


def test_start_recording_requires_a_grant_and_storage(
    monkeypatch, fake_recorder, tmp_path
):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )
    agent_session = _fake_agent_session()

    assert (
        asyncio.run(
            recording.start_recording(
                agent_session,
                tmp_path / "call.ogg",
                _claims(),
                {"callRecording": True},
                None,
            )
        )
        is None
    )

    monkeypatch.setattr(settings, "AZURE_BLOB_STORAGE_CONNECTION_STRING", "")
    assert (
        asyncio.run(
            recording.start_recording(
                agent_session,
                tmp_path / "call.ogg",
                _claims(),
                {"callRecording": True},
                _grant(),
            )
        )
        is None
    )
    assert fake_recorder.instances == []


def test_start_recording_returns_a_manager_after_the_grant(
    monkeypatch, fake_recorder, tmp_path
):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )

    manager = asyncio.run(
        recording.start_recording(
            _fake_agent_session(),
            tmp_path / "call.ogg",
            _claims(),
            {"callRecording": True},
            _grant(),
            room=_FakeRoom(),
            caller_identity="user-1",
        )
    )

    assert isinstance(manager, recording.RecordingManager)
    assert len(fake_recorder.instances) == 1


def test_start_recording_failure_returns_none(monkeypatch, fake_recorder, tmp_path):
    monkeypatch.setattr(
        settings,
        "AZURE_BLOB_STORAGE_CONNECTION_STRING",
        "AccountName=voice;AccountKey=secret",
    )
    fake_recorder.fail_start = True

    manager = asyncio.run(
        recording.start_recording(
            _fake_agent_session(),
            tmp_path / "call.ogg",
            _claims(),
            {"callRecording": True},
            _grant(),
            room=_FakeRoom(),
            caller_identity="user-1",
        )
    )

    assert manager is None


class _UploadBlob:
    def __init__(self, failures: int) -> None:
        self.failures = failures
        self.attempts = 0

    def upload_blob(self, *_args, **_kwargs) -> None:
        self.attempts += 1
        if self.attempts <= self.failures:
            raise RuntimeError("storage down")


class _UploadClient:
    def __init__(self, blob: _UploadBlob) -> None:
        self.blob = blob

    def get_blob_client(self, **_kwargs) -> _UploadBlob:
        return self.blob


def _upload_client(monkeypatch, failures: int) -> _UploadBlob:
    blob = _UploadBlob(failures)
    monkeypatch.setattr(
        recording_redaction, "_blob_service_client", lambda _claims: _UploadClient(blob)
    )
    monkeypatch.setattr(recording_redaction, "UPLOAD_RETRY_DELAY_SECONDS", 0)
    return blob


def test_raw_upload_retries_then_succeeds(monkeypatch, tmp_path):
    blob = _upload_client(monkeypatch, failures=2)
    path = tmp_path / "call.ogg"
    path.write_bytes(b"ogg")

    assert (
        asyncio.run(recording_redaction.upload_raw_recording(_claims(), path))
        is True
    )
    assert blob.attempts == 3


def test_raw_upload_returns_false_after_the_budget(monkeypatch, tmp_path):
    blob = _upload_client(monkeypatch, failures=3)
    path = tmp_path / "call.ogg"
    path.write_bytes(b"ogg")

    assert (
        asyncio.run(recording_redaction.upload_raw_recording(_claims(), path))
        is False
    )
    assert blob.attempts == 3


def test_raw_upload_skips_a_missing_or_empty_file(monkeypatch, tmp_path):
    monkeypatch.setattr(
        recording_redaction,
        "_blob_service_client",
        lambda _claims: pytest.fail("no upload expected"),
    )

    assert (
        asyncio.run(
            recording_redaction.upload_raw_recording(
                _claims(), tmp_path / "missing.ogg"
            )
        )
        is False
    )
    empty = tmp_path / "empty.ogg"
    empty.touch()
    assert (
        asyncio.run(recording_redaction.upload_raw_recording(_claims(), empty))
        is False
    )


def test_raw_upload_tolerates_a_file_that_vanishes_before_stat(monkeypatch, tmp_path):
    class _VanishingPath:
        def stat(self):
            raise FileNotFoundError

    monkeypatch.setattr(
        recording_redaction,
        "_blob_service_client",
        lambda _claims: pytest.fail("no upload expected"),
    )

    assert (
        asyncio.run(
            recording_redaction.upload_raw_recording(_claims(), _VanishingPath())
        )
        is False
    )


def test_finish_upload_failure_marks_the_recording_failed(monkeypatch, tmp_path):
    statuses = []

    async def failing_upload(*_args, **_kwargs):
        return False

    async def finalize(*_args, **_kwargs):
        raise AssertionError("a failed upload must not be finalized")

    monkeypatch.setattr(session_runtime, "upload_raw_recording", failing_upload)
    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )

    session = _finish_session(_fake_recording(tmp_path))
    started_at = session.recording.started_at

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "upload_failed", "started_at": started_at},
        )
    ]


def test_finish_missing_local_file_marks_the_recording_missing(
    monkeypatch, tmp_path
):
    statuses = []

    async def uploaded(*_args, **_kwargs):
        raise AssertionError("a missing file must not be uploaded")

    async def finalize(*_args, **_kwargs):
        raise AssertionError("a missing file must not be finalized")

    monkeypatch.setattr(session_runtime, "upload_raw_recording", uploaded)
    monkeypatch.setattr(session_runtime, "finalize_recording", finalize)
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )

    session = _finish_session(
        _fake_recording(tmp_path, path=tmp_path / "missing.ogg", create=False)
    )
    started_at = session.recording.started_at

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "recording_missing", "started_at": started_at},
        )
    ]


def test_finish_upload_error_marks_the_recording_failed_and_keeps_tearing_down(
    monkeypatch, tmp_path
):
    statuses = []
    closed = []

    async def failing_upload(*_args, **_kwargs):
        raise OSError("storage down")

    monkeypatch.setattr(session_runtime, "upload_raw_recording", failing_upload)
    monkeypatch.setattr(
        session_runtime,
        "finalize_recording",
        lambda *_args, **_kwargs: pytest.fail("a failed upload must not be finalized"),
    )
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )

    session = _finish_session(_fake_recording(tmp_path))
    started_at = session.recording.started_at

    async def record_close(*_args, **_kwargs):
        closed.append(True)

    session.events = SimpleNamespace(
        close=lambda *_args, **_kwargs: None, aclose=record_close
    )

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "upload_failed", "started_at": started_at},
        )
    ]
    assert closed == [True]


def test_finish_uncertain_upload_failure_writes_one_terminal_status(
    monkeypatch, tmp_path
):
    statuses = []

    async def failing_upload(*_args, **_kwargs):
        return False

    monkeypatch.setattr(session_runtime, "upload_raw_recording", failing_upload)
    monkeypatch.setattr(
        session_runtime,
        "finalize_recording",
        lambda *_args, **_kwargs: pytest.fail("a failed upload must not be finalized"),
    )
    monkeypatch.setattr(
        session_runtime,
        "write_recording_status",
        lambda _claims, status, **kwargs: statuses.append((status, kwargs)),
    )

    session = _finish_session(_fake_recording(tmp_path), uncertain=True)
    session.redaction_policy = RedactionPolicy.from_settings(
        {"recording": {"enabled": True}, "categories": [{"name": "email"}]}
    )
    started_at = session.recording.started_at

    asyncio.run(session_runtime._finish(session))

    assert statuses == [
        (
            session_runtime.STATUS_FAILED,
            {"reason": "upload_failed", "started_at": started_at},
        )
    ]
