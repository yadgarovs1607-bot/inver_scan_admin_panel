"""Стартовая страница выбора филиала и загрузки справочников."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import APP_VERSION
from control_ui.dialogs import PinDialog
from ui_icons import make_brand_pixmap, make_icon, make_status_dot


class BranchSelectMixin:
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

        self.start_badge = QLabel()
        badge = self.start_badge
        badge.setObjectName("BrandBadge")
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setFixedSize(28, 28)
        badge.setPixmap(make_brand_pixmap("admin", 28))
        lbl_brand = QLabel("REVIS Control")
        lbl_brand.setObjectName("BrandTitle")
        lbl_ver = QLabel(f"v{APP_VERSION}")
        lbl_ver.setObjectName("BrandSub")

        self.btn_start_refresh = QPushButton()
        self.btn_start_refresh.setObjectName("SubtleRefreshBtn")
        self.btn_start_refresh.setFixedSize(28, 28)
        self.btn_start_refresh.setIconSize(QSize(15, 15))
        self.btn_start_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_refresh.setToolTip("Обновить список филиалов и каталог")
        self.btn_start_refresh.clicked.connect(self._load_initial_data)

        self.btn_start_theme = QPushButton()
        self.btn_start_theme.setObjectName("IconBtn")
        self.btn_start_theme.setFixedSize(28, 28)
        self.btn_start_theme.setIconSize(QSize(17, 17))
        self.btn_start_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_theme.setToolTip("Тёмная / светлая тема")
        self.btn_start_theme.clicked.connect(self._toggle_dark_mode)

        self.btn_start_about = QPushButton()
        self.btn_start_about.setObjectName("IconBtn")
        self.btn_start_about.setFixedSize(28, 28)
        self.btn_start_about.setIconSize(QSize(17, 17))
        self.btn_start_about.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_start_about.setToolTip("О программе")
        self.btn_start_about.clicked.connect(self._show_about_dialog)

        t_lay.addWidget(badge)
        t_lay.addWidget(lbl_brand)
        t_lay.addWidget(lbl_ver)
        t_lay.addStretch(1)
        t_lay.addWidget(self.btn_start_refresh)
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
        lbl_kicker.setObjectName("KickerLabel")
        lbl_h = QLabel("Выберите филиал для контроля")
        lbl_h.setStyleSheet("font-size: 13pt; font-weight: 700;")
        lbl_desc = QLabel(
            "Живой мониторинг всех ПК филиала, карта стеллажей, сверка с остатками 1С и управление инвентаризацией."
        )
        lbl_desc.setWordWrap(True)
        lbl_desc.setObjectName("CardDesc")

        div_start = QFrame()
        div_start.setObjectName("SidebarDivider")

        lbl_br_field = QLabel("Филиал:")
        lbl_br_field.setStyleSheet("font-size: 8.5pt; font-weight: 700;")

        self.cmb_branch = QComboBox()
        self.cmb_branch.setFixedHeight(32)

        self.btn_enter_branch = QPushButton(" Открыть контроль филиала")
        self.btn_enter_branch.setObjectName("PrimaryBtn")
        self.btn_enter_branch.setFixedHeight(34)
        self.btn_enter_branch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_enter_branch.clicked.connect(self._enter_selected_branch)

        self.lbl_catalog_info = QLabel("Синхронизация каталога с сервером...")
        self.lbl_catalog_info.setObjectName("SidebarMuted")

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

    def _refresh_branches_dropdown(self) -> None:
        cur_br = self.cmb_branch.currentData() or ""

        def _ok_br(res) -> None:
            branches, open_set = res
            self.cmb_branch.clear()
            sel_idx = 0
            dot_open = make_status_dot("#16A34A", 10, ring=True)
            dot_closed = make_status_dot("#9CA3AF", 10, ring=False)
            for idx, b in enumerate(branches):
                if b in open_set:
                    self.cmb_branch.addItem(dot_open, f"{b}  •  Открыт", b)
                else:
                    self.cmb_branch.addItem(dot_closed, b, b)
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
            self.btn_enter_branch.setText(" Открыть контроль филиала")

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
            self._show_toast(
                f"Не удалось проверить статус филиала «{br}»: {err}",
                level="danger",
                title="Ошибка связи",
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
