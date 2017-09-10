from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.package import OUTPUT, build_package

ROOT = Path(__file__).resolve().parents[1]


class ReproduciblePackageTest(unittest.TestCase):
    def test_package_is_sorted_complete_private_and_byte_reproducible(self) -> None:
        first = build_package()
        first_digest = hashlib.sha256(first.read_bytes()).hexdigest()
        second = build_package()
        self.assertEqual(second, OUTPUT)
        self.assertEqual(hashlib.sha256(second.read_bytes()).hexdigest(), first_digest)
        with zipfile.ZipFile(second) as archive:
            names = archive.namelist()
            self.assertEqual(names, sorted(names))
            self.assertEqual(len(names), len(set(names)))
            self.assertIsNone(archive.testzip())
            required = {
                "README.md",
                "RELEASE-EVIDENCE.md",
                "RELEASE-NOTES.md",
                "STATUS.md",
                "SPEC.md",
                "docs/screenshot-light.png",
                "docs/screenshot-dark.png",
                "pyproject.toml",
                "requirements.windows-x64.lock",
                "requirements.macos-x64.lock",
                "requirements.macos-arm64.lock",
                "scripts/offline_e2e.py",
                "tests/test_offline_e2e.py",
                "pem/demo.py",
                "pem/currency_dialog.py",
                "THIRD-PARTY-NOTICES.md",
                "SECURITY-AUDIT.md",
                "FEATURE-COMPARISON.md",
            }
            self.assertTrue(required.issubset(names))
            for name in names:
                path = Path(name)
                self.assertFalse(path.is_absolute())
                self.assertNotIn("..", path.parts)
                self.assertFalse({".git", ".tools", ".venv", ".runtime", "dist", "__pycache__"} & set(path.parts))
                self.assertNotIn(path.suffix.lower(), {".db", ".log", ".pemb", ".pyc", ".whl"})
                self.assertEqual(archive.getinfo(name).date_time, (2026, 12, 27, 0, 0, 0))
            for script in ("setup.sh", "run.sh", "verify.sh"):
                self.assertTrue((archive.getinfo(script).external_attr >> 16) & 0o111)


class PackagedOfflineEndToEndTest(unittest.TestCase):
    def test_fresh_venv_runs_all_workflows_offline_from_unicode_copy(self) -> None:
        package = build_package()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            copied = root / "copied source with spaces Ω"
            unrelated_cwd = root / "unrelated working directory"
            unrelated_cwd.mkdir()
            with zipfile.ZipFile(package) as archive:
                archive.extractall(copied)
            environment_path = root / "fresh environment with spaces Ω"
            creation_environment = os.environ.copy()
            creation_environment.pop("PYTHONPATH", None)
            creation_environment["PIP_NO_INDEX"] = "1"
            subprocess.run(
                [sys.executable, "-m", "venv", str(environment_path)],
                cwd=unrelated_cwd,
                env=creation_environment,
                check=True,
                capture_output=True,
                text=True,
                timeout=90,
            )
            python = environment_path / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            wheel_cache = ROOT / ".tools/cache/wheels/windows-x64"
            installed = subprocess.run(
                [
                    str(python),
                    "-m",
                    "pip",
                    "install",
                    "--no-index",
                    "--find-links",
                    str(wheel_cache),
                    "--require-hashes",
                    "-r",
                    str(copied / "requirements.windows-x64.lock"),
                ],
                cwd=unrelated_cwd,
                env=creation_environment,
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(installed.returncode, 0, installed.stdout + installed.stderr)
            data = root / "offline data Ω"
            environment = os.environ.copy()
            environment.update(
                PYTHONPATH=str(copied),
                PYTHONDONTWRITEBYTECODE="1",
                PIP_NO_INDEX="1",
                MPLCONFIGDIR=str(root / "matplotlib"),
            )
            completed = subprocess.run(
                [str(python), str(copied / "scripts" / "offline_e2e.py"), str(data)],
                cwd=unrelated_cwd,
                env=environment,
                check=False,
                capture_output=True,
                text=True,
                timeout=120,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("OFFLINE_E2E_OK", completed.stdout)
            self.assertIn('"reimport_already_there": 2', completed.stdout)
            self.assertTrue((data / "offline report.html").is_file())
            self.assertTrue((data / "offline backup.pemb").is_file())
            self.assertTrue((data / "ledger-before-restore.db").is_file())


if __name__ == "__main__":
    unittest.main()
