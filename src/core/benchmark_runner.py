"""Throughput/latency micro-benchmark suite and safe disk fault-injection lab."""

from __future__ import annotations

import random
import time
from typing import Callable

from src.core.bitcask_engine import BitcaskDB
from src.models.storage_models import BenchmarkResult, RecoveryReport
from src.utils.logger import get_logger


logger = get_logger("benchmark")


def _percentile(sorted_values: list[float], pct: float) -> float:
    """Compute a percentile from an already-sorted list of latency samples."""
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return sorted_values[0]
    rank = (pct / 100.0) * (len(sorted_values) - 1)
    low = int(rank)
    high = min(low + 1, len(sorted_values) - 1)
    frac = rank - low
    return sorted_values[low] + frac * (sorted_values[high] - sorted_values[low])


class BitcaskBenchmarkRunner:
    """Executes timed sequential write, random overwrite, and O(1) point read benchmarks."""

    def run_suite(
        self,
        db: BitcaskDB,
        num_ops: int = 2000,
        progress_cb: Callable[[str], None] | None = None,
    ) -> list[BenchmarkResult]:
        """Run all 3 standard Bitcask workloads and return latency/throughput metrics."""
        ops = max(10, int(num_ops))
        rng = random.Random(42)
        keys = [f"bench:key:{i:06d}" for i in range(ops)]
        payload_a = "V" * 64
        payload_b = "W" * 64

        results: list[BenchmarkResult] = []

        # 1. Sequential Writes (PUT)
        if progress_cb:
            progress_cb(f"Running Sequential Writes ({ops:,} ops)...")
        latencies_us: list[float] = []
        bytes_written = 0
        suite_t0 = time.perf_counter_ns()
        for idx, k in enumerate(keys):
            val = f"{payload_a}:{idx:06d}"
            t0 = time.perf_counter_ns()
            entry = db.put(k, val)
            latencies_us.append((time.perf_counter_ns() - t0) / 1_000.0)
            bytes_written += entry.record_size
        total_ms = max(0.001, (time.perf_counter_ns() - suite_t0) / 1_000_000.0)
        latencies_us.sort()
        results.append(
            BenchmarkResult(
                workload_name="Sequential Writes (PUT)",
                operations=ops,
                duration_ms=total_ms,
                ops_per_sec=(ops / (total_ms / 1_000.0)),
                p50_us=_percentile(latencies_us, 50.0),
                p95_us=_percentile(latencies_us, 95.0),
                p99_us=_percentile(latencies_us, 99.0),
                bytes_written=bytes_written,
            )
        )

        # 2. Random Overwrites (Fragmentation)
        if progress_cb:
            progress_cb(f"Running Random Overwrites ({ops:,} ops)...")
        latencies_us = []
        bytes_written = 0
        suite_t0 = time.perf_counter_ns()
        for idx in range(ops):
            k = keys[rng.randrange(ops)]
            val = f"{payload_b}:{idx:06d}"
            t0 = time.perf_counter_ns()
            entry = db.put(k, val)
            latencies_us.append((time.perf_counter_ns() - t0) / 1_000.0)
            bytes_written += entry.record_size
        total_ms = max(0.001, (time.perf_counter_ns() - suite_t0) / 1_000_000.0)
        latencies_us.sort()
        results.append(
            BenchmarkResult(
                workload_name="Random Overwrites (Fragmentation)",
                operations=ops,
                duration_ms=total_ms,
                ops_per_sec=(ops / (total_ms / 1_000.0)),
                p50_us=_percentile(latencies_us, 50.0),
                p95_us=_percentile(latencies_us, 95.0),
                p99_us=_percentile(latencies_us, 99.0),
                bytes_written=bytes_written,
            )
        )

        # 3. Random Point Reads (O(1) GET)
        if progress_cb:
            progress_cb(f"Running Random Point Reads ({ops:,} ops)...")
        latencies_us = []
        suite_t0 = time.perf_counter_ns()
        for _ in range(ops):
            k = keys[rng.randrange(ops)]
            t0 = time.perf_counter_ns()
            _ = db.get(k, verify_crc=True)
            latencies_us.append((time.perf_counter_ns() - t0) / 1_000.0)
        total_ms = max(0.001, (time.perf_counter_ns() - suite_t0) / 1_000_000.0)
        latencies_us.sort()
        results.append(
            BenchmarkResult(
                workload_name="Random Point Reads (O(1) GET)",
                operations=ops,
                duration_ms=total_ms,
                ops_per_sec=(ops / (total_ms / 1_000.0)),
                p50_us=_percentile(latencies_us, 50.0),
                p95_us=_percentile(latencies_us, 95.0),
                p99_us=_percentile(latencies_us, 99.0),
                bytes_written=0,
            )
        )

        logger.info(
            "Benchmark suite (%d ops): PUT=%.0f/s | OVERWRITE=%.0f/s | GET=%.0f/s",
            ops,
            results[0].ops_per_sec,
            results[1].ops_per_sec,
            results[2].ops_per_sec,
        )
        return results


