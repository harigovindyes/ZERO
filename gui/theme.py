"""
gui/theme.py — ZERO design system.

Centralised design tokens so every part of the app (GUI, CLI, toasts,
overlays) shares one visual language: deep-space "Neon Void" with
cyan / magenta / amber accents on a near-black canvas.

Importing this module has no side effects — it is pure data + helpers.
"""

from __future__ import annotations

import tkinter as tk
from typing import Dict, Tuple


# ---------------------------------------------------------------------------
# Colour palette — Neon Void
# ---------------------------------------------------------------------------
# Base surfaces
BG_DEEP    = "#05070A"   # App background / void
BG_PANEL   = "#0B0F1A"   # Raised panels (glass base)
BG_CARD    = "#12182A"   # Cards inside panels
BG_INPUT   = "#0E1322"   # Input fields
BG_HOVER   = "#161E33"   # Hovered surface

# Borders & dividers
BORDER     = "#1F2A44"   # Subtle divider
BORDER_HI  = "#00F5FF"   # Neon cyan focus / active border
BORDER_MAG = "#BF00FF"   # Magenta accent border
BORDER_AMB = "#FFB800"   # Amber accent border

# Accents
CYAN       = "#00F5FF"   # Primary neon
CYAN_DIM   = "#007A8C"   # Muted cyan
CYAN_GLOW  = "#003A45"   # Deep cyan glow layer
BLUE       = "#7C9CFF"   # Secondary blue
BLUE_DIM   = "#2A325E"   # Muted blue
MAGENTA    = "#BF00FF"   # Accent magenta
AMBER      = "#FFB800"   # Accent amber (tools / alerts)
AMBER_DIM  = "#9E7500"   # Muted amber

# Text
TEXT_HI    = "#F4F7FF"   # Primary text
TEXT_MID   = "#9AA5B8"   # Secondary text
TEXT_DIM   = "#5B667C"   # Muted text
TEXT_INK   = "#05070A"   # Text on light accent

# Semantic
OK         = "#00F5FF"
WARN       = "#FFB800"
ERROR      = "#FF4D6D"
TOOL       = "#FFB800"

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------
FONT_UI        = ("Segoe UI", 10)
FONT_UI_BOLD   = ("Segoe UI", 10, "bold")
FONT_UI_SMALL  = ("Segoe UI", 8)
FONT_UI_TINY   = ("Segoe UI", 7)
FONT_UI_MONO   = ("Consolas", 9)
FONT_UI_MONO_B = ("Consolas", 9, "bold")
FONT_DISPLAY   = ("Segoe UI", 20, "bold")
FONT_DISPLAY_S = ("Segoe UI", 14, "bold")
FONT_LABEL     = ("Segoe UI", 8, "bold")
FONT_NAV       = ("Segoe UI", 10)

# ---------------------------------------------------------------------------
# Spacing & layout
# ---------------------------------------------------------------------------
SPACE_XS = 4
SPACE_S  = 8
SPACE_M  = 16
SPACE_L  = 24
SPACE_XL = 32

BORDER_RADIUS = 12          # logical radius (Tk can't round rects natively;
                            # we simulate with canvas where it matters)
BUTTON_HEIGHT = 40
INPUT_HEIGHT  = 44
SIDEBAR_WIDE  = 220
SIDEBAR_COLLAPSED = 64
MIN_W = 1100
MIN_H = 700

# ---------------------------------------------------------------------------
# Motion / timing
# ---------------------------------------------------------------------------
FRAME_MS = 16             # ~60fps target
FAST_MS  = 220            # quick transitions
NORMAL_MS = 360           # standard page transitions
SLOW_MS  = 600            # slow, deliberate reveals

EASE_OUT_CUBIC = lambda t: 1 - (1 - t) ** 3
EASE_OUT_QUAD  = lambda t: 1 - (1 - t) ** 2
EASE_IN_OUT_SINE = lambda t: -(0.5 * (0.5 * __import__("math").cos(__import__("math").pi * t) - 1))


def reduced_motion() -> bool:
    """Respect Windows "Show animations in windows" setting + config."""
    try:
        import ctypes
        enabled = ctypes.c_int()
        success = ctypes.windll.user32.SystemParametersInfoW(
            0x1042, 0, ctypes.byref(enabled), 0,
        )
        return bool(success and not enabled.value)
    except (AttributeError, OSError):
        return False


# ---------------------------------------------------------------------------
# Colour helpers
# ---------------------------------------------------------------------------
def blend_hex(c1: str, c2: str, t: float) -> str:
    """Linear blend between two hex colours at ratio t (0=c1, 1=c2)."""
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    r = int(r1 + (r2 - r1) * t)
    g = int(g1 + (g2 - g1) * t)
    b = int(b1 + (b2 - b1) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{r:02x}{g:02x}{b:02x}"


def lighten(hex_color: str, t: float) -> str:
    """Lighten a colour toward white."""
    return blend_hex(hex_color, "#FFFFFF", t)


def darken(hex_color: str, t: float) -> str:
    """Darken a colour toward black."""
    return blend_hex(hex_color, "#000000", t)


# ---------------------------------------------------------------------------
# Tkinter style helpers
# ---------------------------------------------------------------------------
def configure_root(root: tk.Tk) -> None:
    """Apply base window styling."""
    root.configure(bg=BG_DEEP)
    root.option_add("*Font", FONT_UI)
    root.option_add("*Background", BG_DEEP)
    root.option_add("*Foreground", TEXT_HI)
    root.option_add("*selectBackground", CYAN)
    root.option_add("*selectForeground", TEXT_INK)


def style_entry(widget: tk.Widget, *, focus_color: str = BORDER_HI) -> None:
    """Give a flat entry/text widget the Neon Void look."""
    widget.configure(
        bg=BG_INPUT,
        fg=TEXT_HI,
        insertbackground=CYAN,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=BORDER,
        highlightcolor=focus_color,
    )


def style_button(
    widget: tk.Widget,
    *,
    kind: str = "primary",   # primary | ghost | danger | text
    active: bool = False,
) -> None:
    """Apply Neon Void button styling (flat, no native bevel)."""
    base = {
        "primary":  (CYAN,   TEXT_INK),
        "ghost":    (BG_PANEL, TEXT_HI),
        "danger":   (ERROR,  TEXT_HI),
        "text":     (BG_DEEP, CYAN),
    }[kind]
    bg, fg = base
    if active:
        bg = lighten(bg, 0.18)
    widget.configure(
        bg=bg, fg=fg,
        activebackground=lighten(bg, 0.12),
        activeforeground=fg,
        relief=tk.FLAT, bd=0,
        cursor="hand2",
        padx=16, pady=8,
    )

