<div align="center">

# Custom Embedded Key-Value Store (Bitcask Engine)

**A 100% offline Windows 10/11 log-structured hash table storage engine and interactive visual database internals X-Ray studio built in pure Python stdlib I/O.**

[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-0F101A?style=for-the-badge&logo=windows&logoColor=2DD4BF)](https://github.com/aniket296/bitcask-kv-engine)
[![Python](https://img.shields.io/badge/Python-3.11%2B-181A2B?style=for-the-badge&logo=python&logoColor=E87B35)](https://www.python.org/)
[![Engine](https://img.shields.io/badge/Engine-Bitcask%20Log--Structured-E87B35?style=for-the-badge&labelColor=181A2B)](#binary-on-disk-record-format-walkthrough)
[![Complexity](https://img.shields.io/badge/Reads%20%26%20Writes-O(1)%20Seek%20%2F%20Append-2DD4BF?style=for-the-badge&labelColor=181A2B)](#key-features)
[![Integrity](https://img.shields.io/badge/Integrity-CRC32%20%26%20Compaction-FBBF24?style=for-the-badge&labelColor=181A2B)](#key-features)
[![Packaging](https://img.shields.io/badge/Packaging-PyInstaller%20%26%20Inno%20Setup-94A3B8?style=for-the-badge&labelColor=181A2B)](#quickstart-guide)
[![License](https://img.shields.io/badge/License-MIT-2DD4BF?style=for-the-badge&labelColor=181A2B)](pyproject.toml)

</div>

---

## Why This Exists (Real-World Impact)

Most developers treat embedded storage engines as opaque black boxes. **Bitcask KV Storage Studio** solves two problems at once:

1. **Interactive Database Internals X-Ray Studio:** Students and systems engineers can watch append-only log framing, `KeyDir` in-memory hash indexing, multi-segment dead-space fragmentation, one-click log compaction with `.hint` generation, `O(1)` byte-offset seeks, and CRC32 / torn-tail crash recovery happen **live on disk** with real hex dumps and fault injection.
2. **Zero-Dependency Embeddable Storage Library:** `BitcaskDB` is implemented purely on Python's standard library (`struct`, `zlib`, `os`, `threading`, `json`) with thread-safe `RLock` concurrency, Windows-safe handle lifecycle management, configurable `fsync` durability, and clean context-manager semantics—ready to drop into any local desktop application or CLI tool.

---

## Binary On-Disk Record Format Walkthrough

Every write (`PUT`) or delete (`DEL`) appends a single immutable big-endian (`>IQII`) binary frame to the active `.data` segment (`000001.data`, `000002.data`, ...):

```text
+---------------+-------------------+---------------+-----------------+---------+-----------+
|  CRC32 (4 B)  |  Timestamp (8 B)  | KeySize (4 B) | ValueSize (4 B) |   Key   |   Value   |
+---------------+-------------------+---------------+-----------------+---------+-----------+
|<------------------- 20-Byte Fixed Header (>IQII) ------------------>|<- var ->|<-- var -->|
                |<================= CRC32 Checksummed Body ================================>|
```

- **CRC32 (`uint32`):** IEEE 802.3 checksum (`zlib.crc32`) computed across `Timestamp + KeySize + ValueSize + Key + Value`. Any 1-bit silent corruption on disk immediately triggers a `ValueError` during `GET` or skips the frame during crash recovery.
- **Tombstone Marker (`0xFFFFFFFF`):** Deleting a key appends a frame with `ValueSize = 0xFFFFFFFF` and a 0-byte value payload, removing the key from `KeyDir` while preserving delete semantics across restarts until compaction purges it.
- **Companion `.hint` File Format (`>QIIQQI` — 36-Byte Header + Key):** Generated during compaction alongside every compacted `.data` segment:

```text
+-----------------+-------------+---------------+---------------+----------------+----------------+-------+
| Timestamp (8 B) | KeySz (4 B) | ValueSz (4 B) | ValuePos (8B) | RecordPos (8B) | RecordSz (4 B) |  Key  |
+-----------------+-------------+---------------+---------------+----------------+----------------+-------+
```

On cold startup, immutable segments with a `.hint` file rebuild `KeyDir` directly without scanning value payloads.

---

## Key Features

- **Append-Only Segment Rotation & `fsync` Durability:** Automatically rotates `.data` segments at `MAX_SEGMENT_BYTES` with a live runtime `fsync on write` durability toggle.
- **Live `KeyDir` Hash Table & Segment Dead-Space Map:** Searchable in-memory index (`Key -> File ID, Record Offset, Value Offset, Value Bytes, Timestamp`) paired with a stacked horizontal canvas visualizing **Live Bytes (Mint)**, **Stale Overwrites (Amber)**, and **Tombstones (Rose)** per segment.
- **One-Click Log Compaction & `.hint` Accelerator:** Merges fragmented segments into fresh compacted `.data` files, writes companion `.hint` indexes, atomically swaps `KeyDir` pointers, and reports exact **Bytes Reclaimed** and **Tombstones Purged**.
- **Interactive KV Command Shell & Quick Editor:** Supports `PUT`, `GET`, `DEL`, `KEYS`, `PREFIX`, `COMPACT`, `STATS`, and `HELP` with `Up`/`Down` command history, one-click command chips, and microsecond latency readouts.
- **Built-In `ops/sec` & `P50`/`P95`/`P99` Benchmarker:** Measures `Sequential Writes (PUT)`, `Random Overwrites (Fragmentation)`, and `Random Point Reads (O(1) GET)` with microsecond percentile tables and a throughput comparison chart.
- **Safe Bit-Flip & Torn-Write Fault-Injection Lab:** Inspect raw 20-byte binary frames in the Hex/ASCII viewer, flip 1 bit inside a live record on disk to trigger CRC32 failure, append 11 torn-tail garbage bytes, and run **Crash Recovery & Reopen** live.
- **JSON Snapshot Export & Import:** Export all live `KeyDir` entries to portable JSON or bulk-import JSON objects straight into the append-only log.

---

## Embeddable Python Library Quick Example

```python
from src.core.bitcask_engine import BitcaskDB

with BitcaskDB("./my_app_data", max_segment_bytes=65536, sync_on_write=True) as db:
    db.put("theme", "dark")
    db.put("user:1", "Alice")
    print(db.get_str("theme"))       # -> "dark" (O(1) seek + CRC32 verified)
    print(db.scan_prefix("user:"))   # -> [("user:1", "Alice")]
    db.delete("user:1")              # -> Appends 0xFFFFFFFF tombstone
```

---

## Visual Architecture Diagram

```text
bitcask-kv-engine/
├── .env.example                       # Configurable log level, segment size, fsync & benchmark defaults
├── pyproject.toml                     # Package metadata, runtime & dev dependencies, pytest config
├── requirements.txt                   # Minimal runtime dependencies (Pillow, python-dotenv)
├── run_local.bat                      # One-click Windows local venv bootstrap & studio launcher
├── build_windows.spec                 # PyInstaller standalone BitcaskKVStudio.exe specification
├── assets/
│   └── app_icon.ico                   # Multi-resolution (16–256px) Obsidian-Copper-Mint icon
├── installer/
│   └── setup.iss                      # Inno Setup 6 Windows installer wizard configuration
├── scripts/
│   ├── generate_icon.py               # Programmatic Pillow multi-resolution icon generator
│   ├── build_exe.bat                  # pytest -> icon -> PyInstaller standalone .exe pipeline
│   └── build_installer.bat            # build_exe.bat -> Inno Setup 6 compiler (graceful fallback)
├── src/
│   ├── main.py                        # High-DPI Windows entry point
│   ├── models/
│   │   └── storage_models.py          # KeyDirEntry, LogRecord, HintRecord, SegmentInfo, Stats models
│   ├── utils/
│   │   ├── config.py                  # .env loader & ~/.bitcask_studio/ workspace path manager
│   │   └── logger.py                  # Rotating file logger & thread-safe GUI status queue
│   ├── core/
│   │   ├── record_codec.py            # CRC32 >IQII record & >QIIQQI hint binary framing codec
│   │   ├── segment_manager.py         # Append-only segment rotation, O(1) seek, Windows handle safety
│   │   ├── bitcask_engine.py          # Thread-safe BitcaskDB, KeyDir, crash recovery, shell, JSON I/O
│   │   ├── compaction_engine.py       # Log merge/compaction engine & .hint writer
│   │   └── benchmark_runner.py        # Throughput/P50/P95/P99 benchmarker & FaultInjectionLab
│   └── gui/
│       ├── styles.py                  # Deep Obsidian-Indigo & Molten Copper-Mint TTK theme
│       ├── app.py                     # Studio coordinator & background worker threads
│       └── components/
│           ├── toolbar.py             # Grouped Database, Diagnostics & fsync durability controls
│           ├── kpi_strip.py           # 5 real-time storage KPI cards
│           ├── kv_console.py          # Quick Record Editor & Interactive Bitcask Shell
│           └── storage_xray.py        # 4-tab X-Ray (KeyDir, Dead-Space Map, Benchmarks, Hex/Fault Lab)
└── tests/
    ├── conftest.py                    # Isolated temporary BitcaskDB fixtures
    ├── test_codec_and_segments.py     # Binary codec, tombstones, CRC32, hints & rotation tests
    ├── test_bitcask_and_recovery.py   # CRUD, persistence, torn-tail truncation, shell & JSON tests
    └── test_compaction_and_benchmarks.py # Compaction, .hint fast-boot, benchmarks & fault lab tests
```

---

## Quickstart Guide

### Option 1: Windows Installer (`BitcaskKVStudio_Setup.exe`)
1. Download `BitcaskKVStudio_Setup.exe` from the repository's **GitHub Releases** page.
2. Run the installer wizard (creates Start Menu & optional Desktop shortcuts plus Control Panel uninstaller).
3. Launch **Bitcask KV Storage Studio** and click **Seed Fragmented Demo** -> **Compact / Merge Log** to explore live internals immediately.

### Option 2: One-Click Local Source Launcher (`run_local.bat`)
```bat
git clone https://github.com/aniket296/bitcask-kv-engine.git
cd bitcask-kv-engine
run_local.bat
```
`run_local.bat` automatically creates `.venv`, installs `requirements.txt`, generates `assets\app_icon.ico` if missing, and launches the High-DPI Studio.

### Option 3: Developer Terminal Setup (`venv` + `pip install -e .`)
```powershell
git clone https://github.com/aniket296/bitcask-kv-engine.git
cd bitcask-kv-engine
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m src.main
```

### Option 4: Rebuilding the Standalone `.exe` & Windows Installer
```bat
:: Build standalone dist\BitcaskKVStudio.exe (runs pytest first)
scripts\build_exe.bat

:: Build standalone .exe + Inno Setup installer (dist_installer\BitcaskKVStudio_Setup.exe)
scripts\build_installer.bat
```

---

## Tech Stack & Testing

| Layer | Technology |
| :--- | :--- |
| **Storage Engine Core** | Pure Python 3.11+ stdlib (`struct`, `zlib`, `os`, `threading`, `json`, `pathlib`) |
| **Desktop Studio UI** | Native Windows High-DPI `tkinter` / `ttk` (`clam` theme, custom `tk.Canvas` visualizations) |
| **Configuration & Assets** | `python-dotenv` (`.env` defaults) + `Pillow` (programmatic multi-resolution `.ico`) |
| **Testing** | `pytest` (15 automated tests covering binary framing, recovery, compaction, benchmarks & fault lab) |
| **Distribution** | `PyInstaller` (`BitcaskKVStudio.exe`) + `Inno Setup 6` (`BitcaskKVStudio_Setup.exe`) |

Run the full automated unit test suite:

```powershell
pytest
```
