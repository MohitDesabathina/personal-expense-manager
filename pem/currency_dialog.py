"""Explicit currency selection before a new personal ledger is created."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from tkinter import ttk

from pem.domain import CURRENCY_DECIMALS

CURRENCIES = tuple(CURRENCY_DECIMALS)


class CurrencyDialog:
    def __init__(
        self,
        parent: tk.Misc,
        on_choice: Callable[[str], None],
        on_cancel: Callable[[], None],
    ) -> None:
        self.on_choice = on_choice
        self.on_cancel = on_cancel
        self.window = tk.Toplevel(parent)
        self.window.title("Choose ledger currency")
        self.window.transient(parent.winfo_toplevel())
        self.window.resizable(False, False)
        self.choice = ""
        labels = {
            currency: f"{currency} — {CURRENCY_DECIMALS[currency]} decimal places"
            for currency in CURRENCIES
        }
        self.labels = labels
        self.selected = tk.StringVar(value=labels["USD"])
        frame = ttk.Frame(self.window, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(
            frame,
            text=(
                "Choose the single currency for your new personal ledger.\n"
                "This cannot be changed inside that ledger later."
            ),
            justify="left",
        ).pack(anchor="w", pady=(0, 10))
        self.selector = ttk.Combobox(
            frame,
            textvariable=self.selected,
            values=tuple(labels.values()),
            state="readonly",
            width=32,
        )
        self.selector.pack(fill="x", pady=(0, 12))
        self.selector.current(0)
        actions = ttk.Frame(frame)
        actions.pack(fill="x")
        self.save_button = ttk.Button(actions, text="Create ledger", command=self.save)
        self.save_button.pack(side="left")
        ttk.Button(actions, text="Cancel", command=self.cancel).pack(side="left", padx=(8, 0))
        self.window.bind("<Return>", lambda _event: self.save())
        self.window.bind("<Escape>", lambda _event: self.cancel())
        self.window.protocol("WM_DELETE_WINDOW", self.cancel)
        self.selector.focus_set()
        self.window.grab_set()

    def save(self) -> None:
        currency = self.selected.get().split(" — ", 1)[0]
        if currency not in CURRENCY_DECIMALS:
            return
        self.choice = currency
        self.window.grab_release()
        self.window.destroy()
        self.on_choice(currency)

    def cancel(self) -> None:
        if self.window.winfo_exists():
            self.window.grab_release()
            self.window.destroy()
        self.on_cancel()


def choose_currency(parent: tk.Misc) -> str | None:
    chosen: list[str] = []
    cancelled: list[bool] = []
    dialog = CurrencyDialog(parent, chosen.append, lambda: cancelled.append(True))
    parent.wait_window(dialog.window)
    if cancelled or not chosen:
        return None
    return chosen[0]


__all__ = ["CURRENCIES", "CurrencyDialog", "choose_currency"]
