"""
gui/app.py — ZERO Desktop GUI (v0.7).

JARVIS-aesthetic tkinter desktop interface for the ZERO AI assistant.
Connects to the real ZERO agent and Ollama integration.

Framework: tkinter (stdlib, Python 3.13 compatible, zero extra deps)
Design:    Deep navy/black background, electric cyan accents,
           animated ZERO core, polished chat UI.
"""

from __future__ import annotations

import sys
import os
import math
import time
import threading
import tkinter as tk
from tkinter import ttk, font as tkfont
from typing import Optional

# Add project root to path so all ZERO modules resolve
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from version import VERSION
from core.config import config
from logger import logger
from gui.agent_bridge import AgentBridge
from gui.system_monitor import SystemMonitor


# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
C = {
    "bg_deep":    "#04060D",   # near-black navy
    "bg_panel":   "#080E1E",   # panel background
    "bg_card":    "#0A1225",   # message card
    "bg_input":   "#0D1830",   # input field
    "border":     "#0D2040",   # subtle border
    "border_hi":  "#1A4080",   # highlighted border
    "cyan":       "#00C8FF",   # primary accent
    "cyan_dim":   "#007AAA",   # dimmed accent
    "cyan_glow":  "#004466",   # glow / shadow
    "blue":       "#1264D8",   # secondary accent
    "blue_dim":   "#0A3A8C",   # dimmed blue
    "text_hi":    "#E8F4FF",   # primary text
    "text_mid":   "#7FA8C8",   # secondary text
    "text_dim":   "#3A6080",   # dim text / labels
    "user_bg":    "#0D1E38",   # user bubble background
    "user_border":"#1A4080",   # user bubble border
    "ai_bg":      "#050D1C",   # AI bubble background
    "ai_border":  "#004466",   # AI bubble border
    "ok":         "#00FF88",   # success / online
    "warn":       "#FFB800",   # warning
    "error":      "#FF3860",   # error
    "tool":       "#A040FF",   # tool activity
}

# ---------------------------------------------------------------------------
# State constants for the core visualizer
# ---------------------------------------------------------------------------
STATE_IDLE       = "idle"
STATE_LISTENING  = "listening"
STATE_THINKING   = "thinking"
STATE_RESPONDING = "responding"
STATE_TOOL       = "tool"
STATE_OFFLINE    = "offline"


# ===========================================================================
# AnimatedCore — the central ZERO visualizer (pure tkinter Canvas drawing)
# ===========================================================================

