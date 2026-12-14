"""Diff Viewer widget for inspecting and accepting/rejecting AI file changes."""

from __future__ import annotations

import difflib

from PySide6.QtCore import Signal
from PySide6.QtGui import QColor, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class DiffViewerWidget(QWidget):
    """Displays unified diff of proposed AI changes with Accept / Reject controls."""

    accepted = Signal()
    rejected = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        self.header = QLabel("Dosya Değişiklikleri (Diff)")
        self.header.setObjectName("panelHeader")
        layout.addWidget(self.header)

        self.diff_edit = QPlainTextEdit(self)
        self.diff_edit.setReadOnly(True)
        layout.addWidget(self.diff_edit, 1)

        btn_row = QHBoxLayout()
        self.btn_accept = QPushButton("Değişiklikleri Onayla ve Uygula")
        self.btn_accept.setObjectName("primaryBtn")
        self.btn_reject = QPushButton("Reddet")
        self.btn_reject.setObjectName("dangerBtn")
        btn_row.addWidget(self.btn_accept)
        btn_row.addWidget(self.btn_reject)
        layout.addLayout(btn_row)

        self.btn_accept.clicked.connect(self.accepted.emit)
        self.btn_reject.clicked.connect(self.rejected.emit)

    def show_diff(self, summary: str, diffs: list[tuple[str, str, str]]) -> None:
        """Render unified diffs for [(path, old_text, new_text), ...]."""
        self.header.setText(f"Değişiklik Planı: {summary}")
        self.diff_edit.clear()
        cursor = self.diff_edit.textCursor()

        for path, old_text, new_text in diffs:
            self._append_line(cursor, f"=== {path} ===", "#89b4fa")
            diff_lines = difflib.unified_diff(
                old_text.splitlines(),
                new_text.splitlines(),
                fromfile=f"a/{path}",
                tofile=f"b/{path}",
                lineterm="",
            )
            has_lines = False
            for line in diff_lines:
                has_lines = True
                if line.startswith("+") and not line.startswith("+++"):
                    self._append_line(cursor, line, "#a6e3a1")
                elif line.startswith("-") and not line.startswith("---"):
                    self._append_line(cursor, line, "#f38ba8")
                elif line.startswith("@@"):
                    self._append_line(cursor, line, "#cba6f7")
                else:
                    self._append_line(cursor, line, "#cdd6f4")
            if not has_lines:
                self._append_line(cursor, "(İçerik değişikliği yok)", "#a6adc8")
            self._append_line(cursor, "", "#cdd6f4")

    @staticmethod
    def _append_line(cursor: QTextCursor, text: str, color_hex: str) -> None:
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color_hex))
        cursor.insertText(text + "\n", fmt)
