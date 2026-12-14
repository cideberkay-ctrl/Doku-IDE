"""Non-blocking GGUF model loader and inference wrapper using llama-cpp-python."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QThread, Signal


class ModelLoadError(RuntimeError):
    """Raised when loading or running a GGUF model fails."""


class _LoadWorker(QThread):
    loaded = Signal(object, str)  # Llama instance, model_path
    failed = Signal(str)

    def __init__(self, model_path: str, n_ctx: int = 4096, n_gpu_layers: int = -1, parent=None) -> None:
        super().__init__(parent)
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_gpu_layers = n_gpu_layers

    def run(self) -> None:
        try:
            from llama_cpp import Llama  # type: ignore
        except ImportError:
            self.failed.emit(
                "llama-cpp-python yüklü değil. GGUF modellerini doğrudan çalıştırmak için "
                "'pip install llama-cpp-python' komutunu çalıştırın."
            )
            return

        try:
            llm = Llama(
                model_path=self.model_path,
                n_ctx=self.n_ctx,
                n_gpu_layers=self.n_gpu_layers,
                verbose=False,
            )
            self.loaded.emit(llm, self.model_path)
        except Exception as exc:
            self.failed.emit(f"GGUF modeli yüklenemedi ({Path(self.model_path).name}): {exc}")


class ModelLoader(QObject):
    """Manages loading, unloading, and running local GGUF models without freezing the UI."""

    status_changed = Signal(str, str)  # state ("unloaded"|"loading"|"loaded"|"error"), message

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._llm: Any = None
        self._loaded_path: str = ""
        self._state: str = "unloaded"
        self._worker: _LoadWorker | None = None

    @property
    def state(self) -> str:
        return self._state

    @property
    def loaded_model_path(self) -> str:
        return self._loaded_path

    @property
    def loaded_model_name(self) -> str:
        return Path(self._loaded_path).stem if self._loaded_path else ""

    def is_loaded(self) -> bool:
        return self._llm is not None and self._state == "loaded"

    def load_async(self, model_path: str | Path, n_ctx: int = 4096) -> None:
        path_str = str(Path(model_path).resolve())
        if self._worker and self._worker.isRunning():
            return
        if self._loaded_path == path_str and self.is_loaded():
            self.status_changed.emit("loaded", f"Model zaten yüklü: {Path(path_str).name}")
            return

        self.unload()
        self._state = "loading"
        self.status_changed.emit("loading", f"Model yükleniyor: {Path(path_str).name}...")

        self._worker = _LoadWorker(path_str, n_ctx=n_ctx, parent=self)
        self._worker.loaded.connect(self._on_loaded)
        self._worker.failed.connect(self._on_failed)
        self._worker.start()

    def _on_loaded(self, llm: Any, model_path: str) -> None:
        self._llm = llm
        self._loaded_path = model_path
        self._state = "loaded"
        self.status_changed.emit("loaded", f"Yüklü: {Path(model_path).name}")

    def _on_failed(self, err: str) -> None:
        self._llm = None
        self._loaded_path = ""
        self._state = "error"
        self.status_changed.emit("error", err)

    def unload(self) -> None:
        self._llm = None
        self._loaded_path = ""
        self._state = "unloaded"
        self.status_changed.emit("unloaded", "Model yüklü değil")

    def chat(
        self,
        messages: list[dict[str, str]],
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> tuple[str, int, int]:
        """Run chat completion on the currently loaded GGUF model.

        Returns (content, prompt_tokens, completion_tokens).
        """
        if not self.is_loaded():
            raise ModelLoadError("Önce bir GGUF modeli seçip yükleyin.")
        try:
            result = self._llm.create_chat_completion(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            choices = result.get("choices", [])
            content = choices[0]["message"]["content"] if choices else ""
            usage = result.get("usage", {})
            return (
                content,
                int(usage.get("prompt_tokens", 0) or 0),
                int(usage.get("completion_tokens", 0) or 0),
            )
        except Exception as exc:
            raise ModelLoadError(f"GGUF çıkarım hatası: {exc}") from exc
