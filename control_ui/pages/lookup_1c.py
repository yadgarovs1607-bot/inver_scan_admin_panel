"""Вкладка «Сверка 1С»: авто-выгрузка терминалов, встроенная таблица сверки (как в Excel),
миниатюрные нижние вкладки листов и детализация штрихкода по локациям/сотрудникам (2× клик)."""

from __future__ import annotations

import io
import math
import time
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import openpyxl
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import fmt_qty


class _OneCSpinnerWidget(QWidget):
    """Классический жёлтый сегментный спиннер в стиле 1С («Отчет формируется...»)."""

    def __init__(self, parent: Optional[QWidget] = None, size: int = 34) -> None:
        super().__init__(parent)
        self.setFixedSize(size, size)
        self._step = 0
        self._timer = QTimer(self)
        self._timer.setInterval(95)
        self._timer.timeout.connect(self._advance)

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        self._timer.stop()

    def _advance(self) -> None:
        self._step = (self._step + 1) % 10
        self.update()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = self.width() / 2.0
        cy = self.height() / 2.0
        r_outer = min(cx, cy) - 2.0
        r_inner = r_outer * 0.52
        segments = 10
        for i in range(segments):
            dist = (self._step - i) % segments
            if dist == 0:
                color = QColor("#FACC15")  # Ярко-жёлтый активный сегмент
            elif dist == 1:
                color = QColor("#FDE047")
            elif dist == 2:
                color = QColor("#FEF08A")
            else:
                color = QColor("#FEF9C3")
            angle = (i * 360.0 / segments) * math.pi / 180.0
            x1 = cx + r_inner * math.cos(angle)
            y1 = cy + r_inner * math.sin(angle)
            x2 = cx + r_outer * math.cos(angle)
            y2 = cy + r_outer * math.sin(angle)
            pen = QPen(color, 4.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
            p.setPen(pen)
            p.drawLine(int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2)))


class _ReportLoadingOverlay(QFrame):
    """Плавающая карточка поверх таблицы в стиле 1С: спиннер + «Отчет формируется...»."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("OneCLoadingCard")
        self.setStyleSheet(
            "QFrame#OneCLoadingCard {"
            "  background: #FFFFFF;"
            "  border: 1px solid #CBD5E1;"
            "  border-radius: 4px;"
            "}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(14)
        shadow.setOffset(0, 3)
        shadow.setColor(QColor(15, 23, 42, 55))
        self.setGraphicsEffect(shadow)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(18, 12, 22, 12)
        lay.setSpacing(14)

        self.spinner = _OneCSpinnerWidget(self, size=34)
        self.lbl_text = QLabel("Отчет формируется...")
        self.lbl_text.setStyleSheet(
            "color: #1E293B; font-size: 10.5pt; font-weight: 600; background: transparent; border: none;"
        )
        lay.addWidget(self.spinner)
        lay.addWidget(self.lbl_text)
        self.setFixedHeight(58)
        self.setMinimumWidth(260)
        self.hide()

    def show_message(self, text: str = "Отчет формируется...") -> None:
        self.lbl_text.setText(text)
        self.adjustSize()
        self.reposition()
        self.spinner.start()
        self.show()
        self.raise_()

    def hide_overlay(self) -> None:
        self.spinner.stop()
        self.hide()

    def reposition(self) -> None:
        p = self.parentWidget()
        if not p:
            return
        w = max(260, self.sizeHint().width())
        h = self.height()
        x = max(16, (p.width() - w) // 2)
        y = max(16, min(90, (p.height() - h) // 3))
        self.setGeometry(x, y, w, h)


class _OverlayHostWidget(QFrame):
    """Контейнер таблицы, который автоматически центрирует _ReportLoadingOverlay при resize."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.overlay: Optional[_ReportLoadingOverlay] = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.overlay and self.overlay.isVisible():
            self.overlay.reposition()


