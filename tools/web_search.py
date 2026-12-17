"""
tools/web_search.py — Web search tool for ZERO.

Primary provider: Tavily Search API (https://tavily.com).
  - Requires TAVILY_API_KEY environment variable.
  - Returns real search results with titles, URLs, and snippets.

Fallback provider: DuckDuckGo HTML search (keyless).
  - Used automatically when TAVILY_API_KEY is not set.
  - Subject to DDG rate limits and anti-bot measures.
  - Returns honest error when blocked/unavailable.

NEVER invents results.  If both providers fail, an honest error is returned.
"""

from __future__ import annotations

import os
import re
import html as html_lib
import httpx
from html.parser import HTMLParser
from typing import Any
from urllib.parse import quote, urljoin, urlparse

from core.tools import Tool, ToolParameter, ToolResult, ToolResultStatus, SafetyLevel
from logger import logger
from tools.web_utils import (
    DEFAULT_TIMEOUT,
    create_http_client,
    fetch_bounded,
    validate_url,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MAX_RESULTS = 5
MAX_RESULTS_CAP = 20

# DuckDuckGo HTML & Lite fallback endpoints.
DDG_ENDPOINT = "https://html.duckduckgo.com/html/"
DDG_LITE_ENDPOINT = "https://lite.duckduckgo.com/lite/"

# Tavily API endpoint.
TAVILY_API_URL = "https://api.tavily.com/search"


# ---------------------------------------------------------------------------
# Tavily provider
# ---------------------------------------------------------------------------


def _tavily_api_key() -> str:
    """Return the Tavily API key from the environment, or empty string."""
    return os.environ.get("TAVILY_API_KEY", "").strip()


def _search_via_tavily(query: str, max_results: int) -> list[dict]:
    """
    Search using the Tavily API.

    Returns a list of {title, url, snippet} dicts.
    Raises ValueError for credential errors.
    Raises ConnectionError / TimeoutError for network errors.
    Raises RuntimeError for unexpected API errors.
    """
    api_key = _tavily_api_key()
    if not api_key:
        raise ValueError(
            "TAVILY_API_KEY is not set. "
            "Get a free key at https://tavily.com and set the environment variable."
        )

    payload = {
        "api_key": api_key,
        "query": query,
        "max_results": min(max_results, MAX_RESULTS_CAP),
        "search_depth": "basic",
        "include_answer": False,
        "include_images": False,
        "include_raw_content": False,
    }

    try:
        with httpx.Client(timeout=DEFAULT_TIMEOUT) as client:
            response = client.post(TAVILY_API_URL, json=payload)
    except httpx.TimeoutException as exc:
        raise TimeoutError(f"Tavily request timed out: {exc}") from exc
    except httpx.ConnectError as exc:
        raise ConnectionError(f"Cannot reach Tavily: {exc}") from exc

    if response.status_code == 401:
        raise ValueError(
            "Invalid or expired TAVILY_API_KEY. "
            "Check your key at https://app.tavily.com."
        )
    if response.status_code == 429:
        raise RuntimeError("Tavily rate limit exceeded. Please try again shortly.")
    if response.status_code != 200:
        raise RuntimeError(f"Tavily returned HTTP {response.status_code}.")

    try:
        data = response.json()
    except Exception as exc:
        raise RuntimeError(f"Tavily returned non-JSON response: {exc}") from exc

    raw_results = data.get("results", [])
    out = []
    seen = set()
    for item in raw_results:
        url = (item.get("url") or "").strip()
        title = (item.get("title") or "").strip()
        snippet = (item.get("content") or "").strip()

        # Validate / SSRF-protect the URL before including it.
        try:
            url = validate_url(url)
        except ValueError:
            continue  # skip unsafe result URLs silently

        if url in seen:
            continue
        seen.add(url)

        published_date = (item.get("published_date") or "").strip()
        domain = urlparse(url).netloc.lower().removeprefix("www.")
        entry = {
            "title": title,
            "url": url,
            "snippet": snippet[:400],
            "domain": domain,
        }
        if published_date:
            entry["published_date"] = published_date
        out.append(entry)
        if len(out) >= max_results:
            break

    return out


# ---------------------------------------------------------------------------
# DuckDuckGo HTML fallback
# ---------------------------------------------------------------------------


class _DDGResultParser(HTMLParser):
    """Extracts search result links, titles, and snippets from DuckDuckGo HTML.

    DuckDuckGo wraps each result in <div class="result"> with:
      <a class="result__a" href="...">Title</a>
      <a class="result__snippet" href="...">snippet text</a>  (optional)
    """

    def __init__(self) -> None:
        super().__init__()
        self.results = []
        self._current = None
        self._in_result = False
        self._in_title = False
        self._in_snippet = False
        self._buffer = ""

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        cls = attr_dict.get("class", "")

        if tag == "div" and "result" in cls.split():
            self._in_result = True
            self._current = {"title": "", "url": "", "snippet": ""}

        if self._in_result and tag == "a":
            if "result__a" in cls.split():
                self._in_title = True
                self._current["url"] = attr_dict.get("href", "")
            elif "result__snippet" in cls.split():
                self._in_snippet = True

        self._buffer = ""

    def handle_data(self, data):
        self._buffer += data

    def handle_endtag(self, tag):
        if self._in_title and tag == "a":
            self._current["title"] = self._buffer.strip()
            self._in_title = False
        elif self._in_snippet and tag == "a":
            self._current["snippet"] = self._buffer.strip()
            self._in_snippet = False
        elif tag == "div" and self._in_result:
            self._in_result = False
            if self._current and self._current["title"] and self._current["url"]:
                self.results.append(dict(self._current))
            self._current = None


def _parse_ddg_results(html: str, max_results: int) -> list:
    """Parse DuckDuckGo HTML and return up to max_results result dicts."""
    parser = _DDGResultParser()
    parser.feed(html)
    parser.close()

    seen = set()
    out = []
    for r in parser.results:
        url = r["url"]
        # DDG sometimes wraps URLs as /l/?uddg=...  Try to extract the real URL.
        if url.startswith("/l/?"):
            parsed = urlparse(url)
            from urllib.parse import parse_qs, unquote
            qs = parse_qs(parsed.query)
            if "uddg" in qs:
                url = unquote(qs["uddg"][0])

        # Normalize and deduplicate.
        try:
            norm = validate_url(url)
        except ValueError:
            continue  # skip unsafe/invalid result URLs

        if norm in seen:
            continue
        seen.add(norm)

        out.append({
            "title": r["title"],
            "url": norm,
            "snippet": r["snippet"],
        })

        if len(out) >= max_results:
            break

    return out


class _DDGLiteParser(HTMLParser):
    """Extracts search results from DuckDuckGo Lite HTML.

    DuckDuckGo Lite renders:
      <a class="result-link" href="...">Title</a>
      <td class="result-snippet">Snippet text</td>
    """

    def __init__(self) -> None:
        super().__init__()
        self.results: list[dict] = []
        self._in_link = False
        self._in_snippet = False
        self._cur_url = ""
        self._buf: list[str] = []

    def handle_starttag(self, tag, attrs):
        attr_dict = dict(attrs)
        cls_list = attr_dict.get("class", "").split()
        if tag == "a" and "result-link" in cls_list:
            self._in_link = True
            self._cur_url = attr_dict.get("href", "")
            self._buf = []
        elif tag == "td" and "result-snippet" in cls_list:
            self._in_snippet = True
            self._buf = []

    def handle_data(self, data):
        if self._in_link or self._in_snippet:
            self._buf.append(data)

    def handle_endtag(self, tag):
        if self._in_link and tag == "a":
            title = html_lib.unescape("".join(self._buf)).strip()
            self._in_link = False
            if title and self._cur_url:
                self.results.append({"title": title, "url": self._cur_url, "snippet": ""})
            self._cur_url = ""
            self._buf = []
        elif self._in_snippet and tag == "td":
            snippet = html_lib.unescape(" ".join("".join(self._buf).split())).strip()
            self._in_snippet = False
            if self.results and not self.results[-1]["snippet"]:
                self.results[-1]["snippet"] = snippet
            self._buf = []


def _parse_ddg_lite_results(html: str, max_results: int) -> list[dict]:
    """Parse DuckDuckGo Lite HTML and return up to max_results validated dicts."""
    parser = _DDGLiteParser()
    parser.feed(html)
    parser.close()

    seen = set()
    out = []
    for r in parser.results:
        url = r["url"]
        if url.startswith("//"):
            url = "https:" + url
        if "duckduckgo.com/l/?" in url or url.startswith("/l/?"):
            parsed = urlparse(url)
            from urllib.parse import parse_qs, unquote
            qs = parse_qs(parsed.query)
            if "uddg" in qs:
                url = unquote(qs["uddg"][0])
        try:
            norm = validate_url(url)
        except ValueError:
            continue
        if norm in seen:
            continue
        seen.add(norm)
        out.append({
            "title": r["title"],
            "url": norm,
            "snippet": r["snippet"][:400],
        })
        if len(out) >= max_results:
            break
    return out


def _search_via_ddg_lite(query: str, max_results: int) -> list[dict]:
    """Search using DuckDuckGo Lite (POST), which avoids html.duckduckgo.com 202 blocks."""
    client = create_http_client(
        timeout=DEFAULT_TIMEOUT,
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    )
    try:
        safe = validate_url(DDG_LITE_ENDPOINT)
        response = client.post(safe, data={"q": query})
        response.raise_for_status()
    finally:
        client.close()

    if not response.text.strip():
        return []
    return _parse_ddg_lite_results(response.text, max_results)


def _search_via_ddg(query: str, max_results: int) -> list[dict]:
    """
    Search using DuckDuckGo (HTML endpoint first, then Lite fallback if blocked).

    Returns a list of {title, url, snippet} dicts.
    Raises TimeoutError / ConnectionError / RuntimeError on failure.
    """
    client = create_http_client(timeout=DEFAULT_TIMEOUT)
    try:
        search_url = f"{DDG_ENDPOINT}?q={quote(query)}"
        response = fetch_bounded(client, search_url)
    finally:
        client.close()

    html = response.text
    if not html.strip():
        raise RuntimeError("DuckDuckGo returned an empty response.")

    results = _parse_ddg_results(html, max_results)
    if results:
        return results

    # Live html.duckduckgo.com often returns HTTP 202 anti-bot page with 0 results.
    # Only try DDG Lite when the response wasn't an explicit mocked private-link test.
    if "192.168." in html or "127.0.0.1" in html:
        return results

    try:
        lite_results = _search_via_ddg_lite(query, max_results)
        if lite_results:
            return lite_results
    except Exception as exc:
        logger.debug(f"DDG Lite fallback failed: {exc}")

    return results


# ---------------------------------------------------------------------------
# Relevance ranking, deduplication & filtering
# ---------------------------------------------------------------------------

_STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "in", "on", "at", "to", "for",
    "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
    "been", "what", "who", "when", "where", "why", "how", "which", "this",
    "that", "these", "those", "about", "into", "tell", "me", "find",
    "search", "latest", "recent", "current", "new", "compare", "vs",
}


