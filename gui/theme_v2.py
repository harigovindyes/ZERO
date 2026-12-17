"""
gui/theme_v2.py — ZERO v0.9 "Aurora" design system.

A refined dark-glass visual language: midnight indigo surfaces, luminous
mint / periwinkle / violet / rose Aurora accents, editorial typography and
micro-interaction tokens.  Every colour, spacing, easing and glow ramp lives
here so the whole app (GUI + CLI) shares one visual language.

Legacy "Neon Void" token names are preserved as aliases so older widgets
keep working seamlessly.
"""

from __future__ import annotations

import math
import tkinter as tk
from typing import Tuple


# ---------------------------------------------------------------------------
# Colour palette — Aurora
# ---------------------------------------------------------------------------
BG_DEEP    = "#06070F"   # App sidebar / deepest surface
BG_PANEL   = "#0A0C17"   # Main content plane
BG_CARD    = "#111725"   # Card surface
BG_GLASS   = "#0E1322"   # Glass panel base
BG_INPUT   = "#0C1020"   # Input field
BG_HOVER   = "#1A2338"   # Hovered surface
BG_ELEV    = "#161E33"   # Elevated / raised chip
BG_ELEV_HI = "#1D2742"   # Raised hover

BORDER      = "#232D48"  # Subtle divider
BORDER_SOFT = "#19213A"  # Hairline surface border
BORDER_HI   = "#5EEAD4"  # Aurora mint focus / active
BORDER_MAG  = "#F472B6"  # Aurora rose accent
BORDER_AMB  = "#FBBF77"  # Aurora gold accent
BORDER_PUR  = "#A78BFA"  # Aurora violet accent

# Accents
CYAN        = "#5EEAD4"   # Aurora mint — primary accent
CYAN_DIM    = "#2BA69A"
CYAN_GLOW   = "#0B2C2D"
BLUE        = "#8AA4FF"   # Periwinkle
BLUE_DIM    = "#2E3B6B"
MAGENTA     = "#F472B6"   # Rose
MAGENTA_DIM = "#7A325A"
AMBER       = "#FBBF77"   # Warm gold
AMBER_DIM   = "#9A6B36"
VIOLET      = "#A78BFA"   # Iris violet
PINK        = "#F472B6"

# Text
TEXT_HI     = "#F4F6FF"   # Primary text
TEXT_MID    = "#A6B0CF"   # Secondary text
TEXT_DIM    = "#6E7999"   # Muted text
TEXT_INK    = "#06131A"   # Text on light accent

# Semantic
OK          = "#5EEAD4"
WARN        = "#FBBF77"
ERROR       = "#FB7185"
TOOL        = "#FBBF77"

# Aurora gradient order
AURORA = (CYAN, BLUE, VIOLET, MAGENTA)
AURORA_2 = (CYAN, VIOLET)
AURORA_3 = (VIOLET, MAGENTA)

# Glow ramps (neon glow simulation on canvas)
GLOW_CYAN  = ["#5EEAD4", "#3EC8B5", "#2BA69A", "#185C59", "#0B2C2D"]
GLOW_MAG   = ["#F472B6", "#D9569B", "#A83E77", "#6B274D", "#3A1429"]
GLOW_AMB   = ["#FBBF77", "#E0A45A", "#B47F3F", "#7A5529", "#3D2A14"]
GLOW_VIO   = ["#A78BFA", "#8B72E8", "#6B55C4", "#44357F", "#221A40"]


# ---------------------------------------------------------------------------
# Typography — Windows 11 variable fonts with graceful fallbacks
# ---------------------------------------------------------------------------
FONT_UI        = ("Segoe UI Variable Text", 10)
FONT_UI_BOLD   = ("Segoe UI Variable Text", 10, "bold")
FONT_UI_SMALL  = ("Segoe UI Variable Text", 9)
FONT_UI_TINY   = ("Segoe UI Variable Text", 8)
FONT_UI_MONO   = ("Cascadia Mono", 9)
FONT_UI_MONO_B = ("Cascadia Mono", 9, "bold")
FONT_DISPLAY   = ("Segoe UI Variable Display", 30, "bold")
FONT_DISPLAY_S = ("Segoe UI Variable Display", 15, "bold")
FONT_LABEL     = ("Cascadia Mono", 8, "bold")
FONT_MICRO     = ("Cascadia Mono", 7)
FONT_NAV       = ("Segoe UI Variable Text", 10)
FONT_TITLE     = ("Segoe UI Variable Display", 38, "bold")
FONT_SUBTITLE  = ("Segoe UI Variable Text", 12)
FONT_BIG       = ("Segoe UI Variable Display", 32, "bold")


