"""
test_gui.py — Regression tests for the ZERO desktop GUI (v0.7).

Tests verify:
1.  GUI imports resolve without error.
2.  AgentBridge accepts and routes a submission.
3.  Token callback fires correctly and updates the message widget.
4.  Completed responses remain visible after 5 seconds (simulated).
5.  Sending a second message preserves the first exchange.
6.  Loading indicators disappear without removing responses.
7.  AgentBridge rejects duplicate in-flight submissions.
8.  SystemMonitor collects metrics and fires subscriber callbacks.
9.  Chat pane retains message order and count.
10. AgentBridge shuts down cleanly.

These are unit/integration tests and do NOT require a running Ollama instance.
The agent is stubbed out where needed.
"""

import sys
import os
import threading
import time
import unittest

# Add project root to path
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)


# ---------------------------------------------------------------------------
# Helper: minimal fake Tk root that implements after() without an event loop
# ---------------------------------------------------------------------------

class _FakeRoot:
    """Stub Tk root for testing — schedules after() callbacks immediately."""
    def after(self, delay_ms, func=None, *args):
        if func is not None:
            func(*args)


# ===========================================================================
# 1. Import smoke test
# ===========================================================================

class TestGUIImports(unittest.TestCase):
    def test_agent_bridge_importable(self):
        from gui.agent_bridge import AgentBridge
        self.assertTrue(callable(AgentBridge))

    def test_system_monitor_importable(self):
        from gui.system_monitor import SystemMonitor
        self.assertTrue(callable(SystemMonitor))

    def test_app_importable(self):
        # We can't instantiate tk.Tk in a headless test runner, but we CAN
        # import the module and verify key symbols are present.
        import gui.app as app_mod
        self.assertTrue(hasattr(app_mod, "ZeroApp"))
        self.assertTrue(hasattr(app_mod, "AgentBridge"))
        self.assertTrue(hasattr(app_mod, "ChatPane"))
        self.assertTrue(hasattr(app_mod, "AnimatedCore"))


# ===========================================================================
# 2–8. AgentBridge tests (stubbed agent)
# ===========================================================================

class TestAgentBridge(unittest.TestCase):

    def _make_bridge(self):
        from gui.agent_bridge import AgentBridge
        return AgentBridge(tk_root=_FakeRoot())

    # ----- 2. Bridge accepts a submission -----
    def test_submit_accepted_when_idle(self):
        bridge = self._make_bridge()
        event = threading.Event()
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        original = _agent_mod.agent.process_input

        def fake_process(text, status_callback=None, on_token=None):
            event.set()
            return AgentResponse(message="ok", should_continue=True)

        _agent_mod.agent.process_input = fake_process
        try:
            accepted = bridge.submit("hello")
            self.assertTrue(accepted)
            self.assertTrue(event.wait(timeout=5))
        finally:
            _agent_mod.agent.process_input = original
            bridge.shutdown()

    # ----- 3. Token callback fires -----
    def test_on_token_callback_fires(self):
        bridge = self._make_bridge()
        tokens = []
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        original = _agent_mod.agent.process_input

        def fake_process(text, status_callback=None, on_token=None):
            if on_token:
                on_token("Hello ")
                on_token("world!")
            return AgentResponse(message="Hello world!", should_continue=True,
                                 streamed=True)

        _agent_mod.agent.process_input = fake_process
        done = threading.Event()
        try:
            bridge.submit(
                "hi",
                on_token=lambda t: tokens.append(t),
                on_complete=lambda r: done.set(),
            )
            self.assertTrue(done.wait(timeout=5))
            self.assertEqual(tokens, ["Hello ", "world!"])
        finally:
            _agent_mod.agent.process_input = original
            bridge.shutdown()

    # ----- 4. Completed response accessible after 5 seconds -----
    def test_response_persists_after_completion(self):
        bridge = self._make_bridge()
        responses = []
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        original = _agent_mod.agent.process_input
        done = threading.Event()

        def fake_process(text, status_callback=None, on_token=None):
            return AgentResponse(message="Persistent answer.", should_continue=True)

        _agent_mod.agent.process_input = fake_process
        try:
            bridge.submit(
                "question",
                on_complete=lambda r: (responses.append(r.message), done.set()),
            )
            self.assertTrue(done.wait(timeout=5))
            # Simulate "5 seconds later"
            time.sleep(0.1)
            self.assertEqual(responses, ["Persistent answer."])
        finally:
            _agent_mod.agent.process_input = original
            bridge.shutdown()

    # ----- 5. Second message preserves first -----
    def test_second_message_preserves_first(self):
        bridge = self._make_bridge()
        responses = []
        import core.agent as _agent_mod
        from core.agent import AgentResponse
        original = _agent_mod.agent.process_input
        barrier = threading.Barrier(2)

        call_n = [0]
        def fake_process(text, status_callback=None, on_token=None):
            call_n[0] += 1
            return AgentResponse(message=f"response{call_n[0]}", should_continue=True)

        _agent_mod.agent.process_input = fake_process
        done1 = threading.Event()
        done2 = threading.Event()
        try:
            bridge.submit("first",  on_complete=lambda r: (responses.append(r.message), done1.set()))
            self.assertTrue(done1.wait(timeout=5))
            bridge.submit("second", on_complete=lambda r: (responses.append(r.message), done2.set()))
            self.assertTrue(done2.wait(timeout=5))
            self.assertEqual(len(responses), 2)
            self.assertEqual(responses[0], "response1")
            self.assertEqual(responses[1], "response2")
        finally:
            _agent_mod.agent.process_input = original
            bridge.shutdown()

    # ----- 7. Bridge rejects duplicate in-flight submission -----
    def test_duplicate_submission_rejected(self):
        bridge = self._make_bridge()
        import core.agent as _agent_mod
        from core.agent import AgentResponse
        original = _agent_mod.agent.process_input
        gate = threading.Event()

        def slow_process(text, status_callback=None, on_token=None):
            gate.wait(timeout=5)
            return AgentResponse(message="done", should_continue=True)

        _agent_mod.agent.process_input = slow_process
        done = threading.Event()
        try:
            accepted1 = bridge.submit("first", on_complete=lambda r: done.set())
            accepted2 = bridge.submit("second")  # should be rejected
            self.assertTrue(accepted1)
            self.assertFalse(accepted2)
        finally:
            gate.set()
            done.wait(timeout=5)
            _agent_mod.agent.process_input = original
            bridge.shutdown()

    # ----- 10. Bridge shuts down cleanly -----
    def test_shutdown_clean(self):
        bridge = self._make_bridge()
        bridge.shutdown()
        # No exception = pass


