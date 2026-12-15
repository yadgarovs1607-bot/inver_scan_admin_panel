import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QRectF, QRegularExpression, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPen, QPixmap, QRegularExpressionValidator
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QGridLayout,
    QInputDialog,
    QScrollArea,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

import control_engine
from updater import MandatoryUpdateDialog, UpdateCheckWorker

APP_VERSION = "1.0.2"
from ui_icons import apply_fusion_palette, make_icon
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


class SessionItemsDialog(QDialog):
    """Живой просмотр всех отсканированных товаров конкретного сотрудника."""

    def __init__(self, parent: QWidget, session_id: str, employee: str, shelf: str) -> None:
        super().__init__(parent)
        self._sid = session_id
        self._items: List[dict] = []
        self._last_sig: tuple = ()
        self._loading: bool = False
        self._workers: List[WorkerThread] = []
        self.setWindowTitle(f"👁 Сеанс: {employee} ({shelf})")
        self.resize(960, 580)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.lbl_info = QLabel(f"Загрузка данных сотрудника {employee}...")
        self.lbl_info.setStyleSheet("font-size: 10.5pt; font-weight: 700;")
        self.inp_filter = QLineEdit()
        self.inp_filter.setPlaceholderText("Поиск по штрихкоду, артикулу, названию, локации...")
        self.inp_filter.setMinimumWidth(280)
        self.inp_filter.textChanged.connect(self._render_filtered)
        self.chk_unk = QCheckBox("Только неизв.")
        self.chk_unk.toggled.connect(self._render_filtered)
        self.btn_ref = QPushButton("↻ Обновить")
        self.btn_ref.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ref.clicked.connect(self._load)
        top.addWidget(self.lbl_info, 1)
        top.addWidget(self.inp_filter)
        top.addWidget(self.chk_unk)
        top.addWidget(self.btn_ref)
        lay.addLayout(top)

        self.tbl = QTableWidget(0, 7)
        self.tbl.setHorizontalHeaderLabels(["Локация", "Штрихкод", "Артикул", "Наименование", "Отдел", "Кол-во", "Статус"])
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(30)
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(6, QHeaderView.ResizeMode.Interactive)
        self.tbl.setColumnWidth(0, 78)
        self.tbl.setColumnWidth(1, 138)
        self.tbl.setColumnWidth(2, 132)
        self.tbl.setColumnWidth(4, 148)
        self.tbl.setColumnWidth(5, 72)
        self.tbl.setColumnWidth(6, 108)
        lay.addWidget(self.tbl, 1)

        btn_close = QPushButton("Закрыть")
        btn_close.setFixedWidth(120)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._live_timer = QTimer(self)
        self._live_timer.setInterval(10_000)
        self._live_timer.timeout.connect(self._load)
        self._live_timer.start()
        self.finished.connect(self._live_timer.stop)
        self._load()

    def _load(self) -> None:
        if self._loading:
            return
        self._loading = True
        self.btn_ref.setEnabled(False)
        w = WorkerThread(control_engine.fetch_session_items, self._sid)
        self._workers.append(w)

        def _ok(data: dict) -> None:
            self._loading = False
            self.btn_ref.setEnabled(True)
            sess = data.get("session") or {}
            items = data.get("items") or []
            emp = sess.get("employee") or "—"
            tot_num = float(sess.get("total_qty", sum(float(x.get("quantity") or 0) for x in items)))
            tot = fmt_qty(tot_num)
            unk = int(sess.get("unknown_rows", sum(1 for x in items if not x.get("is_known"))))
            self.lbl_info.setText(f"👤 {emp}  •  Строк: {len(items)}  •  Всего: {tot} шт.  •  Неизв.: {unk}")
            sig = (
                len(items),
                round(tot_num, 3),
                unk,
                items[-1].get("barcode", "") if items else "",
                items[-1].get("quantity", 0) if items else 0,
            )
            if sig != self._last_sig:
                self._items = items
                self._last_sig = sig
                self._render_filtered()

        def _err(e: str) -> None:
            self._loading = False
            self.btn_ref.setEnabled(True)
            self.lbl_info.setText(f"Ошибка: {e}")

        def _clean() -> None:
            if w in self._workers:
                self._workers.remove(w)
            w.deleteLater()

        w.finished_ok.connect(_ok)
        w.failed.connect(_err)
        w.finished.connect(_clean)
        w.start()

    def _render_filtered(self) -> None:
        q = self.inp_filter.text().strip().lower()
        only_unk = self.chk_unk.isChecked()
        rows = []
        for it in self._items:
            if only_unk and it.get("is_known"):
                continue
            if q:
                hay = f"{it.get('location','')} {it.get('barcode','')} {it.get('article','')} {it.get('product_name','')}".lower()
                if q not in hay:
                    continue
            rows.append(it)
        vbar = self.tbl.verticalScrollBar()
        scroll_pos = vbar.value() if vbar else 0
        self.tbl.setUpdatesEnabled(False)
        try:
            self.tbl.setRowCount(len(rows))
            c_ok = QColor("#15803D")
            c_unk = QColor("#DC2626")
            for r, it in enumerate(rows):
                known = bool(it.get("is_known"))
                vals = (
                    str(it.get("location") or ""),
                    str(it.get("barcode") or ""),
                    str(it.get("article") or ""),
                    str(it.get("product_name") or "Неизвестный товар"),
                    str(it.get("department") or ""),
                    fmt_qty(it.get("quantity", 0)),
                    "✅ Известен" if known else "⚠ Неизв.",
                )
                for c, v in enumerate(vals):
                    cell = QTableWidgetItem(v)
                    if c == 5:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    elif c == 6:
                        cell.setForeground(c_ok if known else c_unk)
                    self.tbl.setItem(r, c, cell)
        finally:
            self.tbl.setUpdatesEnabled(True)
            if vbar:
                vbar.setValue(min(scroll_pos, vbar.maximum()))


class LocationItemsDialog(QDialog):
    """Просмотр всех товаров, отсканированных на конкретном стеллаже."""

    def __init__(self, parent: QWidget, branch: str, loc: str) -> None:
        super().__init__(parent)
        self._branch = branch
        self._loc = loc
        self._workers: List[WorkerThread] = []
        self.setWindowTitle(f"🗺 Стеллаж {loc} — {branch}")
        self.resize(880, 520)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(10)

        self.lbl_info = QLabel(f"Загрузка товаров на стеллаже {loc}...")
        self.lbl_info.setStyleSheet("font-size: 11pt; font-weight: 800;")
        lay.addWidget(self.lbl_info)

        self.tbl = QTableWidget(0, 6)
        self.tbl.setHorizontalHeaderLabels(["Сотрудник", "Штрихкод", "Артикул", "Наименование", "Отдел", "Кол-во"])
        self.tbl.setAlternatingRowColors(True)
        self.tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl.verticalHeader().setVisible(False)
        self.tbl.verticalHeader().setDefaultSectionSize(30)
        h = self.tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(5, QHeaderView.ResizeMode.Interactive)
        self.tbl.setColumnWidth(0, 145)
        self.tbl.setColumnWidth(1, 138)
        self.tbl.setColumnWidth(2, 132)
        self.tbl.setColumnWidth(4, 145)
        self.tbl.setColumnWidth(5, 72)
        lay.addWidget(self.tbl, 1)

        btn_close = QPushButton("Закрыть")
        btn_close.setFixedWidth(120)
        btn_close.clicked.connect(self.accept)
        lay.addWidget(btn_close, alignment=Qt.AlignmentFlag.AlignRight)

        self._load()

    def _load(self) -> None:
        w = WorkerThread(control_engine.fetch_location_items, self._branch, self._loc)
        self._workers.append(w)

        def _ok(data: dict) -> None:
            items = data.get("items") or []
            tot = fmt_qty(data.get("total_qty", 0))
            if not items:
                self.lbl_info.setText(f"📍 Стеллаж {self._loc}: пока 0 товаров (пусто или пропущен)")
            else:
                self.lbl_info.setText(f"📍 Стеллаж {self._loc}  •  Строк: {len(items)}  •  Всего: {tot} шт.")
            self.tbl.setRowCount(len(items))
            for r, it in enumerate(items):
                vals = [
                    str(it.get("employee") or ""),
                    str(it.get("barcode") or ""),
                    str(it.get("article") or ""),
                    str(it.get("product_name") or "Неизвестный товар"),
                    str(it.get("department") or ""),
                    fmt_qty(it.get("quantity", 0)),
                ]
                for c, v in enumerate(vals):
                    cell = QTableWidgetItem(v)
                    if c == 5:
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    self.tbl.setItem(r, c, cell)

        def _err(e: str) -> None:
            self.lbl_info.setText(f"Ошибка: {e}")

        def _clean() -> None:
            if w in self._workers:
                self._workers.remove(w)
            w.deleteLater()

        w.finished_ok.connect(_ok)
        w.failed.connect(_err)
        w.finished.connect(_clean)
        w.start()


# =============================================================================
# Background Worker Thread
# =============================================================================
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


