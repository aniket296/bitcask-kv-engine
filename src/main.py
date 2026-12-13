"""Application entry point for Custom Embedded Key-Value Store (Bitcask Engine) Studio."""

from __future__ import annotations

import ctypes
import sys
import tkinter as tk

from src.gui.app import BitcaskStudioApp
from src.utils.logger import setup_logger


def _enable_windows_high_dpi() -> None:
    """Enable per-monitor / system DPI awareness on Windows 10/11 for crisp text."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def main() -> None:
    """Launch the Bitcask KV Storage Studio desktop application."""
    _enable_windows_high_dpi()
    setup_logger()

    root = tk.Tk()
    BitcaskStudioApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
