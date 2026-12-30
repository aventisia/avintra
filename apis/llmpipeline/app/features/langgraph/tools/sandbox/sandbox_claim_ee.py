"""Who is using a person's one sandbox, so an automation run never clears it under a chat code run."""

from __future__ import annotations

from collections import Counter
from contextlib import contextmanager

from app.features.auth.authenticated_user import User
from app.features.langgraph.tools.sandbox.backend_ee import SandboxUserBusy

# IMPORTANT NOTE: in-process state, covering the LLM Pipeline API's single worker only. A voice call runs code in its own
# process, so it can take the sandbox between an automation's steps; the automation then fails and can be run again.
_chat_runs: Counter[tuple[str, str]] = Counter()
_automation_runs: set[tuple[str, str]] = set()


def _key(user: User) -> tuple[str, str]:
    return str(user.tenant_id), str(user.user_id)


@contextmanager
def chat_run(user: User):
    """Hold the sandbox for one chat code run; raises ``SandboxUserBusy`` during an automation run."""

    key = _key(user)
    if key in _automation_runs:
        raise SandboxUserBusy("an automation is running for this user")
    _chat_runs[key] += 1
    try:
        yield
    finally:
        _chat_runs[key] -= 1
        if not _chat_runs[key]:
            del _chat_runs[key]


@contextmanager
def automation_run(user: User):
    """Hold the sandbox alone until the run's files are read; raises ``SandboxUserBusy`` when in use."""

    key = _key(user)
    if key in _automation_runs or _chat_runs[key]:
        raise SandboxUserBusy("this user's sandbox is in use")
    _automation_runs.add(key)
    try:
        yield
    finally:
        _automation_runs.discard(key)
