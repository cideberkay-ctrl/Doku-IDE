
"""MainWindow assembling the bilingual, modern LocalForge IDE."""

from __future__ import annotations

import platform
import sys
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QTabWidget,
    QToolBar,
)

from localforge.core.config import ConfigManager
from localforge.core.icon_manager import IconManager
from localforge.core.ide_bridge import IDEBridge
from localforge.core.language_manager import LanguageManager
from localforge.core.llama_engine import (
    LlamaServerManager,
    auto_discover_llama_cpp,
)
from localforge.core.plugin_manager import PluginManager
from localforge.core.project_manager import ProjectManager
from localforge.core.system_monitor import get_system_stats
from localforge.ui.ai_chat import AIChatPanel
from localforge.ui.code_editor import EditorTabWidget
from localforge.ui.diff_viewer import DiffViewerWidget
from localforge.ui.file_explorer import FileExplorerPanel
from localforge.ui.model_selector import ModelSelectorWidget
from localforge.ui.settings_dialog import SettingsDialog
from localforge.ui.terminal_panel import TerminalPanel


class MainWindow(QMainWindow):
    """Modern bilingual main window for LocalForge IDE."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
    ) -> None:
        super().__init__()

        self.config_manager = config_manager or ConfigManager()
        self.language_manager = LanguageManager(self.config_manager)

        self.project_manager = ProjectManager()
        self.icon_manager = IconManager()
        self.server_manager = LlamaServerManager(self)
        self.plugin_manager = PluginManager()

        self._current_project_name = ""
        self._has_project = False

        self.setMinimumSize(1050, 650)
        self._apply_app_icon()

        cfg = self.config_manager.app_config
        self.resize(cfg.window_width, cfg.window_height)

        self._auto_discover_engine()
        self._build_panels()
        self._build_menu_and_toolbar()
        self._build_status_bar()

        self._retranslate_ui()
        self._apply_theme(cfg.theme)

        self._init_plugins()
        self._start_system_monitor()
        self._auto_load_selected_model()

        last_project = cfg.last_project_path

        if last_project and Path(last_project).is_dir():
            self.open_project(Path(last_project))
        else:
            self.statusBar().showMessage(
                self._tr("choose_project")
            )

    # ---------------------------------------------------------
    # Translation
    # ---------------------------------------------------------

    def _tr(self, key: str, **values: Any) -> str:
        return self.language_manager.tr(key, **values)

    def _apply_language(self, language: str | None = None) -> None:
        """Refresh visible main-window strings after a language change."""
        if language:
            self.config_manager.app_config.language = language

        self._retranslate_ui()

        app = QApplication.instance()
        if app is not None:
            app.setApplicationDisplayName(
                self._tr("app_name")
            )

    def _on_language_changed(self, language: str) -> None:
        self._apply_language(language)

        self.statusBar().showMessage(
            self._tr("language_changed"),
            3000,
        )

    def _retranslate_ui(self) -> None:
        """Update menus, actions, tabs and status labels."""

        self.setWindowTitle(
            f"{self._tr('app_name')} - {self._current_project_name}"
            if self._has_project
            else self._tr("app_name")
        )

        if hasattr(self, "file_menu"):
            self.file_menu.setTitle(self._tr("file"))
            self.run_menu.setTitle(self._tr("run"))
            self.view_menu.setTitle(self._tr("view"))
            self.plugins_menu.setTitle(self._tr("plugins"))
            self.settings_menu.setTitle(self._tr("settings"))

            self.act_open_proj.setText(
                self._tr("open_project")
            )
            self.act_save.setText(self._tr("save"))
            self.act_exit.setText(self._tr("exit"))
            self.act_run.setText(self._tr("run_python"))
            self.act_toggle_theme.setText(
                self._tr("toggle_theme")
            )
            self.act_refresh_icons.setText(
                self._tr("refresh_icons")
            )
            self.act_toggle_left.setText(
                self._tr("show_left")
            )
            self.act_toggle_right.setText(
                self._tr("show_right")
            )
            self.act_toggle_bottom.setText(
                self._tr("show_bottom")
            )
            self.act_settings.setText(
                self._tr("open_settings")
            )

        if hasattr(self, "left_tabs"):
            self.left_tabs.setTabText(
                0, self._tr("explorer")
            )
            self.left_tabs.setTabText(
                1, self._tr("plugins")
            )

        if hasattr(self, "bottom_tabs"):
            self.bottom_tabs.setTabText(
                0, self._tr("terminal")
            )
            self.bottom_tabs.setTabText(
                1, self._tr("ai_logs")
            )

        if hasattr(self, "right_tabs"):
            self.right_tabs.setTabText(
                0, self._tr("ai_chat")
            )
            self.right_tabs.setTabText(
                1, self._tr("thinker")
            )
            self.right_tabs.setTabText(
                2, self._tr("changes")
            )
            self.right_tabs.setTabText(
                3, self._tr("history")
            )

        if hasattr(self, "main_toolbar"):
            self.main_toolbar.setWindowTitle(
                self._tr("toolbar_title")
            )

        if hasattr(self, "gpu_lbl"):
            self.gpu_lbl.setText(
                self._tr("gpu_checking")
            )

        if hasattr(self, "model_conn_lbl"):
            self.model_conn_lbl.setText(
                self._tr("model_off")
            )

        if hasattr(self, "thinker_view"):
            if not self.thinker_view.toPlainText().strip():
                self.thinker_view.setPlainText(
                    self._tr("thinker_ready")
                )

        self._rebuild_plugins_menu()

    # ---------------------------------------------------------
    # Application icon
    # ---------------------------------------------------------

    def _apply_app_icon(self) -> None:
        """Apply the existing LocalForge logo to Qt and the window."""
        try:
            app_icon = self.icon_manager.get_app_logo()

            if app_icon.isNull():
                return

            self.setWindowIcon(app_icon)

            app = QApplication.instance()
            if app is not None:
                app.setWindowIcon(app_icon)

        except Exception as exc:
            print(f"LocalForge icon error: {exc}")

    # ---------------------------------------------------------
    # Main layout
    # ---------------------------------------------------------

    def _build_panels(self) -> None:
        self.left_tabs = QTabWidget(self)
        self.left_tabs.setObjectName("leftTabs")
        self.left_tabs.setDocumentMode(True)

        self.file_explorer = FileExplorerPanel(
            self.project_manager,
            self,
            icon_manager=self.icon_manager,
        )
        self.extensions_list = QListWidget(self)

        self.left_tabs.addTab(
            self.file_explorer,
            self._tr("explorer"),
        )
        self.left_tabs.addTab(
            self.extensions_list,
            self._tr("plugins"),
        )

        self.editor_tabs = EditorTabWidget(self)

        self.bottom_tabs = QTabWidget(self)
        self.bottom_tabs.setObjectName("bottomTabs")
        self.bottom_tabs.setDocumentMode(True)

        self.terminal = TerminalPanel(self)

        self.ai_logs = QPlainTextEdit(self)
        self.ai_logs.setReadOnly(True)
        self.ai_logs.setMaximumBlockCount(2000)

        self.bottom_tabs.addTab(
            self.terminal,
            self._tr("terminal"),
        )
        self.bottom_tabs.addTab(
            self.ai_logs,
            self._tr("ai_logs"),
        )

        self.right_tabs = QTabWidget(self)
        self.right_tabs.setObjectName("rightTabs")
        self.right_tabs.setDocumentMode(True)

        self.ide_bridge = IDEBridge(
            self.project_manager,
            self.config_manager,
            editor_tabs=self.editor_tabs,
            terminal=self.terminal,
        )

        self.ai_chat = AIChatPanel(
            self.config_manager,
            self.project_manager,
            self,
            server_manager=self.server_manager,
            icon_manager=self.icon_manager,
            ide_bridge=self.ide_bridge,
        )

        self.thinker_view = QPlainTextEdit(self)
        self.thinker_view.setReadOnly(True)
        self.thinker_view.setPlainText(
            self._tr("thinker_ready")
        )

        self.diff_viewer = DiffViewerWidget(self)
        self.task_history = QListWidget(self)

        self.right_tabs.addTab(
            self.ai_chat,
            self._tr("ai_chat"),
        )
        self.right_tabs.addTab(
            self.thinker_view,
            self._tr("thinker"),
        )
        self.right_tabs.addTab(
            self.diff_viewer,
            self._tr("changes"),
        )
        self.right_tabs.addTab(
            self.task_history,
            self._tr("history"),
        )

        self.ai_chat.active_file_provider = (
            self.editor_tabs.current_file_path
        )
        self.ai_chat.history_logger = (
            self.terminal.log_history
        )

        center_bottom_split = QSplitter(
            Qt.Orientation.Vertical,
            self,
        )
        center_bottom_split.setObjectName(
            "centerBottomSplitter"
        )
        center_bottom_split.setHandleWidth(7)
        center_bottom_split.setChildrenCollapsible(False)
        center_bottom_split.addWidget(self.editor_tabs)
        center_bottom_split.addWidget(self.bottom_tabs)
        center_bottom_split.setSizes([700, 200])

        self.main_splitter = QSplitter(
            Qt.Orientation.Horizontal,
            self,
        )
        self.main_splitter.setObjectName("mainSplitter")
        self.main_splitter.setHandleWidth(7)
        self.main_splitter.setChildrenCollapsible(False)

        self.main_splitter.addWidget(self.left_tabs)
        self.main_splitter.addWidget(center_bottom_split)
        self.main_splitter.addWidget(self.right_tabs)

        self.main_splitter.setStretchFactor(0, 0)
        self.main_splitter.setStretchFactor(1, 1)
        self.main_splitter.setStretchFactor(2, 0)
        self.main_splitter.setSizes([230, 850, 380])

        self.setCentralWidget(self.main_splitter)

        # Signals
        self.file_explorer.file_open_requested.connect(
            self.editor_tabs.open_file
        )
        self.file_explorer.project_changed.connect(
            lambda: self.terminal.log_history(
                self._tr("project_changed")
            )
        )

        self.ai_chat.plan_applied.connect(
            self._on_ai_plan_applied
        )
        self.ai_chat.plan_proposed.connect(
            self._on_plan_proposed
        )
        self.ai_chat.thinker_updated.connect(
            self.thinker_view.setPlainText
        )
        self.ai_chat.task_logged.connect(
            self.task_history.addItem
        )

        self.diff_viewer.accepted.connect(
            self._on_diff_accepted
        )
        self.diff_viewer.rejected.connect(
            self._on_diff_rejected
        )
        self.editor_tabs.active_file_changed.connect(
            self._on_active_file_changed
        )

        self.server_manager.log_received.connect(
            self.ai_logs.appendPlainText
        )
        self.server_manager.status_changed.connect(
            self._on_server_status_changed
        )

    # ---------------------------------------------------------
    # Menus and toolbar
    # ---------------------------------------------------------

    def _build_menu_and_toolbar(self) -> None:
        menu_bar = self.menuBar()

        self.file_menu = menu_bar.addMenu(
            self._tr("file")
        )

        self.act_open_proj = QAction(
            self._tr("open_project"),
            self,
        )
        self.act_open_proj.setShortcut(
            QKeySequence("Ctrl+O")
        )
        self.act_open_proj.triggered.connect(
            self._choose_project
        )

        self.act_save = QAction(
            self._tr("save"),
            self,
        )
        self.act_save.setShortcut(
            QKeySequence.StandardKey.Save
        )
        self.act_save.triggered.connect(
            self._save_current_file
        )

        self.act_exit = QAction(
            self._tr("exit"),
            self,
        )
        self.act_exit.triggered.connect(self.close)

        self.file_menu.addAction(self.act_open_proj)
        self.file_menu.addAction(self.act_save)
        self.file_menu.addSeparator()
        self.file_menu.addAction(self.act_exit)

        self.run_menu = menu_bar.addMenu(
            self._tr("run")
        )

        self.act_run = QAction(
            self._tr("run_python"),
            self,
        )
        self.act_run.setShortcut(
            QKeySequence("F5")
        )
        self.act_run.triggered.connect(
            self._run_current_file
        )
        self.run_menu.addAction(self.act_run)

        self.view_menu = menu_bar.addMenu(
            self._tr("view")
        )

        self.act_toggle_theme = QAction(
            self._tr("toggle_theme"),
            self,
        )
        self.act_toggle_theme.triggered.connect(
            self._toggle_theme
        )

        self.act_refresh_icons = QAction(
            self._tr("refresh_icons"),
            self,
        )
        self.act_refresh_icons.triggered.connect(
            self._refresh_icons
        )

        self.act_toggle_left = QAction(
            self._tr("show_left"),
            self,
        )
        self.act_toggle_left.triggered.connect(
            lambda: self.left_tabs.setVisible(
                not self.left_tabs.isVisible()
            )
        )

        self.act_toggle_right = QAction(
            self._tr("show_right"),
            self,
        )
        self.act_toggle_right.triggered.connect(
            lambda: self.right_tabs.setVisible(
                not self.right_tabs.isVisible()
            )
        )

        self.act_toggle_bottom = QAction(
            self._tr("show_bottom"),
            self,
        )
        self.act_toggle_bottom.triggered.connect(
            lambda: self.bottom_tabs.setVisible(
                not self.bottom_tabs.isVisible()
            )
        )

        self.view_menu.addAction(self.act_toggle_theme)
        self.view_menu.addAction(self.act_refresh_icons)
        self.view_menu.addSeparator()
        self.view_menu.addAction(self.act_toggle_left)
        self.view_menu.addAction(self.act_toggle_right)
        self.view_menu.addAction(self.act_toggle_bottom)

        self.plugins_menu = menu_bar.addMenu(
            self._tr("plugins")
        )

        self.settings_menu = menu_bar.addMenu(
            self._tr("settings")
        )

        self.act_settings = QAction(
            self._tr("open_settings"),
            self,
        )
        self.act_settings.triggered.connect(
            self._open_settings
        )
        self.settings_menu.addAction(
            self.act_settings
        )

        self.main_toolbar = QToolBar(
            self._tr("toolbar_title"),
            self,
        )
        self.main_toolbar.setObjectName("mainToolbar")
        self.main_toolbar.setMovable(False)
        self.main_toolbar.setFloatable(False)
        self.main_toolbar.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextOnly
        )

        self.addToolBar(
            Qt.ToolBarArea.TopToolBarArea,
            self.main_toolbar,
        )

        self.main_toolbar.addAction(self.act_open_proj)
        self.main_toolbar.addAction(self.act_save)
        self.main_toolbar.addAction(self.act_run)
        self.main_toolbar.addAction(self.act_settings)
        self.main_toolbar.addSeparator()

        self.model_selector = ModelSelectorWidget(
            self.config_manager,
            self.server_manager,
            self.icon_manager,
            self,
        )
        self.main_toolbar.addWidget(
            self.model_selector
        )
        self.main_toolbar.addSeparator()

        self.ram_vram_lbl = QLabel(
            "CPU: - | RAM: - | GPU: -",
            self,
        )
        self.ram_vram_lbl.setObjectName(
            "systemMonitorLabel"
        )
        self.main_toolbar.addWidget(
            self.ram_vram_lbl
        )

    # ---------------------------------------------------------
    # Status bar
    # ---------------------------------------------------------

    def _build_status_bar(self) -> None:
        sb = self.statusBar()

        self.py_ver_lbl = QLabel(
            f"Python {platform.python_version()}"
        )
        self.gpu_lbl = QLabel(
            self._tr("gpu_checking")
        )
        self.model_conn_lbl = QLabel(
            self._tr("model_off")
        )

        self.py_ver_lbl.setObjectName("statusLabel")
        self.gpu_lbl.setObjectName("statusLabel")
        self.model_conn_lbl.setObjectName("statusLabel")

        sb.addPermanentWidget(self.py_ver_lbl)
        sb.addPermanentWidget(self.gpu_lbl)
        sb.addPermanentWidget(self.model_conn_lbl)

    # ---------------------------------------------------------
    # System monitor
    # ---------------------------------------------------------

    def _start_system_monitor(self) -> None:
        self._sys_timer = QTimer(self)
        self._sys_timer.setInterval(3000)
        self._sys_timer.timeout.connect(
            self._update_system_stats
        )
        self._sys_timer.start()
        self._update_system_stats()

    def _update_system_stats(self) -> None:
        try:
            stats = get_system_stats()
        except Exception as exc:
            self.statusBar().showMessage(
                self._tr("system_info_error", error=str(exc)),
                3000,
            )
            return

        cpu_txt = (
            f"{stats.cpu_percent}%"
            if stats.cpu_percent is not None
            else "-"
        )

        gpu_util = (
            f"{stats.gpu_util_percent:.0f}%"
            if stats.gpu_util_percent is not None
            else "-"
        )

        gpu_temp = (
            f"{stats.gpu_temp_c:.0f}°C"
            if stats.gpu_temp_c is not None
            else "-"
        )

        vram_txt = (
            f"{stats.vram_used_gb}/{stats.vram_total_gb} GB"
            if stats.vram_total_gb > 0
            else self._tr("unavailable")
        )

        ngl = self.config_manager.app_config.ai.gpu_layers
        ngl_txt = (
            self._tr("all_layers")
            if ngl == -1
            else str(ngl)
        )

        self.ram_vram_lbl.setText(
            f"CPU: {cpu_txt} | "
            f"RAM: {stats.ram_used_gb}/{stats.ram_total_gb} GB | "
            f"GPU: {gpu_util} ({gpu_temp}) | "
            f"VRAM: {vram_txt} | "
            f"Layers: {ngl_txt}"
        )

        self.gpu_lbl.setText(
            self._tr(
                "gpu_status",
                name=stats.gpu_name,
                temperature=gpu_temp,
            )
        )

        if (
            stats.gpu_temp_c is not None
            and stats.gpu_temp_c >= 85.0
        ):
            self.statusBar().showMessage(
                self._tr(
                    "gpu_temp_warning",
                    temperature=stats.gpu_temp_c,
                ),
                3000,
            )

        elif (
            stats.vram_total_gb > 0
            and stats.vram_used_gb / stats.vram_total_gb >= 0.92
        ):
            self.statusBar().showMessage(
                self._tr("vram_warning"),
                3000,
            )

    # ---------------------------------------------------------
    # Modern theme
    # ---------------------------------------------------------

    def _modern_stylesheet(
        self,
        theme_name: str,
    ) -> str:
        """Create the modern LocalForge theme."""

        palettes = {
            "dark": {
                "bg": "#0b1120",
                "panel": "#111c2e",
                "input": "#0d1727",
                "text": "#e6edf7",
                "muted": "#91a2b8",
                "border": "#26364d",
                "accent": "#38bdf8",
                "hover": "#1c2b42",
                "selection": "#164e75",
            },
            "light": {
                "bg": "#edf1f7",
                "panel": "#ffffff",
                "input": "#f7f9fc",
                "text": "#1e293b",
                "muted": "#64748b",
                "border": "#dbe3ed",
                "accent": "#2563eb",
                "hover": "#e8efff",
                "selection": "#bfdbfe",
            },
            "forest": {
                "bg": "#0c1712",
                "panel": "#12231a",
                "input": "#0e1e16",
                "text": "#e2f3e8",
                "muted": "#91aa99",
                "border": "#294737",
                "accent": "#43d17d",
                "hover": "#1c3828",
                "selection": "#225b3b",
            },
            "ocean": {
                "bg": "#081925",
                "panel": "#102838",
                "input": "#0b202e",
                "text": "#e4f7ff",
                "muted": "#8eafbd",
                "border": "#254454",
                "accent": "#22c5dd",
                "hover": "#173747",
                "selection": "#15546a",
            },
            "midnight": {
                "bg": "#0c0d1c",
                "panel": "#17182b",
                "input": "#111226",
                "text": "#ededff",
                "muted": "#a3a4c5",
                "border": "#303252",
                "accent": "#9b8cff",
                "hover": "#252642",
                "selection": "#393567",
            },
        }

        p = palettes.get(theme_name, palettes["dark"])

        bg = p["bg"]
        panel = p["panel"]
        input_bg = p["input"]
        text = p["text"]
        muted = p["muted"]
        border = p["border"]
        accent = p["accent"]
        hover = p["hover"]
        selection = p["selection"]

        return f"""
        * {{
            font-family: "Segoe UI";
            font-size: 9pt;
        }}

        QMainWindow {{
            background-color: {bg};
            color: {text};
        }}

        QWidget {{
            color: {text};
        }}

        QMenuBar {{
            background-color: {panel};
            color: {text};
            border: none;
            border-bottom: 1px solid {border};
            padding: 4px;
        }}

        QMenuBar::item {{
            padding: 7px 12px;
            border-radius: 5px;
            background: transparent;
        }}

        QMenuBar::item:selected {{
            background-color: {hover};
        }}

        QMenu {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            padding: 5px;
        }}

        QMenu::item {{
            padding: 8px 25px;
            border-radius: 4px;
        }}

        QMenu::item:selected {{
            background-color: {hover};
        }}

        QToolBar#mainToolbar {{
            background-color: {panel};
            border: none;
            border-bottom: 1px solid {border};
            spacing: 8px;
            padding: 8px 12px;
        }}

        QToolBar::separator {{
            background-color: {border};
            width: 1px;
            margin: 5px 8px;
        }}

        QToolBar QToolButton {{
            background-color: transparent;
            color: {text};
            border: 1px solid transparent;
            border-radius: 7px;
            padding: 8px 11px;
        }}

        QToolBar QToolButton:hover {{
            background-color: {hover};
            border-color: {border};
        }}

        QTabWidget::pane {{
            background-color: {panel};
            border: 1px solid {border};
            border-radius: 8px;
            top: -1px;
        }}

        QTabBar::tab {{
            background-color: transparent;
            color: {muted};
            padding: 10px 15px;
            margin-right: 3px;
            border: none;
            border-bottom: 2px solid transparent;
        }}

        QTabBar::tab:selected {{
            color: {accent};
            border-bottom: 2px solid {accent};
            font-weight: bold;
        }}

        QTabBar::tab:hover:!selected {{
            color: {text};
            background-color: {hover};
        }}

        QSplitter::handle {{
            background-color: {bg};
        }}

        QSplitter::handle:hover {{
            background-color: {accent};
        }}

        QPlainTextEdit,
        QTextEdit,
        QLineEdit,
        QComboBox,
        QSpinBox,
        QDoubleSpinBox,
        QListWidget,
        QTreeWidget,
        QTreeView {{
            background-color: {input_bg};
            color: {text};
            border: 1px solid {border};
            border-radius: 7px;
            padding: 6px;
            selection-background-color: {selection};
            selection-color: {text};
        }}

        QPlainTextEdit:focus,
        QTextEdit:focus,
        QLineEdit:focus,
        QComboBox:focus {{
            border: 1px solid {accent};
        }}

        QTreeView::item,
        QListWidget::item {{
            padding: 5px;
            border-radius: 4px;
        }}

        QTreeView::item:hover,
        QListWidget::item:hover {{
            background-color: {hover};
        }}

        QPushButton {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            border-radius: 7px;
            padding: 8px 13px;
        }}

        QPushButton:hover {{
            background-color: {hover};
            border-color: {accent};
        }}

        QPushButton:pressed {{
            background-color: {input_bg};
        }}

        QPushButton:disabled {{
            color: {muted};
            background-color: {bg};
        }}

        QPushButton#primaryBtn {{
            background-color: {accent};
            color: #08111d;
            border: none;
            font-weight: bold;
            padding: 9px 16px;
        }}

        QPushButton#primaryBtn:hover {{
            background-color: {hover};
            color: {text};
            border: 1px solid {accent};
        }}

        QPushButton#dangerBtn {{
            background-color: #be4454;
            color: white;
            border: none;
        }}

        QPushButton#dangerBtn:hover {{
            background-color: #dc5265;
        }}

        QLabel {{
            background-color: transparent;
            color: {text};
        }}

        QLabel#panelHeader {{
            color: {accent};
            font-size: 11pt;
            font-weight: bold;
            padding: 7px 3px;
        }}

        QLabel#systemMonitorLabel {{
            color: {muted};
            padding: 5px 8px;
            font-size: 8pt;
        }}

        QLabel#statusLabel {{
            color: {muted};
            padding: 3px 8px;
        }}

        QStatusBar {{
            background-color: {panel};
            color: {muted};
            border-top: 1px solid {border};
        }}

        QStatusBar::item {{
            border: none;
        }}

        QScrollBar:vertical {{
            background-color: {input_bg};
            width: 10px;
            margin: 2px;
            border-radius: 5px;
        }}

        QScrollBar::handle:vertical {{
            background-color: {border};
            min-height: 25px;
            border-radius: 5px;
        }}

        QScrollBar::handle:vertical:hover {{
            background-color: {accent};
        }}

        QScrollBar::add-line:vertical,
        QScrollBar::sub-line:vertical {{
            height: 0;
        }}

        QScrollBar:horizontal {{
            background-color: {input_bg};
            height: 10px;
            margin: 2px;
            border-radius: 5px;
        }}

        QScrollBar::handle:horizontal {{
            background-color: {border};
            min-width: 25px;
            border-radius: 5px;
        }}

        QScrollBar::handle:horizontal:hover {{
            background-color: {accent};
        }}

        QScrollBar::add-line:horizontal,
        QScrollBar::sub-line:horizontal {{
            width: 0;
        }}

        QCheckBox {{
            color: {text};
            spacing: 8px;
        }}

        QCheckBox::indicator {{
            width: 16px;
            height: 16px;
            border: 1px solid {border};
            border-radius: 4px;
            background-color: {input_bg};
        }}

        QCheckBox::indicator:checked {{
            background-color: {accent};
            border-color: {accent};
        }}

        QGroupBox {{
            border: 1px solid {border};
            border-radius: 8px;
            margin-top: 12px;
            padding: 12px;
            font-weight: bold;
        }}

        QGroupBox::title {{
            subcontrol-origin: margin;
            left: 10px;
            padding: 0 5px;
            color: {accent};
        }}

        QToolTip {{
            background-color: {panel};
            color: {text};
            border: 1px solid {border};
            padding: 5px;
        }}

        QProgressBar {{
            background-color: {input_bg};
            color: {text};
            border: 1px solid {border};
            border-radius: 5px;
            text-align: center;
        }}

        QProgressBar::chunk {{
            background-color: {accent};
            border-radius: 4px;
        }}

        QDialog {{
            background-color: {bg};
            color: {text};
        }}
        """

    def _apply_theme(self, theme_name: str) -> None:
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(
                self._modern_stylesheet(theme_name)
            )

    def _toggle_theme(self) -> None:
        current = self.config_manager.app_config.theme
        new_theme = "light" if current != "light" else "dark"

        self.config_manager.app_config.theme = new_theme
        self.config_manager.save_global()
        self._apply_theme(new_theme)

    # ---------------------------------------------------------
    # Project management
    # ---------------------------------------------------------

    def _choose_project(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            self._tr("project_folder"),
        )

        if folder:
            self.open_project(Path(folder))

    def open_project(self, path: Path) -> None:
        resolved = path.resolve()

        self.project_manager.set_project_root(resolved)
        self.file_explorer.set_root_path(resolved)
        self.terminal.set_project_root(resolved)

        project_config = (
            self.config_manager.load_project_config(resolved)
        )

        self.ai_chat.set_project(
            resolved,
            project_config,
        )

        self.config_manager.app_config.last_project_path = (
            str(resolved)
        )
        self.config_manager.save_global()

        self._current_project_name = resolved.name
        self._has_project = True
        self._retranslate_ui()

        self.statusBar().showMessage(
            self._tr("project_open", name=resolved.name)
        )

        self.terminal.log_history(
            self._tr("project_open_log", path=str(resolved))
        )

    # ---------------------------------------------------------
    # File operations
    # ---------------------------------------------------------

    def _save_current_file(self) -> None:
        if self.editor_tabs.save_current():
            path = self.editor_tabs.current_file_path()

            self.statusBar().showMessage(
                self._tr(
                    "saved",
                    name=path.name if path else "",
                ),
                3000,
            )

    def _run_current_file(self) -> None:
        path = self.editor_tabs.current_file_path()

        if path is None:
            QMessageBox.information(
                self,
                self._tr("info"),
                self._tr("run_file_hint"),
            )
            return

        self.editor_tabs.save_current()
        self.terminal.run_python_file(
            path,
            sys.executable,
        )

    # ---------------------------------------------------------
    # Settings
    # ---------------------------------------------------------

    def _open_settings(self) -> None:
        dialog = SettingsDialog(
            self.config_manager,
            self,
        )

        dialog.language_changed.connect(
            self._on_language_changed
        )

        if dialog.exec():
            self._apply_theme(
                self.config_manager.app_config.theme
            )
            self._apply_language()
            self.model_selector.refresh_models()

    # ---------------------------------------------------------
    # Icons
    # ---------------------------------------------------------

    def _refresh_icons(self) -> None:
        self.icon_manager.refresh()
        self._apply_app_icon()
        self.model_selector.refresh_models()

        self.statusBar().showMessage(
            self._tr("icons_refreshed"),
            3000,
        )

    # ---------------------------------------------------------
    # Plugins
    # ---------------------------------------------------------

    def _init_plugins(self) -> None:
        plugins = self.plugin_manager.discover()

        for plugin in plugins:
            enabled = getattr(
                plugin,
                "enabled",
                getattr(
                    plugin,
                    "enabled_by_default",
                    True,
                ),
            )

            if enabled:
                self.plugin_manager.enable_plugin(
                    plugin.id,
                    self,
                )

        self._rebuild_plugins_menu()

    def _rebuild_plugins_menu(self) -> None:
        if not hasattr(self, "plugins_menu"):
            return

        self.plugins_menu.clear()
        self.extensions_list.clear()

        plugins = self.plugin_manager.discover()

        if not plugins:
            empty_action = QAction(
                self._tr("no_plugins"),
                self,
            )
            empty_action.setEnabled(False)
            self.plugins_menu.addAction(empty_action)

            self.extensions_list.addItem(
                self._tr("no_plugins")
            )
            return

        for plugin in plugins:
            enabled = getattr(
                plugin,
                "enabled",
                getattr(
                    plugin,
                    "enabled_by_default",
                    True,
                ),
            )

            action = QAction(
                f"{plugin.name} (v{plugin.version})",
                self,
            )

            action.setCheckable(True)
            action.setChecked(enabled)
            action.setToolTip(plugin.description)

            action.triggered.connect(
                lambda checked, pid=plugin.id:
                self._toggle_plugin(pid, checked)
            )

            self.plugins_menu.addAction(action)

            state = (
                self._tr("plugin_enabled")
                if enabled
                else self._tr("plugin_disabled")
            )

            self.extensions_list.addItem(
                f"{plugin.name} v{plugin.version} [{state}]"
            )

    def _toggle_plugin(
        self,
        plugin_id: str,
        enabled: bool,
    ) -> None:
        if enabled:
            _, message = self.plugin_manager.enable_plugin(
                plugin_id,
                self,
            )
        else:
            _, message = self.plugin_manager.disable_plugin(
                plugin_id,
                self,
            )

        self.statusBar().showMessage(message, 3000)
        self._rebuild_plugins_menu()

    # ---------------------------------------------------------
    # AI and DiffViewer
    # ---------------------------------------------------------

    def _on_plan_proposed(
        self,
        plan,
        diffs: list,
    ) -> None:
        self.diff_viewer.show_diff(
            plan.summary,
            diffs,
        )
        self.right_tabs.setCurrentWidget(
            self.diff_viewer
        )

    def _on_diff_accepted(self) -> None:
        self.ai_chat.approve_pending_plan()
        self.right_tabs.setCurrentWidget(
            self.ai_chat
        )

    def _on_diff_rejected(self) -> None:
        self.ai_chat.reject_pending_plan()
        self.right_tabs.setCurrentWidget(
            self.ai_chat
        )

    def _on_ai_plan_applied(self) -> None:
        self.editor_tabs.reload_open_files()

        if self.project_manager.project_root:
            self.file_explorer.set_root_path(
                self.project_manager.project_root
            )

    # ---------------------------------------------------------
    # Editor events
    # ---------------------------------------------------------

    def _on_active_file_changed(
        self,
        path_str: str,
    ) -> None:
        if path_str:
            self.statusBar().showMessage(
                self._tr("active_file", path=path_str)
            )

    # ---------------------------------------------------------
    # Model status
    # ---------------------------------------------------------

    def _on_server_status_changed(
        self,
        state: str,
        message: str,
    ) -> None:
        self.model_conn_lbl.setText(message)

    # ---------------------------------------------------------
    # llama.cpp discovery
    # ---------------------------------------------------------

    def _auto_discover_engine(self) -> None:
        ai = self.config_manager.app_config.ai

        executables = auto_discover_llama_cpp(
            ai.llama_cpp_dir
        )

        if executables.server_exe:
            ai.llama_server_path = str(
                executables.server_exe
            )

            if not ai.llama_cpp_dir:
                ai.llama_cpp_dir = str(
                    executables.server_exe.parent
                )

        if executables.cli_exe:
            ai.llama_cli_path = str(
                executables.cli_exe
            )

        if executables.version:
            ai.llama_version = executables.version

        if executables.server_exe or executables.cli_exe:
            self.config_manager.save_global()

    def _auto_load_selected_model(self) -> None:
        ai = self.config_manager.app_config.ai

        if not ai.auto_load_model:
            return

        if (
            ai.llama_server_path
            and Path(ai.llama_server_path).is_file()
        ):
            target = (
                ai.last_gguf_model
                or ai.default_gguf_model
            )

            if target and Path(target).is_file():
                self.server_manager.start_model(
                    server_exe=ai.llama_server_path,
                    model_path=target,
                    port=ai.server_port,
                    ctx_size=ai.ctx_size,
                    gpu_layers=ai.gpu_layers,
                )

    # ---------------------------------------------------------
    # Shutdown
    # ---------------------------------------------------------

    def closeEvent(
        self,
        event: QCloseEvent,
    ) -> None:
        self.config_manager.app_config.window_width = (
            self.width()
        )
        self.config_manager.app_config.window_height = (
            self.height()
        )

        self.config_manager.save_global()
        self.server_manager.stop_server()

        super().closeEvent(event)
