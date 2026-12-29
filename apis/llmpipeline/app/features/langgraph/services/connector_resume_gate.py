"""Fail-closed re-validation of Home chat connectors on approval resume.

A pause snapshots the turn's credential id, tool config and bound tools in the
checkpoint. Between the pause and the approval click an administrator can
switch the platform tool off, a tenant admin can disable it, the user can
remove the catalog row, block the action, or delete the personal credential.
Resuming must therefore re-read the catalog and credentials before executing
any call in the paused batch; any failed check refuses the whole resume.
"""

from __future__ import annotations

import json
import uuid
from typing import Any, Iterable, Optional

import httpx
from sqlalchemy import Boolean, DateTime, String, select
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.core.env_utils import normalize_env_type
from app.core.config import settings, workspace_api_url
from app.core.logger import logger
from app.core.space_utils import normalize_space_id
from app.features.auth.authenticated_user import User
from app.features.custom_tools.models import Tool
from app.features.langgraph.schemas.skill_registry_models import ResourceUserAccess
from app.features.langgraph.services.tool_approval import canonical_tool_name
from app.features.langgraph.tools.tool_config_utils import (
    field,
    iter_tool_config_action_entries,
)
from app.features.llm_providers.services.corsair_sidecar_service import (
    is_corsair_tool,
    parse_corsair_tool_name,
    to_corsair_tool_path,
)
from app.features.platform_tools.models import PlatformTool, TenantPlatformTool

_ACCESS_LEVELS = frozenset({"owner", "view", "edit"})
_CUSTOM_AUTH_NONE = "none"
_CUSTOM_CREDENTIAL_TYPE = "CustomApiTool"


class ConnectorGateBase(DeclarativeBase):
    """Read-only mappings for the Home chat connector gate tables."""


class UserTool(ConnectorGateBase):
    """A user's connector catalog entry (ai_UserTools)."""

    __tablename__ = "ai_UserTools"

    id: Mapped[uuid.UUID] = mapped_column("Id", UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column("TenantId", UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column("UserId", UUID(as_uuid=True), nullable=False)
    platform_tool_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "PlatformToolId", UUID(as_uuid=True), nullable=True
    )
    tool_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "ToolId", UUID(as_uuid=True), nullable=True
    )
    credential_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "CredentialId", UUID(as_uuid=True), nullable=True
    )
    auth_method: Mapped[Optional[str]] = mapped_column("AuthMethod", String(32), nullable=True)
    source_tenant_credential_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "SourceTenantCredentialId", UUID(as_uuid=True), nullable=True
    )
    connection_error_code: Mapped[Optional[str]] = mapped_column(
        "ConnectionErrorCode", String(64), nullable=True
    )
    actions: Mapped[Optional[Any]] = mapped_column("Actions", JSONB, nullable=True)
    is_active: Mapped[bool] = mapped_column("IsActive", Boolean, nullable=False, default=True)
    created_by_user_id: Mapped[uuid.UUID] = mapped_column(
        "CreatedByUserId", UUID(as_uuid=True), nullable=False
    )
    created_on: Mapped[Optional[Any]] = mapped_column(
        "CreatedOn", DateTime(timezone=True), nullable=True
    )


class VaultCredential(ConnectorGateBase):
    """A vault credential row (vault_Credentials)."""

    __tablename__ = "vault_Credentials"

    id: Mapped[uuid.UUID] = mapped_column("Id", UUID(as_uuid=True), primary_key=True)
    tenant_id: Mapped[uuid.UUID] = mapped_column("TenantId", UUID(as_uuid=True), nullable=False)
    space_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "SpaceId", UUID(as_uuid=True), nullable=True
    )
    env_type: Mapped[Optional[str]] = mapped_column("EnvType", String(20), nullable=True)
    scope: Mapped[Optional[str]] = mapped_column("Scope", String(50), nullable=True)
    name: Mapped[str] = mapped_column("Name", String(255), nullable=False)
    type: Mapped[Optional[str]] = mapped_column("Type", String(100), nullable=True)
    is_disabled: Mapped[bool] = mapped_column("IsDisabled", Boolean, nullable=False, default=False)
    is_tenant_wide_access: Mapped[bool] = mapped_column(
        "IsTenantWideAccess", Boolean, nullable=False, default=False
    )
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        "CreatedByUserId", UUID(as_uuid=True), nullable=True
    )


