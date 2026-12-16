"""Диалоговые окна: PIN-код филиала, просмотр сеанса, просмотр стеллажа и «О программе»."""

from typing import List

from PySide6.QtCore import QRegularExpression, Qt, QTimer
from PySide6.QtGui import QColor, QRegularExpressionValidator
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from control_core import api_client as control_engine
from control_ui.constants import APP_VERSION, fmt_qty
from control_ui.workers import WorkerThread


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


class AboutDialog(QDialog):
    """Окно информации о программе InverScan Control."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setWindowTitle("О программе — InverScan Control")
        self.setFixedWidth(400)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)

        lbl_t = QLabel(f"InverScan Control  v{APP_VERSION}")
        lbl_t.setStyleSheet("font-size: 12.5pt; font-weight: 800; color: #B91C1C;")
        lbl_s = QLabel("Панель управления филиалом и живого контроля инвентаризации")
        lbl_s.setWordWrap(True)
        lbl_a = QLabel("Автор: Джураев Сардор  •  © 2026")
        lbl_a.setStyleSheet("font-size: 8pt; color: #6B7280;")

        btn_ok = QPushButton("Закрыть")
        btn_ok.setObjectName("DangerPrimary")
        btn_ok.clicked.connect(self.accept)

        lay.addWidget(lbl_t)
        lay.addWidget(lbl_s)
        lay.addSpacing(4)
        lay.addWidget(lbl_a)
        lay.addWidget(btn_ok, alignment=Qt.AlignmentFlag.AlignRight)
