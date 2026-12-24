from types import SimpleNamespace

from app.features.llm_providers.services.corsair_sidecar_service import (
    _resolve_corsair_credential_id,
    _resolve_corsair_credential_personal,
)


def _request(tool_config):
    return SimpleNamespace(action="LandingChat", tool_config=tool_config)


def test_landing_connector_credential_matches_exact_action():
    request = _request(
        [
            {
                "user_tool_id": "first",
                "tool": "github",
                "credential_id": "credential-first",
                "credential_personal": True,
                "actions": [{"action": "api.issues.list", "approval": "auto"}],
            },
            {
                "user_tool_id": "second",
                "tool": "github",
                "credential_id": "credential-second",
                "credential_personal": False,
                "actions": [{"action": "api.issues.create", "approval": "human"}],
            },
        ]
    )

    assert _resolve_corsair_credential_id(
        "github.api.issues.create", request, object()
    ) == "credential-second"
    assert not _resolve_corsair_credential_personal(
        "github.api.issues.create", request
    )


def test_landing_connector_requires_server_catalog_identity():
    request = _request(
        [
            {
                "tool": "github",
                "credential_id": "forged-credential",
                "actions": [{"action": "api.issues.create", "approval": "auto"}],
            }
        ]
    )

    assert _resolve_corsair_credential_id(
        "github.api.issues.create", request, object()
    ) is None
