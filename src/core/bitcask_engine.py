"""Embeddable Bitcask Key-Value Storage Engine with KeyDir hash index and crash recovery."""

from __future__ import annotations

import json
import shlex
import threading
import time
from pathlib import Path
from typing import Any, Optional

from src.core.record_codec import (
    HEADER_SIZE,
    decode_record_from_stream,
    encode_record,
    iter_hint_file,
)
from src.core.segment_manager import SegmentManager
from src.models.storage_models import KeyDirEntry, RecoveryReport, SegmentInfo
from src.utils.logger import get_logger


logger = get_logger("engine")


def _to_bytes(data: str | bytes) -> bytes:
    if isinstance(data, bytes):
        return data
    if isinstance(data, str):
        return data.encode("utf-8")
    raise TypeError(f"Expected str or bytes, got {type(data).__name__}")


def _to_str(data: bytes) -> str:
    return data.decode("utf-8", errors="replace")


class BitcaskDB:
    """Thread-safe log-structured hash table Key-Value store (Bitcask engine)."""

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

        self._lock = threading.RLock()
        self._closed = False
        self.keydir: dict[bytes, KeyDirEntry] = {}
        self.recovery_report = RecoveryReport()

        self.segments = SegmentManager(
            db_dir=self.db_dir,
            max_segment_bytes=self.max_segment_bytes,
            sync_on_write=self.sync_on_write,
        )
        self._recover()

    def __enter__(self) -> "BitcaskDB":
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    @property
    def is_closed(self) -> bool:
        """Return True if the database has been closed."""
        return self._closed

    def set_sync_on_write(self, enabled: bool) -> None:
        """Toggle fsync-on-write durability at runtime."""
        with self._lock:
            self.sync_on_write = bool(enabled)
            self.segments.sync_on_write = self.sync_on_write

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("BitcaskDB is closed")

    def _recover(self) -> RecoveryReport:
        """Rebuild in-memory KeyDir from .hint and .data segments, truncating torn tails."""
        start_ns = time.perf_counter_ns()
        report = RecoveryReport()
        self.keydir.clear()

        file_ids = self.segments.list_data_file_ids()
        active_id = self.segments.active_file_id

        for fid in file_ids:
            report.segments_scanned += 1
            data_file = self.segments.data_path(fid)
            hint_file = self.segments.hint_path(fid)

            # Use .hint fast-boot path for immutable segments that have a companion .hint file
            if fid != active_id and hint_file.is_file():
                report.hints_used += 1
                for hint in iter_hint_file(hint_file):
                    self.keydir[hint.key] = KeyDirEntry(
                        file_id=fid,
                        value_size=hint.value_size,
                        value_pos=hint.value_pos,
                        record_pos=hint.record_pos,
                        record_size=hint.record_size,
                        timestamp=hint.timestamp,
                    )
                    report.records_loaded += 1
                continue

            # Replay .data segment sequentially
            torn_offset: Optional[int] = None
            file_size = data_file.stat().st_size if data_file.is_file() else 0

            with data_file.open("rb") as fh:
                while True:
                    pos_before = fh.tell()
                    rec, is_torn = decode_record_from_stream(fh, file_id=fid)
                    if is_torn:
                        torn_offset = pos_before
                        break
                    if rec is None:
                        break

                    if not rec.crc_valid:
                        report.corrupt_records_skipped += 1
                        logger.warning(
                            "Skipped corrupt CRC32 record in %s at offset %d",
                            data_file.name,
                            rec.record_pos,
                        )
                        continue

                    report.records_loaded += 1
                    if rec.is_tombstone:
                        self.keydir.pop(rec.key, None)
                    else:
                        value_pos = rec.record_pos + HEADER_SIZE + len(rec.key)
                        val_size = len(rec.value) if rec.value is not None else 0
                        self.keydir[rec.key] = KeyDirEntry(
                            file_id=fid,
                            value_size=val_size,
                            value_pos=value_pos,
                            record_pos=rec.record_pos,
                            record_size=rec.record_size,
                            timestamp=rec.timestamp,
                        )

            if torn_offset is not None and torn_offset < file_size:
                truncated = file_size - torn_offset
                # Release handles before truncating on Windows
                self.segments.close_segment_handles([fid])
                with data_file.open("r+b") as wfh:
                    wfh.truncate(torn_offset)
                    wfh.flush()
                if fid == active_id:
                    self.segments._open_active_segment(fid)
                report.torn_bytes_truncated += truncated
                logger.warning(
                    "Truncated %d torn tail bytes from %s at offset %d",
                    truncated,
                    data_file.name,
                    torn_offset,
                )

        report.duration_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
        self.recovery_report = report
        logger.info(
            "Recovered DB %s: %d live keys, %d segments (%d hints), %d corrupt skipped, %d torn bytes truncated (%.2f ms)",
            self.db_dir,
            len(self.keydir),
            report.segments_scanned,
            report.hints_used,
            report.corrupt_records_skipped,
            report.torn_bytes_truncated,
            report.duration_ms,
        )
        return report

    def reopen(self) -> RecoveryReport:
        """Close all handles and re-run full cold startup recovery on the same directory."""
        with self._lock:
            self.segments.close()
            self._closed = False
            self.segments = SegmentManager(
                db_dir=self.db_dir,
                max_segment_bytes=self.max_segment_bytes,
                sync_on_write=self.sync_on_write,
            )
            return self._recover()

    def put(self, key: str | bytes, value: str | bytes) -> KeyDirEntry:
        """Append a key-value record to the active segment and update KeyDir."""
        key_bytes = _to_bytes(key)
        val_bytes = _to_bytes(value)
        if not key_bytes:
            raise ValueError("Key must not be empty")

        with self._lock:
            self._ensure_open()
            timestamp = time.time_ns()
            encoded = encode_record(key_bytes, val_bytes, timestamp, is_tombstone=False)
            file_id, record_pos, value_pos = self.segments.append_record(
                encoded, len(key_bytes), len(val_bytes)
            )
            entry = KeyDirEntry(
                file_id=file_id,
                value_size=len(val_bytes),
                value_pos=value_pos,
                record_pos=record_pos,
                record_size=len(encoded),
                timestamp=timestamp,
            )
            self.keydir[key_bytes] = entry
            return entry

    def get(self, key: str | bytes, verify_crc: bool = True) -> Optional[bytes]:
        """Perform an O(1) KeyDir lookup and single-seek disk read for key."""
        key_bytes = _to_bytes(key)
        with self._lock:
            self._ensure_open()
            entry = self.keydir.get(key_bytes)
            if entry is None:
                return None

            record = self.segments.read_value_at(
                file_id=entry.file_id,
                record_pos=entry.record_pos,
                record_size=entry.record_size,
            )
            if verify_crc and not record.crc_valid:
                raise ValueError(
                    f"CRC32 checksum mismatch for key '{_to_str(key_bytes)}' "
                    f"in {self.segments.format_data_filename(entry.file_id)} at offset {entry.record_pos}"
                )
            return record.value

    def get_str(self, key: str, verify_crc: bool = True) -> Optional[str]:
        """Retrieve a UTF-8 string value for key, or None if not found."""
        raw = self.get(key, verify_crc=verify_crc)
        return None if raw is None else _to_str(raw)

    def delete(self, key: str | bytes) -> bool:
        """Delete key by appending a tombstone frame and removing it from KeyDir."""
        key_bytes = _to_bytes(key)
        with self._lock:
            self._ensure_open()
            existed = key_bytes in self.keydir
            if not existed:
                return False

            timestamp = time.time_ns()
            encoded = encode_record(key_bytes, None, timestamp, is_tombstone=True)
            self.segments.append_record(encoded, len(key_bytes), 0)
            self.keydir.pop(key_bytes, None)
            return True

    def keys(self) -> list[str]:
        """Return a sorted list of all live keys decoded as UTF-8 strings."""
        with self._lock:
            self._ensure_open()
            return sorted(_to_str(k) for k in self.keydir.keys())

    def scan_prefix(self, prefix: str) -> list[tuple[str, str]]:
        """Return sorted (key, value) pairs for all live keys starting with prefix."""
        prefix_bytes = _to_bytes(prefix)
        with self._lock:
            self._ensure_open()
            matching_keys = sorted(k for k in self.keydir.keys() if k.startswith(prefix_bytes))
            results: list[tuple[str, str]] = []
            for kb in matching_keys:
                val = self.get(kb, verify_crc=True)
                results.append((_to_str(kb), "" if val is None else _to_str(val)))
            return results

    def get_segment_diagnostics(self) -> list[SegmentInfo]:
        """Scan all .data segments and compute exact live, stale, and tombstone byte counts."""
        with self._lock:
            self._ensure_open()
            diagnostics: list[SegmentInfo] = []
            active_id = self.segments.active_file_id

            for fid in self.segments.list_data_file_ids():
                data_file = self.segments.data_path(fid)
                total_bytes = data_file.stat().st_size if data_file.is_file() else 0
                live_bytes = 0
                stale_bytes = 0
                tombstone_bytes = 0
                record_count = 0

                if data_file.is_file() and total_bytes > 0:
                    with data_file.open("rb") as fh:
                        while True:
                            rec, is_torn = decode_record_from_stream(fh, file_id=fid)
                            if is_torn or rec is None:
                                break
                            record_count += 1
                            if rec.is_tombstone:
                                tombstone_bytes += rec.record_size
                            else:
                                current = self.keydir.get(rec.key)
                                if (
                                    current is not None
                                    and current.file_id == fid
                                    and current.record_pos == rec.record_pos
                                ):
                                    live_bytes += rec.record_size
                                else:
                                    stale_bytes += rec.record_size

                diagnostics.append(
                    SegmentInfo(
                        file_id=fid,
                        filename=self.segments.format_data_filename(fid),
                        is_active=(fid == active_id),
                        has_hint=self.segments.has_hint(fid),
                        total_bytes=total_bytes,
                        live_bytes=live_bytes,
                        stale_bytes=stale_bytes,
                        tombstone_bytes=tombstone_bytes,
                        record_count=record_count,
                    )
                )

            return diagnostics

    def get_stats(self) -> dict[str, Any]:
        """Return high-level storage metrics and recovery report summary."""
        with self._lock:
            self._ensure_open()
            segs = self.get_segment_diagnostics()
            total_disk_bytes = sum(s.total_bytes for s in segs)
            live_bytes = sum(s.live_bytes for s in segs)
            stale_bytes = sum(s.stale_bytes for s in segs)
            tombstone_bytes = sum(s.tombstone_bytes for s in segs)
            dead_bytes = stale_bytes + tombstone_bytes
            dead_space_pct = (dead_bytes / total_disk_bytes * 100.0) if total_disk_bytes > 0 else 0.0

            return {
                "db_dir": str(self.db_dir),
                "live_keys": len(self.keydir),
                "segment_count": len(segs),
                "active_segment_id": self.segments.active_file_id,
                "active_segment_name": self.segments.format_data_filename(self.segments.active_file_id),
                "total_disk_bytes": total_disk_bytes,
                "live_bytes": live_bytes,
                "stale_bytes": stale_bytes,
                "tombstone_bytes": tombstone_bytes,
                "dead_space_pct": dead_space_pct,
                "sync_on_write": self.sync_on_write,
                "max_segment_bytes": self.max_segment_bytes,
                "recovery_report": self.recovery_report,
            }

    def export_json(self, json_path: str | Path) -> int:
        """Export all live key-value pairs to a formatted JSON snapshot file."""
        target = Path(json_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            self._ensure_open()
            snapshot: dict[str, str] = {}
            for key_bytes in sorted(self.keydir.keys()):
                val = self.get(key_bytes, verify_crc=True)
                snapshot[_to_str(key_bytes)] = "" if val is None else _to_str(val)

        target.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False), encoding="utf-8")
        return len(snapshot)

    def import_json(self, json_path: str | Path) -> int:
        """Import key-value pairs from a JSON object file into the store."""
        source = Path(json_path)
        payload = json.loads(source.read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("JSON snapshot must be a top-level object mapping keys to values")

        count = 0
        with self._lock:
            self._ensure_open()
            for key, value in payload.items():
                val_str = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                self.put(str(key), val_str)
                count += 1
        return count

    def execute_command(self, command_line: str) -> str:
        """Execute an interactive Bitcask shell command and return formatted output."""
        raw = command_line.strip()
        if not raw:
            return ""

        try:
            tokens = shlex.split(raw)
        except ValueError as exc:
            return f"ERR: Invalid command syntax ({exc})"

        cmd = tokens[0].upper()

        if cmd == "HELP":
            return (
                "Available Bitcask Shell Commands:\n"
                "  PUT <key> <value>   Append a key-value frame to the active segment\n"
                "  GET <key>           O(1) KeyDir lookup + CRC32-verified disk seek\n"
                "  DEL <key>           Append a tombstone (0xFFFFFFFF) and remove key\n"
                "  KEYS                List all live keys in KeyDir\n"
                "  PREFIX <prefix>     Scan all live keys matching prefix\n"
                "  COMPACT             Merge immutable segments and reclaim dead space\n"
                "  STATS               Display live keys, disk bytes, and dead-space %\n"
                "  HELP                Show this command reference"
            )

        if cmd == "PUT":
            if len(tokens) < 3:
                return "ERR: Usage: PUT <key> <value>"
            key = tokens[1]
            # Preserve spaces in unquoted multi-word values cleanly
            parts = raw.split(None, 2)
            value = tokens[2] if len(tokens) == 3 else parts[2]
            t0 = time.perf_counter_ns()
            entry = self.put(key, value)
            elapsed_us = (time.perf_counter_ns() - t0) / 1_000.0
            return (
                f"OK PUT '{key}' ({entry.value_size}B) -> "
                f"{self.segments.format_data_filename(entry.file_id)} @ offset {entry.record_pos} "
                f"({elapsed_us:.1f} us)"
            )

        if cmd == "GET":
            if len(tokens) != 2:
                return "ERR: Usage: GET <key>"
            key = tokens[1]
            t0 = time.perf_counter_ns()
            try:
                val = self.get_str(key, verify_crc=True)
            except ValueError as exc:
                return f"ERR: {exc}"
            elapsed_us = (time.perf_counter_ns() - t0) / 1_000.0
            if val is None:
                return f"(nil) Key '{key}' not found ({elapsed_us:.1f} us)"
            return f"\"{val}\"  [CRC32 OK | {elapsed_us:.1f} us]"

        if cmd == "DEL":
            if len(tokens) != 2:
                return "ERR: Usage: DEL <key>"
            key = tokens[1]
            t0 = time.perf_counter_ns()
            deleted = self.delete(key)
            elapsed_us = (time.perf_counter_ns() - t0) / 1_000.0
            if not deleted:
                return f"(0) Key '{key}' not found ({elapsed_us:.1f} us)"
            return f"(1) Tombstone appended for '{key}' ({elapsed_us:.1f} us)"

        if cmd == "KEYS":
            all_keys = self.keys()
            if not all_keys:
                return "(empty KeyDir)"
            return f"{len(all_keys)} live key(s):\n" + "\n".join(f"  - {k}" for k in all_keys)

        if cmd == "PREFIX":
            if len(tokens) != 2:
                return "ERR: Usage: PREFIX <prefix>"
            matches = self.scan_prefix(tokens[1])
            if not matches:
                return f"(no keys matching prefix '{tokens[1]}')"
            lines = [f"{len(matches)} match(es) for '{tokens[1]}':"]
            for k, v in matches:
                lines.append(f"  {k} = {v}")
            return "\n".join(lines)

        if cmd == "STATS":
            st = self.get_stats()
            return (
                f"DB Directory   : {st['db_dir']}\n"
                f"Live Keys      : {st['live_keys']}\n"
                f"Segments       : {st['segment_count']} (Active: {st['active_segment_name']})\n"
                f"Disk Footprint : {st['total_disk_bytes']:,} bytes "
                f"(Live: {st['live_bytes']:,}B | Stale: {st['stale_bytes']:,}B | Tombstones: {st['tombstone_bytes']:,}B)\n"
                f"Dead Space     : {st['dead_space_pct']:.1f}%\n"
                f"fsync on write : {st['sync_on_write']}"
            )

        if cmd == "COMPACT":
            from src.core.compaction_engine import CompactionEngine

            cstats = CompactionEngine().compact(self)
            return (
                f"OK COMPACT in {cstats.duration_ms:.2f} ms | "
                f"Segments: {cstats.segments_before} -> {cstats.segments_after} | "
                f"Reclaimed: {cstats.bytes_reclaimed:,} bytes | "
                f"Live rewritten: {cstats.live_keys_rewritten} | "
                f"Tombstones purged: {cstats.tombstones_purged}"
            )

        return f"ERR: Unknown command '{cmd}'. Type HELP for available commands."

    def close(self) -> None:
        """Flush and close all segment file handles cleanly."""
        with self._lock:
            if not self._closed:
                self.segments.close()
                self._closed = True
