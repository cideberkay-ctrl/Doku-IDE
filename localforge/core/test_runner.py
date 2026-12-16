"""Real Python test discovery and execution service."""

from __future__ import annotations

import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TestCase:
    nodeid: str
    path: Path
    framework: str


@dataclass
class TestRunResult:
    command: list[str]
    return_code: int
    output: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0

    @property
    def succeeded(self) -> bool:
        return self.return_code == 0


class TestRunner:
    def __init__(self, project_root: Path, python_executable: str | None = None) -> None:
        self.project_root = project_root.resolve()
        if not self.project_root.exists() or not self.project_root.is_dir():
            raise ValueError(f"Project root does not exist or is not a directory: {self.project_root}")
        self.python_executable = python_executable or sys.executable
        self._process: subprocess.Popen[str] | None = None

    def discover(self) -> list[TestCase]:
        cases: list[TestCase] = []
        for path in sorted(self.project_root.rglob("*.py")):
            if any(part in {".git", ".venv", "venv", "__pycache__", "node_modules", "dist", "build"} for part in path.parts):
                continue
            if not (path.name.startswith("test") or path.name.endswith("_test.py")):
                continue
            cases.append(TestCase(str(path.relative_to(self.project_root)), path, "python"))
        return cases

    def run(self, target: str | None = None, timeout: int = 600) -> TestRunResult:
        target_path = target or "."
        command = [self.python_executable, "-m", "pytest", "-q", target_path]
        try:
            self._process = subprocess.Popen(command, cwd=self.project_root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")
            stdout, stderr = self._process.communicate(timeout=timeout)
            return_code = self._process.returncode
            self._process = None
            output = (stdout + ("\n" if stdout and stderr else "") + stderr).strip()
            passed = self._count(output, r"(\d+) passed")
            failed = self._count(output, r"(\d+) failed")
            skipped = self._count(output, r"(\d+) skipped")
            errors = self._count(output, r"(\d+) error")
            return TestRunResult(command, return_code, output, passed, failed, skipped, errors)
        except subprocess.TimeoutExpired as exc:
            if self._process is not None:
                self._process.kill()
                self._process = None
            output = (exc.stdout or "") + "\nTest run timed out."
            return TestRunResult(command, -1, output, errors=1)
        except OSError as exc:
            return TestRunResult(command, -1, f"Could not start test runner: {exc}", errors=1)

    def cancel(self) -> bool:
        """Terminate the currently running test process, if any."""
        if self._process is None or self._process.poll() is not None:
            return False
        self._process.terminate()
        return True

    @staticmethod
    def _count(output: str, pattern: str) -> int:
        match = re.search(pattern, output, re.IGNORECASE)
        return int(match.group(1)) if match else 0