# ---------------------------------------------------------------------------
# Spacing & layout
# ---------------------------------------------------------------------------
SPACE_XS = 4
SPACE_S  = 8
SPACE_M  = 16
SPACE_L  = 24
SPACE_XL = 36

SIDEBAR_WIDE      = 258
SIDEBAR_COLLAPSED = 78
MIN_W = 1180
MIN_H = 760

# ---------------------------------------------------------------------------
# Motion / timing
# ---------------------------------------------------------------------------
FRAME_MS  = 16             # ~60fps
FAST_MS   = 200
NORMAL_MS = 350
SLOW_MS   = 700


def reduced_motion() -> bool:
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
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = int(c1[1:3], 16), int(c1[3:5], 16), int(c1[5:7], 16)
    r2, g2, b2 = int(c2[1:3], 16), int(c2[3:5], 16), int(c2[5:7], 16)
    return _hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def _hex(r: float, g: float, b: float) -> str:
    return f"#{max(0,min(255,int(r))):02x}{max(0,min(255,int(g))):02x}{max(0,min(255,int(b))):02x}"


def hex_to_rgb(hex_color: str) -> Tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb_to_hex(r: int, g: int, b: int) -> str:
    return f"#{max(0,min(255,r)):02x}{max(0,min(255,g)):02x}{max(0,min(255,b)):02x}"


def lighten(hex_color: str, t: float) -> str:
    return blend_hex(hex_color, "#FFFFFF", t)


def darken(hex_color: str, t: float) -> str:
    return blend_hex(hex_color, "#000000", t)


def gradient_hex(c1: str, c2: str, steps: int) -> list[str]:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    out = []
    for i in range(steps):
        t = i / max(1, steps - 1)
        out.append(rgb_to_hex(
            int(r1 + (r2 - r1) * t),
            int(g1 + (g2 - g1) * t),
            int(b1 + (b2 - b1) * t),
        ))
    return out


def gradient_at(stops: Tuple[str, ...], t: float) -> str:
    """Sample a multi-stop gradient at t in [0, 1]."""
    t = max(0.0, min(1.0, float(t)))
    if not stops:
        return TEXT_HI
    if len(stops) == 1:
        return stops[0]
    pos = t * (len(stops) - 1)
    idx = min(int(pos), len(stops) - 2)
    local = pos - idx
    return blend_hex(stops[idx], stops[idx + 1], local)


# ---------------------------------------------------------------------------
# Tkinter styling
# ---------------------------------------------------------------------------
def configure_root(root: tk.Tk) -> None:
    root.configure(bg=BG_DEEP)
    root.option_add("*Font", FONT_UI)
    root.option_add("*Background", BG_DEEP)
    root.option_add("*Foreground", TEXT_HI)
    root.option_add("*selectBackground", CYAN)
    root.option_add("*selectForeground", TEXT_INK)
    root.option_add("*Scrollbar.background", BG_PANEL)


def style_entry(widget: tk.Widget, *, focus_color: str = BORDER_HI) -> None:
    widget.configure(
        bg=BG_INPUT, fg=TEXT_HI, insertbackground=CYAN,
        relief=tk.FLAT, bd=0,
        highlightthickness=1, highlightbackground=BORDER,
        highlightcolor=focus_color,
    )


