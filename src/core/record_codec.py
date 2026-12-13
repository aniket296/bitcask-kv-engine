"""CRC32 binary record and hint file codec for the Bitcask storage engine.

On-disk .data record binary frame layout (big-endian):
    [CRC32 (4B) | Timestamp (8B) | KeySize (4B) | ValueSize (4B) | Key | Value]

Tombstones are encoded with ValueSize = 0xFFFFFFFF and a 0-byte value payload.

On-disk .hint record binary frame layout (big-endian):
    [Timestamp (8B) | KeySize (4B) | ValueSize (4B) | ValuePos (8B) | RecordPos (8B) | RecordSize (4B) | Key]
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path
from typing import BinaryIO, Iterator, Optional

from src.models.storage_models import HintRecord, KeyDirEntry, LogRecord


# >IQII => uint32 crc, uint64 timestamp, uint32 key_size, uint32 value_size (20 bytes)
HEADER_FORMAT = ">IQII"
BODY_HEADER_FORMAT = ">QII"
HEADER_SIZE = struct.calcsize(HEADER_FORMAT)  # 20 bytes
TOMBSTONE_VALUE_SIZE = 0xFFFFFFFF

# >QIIQQI => timestamp, key_size, value_size, value_pos, record_pos, record_size (36 bytes)
HINT_HEADER_FORMAT = ">QIIQQI"
HINT_HEADER_SIZE = struct.calcsize(HINT_HEADER_FORMAT)  # 36 bytes


def encode_record(
    key: bytes,
    value: Optional[bytes],
    timestamp: int,
    is_tombstone: bool = False,
) -> bytes:
    """Encode a key-value pair or tombstone into a CRC32-framed Bitcask binary record."""
    if not isinstance(key, (bytes, bytearray)):
        raise TypeError("key must be bytes")

    key_bytes = bytes(key)
    if is_tombstone or value is None:
        val_bytes = b""
        val_size = TOMBSTONE_VALUE_SIZE
    else:
        if not isinstance(value, (bytes, bytearray)):
            raise TypeError("value must be bytes or None")
        val_bytes = bytes(value)
        val_size = len(val_bytes)
        if val_size == TOMBSTONE_VALUE_SIZE:
            raise ValueError("value length collides with TOMBSTONE_VALUE_SIZE sentinel")

    body = struct.pack(BODY_HEADER_FORMAT, timestamp, len(key_bytes), val_size) + key_bytes + val_bytes
    crc = zlib.crc32(body) & 0xFFFFFFFF
    return struct.pack(">I", crc) + body


def decode_record_bytes(raw: bytes, file_id: int = 0, record_pos: int = 0) -> LogRecord:
    """Decode a single complete record frame from raw bytes and verify its CRC32."""
    if len(raw) < HEADER_SIZE:
        raise ValueError(f"Truncated record frame: expected at least {HEADER_SIZE} bytes, got {len(raw)}")

    crc, timestamp, key_size, value_size = struct.unpack(HEADER_FORMAT, raw[:HEADER_SIZE])
    is_tombstone = value_size == TOMBSTONE_VALUE_SIZE
    actual_val_len = 0 if is_tombstone else value_size
    expected_total = HEADER_SIZE + key_size + actual_val_len

    if len(raw) < expected_total:
        raise ValueError(f"Truncated record payload: expected {expected_total} bytes, got {len(raw)}")

    key_start = HEADER_SIZE
    key_end = key_start + key_size
    val_end = key_end + actual_val_len

    key_bytes = raw[key_start:key_end]
    val_bytes = raw[key_end:val_end]

    computed_crc = zlib.crc32(raw[4:val_end]) & 0xFFFFFFFF
    crc_valid = crc == computed_crc

    return LogRecord(
        crc=crc,
        timestamp=timestamp,
        key=key_bytes,
        value=None if is_tombstone else val_bytes,
        is_tombstone=is_tombstone,
        file_id=file_id,
        record_pos=record_pos,
        record_size=expected_total,
        crc_valid=crc_valid,
    )


def decode_record_from_stream(
    stream: BinaryIO,
    file_id: int = 0,
) -> tuple[Optional[LogRecord], bool]:
    """Read and decode the next Bitcask record from a binary stream.

    Returns:
        (None, False): Clean EOF reached.
        (None, True): Incomplete/torn tail write encountered.
        (LogRecord, False): Complete frame decoded (check record.crc_valid for integrity).
    """
    record_pos = stream.tell()
    header = stream.read(HEADER_SIZE)
    if not header:
        return None, False
    if len(header) < HEADER_SIZE:
        return None, True

    crc, timestamp, key_size, value_size = struct.unpack(HEADER_FORMAT, header)
    is_tombstone = value_size == TOMBSTONE_VALUE_SIZE
    actual_val_len = 0 if is_tombstone else value_size

    key_bytes = stream.read(key_size)
    if len(key_bytes) < key_size:
        return None, True

    val_bytes = stream.read(actual_val_len) if actual_val_len > 0 else b""
    if len(val_bytes) < actual_val_len:
        return None, True

    body = header[4:] + key_bytes + val_bytes
    computed_crc = zlib.crc32(body) & 0xFFFFFFFF
    crc_valid = crc == computed_crc
    record_size = HEADER_SIZE + key_size + actual_val_len

    record = LogRecord(
        crc=crc,
        timestamp=timestamp,
        key=key_bytes,
        value=None if is_tombstone else val_bytes,
        is_tombstone=is_tombstone,
        file_id=file_id,
        record_pos=record_pos,
        record_size=record_size,
        crc_valid=crc_valid,
    )
    return record, False


def encode_hint(entry: KeyDirEntry, key: bytes) -> bytes:
    """Serialize a KeyDirEntry and key into a compact .hint binary frame."""
    key_bytes = bytes(key)
    header = struct.pack(
        HINT_HEADER_FORMAT,
        entry.timestamp,
        len(key_bytes),
        entry.value_size,
        entry.value_pos,
        entry.record_pos,
        entry.record_size,
    )
    return header + key_bytes


def iter_hint_file(hint_path: str | Path) -> Iterator[HintRecord]:
    """Yield HintRecord entries sequentially from a .hint file."""
    path = Path(hint_path)
    if not path.is_file():
        return

    with path.open("rb") as fh:
        while True:
            header = fh.read(HINT_HEADER_SIZE)
            if not header or len(header) < HINT_HEADER_SIZE:
                break
            timestamp, key_size, value_size, value_pos, record_pos, record_size = struct.unpack(
                HINT_HEADER_FORMAT, header
            )
            key_bytes = fh.read(key_size)
            if len(key_bytes) < key_size:
                break
            yield HintRecord(
                timestamp=timestamp,
                key_size=key_size,
                value_size=value_size,
                value_pos=value_pos,
                record_pos=record_pos,
                record_size=record_size,
                key=key_bytes,
            )