class AnimatedCore(tk.Canvas):
    """
    A canvas widget that draws an animated ZERO AI core graphic.
    Reflects application state with different animation patterns.

    Lightweight: uses a simple animation loop (~30 fps) with pure geometry —
    no external image libraries required.
    """

    RING_RADII   = [36, 52, 70]
    RING_SPEEDS  = [0.8, -0.5, 0.3]   # rotations per second (signed)
    RING_GAPS    = [3, 4, 5]           # gap count per ring
    PULSE_PERIOD = 1.8                 # seconds for one idle pulse cycle

    def __init__(self, master, size: int = 160, **kw):
        super().__init__(master, width=size, height=size,
                         bg=C["bg_deep"], highlightthickness=0, **kw)
        self._size  = size
        self._cx    = size // 2
        self._cy    = size // 2
        self._state = STATE_IDLE
        self._angle = 0.0          # accumulated rotation (radians)
        self._t0    = time.monotonic()
        self._after_id: Optional[str] = None
        self._stream_chars = "▌▍▎▏"
        self._stream_idx   = 0
        self._tool_angle   = 0.0
        self._running      = False

    def set_state(self, state: str) -> None:
        self._state = state

    def start(self) -> None:
        self._running = True
        self._t0 = time.monotonic()
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._after_id:
            try:
                self.after_cancel(self._after_id)
            except Exception:
                pass

    def _tick(self) -> None:
        if not self._running:
            return
        self._draw()
        self._after_id = self.after(33, self._tick)   # ~30 fps

    def _elapsed(self) -> float:
        return time.monotonic() - self._t0

    def _draw(self) -> None:
        self.delete("all")
        t = self._elapsed()
        cx, cy = self._cx, self._cy

        # --- Background glow ---
        self._draw_glow(cx, cy, t)

        # --- Outer rings ---
        for i, (r, speed, gaps) in enumerate(zip(
            self.RING_RADII, self.RING_SPEEDS, self.RING_GAPS
        )):
            angle_offset = t * speed * 2 * math.pi
            self._draw_ring(cx, cy, r, angle_offset, gaps, i)

        # --- Inner core circle ---
        self._draw_core(cx, cy, t)

        # --- Centre label / icon ---
        self._draw_label(cx, cy, t)

    def _draw_glow(self, cx, cy, t):
        state = self._state
        if state == STATE_IDLE:
            alpha = 0.5 + 0.5 * math.sin(t * 2 * math.pi / self.PULSE_PERIOD)
        elif state == STATE_THINKING:
            alpha = 0.6 + 0.4 * math.sin(t * 8)
        elif state in (STATE_RESPONDING, STATE_TOOL):
            alpha = 0.7 + 0.3 * math.sin(t * 5)
        elif state == STATE_OFFLINE:
            alpha = 0.3
        else:
            alpha = 0.8

        colour = self._blend_hex(C["bg_deep"], C["cyan_glow"], alpha)
        r_max = self.RING_RADII[-1] + 18
        for offset in range(r_max, r_max - 20, -4):
            fade = (r_max - offset) / 20
            c = self._blend_hex(C["bg_deep"], colour, fade * alpha)
            self.create_oval(cx - offset, cy - offset,
                             cx + offset, cy + offset,
                             fill=c, outline="")

    def _draw_ring(self, cx, cy, r, angle_offset, n_gaps, ring_idx):
        state = self._state
        if state == STATE_OFFLINE:
            colour = C["text_dim"]
            width  = 1
        elif state == STATE_THINKING:
            colour = C["cyan"]
            width  = 2 if ring_idx == 1 else 1
        elif state in (STATE_RESPONDING, STATE_LISTENING):
            colour = C["cyan"]
            width  = 2
        elif state == STATE_TOOL:
            colour = C["tool"]
            width  = 2 if ring_idx == 0 else 1
        else:
            colour = C["cyan_dim"]
            width  = 1

        gap_angle = math.pi / (n_gaps * 4)
        arc_span  = (2 * math.pi - n_gaps * gap_angle) / n_gaps
        for i in range(n_gaps):
            start = angle_offset + i * (arc_span + gap_angle)
            self._draw_arc_segment(cx, cy, r, start, arc_span, colour, width)

    def _draw_arc_segment(self, cx, cy, r, start_rad, span_rad, colour, width):
        """Draw a segment of a circle as a sequence of tiny line segments."""
        steps = max(8, int(span_rad * r / 3))
        pts = []
        for s in range(steps + 1):
            a = start_rad + s * span_rad / steps
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        for i in range(len(pts) - 1):
            self.create_line(pts[i][0], pts[i][1], pts[i+1][0], pts[i+1][1],
                             fill=colour, width=width, capstyle=tk.ROUND)

    def _draw_core(self, cx, cy, t):
        state = self._state
        if state == STATE_IDLE:
            r = 22 + 2 * math.sin(t * 2 * math.pi / self.PULSE_PERIOD)
            colour = C["cyan_glow"]
            outline = C["cyan_dim"]
            w = 1
        elif state == STATE_THINKING:
            r = 22 + 4 * abs(math.sin(t * 3))
            colour = C["cyan_glow"]
            outline = C["cyan"]
            w = 2
        elif state == STATE_RESPONDING:
            r = 22 + 3 * math.sin(t * 5)
            colour = C["cyan_glow"]
            outline = C["cyan"]
            w = 2
        elif state == STATE_TOOL:
            r = 22
            colour = "#1A004A"
            outline = C["tool"]
            w = 2
        elif state == STATE_OFFLINE:
            r = 20
            colour = "#200010"
            outline = C["error"]
            w = 1
        elif state == STATE_LISTENING:
            r = 22 + 5 * abs(math.sin(t * 6))
            colour = "#001A26"
            outline = C["ok"]
            w = 2
        else:
            r = 22
            colour = C["cyan_glow"]
            outline = C["cyan_dim"]
            w = 1

        self.create_oval(cx - r, cy - r, cx + r, cy + r,
                         fill=colour, outline=outline, width=w)

    def _draw_label(self, cx, cy, t):
        state = self._state
        if state == STATE_IDLE:
            text = "Z"
            colour = C["cyan_dim"]
            size = 22
        elif state == STATE_THINKING:
            dots = "." * (1 + int(t * 2) % 3)
            text = dots
            colour = C["cyan"]
            size = 18
        elif state == STATE_RESPONDING:
            self._stream_idx = int(t * 8) % len(self._stream_chars)
            text = self._stream_chars[self._stream_idx]
            colour = C["cyan"]
            size = 20
        elif state == STATE_TOOL:
            text = "⚙"
            colour = C["tool"]
            size = 20
        elif state == STATE_OFFLINE:
            text = "!"
            colour = C["error"]
            size = 22
        elif state == STATE_LISTENING:
            text = "◎"
            colour = C["ok"]
            size = 20
        else:
            text = "Z"
            colour = C["cyan"]
            size = 22

        self.create_text(cx, cy, text=text, fill=colour,
                         font=("Consolas", size, "bold"))

    @staticmethod
    def _blend_hex(c1: str, c2: str, t: float) -> str:
        """Linear blend between two hex colours at ratio t (0=c1, 1=c2)."""
        t = max(0.0, min(1.0, t))
        r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
        r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
        r = int(r1 + (r2 - r1) * t)
        g = int(g1 + (g2 - g1) * t)
        b = int(b1 + (b2 - b1) * t)
        return f"#{r:02x}{g:02x}{b:02x}"


# ===========================================================================
# ChatMessage — a single styled message bubble
# ===========================================================================

class ChatMessage(tk.Frame):
    """
    A single message bubble in the chat pane.
    Supports progressive token appending for streamed responses.
    """

    def __init__(self, master, role: str, msg_id: int, **kw):
        """
        role : "user" | "assistant" | "status" | "error"
        """
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._role   = role
        self._msg_id = msg_id
        self._text   = ""
        self._build()

    def _build(self):
        if self._role == "user":
            bg      = C["user_bg"]
            border  = C["user_border"]
            label   = "YOU"
            lc      = C["blue"]
        elif self._role == "assistant":
            bg      = C["ai_bg"]
            border  = C["ai_border"]
            label   = "ZERO"
            lc      = C["cyan"]
        elif self._role == "status":
            bg      = C["bg_panel"]
            border  = C["border"]
            label   = ""
            lc      = C["text_dim"]
        else:   # error
            bg      = "#150008"
            border  = C["error"]
            label   = "ERROR"
            lc      = C["error"]

        outer = tk.Frame(self, bg=border, padx=1, pady=1)
        outer.pack(fill=tk.X, padx=(16 if self._role == "user" else 8, 8),
                   pady=3, anchor="e" if self._role == "user" else "w")

        inner = tk.Frame(outer, bg=bg)
        inner.pack(fill=tk.X)

        # Header row (label + timestamp)
        if label:
            hdr = tk.Frame(inner, bg=bg)
            hdr.pack(fill=tk.X, padx=10, pady=(8, 2))
            tk.Label(hdr, text=label, bg=bg, fg=lc,
                     font=("Consolas", 8, "bold")).pack(side=tk.LEFT)
            ts = time.strftime("%H:%M")
            tk.Label(hdr, text=ts, bg=bg, fg=C["text_dim"],
                     font=("Consolas", 7)).pack(side=tk.RIGHT)

        # Text widget (read-only, selectable)
        self._txt = tk.Text(
            inner,
            bg=bg, fg=C["text_hi"], insertbackground=C["cyan"],
            relief=tk.FLAT, bd=0,
            font=("Consolas", 10),
            wrap=tk.WORD,
            state=tk.DISABLED,
            cursor="arrow",
            padx=10, pady=6,
            spacing1=2, spacing3=2,
            highlightthickness=0,
        )
        self._txt.pack(fill=tk.X, expand=True)

        if self._role in ("status",):
            self._txt.configure(fg=C["text_dim"], font=("Consolas", 9, "italic"))

    def append(self, text: str) -> None:
        """Append text to this message (used for streaming)."""
        self._text += text
        self._txt.configure(state=tk.NORMAL)
        self._txt.insert(tk.END, text)
        self._txt.configure(state=tk.DISABLED)
        self._txt.see(tk.END)
        # Auto-resize height to content
        lines = int(self._txt.index(tk.END).split(".")[0]) - 1
        self._txt.configure(height=max(1, min(lines, 40)))

    def set_text(self, text: str) -> None:
        """Replace full content."""
        self._text = text
        self._txt.configure(state=tk.NORMAL)
        self._txt.delete("1.0", tk.END)
        self._txt.insert(tk.END, text)
        self._txt.configure(state=tk.DISABLED)
        self._txt.see(tk.END)
        lines = int(self._txt.index(tk.END).split(".")[0]) - 1
        self._txt.configure(height=max(1, min(lines, 40)))

    def get_text(self) -> str:
        return self._text


