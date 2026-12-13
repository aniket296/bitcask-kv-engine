"""Automated Tkinter/TTK frontend component and interaction tests."""

from __future__ import annotations

import tkinter as tk
from typing import Iterator

import pytest

from src.gui.components.kpi_strip import KpiStrip
from src.gui.components.kv_console import KVConsolePanel
from src.gui.components.storage_xray import StorageXRayPanel, format_hex_dump
from src.gui.components.toolbar import StudioToolbar
from src.gui.styles import COLORS, apply_studio_theme
from src.models.storage_models import BenchmarkResult, KeyDirEntry, SegmentInfo


@pytest.fixture
def tk_root(tk_session_root: tk.Tk) -> Iterator[tk.Toplevel]:
    """Provide an isolated, cleanly destroyed Toplevel with studio theme applied."""
    win = tk.Toplevel(tk_session_root)
    win.withdraw()
    try:
        yield win
    finally:
        win.update_idletasks()
        try:
            win.destroy()
        except tk.TclError:
            pass


# ---------------------------------------------------------------------------
# 2.1 Toolbar & Storage KPI Strip
# ---------------------------------------------------------------------------


def test_toolbar_callbacks_and_busy_toggle(tk_root: tk.Tk) -> None:
    events: list[str] = []
    toolbar = StudioToolbar(
        tk_root,
        on_open_db=lambda: events.append("open"),
        on_seed_demo=lambda: events.append("seed"),
        on_compact=lambda: events.append("compact"),
        on_benchmark=lambda: events.append("bench"),
        on_export_json=lambda: events.append("export"),
        on_import_json=lambda: events.append("import"),
        on_toggle_sync=lambda enabled: events.append(f"sync:{enabled}"),
        initial_sync=False,
    )
    toolbar.pack(fill=tk.X)
    tk_root.update_idletasks()

    # Invoke every action button programmatically
    for btn in toolbar._action_buttons:
        btn.invoke()
    assert events == ["open", "seed", "compact", "bench", "export", "import"]

    # Toggle fsync checkbutton
    toolbar.sync_check.invoke()
    assert toolbar.sync_var.get() is True
    assert events[-1] == "sync:True"

    # Toggle busy state cleanly
    toolbar.set_busy(True)
    assert all(str(btn["state"]) == "disabled" for btn in toolbar._action_buttons)
    toolbar.set_busy(False)
    assert all(str(btn["state"]) == "normal" for btn in toolbar._action_buttons)


def test_kpi_strip_color_thresholds_and_throughput(tk_root: tk.Tk) -> None:
    strip = KpiStrip(tk_root)
    strip.pack(fill=tk.X)
    tk_root.update_idletasks()

    # 0 keys / 0 B (Mint)
    strip.refresh(
        {
            "live_keys": 0,
            "total_disk_bytes": 0,
            "live_bytes": 0,
            "dead_space_pct": 0.0,
            "active_segment_name": "000001.data",
            "segment_count": 1,
        }
    )
    assert strip.card_keys._value_lbl.cget("text") == "0"
    assert strip.card_dead._value_lbl.cget("fg") == COLORS["accent_mint"]

    # 65% dead space (Rose-Crimson)
    strip.refresh(
        {
            "live_keys": 120,
            "total_disk_bytes": 131072,
            "live_bytes": 45875,
            "dead_space_pct": 65.0,
            "active_segment_name": "000004.data",
            "segment_count": 4,
        }
    )
    assert strip.card_dead._value_lbl.cget("text") == "65.0%"
    assert strip.card_dead._value_lbl.cget("fg") == COLORS["badge_rose"]

    # 30% dead space (Amber)
    strip.refresh(
        {
            "live_keys": 120,
            "total_disk_bytes": 65536,
            "live_bytes": 45875,
            "dead_space_pct": 30.0,
            "active_segment_name": "000004.data",
            "segment_count": 4,
        }
    )
    assert strip.card_dead._value_lbl.cget("fg") == COLORS["badge_amber"]

    # 5% dead space (Mint Teal)
    strip.refresh(
        {
            "live_keys": 120,
            "total_disk_bytes": 48000,
            "live_bytes": 45600,
            "dead_space_pct": 5.0,
            "active_segment_name": "000005.data",
            "segment_count": 2,
        }
    )
    assert strip.card_dead._value_lbl.cget("fg") == COLORS["accent_mint"]

    # Benchmark throughput card
    strip.set_throughput(125430.5, "Random Point Reads (O(1) GET)")
    assert "125,430" in strip.card_throughput._value_lbl.cget("text") or "125,431" in strip.card_throughput._value_lbl.cget("text")


