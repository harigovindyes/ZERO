"""Tkinter desktop interface for the ZERO AI assistant."""

from __future__ import annotations

import sys
import os
import math
import time
import threading
import re
import platform
import ipaddress
import tkinter as tk
from tkinter import ttk, font as tkfont
from typing import Optional
from urllib.parse import urlsplit

# Add project root to path so all ZERO modules resolve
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


# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
C = {
    # Midnight graphite with a brighter mint signal and warm copper details.
    "bg_deep":    "#080B14",
    "bg_panel":   "#0D1220",
    "bg_card":    "#141C2D",
    "bg_input":   "#101827",
    "border":     "#263147",
    "border_hi":  "#397078",
    "cyan":       "#71F0D1",
    "cyan_dim":   "#4A9D91",
    "cyan_glow":  "#153B3A",
    "blue":       "#8B9BFF",
    "blue_dim":   "#30365D",
    "amber":      "#FFB873",
    "text_hi":    "#F4F7FF",
    "text_mid":   "#B0BBCD",
    "text_dim":   "#77849B",
    "user_bg":    "#142531",
    "user_border":"#33776F",
    "ai_bg":      "#101827",
    "ai_border":  "#2B5960",
    "ok":         "#71F0D1",
    "warn":       "#FFB873",
    "error":      "#F28A9A",
    "tool":       "#FFB873",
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


def _prefers_reduced_motion() -> bool:
    if bool(config.get("ui.reduce_motion", False)):
        return True
    try:
        import ctypes
        enabled = ctypes.c_int()
        success = ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(enabled), 0,
        )
        return bool(success and not enabled.value)
    except (AttributeError, OSError):
        return False


# ===========================================================================
# AnimatedCore — the central ZERO visualizer (pure tkinter Canvas drawing)
# ===========================================================================

class AnimatedCore(tk.Canvas):
    """Low-cost, state-aware holographic sphere drawn with Tk Canvas primitives."""

    FRAME_MS = 60

    def __init__(self, master, size: int = 160, width: int | None = None,
                 height: int | None = None, **kw):
        super().__init__(
            master,
            width=width or size,
            height=height or size,
            bg=C["bg_panel"],
            highlightthickness=0,
            **kw,
        )
        self._state = STATE_IDLE
        self._running = False
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._layout_size = (0, 0)
        self._scene: tuple[float, float, float] | None = None
        self._orb_asset = None
        self._orb_asset_compact = None
        assets_dir = str(resource_path("assets"))
        for attribute, filename in (
            ("_orb_asset", "zero-core.png"),
            ("_orb_asset_compact", "zero-core-compact.png"),
        ):
            try:
                setattr(
                    self, attribute,
                    tk.PhotoImage(master=self, file=os.path.join(assets_dir, filename)),
                )
            except tk.TclError:
                logger.warning(
                    "GUI: sphere artwork %s is unavailable; using the vector fallback.",
                    filename,
                )
        self.bind("<Configure>", self._on_configure, add="+")

    def set_state(self, state: str) -> None:
        if self._state == state:
            return
        self._state = state
        self._draw_scene()
        if self._running:
            self._draw_motion()

    def start(self) -> None:
        if self._running or _prefers_reduced_motion():
            self._draw_scene()
            return
        self._running = True
        self._draw_scene()
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _on_configure(self, event) -> None:
        size = (event.width, event.height)
        if min(size) > 20 and size != self._layout_size:
            self._layout_size = size
            self._draw_scene()

    def _tick(self) -> None:
        self._after_id = None
        if not self._running:
            return
        try:
            self._phase += self.FRAME_MS / 1000
            self._draw_motion()
            self._after_id = self.after(self.FRAME_MS, self._tick)
        except tk.TclError:
            self._running = False
        except Exception:
            self._running = False
            logger.exception("GUI: sphere animation stopped; static artwork remains visible.")

    def _accent(self) -> str:
        if self._state == STATE_TOOL:
            return C["amber"]
        if self._state == STATE_OFFLINE:
            return C["text_dim"]
        return C["cyan"]

    def _draw_scene(self) -> None:
        actual_width = self.winfo_width()
        actual_height = self.winfo_height()
        width = actual_width if actual_width > 1 else int(self.cget("width"))
        height = actual_height if actual_height > 1 else int(self.cget("height"))
        width = max(1, width)
        height = max(1, height)
        if width <= 20 or height <= 20:
            return
        self.delete("scene")
        self.delete("motion")

        cx = width / 2
        cy = height * 0.42
        radius = min(width * 0.22, height * 0.29, 132)
        self._scene = (cx, cy, radius)
        accent = self._accent()

        # Subtle framing gives the landing view a clearer visual grid without
        # competing with the animated core or changing its interaction model.
        frame_color = self._blend_hex(C["bg_panel"], C["border_hi"], 0.42)
        for y in (18, height - 18):
            self.create_line(24, y, width - 24, y, fill=frame_color, width=1, tags="scene")
        for x in (24, width - 24):
            self.create_line(x, 18, x, 31, fill=frame_color, width=1, tags="scene")
            self.create_line(x, height - 31, x, height - 18, fill=frame_color, width=1, tags="scene")
        self.create_text(
            32, 29, text="LOCAL / READY", anchor="w",
            fill=C["text_dim"], font=("Segoe UI", 7, "bold"), tags="scene",
        )
        self.create_text(
            width - 32, 29, text="ZERO CORE", anchor="e",
            fill=C["cyan_dim"], font=("Segoe UI", 7, "bold"), tags="scene",
        )

        # A restrained, layered shell gives the sphere depth without per-pixel effects.
        for layer in range(7, 0, -1):
            outer = radius * (1 + layer * 0.12)
            shade = self._blend_hex(C["bg_panel"], C["cyan_glow"], 0.12 / layer)
            self.create_oval(
                cx - outer, cy - outer, cx + outer, cy + outer,
                fill="", outline=shade, width=1, tags="scene",
            )
        for layer in range(10, 0, -1):
            inset = radius * (layer / 10)
            shade = self._blend_hex("#061016", "#0A2028", 1 - layer / 11)
            self.create_oval(
                cx - inset, cy - inset, cx + inset, cy + inset,
                fill=shade, outline="", tags="scene",
            )
        if width >= 400 and height >= 320:
            image = (
                self._orb_asset_compact
                if radius < 116 and self._orb_asset_compact is not None
                else self._orb_asset
            )
            if image is not None:
                self.create_image(cx, cy, image=image, tags="scene")
        self.create_oval(
            cx - radius, cy - radius, cx + radius, cy + radius,
            fill="", outline=self._blend_hex(C["cyan_dim"], accent, 0.42),
            width=1, tags="scene",
        )

        # Longitude and latitude lines suggest a finely mapped spherical surface.
        for factor in (0.18, 0.38, 0.59, 0.79):
            self.create_oval(
                cx - radius * factor, cy - radius,
                cx + radius * factor, cy + radius,
                outline=self._blend_hex(C["bg_panel"], accent, 0.32),
                width=1, tags="scene",
            )
        for factor in (0.18, 0.38, 0.59, 0.79):
            half_height = radius * factor
            half_width = radius * math.sqrt(1 - factor * factor)
            self.create_oval(
                cx - half_width, cy - half_height,
                cx + half_width, cy + half_height,
                outline=self._blend_hex(C["bg_panel"], accent, 0.34),
                width=1, tags="scene",
            )

        for index in range(72):
            fraction = (index + 0.5) / 72
            angle = index * 2.399963
            distance = radius * 0.9 * math.sqrt(fraction)
            x = cx + distance * math.cos(angle)
            y = cy + distance * math.sin(angle)
            hue = C["amber"] if x < cx and index % 3 == 0 else C["cyan"]
            strength = 0.22 + 0.08 * (index % 5)
            color = self._blend_hex("#061016", hue, strength)
            dot = 1 if index % 4 else 2
            self.create_oval(
                x, y, x + dot, y + dot, fill=color, outline="", tags="scene",
            )
            if index % 18 == 0:
                self.create_line(
                    x - 3, y, x + 3, y, fill=color, width=1, tags="scene",
                )
                self.create_line(
                    x, y - 3, x, y + 3, fill=color, width=1, tags="scene",
                )

        # Amber remains a fine detail within the cyan shell.
        for start, end in ((-2.65, -1.65), (0.15, 0.9)):
            points = []
            for step in range(25):
                angle = start + (end - start) * step / 24
                points.extend((
                    cx + radius * math.cos(angle),
                    cy + radius * 0.72 * math.sin(angle),
                ))
            self.create_line(
                *points, fill=self._blend_hex(C["bg_panel"], C["amber"], 0.78),
                width=2, smooth=True, tags="scene",
            )

        # The platform and vertical light path anchor the orb to the interface.
        platform_y = cy + radius * 1.12
        self.create_line(
            cx, cy - radius * 1.48, cx, platform_y,
            fill=self._blend_hex(C["bg_panel"], C["cyan"], 0.34),
            width=1, tags="scene",
        )
        self.create_line(
            cx - 9, cy, cx + 9, cy,
            fill=self._blend_hex(C["bg_panel"], accent, 0.52),
            width=1, tags="scene",
        )
        self.create_line(
            cx, cy - 9, cx, cy + 9,
            fill=self._blend_hex(C["bg_panel"], accent, 0.52),
            width=1, tags="scene",
        )
        self.create_oval(
            cx - 4, cy - 4, cx + 4, cy + 4,
            fill=self._blend_hex(C["bg_panel"], C["text_hi"], 0.6),
            outline=accent, width=1, tags="scene",
        )
        for scale in (1.0, 1.45, 1.9):
            self.create_oval(
                cx - radius * scale, platform_y - 10 * scale,
                cx + radius * scale, platform_y + 10 * scale,
                outline=self._blend_hex(C["bg_panel"], C["cyan_dim"], 0.42),
                width=1, tags="scene",
            )
        self.create_line(
            cx, cy + radius, cx, platform_y,
            fill=self._blend_hex(C["bg_panel"], accent, 0.7),
            width=1, tags="scene",
        )
        self.create_oval(
            cx - 3, platform_y - 3, cx + 3, platform_y + 3,
            fill=accent, outline="", tags="scene",
        )

        # A sparse, deterministic star field avoids random redraw work.
        for index in range(28):
            x = ((index * 157 + 47) % 997) / 997 * width
            y = ((index * 293 + 113) % 991) / 991 * height
            if (x - cx) ** 2 + (y - cy) ** 2 < (radius * 1.2) ** 2:
                continue
            dot = 1 if index % 4 else 2
            color = C["amber"] if index % 9 == 0 else C["cyan_dim"]
            self.create_oval(
                x, y, x + dot, y + dot, fill=color, outline="", tags="scene",
            )

        if width >= 400 and height >= 320:
            wordmark_y = platform_y + 57
            self.create_text(
                cx, wordmark_y, text="Z  E  R  O",
                fill=self._blend_hex(C["text_mid"], C["text_hi"], 0.72),
                font=("Segoe UI", 26), tags="scene",
            )
            self.create_text(
                cx, wordmark_y + 39, text="R E A D Y   W H E N   Y O U   A R E .",
                fill=C["text_mid"], font=("Segoe UI", 9), tags="scene",
            )
        self._draw_motion()

    def _draw_motion(self) -> None:
        if self._scene is None:
            return
        cx, cy, radius = self._scene
        self.delete("motion")
        if self._state == STATE_OFFLINE:
            speed = 0.12
            accent = C["text_dim"]
        elif self._state == STATE_TOOL:
            speed = 0.72
            accent = C["amber"]
        elif self._state == STATE_THINKING:
            speed = 0.58
            accent = C["cyan"]
        elif self._state == STATE_RESPONDING:
            speed = 0.48
            accent = C["cyan"]
        else:
            speed = 0.34
            accent = C["cyan"]

        phase = self._phase * speed
        for offset, color, flatten in (
            (0.0, accent, 0.31),
            (math.pi * 0.78, C["amber"], 0.25),
            (math.pi * 0.36, C["blue"], 0.17),
        ):
            points = []
            for step in range(49):
                angle = step * (2 * math.pi / 48) + phase + offset
                points.extend((
                    cx + radius * 1.52 * math.cos(angle),
                    cy + radius * flatten * math.sin(angle),
                ))
            self.create_line(
                *points, fill=self._blend_hex(C["bg_panel"], color, 0.76),
                width=1, smooth=True, tags="motion",
            )
            marker_angle = phase + offset
            marker_x = cx + radius * 1.52 * math.cos(marker_angle)
            marker_y = cy + radius * flatten * math.sin(marker_angle)
            halo = 4 + (math.sin(self._phase * 2.4 + offset) + 1) * 1.3
            self.create_oval(
                marker_x - halo, marker_y - halo,
                marker_x + halo, marker_y + halo,
                fill="", outline=self._blend_hex(C["bg_panel"], color, 0.48),
                width=1, tags="motion",
            )
            self.create_oval(
                marker_x - 2.5, marker_y - 2.5,
                marker_x + 2.5, marker_y + 2.5,
                fill=color, outline="", tags="motion",
            )

        pulse = 1.03 + (math.sin(self._phase * 1.6) + 1) * 0.045
        self.create_oval(
            cx - radius * pulse, cy - radius * pulse,
            cx + radius * pulse, cy + radius * pulse,
            fill="", outline=self._blend_hex(C["bg_panel"], accent, 0.42),
            width=1, tags="motion",
        )
        pulse = 2 + (math.sin(self._phase * 2.1) + 1) * 1.8
        self.create_oval(
            cx - pulse, cy - pulse, cx + pulse, cy + pulse,
            fill=accent, outline="", tags="motion",
        )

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