# ===========================================================================
# ChatPane — scrollable conversation history
# ===========================================================================

class ChatPane(tk.Frame):
    """Scrollable pane that holds all ChatMessage bubbles."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._msg_counter = 0
        self._messages: list[ChatMessage] = []
        self._build()

    def _build(self):
        # Canvas + scrollbar for scrollable content
        self._canvas = tk.Canvas(
            self, bg=C["bg_panel"], highlightthickness=0,
            bd=0, relief=tk.FLAT,
        )
        sb = tk.Scrollbar(self, orient=tk.VERTICAL,
                          command=self._canvas.yview,
                          bg=C["bg_deep"], troughcolor=C["bg_panel"],
                          activebackground=C["cyan_dim"])
        self._canvas.configure(yscrollcommand=sb.set)

        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._inner = tk.Frame(self._canvas, bg=C["bg_panel"])
        self._win_id = self._canvas.create_window(
            (0, 0), window=self._inner, anchor="nw"
        )

        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)

        # Mouse wheel scrolling
        self._canvas.bind("<MouseWheel>", self._on_mousewheel)
        self._inner.bind("<MouseWheel>", self._on_mousewheel)

    def _on_inner_configure(self, event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        self._canvas.itemconfig(self._win_id, width=event.width)

    def _on_mousewheel(self, event):
        self._canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _scroll_to_bottom(self):
        self._canvas.update_idletasks()
        self._canvas.yview_moveto(1.0)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_message(self, role: str, text: str = "") -> ChatMessage:
        """Add a new message bubble; return the widget for later updates."""
        self._msg_counter += 1
        msg = ChatMessage(self._inner, role=role, msg_id=self._msg_counter)
        msg.pack(fill=tk.X, pady=2)
        if text:
            msg.set_text(text)
        self._messages.append(msg)
        self._scroll_to_bottom()
        return msg

    def get_all(self) -> list[ChatMessage]:
        return list(self._messages)

    def clear(self):
        for m in self._messages:
            m.destroy()
        self._messages.clear()


# ===========================================================================
# StatusBar — thin bottom bar
# ===========================================================================

class StatusBar(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_deep"], height=24, **kw)
        self.pack_propagate(False)
        self._var = tk.StringVar(value="Ready")
        self._lbl = tk.Label(
            self, textvariable=self._var,
            bg=C["bg_deep"], fg=C["text_dim"],
            font=("Consolas", 8), anchor="w", padx=8,
        )
        self._lbl.pack(side=tk.LEFT, fill=tk.Y)

        # Version label on right
        tk.Label(
            self, text=f"ZERO v{VERSION}",
            bg=C["bg_deep"], fg=C["text_dim"],
            font=("Consolas", 8), padx=8,
        ).pack(side=tk.RIGHT, fill=tk.Y)

    def set(self, text: str, colour: str = C["text_dim"]) -> None:
        self._var.set(text)
        self._lbl.configure(fg=colour)


# ===========================================================================
# SystemPanel — compact metrics side panel
# ===========================================================================

class SystemPanel(tk.Frame):
    """Compact panel showing live CPU, RAM, battery, network, Ollama status."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._vars: dict[str, tk.StringVar] = {}
        self._dots: dict[str, tk.Label]     = {}
        self._build()

    def _build(self):
        # Title
        tk.Label(
            self, text="SYSTEM STATUS", bg=C["bg_panel"], fg=C["cyan_dim"],
            font=("Consolas", 9, "bold"), anchor="w", padx=8, pady=6,
        ).pack(fill=tk.X)

        sep = tk.Frame(self, bg=C["border"], height=1)
        sep.pack(fill=tk.X)

        rows = [
            ("cpu",     "CPU"),
            ("ram",     "RAM"),
            ("battery", "BATTERY"),
            ("network", "NETWORK"),
            ("ollama",  "OLLAMA"),
            ("state",   "STATE"),
        ]
        for key, label in rows:
            self._add_row(key, label)

    def _add_row(self, key: str, label: str):
        row = tk.Frame(self, bg=C["bg_panel"])
        row.pack(fill=tk.X, padx=8, pady=2)

        tk.Label(row, text=label, bg=C["bg_panel"], fg=C["text_dim"],
                 font=("Consolas", 8), width=9, anchor="w").pack(side=tk.LEFT)

        dot = tk.Label(row, text="●", bg=C["bg_panel"], fg=C["text_dim"],
                       font=("Consolas", 8))
        dot.pack(side=tk.LEFT, padx=(0, 4))

        var = tk.StringVar(value="—")
        lbl = tk.Label(row, textvariable=var, bg=C["bg_panel"], fg=C["text_mid"],
                       font=("Consolas", 9), anchor="w")
        lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        self._vars[key] = var
        self._dots[key] = dot

    def _set(self, key: str, value: str, colour: str = C["text_mid"],
             dot_colour: str = C["text_dim"]):
        if key in self._vars:
            self._vars[key].set(value)
        if key in self._dots:
            self._dots[key].configure(fg=dot_colour)

    def update_metrics(self, m: dict):
        # CPU
        cpu = m.get("cpu_percent")
        if cpu is not None:
            col = C["ok"] if cpu < 70 else C["warn"] if cpu < 90 else C["error"]
            self._set("cpu", f"{cpu:.0f}%", dot_colour=col)
        else:
            self._set("cpu", "—")

        # RAM
        ram = m.get("ram_percent")
        rg  = m.get("ram_used_gb")
        rt  = m.get("ram_total_gb")
        if ram is not None:
            col = C["ok"] if ram < 75 else C["warn"] if ram < 90 else C["error"]
            detail = f"{rg}G/{rt}G" if rg and rt else f"{ram:.0f}%"
            self._set("ram", detail, dot_colour=col)
        else:
            self._set("ram", "—")

        # Battery
        bat = m.get("battery_percent")
        charging = m.get("battery_charging")
        if bat is not None:
            suffix = "⚡" if charging else ""
            col = C["ok"] if bat > 20 else C["warn"] if bat > 10 else C["error"]
            self._set("battery", f"{bat:.0f}%{suffix}", dot_colour=col)
        else:
            self._set("battery", "N/A", dot_colour=C["text_dim"])

        # Network
        net = m.get("network_connected")
        if net is True:
            self._set("network", "Online", dot_colour=C["ok"])
        elif net is False:
            self._set("network", "Offline", dot_colour=C["error"])
        else:
            self._set("network", "—")

        # Ollama
        ok  = m.get("ollama_ok")
        mdl = m.get("ollama_model") or ""
        if ok is True:
            self._set("ollama", mdl or "Ready", dot_colour=C["ok"])
        elif ok is False:
            self._set("ollama", "Offline", dot_colour=C["error"])
        else:
            self._set("ollama", "—")

    def update_state(self, state: str):
        labels = {
            STATE_IDLE:       ("Idle",       C["text_dim"]),
            STATE_THINKING:   ("Thinking…",  C["cyan"]),
            STATE_RESPONDING: ("Responding…",C["cyan"]),
            STATE_TOOL:       ("Tool…",      C["tool"]),
            STATE_OFFLINE:    ("Offline",    C["error"]),
            STATE_LISTENING:  ("Listening…", C["ok"]),
        }
        text, col = labels.get(state, ("Ready", C["text_dim"]))
        self._set("state", text, dot_colour=col)


