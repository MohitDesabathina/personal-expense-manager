"""Keyboard-accessible general split editor."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import date
from tkinter import messagebox, ttk

from pem.domain import format_amount, parse_amount
from pem.repo import AccountRow
from pem.service import EntryDetails, EntrySplit


class SplitEditor:
    def __init__(
        self,
        parent: ttk.Frame,
        row: int,
        labels: list[str],
        remove: Callable[[SplitEditor], None],
    ) -> None:
        self.account = tk.StringVar(value=labels[0] if labels else "")
        self.direction = tk.StringVar(value="From" if row == 0 else "To")
        self.amount = tk.StringVar()
        self.memo = tk.StringVar()
        self.frame = ttk.Frame(parent)
        self.frame.grid(row=row, column=0, sticky="ew", pady=2)
        self.frame.columnconfigure(3, weight=1)
        ttk.Combobox(self.frame, textvariable=self.account, values=labels, state="readonly", width=28).grid(
            row=0, column=0, padx=3
        )
        ttk.Combobox(self.frame, textvariable=self.direction, values=("From", "To"), state="readonly", width=7).grid(
            row=0, column=1, padx=3
        )
        amount_entry = ttk.Entry(self.frame, textvariable=self.amount, width=14)
        amount_entry.grid(row=0, column=2, padx=3)
        ttk.Entry(self.frame, textvariable=self.memo, width=24).grid(row=0, column=3, padx=3, sticky="ew")
        ttk.Button(self.frame, text="Remove", command=lambda: remove(self)).grid(row=0, column=4, padx=3)

    def split(self, account_by_label: dict[str, int], decimals: int) -> EntrySplit:
        amount = parse_amount(self.amount.get(), decimals)
        if amount < 0:
            raise ValueError("Choose From or To instead of entering a minus sign")
        if self.direction.get() == "From":
            amount = -amount
        return EntrySplit(account_by_label[self.account.get()], amount, self.memo.get())


class EntryDialog:
    def __init__(
        self,
        parent: tk.Tk,
        accounts: list[AccountRow],
        decimals: int,
        save: Callable[[str, str, str, list[EntrySplit]], None],
        details: EntryDetails | None = None,
    ) -> None:
        self.accounts = accounts
        self.decimals = decimals
        self.save_callback = save
        self.details = details
        self.labels = [f"{account.name} [{account.kind}]" for account in accounts]
        self.account_by_label = dict(zip(self.labels, [account.id for account in accounts], strict=True))
        self.window = tk.Toplevel(parent)
        self.window.title("Edit split entry" if details else "New split entry")
        self.window.transient(parent)
        self.window.grab_set()
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)
        self.payee = tk.StringVar(value=details.payee if details else "")
        self.on_date = tk.StringVar(value=details.on_date if details else date.today().isoformat())
        self.note = tk.StringVar(value=details.note if details else "")
        header = ttk.Frame(self.window, padding=8)
        header.grid(row=0, column=0, sticky="ew")
        for column, (label, variable) in enumerate(
            (("Payee", self.payee), ("Date", self.on_date), ("Note", self.note))
        ):
            ttk.Label(header, text=label).grid(row=0, column=column * 2, sticky="w")
            ttk.Entry(header, textvariable=variable, width=28).grid(row=0, column=column * 2 + 1, padx=(4, 12))
        canvas = tk.Canvas(self.window, highlightthickness=0, width=720, height=280)
        scrollbar = ttk.Scrollbar(self.window, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.grid(row=1, column=0, sticky="nsew", padx=(8, 0))
        scrollbar.grid(row=1, column=1, sticky="ns", padx=(0, 8))
        self.rows_frame = ttk.Frame(canvas)
        self.rows_frame.columnconfigure(0, weight=1)
        canvas_window = canvas.create_window((0, 0), window=self.rows_frame, anchor="nw")
        self.rows_frame.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda event: canvas.itemconfigure(canvas_window, width=event.width))
        buttons = ttk.Frame(self.window, padding=8)
        buttons.grid(row=2, column=0, sticky="ew")
        ttk.Button(buttons, text="Add split", command=self.add_row).pack(side="left")
        self.put_rest_button = ttk.Button(buttons, text="Put the rest here", command=self.put_rest)
        self.balance_label = ttk.Label(buttons, text="")
        self.balance_label.pack(side="left", padx=8)
        self.imbalance = 0
        self.save_button = ttk.Button(buttons, text="Save", command=self.save)
        self.save_button.pack(side="right", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right")
        self.editors: list[SplitEditor] = []
        if details:
            for split in details.splits:
                editor = self.add_row()
                account = next(account for account in accounts if account.id == split.account_id)
                editor.account.set(f"{account.name} [{account.kind}]")
                editor.direction.set("From" if split.amount < 0 else "To")
                editor.amount.set(format_amount(abs(split.amount), decimals))
                editor.memo.set(split.memo)
        else:
            self.add_row()
            self.add_row()
        self.escape_binding = self.window.bind_all("<Escape>", lambda _event: self.close())
        self.save_binding = self.window.bind_all("<Control-Return>", lambda _event: self.save())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.focus_set()

    def add_row(self) -> SplitEditor:
        editor = SplitEditor(self.rows_frame, len(self.editors), self.labels, self.remove_row)
        self.editors.append(editor)
        return editor

    def remove_row(self, editor: SplitEditor) -> None:
        editor.frame.destroy()
        self.editors.remove(editor)
        for row, item in enumerate(self.editors):
            item.frame.grid(row=row, column=0, sticky="ew", pady=2)

    def save(self) -> None:
        try:
            splits = [editor.split(self.account_by_label, self.decimals) for editor in self.editors]
            if not 2 <= len(splits) <= 100 or any(split.amount == 0 for split in splits):
                raise ValueError("Keep 2 to 100 splits, each with a non-zero amount")
            self.imbalance = sum(split.amount for split in splits)
            if self.imbalance:
                self.balance_label.configure(
                    text=f"Out of balance by {format_amount(abs(self.imbalance), self.decimals)}"
                )
                self.put_rest_button.pack(side="left", padx=4)
                return
            self.save_button.configure(state="disabled")
            self.save_callback(self.on_date.get(), self.payee.get(), self.note.get(), splits)
        except (ValueError, KeyError) as error:
            messagebox.showerror("Split entry", str(error), parent=self.window)
            return
        self.close()

    def put_rest(self) -> None:
        editor = self.editors[-1]
        current = editor.split(self.account_by_label, self.decimals).amount - self.imbalance
        if current == 0:
            self.balance_label.configure(text="The last split would be zero; change another split")
            return
        editor.direction.set("From" if current < 0 else "To")
        editor.amount.set(format_amount(abs(current), self.decimals))
        self.imbalance = 0
        self.balance_label.configure(text="Balance filled; save again to confirm")
        self.put_rest_button.pack_forget()

    def close(self) -> None:
        self.window.unbind_all("<Escape>")
        self.window.unbind_all("<Control-Return>")
        self.window.grab_release()
        self.window.destroy()
