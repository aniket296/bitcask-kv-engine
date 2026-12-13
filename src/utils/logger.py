"""Rotating file logger and thread-safe GUI status queue handler."""

from __future__ import annotations

import logging
import queue
from logging.handlers import RotatingFileHandler
from pathlib import Path

from src.utils.config import load_config


class GuiQueueHandler(logging.Handler):
    """Thread-safe logging handler that pushes formatted messages to a bounded queue."""

    def __init__(self, target_queue: queue.Queue[str]) -> None:
        super().__init__()
        self._queue = target_queue

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = self.format(record)
            try:
                self._queue.put_nowait(msg)
            except queue.Full:
                try:
                    self._queue.get_nowait()
                except queue.Empty:
                    pass
                self._queue.put_nowait(msg)
        except Exception:
            self.handleError(record)


_STATUS_QUEUE: queue.Queue[str] = queue.Queue(maxsize=256)
_LOGGER_INITIALIZED = False


def get_status_queue() -> queue.Queue[str]:
    """Return the shared thread-safe queue of recent log messages for the GUI status bar."""
    return _STATUS_QUEUE


def setup_logger(
    name: str = "bitcask_studio",
    log_file: Path | None = None,
    level: str | None = None,
) -> logging.Logger:
    """Configure and return the application rotating file logger + GUI queue handler."""
    global _LOGGER_INITIALIZED

    cfg = load_config()
    resolved_file = log_file or cfg.log_file
    resolved_level = getattr(logging, (level or cfg.log_level).upper(), logging.INFO)

    logger = logging.getLogger(name)
    logger.setLevel(resolved_level)
    logger.propagate = False

    if not logger.handlers:
        resolved_file.parent.mkdir(parents=True, exist_ok=True)

        file_handler = RotatingFileHandler(
            filename=str(resolved_file),
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(resolved_level)
        file_handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
                datefmt="%Y-%m-%d %H:%M:%S",
            )
        )
        logger.addHandler(file_handler)

        gui_handler = GuiQueueHandler(_STATUS_QUEUE)
        gui_handler.setLevel(logging.INFO)
        gui_handler.setFormatter(logging.Formatter(fmt="%(levelname)s: %(message)s"))
        logger.addHandler(gui_handler)

        _LOGGER_INITIALIZED = True

    return logger


def get_logger(child_name: str | None = None) -> logging.Logger:
    """Retrieve the root studio logger or a named child logger."""
    root_logger = setup_logger()
    if child_name:
        return root_logger.getChild(child_name)
    return root_logger
