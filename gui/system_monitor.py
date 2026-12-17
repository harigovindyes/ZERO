"""
gui/system_monitor.py — Background system-metrics poller for the ZERO desktop UI.

Reads real data from psutil (CPU, RAM, battery, network) and from
the Ollama provider's health check. Polling is intentional and modest
(default 3 s) so it never impacts inference performance.

All collected data is available via the ``latest`` property as a dict.
Subscribers register a callback with ``subscribe()``; the worker queues
snapshots while a timer created on the Tk thread delivers them, keeping all
widget updates on the main thread.

The monitor stops cleanly on ``stop()`` — no threads are leaked.
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Callable, Dict, Any, Optional

try:
    import psutil
    _PSUTIL_OK = True
except ImportError:
    _PSUTIL_OK = False

from logger import logger


class SystemMonitor:
    """
    Lightweight background poller for system metrics.

    Parameters
    ----------
    tk_root      : Tkinter root window (used to schedule main-thread callbacks).
    poll_interval: Seconds between polls (default 3).
    """

    def __init__(self, tk_root, poll_interval: float = 3.0):
        self._root = tk_root
        self._interval = max(1.0, float(poll_interval))
        self._callbacks: list[Callable[[Dict[str, Any]], None]] = []
        self._latest: Dict[str, Any] = self._empty_metrics()
        self._pending: queue.Queue[Dict[str, Any]] = queue.Queue()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._after_id: Optional[str] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def latest(self) -> Dict[str, Any]:
        return dict(self._latest)

    def subscribe(self, cb: Callable[[Dict[str, Any]], None]) -> None:
        """Register *cb* to be called (on the Tk thread) on each poll."""
        self._callbacks.append(cb)

    def start(self) -> None:
        """Start the background polling thread (idempotent)."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name="zero-sysmon",
            daemon=True,
        )
        self._thread.start()
        self._schedule_drain()

    def stop(self) -> None:
        """Signal the polling thread to stop and wait for it."""
        self._stop_event.set()
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except Exception:
                logger.debug("SystemMonitor: unable to cancel pending UI poll.")
            self._after_id = None
        if self._thread:
            self._thread.join(timeout=5.0)

    def _schedule_drain(self) -> None:
        if self._stop_event.is_set() or self._after_id is not None:
            return
        try:
            self._after_id = self._root.after(250, self._drain_pending)
        except Exception:
            logger.exception("SystemMonitor: failed to schedule metrics on the Tk thread.")

    def _drain_pending(self) -> None:
        self._after_id = None
        while True:
            try:
                snapshot = self._pending.get_nowait()
            except queue.Empty:
                break
            for callback in list(self._callbacks):
                try:
                    callback(dict(snapshot))
                except Exception:
                    logger.exception("SystemMonitor: subscriber callback failed.")
            self._pending.task_done()
        self._schedule_drain()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _empty_metrics() -> Dict[str, Any]:
        return {
            "cpu_percent": None,
            "ram_percent": None,
            "ram_used_gb": None,
            "ram_total_gb": None,
            "battery_percent": None,
            "battery_charging": None,
            "network_connected": None,
            "ollama_ok": None,
            "ollama_model": None,
        }

    def _collect(self) -> Dict[str, Any]:
        m = self._empty_metrics()

        if _PSUTIL_OK:
            try:
                m["cpu_percent"] = psutil.cpu_percent(interval=0.5)
            except Exception:
                pass

            try:
                vm = psutil.virtual_memory()
                m["ram_percent"] = vm.percent
                m["ram_used_gb"] = round(vm.used / 1024 ** 3, 1)
                m["ram_total_gb"] = round(vm.total / 1024 ** 3, 1)
            except Exception:
                pass

            try:
                bat = psutil.sensors_battery()
                if bat is not None:
                    m["battery_percent"] = round(bat.percent, 1)
                    m["battery_charging"] = bat.power_plugged
            except Exception:
                pass

            try:
                net = psutil.net_if_stats()
                m["network_connected"] = any(
                    s.isup for s in net.values()
                    if not s.isup is None  # noqa: SIM201
                )
            except Exception:
                pass

        # Ollama health (uses the cached check — 30 s TTL)
        try:
            from core.llm import get_llm_provider
            from core.config import config
            if str(config.get("ai.provider", "none")).lower() == "ollama":
                provider = get_llm_provider()
                ok, _ = provider.check_health(timeout=1.5)
                m["ollama_ok"] = ok
                m["ollama_model"] = config.get("ai.model", "")
            else:
                m["ollama_ok"] = None  # not using Ollama
        except Exception:
            m["ollama_ok"] = False

        return m

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                metrics = self._collect()
                self._latest = metrics
                self._pending.put(dict(metrics))
            except Exception:
                pass  # never crash the monitor thread
            self._stop_event.wait(self._interval)
