"""test_tool_registration.py — Integration tests for tool registration and registry execution.

Verifies that WeatherTool, WebReaderTool, and WebSearchTool are registered
in the global registry and executable through the normal registry path.
No network access required.
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.tools import ToolResultStatus, SafetyLevel
from tools.registration import register_all_tools


class TestToolRegistration(unittest.TestCase):
    """Verify the three new tools are registered and discoverable."""

    @classmethod
    def setUpClass(cls):
        register_all_tools()

    def test_get_weather_registered(self):
        from core.tools import tool_registry
        tool = tool_registry.get("get_weather")
        self.assertIsNotNone(tool)
        self.assertEqual(tool.name, "get_weather")

    def test_read_webpage_registered(self):
        from core.tools import tool_registry
        tool = tool_registry.get("read_webpage")
        self.assertIsNotNone(tool)
        self.assertEqual(tool.name, "read_webpage")

    def test_web_search_registered(self):
        from core.tools import tool_registry
        tool = tool_registry.get("web_search")
        self.assertIsNotNone(tool)
        self.assertEqual(tool.name, "web_search")

    def test_no_duplicate_registration(self):
        """Calling register_all_tools twice must not raise."""
        try:
            register_all_tools()
        except ValueError as e:
            self.fail(f"Duplicate registration raised: {e}")

    def test_metadata_exposed(self):
        from core.tools import tool_registry
        for name in ("get_weather", "read_webpage", "web_search"):
            tool = tool_registry.get(name)
            self.assertIsNotNone(tool.description)
            self.assertIsInstance(tool.parameters, list)
            self.assertEqual(tool.safety_level, SafetyLevel.READ_ONLY)

    def test_schemas_include_new_tools(self):
        from core.tools import tool_registry
        schemas = tool_registry.get_schemas()
        names = {s["name"] for s in schemas}
        self.assertIn("get_weather", names)
        self.assertIn("read_webpage", names)
        self.assertIn("web_search", names)

    def test_registry_execute_weather(self):
        from core.tools import tool_registry
        with patch("tools.weather_tool.create_http_client") as mock_factory, \
             patch("tools.weather_tool.fetch_bounded") as mock_fetch, \
             patch("tools.weather_tool.validate_url", side_effect=lambda u: u):
            mock_client = MagicMock()
            mock_factory.return_value = mock_client

            geo_resp = MagicMock()
            geo_resp.json.return_value = {
                "results": [{"name": "Kochi", "latitude": 9.93, "longitude": 76.27, "country": "India"}]
            }
            fc_resp = MagicMock()
            fc_resp.json.return_value = {
                "current": {"temperature_2m": 30.0, "relative_humidity_2m": 70,
                            "apparent_temperature": 32.0, "is_day": 1,
                            "precipitation": 0.0, "weather_code": 0,
                            "wind_speed_10m": 10.0, "wind_direction_10m": 180},
                "daily": {"time": ["2026-01-01"], "weather_code": [0],
                          "temperature_2m_max": [32.0], "temperature_2m_min": [24.0],
                          "precipitation_sum": [0.0], "wind_speed_10m_max": [15.0]},
            }
            mock_fetch.side_effect = [geo_resp, fc_resp]

            result = tool_registry.execute_tool("get_weather", {"city": "Kochi"})
            self.assertTrue(result.success)
            self.assertIn("Kochi", result.message)

    def test_registry_execute_web_search(self):
        from core.tools import tool_registry
        clean_env = {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}
        with patch.dict(os.environ, clean_env, clear=True), \
             patch("tools.web_search.create_http_client") as mock_factory:
            mock_client = MagicMock()
            mock_factory.return_value = mock_client
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {"content-type": "text/html"}
            mock_response.text = (
                "<html><body><div class=\"result\">"
                "<a class=\"result__a\" href=\"https://example.com/a\">Title A</a>"
                "</div></body></html>"
            )
            mock_response.raise_for_status = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response

            result = tool_registry.execute_tool("web_search", {"query": "test"})
            self.assertTrue(result.success)

    def test_registry_execute_web_reader(self):
        from core.tools import tool_registry
        with patch("tools.web_reader.create_http_client") as mock_factory:
            mock_client = MagicMock()
            mock_factory.return_value = mock_client
            mock_response = MagicMock()
            mock_response.status_code = 200
            mock_response.headers = {"content-type": "text/html"}
            mock_response.text = "<html><head><title>T</title></head><body><p>Hello world content.</p></body></html>"
            mock_response.raise_for_status = MagicMock()
            mock_response.url = "https://example.com/page"
            mock_client.stream.return_value.__enter__.return_value = mock_response

            result = tool_registry.execute_tool("read_webpage", {"url": "https://example.com/page"})
            self.assertTrue(result.success)

    def test_unknown_tool_returns_not_found(self):
        from core.tools import tool_registry
        result = tool_registry.execute_tool("nonexistent_tool_xyz", {})
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
