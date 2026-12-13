"""High-volume 5,000-op log fragmentation, compaction, .hint recovery, and benchmark stress test."""

from __future__ import annotations

import time
from pathlib import Path

from src.core.benchmark_runner import BitcaskBenchmarkRunner
from src.core.bitcask_engine import BitcaskDB
from src.core.compaction_engine import CompactionEngine


def test_high_volume_5k_writes_compaction_hint_recovery_and_benchmarks(tmp_path: Path) -> None:
    start = time.perf_counter()
    db_dir = tmp_path / "stress_db"
    expected: dict[str, str] = {}

    with BitcaskDB(db_dir, max_segment_bytes=16384, sync_on_write=False) as db:
        # 5,000 sequential/overwrite PUTs across 500 keys (10 versions per key)
        for op in range(5000):
            key = f"stress:key:{op % 500:04d}"
            val = f"version-{op // 500:02d}-payload-{op:05d}"
            db.put(key, val)
            expected[key] = val

        # Delete 100 keys
        for i in range(100):
            del_key = f"stress:key:{i:04d}"
            assert db.delete(del_key) is True
            expected.pop(del_key, None)

        assert len(expected) == 400
        assert db.get_stats()["dead_space_pct"] > 75.0

        cstats = CompactionEngine().compact(db)
        assert cstats.bytes_reclaimed > 0
        assert cstats.live_keys_rewritten == 400
        assert cstats.tombstones_purged == 100
        assert db.get_stats()["dead_space_pct"] == 0.0

    # Cold reopen from .hint files and verify all 400 surviving keys with CRC32
    with BitcaskDB(db_dir, max_segment_bytes=16384, sync_on_write=False) as reopened:
        assert reopened.recovery_report.hints_used >= 1
        assert len(reopened.keys()) == 400
        for key, exp_val in expected.items():
            assert reopened.get_str(key, verify_crc=True) == exp_val
        for i in range(100):
            assert reopened.get_str(f"stress:key:{i:04d}") is None

        # Run 1,000-op benchmark suite across all 3 workloads
        results = BitcaskBenchmarkRunner().run_suite(reopened, num_ops=1000)
        assert len(results) == 3
        for res in results:
            assert res.ops_per_sec > 0
            assert 0.0 <= res.p50_us <= res.p95_us <= res.p99_us

    elapsed = time.perf_counter() - start
    assert elapsed < 4.0, f"Stress test exceeded 4.0s budget: took {elapsed:.2f}s"
