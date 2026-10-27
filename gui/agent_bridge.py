"""
gui/agent_bridge.py — UI-facing adapter between the ZERO agent and the desktop GUI.

Design goals:
  - One submission = one agent request (no duplicate firing).
  - All Ollama/tool calls happen on a worker thread (never the UI thread).
  - Streamed tokens, status updates, and errors fire callbacks on the
    Tk main thread via root.after(), so widgets can update safely.
  - Preserves the existing agent singleton, tool registry, context, and config.
  - Does NOT import terminal REPL, Spinner, or any console-specific code.
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from core.agent import agent, AgentResponse
from tools.registration import register_all_tools
from logger import logger

# Ensure tools are registered once (idempotent call)
register_all_tools()


class AgentBridge:
    """
    Wraps ``core.agent.agent`` for GUI consumption.

    Thread model
    ------------
    The caller (Tk main thread) calls ``submit()``.
    The bridge dispatches to a single background worker thread.
    Callbacks are scheduled back onto the Tk event loop with
    ``root.after(0, callback)`` so they run on the main thread.

    State machine
    -------------
    idle -> processing -> idle
    A new submission is rejected while one is already in progress,
    preventing duplicate requests from double-clicks or Enter spam.
    """

    def __init__(self, tk_root):
        self._root = tk_root
        self._worker = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="zero-gui-agent"
        )
        self._lock = threading.Lock()
        self._busy = False

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    @property
    def is_busy(self) -> bool:
        with self._lock:
            return self._busy

    def submit(
        self,
        user_text: str,
        on_status: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None,
        on_complete: Optional[Callable[[AgentResponse], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """
        Submits *user_text* to the agent asynchronously.

        Returns True if the request was accepted, False if another request
        is already in flight (caller should ignore the duplicate submission).

        All callbacks fire on the Tk main thread.
        """
        with self._lock:
            if self._busy:
                logger.warning("AgentBridge: submission rejected -- already processing.")
                return False
            self._busy = True

        # Wrap callbacks so they're safe to call from the worker thread
        def _safe(cb, *args):
            if cb is not None:
                self._root.after(0, lambda: cb(*args))

        def _run():
            try:
                # status_callback fires during processing
                def status_cb(msg: str):
                    _safe(on_status, msg)

                # on_token fires for each streamed chunk
                def token_cb(tok: str):
                    _safe(on_token, tok)

                response = agent.process_input(
                    user_text,
                    status_callback=status_cb,
                    on_token=token_cb,
                )
                _safe(on_complete, response)
            except Exception as exc:
                logger.exception("AgentBridge: unexpected error in worker thread.")
                _safe(on_error, f"Internal error: {exc}")
            finally:
                with self._lock:
                    self._busy = False

        self._worker.submit(_run)
        return True

    def shutdown(self) -> None:
        """Cleanly shuts down the worker pool on application exit."""
        self._worker.shutdown(wait=False)
        logger.info("AgentBridge: worker pool shut down.")
