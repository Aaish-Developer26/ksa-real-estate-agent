"""Unit tests for structured JSON logging."""

from __future__ import annotations

import json
import logging

from src.core.logging_setup import JSONFormatter, get_logger, setup_logging


def test_get_logger_returns_logger() -> None:
    """get_logger("test") returns a logging.Logger instance."""
    logger = get_logger("test")
    assert isinstance(logger, logging.Logger)
    assert logger.name == "test"


def test_json_formatter_output() -> None:
    """A formatted log record contains all 8 required JSON fields."""
    formatter = JSONFormatter()
    record = logging.LogRecord(
        name="src.agents.cleaning.agent",
        level=logging.INFO,
        pathname=__file__,
        lineno=42,
        msg="listing cleaned",
        args=(),
        exc_info=None,
        func="clean_listing",
    )
    formatted = formatter.format(record)
    payload = json.loads(formatted)

    required_fields = {
        "timestamp",
        "level",
        "logger",
        "message",
        "module",
        "function",
        "line",
        "exc_info",
    }
    assert required_fields.issubset(payload.keys())
    assert payload["level"] == "INFO"
    assert payload["logger"] == "src.agents.cleaning.agent"
    assert payload["message"] == "listing cleaned"
    assert payload["function"] == "clean_listing"
    assert payload["line"] == 42
    assert payload["exc_info"] is None


def test_setup_logging_no_duplicate_handlers() -> None:
    """Calling setup_logging() twice does not double the handlers on the root logger."""
    setup_logging()
    first_count = len(logging.getLogger().handlers)
    setup_logging()
    second_count = len(logging.getLogger().handlers)
    assert first_count == second_count == 1


def test_json_formatter_includes_extra_fields_such_as_run_id() -> None:
    """extra={...} fields (run_id, …) appear in the JSON line; core fields win."""
    record = logging.LogRecord("x", logging.INFO, __file__, 1, "Celery task started", (), None)
    record.run_id = "run-123"
    record.districts = ["Olaya"]
    record.level = "spoofed"
    record.when = object()  # not JSON-serialisable → rendered with str()
    payload = json.loads(JSONFormatter().format(record))
    assert payload["run_id"] == "run-123"
    assert payload["districts"] == ["Olaya"]
    assert payload["level"] == "INFO"
    assert payload["when"].startswith("<object object")


def test_setup_logging_writes_to_real_stdout_not_a_redirect_proxy(monkeypatch: object) -> None:
    """Celery swaps sys.stdout for a logging proxy; the handler must bypass it."""
    import sys

    proxy = object()
    monkeypatch.setattr(sys, "stdout", proxy)  # type: ignore[attr-defined]
    setup_logging()
    [handler] = logging.getLogger().handlers
    assert isinstance(handler, logging.StreamHandler)
    assert handler.stream is sys.__stdout__


def test_celery_worker_uses_app_logging() -> None:
    """The worker's setup_logging signal is handled, so Celery does not hijack the root logger."""
    from celery import signals

    from src.workers import celery_app

    receivers = [ref() for _, ref in signals.setup_logging.receivers]
    assert celery_app._configure_worker_logging in receivers
