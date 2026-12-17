import sys, os, unittest
from unittest.mock import patch, MagicMock
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))
from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel, ToolRegistry
from core.agent import Agent, AgentResponse
from core.context import ContextManager
from core.config import config
from core.llm import handle_ambiguous_intent



class MockWeatherTool(Tool):
    def __init__(self):
        self.last_params = None
        self.raise_on_execute = None

    @property
    def name(self):
        return "get_weather"

    @property
    def description(self):
        return "Get weather for a city."

    @property
    def parameters(self):
        return [ToolParameter(name="city", description="City name", required=True)]

    @property
    def safety_level(self):
        return SafetyLevel.READ_ONLY

    def execute(self, **params):
        self.last_params = params
        if self.raise_on_execute is not None:
            raise self.raise_on_execute
        city = params.get("city", "")
        if not city:
            return ToolResult(status=ToolResultStatus.INVALID_ARGUMENT, error="Missing city")
        return ToolResult(status=ToolResultStatus.SUCCESS, data="Sunny in " + city,
                          message="Weather: Sunny in " + city)


class MockSearchTool(Tool):
    def __init__(self):
        self.last_params = None

    @property
    def name(self):
        return "web_search"

    @property
    def description(self):
        return "Search the web."

    @property
    def parameters(self):
        return [ToolParameter(name="query", description="Query", required=True)]

    @property
    def safety_level(self):
        return SafetyLevel.READ_ONLY

    def execute(self, **params):
        self.last_params = params
        return ToolResult(status=ToolResultStatus.SUCCESS, data="result snippet",
                          message="Found results")


def _msg(tool_calls=None, content=""):
    m = MagicMock()
    m.content = content
    m.tool_calls = tool_calls
    m.model_dump.return_value = {"role": "assistant", "content": content, "tool_calls": tool_calls}
    return m


def _resp(msg):
    r = MagicMock()
    r.message = msg
    return r


class TestOllamaToolCalling(unittest.TestCase):
    def setUp(self):
        config.set("ai.provider", "ollama")
        config.set("ai.model", "qwen2.5:1.5b")
        config.set("ai.ollama_host", "http://127.0.0.1:11434")
        config.set("ai.stream", False)
        config.set("ai.max_tool_rounds", 3)
        config.set("context.max_tool_result_chars", 1500)
        self.registry = ToolRegistry()
        self.weather = MockWeatherTool()
        self.search = MockSearchTool()
        self.registry.register(self.weather)
        self.registry.register(self.search)

    def _patch_reg(self):
        return patch("core.providers.ollama_provider.tool_registry", self.registry)

    def test_tool_selected_executed_final_answer(self):
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = {"city": "London"}
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="It is sunny in London.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather in London"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "It is sunny in London.")
        self.assertEqual(self.weather.last_params, {"city": "London"})
        self.assertEqual(resp.tool_calls[0]["name"], "get_weather")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]) as mc:
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                provider.generate_response("system", [{"role": "user", "content": "weather in London"}], self.registry.get_schemas())
                tool_msgs = [m for m in mc.call_args_list[1].kwargs["messages"] if isinstance(m, dict) and m.get("role") == "tool"]
                self.assertTrue(tool_msgs)
                self.assertIn("Sunny in London", tool_msgs[0]["content"])

    def test_unknown_tool_handled_safely(self):
        tc = MagicMock()
        tc.function.name = "no_such_tool"
        tc.function.arguments = {"x": 1}
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="Sorry.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "do unknown"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Sorry.")
        self.assertEqual(resp.tool_results[0]["status"], "not_found")

    def test_invalid_args_controlled_error(self):
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = {}
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="Need city.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Need city.")
        self.assertEqual(resp.tool_results[0]["status"], "invalid_argument")


    def test_tool_exception_no_crash(self):
        self.weather.raise_on_execute = RuntimeError("boom")
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = {"city": "London"}
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="Recovered.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Recovered.")
        self.assertEqual(resp.tool_results[0]["status"], "execution_error")
        self.assertIn("RuntimeError", resp.tool_results[0]["error"])

    def test_malformed_arguments_handled(self):
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = "not json"
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="Handled.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Handled.")
        self.assertEqual(resp.tool_results[0]["status"], "invalid_argument")

    def test_none_arguments_handled(self):
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = None
        first = _msg(tool_calls=[tc], content="")
        second = _msg(tool_calls=None, content="Handled.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(first), _resp(second)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Handled.")
        self.assertEqual(resp.tool_results[0]["status"], "invalid_argument")

    def test_multiple_rounds(self):
        tc1 = MagicMock()
        tc1.function.name = "get_weather"
        tc1.function.arguments = {"city": "London"}
        msg1 = _msg(tool_calls=[tc1], content="")
        tc2 = MagicMock()
        tc2.function.name = "web_search"
        tc2.function.arguments = {"query": "news"}
        msg2 = _msg(tool_calls=[tc2], content="")
        final = _msg(tool_calls=None, content="Done.")
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(msg1), _resp(msg2), _resp(final)]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather and news"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Done.")
        self.assertEqual(len(resp.tool_calls), 2)
        self.assertEqual(resp.tool_calls[0]["name"], "get_weather")
        self.assertEqual(resp.tool_calls[1]["name"], "web_search")
        self.assertEqual(self.weather.last_params, {"city": "London"})
        self.assertEqual(self.search.last_params, {"query": "news"})

    def test_loop_terminates_at_limit(self):
        tc = MagicMock()
        tc.function.name = "get_weather"
        tc.function.arguments = {"city": "London"}
        tool_msg = _msg(tool_calls=[tc], content="")
        final = _msg(tool_calls=None, content="Final.")
        config.set("ai.max_tool_rounds", 2)
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[_resp(tool_msg), _resp(tool_msg), _resp(final)]) as mc:
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "weather"}], self.registry.get_schemas())
        self.assertEqual(resp.message, "Final.")
        self.assertEqual(mc.call_count, 3)

    def test_malformed_response_no_crash(self):
        bad = MagicMock()
        bad.message = None
        with self._patch_reg():
            with patch("ollama.Client.chat", side_effect=[bad]):
                from core.providers.ollama_provider import OllamaProvider
                provider = OllamaProvider()
                resp = provider.generate_response("system", [{"role": "user", "content": "hi"}], self.registry.get_schemas())
        self.assertIsInstance(resp, AgentResponse)


