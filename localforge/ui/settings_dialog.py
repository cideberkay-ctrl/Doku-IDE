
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
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from localforge.core.config import (
    ConfigManager,
    normalize_language,
)
from localforge.core.language_manager import LanguageManager
from localforge.core.llama_engine import find_llama_cpp_executables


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

        self._theme_keys = [
            "dark",
            "light",
            "forest",
            "ocean",
            "midnight",
        ]

        self.setMinimumWidth(540)

        self._build_ui()

        self._retranslate()
        self._update_llama_status(
            self.llama_dir_edit.text()
        )

    # -----------------------------------------------------
    # Translation
    # -----------------------------------------------------

    def _selected_language(self) -> str:
        return normalize_language(
            self.language_combo.currentData() or "tr"
        )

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

    # -----------------------------------------------------
    # UI
    # -----------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        # Language
        self.language_combo = QComboBox(self)
        self.language_combo.addItem("Türkçe", "tr")
        self.language_combo.addItem("English", "en")

        language = normalize_language(
            self.config_manager.app_config.language
        )

        index = self.language_combo.findData(language)

        if index >= 0:
            self.language_combo.setCurrentIndex(index)

        self._add_row(
            form,
            "language",
            self.language_combo,
        )

        # llama.cpp directory
        self.llama_dir_edit = QLineEdit(
            self.config_manager.app_config.ai.llama_cpp_dir
        )

        self.btn_browse_llama = QPushButton(self)

        self.btn_browse_llama.clicked.connect(
            self._browse_llama_dir
        )

        llama_row = QHBoxLayout()
        llama_row.addWidget(self.llama_dir_edit, 1)
        llama_row.addWidget(self.btn_browse_llama)

        self._add_row(
            form,
            "llama_directory",
            llama_row,
        )

        # Detected engine
        self.llama_status_lbl = QLabel("")
        self._add_row(
            form,
            "detected_engine",
            self.llama_status_lbl,
        )

        self.llama_dir_edit.textChanged.connect(
            self._update_llama_status
        )

        # GGUF models directory
        self.gguf_dir_edit = QLineEdit(
            self.config_manager.app_config.ai.gguf_models_dir
        )

        self.btn_browse_gguf = QPushButton(self)

        self.btn_browse_gguf.clicked.connect(
            self._browse_gguf_dir
        )

        gguf_row = QHBoxLayout()
        gguf_row.addWidget(self.gguf_dir_edit, 1)
        gguf_row.addWidget(self.btn_browse_gguf)

        self._add_row(
            form,
            "gguf_directory",
            gguf_row,
        )

        # Server port
        self.port_spin = QSpinBox()
        self.port_spin.setRange(1024, 65535)
        self.port_spin.setValue(
            self.config_manager.app_config.ai.server_port
        )

        self._add_row(
            form,
            "server_port",
            self.port_spin,
        )

        # Context size
        self.ctx_spin = QSpinBox()
        self.ctx_spin.setRange(512, 131072)
        self.ctx_spin.setSingleStep(512)
        self.ctx_spin.setValue(
            self.config_manager.app_config.ai.ctx_size
        )

        self._add_row(
            form,
            "context_size",
            self.ctx_spin,
        )

        # GPU layers
        self.gpu_spin = QSpinBox()
        self.gpu_spin.setRange(-1, 256)
        self.gpu_spin.setValue(
            self.config_manager.app_config.ai.gpu_layers
        )

        self._add_row(
            form,
            "gpu_layers",
            self.gpu_spin,
        )

        # Temperature
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.05)
        self.temp_spin.setDecimals(2)
        self.temp_spin.setValue(
            self.config_manager.app_config.ai.temperature
        )

        self._add_row(
            form,
            "temperature",
            self.temp_spin,
        )

        # Max tokens
        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(128, 32768)
        self.max_tokens_spin.setSingleStep(256)
        self.max_tokens_spin.setValue(
            self.config_manager.app_config.ai.max_tokens
        )

        self._add_row(
            form,
            "max_tokens",
            self.max_tokens_spin,
        )

        # Theme
        self.theme_combo = QComboBox(self)

        current_theme = (
            self.config_manager.app_config.theme
        )

        if current_theme not in self._theme_keys:
            self._theme_keys.append(current_theme)

        for theme in self._theme_keys:
            self.theme_combo.addItem(
                theme,
                theme,
            )

        theme_index = self.theme_combo.findData(
            current_theme
        )

        if theme_index >= 0:
            self.theme_combo.setCurrentIndex(theme_index)

        self._add_row(
            form,
            "theme",
            self.theme_combo,
        )

        # Save data
        self.save_data_chk = QCheckBox(self)
        self.save_data_chk.setChecked(
            self.config_manager.app_config.save_data_enabled
        )

        self._add_row(
            form,
            "data_saving",
            self.save_data_chk,
        )

        # Reset
        self.btn_reset_data = QPushButton(self)
        self.btn_reset_data.setObjectName("dangerBtn")

        self.btn_reset_data.clicked.connect(
            self._on_reset_data
        )

        self._add_row(
            form,
            "reset",
            self.btn_reset_data,
        )

        layout.addLayout(form)

        # Dialog buttons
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

        layout.addWidget(self.buttons)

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
        if not path_str.strip():
            self.llama_status_lbl.setText(
                self._tr("not_selected")
            )

            self.llama_status_lbl.setStyleSheet(
                "color: #a6adc8;"
            )

            return

        executables = find_llama_cpp_executables(
            path_str.strip()
        )

        if (
            executables.is_valid
            and executables.server_exe
        ):
            cli_info = (
                " | " + self._tr("cli_found")
                if executables.cli_exe
                else ""
            )

            self.llama_status_lbl.setText(
                self._tr("engine_found") + cli_info
            )

            self.llama_status_lbl.setStyleSheet(
                "color: #a6e3a1;"
            )

        else:
            self.llama_status_lbl.setText(
                self._tr("engine_not_found")
            )

            self.llama_status_lbl.setStyleSheet(
                "color: #f38ba8;"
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

        self.language_changed.emit("tr")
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

        self.config_manager.save_global(
            force=True
        )

        if old_language != new_language:
            self.language_changed.emit(
                new_language
            )

        self.accept()
