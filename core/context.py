"""
core/context.py — Context and memory architecture for ZERO.

Separates:
  1. Current conversation context (recent turns)
  2. Current task state (active multi-step execution)
  3. Session context (this launch's metadata)
  4. Persistent user preferences
  5. Long-term memory (notable facts)

Memory is structured and bounded — it does not store everything the user says.
"""

import json
import time
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


def _get_memory_dir() -> Path:
    appdata = os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))
    mem_dir = Path(appdata) / "ZERO" / "memory"
    mem_dir.mkdir(parents=True, exist_ok=True)
    return mem_dir


# ------------------------------------------------------------------ #
# 1. Conversation Context                                              #
# ------------------------------------------------------------------ #

@dataclass
class ConversationTurn:
    """A single turn in the conversation."""
    role: str          # "user" or "assistant"
    content: str
    timestamp: float = field(default_factory=time.time)
    tool_calls: list[dict] = field(default_factory=list)
    tool_results: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "role": self.role,
            "content": self.content,
            "timestamp": self.timestamp,
            "tool_calls": self.tool_calls,
            "tool_results": self.tool_results,
        }


class ConversationContext:
    """Manages the current conversation history with a bounded window."""

    def __init__(self, max_turns: int = 50):
        self.max_turns = max_turns
        self.turns: list[ConversationTurn] = []

    def add_turn(self, role: str, content: str,
                 tool_calls: list[dict] | None = None,
                 tool_results: list[dict] | None = None) -> None:
        turn = ConversationTurn(
            role=role,
            content=content,
            tool_calls=tool_calls or [],
            tool_results=tool_results or [],
        )
        self.turns.append(turn)
        # Trim to max
        if len(self.turns) > self.max_turns:
            self.turns = self.turns[-self.max_turns:]

    def get_recent(self, max_turns: int) -> list[ConversationTurn]:
        """Returns at most *max_turns* most recent turns (never more)."""
        if max_turns is None or max_turns <= 0:
            return []
        if max_turns >= len(self.turns):
            return list(self.turns)
        return list(self.turns[-max_turns:])

    def get_history(self) -> list[dict]:
        """Returns conversation history in a format suitable for LLM context."""
        return [t.to_dict() for t in self.turns]

    def clear(self) -> None:
        self.turns.clear()

    @property
    def last_user_message(self) -> str | None:
        for t in reversed(self.turns):
            if t.role == "user":
                return t.content
        return None


# ------------------------------------------------------------------ #
# 2. Task State                                                        #
# ------------------------------------------------------------------ #

@dataclass
class TaskStep:
    """A single step in a multi-step task."""
    tool_name: str
    params: dict
    result: dict | None = None
    status: str = "pending"  # "pending", "running", "completed", "failed", "skipped"


@dataclass
class TaskState:
    """Tracks the current multi-step task execution."""
    description: str = ""
    steps: list[TaskStep] = field(default_factory=list)
    current_step_index: int = 0
    status: str = "idle"  # "idle", "planning", "executing", "completed", "failed", "awaiting_input"
    context_data: dict = field(default_factory=dict)  # Shared data between steps

    @property
    def is_active(self) -> bool:
        return self.status in ("planning", "executing", "awaiting_input")

    def add_step(self, tool_name: str, params: dict) -> None:
        self.steps.append(TaskStep(tool_name=tool_name, params=params))

    def complete_step(self, result: dict) -> None:
        if self.current_step_index < len(self.steps):
            step = self.steps[self.current_step_index]
            step.result = result
            step.status = "completed"
            self.current_step_index += 1

    def fail_step(self, error: str) -> None:
        if self.current_step_index < len(self.steps):
            step = self.steps[self.current_step_index]
            step.result = {"error": error}
            step.status = "failed"

    def reset(self) -> None:
        self.description = ""
        self.steps.clear()
        self.current_step_index = 0
        self.status = "idle"
        self.context_data.clear()

    def get_completed_results(self) -> list[dict]:
        """Returns results from all completed steps."""
        return [s.result for s in self.steps if s.status == "completed" and s.result]


# ------------------------------------------------------------------ #
# 3. Session Context                                                   #
# ------------------------------------------------------------------ #

@dataclass
class SessionContext:
    """Metadata about the current session."""
    start_time: float = field(default_factory=time.time)
    commands_executed: int = 0
    tools_invoked: int = 0
    errors_encountered: int = 0

    def record_command(self) -> None:
        self.commands_executed += 1

    def record_tool_invocation(self) -> None:
        self.tools_invoked += 1

    def record_error(self) -> None:
        self.errors_encountered += 1

    @property
    def uptime_seconds(self) -> float:
        return time.time() - self.start_time