class TestRegistryRobustness(unittest.TestCase):
    def setUp(self):
        self.registry = ToolRegistry()
        self.weather = MockWeatherTool()
        self.registry.register(self.weather)

    def test_non_dict_params(self):
        result = self.registry.execute_tool("get_weather", "not a dict")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)
        self.assertIn("dict", result.error.lower())

    def test_none_params(self):
        result = self.registry.execute_tool("get_weather", None)
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    def test_unknown_tool(self):
        result = self.registry.execute_tool("nope", {})
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    def test_tool_exception_caught(self):
        self.weather.raise_on_execute = ValueError("boom")
        result = self.registry.execute_tool("get_weather", {"city": "X"})
        self.assertEqual(result.status, ToolResultStatus.EXECUTION_ERROR)
        self.assertIn("ValueError", result.error)


class TestHandleAmbiguousIntentSelection(unittest.TestCase):
    def setUp(self):
        config.set("ai.provider", "none")
        self.registry = ToolRegistry()
        self.weather = MockWeatherTool()
        self.search = MockSearchTool()
        self.registry.register(self.weather)
        self.registry.register(self.search)

    def test_weather_query_includes_get_weather(self):
        captured = {}

        class FakeProvider:
            def generate_response(self, system_prompt, messages, tools, status_callback=None, on_token=None):
                captured["tools"] = tools
                return AgentResponse(message="ok", should_continue=True)

        with patch("core.llm.tool_registry", self.registry):
            with patch("core.llm.get_llm_provider", return_value=FakeProvider()):
                handle_ambiguous_intent("what's the weather in London")
        names = {s["name"] for s in captured.get("tools") or []}
        self.assertIn("get_weather", names)

    def test_web_search_query_includes_web_search(self):
        captured = {}

        class FakeProvider:
            def generate_response(self, system_prompt, messages, tools, status_callback=None, on_token=None):
                captured["tools"] = tools
                return AgentResponse(message="ok", should_continue=True)

        with patch("core.llm.tool_registry", self.registry):
            with patch("core.llm.get_llm_provider", return_value=FakeProvider()):
                handle_ambiguous_intent("search the web for python tutorials")
        names = {s["name"] for s in captured.get("tools") or []}
        self.assertIn("web_search", names)


class TestAgentEndToEnd(unittest.TestCase):
    def setUp(self):
        config.set("ai.provider", "none")
        self.registry = ToolRegistry()
        self.weather = MockWeatherTool()
        self.registry.register(self.weather)
        self.ctx = ContextManager()
        self.agent = Agent(registry=self.registry, ctx=self.ctx)

    def test_process_input_final_answer_from_provider(self):
        class FakeProvider:
            def generate_response(self, system_prompt, messages, tools, status_callback=None, on_token=None):
                return AgentResponse(message="Final answer from LLM", should_continue=True,
                                    tool_calls=[{"name": "get_weather", "arguments": {"city": "London"}}],
                                    tool_results=[{"status": "success", "data": "Sunny in London",
                                                   "message": "Weather", "error": "", "metadata": {}}])

        with patch("core.llm.get_llm_provider", return_value=FakeProvider()):
            with patch("core.llm.tool_registry", self.registry):
                resp = self.agent.process_input("do something weird and unknown")
        self.assertTrue(resp.should_continue)
        self.assertEqual(resp.message, "Final answer from LLM")
        self.assertEqual(len(resp.tool_calls), 1)
        self.assertEqual(resp.tool_calls[0]["name"], "get_weather")

    def test_process_input_unknown_no_crash(self):
        original = config.get("ai.provider", "none")
        config.set("ai.provider", "none")
        try:
            resp = self.agent.process_input("do something weird that is not defined")
            self.assertTrue(resp.should_continue)
            self.assertIn("configure an AI provider", resp.message)
        finally:
            config.set("ai.provider", original)


if __name__ == "__main__":
    unittest.main()

