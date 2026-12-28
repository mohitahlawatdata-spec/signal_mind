import json
import logging

import pytest

from signalmind.logs import configure_logging


def test_each_log_line_is_one_json_object(capsys: pytest.CaptureFixture[str]) -> None:
    configure_logging("INFO")
    logger = logging.getLogger("signalmind.example")
    logger.info("polled %s", "feed", extra={"new_items": 3})
    logger.debug("hidden at this level")
    try:
        raise ValueError("two\nlines")
    except ValueError:
        logger.exception("failed")

    first, second = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert first["message"] == "polled feed"
    assert first["new_items"] == 3
    assert (first["level"], first["logger"]) == ("INFO", "signalmind.example")
    assert "ValueError: two\nlines" in second["exception"]
