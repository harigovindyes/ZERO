"""
test_web_intelligence.py — Comprehensive tests for ZERO's Web Intelligence Overhaul.

Covers:
  A. Search execution & error handling
  B. Evidence grounding & Sources section integrity
  C. Hallucination prevention (fictional products, empty results, conflicts)
  D. Relevance ranking, exact-match prioritization, domain diversity, deduplication
  E. Current-information routing vs normal conversation / local commands
  F. Webpage reading (publication dates, JS-only SPA detection, SSRF preserved)
  G. End-to-end grounded pipeline through handle_ambiguous_intent
"""

import os
import sys
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.tools import ToolRegistry, ToolResult, ToolResultStatus, SafetyLevel
from core.agent import AgentResponse
from core.web_intelligence import (
    needs_web_research,
    generate_search_queries,
    gather_web_evidence,
    build_grounded_prompt,
    ensure_sources_section,
    build_deterministic_fallback_answer,
    explicitly_requests_sources,
    is_source_followup_request,
    WebEvidence,
    RetrievedSource,
)
from tools.web_search import rank_and_filter_results
from tools.web_reader import WebReaderTool, _ReadabilityParser


# ---------------------------------------------------------------------------
# D. Relevance, exact-match, deduplication, domain diversity
# ---------------------------------------------------------------------------


class TestSearchRelevanceAndRanking(unittest.TestCase):
    def test_exact_match_prioritized_over_partial(self):
        results = [
            {
                "title": "General Gaming News",
                "url": "https://sitea.com/gaming",
                "snippet": "Various games and updates.",
            },
            {
                "title": "GTA 6 Latest Announcement Trailer",
                "url": "https://siteb.com/gta6",
                "snippet": "Rockstar shared the GTA 6 announcement details.",
            },
        ]
        ranked = rank_and_filter_results("GTA 6 announcement", results, max_results=5)
        self.assertEqual(ranked[0]["url"], "https://siteb.com/gta6")

    def test_unrelated_results_filtered_out(self):
        results = [
            {
                "title": "Python 3.13.5 Release Notes",
                "url": "https://python.org/313",
                "snippet": "Python 3.13 includes free-threaded mode.",
            },
            {
                "title": "Best Banana Bread Recipe",
                "url": "https://baking.example.com/bread",
                "snippet": "Preheat oven to 350 degrees.",
            },
        ]
        ranked = rank_and_filter_results("Python 3.13 release", results, max_results=5)
        urls = [r["url"] for r in ranked]
        self.assertIn("https://python.org/313", urls)
        self.assertNotIn("https://baking.example.com/bread", urls)

    def test_duplicate_urls_removed_and_domain_diversity(self):
        results = [
            {"title": "Python 3.13 Post 1", "url": "https://same.com/1", "snippet": "Python 3.13"},
            {"title": "Python 3.13 Post 2", "url": "https://same.com/1", "snippet": "Python 3.13"},
            {"title": "Python 3.13 Post 3", "url": "https://same.com/2", "snippet": "Python 3.13"},
            {"title": "Python 3.13 Official", "url": "https://other.org/py", "snippet": "Python 3.13"},
        ]
        ranked = rank_and_filter_results("Python 3.13", results, max_results=5)
        urls = [r["url"] for r in ranked]
        self.assertEqual(len(urls), 3)
        # Second result from same.com is penalized below other.org
        self.assertLess(urls.index("https://other.org/py"), urls.index("https://same.com/2"))


# ---------------------------------------------------------------------------
# E. Query intelligence & routing detection
# ---------------------------------------------------------------------------


