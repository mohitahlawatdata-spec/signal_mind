"""Structured logs: one JSON object per line on standard output.

Use the standard library as usual, and pass values through `extra`:

    logger = logging.getLogger(__name__)
    logger.info("source polled", extra={"source_id": source.id, "new_items": 3})

Never log private data, secrets or source text.
"""

import json
import logging
import sys
from datetime import UTC, datetime

_STANDARD_FIELDS = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "color_message",  # Uvicorn's second copy of the message, for terminals
}


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, object] = {
            key: value for key, value in vars(record).items() if key not in _STANDARD_FIELDS
        }
        entry |= {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            entry["exception"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
    # It logs every address it requests, and the address of a user's feed can be private.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
