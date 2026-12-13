"""Deep backend edge-case tests for binary codec, segments, recovery, concurrency, and compaction."""

from __future__ import annotations

import io
import os
import struct
import threading
from pathlib import Path

import pytest

from src.core.benchmark_runner import FaultInjectionLab
from src.core.bitcask_engine import BitcaskDB
from src.core.compaction_engine import CompactionEngine
from src.core.record_codec import (
    HEADER_FORMAT,
    HEADER_SIZE,
    TOMBSTONE_VALUE_SIZE,
    decode_record_from_stream,
    encode_record,
)


# ---------------------------------------------------------------------------
# 1.1 Binary Codec, Tombstones & Segment Rotation Edge Cases
# ---------------------------------------------------------------------------


def test_empty_binary_and_unicode_payloads(db_dir: Path) -> None:
    binary_blob = os.urandom(8192)
    unicode_key = "用户:🔑"
    unicode_val = "café_naïve_🚀"

    with BitcaskDB(db_dir, max_segment_bytes=4096) as db:
        db.put("empty_val", b"")
        db.put("binary_8k", binary_blob)
        db.put(unicode_key, unicode_val)

        assert db.get("empty_val", verify_crc=True) == b""
        assert db.get("binary_8k", verify_crc=True) == binary_blob
        assert db.get_str(unicode_key, verify_crc=True) == unicode_val

    # Verify full cold-restart persistence & byte-for-byte CRC32 integrity
    with BitcaskDB(db_dir, max_segment_bytes=4096) as reopened:
        assert reopened.get("empty_val", verify_crc=True) == b""
        assert reopened.get("binary_8k", verify_crc=True) == binary_blob
        assert reopened.get_str(unicode_key, verify_crc=True) == unicode_val


def test_tombstone_vs_empty_value_distinction(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=1024) as db:
        db.put("k", b"")
        assert db.get("k") == b""
        assert "k" in db.keys()

        assert db.delete("k") is True
        assert db.get("k") is None
        assert "k" not in db.keys()

        # Verify raw on-disk tombstone frame contains TOMBSTONE_VALUE_SIZE (0xFFFFFFFF)
        seg_path = db.segments.data_path(db.segments.active_file_id)
        with seg_path.open("rb") as fh:
            first_rec, torn1 = decode_record_from_stream(fh, file_id=1)
            second_rec, torn2 = decode_record_from_stream(fh, file_id=1)

        assert not torn1 and first_rec is not None
        assert first_rec.is_tombstone is False
        assert first_rec.value == b""

        assert not torn2 and second_rec is not None
        assert second_rec.is_tombstone is True
        assert second_rec.value is None

        # Check raw header bytes of second record
        raw = seg_path.read_bytes()
        _crc, _ts, _ksz, vsz = struct.unpack(
            HEADER_FORMAT, raw[second_rec.record_pos : second_rec.record_pos + HEADER_SIZE]
        )
        assert vsz == TOMBSTONE_VALUE_SIZE


def test_oversized_record_rotation_empty_and_non_empty(db_dir: Path) -> None:
    # max_segment_bytes=256, oversized payload=600B
    big_1 = b"A" * 600
    big_2 = b"B" * 600

    with BitcaskDB(db_dir, max_segment_bytes=256) as db:
        # 1. Insert oversized record into an empty active segment (no infinite rotation)
        e1 = db.put("oversized:1", big_1)
        assert e1.file_id == 1

        # 2. Insert oversized record into a non-empty active segment (must rotate cleanly)
        e2 = db.put("oversized:2", big_2)
        assert e2.file_id == 2

        # 3. Normal small record after oversized record must also rotate cleanly
        e3 = db.put("small:3", b"tiny")
        assert e3.file_id == 3

        assert db.get("oversized:1") == big_1
        assert db.get("oversized:2") == big_2
        assert db.get("small:3") == b"tiny"


