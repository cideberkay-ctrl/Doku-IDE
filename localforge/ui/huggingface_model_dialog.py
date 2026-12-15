"""Hugging Face GGUF model browser and downloader for LocalForge."""

from __future__ import annotations

import re
import shutil
import threading
from pathlib import Path
from typing import Any
from urllib.parse import quote

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
)

from localforge.core.language_manager import LanguageManager
from localforge.core.system_monitor import get_system_stats


HF_API = "https://huggingface.co/api"
HF_DOWNLOAD = "https://huggingface.co"

USER_AGENT = "LocalForge-IDE/1.1"


# =========================================================
# HTTP CONNECTION
# =========================================================

def create_hf_session() -> requests.Session:
    """Create a retry-enabled HTTP session for Hugging Face."""

    session = requests.Session()

    retry = Retry(
        total=5,
        connect=5,
        read=0,
        status=5,
        backoff_factor=1.5,
        status_forcelist=(
            408,
            425,
            429,
            500,
            502,
            503,
            504,
        ),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
    )

    adapter = HTTPAdapter(
        max_retries=retry,
        pool_connections=4,
        pool_maxsize=4,
    )

    session.mount("https://", adapter)
    session.mount("http://", adapter)

    session.headers.update({
        "User-Agent": USER_AGENT,
        "Accept": "application/json",
    })

    return session


def connection_error_message(exc: Exception) -> str:
    """Create a useful network error message."""

    return (
        "Hugging Face bağlantısı kurulamadı.\n\n"
        f"Teknik hata: {exc}\n\n"
        "Kontrol edilecekler:\n"
        "1. İnternet bağlantısı çalışıyor mu?\n"
        "2. huggingface.co adresine erişilebiliyor mu?\n"
        "3. Güvenlik duvarı veya proxy bağlantıyı engelliyor mu?\n"
        "4. VPN bağlantısı varsa kapatıp tekrar deneyin.\n\n"
        "Not: Bağlantı hatası model dosyasının bozuk olduğu anlamına gelmez."
    )


# =========================================================
# GENERAL HELPERS
# =========================================================

def format_bytes(value: int | float) -> str:
    """Convert bytes into a readable size."""

    size = float(value)

    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}"

        size /= 1024

    return f"{size:.1f} TB"


def get_quantization(filename: str) -> str:
    """Detect common GGUF quantization labels."""

    name = filename.upper()

    patterns = (
        r"IQ\d+_[A-Z0-9_]+",
        r"Q[2-8]_[A-Z0-9_]+",
        r"F16",
        r"BF16",
        r"F32",
    )

    for pattern in patterns:
        match = re.search(pattern, name)

        if match:
            return match.group(0)

    return "Bilinmiyor"


def compatibility_report(
    size_bytes: int,
) -> tuple[int, str]:
    """Estimate approximate model memory compatibility.

    This is a rough estimate, not a benchmark or guarantee.
    Actual requirements depend on architecture, context size,
    KV cache, GPU offloading and runtime configuration.
    """

    if size_bytes <= 0:
        return 0, "Dosya boyutu bilinmiyor."

    try:
        stats = get_system_stats()

        ram_total = float(stats.ram_total_gb or 0)
        ram_used = float(stats.ram_used_gb or 0)

        vram_total = float(stats.vram_total_gb or 0)
        vram_used = float(stats.vram_used_gb or 0)

        ram_free = max(0.0, ram_total - ram_used)
        vram_free = max(0.0, vram_total - vram_used)

        model_gb = size_bytes / (1024 ** 3)

        # Approximation for model weights, runtime and some context.
        estimated_required = model_gb * 1.25 + 1.5
        estimated_available = ram_free + vram_free

        score = int(
            min(
                100,
                (estimated_available / estimated_required) * 100,
            )
        )

        # Do not assume VRAM can replace all system RAM.
        if ram_free < 1.0:
            score = min(score, 45)
        elif ram_free < 2.0:
            score = min(score, 65)

        if score >= 80:
            verdict = "Yüksek uyumluluk tahmini"
        elif score >= 50:
            verdict = "Orta uyumluluk - ayar gerekebilir"
        else:
            verdict = "Düşük uyumluluk - bellek yetersiz kalabilir"

        full_gpu_possible = (
            vram_free >= model_gb * 1.15 + 0.7
            and vram_free > 0
        )

        gpu_message = (
            "Tam GPU yükleme için VRAM yeterli görünüyor."
            if full_gpu_possible
            else "Tam GPU yükleme mümkün olmayabilir. "
                 "GPU katmanı azaltılması gerekebilir."
        )

        report = (
            f"{verdict}\n"
            f"Uyumluluk indeksi: {score}/100\n\n"
            f"Model boyutu: {model_gb:.2f} GB\n"
            f"Boş RAM: {ram_free:.1f} GB\n"
            f"Boş VRAM: {vram_free:.1f} GB\n"
            f"Tahmini ihtiyaç: {estimated_required:.1f} GB\n\n"
            f"{gpu_message}\n\n"
            "Bu sonuç yaklaşık bir tahmindir. Gerçek performansı "
            "garanti etmez."
        )

        return score, report

    except Exception as exc:
        return 0, f"Donanım analizi yapılamadı: {exc}"


