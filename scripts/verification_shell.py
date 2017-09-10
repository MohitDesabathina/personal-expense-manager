"""Find a POSIX shell for script contract tests on Windows and macOS."""

import os
import shutil
from pathlib import Path


def posix_shell() -> str:
    # The default Git for Windows installation only adds cmd/ to PATH.
    if os.name == "nt" and (git := shutil.which("git")):
        candidate = Path(git).resolve().parents[1] / "bin" / "sh.exe"
        if candidate.is_file():
            return str(candidate)
    if shell := shutil.which("sh"):
        return shell
    raise FileNotFoundError("Shell contract tests need POSIX sh or Git for Windows with bin/sh.exe")