# ------------------------------------------------------------------ #
# 4. User Preferences                                                  #
# ------------------------------------------------------------------ #

class UserPreferences:
    """Persistent user preferences (e.g., default directories, preferred apps)."""

    def __init__(self):
        self._path = _get_memory_dir() / "preferences.json"
        self._data: dict = {}
        self.load()

    def load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    self._data = json.load(f)
            except (json.JSONDecodeError, OSError):
                self._data = {}

    def save(self) -> None:
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump(self._data, f, indent=2, ensure_ascii=False)
        except OSError:
            pass

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self.save()


# ------------------------------------------------------------------ #
# 5. Long-term Memory                                                 #
# ------------------------------------------------------------------ #

@dataclass
class MemoryEntry:
    """A single memory item (fact, preference, or notable context)."""
    content: str
    category: str  # "preference", "fact", "location", "pattern"
    timestamp: float = field(default_factory=time.time)
    relevance: float = 1.0

    def to_dict(self) -> dict:
        return {
            "content": self.content,
            "category": self.category,
            "timestamp": self.timestamp,
            "relevance": self.relevance,
        }


class LongTermMemory:
    """
    Structured long-term memory for ZERO.
    Stores only appropriate information (preferences, important facts).
    Bounded to prevent uncontrolled growth.
    """

    MAX_ENTRIES = 200

    def __init__(self):
        self._path = _get_memory_dir() / "long_term.json"
        self._entries: list[MemoryEntry] = []
        self.load()

    def load(self) -> None:
        if self._path.exists():
            try:
                with open(self._path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self._entries = [
                    MemoryEntry(**e) for e in data if isinstance(e, dict)
                ]
            except (json.JSONDecodeError, OSError):
                self._entries = []

    def save(self) -> None:
        try:
            with open(self._path, "w", encoding="utf-8") as f:
                json.dump([e.to_dict() for e in self._entries], f, indent=2)
        except OSError:
            pass

    def add(self, content: str, category: str = "fact") -> None:
        # Avoid exact duplicates
        for entry in self._entries:
            if entry.content == content and entry.category == category:
                entry.timestamp = time.time()
                self.save()
                return
        self._entries.append(MemoryEntry(content=content, category=category))
        # Trim oldest if over limit
        if len(self._entries) > self.MAX_ENTRIES:
            self._entries.sort(key=lambda e: e.timestamp)
            self._entries = self._entries[-self.MAX_ENTRIES:]
        self.save()

    def search(self, query: str, limit: int = 5) -> list[MemoryEntry]:
        """Simple keyword search across memory entries."""
        query_lower = query.lower()
        matches = [
            e for e in self._entries
            if query_lower in e.content.lower()
        ]
        # Sort by relevance then recency
        matches.sort(key=lambda e: (-e.relevance, -e.timestamp))
        return matches[:limit]

    def get_all(self) -> list[MemoryEntry]:
        return list(self._entries)

    def clear(self) -> None:
        self._entries.clear()
        self.save()


# ------------------------------------------------------------------ #
# Unified Context Manager                                              #
# ------------------------------------------------------------------ #

class ContextManager:
    """Unified access to all context layers."""

    def __init__(self):
        # Stored history is bounded by memory.max_conversation_turns; the number
        # of turns actually sent to the model is bounded separately by
        # context.max_turns (see core.llm.build_prompt_messages).
        try:
            from core.config import config
            stored_turns = int(config.get("memory.max_conversation_turns", 50) or 50)
        except Exception:
            stored_turns = 50
        self.conversation = ConversationContext(max_turns=max(2, stored_turns))
        self.task = TaskState()
        self.session = SessionContext()
        self.preferences = UserPreferences()
        self.memory = LongTermMemory()

    def get_context_summary(self) -> dict:
        """Returns a summary of current context for the agent."""
        try:
            from core.config import config
            max_facts = int(config.get("context.max_memory_facts", 5) or 5)
        except Exception:
            max_facts = 5
        all_facts = [e.content for e in self.memory.get_all()]
        facts = all_facts[-max_facts:] if max_facts > 0 else []
        summary = {
            "conversation_turns": len(self.conversation.turns),
            "active_task": self.task.is_active,
            "task_status": self.task.status,
            "session_uptime_s": round(self.session.uptime_seconds, 1),
            "commands_this_session": self.session.commands_executed,
        }
        if facts:
            summary["remembered_facts"] = facts
        return summary


# Global singleton
context_manager = ContextManager()
