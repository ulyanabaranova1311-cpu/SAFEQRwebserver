"""Главное окно SAFEQR в формате телефона: пять вкладок и экран результата."""
from __future__ import annotations

import json
import webbrowser
from datetime import date
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QFileDialog, QFrame, QHBoxLayout, QLabel,
                               QLineEdit, QMainWindow, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QToolButton, QVBoxLayout, QWidget, QButtonGroup)

from core.analyzer import Result, analyze, expand_url
from core.glossary import hint_for
from core.scanner import decode_image, read_image
from ui.styles import LEVEL_COLORS, LEVEL_TEXT, STATUS, rgba
from ui.widgets import (GradientBg, Ring, RiskGauge, ScanPreview, TabButton, hero_card,
                        rounded_pixmap, stats_card)

PHONE_W, PHONE_H = 390, 800
ALIGN_TOP = Qt.AlignmentFlag.AlignTop
ALIGN_LEFT = Qt.AlignmentFlag.AlignLeft
HISTORY_FILE = Path.home() / ".safeqr" / "history.json"
TABS = ("ГЛАВНАЯ", "ССЫЛКИ", "QR", "ПЛАТЕЖИ", "ИСТОРИЯ")
HOME, LINKS, QR, PAY, HISTORY, RESULT = range(6)

TIPS = [
    "Банк никогда не просит назвать код из СМС. Если просят, это мошенники, даже если они знают ваше имя.",
    "QR-код в кафе или на парковке мог быть наклеен поверх настоящего. Сверяйте получателя перед оплатой.",
    "Настоящий приз не требует предоплаты, комиссии или «страховки». Просят заплатить вперёд — это обман.",
    "Сокращённые ссылки прячут адрес. Раскройте её в SAFEQR, прежде чем нажимать.",
    "Спешка главный приём мошенников. Остановитесь, положите трубку и перезвоните в банк сами.",
    "Переводы по реквизитам почти нельзя вернуть. Если сомневаетесь, запросите реквизиты у получателя лично.",
]

LEGEND = (("0–19", "БЕЗОПАСНО", "safe", "Явных признаков обмана нет."),
          ("20–49", "ОСТОРОЖНО", "warn", "Есть признаки, которым стоит уделить внимание."),
          ("50–100", "ОПАСНО", "danger", "Серьёзные признаки мошенничества, не продолжайте."))


def lbl(text, name="", wrap=False, selectable=False):
    label = QLabel(text)
    if name:
        label.setObjectName(name)
    label.setWordWrap(wrap)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return label


def btn(text, name):
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    return b


def short(text, n=42):
    text = text.replace("\n", " ")
    return text if len(text) <= n else text[: n - 1] + "…"


def bgr_to_pixmap(img) -> QPixmap:
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    h, w, ch = rgb.shape
    return QPixmap.fromImage(QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy())


def qimage_to_bgr(qimg: QImage):
    q = qimg.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = q.width(), q.height(), q.bytesPerLine()
    arr = np.frombuffer(q.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)[:, : w * 3]
    return cv2.cvtColor(arr.reshape(h, w, 3), cv2.COLOR_RGB2BGR)


class ExpandWorker(QThread):
    done = Signal(str, str)  # исходная ссылка, конечная ссылка

    def __init__(self, url):
        super().__init__()
        self.url = url

    def run(self):
        self.done.emit(self.url, expand_url(self.url))


