"""
gui/agent_bridge.py — UI-facing adapter between the ZERO agent and the desktop GUI.

Design goals:
  - One submission = one agent request (no duplicate firing).
  - All Ollama/tool calls happen on a worker thread (never the UI thread).
  - Streamed tokens, status updates, and errors are safely dispatched to the
    Tk main thread via an internal thread-safe queue.
  - Worker threads never directly invoke Tkinter methods (avoiding cross-thread
    delays and Tcl thread-safety exceptions).
  - Preserves the existing agent singleton, tool registry, context, and config.
  - Does NOT import terminal REPL, Spinner, or any console-specific code.
"""

from __future__ import annotations

import queue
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
    The bridge dispatches to a background worker thread.
    Callbacks are scheduled onto the Tk event loop via a thread-safe queue
    and drained on the main thread, preventing Tcl thread-safety errors.

    State machine
    -------------
    idle -> processing -> idle
    A new submission is rejected while one is already in progress,
    preventing duplicate requests from double-clicks or Enter spam.
    """

    def __init__(self, tk_root):
        self._root = tk_root
        self._is_real_tk = hasattr(tk_root, "tk")
        self._worker = ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="zero-gui-agent"
        )
        self._lock = threading.Lock()
        self._busy = False
        self._current_task_id = 0
        self._queue: queue.Queue = queue.Queue()
        self._poll_id: Optional[str] = None
        self._stopped = False
        self._in_poll = False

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
            self._current_task_id += 1
            task_id = self._current_task_id

        if self._is_real_tk:
            self._start_polling()

        def _safe(cb, *args, terminal: bool = False):
            if cb is None or self._stopped:
                return
            if self._is_real_tk:
                self._queue.put((cb, args, task_id if terminal else None))
            else:
                if terminal:
                    with self._lock:
                        if self._current_task_id == task_id:
                            self._busy = False
                try:
                    self._root.after(0, lambda: cb(*args))
                except Exception:
                    pass

        def _run():
            try:
                def status_cb(msg: str):
                    _safe(on_status, msg)

                def token_cb(tok: str):
                    try:
                        _safe(on_token, tok)
                    except Exception as e:
                        logger.warning(f"AgentBridge: error delivering token: {e}")

                response = agent.process_input(
                    user_text,
                    status_callback=status_cb,
                    on_token=token_cb,
                )
                _safe(on_complete, response, terminal=True)
            except Exception as exc:
                logger.exception("AgentBridge: unexpected error in worker thread.")
                _safe(on_error, f"Internal error: {exc}", terminal=True)
            finally:
                with self._lock:
                    if self._current_task_id == task_id:
                        self._busy = False

        self._worker.submit(_run)
        return True

    def _drain_queue(self) -> None:
        """Drains and executes all queued callbacks on the main thread."""
        while not self._queue.empty():
            try:
                cb, args, terminal_task_id = self._queue.get_nowait()
            except queue.Empty:
                break
            try:
                if terminal_task_id is not None:
                    with self._lock:
                        if self._current_task_id == terminal_task_id:
                            self._busy = False
                cb(*args)
            except Exception:
                logger.exception("AgentBridge: exception inside callback on main thread.")
            finally:
                self._queue.task_done()

    def _start_polling(self) -> None:
        self._drain_queue()
        if self._poll_id is not None:
            try:
                self._root.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        self._schedule_poll_step()

    def _schedule_poll_step(self) -> None:
        if self._stopped or self._in_poll:
            return
        if self.is_busy or not self._queue.empty():
            try:
                self._in_poll = True
                self._poll_id = self._root.after(20, self._on_poll_tick)
            except Exception:
                self._poll_id = None
            finally:
                self._in_poll = False

    def _on_poll_tick(self) -> None:
        self._poll_id = None
        self._drain_queue()
        self._schedule_poll_step()

    def shutdown(self) -> None:
        """Cleanly shuts down the worker pool on application exit."""
        self._stopped = True
        if self._poll_id is not None:
            try:
                self._root.after_cancel(self._poll_id)
            except Exception:
                pass
            self._poll_id = None
        self._worker.shutdown(wait=False)
        self._drain_queue()
        logger.info("AgentBridge: worker pool shut down.")
