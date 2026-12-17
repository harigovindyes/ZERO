"""
gui/app_gorgeous.py — ZERO v0.9 "Neon Void" gorgeous desktop UI.

A stunning, production-quality interface with:

  * Glassmorphism surfaces with gradient backgrounds
  * Animated holographic core — orbiting particles, pulse rings, data streams
  * Particle background system — floating embers across the void
  * Neon glow effects on every interactive element
  * Beautiful chat bubbles with typewriter streaming + entrance animations
  * Smooth page transitions with staggered reveals
  * Hover / press micro-interactions on every button
  * Toast notifications (top-right)
  * Command palette (Ctrl+K)
  * Voice toggle, collapsible sidebar, dark native title bar
  * System metrics in nav bar + System view

All agent / system / voice logic is unchanged — this is purely a UI layer
that reuses AgentBridge, SystemMonitor, and the shared agent engine.

Launch:
    python gui_main.py        # modern GUI by default
"""

from __future__ import annotations

import sys
import os
import io
import math
import time
import threading
import tkinter as tk
from typing import Optional, Callable, Dict, List

# --- project root -----------------------------------------------------------
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from version import VERSION
from core.config import config
from logger import logger
from gui.agent_bridge import AgentBridge
from gui.system_monitor import SystemMonitor
from core.context import context_manager
from core.runtime_paths import resource_path

from gui.theme_v2 import (
    BG_DEEP, BG_PANEL, BG_CARD, BG_INPUT, BG_HOVER, BG_GLASS,
    BORDER, BORDER_HI, BORDER_MAG, BORDER_AMB,
    CYAN, CYAN_DIM, BLUE, AMBER, MAGENTA, VIOLET, PINK,
    TEXT_HI, TEXT_MID, TEXT_DIM, TEXT_INK,
    OK, WARN, ERROR,
    FONT_UI, FONT_UI_BOLD, FONT_UI_SMALL, FONT_UI_TINY,
    FONT_LABEL, FONT_NAV, FONT_DISPLAY, FONT_DISPLAY_S, FONT_TITLE, FONT_SUBTITLE,
    SPACE_M, SPACE_L, SPACE_XL,
    SIDEBAR_WIDE, SIDEBAR_COLLAPSED, MIN_W, MIN_H,
    blend_hex, darken, lighten, gradient_hex, gradient_at, AURORA_2,
    reduced_motion, configure_root, style_entry,
    draw_gradient_rect, draw_glow_oval,
)
from gui.animations_v2 import (
    Animator, NumericTween, ParticleSystem, GlowPulse, StaggeredReveal,
)


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------
STATE_IDLE       = "idle"
STATE_LISTENING  = "listening"
STATE_THINKING   = "thinking"
STATE_RESPONDING = "responding"
STATE_TOOL       = "tool"
STATE_OFFLINE    = "offline"

STATE_LABELS = {
    STATE_IDLE:       ("READY", TEXT_DIM),
    STATE_LISTENING:  ("LISTENING", OK),
    STATE_THINKING:   ("THINKING", CYAN),
    STATE_RESPONDING: ("RESPONDING", BLUE),
    STATE_TOOL:       ("RUNNING TOOLS", AMBER),
    STATE_OFFLINE:    ("OFFLINE", ERROR),
}

NAV_ITEMS = [
    ("new_chat",  "New Chat"),
    ("chat",      "Chat"),
    ("history",   "History"),
    ("system",    "System"),
    ("settings",  "Settings"),
    ("about",     "About"),
]


