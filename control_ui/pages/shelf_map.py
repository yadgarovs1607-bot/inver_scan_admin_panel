"""Вкладка «Карта стеллажей»: матрица рядов 3×N / 4×N и просмотр содержимого стеллажа."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import fmt_qty
from control_ui.dialogs import LocationItemsDialog


class ShelfMapMixin:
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
