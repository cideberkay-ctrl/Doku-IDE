"""Center Panel: Tabbed Python code editor with line numbers, syntax highlighting, and auto-indent."""

from __future__ import annotations

import keyword
import json
import re
import os
from pathlib import Path

from PySide6.QtCore import QRect, QRegularExpression, QSize, Qt, Signal, QStringListModel
from PySide6.QtGui import QColor, QFont, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextDocument, QTextCursor, QKeyEvent
from PySide6.QtWidgets import QMessageBox, QPlainTextEdit, QTabWidget, QTextEdit, QWidget, QCompleter
from localforge.core.language_manager import LanguageManager


LANGUAGE_KEYWORDS = {
    "python": keyword.kwlist,
    "javascript": "const let var function class return if else for while import from export async await new this throw try catch true false null undefined".split(),
    "typescript": "const let var function class interface type return if else for while import from export async await new this throw try catch true false null undefined public private readonly".split(),
    "html": "html head body div span script style class id href src form input button title meta link".split(),
    "css": "color background display position margin padding width height font border flex grid transform transition".split(),
    "json": "true false null".split(),
    "xml": "xml version encoding".split(),
    "markdown": [],
    "c": "int char float double void struct enum typedef const static return if else for while switch case break include define NULL true false".split(),
    "cpp": "int char float double void class struct namespace template auto const static return if else for while switch case break include define nullptr public private protected".split(),
    "java": "class interface package import public private protected static final void int boolean new return if else for while try catch throw extends implements true false null".split(),
    "csharp": "class namespace using public private protected static void int bool string new return if else for while try catch throw true false null".split(),
    "rust": "fn let mut struct enum impl trait pub use mod match if else for while loop return true false None Some".split(),
    "go": "package import func var const type struct interface return if else for range go defer chan true false nil".split(),
    "sql": "select from where insert into update delete create alter drop table join left right inner outer group by order having and or not null as distinct".split(),
    "yaml": "true false null yes no".split(),
    "toml": "true false".split(),
    "bash": "if then else fi for in do done function case esac export local true false".split(),
    "powershell": "function param begin process end foreach for while if else switch try catch finally return class using true false null".split(),
}

EXTENSION_LANGUAGE = {
    ".py": "python", ".js": "javascript", ".jsx": "javascript", ".ts": "typescript", ".tsx": "typescript",
    ".html": "html", ".htm": "html", ".css": "css", ".json": "json", ".xml": "xml", ".md": "markdown",
    ".c": "c", ".h": "c", ".cpp": "cpp", ".cc": "cpp", ".java": "java", ".cs": "csharp", ".rs": "rust",
    ".go": "go", ".sql": "sql", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".sh": "bash", ".ps1": "powershell",
}


class MultiLanguageHighlighter(QSyntaxHighlighter):
    """Native Qt highlighter with safe plain-text fallback for unknown files."""

    def __init__(self, document: QTextDocument, language: str = "python") -> None:
        super().__init__(document)
        self.language = language
        self.rules: list[tuple[QRegularExpression, QTextCharFormat]] = []

        kw_fmt = QTextCharFormat()
        kw_fmt.setForeground(QColor("#cba6f7"))
        kw_fmt.setFontWeight(QFont.Weight.Bold)
        for kw in LANGUAGE_KEYWORDS.get(language, []):
            self.rules.append((QRegularExpression(rf"\b{kw}\b"), kw_fmt))

        builtin_fmt = QTextCharFormat()
        builtin_fmt.setForeground(QColor("#89b4fa"))
        for b in ("print", "len", "range", "str", "int", "float", "list", "dict", "set", "tuple", "open", "isinstance", "super", "self", "console", "printf", "println"):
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
        comment_pattern = r"//[^\n]*|#[^\n]*" if language not in {"html", "xml", "css"} else r"<!--[^>]*-->|/\*[^*]*\*/"
        self.rules.append((QRegularExpression(comment_pattern), comment_fmt))

        def_fmt = QTextCharFormat()
        def_fmt.setForeground(QColor("#f9e2af"))
        self.rules.append((QRegularExpression(r"\b(?:def|class|function|fn|func)\s+([A-Za-z_][A-Za-z0-9_]*)"), def_fmt))

    def highlightBlock(self, text: str) -> None:
        for pattern, fmt in self.rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                match = it.next()
                self.setFormat(match.capturedStart(), match.capturedLength(), fmt)