# ===========================================================================
# GlowButton — neon button with glow, hover lift, press scale
# ===========================================================================
class GlowButton(tk.Canvas):
    def __init__(
        self,
        master,
        text: str = "",
        *,
        kind: str = "primary",
        width: int = 140,
        height: int = 44,
        radius: int = 12,
        command: Optional[Callable[[], None]] = None,
        font=None,
        glow: bool = True,
        **kw,
    ):
        super().__init__(
            master, width=width, height=height,
            bg=BG_DEEP, highlightthickness=0, bd=0, **kw,
        )
        self._text = text
        self._kind = kind
        self._command = command
        self._font = font or FONT_UI_BOLD
        self._width = width
        self._height = height
        self._radius = radius
        self._state = "idle"  # idle | hover | active | disabled
        self._glow_enabled = glow
        self._glow_pulse: Optional[GlowPulse] = None
        self._glow_item: Optional[int] = None
        self._colors = {
            "primary":  (CYAN,   TEXT_INK),
            "ghost":    (BG_PANEL, TEXT_HI),
            "danger":   (ERROR,  TEXT_HI),
            "text":     (BG_DEEP, CYAN),
            "magenta":  (MAGENTA, TEXT_HI),
            "amber":    (AMBER,  TEXT_INK),
        }[kind]

        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonPress-1>", self._on_press)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Return>", lambda e: self._invoke())
        self.bind("<space>", lambda e: self._invoke())
        self.bind("<Configure>", self._on_configure, add="+")
        self._draw()

    # ------------------------------------------------------------------
    def _colors_for_state(self):
        base_bg, base_fg = self._colors
        if self._state == "disabled":
            return darken(base_bg, 0.55), TEXT_DIM
        if self._state == "active":
            return lighten(base_bg, 0.16), base_fg
        if self._state == "hover":
            return lighten(base_bg, 0.10), base_fg
        return base_bg, base_fg

    def _draw(self) -> None:
        self.delete("all")
        bg, fg = self._colors_for_state()
        w, h = self._width, self._height
        r = min(self._radius, h // 2)

        # Outer glow when active/hover
        if self._glow_enabled and self._state in ("hover", "active"):
            glow_color = self._colors[0]
            self._glow_item = self.create_oval(
                w // 2 - h, 0, w // 2 + h, h,
                fill="", outline=blend_hex(BG_DEEP, glow_color, 0.35),
                width=3,
            )
            GlowPulse(self, self._glow_item, color=glow_color, duration_ms=1400).start()

        # Button body — rounded rect via polygon
        points = [
            r, 0,
            w - r, 0,
            w, 0,
            w, r,
            w, h - r,
            w, h,
            w - r, h,
            r, h,
            0, h,
            0, h - r,
            0, r,
            0, 0,
        ]
        self.create_polygon(points, smooth=True, fill=bg, outline="")

        # Border highlight on hover
        if self._state == "hover":
            self.create_polygon(points, smooth=True, fill="",
                                outline=blend_hex(BORDER, self._colors[0], 0.6),
                                width=1)

        # Text centered
        self.create_text(
            w // 2, h // 2, text=self._text,
            fill=fg, font=self._font, anchor="center",
        )

    def _on_enter(self, _event=None):
        if self._state == "disabled":
            return
        self._state = "hover"
        self._draw()

    def _on_leave(self, _event=None):
        if self._state == "disabled":
            return
        self._state = "idle"
        self._draw()

    def _on_press(self, _event=None):
        if self._state == "disabled":
            return
        self._state = "active"
        self._draw()

    def _on_release(self, _event=None):
        self._state = "hover" if self._win_contain_mouse() else "idle"
        self._draw()
        if self._command:
            self._invoke()

    def _win_contain_mouse(self) -> bool:
        try:
            x = self.winfo_pointerx() - self.winfo_rootx()
            y = self.winfo_pointery() - self.winfo_rooty()
            return 0 <= x <= self._width and 0 <= y <= self._height
        except tk.TclError:
            return False

    def _invoke(self):
        if self._state == "disabled" or not self._command:
            return
        self._command()

    def _on_configure(self, event=None):
        if event and (event.width != self._width or event.height != self._height):
            self._width = event.width
            self._height = event.height
            self._draw()

    # ------------------------------------------------------------------
    def set_text(self, text: str):
        self._text = text
        self._draw()

    def set_kind(self, kind: str):
        self._kind = kind
        self._colors = {
            "primary":  (CYAN,   TEXT_INK),
            "ghost":    (BG_PANEL, TEXT_HI),
            "danger":   (ERROR,  TEXT_HI),
            "text":     (BG_DEEP, CYAN),
            "magenta":  (MAGENTA, TEXT_HI),
            "amber":    (AMBER,  TEXT_INK),
        }[kind]
        self._draw()

    def set_enabled(self, enabled: bool):
        self._state = "idle" if enabled else "disabled"
        self._draw()


# ===========================================================================
# NavIcon — crisp vector navigation icon
# ===========================================================================
class NavIcon(tk.Canvas):
    def __init__(self, master, icon: str, color: str, size: int = 22,
                 bg: str = BG_DEEP, **kw):
        super().__init__(
            master, width=size, height=size, bg=bg,
            highlightthickness=0, bd=0, **kw,
        )
        self._icon = icon
        self._size = size
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.delete("all")
        s = self._size
        ls = {"fill": color, "width": 1.8, "capstyle": tk.ROUND, "joinstyle": tk.ROUND}
        os_ = {"fill": "", "outline": color, "width": 1.8}
        if self._icon in ("new_chat", "chat"):
            self.create_line(4, 4, s - 4, 4, s - 4, s * 0.62, s * 0.44, s * 0.62,
                             s * 0.32, s * 0.78, s * 0.32, s * 0.62, 4, s * 0.62,
                             4, 4, smooth=True, **ls)
            if self._icon == "new_chat":
                self.create_line(s * 0.44, s * 0.28, s * 0.44, s * 0.52, **ls)
                self.create_line(s * 0.36, s * 0.42, s * 0.56, s * 0.42, **ls)
            else:
                for x in (s * 0.36, s * 0.5, s * 0.64):
                    self.create_oval(x - 0.8, s * 0.39 - 0.8, x + 0.8, s * 0.39 + 0.8,
                                     fill=color, outline="")
        elif self._icon == "history":
            self.create_oval(3, 3, s - 3, s - 3, **os_)
            self.create_line(s * 0.5, s * 0.3, s * 0.5, s * 0.5, s * 0.66, s * 0.58, **ls)
            self.create_line(s * 0.2, s * 0.3, s * 0.14, s * 0.22, **ls)
        elif self._icon == "status":
            self.create_rectangle(3, s * 0.2, s - 3, s * 0.62, **os_)
            self.create_line(s * 0.36, s, s * 0.64, s, **ls)
            self.create_line(s * 0.5, s * 0.62, s * 0.5, s, **ls)
            self.create_line(s * 0.28, s * 0.5, s * 0.4, s * 0.38, s * 0.5, s * 0.5,
                             s * 0.64, s * 0.34, **ls)
        elif self._icon == "settings":
            self.create_oval(s * 0.32, s * 0.32, s * 0.68, s * 0.68, **os_)
            for x1, y1, x2, y2 in (
                (s * 0.5, s * 0.12, s * 0.5, s * 0.28), (s * 0.5, s * 0.72, s * 0.5, s * 0.88),
                (s * 0.12, s * 0.5, s * 0.28, s * 0.5), (s * 0.72, s * 0.5, s * 0.88, s * 0.5),
                (s * 0.22, s * 0.22, s * 0.34, s * 0.34), (s * 0.66, s * 0.66, s * 0.78, s * 0.78),
                (s * 0.22, s * 0.78, s * 0.34, s * 0.66), (s * 0.66, s * 0.22, s * 0.78, s * 0.34),
            ):
                self.create_line(x1, y1, x2, y2, **ls)
        elif self._icon == "voice":
            self.create_line(s * 0.5, s * 0.2, s * 0.5, s * 0.42, **ls)
            self.create_oval(s * 0.34, s * 0.42, s * 0.66, s * 0.62, **os_)
            self.create_line(s * 0.34, s * 0.74, s * 0.66, s * 0.74, **ls)
        else:
            self.create_oval(3, 3, s - 3, s - 3, **os_)
            self.create_oval(s * 0.44, s * 0.3, s * 0.56, s * 0.42, fill=color, outline="")


# ===========================================================================
# ChatMessage — animated bubble with typewriter streaming
# ===========================================================================
class ChatMessage(tk.Frame):
    def __init__(
        self,
        master,
        role: str,
        msg_id: int,
        on_height_change: Optional[Callable[[], None]] = None,
        **kw,
    ):
        super().__init__(master, bg=BG_PANEL, **kw)
        self._role = role
        self._msg_id = msg_id
        self._text = ""
        self._sources: List[dict] = []
        self._sources_expanded = False
        self._on_height_change = on_height_change
        self._animated_in = False
        self._build()
        self._animate_entrance()

    def _build(self):
        if self._role == "user":
            self._bg, self._border = BG_CARD, CYAN_DIM
            self._label, self._lc = "YOU", BLUE
            self._padx, self._anchor = (70, 16), "e"
        elif self._role == "assistant":
            self._bg, self._border = BG_INPUT, BORDER_HI
            self._label, self._lc = "ZERO", CYAN
            self._padx, self._anchor = (16, 70), "w"
        elif self._role == "status":
            self._bg, self._border = BG_PANEL, BORDER
            self._label, self._lc = "", TEXT_DIM
            self._padx, self._anchor = (16, 16), "w"
        else:
            self._bg, self._border = "#1A0A0E", ERROR
            self._label, self._lc = "ERROR", ERROR
            self._padx, self._anchor = (16, 70), "w"

        self._outer = tk.Frame(self, bg=self._border, padx=1, pady=1)
        self._outer.pack(fill=tk.X, padx=self._padx, pady=6, anchor=self._anchor)
        self._inner = tk.Frame(self._outer, bg=self._bg)
        self._inner.pack(fill=tk.X)

        if self._label:
            hdr = tk.Frame(self._inner, bg=self._bg)
            hdr.pack(fill=tk.X, padx=14, pady=(10, 2))
            tk.Label(hdr, text=self._label, bg=self._bg, fg=self._lc,
                     font=FONT_LABEL).pack(side=tk.LEFT)
            if self._role == "assistant":
                GlowButton(
                    hdr, text="COPY", kind="ghost", width=60, height=26,
                    command=self.copy_text, font=FONT_UI_TINY, glow=False,
                ).pack(side=tk.RIGHT)
            tk.Label(hdr, text=time.strftime("%H:%M"), bg=self._bg, fg=TEXT_DIM,
                     font=FONT_UI_TINY).pack(side=tk.RIGHT, padx=(6, 0))

        self._txt = tk.Text(
            self._inner, bg=self._bg, fg=TEXT_HI,
            insertbackground=CYAN, relief=tk.FLAT, bd=0,
            font=FONT_UI, wrap=tk.WORD, width=1, height=1,
            state=tk.DISABLED, cursor="arrow",
            padx=14, pady=12, spacing1=2, spacing2=2, spacing3=4,
            highlightthickness=0,
        )
        self._txt.pack(fill=tk.X, expand=True)
        if self._role == "status":
            self._txt.configure(fg=TEXT_DIM, font=("Segoe UI", 9, "italic"))

        self._sources_host = tk.Frame(self._inner, bg=self._bg)
        self._sources_toggle = tk.Button(
            self._sources_host, text="View sources",
            command=self._toggle_sources, bg=self._bg, fg=CYAN_DIM,
            activebackground=self._bg, activeforeground=CYAN,
            relief=tk.FLAT, bd=0, anchor="w", font=FONT_UI_TINY, cursor="hand2",
        )
        self._sources_toggle.pack(anchor="w", padx=14, pady=(0, 3))
        self._sources_details = tk.Frame(self._sources_host, bg=self._bg)
        self._sources_host.pack(fill=tk.X, padx=14, pady=(0, 12))
        self._sources_host.pack_forget()

        self._txt.bind("<Configure>", self._on_txt_configure)

    # ------------------------------------------------------------------
    def _animate_entrance(self):
        if reduced_motion():
            self._animated_in = True
            self._outer.configure(bg=self._border)
            self._inner.configure(bg=self._bg)
            self._txt.configure(bg=self._bg, fg=TEXT_HI)
            return
        self._outer.configure(bg=BG_PANEL)
        self._inner.configure(bg=BG_PANEL)
        self._txt.configure(bg=BG_PANEL, fg=TEXT_DIM)

        def frame(t):
            self._outer.configure(bg=blend_hex(BG_PANEL, self._border, t))
            self._inner.configure(bg=blend_hex(BG_PANEL, self._bg, t))
            self._txt.configure(bg=blend_hex(BG_PANEL, self._bg, t),
                                fg=blend_hex(TEXT_DIM, TEXT_HI, t))

        Animator(self, duration_ms=450, on_frame=frame,
                 on_complete=lambda: setattr(self, "_animated_in", True),
                 easing="out_cubic").start()

    # ------------------------------------------------------------------
    def set_sources(self, sources, expand=False):
        self._sources = [
            s for s in (sources or [])
            if isinstance(s, dict) and self._is_safe_url(str(s.get("url") or "").strip())
        ]
        if not self._sources:
            self._sources_expanded = False
            self._sources_host.pack_forget()
            self._notify_height()
            return
        self._sources_expanded = bool(expand)
        for child in self._sources_details.winfo_children():
            child.destroy()
        for source in self._sources:
            url = str(source.get("url") or "").strip()
            title = str(source.get("title") or "").strip()
            domain = str(source.get("domain") or "").strip()
            date = str(source.get("published_date") or "").strip()
            note = str(source.get("support_note") or "").strip()
            if not domain and url:
                try:
                    from urllib.parse import urlsplit
                    domain = (urlsplit(url).hostname or "").removeprefix("www.")
                except ValueError:
                    domain = ""
            primary = title or domain or url
            if not primary:
                continue
            row = tk.Frame(self._sources_details, bg=self._bg)
            row.pack(fill=tk.X, anchor="w", pady=2)
            lbl = tk.Label(row, text=primary, bg=self._bg, fg=CYAN,
                           font=FONT_UI_SMALL, anchor="w", justify=tk.LEFT, wraplength=720)
            lbl.pack(fill=tk.X, anchor="w")
            if self._is_safe_url(url):
                lbl.configure(cursor="hand2")
                lbl.bind("<Button-1>", lambda _e, target=url: self._open_url(target))
            details = [v for v in (domain, date, note) if v]
            if details:
                tk.Label(row, text=" · ".join(details), bg=self._bg, fg=TEXT_DIM,
                         font=FONT_UI_TINY, anchor="w", justify=tk.LEFT, wraplength=720
                ).pack(fill=tk.X, anchor="w", pady=(1, 0))
        self._sources_host.pack(fill=tk.X, padx=14, pady=(0, 12))
        self._sources_toggle.configure(
            text="Hide sources" if self._sources_expanded else "View sources")
        if self._sources_expanded:
            self._sources_details.pack(fill=tk.X, padx=14, pady=(0, 5))
        else:
            self._sources_details.pack_forget()
        self._notify_height()

    def _toggle_sources(self):
        if not self._sources:
            return
        self._sources_expanded = not self._sources_expanded
        self._sources_toggle.configure(
            text="Hide sources" if self._sources_expanded else "View sources")
        if self._sources_expanded:
            self._sources_details.pack(fill=tk.X, padx=14, pady=(0, 5))
        else:
            self._sources_details.pack_forget()
        self._notify_height()

    @staticmethod
    def _is_safe_url(url):
        from urllib.parse import urlsplit
        import ipaddress
        try:
            parsed = urlsplit(url)
            host = parsed.hostname
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https") or not host:
            return False
        if parsed.username or parsed.password:
            return False
        host = host.lower().rstrip(".")
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
            return False
        try:
            if not ipaddress.ip_address(host).is_global:
                return False
        except ValueError:
            pass
        return True

    def _open_url(self, url):
        import webbrowser
        try:
            webbrowser.open(url, new=2)
        except OSError:
            logger.exception("GUI: failed to open source URL.")

    # ------------------------------------------------------------------
    def set_text(self, text, *, stream=False):
        self._text = text
        self._txt.configure(state=tk.NORMAL)
        self._txt.delete("1.0", tk.END)
        if stream and not reduced_motion():
            Typewriter(self, self._txt, text, delay_ms=12,
                       on_tick=self.refresh_height,
                       on_complete=self._on_typewriter_done).start()
        else:
            self._txt.insert(tk.END, text)
            self._txt.configure(state=tk.DISABLED)
            self.refresh_height()

    def _on_typewriter_done(self):
        try:
            self._txt.configure(state=tk.DISABLED)
        except tk.TclError:
            pass
        self.refresh_height()

    def append(self, text):
        self._text += text
        self._txt.configure(state=tk.NORMAL)
        self._txt.insert(tk.END + "-1c", text)
        self._txt.configure(state=tk.DISABLED)
        self.refresh_height()

    def _on_txt_configure(self, event=None):
        if event is not None and event.width <= 20:
            return
        self.after_idle(self.refresh_height)

    def refresh_height(self):
        lines = 1
        if self._text:
            try:
                res = self._txt.count("1.0", "end-1c", "displaylines")
                if res and res[0] is not None:
                    lines = max(1, int(res[0]))
            except Exception:
                lines = max(1, len(self._text.splitlines()))
        try:
            cur = int(self._txt.cget("height"))
        except Exception:
            cur = 0
        if cur != lines:
            self._txt.configure(height=lines)
        self._notify_height()

    def _notify_height(self):
        if self._on_height_change:
            self._on_height_change()

    def copy_text(self):
        try:
            self.clipboard_clear()
            self.clipboard_append(self._text)
        except Exception:
            pass

    def get_text(self):
        return self._text


# ===========================================================================
# ChatPane — scrollable conversation
# ===========================================================================
class ChatPane(tk.Frame):
    MAX_CONTENT_WIDTH = 1080

    def __init__(self, master, **kw):
        super().__init__(master, bg=BG_PANEL, **kw)
        self._msg_counter = 0
        self._messages: List[ChatMessage] = []
        self._last_canvas_width = 0
        self._refresh_after_id: Optional[str] = None
        self._build()

    def _build(self):
        self._canvas = tk.Canvas(self, bg=BG_PANEL, highlightthickness=0, bd=0)
        self._scrollbar = tk.Canvas(self, width=8, bg=BG_PANEL,
                                    highlightthickness=0, bd=0)
        self._scroll_fractions = (0.0, 1.0)
        self._thumb_bounds = (0, 0)
        self._thumb_drag_offset = 0
        self._canvas.configure(yscrollcommand=self._update_scrollbar)
        self._scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scrollbar.bind("<Configure>", self._redraw_scrollbar)
        self._scrollbar.bind("<Button-1>", self._on_sb_press)
        self._scrollbar.bind("<B1-Motion>", self._on_sb_drag)
        self._inner = tk.Frame(self._canvas, bg=BG_PANEL)
        self._win_id = self._canvas.create_window((0, 0), window=self._inner, anchor="nw")
        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._bind_wheel(self._canvas)
        self._bind_wheel(self._inner)

    def _update_scrollbar(self, first, last):
        self._scroll_fractions = (float(first), float(last))
        self._redraw_scrollbar()

    def _redraw_scrollbar(self, event=None):
        self._scrollbar.delete("scroll-thumb")
        first, last = self._scroll_fractions
        height = self._scrollbar.winfo_height()
        if height <= 0 or last - first >= 0.999:
            return
        th = min(height, max(24, int(height * (last - first))))
        top = min(int(first * height), height - th)
        self._thumb_bounds = (top, th)
        width = self._scrollbar.winfo_width()
        self._scrollbar.create_rectangle(2, top, max(3, width - 2), top + th,
                                         fill=CYAN_DIM, outline="", tags="scroll-thumb")

    def _sb_move_to(self, y):
        first, last = self._scroll_fractions
        height = self._scrollbar.winfo_height()
        th = self._thumb_bounds[1]
        travel = height - th
        if travel <= 0:
            return
        top = max(0, min(y, travel))
        max_first = max(0.0, 1.0 - (last - first))
        self._canvas.yview_moveto(top / travel * max_first)

    def _on_sb_press(self, event):
        top, th = self._thumb_bounds
        if top <= event.y <= top + th:
            self._thumb_drag_offset = event.y - top
        else:
            self._thumb_drag_offset = th // 2
            self._sb_move_to(event.y - self._thumb_drag_offset)
        return "break"

    def _on_sb_drag(self, event):
        self._sb_move_to(event.y - self._thumb_drag_offset)
        return "break"

    def _bind_wheel(self, widget):
        widget.bind("<MouseWheel>", self._on_wheel, add="+")
        for child in widget.winfo_children():
            self._bind_wheel(child)

    def _on_inner_configure(self, event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        if event.width <= 20:
            return
        if event.width != self._last_canvas_width:
            self._last_canvas_width = event.width
            cw = min(event.width, self.MAX_CONTENT_WIDTH)
            left = max(0, (event.width - cw) // 2)
            self._canvas.coords(self._win_id, left, 0)
            self._canvas.itemconfig(self._win_id, width=cw)
            self._schedule_refresh()

    def _schedule_refresh(self):
        if self._refresh_after_id is None:
            self._refresh_after_id = self.after_idle(self._refresh_all)

    def _refresh_all(self):
        self._refresh_after_id = None
        for msg in self._messages:
            if msg.winfo_exists():
                msg.refresh_height()
        self._on_inner_configure()

    def _on_wheel(self, event):
        bbox = self._canvas.bbox("all")
        if not bbox:
            return "break"
        ch = bbox[3] - bbox[1]
        cw_h = self._canvas.winfo_height()
        if ch <= cw_h:
            return "break"
        if event.delta == 0:
            return "break"
        direction = -1 if event.delta > 0 else 1
        steps = max(1, abs(event.delta) // 120)
        self._canvas.yview_scroll(direction * steps * 2, "units")
        return "break"

    def _on_msg_height(self):
        self._on_inner_configure()
        self._scroll_to_bottom()

    def _scroll_to_bottom(self):
        self._canvas.update_idletasks()
        self._on_inner_configure()
        self._canvas.yview_moveto(1.0)

    def add_message(self, role, text="", sources=None, sources_requested=False,
                    stream=False) -> ChatMessage:
        self._msg_counter += 1
        msg = ChatMessage(self._inner, role=role, msg_id=self._msg_counter,
                          on_height_change=self._on_msg_height)
        msg.pack(fill=tk.X, pady=2)
        self._bind_wheel(msg)
        if text:
            msg.set_text(text, stream=stream)
        if sources:
            msg.set_sources(sources, expand=sources_requested)
        self._messages.append(msg)
        self._scroll_to_bottom()
        return msg

    def remove_message(self, msg):
        if msg in self._messages:
            self._messages.remove(msg)
        try:
            msg.destroy()
        except Exception:
            pass
        self._on_inner_configure()

    def get_all(self):
        return list(self._messages)

    def clear(self):
        for m in self._messages:
            m.destroy()
        self._messages.clear()
        self._on_inner_configure()
        self._canvas.yview_moveto(0.0)

    def destroy(self):
        if self._refresh_after_id is not None:
            try:
                self.after_cancel(self._refresh_after_id)
            except tk.TclError:
                pass
        super().destroy()


# ===========================================================================
# ComposerBar — message input + voice + send
# ===========================================================================
class ComposerBar(tk.Frame):
    def __init__(self, master, on_send, on_voice=None, **kw):
        super().__init__(master, bg=BG_DEEP, **kw)
        self._on_send = on_send
        self._on_voice = on_voice
        self._busy = False
        self._build()

    def _build(self):
        tk.Frame(self, bg=BORDER, height=1).pack(fill=tk.X)
        bar = tk.Frame(self, bg=BG_DEEP)
        bar.pack(fill=tk.X, padx=44, pady=(9, 8))

        guide = tk.Frame(bar, bg=BG_DEEP)
        guide.pack(fill=tk.X, pady=(0, 7))
        tk.Label(guide, text="MESSAGE ZERO", bg=BG_DEEP, fg=TEXT_MID,
                 font=FONT_LABEL).pack(side=tk.LEFT)
        tk.Label(guide, text="ENTER TO SEND  ·  SHIFT+ENTER NEW LINE",
                 bg=BG_DEEP, fg=TEXT_DIM, font=FONT_UI_TINY).pack(side=tk.RIGHT)

        outer = tk.Frame(bar, bg=BG_INPUT, padx=8, pady=6,
                         highlightthickness=1, highlightbackground=BORDER,
                         highlightcolor=BORDER_HI)
        outer.pack(fill=tk.X, expand=True)

        self._text = tk.Text(
            outer, height=2, bg=BG_INPUT, fg=TEXT_HI,
            insertbackground=CYAN, relief=tk.FLAT, bd=0,
            padx=12, pady=10, font=FONT_UI, wrap=tk.WORD,
            highlightthickness=0,
        )
        self._text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(6, 0))
        self._text.bind("<Return>", self._on_return)
        self._text.bind("<Shift-Return>", self._on_shift_return)
        self._text.bind("<KeyRelease>", self._on_key_release)
        self._text.bind("<FocusIn>", self._on_focus_in)
        self._text.bind("<FocusOut>", self._on_focus_out)

        self._ph = tk.Label(self._text, text="Ask ZERO anything…",
                            bg=BG_INPUT, fg=TEXT_DIM, font=FONT_UI, cursor="xterm")
        self._ph.bind("<Button-1>", lambda e: self._text.focus_set())

        self._voice_btn = GlowButton(
            outer, text="◐", kind="ghost", width=38, height=38,
            command=self._toggle_voice, font=("Segoe UI", 12), glow=False,
        )
        self._voice_btn.pack(side=tk.RIGHT, padx=(6, 4))
        self._btn = GlowButton(
            outer, text="Send", kind="primary", width=92, height=38,
            command=self._send, font=FONT_UI_BOLD,
        )
        self._btn.pack(side=tk.RIGHT, padx=(0, 4))

        self._update_ph()
        self._text.focus_set()

    def _update_ph(self, event=None):
        if not self._text.get("1.0", "end-1c"):
            self._ph.place(x=14, y=10)
        else:
            self._ph.place_forget()

    def _toggle_voice(self):
        if self._on_voice:
            self._on_voice()

    def _on_key_release(self, event=None):
        self._update_ph()

    def _on_focus_in(self, event=None):
        self._text.master.configure(highlightbackground=BORDER_HI)
        self._update_ph()

    def _on_focus_out(self, event=None):
        self._text.master.configure(highlightbackground=BORDER)
        self._update_ph()

    def _on_return(self, event):
        if self._busy:
            return "break"
        self._send()
        return "break"

    def _on_shift_return(self, event):
        if self._busy:
            return "break"
        return None

    def _send(self):
        if self._busy:
            return
        text = self._text.get("1.0", tk.END).strip()
        if not text:
            return
        self._text.delete("1.0", tk.END)
        self._update_ph()
        self._on_send(text)

    def set_busy(self, busy: bool):
        self._busy = busy
        if busy:
            self._btn.set_text("Working…")
            self._btn.set_kind("ghost")
            self._btn.set_enabled(False)
            self._voice_btn.set_enabled(False)
        else:
            self._btn.set_text("Send")
            self._btn.set_kind("primary")
            self._btn.set_enabled(True)
            self._voice_btn.set_enabled(True)
        self._text.configure(state=tk.DISABLED if busy else tk.NORMAL,
                             cursor="arrow" if busy else "xterm")
        self._voice_btn.set_enabled(not busy)
        if not busy:
            self._text.focus_set()
            self._update_ph()

    def set_voice_listening(self, listening: bool):
        self._voice_btn.set_kind("danger" if listening else "ghost")
        self._voice_btn.set_text("▣" if listening else "◐")

    def get_text(self):
        return self._text.get("1.0", tk.END).strip()

    def set_text(self, text):
        self._text.configure(state=tk.NORMAL)
        self._text.delete("1.0", tk.END)
        if text:
            self._text.insert("1.0", text)
        self._update_ph()

    def clear(self):
        self.set_text("")


# ===========================================================================
# CommandPalette — Ctrl+K overlay
# ===========================================================================
class CommandPalette(tk.Toplevel):
    def __init__(self, root, on_action: Callable[[str], None]):
        super().__init__(root)
        self._on_action = on_action
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(bg=BG_DEEP)
        self._visible = False

        self._frame = tk.Frame(self, bg=BG_CARD, highlightthickness=1,
                               highlightbackground=BORDER_HI)
        self._frame.pack(fill=tk.BOTH, expand=True, padx=2, pady=2)

        self._entry = tk.Entry(self._frame, bg=BG_INPUT, fg=TEXT_HI,
                               insertbackground=CYAN, relief=tk.FLAT, bd=0,
                               font=FONT_UI, highlightthickness=0)
        self._entry.pack(fill=tk.X, padx=20, pady=(16, 8))
        self._entry.bind("<KeyRelease>", self._on_key)
        self._entry.bind("<Return>", self._on_enter)
        self._entry.bind("<Escape>", lambda e: self.hide())

        self._results = tk.Frame(self._frame, bg=BG_CARD)
        self._results.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 16))
        self._items: List[tuple] = []
        self._widgets: List[tk.Frame] = []
        self.withdraw()

    def show(self):
        self._entry.delete(0, tk.END)
        self._on_key()
        self._visible = True
        self.deiconify()
        self._center()
        self._entry.focus_set()
        self.lift()

    def hide(self):
        self._visible = False
        self.withdraw()

    def _center(self):
        self.update_idletasks()
        rx, ry = self.master.winfo_rootx(), self.master.winfo_rooty()
        rw, rh = self.master.winfo_width(), self.master.winfo_height()
        w, h = 540, 420
        self.geometry(f"{w}x{h}+{rx + (rw - w) // 2}+{ry + (rh - h) // 2}")

    def _on_key(self, event=None):
        q = self._entry.get().strip().lower()
        for w in self._widgets:
            w.destroy()
        self._widgets.clear()
        self._items.clear()
        actions = (
            ("new chat", "Start a new conversation", "new_chat"),
            ("history", "Open conversation history", "history"),
            ("system", "View system monitor", "system"),
            ("settings", "Open ZERO settings", "settings"),
            ("about", "About ZERO", "about"),
            ("clear", "Clear current conversation", "clear"),
            ("voice", "Toggle voice input", "voice"),
        )
        matched = [a for a in actions if q in a[0].lower() or q in a[1].lower()] if q else actions
        for key, desc, code in matched[:8]:
            row = tk.Frame(self._results, bg=BG_CARD, cursor="hand2")
            row.pack(fill=tk.X, pady=2)
            tk.Label(row, text=key, bg=BG_CARD, fg=TEXT_HI,
                     font=FONT_UI_BOLD, anchor="w").pack(side=tk.LEFT, padx=14, pady=9)
            tk.Label(row, text=desc, bg=BG_CARD, fg=TEXT_MID,
                     font=FONT_UI_SMALL, anchor="e").pack(side=tk.RIGHT, padx=14, pady=9)
            row.bind("<Button-1>", lambda e, c=code: self._pick(c))
            row.bind("<Enter>", lambda e, r=row: r.configure(bg=BG_HOVER))
            row.bind("<Leave>", lambda e, r=row: r.configure(bg=BG_CARD))
            self._widgets.append(row)
            self._items.append((key, code))
        if self._items:
            self._widgets[0].configure(bg=BG_HOVER)

    def _on_enter(self, event):
        if self._items:
            self._pick(self._items[0][1])

    def _pick(self, code: str):
        self.hide()
        self._on_action(code)


# ===========================================================================
# AnimatedCore — holographic sphere + orbiting particles + data streams
# ===========================================================================
class AnimatedCore(tk.Canvas):
    FRAME_MS = 16

    def __init__(self, master, size: int = 460, **kw):
        w = kw.pop("width", size)
        h = kw.pop("height", size)
        super().__init__(
            master, width=w, height=h,
            bg=BG_PANEL, highlightthickness=0, bd=0, **kw,
        )
        self._state = STATE_IDLE
        self._running = False
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._scene: Optional[tuple[float, float, float]] = None
        self._orbits: List = []
        self._pulse: Optional[GlowPulse] = None
        self._particles: Optional[ParticleSystem] = None
        self._orb_image = None
        self._particles = ParticleSystem(
            self, emit_rate=9, max_particles=70,
            colors=[CYAN, BLUE, MAGENTA, AMBER],
            gravity=0.0, friction=0.965,
            lifespan=(1.2, 2.6), speed=(0.35, 1.5), size=(1.2, 3.0),
        )
        self.bind("<Configure>", self._on_configure, add="+")

    # ------------------------------------------------------------------
    def set_state(self, state: str) -> None:
        if self._state == state:
            return
        self._state = state
        for orb in self._orbits:
            if hasattr(orb, 'set_color'):
                orb.set_color(self._accent())
        self._draw_scene()
        if self._running:
            self._draw_motion()

    def start(self) -> None:
        if self._running or reduced_motion():
            self._draw_scene()
            return
        self._running = True
        self._draw_scene()
        if self._particles:
            self._particles.start()
        self._tick()

    def stop(self) -> None:
        self._running = False
        for orb in self._orbits:
            if hasattr(orb, 'stop'):
                orb.stop(clear=True)
        if self._particles:
            self._particles.stop(clear=True)
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    # ------------------------------------------------------------------
    def _on_configure(self, event) -> None:
        if min(event.width, event.height) > 40:
            self._draw_scene()

    def _tick(self) -> None:
        if not self._running:
            return
        self._phase += self.FRAME_MS / 1000.0
        self._draw_motion()
        self._after_id = self.after(self.FRAME_MS, self._tick)

    def _accent(self) -> str:
        if self._state == STATE_TOOL:
            return AMBER
        if self._state == STATE_OFFLINE:
            return TEXT_DIM
        return CYAN

    def _draw_scene(self) -> None:
        w = max(1, self.winfo_width() or int(self.cget("width")))
        h = max(1, self.winfo_height() or int(self.cget("height")))
        if w <= 40 or h <= 40:
            return
        self.delete("scene")
        self.delete("motion")

        cx, cy = w / 2, h * 0.44
        radius = min(w * 0.24, h * 0.30, 150)
        self._scene = (cx, cy, radius)
        accent = self._accent()

        # Corner brackets
        br = blend_hex(BG_PANEL, BORDER_HI, 0.5)
        bsz = 28
        for (x, y) in ((24, 24), (w - 24 - bsz, 24), (24, h - 24 - bsz), (w - 24 - bsz, h - 24 - bsz)):
            self.create_line(x, y, x + bsz, y, fill=br, width=1, tags="scene")
            self.create_line(x, y, x, y + bsz, fill=br, width=1, tags="scene")
        self.create_text(32, 32, text="ZERO CORE", anchor="w",
                         fill=TEXT_DIM, font=("Segoe UI", 7, "bold"), tags="scene")
        self.create_text(w - 32, 32, text="LOCAL · PRIVATE", anchor="e",
                         fill=CYAN_DIM, font=("Segoe UI", 7, "bold"), tags="scene")

        # Gradient shell layers
        for layer in range(10, 0, -1):
            outer = radius * (1 + layer * 0.09)
            shade = blend_hex(BG_PANEL, "#0A1420", 0.08 / layer)
            self.create_oval(cx - outer, cy - outer, cx + outer, cy + outer,
                             fill="", outline=shade, width=1, tags="scene")
        for layer in range(14, 0, -1):
            inset = radius * (layer / 14)
            shade = blend_hex("#020305", "#060A12", 1 - layer / 15)
            self.create_oval(cx - inset, cy - inset, cx + inset, cy + inset,
                             fill=shade, outline="", tags="scene")

        # Orb artwork
        if w >= 360 and h >= 280:
            assets_dir = str(resource_path("assets"))
            path = os.path.join(assets_dir, "zero-core.png")
            if os.path.isfile(path):
                try:
                    self._orb_image = tk.PhotoImage(master=self, file=path)
                    self.create_image(cx, cy, image=self._orb_image, tags="scene")
                except tk.TclError:
                    pass

        self.create_oval(cx - radius, cy - radius, cx + radius, cy + radius,
                         fill="", outline=blend_hex(CYAN_DIM, accent, 0.45),
                         width=1, tags="scene")

        # Grid
        for factor in (0.2, 0.45, 0.65, 0.85):
            self.create_oval(cx - radius * factor, cy - radius,
                             cx + radius * factor, cy + radius,
                             outline=blend_hex(BG_PANEL, accent, 0.30),
                             width=1, tags="scene")
            hh = radius * factor
            hw = radius * math.sqrt(1 - factor * factor)
            self.create_oval(cx - hw, cy - hh, cx + hw, cy + hh,
                             outline=blend_hex(BG_PANEL, accent, 0.33),
                             width=1, tags="scene")

        # Surface dots
        for index in range(72):
            fraction = (index + 0.5) / 72
            angle = index * 2.399963
            distance = radius * 0.86 * math.sqrt(fraction)
            x = cx + distance * math.cos(angle)
            y = cy + distance * math.sin(angle)
            hue = AMBER if x < cx and index % 3 == 0 else CYAN
            strength = 0.18 + 0.10 * (index % 5)
            color = blend_hex("#020305", hue, strength)
            dot = 1 if index % 4 else 2
            self.create_oval(x, y, x + dot, y + dot, fill=color, outline="", tags="scene")
            if index % 18 == 0:
                self.create_line(x - 3, y, x + 3, y, fill=color, width=1, tags="scene")
                self.create_line(x, y - 3, x, y + 3, fill=color, width=1, tags="scene")

        # Amber detail arc
        for start, end in ((-2.5, -1.4), (0.05, 0.8)):
            points = []
            for step in range(24):
                angle = start + (end - start) * step / 23
                points.extend((
                    cx + radius * math.cos(angle),
                    cy + radius * 0.68 * math.sin(angle),
                ))
            self.create_line(*points, fill=blend_hex(BG_PANEL, AMBER, 0.82),
                             width=2, smooth=True, tags="scene")

        # Platform & light path
        platform_y = cy + radius * 1.10
        self.create_line(cx, cy - radius * 1.40, cx, platform_y,
                         fill=blend_hex(BG_PANEL, CYAN, 0.28), width=1, tags="scene")
        self.create_line(cx - 10, cy, cx + 10, cy,
                         fill=blend_hex(BG_PANEL, accent, 0.55), width=1, tags="scene")
        self.create_line(cx, cy - 10, cx, cy + 10,
                         fill=blend_hex(BG_PANEL, accent, 0.55), width=1, tags="scene")
        self.create_oval(cx - 4, cy - 4, cx + 4, cy + 4,
                         fill=blend_hex(BG_PANEL, TEXT_HI, 0.6),
                         outline=accent, width=1, tags="scene")
        for scale in (1.0, 1.6, 2.2):
            self.create_oval(cx - radius * scale, platform_y - 9 * scale,
                             cx + radius * scale, platform_y + 9 * scale,
                             outline=blend_hex(BG_PANEL, CYAN_DIM, 0.40),
                             width=1, tags="scene")
        self.create_line(cx, cy + radius, cx, platform_y,
                         fill=blend_hex(BG_PANEL, accent, 0.75), width=1, tags="scene")
        self.create_oval(cx - 3, platform_y - 3, cx + 3, platform_y + 3,
                         fill=accent, outline="", tags="scene")

        # Star field
        for index in range(28):
            x = ((index * 157 + 47) % 997) / 997 * w
            y = ((index * 293 + 113) % 991) / 991 * h
            if (x - cx) ** 2 + (y - cy) ** 2 < (radius * 1.2) ** 2:
                continue
            dot = 1 if index % 4 else 2
            color = AMBER if index % 9 == 0 else CYAN_DIM
            self.create_oval(x, y, x + dot, y + dot, fill=color, outline="", tags="scene")

        # Wordmark
        wordmark_y = platform_y + 54
        self.create_text(cx, wordmark_y, text="Z  E  R  O",
                         fill=blend_hex(TEXT_MID, TEXT_HI, 0.78),
                         font=("Segoe UI", 26), tags="scene")
        self.create_text(cx, wordmark_y + 38, text="R E A D Y   W H E N   Y O U   A R E .",
                         fill=TEXT_MID, font=("Segoe UI", 8), tags="scene")

        # Orbits
        self._build_orbits(cx, cy, radius, accent)
        self._draw_motion()

    def _build_orbits(self, cx, cy, radius, accent):
        for orb in self._orbits:
            if hasattr(orb, 'stop'):
                orb.stop(clear=True)
        self._orbits.clear()
        specs = (
            (radius * 1.32, 0.40, CYAN,   0.0, 1.0),
            (radius * 1.52, 0.60, AMBER,  2.0, 0.82),
            (radius * 1.72, 0.28, BLUE,   4.0, 0.62),
        )
        for rad, speed, color, offset, flatten in specs:
            orb = OrbitRing(self, cx, cy, rad, color=color,
                            speed=speed, size=5, offset_rad=offset, flatten=flatten)
            self._orbits.append(orb)
            orb.start()
        self._pulse = None

    def _draw_motion(self) -> None:
        if self._scene is None:
            return
        cx, cy, radius = self._scene
        self.delete("motion")
        if self._state == STATE_OFFLINE:
            speed = 0.10; accent = TEXT_DIM
        elif self._state == STATE_TOOL:
            speed = 0.80; accent = AMBER
        elif self._state == STATE_THINKING:
            speed = 0.62; accent = CYAN
        elif self._state == STATE_RESPONDING:
            speed = 0.50; accent = CYAN
        else:
            speed = 0.36; accent = CYAN

        phase = self._phase * speed
        for offset, color, flatten in (
            (0.0, accent, 0.30),
            (math.pi * 0.80, AMBER, 0.22),
            (math.pi * 0.34, BLUE, 0.15),
        ):
            points = []
            for step in range(48):
                angle = step * (2 * math.pi / 48) + phase + offset
                points.extend((
                    cx + radius * 1.48 * math.cos(angle),
                    cy + radius * flatten * math.sin(angle),
                ))
            self.create_line(*points, fill=blend_hex(BG_PANEL, color, 0.80),
                             width=1, smooth=True, tags="motion")
            ma = phase + offset
            mx = cx + radius * 1.48 * math.cos(ma)
            my = cy + radius * flatten * math.sin(ma)
            halo = 4 + (math.sin(self._phase * 2.4 + offset) + 1) * 1.3
            self.create_oval(mx - halo, my - halo, mx + halo, my + halo,
                             fill="", outline=blend_hex(BG_PANEL, color, 0.48),
                             width=1, tags="motion")
            self.create_oval(mx - 2.5, my - 2.5, mx + 2.5, my + 2.5,
                             fill=color, outline="", tags="motion")
        pulse = 1.05 + (math.sin(self._phase * 1.6) + 1) * 0.05
        self.create_oval(cx - radius * pulse, cy - radius * pulse,
                         cx + radius * pulse, cy + radius * pulse,
                         fill="", outline=blend_hex(BG_PANEL, accent, 0.42),
                         width=1, tags="motion")
        pulse2 = 2.4 + (math.sin(self._phase * 2.2) + 1) * 1.8
        self.create_oval(cx - pulse2, cy - pulse2, cx + pulse2, cy + pulse2,
                         fill=accent, outline="", tags="motion")

        # Embers drift out from a slowly rotating point on the core surface.
        if self._particles:
            emit_angle = self._phase * 1.7
            self._particles.set_emit_point(
                cx + math.cos(emit_angle) * radius * 0.92,
                cy + math.sin(emit_angle) * radius * 0.68,
            )


# ===========================================================================
# ZeroApp — gorgeous main window
# ===========================================================================
class ZeroApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"ZERO v{VERSION}")
        self.minsize(MIN_W, MIN_H)
        self.geometry("1440x860")
        configure_root(self)
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.bind("<Map>", self._on_map, add="+")
        self.bind("<Unmap>", self._on_unmap, add="+")

        # State
        self._current_view = "chat"
        self._view_mode = "landing"
        self._core_state = STATE_IDLE
        self._active_ai_msg = None
        self._streaming = False
        self._has_conversation = False
        self._sidebar_collapsed = False
        self._voice_active = False
        self._particle_system: Optional[ParticleSystem] = None

        self._build_layout()

        # Backend
        self._bridge = AgentBridge(tk_root=self)
        self._monitor = SystemMonitor(tk_root=self)
        self._monitor.subscribe(self._on_metrics)
        self._monitor.start()

        self._toasts = ToastManager(self)
        self._setup_hotkeys()

        self._warm_ai()
        self._ui_motion_phase = 0.0
        self._ui_motion_after_id = None
        self._start_ui_motion()
        self.after(1500, self._check_ollama_health)

    # ------------------------------------------------------------------
    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        # Sidebar
        self._nav_frame = tk.Frame(self, bg=BG_DEEP, width=SIDEBAR_WIDE)
        self._nav_frame.grid(row=0, column=0, sticky="ns")
        self._nav_frame.pack_propagate(False)
        self._build_sidebar()

        # Main
        self._main = tk.Frame(self, bg=BG_DEEP)
        self._main.grid(row=0, column=1, sticky="nsew")
        self._main.grid_rowconfigure(0, weight=1)
        self._main.grid_columnconfigure(0, weight=1)

        # Views container
        self._views_container = tk.Frame(self._main, bg=BG_PANEL)
        self._views_container.grid(row=0, column=0, sticky="nsew")
        self._views_container.grid_rowconfigure(0, weight=1)
        self._views_container.grid_columnconfigure(0, weight=1)

        self._views: Dict[str, tk.Frame] = {}
        self._build_landing_view()
        self._build_history_view()
        self._build_system_view()
        self._build_settings_view()
        self._build_about_view()

        # Status bar
        self._statusbar = tk.Frame(self._main, bg=BG_PANEL, height=36)
        self._statusbar.grid(row=1, column=0, sticky="ew")
        self._statusbar.grid_propagate(False)
        self._build_statusbar()

        # Command palette
        self._palette = CommandPalette(self, self._handle_palette_action)

        self._show_view("chat")

    def _build_titlebar(self):
        tk.Label(self._titlebar, text="Z  E  R  O", bg=BG_DEEP, fg=CYAN,
                 font=("Segoe UI", 12, "bold")).pack(side=tk.LEFT, padx=18, pady=10)
        tk.Label(self._titlebar, text=f"v{VERSION}  ·  Aurora",
                 bg=BG_DEEP, fg=TEXT_DIM, font=FONT_UI_TINY).pack(side=tk.LEFT, pady=10)
        controls = tk.Frame(self._titlebar, bg=BG_DEEP)
        controls.pack(side=tk.RIGHT, padx=12)
        for label, kind, cmd in (("−", "ghost", self.iconify),
                                 ("□", "ghost", self._toggle_max),
                                 ("×", "danger", self._on_close)):
            GlowButton(controls, text=label, kind=kind, width=34, height=30,
                       command=cmd, font=FONT_UI_TINY, glow=False).pack(side=tk.RIGHT, padx=2)

    def _toggle_max(self):
        try:
            self.state("zoomed" if self.state() != "zoomed" else "normal")
        except tk.TclError:
            pass

    def _build_sidebar(self):
        logo = tk.Frame(self._nav_frame, bg=BG_DEEP, height=160)
        logo.pack(fill=tk.X)
        logo.pack_propagate(False)
        emblem = tk.Canvas(logo, width=48, height=48, bg=BG_DEEP, highlightthickness=0)
        emblem.pack(pady=(24, 8))
        emblem.create_oval(4, 4, 44, 44, outline=CYAN_DIM, width=1)
        emblem.create_oval(10, 10, 38, 38, outline=CYAN, width=1)
        emblem.create_arc(6, 6, 42, 42, start=30, extent=115, style=tk.ARC,
                          outline=TEXT_HI, width=1)
        self._logo_title = tk.Label(logo, text="ZERO", bg=BG_DEEP, fg=TEXT_HI,
                                    font=("Segoe UI", 18, "bold"), anchor="center")
        self._logo_title.pack()
        self._logo_sub = tk.Label(logo, text="PERSONAL AI", bg=BG_DEEP, fg=TEXT_DIM,
                                  font=FONT_UI_TINY, anchor="center")
        self._logo_sub.pack(pady=(2, 0))
        tk.Frame(self._nav_frame, bg=BORDER, height=1).pack(fill=tk.X, pady=(12, 0))

        self._nav_buttons = {}
        for key, label in NAV_ITEMS:
            btn = tk.Frame(self._nav_frame, bg=BG_DEEP, height=54, cursor="hand2")
            btn.pack(fill=tk.X, padx=10, pady=2)
            btn.pack_propagate(False)
            rail = tk.Frame(btn, bg=BG_DEEP, width=3)
            rail.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
            icon = NavIcon(btn, icon=key, color=TEXT_MID, size=22)
            icon.pack(side=tk.LEFT, padx=(2, 10))
            lbl = tk.Label(btn, text=label, bg=BG_DEEP, fg=TEXT_MID,
                           font=FONT_NAV, anchor="w", cursor="hand2")
            lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
            for widget in (btn, icon, lbl):
                widget.bind("<Button-1>", lambda e, k=key: self._nav_select(k))
                widget.bind("<Enter>", lambda e, k=key: self._nav_hover(k, True))
                widget.bind("<Leave>", lambda e, k=key: self._nav_hover(k, False))
            self._nav_buttons[key] = {"btn": btn, "rail": rail, "icon": icon, "lbl": lbl}

        tk.Frame(self._nav_frame, bg=BG_DEEP).pack(expand=True)

        # Connection card
        self._conn_card = tk.Frame(self._nav_frame, bg=BG_CARD, padx=12, pady=10,
                                   highlightthickness=1, highlightbackground=BORDER)
        self._conn_card.pack(side=tk.BOTTOM, fill=tk.X, padx=10, pady=(0, 10))
        ct = tk.Frame(self._conn_card, bg=BG_CARD)
        ct.pack(fill=tk.X)
        dot = tk.Canvas(ct, width=10, height=10, bg=BG_CARD, highlightthickness=0)
        dot.pack(side=tk.LEFT, padx=(0, 6))
        dot.create_oval(2, 2, 8, 8, fill=TEXT_DIM, outline="")
        self._conn_dot = dot
        self._conn_var = tk.StringVar(value="CHECKING")
        tk.Label(ct, textvariable=self._conn_var, bg=BG_CARD, fg=TEXT_MID,
                 font=FONT_UI_SMALL, anchor="w").pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._conn_model = tk.StringVar(value="")
        tk.Label(self._conn_card, textvariable=self._conn_model, bg=BG_CARD, fg=TEXT_DIM,
                 font=FONT_UI_TINY, anchor="w").pack(fill=tk.X, padx=(16, 0), pady=(3, 0))

        self._toggle = tk.Label(self._nav_frame, text="≡", bg=BG_DEEP, fg=TEXT_DIM,
                                font=("Segoe UI", 13), pady=8, cursor="hand2")
        self._toggle.pack(side=tk.BOTTOM, fill=tk.X)
        self._toggle.bind("<Button-1>", lambda e: self._toggle_sidebar())

        self._set_active("new_chat")

    def _set_active(self, key):
        for k, d in self._nav_buttons.items():
            active = k == key
            bg = BG_CARD if active else BG_DEEP
            fg = CYAN if active else TEXT_MID
            d["btn"].configure(bg=bg)
            d["icon"].configure(bg=bg)
            d["icon"].set_color(fg)
            d["lbl"].configure(bg=bg, fg=TEXT_HI if active else TEXT_MID)
            d["rail"].configure(bg=CYAN if active else BG_DEEP)
            if active:
                d["rail"].configure(width=3)
                NumericTween(
                    d["rail"], 3, 7, 180,
                    lambda value, rail=d["rail"]: rail.configure(
                        width=max(3, int(value))
                    ),
                    easing="out_cubic",
                ).start()

    def _nav_hover(self, key, hovering):
        color = BG_CARD if hovering else BG_DEEP
        fg = CYAN_DIM if hovering else TEXT_MID
        d = self._nav_buttons[key]
        d["btn"].configure(bg=color)
        d["icon"].configure(bg=color)
        d["icon"].set_color(fg)
        d["lbl"].configure(bg=color)

    def _nav_select(self, key):
        if key == "new_chat":
            self._chat_pane.clear()
            context_manager.conversation.clear()
            self._has_conversation = False
        self._current_view = "chat" if key == "new_chat" else key
        self._set_active(key)
        self._show_view(self._current_view)

    def _toggle_sidebar(self):
        self._sidebar_collapsed = not self._sidebar_collapsed
        if self._sidebar_collapsed:
            self._nav_frame.configure(width=SIDEBAR_COLLAPSED)
            self._nav_frame.pack_propagate(False)
            for d in self._nav_buttons.values():
                d["lbl"].pack_forget()
            self._logo_title.pack_forget()
            self._logo_sub.pack_forget()
            self._conn_card.pack_forget()
        else:
            self._nav_frame.configure(width=SIDEBAR_WIDE)
            self._nav_frame.pack_propagate(False)
            for d in self._nav_buttons.values():
                d["lbl"].pack(side=tk.LEFT, fill=tk.X, expand=True)
            self._logo_title.pack()
            self._logo_sub.pack(pady=(2, 0))
            self._conn_card.pack(side=tk.BOTTOM, fill=tk.X, padx=10,
                                 pady=(0, 10), before=self._toggle)

    def _build_statusbar(self):
        status_left_host = tk.Frame(self._statusbar, bg=BG_PANEL)
        status_left_host.pack(side=tk.LEFT)
        self._status_dot = tk.Canvas(
            status_left_host, width=8, height=8, bg=BG_PANEL,
            highlightthickness=0,
        )
        self._status_dot.pack(side=tk.LEFT, padx=(18, 7), pady=0)
        self._status_dot.create_oval(1, 1, 7, 7, fill=TEXT_DIM, outline="")
        self._status_left = tk.Label(status_left_host, text="Ready", bg=BG_PANEL,
                                     fg=TEXT_DIM, font=FONT_UI_SMALL, anchor="w")
        self._status_left.pack(side=tk.LEFT)
        self._status_right = tk.Label(self._statusbar, text=f"ZERO v{VERSION}",
                                      bg=BG_PANEL, fg=TEXT_DIM, font=FONT_UI_TINY,
                                      padx=18, anchor="e")
        self._status_right.pack(side=tk.RIGHT)

    def set_status(self, text, colour=TEXT_DIM):
        self._status_left.configure(text=text, fg=colour)
        if hasattr(self, "_status_dot"):
            self._status_dot.delete("all")
            self._status_dot.create_oval(1, 1, 7, 7, fill=colour, outline="")

    def _start_ui_motion(self):
        if reduced_motion() or self._ui_motion_after_id is not None:
            return
        self._tick_ui_motion()

    def _tick_ui_motion(self):
        self._ui_motion_after_id = None
        if not self.winfo_exists():
            return
        self._ui_motion_phase += 0.055
        phase = self._ui_motion_phase
        breath = 0.5 + 0.5 * math.sin(phase)
        accent = blend_hex(BORDER, CYAN, breath * 0.72)

        if hasattr(self, "_landing_prompt_shell"):
            try:
                if self._landing_prompt_shell.winfo_viewable():
                    self._landing_prompt_shell.configure(
                        highlightbackground=accent,
                        highlightcolor=blend_hex(CYAN, BLUE, breath),
                    )
            except tk.TclError:
                pass

        if hasattr(self, "_landing_stage"):
            try:
                if self._landing_stage.winfo_viewable():
                    self._landing_stage.configure(
                        highlightbackground=blend_hex(
                            BORDER, CYAN_DIM, 0.18 + breath * 0.38
                        )
                    )
            except tk.TclError:
                pass

        if hasattr(self, "_hero_title"):
            try:
                if self._hero_title.winfo_viewable():
                    self._hero_title.configure(
                        fg=blend_hex(TEXT_HI, "#DDE8FF", 0.35 + breath * 0.65)
                    )
            except tk.TclError:
                pass

        if hasattr(self, "_status_dot"):
            try:
                colour = self._status_left.cget("fg")
                size = 2 + int(breath * 2)
                cx = 4
                self._status_dot.delete("all")
                if breath > 0.48:
                    halo = 2 + int(breath * 3)
                    self._status_dot.create_oval(
                        cx - halo, cx - halo, cx + halo, cx + halo,
                        fill="", outline=blend_hex(BG_PANEL, colour, 0.30),
                        width=1,
                    )
                self._status_dot.create_oval(
                    cx - size, cx - size, cx + size, cx + size,
                    fill=colour, outline="",
                )
            except tk.TclError:
                pass

        self._ui_motion_after_id = self.after(50, self._tick_ui_motion)

    def _stop_ui_motion(self):
        if self._ui_motion_after_id is not None:
            try:
                self.after_cancel(self._ui_motion_after_id)
            except tk.TclError:
                pass
            self._ui_motion_after_id = None

    # ------------------------------------------------------------------
    # Views
    # ------------------------------------------------------------------
    def _show_view(self, key):
        for k, v in self._views.items():
            v.grid_forget()
        view = self._views.get(key)
        if not view:
            return
        view.grid(row=0, column=0, sticky="nsew")
        self._animate_view_enter(view)
        if key == "chat":
            if not hasattr(self, "_conv_pane"):
                self._conv_pane = self._build_conversation_pane(view)
                self._conv_pane.grid(row=0, column=0, sticky="nsew")
                view.grid_rowconfigure(0, weight=1)
                view.grid_columnconfigure(0, weight=1)
            if self._has_conversation:
                self._show_conversation()
            else:
                self._show_landing()
        else:
            self._core.stop()
            if hasattr(self, "_activity_pulse"):
                self._activity_pulse.set_visible(False)

    def _build_landing_view(self):
        view = tk.Frame(self._views_container, bg=BG_DEEP)
        view.grid_rowconfigure(0, weight=1)
        view.grid_columnconfigure(0, weight=1)

        body = tk.Frame(view, bg=BG_PANEL)
        body.grid(row=0, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        hero = tk.Frame(body, bg=BG_PANEL)
        hero.grid(row=0, column=0, sticky="nsew")
        hero.grid_rowconfigure(1, weight=1)
        hero.grid_columnconfigure(0, weight=1)

        hdr = tk.Frame(hero, bg=BG_PANEL, height=46)
        hdr.grid(row=0, column=0, columnspan=2, sticky="ew", padx=38)
        hdr.grid_propagate(False)
        tk.Label(hdr, text="ZERO  /  WORKSPACE", bg=BG_PANEL,
                 fg=CYAN, font=FONT_LABEL).pack(side=tk.LEFT, anchor="center")
        rdy = tk.Frame(hdr, bg=BG_PANEL)
        rdy.pack(side=tk.RIGHT, anchor="center")
        rdot = tk.Canvas(rdy, width=10, height=10, bg=BG_PANEL, highlightthickness=0)
        rdot.pack(side=tk.LEFT, padx=(0, 6))
        rdot.create_oval(2, 2, 8, 8, fill=OK, outline="")
        tk.Label(rdy, text="ONLINE", bg=BG_PANEL, fg=TEXT_DIM,
                 font=FONT_LABEL).pack(side=tk.RIGHT, anchor="center")

        intro = tk.Frame(hero, bg=BG_PANEL)
        intro.grid(row=1, column=0, sticky="nsew", padx=(56, 18), pady=(20, 22))
        intro.grid_columnconfigure(0, weight=1)
        self._hero_title = tk.Label(intro, text="Good to see you.",
                                    bg=BG_PANEL, fg=TEXT_HI, font=FONT_TITLE,
                                    justify=tk.LEFT, anchor="w")
        self._hero_title.grid(row=0, column=0, sticky="w", pady=(12, 0))
        tk.Label(intro, text="What would you like to work on?",
                 bg=BG_PANEL, fg=TEXT_MID, font=FONT_SUBTITLE, justify=tk.LEFT, anchor="w"
        ).grid(row=1, column=0, sticky="w", pady=(8, 18))

        prompt_shell = tk.Frame(intro, bg=BG_INPUT, padx=7, pady=7,
                                highlightthickness=1, highlightbackground=BORDER,
                                highlightcolor=BORDER_HI)
        self._landing_prompt_shell = prompt_shell
        prompt_shell.grid(row=2, column=0, sticky="ew", pady=(0, 18))
        intro.grid_columnconfigure(0, weight=1)
        landing_text = tk.Text(prompt_shell, height=2, bg=BG_INPUT, fg=TEXT_HI,
                               insertbackground=CYAN, relief=tk.FLAT, bd=0,
                               padx=10, pady=8, font=FONT_UI, wrap=tk.WORD,
                               highlightthickness=0)
        landing_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        landing_placeholder = tk.Label(
            landing_text, text="Ask ZERO to find, create, research, or automate…",
            bg=BG_INPUT, fg=TEXT_DIM, font=FONT_UI, cursor="xterm",
        )

        def update_landing_placeholder(_event=None):
            if landing_text.get("1.0", "end-1c"):
                landing_placeholder.place_forget()
            else:
                landing_placeholder.place(x=12, y=10)

        landing_placeholder.bind("<Button-1>", lambda _e: landing_text.focus_set())
        landing_text.bind("<KeyRelease>", update_landing_placeholder)
        landing_text.bind("<FocusIn>", lambda _e: prompt_shell.configure(
            highlightbackground=BORDER_HI
        ))
        landing_text.bind("<FocusOut>", lambda _e: (
            prompt_shell.configure(highlightbackground=BORDER),
            update_landing_placeholder(),
        ))
        update_landing_placeholder()
        def submit_landing(_event=None):
            text = landing_text.get("1.0", tk.END).strip()
            if text:
                self._start_conversation()
                self._composer.clear()
                self._on_user_send(text)
            return "break"

        landing_send = GlowButton(
            prompt_shell, text="Send", kind="primary",
            width=82, height=38, font=FONT_UI_BOLD, glow=True,
            command=submit_landing,
        )
        landing_send.pack(side=tk.RIGHT, padx=(6, 0))
        landing_text.bind("<Return>", submit_landing)
        landing_text.bind("<Shift-Return>", lambda _event: None)

        chips = tk.Frame(intro, bg=BG_PANEL)
        chips.grid(row=3, column=0, sticky="w", pady=(24, 0))
        for lab in ("FILE SEARCH", "WEB RESEARCH", "LIVE SYSTEM"):
            tk.Label(chips, text=lab, bg=BG_CARD, fg=TEXT_MID, font=FONT_LABEL,
                     padx=11, pady=7, highlightthickness=1,
                     highlightbackground=BORDER).pack(side=tk.LEFT, padx=(0, 9))

        stage = tk.Frame(hero, bg=BG_PANEL,
                         highlightthickness=1, highlightbackground=BORDER)
        self._landing_stage = stage
        stage.grid(row=1, column=1, sticky="nsew", padx=(0, 38), pady=(14, 18))
        hero.grid_columnconfigure(1, weight=1, uniform="hero")
        hero.grid_columnconfigure(0, weight=1, uniform="hero")
        self._core = AnimatedCore(stage, width=480, height=440)
        self._core.pack(fill=tk.BOTH, expand=True)

        shelf = tk.Frame(hero, bg=BG_DEEP, padx=20, pady=14)
        self._landing_shelf = shelf
        shelf.grid(row=2, column=0, columnspan=2, sticky="ew", padx=36, pady=(0, 18))
        shelf.grid_columnconfigure(0, weight=1)
        shelf.grid_columnconfigure(1, weight=0)

        acts = tk.Frame(shelf, bg=BG_DEEP)
        acts.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        acts.grid_columnconfigure(0, weight=1)
        tk.Label(acts, text="Jump in", bg=BG_DEEP, fg=TEXT_HI,
                 font=FONT_DISPLAY_S).grid(row=0, column=0, sticky="w", pady=(0, 8))
        specs = (
            ("file", CYAN, "Find a file", "Search this PC",
             "Find my recent documents", None),
            ("web", BLUE, "Explore an idea", "Research the web",
             "Search today's most important technology news", None),
            ("system", AMBER, "Check your system", "Live performance",
             "", lambda: self._nav_select("system")),
        )
        grid_row = 0
        for idx, (kind, color, title, detail, prompt, action) in enumerate(specs):
            row = self._action_row(acts, kind, color, title, detail, prompt, action)
            row.grid(row=grid_row, column=0, sticky="ew", pady=3)
            grid_row += 1
            if idx < len(specs) - 1:
                tk.Frame(acts, bg=BORDER, height=1).grid(
                    row=grid_row, column=0, sticky="ew", padx=(48, 0))
                grid_row += 1

        gpanel = tk.Frame(shelf, bg=BG_CARD, padx=14, pady=14,
                          highlightthickness=1, highlightbackground=BORDER_HI)
        gpanel.grid(row=0, column=1, sticky="ns")
        self._sys_land = self._mini_sys_panel(gpanel, width=230)
        self._sys_land.pack(fill=tk.BOTH, expand=True)

        self._views["chat"] = view

    def _action_row(self, parent, kind, color, title, detail, prompt, action):
        row = tk.Frame(parent, bg=BG_DEEP, height=42, cursor="hand2",
                       highlightthickness=1, highlightbackground=BORDER)
        row.pack_propagate(False)
        ic = tk.Canvas(row, width=22, height=22, bg=BG_DEEP, highlightthickness=0)
        ic.pack(side=tk.LEFT, padx=(12, 12))
        if kind == "file":
            ic.create_rectangle(5, 4, 17, 18, outline=color, width=1.5)
            ic.create_line(8, 8, 14, 8, fill=color, width=1.5)
            ic.create_line(8, 12, 13, 12, fill=color, width=1.5)
        elif kind == "web":
            ic.create_oval(5, 4, 17, 18, outline=color, width=1.5)
            ic.create_line(6, 9, 16, 9, fill=color, width=1.5)
            ic.create_line(6, 15, 16, 15, fill=color, width=1.5)
        else:
            ic.create_rectangle(5, 5, 17, 17, outline=color, width=1.5)
            ic.create_line(9, 19, 13, 19, fill=color, width=1.5)
            ic.create_line(11, 15, 11, 19, fill=color, width=1.5)
        tk.Label(row, text=title, bg=BG_DEEP, fg=TEXT_HI,
                 font=FONT_UI_BOLD, anchor="w").pack(side=tk.LEFT)
        tk.Label(row, text=detail, bg=BG_DEEP, fg=TEXT_DIM,
                 font=FONT_UI_SMALL, anchor="e").pack(side=tk.RIGHT, padx=12)

        def activate(_e=None):
            if action:
                action()
            else:
                self._set_suggestion(prompt)
            return "break"

        def hover(_e=None):
            row.configure(bg=BG_CARD, highlightbackground=CYAN_DIM)
            for ch in row.winfo_children():
                try:
                    ch.configure(bg=BG_CARD)
                except tk.TclError:
                    pass

        def leave(_e=None):
            row.configure(bg=BG_DEEP, highlightbackground=BORDER)
            for ch in row.winfo_children():
                try:
                    ch.configure(bg=BG_DEEP)
                except tk.TclError:
                    pass

        for wdg in (row, ic, *row.winfo_children()):
            wdg.bind("<Button-1>", activate)
            wdg.bind("<Enter>", hover)
            wdg.bind("<Leave>", leave)
        row.bind("<Return>", activate)
        row.bind("<space>", activate)
        return row

    def _set_suggestion(self, prompt):
        self._start_conversation()
        self._composer.set_text(prompt)
        self._composer._text.focus_set()

    def _start_conversation(self):
        self._has_conversation = True
        self._show_conversation()
        if hasattr(self, "_nav_buttons"):
            self._set_active("chat")
        self._composer._text.focus_set()

    def _animate_view_enter(self, view):
        if reduced_motion():
            return
        try:
            line = tk.Canvas(view, height=2, bg=BG_PANEL,
                             highlightthickness=0)
            line.place(relx=0, rely=0, relwidth=0.0)
            line.configure(bg=CYAN)

            def reveal(t):
                try:
                    line.place(relx=0, rely=0, relwidth=min(1.0, t))
                    line.configure(bg=gradient_at(AURORA_2, t))
                except tk.TclError:
                    pass

            Animator(view, duration_ms=520, on_frame=reveal,
                     on_complete=lambda: line.destroy(),
                     easing="out_cubic").start()
        except tk.TclError:
            pass

    def _animate_landing_enter(self):
        if reduced_motion():
            return
        surfaces = []
        for name in ("_hero_title", "_landing_prompt_shell",
                     "_landing_stage", "_landing_shelf"):
            surface = getattr(self, name, None)
            if surface is not None:
                surfaces.append(surface)
        if not surfaces:
            return

        for index, surface in enumerate(surfaces):
            try:
                original = surface.cget("highlightbackground")
            except tk.TclError:
                original = BORDER

            def pulse(s=surface, orig=original, base=index):
                def frame(t):
                    try:
                        s.configure(highlightbackground=blend_hex(
                            orig, CYAN if base % 2 == 0 else BLUE, t
                        ))
                    except tk.TclError:
                        pass
                Animator(s, duration_ms=420, on_frame=frame,
                         on_complete=lambda s=s, orig=orig: self.after(
                             160, lambda: s.configure(
                                 highlightbackground=orig
                             ) if s.winfo_exists() else None
                         ),
                         easing="out_cubic").start()

            self.after(index * 90, pulse)

    def _show_landing(self):
        self._view_mode = "landing"
        if hasattr(self, "_conv_pane"):
            self._conv_pane.grid_remove()
        self._core.set_state(self._core_state)
        if self.winfo_viewable():
            self._core.start()
        self._animate_landing_enter()
        if hasattr(self, "_activity_pulse"):
            self._activity_pulse.set_visible(False)

    def _show_conversation(self):
        self._view_mode = "conversation"
        if hasattr(self, "_conv_pane"):
            self._conv_pane.grid(row=0, column=0, sticky="nsew")
        self._core.stop()
        if hasattr(self, "_activity_pulse"):
            self._activity_pulse.set_visible(self.winfo_viewable())

    def _build_conversation_pane(self, parent_view):
        frame = tk.Frame(parent_view, bg=BG_PANEL)
        frame.grid_rowconfigure(1, weight=1)
        frame.grid_columnconfigure(0, weight=1)
        heading = tk.Frame(frame, bg=BG_PANEL, height=54)
        heading.grid(row=0, column=0, sticky="ew")
        heading.pack_propagate(False)
        NavIcon(heading, icon="chat", color=CYAN, size=20, bg=BG_PANEL).pack(
            side=tk.LEFT, padx=(18, 8))
        tc = tk.Frame(heading, bg=BG_PANEL)
        tc.pack(side=tk.LEFT, pady=10)
        tk.Label(tc, text="ZERO", bg=BG_PANEL, fg=TEXT_HI, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(tc, text="CONVERSATION", bg=BG_PANEL, fg=TEXT_DIM,
                 font=FONT_UI_TINY).pack(anchor="w")
        self._conv_state_var = tk.StringVar(value="READY")
        tk.Label(heading, textvariable=self._conv_state_var, bg=BG_PANEL,
                 fg=TEXT_DIM, font=FONT_UI_SMALL, padx=22).pack(side=tk.RIGHT)
        self._activity_pulse = ActivityPulse(heading, size=20, bg=BG_PANEL)
        self._activity_pulse.pack(side=tk.RIGHT, padx=(0, 12))

        self._chat_pane = ChatPane(frame)
        self._chat_pane.grid(row=1, column=0, sticky="nsew", padx=(18, 12))

        self._composer = ComposerBar(
            frame, on_send=self._on_user_send, on_voice=self._on_voice_toggle,
        )
        self._composer.grid(row=2, column=0, sticky="ew")
        return frame

    def _mini_sys_panel(self, parent, width=230):
        panel = tk.Frame(parent, bg=BG_CARD, highlightthickness=1,
                         highlightbackground=BORDER_HI)
        tk.Label(panel, text="SYSTEM", bg=BG_CARD, fg=TEXT_MID,
                 font=FONT_LABEL, anchor="w").pack(fill=tk.X, padx=12, pady=(10, 8))
        self._land_metrics = {}
        for key, label, c in (("cpu", "CPU", OK), ("ram", "RAM", CYAN),
                              ("battery", "BATTERY", AMBER)):
            row = tk.Frame(panel, bg=BG_CARD)
            row.pack(fill=tk.X, padx=12, pady=3)
            tk.Label(row, text=label, bg=BG_CARD, fg=TEXT_DIM,
                     font=FONT_UI_SMALL, anchor="w").pack(side=tk.LEFT)
            var = tk.StringVar(value="—")
            tk.Label(row, textvariable=var, bg=BG_CARD, fg=c,
                     font=FONT_UI_SMALL, anchor="e").pack(side=tk.RIGHT)
            self._land_metrics[key] = var
        return panel

    def _build_history_view(self):
        view = tk.Frame(self._views_container, bg=BG_PANEL)
        header = tk.Frame(view, bg=BG_PANEL)
        header.pack(fill=tk.X, padx=34, pady=(26, 14))
        tk.Label(header, text="CONVERSATION LIBRARY", bg=BG_PANEL, fg=CYAN_DIM,
                 font=FONT_LABEL).pack(anchor="w")
        tk.Label(header, text="History", bg=BG_PANEL, fg=TEXT_HI,
                 font=FONT_DISPLAY).pack(anchor="w", pady=(2, 0))
        tk.Label(header, text="Your locally persisted conversations, searchable.",
                 bg=BG_PANEL, fg=TEXT_DIM, font=FONT_UI).pack(anchor="w", pady=(4, 0))
        content = tk.Frame(view, bg=BG_PANEL)
        content.pack(fill=tk.BOTH, expand=True, padx=34, pady=22)
        card = tk.Frame(content, bg=BG_CARD,
                        highlightthickness=1, highlightbackground=BORDER)
        card.pack(fill=tk.BOTH, expand=True)
        tk.Label(card, text="No saved conversations yet.",
                 bg=BG_CARD, fg=TEXT_MID, font=FONT_UI, padx=22, pady=22).pack()
        self._views["history"] = view

    def _build_system_view(self):
        view = tk.Frame(self._views_container, bg=BG_PANEL)
        header = tk.Frame(view, bg=BG_PANEL)
        header.pack(fill=tk.X, padx=34, pady=(26, 14))
        tk.Label(header, text="INTELLIGENCE MONITOR", bg=BG_PANEL, fg=CYAN_DIM,
                 font=FONT_LABEL).pack(anchor="w")
        tk.Label(header, text="System", bg=BG_PANEL, fg=TEXT_HI,
                 font=FONT_DISPLAY).pack(anchor="w", pady=(2, 0))
        content = tk.Frame(view, bg=BG_PANEL)
        content.pack(fill=tk.BOTH, expand=True, padx=30, pady=22)
        for c in range(3):
            content.grid_columnconfigure(c, weight=1, uniform="sys")
        keys = ("cpu", "ram", "battery")
        titles = ("PROCESSOR", "MEMORY", "BATTERY")
        for i, (key, title) in enumerate(zip(keys, titles)):
            card = tk.Frame(content, bg=BG_CARD, padx=18, pady=18,
                            highlightthickness=1, highlightbackground=BORDER)
            card.grid(row=0, column=i, sticky="nsew", padx=8)
            tk.Label(card, text=title, bg=BG_CARD, fg=TEXT_MID,
                     font=FONT_LABEL, anchor="w").pack(fill=tk.X)
            val = tk.StringVar(value="—")
            tk.Label(card, textvariable=val, bg=BG_CARD, fg=TEXT_HI,
                     font=("Segoe UI", 32, "bold"), anchor="w").pack(fill=tk.X, pady=(10, 2))
            det = tk.StringVar(value="Waiting for telemetry")
            tk.Label(card, textvariable=det, bg=BG_CARD, fg=TEXT_DIM,
                     font=FONT_UI_SMALL, anchor="w").pack(fill=tk.X, pady=(0, 12))
            bar = tk.Canvas(card, height=6, bg="#0B0F1A", highlightthickness=0, bd=0)
            bar.pack(fill=tk.X)
            fill = bar.create_rectangle(0, 0, 0, 6, fill=CYAN, outline="")
            setattr(self, f"_sys_{key}_val", val)
            setattr(self, f"_sys_{key}_det", det)
            setattr(self, f"_sys_{key}_bar", bar)
            setattr(self, f"_sys_{key}_fill", fill)
            setattr(self, f"_sys_{key}_pct", None)
        sig = tk.Frame(content, bg=BG_PANEL)
        sig.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(18, 0))
        for c in range(3):
            sig.grid_columnconfigure(c, weight=1, uniform="sig")
        for col, (key, title) in enumerate((
            ("network", "NETWORK"), ("ollama", "OLLAMA"), ("model", "MODEL"),
        )):
            card = tk.Frame(sig, bg=BG_CARD, padx=16, pady=16,
                            highlightthickness=1, highlightbackground=BORDER)
            card.grid(row=0, column=col, sticky="nsew", padx=8)
            tk.Label(card, text=title, bg=BG_CARD, fg=TEXT_MID,
                     font=FONT_LABEL, anchor="w").pack(fill=tk.X)
            val = tk.StringVar(value="—")
            tk.Label(card, textvariable=val, bg=BG_CARD, fg=TEXT_HI,
                     font=FONT_UI_BOLD, anchor="w").pack(fill=tk.X, pady=(8, 2))
            det = tk.StringVar(value="Waiting")
            tk.Label(card, textvariable=det, bg=BG_CARD, fg=TEXT_DIM,
                     font=FONT_UI_TINY, anchor="w").pack(fill=tk.X)
            setattr(self, f"_sig_{key}_val", val)
            setattr(self, f"_sig_{key}_det", det)
        self._views["system"] = view

    def _build_settings_view(self):
        view = tk.Frame(self._views_container, bg=BG_PANEL)
        header = tk.Frame(view, bg=BG_PANEL)
        header.pack(fill=tk.X, padx=34, pady=(26, 14))
        tk.Label(header, text="ZERO CONTROL CENTRE", bg=BG_PANEL, fg=CYAN_DIM,
                 font=FONT_LABEL).pack(anchor="w")
        tk.Label(header, text="Settings", bg=BG_PANEL, fg=TEXT_HI,
                 font=FONT_DISPLAY).pack(anchor="w", pady=(2, 0))
        grid = tk.Frame(view, bg=BG_PANEL)
        grid.pack(fill=tk.BOTH, expand=True, padx=30, pady=22)
        grid.grid_columnconfigure(0, weight=1, uniform="set")
        grid.grid_columnconfigure(1, weight=1, uniform="set")
        provider = str(config.get("ai.provider", "none")).upper()
        host = str(config.get("ai.ollama_host", "Not configured"))
        self._section(grid, "AI PROVIDER", 0, 0, (
            ("Provider", provider if provider != "NONE" else "Not configured"),
            ("Ollama host", host),
            ("Model", str(config.get("ai.model", "")) or "Not configured"),
        ))
        self._section(grid, "PERFORMANCE", 0, 1, (
            ("Context window", f"{config.get('ai.num_ctx', 2048)} tokens"),
            ("Response limit", f"{config.get('ai.max_tokens', 512)} tokens"),
            ("Streaming", "Enabled" if config.get("ai.stream", True) else "Disabled"),
            ("Preload model", "Enabled" if config.get("ai.preload_model", True) else "Disabled"),
        ))
        self._section(grid, "APPLICATION", 1, 0, (
            ("Theme", "Neon Void"),
            ("Motion", "Reduced" if reduced_motion() else "Standard"),
            ("Focus shortcut", "Ctrl+Space"),
            ("Command palette", "Ctrl+K"),
        ))
        self._section(grid, "VERSION", 1, 1, (
            ("App", f"ZERO v{VERSION}"),
            ("Interface", "Python · Tkinter"),
            ("Platform", "Windows"),
        ))
        notice = tk.Frame(view, bg=BG_CARD, padx=14, pady=10,
                          highlightthickness=1, highlightbackground=BORDER)
        notice.pack(fill=tk.X, padx=34, pady=(0, 22))
        tk.Label(notice, text="Edit config.json and restart ZERO to apply changes.",
                 bg=BG_CARD, fg=TEXT_DIM, font=FONT_UI_TINY,
                 anchor="w", justify=tk.LEFT).pack(fill=tk.X)
        self._views["settings"] = view

    def _section(self, parent, title, row, column, items):
        card = tk.Frame(parent, bg=BG_CARD, padx=15, pady=12,
                        highlightthickness=1, highlightbackground=BORDER)
        card.grid(row=row, column=column, sticky="nsew", padx=7, pady=7)
        tk.Label(card, text=title, bg=BG_CARD, fg=CYAN_DIM,
                 font=FONT_LABEL, anchor="w").pack(fill=tk.X, pady=(0, 8))
        for label, value in items:
            line = tk.Frame(card, bg=BG_CARD)
            line.pack(fill=tk.X, pady=2)
            tk.Label(line, text=label, bg=BG_CARD, fg=TEXT_DIM,
                     font=FONT_UI_TINY, anchor="w").pack(side=tk.LEFT)
            tk.Label(line, text=str(value), bg=BG_CARD, fg=TEXT_HI,
                     font=FONT_UI, anchor="e", justify=tk.RIGHT,
                     wraplength=240).pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(8, 0))

    def _build_about_view(self):
        view = tk.Frame(self._views_container, bg=BG_PANEL)
        content = tk.Frame(view, bg=BG_PANEL)
        content.pack(fill=tk.BOTH, expand=True, padx=34, pady=26)
        content.grid_columnconfigure(0, weight=1)
        mark = tk.Canvas(content, width=80, height=80, bg=BG_PANEL, highlightthickness=0)
        mark.pack(pady=(0, 12))
        mark.create_oval(6, 6, 74, 74, outline=CYAN_DIM, width=1)
        mark.create_oval(15, 15, 65, 65, outline=CYAN, width=1)
        mark.create_oval(33, 33, 47, 47, fill=CYAN, outline="")
        tk.Label(content, text="Z  E  R  O", bg=BG_PANEL, fg=TEXT_HI,
                 font=FONT_TITLE).pack()
        tk.Label(content, text=f"PERSONAL INTELLIGENCE  ·  v{VERSION}",
                 bg=BG_PANEL, fg=CYAN_DIM, font=FONT_LABEL).pack(pady=(4, 12))
        tk.Label(content,
                 text="A local-first Windows AI assistant for conversation, "
                      "research and everyday tasks.",
                 bg=BG_PANEL, fg=TEXT_MID, font=FONT_SUBTITLE, justify=tk.CENTER,
                 wraplength=620).pack(pady=(0, 24))
        self._views["about"] = view

    # ------------------------------------------------------------------
    # Message handling
    # ------------------------------------------------------------------
    def _reset_to_idle(self, status_text="Ready", status_color=TEXT_DIM):
        self._set_state(STATE_IDLE)
        self._composer.set_busy(False)
        self.set_status(status_text, status_color)
        self._active_ai_msg = None
        self._streaming = False

    def _on_user_send(self, text):
        self._has_conversation = True
        self._show_conversation()
        self._nav_select("chat")
        self._chat_pane.add_message("user", text)
        self._set_state(STATE_THINKING)
        self._composer.set_busy(True)
        self.set_status("Thinking…", CYAN)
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
                self._chat_pane.add_message("error", "Another request is still running.")
                self._reset_to_idle()
        except Exception as exc:
            logger.exception("GUI: failed to submit request.")
            self._chat_pane.add_message("error", f"Submission error: {exc}")
            self._reset_to_idle(status_text="Error", status_color=ERROR)

    def _on_agent_status(self, msg):
        self.set_status(msg, CYAN_DIM)
        low = msg.lower()
        if "tool" in low or "running" in low:
            self._set_state(STATE_TOOL)
        elif "think" in low or "generating" in low:
            self._set_state(STATE_THINKING)

    def _on_agent_token(self, token):
        if not self._streaming:
            self._streaming = True
            self._set_state(STATE_RESPONDING)
        if self._active_ai_msg:
            self._active_ai_msg.append(token)

    def _on_agent_complete(self, response):
        status_text = "Ready"
        status_color = TEXT_DIM
        try:
            from core.agent import AgentResponse
            msg = getattr(response, "message", "") or ""
            special = getattr(response, "special", "")
            if special == "help":
                import io
                from commands import help_command
                buf = io.StringIO()
                old = sys.stdout
                sys.stdout = buf
                try:
                    help_command()
                finally:
                    sys.stdout = old
                msg = buf.getvalue() or "Type a command or ask me anything."
            elif special == "about":
                msg = f"ZERO v{VERSION} — AI Desktop Assistant\nModel: {config.get('ai.model', '')}"
            elif special == "confirm":
                msg = (f"{msg}\n\n[GUI safety confirmation]\n"
                       "Type 'yes' or 'no' in chat to proceed or cancel.")
            elif special == "clear":
                self._chat_pane.clear()
                self._has_conversation = False
                self._show_landing()
                status_text = "Conversation cleared."
                return
            elif special == "legacy":
                import io
                from executor import execute_command
                buf = io.StringIO()
                old = sys.stdout
                sys.stdout = buf
                try:
                    execute_command(getattr(response, "data", None))
                finally:
                    sys.stdout = old
                msg = buf.getvalue().strip() or msg

            if self._active_ai_msg:
                existing = self._active_ai_msg.get_text()
                if not existing and msg:
                    self._active_ai_msg.set_text(msg)
                elif not existing and not msg:
                    self._chat_pane.remove_message(self._active_ai_msg)
                elif msg and existing and msg.strip() != existing.strip():
                    self._active_ai_msg.set_text(msg)
                if self._active_ai_msg in self._chat_pane.get_all():
                    self._active_ai_msg.set_sources(
                        getattr(response, "sources", []),
                        expand=getattr(response, "sources_requested", False),
                    )
            else:
                if msg:
                    self._chat_pane.add_message(
                        "assistant", msg,
                        sources=getattr(response, "sources", []),
                        sources_requested=getattr(response, "sources_requested", False),
                    )
        except Exception as exc:
            logger.exception("GUI: error rendering response.")
            if self._active_ai_msg:
                self._active_ai_msg.append(f"\n[Render error: {exc}]")
            else:
                self._chat_pane.add_message("error", f"Rendering error: {exc}")
            status_text = "Error"
            status_color = ERROR
        finally:
            self._reset_to_idle(status_text=status_text, status_color=status_color)

    def _on_agent_error(self, err):
        try:
            if self._active_ai_msg:
                self._active_ai_msg.set_text(f"[Error] {err}")
            else:
                self._chat_pane.add_message("error", err)
        except Exception:
            logger.exception("GUI: error displaying agent error.")
        finally:
            self._reset_to_idle(status_text="Error", status_color=ERROR)

    # ------------------------------------------------------------------
    def _set_state(self, state):
        self._core_state = state
        self._core.set_state(state)
        if hasattr(self, "_activity_pulse"):
            self._activity_pulse.set_state(state)
        label, color = STATE_LABELS.get(state, ("READY", TEXT_DIM))
        self._conv_state_var.set(label)
        if state != STATE_IDLE:
            self.set_status(label.title(), color)
        else:
            self.set_status("Ready", TEXT_DIM)

    # ------------------------------------------------------------------
    def _on_metrics(self, m):
        for key in ("cpu", "ram", "battery"):
            pct_key = f"{key}_percent" if key != "battery" else "battery_percent"
            val = m.get(pct_key)
            pct = None if val is None else max(0.0, min(100.0, float(val)))
            var = getattr(self, f"_sys_{key}_val", None)
            det = getattr(self, f"_sys_{key}_det", None)
            bar = getattr(self, f"_sys_{key}_bar", None)
            fill = getattr(self, f"_sys_{key}_fill", None)
            if var is None:
                continue
            if pct is None:
                var.set("—")
                det.set("Unavailable")
                if bar and fill:
                    bar.coords(fill, 0, 0, 0, 6)
                    bar.itemconfigure(fill, fill=TEXT_DIM)
            else:
                var.set(f"{pct:.0f}%")
                if key == "cpu":
                    det.set("Processor load")
                    color = OK if pct < 70 else (WARN if pct < 90 else ERROR)
                elif key == "ram":
                    used = m.get("ram_used_gb"); total = m.get("ram_total_gb")
                    if used is not None and total is not None:
                        det.set(f"{float(used):.1f} GB used · {max(0.0, float(total) - float(used)):.1f} GB available")
                    else:
                        det.set("Memory telemetry")
                    color = OK if pct < 75 else (WARN if pct < 90 else ERROR)
                else:
                    charging = m.get("battery_charging")
                    det.set("Charging" if charging is True else
                            ("On battery" if charging is False else "Power status"))
                    color = OK if charging else (OK if pct > 20 else (WARN if pct > 10 else ERROR))
                if bar and fill:
                    bw = bar.winfo_width()
                    bar.coords(fill, 0, 0, max(0, bw) * pct / 100, 6)
                    bar.itemconfigure(fill, fill=color)

            # Landing panel
            lm = getattr(self, "_land_metrics", {})
            if key in lm:
                lm[key].set(f"{pct:.0f}%" if pct is not None else "—")

        net = m.get("network_connected")
        if net is True:
            self._sig_network_val.set("ONLINE")
            self._sig_network_det.set("Interface active")
        elif net is False:
            self._sig_network_val.set("OFFLINE")
            self._sig_network_det.set("No interfaces")
        else:
            self._sig_network_val.set("UNAVAILABLE")
            self._sig_network_det.set("Status unknown")

        provider = str(config.get("ai.provider", "none")).lower()
        if provider == "ollama":
            o = m.get("ollama_ok")
            st = "CONNECTED" if o is True else ("OFFLINE" if o is False else "CHECKING")
            self._sig_ollama_val.set(st)
            self._sig_ollama_det.set(str(config.get("ai.ollama_host", "")))
        elif provider == "none":
            self._sig_ollama_val.set("NOT CONFIGURED")
            self._sig_ollama_det.set("Set provider in config")
        else:
            self._sig_ollama_val.set(provider.upper())
            self._sig_ollama_det.set("Provider selected")

        model = m.get("ollama_model") or config.get("ai.model", "")
        self._conn_model.set(model or "")
        self._sig_model_val.set(model or "NOT CONFIGURED")
        self._sig_model_det.set(f"Provider: {provider.upper()}" if provider != "none"
                                else "No model configured")

        ok = m.get("ollama_ok")
        if provider == "ollama":
            conn_st = "CONNECTED" if ok is True else ("OFFLINE" if ok is False else "CHECKING")
        elif provider == "none":
            conn_st = "NOT CONFIGURED"
        else:
            conn_st = provider.upper()
        self._conn_var.set(conn_st)
        color = OK if ok is True else (ERROR if ok is False else TEXT_DIM)
        self._conn_dot.delete("all")
        self._conn_dot.create_oval(2, 2, 8, 8, fill=color, outline="")

    # ------------------------------------------------------------------
    def _check_ollama_health(self):
        def _check():
            try:
                from core.llm import get_llm_provider
                ok, message = get_llm_provider().check_health()
            except Exception as e:
                ok, message = False, str(e)
            self.after(0, lambda: self._on_health_result(ok, message))
        threading.Thread(target=_check, daemon=True, name="zero-health").start()

    def _on_health_result(self, ok, message):
        if ok:
            self.set_status("Ollama ready.", OK)
            self.after(3000, lambda: self.set_status("Ready", TEXT_DIM))
        else:
            self._set_state(STATE_OFFLINE)
            self.set_status("Ollama unavailable", ERROR)
            self._chat_pane.add_message(
                "error",
                f"Ollama is not available:\n{message}\n\n"
                "Start Ollama with:  ollama serve\n"
                f"Then:  ollama pull {config.get('ai.model', 'qwen2.5:1.5b')}",
            )
            self.after(10000, lambda: self._set_state(STATE_IDLE))

    # ------------------------------------------------------------------
    def _setup_hotkeys(self):
        try:
            import keyboard
            keyboard.add_hotkey("ctrl+space", lambda: self.after(0, self._focus_window))
            keyboard.add_hotkey("ctrl+k", lambda: self.after(0, self._toggle_palette))
            logger.info("GUI: hotkeys registered (Ctrl+Space, Ctrl+K).")
        except Exception as e:
            logger.warning(f"GUI: hotkey registration failed: {e}")

    def _toggle_palette(self):
        if self._palette._visible:
            self._palette.hide()
        else:
            self._palette.show()

    def _handle_palette_action(self, code):
        actions = {
            "new_chat": lambda: self._nav_select("new_chat"),
            "history": lambda: self._nav_select("history"),
            "system": lambda: self._nav_select("system"),
            "settings": lambda: self._nav_select("settings"),
            "about": lambda: self._nav_select("about"),
            "clear": lambda: (
                self._chat_pane.clear(),
                setattr(self, "_has_conversation", False),
                self._show_landing(),
                self._nav_select("new_chat")
            ),
            "voice": self._on_voice_toggle,
        }
        try:
            actions.get(code, lambda: None)()
        except Exception:
            pass

    def _focus_window(self):
        try:
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _on_voice_toggle(self):
        self._voice_active = not self._voice_active
        self._composer.set_voice_listening(self._voice_active)
        if self._voice_active:
            self._set_state(STATE_LISTENING)
            self.set_status("Listening…", OK)
            self.after(1500, lambda: self._finish_voice("Hello ZERO"))
        else:
            self._reset_to_idle()

    def _finish_voice(self, transcript):
        self._voice_active = False
        self._composer.set_voice_listening(False)
        self._composer.set_text(transcript)
        self._reset_to_idle()

    # ------------------------------------------------------------------
    def _warm_ai(self):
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
                threading.Thread(target=_do, daemon=True, name="zero-warmup").start()

    # ------------------------------------------------------------------
    def _on_map(self, event=None):
        if event is not None and event.widget is not self:
            return
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetAncestor(int(self.winfo_id()), 2)
            hwnd = hwnd or int(self.winfo_id())
            enabled = ctypes.c_int(1)
            for attr in (20, 19):
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(enabled), ctypes.sizeof(enabled),
                )
            cap = ctypes.c_uint32(0x000A0704)
            txt = ctypes.c_uint32(0x00E9E7DC)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(txt), ctypes.sizeof(txt))
        except Exception:
            pass
        if self._current_view == "chat" and self._view_mode == "landing":
            self._core.start()
        elif self._current_view == "chat":
            if hasattr(self, "_activity_pulse"):
                self._activity_pulse.set_visible(True)

    def _on_unmap(self, event=None):
        if event is not None and event.widget is not self:
            return
        self._core.stop()
        if hasattr(self, "_activity_pulse"):
            self._activity_pulse.set_visible(False)

    # ------------------------------------------------------------------
    def _on_close(self):
        logger.info("GUI: Application closing.")
        self._stop_ui_motion()
        try:
            self._core.stop()
        except Exception:
            pass
        try:
            self._activity_pulse.stop()
        except Exception:
            pass
        try:
            self._monitor.stop()
        except Exception:
            pass
        try:
            import keyboard
            keyboard.remove_hotkey("ctrl+space")
            keyboard.remove_hotkey("ctrl+k")
        except Exception:
            pass
        try:
            self._bridge.shutdown()
        except Exception:
            pass
        self.destroy()


