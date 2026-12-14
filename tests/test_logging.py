"""Tests for central logging configuration."""

import logging

import pytest

from bist_radar.core.logging import configure_logging


@pytest.fixture(autouse=True)
def stub_file_handler(monkeypatch):
    monkeypatch.setattr(
        "bist_radar.core.logging.create_file_handler",
        lambda: logging.NullHandler(),
    )


def test_configure_logging_rejects_invalid_level():
    with pytest.raises(ValueError):
        configure_logging("INVALID_LEVEL")


def test_configure_logging_includes_source_context(monkeypatch):
    captured = {}

    def capture_config(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(logging, "basicConfig", capture_config)

    configure_logging("INFO")

    assert captured["level"] == logging.INFO
    for field in ("asctime", "levelname", "name", "funcName", "lineno", "message"):
        assert f"%({field})" in captured["format"]


def test_configure_logging_accepts_lowercase_level(monkeypatch):
    captured = {}

    def capture_config(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(logging, "basicConfig", capture_config)

    configure_logging("debug")

    assert captured["level"] == logging.DEBUG


def test_configure_logging_uses_safe_console_formatter(monkeypatch):
    captured = {}

    def capture_config(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(logging, "basicConfig", capture_config)

    configure_logging("INFO")

    handlers = captured["handlers"]
    assert len(handlers) == 2
    assert isinstance(handlers[1], logging.NullHandler)
    formatter = handlers[0].formatter
    from bist_radar.core.logging import SafeLogFormatter

    assert isinstance(formatter, SafeLogFormatter)
    record = logging.LogRecord(
        "test", logging.INFO, __file__, 1,
        "Provider failed: api_key=%s", ("synthetic-secret",), None,
    )
    output = formatter.format(record)
    assert "api_key=[REDACTED]" in output
    assert "synthetic-secret" not in output


def test_configure_logging_console_formatter_redacts_exception(monkeypatch):
    import sys

    captured = {}

    def capture_config(**kwargs):
        captured.update(kwargs)

    monkeypatch.setattr(logging, "basicConfig", capture_config)

    configure_logging("INFO")
    formatter = captured["handlers"][0].formatter

    try:
        raise RuntimeError("unlabelled-synthetic-secret")
    except RuntimeError:
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1,
            "Provider failed", (), sys.exc_info(),
        )

    output = formatter.format(record)
    assert "RuntimeError" in output
    assert "test_configure_logging_console_formatter_redacts_exception" in output
    assert "unlabelled-synthetic-secret" not in output


def test_console_write_failure_does_not_leak_record(monkeypatch, capsys):
    class FailingStream:
        def write(self, message):
            raise OSError("synthetic-secret")

        def flush(self):
            pass

    captured = {}
    monkeypatch.setattr(logging, "basicConfig", lambda **kw: captured.update(kw))
    monkeypatch.setattr(logging, "raiseExceptions", True)
    configure_logging("INFO")
    handler = captured["handlers"][0]
    handler.stream = FailingStream()
    record = logging.LogRecord(
        "test", logging.ERROR, __file__, 1,
        "api_key=%s", ("synthetic-secret",), None,
    )
    try:
        handler.handle(record)
        assert capsys.readouterr().err == "Logging handler failed; record omitted.\n"
        assert record.args == ("synthetic-secret",)
    finally:
        handler.close()


def test_api_lifespan_emits_safe_stdout_and_restores_logger(capsys):
    from fastapi.testclient import TestClient
    from bist_radar.api.app import app
    from bist_radar.core.logging import SafeStreamHandler

    logger = logging.getLogger("bist_radar")
    previous = (logger.handlers[:], logger.level, logger.propagate)
    with TestClient(app):
        assert len(logger.handlers) == 1
        assert isinstance(logger.handlers[0], SafeStreamHandler)
        assert not logger.propagate
        try:
            raise RuntimeError("unlabelled-synthetic-secret")
        except RuntimeError:
            logging.getLogger("bist_radar.security_test").exception(
                "Provider failed: api_key=%s", "synthetic-secret"
            )

    output = capsys.readouterr().out
    assert "BistRadarAI API started." in output
    assert "BistRadarAI API stopped." in output
    assert "api_key=[REDACTED]" in output
    assert "RuntimeError" in output
    assert "synthetic-secret" not in output
    assert (logger.handlers, logger.level, logger.propagate) == previous