PythonHighlighter = MultiLanguageHighlighter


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
        self.encoding = "utf-8"
        self.line_ending = "\r\n" if file_path and file_path.exists() and b"\r\n" in file_path.read_bytes()[:200000] else "\n"
        self.language = EXTENSION_LANGUAGE.get(file_path.suffix.lower(), "plain") if file_path else "plain"

        font = QFont("Consolas", 11)
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.tab_width = 4
        self.use_spaces = True
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * self.tab_width)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)

        self.line_number_area = LineNumberArea(self)
        self.blockCountChanged.connect(self.update_line_number_area_width)
        self.updateRequest.connect(self.update_line_number_area)
        self.cursorPositionChanged.connect(self.highlight_current_line)
        self.textChanged.connect(self._on_text_changed)

        self.highlighter = MultiLanguageHighlighter(self.document(), self.language)
        self.completer = QCompleter(self)
        self.completer.setWidget(self)
        self.completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self.completer.activated.connect(self._insert_completion)
        self._update_completion_words()
        self.update_line_number_area_width(0)
        self.highlight_current_line()

    def _on_text_changed(self) -> None:
        self.is_dirty = True
        self._update_completion_words()
        self._update_tab_label()

    def _update_completion_words(self) -> None:
        words = set(LANGUAGE_KEYWORDS.get(self.language, []))
        words.update(re.findall(r"[A-Za-z_][A-Za-z0-9_]{2,}", self.toPlainText()))
        self.completer.setModel(QStringListModel(sorted(words), self.completer))

    def _update_tab_label(self) -> None:
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QTabWidget):
            parent = parent.parentWidget()
        if isinstance(parent, QTabWidget):
            index = parent.indexOf(self)
            if index >= 0:
                title = self.file_path.name if self.file_path else "Untitled"
                parent.setTabText(index, ("● " if self.is_dirty else "") + title)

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
        cursor = self.textCursor()
        if not cursor.hasSelection() and cursor.position() > 0:
            text = self.toPlainText()
            pos = cursor.position()
            pairs = {"(": ")", "[": "]", "{": "}"}
            match_pos = None
            if pos < len(text) and text[pos] in pairs:
                match_pos = text.find(pairs[text[pos]], pos + 1)
            elif text[pos - 1] in ")]}" and (match := text.rfind({")": "(", "]": "[", "}": "{"}[text[pos - 1]], 0, pos - 1)) >= 0:
                match_pos = match
                pos -= 1
            if match_pos is not None and match_pos >= 0:
                for location in (pos, match_pos):
                    selection = QTextEdit.ExtraSelection()
                    selection.format.setBackground(QColor("#285b70"))
                    selection.format.setForeground(QColor("#ffffff"))
                    selection.cursor = self.textCursor()
                    selection.cursor.setPosition(location)
                    selection.cursor.movePosition(QTextCursor.MoveOperation.Right, QTextCursor.MoveMode.KeepAnchor)
                    extra_selections.append(selection)
        self.setExtraSelections(extra_selections)

    def find_text(self, query: str, backwards: bool = False, case_sensitive: bool = False, whole_word: bool = False, regex: bool = False) -> bool:
        if not query:
            return False
        flags = QTextDocument.FindFlag.FindBackward if backwards else QTextDocument.FindFlag(0)
        if case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        if whole_word:
            flags |= QTextDocument.FindFlag.FindWholeWords
        if regex:
            from PySide6.QtCore import QRegularExpression
            return bool(self.find(QRegularExpression(query), flags))
        return bool(self.find(query, flags))

    def replace_current(self, replacement: str) -> bool:
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return False
        cursor.insertText(replacement)
        self.setTextCursor(cursor)
        return True

    def replace_all(self, query: str, replacement: str, case_sensitive: bool = False, regex: bool = False) -> int:
        if not query:
            return 0
        text = self.toPlainText()
        if regex:
            flags = 0 if case_sensitive else re.IGNORECASE
            new_text, count = re.subn(query, replacement, text, flags=flags)
        else:
            if case_sensitive:
                count = text.count(query)
                new_text = text.replace(query, replacement)
            else:
                pattern = re.compile(re.escape(query), re.IGNORECASE)
                new_text, count = pattern.subn(replacement, text)
        if count:
            self.setPlainText(new_text)
        return count

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Tab:
            self.insertPlainText(" " * self.tab_width if self.use_spaces else "\t")
            return
        if event.key() in (Qt.Key.Key_ParenLeft, Qt.Key.Key_BracketLeft, Qt.Key.Key_BraceLeft, Qt.Key.Key_QuoteDbl, Qt.Key.Key_Apostrophe):
            closing = {Qt.Key.Key_ParenLeft: ")", Qt.Key.Key_BracketLeft: "]", Qt.Key.Key_BraceLeft: "}", Qt.Key.Key_QuoteDbl: '"', Qt.Key.Key_Apostrophe: "'"}[event.key()]
            cursor = self.textCursor()
            cursor.insertText(event.text() + closing)
            cursor.movePosition(QTextCursor.MoveOperation.Left)
            self.setTextCursor(cursor)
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
                indent += " " * self.tab_width
            super().keyPressEvent(event)
            self.insertPlainText(indent)
            return
        super().keyPressEvent(event)
        if event.key() == Qt.Key.Key_Escape and self.completer.popup().isVisible():
            self.completer.popup().hide()
            return
        if event.text().isalnum() or event.text() in "_.":
            prefix = self._completion_prefix()
            if len(prefix) >= 2:
                self.completer.setCompletionPrefix(prefix)
                self.completer.complete(self.cursorRect())

    def _completion_prefix(self) -> str:
        cursor = self.textCursor()
        text = cursor.block().text()[:cursor.positionInBlock()]
        match = re.search(r"[A-Za-z_][A-Za-z0-9_]*$", text)
        return match.group(0) if match else ""

    def _insert_completion(self, completion: str) -> None:
        prefix = self._completion_prefix()
        cursor = self.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.Left, QTextCursor.MoveMode.KeepAnchor, len(prefix))
        cursor.insertText(completion)
        self.setTextCursor(cursor)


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
            raw = p.read_bytes()
            encoding = "utf-8-sig"
            try:
                content = raw.decode(encoding)
            except UnicodeDecodeError:
                encoding = "cp1252"
                content = raw.decode(encoding, errors="replace")
        except OSError as exc:
            QMessageBox.critical(self, self._tr("file_open_error"), str(exc))
            return

        editor = CodeEditor(file_path=p, parent=self)
        editor.encoding = encoding
        editor.line_ending = "\r\n" if b"\r\n" in raw else "\n"
        if editor.line_ending == "\r\n":
            content = content.replace("\r\n", "\n")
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
            content = editor.toPlainText()
            if editor.line_ending == "\r\n":
                content = content.replace("\n", "\r\n")
            editor.file_path.write_bytes(content.encode(editor.encoding or "utf-8"))
            editor.is_dirty = False
            editor._update_tab_label()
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
