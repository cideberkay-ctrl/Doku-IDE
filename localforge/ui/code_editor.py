"""Center Panel: Tabbed Python code editor with line numbers, syntax highlighting, and auto-indent."""

from __future__ import annotations

import keyword
from pathlib import Path

from PySide6.QtCore import QRect, QRegularExpression, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextDocument
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QTabWidget, QTextEdit, QWidget
from localforge.core.language_manager import LanguageManager


class PythonHighlighter(QSyntaxHighlighter):
    """Syntax highlighter for Python source files."""

    def __init__(self, document: QTextDocument) -> None:
        super().__init__(document)
        self.rules: list[tuple[QRegularExpression, QTextCharFormat]] = []

        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#cba6f7"))
        kw_fmt.setFontWeight(QFont.Weight.Bold)
        for kw in keyword.kwlist:
            self.rules.append((QRegularExpression(rf"\b{kw}\b"), kw_fmt))

        builtin_fmt = QTextCharFormat()
        builtin_fmt.setForeground(QColor("#89b4fa"))
        for b in ("print", "len", "range", "str", "int", "float", "list", "dict", "set", "tuple", "open", "isinstance", "super", "self"):
            self.rules.append((QRegularExpression(rf"\b{b}\b"), builtin_fmt))

        num_fmt = QTextCharFormat()
        num_fmt.setForeground(QColor("#fab387"))
        self.rules.append((QRegularExpression(r"\b[0-9]+(\.[0-9]+)?\b"), num_fmt))

        str_fmt = QTextCharFormat()
        str_fmt.setForeground(QColor("#a6e3a1"))
        self.rules.append((QRegularExpression(r'"[^"\\]*(\\.[^"\\]*)*"'), str_fmt))
        self.rules.append((QRegularExpression(r"'[^'\\]*(\\.[^'\\]*)*'"), str_fmt))

        comment_fmt = QTextCharFormat()
        comment_fmt.setForeground(QColor("#6c7086"))
        comment_fmt.setFontItalic(True)
        self.rules.append((QRegularExpression(r"#[^\n]*"), comment_fmt))

        def_fmt = QTextCharFormat()
        def_fmt.setForeground(QColor("#f9e2af"))
        self.rules.append((QRegularExpression(r"\b(?:def|class)\s+([A-Za-z_][A-Za-z0-9_]*)"), def_fmt))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self.rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                match = it.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)


class LineNumberArea(QWidget):
    """Gutter widget displaying line numbers for CodeEditor."""

    def __init__(self, editor: "CodeEditor") -> None:
        super().__init__(editor)
        self.code_editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.code_editor.line_number_area_width(), 0)

    def paintEvent(self, event) -> None:
        self.code_editor.line_number_area_paint_event(event)


