"""test_web_reader.py — Tests for WebReaderTool and _ReadabilityParser with mocked HTTP.

No network access required.
"""

import sys
import os
import unittest
from unittest.mock import patch, MagicMock

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from tools.web_reader import WebReaderTool, _ReadabilityParser, DEFAULT_MAX_TEXT
from core.tools import ToolResultStatus

SAMPLE_HTML = (
    "<html><head><title>Sample Article Page</title></head><body>"
    "<header><nav>Navigation menu here</nav></header>"
    "<main><article>"
    "<h1>Main Headline</h1>"
    "<p>This is the first paragraph of the article. It contains important information about the topic.</p>"
    "<h2>Subsection</h2>"
    "<p>This is the second paragraph with more details about the subject matter.</p>"
    "</article></main>"
    "<footer><p>Copyright 2024</p></footer>"
    "<script>console.log(\"tracking script\");</script>"
    "<style>body { color: red; }</style>"
    "</body></html>"
)

EMPTY_HTML = "<html><body></body></html>"
MALFORMED_HTML = "<html><body><div>Unclosed div"
SCRIPT_ONLY_HTML = "<html><body><script>var x = 1;</script><style>body {}</style><nav>Menu</nav></body></html>"

HEADING_HTML = (
    "<html><head><title>Heading Test</title></head><body>"
    "<h1>First Heading</h1>"
    "<p>Text under first heading.</p>"
    "<h2>Second Heading</h2>"
    "<p>Text under second heading.</p>"
    "<h3>Third Heading</h3>"
    "<p>Text under third heading.</p>"
    "</body></html>"
)

LONG_TEXT_HTML = (
    "<html><head><title>Long Text</title></head><body>"
    "<p>" + "A" * 5000 + "</p>"
    "</body></html>"
)


class TestReadabilityParser(unittest.TestCase):
    """Tests for _ReadabilityParser — title/text extraction, headings, max_text, empty HTML."""

    def test_extracts_title_and_text(self):
        parser = _ReadabilityParser()
        parser.feed(SAMPLE_HTML)
        parser.close()

        self.assertEqual(parser.title, "Sample Article Page")
        text = parser.text
        self.assertIn("Main Headline", text)
        self.assertIn("first paragraph", text)
        self.assertIn("Subsection", text)
        self.assertIn("second paragraph", text)
        # Dropped content should not appear
        self.assertNotIn("tracking script", text)
        self.assertNotIn("color: red", text)
        self.assertNotIn("Navigation menu", text)
        self.assertNotIn("Copyright 2024", text)

    def test_heading_structure_preserved(self):
        parser = _ReadabilityParser()
        parser.feed(HEADING_HTML)
        parser.close()

        text = parser.text
        self.assertIn("#", text)
        self.assertIn("First Heading", text)
        self.assertIn("##", text)
        self.assertIn("Second Heading", text)
        self.assertIn("###", text)
        self.assertIn("Third Heading", text)
        self.assertIn("Text under first heading.", text)
        self.assertIn("Text under second heading.", text)
        self.assertIn("Text under third heading.", text)

    def test_max_text_limit_enforced(self):
        parser = _ReadabilityParser(max_text=50)
        parser.feed(LONG_TEXT_HTML)
        parser.close()

        self.assertLessEqual(len(parser.text), 50)
        self.assertTrue(len(parser.text) > 0)

    def test_empty_html(self):
        parser = _ReadabilityParser()
        parser.feed(EMPTY_HTML)
        parser.close()

        self.assertEqual(parser.title, "")
        self.assertEqual(parser.text, "")

    def test_title_from_title_tag(self):
        html = "<html><head><title>My Page Title</title></head><body><p>Body text</p></body></html>"
        parser = _ReadabilityParser()
        parser.feed(html)
        parser.close()

        self.assertEqual(parser.title, "My Page Title")
        self.assertIn("Body text", parser.text)

    def test_scripts_and_styles_removed(self):
        parser = _ReadabilityParser()
        parser.feed(SCRIPT_ONLY_HTML)
        parser.close()

        text = parser.text
        self.assertNotIn("var x", text)
        self.assertNotIn("body {}", text)
        self.assertNotIn("Menu", text)

    def test_malformed_html_handled(self):
        parser = _ReadabilityParser()
        parser.feed(MALFORMED_HTML)
        parser.close()

        # Should not raise; text may be empty or partial
        self.assertIsInstance(parser.text, str)
        self.assertIsInstance(parser.title, str)

    def test_default_max_text(self):
        parser = _ReadabilityParser()
        self.assertEqual(parser.max_text, DEFAULT_MAX_TEXT)

    def test_custom_max_text(self):
        parser = _ReadabilityParser(max_text=500)
        self.assertEqual(parser.max_text, 500)

    def test_max_text_zero_returns_empty(self):
        parser = _ReadabilityParser(max_text=0)
        parser.feed(SAMPLE_HTML)
        parser.close()

        self.assertEqual(parser.text, "")

    def test_void_meta_link_input_tags_do_not_drop_title_or_body(self):
        html = (
            "<!doctype html><html><head>"
            "<meta charset=utf-8><link rel=icon href=data:,>"
            "<title>Example Domain</title>"
            "<style>body{color:#000}</style>"
            "</head><body>"
            "<input type=text name=q>"
            "<p>Visible body paragraph.</p>"
            "</body></html>"
        )
        parser = _ReadabilityParser()
        parser.feed(html)
        parser.close()

        self.assertEqual(parser.title, "Example Domain")
        self.assertIn("Visible body paragraph.", parser.text)