# ===========================================================================
# ActivityPulse — state-coloured pulsing dot
# ===========================================================================
class ActivityPulse(tk.Canvas):
    STATE_COLORS = {
        "idle":       TEXT_DIM,
        "listening":  OK,
        "thinking":   CYAN,
        "responding": BLUE,
        "tool":       AMBER,
        "offline":    ERROR,
    }

    def __init__(self, master, size: int = 20, **kw):
        bg = kw.pop("bg", BG_DEEP)
        super().__init__(
            master, width=size, height=size, bg=bg,
            highlightthickness=0, bd=0, **kw,
        )
        self._size = size
        self._state = "idle"
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._running = False
        self._dot_id: Optional[int] = None
        self._ring_ids: List[int] = []
        self._draw()

    def set_state(self, state: str):
        self._state = state
        self._draw()

    def set_visible(self, visible: bool):
        if visible:
            self.start()
        else:
            self.stop(clear=True)

    def start(self):
        if self._running:
            return
        self._running = True
        self._tick()

    def stop(self, clear: bool = True):
        self._running = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if clear:
            self._clear_rings()

    def _draw(self):
        self.delete("all")
        self._ring_ids.clear()
        color = self.STATE_COLORS.get(self._state, TEXT_DIM)
        cx = cy = self._size // 2
        base = 4
        self._dot_id = self.create_oval(
            cx - base, cy - base, cx + base, cy + base,
            fill=color, outline="",
        )

    def _clear_rings(self):
        for oid in self._ring_ids:
            try:
                self.delete(oid)
            except tk.TclError:
                pass
        self._ring_ids.clear()

    def _tick(self):
        if not self._running:
            return
        self._phase += 0.14
        color = self.STATE_COLORS.get(self._state, TEXT_DIM)
        cx = cy = self._size // 2
        self._clear_rings()
        for i in range(3):
            ring_phase = (self._phase + i * 0.9) % 1.0
            radius = 4 + ring_phase * 14
            alpha = 1.0 - ring_phase
            width = max(1, int(2 * alpha))
            oid = self.create_oval(
                cx - radius, cy - radius, cx + radius, cy + radius,
                outline=color, width=width,
            )
            self._ring_ids.append(oid)
        if self._dot_id is not None:
            self.tag_raise(self._dot_id)
        self._after_id = self.after(50, self._tick)


