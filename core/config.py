"""
core/config.py — Centralized configuration system for ZERO.

Loads configuration from a JSON file in the user's app data directory.
Never stores secrets in the project directory.
"""

import json
import os
from pathlib import Path
from typing import Any
from core.runtime_paths import appdata_dir, migrate_legacy_user_data

# Default configuration values
_DEFAULTS = {
    # AI Provider
    "ai": {
        "provider": "none",       # "openai", "google", "anthropic", "ollama", "none"
        "model": "",
        "api_key": "",            # Should be set via env var or config file, never committed
        "base_url": "",           # For custom endpoints (e.g., Ollama)
        "ollama_host": "http://127.0.0.1:11434",
        "max_tokens": 512,
        "temperature": 0.3,
        # --- v0.6.2 performance settings ---------------------------------
        "keep_alive": "30m",      # keep the local model warm (avoids multi-second reloads)
        "preload_model": True,    # warm the model in the background at startup
        "connect_timeout": 2.0,   # localhost must fail fast, never hang
        "request_timeout": 180.0, # read timeout for generation
        "stream": True,           # stream conversational answers token by token
        "max_tools": 8,           # hard cap on tool schemas sent to the model
        "max_tool_rounds": 3,     # hard cap on agent tool rounds
        "num_ctx": 2048,          # context window for the local model (bounded for RAM/speed)
    },
    # Context / prompt sizing. Keeps prompts small so CPU-only inference stays fast.
    "context": {
        "max_turns": 6,           # conversation turns sent to the model
        "max_message_chars": 1200,
        "max_tool_result_chars": 1500,
        "max_prompt_chars": 6000,
        "max_memory_facts": 5,
    },
    # Hotkey
    "hotkey": {
        "summon": "ctrl+space",
    },

    # Search settings
    "search": {
        "max_display": 15,
        "max_depth": 10,
        "ignored_dirs": [
            "node_modules", ".git", "__pycache__", "venv", ".venv",
            "dist", "build", "target", "bin", "obj", ".cache"
        ],
        "search_dirs": [
            "Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"
        ],
    },
    # Tool permissions
    "permissions": {
        "require_confirm_destructive": True,
        "require_confirm_system": True,
        "allow_permanent_delete": True,
        "allow_system_power": True,
    },
    # Tavily Search API
    "tavily": {
        "api_key": "",         # Set via TAVILY_API_KEY env var or config; persisted here
    },

    # MCP / Plugins
    "mcp": {
        "servers": [],         # List of {"name": ..., "command": ..., "args": [...], "env": {...}}
        "auto_connect": False,
    },
    # Memory
    "memory": {
        "enabled": True,
        "max_conversation_turns": 50,
        "persist_preferences": True,
    },
    # Assistant Persona
    "assistant": {
        "name": "ZERO",
        "personality": "helpful, concise, natural, context-aware, honest about limitations",
    },
    # UI
    "ui": {
        "show_thinking": False,
        "verbose_errors": False,
        "emoji_icons": True,
        "show_tool_status": True,
        "show_timing": False,     # print a one-line timing summary after each request
    },
    # Logging
    "logging": {
        "level": "INFO",
        "max_file_size_mb": 10,
        "perf": False,            # when true, per-stage timings are written at DEBUG level
    },
}


def _get_config_dir() -> Path:
    """Return the ZERO configuration directory in per-user LocalAppData."""
    migrate_legacy_user_data()
    return appdata_dir()


def _get_config_path() -> Path:
    return _get_config_dir() / "config.json"


def _deep_merge(base: dict, override: dict) -> dict:
    """Recursively merges override into base, returning a new dict."""
    result = base.copy()
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class Config:
    """Centralized configuration manager for ZERO."""

    def __init__(self):
        self._data: dict = {}
        self._path = _get_config_path()
        self.load()

    def load(self) -> None:
        """Loads config from disk, merging with defaults."""
        user_config = {}
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    user_config = json.load(f)
            except (json.JSONDecodeError, OSError):
                pass  # Use defaults if config is corrupt
        self._data = _deep_merge(_DEFAULTS, user_config)

        # Override API key from environment variable if set
        env_key = os.environ.get("ZERO_API_KEY", "")
        if env_key:
            self._data["ai"]["api_key"] = env_key

    def save(self) -> None:
        """Persists current config to disk (excluding secrets from defaults)."""
        save_data = self._data.copy()
        # Never persist API key to disk if it came from env
        if os.environ.get("ZERO_API_KEY"):
            save_data = _deep_merge(save_data, {"ai": {"api_key": ""}})
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(save_data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass  # Silently fail — config dir might be read-only

    def get(self, dotted_key: str, default: Any = None) -> Any:
        """Gets a config value using dotted key notation (e.g., 'ai.provider')."""
        keys = dotted_key.split(".")
        current = self._data
        for k in keys:
            if isinstance(current, dict) and k in current:
                current = current[k]
            else:
                return default
        return current

    def set(self, dotted_key: str, value: Any) -> None:
        """Sets a config value using dotted key notation."""
        keys = dotted_key.split(".")
        current = self._data
        for k in keys[:-1]:
            if k not in current or not isinstance(current[k], dict):
                current[k] = {}
            current = current[k]
        current[keys[-1]] = value

    @property
    def data(self) -> dict:
        return self._data


# Global singleton
config = Config()
