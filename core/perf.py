"""
core/perf.py — Lightweight, opt-in performance timing for ZERO.

The timers are always cheap (a few ``perf_counter`` calls). Timings are only
written to the log when ``logging.perf`` is enabled in the config, or when the
logger is at DEBUG level, so there is no noisy output by default.

Typical use::

    trace = PerfTrace("agent.process_input")
    with trace.stage("parse"):
        intent = self.parser.parse(raw_input)
    ...
    trace.log(logger)
"""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Iterable, List, Optional, Tuple

from core.config import config
from logger import logger


def perf_enabled() -> bool:
    """True when per-stage timings should be written to the log."""
    try:
        if config.get("logging.perf", False):
            return True
    except Exception:
        pass
    return logger.isEnabledFor(logging.DEBUG)


class PerfTrace:
    """Collects named stage durations for a single request."""

    def __init__(self, label: str = "request", enabled: Optional[bool] = None):
        self.label = label
        self.enabled = perf_enabled() if enabled is None else enabled
        self.stages: List[Tuple[str, float]] = []
        self._start = time.perf_counter()

    @contextmanager
    def stage(self, name: str):
        """Times a block of code and records it under *name*."""
        begin = time.perf_counter()
        try:
            yield
        finally:
            self.add(name, time.perf_counter() - begin)

    def add(self, name: str, seconds: float) -> None:
        self.stages.append((name, seconds))

    def mark(self, name: str, since: float) -> float:
        """Records ``now - since`` under *name* and returns the timestamp."""
        now = time.perf_counter()
        self.add(name, now - since)
        return now

    @property
    def total(self) -> float:
        return time.perf_counter() - self._start

    def get(self, name: str) -> float:
        for stage_name, seconds in self.stages:
            if stage_name == name:
                return seconds
        return 0.0

    def summary(self) -> str:
        parts = [f"{name}={seconds * 1000:.0f}ms" for name, seconds in self.stages]
        parts.append(f"total={self.total * 1000:.0f}ms")
        return f"{self.label}: " + " ".join(parts)

    def log(self, log=logger, level: int = logging.DEBUG) -> None:
        """Writes the summary when timing is enabled (never by default)."""
        if not self.enabled:
            return
        log.log(level, self.summary())


def perf_log(stage: str, seconds: float, component: str = "",
             level: int = logging.DEBUG) -> None:
    """Logs a single stage timing when timing is enabled."""
    if not perf_enabled():
        return
    prefix = f"{component}:" if component else ""
    logger.log(level, f"perf {prefix}{stage} took {seconds * 1000:.0f}ms")


def format_summary(stages: Iterable[Tuple[str, float]], total: float) -> str:
    """Formats stage timings for display in the CLI (ui.show_timing)."""
    parts = [f"{name} {seconds * 1000:.0f}ms" for name, seconds in stages]
    parts.append(f"total {total * 1000:.0f}ms")
    return " · ".join(parts)
