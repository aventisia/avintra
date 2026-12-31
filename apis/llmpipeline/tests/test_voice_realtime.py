"""Realtime voice adapter and runtime tests for #373 (Phase 5, slice 2).

The LiveKit provider plugins and the AgentSession are faked, so these tests
cover the provider factory, its rejection paths, the realtime greeting, and the
published event contract without a provider key, database, or room.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_realtime.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest
from google.genai import types as google_types
from livekit.agents import llm
from openai.types.beta.realtime.session import TurnDetection

import voice_agent.realtime_adapters as realtime_adapters
from app.features.langgraph.schemas.skill_schema import SkillConfig
from voice_agent import call_control, chat_bridge, session_runtime
from voice_agent.contracts import (
    ERROR_CODE_CREDENTIALS_UNAVAILABLE,
    ERROR_CODE_INVALID_CONFIG,
    ERROR_CODE_UNSUPPORTED_PROVIDER,
    ERROR_CODE_UPSTREAM,
    WS_CLOSE_BAD_CONFIG,
    WS_CLOSE_FORBIDDEN,
    WS_CLOSE_NORMAL,
    WS_CLOSE_UPSTREAM_FAILURE,
)
from voice_agent.metadata import VoiceJobClaims
from voice_agent.realtime_adapters import (
    RealtimeConfigurationError,
    build_realtime_model,
    normalize_realtime_provider,
)
from voice_agent.session_runtime import run_session
from voice_agent.tool_bridge import KNOWLEDGE_SYSTEM_INSTRUCTION
from .voice_test_helpers import (
    FLOW_ID,
    TENANT_ID,
    USER_ID,
    FakeConversationLifecycle,
    voice_claims,
)

SPOKEN_STYLE_GUIDANCE = (
    "Use short, plain spoken sentences. No Markdown or formatting. Write emails, "
    "phone numbers, URLs, and codes exactly as written."
)

USER = SimpleNamespace(user_id=USER_ID, tenant_id=TENANT_ID)


def _claims(*, mode: str = "test") -> VoiceJobClaims:
    return voice_claims(mode=mode)


def _realtime_settings(**overrides) -> dict:
    settings = {
        "agentName": "Support Agent",
        "engineMode": "realtime",
        "firstSpeaker": "ai",
        "introduction": "Hi Alice from Acme.",
        "callRecordingConsentRequired": False,
        "realtime": {
            "provider": "openai",
            "model": "gpt-realtime",
            "credentialName": "voice-key",
        },
        "ttsVoice": {"language": "en-US", "voice": "Alloy", "speed": 1.1},
        "persona": {"systemPrompt": "Goal:\nHelp the caller."},
        "spokenStyleGuidance": SPOKEN_STYLE_GUIDANCE,
        "tools": [],
        "knowledgeBase": {"names": []},
        "skills": [],
        "memory": {},
    }
    settings.update(overrides)
    return settings


# ---------------------------------------------------------------------------
# Provider factory
# ---------------------------------------------------------------------------


class _FakeRealtimeModel:
    instances: list["_FakeRealtimeModel"] = []

    def __init__(self, **options) -> None:
        self.options = options
        self.azure = False
        _FakeRealtimeModel.instances.append(self)

    @classmethod
    def with_azure(cls, **options) -> "_FakeRealtimeModel":
        instance = cls(**options)
        instance.azure = True
        return instance


@pytest.fixture(autouse=True)
def fake_plugins(monkeypatch):
    _FakeRealtimeModel.instances = []
    monkeypatch.delenv(realtime_adapters.TURN_DETECTION_ENV, raising=False)
    monkeypatch.setattr(
        realtime_adapters.openai.realtime, "RealtimeModel", _FakeRealtimeModel
    )
    monkeypatch.setattr(
        realtime_adapters.google.beta.realtime, "RealtimeModel", _FakeRealtimeModel
    )
    return _FakeRealtimeModel.instances


def _resolver(monkeypatch, **credentials):
    calls: list[tuple] = []

    def resolve(provider, credential_name, user, **_kwargs):
        calls.append((provider, credential_name, user))
        return realtime_adapters.CredentialResolution(
            kwargs=credentials,
            uses_platform_credentials=False,
            credential_name=credential_name,
        )

    monkeypatch.setattr(realtime_adapters, "resolve_credentials", resolve)
    return calls


def _model(**overrides) -> SimpleNamespace:
    return SimpleNamespace(**overrides)


def test_openai_realtime_model_uses_the_resolved_credentials(monkeypatch, fake_plugins):
    calls = _resolver(
        monkeypatch, api_key="sk-voice", api_base="https://proxy.example/v1"
    )

    model = build_realtime_model(_realtime_settings(), USER)

    [built] = fake_plugins
    assert built.options == {
        "model": "gpt-realtime",
        "api_key": "sk-voice",
        "base_url": "https://proxy.example/v1",
        "voice": "Alloy",
        "speed": 1.1,
        "turn_detection": TurnDetection(
            type="server_vad",
            threshold=0.5,
            prefix_padding_ms=300,
            silence_duration_ms=300,
            create_response=True,
            interrupt_response=True,
        ),
    }
    assert calls == [("openai", "voice-key", USER)]
    assert model is built


def test_azure_realtime_model_uses_the_deployment_and_legacy_version(
    monkeypatch, fake_plugins
):
    _resolver(
        monkeypatch,
        api_key="azure-key",
        api_base="https://contoso.openai.azure.com",
        api_version="2024-10-01-preview",
    )
    settings = _realtime_settings(
        realtime={
            "provider": "azure",
            "model": "gpt-realtime",
            "credentialName": "azure-key",
        }
    )

    build_realtime_model(settings, USER)

    [built] = fake_plugins
    assert built.azure is True
    assert built.options == {
        "azure_deployment": "gpt-realtime",
        "api_key": "azure-key",
        "base_url": "https://contoso.openai.azure.com",
        "voice": "Alloy",
        "speed": 1.1,
        "api_version": "2024-10-01-preview",
    }


def test_gemini_alias_builds_the_google_plugin(monkeypatch, fake_plugins):
    calls = _resolver(monkeypatch, api_key="google-key")
    settings = _realtime_settings(
        realtime={
            "provider": "googlegemini",
            "model": "gemini-live-2.5-flash-native-audio",
            "credentialName": "google-key",
        }
    )

    build_realtime_model(settings, USER)

    [built] = fake_plugins
    assert built.options == {
        "model": "gemini-live-2.5-flash-native-audio",
        "api_key": "google-key",
        "api_version": "v1beta",
        "voice": "Alloy",
        "realtime_input_config": google_types.RealtimeInputConfig(
            automatic_activity_detection=google_types.AutomaticActivityDetection(
                silence_duration_ms=300,
                prefix_padding_ms=300,
                start_of_speech_sensitivity=(
                    google_types.StartSensitivity.START_SENSITIVITY_HIGH
                ),
                end_of_speech_sensitivity=(
                    google_types.EndSensitivity.END_SENSITIVITY_HIGH
                ),
            )
        ),
    }
    assert calls[0][0] == "gemini"


def test_gemini_voice_is_capitalized_for_the_live_api(monkeypatch, fake_plugins):
    _resolver(monkeypatch, api_key="google-key")
    settings = _realtime_settings(
        realtime={
            "provider": "googlegemini",
            "model": "gemini/gemini-3.1-flash-live-preview",
            "credentialName": "google-key",
        },
        ttsVoice={"language": "en", "voice": "journey", "speed": 1},
    )

    build_realtime_model(settings, USER)

    [built] = fake_plugins
    assert built.options["voice"] == "Journey"


def test_openai_semantic_high_turn_detection_profile_is_opt_in(
    monkeypatch, fake_plugins
):
    _resolver(monkeypatch, api_key="sk-voice")
    monkeypatch.setenv(realtime_adapters.TURN_DETECTION_ENV, "semantic_high")

    build_realtime_model(_realtime_settings(), USER)

    [built] = fake_plugins
    turn_detection = built.options["turn_detection"]
    assert turn_detection.type == "semantic_vad"
    assert turn_detection.eagerness == "high"


def test_openai_server_300_profile_shortens_the_silence_window(
    monkeypatch, fake_plugins
):
    _resolver(monkeypatch, api_key="sk-voice")
    monkeypatch.setenv(realtime_adapters.TURN_DETECTION_ENV, "server_300")

    build_realtime_model(_realtime_settings(), USER)

    [built] = fake_plugins
    turn_detection = built.options["turn_detection"]
    assert turn_detection.type == "server_vad"
    assert turn_detection.silence_duration_ms == 300
    assert turn_detection.prefix_padding_ms == 300


def test_the_tuned_turn_detection_is_the_default(monkeypatch, fake_plugins):
    _resolver(monkeypatch, api_key="sk-voice")

    build_realtime_model(_realtime_settings(), USER)

    [built] = fake_plugins
    turn_detection = built.options["turn_detection"]
    assert turn_detection.type == "server_vad"
    assert turn_detection.silence_duration_ms == 300
    assert turn_detection.prefix_padding_ms == 300


def test_invalid_turn_detection_profile_keeps_the_plugin_default(
    monkeypatch, fake_plugins
):
    _resolver(monkeypatch, api_key="sk-voice")
    monkeypatch.setenv(realtime_adapters.TURN_DETECTION_ENV, "aggressive")

    build_realtime_model(_realtime_settings(), USER)

    [built] = fake_plugins
    assert "turn_detection" not in built.options


def test_gemini_turn_detection_sets_automatic_activity_detection(
    monkeypatch, fake_plugins
):
    _resolver(monkeypatch, api_key="google-key")
    monkeypatch.setenv(realtime_adapters.TURN_DETECTION_ENV, "server_300")
    settings = _realtime_settings(
        realtime={
            "provider": "googlegemini",
            "model": "gemini-live-2.5-flash-native-audio",
            "credentialName": "google-key",
        }
    )

    build_realtime_model(settings, USER)

    [built] = fake_plugins
    detection = built.options["realtime_input_config"].automatic_activity_detection
    assert detection.silence_duration_ms == 300
    assert detection.prefix_padding_ms == 300
    assert (
        detection.start_of_speech_sensitivity
        == google_types.StartSensitivity.START_SENSITIVITY_HIGH
    )
    assert (
        detection.end_of_speech_sensitivity
        == google_types.EndSensitivity.END_SENSITIVITY_HIGH
    )


@pytest.mark.parametrize(
    ("provider", "stored", "expected"),
    [
        ("openai", "openai/gpt-realtime", "gpt-realtime"),
        (
            "googlegemini",
            "gemini/gemini-3.1-flash-live-preview",
            "gemini-3.1-flash-live-preview",
        ),
        ("openai", "gpt-realtime", "gpt-realtime"),
        ("openai", "custom/gpt-realtime", "custom/gpt-realtime"),
    ],
)
def test_litellm_model_prefixes_are_stripped_for_the_provider_plugin(
    monkeypatch, fake_plugins, provider, stored, expected
):
    _resolver(monkeypatch, api_key="provider-key")
    settings = _realtime_settings(
        realtime={
            "provider": provider,
            "model": stored,
            "credentialName": "provider-key",
        }
    )

    build_realtime_model(settings, USER)

    [built] = fake_plugins
    assert built.options["model"] == expected


def test_unknown_provider_is_rejected_before_any_credential_or_plugin(
    monkeypatch, fake_plugins
):
    calls = _resolver(monkeypatch, api_key="unused")
    settings = _realtime_settings(
        realtime={"provider": "xai", "model": "grok-voice-latest"}
    )

    with pytest.raises(RealtimeConfigurationError) as rejected:
        build_realtime_model(settings, USER)

    assert rejected.value.code == ERROR_CODE_UNSUPPORTED_PROVIDER
    assert calls == []
    assert fake_plugins == []


def test_missing_model_is_rejected_as_invalid_config(monkeypatch, fake_plugins):
    calls = _resolver(monkeypatch, api_key="unused")
    settings = _realtime_settings(
        realtime={"provider": "openai", "model": "",
                  "credentialName": "voice-key"}
    )

    with pytest.raises(RealtimeConfigurationError) as rejected:
        build_realtime_model(settings, USER)

    assert rejected.value.code == ERROR_CODE_INVALID_CONFIG
    assert calls == []


def test_a_credential_less_setup_is_rejected_as_credentials_unavailable(
    monkeypatch, fake_plugins
):
    calls = _resolver(monkeypatch, api_key="platform-key")
    settings = _realtime_settings(
        realtime={"provider": "openai", "model": "gpt-realtime",
                  "credentialName": None}
    )

    with pytest.raises(RealtimeConfigurationError) as rejected:
        build_realtime_model(settings, USER)

    assert rejected.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    assert calls == []
    assert fake_plugins == []


def test_unresolvable_credential_is_rejected_as_credentials_unavailable(
    monkeypatch, fake_plugins
):
    def resolve(*_args, **_kwargs):
        raise RuntimeError("vault unavailable")

    monkeypatch.setattr(realtime_adapters, "resolve_credentials", resolve)

    with pytest.raises(RealtimeConfigurationError) as rejected:
        build_realtime_model(_realtime_settings(), USER)

    assert rejected.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    assert fake_plugins == []


def test_azure_without_an_endpoint_is_rejected(monkeypatch, fake_plugins):
    _resolver(monkeypatch, api_key="azure-key")
    settings = _realtime_settings(
        realtime={"provider": "azure", "model": "gpt-realtime",
                  "credentialName": "azure-key"}
    )

    with pytest.raises(RealtimeConfigurationError) as rejected:
        build_realtime_model(settings, USER)

    assert rejected.value.code == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    assert fake_plugins == []


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ("openai", "openai"),
        ("OpenAI", "openai"),
        ("azure", "azure"),
        ("gemini", "gemini"),
        ("googlegemini", "gemini"),
        ("google_gemini", "gemini"),
        ("google", "gemini"),
        ("googleai", "gemini"),
        ("xai", ""),
        ("ultravox", ""),
        (None, ""),
    ],
)
def test_provider_normalization_matches_the_publish_allowlist(stored, expected):
    assert normalize_realtime_provider(stored) == expected


# ---------------------------------------------------------------------------
# Fake room, job context, and persistence
# ---------------------------------------------------------------------------


class _FakeLocalParticipant:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def publish_data(self, data: bytes, *, reliable=True, topic=None, **_kwargs):
        self.published.append(
            {
                "payload": json.loads(data.decode("utf-8")),
                "reliable": reliable,
                "topic": topic,
            }
        )


class _FakeRoom:
    def __init__(self) -> None:
        self.name = "voice-room"
        self.handlers: dict[str, object] = {}
        self.local_participant = _FakeLocalParticipant()

    def on(self, event: str, callback) -> None:
        self.handlers[event] = callback


class _FakeJobContext:
    def __init__(self) -> None:
        self.room = _FakeRoom()
        self.proc = SimpleNamespace(userdata={"vad": object()})
        self.caller = SimpleNamespace(identity=f"user-{USER_ID}")
        self.connected: list[dict] = []
        self.participant_requests: list[str] = []
        self.shutdowns: list[str] = []
        self.shutdown_callbacks: list = []
        self.deleted_rooms = 0

    async def connect(self, **kwargs) -> None:
        self.connected.append(kwargs)

    async def wait_for_participant(self, *, identity: str):
        self.participant_requests.append(identity)
        return self.caller

    def add_shutdown_callback(self, callback) -> None:
        self.shutdown_callbacks.append(callback)

    def shutdown(self, reason: str) -> None:
        self.shutdowns.append(reason)

    async def delete_room(self) -> None:
        self.deleted_rooms += 1


class _FakeTurnTimingRecorder:
    instances: list["_FakeTurnTimingRecorder"] = []

    def __init__(self, claims: VoiceJobClaims) -> None:
        self.claims = claims
        self.turns: list[tuple[int, dict]] = []
        self.instances.append(self)

    async def __call__(self, turn_id: int, timing: dict) -> None:
        self.turns.append((turn_id, timing))


class _FakeTranscriptWriter:
    instances: list["_FakeTranscriptWriter"] = []

    def __init__(self, claims: VoiceJobClaims, agent_settings: dict) -> None:
        self.claims = claims
        self.agent_settings = agent_settings
        self.items: list[tuple[str, str, str | None, dict | None, int | None]] = []
        self.started = False
        self.closed = False
        self.instances.append(self)

    def start(self) -> None:
        self.started = True

    def add(
        self, role, text, message_id=None, timing=None, turn_id=None, interrupted=None
    ) -> None:
        self.items.append((role, text, message_id, timing, turn_id))

    async def flush(self) -> None:
        return None

    def add_tool_call(self, tool_call) -> None:
        self.items.append(("tool", tool_call.get("name", ""), None, tool_call, tool_call.get("turnId")))

    async def aclose(self) -> None:
        self.closed = True


class _FakeUsageRecorder:
    instances: list["_FakeUsageRecorder"] = []

    def __init__(self, claims: VoiceJobClaims, agent_settings: dict) -> None:
        self.claims = claims
        self.agent_settings = agent_settings
        self.metrics: list[object] = []
        self.flushes = 0
        self.model = "gpt-realtime"
        self.timing: dict | None = None
        self.instances.append(self)

    def on_metrics_collected(self, event) -> None:
        self.metrics.append(event)

    def take_response_timing(self) -> dict | None:
        timing = self.timing
        self.timing = None
        return timing

    def discard_response_timing(self) -> None:
        self.timing = None

    async def flush(self) -> None:
        self.flushes += 1


@pytest.fixture(autouse=True)
def voice_persistence(monkeypatch):
    _FakeTurnTimingRecorder.instances = []
    FakeConversationLifecycle.instances = []
    _FakeTranscriptWriter.instances = []
    _FakeUsageRecorder.instances = []
    introductions: list[str] = []

    async def fake_persist_introduction(_claims, _agent_settings, text) -> None:
        introductions.append(text)

    monkeypatch.setattr(
        session_runtime, "persist_voice_introduction", fake_persist_introduction
    )
    monkeypatch.setattr(
        session_runtime, "VoiceTurnTimingRecorder", _FakeTurnTimingRecorder
    )
    monkeypatch.setattr(
        session_runtime, "VoiceConversationLifecycle", FakeConversationLifecycle
    )
    monkeypatch.setattr(
        session_runtime, "VoiceRealtimeTranscriptWriter", _FakeTranscriptWriter
    )
    monkeypatch.setattr(session_runtime, "RealtimeUsageRecorder", _FakeUsageRecorder)
    return SimpleNamespace(
        recorders=_FakeTurnTimingRecorder.instances,
        lifecycles=FakeConversationLifecycle.instances,
        writers=_FakeTranscriptWriter.instances,
        usage=_FakeUsageRecorder.instances,
        introductions=introductions,
    )


def _fake_agent_session(monkeypatch, *, on_start=None, start_error=None):
    class FakeAgentSession:
        instances: list = []

        def __init__(self, **options) -> None:
            self.options = options
            self.handlers: dict[str, object] = {}
            self.calls: list[str] = []
            self.said: list[tuple[str, bool]] = []
            self.replies: list[str] = []
            self.started: dict | None = None
            self.closed = False
            self.audio_toggles: list[bool] = []
            self.interrupted: list[bool] = []
            self.output = SimpleNamespace(set_audio_enabled=self.audio_toggles.append)
            FakeAgentSession.instances.append(self)

        def on(self, event: str, callback) -> None:
            self.handlers[event] = callback

        def interrupt(self, *, force: bool = False) -> None:
            self.interrupted.append(force)

        def say(self, text: str, *, add_to_chat_ctx: bool = True) -> None:
            self.said.append((text, add_to_chat_ctx))
            self.calls.append("say")

        def generate_reply(self, *, instructions: str = "") -> None:
            self.replies.append(instructions)
            self.calls.append("generate_reply")

        async def start(self, **kwargs) -> None:
            self.calls.append("start")
            if start_error is not None:
                raise start_error
            self.started = kwargs
            if on_start is not None:
                result = on_start(self)
                if asyncio.iscoroutine(result):
                    await result

        async def aclose(self) -> None:
            self.calls.append("aclose")
            self.closed = True

    monkeypatch.setattr(session_runtime, "AgentSession", FakeAgentSession)
    return FakeAgentSession


def _payloads(ctx: _FakeJobContext) -> list[dict]:
    return [entry["payload"] for entry in ctx.room.local_participant.published]


def _of_type(events: list[dict], event_type: str) -> list[dict]:
    return [event for event in events if event["type"] == event_type]


def _disconnect_on_start(ctx: _FakeJobContext):
    def on_start(_session) -> None:
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    return on_start


def _capture_voice_session(monkeypatch):
    holder: dict[str, object] = {}
    original = session_runtime.VoiceSession

    def capture(*args, **kwargs):
        session = original(*args, **kwargs)
        holder["session"] = session
        return session

    monkeypatch.setattr(session_runtime, "VoiceSession", capture)
    return holder


def _control_tool_call(
    session, name: str, args: dict | None = None, call_id: str = "control-1"
) -> None:
    session.events.tool_call(
        {
            "tool_call_id": call_id,
            "name": name,
            "args": args or {},
            "status": "success",
        }
    )


def _realtime_model(monkeypatch, model=None):
    sentinel = model or _model()
    monkeypatch.setattr(session_runtime, "build_realtime_model", lambda *_: sentinel)
    return sentinel


# ---------------------------------------------------------------------------
# Realtime runtime
# ---------------------------------------------------------------------------


def test_realtime_session_greets_with_generate_reply(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    model = _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    [session] = fake_session.instances
    assert session.calls == ["start", "generate_reply", "aclose"]
    assert session.said == []
    [reply] = session.replies
    assert reply.endswith("\n\nHi Alice from Acme.")
    assert "exactly as written" in reply
    assert "do not add a greeting" in reply
    assert session.options == {"llm": model}
    assert session.started["room"] is ctx.room
    assert session.started["room_options"].participant_identity == ctx.caller.identity
    assert session.started["room_options"].audio_output is True
    assert session.started["record"] is False

    instructions = session.started["agent"].instructions
    assert "Goal:\nHelp the caller." in instructions
    assert SPOKEN_STYLE_GUIDANCE in instructions

    assert ctx.connected == [{"auto_subscribe": session_runtime.AutoSubscribe.AUDIO_ONLY}]
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.failed is False
    assert voice_persistence.recorders[0].turns == []

    events = _payloads(ctx)
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "participant_disconnected"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert events[-1] is closed


def test_a_waived_realtime_call_records_after_its_opening_notice_plays(
    monkeypatch, voice_persistence, tmp_path
):
    ctx = _FakeJobContext()
    ctx.session_directory = tmp_path
    fake_session = _fake_agent_session(monkeypatch)
    _realtime_model(monkeypatch)

    class _Handle:
        def __init__(self, calls: list[str]) -> None:
            self._calls = calls

        async def wait_for_playout(self) -> None:
            await asyncio.sleep(0)
            self._calls.append("played")

    def generate_reply(self, *, instructions: str = ""):
        self.replies.append(instructions)
        self.calls.append("generate_reply")
        return _Handle(self.calls)

    fake_session.generate_reply = generate_reply

    async def fake_start(agent_session, *_args):
        agent_session.calls.append("record")
        ctx.room.handlers["participant_disconnected"](ctx.caller)
        return None

    monkeypatch.setattr(session_runtime, "start_recording", fake_start)
    monkeypatch.setattr(
        session_runtime, "write_recording_status", lambda *_args, **_kwargs: True
    )

    asyncio.run(
        asyncio.wait_for(
            run_session(ctx, _claims(), _realtime_settings(callRecording=True)), 5
        )
    )

    [session] = fake_session.instances
    assert session.calls[:4] == ["start", "generate_reply", "played", "record"]
    assert session_runtime.recording_announcement({}) in session.replies[0]


def test_realtime_session_without_an_introduction_stays_silent(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)

    asyncio.run(
        run_session(ctx, _claims(), _realtime_settings(firstSpeaker="human"))
    )

    [session] = fake_session.instances
    assert session.replies == []
    assert session.calls == ["start", "aclose"]


def test_realtime_literal_end_words_do_not_end_without_a_tool(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="disconnect")
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(firstSpeaker="human")))

    [session] = fake_session.instances
    assert session.started["agent"].__class__.__name__ == "CallControlAgent"
    assert session.audio_toggles == []
    assert session.interrupted == []
    assert session.said == []
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.end_reason == "participant_disconnected"
    assert ctx.deleted_rooms == 1


def test_realtime_end_tool_call_closes_after_the_goodbye(
    monkeypatch, voice_persistence
):
    monkeypatch.setattr(session_runtime, "END_CALL_TAIL_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "END_CALL_MAX_WAIT_SECONDS", 0.1)
    ctx = _FakeJobContext()
    holder = _capture_voice_session(monkeypatch)

    def on_start(session) -> None:
        _control_tool_call(holder["session"], "end_call")
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="listening", old_state="speaking")
        )

    fake_session = _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(firstSpeaker="human")))

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.end_reason == "agent_ended_call"
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "agent_ended_call"
    assert closed["code"] == WS_CLOSE_NORMAL
    assert ctx.deleted_rooms == 1


def test_pronunciation_instruction_orders_and_filters_entries():
    assert chat_bridge.pronunciation_instruction([]) is None
    assert chat_bridge.pronunciation_instruction([{"term": "API"}]) is None

    instruction = chat_bridge.pronunciation_instruction(
        [
            {"term": "API", "pronunciation": "A P I"},
            {"term": "API gateway", "pronunciation": "A P I gateway"},
        ]
    )

    assert instruction.index('"API gateway"') < instruction.index('"API"')


def test_realtime_pronunciations_are_added_to_instructions(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _realtime_settings(
                pronunciations=[{"term": "API", "pronunciation": "A P I"}]
            ),
        )
    )

    [session] = fake_session.instances
    instructions = session.started["agent"].instructions
    assert 'Say "API" as "A P I".' in instructions
    [reply] = session.replies
    assert "Apply your pronunciation guide" in reply


def test_realtime_knowledge_search_adds_tools_and_prompt_line(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)

    class FakeToolBridge:
        def __init__(self, claims, agent_settings, events, **_kwargs) -> None:
            self.has_knowledge_search = True
            self.built = ["search-tool"]

        async def build(self):
            return self.built

    monkeypatch.setattr(session_runtime, "RealtimeToolBridge", FakeToolBridge)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _realtime_settings(knowledgeBase={"names": ["kb-one"]}),
        )
    )

    [session] = fake_session.instances
    assert session.started["agent"].tools == ["search-tool"]
    assert KNOWLEDGE_SYSTEM_INSTRUCTION in session.started["agent"].instructions


class _NullSessionContext:
    async def __aenter__(self):
        return object()

    async def __aexit__(self, *_args) -> None:
        return None


def _skill_loader(monkeypatch, *, fail: bool = False) -> list[dict]:
    calls: list[dict] = []

    async def load_custom(
        *, registry, db_session, tenant_id, env_type, space_id, user_id
    ):
        calls.append(
            {
                "tenant_id": tenant_id,
                "env_type": env_type,
                "space_id": space_id,
                "user_id": user_id,
            }
        )
        if fail:
            raise RuntimeError("skills db unavailable")
        registry.replace_tenant_skills(
            tenant_id, [SkillConfig(name="demo-skill", description="Demo skill.")]
        )

    monkeypatch.setattr(chat_bridge, "load_custom_skills", load_custom)
    monkeypatch.setattr(
        chat_bridge,
        "get_db_session_context",
        lambda _name: _NullSessionContext(),
    )
    return calls


@pytest.mark.parametrize("mode", ["test", "live"])
def test_realtime_skill_prompt_resolves_configured_skills(monkeypatch, mode):
    calls = _skill_loader(monkeypatch)

    prompt = asyncio.run(
        chat_bridge.load_realtime_skill_prompt(
            _claims(mode=mode),
            _realtime_settings(skills=["demo-skill"]),
        )
    )

    assert "You have access to the following skills" in prompt
    assert "demo-skill: Demo skill." in prompt
    assert calls == [
        {
            "tenant_id": str(TENANT_ID),
            "env_type": "dev",
            "space_id": "space-1",
            "user_id": str(USER_ID),
        }
    ]


def test_realtime_skill_prompt_survives_a_custom_skill_load_failure(monkeypatch):
    _skill_loader(monkeypatch, fail=True)

    prompt = asyncio.run(
        chat_bridge.load_realtime_skill_prompt(
            _claims(),
            _realtime_settings(skills=["demo-skill"]),
        )
    )

    assert prompt is None


def test_realtime_skills_add_their_prompt_to_instructions(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)

    async def load_skill_prompt(_claims, _settings):
        return "You have access to the following skills:\n\n- demo-skill: Demo skill."

    monkeypatch.setattr(
        session_runtime, "load_realtime_skill_prompt", load_skill_prompt
    )

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _realtime_settings(skills=["demo-skill"]),
        )
    )

    [session] = fake_session.instances
    instructions = session.started["agent"].instructions
    assert "Goal:\nHelp the caller." in instructions
    assert "demo-skill: Demo skill." in instructions

    [skill] = _of_type(_payloads(ctx), "skill.call")
    assert skill["skill"] == "demo-skill"


def test_realtime_transcripts_come_from_provider_events(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=False, transcript="hel")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="  hello there  ")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(item=llm.ChatMessage(role="user", content=["hello there"]))
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Hi there."])
            )
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["   "])
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(introduction="")))

    transcripts = _of_type(_payloads(ctx), "transcript.final")
    assert [(event["role"], event["text"]) for event in transcripts] == [
        ("user", "hello there"),
        ("assistant", "Hi there."),
    ]
    [user_event, assistant_event] = transcripts
    assert user_event.get("turnId") is None
    assert isinstance(assistant_event.get("turnId"), int)


def test_realtime_items_are_not_queued_while_the_recording_decision_is_pending(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["conversation_item_added"](
            SimpleNamespace(item=llm.ChatMessage(role="user", content=["yes"]))
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["I am Ava."])
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _realtime_settings(
                callRecording=True,
                callRecordingConsentRequired=True,
            ),
        )
    )

    [writer] = voice_persistence.writers
    assert writer.items == []
    assert _of_type(_payloads(ctx), "transcript.final") == []


class _UsageStub:
    def __init__(self) -> None:
        self.discarded = 0

    def discard_response_timing(self) -> None:
        self.discarded += 1

    def take_response_timing(self) -> dict | None:
        return None


class _ConsentStub:
    def begin_withdrawal(self, _transcript: str) -> bool:
        return False


class _GateStub:
    awaiting = True
    introduction_pending = False

    async def handle_turn(self, _transcript: str) -> str:
        self.awaiting = False
        return "I am Ava."


class _RealtimeWriterStub:
    def __init__(self) -> None:
        self.items: list[tuple[str, str, int | None]] = []

    def add(
        self, role, text, message_id=None, timing=None, turn_id=None, interrupted=None
    ) -> None:
        self.items.append((role, text, turn_id))

    async def flush(self) -> None:
        return None


class _AgentSessionStub:
    def __init__(self) -> None:
        self.interrupted: list[bool] = []
        self.audio_toggles: list[bool] = []
        self.output = SimpleNamespace(set_audio_enabled=self.audio_toggles.append)

    def interrupt(self, *, force: bool = False) -> None:
        self.interrupted.append(force)


def _realtime_session(**overrides) -> session_runtime.VoiceSession:
    options = {
        "ctx": None,
        "claims": _claims(),
        "agent_settings": {},
        "started_at": 0.0,
        "events": session_runtime.VoiceSessionEvents(
            "conversation-1", publish=lambda _event: None
        ),
        "lifecycle": None,
        "caller_identity": "caller",
        "engine": session_runtime.ENGINE_REALTIME,
    }
    options.update(overrides)
    return session_runtime.VoiceSession(**options)


def test_the_model_reply_to_the_consent_answer_stays_out_after_resolution():
    events_published: list[dict] = []
    writer = _RealtimeWriterStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=events_published.append
        ),
        realtime_usage=_UsageStub(),
        consent=_ConsentStub(),
        consent_gate=_GateStub(),
        realtime_transcript=writer,
    )

    async def run() -> None:
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="yes")
        )
        await session.consent_turn
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Sure, recording."])
            )
        )
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="what is the price")
        )
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Ten dollars."])
            )
        )

    asyncio.run(run())

    assert [(role, text) for role, text, _ in writer.items] == [
        ("assistant", "Ten dollars.")
    ]
    assert writer.items[0][2] is not None
    finals = [
        event
        for event in _of_type(events_published, "transcript.final")
        if event["role"] == "assistant"
    ]
    assert [event["text"] for event in finals] == ["Ten dollars."]
    assert finals[0]["turnId"] == writer.items[0][2]


def test_unscripted_realtime_speech_is_interrupted_while_the_decision_is_pending():
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent_gate=SimpleNamespace(awaiting=True, introduction_pending=False),
        agent_session=agent_session,
    )

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )
    session.consent_speaking = True
    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )
    session.consent_speaking = False
    session.consent_gate.awaiting = False
    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert agent_session.interrupted == [True]


def test_realtime_end_tool_call_waits_for_the_goodbye_tail(monkeypatch):
    monkeypatch.setattr(session_runtime, "END_CALL_TAIL_SECONDS", 0.01)
    monkeypatch.setattr(session_runtime, "END_CALL_MAX_WAIT_SECONDS", 0.1)
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=lambda _payload: None
        ),
        realtime_usage=_UsageStub(),
        realtime_transcript=_RealtimeWriterStub(),
        agent_session=agent_session,
    )

    async def run() -> None:
        _control_tool_call(session, "end_call")
        assert session.end_call_requested is True
        assert session.close_reason == ""
        session.on_agent_state_changed(
            SimpleNamespace(old_state="thinking", new_state="speaking")
        )
        session.on_agent_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        await asyncio.sleep(0.05)
        assert session.close_reason == "agent_ended_call"
        session.cancel_end_call()

    asyncio.run(run())

    assert agent_session.audio_toggles == []
    assert agent_session.interrupted == []


def test_realtime_hold_mutes_until_caller_speech_and_drops_held_reply():
    agent_session = _AgentSessionStub()
    published: list[dict] = []
    writer = _RealtimeWriterStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=published.append
        ),
        realtime_usage=_UsageStub(),
        realtime_transcript=writer,
        agent_session=agent_session,
    )

    async def run() -> None:
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="hold on")
        )
        assert session.call_controller.held is False
        _control_tool_call(session, "hold_call")
        assert session.call_controller.held is True
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["I will wait."])
            )
        )
        assert writer.items == []
        session.on_user_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        assert session.call_controller.held is False
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="what time is it")
        )
        session.on_conversation_item_added(
            SimpleNamespace(item=llm.ChatMessage(role="assistant", content=["Noon."]))
        )
        session.call_controller.cancel()

    asyncio.run(run())

    assert agent_session.audio_toggles == [False, True]
    assert agent_session.interrupted == [True]
    assert [(role, text) for role, text, _ in writer.items] == [
        ("assistant", "Noon.")
    ]
    finals = _of_type(published, "transcript.final")
    assert [event["text"] for event in finals] == [
        "hold on",
        "what time is it",
        "Noon.",
    ]


def test_realtime_late_final_transcripts_do_not_control_the_call():
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=lambda _payload: None
        ),
        realtime_usage=_UsageStub(),
        realtime_transcript=_RealtimeWriterStub(),
        agent_session=agent_session,
    )

    async def run() -> None:
        for transcript in ("don't", "hang up", "hold on", "end call"):
            session.on_user_input_transcribed(
                SimpleNamespace(is_final=True, transcript=transcript)
            )
        assert session.call_controller.held is False
        assert session.call_controller.ended is False
        assert session.end_call_requested is False
        session.call_controller.cancel()

    asyncio.run(run())

    assert agent_session.audio_toggles == []
    assert agent_session.interrupted == []


def test_realtime_interrupted_assistant_item_does_not_clear_no_response(monkeypatch):
    monkeypatch.setattr(call_control, "NO_RESPONSE_TIMEOUT_SECONDS", 0.02)
    monkeypatch.setattr(call_control, "INACTIVITY_TIMEOUT_SECONDS", 0.02)
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=lambda _payload: None
        ),
        realtime_usage=_UsageStub(),
        realtime_transcript=_RealtimeWriterStub(),
        agent_session=_AgentSessionStub(),
    )

    async def run() -> None:
        session.on_agent_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        await asyncio.sleep(0.005)
        session.on_user_state_changed(
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.on_agent_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.on_user_state_changed(
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="what is my order")
        )
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(
                    role="assistant",
                    content=["partial answer"],
                    interrupted=True,
                )
            )
        )
        await asyncio.sleep(0.05)

    asyncio.run(run())

    assert session.close_reason == "no_response"


class _ResolvingGateStub:
    def __init__(self) -> None:
        self.awaiting = True
        self.introduction_pending = False
        self.transcripts: list[str] = []

    async def handle_turn(self, transcript: str) -> None:
        self.transcripts.append(transcript)
        self.awaiting = False


def test_a_clear_interim_refusal_resolves_consent_without_the_final_transcript(
    monkeypatch,
):
    monkeypatch.setattr(session_runtime, "CONSENT_INTERIM_GRACE_SECONDS", 0.0)
    published: list[dict] = []
    gate = _ResolvingGateStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=published.append
        ),
        realtime_usage=_UsageStub(),
        consent=_ConsentStub(),
        consent_gate=gate,
    )

    async def run() -> None:
        session.on_agent_state_changed(
            SimpleNamespace(new_state="listening", old_state="initializing")
        )
        session.on_user_state_changed(
            SimpleNamespace(new_state="speaking", old_state="listening")
        )
        session.on_user_state_changed(
            SimpleNamespace(new_state="listening", old_state="speaking")
        )
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=False, transcript="No.")
        )
        await session.consent_interim_task

    asyncio.run(run())

    assert gate.transcripts == ["No."]
    assert session.consent_exchange is False
    assert session.consent_answer_pending_final is True
    assert [
        event["state"] for event in _of_type(published, "session.state")
    ] == ["listening", "processing", "listening"]


def test_the_delayed_final_of_an_interim_consent_answer_is_not_a_new_turn(monkeypatch):
    monkeypatch.setattr(session_runtime, "CONSENT_INTERIM_GRACE_SECONDS", 0.0)
    published: list[dict] = []
    writer = _RealtimeWriterStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=published.append
        ),
        realtime_usage=_UsageStub(),
        consent=_ConsentStub(),
        consent_gate=_ResolvingGateStub(),
        realtime_transcript=writer,
    )

    async def run() -> None:
        session.on_user_state_changed(
            SimpleNamespace(new_state="speaking", old_state="listening")
        )
        session.on_user_state_changed(
            SimpleNamespace(new_state="listening", old_state="speaking")
        )
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=False, transcript="No.")
        )
        await session.consent_interim_task
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="No.")
        )
        session.on_conversation_item_added(
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Okay, no recording."])
            )
        )

    asyncio.run(run())

    assert session.consent_exchange is False
    assert session.consent_answer_pending_final is False
    assert session.caller_speaking_started_at is None
    assert session.caller_spoken_at is None
    assert session.consent_interim_text is None
    assert session.events.take_caller_stopped_at() is None
    assert [event["text"] for event in _of_type(published, "transcript.final")] == [
        "No.",
        "Okay, no recording.",
    ]
    assert writer.items[0][0] == "assistant"
    assert writer.items[0][1] == "Okay, no recording."


@pytest.mark.parametrize("interim", ["Okay.", "Yes.", "Yeah, sure"])
def test_an_interim_yes_or_filler_never_grants_consent(monkeypatch, interim):
    monkeypatch.setattr(session_runtime, "CONSENT_INTERIM_GRACE_SECONDS", 0.0)
    gate = _ResolvingGateStub()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent=_ConsentStub(),
        consent_gate=gate,
    )

    async def run() -> None:
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=False, transcript=interim)
        )
        await session.consent_interim_task

    asyncio.run(run())

    assert gate.transcripts == []
    assert gate.awaiting is True
    assert session.consent_answer_pending_final is False


def test_a_withdrawal_in_the_delayed_final_of_a_resolved_answer_is_honoured():
    class _GrantedConsent:
        def __init__(self) -> None:
            self.withdrawals: list[str] = []

        def begin_withdrawal(self, transcript: str) -> bool:
            self.withdrawals.append(transcript)
            return True

    consent = _GrantedConsent()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent=consent,
        consent_gate=SimpleNamespace(awaiting=False, introduction_pending=False),
        consent_answer_pending_final=True,
    )

    async def withdraw() -> None:
        return None

    session._withdraw_recording = withdraw

    async def run() -> None:
        session.on_user_input_transcribed(
            SimpleNamespace(is_final=True, transcript="Yes... no, don't record")
        )
        await session.withdrawal_task

    asyncio.run(run())

    assert consent.withdrawals == ["Yes... no, don't record"]
    assert session.recording_withdrawn is True


@pytest.mark.parametrize("answer", ["Yes.", "No."])
def test_a_clear_consent_answer_leaves_the_model_reply_alone(answer):
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent_gate=_ResolvingGateStub(),
        agent_session=agent_session,
    )
    session.consent_answer_text = answer

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert agent_session.interrupted == []


def test_an_unclear_consent_answer_still_interrupts_the_model_reply():
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent_gate=_ResolvingGateStub(),
        agent_session=agent_session,
    )
    session.consent_answer_text = "What do you mean?"

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert agent_session.interrupted == [True]


def test_a_clear_consent_answer_waits_for_the_scripted_introduction():
    agent_session = _AgentSessionStub()
    session = _realtime_session(
        realtime_usage=_UsageStub(),
        consent_gate=SimpleNamespace(awaiting=True, introduction_pending=True),
        agent_session=agent_session,
    )
    session.consent_answer_text = "Yes."

    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )

    assert agent_session.interrupted == [True]


def test_initial_listening_waits_for_the_first_agent_speech():
    published: list[dict] = []
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=published.append
        ),
        opening_pending=True,
    )

    session.on_agent_state_changed(
        SimpleNamespace(new_state="listening", old_state="initializing")
    )
    session.on_agent_state_changed(
        SimpleNamespace(new_state="speaking", old_state="listening")
    )
    session.on_agent_state_changed(
        SimpleNamespace(new_state="listening", old_state="speaking")
    )

    assert [event["state"] for event in _of_type(published, "session.state")] == [
        "speaking",
        "listening",
    ]


def test_realtime_initial_listening_is_suppressed_until_the_greeting(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="initializing", new_state="listening")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    states = [
        event["state"] for event in _of_type(_payloads(ctx), "session.state")
    ]
    assert states == ["speaking"]


def test_realtime_configuration_error_closes_before_connecting(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)

    def reject(*_args):
        raise RealtimeConfigurationError(
            "Realtime voice provider 'xai' is not supported.",
            code=ERROR_CODE_UNSUPPORTED_PROVIDER,
        )

    monkeypatch.setattr(session_runtime, "build_realtime_model", reject)

    asyncio.run(
        run_session(
            ctx,
            _claims(),
            _realtime_settings(realtime={"provider": "xai", "model": "grok-voice"}),
        )
    )

    assert fake_session.instances == []
    assert ctx.connected == []
    assert len(ctx.shutdowns) == 1
    assert ctx.deleted_rooms == 1
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.calls == 1
    assert lifecycle.failed is True

    events = _payloads(ctx)
    [error] = _of_type(events, "error")
    assert error["code"] == ERROR_CODE_UNSUPPORTED_PROVIDER
    [closed] = _of_type(events, "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == WS_CLOSE_BAD_CONFIG
    assert events[-1] is closed


def test_realtime_missing_credential_closes_with_the_forbidden_code(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(monkeypatch)

    def reject(*_args):
        raise RealtimeConfigurationError(
            "Realtime voice requires a BYOK credential.",
            code=ERROR_CODE_CREDENTIALS_UNAVAILABLE,
        )

    monkeypatch.setattr(session_runtime, "build_realtime_model", reject)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    assert fake_session.instances == []
    [error] = _of_type(_payloads(ctx), "error")
    assert error["code"] == ERROR_CODE_CREDENTIALS_UNAVAILABLE
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["code"] == WS_CLOSE_FORBIDDEN


def test_realtime_start_failure_closes_with_the_upstream_code(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    fake_session = _fake_agent_session(
        monkeypatch, start_error=RuntimeError("provider handshake failed")
    )
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    [session] = fake_session.instances
    assert session.closed is True
    [closed] = _of_type(_payloads(ctx), "session.closed")
    assert closed["reason"] == "error"
    assert closed["code"] == WS_CLOSE_UPSTREAM_FAILURE
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.failed is True
    assert ctx.deleted_rooms == 1


def test_realtime_provider_error_marks_the_call_failed(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["error"](
            SimpleNamespace(source=object(), error=RuntimeError("provider down"))
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    [error] = _of_type(_payloads(ctx), "error")
    assert error["code"] == ERROR_CODE_UPSTREAM
    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.failed is True


# ---------------------------------------------------------------------------
# Live production behaviour (slice 3)
# ---------------------------------------------------------------------------


def _history_loader(monkeypatch, chat_ctx=None):
    calls: list[str] = []

    async def load(claims, _agent_settings):
        calls.append(claims.conversation_id)
        return chat_ctx

    monkeypatch.setattr(session_runtime, "load_realtime_chat_context", load)
    return calls


def test_test_mode_realtime_persists_and_loads_no_history(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)
    history_calls = _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings()))

    assert history_calls == []
    [writer] = voice_persistence.writers
    assert writer.started is True
    assert writer.closed is True
    [usage] = voice_persistence.usage
    assert usage.flushes == 1


def test_live_realtime_persists_finalized_items_in_spoken_order(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="hello there")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(
                    role="user", content=["hello there"], id="user-1"
                )
            )
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="listening")
        )
        _FakeUsageRecorder.instances[0].timing = {
            "ttft_ms": 250,
            "duration_ms": 900,
        }
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Hi."], id="agent-1")
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)
    _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(mode="live"), _realtime_settings(introduction="")))

    [writer] = voice_persistence.writers
    assert writer.started is True
    assert writer.closed is True
    assert [(role, text, message_id) for role, text, message_id, _, _ in writer.items] == [
        ("user", "hello there", "user-1"),
        ("assistant", "Hi.", "agent-1"),
    ]
    assert writer.items[0][3] is None
    timing = writer.items[1][3]
    assert writer.items[0][4] is not None
    assert writer.items[1][4] == writer.items[0][4]
    assert timing["reference"] == "transcript"
    assert timing["caller_to_speaking_ms"] is None
    assert timing["transcript_to_speaking_ms"] is not None
    assert timing["transcript_to_speaking_ms"] >= 0
    assert timing["tts_first_audio_ms"] is None
    assert timing["ttft_ms"] == 250
    assert timing["duration_ms"] == 900

    turn_timing = [event for event in _of_type(_payloads(ctx), "timing") if event["stage"] == "turn"]
    [timing] = turn_timing
    assert timing["voice_turn_timing"] == writer.items[1][3]

    [lifecycle] = voice_persistence.lifecycles
    assert lifecycle.failed is False


def test_live_realtime_turn_measures_from_caller_speech_end(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="hello there")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Hi."], id="agent-1")
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)
    _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(introduction="")))

    [writer] = voice_persistence.writers
    timing = writer.items[0][3]
    assert writer.items[0][4] is not None
    assert timing["reference"] == "speech_end"
    assert timing["endpointing_ms"] is not None
    assert timing["caller_to_speaking_ms"] is not None
    assert timing["caller_to_speaking_ms"] >= timing["endpointing_ms"]


def test_live_realtime_later_turn_without_a_stop_uses_its_own_transcript(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="listening", new_state="speaking")
        )
        session.handlers["user_state_changed"](
            SimpleNamespace(old_state="speaking", new_state="listening")
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="first question")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["First."], id="agent-1")
            )
        )
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="second question")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Second."], id="agent-2")
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)
    _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(introduction="")))

    [writer] = voice_persistence.writers
    first = writer.items[0][3]
    second = writer.items[1][3]
    first_turn = writer.items[0][4]
    second_turn = writer.items[1][4]
    assert first_turn is not None
    assert second_turn is not None
    assert second_turn != first_turn
    assert first["endpointing_ms"] is not None
    assert second["endpointing_ms"] is None
    assert second["reference"] == "transcript"
    assert second["caller_to_speaking_ms"] is None
    assert second["transcript_to_speaking_ms"] is not None


def test_live_realtime_late_provider_metrics_do_not_land_on_the_next_turn(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()

    def on_start(session) -> None:
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="first question")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["First."], id="agent-1")
            )
        )
        _FakeUsageRecorder.instances[0].timing = {"ttft_ms": 250, "duration_ms": 900}
        session.handlers["user_input_transcribed"](
            SimpleNamespace(is_final=True, transcript="second question")
        )
        session.handlers["agent_state_changed"](
            SimpleNamespace(new_state="speaking", old_state="thinking")
        )
        session.handlers["conversation_item_added"](
            SimpleNamespace(
                item=llm.ChatMessage(role="assistant", content=["Second."], id="agent-2")
            )
        )
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)
    _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(), _realtime_settings(introduction="")))

    [writer] = voice_persistence.writers
    assert writer.items[0][3]["ttft_ms"] is None
    assert writer.items[1][3]["ttft_ms"] is None
    assert writer.items[1][3]["duration_ms"] is None


def test_live_realtime_seeds_the_agent_with_persisted_history(
    monkeypatch, voice_persistence
):
    ctx = _FakeJobContext()
    _fake_agent_session(monkeypatch, on_start=_disconnect_on_start(ctx))
    _realtime_model(monkeypatch)
    seeded = llm.ChatContext(
        items=[llm.ChatMessage(role="user", content=["earlier question"])]
    )
    history_calls = _history_loader(monkeypatch, seeded)
    claims = _claims(mode="live")

    asyncio.run(run_session(ctx, claims, _realtime_settings()))

    [session] = session_runtime.AgentSession.instances
    assert [
        (item.role, item.text_content)
        for item in session.started["agent"].chat_ctx.items
    ] == [("user", "earlier question")]
    assert history_calls == [claims.conversation_id]


def test_realtime_metrics_reach_the_usage_recorder(monkeypatch, voice_persistence):
    ctx = _FakeJobContext()
    collected = SimpleNamespace(label="realtime")

    def on_start(session) -> None:
        session.handlers["metrics_collected"](collected)
        ctx.room.handlers["participant_disconnected"](ctx.caller)

    _fake_agent_session(monkeypatch, on_start=on_start)
    _realtime_model(monkeypatch)
    _history_loader(monkeypatch)

    asyncio.run(run_session(ctx, _claims(mode="live"), _realtime_settings()))

    [usage] = voice_persistence.usage
    assert usage.metrics == [collected]
    assert usage.flushes >= 1


def test_persist_introduction_emits_a_single_turn_zero_event(monkeypatch):
    from voice_agent.session_runtime import VoiceSession

    published: list[dict] = []
    persisted: list[str] = []

    async def fake_persist(_claims, _settings, text: str) -> None:
        persisted.append(text)

    monkeypatch.setattr(session_runtime, "persist_voice_introduction", fake_persist)

    async def scenario() -> object:
        session = object.__new__(VoiceSession)
        session.engine = "realtime"
        session.agent_settings = {"introduction": "Hello.", "firstSpeaker": "ai"}
        session.events = SimpleNamespace(
            assistant_transcript=lambda text, turn_id=None: published.append(
                {"text": text, "turn_id": turn_id}
            )
        )
        session.introduction_task = None
        session.realtime_scripted_opening = []
        session.claims = SimpleNamespace()
        session.persist_introduction()
        session.persist_introduction()
        await asyncio.sleep(0)
        await session.introduction_task
        return session

    session = asyncio.run(scenario())

    assert published == [{"text": "Hello.", "turn_id": 0}]
    assert persisted == ["Hello."]
    assert session.realtime_scripted_opening == ["Hello."]


def test_scripted_opening_suppression_consumes_only_the_echo():
    from voice_agent.session_runtime import VoiceSession

    session = object.__new__(VoiceSession)
    session.realtime_scripted_opening = ["Hello."]

    assert session._consume_realtime_scripted_item("  Hello.  ") is True
    assert session.realtime_scripted_opening == []
    assert session._consume_realtime_scripted_item("Hello.") is False


def test_scripted_opening_suppression_matches_provider_spelling():
    from voice_agent.session_runtime import VoiceSession

    session = object.__new__(VoiceSession)
    session.realtime_scripted_opening = [
        "Hi, this is the booking line for Acme. Are you looking to book?"
    ]

    assert (
        session._consume_realtime_scripted_item(
            "Hi, this is the booking line for A C M E. Are you looking to book?"
        )
        is True
    )
    assert session.realtime_scripted_opening == []


def test_scripted_opening_suppression_accepts_unmatched_transcription_before_caller():
    from voice_agent.session_runtime import VoiceSession

    session = object.__new__(VoiceSession)
    session.realtime_scripted_opening = ["Hi from Acme."]
    session.realtime_turn_id = None

    assert session._consume_realtime_scripted_item("Hi from Ackmee.") is True
    assert session.realtime_scripted_opening == []


def test_scripted_opening_suppression_does_not_swallow_a_reply_after_caller_speaks():
    from voice_agent.session_runtime import VoiceSession

    session = object.__new__(VoiceSession)
    session.realtime_scripted_opening = ["Hello."]
    session.realtime_turn_id = 1

    assert session._consume_realtime_scripted_item("Hi there.") is False
    assert session.realtime_scripted_opening == ["Hello."]


def test_realtime_scripted_opening_echo_is_not_published_or_persisted():
    events: list[dict] = []
    writer = _RealtimeWriterStub()
    session = _realtime_session(
        events=session_runtime.VoiceSessionEvents(
            "conversation-1", publish=events.append
        ),
        realtime_usage=_UsageStub(),
        realtime_transcript=writer,
    )
    session.realtime_scripted_opening = [
        "Hi, this is the booking line for Acme. Are you looking to book?"
    ]

    session.on_conversation_item_added(
        SimpleNamespace(
            item=llm.ChatMessage(
                role="assistant",
                content=[
                    "Hi, this is the booking line for A C M E. Are you looking to book?"
                ],
            )
        )
    )

    assert _of_type(events, "transcript.final") == []
    assert _of_type(events, "timing") == []
    assert writer.items == []
    assert session.realtime_scripted_opening == []


def test_realtime_writer_rows_carry_the_allocated_turn_id():
    from voice_agent.persistence import VoiceRealtimeTranscriptWriter

    writer = object.__new__(VoiceRealtimeTranscriptWriter)
    writer._pending_handover = None
    writer._agent_settings = {"agentName": "Support Agent"}

    row = writer._row_metadata("assistant", {"ttft_ms": 10}, 7)

    assert row is not None
    assert row["voice_turn_id"] == 7
    assert row["voice_turn_timing"] == {"ttft_ms": 10}

    tool_row = writer._row_metadata("tool", None, 7)

    assert tool_row is not None
    assert tool_row["voice_turn_id"] == 7
