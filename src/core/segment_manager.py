"""Append-only segment file manager for Bitcask .data and .hint files."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import BinaryIO, Optional

from src.core.record_codec import HEADER_SIZE, decode_record_bytes
from src.models.storage_models import LogRecord


SEGMENT_DATA_PATTERN = re.compile(r"^(\d{6})\.data$")
SEGMENT_HINT_PATTERN = re.compile(r"^(\d{6})\.hint$")


class SegmentManager:
    """Manages append-only .data segments, .hint files, rotation, and O(1) random reads."""

    def __init__(
        self,
        db_dir: str | Path,
        max_segment_bytes: int = 65536,
        sync_on_write: bool = False,
    ) -> None:
        self.db_dir = Path(db_dir)
        self.db_dir.mkdir(parents=True, exist_ok=True)
        self.max_segment_bytes = max(256, int(max_segment_bytes))
        self.sync_on_write = bool(sync_on_write)

        self._active_file_id: int = 0
        self._active_handle: Optional[BinaryIO] = None
        self._active_size: int = 0
        self._read_handles: dict[int, BinaryIO] = {}

        existing_ids = self.list_data_file_ids()
        if existing_ids:
            self._open_active_segment(existing_ids[-1])
        else:
            self._open_active_segment(1)

    @property
    def active_file_id(self) -> int:
        """ID of the currently writable active .data segment."""
        return self._active_file_id

    @property
    def active_size(self) -> int:
        """Current byte length of the active .data segment."""
        return self._active_size

    @staticmethod
    def format_data_filename(file_id: int) -> str:
        """Format a segment ID into zero-padded 000001.data filename."""
        return f"{file_id:06d}.data"

    @staticmethod
    def format_hint_filename(file_id: int) -> str:
        """Format a segment ID into zero-padded 000001.hint filename."""
        return f"{file_id:06d}.hint"

    def data_path(self, file_id: int) -> Path:
        """Return full Path to a .data segment file."""
        return self.db_dir / self.format_data_filename(file_id)

    def hint_path(self, file_id: int) -> Path:
        """Return full Path to a .hint file."""
        return self.db_dir / self.format_hint_filename(file_id)

    def has_hint(self, file_id: int) -> bool:
        """Return True if a companion .hint file exists for file_id."""
        return self.hint_path(file_id).is_file()

    def list_data_file_ids(self) -> list[int]:
        """Return all existing .data segment IDs sorted in ascending order."""
        ids: list[int] = []
        if not self.db_dir.exists():
            return ids
        for entry in self.db_dir.iterdir():
            if entry.is_file():
                match = SEGMENT_DATA_PATTERN.match(entry.name)
                if match:
                    ids.append(int(match.group(1)))
        ids.sort()
        return ids

    def get_segment_size(self, file_id: int) -> int:
        """Return the current size in bytes of a .data segment."""
        if file_id == self._active_file_id and self._active_handle is not None:
            return self._active_size
        path = self.data_path(file_id)
        return path.stat().st_size if path.is_file() else 0

    def next_available_file_id(self) -> int:
        """Return the next unused segment file ID."""
        existing = self.list_data_file_ids()
        highest = max(existing[-1] if existing else 0, self._active_file_id)
        return highest + 1

    def _open_active_segment(self, file_id: int) -> None:
        """Open file_id as the active append-only segment."""
        if self._active_handle is not None:
            try:
                self._active_handle.flush()
                self._active_handle.close()
            except OSError:
                pass
            self._active_handle = None

        path = self.data_path(file_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._active_handle = path.open("ab")
        self._active_file_id = file_id
        self._active_size = path.stat().st_size

    def rotate_active_segment(self, new_file_id: Optional[int] = None) -> int:
        """Seal the current active segment and open a fresh active segment."""
        target_id = new_file_id if new_file_id is not None else self.next_available_file_id()
        self._open_active_segment(target_id)
        return target_id

    def refresh_active_size(self) -> int:
        """Re-sync active_size from disk (e.g., after torn-tail truncation)."""
        path = self.data_path(self._active_file_id)
        if self._active_handle is not None:
            self._active_handle.flush()
        self._active_size = path.stat().st_size if path.is_file() else 0
        return self._active_size

    def append_record(
        self,
        encoded_bytes: bytes,
        key_len: int,
        val_len: int,
    ) -> tuple[int, int, int]:
        """Append an encoded record frame to the active segment, rotating if needed.

        Returns:
            (file_id, record_pos, value_pos)
        """
        frame_len = len(encoded_bytes)
        if self._active_size > 0 and (self._active_size + frame_len) > self.max_segment_bytes:
            self.rotate_active_segment()

        if self._active_handle is None:
            self._open_active_segment(self._active_file_id or 1)

        assert self._active_handle is not None
        record_pos = self._active_size
        self._active_handle.write(encoded_bytes)
        self._active_handle.flush()
        if self.sync_on_write:
            os.fsync(self._active_handle.fileno())

        self._active_size += frame_len
        value_pos = record_pos + HEADER_SIZE + key_len
        return self._active_file_id, record_pos, value_pos

    def _get_read_handle(self, file_id: int) -> BinaryIO:
        """Return a cached read-only binary handle for file_id."""
        handle = self._read_handles.get(file_id)
        if handle is None or handle.closed:
            path = self.data_path(file_id)
            if not path.is_file():
                raise FileNotFoundError(f"Segment file not found: {path}")
            handle = path.open("rb")
            self._read_handles[file_id] = handle
        return handle

    def read_value_at(self, file_id: int, record_pos: int, record_size: int) -> LogRecord:
        """Perform an O(1) seek+read of a single record frame and verify its CRC32."""
        handle = self._get_read_handle(file_id)
        handle.seek(record_pos)
        raw = handle.read(record_size)
        return decode_record_bytes(raw, file_id=file_id, record_pos=record_pos)

    def read_raw_hex_slice(self, file_id: int, offset: int = 0, length: int = 512) -> bytes:
        """Read raw bytes from a segment for the GUI Hex Frame Inspector."""
        path = self.data_path(file_id)
        if not path.is_file():
            return b""
        safe_offset = max(0, int(offset))
        safe_length = max(0, int(length))
        with path.open("rb") as fh:
            fh.seek(safe_offset)
            return fh.read(safe_length)

    def close_segment_handles(self, file_ids: list[int]) -> None:
        """Close cached read/write handles for the specified file_ids (Windows lock safety)."""
        for fid in file_ids:
            rh = self._read_handles.pop(fid, None)
            if rh is not None and not rh.closed:
                try:
                    rh.close()
                except OSError:
                    pass
            if fid == self._active_file_id and self._active_handle is not None:
                try:
                    self._active_handle.flush()
                    self._active_handle.close()
                except OSError:
                    pass
                self._active_handle = None

    def delete_segment(self, file_id: int) -> None:
        """Close handles and delete both .data and .hint files for file_id."""
        self.close_segment_handles([file_id])
        for target in (self.data_path(file_id), self.hint_path(file_id)):
            if target.is_file():
                target.unlink()

    def close(self) -> None:
        """Flush and close all open segment file descriptors cleanly."""
        if self._active_handle is not None:
            try:
                self._active_handle.flush()
                self._active_handle.close()
            except OSError:
                pass
            self._active_handle = None

        for rh in list(self._read_handles.values()):
            if not rh.closed:
                try:
                    rh.close()
                except OSError:
                    pass
        self._read_handles.clear()
