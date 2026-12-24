"""Approval resume re-validation for Home chat connectors (PT-APPR-04).

Covers the per-turn catalog gate on approval resume: platform active + tenant
toggle, owned active catalog row, allowed non-blocked action, custom tool
env/space/share rules, and credential ownership/type/share/deletion. The
checkpointed request must not execute any call once a check fails.

Run from ``apis/llmpipeline``:

    ./venv/bin/python -m pytest tests/test_connector_resume_gate.py -q
"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from langchain_core.messages import AIMessage

from app.features.auth.authenticated_user import User
from app.features.custom_tools.models import Tool
from app.features.langgraph.schemas.skill_registry_models import ResourceUserAccess
from app.features.langgraph.services import chat_service as chat_service_module
from app.features.langgraph.services.chat_service import ChatService
from app.features.langgraph.tools.sandbox.automation_ee import expand_source_calls
from app.features.langgraph.services.connector_resume_gate import (
    TenantPlatformTool,
    UserTool,
    VaultCredential,
    paused_tool_calls,
    validate_resumed_connector_tools,
)
from app.features.langgraph.skills.skill_registry import SkillRegistry
from app.features.langgraph.tools.tool_registry import ToolRegistry
from app.features.llm_providers.llm_providers_schemas import LLMRequest
from app.features.platform_tools.models import PlatformTool

CONVERSATION_ID = "55555555-5555-5555-5555-555555555555"


class _FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)


class _FakeSession:
    """Returns rows keyed by the selected entity class."""

    def __init__(self, rows):
        self.rows = rows
        self.statements = []

    async def get(self, entity, identity):
        return next((row for row in self.rows.get(entity, []) if row.id == identity), None)

    async def execute(self, statement):
        self.statements.append(statement)
        entity = statement.column_descriptions[0]["entity"]
        return _FakeResult(self.rows.get(entity, []))


def _user(env_type="dev", space_id=None):
    return User(
        user_id=uuid4(),
        username="u",
        roles=["r"],
        tenant_id=uuid4(),
        access_token="x",
        env_type=env_type,
        space_id=str(space_id) if space_id else None,
    )


def _request_with_entry(user_tool_id, tool="github", action="issues.create", **config):
    return LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        action="LandingChat",
        conversation_id=CONVERSATION_ID,
        tool_config=[
            {
                "user_tool_id": str(user_tool_id),
                "tool": tool,
                "credential_type": config.get("credential_type", "GitHub"),
                "credential_id": config.get("credential_id"),
                "credential_personal": config.get("credential_personal", False),
                "actions": [{"action": action, "approval": config.get("approval", "human")}],
            }
        ],
    )


def _call(name="github.api.issues.create", call_id="call-1"):
    return [{"id": call_id, "name": name, "args": {}}]


def _platform_setup(user, *, platform_active=True, tenant_enabled=True):
    platform = PlatformTool(
        id=uuid4(),
        name="GitHub",
        parsed_schema={"operations": [{"operationId": "github.issues.create"}]},
        is_popular=False,
        is_disabled=False,
        is_active=platform_active,
    )
    mapping = (
        [
            TenantPlatformTool(
                id=uuid4(),
                tenant_id=user.tenant_id,
                platform_tool_id=platform.id,
                created_by_user_id=user.user_id,
            )
        ]
        if tenant_enabled
        else []
    )
    return platform, mapping


def _entry(user, **kwargs):
    defaults = dict(
        id=uuid4(),
        tenant_id=user.tenant_id,
        user_id=user.user_id,
        platform_tool_id=None,
        tool_id=None,
        credential_id=None,
        auth_method="api_key",
        source_tenant_credential_id=None,
        connection_error_code=None,
        actions=[{"action": "issues.create", "approval": "human"}],
        is_active=True,
        created_by_user_id=user.user_id,
    )
    defaults.update(kwargs)
    return UserTool(**defaults)


def _personal_credential(user, **kwargs):
    defaults = dict(
        id=uuid4(),
        tenant_id=user.tenant_id,
        space_id=None,
        env_type="Dev",
        scope="User",
        name="GitHub personal",
        type="GitHub",
        is_disabled=False,
        is_tenant_wide_access=False,
        created_by_user_id=user.user_id,
    )
    defaults.update(kwargs)
    return VaultCredential(**defaults)


def _space_credential(user, **kwargs):
    defaults = dict(
        id=uuid4(),
        tenant_id=user.tenant_id,
        space_id=None,
        env_type="Dev",
        scope="Space",
        name="GitHub shared",
        type="GitHub",
        is_disabled=False,
        is_tenant_wide_access=True,
        created_by_user_id=uuid4(),
    )
    defaults.update(kwargs)
    return VaultCredential(**defaults)


def _run_validation(tool_calls, request, user, rows, current_connectors=None):
    session = _FakeSession(rows)
    reasons = []
    if current_connectors is None:
        current_connectors = [
            {
                "userToolId": (
                    config.get("user_tool_id")
                    if isinstance(config, dict)
                    else getattr(config, "user_tool_id", None)
                ),
                "credentialType": (
                    config.get("credential_type")
                    if isinstance(config, dict)
                    else getattr(config, "credential_type", None)
                ),
            }
            for config in request.tool_config or []
        ]
    client = AsyncMock()
    client.get.return_value = SimpleNamespace(
        raise_for_status=lambda: None,
        json=lambda: {"data": current_connectors},
    )
    client_context = AsyncMock()
    client_context.__aenter__.return_value = client

    with patch("httpx.AsyncClient", return_value=client_context):
        allowed = asyncio.run(
            validate_resumed_connector_tools(
                tool_calls, request, user, session, reasons
            )
        )
    return allowed, reasons


def _valid_personal_setup(user):
    platform, mapping = _platform_setup(user)
    credential = _personal_credential(user)
    entry = _entry(
        user,
        platform_tool_id=platform.id,
        credential_id=credential.id,
        actions=[{"action": "issues.create", "approval": "human"}],
    )
    request = _request_with_entry(
        entry.id,
        credential_id=str(credential.id),
        credential_type="GitHub",
        credential_personal=True,
    )
    rows = {
        UserTool: [entry],
        PlatformTool: [platform],
        TenantPlatformTool: mapping,
        ResourceUserAccess: [],
        VaultCredential: [credential],
    }
    return entry, request, rows, platform, credential


def test_valid_personal_platform_call_passes():
    user = _user()
    _entry_row, request, rows, _platform, _credential = _valid_personal_setup(user)

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert allowed, reasons


def test_platform_kill_switch_fails_closed():
    user = _user()
    entry, request, rows, platform, _credential = _valid_personal_setup(user)
    platform.is_active = False

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "platform tool" in reasons[0]


def test_missing_tenant_toggle_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, _credential = _valid_personal_setup(user)
    rows[TenantPlatformTool] = []

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "switched off" in reasons[0]


def test_inactive_catalog_entry_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    entry.is_active = False

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "not usable" in reasons[0]


def test_blocked_action_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    entry.actions = [{"action": "issues.create", "approval": "blocked"}]

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "blocked" in reasons[0]


def test_resumed_save_automation_with_a_blocked_source_action_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    entry.actions = [{"action": "issues.create", "approval": "blocked"}]
    source = {"name": "issues", "tool": "github_api_issues_create"}
    paused = [{"id": "call-1", "name": "save_automation", "args": {"sources": [source]}}]

    allowed, reasons = _run_validation(expand_source_calls(paused), request, user, rows)

    assert not allowed
    assert "blocked" in reasons[0]


def test_removed_action_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    entry.actions = [{"action": "issues.list", "approval": "human"}]

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "no longer allowed" in reasons[0]


def test_deleted_credential_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, _credential = _valid_personal_setup(user)
    rows[VaultCredential] = []

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "gone or disabled" in reasons[0]


def test_disabled_credential_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, credential = _valid_personal_setup(user)
    rows[VaultCredential] = [credential]
    # The query filters disabled rows, so the fake returns none when disabled.
    credential.is_disabled = True
    rows[VaultCredential] = []

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "credential" in reasons[0]


def test_credential_type_mismatch_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, credential = _valid_personal_setup(user)
    credential.type = "Slack"

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "wrong type" in reasons[0]


def test_stale_platform_credential_type_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    allowed, reasons = _run_validation(
        _call(),
        request,
        user,
        rows,
        current_connectors=[
            {"userToolId": str(entry.id), "credentialType": "Slack"}
        ],
    )

    assert not allowed
    assert "credential type" in reasons[0]


def test_missing_current_connector_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, _credential = _valid_personal_setup(user)

    allowed, reasons = _run_validation(
        _call(), request, user, rows, current_connectors=[]
    )

    assert not allowed
    assert "no longer available" in reasons[0]


def test_another_users_personal_credential_fails_closed():
    user = _user()
    _entry_row, request, rows, _platform, credential = _valid_personal_setup(user)
    credential.created_by_user_id = uuid4()

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "not owned" in reasons[0]


def test_swapped_attached_credential_fails_closed():
    user = _user()
    entry, request, rows, _platform, _credential = _valid_personal_setup(user)
    entry.credential_id = uuid4()

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "attached credential changed" in reasons[0]


def test_space_credential_is_rejected_even_when_shared():
    user = _user()
    platform, mapping = _platform_setup(user)
    credential = _space_credential(user, is_tenant_wide_access=False, env_type="Dev")
    entry = _entry(user, platform_tool_id=platform.id, credential_id=credential.id)
    request = _request_with_entry(
        entry.id,
        credential_id=str(credential.id),
        credential_type="GitHub",
    )
    rows = {
        UserTool: [entry],
        PlatformTool: [platform],
        TenantPlatformTool: mapping,
        ResourceUserAccess: [],
        VaultCredential: [credential],
    }

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "personal credential" in reasons[0]

    rows[ResourceUserAccess] = [
        ResourceUserAccess(
            id=uuid4(),
            tenant_id=user.tenant_id,
            resource_type="VaultCredential",
            resource_id=credential.id,
            access_level="View",
            user_id=user.user_id,
        )
    ]
    allowed, reasons = _run_validation(_call(), request, user, rows)
    assert not allowed
    assert "personal credential" in reasons[0]


def test_space_credential_in_other_env_fails_closed():
    user = _user(env_type="prod")
    platform, mapping = _platform_setup(user)
    credential = _space_credential(user, env_type="Dev")
    entry = _entry(user, platform_tool_id=platform.id, credential_id=credential.id)
    request = _request_with_entry(
        entry.id,
        credential_id=str(credential.id),
        credential_type="GitHub",
    )
    rows = {
        UserTool: [entry],
        PlatformTool: [platform],
        TenantPlatformTool: mapping,
        ResourceUserAccess: [],
        VaultCredential: [credential],
    }

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "personal credential" in reasons[0]


def test_tenant_credential_is_rejected():
    user = _user()
    platform, mapping = _platform_setup(user)
    credential = _space_credential(user, scope="Tenant", is_tenant_wide_access=False)
    entry = _entry(user, platform_tool_id=platform.id, credential_id=credential.id)
    request = _request_with_entry(
        entry.id,
        credential_id=str(credential.id),
        credential_type="GitHub",
    )
    rows = {
        UserTool: [entry],
        PlatformTool: [platform],
        TenantPlatformTool: mapping,
        ResourceUserAccess: [],
        VaultCredential: [credential],
    }

    allowed, reasons = _run_validation(_call(), request, user, rows)

    assert not allowed
    assert "personal credential" in reasons[0]


def test_custom_tool_requires_env_space_and_access():
    space_id = uuid4()
    user = _user(env_type="prod", space_id=space_id)
    custom = Tool(
        id=uuid4(),
        tenant_id=user.tenant_id,
        space_id=space_id,
        env_type="Prod",
        name="MyTool",
        type="Custom",
        base_url="https://example.test",
        authentication_type="None",
        is_tenant_wide_access=True,
        is_active=True,
        is_disabled=False,
        created_by_user_id=uuid4(),
    )
    entry = _entry(
        user,
        tool_id=custom.id,
        actions=[{"action": "run", "approval": "human"}],
    )
    request = _request_with_entry(
        entry.id,
        tool="MyTool",
        action="run",
        credential_type=None,
        credential_id=None,
    )
    rows = {
        UserTool: [entry],
        Tool: [custom],
        ResourceUserAccess: [],
        VaultCredential: [],
    }

    allowed, reasons = _run_validation(_call("MyTool_run"), request, user, rows)
    assert allowed, reasons

    custom.space_id = uuid4()
    allowed, reasons = _run_validation(_call("MyTool_run"), request, user, rows)
    assert not allowed
    assert "custom tool" in reasons[0]

    custom.space_id = space_id
    custom.is_tenant_wide_access = False
    allowed, reasons = _run_validation(_call("MyTool_run"), request, user, rows)
    assert not allowed
    assert "not shared" in reasons[0]

    rows[ResourceUserAccess] = [
        ResourceUserAccess(
            id=uuid4(),
            tenant_id=user.tenant_id,
            resource_type="Tool",
            resource_id=custom.id,
            access_level="Edit",
            user_id=user.user_id,
        )
    ]
    allowed, reasons = _run_validation(_call("MyTool_run"), request, user, rows)
    assert allowed, reasons


def test_no_auth_custom_tool_passes_without_credential():
    user = _user()
    custom = Tool(
        id=uuid4(),
        tenant_id=user.tenant_id,
        space_id=None,
        env_type="Dev",
        name="NoAuth",
        type="Custom",
        base_url="https://example.test",
        authentication_type="None",
        is_tenant_wide_access=True,
        is_active=True,
        is_disabled=False,
    )
    entry = _entry(
        user,
        tool_id=custom.id,
        actions=[{"action": "run", "approval": "human"}],
    )
    request = _request_with_entry(
        entry.id,
        tool="NoAuth",
        action="run",
        credential_type=None,
        credential_id=None,
    )
    rows = {
        UserTool: [entry],
        Tool: [custom],
        ResourceUserAccess: [],
        VaultCredential: [],
    }

    allowed, reasons = _run_validation(_call("NoAuth_run"), request, user, rows)

    assert allowed, reasons


def test_custom_tool_dotted_operation_alias_is_gated():
    user = _user()
    custom = Tool(
        id=uuid4(),
        tenant_id=user.tenant_id,
        space_id=None,
        env_type="Dev",
        name="MyTool",
        type="Custom",
        base_url="https://example.test",
        authentication_type="None",
        is_tenant_wide_access=True,
        is_active=True,
        is_disabled=False,
    )
    entry = _entry(
        user,
        tool_id=custom.id,
        actions=[{"action": "issues.create", "approval": "human"}],
    )
    request = _request_with_entry(
        entry.id,
        tool="MyTool",
        action="issues.create",
        credential_type=None,
        credential_id=None,
    )
    rows = {
        UserTool: [entry],
        Tool: [custom],
        ResourceUserAccess: [],
        VaultCredential: [],
    }

    allowed, reasons = _run_validation(
        _call("MyTool_issues.create"), request, user, rows
    )
    assert allowed, reasons

    # The alias must not weaken the gate when the action is no longer allowed.
    entry.actions = [{"action": "other", "approval": "human"}]
    allowed, reasons = _run_validation(
        _call("MyTool_issues.create"), request, user, rows
    )
    assert not allowed
    assert "no longer allowed" in reasons[0]


def test_non_connector_agent_call_is_not_gated():
    user = _user()
    request = LLMRequest(
        provider="openai",
        model="gpt-test",
        input="hi",
        is_chat_agent=True,
        tool_config=[
            {
                "tool": "outlook",
                "credential_name": "space-credential",
                "actions": [{"action": "send_email", "approval": "human"}],
            }
        ],
    )
    session = _FakeSession({})

    allowed = asyncio.run(
        validate_resumed_connector_tools(
            _call("outlook_send_email"), request, user, session
        )
    )

    assert allowed
    assert session.statements == []


def test_paused_tool_calls_reads_latest_ai_message():
    state = SimpleNamespace(
        values={
            "messages": [
                AIMessage(content="", tool_calls=[]),
                AIMessage(
                    content="",
                    tool_calls=[{"id": "c1", "name": "t", "args": {}}],
                ),
            ]
        }
    )
    assert [call["id"] for call in paused_tool_calls(state)] == ["c1"]
    assert paused_tool_calls(None) is None


def _collect(service, request, user, graph, db_session):
    async def collect():
        return [
            chunk
            async for chunk in service._stream_normalized_impl(
                request,
                user,
                db_session,
                resume_decisions={"call-1": "approve"},
            )
        ]

    with (
        patch.object(service, "_graph_for_conversation", return_value=graph),
        patch.object(service, "_create_final_response", return_value=SimpleNamespace(output="done")),
        patch.object(chat_service_module, "pending_approval_tool_calls", return_value=[]),
    ):
        return asyncio.run(collect())


def test_resume_returns_error_frame_without_invoking_graph():
    user = _user()
    entry_id = uuid4()
    request = _request_with_entry(entry_id, credential_id=str(uuid4()))
    request.is_temp_chat = True
    state = SimpleNamespace(
        values={
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "call-1", "name": "github_api_issues_create", "args": {}}],
                )
            ]
        }
    )
    streamed = []

    async def astream_events(*_args, **_kwargs):
        streamed.append(True)
        yield

    graph = SimpleNamespace(
        aget_state=AsyncMock(return_value=state),
        astream_events=astream_events,
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)

    with patch.object(
        chat_service_module,
        "validate_resumed_connector_tools",
        AsyncMock(return_value=False),
    ):
        frames = _collect(service, request, user, graph, object())

    assert streamed == []
    assert [frame.type for frame in frames] == ["error"]
    assert frames[0].output == "Tool no longer available."


def test_resume_runs_gate_and_passes_through_when_available():
    user = _user()
    entry = _entry(
        user,
        platform_tool_id=uuid4(),
        credential_id=uuid4(),
        actions=[{"action": "issues.create", "approval": "human"}],
    )
    request = _request_with_entry(entry.id, credential_id=str(entry.credential_id))
    request.is_temp_chat = True
    state = SimpleNamespace(
        values={
            "messages": [
                AIMessage(
                    content="",
                    tool_calls=[{"id": "call-1", "name": "github_api_issues_create", "args": {}}],
                )
            ]
        }
    )
    seen = []

    async def astream_events(graph_input, *_args, **_kwargs):
        seen.append(graph_input)
        if False:
            yield

    graph = SimpleNamespace(
        aget_state=AsyncMock(return_value=state),
        astream_events=astream_events,
    )
    service = ChatService(ToolRegistry(), SkillRegistry(), conversation_service=None)

    with patch.object(
        chat_service_module,
        "validate_resumed_connector_tools",
        AsyncMock(return_value=True),
    ) as gate:
        frames = _collect(service, request, user, graph, object())

    gate.assert_awaited_once()
    assert seen, "available resume must invoke the graph"
    assert [frame.type for frame in frames] == ["done"]
