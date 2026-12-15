"""Identity and metadata tests for Voice Agent manager handovers.

Covers the identity contract shared by the worker, the bridge, the persisted
rows, and the event stream.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_handover_identity.py -q
"""

from __future__ import annotations

from voice_agent.chat_bridge import build_voice_llm_request
from voice_agent.events import VoiceSessionEvents
from voice_agent.handover import ManagerHandover, agent_identity
from voice_agent.metadata import VoiceJobClaims
from voice_agent.persistence import VoiceRealtimeTranscriptWriter

from .voice_handover_fixtures import (
    FLOW_ID,
    FLOW_VERSION_ID,
    MANAGER_FLOW_ID,
    MANAGER_FLOW_VERSION_ID,
    SECOND_MANAGER_FLOW_ID,
    SECOND_MANAGER_FLOW_VERSION_ID,
    TENANT_ID,
    USER_ID,
    manager,
    missing_engine_manager,
    pipeline_manager,
    primary_settings,
    realtime_manager,
    two_level_chain,
)


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id="conversation-1",
        mode="live",
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


class TestIdentity:
    def test_primary_identity_comes_from_flow_settings(self):
        identity = agent_identity(primary_settings())

        assert identity == {
            "id": str(FLOW_ID),
            "name": "Support Agent",
            "versionId": str(FLOW_VERSION_ID),
            "role": "primary",
            "depth": 0,
        }

    def test_unknown_settings_fall_back_to_the_primary_role(self):
        assert agent_identity({}) == {
            "id": "",
            "name": "",
            "versionId": "",
            "role": "primary",
            "depth": 0,
        }

    def test_legacy_manager_keeps_the_primary_identity(self):
        handover = ManagerHandover(_claims(), primary_settings([missing_engine_manager()]))

        assert handover.next_identity == {
            "id": str(MANAGER_FLOW_ID),
            "name": "Legacy Manager",
            "versionId": str(MANAGER_FLOW_VERSION_ID),
            "role": "manager",
            "depth": 1,
        }

    def test_active_identity_follows_each_advance(self):
        handover = ManagerHandover(_claims(), primary_settings(two_level_chain()))

        assert handover.active_identity["role"] == "primary"
        assert handover.active_identity["depth"] == 0

        handover.advance()
        assert handover.active_identity == {
            "id": str(MANAGER_FLOW_ID),
            "name": "Billing Manager",
            "versionId": str(MANAGER_FLOW_VERSION_ID),
            "role": "manager",
            "depth": 1,
        }

        handover.advance()
        assert handover.active_identity == {
            "id": str(SECOND_MANAGER_FLOW_ID),
            "name": "Retention Manager",
            "versionId": str(SECOND_MANAGER_FLOW_VERSION_ID),
            "role": "manager",
            "depth": 2,
        }

    def test_next_identity_is_the_manager_that_would_take_over(self):
        handover = ManagerHandover(_claims(), primary_settings([pipeline_manager()]))

        assert handover.next_identity == {
            "id": str(MANAGER_FLOW_ID),
            "name": "Billing Manager",
            "versionId": str(MANAGER_FLOW_VERSION_ID),
            "role": "manager",
            "depth": 1,
        }

    def test_manager_settings_carries_the_identity_keys(self):
        manager = pipeline_manager()
        handover = ManagerHandover(_claims(), primary_settings([manager]))

        merged = handover.manager_settings(manager)

        assert merged["agentId"] == str(MANAGER_FLOW_ID)
        assert merged["agentVersionId"] == str(MANAGER_FLOW_VERSION_ID)
        assert merged["agentRole"] == "manager"
        assert merged["agentDepth"] == 1
        assert merged["agentName"] == "Billing Manager"

    def test_old_manager_without_a_name_keeps_the_primary_name(self):
        manager = realtime_manager(name="")
        handover = ManagerHandover(_claims(), primary_settings([manager]))

        merged = handover.manager_settings(manager)

        assert merged["agentName"] == "Support Agent"
        assert merged["agentRole"] == "manager"

    def test_pipeline_manager_switches_its_engine_and_models(self):
        manager = pipeline_manager()
        handover = ManagerHandover(_claims(), primary_settings([manager]))

        merged = handover.manager_settings(manager)

        assert merged["engineMode"] == "pipeline"
        assert merged["llm"]["provider"] == "anthropic"
        assert merged["stt"]["model"] == "nova-3"
        assert merged["tts"]["model"] == "eleven_turbo_v2"
        assert merged["ttsVoice"]["voice"] == "onyx"

    def test_realtime_manager_takes_its_own_realtime_model(self):
        manager = realtime_manager()
        handover = ManagerHandover(_claims(), primary_settings([manager]))

        merged = handover.manager_settings(manager)

        assert merged["engineMode"] == "realtime"
        assert merged["realtime"]["provider"] == "google"
        assert merged["realtime"]["model"] == "gemini-2.0-flash-live"
        assert merged["ttsVoice"]["voice"] == "Puck"

    def test_legacy_manager_without_engine_keys_keeps_the_primary_engine(self):
        manager = missing_engine_manager()
        handover = ManagerHandover(_claims(), primary_settings([manager]))

        merged = handover.manager_settings(manager)

        assert merged["engineMode"] == "pipeline"
        assert merged["llm"] == primary_settings()["llm"]
        assert merged["stt"] == primary_settings()["stt"]
        assert merged["tts"] == primary_settings()["tts"]
        assert merged["realtime"] == primary_settings()["realtime"]
        assert merged["ttsVoice"] == primary_settings()["ttsVoice"]

    def test_manager_template_shell_inherits_primary_engine_models_and_voice(self):
        template_shell = manager(
            name="Template Manager",
            flow_id=MANAGER_FLOW_ID,
            flow_version_id=MANAGER_FLOW_VERSION_ID,
            engine_mode="pipeline",
            llm={"provider": "", "credentialName": "", "model": "", "temperature": 1, "topP": 1, "maxOutputTokens": None},
            stt={"provider": "", "credentialName": "", "model": ""},
            tts={"provider": "", "credentialName": "", "model": ""},
            realtime={"provider": "", "credentialName": "", "model": ""},
            tts_voice={"language": "en", "voice": "", "speed": 1},
        )
        primary = {
            **primary_settings([template_shell]),
            "engineMode": "realtime",
            "introduction": "Hello.",
            "realtime": {"provider": "openai", "model": "gpt-realtime", "credentialName": "byok"},
            "ttsVoice": {"language": "en", "voice": "primary-voice", "speed": 1},
        }
        handover = ManagerHandover(_claims(), primary)

        merged = handover.manager_settings(template_shell)

        assert merged["engineMode"] == "realtime"
        assert merged["realtime"] == primary["realtime"]
        assert merged["ttsVoice"] == primary["ttsVoice"]
        assert merged["introduction"] is None
        assert merged["persona"] == template_shell["persona"]