class FaultInjectionLab:
    """Controlled educational fault injector for testing CRC32 and crash recovery live."""

    def inject_bit_flip(self, db: BitcaskDB, key: str) -> tuple[bool, str]:
        """Flip 1 bit inside the on-disk record of `key` to simulate silent disk corruption."""
        key_bytes = key.encode("utf-8")
        with db._lock:
            db._ensure_open()
            entry = db.keydir.get(key_bytes)
            if entry is None:
                return False, f"Key '{key}' not found in KeyDir."

            seg_path = db.segments.data_path(entry.file_id)
            if not seg_path.is_file():
                return False, f"Segment file {seg_path.name} does not exist."

            target_offset = entry.value_pos if entry.value_size > 0 else (entry.record_pos + 4)
            was_active = entry.file_id == db.segments.active_file_id

            # Release handles on Windows before in-place byte mutation
            db.segments.close_segment_handles([entry.file_id])
            try:
                with seg_path.open("r+b") as fh:
                    fh.seek(target_offset)
                    orig = fh.read(1)
                    if not orig:
                        return False, f"Offset {target_offset} is past EOF in {seg_path.name}."
                    flipped = bytes([orig[0] ^ 0x01])
                    fh.seek(target_offset)
                    fh.write(flipped)
                    fh.flush()
            finally:
                if was_active:
                    db.segments._open_active_segment(entry.file_id)

            msg = (
                f"Flipped 1 bit (0x{orig[0]:02X} -> 0x{flipped[0]:02X}) for key '{key}' "
                f"in {seg_path.name} @ byte offset {target_offset}. "
                f"Next GET will fail CRC32 verification!"
            )
            logger.warning(msg)
            return True, msg

    def inject_torn_write(self, db: BitcaskDB) -> tuple[bool, str]:
        """Append 11 incomplete garbage bytes to the active segment tail to simulate a power-loss crash."""
        garbage = b"\xDE\xAD\xBE\xEF\x00\x01\x02\x03\x04\x05\x06"
        with db._lock:
            db._ensure_open()
            active_id = db.segments.active_file_id
            seg_path = db.segments.data_path(active_id)
            db.segments.close_segment_handles([active_id])
            try:
                with seg_path.open("ab") as fh:
                    fh.write(garbage)
                    fh.flush()
            finally:
                db.segments._open_active_segment(active_id)

            msg = (
                f"Appended {len(garbage)} incomplete torn-tail bytes to {seg_path.name}. "
                f"Run Crash Recovery & Reopen to watch automatic tail truncation."
            )
            logger.warning(msg)
            return True, msg

    def trigger_crash_recovery(self, db: BitcaskDB) -> RecoveryReport:
        """Close and reopen the database on the same directory, returning the new RecoveryReport."""
        return db.reopen()