class ActionIcon(tk.Canvas):
    """A small, shared-stroke icon for the landing page's useful shortcuts."""

    def __init__(
        self, master, kind: str, color: str, bg: str = C["bg_panel"], **kw,
    ):
        super().__init__(
            master, width=34, height=34, bg=bg,
            highlightthickness=0, bd=0, **kw,
        )
        style = {"fill": "", "outline": color, "width": 1.5}
        line = {"fill": color, "width": 1.5, "capstyle": tk.ROUND}
        if kind == "file":
            self.create_rectangle(8, 4, 25, 30, **style)
            self.create_line(12, 11, 21, 11, **line)
            self.create_line(12, 16, 21, 16, **line)
            self.create_line(12, 21, 19, 21, **line)
        elif kind == "web":
            self.create_oval(5, 5, 29, 29, **style)
            self.create_oval(11, 5, 23, 29, **style)
            self.create_line(6, 12, 28, 12, **line)
            self.create_line(6, 22, 28, 22, **line)
        elif kind == "search":
            self.create_oval(5, 5, 21, 21, **style)
            self.create_line(18, 18, 28, 28, **line)
        else:
            self.create_rectangle(4, 6, 30, 23, **style)
            self.create_line(12, 28, 22, 28, **line)
            self.create_line(17, 23, 17, 28, **line)
            self.create_line(9, 18, 13, 14, 17, 18, 24, 11, **line)


class ActivityPulse(tk.Canvas):
    """A lightweight, state-linked pulse beside the active conversation status."""

    ACTIVE_STATES = {STATE_LISTENING, STATE_THINKING, STATE_RESPONDING, STATE_TOOL}

    def __init__(self, master, **kw):
        self._background = kw.pop("bg", C["bg_panel"])
        super().__init__(
            master, width=24, height=24, bg=self._background,
            highlightthickness=0, bd=0, **kw,
        )
        self._state = STATE_IDLE
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._visible = True
        self._draw()

    def set_state(self, state: str) -> None:
        self._state = state
        self._sync_animation()

    def set_visible(self, visible: bool) -> None:
        self._visible = visible
        self._sync_animation()

    def stop(self) -> None:
        self._visible = False
        if self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._draw()

    def _sync_animation(self) -> None:
        should_animate = (
            self._visible
            and self._state in self.ACTIVE_STATES
            and not _prefers_reduced_motion()
        )
        if should_animate and self._after_id is None:
            self._tick()
        elif not should_animate and self._after_id is not None:
            try:
                self.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
            self._draw()
        else:
            self._draw()

    def _tick(self) -> None:
        if (
            not self._visible
            or self._state not in self.ACTIVE_STATES
        ):
            self._after_id = None
            self._draw()
            return
        self._phase += 0.12
        self._draw(animated=True)
        self._after_id = self.after(60, self._tick)

    def _draw(self, animated: bool = False) -> None:
        self.delete("all")
        center = 12
        color = {
            STATE_OFFLINE: C["error"],
            STATE_TOOL: C["amber"],
            STATE_THINKING: C["cyan"],
            STATE_RESPONDING: C["blue"],
            STATE_LISTENING: C["ok"],
        }.get(self._state, C["text_dim"])
        if animated:
            for offset in (0.0, math.pi):
                radius = 4 + (math.sin(self._phase + offset) + 1) * 4
                outline = AnimatedCore._blend_hex(
                    self._background, color, 0.42,
                )
                self.create_oval(
                    center - radius, center - radius,
                    center + radius, center + radius,
                    outline=outline, width=1,
                )
            dot_radius = 2.2
        else:
            dot_radius = 3
        self.create_oval(
            center - dot_radius, center - dot_radius,
            center + dot_radius, center + dot_radius,
            fill=color, outline="",
        )


# ===========================================================================
# ChatMessage — a single styled message bubble
# ===========================================================================