def style_button(widget: tk.Widget, *, kind: str = "primary", active: bool = False) -> None:
    base = {
        "primary":  (CYAN,    TEXT_INK),
        "ghost":    (BG_CARD, TEXT_HI),
        "danger":   (ERROR,   "#1B0710"),
        "text":     (BG_PANEL, CYAN),
        "magenta":  (MAGENTA, "#1A0714"),
        "amber":    (AMBER,   "#1A1204"),
    }[kind]
    bg, fg = base
    if active:
        bg = lighten(bg, 0.16)
    widget.configure(
        bg=bg, fg=fg, activebackground=lighten(bg, 0.10),
        activeforeground=fg, relief=tk.FLAT, bd=0,
        cursor="hand2", padx=18, pady=9,
    )


# ---------------------------------------------------------------------------
# Canvas rounded-rect helpers
# ---------------------------------------------------------------------------
def round_rect_points(x1: float, y1: float, x2: float, y2: float, r: float) -> list[float]:
    """Polygon points approximating a rounded rectangle (use smooth=True)."""
    r = max(0.0, min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0))
    return [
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


def draw_round_rect(canvas, x1, y1, x2, y2, radius=12, **kwargs):
    """Draw a smooth rounded rectangle onto a Tk canvas."""
    return canvas.create_polygon(
        round_rect_points(x1, y1, x2, y2, radius), smooth=True, **kwargs
    )


# ---------------------------------------------------------------------------
# Canvas gradient / glow helpers
# ---------------------------------------------------------------------------
def draw_gradient_rect(canvas, x1, y1, x2, y2, c1, c2, vertical=True, steps=30, tags=("bg",)):
    colours = gradient_hex(c1, c2, steps)
    if vertical:
        step_h = (y2 - y1) / steps
        for i, col in enumerate(colours):
            yy1 = y1 + i * step_h
            yy2 = y1 + (i + 1) * step_h
            canvas.create_rectangle(x1, yy1, x2, yy2, fill=col, outline="", tags=tags)
    else:
        step_w = (x2 - x1) / steps
        for i, col in enumerate(colours):
            xx1 = x1 + i * step_w
            xx2 = x1 + (i + 1) * step_w
            canvas.create_rectangle(xx1, y1, xx2, y2, fill=col, outline="", tags=tags)


def draw_gradient_bar(canvas, x1, y1, x2, y2, stops=AURORA, steps=32, tags=("accent",)):
    """Draw a horizontal multi-stop gradient strip."""
    w = max(1.0, (x2 - x1) / steps)
    for i in range(steps):
        col = gradient_at(stops, i / max(1, steps - 1))
        canvas.create_rectangle(
            x1 + i * w, y1, x1 + (i + 1) * w + 1, y2,
            fill=col, outline="", tags=tags,
        )


def draw_glow_oval(canvas, cx, cy, radius, color, steps=10, tags=("glow",), alpha_base=0.18):
    for i in range(steps, 0, -1):
        r = radius * (1 + i * 0.16)
        t = alpha_base * (1 - i / steps)
        col = blend_hex(BG_DEEP, color, t)
        canvas.create_oval(
            cx - r, cy - r, cx + r, cy + r,
            fill="", outline=col, width=1, tags=tags,
        )


# ---------------------------------------------------------------------------
# Easing
# ---------------------------------------------------------------------------
def ease_linear(t: float) -> float:
    return t

def ease_out_quad(t: float) -> float:
    return 1 - (1 - t) * (1 - t)

def ease_out_cubic(t: float) -> float:
    return 1 - (1 - t) ** 3

def ease_out_back(t: float, s: float = 1.70158) -> float:
    return 1 - (1 - t) ** 3 * (1 + s) + s * (1 - t) ** 2

def ease_out_elastic(t: float) -> float:
    if t == 0 or t == 1:
        return t
    return (2 ** (-10 * t)) * math.sin((t * 10 - 0.75) * (2 * math.pi / 3)) + 1

EASINGS = {
    "linear": ease_linear,
    "out_quad": ease_out_quad,
    "out_cubic": ease_out_cubic,
    "out_back": ease_out_back,
    "out_elastic": ease_out_elastic,
}


def ease(name: str, t: float) -> float:
    return EASINGS.get(name, ease_linear)(max(0.0, min(1.0, t)))
