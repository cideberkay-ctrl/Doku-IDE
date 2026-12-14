
"""Central language and translation manager for LocalForge IDE."""

from __future__ import annotations

from typing import Any

from localforge.core.config import (
    ConfigManager,
    normalize_language,
)


TRANSLATIONS: dict[str, dict[str, str]] = {
    "tr": {
        "app_name": "LocalForge IDE",
        "file": "Dosya",
        "open_project": "Proje Klasörü Aç...",
        "save": "Kaydet",
        "exit": "Çıkış",
        "run": "Çalıştır",
        "run_python": "Aktif Python Dosyasını Çalıştır",
        "view": "Görünüm",
        "toggle_theme": "Koyu / Açık Tema Değiştir",
        "refresh_icons": "İkonları Yenile",
        "show_left": "Sol Paneli Göster/Gizle",
        "show_right": "Sağ Paneli Göster/Gizle",
        "show_bottom": "Alt Paneli Göster/Gizle",
        "plugins": "Eklentiler",
        "settings": "Ayarlar",
        "open_settings": "llama.cpp, Model ve IDE Ayarları...",
        "explorer": "Gezgin",
        "terminal": "Terminal",
        "ai_logs": "AI Logları",
        "ai_chat": "AI Sohbet",
        "thinker": "CustomThinker",
        "changes": "Değişiklikler",
        "history": "Geçmiş",
        "project_open": "Proje açık: {name}",
        "choose_project": "Başlamak için 'Proje Aç' seçin.",
        "language": "Dil",
        "turkish": "Türkçe",
        "english": "English",
        "settings_title": "LocalForge IDE - Ayarlar",
        "browse": "Gözat...",
        "llama_directory": "llama.cpp Klasörü:",
        "detected_engine": "Algılanan Motor:",
        "gguf_directory": "GGUF Model Klasörü:",
        "server_port": "Sunucu Portu:",
        "context_size": "Context Size (-c):",
        "gpu_layers": "GPU Katmanları (-ngl):",
        "temperature": "Temperature:",
        "max_tokens": "Max Tokens:",
        "theme": "Tema:",
        "save_data": "Ayarları ve sohbet verilerini diske kaydet",
        "data_saving": "Veri Kaydetme:",
        "reset": "Tüm Verileri Sıfırla",
        "reset_title": "Verileri Sıfırla",
        "reset_question": "Tüm LocalForge ayarları varsayılana döndürülsün mü?",
        "reset_done": "Tüm veriler varsayılana sıfırlandı.",
        "reset_done_title": "Sıfırlandı",
        "not_selected": "Klasör seçilmedi",
        "engine_found": "llama-server.exe bulundu",
        "engine_not_found": "llama-server.exe bulunamadı!",
        "cli_found": "llama-cli.exe OK",
        "theme_dark": "Koyu",
        "theme_light": "Açık",
        "theme_forest": "Orman",
        "theme_ocean": "Okyanus",
        "theme_midnight": "Gece",
        "project_folder": "Proje Klasörü Seç",
        "llama_folder": "llama.cpp Klasörünü Seç",
        "gguf_folder": "GGUF Model Klasörünü Seç",
        "run_file_hint": "Çalıştırmak için önce bir Python dosyası açın.",
        "info": "Bilgi",
        "cancel": "İptal",
        "language_changed": "Dil değiştirildi.",
        "toolbar_title": "LocalForge Araç Çubuğu",
"thinker_ready": "CustomThinker hazır.\nBir AI isteği gönderildiğinde analiz burada görünür.",
"project_changed": "Proje dosya yapısı güncellendi.",
"gpu_checking": "GPU: Kontrol ediliyor...",
"model_off": "Model: Kapalı",
"system_info_error": "Sistem bilgisi alınamadı: {error}",
"unavailable": "Yok",
"all_layers": "Tümü",
"gpu_status": "GPU: {name} ({temperature})",
"gpu_temp_warning": "UYARI: GPU sıcaklığı yüksek ({temperature:.0f}°C)!",
"vram_warning": "UYARI: GPU VRAM dolmak üzere!",
"project_open_log": "Proje açıldı: {path}",
"saved": "Kaydedildi: {name}",
"no_plugins": "Yüklü eklenti yok",
"plugin_enabled": "Aktif",
"plugin_disabled": "Pasif",
"active_file": "Aktif dosya: {path}",

    },
    "en": {
        "app_name": "LocalForge IDE",
        "file": "File",
        "open_project": "Open Project Folder...",
        "save": "Save",
        "exit": "Exit",
        "run": "Run",
        "run_python": "Run Active Python File",
        "view": "View",
        "toggle_theme": "Toggle Dark / Light Theme",
        "refresh_icons": "Refresh Icons",
        "show_left": "Show/Hide Left Panel",
        "show_right": "Show/Hide Right Panel",
        "show_bottom": "Show/Hide Bottom Panel",
        "plugins": "Extensions",
        "settings": "Settings",
        "open_settings": "llama.cpp, Model and IDE Settings...",
        "explorer": "Explorer",
        "terminal": "Terminal",
        "ai_logs": "AI Logs",
        "ai_chat": "AI Chat",
        "thinker": "CustomThinker",
        "changes": "Changes",
        "history": "History",
        "project_open": "Project open: {name}",
        "choose_project": "Select 'Open Project' to get started.",
        "language": "Language",
        "turkish": "Turkish",
        "english": "English",
        "settings_title": "LocalForge IDE - Settings",
        "browse": "Browse...",
        "llama_directory": "llama.cpp Directory:",
        "detected_engine": "Detected Engine:",
        "gguf_directory": "GGUF Models Directory:",
        "server_port": "Server Port:",
        "context_size": "Context Size (-c):",
        "gpu_layers": "GPU Layers (-ngl):",
        "temperature": "Temperature:",
        "max_tokens": "Max Tokens:",
        "theme": "Theme:",
        "save_data": "Save settings and chat history to disk",
        "data_saving": "Data Saving:",
        "reset": "Reset All Data",
        "reset_title": "Reset Data",
        "reset_question": "Do you want to reset all LocalForge settings to their defaults?",
        "reset_done": "All data has been reset to default values.",
        "reset_done_title": "Reset Complete",
        "not_selected": "No directory selected",
        "engine_found": "llama-server.exe found",
        "engine_not_found": "llama-server.exe not found!",
        "cli_found": "llama-cli.exe OK",
        "theme_dark": "Dark",
        "theme_light": "Light",
        "theme_forest": "Forest",
        "theme_ocean": "Ocean",
        "theme_midnight": "Midnight",
        "project_folder": "Select Project Folder",
        "llama_folder": "Select llama.cpp Directory",
        "gguf_folder": "Select GGUF Models Directory",
        "run_file_hint": "Open a Python file before running it.",
        "info": "Information",
        
"cancel": "Cancel",
"language_changed": "Language changed.",
"toolbar_title": "LocalForge Toolbar",
"thinker_ready": "CustomThinker is ready.\nAnalysis will appear here when an AI request is sent.",
"project_changed": "Project file structure updated.",
"gpu_checking": "GPU: Checking...",
"model_off": "Model: Offline",
"system_info_error": "Could not retrieve system information: {error}",
"unavailable": "Unavailable",
"all_layers": "All",
"gpu_status": "GPU: {name} ({temperature})",
"gpu_temp_warning": "WARNING: GPU temperature is high ({temperature:.0f}°C)!",
"vram_warning": "WARNING: GPU VRAM is nearly full!",
"project_open_log": "Project opened: {path}",
"saved": "Saved: {name}",
"no_plugins": "No extensions installed",
"plugin_enabled": "Enabled",
"plugin_disabled": "Disabled",
"active_file": "Active file: {path}",

    },
}


class LanguageManager:
    """Provides centralized translations for LocalForge."""

    def __init__(
        self,
        config_manager: ConfigManager,
    ) -> None:
        self.config_manager = config_manager

    @property
    def language(self) -> str:
        return normalize_language(
            self.config_manager.app_config.language
        )

    def tr(
        self,
        key: str,
        language: str | None = None,
        **values: Any,
    ) -> str:
        """Translate a key using the selected or supplied language."""

        selected = normalize_language(
            language or self.language
        )

        translations = TRANSLATIONS.get(
            selected,
            TRANSLATIONS["tr"],
        )

        fallback = TRANSLATIONS["tr"].get(
            key,
            key,
        )

        result = translations.get(
            key,
            fallback,
        )

        if values:
            try:
                return result.format(**values)
            except (KeyError, ValueError):
                return result

        return result

    def set_language(self, language: str) -> None:
        """Update and persist the selected language."""

        self.config_manager.set_language(language)

    def available_languages(self) -> list[tuple[str, str]]:
        return [
            ("tr", self.tr("turkish")),
            ("en", self.tr("english")),
        ]