class ChatMessage(tk.Frame):
    """
    A single message bubble in the chat pane.
    Supports progressive token appending for streamed responses and
    automatically reflows its height when the chat pane resizes.
    """

    def __init__(self, master, role: str, msg_id: int,
                 on_height_change: Optional[Callable[[], None]] = None, **kw):
        """
        role : "user" | "assistant" | "status" | "error"
        """
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._role = role
        self._msg_id = msg_id
        self._text = ""
        self._sources: list[dict] = []
        self._sources_expanded = False
        self._on_height_change = on_height_change
        self._resize_after_id = None
        self._last_width = 0
        self._build()

    def _build(self):
        if self._role == "user":
            bg      = C["user_bg"]
            border  = C["user_border"]
            label   = "YOU"
            lc      = C["blue"]
            padx    = (48, 10)
            anchor  = "e"
        elif self._role == "assistant":
            bg      = C["ai_bg"]
            border  = C["ai_border"]
            label   = "ZERO"
            lc      = C["cyan"]
            padx    = (10, 36)
            anchor  = "w"
        elif self._role == "status":
            bg      = C["bg_panel"]
            border  = C["border"]
            label   = ""
            lc      = C["text_dim"]
            padx    = (10, 10)
            anchor  = "w"
        else:   # error
            bg      = "#160F11"
            border  = C["error"]
            label   = "ERROR"
            lc      = C["error"]
            padx    = (10, 36)
            anchor  = "w"

        outer = tk.Frame(self, bg=border, padx=1, pady=1)
        outer.pack(fill=tk.X, padx=padx, pady=4, anchor=anchor)

        inner = tk.Frame(outer, bg=bg)
        inner.pack(fill=tk.X)

        # Header row (label + timestamp)
        if label:
            hdr = tk.Frame(inner, bg=bg)
            hdr.pack(fill=tk.X, padx=10, pady=(7, 2))
            tk.Label(hdr, text=label, bg=bg, fg=lc,
                     font=("Segoe UI", 9, "bold")).pack(side=tk.LEFT)
            ts = time.strftime("%H:%M")
            if self._role == "assistant":
                copy_btn = tk.Button(
                    hdr, text="COPY", command=self.copy_text,
                    bg=bg, fg=C["text_dim"], activebackground=C["border"],
                    activeforeground=C["text_hi"], relief=tk.FLAT, bd=0,
                    font=("Segoe UI", 8, "bold"), cursor="hand2", padx=6,
                )
                copy_btn.pack(side=tk.RIGHT)
            tk.Label(hdr, text=ts, bg=bg, fg=C["text_dim"],
                     font=("Segoe UI", 8)).pack(side=tk.RIGHT, padx=(4, 0))

        # Text widget (read-only, selectable).
        # width=1 lets the container control width instead of Tk's 80-col default,
        # preventing horizontal clipping when the window is narrowed or restored.
        self._txt = tk.Text(
            inner,
            bg=bg, fg=C["text_hi"], insertbackground=C["cyan"],
            relief=tk.FLAT, bd=0,
            font=("Segoe UI", 10),
            wrap=tk.WORD,
            width=1,
            height=1,
            state=tk.DISABLED,
            cursor="arrow",
            padx=10, pady=6,
            spacing1=2, spacing2=2, spacing3=3,
            highlightthickness=0,
        )
        self._txt.pack(fill=tk.X, expand=True)

        if self._role in ("status",):
            self._txt.configure(fg=C["text_dim"], font=("Segoe UI", 9, "italic"))

        self._txt.bind("<Configure>", self._on_txt_configure)

        self._sources_host = tk.Frame(inner, bg=bg)
        self._sources_toggle = tk.Button(
            self._sources_host,
            text="View sources",
            command=self._toggle_sources,
            bg=bg, fg=C["cyan_dim"],
            activebackground=bg, activeforeground=C["cyan"],
            relief=tk.FLAT, bd=0, anchor="w",
            font=("Segoe UI", 8), cursor="hand2",
        )
        self._sources_toggle.pack(anchor="w", padx=10, pady=(0, 3))
        self._sources_details = tk.Frame(self._sources_host, bg=bg)
        self._sources_host.pack(fill=tk.X, padx=10, pady=(0, 8))
        self._sources_host.pack_forget()

    def set_sources(self, sources: list[dict] | None, expand: bool = False) -> None:
        """Attach verified source metadata without mixing it into answer text."""
        self._sources = [
            source for source in (sources or [])
            if isinstance(source, dict)
            and self._is_safe_external_url(str(source.get("url") or "").strip())
        ]
        if not self._sources:
            self._sources_expanded = False
            self._sources_host.pack_forget()
            return

        self._sources_expanded = bool(expand)
        for child in self._sources_details.winfo_children():
            child.destroy()

        for source in self._sources:
            url = str(source.get("url") or "").strip()
            title = str(source.get("title") or "").strip()
            domain = str(source.get("domain") or "").strip()
            published_date = str(source.get("published_date") or "").strip()
            support_note = str(source.get("support_note") or "").strip()
            if not domain and url:
                try:
                    domain = (urlsplit(url).hostname or "").removeprefix("www.")
                except ValueError:
                    domain = ""

            primary_text = title or domain or url
            if not primary_text:
                continue
            row = tk.Frame(self._sources_details, bg=self._sources_host.cget("bg"))
            row.pack(fill=tk.X, anchor="w", pady=2)
            primary = tk.Label(
                row, text=primary_text, bg=self._sources_host.cget("bg"),
                fg=C["cyan"], font=("Segoe UI", 8), anchor="w",
                justify=tk.LEFT, wraplength=680,
            )
            primary.pack(fill=tk.X, anchor="w")
            if self._is_safe_external_url(url):
                primary.configure(cursor="hand2")
                primary.bind(
                    "<Button-1>",
                    lambda _event, target=url: self._open_external_source(target),
                )

            details = [value for value in (domain, published_date, support_note) if value]
            if details:
                tk.Label(
                    row, text=" · ".join(details), bg=self._sources_host.cget("bg"),
                    fg=C["text_dim"], font=("Segoe UI", 7), anchor="w",
                    justify=tk.LEFT, wraplength=680,
                ).pack(fill=tk.X, anchor="w", pady=(1, 0))

        self._sources_host.pack(fill=tk.X, padx=10, pady=(0, 8))
        self._sources_toggle.configure(
            text="Hide sources" if self._sources_expanded else "View sources"
        )
        if self._sources_expanded:
            self._sources_details.pack(fill=tk.X, padx=10, pady=(0, 5))
        else:
            self._sources_details.pack_forget()
        self._notify_height_change()

    def _toggle_sources(self) -> None:
        if not self._sources:
            return
        self._sources_expanded = not self._sources_expanded
        self._sources_toggle.configure(
            text="Hide sources" if self._sources_expanded else "View sources"
        )
        if self._sources_expanded:
            self._sources_details.pack(fill=tk.X, padx=10, pady=(0, 5))
        else:
            self._sources_details.pack_forget()
        self._notify_height_change()

    def _notify_height_change(self) -> None:
        self.refresh_height()
        if self._on_height_change:
            self._on_height_change()

    @staticmethod
    def _is_safe_external_url(url: str) -> bool:
        try:
            parsed = urlsplit(url)
            hostname = parsed.hostname
        except ValueError:
            return False
        if parsed.scheme not in ("http", "https") or not hostname:
            return False
        if parsed.username or parsed.password:
            return False
        host = hostname.lower().rstrip(".")
        if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
            return False
        try:
            if not ipaddress.ip_address(host).is_global:
                return False
        except ValueError:
            pass
        return True

    @staticmethod
    def _open_external_source(url: str) -> None:
        import webbrowser

        try:
            if not webbrowser.open(url, new=2):
                logger.warning("GUI: system browser declined to open a source URL.")
        except OSError:
            logger.exception("GUI: failed to open a source URL in the system browser.")

    def _on_txt_configure(self, event=None):
        """Recalculate wrapped display-line height when the text width changes."""
        if event is not None and event.width <= 20:
            # Ignore minimized / unmapped 1px geometry events
            return
        w = event.width if event is not None else self._txt.winfo_width()
        if w <= 20 or w == self._last_width:
            return
        self._last_width = w
        if self._resize_after_id is not None:
            try:
                self.after_cancel(self._resize_after_id)
            except Exception:
                pass
        self._resize_after_id = self.after_idle(self.refresh_height)

    def _compute_display_lines(self) -> int:
        """Return the actual number of visual (wrapped) lines in _txt."""
        if not self._text:
            return 1
        try:
            res = self._txt.count("1.0", "end-1c", "displaylines")
            if res and res[0] is not None and int(res[0]) > 0:
                return int(res[0])
        except Exception:
            pass
        # Fallback when widget is not yet mapped: estimate from width & newlines
        width_px = self._txt.winfo_width()
        chars_per_line = max(20, (width_px - 20) // 8) if width_px > 40 else 72
        total = 0
        for line in self._text.splitlines() or [""]:
            total += max(1, (len(line) + chars_per_line - 1) // chars_per_line)
        return max(1, total)

    def refresh_height(self) -> None:
        """Resize _txt height to match its wrapped display lines."""
        self._resize_after_id = None
        lines = self._compute_display_lines()
        new_h = max(1, lines)
        try:
            cur_h = int(self._txt.cget("height"))
        except Exception:
            cur_h = 0
        if cur_h != new_h:
            self._txt.configure(height=new_h)
            if self._on_height_change:
                self._on_height_change()

    def append(self, text: str) -> None:
        """Append text to this message (used for streaming)."""
        self._text += text
        self._txt.configure(state=tk.NORMAL)
        self._txt.insert(tk.END + "-1c", text)
        self._txt.configure(state=tk.DISABLED)
        self.refresh_height()

    def set_text(self, text: str) -> None:
        """Replace full content with lightweight readable formatting."""
        self._text = text
        self._txt.configure(state=tk.NORMAL)
        self._txt.delete("1.0", tk.END)

        self._txt.tag_configure("heading", foreground=C["cyan"], font=("Segoe UI", 11, "bold"))
        self._txt.tag_configure        ("code", foreground=C["text_hi"], background=C["bg_card"],
                            font=("Consolas", 9))
        self._txt.tag_configure("source", foreground=C["cyan"], underline=True)

        in_code = False
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code = not in_code
                continue
            tag = "code" if in_code else "heading" if stripped.startswith("#") else None
            display = stripped.lstrip("# ") if tag == "heading" else line
            start = self._txt.index(tk.INSERT)
            self._txt.insert(tk.END, display + "\n")
            if tag:
                end = self._txt.index(tk.END + "-1c")
                self._txt.tag_add(tag, start, end)

        self._txt.tag_bind("source", "<Button-1>", self._open_source_url)
        self._txt.tag_bind("source", "<Enter>", lambda e: self._txt.configure(cursor="hand2"))
        self._txt.tag_bind("source", "<Leave>", lambda e: self._txt.configure(cursor="arrow"))

        url_pattern = re.compile(r"https?://[^\s)>]+")
        for match in url_pattern.finditer(text):
            url = match.group(0)
            start = self._txt.search(url, "1.0", tk.END)
            if start:
                end = f"{start}+{len(url)}c"
                self._txt.tag_add("source", start, end)

        self._txt.configure(state=tk.DISABLED)
        self.refresh_height()

    def copy_text(self) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(self._text)
        except Exception:
            pass

    def _open_source_url(self, event=None) -> None:
        try:
            index = self._txt.index(tk.CURRENT)
            for tag_range in self._txt.tag_ranges("source"):
                pass
            ranges = self._txt.tag_ranges("source")
            for i in range(0, len(ranges), 2):
                if self._txt.compare(ranges[i], "<=", index) and self._txt.compare(index, "<=", ranges[i + 1]):
                    url = self._txt.get(ranges[i], ranges[i + 1])
                    import webbrowser
                    webbrowser.open(url)
                    break
        except Exception:
            pass

    def get_text(self) -> str:
        return self._text


# ===========================================================================
# ChatPane — scrollable conversation history
# ===========================================================================

class ChatPane(tk.Frame):
    """Scrollable pane that holds all ChatMessage bubbles."""

    MAX_CONTENT_WIDTH = 1120

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._msg_counter = 0
        self._messages: list[ChatMessage] = []
        self._last_canvas_width = 0
        self._refresh_after_id: Optional[str] = None
        self._build()

    def _build(self):
        # Canvas + lightweight themed scroll indicator for conversation history.
        self._canvas = tk.Canvas(
            self, bg=C["bg_panel"], highlightthickness=0,
            bd=0, relief=tk.FLAT,
        )
        self._scrollbar_canvas = tk.Canvas(
            self, width=8, bg=C["bg_panel"], highlightthickness=0, bd=0,
        )
        self._scroll_fractions = (0.0, 1.0)
        self._thumb_bounds = (0, 0)
        self._thumb_drag_offset = 0
        self._canvas.configure(yscrollcommand=self._update_scrollbar)

        self._scrollbar_canvas.pack(side=tk.RIGHT, fill=tk.Y)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._scrollbar_canvas.bind("<Configure>", self._redraw_scrollbar)
        self._scrollbar_canvas.bind("<Button-1>", self._on_scrollbar_press)
        self._scrollbar_canvas.bind("<B1-Motion>", self._on_scrollbar_drag)

        self._inner = tk.Frame(self._canvas, bg=C["bg_panel"])
        self._win_id = self._canvas.create_window(
            (0, 0), window=self._inner, anchor="nw"
        )

        self._inner.bind("<Configure>", self._on_inner_configure)
        self._canvas.bind("<Configure>", self._on_canvas_configure)
        self._canvas.bind("<Map>", lambda e: self._schedule_refresh())

        # Mouse wheel scrolling on canvas and inner frame
        self._bind_mousewheel(self._canvas)
        self._bind_mousewheel(self._inner)

    def _update_scrollbar(self, first: str, last: str) -> None:
        self._scroll_fractions = (float(first), float(last))
        self._redraw_scrollbar()

    def _redraw_scrollbar(self, event=None) -> None:
        self._scrollbar_canvas.delete("scroll-thumb")
        first, last = self._scroll_fractions
        height = self._scrollbar_canvas.winfo_height()
        if height <= 0 or last - first >= 0.999:
            return
        thumb_height = min(height, max(24, int(height * (last - first))))
        top = min(int(first * height), height - thumb_height)
        self._thumb_bounds = (top, thumb_height)
        width = self._scrollbar_canvas.winfo_width()
        self._scrollbar_canvas.create_rectangle(
            2, top, max(3, width - 2), top + thumb_height,
            fill=C["cyan_dim"], outline="", tags="scroll-thumb",
        )

    def _scrollbar_move_to(self, y: int) -> None:
        first, last = self._scroll_fractions
        height = self._scrollbar_canvas.winfo_height()
        thumb_height = self._thumb_bounds[1]
        travel = height - thumb_height
        if travel <= 0:
            return
        top = max(0, min(y, travel))
        max_first = max(0.0, 1.0 - (last - first))
        self._canvas.yview_moveto(top / travel * max_first)

    def _on_scrollbar_press(self, event):
        top, thumb_height = self._thumb_bounds
        if top <= event.y <= top + thumb_height:
            self._thumb_drag_offset = event.y - top
        else:
            self._thumb_drag_offset = thumb_height // 2
            self._scrollbar_move_to(event.y - self._thumb_drag_offset)
        return "break"

    def _on_scrollbar_drag(self, event):
        self._scrollbar_move_to(event.y - self._thumb_drag_offset)
        return "break"

    def _bind_mousewheel(self, widget):
        """Recursively bind mousewheel events so scrolling works over any child."""
        widget.bind("<MouseWheel>", self._on_mousewheel, add="+")
        for child in widget.winfo_children():
            self._bind_mousewheel(child)

    def _on_inner_configure(self, event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _on_canvas_configure(self, event):
        # Ignore minimized / collapsed widths so text doesn't reflow to 1px wide
        if event.width <= 20:
            return
        if event.width != self._last_canvas_width:
            self._last_canvas_width = event.width
            content_width = min(event.width, self.MAX_CONTENT_WIDTH)
            left = max(0, (event.width - content_width) // 2)
            self._canvas.coords(self._win_id, left, 0)
            self._canvas.itemconfig(self._win_id, width=content_width)
            self._schedule_refresh()

    def _refresh_all_messages(self):
        self._refresh_after_id = None
        for msg in self._messages:
            if msg.winfo_exists():
                msg.refresh_height()
        self._on_inner_configure()

    def _schedule_refresh(self) -> None:
        if self._refresh_after_id is None:
            self._refresh_after_id = self.after_idle(self._refresh_all_messages)

    def _on_mousewheel(self, event):
        bbox = self._canvas.bbox("all")
        if not bbox:
            return "break"
        content_h = bbox[3] - bbox[1]
        canvas_h = self._canvas.winfo_height()
        if content_h <= canvas_h:
            return "break"
        if event.delta == 0:
            return "break"
        direction = -1 if event.delta > 0 else 1
        steps = max(1, abs(event.delta) // 120)
        self._canvas.yview_scroll(direction * steps * 2, "units")
        return "break"

    def _on_message_height_change(self):
        was_near_bottom = self._is_near_bottom()
        self._on_inner_configure()
        if was_near_bottom:
            self._scroll_to_bottom()

    def _is_near_bottom(self) -> bool:
        try:
            _, bottom = self._canvas.yview()
            return bottom >= 0.90
        except Exception:
            return True

    def _scroll_to_bottom(self):
        self._canvas.update_idletasks()
        self._on_inner_configure()
        self._canvas.yview_moveto(1.0)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_message(self, role: str, text: str = "",
                    sources: list[dict] | None = None,
                    sources_requested: bool = False) -> ChatMessage:
        """Add a new message bubble; return the widget for later updates."""
        self._msg_counter += 1
        msg = ChatMessage(
            self._inner, role=role, msg_id=self._msg_counter,
            on_height_change=self._on_message_height_change,
        )
        msg.pack(fill=tk.X, pady=2)
        self._bind_mousewheel(msg)
        if text:
            msg.set_text(text)
        if sources:
            msg.set_sources(sources, expand=sources_requested)
        self._messages.append(msg)
        self._scroll_to_bottom()
        return msg

    def remove_message(self, msg: ChatMessage) -> None:
        """Remove a message bubble (e.g. an unused streaming placeholder)."""
        if msg in self._messages:
            self._messages.remove(msg)
        try:
            msg.destroy()
        except Exception:
            pass
        self._on_inner_configure()

    def get_all(self) -> list[ChatMessage]:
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
            self._refresh_after_id = None
        super().destroy()


# ===========================================================================
# StatusBar — thin bottom bar
# ===========================================================================

class StatusBar(tk.Frame):
    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], height=42, **kw)
        self.pack_propagate(False)
        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X)
        self._var = tk.StringVar(value="Ready")
        self._lbl = tk.Label(
            self, textvariable=self._var,
            bg=C["bg_panel"], fg=C["text_dim"],
            font=("Segoe UI", 8), anchor="w", padx=16,
        )
        self._lbl.pack(side=tk.LEFT, fill=tk.Y)

        # Version label on right
        tk.Label(
            self, text=f"ZERO v{VERSION}",
            bg=C["bg_panel"], fg=C["text_dim"],
            font=("Segoe UI", 8), padx=16,
        ).pack(side=tk.RIGHT, fill=tk.Y)

    def set(self, text: str, colour: str = C["text_dim"]) -> None:
        self._var.set(text)
        self._lbl.configure(fg=colour)


# ===========================================================================
# SystemPanel — compact metrics side panel
# ===========================================================================

class SystemPanel(tk.Frame):
    """Compact, real-value CPU, memory, and battery meters."""

    def __init__(self, master, **kw):
        super().__init__(
            master, bg=C["bg_card"], padx=14, pady=10,
            highlightthickness=1, highlightbackground=C["border"], **kw,
        )
        self._values: dict[str, tk.StringVar] = {}
        self._bars: dict[str, tk.Canvas] = {}
        self._bar_fills: dict[str, int] = {}
        self._percentages: dict[str, float | None] = {}
        self._build()

    def _build(self):
        title = tk.Frame(self, bg=C["bg_card"])
        title.pack(fill=tk.X, pady=(0, 5))
        tk.Label(
            title, text="SYSTEM", bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 9, "bold"), anchor="w",
        ).pack(side=tk.LEFT)
        tk.Label(
            title, text="LIVE", bg=C["bg_card"], fg=C["cyan_dim"],
            font=("Segoe UI", 8), anchor="e",
        ).pack(side=tk.RIGHT)

        for key, label in (("cpu", "CPU"), ("ram", "RAM"), ("battery", "BATTERY")):
            self._add_row(key, label)

    def _add_row(self, key: str, label: str):
        row = tk.Frame(self, bg=C["bg_card"])
        row.pack(fill=tk.X, pady=(3, 2))
        tk.Label(
            row, text=label, bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 9), anchor="w",
        ).pack(side=tk.LEFT)
        value = tk.StringVar(value="—")
        tk.Label(
            row, textvariable=value, bg=C["bg_card"], fg=C["text_hi"],
            font=("Segoe UI", 9), anchor="e",
        ).pack(side=tk.RIGHT)
        bar = tk.Canvas(
            self, height=4, bg="#101A1F", highlightthickness=0, bd=0,
        )
        bar.pack(fill=tk.X, pady=(1, 0))
        fill_id = bar.create_rectangle(0, 0, 0, 4, fill=C["cyan"], outline="")
        bar.bind(
            "<Configure>",
            lambda event, metric=key: self._resize_bar(metric, event.width),
        )
        self._values[key] = value
        self._bars[key] = bar
        self._bar_fills[key] = fill_id
        self._percentages[key] = None

    def _resize_bar(self, key: str, width: int) -> None:
        percent = self._percentages.get(key)
        fill = self._bar_fills.get(key)
        bar = self._bars.get(key)
        if fill is None or bar is None:
            return
        extent = max(0, width) * (percent or 0) / 100
        bar.coords(fill, 0, 0, extent, 4)

    def _set_metric(
        self, key: str, value: float | None, color: str, unavailable: str = "—",
    ) -> None:
        self._percentages[key] = value
        if value is None:
            self._values[key].set(unavailable)
            self._bars[key].itemconfigure(self._bar_fills[key], fill=C["text_dim"])
        else:
            percentage = max(0.0, min(100.0, float(value)))
            self._percentages[key] = percentage
            self._values[key].set(f"{percentage:.0f}%")
            self._bars[key].itemconfigure(self._bar_fills[key], fill=color)
        self._resize_bar(key, self._bars[key].winfo_width())

    def update_metrics(self, m: dict):
        cpu = m.get("cpu_percent")
        cpu_color = C["ok"] if cpu is not None and cpu < 70 else (
            C["warn"] if cpu is not None and cpu < 90 else C["error"]
        )
        self._set_metric("cpu", cpu, cpu_color)

        ram = m.get("ram_percent")
        ram_color = C["ok"] if ram is not None and ram < 75 else (
            C["warn"] if ram is not None and ram < 90 else C["error"]
        )
        self._set_metric("ram", ram, ram_color)

        bat = m.get("battery_percent")
        charging = m.get("battery_charging")
        battery_color = C["ok"] if charging else (
            C["ok"] if bat is not None and bat > 20 else
            C["warn"] if bat is not None and bat > 10 else C["error"]
        )
        self._set_metric("battery", bat, battery_color, unavailable="N/A")


