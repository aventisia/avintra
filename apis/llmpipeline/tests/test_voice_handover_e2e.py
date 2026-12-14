"""End-to-end manager handover through the live local stack.

The test logs in to AccountsAPIs, creates a primary and two manager VoiceAgent
flows in WorkspaceAPIs, publishes them in the production order a user follows,
selects the managers from the same published-agent list the Studio picker reads,
reads the live resolved settings, and drives the real ``ManagerHandover`` and
``VoiceSession`` confirmation gate on that payload. It proves the API-produced
registry works with the runtime: yes switches, no and unclear answers stay, a
manager can reach a peer, and a manager can hand back to the primary.

Run from ``apis/llmpipeline`` with the stack up:

    $env:VOICE_E2E = "1"
    ./venv/Scripts/python.exe -m pytest tests/test_voice_handover_e2e.py -q

The stack uses local provider credentials, so the test never calls a model.
Cleanup flips ``IsPublished`` in the local workspace database first because the
product has no unpublish endpoint and the API refuses to delete a flow with a
published version.
"""

from __future__ import annotations

import asyncio
import json
import os
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from livekit.agents import llm

from voice_agent.agent_switch import ENGINE_PIPELINE
from voice_agent.handover import (
    AGENT_ROLE_MANAGER,
    AGENT_ROLE_PRIMARY,
    ManagerHandover,
)
from voice_agent.session_runtime import VoiceSession

pytestmark = pytest.mark.skipif(
    os.getenv("VOICE_E2E") != "1",
    reason="set VOICE_E2E=1 with the local stack running",
)

ACCOUNTS_URL = os.getenv("VOICE_E2E_ACCOUNTS_URL", "https://localhost:4000/api")
WORKSPACE_URL = os.getenv("VOICE_E2E_WORKSPACE_URL", "https://localhost:4001/api")
EMAIL = os.getenv("VOICE_E2E_EMAIL", "rahmat@aventisia.com")
PASSWORD = os.getenv("VOICE_E2E_PASSWORD", "Post@123")

VOICE_NODE_NAME = "CreateVoiceAIAgent"
RUN_ID = uuid4().hex[:8]


class LiveWorkspace:
    """Small authenticated client for the local Accounts and Workspace APIs."""

    def __init__(self) -> None:
        self.client = httpx.Client(verify=False, timeout=60)
        response = self.client.post(
            f"{ACCOUNTS_URL}/auth/login",
            json={"email": EMAIL, "pwd": PASSWORD},
        )
        body = self._body(response)
        self.token = str(body["data"]["accessToken"])
        self.headers = {
            "Authorization": f"Bearer {self.token}",
            "X-Env-Type": "dev",
        }

    def call(self, method: str, path: str, **kwargs):
        response = self.client.request(
            method, f"{WORKSPACE_URL}{path}", headers=self.headers, **kwargs
        )
        return self._body(response)["data"]

    def logoff(self) -> None:
        self.client.put(f"{ACCOUNTS_URL}/me/logoff", headers=self.headers)

    @staticmethod
    def _body(response: httpx.Response) -> dict:
        try:
            body = response.json()
        except ValueError as error:
            raise AssertionError(
                f"{response.request.method} {response.request.url} "
                f"returned {response.status_code}: {response.text[:1000]}"
            ) from error
        status = int(body.get("statusCode") or response.status_code)
        if response.status_code >= 400 or status >= 400:
            raise AssertionError(
                f"{response.request.method} {response.request.url} "
                f"returned {response.status_code}: {body.get('message')}"
            )
        return body


def _enabled_models(api: LiveWorkspace) -> dict[str, dict]:
    rows = api.call("GET", "/tenant-model-provider/enabled-models")
    models: dict[str, dict] = {}
    for capability in ("Text", "Stt", "Tts"):
        for row in rows:
            if row.get("capability") != capability:
                continue
            if not row.get("providerType") or not row.get("modelId"):
                continue
            models[capability] = {
                "provider": row["providerType"],
                "model": row["modelId"],
            }
            break
    if len(models) < 3:
        pytest.skip("the tenant has no pipeline Text, Stt, and Tts models enabled")
    return models


def _model_config(model: dict) -> dict:
    return {
        **model,
        "credential_name": "",
        "temperature": 1,
        "top_p": 1,
        "max_output_tokens": None,
        "reasoning_effort": "medium",
    }


def _inputs(node: dict) -> dict[str, dict]:
    return {entry["key"]: entry for entry in node["data"]["inputs"] if "key" in entry}


