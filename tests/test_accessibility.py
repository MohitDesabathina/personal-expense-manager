from __future__ import annotations

import tempfile
import time
import tkinter as tk
import unittest
from collections.abc import Callable, Iterator
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

from pem.backup_dialog import BackupPasswordDialog
from pem.theme import PALETTES, apply_theme, contrast_ratio
from pem.ui import ExpenseManager
from pem.worker import LedgerWorker


def widgets_below(widget: tk.Misc) -> Iterator[tk.Widget]:
    for child in widget.winfo_children():
        yield child
        yield from widgets_below(child)


def pump_until(root: tk.Tk, condition: Callable[[], bool], seconds: float = 10) -> bool:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        root.update()
        if condition():
            return True
        time.sleep(0.005)
    root.update()
    return condition()


class KeyboardTests(unittest.TestCase):
    def test_keyboard_only_account_entry_dialog_keys_focus_and_mnemonics(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = tk.Tk()
            app = ExpenseManager(root, LedgerWorker(Path(temporary) / "ledger.db"))
            try:
                self.assertTrue(pump_until(root, lambda: app._ready))
                root.lift()
                root.focus_force()
                root.update()
                menu = root.nametowidget(root.cget("menu"))
                self.assertEqual(menu.entrycget("File", "underline"), 0)
                self.assertEqual(menu.entrycget("View", "underline"), 0)
                self.assertEqual(app.file_menu.entrycget("Import CSV…", "underline"), 0)
                self.assertEqual(app.file_menu.entrycget("Restore ledger…", "accelerator"), "Ctrl+R")
                for binding in ("<Control-i>", "<Control-r>", "<Control-b>", "<Control-q>", "<Control-d>"):
                    self.assertTrue(root.bind(binding))

                name_entry = next(
                    widget
                    for widget in widgets_below(root)
                    if isinstance(widget, ttk.Entry) and str(widget.cget("textvariable")) == str(app.account_name)
                )
                name_entry.focus_set()
                root.update()
                self.assertEqual(root.focus_get(), name_entry)
                app.account_name.set("Keyboard-only account")
                name_entry.event_generate("<Return>")
                with patch("tkinter.messagebox.showinfo", return_value="ok"):
                    self.assertTrue(
                        pump_until(root, lambda: "Keyboard-only account [ASSET]" in app._account_by_label)
                    )
                name_entry.focus_set()
                name_entry.event_generate("<Tab>")
                root.update()
                self.assertIsNot(root.focus_get(), name_entry)
                self.assertIsNotNone(root.focus_get())

                saved: list[str] = []
                dialog = BackupPasswordDialog(root, saved.append, lambda: None)
                root.update()
                self.assertIsNotNone(dialog.window.focus_get())
                dialog.password.set("keyboard password")
                dialog.confirmation.set("keyboard password")
                dialog.window.event_generate("<Return>")
                root.update()
                self.assertEqual(saved, ["keyboard password"])
                self.assertFalse(dialog.window.winfo_exists())

                cancelled: list[bool] = []
                another = BackupPasswordDialog(root, lambda _password: None, lambda: cancelled.append(True))
                root.update()
                another.window.event_generate("<Escape>")
                root.update()
                self.assertEqual(cancelled, [True])
                self.assertFalse(another.window.winfo_exists())

                for theme in ("light", "dark"):
                    apply_theme(root, app.style, theme, app.scaling)
                    focus = app.style.lookup("TButton", "focuscolor")
                    field = app.style.lookup("TButton", "fieldbackground") or PALETTES[theme]["field"]
                    self.assertGreaterEqual(contrast_ratio(focus, field), 4.5)
            finally:
                app.close()


class VisualStateTests(unittest.TestCase):
    def assert_state_contrast(
        self,
        style: ttk.Style,
        widget_style: str,
        state: list[str],
        foreground: str = "foreground",
        background: str = "background",
    ) -> float:
        first = style.lookup(widget_style, foreground, state)
        second = style.lookup(widget_style, background, state)
        self.assertRegex(first, r"^#[0-9a-fA-F]{6}$", (widget_style, state, foreground, first))
        self.assertRegex(second, r"^#[0-9a-fA-F]{6}$", (widget_style, state, background, second))
        ratio = contrast_ratio(first, second)
        self.assertGreaterEqual(ratio, 4.5, (widget_style, state, first, second, ratio))
        return ratio

    def test_real_notebook_selection_and_dynamic_tab_maps_meet_contrast(self) -> None:
        root = tk.Tk()
        try:
            style = ttk.Style(root)
            notebook = ttk.Notebook(root)
            notebook.pack()
            notebook.add(ttk.Frame(notebook), text="Accounts")
            notebook.add(ttk.Frame(notebook), text="Register")
            for theme, palette in PALETTES.items():
                with self.subTest(theme=theme):
                    apply_theme(root, style, theme, 1.0)
                    notebook.select(1)
                    root.update()
                    notebook.select(0)
                    root.update()
                    self.assertEqual(notebook.index(notebook.select()), 0)
                    foreground_map = style.map("TNotebook.Tab", "foreground")
                    background_map = style.map("TNotebook.Tab", "background")
                    self.assertIn(("selected", palette["foreground"]), foreground_map)
                    self.assertIn(("selected", palette["background"]), background_map)
                    self.assertIn(("active", palette["select_foreground"]), foreground_map)
                    self.assertIn(("active", palette["select_background"]), background_map)
                    for state in ([], ["selected"], ["active"], ["pressed"], ["disabled"]):
                        self.assert_state_contrast(style, "TNotebook.Tab", state)
        finally:
            root.destroy()

    def test_real_readonly_combobox_text_field_selection_and_arrow_contrast(self) -> None:
        root = tk.Tk()
        try:
            style = ttk.Style(root)
            combo = ttk.Combobox(root, values=("ASSET", "LIABILITY"), state="readonly")
            combo.set("ASSET")
            combo.pack()
            root.update()
            for theme, palette in PALETTES.items():
                with self.subTest(theme=theme):
                    apply_theme(root, style, theme, 1.0)
                    combo.state(["!disabled"])
                    combo.focus_set()
                    root.update()
                    self.assertTrue(combo.instate(["readonly"]))
                    self.assert_state_contrast(
                        style, "TCombobox", list(combo.state()), background="fieldbackground"
                    )
                    for option, value in (
                        ("foreground", palette["foreground"]),
                        ("fieldbackground", palette["field"]),
                        ("selectforeground", palette["select_foreground"]),
                        ("selectbackground", palette["select_background"]),
                        ("arrowcolor", palette["foreground"]),
                    ):
                        self.assertIn(("readonly", value), style.map("TCombobox", option))
                    for state in (
                        [],
                        ["readonly"],
                        ["readonly", "focus"],
                        ["readonly", "active"],
                        ["active"],
                        ["pressed"],
                        ["disabled"],
                    ):
                        self.assert_state_contrast(style, "TCombobox", state, background="fieldbackground")
                        self.assert_state_contrast(
                            style, "TCombobox", state, "selectforeground", "selectbackground"
                        )
                        self.assert_state_contrast(style, "TCombobox", state, "arrowcolor", "background")
                    combo.state(["disabled"])
                    root.update()
                    self.assertTrue(combo.instate(["disabled"]))
                    self.assert_state_contrast(
                        style, "TCombobox", list(combo.state()), background="fieldbackground"
                    )
        finally:
            root.destroy()

    def test_related_dynamic_control_states_keep_palette_contrast(self) -> None:
        root = tk.Tk()
        try:
            style = ttk.Style(root)
            button = ttk.Button(root, text="Add account")
            button.pack()
            root.update()
            for theme, palette in PALETTES.items():
                with self.subTest(theme=theme):
                    apply_theme(root, style, theme, 1.0)
                    button.state(["active"])
                    root.update()
                    self.assertTrue(button.instate(["active"]))
                    self.assert_state_contrast(style, "TButton", list(button.state()))
                    button.state(["!active"])
                    self.assertIn(("active", palette["select_foreground"]), style.map("TButton", "foreground"))
                    self.assertIn(("active", palette["select_background"]), style.map("TButton", "background"))
                    for widget_style in ("TButton", "TCheckbutton", "TRadiobutton"):
                        for state in ([], ["active"], ["pressed"], ["disabled"]):
                            self.assert_state_contrast(style, widget_style, state)
                    self.assertGreaterEqual(
                        contrast_ratio(
                            style.lookup("TButton", "focuscolor"), style.lookup("TButton", "background")
                        ),
                        4.5,
                    )
        finally:
            root.destroy()


class LayoutTests(unittest.TestCase):
    def test_1280_by_720_controls_and_long_unbroken_content_at_all_scales(self) -> None:
        for scale in (1.0, 1.5, 2.0):
            with self.subTest(scale=scale), tempfile.TemporaryDirectory() as temporary:
                root = tk.Tk()
                root.tk.call("tk", "scaling", scale)
                app = ExpenseManager(root, LedgerWorker(Path(temporary) / "ledger.db"))
                try:
                    root.geometry("1280x720")
                    self.assertTrue(pump_until(root, lambda app=app: app._ready))
                    notebook = next(
                        widget for widget in root.winfo_children() if isinstance(widget, ttk.Notebook)
                    )
                    long_content = "UnbrokenContent" * 300
                    app.status.set(long_content)
                    app.account_name.set(long_content)
                    app.payee.set(long_content)
                    app.accounts_tree.insert(
                        "", "end", iid="long-content", values=(long_content, "ASSET", long_content)
                    )
                    for index in range(40):
                        app.accounts_tree.insert(
                            "", "end", iid=f"scroll-{index}", values=(str(index), "ASSET", "typed")
                        )
                    root.update()
                    tree = app.accounts_tree
                    self.assertTrue(tree.cget("yscrollcommand"))
                    tree.see("scroll-39")
                    root.update()
                    _, top, _, height = tree.bbox("scroll-39")
                    self.assertLessEqual(top + height, tree.winfo_height())
                    self.assertEqual((root.winfo_width(), root.winfo_height()), (1280, 720))
                    tab_names = ("Accounts", "Register", "Budget", "Recurring", "Import", "Report")
                    for index, tab_name in enumerate(tab_names):
                        notebook.select(index)
                        root.update()
                        self.assertIn(tab_name, notebook.tab(index, "text"))
                        buttons = [
                            widget
                            for widget in widgets_below(notebook.nametowidget(notebook.tabs()[index]))
                            if isinstance(widget, ttk.Button)
                        ]
                        self.assertTrue(buttons)
                        for button in buttons:
                            self.assertTrue(button.winfo_ismapped(), f"{scale=} {tab_name=} {button.cget('text')}")
                            left = button.winfo_rootx() - root.winfo_rootx()
                            top = button.winfo_rooty() - root.winfo_rooty()
                            right = left + button.winfo_width()
                            bottom = top + button.winfo_height()
                            self.assertGreaterEqual(left, 0, f"{scale=} {tab_name=} {button.cget('text')}")
                            self.assertGreaterEqual(top, 0, f"{scale=} {tab_name=} {button.cget('text')}")
                            self.assertLessEqual(right, 1280, f"{scale=} {tab_name=} {button.cget('text')}")
                            self.assertLessEqual(bottom, 720, f"{scale=} {tab_name=} {button.cget('text')}")
                    status_label = next(
                        widget
                        for widget in root.winfo_children()
                        if isinstance(widget, ttk.Label) and str(widget.cget("textvariable")) == str(app.status)
                    )
                    self.assertGreater(int(status_label.cget("wraplength")), 0)
                    self.assertLessEqual(int(status_label.cget("wraplength")), 1280)
                finally:
                    app.close()


if __name__ == "__main__":
    unittest.main()
