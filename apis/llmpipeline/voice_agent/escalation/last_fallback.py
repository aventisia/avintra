"""Guidance for the Last Fallback support-case path."""

from __future__ import annotations

from .models import LastFallbackRequest, parse_settings

LAST_FALLBACK_CONFIRMATION = (
    "Your case has been created successfully. Our team will follow up with you shortly."
)


def last_fallback_prompt(escalation: object) -> str | None:
    """Return the model guidance for a configured, active last fallback."""

    settings = parse_settings(escalation)
    last_fallback = settings.last_fallback
    if last_fallback is None:
        return None
    return (
        "Last fallback for escalation: if every escalation destination fails, the "
        "transfer_to_human tool tells you to create a support case. Only then, create "
        "the case by using the configured Send Email tool to email "
        f"{last_fallback.email} with a clear subject and a body summarizing the "
        "caller's issue and why a person was needed. Only after that email is sent "
        f'successfully, tell the caller: "{LAST_FALLBACK_CONFIRMATION}" '
        + _email_failure_guidance(ends_call=settings.fallback == "end")
    )


def last_fallback_tool_instruction(request: LastFallbackRequest) -> str:
    """Tell the model to create the support case after all transfers failed."""

    return (
        "Every escalation destination failed. Create a support case now by using the "
        f"configured Send Email tool to email {request.support_email}. Use a clear subject "
        "and a body summarizing the caller's issue from the conversation. Only after "
        f'the email is sent successfully, tell the caller: "{LAST_FALLBACK_CONFIRMATION}" '
        + _email_failure_guidance(
            ends_call=request.ends_call,
            fallback_message=request.fallback_message,
        )
    )


def _email_failure_guidance(
    *,
    ends_call: bool,
    fallback_message: str | None = None,
) -> str:
    action = "call the end_call tool and then say" if ends_call else "say"
    target = (
        " the configured fallback instead."
        if fallback_message is None
        else f': "{fallback_message}"'
    )
    return (
        "If the Send Email tool is unavailable or fails, do not say the case was "
        f"created; {action}{target}"
    )
