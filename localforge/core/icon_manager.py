"""Dynamic external icon and brand matching system for LocalForge IDE."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QStyle

from localforge.core.paths import resource_root


SUPPORTED_ICON_EXTS = (".png", ".svg", ".ico")

BRAND_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("llama", ("llama", "codellama", "meta-llama")),
    ("qwen", ("qwen",)),
    ("deepseek", ("deepseek",)),
    ("mistral", ("mistral", "mixtral")),
    ("gemma", ("gemma",)),
    ("phi", ("phi-", "phi2", "phi3", "phi4")),
    ("google", ("google", "gemini")),
    ("microsoft", ("microsoft",)),
    ("ollama", ("ollama",)),
)


class IconManager:
    """Loads custom icons from icons/ directory with brand matching and fallbacks."""

    def __init__(self, icons_root: Path | None = None) -> None:
        self.icons_root = (icons_root or (resource_root() / "icons")).resolve()
        self._cache: dict[str, Path] = {}
        self.refresh()

    def ensure_directories(self) -> None:
        if getattr(sys, "frozen", False):
            return
        for sub in ("brands", "models", "filetypes", "app", "themes"):
            (self.icons_root / sub).mkdir(parents=True, exist_ok=True)

    def refresh(self) -> None:
        """Rescan the icons/ directory for .png, .svg, and .ico files."""
        self.ensure_directories()
        self._cache.clear()
        for sub in ("brands", "models", "filetypes", "app", "themes"):
            folder = self.icons_root / sub
            if not folder.is_dir():
                continue
            for path in sorted(folder.iterdir()):
                if path.is_file() and path.suffix.lower() in SUPPORTED_ICON_EXTS:
                    key = f"{sub}/{path.stem.lower()}"
                    if key not in self._cache:
                        self._cache[key] = path

    def detect_brand(self, model_name: str, explicit_brand: str = "") -> str:
        """Detect brand key from explicit brand or model filename."""
        if explicit_brand:
            return explicit_brand.strip().lower()
        lowered = model_name.lower()
        for brand, keywords in BRAND_KEYWORDS:
            if any(kw in lowered for kw in keywords):
                return brand
        return "default_ai"

    def _load_qicon(self, key: str) -> QIcon | None:
        path = self._cache.get(key)
        if path and path.exists():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon
        return None

    def get_model_icon(self, model_name: str, explicit_brand: str = "") -> QIcon:
        """Return icon for a model (exact model match -> brand match -> default_ai -> Qt fallback)."""
        exact = self._load_qicon(f"models/{model_name.lower()}")
        if exact:
            return exact
        brand = self.detect_brand(model_name, explicit_brand)
        brand_icon = self._load_qicon(f"brands/{brand}")
        if brand_icon:
            return brand_icon
        default_ai = self._load_qicon("brands/default_ai")
        if default_ai:
            return default_ai
        return self._qt_fallback(QStyle.StandardPixmap.SP_ComputerIcon)

    def get_provider_icon(self, provider: str) -> QIcon:
        """Return icon for an AI provider."""
        icon = self._load_qicon(f"brands/{provider.lower()}")
        if icon:
            return icon
        return self._qt_fallback(QStyle.StandardPixmap.SP_DriveNetIcon)

    def get_filetype_icon(self, filename: str) -> QIcon:
        """Return icon for a file extension."""
        ext = Path(filename).suffix.lstrip(".").lower()
        if ext:
            icon = self._load_qicon(f"filetypes/{ext}")
            if icon:
                return icon
        return self._qt_fallback(QStyle.StandardPixmap.SP_FileIcon)

    def get_app_logo(self) -> QIcon:
        """Return custom application logo from icons/app/ or default Qt icon."""
        for name in ("logo", "app", "localforge"):
            icon = self._load_qicon(f"app/{name}")
            if icon:
                return icon
        return self._qt_fallback(QStyle.StandardPixmap.SP_DesktopIcon)

    def _qt_fallback(self, std_pixmap: QStyle.StandardPixmap) -> QIcon:
        app = QApplication.instance()
        if app is not None:
            return app.style().standardIcon(std_pixmap)
        return QIcon()