# =============================================================================
# Classic Win32 Enterprise Themes (Variant B — Light & Dark, Zero SaaS Pills)
# =============================================================================
LIGHT_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #F0F0F0;
    color: #1F1F1F;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QWidget {
    color: #1F1F1F;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QScrollArea {
    background: #F0F0F0;
    border: none;
}
QFrame#Sidebar {
    background: #EAEAEA;
    border-right: 1px solid #C8C8C8;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #F5F5F5;
    border-bottom: 1px solid #C8C8C8;
}
QFrame#WinStatusBar {
    background: #EAEAEA;
    border-top: 1px solid #C8C8C8;
}
QLabel#StatusPane {
    color: #333333;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #C8C8C8;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #FFFFFF;
    border: 1px solid #C8C8C8;
    border-radius: 2px;
}
QFrame#KpiCard {
    background: #FFFFFF;
    border: 1px solid #C8C8C8;
    border-radius: 2px;
}
QFrame#TableCard {
    background: #FFFFFF;
    border: 1px solid #B8B8B8;
    border-radius: 2px;
}
QFrame#ProgressStrip {
    background: #E5F1FB;
    border-bottom: 1px solid #99C7EB;
}
QFrame#SidebarDivider {
    background: #C8C8C8;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 2px;
    font-size: 9.5pt;
    font-weight: 800;
}
QLabel#BrandTitle {
    color: #111827;
    font-size: 10.5pt;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #555555;
    font-size: 8pt;
    font-weight: 500;
}
QLabel#NavSection {
    color: #555555;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
    padding: 4px 6px 2px 6px;
}
QPushButton#BranchSelectorBtn {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #ADADAD;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #E5F1FB;
    border-color: #0078D7;
}
QPushButton#NavPill {
    background: transparent;
    color: #1F1F1F;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #E0E0E0;
    border-color: #C8C8C8;
}
QPushButton#NavPill[active="true"] {
    background: #FFFFFF;
    color: #005A9E;
    border: 1px solid #0078D7;
    border-left: 3px solid #005A9E;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #005A9E;
    color: #FFFFFF;
    border: 1px solid #004578;
    border-radius: 2px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #006CBE;
}
QPushButton#NavPrimary:disabled {
    background: #A0C4E2;
    border-color: #8FB4D4;
    color: #F0F6FA;
}
QPushButton#NavDanger {
    background: #F5F5F5;
    color: #B91C1C;
    border: 1px solid #D4A5A5;
    border-radius: 2px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #FEE2E2;
    border-color: #B91C1C;
    color: #991B1B;
}
QPushButton {
    background: #E1E1E1;
    color: #1F1F1F;
    border: 1px solid #ADADAD;
    border-radius: 2px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #E5F1FB;
    border-color: #0078D7;
}
QPushButton:pressed {
    background: #CCE4F7;
    border-color: #005499;
}
QPushButton:disabled {
    background: #EAEAEA;
    color: #8A8A8A;
    border-color: #CCCCCC;
}
QPushButton#PrimaryBtn {
    background: #005A9E;
    color: #FFFFFF;
    border: 1px solid #004578;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #006CBE;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
}
QPushButton#DangerPrimary:disabled {
    background: #DCA5A5;
    border-color: #C99090;
    color: #FFFFFF;
}
QPushButton#IconBtn {
    background: transparent;
    color: #444444;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 3px;
    min-height: 0px;
}
QPushButton#IconBtn:hover {
    background: #DCDCDC;
    border-color: #B8B8B8;
    color: #111111;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #B91C1C;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
    font-size: 9.5pt;
    font-weight: 800;
}
QPushButton#TableDeleteXBtn:hover {
    background: #FEE2E2;
    border-color: #DC2626;
    color: #991B1B;
}
QLineEdit, QComboBox {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #A0A0A0;
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #0078D7;
}
QComboBox::drop-down {
    border-left: 1px solid #C8C8C8;
    background: #EAEAEA;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #A0A0A0;
    selection-background-color: #CCE8FF;
    selection-color: #000000;
    outline: 0;
}
QCheckBox {
    color: #1F1F1F;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #FFFFFF;
    alternate-background-color: #F7F7F7;
    color: #1F1F1F;
    gridline-color: #DCDCDC;
    border: none;
    selection-background-color: #CCE8FF;
    selection-color: #000000;
    outline: 0;
}
QHeaderView::section {
    background: #EAEAEA;
    color: #222222;
    border: none;
    border-right: 1px solid #C8C8C8;
    border-bottom: 1px solid #B0B0B0;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #F0F0F0;
    width: 12px;
    border-left: 1px solid #DCDCDC;
}
QScrollBar::handle:vertical {
    background: #C2C2C2;
    min-height: 28px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover { background: #9E9E9E; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #F0F0F0;
    height: 12px;
    border-top: 1px solid #DCDCDC;
}
QScrollBar::handle:horizontal {
    background: #C2C2C2;
    min-width: 28px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover { background: #9E9E9E; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #FFFFFF;
    border: 1px solid #A0A0A0;
    border-radius: 2px;
    text-align: center;
    color: #111827;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #005A9E;
}
QToolTip {
    background: #FFFFE1;
    color: #000000;
    border: 1px solid #767676;
    padding: 4px 6px;
    font-size: 8.5pt;
}
"""

DARK_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #1E1E1E;
    color: #E5E7EB;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QWidget {
    color: #E5E7EB;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QScrollArea {
    background: #1E1E1E;
    border: none;
}
QFrame#Sidebar {
    background: #252526;
    border-right: 1px solid #3E3E42;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #2D2D30;
    border-bottom: 1px solid #3E3E42;
}
QFrame#WinStatusBar {
    background: #252526;
    border-top: 1px solid #3E3E42;
}
QLabel#StatusPane {
    color: #CCCCCC;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #3E3E42;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #252526;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#KpiCard {
    background: #252526;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#TableCard {
    background: #1E1E1E;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#ProgressStrip {
    background: #1C2F4A;
    border-bottom: 1px solid #0E639C;
}
QFrame#SidebarDivider {
    background: #3E3E42;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 2px;
    font-size: 9.5pt;
    font-weight: 800;
}
QLabel#BrandTitle {
    color: #F3F4F6;
    font-size: 10.5pt;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #9CA3AF;
    font-size: 8pt;
    font-weight: 500;
}
QLabel#NavSection {
    color: #9CA3AF;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
    padding: 4px 6px 2px 6px;
}
QPushButton#BranchSelectorBtn {
    background: #1E1E1E;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #2D2D30;
    border-color: #0E639C;
}
QPushButton#NavPill {
    background: transparent;
    color: #D4D4D4;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #333337;
    border-color: #4D4D52;
    color: #FFFFFF;
}
QPushButton#NavPill[active="true"] {
    background: #1B2838;
    color: #93C5FD;
    border: 1px solid #0E639C;
    border-left: 3px solid #3B82F6;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #0E639C;
    color: #FFFFFF;
    border: 1px solid #1177BB;
    border-radius: 2px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #1177BB;
}
QPushButton#NavPrimary:disabled {
    background: #26465E;
    border-color: #2E526E;
    color: #8BA9C2;
}
QPushButton#NavDanger {
    background: #2A1E1E;
    color: #F87171;
    border: 1px solid #6B2B2B;
    border-radius: 2px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #3F1D1D;
    border-color: #EF4444;
    color: #FCA5A5;
}
QPushButton {
    background: #333337;
    color: #E5E7EB;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #3E3E42;
    border-color: #0E639C;
    color: #FFFFFF;
}
QPushButton:pressed {
    background: #2A2A2D;
}
QPushButton:disabled {
    background: #252526;
    color: #6B7280;
    border-color: #333337;
}
QPushButton#PrimaryBtn {
    background: #0E639C;
    color: #FFFFFF;
    border: 1px solid #1177BB;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #1177BB;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
}
QPushButton#DangerPrimary:disabled {
    background: #4C2525;
    border-color: #5C2F2F;
    color: #9CA3AF;
}
QPushButton#IconBtn {
    background: transparent;
    color: #A0A0A0;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 3px;
    min-height: 0px;
}
QPushButton#IconBtn:hover {
    background: #3E3E42;
    border-color: #555558;
    color: #FFFFFF;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #F87171;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
    font-size: 9.5pt;
    font-weight: 800;
}
QPushButton#TableDeleteXBtn:hover {
    background: rgba(220, 38, 38, 0.22);
    border-color: #EF4444;
    color: #FCA5A5;
}
QLineEdit, QComboBox {
    background: #1E1E1E;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #0E639C;
}
QComboBox::drop-down {
    border-left: 1px solid #3E3E42;
    background: #2D2D30;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #252526;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    selection-background-color: #094771;
    selection-color: #FFFFFF;
    outline: 0;
}
QCheckBox {
    color: #E5E7EB;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #1E1E1E;
    alternate-background-color: #232325;
    color: #E5E7EB;
    gridline-color: #333337;
    border: none;
    selection-background-color: #094771;
    selection-color: #FFFFFF;
    outline: 0;
}
QHeaderView::section {
    background: #2D2D30;
    color: #CCCCCC;
    border: none;
    border-right: 1px solid #3E3E42;
    border-bottom: 1px solid #4D4D52;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #1E1E1E;
    width: 12px;
    border-left: 1px solid #333337;
}
QScrollBar::handle:vertical {
    background: #424245;
    min-height: 28px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover { background: #5A5A5E; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #1E1E1E;
    height: 12px;
    border-top: 1px solid #333337;
}
QScrollBar::handle:horizontal {
    background: #424245;
    min-width: 28px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover { background: #5A5A5E; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #1E1E1E;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    text-align: center;
    color: #F3F4F6;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #0E639C;
}
QToolTip {
    background: #252526;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    padding: 4px 6px;
    font-size: 8.5pt;
}
"""

# =============================================================================
# Main Window: InverScan Control (Parent / Senior Auditor Dashboard)
# =============================================================================
class PinDialog(QDialog):
    """Диалог установки или проверки 4-значного PIN-кода филиала."""

    def __init__(self, parent, branch: str, mode: str = "verify", action_text: str = "") -> None:
        super().__init__(parent)
        self._mode = mode
        self.setModal(True)
        self.setFixedWidth(400)

        is_create = mode == "create"
        self.setWindowTitle(
            "Открытие инвентаризации — PIN-код" if is_create else "Подтверждение PIN-кода"
        )

        lay = QVBoxLayout(self)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)

        lbl_title = QLabel(
            f"🔐 Открыть филиал «{branch}»" if is_create else f"🔐 Требуется PIN-код ({branch})"
        )
        lbl_title.setStyleSheet("font-size: 12pt; font-weight: 800; color: #DC2626;")
        lay.addWidget(lbl_title)

        if is_create:
            desc = (
                "В этом филиале инвентаризация ещё не открыта.\n"
                "Установите PIN-код (от 1 до 4 цифр), чтобы открыть доступ "
                "для терминалов InverScan и защитить сеансы от удаления:"
            )
        else:
            desc = action_text or f"Введите PIN-код филиала «{branch}» (1–4 цифры):"
        lbl_desc = QLabel(desc)
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("font-size: 9.5pt;")
        lay.addWidget(lbl_desc)

        self.inp_pin = QLineEdit()
        self.inp_pin.setMaxLength(4)
        self.inp_pin.setValidator(QRegularExpressionValidator(QRegularExpression(r"^\d{0,4}$")))
        self.inp_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_pin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.inp_pin.setPlaceholderText("••••")
        self.inp_pin.setMinimumHeight(46)
        self.inp_pin.setStyleSheet(
            "font-size: 18pt; font-weight: 800; letter-spacing: 8px; padding: 4px 12px;"
        )
        self.inp_pin.textChanged.connect(self._on_text_changed)
        lay.addWidget(self.inp_pin)

        self.chk_show = QCheckBox("Показать PIN-код")
        self.chk_show.toggled.connect(
            lambda checked: self.inp_pin.setEchoMode(
                QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
            )
        )
        lay.addWidget(self.chk_show)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_cancel = QPushButton("Отмена")
        btn_cancel.clicked.connect(self.reject)
        self.btn_ok = QPushButton("Открыть филиал" if is_create else "Подтвердить")
        self.btn_ok.setObjectName("DangerPrimary")
        self.btn_ok.setEnabled(False)
        self.btn_ok.setDefault(True)
        self.btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(self.btn_ok)
        lay.addLayout(btn_row)

        self.inp_pin.setFocus()

    def _on_text_changed(self, text: str) -> None:
        t = text.strip()
        self.btn_ok.setEnabled(1 <= len(t) <= 4 and t.isdigit())

    def pin_code(self) -> str:
        return self.inp_pin.text().strip()


class InverScanControlWindow(QMainWindow):
    def __init__(self, on_release_single_instance: Optional[Callable[[], None]] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"InverScan Control v{APP_VERSION} — Панель управления филиалом")
        self.resize(1280, 780)
        self.setMinimumSize(820, 520)

        ico = control_engine.BUNDLE_DIR / "assets" / "inverscan_control.ico"
        if ico.exists():
            self.setWindowIcon(QIcon(str(ico)))

        self._on_release_single_instance = on_release_single_instance
        self._update_check_worker: Optional[UpdateCheckWorker] = None
        self._workers: List[QThread] = []
        self._current_branch: str = ""
        self._dark_mode: bool = bool(control_engine.load_prefs().get("dark_mode", False))
        self._catalog_by_bc: Dict[str, dict] = {}
        self._catalog_by_art: Dict[str, dict] = {}
        self._ostatka_map: Dict[str, dict] = {}
        self._peresort_raw_items: List[dict] = []
        self._peresort_result: dict = {}
        self._ostatka_meta: Optional[dict] = None
        self._last_sessions: List[dict] = []
        self._upload_poll_active: bool = False
        self._upload_poll_started: float = 0.0
        self._lookup_countdown_sec: int = 0
        self._pending_lookup_query: str = ""
        self._manual_refresh_pending: bool = False

        self._build_ui()
        self._apply_theme(self._dark_mode)

        # 10-second live refresh timer
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(10_000)
        self._poll_timer.timeout.connect(self._refresh_branch_status)

        # Fast 1.5s progress bar poll timer during Force Upload All
        self._upload_timer = QTimer(self)
        self._upload_timer.setInterval(1_500)
        self._upload_timer.timeout.connect(self._poll_force_upload_progress)

        # 10-second live ostatka lookup sync
        self._lookup_refresh_in_progress: bool = False
        self._lookup_timer = QTimer(self)
        self._lookup_timer.setInterval(10_000)
        self._lookup_timer.timeout.connect(self._refresh_active_lookup)

        self._load_initial_data()
        # Check for mandatory cloud update right at startup
        QTimer.singleShot(250, self._check_cloud_update)

    def _check_cloud_update(self) -> None:
        base_url = control_engine.get_cloud_base_url()
        if not base_url:
            return
        w = UpdateCheckWorker(base_url, "admin", APP_VERSION, timeout=5, parent=self)
        self._update_check_worker = w

        def _on_avail(manifest: dict) -> None:
            self._poll_timer.stop()
            self._upload_timer.stop()
            self._lookup_timer.stop()
            dlg = MandatoryUpdateDialog(
                parent=self,
                manifest=manifest,
                app_name="InverScan Control",
                app_kind="admin",
                current_version=APP_VERSION,
                dark_mode=self._dark_mode,
                before_launch=self._on_release_single_instance,
            )
            dlg.exec()

        w.update_available.connect(_on_avail)
        w.finished.connect(w.deleteLater)
        w.start()

    def _start_worker(self, fn: Callable, on_ok: Callable, on_err: Callable, *args, **kwargs) -> None:
        w = WorkerThread(fn, *args, **kwargs)
        self._workers.append(w)

        def _cleanup() -> None:
            if w in self._workers:
                self._workers.remove(w)
            w.deleteLater()

        w.finished_ok.connect(on_ok)
        w.failed.connect(on_err)
        w.finished.connect(_cleanup)
        w.start()

    # =========================================================================
    # UI Construction
    # =========================================================================
    def _build_ui(self) -> None:
        root = QWidget()
        self.setCentralWidget(root)
        main_lay = QVBoxLayout(root)
        main_lay.setContentsMargins(0, 0, 0, 0)
        main_lay.setSpacing(0)

        self._sidebar_collapsed = False
        self._active_tab_idx = 0

        # Stacked pages: 0 = Classic Win32 Branch Selector, 1 = Classic Win32 Control Center
        self.stack = QStackedWidget()
        self.page_select = self._build_select_page()
        self.page_control = self._build_control_page()
        self.stack.addWidget(self.page_select)
        self.stack.addWidget(self.page_control)
        main_lay.addWidget(self.stack, 1)

        # Classic Windows Status Bar
        sbar = QFrame()
        sbar.setObjectName("WinStatusBar")
        sbar.setFixedHeight(25)
        sb_lay = QHBoxLayout(sbar)
        sb_lay.setContentsMargins(6, 0, 8, 0)
        sb_lay.setSpacing(0)

        self.lbl_status_main = QLabel("Готов к работе")
        self.lbl_status_main.setObjectName("StatusPane")
        sep1 = QFrame()
        sep1.setObjectName("StatusSep")
        sep1.setFixedHeight(15)
        self.lbl_status_branch = QLabel("Филиал не выбран")
        self.lbl_status_branch.setObjectName("StatusPane")
        sep2 = QFrame()
        sep2.setObjectName("StatusSep")
        sep2.setFixedHeight(15)
        self.lbl_status_ver = QLabel(f"InverScan Control v{APP_VERSION}")
        self.lbl_status_ver.setObjectName("StatusPane")

        sb_lay.addWidget(self.lbl_status_main, 1)
        sb_lay.addWidget(sep1)
        sb_lay.addWidget(self.lbl_status_branch)
        sb_lay.addWidget(sep2)
        sb_lay.addWidget(self.lbl_status_ver)
        main_lay.addWidget(sbar)

    def _build_select_page(self) -> QWidget:
        page = QWidget()
        outer = QVBoxLayout(page)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # Classic Win32 Top Bar on Start Page
        top = QFrame()
        top.setObjectName("TopBar")
        top.setFixedHeight(42)
        t_lay = QHBoxLayout(top)
        t_lay.setContentsMargins(12, 4, 12, 4)
        t_lay.setSpacing(8)

        badge = QLabel("IC")
        badge.setObjectName("BrandBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(26, 26)
        lbl_brand = QLabel("InverScan Control")
        lbl_brand.setObjectName("BrandTitle")
        lbl_ver = QLabel(f"v{APP_VERSION}")
        lbl_ver.setObjectName("BrandSub")

        self.btn_start_theme = QPushButton()
        self.btn_start_theme.setObjectName("IconBtn")
        self.btn_start_theme.setFixedSize(28, 28)
        self.btn_start_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_theme.setToolTip("Тёмная / светлая тема")
        self.btn_start_theme.clicked.connect(self._toggle_dark_mode)

        self.btn_start_about = QPushButton()
        self.btn_start_about.setObjectName("IconBtn")
        self.btn_start_about.setFixedSize(28, 28)
        self.btn_start_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_about.setToolTip("О программе")
        self.btn_start_about.clicked.connect(self._show_about_dialog)

        t_lay.addWidget(badge)
        t_lay.addWidget(lbl_brand)
        t_lay.addWidget(lbl_ver)
        t_lay.addStretch(1)
        t_lay.addWidget(self.btn_start_theme)
        t_lay.addWidget(self.btn_start_about)
        outer.addWidget(top)

        # Scrollable non-reflowing container (shows scrollbars if window shrinks)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        body.setMinimumSize(560, 360)
        lay = QVBoxLayout(body)
        lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.setContentsMargins(20, 20, 20, 20)

        card = QFrame()
        card.setObjectName("Card")
        card.setFixedWidth(480)
        c_lay = QVBoxLayout(card)
        c_lay.setContentsMargins(24, 20, 24, 20)
        c_lay.setSpacing(10)

        lbl_kicker = QLabel("ПАНЕЛЬ СТАРШЕГО АУДИТОРА")
        lbl_kicker.setStyleSheet("color: #B91C1C; font-size: 8pt; font-weight: 700; letter-spacing: 0.6px;")
        lbl_h = QLabel("Выберите филиал для контроля")
        lbl_h.setStyleSheet("font-size: 13pt; font-weight: 700;")
        lbl_desc = QLabel(
            "Живой мониторинг всех ПК филиала, карта стеллажей, сверка с остатками 1С и управление инвентаризацией."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setStyleSheet("color: #6B7280; font-size: 9pt;")

        div_start = QFrame()
        div_start.setObjectName("SidebarDivider")

        lbl_br_field = QLabel("Филиал:")
        lbl_br_field.setStyleSheet("font-size: 8.5pt; font-weight: 700;")

        self.cmb_branch = QComboBox()
        self.cmb_branch.setFixedHeight(32)

        self.btn_enter_branch = QPushButton("Открыть контроль филиала →")
        self.btn_enter_branch.setObjectName("PrimaryBtn")
        self.btn_enter_branch.setFixedHeight(34)
        self.btn_enter_branch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_enter_branch.clicked.connect(self._enter_selected_branch)

        self.lbl_catalog_info = QLabel("Синхронизация каталога с сервером...")
        self.lbl_catalog_info.setStyleSheet("color: #6B7280; font-size: 8pt;")

        c_lay.addWidget(lbl_kicker)
        c_lay.addWidget(lbl_h)
        c_lay.addWidget(lbl_desc)
        c_lay.addWidget(div_start)
        c_lay.addWidget(lbl_br_field)
        c_lay.addWidget(self.cmb_branch)
        c_lay.addSpacing(4)
        c_lay.addWidget(self.btn_enter_branch)
        c_lay.addSpacing(2)
        c_lay.addWidget(self.lbl_catalog_info)

        lay.addWidget(card)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        return page

    def _build_control_page(self) -> QWidget:
        page = QWidget()
        shell = QHBoxLayout(page)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # ---- LEFT SIDEBAR (Classic Win32 Collapsible Frame) ----
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(236)
        sb = QVBoxLayout(self.sidebar)
        sb.setContentsMargins(8, 8, 8, 8)
        sb.setSpacing(5)

        # Brand Header + Collapse
        hdr_row = QHBoxLayout()
        hdr_row.setContentsMargins(2, 0, 0, 4)
        hdr_row.setSpacing(7)
        sb_badge = QLabel("IC")
        sb_badge.setObjectName("BrandBadge")
        sb_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_badge.setFixedSize(28, 28)
        self.sb_brand_box = QWidget()
        bb_lay = QVBoxLayout(self.sb_brand_box)
        bb_lay.setContentsMargins(0, 0, 0, 0)
        bb_lay.setSpacing(0)
        lbl_bt = QLabel("InverScan Control")
        lbl_bt.setObjectName("BrandTitle")
        lbl_bs = QLabel(f"Панель аудитора • v{APP_VERSION}")
        lbl_bs.setObjectName("BrandSub")
        bb_lay.addWidget(lbl_bt)
        bb_lay.addWidget(lbl_bs)

        self.btn_collapse = QPushButton()
        self.btn_collapse.setObjectName("IconBtn")
        self.btn_collapse.setFixedSize(26, 26)
        self.btn_collapse.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_collapse.setToolTip("Свернуть / развернуть панель")
        self.btn_collapse.clicked.connect(self._toggle_sidebar)

        hdr_row.addWidget(sb_badge)
        hdr_row.addWidget(self.sb_brand_box, 1)
        hdr_row.addWidget(self.btn_collapse)
        sb.addLayout(hdr_row)

        # Clickable Branch Selector Button
        self.btn_branch_pill = QPushButton("  (S01) Филиал")
        self.btn_branch_pill.setObjectName("BranchSelectorBtn")
        self.btn_branch_pill.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_branch_pill.setToolTip("Нажмите, чтобы сменить филиал")
        self.btn_branch_pill.clicked.connect(self._go_branch_select)
        sb.addWidget(self.btn_branch_pill)
        sb.addSpacing(4)

        # Section: Monitoring (Peresort tab hidden from UI for future releases)
        self.lbl_sec_mon = QLabel("МОНИТОРИНГ")
        self.lbl_sec_mon.setObjectName("NavSection")
        sb.addWidget(self.lbl_sec_mon)

        self._nav_buttons: list[tuple[QPushButton, str, str]] = []
        nav_defs = [
            ("Живой контроль", "radio", 0),
            ("Живая сверка 1С", "scale", 1),
            ("Карта стеллажей", "grid", 2),
        ]
        for label, icon_name, idx in nav_defs:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavPill")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setProperty("active", idx == 0)
            btn.clicked.connect(lambda _=False, i=idx: self._select_nav_tab(i))
            sb.addWidget(btn)
            self._nav_buttons.append((btn, label, icon_name))

        div1 = QFrame()
        div1.setObjectName("SidebarDivider")
        sb.addSpacing(4)
        sb.addWidget(div1)
        sb.addSpacing(2)

        # Section: Safe Tools + Primary Finish
        self.lbl_sec_tools = QLabel("ИНСТРУМЕНТЫ")
        self.lbl_sec_tools.setObjectName("NavSection")
        sb.addWidget(self.lbl_sec_tools)

        self.btn_download_excel = QPushButton("  Скачать Excel")
        self.btn_download_excel.setObjectName("NavPill")
        self.btn_download_excel.setEnabled(False)
        self.btn_download_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_excel.setToolTip("Доступно после завершения всех сеансов (100% загружено в бот)")
        self.btn_download_excel.clicked.connect(self._on_download_branch_excel)
        sb.addWidget(self.btn_download_excel)

        self.btn_msg_all = QPushButton("  Написать всем ПК")
        self.btn_msg_all.setObjectName("NavPill")
        self.btn_msg_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_msg_all.setToolTip("Отправить мгновенное сообщение на экраны всех активных ПК филиала")
        self.btn_msg_all.clicked.connect(self._on_send_message_all)
        sb.addWidget(self.btn_msg_all)

        sb.addSpacing(4)
        self.btn_force_upload = QPushButton("  Закончить пересчёт")
        self.btn_force_upload.setObjectName("NavPrimary")
        self.btn_force_upload.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_force_upload.setToolTip("Отправить всем ПК команду финализации и выгрузки в бот")
        self.btn_force_upload.clicked.connect(self._on_force_upload_all)
        sb.addWidget(self.btn_force_upload)

        sb.addStretch(1)

        # Bottom Close Branch button
        div2 = QFrame()
        div2.setObjectName("SidebarDivider")
        sb.addWidget(div2)
        sb.addSpacing(4)

        self.btn_close_all = QPushButton("  Закрыть филиал")
        self.btn_close_all.setObjectName("NavDanger")
        self.btn_close_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_all.setToolTip("Закрыть и очистить все сеансы филиала (требуется PIN)")
        self.btn_close_all.clicked.connect(self._on_close_all_branch)
        sb.addWidget(self.btn_close_all)

        # Footer Sync + Theme + About (i button only, no Author label)
        div3 = QFrame()
        div3.setObjectName("SidebarDivider")
        sb.addSpacing(4)
        sb.addWidget(div3)

        foot = QHBoxLayout()
        foot.setContentsMargins(2, 2, 0, 0)
        foot.setSpacing(4)
        self.lbl_last_sync = QLabel("Ожидание...")
        self.lbl_last_sync.setStyleSheet("color: #6B7280; font-size: 8pt; font-weight: 600;")

        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("IconBtn")
        self.btn_theme.setFixedSize(26, 26)
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setToolTip("Тёмная / светлая тема")
        self.btn_theme.clicked.connect(self._toggle_dark_mode)

        self.btn_about = QPushButton()
        self.btn_about.setObjectName("IconBtn")
        self.btn_about.setFixedSize(26, 26)
        self.btn_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_about.setToolTip("О программе")
        self.btn_about.clicked.connect(self._show_about_dialog)

        foot.addWidget(self.lbl_last_sync, 1)
        foot.addWidget(self.btn_theme)
        foot.addWidget(self.btn_about)
        sb.addLayout(foot)

        shell.addWidget(self.sidebar)

        # ---- RIGHT WORKSPACE (Minimal adaptivity: fixed min width inside QScrollArea) ----
        ws_scroll = QScrollArea()
        ws_scroll.setWidgetResizable(True)
        ws_scroll.setFrameShape(QFrame.Shape.NoFrame)

        ws = QWidget()
        ws.setMinimumWidth(940)
        ws_lay = QVBoxLayout(ws)
        ws_lay.setContentsMargins(0, 0, 0, 0)
        ws_lay.setSpacing(0)

        # Classic Win32 Workspace Toolbar
        wbar = QFrame()
        wbar.setObjectName("WorkspaceBar")
        wbar.setFixedHeight(42)
        wb_lay = QHBoxLayout(wbar)
        wb_lay.setContentsMargins(14, 4, 14, 4)
        wb_lay.setSpacing(8)

        self.lbl_view_title = QLabel("Живой контроль")
        self.lbl_view_title.setStyleSheet("font-size: 11pt; font-weight: 700;")

        self.inp_live_search = QLineEdit()
        self.inp_live_search.setPlaceholderText("Поиск ПК, отдела, локации...")
        self.inp_live_search.setFixedWidth(220)
        self.inp_live_search.setFixedHeight(26)
        self.inp_live_search.setClearButtonEnabled(True)
        self.inp_live_search.textChanged.connect(self._filter_live_table)

        self.btn_refresh_now = QPushButton("  Обновить")
        self.btn_refresh_now.setFixedHeight(26)
        self.btn_refresh_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_now.clicked.connect(self._on_manual_refresh)

        wb_lay.addWidget(self.lbl_view_title)
        wb_lay.addStretch(1)
        wb_lay.addWidget(self.inp_live_search)
        wb_lay.addWidget(self.btn_refresh_now)
        ws_lay.addWidget(wbar)

        # Force Upload Linear Progress Strip (hidden until triggered)
        self.progress_strip = QFrame()
        self.progress_strip.setObjectName("ProgressStrip")
        self.progress_strip.setVisible(False)
        p_lay = QHBoxLayout(self.progress_strip)
        p_lay.setContentsMargins(14, 6, 14, 6)
        p_lay.setSpacing(10)

        self.lbl_progress_msg = QLabel("Отправка команды всем терминалам...")
        self.lbl_progress_msg.setStyleSheet("font-weight: 700;")
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setMinimumWidth(260)
        btn_hide_prog = QPushButton("✕")
        btn_hide_prog.setFixedSize(24, 24)
        btn_hide_prog.clicked.connect(lambda: self.progress_strip.setVisible(False))

        p_lay.addWidget(self.lbl_progress_msg, 1)
        p_lay.addWidget(self.progress_bar, 1)
        p_lay.addWidget(btn_hide_prog)
        ws_lay.addWidget(self.progress_strip)

        # View Stack (3 active tabs: Live, 1C Lookup, Shelf Map)
        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self._build_live_tab())
        self.view_stack.addWidget(self._build_lookup_tab())
        self.view_stack.addWidget(self._build_shelf_map_tab())
        ws_lay.addWidget(self.view_stack, 1)

        ws_scroll.setWidget(ws)
        shell.addWidget(ws_scroll, 1)
        return page

    def _toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        c = self._sidebar_collapsed
        self.sidebar.setFixedWidth(56 if c else 236)
        self.sb_brand_box.setVisible(not c)
        self.lbl_sec_mon.setVisible(not c)
        self.lbl_sec_tools.setVisible(not c)
        self.lbl_last_sync.setVisible(not c)

        if c:
            self.btn_branch_pill.setText("")
            for btn, _label, _ic in self._nav_buttons:
                btn.setText("")
            self.btn_download_excel.setText("")
            self.btn_msg_all.setText("")
            self.btn_force_upload.setText("")
            self.btn_close_all.setText("")
        else:
            self.btn_branch_pill.setText(f"  {self._current_branch or 'Выбрать филиал'}")
            for btn, label, _ic in self._nav_buttons:
                btn.setText(f"  {label}")
            self.btn_download_excel.setText("  Скачать Excel")
            self.btn_msg_all.setText("  Написать всем ПК")
            self.btn_force_upload.setText("  Закончить пересчёт")
            self.btn_close_all.setText("  Закрыть филиал")
        self._refresh_sidebar_icons()

    def _select_nav_tab(self, idx: int) -> None:
        self._active_tab_idx = idx
        self.view_stack.setCurrentIndex(idx)
        titles = [
            "Живой контроль",
            "Живая сверка с 1С Остатками",
            "Карта стеллажей",
        ]
        self.lbl_view_title.setText(titles[idx] if 0 <= idx < len(titles) else "")
        self.inp_live_search.setVisible(idx == 0)
        for i, (btn, _lbl, _ic) in enumerate(self._nav_buttons):
            btn.setProperty("active", i == idx)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        self._refresh_sidebar_icons()
        self._on_tab_changed(idx)

    def _filter_live_table(self, text: str) -> None:
        q = text.strip().lower()
        for r in range(self.tbl_sessions.rowCount()):
            if not q:
                self.tbl_sessions.setRowHidden(r, False)
                continue
            row_match = False
            for c in (0, 1, 2, 8):
                it = self.tbl_sessions.item(r, c)
                if it and q in it.text().lower():
                    row_match = True
                    break
            self.tbl_sessions.setRowHidden(r, not row_match)

    def _refresh_sidebar_icons(self) -> None:
        dark = getattr(self, "_dark_mode", False)
        muted = "#A0A0A0" if dark else "#444444"
        active_col = "#93C5FD" if dark else "#005A9E"
        danger_col = "#F87171" if dark else "#B91C1C"
        green_col = "#34D399" if dark else "#107C41"

        self.btn_collapse.setIcon(make_icon("panel_right" if self._sidebar_collapsed else "panel_left", muted, 15))
        self.btn_branch_pill.setIcon(make_icon("store", green_col, 15))
        for i, (btn, _lbl, ic) in enumerate(self._nav_buttons):
            btn.setIcon(make_icon(ic, active_col if i == self._active_tab_idx else muted, 15))
        self.btn_download_excel.setIcon(make_icon("excel", green_col, 15))
        self.btn_msg_all.setIcon(make_icon("megaphone", muted, 15))
        self.btn_force_upload.setIcon(make_icon("flag", "#FFFFFF", 15))
        self.btn_close_all.setIcon(make_icon("trash", danger_col, 15))
        self.btn_refresh_now.setIcon(make_icon("refresh", muted, 14))
        theme_ic = make_icon("sun" if dark else "moon", muted, 15)
        info_ic = make_icon("info", muted, 15)
        self.btn_theme.setIcon(theme_ic)
        self.btn_about.setIcon(info_ic)
        self.btn_start_theme.setIcon(theme_ic)
        self.btn_start_about.setIcon(info_ic)

    def _make_kpi_card(self, label: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("KpiCard")
        l = QVBoxLayout(card)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(2)
        lbl_t = QLabel(label)
        lbl_t.setStyleSheet("color: #6B7280; font-size: 8pt; font-weight: 600;")
        lbl_v = QLabel("0")
        lbl_v.setStyleSheet("font-size: 15pt; font-weight: 700;")
        l.addWidget(lbl_t)
        l.addWidget(lbl_v)
        return card, lbl_v

    def _build_live_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(10)

        # Compact Classic Win32 KPI Row
        kpi_row = QHBoxLayout()
        kpi_row.setSpacing(8)
        c1, self.val_online = self._make_kpi_card("Онлайн ПК")
        c2, self.val_qty = self._make_kpi_card("Всего подсчитано (шт.)")
        c_lsp, self.val_lsp = self._make_kpi_card("Сумма ЛСП")
        c3, self.val_rows = self._make_kpi_card("Всего строк")
        c4, self.val_uploaded = self._make_kpi_card("Загружено в бот")
        for c in (c1, c2, c_lsp, c3, c4):
            kpi_row.addWidget(c, 1)
        lay.addLayout(kpi_row)

        # Classic Enterprise Table Container (Double-click row to inspect; compact X at right edge)
        tbl_card = QFrame()
        tbl_card.setObjectName("TableCard")
        tc_lay = QVBoxLayout(tbl_card)
        tc_lay.setContentsMargins(1, 1, 1, 1)
        tc_lay.setSpacing(0)

        self.tbl_sessions = QTableWidget(0, 10)
        self.tbl_sessions.setHorizontalHeaderLabels([
            "ОПЕРАТОР / ПК", "ОТДЕЛ", "ЛОКАЦИЯ", "ШТ.", "СУММА ЛСП", "СТРОК", "НЕИЗВ.", "СКОРОСТЬ", "СТАТУС", ""
        ])
        self.tbl_sessions.setAlternatingRowColors(True)
        self.tbl_sessions.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_sessions.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_sessions.verticalHeader().setVisible(False)
        self.tbl_sessions.cellDoubleClicked.connect(self._on_session_row_double_clicked)
        hdr = self.tbl_sessions.horizontalHeader()
        hdr.setDefaultAlignment(Qt.AlignmentFlag.AlignCenter)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col_i in range(1, 9):
            hdr.setSectionResizeMode(col_i, QHeaderView.ResizeMode.ResizeToContents)
        hdr.setSectionResizeMode(9, QHeaderView.ResizeMode.Fixed)
        hdr.setMinimumSectionSize(36)
        self.tbl_sessions.setColumnWidth(9, 36)
        tc_lay.addWidget(self.tbl_sessions, 1)
        lay.addWidget(tbl_card, 1)
        return w

    def _build_lookup_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        # Row 1: Per-Branch Ostatka + Full 1C Sverka (Excel)
        ost_card = QFrame()
        ost_card.setObjectName("Card")
        ost_row = QHBoxLayout(ost_card)
        ost_row.setContentsMargins(12, 10, 12, 10)
        ost_row.setSpacing(10)

        self.btn_load_ost = QPushButton("📂 Загрузить ostatka.xlsx")
        self.btn_load_ost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ost.clicked.connect(self._on_load_ostatka)

        self.lbl_ost_status = QLabel("Остатки 1C не загружены")
        self.lbl_ost_status.setStyleSheet("color: #64748B; font-size: 9pt; font-weight: 600;")

        self.btn_run_sverka = QPushButton("📊 Сделать сверку (Excel)")
        self.btn_run_sverka.setObjectName("DangerPrimary")
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_sverka.setToolTip("Сформировать и скачать полный файл Сверки с 1С по текущему филиалу")
        self.btn_run_sverka.clicked.connect(self._on_run_full_sverka)

        ost_row.addWidget(self.btn_load_ost)
        ost_row.addWidget(self.lbl_ost_status, 1)
        ost_row.addWidget(self.btn_run_sverka)
        lay.addWidget(ost_card)

        # Row 2: Single Barcode / Article Live Lookup (10-sec sync)
        lookup_row = QHBoxLayout()
        lookup_row.setSpacing(10)

        self.inp_lookup = QLineEdit()
        self.inp_lookup.setPlaceholderText("Проверка одного товара в эфире: введите или сканируйте Штрихкод / Артикул...")
        self.inp_lookup.returnPressed.connect(self._on_start_live_lookup)

        self.btn_check_item = QPushButton("🔍 Проверить в эфире")
        self.btn_check_item.setObjectName("DangerPrimary")
        self.btn_check_item.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_item.clicked.connect(self._on_start_live_lookup)

        lookup_row.addWidget(self.inp_lookup, 1)
        lookup_row.addWidget(self.btn_check_item)
        lay.addLayout(lookup_row)

        # Result Panel (instant live lookup + live auto-refresh)
        self.result_panel = QWidget()
        res_lay = QVBoxLayout(self.result_panel)
        res_lay.setContentsMargins(0, 0, 0, 0)
        res_lay.setSpacing(12)

        hdr_res_row = QHBoxLayout()
        self.lbl_res_product = QLabel("Введите штрихкод или артикул для живой сверки с остатками 1C")
        self.lbl_res_product.setStyleSheet("font-size: 12pt; font-weight: 800;")
        self.lbl_lookup_live = QLabel("")
        self.lbl_lookup_live.setStyleSheet("color: #15803D; font-size: 8.5pt; font-weight: 700;")
        hdr_res_row.addWidget(self.lbl_res_product, 1)
        hdr_res_row.addWidget(self.lbl_lookup_live)
        res_lay.addLayout(hdr_res_row)

        # 3 Comparison KPI Cards
        cmp_row = QHBoxLayout()
        cmp_row.setSpacing(12)
        c_baza, self.val_cmp_baza = self._make_kpi_card("База 1C (ostatka)")
        c_cnt, self.val_cmp_cnt = self._make_kpi_card("Подсчитано сейчас (живой эфир)")
        c_diff, self.val_cmp_diff = self._make_kpi_card("Разница (Подсчёт − База)")
        for c in (c_baza, c_cnt, c_diff):
            cmp_row.addWidget(c, 1)
        res_lay.addLayout(cmp_row)

        # Per-Location / Per-Employee Breakdown Table
        self.tbl_lookup = QTableWidget(0, 5)
        self.tbl_lookup.setHorizontalHeaderLabels(["Локация", "Сотрудник", "Отдел", "Кол-во", "Статус сеанса"])
        self.tbl_lookup.setAlternatingRowColors(True)
        self.tbl_lookup.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_lookup.verticalHeader().setVisible(False)
        lh = self.tbl_lookup.horizontalHeader()
        lh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        lh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        lh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        lh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        lh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        res_lay.addWidget(self.tbl_lookup, 1)

        done_row = QHBoxLayout()
        done_row.addStretch(1)
        self.btn_lookup_done = QPushButton("✅ Готово")
        self.btn_lookup_done.setObjectName("DangerPrimary")
        self.btn_lookup_done.setMinimumWidth(160)
        self.btn_lookup_done.setMinimumHeight(36)
        self.btn_lookup_done.setEnabled(False)
        self.btn_lookup_done.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_lookup_done.setToolTip("Очистить штрихкод и сбросить результат проверки")
        self.btn_lookup_done.clicked.connect(self._on_lookup_done)
        done_row.addWidget(self.btn_lookup_done)
        res_lay.addLayout(done_row)

        lay.addWidget(self.result_panel, 1)
        return w

    def _build_shelf_map_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        top = QHBoxLayout()
        self.lbl_map_stats = QLabel("Нажмите «Обновить карту» для загрузки стеллажей филиала")
        self.lbl_map_stats.setStyleSheet("font-size: 9.5pt; font-weight: 700;")
        btn_ref_map = QPushButton("↻ Обновить карту")
        btn_ref_map.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ref_map.clicked.connect(self._refresh_shelf_map)
        top.addWidget(self.lbl_map_stats, 1)
        top.addWidget(btn_ref_map)
        lay.addLayout(top)

        self.map_scroll = QScrollArea()
        self.map_scroll.setWidgetResizable(True)
        self.map_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.map_container = QWidget()
        self.map_rows_lay = QVBoxLayout(self.map_container)
        self.map_rows_lay.setContentsMargins(2, 2, 2, 2)
        self.map_rows_lay.setSpacing(12)
        self.map_rows_lay.addStretch(1)
        self.map_scroll.setWidget(self.map_container)
        lay.addWidget(self.map_scroll, 1)
        return w

    def _build_peresort_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(10, 10, 10, 10)
        lay.setSpacing(10)

        # Toolbar
        top = QHBoxLayout()
        top.setSpacing(8)
        self.cmb_peresort_dept = QComboBox()
        self.cmb_peresort_dept.setMinimumWidth(180)
        self.cmb_peresort_dept.addItem("Все отделы", "")
        self.cmb_peresort_dept.currentIndexChanged.connect(self._recompute_peresort_view)

        self.cmb_peresort_mode = QComboBox()
        self.cmb_peresort_mode.setMinimumWidth(230)
        self.cmb_peresort_mode.addItem("🔀 Авто-Пересорт (пары + / −)", "peresort")
        self.cmb_peresort_mode.addItem("🟢 Излишки (+) — Топ по ЛСП", "surplus")
        self.cmb_peresort_mode.addItem("🔴 Недостачи (−) — Топ по ЛСП", "shortage")
        self.cmb_peresort_mode.addItem("⚖ Все расхождения — Топ по ЛСП", "all")
        self.cmb_peresort_mode.currentIndexChanged.connect(self._render_peresort_table)

        self.inp_peresort_search = QLineEdit()
        self.inp_peresort_search.setPlaceholderText("Фильтр по названию, штрихкоду, артикулу...")
        self.inp_peresort_search.textChanged.connect(self._render_peresort_table)

        self.btn_peresort_refresh = QPushButton("↻ Обновить")
        self.btn_peresort_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_peresort_refresh.clicked.connect(self._refresh_peresort_tab)

        self.btn_peresort_export = QPushButton("📥 Экспорт Excel")
        self.btn_peresort_export.setObjectName("DangerPrimary")
        self.btn_peresort_export.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_peresort_export.clicked.connect(self._export_peresort_excel)

        top.addWidget(QLabel("Отдел:"))
        top.addWidget(self.cmb_peresort_dept)
        top.addWidget(self.cmb_peresort_mode)
        top.addWidget(self.inp_peresort_search, 1)
        top.addWidget(self.btn_peresort_refresh)
        top.addWidget(self.btn_peresort_export)
        lay.addLayout(top)

        # Summary strip
        self.lbl_peresort_summary = QLabel("Загрузите файл остатков 1C (.xlsx) во вкладке сверки, чтобы увидеть живые расхождения и авто-пересорт.")
        self.lbl_peresort_summary.setStyleSheet("font-size: 9.5pt; font-weight: 700; padding: 4px 2px;")
        lay.addWidget(self.lbl_peresort_summary)

        # Fast interactive table (no ResizeToContents freeze)
        self.tbl_peresort = QTableWidget(0, 9)
        self.tbl_peresort.setAlternatingRowColors(True)
        self.tbl_peresort.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_peresort.verticalHeader().setVisible(False)
        self.tbl_peresort.verticalHeader().setDefaultSectionSize(30)
        lay.addWidget(self.tbl_peresort, 1)
        return w

    def _refresh_peresort_tab(self) -> None:
        if not self._current_branch:
            return
        if not self._ostatka_map:
            self.lbl_peresort_summary.setText("⚠ Сначала загрузите файл остатков 1C (.xlsx) во вкладке «Живая сверка с 1C Остатками».")
            self.tbl_peresort.setRowCount(0)
            return
        self.btn_peresort_refresh.setEnabled(False)
        self.lbl_peresort_summary.setText("⏳ Загрузка живых сканов филиала и расчёт пересорта...")
        branch = self._current_branch
        ost_snap = dict(self._ostatka_map)
        cat_snap = dict(self._catalog_by_bc)
        cur_dept = self.cmb_peresort_dept.currentData() or ""

        def _fetch_and_compute() -> tuple:
            data = control_engine.fetch_branch_items(branch)
            raw_items = data.get("items") or []
            res = control_engine.compute_live_discrepancies_and_peresort(
                raw_items, ost_snap, cat_snap, dept_filter=cur_dept
            )
            return raw_items, res

        def _ok(payload: tuple) -> None:
            self.btn_peresort_refresh.setEnabled(True)
            try:
                raw_items, res = payload
                self._peresort_raw_items = raw_items
                self._apply_peresort_result(res, cur_dept)
            except Exception as exc:
                self.lbl_peresort_summary.setText(f"❌ Ошибка расчёта: {exc}")

        def _err(e: str) -> None:
            self.btn_peresort_refresh.setEnabled(True)
            self.lbl_peresort_summary.setText(f"❌ Ошибка загрузки: {e}")

        self._start_worker(_fetch_and_compute, _ok, _err)

    def _apply_peresort_result(self, res: dict, cur_dept: str = "") -> None:
        self._peresort_result = res
        depts = res.get("departments") or []
        if depts and self.cmb_peresort_dept.count() <= 1:
            self.cmb_peresort_dept.blockSignals(True)
            self.cmb_peresort_dept.clear()
            self.cmb_peresort_dept.addItem("Все отделы", "")
            for d in depts:
                self.cmb_peresort_dept.addItem(d, d)
            idx = self.cmb_peresort_dept.findData(cur_dept)
            self.cmb_peresort_dept.setCurrentIndex(idx if idx >= 0 else 0)
            self.cmb_peresort_dept.blockSignals(False)

        sm = res.get("summary") or {}
        self.lbl_peresort_summary.setText(
            f"🟢 Излишки (+): {sm.get('surp_cnt',0)} поз. ({fmt_qty(sm.get('surp_qty',0))} шт / {fmt_money(sm.get('surp_lsp',0))})   •   "
            f"🔴 Недостачи (−): {sm.get('short_cnt',0)} поз. ({fmt_qty(sm.get('short_qty',0))} шт / {fmt_money(sm.get('short_lsp',0))})   •   "
            f"🔀 Авто-Пересорт: {sm.get('peresort_cnt',0)} пар ({fmt_qty(sm.get('peresort_qty',0))} шт / {fmt_money(sm.get('peresort_lsp',0))})"
        )
        self._render_peresort_table()

    def _recompute_peresort_view(self) -> None:
        if not self._ostatka_map:
            return
        cur_dept = self.cmb_peresort_dept.currentData() or ""
        res = control_engine.compute_live_discrepancies_and_peresort(
            self._peresort_raw_items,
            self._ostatka_map,
            self._catalog_by_bc,
            dept_filter=cur_dept,
        )
        self._apply_peresort_result(res, cur_dept)

    def _render_peresort_table(self) -> None:
        res = self._peresort_result or {}
        mode = self.cmb_peresort_mode.currentData() or "peresort"
        q = self.inp_peresort_search.text().strip().lower()
        tbl = self.tbl_peresort
        tbl.setUpdatesEnabled(False)
        try:
            h = tbl.horizontalHeader()
            if mode == "peresort":
                pairs = res.get("peresort_pairs") or []
                if q:
                    pairs = [
                        p for p in pairs
                        if q in f"{p['short_bc']} {p['short_name']} {p['surp_bc']} {p['surp_name']} {p['department']}".lower()
                    ]
                tbl.setColumnCount(8)
                tbl.setHorizontalHeaderLabels([
                    "Совп.", "Товар Недостача (−)", "Нед.", "Товар Излишек (+)", "Изл.", "Цена ЛСП", "Компенс.", "Локации"
                ])
                for c, w_px in ((0, 62), (2, 62), (4, 62), (5, 95), (6, 115), (7, 115)):
                    h.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                    tbl.setColumnWidth(c, w_px)
                h.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
                h.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)

                tbl.setRowCount(len(pairs))
                c_red, c_grn, c_blue = QColor("#DC2626"), QColor("#15803D"), QColor("#1D4ED8")
                for r, p in enumerate(pairs):
                    vals = (
                        f"{p['score_pct']}%",
                        f"{p['short_name']} [{p['short_bc']}]",
                        fmt_qty(p["short_diff"]),
                        f"{p['surp_name']} [{p['surp_bc']}]",
                        f"+{fmt_qty(p['surp_diff'])}",
                        fmt_money(p["lsp"]),
                        f"{fmt_qty(p['comp_qty'])} шт ({fmt_money(p['comp_lsp'])})",
                        p["locations"],
                    )
                    for c, v in enumerate(vals):
                        it = QTableWidgetItem(v)
                        if c in (0, 2, 4, 5, 6, 7):
                            it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        if c == 0:
                            it.setForeground(c_blue)
                        elif c == 2:
                            it.setForeground(c_red)
                        elif c == 4:
                            it.setForeground(c_grn)
                        tbl.setItem(r, c, it)
            else:
                src_list = (
                    res.get("surpluses") if mode == "surplus"
                    else res.get("shortages") if mode == "shortage"
                    else res.get("all_diffs")
                ) or []
                if q:
                    src_list = [
                        x for x in src_list
                        if q in f"{x['barcode']} {x['article']} {x['product_name']} {x['department']} {x['locations']}".lower()
                    ]
                src_list = src_list[:300]
                tbl.setColumnCount(9)
                tbl.setHorizontalHeaderLabels([
                    "Штрихкод", "Артикул", "Наименование", "Отдел", "1С", "Факт", "Разница", "Сумма ЛСП", "Локации"
                ])
                for c, w_px in ((0, 128), (1, 118), (3, 130), (4, 64), (5, 64), (6, 74), (7, 108), (8, 110)):
                    h.setSectionResizeMode(c, QHeaderView.ResizeMode.Interactive)
                    tbl.setColumnWidth(c, w_px)
                h.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)

                tbl.setRowCount(len(src_list))
                c_red, c_grn = QColor("#DC2626"), QColor("#15803D")
                for r, x in enumerate(src_list):
                    sign = "+" if x["diff"] > 0 else ""
                    vals = (
                        x["barcode"],
                        x["article"],
                        x["product_name"],
                        x["department"],
                        fmt_qty(x["baza_qty"]),
                        fmt_qty(x["fact_qty"]),
                        f"{sign}{fmt_qty(x['diff'])}",
                        f"{sign}{fmt_money(x['diff_lsp'])}",
                        x["locations"],
                    )
                    for c, v in enumerate(vals):
                        it = QTableWidgetItem(v)
                        if c != 2:
                            it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                        if c in (6, 7):
                            it.setForeground(c_grn if x["diff"] > 0 else c_red)
                        tbl.setItem(r, c, it)
        finally:
            tbl.setUpdatesEnabled(True)

    def _export_peresort_excel(self) -> None:
        if not self._peresort_result:
            QMessageBox.information(self, "Нет данных", "Сначала обновите данные во вкладке «Сверка и пересорт».")
            return
        br = self._current_branch or "branch"
        fname = f"Peresort_Sverka_{br}.xlsx"
        path, _ = QFileDialog.getSaveFileName(self, "Сохранить Excel", fname, "Excel (*.xlsx)")
        if not path:
            return
        try:
            control_engine.export_peresort_xlsx(
                path,
                br,
                self.cmb_peresort_dept.currentText(),
                self._peresort_result.get("all_diffs") or [],
                self._peresort_result.get("peresort_pairs") or [],
            )
            QMessageBox.information(self, "Готово", f"Отчёт успешно сохранён:\n{path}")
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка", str(exc))

    # =========================================================================
    # Data Loading & Navigation
    # =========================================================================
    def _refresh_branches_dropdown(self) -> None:
        cur_br = self.cmb_branch.currentData() or ""

        def _ok_br(res) -> None:
            branches, open_set = res
            self.cmb_branch.clear()
            sel_idx = 0
            for idx, b in enumerate(branches):
                label = f"{b}  •  🟢 Открыт" if b in open_set else b
                self.cmb_branch.addItem(label, b)
                if b == cur_br:
                    sel_idx = idx
            if branches:
                self.cmb_branch.setCurrentIndex(sel_idx)

        self._start_worker(control_engine.fetch_branches_with_status, _ok_br, lambda _e: None)

    def _load_initial_data(self) -> None:
        self._refresh_branches_dropdown()

        def _ok_cat(res) -> None:
            by_bc, by_art, cnt = res
            self._catalog_by_bc = by_bc
            self._catalog_by_art = by_art
            self.lbl_catalog_info.setText(f"Каталог товаров синхронизирован: {cnt:,} поз.".replace(",", " "))

        self._start_worker(
            control_engine.sync_catalog_cache,
            _ok_cat,
            lambda _e: self.lbl_catalog_info.setText("Каталог: используется локальный кеш"),
        )

    def _enter_selected_branch(self) -> None:
        br = self.cmb_branch.currentData() or self.cmb_branch.currentText().strip()
        if not br:
            return
        self.btn_enter_branch.setEnabled(False)
        self.btn_enter_branch.setText("Проверка статуса...")

        def _restore_btn() -> None:
            self.btn_enter_branch.setEnabled(True)
            self.btn_enter_branch.setText("Открыть контроль филиала →")

        def _on_status(data: dict) -> None:
            _restore_btn()
            pin_set = bool(data.get("pin_set"))
            has_sessions = bool(data.get("sessions"))
            if pin_set or has_sessions:
                self._open_branch_dashboard(br)
                return

            dlg = PinDialog(self, branch=br, mode="create")
            if dlg.exec() != QDialog.DialogCode.Accepted:
                return
            pin = dlg.pin_code()
            self.btn_enter_branch.setEnabled(False)
            self.btn_enter_branch.setText("Открытие филиала...")

            def _pin_ok(_res: dict) -> None:
                _restore_btn()
                self._open_branch_dashboard(br)

            def _pin_err(err: str) -> None:
                _restore_btn()
                QMessageBox.critical(self, "Ошибка", str(err))

            self._start_worker(
                control_engine.send_session_action,
                _pin_ok,
                _pin_err,
                "set_branch_pin",
                "",
                br,
                pin,
            )

        def _on_err(err: str) -> None:
            _restore_btn()
            QMessageBox.warning(
                self,
                "Ошибка связи",
                f"Не удалось проверить статус филиала «{br}»:\n{err}",
            )

        self._start_worker(control_engine.fetch_branch_status, _on_status, _on_err, br)

    def _open_branch_dashboard(self, br: str) -> None:
        self._current_branch = br
        self.btn_branch_pill.setText("" if self._sidebar_collapsed else f"  {br}")
        self.btn_branch_pill.setToolTip(f"{br} — нажмите, чтобы сменить филиал")
        self.lbl_status_branch.setText(f"Филиал: {br}")
        self.lbl_status_main.setText("Загрузка статуса филиала...")
        self.btn_download_excel.setEnabled(False)
        self.progress_strip.setVisible(False)
        self.stack.setCurrentWidget(self.page_control)
        self._select_nav_tab(0)
        # Load per-branch ostatka.xlsx strictly for this branch
        self._ostatka_map = {}
        self._ostatka_meta = None
        self.btn_run_sverka.setEnabled(False)
        self.lbl_ost_status.setText(f"Проверка остатков для {br}...")
        self._on_lookup_done(focus_input=False)
        self._load_saved_branch_ostatka(br)
        self._refresh_branch_status()
        self._poll_timer.start()

    def _go_branch_select(self) -> None:
        self._poll_timer.stop()
        self._upload_timer.stop()
        self._lookup_timer.stop()
        self._current_branch = ""
        self._ostatka_map = {}
        self._ostatka_meta = None
        self.lbl_status_branch.setText("Филиал не выбран")
        self.lbl_status_main.setText("Готов к работе")
        self.btn_run_sverka.setEnabled(False)
        self.progress_strip.setVisible(False)
        self.stack.setCurrentWidget(self.page_select)
        self._refresh_branches_dropdown()

    # =========================================================================
    # Live 10s Branch Monitor & Immediate Manual Refresh
    # =========================================================================
    def _on_manual_refresh(self) -> None:
        """Мгновенное обновление всех актуальных данных по нажатию «Обновить»."""
        if not self._current_branch:
            return
        # Перезапускаем 10-сек таймер с нуля, чтобы не было лишнего дубля
        if self._poll_timer.isActive():
            self._poll_timer.start()
        self._manual_refresh_pending = True
        self.btn_refresh_now.setEnabled(False)
        self.btn_refresh_now.setText("  Обновление...")
        self.lbl_status_main.setText("Обновление данных с сервера...")

        self._refresh_branch_status(from_manual=True)
        cur_idx = self.view_stack.currentIndex()
        if cur_idx == 1 and self._pending_lookup_query:
            self._refresh_active_lookup()
        elif cur_idx == 2:
            self._refresh_shelf_map()

    def _finish_manual_refresh_ui(self, err_msg: str = "") -> None:
        if self._manual_refresh_pending:
            self._manual_refresh_pending = False
            self.btn_refresh_now.setEnabled(True)
            self.btn_refresh_now.setText("  Обновить")
        if err_msg:
            self.lbl_status_main.setText(f"Ошибка обновления: {err_msg}")
        else:
            self.lbl_status_main.setText(f"Обновлено: {time.strftime('%H:%M:%S')}")

    def _refresh_branch_status(self, from_manual: bool = False) -> None:
        if not self._current_branch:
            return
        br = self._current_branch

        def _ok(data: dict) -> None:
            if self._current_branch != br:
                self._finish_manual_refresh_ui()
                return
            self._render_branch_status(data, skip_shelf_map=from_manual)
            self._finish_manual_refresh_ui()

        def _err(e: str) -> None:
            self.lbl_last_sync.setText(f"Ошибка связи")
            self._finish_manual_refresh_ui(err_msg=e)

        self._start_worker(control_engine.fetch_branch_status, _ok, _err, br)

    def _render_branch_status(self, data: dict, skip_shelf_map: bool = False) -> None:
        # Авто-выход, если филиал был закрыт из Telegram-бота
        if data.get("pin_set") is False and not (data.get("sessions") or []):
            br_closed = self._current_branch
            self._go_branch_select()
            QMessageBox.information(
                self,
                "Филиал закрыт",
                f"Инвентаризация по филиалу «{br_closed}» была закрыта администратором.",
            )
            return

        summary = data.get("summary") or {}
        sessions = data.get("sessions") or []

        up_cnt = int(summary.get("uploaded_count", 0) or 0)
        tot_sess = int(summary.get("total_sessions", 0) or 0)
        online_cnt = int(summary.get("online_count", 0) or 0)
        self.val_online.setText(str(online_cnt))
        self.val_qty.setText(fmt_qty(summary.get("total_qty", 0)))
        self.val_lsp.setText(fmt_qty(round(float(summary.get("total_lsp", 0) or 0))))
        self.val_rows.setText(fmt_qty(summary.get("total_rows", 0)))
        self.val_uploaded.setText(f"{up_cnt} / {tot_sess}")
        all_done = (tot_sess > 0 and up_cnt >= tot_sess)
        self.btn_download_excel.setEnabled(all_done)
        self.btn_download_excel.setToolTip(
            "Скачать сводный Excel-файл филиала"
            if all_done
            else f"Доступно после завершения всех сеансов ({up_cnt} / {tot_sess} загружено)"
        )
        ts_now = time.strftime("%H:%M:%S")
        self.lbl_last_sync.setText(f"Эфир • {ts_now}")
        self.lbl_status_branch.setText(f"Филиал: {self._current_branch}  |  Онлайн: {online_cnt} / {tot_sess}")

        self.tbl_sessions.setRowCount(len(sessions))
        state_labels = {
            "scanning": ("🟢 Сканирует", "#15803D"),
            "idle": ("🟡 Пауза", "#B45309"),
            "finished": ("✅ Закончено", "#15803D"),
            "updated": ("🔄 Обновлено", "#005A9E"),
            "uploaded": ("✅ Закончено", "#15803D"),
            "offline": ("🔴 Офлайн", "#6B7280"),
        }

        self._last_sessions = sessions
        idle_bg = QBrush(QColor("#3D2C0A" if self._dark_mode else "#FFFBEB"))

        for r, s in enumerate(sessions):
            sid = s["session_id"]
            emp_name = str(s.get("employee") or "—")
            shelf_name = str(s.get("shelf") or s.get("loc_prefix") or "—")
            st_key = s.get("state", "offline")
            st_text, st_col = state_labels.get(st_key, ("🔴 Офлайн", "#6B7280"))

            speed = float(s.get("speed_per_min") or 0.0)
            scan_ago = int(s.get("last_scan_sec") or 9999)
            is_idle_warn = (st_key in ("idle", "scanning") and 300 <= scan_ago < 9000)
            act_txt = f"{speed:.1f} шт/мин • {fmt_ago(scan_ago)}"
            if is_idle_warn:
                act_txt += " ⚠"

            vals = [
                emp_name,
                str(s.get("target_dept") or "—"),
                shelf_name,
                fmt_qty(s.get("total_qty", 0)),
                fmt_qty(round(float(s.get("total_lsp", 0) or 0))),
                str(s.get("total_rows", 0)),
                str(s.get("unknown_rows", 0)),
                act_txt,
                st_text,
            ]
            for c, v in enumerate(vals):
                item = QTableWidgetItem(v)
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
                    if c == 0
                    else Qt.AlignmentFlag.AlignCenter
                )
                if c == 7 and is_idle_warn:
                    item.setForeground(QColor("#B45309"))
                if c == 8:
                    item.setForeground(QColor(st_col))
                    f = item.font()
                    f.setBold(True)
                    item.setFont(f)
                if is_idle_warn:
                    item.setBackground(idle_bg)
                self.tbl_sessions.setItem(r, c, item)

            # Edge-aligned compact X delete button (double-click row opens SessionItemsDialog)
            del_w = QWidget()
            del_w.setStyleSheet("background: transparent;")
            d_lay = QHBoxLayout(del_w)
            d_lay.setContentsMargins(2, 2, 2, 2)
            d_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)

            btn_del = QPushButton("✕")
            btn_del.setObjectName("TableDeleteXBtn")
            btn_del.setToolTip(f"Удалить сеанс «{emp_name}» (PIN)")
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.clicked.connect(lambda _=False, s_id=sid, emp=emp_name: self._on_delete_session(s_id, emp))

            d_lay.addWidget(btn_del)
            self.tbl_sessions.setCellWidget(r, 9, del_w)
            self.tbl_sessions.setRowHeight(r, 32)

        self._filter_live_table(self.inp_live_search.text())
        if not skip_shelf_map and self.view_stack.currentIndex() == 2:
            self._refresh_shelf_map()

    def _on_tab_changed(self, idx: int) -> None:
        if idx == 2 and self._current_branch:
            self._refresh_shelf_map()

    def _on_session_row_double_clicked(self, row: int, col: int) -> None:
        if col == 9:
            return
        if 0 <= row < len(self._last_sessions):
            s = self._last_sessions[row]
            self._on_view_session(
                s["session_id"],
                str(s.get("employee") or "—"),
                str(s.get("shelf") or s.get("loc_prefix") or "—"),
            )

    def _on_view_session(self, session_id: str, employee: str, shelf: str) -> None:
        dlg = SessionItemsDialog(self, session_id, employee, shelf)
        dlg.exec()

    def _on_send_message_all(self) -> None:
        if not self._current_branch:
            return
        text, ok = QInputDialog.getText(
            self,
            "Сообщение на все ПК филиала",
            f"Введите сообщение для всех активных ПК филиала «{self._current_branch}»:",
        )
        if not ok or not text.strip():
            return

        def _ok(res: dict) -> None:
            cnt = int(res.get("sent_count") or 0)
            QMessageBox.information(
                self,
                "Сообщение отправлено",
                f"✅ Сообщение отправлено на все ПК филиала (получателей: {cnt}).",
            )

        self._start_worker(
            control_engine.send_admin_message,
            _ok,
            lambda e: QMessageBox.warning(self, "Ошибка", str(e)),
            text.strip(),
            self._current_branch,
        )

    def _refresh_shelf_map(self) -> None:
        if not self._current_branch:
            return
        br = self._current_branch
        self._start_worker(
            control_engine.fetch_shelf_map,
            lambda d: self._render_shelf_map(d) if self._current_branch == br else None,
            lambda _e: None,
            br,
        )

    def _render_shelf_map(self, data: dict) -> None:
        stats = data.get("stats") or {}
        rows = data.get("rows") or []
        self.lbl_map_stats.setText(
            f"Стеллажей: {stats.get('total', 0)}   •   "
            f"🟢 Завершено: {stats.get('done', 0)}   •   "
            f"🟡 В работе: {stats.get('active', 0)}   •   "
            f"🔴 Пропущено: {stats.get('missing', 0)}"
        )

        # Clear existing row widgets
        while self.map_rows_lay.count() > 0:
            item = self.map_rows_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not rows:
            lbl_empty = QLabel("Пока нет данных по стеллажам — как только сотрудники начнут сканирование, карта появится автоматически.")
            lbl_empty.setStyleSheet("color: #64748B; font-size: 10pt; padding: 24px;")
            self.map_rows_lay.addWidget(lbl_empty)
            self.map_rows_lay.addStretch(1)
            return

        tile_styles = {
            "done": "QPushButton { background: #DCFCE7; color: #14532D; border: 1px solid #16A34A; border-radius: 2px; font-size: 9pt; font-weight: 700; padding: 4px; } QPushButton:hover { background: #BBF7D0; }",
            "active": "QPushButton { background: #FEF3C7; color: #92400E; border: 2px solid #D97706; border-radius: 2px; font-size: 9pt; font-weight: 700; padding: 4px; } QPushButton:hover { background: #FDE68A; }",
            "missing": "QPushButton { background: #FEE2E2; color: #991B1B; border: 1px dashed #DC2626; border-radius: 2px; font-size: 9pt; font-weight: 700; padding: 4px; } QPushButton:hover { background: #FECACA; }",
            "locked": "QPushButton { background: #EAEAEA; color: #4B5563; border: 1px solid #ADADAD; border-radius: 2px; font-size: 9pt; font-weight: 700; padding: 4px; } QPushButton:hover { background: #DCDCDC; }",
        }

        # Outer 3xN Parent Letter Matrix (A, B, C across top; D, E, F below...)
        outer_w = QWidget()
        outer_grid = QGridLayout(outer_w)
        outer_grid.setContentsMargins(4, 4, 4, 4)
        outer_grid.setHorizontalSpacing(16)
        outer_grid.setVerticalSpacing(16)
        for c_i in range(3):
            outer_grid.setColumnStretch(c_i, 1)

        for r_idx, rinfo in enumerate(rows):
            card = QFrame()
            card.setObjectName("Card")
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(14, 12, 14, 14)
            c_lay.setSpacing(10)

            hdr = QLabel(f"{rinfo['prefix']}")
            hdr.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hdr.setStyleSheet("font-size: 13pt; font-weight: 900; color: #DC2626; letter-spacing: 0.5px;")
            c_lay.addWidget(hdr)

            # Inner 4xN Shelf Matrix (1, 2, 3, 4 on row 1; 5, 6, 7, 8 on row 2...)
            inner_grid = QGridLayout()
            inner_grid.setHorizontalSpacing(8)
            inner_grid.setVerticalSpacing(8)
            for ic in range(4):
                inner_grid.setColumnStretch(ic, 1)

            for idx, cell in enumerate(rinfo["cells"]):
                loc = cell["loc"]
                num_lbl = str(cell["num"]) if cell.get("num") else loc
                st = cell["status"]
                qty_s = "—" if st == "missing" else f"{fmt_qty(cell['qty'])}"
                btn = QPushButton("")
                btn.setMinimumSize(66, 58)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(tile_styles.get(st, tile_styles["locked"]))
                b_lay = QVBoxLayout(btn)
                b_lay.setContentsMargins(4, 4, 4, 4)
                b_lay.setSpacing(1)
                lbl_num = QLabel(num_lbl)
                lbl_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_num.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                lbl_num.setStyleSheet("background: transparent; border: none; color: #DC2626; font-size: 13pt; font-weight: 900;")
                lbl_q = QLabel(qty_s)
                lbl_q.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_q.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                qty_col = {"done": "#14532D", "active": "#92400E", "missing": "#991B1B"}.get(st, "#475569")
                lbl_q.setStyleSheet(f"background: transparent; border: none; color: {qty_col}; font-size: 9pt; font-weight: 700;")
                b_lay.addWidget(lbl_num)
                b_lay.addWidget(lbl_q)
                emps = ", ".join(cell.get("employees") or [])
                tip_qty = "Пропущен (0 шт)" if st == "missing" else f"{fmt_qty(cell['qty'])} шт"
                btn.setToolTip(f"{loc} • {tip_qty}" + (f" • {emps}" if emps else ""))
                btn.clicked.connect(lambda _=False, lc=loc: self._on_open_shelf_loc(lc))
                inner_grid.addWidget(btn, idx // 4, idx % 4)

            c_lay.addLayout(inner_grid)
            c_lay.addStretch(1)
            outer_grid.addWidget(card, r_idx // 3, r_idx % 3)

        self.map_rows_lay.addWidget(outer_w)
        self.map_rows_lay.addStretch(1)

    def _on_open_shelf_loc(self, loc: str) -> None:
        if not self._current_branch:
            return
        dlg = LocationItemsDialog(self, self._current_branch, loc)
        dlg.exec()

    def _on_delete_session(self, session_id: str, employee: str) -> None:
        ans = QMessageBox.question(
            self,
            "Удалить сеанс",
            f"Удалить сеанс сотрудника «{employee}» из бота и очистить на его ПК?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        dlg = PinDialog(
            self,
            branch=self._current_branch,
            mode="verify",
            action_text=f"Введите PIN-код филиала «{self._current_branch}» (1–4 цифры), чтобы удалить сеанс сотрудника «{employee}»:",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pin = dlg.pin_code()
        self._start_worker(
            control_engine.send_session_action,
            lambda _r: self._refresh_branch_status(),
            lambda e: QMessageBox.warning(self, "Доступ запрещён", str(e)),
            "delete",
            session_id,
            self._current_branch,
            pin,
        )

    # =========================================================================
    # Force Upload All Active Sessions (Linear Progress Bar -> "Готово!")
    # =========================================================================
    def _on_force_upload_all(self) -> None:
        if not self._current_branch:
            return
        self.progress_strip.setVisible(True)
        self.progress_bar.setValue(10)
        self.lbl_progress_msg.setStyleSheet("font-weight: 700; color: #B91C1C;")
        self.lbl_progress_msg.setText("Отправка команды массовой выгрузки на все ПК филиала...")
        self.btn_force_upload.setEnabled(False)

        def _ok(res: dict) -> None:
            pending = int(res.get("pending_online") or 0)
            if pending == 0:
                self._finish_upload_progress("✅ Готово! Все сеансы филиала загружены в бот.")
            else:
                self._upload_poll_active = True
                self._upload_poll_started = time.time()
                self.progress_bar.setValue(25)
                self.lbl_progress_msg.setText(f"Ожидание выгрузки активных ПК ({pending} шт.)...")
                self._upload_timer.start()

        def _err(e: str) -> None:
            self.btn_force_upload.setEnabled(True)
            self.lbl_progress_msg.setText(f"Ошибка выгрузки: {e}")

        self._start_worker(
            control_engine.send_session_action,
            _ok,
            _err,
            "force_upload_all",
            "",
            self._current_branch,
        )

    def _poll_force_upload_progress(self) -> None:
        if not self._upload_poll_active or not self._current_branch:
            self._upload_timer.stop()
            return

        def _ok(data: dict) -> None:
            self._render_branch_status(data)
            summary = data.get("summary") or {}
            tot = max(1, int(summary.get("total_sessions") or 1))
            up = int(summary.get("uploaded_count") or 0)
            pct = min(99, max(25, int((up / tot) * 100)))
            self.progress_bar.setValue(pct)
            self.lbl_progress_msg.setText(f"Загружено в бот: {up} из {tot} сеансов...")

            elapsed = time.time() - self._upload_poll_started
            if up >= tot or elapsed >= 18.0:
                self._finish_upload_progress(f"✅ Готово! Загружено в бот: {up} из {tot} сеансов.")

        self._start_worker(control_engine.fetch_branch_status, _ok, lambda _e: None, self._current_branch)

    def _finish_upload_progress(self, msg: str) -> None:
        self._upload_poll_active = False
        self._upload_timer.stop()
        self.progress_bar.setValue(100)
        self.lbl_progress_msg.setStyleSheet("font-weight: 800; color: #15803D;")
        self.lbl_progress_msg.setText(msg)
        self.btn_force_upload.setEnabled(True)
        self._refresh_branch_status()

    # =========================================================================
    # Close & Wipe ALL Sessions of Branch (Bot + All Child PCs)
    # =========================================================================
    def _on_close_all_branch(self) -> None:
        if not self._current_branch:
            return
        ans = QMessageBox.warning(
            self,
            "Закрыть филиал",
            f"Вы уверены, что хотите ПОЛНОСТЬЮ закрыть и очистить все сеансы филиала {self._current_branch}?\n\n"
            "• Все сеансы этого филиала будут удалены из Telegram-бота\n"
            "• На всех ПК филиала активные сеансы автоматически закроются и очистятся",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        dlg = PinDialog(
            self,
            branch=self._current_branch,
            mode="verify",
            action_text=(
                f"Введите PIN-код филиала «{self._current_branch}» (1–4 цифры), чтобы закрыть все сеансы "
                "и заблокировать запуск новых пересчётов до следующей инвентаризации:"
            ),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        pin = dlg.pin_code()
        br_name = self._current_branch

        def _ok(res: dict) -> None:
            cnt = int(res.get("cleared_count") or 0)
            QMessageBox.information(
                self,
                "Готово",
                f"Все сеансы филиала {br_name} закрыты и очищены ({cnt} шт.).\n"
                "Доступ филиала для терминалов InverScan снова закрыт.",
            )
            self._go_branch_select()

        self._start_worker(
            control_engine.send_session_action,
            _ok,
            lambda e: QMessageBox.warning(self, "Доступ запрещён", str(e)),
            "close_all_branch",
            "",
            br_name,
            pin,
        )

    # =========================================================================
    # Live 1C Ostatka Comparison (10-Second Circular Sync Spinner)
    # =========================================================================
    def _load_saved_branch_ostatka(self, branch: str) -> None:
        def _ok(res) -> None:
            if self._current_branch != branch:
                return
            ost_map, meta = res
            self._ostatka_map = ost_map or {}
            self._ostatka_meta = meta
            if self._ostatka_map and meta:
                fname = meta.get("filename") or "ostatka.xlsx"
                dt = meta.get("loaded_at") or ""
                self.lbl_ost_status.setText(
                    f"✅ Остатки 1C ({branch}): {len(self._ostatka_map):,} поз. • {fname} ({dt})".replace(",", " ")
                )
                self.btn_run_sverka.setEnabled(True)
            else:
                self.lbl_ost_status.setText(f"Остатки 1C для {branch} не загружены")
                self.btn_run_sverka.setEnabled(False)

        self._start_worker(control_engine.load_branch_ostatka, _ok, lambda _e: None, branch)

    def _on_load_ostatka(self) -> None:
        if not self._current_branch:
            return
        br = self._current_branch
        path_str, _ = QFileDialog.getOpenFileName(
            self, f"Выберите ostatka.xlsx для филиала {br}", "", "Excel (*.xlsx)"
        )
        if not path_str:
            return
        self.btn_load_ost.setEnabled(False)
        self.btn_run_sverka.setEnabled(False)
        self.lbl_ost_status.setText(f"Загрузка ostatka.xlsx для {br}...")

        def _ok(res) -> None:
            self.btn_load_ost.setEnabled(True)
            if self._current_branch != br:
                return
            ost_map, meta = res
            self._ostatka_map = ost_map
            self._ostatka_meta = meta
            fname = meta.get("filename") or Path(path_str).name
            dt = meta.get("loaded_at") or ""
            self.lbl_ost_status.setText(
                f"✅ Остатки 1C ({br}): {len(ost_map):,} поз. • {fname} ({dt})".replace(",", " ")
            )
            self.btn_run_sverka.setEnabled(True)
            self.inp_lookup.setFocus()

        def _err(e: str) -> None:
            self.btn_load_ost.setEnabled(True)
            self.lbl_ost_status.setText(f"Ошибка файла: {e}")

        self._start_worker(control_engine.save_branch_ostatka, _ok, _err, br, Path(path_str))

    def _on_download_branch_excel(self) -> None:
        if not self._current_branch:
            return
        br = self._current_branch
        self.btn_download_excel.setEnabled(False)
        self.btn_download_excel.setText("" if self._sidebar_collapsed else "  Формирование...")

        def _ok(res) -> None:
            self.btn_download_excel.setEnabled(True)
            self.btn_download_excel.setText("" if self._sidebar_collapsed else "  Скачать Excel")
            xlsx_bytes, fname, stats = res
            save_path, _ = QFileDialog.getSaveFileName(
                self, f"Сохранить сводный файл ({br})", fname, "Excel (*.xlsx)"
            )
            if not save_path:
                return
            try:
                Path(save_path).write_bytes(xlsx_bytes)
                tot = fmt_qty(stats.get("total_qty", 0))
                sess_cnt = stats.get("sessions_count", stats.get("sessions", "—"))
                unk = stats.get("unknown_rows", 0)
                QMessageBox.information(
                    self,
                    "Файл сохранён",
                    f"✅ Сводный файл филиала {br} сохранён:\n{save_path}\n\n"
                    f"• Сеансов: {sess_cnt}\n• Всего подсчитано: {tot} шт.\n• Неизвестных строк: {unk}",
                )
            except Exception as exc:
                QMessageBox.critical(self, "Ошибка сохранения", str(exc))

        def _err(e: str) -> None:
            self.btn_download_excel.setEnabled(True)
            self.btn_download_excel.setText("" if self._sidebar_collapsed else "  Скачать Excel")
            QMessageBox.warning(self, "Не удалось скачать файл", str(e))

        self._start_worker(control_engine.download_branch_excel, _ok, _err, br)

    def _on_run_full_sverka(self) -> None:
        if not self._current_branch:
            return
        br = self._current_branch
        ost_bytes = control_engine.get_branch_ostatka_bytes(br)
        if not ost_bytes:
            QMessageBox.warning(self, "Нет остатков", f"Сначала загрузите ostatka.xlsx для филиала {br}.")
            return
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setText("⏳ Формирование сверки...")

        def _ok(res) -> None:
            self.btn_run_sverka.setEnabled(True)
            self.btn_run_sverka.setText("📊 Сделать сверку (Excel)")
            xlsx_bytes, fname, stats = res
            save_path, _ = QFileDialog.getSaveFileName(
                self, f"Сохранить сверку 1С ({br})", fname, "Excel (*.xlsx)"
            )
            if not save_path:
                return
            try:
                Path(save_path).write_bytes(xlsx_bytes)
                matched = stats.get("matched", stats.get("ok_count", "—"))
                short = stats.get("shortage_count", stats.get("shortages", "—"))
                surp = stats.get("surplus_count", stats.get("surpluses", "—"))
                QMessageBox.information(
                    self,
                    "Сверка готова",
                    f"✅ Файл сверки 1С для филиала {br} сохранён:\n{save_path}\n\n"
                    f"• Совпало: {matched}\n• Недостачи: {short}\n• Излишки: {surp}",
                )
            except Exception as exc:
                QMessageBox.critical(self, "Ошибка сохранения", str(exc))

        def _err(e: str) -> None:
            self.btn_run_sverka.setEnabled(True)
            self.btn_run_sverka.setText("📊 Сделать сверку (Excel)")
            QMessageBox.warning(self, "Ошибка сверки", str(e))

        self._start_worker(control_engine.run_branch_reconcile, _ok, _err, br, ost_bytes)

    def _on_start_live_lookup(self) -> None:
        raw = control_engine.normalize_code(self.inp_lookup.text())
        if not raw or not self._current_branch:
            return
        self._pending_lookup_query = raw
        self._lookup_timer.stop()
        self.btn_check_item.setEnabled(False)
        self.btn_check_item.setText("⏳ Поиск...")
        self.lbl_lookup_live.setText("Загрузка...")
        br = self._current_branch

        def _ok(res: dict) -> None:
            self.btn_check_item.setEnabled(True)
            self.btn_check_item.setText("🔍 Проверить в эфире")
            if self._current_branch != br or self._pending_lookup_query != raw:
                return
            self._render_lookup_result(res)
            self.lbl_lookup_live.setText(f"🟢 Живой эфир • {time.strftime('%H:%M:%S')}")
            self.btn_lookup_done.setEnabled(True)
            self._lookup_timer.start()

        def _err(e: str) -> None:
            self.btn_check_item.setEnabled(True)
            self.btn_check_item.setText("🔍 Проверить в эфире")
            self.lbl_lookup_live.setText("")
            QMessageBox.warning(self, "Ошибка сверки", str(e))

        self._start_worker(
            control_engine.fetch_live_lookup,
            _ok,
            _err,
            br,
            raw,
        )

    def _refresh_active_lookup(self) -> None:
        if (
            not self._pending_lookup_query
            or not self._current_branch
            or self._lookup_refresh_in_progress
        ):
            return
        br = self._current_branch
        q = self._pending_lookup_query
        self._lookup_refresh_in_progress = True

        def _ok(res: dict) -> None:
            self._lookup_refresh_in_progress = False
            if self._current_branch != br or self._pending_lookup_query != q:
                return
            self._render_lookup_result(res)
            self.lbl_lookup_live.setText(f"🟢 Живой эфир • {time.strftime('%H:%M:%S')}")

        def _err(_e: str) -> None:
            self._lookup_refresh_in_progress = False

        self._start_worker(control_engine.fetch_live_lookup, _ok, _err, br, q)

    def _on_lookup_done(self, _checked: bool = False, focus_input: bool = True) -> None:
        self._lookup_timer.stop()
        self._lookup_refresh_in_progress = False
        self._pending_lookup_query = ""
        self.inp_lookup.clear()
        self.tbl_lookup.setRowCount(0)
        self.val_cmp_baza.setText("0")
        self.val_cmp_cnt.setText("0")
        self.val_cmp_diff.setText("0")
        self.val_cmp_diff.setStyleSheet("font-size: 18pt; font-weight: 800;")
        self.lbl_lookup_live.setText("")
        br = self._current_branch
        self.lbl_res_product.setText(
            f"Филиал {br}: введите штрихкод или артикул для живой сверки"
            if br
            else "Введите штрихкод или артикул для живой сверки с остатками 1C"
        )
        self.btn_lookup_done.setEnabled(False)
        if focus_input:
            self.inp_lookup.setFocus()

    def _render_lookup_result(self, res: dict) -> None:
        q = res.get("query") or self._pending_lookup_query
        bc = res.get("barcode") or ""
        art = res.get("article") or ""
        name = res.get("product_name") or ""

        # Обогащаем из мастер-каталога или ostatka.xlsx
        cat_rec = self._catalog_by_bc.get(bc) or self._catalog_by_bc.get(q) or self._catalog_by_art.get(q.lower())
        if cat_rec:
            bc = bc or cat_rec["barcode"]
            art = art or cat_rec["article"]
            name = name or cat_rec["name"]

        ost_rec = self._ostatka_map.get(bc) or self._ostatka_map.get(q)
        if not ost_rec and art:
            for rec in self._ostatka_map.values():
                if rec.get("article", "").lower() == art.lower():
                    ost_rec = rec
                    break
        baza_qty = float(ost_rec["qty"]) if ost_rec else 0.0
        if ost_rec and not name:
            name = ost_rec.get("name") or ""

        counted = float(res.get("total_counted") or 0.0)
        diff = counted - baza_qty

        title_parts = [name or "Товар не найден в каталоге"]
        if bc:
            title_parts.append(f"Штрихкод: {bc}")
        if art:
            title_parts.append(f"Артикул: {art}")
        self.lbl_res_product.setText("  •  ".join(title_parts))

        self.val_cmp_baza.setText(fmt_qty(baza_qty) if self._ostatka_map else "Не загруж.")
        self.val_cmp_cnt.setText(fmt_qty(counted))
        sign = "+" if diff > 0 else ""
        self.val_cmp_diff.setText(f"{sign}{fmt_qty(diff)}" if self._ostatka_map else "—")
        if not self._ostatka_map:
            self.val_cmp_diff.setStyleSheet("font-size: 18pt; font-weight: 800; color: #64748B;")
        elif abs(diff) < 1e-6:
            self.val_cmp_diff.setStyleSheet("font-size: 18pt; font-weight: 800; color: #15803D;")
        elif diff < 0:
            self.val_cmp_diff.setStyleSheet("font-size: 18pt; font-weight: 800; color: #DC2626;")
        else:
            self.val_cmp_diff.setStyleSheet("font-size: 18pt; font-weight: 800; color: #1D4ED8;")

        rows = res.get("rows") or []
        self.tbl_lookup.setRowCount(len(rows))
        for r, it in enumerate(rows):
            vals = [
                str(it.get("location") or "—"),
                str(it.get("employee") or "—"),
                str(it.get("department") or "—"),
                fmt_qty(it.get("qty", 0)),
                "✅ В боте" if it.get("is_uploaded") else "🟢 Живой эфир",
            ]
            for c, v in enumerate(vals):
                cell = QTableWidgetItem(v)
                if c == 3:
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    f = cell.font()
                    f.setBold(True)
                    cell.setFont(f)
                self.tbl_lookup.setItem(r, c, cell)
            self.tbl_lookup.setRowHeight(r, 34)

    # =========================================================================
    # Theme, About Dialog & Single Instance Activation
    # =========================================================================
    def _toggle_dark_mode(self) -> None:
        self._dark_mode = not self._dark_mode
        prefs = control_engine.load_prefs()
        prefs["dark_mode"] = self._dark_mode
        control_engine.save_prefs(prefs)
        self._apply_theme(self._dark_mode)

    def _apply_theme(self, dark: bool) -> None:
        app = QApplication.instance()
        if app is not None:
            apply_fusion_palette(app, dark)
            app.setStyleSheet(DARK_QSS if dark else LIGHT_QSS)
        self._refresh_sidebar_icons()

    def _show_about_dialog(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("О программе — InverScan Control")
        dlg.setFixedWidth(400)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(24, 22, 24, 20)
        lay.setSpacing(12)

        lbl_t = QLabel(f"InverScan Control  v{APP_VERSION}")
        lbl_t.setStyleSheet("font-size: 13pt; font-weight: 800; color: #DC2626;")
        lbl_s = QLabel("Панель управления филиалом и живого контроля инвентаризации")
        lbl_s.setWordWrap(True)
        lbl_a = QLabel("Автор: Джураев Сардор  •  © 2026")
        lbl_a.setStyleSheet("font-size: 8pt; color: #64748B;")

        btn_ok = QPushButton("Закрыть")
        btn_ok.setObjectName("DangerPrimary")
        btn_ok.clicked.connect(dlg.accept)

        lay.addWidget(lbl_t)
        lay.addWidget(lbl_s)
        lay.addSpacing(4)
        lay.addWidget(lbl_a)
        lay.addWidget(btn_ok, alignment=Qt.AlignmentFlag.AlignRight)
        dlg.exec()

    def activate_from_second_instance(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.showMaximized()
        self.raise_()
        self.activateWindow()


def main() -> None:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("InverScan Control")
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")

    probe = QLocalSocket()
    probe.connectToServer(SINGLE_INSTANCE_KEY)
    if probe.waitForConnected(250):
        probe.write(b"ACTIVATE")
        probe.flush()
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        sys.exit(0)

    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    ipc = QLocalServer()
    ipc.listen(SINGLE_INSTANCE_KEY)

    def _release_ipc() -> None:
        try:
            ipc.close()
            QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        except Exception:
            pass

    win = InverScanControlWindow(on_release_single_instance=_release_ipc)

    def _on_second() -> None:
        while ipc.hasPendingConnections():
            c = ipc.nextPendingConnection()
            if c:
                c.waitForReadyRead(100)
                c.readAll()
                c.close()
                c.deleteLater()
        win.activate_from_second_instance()

    ipc.newConnection.connect(_on_second)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
