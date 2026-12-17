"""
tools/web_reader.py — Lightweight webpage reader for ZERO.

Fetches a public URL, extracts readable article text and headings using
stdlib html.parser, and returns a compact result with title, final URL,
retrieval timestamp, and extracted content.

No browser engine is used.  HTML is the only supported content type.
"""

from __future__ import annotations

from html.parser import HTMLParser
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urljoin, urlparse

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel
from logger import logger
from tools.web_utils import (
    DEFAULT_MAX_BODY,
    DEFAULT_TIMEOUT,
    create_http_client,
    fetch_bounded,
    validate_url,
    validate_redirect,
)

DEFAULT_MAX_TEXT = 12_000       # max extracted characters
DEFAULT_MAX_PAGES = 3           # max pages per research task (enforced by agent)

# Elements whose contents are always discarded (must have closing tags).
DROP_TAGS = {
    "script", "style", "noscript", "iframe", "nav", "header", "footer",
    "aside", "form", "button", "select", "textarea",
    "svg", "canvas",
}

# HTML void elements (self-closing; never push onto tag stack or drop depth).
VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}

# Block-level elements that imply a paragraph break.
BLOCK_TAGS = {
    "p", "div", "h1", "h2", "h3", "h4", "h5", "h6",
    "li", "tr", "hgroup", "blockquote", "pre", "hr",
    "article", "section", "main", "details", "summary",
}

# Heading tags (preserved with marker).
HEADING_TAGS = {"h1", "h2", "h3", "h4", "h5", "h6"}


# ---------------------------------------------------------------------------
# HTML text extractor
# ---------------------------------------------------------------------------


