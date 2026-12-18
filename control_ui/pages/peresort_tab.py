"""Вкладка «Сверка и пересорт» (модуль сохранён для будущих релизов, скрыт в текущем UI)."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import fmt_money, fmt_qty
from ui_icons import make_icon, make_status_dot


class PeresortTabMixin:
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
        self.cmb_peresort_mode.addItem(make_icon("swap", "#64748B", 14), "Авто-Пересорт (пары + / −)", "peresort")
        self.cmb_peresort_mode.addItem(make_status_dot("#16A34A", 10), "Излишки (+) — Топ по ЛСП", "surplus")
        self.cmb_peresort_mode.addItem(make_status_dot("#DC2626", 10), "Недостачи (−) — Топ по ЛСП", "shortage")
        self.cmb_peresort_mode.addItem(make_icon("scale", "#64748B", 14), "Все расхождения — Топ по ЛСП", "all")
        self.cmb_peresort_mode.currentIndexChanged.connect(self._render_peresort_table)

        self.inp_peresort_search = QLineEdit()
        self.inp_peresort_search.setPlaceholderText("Фильтр по названию, штрихкоду, артикулу...")
        self.inp_peresort_search.textChanged.connect(self._render_peresort_table)

        self.btn_peresort_refresh = QPushButton(" Обновить")
        self.btn_peresort_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_peresort_refresh.clicked.connect(self._refresh_peresort_tab)

        self.btn_peresort_export = QPushButton(" Экспорт Excel")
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

    def _refresh_peresort_icons(self) -> None:
        dark = getattr(self, "_dark_mode", False)
        muted = "#9CA3AF" if dark else "#4B5563"
        if hasattr(self, "btn_peresort_refresh"):
            self.btn_peresort_refresh.setIcon(make_icon("refresh", muted, 14))
        if hasattr(self, "btn_peresort_export"):
            self.btn_peresort_export.setIcon(make_icon("download", "#FFFFFF", 14))

    def _refresh_peresort_tab(self) -> None:
        if not self._current_branch:
            return
        if not self._ostatka_map:
            self.lbl_peresort_summary.setText("Сначала загрузите файл остатков 1C (.xlsx) во вкладке «Живая сверка с 1C Остатками».")
            self.tbl_peresort.setRowCount(0)
            return
        self.btn_peresort_refresh.setEnabled(False)
        self.lbl_peresort_summary.setText("Загрузка живых сканов филиала и расчёт пересорта...")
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
                self.lbl_peresort_summary.setText(f"Ошибка расчёта: {exc}")

        def _err(e: str) -> None:
            self.btn_peresort_refresh.setEnabled(True)
            self.lbl_peresort_summary.setText(f"Ошибка загрузки: {e}")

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
            f"Излишки (+): {sm.get('surp_cnt',0)} поз. ({fmt_qty(sm.get('surp_qty',0))} шт / {fmt_money(sm.get('surp_lsp',0))})   •   "
            f"Недостачи (−): {sm.get('short_cnt',0)} поз. ({fmt_qty(sm.get('short_qty',0))} шт / {fmt_money(sm.get('short_lsp',0))})   •   "
            f"Авто-Пересорт: {sm.get('peresort_cnt',0)} пар ({fmt_qty(sm.get('peresort_qty',0))} шт / {fmt_money(sm.get('peresort_lsp',0))})"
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
