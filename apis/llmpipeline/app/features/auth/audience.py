"""The JWT issuer and audience shared by worker and telephony credentials."""

from __future__ import annotations

from app.core.config import settings


def jwt_audience() -> str:
    """The ``iss`` and ``aud`` value both credential types carry.

    Raises ``ValueError`` when the public host or the shared secret is unset.
    """

    host = settings.APP_BASE_URL.strip().rstrip("/")
    if not host or not settings.JWT_SECRET_KEY.strip():
        raise ValueError("Voice sessions are not configured.")
    return f"https://{host}"
