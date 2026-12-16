"""Extensible Python Plugin System for LocalForge IDE."""

from __future__ import annotations

import importlib.util
import json
import shutil
import tempfile
import urllib.request
import urllib.parse
import zipfile
import re
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from localforge.core.paths import legacy_plugins_path, user_data_root


@dataclass
class PluginMetadata:
    """Metadata loaded from plugins/<name>/plugin.json."""

    id: str
    name: str
    version: str = "1.0.0"
    description: str = ""
    author: str = ""
    entry: str = "plugin.py"
    folder: Path = field(default_factory=Path)


class PluginContext:
    """Safe API context passed to plugins when enabled."""

    def __init__(self, main_window: Any = None, config: dict[str, Any] | None = None) -> None:
        self.main_window = main_window
        self.config: dict[str, Any] = config or {}

    def log(self, message: str) -> None:
        if self.main_window and hasattr(self.main_window, "terminal"):
            self.main_window.terminal.log_history(f"[Eklenti] {message}")


class LocalForgePlugin(ABC):
    """Base class that all LocalForge IDE plugins must inherit from."""

    @abstractmethod
    def on_load(self, context: PluginContext) -> None:
        """Called when the plugin is enabled."""

    def on_unload(self, context: PluginContext) -> None:
        """Called when the plugin is disabled."""


class PluginManager:
    """Discovers, loads, enables, and disables plugins in the plugins/ directory."""

    def __init__(self, plugins_dir: Path | None = None) -> None:
        self.plugins_dir = (plugins_dir or (user_data_root() / "plugins")).resolve()
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        legacy_plugins = legacy_plugins_path()
        if plugins_dir is None and legacy_plugins.is_dir() and legacy_plugins.resolve() != self.plugins_dir:
            for source in legacy_plugins.iterdir():
                destination = self.plugins_dir / source.name
                if source.is_dir() and (source / "plugin.json").is_file() and not destination.exists():
                    shutil.copytree(source, destination)
        self.discovered: dict[str, PluginMetadata] = {}
        self.active_plugins: dict[str, LocalForgePlugin] = {}

    def discover(self) -> list[PluginMetadata]:
        """Scan plugins/ for valid plugin folders containing plugin.json."""
        self.discovered.clear()
        for folder in sorted(self.plugins_dir.iterdir()):
            if not folder.is_dir():
                continue
            manifest = folder / "plugin.json"
            if not manifest.exists():
                continue
            try:
                data = json.loads(manifest.read_text(encoding="utf-8"))
                pid = str(data.get("id") or folder.name)
                meta = PluginMetadata(
                    id=pid,
                    name=str(data.get("name", pid)),
                    version=str(data.get("version", "1.0.0")),
                    description=str(data.get("description", "")),
                    author=str(data.get("author", "")),
                    entry=str(data.get("entry", "plugin.py")),
                    folder=folder,
                )
                self.discovered[pid] = meta
            except (OSError, json.JSONDecodeError):
                continue
        return list(self.discovered.values())

    def load_plugin_config(self, plugin_id: str) -> dict[str, Any]:
        meta = self.discovered.get(plugin_id)
        if not meta:
            return {}
        cfg_file = meta.folder / "config.json"
        if cfg_file.exists():
            try:
                return json.loads(cfg_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
        return {}

    def enable_plugin(self, plugin_id: str, main_window: Any = None) -> tuple[bool, str]:
        if plugin_id in self.active_plugins:
            return True, f"'{plugin_id}' zaten aktif."
        meta = self.discovered.get(plugin_id)
        if not meta:
            return False, f"Eklenti bulunamadı: {plugin_id}"

        entry_path = meta.folder / meta.entry
        if not entry_path.exists():
            return False, f"Eklenti giriş dosyası bulunamadı: {entry_path}"

        try:
            spec = importlib.util.spec_from_file_location(f"localforge_plugin_{plugin_id}", entry_path)
            if spec is None or spec.loader is None:
                return False, f"Eklenti modülü yüklenemedi: {plugin_id}"
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)

            plugin_cls = None
            for attr in vars(module).values():
                if isinstance(attr, type) and issubclass(attr, LocalForgePlugin) and attr is not LocalForgePlugin:
                    plugin_cls = attr
                    break

            if plugin_cls is None:
                return False, f"'{meta.entry}' içinde LocalForgePlugin alt sınıfı bulunamadı."

            instance = plugin_cls()
            ctx = PluginContext(main_window=main_window, config=self.load_plugin_config(plugin_id))
            instance.on_load(ctx)
            self.active_plugins[plugin_id] = instance
            return True, f"Eklenti etkinleştirildi: {meta.name}"
        except Exception as exc:
            return False, f"Eklenti hatası ({plugin_id}): {exc}"

    def disable_plugin(self, plugin_id: str, main_window: Any = None) -> tuple[bool, str]:
        instance = self.active_plugins.pop(plugin_id, None)
        if instance is None:
            return True, f"'{plugin_id}' zaten devre dışı."
        try:
            ctx = PluginContext(main_window=main_window, config=self.load_plugin_config(plugin_id))
            instance.on_unload(ctx)
        except Exception:
            pass
        return True, f"Eklenti devre dışı bırakıldı: {plugin_id}"

    def fetch_remote_plugins(self, api_url: str, timeout: int = 15) -> list[dict[str, Any]]:
        """Fetch plugin manifests from a configurable api.php endpoint."""
        url = str(api_url).strip()
        if not url:
            return []
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"}:
            raise ValueError("Eklenti API adresi http veya https olmalıdır.")
        request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "DokuIDE/0.21.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
        if isinstance(data, dict):
            data = data.get("plugins", data.get("data", []))
        if not isinstance(data, list):
            raise ValueError("Eklenti API yanıtı beklenen liste biçiminde değil.")
        return [item for item in data if isinstance(item, dict)]

    def install_remote_plugin(self, manifest: dict[str, Any]) -> tuple[bool, str]:
        """Download and install a remote plugin ZIP into the local plugins directory."""
        plugin_id = str(manifest.get("id", "")).strip()
        download_url = str(manifest.get("download_url", manifest.get("url", ""))).strip()
        if not plugin_id or not download_url:
            return False, "Uzak eklenti kimliği veya indirme adresi eksik."
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]*", plugin_id):
            return False, "Eklenti kimliği güvenlik nedeniyle geçersiz."
        parsed = urllib.parse.urlparse(download_url)
        if parsed.scheme not in {"http", "https"}:
            return False, "Eklenti indirme adresi http veya https olmalıdır."

        target = (self.plugins_dir / plugin_id).resolve()
        try:
            target.relative_to(self.plugins_dir)
        except ValueError:
            return False, "Eklenti yolu güvenlik denetimini geçemedi."

        with tempfile.TemporaryDirectory(prefix="dokuide-plugin-") as tmp:
            zip_path = Path(tmp) / "plugin.zip"
            urllib.request.urlretrieve(download_url, zip_path)
            with zipfile.ZipFile(zip_path) as archive:
                archive.extractall(tmp)
            candidates = [Path(tmp) / plugin_id]
            candidates += [
                Path(root)
                for root, dirs, files in os.walk(tmp)
                if "plugin.json" in files
            ]
            source = next((item for item in candidates if item.is_dir() and (item / "plugin.json").exists()), None)
            if source is None:
                return False, "İndirilen paket içinde plugin.json bulunamadı."
            manifest_path = source / "plugin.json"
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            if str(data.get("id", plugin_id)) != plugin_id:
                return False, "Paket kimliği eklenti kimliğiyle eşleşmiyor."
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
        self.discover()
        return True, f"Eklenti indirildi: {plugin_id}"
