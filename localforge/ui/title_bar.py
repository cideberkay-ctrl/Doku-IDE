"""Native-window-control title bar for the LocalForge desktop window."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QWidget,
)


class LocalForgeTitleBar(QWidget):
    """Custom title bar with real Qt controls and native window dragging."""

    def __init__(
        self,
        window: QWidget,
        logo_path: Path,
        menus: list[tuple[str, str, QMenu]],
        language_manager=None,
    ) -> None:
        super().__init__(window)
        self._window = window
        self._language_manager = language_manager
        self._menus = menus
        self._is_maximized = False
        self.setObjectName("localForgeTitleBar")
        self.setFixedHeight(42)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 6, 4)
        layout.setSpacing(6)

        self.logo_label = QLabel(self)
        self.logo_label.setObjectName("titleBarLogo")
        self.logo_label.setFixedSize(26, 26)
        pixmap = QPixmap(str(logo_path))
        if not pixmap.isNull():
            self.logo_label.setPixmap(
                pixmap.scaled(
                    self.logo_label.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        layout.addWidget(self.logo_label)

        self.brand_label = QLabel("LocalForge", self)
        self.brand_label.setObjectName("titleBarBrand")
        layout.addWidget(self.brand_label)

        self.project_label = QLabel(self)
        self.project_label.setObjectName("titleBarProject")
        self.project_label.setSizePolicy(
            QSizePolicy.Policy.Ignored,
            QSizePolicy.Policy.Preferred,
        )
        layout.addWidget(self.project_label)

        layout.addSpacing(10)
        self.menu_buttons: list[tuple[str, QToolButton]] = []
        for key, title, menu in menus:
            button = QToolButton(self)
            button.setObjectName("titleBarMenuButton")
            button.setText(title)
            button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
            button.setMenu(menu)
            self.menu_buttons.append((key, button))
            layout.addWidget(button)

        layout.addStretch(1)

        self.minimize_button = self._make_control("titleBarMinimize", "−")
        self.minimize_button.clicked.connect(window.showMinimized)
        layout.addWidget(self.minimize_button)

        self.maximize_button = self._make_control("titleBarMaximize", "□")
        self.maximize_button.clicked.connect(self._toggle_maximize)
        layout.addWidget(self.maximize_button)

        self.close_button = self._make_control("titleBarClose", "×")
        self.close_button.clicked.connect(window.close)
        layout.addWidget(self.close_button)
        self._retranslate_controls()

    def _make_control(self, object_name: str, glyph: str) -> QPushButton:
        button = QPushButton(glyph, self)
        button.setObjectName(object_name)
        button.setFixedSize(36, 30)
        button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        return button

    def _toggle_maximize(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()
        self._is_maximized = self._window.isMaximized()
        self._retranslate_controls()

    def set_project_name(self, project_name: str) -> None:
        if project_name:
            template = self._tr("title_project")
            self.project_label.setText(template.format(name=project_name))
        else:
            self.project_label.clear()
        self.project_label.setToolTip(self.project_label.text())

    def retranslate(self) -> None:
        for key, button in self.menu_buttons:
            button.setText(self._tr(key))
        self._retranslate_controls()

    def _retranslate_controls(self) -> None:
        self.minimize_button.setToolTip(self._tr("minimize"))
        self.maximize_button.setToolTip(
            self._tr("restore" if self._is_maximized else "maximize")
        )
        self.close_button.setToolTip(self._tr("close"))
        self.minimize_button.setAccessibleName(self._tr("minimize"))
        self.maximize_button.setAccessibleName(
            self._tr("restore" if self._is_maximized else "maximize")
        )
        self.close_button.setAccessibleName(self._tr("close"))

    def _tr(self, key: str) -> str:
        if self._language_manager is not None:
            return self._language_manager.tr(key)
        return key.replace("_", " ").title()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            self._toggle_maximize()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802 - Qt API
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None and not self._window.isMaximized():
                handle.startSystemMove()
            event.accept()
            return
        super().mousePressEvent(event)
