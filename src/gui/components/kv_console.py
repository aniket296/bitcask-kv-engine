"""Interactive KV Command Shell and Quick Record Editor panel."""

from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Callable

from src.gui.styles import COLORS, FONTS


QUICK_CHIPS: list[str] = [
    "PUT user:1 Alice",
    "GET user:1",
    "DEL user:1",
    "KEYS",
    "PREFIX user:",
    "COMPACT",
    "STATS",
    "HELP",
]


class KVConsolePanel(tk.Frame):
    """Left-hand studio panel combining Quick Record Operations and Interactive Bitcask Shell."""

    def __init__(
        self,
        parent: tk.Widget,
        on_put: Callable[[str, str], tuple[bool, str]],
        on_get: Callable[[str], tuple[bool, str | None, str]],
        on_delete: Callable[[str], tuple[bool, str]],
        on_execute_command: Callable[[str], str],
    ) -> None:
        super().__init__(parent, bg=COLORS["bg_canvas"])
        self._on_put = on_put
        self._on_get = on_get
        self._on_delete = on_delete
        self._on_execute_command = on_execute_command

        self._history: list[str] = []
        self._history_idx: int = 0

        self._build_quick_editor()
        self._build_shell()

    def _build_quick_editor(self) -> None:
        card = tk.Frame(
            self,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        card.pack(fill=tk.X, pady=(0, 8))

        tk.Label(
            card,
            text="QUICK RECORD OPERATIONS",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_copper"],
            font=FONTS["section"],
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 8))

        form = tk.Frame(card, bg=COLORS["bg_surface"])
        form.pack(fill=tk.X)
        form.grid_columnconfigure(1, weight=1)

        tk.Label(
            form,
            text="Key",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
            width=7,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=(0, 6))
        self.key_var = tk.StringVar()
        self.key_entry = ttk.Entry(form, textvariable=self.key_var)
        self.key_entry.grid(row=0, column=1, sticky="ew", pady=(0, 6))

        tk.Label(
            form,
            text="Value",
            bg=COLORS["bg_surface"],
            fg=COLORS["text_muted"],
            font=FONTS["body_bold"],
            width=7,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", pady=(0, 8))
        self.value_var = tk.StringVar()
        self.value_entry = ttk.Entry(form, textvariable=self.value_var)
        self.value_entry.grid(row=1, column=1, sticky="ew", pady=(0, 8))

        btn_row = tk.Frame(card, bg=COLORS["bg_surface"])
        btn_row.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(
            btn_row,
            text="PUT (Append)",
            style="Copper.TButton",
            command=self._handle_put,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            btn_row,
            text="GET (O(1) Seek)",
            style="Mint.TButton",
            command=self._handle_get,
        ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Button(
            btn_row,
            text="DEL (Tombstone)",
            style="Danger.TButton",
            command=self._handle_delete,
        ).pack(side=tk.LEFT)

        self.readout_var = tk.StringVar(value="Ready — Enter a key and value to append to the log.")
        self.readout_lbl = tk.Label(
            card,
            textvariable=self.readout_var,
            bg=COLORS["bg_console"],
            fg=COLORS["accent_mint"],
            font=FONTS["mono_small"],
            anchor="w",
            padx=8,
            pady=5,
        )
        self.readout_lbl.pack(fill=tk.X)

    def _build_shell(self) -> None:
        card = tk.Frame(
            self,
            bg=COLORS["bg_surface"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
            padx=12,
            pady=10,
        )
        card.pack(fill=tk.BOTH, expand=True)

        header = tk.Frame(card, bg=COLORS["bg_surface"])
        header.pack(fill=tk.X, pady=(0, 6))
        tk.Label(
            header,
            text="INTERACTIVE BITCASK SHELL",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_copper"],
            font=FONTS["section"],
        ).pack(side=tk.LEFT)
        ttk.Button(header, text="Clear", command=self.clear_console).pack(side=tk.RIGHT)

        # Quick-click command chips (2 compact rows)
        chips_frame = tk.Frame(card, bg=COLORS["bg_surface"])
        chips_frame.pack(fill=tk.X, pady=(0, 6))
        for idx, cmd_text in enumerate(QUICK_CHIPS):
            chip = tk.Button(
                chips_frame,
                text=cmd_text,
                bg=COLORS["bg_surface_alt"],
                fg=COLORS["text_primary"],
                activebackground=COLORS["border"],
                activeforeground=COLORS["accent_mint"],
                relief=tk.FLAT,
                bd=0,
                padx=7,
                pady=3,
                font=FONTS["mono_small"],
                cursor="hand2",
                command=lambda c=cmd_text: self.run_command(c),
            )
            chip.grid(row=idx // 4, column=idx % 4, padx=(0, 4), pady=(0, 4), sticky="ew")
        for col in range(4):
            chips_frame.grid_columnconfigure(col, weight=1)

        # Console output area
        output_frame = tk.Frame(
            card,
            bg=COLORS["bg_console"],
            highlightbackground=COLORS["border"],
            highlightthickness=1,
        )
        output_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 6))

        self.console_text = tk.Text(
            output_frame,
            bg=COLORS["bg_console"],
            fg=COLORS["text_primary"],
            insertbackground=COLORS["accent_copper"],
            font=FONTS["mono_small"],
            wrap=tk.WORD,
            relief=tk.FLAT,
            padx=8,
            pady=8,
            state=tk.DISABLED,
        )
        scroll = ttk.Scrollbar(output_frame, orient=tk.VERTICAL, command=self.console_text.yview)
        self.console_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.console_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.console_text.tag_configure("prompt", foreground=COLORS["accent_copper"], font=FONTS["mono_bold"])
        self.console_text.tag_configure("cmd", foreground=COLORS["text_primary"], font=FONTS["mono_bold"])
        self.console_text.tag_configure("ok", foreground=COLORS["accent_mint"])
        self.console_text.tag_configure("err", foreground=COLORS["badge_rose"])
        self.console_text.tag_configure("muted", foreground=COLORS["text_muted"])

        # Command entry bar
        input_row = tk.Frame(card, bg=COLORS["bg_surface"])
        input_row.pack(fill=tk.X)

        tk.Label(
            input_row,
            text="bitcask>",
            bg=COLORS["bg_surface"],
            fg=COLORS["accent_copper"],
            font=FONTS["mono_bold"],
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.cmd_var = tk.StringVar()
        self.cmd_entry = ttk.Entry(input_row, textvariable=self.cmd_var)
        self.cmd_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6))
        self.cmd_entry.bind("<Return>", self._on_enter)
        self.cmd_entry.bind("<Up>", self._on_history_up)
        self.cmd_entry.bind("<Down>", self._on_history_down)

        ttk.Button(input_row, text="Run", style="Copper.TButton", command=self._on_enter).pack(
            side=tk.RIGHT
        )

        self.append_system_line("Bitcask Interactive Shell ready. Type HELP or click a chip above.")

    def load_key_value(self, key: str, value: str = "") -> None:
        """Populate the Quick Record Editor fields (e.g., when a KeyDir row is selected)."""
        self.key_var.set(key)
        self.value_var.set(value)

    def _set_readout(self, message: str, color: str) -> None:
        self.readout_var.set(message)
        self.readout_lbl.configure(fg=color)

    def _handle_put(self) -> None:
        key = self.key_var.get().strip()
        value = self.value_var.get()
        if not key:
            self._set_readout("Key cannot be empty.", COLORS["badge_amber"])
            return
        ok, msg = self._on_put(key, value)
        self._set_readout(msg, COLORS["accent_mint"] if ok else COLORS["badge_rose"])
        self.append_output(f"PUT {key} {value}", msg, is_error=not ok)

    def _handle_get(self) -> None:
        key = self.key_var.get().strip()
        if not key:
            self._set_readout("Enter a key to GET.", COLORS["badge_amber"])
            return
        ok, val, msg = self._on_get(key)
        if ok and val is not None:
            self.value_var.set(val)
            self._set_readout(msg, COLORS["accent_mint"])
        elif ok and val is None:
            self._set_readout(msg, COLORS["badge_amber"])
        else:
            self._set_readout(msg, COLORS["badge_rose"])
        self.append_output(f"GET {key}", msg, is_error=not ok)

    def _handle_delete(self) -> None:
        key = self.key_var.get().strip()
        if not key:
            self._set_readout("Enter a key to DEL.", COLORS["badge_amber"])
            return
        ok, msg = self._on_delete(key)
        self._set_readout(msg, COLORS["badge_amber"] if ok else COLORS["badge_rose"])
        self.append_output(f"DEL {key}", msg, is_error=not ok)

    def _on_enter(self, _event: tk.Event | None = None) -> None:
        cmd = self.cmd_var.get().strip()
        if not cmd:
            return
        self.cmd_var.set("")
        self.run_command(cmd)

    def run_command(self, cmd: str) -> None:
        """Execute a command through the callback, record history, and print output."""
        if not self._history or self._history[-1] != cmd:
            self._history.append(cmd)
        self._history_idx = len(self._history)

        output = self._on_execute_command(cmd)
        is_err = output.startswith("ERR:")
        self.append_output(cmd, output, is_error=is_err)

    def _on_history_up(self, _event: tk.Event) -> str:
        if self._history and self._history_idx > 0:
            self._history_idx -= 1
            self.cmd_var.set(self._history[self._history_idx])
            self.cmd_entry.icursor(tk.END)
        return "break"

    def _on_history_down(self, _event: tk.Event) -> str:
        if not self._history:
            return "break"
        if self._history_idx < len(self._history) - 1:
            self._history_idx += 1
            self.cmd_var.set(self._history[self._history_idx])
        else:
            self._history_idx = len(self._history)
            self.cmd_var.set("")
        self.cmd_entry.icursor(tk.END)
        return "break"

    def append_output(self, command: str, response: str, is_error: bool = False) -> None:
        """Append a prompt + command + response block to the monospace console."""
        self.console_text.configure(state=tk.NORMAL)
        self.console_text.insert(tk.END, "bitcask> ", "prompt")
        self.console_text.insert(tk.END, f"{command}\n", "cmd")
        if response:
            self.console_text.insert(tk.END, f"{response}\n\n", "err" if is_error else "ok")
        self.console_text.see(tk.END)
        self.console_text.configure(state=tk.DISABLED)

    def append_system_line(self, message: str, is_error: bool = False) -> None:
        """Append a system notification line to the console."""
        self.console_text.configure(state=tk.NORMAL)
        self.console_text.insert(tk.END, f"[studio] {message}\n", "err" if is_error else "muted")
        self.console_text.see(tk.END)
        self.console_text.configure(state=tk.DISABLED)

    def clear_console(self) -> None:
        """Clear all console text."""
        self.console_text.configure(state=tk.NORMAL)
        self.console_text.delete("1.0", tk.END)
        self.console_text.configure(state=tk.DISABLED)
