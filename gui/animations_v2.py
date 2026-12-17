"""
gui/animations_v2.py — Advanced animation engine for ZERO Neon Void.

Features:
  * Animator — 60fps timing loop with easing
  * NumericTween — interpolate any numeric value
  * ParticleSystem — emitting / bursting particles on canvas
  * GlowPulse — breathing glow on canvas items
  * StaggeredReveal — animate widgets in sequence
  * PathAnimator — move widgets along bezier / circular paths
"""

from __future__ import annotations

import math
import random
import tkinter as tk
from typing import Callable, Optional, Sequence

from gui.theme_v2 import reduced_motion, FRAME_MS, blend_hex, ease, EASINGS


# ---------------------------------------------------------------------------
# Animator — core 60fps timing loop
# ---------------------------------------------------------------------------
class Animator:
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
        self._start_time: Optional[float] = None
        self._after_id: Optional[str] = None
        self._running = False

    def start(self) -> None:
        if self._running or (reduced_motion() and self._duration_ms is not None):
            if self._on_frame:
                self._on_frame(1.0)
            if self._on_complete:
                self._on_complete()
            return
        import time
        self._start_time = time.monotonic()
        self._running = True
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
        if not self._running:
            return
        import time
        elapsed = (time.monotonic() - self._start_time) * 1000.0
        if self._duration_ms is not None and elapsed >= self._duration_ms:
            if self._on_frame:
                self._on_frame(1.0)
            self._running = False
            self._after_id = None
            if self._on_complete:
                self._on_complete()
            return
        if self._duration_ms is not None:
            t = ease(self._easing, elapsed / self._duration_ms)
        else:
            t = (elapsed % 1000) / 1000.0
        if self._on_frame:
            self._on_frame(t)
        self._after_id = self._root.after(FRAME_MS, self._tick)

    def is_running(self) -> bool:
        return self._running


# ---------------------------------------------------------------------------
# Numeric tween
# ---------------------------------------------------------------------------
class NumericTween:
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
            root, duration_ms=duration_ms,
            on_frame=lambda t: on_change(start + (end - start) * t),
            on_complete=on_complete, easing=easing,
        )

    def start(self) -> None:
        self._anim.start()

    def stop(self, snap: bool = False) -> None:
        self._anim.stop(snap=snap)


# ---------------------------------------------------------------------------
# Particle system
# ---------------------------------------------------------------------------
class Particle:
    __slots__ = ("x", "y", "vx", "vy", "life", "max_life", "color", "size", "oid")

    def __init__(self, x, y, vx, vy, life, color, size):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.life = life
        self.max_life = life
        self.color = color
        self.size = size
        self.oid: Optional[int] = None


