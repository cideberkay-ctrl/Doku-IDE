"""Extensible Python Plugin System for LocalForge IDE."""

from __future__ import annotations

import importlib.util
import json
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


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
        self.plugins_dir = (plugins_dir or (Path(__file__).resolve().parents[2] / "plugins")).resolve()
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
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
