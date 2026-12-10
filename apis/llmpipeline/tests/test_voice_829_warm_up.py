"""#829 L6: the chat graph is built before the first caller turn, not during it."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest

from app.features.auth.authenticated_user import User
from app.features.langgraph.services import chat_service as chat_service_module
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from voice_agent import chat_bridge
from voice_agent.chat_bridge import VoiceChatBridge, build_voice_llm_request
from voice_agent.metadata import VoiceJobClaims


def _claims() -> VoiceJobClaims:
    return VoiceJobClaims(
        room_name="voice-room",
        flow_version_id=UUID("44444444-4444-4444-4444-444444444444"),
        flow_id=UUID("33333333-3333-3333-3333-333333333333"),
        tenant_id=UUID("11111111-1111-1111-1111-111111111111"),
        user_id=UUID("22222222-2222-2222-2222-222222222222"),
        conversation_id=str(uuid4()),
        mode="live",
        space_id="space-1",
        env_type="dev",
        worker_token="worker-token",
        username="voice-829",
        email="voice-829@example.com",
    )


def _settings() -> dict:
    return {
        "agentName": "Warm Agent",
        "llm": {"provider": "openai", "model": "gpt-4o-mini"},
        "persona": {"systemPrompt": "Be brief."},
    }


class _Chunk:
    def __init__(self, type_: str, output: str) -> None:
        self.type = type_
        self.output = output


class _Session:
    async def commit(self) -> None:
        return None


class _SessionContext:
    async def __aenter__(self):
        return _Session()

    async def __aexit__(self, *args) -> None:
        return None


class _Service:
    def __init__(self, warm_seconds: float = 0.05, warm_error: Exception | None = None):
        self.events: list[str] = []
        self.warm_seconds = warm_seconds
        self.warm_error = warm_error

    async def warm_graph(self, request, user, db_session) -> None:
        self.events.append("warm-start")
        await asyncio.sleep(self.warm_seconds)
        if self.warm_error is not None:
            raise self.warm_error
        self.events.append("warm-end")

    async def stream_normalized(self, request, user, db_session=None, resume_decisions=None):
        self.events.append("turn")
        yield _Chunk("delta", "Hi.")
        yield _Chunk("done", "")


@pytest.fixture(autouse=True)
def _session(monkeypatch):
    monkeypatch.setattr(chat_bridge, "get_db_session_context", lambda _name: _SessionContext())


def _bridge(service: _Service) -> VoiceChatBridge:
    return VoiceChatBridge(claims=_claims(), agent_settings=_settings(), service=service)


async def _turn(bridge: VoiceChatBridge) -> list[str]:
    return [frame.kind async for frame in bridge.stream_turn("hello")]


def test_the_first_turn_waits_for_the_warm_up_instead_of_building_the_graph_itself():
    service = _Service()

    async def scenario():
        bridge = _bridge(service)
        bridge.start_warm_up()
        return await _turn(bridge)

    frames = asyncio.run(scenario())

    assert service.events == ["warm-start", "warm-end", "turn"]
    assert frames[-1] == "done"


def test_a_failed_warm_up_does_not_stop_the_turn():
    service = _Service(warm_error=RuntimeError("vault unreachable"))

    async def scenario():
        bridge = _bridge(service)
        bridge.start_warm_up()
        return await _turn(bridge)

    frames = asyncio.run(scenario())

    assert service.events == ["warm-start", "turn"]
    assert "delta" in frames and frames[-1] == "done"


def test_an_interrupted_first_turn_leaves_the_warm_up_running():
    service = _Service(warm_seconds=0.2)

    async def scenario():
        bridge = _bridge(service)
        bridge.start_warm_up()
        turn = asyncio.create_task(_turn(bridge))
        await asyncio.sleep(0.05)
        turn.cancel()
        await asyncio.gather(turn, return_exceptions=True)
        await asyncio.sleep(0.3)
        await bridge.aclose()

    asyncio.run(scenario())

    assert service.events == ["warm-start", "warm-end"]


def test_ending_the_call_cancels_a_warm_up_still_running():
    service = _Service(warm_seconds=5)

    async def scenario():
        bridge = _bridge(service)
        bridge.start_warm_up()
        await asyncio.sleep(0.05)
        await asyncio.wait_for(bridge.aclose(), timeout=1)

    asyncio.run(scenario())

    assert service.events == ["warm-start"]


def test_warm_up_runs_once_even_if_started_twice():
    service = _Service()

    async def scenario():
        bridge = _bridge(service)
        bridge.start_warm_up()
        bridge.start_warm_up()
        await _turn(bridge)

    asyncio.run(scenario())

    assert service.events.count("warm-start") == 1


def test_the_warmed_graph_is_the_one_a_real_turn_finds_in_the_cache(monkeypatch):
    builds: list[object] = []

    def _build(**_kwargs):
        graph = object()
        builds.append(graph)
        return graph

    monkeypatch.setattr(chat_service_module, "build_chat_graph", _build)
    service = ChatService(
        tool_registry=ToolRegistry(),
        skill_registry=SkillRegistry(),
        conversation_service=object(),
    )
    service._load_turn_tools = AsyncMock()
    user = User(
        user_id=uuid4(),
        username="voice-829",
        email="voice-829@example.com",
        roles=["User"],
        tenant_id=uuid4(),
    )
    claims, settings = _claims(), _settings()
    warm_request = build_voice_llm_request(claims, settings, chat_bridge.WARM_UP_TRANSCRIPT)
    turn_request = build_voice_llm_request(claims, settings, "what are your hours?")

    asyncio.run(service.warm_graph(warm_request, user, db_session=object()))
    turn_graph = service._graph(request=turn_request, user=user)

    assert len(builds) == 1
    assert turn_graph is builds[0]
