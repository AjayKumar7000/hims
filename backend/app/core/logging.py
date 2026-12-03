"""Logging setup.

Rules: never log patient data, passwords, tokens or OCR text. Log ids only.
The redaction filter is a safety net, not a licence to log sensitive data.
"""
from __future__ import annotations

import logging
import re

_PATTERNS = [
    (re.compile(r"(password|passwd|pwd|token|secret|authorization|cookie)(\"?\s*[:=]\s*\"?)[^\s\",}]+", re.I), r"\1\2[REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), "[JWT]"),
]


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        for pat, repl in _PATTERNS:
            msg = pat.sub(repl, msg)
        record.msg, record.args = msg, ()
        return True


def setup_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    handler.addFilter(RedactFilter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)
    # Uvicorn access logs include URLs; we keep them off and log requests ourselves.
    logging.getLogger("uvicorn.access").disabled = True
