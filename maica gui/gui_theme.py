"""Extracted GUI component; shared window API remains compatible."""

THEME = {
    'bg': '#2a1d28',            # warm pink-night base
    'bg_edge': '#1a1019',       # vignette edge
    'panel': 'rgba(60, 44, 56, 0.58)',       # soft glass panel
    'panel_border': 'rgba(255, 224, 232, 0.20)',
    'accent': '#d98a9a',        # rose gold
    'accent_hi': '#e8a8b4',     # hover
    'accent_lo': '#c2727f',     # pressed
    'on_accent': '#2c1620',     # dark ink on rose-gold
    'cream': 'rgba(255, 247, 245, 0.97)',    # chat surface
    'input_bg': 'rgba(255, 250, 249, 0.98)',
    'ink': '#3c2b32',           # primary text on cream
    'muted': '#9c838b',         # secondary text
    'title': '#fbeef1',
    'soft': '#f1dde3',          # light text on dark panels
    'font_stack': '"Segoe UI", "PingFang SC", "Microsoft YaHei UI", "Noto Sans CJK SC", sans-serif',
    'mono_stack': '"Cascadia Mono", "JetBrains Mono", Consolas, "Courier New", monospace',
}

# Avatar drop-shadow / background vignette colors as QColor tuples.
SHADOW_COLOR = (20, 10, 18, 150)
VIGNETTE_CENTER = (255, 232, 240, 18)   # faint warm glow behind avatar
VIGNETTE_EDGE = (16, 8, 14, 150)        # darkened edges


def atelier_style_sheet(night: bool = False, *, classic: bool = False) -> str:
    t = dict(THEME)
    t.update({
        'bg': '#291f28' if night else '#faf3ef',
        'soft': '#ead8d9' if night else '#75595e',
        'title': '#f5e5de' if night else '#65484a',
        'cream': '#372931' if night else '#fff9f5',
        'input_bg': '#3f3038' if night else '#fffbf8',
        'ink': '#f2e3df' if night else '#513e43',
        'muted': '#c3a8af' if night else '#876c70',
        'font_stack': '"Noto Sans", "Noto Sans CJK SC", "Microsoft YaHei UI", "PingFang SC", sans-serif',
    })
    if classic:
        t.update({key: THEME[key] for key in ('bg', 'cream', 'input_bg', 'ink', 'soft', 'title', 'muted')})
    dialog_ink = t['soft'] if classic else t['ink']
    dialog_muted = '#c6aeb5' if classic else t['muted']
    card = 'rgba(54, 39, 47, 239)' if night and not classic else 'rgba(255, 249, 245, 244)'
    return _build_style_sheet(t) + f'''
QLabel {{ color: {dialog_ink}; }}
QLabel#atelierTitle {{ font-family: "Noto Serif Display", "Noto Serif", Georgia, serif;
    font-size: 30px; font-weight: 500; color: {t['title']}; }}
QLabel#atelierSubtitle {{ font-size: 10px; letter-spacing: 1px; color: {t['muted']}; }}
QLabel#presenceStatus {{ font-size: 12px; color: {t['muted']}; padding: 4px 12px; }}
QFrame#historyPanel, QFrame#latestCard {{ background: {card}; border: 1px solid #cfa89b;
    border-radius: 18px; }}
QFrame#latestCard {{ border-left: 3px solid #c38993; }}
QFrame#latestCard QLabel, QFrame#historyPanel QLabel {{ color: {t['ink']}; }}
QFrame#bubbleUser QLabel#bubbleName {{ color: rgba(255, 247, 245, 0.85); }}
QFrame#bubbleUser QLabel#bubbleBody {{ color: #fff7f5; }}
QLabel#sectionTitle {{ font-family: "Noto Serif", Georgia, serif; font-size: 20px;
    color: {t['ink']}; padding-bottom: 6px; }}
QLabel#latestUser {{ color: {t['muted']}; font-size: 12px; }}
QTextEdit#latestReply {{ background: transparent; border: none; color: {t['ink']};
    font-size: 17px; selection-background-color: #c38993; }}
QScrollArea#chatLog {{ background: transparent; }}
QFrame#bubbleMonika {{ background: {t['cream']}; }}
QLabel#notificationStatus {{ color: {t['muted']}; font-size: 11px; }}
QLabel#contextLabel {{ color: #f1dde3; background: rgba(26, 16, 25, 0.72); }}
QPlainTextEdit#debugPanel, QDialog QPlainTextEdit#debugPanel {{
    background: rgba(26, 16, 25, 0.90); color: #f1dde3; }}
QPushButton, QToolButton#writingSave, QToolButton#writingDictation, QToolButton#listeningDictation, QToolButton#readingDictation, QToolButton#threadDictation, QToolButton#tableDictation {{ color: {t['soft']}; background: rgba(192, 135, 148, 18);
    border: 1px solid rgba(178, 128, 127, 70); font-size: 13px; padding: 8px 14px; }}
QPushButton:hover, QToolButton#writingSave:hover, QToolButton#writingDictation:hover, QToolButton#listeningDictation:hover, QToolButton#readingDictation:hover, QToolButton#threadDictation:hover, QToolButton#tableDictation:hover {{ background: rgba(192, 135, 148, 45); }}
QFrame#latestCard QPushButton, QFrame#historyPanel QPushButton {{
    color: {t['ink']}; background: rgba(192, 135, 148, 28);
    border: 1px solid rgba(178, 128, 127, 90); }}
QFrame#latestCard QPushButton:hover, QFrame#historyPanel QPushButton:hover {{
    background: rgba(192, 135, 148, 56); }}
QPushButton:checked {{ background: #e4c0bd; color: #533f47; }}
QMenu {{ background: {t['input_bg']}; color: {t['ink']}; border: 1px solid #cfa89b;
    padding: 8px; }}
QMenu::item {{ padding: 7px 28px 7px 14px; }}
QMenu::item:selected {{ background: #d9abb2; color: #302028; }}
QToolTip {{ background: {t['input_bg']}; color: {t['ink']}; border: 1px solid #cfa89b; }}
QDialog {{ background: {t['bg']}; color: {dialog_ink}; }}
QDialog QLabel, QDialog QCheckBox {{ color: {dialog_ink}; }}
QDialog QLabel#sectionTitle {{ color: {dialog_ink}; }}
QDialog QScrollArea, QDialog QScrollArea > QWidget > QWidget,
QDialog QTabWidget::pane {{ background: {t['bg']}; border: none; }}
QDialog QLineEdit, QDialog QComboBox, QDialog QSpinBox, QDialog QDoubleSpinBox,
QDialog QPlainTextEdit, QDialog QTextEdit, QDialog QListWidget {{
    background: {t['input_bg']}; color: {t['ink']}; border: 1px solid #cfa89b;
    border-radius: 6px; padding: 5px; selection-background-color: #c38993; }}
QDialog QComboBox QAbstractItemView {{ background: {t['input_bg']}; color: {t['ink']}; }}
QDialog QTabBar::tab {{ background: {t['bg']}; color: {dialog_muted}; padding: 8px 12px; }}
QDialog QTabBar::tab:selected {{ background: {t['input_bg']}; color: {t['ink']}; }}
QListWidget#momentCards::item {{ padding: 12px; margin: 4px;
    border: 1px solid #cfa89b; border-radius: 8px; }}
'''


