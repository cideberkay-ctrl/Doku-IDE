"""Premium narrow activity navigation bar for LocalForge IDE."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QPushButton, QVBoxLayout, QWidget


class ActivityButton(QPushButton):
    def __init__(self, key: str, label_key: str, icon_path: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key = key
        self.label_key = label_key
        self.setCheckable(True)
        self.setFixedSize(48, 48)
        renderer = QSvgRenderer(icon_path)
        if renderer.isValid():
            pixmap = QPixmap(24, 24)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter)
            painter.end()
            self.setIcon(QIcon(pixmap))
        else:
            self.setText(label_key[:1].upper())
        self.setIconSize(QSize(20, 20))
        self.setObjectName("activityButton")


class ActivityBar(QFrame):
    view_requested = Signal(str)

    def __init__(self, icons_root: str, language_manager=None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("activityBar")
        self.setFixedWidth(70)
        self.language_manager = language_manager
        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 8, 4, 8)
        layout.setSpacing(4)

        self.buttons: dict[str, ActivityButton] = {}
        specs = [
            ("explorer", "explorer", "explorer.svg"),
            ("search", "search", "search.svg"),
            ("source_control", "source_control", "git.svg"),
            ("extensions", "plugins", "extensions.svg"),
            ("ai", "ai_assistant", "ai.svg"),
            ("model", "gguf_model", "model.svg"),
            ("terminal", "terminal", "terminal.svg"),
            ("media", "media_preview", "media.svg"),
            ("run", "run", "run.svg"),
            ("save", "save", "save.svg"),
        ]
        for key, label_key, icon_name in specs:
            button = ActivityButton(key, label_key, f"{icons_root}/{icon_name}")
            button.clicked.connect(lambda _checked=False, k=key: self.view_requested.emit(k))
            layout.addWidget(button)
            self.buttons[key] = button
        layout.addStretch()
        settings = ActivityButton("settings", "settings", f"{icons_root}/settings.svg")
        settings.clicked.connect(lambda _checked=False: self.view_requested.emit("settings"))
        layout.addWidget(settings)
        self.buttons["settings"] = settings
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    def _retranslate(self, *_args) -> None:
        for button in self.buttons.values():
            label = self.language_manager.tr(button.label_key) if self.language_manager is not None else button.label_key.replace("_", " ").title()
            button.setToolTip(label)
            button.setAccessibleName(label)

    def set_active(self, key: str) -> None:
        for button_key, button in self.buttons.items():
            button.setChecked(button_key == key)
