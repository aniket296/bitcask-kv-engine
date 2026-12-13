"""Tabbed Storage Engine X-Ray Visualizer (KeyDir, Segment Map, Benchmarks, Hex & Fault Lab)."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from src.gui.styles import COLORS, FONTS, format_bytes
from src.models.storage_models import BenchmarkResult, KeyDirEntry, SegmentInfo


def format_hex_dump(data: bytes, base_offset: int = 0, width: int = 16) -> str:
    """Format raw bytes into a classic offset | hex bytes | ASCII table."""
    if not data:
        return "(no bytes at this offset)"
    lines: list[str] = []
    for i in range(0, len(data), width):
        chunk = data[i : i + width]
        hex_part = " ".join(f"{b:02X}" for b in chunk)
        ascii_part = "".join(chr(b) if 32 <= b <= 126 else "." for b in chunk)
        lines.append(f"{base_offset + i:08X}:  {hex_part:<{width * 3 - 1}}  | {ascii_part}")
    return "\n".join(lines)


class StorageXRayPanel(tk.Frame):
    """Right-hand 4-tab visual Bitcask internals studio panel."""

    def __init__(
        self,
        parent: tk.Widget,
        on_read_key_preview: Callable[[str], str],
        on_read_hex_slice: Callable[[int, int, int], bytes],
        on_key_selected: Callable[[str, str], None],
        on_inject_bit_flip: Callable[[str], tuple[bool, str]],
        on_inject_torn_write: Callable[[], tuple[bool, str]],
        on_run_recovery: Callable[[], str],
    ) -> None:
        super().__init__(parent, bg=COLORS["bg_canvas"])
        self._on_read_key_preview = on_read_key_preview
        self._on_read_hex_slice = on_read_hex_slice
        self._on_key_selected = on_key_selected
        self._on_inject_bit_flip = on_inject_bit_flip
        self._on_inject_torn_write = on_inject_torn_write
        self._on_run_recovery = on_run_recovery

        self._all_keydir_rows: list[tuple[str, KeyDirEntry]] = []
        self._segments: list[SegmentInfo] = []
        self._benchmarks: list[BenchmarkResult] = []
        self._selected_segment_id: int | None = None

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self._build_keydir_tab()
        self._build_segments_tab()
        self._build_benchmarks_tab()
        self._build_hex_fault_tab()

    # ------------------------------------------------------------------
    # Tab 1: KeyDir Hash Index
    # ------------------------------------------------------------------
    def _build_keydir_tab(self) -> None:
        tab = tk.Frame(self.notebook, bg=COLORS["bg_surface"], padx=10, pady=10)
        self.notebook.add(tab, text="KeyDir Hash Index")

        search_row = tk.Frame(tab, bg=COLORS["bg_surface"])
        search_row.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            search_row,
            text="Filter KeyDir:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_: self._render_keydir_rows())
        ttk.Entry(search_row, textvariable=self.search_var, width=32).pack(
            side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 10)
        )

        self.keydir_count_var = tk.StringVar(value="0 live keys")
        tk.Label(
            search_row,
            textvariable=self.keydir_count_var,
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_mint"],
            font=FONTS["mono_small"],
        ).pack(side=tk.RIGHT)

        tree_frame = tk.Frame(tab, bg=COLORS["bg_console"])
        tree_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 8))

        cols = ("key", "file_id", "record_pos", "value_pos", "value_size", "timestamp")
        self.keydir_tree = ttk.Treeview(tree_frame, columns=cols, show="headings", selectmode="browse")
        headers = {
            "key": ("Key", 220, "w"),
            "file_id": ("File ID", 85, "center"),
            "record_pos": ("Record Offset", 105, "e"),
            "value_pos": ("Value Offset", 105, "e"),
            "value_size": ("Value Bytes", 95, "e"),
            "timestamp": ("Timestamp (ns)", 165, "e"),
        }
        for col, (label, width, anchor) in headers.items():
            self.keydir_tree.heading(col, text=label)
            self.keydir_tree.column(col, width=width, anchor=anchor)

        yscroll = ttk.Scrollbar(tree_frame, orient=tk.VERTICAL, command=self.keydir_tree.yview)
        self.keydir_tree.configure(yscrollcommand=yscroll.set)
        yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.keydir_tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.keydir_tree.bind("<<TreeviewSelect>>", self._on_keydir_select)

        # Selected record value preview
        preview_card = tk.Frame(
            tab,
            bg=COLORS["bg_console"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=10,
            pady=6,
        )
        preview_card.pack(fill=tk.X)
        self.preview_var = tk.StringVar(value="Select any row above to inspect its O(1) value and on-disk frame.")
        tk.Label(
            preview_card,
            textvariable=self.preview_var,
            bg=COLORS["bg_console"],
            fg=COLORS["accent_mint"],
            font=FONTS["mono_small"],
            anchor="w",
            justify=tk.LEFT,
        ).pack(fill=tk.X)

    def update_keydir(self, keydir: dict[bytes, KeyDirEntry]) -> None:
        """Refresh the KeyDir table from BitcaskDB.keydir."""
        rows: list[tuple[str, KeyDirEntry]] = [
            (k.decode("utf-8", errors="replace"), entry) for k, entry in keydir.items()
        ]
        rows.sort(key=lambda pair: pair[0])
        self._all_keydir_rows = rows
        self._render_keydir_rows()

    def _render_keydir_rows(self) -> None:
        query = self.search_var.get().strip().lower()
        self.keydir_tree.delete(*self.keydir_tree.get_children())
        shown = 0
        for key_str, entry in self._all_keydir_rows:
            if query and query not in key_str.lower():
                continue
            self.keydir_tree.insert(
                "",
                tk.END,
                values=(
                    key_str,
                    f"{entry.file_id:06d}.data",
                    f"{entry.record_pos:,}",
                    f"{entry.value_pos:,}",
                    f"{entry.value_size:,}",
                    f"{entry.timestamp}",
                ),
            )
            shown += 1
        self.keydir_count_var.set(f"{shown:,} / {len(self._all_keydir_rows):,} live keys")

    def _on_keydir_select(self, _event: tk.Event) -> None:
        selection = self.keydir_tree.selection()
        if not selection:
            return
        values = self.keydir_tree.item(selection[0], "values")
        if not values:
            return
        key_str = str(values[0])
        seg_name = str(values[1])
        record_pos = int(str(values[2]).replace(",", ""))
        file_id = int(seg_name.split(".")[0])

        preview = self._on_read_key_preview(key_str)
        self.preview_var.set(f"Key '{key_str}' @ {seg_name}[{record_pos}] -> {preview}")

        self.fault_key_var.set(key_str)
        self.hex_offset_var.set(str(record_pos))
        self.select_segment_for_hex(file_id)

        clean_val = "" if preview.startswith("ERR:") else preview
        self._on_key_selected(key_str, clean_val)

    # ------------------------------------------------------------------
    # Tab 2: Segment & Dead-Space Map
    # ------------------------------------------------------------------
    def _build_segments_tab(self) -> None:
        tab = tk.Frame(self.notebook, bg=COLORS["bg_surface"], padx=10, pady=10)
        self.notebook.add(tab, text="Segment & Dead-Space Map")

        legend = tk.Frame(tab, bg=COLORS["bg_surface"])
        legend.pack(fill=tk.X, pady=(0, 8))

        for label, color in [
            ("Live Bytes", COLORS["accent_mint"]),
            ("Stale Overwrites", COLORS["badge_amber"]),
            ("Tombstones", COLORS["badge_rose"]),
            ("Active Segment", COLORS["accent_copper"]),
        ]:
            chip = tk.Frame(legend, bg=COLORS["bg_surface"])
            chip.pack(side=tk.LEFT, padx=(0, 14))
            tk.Frame(chip, bg=color, width=12, height=12).pack(side=tk.LEFT, padx=(0, 5))
            tk.Label(
                chip,
                text=label,
                bg=COLORS["bg_surface"],
                fg=COLORS["text_primary"],
                font=FONTS["small"],
            ).pack(side=tk.LEFT)

        canvas_host = tk.Frame(
            tab,
            bg=COLORS["bg_console"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        canvas_host.pack(fill=tk.BOTH, expand=True)

        self.seg_canvas = tk.Canvas(
            canvas_host,
            bg=COLORS["bg_console"],
            highlightthickness=0,
        )
        seg_scroll = ttk.Scrollbar(canvas_host, orient=tk.VERTICAL, command=self.seg_canvas.yview)
        self.seg_canvas.configure(yscrollcommand=seg_scroll.set)
        seg_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.seg_canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.seg_canvas.bind("<Configure>", lambda _e: self._draw_segment_map())

    def update_segments(self, segments: list[SegmentInfo]) -> None:
        """Update segment list and redraw the stacked dead-space map + Hex selector."""
        self._segments = list(segments)
        self._draw_segment_map()

        seg_names = [s.filename for s in self._segments]
        self.hex_seg_combo["values"] = seg_names
        if seg_names:
            current = self.hex_seg_var.get()
            if current not in seg_names:
                self.hex_seg_var.set(seg_names[-1])
            self._refresh_hex_view()
        else:
            self.hex_seg_var.set("")
            self._set_hex_text("(no segments on disk)")

    def _draw_segment_map(self) -> None:
        c = self.seg_canvas
        c.delete("all")
        width = max(520, c.winfo_width())

        if not self._segments:
            c.create_text(
                width // 2,
                80,
                text="No .data segments yet. Write keys or click 'Seed Fragmented Demo'.",
                fill=COLORS["text_muted"],
                font=FONTS["body"],
            )
            c.configure(scrollregion=(0, 0, width, 160))
            return

        max_bytes = max((s.total_bytes for s in self._segments), default=1)
        max_bytes = max(max_bytes, 1)

        pad_x = 16
        row_h = 68
        bar_left = 148
        bar_max_w = max(200, width - bar_left - 190)

        y = 16
        for seg in self._segments:
            # Segment filename label
            c.create_text(
                pad_x,
                y + 14,
                text=seg.filename,
                fill=COLORS["accent_copper"] if seg.is_active else COLORS["text_primary"],
                font=FONTS["mono_bold"],
                anchor="w",
            )
            # Status badge (ACTIVE / IMMUTABLE + .hint)
            status_txt = "ACTIVE" if seg.is_active else "IMMUTABLE"
            if seg.has_hint:
                status_txt += " + .hint"
            status_color = COLORS["accent_copper"] if seg.is_active else (
                COLORS["accent_mint"] if seg.has_hint else COLORS["text_muted"]
            )
            c.create_text(
                pad_x,
                y + 34,
                text=status_txt,
                fill=status_color,
                font=FONTS["small"],
                anchor="w",
            )

            # Bar background track
            bar_y1 = y + 8
            bar_y2 = y + 32
            c.create_rectangle(
                bar_left,
                bar_y1,
                bar_left + bar_max_w,
                bar_y2,
                fill=COLORS["bg_surface"],
                outline=COLORS["border"],
                width=1,
            )

            if seg.total_bytes > 0:
                seg_w = max(8, int((seg.total_bytes / max_bytes) * bar_max_w))
                live_w = int((seg.live_bytes / seg.total_bytes) * seg_w)
                stale_w = int((seg.stale_bytes / seg.total_bytes) * seg_w)
                tomb_w = max(0, seg_w - live_w - stale_w) if seg.tombstone_bytes > 0 else 0

                cur_x = bar_left
                if live_w > 0:
                    c.create_rectangle(
                        cur_x, bar_y1 + 1, cur_x + live_w, bar_y2 - 1,
                        fill=COLORS["accent_mint"], outline=""
                    )
                    cur_x += live_w
                if stale_w > 0:
                    c.create_rectangle(
                        cur_x, bar_y1 + 1, cur_x + stale_w, bar_y2 - 1,
                        fill=COLORS["badge_amber"], outline=""
                    )
                    cur_x += stale_w
                if tomb_w > 0:
                    c.create_rectangle(
                        cur_x, bar_y1 + 1, cur_x + tomb_w, bar_y2 - 1,
                        fill=COLORS["badge_rose"], outline=""
                    )

            # Right-side summary metrics
            dead_pct = seg.dead_space_pct
            dead_color = (
                COLORS["badge_rose"] if dead_pct > 50 else
                COLORS["badge_amber"] if dead_pct > 25 else
                COLORS["accent_mint"]
            )
            c.create_text(
                bar_left + bar_max_w + 14,
                y + 13,
                text=f"{format_bytes(seg.total_bytes)} ({seg.record_count} recs)",
                fill=COLORS["text_primary"],
                font=FONTS["mono_small"],
                anchor="w",
            )
            c.create_text(
                bar_left + bar_max_w + 14,
                y + 32,
                text=f"Dead: {dead_pct:.1f}%",
                fill=dead_color,
                font=FONTS["mono_small"],
                anchor="w",
            )

            # Subtle breakdown caption below bar
            c.create_text(
                bar_left,
                y + 44,
                text=(
                    f"Live {format_bytes(seg.live_bytes)}  |  "
                    f"Stale {format_bytes(seg.stale_bytes)}  |  "
                    f"Tombstones {format_bytes(seg.tombstone_bytes)}"
                ),
                fill=COLORS["text_muted"],
                font=FONTS["small"],
                anchor="w",
            )

            # Row divider
            c.create_line(
                pad_x, y + row_h - 6, width - pad_x, y + row_h - 6,
                fill=COLORS["border"], width=1
            )
            y += row_h

        c.configure(scrollregion=(0, 0, width, max(y + 12, 200)))

    # ------------------------------------------------------------------
    # Tab 3: Throughput & Latency Benchmarks
    # ------------------------------------------------------------------
    def _build_benchmarks_tab(self) -> None:
        tab = tk.Frame(self.notebook, bg=COLORS["bg_surface"], padx=10, pady=10)
        self.notebook.add(tab, text="Throughput & Latency Benchmarks")

        cols = ("workload", "ops", "ops_sec", "p50", "p95", "p99")
        self.bench_tree = ttk.Treeview(tab, columns=cols, show="headings", height=5)
        bench_headers = {
            "workload": ("Workload", 240, "w"),
            "ops": ("Ops", 80, "e"),
            "ops_sec": ("Ops / sec", 115, "e"),
            "p50": ("P50 (us)", 95, "e"),
            "p95": ("P95 (us)", 95, "e"),
            "p99": ("P99 (us)", 95, "e"),
        }
        for col, (label, width, anchor) in bench_headers.items():
            self.bench_tree.heading(col, text=label)
            self.bench_tree.column(col, width=width, anchor=anchor)
        self.bench_tree.pack(fill=tk.X, pady=(0, 10))

        tk.Label(
            tab,
            text="THROUGHPUT COMPARISON (OPS / SEC)",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_copper"],
            font=FONTS["section"],
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        self.bench_canvas = tk.Canvas(
            tab,
            bg=COLORS["bg_console"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            height=240,
        )
        self.bench_canvas.pack(fill=tk.BOTH, expand=True)
        self.bench_canvas.bind("<Configure>", lambda _e: self._draw_benchmark_chart())

    def update_benchmarks(self, results: list[BenchmarkResult]) -> None:
        """Populate the benchmark table and redraw the throughput comparison chart."""
        self._benchmarks = list(results)
        self.bench_tree.delete(*self.bench_tree.get_children())
        for res in self._benchmarks:
            self.bench_tree.insert(
                "",
                tk.END,
                values=(
                    res.workload_name,
                    f"{res.operations:,}",
                    f"{res.ops_per_sec:,.0f}",
                    f"{res.p50_us:.1f}",
                    f"{res.p95_us:.1f}",
                    f"{res.p99_us:.1f}",
                ),
            )
        self._draw_benchmark_chart()

    def _draw_benchmark_chart(self) -> None:
        c = self.bench_canvas
        c.delete("all")
        w = max(460, c.winfo_width())
        h = max(200, c.winfo_height())

        if not self._benchmarks:
            c.create_text(
                w // 2,
                h // 2,
                text="Click 'Run Benchmark' in the toolbar to measure PUT / Overwrite / O(1) GET throughput.",
                fill=COLORS["text_muted"],
                font=FONTS["body"],
            )
            return

        max_ops = max((r.ops_per_sec for r in self._benchmarks), default=1.0)
        max_ops = max(max_ops, 1.0)
        bar_colors = [COLORS["accent_copper"], COLORS["badge_amber"], COLORS["accent_mint"]]

        pad_l = 24
        pad_r = 24
        bar_max_w = max(160, w - pad_l - pad_r - 120)
        y = 24

        for idx, res in enumerate(self._benchmarks):
            color = bar_colors[idx % len(bar_colors)]
            c.create_text(
                pad_l,
                y,
                text=res.workload_name,
                fill=COLORS["text_primary"],
                font=FONTS["body_bold"],
                anchor="w",
            )
            bar_y1 = y + 18
            bar_y2 = y + 42
            c.create_rectangle(
                pad_l, bar_y1, pad_l + bar_max_w, bar_y2,
                fill=COLORS["bg_surface"], outline=COLORS["border"]
            )
            bar_w = max(6, int((res.ops_per_sec / max_ops) * bar_max_w))
            c.create_rectangle(
                pad_l + 1, bar_y1 + 1, pad_l + bar_w, bar_y2 - 1,
                fill=color, outline=""
            )
            c.create_text(
                pad_l + bar_max_w + 12,
                (bar_y1 + bar_y2) // 2,
                text=f"{res.ops_per_sec:,.0f} ops/s",
                fill=color,
                font=FONTS["mono_bold"],
                anchor="w",
            )
            y += 66

    # ------------------------------------------------------------------
    # Tab 4: Raw Hex Frame & Fault Lab
    # ------------------------------------------------------------------
    def _build_hex_fault_tab(self) -> None:
        tab = tk.Frame(self.notebook, bg=COLORS["bg_surface"], padx=10, pady=10)
        self.notebook.add(tab, text="Raw Hex Frame & Fault Lab")

        ctrl = tk.Frame(tab, bg=COLORS["bg_surface"])
        ctrl.pack(fill=tk.X, pady=(0, 6))

        tk.Label(
            ctrl,
            text="Segment:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT, padx=(0, 4))

        self.hex_seg_var = tk.StringVar()
        self.hex_seg_combo = ttk.Combobox(ctrl, textvariable=self.hex_seg_var, state="readonly", width=15)
        self.hex_seg_combo.pack(side=tk.LEFT, padx=(0, 10))
        self.hex_seg_combo.bind("<<ComboboxSelected>>", lambda _e: self._refresh_hex_view())

        tk.Label(
            ctrl,
            text="Offset:",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT, padx=(0, 4))
        self.hex_offset_var = tk.StringVar(value="0")
        ttk.Entry(ctrl, textvariable=self.hex_offset_var, width=10).pack(side=tk.LEFT, padx=(0, 10))

        ttk.Button(ctrl, text="Inspect Hex", command=self._refresh_hex_view).pack(side=tk.LEFT)

        tk.Label(
            tab,
            text="Binary Frame (20B Header): [CRC32 (4B) | Timestamp (8B) | KeySize (4B) | ValueSize (4B) | Key | Value]",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_mint"],
            font=FONTS["mono_small"],
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        hex_host = tk.Frame(
            tab,
            bg=COLORS["bg_console"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        hex_host.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        self.hex_text = tk.Text(
            hex_host,
            bg=COLORS["bg_console"],
            fg=COLORS["text_primary"],
            font=FONTS["mono_small"],
            wrap=tk.NONE,
            relief=tk.FLAT,
            padx=8,
            pady=8,
            state=tk.DISABLED,
        )
        h_yscroll = ttk.Scrollbar(hex_host, orient=tk.VERTICAL, command=self.hex_text.yview)
        self.hex_text.configure(yscrollcommand=h_yscroll.set)
        h_yscroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.hex_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Safe Educational Fault-Injection Lab
        lab_card = tk.Frame(
            tab,
            bg=COLORS["bg_surface_alt"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=10,
            pady=10,
        )
        lab_card.pack(fill=tk.X)

        tk.Label(
            lab_card,
            text="SAFE BIT-FLIP & TORN-WRITE FAULT LAB",
            bg=COLORS["bg_surface_alt"],
            fg=COLORS["badge_rose"],
            font=FONTS["section"],
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        key_row = tk.Frame(lab_card, bg=COLORS["bg_surface_alt"])
        key_row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            key_row,
            text="Target Key:",
            bg=COLORS["bg_surface_alt"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
        ).pack(side=tk.LEFT, padx=(0, 6))
        self.fault_key_var = tk.StringVar()
        ttk.Entry(key_row, textvariable=self.fault_key_var, width=28).pack(side=tk.LEFT, padx=(0, 8))

        btn_row = tk.Frame(lab_card, bg=COLORS["bg_surface_alt"])
        btn_row.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(
            btn_row,
            text="Inject Bit-Flip on Selected Key",
            style="Danger.TButton",
            command=self._handle_bit_flip,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            btn_row,
            text="Inject Torn Tail Write",
            style="Copper.TButton",
            command=self._handle_torn_write,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            btn_row,
            text="Run Crash Recovery & Reopen",
            style="Mint.TButton",
            command=self._handle_recovery,
        ).pack(side=tk.LEFT)

        self.fault_status_var = tk.StringVar(
            value="Select a key in KeyDir or enter one above to test CRC32 & torn-tail recovery."
        )
        self.fault_status_lbl = tk.Label(
            lab_card,
            textvariable=self.fault_status_var,
            bg=COLORS["bg_console"],
            fg=COLORS["text_muted"],
            font=FONTS["mono_small"],
            anchor="w",
            padx=8,
            pady=5,
        )
        self.fault_status_lbl.pack(fill=tk.X)

    def select_segment_for_hex(self, file_id: int) -> None:
        """Select a segment ID in the Hex Inspector dropdown and refresh the dump."""
        seg_name = f"{file_id:06d}.data"
        self.hex_seg_var.set(seg_name)
        self._refresh_hex_view()

    def _set_hex_text(self, text: str) -> None:
        self.hex_text.configure(state=tk.NORMAL)
        self.hex_text.delete("1.0", tk.END)
        self.hex_text.insert("1.0", text)
        self.hex_text.configure(state=tk.DISABLED)

    def _refresh_hex_view(self) -> None:
        seg_name = self.hex_seg_var.get().strip()
        if not seg_name:
            self._set_hex_text("(no segment selected)")
            return
        try:
            file_id = int(seg_name.split(".")[0])
            offset = max(0, int(self.hex_offset_var.get().strip() or "0"))
        except ValueError:
            self._set_hex_text("Invalid offset value. Enter a non-negative integer.")
            return

        raw = self._on_read_hex_slice(file_id, offset, 512)
        self._set_hex_text(format_hex_dump(raw, base_offset=offset))

    def _handle_bit_flip(self) -> None:
        key = self.fault_key_var.get().strip()
        if not key:
            self.fault_status_var.set("Enter or select a target key before injecting a bit-flip.")
            self.fault_status_lbl.configure(fg=COLORS["badge_amber"])
            return
        ok, msg = self._on_inject_bit_flip(key)
        self.fault_status_var.set(msg)
        self.fault_status_lbl.configure(fg=COLORS["badge_rose"] if ok else COLORS["badge_amber"])
        self._refresh_hex_view()

    def _handle_torn_write(self) -> None:
        ok, msg = self._on_inject_torn_write()
        self.fault_status_var.set(msg)
        self.fault_status_lbl.configure(fg=COLORS["badge_amber"] if ok else COLORS["badge_rose"])
        self._refresh_hex_view()

    def _handle_recovery(self) -> None:
        msg = self._on_run_recovery()
        self.fault_status_var.set(msg)
        self.fault_status_lbl.configure(fg=COLORS["accent_mint"])
        self._refresh_hex_view()
