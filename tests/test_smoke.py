from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from pem.db import Database
from scripts.package import OUTPUT, build_package


class PackagedSmokeTest(unittest.TestCase):
    def test_zip_launches_rich_sample_with_sockets_blocked_and_preserves_entries(self) -> None:
        package = build_package()
        self.assertEqual(package, OUTPUT)
        self.assertTrue(zipfile.is_zipfile(package))
        with zipfile.ZipFile(package) as archive:
            self.assertTrue((archive.getinfo("run.sh").external_attr >> 16) & 0o111)
            self.assertTrue(
                {"RELEASE-EVIDENCE.md", "docs/screenshot-light.png", "docs/screenshot-dark.png"}.issubset(
                    archive.namelist()
                )
            )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            copied = root / "copy with spaces"
            with zipfile.ZipFile(package) as archive:
                archive.extractall(copied)
            self.assertTrue((copied / "pem" / "schema.sql").is_file())
            data = root / "data"
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(copied)
            environment["MPLCONFIGDIR"] = str(root / "matplotlib")
            environment["PYTHONDONTWRITEBYTECODE"] = "1"
            environment["PIP_NO_INDEX"] = "1"
            subprocess.run(
                [sys.executable, "-m", "pem", "--init-sample", "--data-dir", str(data)],
                cwd=copied,
                env=environment,
                check=True,
                capture_output=True,
                text=True,
                timeout=60,
            )
            blocked_launch = (
                "import socket,sys\n"
                "class Blocked(socket.socket):\n"
                " def __init__(self,*args,**kwargs): raise RuntimeError('network blocked')\n"
                "socket.socket=Blocked\n"
                "def blocked(*args,**kwargs): raise RuntimeError('network blocked')\n"
                "socket.create_connection=blocked\n"
                "from pem.__main__ import main\n"
                f"sys.exit(main(['--sample','--smoke','--data-dir',r'{data}']))"
            )
            completed = subprocess.run(
                [sys.executable, "-c", blocked_launch],
                cwd=copied,
                env=environment,
                check=False,
                capture_output=True,
                text=True,
                timeout=60,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
            self.assertIn("SMOKE_OK", completed.stdout)
            self.assertFalse((data / "ledger.db").exists())
            for name in ("sample-clean.csv", "sample-overlapping.csv", "sample-with-errors.csv"):
                self.assertTrue((data / "sample-statements" / name).is_file())

            database = Database(data / "sample.db")
            database.open()
            try:
                self.assertEqual(database.book_check(), [])
                connection = database.connection()
                self.assertGreater(connection.execute("SELECT COUNT(*) FROM txn").fetchone()[0], 100)
                self.assertEqual(
                    connection.execute(
                        "SELECT COUNT(*) FROM account WHERE NOT system AND kind != 'EXPENSE'"
                    ).fetchone()[0],
                    5,
                )
                self.assertEqual(
                    connection.execute("SELECT COUNT(*) FROM account WHERE NOT system AND kind = 'EXPENSE'").fetchone()[
                        0
                    ],
                    18,
                )
                self.assertEqual(connection.execute("SELECT COUNT(*) FROM recurring").fetchone()[0], 3)
                self.assertEqual(connection.execute("SELECT COUNT(DISTINCT rollover) FROM budget").fetchone()[0], 3)
                duplicates = connection.execute(
                    "SELECT COUNT(*) FROM txn WHERE payee = 'Blue Bicycle Cafe' AND note = ?",
                    ("Two genuine identical purchases",),
                ).fetchone()[0]
                self.assertEqual(duplicates, 2)
            finally:
                database.close()


if __name__ == "__main__":
    unittest.main()
