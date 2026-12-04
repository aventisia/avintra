"""LiteLLM video generation wiring tests for #719 (no network, no credentials)."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.routing import APIRoute

from app.features.litellm.core import litellm_service as service_module
from app.features.litellm.router import router as litellm_router
from app.features.litellm.videos import job_store
from app.features.litellm.videos import options as video_options


def _paths(app: FastAPI) -> list[str]:
    paths: list[str] = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            paths.append(route.path)
    return paths


def test_videos_router_mounted_with_options_first():
    app = FastAPI()
    app.include_router(litellm_router)
    paths = _paths(app)
    assert "/v2/llm/videos/generate" in paths
    assert "/v2/llm/videos/options" in paths
    assert "/v2/llm/videos/{job_id}" in paths
    assert "/v2/llm/videos/{job_id}/content" in paths
    options_route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/v2/llm/videos/options")
    job_route = next(r for r in app.routes if isinstance(r, APIRoute) and r.path == "/v2/llm/videos/{job_id}")
    assert app.routes.index(options_route) < app.routes.index(job_route)


def test_video_options_known_and_unknown_models():
    sora = video_options.options_for("openai", "sora-2")
    assert sora["durations"] == ["4", "8", "12"]
    assert sora["supports_start_image"] is True
    veo = video_options.options_for("gemini", "veo-3.1")
    assert veo["durations"] == ["4", "6", "8"]
    spaced = video_options.options_for("openai", "Sora 2")
    assert spaced["durations"] == ["4", "8", "12"]
    unknown = video_options.options_for("openai", "gpt-4o")
    assert unknown["durations"] == []
    assert unknown["supports_start_image"] is True


def test_video_options_rejects_unsupported_value():
    import pytest
    from fastapi import HTTPException

    with pytest.raises(HTTPException):
        video_options.validate_options("sora-2", "99", None, None)


def test_video_resolve_size_matches_litellm_wxh():
    assert video_options.resolve_size("landscape", "720p") == "1280x720"
    assert video_options.resolve_size("landscape", "1080p") == "1920x1080"
    assert video_options.resolve_size("portrait", "720p") == "720x1280"
    assert video_options.resolve_size("portrait", "1080p") == "1080x1920"
    assert video_options.resolve_size("landscape", None) == "1280x720"
    assert video_options.resolve_size(None, "1080p") == "1920x1080"
    assert video_options.resolve_size(None, None) is None


def test_video_unknown_model_generic_allowlist():
    import pytest
    from fastapi import HTTPException

    video_options.validate_options("some-future-model", None, None, None)
    video_options.validate_options("some-future-model", "auto", "auto", "auto")
    video_options.validate_options("some-future-model", 5, "landscape", "720p")
    with pytest.raises(HTTPException):
        video_options.validate_options("some-future-model", 99, None, None)
    with pytest.raises(HTTPException):
        video_options.validate_options("some-future-model", None, "square", None)


def test_video_job_store_scopes_by_tenant_user_and_credential():
    job_store._jobs.clear()
    job = job_store.create_job("t1", "u1", "openai", "sora-2", "cred-a")
    assert job.credential_name == "cred-a"
    assert job_store.get_job(job.job_id, "t1", "u1") is not None
    assert job_store.get_job(job.job_id, "t1", "other") is None
    assert job_store.get_job(job.job_id, "other", "u1") is None
    assert job_store.update_job(job.job_id, "t1", "other", stage="generating") is None
    updated = job_store.update_job(job.job_id, "t1", "u1", stage="generating", provider_job_id="p1")
    assert updated is not None and updated.stage == "generating" and updated.provider_job_id == "p1"
    job_store._jobs.clear()


def test_video_fetch_cap_exceeds_image_cap():
    assert service_module._MAX_VIDEO_BYTES >= 100 * 1024 * 1024
    assert service_module._MAX_VIDEO_BYTES > service_module._MAX_IMAGE_BYTES


def test_video_routes_use_the_authenticated_principal(monkeypatch):
    import uuid

    import jwt
    from starlette.testclient import TestClient

    from app.core.config import settings
    from app.features.litellm.core import workspace_files

    job_store._jobs.clear()
    user_id = uuid.uuid4()
    tenant_id = uuid.uuid4()
    audience = f"https://{settings.APP_BASE_URL}"
    token = jwt.encode(
        {
            "uid": str(user_id),
            "uname": "video-tester",
            "email": "video-tester@example.com",
            "tntid": str(tenant_id),
            "http://schemas.microsoft.com/ws/2008/06/identity/claims/role": ["User"],
            "aud": audience,
            "iss": audience,
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )

    captured: dict = {}

    async def _generate_video(provider, model, *, prompt, start_image_bytes=None, duration=None, shape=None, quality=None, credential_name=None, user):
        captured["user_id"] = str(user.user_id)
        return "provider-job-1"

    async def _status(provider, model, provider_job_id, user, *, credential_name=None):
        return "completed", 100.0

    async def _download(provider, model, provider_job_id, user, *, credential_name=None):
        return b"\x00\x00\x00\x18ftypmp42"

    async def _save_video(raw, filename, user):
        assert raw.startswith(b"\x00\x00\x00\x18ftyp")
        return "https://files.example/video-ai.mp4"

    monkeypatch.setattr(service_module.litellm_service, "generate_video", _generate_video)
    monkeypatch.setattr(service_module.litellm_service, "get_video_status", _status)
    monkeypatch.setattr(service_module.litellm_service, "download_video", _download)
    monkeypatch.setattr(workspace_files, "save_video_to_workspace", _save_video)

    app = FastAPI()
    app.include_router(litellm_router)
    with TestClient(app) as client:
        client.cookies.set("AccessToken", token)
        started = client.post(
            "/v2/llm/videos/generate",
            json={
                "provider": "openai",
                "model": "sora-2",
                "prompt": "Create hello animation",
                "duration": 4,
                "shape": "landscape",
                "quality": "720p",
                "credential_name": "cred-openai",
            },
        )
        assert started.status_code == 200, started.text
        job_id = started.json()["job_id"]
        assert captured["user_id"] == str(user_id)
        saved = job_store._jobs.get(job_id)
        assert saved is not None, (job_id, list(job_store._jobs))
        assert (saved.tenant_id, saved.user_id) == (str(tenant_id), str(user_id)), (
            saved.tenant_id,
            saved.user_id,
            str(tenant_id),
            str(user_id),
        )

        status = client.get(f"/v2/llm/videos/{job_id}")
        assert status.status_code == 200, status.text
        assert status.json()["stage"] == "completed"

        content = client.get(f"/v2/llm/videos/{job_id}/content")
        assert content.status_code == 200, content.text
        assert content.json()["file_url"] == "https://files.example/video-ai.mp4"

        cancelled = client.post(f"/v2/llm/videos/{job_id}/cancel")
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["stage"] == "cancelled"

    job_store._jobs.clear()
