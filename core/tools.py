"""
core/tools.py — Modular tool system for ZERO.

Every capability is a Tool with:
  - unique name, description
  - input schema (parameter definitions)
  - validation, execution
  - structured result/error
  - safety classification
  - timeout handling

Supports built-in tools and future MCP/external tools.
"""

from __future__ import annotations

import asyncio
import time
import traceback
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional


# ------------------------------------------------------------------ #
# Safety Classification                                                #
# ------------------------------------------------------------------ #

class SafetyLevel(Enum):
    """Safety classification for tool actions."""
    READ_ONLY = "read_only"           # Search, info, inspection
    MODIFYING = "modifying"           # Create, copy, rename, move
    DESTRUCTIVE = "destructive"       # Delete, shutdown, format
    SYSTEM_CRITICAL = "system_critical"  # Restart, power off


# ------------------------------------------------------------------ #
# Parameter Schema                                                     #
# ------------------------------------------------------------------ #

@dataclass
class ToolParameter:
    """Defines a single input parameter for a tool."""
    name: str
    description: str
    type: str = "string"        # "string", "integer", "float", "boolean", "list"
    required: bool = True
    default: Any = None
    enum: list[str] | None = None  # Valid values if constrained


# ------------------------------------------------------------------ #
# Tool Result                                                          #
# ------------------------------------------------------------------ #

class ToolResultStatus(Enum):
    SUCCESS = "success"
    NOT_FOUND = "not_found"
    AMBIGUOUS = "ambiguous"
    PERMISSION_DENIED = "permission_denied"
    INVALID_ARGUMENT = "invalid_argument"
    UNAVAILABLE = "unavailable"
    TIMEOUT = "timeout"
    EXECUTION_ERROR = "execution_error"
    UNSUPPORTED = "unsupported"
    CONFIRMATION_NEEDED = "confirmation_needed"
    CANCELLED = "cancelled"


@dataclass
class ToolResult:
    """Structured result from a tool execution."""
    status: ToolResultStatus
    data: Any = None               # Primary result data
    message: str = ""              # Human-readable summary
    error: str = ""                # Error detail if applicable
    metadata: dict = field(default_factory=dict)  # Additional context

    @property
    def success(self) -> bool:
        return self.status == ToolResultStatus.SUCCESS

    def to_dict(self) -> dict:
        return {
            "status": self.status.value,
            "data": self.data,
            "message": self.message,
            "error": self.error,
            "metadata": self.metadata,
        }


# ------------------------------------------------------------------ #
# Base Tool                                                            #
# ------------------------------------------------------------------ #

class Tool(ABC):
    """Base class for all ZERO tools."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique tool identifier (e.g., 'file_search')."""
        ...

    @property
    @abstractmethod
    def description(self) -> str:
        """Human-readable description of what the tool does."""
        ...

    @property
    @abstractmethod
    def parameters(self) -> list[ToolParameter]:
        """List of input parameters."""
        ...

    @property
    @abstractmethod
    def safety_level(self) -> SafetyLevel:
        """Safety classification of this tool."""
        ...

    @property
    def timeout_seconds(self) -> float | None:
        """Optional timeout for execution (None = no timeout)."""
        return 30.0

    @property
    def enabled(self) -> bool:
        """Whether this tool is currently available."""
        return True

    def validate(self, params: dict) -> tuple[bool, str]:
        """
        Validates input parameters against the schema.
        Returns (is_valid, error_message).
        """
        for p in self.parameters:
            if p.required and p.name not in params:
                return False, f"Missing required parameter: '{p.name}'"
            if p.name in params and p.enum is not None:
                if params[p.name] not in p.enum:
                    return False, f"Invalid value for '{p.name}': must be one of {p.enum}"
        return True, ""

    @abstractmethod
    def execute(self, **params) -> ToolResult:
        """Execute the tool with the given parameters. Must return a ToolResult."""
        ...

    def get_schema(self) -> dict:
        """Returns the tool schema as a dictionary (for LLM function calling)."""
        properties = {}
        required = []
        for p in self.parameters:
            prop = {"type": p.type, "description": p.description}
            if p.enum:
                prop["enum"] = p.enum
            if p.default is not None:
                prop["default"] = p.default
            properties[p.name] = prop
            if p.required:
                required.append(p.name)

        return {
            "name": self.name,
            "description": self.description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
            "safety_level": self.safety_level.value,
        }


# ------------------------------------------------------------------ #
# Tool Registry                                                        #
# ------------------------------------------------------------------ #

class ToolRegistry:
    """Central registry for all tools (built-in and external)."""

    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        """Registers a tool. Raises ValueError if name conflicts."""
        if tool.name in self._tools:
            raise ValueError(f"Tool '{tool.name}' is already registered.")
        self._tools[tool.name] = tool

    def unregister(self, name: str) -> bool:
        """Unregisters a tool by name. Returns True if found."""
        return self._tools.pop(name, None) is not None

    def get(self, name: str) -> Tool | None:
        """Retrieves a tool by name."""
        return self._tools.get(name)

    def list_tools(self) -> list[Tool]:
        """Returns all registered tools."""
        return list(self._tools.values())

    def list_enabled(self) -> list[Tool]:
        """Returns only enabled tools."""
        return [t for t in self._tools.values() if t.enabled]

    def get_schemas(self) -> list[dict]:
        """Returns schemas for all enabled tools (for LLM function calling)."""
        return [t.get_schema() for t in self.list_enabled()]

    def execute_tool(self, name: str, params: dict) -> ToolResult:
        """
        Validates and executes a tool by name.
        Handles validation errors, timeouts, and unexpected exceptions.
        """
        tool = self.get(name)
        if not tool:
            return ToolResult(
                status=ToolResultStatus.NOT_FOUND,
                error=f"Tool '{name}' not found.",
            )

        if not tool.enabled:
            return ToolResult(
                status=ToolResultStatus.UNAVAILABLE,
                error=f"Tool '{name}' is currently disabled.",
            )

        # Validate input shape first: a non-dict (e.g. a malformed LLM
        # tool call) must produce a controlled error instead of crashing.
        if not isinstance(params, dict):
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=f"Tool '{name}' arguments must be a JSON object (dict), got {type(params).__name__}.",
            )

        # Validate
        try:
            is_valid, err = tool.validate(params)
        except Exception as e:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=f"Invalid arguments for '{name}': {type(e).__name__}: {e}",
            )
        if not is_valid:
            return ToolResult(
                status=ToolResultStatus.INVALID_ARGUMENT,
                error=err,
            )

        # Execute with timeout protection
        start = time.monotonic()
        try:
            result = tool.execute(**params)
            elapsed = time.monotonic() - start
            result.metadata["execution_time_ms"] = round(elapsed * 1000, 1)
            return result
        except TimeoutError:
            return ToolResult(
                status=ToolResultStatus.TIMEOUT,
                error=f"Tool '{name}' timed out after {tool.timeout_seconds}s.",
            )
        except PermissionError as e:
            return ToolResult(
                status=ToolResultStatus.PERMISSION_DENIED,
                error=str(e),
            )
        except Exception as e:
            return ToolResult(
                status=ToolResultStatus.EXECUTION_ERROR,
                error=f"{type(e).__name__}: {e}",
                metadata={"traceback": traceback.format_exc()},
            )


# Global singleton
tool_registry = ToolRegistry()
