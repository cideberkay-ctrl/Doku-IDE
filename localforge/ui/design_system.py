"""Central LocalForge visual design tokens and theme stylesheet registry."""

from __future__ import annotations

DESIGN_TOKENS = {
    "dark": {"bg":"#0B1120","surface":"#111C2E","surface2":"#162238","surface3":"#1B2A42","text":"#E6EDF7","muted":"#91A2B8","border":"#26364D","accent":"#38BDF8","accent2":"#2563EB","selection":"#164E75","success":"#65D6A6","warning":"#F4C95D","danger":"#E35D6A"},
    "light": {"bg":"#EDF1F7","surface":"#FFFFFF","surface2":"#F7F9FC","surface3":"#EEF3FA","text":"#1E293B","muted":"#64748B","border":"#D9E2EE","accent":"#2563EB","accent2":"#0891B2","selection":"#BFDBFE","success":"#16845B","warning":"#A16207","danger":"#C83E50"},
    "midnight": {"bg":"#0C0D1C","surface":"#17182B","surface2":"#20213A","surface3":"#292A48","text":"#EDEDFB","muted":"#A3A4C5","border":"#303252","accent":"#9B8CFF","accent2":"#6C63FF","selection":"#393567","success":"#65D6A6","warning":"#F4C95D","danger":"#ED6A78"},
    "ocean": {"bg":"#081925","surface":"#102838","surface2":"#153446","surface3":"#1B4052","text":"#E4F7FF","muted":"#8EAFC0","border":"#254454","accent":"#22C5DD","accent2":"#1687C5","selection":"#15546A","success":"#65D6A6","warning":"#F4C95D","danger":"#ED6A78"},
    "forest": {"bg":"#0C1712","surface":"#12231A","surface2":"#193126","surface3":"#1F3C2E","text":"#E2F3E8","muted":"#91AA99","border":"#294737","accent":"#43D17D","accent2":"#20A66A","selection":"#225B3B","success":"#65D6A6","warning":"#F4C95D","danger":"#ED6A78"},
    "dracula": {"bg":"#282A36","surface":"#21222C","surface2":"#30313D","surface3":"#3A3C4C","text":"#F8F8F2","muted":"#B8B8C8","border":"#44475A","accent":"#BD93F9","accent2":"#FF79C6","selection":"#44475A","success":"#50FA7B","warning":"#F1FA8C","danger":"#FF5555"},
}


def get_theme_tokens(theme: str) -> dict[str, str]:
    return DESIGN_TOKENS.get(theme, DESIGN_TOKENS["dark"])


