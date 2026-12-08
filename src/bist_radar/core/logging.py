"""Logging configuration."""

import logging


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
