"""Rule selection and the per-call transfer attempt budget."""

from __future__ import annotations

from app.core.logger import logger

from .models import EscalationRule, EscalationSettings

MAX_TRANSFER_ATTEMPTS = 3


def select_rule(
    settings: EscalationSettings,
    rule_id: str | None,
    *,
    conversation_id: str,
) -> EscalationRule | None:
    """Return the requested rule, the first rule for an unknown id, or None."""

    if not settings.rules:
        return None
    requested = (rule_id or "").strip()
    if requested:
        for rule in settings.rules:
            if rule.id.casefold() == requested.casefold():
                return rule
        logger.info(
            "[voice-agent] unknown escalation rule; using the first rule conversation=%s",
            conversation_id,
        )
    return settings.rules[0]
