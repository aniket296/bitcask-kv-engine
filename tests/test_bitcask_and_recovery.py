"""Unit tests for BitcaskDB operations, crash recovery, shell commands, and JSON snapshots."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.bitcask_engine import BitcaskDB


def test_put_get_overwrite_delete_and_prefix_scan(bitcask_db: BitcaskDB) -> None:
    bitcask_db.put("user:1", "Alice")
    bitcask_db.put("user:2", "Bob")
    bitcask_db.put("order:100", "Widget")
    bitcask_db.put("user:1", "Alice Updated")

    assert bitcask_db.get_str("user:1") == "Alice Updated"
    assert bitcask_db.get_str("user:2") == "Bob"
    assert bitcask_db.get_str("missing") is None

    assert bitcask_db.scan_prefix("user:") == [
        ("user:1", "Alice Updated"),
        ("user:2", "Bob"),
    ]
    assert bitcask_db.keys() == ["order:100", "user:1", "user:2"]

    assert bitcask_db.delete("user:2") is True
    assert bitcask_db.delete("user:2") is False
    assert bitcask_db.get_str("user:2") is None


def test_persistence_across_close_and_reopen(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=512) as db:
        for i in range(25):
            db.put(f"item:{i:02d}", f"payload-{i:02d}-" + ("Z" * 32))
        db.put("item:05", "overwritten-five")
        db.delete("item:00")

    with BitcaskDB(db_dir, max_segment_bytes=512) as reopened:
        assert reopened.get_str("item:00") is None
        assert reopened.get_str("item:05") == "overwritten-five"
        assert reopened.get_str("item:24") == "payload-24-" + ("Z" * 32)
        assert len(reopened.keys()) == 24
        assert reopened.recovery_report.segments_scanned >= 2


def test_torn_tail_truncation_on_recovery(db_dir: Path) -> None:
    with BitcaskDB(db_dir, max_segment_bytes=1024) as db:
        db.put("stable:1", "committed-record")
        active_path = db.segments.data_path(db.segments.active_file_id)

    # Simulate power loss mid-write by appending 11 incomplete bytes
    with active_path.open("ab") as fh:
        fh.write(b"\xDE\xAD\xBE\xEF\x01\x02\x03\x04\x05\x06\x07")

    with BitcaskDB(db_dir, max_segment_bytes=1024) as recovered:
        assert recovered.recovery_report.torn_bytes_truncated == 11
        assert recovered.get_str("stable:1") == "committed-record"


def test_bit_flip_triggers_crc32_error_on_read(bitcask_db: BitcaskDB) -> None:
    entry = bitcask_db.put("critical:key", "sensitive-value")
    seg_path = bitcask_db.segments.data_path(entry.file_id)

    bitcask_db.segments.close_segment_handles([entry.file_id])
    raw = bytearray(seg_path.read_bytes())
    raw[entry.value_pos] ^= 0x01
    seg_path.write_bytes(bytes(raw))
    bitcask_db.segments._open_active_segment(entry.file_id)

    with pytest.raises(ValueError, match="CRC32 checksum mismatch"):
        bitcask_db.get_str("critical:key", verify_crc=True)


def test_interactive_shell_commands(bitcask_db: BitcaskDB) -> None:
    assert "OK PUT" in bitcask_db.execute_command("PUT env:mode production")
    assert "production" in bitcask_db.execute_command("GET env:mode")
    assert "env:mode" in bitcask_db.execute_command("KEYS")
    assert "env:mode = production" in bitcask_db.execute_command("PREFIX env:")
    assert "Live Keys" in bitcask_db.execute_command("STATS")
    assert "Available Bitcask Shell Commands" in bitcask_db.execute_command("HELP")
    assert "Tombstone appended" in bitcask_db.execute_command("DEL env:mode")
    assert "(nil)" in bitcask_db.execute_command("GET env:mode")


def test_json_export_and_import(bitcask_db: BitcaskDB, tmp_path: Path) -> None:
    bitcask_db.put("cfg:host", "127.0.0.1")
    bitcask_db.put("cfg:port", "8080")
    snapshot = tmp_path / "export.json"

    exported = bitcask_db.export_json(snapshot)
    assert exported == 2
    assert snapshot.is_file()

    target_dir = tmp_path / "imported_db"
    with BitcaskDB(target_dir, max_segment_bytes=1024) as target_db:
        imported = target_db.import_json(snapshot)
        assert imported == 2
        assert target_db.get_str("cfg:host") == "127.0.0.1"
        assert target_db.get_str("cfg:port") == "8080"
