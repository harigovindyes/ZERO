"""
core/safety.py — Safety system for ZERO.

Classifies actions, requires confirmation for destructive operations,
and prevents accidental data loss.
"""

from core.tools import SafetyLevel, ToolResult, ToolResultStatus


# Actions that always require explicit user confirmation
_DESTRUCTIVE_ACTIONS = {
    "file_delete", "folder_delete", "permanent_delete",
    "system_shutdown", "system_restart", "system_sleep",
    "system_hibernate", "system_lock",
    "process_kill",
    "clipboard_clear",
}

# Actions that modify data but are generally safe
_MODIFYING_ACTIONS = {
    "file_create", "folder_create",
    "file_copy", "folder_copy",
    "file_move", "folder_move",
    "file_rename", "folder_rename",
    "clipboard_write",
    "volume_set", "volume_mute", "volume_unmute",
    "brightness_set",
}


def requires_confirmation(tool_name: str, safety_level: SafetyLevel, params: dict = None) -> bool:
    """
    Returns True if the given tool invocation requires user confirmation
    before execution.
    """
    if safety_level in (SafetyLevel.DESTRUCTIVE, SafetyLevel.SYSTEM_CRITICAL):
        return True
    if tool_name in _DESTRUCTIVE_ACTIONS:
        return True
    return False


def format_confirmation_prompt(tool_name: str, params: dict, description: str = "") -> str:
    """
    Formats a human-readable confirmation prompt for a destructive action.
    """
    if "delete" in tool_name:
        target = params.get("target", params.get("path", "unknown"))
        permanent = params.get("permanent", False)
        if permanent:
            return f'⚠ PERMANENTLY delete "{target}"? This cannot be undone.'
        return f'🗑 Move "{target}" to the Recycle Bin?'

    if "shutdown" in tool_name:
        return "⚠ Shut down your computer?"
    if "restart" in tool_name:
        return "⚠ Restart your computer?"
    if "sleep" in tool_name:
        return "Put your computer to sleep?"
    if "kill" in tool_name or "close" in tool_name:
        target = params.get("name", params.get("pid", "unknown"))
        return f'Close "{target}"?'

    if description:
        return f"Confirm: {description}"
    return f"Confirm execution of {tool_name}?"


def get_safety_label(level: SafetyLevel) -> str:
    """Returns a human-readable safety label."""
    labels = {
        SafetyLevel.READ_ONLY: "🟢 Read-only",
        SafetyLevel.MODIFYING: "🟡 Modifying",
        SafetyLevel.DESTRUCTIVE: "🔴 Destructive",
        SafetyLevel.SYSTEM_CRITICAL: "⛔ System-critical",
    }
    return labels.get(level, "Unknown")