# ===========================================================================
# 8. SystemMonitor tests
# ===========================================================================

class TestSystemMonitor(unittest.TestCase):

    def test_collects_metrics(self):
        from gui.system_monitor import SystemMonitor
        root = _FakeRoot()
        mon = SystemMonitor(root, poll_interval=1.0)
        metrics = mon._collect()
        # At minimum, keys must be present (values may be None if psutil unavailable)
        expected_keys = {
            "cpu_percent", "ram_percent", "battery_percent",
            "network_connected", "ollama_ok",
        }
        self.assertTrue(expected_keys.issubset(metrics.keys()))

    def test_subscriber_callback_fires(self):
        from gui.system_monitor import SystemMonitor
        root = _FakeRoot()
        mon = SystemMonitor(root, poll_interval=99.0)  # long interval so no auto-poll
        received = []
        mon.subscribe(lambda m: received.append(m))
        # Manually trigger one poll cycle
        metrics = mon._collect()
        mon._latest = metrics
        # Simulate _loop delivering to subscribers via root.after (which is sync here)
        for cb in mon._callbacks:
            root.after(0, lambda c=cb, m=metrics: c(m))
        self.assertEqual(len(received), 1)
        self.assertIn("cpu_percent", received[0])

    def test_subscriber_callback_runs_on_tk_main_thread(self):
        if not TestChatPane._can_use_tk():
            self.skipTest("No display available for tkinter tests.")
        import tkinter as tk
        from gui.system_monitor import SystemMonitor
        root = tk.Tk()
        root.withdraw()
        monitor = SystemMonitor(root, poll_interval=1.0)
        main_thread = threading.get_ident()
        received = []
        complete = threading.Event()
        monitor.subscribe(lambda metrics: (received.append(threading.get_ident()), complete.set()))
        try:
            monitor.start()
            deadline = time.monotonic() + 4
            while not complete.is_set() and time.monotonic() < deadline:
                root.update()
                time.sleep(0.01)
            self.assertTrue(complete.is_set(), "Timed out waiting for system metrics")
            self.assertEqual(received, [main_thread])
        finally:
            monitor.stop()
            root.destroy()


# ===========================================================================
# 9. ChatPane widget tests (requires display — skipped in headless)
# ===========================================================================

