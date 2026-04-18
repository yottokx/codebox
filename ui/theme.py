"""
Colour constants and global stylesheet derived from the editor theme.
"""
from .code_editor import THEME

BG      = THEME["background"]
BG2     = THEME["line_num_bg"]
FG      = THEME["foreground"]
FG2     = THEME["line_num_fg"]
SEL     = THEME["selection"]
KW      = THEME["keyword"]
BI      = THEME["builtin"]
ST      = THEME["string"]
NM      = THEME["number"]

ACCENT  = BI
DANGER  = "#f38ba8"
SUCCESS = ST
COMP    = "#cba6f7"   # Catppuccin mauve — コンポジション用

BASE_STYLE = f"""
QWidget {{
    background: {BG};
    color: {FG};
    font-family: 'Segoe UI', 'Yu Gothic UI', sans-serif;
    font-size: 10pt;
}}
QSplitter::handle {{ background: {BG2}; }}
QLineEdit, QPlainTextEdit, QTextEdit, QComboBox {{
    background: {BG2}; border: 1px solid {SEL}; border-radius: 4px;
    padding: 3px 6px; color: {FG};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus {{ border-color: {ACCENT}; }}
QComboBox::drop-down {{ border: none; }}
QComboBox QAbstractItemView {{
    background: {BG2}; selection-background-color: {SEL}; border: 1px solid {SEL};
}}
QPushButton {{
    background: {SEL}; border: none; border-radius: 4px; padding: 5px 14px; color: {FG};
}}
QPushButton:hover  {{ background: {THEME["current_line"]}; border: 1px solid {ACCENT}; }}
QPushButton:pressed {{ background: {BG2}; }}
QPushButton#run_btn {{ background: {ACCENT}; color: {BG}; font-weight: bold; }}
QPushButton#run_btn:hover {{ background: #74c7ec; }}
QPushButton#add_btn {{ background: {SUCCESS}; color: {BG}; font-weight: bold; }}
QPushButton#add_btn:hover {{ background: #a6e3a1cc; }}
QPushButton#add_comp_btn {{ background: {COMP}33; color: {COMP}; border: 1px solid {COMP}; font-weight: bold; }}
QPushButton#add_comp_btn:hover {{ background: {COMP}55; }}
QPushButton#del_btn {{ background: transparent; color: {DANGER}; border: 1px solid {DANGER}; }}
QPushButton#del_btn:hover {{ background: {DANGER}22; }}
QListWidget {{ background: {BG}; border: none; outline: none; }}
QListWidget::item {{ padding: 6px 8px; border-bottom: 1px solid {BG2}; }}
QListWidget::item:selected {{ background: {SEL}; color: {FG}; }}
QListWidget::item:hover:!selected {{ background: {THEME["current_line"]}; }}
QTabWidget::pane {{ border: none; }}
QTabBar::tab {{
    background: {BG2}; color: {FG2}; padding: 5px 16px;
    border-top-left-radius: 4px; border-top-right-radius: 4px; margin-right: 2px;
}}
QTabBar::tab:selected {{ background: {SEL}; color: {FG}; }}
QTabBar::tab:hover:!selected {{ color: {FG}; }}
QGroupBox {{
    border: 1px solid {SEL}; border-radius: 4px; margin-top: 8px; padding-top: 6px;
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 8px; color: {FG2}; font-size: 9pt; }}
QScrollBar:vertical {{ background: {BG2}; width: 8px; border-radius: 4px; }}
QScrollBar::handle:vertical {{ background: {SEL}; border-radius: 4px; min-height: 20px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: {BG2}; height: 8px; border-radius: 4px; }}
QScrollBar::handle:horizontal {{ background: {SEL}; border-radius: 4px; min-width: 20px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QToolBar {{ background: {BG2}; border-bottom: 1px solid {SEL}; spacing: 4px; padding: 2px; }}
QStatusBar {{ background: {BG2}; color: {FG2}; font-size: 9pt; }}
QMenu {{ background: {BG2}; border: 1px solid {SEL}; }}
QMenu::item:selected {{ background: {SEL}; }}
QToolTip {{
    background: {BG2}; color: {FG}; border: 1px solid {SEL};
    border-radius: 4px; padding: 4px 8px;
}}
"""
