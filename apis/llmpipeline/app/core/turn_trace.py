"""Stage marks for one chat turn, read back by the voice agent's latency report."""

from __future__ import annotations

import time
from contextvars import ContextVar

_marks: ContextVar[dict[str, float] | None] = ContextVar("turn_trace_marks", default=None)


def begin_turn_trace() -> dict[str, float]:
    """Start collecting marks for the current task and return the live dict."""

    marks: dict[str, float] = {}
    _marks.set(marks)
    return marks


def mark_turn_stage(name: str) -> None:
    """Record the first time the current turn reaches ``name``; a no-op without a trace."""

    marks = _marks.get()
    if marks is not None and name not in marks:
        marks[name] = time.perf_counter()
