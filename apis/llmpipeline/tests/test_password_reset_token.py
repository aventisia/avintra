from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest

from app.core.config import settings
from app.core.jwt_helper import get_user_from_jwt


def _token(**claims):
    base = f"https://{settings.APP_BASE_URL}"
    return jwt.encode(
        {
            "uid": str(uuid4()),
            "tntid": str(uuid4()),
            "uname": "person@example.com",
            "iss": base,
            "aud": base,
            "exp": datetime.now(timezone.utc) + timedelta(minutes=10),
            **claims,
        },
        settings.JWT_SECRET_KEY,
        algorithm="HS512",
    )


def test_session_token_signs_in():
    assert get_user_from_jwt(_token()).username == "person@example.com"


def test_password_reset_token_does_not_sign_in():
    with pytest.raises(jwt.InvalidTokenError):
        get_user_from_jwt(_token(purpose="pwd-reset"))
