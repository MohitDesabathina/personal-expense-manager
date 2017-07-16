"""Tk user interface. Widgets are touched only on the main thread."""

from __future__ import annotations

import base64
import gc
import queue
import tkinter as tk
from datetime import date
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk

from pem.backup import SAFETY_NAME, BackupDocument, BackupSnapshot, RestoreReceipt
from pem.backup_dialog import BackupPasswordDialog, RestorePasswordDialog
from pem.backup_worker import BackupFileWorker
from pem.budgets import BudgetView
from pem.charts import balance_chart, prepare_agg
from pem.db import DamagedLedgerError
from pem.domain import format_amount, parse_amount
from pem.entry_dialog import EntryDialog
from pem.file_process import FileOperationTimeout
from pem.file_worker import CsvFileWorker
from pem.import_dialog import ImportDialog, ImportProfileDialog
from pem.importing import CsvDocument, CsvProfile, ImportPreview, ImportReceipt, ImportRequest
from pem.planning_dialogs import BudgetDialog, RecurringRuleDialog
from pem.recurring import DuePage, PostReceipt, RecurringRuleInput, RecurringRuleRow, RuleReceipt
from pem.report_worker import ReportFileWorker
from pem.reporting import MonthlyReport, month_words
from pem.service import AccountRow, EntryDetails, EntryReceipt, EntrySplit, RegisterPage, RegisterRow, StatementCheck
from pem.theme import apply_theme, system_theme
from pem.worker import LedgerWorker


class _StatusVariable(tk.StringVar):
    """Keep transient feedback from pushing actions out of small, scaled windows."""

    def set(self, value: object) -> None:
        text = str(value)
        super().set(text if len(text) <= 240 else text[:237] + "...")