def test_truncated_and_corrupt_binary_streams() -> None:
    full_frame = encode_record(b"my_key_123", b"my_value_payload_456", timestamp=987654321)

    # 1. Partial 5-byte header
    rec, torn = decode_record_from_stream(io.BytesIO(full_frame[:5]), file_id=1)
    assert rec is None and torn is True

    # 2. Valid 20-byte header with truncated key
    rec, torn = decode_record_from_stream(io.BytesIO(full_frame[: HEADER_SIZE + 3]), file_id=1)
    assert rec is None and torn is True

    # 3. Valid header + full key, truncated value
    rec, torn = decode_record_from_stream(
        io.BytesIO(full_frame[: HEADER_SIZE + len(b"my_key_123") + 4]), file_id=1
    )
    assert rec is None and torn is True

    # 4. 1-bit flipped payload -> decoded with crc_valid=False
    mutated = bytearray(full_frame)
    mutated[HEADER_SIZE + 2] ^= 0x01
    rec, torn = decode_record_from_stream(io.BytesIO(bytes(mutated)), file_id=1)
    assert torn is False
    assert rec is not None
    assert rec.crc_valid is False


# ---------------------------------------------------------------------------
# 1.2 Crash Recovery, Fault Injection & Concurrency Edge Cases
# ---------------------------------------------------------------------------


def test_torn_tail_recovery_and_subsequent_appends(db_dir: Path) -> None:
    lab = FaultInjectionLab()
    with BitcaskDB(db_dir, max_segment_bytes=4096) as db:
        for i in range(10):
            db.put(f"rec:{i:02d}", f"committed-value-{i:02d}")

        ok, _ = lab.inject_torn_write(db)
        assert ok is True

        report = lab.trigger_crash_recovery(db)
        assert report.torn_bytes_truncated > 0

        for i in range(10):
            assert db.get_str(f"rec:{i:02d}") == f"committed-value-{i:02d}"

        # Subsequent writes must append cleanly after the truncated tail
        db.put("rec:10", "post-recovery-write")
        assert db.get_str("rec:10") == "post-recovery-write"

    # Reopen once more to confirm clean tail with zero torn bytes
    with BitcaskDB(db_dir, max_segment_bytes=4096) as final_db:
        assert final_db.recovery_report.torn_bytes_truncated == 0
        assert final_db.get_str("rec:10") == "post-recovery-write"
        assert len(final_db.keys()) == 11


def test_bit_flip_crc32_detection_and_sibling_survival(db_dir: Path) -> None:
    lab = FaultInjectionLab()
    with BitcaskDB(db_dir, max_segment_bytes=4096) as db:
        db.put("sibling_before", "safe-before")
        db.put("target_key", "corrupt-me-please")
        db.put("sibling_after", "safe-after")

        ok, _ = lab.inject_bit_flip(db, "target_key")
        assert ok is True

        with pytest.raises(ValueError, match="CRC32 checksum mismatch"):
            db.get("target_key", verify_crc=True)

        report = lab.trigger_crash_recovery(db)
        assert report.corrupt_records_skipped >= 1
        assert db.get_str("target_key") is None
        assert db.get_str("sibling_before") == "safe-before"
        assert db.get_str("sibling_after") == "safe-after"