# ===========================================================================
# SettingsView — basic settings display/edit
# ===========================================================================

class SettingsView(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._build()

    def _build(self):
        tk.Label(self, text="SETTINGS", bg=C["bg_panel"], fg=C["cyan"],
                 font=("Consolas", 13, "bold"), pady=12).pack()

        cfg_items = [
            ("AI Provider",    config.get("ai.provider", "none")),
            ("Model",          config.get("ai.model",    "—")),
            ("Ollama Host",    config.get("ai.ollama_host", "—")),
            ("Max Tokens",     str(config.get("ai.max_tokens", 512))),
            ("Context Window", str(config.get("ai.num_ctx", 2048))),
            ("Max Conv Turns", str(config.get("context.max_turns", 6))),
            ("Stream Mode",    str(config.get("ai.stream", True))),
            ("Keep Alive",     str(config.get("ai.keep_alive", "30m"))),
            ("Config Dir",     str(config._path)),
        ]

        for label, value in cfg_items:
            row = tk.Frame(self, bg=C["bg_panel"])
            row.pack(fill=tk.X, padx=20, pady=3)
            tk.Label(row, text=label + ":", bg=C["bg_panel"], fg=C["text_dim"],
                     font=("Consolas", 9), width=18, anchor="w").pack(side=tk.LEFT)
            tk.Label(row, text=value, bg=C["bg_panel"], fg=C["text_hi"],
                     font=("Consolas", 9), anchor="w").pack(side=tk.LEFT)

        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X, padx=20, pady=12)

        tk.Label(
            self,
            text=(
                "Config is stored in:\n"
                f"  %APPDATA%\\ZERO\\config.json\n\n"
                "Edit that file to change AI provider, model, or timeout settings.\n"
                "Restart the app after making changes."
            ),
            bg=C["bg_panel"], fg=C["text_mid"],
            font=("Consolas", 9), justify=tk.LEFT, padx=20,
        ).pack(anchor="w")


# ===========================================================================
# AboutView
# ===========================================================================

class AboutView(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._build()

    def _build(self):
        tk.Label(self, text="", bg=C["bg_panel"], pady=20).pack()
        tk.Label(self, text="ZERO", bg=C["bg_panel"], fg=C["cyan"],
                 font=("Consolas", 40, "bold")).pack()
        tk.Label(self, text=f"v{VERSION}", bg=C["bg_panel"], fg=C["cyan_dim"],
                 font=("Consolas", 14)).pack()
        tk.Label(self, text="AI Desktop Assistant", bg=C["bg_panel"],
                 fg=C["text_mid"], font=("Consolas", 11), pady=4).pack()

        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X, padx=40, pady=16)

        info = [
            ("Framework",  "Python tkinter (stdlib)"),
            ("AI Engine",  "Ollama — local inference"),
            ("Model",      config.get("ai.model", "qwen2.5:1.5b")),
            ("Platform",   "Windows"),
        ]
        for label, val in info:
            row = tk.Frame(self, bg=C["bg_panel"])
            row.pack()
            tk.Label(row, text=label + ":", bg=C["bg_panel"], fg=C["text_dim"],
                     font=("Consolas", 9), width=14, anchor="e").pack(side=tk.LEFT)
            tk.Label(row, text=val, bg=C["bg_panel"], fg=C["text_hi"],
                     font=("Consolas", 9), anchor="w", padx=6).pack(side=tk.LEFT)


# ===========================================================================
# NavBar — left vertical navigation
# ===========================================================================

