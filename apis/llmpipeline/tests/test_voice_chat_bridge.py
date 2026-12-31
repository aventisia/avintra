"""Chat-engine bridge tests for #373 (S7).

The engine runs the real LangGraph graph with a scripted fake chat model and a
recording conversation service, so persona, KB, skills, memory, history, tool
execution, refs, temp mode, and transcript persistence are all exercised
without a provider or database. The mapping tests use a fake engine stream for
the frame and failure paths.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_chat_bridge.py -q
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_core.tools import tool
from livekit.agents import llm

from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.schemas.skill_schema import SkillConfig
from app.features.langgraph.services import tool_skill_selector
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.services.conversation_service import ConversationService
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_kb_retrieval import KnowledgeBaseLookupError
from voice_agent import chat_bridge, llm_adapter
from voice_agent.chat_bridge import (
    VOICE_APPROVAL_APOLOGY,
    VOICE_FALLBACK_APOLOGY,
    VoiceChatBridge,
    VoiceTurnFrame,
    build_voice_llm_request,
    prefetch_matches,
)
from voice_agent.events import VoiceSessionEvents
from voice_agent.llm_adapter import (
    VoiceEngineLLM,
    VoiceEngineLLMStream,
    latest_user_text,
)
from voice_agent.metadata import VoiceJobClaims

FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")


def _claims(
    *,
    mode: str = "live",
    conversation_id: str | None = None,
) -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        tenant_id=TENANT_ID,
        user_id=USER_ID,
        conversation_id=conversation_id or str(uuid4()),
        mode=mode,
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-tester",
        email="voice-tester@example.com",
    )


def _agent_settings(**overrides) -> dict:
    settings = {
        "agentName": "Support Agent",
        "engineMode": "pipeline",
        "firstSpeaker": "ai",
        "introduction": "Hello, how can I help?",
        "llm": {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "credentialName": "voice-key",
            "maxOutputTokens": 256,
            "reasoningEffort": "low",
        },
        "persona": {"systemPrompt": "Goal:\nHelp the caller.\n\nBe brief."},
        "tools": [
            {
                "tool": "demo",
                "credentialName": "tool-key",
                "actions": [{"action": "lookup", "approval": "auto"}],
            }
        ],
        "knowledgeBase": {"names": ["kb-one"], "topK": 3, "sourceThreshold": 0.4},
        "skills": ["demo-skill"],
        "memory": {"provider": "short-term", "maxShortTermTurns": 4},
        "pronunciations": [{"term": "API", "pronunciation": "A P I"}],
        "soundEffects": {
            "enabled": True,
            "toolCallCueUrl": "https://cue.example",
            "ambienceUrl": "https://ambience.example",
        },
    }
    settings.update(overrides)
    return settings


async def _noop_kb(_request, _user) -> str:
    return ""


def _collect(agen):
    async def run():
        return [frame async for frame in agen]

    return asyncio.run(run())


def _collect_with_timeout(agen, timeout: float = 5.0):
    async def run():
        async def drain():
            return [frame async for frame in agen]

        return await asyncio.wait_for(drain(), timeout)

    return asyncio.run(run())


# ---------------------------------------------------------------------------
# Request mapping
# ---------------------------------------------------------------------------


class TestRequestMapping:
    @pytest.mark.parametrize(
        ("saved", "expected"),
        [(None, "low"), ("", "low"), ("medium", "medium"), ("high", "high"), ("ultra", "low")],
    )
    def test_voice_reasoning_effort_uses_valid_saved_values(self, saved, expected):
        settings = _agent_settings()
        settings["llm"]["reasoningEffort"] = saved

        request = build_voice_llm_request(_claims(mode="live"), settings, "hi")

        assert request.reasoning_effort == expected

    def test_voice_settings_become_the_engine_request(self):
        claims = _claims(mode="live")
        request = build_voice_llm_request(
            claims,
            _agent_settings(),
            "book a demo",
        )

        assert request.provider == "openai"
        assert request.model == "gpt-4o-mini"
        assert request.input == "book a demo"
        assert request.reasoning_effort == "low"
        assert request.credential_name == "voice-key"
        assert not hasattr(request, "is_byok_enabled")
        assert request.max_output_tokens == 256

        assert request.is_chat_agent is True
        assert request.is_voice_agent is True
        assert request.channel == "voice"
        assert request.is_temp_chat is False
        assert request.first_speaker == "ai"
        assert request.introduction_text == "Hello, how can I help?"
        assert request.voice_system_prompt == "Goal:\nHelp the caller.\n\nBe brief."

        assert request.conversation_id == claims.conversation_id
        assert request.flow_version_id == str(FLOW_VERSION_ID)
        assert request.ref_type == "Agent"
        assert request.ref_id == str(FLOW_ID)
        assert request.ref_name == "Support Agent"
        assert request.action == "AgentExecution"

        assert request.skill_names == ["demo-skill"]
        assert request.max_short_term_turns == 4
        assert request.kb_names == ["kb-one"]
        assert request.top_k == 3
        assert request.source_threshold == 0.4
        assert request.pronunciations == [
            {"term": "API", "pronunciation": "A P I"}
        ]
        assert request.sfx == {
            "enabled": True,
            "tool_call_cue_url": "https://cue.example",
            "ambience_url": "https://ambience.example",
        }

        assert request.manager_agent is None
        assert request.manager_chain is None
        assert request.persist_user_message is True

        assert request.tool_config is not None
        tool_config = request.tool_config[0]
        assert tool_config.tool == "demo"
        assert tool_config.credential_name == "tool-key"
        assert tool_config.actions[0].action == "lookup"
        assert tool_config.actions[0].approval == "auto"

    def test_test_mode_is_persisted_and_missing_manager_is_omitted(self):
        request = build_voice_llm_request(
            _claims(mode="test"),
            _agent_settings(knowledgeBase={"names": []}),
            "hello",
        )

        assert request.is_temp_chat is False
        assert request.manager_agent is None
        assert request.manager_chain is None
        assert request.kb_names is None
        assert request.top_k is None
        assert request.source_threshold is None

    def test_manager_chain_and_turn_attribution_come_from_manager_settings(self):
        manager = {
            "flowVersionId": str(UUID("55555555-5555-5555-5555-555555555555")),
            "flowId": str(UUID("66666666-6666-6666-6666-666666666666")),
            "agentName": "Billing Manager",
            "persona": {"systemPrompt": "Resolve billing questions."},
            "tools": [],
            "managerChain": [],
        }

        request = build_voice_llm_request(
            _claims(),
            _agent_settings(
                managerChain=[manager],
                flowVersionId=manager["flowVersionId"],
                flowId=manager["flowId"],
                agentName="Billing Manager",
            ),
            "where is my invoice",
        )

        assert request.manager_chain == [manager]
        assert request.flow_version_id == manager["flowVersionId"]
        assert request.ref_id == manager["flowId"]
        assert request.ref_name == "Billing Manager"

    def test_handover_targets_are_forwarded_for_the_active_agent(self):
        targets = [
            {
                "id": "flow-manager",
                "name": "Billing Manager",
                "versionId": "version-manager",
                "role": "manager",
                "depth": 1,
            }
        ]

        request = build_voice_llm_request(
            _claims(),
            _agent_settings(),
            "hello",
            handover_targets=targets,
        )

        assert request.handover_targets == targets

    def test_handover_turn_can_skip_user_persistence(self):
        request = build_voice_llm_request(
            _claims(),
            _agent_settings(),
            "hello",
            persist_user_message=False,
        )

        assert request.persist_user_message is False

    def test_unknown_approval_is_omitted_from_voice_tools(self):
        settings = _agent_settings(
            tools=[
                {
                    "tool": "demo",
                    "actions": [{"action": "lookup", "approval": "nonsense"}],
                }
            ]
        )

        request = build_voice_llm_request(_claims(), settings, "hello")

        assert request.tool_config is None

    def test_voice_tool_config_keeps_only_auto_actions(self):
        settings = _agent_settings(
            tools=[
                {
                    "tool": "demo",
                    "credentialName": "tool-key",
                    "actions": [
                        {"action": "lookup", "approval": "auto"},
                        {"action": "delete", "approval": "human"},
                    ],
                }
            ]
        )

        request = build_voice_llm_request(_claims(), settings, "hello")

        assert request.tool_config is not None
        assert len(request.tool_config) == 1
        [config] = request.tool_config
        assert config.tool == "demo"
        assert [action.action for action in config.actions] == ["lookup"]
        assert [action.approval for action in config.actions] == ["auto"]

    def test_voice_turn_id_is_carried_on_the_request_including_zero(self):
        for turn_id in (0, 3):
            request = build_voice_llm_request(
                _claims(), _agent_settings(), "hello", voice_turn_id=turn_id
            )

            assert request.voice_turn_id == turn_id

    def test_agent_metadata_keeps_voice_turn_id_zero(self):
        from app.features.langgraph.services.conversation_service import (
            _with_agent_metadata,
        )
        from app.features.llm_providers.llm_providers_schemas import LLMRequest

        request = LLMRequest(
            provider="openai",
            model="gpt-4o-mini",
            input="hello",
            agent_metadata={"id": "flow-primary"},
            voice_turn_id=0,
        )

        assert _with_agent_metadata(None, request) == {
            "agent": {"id": "flow-primary"},
            "voice_turn_id": 0,
        }

    def test_voice_reasoning_effort_uses_the_configured_value(self):
        settings = _agent_settings()
        settings["llm"]["reasoningEffort"] = "medium"

        assert (
            build_voice_llm_request(_claims(), settings, "hello").reasoning_effort
            == "medium"
        )

        invalid = _agent_settings()
        invalid["llm"]["reasoningEffort"] = "ultra"

        assert (
            build_voice_llm_request(_claims(), invalid, "hello").reasoning_effort
            == "low"
        )

    def test_pre_change_settings_carrying_the_removed_flag_use_the_credential_only(self):
        settings = _agent_settings()
        settings["llm"]["isByokEnabled"] = True

        request = build_voice_llm_request(_claims(), settings, "hello")

        assert request.credential_name == "voice-key"
        assert not hasattr(request, "is_byok_enabled")


# ---------------------------------------------------------------------------
# Frame mapping and failure paths
# ---------------------------------------------------------------------------


class _Chunk:
    def __init__(self, type: str, output=None):
        self.type = type
        self.output = output


class _FakeEngine:
    def __init__(
        self,
        chunks: list[_Chunk] | None = None,
        error: Exception | None = None,
    ):
        self.chunks = chunks or []
        self.error = error
        self.requests = []

    async def stream_normalized(self, request, user, db_session=None):
        self.requests.append(request)
        for chunk in self.chunks:
            yield chunk
        if self.error:
            raise self.error


class _FakeSession:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


class _FakeSessionContext:
    def __init__(self, session: _FakeSession):
        self._session = session

    async def __aenter__(self):
        return self._session

    async def __aexit__(self, *args) -> None:
        return None


def _patch_session(monkeypatch, session: _FakeSession) -> None:
    monkeypatch.setattr(
        chat_bridge,
        "get_db_session_context",
        lambda _name: _FakeSessionContext(session),
    )


class TestFrameMapping:
    def test_delta_tool_followup_and_done_are_mapped(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine(
            [
                _Chunk("delta", "Hello "),
                _Chunk("tool_call", {"name": "demo_lookup"}),
                _Chunk("followup", ["next"]),
                _Chunk("done", ""),
            ]
        )
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect(bridge.stream_turn("  hi  "))

        assert [frame.kind for frame in frames] == [
            "delta",
            "tool_call",
            "followup",
            "done",
        ]
        assert frames[0].text == "Hello "
        assert frames[1].payload == {"name": "demo_lookup"}
        assert frames[2].payload == ["next"]
        assert frames[-1].payload is True
        assert engine.requests[0].input == "hi"
        assert session.commits == 1

    def test_extra_tools_are_forwarded_to_the_chat_service(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())

        @tool
        def transfer_to_human(reason: str) -> str:
            """Transfer the caller."""
            return reason

        seen: list[object] = []

        class _Engine:
            async def stream_normalized(
                self,
                request,
                user,
                db_session=None,
                *,
                extra_tools=None,
            ):
                seen.append(extra_tools)
                yield _Chunk("done", "")

        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=_Engine(),
            retrieve_kb=_noop_kb,
            extra_tools=[transfer_to_human],
        )

        frames = _collect(bridge.stream_turn("hi"))

        assert frames[-1].kind == "done"
        assert seen == [[transfer_to_human]]

    def test_test_mode_commits_messages(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine([_Chunk("delta", "Hello "), _Chunk("done", "")])
        bridge = VoiceChatBridge(
            _claims(mode="test"),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        _collect(bridge.stream_turn("hi"))

        assert engine.requests[0].is_temp_chat is False
        assert session.commits == 1

    def test_done_text_is_spoken_when_no_delta_arrived(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        engine = _FakeEngine([_Chunk("done", "Final words")])
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect(bridge.stream_turn("hi"))

        assert [frame.kind for frame in frames] == ["delta", "done"]
        assert frames[0].text == "Final words"

    def test_empty_engine_text_falls_back_to_an_apology(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        engine = _FakeEngine([_Chunk("done", "")])
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect(bridge.stream_turn("hi"))

        assert [frame.kind for frame in frames] == ["delta", "done"]
        assert frames[0].text == VOICE_FALLBACK_APOLOGY

    def test_empty_transcript_skips_the_engine(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine()
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect(bridge.stream_turn("   "))

        assert [frame.kind for frame in frames] == ["delta", "done"]
        assert frames[0].text == VOICE_FALLBACK_APOLOGY
        assert frames[-1].payload is False
        assert engine.requests == []
        assert session.commits == 0

    def test_engine_exception_ends_with_error_apology_and_done(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        engine = _FakeEngine(error=RuntimeError("engine down"))
        claims = _claims()
        bridge = VoiceChatBridge(
            claims,
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect(bridge.stream_turn("hi"))

        assert [frame.kind for frame in frames] == ["error", "delta", "done"]
        assert frames[1].text == VOICE_FALLBACK_APOLOGY
        assert frames[-1].payload is False

    def test_failed_turn_leaves_the_session_uncommitted(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine([_Chunk("delta", "Hello ")], error=RuntimeError("engine down"))
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        _collect(bridge.stream_turn("hi"))

        assert session.commits == 0

    def test_approval_fails_closed_without_hanging(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        engine = _FakeEngine(
            [
                _Chunk("tool_call", {"name": "demo_lookup"}),
                _Chunk("approval_required", {"tool_call_id": "call-1"}),
                _Chunk("delta", "text that must not be spoken"),
                _Chunk("done", ""),
            ]
        )
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        frames = _collect_with_timeout(bridge.stream_turn("hi"))

        assert [frame.kind for frame in frames] == [
            "tool_call",
            "error",
            "delta",
            "done",
        ]
        assert frames[2].text == VOICE_APPROVAL_APOLOGY
        assert sum(frame.kind == "done" for frame in frames) == 1

    def test_interrupted_turn_persists_the_caller_prompt_and_the_heard_reply(
        self,
        monkeypatch,
    ):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine()
        saved: list[dict] = []

        class _ConversationService:
            async def save_message(self, **kwargs):
                saved.append(kwargs)

        engine.conversation_service = _ConversationService()
        claims = _claims()
        bridge = VoiceChatBridge(
            claims,
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        asyncio.run(
            bridge.interrupt_turn("  first question ", "  Half an ans ")
        )

        assert [type(item["message"]).__name__ for item in saved] == [
            "HumanMessage",
            "AIMessage",
        ]
        assert [item["message"].content for item in saved] == [
            "first question",
            "Half an ans",
        ]
        assert all(item["conversation_id"] == claims.conversation_id for item in saved)
        assert all(item["request"].is_voice_agent for item in saved)
        assert saved[1]["metadata"] == {
            "voice_history": {
                "schemaVersion": 1,
                "kind": "annotations",
                "interrupted": True,
            }
        }
        assert session.commits == 1

    def test_turn_cut_off_before_any_reply_joins_the_next_turn(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine([_Chunk("delta", "Okay."), _Chunk("done", "")])
        saved: list[dict] = []

        class _ConversationService:
            async def save_message(self, **kwargs):
                saved.append(kwargs)

        engine.conversation_service = _ConversationService()
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        asyncio.run(bridge.interrupt_turn("I am using my mobile number", ""))
        asyncio.run(bridge.interrupt_turn("which is double nine", ""))
        _collect(bridge.stream_turn("one two three"))
        _collect(bridge.stream_turn("next question"))

        assert saved == []
        assert [request.input for request in engine.requests] == [
            "I am using my mobile number which is double nine one two three",
            "next question",
        ]

    def test_cut_off_turn_with_a_heard_reply_persists_the_carried_words(
        self,
        monkeypatch,
    ):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine()
        saved: list[dict] = []

        class _ConversationService:
            async def save_message(self, **kwargs):
                saved.append(kwargs)

        engine.conversation_service = _ConversationService()
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        asyncio.run(bridge.interrupt_turn("my number is", ""))
        asyncio.run(bridge.interrupt_turn("double nine", "Got it, so"))

        assert [item["message"].content for item in saved] == [
            "my number is double nine",
            "Got it, so",
        ]
        assert bridge._unanswered == ""

    def test_partial_transcript_that_the_final_extends_is_not_repeated(
        self,
        monkeypatch,
    ):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        engine = _FakeEngine([_Chunk("delta", "Okay."), _Chunk("done", "")])
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=_noop_kb,
        )

        asyncio.run(bridge.interrupt_turn("Can you check if Netflix", ""))
        _collect(bridge.stream_turn("Can you check if Netflix is down, or not?"))

        assert engine.requests[0].input == "Can you check if Netflix is down, or not?"


# ---------------------------------------------------------------------------
# Knowledge-base prefetch
# ---------------------------------------------------------------------------


class TestKnowledgeBasePrefetch:
    def test_only_a_final_that_extends_the_interim_matches(self):
        assert prefetch_matches("what is the refund", "what is the refund policy?")
        assert not prefetch_matches("what is the refund", "how do refunds work?")
        assert not prefetch_matches("what is", "what is the refund policy?")
        assert not prefetch_matches(
            "what is the refund",
            "what is the refund policy for orders shipped outside the EU?",
        )

    def test_stream_turn_reuses_a_matching_prefetch(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        retrieved: list[str] = []

        async def retrieve(request, user):
            retrieved.append(request.input)
            return "[Knowledge Base Context]\nkb-fact\n[/Knowledge Base Context]"

        engine = _FakeEngine([_Chunk("delta", "Within 30 days."), _Chunk("done", "")])
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=retrieve,
        )

        async def scenario():
            bridge.prefetch_kb("what is the refund")
            await asyncio.sleep(0.05)
            return [
                frame
                async for frame in bridge.stream_turn("what is the refund policy?")
            ]

        frames = asyncio.run(scenario())

        assert retrieved == ["what is the refund"]
        assert engine.requests[0].input.startswith("[Knowledge Base Context]")
        assert engine.requests[0].input.endswith("what is the refund policy?")
        assert frames[-1].kind == "done"

    def test_a_failed_lookup_injects_a_failure_note_and_still_answers(
        self, monkeypatch
    ):
        _patch_session(monkeypatch, _FakeSession())

        async def retrieve(request, user):
            raise KnowledgeBaseLookupError("credential refused")

        engine = _FakeEngine(
            [_Chunk("delta", "I could not check that."), _Chunk("done", "")]
        )
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=retrieve,
        )

        frames = _collect(bridge.stream_turn("what is the refund policy?"))

        assert engine.requests[0].input.startswith("[Knowledge Base Context]")
        assert "Knowledge base lookup failed" in engine.requests[0].input
        assert engine.requests[0].input.endswith("what is the refund policy?")
        assert [frame.kind for frame in frames] == ["delta", "done"]
        assert frames[0].text == "I could not check that."

    def test_a_changed_final_retrieves_again(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        retrieved: list[str] = []

        async def retrieve(request, user):
            retrieved.append(request.input)
            return "[Knowledge Base Context]\nkb-fact\n[/Knowledge Base Context]"

        engine = _FakeEngine([_Chunk("delta", "Sure."), _Chunk("done", "")])
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=engine,
            retrieve_kb=retrieve,
        )

        async def scenario():
            bridge.prefetch_kb("what is the refund")
            await asyncio.sleep(0.05)
            async for _frame in bridge.stream_turn("how do refunds work?"):
                pass

        asyncio.run(scenario())

        assert retrieved == ["what is the refund", "how do refunds work?"]
        assert engine.requests[0].input.endswith("how do refunds work?")

    def test_a_growing_interim_restarts_the_prefetch(self):
        started: list[str] = []
        release = asyncio.Event()

        async def retrieve(request, user):
            started.append(request.input)
            await release.wait()
            return ""

        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=_FakeEngine(),
            retrieve_kb=retrieve,
        )

        async def scenario():
            bridge.prefetch_kb("what is the refund")
            await asyncio.sleep(0)
            bridge.prefetch_kb("what is the refund policy for the pro plan")
            await asyncio.sleep(0)
            release.set()
            await bridge.aclose()
            return started

        assert asyncio.run(scenario()) == [
            "what is the refund",
            "what is the refund policy for the pro plan",
        ]

    def test_aclose_cancels_a_running_prefetch(self):
        started = asyncio.Event()

        async def retrieve(request, user):
            started.set()
            await asyncio.sleep(30)
            return "never"

        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=_FakeEngine(),
            retrieve_kb=retrieve,
        )

        async def scenario():
            bridge.prefetch_kb("what is the refund policy")
            await started.wait()
            await bridge.aclose()

        asyncio.run(scenario())

    def test_an_agent_without_a_knowledge_base_never_prefetches(self):
        retrieved: list[str] = []

        async def retrieve(request, user):
            retrieved.append(request.input)
            return ""

        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(knowledgeBase={"names": []}),
            service=_FakeEngine(),
            retrieve_kb=retrieve,
        )

        async def scenario():
            bridge.prefetch_kb("what is the refund policy")
            await asyncio.sleep(0.05)

        asyncio.run(scenario())

        assert retrieved == []


# ---------------------------------------------------------------------------
# LiveKit adapter
# ---------------------------------------------------------------------------


class _RecordingBridge:
    def __init__(self, frames: list[VoiceTurnFrame]):
        self.frames = frames
        self.transcripts = []

    async def stream_turn(self, transcript: str):
        self.transcripts.append(transcript)
        for frame in self.frames:
            yield frame


def _chat_context() -> llm.ChatContext:
    context = llm.ChatContext.empty()
    context.add_message(role="user", content="old question")
    context.add_message(role="assistant", content="old answer")
    context.add_message(role="user", content="latest question")
    return context


class TestLiveKitAdapter:
    def test_only_the_latest_caller_text_reaches_the_engine(self):
        bridge = _RecordingBridge(
            [
                VoiceTurnFrame(kind="delta", text="ok"),
                VoiceTurnFrame(kind="done"),
            ]
        )
        adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p")

        async def run():
            stream = adapter.chat(chat_ctx=_chat_context())
            return [chunk async for chunk in stream]

        chunks = asyncio.run(run())

        assert bridge.transcripts == ["latest question"]
        assert [chunk.delta.content for chunk in chunks] == ["ok"]
        assert chunks[0].delta.role == "assistant"

    def test_livekit_history_and_tools_are_ignored(self):
        async def run_tool():
            raise AssertionError("LiveKit tool must not execute")

        class Tool:
            async def __call__(self):
                return await run_tool()

        bridge = _RecordingBridge(
            [VoiceTurnFrame(kind="delta", text="ok"), VoiceTurnFrame(kind="done")]
        )
        adapter = VoiceEngineLLM(bridge=bridge, model="m", provider="p")

        async def run():
            stream = adapter.chat(
                chat_ctx=_chat_context(),
                tools=[Tool()],
            )
            return [chunk async for chunk in stream]

        chunks = asyncio.run(run())

        assert [chunk.delta.content for chunk in chunks] == ["ok"]
        assert bridge.transcripts == ["latest question"]

    def test_latest_user_text_skips_non_user_items(self):
        context = _chat_context()
        context.items.append(
            llm.FunctionCall(
                call_id="call-1",
                name="demo_lookup",
                arguments="{}",
            )
        )

        assert latest_user_text(context) == "latest question"


# ---------------------------------------------------------------------------
# Real engine with a scripted model
# ---------------------------------------------------------------------------


class _ScriptedPlanner:
    def __init__(self, selections: list[dict]):
        self._selections = list(selections)
        self.calls = 0

    async def ainvoke(self, messages):
        self.calls += 1
        return AIMessage(content=json.dumps(self._selections.pop(0)))


def _split_once(text: str) -> list[str]:
    head, _, tail = text.partition(" ")
    return [head + (" " if tail else "")] + ([tail] if tail else [])


class _ScriptedModel:
    def __init__(self, replies: list[AIMessage]):
        self._replies = list(replies)
        self.calls = []
        self.bound_tools = []

    def bind_tools(self, tools):
        self.bound_tools.append([tool.name for tool in tools])
        return self

    async def ainvoke(self, messages):
        self.calls.append(list(messages))
        return self._replies.pop(0)

    async def astream(self, messages):
        reply = await self.ainvoke(messages)
        text = reply.content if isinstance(reply.content, str) else ""
        if not text:
            yield AIMessageChunk(
                content="",
                tool_calls=reply.tool_calls,
                id=reply.id,
            )
            return
        for piece in _split_once(text):
            yield AIMessageChunk(content=piece, id=reply.id)


class _StreamingScriptedModel(BaseChatModel):
    replies: list[AIMessage]

    @property
    def _llm_type(self) -> str:
        return "streaming-scripted"

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(
            generations=[ChatGeneration(message=self.replies.pop(0))]
        )

    def bind_tools(self, tools, **kwargs):
        return self

    async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
        reply = self.replies.pop(0)
        for piece in _split_once(str(reply.content)):
            yield ChatGenerationChunk(
                message=AIMessageChunk(content=piece, id=reply.id)
            )


class _RecordingConversationService(ConversationService):
    def __init__(self):
        self.saved = []
        self.transcripts = []

    async def load_history(self, db_session, conversation_id):
        return list(self.saved)

    async def save_message(
        self,
        db_session,
        request,
        user,
        conversation_id,
        message,
        persisted_ids=None,
        persisted_tool_call_ids=None,
        metadata=None,
    ):
        message_id = getattr(message, "id", None)
        tool_call_id = getattr(message, "tool_call_id", None)
        if message_id and persisted_ids is not None and message_id in persisted_ids:
            return
        if (
            tool_call_id
            and persisted_tool_call_ids is not None
            and tool_call_id in persisted_tool_call_ids
        ):
            return
        if message_id and persisted_ids is not None:
            persisted_ids.add(message_id)
        if tool_call_id and persisted_tool_call_ids is not None:
            persisted_tool_call_ids.add(tool_call_id)
        self.saved.append(message)

    async def save_transcript(
        self,
        db_session,
        request,
        user,
        conversation_id,
        content,
        frames,
        decisions=None,
    ):
        self.transcripts.append(
            {"content": content, "frames": frames, "request": request}
        )


def _patch_models(monkeypatch, planner, conversation) -> None:
    def create_chat_model(*, llm_request, user):
        if llm_request.action == "ToolSkillSelection":
            return planner
        return conversation

    monkeypatch.setattr(graph_factory, "create_chat_model", create_chat_model)
    monkeypatch.setattr(tool_skill_selector, "create_chat_model", create_chat_model)


def _engine_service(recorder, demo_tool) -> ChatService:
    service = ChatService(ToolRegistry(), SkillRegistry(), recorder, None)
    service.skill_registry.register(
        SkillConfig(name="demo-skill", description="Demo skill.")
    )
    # Voice/chat resolution is tenant-namespace only; mirror what
    # load_custom_skills would place in the tenant namespace.
    service.skill_registry.register_for_tenant(
        str(TENANT_ID),
        SkillConfig(name="demo-skill", description="Demo skill."),
    )

    async def _fake_load_custom_tools(request, user, db_session, registry):
        registry.register(demo_tool)

    service._load_custom_tools = _fake_load_custom_tools
    async def _fake_load_custom_skills(user, db_session):
        service.skill_registry.register_for_tenant(
            str(TENANT_ID),
            SkillConfig(name="demo-skill", description="Demo skill."),
        )
    service._load_custom_skills = _fake_load_custom_skills
    return service


async def _kb_injector(request, user) -> str:
    return "[Knowledge Base Context]\nkb-fact\n[/Knowledge Base Context]"


def _demo_tool(calls: list[str]):
    @tool
    def demo_lookup(query: str) -> str:
        """Look up a demo value."""
        calls.append(query)
        return "demo-result"

    return demo_lookup


def _tool_call_reply() -> AIMessage:
    return AIMessage(
        id="ai-tool",
        content="",
        tool_calls=[
            {
                "id": "call-1",
                "name": "demo_lookup",
                "args": {"query": "first question"},
                "type": "tool_call",
            }
        ],
    )


class TestRealEngineTurn:
    def test_engine_runs_persona_kb_skill_tool_and_persistence(
        self,
        monkeypatch,
    ):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        calls: list[str] = []
        planner = _ScriptedPlanner(
            [{"tool_names": ["demo_lookup"], "skill_names": ["demo-skill"]}]
        )
        conversation = _ScriptedModel(
            [_tool_call_reply(), AIMessage(id="ai-final", content="Done.")]
        )
        _patch_models(monkeypatch, planner, conversation)

        recorder = _RecordingConversationService()
        service = _engine_service(recorder, _demo_tool(calls))
        bridge = VoiceChatBridge(
            _claims(),
            _agent_settings(),
            service=service,
            retrieve_kb=_kb_injector,
        )

        frames = _collect_with_timeout(bridge.stream_turn("first question"))

        # The engine executed the configured tool exactly once.
        assert calls == ["first question"]
        assert conversation.bound_tools[0] == ["demo_lookup", "end_call", "hold_call"]
        # A voice turn skips the planner and binds every configured capability.
        assert planner.calls == 0

        # Persona, KB context, and the selected skill reached the model prompt.
        first_prompt = conversation.calls[0]
        system_text = first_prompt[0].content
        assert isinstance(first_prompt[0], SystemMessage)
        assert "Goal:\nHelp the caller." in system_text
        assert "You have access to the following skills" in system_text
        assert "demo-skill" in system_text
        human_text = next(
            message.content
            for message in first_prompt
            if isinstance(message, HumanMessage)
        )
        assert "[Knowledge Base Context]" in human_text
        assert "kb-fact" in human_text
        assert "first question" in human_text

        # The engine's normalized frames drove the voice turn.
        kinds = [frame.kind for frame in frames]
        assert "tool_call" in kinds
        assert "delta" in kinds
        assert kinds[-1] == "done"

        # The same engine persistence boundary was used for messages,
        # transcript, and commits.
        assert isinstance(recorder.saved[0], HumanMessage)
        assert recorder.saved[0].content.endswith("first question")
        assert any(isinstance(message, ToolMessage) for message in recorder.saved)
        assert any(
            isinstance(message, AIMessage) and message.content == "Done."
            for message in recorder.saved
        )
        assert len(recorder.transcripts) == 1
        assert recorder.transcripts[0]["content"] == "Done."
        assert any(
            frame.get("type") == "tool_call"
            for frame in recorder.transcripts[0]["frames"]
        )
        assert session.commits > 0

        saved_request = recorder.transcripts[0]["request"]
        assert saved_request.ref_id == str(FLOW_ID)
        assert saved_request.flow_version_id == str(FLOW_VERSION_ID)
        assert saved_request.channel == "voice"

    def test_second_turn_uses_engine_history(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        planner = _ScriptedPlanner(
            [
                {"tool_names": [], "skill_names": []},
                {"tool_names": [], "skill_names": []},
            ]
        )
        conversation = _ScriptedModel(
            [
                AIMessage(id="ai-1", content="First answer."),
                AIMessage(id="ai-2", content="Second answer."),
            ]
        )
        _patch_models(monkeypatch, planner, conversation)

        recorder = _RecordingConversationService()
        service = _engine_service(recorder, _demo_tool([]))
        settings = _agent_settings(tools=[], skills=[], knowledgeBase={"names": []})
        bridge = VoiceChatBridge(
            _claims(),
            settings,
            service=service,
            retrieve_kb=_noop_kb,
        )

        _collect_with_timeout(bridge.stream_turn("first question"))
        _collect_with_timeout(bridge.stream_turn("second question"))

        second_turn = conversation.calls[-1]
        human_messages = [
            message.content
            for message in second_turn
            if isinstance(message, HumanMessage)
        ]
        assert human_messages == ["first question", "second question"]
        assert second_turn[-1].content == "second question"

    def test_memory_window_keeps_only_the_latest_turns(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        planner = _ScriptedPlanner(
            [
                {"tool_names": [], "skill_names": []},
                {"tool_names": [], "skill_names": []},
            ]
        )
        conversation = _ScriptedModel(
            [
                AIMessage(id="ai-1", content="First answer."),
                AIMessage(id="ai-2", content="Second answer."),
            ]
        )
        _patch_models(monkeypatch, planner, conversation)

        recorder = _RecordingConversationService()
        service = _engine_service(recorder, _demo_tool([]))
        settings = _agent_settings(
            tools=[],
            skills=[],
            knowledgeBase={"names": []},
            memory={"provider": "short-term", "maxShortTermTurns": 1},
        )
        bridge = VoiceChatBridge(
            _claims(),
            settings,
            service=service,
            retrieve_kb=_noop_kb,
        )

        _collect_with_timeout(bridge.stream_turn("first question"))
        _collect_with_timeout(bridge.stream_turn("second question"))

        second_turn = conversation.calls[-1]
        assert not any(
            isinstance(message, HumanMessage) and message.content == "first question"
            for message in second_turn
        )
        assert any(
            isinstance(message, HumanMessage) and message.content == "second question"
            for message in second_turn
        )

    def test_test_mode_persists_messages(self, monkeypatch):
        session = _FakeSession()
        _patch_session(monkeypatch, session)
        planner = _ScriptedPlanner([{"tool_names": [], "skill_names": []}])
        conversation = _ScriptedModel([AIMessage(id="ai-1", content="Test answer.")])
        _patch_models(monkeypatch, planner, conversation)

        recorder = _RecordingConversationService()
        service = _engine_service(recorder, _demo_tool([]))
        settings = _agent_settings(tools=[], skills=[], knowledgeBase={"names": []})
        bridge = VoiceChatBridge(
            _claims(mode="test"),
            settings,
            service=service,
            retrieve_kb=_noop_kb,
        )

        frames = _collect_with_timeout(bridge.stream_turn("hello"))

        assert frames[-1].kind == "done"
        assert any(
            isinstance(message, HumanMessage) and message.content == "hello"
            for message in recorder.saved
        )
        assert any(
            isinstance(message, AIMessage) and message.content == "Test answer."
            for message in recorder.saved
        )
        assert len(recorder.transcripts) == 1
        assert session.commits > 0

    def test_text_reply_forwards_each_streamed_chunk_as_a_delta(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        planner = _ScriptedPlanner([])
        conversation = _StreamingScriptedModel(
            replies=[AIMessage(id="ai-1", content="Hello there.")]
        )
        _patch_models(monkeypatch, planner, conversation)

        service = _engine_service(_RecordingConversationService(), _demo_tool([]))
        settings = _agent_settings(tools=[], skills=[], knowledgeBase={"names": []})
        bridge = VoiceChatBridge(
            _claims(),
            settings,
            service=service,
            retrieve_kb=_noop_kb,
        )

        frames = _collect_with_timeout(bridge.stream_turn("hello"))

        deltas = [frame.text for frame in frames if frame.kind == "delta"]
        assert deltas == ["Hello ", "there."]

    def test_human_approval_pauses_and_fails_closed(self, monkeypatch):
        _patch_session(monkeypatch, _FakeSession())
        calls: list[str] = []
        planner = _ScriptedPlanner(
            [{"tool_names": ["demo_lookup"], "skill_names": []}]
        )
        conversation = _ScriptedModel([_tool_call_reply()])
        _patch_models(monkeypatch, planner, conversation)

        recorder = _RecordingConversationService()
        service = _engine_service(recorder, _demo_tool(calls))
        settings = _agent_settings(
            skills=[],
            knowledgeBase={"names": []},
            tools=[
                {
                    "tool": "demo",
                    "actions": [{"action": "lookup", "approval": "human"}],
                }
            ],
        )
        claims = _claims()
        bridge = VoiceChatBridge(
            claims,
            settings,
            service=service,
            retrieve_kb=_noop_kb,
        )

        frames = _collect_with_timeout(bridge.stream_turn("do the thing"))

        assert calls == []
        assert frames[-1].kind == "done"
        assert any(frame.text == VOICE_APPROVAL_APOLOGY for frame in frames)
        assert claims.conversation_id in service._pending_approval_conversations


# ---------------------------------------------------------------------------
# Turn serialization, cancellation, and interrupted-turn ordering
# ---------------------------------------------------------------------------


class _ControlledSession:
    def __init__(self, controller: "_CommitController"):
        self._controller = controller

    async def commit(self):
        controller = self._controller
        controller.commits += 1
        call = controller.commits
        controller.order.append(f"commit-start:{call}")
        if call == 1 and controller.block_first_commit:
            controller.first_commit_started.set()
            await controller.release_first_commit.wait()
        controller.order.append(f"commit-done:{call}")

    async def rollback(self):
        self._controller.order.append("rollback")


class _CommitController:
    def __init__(self, *, block_first_commit: bool = False):
        self.block_first_commit = block_first_commit
        self.commits = 0
        self.order: list[str] = []
        self.first_commit_started = asyncio.Event()
        self.release_first_commit = asyncio.Event()

    def context(self, _name=None):
        controller = self

        class _Context:
            async def __aenter__(self):
                return _ControlledSession(controller)

            async def __aexit__(self, *args):
                return None

        return _Context()


def _single_user_context(text: str) -> llm.ChatContext:
    context = llm.ChatContext.empty()
    context.add_message(role="user", content=text)
    return context


async def _drain_chunks(stream):
    return [chunk async for chunk in stream]


def _guard_test_bridge(service, **settings_overrides) -> VoiceChatBridge:
    settings = _agent_settings(
        tools=[],
        skills=[],
        knowledgeBase={"names": []},
        **settings_overrides,
    )
    return VoiceChatBridge(
        _claims(),
        settings,
        service=service,
        retrieve_kb=_noop_kb,
    )


def test_interrupted_turn_wait_is_bounded_and_does_not_swallow_cancel(monkeypatch):
    started = asyncio.Event()
    release = asyncio.Event()

    async def interrupt(_transcript: str, _heard: str) -> None:
        started.set()
        await release.wait()

    fake_stream = SimpleNamespace(
        _bridge=SimpleNamespace(interrupt_turn=interrupt),
    )
    monkeypatch.setattr(
        llm_adapter,
        "INTERRUPTED_TURN_COMMIT_TIMEOUT_SECONDS",
        0.05,
    )

    async def run():
        task = asyncio.create_task(
            VoiceEngineLLMStream._interrupt_turn(fake_stream, "hi", "half")
        )
        await asyncio.wait_for(started.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, 1)
        assert not release.is_set()
        release.set()
        await asyncio.sleep(0)

    asyncio.run(run())


class TestVoiceTurnGuard:
    def test_turns_for_one_conversation_serialize_until_release(self):
        service = ChatService(
            ToolRegistry(),
            SkillRegistry(),
            _RecordingConversationService(),
        )
        order: list[str] = []
        release_first = asyncio.Event()

        async def turn(name: str, wait: bool):
            async with service.voice_turn_guard("c1"):
                order.append(f"{name}:start")
                if wait:
                    await release_first.wait()
                order.append(f"{name}:end")

        async def run():
            first = asyncio.create_task(turn("first", True))
            await asyncio.sleep(0)
            second = asyncio.create_task(turn("second", False))
            await asyncio.sleep(0.01)
            assert order == ["first:start"]
            release_first.set()
            await asyncio.gather(first, second)

        asyncio.run(run())

        assert order == [
            "first:start",
            "first:end",
            "second:start",
            "second:end",
        ]
        assert service._voice_turn_gates == {}

    def test_guard_is_reentrant_within_one_turn_scope(self):
        service = ChatService(
            ToolRegistry(),
            SkillRegistry(),
            _RecordingConversationService(),
        )

        async def run():
            async with service.voice_turn_guard("c1"):
                async with service.voice_turn_guard("c1"):
                    return True

        assert asyncio.run(asyncio.wait_for(run(), 1)) is True
        assert service._voice_turn_gates == {}

    def test_cancelled_waiter_does_not_block_or_leak_the_gate(self):
        service = ChatService(
            ToolRegistry(),
            SkillRegistry(),
            _RecordingConversationService(),
        )

        async def run():
            held = asyncio.Event()
            release = asyncio.Event()

            async def holder():
                async with service.voice_turn_guard("c1"):
                    held.set()
                    await release.wait()

            async def waiter():
                async with service.voice_turn_guard("c1"):
                    return "entered"

            first = asyncio.create_task(holder())
            await held.wait()
            second = asyncio.create_task(waiter())
            await asyncio.sleep(0)
            second.cancel()
            with pytest.raises(asyncio.CancelledError):
                await second
            release.set()
            await first
            async with service.voice_turn_guard("c1"):
                return True

        assert asyncio.run(run()) is True
        assert service._voice_turn_gates == {}

    def test_cancelled_holder_releases_the_lock_for_the_next_turn(self):
        service = ChatService(
            ToolRegistry(),
            SkillRegistry(),
            _RecordingConversationService(),
        )

        async def run():
            held = asyncio.Event()
            started = asyncio.Event()

            async def holder():
                async with service.voice_turn_guard("c1"):
                    held.set()
                    await asyncio.Event().wait()

            async def next_turn():
                async with service.voice_turn_guard("c1"):
                    started.set()

            first = asyncio.create_task(holder())
            await held.wait()
            second = asyncio.create_task(next_turn())
            await asyncio.sleep(0)
            assert not started.is_set()
            first.cancel()
            with pytest.raises(asyncio.CancelledError):
                await first
            await asyncio.wait_for(started.wait(), 1)
            await second

        asyncio.run(run())
        assert service._voice_turn_gates == {}


class TestVoiceTurnSerialization:
    def test_stream_turn_holds_the_guard_until_its_commit_finishes(
        self,
        monkeypatch,
    ):
        controller = _CommitController(block_first_commit=True)

        async def fake_stream(request, user, db_session=None):
            controller.order.append(f"engine:{request.input}")
            yield _Chunk("delta", "First answer.")
            yield _Chunk("done", "First answer.")

        service = ChatService(
            ToolRegistry(),
            SkillRegistry(),
            _RecordingConversationService(),
        )
        service.stream_normalized = fake_stream
        bridge = _guard_test_bridge(service)
        monkeypatch.setattr(
            chat_bridge,
            "get_db_session_context",
            controller.context,
        )

        async def run():
            first = asyncio.create_task(
                _drain_chunks(bridge.stream_turn("first question"))
            )
            await asyncio.wait_for(controller.first_commit_started.wait(), 1)
            second = asyncio.create_task(
                _drain_chunks(bridge.stream_turn("second question"))
            )
            await asyncio.sleep(0.02)
            assert controller.order == [
                "engine:first question",
                "commit-start:1",
            ]
            controller.release_first_commit.set()
            return await asyncio.gather(first, second)

        first_frames, second_frames = asyncio.run(run())

        assert first_frames[-1].kind == "done"
        assert second_frames[-1].kind == "done"
        assert controller.order == [
            "engine:first question",
            "commit-start:1",
            "commit-done:1",
            "engine:second question",
            "commit-start:2",
            "commit-done:2",
        ]
        assert service._voice_turn_gates == {}

    def test_barge_in_commits_before_the_next_turn_and_survives_second_cancel(
        self,
        monkeypatch,
    ):
        controller = _CommitController(block_first_commit=True)
        history_snapshots: list[list[tuple[str, str]]] = []

        recorder = _RecordingConversationService()
        original_save = recorder.save_message

        async def recording_save(*args, **kwargs):
            message = kwargs["message"]
            controller.order.append(f"save:{type(message).__name__}")
            return await original_save(*args, **kwargs)

        recorder.save_message = recording_save

        async def fake_stream(request, user, db_session=None):
            controller.order.append(f"engine:{request.input}")
            if request.input == "first question":
                yield _Chunk("delta", "Half an ans")
                await asyncio.Event().wait()
            else:
                history_snapshots.append(
                    [
                        (type(message).__name__, message.content)
                        for message in recorder.saved
                    ]
                )
                yield _Chunk("delta", "Full answer.")
                yield _Chunk("done", "Full answer.")

        service = ChatService(ToolRegistry(), SkillRegistry(), recorder)
        service.stream_normalized = fake_stream
        bridge = _guard_test_bridge(service)
        monkeypatch.setattr(
            chat_bridge,
            "get_db_session_context",
            controller.context,
        )
        claims = _claims()
        events = VoiceSessionEvents(claims.conversation_id)
        adapter = VoiceEngineLLM(
            bridge=bridge,
            model="m",
            provider="p",
            events=events,
        )

        async def run():
            first_stream = adapter.chat(
                chat_ctx=_single_user_context("first question")
            )
            first_chunk = await first_stream.__anext__()
            assert first_chunk.delta.content == "Half an ans"
            events.state("speaking")
            closer = asyncio.create_task(first_stream.aclose())
            await asyncio.wait_for(controller.first_commit_started.wait(), 1)

            second_stream = adapter.chat(
                chat_ctx=_single_user_context("second question")
            )
            second_task = asyncio.create_task(_drain_chunks(second_stream))
            await asyncio.sleep(0.02)
            assert controller.order == [
                "engine:first question",
                "save:HumanMessage",
                "save:AIMessage",
                "commit-start:1",
            ]

            first_stream._task.cancel()
            await asyncio.sleep(0.02)
            assert not first_stream._task.done()
            assert controller.order[-1] == "commit-start:1"

            controller.release_first_commit.set()
            await asyncio.wait_for(closer, 2)
            second_chunks = await asyncio.wait_for(second_task, 2)
            await events.aclose()
            return first_chunk, second_chunks

        first_chunk, second_chunks = asyncio.run(run())

        assert first_chunk.delta.content == "Half an ans"
        assert second_chunks[0].delta.content == "Full answer."
        assert history_snapshots == [
            [("HumanMessage", "first question"), ("AIMessage", "Half an ans")]
        ]
        assert controller.order == [
            "engine:first question",
            "save:HumanMessage",
            "save:AIMessage",
            "commit-start:1",
            "commit-done:1",
            "engine:second question",
            "commit-start:2",
            "commit-done:2",
        ]
        assert service._voice_turn_gates == {}

    def test_cancelled_turn_before_speech_persists_nothing_and_releases_guard(
        self,
        monkeypatch,
    ):
        controller = _CommitController()

        async def fake_stream(request, user, db_session=None):
            if request.input == "first question":
                yield _Chunk("delta", "Half an ans")
                await asyncio.Event().wait()
            else:
                yield _Chunk("delta", "Second answer.")
                yield _Chunk("done", "Second answer.")

        recorder = _RecordingConversationService()
        service = ChatService(ToolRegistry(), SkillRegistry(), recorder)
        service.stream_normalized = fake_stream
        bridge = _guard_test_bridge(service)
        monkeypatch.setattr(
            chat_bridge,
            "get_db_session_context",
            controller.context,
        )
        claims = _claims()
        events = VoiceSessionEvents(claims.conversation_id)
        adapter = VoiceEngineLLM(
            bridge=bridge,
            model="m",
            provider="p",
            events=events,
        )

        async def run():
            first_stream = adapter.chat(
                chat_ctx=_single_user_context("first question")
            )
            first = await first_stream.__anext__()
            await asyncio.wait_for(first_stream.aclose(), 2)
            second_stream = adapter.chat(
                chat_ctx=_single_user_context("second question")
            )
            second = await asyncio.wait_for(_drain_chunks(second_stream), 2)
            await events.aclose()
            return first, second

        first, second = asyncio.run(run())

        assert first.delta.content == "Half an ans"
        assert second[0].delta.content == "Second answer."
        assert recorder.saved == []
        assert controller.commits == 1
        assert service._voice_turn_gates == {}
