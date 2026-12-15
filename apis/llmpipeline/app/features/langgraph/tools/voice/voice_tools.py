from langchain_core.tools import tool

END_CALL_TOOL_NAME = "end_call"
END_CALL_RESULT = "The call will disconnect after your goodbye. Say one short goodbye now."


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
