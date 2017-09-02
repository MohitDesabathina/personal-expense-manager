from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlparse

from packaging.utils import parse_wheel_filename

from scripts.verification_shell import posix_shell

ROOT = Path(__file__).resolve().parents[1]


def _pins(path: Path) -> list[tuple[str, str, str]]:
    pins = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            name, remainder = line.split("==", 1)
            version, digest = remainder.split(" --hash=sha256:", 1)
            pins.append((name, version, digest))
    return pins


def _artifacts(path: Path) -> dict[str, tuple[str, str, str]]:
    artifacts = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# artifact|"):
            filename, url, digest = line.removeprefix("# artifact|").split("|")
            artifacts[filename] = (filename, url, digest)
    return artifacts


class MacosLockfileTest(unittest.TestCase):
    def test_complete_pins_urls_hashes_and_cpython_314_wheel_tags(self) -> None:
        expected = [(name, version) for name, version, _digest in _pins(ROOT / "requirements.windows-x64.lock")]
        self.assertEqual(len(expected), 26)
        for target, architecture in (("macos-x64", "x86_64"), ("macos-arm64", "arm64")):
            with self.subTest(target=target):
                lock = ROOT / f"requirements.{target}.lock"
                pins = _pins(lock)
                self.assertEqual([(name, version) for name, version, _digest in pins], expected)
                artifacts = _artifacts(lock)
                self.assertEqual(len(artifacts), 26)
                for name, _version, digest in pins:
                    matching = [item for item in artifacts.values() if item[2] == digest]
                    self.assertEqual(len(matching), 1, (target, name))
                    filename, url, artifact_digest = matching[0]
                    self.assertEqual(urlparse(url).scheme, "https")
                    self.assertEqual(urlparse(url).hostname, "files.pythonhosted.org")
                    self.assertEqual(unquote(urlparse(url).path).rsplit("/", 1)[-1], filename)
                    self.assertEqual(artifact_digest, digest)
                    self.assertRegex(digest, r"^[0-9a-f]{64}$")
                    _name, _version, _build, tags = parse_wheel_filename(filename)
                    compatible = False
                    for tag in tags:
                        platform_ok = tag.platform == "any" or (
                            tag.platform.startswith("macosx_")
                            and (tag.platform.endswith("_universal2") or tag.platform.endswith("_" + architecture))
                        )
                        pure = tag.abi == "none" and tag.interpreter in {"py2", "py3"}
                        match = re.fullmatch(r"cp3(\d+)", tag.interpreter)
                        binary = match is not None and 300 + int(match.group(1)) <= 314 and (
                            tag.abi == "abi3" or (tag.interpreter == "cp314" and tag.abi == "cp314")
                        )
                        compatible |= platform_ok and (pure or binary)
                    self.assertTrue(compatible, (target, filename))


