"""Tk dialogs for explicit CSV profiles and import preview decisions."""

from __future__ import annotations

import time
import tkinter as tk
from collections.abc import Callable
from tkinter import messagebox, ttk

from pem.domain import format_amount
from pem.importing import (
    CsvDocument,
    CsvProfile,
    ImportDecision,
    ImportPreview,
    ImportPreviewRow,
    ImportRequest,
)
from pem.repo import AccountRow


class ImportProfileDialog:
    def __init__(
        self, parent: tk.Tk, initial: CsvProfile, save: Callable[[CsvProfile], None], cancel: Callable[[], None]
    ) -> None:
        self.save_callback = save
        self.cancel_callback = cancel
        self.completed = False
        self.window = tk.Toplevel(parent)
        self.window.title("CSV columns and formats")
        self.window.transient(parent)
        self.window.grab_set()
        self.delimiter = tk.StringVar(value=initial.delimiter)
        self.encoding = tk.StringVar(value=initial.encoding)
        self.date_column = tk.StringVar(value=str(initial.date_column + 1))
        self.amount_column = tk.StringVar(value=str(initial.amount_column + 1))
        self.text_column = tk.StringVar(value=str(initial.text_column + 1))
        self.reference_column = tk.StringVar(
            value="" if initial.reference_column is None else str(initial.reference_column + 1)
        )
        self.date_format = tk.StringVar(value=initial.date_format)
        self.decimal_mark = tk.StringVar(value=initial.decimal_mark)
        self.sign_rule = tk.StringVar(value=initial.sign_rule)
        self.has_header = tk.BooleanVar(value=initial.has_header)
        frame = ttk.Frame(self.window, padding=12)
        frame.pack(fill="both", expand=True)
        fields = (
            ("Delimiter", self.delimiter, (",", ";", "|", "\t")),
            ("Encoding", self.encoding, ("utf-8-sig", "utf-8", "cp1252")),
            ("Date column (1-based)", self.date_column, None),
            ("Amount column (1-based)", self.amount_column, None),
            ("Bank text column (1-based)", self.text_column, None),
            ("Reference column (blank if none)", self.reference_column, None),
            ("Date format", self.date_format, ("%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y")),
            ("Decimal mark", self.decimal_mark, (".", ",")),
            ("Bank signs", self.sign_rule, ("AS_SIGNED", "REVERSED")),
        )
        for row, (label, variable, values) in enumerate(fields):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=3)
            widget: tk.Widget
            if values is None:
                widget = ttk.Entry(frame, textvariable=variable, width=24)
            else:
                widget = ttk.Combobox(frame, textvariable=variable, values=values, width=22)
            widget.grid(row=row, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Checkbutton(frame, text="First row is a header", variable=self.has_header).grid(
            row=len(fields), column=0, columnspan=2, sticky="w", pady=4
        )
        buttons = ttk.Frame(frame)
        buttons.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="e", pady=(8, 0))
        ttk.Button(buttons, text="Read CSV", command=self.save).pack(side="right", padx=4)
        ttk.Button(buttons, text="Cancel", command=self.close).pack(side="right")
        self.window.bind_all("<Escape>", lambda _event: self.close())
        self.window.bind_all("<Return>", lambda _event: self.save())
        self.window.protocol("WM_DELETE_WINDOW", self.close)

    def save(self) -> None:
        try:
            reference = self.reference_column.get().strip()
            profile = CsvProfile(
                delimiter=self.delimiter.get(),
                encoding=self.encoding.get(),
                date_column=int(self.date_column.get()) - 1,
                amount_column=int(self.amount_column.get()) - 1,
                text_column=int(self.text_column.get()) - 1,
                reference_column=int(reference) - 1 if reference else None,
                date_format=self.date_format.get(),
                decimal_mark=self.decimal_mark.get(),
                sign_rule=self.sign_rule.get(),
                has_header=self.has_header.get(),
            )
        except ValueError:
            messagebox.showerror("CSV profile", "Column numbers must be whole numbers", parent=self.window)
            return
        self.completed = True
        self.save_callback(profile)
        self.close()

    def close(self) -> None:
        if not self.window.winfo_exists():
            return
        self.window.unbind_all("<Escape>")
        self.window.unbind_all("<Return>")
        self.window.grab_release()
        self.window.destroy()
        if not self.completed:
            self.cancel_callback()