class CodeEditor(QPlainTextEdit):
    """Single-file code editor with line numbers, current-line highlight, and auto-indent."""

    def __init__(self, file_path: Path | None = None, parent=None) -> None:
        super().__init__(parent)
        self.file_path = file_path
        self.is_dirty = False

        font = QFont("Consolas", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * 4)

        self.line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.textChanged.connect(self._on_text_changed)

        self.highlighter = PythonHighlighter(self.document())
        self.update_line_number_area_width(0)
        self.highlight_current_line()

    def _on_text_changed(self) -> None:
        self.is_dirty = True

    def line_number_area_width(self) -> int:
        digits = len(str(max(1, self.blockCount())))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def update_line_number_area_width(self, _) -> None:
        self.setViewportMargins(self.line_number_area_width(), 0, 0, 0)

    def update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self.line_number_area.scroll(0, dy)
        else:
            self.line_number_area.update(0, rect.y(), self.line_number_area.width(), rect.height())
        if rect.contains(self.viewport().rect()):
            self.update_line_number_area_width(0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        cr = self.contentsRect()
        self.line_number_area.setGeometry(
            QRect(cr.left(), cr.top(), self.line_number_area_width(), cr.height())
        )

    def line_number_area_paint_event(self, event) -> None:
        painter = QPainter(self.line_number_area)
        painter.fillRect(event.rect(), QColor("#181825"))

        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())

        while block.isValid() and top <= event.rect().bottom():
            if block.isVisible() and bottom >= event.rect().top():
                number = str(block_number + 1)
                painter.setPen(QColor("#6c7086"))
                painter.drawText(
                    0,
                    top,
                    self.line_number_area.width() - 4,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    number,
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def highlight_current_line(self) -> None:
        extra_selections = []
        if not self.isReadOnly():
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(255, 255, 255, 14))
            selection.format.setProperty(QTextCharFormat.Property.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            extra_selections.append(selection)
        self.setExtraSelections(extra_selections)

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Tab:
            self.insertPlainText("    ")
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            cursor = self.textCursor()
            line_text = cursor.block().text()
            indent = ""
            for ch in line_text:
                if ch in (" ", "\t"):
                    indent += ch
                else:
                    break
            if line_text.rstrip().endswith(":"):
                indent += "    "
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        super().keyPressEvent(event)


class EditorTabWidget(QTabWidget):
    """Center Panel: Tabbed code editor managing multiple open files."""

    active_file_changed = Signal(str)

    def __init__(self, parent=None, language_manager: LanguageManager | None = None) -> None:
        super().__init__(parent)
        self.language_manager = language_manager
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(lambda _lang: None)
        self.setTabsClosable(True)
        self.setMovable(True)
        self.tabCloseRequested.connect(self._close_tab)
        self.currentChanged.connect(self._on_current_changed)

    def open_file(self, path: str | Path) -> None:
        p = Path(path).resolve()
        for i in range(self.count()):
            ed = self.widget(i)
            if isinstance(ed, CodeEditor) and ed.file_path == p:
                self.setCurrentIndex(i)
                return

        try:
            content = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            QMessageBox.critical(self, self._tr("file_open_error"), str(exc))
            return

        editor = CodeEditor(file_path=p, parent=self)
        editor.setPlainText(content)
        editor.is_dirty = False
        idx = self.addTab(editor, p.name)
        self.setTabToolTip(idx, str(p))
        self.setCurrentIndex(idx)

    def save_current(self) -> bool:
        editor = self.currentWidget()
        if not isinstance(editor, CodeEditor) or editor.file_path is None:
            return False
        try:
            editor.file_path.write_text(editor.toPlainText(), encoding="utf-8")
            editor.is_dirty = False
            return True
        except OSError as exc:
            QMessageBox.critical(self, self._tr("save_error"), str(exc))
            return False

    def current_file_path(self) -> Path | None:
        editor = self.currentWidget()
        if isinstance(editor, CodeEditor):
            return editor.file_path
        return None

    def reload_open_files(self) -> None:
        """Reload contents of open tabs from disk (e.g., after AI applies changes)."""
        for i in range(self.count()):
            ed = self.widget(i)
            if isinstance(ed, CodeEditor) and ed.file_path and ed.file_path.exists():
                ed.setPlainText(ed.file_path.read_text(encoding="utf-8", errors="replace"))
                ed.is_dirty = False

    def _close_tab(self, index: int) -> None:
        ed = self.widget(index)
        if isinstance(ed, CodeEditor) and ed.is_dirty:
            reply = QMessageBox.question(
                self,
                self._tr("unsaved_changes"),
                self._tr("save_file_question", name=(ed.file_path.name if ed.file_path else self._tr("file_name_placeholder"))),
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No
                | QMessageBox.StandardButton.Cancel,
            )
            if reply == QMessageBox.StandardButton.Cancel:
                return
            if reply == QMessageBox.StandardButton.Yes:
                self.setCurrentIndex(index)
                self.save_current()
        self.removeTab(index)

    def _on_current_changed(self, index: int) -> None:
        ed = self.widget(index)
        if isinstance(ed, CodeEditor) and ed.file_path:
            self.active_file_changed.emit(str(ed.file_path))
        else:
            self.active_file_changed.emit("")

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(key, **values) if self.language_manager is not None else key.replace("_", " ").title()
