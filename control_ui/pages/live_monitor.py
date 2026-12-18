"""Вкладка «Живой контроль»: KPI, таблица терминалов, ручное обновление, выгрузка и закрытие филиала."""

import time
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import fmt_ago, fmt_qty
from control_ui.dialogs import PinDialog, SessionItemsDialog
from ui_icons import make_icon, make_status_dot


class LiveMonitorMixin:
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

    def _make_kpi_card(self, label: str) -> tuple[QFrame, QLabel]:
        card = QFrame()
        card.setObjectName("KpiCard")
        l = QVBoxLayout(card)
        l.setContentsMargins(12, 8, 12, 8)
        l.setSpacing(2)
        lbl_t = QLabel(label)
        lbl_t.setObjectName("KpiTitle")
        lbl_v = QLabel("0")
        lbl_v.setObjectName("KpiValue")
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
        hdr.setStretchLastSection(False)
        for col_i in range(0, 9):
            hdr.setSectionResizeMode(col_i, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(9, QHeaderView.ResizeMode.Fixed)
        hdr.setMinimumSectionSize(38)
        self.tbl_sessions.setColumnWidth(9, 38)
        self.tbl_sessions.installEventFilter(self)
        tc_lay.addWidget(self.tbl_sessions, 1)
        lay.addWidget(tbl_card, 1)
        self._adjust_sessions_columns()
        return w

    def _adjust_sessions_columns(self) -> None:
        """Симметричное пропорциональное распределение всех столбцов таблицы без пустот и наложений."""
        if not hasattr(self, "tbl_sessions"):
            return
        vp_w = self.tbl_sessions.viewport().width()
        del_w = 38
        avail = max(860, vp_w - del_w - 2)
        # Пропорции (сумма = 1.00) + минимальные ширины, чтобы ничего не обрезалось
        specs = [
            (0.17, 140),  # 0: ОПЕРАТОР / ПК (без гигантской пустоты)
            (0.13, 105),  # 1: ОТДЕЛ
            (0.08, 74),   # 2: ЛОКАЦИЯ
            (0.08, 72),   # 3: ШТ.
            (0.12, 108),  # 4: СУММА ЛСП
            (0.07, 62),   # 5: СТРОК
            (0.07, 62),   # 6: НЕИЗВ.
            (0.17, 165),  # 7: СКОРОСТЬ
            (0.11, 110),  # 8: СТАТУС
        ]
        widths = [max(min_w, int(avail * frac)) for frac, min_w in specs]
        total_w = sum(widths)
        # Точная подгонка под ширину viewport, чтобы не было лишнего скролла или пустой полосы справа
        diff = avail - total_w
        if diff > 0:
            widths[0] += diff // 2
            widths[7] += diff - (diff // 2)
        for col_i, w_px in enumerate(widths):
            self.tbl_sessions.setColumnWidth(col_i, w_px)
        self.tbl_sessions.setColumnWidth(9, del_w)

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
        dm = self._dark_mode
        c_grn = "#4ADE80" if dm else "#15803D"
        c_amb = "#FBBF24" if dm else "#B45309"
        c_blu = "#38BDF8" if dm else "#0284C7"
        c_off = "#9CA3AF" if dm else "#6B7280"
        c_red = "#F87171" if dm else "#DC2626"

        ic_scan = make_status_dot("#22C55E" if dm else "#16A34A", 11, ring=True)
        ic_idle = make_status_dot("#F59E0B", 11, ring=True)
        ic_done = make_icon("check_circle", c_grn, 14)
        ic_upd = make_icon("refresh", c_blu, 14)
        ic_off = make_status_dot("#EF4444" if dm else "#DC2626", 10, ring=False)
        ic_warn = make_icon("alert_triangle", c_amb, 14)
        ic_del = make_icon("x_close", c_red, 13)

        state_meta = {
            "scanning": ("Сканирует", c_grn, ic_scan),
            "idle": ("Пауза", c_amb, ic_idle),
            "finished": ("Закончено", c_grn, ic_done),
            "updated": ("Обновлено", c_blu, ic_upd),
            "uploaded": ("Закончено", c_grn, ic_done),
            "offline": ("Офлайн", c_off, ic_off),
        }

        self._last_sessions = sessions
        idle_bg = QBrush(QColor("#38280B" if dm else "#FFFBEB"))

        for r, s in enumerate(sessions):
            sid = s["session_id"]
            emp_name = str(s.get("employee") or "—")
            shelf_name = str(s.get("shelf") or s.get("loc_prefix") or "—")
            st_key = s.get("state", "offline")
            st_text, st_col, st_icon = state_meta.get(st_key, ("Офлайн", c_off, ic_off))

            speed = float(s.get("speed_per_min") or 0.0)
            scan_ago = int(s.get("last_scan_sec") or 9999)
            is_idle_warn = (st_key in ("idle", "scanning") and 300 <= scan_ago < 9000)
            act_txt = f"{speed:.1f} шт/мин • {fmt_ago(scan_ago)}"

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
                    item.setIcon(ic_warn)
                    item.setForeground(QColor(c_amb))
                if c == 8:
                    item.setIcon(st_icon)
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

            btn_del = QPushButton()
            btn_del.setIcon(ic_del)
            btn_del.setObjectName("TableDeleteXBtn")
            btn_del.setToolTip(f"Удалить сеанс «{emp_name}» (PIN)")
            btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
            btn_del.clicked.connect(lambda _=False, s_id=sid, emp=emp_name: self._on_delete_session(s_id, emp))

            d_lay.addWidget(btn_del)
            self.tbl_sessions.setCellWidget(r, 9, del_w)
            self.tbl_sessions.setRowHeight(r, 32)

        self._filter_live_table(self.inp_live_search.text())
        self._adjust_sessions_columns()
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
                f"Сообщение отправлено на все ПК филиала (получателей: {cnt}).",
            )

        self._start_worker(
            control_engine.send_admin_message,
            _ok,
            lambda e: QMessageBox.warning(self, "Ошибка", str(e)),
            text.strip(),
            self._current_branch,
        )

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
        self._progress_hide_timer.stop()
        self.progress_bar.setStyleSheet("")
        self.progress_strip.setVisible(True)
        self.progress_bar.setValue(10)
        self.lbl_progress_msg.setStyleSheet("font-weight: 700; color: #F87171;" if self._dark_mode else "font-weight: 700; color: #B91C1C;")
        self.lbl_progress_msg.setText("Отправка команды массовой выгрузки на все ПК филиала...")
        self.btn_force_upload.setEnabled(False)

        def _ok(res: dict) -> None:
            pending = int(res.get("pending_online") or 0)
            if pending == 0:
                self._finish_upload_progress("Готово! Все сеансы филиала загружены в бот.")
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
                self._finish_upload_progress(f"Готово! Загружено в бот: {up} из {tot} сеансов.")

        self._start_worker(control_engine.fetch_branch_status, _ok, lambda _e: None, self._current_branch)

    def _finish_upload_progress(self, msg: str) -> None:
        self._upload_poll_active = False
        self._upload_timer.stop()
        self.progress_bar.setValue(100)
        self.progress_bar.setStyleSheet("QProgressBar::chunk { background: #107C41; }")
        self.lbl_progress_msg.setStyleSheet("font-weight: 700; color: #4ADE80;" if self._dark_mode else "font-weight: 700; color: #15803D;")
        self.lbl_progress_msg.setText(msg)
        self.lbl_status_main.setText(msg)
        self.btn_force_upload.setEnabled(True)
        self._refresh_branch_status()
        # Автоматически скрываем полосу через 2.5 сек, чтобы 100% не создавало эффект «зависшей» загрузки
        self._progress_hide_timer.start(2_500)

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
                    f"Сводный файл филиала {br} сохранён:\n{save_path}\n\n"
                    f"• Сеансов: {sess_cnt}\n• Всего подсчитано: {tot} шт.\n• Неизвестных строк: {unk}",
                )
            except Exception as exc:
                QMessageBox.critical(self, "Ошибка сохранения", str(exc))

        def _err(e: str) -> None:
            self.btn_download_excel.setEnabled(True)
            self.btn_download_excel.setText("" if self._sidebar_collapsed else "  Скачать Excel")
            QMessageBox.warning(self, "Не удалось скачать файл", str(e))

        self._start_worker(control_engine.download_branch_excel, _ok, _err, br)
