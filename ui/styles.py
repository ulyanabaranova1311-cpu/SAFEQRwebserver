"""Палитра и стили в духе иконки и веб-версии SAFEQR: тёмно-зелёный, оранжевый, кремовый."""

CREAM = "#FFF1DC"
ORANGE_LIGHT = "#FF9A2E"
ORANGE = "#FF6A00"
ORANGE_DEEP = "#F04500"
CARD = "#0A3526"
LINE = "#17503A"
AMBER = "#D9792B"  # мягкий оранжевый (рядом с ярким)
AMBER_SOFT = "#E8A05A"
CARD_BG = ("qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(9, 50, 36, 242), "
           "stop:1 rgba(52, 42, 22, 242))")
CHECK_BG = ("qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(9, 50, 36, 215), "
            "stop:1 rgba(52, 42, 22, 215))")

LEVEL_COLORS = {"safe": "#3DDC97", "warn": "#FFB020", "danger": "#FF5A5F"}
LEVEL_TEXT = {"safe": "БЕЗОПАСНО", "warn": "ОСТОРОЖНО", "danger": "ОПАСНО"}

# статус отдельной проверки: подпись, цвет
STATUS = {
    "ok": ("ПРОЙДЕНО", "#3DDC97"),
    "info": ("К СВЕДЕНИЮ", "#D9C7A8"),
    "warn": ("ВНИМАНИЕ", "#FFB020"),
    "danger": ("ОПАСНО", "#FF5A5F"),
}


def rgba(hex_color: str, alpha: int) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {alpha})"


GRAD = (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ORANGE}, stop:1 {ORANGE_LIGHT})")
GRAD_HOVER = (f"qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ORANGE_LIGHT}, stop:1 #FFB04D)")

QSS = f"""
* {{
    font-family: "Montserrat", "Segoe UI", sans-serif;
    color: {CREAM};
}}
QMainWindow {{ background: #05140D; }}
QLabel {{ background: transparent; }}

QLabel#brand {{ font-size: 20px; font-weight: bold; }}
QLabel#caption {{ font-size: 9px; font-weight: bold; color: {ORANGE_LIGHT}; }}
QLabel#title {{ font-size: 22px; font-weight: 800; }}
QLabel#h2 {{ font-size: 11px; font-weight: bold; color: {ORANGE_LIGHT}; }}
QLabel#cardTitle {{ font-size: 15px; font-weight: 800; }}
QLabel#verdict {{ font-size: 24px; font-weight: 800; }}
QLabel#muted {{ font-size: 12px; color: rgba(255, 241, 220, 165); }}
QLabel#checkTitle {{ font-size: 13px; font-weight: bold; }}
QLabel#detailKey {{ font-size: 10px; font-weight: bold; color: {ORANGE_LIGHT}; }}
QLabel#heroSmall {{ font-size: 14px; font-weight: bold; color: #FFF3E6; }}
QLabel#heroBig {{ font-size: 25px; font-weight: 800; color: white; }}
QLabel#heroSub {{ font-size: 12px; color: #FFF3E6; }}
QLabel#pillText {{ font-size: 11px; font-weight: bold; color: white; }}
QLabel#statNum {{ font-size: 22px; font-weight: 800; color: {ORANGE_LIGHT}; }}
QLabel#statText {{ font-size: 12px; font-weight: bold; }}
QLabel#hintTitle {{ font-size: 10px; font-weight: bold; color: {ORANGE_LIGHT}; }}
QLabel#hintText {{ font-size: 11px; color: rgba(255, 241, 220, 200); }}
QLabel#bignum {{
    font-size: 12px; font-weight: bold; color: white; background: {GRAD}; border-radius: 13px;
}}

QFrame#card {{
    background: {CARD_BG};
    border: 1px solid {rgba(AMBER, 120)};
    border-radius: 24px;
}}
QFrame#check, QFrame#row {{
    background: {CHECK_BG};
    border: 1px solid {rgba(AMBER, 80)};
    border-radius: 18px;
}}
QFrame#row:hover {{ background: rgba(217, 121, 43, 70); }}
QFrame#pill {{ background: rgba(6, 34, 25, 95); border-radius: 14px; }}
QFrame#hint {{
    background: rgba(217, 121, 43, 38);
    border: none;
    border-left: 3px solid {AMBER};
    border-radius: 6px;
}}

QLabel#preview {{
    background: rgba(0, 0, 0, 95);
    border: 1px solid rgba(255, 138, 31, 90);
    border-radius: 20px;
    color: rgba(255, 241, 220, 150);
    font-size: 12px;
}}

QPushButton {{ font-size: 12px; font-weight: bold; padding: 13px 16px; border-radius: 22px; }}
QPushButton#primary {{ color: white; border: none; background: {GRAD}; }}
QPushButton#primary:hover {{ background: {GRAD_HOVER}; }}
QPushButton#secondary {{
    background: transparent;
    border: 2px solid {ORANGE_LIGHT};
    color: {ORANGE_LIGHT};
    padding: 11px 14px;
}}
QPushButton#secondary:hover {{ background: rgba(255, 138, 31, 45); }}
QPushButton#quick {{
    background: {CARD_BG};
    border: 1px solid {rgba(AMBER, 120)};
    border-bottom: 3px solid {ORANGE};
    border-radius: 18px;
    padding: 20px 4px;
    font-size: 11px;
}}
QPushButton#quick:hover {{ background: rgba(217, 121, 43, 80); }}
QPushButton#ghost {{
    background: transparent; border: none; color: {ORANGE_LIGHT};
    padding: 8px 4px; text-align: left;
}}
QPushButton:disabled {{
    background: rgba(255, 255, 255, 18); border: none; color: rgba(255, 241, 220, 90);
}}

QLineEdit, QPlainTextEdit {{
    background: rgba(255, 255, 255, 14);
    border: 2px solid {rgba(AMBER, 140)};
    border-radius: 18px;
    padding: 11px 14px;
    font-size: 12px;
    selection-background-color: {ORANGE};
}}
QLineEdit:focus, QPlainTextEdit:focus {{ border: 2px solid {ORANGE}; }}

QScrollArea {{ background: transparent; border: none; }}
QWidget#scrollContent {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 6px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: rgba(217, 121, 43, 150); border-radius: 3px; min-height: 30px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}

QFrame#tabbar {{
    background: #06241A;
    border: 1px solid {rgba(AMBER, 150)};
    border-radius: 29px;
}}

QMessageBox, QDialog {{ background: #08241A; }}
QMessageBox QLabel {{ color: {CREAM}; font-size: 12px; }}
QMessageBox QPushButton {{
    background: transparent; border: 2px solid {ORANGE_LIGHT}; min-width: 80px; padding: 8px 14px;
}}
"""