# ===========================================================================
# ToastManager — non-blocking notifications
# ===========================================================================
class ToastManager:
    def __init__(self, root: tk.Tk):
        self._root = root
        self._toasts: list[tk.Toplevel] = []
        self._container = tk.Frame(root, bg=BG_DEEP)
        self._container.place(relx=1.0, rely=0.0, anchor="ne", x=-22, y=22)
        self._container.lift()

    def show(self, message: str, *, kind: str = "info", duration_ms: int = 4000):
        colors = {
            "info":   (CYAN,   TEXT_HI),
            "success":(OK,     TEXT_HI),
            "warn":   (AMBER,  TEXT_INK),
            "error":  (ERROR,  TEXT_HI),
        }[kind]
        bg, fg = colors

        toast = tk.Toplevel(self._root)
        toast.overrideredirect(True)
        toast.attributes("-topmost", True)
        toast.configure(bg=BG_DEEP)

        frame = tk.Frame(toast, bg=BG_CARD, highlightthickness=1,
                         highlightbackground=bg)
        frame.pack(padx=2, pady=2)

        dot = tk.Canvas(frame, width=8, height=8, bg=BG_CARD,
                        highlightthickness=0, bd=0)
        dot.pack(side=tk.LEFT, padx=(10, 8), pady=10)
        dot.create_oval(2, 2, 6, 6, fill=bg, outline="")

        lbl = tk.Label(
            frame, text=message, bg=BG_CARD, fg=fg,
            font=FONT_UI_SMALL, padx=8, pady=10, anchor="w", justify=tk.LEFT,
        )
        lbl.pack(side=tk.LEFT, padx=(0, 10))

        toast.update_idletasks()
        w = toast.winfo_reqwidth()
        h = toast.winfo_reqheight()
        x = self._root.winfo_width() - w - 30
        y = 30 + sum(t.winfo_reqheight() + 10 for t in self._toasts)
        toast.geometry(f"{w}x{h}+{x}+{y}")

        toast.attributes("-alpha", 0.0)
        self._fade_in(toast, 0.0, 1.0)
        self._toasts.append(toast)

        def dismiss():
            self._fade_out(toast)
        self._root.after(duration_ms, dismiss)

    def _fade_in(self, toast, alpha, target):
        if alpha >= target:
            toast.attributes("-alpha", target)
            return
        alpha = min(alpha + 0.15, target)
        try:
            toast.attributes("-alpha", alpha)
            self._root.after(20, lambda: self._fade_in(toast, alpha, target))
        except tk.TclError:
            pass

    def _fade_out(self, toast):
        steps = 10
        step_ms = 200 // steps

        def frame(step):
            a = 1.0 - (step / steps)
            if a <= 0:
                try:
                    self._toasts.remove(toast)
                    toast.destroy()
                except (ValueError, tk.TclError):
                    pass
                self._reposition()
                return
            try:
                toast.attributes("-alpha", a)
                self._root.after(step_ms, lambda: frame(step + 1))
            except tk.TclError:
                pass
        frame(0)

    def _reposition(self):
        y = 30
        for toast in self._toasts:
            try:
                h = toast.winfo_reqheight()
                x = self._root.winfo_width() - toast.winfo_reqwidth() - 30
                toast.geometry(f"+{x}+{y}")
                y += h + 10
            except tk.TclError:
                pass