def paused_tool_calls(state: Any) -> list[dict] | None:
    """Return the paused batch's tool calls, or ``None`` if state is unreadable."""

    if state is None:
        return None
    values = getattr(state, "values", None)
    if not isinstance(values, dict):
        return None
    messages = values.get("messages") or []
    for message in reversed(messages):
        if isinstance(message, dict):
            calls = message.get("tool_calls")
            if calls:
                return list(calls)
            continue
        calls = getattr(message, "tool_calls", None)
        if calls:
            return list(calls)
    return []


def _parse_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def _normalized_text(value: Any) -> str | None:
    text = str(value).strip() if value is not None else ""
    return text.casefold() or None


def _normalized_credential_type(value: Any) -> str | None:
    return _normalized_text(value)


def _entry_actions(entry: UserTool) -> list[dict]:
    actions = entry.actions
    if isinstance(actions, str):
        try:
            actions = json.loads(actions)
        except (TypeError, ValueError):
            return []
    if not isinstance(actions, list):
        return []
    return [item for item in actions if isinstance(item, dict)]


def _action_allowed(entry: UserTool, raw_action: str) -> bool:
    if not raw_action:
        return False
    expected = str(raw_action).strip()
    for item in _entry_actions(entry):
        action = item.get("action")
        if action is None or str(action) != expected:
            continue
        approval = str(item.get("approval") or "").strip().lower()
        return approval != "blocked"
    return False


def _config_requirements(tool_calls: Iterable[dict], request: Any) -> list[tuple[str, Any, str, str]]:
    """Find the landing catalog entry behind each paused tool call.

    Returns ``(call_id_or_name, config, raw_action, tool_call_name)`` for calls
    whose configured entry carries ``user_tool_id``. Agent flow entries without
    the catalog id keep their existing behavior.
    """

    lookup: dict[str, list[tuple[str, Any, str]]] = {}
    for normalized, config, action in iter_tool_config_action_entries(
        getattr(request, "tool_config", None)
    ):
        raw_action = ""
        if action is not None:
            if isinstance(action, dict):
                raw_action = str(action.get("action") or "")
            else:
                raw_action = str(getattr(action, "action") or "")
        aliases = [normalized]
        # Custom tools register as ``<root>_<operationId>`` even when the
        # operation id is dotted, while the shared config normalizer treats a
        # dotted action as a Corsair path. Remember both names so such a call
        # cannot slip past the gate as an unknown tool.
        tool = str(field(config, "tool", "") or "")
        if raw_action and tool:
            aliases.append(f"{tool}_{raw_action}")
        for alias in dict.fromkeys(aliases):
            lookup.setdefault(alias.casefold(), []).append(
                (normalized, config, raw_action)
            )

    requirements: list[tuple[str, Any, str, str]] = []
    for index, call in enumerate(tool_calls):
        if not isinstance(call, dict):
            continue
        call_name = str(call.get("name") or "")
        if not call_name:
            continue
        canonical = canonical_tool_name(call_name)
        candidates = lookup.get(canonical.casefold(), [])
        if not candidates:
            candidates = lookup.get(call_name.casefold(), [])
        if not candidates and is_corsair_tool(canonical):
            try:
                plugin, action = parse_corsair_tool_name(canonical)
                canonical = to_corsair_tool_path(plugin, action)
                candidates = lookup.get(canonical.casefold(), [])
            except ValueError:
                candidates = []
        call_id = str(call.get("id") or f"__resume_idx_{index}")
        for _normalized, config, raw_action in candidates:
            user_tool_id = getattr(config, "user_tool_id", None)
            if isinstance(config, dict):
                user_tool_id = config.get("user_tool_id")
            if not user_tool_id:
                continue
            requirements.append((call_id, config, raw_action, call_name))
    return requirements


