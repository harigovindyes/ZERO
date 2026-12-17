"""
test_core_ai.py — Tests for ZERO's core AI orchestration, memory, and safety.
"""

import sys
import os
import unittest
from pathlib import Path

# Adjust path so we can import modules
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, ToolRegistry
from core.safety import requires_confirmation, SafetyLevel, get_safety_label
from core.context import ContextManager
from core.agent import Agent, AgentResponse, Intent
from core.config import config


# ------------------------------------------------------------------ #
# Mocks                                                                #
# ------------------------------------------------------------------ #

class MockSafeTool(Tool):
    @property
    def name(self) -> str: return "mock_safe"
    @property
    def description(self) -> str: return "A safe read-only tool."
    @property
    def parameters(self) -> list[ToolParameter]: return []
    @property
    def safety_level(self) -> SafetyLevel: return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        return ToolResult(status=ToolResultStatus.SUCCESS, message="Safe execution.", data="OK")


class MockDestructiveTool(Tool):
    @property
    def name(self) -> str: return "mock_destroy"
    @property
    def description(self) -> str: return "A dangerous tool."
    @property
    def parameters(self) -> list[ToolParameter]: return []
    @property
    def safety_level(self) -> SafetyLevel: return SafetyLevel.DESTRUCTIVE

    def execute(self, **params) -> ToolResult:
        return ToolResult(status=ToolResultStatus.SUCCESS, message="Destroyed.", data="BOOM")


# ------------------------------------------------------------------ #
# Tests                                                                #
# ------------------------------------------------------------------ #

class TestToolRegistry(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(MockSafeTool())

    def test_tool_registration(self):
        self.assertIsNotNone(self.registry.get("mock_safe"))
        
    def test_duplicate_registration_fails(self):
        with self.assertRaises(ValueError):
            self.registry.register(MockSafeTool())

    def test_schema_generation(self):
        schemas = self.registry.get_schemas()
        self.assertEqual(len(schemas), 1)
        self.assertEqual(schemas[0]["name"], "mock_safe")

    def test_execution(self):
        result = self.registry.execute_tool("mock_safe", {})
        self.assertTrue(result.success)
        self.assertEqual(result.data, "OK")


class TestSafetySystem(unittest.TestCase):
    def test_safety_classification(self):
        self.assertFalse(requires_confirmation("mock_safe", SafetyLevel.READ_ONLY))
        self.assertFalse(requires_confirmation("mock_modify", SafetyLevel.MODIFYING))
        self.assertTrue(requires_confirmation("mock_destroy", SafetyLevel.DESTRUCTIVE))
        self.assertTrue(requires_confirmation("mock_crit", SafetyLevel.SYSTEM_CRITICAL))

    def test_hardcoded_destructive_actions(self):
        # Even if tagged as modifying, file_delete is known destructive in safety.py
        self.assertTrue(requires_confirmation("file_delete", SafetyLevel.MODIFYING))


class TestConfirmationFlow(unittest.TestCase):
    def test_confirm_then_yes_executes_pending_action(self):
        registry = ToolRegistry()
        destructive = MockDestructiveTool()
        registry.register(destructive)
        agent = Agent(registry=registry, ctx=ContextManager())

        first = agent._execute_tool_chain(
            [{"tool_name": "mock_destroy", "params": {}}],
            Intent(action="mock_destroy", raw_input="destroy it"),
        )
        self.assertEqual(first.special, "confirm")
        self.assertIsNotNone(agent.pending_confirmation)

        result = agent.process_input("yes")
        self.assertEqual(result.message, "Destroyed.")
        self.assertIsNone(agent.pending_confirmation)

    def test_confirm_then_no_cancels_without_execution(self):
        registry = ToolRegistry()
        destructive = MockDestructiveTool()
        registry.register(destructive)
        agent = Agent(registry=registry, ctx=ContextManager())

        agent.pending_confirmation = {
            "tool_name": "mock_destroy",
            "params": {},
            "expires": 9999999999.0,
        }
        result = agent.process_input("no")
        self.assertEqual(result.message, "Action cancelled.")
        self.assertIsNone(agent.pending_confirmation)


class TestMemorySystem(unittest.TestCase):
    def setUp(self):
        # Use a fresh context manager for testing
        self.ctx = ContextManager()

    def test_conversation_history(self):
        self.ctx.conversation.add_turn("user", "Hello")
        self.ctx.conversation.add_turn("assistant", "Hi there")
        
        history = self.ctx.conversation.get_history()
        self.assertEqual(len(history), 2)
        self.assertEqual(history[0]["role"], "user")
        self.assertEqual(history[1]["content"], "Hi there")

    def test_task_state(self):
        self.assertFalse(self.ctx.task.is_active)
        self.ctx.task.status = "executing"
        self.assertTrue(self.ctx.task.is_active)
        
        self.ctx.task.add_step("mock_safe", {})
        self.assertEqual(len(self.ctx.task.steps), 1)
        
        self.ctx.task.complete_step({"result": "done"})
        self.assertEqual(self.ctx.task.steps[0].status, "completed")

    def test_long_term_memory(self):
        self.ctx.memory.clear()
        self.ctx.memory.add("User likes Python", category="fact")
        self.ctx.memory.add("User prefers Dark Mode", category="preference")
        
        results = self.ctx.memory.search("Python")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].content, "User likes Python")


class TestAgentOrchestration(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.registry.register(MockSafeTool())
        self.registry.register(MockDestructiveTool())
        self.ctx = ContextManager()
        self.agent = Agent(registry=self.registry, ctx=self.ctx)

    def test_intent_parsing_and_fallback(self):
        # Built-in exit intent
        resp = self.agent.process_input("exit")
        self.assertFalse(resp.should_continue)
        
        # Test unknown command -> LLM fallback
        # Force DummyLLMProvider by temporarily overriding the config
        original = config.get("ai.provider", "none")
        config.set("ai.provider", "none")
        try:
            resp = self.agent.process_input("do something weird that is not defined")
            # Since DummyLLMProvider is active, it should return the fallback message
            self.assertTrue(resp.should_continue)
            self.assertIn("configure an AI provider", resp.message)
        finally:
            config.set("ai.provider", original)

    def test_safety_interception(self):
        # Force a route to the destructive tool directly
        intent = Intent(action="mock_destroy")
        
        # Monkeypatch routing to force this tool execution
        self.agent._get_tool_mapping = lambda i: [{"tool_name": "mock_destroy", "params": {}}] if i.action == "mock_destroy" else None
        
        resp = self.agent._route_intent(intent)
        
        # The agent MUST intercept this and return a special "confirm" response
        self.assertEqual(resp.special, "confirm")
        self.assertTrue(resp.should_continue)
        self.assertIn("A dangerous tool", resp.message)


class TestLLMModuleImport(unittest.TestCase):
    """Regression test for NameError: 'Optional' not defined in core/llm.py."""

    def test_llm_module_imports_cleanly(self):
        """core.llm must import without NameError (regression: missing Optional import)."""
        try:
            import importlib
            import core.llm
            importlib.reload(core.llm)
        except NameError as e:
            self.fail(f"core.llm failed to import: {e}")

    def test_handle_ambiguous_intent_is_callable(self):
        from core.llm import handle_ambiguous_intent
        self.assertTrue(callable(handle_ambiguous_intent))

    def test_llm_provider_signature_accepts_status_callback(self):
        """LLMProvider.generate_response must accept a status_callback kwarg."""
        import inspect
        from core.llm import LLMProvider
        sig = inspect.signature(LLMProvider.generate_response)
        self.assertIn("status_callback", sig.parameters)


if __name__ == "__main__":
    unittest.main()
