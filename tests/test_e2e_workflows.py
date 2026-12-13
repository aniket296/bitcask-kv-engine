"""Full-stack end-to-end (E2E) workflow tests booting BitcaskStudioApp against isolated temp DBs."""

from __future__ import annotations

import time
import tkinter as tk
from dataclasses import replace
from pathlib import Path
from typing import Iterator

import pytest

from src.gui.app import BitcaskStudioApp


def _wait_for_idle(root: tk.Tk, app: BitcaskStudioApp, timeout_s: float = 5.0) -> None:
    """Pump Tk events cleanly until background worker finishes."""
    deadline = time.perf_counter() + timeout_s
    while app._busy and time.perf_counter() < deadline:
        root.update()
        time.sleep(0.01)
    root.update()
    assert not app._busy, "Background worker did not finish before timeout"


@pytest.fixture
def studio_app(
    tk_session_root: tk.Tk,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[tuple[tk.Toplevel, BitcaskStudioApp]]:
    """Boot a full BitcaskStudioApp inside an isolated Toplevel pointed at a temp studio home."""
    monkeypatch.setenv("BITCASK_STUDIO_HOME", str(tmp_path / "studio_home"))
    monkeypatch.setenv("DEFAULT_BENCHMARK_OPS", "120")

    win = tk.Toplevel(tk_session_root)
    win.withdraw()
    app = BitcaskStudioApp(win, initial_db_dir=tmp_path / "e2e_db")  # type: ignore[arg-type]
    win.update_idletasks()
    try:
        yield win, app
    finally:
        if not app.db.is_closed:
            app._on_close()
        else:
            try:
                win.destroy()
            except tk.TclError:
                pass


def test_e2e_app_boot_and_clean_shutdown(
    tk_session_root: tk.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("BITCASK_STUDIO_HOME", str(tmp_path / "home"))
    db_path = tmp_path / "boot_db"

    win = tk.Toplevel(tk_session_root)
    win.withdraw()
    app = BitcaskStudioApp(win, initial_db_dir=db_path)  # type: ignore[arg-type]
    win.update_idletasks()

    assert app.toolbar is not None
    assert app.kpi_strip is not None
    assert app.kv_console is not None
    assert app.storage_xray is not None
    assert not app.db.is_closed

    # Simulate WM_DELETE_WINDOW clean shutdown
    app._on_close()
    assert app.db.is_closed is True

    # Confirm Windows file locks were released (data file can be deleted cleanly)
    for data_file in db_path.glob("*.data"):
        data_file.unlink()


def test_e2e_fragmented_demo_to_live_compaction(
    studio_app: tuple[tk.Tk, BitcaskStudioApp],
) -> None:
    root, app = studio_app

    app._on_seed_demo()
    root.update_idletasks()

    stats_before = app.db.get_stats()
    assert stats_before["dead_space_pct"] > 30.0
    assert len(app.storage_xray._segments) >= 2

    # Trigger background compaction worker and wait for completion
    app._on_compact()
    _wait_for_idle(root, app)

    stats_after = app.db.get_stats()
    assert stats_after["dead_space_pct"] == 0.0
    assert stats_after["total_disk_bytes"] < stats_before["total_disk_bytes"]
    assert any(seg.has_hint for seg in app.storage_xray._segments)
    assert "Compaction done" in app.status_var.get()


def test_e2e_quick_record_and_shell_live_sync(
    studio_app: tuple[tk.Tk, BitcaskStudioApp],
) -> None:
    root, app = studio_app

    app.kv_console.run_command("PUT alpha 123")
    root.update_idletasks()

    assert app.kpi_strip.card_keys._value_lbl.cget("text") == "1"
    tree_keys = [
        app.storage_xray.keydir_tree.item(iid, "values")[0]
        for iid in app.storage_xray.keydir_tree.get_children()
    ]
    assert "alpha" in tree_keys

    app.kv_console.run_command("DEL alpha")
    root.update_idletasks()

    assert app.kpi_strip.card_keys._value_lbl.cget("text") == "0"
    assert len(app.storage_xray.keydir_tree.get_children()) == 0
    total_tombstones = sum(seg.tombstone_bytes for seg in app.storage_xray._segments)
    assert total_tombstones > 0


def test_e2e_fault_injection_and_crash_recovery_flow(
    studio_app: tuple[tk.Tk, BitcaskStudioApp],
) -> None:
    root, app = studio_app

    app.kv_console.load_key_value("victim:1", "payload-for-crc-test")
    app.kv_console._handle_put()
    app.kv_console.load_key_value("survivor:2", "intact-value")
    app.kv_console._handle_put()
    root.update_idletasks()

    # Select victim:1 in Fault Lab and inject bit-flip
    app.storage_xray.fault_key_var.set("victim:1")
    app.storage_xray._handle_bit_flip()

    # Attempt GET via Quick Record Editor -> graceful CRC32 error surfaced without crashing
    app.kv_console.load_key_value("victim:1", "")
    app.kv_console._handle_get()
    assert "CRC32 checksum mismatch" in app.kv_console.readout_var.get()

    # Inject torn tail write and trigger Crash Recovery & Reopen
    app.storage_xray._handle_torn_write()
    app.storage_xray._handle_recovery()
    root.update_idletasks()

    assert "Torn truncated: 11 B" in app.storage_xray.fault_status_var.get()
    assert "Corrupt skipped: 1" in app.storage_xray.fault_status_var.get()
    assert app.db.get_str("survivor:2") == "intact-value"
    assert app.db.get_str("victim:1") is None


def test_e2e_benchmark_and_json_export_import_roundtrip(
    studio_app: tuple[tk.Tk, BitcaskStudioApp],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    root, app = studio_app
    app.config = replace(app.config, default_benchmark_ops=120)

    # 1. Run benchmark suite in background worker
    app._on_benchmark()
    _wait_for_idle(root, app)

    assert len(app.storage_xray.bench_tree.get_children()) == 3
    for res in app.storage_xray._benchmarks:
        assert res.ops_per_sec > 0
        assert 0.0 <= res.p50_us <= res.p95_us <= res.p99_us

    # Capture ground-truth live snapshot
    expected_kv = {k: app.db.get_str(k) for k in app.db.keys()}
    assert len(expected_kv) == 120

    # 2. Export live keys to JSON via mocked dialog
    snapshot_path = tmp_path / "snapshot.json"
    monkeypatch.setattr(
        "src.gui.app.filedialog.asksaveasfilename",
        lambda **_kwargs: str(snapshot_path),
    )
    app._on_export_json()
    assert snapshot_path.is_file()

    # 3. Switch to a fresh empty DB directory via mocked dialog
    fresh_dir = tmp_path / "fresh_import_db"
    fresh_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(
        "src.gui.app.filedialog.askdirectory",
        lambda **_kwargs: str(fresh_dir),
    )
    app._on_open_db()
    assert app.db.keys() == []

    # 4. Import JSON snapshot and assert 100% key-value parity
    monkeypatch.setattr(
        "src.gui.app.filedialog.askopenfilename",
        lambda **_kwargs: str(snapshot_path),
    )
    app._on_import_json()
    actual_kv = {k: app.db.get_str(k) for k in app.db.keys()}
    assert actual_kv == expected_kv