def _patch_primary_node(
    graph: dict,
    *,
    models: dict[str, dict],
    manager_flow_ids: list[str],
) -> None:
    for node in graph["nodes"]:
        if node.get("data", {}).get("name") != VOICE_NODE_NAME:
            continue
        inputs = _inputs(node)
        inputs["__EngineMode__Voice"]["value"] = ENGINE_PIPELINE
        inputs["__ModelConfig__Voice"]["value"] = _model_config(models["Text"])
        inputs["__ModelConfig__SpeechToText"]["value"] = _model_config(models["Stt"])
        inputs["__ModelConfig__TextToSpeech"]["value"] = _model_config(models["Tts"])
        if "__VoiceConfig__TextToSpeech" in inputs:
            inputs["__VoiceConfig__TextToSpeech"]["value"] = {
                "language": "en",
                "voice": "alloy",
                "speed": 1,
            }
        inputs["__FirstSpeaker__Voice"]["value"] = "human"
        inputs["__Introduction__Voice"]["value"] = ""
        inputs["__RedactionTranscriptEnabled__Voice"]["value"] = False
        inputs["__RedactionRecordingEnabled__Voice"]["value"] = False
        inputs["__RedactionCategories__Voice"]["value"] = []
        inputs["__ManagerAgents__Voice"]["value"] = manager_flow_ids
        inputs["__ManagerAgent__Voice"]["value"] = (
            manager_flow_ids[0] if manager_flow_ids else ""
        )
        return
    raise AssertionError(f"the flow has no {VOICE_NODE_NAME} node")


def _create_voice_flow(api: LiveWorkspace, name: str) -> str:
    flow = api.call("POST", "/flow", json={"type": "VoiceAgent", "name": name})
    return str(flow["id"])


def _load_flow(api: LiveWorkspace, flow_id: str) -> dict:
    return api.call("GET", f"/flow/load/{flow_id}")


def _save_flow(api: LiveWorkspace, loaded: dict, graph: dict) -> None:
    api.call(
        "PUT",
        "/flow/save",
        json={
            "id": loaded["id"],
            "versionId": loaded["versionId"],
            "thumbnail": "none",
            "reactFlowObject": json.dumps(graph),
            "inputOutputObject": loaded.get("inputOutputObject") or "",
            "flowVariablesObject": loaded.get("flowVariablesObject"),
        },
    )


def _publish_flow(api: LiveWorkspace, loaded: dict) -> None:
    api.call(
        "PUT",
        "/flow/publish",
        json={
            "id": loaded["versionId"],
            "flowId": loaded["id"],
            "name": loaded["name"],
            "description": loaded.get("description") or "",
            "thumbnail": "none",
            "type": "VoiceAgent",
        },
    )


def _publish_agent(
    api: LiveWorkspace,
    *,
    name: str,
    models: dict[str, dict],
    manager_flow_ids: list[str],
) -> dict:
    flow_id = _create_voice_flow(api, name)
    loaded = _load_flow(api, flow_id)
    graph = json.loads(loaded["reactFlowObject"])
    _patch_primary_node(
        graph,
        models=models,
        manager_flow_ids=manager_flow_ids,
    )
    _save_flow(api, loaded, graph)
    _publish_flow(api, loaded)
    return {
        "flow_id": flow_id,
        "version_id": str(loaded["versionId"]),
        "name": name,
    }


async def _unpublish_versions(flow_ids: list[str]) -> None:
    from sqlalchemy import text

    from app.core.config import settings
    from app.core.database import get_db_session_context

    statement = text(
        'update "agent_FlowVersions" set "IsPublished" = false '
        'where "FlowId" = :flow_id'
    )
    async with get_db_session_context(settings.POSTGRESQL_WORKSPACE_DB_NAME) as session:
        for flow_id in flow_ids:
            await session.execute(
                statement, {"flow_id": UUID(flow_id)}
            )
        await session.commit()


def _cleanup(api: LiveWorkspace, flow_ids: list[str]) -> None:
    try:
        asyncio.run(_unpublish_versions(flow_ids))
    except Exception:
        pass
    for flow_id in reversed(flow_ids):
        try:
            api.call("DELETE", f"/flow/{flow_id}")
        except Exception:
            pass
    try:
        api.logoff()
    except Exception:
        pass


