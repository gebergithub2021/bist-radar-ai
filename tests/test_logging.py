"""Tests for central logging configuration."""

import logging

import pytest

from bist_radar.core.logging import configure_logging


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