class TestChatPane(unittest.TestCase):

    @classmethod
    def _can_use_tk(cls) -> bool:
        try:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            r.destroy()
            return True
        except Exception:
            return False

    def setUp(self):
        if not self._can_use_tk():
            self.skipTest("No display available for tkinter tests.")

    def test_message_order_preserved(self):
        import tkinter as tk
        from gui.app import ChatPane
        root = tk.Tk()
        root.withdraw()
        try:
            pane = ChatPane(root)
            m1 = pane.add_message("user", "Hello")
            m2 = pane.add_message("assistant", "Hi there")
            m3 = pane.add_message("user", "How are you?")
            msgs = pane.get_all()
            self.assertEqual(len(msgs), 3)
            self.assertEqual(msgs[0].get_text(), "Hello")
            self.assertEqual(msgs[1].get_text(), "Hi there")
            self.assertEqual(msgs[2].get_text(), "How are you?")
        finally:
            root.destroy()

    def test_streaming_append_retains_text(self):
        """Test 6: rerenders/appends do not erase prior content."""
        import tkinter as tk
        from gui.app import ChatPane
        root = tk.Tk()
        root.withdraw()
        try:
            pane = ChatPane(root)
            msg = pane.add_message("assistant", "")
            msg.append("Hello ")
            msg.append("world!")
            self.assertEqual(msg.get_text(), "Hello world!")
            self.assertEqual(
                msg._txt.get("1.0", "end-1c"), "Hello world!",
            )
        finally:
            root.destroy()

    def test_loading_indicator_removal_preserves_response(self):
        """Test 7: a status message can be replaced without losing the assistant bubble."""
        import tkinter as tk
        from gui.app import ChatPane
        root = tk.Tk()
        root.withdraw()
        try:
            pane = ChatPane(root)
            ai_msg = pane.add_message("assistant", "")
            # Simulate streaming
            ai_msg.append("Thinking...")
            # Simulate completion (overwrite)
            ai_msg.set_text("Final answer.")
            self.assertEqual(ai_msg.get_text(), "Final answer.")
            self.assertEqual(len(pane.get_all()), 1)
        finally:
            root.destroy()

    def test_long_wrapped_paragraph_expands_height(self):
        """Wrapped single-paragraph text must expand height beyond 1 line."""
        import tkinter as tk
        from gui.app import ChatPane
        root = tk.Tk()
        root.geometry("600x400")
        root.withdraw()
        try:
            pane = ChatPane(root)
            pane.pack(fill=tk.BOTH, expand=True)
            root.update()
            long_text = "word " * 120  # single logical line, wraps into multiple display lines
            msg = pane.add_message("assistant", long_text.strip())
            root.update()
            msg.refresh_height()
            self.assertGreater(int(msg._txt.cget("height")), 1)
        finally:
            root.destroy()

    def test_minimize_width_ignored_and_restore_reflows(self):
        """Minimized 1px configure events must not squish _win_id width."""
        import tkinter as tk
        from types import SimpleNamespace
        from gui.app import ChatPane
        root = tk.Tk()
        root.geometry("600x400")
        root.withdraw()
        try:
            pane = ChatPane(root)
            pane.pack(fill=tk.BOTH, expand=True)
            pane.add_message("assistant", "Hello world " * 20)
            root.update()
            pane._on_canvas_configure(SimpleNamespace(width=550))
            self.assertEqual(pane._last_canvas_width, 550)
            # Simulate minimize (width=1)
            pane._on_canvas_configure(SimpleNamespace(width=1))
            self.assertEqual(pane._last_canvas_width, 550)
        finally:
            root.destroy()

    def test_chat_column_is_centered_and_capped_on_wide_windows(self):
        import tkinter as tk
        from types import SimpleNamespace
        from gui.app import ChatPane

        root = tk.Tk()
        root.withdraw()
        try:
            pane = ChatPane(root)
            pane._on_canvas_configure(SimpleNamespace(width=1500))
            self.assertEqual(
                float(pane._canvas.itemcget(pane._win_id, "width")),
                pane.MAX_CONTENT_WIDTH,
            )
            self.assertEqual(
                pane._canvas.coords(pane._win_id)[0],
                (1500 - pane.MAX_CONTENT_WIDTH) // 2,
            )
            pane._on_canvas_configure(SimpleNamespace(width=700))
            self.assertEqual(
                float(pane._canvas.itemcget(pane._win_id, "width")), 700,
            )
            self.assertEqual(pane._canvas.coords(pane._win_id)[0], 0)
        finally:
            root.destroy()

    def test_mousewheel_bound_on_message_children_and_safe(self):
        """Mousewheel events on message widgets return 'break' and do not crash."""
        import tkinter as tk
        from types import SimpleNamespace
        from gui.app import ChatPane
        root = tk.Tk()
        root.geometry("600x400")
        root.withdraw()
        try:
            pane = ChatPane(root)
            pane.pack(fill=tk.BOTH, expand=True)
            msg = pane.add_message("assistant", "Line\n" * 5)
            root.update()
            self.assertTrue(msg._txt.bind("<MouseWheel>"))
            res = pane._on_mousewheel(SimpleNamespace(delta=-120))
            self.assertEqual(res, "break")
            res2 = pane._on_mousewheel(SimpleNamespace(delta=-30))
            self.assertEqual(res2, "break")
        finally:
            root.destroy()

    def test_scrollbar_uses_dark_thumb_only_when_content_overflows(self):
        import tkinter as tk
        from gui.app import C, ChatPane
        root = tk.Tk()
        root.geometry("600x400")
        root.withdraw()
        try:
            pane = ChatPane(root)
            pane.pack(fill=tk.BOTH, expand=True)
            root.update()
            pane._update_scrollbar("0.0", "1.0")
            self.assertEqual(pane._scrollbar_canvas.find_withtag("scroll-thumb"), ())
            pane._update_scrollbar("0.0", "0.5")
            thumb = pane._scrollbar_canvas.find_withtag("scroll-thumb")
            self.assertEqual(len(thumb), 1)
            self.assertEqual(
                pane._scrollbar_canvas.itemcget(thumb[0], "fill"), C["cyan_dim"],
            )
        finally:
            root.destroy()

    def test_remove_message_cleans_placeholder(self):
        import tkinter as tk
        from gui.app import ChatPane
        root = tk.Tk()
        root.withdraw()
        try:
            pane = ChatPane(root)
            msg = pane.add_message("assistant", "")
            self.assertEqual(len(pane.get_all()), 1)
            pane.remove_message(msg)
            self.assertEqual(len(pane.get_all()), 0)
        finally:
            root.destroy()


