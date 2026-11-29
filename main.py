import sys
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from ui.styles import QSS
from ui.window import MainWindow

BASE = Path(__file__).resolve().parent


def load_fonts():
    """Подключает все .ttf из assets/fonts (Montserrat)."""
    for f in (BASE / "assets" / "fonts").glob("*.ttf"):
        QFontDatabase.addApplicationFont(str(f))


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName("SAFEQR")
    load_fonts()
    app.setFont(QFont("Montserrat", 10))
    app.setStyleSheet(QSS)
    app.setWindowIcon(QIcon(str(BASE / "assets" / "icon.png")))
    window = MainWindow(BASE)
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