def _parse_sverka_xlsx_rows(xlsx_bytes: bytes) -> Tuple[List[tuple], List[tuple]]:
    """Читает оба листа (Tafovut и Faqat_Farqlar) из готового Excel-файла сверки."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes), read_only=True, data_only=False)
    try:
        sheets = wb.sheetnames
        rows_all: List[tuple] = []
        rows_diff: List[tuple] = []

        def _read_sheet(ws) -> List[tuple]:
            out: List[tuple] = []
            for idx, r in enumerate(ws.iter_rows(values_only=True)):
                if idx == 0:
                    continue
                if not r or len(r) < 4:
                    continue
                bc = str(r[0] or "").strip()
                if not bc:
                    continue
                try:
                    b_qty = float(r[1] or 0.0)
                except Exception:
                    b_qty = 0.0
                try:
                    s_qty = float(r[2] or 0.0)
                except Exception:
                    s_qty = 0.0
                diff = round(s_qty - b_qty, 4)
                name = str(r[4] or "").strip() if len(r) > 4 else ""
                out.append((bc, b_qty, s_qty, diff, name))
            return out

        if sheets:
            rows_all = _read_sheet(wb[sheets[0]])
        if len(sheets) >= 2:
            rows_diff = _read_sheet(wb[sheets[1]])
        else:
            rows_diff = [r for r in rows_all if abs(r[3]) >= 1e-9]
        return rows_all, rows_diff
    finally:
        wb.close()


class Lookup1CMixin:
    def _build_lookup_tab(self) -> QWidget:
        # Внутреннее состояние сверки
        self._sverka_rows_all: List[tuple] = []
        self._sverka_rows_diff: List[tuple] = []
        self._sverka_xlsx_bytes: Optional[bytes] = None
        self._sverka_filename: str = ""
        self._sverka_stats: dict = {}
        self._sverka_in_progress: bool = False
        self._sverka_poll_started: float = 0.0
        self._sverka_detail_bc: str = ""
        self._sverka_active_sheet: int = 0  # 0=Все позиции, 1=Только разницы, 2=Детали

        self._sverka_sync_timer = QTimer(self)
        self._sverka_sync_timer.setInterval(1200)
        self._sverka_sync_timer.timeout.connect(self._poll_silent_upload_before_sverka)

        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(12, 10, 12, 12)
        lay.setSpacing(8)

        # 1. Шапка: Загрузка ostatka.xlsx + кнопка «Сделать сверку»
        ost_card = QFrame()
        ost_card.setObjectName("Card")
        ost_row = QHBoxLayout(ost_card)
        ost_row.setContentsMargins(12, 9, 12, 9)
        ost_row.setSpacing(10)

        self.btn_load_ost = QPushButton("📂 Загрузить ostatka.xlsx")
        self.btn_load_ost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ost.clicked.connect(self._on_load_ostatka)

        self.lbl_ost_status = QLabel("Остатки 1C не загружены")
        self.lbl_ost_status.setStyleSheet("color: #64748B; font-size: 9pt; font-weight: 600;")

        self.btn_run_sverka = QPushButton("📊 Сделать сверку")
        self.btn_run_sverka.setObjectName("DangerPrimary")
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_sverka.setToolTip(
            "Автоматически выгрузить незавершённые терминалы в бот и построить таблицу сверки с 1С"
        )
        self.btn_run_sverka.clicked.connect(self._on_run_full_sverka)

        ost_row.addWidget(self.btn_load_ost)
        ost_row.addWidget(self.lbl_ost_status, 1)
        ost_row.addWidget(self.btn_run_sverka)
        lay.addWidget(ost_card)

        # 2. Зелёная лента успеха (выгрузка всех терминалов в бот)
        self.sverka_banner = QFrame()
        self.sverka_banner.setStyleSheet(
            "QFrame { background: #DCFCE7; border: 1px solid #86EFAC; border-radius: 3px; }"
        )
        self.sverka_banner.setVisible(False)
        b_lay = QHBoxLayout(self.sverka_banner)
        b_lay.setContentsMargins(12, 6, 10, 6)
        b_lay.setSpacing(8)
        self.lbl_sverka_banner = QLabel("")
        self.lbl_sverka_banner.setStyleSheet(
            "color: #166534; font-size: 9pt; font-weight: 700; border: none; background: transparent;"
        )
        btn_close_banner = QPushButton("✕")
        btn_close_banner.setFixedSize(20, 20)
        btn_close_banner.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close_banner.setStyleSheet(
            "QPushButton { background: transparent; color: #166534; border: none; font-weight: 800; padding: 0; min-height: 0; }"
            "QPushButton:hover { color: #14532D; }"
        )
        btn_close_banner.clicked.connect(lambda: self.sverka_banner.setVisible(False))
        b_lay.addWidget(self.lbl_sverka_banner, 1)
        b_lay.addWidget(btn_close_banner)
        lay.addWidget(self.sverka_banner)

        # 3. Основной контейнер отчёта (Тулбар + Таблицы + Нижние мини-листы как в Excel)
        self.sverka_host = _OverlayHostWidget()
        self.sverka_host.setObjectName("TableCard")
        host_lay = QVBoxLayout(self.sverka_host)
        host_lay.setContentsMargins(1, 1, 1, 1)
        host_lay.setSpacing(0)

        # 3.1 Верхняя панель над таблицей: Поиск + Сводка + Кнопка «Экспорт в Excel»
        tb_bar = QFrame()
        tb_bar.setStyleSheet(
            "QFrame { background: #F8FAFC; border-bottom: 1px solid #E2E8F0; }"
        )
        tb_lay = QHBoxLayout(tb_bar)
        tb_lay.setContentsMargins(10, 6, 10, 6)
        tb_lay.setSpacing(8)

        self.inp_sverka_filter = QLineEdit()
        self.inp_sverka_filter.setFixedHeight(28)
        self.inp_sverka_filter.setMaximumWidth(320)
        self.inp_sverka_filter.setPlaceholderText("🔍 Фильтр по штрихкоду или наименованию...")
        self.inp_sverka_filter.textChanged.connect(self._render_sverka_tables)

        self.lbl_sverka_stats = QLabel("Нажмите «Сделать сверку», чтобы построить отчёт по филиалу")
        self.lbl_sverka_stats.setStyleSheet(
            "color: #475569; font-size: 8.5pt; font-weight: 600; border: none; background: transparent;"
        )

        self.btn_export_sverka_xlsx = QPushButton("📥 Экспорт в Excel")
        self.btn_export_sverka_xlsx.setObjectName("ExcelGreen")
        self.btn_export_sverka_xlsx.setFixedHeight(28)
        self.btn_export_sverka_xlsx.setEnabled(False)
        self.btn_export_sverka_xlsx.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_export_sverka_xlsx.setToolTip("Сохранить готовую сверку в файл Excel (.xlsx)")
        self.btn_export_sverka_xlsx.clicked.connect(self._on_export_sverka_excel)

        tb_lay.addWidget(self.inp_sverka_filter)
        tb_lay.addWidget(self.lbl_sverka_stats, 1)
        tb_lay.addWidget(self.btn_export_sverka_xlsx)
        host_lay.addWidget(tb_bar)

        # 3.2 Стек из 3 листов: [0] Все позиции, [1] Только разницы, [2] Детали штрихкода
        self.sverka_stack = QStackedWidget()

        self.tbl_sverka_all = self._create_sverka_table()
        self.tbl_sverka_diff = self._create_sverka_table()

        # Лист 3: Детализация выбранного штрихкода (кто и на каких локациях считал)
        detail_page = QWidget()
        det_lay = QVBoxLayout(detail_page)
        det_lay.setContentsMargins(10, 8, 10, 8)
        det_lay.setSpacing(8)

        det_hdr = QHBoxLayout()
        det_hdr.setSpacing(8)
        self.lbl_detail_title = QLabel("Выберите штрихкод двойным кликом в таблице сверки")
        self.lbl_detail_title.setStyleSheet("font-size: 10pt; font-weight: 700;")
        self.lbl_detail_metrics = QLabel("")
        self.lbl_detail_metrics.setStyleSheet("font-size: 9pt; font-weight: 700; color: #475569;")
        self.btn_detail_refresh = QPushButton("↻ Обновить")
        self.btn_detail_refresh.setFixedHeight(26)
        self.btn_detail_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_detail_refresh.clicked.connect(self._refresh_active_lookup)
        det_hdr.addWidget(self.lbl_detail_title, 1)
        det_hdr.addWidget(self.lbl_detail_metrics)
        det_hdr.addWidget(self.btn_detail_refresh)
        det_lay.addLayout(det_hdr)

        self.tbl_detail_locs = QTableWidget(0, 5)
        self.tbl_detail_locs.setHorizontalHeaderLabels(
            ["Локация", "Сотрудник", "Отдел", "Кол-во", "Статус сеанса"]
        )
        self.tbl_detail_locs.setAlternatingRowColors(True)
        self.tbl_detail_locs.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tbl_detail_locs.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tbl_detail_locs.verticalHeader().setVisible(False)
        self.tbl_detail_locs.verticalHeader().setDefaultSectionSize(28)
        dh = self.tbl_detail_locs.horizontalHeader()
        dh.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        dh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        dh.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        det_lay.addWidget(self.tbl_detail_locs, 1)

        self.sverka_stack.addWidget(self.tbl_sverka_all)
        self.sverka_stack.addWidget(self.tbl_sverka_diff)
        self.sverka_stack.addWidget(detail_page)
        host_lay.addWidget(self.sverka_stack, 1)

        # 3.3 Нижняя миниатюрная панель листов (в стиле Excel footer sheet tabs)
        sheet_bar = QFrame()
        sheet_bar.setFixedHeight(28)
        sheet_bar.setStyleSheet(
            "QFrame { background: #E5E7EB; border-top: 1px solid #CBD5E1; }"
        )
        sh_lay = QHBoxLayout(sheet_bar)
        sh_lay.setContentsMargins(6, 0, 8, 0)
        sh_lay.setSpacing(2)

        self.btn_sheet_all = QPushButton("Все позиции")
        self.btn_sheet_diff = QPushButton("Только разницы")
        self.btn_sheet_detail = QPushButton("Детали")
        self.btn_sheet_detail.setVisible(False)

        for idx, b in enumerate((self.btn_sheet_all, self.btn_sheet_diff, self.btn_sheet_detail)):
            b.setCheckable(True)
            b.setFixedHeight(26)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _=False, i=idx: self._switch_sverka_sheet(i))
            sh_lay.addWidget(b)

        self.lbl_sheet_hint = QLabel("💡 Двойной клик по штрихкоду — кто и где считал")
        self.lbl_sheet_hint.setStyleSheet(
            "color: #64748B; font-size: 8pt; font-weight: 500; border: none; background: transparent;"
        )
        sh_lay.addStretch(1)
        sh_lay.addWidget(self.lbl_sheet_hint)
        host_lay.addWidget(sheet_bar)

        # Плавающий 1С-индикатор «Отчет формируется...»
        self._sverka_overlay = _ReportLoadingOverlay(self.sverka_host)
        self.sverka_host.overlay = self._sverka_overlay

        lay.addWidget(self.sverka_host, 1)
        self._switch_sverka_sheet(0)
        return w

    def _create_sverka_table(self) -> QTableWidget:
        tbl = QTableWidget(0, 5)
        tbl.setHorizontalHeaderLabels(["Штрихкод", "База", "Подсчёт", "Разница", "Наименование"])
        tbl.setAlternatingRowColors(True)
        tbl.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        tbl.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        tbl.verticalHeader().setVisible(False)
        tbl.verticalHeader().setDefaultSectionSize(26)
        h = tbl.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.Stretch)
        tbl.setColumnWidth(0, 145)
        tbl.setColumnWidth(1, 88)
        tbl.setColumnWidth(2, 88)
        tbl.setColumnWidth(3, 94)
        tbl.cellDoubleClicked.connect(lambda r, c, t=tbl: self._on_sverka_row_double_clicked(t, r))
        return tbl

    def _apply_sheet_tab_styles(self) -> None:
        active_css = (
            "QPushButton { background: #FFFFFF; color: #107C41; border: 1px solid #CBD5E1; "
            "border-top: none; border-bottom: 2px solid #107C41; border-radius: 0px; "
            "padding: 2px 12px; font-size: 8.5pt; font-weight: 700; min-height: 0; }"
        )
        idle_css = (
            "QPushButton { background: #E5E7EB; color: #475569; border: 1px solid transparent; "
            "border-radius: 0px; padding: 2px 12px; font-size: 8.5pt; font-weight: 600; min-height: 0; }"
            "QPushButton:hover { background: #F1F5F9; color: #0F172A; }"
        )
        for idx, b in enumerate((self.btn_sheet_all, self.btn_sheet_diff, self.btn_sheet_detail)):
            is_act = (idx == self._sverka_active_sheet)
            b.setChecked(is_act)
            b.setStyleSheet(active_css if is_act else idle_css)

    def _switch_sverka_sheet(self, idx: int) -> None:
        self._sverka_active_sheet = idx
        self.sverka_stack.setCurrentIndex(idx)
        self._apply_sheet_tab_styles()

    # =========================================================================
    # Загрузка ostatka.xlsx для текущего филиала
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

        def _err(e: str) -> None:
            self.btn_load_ost.setEnabled(True)
            self.lbl_ost_status.setText(f"Ошибка файла: {e}")

        self._start_worker(control_engine.save_branch_ostatka, _ok, _err, br, Path(path_str))

    # =========================================================================
    # Шаг 1–3: Тихая выгрузка всех незавершённых ПК -> Автоматическая сверка в таблицу
    # =========================================================================
    def _on_run_full_sverka(self) -> None:
        if not self._current_branch or self._sverka_in_progress:
            return
        br = self._current_branch
        ost_bytes = control_engine.get_branch_ostatka_bytes(br)
        if not ost_bytes:
            QMessageBox.warning(self, "Нет остатков", f"Сначала загрузите ostatka.xlsx для филиала {br}.")
            return

        self._sverka_in_progress = True
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setText("⏳ Сверка...")
        self.btn_export_sverka_xlsx.setEnabled(False)
        self.sverka_banner.setVisible(False)

        # Проверяем, есть ли невыгруженные сеансы в текущем филиале
        sessions = getattr(self, "_last_sessions", []) or []
        need_silent_upload = any(not bool(s.get("is_uploaded")) for s in sessions)

        if need_silent_upload:
            self._sverka_overlay.show_message("Отправка данных терминалов в бот...")
            self._sverka_poll_started = time.time()

            def _force_ok(res: dict) -> None:
                if self._current_branch != br:
                    self._abort_sverka_ui()
                    return
                pending_online = int(res.get("pending_online") or 0)
                if pending_online <= 0:
                    self._show_sverka_sync_banner("✅ Все файлы терминалов отправлены в бот")
                    self._execute_reconcile_table(br, ost_bytes)
                else:
                    self._sverka_sync_timer.start()

            def _force_err(_e: str) -> None:
                # Даже если force_upload не ответил, продолжаем живую сверку по live_scan_items
                self._execute_reconcile_table(br, ost_bytes)

            self._start_worker(
                control_engine.send_session_action,
                _force_ok,
                _force_err,
                "force_upload_all",
                "",
                br,
            )
        else:
            self._execute_reconcile_table(br, ost_bytes)

    def _poll_silent_upload_before_sverka(self) -> None:
        if not self._sverka_in_progress or not self._current_branch:
            self._sverka_sync_timer.stop()
            return
        br = self._current_branch

        def _ok(data: dict) -> None:
            if not self._sverka_in_progress or self._current_branch != br:
                self._sverka_sync_timer.stop()
                return
            self._render_branch_status(data, skip_shelf_map=True)
            summary = data.get("summary") or {}
            tot = int(summary.get("total_sessions") or 0)
            up = int(summary.get("uploaded_count") or 0)
            elapsed = time.time() - self._sverka_poll_started
            if (tot > 0 and up >= tot) or elapsed >= 12.0:
                self._sverka_sync_timer.stop()
                self._show_sverka_sync_banner(
                    f"✅ Все файлы терминалов отправлены в бот ({up} из {max(tot, up)})"
                )
                ost_bytes = control_engine.get_branch_ostatka_bytes(br)
                if ost_bytes:
                    self._execute_reconcile_table(br, ost_bytes)
                else:
                    self._abort_sverka_ui()

        self._start_worker(control_engine.fetch_branch_status, _ok, lambda _e: None, br)

    def _show_sverka_sync_banner(self, text: str) -> None:
        self.lbl_sverka_banner.setText(text)
        self.sverka_banner.setVisible(True)

    def _execute_reconcile_table(self, br: str, ost_bytes: bytes) -> None:
        self._sverka_overlay.show_message("Отчет формируется...")

        def _work():
            xlsx_bytes, fname, stats = control_engine.run_branch_reconcile(br, ost_bytes)
            rows_all, rows_diff = _parse_sverka_xlsx_rows(xlsx_bytes)
            return xlsx_bytes, fname, stats, rows_all, rows_diff

        def _ok(res) -> None:
            self._sverka_in_progress = False
            self._sverka_overlay.hide_overlay()
            self.btn_run_sverka.setEnabled(True)
            self.btn_run_sverka.setText("📊 Сделать сверку")
            if self._current_branch != br:
                return
            xlsx_bytes, fname, stats, rows_all, rows_diff = res
            self._sverka_xlsx_bytes = xlsx_bytes
            self._sverka_filename = fname
            self._sverka_stats = stats or {}
            self._sverka_rows_all = rows_all
            self._sverka_rows_diff = rows_diff
            self.btn_export_sverka_xlsx.setEnabled(True)

            matched = stats.get("matched", stats.get("match_cnt", 0))
            short = stats.get("shortage_count", stats.get("short_cnt", 0))
            surp = stats.get("surplus_count", stats.get("surplus_cnt", 0))
            self.lbl_sverka_stats.setText(
                f"Всего: {len(rows_all):,}  •  ✅ Совпало: {matched}  •  "
                f"🔴 Недостач: {short}  •  🟢 Излишков: {surp}".replace(",", " ")
            )
            self.btn_sheet_all.setText(f"Все позиции ({len(rows_all)})")
            self.btn_sheet_diff.setText(f"Только разницы ({len(rows_diff)})")
            self._render_sverka_tables()
            self._switch_sverka_sheet(0)

        def _err(e: str) -> None:
            self._abort_sverka_ui()
            QMessageBox.warning(self, "Ошибка сверки", str(e))

        self._start_worker(_work, _ok, _err)

    def _abort_sverka_ui(self) -> None:
        self._sverka_sync_timer.stop()
        self._sverka_in_progress = False
        self._sverka_overlay.hide_overlay()
        self.btn_run_sverka.setEnabled(bool(self._ostatka_map))
        self.btn_run_sverka.setText("📊 Сделать сверку")

    # =========================================================================
    # Отрисовка таблиц (Все позиции + Только разницы)
    # =========================================================================
    def _render_sverka_tables(self) -> None:
        q = self.inp_sverka_filter.text().strip().lower()
        self._fill_sverka_table(self.tbl_sverka_all, self._sverka_rows_all, q)
        self._fill_sverka_table(self.tbl_sverka_diff, self._sverka_rows_diff, q)

    def _fill_sverka_table(self, tbl: QTableWidget, src_rows: List[tuple], query: str) -> None:
        if query:
            rows = [r for r in src_rows if query in r[0].lower() or query in r[4].lower()]
        else:
            rows = src_rows

        tbl.setUpdatesEnabled(False)
        try:
            tbl.setRowCount(len(rows))
            red_bg = QColor("#FEE2E2")
            red_fg = QColor("#B91C1C")
            grn_bg = QColor("#DCFCE7")
            grn_fg = QColor("#15803D")
            bold_font = QFont()
            bold_font.setBold(True)

            for r_i, (bc, b_qty, s_qty, diff, name) in enumerate(rows):
                c0 = QTableWidgetItem(bc)
                c1 = QTableWidgetItem(fmt_qty(b_qty))
                c2 = QTableWidgetItem(fmt_qty(s_qty))
                sign = "+" if diff > 0 else ""
                c3 = QTableWidgetItem(f"{sign}{fmt_qty(diff)}" if abs(diff) >= 1e-9 else "0")
                c4 = QTableWidgetItem(name)

                c1.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                c2.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                c3.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

                if diff < -1e-9:
                    c3.setBackground(red_bg)
                    c3.setForeground(red_fg)
                    c3.setFont(bold_font)
                elif diff > 1e-9:
                    c3.setBackground(grn_bg)
                    c3.setForeground(grn_fg)
                    c3.setFont(bold_font)

                tbl.setItem(r_i, 0, c0)
                tbl.setItem(r_i, 1, c1)
                tbl.setItem(r_i, 2, c2)
                tbl.setItem(r_i, 3, c3)
                tbl.setItem(r_i, 4, c4)
        finally:
            tbl.setUpdatesEnabled(True)

    # =========================================================================
    # Шаг 4: Кнопка «Экспорт в Excel»
    # =========================================================================
    def _on_export_sverka_excel(self) -> None:
        if not self._sverka_xlsx_bytes or not self._current_branch:
            return
        br = self._current_branch
        fname = self._sverka_filename or f"Sverka_{br}.xlsx"
        save_path, _ = QFileDialog.getSaveFileName(
            self, f"Сохранить сверку 1С ({br})", fname, "Excel (*.xlsx)"
        )
        if not save_path:
            return
        try:
            Path(save_path).write_bytes(self._sverka_xlsx_bytes)
            QMessageBox.information(
                self,
                "Файл сохранён",
                f"✅ Файл сверки 1С для филиала {br} сохранён:\n{save_path}",
            )
        except Exception as exc:
            QMessageBox.critical(self, "Ошибка сохранения", str(exc))

    # =========================================================================
    # Шаг 5: Двойной клик по штрихкоду -> 3-я вкладка «Детали: <штрихкод>»
    # =========================================================================
    def _on_sverka_row_double_clicked(self, tbl: QTableWidget, row: int) -> None:
        if not self._current_branch or row < 0 or row >= tbl.rowCount():
            return
        it_bc = tbl.item(row, 0)
        if not it_bc:
            return
        bc = it_bc.text().strip()
        if not bc:
            return
        baza_txt = tbl.item(row, 1).text() if tbl.item(row, 1) else "0"
        cnt_txt = tbl.item(row, 2).text() if tbl.item(row, 2) else "0"
        diff_txt = tbl.item(row, 3).text() if tbl.item(row, 3) else "0"
        name_txt = tbl.item(row, 4).text() if tbl.item(row, 4) else ""

        self._sverka_detail_bc = bc
        self._pending_lookup_query = bc
        self.btn_sheet_detail.setText(f"📍 {bc}")
        self.btn_sheet_detail.setVisible(True)
        self._switch_sverka_sheet(2)

        title = f"{name_txt}  •  Штрихкод: {bc}" if name_txt else f"Штрихкод: {bc}"
        self.lbl_detail_title.setText(title)
        self.lbl_detail_metrics.setText(
            f"База 1С: {baza_txt}   |   Подсчёт: {cnt_txt}   |   Разница: {diff_txt}"
        )
        self._load_barcode_locations(bc)

    def _load_barcode_locations(self, bc: str) -> None:
        if not self._current_branch or not bc:
            return
        br = self._current_branch
        self.btn_detail_refresh.setEnabled(False)
        self._sverka_overlay.show_message("Поиск локаций по штрихкоду...")

        def _ok(res: dict) -> None:
            self.btn_detail_refresh.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            if self._current_branch != br or self._sverka_detail_bc != bc:
                return
            rows = res.get("rows") or []
            self.tbl_detail_locs.setRowCount(len(rows))
            for r_i, it in enumerate(rows):
                vals = (
                    str(it.get("location") or "—"),
                    str(it.get("employee") or "—"),
                    str(it.get("department") or "—"),
                    fmt_qty(it.get("quantity", 0)),
                    str(it.get("status") or "—"),
                )
                for c_i, v in enumerate(vals):
                    cell = QTableWidgetItem(v)
                    if c_i in (0, 3, 4):
                        cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self.tbl_detail_locs.setItem(r_i, c_i, cell)
            if not rows:
                self.tbl_detail_locs.setRowCount(1)
                empty_it = QTableWidgetItem("Этот штрихкод ещё не сканировался в текущем филиале (0 шт.)")
                empty_it.setForeground(QColor("#64748B"))
                self.tbl_detail_locs.setItem(0, 1, empty_it)

        def _err(e: str) -> None:
            self.btn_detail_refresh.setEnabled(True)
            self._sverka_overlay.hide_overlay()
            QMessageBox.warning(self, "Ошибка поиска", str(e))

        self._start_worker(control_engine.fetch_live_lookup, _ok, _err, br, bc)

    def _refresh_active_lookup(self) -> None:
        """Обновляет 3-ю вкладку детализации, если она открыта."""
        if self._sverka_detail_bc and self._current_branch:
            self._load_barcode_locations(self._sverka_detail_bc)

    def _on_lookup_done(self, _checked: bool = False, focus_input: bool = False) -> None:
        """Сброс состояния вкладки при смене филиала (совместимость с main_window.py)."""
        if hasattr(self, "_sverka_sync_timer"):
            self._sverka_sync_timer.stop()
        if hasattr(self, "_sverka_overlay"):
            self._sverka_overlay.hide_overlay()
        self._sverka_in_progress = False
        self._pending_lookup_query = ""
        self._sverka_detail_bc = ""
        self._sverka_rows_all = []
        self._sverka_rows_diff = []
        self._sverka_xlsx_bytes = None
        self._sverka_filename = ""
        if hasattr(self, "sverka_banner"):
            self.sverka_banner.setVisible(False)
        if hasattr(self, "btn_export_sverka_xlsx"):
            self.btn_export_sverka_xlsx.setEnabled(False)
        if hasattr(self, "inp_sverka_filter"):
            self.inp_sverka_filter.clear()
        if hasattr(self, "tbl_sverka_all"):
            self.tbl_sverka_all.setRowCount(0)
        if hasattr(self, "tbl_sverka_diff"):
            self.tbl_sverka_diff.setRowCount(0)
        if hasattr(self, "tbl_detail_locs"):
            self.tbl_detail_locs.setRowCount(0)
        if hasattr(self, "btn_sheet_detail"):
            self.btn_sheet_detail.setVisible(False)
            self.btn_sheet_all.setText("Все позиции")
            self.btn_sheet_diff.setText("Только разницы")
            self._switch_sverka_sheet(0)
        if hasattr(self, "lbl_sverka_stats"):
            self.lbl_sverka_stats.setText("Нажмите «Сделать сверку», чтобы построить отчёт по филиалу")
