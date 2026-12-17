"""
terminal.py — Enhanced terminal UI for ZERO.

ANSI-coloured welcome banner, smooth spinner, formatted command output
and box-drawing layouts for the command-line REPL.  Falls back gracefully
on consoles that don't support ANSI/virtual terminal processing.
"""

from __future__ import annotations

import sys
import os
import time
import threading
import ctypes
from typing import Optional
from version import VERSION

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass


# ---------------------------------------------------------------------------
# ANSI colour support (Windows + modern terminals)
# ---------------------------------------------------------------------------
def _enable_ansi() -> bool:
    """Enable Virtual Terminal Processing on Windows consoles."""
    if os.name != "nt":
        return True  # assume ANSI works on non-Windows
    try:
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        mode.value |= 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
        return kernel32.SetConsoleMode(handle, mode) != 0
    except (AttributeError, OSError):
        return False


_HAS_ANSI = _enable_ansi()


def _code(n: int) -> str:
    return f"\033[{n}m" if _HAS_ANSI else ""


# Colours
C_RESET   = _code(0)
C_BOLD    = _code(1)
C_DIM     = _code(2)
C_CYAN    = _code(36)
C_MAG     = _code(35)
C_BLUE    = _code(34)
C_GREEN   = _code(32)
C_YELLOW  = _code(33)
C_RED     = _code(31)
C_WHITE   = _code(37)
C_BG_BLACK= _code(40)


def strip(s: str) -> str:
    """Remove ANSI codes (useful for logging / file output)."""
    if not _HAS_ANSI:
        return s
    import re
    return re.sub(r"\033\[[0-9;]*m", "", s)


# ---------------------------------------------------------------------------
# Window title
# ---------------------------------------------------------------------------
def set_title(text: str) -> None:
    if os.name == "nt":
        try:
            os.system(f'title {text}')
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Welcome banner
# ---------------------------------------------------------------------------
def display_welcome_banner() -> None:
    """Displays a styled welcome banner and sets the terminal title."""
    set_title(f"ZERO v{VERSION}")
    width = 58
    line = "═" * width
    print()
    print(f"{C_CYAN}{C_BOLD}{line}{C_RESET}")
    print(f"{C_BOLD}{C_CYAN}{'ZERO':^{width}}{C_RESET}")
    print(f"{C_DIM}{'PERSONAL INTELLIGENCE  ·  v' + VERSION:^{width}}{C_RESET}")
    print(f"{C_CYAN}{C_BOLD}{line}{C_RESET}")
    print()
    print(f"{C_WHITE}Welcome to ZERO!{C_RESET}")
    print(f'{C_DIM}Type "help" to see available commands, or ask me anything.{C_RESET}')
    print()


# ---------------------------------------------------------------------------
# Prompt
# ---------------------------------------------------------------------------
def get_user_input() -> str:
    """Displays the prompt and gets user input."""
    try:
        user_input = input(f"{C_CYAN}Zero > {C_RESET}")
        return user_input.strip()
    except (KeyboardInterrupt, EOFError):
        print()
        return "exit"


# ---------------------------------------------------------------------------
# Clear screen
# ---------------------------------------------------------------------------
def clear_screen() -> None:
    os.system('cls' if os.name == 'nt' else 'clear')


# ---------------------------------------------------------------------------
# Spinner — animated thinking indicator
# ---------------------------------------------------------------------------
class Spinner:
    """ANSI terminal spinner with multiple frames and a status message."""

    FRAMES = ["⣾", "⣽", "⣻", "⢿", "⡿", "⣟", "⣯", "⣷"]
    FRAME_MS = 80

    def __init__(self, message: str = "Thinking"):
        self.running = False
        self.message = message
        self.thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()

    def start(self) -> None:
        self.running = True
        self.thread = threading.Thread(target=self._spin, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.running = False
        if self.thread:
            self.thread.join(timeout=1.0)
        # Clear the spinner line
        sys.stdout.write("\r" + " " * (len(self.message) + 10) + "\r")
        sys.stdout.flush()

    def update_message(self, msg: str) -> None:
        with self._lock:
            self.message = msg

    def _spin(self) -> None:
        idx = 0
        while self.running:
            with self._lock:
                msg = self.message
            frame = self.FRAMES[idx % len(self.FRAMES)]
            sys.stdout.write(
                f"\r{C_CYAN}{frame}{C_RESET} {C_DIM}{msg}…{C_RESET}"
            )
            sys.stdout.flush()
            idx += 1
            time.sleep(self.FRAME_MS / 1000.0)


# ---------------------------------------------------------------------------
# Progress bar
# ---------------------------------------------------------------------------
def progress_bar(percent: float, width: int = 30, prefix: str = "") -> str:
    """Return a coloured ASCII progress bar string."""
    percent = max(0.0, min(100.0, float(percent)))
    filled = int(width * percent / 100)
    bar = C_GREEN + "█" * filled + C_DIM + "░" * (width - filled) + C_RESET
    return f"{prefix} [{bar}] {percent:5.1f}%"


# ---------------------------------------------------------------------------
# Formatted output helpers
# ---------------------------------------------------------------------------
def box(title: str, lines: list[str], colour: str = C_CYAN) -> str:
    """Return a boxed block of text."""
    if not lines:
        return ""
    inner_w = max(len(title), max(len(l) for l in lines)) + 2
    top = f"{colour}╔{'═' * (inner_w + 2)}╗{C_RESET}"
    tit = f"{colour}║ {C_BOLD}{title}{C_RESET}{colour}{' ' * (inner_w - len(title))} ║{C_RESET}"
    mid = f"{colour}╠{'═' * (inner_w + 2)}╣{C_RESET}"
    body = []
    for l in lines:
        body.append(f"{colour}║ {l:<{inner_w}} ║{C_RESET}")
    bot = f"{colour}╚{'═' * (inner_w + 2)}╝{C_RESET}"
    return "\n".join([top, tit, mid] + body + [bot])


def kv(label: str, value: str, label_colour: str = C_DIM,
       value_colour: str = C_WHITE) -> str:
    return f"{label_colour}{label}:{C_RESET} {value_colour}{value}{C_RESET}"


def success(msg: str) -> str:
    return f"{C_GREEN}✓{C_RESET} {msg}"


def warning(msg: str) -> str:
    return f"{C_YELLOW}⚠{C_RESET} {msg}"


def error(msg: str) -> str:
    return f"{C_RED}✗{C_RESET} {msg}"


def info(msg: str) -> str:
    return f"{C_BLUE}ℹ{C_RESET} {msg}"


# ---------------------------------------------------------------------------
# Agent display finalizer (shared with main.py)
# ---------------------------------------------------------------------------
def finalize_spinner(stream_state: dict, spinner: Spinner) -> None:
    """Stop the spinner cleanly after an agent response."""
    if not stream_state.get("started", False):
        spinner.stop()
    else:
        sys.stdout.write("\n")
        sys.stdout.flush()
