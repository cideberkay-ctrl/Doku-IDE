
"""Entry point for LocalForge IDE."""

from __future__ import annotations

import ctypes
import os
import sys


os.environ.setdefault("PYTHONUTF8", "1")
os.environ.setdefault("PYTHONIOENCODING", "utf-8")


def set_windows_app_id() -> None:
    """Give LocalForge a separate Windows taskbar identity."""

    if sys.platform != "win32":
        return

    try:
        shell32 = ctypes.WinDLL("shell32", use_last_error=True)

        function = shell32.SetCurrentProcessExplicitAppUserModelID
        function.argtypes = [ctypes.c_wchar_p]
        function.restype = ctypes.c_long

        result = function("Berkay.LocalForge.IDE")

        if result < 0:
            print(f"Windows App ID ayarlanamadı: HRESULT {result}")

    except Exception as exc:
        print(f"Windows App ID hatası: {exc}")


# Must be called before QApplication is created.
set_windows_app_id()


for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        try:
            stream.reconfigure(
                encoding="utf-8",
                errors="replace",
            )
        except Exception:
            pass


from PySide6.QtWidgets import QApplication

from localforge.core.icon_manager import IconManager
from localforge.ui.main_window import MainWindow


def main() -> int:
    app = QApplication(sys.argv)

    app.setApplicationName("LocalForge IDE")
    app.setApplicationDisplayName("LocalForge IDE")
    app.setOrganizationName("LocalForge")

    icon_manager = IconManager()
    logo = icon_manager.get_app_logo()

    if logo.isNull():
        print("UYARI: LocalForge logosu yüklenemedi!")
    else:
        app.setWindowIcon(logo)

    window = MainWindow()

    if not logo.isNull():
        window.setWindowIcon(logo)

    window.show()

    # Reapply after the native Windows window is created.
    if not logo.isNull():
        window.setWindowIcon(logo)

    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