class _ReadabilityParser(HTMLParser):
    """Extracts readable text and headings from HTML.

    Drops scripts, styles, nav chrome, etc.  Preserves heading structure
    with ### markers and separates blocks with newlines.
    """

    def __init__(self, max_text: int = DEFAULT_MAX_TEXT) -> None:
        super().__init__()
        self.max_text = max_text
        self.parts = []
        self._text_len = 0
        self._tag_stack = []
        self._drop_depth = 0
        self._pending_newline = False
        self._title = ""
        self._in_title = False
        self.published_date = ""
        self._script_count = 0
        self._in_noscript = False
        self._noscript_text: list[str] = []
        self._has_spa_root = False

    @property
    def _in_drop(self) -> bool:
        return self._drop_depth > 0

    def handle_starttag(self, tag, attrs):
        tag = tag.lower()
        attr_dict = {k.lower(): (v or "") for k, v in attrs if k}

        if tag == "meta":
            meta_key = (attr_dict.get("property") or attr_dict.get("name") or "").lower()
            if not self.published_date and meta_key in (
                "article:published_time", "og:updated_time", "publishdate",
                "pubdate", "date", "dc.date", "dc.date.issued",
            ):
                val = attr_dict.get("content", "").strip()
                if val:
                    self.published_date = val
            return

        if tag in VOID_TAGS:
            if tag == "br" and not self._in_drop:
                self._emit("\n")
            return

        self._tag_stack.append(tag)

        if tag == "script":
            self._script_count += 1
        elif tag == "noscript":
            self._in_noscript = True
        elif tag == "div" and attr_dict.get("id", "").lower() in ("root", "app", "__next"):
            self._has_spa_root = True
        elif tag == "time" and not self.published_date and attr_dict.get("datetime"):
            self.published_date = attr_dict["datetime"].strip()

        if tag == "title" and not self._in_drop:
            self._in_title = True

        if tag in DROP_TAGS:
            self._drop_depth += 1

        if self._in_drop:
            return

        if tag in BLOCK_TAGS and self._text_len > 0:
            self._pending_newline = True

        if tag in HEADING_TAGS:
            level = int(tag[1])
            self._emit(f"\n{'#' * level} ")

    def handle_endtag(self, tag):
        tag = tag.lower()
        if tag in VOID_TAGS:
            return

        if tag == "noscript":
            self._in_noscript = False

        if tag == "title":
            self._in_title = False

        if tag in DROP_TAGS and self._drop_depth > 0:
            self._drop_depth -= 1
            if self._tag_stack:
                self._tag_stack.pop()
            return

        if self._in_drop:
            if self._tag_stack:
                self._tag_stack.pop()
            return

        if tag in BLOCK_TAGS:
            self._emit("\n")

        if self._tag_stack:
            self._tag_stack.pop()

    def handle_data(self, data):
        if self._in_noscript:
            self._noscript_text.append(data)
            return

        if self._in_drop:
            return

        if self._in_title:
            self._title += data
            return

        text = data.strip()
        if not text:
            return

        if self._pending_newline:
            text = "\n" + text
            self._pending_newline = False

        self._emit(text)

    def _emit(self, text: str):
        if self._text_len >= self.max_text:
            return
        remaining = self.max_text - self._text_len
        piece = text[:remaining]
        self.parts.append(piece)
        self._text_len += len(piece)

    @property
    def title(self) -> str:
        return self._title.strip()

    @property
    def text(self) -> str:
        return "\n".join(p for p in self.parts if p.strip()).strip()

    @property
    def is_js_only(self) -> bool:
        """Heuristic: detect SPA/JS-rendered pages with no meaningful static HTML text."""
        extracted_len = len(self.text)
        noscript_blob = " ".join(self._noscript_text).lower()
        if any(phrase in noscript_blob for phrase in ("enable javascript", "requires javascript", "turn on javascript", "javascript is disabled")):
            if extracted_len < 200:
                return True
        if self._has_spa_root and self._script_count >= 1 and extracted_len < 120:
            return True
        return False


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class WebReaderTool(Tool):
    """Fetch and extract readable content from a public webpage."""

    @property
    def name(self) -> str:
        return "read_webpage"

    @property
    def description(self) -> str:
        return (
            "Fetch a public webpage and extract its readable article text. "
            "Returns the page title, final URL, and extracted content. "
            "Only HTML pages are supported.  URLs are validated for safety "
            "before fetching (no private/internal destinations)."
        )

    @property
    def parameters(self) -> list:
        return [
            ToolParameter(
                "url",
                "The public URL to read (https://...).",
                required=True,
            ),
            ToolParameter(
                "max_chars",
                "Maximum extracted characters (default 12000).",
                type="integer",
                required=False,
                default=DEFAULT_MAX_TEXT,
            ),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        import httpx

        url = params.get("url", "").strip()
        if not url:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error="No URL provided.",
            )

        try:
            max_chars = int(params.get("max_chars", DEFAULT_MAX_TEXT))
        except (TypeError, ValueError):
            max_chars = DEFAULT_MAX_TEXT
        max_chars = max(500, min(max_chars, DEFAULT_MAX_TEXT))

        # Validate the URL (SSRF protection, scheme checks, etc.).
        try:
            safe_url = validate_url(url)
        except ValueError as exc:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=str(exc),
            )

        # Follow redirects manually, validating each hop.
        try:
            client = create_http_client(timeout=DEFAULT_TIMEOUT)
            current_url = safe_url
            final_response = None
            for hop in range(6):
                try:
                    response = fetch_bounded(client, current_url)
                except ValueError as exc:
                    return ToolResult(
                        status=ToolResultStatus.UNAVAILABLE,
                        error=str(exc),
                    )

                final_response = response

                location = response.headers.get("location") or response.headers.get("Location")
                if location and response.status_code in (301, 302, 303, 307, 308):
                    redirect_target = urljoin(str(response.url), location)
                    try:
                        current_url = validate_redirect(current_url, redirect_target)
                    except ValueError as exc:
                        return ToolResult(
                            status=ToolResultStatus.UNAVAILABLE,
                            error=f"Redirect blocked: {exc}",
                        )
                    if hop == 5:
                        return ToolResult(
                            status=ToolResultStatus.UNAVAILABLE,
                            error="Redirect chain exceeded the 5-hop limit.",
                        )
                    continue
                break

            if final_response is None:
                return ToolResult(
                    status=ToolResultStatus.EXECUTION_ERROR,
                    error="Failed to fetch the webpage.",
                )

            # Check content type.
            content_type = final_response.headers.get("content-type", "").lower()
            if "text/html" not in content_type:
                return ToolResult(
                    status=ToolResultStatus.UNSUPPORTED,
                    error=(
                        f"Content type '{content_type}' is not supported. "
                        "The webpage reader currently supports HTML pages only."
                    ),
                )

            html = final_response.text
            if not html.strip():
                return ToolResult(
                    status=ToolResultStatus.EXECUTION_ERROR,
                    error="The webpage returned no readable content.",
                )

            # Extract readable text.
            parser = _ReadabilityParser(max_text=max_chars)
            parser.feed(html)
            parser.close()

            extracted = parser.text
            if parser.is_js_only:
                return ToolResult(
                    status=ToolResultStatus.UNSUPPORTED,
                    error=(
                        "This page appears to require JavaScript to render its content, "
                        "and ZERO's lightweight reader does not execute webpage scripts."
                    ),
                )
            if not extracted:
                return ToolResult(
                    status=ToolResultStatus.NOT_FOUND,
                    error="No readable text could be extracted from this page.",
                )

            final_url = str(final_response.url)
            retrieved = datetime.now(timezone.utc).isoformat()

            lines = [
                f"Page: {parser.title or '(no title)'}",
                f"URL: {final_url}",
            ]
            if parser.published_date:
                lines.append(f"Published: {parser.published_date}")
            lines.extend([
                f"Retrieved: {retrieved}",
                f"Content length: {len(extracted)} characters",
                "",
                extracted,
            ])

            data_payload = {
                "title": parser.title or "",
                "url": final_url,
                "retrieved_at": retrieved,
                "content": extracted,
                "content_length": len(extracted),
            }
            if parser.published_date:
                data_payload["published_date"] = parser.published_date

            return ToolResult(
                status=ToolResultStatus.SUCCESS,
                message="\n".join(lines),
                data=data_payload,
            )

        except httpx.TimeoutException:
            logger.warning(f"Webpage read timed out: {url}")
            return ToolResult(
                status=ToolResultStatus.TIMEOUT,
                error="The webpage request timed out. Please try again later.",
            )
        except httpx.ConnectError as exc:
            logger.warning(f"Webpage read connection error: {url}: {exc}")
            return ToolResult(
                status=ToolResultStatus.UNAVAILABLE,
                error="Cannot reach the website. Check your internet connection or the URL.",
            )
        except httpx.HTTPStatusError as exc:
            logger.warning(f"Webpage read HTTP error: {url}: {exc.response.status_code}")
            return ToolResult(
                status=ToolResultStatus.UNAVAILABLE,
                error=f"The website returned HTTP {exc.response.status_code}.",
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception(f"Webpage read failed: {url}")
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error=f"Could not read the webpage: {type(exc).__name__}: {exc}",
            )
        finally:
            try:
                client.close()
            except Exception:
                pass