@pytest.fixture(scope="module")
def live_handover() -> dict:
    api = LiveWorkspace()
    flow_ids: list[str] = []
    try:
        models = _enabled_models(api)
        manager_a = _publish_agent(
            api,
            name=f"E2E Handover Manager A {RUN_ID}",
            models=models,
            manager_flow_ids=[],
        )
        flow_ids.append(manager_a["flow_id"])
        manager_b = _publish_agent(
            api,
            name=f"E2E Handover Manager B {RUN_ID}",
            models=models,
            manager_flow_ids=[],
        )
        flow_ids.append(manager_b["flow_id"])

        published_managers = {
            row["name"]: row
            for row in api.call("GET", "/agent/published")
            if row.get("type") == "VoiceAgent"
            and row.get("isPublished") is True
            and not row.get("isArchived")
        }
        manager_flow_ids = []
        for manager in (manager_a, manager_b):
            published = published_managers[manager["name"]]
            assert published["refId"] == manager["flow_id"]
            manager_flow_ids.append(published["refId"])

        primary = _publish_agent(
            api,
            name=f"E2E Handover Primary {RUN_ID}",
            models=models,
            manager_flow_ids=manager_flow_ids,
        )
        flow_ids.append(primary["flow_id"])

        settings = api.call(
            "GET",
            f"/assist/voice/settings/{primary['version_id']}?mode=live",
        )
        yield {
            "primary": primary,
            "managers": [manager_a, manager_b],
            "published_agents": api.call("GET", "/agent/published"),
            "settings": settings,
        }
    finally:
        _cleanup(api, flow_ids)


def _handover(settings: dict) -> ManagerHandover:
    claims = SimpleNamespace(
        username="E2E Caller",
        email=None,
        conversation_id="e2e-handover",
    )
    return ManagerHandover(claims, settings)


def _session(handover: ManagerHandover) -> VoiceSession:
    session = object.__new__(VoiceSession)
    session.handover = handover
    session.agent_session = SimpleNamespace(
        current_agent=SimpleNamespace(chat_ctx=llm.ChatContext.empty())
    )
    session.engine = ENGINE_PIPELINE
    session.claims = handover.claims
    session.escalation = None
    session.consent_gate = None
    session.consent_exchange = False
    session.handover_question_captured = True
    session.handover_switching = False
    session.handover_gate_task = None
    session.handover_reask_task = None
    session.handover_answer_text = None
    session.handover_interim_task = None
    session.events = SimpleNamespace(resume_listening=lambda: None)
    session.prepared: list[dict] = []
    session.scheduled: list = []
    session.reasks: list[str] = []
    session.failures: list = []

    async def prepare_handover(
        target,
        reason,
        history,
        *,
        settings=None,
        request_id=None,
    ):
        session.prepared.append(
            {
                "settings": settings,
                "reason": reason,
                "history": history,
                "request_id": request_id,
            }
        )
        return SimpleNamespace(engine=ENGINE_PIPELINE)

    session.prepare_handover = prepare_handover
    session.schedule_switch = session.scheduled.append
    session.fail_handover = lambda *args, **kwargs: session.failures.append(args)
    session._schedule_handover_reask = session.reasks.append
    session._speak_handover_failure = lambda: session.failures.append("spoken")
    return session


def test_published_agent_list_exposes_every_flow_the_picker_saves(live_handover) -> None:
    published = {row["refId"]: row for row in live_handover["published_agents"]}
    for agent in [live_handover["primary"], *live_handover["managers"]]:
        row = published[agent["flow_id"]]
        assert row["type"] == "VoiceAgent"
        assert row["isPublished"] is True
        assert row["isArchived"] is False
        assert row["name"] == agent["name"]


def test_live_settings_expose_a_flat_manager_registry(live_handover) -> None:
    settings = live_handover["settings"]
    managers = live_handover["managers"]

    assert settings["engineMode"] == ENGINE_PIPELINE
    chain = settings["managerChain"]
    assert [entry["flowId"] for entry in chain] == [
        manager["flow_id"] for manager in managers
    ]
    assert [entry["flowVersionId"] for entry in chain] == [
        manager["version_id"] for manager in managers
    ]
    assert [entry["agentName"] for entry in chain] == [
        manager["name"] for manager in managers
    ]
    assert all(entry["engineMode"] == ENGINE_PIPELINE for entry in chain)
    assert all(entry["llm"]["provider"] for entry in chain)
    assert all(entry["stt"]["model"] for entry in chain)
    assert all(entry["tts"]["model"] for entry in chain)

    handover = _handover(settings)
    assert handover.primary_id == live_handover["primary"]["flow_id"]
    assert [candidate["id"] for candidate in handover.candidates()] == [
        manager["flow_id"] for manager in managers
    ]
    assert all(
        candidate["role"] == AGENT_ROLE_MANAGER
        for candidate in handover.candidates()
    )
    assert [candidate["depth"] for candidate in handover.candidates()] == [1, 2]
    assert handover.resolve_target(live_handover["primary"]["flow_id"]) is None


