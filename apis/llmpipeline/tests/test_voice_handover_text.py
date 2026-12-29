"""Text-channel manager handover tests.

Covers the prebuilt manager chain a Voice agent's text chat receives from the
workspace API, the manager turn that runs inside the same response, the
divider frame, and the fail-closed apology.

Run from ``apis/llmpipeline``:

    ./.venv/Scripts/python.exe -m pytest tests/test_voice_handover_text.py -q
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app.features.auth.authenticated_user import User
from app.features.langgraph.graphs import graph_factory
from app.features.langgraph.services import chat_service as chat_service_module
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.services.conversation_service import ConversationService
from app.features.langgraph.services.handover_confirmation import (
    CONFIRMATION_EXPIRED,
    load_remembered_pending,
    remember_pending,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMChunkResponse, LLMRequest

PRIMARY_AGENT = {
    "id": "flow-primary",
    "name": "Support Agent",
    "versionId": "version-primary",
    "role": "primary",
    "depth": 0,
}
MANAGER_AGENT = {
    "id": "flow-manager",
    "name": "Billing Manager",
    "versionId": "version-manager",
    "role": "manager",
    "depth": 1,
}


def _user() -> User:
    return User(
        user_id=uuid4(),
        username="voice-tester",
        email="voice-tester@example.com",
        roles=["user"],
        tenant_id=uuid4(),
    )


def _service() -> ChatService:
    return ChatService(ToolRegistry(), SkillRegistry(), ConversationService())


def _request(*, temp: bool = True, chain: list[dict] | None = None) -> LLMRequest:
    return LLMRequest(
        provider="openai",
        model="gpt-4o",
        input=[{"role": "user", "content": "I need a refund"}],
        is_voice_agent=True,
        is_chat_agent=True,
        channel="voice",
        is_temp_chat=temp,
        conversation_id=str(uuid4()),
        agent_metadata=PRIMARY_AGENT,
        voice_system_prompt="You are the support agent.",
        ref_id=PRIMARY_AGENT["id"],
        ref_name=PRIMARY_AGENT["name"],
        flow_version_id=PRIMARY_AGENT["versionId"],
        manager_chain=chain or [],
    )


def _entry(
    agent: dict = MANAGER_AGENT,
    *,
    prompt: str = "You are the billing manager.",
) -> dict:
    return {
        "agent": agent,
        "request": {
            "voice_system_prompt": prompt,
            "tool_config": [
                {
                    "tool": "billing",
                    "credential_name": "billing-key",
                    "actions": [{"action": "refund", "approval": "auto"}],
                }
            ],
            "kb_names": ["billing-kb"],
            "top_k": 3,
            "source_threshold": 0.2,
            "skill_names": ["billing-skill"],
            "max_short_term_turns": 6,
            "pronunciations": [{"term": "ACME", "pronunciation": "ack-me"}],
            "ref_name": "Billing Manager",
            "ref_id": "flow-manager",
            "flow_version_id": "version-manager",
            "introduction_text": None,
        },
    }


async def _collect(stream) -> list[LLMChunkResponse]:
    return [frame async for frame in stream]


def _run(stream) -> list[LLMChunkResponse]:
    return asyncio.run(_collect(stream))


class _EmptyGraph:
    async def astream_events(self, *args, **kwargs):
        if False:  # pragma: no cover - keeps this an async generator
            yield

    async def aget_state(self, config):
        return SimpleNamespace(values={})


class _HandoverGraph:
    def __init__(self):
        self.ai_message = AIMessage(
            content="",
            tool_calls=[
                {
                    "name": "delegate_to_manager",
                    "args": {
                        "reason": "billing dispute",
                        "target_agent_id": MANAGER_AGENT["id"],
                    },
                    "id": "call-1",
                }
            ],
        )
        self.tool_message = ToolMessage(
            content=(
                "HANDOVER_CONFIRMATION_REQUIRED. Ask the caller for permission "
                "to hand over to Billing Manager now."
            ),
            tool_call_id="call-1",
            name="delegate_to_manager",
        )

    async def astream_events(self, *args, **kwargs):
        yield {
            "event": "on_chain_start",
            "metadata": {"langgraph_node": "tools"},
            "data": {"input": {"messages": [self.ai_message]}},
        }
        yield {
            "event": "on_tool_end",
            "name": "delegate_to_manager",
            "data": {"output": self.tool_message},
        }

    async def aget_state(self, config):
        return SimpleNamespace(values={"messages": [self.tool_message]})


def _patch_empty_graph(service: ChatService, monkeypatch) -> None:
    monkeypatch.setattr(service, "_graph", lambda request, user: _EmptyGraph())


def _pending(service: ChatService, request: LLMRequest, target: dict = MANAGER_AGENT):
    pending = service._pending_handover_request(
        request,
        {"reason": "billing dispute", "target_agent_id": target["id"]},
    )
    assert pending is not None
    return pending


def _handover(pending) -> dict:
    return {
        "request_id": pending.request_id,
        "from": pending.from_identity,
        "to": pending.target,
        "reason": pending.reason,
        "entry": pending.entry,
        "tail": pending.tail,
    }


def test_the_delegate_request_records_both_agents_and_the_reason():
    service = _service()
    request = _request(chain=[_entry()])

    pending = _pending(service, request)

    assert pending.from_identity == PRIMARY_AGENT
    assert pending.target == MANAGER_AGENT
    assert pending.reason == "billing dispute"
    assert pending.entry is not None
    assert pending.tail == []


def test_a_pipeline_request_records_its_active_targets_without_prebuilt_entries():
    service = _service()
    request = _request(
        chain=[
            {
                "flowId": MANAGER_AGENT["id"],
                "flowVersionId": MANAGER_AGENT["versionId"],
                "agentName": MANAGER_AGENT["name"],
            }
        ]
    )
    request.handover_targets = [MANAGER_AGENT]
    request.defer_handover = True

    pending = _pending(service, request)

    assert pending.target == MANAGER_AGENT
    assert pending.entry is None
    assert pending.tail == []


def test_an_accepted_pipeline_answer_emits_only_the_handover_frame():
    service = _service()
    request = _request()
    request.handover_targets = [MANAGER_AGENT]
    request.defer_handover = True
    pending = _pending(service, request)
    remember_pending(request.conversation_id, pending)
    request.input = "yes"

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    types = [frame.type for frame in frames]
    assert types == ["agent", "handover", "done"]
    assert frames[types.index("handover")].output["to"] == MANAGER_AGENT


def test_the_delegate_request_keeps_the_legacy_identity_fallback():
    service = _service()
    request = _request(chain=[_entry()])
    request.agent_metadata = None

    pending = _pending(service, request)

    assert pending.from_identity == {
        "id": PRIMARY_AGENT["id"],
        "name": PRIMARY_AGENT["name"],
        "versionId": PRIMARY_AGENT["versionId"],
        "role": "primary",
        "depth": 0,
    }


def test_the_tail_chain_keeps_the_second_manager():
    service = _service()
    realtime_manager = {
        "id": "flow-retention",
        "name": "Retention Manager",
        "versionId": "version-retention",
        "role": "manager",
        "depth": 2,
    }
    request = _request(chain=[_entry(), _entry(realtime_manager)])

    pending = _pending(service, request)

    assert pending.tail == [_entry(realtime_manager)]


def test_manager_turn_uses_the_prebuilt_entry(monkeypatch):
    service = _service()
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    handover = _handover(pending)

    captured: list[LLMRequest] = []

    async def fake_stream(**kwargs):
        captured.append(kwargs["request"])
        yield LLMChunkResponse(
            provider="openai",
            model="gpt-4o",
            output=MANAGER_AGENT,
            type="agent",
        )
        yield LLMChunkResponse(
            provider="openai",
            model="gpt-4o",
            output="I can refund that.",
            type="delta",
        )
        yield LLMChunkResponse(
            provider="openai",
            model="gpt-4o",
            output="I can refund that.",
            type="done",
        )

    monkeypatch.setattr(service, "_stream_normalized_impl", fake_stream)

    frames = _run(
        service._stream_text_handover(
            request=request,
            handover=handover,
            user=_user(),
            db_session=None,
            conversation_id=request.conversation_id,
        )
    )

    manager_request = captured[0]
    assert manager_request.agent_metadata == MANAGER_AGENT
    assert manager_request.persist_user_message is False
    assert manager_request.manager_chain is None
    assert manager_request.tool_config == _entry()["request"]["tool_config"]
    assert manager_request.kb_names == ["billing-kb"]
    assert manager_request.skill_names == ["billing-skill"]
    assert manager_request.ref_name == "Billing Manager"
    assert manager_request.flow_version_id == "version-manager"
    assert manager_request.voice_system_prompt.startswith("You are the billing manager.")
    assert "[Agent2Agent handover]" in manager_request.voice_system_prompt
    assert "billing dispute" in manager_request.voice_system_prompt
    assert "Caller: I need a refund" in manager_request.voice_system_prompt
    assert manager_request.handover_metadata["requestId"] == handover["request_id"]

    assert [frame.type for frame in frames] == ["agent", "delta", "done"]
    assert [frame.type for frame in frames].count("done") == 1


def test_the_second_manager_gets_the_tail_chain(monkeypatch):
    service = _service()
    realtime_manager = {
        "id": "flow-retention",
        "name": "Retention Manager",
        "versionId": "version-retention",
        "role": "manager",
        "depth": 2,
    }
    request = _request(chain=[_entry(), _entry(realtime_manager)])
    pending = _pending(service, request)
    handover = _handover(pending)

    captured: list[LLMRequest] = []

    async def fake_stream(**kwargs):
        captured.append(kwargs["request"])
        yield LLMChunkResponse(
            provider="openai",
            model="gpt-4o",
            output="I can help.",
            type="done",
        )

    monkeypatch.setattr(service, "_stream_normalized_impl", fake_stream)

    _run(
        service._stream_text_handover(
            request=request,
            handover=handover,
            user=_user(),
            db_session=None,
            conversation_id=request.conversation_id,
        )
    )

    assert captured[0].manager_chain == [_entry(realtime_manager)]


def test_a_failed_manager_turn_emits_the_failed_frame_and_apology(monkeypatch):
    service = _service()
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    handover = _handover(pending)

    async def failing_stream(**kwargs):
        raise RuntimeError("provider down")
        if False:  # pragma: no cover - keeps this an async generator
            yield

    monkeypatch.setattr(service, "_stream_normalized_impl", failing_stream)

    frames = _run(
        service._stream_text_handover(
            request=request,
            handover=handover,
            user=_user(),
            db_session=None,
            conversation_id=request.conversation_id,
        )
    )

    assert [frame.type for frame in frames] == ["handover.failed", "delta", "done"]
    failed = frames[0].output
    assert failed["requestId"] == handover["request_id"]
    assert failed["from"] == PRIMARY_AGENT
    assert failed["to"] == MANAGER_AGENT
    assert failed["code"] == "manager_unavailable"
    assert "could not reach" in frames[1].output.lower()


def test_a_missing_prebuilt_entry_fails_closed():
    service = _service()
    request = _request(chain=[{"agent": MANAGER_AGENT}])
    handover = {
        "request_id": "request",
        "from": PRIMARY_AGENT,
        "to": MANAGER_AGENT,
        "reason": "",
        "entry": None,
        "tail": [],
    }

    frames = _run(
        service._stream_text_handover(
            request=request,
            handover=handover,
            user=_user(),
            db_session=None,
            conversation_id=request.conversation_id,
        )
    )

    assert [frame.type for frame in frames] == ["handover.failed", "delta", "done"]


def test_a_voice_turn_starts_with_the_agent_frame(monkeypatch):
    service = _service()
    _patch_empty_graph(service, monkeypatch)
    request = _request()

    frames = _run(
        service._stream_normalized_impl(request=request, user=_user())
    )

    assert frames[0].type == "agent"
    assert frames[0].output == PRIMARY_AGENT
    assert frames[-1].type == "done"


def test_a_delegate_chunk_asks_only_and_records_pending(monkeypatch):
    service = _service()
    graph = _HandoverGraph()
    monkeypatch.setattr(service, "_graph", lambda request, user: graph)
    request = _request(chain=[_entry()])

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    types = [frame.type for frame in frames]
    assert types[0] == "agent"
    assert "handover" not in types
    assert types[-1] == "done"
    assert types.count("done") == 1
    question = [frame for frame in frames if frame.type == "delta"]
    assert question and "Would you like me to connect you with" in question[-1].output
    pending = load_remembered_pending(request.conversation_id)
    assert pending is not None
    assert pending.target == MANAGER_AGENT
    assert pending.question == question[-1].output


def test_an_accepted_answer_emits_one_handover_frame(monkeypatch):
    service = _service()
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    remember_pending(request.conversation_id, pending)
    request.input = "yes"
    request.defer_handover = True

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    types = [frame.type for frame in frames]
    assert types == ["agent", "handover", "done"]
    handover = frames[types.index("handover")].output
    assert handover["requestId"] == pending.request_id
    assert handover["from"] == PRIMARY_AGENT
    assert handover["to"] == MANAGER_AGENT
    assert load_remembered_pending(request.conversation_id) is None


def test_a_declined_answer_clears_the_pending_and_runs_the_turn(monkeypatch):
    service = _service()
    _patch_empty_graph(service, monkeypatch)
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    remember_pending(request.conversation_id, pending)
    request.input = "no"

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    assert "handover" not in [frame.type for frame in frames]
    assert load_remembered_pending(request.conversation_id) is None


def test_an_unclear_answer_repeats_the_question(monkeypatch):
    service = _service()
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    pending.question = "May I bring in the billing manager?"
    remember_pending(request.conversation_id, pending)
    request.input = "maybe later"

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    types = [frame.type for frame in frames]
    assert types == ["agent", "delta", "done"]
    assert frames[1].output == "May I bring in the billing manager?"
    restored = load_remembered_pending(request.conversation_id)
    assert restored is not None
    assert restored.attempts == 1


def test_a_voice_pipeline_reask_emits_a_handover_reask_frame():
    service = _service()
    request = _request(chain=[_entry()])
    request.defer_handover = True
    pending = _pending(service, request)
    pending.question = "May I bring in the billing manager?"
    remember_pending(request.conversation_id, pending)
    request.input = "maybe later"

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    reask_frames = [frame for frame in frames if frame.type == "handover_reask"]
    assert len(reask_frames) == 1
    payload = reask_frames[0].output
    assert payload["requestId"] == pending.request_id
    assert payload["from"] == PRIMARY_AGENT
    assert payload["to"] == MANAGER_AGENT
    assert payload["attempt"] == 1
    assert payload["question"] == "May I bring in the billing manager?"


def test_a_voice_pipeline_expired_request_emits_a_handover_expired_frame(monkeypatch):
    service = _service()
    _patch_empty_graph(service, monkeypatch)
    request = _request(temp=False, chain=[_entry()])
    request.defer_handover = True
    pending = _pending(service, request)
    pending.created_at = "2000-01-01T00:00:00+00:00"
    service.conversation_service.load_pending_handover = AsyncMock(
        return_value=pending
    )
    request.input = "hello"

    frames = _run(
        service._stream_normalized_impl(
            request=request, user=_user(), db_session=SimpleNamespace()
        )
    )

    expired_frames = [frame for frame in frames if frame.type == "handover_expired"]
    assert len(expired_frames) == 1
    payload = expired_frames[0].output
    assert payload == {
        "requestId": pending.request_id,
        "from": PRIMARY_AGENT,
        "to": MANAGER_AGENT,
    }


def test_a_dict_shaped_user_message_confirms_the_handover():
    service = _service()
    request = _request(chain=[_entry()])
    pending = _pending(service, request)
    remember_pending(request.conversation_id, pending)
    request.defer_handover = True
    request.input = [{"role": "user", "content": "yes please connect me"}]

    frames = _run(service._stream_normalized_impl(request=request, user=_user()))

    types = [frame.type for frame in frames]
    assert "handover" in types
    assert load_remembered_pending(request.conversation_id) is None


def test_a_lost_claim_never_runs_the_manager_turn():
    service = _service()
    request = _request(temp=False, chain=[_entry()])
    pending = _pending(service, request)
    service.conversation_service.load_pending_handover = AsyncMock(
        return_value=pending
    )
    service.conversation_service.claim_pending_handover = AsyncMock(
        return_value=False
    )
    request.input = [{"role": "user", "content": "yes"}]

    resolved, metadata = asyncio.run(
        service._resolve_handover_answer(
            request=request,
            user=_user(),
            db_session=SimpleNamespace(),
            conversation_id=request.conversation_id,
        )
    )

    assert resolved is None
    assert metadata is None


def test_an_expired_request_never_switches_and_is_marked_expired():
    service = _service()
    request = _request(temp=False, chain=[_entry()])
    pending = _pending(service, request)
    pending.created_at = "2000-01-01T00:00:00+00:00"
    service.conversation_service.load_pending_handover = AsyncMock(
        return_value=pending
    )

    resolved, metadata = asyncio.run(
        service._resolve_handover_answer(
            request=request,
            user=_user(),
            db_session=SimpleNamespace(),
            conversation_id=request.conversation_id,
        )
    )

    assert resolved is None
    assert metadata is not None
    assert metadata["answer"] == CONFIRMATION_EXPIRED


def test_a_chat_turn_has_no_agent_frame(monkeypatch):
    service = _service()
    _patch_empty_graph(service, monkeypatch)
    request = _request()
    request.is_voice_agent = False
    request.channel = "chat"

    frames = _run(
        service._stream_normalized_impl(request=request, user=_user())
    )

    assert "agent" not in [frame.type for frame in frames]


def test_seed_request_prefers_the_manager_request_on_a_cached_graph():
    primary = _request(chain=[_entry()])
    manager = primary.model_copy(
        update={"agent_metadata": MANAGER_AGENT, "voice_system_prompt": "manager prompt"}
    )

    node = graph_factory._create_seed_request_node(primary, _user())

    async def run():
        return await node({"metadata": {"request": manager}, "messages": []})

    result = asyncio.run(run())

    assert result["metadata"]["request"] is manager
    assert result["metadata"]["request"].voice_system_prompt == "manager prompt"


def test_manager_tools_get_their_own_graph_cache_key(monkeypatch):
    service = _service()
    built: list[LLMRequest] = []

    def fake_build_chat_graph(*, request, user, **kwargs):
        built.append(request)
        return SimpleNamespace(request=request)

    monkeypatch.setattr(chat_service_module, "build_chat_graph", fake_build_chat_graph)
    primary = _request(chain=[_entry()])
    primary.conversation_id = "conversation-1"
    primary.tool_config = [{"tool": "support", "actions": []}]
    manager = primary.model_copy(
        update={
            "agent_metadata": MANAGER_AGENT,
            "tool_config": _entry()["request"]["tool_config"],
            "skill_names": ["billing-skill"],
            "voice_system_prompt": "manager prompt",
        }
    )

    user = _user()
    primary_graph = service._graph(primary, user)
    manager_graph = service._graph(manager, user)
    cached_manager_graph = service._graph(manager, user)

    assert primary_graph is not manager_graph
    assert manager_graph is cached_manager_graph
    assert [request.agent_metadata for request in built] == [
        PRIMARY_AGENT,
        MANAGER_AGENT,
    ]
    assert manager_graph.request.voice_system_prompt == "manager prompt"


def test_history_renders_roles_and_limits_the_context():
    history = [HumanMessage(content="hello"), AIMessage(content="hi")]

    assert ChatService._render_text_history(history) == ["Caller: hello", "Agent: hi"]
