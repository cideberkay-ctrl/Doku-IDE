"""MainWindow assembling the bilingual, modern DokuIDE interface."""

from __future__ import annotations

import platform
import sys
import json
import urllib.request
from pathlib import Path
from typing import Any

from PySide6.QtCore import Qt, QTimer
from PySide6.QtCore import QUrl
from PySide6.QtGui import QAction, QCloseEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QMenuBar,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QTabWidget,
    QToolBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QScrollArea,
)
from PySide6.QtGui import QPixmap
from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
from PySide6.QtMultimediaWidgets import QVideoWidget

from localforge.core.config import ConfigManager, normalize_language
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
from localforge.ui.activity_bar import ActivityBar
from localforge.ui.ai_chat import AIChatPanel
from localforge.ui.code_editor import EditorTabWidget
from localforge.ui.diff_viewer import DiffViewerWidget
from localforge.ui.file_explorer import FileExplorerPanel
from localforge.ui.git_panel import GitPanel
from localforge.ui.model_selector import ModelSelectorWidget
from localforge.ui.settings_dialog import SettingsDialog
from localforge.ui.terminal_panel import TerminalPanel
from localforge.ui.design_system import premium_stylesheet
from localforge.ui.title_bar import LocalForgeTitleBar
from localforge.ui.welcome_widget import WelcomeWidget


