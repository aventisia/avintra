"""User-confirmed manager handover shared by text and voice channels.

The delegate tool only records a request here. Nothing switches until the
caller answers, and only a short, unambiguous yes resolves it. Text and
pipeline voice persist the pending request on the assistant row the caller is
answering; realtime keeps it on ``ManagerHandover`` for the live call.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

MAX_HANDOVER_CONFIRMATION_ATTEMPTS = 2
HANDOVER_PENDING_TTL_SECONDS = 900
MAX_MANAGER_TARGETS = 10
MAX_REMEMBERED_PENDING = 1000

ANSWER_YES = "yes"
ANSWER_NO = "no"
ANSWER_UNCLEAR = "unclear"

CONFIRMATION_ACCEPTED = "accepted"
CONFIRMATION_DECLINED = "declined"
CONFIRMATION_REASK = "reask"
CONFIRMATION_EXPIRED = "expired"
CONFIRMATION_UNAVAILABLE = "unavailable"
CONFIRMATION_TERMINAL = {
    CONFIRMATION_ACCEPTED,
    CONFIRMATION_DECLINED,
    CONFIRMATION_EXPIRED,
    CONFIRMATION_UNAVAILABLE,
}

HANDOVER_CONFIRMATION_REQUIRED = "HANDOVER_CONFIRMATION_REQUIRED"
HANDOVER_ALREADY_PENDING = (
    "A handover request is already pending. Ask the caller the pending question "
    "again and wait for the answer; do not start another handover."
)

_AFFIRMATIVE = {
    "yes",
    "yeah",
    "yep",
    "yup",
    "sure",
    "ok",
    "okay",
    "correct",
    "absolutely",
    "definitely",
    "of course",
    "go ahead",
    "i agree",
    "please do",
    "that's fine",
    "sounds good",
    "fine",
    "alright",
    "ya",
    "iya",
    "yah",
    "betul",
    "benar",
    "boleh",
    "silakan",
    "lanjut",
    "oke",
    "baik",
    "setuju",
    "mau",
}

_NEGATIVE = {
    "no",
    "nope",
    "nah",
    "never",
    "no thanks",
    "no thank you",
    "not okay",
    "i do not agree",
    "i don't agree",
    "don't",
    "dont",
    "do not",
    "tidak",
    "nggak",
    "gak",
    "enggak",
    "jangan",
    "belum",
    "tidak perlu",
    "tidak mau",
    "nggak mau",
    "gak mau",
    "batal",
}

_UNCLEAR_WORDS = {
    "but",
    "however",
    "maybe",
    "perhaps",
    "if",
    "tapi",
    "tetapi",
    "namun",
    "mungkin",
    "kalau",
    "jika",
}

_SINGLE_AFFIRMATIVE = {word for word in _AFFIRMATIVE if " " not in word}
_SINGLE_NEGATIVE = {word for word in _NEGATIVE if " " not in word}

_AFFIRMATIVE_TOKENS = _SINGLE_AFFIRMATIVE | {
    "please",
    "thanks",
    "thank",
    "you",
    "i",
    "agree",
    "do",
    "go",
    "ahead",
    "of",
    "course",
    "that",
    "is",
    "sounds",
    "good",
    "fine",
    "alright",
}

_NEGATIVE_TOKENS = _SINGLE_NEGATIVE | {"thanks", "thank", "you"}

_PUNCTUATION = str.maketrans(
    {
        **{character: " " for character in "!?,.;:\"()[]{}"},
        "'": "",
        "\u2019": "",
    }
)


@dataclass
class PendingHandover:
    """One handover waiting for the caller's answer."""

    request_id: str
    target: dict[str, Any]
    from_identity: dict[str, Any]
    reason: str
    question: str = ""
    entry: dict[str, Any] | None = None
    tail: list[dict[str, Any]] = field(default_factory=list)
    attempts: int = 0
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @property
    def target_id(self) -> str:
        return str(self.target.get("id") or "")

    @property
    def target_name(self) -> str:
        return str(self.target.get("name") or self.target.get("id") or "the other agent")

    def expired(self, now: datetime | None = None) -> bool:
        try:
            created = datetime.fromisoformat(self.created_at)
        except (TypeError, ValueError):
            # A row without a readable creation time can never be trusted to be
            # fresh, so it must expire instead of blocking handover forever.
            return True
        if created.tzinfo is None:
            created = created.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        return (current - created).total_seconds() > HANDOVER_PENDING_TTL_SECONDS

    def with_attempt(self) -> "PendingHandover":
        return replace(self, attempts=self.attempts + 1)

    def to_metadata(self) -> dict[str, Any]:
        return {
            "requestId": self.request_id,
            "targetId": self.target_id,
            "target": self.target,
            "from": self.from_identity,
            "reason": self.reason,
            "question": self.question,
            "entry": self.entry,
            "tail": self.tail,
            "attempts": self.attempts,
            "createdAt": self.created_at,
        }

    @classmethod
    def from_metadata(cls, data: dict[str, Any]) -> "PendingHandover | None":
        if not isinstance(data, dict):
            return None
        target = data.get("target")
        from_identity = data.get("from")
        if not isinstance(target, dict) or not isinstance(from_identity, dict):
            return None
        request_id = str(data.get("requestId") or "").strip()
        if not request_id:
            return None
        try:
            attempts = int(data.get("attempts") or 0)
        except (TypeError, ValueError):
            attempts = 0
        entry = data.get("entry")
        tail = data.get("tail")
        return cls(
            request_id=request_id,
            target=target,
            from_identity=from_identity,
            reason=str(data.get("reason") or ""),
            question=str(data.get("question") or ""),
            entry=entry if isinstance(entry, dict) else None,
            tail=[item for item in (tail or []) if isinstance(item, dict)],
            attempts=max(0, attempts),
            created_at=str(data.get("createdAt") or ""),
        )


