"""Bilingual settings dialog for LocalForge IDE."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from localforge.core.config import (
    ConfigManager,
    normalize_language,
)
from localforge.core.language_manager import LanguageManager
from localforge.core.llama_engine import find_llama_cpp_executables
from localforge.ui.design_system import get_theme_tokens


class SettingsDialog(QDialog):
    """Bilingual dialog for editing LocalForge settings."""

    language_changed = Signal(str)

    def __init__(
        self,
        config_manager: ConfigManager,
        parent=None,
    ) -> None:
        super().__init__(parent)

        self.config_manager = config_manager
        self.language_manager = LanguageManager(config_manager)

        self._labels: dict[str, QLabel] = {}
        self._cards: list[tuple[str, QGroupBox]] = []

        self._theme_keys = [
            "dark",
            "light",
            "forest",
            "ocean",
            "midnight",
            "dracula",
        ]

        self.setObjectName("settingsDialog")
        self.setMinimumSize(720, 600)
        self.resize(820, 700)

        self._build_ui()

        self._retranslate()
        self._update_llama_status(
            self.llama_dir_edit.text()
        )

    # -----------------------------------------------------
    # Translation
    # -----------------------------------------------------

    def _selected_language(self) -> str:
        combo = getattr(self, "language_combo", None)
        language = (
            combo.currentData()
            if combo is not None
            else self.config_manager.app_config.language
        )
        return normalize_language(language or "en")

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(
            key,
            language=self._selected_language(),
            **values,
        )

    def _add_row(
        self,
        form: QFormLayout,
        key: str,
        widget,
    ) -> None:
        label = QLabel(self)
        self._labels[key] = label
        form.addRow(label, widget)

    def _add_card(self, title_key: str, rows: list[tuple[str, QWidget]]) -> QGroupBox:
        card = QGroupBox(self._tr(title_key), self)
        card.setObjectName("settingsCard")
        self._cards.append((title_key, card))
        form = QFormLayout(card)
        form.setContentsMargins(18, 22, 18, 18)
        form.setHorizontalSpacing(20)
        form.setVerticalSpacing(14)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        for key, widget in rows:
            self._add_row(form, key, widget)
        return card

    def _make_path_row(self, text: str, browse_handler) -> tuple[QWidget, QLineEdit, QPushButton]:
        container = QWidget(self)
        row = QHBoxLayout(container)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        edit = QLineEdit(text, container)
        edit.setClearButtonEnabled(True)
        button = QPushButton(container)
        button.setMinimumWidth(96)
        button.clicked.connect(browse_handler)
        row.addWidget(edit, 1)
        row.addWidget(button)
        return container, edit, button

    def _configure_spin(self, widget: QSpinBox | QDoubleSpinBox, tooltip_key: str) -> None:
        widget.setMinimumWidth(170)
        widget.setMaximumWidth(240)
        widget.setMinimumHeight(36)
        widget.setToolTip(self._tr(tooltip_key))

    # -----------------------------------------------------
    # UI
    # -----------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(14)

        self.intro_label = QLabel(self._tr("settings_intro"), self)
        self.intro_label.setObjectName("settingsIntro")
        self.intro_label.setWordWrap(True)
        layout.addWidget(self.intro_label)

        self.tabs = QTabWidget(self)
        self.tabs.setObjectName("settingsTabs")
        self.tabs.setDocumentMode(True)
        layout.addWidget(self.tabs, 1)

        # General and appearance
        general_page = QWidget(self.tabs)
        general_layout = QVBoxLayout(general_page)
        general_layout.setContentsMargins(8, 12, 8, 12)
        general_layout.setSpacing(16)

        self.language_combo = QComboBox(self)
        self.language_combo.addItem("Türkçe", "tr")
        self.language_combo.addItem("English", "en")

        language = normalize_language(
            self.config_manager.app_config.language
        )

        index = self.language_combo.findData(language)

        if index >= 0:
            self.language_combo.setCurrentIndex(index)

        self.language_combo.setMinimumHeight(36)
        self.theme_combo = QComboBox(self)
        current_theme = self.config_manager.app_config.theme
        if current_theme not in self._theme_keys:
            self._theme_keys.append(current_theme)
        for theme in self._theme_keys:
            self.theme_combo.addItem(theme, theme)
        theme_index = self.theme_combo.findData(current_theme)
        if theme_index >= 0:
            self.theme_combo.setCurrentIndex(theme_index)
        self.theme_combo.setMinimumHeight(36)

        self.save_data_chk = QCheckBox(self)
        self.save_data_chk.setChecked(self.config_manager.app_config.save_data_enabled)
        self.save_data_chk.setMinimumHeight(36)
        self.plugin_api_edit = QLineEdit(self.config_manager.app_config.plugin_api_url, self)
        self.plugin_api_edit.setPlaceholderText("https://example.com/api.php")
        self.plugin_api_edit.setClearButtonEnabled(True)
        general_layout.addWidget(self._add_card("settings_general_card", [
            ("language", self.language_combo),
            ("theme", self.theme_combo),
            ("data_saving", self.save_data_chk),
            ("plugin_api_url", self.plugin_api_edit),
        ]))
        general_layout.addStretch(1)
        self.tabs.addTab(general_page, self._tr("settings_general_tab"))

        # llama.cpp and model settings
        model_page = QWidget(self.tabs)
        model_layout = QVBoxLayout(model_page)
        model_layout.setContentsMargins(8, 12, 8, 12)
        model_layout.setSpacing(16)
        llama_row, self.llama_dir_edit, self.btn_browse_llama = self._make_path_row(
            self.config_manager.app_config.ai.llama_cpp_dir,
            self._browse_llama_dir,
        )
        self.llama_dir_edit.setObjectName("llamaDirectoryEdit")
        self.server_status_badge = QLabel(self)
        self.server_status_badge.setObjectName("engineStatusBadge")
        self.cli_status_badge = QLabel(self)
        self.cli_status_badge.setObjectName("engineStatusBadge")
        status_row = QWidget(self)
        status_layout = QHBoxLayout(status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(10)
        status_layout.addWidget(self.server_status_badge)
        status_layout.addWidget(self.cli_status_badge)
        status_layout.addStretch(1)

        gguf_row, self.gguf_dir_edit, self.btn_browse_gguf = self._make_path_row(
            self.config_manager.app_config.ai.gguf_models_dir,
            self._browse_gguf_dir,
        )
        self.gguf_dir_edit.setObjectName("ggufDirectoryEdit")
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(self.config_manager.app_config.ai.server_port)
        self._configure_spin(self.port_spin, "server_port_hint")
        model_layout.addWidget(self._add_card("settings_engine_card", [
            ("llama_directory", llama_row),
            ("detected_engine", status_row),
            ("gguf_directory", gguf_row),
            ("server_port", self.port_spin),
        ]))
        model_layout.addStretch(1)
        self.tabs.addTab(model_page, self._tr("settings_engine_tab"))
        self.llama_dir_edit.textChanged.connect(self._update_llama_status)

        # Generation parameters
        generation_page = QWidget(self.tabs)
        generation_layout = QVBoxLayout(generation_page)
        generation_layout.setContentsMargins(8, 12, 8, 12)
        generation_layout.setSpacing(16)
        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 131072)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(self.config_manager.app_config.ai.ctx_size)
        self._configure_spin(self.ctx_spin, "context_size_hint")
        self.gpu_spin = QSpinBox()
        self.gpu_spin.setRange(-1, 256)
        self.gpu_spin.setValue(self.config_manager.app_config.ai.gpu_layers)
        self._configure_spin(self.gpu_spin, "gpu_layers_hint")
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setDecimals(2)
        self.temp_spin.setKeyboardTracking(False)
        self.temp_spin.setValue(self.config_manager.app_config.ai.temperature)
        self._configure_spin(self.temp_spin, "temperature_hint")
        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(128, 32768)
        self.max_tokens_spin.setSingleStep(256)
        self.max_tokens_spin.setValue(self.config_manager.app_config.ai.max_tokens)
        self._configure_spin(self.max_tokens_spin, "max_tokens_hint")
        generation_layout.addWidget(self._add_card("settings_generation_card", [
            ("context_size", self.ctx_spin),
            ("gpu_layers", self.gpu_spin),
            ("temperature", self.temp_spin),
            ("max_tokens", self.max_tokens_spin),
        ]))
        generation_layout.addStretch(1)
        self.tabs.addTab(generation_page, self._tr("settings_generation_tab"))

        # Destructive operations are isolated on their own tab.
        danger_page = QWidget(self.tabs)
        danger_layout = QVBoxLayout(danger_page)
        danger_layout.setContentsMargins(8, 12, 8, 12)
        self.btn_reset_data = QPushButton(self)
        self.btn_reset_data.setObjectName("dangerBtn")
        self.btn_reset_data.setMinimumHeight(40)
        self.btn_reset_data.clicked.connect(
            self._on_reset_data
        )
        warning = QLabel(self._tr("reset_warning"), self)
        warning.setObjectName("settingsDangerWarning")
        warning.setWordWrap(True)
        self.danger_warning_label = warning
        danger_layout.addWidget(self._add_card("settings_danger_card", [
            ("reset_warning_label", self.danger_warning_label),
            ("reset", self.btn_reset_data),
        ]))
        danger_layout.addStretch(1)
        self.tabs.addTab(danger_page, self._tr("settings_danger_tab"))

        # Fixed action bar, aligned to the lower right.
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save
            | QDialogButtonBox.StandardButton.Cancel
        )

        self.buttons.accepted.connect(
            self._save_and_accept
        )

        self.buttons.rejected.connect(
            self.reject
        )
        action_row = QHBoxLayout()
        action_row.addStretch(1)
        action_row.addWidget(self.buttons)
        layout.addLayout(action_row)

        tokens = get_theme_tokens(self.config_manager.app_config.theme)
        self.setStyleSheet(
            "QGroupBox#settingsCard {"
            f"background: {tokens['surface']}; color: {tokens['text']}; "
            f"border: 1px solid {tokens['border']}; border-radius: 10px; "
            "margin-top: 8px; padding-top: 10px; }"
            "QGroupBox#settingsCard::title { subcontrol-origin: margin; "
            "left: 14px; padding: 0 6px; font-weight: 600; }"
            f"QLabel#settingsIntro {{ color: {tokens['muted']}; padding: 2px; }}"
            f"QLabel#settingsDangerWarning {{ color: {tokens['warning']}; }}"
            "QSpinBox, QDoubleSpinBox { min-height: 36px; padding-right: 28px; }"
            f"QSpinBox::up-button, QDoubleSpinBox::up-button, QSpinBox::down-button, QDoubleSpinBox::down-button {{ width: 24px; height: 15px; border-left: 1px solid {tokens['border']}; }}"
            "QLabel#engineStatusBadge { padding: 6px 10px; border-radius: 8px; "
            "font-weight: 600; }"
        )

        self.language_combo.currentIndexChanged.connect(
            self._retranslate
        )

    # -----------------------------------------------------
    # Dynamic UI language
    # -----------------------------------------------------

    def _retranslate(self, *_args) -> None:
        """Update every visible settings label."""

        self.setWindowTitle(
            self._tr("settings_title")
        )

        self.intro_label.setText(self._tr("settings_intro"))
        tab_keys = (
            "settings_general_tab",
            "settings_engine_tab",
            "settings_generation_tab",
            "settings_danger_tab",
        )
        for index, key in enumerate(tab_keys):
            self.tabs.setTabText(index, self._tr(key))
        for key, card in self._cards:
            card.setTitle(self._tr(key))
        self.danger_warning_label.setText(self._tr("reset_warning"))

        for key, label in self._labels.items():
            label.setText(
                self._tr(key)
            )

        self.btn_browse_llama.setText(
            self._tr("browse")
        )

        self.btn_browse_gguf.setText(
            self._tr("browse")
        )

        self.btn_reset_data.setText(
            self._tr("reset")
        )

        # Language choices
        self.language_combo.setItemText(
            0,
            self._tr("turkish"),
        )

        self.language_combo.setItemText(
            1,
            self._tr("english"),
        )

        # Theme choices
        theme_names = {
            "dark": "theme_dark",
            "light": "theme_light",
            "forest": "theme_forest",
            "ocean": "theme_ocean",
            "midnight": "theme_midnight",
            "dracula": "theme_dracula",
        }

        for index in range(self.theme_combo.count()):
            theme = self.theme_combo.itemData(index)
            key = theme_names.get(theme)

            if key:
                self.theme_combo.setItemText(
                    index,
                    self._tr(key),
                )

        save_button = self.buttons.button(
            QDialogButtonBox.StandardButton.Save
        )

        cancel_button = self.buttons.button(
            QDialogButtonBox.StandardButton.Cancel
        )

        if save_button:
            save_button.setText(
                self._tr("save")
            )

        if cancel_button:
            cancel_button.setText(
                self._tr("cancel")
            )
        for widget, key in (
            (self.port_spin, "server_port_hint"),
            (self.ctx_spin, "context_size_hint"),
            (self.gpu_spin, "gpu_layers_hint"),
            (self.temp_spin, "temperature_hint"),
            (self.max_tokens_spin, "max_tokens_hint"),
        ):
            widget.setToolTip(self._tr(key))
        self._update_llama_status(self.llama_dir_edit.text())

    # -----------------------------------------------------
    # Directory selection
    # -----------------------------------------------------

    def _browse_llama_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            self._tr("llama_folder"),
        )

        if folder:
            self.llama_dir_edit.setText(folder)

    def _browse_gguf_dir(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self,
            self._tr("gguf_folder"),
        )

        if folder:
            self.gguf_dir_edit.setText(folder)

    # -----------------------------------------------------
    # llama.cpp validation
    # -----------------------------------------------------

    def _update_llama_status(
        self,
        path_str: str,
    ) -> None:
        available = bool(path_str.strip())
        executables = (
            find_llama_cpp_executables(path_str.strip())
            if available
            else None
        )
        tokens = get_theme_tokens(self.config_manager.app_config.theme)

        for badge, executable_key, executable in (
            (self.server_status_badge, "llama_server_exe", "server_exe"),
            (self.cli_status_badge, "llama_cli_exe", "cli_exe"),
        ):
            found = bool(executables and getattr(executables, executable))
            if available:
                text = self._tr("engine_badge_found" if found else "engine_badge_missing", name=self._tr(executable_key))
            else:
                text = self._tr("engine_badge_unconfigured", name=self._tr(executable_key))
            color = tokens["success"] if found else tokens["danger"] if available else tokens["muted"]
            badge.setText(text)
            badge.setStyleSheet(
                f"background: {tokens['surface2']}; color: {color}; "
                f"border: 1px solid {tokens['border']}; border-radius: 8px; "
                "padding: 6px 10px; font-weight: 600;"
            )

    # -----------------------------------------------------
    # Reset
    # -----------------------------------------------------

    def _on_reset_data(self) -> None:
        reply = QMessageBox.question(
            self,
            self._tr("reset_title"),
            self._tr("reset_question"),
            QMessageBox.StandardButton.Yes
            | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )

        if reply != QMessageBox.StandardButton.Yes:
            return

        self.config_manager.reset_all_data()

        QMessageBox.information(
            self,
            self._tr("reset_done_title"),
            self._tr("reset_done"),
        )

        self.language_changed.emit("en")
        self.accept()

    # -----------------------------------------------------
    # Save
    # -----------------------------------------------------

    def _save_and_accept(self) -> None:
        old_language = normalize_language(
            self.config_manager.app_config.language
        )

        new_language = self._selected_language()

        ai = self.config_manager.app_config.ai

        ai.llama_cpp_dir = (
            self.llama_dir_edit.text().strip()
        )

        ai.gguf_models_dir = (
            self.gguf_dir_edit.text().strip()
        )

        ai.server_port = self.port_spin.value()
        ai.ctx_size = self.ctx_spin.value()
        ai.gpu_layers = self.gpu_spin.value()
        ai.temperature = self.temp_spin.value()
        ai.max_tokens = self.max_tokens_spin.value()

        self.config_manager.app_config.theme = (
            self.theme_combo.currentData()
        )

        self.config_manager.app_config.language = (
            new_language
        )

        self.config_manager.app_config.save_data_enabled = (
            self.save_data_chk.isChecked()
        )
        self.config_manager.app_config.plugin_api_url = self.plugin_api_edit.text().strip()

        self.config_manager.save_global(
            force=True
        )

        if old_language != new_language:
            self.language_changed.emit(
                new_language
            )

        self.accept()
