"""Вкладка «Живая сверка 1С»: загрузка ostatka.xlsx, живой поиск товара и полная сверка в Excel."""

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFileDialog,
    QFrame,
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
from control_ui.constants import fmt_qty


class Lookup1CMixin:
    def _build_lookup_tab(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 14, 14, 14)
        lay.setSpacing(12)

        # Unified Symmetric 2-Row Toolbar Card (identical margins, heights & right-edge button widths)
        tools_card = QFrame()
        tools_card.setObjectName("Card")
        tc_vlay = QVBoxLayout(tools_card)
        tc_vlay.setContentsMargins(12, 10, 12, 10)
        tc_vlay.setSpacing(10)

        # Row 1: Per-Branch Ostatka + Full 1C Sverka (Excel)
        ost_row = QHBoxLayout()
        ost_row.setContentsMargins(0, 0, 0, 0)
        ost_row.setSpacing(10)

        self.btn_load_ost = QPushButton("📂 Загрузить ostatka.xlsx")
        self.btn_load_ost.setFixedHeight(32)
        self.btn_load_ost.setFixedWidth(188)
        self.btn_load_ost.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_load_ost.clicked.connect(self._on_load_ostatka)

        self.lbl_ost_status = QLabel("Остатки 1C не загружены")
        self.lbl_ost_status.setStyleSheet("color: #64748B; font-size: 9pt; font-weight: 600;")

        self.btn_run_sverka = QPushButton("📊 Сделать сверку (Excel)")
        self.btn_run_sverka.setObjectName("DangerPrimary")
        self.btn_run_sverka.setFixedHeight(32)
        self.btn_run_sverka.setFixedWidth(205)
        self.btn_run_sverka.setEnabled(False)
        self.btn_run_sverka.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_run_sverka.setToolTip("Сформировать и скачать полный файл Сверки с 1С по текущему филиалу")
        self.btn_run_sverka.clicked.connect(self._on_run_full_sverka)

        ost_row.addWidget(self.btn_load_ost)
        ost_row.addWidget(self.lbl_ost_status, 1)
        ost_row.addWidget(self.btn_run_sverka)
        tc_vlay.addLayout(ost_row)

        div_lk = QFrame()
        div_lk.setObjectName("SidebarDivider")
        tc_vlay.addWidget(div_lk)

        # Row 2: Single Barcode / Article Live Lookup (10-sec sync)
        lookup_row = QHBoxLayout()
        lookup_row.setContentsMargins(0, 0, 0, 0)
        lookup_row.setSpacing(10)

        self.inp_lookup = QLineEdit()
        self.inp_lookup.setFixedHeight(32)
        self.inp_lookup.setPlaceholderText("Проверка одного товара в эфире: введите или сканируйте Штрихкод / Артикул...")
        self.inp_lookup.returnPressed.connect(self._on_start_live_lookup)

        self.btn_check_item = QPushButton("🔍 Проверить в эфире")
        self.btn_check_item.setObjectName("DangerPrimary")
        self.btn_check_item.setFixedHeight(32)
        self.btn_check_item.setFixedWidth(205)
        self.btn_check_item.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_check_item.clicked.connect(self._on_start_live_lookup)

        lookup_row.addWidget(self.inp_lookup, 1)
        lookup_row.addWidget(self.btn_check_item)
        tc_vlay.addLayout(lookup_row)

        lay.addWidget(tools_card)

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
