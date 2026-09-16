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
QPushButton {{
    background: rgba(255, 255, 255, 0.10);
    color: {t['soft']};
    border: none;
    border-radius: 12px;
    padding: 9px 14px;
    font-size: 14px;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 0.18);
}}
QPushButton:disabled {{
    background: rgba(255, 255, 255, 0.06);
    color: {t['muted']};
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
