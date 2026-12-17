"""
gui/widgets.py — Modern animated widgets for the ZERO desktop UI.

Flat, borderless, neon-styled Tkinter widgets with hover / press states,
pulsing activity indicators, and toast notifications.  All drawing is done
with Canvas primitives so the look is identical across Windows versions.
"""

from __future__ import annotations

import tkinter as tk
from typing import Callable, Optional

from gui.theme import (
    BG_DEEP, BG_PANEL, BG_CARD, BG_INPUT, BG_HOVER,
    BORDER, BORDER_HI, CYAN, CYAN_DIM, BLUE, MAGENTA, AMBER,
    TEXT_HI, TEXT_MID, TEXT_DIM, TEXT_INK, ERROR, OK, WARN,
    FONT_UI, FONT_UI_BOLD, FONT_UI_SMALL, FONT_LABEL, FONT_NAV,
    BUTTON_HEIGHT, INPUT_HEIGHT, blend_hex, darken, lighten,
    style_button,
)
from gui.animations import Animator, PulseRing, OrbitRing


# ---------------------------------------------------------------------------
# NavIcon — vector navigation icon
# ---------------------------------------------------------------------------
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
        ls = {"fill": color, "width": 1.6, "capstyle": tk.ROUND, "joinstyle": tk.ROUND}
        os_ = {"fill": "", "outline": color, "width": 1.6}
        if self._icon in ("new_chat", "chat"):
            self.create_line(4, 4, s - 4, 4, s - 4, s * 0.62, s * 0.44, s * 0.62,
                             s * 0.32, s * 0.78, s * 0.32, s * 0.62, 4, s * 0.62,
                             4, 4, smooth=True, **ls)
            if self._icon == "new_chat":
                self.create_line(s * 0.44, s * 0.28, s * 0.44, s * 0.52, **ls)
                self.create_line(s * 0.36, s * 0.42, s * 0.56, s * 0.42, **ls)
            else:
                for x in (s * 0.36, s * 0.5, s * 0.64):
                    self.create_oval(x - 0.7, s * 0.39 - 0.7, x + 0.7, s * 0.39 + 0.7,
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


# ---------------------------------------------------------------------------
# AnimatedButton — flat button with glow, hover lift and press scale
# ---------------------------------------------------------------------------
class AnimatedButton(tk.Canvas):
    """
    A pill/rect button drawn on a Canvas.

    States: idle / hover / active (pressed) / disabled.
    Emits a command callback on click (Enter or Space also trigger).
    """

    def __init__(
        self,
        master,
        text: str = "",
        *,
        kind: str = "primary",        # primary | ghost | danger | text
        icon: Optional[str] = None,   # reserved for future vector icons
        width: int = 140,
        height: int = BUTTON_HEIGHT,
        radius: int = 10,
        command: Optional[Callable[[], None]] = None,
        font=None,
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
        self._hover = False
        self._pressed = False
        self._glow = 0.0
        self._after_id: Optional[str] = None

        self._colors = {
            "primary":  (CYAN,   TEXT_INK),
            "ghost":    (BG_PANEL, TEXT_HI),
            "danger":   (ERROR,  TEXT_HI),
            "text":     (BG_DEEP, CYAN),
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
    # Drawing
    # ------------------------------------------------------------------
    def _colors_for_state(self):
        base_bg, base_fg = self._colors
        if self._state == "disabled":
            return darken(base_bg, 0.5), TEXT_DIM, 0.0
        if self._state == "active":
            return lighten(base_bg, 0.14), base_fg, 0.9
        if self._state == "hover":
            return lighten(base_bg, 0.08), base_fg, 0.45
        return base_bg, base_fg, 0.0

    def _draw(self) -> None:
        self.delete("all")
        bg, fg, glow = self._colors_for_state()
        w, h = self._width, self._height
        r = min(self._radius, h // 2)

        # Outer glow (only when active / hover)
        if glow > 0:
            glow_color = blend_hex(BG_DEEP, self._colors[0], glow * 0.5)
            self.create_oval(
                w // 2 - h, 0, w // 2 + h, h,
                fill="", outline=glow_color, width=int(2 * glow) + 1,
            )

        # Button body
        self.create_round_rect(
            0, 0, w, h, r,
            fill=bg, outline=BORDER_HI if self._kind == "primary" else "",
            width=1,
        )

        # Icon + text
        cx = w // 2
        if self._text:
            self.create_text(
                cx, h // 2, text=self._text,
                fill=fg, font=self._font, anchor="center",
            )

    def create_round_rect(self, x1, y1, x2, y2, r, **kw):
        """Draw a rounded rectangle using arcs + rects (Tk native)."""
        points = [
            x1 + r, y1,
            x2 - r, y1,
            x2, y1,
            x2, y1 + r,
            x2, y2 - r,
            x2, y2,
            x2 - r, y2,
            x1 + r, y2,
            x1, y2,
            x1, y2 - r,
            x1, y1 + r,
            x1, y1,
        ]
        # Tk create_polygon with smooth=True gives rounded corners
        return self.create_polygon(points, smooth=True, **kw)

    # ------------------------------------------------------------------
    # Interaction
    # ------------------------------------------------------------------
    def _on_enter(self, _event=None):
        if self._state == "disabled":
            return
        self._hover = True
        self._state = "hover"
        self._animate_glow(0.6)
        self._draw()

    def _on_leave(self, _event=None):
        if self._state == "disabled":
            return
        self._hover = False
        self._pressed = False
        self._state = "idle"
        self._animate_glow(0.0)
        self._draw()

    def _on_press(self, _event=None):
        if self._state == "disabled":
            return
        self._pressed = True
        self._state = "active"
        self._draw()

    def _on_release(self, _event=None):
        self._pressed = False
        if self._hover:
            self._state = "hover"
        else:
            self._state = "idle"
        self._draw()
        if self._hover and self._command:
            self._invoke()

    def _invoke(self):
        if self._state == "disabled" or not self._command:
            return
        self._command()

    def _animate_glow(self, target: float):
        """Smooth glow intensity transition."""
        def frame(t: float):
            self._glow = t
            self._draw()
        anim = Animator(
            self, duration_ms=180,
            on_frame=frame, easing="out_quad",
        )
        anim.start()

    def _on_configure(self, event=None):
        if event and (event.width != self._width or event.height != self._height):
            self._width = event.width
            self._height = event.height
            self._draw()

    # ------------------------------------------------------------------
    # Public API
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
        }[kind]
        self._draw()

    def set_enabled(self, enabled: bool):
        self._state = "idle" if enabled else "disabled"
        self._hover = False
        self._pressed = False
        self._draw()

    def invoke(self):
        self._invoke()


# ---------------------------------------------------------------------------
# GlowLabel — text with a subtle colored glow drawn on canvas
# ---------------------------------------------------------------------------
class GlowLabel(tk.Canvas):
    """Label with a soft neon glow behind the text."""

    def __init__(
        self,
        master,
        text: str,
        *,
        color: str = CYAN,
        glow_color: Optional[str] = None,
        font=None,
        glow: float = 0.35,
        **kw,
    ):
        super().__init__(
            master, bg=BG_DEEP, highlightthickness=0, bd=0, **kw,
        )
        self._text = text
        self._color = color
        self._glow_color = glow_color or blend_hex(BG_DEEP, color, 0.5)
        self._font = font or FONT_UI
        self._glow = glow
        self._text_id: Optional[int] = None
        self.bind("<Configure>", self._on_configure, add="+")
        self._draw()

    def _draw(self):
        self.delete("all")
        self.create_text(
            2, 2, text=self._text, fill=self._glow_color,
            font=self._font, anchor="nw",
        )
        self._text_id = self.create_text(
            0, 0, text=self._text, fill=self._color,
            font=self._font, anchor="nw",
        )

    def _on_configure(self, event=None):
        # Auto-size to text
        pass

    def set_text(self, text: str):
        self._text = text
        self._draw()

    def set_color(self, color: str):
        self._color = color
        self._glow_color = blend_hex(BG_DEEP, color, 0.5)
        self._draw()


# ---------------------------------------------------------------------------
# TypingIndicator — animated "ZERO is typing" dots
# ---------------------------------------------------------------------------
class TypingIndicator(tk.Frame):
    """Three bouncing dots with a label, shown while the agent responds."""

    def __init__(self, master, label: str = "ZERO is thinking", **kw):
        super().__init__(master, bg=BG_PANEL, **kw)
        self._label = tk.Label(
            self, text=label, bg=BG_PANEL, fg=TEXT_DIM,
            font=FONT_UI_SMALL,
        )
        self._label.pack(side=tk.LEFT, padx=(8, 4))
        self._canvas = tk.Canvas(
            self, width=44, height=18, bg=BG_PANEL,
            highlightthickness=0, bd=0,
        )
        self._canvas.pack(side=tk.LEFT, padx=(0, 8))
        self._dots: list[int] = []
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._running = False
        self._draw_idle()

    def _draw_idle(self):
        self._canvas.delete("all")
        self._dots.clear()
        for i in range(3):
            x = 10 + i * 14
            oid = self._canvas.create_oval(
                x, 7, x + 4, 11, fill=TEXT_DIM, outline="",
            )
            self._dots.append(oid)

    def start(self):
        if self._running or __import__("gui.theme", fromlist=["reduced_motion"]).reduced_motion():
            self._draw_idle()
            return
        self._running = True
        self._tick()

    def stop(self):
        self._running = False
        if self._after_id is not None:
            try:
                self._canvas.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._draw_idle()

    def _tick(self):
        if not self._running:
            return
        self._phase += 0.16
        import math
        for i, oid in enumerate(self._dots):
            offset = i * 0.9
            scale = 0.5 + 0.5 * math.sin(self._phase + offset)
            r = 2 + 2 * scale
            x = 10 + i * 14
            y = 9
            color = CYAN if scale > 0.5 else TEXT_DIM
            self._canvas.coords(
                oid, x - r, y - r, x + r, y + r,
            )
            self._canvas.itemconfigure(oid, fill=color)
        self._after_id = self._canvas.after(50, self._tick)


# ---------------------------------------------------------------------------
# GlassPanel — a semi-transparent-looking container panel
# ---------------------------------------------------------------------------
class GlassPanel(tk.Frame):
    """
    A bordered panel that simulates glass via color layering.
    Tk can't do real transparency, so we use BG_PANEL + a thin BORDER_HI rim.
    """

    def __init__(
        self,
        master,
        *,
        border: str = BORDER_HI,
        pad: int = 16,
        **kw,
    ):
        super().__init__(
            master, bg=BG_PANEL, highlightthickness=1,
            highlightbackground=border, **kw,
        )
        self._pad = pad
        self._inner = tk.Frame(self, bg=BG_PANEL)
        self._inner.pack(fill=tk.BOTH, expand=True, padx=pad, pady=pad)

    def add(self, widget, **pack_kw):
        widget.pack(in_=self._inner, **pack_kw)
        return widget

    def grid_add(self, widget, **grid_kw):
        widget.grid(in_=self._inner, **grid_kw)
        return widget


# ---------------------------------------------------------------------------
# Toast — non-blocking notification that slides in and fades out
# ---------------------------------------------------------------------------
class ToastManager:
    """Manages a stack of toast notifications at the top-right of a window."""

    def __init__(self, root: tk.Tk):
        self._root = root
        self._toasts: list[tk.Toplevel] = []
        self._container = tk.Frame(root, bg=BG_DEEP)
        self._container.place(relx=1.0, rely=0.0, anchor="ne", x=-20, y=20)
        self._container.lift()

    def show(
        self,
        message: str,
        *,
        kind: str = "info",   # info | success | warn | error
        duration_ms: int = 4000,
    ) -> None:
        colors = {
            "info":   (CYAN,   TEXT_HI),
            "success":(OK,     TEXT_HI),
            "warn":   (WARN,   TEXT_INK),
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

        # Measure and position
        toast.update_idletasks()
        w = toast.winfo_reqwidth()
        h = toast.winfo_reqheight()
        x = self._root.winfo_width() - w - 30
        y = 30 + sum(
            t.winfo_reqheight() + 10 for t in self._toasts
        )
        toast.geometry(f"{w}x{h}+{x}+{y}")

        # Animate in (slide from right)
        toast.attributes("-alpha", 0.0)
        self._fade_in(toast, 0.0, 1.0)

        self._toasts.append(toast)

        def dismiss():
            self._fade_out(toast, duration_ms)

        self._root.after(duration_ms, dismiss)

    def _fade_in(self, toast, alpha, target):
        if alpha >= target:
            toast.attributes("-alpha", target)
            return
        alpha = min(alpha + 0.12, target)
        try:
            toast.attributes("-alpha", alpha)
            self._root.after(20, lambda: self._fade_in(toast, alpha, target))
        except tk.TclError:
            pass

    def _fade_out(self, toast, duration_ms):
        # Hold for duration then fade out
        import time
        # Simple: fade over 250ms
        steps = 12
        step_ms = 250 // steps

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

        self._root.after(duration_ms, lambda: frame(0))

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


# ---------------------------------------------------------------------------
# ActivityPulse — state-coloured pulsing dot
# ---------------------------------------------------------------------------
class ActivityPulse(tk.Canvas):
    """A single pulsing dot that changes colour with ZERO's state."""

    STATE_COLORS = {
        "idle":       TEXT_DIM,
        "listening":  OK,
        "thinking":   CYAN,
        "responding": BLUE,
        "tool":       AMBER,
        "offline":    ERROR,
    }

    def __init__(self, master, size: int = 20, **kw):
        super().__init__(
            master, width=size, height=size, bg=BG_DEEP,
            highlightthickness=0, bd=0, **kw,
        )
        self._size = size
        self._state = "idle"
        self._phase = 0.0
        self._after_id: Optional[str] = None
        self._running = False
        self._dot_id: Optional[int] = None
        self._ring_ids: list[int] = []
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
        import math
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
        # Keep the dot on top
        if self._dot_id is not None:
            self.tag_raise(self._dot_id)
        self._after_id = self.after(50, self._tick)
