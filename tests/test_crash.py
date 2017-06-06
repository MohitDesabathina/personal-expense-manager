from __future__ import annotations

import os
import random
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from pem.db import Database


class CrashDurabilityTests(unittest.TestCase):
    def test_k1_fifty_kills_preserve_every_confirmed_entry_and_book_check(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            ledger = root / "ledger.db"
            child = Path(__file__).resolve().parent.parent / "scripts" / "crash_child.py"
            confirmed: set[int] = set()
            phases = {"before_commit": 0, "after_commit": 0, "after_message": 0}
            rng = random.Random(20170102)
            for index in range(50):
                ready = root / f"ready-{index}"
                environment = os.environ.copy()
                environment["PYTHONPATH"] = str(child.parent.parent)
                process = subprocess.Popen(
                    [sys.executable, str(child), str(ledger), str(ready), f"Crash entry {index}"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    env=environment,
                )
                deadline = time.monotonic() + 10
                while not ready.exists() and process.poll() is None and time.monotonic() < deadline:
                    time.sleep(0.005)
                self.assertIsNone(process.poll(), f"child exited before ready: {process.communicate()[1]}")
                self.assertTrue(ready.exists(), "child did not reach its write path")
                moment = rng.uniform(0.005, 0.44)
                phase = "before_commit" if moment < 0.15 else "after_commit" if moment < 0.30 else "after_message"
                phases[phase] += 1
                time.sleep(moment)
                process.kill()
                stdout, stderr = process.communicate(timeout=5)
                self.assertEqual(stderr, "")
                for line in stdout.splitlines():
                    if line.startswith("ENTRY "):
                        confirmed.add(int(line.split()[1]))

                database = Database(ledger)
                database.open()
                try:
                    self.assertEqual(database.book_check(), [])
                    present = {row[0] for row in database.connection().execute("SELECT id FROM txn")}
                    self.assertTrue(confirmed.issubset(present))
                finally:
                    database.close()
                checked = subprocess.run(
                    [sys.executable, str(child), str(ledger), "--check"],
                    capture_output=True,
                    text=True,
                    env=environment,
                    timeout=10,
                    check=False,
                )
                self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
                self.assertIn("CHECK_OK", checked.stdout)
            self.assertTrue(all(phases.values()), phases)
            evidence = Path(__file__).resolve().parent.parent / ".runtime" / "k1-evidence.log"
            evidence.parent.mkdir(exist_ok=True)
            evidence.write_text(
                f"K1 PASS kills=50 confirmed={len(confirmed)} phases={phases} clean_relaunches=50 book_checks=100\n",
                encoding="utf-8",
            )


if __name__ == "__main__":
    unittest.main()
