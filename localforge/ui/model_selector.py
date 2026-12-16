"""Toolbar GGUF model selector with Hugging Face downloads."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QFileDialog,
    QSizePolicy,
    QWidget,
)

from localforge.core.config import ConfigManager
from localforge.core.icon_manager import IconManager
from localforge.core.language_manager import LanguageManager
from localforge.core.llama_engine import (
    LlamaServerManager,
    check_cuda_support,
    find_llama_cpp_executables,
)
from localforge.core.model_scanner import (
    GGUFModelInfo,
    ModelScanner,
    format_size,
)
from localforge.core.system_monitor import (
    get_system_stats,
    recommend_model_settings,
)
from localforge.ui.huggingface_model_dialog import (
    HuggingFaceModelDialog,
)


class ModelSelectorWidget(QWidget):
    """GGUF selector, Hugging Face browser and model controls."""

    def __init__(
        self,
        config_manager: ConfigManager,
        server_manager: LlamaServerManager,
        icon_manager: IconManager,
        parent: QWidget | None = None,
        language_manager: LanguageManager | None = None,
    ) -> None:
        super().__init__(parent)

        self.config_manager = config_manager
        self.server_manager = server_manager
        self.icon_manager = icon_manager
        self.language_manager = language_manager

        self.scanner = ModelScanner()
        self._models: list[GGUFModelInfo] = []

        self._build_ui()
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

        self.server_manager.status_changed.connect(
            self._on_server_status
        )

        self.refresh_models()

    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(6)
        layout = QHBoxLayout()

        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.combo = QComboBox(self)
        self.combo.setMinimumWidth(0)
        self.combo.setMaximumWidth(240)
        self.combo.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.combo.setMinimumContentsLength(18)
        self.combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )

        self.btn_refresh = QPushButton("Refresh", self)
        self.btn_refresh.setToolTip("Rescan the GGUF model directory")

        self.btn_huggingface = QPushButton("Download Model", self)
        self.btn_huggingface.setToolTip("Search and download GGUF models from Hugging Face")

        self.btn_load = QPushButton("Load", self)
        self.btn_load.setObjectName("primaryBtn")

        self.btn_stop = QPushButton("Stop", self)
        self.btn_stop.setObjectName("dangerBtn")
        self.btn_stop.setEnabled(False)

        self.status_lbl = QLabel("Model: Offline", self)
        self.status_lbl.setMaximumWidth(120)
        self.status_lbl.setMinimumWidth(0)
        self.status_lbl.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.status_lbl.setStyleSheet(
            "color: #a6adc8;"
        )

        self.gguf_label = QLabel("GGUF Model:", self)
        layout.addWidget(self.gguf_label)
        layout.addWidget(self.combo)
        layout.addWidget(self.status_lbl)
        outer.addLayout(layout)

        controls = QHBoxLayout()
        controls.setSpacing(6)
        controls.addWidget(self.btn_refresh)
        controls.addWidget(self.btn_huggingface, 1)
        controls.addWidget(self.btn_load, 1)
        controls.addWidget(self.btn_stop, 1)
        for button in (self.btn_refresh, self.btn_huggingface, self.btn_load, self.btn_stop):
            button.setMinimumWidth(0)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setMinimumHeight(32)
        outer.addLayout(controls)

        self.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Fixed,
        )
        self.setMinimumWidth(0)
        self.setMinimumHeight(88)
        self.setMaximumHeight(110)

        self.btn_refresh.clicked.connect(
            self.refresh_models
        )

        self.btn_huggingface.clicked.connect(
            self._open_huggingface
        )

        self.btn_load.clicked.connect(
            self._on_load_clicked
        )

        self.btn_stop.clicked.connect(
            self.server_manager.stop_server
        )

    def refresh_models(self) -> None:
        """Rescan the configured GGUF model directory."""

        models_dir = (
            self.config_manager.app_config.ai.gguf_models_dir
        )

        self._models = (
            self.scanner.scan(models_dir)
            if models_dir
            else []
        )

        self.combo.blockSignals(True)
        self.combo.clear()

        if not self._models:
            self.combo.addItem(
                self._tr("model_not_found"),
                "",
            )

            self.btn_load.setEnabled(False)

        else:
            self.btn_load.setEnabled(True)

            for model in self._models:
                icon = self.icon_manager.get_model_icon(
                    model.name
                )

                label = (
                    f"{model.name} "
                    f"({format_size(model.size_bytes)})"
                )

                self.combo.addItem(
                    icon,
                    label,
                    str(model.path),
                )

                index = self.combo.count() - 1

                self.combo.setItemData(
                    index,
                    str(model.path),
                    Qt.ItemDataRole.ToolTipRole,
                )

            ai_config = self.config_manager.app_config.ai

            last = ai_config.last_gguf_model
            default = ai_config.default_gguf_model
            target = last or default

            if target:
                for index in range(self.combo.count()):
                    if self.combo.itemData(index) == target:
                        self.combo.setCurrentIndex(index)
                        break

        self.combo.blockSignals(False)

    def _open_huggingface(self) -> None:
        """Open the Hugging Face browser."""

        ai_config = self.config_manager.app_config.ai

        models_dir = (
            Path(ai_config.gguf_models_dir).expanduser()
            if ai_config.gguf_models_dir
            else None
        )

        if models_dir is None:
            selected = QFileDialog.getExistingDirectory(
                self,
                self._tr("model_folder_title"),
                str(Path.home()),
            )

            if not selected:
                return

            models_dir = Path(selected)

            ai_config.gguf_models_dir = str(models_dir)
            self.config_manager.save_global()

        try:
            models_dir.mkdir(
                parents=True,
                exist_ok=True,
            )
        except OSError as exc:
            QMessageBox.critical(
                self,
                "Model Klasörü Hatası",
                str(exc),
            )
            return

        dialog = HuggingFaceModelDialog(
            models_dir=models_dir,
            parent=self,
            language_manager=self.language_manager,
        )

        main_window = self.window()
        if hasattr(main_window, "show_model_center"):
            main_window.show_model_center(dialog)
        else:
            dialog.show()

        # The embedded panel refreshes the selector after downloads through
        # MainWindow; no modal exec loop is used here.

            self.status_lbl.setText(
                self._tr("model_download_ready")
            )

    def _on_load_clicked(self) -> None:
        """Load the selected GGUF model using llama-server."""

        path = self.combo.currentData()

        if not path:
            return

        ai_config = self.config_manager.app_config.ai

        exes = find_llama_cpp_executables(
            ai_config.llama_cpp_dir
        )

        if not exes.is_valid or exes.server_exe is None:
            QMessageBox.warning(
                self,
                "llama.cpp Bulunamadı",
                "llama-server.exe bulunamadı.\n"
                "Lütfen Ayarlar menüsünden geçerli bir "
                "llama.cpp klasörü seçin.",
            )
            return

        ai_config.last_gguf_model = str(path)
        ai_config.model_name = Path(path).stem

        self.config_manager.save_global()

        model_file = Path(path)

        if model_file.is_file():
            try:
                stats = get_system_stats()

                recommendation = recommend_model_settings(
                    model_file.stat().st_size,
                    stats,
                )

                if recommendation.get("warning"):
                    QMessageBox.warning(
                        self,
                        "Bellek Uyarısı",
                        str(recommendation["warning"]),
                    )

                if (
                    not check_cuda_support(exes.server_exe)
                    and stats.vram_total_gb > 0
                ):
                    self.status_lbl.setText(
                        self._tr("cuda_warning")
                    )

            except Exception as exc:
                QMessageBox.warning(
                    self,
                    self._tr("hardware_check"),
                    self._tr("hardware_check_error", error=str(exc)),
                )

        self.server_manager.start_model(
            server_exe=exes.server_exe,
            model_path=path,
            port=ai_config.server_port,
            ctx_size=ai_config.ctx_size,
            gpu_layers=ai_config.gpu_layers,
        )

    def _on_server_status(
        self,
        state: str,
        message: str,
    ) -> None:
        self.status_lbl.setText(message)

        if state == "running":
            self.status_lbl.setStyleSheet(
                "color: #a6e3a1; font-weight: bold;"
            )
            self.btn_stop.setEnabled(True)
            self.btn_load.setEnabled(True)

        elif state == "starting":
            self.status_lbl.setStyleSheet(
                "color: #f9e2af;"
            )
            self.btn_stop.setEnabled(True)
            self.btn_load.setEnabled(False)

        elif state == "error":
            self.status_lbl.setStyleSheet(
                "color: #f38ba8;"
            )
            self.btn_stop.setEnabled(False)
            self.btn_load.setEnabled(bool(self._models))

        else:
            self.status_lbl.setStyleSheet(
                "color: #a6adc8;"
            )
            self.btn_stop.setEnabled(False)
            self.btn_load.setEnabled(bool(self._models))

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(key, **values) if self.language_manager is not None else key.replace("_", " ").title()

    def _retranslate(self, *_args) -> None:
        if not hasattr(self, "btn_refresh"):
            return
        self.btn_refresh.setText(self._tr("refresh"))
        self.btn_refresh.setToolTip(self._tr("rescan_models"))
        self.btn_huggingface.setText(self._tr("download_model"))
        self.btn_huggingface.setToolTip(self._tr("browse_huggingface"))
        self.btn_load.setText(self._tr("load"))
        self.btn_stop.setText(self._tr("stop"))
        self.gguf_label.setText(self._tr("gguf_model"))
        self.refresh_models()
