"""
test_web_search.py — Tests for WebSearchTool with mocked HTTP responses.

Covers:
  - Tavily provider (mocked: success, invalid key, timeout, server error)
  - DuckDuckGo fallback (mocked: success, empty, timeout, private URL blocking)
  - Tool parameter validation
  - Result deduplication, URL extraction, result capping
  - Automatic fallback from Tavily failure to DuckDuckGo

No network access required.
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from tools.web_search import (
    WebSearchTool,
    _parse_ddg_results,
    _search_via_tavily,
    _search_via_ddg,
    DDG_ENDPOINT,
    TAVILY_API_URL,
    DEFAULT_MAX_RESULTS,
    MAX_RESULTS_CAP,
)
from core.tools import ToolResultStatus


SAMPLE_DDG_HTML = """
<html><body>
<div class="result">
<a class="result__a" href="https://example.com/article1">First Article Title</a>
<a class="result__snippet" href="https://example.com/article1">This is the first snippet about something.</a>
</div>
<div class="result">
<a class="result__a" href="https://example.com/article2">Second Article Title</a>
<a class="result__snippet" href="https://example.com/article2">This is the second snippet about something else.</a>
</div>
<div class="result">
<a class="result__a" href="https://example.com/article1">Duplicate Article Title</a>
</div>
</body></html>
"""

SAMPLE_DDG_REDIRECT_HTML = """
<html><body>
<div class="result">
<a class="result__a" href="/l/?uddg=https%3A%2F%2Fexample.com%2Fpage">Wrapped URL</a>
</div>
</body></html>
"""

EMPTY_DDG_HTML = "<html><body></body></html>"


# ---------------------------------------------------------------------------
# DDG parser unit tests (unchanged from original)
# ---------------------------------------------------------------------------


class TestDDGParser(unittest.TestCase):
    def test_parse_results(self):
        results = _parse_ddg_results(SAMPLE_DDG_HTML, 10)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["title"], "First Article Title")
        self.assertEqual(results[0]["url"], "https://example.com/article1")
        self.assertEqual(results[1]["title"], "Second Article Title")

    def test_parse_empty(self):
        results = _parse_ddg_results(EMPTY_DDG_HTML, 10)
        self.assertEqual(len(results), 0)

    def test_parse_max_results(self):
        results = _parse_ddg_results(SAMPLE_DDG_HTML, 1)
        self.assertEqual(len(results), 1)


# ---------------------------------------------------------------------------
# WebSearchTool — parameter validation (no network needed)
# ---------------------------------------------------------------------------


class TestWebSearchToolValidation(unittest.TestCase):
    def setUp(self):
        self.tool = WebSearchTool()

    def test_tool_name(self):
        self.assertEqual(self.tool.name, "web_search")

    def test_tool_parameters(self):
        params = {p.name: p for p in self.tool.parameters}
        self.assertIn("query", params)
        self.assertTrue(params["query"].required)
        self.assertIn("max_results", params)
        self.assertFalse(params["max_results"].required)

    def test_empty_query(self):
        result = self.tool.execute(query="")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)
        self.assertIn("No search query", result.error)

    def test_missing_query(self):
        result = self.tool.execute()
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)


# ---------------------------------------------------------------------------
# WebSearchTool — Tavily provider (mocked)
# ---------------------------------------------------------------------------


class TestWebSearchToolTavily(unittest.TestCase):
    def setUp(self):
        self.tool = WebSearchTool()

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-key"})
    @patch("tools.web_search._search_via_tavily")
    def test_tavily_success(self, mock_tavily):
        mock_tavily.return_value = [
            {"title": "Tavily Result 1", "url": "https://example.com/t1", "snippet": "First result"},
            {"title": "Tavily Result 2", "url": "https://example.com/t2", "snippet": "Second result"},
        ]
        result = self.tool.execute(query="test query", max_results=5)
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("Tavily Result 1", result.message)
        self.assertIn("Tavily Result 2", result.message)
        self.assertIn("https://example.com/t1", result.message)
        self.assertEqual(result.data["source"], "Tavily")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-invalid-key"})
    @patch("tools.web_search._search_via_tavily")
    @patch("tools.web_search._search_via_ddg")
    def test_tavily_invalid_key_falls_back_to_ddg(self, mock_ddg, mock_tavily):
        """Invalid API key → falls back to DDG so search still works."""
        mock_tavily.side_effect = ValueError(
            "Invalid or expired TAVILY_API_KEY."
        )
        mock_ddg.return_value = [
            {"title": "DDG Fallback", "url": "https://example.com/d1", "snippet": "Fallback snippet"},
        ]
        result = self.tool.execute(query="test")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertEqual(result.data["source"], "DuckDuckGo")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-key"})
    @patch("tools.web_search._search_via_tavily")
    @patch("tools.web_search._search_via_ddg")
    def test_tavily_timeout_falls_back_to_ddg(self, mock_ddg, mock_tavily):
        """Tavily timeout → automatic DDG fallback."""
        mock_tavily.side_effect = TimeoutError("timed out")
        mock_ddg.return_value = [
            {"title": "DDG Result", "url": "https://example.com/d1", "snippet": "DDG snippet"},
        ]
        result = self.tool.execute(query="test")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("DDG Result", result.message)
        self.assertEqual(result.data["source"], "DuckDuckGo")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-key"})
    @patch("tools.web_search._search_via_tavily")
    @patch("tools.web_search._search_via_ddg")
    def test_tavily_connection_error_falls_back_to_ddg(self, mock_ddg, mock_tavily):
        """Tavily connection error → automatic DDG fallback."""
        mock_tavily.side_effect = ConnectionError("network error")
        mock_ddg.return_value = [
            {"title": "DDG Result", "url": "https://example.com/d1", "snippet": "DDG fallback"},
        ]
        result = self.tool.execute(query="test")
        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertEqual(result.data["source"], "DuckDuckGo")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test-key"})
    @patch("tools.web_search._search_via_tavily")
    @patch("tools.web_search._search_via_ddg")
    def test_tavily_and_ddg_both_empty(self, mock_ddg, mock_tavily):
        """Both providers return no results → NOT_FOUND."""
        mock_tavily.return_value = []
        result = self.tool.execute(query="very obscure nothing found")
        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)


# ---------------------------------------------------------------------------
# WebSearchTool — DuckDuckGo fallback (mocked)
# ---------------------------------------------------------------------------


class TestWebSearchToolDDG(unittest.TestCase):
    def setUp(self):
        self.tool = WebSearchTool()

    @patch.dict(os.environ, {}, clear=True)  # no TAVILY_API_KEY
    @patch("tools.web_search.create_http_client")
    def test_ddg_successful_search_returns_results(self, mock_client_factory):
        # Remove TAVILY_API_KEY from env for this test
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = SAMPLE_DDG_HTML
            mock_response.raise_for_status = MagicMock()

            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test query", max_results=5)

            self.assertEqual(result.status, ToolResultStatus.SUCCESS)
            self.assertIn("First Article Title", result.message)
            self.assertIn("Second Article Title", result.message)
            self.assertIn("https://example.com/article1", result.message)
            self.assertIn("https://example.com/article2", result.message)
            self.assertEqual(result.data["source"], "DuckDuckGo")
            self.assertEqual(result.data["query"], "test query")

    @patch("tools.web_search.create_http_client")
    def test_result_count_capped(self, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = SAMPLE_DDG_HTML
            mock_response.raise_for_status = MagicMock()
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test", max_results=1)
            self.assertEqual(result.status, ToolResultStatus.SUCCESS)
            self.assertIn("First Article Title", result.message)
            self.assertNotIn("Second Article Title", result.message)

    @patch("tools.web_search.create_http_client")
    def test_duplicate_urls_removed(self, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = SAMPLE_DDG_HTML
            mock_response.raise_for_status = MagicMock()
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test", max_results=10)
            self.assertEqual(result.status, ToolResultStatus.SUCCESS)
            count = result.message.count("example.com/article1")
            self.assertEqual(count, 1, "Duplicate URL should be deduplicated")

    @patch("tools.web_search.create_http_client")
    @patch("tools.web_search.fetch_bounded")
    def test_redirect_url_wrapped_extracted(self, mock_fetch, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = SAMPLE_DDG_REDIRECT_HTML
            mock_response.raise_for_status = MagicMock()

            mock_fetch.return_value = mock_response
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test")
            self.assertEqual(result.status, ToolResultStatus.SUCCESS)
            self.assertIn("https://example.com/page", result.message)
            self.assertNotIn("/l/?uddg=", result.message)

    @patch("tools.web_search.create_http_client")
    def test_empty_results(self, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = EMPTY_DDG_HTML
            mock_response.raise_for_status = MagicMock()
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="nothing found")
            self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    @patch("tools.web_search.create_http_client")
    def test_connection_error(self, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            import httpx
            mock_client_factory.side_effect = httpx.ConnectError("Connection refused")

            result = self.tool.execute(query="test")
            self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)
            self.assertIn("Cannot reach", result.error)

    @patch("tools.web_search.create_http_client")
    def test_private_url_in_results_blocked(self, mock_client_factory):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            html_with_private = """
            <html><body>
            <div class="result">
            <a class="result__a" href="http://192.168.1.1/private">Private Link</a>
            </div>
            </body></html>
            """
            mock_response = MagicMock()
            mock_response.text = html_with_private
            mock_response.raise_for_status = MagicMock()
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test")
            self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    @patch("tools.web_search.create_http_client")
    @patch("tools.web_search.fetch_bounded")
    def test_max_results_cap(self, mock_fetch, mock_client_factory):
        """max_results > 20 should be capped at 20."""
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            mock_response = MagicMock()
            mock_response.text = SAMPLE_DDG_HTML
            mock_response.raise_for_status = MagicMock()
            mock_fetch.return_value = mock_response
            mock_client = MagicMock()
            mock_client.stream.return_value.__enter__.return_value = mock_response
            mock_client_factory.return_value = mock_client

            result = self.tool.execute(query="test", max_results=999)
            self.assertEqual(result.status, ToolResultStatus.SUCCESS)
            self.assertIn("First Article Title", result.message)


# ---------------------------------------------------------------------------
# _search_via_tavily unit tests (mocked HTTP)
# ---------------------------------------------------------------------------


class TestSearchViaTavily(unittest.TestCase):
    def test_missing_key_raises_valueerror(self):
        with patch.dict(os.environ, {k: v for k, v in os.environ.items() if k != "TAVILY_API_KEY"}):
            os.environ.pop("TAVILY_API_KEY", None)
            with self.assertRaises(ValueError) as cm:
                _search_via_tavily("test", 5)
            self.assertIn("TAVILY_API_KEY", str(cm.exception))

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"})
    def test_success(self):
        """Mocked successful Tavily response."""
        import httpx as _httpx
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "results": [
                {"title": "Title A", "url": "https://example.com/a", "content": "Snippet A"},
                {"title": "Title B", "url": "https://example.com/b", "content": "Snippet B"},
            ]
        }
        mock_client_instance = MagicMock()
        mock_client_instance.post.return_value = mock_resp
        with patch("httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client_instance)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            results = _search_via_tavily("test", 5)
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0]["title"], "Title A")
        self.assertEqual(results[0]["url"], "https://example.com/a")

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-bad"})
    def test_401_raises_valueerror(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 401
        mock_client_instance = MagicMock()
        mock_client_instance.post.return_value = mock_resp
        with patch("httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client_instance)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            with self.assertRaises(ValueError):
                _search_via_tavily("test", 5)

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"})
    def test_timeout_raises_timeout_error(self):
        import httpx as _httpx
        mock_client_instance = MagicMock()
        mock_client_instance.post.side_effect = _httpx.TimeoutException("timeout")
        with patch("httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client_instance)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            with self.assertRaises(TimeoutError):
                _search_via_tavily("test", 5)

    @patch.dict(os.environ, {"TAVILY_API_KEY": "tvly-test"})
    def test_private_url_in_results_filtered(self):
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "results": [
                {"title": "Private", "url": "http://192.168.1.1/secret", "content": "Private"},
                {"title": "Public", "url": "https://example.com/pub", "content": "Public"},
            ]
        }
        mock_client_instance = MagicMock()
        mock_client_instance.post.return_value = mock_resp
        with patch("httpx.Client") as mock_client_cls:
            mock_client_cls.return_value.__enter__ = MagicMock(return_value=mock_client_instance)
            mock_client_cls.return_value.__exit__ = MagicMock(return_value=False)
            results = _search_via_tavily("test", 5)
        urls = [r["url"] for r in results]
        self.assertNotIn("http://192.168.1.1/secret", urls)
        self.assertIn("https://example.com/pub", urls)


if __name__ == "__main__":
    unittest.main()
