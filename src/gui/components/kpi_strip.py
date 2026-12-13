"""5-card storage KPI strip for Bitcask KV Storage Studio."""

from __future__ import annotations

import tkinter as tk
from typing import Any

from src.gui.styles import COLORS, FONTS, format_bytes


class _KpiCard(tk.Frame):
    """Single elevated Obsidian-Indigo KPI metric card."""

    def __init__(self, parent: tk.Widget, title: str, accent_color: str) -> None:
        super().__init__(
            parent,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=12,
            pady=8,
        )
        # Top thin accent indicator bar
        self._bar = tk.Frame(self, bg=accent_color, height=3)
        self._bar.pack(fill=tk.X, side=tk.TOP, pady=(0, 6))

        self._title_lbl = tk.Label(
            self,
            text=title.upper(),
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["kpi_label"],
            anchor="w",
        )
        self._title_lbl.pack(fill=tk.X)

        self._value_lbl = tk.Label(
            self,
            text="--",
            bg=COLORS["bg_surface"],
            fg=accent_color,
            font=FONTS["kpi_value"],
            anchor="w",
        )
        self._value_lbl.pack(fill=tk.X, pady=(2, 0))

        self._sub_lbl = tk.Label(
            self,
            text="",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
            anchor="w",
        )
        self._sub_lbl.pack(fill=tk.X)

    def update_metric(self, value: str, subtitle: str = "", color: str | None = None) -> None:
        self._value_lbl.configure(text=value)
        self._sub_lbl.configure(text=subtitle)
        if color:
            self._value_lbl.configure(fg=color)
            self._bar.configure(bg=color)


class KpiStrip(tk.Frame):
    """Horizontal strip of 5 real-time Bitcask storage engine KPI cards."""

    def __init__(self, parent: tk.Widget) -> None:
        super().__init__(parent, bg=COLORS["bg_canvas"])
        for col in range(5):
            self.grid_columnconfigure(col, weight=1, uniform="kpi")

        self.card_keys = _KpiCard(self, "Live Keys", COLORS["accent_mint"])
        self.card_disk = _KpiCard(self, "Disk Footprint", COLORS["text_primary"])
        self.card_dead = _KpiCard(self, "Dead Space %", COLORS["accent_mint"])
        self.card_segment = _KpiCard(self, "Active Segment", COLORS["accent_copper"])
        self.card_throughput = _KpiCard(self, "Last Throughput", COLORS["accent_mint"])

        cards = [
            self.card_keys,
            self.card_disk,
            self.card_dead,
            self.card_segment,
            self.card_throughput,
        ]
        for idx, card in enumerate(cards):
            pad_r = 0 if idx == len(cards) - 1 else 8
            card.grid(row=0, column=idx, sticky="nsew", padx=(0, pad_r))

        self.card_throughput.update_metric("Ready", "Click Run Benchmark", COLORS["text_muted"])

    def refresh(self, stats: dict[str, Any]) -> None:
        """Update the storage KPI cards from BitcaskDB.get_stats()."""
        live_keys = int(stats.get("live_keys", 0))
        total_bytes = int(stats.get("total_disk_bytes", 0))
        live_bytes = int(stats.get("live_bytes", 0))
        dead_pct = float(stats.get("dead_space_pct", 0.0))
        active_name = str(stats.get("active_segment_name", "000001.data"))
        seg_count = int(stats.get("segment_count", 0))

        self.card_keys.update_metric(
            f"{live_keys:,}",
            "O(1) KeyDir Entries",
            COLORS["accent_mint"],
        )
        self.card_disk.update_metric(
            format_bytes(total_bytes),
            f"Live: {format_bytes(live_bytes)}",
            COLORS["text_primary"],
        )

        if dead_pct > 50.0:
            dead_color = COLORS["badge_rose"]
            dead_hint = "High fragmentation - Compact!"
        elif dead_pct > 25.0:
            dead_color = COLORS["badge_amber"]
            dead_hint = "Moderate dead space"
        else:
            dead_color = COLORS["accent_mint"]
            dead_hint = "Compact & healthy"

        self.card_dead.update_metric(f"{dead_pct:.1f}%", dead_hint, dead_color)
        self.card_segment.update_metric(
            active_name,
            f"{seg_count} total segment(s)",
            COLORS["accent_copper"],
        )

    def set_throughput(self, ops_per_sec: float, workload_label: str) -> None:
        """Update the 5th KPI card with the latest benchmark throughput."""
        self.card_throughput.update_metric(
            f"{ops_per_sec:,.0f} ops/s",
            workload_label,
            COLORS["accent_mint"],
        )
