"""
core/agent.py — The central agent / orchestrator for ZERO.

Responsibilities:
  - Understanding user intent (natural language + explicit commands)
  - Extracting entities and parameters
  - Selecting and executing tools
  - Planning multi-step tasks
  - Inspecting tool results and continuing based on them
  - Handling ambiguity
  - Recovering from recoverable failures
  - Confirming dangerous/destructive actions
  - Returning concise useful results

The agent communicates with tools through the ToolRegistry.
AI logic lives here, NOT in individual commands.
"""

from __future__ import annotations

import re
import json
import time
from typing import Any, Optional, Callable

from core.tools import (
    ToolRegistry, ToolResult, ToolResultStatus, SafetyLevel, tool_registry
)
from core.context import ContextManager, context_manager
from core.safety import requires_confirmation, format_confirmation_prompt
from core.config import config
from core.perf import PerfTrace, perf_log
from logger import logger, log_exception


# ------------------------------------------------------------------ #
# Query / entity normalisation                                         #
# ------------------------------------------------------------------ #

# Filler words that must never reach the search engine. "Find my physics
# notes" used to search for the literal string "my physics notes" and returned
# nothing; the search terms are "physics notes".
_LEADING_NOISE = re.compile(
    r'^(?:my|our|the|a|an|some|any|all|all\s+of|please)\s+', re.IGNORECASE
)
_TRAILING_NOISE = re.compile(r'[\s.?!,]+$')


def clean_query(text: str) -> str:
    """
    Normalises a user-supplied search target.

    Strips possessive/article filler ("my", "the", "a"...), surrounding quotes
    and trailing punctuation, while leaving the meaningful words untouched.
    """
    query = (text or "").strip().strip("'\"").strip()
    previous = None
    while query and query != previous:
        previous = query
        query = _LEADING_NOISE.sub("", query, count=1).strip()
    return _TRAILING_NOISE.sub("", query)


def _detect_resource_metric(text: str) -> str:
    """Maps a resource question to the ``process_top`` metric (cpu|memory)."""
    lower = (text or "").lower()
    if any(word in lower for word in ("ram", "memory")):
        return "memory"
    return "cpu"



# ------------------------------------------------------------------ #
# Intent Classification (rule-based, with LLM upgrade path)           #
# ------------------------------------------------------------------ #

class Intent:
    """Represents a parsed user intent."""

    def __init__(self, action: str, entities: dict = None,
                 raw_input: str = "", confidence: float = 1.0):
        self.action = action
        self.entities = entities or {}
        self.raw_input = raw_input
        self.confidence = confidence

    def __repr__(self):
        return f"Intent(action={self.action!r}, entities={self.entities})"


# ------------------------------------------------------------------ #
# Natural Language Intent Parser                                       #
# ------------------------------------------------------------------ #

