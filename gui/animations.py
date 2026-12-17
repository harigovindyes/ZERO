"""
gui/animations.py — Zero-cost Tkinter animation engine.

Provides:
  * Easing functions (cubic, quad, sine, back, elastic)
  * Interpolated numeric values over time
  * Fade / slide / pulse / orbit helpers driven by ``.after()``
  * A generic ``Animator`` that calls a callback each frame

Everything is main-thread safe — call ``start()`` from the Tk thread and the
callback fires there too.  Respects ``theme.reduced_motion()``.
"""

from __future__ import annotations

import math
import tkinter as tk
from typing import Callable, Optional

from gui.theme import reduced_motion, FRAME_MS, CYAN


# ---------------------------------------------------------------------------
# Easing
# ---------------------------------------------------------------------------
def ease_linear(t: float) -> float:
    return t


def ease_in_quad(t: float) -> float:
    return t * t


def ease_out_quad(t: float) -> float:
    return 1 - (1 - t) * (1 - t)


def ease_in_out_quad(t: float) -> float:
    return 2 * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 2) / 2


def ease_out_cubic(t: float) -> float:
    return 1 - pow(1 - t, 3)


def ease_in_out_cubic(t: float) -> float:
    return 4 * t * t * t if t < 0.5 else 1 - pow(-2 * t + 2, 3) / 2


def ease_out_back(t: float, s: float = 1.70158) -> float:
    return 1 - pow(1 - t, 3) * (1 + s) + s * pow(1 - t, 2)  # approx


def ease_out_elastic(t: float) -> float:
    if t == 0 or t == 1:
        return t
    return pow(2, -10 * t) * math.sin((t * 10 - 0.75) * ((2 * math.pi) / 3)) + 1


EASINGS = {
    "linear": ease_linear,
    "in_quad": ease_in_quad,
    "out_quad": ease_out_quad,
    "in_out_quad": ease_in_out_quad,
    "out_cubic": ease_out_cubic,
    "in_out_cubic": ease_in_out_cubic,
    "out_back": ease_out_back,
    "out_elastic": ease_out_elastic,
}


def ease(name: str, t: float) -> float:
    return EASINGS.get(name, ease_linear)(max(0.0, min(1.0, t)))


# ---------------------------------------------------------------------------
# Value interpolation
# ---------------------------------------------------------------------------
def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(c1: str, c2: str, t: float) -> str:
    from gui.theme import blend_hex
    return blend_hex(c1, c2, t)


# ---------------------------------------------------------------------------
# Animator — the core timing loop
# ---------------------------------------------------------------------------
class Animator:
    """
    Runs a callback every FRAME_MS while active.

    Parameters
    ----------
    root : tk.Tk | tk.Canvas | tk.Widget
        Any widget with an ``after`` method (used to schedule frames).
    duration_ms : int
        Total animation length.  If None the animator runs indefinitely.
    on_frame : callable
        Called with ``t`` in [0, 1] each frame while running.
    on_complete : callable
        Called once when the duration elapses.
    easing : str
        Easing curve name.
    """

    def __init__(
        self,
        root,
        duration_ms: Optional[int] = None,
        on_frame: Optional[Callable[[float], None]] = None,
        on_complete: Optional[Callable[[], None]] = None,
        easing: str = "out_cubic",
    ):
        self._root = root
        self._duration_ms = duration_ms
        self._on_frame = on_frame
        self._on_complete = on_complete
        self._easing = easing
        self._start_ms: Optional[float] = None
        self._after_id: Optional[str] = None
        self._running = False
        self._stopped = False

    # ------------------------------------------------------------------
    # Control
    # ------------------------------------------------------------------
    def start(self) -> None:
        if self._running or (reduced_motion() and self._duration_ms is not None):
            # Reduced motion: snap to end immediately.
            if self._on_frame:
                self._on_frame(1.0)
            if self._on_complete:
                self._on_complete()
            return
        self._start_ms = self._root.tk.call("clock", "click") if hasattr(
            self._root, "tk"
        ) else None
        # Tkinter has no monotonic clock exposed easily; use time via root.after
        import time
        self._start_time = time.monotonic()
        self._running = True
        self._stopped = False
        self._tick()

    def stop(self, snap: bool = False) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if snap and self._on_frame:
            self._on_frame(1.0)

    def _tick(self) -> None:
        if not self._running or self._stopped:
            return
        import time
        elapsed = (time.monotonic() - self._start_time) * 1000.0
        if self._duration_ms is not None and elapsed >= self._duration_ms:
            t = 1.0
            if self._on_frame:
                self._on_frame(ease(self._easing, t))
            self._running = False
            self._after_id = None
            if self._on_complete:
                self._on_complete()
            return
        if self._duration_ms is not None:
            t = elapsed / self._duration_ms
        else:
            t = (elapsed % 1000) / 1000.0  # looping 0-1 for indefinite
        if self._on_frame:
            self._on_frame(ease(self._easing, t) if self._duration_ms is not None else t)
        self._after_id = self._root.after(FRAME_MS, self._tick)

    def is_running(self) -> bool:
        return self._running


