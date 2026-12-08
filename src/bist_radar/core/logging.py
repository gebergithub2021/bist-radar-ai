"""Logging configuration."""

import logging
import re
from copy import copy
from logging.handlers import RotatingFileHandler
from pathlib import Path

from bist_radar.core.paths import get_log_directory


def configure_logging(level: str = "INFO") -> None:
    """Configure application logging."""
    levels = {
        "DEBUG": logging.DEBUG,
        "INFO": logging.INFO,
        "WARNING": logging.WARNING,
        "WARN": logging.WARNING,
        "ERROR": logging.ERROR,
        "CRITICAL": logging.CRITICAL,
        "FATAL": logging.CRITICAL,
        "NOTSET": logging.NOTSET,
    }

    if not isinstance(level, str) or level.upper() not in levels:
        raise ValueError("Invalid logging level.")

    logging.basicConfig(
        level=levels[level.upper()],
        format=(
            "%(asctime)s | %(levelname)-8s | "
            "%(name)s | %(funcName)s:%(lineno)d | %(message)s"
        ),
    )


def create_file_handler(directory: Path | None = None) -> RotatingFileHandler:
    """Create a rotating file handler without attaching it to any logger."""
    log_directory = get_log_directory() if directory is None else Path(directory)
    if not log_directory.is_absolute():
        raise ValueError("Log directory must be an absolute path.")

    log_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_directory / "app.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
        delay=True,
    )
    handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | "
        "%(name)s | %(funcName)s:%(lineno)d | %(message)s"
    ))
    return handler


def sanitize_log_message(message: str) -> str:
    """Redact recognized credential patterns and escape line breaks."""
    message = re.sub(
        r"(?i)(\bAuthorization[ \t]*:[ \t]*Bearer[ \t]+)[^\s,;]+",
        r"\g<1>[REDACTED]",
        message,
    )
    message = re.sub(
        r"(?i)(\b(?:api_key|password|access_token|refresh_token)[ \t]*=[ \t]*)(?:\"[^\"\r\n]*\"|'[^'\r\n]*'|[^\s,;&]+)",
        r"\g<1>[REDACTED]",
        message,
    )
    message = re.sub(
        r'(?i)("(?:api_key|password|access_token|refresh_token|x-api-key)"[ \t]*:[ \t]*)"(?:\\.|[^"\\\r\n])*"',
        r'\g<1>"[REDACTED]"',
        message,
    )
    message = re.sub(
        r"(?i)(\bX-API-Key[ \t]*:[ \t]*)[^\r\n]+",
        r"\g<1>[REDACTED]",
        message,
    )
    return message.replace("\r", r"\r").replace("\n", r"\n")

class SafeLogFormatter(logging.Formatter):
    """Format log records without exposing raw exception details."""

    def format(self, record: logging.LogRecord) -> str:
        safe_record = copy(record)
        safe_record.msg = sanitize_log_message(record.getMessage())
        safe_record.args = ()
        safe_record.exc_text = None
        safe_record.stack_info = None
        return super().format(safe_record)

    def formatException(self, exc_info) -> str:
        """Keep exception type and frame locations, not messages or source."""
        exc_type, _, traceback = exc_info
        lines = ["Exception: " + (
            exc_type.__name__ if exc_type is not None else "Unknown"
        )]
        while traceback is not None:
            frame = traceback.tb_frame
            lines.append(
                f"  {frame.f_globals.get('__name__', 'unknown')}."
                f"{frame.f_code.co_name}:{traceback.tb_lineno}"
            )
            traceback = traceback.tb_next
        return sanitize_log_message("\n".join(lines))
