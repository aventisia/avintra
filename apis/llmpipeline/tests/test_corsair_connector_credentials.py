import asyncio
from types import SimpleNamespace
from uuid import uuid4

from app.features.llm_providers.services import corsair_sidecar_service as service


def _request(tool_config):
    return SimpleNamespace(action="LandingChat", tool_config=tool_config)


def test_landing_connector_credential_matches_exact_action(monkeypatch):
    async def fake_authorize(credential_id, user):
        return credential_id

    monkeypatch.setattr(service, "_authorize_credential_id", fake_authorize)
    credential_id = str(uuid4())
    request = _request(
        [
            {
                "user_tool_id": "first",
                "tool": "github",
                "credential_id": str(uuid4()),
                "credential_personal": True,
                "actions": [{"action": "api.issues.list", "approval": "auto"}],
            },
            {
                "user_tool_id": "second",
                "tool": "github",
                "credential_id": credential_id,
                "credential_personal": False,
                "actions": [{"action": "api.issues.create", "approval": "human"}],
            },
        ]
    )

    assert asyncio.run(
        service._resolve_corsair_credential_id(
            "github.api.issues.create", request, object()
        )
    ) == credential_id
    assert not service._resolve_corsair_credential_personal(
        "github.api.issues.create", request
    )


def test_landing_connector_requires_matching_action_config(monkeypatch):
    async def fake_authorize(credential_id, user):
        return credential_id

    monkeypatch.setattr(service, "_authorize_credential_id", fake_authorize)
    request = _request(
        [
            {
                "tool": "github",
                "credential_id": str(uuid4()),
                "actions": [{"action": "api.issues.create", "approval": "auto"}],
            }
        ]
    )

    assert asyncio.run(
        service._resolve_corsair_credential_id(
            "github.api.issues.list", request, object()
        )
    ) is None
