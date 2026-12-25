"""Human-leg recording/transcript contracts for escalated Voice Agent calls."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from uuid import UUID

import pytest
from livekit.agents import stt

from app.features.langgraph.services.transcript_webhook_service import (
    compose_transcript_payload,
)
from app.features.redaction import RedactionPolicy
from voice_agent import human_leg_transcript as transcript_module
from voice_agent import session_runtime
from voice_agent.escalation.coordinator import TransferCoordinator
from voice_agent.escalation.models import TransferOutcome
from voice_agent.events import VoiceSessionEvents
from voice_agent.human_leg_transcript import (
    HumanLegTranscript,
    HumanLegUtterance,
    transfer_id_from_identity,
)
from voice_agent.metadata import VoiceJobClaims
from voice_agent.recording_redaction_batcher import RecordingRedactionBatcher
from voice_agent.stt_adapter import (
    build_human_leg_stt_request,
    human_leg_credential_binding,
)

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"


def _claims(mode: str = "live") -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=CONVERSATION_ID,
        mode=mode,
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


class _FakeStream:
    def __init__(self, text: str) -> None:
        self.text = text
        self.frames: list = []
        self.events: asyncio.Queue = asyncio.Queue()
        self.start_emitted = False
        self.input_ended = False
        self.flushes = 0
        self.closed = False

    def push_frame(self, frame) -> None:
        self.frames.append(frame)
        if not self.start_emitted:
            self.start_emitted = True
            self.events.put_nowait(stt.SpeechEvent(type=stt.SpeechEventType.START_OF_SPEECH))

    def flush(self) -> None:
        self.flushes += 1

    def end_input(self) -> None:
        if self.input_ended:
            return
        self.input_ended = True
        self.events.put_nowait(
            stt.SpeechEvent(
                type=stt.SpeechEventType.FINAL_TRANSCRIPT,
                alternatives=[stt.SpeechData(language="en", text=self.text)],
            )
        )
        self.events.put_nowait(None)

    def __aiter__(self):
        return self

    async def __anext__(self):
        event = await self.events.get()
        if event is None:
            raise StopAsyncIteration
        return event

    async def aclose(self) -> None:
        self.closed = True


class _FakeSTT:
    def __init__(
        self,
        texts: list[str],
        *,
        fail: bool = False,
        manual_flush: bool = False,
    ) -> None:
        self._texts = list(texts)
        self.fail = fail
        self.capabilities = SimpleNamespace(manual_flush=manual_flush)
        self.streams: list[_FakeStream] = []

    def stream(self) -> _FakeStream:
        if self.fail:
            raise RuntimeError("stt unavailable")
        text = self._texts.pop(0) if self._texts else "extra"
        stream = _FakeStream(text)
        self.streams.append(stream)
        return stream


class _Track:
    def __init__(self, sid: str) -> None:
        self.sid = sid
        self.kind = transcript_module.rtc.TrackKind.KIND_AUDIO


class _Publication:
    def __init__(self, track: _Track) -> None:
        self.track = track
        self.subscribed = True


class _Participant:
    def __init__(self, identity: str, track: _Track) -> None:
        self.identity = identity
        self.track_publications = {track.sid: _Publication(track)}


class _Room:
    def __init__(self, participants: list[_Participant]) -> None:
        self.remote_participants = {
            participant.identity: participant for participant in participants
        }
        self.handlers: dict[str, list] = {}

    def on(self, event: str, handler) -> None:
        self.handlers.setdefault(event, []).append(handler)

    def off(self, event: str, handler) -> None:
        handlers = self.handlers.get(event, [])
        if handler in handlers:
            handlers.remove(handler)


def _patch_audio_stream(monkeypatch):
    frame = transcript_module.rtc.AudioFrame.create(48_000, 1, 960)

    class _AudioStream:
        def __init__(self, *_args, **_kwargs) -> None:
            self._yielded = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._yielded:
                await asyncio.Event().wait()
            self._yielded = True
            return frame

        async def aclose(self) -> None:
            return None

    fake_rtc = SimpleNamespace(
        AudioStream=_AudioStream,
        AudioFrame=transcript_module.rtc.AudioFrame,
        TrackKind=transcript_module.rtc.TrackKind,
    )
    monkeypatch.setattr(transcript_module, "rtc", fake_rtc)


def test_human_leg_transcript_attributes_speakers_and_flushes_on_close(monkeypatch):
    _patch_audio_stream(monkeypatch)
    caller_track = _Track("track-caller")
    human_track = _Track("track-human")
    other_track = _Track("track-other")
    room = _Room(
        [
            _Participant("user-1", caller_track),
            _Participant("human-transfer-7", human_track),
            _Participant("user-2", other_track),
        ]
    )
    utterances: list[HumanLegUtterance] = []
    fake_stt = _FakeSTT(["caller words", "human words"])
    transcriber = HumanLegTranscript(
        room=room,
        caller_identity="user-1",
        human_identity="human-transfer-7",
        transfer_id="transfer-7",
        stt_provider=fake_stt,
        on_utterance=utterances.append,
        conversation_id=CONVERSATION_ID,
    )

    async def run():
        transcriber.start()
        await asyncio.sleep(0.05)
        await transcriber.aclose()

    asyncio.run(run())

    assert len(fake_stt.streams) == 2
    assert {(u.speaker, u.text) for u in utterances} == {
        ("caller", "caller words"),
        ("human", "human words"),
    }
    by_speaker = {u.speaker: u for u in utterances}
    assert by_speaker["caller"].participant_identity == "user-1"
    assert by_speaker["human"].participant_identity == "human-transfer-7"
    assert by_speaker["caller"].transfer_id == "transfer-7"
    assert by_speaker["caller"].stable_id == "human-leg:transfer-7:track-caller:1"
    assert by_speaker["human"].stable_id == "human-leg:transfer-7:track-human:1"
    assert all(u.ended_at >= u.started_at for u in utterances)
    assert all(stream.input_ended for stream in fake_stt.streams)
    assert all(len(stream.frames) >= 45 for stream in fake_stt.streams)
    assert room.handlers.get("track_subscribed") == []


class _FakeVadStream:
    def __init__(self) -> None:
        self.frames: list = []
        self.events: asyncio.Queue = asyncio.Queue()
        self.closed = False

    def push_frame(self, frame) -> None:
        self.frames.append(frame)
        if len(self.frames) == 1:
            self.events.put_nowait(
                SimpleNamespace(
                    type=transcript_module.VADEventType.END_OF_SPEECH
                )
            )

    def __aiter__(self):
        return self

    async def __anext__(self):
        event = await self.events.get()
        if event is None:
            raise StopAsyncIteration
        return event

    async def aclose(self) -> None:
        self.closed = True
        self.events.put_nowait(None)


class _FakeVAD:
    def __init__(self) -> None:
        self.streams: list[_FakeVadStream] = []

    def stream(self) -> _FakeVadStream:
        stream = _FakeVadStream()
        self.streams.append(stream)
        return stream


def test_human_leg_transcript_flushes_manual_flush_stt_on_vad_speech_end(
    monkeypatch,
):
    _patch_audio_stream(monkeypatch)
    track = _Track("track-caller")
    room = _Room([_Participant("user-1", track)])
    utterances: list[HumanLegUtterance] = []
    fake_stt = _FakeSTT(["caller words"], manual_flush=True)
    fake_vad = _FakeVAD()
    transcriber = HumanLegTranscript(
        room=room,
        caller_identity="user-1",
        human_identity="human-transfer-7",
        transfer_id="transfer-7",
        stt_provider=fake_stt,
        on_utterance=utterances.append,
        conversation_id=CONVERSATION_ID,
        vad_provider=fake_vad,
    )

    async def run():
        transcriber.start()
        await asyncio.sleep(0.05)
        await transcriber.aclose()

    asyncio.run(run())

    assert len(fake_vad.streams) == 1
    assert fake_vad.streams[0].frames
    assert fake_stt.streams[0].flushes >= 1
    assert fake_vad.streams[0].closed is True
    assert [u.text for u in utterances] == ["caller words"]


def test_human_leg_transcript_survives_stt_construction_failure(monkeypatch):
    _patch_audio_stream(monkeypatch)
    track = _Track("track-caller")
    room = _Room([_Participant("user-1", track)])
    transcriber = HumanLegTranscript(
        room=room,
        caller_identity="user-1",
        human_identity="human-transfer-7",
        transfer_id="transfer-7",
        stt_provider=_FakeSTT([], fail=True),
        on_utterance=lambda _utterance: pytest.fail("no utterance expected"),
    )

    async def run():
        transcriber.start()
        await transcriber.aclose()

    asyncio.run(run())


def test_human_leg_transcript_runs_when_a_track_subscribes_later(monkeypatch):
    _patch_audio_stream(monkeypatch)
    caller_track = _Track("track-caller")
    room = _Room([_Participant("user-1", caller_track)])
    utterances: list[HumanLegUtterance] = []
    fake_stt = _FakeSTT(["caller words", "later human"])
    transcriber = HumanLegTranscript(
        room=room,
        caller_identity="user-1",
        human_identity="human-transfer-7",
        transfer_id="transfer-7",
        stt_provider=fake_stt,
        on_utterance=utterances.append,
    )

    async def run():
        transcriber.start()
        human_track = _Track("track-human-late")
        room.handlers["track_subscribed"][0](
            human_track,
            _Publication(human_track),
            _Participant("human-transfer-7", human_track),
        )
        await asyncio.sleep(0.05)
        await transcriber.aclose()

    asyncio.run(run())

    assert {u.speaker for u in utterances} == {"caller", "human"}


def test_transfer_id_from_identity_parses_the_gateway_identity():
    assert transfer_id_from_identity("human-transfer-9") == "transfer-9"
    assert transfer_id_from_identity("human") == ""
    assert transfer_id_from_identity(None) == ""


def test_build_human_leg_stt_request_uses_pipeline_stt_first():
    request = build_human_leg_stt_request(
        _claims(),
        {
            "agentName": "Support",
            "stt": {"provider": "elevenlabs", "model": "scribe_v2_realtime"},
            "realtime": {
                "provider": "openai",
                "credentialName": "cred-1",
            },
        },
    )

    assert request is not None
    assert request.provider == "elevenlabs"
    assert request.model == "scribe_v2_realtime"


def test_build_human_leg_stt_request_derives_from_the_realtime_provider():
    openai_request = build_human_leg_stt_request(
        _claims(),
        {
            "agentName": "Support",
            "engineMode": "realtime",
            "realtime": {
                "provider": "openai",
                "model": "gpt-realtime",
                "credentialName": "cred-openai",
            },
        },
    )
    gemini_request = build_human_leg_stt_request(
        _claims(),
        {
            "agentName": "Support",
            "engineMode": "realtime",
            "realtime": {
                "provider": "googlegemini",
                "model": "gemini-2.5-flash-native-audio-preview",
                "credentialName": "cred-gemini",
            },
        },
    )
    azure_request = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "realtime": {
                "provider": "azure",
                "model": "gpt-realtime",
                "credentialName": "cred-azure",
            }
        },
    )
    no_credential = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "realtime": {"provider": "openai", "model": "gpt-realtime"},
        },
    )
    realtime_with_fallback_stt = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "stt": {"provider": "elevenlabs", "model": "scribe_v2_realtime"},
            "realtime": {"provider": "azure", "credentialName": "cred-azure"},
        },
    )
    realtime_without_realtime_provider = build_human_leg_stt_request(
        _claims(),
        {
            "engineMode": "realtime",
            "stt": {"provider": "elevenlabs", "model": "scribe_v2_realtime"},
            "realtime": {},
        },
    )

    assert openai_request is not None
    assert openai_request.provider == "openai"
    assert openai_request.model == "gpt-4o-mini-transcribe"
    assert openai_request.credential_name == "cred-openai"
    assert openai_request.ref_id == str(FLOW_ID)
    assert gemini_request is not None
    assert gemini_request.provider == "gemini"
    assert gemini_request.model == "gemini-3.5-transcribe-live"
    assert azure_request is None
    assert no_credential is None
    assert realtime_with_fallback_stt is not None
    assert realtime_with_fallback_stt.provider == "elevenlabs"
    assert realtime_without_realtime_provider is not None
    assert realtime_without_realtime_provider.provider == "elevenlabs"


def test_human_leg_credential_binding_follows_the_realtime_derived_path():
    assert human_leg_credential_binding(
        {
            "engineMode": "realtime",
            "realtime": {
                "provider": "openai",
                "model": "gpt-realtime",
                "credentialName": "cred-openai",
            },
        }
    ) == ("gpt-realtime", "realtime")
    assert human_leg_credential_binding(
        {
            "engineMode": "realtime",
            "realtime": {
                "provider": "googlegemini",
                "model": "gemini/gemini-2.5-flash-native-audio-preview",
                "credentialName": "cred-gemini",
            },
        }
    ) == ("gemini-2.5-flash-native-audio-preview", "realtime")
    assert (
        human_leg_credential_binding(
            {
                "stt": {"provider": "elevenlabs", "model": "scribe_v2_realtime"},
                "realtime": {
                    "provider": "openai",
                    "model": "gpt-realtime",
                    "credentialName": "cred-openai",
                },
            }
        )
        is None
    )
    assert (
        human_leg_credential_binding(
            {
                "engineMode": "realtime",
                "realtime": {
                    "provider": "azure",
                    "model": "gpt-realtime",
                    "credentialName": "cred-azure",
                },
            }
        )
        is None
    )
    assert (
        human_leg_credential_binding(
            {
                "engineMode": "realtime",
                "realtime": {
                    "provider": "openai",
                    "model": "gpt-realtime",
                },
            }
        )
        is None
    )
    assert (
        human_leg_credential_binding(
            {
                "engineMode": "realtime",
                "realtime": {
                    "provider": "openai",
                    "credentialName": "cred-openai",
                },
            }
        )
        is None
    )


def test_human_leg_transcript_reattaches_the_same_track_after_reader_ends(
    monkeypatch,
):
    frame = transcript_module.rtc.AudioFrame.create(48_000, 1, 960)
    stream_count = 0

    class _AudioStream:
        def __init__(self, *_args, **_kwargs) -> None:
            nonlocal stream_count
            stream_count += 1
            self._ends = stream_count == 1
            self._yielded = False

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._yielded:
                if self._ends:
                    raise StopAsyncIteration
                await asyncio.Event().wait()
            self._yielded = True
            return frame

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr(
        transcript_module,
        "rtc",
        SimpleNamespace(
            AudioStream=_AudioStream,
            AudioFrame=transcript_module.rtc.AudioFrame,
            TrackKind=transcript_module.rtc.TrackKind,
        ),
    )
    track = _Track("track-caller")
    room = _Room([_Participant("user-1", track)])
    utterances: list[HumanLegUtterance] = []
    fake_stt = _FakeSTT(["first words", "second words"])
    transcriber = HumanLegTranscript(
        room=room,
        caller_identity="user-1",
        human_identity="human-transfer-7",
        transfer_id="transfer-7",
        stt_provider=fake_stt,
        on_utterance=utterances.append,
        conversation_id=CONVERSATION_ID,
    )

    async def run():
        transcriber.start()
        for _ in range(100):
            await asyncio.sleep(0.01)
            if "track-caller" not in transcriber._captures and len(utterances) == 1:
                break
        assert "track-caller" not in transcriber._captures
        assert [u.text for u in utterances] == ["first words"]
        room.handlers["track_subscribed"][0](
            _Track("track-caller"),
            _Publication(track),
            _Participant("user-1", track),
        )
        assert "track-caller" in transcriber._captures
        await asyncio.sleep(0.05)
        await transcriber.aclose()

    asyncio.run(run())

    assert [u.text for u in utterances] == ["first words", "second words"]
    assert [u.stable_id for u in utterances] == [
        "human-leg:transfer-7:track-caller:1",
        "human-leg:transfer-7:track-caller:2",
    ]
    assert transcriber._captures == {}


class _FakeWriter:
    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.flush_count = 0

    def add(self, role, text, message_id=None, timing=None, turn_id=None, interrupted=None, metadata=None):
        self.rows.append(
            {
                "role": role,
                "text": text,
                "message_id": message_id,
                "metadata": metadata,
            }
        )

    async def flush(self) -> None:
        self.flush_count += 1

    async def aclose(self) -> None:
        return None


class _FakeHumanLegTranscript:
    instances: list["_FakeHumanLegTranscript"] = []

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.started = False
        self.closed = False
        _FakeHumanLegTranscript.instances.append(self)

    def start(self) -> None:
        self.started = True

    async def aclose(self) -> None:
        self.closed = True


def test_writer_merges_human_leg_metadata_into_the_user_row():
    from voice_agent.persistence import VoiceRealtimeTranscriptWriter

    writer = VoiceRealtimeTranscriptWriter(_claims(), {})
    writer._task = object()
    extra = {
        "voice_speaker": "human",
        "voice_handoff_transcript": {
            "transferId": "transfer-3",
            "speaker": "human",
            "participant": "human-transfer-3",
        },
    }

    writer.add(
        "user",
        "I can take it from here.",
        "human-leg:transfer-3:track-human:1",
        metadata=extra,
    )
    writer.add(
        "user",
        "I can take it from here.",
        "human-leg:transfer-3:track-human:1",
        metadata=extra,
    )

    assert writer._queue.qsize() == 1
    message, metadata, _settings = writer._queue.get_nowait()
    assert message.content == "I can take it from here."
    assert message.id == "human-leg:transfer-3:track-human:1"
    assert metadata == extra


def test_session_human_leg_transcript_persists_attributed_rows_and_redaction(
    monkeypatch,
):
    _FakeHumanLegTranscript.instances = []
    monkeypatch.setattr(
        session_runtime, "build_human_leg_stt_request", lambda *_args: object()
    )
    monkeypatch.setattr(session_runtime, "build_stt", lambda **_kwargs: object())
    monkeypatch.setattr(
        session_runtime, "HumanLegTranscript", _FakeHumanLegTranscript
    )
    writer = _FakeWriter()
    windows: list[tuple[float, float, str]] = []
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(room=object()),
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user-1",
    )
    session.vad = object()
    session.handoff_transcript_writer = writer
    session.recording_started_at = 100.0
    session.recording_redaction_active = True
    session.recording_redaction_batcher = SimpleNamespace(
        add_window=lambda start_s, end_s, text: windows.append((start_s, end_s, text))
    )

    async def run():
        await session.start_human_leg_transcript(
            transfer_id="transfer-3", human_identity="human-transfer-3"
        )

    asyncio.run(run())

    [transcriber] = _FakeHumanLegTranscript.instances
    assert transcriber.started is True
    assert transcriber.kwargs["transfer_id"] == "transfer-3"
    assert transcriber.kwargs["human_identity"] == "human-transfer-3"
    assert transcriber.kwargs["caller_identity"] == "user-1"

    transcriber.kwargs["on_utterance"](
        HumanLegUtterance(
            speaker="human",
            text="I can take it from here.",
            started_at=110.0,
            ended_at=115.0,
            transfer_id="transfer-3",
            participant_identity="human-transfer-3",
            stable_id="human-leg:transfer-3:track-human:1",
        )
    )
    transcriber.kwargs["on_utterance"](
        HumanLegUtterance(
            speaker="caller",
            text="Thanks.",
            started_at=116.0,
            ended_at=118.0,
            transfer_id="transfer-3",
            participant_identity="user-1",
            stable_id="human-leg:transfer-3:track-caller:1",
        )
    )

    assert [row["role"] for row in writer.rows] == ["user", "user"]
    assert writer.rows[0]["message_id"] == "human-leg:transfer-3:track-human:1"
    assert writer.rows[0]["metadata"] == {
        "voice_speaker": "human",
        "voice_handoff_transcript": {
            "transferId": "transfer-3",
            "speaker": "human",
            "participant": "human-transfer-3",
        },
    }
    assert writer.rows[1]["metadata"]["voice_speaker"] == "caller"
    assert writer.rows[1]["metadata"]["voice_handoff_transcript"]["participant"] == "user-1"
    assert windows == [
        (10.0, 15.0, "I can take it from here."),
        (16.0, 18.0, "Thanks."),
    ]

    async def stop():
        await session.stop_human_leg_transcript(flush_writer=True)

    asyncio.run(stop())

    assert transcriber.closed is True
    assert writer.flush_count == 1
    assert session.human_leg_transcript is None


def test_session_human_leg_transcript_skips_cleanly_without_stt(monkeypatch):
    monkeypatch.setattr(
        session_runtime, "build_human_leg_stt_request", lambda *_args: None
    )
    monkeypatch.setattr(
        session_runtime,
        "HumanLegTranscript",
        lambda **_kwargs: pytest.fail("no transcriber expected"),
    )
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(room=object()),
        claims=_claims(),
        agent_settings={},
        started_at=0.0,
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user-1",
    )

    asyncio.run(
        session.start_human_leg_transcript(
            transfer_id="transfer-3", human_identity="human-transfer-3"
        )
    )

    assert session.human_leg_transcript is None
    assert session.human_leg_stt_warned is True


def test_session_human_leg_transcript_uses_the_realtime_credential_binding(
    monkeypatch,
):
    from app.features.litellm.core.credentials import CredentialResolution
    from livekit.plugins import openai
    from voice_agent import stt_adapter

    _FakeHumanLegTranscript.instances = []
    calls: list[tuple] = []

    def resolve(provider, credential_name, user, *, model=None, capability=None):
        calls.append((provider, credential_name, model, capability))
        if (model, capability) != ("gpt-realtime", "realtime"):
            raise RuntimeError(
                "tenant credential is not authorized for an stt model call"
            )
        return CredentialResolution(
            kwargs={"api_key": "realtime-key"},
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    monkeypatch.setattr(stt_adapter, "resolve_credentials", resolve)
    monkeypatch.setattr(
        session_runtime, "HumanLegTranscript", _FakeHumanLegTranscript
    )
    session = session_runtime.VoiceSession(
        ctx=SimpleNamespace(room=object()),
        claims=_claims(),
        agent_settings={
            "agentName": "Support",
            "engineMode": "realtime",
            "realtime": {
                "provider": "openai",
                "model": "gpt-realtime",
                "credentialName": "cred-openai",
            },
        },
        started_at=0.0,
        events=VoiceSessionEvents(CONVERSATION_ID),
        lifecycle=SimpleNamespace(),
        caller_identity="user-1",
    )
    session.vad = object()
    session.handoff_transcript_writer = _FakeWriter()

    async def run():
        await session.start_human_leg_transcript(
            transfer_id="transfer-3", human_identity="human-transfer-3"
        )
        await session.stop_human_leg_transcript(flush_writer=False)

    asyncio.run(run())

    assert calls == [("openai", "cred-openai", "gpt-realtime", "realtime")]
    [transcriber] = _FakeHumanLegTranscript.instances
    assert transcriber.started is True
    stt_provider = transcriber.kwargs["stt_provider"]
    assert isinstance(stt_provider, openai.STT)
    assert stt_provider.model == "gpt-4o-mini-transcribe"


def test_coordinator_starts_human_leg_transcript_after_entering_passive_mode():
    calls: list[object] = []

    class _Session:
        def __init__(self) -> None:
            self.agent_settings = {
                "escalation": {
                    "enabled": True,
                    "rules": [
                        {
                            "id": "rule-1",
                            "type": "phone",
                            "label": "Billing",
                            "condition": "Caller asks for billing",
                            "phone": {"number": "+60123456789"},
                        }
                    ],
                }
            }
            self.claims = _claims()
            self.events = SimpleNamespace(
                escalation_dialing=lambda *args, **kwargs: calls.append(
                    ("dialing", args, kwargs)
                ),
                escalation_connected=lambda *args, **kwargs: calls.append(
                    ("connected", args, kwargs)
                ),
            )
            self.caller_identity = "user-1"
            self.agent_session = None
            self.spoken: list[str] = []

        def __getattr__(self, name):
            if name.startswith("__"):
                raise AttributeError(name)

            def record(*args, **kwargs) -> None:
                return None

            return record

        def speak_verbatim(self, text: str) -> None:
            self.spoken.append(text)

        def enter_passive_mode(self) -> None:
            calls.append("passive")

        async def start_human_leg_transcript(
            self, *, transfer_id=None, human_identity=None
        ) -> None:
            calls.append(("start", transfer_id, human_identity))

    session = _Session()
    coordinator = TransferCoordinator(session)

    class _Handler:
        human_identity = "human-transfer-9"

        async def transfer(self, *_args, **_kwargs):
            return TransferOutcome(True, "connected", "phone")

    coordinator._handler = _Handler()

    async def run():
        return await coordinator.transfer("Caller asks for billing", "rule-1")

    outcome = asyncio.run(run())

    assert outcome.ok is True
    assert calls[0][0] == "dialing"
    assert calls[1][0] == "connected"
    assert calls[2:] == ["passive", ("start", "transfer-9", "human-transfer-9")]


def test_human_left_stops_the_transcriber_before_restoring_caller_audio():
    order: list[object] = []

    async def escalation_human_left() -> None:
        order.append("audio_restored")

    async def stop_human_leg_transcript(*, flush_writer: bool) -> None:
        order.append(("transcriber_stopped", flush_writer))

    session = SimpleNamespace(
        escalation=SimpleNamespace(
            is_connected=True, human_left=escalation_human_left
        ),
        claims=_claims(),
        cancel_human_handoff_timer=lambda: order.append("timer_cancelled"),
        stop_human_leg_transcript=stop_human_leg_transcript,
        pre_passive_agent=None,
        agent_session=None,
        events=SimpleNamespace(human_resumed=lambda: order.append("resumed")),
        speak_verbatim=lambda text: order.append(("speak", text)),
    )

    asyncio.run(
        session_runtime.VoiceSession.human_left(
            session, reason="participant_disconnected"
        )
    )

    assert order[:3] == [
        "timer_cancelled",
        ("transcriber_stopped", True),
        "audio_restored",
    ]
    assert order[3] == "resumed"


def test_compose_transcript_payload_carries_human_speaker_metadata():
    conversation = SimpleNamespace(
        id=CONVERSATION_ID, flow_version_id=FLOW_VERSION_ID
    )
    messages = [
        SimpleNamespace(
            role="assistant",
            content="A person handled this call.",
            message_metadata={
                "human_handoff": True,
                "voice_handoff_transfer_id": "transfer-3",
            },
        ),
        SimpleNamespace(
            role="user",
            content="Hello",
            message_metadata={
                "voice_speaker": "human",
                "voice_handoff_transcript": {
                    "transferId": "transfer-3",
                    "speaker": "human",
                    "participant": "human-transfer-3",
                },
            },
        ),
    ]

    payload = compose_transcript_payload(conversation, messages)

    assert payload["transcript"] == [
        {
            "role": "assistant",
            "content": "A person handled this call.",
            "human_handoff": True,
            "voice_handoff_transfer_id": "transfer-3",
        },
        {
            "role": "user",
            "content": "Hello",
            "voice_speaker": "human",
            "voice_handoff_transcript": {
                "transferId": "transfer-3",
                "speaker": "human",
                "participant": "human-transfer-3",
            },
        },
    ]
