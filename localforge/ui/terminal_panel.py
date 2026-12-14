"""Bottom Panel: Terminal, Python runner output, error messages, and operation history."""

from __future__ import annotations

import subprocess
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
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from localforge.core.security import is_dangerous_command


class CommandWorker(QThread):
    """Runs a shell/Python command in a background thread."""

    output_ready = Signal(str, int)  # combined output, return code

    def __init__(self, command: str, cwd: Path | None, parent=None) -> None:
        super().__init__(parent)
        self.command = command
        self.cwd = cwd

    def run(self) -> None:
        try:
            proc = subprocess.run(
                self.command,
                cwd=str(self.cwd) if self.cwd else None,
                shell=True,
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
            self.output_ready.emit("Komut zaman aşımına uğradı (120s).", -1)
        except Exception as exc:
            self.output_ready.emit(f"Komut çalıştırma hatası: {exc}", -1)


class TerminalPanel(QWidget):
    """Bottom panel with Terminal/Output tab and Operation History tab."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.project_root: Path | None = None
        self.worker: CommandWorker | None = None
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(4)

        header_row = QHBoxLayout()
        header = QLabel("TERMİNAL VE ÇIKTI")
        header.setObjectName("panelHeader")
        header_row.addWidget(header)
        header_row.addStretch()
        self.btn_clear = QPushButton("Temizle")
        header_row.addWidget(self.btn_clear)
        layout.addLayout(header_row)

        self.tabs = QTabWidget()
        font = QFont("Consolas", 10)

        # Tab 1: Terminal
        term_widget = QWidget()
        term_layout = QVBoxLayout(term_widget)
        term_layout.setContentsMargins(4, 4, 4, 4)

        self.output_view = QPlainTextEdit()
        self.output_view.setReadOnly(True)
        self.output_view.setFont(font)
        term_layout.addWidget(self.output_view, 1)

        cmd_row = QHBoxLayout()
        self.cmd_input = QLineEdit()
        self.cmd_input.setPlaceholderText("Komut girin (ör. python main.py) ve Enter'a basın...")
        self.btn_run_cmd = QPushButton("Çalıştır")
        self.btn_run_cmd.setObjectName("primaryBtn")
        cmd_row.addWidget(self.cmd_input, 1)
        cmd_row.addWidget(self.btn_run_cmd)
        term_layout.addLayout(cmd_row)

        self.tabs.addTab(term_widget, "Terminal / Çıktı")

        # Tab 2: Operation History
        self.history_view = QPlainTextEdit()
        self.history_view.setReadOnly(True)
        self.history_view.setFont(font)
        self.tabs.addTab(self.history_view, "İşlem Geçmişi")

        layout.addWidget(self.tabs, 1)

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
        self.log_history(f"Python çalıştırıldı: {file_path.name}")
        self._execute(cmd)

    def _on_run_input(self) -> None:
        cmd = self.cmd_input.text().strip()
        if not cmd:
            return
        if is_dangerous_command(cmd):
            reply = QMessageBox.warning(
                self,
                "Tehlikeli Komut Onayı",
                f"Bu komut sisteme zarar verebilir:\n\n{cmd}\n\nYine de çalıştırılsın mı?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                self.log_history(f"Tehlikeli komut engellendi: {cmd}")
                return
        self.cmd_input.clear()
        self.output_view.appendPlainText(f"\n> {cmd}")
        self.log_history(f"Komut: {cmd}")
        self._execute(cmd)

    def _execute(self, cmd: str) -> None:
        if self.worker and self.worker.isRunning():
            self.output_view.appendPlainText("[Uyarı] Önceki komut henüz tamamlanmadı.")
            return
        self.worker = CommandWorker(cmd, self.project_root, self)
        self.worker.output_ready.connect(self._on_command_finished)
        self.worker.start()

    def _on_command_finished(self, output: str, return_code: int) -> None:
        if output:
            self.output_view.appendPlainText(output)
        self.output_view.appendPlainText(f"[Çıkış kodu: {return_code}]")