class IntentParser:
    """
    Parses user input into structured intents.
    
    Uses pattern matching for known commands and NL patterns.
    Falls back to the existing command parser for traditional commands.
    When an LLM is configured, delegates ambiguous input to the LLM.
    """

    # Patterns matched in order of specificity
    _PATTERNS = [
        # Explicit commands (preserve existing)
        (r'^help$', 'help', {}),
        (r'^about$', 'about', {}),
        (r'^clear$', 'clear', {}),
        (r'^exit$', 'exit', {}),
        (r'^refresh(?:\s+apps)?$', 'refresh_apps', {}),
        (r'^show\s+more$', 'show_more', {}),

        # System info patterns
        (r'(?:what(?:\'s|\s+is)\s+(?:my\s+)?)?(?:cpu|processor)\s*(?:usage|utilization|load)',
         'system_info', {"metric": "cpu"}),
        (r'(?:what(?:\'s|\s+is)\s+(?:my\s+)?)?(?:ram|memory)\s*(?:usage|utilization)',
         'system_info', {"metric": "memory"}),
        (r'(?:what(?:\'s|\s+is)\s+(?:my\s+)?)?(?:disk|drive|storage)\s*(?:usage|space|left)',
         'system_info', {"metric": "disk"}),
        (r'(?:what(?:\'s|\s+is)\s+(?:my\s+)?)?battery\s*(?:status|level|life)?',
         'system_info', {"metric": "battery"}),
        (r'(?:how\s+much\s+(?:space|storage|disk)|space\s+left)',
         'system_info', {"metric": "disk"}),
        (r'system\s*(?:info(?:rmation)?)?$', 'system_info', {"metric": "all"}),

        # Volume / Audio
        (r'(?:set\s+)?volume\s+(?:to\s+)?(\d+)(?:\s*%)?', 'volume_set', {"_match_group": 1}),
        (r'(?:turn\s+)?(?:the\s+)?volume\s+(?:down|lower)\s+(?:to\s+)?(\d+)(?:\s*%)?',
         'volume_set', {"_match_group": 1}),
        (r'(?:turn\s+)?(?:the\s+)?volume\s+(?:up|higher)\s+(?:to\s+)?(\d+)(?:\s*%)?',
         'volume_set', {"_match_group": 1}),
        (r'mute(?:\s+(?:my\s+)?(?:computer|pc|audio|sound))?$', 'volume_mute', {}),
        (r'unmute(?:\s+(?:my\s+)?(?:computer|pc|audio|sound))?$', 'volume_unmute', {}),

        # Screenshot
        (r'(?:take\s+(?:a\s+)?)?screenshot', 'screenshot', {}),

        # Power
        (r'(?:lock)\s*(?:my\s+)?(?:computer|pc|screen)?$', 'system_lock', {}),
        (r'(?:put\s+(?:my\s+)?(?:computer|pc)\s+to\s+)?sleep$', 'system_sleep', {}),
        (r'shutdown|shut\s+down', 'system_shutdown', {}),
        (r'restart|reboot', 'system_restart', {}),
        (r'hibernate', 'system_hibernate', {}),

        # Process management
        (r'(?:what(?:\'s|\s+is|\s+are)\s+)?(?:running|active)\s*(?:apps?|applications?|processes?)?',
         'process_list', {}),
        (r'(?:what(?:\'s|\s+is|\s+are)\s+)?(?:using|consuming|taking|eating)\s+(?:up\s+)?(?:the\s+)?(?:most|all)\s+(?:of\s+)?(?:my\s+)?(?:cpu|processor|memory|ram)',
         'process_top', {}),
        (r'(?:show\s+me\s+)?(?:the\s+)?top\s+processes?', 'process_top', {}),
        (r'close\s+(.+)', 'process_close', {"_match_group": 1}),
        (r'kill\s+(.+)', 'process_close', {"_match_group": 1}),

        # Multi-step: "find <thing> and open/tell me the newest one"
        (r'(?:find|search\s+for|look\s+for|locate|where\s+is)\s+(.+?)\s+and\s+(?:then\s+)?(?:open|show|launch|play)\s+(?:me\s+)?(?:the\s+)?(?:newest|latest|most\s+recent)(?:\s+one)?',
         'find_newest_open', {"_match_group": 1}),
        (r'(?:find|search\s+for|look\s+for|locate|where\s+is)\s+(.+?)\s+and\s+(?:tell\s+me\s+|show\s+me\s+)?(?:which|what)\s+(?:one\s+)?(?:is\s+)?(?:the\s+)?(?:newest|latest|most\s+recent)',
         'find_newest_info', {"_match_group": 1}),
        (r'(?:tell\s+me\s+)?(?:which|what)\s+(?:one\s+)?(?:of\s+)?(.+?)\s+is\s+(?:the\s+)?(?:newest|latest|most\s+recent)',
         'find_newest_info', {"_match_group": 1}),

        # File operations — natural language
        (r'(?:find|search\s+for|look\s+for|locate)\s+(?:my\s+)?(?:duplicate|dupe)\s+(?:photos?|images?|pictures?)',
         'find_duplicates', {"type": "photo"}),
        (r'(?:find|search\s+for|look\s+for|locate)\s+(?:my\s+)?(?:duplicate|dupe)\s+(.+)',
         'find_duplicates', {"_match_group": 1}),
        (r'(?:show\s+me\s+)?(?:the\s+)?(?:biggest|largest)\s+files?\s+(?:in\s+)?(.+)',
         'largest_files', {"_match_group": 1}),
        (r'(?:organize|clean\s+up|sort)\s+(?:my\s+)?(.+)',
         'organize', {"_match_group": 1}),
        (r'(?:show\s+me|open)\s+(?:my\s+)?(\w+)$', 'open_or_show', {"_match_group": 1}),

        # Clipboard
        (r'(?:copy\s+to\s+clipboard|clipboard\s+copy)\s+(.+)',
         'clipboard_write', {"_match_group": 1}),
        (r'(?:what(?:\'s|\s+is)\s+(?:in\s+(?:my\s+)?)?clipboard|paste|clipboard)',
         'clipboard_read', {}),
        (r'clear\s+clipboard', 'clipboard_clear', {}),

        # Network
        (r'(?:network|internet|wifi|wi-fi)\s*(?:status|info)?',
         'network_info', {}),
        (r'(?:am\s+i\s+)?(?:connected|online)', 'network_info', {}),

        # Create
        (r'create\s+(?:a\s+)?folder\s+(?:called\s+|named\s+)?["\']?(.+?)["\']?\s*(?:on\s+(?:my\s+)?desktop)?$',
         'create_folder', {"_match_group": 1}),
        (r'create\s+(?:a\s+)?file\s+(?:called\s+|named\s+)?["\']?(.+?)["\']?$',
         'create_file', {"_match_group": 1}),
        (r'(?:make|new)\s+(?:a\s+)?folder\s+(?:called\s+|named\s+)?["\']?(.+?)["\']?$',
         'create_folder', {"_match_group": 1}),

        # File management with "to" separator
        (r'(?:move|mv)\s+(.+?)\s+(?:to|into)\s+(.+)',
         'move', {"_match_groups": [1, 2]}),
        (r'(?:copy|cp)\s+(.+?)\s+(?:to|into)\s+(.+)',
         'copy', {"_match_groups": [1, 2]}),
        (r'(?:rename)\s+(.+?)\s+(?:to)\s+(.+)',
         'rename', {"_match_groups": [1, 2]}),
        (r'(?:delete|remove|rm)\s+(.+)', 'delete', {"_match_group": 1}),

        # Web / Weather / URLs (must precede generic open/find/info file patterns)
        (r'(?:what(?:\'s|\s+is)\s+(?:the\s+)?)?(?:weather|forecast|temperature)(?:\s+(?:in|for|at)\s+(.+?))?[?.!]*$',
         'get_weather', {"_match_group": 1}),
        (r'(?:web\s+search|search\s+(?:the\s+)?(?:web|internet|online)|google)\s+(?:for\s+)?(.+)',
         'web_search', {"_match_group": 1}),
        (r'(?:read|open|fetch|summarize|check)\s+(https?://\S+)',
         'read_webpage', {"_match_group": 1}),

        # Open
        (r'open\s+(.+)', 'open', {"_match_group": 1}),

        # Find
        (r'(?:find|search\s+for|look\s+for|search|locate|where\s+is)\s+(.+)',
         'find', {"_match_group": 1}),

        # Info (file/app info; general "what is <non-file>" questions route to LLM)
        (r'(?:info(?:rmation)?\s+(?:about\s+|on\s+)?|what\s+is\s+this\s+(?:file|folder)\s+|tell\s+me\s+about\s+(?:the\s+file\s+)?)(.+)',
         'info', {"_match_group": 1}),

        # Memory / Remember
        (r'(?:remember\s+(?:that\s+)?|note\s+(?:that\s+)?)(.+)',
         'remember_fact', {"_match_group": 1}),
    ]

    def parse(self, raw_input: str) -> Intent:
        """
        Parses raw user input into a structured Intent.
        
        Priority:
        1. Pattern matching against known intents
        2. Fallback to traditional command parser
        3. Unknown / candidate for LLM routing
        """
        text = raw_input.strip()
        if not text:
            return Intent(action="empty", raw_input=raw_input)

        text_lower = text.lower()

        # Try each pattern
        for pattern, action, entities_template in self._PATTERNS:
            m = re.match(pattern, text_lower)
            if m:
                entities = dict(entities_template)
                # Extract match groups
                if "_match_group" in entities:
                    group_idx = entities.pop("_match_group")
                    try:
                        entities["target"] = m.group(group_idx).strip().strip("'\"")
                    except (IndexError, AttributeError):
                        entities["target"] = ""
                if "_match_groups" in entities:
                    group_indices = entities.pop("_match_groups")
                    try:
                        entities["source"] = m.group(group_indices[0]).strip().strip("'\"")
                        entities["destination"] = m.group(group_indices[1]).strip().strip("'\"")
                    except (IndexError, AttributeError):
                        pass

                return Intent(
                    action=action,
                    entities=entities,
                    raw_input=raw_input,
                    confidence=0.9,
                )

        # Fallback: treat as unknown / natural language for LLM
        return Intent(
            action="unknown",
            entities={"raw": text},
            raw_input=raw_input,
            confidence=0.0,
        )


