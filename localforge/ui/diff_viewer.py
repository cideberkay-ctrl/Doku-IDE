"""Visual approval and real-diff review widget for AI-proposed changes."""

from __future__ import annotations

import difflib
import html
from typing import Any

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from localforge.core.language_manager import LanguageManager
from localforge.ui.markdown_chat_view import _highlight_code


class DiffViewerWidget(QWidget):
    """Displays unified/side-by-side diffs and explicit review controls."""

    accepted = Signal()
    rejected = Signal()
    action_accepted = Signal(int)
    action_rejected = Signal(int)

    def __init__(self, parent: QWidget | None = None, language_manager: LanguageManager | None = None) -> None:
        super().__init__(parent)
        self.language_manager = language_manager
        self._files: list[dict[str, Any]] = []
        self._summary = ""
        self._mode = "unified"
        self._show_context = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(7)
        self.header = QLabel()
        self.header.setObjectName("panelHeader")
        layout.addWidget(self.header)

        top_row = QHBoxLayout()
        self.file_selector = QComboBox(self)
        self.file_selector.currentIndexChanged.connect(self._render_current)
        top_row.addWidget(self.file_selector, 1)
        self.stats_label = QLabel(self)
        self.stats_label.setObjectName("diffStats")
        top_row.addWidget(self.stats_label)
        layout.addLayout(top_row)

        controls = QHBoxLayout()
        self.unified_button = QPushButton()
        self.side_by_side_button = QPushButton()
        self.context_check = QCheckBox()
        self.unified_button.clicked.connect(lambda: self._set_mode("unified"))
        self.side_by_side_button.clicked.connect(lambda: self._set_mode("side"))
        self.context_check.toggled.connect(self._set_context)
        controls.addWidget(self.unified_button)
        controls.addWidget(self.side_by_side_button)
        controls.addWidget(self.context_check)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.views = QStackedWidget(self)
        self.unified_view = QTextBrowser(self)
        self.unified_view.setOpenExternalLinks(True)
        self.unified_view.setObjectName("unifiedDiffView")
        self.side_view = QTableWidget(self)
        self.side_view.setColumnCount(4)
        self.side_view.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.side_view.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self.side_view.verticalHeader().hide()
        header = self.side_view.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self.views.addWidget(self.unified_view)
        self.views.addWidget(self.side_view)
        layout.addWidget(self.views, 1)

        buttons = QHBoxLayout()
        self.btn_accept_one = QPushButton()
        self.btn_reject_one = QPushButton()
        self.btn_accept = QPushButton()
        self.btn_accept.setObjectName("primaryBtn")
        self.btn_reject = QPushButton()
        self.btn_reject.setObjectName("dangerBtn")
        buttons.addWidget(self.btn_accept_one)
        buttons.addWidget(self.btn_reject_one)
        buttons.addStretch(1)
        buttons.addWidget(self.btn_accept)
        buttons.addWidget(self.btn_reject)
        layout.addLayout(buttons)

        self.btn_accept.clicked.connect(self.accepted.emit)
        self.btn_reject.clicked.connect(self.rejected.emit)
        self.btn_accept_one.clicked.connect(self._accept_current)
        self.btn_reject_one.clicked.connect(self._reject_current)
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    def _tr(self, key: str, **values: Any) -> str:
        if self.language_manager is not None:
            return self.language_manager.tr(key, **values)
        return key.replace("_", " ").title()

    def _retranslate(self, *_args) -> None:
        self.unified_button.setText(self._tr("unified_diff"))
        self.side_by_side_button.setText(self._tr("side_by_side_diff"))
        self.context_check.setText(self._tr("expand_context"))
        self.btn_accept_one.setText(self._tr("approve_file"))
        self.btn_reject_one.setText(self._tr("reject_file"))
        self.btn_accept.setText(self._tr("approve_all"))
        self.btn_reject.setText(self._tr("reject_all"))
        self._render_current()

    def show_diff(self, summary: str, diffs: list[Any]) -> None:
        """Accept current dictionaries or legacy (path, old, new) tuples."""
        self._summary = summary
        self._files = []
        for item in diffs:
            if isinstance(item, dict):
                self._files.append(dict(item))
            elif isinstance(item, (tuple, list)) and len(item) >= 3:
                self._files.append({
                    "path": str(item[0]), "old_text": str(item[1]),
                    "new_text": str(item[2]), "action": "edit_file",
                    "destination": "",
                })
        self.file_selector.blockSignals(True)
        self.file_selector.clear()
        for item in self._files:
            path = str(item.get("path", ""))
            destination = str(item.get("destination", ""))
            self.file_selector.addItem(f"{path}  →  {destination}" if destination else path)
        self.file_selector.blockSignals(False)
        self.file_selector.setCurrentIndex(0 if self._files else -1)
        self._render_current()

    def set_current_file(self, index: int) -> None:
        if 0 <= index < self.file_selector.count():
            self.file_selector.setCurrentIndex(index)

    @staticmethod
    def diff_counts(old_text: str, new_text: str) -> tuple[int, int]:
        additions = deletions = 0
        matcher = difflib.SequenceMatcher(a=old_text.splitlines(), b=new_text.splitlines())
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag in ("replace", "insert"):
                additions += j2 - j1
            if tag in ("replace", "delete"):
                deletions += i2 - i1
        return additions, deletions

    def _set_mode(self, mode: str) -> None:
        self._mode = mode
        self.views.setCurrentWidget(self.unified_view if mode == "unified" else self.side_view)
        self._render_current()

    def _set_context(self, checked: bool) -> None:
        self._show_context = checked
        self._render_current()

    def _accept_current(self) -> None:
        if self.file_selector.currentIndex() >= 0:
            self.action_accepted.emit(self.file_selector.currentIndex())

    def _reject_current(self) -> None:
        if self.file_selector.currentIndex() >= 0:
            self.action_rejected.emit(self.file_selector.currentIndex())

    def _render_current(self, *_args) -> None:
        index = self.file_selector.currentIndex()
        self.header.setText(self._tr("change_plan", summary=self._summary) if self._summary else self._tr("diff_header"))
        if index < 0 or index >= len(self._files):
            self.unified_view.clear()
            self.side_view.setRowCount(0)
            self.stats_label.clear()
            return
        item = self._files[index]
        old_text = str(item.get("old_text", ""))
        new_text = str(item.get("new_text", ""))
        additions, deletions = self.diff_counts(old_text, new_text)
        self.stats_label.setText(self._tr("diff_stats", additions=additions, deletions=deletions))
        self._render_unified(item, old_text, new_text)
        self._render_side_by_side(old_text, new_text)

    def _render_unified(self, item: dict[str, Any], old_text: str, new_text: str) -> None:
        path = str(item.get("path", ""))
        context = 10**9 if self._show_context else 3
        lines = list(difflib.unified_diff(
            old_text.splitlines(), new_text.splitlines(),
            fromfile=f"a/{path}", tofile=f"b/{path}",
            lineterm="", n=context,
        ))
        html_lines = []
        old_line = new_line = 0
        for line in lines:
            escaped = html.escape(line)
            if line.startswith("+++") or line.startswith("---"):
                html_lines.append(f'<div class="file-name">{escaped}</div>')
            elif line.startswith("@@"):
                html_lines.append(f'<div class="hunk">{escaped}</div>')
                try:
                    old_line = int(line.split("-")[1].split(",")[0]) - 1
                    new_line = int(line.split("+")[1].split(",")[0]) - 1
                except (IndexError, ValueError):
                    old_line = new_line = 0
            else:
                kind = "same"
                if line.startswith("+"):
                    kind = "added"
                    new_line += 1
                elif line.startswith("-"):
                    kind = "removed"
                    old_line += 1
                else:
                    old_line += 1
                    new_line += 1
                number = old_line if kind == "removed" else new_line
                prefix = line[:1] if line else " "
                code = line[1:] if line else ""
                highlighted = _highlight_code(code, path.rsplit(".", 1)[-1])
                html_lines.append(
                    f'<div class="{kind}"><span class="ln">{number:>4}</span>'
                    f'<span class="mark">{html.escape(prefix)}</span>{highlighted}</div>'
                )
        self.unified_view.setHtml(
            '<style>body{background:#08111F;color:#D6E1EF;font-family:Consolas,monospace;font-size:10pt}'
            '.added{background:#153126;color:#B5E4C3}.removed{background:#38252B;color:#E6B1B6}'
            '.hunk{color:#8DDCFF;background:#102838}.file-name{color:#91A2B8;font-weight:bold}'
            '.ln{color:#71839A;display:inline-block;width:4em;margin-right:8px}.mark{display:inline-block;width:1em}'
            '.tok-keyword{color:#7DD3FC}.tok-string{color:#A7DCA0}.tok-number{color:#D6A8FF}.tok-comment{color:#8395AA}'
            '</style><body>' + "".join(html_lines) + "</body>"
        )

    def _render_side_by_side(self, old_text: str, new_text: str) -> None:
        old_lines, new_lines = old_text.splitlines(), new_text.splitlines()
        matcher = difflib.SequenceMatcher(a=old_lines, b=new_lines)
        rows: list[tuple[int | None, str, int | None, str, str]] = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                equal_count = i2 - i1
                visible_indices = list(range(i1, i2))
                if not self._show_context and equal_count > 4:
                    visible_indices = list(range(i1, i1 + 2)) + list(range(i2 - 2, i2))
                for old_index in visible_indices:
                    new_index = j1 + old_index - i1
                    rows.append((old_index + 1, old_lines[old_index], new_index + 1, new_lines[new_index], "same"))
                if not self._show_context and equal_count > 4:
                    hidden = equal_count - 4
                    rows.insert(len(rows) - 2, (None, self._tr("unchanged_hidden", count=hidden), None, "", "hidden"))
                continue
            old_chunk = list(range(i1, i2))
            new_chunk = list(range(j1, j2))
            for offset in range(max(len(old_chunk), len(new_chunk))):
                old_index = old_chunk[offset] if offset < len(old_chunk) else None
                new_index = new_chunk[offset] if offset < len(new_chunk) else None
                rows.append((
                    old_index + 1 if old_index is not None else None,
                    old_lines[old_index] if old_index is not None else "",
                    new_index + 1 if new_index is not None else None,
                    new_lines[new_index] if new_index is not None else "",
                    tag,
                ))
        self.side_view.setRowCount(len(rows))
        colors = {"insert": "#153126", "delete": "#38252B", "replace": "#233247", "hidden": "#102838", "same": "#08111F"}
        for row, values in enumerate(rows):
            color = QColor(colors.get(values[4], colors["same"]))
            for column, value in enumerate(values[:4]):
                cell = QTableWidgetItem("" if value is None else str(value))
                cell.setFlags(Qt.ItemFlag.ItemIsEnabled)
                cell.setBackground(color)
                if column in (0, 2):
                    cell.setForeground(QColor("#71839A"))
                self.side_view.setItem(row, column, cell)

    def showEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().showEvent(event)
        if self._files and self._mode == "side":
            self.views.setCurrentWidget(self.side_view)
