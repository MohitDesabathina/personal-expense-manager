"""Probe the actual extracted runtime; expected values are never substituted."""

from __future__ import annotations

import json
import sqlite3
import sys
import tkinter

EXPECTED_TK = {"win32": "9.0.4", "darwin": "9.0.5"}


def main() -> int:
    root = tkinter.Tk()
    root.withdraw()
    tk_patch = str(root.tk.call("info", "patchlevel"))
    root.destroy()
    actual = {
        "python": ".".join(str(part) for part in sys.version_info[:3]),
        "sqlite": sqlite3.sqlite_version,
        "tk": tk_patch,
    }
    expected = {"python": "3.14.11", "sqlite": "3.55.0", "tk": EXPECTED_TK[sys.platform]}
    if actual != expected:
        raise RuntimeError(f"Runtime probe mismatch: expected {expected}, got {actual}")
    print(json.dumps(actual, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