class TestQueryIntelligence(unittest.TestCase):
    def test_current_info_queries_require_web_research(self):
        self.assertTrue(needs_web_research("What happened in the latest GTA 6 announcement?"))
        self.assertTrue(needs_web_research("Compare the latest versions of Python and Java."))
        self.assertTrue(needs_web_research("Find reviews of Sony WH-1000XM5"))
        self.assertTrue(needs_web_research("Who won the 2026 F1 championship?"))

    def test_chitchat_and_local_commands_skip_web_research(self):
        self.assertFalse(needs_web_research("hello"))
        self.assertFalse(needs_web_research("how are you?"))
        self.assertFalse(needs_web_research("thanks"))
        self.assertFalse(needs_web_research("check my cpu usage"))
        self.assertFalse(needs_web_research("find my physics notes"))

    def test_comparison_query_splits_into_targeted_queries(self):
        qs = generate_search_queries("Compare the latest versions of Python and Java.")
        self.assertEqual(len(qs), 2)
        self.assertIn("Python", qs[0])
        self.assertIn("Java", qs[1])

    def test_conversational_prefix_cleaned(self):
        qs = generate_search_queries("What happened in the latest GTA 6 announcement?")
        self.assertEqual(len(qs), 1)
        self.assertIn("GTA 6", qs[0])
        self.assertNotIn("what happened", qs[0].lower())

    def test_explicit_source_requests_are_detected_without_matching_source_code(self):
        self.assertTrue(explicitly_requests_sources("What are your sources?"))
        self.assertTrue(explicitly_requests_sources("Please include links."))
        self.assertFalse(explicitly_requests_sources("Explain Python source code."))
        self.assertTrue(is_source_followup_request("Show sources"))
        self.assertTrue(is_source_followup_request("What are the sources for that answer?"))
        self.assertFalse(is_source_followup_request("Show sources for the latest Python release"))


# ---------------------------------------------------------------------------
# A, B, C. Evidence gathering, grounding & hallucination prevention
# ---------------------------------------------------------------------------


