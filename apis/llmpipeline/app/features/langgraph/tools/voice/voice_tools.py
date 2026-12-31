from langchain_core.tools import tool

END_CALL_TOOL_NAME = "end_call"
END_CALL_RESULT = "The call will disconnect after your goodbye. Say one short goodbye now."
HOLD_CALL_TOOL_NAME = "hold_call"
HOLD_CALL_RESULT = "Call is on hold. Stay silent until the caller speaks again."


@tool
def end_call() -> str:
    """
    End the phone or voice call. Call this once the conversation is over: the caller
    said goodbye, said they have nothing else to ask, or asked to hang up, and you have
    nothing left to resolve. Never call it while the caller still has a question or an
    open request. After calling it, say one short goodbye; the call disconnects as soon
    as you finish speaking, so do not ask anything further.
    """

    # The voice runtime watches for this call and disconnects after the goodbye plays.
    return END_CALL_RESULT


@tool
def hold_call(duration_seconds: int | None = None) -> str:
    """
    Put the phone or voice call on hold when the caller asks you to wait or pause the
    conversation. Omit duration_seconds to hold until the caller speaks again. Set
    duration_seconds (1 to 3600) only for a hold the caller wants timed; convert their
    requested duration to seconds. Do not call it for unrelated uses of "hold", such as
    holding an order or a reservation.
    """

    if duration_seconds is not None and duration_seconds <= 0:
        raise ValueError("duration_seconds must be positive")
    # The voice runtime watches for this call, mutes the agent, and suspends silence timers.
    return HOLD_CALL_RESULT
