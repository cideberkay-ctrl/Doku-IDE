"""Stable resource and per-user data paths for development and frozen builds."""

from __future__ import annotations

import os
import sys
from pathlib import Path


APP_DIRECTORY_NAME = "Doku IDE"


def resource_root() -> Path:
    """Return the read-only bundled asset root, independent of cwd."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS).resolve()
    return Path(__file__).resolve().parents[2]


def user_data_root() -> Path:
    """Return the current user's roaming application data directory."""
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / APP_DIRECTORY_NAME
    return Path.home() / "AppData" / "Roaming" / APP_DIRECTORY_NAME


def legacy_config_path() -> Path:
    """Locate the pre-AppData settings file for one-time, non-destructive migration."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "config" / "settings.json"
    return resource_root() / "config" / "settings.json"


def legacy_plugins_path() -> Path:
    """Locate the old installation-local plugin folder for a one-time copy."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "plugins"
    return resource_root() / "plugins"
