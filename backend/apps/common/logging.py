"""Logs JSON sin contraseñas ni tokens."""

import json
import logging
import re

SENSITIVE_KEYS = re.compile(r"(pass(word)?|token|secret|authorization|refresh|access|api[_-]?key)", re.I)
BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9\-_\.]+", re.I)


def scrub(value):
    if isinstance(value, dict):
        return {k: ("***" if SENSITIVE_KEYS.search(str(k)) else scrub(v)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v) for v in value]
    if isinstance(value, str):
        return BEARER.sub(r"\1***", value)
    return value


class SanitizeFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = BEARER.sub(r"\1***", record.msg)
        if isinstance(record.args, dict):
            record.args = scrub(record.args)
        elif isinstance(record.args, tuple):
            record.args = tuple(scrub(a) for a in record.args)
        return True


_STD = set(vars(logging.makeLogRecord({})).keys()) | {"message", "asctime"}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        data = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = {k: v for k, v in vars(record).items() if k not in _STD}
        if extra:
            data.update(scrub(extra))
        if record.exc_info:
            data["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(data, ensure_ascii=False, default=str)
