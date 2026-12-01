"""Request, response, and dispatch-metadata contracts for LiveKit voice sessions."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, model_validator

DISPATCH_METADATA_VERSION = 1
VOICE_SESSION_MODES = ("test", "live")

VoiceSessionMode = Literal["test", "live"]


class VoiceSessionError(Exception):
    """The session request cannot be served; ``status_code`` is the HTTP status."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.status_code = status_code


class VoiceSessionRequest(BaseModel):
    """Authorized request for one caller-bound LiveKit session."""

    flow_version_id: UUID
    flow_id: UUID
    conversation_id: UUID
    mode: VoiceSessionMode
    recording_enabled: bool = False
    recording_consent: bool | None = None

    @model_validator(mode="after")
    def _fold_legacy_consent(self) -> "VoiceSessionRequest":
        # IMPORTANT NOTE: recording_consent is the pre-rename field. Accept it for
        # one release so an older WorkspaceAPIs that still sends it keeps recording.
        if self.recording_consent is not None and not self.recording_enabled:
            self.recording_enabled = self.recording_consent
        return self


class VoiceSessionResponse(BaseModel):
    """The room, caller token, and binding identifiers for one session."""

    room_name: str
    server_url: str
    client_token: str
    expires_in: int
    conversation_id: str
    agent_name: str
    mode: str
