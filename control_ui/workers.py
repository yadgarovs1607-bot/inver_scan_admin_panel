"""Фоновый рабочий поток WorkerThread и индикатор синхронизации."""

from typing import Callable, Optional

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class WorkerThread(QThread):
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable, *args, **kwargs) -> None:
        super().__init__()
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            res = self._fn(*self._args, **self._kwargs)
            self.finished_ok.emit(res)
        except Exception as exc:
            self.failed.emit(str(exc))


# =============================================================================
# Smooth 10-Second Circular Sync Spinner ("Формирование данных...")
# =============================================================================
class CircularSyncSpinner(QWidget):
    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(110, 110)
        self._angle = 0
        self._remaining = 10
        self._dark = False
        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self._tick)

    def set_dark_mode(self, dark: bool) -> None:
        self._dark = bool(dark)
        self.update()

    def start(self, seconds: int = 10) -> None:
        self._remaining = seconds
        self._angle = 0
        self._timer.start()
        self.update()

    def set_remaining(self, sec: int) -> None:
        self._remaining = max(0, sec)
        self.update()

    def stop(self) -> None:
        self._timer.stop()
        self.update()

    def _tick(self) -> None:
        self._angle = (self._angle + 10) % 360
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(10, 10, self.width() - 20, self.height() - 20)

        # Track circle
        track_col = QColor("#334155") if self._dark else QColor("#FEE2E2")
        p.setPen(QPen(track_col, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawEllipse(rect)

        # Spinning crimson arc
        arc_col = QColor("#EF4444") if self._dark else QColor("#DC2626")
        p.setPen(QPen(arc_col, 8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawArc(rect, -self._angle * 16, -110 * 16)

        # Countdown text
        txt_col = QColor("#F8FAFC") if self._dark else QColor("#991B1B")
        p.setPen(txt_col)
        p.setFont(QFont("Segoe UI", 16, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, f"{self._remaining} с")
