"""Global and project-based configuration management for LocalForge IDE."""

from __future__ import annotations

import json
import shutil
import sys
import warnings
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any

from localforge.core.paths import legacy_config_path, resource_root, user_data_root


DEFAULT_GLOBAL_CONFIG_DIR = (
    user_data_root() / "config"
    if getattr(sys, "frozen", False)
    else resource_root() / "config"
)
DEFAULT_GLOBAL_CONFIG_PATH = DEFAULT_GLOBAL_CONFIG_DIR / "settings.json"

SUPPORTED_LANGUAGES = ("tr", "en")


# =========================================================
# SAFE VALUE CONVERSION
# =========================================================

def _safe_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError, OverflowError):
        return default


def _safe_str(value: Any, default: str) -> str:
    return value if isinstance(value, str) else default


def _safe_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value

    if isinstance(value, int):
        return bool(value)

    if isinstance(value, str):
        normalized = value.strip().lower()

        if normalized in ("true", "1", "yes", "on"):
            return True

        if normalized in ("false", "0", "no", "off"):
            return False

    return default


def _safe_string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []

    return [
        item for item in value
        if isinstance(item, str)
    ]


def _safe_int_list(
    value: Any,
    default: list[int],
) -> list[int]:
    if not isinstance(value, list):
        return list(default)

    try:
        result = [int(item) for item in value]

        if any(item < 0 for item in result):
            return list(default)

        return result

    except (TypeError, ValueError, OverflowError):
        return list(default)


def normalize_language(language: str) -> str:
    """Normalize a language code to one of LocalForge's two languages."""

    if not isinstance(language, str):
        return "en"

    normalized = language.strip().lower().replace("_", "-")

    if normalized.startswith("tr"):
        return "tr"

    if normalized.startswith("en"):
        return "en"

    return "en"


# =========================================================
# AI CONFIGURATION
# =========================================================

@dataclass
class AIConfig:
    """AI provider and model settings."""

    provider: str = "llama_server"
    api_url: str = "http://127.0.0.1:8080"
    model_name: str = ""
    api_key: str = ""

    temperature: float = 0.2
    max_tokens: int = 4096
    timeout_seconds: int = 120

    llama_cpp_dir: str = ""
    llama_cli_path: str = ""
    llama_server_path: str = ""
    llama_version: str = ""

    server_port: int = 8080
    ctx_size: int = 4096
    gpu_layers: int = -1
    threads: int = 0

    auto_load_model: bool = True

    gguf_models_dir: str = ""
    default_gguf_model: str = ""
    last_gguf_model: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> AIConfig:
        """Load AI settings while preserving defaults for missing fields."""

        if not isinstance(data, dict):
            data = {}

        defaults = cls()

        return cls(
            provider=_safe_str(
                data.get("provider"),
                defaults.provider,
            ),
            api_url=_safe_str(
                data.get("api_url"),
                defaults.api_url,
            ),
            model_name=_safe_str(
                data.get("model_name"),
                defaults.model_name,
            ),
            api_key=_safe_str(
                data.get("api_key"),
                defaults.api_key,
            ),
            temperature=_safe_float(
                data.get("temperature"),
                defaults.temperature,
            ),
            max_tokens=_safe_int(
                data.get("max_tokens"),
                defaults.max_tokens,
            ),
            timeout_seconds=_safe_int(
                data.get("timeout_seconds"),
                defaults.timeout_seconds,
            ),
            llama_cpp_dir=_safe_str(
                data.get("llama_cpp_dir"),
                defaults.llama_cpp_dir,
            ),
            llama_cli_path=_safe_str(
                data.get("llama_cli_path"),
                defaults.llama_cli_path,
            ),
            llama_server_path=_safe_str(
                data.get("llama_server_path"),
                defaults.llama_server_path,
            ),
            llama_version=_safe_str(
                data.get("llama_version"),
                defaults.llama_version,
            ),
            server_port=_safe_int(
                data.get("server_port"),
                defaults.server_port,
            ),
            ctx_size=_safe_int(
                data.get("ctx_size"),
                defaults.ctx_size,
            ),
            gpu_layers=_safe_int(
                data.get("gpu_layers"),
                defaults.gpu_layers,
            ),
            threads=_safe_int(
                data.get("threads"),
                defaults.threads,
            ),
            auto_load_model=_safe_bool(
                data.get("auto_load_model"),
                defaults.auto_load_model,
            ),
            gguf_models_dir=_safe_str(
                data.get("gguf_models_dir"),
                defaults.gguf_models_dir,
            ),
            default_gguf_model=_safe_str(
                data.get("default_gguf_model"),
                defaults.default_gguf_model,
            ),
            last_gguf_model=_safe_str(
                data.get("last_gguf_model"),
                defaults.last_gguf_model,
            ),
        )