# ---------------------------------------------------------------------------
# Convenience: numeric interpolation between two values
# ---------------------------------------------------------------------------
class ValueTween:
    """Interpolate a single number from start to end over duration."""

    def __init__(
        self,
        root,
        start: float,
        end: float,
        duration_ms: int,
        on_change: Callable[[float], None],
        easing: str = "out_cubic",
        on_complete: Optional[Callable[[], None]] = None,
    ):
        self._anim = Animator(
            root,
            duration_ms=duration_ms,
            on_frame=lambda t: on_change(lerp(start, end, t)),
            on_complete=on_complete,
            easing=easing,
        )

    def start(self) -> None:
        self._anim.start()

    def stop(self, snap: bool = False) -> None:
        self._anim.stop(snap=snap)


# ---------------------------------------------------------------------------
# Canvas-based pulse ring (used by activity indicators)
# ---------------------------------------------------------------------------
class PulseRing:
    """Animated concentric rings on a Canvas.  Call start()/stop()."""

    def __init__(self, canvas: tk.Canvas, cx: float, cy: float,
                 max_radius: float = 24, color: str = CYAN,
                 rings: int = 3, duration_ms: int = 1600):
        self._canvas = canvas
        self._cx = cx
        self._cy = cy
        self._max_radius = max_radius
        self._color = color
        self._rings = rings
        self._duration_ms = duration_ms
        self._ids: list[int] = []
        self._after_id: Optional[str] = None
        self._running = False
        self._start_time: float = 0.0

    def start(self) -> None:
        if self._running or reduced_motion():
            return
        import time
        self._running = True
        self._start_time = time.monotonic()
        self._tick()

    def stop(self, clear: bool = True) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self._canvas.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        if clear:
            for i in self._ids:
                try:
                    self._canvas.delete(i)
                except tk.TclError:
                    pass
            self._ids.clear()

    def _tick(self) -> None:
        if not self._running:
            return
        import time
        elapsed = (time.monotonic() - self._start_time) * 1000.0
        phase = (elapsed % self._duration_ms) / self._duration_ms

        new_ids: list[int] = []
        for i in range(self._rings):
            ring_phase = (phase + i / self._rings) % 1.0
            radius = ring_phase * self._max_radius
            alpha = 1.0 - ring_phase
            width = max(1, int(2 * alpha))
            color = self._color if alpha > 0.35 else ""
            if width <= 0:
                continue
            oid = self._canvas.create_oval(
                self._cx - radius, self._cy - radius,
                self._cx + radius, self._cy + radius,
                outline=color, width=width,
            )
            new_ids.append(oid)

        # Replace old rings
        for oid in self._ids:
            try:
                self._canvas.delete(oid)
            except tk.TclError:
                pass
        self._ids = new_ids

        if self._running:
            self._after_id = self._canvas.after(FRAME_MS, self._tick)


# ---------------------------------------------------------------------------
# Orbiting particle ring (used by the ZERO core visualizer)
# ---------------------------------------------------------------------------
class OrbitRing:
    """A marker that orbits a centre point on a Canvas."""

    def __init__(self, canvas: tk.Canvas, cx: float, cy: float,
                 radius: float, color: str = CYAN,
                 speed: float = 0.5, size: float = 6,
                 offset_rad: float = 0.0, flatten: float = 1.0):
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

    def start(self) -> None:
        if self._running or reduced_motion():
            return
        self._running = True
        self._tick()

    def stop(self, clear: bool = True) -> None:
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

    def set_color(self, color: str) -> None:
        self._color = color

    def _tick(self) -> None:
        if not self._running:
            return
        self._phase += 0.018 * self._speed
        angle = self._phase + self._offset
        x = self._cx + self._radius * math.cos(angle)
        y = self._cy + self._radius * math.sin(angle) * self._flatten

        # Trail dots
        trail = []
        for back in range(1, 5):
            ba = angle - back * 0.25
            tx = self._cx + self._radius * math.cos(ba)
            ty = self._cy + self._radius * math.sin(ba) * self._flatten
            alpha = 1 - back / 6
            trail.append((tx, ty, alpha))

        new_ids: list[int] = []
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


# ---------------------------------------------------------------------------
# Typewriter reveal for text widgets
# ---------------------------------------------------------------------------
class Typewriter:
    """Reveals text character-by-character (or word-by-word) on a Tk widget."""

    def __init__(
        self,
        root,
        widget,
        text: str,
        delay_ms: int = 18,
        on_complete: Optional[Callable[[], None]] = None,
        mode: str = "char",   # char | word
    ):
        self._root = root
        self._widget = widget
        self._text = text
        self._delay_ms = delay_ms
        self._on_complete = on_complete
        self._mode = mode
        self._index = 0
        self._after_id: Optional[str] = None
        self._running = False
        self._original_state = None

    def start(self) -> None:
        if self._running or reduced_motion():
            self._show_all()
            return
        self._running = True
        self._index = 0
        self._original_state = self._widget.cget("state")
        self._widget.configure(state=tk.NORMAL)
        self._widget.delete("1.0", tk.END)
        self._tick()

    def _show_all(self) -> None:
        try:
            self._widget.configure(state=tk.NORMAL)
            self._widget.delete("1.0", tk.END)
            self._widget.insert(tk.END, self._text)
            self._widget.configure(state=self._original_state)
        except tk.TclError:
            pass
        if self._on_complete:
            self._on_complete()

    def _tick(self) -> None:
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
            # Advance to next space or end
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

        if self._running:
            self._after_id = self._root.after(self._delay_ms, self._tick)

    def stop(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
        self._show_all()

