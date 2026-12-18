"""Вкладка «Карта стеллажей»: матрица рядов 3×N / 4×N и просмотр содержимого стеллажа."""

from typing import Optional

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
from ui_icons import make_icon, make_status_dot


class ShelfMapMixin:
    def _build_shelf_map_tab(self) -> QWidget:
        self._last_shelf_map_data: Optional[dict] = None
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(14, 12, 14, 14)
        lay.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)

        self.lbl_map_total = QLabel("Нажмите «Обновить карту» для загрузки стеллажей филиала")
        self.lbl_map_total.setStyleSheet("font-size: 9.5pt; font-weight: 700;")

        self._map_legend_w = QWidget()
        leg_lay = QHBoxLayout(self._map_legend_w)
        leg_lay.setContentsMargins(0, 0, 0, 0)
        leg_lay.setSpacing(12)
        self._map_legend_w.setVisible(False)

        def _make_leg_item(dot_color: str, initial: str) -> tuple[QWidget, QLabel]:
            wrap = QWidget()
            hl = QHBoxLayout(wrap)
            hl.setContentsMargins(0, 0, 0, 0)
            hl.setSpacing(5)
            ic = QLabel()
            ic.setFixedSize(12, 12)
            ic.setPixmap(make_status_dot(dot_color, 11, ring=False).pixmap(11, 11))
            lbl = QLabel(initial)
            lbl.setStyleSheet("font-size: 9pt; font-weight: 700;")
            hl.addWidget(ic)
            hl.addWidget(lbl)
            return wrap, lbl

        w_done, self.lbl_map_done = _make_leg_item("#16A34A", "Завершено: 0")
        w_act, self.lbl_map_active = _make_leg_item("#D97706", "В работе: 0")
        w_miss, self.lbl_map_missing = _make_leg_item("#DC2626", "Пропущено: 0")
        leg_lay.addWidget(w_done)
        leg_lay.addWidget(w_act)
        leg_lay.addWidget(w_miss)

        self.btn_ref_map = QPushButton(" Обновить карту")
        self.btn_ref_map.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_ref_map.clicked.connect(self._refresh_shelf_map)

        top.addWidget(self.lbl_map_total)
        top.addWidget(self._map_legend_w)
        top.addStretch(1)
        top.addWidget(self.btn_ref_map)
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

    def _refresh_shelf_map_theme(self, dark: bool) -> None:
        muted = "#9CA3AF" if dark else "#4B5563"
        if hasattr(self, "btn_ref_map"):
            self.btn_ref_map.setIcon(make_icon("refresh", muted, 14))
        if getattr(self, "_last_shelf_map_data", None):
            self._render_shelf_map(self._last_shelf_map_data)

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
        self._last_shelf_map_data = data
        stats = data.get("stats") or {}
        rows = data.get("rows") or []
        self.lbl_map_total.setText(f"Стеллажей: {stats.get('total', 0)}   •")
        self.lbl_map_done.setText(f"Завершено: {stats.get('done', 0)}")
        self.lbl_map_active.setText(f"В работе: {stats.get('active', 0)}")
        self.lbl_map_missing.setText(f"Пропущено: {stats.get('missing', 0)}")
        self._map_legend_w.setVisible(True)

        while self.map_rows_lay.count() > 0:
            item = self.map_rows_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        dark = getattr(self, "_dark_mode", False)

        if not rows:
            lbl_empty = QLabel(
                "Пока нет данных по стеллажам — как только сотрудники начнут сканирование, карта появится автоматически."
            )
            lbl_empty.setObjectName("CardDesc")
            lbl_empty.setStyleSheet("font-size: 9.5pt; padding: 24px;")
            self.map_rows_lay.addWidget(lbl_empty)
            self.map_rows_lay.addStretch(1)
            return

        if dark:
            tile_styles = {
                "done": "QPushButton { background: #102B20; color: #A7F3D0; border: 1px solid #16A34A; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #153D2C; }",
                "active": "QPushButton { background: #38280B; color: #FDE68A; border: 2px solid #D97706; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #4D370F; }",
                "missing": "QPushButton { background: #3B1519; color: #FCA5A5; border: 1px dashed #EF4444; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #521D22; }",
                "locked": "QPushButton { background: #262A33; color: #9CA3AF; border: 1px solid #3B404E; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #303542; }",
            }
            num_colors = {"done": "#4ADE80", "active": "#FBBF24", "missing": "#F87171", "locked": "#CBD5E1"}
            qty_colors = {"done": "#D1FAE5", "active": "#FEF3C7", "missing": "#FCA5A5", "locked": "#9CA3AF"}
            hdr_color = "#F87171"
        else:
            tile_styles = {
                "done": "QPushButton { background: #ECFDF5; color: #065F46; border: 1px solid #16A34A; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #D1FAE5; }",
                "active": "QPushButton { background: #FFFBEB; color: #92400E; border: 2px solid #D97706; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #FEF3C7; }",
                "missing": "QPushButton { background: #FEF2F2; color: #991B1B; border: 1px dashed #DC2626; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #FEE2E2; }",
                "locked": "QPushButton { background: #F3F4F6; color: #4B5563; border: 1px solid #CBD5E1; border-radius: 3px; padding: 4px; } QPushButton:hover { background: #E5E7EB; }",
            }
            num_colors = {"done": "#15803D", "active": "#B45309", "missing": "#DC2626", "locked": "#374151"}
            qty_colors = {"done": "#065F46", "active": "#92400E", "missing": "#991B1B", "locked": "#4B5563"}
            hdr_color = "#B91C1C"

        # Outer 3xN Parent Letter Matrix (A, B, C across top; D, E, F below...)
        outer_w = QWidget()
        outer_grid = QGridLayout(outer_w)
        outer_grid.setContentsMargins(4, 4, 4, 4)
        outer_grid.setHorizontalSpacing(14)
        outer_grid.setVerticalSpacing(14)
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
            hdr.setStyleSheet(f"font-size: 13pt; font-weight: 800; color: {hdr_color}; letter-spacing: 0.5px;")
            c_lay.addWidget(hdr)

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
                btn.setMinimumSize(66, 56)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(tile_styles.get(st, tile_styles["locked"]))
                b_lay = QVBoxLayout(btn)
                b_lay.setContentsMargins(4, 4, 4, 4)
                b_lay.setSpacing(1)
                lbl_num = QLabel(num_lbl)
                lbl_num.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_num.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                lbl_num.setStyleSheet(
                    f"background: transparent; border: none; color: {num_colors.get(st, num_colors['locked'])}; "
                    f"font-size: 12.5pt; font-weight: 800;"
                )
                lbl_q = QLabel(qty_s)
                lbl_q.setAlignment(Qt.AlignmentFlag.AlignCenter)
                lbl_q.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                lbl_q.setStyleSheet(
                    f"background: transparent; border: none; color: {qty_colors.get(st, qty_colors['locked'])}; "
                    f"font-size: 8.5pt; font-weight: 700;"
                )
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
