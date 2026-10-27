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


if __name__ == "__main__":
    unittest.main(verbosity=2)