# ===========================================================================
# Secondary views
# ===========================================================================

class SystemMonitorView(tk.Frame):
    """Detailed live metrics view fed exclusively by SystemMonitor snapshots."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._metric_values: dict[str, tk.StringVar] = {}
        self._metric_details: dict[str, tk.StringVar] = {}
        self._metric_bars: dict[str, tk.Canvas] = {}
        self._metric_fills: dict[str, int] = {}
        self._metric_percentages: dict[str, float | None] = {}
        self._signal_values: dict[str, tk.StringVar] = {}
        self._signal_details: dict[str, tk.StringVar] = {}
        self._signal_labels: dict[str, tk.Label] = {}
        self._updated_var = tk.StringVar(value="Waiting for telemetry")
        self._build()

    def _build(self):
        header = tk.Frame(self, bg=C["bg_panel"])
        header.pack(fill=tk.X, padx=34, pady=(28, 18))
        title_block = tk.Frame(header, bg=C["bg_panel"])
        title_block.pack(side=tk.LEFT)
        tk.Label(
            title_block, text="INTELLIGENCE MONITOR", bg=C["bg_panel"],
            fg=C["cyan_dim"], font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title_block, text="System", bg=C["bg_panel"], fg=C["text_hi"],
            font=("Segoe UI", 25),
        ).pack(anchor="w", pady=(2, 0))
        tk.Label(
            header, textvariable=self._updated_var, bg=C["bg_panel"],
            fg=C["text_dim"], font=("Segoe UI", 9), anchor="e",
        ).pack(side=tk.RIGHT, anchor="s", pady=(0, 8))

        content = tk.Frame(self, bg=C["bg_panel"])
        content.pack(fill=tk.BOTH, expand=True, padx=26, pady=(0, 24))
        for column in range(3):
            content.grid_columnconfigure(column, weight=1, uniform="metric")
        for key, title in (
            ("cpu", "PROCESSOR"),
            ("ram", "MEMORY"),
            ("battery", "BATTERY"),
        ):
            self._build_metric_card(content, key, title)

        signals = tk.Frame(content, bg=C["bg_panel"])
        signals.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(14, 0))
        for column in range(3):
            signals.grid_columnconfigure(column, weight=1, uniform="signal")
        for column, (key, title) in enumerate((
            ("network", "NETWORK"),
            ("ollama", "OLLAMA CONNECTION"),
            ("model", "ACTIVE MODEL"),
        )):
            self._build_signal_card(signals, key, title, column)

    def _build_metric_card(self, parent, key: str, title: str) -> None:
        card = tk.Frame(
            parent, bg=C["bg_card"], padx=16, pady=14,
            highlightthickness=1, highlightbackground=C["border"],
        )
        card.grid(row=0, column=len(self._metric_values), sticky="nsew", padx=7)
        tk.Label(
            card, text=title, bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X)
        value = tk.StringVar(value="—")
        tk.Label(
            card, textvariable=value, bg=C["bg_card"], fg=C["text_hi"],
            font=("Segoe UI", 25), anchor="w",
        ).pack(fill=tk.X, pady=(7, 0))
        detail = tk.StringVar(value="Waiting for telemetry")
        tk.Label(
            card, textvariable=detail, bg=C["bg_card"], fg=C["text_dim"],
            font=("Segoe UI", 9), anchor="w",
        ).pack(fill=tk.X, pady=(2, 12))
        bar = tk.Canvas(
            card, height=5, bg="#101A1F", highlightthickness=0, bd=0,
        )
        bar.pack(fill=tk.X)
        fill = bar.create_rectangle(0, 0, 0, 5, fill=C["cyan"], outline="")
        bar.bind(
            "<Configure>",
            lambda event, item=key: self._resize_metric_bar(item, event.width),
        )
        self._metric_values[key] = value
        self._metric_details[key] = detail
        self._metric_bars[key] = bar
        self._metric_fills[key] = fill
        self._metric_percentages[key] = None

    def _build_signal_card(self, parent, key: str, title: str, column: int) -> None:
        card = tk.Frame(
            parent, bg=C["bg_card"], padx=15, pady=13,
            highlightthickness=1, highlightbackground=C["border"],
        )
        card.grid(row=0, column=column, sticky="nsew", padx=7)
        tk.Label(
            card, text=title, bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X)
        value = tk.StringVar(value="—")
        status_label = tk.Label(
            card, textvariable=value, bg=C["bg_card"], fg=C["text_hi"],
            font=("Segoe UI", 13, "bold"), anchor="w",
        )
        status_label.pack(fill=tk.X, pady=(8, 2))
        detail = tk.StringVar(value="Waiting for telemetry")
        detail_label = tk.Label(
            card, textvariable=detail, bg=C["bg_card"], fg=C["text_dim"],
            font=("Segoe UI", 8), anchor="w",
        )
        detail_label.pack(fill=tk.X)
        detail_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(
                wraplength=max(100, event.width - 12),
            ),
        )
        self._signal_values[key] = value
        self._signal_details[key] = detail
        self._signal_labels[key] = status_label

    def _resize_metric_bar(self, key: str, width: int) -> None:
        fill = self._metric_fills.get(key)
        bar = self._metric_bars.get(key)
        if fill is None or bar is None:
            return
        percentage = self._metric_percentages.get(key)
        extent = max(0, width) * (percentage or 0) / 100
        bar.coords(fill, 0, 0, extent, 5)

    def _set_metric(
        self, key: str, value: float | None, detail: str, color: str,
        unavailable: str = "—",
    ) -> None:
        self._metric_percentages[key] = value
        if value is None:
            self._metric_values[key].set(unavailable)
            self._metric_details[key].set(detail)
            self._metric_bars[key].itemconfigure(
                self._metric_fills[key], fill=C["text_dim"],
            )
        else:
            percentage = max(0.0, min(100.0, float(value)))
            self._metric_percentages[key] = percentage
            self._metric_values[key].set(f"{percentage:.0f}%")
            self._metric_details[key].set(detail)
            self._metric_bars[key].itemconfigure(
                self._metric_fills[key], fill=color,
            )
        self._resize_metric_bar(key, self._metric_bars[key].winfo_width())

    @staticmethod
    def _load_color(value: float | None, warning: float, critical: float) -> str:
        if value is None:
            return C["text_dim"]
        if value >= critical:
            return C["error"]
        if value >= warning:
            return C["warn"]
        return C["cyan"]

    def _set_signal(self, key: str, value: str, detail: str, color: str) -> None:
        self._signal_values[key].set(value)
        self._signal_details[key].set(detail)
        self._signal_labels[key].configure(fg=color)

    def update_metrics(self, metrics: dict) -> None:
        cpu = metrics.get("cpu_percent")
        self._set_metric(
            "cpu", cpu, "Processor load" if cpu is not None else "Unavailable",
            self._load_color(cpu, 70, 90),
        )

        ram = metrics.get("ram_percent")
        used = metrics.get("ram_used_gb")
        total = metrics.get("ram_total_gb")
        if used is not None and total is not None:
            available = max(0.0, float(total) - float(used))
            ram_detail = f"{float(used):.1f} GB used · {available:.1f} GB available"
        else:
            ram_detail = "Memory telemetry unavailable"
        self._set_metric("ram", ram, ram_detail, self._load_color(ram, 75, 90))

        battery = metrics.get("battery_percent")
        charging = metrics.get("battery_charging")
        battery_detail = (
            "Charging" if charging is True else
            "On battery" if charging is False else
            "Power status unavailable"
        )
        battery_color = C["text_dim"] if battery is None else (
            C["error"] if battery <= 15 else
            C["warn"] if battery <= 30 else C["ok"]
        )
        if charging is True:
            battery_color = C["ok"]
        self._set_metric(
            "battery", battery, battery_detail, battery_color, unavailable="N/A",
        )

        network = metrics.get("network_connected")
        if network is True:
            self._set_signal(
                "network", "INTERFACE UP",
                "At least one network interface is active", C["ok"],
            )
        elif network is False:
            self._set_signal(
                "network", "OFFLINE",
                "No active network interfaces detected", C["error"],
            )
        else:
            self._set_signal(
                "network", "UNAVAILABLE",
                "Network interface status unavailable", C["text_dim"],
            )

        provider = str(config.get("ai.provider", "none")).lower()
        if provider == "ollama":
            ollama = metrics.get("ollama_ok")
            state = "CONNECTED" if ollama is True else (
                "OFFLINE" if ollama is False else "CHECKING"
            )
            detail = str(config.get("ai.ollama_host", "Ollama endpoint unavailable"))
            status_color = C["ok"] if ollama is True else (
                C["error"] if ollama is False else C["warn"]
            )
        elif provider == "none":
            state, detail = "NOT CONFIGURED", "Select an AI provider in configuration"
            status_color = C["text_dim"]
        else:
            state, detail = "NOT SELECTED", f"Current provider: {provider.upper()}"
            status_color = C["cyan"]
        self._set_signal("ollama", state, detail, status_color)

        model = metrics.get("ollama_model") or config.get("ai.model", "")
        self._set_signal(
            "model", str(model) if model else "NOT CONFIGURED",
            f"Provider: {provider.upper()}" if provider != "none"
            else "No model is configured",
            C["cyan"] if model else C["text_dim"],
        )
        self._updated_var.set(f"Updated {time.strftime('%H:%M:%S')}")


class HistoryView(tk.Frame):
    """Conversation library backed by the existing persisted conversation turns."""

    def __init__(self, master, on_open, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._on_open = on_open
        self._turns = []
        self._selected = False
        self._search_var = tk.StringVar()
        self._build()

    def _build(self):
        header = tk.Frame(self, bg=C["bg_panel"])
        header.pack(fill=tk.X, padx=34, pady=(28, 18))
        tk.Label(
            header, text="CONVERSATION LIBRARY", bg=C["bg_panel"],
            fg=C["cyan_dim"], font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        title_row = tk.Frame(header, bg=C["bg_panel"])
        title_row.pack(fill=tk.X, pady=(2, 0))
        tk.Label(
            title_row, text="Chat History", bg=C["bg_panel"],
            fg=C["text_hi"], font=("Segoe UI", 25),
        ).pack(side=tk.LEFT)
        self._count_var = tk.StringVar(value="0 SAVED")
        tk.Label(
            title_row, textvariable=self._count_var, bg=C["bg_card"],
            fg=C["text_mid"], font=("Segoe UI", 8, "bold"),
            padx=10, pady=5,
        ).pack(side=tk.RIGHT, anchor="s", pady=(0, 6))
        tk.Label(
            header, text="Your locally persisted conversation, searchable and ready to reopen.",
            bg=C["bg_panel"], fg=C["text_dim"], font=("Segoe UI", 9),
        ).pack(anchor="w", pady=(4, 0))

        search = tk.Frame(
            self, bg=C["bg_input"], padx=12, pady=2,
            highlightthickness=1, highlightbackground=C["border"],
        )
        search.pack(fill=tk.X, padx=34, pady=(0, 15))
        ActionIcon(
            search, "search", C["cyan_dim"], bg=C["bg_input"],
        ).pack(side=tk.LEFT, padx=(0, 5))
        entry = tk.Entry(
            search, textvariable=self._search_var, bg=C["bg_input"],
            fg=C["text_hi"], insertbackground=C["cyan"], relief=tk.FLAT,
            bd=0, font=("Segoe UI", 10),
        )
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=9)
        self._search_var.trace_add("write", lambda *_: self._render())

        content = tk.Frame(self, bg=C["bg_panel"])
        content.pack(fill=tk.BOTH, expand=True, padx=27, pady=(0, 25))
        content.grid_columnconfigure(0, weight=5, uniform="history")
        content.grid_columnconfigure(1, weight=7, uniform="history")
        content.grid_rowconfigure(0, weight=1)
        self._results_card = tk.Frame(
            content, bg=C["bg_card"], padx=12, pady=12,
            highlightthickness=1, highlightbackground=C["border"],
        )
        self._results_card.grid(row=0, column=0, sticky="nsew", padx=7)
        tk.Label(
            self._results_card, text="SAVED CONVERSATIONS",
            bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X, padx=4, pady=(2, 10))
        self._results = tk.Frame(self._results_card, bg=C["bg_card"])
        self._results.pack(fill=tk.BOTH, expand=True)
        self._preview_card = tk.Frame(
            content, bg=C["bg_card"], padx=20, pady=18,
            highlightthickness=1, highlightbackground=C["border"],
        )
        self._preview_card.grid(row=0, column=1, sticky="nsew", padx=7)
        self._render()

    def set_turns(self, turns) -> None:
        self._turns = list(turns)
        self._selected = bool(self._turns)
        self._render()

    def _record(self) -> dict | None:
        if not self._turns:
            return None
        first_user = next(
            (str(turn.content).strip() for turn in self._turns if turn.role == "user"),
            "",
        )
        last_assistant = next(
            (str(turn.content).strip() for turn in reversed(self._turns)
             if turn.role == "assistant"),
            "",
        )
        title = first_user.splitlines()[0] if first_user else "Conversation"
        if len(title) > 58:
            title = title[:55].rstrip() + "…"
        preview = last_assistant or str(self._turns[-1].content).strip()
        if len(preview) > 180:
            preview = preview[:177].rstrip() + "…"
        transcript = "\n".join(str(turn.content) for turn in self._turns)
        stamp = max(float(turn.timestamp) for turn in self._turns)
        return {
            "title": title,
            "preview": preview or "No message preview available.",
            "transcript": transcript,
            "timestamp": stamp,
            "turn_count": len(self._turns),
        }

    def _render(self) -> None:
        for child in self._results.winfo_children():
            child.destroy()
        for child in self._preview_card.winfo_children():
            child.destroy()

        record = self._record()
        query = self._search_var.get().strip().casefold()
        if record is None:
            self._count_var.set("0 SAVED")
            self._show_empty(
                self._results, "No saved conversations",
                "Send a message to create a conversation in local history.",
            )
            self._show_empty(
                self._preview_card, "Nothing selected",
                "Saved conversation details will appear here.",
            )
            return
        if query and query not in (
            record["title"] + "\n" + record["preview"] + "\n" + record["transcript"]
        ).casefold():
            self._count_var.set("0 MATCHES")
            self._show_empty(
                self._results, "No matches",
                "Try another word from the conversation.",
            )
            self._show_empty(
                self._preview_card, "No conversation selected",
                "Clear the search to return to the saved conversation.",
            )
            return

        self._count_var.set("1 SAVED")
        self._selected = True
        self._render_result(record)
        self._render_preview(record)

    def _show_empty(self, parent, title: str, message: str) -> None:
        tk.Label(
            parent, text=title, bg=C["bg_card"], fg=C["text_hi"],
            font=("Segoe UI", 12, "bold"), anchor="w",
        ).pack(anchor="w", pady=(8, 5))
        message_label = tk.Label(
            parent, text=message, bg=C["bg_card"], fg=C["text_dim"],
            font=("Segoe UI", 9), anchor="w", justify=tk.LEFT,
            wraplength=320,
        )
        message_label.pack(anchor="w", fill=tk.X)
        message_label.bind(
            "<Configure>",
            lambda event: event.widget.configure(
                wraplength=max(100, event.width - 12),
            ),
        )

    def _render_result(self, record: dict) -> None:
        card = tk.Frame(
            self._results, bg=C["bg_input"], padx=12, pady=12,
            highlightthickness=1, highlightbackground=C["border_hi"],
        )
        card.pack(fill=tk.X, pady=(0, 8))
        tk.Frame(card, bg=C["cyan"], width=2).pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
        body = tk.Frame(card, bg=C["bg_input"])
        body.pack(side=tk.LEFT, fill=tk.X, expand=True)
        title_label = tk.Label(
            body, text=record["title"], bg=C["bg_input"], fg=C["text_hi"],
            font=("Segoe UI", 10, "bold"), anchor="w", justify=tk.LEFT,
            wraplength=260,
        )
        title_label.pack(fill=tk.X)
        title_label.bind("<Configure>", self._fit_wrap)
        preview_label = tk.Label(
            body, text=record["preview"], bg=C["bg_input"], fg=C["text_mid"],
            font=("Segoe UI", 8), anchor="w", justify=tk.LEFT, wraplength=260,
        )
        preview_label.pack(fill=tk.X, pady=(5, 8))
        preview_label.bind("<Configure>", self._fit_wrap)
        stamp = time.strftime(
            "%b %d, %Y  ·  %H:%M", time.localtime(record["timestamp"]),
        )
        tk.Label(
            body, text=f"{stamp}  ·  {record['turn_count']} turns",
            bg=C["bg_input"], fg=C["text_dim"], font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X)
        for widget in (card, body, *body.winfo_children()):
            widget.bind("<Button-1>", lambda _event: self._select())

    def _select(self) -> None:
        self._selected = True
        record = self._record()
        if record is not None:
            self._render()

    def _render_preview(self, record: dict) -> None:
        card = self._preview_card
        tk.Label(
            card, text="SELECTED CONVERSATION", bg=C["bg_card"],
            fg=C["cyan_dim"], font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X)
        title_label = tk.Label(
            card, text=record["title"], bg=C["bg_card"], fg=C["text_hi"],
            font=("Segoe UI", 17), anchor="w", justify=tk.LEFT, wraplength=480,
        )
        title_label.pack(fill=tk.X, pady=(8, 4))
        title_label.bind("<Configure>", self._fit_wrap)
        stamp = time.strftime(
            "%B %d, %Y  ·  %H:%M", time.localtime(record["timestamp"]),
        )
        tk.Label(
            card, text=f"{stamp}  ·  {record['turn_count']} turns",
            bg=C["bg_card"], fg=C["text_dim"], font=("Segoe UI", 8),
        ).pack(anchor="w")
        tk.Frame(card, bg=C["border"], height=1).pack(fill=tk.X, pady=15)
        tk.Label(
            card, text="LATEST RESPONSE", bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X)
        preview_label = tk.Label(
            card, text=record["preview"], bg=C["bg_card"], fg=C["text_mid"],
            font=("Segoe UI", 10), anchor="nw", justify=tk.LEFT,
            wraplength=480,
        )
        preview_label.pack(fill=tk.X, pady=(7, 14))
        preview_label.bind("<Configure>", self._fit_wrap)
        tk.Button(
            card, text="Open conversation", command=self._on_open,
            bg=C["cyan_glow"], fg=C["cyan"],
            activebackground=C["cyan_dim"], activeforeground=C["text_hi"],
            relief=tk.FLAT, bd=0, padx=15, pady=9,
            font=("Segoe UI", 9, "bold"), cursor="hand2",
        ).pack(anchor="w")

    @staticmethod
    def _fit_wrap(event) -> None:
        event.widget.configure(wraplength=max(100, event.width - 12))


class SettingsView(tk.Frame):
    """Read-only control centre showing settings the application actually uses."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._connection_var = tk.StringVar(value="Checking")
        self._model_var = tk.StringVar(
            value=str(config.get("ai.model", "")) or "Not configured",
        )
        self._build()

    def _build(self):
        header = tk.Frame(self, bg=C["bg_panel"])
        header.pack(fill=tk.X, padx=34, pady=(26, 15))
        tk.Label(
            header, text="ZERO CONTROL CENTRE", bg=C["bg_panel"],
            fg=C["cyan_dim"], font=("Segoe UI", 8, "bold"),
        ).pack(anchor="w")
        tk.Label(
            header, text="Settings", bg=C["bg_panel"], fg=C["text_hi"],
            font=("Segoe UI", 25),
        ).pack(anchor="w", pady=(2, 0))

        grid = tk.Frame(self, bg=C["bg_panel"])
        grid.pack(fill=tk.BOTH, expand=True, padx=27, pady=(0, 12))
        grid.grid_columnconfigure(0, weight=1, uniform="settings")
        grid.grid_columnconfigure(1, weight=1, uniform="settings")
        provider = str(config.get("ai.provider", "none")).upper()
        host = str(config.get("ai.ollama_host", "Not configured"))
        self._section(
            grid, "AI PROVIDER", 0, 0,
            (
                ("Provider", provider if provider != "NONE" else "Not configured"),
                ("Connection", self._connection_var),
                ("Model", self._model_var),
                ("Ollama host", host),
            ),
        )
        self._section(
            grid, "PERFORMANCE", 0, 1,
            (
                ("Context window", f"{config.get('ai.num_ctx', 2048)} tokens"),
                ("Response limit", f"{config.get('ai.max_tokens', 512)} tokens"),
                ("Streaming", self._enabled(config.get("ai.stream", True))),
                ("Model preloading", self._enabled(config.get("ai.preload_model", True))),
                ("Keep alive", str(config.get("ai.keep_alive", "30m"))),
            ),
        )
        persisted = context_manager.conversation._path is not None
        self._section(
            grid, "APPLICATION PREFERENCES", 1, 0,
            (
                ("Conversation history", "Saved locally" if persisted else "Session only"),
                ("Tool status", self._enabled(config.get("ui.show_tool_status", True))),
                ("Thinking indicator", self._enabled(config.get("ui.show_thinking", False))),
                ("Stored turn limit", f"{config.get('memory.max_conversation_turns', 50)} turns"),
            ),
        )
        self._section(
            grid, "APPEARANCE & SHORTCUTS", 1, 1,
            (
                ("Theme", "ZERO Dark"),
                ("Motion", "Reduced" if _prefers_reduced_motion() else "Standard"),
                ("Custom themes", "Unavailable"),
                ("Focus shortcut", "Ctrl+Space"),
                ("Version", f"v{VERSION}"),
            ),
        )

        notice = tk.Frame(
            self, bg=C["bg_card"], padx=14, pady=10,
            highlightthickness=1, highlightbackground=C["border"],
        )
        notice.pack(fill=tk.X, padx=34, pady=(0, 17))
        tk.Label(
            notice,
            text=f"Read-only settings · Edit {config._path} and restart ZERO to apply changes.",
            bg=C["bg_card"], fg=C["text_dim"], font=("Segoe UI", 8),
            anchor="w", justify=tk.LEFT, wraplength=900,
        ).pack(fill=tk.X)

    @staticmethod
    def _enabled(value) -> str:
        return "Enabled" if bool(value) else "Disabled"

    def _section(self, parent, title: str, row: int, column: int, items) -> None:
        card = tk.Frame(
            parent, bg=C["bg_card"], padx=15, pady=12,
            highlightthickness=1, highlightbackground=C["border"],
        )
        card.grid(row=row, column=column, sticky="nsew", padx=7, pady=7)
        tk.Label(
            card, text=title, bg=C["bg_card"], fg=C["cyan_dim"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X, pady=(0, 7))
        for label, value in items:
            line = tk.Frame(card, bg=C["bg_card"])
            line.pack(fill=tk.X, pady=2)
            tk.Label(
                line, text=label, bg=C["bg_card"], fg=C["text_dim"],
                font=("Segoe UI", 8), anchor="w",
            ).pack(side=tk.LEFT)
            tk.Label(
                line, textvariable=value if isinstance(value, tk.Variable) else None,
                text="" if isinstance(value, tk.Variable) else str(value),
                bg=C["bg_card"], fg=C["text_hi"], font=("Segoe UI", 8),
                anchor="e", justify=tk.RIGHT, wraplength=260,
            ).pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(8, 0))

    def update_connection(self, status: str, model: str) -> None:
        self._connection_var.set(status)
        self._model_var.set(model or "Not configured")


