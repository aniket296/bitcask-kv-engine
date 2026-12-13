"""Top action toolbar for Bitcask KV Storage Studio."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from src.gui.styles import COLORS, FONTS


class StudioToolbar(tk.Frame):
    """Grouped top studio action bar for database, diagnostics, and durability controls."""

    def __init__(
        self,
        parent: tk.Widget,
        on_open_db: Callable[[], None],
        on_seed_demo: Callable[[], None],
        on_compact: Callable[[], None],
        on_benchmark: Callable[[], None],
        on_export_json: Callable[[], None],
        on_import_json: Callable[[], None],
        on_toggle_sync: Callable[[bool], None],
        initial_sync: bool = False,
    ) -> None:
        super().__init__(
            parent,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        self._on_toggle_sync = on_toggle_sync
        self.sync_var = tk.BooleanVar(value=initial_sync)
        self._action_buttons: list[ttk.Button] = []

        # Brand badge on left
        brand_frame = tk.Frame(self, bg=COLORS["bg_surface"])
        brand_frame.pack(side=tk.LEFT, padx=(0, 14))
        tk.Label(
            brand_frame,
            text="BITCASK STUDIO",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_copper"],
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")
        tk.Label(
            brand_frame,
            text="Log-Structured Hash KV Engine",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(anchor="w")

        self._add_divider()

        # Group 1: Database operations
        db_group = tk.Frame(self, bg=COLORS["bg_surface"])
        db_group.pack(side=tk.LEFT, padx=(0, 10))
        btn_open = ttk.Button(db_group, text="Open / New DB...", command=on_open_db)
        btn_seed = ttk.Button(db_group, text="Seed Fragmented Demo", command=on_seed_demo)
        btn_compact = ttk.Button(
            db_group,
            text="Compact / Merge Log",
            style="Copper.TButton",
            command=on_compact,
        )
        btn_open.pack(side=tk.LEFT, padx=(0, 6))
        btn_seed.pack(side=tk.LEFT, padx=(0, 6))
        btn_compact.pack(side=tk.LEFT)
        self._action_buttons.extend([btn_open, btn_seed, btn_compact])

        self._add_divider()

        # Group 2: Diagnostics & Snapshots
        diag_group = tk.Frame(self, bg=COLORS["bg_surface"])
        diag_group.pack(side=tk.LEFT, padx=(0, 10))
        btn_bench = ttk.Button(
            diag_group,
            text="Run Benchmark",
            style="Mint.TButton",
            command=on_benchmark,
        )
        btn_export = ttk.Button(diag_group, text="Export JSON", command=on_export_json)
        btn_import = ttk.Button(diag_group, text="Import JSON", command=on_import_json)
        btn_bench.pack(side=tk.LEFT, padx=(0, 6))
        btn_export.pack(side=tk.LEFT, padx=(0, 6))
        btn_import.pack(side=tk.LEFT)
        self._action_buttons.extend([btn_bench, btn_export, btn_import])

        # Group 3: Durability toggle on the right
        right_group = tk.Frame(self, bg=COLORS["bg_surface"])
        right_group.pack(side=tk.RIGHT)
        self.sync_check = ttk.Checkbutton(
            right_group,
            text="fsync on write",
            variable=self.sync_var,
            style="Studio.TCheckbutton",
            command=self._handle_sync_toggle,
        )
        self.sync_check.pack(side=tk.RIGHT, padx=(6, 0))

    def _add_divider(self) -> None:
        tk.Frame(self, bg=COLORS["border"], width=1, height=28).pack(
            side=tk.LEFT, padx=(0, 12), fill=tk.Y
        )

    def _handle_sync_toggle(self) -> None:
        self._on_toggle_sync(bool(self.sync_var.get()))

    def set_busy(self, busy: bool) -> None:
        """Enable or disable toolbar action buttons during background operations."""
        state = tk.DISABLED if busy else tk.NORMAL
        for btn in self._action_buttons:
            btn.configure(state=state)