class NavBar(tk.Frame):
    ITEMS = [
        ("chat",    "💬", "Chat"),
        ("status",  "📊", "System"),
        ("settings","⚙",  "Settings"),
        ("about",   "ℹ",  "About"),
    ]

    def __init__(self, master, on_select, **kw):
        super().__init__(master, bg=C["bg_deep"], width=64, **kw)
        self.pack_propagate(False)
        self._on_select = on_select
        self._buttons: dict[str, tk.Label] = {}
        self._active = "chat"
        self._build()

    def _build(self):
        # Logo area
        tk.Label(self, text="Z", bg=C["bg_deep"], fg=C["cyan"],
                 font=("Consolas", 22, "bold"), pady=12).pack(fill=tk.X)

        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X)

        for key, icon, label in self.ITEMS:
            btn = tk.Label(
                self,
                text=f"{icon}\n{label}",
                bg=C["bg_deep"], fg=C["text_dim"],
                font=("Consolas", 7), pady=12, cursor="hand2",
            )
            btn.pack(fill=tk.X)
            btn.bind("<Button-1>", lambda e, k=key: self._click(k))
            btn.bind("<Enter>",    lambda e, b=btn: b.configure(fg=C["text_mid"]))
            btn.bind("<Leave>",    lambda e, k=key, b=btn: b.configure(
                fg=C["cyan"] if k == self._active else C["text_dim"]
            ))
            self._buttons[key] = btn

        self._set_active("chat")

    def _click(self, key: str):
        self._set_active(key)
        self._on_select(key)

    def _set_active(self, key: str):
        if self._active and self._active in self._buttons:
            self._buttons[self._active].configure(fg=C["text_dim"])
        self._active = key
        if key in self._buttons:
            self._buttons[key].configure(fg=C["cyan"])


# ===========================================================================
# ComposerBar — message input area
# ===========================================================================

class ComposerBar(tk.Frame):
    """Text input + Send button at the bottom of the chat view."""

    def __init__(self, master, on_send, **kw):
        super().__init__(master, bg=C["bg_deep"], **kw)
        self._on_send = on_send
        self._busy    = False
        self._placeholder_text = "Message ZERO…  (Enter to send · Shift+Enter for newline)"
        self._build()

    def _build(self):
        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X)

        bar = tk.Frame(self, bg=C["bg_deep"], pady=10)
        bar.pack(fill=tk.X, padx=12)

        # Text input (bordered frame trick for rounded feel)
        outer = tk.Frame(bar, bg=C["border_hi"])
        outer.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))

        inner_bg = tk.Frame(outer, bg=C["bg_input"], padx=2, pady=2)
        inner_bg.pack(fill=tk.BOTH, expand=True, padx=1, pady=1)

        self._text = tk.Text(
            inner_bg,
            height=2, bg=C["bg_input"], fg=C["text_hi"],
            insertbackground=C["cyan"],
            relief=tk.FLAT, bd=0, padx=8, pady=6,
            font=("Consolas", 10), wrap=tk.WORD,
            highlightthickness=0,
        )
        self._text.pack(fill=tk.BOTH, expand=True)
        self._text.bind("<Return>",       self._on_return)
        self._text.bind("<Shift-Return>", self._on_shift_return)
        self._text.bind("<KeyRelease>",   self._on_key_release)
        self._text.bind("<KeyPress>",     self._on_key_press)
        self._text.bind("<FocusIn>",      self._on_focus_in)
        self._text.bind("<FocusOut>",     self._on_focus_out)

        # Overlay placeholder label
        self._placeholder_lbl = tk.Label(
            self._text,
            text=self._placeholder_text,
            bg=C["bg_input"],
            fg=C["text_dim"],
            font=("Consolas", 10),
            cursor="xterm",
        )
        self._placeholder_lbl.bind("<Button-1>", lambda e: self._text.focus_set())

        # Send button
        self._btn = tk.Button(
            bar,
            text="▶",
            command=self._send,
            bg=C["cyan_glow"], fg=C["cyan"],
            activebackground=C["cyan_dim"], activeforeground=C["text_hi"],
            relief=tk.FLAT, bd=0, padx=14, pady=10,
            font=("Consolas", 12, "bold"),
            cursor="hand2",
        )
        self._btn.pack(side=tk.LEFT)

        self._update_placeholder()
        self._text.focus_set()

    def _update_placeholder(self, event=None):
        content = self._text.get("1.0", "end-1c")
        if not content:
            self._placeholder_lbl.place(x=8, y=6)
        else:
            self._placeholder_lbl.place_forget()

    def _on_key_press(self, event=None):
        if event and event.keysym in (
            "Return", "BackSpace", "Delete", "Escape",
            "Shift_L", "Shift_R", "Control_L", "Control_R", "Alt_L", "Alt_R",
        ):
            return
        self._placeholder_lbl.place_forget()

    def _on_key_release(self, event=None):
        self._update_placeholder()

    def _on_focus_in(self, event=None):
        self._update_placeholder()

    def _on_focus_out(self, event=None):
        self._update_placeholder()

    def _on_return(self, event):
        """Enter sends (unless Shift is held or request in flight)."""
        if self._busy:
            return "break"
        self._send()
        return "break"  # prevent newline insertion

    def _on_shift_return(self, event):
        """Shift+Enter inserts a newline (unless busy)."""
        if self._busy:
            return "break"
        return None  # default behaviour

    def _send(self):
        if self._busy:
            return
        text = self._text.get("1.0", tk.END).strip()
        if not text:
            return
        # Clear input and update placeholder
        self._text.delete("1.0", tk.END)
        self._update_placeholder()
        self._on_send(text)

    def set_busy(self, busy: bool):
        self._busy = busy
        if busy:
            self._btn.configure(
                state=tk.DISABLED,
                bg=C["bg_deep"],
                fg=C["text_dim"],
                text="…",
                cursor="arrow",
            )
            self._text.configure(state=tk.DISABLED, cursor="arrow")
        else:
            self._text.configure(state=tk.NORMAL, cursor="xterm")
            self._btn.configure(
                state=tk.NORMAL,
                bg=C["cyan_glow"],
                fg=C["cyan"],
                text="▶",
                cursor="hand2",
            )
            self._text.focus_set()
            self._update_placeholder()

    def get_text(self) -> str:
        return self._text.get("1.0", tk.END).strip()

    def set_text(self, text: str) -> None:
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", tk.END)
        if text:
            self._text.insert("1.0", text)
        self._update_placeholder()

    def clear(self) -> None:
        self.set_text("")


