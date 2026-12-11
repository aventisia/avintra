"""LiveKit session bootstrap and worker binding contract tests."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID

import jwt
import pytest
from livekit.api import AgentDispatch, AgentDispatchState, Job, JobState, JobStatus
from sqlalchemy.dialects import postgresql

from app.core.config import livekit_http_url, livekit_ws_url, settings
from app.features.auth.authenticated_user import User
from app.features.voice_sessions import service as session_service
from app.features.voice_sessions.schemas import VoiceSessionRequest
from app.features.voice_sessions.worker_token import (
    WORKER_TOKEN_SCOPE,
    issue_worker_token,
    verify_worker_token,
)
from voice_agent import settings_client
from voice_agent.metadata import VoiceSessionRejected, parse_job_metadata, validate_job
from voice_agent.settings_client import claims_with_tenant_container

TENANT_ID = UUID("11111111-1111-1111-1111-111111111111")
OTHER_TENANT_ID = UUID("99999999-9999-9999-9999-999999999999")
USER_ID = UUID("22222222-2222-2222-2222-222222222222")
FLOW_ID = UUID("33333333-3333-3333-3333-333333333333")
FLOW_VERSION_ID = UUID("44444444-4444-4444-4444-444444444444")
CONVERSATION_ID = UUID("55555555-5555-5555-5555-555555555555")
OTHER_CONVERSATION_ID = UUID("66666666-6666-6666-6666-666666666666")
SPACE_ID = UUID("77777777-7777-7777-7777-777777777777")
AGENT_NAME = "avintra-voice-agent"
ROOM_NAME = f"voice-{CONVERSATION_ID}"


def _user(space_id: str | None = "space-1") -> User:
    return User(
        user_id=USER_ID,
        username="tester",
        email="tester@example.com",
        roles=[],
        tenant_id=TENANT_ID,
        space_id=space_id,
        env_type="dev",
    )


def _request(mode: str = "live") -> VoiceSessionRequest:
    return VoiceSessionRequest(
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        conversation_id=CONVERSATION_ID,
        mode=mode,
    )


async def _allow_conversation(*_args, **_kwargs) -> None:
    return None


def _worker_token(ttl_seconds: int = 300, **overrides) -> str:
    binding = {
        "room_name": ROOM_NAME,
        "flow_version_id": FLOW_VERSION_ID,
        "flow_id": FLOW_ID,
        "conversation_id": CONVERSATION_ID,
        "mode": "live",
    }
    binding.update(overrides)
    return issue_worker_token(_user(), ttl_seconds=ttl_seconds, **binding)


def _metadata(**overrides) -> str:
    payload = {
        "version": 1,
        "room_name": ROOM_NAME,
        "flow_version_id": str(FLOW_VERSION_ID),
        "flow_id": str(FLOW_ID),
        "tenant_id": str(TENANT_ID),
        "user_id": str(USER_ID),
        "conversation_id": str(CONVERSATION_ID),
        "mode": "live",
        "space_id": "space-1",
        "env_type": "dev",
        "worker_token": _worker_token(),
    }
    payload.update(overrides)
    return json.dumps(payload)


def test_worker_token_round_trip():
    payload = verify_worker_token(_worker_token())

    assert payload["uid"] == str(USER_ID)
    assert payload["tntid"] == str(TENANT_ID)
    assert payload["scope"] == WORKER_TOKEN_SCOPE


def test_worker_token_rejects_foreign_scope():
    token = jwt.encode(
        {
            "uid": str(USER_ID),
            "tntid": str(TENANT_ID),
            "scope": "not-a-worker",
            "iss": f"https://{settings.APP_BASE_URL}",
            "aud": f"https://{settings.APP_BASE_URL}",
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )

    with pytest.raises(jwt.InvalidTokenError):
        verify_worker_token(token)


def test_expired_worker_token_is_rejected_before_provider_calls():
    expired = _worker_token(ttl_seconds=-1)

    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(worker_token=expired))


def test_job_metadata_binds_the_caller():
    claims = parse_job_metadata(_metadata())
    validate_job(
        claims,
        agent_name=AGENT_NAME,
        expected_agent_name=AGENT_NAME,
        room_name=ROOM_NAME,
    )

    assert claims.flow_version_id == FLOW_VERSION_ID
    assert claims.flow_id == FLOW_ID
    assert claims.tenant_id == TENANT_ID
    assert claims.user_id == USER_ID
    assert claims.conversation_id == str(CONVERSATION_ID)
    assert claims.mode == "live"
    assert claims.space_id == "space-1"
    assert claims.env_type == "dev"


def test_session_request_carries_the_channel_source_and_variables():
    request = VoiceSessionRequest(
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        voice_source="Widget",
        variables={"plan": "pro"},
    )

    metadata = json.loads(
        session_service.build_dispatch_metadata(
            request,
            _user(),
            ROOM_NAME,
            _worker_token(),
        )
    )

    assert metadata["voice_source"] == "Widget"
    assert metadata["variables"] == {"plan": "pro"}


def test_session_request_rejects_an_unknown_source():
    with pytest.raises(ValueError):
        VoiceSessionRequest(
            flow_version_id=FLOW_VERSION_ID,
            flow_id=FLOW_ID,
            conversation_id=CONVERSATION_ID,
            mode="live",
            voice_source="Browser",
        )


def test_session_request_rejects_too_many_variables():
    with pytest.raises(ValueError):
        VoiceSessionRequest(
            flow_version_id=FLOW_VERSION_ID,
            flow_id=FLOW_ID,
            conversation_id=CONVERSATION_ID,
            mode="live",
            variables={f"key{index}": "value" for index in range(21)},
        )


def test_job_metadata_carries_the_channel_source_and_variables():
    claims = parse_job_metadata(
        _metadata(
            voice_source="PhoneInbound",
            variables={"account": "A-1"},
        )
    )

    assert claims.voice_source == "PhoneInbound"
    assert claims.variables == {"account": "A-1"}


def test_job_metadata_defaults_to_the_studio_source():
    assert parse_job_metadata(_metadata()).voice_source == "Studio"


def test_job_metadata_rejects_an_unknown_source():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(voice_source="Browser"))


def test_job_metadata_rejects_too_many_variables():
    variables = {f"key{index}": "value" for index in range(21)}

    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(variables=variables))


def test_job_metadata_rejects_an_overlong_variable_key():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(variables={"k" * 101: "value"}))


def test_session_request_rejects_variables_beyond_the_header_cap():
    with pytest.raises(ValueError):
        VoiceSessionRequest(
            flow_version_id=FLOW_VERSION_ID,
            flow_id=FLOW_ID,
            conversation_id=CONVERSATION_ID,
            mode="live",
            variables={f"key{index}": "x" * 500 for index in range(9)},
        )


def test_settings_reject_variables_beyond_the_header_cap(monkeypatch):
    claims = parse_job_metadata(
        _metadata(variables={f"key{index}": "x" * 500 for index in range(9)})
    )
    monkeypatch.setattr(
        settings_client,
        "async_httpx_client",
        lambda: pytest.fail("settings client must not be called"),
    )

    with pytest.raises(VoiceSessionRejected):
        asyncio.run(settings_client.fetch_settings(claims))


def test_settings_request_sends_the_channel_variables(monkeypatch):
    claims = parse_job_metadata(
        _metadata(voice_source="Widget", variables={"plan": "pro"})
    )
    captured: dict[str, dict] = {}

    class _Response:
        is_success = True

        def json(self) -> dict:
            return {
                "data": {
                    "flowVersionId": str(FLOW_VERSION_ID),
                    "flowId": str(FLOW_ID),
                    "engineMode": "pipeline",
                }
            }

    class _Client:
        async def get(self, url, headers=None, params=None, timeout=None):
            captured["headers"] = headers
            return _Response()

    monkeypatch.setattr(settings_client, "async_httpx_client", lambda: _Client())

    data = asyncio.run(settings_client.fetch_settings(claims))

    assert data["engineMode"] == "pipeline"
    assert captured["headers"]["X-Voice-Variables"] == '{"plan":"pro"}'


def test_settings_bind_the_tenant_recording_container():
    claims = parse_job_metadata(_metadata())

    bound = claims_with_tenant_container(claims, {"tenantContainer": "voice-tenant"})

    assert bound.tenant_container == "voice-tenant"
    assert bound.conversation_id == claims.conversation_id
    assert claims_with_tenant_container(claims, {}).tenant_container == ""


def test_job_metadata_binds_recording_enabled():
    claims = parse_job_metadata(
        _metadata(
            recording_enabled=True,
            worker_token=_worker_token(recording_enabled=True),
        )
    )

    assert claims.recording_enabled is True

    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(recording_enabled=True))


def test_recording_enabled_is_a_strict_bool():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(
            _metadata(
                recording_enabled="true",
                worker_token=_worker_token(recording_enabled="true"),
            )
        )


def test_legacy_recording_consent_key_still_verifies():
    legacy_token = verify_worker_token(_worker_token(recording_enabled=True))
    legacy_token.pop("recording_enabled")
    legacy_token = jwt.encode(legacy_token, settings.JWT_SECRET_KEY, algorithm="HS512")

    claims = parse_job_metadata(
        _metadata(recording_consent=True, worker_token=legacy_token)
    )

    assert claims.recording_enabled is True


def test_legacy_recording_consent_request_still_enables_recording():
    legacy = VoiceSessionRequest(
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        recording_consent=True,
    )
    current = VoiceSessionRequest(
        flow_version_id=FLOW_VERSION_ID,
        flow_id=FLOW_ID,
        conversation_id=CONVERSATION_ID,
        mode="live",
        recording_enabled=True,
        recording_consent=False,
    )

    assert legacy.recording_enabled is True
    assert current.recording_enabled is True


def test_job_metadata_rejects_another_tenant():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(tenant_id=str(OTHER_TENANT_ID)))


def test_job_metadata_rejects_another_room():
    claims = parse_job_metadata(_metadata())

    with pytest.raises(VoiceSessionRejected):
        validate_job(
            claims,
            agent_name=AGENT_NAME,
            expected_agent_name=AGENT_NAME,
            room_name="voice-another-conversation",
        )


def test_job_metadata_rejects_a_replayed_worker_token():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(conversation_id=str(OTHER_CONVERSATION_ID)))


def test_job_metadata_rejects_unknown_mode():
    with pytest.raises(VoiceSessionRejected):
        parse_job_metadata(_metadata(mode="recording"))


def test_missing_livekit_config_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "")
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", "")

    with pytest.raises(session_service.VoiceSessionError):
        asyncio.run(session_service.create_session(_request(), _user()))


@pytest.mark.parametrize(
    ("http_url", "ws_url", "expected_http", "expected_ws"),
    [
        (
            "https://test.livekit.cloud",
            "wss://test.livekit.cloud",
            "https://test.livekit.cloud",
            "wss://test.livekit.cloud",
        ),
        ("http://localhost:7880", "", "http://localhost:7880", "ws://localhost:7880"),
        ("", "wss://test.livekit.cloud", "https://test.livekit.cloud", "wss://test.livekit.cloud"),
        ("wss://test.livekit.cloud", "ws://localhost:7880", "https://test.livekit.cloud", "ws://localhost:7880"),
        ("https://test.livekit.cloud/", "", "https://test.livekit.cloud", "wss://test.livekit.cloud"),
        ("localhost:7880", "", "", ""),
    ],
)
def test_livekit_urls_accept_local_and_cloud_credentials(
    monkeypatch, http_url, ws_url, expected_http, expected_ws
):
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", http_url)
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", ws_url)

    assert livekit_http_url() == expected_http
    assert livekit_ws_url() == expected_ws


def test_missing_worker_token_config_fails_closed(monkeypatch):
    monkeypatch.setattr(settings, "APP_BASE_URL", "")

    with pytest.raises(session_service.VoiceSessionError):
        _worker_token()


class _FakeRoomService:
    def __init__(self) -> None:
        self.created = []
        self.deleted = []

    async def create_room(self, request):
        self.created.append(request)
        return SimpleNamespace(name=request.name)

    async def delete_room(self, request):
        self.deleted.append(request.room)
        return SimpleNamespace()


class _FakeDispatchService:
    def __init__(self, existing=None) -> None:
        self.dispatched = []
        self.existing = list(existing or [])

    async def list_dispatch(self, room_name):
        await asyncio.sleep(0)
        return [dispatch for dispatch in self.existing if dispatch.room == room_name]

    async def create_dispatch(self, request):
        self.dispatched.append(request)
        self.existing.append(
            AgentDispatch(agent_name=request.agent_name, room=request.room)
        )
        return SimpleNamespace(id="dispatch-1")


class _FailingDispatchService(_FakeDispatchService):
    async def create_dispatch(self, request):
        raise RuntimeError("dispatch failed")


class _FakeLiveKitAPI:
    last_instance: "_FakeLiveKitAPI | None" = None

    def __init__(self, **kwargs) -> None:
        self.kwargs = kwargs
        self.room = _FakeRoomService()
        self.agent_dispatch = _FakeDispatchService()
        _FakeLiveKitAPI.last_instance = self

    async def __aenter__(self) -> "_FakeLiveKitAPI":
        return self

    async def __aexit__(self, *_exc) -> bool:
        return False


class _FakeDbSession:
    def __init__(self, found) -> None:
        self._found = found

    async def scalar(self, _statement):
        return self._found


class _FakeDbContext:
    def __init__(self, found) -> None:
        self._found = found

    async def __aenter__(self) -> _FakeDbSession:
        return _FakeDbSession(self._found)

    async def __aexit__(self, *_exc) -> bool:
        return False


def test_verify_voice_conversation_accepts_the_callers_own_conversation(monkeypatch):
    monkeypatch.setattr(
        session_service,
        "get_db_session_context",
        lambda _name: _FakeDbContext(CONVERSATION_ID),
    )

    asyncio.run(session_service.verify_voice_conversation(_request(), _user()))


def test_verify_voice_conversation_rejects_an_unknown_conversation(monkeypatch):
    monkeypatch.setattr(
        session_service,
        "get_db_session_context",
        lambda _name: _FakeDbContext(None),
    )

    with pytest.raises(session_service.VoiceSessionError) as error:
        asyncio.run(session_service.verify_voice_conversation(_request(), _user()))

    assert error.value.status_code == 404


def _verification_sql(monkeypatch, user) -> str:
    statements = []

    class _CapturingDbSession:
        async def scalar(self, statement):
            statements.append(statement)
            return CONVERSATION_ID

    class _CapturingDbContext:
        async def __aenter__(self) -> _CapturingDbSession:
            return _CapturingDbSession()

        async def __aexit__(self, *_exc) -> bool:
            return False

    monkeypatch.setattr(
        session_service,
        "get_db_session_context",
        lambda _name: _CapturingDbContext(),
    )

    asyncio.run(session_service.verify_voice_conversation(_request(), user))

    [statement] = statements
    return str(
        statement.compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
    )


def test_verify_voice_conversation_requires_an_active_voice_thread(monkeypatch):
    sql = _verification_sql(monkeypatch, _user(str(SPACE_ID)))

    assert "lower(\"run_Conversations\".\"Status\") = 'active'" in sql
    assert "lower(\"run_Conversations\".\"Channel\") = 'voice'" in sql


def test_verify_voice_conversation_scopes_to_the_callers_space(monkeypatch):
    sql = _verification_sql(monkeypatch, _user(str(SPACE_ID)))

    assert f"\"SpaceId\" = '{SPACE_ID}'" in sql


def test_verify_voice_conversation_scopes_a_central_call_to_central_rows(monkeypatch):
    sql = _verification_sql(monkeypatch, _user(None))

    assert '"SpaceId" IS NULL' in sql


def test_create_session_rejects_a_foreign_conversation_before_creating_a_room(monkeypatch):
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", "ws://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "test-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "test-secret")
    monkeypatch.setattr(
        session_service,
        "get_db_session_context",
        lambda _name: _FakeDbContext(None),
    )
    _FakeLiveKitAPI.last_instance = None

    async def run():
        with patch.object(session_service, "LiveKitAPI", _FakeLiveKitAPI):
            await session_service.create_session(_request(), _user())

    with pytest.raises(session_service.VoiceSessionError) as error:
        asyncio.run(run())

    assert error.value.status_code == 404
    assert _FakeLiveKitAPI.last_instance is None


def test_create_session_dispatches_the_bound_worker(monkeypatch):
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", "ws://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "test-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "test-secret")
    monkeypatch.setattr(settings, "LIVEKIT_AGENT_NAME", AGENT_NAME)
    monkeypatch.setattr(session_service, "verify_voice_conversation", _allow_conversation)

    async def run():
        with patch.object(session_service, "LiveKitAPI", _FakeLiveKitAPI):
            return await session_service.create_session(_request(), _user())

    response = asyncio.run(run())
    fake = _FakeLiveKitAPI.last_instance

    assert fake is not None
    assert fake.kwargs["url"] == "http://livekit.test"
    room_name = fake.room.created[0].name
    assert room_name == ROOM_NAME
    assert fake.room.deleted == []

    dispatch = fake.agent_dispatch.dispatched[0]
    assert dispatch.agent_name == AGENT_NAME
    assert dispatch.room == room_name

    claims = parse_job_metadata(dispatch.metadata)
    assert claims.conversation_id == str(CONVERSATION_ID)
    assert claims.user_id == USER_ID
    assert claims.tenant_id == TENANT_ID

    assert response.room_name == room_name
    assert response.server_url == "ws://livekit.test"
    assert response.conversation_id == str(CONVERSATION_ID)
    assert response.agent_name == AGENT_NAME
    assert response.expires_in == session_service.CLIENT_TOKEN_TTL_SECONDS

    token = jwt.decode(
        response.client_token,
        "test-secret",
        algorithms=["HS256"],
        options={"verify_aud": False},
    )
    video = token["video"]
    assert token["sub"] == f"user-{USER_ID}"
    assert video["roomJoin"] is True
    assert video["room"] == room_name
    assert video["canPublish"] is True
    assert video["canSubscribe"] is True
    assert video["canPublishData"] is True
    assert "roomCreate" not in video
    assert "roomAdmin" not in video


def test_create_session_deletes_the_room_when_dispatch_fails(monkeypatch):
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", "ws://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "test-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "test-secret")
    monkeypatch.setattr(settings, "LIVEKIT_AGENT_NAME", AGENT_NAME)
    monkeypatch.setattr(session_service, "verify_voice_conversation", _allow_conversation)

    class _FailingLiveKitAPI(_FakeLiveKitAPI):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.agent_dispatch = _FailingDispatchService()

    async def run():
        with patch.object(session_service, "LiveKitAPI", _FailingLiveKitAPI):
            await session_service.create_session(_request(), _user())

    with pytest.raises(RuntimeError):
        asyncio.run(run())

    fake = _FailingLiveKitAPI.last_instance
    assert fake is not None
    assert fake.room.deleted == [fake.room.created[0].name]


def _shared_livekit(existing=None):
    dispatch_service = _FakeDispatchService(existing)

    class _SharedLiveKitAPI(_FakeLiveKitAPI):
        def __init__(self, **kwargs) -> None:
            super().__init__(**kwargs)
            self.agent_dispatch = dispatch_service

    return dispatch_service, _SharedLiveKitAPI


def _configure_livekit(monkeypatch) -> None:
    monkeypatch.setattr(settings, "LIVEKIT_HTTP_URL", "http://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_WS_URL", "ws://livekit.test")
    monkeypatch.setattr(settings, "LIVEKIT_API_KEY", "test-key")
    monkeypatch.setattr(settings, "LIVEKIT_API_SECRET", "test-secret")
    monkeypatch.setattr(settings, "LIVEKIT_AGENT_NAME", AGENT_NAME)
    monkeypatch.setattr(session_service, "verify_voice_conversation", _allow_conversation)


def test_concurrent_start_requests_for_one_conversation_dispatch_one_worker(monkeypatch):
    _configure_livekit(monkeypatch)
    dispatch_service, livekit_api = _shared_livekit()

    async def run():
        with patch.object(session_service, "LiveKitAPI", livekit_api):
            return await asyncio.gather(
                session_service.create_session(_request(), _user()),
                session_service.create_session(_request(), _user()),
            )

    first, second = asyncio.run(run())

    assert len(dispatch_service.dispatched) == 1
    assert first.room_name == second.room_name == ROOM_NAME


def test_repeated_start_request_reuses_the_running_worker(monkeypatch):
    _configure_livekit(monkeypatch)
    running = AgentDispatch(
        agent_name=AGENT_NAME,
        room=ROOM_NAME,
        state=AgentDispatchState(jobs=[Job(state=JobState(status=JobStatus.JS_RUNNING))]),
    )
    dispatch_service, livekit_api = _shared_livekit([running])

    async def run():
        with patch.object(session_service, "LiveKitAPI", livekit_api):
            return await session_service.create_session(_request(), _user())

    response = asyncio.run(run())

    assert dispatch_service.dispatched == []
    assert response.room_name == ROOM_NAME


def test_start_request_redispatches_when_the_previous_worker_ended(monkeypatch):
    _configure_livekit(monkeypatch)
    failed = AgentDispatch(
        agent_name=AGENT_NAME,
        room=ROOM_NAME,
        state=AgentDispatchState(jobs=[Job(state=JobState(status=JobStatus.JS_FAILED))]),
    )
    dispatch_service, livekit_api = _shared_livekit([failed])

    async def run():
        with patch.object(session_service, "LiveKitAPI", livekit_api):
            return await session_service.create_session(_request(), _user())

    asyncio.run(run())

    assert len(dispatch_service.dispatched) == 1