class FakeMacosOfflineSetupTest(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.project = Path(self.temporary.name) / "project"
        self.project.mkdir()
        shutil.copy2(ROOT / "setup.sh", self.project / "setup.sh")
        (self.project / "scripts").mkdir()
        shutil.copy2(ROOT / "scripts" / "probe.py", self.project / "scripts" / "probe.py")
        self.lock = self.project / "requirements.macos-x64.lock"
        shutil.copy2(ROOT / "requirements.macos-x64.lock", self.lock)
        self.manifest = self.project / "runtime.macos-x64.manifest"
        shutil.copy2(ROOT / "runtime.macos-x64.manifest", self.manifest)
        self.fake_bin = self.project / "fake-bin"
        self.fake_bin.mkdir()
        self._executable(self.fake_bin / "uname", "#!/bin/sh\nprintf '%s\\n' x86_64\n")
        self._executable(
            self.fake_bin / "shasum",
            "#!/bin/sh\n[ \"$1\" = -a ] && [ \"$2\" = 256 ] || exit 2\nshift 2\nexec sha256sum \"$@\"\n",
        )

    def _executable(self, path: Path, contents: str) -> None:
        path.write_text(contents, encoding="utf-8", newline="\n")
        path.chmod(0o755)

    def _run(self) -> subprocess.CompletedProcess[str]:
        environment = os.environ.copy()
        environment["PATH"] = str(self.fake_bin) + os.pathsep + environment["PATH"]
        shell = posix_shell()
        return subprocess.run(
            [shell, "./setup.sh", "offline"],
            cwd=self.project,
            env=environment,
            check=False,
            capture_output=True,
            text=True,
            timeout=45,
        )

    def _fake_runtime(self) -> None:
        runtime = self.project / ".tools/python-3.14/macos-x64/python/bin/python3"
        runtime.parent.mkdir(parents=True)
        self._executable(
            runtime,
            "#!/bin/sh\n"
            "if [ \"${1:-}\" = scripts/probe.py ]; then printf '%s\\n' '{\"fake_probe\":true}'; exit 0; fi\n"
            "if [ \"${1:-}\" = -m ] && [ \"${2:-}\" = venv ]; then\n"
            "  mkdir -p .venv/bin\n  cp \"$0\" .venv/bin/python\n  chmod +x .venv/bin/python\n  exit 0\n"
            "fi\n"
            "exit 0\n",
        )

    def _runtime_archive_name(self) -> str:
        return self.manifest.read_text(encoding="utf-8").split("|", 1)[0]

    def _first_wheel_name(self) -> str:
        return next(iter(_artifacts(self.lock)))

    def test_populated_offline_cache_is_accepted(self) -> None:
        self._fake_runtime()
        wheel_dir = self.project / ".tools/cache/wheels/macos-x64"
        wheel_dir.mkdir(parents=True)
        lock_lines = self.lock.read_text(encoding="utf-8").splitlines()
        for index, line in enumerate(lock_lines):
            if not line.startswith("# artifact|"):
                continue
            filename, url, _production_digest = line.removeprefix("# artifact|").split("|")
            name, version, _build, _tags = parse_wheel_filename(filename)
            distribution = str(name).replace("-", "_")
            wheel = io.BytesIO()
            with zipfile.ZipFile(wheel, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
                bundle.writestr(
                    f"{distribution}-{version}.dist-info/METADATA",
                    f"Metadata-Version: 2.1\nName: {name}\nVersion: {version}\n",
                )
                bundle.writestr(
                    f"{distribution}-{version}.dist-info/WHEEL",
                    "Wheel-Version: 1.0\nGenerator: offline-setup-test\nRoot-Is-Purelib: false\n",
                )
                bundle.writestr(f"{distribution}-{version}.dist-info/RECORD", "")
            payload = wheel.getvalue()
            (wheel_dir / filename).write_bytes(payload)
            digest = hashlib.sha256(payload).hexdigest()
            lock_lines[index] = f"# artifact|{filename}|{url}|{digest}"
        self.lock.write_text("\n".join(lock_lines) + "\n", encoding="utf-8", newline="\n")
        completed = self._run()
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        self.assertIn("Setup finished. Your ledger.db was not touched.", completed.stdout)
        self.assertTrue((self.project / ".venv/bin/python").exists())

    def test_missing_runtime_fails_by_filename(self) -> None:
        completed = self._run()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(f"Missing runtime artifact: {self._runtime_archive_name()}", completed.stdout + completed.stderr)

    def test_corrupt_runtime_fails_by_filename(self) -> None:
        archive = self.project / ".tools/cache/runtime" / self._runtime_archive_name()
        archive.parent.mkdir(parents=True)
        archive.write_bytes(b"not the pinned runtime")
        completed = self._run()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(f"Bad SHA-256 for {self._runtime_archive_name()}", completed.stdout + completed.stderr)

    def test_unsafe_runtime_archive_member_is_rejected(self) -> None:
        archive = self.project / ".tools/cache/runtime" / self._runtime_archive_name()
        archive.parent.mkdir(parents=True)
        with tarfile.open(archive, "w:gz") as bundle:
            member = tarfile.TarInfo("../escape")
            member.size = 1
            bundle.addfile(member, io.BytesIO(b"x"))
        name, url, _old_hash = self.manifest.read_text(encoding="utf-8").strip().split("|")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        self.manifest.write_text(f"{name}|{url}|{digest}\n", encoding="utf-8", newline="\n")
        completed = self._run()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn("Unsafe archive member: ../escape", completed.stdout + completed.stderr)
        self.assertFalse((self.project / "escape").exists())

    def test_missing_wheel_fails_by_filename(self) -> None:
        self._fake_runtime()
        completed = self._run()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(f"Missing wheel artifact: {self._first_wheel_name()}", completed.stdout + completed.stderr)

    def test_corrupt_wheel_fails_by_filename(self) -> None:
        self._fake_runtime()
        wheel = self.project / ".tools/cache/wheels/macos-x64" / self._first_wheel_name()
        wheel.parent.mkdir(parents=True)
        wheel.write_bytes(b"not the pinned wheel")
        completed = self._run()
        self.assertNotEqual(completed.returncode, 0)
        self.assertIn(f"Bad SHA-256 for {self._first_wheel_name()}", completed.stdout + completed.stderr)

    def test_scripts_and_status_do_not_claim_macos_runtime_pass(self) -> None:
        self.assertIn("macOS counterpart: NOT RUNTIME-VERIFIED", (ROOT / "setup.sh").read_text(encoding="utf-8"))
        status = (ROOT / "STATUS.md").read_text(encoding="utf-8")
        self.assertIn("Intel Mac and Apple Silicon | NOT RUN — not runtime-verified", status)


if __name__ == "__main__":
    unittest.main()