# ---------------------------------------------------------------------------
# 2.2 Interactive KV Command Shell & Quick Record Editor
# ---------------------------------------------------------------------------


def test_kv_console_quick_editor_shell_and_history(tk_root: tk.Tk) -> None:
    store: dict[str, str] = {}
    executed: list[str] = []

    def _put(k: str, v: str) -> tuple[bool, str]:
        store[k] = v
        return True, f"PUT OK {k}"

    def _get(k: str) -> tuple[bool, str | None, str]:
        if k in store:
            return True, store[k], f"GET hit {k}"
        return True, None, f"GET miss {k}"

    def _del(k: str) -> tuple[bool, str]:
        if k in store:
            del store[k]
            return True, f"DEL OK {k}"
        return False, f"DEL miss {k}"

    def _exec(cmd: str) -> str:
        executed.append(cmd)
        return f"OK: {cmd}"

    panel = KVConsolePanel(
        tk_root,
        on_put=_put,
        on_get=_get,
        on_delete=_del,
        on_execute_command=_exec,
    )
    panel.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()

    # Quick-form PUT / GET / DEL
    panel.load_key_value("user:1", "Alice")
    panel._handle_put()
    assert store["user:1"] == "Alice"
    assert "PUT OK" in panel.readout_var.get()

    panel.value_var.set("")
    panel._handle_get()
    assert panel.value_var.get() == "Alice"
    assert "GET hit" in panel.readout_var.get()

    panel._handle_delete()
    assert "user:1" not in store
    assert "DEL OK" in panel.readout_var.get()

    # Empty key validation
    panel.load_key_value("", "")
    panel._handle_put()
    assert "cannot be empty" in panel.readout_var.get()

    # Shell execution via entry box & chips
    for cmd in ("PUT user:1 Alice", "GET user:1", "STATS", "HELP"):
        panel.cmd_var.set(cmd)
        panel._on_enter()
    assert executed == ["PUT user:1 Alice", "GET user:1", "STATS", "HELP"]

    # Up / Down command history navigation
    dummy_event = tk.Event()
    panel._on_history_up(dummy_event)
    assert panel.cmd_var.get() == "HELP"
    panel._on_history_up(dummy_event)
    assert panel.cmd_var.get() == "STATS"
    panel._on_history_down(dummy_event)
    assert panel.cmd_var.get() == "HELP"
    panel._on_history_down(dummy_event)
    assert panel.cmd_var.get() == ""

    panel.clear_console()
    assert panel.console_text.get("1.0", tk.END).strip() == ""


# ---------------------------------------------------------------------------
# 2.3 Tabbed Storage Engine X-Ray Visualizer
# ---------------------------------------------------------------------------


