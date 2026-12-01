"""Voice-call consent: classification, state, grants, and the conversational gate."""

from .classifier import ConsentClassifier, ConsentVerdict, classify_deterministic
from .gate import ConsentGate
from .service import (
    ConsentGrant,
    ConsentOutcome,
    ConsentStore,
    VoiceConsentService,
    consent_purposes,
    consent_required,
)
from .state import (
    CONSENT_PURPOSES,
    DECLINED,
    EXPIRED,
    GRANTED,
    GRANT_FAILED,
    PENDING,
    PURPOSE_AUDIO,
    UNCLEAR,
    WITHDRAWN,
    ConsentScope,
)

__all__ = [
    "CONSENT_PURPOSES",
    "ConsentClassifier",
    "ConsentGate",
    "ConsentGrant",
    "ConsentOutcome",
    "ConsentScope",
    "ConsentStore",
    "ConsentVerdict",
    "DECLINED",
    "EXPIRED",
    "GRANTED",
    "GRANT_FAILED",
    "PENDING",
    "PURPOSE_AUDIO",
    "UNCLEAR",
    "WITHDRAWN",
    "VoiceConsentService",
    "classify_deterministic",
    "consent_purposes",
    "consent_required",
]
