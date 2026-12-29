DARK={
    "name": "dark",
    "label": "Dark Cobalt Blue",
    "bg": "#08111f",
    "bg_alt": "#0c1a2e",
    "bg_panel": "#0f2138",
    "bg_input": "#0a1628",
    "bg_hover": "#16314f",
    "bg_tab": "#0c1a2e",
    "tab_active": "#14365c",
    "tab_inactive": "#0b1627",
    "border": "#1c3a5c",
    "border_soft": "#142c47",
    "border_focus": "#38bdf8",
    "text": "#e6f0ff",
    "text_muted": "#8aa5c6",
    "text_dim": "#5f7fa3",
    "accent": "#2f9bff",
    "accent_hover": "#4aa8ff",
    "accent_text": "#ffffff",
    "cyan": "#22d3ee",
    "selection": "#1f4f7d",
    "selection_text": "#ffffff",
    "line_number": "#4d6f96",
    "current_line": "#102640",
    "find_match": "#8a6d1f",
    "find_current": "#c98a1b",
    "spell_error": "#ff5d73",
    "danger": "#ff5c7a",
    "success": "#4ade80",
    "warning": "#fbbf24",
    "menu_bg": "#0d1e34",
    "tooltip_bg": "#122a45",
    "syntax": {
        "comment": "#6f8fb1",
        "keyword": "#c792ea",
        "string": "#7ee787",
        "number": "#ffb86c",
        "function": "#61c8ff",
        "classname": "#ffd580",
        "builtin": "#5eead4",
        "operator": "#9db9da",
        "punctuation": "#cfe0f7",
        "decorator": "#f472b6",
        "error": "#ff6b81",
        "heading": "#7dd3fc",
        "link": "#38bdf8",
        "inserted": "#4ade80",
        "deleted": "#fb7185",
        "tag": "#7dd3fc",
        "attribute": "#ffd580",
        "text": "#e6f0ff"
    }
}

LIGHT={
    "name": "light",
    "label": "Light",
    "bg": "#f3f7fd",
    "bg_alt": "#ffffff",
    "bg_panel": "#e7f0fb",
    "bg_input": "#ffffff",
    "bg_hover": "#d9e9ff",
    "bg_tab": "#e9f1fb",
    "tab_active": "#ffffff",
    "tab_inactive": "#dce8f7",
    "border": "#b6cdea",
    "border_soft": "#d3e2f4",
    "border_focus": "#1d78d8",
    "text": "#10233b",
    "text_muted": "#4a6585",
    "text_dim": "#6f87a3",
    "accent": "#1668c7",
    "accent_hover": "#2b7fe0",
    "accent_text": "#ffffff",
    "cyan": "#0e8fa8",
    "selection": "#bcdcff",
    "selection_text": "#0b1f36",
    "line_number": "#7b93ad",
    "current_line": "#e8f1fc",
    "find_match": "#ffe58a",
    "find_current": "#ffb84d",
    "spell_error": "#d92d4b",
    "danger": "#c81e3a",
    "success": "#15803d",
    "warning": "#b45309",
    "menu_bg": "#ffffff",
    "tooltip_bg": "#f0f6ff",
    "syntax": {
        "comment": "#6b7c93",
        "keyword": "#7c3aed",
        "string": "#0f766e",
        "number": "#b45309",
        "function": "#1d4ed8",
        "classname": "#9a3412",
        "builtin": "#0e7490",
        "operator": "#334155",
        "punctuation": "#334155",
        "decorator": "#be185d",
        "error": "#b91c1c",
        "heading": "#0369a1",
        "link": "#0369a1",
        "inserted": "#15803d",
        "deleted": "#b91c1c",
        "tag": "#0369a1",
        "attribute": "#9a3412",
        "text": "#10233b"
    }
}


def get_palette(name):
    return LIGHT if str(name).lower()=="light" else DARK


