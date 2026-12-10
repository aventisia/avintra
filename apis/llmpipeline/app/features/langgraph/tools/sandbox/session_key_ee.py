import hashlib
from uuid import UUID


def derive_session_key(tenant_id: UUID | str, user_id: UUID | str, conversation_id: str) -> str:
    # IMPORTANT NOTE: tenant and user come from the verified token, never from the request body,
    # so another user who sends the same conversation id gets a different sandbox.
    material = "|".join((str(tenant_id).lower(), str(user_id).lower(), conversation_id))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()
