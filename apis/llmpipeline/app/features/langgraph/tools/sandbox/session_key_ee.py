import hashlib
from uuid import UUID


def derive_session_key(tenant_id: UUID | str, user_id: UUID | str) -> str:
    # IMPORTANT NOTE: tenant and user come from the verified token, never from the request body,
    # so no caller can choose another person's sandbox.
    material = "|".join((str(tenant_id).lower(), str(user_id).lower()))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