class ExpenseManager:
    def __init__(self, root: tk.Tk, worker: LedgerWorker, sample: bool = False, smoke: bool = False) -> None:
        self.root = root
        self.worker = worker
        self.sample = sample
        self.smoke = smoke
        self.decimals = 2
        self.accounts: list[AccountRow] = []
        self.register_rows: list[RegisterRow] = []
        self._account_by_label: dict[str, int] = {}
        self._ready = False
        self._closed = False
        self._agg_ready = False
        self._entry_write_pending = False
        self._import_pending = False
        self._budget_pending = False
        self._recurring_pending = False
        self._report_pending = False
        self._report_export_pending = False
        self._backup_pending = False
        self._restore_pending = False
        self.backup_dialog: BackupPasswordDialog | None = None
        self.restore_dialog: RestorePasswordDialog | None = None
        self.current_report: MonthlyReport | None = None
        self.report_chart_images: list[tk.PhotoImage] = []
        self.budget_rows: list[BudgetView] = []
        self.recurring_rules: list[RecurringRuleRow] = []
        self.due_page = DuePage([], 0, False)
        self.budget_dialog: BudgetDialog | None = None
        self.recurring_dialog: RecurringRuleDialog | None = None
        self.import_dialog: ImportDialog | None = None
        self.import_profile_dialog: ImportProfileDialog | None = None
        self._chart_image: tk.PhotoImage | None = None
        self.status = _StatusVariable(value="Opening ledger…")
        self.account_name = tk.StringVar()
        self.account_kind = tk.StringVar(value="ASSET")
        self.from_account = tk.StringVar()
        self.to_account = tk.StringVar()
        self.register_account = tk.StringVar()
        self.payee = tk.StringVar()
        self.entry_date = tk.StringVar(value=date.today().isoformat())
        self.amount = tk.StringVar()
        self.note = tk.StringVar()
        self.budget_month = tk.StringVar(value=date.today().strftime("%Y-%m"))
        self.recurring_notice = tk.StringVar(value="Loading due entries…")
        self.report_month = tk.StringVar(value=date.today().strftime("%Y-%m"))
        self.report_summary = tk.StringVar(value="Choose a month and generate its report.")
        self.current_page = 1
        self.theme_name = system_theme()
        self._configure_window()
        self._build_menu()
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        # Retired Tk objects from a previous window must finalize on this
        # thread before a new ledger thread starts allocating Python objects.
        gc.collect()
        self.worker.start()
        try:
            self._load_accounts()
            prepare_agg()
        except BaseException:
            self.worker.close()
            raise
        self.file_worker = CsvFileWorker(worker.path)
        self.file_worker.start()
        self.report_file_worker = ReportFileWorker(worker.path)
        self.backup_file_worker = BackupFileWorker(worker.path)
        self.root.after_idle(self._poll)
        if smoke:
            self.root.after(50, self._finish_smoke)

    def _configure_window(self) -> None:
        self.root.title("Personal Expense Manager" + (" — sample data" if self.sample else ""))
        scale = self.root.tk.call("tk", "scaling")
        self.root.geometry(f"{int(900 * scale)}x{int(700 * scale)}")
        self.root.minsize(min(int(700 * scale), 1280), min(int(520 * scale), 720))
        style = ttk.Style(self.root)
        self.style = style
        self.scaling = scale
        apply_theme(self.root, style, self.theme_name, self.scaling)
        style.configure("Heading.TLabel", font=("TkDefaultFont", 12, "bold"))
        style.configure("Status.TLabel", padding=int(8 * scale))
        self.root.bind("<Control-q>", lambda _event: self.close())
        self.root.bind("<Control-d>", lambda _event: self._toggle_theme())
        self.root.bind("<Control-Return>", lambda _event: self._add_entry())
        self.root.bind("<Control-b>", lambda _event: self._new_backup())
        self.root.bind("<Control-r>", lambda _event: self._new_restore())
        self.root.bind("<Control-i>", lambda _event: self._new_import())

    def _build_menu(self) -> None:
        menu = tk.Menu(self.root)
        file_menu = tk.Menu(menu, tearoff=False)
        self.file_menu = file_menu
        file_menu.add_command(label="Back up ledger…", accelerator="Ctrl+B", underline=0, command=self._new_backup)
        file_menu.add_command(label="Restore ledger…", accelerator="Ctrl+R", underline=0, command=self._new_restore)
        file_menu.add_command(label="Delete safety copy", underline=0, command=self._delete_safety_copy)
        file_menu.add_separator()
        file_menu.add_command(label="Import CSV…", accelerator="Ctrl+I", underline=0, command=self._new_import)
        file_menu.add_command(label="Exit", accelerator="Ctrl+Q", underline=1, command=self.close)
        menu.add_cascade(label="File", menu=file_menu, underline=0)
        view_menu = tk.Menu(menu, tearoff=False)
        view_menu.add_command(label="Switch light/dark", accelerator="Ctrl+D", underline=0, command=self._toggle_theme)
        menu.add_cascade(label="View", menu=view_menu, underline=0)
        self.root.configure(menu=menu)

    def _toggle_theme(self) -> None:
        self.theme_name = "dark" if self.theme_name == "light" else "light"
        apply_theme(self.root, self.style, self.theme_name, self.scaling)

    def _visible_rows(self, rows: int) -> int:
        return max(3, int(rows / self.scaling))

    def _build(self) -> None:
        if self.sample:
            ttk.Label(self.root, text="SAMPLE DATA — changes stay in sample.db", style="Status.TLabel").pack(fill="x")
        notebook = ttk.Notebook(self.root)
        notebook.pack(fill="both", expand=True, padx=8, pady=8)
        accounts_page = ttk.Frame(notebook, padding=12)
        register_page = ttk.Frame(notebook, padding=12)
        budget_page = ttk.Frame(notebook, padding=12)
        recurring_page = ttk.Frame(notebook, padding=12)
        import_page = ttk.Frame(notebook, padding=12)
        report_page = ttk.Frame(notebook, padding=12)
        notebook.add(accounts_page, text="Accounts")
        notebook.add(register_page, text="Register")
        notebook.add(budget_page, text="Budget")
        notebook.add(recurring_page, text="Recurring")
        notebook.add(import_page, text="Import")
        notebook.add(report_page, text="Report")
        self._build_accounts(accounts_page)
        self._build_register(register_page)
        self._build_budget(budget_page)
        self._build_recurring(recurring_page)
        self._build_import(import_page)
        self._build_report(report_page)
        ttk.Label(self.root, textvariable=self.status, style="Status.TLabel", wraplength=850).pack(
            fill="x", side="bottom"
        )

    def _build_accounts(self, parent: ttk.Frame) -> None:
        form = ttk.LabelFrame(parent, text="Add an account or category", padding=10)
        form.pack(fill="x")
        ttk.Label(form, text="Name").grid(row=0, column=0, sticky="w")
        name_entry = ttk.Entry(form, textvariable=self.account_name, width=36)
        name_entry.grid(row=0, column=1, padx=6, sticky="ew")
        ttk.Label(form, text="Type").grid(row=0, column=2, sticky="w")
        ttk.Combobox(
            form,
            textvariable=self.account_kind,
            values=("ASSET", "LIABILITY", "INCOME", "EXPENSE", "EQUITY"),
            state="readonly",
            width=12,
        ).grid(row=0, column=3, padx=6)
        self.add_account_button = ttk.Button(form, text="Add account", command=self._add_account)
        self.add_account_button.grid(row=0, column=4, padx=6)
        name_entry.bind("<Return>", lambda _event: self._add_account())
        viewport = ttk.Frame(parent)
        viewport.pack(fill="both", expand=True, pady=12)
        viewport.pack_propagate(False)
        self.accounts_tree = ttk.Treeview(
            viewport, columns=("name", "kind", "origin"), show="headings", height=self._visible_rows(10)
        )
        for column, heading, width in (("name", "Name", 360), ("kind", "Type", 140), ("origin", "Origin", 120)):
            self.accounts_tree.heading(column, text=heading)
            self.accounts_tree.column(column, width=width, anchor="w")
        scrollbar = ttk.Scrollbar(viewport, orient="vertical", command=self.accounts_tree.yview)
        scrollbar.pack(side="right", fill="y")
        self.accounts_tree.configure(yscrollcommand=scrollbar.set)
        self.accounts_tree.pack(fill="x")

        def fit_rows(event: tk.Event[tk.Misc]) -> None:
            tree = self.accounts_tree
            row_height = int(self.style.lookup("Treeview", "rowheight"))
            chrome = tree.winfo_reqheight() - int(tree.cget("height")) * row_height
            tree.configure(height=max(1, (event.height - chrome) // row_height))

        viewport.bind("<Configure>", fit_rows)
        actions = ttk.Frame(parent)
        actions.pack(fill="x")
        self.rename_button = ttk.Button(actions, text="Rename", command=self._rename_account)
        self.archive_button = ttk.Button(actions, text="Archive / restore", command=self._archive_account)
        self.delete_account_button = ttk.Button(actions, text="Delete", command=self._delete_account)
        for button in (self.rename_button, self.archive_button, self.delete_account_button):
            button.pack(side="left", padx=(0, 6))

    def _build_register(self, parent: ttk.Frame) -> None:
        form = ttk.LabelFrame(parent, text="Add an entry", padding=10)
        form.pack(fill="x")
        labels = (
            ("From account", self.from_account, 0, 0),
            ("To account / category", self.to_account, 0, 2),
            ("Payee", self.payee, 1, 0),
            ("Date (YYYY-MM-DD)", self.entry_date, 1, 2),
            ("Amount", self.amount, 2, 0),
            ("Note", self.note, 2, 2),
        )
        for text, variable, row, grid_column in labels:
            ttk.Label(form, text=text).grid(row=row, column=grid_column, sticky="w", pady=3)
            if variable in (self.from_account, self.to_account):
                widget: tk.Widget = ttk.Combobox(form, textvariable=variable, state="readonly", width=30)
            else:
                widget = ttk.Entry(form, textvariable=variable, width=32)
            widget.grid(row=row, column=grid_column + 1, padx=(6, 18), pady=3, sticky="ew")
        self.add_entry_button = ttk.Button(form, text="Save two-split entry", command=self._add_entry)
        self.add_entry_button.grid(row=3, column=3, sticky="e", pady=6)
        self.general_entry_button = ttk.Button(form, text="General split entry", command=self._new_general_entry)
        self.general_entry_button.grid(row=3, column=1, sticky="w", pady=6)
        self.statement_button = ttk.Button(form, text="Check statement…", command=self._statement)
        self.statement_button.grid(row=3, column=2, sticky="w", pady=6)
        selector = ttk.Frame(parent)
        selector.pack(fill="x", pady=(8, 2))
        ttk.Label(selector, text="Register for").pack(side="left")
        self.register_combo = ttk.Combobox(selector, textvariable=self.register_account, state="readonly", width=34)
        self.register_combo.pack(side="left", padx=8)
        self.register_combo.bind("<<ComboboxSelected>>", lambda _event: self._register_account_changed())
        ttk.Button(selector, text="Previous", command=lambda: self._change_page(-1)).pack(side="left", padx=4)
        ttk.Button(selector, text="Next", command=lambda: self._change_page(1)).pack(side="left")
        self.page_label = ttk.Label(selector, text="Page 1 of 1")
        self.page_label.pack(side="left", padx=8)
        self.edit_entry_button = ttk.Button(selector, text="Edit", command=self._edit_entry)
        self.edit_entry_button.pack(side="right", padx=4)
        self.delete_entry_button = ttk.Button(selector, text="Delete", command=self._delete_entry)
        self.delete_entry_button.pack(side="right")
        columns = ("id", "date", "payee", "category", "amount", "balance", "origin")
        self.register_tree = ttk.Treeview(parent, columns=columns, show="headings", height=self._visible_rows(10))
        headings = ("#", "Date", "Payee", "Other account", "Amount", "Running balance", "Origin")
        widths = (60, 95, 180, 160, 105, 120, 80)
        for column, heading, width in zip(columns, headings, widths, strict=True):
            self.register_tree.heading(column, text=heading)
            self.register_tree.column(column, width=width, anchor="e" if column in ("amount", "balance") else "w")
        self.register_tree.pack(fill="both", expand=True, pady=6)
        self.register_tree.bind("<F2>", lambda _event: self._edit_entry())
        self.register_tree.bind("<Delete>", lambda _event: self._delete_entry())
        self.chart_label = ttk.Label(parent)
        self.chart_label.pack(fill="x")

    def _build_budget(self, parent: ttk.Frame) -> None:
        selector = ttk.LabelFrame(parent, text="Monthly category budgets", padding=10)
        selector.pack(fill="x")
        ttk.Label(selector, text="Month (YYYY-MM)").pack(side="left")
        month_entry = ttk.Entry(selector, textvariable=self.budget_month, width=12)
        month_entry.pack(side="left", padx=8)
        month_entry.bind("<Return>", lambda _event: self._load_budget())
        self.budget_refresh_button = ttk.Button(selector, text="Refresh", command=self._load_budget)
        self.budget_refresh_button.pack(side="left")
        self.set_budget_button = ttk.Button(selector, text="Set selected budget…", command=self._set_budget)
        self.set_budget_button.pack(side="right")
        columns = ("category", "month", "budget", "spent", "carry", "available", "next")
        self.budget_tree = ttk.Treeview(parent, columns=columns, show="headings", height=self._visible_rows(18))
        headings = ("Category", "Month", "Budget", "Spent", "Carry in", "Available", "Next carry")
        widths = (210, 90, 100, 100, 100, 100, 100)
        for column, heading, width in zip(columns, headings, widths, strict=True):
            self.budget_tree.heading(column, text=heading)
            self.budget_tree.column(column, width=width, anchor="w" if column in ("category", "month") else "e")
        self.budget_tree.pack(fill="both", expand=True, pady=10)
        ttk.Label(
            parent,
            text=(
                "An unbudgeted month shows dashes and resets carry. A zero budget is a real budget. "
                "Select a category to set this month only or from this month on."
            ),
            wraplength=800,
        ).pack(fill="x")

    def _build_recurring(self, parent: ttk.Frame) -> None:
        rules_frame = ttk.LabelFrame(parent, text="Recurring rules", padding=8)
        rules_frame.pack(fill="both", expand=True)
        rule_columns = ("name", "schedule", "anchor", "until", "payee", "status")
        self.recurring_tree = ttk.Treeview(
            rules_frame, columns=rule_columns, show="headings", height=self._visible_rows(7)
        )
        for column, heading, width in zip(
            rule_columns,
            ("Name", "Schedule", "Anchor", "Until", "Payee", "Status"),
            (150, 150, 100, 100, 170, 80),
            strict=True,
        ):
            self.recurring_tree.heading(column, text=heading)
            self.recurring_tree.column(column, width=width, anchor="w")
        self.recurring_tree.pack(fill="both", expand=True)
        rule_actions = ttk.Frame(rules_frame)
        rule_actions.pack(fill="x", pady=(6, 0))
        self.add_rule_button = ttk.Button(rule_actions, text="Add rule…", command=self._add_rule)
        self.edit_rule_button = ttk.Button(rule_actions, text="Edit amounts…", command=self._edit_rule_amounts)
        self.schedule_rule_button = ttk.Button(
            rule_actions, text="Change schedule…", command=self._change_rule_schedule
        )
        self.end_rule_button = ttk.Button(rule_actions, text="End rule", command=self._end_rule)
        self.recurring_refresh_button = ttk.Button(rule_actions, text="Refresh", command=self._load_recurring)
        for button in (
            self.add_rule_button,
            self.edit_rule_button,
            self.schedule_rule_button,
            self.end_rule_button,
            self.recurring_refresh_button,
        ):
            button.pack(side="left", padx=(0, 5))
        due_frame = ttk.LabelFrame(parent, text="Due entries — nothing posts automatically", padding=8)
        due_frame.pack(fill="both", expand=True, pady=(10, 0))
        due_columns = ("name", "due", "payee", "amount")
        self.due_tree = ttk.Treeview(
            due_frame,
            columns=due_columns,
            show="headings",
            height=self._visible_rows(8),
            selectmode="extended",
        )
        for column, heading, width in zip(
            due_columns, ("Rule name", "Due date", "Payee", "Amount"), (180, 110, 250, 120), strict=True
        ):
            self.due_tree.heading(column, text=heading)
            self.due_tree.column(column, width=width, anchor="e" if column == "amount" else "w")
        self.due_tree.pack(fill="both", expand=True)
        ttk.Label(due_frame, textvariable=self.recurring_notice, wraplength=780).pack(fill="x", pady=4)
        due_actions = ttk.Frame(due_frame)
        due_actions.pack(fill="x")
        self.post_due_button = ttk.Button(due_actions, text="Post selected", command=self._post_due)
        self.skip_due_button = ttk.Button(due_actions, text="Skip selected", command=self._skip_due)
        self.post_due_button.pack(side="left", padx=(0, 5))
        self.skip_due_button.pack(side="left")
        self._recurring_buttons = (
            self.add_rule_button,
            self.edit_rule_button,
            self.schedule_rule_button,
            self.end_rule_button,
            self.post_due_button,
            self.skip_due_button,
        )

    def _load_budget(self) -> None:
        if self._ready:
            self._queue_budget()

    def _queue_budget(self) -> None:
        self.worker.submit(
            "month_rows", self.budget_month.get(), on_success=self._budget_loaded, on_error=self._show_error
        )

    def _budget_loaded(self, rows: list[BudgetView]) -> None:
        self.budget_rows = rows
        for item in self.budget_tree.get_children():
            self.budget_tree.delete(item)

        def display(value: int | None) -> str:
            return "—" if value is None else format_amount(value, self.decimals)

        for row in rows:
            self.budget_tree.insert(
                "",
                "end",
                iid=str(row.category_id),
                values=(
                    row.category_name,
                    row.month,
                    display(row.amount),
                    format_amount(row.spent, self.decimals),
                    display(row.carry),
                    display(row.available),
                    display(row.next_carry),
                ),
            )
        if not rows:
            self.status.set("Add an expense category on Accounts, then set its budget here.")

    def _set_budget(self) -> None:
        if self._budget_pending:
            return
        selected = self.budget_tree.selection()
        if not selected:
            self._show_error(ValueError("Select a budget category first"))
            return
        category_id = int(selected[0])
        row = next(row for row in self.budget_rows if row.category_id == category_id)
        category = next(account for account in self.accounts if account.id == category_id)
        self.budget_dialog = BudgetDialog(
            self.root,
            category,
            row.month,
            self.decimals,
            lambda amount, mode, scope: self._save_budget(category_id, row.month, amount, mode, scope),
            row.amount,
            row.rollover,
        )

    def _save_budget(self, category_id: int, month: str, amount: int | None, mode: str | None, scope: str) -> None:
        self.budget_dialog = None
        self._set_budget_pending(True)
        self.worker.submit(
            "set_budget",
            category_id,
            month,
            amount,
            mode,
            scope,
            on_success=self._budget_feedback,
            on_error=self._budget_failed,
        )

    def _set_budget_pending(self, pending: bool) -> None:
        self._budget_pending = pending
        self.set_budget_button.configure(state="disabled" if pending else "normal")

    def _budget_feedback(self, message: str) -> None:
        self._set_budget_pending(False)
        self.status.set(message)
        messagebox.showinfo("Budget", message, parent=self.root)
        self._load_budget()

    def _budget_failed(self, error: Exception) -> None:
        self._set_budget_pending(False)
        self._show_error(error)

    def _load_recurring(self) -> None:
        if self._ready:
            self._queue_recurring()

    def _queue_recurring(self) -> None:
        self.worker.submit("list_rules", on_success=self._rules_loaded, on_error=self._show_error)
        self.worker.submit("due", on_success=self._due_loaded, on_error=self._show_error)

    def _rules_loaded(self, rules: list[RecurringRuleRow]) -> None:
        self.recurring_rules = rules
        for item in self.recurring_tree.get_children():
            self.recurring_tree.delete(item)
        for rule in rules:
            schedule = f"Every {rule.every} {rule.unit.lower()}" + ("s" if rule.every != 1 else "")
            if rule.month_end:
                schedule += ", month end"
            self.recurring_tree.insert(
                "",
                "end",
                iid=str(rule.id),
                values=(
                    rule.name,
                    schedule,
                    rule.anchor,
                    rule.until or "No end",
                    rule.payee,
                    "Ended" if rule.ended else "Active",
                ),
            )

    def _due_loaded(self, page: DuePage) -> None:
        self.due_page = page
        for item in self.due_tree.get_children():
            self.due_tree.delete(item)
        for occurrence in page.items:
            self.due_tree.insert(
                "",
                "end",
                iid=f"{occurrence.rule_id}:{occurrence.k}",
                values=(
                    occurrence.name,
                    occurrence.due_on,
                    occurrence.payee,
                    format_amount(occurrence.amount, self.decimals),
                ),
            )
        if page.has_more:
            self.recurring_notice.set(
                f"Showing the first 500 of {page.total} due entries. Post or skip these, then refresh for more."
            )
        elif page.items:
            self.recurring_notice.set(f"{page.total} due. Select one or more entries to post or skip.")
        else:
            self.recurring_notice.set("No recurring entries are due. Add a rule above or refresh later.")

    def _selected_rule(self) -> RecurringRuleRow | None:
        selected = self.recurring_tree.selection()
        if not selected:
            self._show_error(ValueError("Select a recurring rule first"))
            return None
        return next(rule for rule in self.recurring_rules if rule.id == int(selected[0]))

    def _active_accounts(self) -> list[AccountRow] | None:
        accounts = [account for account in self.accounts if not account.archived]
        if len(accounts) < 2:
            self._show_error(ValueError("Add two active accounts or categories first"))
            return None
        return accounts

    def _add_rule(self) -> None:
        if self._recurring_pending:
            return
        accounts = self._active_accounts()
        if accounts is not None:
            self.recurring_dialog = RecurringRuleDialog(self.root, accounts, self.decimals, self._save_new_rule)

    def _save_new_rule(self, rule: RecurringRuleInput) -> None:
        self.recurring_dialog = None
        self._set_recurring_pending(True)
        self.worker.submit("add_rule", rule, on_success=self._recurring_rule_receipt, on_error=self._recurring_failed)

    def _edit_rule_amounts(self) -> None:
        if self._recurring_pending:
            return
        rule = self._selected_rule()
        if rule is None:
            return
        if rule.ended:
            self._show_error(ValueError("This recurring rule has ended"))
            return
        self.worker.submit(
            "rule_details",
            rule.id,
            on_success=lambda details: self._open_amount_editor(rule, details),
            on_error=self._show_error,
        )

    def _open_amount_editor(self, rule: RecurringRuleRow, details: RecurringRuleInput) -> None:
        accounts = self._active_accounts()
        if accounts is None:
            return
        self.recurring_dialog = RecurringRuleDialog(
            self.root,
            accounts,
            self.decimals,
            lambda changed: self._save_rule_amounts(rule.id, changed),
            details,
            schedule_editable=False,
        )

    def _save_rule_amounts(self, rule_id: int, changed: RecurringRuleInput) -> None:
        self.recurring_dialog = None
        self._set_recurring_pending(True)
        self.worker.submit(
            "update_amounts",
            rule_id,
            changed.payee,
            changed.note,
            changed.splits,
            on_success=self._recurring_feedback,
            on_error=self._recurring_failed,
        )

    def _change_rule_schedule(self) -> None:
        if self._recurring_pending:
            return
        rule = self._selected_rule()
        if rule is None:
            return
        if rule.ended:
            self._show_error(ValueError("This recurring rule has already ended"))
            return
        self.worker.submit(
            "rule_details",
            rule.id,
            on_success=lambda details: self._open_schedule_editor(rule, details),
            on_error=self._show_error,
        )

    def _open_schedule_editor(self, rule: RecurringRuleRow, details: RecurringRuleInput) -> None:
        accounts = self._active_accounts()
        if accounts is None:
            return
        self.recurring_dialog = RecurringRuleDialog(
            self.root,
            accounts,
            self.decimals,
            lambda changed: self._save_rule_schedule(rule.id, changed),
            details,
        )

    def _save_rule_schedule(self, rule_id: int, changed: RecurringRuleInput) -> None:
        self.recurring_dialog = None
        self._set_recurring_pending(True)
        self.worker.submit(
            "change_schedule",
            rule_id,
            changed,
            on_success=self._recurring_rule_receipt,
            on_error=self._recurring_failed,
        )

    def _end_rule(self) -> None:
        if self._recurring_pending:
            return
        rule = self._selected_rule()
        if rule is None:
            return
        if not messagebox.askyesno("End recurring rule", f"End {rule.name}?", parent=self.root):
            return
        self._set_recurring_pending(True)
        self.worker.submit("end_rule", rule.id, on_success=self._recurring_feedback, on_error=self._recurring_failed)

    def _selected_due(self) -> list[tuple[int, int]]:
        return [(int(item.split(":", 1)[0]), int(item.split(":", 1)[1])) for item in self.due_tree.selection()]

    def _post_due(self) -> None:
        if self._recurring_pending:
            return
        items = self._selected_due()
        if not items:
            self._show_error(ValueError("Select one or more due entries first"))
            return
        self._set_recurring_pending(True)
        self.worker.submit("post_due", items, on_success=self._posted_due, on_error=self._recurring_failed)

    def _skip_due(self) -> None:
        if self._recurring_pending:
            return
        items = self._selected_due()
        if not items:
            self._show_error(ValueError("Select one or more due entries first"))
            return
        self._set_recurring_pending(True)
        self.worker.submit("skip_due", items, on_success=self._recurring_feedback, on_error=self._recurring_failed)

    def _set_recurring_pending(self, pending: bool) -> None:
        self._recurring_pending = pending
        state = "disabled" if pending else "normal"
        for button in self._recurring_buttons:
            button.configure(state=state)

    def _recurring_rule_receipt(self, receipt: RuleReceipt) -> None:
        self._recurring_feedback(receipt.message)

    def _posted_due(self, receipt: PostReceipt) -> None:
        self._recurring_feedback(receipt.message)
        self._load_register()

    def _recurring_feedback(self, message: str) -> None:
        self._set_recurring_pending(False)
        self.status.set(message)
        messagebox.showinfo("Recurring", message, parent=self.root)
        self._load_recurring()
        self._load_budget()

    def _recurring_failed(self, error: Exception) -> None:
        self._set_recurring_pending(False)
        self._show_error(error)

    def _set_backup_menu_pending(self) -> None:
        state = "disabled" if self._backup_pending or self._restore_pending else "normal"
        for label in ("Back up ledger…", "Restore ledger…", "Delete safety copy", "Import CSV…"):
            self.file_menu.entryconfigure(label, state=state)

    def _set_backup_pending(self, pending: bool) -> None:
        self._backup_pending = pending
        self._set_backup_menu_pending()

    def _set_restore_pending(self, pending: bool) -> None:
        self._restore_pending = pending
        self._set_backup_menu_pending()
        state = "disabled" if pending else "normal"
        buttons = (
            self.add_account_button,
            self.rename_button,
            self.archive_button,
            self.delete_account_button,
            self.add_entry_button,
            self.general_entry_button,
            self.edit_entry_button,
            self.delete_entry_button,
            self.statement_button,
            self.set_budget_button,
            self.import_button,
            self.generate_report_button,
            *self._recurring_buttons,
        )
        for button in buttons:
            button.configure(state=state)
        self.save_report_button.configure(
            state="disabled" if pending or self.current_report is None else "normal"
        )

    def _new_backup(self) -> None:
        if not self._ready or self._backup_pending or self._restore_pending:
            return
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Back up ledger — encrypted .pemb",
            defaultextension=".pemb",
            initialfile="ledger-backup.pemb",
            filetypes=(("Encrypted Personal Expense Manager backups", "*.pemb"), ("All files", "*.*")),
        )
        if selected:
            self.backup_dialog = BackupPasswordDialog(
                self.root,
                lambda password: self._start_backup(Path(selected), password),
                self._backup_dialog_closed,
            )

    def _backup_dialog_closed(self) -> None:
        self.backup_dialog = None

    def _start_backup(self, path: Path, password: str) -> None:
        self.backup_dialog = None
        self._set_backup_pending(True)
        self.status.set("Preparing encrypted backup…")
        self.worker.submit(
            "backup_snapshot",
            on_success=lambda snapshot: self._backup_snapshot_ready(path, password, snapshot),
            on_error=self._backup_failed,
        )

    def _backup_snapshot_ready(self, path: Path, password: str, snapshot: BackupSnapshot) -> None:
        self.status.set("Encrypting and checking backup…")
        self.backup_file_worker.start()
        self.backup_file_worker.submit_backup(
            path,
            snapshot,
            password,
            on_success=lambda entries: self._backup_saved(path, entries),
            on_error=self._backup_failed,
        )

    def _backup_saved(self, path: Path, entries: int) -> None:
        self._set_backup_pending(False)
        message = f"Backup checked and saved: {path.name}, {entries} entries"
        self.status.set(message)
        messagebox.showinfo("Backup saved", message, parent=self.root)

    def _backup_failed(self, error: Exception) -> None:
        self._set_backup_pending(False)
        self._show_error(error)

    def _offer_damaged_recovery(self) -> bool:
        self._set_restore_pending(True)
        choice = messagebox.askyesno(
            "Damaged ledger",
            "The ledger is damaged and was not changed. Restore an encrypted backup into a new file?",
            parent=self.root,
        )
        if not choice:
            self.close()
            return False
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Choose an encrypted backup for recovery",
            filetypes=(("Encrypted Personal Expense Manager backups", "*.pemb"), ("All files", "*.*")),
        )
        if not selected:
            self.close()
            return False
        self.restore_dialog = RestorePasswordDialog(
            self.root,
            lambda password: self._start_damaged_recovery(Path(selected), password),
            self.close,
        )
        return True

    def _start_damaged_recovery(self, path: Path, password: str) -> None:
        self.restore_dialog = None
        self.status.set("Decrypting and checking backup; the damaged ledger is unchanged…")
        self.backup_file_worker.start()
        self.backup_file_worker.submit_read(
            path,
            password,
            on_success=lambda document: self._damaged_backup_ready(path, document),
            on_error=self._damaged_recovery_failed,
        )

    def _damaged_backup_ready(self, backup_path: Path, document: BackupDocument) -> None:
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Restore into a new ledger file",
            initialdir=str(self.worker.path.parent),
            initialfile="ledger-recovered.db",
            defaultextension=".db",
            confirmoverwrite=False,
            filetypes=(("Personal Expense Manager ledgers", "*.db"), ("All files", "*.*")),
        )
        if not selected:
            self.close()
            return
        destination = Path(selected)
        if destination.exists():
            self._damaged_recovery_failed(ValueError("Choose a new file that does not already exist"))
            return
        self.worker.close()
        self.worker = LedgerWorker(destination)
        self._ready = False
        self.status.set("Restoring the checked backup into a new ledger…")
        self.worker.start()
        self.worker.submit(
            "restore_backup",
            document,
            on_success=lambda receipt: self._damaged_recovery_restored(backup_path, destination, receipt),
            on_error=self._damaged_recovery_failed,
        )

    def _damaged_recovery_restored(self, backup_path: Path, destination: Path, receipt: RestoreReceipt) -> None:
        self.decimals = receipt.decimals
        self._set_restore_pending(False)
        message = (
            f"Restored {receipt.entries} entries from {backup_path.name} into {destination.name}. "
            "The damaged ledger was not changed."
        )
        self.status.set(message)
        messagebox.showinfo("Ledger recovered", message, parent=self.root)
        self._load_accounts()

    def _damaged_recovery_failed(self, error: Exception) -> None:
        self._set_restore_pending(False)
        self._show_error(error)
        self.close()

    def _new_restore(self) -> None:
        if (
            not self._ready
            or self._backup_pending
            or self._restore_pending
            or self._entry_write_pending
            or self._import_pending
            or self._budget_pending
            or self._recurring_pending
            or self._report_pending
            or self._report_export_pending
        ):
            return
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Restore encrypted backup",
            filetypes=(("Encrypted Personal Expense Manager backups", "*.pemb"), ("All files", "*.*")),
        )
        if selected:
            self.restore_dialog = RestorePasswordDialog(
                self.root,
                lambda password: self._start_restore(Path(selected), password),
                self._restore_dialog_closed,
            )

    def _restore_dialog_closed(self) -> None:
        self.restore_dialog = None

    def _start_restore(self, path: Path, password: str) -> None:
        self.restore_dialog = None
        self._set_restore_pending(True)
        self.status.set("Decrypting and checking backup; the ledger is unchanged…")
        self.backup_file_worker.start()
        self.backup_file_worker.submit_read(
            path,
            password,
            on_success=lambda document: self._restore_document_ready(path, document),
            on_error=self._restore_failed,
        )

    def _restore_document_ready(self, path: Path, document: BackupDocument) -> None:
        self.status.set("Restoring checked backup…")
        self.worker.submit(
            "restore_backup",
            document,
            on_success=lambda receipt: self._restored(path, receipt),
            on_error=self._restore_failed,
        )

    def _restored(self, path: Path, receipt: RestoreReceipt) -> None:
        self.decimals = receipt.decimals
        self.current_report = None
        self.report_chart_images = []
        self.report_spending_chart.configure(image="")
        self.report_history_chart.configure(image="")
        self.report_summary.set("Choose a month and generate its report.")
        for tree in (self.report_category_tree, self.report_account_tree):
            for item in tree.get_children():
                tree.delete(item)
        self._set_restore_pending(False)
        message = (
            f"Restored {receipt.entries} entries from {path.name}. "
            f"Your previous ledger was kept as {receipt.safety_name}"
        )
        self.status.set(message)
        messagebox.showinfo("Ledger restored", message, parent=self.root)
        self._load_accounts()

    def _restore_failed(self, error: Exception) -> None:
        self._set_restore_pending(False)
        self._show_error(error)

    def _delete_safety_copy(self) -> None:
        if self._backup_pending or self._restore_pending:
            return
        safety = self.worker.path.with_name(SAFETY_NAME)
        if not messagebox.askyesno("Delete safety copy", f"Delete {SAFETY_NAME}?", parent=self.root):
            return
        self._set_backup_pending(True)
        self.backup_file_worker.start()
        self.backup_file_worker.submit_delete_safety(
            safety, on_success=self._safety_deleted, on_error=self._backup_failed
        )

    def _safety_deleted(self, message: str) -> None:
        self._set_backup_pending(False)
        self.status.set(message)
        messagebox.showinfo("Safety copy deleted", message, parent=self.root)

    def _build_import(self, parent: ttk.Frame) -> None:
        form = ttk.LabelFrame(parent, text="Import a bank CSV", padding=12)
        form.pack(fill="x")
        ttk.Label(
            form,
            text=(
                "Choose an account and CSV. You will confirm its columns and formats, then preview every row "
                "before anything is saved."
            ),
            wraplength=760,
        ).grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 8))
        ttk.Label(form, text="Account").grid(row=1, column=0, sticky="w")
        ttk.Combobox(form, textvariable=self.register_account, state="readonly", width=36).grid(
            row=1, column=1, sticky="w", padx=8
        )
        self.import_button = ttk.Button(form, text="Choose CSV and preview…", command=self._new_import)
        self.import_button.grid(row=1, column=2, sticky="w")

    def _build_report(self, parent: ttk.Frame) -> None:
        controls = ttk.LabelFrame(parent, text="Monthly report", padding=8)
        controls.pack(fill="x")
        ttk.Label(controls, text="Month (YYYY-MM)").pack(side="left")
        month_entry = ttk.Entry(controls, textvariable=self.report_month, width=12)
        month_entry.pack(side="left", padx=8)
        month_entry.bind("<Return>", lambda _event: self._load_report())
        self.generate_report_button = ttk.Button(controls, text="Generate report", command=self._load_report)
        self.generate_report_button.pack(side="left")
        self.save_report_button = ttk.Button(
            controls, text="Save HTML report…", command=self._save_report, state="disabled"
        )
        self.save_report_button.pack(side="right")
        ttk.Label(parent, textvariable=self.report_summary, wraplength=820).pack(fill="x", pady=8)
        charts = ttk.Frame(parent)
        charts.pack(fill="x")
        self.report_spending_chart = ttk.Label(charts)
        self.report_spending_chart.pack(side="left", fill="both", expand=True)
        self.report_history_chart = ttk.Label(charts)
        self.report_history_chart.pack(side="left", fill="both", expand=True)
        panes = ttk.Panedwindow(parent, orient="vertical")
        panes.pack(fill="both", expand=True, pady=(8, 0))
        category_frame = ttk.LabelFrame(panes, text="Spending by category", padding=5)
        account_frame = ttk.LabelFrame(panes, text="Own account balances", padding=5)
        panes.add(category_frame, weight=3)
        panes.add(account_frame, weight=2)
        category_columns = ("category", "spent", "budget", "carry", "available")
        self.report_category_tree = ttk.Treeview(
            category_frame, columns=category_columns, show="headings", height=self._visible_rows(7)
        )
        for column, heading, width in zip(
            category_columns,
            ("Category", "Spent", "Budget", "Carry in", "Available"),
            (250, 120, 120, 120, 120),
            strict=True,
        ):
            self.report_category_tree.heading(column, text=heading)
            self.report_category_tree.column(column, width=width, anchor="w" if column == "category" else "e")
        self.report_category_tree.pack(fill="both", expand=True)
        account_columns = ("account", "kind", "start", "end")
        self.report_account_tree = ttk.Treeview(
            account_frame, columns=account_columns, show="headings", height=self._visible_rows(5)
        )
        for column, heading, width in zip(
            account_columns, ("Account", "Type", "Start", "End"), (300, 120, 150, 150), strict=True
        ):
            self.report_account_tree.heading(column, text=heading)
            self.report_account_tree.column(column, width=width, anchor="w" if column in ("account", "kind") else "e")
        self.report_account_tree.pack(fill="both", expand=True)

    def _load_report(self) -> None:
        if self._report_pending or self._report_export_pending:
            return
        self._report_pending = True
        self.generate_report_button.configure(state="disabled")
        self.save_report_button.configure(state="disabled")
        self.status.set("Generating monthly report…")
        self.worker.submit(
            "monthly_report", self.report_month.get(), on_success=self._report_loaded, on_error=self._report_failed
        )

    def _report_loaded(self, report: MonthlyReport) -> None:
        self.current_report = report
        self._report_pending = False
        self.generate_report_button.configure(state="normal")
        self.save_report_button.configure(state="normal")
        for tree in (self.report_category_tree, self.report_account_tree):
            for item in tree.get_children():
                tree.delete(item)

        def money(value: int | None) -> str:
            return "—" if value is None else format_amount(value, report.decimals)

        for category_row in report.categories:
            name = category_row.name + (" (archived)" if category_row.archived else "")
            self.report_category_tree.insert(
                "",
                "end",
                iid=str(category_row.category_id),
                values=(
                    name,
                    money(category_row.spent),
                    money(category_row.budget),
                    money(category_row.carry),
                    money(category_row.available),
                ),
            )
        for account_row in report.accounts:
            name = account_row.name + (" (archived)" if account_row.archived else "")
            name += " (system)" if account_row.system else ""
            self.report_account_tree.insert(
                "",
                "end",
                iid=str(account_row.account_id),
                values=(name, account_row.kind, money(account_row.start), money(account_row.end)),
            )
        self.report_chart_images = [
            tk.PhotoImage(data=base64.b64encode(report.spending_chart)),
            tk.PhotoImage(data=base64.b64encode(report.history_chart)),
        ]
        self.report_spending_chart.configure(image=self.report_chart_images[0])
        self.report_history_chart.configure(image=self.report_chart_images[1])
        self.report_summary.set(
            f"{month_words(report.month)} — income {money(report.income)} {report.currency}; "
            f"spending {money(report.spending)}; equity flow {money(report.equity_flow)}; net {money(report.net)}. "
            f"Own(start) {money(report.own_start)}; Own(end) {money(report.own_end)}; "
            f"identity difference {money(report.identity_difference)}."
        )
        self.status.set(f"Report ready for {month_words(report.month)}")

    def _report_failed(self, error: Exception) -> None:
        self._report_pending = False
        self.generate_report_button.configure(state="normal")
        self.save_report_button.configure(state="normal" if self.current_report is not None else "disabled")
        self._show_error(error)

    def _save_report(self) -> None:
        if self.current_report is None or self._report_pending or self._report_export_pending:
            return
        selected = filedialog.asksaveasfilename(
            parent=self.root,
            title="Save report — HTML is not encrypted",
            defaultextension=".html",
            initialfile=f"report-{self.current_report.month}.html",
            filetypes=(("HTML reports", "*.html"), ("All files", "*.*")),
        )
        if not selected:
            return
        self._report_export_pending = True
        self.generate_report_button.configure(state="disabled")
        self.save_report_button.configure(state="disabled")
        self.status.set("Saving unencrypted HTML report…")
        self.report_file_worker.start()
        self.report_file_worker.submit(
            Path(selected), self.current_report, on_success=self._report_saved, on_error=self._report_save_failed
        )

    def _report_saved(self, message: str) -> None:
        self._report_export_pending = False
        self.generate_report_button.configure(state="normal")
        self.save_report_button.configure(state="normal")
        self.status.set(message)
        messagebox.showinfo("Report saved", message, parent=self.root)

    def _report_save_failed(self, error: Exception) -> None:
        self._report_export_pending = False
        self.generate_report_button.configure(state="normal")
        self.save_report_button.configure(state="normal")
        self._show_error(error)

    def _poll(self) -> None:
        try:
            while True:
                response = self.worker.responses.get_nowait()
                if response.job.action == "startup" and response.error is not None:
                    if isinstance(response.error, DamagedLedgerError):
                        if self._offer_damaged_recovery():
                            self.root.after(50, self._poll)
                    else:
                        self._show_error(response.error)
                        self.close()
                    return
                if response.error is not None:
                    response.job.on_error(response.error)
                else:
                    if response.decimals is not None:
                        self.decimals = response.decimals
                    response.job.on_success(response.result)
        except queue.Empty:
            pass
        try:
            while True:
                file_response = self.file_worker.responses.get_nowait()
                if file_response.error is not None:
                    file_response.job.on_error(file_response.error)
                elif file_response.document is not None:
                    file_response.job.on_success(file_response.document)
        except queue.Empty:
            pass
        try:
            while True:
                report_response = self.report_file_worker.responses.get_nowait()
                if report_response.error is not None:
                    report_response.job.on_error(report_response.error)
                elif report_response.message is not None:
                    report_response.job.on_success(report_response.message)
        except queue.Empty:
            pass
        try:
            while True:
                backup_response = self.backup_file_worker.responses.get_nowait()
                if backup_response.error is not None:
                    backup_response.job.on_error(backup_response.error)
                else:
                    backup_response.job.on_success(backup_response.result)
        except queue.Empty:
            pass
        if not self._closed:
            # Keep first paint responsive while waiting for the initial register.
            self.root.after(50 if self._agg_ready or not self.register_account.get() else 10, self._poll)

    def _load_accounts(self) -> None:
        # FIFO responses install the book precision before any planning view.
        # The worker can compute those views while the main thread loads Agg.
        self.worker.submit("list_accounts", on_success=self._accounts_loaded, on_error=self._show_error)
        self._queue_budget()
        self._queue_recurring()

    def _accounts_loaded(self, accounts: list[AccountRow]) -> None:
        self.accounts = accounts
        self._ready = True
        for item in self.accounts_tree.get_children():
            self.accounts_tree.delete(item)
        self._account_by_label = {}
        labels: list[str] = []
        own_labels: list[str] = []
        for account in accounts:
            origin = "archived" if account.archived else "system" if account.system else "typed"
            self.accounts_tree.insert("", "end", iid=str(account.id), values=(account.name, account.kind, origin))
            if account.archived:
                continue
            label = f"{account.name} [{account.kind}]"
            labels.append(label)
            self._account_by_label[label] = account.id
            if account.kind in ("ASSET", "LIABILITY"):
                own_labels.append(label)
        self._set_combo_values(self.from_account, labels)
        self._set_combo_values(self.to_account, labels)
        self._set_combo_values(self.register_account, own_labels)
        if own_labels and self.register_account.get() not in own_labels:
            self.register_account.set(own_labels[0])
        if own_labels:
            self._load_register()
        self.status.set(
            "Add an asset account, then save an entry between two accounts." if not own_labels else "Ledger ready."
        )

    def _set_combo_values(self, variable: tk.StringVar, values: list[str]) -> None:
        def visit(widget: tk.Misc) -> None:
            if isinstance(widget, ttk.Combobox):
                text_variable = widget.cget("textvariable")
                if text_variable == str(variable):
                    widget.configure(values=values)
            for child in widget.winfo_children():
                visit(child)

        visit(self.root)

    def _add_account(self) -> None:
        if self._restore_pending:
            return
        self.add_account_button.configure(state="disabled")
        self.worker.submit(
            "add_account",
            self.account_name.get(),
            self.account_kind.get(),
            on_success=self._account_added,
            on_error=self._add_account_failed,
        )

    def _account_added(self, account: AccountRow) -> None:
        self.add_account_button.configure(state="normal")
        self.account_name.set("")
        self.status.set(f"Added account {account.name}")
        messagebox.showinfo("Account added", f"Added account {account.name}", parent=self.root)
        self._load_accounts()

    def _add_account_failed(self, error: Exception) -> None:
        self.add_account_button.configure(state="normal")
        self._show_error(error)

    def _selected_account(self) -> AccountRow | None:
        selected = self.accounts_tree.selection()
        if not selected:
            self._show_error(ValueError("Select an account first"))
            return None
        return next(account for account in self.accounts if account.id == int(selected[0]))

    def _rename_account(self) -> None:
        account = self._selected_account()
        if account is None:
            return
        name = simpledialog.askstring("Rename account", "New name", initialvalue=account.name, parent=self.root)
        if name is None:
            return
        self.rename_button.configure(state="disabled")
        self.worker.submit(
            "rename_account", account.id, name, on_success=self._account_feedback, on_error=self._account_action_failed
        )

    def _archive_account(self) -> None:
        account = self._selected_account()
        if account is None:
            return
        self.archive_button.configure(state="disabled")
        self.worker.submit(
            "archive_account",
            account.id,
            not account.archived,
            on_success=self._account_feedback,
            on_error=self._account_action_failed,
        )

    def _delete_account(self) -> None:
        account = self._selected_account()
        if account is None or not messagebox.askyesno("Delete account", f"Delete {account.name}?", parent=self.root):
            return
        self.delete_account_button.configure(state="disabled")
        self.worker.submit(
            "delete_account", account.id, on_success=self._account_feedback, on_error=self._account_action_failed
        )

    def _account_feedback(self, message: str) -> None:
        for button in (self.rename_button, self.archive_button, self.delete_account_button):
            button.configure(state="normal")
        self.status.set(message)
        messagebox.showinfo("Accounts", message, parent=self.root)
        self._load_accounts()

    def _account_action_failed(self, error: Exception) -> None:
        for button in (self.rename_button, self.archive_button, self.delete_account_button):
            button.configure(state="normal")
        self._show_error(error)

    def _set_entry_write_pending(self, pending: bool) -> None:
        self._entry_write_pending = pending
        state = "disabled" if pending else "normal"
        for button in (self.add_entry_button, self.general_entry_button, self.delete_entry_button):
            button.configure(state=state)

    def _add_entry(self) -> None:
        if self._entry_write_pending or self._restore_pending:
            return
        try:
            amount = parse_amount(self.amount.get(), self.decimals)
            from_id = self._account_by_label[self.from_account.get()]
            to_id = self._account_by_label[self.to_account.get()]
        except (ValueError, KeyError) as error:
            self._show_error(error if isinstance(error, ValueError) else ValueError("Choose both accounts"))
            return
        self._set_entry_write_pending(True)
        self.worker.submit(
            "add_two_split_entry",
            self.entry_date.get(),
            self.payee.get(),
            self.note.get(),
            from_id,
            to_id,
            amount,
            on_success=self._entry_added,
            on_error=self._add_entry_failed,
        )

    def _entry_added(self, receipt: EntryReceipt) -> None:
        self._set_entry_write_pending(False)
        self.status.set(receipt.message)
        self.amount.set("")
        messagebox.showinfo("Entry saved", receipt.message, parent=self.root)
        self._load_register()

    def _add_entry_failed(self, error: Exception) -> None:
        self._set_entry_write_pending(False)
        self._show_error(error)

    def _new_general_entry(self) -> None:
        if self._entry_write_pending:
            return
        choices = [account for account in self.accounts if not account.archived]
        if len(choices) < 2:
            self._show_error(ValueError("Add two accounts or categories first"))
            return
        EntryDialog(self.root, choices, self.decimals, self._save_general_entry)

    def _edit_entry(self) -> None:
        if self._entry_write_pending:
            return
        selected = self.register_tree.selection()
        if not selected:
            self._show_error(ValueError("Select an entry first"))
            return
        self.worker.submit(
            "get_entry",
            self.register_rows[self.register_tree.index(selected[0])].transaction_id,
            on_success=self._open_edit_dialog,
            on_error=self._show_error,
        )

    def _open_edit_dialog(self, details: EntryDetails) -> None:
        def save(on_date: str, payee: str, note: str, splits: list[EntrySplit]) -> None:
            self._save_general_entry(on_date, payee, note, splits, details.transaction_id)

        EntryDialog(self.root, self.accounts, self.decimals, save, details)

    def _save_general_entry(
        self,
        on_date: str,
        payee: str,
        note: str,
        splits: list[EntrySplit],
        transaction_id: int | None = None,
    ) -> None:
        if self._entry_write_pending or self._restore_pending:
            return
        self._set_entry_write_pending(True)
        self.worker.submit(
            "save_entry",
            on_date,
            payee,
            note,
            splits,
            transaction_id,
            on_success=self._entry_added,
            on_error=self._add_entry_failed,
        )

    def _delete_entry(self) -> None:
        if self._entry_write_pending:
            return
        selected = self.register_tree.selection()
        if not selected:
            self._show_error(ValueError("Select an entry first"))
            return
        row = self.register_rows[self.register_tree.index(selected[0])]
        if not messagebox.askyesno("Delete entry", f"Delete #{row.transaction_id}: {row.payee}?", parent=self.root):
            return
        self._set_entry_write_pending(True)
        self.worker.submit(
            "delete_entry", row.transaction_id, on_success=self._entry_added, on_error=self._add_entry_failed
        )

    def _new_import(self) -> None:
        if self._import_pending or self._backup_pending or self._restore_pending:
            return
        account_id = self._account_by_label.get(self.register_account.get())
        if account_id is None:
            self._show_error(ValueError("Choose an asset or liability account first"))
            return
        selected = filedialog.askopenfilename(
            parent=self.root,
            title="Choose a bank CSV",
            filetypes=(("CSV files", "*.csv"), ("All files", "*.*")),
        )
        if not selected:
            return
        path = Path(selected)
        self._import_pending = True
        self.import_button.configure(state="disabled")
        self.status.set("Reading CSV profile…")
        self.worker.submit(
            "get_import_profile",
            account_id,
            on_success=lambda profile: self._profile_loaded(path, account_id, profile),
            on_error=self._import_failed,
        )

    def _profile_loaded(self, path: Path, account_id: int, profile: CsvProfile | None) -> None:
        self.import_profile_dialog = ImportProfileDialog(
            self.root,
            profile or CsvProfile(),
            save=lambda confirmed: self._profile_accepted(path, account_id, confirmed),
            cancel=self._import_cancelled,
        )

    def _profile_accepted(self, path: Path, account_id: int, profile: CsvProfile) -> None:
        self.import_profile_dialog = None
        self.status.set("Reading CSV…")
        self.file_worker.submit(
            path,
            profile,
            self.decimals,
            on_success=lambda document: self._document_loaded(document, account_id, profile),
            on_error=self._import_failed,
        )

    def _document_loaded(self, document: CsvDocument, account_id: int, profile: CsvProfile) -> None:
        self.status.set("Matching bank rows…")
        self.worker.submit(
            "preview_import",
            document,
            account_id,
            profile,
            on_success=lambda preview: self._preview_loaded(document, account_id, profile, preview),
            on_error=self._import_failed,
        )

    def _preview_loaded(
        self, document: CsvDocument, account_id: int, profile: CsvProfile, preview: ImportPreview
    ) -> None:
        self.status.set("Review import decisions, then Import now.")
        self.import_dialog = ImportDialog(
            self.root,
            document,
            preview,
            self.accounts,
            self.decimals,
            commit=lambda request: self._commit_import(document, account_id, profile, request),
            closed=self._import_dialog_closed,
        )

    def _commit_import(
        self, document: CsvDocument, account_id: int, profile: CsvProfile, request: ImportRequest
    ) -> None:
        self._import_pending = True
        self.import_button.configure(state="disabled")
        self.status.set("Saving import…")
        self.worker.submit(
            "commit_import",
            document,
            account_id,
            profile,
            request,
            on_success=self._import_added,
            on_error=self._import_failed,
        )

    def _import_added(self, receipt: ImportReceipt) -> None:
        self._import_pending = False
        self.import_button.configure(state="normal")
        if self.import_dialog is not None:
            self.import_dialog.close()
        self.status.set(receipt.message)
        messagebox.showinfo("Import complete", receipt.message, parent=self.root)
        self._load_register()

    def _import_failed(self, error: Exception) -> None:
        self._import_pending = False
        self.import_button.configure(state="normal")
        if self.import_dialog is not None:
            self.import_dialog.failed()
        self._show_error(error)

    def _import_cancelled(self) -> None:
        self.import_profile_dialog = None
        self._import_pending = False
        self.import_button.configure(state="normal")
        self.status.set("Import cancelled; nothing was saved.")

    def _import_dialog_closed(self) -> None:
        self.import_dialog = None
        self._import_pending = False
        self.import_button.configure(state="normal")

    def _register_account_changed(self) -> None:
        self.current_page = 1
        self._load_register()

    def _change_page(self, difference: int) -> None:
        self.current_page = max(1, self.current_page + difference)
        self._load_register()

    def _statement(self) -> None:
        label = self.register_account.get()
        account = self._account_by_label.get(label)
        if account is None:
            self.status.set("Select an asset or liability in the register first.")
            return
        window = tk.Toplevel(self.root)
        window.title("Check statement")
        window.transient(self.root)
        panel = ttk.Frame(window, padding=18)
        panel.pack(fill="both", expand=True)
        ttk.Label(panel, text=label, wraplength=420).pack(anchor="w")
        ttk.Label(panel, text="Closing date, inclusive (YYYY-MM-DD)").pack(anchor="w", pady=(12, 2))
        day_text, closing_text = tk.StringVar(window), tk.StringVar(window)
        cutoff = ttk.Entry(panel, textvariable=day_text)
        cutoff.insert(0, date.today().isoformat())
        cutoff.pack(fill="x")
        ttk.Label(panel, text="Closing balance in ledger currency • use a minus sign for debt").pack(
            anchor="w", pady=(10, 2)
        )
        amount = ttk.Entry(panel, textvariable=closing_text)
        amount.pack(fill="x")
        status = ttk.Label(
            panel, wraplength=420, justify="left",
            text="Includes every entry through the closing date, even if still pending.",
        )

        def finish(text: str) -> None:
            if window.winfo_exists():
                status.configure(text=text)
                for control in (amount, cutoff, check):
                    control.configure(state="normal")

        def show(result: StatementCheck) -> None:
            def money(value: int) -> str:
                return f"{format_amount(value, self.decimals)} {result.currency}"

            lines = [f"Ledger   {money(result.balance)}    ·    {result.entries} entries"]
            if result.difference:
                lines.append(f"Statement minus ledger   {money(result.difference)}")
                if result.candidates:
                    lines.append("Check for pending or duplicate entries (up to five exact offsets)")
                    lines.extend(f"#{i}    {day}    {money(net)}" for i, day, net in result.candidates)
                else:
                    lines.append("No single offset. Check dates, missing entries and pending payments.")
            else:
                lines.append("Balances agree. Compare individual entries for offsetting errors.")
            finish("\n".join(lines))

        def compare() -> None:
            if check.instate(["disabled"]):
                return
            for control in (amount, cutoff, check):
                control.configure(state="disabled")
            status.configure(text="Comparing…")
            self.worker.submit(
                "statement_check", account, day_text.get(), closing_text.get(), on_success=show,
                on_error=lambda error: finish(str(error) if isinstance(error, ValueError) else "Cannot read ledger."),
            )

        check = ttk.Button(panel, text="Compare balances", command=compare)
        check.pack(anchor="w", pady=12)
        status.pack(anchor="w")
        for variable in (day_text, closing_text):
            variable.trace_add("write", lambda *_args: status.configure(text="Compare to refresh the result."))
        window.bind("<Return>", lambda _event: compare())
        window.bind("<Escape>", lambda _event: window.destroy())
        ttk.Button(panel, text="Close", command=window.destroy).pack(anchor="e", pady=(12, 0))
        window.grab_set()
        amount.focus_set()

    def _load_register(self) -> None:
        account_id = self._account_by_label.get(self.register_account.get())
        if account_id is not None:
            self.worker.submit(
                "register_page",
                account_id,
                self.current_page,
                200,
                on_success=self._register_loaded,
                on_error=self._show_error,
            )

    def _register_loaded(self, page: RegisterPage) -> None:
        self.current_page = page.page
        self.register_rows = page.rows
        self.page_label.configure(text=f"Page {page.page} of {page.page_count} — {page.total} entries")
        for item in self.register_tree.get_children():
            self.register_tree.delete(item)
        for row in page.rows:
            self.register_tree.insert(
                "",
                "end",
                values=(
                    f"#{row.transaction_id}",
                    row.on_date,
                    row.payee,
                    row.category,
                    format_amount(row.amount, self.decimals),
                    format_amount(row.running_balance, self.decimals),
                    row.origin,
                ),
            )
        image = balance_chart(page.rows)
        self._chart_image = tk.PhotoImage(data=base64.b64encode(image))
        self.chart_label.configure(image=self._chart_image)
        self._agg_ready = True

    def _show_error(self, error: Exception) -> None:
        text = str(error) or "The action could not be completed."
        title = "File drive not responding" if isinstance(error, FileOperationTimeout) else "Personal Expense Manager"
        self.status.set(text)
        messagebox.showerror(title, text, parent=self.root)

    def _finish_smoke(self) -> None:
        if not self._ready or not self._agg_ready:
            self.root.after(50, self._finish_smoke)
            return
        print("SMOKE_OK: Tk window, ledger thread, SQLite and Agg image", flush=True)
        self.close()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self.status.set("Finishing…")
        self.file_worker.close()
        self.report_file_worker.close()
        self.backup_file_worker.close()
        self.worker.close()
        self.root.destroy()
