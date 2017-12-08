"""Build a reproducible source-and-verification ZIP without runtime or personal data."""

from __future__ import annotations

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTPUT = ROOT / "dist" / "personal-expense-manager.zip"
FIXED_TIMESTAMP = (2026, 12, 27, 0, 0, 0)
REQUIRED_FILES = (
    "BENCHMARK.md",
    "HISTORY.md",
    "FEATURE-COMPARISON.md",
    "README.md",
    "RELEASE-EVIDENCE.md",
    "RELEASE-NOTES.md",
    "SECURITY-AUDIT.md",
    "SPEC.md",
    "STATUS.md",
    "THIRD-PARTY-NOTICES.md",
    "pyproject.toml",
    "requirements.macos-arm64.lock",
    "requirements.macos-x64.lock",
    "requirements.windows-x64.lock",
    "runtime.macos-arm64.manifest",
    "runtime.macos-x64.manifest",
    "runtime.windows-x64.manifest",
    "run.bat",
    "run.sh",
    "setup.bat",
    "setup.sh",
    "verify.bat",
    "verify.sh",
)
INCLUDED_DIRECTORIES = ("pem", "scripts", "tests", "audits", "licenses", "docs")
EXCLUDED_PARTS = {
    ".git",
    ".tools",
    ".venv",
    ".runtime",
    "dist",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}
EXCLUDED_SUFFIXES = {".db", ".db-journal", ".db-lock", ".ledger", ".log", ".pemb", ".pyc", ".pyo", ".whl"}


def _included(path: Path) -> bool:
    relative = path.relative_to(ROOT)
    return (
        path.is_file()
        and not EXCLUDED_PARTS.intersection(relative.parts)
        and path.suffix.lower() not in EXCLUDED_SUFFIXES
        and not any(part.endswith((".db-journal", ".db-lock")) for part in relative.parts)
    )


def build_package() -> Path:
    """Write every member in sorted order with fixed metadata."""
    files = [ROOT / name for name in REQUIRED_FILES]
    files.extend(
        path for directory in INCLUDED_DIRECTORIES for path in (ROOT / directory).rglob("*") if _included(path)
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUTPUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(files, key=lambda item: item.relative_to(ROOT).as_posix()):
            if not path.is_file():
                raise FileNotFoundError(path)
            info = zipfile.ZipInfo(path.relative_to(ROOT).as_posix(), date_time=FIXED_TIMESTAMP)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = (0o755 if path.suffix == ".sh" else 0o644) << 16
            archive.writestr(info, path.read_bytes())
    return OUTPUT


if __name__ == "__main__":
    print(build_package())
