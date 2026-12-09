"""Voice worker credential lifetime and reach tests.

Run from ``apis/llmpipeline``:

    python -m pytest tests/test_voice_worker_credential.py -q
"""
from __future__ import annotations

import uuid

import jwt
import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from app.core.config import settings
from app.core.jwt_helper import get_user_from_jwt
from app.features.auth.authenticated_user import User
from app.features.litellm.core.schemas import TTSResponse
from app.features.litellm.tts import routes as tts_routes
from app.features.litellm.tts.litellm_tts_provider import LiteLLMTTSProvider
from app.features.voice_sessions.worker_token import (
    WORKER_TOKEN_TTL_SECONDS,
    issue_worker_token,
    verify_worker_token,
)
from voice_agent import session_runtime

ISSUER = f"https://{settings.APP_BASE_URL}"
WORKER_AUDIENCE = f"{ISSUER}/voice-worker"


def _user() -> User:
    return User(
        user_id=uuid.uuid4(),
        username="voice-829",
        email="voice-829@example.com",
        roles=["User"],
        tenant_id=uuid.uuid4(),
        space_id=str(uuid.uuid4()),
        env_type="dev",
    )


def _worker_token(user: User | None = None) -> str:
    return issue_worker_token(
        user or _user(),
        room_name="room-829",
        flow_version_id=uuid.uuid4(),
        flow_id=uuid.uuid4(),
        conversation_id=uuid.uuid4(),
        mode="live",
    )


def _user_token() -> str:
    return jwt.encode(
        {
            "uid": str(uuid.uuid4()),
            "uname": "voice-829",
            "tntid": str(uuid.uuid4()),
            "aud": ISSUER,
            "iss": ISSUER,
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )


def _claims(token: str) -> dict:
    return jwt.decode(token, options={"verify_signature": False})


def _tts_app(monkeypatch) -> FastAPI:
    async def _stream(self, req, user):
        yield b"\x00\x01"

    async def _synthesize(self, req, user):
        return TTSResponse(provider=req.provider, model=req.model)

    monkeypatch.setattr(LiteLLMTTSProvider, "stream_synthesize", _stream)
    monkeypatch.setattr(LiteLLMTTSProvider, "synthesize", _synthesize)
    app = FastAPI()
    app.include_router(tts_routes.router)
    return app


def _tts_body() -> dict:
    return {"provider": "elevenlabs", "model": "m", "input": "Hi", "voice_id": "v"}


def test_worker_token_outlives_the_longest_call_by_ten_minutes():
    claims = _claims(_worker_token())

    assert WORKER_TOKEN_TTL_SECONDS == session_runtime.MAX_CALL_DURATION_SECONDS + 600
    assert claims["exp"] - claims["iat"] == WORKER_TOKEN_TTL_SECONDS


def test_worker_token_has_its_own_audience():
    claims = _claims(_worker_token())

    assert claims["iss"] == ISSUER
    assert claims["aud"] == WORKER_AUDIENCE


def test_user_token_is_not_a_worker_credential():
    with pytest.raises(jwt.InvalidAudienceError):
        verify_worker_token(_user_token())


def test_user_endpoints_reject_the_worker_token():
    with pytest.raises(jwt.InvalidAudienceError):
        get_user_from_jwt(_worker_token())


def test_worker_endpoints_read_the_worker_identity():
    user = _user()

    resolved = get_user_from_jwt(_worker_token(user), allow_voice_worker=True)

    assert resolved.user_id == user.user_id
    assert resolved.tenant_id == user.tenant_id


def test_tts_stream_accepts_the_worker_token(monkeypatch):
    with TestClient(_tts_app(monkeypatch)) as client:
        response = client.post(
            "/v2/llm/tts/stream",
            json=_tts_body(),
            headers={"Authorization": f"Bearer {_worker_token()}"},
        )

    assert response.status_code == 200


def test_tts_stream_still_accepts_user_tokens(monkeypatch):
    with TestClient(_tts_app(monkeypatch)) as client:
        response = client.post(
            "/v2/llm/tts/stream",
            json=_tts_body(),
            headers={"Authorization": f"Bearer {_user_token()}"},
        )

    assert response.status_code == 200


def test_other_endpoints_reject_the_worker_token(monkeypatch):
    with TestClient(_tts_app(monkeypatch)) as client:
        response = client.post(
            "/v2/llm/tts/synthesize",
            json=_tts_body(),
            headers={"Authorization": f"Bearer {_worker_token()}"},
        )

    assert response.status_code == 401