# =========================================================
# APPLICATION CONFIGURATION
# =========================================================

@dataclass
class AppConfig:
    """Application-wide settings."""

    theme: str = "dark"

    # Interface language: "en" or "tr". English is the new-install default.
    language: str = "en"

    font_family: str = "Consolas"
    font_size: int = 11
    tab_width: int = 4

    last_project_path: str = ""
    recent_project_paths: list[str] = field(default_factory=list)

    save_data_enabled: bool = True

    window_width: int = 1440
    window_height: int = 900

    splitter_sizes: list[int] = field(
        default_factory=lambda: [250, 770, 420]
    )

    center_splitter_sizes: list[int] = field(
        default_factory=lambda: [600, 230]
    )

    enabled_plugins: list[str] = field(
        default_factory=list
    )
    plugin_api_url: str = ""

    ai: AIConfig = field(
        default_factory=AIConfig
    )

    def to_dict(self) -> dict[str, Any]:
        """Convert application settings to JSON-compatible data."""

        return asdict(self)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> AppConfig:
        """Load application settings with backward compatibility."""

        if not isinstance(data, dict):
            data = {}

        defaults = cls()

        language = normalize_language(
            _safe_str(
                data.get("language"),
                defaults.language,
            )
        )

        ai_data = data.get("ai", {})

        if not isinstance(ai_data, dict):
            ai_data = {}

        return cls(
            theme=_safe_str(
                data.get("theme"),
                defaults.theme,
            ),
            language=language,
            font_family=_safe_str(
                data.get("font_family"),
                defaults.font_family,
            ),
            font_size=_safe_int(
                data.get("font_size"),
                defaults.font_size,
            ),
            tab_width=_safe_int(
                data.get("tab_width"),
                defaults.tab_width,
            ),
            last_project_path=_safe_str(
                data.get("last_project_path"),
                defaults.last_project_path,
            ),
            recent_project_paths=_safe_string_list(
                data.get("recent_project_paths")
            )[:10],
            save_data_enabled=_safe_bool(
                data.get("save_data_enabled"),
                defaults.save_data_enabled,
            ),
            window_width=_safe_int(
                data.get("window_width"),
                defaults.window_width,
            ),
            window_height=_safe_int(
                data.get("window_height"),
                defaults.window_height,
            ),
            splitter_sizes=_safe_int_list(
                data.get("splitter_sizes"),
                defaults.splitter_sizes,
            ),
            center_splitter_sizes=_safe_int_list(
                data.get("center_splitter_sizes"),
                defaults.center_splitter_sizes,
            ),
            enabled_plugins=_safe_string_list(
                data.get("enabled_plugins")
            ),
            plugin_api_url=_safe_str(
                data.get("plugin_api_url"),
                "",
            ),
            ai=AIConfig.from_dict(ai_data),
        )


# =========================================================
# PROJECT CONFIGURATION
# =========================================================

@dataclass
class ProjectConfig:
    """Per-project settings stored in .localforge/project.json."""

    project_name: str = ""
    python_executable: str = "python"

    ai_provider_override: str = ""
    ai_model_override: str = ""
    ai_url_override: str = ""

    chat_history: list[dict[str, str]] = field(
        default_factory=list
    )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
    ) -> ProjectConfig:
        if not isinstance(data, dict):
            data = {}

        history = data.get("chat_history", [])

        if not isinstance(history, list):
            history = []

        valid_history = [
            item for item in history
            if isinstance(item, dict)
        ]

        return cls(
            project_name=_safe_str(
                data.get("project_name"),
                "",
            ),
            python_executable=_safe_str(
                data.get("python_executable"),
                "python",
            ),
            ai_provider_override=_safe_str(
                data.get("ai_provider_override"),
                "",
            ),
            ai_model_override=_safe_str(
                data.get("ai_model_override"),
                "",
            ),
            ai_url_override=_safe_str(
                data.get("ai_url_override"),
                "",
            ),
            chat_history=valid_history,
        )


# =========================================================
# CONFIGURATION MANAGER
# =========================================================