class ParticleSystem:
    """Lightweight particle system on a Tk Canvas."""

    def __init__(
        self,
        canvas: tk.Canvas,
        *,
        emit_rate: int = 8,
        max_particles: int = 80,
        colors: Sequence[str] = ("#00F5FF", "#BF00FF", "#FFB800"),
        gravity: float = 0.0,
        friction: float = 0.96,
        lifespan: tuple[float, float] = (0.8, 1.8),
        speed: tuple[float, float] = (0.8, 2.5),
        size: tuple[float, float] = (2, 5),
        bg: str = "#03050A",
    ):
        self._canvas = canvas
        self._emit_rate = emit_rate
        self._max_particles = max_particles
        self._colors = list(colors)
        self._gravity = gravity
        self._friction = friction
        self._lifespan = lifespan
        self._speed = speed
        self._size = size
        self._bg = bg
        self._particles: list[Particle] = []
        self._emit_timer = 0.0
        self._after_id: Optional[str] = None
        self._running = False
        self._emit_x = 0.0
        self._emit_y = 0.0

    def start(self, emit_x: float = 0.0, emit_y: float = 0.0) -> None:
        if self._running:
            return
        self._running = True
        self._emit_x = emit_x
        self._emit_y = emit_y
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
            for p in self._particles:
                if p.oid is not None:
                    try:
                        self._canvas.delete(p.oid)
                    except tk.TclError:
                        pass
            self._particles.clear()

    def set_emit_point(self, x: float, y: float) -> None:
        self._emit_x = x
        self._emit_y = y

    def burst(self, count: int, x: float, y: float, color: Optional[str] = None) -> None:
        col = color or self._colors[0]
        for _ in range(count):
            angle = random.uniform(0, 2 * math.pi)
            sp = random.uniform(*self._speed)
            self._particles.append(Particle(
                x, y,
                math.cos(angle) * sp, math.sin(angle) * sp,
                random.uniform(*self._lifespan),
                col,
                random.uniform(*self._size),
            ))

    def _tick(self) -> None:
        if not self._running:
            return
        dt = FRAME_MS / 1000.0

        self._emit_timer += dt
        interval = 1.0 / max(1, self._emit_rate)
        while self._emit_timer >= interval and len(self._particles) < self._max_particles:
            self._emit_timer -= interval
            angle = random.uniform(0, 2 * math.pi)
            sp = random.uniform(*self._speed)
            self._particles.append(Particle(
                self._emit_x, self._emit_y,
                math.cos(angle) * sp, math.sin(angle) * sp,
                random.uniform(*self._lifespan),
                random.choice(self._colors),
                random.uniform(*self._size),
            ))

        new_parts: list[Particle] = []
        for p in self._particles:
            p.x += p.vx
            p.y += p.vy
            p.vy += self._gravity * dt
            p.vx *= self._friction
            p.vy *= self._friction
            p.life -= dt
            if p.life <= 0:
                if p.oid is not None:
                    try:
                        self._canvas.delete(p.oid)
                    except tk.TclError:
                        pass
                continue
            new_parts.append(p)
            t = 1.0 - (p.life / p.max_life)
            alpha = max(0.0, 1.0 - t)
            r = max(0.5, p.size * alpha)
            col = blend_hex(self._bg, p.color, alpha)
            if p.oid is not None:
                try:
                    self._canvas.delete(p.oid)
                except tk.TclError:
                    pass
            p.oid = self._canvas.create_oval(
                p.x - r, p.y - r, p.x + r, p.y + r,
                fill=col, outline="",
            )
        self._particles = new_parts

        if self._running:
            self._after_id = self._canvas.after(FRAME_MS, self._tick)


# ---------------------------------------------------------------------------
# Glow pulse
# ---------------------------------------------------------------------------
class GlowPulse:
    """Breathing glow around a canvas item."""

    def __init__(self, canvas, item_id, color="#00F5FF", duration_ms=1600):
        self._canvas = canvas
        self._item_id = item_id
        self._color = color
        self._duration_ms = duration_ms
        self._after_id: Optional[str] = None
        self._running = False
        self._start_time: Optional[float] = None

    def start(self) -> None:
        if self._running or reduced_motion():
            return
        import time
        self._running = True
        self._start_time = time.monotonic()
        self._tick()

    def stop(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self._canvas.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None

    def _tick(self) -> None:
        if not self._running:
            return
        import time
        elapsed = (time.monotonic() - self._start_time) * 1000.0
        phase = (elapsed % self._duration_ms) / self._duration_ms
        width = int(1 + 3 * (0.5 + 0.5 * math.sin(phase * 2 * math.pi)))
        try:
            self._canvas.itemconfigure(self._item_id, width=width)
        except tk.TclError:
            self._running = False
            return
        self._after_id = self._canvas.after(FRAME_MS, self._tick)


# ---------------------------------------------------------------------------
# Staggered reveal
# ---------------------------------------------------------------------------
class StaggeredReveal:
    def __init__(
        self,
        root,
        widgets: Sequence[tk.Widget],
        *,
        delay_ms: int = 70,
        duration_ms: int = 400,
        easing: str = "out_cubic",
        on_complete: Optional[Callable[[], None]] = None,
    ):
        self._root = root
        self._widgets = list(widgets)
        self._delay_ms = delay_ms
        self._duration_ms = duration_ms
        self._easing = easing
        self._on_complete = on_complete
        self._index = 0
        self._after_id: Optional[str] = None
        self._running = False

    def start(self) -> None:
        if self._running or reduced_motion():
            if self._on_complete:
                self._on_complete()
            return
        self._running = True
        self._index = 0
        self._schedule_next()

    def _schedule_next(self) -> None:
        if self._index >= len(self._widgets):
            self._running = False
            if self._on_complete:
                self._on_complete()
            return
        widget = self._widgets[self._index]
        self._index += 1
        try:
            widget.tkraise()
            widget.configure(state=tk.NORMAL)
        except tk.TclError:
            pass
        self._after_id = self._root.after(self._delay_ms, self._schedule_next)

    def stop(self) -> None:
        self._running = False
        if self._after_id is not None:
            try:
                self._root.after_cancel(self._after_id)
            except tk.TclError:
                pass
            self._after_id = None
