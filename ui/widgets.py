"""Самописные виджеты: фон, градиентные карточки, кольца, превью сканера."""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import (QBrush, QColor, QFont, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QRadialGradient)
from PySide6.QtWidgets import QFrame, QLabel, QSizePolicy, QToolButton, QWidget


class GradientBg(QWidget):
    """Фон: глубокий зелёный градиент и мягкое оранжевое свечение."""

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        g = QLinearGradient(0, 0, w, h)
        g.setColorAt(0.0, QColor("#06160E"))
        g.setColorAt(0.5, QColor("#0C2B1C"))
        g.setColorAt(1.0, QColor("#051108"))
        p.fillRect(self.rect(), QBrush(g))
        # мягкое янтарное свечение + небольшое яркое оранжевое
        glows = ((0, 0, w * 0.95, (217, 121, 43, 150)),
                 (w, h * 0.85, w * 0.9, (217, 121, 43, 125)),
                 (w, 0, w * 0.6, (255, 106, 0, 50)))
        for cx, cy, r, (cr, cg, cb, a) in glows:
            rg = QRadialGradient(cx, cy, r)
            rg.setColorAt(0.0, QColor(cr, cg, cb, a))
            rg.setColorAt(1.0, QColor(cr, cg, cb, 0))
            p.fillRect(self.rect(), QBrush(rg))


class GradientPanel(QFrame):
    """Скруглённая карточка с диагональным градиентом (и необязательным оранжевым свечением)."""

    def __init__(self, stops, radius=26, glow=0):
        super().__init__()
        self.stops, self.radius, self.glow = stops, radius, glow

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), self.radius, self.radius)
        g = QLinearGradient(0, 0, self.width(), self.height())
        for pos, col in self.stops:
            g.setColorAt(pos, QColor(col))
        p.fillPath(path, QBrush(g))
        if self.glow:
            p.setClipPath(path)
            rg = QRadialGradient(self.width(), 0, self.width() * 0.75)
            rg.setColorAt(0.0, QColor(217, 121, 43, self.glow))
            rg.setColorAt(1.0, QColor(217, 121, 43, 0))
            p.fillRect(self.rect(), QBrush(rg))
            p.setClipping(False)
        p.setPen(QPen(QColor(255, 255, 255, 24), 1))
        p.drawPath(path)


class TabButton(QToolButton):
    """Вкладка нижней панели: активная подсвечивается идеально круглой «таблеткой»."""

    def __init__(self, text: str):
        super().__init__()
        self.setText(text)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        if self.isChecked():
            g = QLinearGradient(r.topLeft(), r.bottomRight())
            g.setColorAt(0.0, QColor("#FF6A00"))
            g.setColorAt(1.0, QColor("#FF9A2E"))
            path = QPainterPath()
            path.addRoundedRect(r, r.height() / 2, r.height() / 2)
            p.fillPath(path, QBrush(g))
            p.setPen(QColor("white"))
        else:
            p.setPen(QColor(255, 241, 220, 200 if self.underMouse() else 150))
        font = QFont(self.font())
        font.setBold(True)
        font.setPixelSize(10)
        p.setFont(font)
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.text())


def hero_card() -> GradientPanel:
    """Оранжево-зелёная карточка главного экрана."""
    return GradientPanel(((0.0, "#FF6A00"), (0.38, "#FF9A2E"), (0.55, "#E8590C"), (1.0, "#0B4A33")), 28)


def stats_card() -> GradientPanel:
    return GradientPanel(((0.0, "#0E5A40"), (1.0, "#072A1E")), 26, glow=150)


class Ring(QWidget):
    """Кольцо с процентом (статистика защиты)."""

    def __init__(self, size=104):
        super().__init__()
        self.setFixedSize(size, size)
        self.pct, self.text = 100, "100%"

    def set_value(self, pct: int, text: str):
        self.pct, self.text = pct, text
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(9, 9, self.width() - 18, self.height() - 18)
        pen = QPen(QColor(255, 255, 255, 38), 11)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        if self.pct > 0:
            pen.setColor(QColor("#FF9A2E"))
            p.setPen(pen)
            p.drawArc(rect, 90 * 16, int(-360 * 16 * self.pct / 100))
        p.setPen(QColor("#FFF1DC"))
        font = p.font()
        font.setBold(True)
        font.setPointSize(17)
        p.setFont(font)
        p.drawText(QRectF(self.rect()), Qt.AlignmentFlag.AlignCenter, self.text)


class RiskGauge(QWidget):
    """Круговой индикатор риска 0-100 на экране результата."""

    def __init__(self):
        super().__init__()
        self.setFixedSize(112, 112)
        self.score = 0
        self.color = QColor("#3DDC97")

    def set_value(self, score: int, color: str):
        self.score = score
        self.color = QColor(color)
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(10, 10, 92, 92)
        pen = QPen(QColor(255, 255, 255, 34), 10)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 0, 360 * 16)
        pen.setColor(self.color)
        p.setPen(pen)
        p.drawArc(rect, 90 * 16, int(-360 * 16 * max(self.score, 4) / 100))
        p.setPen(QColor("#FFF1DC"))
        font = p.font()
        font.setBold(True)
        font.setPointSize(22)
        p.setFont(font)
        p.drawText(QRectF(0, 28, 112, 40), Qt.AlignmentFlag.AlignCenter, str(self.score))
        font.setPointSize(8)
        p.setFont(font)
        p.drawText(QRectF(0, 64, 112, 18), Qt.AlignmentFlag.AlignCenter, "РИСК")


class ScanPreview(QLabel):
    """Область превью с оранжевыми уголками, как в иконке."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor("#FF8A1F"), 5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        w, h, m, n = self.width(), self.height(), 20, 36
        for x, y, dx, dy in ((m, m, 1, 1), (w - m, m, -1, 1), (m, h - m, 1, -1), (w - m, h - m, -1, -1)):
            p.drawLine(x, y, x + dx * n, y)
            p.drawLine(x, y, x, y + dy * n)


def rounded_pixmap(pix: QPixmap, radius: int) -> QPixmap:
    out = QPixmap(pix.size())
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addRoundedRect(QRectF(out.rect()), radius, radius)
    p.setClipPath(path)
    p.drawPixmap(0, 0, pix)
    p.end()
    return out