class AboutView(tk.Frame):
    """Product information page using ZERO's shared dark visual language."""

    def __init__(self, master, **kw):
        super().__init__(master, bg=C["bg_panel"], **kw)
        self._build()

    def _build(self):
        content = tk.Frame(self, bg=C["bg_panel"])
        content.pack(fill=tk.BOTH, expand=True, padx=34, pady=20)
        content.grid_columnconfigure(0, weight=1)
        content.grid_rowconfigure(0, weight=1)
        content.grid_rowconfigure(2, weight=1)
        body = tk.Frame(content, bg=C["bg_panel"])
        body.grid(row=1, column=0, sticky="ew")
        mark = tk.Canvas(
            body, width=82, height=82, bg=C["bg_panel"],
            highlightthickness=0,
        )
        mark.pack(pady=(0, 9))
        mark.create_oval(9, 9, 73, 73, outline=C["cyan_dim"], width=1)
        mark.create_oval(15, 15, 67, 67, outline=C["cyan"], width=1)
        mark.create_oval(24, 24, 58, 58, outline=C["border_hi"], width=1)
        mark.create_oval(38, 38, 44, 44, fill=C["cyan"], outline="")

        tk.Label(
            body, text="Z  E  R  O", bg=C["bg_panel"], fg=C["text_hi"],
            font=("Segoe UI", 28),
        ).pack()
        tk.Label(
            body, text=f"PERSONAL INTELLIGENCE  ·  v{VERSION}",
            bg=C["bg_panel"], fg=C["cyan_dim"], font=("Segoe UI", 8, "bold"),
        ).pack(pady=(3, 10))
        tk.Label(
            body,
            text=(
                "A local-first Windows AI assistant for conversation, "
                "research and everyday tasks."
            ),
            bg=C["bg_panel"], fg=C["text_mid"], font=("Segoe UI", 10),
            justify=tk.CENTER, wraplength=650,
        ).pack(pady=(0, 18))

        details = tk.Frame(body, bg=C["bg_panel"])
        details.pack(fill=tk.X)
        details.grid_columnconfigure(0, weight=1, uniform="about")
        details.grid_columnconfigure(1, weight=1, uniform="about")
        provider = str(config.get("ai.provider", "none")).upper()
        model = str(config.get("ai.model", "")) or "Not configured"
        self._info_card(
            details, "AI ENGINE", 0, 0,
            (("Provider", provider if provider != "NONE" else "Not configured"),
             ("Model", model)),
        )
        self._info_card(
            details, "BUILT WITH", 0, 1,
            (( "Interface", "Python · Tkinter"),
             ("Runtime", f"Python {platform.python_version()} · Tcl/Tk {tk.TkVersion}"),
             ("Platform", platform.system())),
        )
        tk.Label(
            body, text="Conversation data is stored locally in your ZERO profile.",
            bg=C["bg_panel"], fg=C["text_dim"], font=("Segoe UI", 8),
        ).pack(pady=(14, 0))

    @staticmethod
    def _info_card(parent, title: str, row: int, column: int, items) -> None:
        card = tk.Frame(
            parent, bg=C["bg_card"], padx=15, pady=12,
            highlightthickness=1, highlightbackground=C["border"],
        )
        card.grid(row=row, column=column, sticky="nsew", padx=7)
        tk.Label(
            card, text=title, bg=C["bg_card"], fg=C["cyan_dim"],
            font=("Segoe UI", 8, "bold"), anchor="w",
        ).pack(fill=tk.X, pady=(0, 7))
        for label, value in items:
            tk.Label(
                card, text=label.upper(), bg=C["bg_card"], fg=C["text_dim"],
                font=("Segoe UI", 7, "bold"), anchor="w",
            ).pack(fill=tk.X, pady=(3, 0))
            tk.Label(
                card, text=value, bg=C["bg_card"], fg=C["text_hi"],
                font=("Segoe UI", 9), anchor="w", justify=tk.LEFT,
                wraplength=330,
            ).pack(fill=tk.X)