def test_thread_safe_concurrent_access(db_dir: Path) -> None:
    errors: list[Exception] = []

    with BitcaskDB(db_dir, max_segment_bytes=2048) as db:
        def _worker(tid: int) -> None:
            try:
                for i in range(200):
                    key = f"t{tid}:k{i % 40:02d}"
                    val = f"thread-{tid}-iter-{i}"
                    db.put(key, val)
                    _ = db.get(key, verify_crc=True)
                    if i % 10 == 0:
                        db.delete(f"t{tid}:k{(i + 5) % 40:02d}")
                    if i % 25 == 0:
                        _ = db.scan_prefix(f"t{tid}:")
            except Exception as exc:
                errors.append(exc)

        threads = [threading.Thread(target=_worker, args=(tid,)) for tid in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert not errors, f"Concurrent worker raised errors: {errors}"

        # Every surviving key in KeyDir must be readable with valid CRC32
        for k in db.keys():
            val = db.get_str(k, verify_crc=True)
            assert val is not None


def test_shell_parser_and_json_edge_cases(bitcask_db: BitcaskDB, tmp_path: Path) -> None:
    # Empty input & unknown commands
    assert bitcask_db.execute_command("   ") == ""
    assert "ERR: Unknown command" in bitcask_db.execute_command("FOOBAR baz")

    # Missing arguments
    assert "ERR: Usage: PUT" in bitcask_db.execute_command("PUT onlykey")
    assert "ERR: Usage: GET" in bitcask_db.execute_command("GET")
    assert "ERR: Usage: DEL" in bitcask_db.execute_command("DEL")
    assert "ERR: Usage: PREFIX" in bitcask_db.execute_command("PREFIX")

    # Multi-word value preservation
    out = bitcask_db.execute_command("PUT greeting hello world from bitcask")
    assert "OK PUT" in out
    assert bitcask_db.get_str("greeting") == "hello world from bitcask"

    # Empty DB JSON export/import round-trip
    empty_dir = tmp_path / "empty_db"
    empty_snap = tmp_path / "empty.json"
    with BitcaskDB(empty_dir, max_segment_bytes=1024) as empty_db:
        assert empty_db.export_json(empty_snap) == 0
        assert empty_db.import_json(empty_snap) == 0
        assert empty_db.keys() == []


# ---------------------------------------------------------------------------
# 1.3 Compaction, .hint Acceleration & Windows File Deletion
# ---------------------------------------------------------------------------


def test_single_segment_compaction(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=65536) as db:
        db.put("a", "v1-" + "x" * 100)
        db.put("a", "v2-" + "y" * 100)
        db.put("b", "to-delete-" + "z" * 100)
        db.delete("b")
        assert len(db.segments.list_data_file_ids()) == 1

        cstats = CompactionEngine().compact(db)
        assert cstats.bytes_reclaimed > 0
        assert cstats.live_keys_rewritten == 1
        assert cstats.tombstones_purged == 1
        assert db.get_stats()["dead_space_pct"] == 0.0
        assert db.get_str("a") == "v2-" + "y" * 100
        assert db.get_str("b") is None


def test_all_tombstones_compaction_and_reopen(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=512) as db:
        for i in range(15):
            db.put(f"gone:{i:02d}", "payload-" + "X" * 40)
        for i in range(15):
            db.delete(f"gone:{i:02d}")

        old_files = set(db.segments.list_data_file_ids())
        cstats = CompactionEngine().compact(db)
        assert cstats.live_keys_rewritten == 0
        assert cstats.tombstones_purged == 15
        assert db.get_stats()["dead_space_pct"] == 0.0
        assert db.keys() == []

        # Old superseded .data files must be cleanly unlinked on Windows
        remaining_ids = set(db.segments.list_data_file_ids())
        assert old_files.isdisjoint(remaining_ids)

    with BitcaskDB(db_dir, max_segment_bytes=512) as reopened:
        assert reopened.keys() == []
        assert reopened.get_str("gone:00") is None


def test_hint_cold_start_and_windows_handle_cleanup(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=512) as db:
        for i in range(30):
            db.put(f"k:{i:02d}", f"val-{i:02d}-" + "M" * 40)
        for i in range(15):
            db.put(f"k:{i:02d}", f"new-{i:02d}")
        old_ids = set(db.segments.list_data_file_ids())

        CompactionEngine().compact(db)
        new_ids = set(db.segments.list_data_file_ids())
        assert old_ids.isdisjoint(new_ids)

        # Confirm old .data and .hint files do not linger on disk
        for old_id in old_ids:
            assert not db.segments.data_path(old_id).exists()
            assert not db.segments.hint_path(old_id).exists()

        expected_snapshot = {k: db.get_str(k) for k in db.keys()}
        hint_files = list(db_dir.glob("*.hint"))
        assert len(hint_files) >= 1

    with BitcaskDB(db_dir, max_segment_bytes=512) as cold:
        assert cold.recovery_report.hints_used >= 1
        actual_snapshot = {k: cold.get_str(k) for k in cold.keys()}
        assert actual_snapshot == expected_snapshot