async def _scalars(session: AsyncSession, statement: Any) -> list[Any]:
    result = await session.execute(statement)
    return list(result.scalars().all())


async def _load_current_connector_metadata(
    user: User,
    user_tool_ids: set[uuid.UUID],
) -> dict[uuid.UUID, dict[str, Any]]:
    if not user.access_token:
        raise ValueError("The approval resume token is unavailable.")

    headers = {
        "Authorization": f"Bearer {user.access_token}",
        "X-Env-Type": normalize_env_type(user.env_type),
    }
    if user.space_id is not None and str(user.space_id).strip():
        space_id = _parse_uuid(user.space_id)
        if space_id is None:
            raise ValueError("The approval resume space id is invalid.")
        headers["X-Space-Id"] = str(space_id)

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(10.0, connect=5.0),
        verify=settings.SSL_VERIFY,
    ) as client:
        response = await client.get(
            f"{workspace_api_url()}/tools/my-connectors",
            params={"addedOnly": "true"},
            headers=headers,
        )
        response.raise_for_status()
        payload = response.json()

    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        raise ValueError("Workspace returned an invalid connector catalog.")

    connectors: dict[uuid.UUID, dict[str, Any]] = {}
    for row in payload["data"]:
        if not isinstance(row, dict):
            continue
        user_tool_id = _parse_uuid(row.get("userToolId"))
        if user_tool_id not in user_tool_ids:
            continue
        if user_tool_id in connectors:
            raise ValueError("Workspace returned duplicate connector catalog entries.")
        connectors[user_tool_id] = row

    return connectors


