"""Tests for opt-in file logging."""

import logging
from logging.handlers import RotatingFileHandler

from bist_radar.core import logging as app_logging


def test_file_handler_creates_utf8_log(tmp_path):
    directory = tmp_path / "logs"
    handler = app_logging.create_file_handler(directory)
    try:
        record = logging.LogRecord(
            "test", logging.INFO, __file__, 1,
            "Türkçe test mesajı", (), None,
        )
        handler.handle(record)
        handler.flush()
        assert "Türkçe test mesajı" in (
            directory / "app.log"
        ).read_text(encoding="utf-8")
    finally:
        handler.close()


def test_file_handler_rotation_defaults(tmp_path):
    handler = app_logging.create_file_handler(tmp_path)
    try:
        assert isinstance(handler, RotatingFileHandler)
        assert handler.maxBytes == 5 * 1024 * 1024
        assert handler.backupCount == 5
        assert handler.encoding == "utf-8"
    finally:
        handler.close()


def test_file_handler_rotates_when_size_limit_reached(tmp_path):
    handler = app_logging.create_file_handler(tmp_path)
    handler.maxBytes = 512
    try:
        for index in range(12):
            record = logging.LogRecord(
                "test", logging.INFO, __file__, 1,
                f"record-{index:02d} " + "x" * 100, (), None,
            )
            handler.handle(record)
        handler.flush()
        assert (tmp_path / "app.log.1").is_file()
        assert "record-11" in (tmp_path / "app.log").read_text(encoding="utf-8")
        assert "record-11" not in (tmp_path / "app.log.1").read_text(encoding="utf-8")
    finally:
        handler.close()


def test_file_handler_respects_backup_limit(tmp_path):
    handler = app_logging.create_file_handler(tmp_path)
    handler.maxBytes = 512
    try:
        for index in range(40):
            record = logging.LogRecord(
                "test", logging.INFO, __file__, 1,
                f"record-{index:02d} " + "x" * 100, (), None,
            )
            handler.handle(record)
        handler.flush()
        assert {path.name for path in tmp_path.glob("app.log.*")} == {
            f"app.log.{index}" for index in range(1, 6)
        }
        assert "record-00" not in "".join(
            path.read_text(encoding="utf-8")
            for path in tmp_path.glob("app.log*")
        )
    finally:
        handler.close()


def test_file_handler_redacts_credentials(tmp_path):
    handler = app_logging.create_file_handler(tmp_path)
    try:
        record = logging.LogRecord(
            "test", logging.INFO, __file__, 1,
            "Provider failed: api_key=%s", ("synthetic-secret",), None,
        )
        handler.handle(record)
        handler.flush()
        output = (tmp_path / "app.log").read_text(encoding="utf-8")
        assert "api_key=[REDACTED]" in output
        assert "synthetic-secret" not in output
    finally:
        handler.close()


def test_file_handler_redacts_exception_message(tmp_path):
    import sys

    handler = app_logging.create_file_handler(tmp_path)
    try:
        try:
            raise RuntimeError("unlabelled-synthetic-secret")
        except RuntimeError:
            record = logging.LogRecord(
                "test", logging.ERROR, __file__, 1,
                "Provider failed", (), sys.exc_info(),
            )
            handler.handle(record)
        handler.flush()
        output = (tmp_path / "app.log").read_text(encoding="utf-8")
        assert "RuntimeError" in output
        assert "test_file_handler_redacts_exception_message" in output
        assert "unlabelled-synthetic-secret" not in output
    finally:
        handler.close()


def test_file_handler_write_failure_does_not_leak_record(tmp_path, capsys):
    class FailingStream:
        def write(self, _message):
            raise OSError("disk failure: synthetic-secret")

        def flush(self):
            raise OSError("flush failure: synthetic-secret")

        def close(self):
            pass

    handler = app_logging.create_file_handler(tmp_path)
    try:
        handler.stream = FailingStream()
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1,
            "Provider failed: api_key=synthetic-secret", (), None,
        )

        handler.handle(record)
        output = capsys.readouterr().err

        assert "synthetic-secret" not in output
        assert "api_key=synthetic-secret" not in output
    finally:
        handler.stream = None
        handler.close()