# ===========================================================================
# OrbitRing — for AnimatedCore
# ===========================================================================
class OrbitRing:
    def __init__(self, canvas, cx, cy, radius, color=CYAN, speed=0.5, size=6,
                 offset_rad=0.0, flatten=1.0):
        self._canvas = canvas
        self._cx = cx
        self._cy = cy
        self._radius = radius
        self._color = color
        self._speed = speed
        self._size = size
        self._offset = offset_rad
        self._flatten = flatten
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._running = False
        self._dot_id: Optional[int] = None
        self._trail_ids: list[int] = []

    def start(self):
        if self._running or reduced_motion():
            return
        self._running = True
        self._tick()

    def stop(self, clear=True):
        self._running = False
        if self._after_id is not None:
            try:
                self._canvas.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if clear:
            if self._dot_id is not None:
                try:
                    self._canvas.delete(self._dot_id)
                except tk.TclError:
                    pass
                self._dot_id = None
            for oid in self._trail_ids:
                try:
                    self._canvas.delete(oid)
                except tk.TclError:
                    pass
            self._trail_ids.clear()

    def set_color(self, color):
        self._color = color

    def _tick(self):
        if not self._running:
            return
        self._phase += 0.018 * self._speed
        angle = self._phase + self._offset
        x = self._cx + self._radius * math.cos(angle)
        y = self._cy + self._radius * math.sin(angle) * self._flatten

        trail = []
        for back in range(1, 5):
            ba = angle - back * 0.25
            tx = self._cx + self._radius * math.cos(ba)
            ty = self._cy + self._radius * math.sin(ba) * self._flatten
            alpha = 1 - back / 6
            trail.append((tx, ty, alpha))

        new_ids = []
        for tx, ty, alpha in trail:
            if alpha <= 0.15:
                continue
            col = self._color
            oid = self._canvas.create_oval(
                tx - self._size * alpha, ty - self._size * alpha,
                tx + self._size * alpha, ty + self._size * alpha,
                fill="", outline=col, width=1,
            )
            new_ids.append(oid)
        for oid in self._trail_ids:
            try:
                self._canvas.delete(oid)
            except tk.TclError:
                pass
        self._trail_ids = new_ids

        if self._dot_id is not None:
            try:
                self._canvas.delete(self._dot_id)
            except tk.TclError:
                pass
        self._dot_id = self._canvas.create_oval(
            x - self._size, y - self._size,
            x + self._size, y + self._size,
            fill=self._color, outline="",
        )

        if self._running:
            self._after_id = self._canvas.after(FRAME_MS, self._tick)


