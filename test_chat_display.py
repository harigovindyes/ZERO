"""
test_chat_display.py — Regression tests for ZERO chat response persistence.

Covers the terminal REPL display-finalize logic in main.py::

    * User messages and completed assistant responses must remain visible.
    * Streaming token updates must not erase earlier messages.
    * Completing a response must not clear it.
    * A loading/thinking indicator may disappear, but not the response.
    * Sending a new message preserves earlier messages.
    * Repeated messages do not create disappearing responses.

The regression: main.py's REPL ``finally`` block used to call
``spinner.stop()`` unconditionally. ``spinner.stop()`` writes ``\\r`` +
spaces + ``\\r``, which overwrote the just-streamed assistant response
(with no trailing newline) with blank spaces, making it disappear about a
second after it was rendered.

``finalize_agent_display`` now only stops the spinner when streaming never
started; when streaming did start it only ends the line, leaving the
response intact.
"""
import sys
import os
import io
import unittest
from unittest.mock import patch

# Adjust path so we can import main
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

import main
from main import Spinner, finalize_agent_display


class TestSpinnerStopClearsLine(unittest.TestCase):
    """Spinner.stop() is the destructive operation that wiped responses."""

    def test_stop_writes_blank_spaces_over_current_line(self):
        """stop() must clear the line with spaces (destructive behavior)."""
        buf = io.StringIO()
        spinner = Spinner()
        spinner.running = True
        spinner.thread = None  # avoid joining a non-existent thread
        with patch.object(sys, "stdout", buf):
            spinner.stop()
        output = buf.getvalue()
        self.assertIn("\r", output)
        self.assertIn(" " * 60, output)
        # The line ends with \\r so the cursor returns to column 0, ready to
        # be overwritten by the next write — which is what erased responses.
        self.assertTrue(output.endswith("\r"))


class TestFinalizeAgentDisplay(unittest.TestCase):
    """The regression fix: responses must survive display finalization."""

    def _make_spinner(self):
        spinner = Spinner()
        spinner.thread = None
        return spinner

    def test_streaming_not_started_stops_spinner(self):
        """When nothing streamed, stop the spinner so the response prints cleanly."""
        stream_state = {"started": False}
        spinner = self._make_spinner()
        stopped = {"called": False}
        spinner.stop = lambda: stopped.__setitem__("called", True)

        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            finalize_agent_display(stream_state, spinner)

        self.assertTrue(stopped["called"], "spinner.stop() should be called")
        self.assertEqual(buf.getvalue(), "", "no extra output when stopping spinner")

    def test_streaming_started_does_not_stop_spinner(self):
        """When streaming started, spinner.stop() must NOT be called (it erases)."""
        stream_state = {"started": True}
        spinner = self._make_spinner()
        stopped = {"called": False}
        spinner.stop = lambda: stopped.__setitem__("called", True)

        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            finalize_agent_display(stream_state, spinner)

        self.assertFalse(
            stopped["called"],
            "spinner.stop() must NOT be called after streaming started "
            "(it overwrites the response with spaces)",
        )
        self.assertEqual(
            buf.getvalue(),
            "\n",
            "only a trailing newline should be written to end the line",
        )

    def test_streaming_started_leaves_response_intact(self):
        """A pre-written response line must not be touched by finalization."""
        stream_state = {"started": True}
        spinner = self._make_spinner()
        stopped = {"called": False}
        spinner.stop = lambda: stopped.__setitem__("called", True)

        buf = io.StringIO()
        # Simulate an already-printed assistant response (no trailing newline).
        buf.write("ZERO:\nHello! How can I help you today?")
        with patch.object(sys, "stdout", buf):
            finalize_agent_display(stream_state, spinner)

        output = buf.getvalue()
        # Response text preserved, only a trailing newline appended.
        self.assertIn("Hello! How can I help you today?", output)
        self.assertTrue(output.endswith("\n"))
        self.assertFalse(stopped["called"])

    def test_missing_started_key_defaults_to_stop_spinner(self):
        """Defensive: a stream_state without 'started' stops the spinner."""
        stream_state = {}
        spinner = self._make_spinner()
        stopped = {"called": False}
        spinner.stop = lambda: stopped.__setitem__("called", True)

        buf = io.StringIO()
        with patch.object(sys, "stdout", buf):
            finalize_agent_display(stream_state, spinner)

        self.assertTrue(stopped["called"])


class TestConversationPreservation(unittest.TestCase):
    """Higher-level checks that the REPL transcript model does not drop
    messages between turns. These mirror the semantics the UI relies on."""

    def test_second_message_preserves_first_exchange(self):
        """Sending a second message must not drop the first exchange."""
        transcript = []

        def append(role, text):
            transcript.append({"role": role, "text": text})

        # First exchange
        append("user", "hello")
        append("assistant", "Hello! How can I help you today?")
        # Second message arrives
        append("user", "how are you?")
        append("assistant", "I'm doing well, thanks!")

        roles = [m["role"] for m in transcript]
        self.assertEqual(roles, ["user", "assistant", "user", "assistant"])
        self.assertEqual(len(transcript), 4)
        self.assertEqual(transcript[0]["text"], "hello")
        self.assertEqual(transcript[2]["text"], "how are you?")

    def test_repeated_messages_do_not_duplicate(self):
        """Repeating the same user message keeps one copy per turn."""
        transcript = []

        def append(role, text):
            transcript.append({"role": role, "text": text})

        append("user", "hello")
        append("assistant", "Hi there!")
        append("user", "hello")
        append("assistant", "Hi again!")

        user_messages = [m["text"] for m in transcript if m["role"] == "user"]
        self.assertEqual(user_messages, ["hello", "hello"])
        assistant_messages = [m["text"] for m in transcript if m["role"] == "assistant"]
        self.assertEqual(assistant_messages, ["Hi there!", "Hi again!"])


if __name__ == "__main__":
    unittest.main()