# ===========================================================================
# NavBar — left vertical navigation
# ===========================================================================

class NavIcon(tk.Canvas):
    """Small, crisp vector icon that stays consistent across Windows fonts."""

    def __init__(
        self, master, icon: str, color: str, bg: str = C["bg_deep"], **kw,
    ):
        super().__init__(
            master, width=24, height=24, bg=bg,
            highlightthickness=0, bd=0, **kw,
        )
        self._icon = icon
        self.set_color(color)

    def set_color(self, color: str) -> None:
        self.delete("all")
        line_style = {
            "fill": color,
            "width": 1.6,
            "capstyle": tk.ROUND,
            "joinstyle": tk.ROUND,
        }
        outline_style = {
            "fill": "",
            "outline": color,
            "width": 1.6,
        }
        if self._icon in ("new_chat", "chat"):
            self.create_line(
                5, 5, 19, 5, 19, 15, 12, 15, 8, 19, 8, 15, 5, 15, 5, 5,
                smooth=True, **line_style,
            )
            if self._icon == "new_chat":
                self.create_line(12, 7, 12, 13, **line_style)
                self.create_line(9, 10, 15, 10, **line_style)
            else:
                for x in (9, 12, 15):
                    self.create_oval(
                        x - 0.7, 9.3, x + 0.7, 10.7,
                        fill=color, outline="",
                    )
        elif self._icon == "history":
            self.create_oval(4, 4, 20, 20, **outline_style)
            self.create_line(12, 7, 12, 12, 16, 14, **line_style)
            self.create_line(5, 7, 3.5, 4.5, **line_style)
        elif self._icon == "status":
            self.create_rectangle(4, 5, 20, 16, **outline_style)
            self.create_line(9, 20, 15, 20, **line_style)
            self.create_line(12, 16, 12, 20, **line_style)
            self.create_line(7, 12, 10, 9, 12, 12, 16, 8, **line_style)
        elif self._icon == "settings":
            self.create_oval(8, 8, 16, 16, **outline_style)
            for x1, y1, x2, y2 in (
                (12, 3, 12, 7), (12, 17, 12, 21),
                (3, 12, 7, 12), (17, 12, 21, 12),
                (5.6, 5.6, 8.4, 8.4), (15.6, 15.6, 18.4, 18.4),
                (5.6, 18.4, 8.4, 15.6), (15.6, 8.4, 18.4, 5.6),
            ):
                self.create_line(x1, y1, x2, y2, **line_style)
        else:
            self.create_oval(4, 4, 20, 20, **outline_style)
            self.create_oval(11.2, 7.2, 12.8, 8.8, fill=color, outline="")
            self.create_line(12, 11, 12, 16, **line_style)


class NavBar(tk.Frame):
    ITEMS = [
        ("new_chat", "New Chat"),
        ("chat", "Chat"),
        ("history", "Chat History"),
        ("status", "System"),
        ("settings", "Settings"),
        ("about", "About"),
    ]

    def __init__(self, master, on_select, **kw):
        super().__init__(master, bg=C["bg_deep"], width=218, **kw)
        self.pack_propagate(False)
        self._on_select = on_select
        self._buttons: dict[str, tk.Frame] = {}
        self._icons: dict[str, NavIcon] = {}
        self._labels: dict[str, tk.Label] = {}
        self._rails: dict[str, tk.Frame] = {}
        self._active = "new_chat"
        self._collapsed = False
        self._build()

    def _build(self):
        logo = tk.Frame(self, bg=C["bg_deep"], height=164)
        logo.pack(fill=tk.X)
        logo.pack_propagate(False)
        emblem = tk.Canvas(
            logo, width=48, height=48, bg=C["bg_deep"], highlightthickness=0,
        )
        emblem.pack(pady=(24, 8))
        emblem.create_oval(5, 5, 43, 43, outline=C["cyan_dim"], width=1)
        emblem.create_oval(10, 10, 38, 38, outline=C["cyan"], width=1)
        emblem.create_arc(
            7, 7, 41, 41, start=30, extent=115, style=tk.ARC,
            outline=C["text_hi"], width=1,
        )
        self._logo_label = tk.Label(
            logo, text="Z E R O", bg=C["bg_deep"], fg=C["text_hi"],
            font=("Segoe UI", 19, "bold"), anchor="center",
        )
        self._logo_label.pack()
        self._logo_subtitle = tk.Label(
            logo, text="PERSONAL INTELLIGENCE", bg=C["bg_deep"],
            fg=C["text_dim"], font=("Segoe UI", 7, "bold"), anchor="center",
        )
        self._logo_subtitle.pack(pady=(3, 0))

        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X)

        for key, label in self.ITEMS:
            btn = tk.Frame(self, bg=C["bg_deep"], height=50, cursor="hand2")
            btn.pack(fill=tk.X)
            btn.pack_propagate(False)
            rail = tk.Frame(btn, bg=C["bg_deep"], width=2)
            rail.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))
            icon_canvas = NavIcon(
                btn, icon=key, color=C["text_mid"], cursor="hand2",
            )
            icon_canvas.pack(side=tk.LEFT, padx=(4, 10))
            label_lbl = tk.Label(
                btn, text=label, bg=C["bg_deep"], fg=C["text_mid"],
                font=("Segoe UI", 10), anchor="w", cursor="hand2",
            )
            label_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)
            btn.bind("<Button-1>", lambda e, k=key: self._click(k))
            icon_canvas.bind("<Button-1>", lambda e, k=key: self._click(k))
            label_lbl.bind("<Button-1>", lambda e, k=key: self._click(k))
            for widget in (btn, icon_canvas, label_lbl):
                widget.bind("<Enter>", lambda e, k=key: self._set_hover(k, True))
                widget.bind("<Leave>", lambda e, k=key: self._set_hover(k, False))
            self._buttons[key] = btn
            self._icons[key] = icon_canvas
            self._labels[key] = label_lbl
            self._rails[key] = rail

        self._connection_card = tk.Frame(
            self, bg=C["bg_card"], padx=12, pady=10,
            highlightthickness=1, highlightbackground=C["border"],
        )
        self._connection_card.pack(side=tk.BOTTOM, fill=tk.X, padx=12, pady=(0, 10))
        connection_top = tk.Frame(self._connection_card, bg=C["bg_card"])
        connection_top.pack(fill=tk.X)
        self._connection_dot = tk.Canvas(
            connection_top, width=12, height=12,
            bg=C["bg_card"], highlightthickness=0,
        )
        self._connection_dot.pack(side=tk.LEFT, padx=(0, 6))
        self._connection_dot.create_oval(
            3, 3, 9, 9, fill=C["text_dim"], outline="",
        )
        self._connection_var = tk.StringVar(value="CHECKING")
        tk.Label(
            connection_top, textvariable=self._connection_var,
            bg=C["bg_card"], fg=C["text_mid"], font=("Segoe UI", 8),
            anchor="w",
        ).pack(side=tk.LEFT, fill=tk.X, expand=True)
        self._model_var = tk.StringVar(value="")
        tk.Label(
            self._connection_card, textvariable=self._model_var,
            bg=C["bg_card"], fg=C["text_dim"], font=("Segoe UI", 8),
            anchor="w",
        ).pack(fill=tk.X, padx=(16, 0), pady=(3, 0))
        self.update_connection(None, config.get("ai.model", ""))

        toggle = tk.Label(
            self, text="Collapse", bg=C["bg_deep"], fg=C["text_dim"],
            font=("Segoe UI", 8), pady=8, cursor="hand2",
        )
        toggle.pack(side=tk.BOTTOM, fill=tk.X)
        toggle.bind("<Button-1>", lambda e: self.toggle())
        self._toggle_label = toggle

        self._set_active("new_chat")

    def _set_hover(self, key: str, hovering: bool) -> None:
        if key == self._active:
            return
        color = C["bg_card"] if hovering else C["bg_deep"]
        self._buttons[key].configure(bg=color)
        self._icons[key].configure(bg=color)
        self._icons[key].set_color(C["cyan_dim"] if hovering else C["text_mid"])
        self._labels[key].configure(bg=color)
        self._rails[key].configure(bg=C["border_hi"] if hovering else C["bg_deep"])

    def _click(self, key: str):
        self._set_active(key)
        self._on_select(key)

    def _set_active(self, key: str):
        self._active = key
        for item, button in self._buttons.items():
            active = item == key
            background = C["bg_card"] if active else C["bg_deep"]
            foreground = C["cyan"] if active else C["text_mid"]
            button.configure(bg=background)
            self._icons[item].configure(bg=background)
            self._icons[item].set_color(foreground)
            self._labels[item].configure(bg=background, fg=C["text_hi"] if active else C["text_mid"])
            self._rails[item].configure(bg=C["cyan"] if active else C["bg_deep"])

    def update_connection(self, ok: bool | None, model: str = "") -> None:
        provider = str(config.get("ai.provider", "none")).lower()
        if provider == "ollama":
            if ok is True:
                status, color = "OLLAMA CONNECTED", C["ok"]
            elif ok is False:
                status, color = "OLLAMA OFFLINE", C["error"]
            else:
                status, color = "CHECKING OLLAMA", C["text_dim"]
            detail = model or config.get("ai.model", "")
        elif provider == "none":
            status, color = "AI NOT CONFIGURED", C["text_dim"]
            detail = "Set provider in ZERO config"
        else:
            status, color = f"{provider.upper()} SELECTED", C["text_mid"]
            detail = model or config.get("ai.model", "")
        self._connection_var.set(status)
        self._connection_dot.delete("all")
        self._connection_dot.create_oval(3, 3, 9, 9, fill=color, outline="")
        self._model_var.set(detail)

    def toggle(self):
        self._collapsed = not self._collapsed
        if self._collapsed:
            self.configure(width=64)
            self._logo_label.configure(text="Z")
            self._logo_subtitle.pack_forget()
            self._connection_card.pack_forget()
            self._toggle_label.configure(text="Expand")
            for item, _label in self.ITEMS:
                self._labels[item].pack_forget()
                self._icons[item].pack_configure(padx=0)
        else:
            self.configure(width=218)
            self._logo_label.configure(text="Z E R O")
            self._logo_subtitle.pack(pady=(3, 0))
            self._connection_card.pack(
                side=tk.BOTTOM, fill=tk.X, padx=12, pady=(0, 10),
                before=self._toggle_label,
            )
            self._toggle_label.configure(text="Collapse")
            for item, label in self.ITEMS:
                self._icons[item].pack_configure(padx=(4, 10))
                self._labels[item].configure(text=label)
                self._labels[item].pack(side=tk.LEFT, fill=tk.X, expand=True)