# ===========================================================================
# Typewriter — for streaming text reveal
# ===========================================================================
class Typewriter:
    def __init__(self, root, widget, text: str, delay_ms: int = 12,
                 on_complete: Optional[Callable[[], None]] = None,
                 mode: str = "char",
                 on_tick: Optional[Callable[[], None]] = None):
        self._root = root
        self._widget = widget
        self._text = text
        self._delay_ms = delay_ms
        self._on_complete = on_complete
        self._on_tick = on_tick
        self._mode = mode
        self._index = 0
        self._after_id: Optional[str] = None
        self._running = False
        self._original_state = None

    def start(self):
        if self._running or reduced_motion():
            self._show_all()
            return
        self._running = True
        self._index = 0
        self._original_state = self._widget.cget("state")
        self._widget.configure(state=tk.NORMAL)
        self._widget.delete("1.0", tk.END)
        self._tick()

    def _show_all(self):
        try:
            self._widget.configure(state=tk.NORMAL)
            self._widget.delete("1.0", tk.END)
            self._widget.insert(tk.END, self._text)
            self._widget.configure(state=self._original_state)
        except tk.TclError:
            pass
        if self._on_complete:
            self._on_complete()

    def _tick(self):
        if not self._running:
            return
        if self._index >= len(self._text):
            self._running = False
            try:
                self._widget.configure(state=self._original_state)
            except tk.TclError:
                pass
            if self._on_complete:
                self._on_complete()
            return

        chunk = self._text[self._index]
        if self._mode == "word":
            next_space = self._text.find(" ", self._index)
            end = next_space if next_space != -1 else len(self._text)
            chunk = self._text[self._index:end]
            self._index = end + (1 if end < len(self._text) else 0)
        else:
            self._index += 1

        try:
            self._widget.configure(state=tk.NORMAL)
            self._widget.insert(tk.END, chunk)
            self._widget.configure(state=self._original_state)
            self._widget.see(tk.END)
        except tk.TclError:
            self._running = False
            return
        if self._on_tick:
            self._on_tick()

        if self._running:
            self._after_id = self._root.after(self._delay_ms, self._tick)

    def stop(self):
        self._running = False
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._show_all()


# ===========================================================================
# Entry point
# ===========================================================================
def launch():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    from app_launcher import start_app_indexer
    start_app_indexer()
    from core.voice import configure_desktop_voice
    _voice_ok, voice_failures = configure_desktop_voice()
    for failure in voice_failures:
        logger.warning("GUI: Voice init skipped: %s", failure)
    app = ZeroApp()
    app.mainloop()


if __name__ == "__main__":
    launch()
