"""Terminal command controls, output stream, and operation history."""

from __future__ import annotations

import subprocess
import shutil
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from localforge.core.language_manager import LanguageManager
from localforge.core.security import is_dangerous_command


class CommandWorker(QThread):
    """Runs a PowerShell/Python command in a background thread."""

    output_ready = Signal(str, int)  # combined output, return code

    def __init__(
        self,
        command: str,
        cwd: Path | None,
        timeout_message: str,
        error_template: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.command = command
        self.cwd = cwd
        self.timeout_message = timeout_message
        self.error_template = error_template

    def run(self) -> None:
        try:
            shell = shutil.which("pwsh") or shutil.which("powershell")
            if not shell:
                self.output_ready.emit("PowerShell (pwsh or powershell) was not found.", -1)
                return
            proc = subprocess.run(
                [shell, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", self.command],
                cwd=str(self.cwd) if self.cwd else None,
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=120,
            )
            out = ""
            if proc.stdout:
                out += proc.stdout
            if proc.stderr:
                out += ("\n" if out else "") + proc.stderr
            self.output_ready.emit(out.strip(), proc.returncode)
        except subprocess.TimeoutExpired:
            self.output_ready.emit(self.timeout_message, -1)
        except Exception as exc:
            self.output_ready.emit(self.error_template.format(error=exc), -1)


class TerminalPanel(QWidget):
    """Command input and operation history; output is hosted once by MainWindow."""

    def __init__(self, parent=None, language_manager: LanguageManager | None = None) -> None:
        super().__init__(parent)
        self.project_root: Path | None = None
        self.worker: CommandWorker | None = None
        self.language_manager = language_manager
        self._build_ui()
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(key, **values) if self.language_manager is not None else key.replace("_", " ").title()

    def _retranslate(self, *_args) -> None:
        if not hasattr(self, "header"):
            return
        self.header.setText(self._tr("terminal_output").upper())
        self.btn_clear.setText(self._tr("clear"))
        self.cmd_input.setPlaceholderText(self._tr("command_placeholder"))
        self.btn_run_cmd.setText(self._tr("run"))

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        header_row = QHBoxLayout()
        self.header = QLabel("TERMİNAL VE ÇIKTI")
        self.header.setObjectName("panelHeader")
        header_row.addWidget(self.header)
        header_row.addStretch()
        self.btn_clear = QPushButton("Temizle")
        header_row.addWidget(self.btn_clear)
        layout.addLayout(header_row)

        font = QFont("Consolas", 10)
        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setFont(font)

        cmd_row = QHBoxLayout()
        self.cmd_input = QLineEdit()
        self.cmd_input.setPlaceholderText("Komut girin (ör. python main.py) ve Enter'a basın...")
        self.btn_run_cmd = QPushButton("Çalıştır")
        self.btn_run_cmd.setObjectName("primaryBtn")
        cmd_row.addWidget(self.cmd_input, 1)
        cmd_row.addWidget(self.btn_run_cmd)
        layout.addLayout(cmd_row)

        self.history_view = QPlainTextEdit()
        self.history_view.setReadOnly(True)
        self.history_view.setFont(font)
        self.history_view.setPlaceholderText(self._tr("operation_history"))
        layout.addWidget(self.history_view, 1)

        self.btn_clear.clicked.connect(self.output_view.clear)
        self.btn_run_cmd.clicked.connect(self._on_run_input)
        self.cmd_input.returnPressed.connect(self._on_run_input)

    def set_project_root(self, path: Path) -> None:
        self.project_root = path.resolve()

    def log_history(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.history_view.appendPlainText(f"[{ts}] {message}")

    def run_python_file(self, file_path: Path, python_exe: str = sys.executable) -> None:
        cmd = f'"{python_exe}" "{file_path}"'
        self.output_view.appendPlainText(f"\n> {cmd}")
        self.log_history(self._tr("python_started", name=file_path.name))
        self._execute(cmd)

    def _on_run_input(self) -> None:
        cmd = self.cmd_input.text().strip()
        if not cmd:
            return
        if is_dangerous_command(cmd):
            reply = QMessageBox.warning(
                self,
                self._tr("dangerous_command_title"),
                self._tr("dangerous_command_question", command=cmd),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.log_history(self._tr("dangerous_command_blocked", command=cmd))
                return
        self.cmd_input.clear()
        self.output_view.appendPlainText(f"\n> {cmd}")
        self.log_history(self._tr("command_run", command=cmd))
        self._execute(cmd)

    def _execute(self, cmd: str) -> None:
        if self.worker and self.worker.isRunning():
            self.output_view.appendPlainText(self._tr("command_running_warning"))
            return
        self.worker = CommandWorker(
            cmd,
            self.project_root,
            self._tr("command_timeout"),
            self._tr("command_error", error="{error}"),
            self,
        )
        self.worker.output_ready.connect(self._on_command_finished)
        self.worker.start()

    def _on_command_finished(self, output: str, return_code: int) -> None:
        if output:
            self.output_view.appendPlainText(output)
        self.output_view.appendPlainText(self._tr("exit_code", code=return_code))
