"""Dark and Light QSS themes for LocalForge IDE."""

DARK_THEME = """
QMainWindow, QDialog {
    background-color: #1e1e2e;
    color: #cdd6f4;
}
QMenuBar {
    background-color: #181825;
    color: #cdd6f4;
    border-bottom: 1px solid #313244;
}
QMenuBar::item:selected {
    background-color: #313244;
}
QMenu {
    background-color: #1e1e2e;
    color: #cdd6f4;
    border: 1px solid #313244;
}
QMenu::item:selected {
    background-color: #45475a;
}
QToolBar {
    background-color: #181825;
    border-bottom: 1px solid #313244;
    spacing: 6px;
    padding: 4px;
}
QStatusBar {
    background-color: #181825;
    color: #a6adc8;
    border-top: 1px solid #313244;
}
QSplitter::handle {
    background-color: #313244;
}
QTreeView, QListWidget, QTextEdit, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #313244;
    border-radius: 4px;
    selection-background-color: #45475a;
}
QPushButton {
    background-color: #313244;
    color: #cdd6f4;
    border: 1px solid #45475a;
    border-radius: 4px;
    padding: 5px 10px;
}
QPushButton:hover {
    background-color: #45475a;
}
QPushButton:pressed {
    background-color: #585b70;
}
QPushButton#primaryBtn {
    background-color: #89b4fa;
    color: #11111b;
    font-weight: bold;
    border: none;
}
QPushButton#primaryBtn:hover {
    background-color: #b4befe;
}
QPushButton#dangerBtn {
    background-color: #f38ba8;
    color: #11111b;
    font-weight: bold;
    border: none;
}
QTabWidget::pane {
    border: 1px solid #313244;
}
QTabBar::tab {
    background-color: #181825;
    color: #a6adc8;
    padding: 6px 12px;
    border: 1px solid #313244;
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #1e1e2e;
    color: #cdd6f4;
    border-top: 2px solid #89b4fa;
}
QLabel#panelHeader {
    font-weight: bold;
    color: #89b4fa;
    padding: 4px 2px;
}
"""

LIGHT_THEME = """
QMainWindow, QDialog {
    background-color: #f5f7fa;
    color: #1f2328;
}
QMenuBar {
    background-color: #ffffff;
    color: #1f2328;
    border-bottom: 1px solid #d0d7de;
}
QMenuBar::item:selected {
    background-color: #eaeef2;
}
QMenu {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
}
QMenu::item:selected {
    background-color: #eaeef2;
}
QToolBar {
    background-color: #ffffff;
    border-bottom: 1px solid #d0d7de;
    spacing: 6px;
    padding: 4px;
}
QStatusBar {
    background-color: #ffffff;
    color: #57606a;
    border-top: 1px solid #d0d7de;
}
QSplitter::handle {
    background-color: #d0d7de;
}
QTreeView, QListWidget, QTextEdit, QPlainTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background-color: #ffffff;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    selection-background-color: #ddf4ff;
    selection-color: #1f2328;
}
QPushButton {
    background-color: #f6f8fa;
    color: #1f2328;
    border: 1px solid #d0d7de;
    border-radius: 4px;
    padding: 5px 10px;
}
QPushButton:hover {
    background-color: #eaeef2;
}
QPushButton#primaryBtn {
    background-color: #0969da;
    color: #ffffff;
    font-weight: bold;
    border: none;
}
QPushButton#primaryBtn:hover {
    background-color: #0550ae;
}
QPushButton#dangerBtn {
    background-color: #cf222e;
    color: #ffffff;
    font-weight: bold;
    border: none;
}
QTabWidget::pane {
    border: 1px solid #d0d7de;
}
QTabBar::tab {
    background-color: #eaeef2;
    color: #57606a;
    padding: 6px 12px;
    border: 1px solid #d0d7de;
    border-bottom: none;
}
QTabBar::tab:selected {
    background-color: #ffffff;
    color: #1f2328;
    border-top: 2px solid #0969da;
}
QLabel#panelHeader {
    font-weight: bold;
    color: #0969da;
    padding: 4px 2px;
}
"""


def get_theme_stylesheet(theme_name: str) -> str:
    return LIGHT_THEME if theme_name == "light" else DARK_THEME
