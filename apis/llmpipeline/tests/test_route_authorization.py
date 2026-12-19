from __future__ import annotations

import base64
import io
import os
import uuid

import pytest
from fastapi.routing import APIRoute
from PIL import Image
from starlette.testclient import TestClient

from app.dependencies.authorize import authorize
from app.features.auth.authenticated_user import User
from app.features.litellm.core.streaming_job_manager import V2JobManager
from app.features.llm_providers import llm_job_manager
from app.main import app

PUBLIC_PATHS = {"/health-check"}


def _walk(routes):
    for route in routes:
        if hasattr(route, "original_router"):
            yield from _walk(route.original_router.routes)
        elif isinstance(route, APIRoute):
            yield route


def _dependency_calls(dependant):
    for sub in dependant.dependencies:
        yield sub.call
        yield from _dependency_calls(sub)


def _user() -> User:
    return User(user_id=uuid.uuid4(), username="u", roles=[], tenant_id=uuid.uuid4())


@pytest.fixture
def client():
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


def _sign_in_as(user: User) -> None:
    app.dependency_overrides.clear()
    for route in _walk(app.router.routes):
        for call in _dependency_calls(route.dependant):
            if "authorize" in getattr(call, "__qualname__", ""):
                app.dependency_overrides[call] = lambda: user


def test_every_route_requires_authorization_except_the_health_check():
    unprotected = {
        route.path
        for route in _walk(app.router.routes)
        if not any("authorize" in getattr(call, "__qualname__", "") for call in _dependency_calls(route.dependant))
    }
    assert unprotected == PUBLIC_PATHS


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("post", "/convert-to-pdf", {"file": "data:image/tiff;base64,AAAA"}),
        ("post", "/llm/cancel/job-1", None),
        ("get", "/llm/active-jobs", None),
        ("post", "/v2/llm/cancel/job-1", None),
        ("get", "/v2/llm/active-jobs", None),
    ],
)
def test_formerly_open_routes_reject_a_missing_token(client, method, path, body):
    response = getattr(client, method)(path, **({"json": body} if body else {}))
    assert response.status_code == 401


def test_v1_jobs_are_listed_and_cancelled_only_by_their_owner():
    owner, other = "owner", "other"
    llm_job_manager.active_llm_jobs["job-1"] = _FakeTask()
    llm_job_manager.job_owners["job-1"] = owner
    try:
        assert llm_job_manager.get_active_llm_jobs(other) == []
        assert llm_job_manager.cancel_llm_job("job-1", other) is False
        assert llm_job_manager.get_active_llm_jobs(owner) == ["job-1"]
        assert llm_job_manager.cancel_llm_job("job-1", owner) is True
        assert "job-1" not in llm_job_manager.job_owners
    finally:
        llm_job_manager.active_llm_jobs.pop("job-1", None)
        llm_job_manager.job_owners.pop("job-1", None)


def test_v2_jobs_are_listed_and_cancelled_only_by_their_owner():
    manager = V2JobManager()
    job_id = manager.register(lambda: None, "owner")
    assert manager.active_job_ids("other") == []
    assert manager.cancel(job_id, "other") is False
    assert manager.is_active(job_id)
    assert manager.active_job_ids("owner") == [job_id]
    assert manager.cancel(job_id, "owner") is True
    assert not manager.is_active(job_id)


def test_job_routes_scope_to_the_signed_in_user(client):
    owner, other = _user(), _user()
    llm_job_manager.active_llm_jobs["job-2"] = _FakeTask()
    llm_job_manager.job_owners["job-2"] = str(owner.user_id)
    try:
        _sign_in_as(other)
        assert client.get("/llm/active-jobs").json() == {"active_jobs": []}
        assert client.post("/llm/cancel/job-2").json()["status"] == "not_found"
        _sign_in_as(owner)
        assert client.get("/llm/active-jobs").json() == {"active_jobs": ["job-2"]}
        assert client.post("/llm/cancel/job-2").json()["status"] == "cancelled"
    finally:
        llm_job_manager.active_llm_jobs.pop("job-2", None)
        llm_job_manager.job_owners.pop("job-2", None)


def test_convert_to_pdf_does_not_accept_or_delete_local_paths(client, tmp_path):
    victim = tmp_path / "keep.docx"
    victim.write_bytes(b"data")
    _sign_in_as(_user())
    response = client.post("/convert-to-pdf", json={"file": str(victim)})
    assert response.status_code == 400
    assert victim.exists()
    assert client.post("/convert-to-pdf", json={"file": f"file://{victim}"}).status_code == 400
    assert victim.exists()


@pytest.mark.parametrize("url", ["http://127.0.0.1/a.docx", "http://169.254.169.254/latest/a.docx", "http://localhost/a.tif"])
def test_convert_to_pdf_rejects_urls_that_are_not_public(client, url):
    _sign_in_as(_user())
    response = client.post("/convert-to-pdf", json={"file": url})
    assert response.status_code == 400


def test_convert_to_pdf_converts_a_data_uri_image(client):
    buffer = io.BytesIO()
    Image.new("RGB", (8, 8), "white").save(buffer, "TIFF")
    uri = "data:image/tiff;base64," + base64.b64encode(buffer.getvalue()).decode()
    _sign_in_as(_user())
    response = client.post("/convert-to-pdf", json={"file": uri})
    assert response.status_code == 200
    assert response.json()["extension"] == ".pdf"
    os.unlink(response.json()["path"])


class _FakeTask:
    def cancel(self) -> None:
        pass
