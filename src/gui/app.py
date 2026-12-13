"""Main Tkinter/TTK application coordinator for Bitcask KV Storage Studio."""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

from src.core.bitcask_engine import BitcaskDB
from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.toolbar import StudioToolbar
from src.gui.styles import COLORS, FONTS, apply_studio_theme
from src.utils.config import get_asset_path, load_config
from src.utils.logger import get_logger


logger = get_logger("gui")


class BitcaskStudioApp:
    """Native Windows High-DPI Bitcask Storage Engine X-Ray Studio."""

    def __init__(self, root: tk.Tk, initial_db_dir: Path | None = None) -> None:
        self.root = root
        self.config = load_config()
        self.root.title("Bitcask KV Storage Studio — Log-Structured Hash Engine")
        self.root.geometry("1360x840")
        self.root.minsize(1080, 680)

        apply_studio_theme(self.root)
        self._apply_window_icon()

        db_path = initial_db_dir or self.config.default_db_dir
        self.db = BitcaskDB(
            db_dir=db_path,
            max_segment_bytes=self.config.max_segment_bytes,
            sync_on_write=self.config.sync_on_write,
        )

        self._build_layout()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh_all("Studio initialized.")

    def _apply_window_icon(self) -> None:
        icon_path = get_asset_path("app_icon.ico")
        if icon_path.is_file():
            try:
                self.root.iconbitmap(str(icon_path))
            except tk.TclError:
                pass

    def _build_layout(self) -> None:
        outer = tk.Frame(self.root, bg=COLORS["bg_canvas"], padx=10, pady=10)
        outer.pack(fill=tk.BOTH, expand=True)

        self.toolbar = StudioToolbar(
            outer,
            on_open_db=self._on_open_db,
            on_seed_demo=self._on_seed_demo,
            on_compact=self._on_compact,
            on_benchmark=self._on_benchmark,
            on_export_json=self._on_export_json,
            on_import_json=self._on_import_json,
            on_toggle_sync=self._on_toggle_sync,
            initial_sync=self.db.sync_on_write,
        )
        self.toolbar.pack(fill=tk.X, pady=(0, 8))

        self.kpi_strip = KpiStrip(outer)
        self.kpi_strip.pack(fill=tk.X, pady=(0, 8))

        self.workspace_host = tk.Frame(outer, bg=COLORS["bg_canvas"])
        self.workspace_host.pack(fill=tk.BOTH, expand=True)

        # Bottom status bar
        status_bar = tk.Frame(
            outer,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=10,
            pady=5,
        )
        status_bar.pack(fill=tk.X, pady=(8, 0))

        self.db_path_var = tk.StringVar(value=f"DB: {self.db.db_dir}")
        self.status_var = tk.StringVar(value="Ready")

        tk.Label(
            status_bar,
            textvariable=self.db_path_var,
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_mint"],
            font=FONTS["mono_small"],
        ).pack(side=tk.LEFT)

        tk.Label(
            status_bar,
            textvariable=self.status_var,
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["small"],
        ).pack(side=tk.RIGHT)

    def refresh_all(self, status_message: str | None = None) -> None:
        """Refresh KPI metrics and status bar."""
        stats = self.db.get_stats()
        self.kpi_strip.refresh(stats)
        self.db_path_var.set(f"DB: {self.db.db_dir}")
        if status_message:
            self.status_var.set(status_message)

    def _on_open_db(self) -> None:
        selected = filedialog.askdirectory(
            title="Select or Create Bitcask Database Directory",
            initialdir=str(self.db.db_dir.parent),
        )
        if not selected:
            return
        try:
            self.db.close()
            self.db = BitcaskDB(
                db_dir=Path(selected),
                max_segment_bytes=self.config.max_segment_bytes,
                sync_on_write=bool(self.toolbar.sync_var.get()),
            )
            rep = self.db.recovery_report
            self.refresh_all(
                f"Opened {selected} ({rep.records_loaded} records, {rep.hints_used} hints in {rep.duration_ms:.1f} ms)"
            )
        except Exception as exc:
            messagebox.showerror("Open DB Failed", str(exc))

    def _on_seed_demo(self) -> None:
        for i in range(40):
            self.db.put(f"demo:key:{i:02d}", f"v1-payload-{i:02d}-" + ("A" * 48))
        for i in range(20):
            self.db.put(f"demo:key:{i:02d}", f"v2-updated-{i:02d}-" + ("B" * 48))
            self.db.put(f"demo:key:{i:02d}", f"v3-final-{i:02d}-" + ("C" * 32))
        for i in range(8):
            self.db.delete(f"demo:key:{i:02d}")
        self.refresh_all("Seeded fragmented demo (40 keys, 40 overwrites, 8 tombstones).")

    def _on_compact(self) -> None:
        from src.core.compaction_engine import CompactionEngine

        cstats = CompactionEngine().compact(self.db)
        self.refresh_all(
            f"Compacted in {cstats.duration_ms:.1f} ms | Reclaimed {cstats.bytes_reclaimed:,} B | "
            f"Purged {cstats.tombstones_purged} tombstones"
        )

    def _on_benchmark(self) -> None:
        from src.core.benchmark_runner import BitcaskBenchmarkRunner

        results = BitcaskBenchmarkRunner().run_suite(self.db, num_ops=self.config.default_benchmark_ops)
        if results:
            self.kpi_strip.set_throughput(results[-1].ops_per_sec, results[-1].workload_name)
        self.refresh_all("Benchmark suite completed.")

    def _on_export_json(self) -> None:
        target = filedialog.asksaveasfilename(
            title="Export Bitcask Snapshot to JSON",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
        )
        if not target:
            return
        count = self.db.export_json(target)
        self.refresh_all(f"Exported {count:,} live keys to {Path(target).name}")

    def _on_import_json(self) -> None:
        source = filedialog.askopenfilename(
            title="Import JSON Snapshot into Bitcask",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
        )
        if not source:
            return
        count = self.db.import_json(source)
        self.refresh_all(f"Imported {count:,} keys from {Path(source).name}")

    def _on_toggle_sync(self, enabled: bool) -> None:
        self.db.set_sync_on_write(enabled)
        self.status_var.set(f"Durability mode: fsync on write = {'ON' if enabled else 'OFF'}")

    def _on_close(self) -> None:
        try:
            self.db.close()
        finally:
            self.root.destroy()
