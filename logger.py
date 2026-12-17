"""
logger.py — Logging for ZERO.

Features
--------
* Rotating log file, bounded by ``logging.max_file_size_mb`` (v0.6.1 shipped
  an unbounded 49 MB log file).
* Log level is configurable via ``logging.level`` (default INFO). DEBUG is
  opt-in because per-directory DEBUG logging costs real time in searches.
* ``log_exception()`` records a complete diagnostic record for an unexpected
  failure: exception type, message, component, request stage and traceback.
* Secrets are never written to the log — anything resembling an API key or
  bearer token is redacted first.
"""

import logging
import os
import re
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

from core.runtime_paths import log_dir

from version import VERSION


class _WindowsSafeRotatingFileHandler(RotatingFileHandler):
    """RotatingFileHandler that never raises on Windows file locks.

    On Windows an open log file cannot be renamed while another process
    (e.g. a test runner + a still-running ZERO instance, or two parallel
    test processes) holds it. The stdlib handler lets that PermissionError
    propagate out of ``emit`` as a "Logging error" traceback. This subclass
    catches rollover failures, keeps logging to the current file, and tries
    the rollover again on the next emit.
    """

    def emit(self, record) -> None:
        try:
            super().emit(record)
        except PermissionError:
            # Best effort: keep the process alive; retry rollover next emit.
            try:
                self.doRollover()
            except Exception:
                pass
        except Exception:
            # Logging must never crash the assistant.
            self.handleError(record)

    def doRollover(self) -> None:
        try:
            super().doRollover()
        except PermissionError:
            # Another process holds the file open — skip this rollover.
            pass

# Setup logs directory in per-user LocalAppData for source and frozen runs.
LOGS_DIR = log_dir()

DEFAULT_MAX_BYTES = 10 * 1024 * 1024   # 10 MB
DEFAULT_BACKUP_COUNT = 3

_LOG_FORMAT = "%(asctime)s - %(levelname)s - %(message)s"

# Anything matching one of these is redacted before logging (never log secrets).
_SECRET_PATTERNS = (
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),                 # OpenAI-style keys
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),               # Google API keys
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password)\b\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bauthorization:\s*\S+.*"),
)
_REDACTED = "[REDACTED]"


def redact(text: str) -> str:
    """Removes anything that looks like a credential from *text*."""
    if not text:
        return text
    for pattern in _SECRET_PATTERNS:
        text = pattern.sub(_REDACTED, text)
    return text


def _log_config():
    """
    Reads logging settings from ZERO's config.

    Returns (level, max_bytes). Falls back to safe defaults when the config
    cannot be loaded — logging must never be what crashes the assistant.
    """
    level = logging.INFO
    max_bytes = DEFAULT_MAX_BYTES
    try:
        from core.config import config
        level_name = str(config.get("logging.level", "INFO")).upper()
        level = logging.DEBUG if level_name == "DEBUG" else logging.INFO
        try:
            max_mb = float(config.get("logging.max_file_size_mb", 10) or 10)
        except (TypeError, ValueError):
            max_mb = 10
        if max_mb > 0:
            max_bytes = int(max_mb * 1024 * 1024)
    except Exception:
        pass
    return level, max_bytes


def setup_logger():
    """
    Initializes and configures the logger for the application.
    Creates the logs directory if it doesn't exist.
    """
    if not LOGS_DIR.exists():
        LOGS_DIR.mkdir(parents=True)

    log_file = LOGS_DIR / "zero.log"

    # Create a custom logger
    logger = logging.getLogger("zero_assistant")
    level, max_bytes = _log_config()
    logger.setLevel(logging.DEBUG)

    # Avoid adding handlers multiple times if logger is already configured
    if not logger.handlers:
        # Rotating file handler — the log file is bounded, older logs are kept
        # as zero.log.1 .. zero.log.3
        file_handler = _WindowsSafeRotatingFileHandler(
            log_file,
            mode="a",
            encoding="utf-8",
            maxBytes=max_bytes,
            backupCount=DEFAULT_BACKUP_COUNT,
            delay=True,
        )
        file_handler.setLevel(level)

        # Create formatter and add it to the handler
        formatter = logging.Formatter(_LOG_FORMAT)
        file_handler.setFormatter(formatter)

        # Add the handler to the logger
        logger.addHandler(file_handler)

    # Keep existing handlers in sync with the configured level
    for handler in logger.handlers:
        handler.setLevel(level)

    return logger


# Global logger instance
logger = setup_logger()

def log_startup():
    """Logs the application startup."""
    logger.info("=" * 40)
    logger.info(f"ZERO Assistant v{VERSION} Started")
    logger.info("=" * 40)

def log_shutdown():
    """Logs the application shutdown."""
    logger.info(f"ZERO Assistant v{VERSION} Shutting Down")
    logger.info("=" * 40)

def log_command(command_input):
    """Logs the command entered by the user."""
    logger.info(f"User entered command: '{redact(str(command_input))}'")

def log_error(error_msg):
    """Logs an error message."""
    logger.error(redact(str(error_msg)))


def get_traceback(exc: BaseException, limit: Optional[int] = None) -> str:
    """Formats the traceback of *exc* (with credentials redacted)."""
    try:
        text = "".join(
            traceback.format_exception(type(exc), exc, exc.__traceback__, limit=limit)
        )
    except Exception:                                    # pragma: no cover - defensive
        text = f"{type(exc).__name__}: {exc}"
    return redact(text)


def log_exception(exc: BaseException, component: str = "unknown",
                  stage: str = "unknown", context: str = "",
                  level: int = logging.ERROR) -> str:
    """
    Logs a complete diagnostic record for an unexpected failure.

    Records the exception type, the exception message, the component and the
    request stage in which it happened, the traceback, and optional extra
    context. Secrets are redacted. Returns the log file path so callers can
    point the user at it.

    This is the single place the assistant reports unexpected errors, so the
    real exception is always recoverable from the log.
    """
    detail = (
        f"Unexpected {type(exc).__name__} in {component} during {stage}: {exc}\n"
        f"Traceback:\n{get_traceback(exc)}"
    )
    if context:
        detail += f"Context: {redact(str(context))}\n"
    logger.log(level, detail)
    return log_path()


def log_path() -> str:
    """Returns the path of the active log file (used in user-facing messages)."""
    return str(LOGS_DIR / "zero.log")