async def validate_resumed_connector_tools(
    tool_calls: Iterable[dict],
    request: Any,
    user: User,
    db_session: AsyncSession,
    reason_out: list[str] | None = None,
) -> bool:
    """Return ``True`` when every paused landing connector call still passes.

    Mirrors ``UserToolService.ResolveHomeChatConnectorsAsync`` against fresh DB
    state: the catalog row is owned/active, exactly one target is set, the
    target is usable for this tenant/env/space (platform active + tenant toggle,
    custom active/verified access), the action is present and not blocked, and
    the attached personal credential still exists, has the expected type, and
    is owned by the caller. Fails closed on any missing or malformed state.
    """

    def fail(reason: str) -> bool:
        if reason_out is not None:
            reason_out.append(reason)
        return False

    requirements = _config_requirements(tool_calls, request)
    if not requirements:
        return True

    tenant_id = _parse_uuid(getattr(user, "tenant_id", None))
    user_id = _parse_uuid(getattr(user, "user_id", None))
    if tenant_id is None or user_id is None:
        return fail("resume user or tenant id is missing")

    user_tool_ids: set[uuid.UUID] = set()
    for call_id, config, raw_action, call_name in requirements:
        raw_id = config.get("user_tool_id") if isinstance(config, dict) else getattr(config, "user_tool_id", None)
        parsed = _parse_uuid(raw_id)
        if parsed is None:
            return fail(f"call {call_id} has an invalid user_tool_id")
        user_tool_ids.add(parsed)

    try:
        current_connectors = await _load_current_connector_metadata(user, user_tool_ids)
    except (httpx.HTTPError, ValueError):
        logger.exception("Could not verify the connector catalog during approval resume")
        return fail("current connector metadata could not be verified")

    entries = await _scalars(
        db_session,
        select(UserTool).where(
            UserTool.tenant_id == tenant_id,
            UserTool.id.in_(user_tool_ids),
        ),
    )
    entries_by_id = {entry.id: entry for entry in entries}

    platform_ids = {
        entry.platform_tool_id
        for entry in entries
        if entry.platform_tool_id is not None
    }
    tool_ids = {entry.tool_id for entry in entries if entry.tool_id is not None}
    credential_ids = {
        entry.credential_id for entry in entries if entry.credential_id is not None
    }

    platform_rows: dict[uuid.UUID, PlatformTool] = {}
    tenant_links: set[uuid.UUID] = set()
    if platform_ids:
        platform_rows = {
            row.id: row
            for row in await _scalars(
                db_session,
                select(PlatformTool).where(PlatformTool.id.in_(platform_ids)),
            )
        }
        tenant_links = {
            row.platform_tool_id
            for row in await _scalars(
                db_session,
                select(TenantPlatformTool).where(
                    TenantPlatformTool.tenant_id == tenant_id,
                    TenantPlatformTool.platform_tool_id.in_(platform_ids),
                ),
            )
        }

    tool_rows: dict[uuid.UUID, Tool] = {}
    if tool_ids:
        tool_rows = {
            row.id: row
            for row in await _scalars(
                db_session,
                select(Tool).where(
                    Tool.tenant_id == tenant_id,
                    Tool.id.in_(tool_ids),
                ),
            )
        }

    access_rows = []
    if tool_ids:
        access_rows = await _scalars(
            db_session,
            select(ResourceUserAccess).where(
                ResourceUserAccess.tenant_id == tenant_id,
                ResourceUserAccess.user_id == user_id,
                ResourceUserAccess.resource_id.in_(tool_ids),
            ),
        )
    tool_access_ids = {
        row.resource_id
        for row in access_rows
        if str(row.resource_type or "").strip().lower() == "tool"
        and str(row.access_level or "").strip().lower() in _ACCESS_LEVELS
    }
    credential_rows: dict[uuid.UUID, VaultCredential] = {}
    if credential_ids:
        credential_rows = {
            row.id: row
            for row in await _scalars(
                db_session,
                select(VaultCredential).where(
                    VaultCredential.tenant_id == tenant_id,
                    VaultCredential.is_disabled.is_(False),
                    VaultCredential.id.in_(credential_ids),
                ),
            )
        }

    normalized_env = normalize_env_type(getattr(user, "env_type", None))
    user_space = normalize_space_id(getattr(user, "space_id", None))

    for call_id, config, raw_action, call_name in requirements:
        raw_user_tool_id = (
            config.get("user_tool_id")
            if isinstance(config, dict)
            else getattr(config, "user_tool_id", None)
        )
        user_tool_id = _parse_uuid(raw_user_tool_id)
        entry = entries_by_id.get(user_tool_id) if user_tool_id else None
        if entry is None:
            return fail(f"call {call_id}: catalog entry {user_tool_id} is gone")
        if entry.tenant_id != tenant_id or entry.user_id != user_id or not entry.is_active:
            return fail(f"call {call_id}: catalog entry {user_tool_id} is not usable")
        if entry.connection_error_code:
            return fail(f"call {call_id}: connector needs reconnection")
        current_connector = current_connectors.get(user_tool_id)
        if current_connector is None:
            return fail(f"call {call_id}: connector is no longer available")

        has_platform = entry.platform_tool_id is not None
        has_custom = entry.tool_id is not None
        if has_platform == has_custom:
            return fail(f"call {call_id}: catalog entry {user_tool_id} has an invalid target")
        if not _action_allowed(entry, raw_action):
            return fail(f"call {call_id}: action {raw_action!r} is no longer allowed or is blocked")

        paused_credential_type = _normalized_credential_type(
            config.get("credential_type") if isinstance(config, dict) else getattr(config, "credential_type", None)
        )
        current_credential_type = _normalized_credential_type(
            current_connector.get("credentialType")
        )
        if paused_credential_type != current_credential_type:
            return fail(f"call {call_id}: connector credential type changed")
        paused_credential_id = _parse_uuid(
            config.get("credential_id") if isinstance(config, dict) else getattr(config, "credential_id", None)
        )
        paused_personal = bool(
            config.get("credential_personal")
            if isinstance(config, dict)
            else getattr(config, "credential_personal", False)
        )

        if entry.platform_tool_id is not None:
            platform = platform_rows.get(entry.platform_tool_id)
            if (
                platform is None
                or not platform.is_active
                or platform.is_disabled
                or entry.platform_tool_id not in tenant_links
            ):
                return fail(f"call {call_id}: platform tool {entry.platform_tool_id} is switched off")
            expected_credential_type = current_credential_type
        else:
            custom_tool = tool_rows.get(entry.tool_id)
            if (
                custom_tool is None
                or not custom_tool.is_active
                or custom_tool.is_disabled
                or str(custom_tool.type or "").strip().lower() != "custom"
                or custom_tool.tenant_id != tenant_id
                or normalize_env_type(custom_tool.env_type) != normalized_env
                or custom_tool.space_id != user_space
            ):
                return fail(f"call {call_id}: custom tool {entry.tool_id} is no longer usable")
            if not (
                custom_tool.is_tenant_wide_access
                or custom_tool.created_by_user_id == user_id
                or custom_tool.id in tool_access_ids
            ):
                return fail(f"call {call_id}: custom tool {entry.tool_id} is not shared with the caller")
            auth_none = str(custom_tool.authentication_type or "").strip().lower() == _CUSTOM_AUTH_NONE
            expected_credential_type = (
                None if auth_none else _normalized_credential_type(_CUSTOM_CREDENTIAL_TYPE)
            )
            if paused_credential_type != expected_credential_type:
                return fail(f"call {call_id}: tool credential type changed")

        if expected_credential_type:
            if (
                paused_credential_id is None
                or entry.credential_id is None
                or paused_credential_id != entry.credential_id
            ):
                return fail(f"call {call_id}: attached credential changed or was removed")
            credential = credential_rows.get(entry.credential_id)
            if credential is None:
                return fail(f"call {call_id}: credential {entry.credential_id} is gone or disabled")
            if _normalized_credential_type(credential.type) != expected_credential_type:
                return fail(f"call {call_id}: credential {credential.id} has the wrong type")
            scope = str(credential.scope or "").strip().lower()
            if not paused_personal or scope != "user":
                return fail(f"call {call_id}: Home chat requires a personal credential")
            if credential.created_by_user_id != user_id:
                return fail(f"call {call_id}: personal credential {credential.id} is not owned by the caller")
            if not entry.auth_method:
                return fail(f"call {call_id}: connection method is missing")
            paused_auth_method = (
                config.get("auth_method")
                if isinstance(config, dict)
                else getattr(config, "auth_method", None)
            )
            if paused_auth_method and str(paused_auth_method).casefold() != entry.auth_method.casefold():
                return fail(f"call {call_id}: connection method changed")
            if entry.auth_method.casefold() == "oauth_2":
                source_app = (
                    await db_session.get(VaultCredential, entry.source_tenant_credential_id)
                    if entry.source_tenant_credential_id is not None
                    else None
                )
                if (
                    source_app is None
                    or source_app.tenant_id != tenant_id
                    or str(source_app.scope or "").casefold() != "tenant"
                    or source_app.is_disabled
                    or _normalized_credential_type(source_app.type) != expected_credential_type
                ):
                    return fail(f"call {call_id}: tenant OAuth app is missing or changed")
            elif entry.source_tenant_credential_id is not None:
                return fail(f"call {call_id}: non-OAuth connector has an OAuth app reference")
        elif paused_credential_id is not None:
            return fail(f"call {call_id}: tool no longer accepts a credential")

        logger.debug(
            "Resumed connector call %s (%s) re-validated for user %s",
            call_id,
            call_name,
            user_id,
        )

    return True
