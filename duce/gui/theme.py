import sys

import FreeSimpleGUI as sg

from images import icon

FONT_FAMILY = "Segoe UI" if sys.platform == "win32" else "Helvetica"
FONT_BODY = (FONT_FAMILY, 10)
FONT_SMALL = (FONT_FAMILY, 9)
FONT_BOLD = (FONT_FAMILY, 10, "bold")
FONT_TITLE = (FONT_FAMILY, 13, "bold")
FONT_SECTION = (FONT_FAMILY, 11, "bold")

PALETTE = {
    "bg": "#0F172A",
    "surface": "#1E293B",
    "surface_hover": "#334155",
    "text": "#E2E8F0",
    "muted": "#94A3B8",
    "accent": "#38BDF8",
    "primary": "#2563EB",
    "primary_hover": "#3B82F6",
    "success": "#22C55E",
    "warning": "#F59E0B",
    "danger": "#EF4444",
    "danger_hover": "#DC2626",
}

PRIMARY_BTN = {
    "button_color": ("#FFFFFF", PALETTE["primary"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["primary_hover"]),
    "border_width": 0,
    "font": FONT_BOLD,
    "pad": (6, 8),
}
SECONDARY_BTN = {
    "button_color": (PALETTE["text"], PALETTE["surface"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["surface_hover"]),
    "border_width": 1,
    "font": FONT_BODY,
    "pad": (6, 8),
}
DANGER_BTN = {
    "button_color": ("#FFFFFF", "#334155"),
    "mouseover_colors": ("#FFFFFF", PALETTE["danger_hover"]),
    "border_width": 0,
    "font": FONT_SMALL,
    "pad": (6, 4),
}
TOGGLE_BTN = {
    "button_color": (PALETTE["text"], PALETTE["surface"]),
    "mouseover_colors": ("#FFFFFF", PALETTE["surface_hover"]),
    "border_width": 1,
    "font": (FONT_FAMILY, 8),
    "pad": ((2, 4), (0, 6)),
}
FRAME_STYLE = {
    "title_color": PALETTE["accent"],
    "font": FONT_SECTION,
    "border_width": 1,
    "relief": sg.RELIEF_GROOVE,
    "title_location": "nw",
    "pad": (6, 6),
}


def init_theme() -> None:
    """Register and apply the ModernSlate dark theme and global options."""
    sg.set_global_icon(icon)
    sg.LOOK_AND_FEEL_TABLE["ModernSlate"] = {
        "BACKGROUND": PALETTE["bg"],
        "TEXT": PALETTE["text"],
        "INPUT": PALETTE["surface"],
        "TEXT_INPUT": "#F8FAFC",
        "SCROLL": PALETTE["surface_hover"],
        "BUTTON": ("#FFFFFF", PALETTE["primary"]),
        "PROGRESS": (PALETTE["accent"], PALETTE["surface"]),
        "BORDER": 1,
        "SLIDER_DEPTH": 0,
        "PROGRESS_DEPTH": 0,
    }
    sg.theme("ModernSlate")
    sg.set_options(
        font=FONT_BODY,
        border_width=1,
        element_padding=(6, 4),
        margins=(14, 12),
    )


def apply_pointer_cursors(window: sg.Window) -> None:
    """Apply a hand pointer cursor to all buttons and checkboxes in a finalized window."""
    for elem in window.element_list():
        if isinstance(elem, (sg.Button, sg.Checkbox)):
            elem.set_cursor("hand2")