# ===========================================================================
# ZeroApp — main application window
# ===========================================================================

class ZeroApp(tk.Tk):
    """
    Main ZERO desktop window.

    Layout (left-to-right):
        NavBar | Header (core + title) | ChatPane | SystemPanel

    The chat pane and system panel share the main area; nav selects the view.
    """

    MIN_W = 900
    MIN_H = 600

    def __init__(self):
        super().__init__()

        # Window setup
        self.title(f"ZERO v{VERSION}")
        self.minsize(self.MIN_W, self.MIN_H)
        self.geometry("1100x700")
        self.configure(bg=C["bg_deep"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        # Try to set a dark window decoration (Windows 11 dark title bar)
        try:
            import ctypes
            DWMWA_USE_IMMERSIVE_DARK_MODE = 20
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                int(self.winfo_id()), DWMWA_USE_IMMERSIVE_DARK_MODE,
                ctypes.byref(ctypes.c_int(1)), ctypes.sizeof(ctypes.c_int)
            )
        except Exception:
            pass

        # State
        self._current_view  = "chat"
        self._core_state    = STATE_IDLE
        self._active_ai_msg: Optional[ChatMessage] = None
        self._streaming     = False

        # Build UI
        self._build_layout()

        # Wire up backend
        self._bridge  = AgentBridge(tk_root=self)
        self._monitor = SystemMonitor(tk_root=self)
        self._monitor.subscribe(self._on_metrics)
        self._monitor.start()

        # Connect global hotkey so Ctrl+Space focuses this window
        self._setup_hotkey()

        # Warm up AI in background
        self._warm_ai()

        # Welcome message
        self._chat_pane.add_message(
            "assistant",
            f"ZERO v{VERSION} online.\n"
            "Ask me anything — I can find files, run system commands, answer questions, and more.\n"
            "Type 'help' to see available commands.",
        )

        # Initial health check (async)
        self._health_after_id = self.after(1500, self._check_ollama_health)

    # ------------------------------------------------------------------
    # Layout construction
    # ------------------------------------------------------------------

    def _build_layout(self):
        # Root uses grid: NavBar | Main area
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # NavBar (column 0)
        self._nav = NavBar(self, on_select=self._nav_select)
        self._nav.grid(row=0, column=0, sticky="ns")

        # Right side: stacked header / content / composer / statusbar
        right = tk.Frame(self, bg=C["bg_deep"])
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)

        # Header
        self._header = self._build_header(right)
        self._header.grid(row=0, column=0, sticky="ew")

        # Content area (tabbed views)
        self._content = tk.Frame(right, bg=C["bg_panel"])
        self._content.grid(row=1, column=0, sticky="nsew")
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

        # Build views
        self._views: dict[str, tk.Frame] = {}
        self._build_chat_view()
        self._build_status_view()
        self._build_settings_view()
        self._build_about_view()

        # Show chat initially
        self._show_view("chat")

        # Status bar
        self._statusbar = StatusBar(right)
        self._statusbar.grid(row=2, column=0, sticky="ew")

    def _build_header(self, parent) -> tk.Frame:
        hdr = tk.Frame(parent, bg=C["bg_deep"], height=80)
        hdr.pack_propagate(False)

        # Separator line at bottom
        tk.Frame(hdr, bg=C["border"], height=1).pack(side=tk.BOTTOM, fill=tk.X)

        inner = tk.Frame(hdr, bg=C["bg_deep"])
        inner.pack(fill=tk.BOTH, expand=True, padx=12)

        # Animated core
        self._core = AnimatedCore(inner, size=70)
        self._core.pack(side=tk.LEFT, pady=5)
        self._core.start()

        # Title + subtitle
        title_col = tk.Frame(inner, bg=C["bg_deep"])
        title_col.pack(side=tk.LEFT, padx=12)
        tk.Label(title_col, text="ZERO", bg=C["bg_deep"], fg=C["cyan"],
                 font=("Consolas", 22, "bold")).pack(anchor="w")
        self._subtitle_var = tk.StringVar(value="AI Desktop Assistant")
        tk.Label(title_col, textvariable=self._subtitle_var,
                 bg=C["bg_deep"], fg=C["text_dim"],
                 font=("Consolas", 9)).pack(anchor="w")

        # State label on right
        self._state_var = tk.StringVar(value="● IDLE")
        tk.Label(hdr, textvariable=self._state_var,
                 bg=C["bg_deep"], fg=C["text_dim"],
                 font=("Consolas", 9), padx=16).pack(side=tk.RIGHT, pady=26)

        return hdr

    def _build_chat_view(self):
        view = tk.Frame(self._content, bg=C["bg_panel"])
        view.grid_rowconfigure(0, weight=1)
        view.grid_columnconfigure(0, weight=1)

        # Split horizontally: chat pane | system panel
        split = tk.Frame(view, bg=C["bg_panel"])
        split.grid(row=0, column=0, sticky="nsew")
        split.grid_rowconfigure(0, weight=1)
        split.grid_columnconfigure(0, weight=1)

        self._chat_pane = ChatPane(split)
        self._chat_pane.grid(row=0, column=0, sticky="nsew")

        # Thin separator
        tk.Frame(split, bg=C["border"], width=1).grid(row=0, column=1, sticky="ns")

        # System panel (right side, fixed width)
        self._sys_panel = SystemPanel(split)
        self._sys_panel.grid(row=0, column=2, sticky="ns", padx=0)
        split.grid_columnconfigure(2, minsize=160)

        self._composer = ComposerBar(view, on_send=self._on_user_send)
        self._composer.grid(row=1, column=0, sticky="ew")

        self._views["chat"] = view

    def _build_status_view(self):
        from gui.system_monitor import SystemMonitor
        view = tk.Frame(self._content, bg=C["bg_panel"])

        tk.Label(view, text="SYSTEM STATUS", bg=C["bg_panel"], fg=C["cyan"],
                 font=("Consolas", 13, "bold"), pady=12).pack()
        tk.Frame(view, bg=C["border"], height=1).pack(fill=tk.X, padx=20)

        self._status_detail = tk.Text(
            view, bg=C["bg_panel"], fg=C["text_hi"],
            font=("Consolas", 10), relief=tk.FLAT, bd=0,
            state=tk.DISABLED, highlightthickness=0,
            padx=20, pady=10, wrap=tk.WORD,
        )
        self._status_detail.pack(fill=tk.BOTH, expand=True)

        self._views["status"] = view

    def _build_settings_view(self):
        view = SettingsView(self._content)
        self._views["settings"] = view

    def _build_about_view(self):
        view = AboutView(self._content)
        self._views["about"] = view

    def _show_view(self, key: str):
        for k, v in self._views.items():
            v.grid_forget()
        view = self._views.get(key)
        if view:
            view.grid(row=0, column=0, sticky="nsew")

    def _nav_select(self, key: str):
        self._current_view = key
        self._show_view(key)

    # ------------------------------------------------------------------
    # Message handling
    # ------------------------------------------------------------------

    def _reset_to_idle(self, status_text: str = "Ready", status_color: str = C["text_dim"]) -> None:
        """Central, idempotent cleanup mechanism to restore the UI to idle state."""
        self._set_state(STATE_IDLE)
        self._composer.set_busy(False)
        self._statusbar.set(status_text, status_color)
        self._subtitle_var.set("AI Desktop Assistant")
        self._active_ai_msg = None
        self._streaming = False

    def _on_user_send(self, text: str):
        """Called by ComposerBar when the user submits a message."""
        # Show user bubble immediately
        self._chat_pane.add_message("user", text)

        # Transition to thinking state
        self._set_state(STATE_THINKING)
        self._composer.set_busy(True)
        self._statusbar.set("Thinking…", C["cyan"])

        # Prepare a placeholder for the assistant reply
        self._active_ai_msg = self._chat_pane.add_message("assistant", "")
        self._streaming = False

        try:
            accepted = self._bridge.submit(
                text,
                on_status=self._on_agent_status,
                on_token=self._on_agent_token,
                on_complete=self._on_agent_complete,
                on_error=self._on_agent_error,
            )
            if not accepted:
                # In case another request is running, restore idle state
                self._chat_pane.add_message("error", "Another request is still running.")
                self._reset_to_idle()
        except Exception as exc:
            logger.exception("GUI: failed to submit request to agent bridge.")
            self._chat_pane.add_message("error", f"Submission error: {exc}")
            self._reset_to_idle(status_text="Error", status_color=C["error"])

    def _on_agent_status(self, msg: str):
        """Status messages from the agent pipeline."""
        self._statusbar.set(msg, C["cyan_dim"])
        if "tool" in msg.lower() or "running" in msg.lower():
            self._set_state(STATE_TOOL)
            self._subtitle_var.set(msg)
        elif "think" in msg.lower() or "generating" in msg.lower():
            self._set_state(STATE_THINKING)
            self._subtitle_var.set(msg)

    def _on_agent_token(self, token: str):
        """Called for each streamed token from the LLM."""
        if not self._streaming:
            self._streaming = True
            self._set_state(STATE_RESPONDING)
            if self._active_ai_msg and not self._active_ai_msg.get_text():
                pass  # already empty, just append
        if self._active_ai_msg:
            self._active_ai_msg.append(token)

    def _on_agent_complete(self, response):
        """Called when the agent finishes processing."""
        status_text = "Ready"
        status_color = C["text_dim"]
        try:
            from core.agent import AgentResponse
            msg = getattr(response, "message", None) or ""

            # Handle special responses from the agent
            if getattr(response, "special", "") == "help":
                from commands import help_command
                import io
                buf = io.StringIO()
                sys_stdout = sys.stdout
                sys.stdout = buf
                try:
                    help_command()
                finally:
                    sys.stdout = sys_stdout
                msg = buf.getvalue() or "Type a command or ask me anything."

            elif getattr(response, "special", "") == "about":
                msg = f"ZERO v{VERSION} — AI Desktop Assistant\nOllama model: {config.get('ai.model', '')}"

            elif getattr(response, "special", "") == "confirm":
                msg = (
                    f"{msg}\n\n"
                    "[GUI safety confirmation]\n"
                    "Type 'yes' or 'no' in the chat to proceed or cancel."
                )

            elif getattr(response, "special", "") == "clear":
                self._chat_pane.clear()
                status_text = "Conversation cleared."
                return

            elif getattr(response, "special", "") == "legacy":
                import io, sys as _sys
                from executor import execute_command
                buf = io.StringIO()
                old_out = _sys.stdout
                _sys.stdout = buf
                try:
                    execute_command(getattr(response, "data", None))
                finally:
                    _sys.stdout = old_out
                msg = buf.getvalue().strip() or msg

            # If streaming already showed the content, the response is already visible.
            # Only set text if streaming did NOT produce content.
            if self._active_ai_msg:
                existing = self._active_ai_msg.get_text()
                if not existing and msg:
                    self._active_ai_msg.set_text(msg)
                elif msg and existing and msg.strip() != existing.strip():
                    pass
            else:
                if msg:
                    self._chat_pane.add_message("assistant", msg)
        except Exception as exc:
            logger.exception("GUI: error while handling agent response.")
            if self._active_ai_msg:
                self._active_ai_msg.append(f"\n[Error rendering response: {exc}]")
            else:
                self._chat_pane.add_message("error", f"Rendering error: {exc}")
            status_text = "Error"
            status_color = C["error"]
        finally:
            self._reset_to_idle(status_text=status_text, status_color=status_color)

    def _on_agent_error(self, err: str):
        """Called when an unexpected error occurs in the agent thread."""
        try:
            if self._active_ai_msg:
                self._active_ai_msg.set_text(f"[Error] {err}")
            else:
                self._chat_pane.add_message("error", err)
        except Exception:
            logger.exception("GUI: error displaying agent error.")
        finally:
            self._reset_to_idle(status_text="Error", status_color=C["error"])

    # ------------------------------------------------------------------
    # State management
    # ------------------------------------------------------------------

    def _set_state(self, state: str):
        self._core_state = state
        self._core.set_state(state)
        self._sys_panel.update_state(state)
        labels = {
            STATE_IDLE:       ("● IDLE",         C["text_dim"]),
            STATE_THINKING:   ("● THINKING",      C["cyan"]),
            STATE_RESPONDING: ("● RESPONDING",    C["cyan"]),
            STATE_TOOL:       ("● TOOL ACTIVE",   C["tool"]),
            STATE_OFFLINE:    ("● OFFLINE",       C["error"]),
            STATE_LISTENING:  ("● LISTENING",     C["ok"]),
        }
        text, col = labels.get(state, ("● READY", C["text_dim"]))
        self._state_var.set(text)

    # ------------------------------------------------------------------
    # System monitoring callbacks
    # ------------------------------------------------------------------

    def _on_metrics(self, m: dict):
        """Runs on the Tk main thread — safe to update widgets."""
        self._sys_panel.update_metrics(m)
        self._update_status_detail(m)

    def _update_status_detail(self, m: dict):
        if self._current_view != "status":
            return
        cpu  = m.get("cpu_percent")
        ram  = m.get("ram_percent")
        rg   = m.get("ram_used_gb")
        rt   = m.get("ram_total_gb")
        bat  = m.get("battery_percent")
        chg  = m.get("battery_charging")
        net  = m.get("network_connected")
        ok   = m.get("ollama_ok")
        mdl  = m.get("ollama_model") or ""

        lines = [
            f"CPU Usage:     {cpu:.0f}%" if cpu is not None else "CPU Usage:     —",
            f"RAM Usage:     {rg:.1f} GB / {rt:.1f} GB  ({ram:.0f}%)"
               if (ram is not None and rg and rt) else f"RAM Usage:     {ram:.0f}%" if ram else "RAM Usage:     —",
            f"Battery:       {bat:.0f}%  {'(charging)' if chg else '(discharging)'}"
               if bat is not None else "Battery:       N/A",
            f"Network:       {'Online' if net else 'Offline' if net is False else '—'}",
            "",
            f"Ollama:        {'Ready' if ok else 'Offline' if ok is False else '—'}",
            f"Model:         {mdl}" if mdl else "",
            "",
            f"Updated:       {time.strftime('%H:%M:%S')}",
        ]
        text = "\n".join(l for l in lines)

        self._status_detail.configure(state=tk.NORMAL)
        self._status_detail.delete("1.0", tk.END)
        self._status_detail.insert(tk.END, text)
        self._status_detail.configure(state=tk.DISABLED)

    # ------------------------------------------------------------------
    # Health check
    # ------------------------------------------------------------------

    def _check_ollama_health(self):
        """Non-blocking health check shown in the status bar."""
        def _check():
            try:
                from core.llm import get_llm_provider
                provider = get_llm_provider()
                ok, message = provider.check_health()
            except Exception as e:
                ok, message = False, str(e)
            try:
                self.after(0, lambda: self._on_health_result(ok, message))
            except Exception:
                pass

        threading.Thread(target=_check, daemon=True, name="zero-health").start()

    def _on_health_result(self, ok: bool, message: str):
        if ok:
            self._statusbar.set("Ollama ready.", C["ok"])
            self.after(3000, lambda: self._statusbar.set("Ready", C["text_dim"]))
        else:
            self._set_state(STATE_OFFLINE)
            self._statusbar.set(f"Ollama unavailable: {message}", C["error"])
            self._chat_pane.add_message(
                "error",
                f"Ollama is not available:\n{message}\n\n"
                "Start Ollama with:  ollama serve\n"
                f"Then pull the model:  ollama pull {config.get('ai.model', 'qwen2.5:1.5b')}"
            )
            self.after(10000, lambda: self._set_state(STATE_IDLE))

    # ------------------------------------------------------------------
    # Hotkey
    # ------------------------------------------------------------------

    def _setup_hotkey(self):
        """Register Ctrl+Space to bring this window to focus (no new instance)."""
        try:
            import keyboard
            def _bring_to_front():
                self.after(0, self._focus_window)
            keyboard.add_hotkey("ctrl+space", _bring_to_front)
            logger.info("GUI: Ctrl+Space hotkey registered.")
        except Exception as e:
            logger.warning(f"GUI: Could not register Ctrl+Space hotkey: {e}")

    def _focus_window(self):
        """Bring window to foreground."""
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    # ------------------------------------------------------------------
    # AI warmup
    # ------------------------------------------------------------------

    def _warm_ai(self):
        """Warm the local model in a background thread (preload)."""
        def _do():
            try:
                from core.llm import get_llm_provider
                provider = get_llm_provider()
                if hasattr(provider, "preload"):
                    provider.preload()
            except Exception:
                pass

        if str(config.get("ai.provider", "none")).lower() == "ollama":
            if config.get("ai.preload_model", True):
                threading.Thread(target=_do, name="zero-warmup", daemon=True).start()

    # ------------------------------------------------------------------
    # Shutdown
    # ------------------------------------------------------------------

    def _on_close(self):
        logger.info("GUI: Application closing.")
        if getattr(self, "_health_after_id", None):
            try:
                self.after_cancel(self._health_after_id)
            except Exception:
                pass
            self._health_after_id = None
        try:
            self._core.stop()
        except Exception:
            pass
        try:
            self._monitor.stop()
        except Exception:
            pass
        try:
            self._bridge.shutdown()
        except Exception:
            pass
        self.destroy()


# ===========================================================================
# Entry point
# ===========================================================================

def launch():
    """Launch the ZERO desktop GUI. Call from gui_main.py or directly."""
    # Configure stdout/stderr to be UTF-8 safe on Windows consoles
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    from app_launcher import start_app_indexer
    start_app_indexer()

    from core.voice import voice_manager
    from core.providers.local_voice import PyTTSx3Provider, SpeechRecognitionSTTProvider
    try:
        voice_manager.configure_stt(SpeechRecognitionSTTProvider())
        voice_manager.configure_tts(PyTTSx3Provider())
    except Exception as e:
        logger.warning(f"GUI: Voice init skipped: {e}")

    app = ZeroApp()
    app.mainloop()


if __name__ == "__main__":
    launch()