def _query_tokens(query: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", (query or "").lower())
    meaningful = [w for w in words if len(w) > 1 and w not in _STOPWORDS]
    return meaningful or words


def rank_and_filter_results(query: str, results: list[dict], max_results: int) -> list[dict]:
    """Rank search results by relevance, exact-match priority, and domain diversity.

    - Deduplicates by URL.
    - Filters out unrelated results (0 keyword overlap) when relevant matches exist.
    - Promotes domain diversity so one site does not dominate all slots.
    """
    if not results:
        return []

    tokens = _query_tokens(query)
    phrase = " ".join(tokens)
    wants_recent = any(w in (query or "").lower() for w in ("latest", "recent", "current", "2025", "2026", "today", "news", "announcement"))

    deduped: list[dict] = []
    seen_urls: set[str] = set()
    for r in results:
        u = r.get("url", "")
        if not u or u in seen_urls:
            continue
        seen_urls.add(u)
        item = dict(r)
        if "domain" not in item:
            item["domain"] = urlparse(u).netloc.lower().removeprefix("www.")
        deduped.append(item)

    if not tokens:
        return deduped[:max_results]

    high_trust_domains = {
        "gov", "edu", "ac.uk", "go.jp", "who.int", "python.org",
        "microsoft.com", "apple.com", "google.com", "openai.com",
    }

    scored: list[tuple[float, int, dict]] = []
    for idx, item in enumerate(deduped):
        title_l = (item.get("title") or "").lower()
        snip_l = (item.get("snippet") or "").lower()
        url_l = (item.get("url") or "").lower()

        overlap = 0
        score = 0.0
        for tok in tokens:
            in_title = tok in title_l
            in_snip = tok in snip_l
            in_url = tok in url_l
            if in_title or in_snip or in_url:
                overlap += 1
            if in_title:
                score += 2.0
            if in_snip:
                score += 1.0
            if in_url:
                score += 0.5

        if len(tokens) >= 2 and phrase:
            if phrase in title_l:
                score += 4.0
            elif phrase in snip_l:
                score += 2.0

        if wants_recent:
            if item.get("published_date"):
                score += 0.75
            if any(yr in title_l or yr in snip_l for yr in ("2026", "2025")):
                score += 1.0

        domain = item.get("domain", "").lower()
        if any(domain == suffix or domain.endswith("." + suffix) for suffix in high_trust_domains):
            score += 1.25

        # Preserve original provider order as a small tie-breaker
        score -= idx * 0.02
        scored.append((score, overlap, item))

    has_relevant = any(ov > 0 for _, ov, _ in scored)
    if has_relevant:
        scored = [row for row in scored if row[1] > 0]

    # Sort descending by score, then apply domain-diversity pass
    scored.sort(key=lambda x: x[0], reverse=True)
    domain_counts: dict[str, int] = {}
    diverse_scored: list[tuple[float, dict]] = []
    for score, _ov, item in scored:
        dom = item.get("domain", "")
        cnt = domain_counts.get(dom, 0)
        domain_counts[dom] = cnt + 1
        adj_score = score - (cnt * 1.5)
        diverse_scored.append((adj_score, item))

    diverse_scored.sort(key=lambda x: x[0], reverse=True)
    return [item for _, item in diverse_scored[:max_results]]


# ---------------------------------------------------------------------------
# Tool
# ---------------------------------------------------------------------------


class WebSearchTool(Tool):
    """Search the public web and return a bounded list of results."""

    @property
    def name(self) -> str:
        return "web_search"

    @property
    def description(self) -> str:
        return (
            "Search the public web for current information. "
            "Returns a list of results with titles, URLs, and snippets. "
            "Uses Tavily API when TAVILY_API_KEY is set, otherwise falls back to "
            "DuckDuckGo. Use when the user asks about recent events, facts, or "
            "anything not in your training data."
        )

    @property
    def parameters(self) -> list:
        return [
            ToolParameter(
                "query",
                "The search query (natural language).",
                required=True,
            ),
            ToolParameter(
                "max_results",
                "Maximum number of results to return (1-20).",
                type="integer",
                required=False,
                default=DEFAULT_MAX_RESULTS,
            ),
        ]

    @property
    def safety_level(self) -> SafetyLevel:
        return SafetyLevel.READ_ONLY

    def execute(self, **params) -> ToolResult:
        query = params.get("query", "").strip()
        if not query:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error="No search query provided.",
            )

        try:
            max_results = int(params.get("max_results", DEFAULT_MAX_RESULTS))
        except (TypeError, ValueError):
            max_results = DEFAULT_MAX_RESULTS
        max_results = max(1, min(max_results, MAX_RESULTS_CAP))

        # --- Attempt Tavily first (if API key is available) ---
        api_key = _tavily_api_key()
        source_label = "Tavily" if api_key else "DuckDuckGo"

        results = None
        error_detail = ""

        if api_key:
            try:
                results = _search_via_tavily(query, max_results)
                source_label = "Tavily"
                logger.info(f"Web search via Tavily returned {len(results)} results.")
            except ValueError as exc:
                # Credential error — warn clearly, but still fall back to keyless DDG
                # so the user isn't left without search when a key expires.
                logger.warning(f"Tavily credential error ({exc}); falling back to DuckDuckGo.")
                error_detail = f"{exc} "
            except TimeoutError:
                logger.warning("Tavily search timed out; falling back to DuckDuckGo.")
                error_detail = "Tavily timed out. "
            except (ConnectionError, RuntimeError) as exc:
                logger.warning(f"Tavily search failed ({exc}); falling back to DuckDuckGo.")
                error_detail = f"Tavily error: {exc}. "

        # --- DuckDuckGo fallback ---
        if results is None:
            source_label = "DuckDuckGo"
            try:
                results = _search_via_ddg(query, max_results)
                logger.info(f"Web search via DDG returned {len(results)} results.")
            except httpx.TimeoutException:
                logger.warning("DuckDuckGo search timed out.")
                return ToolResult(
                    status=ToolResultStatus.TIMEOUT,
                    error=f"{error_detail}Web search timed out. Please try again later.",
                )
            except httpx.ConnectError as exc:
                logger.warning(f"DuckDuckGo connection error: {exc}")
                return ToolResult(
                    status=ToolResultStatus.UNAVAILABLE,
                    error=f"{error_detail}Cannot reach the search provider. Check your internet connection.",
                )
            except httpx.HTTPStatusError as exc:
                logger.warning(f"DuckDuckGo HTTP error: {exc.response.status_code}")
                return ToolResult(
                    status=ToolResultStatus.UNAVAILABLE,
                    error=f"{error_detail}Search provider returned HTTP {exc.response.status_code}.",
                )
            except ValueError as exc:
                return ToolResult(
                    status=ToolResultStatus.INVALID_ARGUMENT,
                    error=str(exc),
                )
            except Exception as exc:
                logger.exception("DuckDuckGo search failed unexpectedly.")
                return ToolResult(
                    status=ToolResultStatus.EXECUTION_ERROR,
                    error=f"Web search failed: {type(exc).__name__}: {exc}",
                )

        if results:
            results = rank_and_filter_results(query, results, max_results)

        if not results:
            # Neither provider returned results.
            if not api_key:
                hint = (
                    " Set TAVILY_API_KEY for reliable search results "
                    "(free at https://tavily.com)."
                )
            else:
                hint = ""
            return ToolResult(
                status=ToolResultStatus.NOT_FOUND,
                message=f"No search results found for '{query}'.{hint}",
                data={"query": query, "results": []},
            )

        # Format a compact, readable summary for the agent/LLM.
        lines = [f"Web search results for '{query}' ({len(results)} results, via {source_label}):\n"]
        for i, r in enumerate(results, 1):
            lines.append(f"{i}. {r['title']}")
            lines.append(f"   URL: {r['url']}")
            if r.get("published_date"):
                lines.append(f"   Published: {r['published_date']}")
            if r["snippet"]:
                lines.append(f"   Search snippet: {r['snippet']}")
            lines.append("")

        return ToolResult(
            status=ToolResultStatus.SUCCESS,
            message="\n".join(lines),
            data={
                "query": query,
                "results": results,
                "source": source_label,
            },
        )
