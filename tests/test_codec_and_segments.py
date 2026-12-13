"""Unit tests for CRC32 binary record/hint codec and append-only SegmentManager."""

from __future__ import annotations

import io
from pathlib import Path

from src.core.record_codec import (
    HEADER_SIZE,
    TOMBSTONE_VALUE_SIZE,
    decode_record_bytes,
    decode_record_from_stream,
    encode_hint,
    encode_record,
    iter_hint_file,
)
from src.core.segment_manager import SegmentManager
from src.models.storage_models import KeyDirEntry


def test_record_roundtrip_and_crc_verification() -> None:
    raw = encode_record(b"session:42", b'{"role":"admin"}', timestamp=1700000001)
    assert len(raw) == HEADER_SIZE + len(b"session:42") + len(b'{"role":"admin"}')

    stream = io.BytesIO(raw)
    rec, is_torn = decode_record_from_stream(stream, file_id=1)
    assert not is_torn
    assert rec is not None
    assert rec.crc_valid is True
    assert rec.is_tombstone is False
    assert rec.key == b"session:42"
    assert rec.value == b'{"role":"admin"}'
    assert rec.timestamp == 1700000001
    assert rec.record_pos == 0
    assert rec.record_size == len(raw)

    eof_rec, eof_torn = decode_record_from_stream(stream, file_id=1)
    assert eof_rec is None
    assert eof_torn is False


def test_tombstone_framing_and_sentinel() -> None:
    raw = encode_record(b"deleted:key", None, timestamp=1700000002, is_tombstone=True)
    assert len(raw) == HEADER_SIZE + len(b"deleted:key")

    rec = decode_record_bytes(raw, file_id=2, record_pos=64)
    assert rec.crc_valid is True
    assert rec.is_tombstone is True
    assert rec.value is None
    assert rec.key == b"deleted:key"
    assert TOMBSTONE_VALUE_SIZE == 0xFFFFFFFF


def test_crc32_mismatch_detection_on_bit_flip() -> None:
    raw = encode_record(b"integrity", b"payload-data", timestamp=1700000003)
    mutated = bytearray(raw)
    mutated[-1] ^= 0x01  # Flip 1 bit in value payload

    rec, is_torn = decode_record_from_stream(io.BytesIO(bytes(mutated)), file_id=1)
    assert not is_torn
    assert rec is not None
    assert rec.crc_valid is False


def test_torn_tail_detection_on_truncated_stream() -> None:
    raw = encode_record(b"partial", b"value-1234567890", timestamp=1700000004)
    truncated = raw[:-5]

    rec, is_torn = decode_record_from_stream(io.BytesIO(truncated), file_id=1)
    assert rec is None
    assert is_torn is True


def test_hint_serialization_roundtrip(tmp_path: Path) -> None:
    hint_file = tmp_path / "000001.hint"
    entries = [
        (b"alpha", KeyDirEntry(1, 5, 25, 0, 30, 100)),
        (b"beta", KeyDirEntry(1, 8, 54, 30, 32, 200)),
    ]
    with hint_file.open("wb") as fh:
        for key, entry in entries:
            fh.write(encode_hint(entry, key))

    loaded = list(iter_hint_file(hint_file))
    assert len(loaded) == 2
    assert loaded[0].key == b"alpha"
    assert loaded[0].value_pos == 25
    assert loaded[1].key == b"beta"
    assert loaded[1].record_pos == 30
    assert loaded[1].timestamp == 200


def test_segment_manager_rotation_and_o1_seek(tmp_path: Path) -> None:
    sm = SegmentManager(tmp_path / "segs", max_segment_bytes=256, sync_on_write=False)
    try:
        locations: list[tuple[int, int, int]] = []
        for i in range(10):
            key = f"k{i:02d}".encode("utf-8")
            val = (f"val_{i:02d}_" + ("X" * 50)).encode("utf-8")
            frame = encode_record(key, val, timestamp=1000 + i)
            fid, rpos, _vpos = sm.append_record(frame, len(key), len(val))
            locations.append((fid, rpos, len(frame)))

        segment_ids = sm.list_data_file_ids()
        assert len(segment_ids) >= 3

        # Verify O(1) random reads across rotated segments
        for i, (fid, rpos, rsize) in enumerate(locations):
            rec = sm.read_value_at(fid, rpos, rsize)
            assert rec.crc_valid is True
            assert rec.key == f"k{i:02d}".encode("utf-8")

        # Verify raw hex slice reading
        raw_slice = sm.read_raw_hex_slice(segment_ids[0], offset=0, length=32)
        assert len(raw_slice) == 32
    finally:
        sm.close()