def get_file_size(item: dict[str, Any]) -> int:
    """Get file size from Hugging Face tree metadata."""

    size = item.get("size")

    if isinstance(size, (int, float)):
        return int(size)

    lfs = item.get("lfs")

    if isinstance(lfs, dict):
        size = lfs.get("size")

        if isinstance(size, (int, float)):
            return int(size)

    return 0


# =========================================================
# MODEL SEARCH WORKER
# =========================================================

class ModelSearchWorker(QThread):
    """Search public model repositories."""

    search_done = Signal(list)
    error = Signal(str)

    def __init__(
        self,
        query: str,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.query = query

    def run(self) -> None:
        try:
            params = {
                "search": self.query or "GGUF",
                "sort": "downloads",
                "direction": "-1",
                "limit": 30,
            }

            with create_hf_session() as session:
                response = session.get(
                    f"{HF_API}/models",
                    params=params,
                    timeout=(15, 45),
                )

                response.raise_for_status()
                payload = response.json()

            if not isinstance(payload, list):
                raise ValueError(
                    "Hugging Face geçersiz model listesi döndürdü."
                )

            models: list[dict[str, Any]] = []

            for item in payload:
                if not isinstance(item, dict):
                    continue

                repo_id = (
                    item.get("id")
                    or item.get("modelId")
                )

                if not isinstance(repo_id, str):
                    continue

                models.append({
                    "id": repo_id,
                    "downloads": item.get("downloads", 0),
                    "likes": item.get("likes", 0),
                    "gated": item.get("gated", False),
                    "tags": item.get("tags", []),
                    "library": item.get("library_name", ""),
                })

            self.search_done.emit(models)

        except Exception as exc:
            self.error.emit(connection_error_message(exc))


# =========================================================
# MODEL FILES WORKER
# =========================================================

class ModelFilesWorker(QThread):
    """Fetch GGUF files from a model repository."""

    files_done = Signal(list)
    error = Signal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.repo_id = ""

    def run(self) -> None:
        try:
            repo = quote(self.repo_id, safe="/")

            url = (
                f"{HF_API}/models/{repo}/tree/main"
            )

            params = {
                "recursive": "true",
                "expand": "true",
            }

            files: list[dict[str, Any]] = []

            seen: set[str] = set()

            with create_hf_session() as session:
                for _page in range(20):
                    response = session.get(
                        url,
                        params=params,
                        timeout=(15, 60),
                    )

                    # Some API versions may not accept expand.
                    if response.status_code == 400 and params is not None and "expand" in params:
                        params = {"recursive": "true"}

                        response = session.get(
                            url,
                            params=params,
                            timeout=(15, 60),
                        )

                    response.raise_for_status()

                    payload = response.json()

                    if not isinstance(payload, list):
                        raise ValueError(
                            "Depo dosya listesi geçersiz."
                        )

                    for item in payload:
                        if not isinstance(item, dict):
                            continue

                        filename = item.get("path", "")

                        if (
                            not isinstance(filename, str)
                            or not filename.lower().endswith(".gguf")
                        ):
                            continue

                        if filename in seen:
                            continue

                        seen.add(filename)

                        files.append({
                            "path": filename,
                            "size": get_file_size(item),
                        })

                    next_link = response.links.get("next", {})
                    next_url = next_link.get("url")

                    if not next_url:
                        break

                    # The next URL already contains its query parameters.
                    url = next_url
                    params = None

            files.sort(
                key=lambda item: (
                    item["size"] == 0,
                    item["size"],
                    item["path"].lower(),
                )
            )

            self.files_done.emit(files)

        except Exception as exc:
            self.error.emit(connection_error_message(exc))


# =========================================================
# DOWNLOAD WORKER
# =========================================================

class ModelDownloadWorker(QThread):
    """Download a GGUF file with retry and partial-file resume."""

    progress = Signal(int, int, int)
    completed = Signal(str)
    error = Signal(str)
    cancelled = Signal()

    MAX_ATTEMPTS = 5
    CHUNK_SIZE = 1024 * 1024

    def __init__(
        self,
        repo_id: str,
        filename: str,
        destination: Path,
        expected_size: int = 0,
        parent=None,
    ) -> None:
        super().__init__(parent)

        self.repo_id = repo_id
        self.filename = filename
        self.destination = destination
        self.expected_size = expected_size

        self._stop_event = threading.Event()

    def request_stop(self) -> None:
        """Request download cancellation."""
        self._stop_event.set()

    def _finish_success(self, partial: Path) -> None:
        """Move completed partial download to final destination."""

        if self.destination.exists():
            self.destination.unlink()

        partial.replace(self.destination)

        self.completed.emit(
            str(self.destination)
        )

    def run(self) -> None:
        """Download one file with HTTP Range resume support."""

        partial = self.destination.with_name(
            self.destination.name + ".part"
        )

        repo = quote(self.repo_id, safe="/")
        filename = quote(self.filename, safe="/")

        url = (
            f"{HF_DOWNLOAD}/{repo}/resolve/main/{filename}"
        )

        last_error: Exception | None = None

        try:
            for attempt in range(self.MAX_ATTEMPTS):
                if self._stop_event.is_set():
                    self.cancelled.emit()
                    return

                current_size = (
                    partial.stat().st_size
                    if partial.exists()
                    else 0
                )

                # If a previous attempt already downloaded everything,
                # do not request the file again.
                if (
                    self.expected_size > 0
                    and current_size == self.expected_size
                ):
                    self._finish_success(partial)
                    return

                if (
                    self.expected_size > 0
                    and current_size > self.expected_size
                ):
                    partial.unlink(missing_ok=True)
                    current_size = 0

                headers: dict[str, str] = {}

                if current_size > 0:
                    headers["Range"] = (
                        f"bytes={current_size}-"
                    )

                try:
                    with create_hf_session() as session:
                        with session.get(
                            url,
                            headers=headers,
                            stream=True,
                            timeout=(20, 90),
                        ) as response:

                            if response.status_code == 416:
                                if (
                                    self.expected_size > 0
                                    and partial.exists()
                                    and partial.stat().st_size
                                    == self.expected_size
                                ):
                                    self._finish_success(partial)
                                    return

                                raise IOError(
                                    "Sunucu indirme devam isteğini kabul etmedi."
                                )

                            response.raise_for_status()

                            append_mode = False

                            if (
                                current_size > 0
                                and response.status_code == 206
                            ):
                                content_range = response.headers.get(
                                    "Content-Range",
                                    "",
                                )

                                match = re.match(
                                    r"bytes\s+(\d+)-(\d+)/(\d+|\*)",
                                    content_range,
                                )

                                if (
                                    match
                                    and int(match.group(1))
                                    == current_size
                                ):
                                    append_mode = True
                                else:
                                    raise IOError(
                                        "İndirme devam bilgisi doğrulanamadı."
                                    )

                            # Server ignored Range and returned 200.
                            # Restart this partial file from zero.
                            if (
                                current_size > 0
                                and response.status_code == 200
                            ):
                                current_size = 0
                                append_mode = False

                            content_length = response.headers.get(
                                "Content-Length"
                            )

                            response_length = (
                                int(content_length)
                                if content_length
                                and content_length.isdigit()
                                else 0
                            )

                            content_range = response.headers.get(
                                "Content-Range",
                                "",
                            )

                            range_match = re.match(
                                r"bytes\s+\d+-\d+/(\d+)",
                                content_range,
                            )

                            range_total = (
                                int(range_match.group(1))
                                if range_match
                                else 0
                            )

                            total = (
                                self.expected_size
                                or range_total
                                or response_length + current_size
                            )

                            mode = (
                                "ab"
                                if append_mode
                                else "wb"
                            )

                            downloaded = current_size

                            self.progress.emit(
                                (
                                    min(
                                        100,
                                        int(downloaded * 100 / total),
                                    )
                                    if total > 0
                                    else 0
                                ),
                                downloaded,
                                total,
                            )

                            with partial.open(mode) as output:
                                for chunk in response.iter_content(
                                    chunk_size=self.CHUNK_SIZE
                                ):
                                    if self._stop_event.is_set():
                                        output.flush()
                                        self.cancelled.emit()
                                        return

                                    if not chunk:
                                        continue

                                    output.write(chunk)
                                    downloaded += len(chunk)

                                    percent = (
                                        min(
                                            100,
                                            int(
                                                downloaded
                                                * 100
                                                / total
                                            ),
                                        )
                                        if total > 0
                                        else 0
                                    )

                                    self.progress.emit(
                                        percent,
                                        downloaded,
                                        total,
                                    )

                    actual_size = partial.stat().st_size

                    if (
                        self.expected_size > 0
                        and actual_size != self.expected_size
                    ):
                        raise IOError(
                            "İndirme boyutu beklenen değerle eşleşmedi. "
                            f"Beklenen: {self.expected_size}, "
                            f"Alınan: {actual_size}"
                        )

                    self._finish_success(partial)
                    return

                except Exception as exc:
                    last_error = exc

                    if self._stop_event.is_set():
                        self.cancelled.emit()
                        return

                    if attempt + 1 >= self.MAX_ATTEMPTS:
                        break

                    # Wait with cancellation support.
                    delay = min(2 ** attempt, 15)

                    if self._stop_event.wait(delay):
                        self.cancelled.emit()
                        return

            raise RuntimeError(
                f"{self.MAX_ATTEMPTS} denemeden sonra indirme tamamlanamadı.\n"
                f"Son hata: {last_error}\n\n"
                f"Kısmi dosya korunuyor: {partial.name}\n"
                "Yeniden denediğinde kaldığı yerden devam edilebilir."
            )

        except Exception as exc:
            if self._stop_event.is_set():
                self.cancelled.emit()
            else:
                self.error.emit(str(exc))


# =========================================================
# MAIN DIALOG
# =========================================================

class HuggingFaceModelDialog(QDialog):
    """Search, inspect and download Hugging Face GGUF models."""

    def __init__(
        self,
        models_dir: Path,
        parent=None,
        language_manager: LanguageManager | None = None,
    ) -> None:
        super().__init__(parent)

        self.language_manager = language_manager

        self.models_dir = Path(models_dir)

        self.downloaded_paths: list[str] = []

        self.search_worker: ModelSearchWorker | None = None
        self.files_worker: ModelFilesWorker | None = None
        self.download_worker: ModelDownloadWorker | None = None

        self.current_repo = ""
        self.current_file: dict[str, Any] | None = None

        self.setWindowTitle(
            "LocalForge - Hugging Face Model Merkezi"
        )

        self.resize(940, 680)
        self.setMinimumSize(760, 520)

        self._build_ui()
        if self.language_manager is not None:
            self.language_manager.language_changed.connect(self._retranslate)
        self._retranslate()

    # -----------------------------------------------------
    # UI
    # -----------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        self.title_label = QLabel("HUGGING FACE MODEL MERKEZİ")
        self.title_label.setStyleSheet(
            "font-size: 15pt; font-weight: bold;"
        )

        layout.addWidget(self.title_label)

        self.description_label = QLabel(
            "Modelleri ara, GGUF dosyalarını incele ve "
            "bilgisayarına uygunluğunu tahmin et."
        )

        self.description_label.setWordWrap(True)
        layout.addWidget(self.description_label)

        search_row = QHBoxLayout()

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            "Model ara: Qwen, Llama, Gemma, DeepSeek..."
        )

        self.search_button = QPushButton("Ara")
        self.search_button.setObjectName("primaryBtn")

        search_row.addWidget(self.search_input, 1)
        search_row.addWidget(self.search_button)

        layout.addLayout(search_row)

        splitter = QSplitter(
            Qt.Orientation.Horizontal
        )

        self.model_list = QListWidget()
        self.model_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        self.file_list = QListWidget()
        self.file_list.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection
        )

        splitter.addWidget(self.model_list)
        splitter.addWidget(self.file_list)
        splitter.setSizes([430, 450])

        layout.addWidget(splitter, 1)

        self.info_label = QLabel(
            "Bir model seçerek GGUF dosyalarını görüntüle."
        )

        self.info_label.setWordWrap(True)
        self.info_label.setMinimumHeight(130)

        layout.addWidget(self.info_label)

        self.status_label = QLabel("Hazır")
        layout.addWidget(self.status_label)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        layout.addWidget(self.progress_bar)

        button_row = QHBoxLayout()

        self.download_button = QPushButton(
            "Seçili GGUF Dosyasını İndir"
        )

        self.download_button.setObjectName("primaryBtn")
        self.download_button.setEnabled(False)

        self.cancel_button = QPushButton(
            "İndirmeyi Durdur"
        )

        self.cancel_button.setEnabled(False)

        self.close_button = QPushButton("Kapat")

        button_row.addWidget(
            self.download_button,
            1,
        )

        button_row.addWidget(self.cancel_button)
        button_row.addWidget(self.close_button)

        layout.addLayout(button_row)

        # Connect signals.
        self.search_button.clicked.connect(
            self.search_models
        )

        self.search_input.returnPressed.connect(
            self.search_models
        )

        self.model_list.currentItemChanged.connect(
            self._on_model_selected
        )

        self.file_list.currentItemChanged.connect(
            self._on_file_selected
        )

        self.download_button.clicked.connect(
            self.download_selected
        )

        self.cancel_button.clicked.connect(
            self.cancel_download
        )

        self.close_button.clicked.connect(
            self.close
        )

        self.search_input.setText("GGUF")
        self.search_models()

    def _tr(self, key: str, **values) -> str:
        return self.language_manager.tr(key, **values) if self.language_manager is not None else key.replace("_", " ").title()

    def _retranslate(self, *_args) -> None:
        if not hasattr(self, "search_button"):
            return
        self.setWindowTitle(self._tr("hf_title"))
        self.title_label.setText(self._tr("hf_panel_title"))
        self.description_label.setText(self._tr("hf_description"))
        self.search_input.setPlaceholderText(self._tr("hf_search_placeholder"))
        self.search_button.setText(self._tr("search"))
        self.info_label.setText(self._tr("hf_select_info"))
        self.status_label.setText(self._tr("ready"))
        self.download_button.setText(self._tr("hf_download_selected"))
        self.cancel_button.setText(self._tr("hf_cancel_download"))
        self.close_button.setText(self._tr("close"))

    # -----------------------------------------------------
    # Search
    # -----------------------------------------------------

    def search_models(self) -> None:
        if (
            self.search_worker is not None
            and self.search_worker.isRunning()
        ):
            return

        query = self.search_input.text().strip()

        self.model_list.clear()
        self.file_list.clear()

        self.current_repo = ""
        self.current_file = None

        self.download_button.setEnabled(False)

        self.status_label.setText(
            "Hugging Face modelleri aranıyor..."
        )

        self.search_button.setEnabled(False)

        worker = ModelSearchWorker(
            query,
            self,
        )

        self.search_worker = worker

        worker.search_done.connect(
            self._on_search_done
        )

        worker.error.connect(
            self._on_search_error
        )

        worker.finished.connect(
            self._on_search_finished
        )

        worker.start()

    def _on_search_done(
        self,
        models: list[dict[str, Any]],
    ) -> None:
        self.model_list.clear()

        for model in models:
            repo_id = model["id"]

            downloads = model.get("downloads", 0)
            likes = model.get("likes", 0)

            label = (
                f"{repo_id}\n"
                f"İndirme: {downloads:,} | "
                f"Beğeni: {likes:,}"
            )

            if model.get("gated"):
                label += " | GATED"

            item = QListWidgetItem(label)

            item.setData(
                Qt.ItemDataRole.UserRole,
                model,
            )

            self.model_list.addItem(item)

        self.status_label.setText(
            f"{len(models)} model bulundu. "
            "Bir model seçerek dosyalarını görüntüle."
        )

    def _on_search_error(
        self,
        message: str,
    ) -> None:
        self.status_label.setText(
            "Arama başarısız."
        )

        QMessageBox.warning(
            self,
            "Hugging Face Arama Hatası",
            message,
        )

    def _on_search_finished(self) -> None:
        self.search_button.setEnabled(True)

    # -----------------------------------------------------
    # Model selection
    # -----------------------------------------------------

    def _on_model_selected(
        self,
        current: QListWidgetItem | None,
        previous: QListWidgetItem | None,
    ) -> None:
        del previous

        if current is None:
            return

        model = current.data(
            Qt.ItemDataRole.UserRole
        )

        if not isinstance(model, dict):
            return

        repo_id = model.get("id")

        if not isinstance(repo_id, str):
            return

        if (
            self.files_worker is not None
            and self.files_worker.isRunning()
        ):
            self.status_label.setText(
                "Önceki dosya listesi isteği tamamlanıyor."
            )
            return

        self.current_repo = repo_id
        self.current_file = None

        self.file_list.clear()
        self.download_button.setEnabled(False)

        self.status_label.setText(
            f"{repo_id} dosyaları alınıyor..."
        )

        worker = ModelFilesWorker(parent=self)
        worker.repo_id = repo_id

        self.files_worker = worker

        worker.files_done.connect(
            self._on_files_done
        )

        worker.error.connect(
            self._on_files_error
        )

        worker.start()

    # -----------------------------------------------------
    # GGUF files
    # -----------------------------------------------------

    def _on_files_done(
        self,
        files: list[dict[str, Any]],
    ) -> None:
        self.file_list.clear()

        for file_info in files:
            filename = file_info["path"]
            size = file_info["size"]

            size_text = (
                format_bytes(size)
                if size
                else "Boyut bilinmiyor"
            )

            label = (
                f"{filename}\n"
                f"{size_text} | {get_quantization(filename)}"
            )

            item = QListWidgetItem(label)

            item.setData(
                Qt.ItemDataRole.UserRole,
                file_info,
            )

            self.file_list.addItem(item)

        self.status_label.setText(
            f"{len(files)} GGUF dosyası bulundu."
            if files
            else "Bu depoda GGUF dosyası bulunamadı."
        )

    def _on_files_error(
        self,
        message: str,
    ) -> None:
        self.status_label.setText(
            "Dosya listesi alınamadı."
        )

        QMessageBox.warning(
            self,
            "Model Dosyaları",
            message,
        )

    # -----------------------------------------------------
    # File selection and hardware analysis
    # -----------------------------------------------------

    def _on_file_selected(
        self,
        current: QListWidgetItem | None,
        previous: QListWidgetItem | None,
    ) -> None:
        del previous

        if current is None:
            self.current_file = None
            self.download_button.setEnabled(False)
            return

        file_info = current.data(
            Qt.ItemDataRole.UserRole
        )

        if not isinstance(file_info, dict):
            return

        self.current_file = file_info

        filename = str(file_info["path"])
        size = int(file_info.get("size", 0))

        self.download_button.setEnabled(
            bool(self.current_repo)
        )

        score, report = compatibility_report(size)

        size_text = (
            format_bytes(size)
            if size
            else "Bilinmiyor"
        )

        self.info_label.setText(
            f"Dosya: {filename}\n"
            f"Boyut: {size_text}\n"
            f"Quantization: {get_quantization(filename)}\n\n"
            f"{report}"
        )

        if score >= 80:
            self.info_label.setStyleSheet(
                "color: #43d17d;"
            )

        elif score >= 50:
            self.info_label.setStyleSheet(
                "color: #eabf55;"
            )

        else:
            self.info_label.setStyleSheet(
                "color: #e36b78;"
            )

    # -----------------------------------------------------
    # Download
    # -----------------------------------------------------

    def download_selected(self) -> None:
        if not self.current_repo or not self.current_file:
            return

        filename = str(
            self.current_file["path"]
        )

        if not filename.lower().endswith(".gguf"):
            QMessageBox.warning(
                self,
                "Geçersiz Dosya",
                "Yalnızca GGUF dosyaları indirilebilir.",
            )
            return

        size = int(
            self.current_file.get("size", 0)
        )

        # Use only the filename, never a remote path as a local path.
        safe_name = Path(
            filename.replace("\\", "/")
        ).name

        if not safe_name:
            return

        try:
            self.models_dir.mkdir(
                parents=True,
                exist_ok=True,
            )

            destination = (
                self.models_dir / safe_name
            )

            free_disk = shutil.disk_usage(
                self.models_dir
            ).free

        except OSError as exc:
            QMessageBox.critical(
                self,
                "Model Klasörü Hatası",
                str(exc),
            )
            return

        if size > 0:
            required = int(size * 1.05)

            if free_disk < required:
                QMessageBox.warning(
                    self,
                    "Disk Alanı Yetersiz",
                    f"İndirme için yeterli alan yok.\n\n"
                    f"Gerekli: {format_bytes(required)}\n"
                    f"Boş alan: {format_bytes(free_disk)}",
                )
                return

        if destination.exists():
            answer = QMessageBox.question(
                self,
                "Dosya Zaten Var",
                f"{safe_name} zaten mevcut.\n"
                "Üzerine yazılsın mı?",
                QMessageBox.StandardButton.Yes
                | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )

            if answer != QMessageBox.StandardButton.Yes:
                return

        partial = destination.with_name(
            destination.name + ".part"
        )

        worker = ModelDownloadWorker(
            repo_id=self.current_repo,
            filename=filename,
            destination=destination,
            expected_size=size,
            parent=self,
        )

        self.download_worker = worker

        worker.progress.connect(
            self._on_download_progress
        )

        worker.completed.connect(
            self._on_download_completed
        )

        worker.error.connect(
            self._on_download_error
        )

        worker.cancelled.connect(
            self._on_download_cancelled
        )

        self.download_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.search_button.setEnabled(False)

        self.status_label.setText(
            "İndirme başlatıldı..."
        )

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)

        if partial.exists():
            self.status_label.setText(
                "Yarım kalan indirme devam ettirilecek..."
            )

        worker.start()

    def _on_download_progress(
        self,
        percent: int,
        downloaded: int,
        total: int,
    ) -> None:
        if total <= 0:
            self.progress_bar.setRange(0, 0)

            self.status_label.setText(
                f"İndiriliyor: {format_bytes(downloaded)}"
            )
            return

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(percent)

        self.status_label.setText(
            f"İndiriliyor: {format_bytes(downloaded)} / "
            f"{format_bytes(total)} ({percent}%)"
        )

    def _on_download_completed(
        self,
        path: str,
    ) -> None:
        if path not in self.downloaded_paths:
            self.downloaded_paths.append(path)

        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(100)

        self.status_label.setText(
            f"İndirme tamamlandı: {Path(path).name}"
        )

        self._download_finished_ui()

        QMessageBox.information(
            self,
            "İndirme Tamamlandı",
            f"Model başarıyla indirildi:\n{path}\n\n"
            "Ana model listesini yenileyerek yükleyebilirsin.",
        )

    def _on_download_error(
        self,
        message: str,
    ) -> None:
        self.status_label.setText(
            "İndirme başarısız."
        )

        self._download_finished_ui()

        QMessageBox.critical(
            self,
            "İndirme Hatası",
            message,
        )

    def _on_download_cancelled(self) -> None:
        self.status_label.setText(
            "İndirme durduruldu. Kısmi dosya korundu; tekrar deneyebilirsin."
        )

        self._download_finished_ui()

    def _download_finished_ui(self) -> None:
        self.download_button.setEnabled(
            self.current_file is not None
        )

        self.cancel_button.setEnabled(False)
        self.search_button.setEnabled(True)

        self.progress_bar.setRange(0, 100)

    def cancel_download(self) -> None:
        if (
            self.download_worker is not None
            and self.download_worker.isRunning()
        ):
            self.cancel_button.setEnabled(False)

            self.status_label.setText(
                "İndirme durduruluyor..."
            )

            self.download_worker.request_stop()

    # -----------------------------------------------------
    # Safe window close
    # -----------------------------------------------------

    def closeEvent(self, event) -> None:
        workers = (
            self.search_worker,
            self.files_worker,
            self.download_worker,
        )

        running = any(
            worker is not None and worker.isRunning()
            for worker in workers
        )

        if running:
            QMessageBox.information(
                self,
                "İşlem Devam Ediyor",
                "Devam eden işlem tamamlanmadan pencere kapatılamaz.\n"
                "İndirme sürüyorsa önce durdurabilirsin.",
            )

            event.ignore()
            return

        event.accept()