def premium_stylesheet(theme: str) -> str:
    p = get_theme_tokens(theme)
    return f"""
* {{ font-family: "Segoe UI", "Noto Sans", sans-serif; font-size: 9pt; }}
QMainWindow, QDialog {{ background: {p['bg']}; color: {p['text']}; }}
QWidget {{ color: {p['text']}; }}
QWidget#localForgeTitleBar {{ background: {p['surface']}; border-bottom: 1px solid {p['border']}; }}
QLabel#titleBarBrand {{ font-size: 10pt; font-weight: 700; color: {p['text']}; padding: 0 2px; }}
QLabel#titleBarProject {{ color: {p['muted']}; padding-left: 7px; }}
QToolButton#titleBarMenuButton {{ background: transparent; border: 0; border-radius: 5px; padding: 5px 8px; color: {p['text']}; }}
QToolButton#titleBarMenuButton:hover {{ background: {p['surface3']}; }}
QToolButton#titleBarMenuButton:pressed {{ background: {p['selection']}; }}
QPushButton#titleBarMinimize, QPushButton#titleBarMaximize, QPushButton#titleBarClose {{ background: transparent; border: 0; border-radius: 5px; padding: 0; font-size: 12pt; }}
QPushButton#titleBarMinimize:hover, QPushButton#titleBarMaximize:hover {{ background: {p['surface3']}; }}
QPushButton#titleBarMinimize:pressed, QPushButton#titleBarMaximize:pressed {{ background: {p['selection']}; }}
QPushButton#titleBarClose:hover {{ background: {p['danger']}; color: #FFFFFF; }}
QPushButton#titleBarClose:pressed {{ background: {p['danger']}; color: #FFFFFF; }}
QMenuBar {{ background: {p['surface']}; color: {p['text']}; border: 0; border-bottom: 1px solid {p['border']}; padding: 2px 8px; }}
QMenuBar::item {{ padding: 8px 10px; border-radius: 6px; }}
QMenuBar::item:selected {{ background: {p['surface3']}; }}
QMenu {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 8px 24px 8px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['surface3']}; color: {p['accent']}; }}
QToolBar {{ background: {p['surface']}; border: 0; border-bottom: 1px solid {p['border']}; spacing: 6px; padding: 6px; }}
QFrame#activityBar {{ background: {p['surface']}; border-right: 1px solid {p['border']}; }}
QPushButton#activityButton {{ background: transparent; border: 0; border-left: 3px solid transparent; border-radius: 6px; padding: 6px; }}
QPushButton#activityButton:hover {{ background: {p['surface3']}; }}
QPushButton#activityButton:checked {{ background: {p['surface3']}; border-left-color: {p['accent']}; }}
QTabWidget::pane {{ background: {p['surface']}; border: 1px solid {p['border']}; border-radius: 8px; }}
QTabBar::tab {{ background: transparent; color: {p['muted']}; min-height: 34px; padding: 6px 14px; border: 0; border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {p['text']}; border-bottom: 2px solid {p['accent']}; }}
QTabBar::tab:hover {{ background: {p['surface2']}; color: {p['text']}; }}
QPlainTextEdit, QTextEdit, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QTreeView {{ background: {p['surface2']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 8px; selection-background-color: {p['selection']}; padding: 5px; }}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus {{ border: 1px solid {p['accent']}; }}
QTreeView::item, QListWidget::item {{ min-height: 26px; border-radius: 5px; padding: 4px; }}
QTreeView::item:selected, QListWidget::item:selected {{ background: {p['selection']}; color: {p['text']}; }}
QPushButton {{ background: {p['surface2']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 7px; padding: 7px 12px; }}
QPushButton:hover {{ background: {p['surface3']}; border-color: {p['accent']}; }}
QPushButton:pressed {{ background: {p['selection']}; }}
QPushButton:disabled {{ color: {p['muted']}; background: {p['surface']}; }}
QPushButton#primaryBtn {{ background: {p['accent']}; color: #07111F; border: 0; font-weight: 600; }}
QPushButton#primaryBtn:hover {{ background: {p['accent2']}; color: #FFFFFF; }}
QPushButton#dangerBtn {{ background: {p['surface2']}; color: {p['danger']}; border: 1px solid {p['border']}; }}
QPushButton#dangerBtn:hover {{ background: {p['danger']}; color: #FFFFFF; border-color: {p['danger']}; }}
QPushButton#warningBtn {{ background: {p['surface2']}; color: {p['warning']}; border: 1px solid {p['border']}; }}
QPushButton#warningBtn:hover {{ background: {p['surface3']}; border-color: {p['warning']}; }}
QLabel {{ background: transparent; color: {p['text']}; }}
QLabel#panelHeader {{ color: {p['muted']}; font-size: 10pt; font-weight: 700; letter-spacing: 1px; }}
QStatusBar {{ background: {p['surface']}; color: {p['muted']}; border-top: 1px solid {p['border']}; }}
QSplitter::handle {{ background: {p['border']}; }}
QSplitter::handle:hover {{ background: {p['accent']}; }}
QScrollBar:vertical {{ background: transparent; width: 8px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['border']}; min-height: 30px; border-radius: 4px; }}
QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
QCheckBox {{ spacing: 8px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border: 1px solid {p['border']}; border-radius: 4px; background: {p['surface2']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']}; }}
QProgressBar {{ background: {p['surface2']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 6px; text-align: center; }}
QProgressBar::chunk {{ background: {p['accent']}; border-radius: 5px; }}
QToolTip {{ background: {p['surface3']}; color: {p['text']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 6px; }}
"""