class ConfigManager:
    """Loads and saves global and project-specific configurations."""

    def __init__(
        self,
        global_path: Path | None = None,
    ) -> None:
        self._migrate_legacy_settings = global_path is None
        self.global_path = (
            Path(global_path)
            if global_path is not None
            else DEFAULT_GLOBAL_CONFIG_PATH
        )

        self.app_config = self.load_global()

    # -----------------------------------------------------
    # Global settings
    # -----------------------------------------------------

    def load_global(self) -> AppConfig:
        """Load settings.json or create default settings."""

        if self._migrate_legacy_settings and not self.global_path.exists():
            legacy = legacy_config_path()
            if legacy.is_file() and legacy.resolve() != self.global_path.resolve():
                try:
                    self.global_path.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(legacy, self.global_path)
                except OSError as exc:
                    warnings.warn(f"Could not migrate legacy Doku IDE settings: {exc}", RuntimeWarning)

        if not self.global_path.exists():
            config = AppConfig()
            self.app_config = config
            self.save_global(force=True)
            return config

        try:
            raw = self.global_path.read_text(
                encoding="utf-8"
            )

            data = json.loads(raw)

            if not isinstance(data, dict):
                raise ValueError(
                    "settings.json root must be a JSON object"
                )

            config = AppConfig.from_dict(data)

            self.app_config = config

            return config

        except Exception:
            # Preserve the damaged file for recovery.
            try:
                backup = self.global_path.with_suffix(
                    ".json.corrupt"
                )

                backup.write_bytes(
                    self.global_path.read_bytes()
                )

            except OSError:
                pass

            config = AppConfig()
            self.app_config = config

            return config

    def save_global(self, force: bool = False) -> None:
        """Safely save global settings."""

        if (
            not force
            and not self.app_config.save_data_enabled
        ):
            return

        self.global_path.parent.mkdir(
            parents=True,
            exist_ok=True,
        )

        # Keep a backup of the previous settings.
        if self.global_path.exists():
            try:
                backup = self.global_path.with_suffix(
                    ".json.bak"
                )

                backup.write_bytes(
                    self.global_path.read_bytes()
                )

            except OSError:
                pass

        temporary = self.global_path.with_suffix(
            ".json.tmp"
        )

        serialized = json.dumps(
            self.app_config.to_dict(),
            indent=2,
            ensure_ascii=False,
        )

        temporary.write_text(
            serialized,
            encoding="utf-8",
        )

        temporary.replace(self.global_path)

    def set_language(self, language: str) -> None:
        """Set and persist the application interface language."""

        self.app_config.language = normalize_language(
            language
        )

        self.save_global()

    # -----------------------------------------------------
    # Reset
    # -----------------------------------------------------

    def reset_all_data(self) -> None:
        """Reset configuration and remove saved global settings."""

        self.app_config = AppConfig()

        if self.global_path.exists():
            self.global_path.unlink()

    # -----------------------------------------------------
    # Project settings
    # -----------------------------------------------------

    def load_project_config(
        self,
        project_root: Path,
    ) -> ProjectConfig:
        """Load project-specific settings."""

        config_file = (
            project_root
            / ".localforge"
            / "project.json"
        )

        if config_file.exists():
            try:
                raw = config_file.read_text(
                    encoding="utf-8"
                )

                data = json.loads(raw)

                if not isinstance(data, dict):
                    raise ValueError(
                        "Project config must be a JSON object"
                    )

                return ProjectConfig.from_dict(data)

            except (OSError, ValueError, TypeError):
                pass

        return ProjectConfig(
            project_name=project_root.name
        )

    def save_project_config(
        self,
        project_root: Path,
        config: ProjectConfig,
    ) -> None:
        """Save project-specific settings."""

        if not self.app_config.save_data_enabled:
            return

        config_dir = (
            project_root
            / ".localforge"
        )

        config_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        config_file = (
            config_dir
            / "project.json"
        )

        temporary = config_file.with_suffix(
            ".json.tmp"
        )

        temporary.write_text(
            json.dumps(
                config.to_dict(),
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        temporary.replace(config_file)

    # -----------------------------------------------------
    # Effective AI configuration
    # -----------------------------------------------------

    def get_effective_ai_config(
        self,
        project_cfg: ProjectConfig | None = None,
    ) -> AIConfig:
        """Return AI settings with project overrides applied.

        dataclasses.replace preserves all global AI settings,
        including llama.cpp paths, GPU layers and context size.
        """

        base = self.app_config.ai

        if project_cfg is None:
            return base

        return replace(
            base,
            provider=(
                project_cfg.ai_provider_override
                or base.provider
            ),
            api_url=(
                project_cfg.ai_url_override
                or base.api_url
            ),
            model_name=(
                project_cfg.ai_model_override
                or base.model_name
            ),
        )