def build_stylesheet(name):
    p=get_palette(name)
    return f"""
QMainWindow, QDialog {{
    background-color: {p['bg']};
    color: {p['text']};
}}
QWidget {{
    color: {p['text']};
}}
QMenuBar {{
    background-color: {p['bg_alt']};
    color: {p['text']};
    border-bottom: 1px solid {p['border_soft']};
    padding: 2px;
}}
QMenuBar::item {{
    background: transparent;
    padding: 5px 10px;
    border-radius: 4px;
}}
QMenuBar::item:selected {{
    background-color: {p['bg_hover']};
}}
QMenu {{
    background-color: {p['menu_bg']};
    color: {p['text']};
    border: 1px solid {p['border']};
    padding: 4px;
}}
QMenu::item {{
    padding: 6px 26px 6px 24px;
    border-radius: 4px;
}}
QMenu::item:selected {{
    background-color: {p['tab_active']};
}}
QMenu::item:disabled {{
    color: {p['text_dim']};
}}
QMenu::separator {{
    height: 1px;
    background: {p['border_soft']};
    margin: 4px 8px;
}}
QToolBar {{
    background-color: {p['bg_panel']};
    border: none;
    border-bottom: 1px solid {p['border']};
    spacing: 4px;
    padding: 4px 6px;
}}
QToolBar::separator {{
    background: {p['border']};
    width: 1px;
    margin: 6px 4px;
}}
QToolButton {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px;
    color: {p['text']};
}}
QToolButton:hover {{
    background-color: {p['bg_hover']};
    border-color: {p['border']};
}}
QToolButton:pressed, QToolButton:checked {{
    background-color: {p['tab_active']};
    border-color: {p['border_focus']};
}}
QToolButton:disabled {{
    color: {p['text_dim']};
}}
QWidget#findBar {{
    background-color: {p['bg_panel']};
    border-bottom: 1px solid {p['border']};
}}
QWidget#aiPane {{
    background-color: {p['bg_alt']};
}}
QDockWidget {{
    color: {p['text']};
    font-weight: bold;
}}
QDockWidget::title {{
    background-color: {p['bg_panel']};
    padding: 7px 8px;
    border-bottom: 1px solid {p['border']};
    text-align: left;
}}
QLineEdit, QPlainTextEdit, QTextEdit, QTextBrowser, QSpinBox, QDoubleSpinBox, QComboBox {{
    background-color: {p['bg_input']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 5px 7px;
    selection-background-color: {p['selection']};
    selection-color: {p['selection_text']};
}}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QTextBrowser:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {{
    border: 1px solid {p['border_focus']};
}}
QComboBox QAbstractItemView {{
    background-color: {p['bg_input']};
    color: {p['text']};
    border: 1px solid {p['border']};
    selection-background-color: {p['tab_active']};
    outline: none;
}}
QPushButton {{
    background-color: {p['bg_panel']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    padding: 6px 12px;
}}
QPushButton:hover {{
    background-color: {p['bg_hover']};
    border-color: {p['border_focus']};
}}
QPushButton:pressed {{
    background-color: {p['tab_active']};
}}
QPushButton:disabled {{
    color: {p['text_dim']};
    border-color: {p['border_soft']};
}}
QPushButton#primaryButton {{
    background-color: {p['accent']};
    color: {p['accent_text']};
    border: 1px solid {p['accent']};
    font-weight: bold;
}}
QPushButton#primaryButton:hover {{
    background-color: {p['accent_hover']};
    border-color: {p['cyan']};
}}
QPushButton#aiActionButton {{
    padding: 4px 8px;
    font-size: 9pt;
}}
QCheckBox {{
    spacing: 6px;
    color: {p['text']};
}}
QGroupBox {{
    border: 1px solid {p['border']};
    border-radius: 8px;
    margin-top: 14px;
    padding: 12px 10px 8px 10px;
    font-weight: bold;
    background-color: {p['bg_alt']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 12px;
    padding: 0 6px;
    color: {p['cyan']};
}}
QLabel#mutedLabel {{
    color: {p['text_muted']};
}}
QLabel#warnLabel {{
    color: {p['warning']};
}}
QLabel#statusLabel {{
    color: {p['text_muted']};
    padding: 2px 8px;
}}
QStatusBar {{
    background-color: {p['bg_panel']};
    border-top: 1px solid {p['border']};
    color: {p['text_muted']};
}}
QStatusBar QLabel {{
    color: {p['text']};
    padding: 2px 8px;
}}
QStatusBar::item {{
    border: none;
}}
QTabWidget::pane {{
    border: 1px solid {p['border']};
    border-radius: 6px;
    background-color: {p['bg_alt']};
    top: -1px;
}}
QTabWidget QTabBar::tab {{
    background-color: {p['tab_inactive']};
    color: {p['text_muted']};
    padding: 7px 14px;
    margin-right: 2px;
    border: 1px solid {p['border_soft']};
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
}}
QTabWidget QTabBar::tab:selected {{
    background-color: {p['bg_alt']};
    color: {p['text']};
    border-color: {p['border']};
    border-bottom: 2px solid {p['accent']};
}}
QTabWidget QTabBar::tab:hover:!selected {{
    background-color: {p['bg_hover']};
}}
QTabBar#editorTabBar {{
    background-color: transparent;
}}
QTabBar#editorTabBar::tab {{
    background-color: {p['tab_inactive']};
    color: {p['text_muted']};
    padding: 7px 14px;
    margin-right: 2px;
    border: 1px solid {p['border_soft']};
    border-bottom: none;
    border-top-left-radius: 7px;
    border-top-right-radius: 7px;
    min-width: 90px;
}}
QTabBar#editorTabBar::tab:selected {{
    background-color: {p['tab_active']};
    color: {p['text']};
    border-color: {p['accent']};
    border-bottom: 2px solid {p['cyan']};
}}
QTabBar#editorTabBar::tab:hover:!selected {{
    background-color: {p['bg_hover']};
}}
QListWidget, QTreeWidget, QTableWidget {{
    background-color: {p['bg_input']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    outline: none;
    padding: 4px;
}}
QListWidget::item {{
    padding: 5px 6px;
    border-radius: 4px;
}}
QListWidget::item:selected {{
    background-color: {p['tab_active']};
    color: {p['text']};
}}
QListWidget::item:hover:!selected {{
    background-color: {p['bg_hover']};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 11px;
    margin: 0;
}}
QScrollBar::handle:vertical {{
    background: {p['border']};
    min-height: 28px;
    border-radius: 5px;
}}
QScrollBar::handle:vertical:hover {{
    background: {p['accent']};
}}
QScrollBar:horizontal {{
    background: transparent;
    height: 11px;
    margin: 0;
}}
QScrollBar::handle:horizontal {{
    background: {p['border']};
    min-width: 28px;
    border-radius: 5px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {p['accent']};
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
}}
QScrollBar::add-page, QScrollBar::sub-page {{
    background: transparent;
}}
QToolTip {{
    background-color: {p['tooltip_bg']};
    color: {p['text']};
    border: 1px solid {p['border_focus']};
    padding: 4px 6px;
}}
QPlainTextEdit#editor {{
    background-color: {p['bg']};
    color: {p['text']};
    border: none;
    border-radius: 0;
    padding: 0;
    selection-background-color: {p['selection']};
    selection-color: {p['selection_text']};
}}
QPlainTextEdit#aiOutput, QTextBrowser#aiOutput {{
    background-color: {p['bg_input']};
    border: 1px solid {p['border_soft']};
}}
QPlainTextEdit#promptInput {{
    background-color: {p['bg_input']};
}}
QLineEdit#findInput, QLineEdit#replaceInput {{
    padding: 4px 7px;
}}
QFrame#editorContainer {{
    background-color: {p['bg']};
    border: 1px solid {p['border']};
    border-top: none;
}}
QLabel#tabCountLabel {{
    color: {p['text_muted']};
}}
QSplitter::handle {{
    background-color: {p['border_soft']};
}}
"""
