import base64

import pytest
from httpx import ASGITransport, AsyncClient

from app.main_ee import create_app
from tests.conftest import KEY_A, TOKEN, FakeRuntime, make_settings

AUTH = {"Authorization": f"Bearer {TOKEN}"}
BODY = {"context": {"tenant_id": "t", "user_id": "u", "conversation_id": "c"}}
OTHER = {"context": {"tenant_id": "t", "user_id": "v", "conversation_id": "c"}}
THIRD = {"context": {"tenant_id": "t", "user_id": "w", "conversation_id": "c"}}


@pytest.fixture
async def client(tmp_path):
    runtime = FakeRuntime()
    app = create_app(make_settings(audit_dir=str(tmp_path)), runtime)
    async with app.router.lifespan_context(app):
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://sandbox") as client:
            client.runtime = runtime
            yield client


async def test_rejects_missing_and_wrong_tokens(client):
    assert (await client.put(f"/v1/sessions/{KEY_A}", json=BODY)).status_code == 401
    assert (await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers={"Authorization": "Bearer nope"})).status_code == 401
    assert (await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers={"Authorization": f"Basic {TOKEN}"})).status_code == 401


async def test_rejects_malformed_session_keys(client):
    assert (await client.put("/v1/sessions/abc", json=BODY, headers=AUTH)).status_code == 422
    assert (await client.put(f"/v1/sessions/{'G' * 64}", json=BODY, headers=AUTH)).status_code == 422


async def test_create_exec_destroy_round_trip(client):
    created = await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    assert created.status_code == 200 and created.json()["created"] is True
    assert created.json()["previous_end"] is None
    ran = await client.post(f"/v1/sessions/{KEY_A}/exec", json={"code": "print('hi')"}, headers=AUTH)
    assert ran.status_code == 200 and ran.json()["stdout"] == "hi\n"
    assert (await client.delete(f"/v1/sessions/{KEY_A}", headers=AUTH)).json() == {"destroyed": True}
    assert (await client.post(f"/v1/sessions/{KEY_A}/exec", json={"code": "1"}, headers=AUTH)).status_code == 404


async def test_limit_and_unavailable_map_to_status_codes(client):
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    await client.put(f"/v1/sessions/{'b' * 64}", json=OTHER, headers=AUTH)
    assert (await client.put(f"/v1/sessions/{'c' * 64}", json=THIRD, headers=AUTH)).status_code == 429
    client.runtime.fail_create = True
    await client.delete(f"/v1/sessions/{KEY_A}", headers=AUTH)
    assert (await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)).status_code == 503


async def test_oversized_code_is_refused(client):
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    response = await client.post(f"/v1/sessions/{KEY_A}/exec", json={"code": "x" * 300_000}, headers=AUTH)
    assert response.status_code == 413


async def test_file_round_trip_and_bad_base64(client):
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    data = base64.b64encode(b"hello").decode()
    assert (await client.put(f"/v1/sessions/{KEY_A}/files", json={"path": "inputs/a.txt", "data_b64": data}, headers=AUTH)).status_code == 200
    read = await client.get(f"/v1/sessions/{KEY_A}/files", params={"path": "inputs/a.txt"}, headers=AUTH)
    assert read.content == b"hello"
    bad = await client.put(f"/v1/sessions/{KEY_A}/files", json={"path": "inputs/a.txt", "data_b64": "***"}, headers=AUTH)
    assert bad.status_code == 400


async def test_healthz_needs_no_token_and_reports_runtime(client):
    response = await client.get("/healthz")
    assert response.status_code == 200 and response.json()["runtime"] == "runsc"


async def test_a_user_busy_refusal_has_its_own_code(client):
    manager = client._transport.app.state.manager
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    async with manager.sessions[KEY_A].lock:
        refused = await client.put(f"/v1/sessions/{'b' * 64}", json={"context": {**BODY["context"], "conversation_id": "d"}}, headers=AUTH)
    assert refused.status_code == 429 and refused.json()["code"] == "user_busy"


async def test_create_says_why_the_previous_sandbox_for_the_chat_went_away(client):
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    await client.put(f"/v1/sessions/{'b' * 64}", json={"context": {**BODY["context"], "conversation_id": "d"}}, headers=AUTH)
    again = await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    assert again.json()["created"] is True and again.json()["previous_end"] == "replaced"


async def test_create_keeps_saying_why_the_sandbox_was_replaced_until_it_runs_code(client):
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    await client.put(f"/v1/sessions/{'b' * 64}", json={"context": {**BODY["context"], "conversation_id": "d"}}, headers=AUTH)
    await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    second = await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    assert second.json()["created"] is False and second.json()["previous_end"] == "replaced"
    await client.post(f"/v1/sessions/{KEY_A}/exec", json={"code": "print(1)"}, headers=AUTH)
    third = await client.put(f"/v1/sessions/{KEY_A}", json=BODY, headers=AUTH)
    assert third.json()["created"] is False and third.json()["previous_end"] is None