def _build_style_sheet(t: dict[str, str]) -> str:
    return f"""
QMainWindow {{
    background: {t['bg']};
}}
QWidget {{
    font-family: {t['font_stack']};
}}
QFrame#rightPanel {{
    background: {t['panel']};
    border: 1px solid {t['panel_border']};
    border-radius: 20px;
}}
QFrame#leftPanel {{
    background: rgba(42, 29, 40, 0.28);
    border: 1px solid {t['panel_border']};
    border-radius: 20px;
}}
QLabel#titleLabel {{
    color: {t['title']};
    font-size: 26px;
    font-weight: 700;
    letter-spacing: 1px;
}}
QLabel#statusLabel {{
    color: {t['on_accent']};
    background: {t['accent']};
    padding: 5px 14px;
    border-radius: 12px;
    font-size: 12px;
    font-weight: 600;
}}
QLabel#contextLabel {{
    color: {t['soft']};
    background: rgba(0, 0, 0, 0.30);
    padding: 8px 14px;
    border-radius: 12px;
    font-size: 12px;
}}
QScrollArea#chatLog {{
    background: {t['cream']};
    border: none;
    border-radius: 16px;
}}
QWidget#chatContainer {{
    background: transparent;
}}
QFrame#bubbleMonika {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #fff4f6, stop:1 #ffe7ee);
    border: 1px solid rgba(217, 138, 154, 0.30);
    border-left: 3px solid {t['accent']};
    border-radius: 16px;
}}
QFrame#bubbleUser {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {t['accent_hi']}, stop:1 {t['accent_lo']});
    border: none;
    border-radius: 16px;
}}
QFrame#bubbleSystem {{
    background: rgba(60, 43, 50, 0.06);
    border-radius: 12px;
}}
QFrame#bubbleNotice {{
    background: #fbe4e9;
    border: 1px solid rgba(217, 138, 154, 0.35);
    border-radius: 12px;
}}
QLabel#bubbleName {{
    font-size: 11px;
    font-weight: 700;
    color: {t['accent_lo']};
}}
QFrame#bubbleUser QLabel#bubbleName {{
    color: rgba(255, 247, 245, 0.85);
}}
QLabel#bubbleBody {{
    font-size: 15px;
    color: {t['ink']};
}}
QFrame#bubbleUser QLabel#bubbleBody {{
    color: #fff7f5;
}}
QLabel#bubbleMeta {{
    font-size: 11px;
    color: {t['muted']};
}}
QFrame#bubbleSystem QLabel#bubbleBody {{
    font-size: 12px;
    color: {t['muted']};
}}
QFrame#bubbleNotice QLabel#bubbleBody {{
    font-size: 12px;
    color: #8a5d6a;
}}
QTextEdit#inputBox {{
    background: {t['input_bg']};
    color: {t['ink']};
    border: 1px solid rgba(217, 138, 154, 0.45);
    border-radius: 14px;
    padding: 10px;
    font-size: 15px;
    selection-background-color: {t['accent']};
}}
QTextEdit#inputBox:focus {{
    border: 2px solid {t['accent']};
}}
QPlainTextEdit#debugPanel {{
    background: rgba(26, 16, 25, 0.88);
    color: {t['soft']};
    border: 1px solid {t['panel_border']};
    border-radius: 12px;
    padding: 8px;
    font-family: {t['mono_stack']};
    font-size: 12px;
}}
QPushButton, QToolButton#writingSave, QToolButton#writingDictation, QToolButton#listeningDictation, QToolButton#readingDictation, QToolButton#threadDictation, QToolButton#tableDictation {{
    background: rgba(255, 255, 255, 0.10);
    color: {t['soft']};
    border: none;
    border-radius: 12px;
    padding: 9px 14px;
    font-size: 14px;
}}
QPushButton:hover, QToolButton#writingSave:hover, QToolButton#writingDictation:hover, QToolButton#listeningDictation:hover, QToolButton#readingDictation:hover, QToolButton#threadDictation:hover, QToolButton#tableDictation:hover {{
    background: rgba(255, 255, 255, 0.18);
}}
QPushButton:disabled, QToolButton#writingSave:disabled, QToolButton#writingDictation:disabled, QToolButton#listeningDictation:disabled, QToolButton#readingDictation:disabled, QToolButton#threadDictation:disabled, QToolButton#tableDictation:disabled {{
    background: rgba(255, 255, 255, 0.06);
    color: {t['muted']};
}}
QToolButton#writingDictation::menu-button, QToolButton#listeningDictation::menu-button, QToolButton#readingDictation::menu-button, QToolButton#threadDictation::menu-button, QToolButton#tableDictation::menu-button {{
    background: transparent;
    border-left: 1px solid rgba(178, 128, 127, 70);
    width: 16px;
}}
QPushButton[btnRole="primary"] {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 {t['accent_hi']}, stop:1 {t['accent_lo']});
    color: {t['on_accent']};
    font-weight: 600;
}}
QPushButton[btnRole="primary"]:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #f0b6c1, stop:1 {t['accent']});
}}
QPushButton[btnRole="primary"]:pressed {{
    background: {t['accent_lo']};
}}
QPushButton[btnRole="primary"]:disabled {{
    background: rgba(217, 138, 154, 0.35);
    color: rgba(44, 22, 32, 0.55);
}}
QPushButton[btnRole="secondary"] {{
    background: rgba(217, 138, 154, 0.16);
    color: {t['soft']};
    border: 1px solid rgba(217, 138, 154, 0.40);
}}
QPushButton[btnRole="secondary"]:hover {{
    background: rgba(217, 138, 154, 0.30);
}}
QPushButton[btnRole="secondary"]:checked {{
    background: {t['accent']};
    color: {t['on_accent']};
    font-weight: 600;
}}
QPushButton[btnRole="ghost"] {{
    background: transparent;
    color: {t['muted']};
    padding: 7px 10px;
    font-size: 13px;
}}
QPushButton[btnRole="ghost"]:hover {{
    background: rgba(255, 255, 255, 0.10);
    color: {t['soft']};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 4px 2px 4px 0;
}}
QScrollBar::handle:vertical {{
    background: rgba(217, 138, 154, 0.55);
    border-radius: 5px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: rgba(217, 138, 154, 0.80);
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0;
}}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
    background: transparent;
}}
"""
