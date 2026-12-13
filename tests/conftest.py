"""Pytest fixtures for isolated BitcaskDB storage engine tests."""

from __future__ import annotations

from pathlib import Path
import tkinter as tk
from typing import Iterator

import pytest

from src.core.bitcask_engine import BitcaskDB
from src.gui.styles import apply_studio_theme


@pytest.fixture(scope="session")
def tk_session_root() -> Iterator[tk.Tk]:
    """Single session-scoped Tcl/Tk root for Windows Python 3.14 test stability."""
    root = tk.Tk()
    root.withdraw()
    apply_studio_theme(root)
    try:
        yield root
    finally:
        try:
            root.destroy()
        except tk.TclError:
            pass


@pytest.fixture
def db_dir(tmp_path: Path) -> Path:
    """Return an isolated temporary directory for a Bitcask database."""
    target = tmp_path / "bitcask_test_db"
    target.mkdir(parents=True, exist_ok=True)
    return target


@pytest.fixture
def bitcask_db(db_dir: Path) -> Iterator[BitcaskDB]:
    """Yield an isolated BitcaskDB instance with 1024-byte segments and close cleanly."""
    db = BitcaskDB(db_dir=db_dir, max_segment_bytes=1024, sync_on_write=False)
    try:
        yield db
    finally:
        db.close()