# ------------------------------------------------------------------ #
# Agent Orchestrator                                                   #
# ------------------------------------------------------------------ #

class Agent:
    """
    Central agent orchestrator for ZERO.
    
    Workflow:
    1. Receive user input
    2. Parse intent (rule-based + optional LLM)
    3. Select appropriate tool(s)
    4. Check safety, request confirmation if needed
    5. Execute tool(s)
    6. Inspect results, plan next steps if multi-step
    7. Format and return response
    """

    def __init__(self, registry: ToolRegistry = None,
                 ctx: ContextManager = None):
        self.registry = registry or tool_registry
        self.ctx = ctx or context_manager
        self.parser = IntentParser()
        self._llm_provider = None  # Set when AI is configured
        self.pending_confirmation: dict | None = None

    # ------------------------------------------------------------------ #
    # Main entry point                                                     #
    # ------------------------------------------------------------------ #

    def process_input(self, raw_input: str, status_callback: Optional[Callable[[str], None]] = None,
                      on_token: Optional[Callable[[str], None]] = None) -> AgentResponse:
        """
        Processes user input through the full agent pipeline.
        Returns a structured AgentResponse.

        ``status_callback`` receives short status strings ("Thinking..."), and
        ``on_token`` receives streamed answer chunks when a front end wants to
        render generated text as it arrives. Both are optional — with neither,
        the pipeline behaves exactly as before.
        """
        trace = PerfTrace("agent.process_input")

        # Record in conversation context
        self.ctx.conversation.add_turn("user", raw_input)
        self.ctx.session.record_command()

        # Resolve an explicit confirmation before parsing as ordinary LLM text.
        confirmation = self._resolve_confirmation(raw_input)
        if confirmation is not None:
            self.ctx.conversation.add_turn("assistant", confirmation.message,
                                            tool_calls=confirmation.tool_calls,
                                            tool_results=confirmation.tool_results)
            return confirmation

        # Parse intent
        with trace.stage("parse"):
            intent = self.parser.parse(raw_input)
        logger.info(f"Agent: parsed intent={intent.action}, entities={intent.entities}")

        # Route to handler
        begin = time.perf_counter()
        try:
            response = self._route_intent(intent, status_callback, on_token)
        except Exception as e:
            # Never let an unexpected failure escape as a bare "internal error":
            # log the full diagnostic record and tell the user what happened.
            log_exception(e, component="agent", stage=f"route_intent[{intent.action}]",
                          context=f"input={raw_input[:200]!r}")
            response = AgentResponse(
                message=(
                    f"Sorry — something went wrong handling that "
                    f"({type(e).__name__}: {e}).\n"
                    "Details were written to logs/zero.log."
                ),
                should_continue=True,
            )
        trace.add("route", time.perf_counter() - begin)

        if response.special == "confirm" and response.data:
            self.pending_confirmation = {
                "tool_name": response.data.get("tool_name", ""),
                "params": response.data.get("params", {}),
                "expires": time.monotonic() + 120.0,
            }

        # Record response
        self.ctx.conversation.add_turn(
            "assistant",
            response.message,
            tool_calls=response.tool_calls,
            tool_results=response.tool_results,
            sources=response.sources,
            sources_requested=response.sources_requested,
        )

        response.perf = trace
        trace.log()
        return response

    def _resolve_confirmation(self, raw_input: str) -> AgentResponse | None:
        """Approve or cancel the one currently pending destructive action."""
        if self.pending_confirmation is None:
            return None

        pending = self.pending_confirmation
        answer = (raw_input or "").strip().lower()
        if answer not in ("yes", "y", "confirm", "cancel", "no", "n"):
            return AgentResponse(
                message="Please respond `yes` to confirm or `no` to cancel the pending action.",
                should_continue=True,
                special="confirm",
                data=pending,
            )

        self.pending_confirmation = None
        if time.monotonic() > pending["expires"]:
            return AgentResponse(
                message="The confirmation expired. Please request the action again.",
                should_continue=True,
            )
        if answer in ("cancel", "no", "n"):
            return AgentResponse(message="Action cancelled.", should_continue=True)

        tool_name = pending["tool_name"]
        params = pending["params"]
        tool = self.registry.get(tool_name)
        if not tool:
            return AgentResponse(message=f'Capability "{tool_name}" is not available.', should_continue=True)

        self.ctx.session.record_tool_invocation()
        result = self.registry.execute_tool(tool_name, params)
        if result.success:
            message = result.message or "Action completed."
        else:
            message = result.message or result.error or "Action could not be completed."
        return AgentResponse(
            message=message,
            should_continue=True,
            data=result.data,
            tool_calls=[{"name": tool_name, "arguments": params}],
            tool_results=[result.to_dict()],
        )

    # ------------------------------------------------------------------ #
    # Intent routing                                                       #
    # ------------------------------------------------------------------ #

    def _route_intent(self, intent: Intent, status_callback: Optional[Callable[[str], None]] = None,
                      on_token: Optional[Callable[[str], None]] = None) -> AgentResponse:
        """Routes an intent to the appropriate tool or handler."""
        action = intent.action

        # Built-in non-tool commands
        if action == "empty":
            return AgentResponse(message="", should_continue=True, silent=True)
        if action == "exit":
            return AgentResponse(message="Goodbye!", should_continue=False)
        if action == "help":
            return AgentResponse(message="__HELP__", should_continue=True, special="help")
        if action == "about":
            return AgentResponse(message="__ABOUT__", should_continue=True, special="about")
        if action == "clear":
            return AgentResponse(message="", should_continue=True, special="clear")
        if action == "refresh_apps":
            return AgentResponse(message="__REFRESH__", should_continue=True, special="refresh_apps")
        if action == "show_more":
            return AgentResponse(message="__SHOW_MORE__", should_continue=True, special="show_more")

        # Explicit web searches must use the evidence-grounded research path,
        # rather than returning unverified provider snippets as the final answer.
        if action == "web_search":
            return self._handle_with_llm(intent, status_callback, on_token)

        # Map intents to tool names
        tool_mapping = self._get_tool_mapping(intent)

        if tool_mapping:
            return self._execute_tool_chain(tool_mapping, intent)

        # Multi-step tasks that need data passed between two tool operations
        if action == "find_newest_open":
            return self._handle_find_newest(intent, open_it=True)
        if action == "find_newest_info":
            return self._handle_find_newest(intent, open_it=False)

        # Try the traditional parser for backward compatibility
        from parser import parse_command
        parsed = parse_command(intent.raw_input)
        if parsed.get("command") != "unknown":
            return AgentResponse(
                message="__LEGACY__",
                should_continue=True,
                special="legacy",
                data=parsed,
            )

        # Unknown — route to LLM
        return self._handle_with_llm(intent, status_callback, on_token)

    # ------------------------------------------------------------------ #
    # Tool mapping                                                         #
    # ------------------------------------------------------------------ #

    def _get_tool_mapping(self, intent: Intent) -> list[dict] | None:
        """
        Maps an intent to a sequence of tool calls.
        Returns a list of {tool_name, params} dicts, or None if no mapping.
        """
        action = intent.action
        entities = intent.entities

        # Resource usage: pick the metric from the phrasing ("most RAM" vs "most CPU")
        if action == "process_top":
            params = {k: v for k, v in entities.items() if k != "target"}
            params["metric"] = _detect_resource_metric(intent.raw_input)
            return [{"tool_name": "process_top", "params": params}]

        # Simple 1:1 mappings
        simple_map = {
            "system_info": "system_info",
            "volume_set": "volume_set",
            "volume_mute": "volume_mute",
            "volume_unmute": "volume_unmute",
            "screenshot": "screenshot",
            "system_lock": "system_lock",
            "system_sleep": "system_sleep",
            "system_shutdown": "system_shutdown",
            "system_restart": "system_restart",
            "system_hibernate": "system_hibernate",
            "process_list": "process_list",
            "process_close": "process_close",
            "clipboard_read": "clipboard_read",
            "clipboard_write": "clipboard_write",
            "clipboard_clear": "clipboard_clear",
            "network_info": "network_info",
            "find_duplicates": "find_duplicates",
            "largest_files": "largest_files",
        }

        if action in simple_map:
            tool_name = simple_map[action]
            tool = self.registry.get(tool_name)
            if tool:
                return [{"tool_name": tool_name, "params": entities}]
            return None

        if action == "get_weather":
            if self.registry.get("get_weather"):
                city = (entities.get("target") or "").strip()
                params = {"city": city} if city else {}
                return [{"tool_name": "get_weather", "params": params}]
            return None
        if action == "web_search":
            if self.registry.get("web_search"):
                query = (entities.get("target") or "").strip().rstrip("?.!")
                return [{"tool_name": "web_search", "params": {"query": query}}]
            return None
        if action == "read_webpage":
            if self.registry.get("read_webpage"):
                url = (entities.get("target") or "").strip().rstrip(".,;)")
                return [{"tool_name": "read_webpage", "params": {"url": url}}]
            return None

        # File operations that need search resolution first
        if action == "open":
            return [{"tool_name": "open", "params": self._parse_open_entities(entities)}]
        if action == "find":
            return [{"tool_name": "find", "params": self._parse_find_entities(entities)}]
        if action == "info":
            return [{"tool_name": "info", "params": self._parse_find_entities(entities)}]
        if action == "remember_fact":
            return [{"tool_name": "remember_fact", "params": {"fact": entities.get("target", "")}}]
        if action == "create_file":
            return [{"tool_name": "create_file", "params": {"name": entities.get("target", "")}}]
        if action == "create_folder":
            return [{"tool_name": "create_folder", "params": {"name": entities.get("target", "")}}]
        if action == "rename":
            return [{"tool_name": "rename", "params": {
                "old_name": entities.get("source", ""),
                "new_name": entities.get("destination", ""),
            }}]
        if action == "copy":
            return [{"tool_name": "copy", "params": {
                "item_name": entities.get("source", ""),
                "dest_name": entities.get("destination", ""),
            }}]
        if action == "move":
            return [{"tool_name": "move", "params": {
                "item_name": entities.get("source", ""),
                "dest_name": entities.get("destination", ""),
            }}]
        if action == "delete":
            return [{"tool_name": "delete", "params": {"target": entities.get("target", "")}}]
        if action == "open_or_show":
            # Could be "show me my downloads" -> open folder
            return [{"tool_name": "open", "params": self._parse_open_entities(entities)}]

        return None

    def _parse_open_entities(self, entities: dict) -> dict:
        """Parse open-command entities, detecting type filters."""
        target = clean_query(entities.get("target", ""))
        return {"target": target, "target_type": "any"}

    def _parse_find_entities(self, entities: dict) -> dict:
        """Parse find-command entities, detecting type filters."""
        target = clean_query(entities.get("target", ""))
        return {"query": target, "target_type": "any"}

    # ------------------------------------------------------------------ #
    # Multi-step: find the newest match, then open it / report it          #
    # ------------------------------------------------------------------ #

    def _handle_find_newest(self, intent: Intent, open_it: bool = False) -> AgentResponse:
        """
        Two-step task: "find <query> and open the newest one" (or "which is newest").

        Executes real tool operations through the registry:
            1. ``find_newest`` — locate the most recently modified match
            2. ``open`` with the resolved path — no second search, no LLM round
        """
        query = clean_query(intent.entities.get("target", ""))
        if not query:
            return AgentResponse(message="What should I look for?", should_continue=True)

        self.ctx.session.record_tool_invocation()
        result = self.registry.execute_tool("find_newest", {"query": query})
        tool_calls = [{"name": "find_newest", "arguments": {"query": query}}]
        tool_results = [result.to_dict()]

        logger.info(
            f"Agent: tool=find_newest status={result.status.value} "
            f"time={result.metadata.get('execution_time_ms', '?')}ms"
        )

        if not result.success:
            return AgentResponse(
                message=result.message or result.error or f'Nothing found for "{query}".',
                should_continue=True,
                tool_calls=tool_calls,
                tool_results=tool_results,
            )

        data = result.data or {}
        message = result.message
        path = data.get("path")

        if open_it and path:
            self.ctx.session.record_tool_invocation()
            open_result = self.registry.execute_tool("open", {"path": path})
            tool_calls.append({"name": "open", "arguments": {"path": path}})
            tool_results.append(open_result.to_dict())

            logger.info(
                f"Agent: tool=open status={open_result.status.value} "
                f"time={open_result.metadata.get('execution_time_ms', '?')}ms"
            )
            if not open_result.success:
                detail = open_result.message or open_result.error or "Could not open the file."
                message = f"{message}\n{detail}"
            elif open_result.message:
                message = f"{message}\n{open_result.message}"

        return AgentResponse(
            message=message,
            should_continue=True,
            data=data,
            tool_calls=tool_calls,
            tool_results=tool_results,
        )

    # ------------------------------------------------------------------ #
    # Tool execution                                                       #
    # ------------------------------------------------------------------ #

    def _execute_tool_chain(self, tool_chain: list[dict],
                            intent: Intent) -> AgentResponse:
        """
        Executes a sequence of tools, passing results forward.
        Handles safety checks and confirmations.
        """
        results = []
        for step in tool_chain:
            tool_name = step["tool_name"]
            params = step["params"]

            tool = self.registry.get(tool_name)
            if not tool:
                return AgentResponse(
                    message=f'Capability "{tool_name}" is not available.',
                    should_continue=True,
                )

            # Safety check
            if requires_confirmation(tool_name, tool.safety_level, params):
                prompt = format_confirmation_prompt(tool_name, params, tool.description)
                self.pending_confirmation = {
                    "tool_name": tool_name,
                    "params": dict(params),
                    "expires": time.monotonic() + 120.0,
                }
                return AgentResponse(
                    message=prompt,
                    should_continue=True,
                    special="confirm",
                    data={
                        "tool_name": tool_name,
                        "params": params,
                        "confirmation_prompt": prompt,
                    },
                )

            # Execute
            self.ctx.session.record_tool_invocation()
            result = self.registry.execute_tool(tool_name, params)
            results.append(result)

            logger.info(
                f"Agent: tool={tool_name} status={result.status.value} "
                f"time={result.metadata.get('execution_time_ms', '?')}ms"
            )

            if not result.success:
                if result.status == ToolResultStatus.CONFIRMATION_NEEDED:
                    return AgentResponse(
                        message=result.message,
                        should_continue=True,
                        special="confirm",
                        data=result.data,
                    )
                self.ctx.session.record_error()
                return AgentResponse(
                    message=result.message or result.error,
                    should_continue=True,
                )

        # Combine results
        if len(results) == 1:
            r = results[0]
            return AgentResponse(
                message=r.message,
                should_continue=True,
                data=r.data,
            )

        # Multi-step: combine messages
        combined_msg = "\n".join(r.message for r in results if r.message)
        return AgentResponse(
            message=combined_msg,
            should_continue=True,
            data=[r.data for r in results],
        )

    # ------------------------------------------------------------------ #
    # LLM integration (upgrade path)                                      #
    # ------------------------------------------------------------------ #

    def _handle_with_llm(self, intent: Intent, status_callback: Optional[Callable[[str], None]] = None,
                         on_token: Optional[Callable[[str], None]] = None) -> AgentResponse:
        """
        Handles ambiguous input by routing to the LLM provider.
        """
        from core.llm import handle_ambiguous_intent
        return handle_ambiguous_intent(intent.raw_input, status_callback=status_callback,
                                       on_token=on_token)

    def configure_llm(self, provider) -> None:
        """Configure the LLM provider for natural language understanding."""
        self._llm_provider = provider
        logger.info(f"Agent: LLM provider configured: {type(provider).__name__}")