class TestPipelineMetadata:
    def test_pipeline_request_carries_the_primary_identity(self):
        request = build_voice_llm_request(_claims(), primary_settings(), "hello")

        assert request.agent_metadata == {
            "id": str(FLOW_ID),
            "name": "Support Agent",
            "versionId": str(FLOW_VERSION_ID),
            "role": "primary",
            "depth": 0,
        }

    def test_manager_request_carries_the_manager_identity(self):
        manager = pipeline_manager()
        handover = ManagerHandover(_claims(), primary_settings([manager]))
        merged = handover.manager_settings(manager)

        request = build_voice_llm_request(_claims(), merged, "hello")

        assert request.agent_metadata["name"] == "Billing Manager"
        assert request.agent_metadata["role"] == "manager"
        assert request.agent_metadata["depth"] == 1


class TestRealtimeMetadata:
    def test_assistant_and_tool_rows_carry_the_identity(self):
        writer = VoiceRealtimeTranscriptWriter(_claims(), primary_settings())

        assistant = writer._row_metadata("assistant", None)
        tool = writer._row_metadata("tool", None)
        user = writer._row_metadata("user", None)

        assert assistant["agent"]["name"] == "Support Agent"
        assert tool["agent"]["role"] == "primary"
        assert user is None

    def test_handover_rides_the_next_assistant_row_only(self):
        writer = VoiceRealtimeTranscriptWriter(_claims(), primary_settings())
        payload = {
            "requestId": "request-1",
            "from": agent_identity(primary_settings()),
            "to": agent_identity(pipeline_manager()),
            "reason": "billing dispute",
        }

        writer.set_pending_handover(payload)

        assert writer._row_metadata("assistant", None)["voice_handover"] == payload
        assert "voice_handover" not in (writer._row_metadata("assistant", None) or {})


class TestTranscriptIdentity:
    def test_finish_turn_emits_the_identity_that_answered(self):
        events: list[dict] = []
        session_events = VoiceSessionEvents(
            "conversation-1",
            publish=events.append,
        )
        session_events.set_agent(agent_identity(primary_settings()))
        turn_id = session_events.begin_turn()

        session_events.assistant_delta(turn_id, "Hello")
        session_events.finish_turn(turn_id, persist=False)

        transcript = [event for event in events if event["type"] == "transcript.final"]
        assert transcript[-1]["agent"]["name"] == "Support Agent"
        assert transcript[-1]["agent"]["depth"] == 0

    def test_handover_rewrites_a_textless_open_turn(self):
        events: list[dict] = []
        session_events = VoiceSessionEvents(
            "conversation-1",
            publish=events.append,
        )
        session_events.set_agent(agent_identity(primary_settings()))
        turn_id = session_events.begin_turn()

        session_events.set_agent(agent_identity(pipeline_manager()))
        session_events.assistant_delta(turn_id, "I can help with that.")
        session_events.finish_turn(turn_id, persist=False)

        transcript = [event for event in events if event["type"] == "transcript.final"]
        assert transcript[-1]["agent"]["name"] == "Billing Manager"
        assert transcript[-1]["agent"]["role"] == "manager"

    def test_agent_state_names_the_active_agent(self):
        events: list[dict] = []
        session_events = VoiceSessionEvents(
            "conversation-1",
            publish=events.append,
        )

        session_events.set_agent(agent_identity(primary_settings()))
        session_events.agent_state("session_start")

        state_events = [event for event in events if event["type"] == "agent.state"]
        assert state_events[-1]["agent"]["name"] == "Support Agent"
        assert state_events[-1]["reason"] == "session_start"
