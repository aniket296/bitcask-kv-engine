"""Bitcask log compaction (merge) engine and .hint file writer."""

from __future__ import annotations

import os
import time
from typing import BinaryIO, Optional

from src.core.bitcask_engine import BitcaskDB
from src.core.record_codec import (
    HEADER_SIZE,
    decode_record_from_stream,
    encode_hint,
    encode_record,
)
from src.models.storage_models import CompactionStats, KeyDirEntry
from src.utils.logger import get_logger


logger = get_logger("compaction")


class CompactionEngine:
    """Merges fragmented .data segments into compacted segments with companion .hint files."""

    def compact(self, db: BitcaskDB) -> CompactionStats:
        """Compact all segments containing data, rewrite live keys, purge tombstones, and reclaim space."""
        start_ns = time.perf_counter_ns()

        with db._lock:
            db._ensure_open()

            existing_ids = db.segments.list_data_file_ids()
            segments_before = len(existing_ids)
            bytes_before = sum(db.segments.get_segment_size(fid) for fid in existing_ids)

            if not existing_ids or bytes_before == 0:
                duration_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                return CompactionStats(
                    segments_before=segments_before,
                    segments_after=segments_before,
                    bytes_before=bytes_before,
                    bytes_after=bytes_before,
                    bytes_reclaimed=0,
                    live_keys_rewritten=0,
                    tombstones_purged=0,
                    duration_ms=duration_ms,
                )

            # Determine immutable candidates; rotate active segment if it has data so
            # even a single fragmented segment is compacted cleanly.
            if db.segments.active_size > 0:
                db.segments.rotate_active_segment()

            active_id = db.segments.active_file_id
            immutable_ids = [fid for fid in db.segments.list_data_file_ids() if fid != active_id]

            if not immutable_ids:
                duration_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0
                return CompactionStats(
                    segments_before=segments_before,
                    segments_after=len(db.segments.list_data_file_ids()),
                    bytes_before=bytes_before,
                    bytes_after=bytes_before,
                    bytes_reclaimed=0,
                    live_keys_rewritten=0,
                    tombstones_purged=0,
                    duration_ms=duration_ms,
                )

            # Allocate fresh segment IDs for compacted output above all existing IDs
            next_compact_id = db.segments.next_available_file_id()
            current_compact_id: Optional[int] = None
            data_fh: Optional[BinaryIO] = None
            hint_fh: Optional[BinaryIO] = None
            current_compact_size = 0

            new_keydir_updates: dict[bytes, KeyDirEntry] = {}
            live_keys_rewritten = 0
            tombstones_purged = 0
            compacted_ids: list[int] = []

            def _close_compact_writers() -> None:
                nonlocal data_fh, hint_fh
                if data_fh is not None:
                    data_fh.flush()
                    if db.sync_on_write:
                        os.fsync(data_fh.fileno())
                    data_fh.close()
                    data_fh = None
                if hint_fh is not None:
                    hint_fh.flush()
                    if db.sync_on_write:
                        os.fsync(hint_fh.fileno())
                    hint_fh.close()
                    hint_fh = None

            def _open_next_compact_writer() -> None:
                nonlocal next_compact_id, current_compact_id, data_fh, hint_fh, current_compact_size
                _close_compact_writers()
                current_compact_id = next_compact_id
                next_compact_id += 1
                compacted_ids.append(current_compact_id)
                data_fh = db.segments.data_path(current_compact_id).open("wb")
                hint_fh = db.segments.hint_path(current_compact_id).open("wb")
                current_compact_size = 0

            try:
                for fid in immutable_ids:
                    seg_path = db.segments.data_path(fid)
                    if not seg_path.is_file():
                        continue
                    with seg_path.open("rb") as rfh:
                        while True:
                            rec, is_torn = decode_record_from_stream(rfh, file_id=fid)
                            if is_torn or rec is None:
                                break
                            if not rec.crc_valid:
                                continue
                            if rec.is_tombstone:
                                tombstones_purged += 1
                                continue

                            current_entry = db.keydir.get(rec.key)
                            if (
                                current_entry is None
                                or current_entry.file_id != fid
                                or current_entry.record_pos != rec.record_pos
                            ):
                                continue

                            encoded = encode_record(
                                rec.key,
                                rec.value,
                                rec.timestamp,
                                is_tombstone=False,
                            )
                            frame_len = len(encoded)
                            if (
                                data_fh is None
                                or (current_compact_size > 0 and current_compact_size + frame_len > db.max_segment_bytes)
                            ):
                                _open_next_compact_writer()

                            assert data_fh is not None and hint_fh is not None and current_compact_id is not None
                            record_pos = current_compact_size
                            value_pos = record_pos + HEADER_SIZE + len(rec.key)
                            val_size = len(rec.value) if rec.value is not None else 0

                            data_fh.write(encoded)
                            current_compact_size += frame_len

                            new_entry = KeyDirEntry(
                                file_id=current_compact_id,
                                value_size=val_size,
                                value_pos=value_pos,
                                record_pos=record_pos,
                                record_size=frame_len,
                                timestamp=rec.timestamp,
                            )
                            hint_fh.write(encode_hint(new_entry, rec.key))
                            new_keydir_updates[rec.key] = new_entry
                            live_keys_rewritten += 1
            finally:
                _close_compact_writers()

            # Atomically point KeyDir entries to the newly compacted segments
            for key_bytes, updated_entry in new_keydir_updates.items():
                db.keydir[key_bytes] = updated_entry

            # Rotate active segment to sit strictly AFTER the newly compacted segment IDs
            # so future writes always have higher file_id than compacted segments.
            old_empty_active = active_id
            db.segments.rotate_active_segment(new_file_id=next_compact_id)

            # Delete superseded immutable segments and the unused empty intermediate active segment
            for old_fid in immutable_ids:
                db.segments.delete_segment(old_fid)
            if old_empty_active not in compacted_ids and old_empty_active != db.segments.active_file_id:
                if db.segments.get_segment_size(old_empty_active) == 0:
                    db.segments.delete_segment(old_empty_active)

            final_ids = db.segments.list_data_file_ids()
            segments_after = len(final_ids)
            bytes_after = sum(db.segments.get_segment_size(fid) for fid in final_ids)
            bytes_reclaimed = max(0, bytes_before - bytes_after)
            duration_ms = (time.perf_counter_ns() - start_ns) / 1_000_000.0

            stats = CompactionStats(
                segments_before=segments_before,
                segments_after=segments_after,
                bytes_before=bytes_before,
                bytes_after=bytes_after,
                bytes_reclaimed=bytes_reclaimed,
                live_keys_rewritten=live_keys_rewritten,
                tombstones_purged=tombstones_purged,
                duration_ms=duration_ms,
            )
            logger.info(
                "Compaction complete in %.2f ms: %d -> %d segments, reclaimed %d bytes (%d live, %d tombstones purged)",
                stats.duration_ms,
                stats.segments_before,
                stats.segments_after,
                stats.bytes_reclaimed,
                stats.live_keys_rewritten,
                stats.tombstones_purged,
            )
            return stats