# ------------------------------------------------------------------ #
# Agent Response                                                       #
# ------------------------------------------------------------------ #

class AgentResponse:
    """Structured response from the agent."""

    def __init__(self, message: str, should_continue: bool = True,
                 silent: bool = False, special: str = "",
                 data: Any = None, tool_calls: list[dict] = None, tool_results: list[dict] = None,
                 streamed: bool = False, perf=None,
                 sources: list[dict] | None = None, sources_requested: bool = False):
        self.message = message
        self.should_continue = should_continue
        self.silent = silent       # Don't print anything
        self.special = special     # Special handler name
        self.data = data           # Additional structured data
        self.tool_calls = tool_calls or []
        self.tool_results = tool_results or []
        self.streamed = streamed   # True when message was already streamed to the caller
        self.perf = perf           # Optional PerfTrace for this request
        self.sources = sources or []
        self.sources_requested = sources_requested



# Global singleton
agent = Agent()


# ------------------------------------------------------------------ #
# Regression tests for the "hello" internal error                     #
# ------------------------------------------------------------------ #
#
# The exact production failure (v0.6.1 perf pass):
#   TypeError: handle_ambiguous_intent() got an unexpected keyword
#   argument 'on_token'
#
# ``Agent.process_input`` always passes ``on_token`` (needed for CLI
# token streaming) into ``_route_intent`` -> ``_handle_with_llm`` ->
# ``core.llm.handle_ambiguous_intent``. When that function's signature did
# not accept ``on_token``, EVERY ambiguous utterance ("hello",
# "how are you?", "do something weird...") raised TypeError and surfaced
# as "An internal error occurred". Keep these tests green so the shortest
# path (user -> LLM -> response) never breaks again.

