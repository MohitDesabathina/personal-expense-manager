"""Budget and recurring-rule dialogs with real balanced split editors."""

from __future__ import annotations

import tkinter as tk
from collections.abc import Callable
from datetime import date
from tkinter import messagebox, ttk

from pem.budgets import month_words
from pem.domain import format_amount, parse_amount
from pem.entry_dialog import SplitEditor
from pem.recurring import RecurringRuleInput, RuleSplit
from pem.repo import AccountRow


class BudgetDialog:
    def __init__(
        self,
        parent: tk.Tk,
        category: AccountRow,
        month: str,
        decimals: int,
        save: Callable[[int | None, str | None, str], None],
        amount: int | None = None,
        mode: str | None = None,
    ) -> None:
        self.window = tk.Toplevel(parent)
        self.window.title(f"Budget — {category.name}")
        self.window.transient(parent)
        self.window.grab_set()
        self.amount = tk.StringVar(value=format_amount(amount, decimals) if amount is not None else "")
        self.mode = tk.StringVar(value=mode or "SURPLUS")
        self.scope = tk.StringVar(value="FROM_NOW")
        self.decimals = decimals
        self.save_callback = save
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"{category.name} — {month_words(month)}", style="Heading.TLabel").grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 10)
        )
        ttk.Label(frame, text="Amount").grid(row=1, column=0, sticky="w")
        amount_entry = ttk.Entry(frame, textvariable=self.amount, width=22)
        amount_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Label(frame, text="Rollover").grid(row=2, column=0, sticky="w")
        ttk.Combobox(
            frame,
            textvariable=self.mode,
            values=("NONE", "SURPLUS", "ALL"),
            state="readonly",
            width=19,
        ).grid(row=2, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Radiobutton(frame, text="This month only", variable=self.scope, value="THIS_MONTH").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=3
        )
        ttk.Radiobutton(frame, text="From this month on", variable=self.scope, value="FROM_NOW").grid(
            row=4, column=0, columnspan=2, sticky="w", pady=3
        )
        ttk.Label(
            frame,
            text="NONE resets carry; SURPLUS carries only a positive remainder; ALL carries the signed remainder.",
            wraplength=390,
        ).grid(row=5, column=0, columnspan=2, sticky="w", pady=8)
        buttons = ttk.Frame(frame)
        buttons.grid(row=6, column=0, columnspan=2, sticky="ew")
        ttk.Button(buttons, text="No budget from this month", command=self.clear).pack(side="left")
        self.save_button = ttk.Button(buttons, text="Save budget", command=self.save)
        self.save_button.pack(side="right", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right")
        amount_entry.bind("<Return>", lambda _event: self.save())
        self.window.bind("<Escape>", lambda _event: self.close())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        amount_entry.focus_set()

    def save(self) -> None:
        try:
            amount = parse_amount(self.amount.get(), self.decimals)
            if amount < 0:
                raise ValueError("Budget amount cannot be negative")
        except ValueError as error:
            messagebox.showerror("Budget", str(error), parent=self.window)
            return
        self.save_button.configure(state="disabled")
        self.save_callback(amount, self.mode.get(), self.scope.get())
        self.close()

    def clear(self) -> None:
        if self.scope.get() != "FROM_NOW":
            messagebox.showerror("Budget", "Choose From this month on to remove a budget", parent=self.window)
            return
        self.save_callback(None, None, "FROM_NOW")
        self.close()

    def close(self) -> None:
        self.window.grab_release()
        self.window.destroy()


class RecurringRuleDialog:
    def __init__(
        self,
        parent: tk.Tk,
        accounts: list[AccountRow],
        decimals: int,
        save: Callable[[RecurringRuleInput], None],
        initial: RecurringRuleInput | None = None,
        schedule_editable: bool = True,
    ) -> None:
        self.accounts = accounts
        self.decimals = decimals
        self.save_callback = save
        self.labels = [f"{account.name} [{account.kind}]" for account in accounts]
        self.account_by_label = dict(zip(self.labels, [account.id for account in accounts], strict=True))
        self.window = tk.Toplevel(parent)
        self.window.title("Recurring rule" if initial is None else "Edit recurring rule")
        self.window.transient(parent)
        self.window.grab_set()
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(1, weight=1)
        self.name = tk.StringVar(value=initial.name if initial else "")
        self.every = tk.StringVar(value=str(initial.every) if initial else "1")
        self.unit = tk.StringVar(value=initial.unit if initial else "MONTH")
        self.anchor = tk.StringVar(value=initial.anchor if initial else date.today().isoformat())
        self.month_end = tk.BooleanVar(value=initial.month_end if initial else False)
        self.until = tk.StringVar(value=initial.until or "" if initial else "")
        self.payee = tk.StringVar(value=initial.payee if initial else "")
        self.note = tk.StringVar(value=initial.note if initial else "")
        header = ttk.Frame(self.window, padding=8)
        header.grid(row=0, column=0, sticky="ew")
        fields = (
            ("Unique rule name", self.name),
            ("Every", self.every),
            ("Anchor (YYYY-MM-DD)", self.anchor),
            ("Until (optional)", self.until),
            ("Payee", self.payee),
            ("Note", self.note),
        )
        self.schedule_widgets: list[ttk.Entry | ttk.Combobox | ttk.Checkbutton] = []
        for index, (label, variable) in enumerate(fields):
            row, column = divmod(index, 2)
            ttk.Label(header, text=label).grid(row=row, column=column * 2, sticky="w", pady=2)
            entry = ttk.Entry(header, textvariable=variable, width=27)
            entry.grid(row=row, column=column * 2 + 1, padx=(4, 12), pady=2, sticky="ew")
            if label in ("Unique rule name", "Every", "Anchor (YYYY-MM-DD)", "Until (optional)"):
                self.schedule_widgets.append(entry)
        ttk.Label(header, text="Unit").grid(row=3, column=0, sticky="w")
        unit = ttk.Combobox(
            header, textvariable=self.unit, values=("DAY", "WEEK", "MONTH", "YEAR"), state="readonly", width=12
        )
        unit.grid(row=3, column=1, sticky="w", padx=(4, 12))
        self.schedule_widgets.append(unit)
        month_end = ttk.Checkbutton(header, text="Last day of each month", variable=self.month_end)
        month_end.grid(row=3, column=2, columnspan=2, sticky="w")
        self.schedule_widgets.append(month_end)
        if not schedule_editable:
            for widget in self.schedule_widgets:
                widget.configure(state="disabled")
        canvas = tk.Canvas(self.window, highlightthickness=0, width=750, height=230)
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
        buttons.grid(row=2, column=0, columnspan=2, sticky="ew")
        ttk.Button(buttons, text="Add split", command=self.add_row).pack(side="left")
        self.put_rest_button = ttk.Button(buttons, text="Put the rest here", command=self.put_rest)
        self.balance_label = ttk.Label(buttons, text="")
        self.balance_label.pack(side="left", padx=8)
        self.save_button = ttk.Button(buttons, text="Save recurring rule", command=self.save)
        self.save_button.pack(side="right", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right")
        self.imbalance = 0
        self.editors: list[SplitEditor] = []
        if initial:
            for split in initial.splits:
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

    def rule(self) -> RecurringRuleInput:
        try:
            every = int(self.every.get())
        except ValueError as error:
            raise ValueError("Every must be a whole number from 1 to 99") from error
        splits = [editor.split(self.account_by_label, self.decimals) for editor in self.editors]
        if not 2 <= len(splits) <= 100 or any(split.amount == 0 for split in splits):
            raise ValueError("Keep 2 to 100 splits, each with a non-zero amount")
        self.imbalance = sum(split.amount for split in splits)
        if self.imbalance:
            self.balance_label.configure(text=f"Out of balance by {format_amount(abs(self.imbalance), self.decimals)}")
            self.put_rest_button.pack(side="left", padx=4)
            raise ValueError("Recurring splits must add up to zero")
        return RecurringRuleInput(
            self.name.get(),
            self.unit.get(),
            every,
            self.anchor.get(),
            self.month_end.get(),
            self.until.get() or None,
            self.payee.get(),
            self.note.get(),
            tuple(RuleSplit(split.account_id, split.amount, split.memo) for split in splits),
        )

    def save(self) -> None:
        try:
            rule = self.rule()
        except (ValueError, KeyError) as error:
            messagebox.showerror("Recurring rule", str(error), parent=self.window)
            return
        self.save_button.configure(state="disabled")
        self.save_callback(rule)
        self.close()

    def put_rest(self) -> None:
        try:
            editor = self.editors[-1]
            current = editor.split(self.account_by_label, self.decimals).amount - self.imbalance
        except (IndexError, ValueError, KeyError) as error:
            messagebox.showerror("Recurring rule", str(error), parent=self.window)
            return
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
