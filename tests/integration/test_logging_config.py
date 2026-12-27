import json
import os
import subprocess
import sys
from datetime import datetime, timedelta

import pytest

LOGGING_SCRIPT = """
import logging

import structlog

from opspilot.logging import configure_logging
from opspilot.settings import settings

configure_logging(log_level=settings.log_level)

logger = structlog.get_logger("opspilot.test")

logger.debug("debug_event")
logger.info("info_event")
logger.error("error_event")

logging.getLogger("uvicorn.error").warning("server_warning")
logging.getLogger("uvicorn.access").info("access_event")
"""


@pytest.mark.parametrize(
    ("log_level", "expected_events"),
    [
        (
            "DEBUG",
            [
                ("debug_event", "debug"),
                ("info_event", "info"),
                ("error_event", "error"),
                ("server_warning", "warning"),
            ],
        ),
        (
            "INFO",
            [
                ("info_event", "info"),
                ("error_event", "error"),
                ("server_warning", "warning"),
            ],
        ),
        (
            "WARNING",
            [
                ("error_event", "error"),
                ("server_warning", "warning"),
            ],
        ),
    ],
)
def test_logging_configuration(
    log_level: str,
    expected_events: list[tuple[str, str]],
) -> None:
    result = subprocess.run(
        [sys.executable, "-c", LOGGING_SCRIPT],
        env={
            **os.environ,
            "DATABASE_URL": "postgresql+psycopg://localhost/opspilot",
            "LOG_LEVEL": log_level,
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )

    records = [json.loads(line) for line in result.stdout.splitlines()]

    actual_events = [(record["event"], record["level"]) for record in records]

    assert actual_events == expected_events

    for record in records:
        timestamp = datetime.fromisoformat(record["timestamp"])
        assert timestamp.utcoffset() == timedelta(0)


def test_invalid_log_level() -> None:
    result = subprocess.run(
        [sys.executable, "-c", LOGGING_SCRIPT],
        env={
            **os.environ,
            "DATABASE_URL": "postgresql+psycopg://localhost/opspilot",
            "LOG_LEVEL": "INVALID",
        },
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )

    assert result.returncode != 0
    assert "ValidationError" in result.stderr
    assert "log_level" in result.stderr


def test_exception_details_are_not_logged() -> None:
    exception_script = (
        LOGGING_SCRIPT
        + """
try:
    raise RuntimeError("demo-exception-marker")
except RuntimeError:
    logger.exception("application_exception")
    logging.getLogger("uvicorn.error").exception("server_exception")
"""
    )

    result = subprocess.run(
        [sys.executable, "-c", exception_script],
        env={
            **os.environ,
            "DATABASE_URL": "postgresql+psycopg://localhost/opspilot",
            "LOG_LEVEL": "INFO",
        },
        capture_output=True,
        text=True,
        check=True,
        timeout=10,
    )

    records = [json.loads(line) for line in result.stdout.splitlines()]

    exception_records = [
        record
        for record in records
        if record["event"]
        in (
            "application_exception",
            "server_exception",
        )
    ]

    assert len(exception_records) == 2

    for record in exception_records:
        assert record["level"] == "error"
        assert record["error_type"] == "RuntimeError"
        assert "exc_info" not in record
        assert "exception" not in record

    assert "demo-exception-marker" not in result.stdout
    assert "demo-exception-marker" not in result.stderr
