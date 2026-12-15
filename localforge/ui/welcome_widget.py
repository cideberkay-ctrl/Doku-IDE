"""Premium first-run and empty-project welcome surface."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QLineEdit, QPushButton, QVBoxLayout, QWidget,
)


class WelcomeWidget(QWidget):
    open_project_requested = Signal()
    new_project_requested = Signal()
    open_file_requested = Signal()
    new_file_requested = Signal()
    ai_task_requested = Signal(str)
    recent_project_requested = Signal(str)

    def __init__(self, language_manager=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.language_manager = language_manager
        root = QHBoxLayout(self)
        root.setContentsMargins(64, 48, 64, 48)
        root.setSpacing(48)

        left = QVBoxLayout()
        left.setSpacing(10)
        logo = QLabel()
        logo.setFixedSize(96, 96)
        pixmap = QPixmap(str(Path(__file__).resolve().parents[2] / "icons/app/logo.png"))
        if not pixmap.isNull():
            logo.setPixmap(pixmap.scaled(
                96, 96,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ))
        left.addWidget(logo)

        self.title = QLabel("LocalForge")
        self.title.setObjectName("welcomeTitle")
        left.addWidget(self.title)
        self.subtitle = QLabel("Professional local AI development workspace")
        self.subtitle.setObjectName("welcomeSubtitle")
        left.addWidget(self.subtitle)

        left.addSpacing(18)
        self.new_button = QPushButton()
        self.new_button.setObjectName("primaryBtn")
        self.new_button.setFixedHeight(42)
        self.new_button.clicked.connect(self.new_project_requested.emit)
        left.addWidget(self.new_button)

        self.open_button = QPushButton()
        self.open_button.setFixedHeight(42)
        self.open_button.clicked.connect(self.open_project_requested.emit)
        left.addWidget(self.open_button)

        file_actions = QHBoxLayout()
        self.new_file_button = QPushButton()
        self.new_file_button.clicked.connect(self.new_file_requested.emit)
        self.open_file_button = QPushButton()
        self.open_file_button.clicked.connect(self.open_file_requested.emit)
        file_actions.addWidget(self.new_file_button)
        file_actions.addWidget(self.open_file_button)
        left.addLayout(file_actions)

        self.quick_ai_input = QLineEdit()
        self.quick_ai_input.setObjectName("welcomeQuickAI")
        self.quick_ai_input.returnPressed.connect(self._submit_ai_task)
        left.addWidget(self.quick_ai_input)
        self.quick_ai_button = QPushButton()
        self.quick_ai_button.setObjectName("primaryBtn")
        self.quick_ai_button.clicked.connect(self._submit_ai_task)
        left.addWidget(self.quick_ai_button)
        left.addStretch()
        root.addLayout(left, 2)

        right = QVBoxLayout()
        right.setSpacing(12)
        self.recent_title = QLabel()
        self.recent_title.setObjectName("panelHeader")
        right.addWidget(self.recent_title)

        self.recent_list = QListWidget()
        self.recent_list.setObjectName("recentProjects")
        self.recent_list.itemDoubleClicked.connect(self._open_recent)
        right.addWidget(self.recent_list, 1)

        self.shortcuts_title = QLabel()
        self.shortcuts_title.setObjectName("panelHeader")
        right.addWidget(self.shortcuts_title)

        shortcuts = QFrame()
        shortcuts.setObjectName("shortcutCard")
        shortcut_layout = QVBoxLayout(shortcuts)
        shortcut_layout.setContentsMargins(16, 14, 16, 14)
        self.shortcut_open = QLabel("Open Project  ·  Ctrl+O")
        self.shortcut_save = QLabel("Save  ·  Ctrl+S")
        self.shortcut_run = QLabel("Run  ·  F5")
        shortcut_layout.addWidget(self.shortcut_open)
        shortcut_layout.addWidget(self.shortcut_save)
        shortcut_layout.addWidget(self.shortcut_run)
        right.addWidget(shortcuts)
        root.addLayout(right, 3)

        if language_manager is not None:
            language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    def _tr(self, key: str, **values) -> str:
        if self.language_manager is not None:
            return self.language_manager.tr(key, **values)
        return key.replace("_", " ").title()

    def _retranslate(self, *_args) -> None:
        self.subtitle.setText(self._tr("welcome_subtitle"))
        self.new_button.setText(self._tr("new_project"))
        self.open_button.setText(self._tr("open_project_short"))
        self.new_file_button.setText(self._tr("new_file"))
        self.open_file_button.setText(self._tr("open_file"))
        self.quick_ai_input.setPlaceholderText(self._tr("quick_ai_placeholder"))
        self.quick_ai_button.setText(self._tr("quick_ai_submit"))
        self.recent_title.setText(self._tr("recent_projects"))
        self.shortcuts_title.setText(self._tr("shortcuts"))
        self.shortcut_open.setText(self._tr("shortcut_open_project"))
        self.shortcut_save.setText(self._tr("shortcut_save"))
        self.shortcut_run.setText(self._tr("shortcut_run"))

    def set_recent_projects(self, paths: list[str]) -> None:
        self.recent_list.clear()
        if not paths:
            item = QListWidgetItem(self._tr("no_recent_projects"))
            item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self.recent_list.addItem(item)
            return
        for path in paths:
            item = QListWidgetItem(path)
            item.setData(32, path)
            self.recent_list.addItem(item)

    def _open_recent(self, item: QListWidgetItem) -> None:
        path = item.data(32)
        if isinstance(path, str):
            self.recent_project_requested.emit(path)

    def _submit_ai_task(self) -> None:
        prompt = self.quick_ai_input.text().strip()
        if prompt:
            self.ai_task_requested.emit(prompt)
            self.quick_ai_input.clear()
