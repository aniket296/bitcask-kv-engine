"""Deep Obsidian-Indigo & Molten Copper-Mint visual theme for Bitcask KV Studio."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk


COLORS: dict[str, str] = {
    "bg_canvas": "#0F101A",
    "bg_surface": "#181A2B",
    "bg_surface_alt": "#1E2136",
    "bg_console": "#090A12",
    "border": "#292D47",
    "accent_copper": "#E87B35",
    "accent_copper_hover": "#F28D4B",
    "accent_mint": "#2DD4BF",
    "accent_mint_hover": "#45E3CE",
    "badge_amber": "#FBBF24",
    "badge_rose": "#F43F5E",
    "badge_rose_hover": "#FB5C77",
    "text_primary": "#F8FAFC",
    "text_muted": "#94A3B8",
    "text_dark": "#0B0C14",
}

FONTS: dict[str, tuple[str, int] | tuple[str, int, str]] = {
    "title": ("Segoe UI", 13, "bold"),
    "section": ("Segoe UI", 10, "bold"),
    "body": ("Segoe UI", 9),
    "body_bold": ("Segoe UI", 9, "bold"),
    "small": ("Segoe UI", 8),
    "kpi_value": ("Consolas", 15, "bold"),
    "kpi_label": ("Segoe UI", 8, "bold"),
    "mono": ("Consolas", 10),
    "mono_small": ("Consolas", 9),
    "mono_bold": ("Consolas", 10, "bold"),
}


def format_bytes(num_bytes: int) -> str:
    """Format a byte count into a clean human-readable string."""
    if num_bytes < 1024:
        return f"{num_bytes:,} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024.0:.1f} KB"
    return f"{num_bytes / (1024.0 * 1024.0):.2f} MB"


def apply_studio_theme(root: tk.Tk) -> ttk.Style:
    """Apply the Deep Obsidian-Indigo & Molten Copper-Mint TTK theme."""
    style = ttk.Style(root)
    style.theme_use("clam")

    root.configure(bg=COLORS["bg_canvas"])

    # Frames
    style.configure("TFrame", background=COLORS["bg_canvas"])
    style.configure("Surface.TFrame", background=COLORS["bg_surface"])
    style.configure(
        "Card.TFrame",
        background=COLORS["bg_surface"],
        borderwidth=1,
        relief="solid",
    )
    style.configure(
        "Toolbar.TFrame",
        background=COLORS["bg_surface"],
    )

    # Labels
    style.configure(
        "TLabel",
        background=COLORS["bg_canvas"],
        foreground=COLORS["text_primary"],
        font=FONTS["body"],
    )
    style.configure(
        "Surface.TLabel",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_primary"],
        font=FONTS["body"],
    )
    style.configure(
        "Muted.TLabel",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_muted"],
        font=FONTS["small"],
    )
    style.configure(
        "CanvasMuted.TLabel",
        background=COLORS["bg_canvas"],
        foreground=COLORS["text_muted"],
        font=FONTS["small"],
    )
    style.configure(
        "Section.TLabel",
        background=COLORS["bg_surface"],
        foreground=COLORS["accent_copper"],
        font=FONTS["section"],
    )
    style.configure(
        "Title.TLabel",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_primary"],
        font=FONTS["title"],
    )

    # Buttons
    style.configure(
        "TButton",
        background=COLORS["bg_surface_alt"],
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        darkcolor=COLORS["bg_surface_alt"],
        lightcolor=COLORS["bg_surface_alt"],
        focuscolor=COLORS["accent_copper"],
        padding=(10, 5),
        font=FONTS["body_bold"],
    )
    style.map(
        "TButton",
        background=[
            ("disabled", COLORS["bg_surface"]),
            ("active", COLORS["border"]),
            ("pressed", COLORS["border"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Copper.TButton",
        background=COLORS["accent_copper"],
        foreground=COLORS["text_dark"],
        bordercolor=COLORS["accent_copper"],
        padding=(11, 5),
        font=FONTS["body_bold"],
    )
    style.map(
        "Copper.TButton",
        background=[
            ("disabled", COLORS["border"]),
            ("active", COLORS["accent_copper_hover"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Mint.TButton",
        background=COLORS["accent_mint"],
        foreground=COLORS["text_dark"],
        bordercolor=COLORS["accent_mint"],
        padding=(11, 5),
        font=FONTS["body_bold"],
    )
    style.map(
        "Mint.TButton",
        background=[
            ("disabled", COLORS["border"]),
            ("active", COLORS["accent_mint_hover"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    style.configure(
        "Danger.TButton",
        background=COLORS["badge_rose"],
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["badge_rose"],
        padding=(10, 5),
        font=FONTS["body_bold"],
    )
    style.map(
        "Danger.TButton",
        background=[
            ("disabled", COLORS["border"]),
            ("active", COLORS["badge_rose_hover"]),
        ],
        foreground=[("disabled", COLORS["text_muted"])],
    )

    # Checkbutton
    style.configure(
        "Studio.TCheckbutton",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_primary"],
        indicatorbackground=COLORS["bg_canvas"],
        indicatorforeground=COLORS["accent_mint"],
        font=FONTS["body_bold"],
    )
    style.map(
        "Studio.TCheckbutton",
        background=[("active", COLORS["bg_surface"])],
        indicatorbackground=[("selected", COLORS["accent_mint"])],
    )

    # Entry & Combobox
    style.configure(
        "TEntry",
        fieldbackground=COLORS["bg_console"],
        foreground=COLORS["text_primary"],
        insertcolor=COLORS["accent_copper"],
        bordercolor=COLORS["border"],
        padding=(6, 4),
        font=FONTS["mono"],
    )
    style.configure(
        "TCombobox",
        fieldbackground=COLORS["bg_console"],
        background=COLORS["bg_surface_alt"],
        foreground=COLORS["text_primary"],
        arrowcolor=COLORS["accent_copper"],
        bordercolor=COLORS["border"],
        padding=(6, 4),
        font=FONTS["mono_small"],
    )
    style.map(
        "TCombobox",
        fieldbackground=[("readonly", COLORS["bg_console"])],
        foreground=[("readonly", COLORS["text_primary"])],
    )

    # Notebook
    style.configure(
        "TNotebook",
        background=COLORS["bg_canvas"],
        borderwidth=0,
        tabmargins=(2, 4, 2, 0),
    )
    style.configure(
        "TNotebook.Tab",
        background=COLORS["bg_surface"],
        foreground=COLORS["text_muted"],
        bordercolor=COLORS["border"],
        padding=(12, 7),
        font=FONTS["body_bold"],
    )
    style.map(
        "TNotebook.Tab",
        background=[("selected", COLORS["bg_surface_alt"]), ("active", COLORS["border"])],
        foreground=[("selected", COLORS["accent_copper"]), ("active", COLORS["text_primary"])],
    )

    # Treeview
    style.configure(
        "Treeview",
        background=COLORS["bg_console"],
        fieldbackground=COLORS["bg_console"],
        foreground=COLORS["text_primary"],
        bordercolor=COLORS["border"],
        rowheight=25,
        font=FONTS["mono_small"],
    )
    style.configure(
        "Treeview.Heading",
        background=COLORS["bg_surface_alt"],
        foreground=COLORS["accent_mint"],
        bordercolor=COLORS["border"],
        font=FONTS["body_bold"],
        padding=(6, 5),
    )
    style.map(
        "Treeview",
        background=[("selected", COLORS["border"])],
        foreground=[("selected", COLORS["accent_mint"])],
    )

    # PanedWindow & Scrollbars
    style.configure("TPanedwindow", background=COLORS["bg_canvas"])
    style.configure("Sash", sashthickness=6, gripcount=0)
    style.configure(
        "Vertical.TScrollbar",
        background=COLORS["bg_surface_alt"],
        troughcolor=COLORS["bg_canvas"],
        bordercolor=COLORS["border"],
        arrowcolor=COLORS["text_muted"],
    )

    return style
