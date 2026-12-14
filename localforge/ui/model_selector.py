
"""Toolbar GGUF model selector with Hugging Face downloads."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QFileDialog,
    QWidget,
)

from localforge.core.config import ConfigManager
from localforge.core.icon_manager import IconManager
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
    ) -> None:
        super().__init__(parent)

        self.config_manager = config_manager
        self.server_manager = server_manager
        self.icon_manager = icon_manager

        self.scanner = ModelScanner()
        self._models: list[GGUFModelInfo] = []

        self._build_ui()

        self.server_manager.status_changed.connect(
            self._on_server_status
        )

        self.refresh_models()

    def _build_ui(self) -> None:
        layout = QHBoxLayout(self)

        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        self.combo = QComboBox(self)
        self.combo.setMinimumWidth(240)

        self.combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToContents
        )

        self.btn_refresh = QPushButton("Yenile", self)
        self.btn_refresh.setToolTip(
            "GGUF model klasörünü yeniden tara"
        )

        self.btn_huggingface = QPushButton(
            "Model İndir",
            self,
        )
        self.btn_huggingface.setToolTip(
            "Hugging Face üzerinden GGUF model ara ve indir"
        )

        self.btn_load = QPushButton("Yükle", self)
        self.btn_load.setObjectName("primaryBtn")

        self.btn_stop = QPushButton("Durdur", self)
        self.btn_stop.setObjectName("dangerBtn")
        self.btn_stop.setEnabled(False)

        self.status_lbl = QLabel("Model: Kapalı", self)
        self.status_lbl.setStyleSheet(
            "color: #a6adc8;"
        )

        layout.addWidget(
            QLabel("GGUF Model:", self)
        )
        layout.addWidget(self.combo)
        layout.addWidget(self.btn_refresh)
        layout.addWidget(self.btn_huggingface)
        layout.addWidget(self.btn_load)
        layout.addWidget(self.btn_stop)
        layout.addWidget(self.status_lbl)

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
                "Model bulunamadı (Model İndir veya Ayarlar)",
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
                "GGUF Modellerinin Kaydedileceği Klasör",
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
        )

        dialog.exec()

        downloaded_paths = list(
            dialog.downloaded_paths
        )

        self.refresh_models()

        # Select the most recently downloaded model,
        # but do not automatically start the server.
        if downloaded_paths:
            target = downloaded_paths[-1]

            for index in range(self.combo.count()):
                if self.combo.itemData(index) == target:
                    self.combo.setCurrentIndex(index)
                    break

            self.status_lbl.setText(
                "Model indirildi; yüklemeye hazır."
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
                        "Uyarı: CUDA DLL bulunamadı (CPU modu)"
                    )

            except Exception as exc:
                QMessageBox.warning(
                    self,
                    "Donanım Kontrolü",
                    f"Donanım önerisi alınamadı: {exc}",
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
