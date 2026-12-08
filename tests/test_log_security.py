"""Regression tests for log message sanitization."""

import logging
import sys

import pytest

from bist_radar.core import logging as app_logging


@pytest.mark.parametrize("key", [
    "api_key", "password", "access_token", "refresh_token",
])
def test_sanitize_log_message_redacts_sensitive_values(key):
    message = f"Request failed: {key}=synthetic-secret"
    result = app_logging.sanitize_log_message(message)

    assert "synthetic-secret" not in result
    assert f"{key}=[REDACTED]" in result
    assert "Request failed:" in result


def test_sanitize_log_message_redacts_bearer_token():
    result = app_logging.sanitize_log_message(
        "Authorization: Bearer synthetic-token"
    )

    assert "synthetic-token" not in result
    assert "Authorization: Bearer [REDACTED]" in result


def test_sanitize_log_message_escapes_line_breaks():
    result = app_logging.sanitize_log_message("Failure\r\nFORGED LOG")

    assert "\r" not in result
    assert "\n" not in result
    assert result == r"Failure\r\nFORGED LOG"


def test_sanitize_log_message_preserves_normal_message():
    message = "Scan completed for THYAO"

    assert app_logging.sanitize_log_message(message) == message


@pytest.mark.parametrize("message", [
    "API_KEY=synthetic-secret",
    '{"api_key": "synthetic-secret"}',
    "https://example.invalid/data?api_key=synthetic-secret&symbol=THYAO",
    "X-API-Key: synthetic-secret",
    'api_key="synthetic-secret with spaces"',
])
def test_sanitize_provider_credentials(message):
    result = app_logging.sanitize_log_message(message)

    assert "synthetic-secret" not in result
    assert "with spaces" not in result
    assert "[REDACTED]" in result


def test_sanitize_multiple_provider_credentials():
    result = app_logging.sanitize_log_message(
        "api_key=synthetic-key access_token=synthetic-token"
    )

    assert "synthetic-key" not in result
    assert "synthetic-token" not in result
    assert result == "api_key=[REDACTED] access_token=[REDACTED]"

def test_safe_formatter_preserves_exception_location():
    def failing_provider():
        raise RuntimeError("unlabelled-synthetic-secret")

    try:
        failing_provider()
    except RuntimeError:
        record = logging.LogRecord(
            "test", logging.ERROR, __file__, 1,
            "Provider failed", (), sys.exc_info(),
        )

    formatter = app_logging.SafeLogFormatter("%(message)s")
    result = formatter.format(record)

    assert "Provider failed" in result
    assert "RuntimeError" in result
    assert "failing_provider" in result
    assert "unlabelled-synthetic-secret" not in result


def test_safe_formatter_redacts_formatted_message():
    record = logging.LogRecord(
        "test", logging.ERROR, __file__, 1,
        "Provider failed: api_key=%s", ("synthetic-secret",), None,
    )

    result = app_logging.SafeLogFormatter("%(message)s").format(record)

    assert result == "Provider failed: api_key=[REDACTED]"
    assert record.args == ("synthetic-secret",)