def new_pending_handover(
    *,
    target: dict[str, Any],
    from_identity: dict[str, Any],
    reason: str,
    entry: dict[str, Any] | None = None,
    tail: list[dict[str, Any]] | None = None,
) -> PendingHandover:
    """Create a pending request with a stable id and the fallback question."""

    return PendingHandover(
        request_id=str(uuid4()),
        target=dict(target),
        from_identity=dict(from_identity or {}),
        reason=str(reason or "").strip(),
        question=fallback_confirmation_question(target),
        entry=entry,
        tail=[item for item in (tail or []) if isinstance(item, dict)],
    )


def confirmation_metadata(
    pending: PendingHandover,
    answer: str,
) -> dict[str, Any]:
    return {
        "requestId": pending.request_id,
        "answer": answer,
        "attempts": pending.attempts,
    }


def fallback_confirmation_question(target: dict[str, Any]) -> str:
    name = str(target.get("name") or target.get("id") or "another agent")
    return (
        f"Would you like me to connect you with {name}? Please say yes or no."
    )


def confirmation_instruction(target: dict[str, Any]) -> str:
    return (
        f"{HANDOVER_CONFIRMATION_REQUIRED}. Ask the caller for permission to "
        f"hand over to {target.get('name') or target.get('id')} now, in the "
        "caller's language. Do not answer the caller's request yourself and do "
        "not claim the handover has already happened. The caller must answer "
        "before anything changes. If the reply would be empty, ask: "
        f'"{fallback_confirmation_question(target)}"'
    )


def candidate_catalog(candidates: list[dict[str, Any]]) -> str:
    rows = [
        f"{candidate.get('id')} ({candidate.get('name') or candidate.get('id')})"
        for candidate in candidates
        if isinstance(candidate, dict) and candidate.get("id")
    ]
    return ", ".join(rows)


def delegate_description(candidates: list[dict[str, Any]]) -> str:
    catalog = candidate_catalog(candidates)
    return (
        "Ask the caller for permission to hand over to one of the available "
        "agents. Never claim the handover already happened. Choose "
        f"target_agent_id from: {catalog}."
    )


def resolve_handover_target(
    candidates: list[dict[str, Any]],
    target_id: str = "",
) -> dict[str, Any] | None:
    """Return the candidate the model picked, or None when the pick is invalid."""

    valid = [candidate for candidate in candidates if isinstance(candidate, dict)]
    if not valid:
        return None

    wanted = str(target_id or "").strip()
    if not wanted:
        return valid[0] if len(valid) == 1 else None

    for candidate in valid:
        if str(candidate.get("id") or "") == wanted:
            return candidate
    return None


