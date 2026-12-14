"""Request, response, and dispatch-metadata contracts for LiveKit voice sessions."""

from __future__ import annotations

import json
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

DISPATCH_METADATA_VERSION = 1
VOICE_SESSION_MODES = ("test", "live")
VOICE_SOURCES = ("Studio", "PhoneInbound", "PhoneOutbound", "Widget")
MAX_VARIABLES = 20
MAX_VARIABLE_KEY_LENGTH = 100
MAX_VARIABLE_VALUE_LENGTH = 500
MAX_VARIABLES_PAYLOAD_LENGTH = 4096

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
    voice_source: str = "Studio"
    variables: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _validate_channel(self) -> "VoiceSessionRequest":
        if self.voice_source not in VOICE_SOURCES:
            raise ValueError("Voice session source is not supported.")
        if len(self.variables) > MAX_VARIABLES:
            raise ValueError(f"At most {MAX_VARIABLES} voice variables are accepted.")
        for key, value in self.variables.items():
            if not key or len(key) > MAX_VARIABLE_KEY_LENGTH:
                raise ValueError("A voice variable name is invalid.")
            if len(value) > MAX_VARIABLE_VALUE_LENGTH:
                raise ValueError("A voice variable value is too long.")
        if len(json.dumps(self.variables, separators=(",", ":"))) > MAX_VARIABLES_PAYLOAD_LENGTH:
            raise ValueError("Voice session variables are too large.")
        return self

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
