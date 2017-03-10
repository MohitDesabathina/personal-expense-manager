from __future__ import annotations

import ast
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PEM = ROOT / "pem"


def imported_names(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module is not None:
            names.add(node.module)
    return names


class SourceBoundaryTests(unittest.TestCase):
    def test_only_database_tx_controls_application_transactions(self) -> None:
        violations: list[str] = []
        for path in sorted(PEM.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

            class Visitor(ast.NodeVisitor):
                def __init__(self) -> None:
                    self.functions: list[str] = []
                    self.path_name = ""

                def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                    self.functions.append(node.name)
                    self.generic_visit(node)
                    self.functions.pop()

                def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                    self.functions.append(node.name)
                    self.generic_visit(node)
                    self.functions.pop()

                def visit_Call(self, node: ast.Call) -> None:
                    transaction_control = False
                    if isinstance(node.func, ast.Attribute):
                        owner = node.func.value
                        is_connection = isinstance(owner, ast.Name) and owner.id in {
                            "connection",
                            "transaction",
                            "conn",
                        }
                        transaction_control = is_connection and node.func.attr in {"commit", "rollback"}
                        if node.func.attr in {"execute", "executescript"} and node.args:
                            statement = node.args[0]
                            if isinstance(statement, ast.Constant) and isinstance(statement.value, str):
                                sql = statement.value.lstrip().upper()
                                transaction_control = sql.startswith(("BEGIN", "COMMIT", "ROLLBACK"))
                    in_tx = self.path_name == "db.py" and self.functions == ["tx"]
                    if transaction_control and not in_tx:
                        violations.append(f"{self.path_name}:{node.lineno}")
                    self.generic_visit(node)

            visitor = Visitor()
            visitor.path_name = path.name
            visitor.visit(tree)
        self.assertEqual(violations, [])

    def test_ui_and_background_modules_keep_import_boundaries(self) -> None:
        ui = ast.parse((PEM / "ui.py").read_text(encoding="utf-8"))
        self.assertFalse({"sqlite3", "pem.repo"} & imported_names(ui))
        direct_database_calls = [
            node.lineno
            for node in ast.walk(ui)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"connection", "execute", "executescript", "commit", "rollback"}
        ]
        self.assertEqual(direct_database_calls, [])
        for name in ("worker.py", "file_worker.py", "backup_worker.py", "report_worker.py", "file_process.py"):
            with self.subTest(module=name):
                tree = ast.parse((PEM / name).read_text(encoding="utf-8"))
                imports = imported_names(tree)
                self.assertFalse(any(module == "tkinter" or module.startswith("tkinter.") for module in imports))


if __name__ == "__main__":
    unittest.main()