# ===========================================================================
# 10. Message Lifecycle & Composer Regression Tests (v0.7.1)
# ===========================================================================

class TestMessageLifecycleAndRegression(unittest.TestCase):
    @classmethod
    def _can_use_tk(cls) -> bool:
        try:
            import tkinter as tk
            r = tk.Tk()
            r.withdraw()
            r.destroy()
            return True
        except Exception:
            return False

    def setUp(self):
        if not self._can_use_tk():
            self.skipTest("No display available for tkinter tests.")
        from gui.app import ZeroApp
        self.app = ZeroApp()
        self.app.withdraw()

    def tearDown(self):
        try:
            self.app._on_close()
        except Exception:
            pass

    def _wait_for_idle(self, timeout: float = 3.0) -> None:
        t0 = time.time()
        while self.app._composer._busy and time.time() - t0 < timeout:
            self.app.update()
            time.sleep(0.01)
        self.assertFalse(self.app._composer._busy, "Timed out waiting for composer to become idle")

    # Scenario 1: Send first message, complete it, verify second can be sent
    def test_first_message_completed_allows_second_message(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        sent = []
        orig = _agent_mod.agent.process_input
        _agent_mod.agent.process_input = lambda t, status_callback=None, on_token=None: (
            sent.append(t), AgentResponse(message=f"answer: {t}", should_continue=True)
        )[1]
        try:
            self.app._composer.set_text("First question")
            self.app._composer._send()
            self._wait_for_idle()

            self.app._composer.set_text("Second question")
            self.app._composer._send()
            self._wait_for_idle()

            self.assertEqual(sent, ["First question", "Second question"])
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 2: Send three consecutive messages successfully
    def test_three_consecutive_messages(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        sent = []
        orig = _agent_mod.agent.process_input
        _agent_mod.agent.process_input = lambda t, status_callback=None, on_token=None: (
            sent.append(t), AgentResponse(message=f"resp {t}", should_continue=True)
        )[1]
        try:
            for i in range(1, 4):
                self.app._composer.set_text(f"Message {i}")
                self.app._composer._send()
                self._wait_for_idle()

            self.assertEqual(sent, ["Message 1", "Message 2", "Message 3"])
            bubbles = [b.get_text() for b in self.app._chat_pane.get_all() if b._role == "user"]
            self.assertEqual(bubbles, ["Message 1", "Message 2", "Message 3"])
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 3: Verify send button and keyboard submission recover after completion
    def test_send_button_and_keyboard_recovery(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        orig = _agent_mod.agent.process_input
        sent = []
        _agent_mod.agent.process_input = lambda t, status_callback=None, on_token=None: (
            sent.append(t), AgentResponse(message="ok", should_continue=True)
        )[1]
        try:
            # Send via button click
            self.app._composer.set_text("Via send button")
            self.app._composer._send()
            self.assertTrue(self.app._composer._busy)
            self.assertEqual(self.app._composer._btn.cget("state"), "disabled")
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            self.assertEqual(self.app._composer._btn.cget("state"), "normal")

            # Send via Return key
            self.app._composer.set_text("Via return key")
            res = self.app._composer._on_return(None)
            self.assertEqual(res, "break")
            self._wait_for_idle()
            self.assertEqual(sent, ["Via send button", "Via return key"])

            # Shift+Return inserts newline without submitting
            self.app._composer.set_text("Multi\nline")
            shift_res = self.app._composer._on_shift_return(None)
            self.assertIsNone(shift_res)
            self.assertFalse(self.app._composer._busy)
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 4: Simulate agent exception and verify composer becomes usable again
    def test_agent_exception_recovery(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        from gui.app import STATE_IDLE
        orig = _agent_mod.agent.process_input

        def failing_process(t, status_callback=None, on_token=None):
            raise RuntimeError("Simulated agent pipeline failure")

        _agent_mod.agent.process_input = failing_process
        try:
            self.app._composer.set_text("Failing request")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            self.assertEqual(self.app._core_state, STATE_IDLE)

            # Subsequent submission recovers and succeeds
            _agent_mod.agent.process_input = lambda t, status_callback=None, on_token=None: (
                AgentResponse(message="Recovered successfully", should_continue=True)
            )
            self.app._composer.set_text("Recovery request")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            bubbles = self.app._chat_pane.get_all()
            self.assertIn("Recovered successfully", bubbles[-1].get_text())
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 5: Simulate Ollama / provider error and verify recovery
    def test_provider_error_recovery(self):
        import core.agent as _agent_mod
        from gui.app import STATE_IDLE
        import httpx
        orig = _agent_mod.agent.process_input

        def provider_fail(t, status_callback=None, on_token=None):
            raise httpx.ConnectError("Ollama connection refused at http://127.0.0.1:11434")

        _agent_mod.agent.process_input = provider_fail
        try:
            self.app._composer.set_text("Will fail with provider error")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            self.assertEqual(self.app._core_state, STATE_IDLE)
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 6: Simulate timeout or failed worker callback
    def test_worker_callback_failure_recovery(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        orig = _agent_mod.agent.process_input

        def faulty_callback_process(t, status_callback=None, on_token=None):
            if on_token:
                on_token("token_1")
            return AgentResponse(message="Completed answer", should_continue=True)

        _agent_mod.agent.process_input = faulty_callback_process
        try:
            self.app._composer.set_text("Callback test")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 7: Verify empty or whitespace message is rejected
    def test_empty_message_rejected(self):
        sent = []
        orig_send = self.app._on_user_send
        self.app._on_user_send = lambda t: sent.append(t)
        try:
            for empty_input in ("", "   ", "\t\n  \n"):
                self.app._composer.set_text(empty_input)
                self.app._composer._send()
                self.assertEqual(len(sent), 0)
                self.assertFalse(self.app._composer._busy)
        finally:
            self.app._on_user_send = orig_send

    # Scenario 8: Verify duplicate submissions are blocked while request is running
    def test_duplicate_submissions_blocked_while_busy(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        orig = _agent_mod.agent.process_input
        gate = threading.Event()

        def slow_process(t, status_callback=None, on_token=None):
            gate.wait(timeout=5)
            return AgentResponse(message="Slow finished", should_continue=True)

        _agent_mod.agent.process_input = slow_process
        try:
            self.app._composer.set_text("Initial in-flight request")
            self.app._composer._send()
            self.assertTrue(self.app._composer._busy)

            # Attempt multiple duplicate submissions while busy
            self.app._composer.set_text("Spam while busy")
            self.app._composer._send()
            ret = self.app._composer._on_return(None)
            self.assertEqual(ret, "break")

            # Direct bridge submission is also rejected
            rejected = self.app._bridge.submit("Direct submission")
            self.assertFalse(rejected)

            # Release gate and verify completion
            gate.set()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
        finally:
            gate.set()
            _agent_mod.agent.process_input = orig

    # Scenario 9: Verify successful streaming response restores idle state
    def test_successful_streaming_response_restores_idle(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        from gui.app import STATE_IDLE
        orig = _agent_mod.agent.process_input
        tokens = ["Streamed", " ", "response", " ", "content", "!"]

        def stream_process(t, status_callback=None, on_token=None):
            if on_token:
                for tok in tokens:
                    on_token(tok)
            return AgentResponse(message="".join(tokens), should_continue=True, streamed=True)

        _agent_mod.agent.process_input = stream_process
        try:
            self.app._composer.set_text("Stream question")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            self.assertEqual(self.app._core_state, STATE_IDLE)
            bubbles = self.app._chat_pane.get_all()
            self.assertEqual(bubbles[-1].get_text(), "Streamed response content!")
        finally:
            _agent_mod.agent.process_input = orig

    # Scenario 10: Verify exception during rendering does not permanently lock interface
    def test_exception_during_rendering_does_not_lock_gui(self):
        from core.agent import AgentResponse
        import core.agent as _agent_mod
        from gui.app import STATE_IDLE
        orig = _agent_mod.agent.process_input

        def faulty_special(t, status_callback=None, on_token=None):
            return AgentResponse(message="faulty", special="legacy", data=None, should_continue=True)

        _agent_mod.agent.process_input = faulty_special
        try:
            self.app._composer.set_text("Faulty rendering request")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
            self.assertEqual(self.app._core_state, STATE_IDLE)

            # Verify composer is immediately usable again
            _agent_mod.agent.process_input = lambda t, status_callback=None, on_token=None: (
                AgentResponse(message="Normal answer", should_continue=True)
            )
            self.app._composer.set_text("Follow-up question")
            self.app._composer._send()
            self._wait_for_idle()
            self.assertFalse(self.app._composer._busy)
        finally:
            _agent_mod.agent.process_input = orig


# ===========================================================================
# 11. Terminal still importable
# ===========================================================================

class TestTerminalPreserved(unittest.TestCase):
    def test_main_importable(self):
        import importlib
        spec = importlib.util.find_spec("main")
        self.assertIsNotNone(spec)

    def test_terminal_module_importable(self):
        import terminal
        self.assertTrue(callable(terminal.get_user_input))


# ===========================================================================
# 12. Ctrl+Space hotkey registration (module-level, not runtime)
# ===========================================================================

class TestHotkeyModule(unittest.TestCase):
    def test_hotkey_module_importable(self):
        import hotkeys
        self.assertTrue(callable(hotkeys.start_hotkey_listener))


# ===========================================================================
# 13. Existing unit tests — run them from here too
# ===========================================================================

class TestExistingUnitTests(unittest.TestCase):
    def _run_module(self, module_name: str):
        import importlib
        try:
            mod = importlib.import_module(module_name)
        except ImportError as e:
            self.skipTest(f"Cannot import {module_name}: {e}")
        loader = unittest.TestLoader()
        suite  = loader.loadTestsFromModule(mod)
        result = unittest.TestResult()
        suite.run(result)
        errors = result.errors + result.failures
        if errors:
            self.fail(
                f"{module_name} had {len(errors)} failure(s):\n" +
                "\n".join(msg for _, msg in errors)
            )

    def test_core_ai_unit_tests(self):
        self._run_module("test_core_ai")

    def test_ollama_provider_unit_tests(self):
        self._run_module("test_ollama_provider")

    def test_filetypes_unit_tests(self):
        self._run_module("test_filetypes")


# ===========================================================================
# 14. Landing and conversation states (requires display)
# ===========================================================================

class TestRedesignedGUIStates(unittest.TestCase):
    @classmethod
    def _can_use_tk(cls) -> bool:
        try:
            import tkinter as tk
            root = tk.Tk()
            root.withdraw()
            root.destroy()
            return True
        except Exception:
            return False

    def setUp(self):
        if not self._can_use_tk():
            self.skipTest("No display available for tkinter tests.")
        from gui.app import ZeroApp
        self.app = ZeroApp()
        self.app.withdraw()

    def tearDown(self):
        try:
            self.app._on_close()
        except Exception:
            pass

    def test_idle_starts_on_clean_landing_screen(self):
        self.assertEqual(self.app._view_mode, "landing")
        self.assertEqual(self.app._chat_pane.get_all(), [])
        self.assertEqual(self.app._hero_frame.winfo_manager(), "grid")
        self.assertEqual(self.app._conversation_frame.winfo_manager(), "")
        self.assertEqual(self.app._hero_title.cget("text"), "Make room\nfor the big stuff.")
        self.assertEqual(len(self.app._action_rows), 3)
        self.assertEqual(self.app._sys_panel.winfo_manager(), "grid")

    def test_sidebar_uses_rendered_vector_icons(self):
        import tkinter as tk

        self.assertEqual(set(self.app._nav._icons), {
            "new_chat", "chat", "history", "status", "settings", "about",
        })
        for icon in self.app._nav._icons.values():
            self.assertIsInstance(icon, tk.Canvas)
            self.assertTrue(icon.find_all())

    def test_quick_start_row_prefills_composer_without_sending(self):
        self.app.deiconify()
        self.app.update()
        self.app._action_rows[0].event_generate("<Button-1>")
        self.app.update()
        self.assertEqual(self.app._composer.get_text(), "Find my recent documents")
        self.assertFalse(self.app._composer._busy)
        self.assertEqual(self.app._chat_pane.get_all(), [])

    def test_system_quick_action_opens_live_monitor(self):
        self.app.deiconify()
        self.app.update()
        self.app._action_rows[2].event_generate("<Button-1>")
        self.app.update()
        self.assertEqual(self.app._current_view, "status")
        self.assertEqual(self.app._system_view.winfo_manager(), "grid")

    def test_animated_core_has_orbits_satellites_and_pulse(self):
        from unittest.mock import patch
        with patch("gui.app._prefers_reduced_motion", return_value=False):
            self.app._core.start()
            try:
                self.assertGreaterEqual(
                    len(self.app._core.find_withtag("motion")), 8,
                )
            finally:
                self.app._core.stop()

    def test_activity_pulse_tracks_work_and_stops_when_hidden(self):
        from unittest.mock import patch
        from gui.app import STATE_IDLE, STATE_THINKING, STATE_TOOL

        pulse = self.app._activity_pulse
        with patch("gui.app._prefers_reduced_motion", return_value=False):
            pulse.set_visible(True)
            pulse.set_state(STATE_THINKING)
            self.assertIsNotNone(pulse._after_id)
            self.assertGreater(len(pulse.find_all()), 1)

            pulse.set_state(STATE_TOOL)
            self.assertIsNotNone(pulse._after_id)
            pulse.set_visible(False)
            self.assertIsNone(pulse._after_id)

            pulse.set_visible(True)
            pulse.set_state(STATE_IDLE)
            self.assertIsNone(pulse._after_id)

    def test_activity_pulse_respects_reduced_motion(self):
        from unittest.mock import patch
        from gui.app import STATE_THINKING

        pulse = self.app._activity_pulse
        with patch("gui.app._prefers_reduced_motion", return_value=True):
            pulse.set_visible(True)
            pulse.set_state(STATE_THINKING)
        self.assertIsNone(pulse._after_id)
        self.assertEqual(len(pulse.find_all()), 1)

    def test_activity_motion_stops_when_app_is_hidden(self):
        from unittest.mock import patch
        from gui.app import STATE_IDLE, STATE_THINKING

        self.app.deiconify()
        self.app.update()
        self.app._bridge.submit = lambda *args, **kwargs: True
        with patch("gui.app._prefers_reduced_motion", return_value=False):
            self.app._on_user_send("Working")
            self.assertEqual(self.app._core._running, False)
            self.assertIsNotNone(self.app._activity_pulse._after_id)

            self.app.withdraw()
            self.app.update()
            self.assertIsNone(self.app._activity_pulse._after_id)
            self.assertFalse(self.app._core._running)
            self.app._reset_to_idle()

    def test_first_message_switches_to_conversation_without_blocking(self):
        self.app._bridge.submit = lambda *args, **kwargs: True
        self.app._on_user_send("Hello ZERO")

        self.assertEqual(self.app._view_mode, "conversation")
        self.assertEqual(self.app._hero_frame.winfo_manager(), "")
        self.assertEqual(self.app._conversation_frame.winfo_manager(), "grid")
        self.assertEqual(
            [message.get_text() for message in self.app._chat_pane.get_all()],
            ["Hello ZERO", ""],
        )
        self.app._reset_to_idle()

    def test_system_panel_marks_unavailable_battery_as_unavailable(self):
        self.app._sys_panel.update_metrics({
            "cpu_percent": 23,
            "ram_percent": 61,
            "battery_percent": None,
            "battery_charging": None,
        })

        self.assertEqual(self.app._sys_panel._values["cpu"].get(), "23%")
        self.assertEqual(self.app._sys_panel._values["ram"].get(), "61%")
        self.assertEqual(self.app._sys_panel._values["battery"].get(), "N/A")
        self.assertIsNone(self.app._sys_panel._percentages["battery"])

    def test_system_monitor_view_formats_live_snapshot_values(self):
        self.app._system_view.update_metrics({
            "cpu_percent": 42,
            "ram_percent": 62,
            "ram_used_gb": 4.8,
            "ram_total_gb": 7.7,
            "battery_percent": 35,
            "battery_charging": True,
            "network_connected": True,
            "ollama_ok": False,
            "ollama_model": "qwen2.5:1.5b",
        })

        self.assertEqual(self.app._system_view._metric_values["cpu"].get(), "42%")
        self.assertEqual(self.app._system_view._metric_values["ram"].get(), "62%")
        self.assertEqual(
            self.app._system_view._metric_details["ram"].get(),
            "4.8 GB used · 2.9 GB available",
        )
        self.assertEqual(self.app._system_view._metric_details["battery"].get(), "Charging")
        self.assertEqual(
            self.app._system_view._signal_values["network"].get(), "INTERFACE UP",
        )
        self.assertTrue(self.app._system_view._updated_var.get().startswith("Updated "))

    def test_system_monitor_view_distinguishes_offline_and_unavailable(self):
        from core.config import config
        provider = config.get("ai.provider")
        try:
            config.set("ai.provider", "ollama")
            self.app._system_view.update_metrics({
                "network_connected": False,
                "ollama_ok": False,
            })
            self.assertEqual(
                self.app._system_view._signal_values["network"].get(), "OFFLINE",
            )
            self.assertEqual(
                self.app._system_view._signal_values["ollama"].get(), "OFFLINE",
            )

            self.app._system_view.update_metrics({})
            self.assertEqual(self.app._system_view._metric_values["cpu"].get(), "—")
            self.assertEqual(self.app._system_view._metric_values["battery"].get(), "N/A")
            self.assertEqual(
                self.app._system_view._signal_values["network"].get(), "UNAVAILABLE",
            )
        finally:
            config.set("ai.provider", provider)

    def test_history_search_and_open_rehydrates_saved_turns(self):
        import tkinter as tk
        from core.context import ConversationTurn, context_manager
        sources = [{
            "title": "Python documentation",
            "domain": "docs.python.org",
            "url": "https://docs.python.org/3/",
            "published_date": "2026-03-04",
            "support_note": "Retrieved webpage excerpt",
        }]
        turns = [
            ConversationTurn("user", "Summarize the project changes", timestamp=1000),
            ConversationTurn(
                "assistant", "The saved project summary.", timestamp=1060,
                sources=sources, sources_requested=True,
            ),
        ]
        existing_turns = context_manager.conversation.turns
        try:
            context_manager.conversation.turns = turns
            self.app._refresh_history_view()
            self.app._history_view._search_var.set("saved project")
            self.assertEqual(self.app._history_view._count_var.get(), "1 SAVED")
            self.app._history_view._search_var.set("no matching message")
            self.assertEqual(self.app._history_view._count_var.get(), "0 MATCHES")
            self.app._history_view._search_var.set("")
            open_button = next(
                child for child in self.app._history_view._preview_card.winfo_children()
                if isinstance(child, tk.Button)
            )
            open_button.invoke()

            self.assertEqual(self.app._view_mode, "conversation")
            self.assertEqual(
                [message.get_text() for message in self.app._chat_pane.get_all()],
                ["Summarize the project changes", "The saved project summary."],
            )
            assistant_message = self.app._chat_pane.get_all()[1]
            self.assertEqual(assistant_message._sources, sources)
            self.assertTrue(assistant_message._sources_expanded)
            self.assertEqual(assistant_message._sources_details.winfo_manager(), "pack")
        finally:
            context_manager.conversation.turns = existing_turns

    def test_source_disclosure_is_hidden_until_verified_sources_are_attached(self):
        message = self.app._chat_pane.add_message("assistant", "The answer is ready.")
        self.assertEqual(message._sources_host.winfo_manager(), "")

        message.set_sources([{
            "title": "Unsafe link",
            "url": "javascript:alert(1)",
        }])
        self.assertEqual(message._sources_host.winfo_manager(), "")

        message.set_sources([{
            "title": "Python documentation",
            "domain": "docs.python.org",
            "url": "https://docs.python.org/3/",
            "support_note": "Retrieved webpage excerpt",
        }])
        self.assertEqual(message._sources_host.winfo_manager(), "pack")
        self.assertEqual(message._sources_toggle.cget("text"), "View sources")
        message._sources_toggle.invoke()
        self.assertEqual(message._sources_toggle.cget("text"), "Hide sources")
        self.assertEqual(message._sources_details.winfo_manager(), "pack")
        message.set_sources([])
        self.assertEqual(message._sources_host.winfo_manager(), "")

    def test_source_links_open_in_the_system_browser(self):
        from unittest.mock import patch
        from gui.app import ChatMessage

        with patch("webbrowser.open", return_value=True) as open_browser:
            ChatMessage._open_external_source("https://docs.python.org/3/")

        open_browser.assert_called_once_with("https://docs.python.org/3/", new=2)
    def test_sphere_retains_static_art_when_animation_stops(self):
        self.app._core.start()
        self.app._core.set_state("tool")
        self.app._core.stop()

        self.assertFalse(self.app._core._running)
        self.assertGreater(len(self.app._core.find_withtag("scene")), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
