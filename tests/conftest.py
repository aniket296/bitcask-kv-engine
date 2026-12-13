"""Pytest fixtures for isolated BitcaskDB storage engine tests."""

from __future__ import annotations

from pathlib import Path
from typing import Iterator

import pytest

from src.core.bitcask_engine import BitcaskDB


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