import unittest as _unittest
import inspect as _inspect


class TestOnTokenPlumbing(_unittest.TestCase):
    def test_handle_ambiguous_intent_accepts_on_token(self):
        from core.llm import handle_ambiguous_intent
        params = _inspect.signature(handle_ambiguous_intent).parameters
        self.assertIn("on_token", params)

    def test_agent_forwards_on_token_without_type_error(self):
        import core.llm as _llm
        calls = {}

        def _fake(raw, status_callback=None, on_token=None):
            calls["on_token"] = on_token
            return AgentResponse(message="ok", should_continue=True)

        original = _llm.handle_ambiguous_intent
        _llm.handle_ambiguous_intent = _fake
        try:
            from core.tools import ToolRegistry
            from core.context import ContextManager
            agent_for_test = Agent(registry=ToolRegistry(), ctx=ContextManager())
            marker = object()
            resp = agent_for_test._handle_with_llm(
                Intent(action="unknown", raw_input="hello"), on_token=marker)
            self.assertEqual(resp.message, "ok")
            self.assertIs(calls["on_token"], marker)
        finally:
            _llm.handle_ambiguous_intent = original

    def test_process_input_hello_reaches_llm_without_internal_error(self):
        import core.llm as _llm
        original = _llm.handle_ambiguous_intent
        _llm.handle_ambiguous_intent = lambda raw, status_callback=None, on_token=None: \
            AgentResponse(message="Hello! How can I help?", should_continue=True)
        try:
            from core.tools import ToolRegistry
            from core.context import ContextManager
            agent_for_test = Agent(registry=ToolRegistry(), ctx=ContextManager())
            resp = agent_for_test.process_input(
                "hello", on_token=lambda tok: None)
            self.assertIn("Hello", resp.message)
        finally:
            _llm.handle_ambiguous_intent = original
