"""Main Tkinter/TTK application coordinator for Bitcask KV Storage Studio."""

from __future__ import annotations

import json
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from src.core.benchmark_runner import BitcaskBenchmarkRunner, FaultInjectionLab
from src.core.bitcask_engine import BitcaskDB
from src.core.compaction_engine import CompactionEngine
from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.kv_console import KVConsolePanel
from src.gui.components.storage_xray import StorageXRayPanel
from src.gui.components.toolbar import StudioToolbar
from src.gui.styles import COLORS, FONTS, apply_studio_theme, format_bytes
from src.models.storage_models import BenchmarkResult, CompactionStats
from src.utils.config import get_asset_path, load_config
from src.utils.logger import get_logger


logger = get_logger("gui")


class BitcaskStudioApp:
    """Native Windows High-DPI Bitcask Storage Engine X-Ray Studio."""

    def __init__(self, root: tk.Tk, initial_db_dir: Path | None = None) -> None:
        self.root = root
        self.config = load_config()
        self._busy = False
        self._fault_lab = FaultInjectionLab()
        self._ui_queue: queue.Queue[Callable[[], None]] = queue.Queue()
        self._poll_after_id: str | None = None

        self.root.title("Bitcask KV Storage Studio — Log-Structured Hash Engine")
        self.root.geometry("1400x860")
        self.root.minsize(1120, 700)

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

        rep = self.db.recovery_report
        self.refresh_all(
            f"Loaded {rep.records_loaded:,} records across {rep.segments_scanned} segment(s) "
            f"({rep.hints_used} .hint fast-boot) in {rep.duration_ms:.2f} ms"
        )
        self._schedule_ui_poll()

    def _schedule_ui_poll(self) -> None:
        """Schedule main-thread polling of the worker UI callback queue."""
        try:
            self._poll_after_id = self.root.after(20, self._poll_ui_queue)
        except tk.TclError:
            self._poll_after_id = None

    def _poll_ui_queue(self) -> None:
        """Drain callbacks posted by background worker threads on the Tk main thread."""
        self.drain_ui_queue()
        if not self.db.is_closed:
            self._schedule_ui_poll()

    def drain_ui_queue(self) -> None:
        """Execute all currently queued UI callbacks on the main thread."""
        while True:
            try:
                cb = self._ui_queue.get_nowait()
            except queue.Empty:
                break
            cb()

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

        # 1. Top action toolbar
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

        # 2. Upper 5-card KPI strip
        self.kpi_strip = KpiStrip(outer)
        self.kpi_strip.pack(fill=tk.X, pady=(0, 8))

        # 3. Center split workspace (KV Console left, Storage X-Ray right)
        self.paned = ttk.PanedWindow(outer, orient=tk.HORIZONTAL)
        self.paned.pack(fill=tk.BOTH, expand=True)

        self.kv_console = KVConsolePanel(
            self.paned,
            on_put=self._handle_quick_put,
            on_get=self._handle_quick_get,
            on_delete=self._handle_quick_delete,
            on_execute_command=self._handle_shell_command,
        )
        self.storage_xray = StorageXRayPanel(
            self.paned,
            on_read_key_preview=self._handle_key_preview,
            on_read_hex_slice=self._handle_read_hex_slice,
            on_key_selected=self._handle_keydir_selected,
            on_inject_bit_flip=self._handle_inject_bit_flip,
            on_inject_torn_write=self._handle_inject_torn_write,
            on_run_recovery=self._handle_run_recovery,
        )

        self.paned.add(self.kv_console, weight=2)
        self.paned.add(self.storage_xray, weight=3)

        # 4. Bottom status bar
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

    def _set_busy(self, busy: bool, status: str | None = None) -> None:
        self._busy = busy
        self.toolbar.set_busy(busy)
        if status:
            self.status_var.set(status)

    def refresh_all(self, status_message: str | None = None) -> None:
        """Refresh KPI strip, KeyDir table, Segment Dead-Space Map, and status bar."""
        stats = self.db.get_stats()
        segments = self.db.get_segment_diagnostics()

        self.kpi_strip.refresh(stats)
        self.storage_xray.update_keydir(self.db.keydir)
        self.storage_xray.update_segments(segments)
        self.db_path_var.set(f"DB: {self.db.db_dir}")
        if status_message:
            self.status_var.set(status_message)

    # ------------------------------------------------------------------
    # Quick Record Editor & Shell callbacks
    # ------------------------------------------------------------------
    def _handle_quick_put(self, key: str, value: str) -> tuple[bool, str]:
        try:
            t0 = time.perf_counter_ns()
            entry = self.db.put(key, value)
            us = (time.perf_counter_ns() - t0) / 1_000.0
            msg = (
                f"PUT OK in {us:.1f} us | {self.db.segments.format_data_filename(entry.file_id)} "
                f"@ offset {entry.record_pos} ({entry.record_size}B frame)"
            )
            self.refresh_all(msg)
            return True, msg
        except Exception as exc:
            return False, f"ERR: {exc}"

    def _handle_quick_get(self, key: str) -> tuple[bool, str | None, str]:
        t0 = time.perf_counter_ns()
        try:
            val = self.db.get_str(key, verify_crc=True)
            us = (time.perf_counter_ns() - t0) / 1_000.0
            if val is None:
                return True, None, f"GET miss in {us:.1f} us | Key '{key}' not in KeyDir"
            return True, val, f"GET hit in {us:.1f} us | CRC32 OK ({len(val.encode('utf-8'))}B)"
        except ValueError as exc:
            return False, None, f"ERR: {exc}"
        except Exception as exc:
            return False, None, f"ERR: {exc}"

    def _handle_quick_delete(self, key: str) -> tuple[bool, str]:
        t0 = time.perf_counter_ns()
        try:
            deleted = self.db.delete(key)
            us = (time.perf_counter_ns() - t0) / 1_000.0
            if not deleted:
                return False, f"DEL miss in {us:.1f} us | Key '{key}' not found"
            msg = f"DEL OK in {us:.1f} us | Tombstone (0xFFFFFFFF) appended for '{key}'"
            self.refresh_all(msg)
            return True, msg
        except Exception as exc:
            return False, f"ERR: {exc}"

    def _handle_shell_command(self, cmd: str) -> str:
        output = self.db.execute_command(cmd)
        upper = cmd.strip().upper()
        if upper.startswith(("PUT ", "DEL ", "COMPACT")):
            self.refresh_all(f"Executed shell command: {upper.split()[0]}")
        return output

    # ------------------------------------------------------------------
    # Storage X-Ray & Fault Lab callbacks
    # ------------------------------------------------------------------
    def _handle_key_preview(self, key: str) -> str:
        try:
            val = self.db.get_str(key, verify_crc=True)
            if val is None:
                return "(nil)"
            return val if len(val) <= 140 else (val[:137] + "...")
        except ValueError as exc:
            return f"ERR: {exc}"

    def _handle_read_hex_slice(self, file_id: int, offset: int, length: int) -> bytes:
        return self.db.segments.read_raw_hex_slice(file_id, offset=offset, length=length)

    def _handle_keydir_selected(self, key: str, value: str) -> None:
        self.kv_console.load_key_value(key, value)

    def _handle_inject_bit_flip(self, key: str) -> tuple[bool, str]:
        ok, msg = self._fault_lab.inject_bit_flip(self.db, key)
        self.kv_console.append_system_line(msg, is_error=ok)
        self.status_var.set(msg)
        return ok, msg

    def _handle_inject_torn_write(self) -> tuple[bool, str]:
        ok, msg = self._fault_lab.inject_torn_write(self.db)
        self.kv_console.append_system_line(msg, is_error=False)
        self.refresh_all(msg)
        return ok, msg

    def _handle_run_recovery(self) -> str:
        rep = self._fault_lab.trigger_crash_recovery(self.db)
        msg = (
            f"Recovery complete in {rep.duration_ms:.2f} ms | "
            f"Segments: {rep.segments_scanned} ({rep.hints_used} hints) | "
            f"Records: {rep.records_loaded} | "
            f"Corrupt skipped: {rep.corrupt_records_skipped} | "
            f"Torn truncated: {rep.torn_bytes_truncated} B"
        )
        self.kv_console.append_system_line(msg)
        self.refresh_all(msg)
        return msg

    # ------------------------------------------------------------------
    # Toolbar Actions & Background Workers
    # ------------------------------------------------------------------
    def _on_open_db(self) -> None:
        if self._busy:
            return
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
            msg = (
                f"Opened {selected} ({rep.records_loaded:,} records, "
                f"{rep.hints_used} .hint fast-boot in {rep.duration_ms:.2f} ms)"
            )
            self.kv_console.append_system_line(msg)
            self.refresh_all(msg)
        except Exception as exc:
            messagebox.showerror("Open DB Failed", str(exc))

    def _on_seed_demo(self) -> None:
        if self._busy:
            return
        # Write 40 keys, overwrite 20 twice, delete 8 so multi-segment fragmentation & tombstones shine
        for i in range(40):
            payload = json.dumps(
                {
                    "user_id": i,
                    "version": 1,
                    "tier": "starter",
                    "bio": f"Initial profile record #{i:02d} " + ("x" * 1200),
                }
            )
            self.db.put(f"user:{i:02d}", payload)

        for i in range(20):
            for version in (2, 3):
                payload = json.dumps(
                    {
                        "user_id": i,
                        "version": version,
                        "tier": "pro" if version == 3 else "plus",
                        "bio": f"Updated v{version} profile #{i:02d} " + ("y" * 1200),
                    }
                )
                self.db.put(f"user:{i:02d}", payload)

        for i in range(8):
            self.db.delete(f"user:{i:02d}")

        msg = (
            "Seeded fragmented demo: 40 keys written, 20 overwritten twice (stale amber), "
            "8 deleted (tombstone rose). Click 'Compact / Merge Log' to reclaim space!"
        )
        self.kv_console.append_system_line(msg)
        self.refresh_all(msg)
        # Switch to Segment & Dead-Space Map tab so user sees the fragmentation immediately
        self.storage_xray.notebook.select(1)

    def _on_compact(self) -> None:
        if self._busy:
            return
        self._set_busy(True, "Compacting immutable segments and writing .hint files...")

        def _worker() -> None:
            try:
                cstats = CompactionEngine().compact(self.db)
                self._ui_queue.put(lambda c=cstats: self._on_compact_done(c, None))
            except Exception as exc:
                self._ui_queue.put(lambda e=exc: self._on_compact_done(None, e))

        threading.Thread(target=_worker, daemon=True, name="bitcask-compact").start()

    def _on_compact_done(self, cstats: CompactionStats | None, error: Exception | None) -> None:
        self._set_busy(False)
        if error is not None:
            messagebox.showerror("Compaction Failed", str(error))
            self.status_var.set(f"Compaction failed: {error}")
            return
        assert cstats is not None
        msg = (
            f"Compaction done in {cstats.duration_ms:.2f} ms | "
            f"Segments: {cstats.segments_before} -> {cstats.segments_after} | "
            f"Reclaimed: {format_bytes(cstats.bytes_reclaimed)} | "
            f"Live rewritten: {cstats.live_keys_rewritten} | "
            f"Tombstones purged: {cstats.tombstones_purged}"
        )
        self.kv_console.append_system_line(msg)
        self.refresh_all(msg)
        self.storage_xray.notebook.select(1)

    def _on_benchmark(self) -> None:
        if self._busy:
            return
        num_ops = self.config.default_benchmark_ops
        self._set_busy(True, f"Running {num_ops:,}-op throughput & latency benchmark suite...")

        def _progress(text: str) -> None:
            self._ui_queue.put(lambda t=text: self.status_var.set(t))

        def _worker() -> None:
            try:
                results = BitcaskBenchmarkRunner().run_suite(
                    self.db, num_ops=num_ops, progress_cb=_progress
                )
                self._ui_queue.put(lambda r=results: self._on_benchmark_done(r, None))
            except Exception as exc:
                self._ui_queue.put(lambda e=exc: self._on_benchmark_done(None, e))

        threading.Thread(target=_worker, daemon=True, name="bitcask-bench").start()

    def _on_benchmark_done(
        self, results: list[BenchmarkResult] | None, error: Exception | None
    ) -> None:
        self._set_busy(False)
        if error is not None:
            messagebox.showerror("Benchmark Failed", str(error))
            self.status_var.set(f"Benchmark failed: {error}")
            return
        assert results is not None
        self.storage_xray.update_benchmarks(results)
        best = max(results, key=lambda r: r.ops_per_sec)
        self.kpi_strip.set_throughput(best.ops_per_sec, best.workload_name)
        msg = (
            f"Benchmark complete ({results[0].operations:,} ops/workload) | "
            f"Peak: {best.ops_per_sec:,.0f} ops/s ({best.workload_name})"
        )
        self.kv_console.append_system_line(msg)
        self.refresh_all(msg)
        self.storage_xray.notebook.select(2)

    def _on_export_json(self) -> None:
        if self._busy:
            return
        target = filedialog.asksaveasfilename(
            title="Export Bitcask Live Snapshot to JSON",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
        )
        if not target:
            return
        try:
            count = self.db.export_json(target)
            msg = f"Exported {count:,} live keys to {Path(target).name}"
            self.kv_console.append_system_line(msg)
            self.refresh_all(msg)
        except Exception as exc:
            messagebox.showerror("Export Failed", str(exc))

    def _on_import_json(self) -> None:
        if self._busy:
            return
        source = filedialog.askopenfilename(
            title="Import JSON Snapshot into Bitcask",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")],
        )
        if not source:
            return
        try:
            count = self.db.import_json(source)
            msg = f"Imported {count:,} keys from {Path(source).name}"
            self.kv_console.append_system_line(msg)
            self.refresh_all(msg)
        except Exception as exc:
            messagebox.showerror("Import Failed", str(exc))

    def _on_toggle_sync(self, enabled: bool) -> None:
        self.db.set_sync_on_write(enabled)
        msg = f"Durability mode updated: fsync on write = {'ON' if enabled else 'OFF'}"
        self.kv_console.append_system_line(msg)
        self.status_var.set(msg)

    def _on_close(self) -> None:
        if self._poll_after_id is not None:
            try:
                self.root.after_cancel(self._poll_after_id)
            except tk.TclError:
                pass
            self._poll_after_id = None
        try:
            self.db.close()
        finally:
            self.root.destroy()