class TestWebReaderTool(unittest.TestCase):
    def setUp(self):
        self.tool = WebReaderTool()

    def test_tool_name(self):
        self.assertEqual(self.tool.name, "read_webpage")

    def test_tool_parameters(self):
        params = {p.name: p for p in self.tool.parameters}
        self.assertIn("url", params)
        self.assertTrue(params["url"].required)
        self.assertIn("max_chars", params)
        self.assertFalse(params["max_chars"].required)

    def test_empty_url(self):
        result = self.tool.execute(url="")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)
        self.assertIn("No URL", result.error)

    def test_forbidden_scheme(self):
        result = self.tool.execute(url="file:///etc/passwd")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    def test_localhost_blocked(self):
        result = self.tool.execute(url="http://localhost/")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    def test_private_ip_blocked(self):
        result = self.tool.execute(url="http://192.168.1.1/")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    def test_credentials_rejected(self):
        result = self.tool.execute(url="https://user:pass@example.com/")
        self.assertEqual(result.status, ToolResultStatus.INVALID_ARGUMENT)

    @patch("tools.web_reader.create_http_client")
    def test_valid_html_extracts_text(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.text = SAMPLE_HTML
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/article"
        mock_response.status_code = 200

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/article")

        self.assertEqual(result.status, ToolResultStatus.SUCCESS)
        self.assertIn("Main Headline", result.message)
        self.assertIn("https://example.com/article", result.message)
        self.assertNotIn("tracking script", result.message)

    @patch("tools.web_reader.create_http_client")
    def test_scripts_and_styles_removed(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.text = SCRIPT_ONLY_HTML
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/"
        mock_response.status_code = 200

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/")

        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)
        self.assertIn("No readable text", result.error)

    @patch("tools.web_reader.create_http_client")
    def test_empty_html_handled(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.text = EMPTY_HTML
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/"
        mock_response.status_code = 200

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/")

        self.assertEqual(result.status, ToolResultStatus.NOT_FOUND)

    @patch("tools.web_reader.create_http_client")
    def test_malformed_html_handled(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.text = MALFORMED_HTML
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/"
        mock_response.status_code = 200

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/")

        self.assertIn(result.status, [
            ToolResultStatus.SUCCESS,
            ToolResultStatus.NOT_FOUND,
        ])

    @patch("tools.web_reader.create_http_client")
    def test_unsupported_content_type(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "application/pdf"
        mock_response.url = "https://example.com/doc.pdf"
        mock_response.status_code = 200

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/doc.pdf")

        self.assertEqual(result.status, ToolResultStatus.UNSUPPORTED)
        self.assertIn("not supported", result.error)

    @patch("tools.web_reader.create_http_client")
    def test_timeout_error(self, mock_client_factory):
        import httpx
        mock_client_factory.side_effect = httpx.ConnectError("Connection refused")

        result = self.tool.execute(url="https://example.com/")

        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)
        self.assertIn("Cannot reach", result.error)

    @patch("tools.web_reader.create_http_client")
    def test_redirect_to_private_blocked(self, mock_client_factory):
        mock_response1 = MagicMock()
        mock_response1.status_code = 302
        mock_response1.headers.get.return_value = "http://127.0.0.1/internal"
        mock_response1.url = "https://example.com/redirect"
        mock_response1.raise_for_status = MagicMock()
        mock_response1.text = ""

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response1
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/redirect")

        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)
        self.assertIn("Redirect blocked", result.error)

    @patch("tools.web_reader.create_http_client")
    def test_body_size_limit(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.raise_for_status = MagicMock()
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/large"
        mock_response.status_code = 200

        def iter_bytes_chunks():
            for _ in range(100):
                yield b"x" * 100000

        mock_response.iter_bytes = iter_bytes_chunks

        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = self.tool.execute(url="https://example.com/large")

        self.assertEqual(result.status, ToolResultStatus.UNAVAILABLE)
        self.assertIn("exceeds", result.error)


if __name__ == "__main__":
    unittest.main()