# ===========================================================================
# ComposerBar — message input area
# ===========================================================================

class ComposerBar(tk.Frame):
    """Text input + Send button at the bottom of the chat view."""

    def __init__(self, master, on_send, **kw):
        super().__init__(master, bg=C["bg_deep"], **kw)
        self._on_send = on_send
        self._busy    = False
        self._placeholder_text = "Ask ZERO anything..."
        self._build()

    def _build(self):
        tk.Frame(self, bg=C["border"], height=1).pack(fill=tk.X)
        bar = tk.Frame(self, bg=C["bg_deep"])
        bar.pack(fill=tk.X, padx=44, pady=(9, 8))

        guide = tk.Frame(bar, bg=C["bg_deep"])
        guide.pack(fill=tk.X, pady=(0, 7))
        tk.Label(
            guide, text="MESSAGE ZERO",
            bg=C["bg_deep"], fg=C["text_mid"],
            font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT)
        tk.Label(
            guide, text="ENTER TO SEND   ·   SHIFT + ENTER FOR A NEW LINE",
            bg=C["bg_deep"], fg=C["text_dim"],
            font=("Segoe UI", 7),
        ).pack(side=tk.RIGHT)

        outer = tk.Frame(
            bar, bg=C["bg_input"], padx=5, pady=4,
            highlightthickness=1, highlightbackground=C["border"],
            highlightcolor=C["cyan_dim"],
        )
        outer.pack(fill=tk.X, expand=True)

        self._text = tk.Text(
            outer,
            height=2, bg=C["bg_input"], fg=C["text_hi"],
            insertbackground=C["cyan"],
            relief=tk.FLAT, bd=0, padx=7, pady=8,
            font=("Segoe UI", 10), wrap=tk.WORD,
            highlightthickness=0,
        )
        self._text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(3, 0))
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
            font=("Segoe UI", 10),
            cursor="xterm",
        )
        self._placeholder_lbl.bind("<Button-1>", lambda e: self._text.focus_set())

        self._btn = tk.Button(
            outer, text="Send", command=self._send,
            bg=C["cyan"], fg=C["bg_deep"],
            activebackground=C["text_hi"], activeforeground=C["bg_deep"],
            relief=tk.FLAT, bd=0, padx=16, pady=9,
            font=("Segoe UI", 9, "bold"),
            cursor="hand2",
        )
        self._btn.pack(side=tk.RIGHT, padx=5)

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
        self._text.master.configure(highlightbackground=C["cyan_dim"])
        self._update_placeholder()

    def _on_focus_out(self, event=None):
        self._text.master.configure(highlightbackground=C["border"])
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
                bg=C["bg_input"],
                fg=C["text_dim"],
                text="Working…",
                cursor="arrow",
            )
            self._text.configure(state=tk.DISABLED, cursor="arrow")
        else:
            self._text.configure(state=tk.NORMAL, cursor="xterm")
            self._btn.configure(
                state=tk.NORMAL,
                bg=C["cyan"],
                fg=C["bg_deep"],
                text="Send",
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
        NavBar | landing/chat content | status footer
    """

    MIN_W = 900
    MIN_H = 600

    def __init__(self):
        super().__init__()

        # Window setup
        self.title(f"ZERO v{VERSION}")
        self.minsize(self.MIN_W, self.MIN_H)
        self.geometry("1365x768")
        self.configure(bg=C["bg_deep"])
        self.protocol("WM_DELETE_WINDOW", self._on_close)

        self.bind("<Map>", self._on_window_map, add="+")
        self.bind("<Unmap>", self._on_window_unmap, add="+")

        # State
        self._current_view  = "chat"
        self._core_state    = STATE_IDLE
        self._active_ai_msg: Optional[ChatMessage] = None
        self._streaming     = False
        self._has_conversation = False
        self._view_mode = "landing"
        self._ollama_message = ""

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

        # Initial health check (async)
        self._health_after_id = self.after(1500, self._check_ollama_health)

    # ------------------------------------------------------------------
    # Layout construction
    # ------------------------------------------------------------------

    def _apply_dark_titlebar(self, event=None) -> None:
        try:
            import ctypes
            hwnd = ctypes.windll.user32.GetAncestor(int(self.winfo_id()), 2)
            hwnd = hwnd or int(self.winfo_id())
            enabled = ctypes.c_int(1)
            for attribute in (20, 19):
                result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled),
                )
                if result == 0:
                    break
            caption = ctypes.c_uint32(0x000A0704)
            text = ctypes.c_uint32(0x00E9E7DC)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption),
            )
            ctypes.windll.dwmapi.DwmSetWindowAttribute(
                hwnd, 36, ctypes.byref(text), ctypes.sizeof(text),
            )
        except Exception:
            logger.debug("GUI: native title-bar theming is unavailable on this Windows version.")

    def _on_window_map(self, event=None) -> None:
        if event is not None and event.widget is not self:
            return
        self._apply_dark_titlebar()
        if self._current_view == "chat" and self._view_mode == "landing":
            self._core.start()
        elif self._current_view == "chat":
            self._activity_pulse.set_visible(True)

    def _on_window_unmap(self, event=None) -> None:
        if event is not None and event.widget is not self:
            return
        self._core.stop()
        self._activity_pulse.set_visible(False)

    def _build_layout(self):
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._nav = NavBar(self, on_select=self._nav_select)
        self._nav.grid(row=0, column=0, sticky="ns")

        right = tk.Frame(self, bg=C["bg_deep"])
        right.grid(row=0, column=1, sticky="nsew")
        right.grid_rowconfigure(0, weight=1)
        right.grid_columnconfigure(0, weight=1)

        self._content = tk.Frame(right, bg=C["bg_panel"])
        self._content.grid(row=0, column=0, sticky="nsew")
        self._content.grid_rowconfigure(0, weight=1)
        self._content.grid_columnconfigure(0, weight=1)

        self._views: dict[str, tk.Frame] = {}
        self._build_chat_view()
        self._build_history_view()
        self._build_status_view()
        self._build_settings_view()
        self._build_about_view()

        self._show_view("chat")

        self._statusbar = StatusBar(right)
        self._statusbar.grid(row=1, column=0, sticky="ew")

    def _build_chat_view(self):
        view = tk.Frame(self._content, bg=C["bg_deep"])
        view.grid_rowconfigure(0, weight=1)
        view.grid_columnconfigure(0, weight=1)

        body = tk.Frame(view, bg=C["bg_panel"])
        body.grid(row=0, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        self._hero_frame = tk.Frame(body, bg=C["bg_panel"])
        self._hero_frame.grid(row=0, column=0, sticky="nsew")
        self._hero_frame.grid_rowconfigure(1, weight=1)
        self._hero_frame.grid_columnconfigure(0, weight=1)

        hero_header = tk.Frame(self._hero_frame, bg=C["bg_panel"], height=46)
        hero_header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=38)
        hero_header.grid_propagate(False)
        tk.Label(
            hero_header, text="ZERO  /  PERSONAL INTELLIGENCE",
            bg=C["bg_panel"], fg=C["cyan"], font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.LEFT, anchor="center")
        ready = tk.Frame(hero_header, bg=C["bg_panel"])
        ready.pack(side=tk.RIGHT, anchor="center")
        ready_dot = tk.Canvas(
            ready, width=12, height=12, bg=C["bg_panel"],
            highlightthickness=0,
        )
        ready_dot.pack(side=tk.LEFT, padx=(0, 6))
        ready_dot.create_oval(3, 3, 9, 9, fill=C["ok"], outline="")
        tk.Label(
            ready, text="READY WHEN YOU ARE",
            bg=C["bg_panel"], fg=C["text_dim"], font=("Segoe UI", 8, "bold"),
        ).pack(side=tk.RIGHT, anchor="center")

        intro = tk.Frame(self._hero_frame, bg=C["bg_panel"])
        intro.grid(row=1, column=0, sticky="nsew", padx=(54, 18), pady=(16, 20))
        intro.grid_columnconfigure(0, weight=1)
        self._hero_title = tk.Label(
            intro, text="Make room\nfor the big stuff.",
            bg=C["bg_panel"], fg=C["text_hi"],
            font=("Segoe UI", 32, "bold"), justify=tk.LEFT, anchor="w",
        )
        self._hero_title.grid(row=0, column=0, sticky="w", pady=(8, 0))
        tk.Label(
            intro,
            text="Find files, explore ideas, and get everyday tasks done.\n"
                 "Just tell ZERO what you need.",
            bg=C["bg_panel"], fg=C["text_mid"], font=("Segoe UI", 11),
            justify=tk.LEFT, anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(14, 23))
        tk.Button(
            intro, text="Start a conversation",
            command=lambda: self._composer._text.focus_set(),
            bg=C["cyan"], fg=C["bg_deep"],
            activebackground=C["text_hi"], activeforeground=C["bg_deep"],
            relief=tk.FLAT, bd=0, padx=13, pady=10,
            font=("Segoe UI", 9, "bold"), cursor="hand2",
        ).grid(row=2, column=0, sticky="w")
        feature_row = tk.Frame(intro, bg=C["bg_panel"])
        feature_row.grid(row=3, column=0, sticky="w", pady=(25, 0))
        for label in ("FILE SEARCH", "WEB RESEARCH", "LIVE SYSTEM"):
            tk.Label(
                feature_row, text=label, bg=C["bg_card"], fg=C["text_mid"],
                font=("Segoe UI", 7, "bold"), padx=9, pady=6,
                highlightthickness=1, highlightbackground=C["border"],
            ).pack(side=tk.LEFT, padx=(0, 7))

        stage = tk.Frame(
            self._hero_frame, bg=C["bg_panel"],
            highlightthickness=1, highlightbackground=C["border"],
        )
        stage.grid(row=1, column=1, sticky="nsew", padx=(0, 38), pady=(12, 16))
        self._hero_frame.grid_columnconfigure(1, weight=1, uniform="hero")
        self._hero_frame.grid_columnconfigure(0, weight=1, uniform="hero")
        self._core = AnimatedCore(stage, width=420, height=400)
        self._core.pack(fill=tk.BOTH, expand=True)

        action_shelf = tk.Frame(
            self._hero_frame, bg=C["bg_deep"], padx=20, pady=13,
        )
        action_shelf.grid(
            row=2, column=0, columnspan=2, sticky="ew",
            padx=36, pady=(0, 18),
        )
        action_shelf.grid_columnconfigure(0, weight=1)
        action_shelf.grid_columnconfigure(1, weight=0)
        action_list = tk.Frame(action_shelf, bg=C["bg_deep"])
        action_list.grid(row=0, column=0, sticky="nsew", padx=(0, 14))
        action_list.grid_columnconfigure(0, weight=1)
        tk.Label(
            action_list, text="Jump in",
            bg=C["bg_deep"], fg=C["text_hi"], font=("Segoe UI", 11, "bold"),
        ).grid(row=0, column=0, sticky="w", pady=(0, 5))
        self._action_rows = []
        action_specs = (
            ("file", "Find a file", "Search this PC",
             "Find my recent documents", None),
            ("web", "Explore an idea", "Research the web",
             "Search the web for today's most important technology news", None),
            ("system", "Check your system", "Live performance",
             "", lambda: self._nav_select("status")),
        )
        for index, (kind, title, detail, prompt, action) in enumerate(action_specs):
            row = self._make_action_row(
                action_list, kind, title, detail, prompt=prompt, action=action,
            )
            row_number = 1 + index * 2
            row.grid(row=row_number, column=0, sticky="ew", pady=1)
            self._action_rows.append(row)
            if index < len(action_specs) - 1:
                tk.Frame(action_list, bg=C["border"], height=1).grid(
                    row=row_number + 1, column=0, sticky="ew", padx=(43, 0),
                )

        self._conversation_frame = tk.Frame(body, bg=C["bg_panel"])
        self._conversation_frame.grid_rowconfigure(1, weight=1)
        self._conversation_frame.grid_columnconfigure(0, weight=1)
        heading = tk.Frame(
            self._conversation_frame, bg=C["bg_panel"], height=52,
            highlightthickness=1, highlightbackground=C["border"],
        )
        heading.grid(row=0, column=0, sticky="ew")
        heading.pack_propagate(False)
        NavIcon(
            heading, icon="chat", color=C["cyan"], bg=C["bg_panel"],
        ).pack(side=tk.LEFT, padx=(18, 8))
        title = tk.Frame(heading, bg=C["bg_panel"])
        title.pack(side=tk.LEFT, pady=8)
        tk.Label(
            title, text="ZERO", bg=C["bg_panel"], fg=C["text_hi"],
            font=("Segoe UI", 10, "bold"),
        ).pack(anchor="w")
        tk.Label(
            title, text="CONVERSATION", bg=C["bg_panel"], fg=C["text_dim"],
            font=("Segoe UI", 7),
        ).pack(anchor="w")
        self._conversation_state_var = tk.StringVar(value="READY")
        self._conversation_state_label = tk.Label(
            heading, textvariable=self._conversation_state_var,
            bg=C["bg_panel"], fg=C["text_dim"], font=("Segoe UI", 8),
            padx=24,
        )
        self._conversation_state_label.pack(side=tk.RIGHT)
        self._activity_pulse = ActivityPulse(heading)
        self._activity_pulse.pack(side=tk.RIGHT, padx=(0, 7))
        self._chat_pane = ChatPane(self._conversation_frame)
        self._chat_pane.grid(row=1, column=0, sticky="nsew", padx=(18, 12))
        self._conversation_frame.grid_remove()

        self._sys_panel = SystemPanel(action_shelf, width=224)
        self._sys_panel.grid(row=0, column=1, sticky="nsew")
        self._composer = ComposerBar(view, on_send=self._on_user_send)
        self._composer.grid(row=1, column=0, sticky="ew")

        self._views["chat"] = view

    def _make_action_row(
        self, parent, kind: str, title: str, detail: str,
        prompt: str = "", action=None,
    ) -> tk.Frame:
        colors = {"file": C["cyan"], "web": C["blue"], "system": C["amber"]}
        row = tk.Frame(
            parent, bg=C["bg_deep"], height=36, cursor="hand2",
            highlightthickness=1, highlightbackground=C["border"],
            takefocus=1,
        )
        row.pack_propagate(False)
        ActionIcon(
            row, kind, colors[kind], bg=C["bg_deep"],
        ).pack(side=tk.LEFT, padx=(7, 9))
        title_label = tk.Label(
            row, text=title, bg=C["bg_deep"], fg=C["text_hi"],
            font=("Segoe UI", 9, "bold"), anchor="w",
        )
        title_label.pack(side=tk.LEFT)
        detail_label = tk.Label(
            row, text=detail, bg=C["bg_deep"], fg=C["text_dim"],
            font=("Segoe UI", 8), anchor="e",
        )
        detail_label.pack(side=tk.RIGHT, padx=10)

        def activate(_event=None):
            if action is not None:
                action()
            else:
                self._set_suggestion(prompt)
            return "break"

        def hover(_event=None):
            row.configure(bg=C["bg_card"], highlightbackground=C["cyan_dim"])
            for child in row.winfo_children():
                child.configure(bg=C["bg_card"])

        def leave(_event=None):
            if row.focus_get() is not row:
                row.configure(bg=C["bg_deep"], highlightbackground=C["border"])
                for child in row.winfo_children():
                    child.configure(bg=C["bg_deep"])

        def focus_in(_event=None):
            row.configure(highlightbackground=C["cyan"])

        def focus_out(_event=None):
            row.configure(highlightbackground=C["border"])

        for widget in (row, *row.winfo_children()):
            widget.bind("<Button-1>", activate)
            widget.bind("<Enter>", hover)
            widget.bind("<Leave>", leave)
        row.bind("<Return>", activate)
        row.bind("<space>", activate)
        row.bind("<FocusIn>", focus_in)
        row.bind("<FocusOut>", focus_out)
        return row

    def _set_suggestion(self, prompt: str) -> None:
        self._composer.set_text(prompt)
        self._composer._text.focus_set()

    def _build_history_view(self):
        self._history_view = HistoryView(
            self._content, on_open=self._open_saved_conversation,
        )
        self._views["history"] = self._history_view

    def _refresh_history_view(self):
        self._history_view.set_turns(context_manager.conversation.turns)

    def _open_saved_conversation(self):
        turns = list(context_manager.conversation.turns)
        if not turns:
            return
        self._chat_pane.clear()
        for turn in turns:
            self._chat_pane.add_message(
                turn.role,
                turn.content,
                sources=getattr(turn, "sources", []),
                sources_requested=getattr(turn, "sources_requested", False),
            )
        self._has_conversation = True
        self._current_view = "chat"
        self._show_view("chat")
        self._nav._set_active("chat")
        self._reset_to_idle("Conversation reopened.")

    def _build_status_view(self):
        self._system_view = SystemMonitorView(self._content)
        self._views["status"] = self._system_view

    def _build_settings_view(self):
        self._settings_view = SettingsView(self._content)
        self._settings_view.update_connection(
            self._nav._connection_var.get(), config.get("ai.model", ""),
        )
        self._views["settings"] = self._settings_view

    def _build_about_view(self):
        view = AboutView(self._content)
        self._views["about"] = view

    def _toggle_context_panel(self):
        if not hasattr(self, "_sys_panel") or self._view_mode != "landing":
            return
        if self._sys_panel.winfo_ismapped():
            self._sys_panel.grid_remove()
        else:
            self._sys_panel.grid()

    def _show_landing(self) -> None:
        self._view_mode = "landing"
        self._conversation_frame.grid_remove()
        self._hero_frame.grid(row=0, column=0, sticky="nsew")
        self._activity_pulse.set_visible(False)
        self._core.set_state(self._core_state)
        if self.winfo_viewable():
            self._core.start()

    def _show_conversation(self) -> None:
        self._view_mode = "conversation"
        self._hero_frame.grid_remove()
        self._conversation_frame.grid(row=0, column=0, sticky="nsew")
        self._core.stop()
        self._activity_pulse.set_visible(self.winfo_viewable())

    def _show_view(self, key: str):
        for k, v in self._views.items():
            v.grid_forget()
        view = self._views.get(key)
        if view:
            view.grid(row=0, column=0, sticky="nsew")
            if key == "chat":
                if self._has_conversation:
                    self._show_conversation()
                else:
                    self._show_landing()
            else:
                self._core.stop()
                self._activity_pulse.set_visible(False)

    def _nav_select(self, key: str):
        self._current_view = "chat" if key == "new_chat" else key
        if key == "new_chat":
            self._chat_pane.clear()
            context_manager.conversation.clear()
            self._has_conversation = False
            self._show_view("chat")
            self._nav._set_active("new_chat")
        elif key == "chat":
            self._show_view("chat")
        elif key == "history":
            self._refresh_history_view()
            self._show_view(key)
        else:
            self._show_view(key)

    # ------------------------------------------------------------------
    # Message handling
    # ------------------------------------------------------------------

    def _reset_to_idle(self, status_text: str = "Ready", status_color: str = C["text_dim"]) -> None:
        """Central, idempotent cleanup mechanism to restore the UI to idle state."""
        self._set_state(STATE_IDLE)
        self._composer.set_busy(False)
        self._statusbar.set(status_text, status_color)
        self._active_ai_msg = None
        self._streaming = False

    def _on_user_send(self, text: str):
        """Called by ComposerBar when the user submits a message."""
        self._has_conversation = True
        self._show_conversation()
        self._nav._set_active("chat")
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
        elif "think" in msg.lower() or "generating" in msg.lower():
            self._set_state(STATE_THINKING)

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
                self._has_conversation = False
                self._show_landing()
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
                        "assistant",
                        msg,
                        sources=getattr(response, "sources", []),
                        sources_requested=getattr(response, "sources_requested", False),
                    )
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
        self._activity_pulse.set_state(state)
        labels = {
            STATE_IDLE:       ("READY", C["text_dim"]),
            STATE_THINKING:   ("THINKING", C["cyan"]),
            STATE_RESPONDING: ("RESPONDING", C["cyan"]),
            STATE_TOOL:       ("RUNNING TOOLS", C["amber"]),
            STATE_OFFLINE:    ("OFFLINE", C["error"]),
            STATE_LISTENING:  ("LISTENING", C["ok"]),
        }
        text, color = labels.get(state, ("READY", C["text_dim"]))
        self._conversation_state_var.set(text)
        self._conversation_state_label.configure(fg=color)
        if state != STATE_IDLE and hasattr(self, "_statusbar"):
            self._statusbar.set(text.title(), color)

    # ------------------------------------------------------------------
    # System monitoring callbacks
    # ------------------------------------------------------------------

    def _on_metrics(self, m: dict):
        """Runs on the Tk main thread — safe to update widgets."""
        self._sys_panel.update_metrics(m)
        self._nav.update_connection(m.get("ollama_ok"), m.get("ollama_model") or "")
        self._system_view.update_metrics(m)
        self._settings_view.update_connection(
            self._nav._connection_var.get(),
            m.get("ollama_model") or config.get("ai.model", ""),
        )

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
        self._ollama_message = message
        self._nav.update_connection(ok, config.get("ai.model", ""))
        self._settings_view.update_connection(
            self._nav._connection_var.get(), config.get("ai.model", ""),
        )
        if ok:
            self._statusbar.set("Ollama ready.", C["ok"])
            self.after(3000, lambda: self._statusbar.set("Ready", C["text_dim"]))
        else:
            self._set_state(STATE_OFFLINE)
            self._statusbar.set("Ollama unavailable — see System for details", C["error"])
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

    from core.voice import configure_desktop_voice
    _voice_ok, voice_failures = configure_desktop_voice()
    for failure in voice_failures:
        logger.warning("GUI: Voice init skipped: %s", failure)

    missing_assets = [
        str(resource_path("assets", name))
        for name in ("zero-core.png", "zero-core-compact.png")
        if not resource_path("assets", name).is_file()
    ]
    if missing_assets:
        logger.warning("GUI: Missing bundled asset(s): %s", ", ".join(missing_assets))
        print("[ZERO GUI] Warning: bundled sphere artwork is missing; vector fallback is active.")

    app = ZeroApp()
    if missing_assets:
        app._statusbar.set(
            "Sphere artwork unavailable — vector fallback active",
            C["warn"],
        )
    app.mainloop()


if __name__ == "__main__":
    launch()
