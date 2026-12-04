"""Voice-agent redaction policy.

Voice transcripts and recordings are redacted by the configured AI model only;
the policy holds no built-in categories, patterns, or entity flags. Pattern-based
log sanitization lives in ``log_redaction`` because logs cannot be sent to a model.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Iterable, Mapping

MAX_CATEGORIES = 25
MAX_NAME_LENGTH = 40
MODES = {"mask", "partial_mask", "remove"}
RECORDING_REPLACEMENTS = {"silence", "beep"}


# IMPORTANT NOTE: agents save human-readable category names; matching compares
# compact labels so case and punctuation never decide a match, while markers keep
# the configured name.
def category_key(name: str) -> str:
    """Compare human-written category labels without case or punctuation."""

    return re.sub(r"[^a-z0-9]+", "", name.casefold())


@dataclass(frozen=True)
class RedactionSpan:
    """Character range of one matched value in the original text."""

    start: int
    end: int
    category: str


@dataclass(frozen=True)
class RedactionAiConfig:
    """The optional model that detects the configured personal-data categories."""

    provider: str
    model: str
    credential_name: str | None = None

    @property
    def configured(self) -> bool:
        return bool(self.provider and self.model)


@dataclass(frozen=True)
class RedactionPolicy:
    """Effective policy for one voice agent."""

    transcript_enabled: bool = True
    recording_enabled: bool = True
    user_messages_enabled: bool = True
    assistant_messages_enabled: bool = True
    transcript_frames_enabled: bool = True
    mode: str = "mask"
    recording_replacement: str = "silence"
    categories: tuple[str, ...] = ()
    ai: RedactionAiConfig | None = None
    source: str = "default"

    @property
    def ai_categories(self) -> tuple[str, ...]:
        """Categories the model may detect in saved transcripts."""

        if not self.transcript_enabled or self.ai is None:
            return ()
        return self.categories

    @property
    def ai_active(self) -> bool:
        return bool(self.ai_categories)

    @property
    def recording_categories(self) -> tuple[str, ...]:
        """Categories the model may detect in recorded speech."""

        if not self.recording_enabled or self.ai is None:
            return ()
        return self.categories

    @property
    def recording_required(self) -> bool:
        """Whether the recording must be redacted before it can be downloaded."""

        return self.recording_enabled and bool(self.categories)

    @property
    def recording_active(self) -> bool:
        return bool(self.recording_categories)

    @classmethod
    def from_settings(cls, settings: Mapping[str, Any] | None) -> "RedactionPolicy":
        if not isinstance(settings, Mapping):
            return cls(source="default")

        has_categories = "categories" in settings or "Categories" in settings
        enabled = _bool_setting(settings, "enabled", "Enabled", default=True)
        mode = _normalize_mode(settings.get("mode", settings.get("Mode")))
        conversation = _mapping(settings.get("conversation", settings.get("Conversation")))
        recording = _mapping(settings.get("recording", settings.get("Recording")))

        categories = _normalize_categories(
            settings.get("categories", settings.get("Categories"))
        )
        if not has_categories:
            categories = _categories_from_entities(
                settings.get("entities", settings.get("Entities"))
            )

        transcript_enabled = enabled and _bool_setting(
            conversation or settings, "enabled", "Enabled", default=True
        ) and _bool_setting(settings, "transcriptEnabled", "TranscriptEnabled", default=True)
        transcript_enabled = transcript_enabled and _bool_setting(
            conversation or settings, "transcripts", "Transcripts", default=True
        )
        user_enabled = _bool_setting(conversation or settings, "user_messages", "userMessages", default=True)
        assistant_enabled = _bool_setting(
            conversation or settings, "assistant_messages", "assistantMessages", default=True
        )
        frames_enabled = _bool_setting(conversation or settings, "transcripts", "Transcripts", default=True)

        recording_enabled = enabled and _bool_setting(
            recording or settings, "enabled", "Enabled", default=True
        ) and _bool_setting(settings, "recordingEnabled", "RecordingEnabled", default=True)
        replacement = str(
            (recording or {}).get("replacement")
            or (recording or {}).get("Replacement")
            or settings.get("recordingReplacement")
            or settings.get("RecordingReplacement")
            or "silence"
        ).strip().lower()
        if replacement not in RECORDING_REPLACEMENTS:
            replacement = "silence"

        return cls(
            transcript_enabled=transcript_enabled,
            recording_enabled=recording_enabled,
            user_messages_enabled=user_enabled,
            assistant_messages_enabled=assistant_enabled,
            transcript_frames_enabled=frames_enabled,
            mode=mode,
            recording_replacement=replacement,
            categories=categories,
            ai=_ai_config(settings),
            source="agent",
        )


def redaction_marker(category: str, value: str, *, mode: str) -> str:
    """Return the replacement marker for one redacted value."""

    if mode == "remove":
        return ""
    if mode == "partial_mask":
        digits = re.sub(r"\D", "", value)
        tail = digits[-4:] if len(digits) >= 4 else value[-2:]
        return f"[REDACTED:{category}:***{tail}]"
    return f"[REDACTED:{category}]"


def redact_values(
    text: str,
    values: Iterable[tuple[str, str]],
    *,
    mode: str,
) -> tuple[str, dict[str, int]]:
    """Replace every occurrence of the given ``(category, value)`` pairs in one pass."""

    pairs = tuple(values)
    if not text or not pairs:
        return text, {}
    spans = find_redaction_spans(text, pairs)
    if not spans:
        return text, {}

    counts: dict[str, int] = {}
    pieces: list[str] = []
    cursor = 0
    for span in spans:
        pieces.append(text[cursor : span.start])
        pieces.append(
            redaction_marker(span.category, text[span.start : span.end], mode=mode)
        )
        cursor = span.end
        counts[span.category] = counts.get(span.category, 0) + 1
    pieces.append(text[cursor:])
    return "".join(pieces), counts


def redact_frames_with_values(
    frames: Iterable[dict[str, Any]],
    values: Iterable[tuple[str, str]],
    *,
    mode: str,
) -> list[dict[str, Any]]:
    """Apply detected values to stored frames without counting them again."""

    result = copy.deepcopy(list(frames))
    pairs = tuple(values)
    if not result or not pairs:
        return result

    delta_run: list[dict[str, Any]] = []
    for frame in result:
        if frame.get("type") == "delta" and isinstance(frame.get("output"), str):
            delta_run.append(frame)
            continue
        _flush_delta_run_with_values(delta_run, pairs, mode)
        delta_run = []
        redact_structure_with_values(frame, pairs, mode)
    _flush_delta_run_with_values(delta_run, pairs, mode)
    return result


def find_redaction_spans(
    text: str,
    values: Iterable[tuple[str, str]],
) -> list[RedactionSpan]:
    """Return one merged range per detected value, keeping the longest overlap."""

    spans: list[RedactionSpan] = []
    for category, value in values:
        if not value:
            continue
        for match in re.finditer(re.escape(value), text, re.IGNORECASE):
            spans.append(RedactionSpan(match.start(), match.end(), category))

    spans.sort(key=lambda span: (span.start, -span.end))
    merged: list[RedactionSpan] = []
    for span in spans:
        if merged and span.start < merged[-1].end:
            last = merged[-1]
            merged[-1] = RedactionSpan(
                last.start, max(last.end, span.end), last.category
            )
            continue
        merged.append(span)
    return merged


def redaction_audit(counts: Mapping[str, int]) -> dict[str, Any] | None:
    ordered = {name: count for name, count in counts.items() if count}
    if not ordered:
        return None
    return {"categories": ordered, "total": sum(ordered.values())}


def redaction_summary(counts: Mapping[str, int], policy: RedactionPolicy) -> dict[str, Any]:
    audit = redaction_audit(counts)
    return {
        "redacted": audit is not None,
        "categories": audit["categories"] if audit else {},
        "total": audit["total"] if audit else 0,
        "source": policy.source,
        "mode": policy.mode,
    }


def add_counts(*sources: Mapping[str, int]) -> dict[str, int]:
    total: dict[str, int] = {}
    for source in sources:
        for name, count in source.items():
            if count > 0:
                total[name] = total.get(name, 0) + count
    return total


def _mapping(value: Any) -> Mapping[str, Any] | None:
    return value if isinstance(value, Mapping) else None


def _ai_config(settings: Mapping[str, Any]) -> RedactionAiConfig | None:
    raw = _mapping(settings.get("ai", settings.get("Ai")))
    if not raw:
        return None
    provider = str(raw.get("provider") or raw.get("Provider") or "").strip()
    model = str(raw.get("model") or raw.get("Model") or "").strip()
    if not provider or not model:
        return None
    credential = (
        raw.get("credentialName")
        or raw.get("credential_name")
        or raw.get("CredentialName")
    )
    return RedactionAiConfig(
        provider=provider,
        model=model,
        credential_name=str(credential).strip() if credential else None,
    )


def _normalize_mode(value: Any) -> str:
    mode = str(value or "mask").strip().lower()
    return mode if mode in MODES else "mask"


def _normalize_categories(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, (list, tuple)):
        return ()

    names: list[str] = []
    for item in raw:
        if isinstance(item, str):
            names.append(item)
            continue
        if not isinstance(item, Mapping):
            continue
        enabled = item.get("enabled")
        if not isinstance(enabled, bool):
            enabled = item.get("Enabled")
        if enabled is False:
            continue
        names.append(str(item.get("name") or item.get("Name") or ""))
    return _collect_categories(names)


def _categories_from_entities(raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, Mapping):
        return ()
    return _collect_categories(
        str(name) for name, enabled in raw.items() if enabled is True
    )


def _collect_categories(names: Iterable[str]) -> tuple[str, ...]:
    categories: list[str] = []
    seen: set[str] = set()
    for raw in names:
        name = str(raw).strip()
        if not name or len(name) > MAX_NAME_LENGTH:
            continue
        key = category_key(name)
        if key in seen:
            continue
        seen.add(key)
        categories.append(name)
        if len(categories) >= MAX_CATEGORIES:
            break
    return tuple(categories)


def _bool_setting(settings: Mapping[str, Any], key: str, alt_key: str, *, default: bool) -> bool:
    value = settings.get(key)
    if not isinstance(value, bool):
        value = settings.get(alt_key)
    return value if isinstance(value, bool) else default


def _flush_delta_run_with_values(
    frames: list[dict[str, Any]],
    values: tuple[tuple[str, str], ...],
    mode: str,
) -> None:
    if not frames:
        return
    joined = "".join(str(frame.get("output") or "") for frame in frames)
    redacted, _ = redact_values(joined, values, mode=mode)
    if redacted == joined:
        return
    for frame in frames[:-1]:
        frame["output"] = ""
    frames[-1]["output"] = redacted


def redact_structure_with_values(
    value: Any,
    values: Iterable[tuple[str, str]],
    mode: str,
) -> dict[str, int]:
    """Replace detected values inside string fields of one stored structure."""

    pairs = tuple(values)
    counts: dict[str, int] = {}

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, item in node.items():
                if isinstance(item, str):
                    node[key], current = redact_values(item, pairs, mode=mode)
                    for category, count in current.items():
                        counts[category] = counts.get(category, 0) + count
                else:
                    walk(item)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(value)
    return counts
