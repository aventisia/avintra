# Shared helpers for turning exceptions into user-friendly messages.
from __future__ import annotations

import re
from urllib.parse import unquote


def one_line(text: str) -> str:
    """Join the lines of a message, so text a provider sent cannot pass for a separate log line."""
    return " ".join(text.splitlines())


def friendly_error(e: Exception) -> str:
    """Extract a concise, user-friendly message from an exception.

    Prefers a structured `message` when available (e.g., LiteLLM/OpenAI
    exceptions) and falls back to the exception's string form. Avoids leaking
    full stack traces / internal object dumps to the client.
    """
    message = getattr(e, "message", None) or str(e)
    message = str(message).strip()
    if not message:
        return "The provider returned an unknown error."
    return one_line(message[:2000])


_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(api[_-]?key|x-api-key|authorization|token|secret)[\"']?\s*[:=]\s*[\"']?(bearer\s+)?[^\s\"',}]+"),
    re.compile(r"(?i)\bbearer\s+\S+"),
    re.compile(r"\bsk[-_]\S+"),
    re.compile(r"\b[A-Za-z0-9_\-]{24,}\b"),
)

SHORT_REASON_MAX_CHARS = 200
MAX_ERROR_MESSAGE_CHARS = 2000

_MASK_RE = re.compile(r"\*+|•+|…+|\.{2,}")
_TOKEN_RE = re.compile(r"\S+")
_MAX_KEY_MATCH_CHARS = 4096
_MAX_REDACT_TEXT_CHARS = 8192
_MAX_PERCENT_LAYERS = 8
_REDACT_WORK_LIMIT = 250_000
_WILDCARD = "\0"


class _WorkBudget:
    __slots__ = ("remaining",)

    def __init__(self, limit: int) -> None:
        self.remaining = limit

    def spend(self, amount: int) -> bool:
        self.remaining -= amount
        return self.remaining >= 0

    @property
    def exhausted(self) -> bool:
        return self.remaining < 0


def _target_masks(pattern: str) -> dict[str, int]:
    masks: dict[str, int] = {}
    for index, char in enumerate(pattern):
        masks[char] = masks.get(char, 0) | (1 << index)
    return masks


def _ordered_share_length(
    text: str, pattern_length: int, masks: dict[str, int], budget: _WorkBudget
) -> int:
    row = 0
    for char in text:
        if not budget.spend(1):
            return pattern_length
        matches = masks.get(char)
        if matches:
            combined = row | matches
            row = combined & ~(combined - ((row << 1) | 1))
    return row.bit_count()


def _matches_key_in_order(
    candidate: str, target: str, budget: _WorkBudget, min_visible: int
) -> bool:
    index = 0
    visible = 0
    for char in candidate:
        if not budget.spend(1):
            return True
        if char == target[index]:
            visible += 1
            index += 1
        elif char == _WILDCARD:
            index += 1
        if index == len(target):
            return visible >= min_visible
    return False


def _key_targets(key: str) -> list[str]:
    core = "".join(char for char in key if not char.isspace())
    if not core:
        return []
    targets = [core]
    alnum = "".join(char for char in core if char.isalnum())
    if len(alnum) >= 2 and alnum != core:
        targets.append(alnum)
    return targets