# ---------- сканер: камера, файл, буфер обмена ----------
class ScanPanel(QWidget):
    """Превью и кнопки сканирования. Используется на вкладках QR и ПЛАТЕЖИ."""
    decoded = Signal(str)

    def __init__(self, hint: str, cam_text="ВКЛЮЧИТЬ КАМЕРУ"):
        super().__init__()
        self.cam_text = cam_text
        self.cap = None
        self.frame_no = 0
        self.detector = cv2.QRCodeDetector()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(10)
        self.preview = ScanPreview(hint)
        self.preview.setObjectName("preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedSize(346, 220)
        lay.addWidget(self.preview)
        self.btn_cam = btn(cam_text, "primary")
        self.btn_cam.clicked.connect(self.toggle_camera)
        lay.addWidget(self.btn_cam)
        row = QHBoxLayout()
        row.setSpacing(10)
        b_file = btn("ФАЙЛ", "secondary")
        b_file.clicked.connect(self.choose_image)
        b_clip = btn("ИЗ БУФЕРА", "secondary")
        b_clip.clicked.connect(self.paste_image)
        row.addWidget(b_file, 1)
        row.addWidget(b_clip, 1)
        lay.addLayout(row)

    def show_frame(self, img):
        pix = bgr_to_pixmap(img).scaled(self.preview.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(rounded_pixmap(pix, 18))

    def feed(self, img):
        """Показывает картинку и ищет в ней QR."""
        self.stop()
        self.show_frame(img)
        text = decode_image(img)
        if text:
            self.decoded.emit(text)
        else:
            QMessageBox.information(self, "SAFEQR", "QR-код на изображении не найден. "
                                    "Попробуйте более чёткое фото или скриншот.")

    def load_image(self, path: str):
        img = read_image(path)
        if img is None:
            QMessageBox.warning(self, "SAFEQR", "Не удалось открыть изображение.")
            return
        self.feed(img)

    def choose_image(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Выберите изображение", "", "Изображения (*.png *.jpg *.jpeg *.bmp *.webp)")
        if path:
            self.load_image(path)

    def paste_image(self):
        qimg = QApplication.clipboard().image()
        if qimg.isNull():
            QMessageBox.information(self, "SAFEQR", "В буфере обмена нет изображения. Сделайте скриншот "
                                    "QR-кода (на Mac: Cmd+Ctrl+Shift+4) и нажмите кнопку снова.")
            return
        self.feed(qimage_to_bgr(qimg))

    def toggle_camera(self):
        if self.cap is not None:
            self.stop()
            return
        cap = cv2.VideoCapture(0)
        if not cap.isOpened():
            QMessageBox.warning(self, "SAFEQR", "Камера недоступна. Проверьте разрешение "
                                "в настройках системы или загрузите изображение.")
            return
        self.cap = cap
        self.btn_cam.setText("ОСТАНОВИТЬ")
        self.timer.start(30)

    def stop(self):
        self.timer.stop()
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.btn_cam.setText(self.cam_text)

    def tick(self):
        if self.cap is None:
            return
        ok, frame = self.cap.read()
        if not ok:
            return
        self.show_frame(frame)
        self.frame_no += 1
        if self.frame_no % 3 == 0:
            text, _, _ = self.detector.detectAndDecode(frame)
            if text:
                self.stop()
                self.decoded.emit(text)


# ---------- история ----------
class HistoryRow(QFrame):
    clicked = Signal(object)

    def __init__(self, res: Result):
        super().__init__()
        self.res = res
        self.setObjectName("row")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        color = LEVEL_COLORS[res.level]
        row = QHBoxLayout(self)
        row.setContentsMargins(14, 10, 14, 10)
        row.setSpacing(12)
        dot = QLabel()
        dot.setFixedSize(12, 12)
        dot.setStyleSheet(f"background: {color}; border-radius: 6px;")
        col = QVBoxLayout()
        col.setSpacing(1)
        top = lbl(f"{LEVEL_TEXT[res.level]}  ·  {res.kind}")
        top.setStyleSheet(f"color: {color}; font-size: 10px; font-weight: bold;")
        col.addWidget(top)
        col.addWidget(lbl(short(res.raw), "muted"))
        row.addWidget(dot)
        row.addLayout(col, 1)

    def mousePressEvent(self, e):
        self.clicked.emit(self.res)


class HistoryBox(QWidget):
    """Список проверок с заглушкой, пока он пуст."""
    opened = Signal(object)

    def __init__(self, group=None, limit=3):
        super().__init__()
        self.group, self.limit = group, limit
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(0, 0, 0, 0)
        self.lay.setSpacing(8)

    def refresh(self, results):
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w:
                w.deleteLater()
        shown = [r for r in results if not self.group or r.group == self.group][: self.limit]
        if not shown:
            self.lay.addWidget(lbl("Пока пусто. Результаты ваших проверок появятся здесь.", "muted", wrap=True))
        for r in shown:
            row = HistoryRow(r)
            row.clicked.connect(self.opened.emit)
            self.lay.addWidget(row)


class ExpandHint(QFrame):
    """Справка к тревожному признаку: термин и объяснение простыми словами."""

    def __init__(self, term, text):
        super().__init__()
        self.setObjectName("hint")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 10)
        lay.setSpacing(3)
        lay.addWidget(lbl("СПРАВКА: " + term.upper(), "hintTitle"))
        lay.addWidget(lbl(text, "hintText", wrap=True))


class MainWindow(QMainWindow):
    def __init__(self, base: Path):
        super().__init__()
        self.base = base
        self.setWindowTitle("SAFEQR")
        self.setFixedSize(PHONE_W, PHONE_H)
        self.setAcceptDrops(True)

        self.active_tab = HOME
        self.current: Result | None = None
        self.history: list[Result] = []  # новые сверху
        self.boxes: list[HistoryBox] = []
        self._worker = None
        self.expand_btn = None

        root = GradientBg()
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._header())
        self.stack = QStackedWidget()
        self.stack.addWidget(self._home_page())
        self.stack.addWidget(self._link_page())
        self.stack.addWidget(self._qr_page())
        self.stack.addWidget(self._pay_page())
        self.stack.addWidget(self._history_page())
        self.stack.addWidget(self._result_page())
        outer.addWidget(self.stack, 1)
        outer.addWidget(self._tabbar())
        self.load_history()
        self.switch_tab(HOME)

    # ---------- каркас ----------
    def _header(self):
        w = QWidget()
        row = QHBoxLayout(w)
        row.setContentsMargins(22, 16, 22, 4)
        row.setSpacing(12)
        icon = QLabel()
        icon.setFixedSize(46, 46)
        pix = QPixmap(str(self.base / "assets" / "icon.png")).scaled(
            92, 92, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        pix.setDevicePixelRatio(2.0)
        icon.setPixmap(pix)
        col = QVBoxLayout()
        col.setSpacing(0)
        col.addWidget(lbl("SAFEQR", "brand"))
        col.addWidget(lbl("ЗАЩИТА ОТ МОШЕННИЧЕСТВА", "caption"))
        row.addWidget(icon)
        row.addLayout(col, 1)
        return w

    def _scroll_page(self):
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setFrameShape(QFrame.Shape.NoFrame)
        sa.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        sa.viewport().setAutoFillBackground(False)
        content = QWidget()
        content.setObjectName("scrollContent")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(20, 6, 14, 14)
        lay.setSpacing(12)
        sa.setWidget(content)
        return sa, lay

    def _tabbar(self):
        wrap = QWidget()
        wl = QVBoxLayout(wrap)
        wl.setContentsMargins(14, 4, 14, 12)
        bar = QFrame()
        bar.setObjectName("tabbar")
        bar.setFixedHeight(58)
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(2)
        self.tab_group = QButtonGroup(self)
        self.tab_group.setExclusive(True)
        self.tab_buttons = []
        for i, text in enumerate(TABS):
            b = TabButton(text)
            b.clicked.connect(lambda _=False, idx=i: self.switch_tab(idx))
            self.tab_group.addButton(b, i)
            row.addWidget(b, 1)
            self.tab_buttons.append(b)
        wl.addWidget(bar)
        return wrap

    def switch_tab(self, i: int):
        self.active_tab = i
        self.qr_panel.stop()
        self.pay_panel.stop()
        self.stack.setCurrentIndex(i)
        for idx, b in enumerate(self.tab_buttons):
            b.setChecked(idx == i)

    def _history_box(self, group=None, limit=3):
        box = HistoryBox(group, limit)
        box.opened.connect(self.show_result)
        self.boxes.append(box)
        return box

    def _info_card(self, title, lines):
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(7)
        lay.addWidget(lbl(title, "h2"))
        for line in lines:
            lay.addWidget(lbl("—  " + line, "muted", wrap=True))
        return card

    # ---------- страницы ----------
    def _home_page(self):
        sa, lay = self._scroll_page()

        hero = hero_card()
        hero.setMinimumHeight(172)
        hl = QVBoxLayout(hero)
        hl.setContentsMargins(22, 20, 22, 22)
        hl.setSpacing(2)
        pill = QFrame()
        pill.setObjectName("pill")
        pl = QHBoxLayout(pill)
        pl.setContentsMargins(12, 5, 14, 5)
        pl.setSpacing(8)
        dot = QLabel()
        dot.setFixedSize(8, 8)
        dot.setStyleSheet("background: #3DDC97; border-radius: 4px;")
        pl.addWidget(dot)
        pl.addWidget(lbl("Защита включена", "pillText"))
        hl.addWidget(pill, 0, ALIGN_LEFT)
        hl.addSpacing(12)
        hl.addWidget(lbl("Проверяй,", "heroSmall"))
        hl.addWidget(lbl("ПРЕЖДЕ ЧЕМ НАЖАТЬ", "heroBig", wrap=True))
        hl.addSpacing(6)
        hl.addWidget(lbl("Ссылки, QR-коды, платежи и сообщения", "heroSub", wrap=True))
        lay.addWidget(hero)

        card = QFrame()
        card.setObjectName("card")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(8)
        cl.addWidget(lbl("ПРОВЕРИТЬ ВСЁ СРАЗУ", "cardTitle"))
        cl.addWidget(lbl("Вставьте ссылку, текст СМС, реквизиты или содержимое QR.", "muted", wrap=True))
        self.any_input = QPlainTextEdit()
        self.any_input.setPlaceholderText("Текст сообщения или ссылка")
        self.any_input.setFixedHeight(84)
        cl.addWidget(self.any_input)
        row = QHBoxLayout()
        row.setSpacing(10)
        b_paste = btn("ВСТАВИТЬ", "secondary")
        b_paste.clicked.connect(lambda: self.any_input.setPlainText(QApplication.clipboard().text().strip()))
        b_check = btn("ПРОВЕРИТЬ", "primary")
        b_check.clicked.connect(self.check_any)
        row.addWidget(b_paste, 1)
        row.addWidget(b_check, 2)
        cl.addLayout(row)
        lay.addWidget(card)

        self.stats = stats_card()
        sl = QHBoxLayout(self.stats)
        sl.setContentsMargins(22, 16, 22, 16)
        sl.setSpacing(20)
        self.ring = Ring(104)
        sl.addWidget(self.ring)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.stat_nums = []
        for text in ("проверок", "безопасных", "угроз найдено"):
            r = QHBoxLayout()
            r.setSpacing(8)
            num = lbl("0", "statNum")
            self.stat_nums.append(num)
            r.addWidget(num)
            r.addWidget(lbl(text, "statText"))
            r.addStretch(1)
            col.addLayout(r)
        sl.addLayout(col, 1)
        lay.addWidget(self.stats)

        lay.addWidget(lbl("БЫСТРАЯ ПРОВЕРКА", "h2"))
        quick = QHBoxLayout()
        quick.setSpacing(10)
        for text, idx in (("ССЫЛКА", LINKS), ("QR-КОД", QR), ("ПЛАТЁЖ", PAY)):
            b = btn(text, "quick")
            b.clicked.connect(lambda _=False, i=idx: self.switch_tab(i))
            quick.addWidget(b, 1)
        lay.addLayout(quick)

        tip = self._info_card("СОВЕТ ДНЯ", [TIPS[date.today().toordinal() % len(TIPS)]])
        lay.addWidget(tip)

        lay.addWidget(lbl("ПОСЛЕДНИЕ ПРОВЕРКИ", "h2"))
        lay.addWidget(self._history_box(None, 3))
        lay.addStretch(1)
        return sa

    def _link_page(self):
        sa, lay = self._scroll_page()
        lay.addWidget(lbl("ПРОВЕРКА ССЫЛОК", "title"))
        lay.addWidget(lbl("Вставьте адрес из сообщения, письма или соцсети.", "muted", wrap=True))
        self.link_input = QLineEdit()
        self.link_input.setPlaceholderText("https://")
        self.link_input.returnPressed.connect(self.check_link)
        lay.addWidget(self.link_input)
        row = QHBoxLayout()
        row.setSpacing(10)
        b_paste = btn("ВСТАВИТЬ", "secondary")
        b_paste.clicked.connect(lambda: self.link_input.setText(QApplication.clipboard().text().strip()))
        b_check = btn("ПРОВЕРИТЬ", "primary")
        b_check.clicked.connect(self.check_link)
        row.addWidget(b_paste, 1)
        row.addWidget(b_check, 2)
        lay.addLayout(row)
        lay.addWidget(self._info_card("ТРЕВОЖНЫЕ ПРИЗНАКИ ССЫЛОК", [
            "нет шифрования (http вместо https)",
            "в адресе цифры вместо названия или символ @",
            "знакомое название, но чужой домен: это подделка",
            "сокращённый адрес, который скрывает настоящий",
            "слова-приманки: «бонус», «подтвердите», «возврат»",
        ]))
        lay.addWidget(lbl("НЕДАВНИЕ ПРОВЕРКИ", "h2"))
        lay.addWidget(self._history_box("link", 3))
        lay.addStretch(1)
        return sa

    def _qr_page(self):
        sa, lay = self._scroll_page()
        lay.addWidget(lbl("СКАНЕР QR-КОДОВ", "title"))
        lay.addWidget(lbl("Наведите камеру на код, загрузите файл или вставьте скриншот.", "muted", wrap=True))
        self.qr_panel = ScanPanel("Здесь появится изображение\nс камеры или из файла")
        self.qr_panel.decoded.connect(self.handle_text)
        lay.addWidget(self.qr_panel)
        lay.addWidget(lbl("НЕДАВНИЕ ПРОВЕРКИ", "h2"))
        lay.addWidget(self._history_box(None, 3))
        lay.addStretch(1)
        return sa

    def _pay_page(self):
        sa, lay = self._scroll_page()
        lay.addWidget(lbl("ПРОВЕРКА ПЛАТЕЖЕЙ", "title"))
        lay.addWidget(lbl("Отсканируйте QR платежа, загрузите скриншот или вставьте реквизиты.", "muted", wrap=True))
        self.pay_panel = ScanPanel("Наведите камеру на платёжный QR\nили загрузите скриншот",
                                   cam_text="СКАНИРОВАТЬ ПЛАТЁЖ")
        self.pay_panel.decoded.connect(self.handle_text)
        lay.addWidget(self.pay_panel)
        lay.addWidget(lbl("ИЛИ ВСТАВЬТЕ РЕКВИЗИТЫ", "h2"))
        self.pay_input = QPlainTextEdit()
        self.pay_input.setPlaceholderText("Ссылка СБП, ST00012|Name=..., данные SEPA или UPI")
        self.pay_input.setFixedHeight(80)
        lay.addWidget(self.pay_input)
        row = QHBoxLayout()
        row.setSpacing(10)
        b_paste = btn("ВСТАВИТЬ", "secondary")
        b_paste.clicked.connect(lambda: self.pay_input.setPlainText(QApplication.clipboard().text().strip()))
        b_check = btn("ПРОВЕРИТЬ", "primary")
        b_check.clicked.connect(self.check_payment)
        row.addWidget(b_paste, 1)
        row.addWidget(b_check, 2)
        lay.addLayout(row)
        lay.addWidget(self._info_card("ПЕРЕД ОПЛАТОЙ ПРОВЕРЬТЕ", [
            "имя получателя и сумму в приложении банка: они должны совпасть с кодом",
            "не наклеен ли код поверх настоящего (в кафе, на парковке, на двери)",
            "не торопят ли вас и не просят ли код из СМС",
            "поддерживаются СБП, квитанции ST00012, SEPA, UPI и криптоадреса",
        ]))
        lay.addWidget(lbl("НЕДАВНИЕ ПРОВЕРКИ", "h2"))
        lay.addWidget(self._history_box("payment", 3))
        lay.addStretch(1)
        return sa

    def _history_page(self):
        sa, lay = self._scroll_page()
        lay.addWidget(lbl("ИСТОРИЯ ПРОВЕРОК", "title"))
        lay.addWidget(self._history_box(None, 60))
        clear = btn("ОЧИСТИТЬ ИСТОРИЮ", "secondary")
        clear.clicked.connect(self.clear_history)
        lay.addWidget(clear)
        lay.addStretch(1)
        return sa

    def _result_page(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(20, 4, 14, 10)
        lay.setSpacing(4)
        back = btn("‹   НАЗАД", "ghost")
        back.clicked.connect(self.go_back)
        lay.addWidget(back, 0, ALIGN_LEFT)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)
        lay.addWidget(self.scroll, 1)
        return w

    # ---------- экран результата ----------
    def _pill(self, text, color):
        pill = lbl(text)
        pill.setStyleSheet(f"color: {color}; background: {rgba(color, 38)}; border-radius: 9px; "
                           "padding: 3px 10px; font-size: 10px; font-weight: bold;")
        pill.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        return pill

    def _alarm_card(self, c):
        """Тревожный признак: статус, название, почему это важно и справка."""
        text, color = STATUS[c.status]
        f = QFrame()
        f.setObjectName("alarm")
        f.setStyleSheet(f"QFrame#alarm {{ background: {rgba(color, 24)}; border: 1px solid {rgba(color, 100)}; "
                        f"border-left: 4px solid {color}; border-radius: 16px; }}")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 13, 16, 14)
        lay.setSpacing(6)
        lay.addWidget(self._pill(text, color), 0, ALIGN_LEFT)
        lay.addWidget(lbl(c.title, "checkTitle", wrap=True))
        lay.addWidget(lbl(c.why, "muted", wrap=True))
        hint = hint_for(c.title)
        if hint:
            lay.addSpacing(2)
            lay.addWidget(ExpandHint(*hint))
        return f

    def _ok_card(self, c):
        f = QFrame()
        f.setObjectName("check")
        row = QHBoxLayout(f)
        row.setContentsMargins(14, 11, 14, 12)
        row.setSpacing(10)
        mark = lbl("+")
        mark.setStyleSheet(f"color: {STATUS['ok'][1]}; font-size: 16px; font-weight: bold;")
        col = QVBoxLayout()
        col.setSpacing(3)
        col.addWidget(lbl(c.title, "checkTitle", wrap=True))
        col.addWidget(lbl(c.why, "muted", wrap=True))
        row.addWidget(mark, 0, ALIGN_TOP)
        row.addLayout(col, 1)
        return f

    def _advice_card(self, i, text):
        f = QFrame()
        f.setObjectName("check")
        row = QHBoxLayout(f)
        row.setContentsMargins(14, 12, 16, 12)
        row.setSpacing(12)
        num = lbl(str(i), "bignum")
        num.setFixedSize(26, 26)
        num.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body = lbl(text, wrap=True)
        body.setStyleSheet("font-size: 12px;")
        row.addWidget(num, 0, ALIGN_TOP)
        row.addWidget(body, 1)
        return f

    def _details_card(self, res: Result):
        f = QFrame()
        f.setObjectName("check")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(2)
        rows = list(res.details) + [("Содержимое кода", res.raw[:400])]
        for i, (k, v) in enumerate(rows):
            if i:
                lay.addSpacing(8)
            lay.addWidget(lbl(k.upper(), "detailKey"))
            val = lbl(v, wrap=True, selectable=True)
            val.setStyleSheet("font-size: 12px;")
            lay.addWidget(val)
        return f

    def _legend_card(self):
        f = QFrame()
        f.setObjectName("check")
        lay = QVBoxLayout(f)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)
        for rng, name, level, text in LEGEND:
            color = LEVEL_COLORS[level]
            row = QHBoxLayout()
            row.setSpacing(10)
            dot = QLabel()
            dot.setFixedSize(10, 10)
            dot.setStyleSheet(f"background: {color}; border-radius: 5px;")
            t = lbl(f"{rng}  {name}")
            t.setStyleSheet(f"color: {color}; font-size: 11px; font-weight: bold;")
            row.addWidget(dot, 0, ALIGN_TOP)
            col = QVBoxLayout()
            col.setSpacing(1)
            col.addWidget(t)
            col.addWidget(lbl(text, "muted", wrap=True))
            row.addLayout(col, 1)
            lay.addLayout(row)
        lay.addWidget(lbl("Баллы набираются за каждый найденный признак. Это подсказка, а не гарантия: "
                          "проверка не может знать намерения владельца кода.", "muted", wrap=True))
        return f

    def render_result(self, res: Result):
        self.current = res
        self.expand_btn = None
        color = LEVEL_COLORS[res.level]
        alarms = [c for c in res.checks if c.status in ("warn", "danger")]
        infos = [c for c in res.checks if c.status == "info"]
        oks = [c for c in res.checks if c.status == "ok"]

        content = QWidget()
        content.setObjectName("scrollContent")
        lay = QVBoxLayout(content)
        lay.setContentsMargins(0, 0, 6, 8)
        lay.setSpacing(10)

        card = QFrame()
        card.setObjectName("verdictCard")
        card.setStyleSheet(
            "QFrame#verdictCard { background: qlineargradient(x1:0, y1:0, x2:1, y2:1, "
            f"stop:0 {rgba(color, 70)}, stop:1 rgba(255, 255, 255, 12)); "
            f"border: 1px solid {rgba(color, 150)}; border-radius: 24px; }}")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(18, 16, 18, 16)
        cl.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(16)
        gauge = RiskGauge()
        gauge.set_value(res.score, color)
        col = QVBoxLayout()
        col.setSpacing(2)
        verdict = lbl(LEVEL_TEXT[res.level], "verdict")
        verdict.setStyleSheet(f"color: {color};")
        col.addStretch(1)
        col.addWidget(verdict)
        col.addWidget(lbl(res.kind, "h2"))
        col.addWidget(lbl(res.title, "muted", wrap=True))
        col.addWidget(lbl(f"тревог: {len(alarms)}  ·  в норме: {len(oks)}", "muted"))
        col.addStretch(1)
        top.addWidget(gauge)
        top.addLayout(col, 1)
        cl.addLayout(top)
        cl.addWidget(lbl(res.summary, "muted", wrap=True))
        lay.addWidget(card)

        lay.addSpacing(4)
        if alarms:
            lay.addWidget(lbl(f"ТРЕВОЖНЫЕ ПРИЗНАКИ  ·  {len(alarms)}", "h2"))
            for c in alarms:
                lay.addWidget(self._alarm_card(c))
        else:
            lay.addWidget(lbl("ТРЕВОЖНЫЕ ПРИЗНАКИ", "h2"))
            calm = QFrame()
            calm.setObjectName("check")
            cl2 = QVBoxLayout(calm)
            cl2.setContentsMargins(16, 13, 16, 14)
            cl2.addWidget(lbl("Тревожных признаков не найдено. Но всё равно не вводите пароли и данные "
                              "карты там, где не уверены.", "muted", wrap=True))
            lay.addWidget(calm)
        if infos:
            lay.addSpacing(4)
            lay.addWidget(lbl("К СВЕДЕНИЮ", "h2"))
            for c in infos:
                lay.addWidget(self._alarm_card(c))
        if oks:
            lay.addSpacing(4)
            lay.addWidget(lbl("ЧТО В ПОРЯДКЕ", "h2"))
            for c in oks:
                lay.addWidget(self._ok_card(c))

        lay.addSpacing(4)
        lay.addWidget(lbl("ЧТО ДЕЛАТЬ", "h2"))
        for i, text in enumerate(res.advice, 1):
            lay.addWidget(self._advice_card(i, text))

        lay.addSpacing(4)
        lay.addWidget(lbl("ДАННЫЕ КОДА", "h2"))
        lay.addWidget(self._details_card(res))

        lay.addSpacing(4)
        lay.addWidget(lbl("КАК ЧИТАТЬ РЕЗУЛЬТАТ", "h2"))
        lay.addWidget(self._legend_card())

        lay.addSpacing(4)
        if res.group == "link" and res.url:
            danger = res.level == "danger"
            open_btn = btn("ОТКРЫТЬ ВСЁ РАВНО" if danger else "ОТКРЫТЬ ССЫЛКУ",
                           "secondary" if danger else "primary")
            open_btn.clicked.connect(self.open_link)
            lay.addWidget(open_btn)
            row = QHBoxLayout()
            row.setSpacing(10)
            self.expand_btn = btn("РАСКРЫТЬ ССЫЛКУ", "secondary")
            self.expand_btn.clicked.connect(self.expand_link)
            copy_btn = btn("КОПИРОВАТЬ", "secondary")
            copy_btn.clicked.connect(self.copy_raw)
            row.addWidget(self.expand_btn, 1)
            row.addWidget(copy_btn, 1)
            lay.addLayout(row)
        else:
            copy_btn = btn("КОПИРОВАТЬ СОДЕРЖИМОЕ", "secondary")
            copy_btn.clicked.connect(self.copy_raw)
            lay.addWidget(copy_btn)
        lay.addStretch(1)
        self.scroll.setWidget(content)

    def show_result(self, res: Result):
        self.render_result(res)
        self.stack.setCurrentIndex(RESULT)

    def go_back(self):
        self.stack.setCurrentIndex(self.active_tab)

    # ---------- история и статистика ----------
    def add_result(self, res: Result):
        self.history.insert(0, res)
        self.save_history()
        self.refresh_all()

    def refresh_all(self):
        for box in self.boxes:
            box.refresh(self.history)
        total = len(self.history)
        safe = sum(1 for r in self.history if r.level == "safe")
        pct = round(safe / total * 100) if total else 100
        self.ring.set_value(pct, f"{pct}%")
        for num, v in zip(self.stat_nums, (total, safe, total - safe)):
            num.setText(str(v))

    def save_history(self):
        try:
            HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
            HISTORY_FILE.write_text(json.dumps([r.raw for r in self.history[:60]], ensure_ascii=False),
                                    encoding="utf-8")
        except OSError:
            pass

    def load_history(self):
        try:
            raws = json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raws = []
        for raw in raws:
            try:
                self.history.append(analyze(raw))
            except Exception:
                continue
        self.refresh_all()

    def clear_history(self):
        self.history = []
        self.save_history()
        self.refresh_all()

    # ---------- источники кода ----------
    def handle_text(self, text: str):
        res = analyze(text)
        self.add_result(res)
        self.show_result(res)

    def check_any(self):
        text = self.any_input.toPlainText().strip()
        if text:
            self.handle_text(text)

    def check_link(self):
        text = self.link_input.text().strip()
        if text:
            self.handle_text(text)

    def check_payment(self):
        text = self.pay_input.toPlainText().strip()
        if text:
            self.handle_text(text)

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        urls = e.mimeData().urls()
        if not urls:
            return
        if self.active_tab not in (QR, PAY):
            self.switch_tab(QR)
        panel = self.pay_panel if self.active_tab == PAY else self.qr_panel
        panel.load_image(urls[0].toLocalFile())

    # ---------- действия ----------
    def open_link(self):
        r = self.current
        if not r or not r.url:
            return
        if r.level != "safe":
            answer = QMessageBox.question(
                self, "SAFEQR", "Ссылка отмечена как потенциально опасная. Всё равно открыть?")
            if answer != QMessageBox.StandardButton.Yes:
                return
        webbrowser.open(r.url)

    def expand_link(self):
        if not self.current or not self.current.url or self.expand_btn is None:
            return
        self.expand_btn.setEnabled(False)
        self.expand_btn.setText("ПРОВЕРКА...")
        self._worker = ExpandWorker(self.current.url)
        self._worker.done.connect(self.on_expanded)
        self._worker.start()

    def on_expanded(self, original, final):
        self._worker = None
        if not final:
            QMessageBox.warning(self, "SAFEQR", "Не удалось раскрыть ссылку. Проверьте интернет-соединение.")
        elif final.rstrip("/") == original.rstrip("/"):
            QMessageBox.information(self, "SAFEQR", "Перенаправлений нет: ссылка ведёт на тот же адрес.")
        else:
            res = analyze(final)
            res.details.insert(0, ("Раскрыто из", original))
            self.add_result(res)
            self.show_result(res)
            return
        if self.current:
            self.render_result(self.current)

    def copy_raw(self):
        if self.current:
            QApplication.clipboard().setText(self.current.raw)

    def closeEvent(self, e):
        self.qr_panel.stop()
        self.pay_panel.stop()
        super().closeEvent(e)