def text_handover_candidates(chain: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """Return the selectable targets from a flat text ``manager_chain`` payload.

    Every entry is a candidate: the configured managers plus the primary entry a
    manager needs for its return. The caller removes the active agent.
    """

    candidates: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in chain or []:
        if not isinstance(entry, dict):
            continue
        agent = entry.get("agent")
        if not isinstance(agent, dict):
            continue
        agent_id = str(agent.get("id") or "")
        if not agent_id or agent_id in seen:
            continue
        seen.add(agent_id)
        candidates.append(agent)
    return candidates[: MAX_MANAGER_TARGETS + 1]


def handover_entry_for(
    chain: list[dict[str, Any]] | None,
    target_id: str,
) -> tuple[dict[str, Any], dict[str, Any] | None, list[dict[str, Any]]] | None:
    """Return ``(agent, prebuilt request, tail)`` for one selectable target.

    The chain is flat, so a target's tail is every other agent: a manager keeps
    the other managers and the primary, and the primary keeps every manager.
    """

    entries = [entry for entry in (chain or []) if isinstance(entry, dict)]
    wanted = str(target_id or "").strip()
    if not wanted:
        return None

    for entry in entries:
        agent = entry.get("agent")
        if not isinstance(agent, dict) or str(agent.get("id") or "") != wanted:
            continue
        request = entry.get("request")
        tail = [
            candidate
            for candidate in entries
            if candidate is not entry
            and isinstance(candidate.get("agent"), dict)
            and str(candidate["agent"].get("id") or "") != wanted
        ]
        return agent, request if isinstance(request, dict) else None, tail
    return None


def classify_handover_answer(text: str) -> str:
    """Classify a caller's answer conservatively as yes, no, or unclear."""

    original = str(text or "").strip()
    if not original or "?" in original:
        return ANSWER_UNCLEAR

    normalized = " ".join(
        " ".join(original.lower().translate(_PUNCTUATION).split()).split()
    )
    if not normalized:
        return ANSWER_UNCLEAR

    tokens = normalized.split()
    if any(word in _UNCLEAR_WORDS for word in tokens):
        return ANSWER_UNCLEAR

    if normalized in _AFFIRMATIVE:
        return ANSWER_YES
    if normalized in _NEGATIVE:
        return ANSWER_NO

    if any(word in _SINGLE_NEGATIVE for word in tokens):
        return (
            ANSWER_NO
            if all(word in _NEGATIVE_TOKENS for word in tokens)
            else ANSWER_UNCLEAR
        )

    # IMPORTANT NOTE: callers answer in full sentences ("yes, please transfer
    # me"), so a leading affirmation counts when nothing negative or
    # conditional is present.
    if tokens[0] in _SINGLE_AFFIRMATIVE:
        return ANSWER_YES

    if all(word in _AFFIRMATIVE_TOKENS for word in tokens) and any(
        word in _SINGLE_AFFIRMATIVE for word in tokens
    ):
        return ANSWER_YES
    return ANSWER_UNCLEAR


# IMPORTANT NOTE: temp chats persist no conversation row, so a pending request
# lives in this worker only; a retry routed elsewhere re-asks instead of
# switching. The sweep and cap keep abandoned chats from growing memory forever.
_PENDING_MEMORY: dict[str, PendingHandover] = {}


def _sweep_pending_memory(now: datetime | None = None) -> None:
    current = now or datetime.now(timezone.utc)
    for key, pending in list(_PENDING_MEMORY.items()):
        if pending.expired(current):
            _PENDING_MEMORY.pop(key, None)
    while len(_PENDING_MEMORY) >= MAX_REMEMBERED_PENDING:
        _PENDING_MEMORY.pop(next(iter(_PENDING_MEMORY)), None)


def remember_pending(conversation_id: str, pending: PendingHandover) -> None:
    """Keep a temp-chat request in process memory until its answer arrives."""

    key = str(conversation_id or "")
    if not key:
        return
    _sweep_pending_memory()
    _PENDING_MEMORY.pop(key, None)
    _PENDING_MEMORY[key] = pending


def load_remembered_pending(conversation_id: str) -> PendingHandover | None:
    key = str(conversation_id or "")
    pending = _PENDING_MEMORY.get(key)
    if pending is None:
        return None
    if pending.expired():
        _PENDING_MEMORY.pop(key, None)
        return None
    return pending


def forget_pending(conversation_id: str) -> None:
    _PENDING_MEMORY.pop(str(conversation_id or ""), None)
