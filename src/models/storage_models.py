"""Strongly-typed domain models for the Bitcask KV storage engine."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class RecordStatus(Enum):
    """Classification of a record frame inside an append-only segment."""

    LIVE = "LIVE"
    STALE = "STALE"
    TOMBSTONE = "TOMBSTONE"
    CORRUPT = "CORRUPT"


@dataclass(slots=True)
class KeyDirEntry:
    """In-memory hash index pointer mapping a key to its exact on-disk location."""

    file_id: int
    value_size: int
    value_pos: int
    record_pos: int
    record_size: int
    timestamp: int


@dataclass(slots=True)
class LogRecord:
    """Decoded binary log record frame from a .data segment file."""

    crc: int
    timestamp: int
    key: bytes
    value: Optional[bytes]
    is_tombstone: bool = False
    file_id: int = 0
    record_pos: int = 0
    record_size: int = 0
    crc_valid: bool = True


@dataclass(slots=True)
class HintRecord:
    """Compact startup-acceleration index record stored in a .hint file."""

    timestamp: int
    key_size: int
    value_size: int
    value_pos: int
    record_pos: int
    record_size: int
    key: bytes


@dataclass(slots=True)
class SegmentInfo:
    """Space utilization and fragmentation diagnostics for a single .data segment."""

    file_id: int
    filename: str
    is_active: bool
    has_hint: bool
    total_bytes: int
    live_bytes: int
    stale_bytes: int
    tombstone_bytes: int
    record_count: int

    @property
    def dead_space_pct(self) -> float:
        """Percentage of segment bytes occupied by stale overwrites or tombstones."""
        if self.total_bytes <= 0:
            return 0.0
        return ((self.stale_bytes + self.tombstone_bytes) / self.total_bytes) * 100.0


@dataclass(slots=True)
class CompactionStats:
    """Metrics returned after a Bitcask log compaction / merge pass."""

    segments_before: int
    segments_after: int
    bytes_before: int
    bytes_after: int
    bytes_reclaimed: int
    live_keys_rewritten: int
    tombstones_purged: int
    duration_ms: float


@dataclass(slots=True)
class RecoveryReport:
    """Summary of startup KeyDir rebuild and crash-recovery actions."""

    segments_scanned: int = 0
    hints_used: int = 0
    records_loaded: int = 0
    corrupt_records_skipped: int = 0
    torn_bytes_truncated: int = 0
    duration_ms: float = 0.0


@dataclass(slots=True)
class BenchmarkResult:
    """Throughput and microsecond latency percentile metrics for one workload."""

    workload_name: str
    operations: int
    duration_ms: float
    ops_per_sec: float
    p50_us: float
    p95_us: float
    p99_us: float
    bytes_written: int = 0