class ImportDialog:
    def __init__(
        self,
        parent: tk.Tk,
        document: CsvDocument,
        preview: ImportPreview,
        accounts: list[AccountRow],
        decimals: int,
        commit: Callable[[ImportRequest], None],
        closed: Callable[[], None],
    ) -> None:
        self.document = document
        self.preview = preview
        self.decimals = decimals
        self.commit_callback = commit
        self.closed_callback = closed
        self.rows = {row.line: row for row in preview.rows}
        self.decisions: dict[int, ImportDecision] = {}
        self.categories: dict[int, int] = {}
        self.force_lines: set[int] = set()
        self.link_all = False
        self.leave_unreadable = tk.BooleanVar(value=False)
        self.window = tk.Toplevel(parent)
        self.window.title(f"Import {document.file_name}")
        self.window.geometry("1100x650")
        self.window.transient(parent)
        self.window.grab_set()
        self.window.columnconfigure(0, weight=1)
        self.window.rowconfigure(0, weight=1)
        columns = ("line", "date", "text", "amount", "status", "choice", "category")
        self.tree = ttk.Treeview(self.window, columns=columns, show="headings", selectmode="extended")
        headings = ("Line", "Date", "Bank text", "Amount", "Status", "Decision", "Category")
        widths = (55, 125, 240, 100, 155, 125, 180)
        for column, heading, width in zip(columns, headings, widths, strict=True):
            self.tree.heading(column, text=heading)
            self.tree.column(column, width=width, anchor="e" if column in ("line", "amount") else "w")
        self.tree.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=8, pady=8)
        scrollbar = ttk.Scrollbar(self.window, orient="vertical", command=self.tree.yview)
        scrollbar.grid(row=0, column=2, sticky="ns", pady=8)
        self.tree.configure(yscrollcommand=scrollbar.set)
        category_accounts = [
            account for account in accounts if not account.archived and account.kind in ("EXPENSE", "INCOME")
        ]
        self.category_labels = [f"{account.name} [{account.kind}]" for account in category_accounts]
        self.category_ids = dict(zip(self.category_labels, [account.id for account in category_accounts], strict=True))
        self._category_names = {value: label for label, value in self.category_ids.items()}
        self._render_position = 0
        self.tree.bind("<<TreeviewSelect>>", lambda _event: self._selection_changed())
        controls = ttk.Frame(self.window, padding=8)
        controls.grid(row=1, column=0, columnspan=3, sticky="ew")
        self.category = tk.StringVar()
        ttk.Combobox(
            controls, textvariable=self.category, values=self.category_labels, state="readonly", width=28
        ).pack(side="left", padx=2)
        ttk.Button(controls, text="Set category", command=self._set_category).pack(side="left", padx=2)
        ttk.Button(controls, text="Add", command=self._add).pack(side="left", padx=2)
        ttk.Button(controls, text="Link", command=self._link).pack(side="left", padx=2)
        ttk.Button(controls, text="Leave out", command=self._leave_out).pack(side="left", padx=2)
        ttk.Button(controls, text="Link all", command=self._link_everything).pack(side="left", padx=2)
        ttk.Button(controls, text="Force re-add", command=self._force).pack(side="left", padx=2)
        self.candidate = tk.StringVar()
        self.candidate_combo = ttk.Combobox(controls, textvariable=self.candidate, state="readonly", width=30)
        self.candidate_combo.pack(side="left", padx=4)
        bottom = ttk.Frame(self.window, padding=8)
        bottom.grid(row=2, column=0, columnspan=3, sticky="ew")
        if preview.issues:
            ttk.Checkbutton(
                bottom,
                text=f"Leave out {len(preview.issues)} unreadable rows",
                variable=self.leave_unreadable,
            ).pack(side="left")
        self.import_button = ttk.Button(bottom, text="Import now", command=self.commit, state="disabled")
        self.import_button.pack(side="right", padx=4)
        ttk.Button(bottom, text="Cancel", command=self.close).pack(side="right")
        self.window.bind_all("<Escape>", lambda _event: self.close())
        self.window.bind_all("<Control-Return>", lambda _event: self.commit())
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.window.after(0, self._insert_batch)

    def _insert_batch(self) -> None:
        if not self.window.winfo_exists():
            return
        # Format only this batch so a large statement yields to Tk before all
        # currency strings and category labels have been computed.
        rows = self.preview.rows
        total = len(rows) + len(self.preview.issues)
        end = min(self._render_position + 25, total)
        deadline = time.perf_counter() + 0.004
        for index in range(self._render_position, end):
            if index < len(rows):
                row = rows[index]
                self.tree.insert("", "end", iid=str(row.line), values=self._values(row))
            else:
                issue_index = index - len(rows)
                issue = self.preview.issues[issue_index]
                reason = f"Column {issue.column}: {issue.reason}"
                values = (issue.line, "", reason, "", "Unreadable", "Leave out", "")
                self.tree.insert("", "end", iid=f"error-{issue_index}", values=values)
            self._render_position = index + 1
            if time.perf_counter() >= deadline:
                break
        if self._render_position < total:
            self.window.after(1, self._insert_batch)
        else:
            self.import_button.configure(state="normal")

    def _values(self, row: ImportPreviewRow) -> tuple[object, ...]:
        choice = "Add" if row.status == "NEW" else "Already imported" if row.status == "ALREADY_IMPORTED" else "Choose"
        if row.line in self.force_lines:
            choice = "Force re-add"
        elif row.line in self.decisions:
            choice = self.decisions[row.line].choice.replace("_", " ").title()
        elif self.link_all and row.status in ("REFERENCE_CHANGED", "POSSIBLE_MATCH"):
            choice = "Link all"
        category = self._category_names.get(self.categories.get(row.line, -1), "Default")
        return (
            row.line,
            row.display_date,
            row.bank_text,
            format_amount(row.amount, self.decimals),
            row.status.replace("_", " ").title(),
            choice,
            category,
        )

    def _selected_lines(self) -> list[int]:
        return [int(item) for item in self.tree.selection() if item.isdigit()]

    def _refresh(self, lines: list[int]) -> None:
        for line in lines:
            if self.tree.exists(str(line)):
                self.tree.item(str(line), values=self._values(self.rows[line]))

    def _set_category(self) -> None:
        lines = self._selected_lines()
        if self.category.get() not in self.category_ids:
            return
        for line in lines:
            self.categories[line] = self.category_ids[self.category.get()]
        self._refresh(lines)

    def _add(self) -> None:
        lines = self._selected_lines()
        for line in lines:
            self.decisions[line] = ImportDecision("ADD")
            self.force_lines.discard(line)
        self._refresh(lines)

    def _link(self) -> None:
        lines = self._selected_lines()
        candidates = self._candidate_map()
        if self.candidate.get() not in candidates:
            messagebox.showerror("Import", "Choose an offered entry to link", parent=self.window)
            return
        for line in lines:
            self.decisions[line] = ImportDecision("LINK", candidates[self.candidate.get()])
        self._refresh(lines)

    def _leave_out(self) -> None:
        lines = self._selected_lines()
        for line in lines:
            self.decisions[line] = ImportDecision("LEFT_OUT")
            self.force_lines.discard(line)
        self._refresh(lines)

    def _link_everything(self) -> None:
        self.link_all = True
        self._refresh(
            [line for line, row in self.rows.items() if row.status in ("REFERENCE_CHANGED", "POSSIBLE_MATCH")]
        )

    def _force(self) -> None:
        lines = [line for line in self._selected_lines() if self.rows[line].status == "ALREADY_IMPORTED"]
        self.force_lines.update(lines)
        for line in lines:
            self.decisions.pop(line, None)
        self._refresh(lines)

    def _candidate_map(self) -> dict[str, int]:
        lines = self._selected_lines()
        if len(lines) != 1:
            return {}
        return {
            f"#{candidate.transaction_id}: {candidate.on_date} {candidate.payee}": candidate.transaction_id
            for candidate in self.rows[lines[0]].candidates
        }

    def _selection_changed(self) -> None:
        candidates = self._candidate_map()
        self.candidate_combo.configure(values=list(candidates))
        self.candidate.set(next(iter(candidates), ""))

    def commit(self) -> None:
        if str(self.import_button.cget("state")) == "disabled":
            return
        self.import_button.configure(state="disabled")
        self.commit_callback(
            ImportRequest(
                decisions=dict(self.decisions),
                categories=dict(self.categories),
                force_lines=set(self.force_lines),
                leave_unreadable=self.leave_unreadable.get(),
                link_all=self.link_all,
            )
        )

    def failed(self) -> None:
        if self.window.winfo_exists():
            self.import_button.configure(state="normal")

    def close(self) -> None:
        if not self.window.winfo_exists():
            return
        self.window.unbind_all("<Escape>")
        self.window.unbind_all("<Control-Return>")
        self.window.grab_release()
        self.window.destroy()
        self.closed_callback()
