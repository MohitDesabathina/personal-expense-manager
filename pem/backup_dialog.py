"""Password dialogs; values are cleared and never assigned to application state."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk


class BackupPasswordDialog:
    def __init__(self, root: tk.Tk, save: Callable[[str], None], closed: Callable[[], None]) -> None:
        self.save_callback = save
        self.closed_callback = closed
        self.password = tk.StringVar()
        self.confirmation = tk.StringVar()
        self.window = tk.Toplevel(root)
        self.window.title("Back up ledger")
        self.window.transient(root)
        self.window.resizable(False, False)
        frame = ttk.Frame(self.window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=(
                "The .pemb backup is encrypted. Use at least 12 characters.\n"
                "A forgotten password cannot be recovered. Keep a separate copy safely."
            ),
            wraplength=440,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Label(frame, text="Password").grid(row=1, column=0, sticky="w", pady=4)
        password_entry = ttk.Entry(frame, textvariable=self.password, show="•", width=36)
        password_entry.grid(row=1, column=1, sticky="ew", pady=4)
        ttk.Label(frame, text="Confirm password").grid(row=2, column=0, sticky="w", pady=4)
        confirmation_entry = ttk.Entry(frame, textvariable=self.confirmation, show="•", width=36)
        confirmation_entry.grid(row=2, column=1, sticky="ew", pady=4)
        actions = ttk.Frame(frame)
        actions.grid(row=3, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(actions, text="Cancel", command=self.close).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="Encrypt and save", command=self.save).pack(side="left")
        self.window.bind("<Return>", lambda _event: self.save())
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        password_entry.focus_set()
        self.window.grab_set()

    def save(self) -> None:
        password = self.password.get()
        if len(password) < 12:
            messagebox.showerror("Back up ledger", "Password must be at least 12 characters", parent=self.window)
            return
        if password != self.confirmation.get():
            messagebox.showerror("Back up ledger", "Passwords do not match", parent=self.window)
            return
        self.password.set("")
        self.confirmation.set("")
        self.window.destroy()
        self.save_callback(password)

    def close(self) -> None:
        self.password.set("")
        self.confirmation.set("")
        self.window.destroy()
        self.closed_callback()


class RestorePasswordDialog:
    def __init__(self, root: tk.Tk, save: Callable[[str], None], closed: Callable[[], None]) -> None:
        self.save_callback = save
        self.closed_callback = closed
        self.password = tk.StringVar()
        self.window = tk.Toplevel(root)
        self.window.title("Restore ledger")
        self.window.transient(root)
        self.window.resizable(False, False)
        frame = ttk.Frame(self.window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=(
                "The whole backup is checked before the ledger changes. Your current ledger is kept as "
                "ledger-before-restore.db.\nA forgotten backup password cannot be recovered."
            ),
            wraplength=440,
        ).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 12))
        ttk.Label(frame, text="Backup password").grid(row=1, column=0, sticky="w", pady=4)
        password_entry = ttk.Entry(frame, textvariable=self.password, show="•", width=36)
        password_entry.grid(row=1, column=1, sticky="ew", pady=4)
        actions = ttk.Frame(frame)
        actions.grid(row=2, column=0, columnspan=2, sticky="e", pady=(12, 0))
        ttk.Button(actions, text="Cancel", command=self.close).pack(side="left", padx=(0, 6))
        ttk.Button(actions, text="Check and restore", command=self.save).pack(side="left")
        self.window.bind("<Return>", lambda _event: self.save())
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        password_entry.focus_set()
        self.window.grab_set()

    def save(self) -> None:
        password = self.password.get()
        self.password.set("")
        self.window.destroy()
        self.save_callback(password)

    def close(self) -> None:
        self.password.set("")
        self.window.destroy()
        self.closed_callback()
