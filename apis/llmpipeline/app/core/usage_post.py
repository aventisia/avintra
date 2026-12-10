"""Tells a usage post that never reached the server apart from one that may have."""

import requests

UNDELIVERED_STATUS_CODES = frozenset({502, 503})


def usage_post_undelivered(error: Exception) -> bool:
    """True only when the server provably never processed the post, so repeating it cannot bill twice."""

    if isinstance(error, requests.ConnectTimeout):
        return True
    if isinstance(error, requests.ReadTimeout):
        return False
    if isinstance(error, requests.ConnectionError):
        return _connection_was_never_made(error)
    if isinstance(error, requests.HTTPError) and error.response is not None:
        return error.response.status_code in UNDELIVERED_STATUS_CODES
    return False


def _connection_was_never_made(error: requests.ConnectionError) -> bool:
    # IMPORTANT NOTE: a connection dropped mid-response is also a ConnectionError and the
    # server may already have billed the usage, so only a refused or unresolved connection counts.
    text = str(error).lower()
    return any(
        marker in text
        for marker in (
            "connection refused",
            "name or service not known",
            "temporary failure in name resolution",
            "failed to establish a new connection",
            "nodename nor servname",
        )
    )