def test_storage_xray_all_four_tabs_and_canvas_resizes(tk_root: tk.Tk) -> None:
    selected_events: list[tuple[str, str]] = []
    fault_events: list[str] = []

    panel = StorageXRayPanel(
        tk_root,
        on_read_key_preview=lambda k: f"preview-val-for-{k}",
        on_read_hex_slice=lambda fid, off, ln: b"\xAA\xBB\xCC\xDD" + f"seg{fid}".encode("ascii") if fid > 0 else b"",
        on_key_selected=lambda k, v: selected_events.append((k, v)),
        on_inject_bit_flip=lambda k: (fault_events.append(f"flip:{k}") or True, f"Flipped {k}"),
        on_inject_torn_write=lambda: (fault_events.append("torn") or True, "Appended 11B torn tail"),
        on_run_recovery=lambda: (fault_events.append("recover") or "Recovered cleanly"),
    )
    panel.pack(fill=tk.BOTH, expand=True)
    tk_root.update_idletasks()

    # Tab 1: KeyDir Hash Index — populate, filter, and select row
    keydir = {
        b"alpha:1": KeyDirEntry(1, 10, 27, 0, 37, 1000),
        b"beta:2": KeyDirEntry(1, 12, 63, 37, 38, 2000),
        b"alpha:3": KeyDirEntry(2, 8, 27, 0, 35, 3000),
    }
    panel.update_keydir(keydir)
    assert len(panel.keydir_tree.get_children()) == 3

    panel.search_var.set("alpha")
    tk_root.update_idletasks()
    filtered_items = panel.keydir_tree.get_children()
    assert len(filtered_items) == 2

    panel.keydir_tree.selection_set(filtered_items[0])
    panel._on_keydir_select(tk.Event())
    assert "preview-val-for-alpha:1" in panel.preview_var.get()
    assert selected_events[-1][0] == "alpha:1"
    assert panel.fault_key_var.get() == "alpha:1"

    # Tab 2: Segment & Dead-Space Map — 0 segments, 1 empty segment, 10 fragmented segments + resizes
    panel.update_segments([])
    panel._draw_segment_map()

    panel.update_segments(
        [SegmentInfo(1, "000001.data", True, False, 0, 0, 0, 0, 0)]
    )
    panel._draw_segment_map()

    ten_segs = [
        SegmentInfo(
            file_id=i,
            filename=f"{i:06d}.data",
            is_active=(i == 10),
            has_hint=(i < 10 and i % 2 == 0),
            total_bytes=4096,
            live_bytes=1500,
            stale_bytes=2000,
            tombstone_bytes=596,
            record_count=40,
        )
        for i in range(1, 11)
    ]
    panel.update_segments(ten_segs)
    for test_width in (1, 900):
        panel.seg_canvas.configure(width=test_width, height=300)
        tk_root.update_idletasks()
        panel._draw_segment_map()
    assert len(panel.seg_canvas.find_all()) > 20

    # Tab 3: Throughput & Latency Benchmarks — empty & populated
    panel.update_benchmarks([])
    panel._draw_benchmark_chart()

    bench_data = [
        BenchmarkResult("Sequential Writes (PUT)", 1000, 50.0, 20000.0, 40.0, 80.0, 120.0, 64000),
        BenchmarkResult("Random Overwrites (Fragmentation)", 1000, 55.0, 18181.8, 45.0, 90.0, 150.0, 64000),
        BenchmarkResult("Random Point Reads (O(1) GET)", 1000, 20.0, 50000.0, 15.0, 30.0, 60.0, 0),
    ]
    panel.update_benchmarks(bench_data)
    panel.bench_canvas.configure(width=700, height=260)
    tk_root.update_idletasks()
    panel._draw_benchmark_chart()
    assert len(panel.bench_tree.get_children()) == 3
    assert len(panel.bench_canvas.find_all()) >= 9

    # Tab 4: Raw Hex Frame & Fault Lab
    assert "(no bytes at this offset)" in format_hex_dump(b"")
    dump = format_hex_dump(b"\x8A\x3Fhello", base_offset=0)
    assert "00000000:" in dump and "8A 3F" in dump and "hello" in dump

    panel.select_segment_for_hex(1)
    assert "AA BB CC DD" in panel.hex_text.get("1.0", tk.END)

    panel._handle_bit_flip()
    panel._handle_torn_write()
    panel._handle_recovery()
    assert fault_events == ["flip:alpha:1", "torn", "recover"]