class TestEvidenceGroundingAndAntiHallucination(unittest.TestCase):
    def _make_registry(self, search_results=None, search_error=None, page_text=None, page_error=None):
        reg = ToolRegistry()

        class FakeSearch:
            name = "web_search"
            description = "search"
            parameters = []
            safety_level = SafetyLevel.READ_ONLY
            enabled = True
            timeout_seconds = 10.0

            def validate(self, params):
                return True, ""

            def get_schema(self):
                return {"name": self.name, "description": self.description, "parameters": {"type": "object", "properties": {}, "required": []}}

            def execute(self, **params):
                if search_error:
                    return ToolResult(status=ToolResultStatus.UNAVAILABLE, error=search_error)
                if not search_results:
                    return ToolResult(status=ToolResultStatus.NOT_FOUND, message="No results.")
                return ToolResult(
                    status=ToolResultStatus.SUCCESS,
                    message="ok",
                    data={"query": params.get("query"), "results": search_results, "source": "Tavily"},
                )

        class FakeReader:
            name = "read_webpage"
            description = "read"
            parameters = []
            safety_level = SafetyLevel.READ_ONLY
            enabled = True
            timeout_seconds = 10.0

            def validate(self, params):
                return True, ""

            def get_schema(self):
                return {"name": self.name, "description": self.description, "parameters": {"type": "object", "properties": {}, "required": []}}

            def execute(self, **params):
                if page_error:
                    return ToolResult(status=ToolResultStatus.UNSUPPORTED, error=page_error)
                return ToolResult(
                    status=ToolResultStatus.SUCCESS,
                    message="page",
                    data={"url": params.get("url"), "content": page_text or "Extracted page body."},
                )

        reg.register(FakeSearch())
        reg.register(FakeReader())
        return reg

    def test_fictional_product_returns_honest_failure_no_fake_sources(self):
        reg = self._make_registry(search_results=[])
        ev = gather_web_evidence("Find reviews of HyperQuantum Toaster 9000X", reg)
        self.assertFalse(ev.success)
        ans = build_deterministic_fallback_answer("Find reviews of HyperQuantum Toaster 9000X", ev)
        self.assertIn("could not retrieve", ans.lower())
        self.assertNotIn("Sources:", ans)

    def test_search_api_error_reported_honestly(self):
        reg = self._make_registry(search_error="Search API quota exhausted (HTTP 429).")
        ev = gather_web_evidence("Latest Python release", reg)
        self.assertFalse(ev.success)
        ans = build_deterministic_fallback_answer("Latest Python release", ev)
        self.assertIn("429", ans)
        self.assertNotIn("Sources:", ans)

    def test_grounded_prompt_distinguishes_snippet_and_webpage(self):
        reg = self._make_registry(
            search_results=[
                {
                    "title": "Python 3.13 Release",
                    "url": "https://python.org/313",
                    "snippet": "Python 3.13 released.",
                    "published_date": "2024-10-07",
                }
            ],
            page_text="Full release notes: experimental JIT and free-threaded CPython.",
        )
        ev = gather_web_evidence("What is new in Python 3.13?", reg, max_pages=1)
        self.assertTrue(ev.success)
        prompt = build_grounded_prompt("What is new in Python 3.13?", ev)
        self.assertIn("RETRIEVED SEARCH RESULT SNIPPETS", prompt)
        self.assertIn("RETRIEVED WEBPAGE EXCERPTS (PARTIAL", prompt)
        self.assertIn("Never imply that you read a complete webpage", prompt)
        self.assertIn("2024-10-07", prompt)
        self.assertIn("https://python.org/313", prompt)

    def test_normal_answer_removes_source_appendix_urls_and_citation_markers(self):
        ev = WebEvidence(
            queries=["test"],
            sources=[
                RetrievedSource(
                    title="Real Article",
                    url="https://real.example.com/article",
                    snippet="Real fact.",
                    support_note="Retrieved webpage excerpt",
                )
            ],
        )
        model_out = "Here is the answer [1].\n\nSources:\n1. Fake — https://invented.invalid/fake"
        final = ensure_sources_section(model_out, ev)
        self.assertEqual(final, "Here is the answer.")
        self.assertNotIn("Sources:", final)
        self.assertNotIn("https://real.example.com/article", final)
        self.assertNotIn("https://invented.invalid/fake", final)

    def test_explicit_source_format_uses_only_retrieved_metadata(self):
        ev = WebEvidence(
            sources=[
                RetrievedSource(
                    title="Real Article",
                    url="https://real.example.com/article",
                    domain="real.example.com",
                    published_date="2026-03-04",
                    support_note="Search result snippet",
                )
            ],
        )
        answer = ensure_sources_section("A grounded answer.", ev, include_sources=True)
        self.assertIn("A grounded answer.", answer)
        self.assertIn("Real Article — real.example.com", answer)
        self.assertIn("2026-03-04", answer)
        self.assertIn("https://real.example.com/article", answer)
        self.assertNotIn("invented.invalid", answer)

    def test_conversation_sources_round_trip_and_legacy_turn_load(self):
        from core.context import ConversationContext

        source = {
            "title": "Python release notes",
            "domain": "python.org",
            "url": "https://python.org/releases/",
            "published_date": "2026-03-04",
            "snippet": "The release includes fixes.",
            "page_content": "Retrieved page excerpt.",
            "support_note": "Retrieved webpage excerpt",
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "conversation.json"
            context = ConversationContext(path=path)
            context.add_turn(
                "assistant", "The release includes fixes.",
                sources=[source], sources_requested=True,
            )
            reopened = ConversationContext(path=path)
            self.assertEqual(reopened.turns[0].sources, [source])
            self.assertTrue(reopened.turns[0].sources_requested)

            path.write_text(
                json.dumps([{"role": "assistant", "content": "Older answer", "timestamp": 1}]),
                encoding="utf-8",
            )
            legacy = ConversationContext(path=path)
            self.assertEqual(legacy.turns[0].content, "Older answer")
            self.assertEqual(legacy.turns[0].sources, [])
            self.assertFalse(legacy.turns[0].sources_requested)

    def test_agent_persists_structured_response_sources(self):
        from core.agent import Agent
        from core.context import ContextManager

        source = {
            "title": "Python documentation",
            "domain": "docs.python.org",
            "url": "https://docs.python.org/3/",
        }
        agent = Agent(registry=ToolRegistry(), ctx=ContextManager())
        agent._route_intent = lambda *_args: AgentResponse(
            message="A grounded answer.",
            sources=[source],
            sources_requested=True,
        )

        response = agent.process_input("Tell me about Python.")

        self.assertEqual(response.sources, [source])
        self.assertEqual(agent.ctx.conversation.turns[-1].sources, [source])
        self.assertTrue(agent.ctx.conversation.turns[-1].sources_requested)


# ---------------------------------------------------------------------------
# F. Webpage reading: publication date + JS-only SPA detection
# ---------------------------------------------------------------------------


class TestWebReaderEnhancements(unittest.TestCase):
    def test_extracts_published_date_from_meta_and_time(self):
        html_meta = (
            '<html><head><meta property="article:published_time" content="2026-05-01T10:00:00Z">'
            '<title>News</title></head><body><p>Body content here.</p></body></html>'
        )
        p1 = _ReadabilityParser()
        p1.feed(html_meta)
        p1.close()
        self.assertEqual(p1.published_date, "2026-05-01T10:00:00Z")

        html_time = '<html><body><time datetime="2026-06-15">June 15</time><p>Text.</p></body></html>'
        p2 = _ReadabilityParser()
        p2.feed(html_time)
        p2.close()
        self.assertEqual(p2.published_date, "2026-06-15")

    @patch("tools.web_reader.create_http_client")
    def test_js_only_page_reported_honestly(self, mock_client_factory):
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.headers.get.return_value = "text/html; charset=utf-8"
        mock_response.url = "https://example.com/"
        mock_response.raise_for_status = MagicMock()
        mock_response.text = (
            '<html><body><div id="root"></div>'
            '<noscript>You need to enable JavaScript to run this app.</noscript>'
            '<script src="/bundle.js"></script></body></html>'
        )
        mock_client = MagicMock()
        mock_client.stream.return_value.__enter__.return_value = mock_response
        mock_client_factory.return_value = mock_client

        result = WebReaderTool().execute(url="https://example.com/")
        self.assertEqual(result.status, ToolResultStatus.UNSUPPORTED)
        self.assertIn("JavaScript", result.error)


# ---------------------------------------------------------------------------
# G. End-to-end grounded pipeline through handle_ambiguous_intent
# ---------------------------------------------------------------------------


class TestEndToEndGroundedLLM(unittest.TestCase):
    def _research_registry(self):
        return TestEvidenceGroundingAndAntiHallucination()._make_registry(
            search_results=[
                {
                    "title": "Python 3.13.5 Released",
                    "url": "https://blog.python.org/3135",
                    "domain": "blog.python.org",
                    "snippet": "Python 3.13.5 is the fifth maintenance release.",
                    "published_date": "2026-03-04",
                }
            ],
            page_text="Python 3.13.5 includes security and bug fixes.",
        )

    @patch("core.llm.get_llm_provider")
    def test_grounded_answer_attaches_sources_and_never_streams_research_material(self, mock_provider_factory):
        from core.llm import handle_ambiguous_intent
        from core.providers.ollama_provider import OllamaProvider

        reg = self._research_registry()
        mock_ollama = MagicMock(spec=OllamaProvider)
        type(mock_ollama).__name__ = "OllamaProvider"
        mock_ollama.generate_response.return_value = AgentResponse(
            message="Python 3.13.5 is the fifth maintenance release [1].",
            should_continue=True,
        )
        mock_provider_factory.return_value = mock_ollama
        token_callback = MagicMock()

        with patch("core.llm.tool_registry", reg), \
             patch("core.llm.context_manager.get_context_summary", return_value={}):
            resp = handle_ambiguous_intent(
                "What is the latest Python 3.13 release?",
                on_token=token_callback,
            )

        self.assertIn("Python 3.13.5", resp.message)
        self.assertNotIn("Sources:", resp.message)
        self.assertNotIn("https://", resp.message)
        self.assertEqual(resp.sources[0]["url"], "https://blog.python.org/3135")
        self.assertEqual(resp.sources[0]["published_date"], "2026-03-04")
        self.assertFalse(resp.sources_requested)
        self.assertFalse(resp.streamed)
        token_callback.assert_not_called()
        self.assertIsNone(mock_ollama.generate_response.call_args.kwargs["on_token"])
        from main import format_cli_response
        self.assertNotIn(
            "Sources:",
            format_cli_response(AgentResponse(
                message=resp.message, sources=resp.sources, sources_requested=False,
            )),
        )
        # Ensure grounded prompt was sent to the model
        sent_messages = mock_ollama.generate_response.call_args[0][1]
        self.assertIn("RETRIEVED SEARCH RESULT SNIPPETS", sent_messages[-1]["content"])

    @patch("core.llm.get_llm_provider")
    def test_explicit_source_request_is_rendered_as_cli_text(self, mock_provider_factory):
        from core.llm import handle_ambiguous_intent
        from main import format_cli_response
        from core.providers.ollama_provider import OllamaProvider

        mock_ollama = MagicMock(spec=OllamaProvider)
        type(mock_ollama).__name__ = "OllamaProvider"
        mock_ollama.generate_response.return_value = AgentResponse(
            message="Python 3.13.5 is the fifth maintenance release.",
            should_continue=True,
        )
        mock_provider_factory.return_value = mock_ollama

        with patch("core.llm.tool_registry", self._research_registry()), \
             patch("core.llm.context_manager.get_context_summary", return_value={}):
            response = handle_ambiguous_intent(
                "What is the latest Python 3.13 release? Please include sources."
            )

        self.assertTrue(response.sources_requested)
        self.assertNotIn("Sources:", response.message)
        cli_text = format_cli_response(response)
        self.assertIn("Sources:", cli_text)
        self.assertIn("Python 3.13.5 Released", cli_text)
        self.assertIn("https://blog.python.org/3135", cli_text)

    @patch("core.llm.get_llm_provider")
    def test_source_only_followup_reuses_persisted_sources(self, mock_provider_factory):
        from core.context import ContextManager, ConversationTurn
        from core.llm import handle_ambiguous_intent
        from core.providers.ollama_provider import OllamaProvider

        sources = [{
            "title": "Python 3.13.5 Released",
            "domain": "blog.python.org",
            "url": "https://blog.python.org/3135",
        }]
        conversation = ContextManager()
        conversation.conversation.turns = [
            ConversationTurn(
                "assistant", "Python 3.13.5 is the latest maintenance release.",
                sources=sources,
            )
        ]
        mock_ollama = MagicMock(spec=OllamaProvider)
        type(mock_ollama).__name__ = "OllamaProvider"
        mock_provider_factory.return_value = mock_ollama

        with patch("core.llm.context_manager", conversation):
            response = handle_ambiguous_intent("Show sources")

        self.assertTrue(response.sources_requested)
        self.assertEqual(response.sources, sources)
        self.assertIn("previous answer", response.message)
        mock_ollama.generate_response.assert_not_called()

        conversation.conversation.turns.append(ConversationTurn("assistant", "A later answer without sources."))
        with patch("core.llm.context_manager", conversation):
            latest_response = handle_ambiguous_intent("Show sources")
        self.assertEqual(latest_response.sources, [])
        self.assertIn("don't have verified source metadata", latest_response.message)

    @patch("core.llm.get_llm_provider")
    def test_search_failure_returns_no_fabricated_sources(self, mock_provider_factory):
        from core.llm import handle_ambiguous_intent
        from core.providers.ollama_provider import OllamaProvider

        mock_ollama = MagicMock(spec=OllamaProvider)
        type(mock_ollama).__name__ = "OllamaProvider"
        mock_provider_factory.return_value = mock_ollama
        failed_registry = TestEvidenceGroundingAndAntiHallucination()._make_registry(
            search_error="Search provider unavailable."
        )
        with patch("core.llm.tool_registry", failed_registry), \
             patch("core.llm.context_manager.get_context_summary", return_value={}):
            response = handle_ambiguous_intent("What is the latest Python release?")

        self.assertEqual(response.sources, [])
        self.assertNotIn("Sources:", response.message)
        mock_ollama.generate_response.assert_not_called()


if __name__ == "__main__":
    unittest.main()
