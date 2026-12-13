"""Environment configuration loader and local studio workspace path utilities."""

from __future__ import annotations

import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from dotenv import load_dotenv


DEFAULT_LOG_LEVEL = "INFO"
DEFAULT_MAX_SEGMENT_BYTES = 65536
DEFAULT_SYNC_ON_WRITE = False
DEFAULT_BENCHMARK_OPS = 2000


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: str | None, default: int, minimum: int = 1) -> int:
    if raw is None:
        return default
    try:
        value = int(raw.strip())
        return max(minimum, value)
    except ValueError:
        return default


def get_project_root() -> Path:
    """Return the runtime project root (handles both source and PyInstaller frozen builds)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent.parent


def get_asset_path(filename: str) -> Path:
    """Resolve an asset file inside assets/ for both dev and PyInstaller runs."""
    return get_project_root() / "assets" / filename


def get_studio_home() -> Path:
    """Return and ensure the user's ~/.bitcask_studio/ directory exists."""
    override = os.getenv("BITCASK_STUDIO_HOME")
    preferred = Path(override) if override else (Path.home() / ".bitcask_studio")
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        return preferred
    except PermissionError:
        fallback = Path(tempfile.gettempdir()) / "bitcask_studio"
        fallback.mkdir(parents=True, exist_ok=True)
        return fallback


def get_default_db_dir() -> Path:
    """Return and ensure ~/.bitcask_studio/default_db/ exists."""
    db_dir = get_studio_home() / "default_db"
    db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir


def get_log_file_path() -> Path:
    """Return the path to ~/.bitcask_studio/app.log."""
    return get_studio_home() / "app.log"


@dataclass(frozen=True)
class AppConfig:
    """Typed application settings loaded from environment / .env."""

    log_level: str
    max_segment_bytes: int
    sync_on_write: bool
    default_benchmark_ops: int
    studio_home: Path
    default_db_dir: Path
    log_file: Path


def load_config(env_path: Path | None = None) -> AppConfig:
    """Load configuration from .env (if present) and environment variables."""
    candidate = env_path or (get_project_root() / ".env")
    if candidate.is_file():
        load_dotenv(dotenv_path=candidate, override=False)
    else:
        load_dotenv(override=False)

    log_level = os.getenv("APP_LOG_LEVEL", DEFAULT_LOG_LEVEL).strip().upper() or DEFAULT_LOG_LEVEL
    max_segment_bytes = _parse_int(
        os.getenv("MAX_SEGMENT_BYTES"),
        DEFAULT_MAX_SEGMENT_BYTES,
        minimum=256,
    )
    sync_on_write = _parse_bool(os.getenv("SYNC_ON_WRITE"), DEFAULT_SYNC_ON_WRITE)
    default_benchmark_ops = _parse_int(
        os.getenv("DEFAULT_BENCHMARK_OPS"),
        DEFAULT_BENCHMARK_OPS,
        minimum=10,
    )

    studio_home = get_studio_home()
    default_db_dir = get_default_db_dir()
    log_file = get_log_file_path()

    return AppConfig(
        log_level=log_level,
        max_segment_bytes=max_segment_bytes,
        sync_on_write=sync_on_write,
        default_benchmark_ops=default_benchmark_ops,
        studio_home=studio_home,
        default_db_dir=default_db_dir,
        log_file=log_file,
    )


def get_max_segment_bytes() -> int:
    """Return configured MAX_SEGMENT_BYTES."""
    return load_config().max_segment_bytes


def get_sync_on_write() -> bool:
    """Return configured SYNC_ON_WRITE."""
    return load_config().sync_on_write


def get_default_benchmark_ops() -> int:
    """Return configured DEFAULT_BENCHMARK_OPS."""
    return load_config().default_benchmark_ops
