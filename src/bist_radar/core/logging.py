"""Logging configuration."""

import logging
import re
import sys
from copy import copy
from contextlib import contextmanager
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

    log_format = (
        "%(asctime)s | %(levelname)-8s | "
        "%(name)s | %(funcName)s:%(lineno)d | %(message)s"
    )
    console_handler = SafeStreamHandler()
    console_handler.setFormatter(SafeLogFormatter(log_format))
    file_handler = create_file_handler()

    logging.basicConfig(
        level=levels[level.upper()],
        format=log_format,
        handlers=[console_handler, file_handler],
    )


class SafeHandlerErrors:
    """Never print raw records or exception details on handler failure."""

    def handleError(self, record: logging.LogRecord) -> None:
        try:
            sys.stderr.write("Logging handler failed; record omitted.\n")
        except Exception:
            pass


class SafeStreamHandler(SafeHandlerErrors, logging.StreamHandler):
    """Console handler with a safe error path."""


class SafeRotatingFileHandler(SafeHandlerErrors, RotatingFileHandler):
    """Rotating file handler with a safe error path."""


@contextmanager
def api_logging_context():
    """Use a dedicated stdout handler for application logs during API lifespan."""
    logger = logging.getLogger("bist_radar")
    previous_handlers = logger.handlers[:]
    previous_level = logger.level
    previous_propagate = logger.propagate
    handler = SafeStreamHandler(sys.stdout)
    handler.setFormatter(SafeLogFormatter(
        "%(asctime)s | %(levelname)-8s | "
        "%(name)s | %(funcName)s:%(lineno)d | %(message)s"
    ))
    logger.handlers = [handler]
    logger.setLevel(logging.INFO)
    logger.propagate = False
    try:
        yield
    finally:
        logger.handlers = previous_handlers
        logger.setLevel(previous_level)
        logger.propagate = previous_propagate
        handler.close()


def create_file_handler(directory: Path | None = None) -> RotatingFileHandler:
    """Create a rotating file handler without attaching it to any logger."""
    log_directory = get_log_directory() if directory is None else Path(directory)
    if not log_directory.is_absolute():
        raise ValueError("Log directory must be an absolute path.")

    log_directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    handler = SafeRotatingFileHandler(
        log_directory / "app.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
        delay=True,
    )
    handler.setFormatter(SafeLogFormatter(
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
        try:
            safe_record.msg = sanitize_log_message(record.getMessage())
        except Exception:
            safe_record.msg = "Log formatting failed"
        safe_record.args = ()
        safe_record.exc_text = None
        safe_record.stack_info = None
        return super().format(safe_record)

    def formatException(self, exc_info) -> str:
        """Keep exception types and frame locations, not raw messages."""
        exc_type, exc, traceback = exc_info
        lines = []
        seen = set()
        for _ in range(32):
            if exc is not None:
                if id(exc) in seen:
                    lines.append("Exception chain cycle omitted")
                    break
                seen.add(id(exc))
            lines.append("Exception: " + (
                exc_type.__name__ if exc_type is not None else "Unknown"
            ))
            while traceback is not None:
                frame = traceback.tb_frame
                lines.append(
                    f"  {frame.f_globals.get('__name__', 'unknown')}."
                    f"{frame.f_code.co_name}:{traceback.tb_lineno}"
                )
                traceback = traceback.tb_next
            if exc is None:
                break
            previous = exc.__cause__
            if previous is None and not exc.__suppress_context__:
                previous = exc.__context__
            if previous is None:
                break
            exc = previous
            exc_type = type(exc)
            traceback = exc.__traceback__
        else:
            lines.append("Exception chain limit reached")
        return sanitize_log_message("\n".join(lines))
