"""
core/llm.py — LLM Provider Interface for ZERO.

Handles communication with LLM providers (OpenAI, Anthropic, Google, Ollama).
Routes unknown natural language intents to the LLM for tool selection and planning.

v0.6.2 performance contract
---------------------------
* The provider (and therefore the HTTP client) is built once and reused —
  building one costs 0.2–0.9 s, which used to be paid on every single message.
* Prompts are bounded: recent turns only, messages and tool results truncated.
* Tool schemas are never sent "all at once" as a fallback. A request either
  matches a small keyword-selected tool set, gets a tiny core set, or gets no
  tools at all (pure conversation). 33 tool schemas ≈ 9 KB of prompt ≈ 28 s of
  prompt processing on an i3.
* Conversation with no tools is streamed, so the user sees the first token in
  ~150 ms instead of waiting for the whole answer.
"""

import json
import re
from abc import ABC, abstractmethod
from collections import OrderedDict
from typing import Any, List, Dict, Callable, Optional

from core.tools import tool_registry, ToolResultStatus
from core.context import context_manager
from core.config import config
from core.agent import AgentResponse
from core.perf import PerfTrace, perf_log
from logger import logger, log_exception

class LLMProvider(ABC):
    @abstractmethod
    def generate_response(
        self, system_prompt: str, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]],
        status_callback: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> AgentResponse:
        """Generates a response from the LLM, potentially calling tools."""
        pass


