"""High-contrast light and dark palettes and Tk theme application."""

from __future__ import annotations

import sys
import tkinter as tk
from tkinter import ttk

PALETTES = {
    "light": {
        "background": "#f4f6f8",
        "foreground": "#17202a",
        "field": "#ffffff",
        "select_background": "#164f86",
        "select_foreground": "#ffffff",
    },
    "dark": {
        "background": "#20242a",
        "foreground": "#f4f6f8",
        "field": "#16191d",
        "select_background": "#8bc7ff",
        "select_foreground": "#102a43",
    },
}


def _luminance(colour: str) -> float:
    channels = [int(colour[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def contrast_ratio(first: str, second: str) -> float:
    lighter, darker = sorted((_luminance(first), _luminance(second)), reverse=True)
    return (lighter + 0.05) / (darker + 0.05)


def system_theme() -> str:
    if sys.platform != "win32":
        return "light"
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _kind = winreg.QueryValueEx(key, "AppsUseLightTheme")
        return "light" if value else "dark"
    except OSError:
        return "light"


def apply_theme(root: tk.Misc, style: ttk.Style, name: str, scaling: float) -> None:
    palette = PALETTES[name]
    background = palette["background"]
    foreground = palette["foreground"]
    field = palette["field"]
    select_background = palette["select_background"]
    select_foreground = palette["select_foreground"]
    root.configure(background=background) if isinstance(root, tk.Tk) else None
    style.theme_use("clam")
    style.configure(".", background=background, foreground=foreground, fieldbackground=field)
    for element in ("TFrame", "TLabelframe", "TLabel", "Heading.TLabel", "Status.TLabel"):
        style.configure(element, background=background, foreground=foreground)
    style.configure("TButton", background=field, foreground=foreground, focuscolor=foreground, padding=int(5 * scaling))
    style.map(
        "TButton",
        foreground=[("disabled", foreground), ("pressed", select_foreground), ("active", select_foreground)],
        background=[("disabled", field), ("pressed", select_background), ("active", select_background)],
        focuscolor=[("pressed", select_foreground), ("active", select_foreground), ("!disabled", foreground)],
    )
    for element in ("TCheckbutton", "TRadiobutton"):
        style.map(
            element,
            foreground=[("disabled", foreground), ("pressed", select_foreground), ("active", select_foreground)],
            background=[("disabled", background), ("pressed", select_background), ("active", select_background)],
        )
    style.configure("TEntry", fieldbackground=field, foreground=foreground, insertcolor=foreground)
    style.configure(
        "TCombobox",
        background=field,
        fieldbackground=field,
        foreground=foreground,
        selectbackground=select_background,
        selectforeground=select_foreground,
        arrowcolor=foreground,
    )
    style.map(
        "TCombobox",
        foreground=[("disabled", foreground), ("readonly", "focus", foreground), ("readonly", foreground)],
        fieldbackground=[
            ("disabled", field),
            ("readonly", "focus", field),
            ("readonly", field),
            ("focus", field),
        ],
        background=[
            ("disabled", field),
            ("pressed", select_background),
            ("active", select_background),
            ("readonly", field),
            ("focus", field),
        ],
        selectbackground=[
            ("disabled", select_background),
            ("readonly", select_background),
            ("focus", select_background),
        ],
        selectforeground=[
            ("disabled", select_foreground),
            ("readonly", select_foreground),
            ("focus", select_foreground),
        ],
        arrowcolor=[
            ("disabled", foreground),
            ("pressed", select_foreground),
            ("active", select_foreground),
            ("readonly", foreground),
            ("focus", foreground),
        ],
        bordercolor=[("focus", foreground)],
    )
    style.configure(
        "Treeview",
        background=field,
        fieldbackground=field,
        foreground=foreground,
        rowheight=int(24 * scaling),
    )
    style.map(
        "Treeview",
        background=[("selected", select_background)],
        foreground=[("selected", select_foreground)],
    )
    style.configure("TNotebook", background=background)
    style.configure("TNotebook.Tab", background=field, foreground=foreground, padding=int(8 * scaling))
    style.map(
        "TNotebook.Tab",
        foreground=[
            ("disabled", foreground),
            ("selected", foreground),
            ("pressed", select_foreground),
            ("active", select_foreground),
            ("!disabled", foreground),
        ],
        background=[
            ("disabled", field),
            ("selected", background),
            ("pressed", select_background),
            ("active", select_background),
            ("!disabled", field),
        ],
        lightcolor=[("selected", background), ("active", select_background), ("!disabled", field)],
    )
    root.option_add("*Menu.background", field)
    root.option_add("*Menu.foreground", foreground)