def _allowed_token(token: str, target_chars: set[str], key_len: int) -> bool:
    if len(token) <= max(4, (key_len + 1) // 2):
        return True
    if token.isalnum():
        return False
    if len(token) <= max(8, key_len):
        return True
    return all(char in target_chars for char in token)


def _key_like_chunk(
    token: str, visible: str, projected: str, target: str, target_chars: set[str]
) -> bool:
    if not projected:
        return False
    if _allowed_token(token, target_chars, len(target)):
        return True
    if len(projected) >= 2 and len(projected) * 5 >= len(visible) * 4:
        return True
    if len(target) >= 8 and len(projected) >= 2 and projected in target:
        return True
    return len(projected) >= min(4, len(target)) and projected in target


def _key_like_projection(
    token: str, target: str, target_chars: set[str], budget: _WorkBudget
) -> str:
    projected_chars: list[str] = []
    visible_count = 0
    for char in token:
        if not budget.spend(1):
            return ""
        visible_count += 1
        if char in target_chars:
            projected_chars.append(char)
    if not projected_chars:
        return ""
    projected = "".join(projected_chars)
    if len(projected) * 5 >= visible_count * 4:
        return projected
    if len(target) >= 8 and len(projected) >= 2 and projected in target:
        return projected
    if len(projected) >= min(4, len(target)) and projected in target:
        return projected
    return ""


def _key_echo_detected(text: str, key: str, budget: _WorkBudget) -> bool:
    targets = _key_targets(key)
    if not targets:
        return False
    if not budget.spend(len(text) + len(key)):
        return True
    tokens = [match.group() for match in _TOKEN_RE.finditer(text)]
    for target in targets:
        target_chars = set(target)
        masks = _target_masks(target)
        partial_threshold = min(len(target), max(2, (len(target) + 2) // 3))
        projected_parts: list[str] = []
        plain_parts = 0
        impure_plain = False
        for index, raw_token in enumerate(tokens):
            token = raw_token.replace("[hidden]", "")
            if not token:
                continue
            if not budget.spend(len(token) + 1):
                return True
            has_mask = bool(_MASK_RE.search(token))
            visible = _MASK_RE.sub("", token) if has_mask else token
            projected_chars: list[str] = []
            all_in_target = True
            for char in visible:
                if not budget.spend(1):
                    return True
                if char in target_chars:
                    projected_chars.append(char)
                else:
                    all_in_target = False
            if visible and len(visible) > max(64, len(target) * 4) and all_in_target:
                return True
            projected = "".join(projected_chars)
            if has_mask:
                if projected:
                    if _ordered_share_length(projected, len(target), masks, budget) >= partial_threshold:
                        return True
                    matches = list(_MASK_RE.finditer(token))
                    if matches and len(visible) >= min(3, len(target)):
                        if matches[0].start() == 0 and target.endswith(visible):
                            return True
                        if matches[-1].end() == len(token) and target.startswith(visible):
                            return True
                elif not visible:
                    projected_parts.append(_WILDCARD)
                left: list[str] = []
                for probe in range(index - 1, -1, -1):
                    neighbor = tokens[probe].replace("[hidden]", "")
                    if not neighbor or _MASK_RE.search(neighbor):
                        break
                    part = _key_like_projection(neighbor, target, target_chars, budget)
                    if budget.exhausted:
                        return True
                    if not part:
                        break
                    left.append(part)
                right: list[str] = []
                for probe in range(index + 1, len(tokens)):
                    neighbor = tokens[probe].replace("[hidden]", "")
                    if not neighbor or _MASK_RE.search(neighbor):
                        break
                    part = _key_like_projection(neighbor, target, target_chars, budget)
                    if budget.exhausted:
                        return True
                    if not part:
                        break
                    right.append(part)
                local = "".join(reversed(left)) + projected + "".join(right)
                if local and _ordered_share_length(local, len(target), masks, budget) >= partial_threshold:
                    return True
            if not projected:
                continue
            if not has_mask and (
                len(target) >= 8 or len(projected) <= len(target) + max(2, len(target) // 2)
            ):
                if _matches_key_in_order(projected, target, budget, len(target)):
                    return True
            if has_mask or _key_like_chunk(token, visible, projected, target, target_chars):
                projected_parts.append(projected)
                if not has_mask:
                    plain_parts += 1
                    if projected != visible:
                        impure_plain = True
        if (
            projected_parts
            and (plain_parts <= len(target) + 2 or len(target) >= 8 or not impure_plain)
            and _matches_key_in_order("".join(projected_parts), target, budget, partial_threshold)
        ):
            return True
    return False


def _redact_exact_key(text: str, key: str, budget: _WorkBudget) -> str:
    if not key or key not in text:
        return text
    if not budget.spend(len(text) + len(key)):
        return "[hidden]"
    return text.replace(key, "[hidden]")


def _redact_compact_split(text: str, key: str, budget: _WorkBudget) -> str:
    if not key:
        return text
    if not budget.spend(len(text) + len(key)):
        return "[hidden]"
    positions: list[int] = []
    compact_chars: list[str] = []
    for index, char in enumerate(text):
        if not char.isspace() and char != "+":
            compact_chars.append(char)
            positions.append(index)
    compact = "".join(compact_chars)
    key_compact = "".join(char for char in key if not char.isspace() and char != "+")
    if not key_compact or key_compact not in compact:
        return text
    pieces: list[str] = []
    cursor = 0
    search = 0
    while True:
        found = compact.find(key_compact, search)
        if found < 0:
            break
        start = positions[found]
        end = positions[found + len(key_compact) - 1] + 1
        if start >= cursor:
            pieces.append(text[cursor:start])
            pieces.append("[hidden]")
            cursor = end
        search = found + len(key_compact)
    if not pieces:
        return text
    pieces.append(text[cursor:])
    return "".join(pieces)


def _has_key_form(text: str, key: str, budget: _WorkBudget) -> bool:
    if key in text:
        return True
    if _redact_compact_split(text, key, budget) != text:
        return True
    if budget.exhausted:
        return True
    return _key_echo_detected(text, key, budget)


def _decoded_key_form(text: str, key: str, budget: _WorkBudget) -> str | None:
    probe = text
    for _ in range(_MAX_PERCENT_LAYERS):
        if "%" not in probe:
            return None
        decoded = unquote(probe)
        if decoded == probe or len(decoded) > _MAX_REDACT_TEXT_CHARS:
            return None
        if not budget.spend(len(decoded)):
            return "[hidden]"
        if _has_key_form(decoded, key, budget):
            return decoded
        probe = decoded
        if budget.exhausted:
            return "[hidden]"
    return "[hidden]" if "%" in probe else None


def redact_secrets(text: str, api_key: str | None = None) -> str:
    """Remove a key and key-like text from a message."""
    key = (api_key or "").strip()
    if key and (len(key) > _MAX_KEY_MATCH_CHARS or len(text) > _MAX_REDACT_TEXT_CHARS):
        return "[hidden]"
    budget = _WorkBudget(_REDACT_WORK_LIMIT)
    if key:
        while True:
            text = _redact_exact_key(text, key, budget)
            if _MASK_RE.search(text) and _key_echo_detected(text, key, budget):
                return "[hidden]"
            if budget.exhausted:
                return "[hidden]"
            text = _redact_compact_split(text, key, budget)
            if budget.exhausted:
                return "[hidden]"
            if _key_echo_detected(text, key, budget):
                return "[hidden]"
            if budget.exhausted:
                return "[hidden]"
            if "%" not in text:
                break
            decoded = _decoded_key_form(text, key, budget)
            if budget.exhausted:
                return "[hidden]"
            if decoded is None:
                break
            text = decoded
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub("[hidden]", text)
    return text


def short_provider_reason(e: Exception) -> str:
    """A one-line provider error with key-like text removed, safe to show to an end user."""
    reason = " ".join(redact_secrets(friendly_error(e)).split())
    if len(reason) > SHORT_REASON_MAX_CHARS:
        reason = reason[: SHORT_REASON_MAX_CHARS - 1].rstrip() + "…"
    return reason
