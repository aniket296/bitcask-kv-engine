"""Unit tests for CompactionEngine, .hint fast boot, BitcaskBenchmarkRunner, and FaultInjectionLab."""

from __future__ import annotations

from pathlib import Path

import pytest

from src.core.benchmark_runner import BitcaskBenchmarkRunner, FaultInjectionLab
from src.core.bitcask_engine import BitcaskDB
from src.core.compaction_engine import CompactionEngine


def test_compaction_reclaims_dead_space_and_writes_hints(db_dir: Path) -> None:
    db = BitcaskDB(db_dir, max_segment_bytes=512)
    try:
        # Create fragmented workload with overwrites and deletes
        for i in range(30):
            db.put(f"k:{i:02d}", f"initial-{i:02d}-" + ("A" * 32))
        for i in range(20):
            db.put(f"k:{i:02d}", f"v2-{i:02d}-" + ("B" * 16))
        for i in range(10):
            db.delete(f"k:{i:02d}")

        stats_before = db.get_stats()
        assert stats_before["dead_space_pct"] > 30.0

        cstats = CompactionEngine().compact(db)
        assert cstats.bytes_reclaimed > 0
        assert cstats.tombstones_purged == 10
        assert cstats.live_keys_rewritten == 20

        stats_after = db.get_stats()
        assert stats_after["dead_space_pct"] == 0.0
        assert stats_after["live_keys"] == 20
        assert db.get_str("k:00") is None
        assert db.get_str("k:15") == "v2-15-" + ("B" * 16)
        assert db.get_str("k:25") == "initial-25-" + ("A" * 32)

        # Verify companion .hint files were generated for compacted immutable segments
        segs = db.get_segment_diagnostics()
        compacted_immutable = [s for s in segs if not s.is_active]
        assert len(compacted_immutable) >= 1
        assert all(s.has_hint for s in compacted_immutable)
    finally:
        db.close()

    # Cold reopen should accelerate startup using the generated .hint files
    with BitcaskDB(db_dir, max_segment_bytes=512) as cold_db:
        assert cold_db.recovery_report.hints_used >= 1
        assert len(cold_db.keys()) == 20
        assert cold_db.get_str("k:15") == "v2-15-" + ("B" * 16)
        assert cold_db.get_str("k:00") is None


def test_benchmark_runner_produces_valid_percentiles(bitcask_db: BitcaskDB) -> None:
    runner = BitcaskBenchmarkRunner()
    results = runner.run_suite(bitcask_db, num_ops=150)

    assert len(results) == 3
    names = [r.workload_name for r in results]
    assert "Sequential Writes (PUT)" in names
    assert "Random Overwrites (Fragmentation)" in names
    assert "Random Point Reads (O(1) GET)" in names

    for res in results:
        assert res.operations == 150
        assert res.duration_ms > 0
        assert res.ops_per_sec > 0
        assert res.p50_us <= res.p95_us <= res.p99_us


def test_fault_injection_lab_bit_flip_and_torn_write(bitcask_db: BitcaskDB) -> None:
    lab = FaultInjectionLab()
    bitcask_db.put("lab:alpha", "checksum-protected-payload")
    bitcask_db.put("lab:beta", "unaffected-payload")

    # 1. Bit-flip fault injection triggers CRC32 error on live GET
    ok, msg = lab.inject_bit_flip(bitcask_db, "lab:alpha")
    assert ok is True
    assert "Flipped 1 bit" in msg

    with pytest.raises(ValueError, match="CRC32 checksum mismatch"):
        bitcask_db.get_str("lab:alpha", verify_crc=True)

    # Unaffected key remains readable
    assert bitcask_db.get_str("lab:beta") == "unaffected-payload"

    # 2. Torn-tail write injection + crash recovery
    ok_torn, msg_torn = lab.inject_torn_write(bitcask_db)
    assert ok_torn is True
    assert "incomplete torn-tail bytes" in msg_torn

    report = lab.trigger_crash_recovery(bitcask_db)
    assert report.torn_bytes_truncated == 11
    assert report.corrupt_records_skipped >= 1
    assert bitcask_db.get_str("lab:beta") == "unaffected-payload"