class DummyLLMProvider(LLMProvider):
    """Fallback provider when no AI is configured."""
    def generate_response(
        self, system_prompt: str, messages: List[Dict[str, Any]], tools: List[Dict[str, Any]],
        status_callback: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> AgentResponse:
        return AgentResponse(
            message='I didn\'t understand that. To enable AI, configure an AI provider in settings. Type "help" to see available built-in commands.',
            should_continue=True,
        )


# --------------------------------------------------------------------------- #
# Provider factory (cached)                                                     #
# --------------------------------------------------------------------------- #

# Building an OllamaProvider builds an HTTP client (~0.2–0.9 s measured).
# Providers are therefore cached per configuration and reused for the whole run.
_PROVIDER_CACHE: "OrderedDict[tuple, LLMProvider]" = OrderedDict()
_MAX_CACHED_PROVIDERS = 4


def _provider_key() -> tuple:
    """Identity of the current provider configuration."""
    return (
        str(config.get("ai.provider", "none")).lower(),
        str(config.get("ai.model", "")),
        str(config.get("ai.ollama_host", "")),
        str(config.get("ai.base_url", "")),
        bool(config.get("ai.api_key", "")),
    )


def build_llm_provider() -> LLMProvider:
    """Creates a new provider instance for the current configuration."""
    provider_name = str(config.get("ai.provider", "none")).lower()

    if provider_name == "openai":
        try:
            from core.providers.openai_provider import OpenAIProvider
            return OpenAIProvider()
        except ImportError:
            logger.error("OpenAI package not installed. Run 'pip install openai'.")
        except ValueError as e:
            logger.error(str(e))

    elif provider_name == "ollama":
        try:
            from core.providers.ollama_provider import OllamaProvider
            return OllamaProvider()
        except ImportError:
            logger.error("Ollama package not installed. Run 'pip install ollama'.")
        except Exception as e:
            log_exception(e, component="llm", stage="provider_init",
                          context=f"provider={provider_name}")

    # Fall back to dummy provider
    return DummyLLMProvider()


def get_llm_provider() -> LLMProvider:
    """
    Returns the configured LLM provider, rebuilding only when the AI
    configuration actually changed. The cache is bounded, so changing the
    configuration repeatedly (e.g. in tests) cannot leak providers.
    """
    key = _provider_key()
    cached = _PROVIDER_CACHE.get(key)
    if cached is not None:
        _PROVIDER_CACHE.move_to_end(key)
        return cached

    provider = build_llm_provider()
    _PROVIDER_CACHE[key] = provider
    while len(_PROVIDER_CACHE) > _MAX_CACHED_PROVIDERS:
        _PROVIDER_CACHE.popitem(last=False)
    logger.info(f"LLM: provider ready: {type(provider).__name__} (cached for reuse).")
    return provider


def reset_llm_provider() -> None:
    """Drops cached providers (used by tests and after a config change)."""
    _PROVIDER_CACHE.clear()


# Setup the system prompt for the agent
SYSTEM_PROMPT = """
You are {name}, a powerful Windows AI assistant.
Your personality: {personality}

Your goal is to help the user manage their computer, files, and applications.
You have access to a variety of tools. Use them to fulfill the user's requests.

Current Context:
{context}

Guidelines:
1. Be concise. Do not explain your steps unless asked.
2. If a destructive action is requested, use the tools — the system will automatically ask for confirmation.
3. If you don't know how to do something, admit it.
4. When you finish a multi-step task, summarize what you accomplished simply.
"""

def handle_ambiguous_intent(intent_raw: str, status_callback: Optional[Callable[[str], None]] = None,
                           on_token: Optional[Callable[[str], None]] = None) -> AgentResponse:
    """
    Called by Agent when a command doesn't match any built-in regex pattern.
    Formats the context and calls the LLM.
    """
    provider = get_llm_provider()
    
    # Format system prompt with current context
    context_data = context_manager.get_context_summary()
    name = config.get("assistant.name", "ZERO")
    personality = config.get("assistant.personality", "helpful, concise, natural")
    system_prompt = SYSTEM_PROMPT.format(name=name, personality=personality, context=json.dumps(context_data, indent=2))
    
    # Prepare messages
    try:
        max_turns = int(config.get("context.max_turns", 6) or 6)
        max_msg_chars = int(config.get("context.max_message_chars", 1200) or 1200)
    except Exception:
        max_turns = 6
        max_msg_chars = 1200

    history = context_manager.conversation.get_recent(max_turns)
    messages = []
    for turn in history:
        # Convert our history format to a standard LLM format
        role = "assistant" if turn.role == "assistant" else "user"
        
        if role == "assistant" and getattr(turn, "tool_calls", None):
            # If the assistant used tools, inject the tool call message
            content = (turn.content or "")[:max_msg_chars]
            messages.append({
                "role": "assistant",
                "content": content,
                "tool_calls": turn.tool_calls
            })
            # Followed by tool results
            for res in getattr(turn, "tool_results", []) or []:
                res_text = json.dumps(res) if isinstance(res, dict) else str(res)
                if len(res_text) > max_msg_chars:
                    res_text = res_text[:max_msg_chars] + "...[truncated]"
                messages.append({
                    "role": "tool",
                    "content": res_text
                })
        else:
            content = (turn.content or "")[:max_msg_chars]
            messages.append({"role": role, "content": content})
    
    # Append the current unknown intent
    messages.append({"role": "user", "content": intent_raw[:max_msg_chars]})
    
    # Fast path for conversational intents to save LLM prompt-processing time
    import re
    conversational_pattern = re.compile(
        r'^(hi|hello|hey|who are you|how are you|what are you|thanks|thank you|ok|okay|cool|good|awesome|yes|no)\b', 
        re.IGNORECASE
    )
    
    if len(intent_raw) < 50 and conversational_pattern.match(intent_raw.strip()):
        logger.info("LLM: Conversational intent detected. Bypassing tool schemas for speed.")
        tool_schemas = []
    else:
        # Prepare tools but filter them heuristically to keep the prompt small
        # This reduces local LLM evaluation time from ~25s down to ~4s on a 4GB machine.
        all_schemas = tool_registry.get_schemas()
        intent_lower = intent_raw.lower()
        active_tools = set()
        
        mapping = {
            # File / Folder Operations
            "find": ["find", "find_newest"], "search": ["find"], "where": ["find", "info"],
            "note": ["find"], "notes": ["find"],
            "open": ["open"], "launch": ["open"], "start": ["open"], "play": ["open"],
            "info": ["info"], "size": ["info", "largest_files"], "large": ["largest_files"],
            "largest": ["largest_files"], "biggest": ["largest_files"],
            "create": ["create_file", "create_folder"], "make": ["create_file", "create_folder"],
            "new": ["create_file", "create_folder"],
            "rename": ["rename"],
            "copy": ["copy"], "move": ["move"],
            "delete": ["delete"], "remove": ["delete"], "trash": ["delete"],
            "zip": ["zip", "unzip"], "extract": ["unzip"], "compress": ["zip"],
            "unzip": ["unzip"],
            "duplicate": ["find_duplicates"], "similar": ["find_duplicates"],
            "read": ["read_file", "summarize_file"], "summarize": ["summarize_file"],
            "content": ["read_file", "summarize_file"],
            "remember": ["remember_fact"], "note that": ["remember_fact"],
            
            # System Info & Power
            "system": ["system_info"], "computer": ["system_info"], "pc": ["system_info"],
            "cpu": ["system_info"], "processor": ["system_info"],
            "ram": ["system_info"], "memory": ["system_info"],
            "battery": ["system_info"], "power": ["system_info"],
            "disk": ["system_info"], "storage": ["system_info"], "space": ["system_info"],
            
            # Audio
            "volume": ["volume_set", "volume_mute", "volume_unmute"],
            "sound": ["volume_set", "volume_mute", "volume_unmute"],
            "audio": ["volume_set", "volume_mute", "volume_unmute"],
            "mute": ["volume_mute"], "unmute": ["volume_unmute"], "quiet": ["volume_mute"],
            
            # Power states
            "lock": ["system_lock"], "sleep": ["system_sleep"],
            "shutdown": ["system_shutdown"], "turn off": ["system_shutdown"],
            "restart": ["system_restart"], "reboot": ["system_restart"],
            "hibernate": ["system_hibernate"],
            
            # UI / Peripherals
            "screenshot": ["screenshot"], "capture": ["screenshot"], "screen": ["screenshot"],
            
            "clipboard": ["clipboard_read", "clipboard_write", "clipboard_clear"],
            "copy to": ["clipboard_write"], "paste": ["clipboard_read"],
            
            "network": ["network_info"], "ip": ["network_info"], "wifi": ["network_info"],
            "internet": ["network_info"],
            
            # Processes
            "process": ["process_list", "process_top", "process_close"],
            "task": ["process_list", "process_close"],
            "kill": ["process_close"], "close": ["process_close"], "stop": ["process_close"],
            "top": ["process_top"],
        }
        
        for kw, tools in mapping.items():
            if kw in intent_lower:
                active_tools.update(tools)
        
        try:
            max_tools = int(config.get("ai.max_tools", 8) or 8)
        except Exception:
            max_tools = 8
        
        if active_tools:
            # Keep only tools that actually exist, capped to max_tools.
            existing = {s["name"] for s in all_schemas}
            active_tools = {t for t in active_tools if t in existing}
            tool_schemas = [s for s in all_schemas if s["name"] in active_tools][:max_tools]
            logger.info("LLM: Heuristic filtered from %d down to %d tools." % (len(all_schemas), len(tool_schemas)))
        else:
            # No relevant tool keywords -> pure conversation, no tools.
            tool_schemas = []
            logger.info("LLM: No tool keywords matched; running as pure conversation (0 tools).")
    
    logger.info("LLM: Generating response for ambiguous intent...")
    if status_callback:
        status_callback("Thinking...")
    return provider.generate_response(system_prompt, messages, tool_schemas,
                                       status_callback=status_callback,
                                       on_token=on_token)
