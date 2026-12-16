"""Константы версии, форматирование чисел/времени и вспомогательные иконки."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

APP_VERSION = "1.0.4"
SINGLE_INSTANCE_KEY = "InverScanControl_SingleInstance_v1"


def fmt_qty(val: float) -> str:
    try:
        v = float(val or 0.0)
    except Exception:
        return "0"
    if abs(v - round(v)) < 1e-6:
        return f"{int(round(v)):,}".replace(",", " ")
    return f"{v:,.2f}".replace(",", " ")


def fmt_money(val: float) -> str:
    try:
        v = float(val or 0.0)
    except Exception:
        return "0"
    return f"{int(round(v)):,}".replace(",", " ")


def fmt_ago(sec: int) -> str:
    if sec < 0 or sec >= 9000:
        return "—"
    if sec < 60:
        return f"{sec} с назад"
    mins = sec // 60
    if mins < 60:
        return f"{mins} мин назад"
    hrs = mins // 60
    return f"{hrs} ч {mins % 60} мин"


def make_profile_icon(color_hex: str = "#991B1B") -> QIcon:
    """Рисует чёткий векторный силуэт профиля для заголовка таблицы."""
    pm = QPixmap(22, 22)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    col = QColor(color_hex)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(col)
    # Head
    p.drawEllipse(QRectF(7.0, 2.5, 8.0, 8.0))
    # Shoulders
    p.drawPie(QRectF(3.0, 11.5, 16.0, 13.0), 0 * 16, 180 * 16)
    p.end()
    return QIcon(pm)
