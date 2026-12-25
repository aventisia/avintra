"""Mandatory log sanitization filter.

Installed on application loggers so secrets/PII do not reach log destinations.
"""

from __future__ import annotations

import logging
from typing import Any

from app.utils.errors import one_line

from .log_redaction import sanitize_log_text, sanitize_log_value


def _log_value(value: Any) -> Any:
    sanitized = sanitize_log_value(value)
    return one_line(sanitized) if isinstance(sanitized, str) else sanitized


class SensitiveDataFilter(logging.Filter):
    """Redacts sensitive values from log records before emission and keeps each message on one line."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = one_line(sanitize_log_text(str(record.msg)))
            if record.args:
                if isinstance(record.args, tuple):
                    record.args = tuple(_log_value(arg) for arg in record.args)
                elif isinstance(record.args, dict):
                    record.args = {k: _log_value(v) for k, v in record.args.items()}
                else:
                    record.args = _log_value(record.args)
            if record.exc_info and record.exc_info[1] is not None:
                exc = record.exc_info[1]
                try:
                    exc.args = tuple(_log_value(arg) for arg in exc.args)
                except Exception:
                    pass
            record.exc_text = None
        except Exception:
            record.msg = "[REDACTED_LOG]"
            record.args = ()
        return True


_INSTALLED = False
_RECORD_FILTER = SensitiveDataFilter()
_PREVIOUS_RECORD_FACTORY = logging.getLogRecordFactory()


def _sanitized_record_factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
    record = _PREVIOUS_RECORD_FACTORY(*args, **kwargs)
    _RECORD_FILTER.filter(record)
    return record


def install_log_sanitization() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    # IMPORTANT NOTE: handlers added after install would bypass a handler filter,
    # so the record factory sanitizes every record before any handler sees it.
    logging.setLogRecordFactory(_sanitized_record_factory)
    _INSTALLED = True