class MainWindow(QMainWindow):
    """Modern bilingual main window for DokuIDE."""

    def __init__(
        self,
        config_manager: ConfigManager | None = None,
    ) -> None:
        super().__init__()

        self.setWindowFlags(
            self.windowFlags() | Qt.WindowType.FramelessWindowHint
        )

        self.config_manager = config_manager or ConfigManager()
        self.language_manager = LanguageManager(self.config_manager)

        self.project_manager = ProjectManager()
        self.icon_manager = IconManager()
        self.server_manager = LlamaServerManager(self)
        self.plugin_manager = PluginManager()

        self._current_project_name = ""
        self._has_project = False
        self._ui_initialized = False

        self.setMinimumSize(1050, 650)
        self._apply_app_icon()

        cfg = self.config_manager.app_config
        self.resize(cfg.window_width, cfg.window_height)

        self._auto_discover_engine()
        self._initialize_ui()

        self._retranslate_ui()
        self._apply_theme(cfg.theme)

        self._init_plugins()
        self._start_system_monitor()
        self._auto_load_selected_model()

        last_project = cfg.last_project_path

        if last_project and Path(last_project).is_dir():
            self.open_project(Path(last_project))
        else:
            self.statusBar().showMessage(self._tr("choose_project"))
            if hasattr(self, "workspace_stack"):
                self.workspace_stack.setCurrentWidget(self.welcome)

    def _initialize_ui(self) -> None:
        """Build the single application UI tree exactly once."""
        if self._ui_initialized:
            raise RuntimeError("DokuIDE UI has already been initialized.")
        self._build_panels()
        self._build_menu_and_toolbar()
        self._build_status_bar()
        self._ui_initialized = True

    # ---------------------------------------------------------
    # Translation
    # ---------------------------------------------------------

    def _tr(self, key: str, **values: Any) -> str:
        return self.language_manager.tr(key, **values)

    def _apply_language(self, language: str | None = None) -> None:
        """Refresh visible main-window strings after a language change."""
        if language:
            normalized = normalize_language(language)
            self.config_manager.app_config.language = normalized
            self.config_manager.save_global()
            self.language_manager.language_changed.emit(normalized)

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
            self.edit_menu.setTitle(self._tr("edit"))
            self.run_menu.setTitle(self._tr("run"))
            self.view_menu.setTitle(self._tr("view"))
            self.plugins_menu.setTitle(self._tr("plugins"))
            self.settings_menu.setTitle(self._tr("settings"))

            self.act_open_proj.setText(
                self._tr("open_project")
            )
            self.act_save.setText(self._tr("save"))
            self.act_exit.setText(self._tr("exit"))
            self.act_undo.setText(self._tr("undo"))
            self.act_redo.setText(self._tr("redo"))
            self.act_cut.setText(self._tr("cut"))
            self.act_copy.setText(self._tr("copy"))
            self.act_paste.setText(self._tr("paste"))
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

        if hasattr(self, "bottom_tabs"):
            self.bottom_tabs.setTabText(
                0, self._tr("terminal")
            )
            self.bottom_tabs.setTabText(
                1, self._tr("output")
            )
            self.bottom_tabs.setTabText(
                2, self._tr("problems")
            )
            self.bottom_tabs.setTabText(
                3, self._tr("ai_logs")
            )

        if hasattr(self, "problems_panel"):
            self.problems_panel.setPlaceholderText(self._tr("problems_empty"))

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
            self.right_tabs.setTabText(3, self._tr("git"))
            self.right_tabs.setTabText(4, self._tr("history"))
            self.right_tabs.setTabText(5, self._tr("plugins"))
            self.right_tabs.setTabText(6, self._tr("media_preview"))
        if hasattr(self, "btn_fetch_extensions"):
            self.btn_fetch_extensions.setText(self._tr("fetch_extensions"))

        if hasattr(self, "main_toolbar"):
            self.main_toolbar.setWindowTitle(
                self._tr("toolbar_title")
            )
        if hasattr(self, "main_toolbar"):
            self.main_toolbar.setWindowTitle(self._tr("toolbar_title"))

        if hasattr(self, "title_bar"):
            self.title_bar.retranslate()
            self.title_bar.set_project_name(
                self._current_project_name if self._has_project else ""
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
            language_manager=self.language_manager,
        )
        self.extensions_list = QListWidget(self)
        self.extensions_panel = QWidget(self)
        extensions_layout = QVBoxLayout(self.extensions_panel)
        self.btn_fetch_extensions = QPushButton(self._tr("fetch_extensions"), self.extensions_panel)
        extensions_layout.addWidget(self.btn_fetch_extensions)
        extensions_layout.addWidget(self.extensions_list, 1)
        self.btn_fetch_extensions.clicked.connect(self._fetch_remote_extensions)

        self.left_tabs.addTab(
            self.file_explorer,
            self._tr("explorer"),
        )

        self.editor_tabs = EditorTabWidget(self, language_manager=self.language_manager)

        self.bottom_tabs = QTabWidget(self)
        self.bottom_tabs.setObjectName("bottomTabs")
        self.bottom_tabs.setDocumentMode(True)

        self.terminal = TerminalPanel(self, language_manager=self.language_manager)

        self.ai_logs = QPlainTextEdit(self)
        self.ai_logs.setReadOnly(True)
        self.ai_logs.setMaximumBlockCount(2000)

        self.problems_panel = QPlainTextEdit(self)
        self.problems_panel.setObjectName("problemsPanel")
        self.problems_panel.setReadOnly(True)
        self.problems_panel.setPlaceholderText(self._tr("problems_empty"))

        self.bottom_tabs.addTab(
            self.terminal,
            self._tr("terminal"),
        )
        self.bottom_tabs.addTab(
            self.terminal.output_view,
            self._tr("output"),
        )
        self.terminal.output_view.setObjectName("terminalOutputView")
        self.bottom_tabs.addTab(
            self.problems_panel,
            self._tr("problems"),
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

        self.model_selector = ModelSelectorWidget(
            self.config_manager,
            self.server_manager,
            self.icon_manager,
            self,
            language_manager=self.language_manager,
        )

        self.ai_chat = AIChatPanel(
            self.config_manager,
            self.project_manager,
            self,
            server_manager=self.server_manager,
            icon_manager=self.icon_manager,
            ide_bridge=self.ide_bridge,
            language_manager=self.language_manager,
        )
        self.ai_chat.set_model_selector(self.model_selector)

        self.thinker_view = QPlainTextEdit(self)
        self.thinker_view.setReadOnly(True)
        self.thinker_view.setPlainText(
            self._tr("thinker_ready")
        )

        self.diff_viewer = DiffViewerWidget(self, language_manager=self.language_manager)
        self.git_panel = GitPanel(self.project_manager, self)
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
        self.right_tabs.addTab(self.git_panel, self._tr("git"))
        self.right_tabs.addTab(
            self.task_history,
            self._tr("history"),
        )
        self.right_tabs.addTab(self.extensions_panel, self._tr("plugins"))

        self.media_view = QLabel(self._tr("media_preview"), self)
        self.media_view.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.media_video = QVideoWidget(self)
        self.media_player = QMediaPlayer(self)
        self.media_audio = QAudioOutput(self)
        self.media_player.setAudioOutput(self.media_audio)
        self.media_player.setVideoOutput(self.media_video)
        self.media_page = QWidget(self)
        media_layout = QVBoxLayout(self.media_page)
        media_layout.addWidget(self.media_view, 1)
        media_layout.addWidget(self.media_video, 1)
        self.media_video.hide()
        self.right_tabs.addTab(self.media_page, self._tr("media_preview"))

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
        center_bottom_split.setCollapsible(1, True)
        center_bottom_split.setStretchFactor(0, 7)
        center_bottom_split.setStretchFactor(1, 2)
        center_bottom_split.setSizes([680, 220])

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

        self.left_tabs.setMinimumWidth(170)
        center_bottom_split.setMinimumWidth(320)
        self.right_tabs.setMinimumWidth(320)
        self.main_splitter.setStretchFactor(0, 18)
        self.main_splitter.setStretchFactor(1, 62)
        self.main_splitter.setStretchFactor(2, 20)
        self.main_splitter.setSizes([270, 930, 300])

        self.activity_bar = ActivityBar(
            str(Path(__file__).resolve().parents[2] / "icons/activity"),
            language_manager=self.language_manager,
            parent=self,
        )
        self.activity_bar.view_requested.connect(self._on_activity_view)

        self.welcome = WelcomeWidget(
            language_manager=self.language_manager,
            parent=self,
        )
        self.welcome.open_project_requested.connect(self._choose_project)
        self.welcome.new_project_requested.connect(self._choose_project)
        self.welcome.open_file_requested.connect(self._choose_file)
        self.welcome.new_file_requested.connect(self._create_file_from_welcome)
        self.welcome.recent_project_requested.connect(
            lambda path: self.open_project(Path(path))
        )
        self.welcome.ai_task_requested.connect(self._start_welcome_ai_task)
        self.welcome.set_recent_projects(
            self.config_manager.app_config.recent_project_paths
        )

        self.workspace_stack = QStackedWidget(self)
        self.workspace_stack.addWidget(self.welcome)
        self.workspace_stack.addWidget(self.main_splitter)

        shell = QWidget(self)
        shell_layout = QHBoxLayout(shell)
        shell_layout.setContentsMargins(0, 0, 0, 0)
        shell_layout.setSpacing(0)
        shell_layout.addWidget(self.activity_bar)
        shell_layout.addWidget(self.workspace_stack, 1)
        self.setCentralWidget(shell)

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
        self.diff_viewer.action_accepted.connect(
            self.ai_chat.approve_pending_action
        )
        self.diff_viewer.action_rejected.connect(
            self.ai_chat.reject_pending_action
        )
        self.ai_chat.action_preview_requested.connect(
            self.diff_viewer.set_current_file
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
        header = QWidget(self)
        header.setObjectName("mainHeader")
        header_layout = QVBoxLayout(header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(0)

        self.menu_bar = QMenuBar(header)
        self.menu_bar.setObjectName("mainMenuBar")
        menu_bar = self.menu_bar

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

        self.edit_menu = menu_bar.addMenu(self._tr("edit"))
        self.act_undo = QAction(self._tr("undo"), self)
        self.act_undo.setShortcut(QKeySequence.StandardKey.Undo)
        self.act_undo.triggered.connect(self._edit_undo)
        self.act_redo = QAction(self._tr("redo"), self)
        self.act_redo.setShortcut(QKeySequence.StandardKey.Redo)
        self.act_redo.triggered.connect(self._edit_redo)
        self.act_cut = QAction(self._tr("cut"), self)
        self.act_cut.setShortcut(QKeySequence.StandardKey.Cut)
        self.act_cut.triggered.connect(lambda: self._edit_action("cut"))
        self.act_copy = QAction(self._tr("copy"), self)
        self.act_copy.setShortcut(QKeySequence.StandardKey.Copy)
        self.act_copy.triggered.connect(lambda: self._edit_action("copy"))
        self.act_paste = QAction(self._tr("paste"), self)
        self.act_paste.setShortcut(QKeySequence.StandardKey.Paste)
        self.act_paste.triggered.connect(lambda: self._edit_action("paste"))
        for action in (self.act_undo, self.act_redo, self.act_cut, self.act_copy, self.act_paste):
            self.edit_menu.addAction(action)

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

        self.title_bar = LocalForgeTitleBar(
            self,
            Path(__file__).resolve().parents[2] / "icons/app/logo.png",
            [],
            self.language_manager,
        )
        header_layout.addWidget(self.title_bar)
        header_layout.addWidget(self.menu_bar)
        self.setMenuWidget(header)
        self.main_header = header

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

    # ---------------------------------------------------------
    # Status bar
    # ---------------------------------------------------------

    def _build_status_bar(self) -> None:
        sb = self.statusBar()

        self.py_ver_lbl = QLabel(
            f"Python {platform.python_version()}"
        )
        self.model_conn_lbl = QLabel(
            self._tr("model_off")
        )

        self.py_ver_lbl.setObjectName("statusLabel")
        self.model_conn_lbl.setObjectName("statusLabel")

        sb.addPermanentWidget(self.py_ver_lbl)
        sb.addPermanentWidget(self.model_conn_lbl)
        self.ram_vram_lbl = QLabel("CPU: - | RAM: - | GPU: -", self)
        self.ram_vram_lbl.setObjectName("systemMonitorLabel")
        sb.addPermanentWidget(self.ram_vram_lbl)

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
            f"GPU: {stats.gpu_name} {gpu_util} ({gpu_temp}) | "
            f"VRAM: {vram_txt} | "
            f"Layers: {ngl_txt}"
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
            app.setStyleSheet(premium_stylesheet(theme_name))

    def _toggle_theme(self) -> None:
        current = self.config_manager.app_config.theme
        new_theme = "light" if current != "light" else "dark"

        self.config_manager.app_config.theme = new_theme
        self.config_manager.save_global()
        self._apply_theme(new_theme)

    def _edit_target(self) -> QWidget | None:
        focused = QApplication.focusWidget()
        if focused is not None and any(
            callable(getattr(focused, action, None))
            for action in ("undo", "redo", "cut", "copy", "paste")
        ):
            return focused
        current = self.editor_tabs.currentWidget()
        return current if current is not None else focused

    def _edit_action(self, action: str) -> None:
        target = self._edit_target()
        callback = getattr(target, action, None) if target is not None else None
        if callable(callback):
            callback()

    def _edit_undo(self) -> None:
        self._edit_action("undo")

    def _edit_redo(self) -> None:
        self._edit_action("redo")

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

    def _choose_file(self) -> None:
        start_dir = str(self.project_manager.project_root or Path.home())
        filename, _ = QFileDialog.getOpenFileName(
            self, self._tr("open_file"), start_dir,
        )
        if filename:
            self.editor_tabs.open_file(filename)
            self.workspace_stack.setCurrentWidget(self.main_splitter)

    def _create_file_from_welcome(self) -> None:
        start_dir = str(self.project_manager.project_root or Path.home())
        filename, _ = QFileDialog.getSaveFileName(
            self, self._tr("new_file_title"), start_dir,
        )
        if not filename:
            return
        path = Path(filename)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("", encoding="utf-8")
        self.editor_tabs.open_file(path)
        self.workspace_stack.setCurrentWidget(self.main_splitter)

    def _start_welcome_ai_task(self, prompt: str) -> None:
        self.workspace_stack.setCurrentWidget(self.main_splitter)
        self.right_tabs.setCurrentWidget(self.ai_chat)
        self.ai_chat.prompt_input.setPlainText(prompt)
        self.ai_chat._on_send()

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
        recent = self.config_manager.app_config.recent_project_paths
        self.config_manager.app_config.recent_project_paths = [
            str(resolved),
            *[item for item in recent if Path(item) != resolved],
        ][:10]
        self.config_manager.save_global()

        self._current_project_name = resolved.name
        self._has_project = True
        self.title_bar.set_project_name(resolved.name)
        self.welcome.set_recent_projects(
            self.config_manager.app_config.recent_project_paths
        )
        self._retranslate_ui()

        self.statusBar().showMessage(
            self._tr("project_open", name=resolved.name)
        )

        self.terminal.log_history(
            self._tr("project_open_log", path=str(resolved))
        )

        if hasattr(self, "workspace_stack"):
            self.workspace_stack.setCurrentWidget(self.main_splitter)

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

    def _on_diff_rejected(self) -> None:
        self.ai_chat.reject_pending_plan()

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

    def nativeEvent(self, event_type, message):  # noqa: N802 - Qt API
        """Forward native edge hit tests so a frameless Windows window resizes normally."""
        if sys.platform == "win32":
            try:
                import ctypes
                from ctypes import wintypes

                class MSG(ctypes.Structure):
                    _fields_ = [
                        ("hwnd", wintypes.HWND),
                        ("message", wintypes.UINT),
                        ("wParam", wintypes.WPARAM),
                        ("lParam", wintypes.LPARAM),
                        ("time", wintypes.DWORD),
                        ("pt", wintypes.POINT),
                    ]

                native_message = ctypes.cast(
                    int(message), ctypes.POINTER(MSG)
                ).contents
                if native_message.message == 0x0084:  # WM_NCHITTEST
                    x = ctypes.c_short(
                        native_message.lParam & 0xFFFF
                    ).value
                    y = ctypes.c_short(
                        (native_message.lParam >> 16) & 0xFFFF
                    ).value
                    rect = wintypes.RECT()
                    hwnd = int(self.winId())
                    if ctypes.windll.user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                        dpi = ctypes.windll.user32.GetDpiForWindow(hwnd)
                        metric = getattr(
                            ctypes.windll.user32,
                            "GetSystemMetricsForDpi",
                            None,
                        )
                        border = (
                            metric(32, dpi) + metric(92, dpi)
                            if metric is not None
                            else ctypes.windll.user32.GetSystemMetrics(32)
                        )
                        left = x < rect.left + border
                        right = x >= rect.right - border
                        top = y < rect.top + border
                        bottom = y >= rect.bottom - border
                        hit_tests = {
                            (True, True): 13,   # HTTOPLEFT
                            (False, True): 14,  # HTTOPRIGHT
                        }
                        if top and left:
                            return True, 13
                        if top and right:
                            return True, 14
                        if bottom and left:
                            return True, 16
                        if bottom and right:
                            return True, 17
                        if left:
                            return True, 10
                        if right:
                            return True, 11
                        if top:
                            return True, 12
                        if bottom:
                            return True, 15
            except (AttributeError, OSError, TypeError, ValueError):
                pass

        return super().nativeEvent(event_type, message)

    def _on_activity_view(self, key: str) -> None:
        self.activity_bar.set_active(key)
        if key == "explorer":
            self.left_tabs.setVisible(True)
            self.left_tabs.setCurrentIndex(0)
        elif key == "search":
            self.left_tabs.setVisible(True)
            self.left_tabs.setCurrentIndex(0)
            self.file_explorer.search_input.setFocus()
        elif key == "source_control":
            self.right_tabs.setVisible(True)
            self.right_tabs.setCurrentWidget(self.git_panel)
            self.git_panel.refresh()
        elif key == "extensions":
            self.right_tabs.setVisible(True)
            self.right_tabs.setCurrentWidget(self.extensions_panel)
        elif key == "ai":
            self.right_tabs.setVisible(True)
            self.right_tabs.setCurrentWidget(self.ai_chat)
            self.ai_chat.prompt_input.setFocus()
        elif key == "model":
            self.right_tabs.setVisible(True)
            self.right_tabs.setCurrentWidget(self.ai_chat)
        elif key == "terminal":
            self.bottom_tabs.setCurrentWidget(self.terminal)
            self.bottom_tabs.setVisible(True)
        elif key == "run":
            self._run_current_file()
        elif key == "save":
            self._save_current_file()
        elif key == "media":
            self._choose_media_file()
        elif key == "settings":
            self._open_settings()

    def _choose_media_file(self) -> None:
        filters = "Media files (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.mp4 *.mov *.mkv *.avi *.mp3 *.wav);;All files (*)"
        filename, _ = QFileDialog.getOpenFileName(self, self._tr("media_preview"), "", filters)
        if not filename:
            return
        path = Path(filename)
        self.right_tabs.setVisible(True)
        self.right_tabs.setCurrentWidget(self.media_page)
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
            pixmap = QPixmap(str(path))
            if pixmap.isNull():
                self.media_view.setText(self._tr("media_unavailable"))
                return
            self.media_video.hide()
            self.media_view.show()
            self.media_view.setPixmap(pixmap.scaled(self.media_page.size(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self.media_view.hide()
            self.media_video.show()
            self.media_player.setSource(QUrl.fromLocalFile(str(path.resolve())))
            self.media_player.play()

    def show_model_center(self, panel: QWidget) -> None:
        """Show the Hugging Face browser inside the right workspace panel."""
        existing = getattr(self, "model_center_panel", None)
        if existing is not None:
            index = self.right_tabs.indexOf(existing)
            if index >= 0:
                self.right_tabs.removeTab(index)
            existing.deleteLater()
        self.model_center_panel = panel
        index = self.right_tabs.addTab(panel, self._tr("model_center_short"))
        self.right_tabs.setCurrentIndex(index)
        self.right_tabs.setVisible(True)
        close_button = getattr(panel, "close_button", None)
        if close_button is not None:
            close_button.clicked.connect(lambda: self._close_model_center(panel))
        panel.destroyed.connect(lambda _obj=None: self.model_selector.refresh_models())

    def _close_model_center(self, panel: QWidget) -> None:
        index = self.right_tabs.indexOf(panel)
        if index >= 0:
            self.right_tabs.removeTab(index)
        panel.deleteLater()

    def _fetch_remote_extensions(self) -> None:
        address = self.config_manager.app_config.plugin_api_url.strip()
        if not address:
            self.statusBar().showMessage(self._tr("plugin_api_missing"), 4000)
            self._open_settings()
            return
        try:
            request = urllib.request.Request(address, headers={"Accept": "application/json", "User-Agent": "DokuIDE/0.21.0"})
            with urllib.request.urlopen(request, timeout=15) as response:
                payload = json.loads(response.read().decode("utf-8"))
            manifests = payload.get("plugins", payload) if isinstance(payload, dict) else payload
            if not isinstance(manifests, list):
                raise ValueError("API must return a JSON list or {\"plugins\": [...]}.")
            installed = 0
            for manifest in manifests:
                if isinstance(manifest, dict):
                    ok, _message = self.plugin_manager.install_remote_plugin(manifest)
                    installed += int(ok)
            self._rebuild_plugins_menu()
            self.statusBar().showMessage(self._tr("extensions_fetched", count=installed), 5000)
        except Exception as exc:
            QMessageBox.warning(self, self._tr("plugins"), self._tr("extensions_fetch_error", error=exc))
