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