def test_primary_switches_only_after_the_caller_says_yes(live_handover) -> None:
    handover = _handover(live_handover["settings"])
    session = _session(handover)
    manager = live_handover["managers"][0]

    answer = asyncio.run(
        VoiceSession.delegate(session, manager["flow_id"], "billing question")
    )

    assert answer.startswith("HANDOVER_CONFIRMATION_REQUIRED")
    assert manager["name"] in answer
    assert handover.pending is not None
    assert handover.pending.target_id == manager["flow_id"]
    assert handover.pending.reason == "billing question"
    assert session.prepared == []
    assert session.scheduled == []
    assert handover.active_index == 0

    asyncio.run(session._handle_handover_answer("yes, please"))

    assert handover.pending is None
    assert session.handover_switching is True
    [prepared] = session.prepared
    manager_settings = prepared["settings"]
    assert manager_settings["agentId"] == manager["flow_id"]
    assert manager_settings["flowId"] == manager["flow_id"]
    assert manager_settings["flowVersionId"] == manager["version_id"]
    assert manager_settings["agentRole"] == AGENT_ROLE_MANAGER
    assert manager_settings["agentDepth"] == 1
    assert manager_settings["agentName"] == manager["name"]
    assert manager_settings["engineMode"] == ENGINE_PIPELINE
    assert manager_settings["llm"]["provider"]
    assert manager_settings["llm"]["model"]
    assert [entry["flowId"] for entry in manager_settings["managerChain"]] == [
        live_handover["managers"][1]["flow_id"]
    ]
    assert len(session.scheduled) == 1
    assert session.reasks == []
    assert session.failures == []


def test_no_and_unclear_answers_keep_the_current_agent(live_handover) -> None:
    manager = live_handover["managers"][0]

    declined = _session(_handover(live_handover["settings"]))
    asyncio.run(VoiceSession.delegate(declined, manager["flow_id"], "billing"))
    asyncio.run(declined._handle_handover_answer("no thanks"))
    assert declined.handover.pending is None
    assert declined.prepared == []
    assert declined.scheduled == []

    unclear = _session(_handover(live_handover["settings"]))
    asyncio.run(VoiceSession.delegate(unclear, manager["flow_id"], "billing"))
    asyncio.run(unclear._handle_handover_answer("what happens then"))
    assert unclear.handover.pending is not None
    assert unclear.handover.pending.attempts == 1
    assert unclear.reasks
    assert unclear.prepared == []
    assert unclear.scheduled == []

    unclear.handover.pending.attempts = 2
    asyncio.run(unclear._handle_handover_answer("maybe later"))
    assert unclear.handover.pending is None
    assert unclear.prepared == []
    assert unclear.scheduled == []


def test_a_manager_reaches_a_peer_and_returns_to_the_primary(live_handover) -> None:
    primary = live_handover["primary"]
    manager_a, manager_b = live_handover["managers"]
    handover = _handover(live_handover["settings"])
    session = _session(handover)

    handover.activate(
        {
            "id": manager_a["flow_id"],
            "name": manager_a["name"],
            "versionId": manager_a["version_id"],
            "role": AGENT_ROLE_MANAGER,
            "depth": 1,
        }
    )
    assert [candidate["id"] for candidate in handover.candidates()] == [
        manager_b["flow_id"],
        primary["flow_id"],
    ]

    asyncio.run(VoiceSession.delegate(session, manager_b["flow_id"], "needs a peer"))
    asyncio.run(session._handle_handover_answer("no"))
    assert session.prepared == []
    assert session.scheduled == []

    asyncio.run(VoiceSession.delegate(session, manager_b["flow_id"], "needs a peer"))
    asyncio.run(session._handle_handover_answer("yes"))
    assert session.prepared[-1]["settings"]["agentId"] == manager_b["flow_id"]
    assert session.prepared[-1]["settings"]["agentRole"] == AGENT_ROLE_MANAGER
    assert session.prepared[-1]["settings"]["agentDepth"] == 2
    handover.activate(
        {
            "id": manager_b["flow_id"],
            "name": manager_b["name"],
            "versionId": manager_b["version_id"],
            "role": AGENT_ROLE_MANAGER,
            "depth": 2,
        }
    )

    asyncio.run(VoiceSession.delegate(session, primary["flow_id"], "finished"))
    asyncio.run(session._handle_handover_answer("yes"))
    primary_settings = session.prepared[-1]["settings"]
    assert primary_settings["agentId"] == primary["flow_id"]
    assert primary_settings["flowId"] == primary["flow_id"]
    assert primary_settings["flowVersionId"] == primary["version_id"]
    assert primary_settings["agentRole"] == AGENT_ROLE_PRIMARY
    assert primary_settings["agentDepth"] == 0
    assert primary_settings["agentName"] == primary["name"]
    assert [entry["flowId"] for entry in primary_settings["managerChain"]] == [
        manager_a["flow_id"],
        manager_b["flow_id"],
    ]
    assert session.failures == []
