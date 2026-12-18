"""Главное окно InverScan Control: каркас, боковая панель, статус-бар, темы и автообновление."""

from typing import Callable, Dict, List, Optional

from PySide6.QtCore import QEvent, QSize, Qt, QThread, QTimer
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

import control_engine
from control_ui.constants import APP_VERSION
from control_ui.dialogs import AboutDialog
from control_ui.pages.branch_select import BranchSelectMixin
from control_ui.pages.live_monitor import LiveMonitorMixin
from control_ui.pages.lookup_1c import Lookup1CMixin
from control_ui.pages.peresort_tab import PeresortTabMixin
from control_ui.pages.shelf_map import ShelfMapMixin
from control_ui.themes import DARK_QSS, LIGHT_QSS
from control_ui.toast_manager import ToastManager
from control_ui.workers import WorkerThread
from ui_icons import apply_fusion_palette, make_brand_icon, make_brand_pixmap, make_icon
from updater import MandatoryUpdateDialog, UpdateCheckWorker


class InverScanControlWindow(
    BranchSelectMixin,
    LiveMonitorMixin,
    Lookup1CMixin,
    ShelfMapMixin,
    PeresortTabMixin,
    QMainWindow,
):
    def __init__(self, on_release_single_instance: Optional[Callable[[], None]] = None) -> None:
        super().__init__()
        self.setWindowTitle(f"REVIS Control v{APP_VERSION} — Панель управления филиалом")
        self.resize(1280, 780)
        self.setMinimumSize(820, 520)

        ico = control_engine.BUNDLE_DIR / "assets" / "inverscan_control.ico"
        win_icon = QIcon(str(ico)) if ico.exists() else make_brand_icon("admin", 32)
        self.setWindowIcon(win_icon)
        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.setWindowIcon(win_icon)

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

        # Auto-hide 100% completion strip after 2.5s so it never looks "frozen"
        self._progress_hide_timer = QTimer(self)
        self._progress_hide_timer.setSingleShot(True)
        self._progress_hide_timer.timeout.connect(lambda: self.progress_strip.setVisible(False))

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
                app_name="REVIS Control",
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
        self.toast_manager = ToastManager(self)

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
        self.lbl_status_ver = QLabel(f"REVIS Control v{APP_VERSION}")
        self.lbl_status_ver.setObjectName("StatusPane")

        sb_lay.addWidget(self.lbl_status_main, 1)
        sb_lay.addWidget(sep1)
        sb_lay.addWidget(self.lbl_status_branch)
        sb_lay.addWidget(sep2)
        sb_lay.addWidget(self.lbl_status_ver)
        main_lay.addWidget(sbar)

    def _build_control_page(self) -> QWidget:
        page = QWidget()
        shell = QHBoxLayout(page)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)

        # ---- LEFT SIDEBAR (Classic Win32 Collapsible Frame) ----
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Sidebar")
        self.sidebar.setFixedWidth(236)
        self._sb_lay = QVBoxLayout(self.sidebar)
        sb = self._sb_lay
        sb.setContentsMargins(8, 8, 8, 8)
        sb.setSpacing(5)

        # Brand Header + Collapse (switches cleanly between horizontal and vertical when collapsed)
        self._sb_hdr_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        hdr_row = self._sb_hdr_row
        hdr_row.setContentsMargins(2, 0, 0, 4)
        hdr_row.setSpacing(7)
        self.sb_badge = QLabel()
        sb_badge = self.sb_badge
        sb_badge.setObjectName("BrandBadge")
        sb_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        sb_badge.setFixedSize(28, 28)
        sb_badge.setPixmap(make_brand_pixmap("admin", 28))
        self.sb_brand_box = QWidget()
        bb_lay = QVBoxLayout(self.sb_brand_box)
        bb_lay.setContentsMargins(0, 0, 0, 0)
        bb_lay.setSpacing(0)
        lbl_bt = QLabel("REVIS Control")
        lbl_bt.setObjectName("BrandTitle")
        lbl_bs = QLabel(f"Панель аудитора • v{APP_VERSION}")
        lbl_bs.setObjectName("BrandSub")
        bb_lay.addWidget(lbl_bt)
        bb_lay.addWidget(lbl_bs)

        self.btn_collapse = QPushButton()
        self.btn_collapse.setObjectName("IconBtn")
        self.btn_collapse.setFixedSize(28, 28)
        self.btn_collapse.setIconSize(QSize(17, 17))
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
        self.btn_branch_pill.setIconSize(QSize(18, 18))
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
            ("Живая сверка 1С", "revis_owl", 1),
            ("Карта стеллажей", "grid", 2),
        ]
        for label, icon_name, idx in nav_defs:
            btn = QPushButton(f"  {label}")
            btn.setObjectName("NavPill")
            btn.setIconSize(QSize(18, 18))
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
        self.btn_download_excel.setIconSize(QSize(18, 18))
        self.btn_download_excel.setEnabled(False)
        self.btn_download_excel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_download_excel.setToolTip("Доступно после завершения всех сеансов (100% загружено в бот)")
        self.btn_download_excel.clicked.connect(self._on_download_branch_excel)
        sb.addWidget(self.btn_download_excel)

        self.btn_msg_all = QPushButton("  Написать всем ПК")
        self.btn_msg_all.setObjectName("NavPill")
        self.btn_msg_all.setIconSize(QSize(18, 18))
        self.btn_msg_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_msg_all.setToolTip("Отправить мгновенное сообщение на экраны всех активных ПК филиала")
        self.btn_msg_all.clicked.connect(self._on_send_message_all)
        sb.addWidget(self.btn_msg_all)

        sb.addSpacing(4)
        self.btn_force_upload = QPushButton("  Закончить пересчёт")
        self.btn_force_upload.setObjectName("NavPrimary")
        self.btn_force_upload.setIconSize(QSize(18, 18))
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
        self.btn_close_all.setIconSize(QSize(18, 18))
        self.btn_close_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close_all.setToolTip("Закрыть и очистить все сеансы филиала (требуется PIN)")
        self.btn_close_all.clicked.connect(self._on_close_all_branch)
        sb.addWidget(self.btn_close_all)

        # Footer Sync + Theme + About (i button only, no Author label)
        div3 = QFrame()
        div3.setObjectName("SidebarDivider")
        sb.addSpacing(4)
        sb.addWidget(div3)

        self._sb_foot_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        foot = self._sb_foot_row
        foot.setContentsMargins(2, 2, 0, 0)
        foot.setSpacing(4)
        self.lbl_last_sync = QLabel("Ожидание...")
        self.lbl_last_sync.setObjectName("SidebarMuted")

        self.btn_theme = QPushButton()
        self.btn_theme.setObjectName("IconBtn")
        self.btn_theme.setFixedSize(28, 28)
        self.btn_theme.setIconSize(QSize(17, 17))
        self.btn_theme.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_theme.setToolTip("Тёмная / светлая тема")
        self.btn_theme.clicked.connect(self._toggle_dark_mode)

        self.btn_about = QPushButton()
        self.btn_about.setObjectName("IconBtn")
        self.btn_about.setFixedSize(28, 28)
        self.btn_about.setIconSize(QSize(17, 17))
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

        self.btn_refresh_now = QPushButton()
        self.btn_refresh_now.setObjectName("SubtleRefreshBtn")
        self.btn_refresh_now.setFixedSize(28, 28)
        self.btn_refresh_now.setIconSize(QSize(15, 15))
        self.btn_refresh_now.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh_now.setToolTip("Обновить все окна")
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
        self.btn_hide_prog = QPushButton()
        self.btn_hide_prog.setObjectName("IconBtn")
        self.btn_hide_prog.setFixedSize(26, 26)
        self.btn_hide_prog.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_hide_prog.setToolTip("Скрыть панель прогресса")
        self.btn_hide_prog.clicked.connect(lambda: (self._progress_hide_timer.stop(), self.progress_strip.setVisible(False)))

        p_lay.addWidget(self.lbl_progress_msg, 1)
        p_lay.addWidget(self.progress_bar, 1)
        p_lay.addWidget(self.btn_hide_prog)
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

    def eventFilter(self, obj, event) -> bool:
        if obj is getattr(self, "tbl_sessions", None) and event.type() == QEvent.Type.Resize:
            self._adjust_sessions_columns()
        return super().eventFilter(obj, event)

    def _toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        c = self._sidebar_collapsed
        self.sidebar.setFixedWidth(58 if c else 236)
        self._sb_lay.setContentsMargins(7, 8, 7, 8) if c else self._sb_lay.setContentsMargins(8, 8, 8, 8)
        self.sb_brand_box.setVisible(not c)
        self.lbl_sec_mon.setVisible(not c)
        self.lbl_sec_tools.setVisible(not c)
        self.lbl_last_sync.setVisible(not c)

        # Stack header & footer vertically and centered when collapsed — zero edge collision
        if c:
            self._sb_hdr_row.setDirection(QBoxLayout.Direction.TopToBottom)
            self._sb_hdr_row.setContentsMargins(0, 0, 0, 4)
            self._sb_hdr_row.setSpacing(6)
            self._sb_hdr_row.setAlignment(self.sb_badge, Qt.AlignmentFlag.AlignHCenter)
            self._sb_hdr_row.setAlignment(self.btn_collapse, Qt.AlignmentFlag.AlignHCenter)
            self._sb_foot_row.setDirection(QBoxLayout.Direction.TopToBottom)
            self._sb_foot_row.setContentsMargins(0, 4, 0, 0)
            self._sb_foot_row.setSpacing(4)
            self._sb_foot_row.setAlignment(self.btn_theme, Qt.AlignmentFlag.AlignHCenter)
            self._sb_foot_row.setAlignment(self.btn_about, Qt.AlignmentFlag.AlignHCenter)
        else:
            self._sb_hdr_row.setDirection(QBoxLayout.Direction.LeftToRight)
            self._sb_hdr_row.setContentsMargins(2, 0, 0, 4)
            self._sb_hdr_row.setSpacing(7)
            self._sb_hdr_row.setAlignment(self.sb_badge, Qt.AlignmentFlag.AlignVCenter)
            self._sb_hdr_row.setAlignment(self.btn_collapse, Qt.AlignmentFlag.AlignVCenter)
            self._sb_foot_row.setDirection(QBoxLayout.Direction.LeftToRight)
            self._sb_foot_row.setContentsMargins(2, 2, 0, 0)
            self._sb_foot_row.setSpacing(4)
            self._sb_foot_row.setAlignment(self.btn_theme, Qt.AlignmentFlag.AlignVCenter)
            self._sb_foot_row.setAlignment(self.btn_about, Qt.AlignmentFlag.AlignVCenter)

        all_sb_btns = [
            self.btn_branch_pill,
            *[b for b, _l, _ic in self._nav_buttons],
            self.btn_download_excel,
            self.btn_msg_all,
            self.btn_force_upload,
            self.btn_close_all,
        ]
        for b in all_sb_btns:
            b.setProperty("collapsed", "true" if c else "false")
            b.style().unpolish(b)
            b.style().polish(b)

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
        if hasattr(self, "toast_manager"):
            self.toast_manager.set_dark_mode(dark)
        brand_pm = make_brand_pixmap("admin", 28, dark=dark)
        if hasattr(self, "sb_badge"):
            self.sb_badge.setPixmap(brand_pm)
        if hasattr(self, "start_badge"):
            self.start_badge.setPixmap(brand_pm)
        self._refresh_sidebar_icons()
        QTimer.singleShot(0, self._adjust_sessions_columns)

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

    def _show_toast(
        self,
        msg: str,
        level: str = "info",
        title: str = "",
        hold_ms: int = 10_000,
        persistent: bool = False,
        key: Optional[str] = None,
    ) -> None:
        if hasattr(self, "toast_manager"):
            self.toast_manager.show_toast(
                message=msg,
                level=level,
                title=title,
                hold_ms=hold_ms,
                persistent=persistent,
                key=key,
            )

    def _refresh_sidebar_icons(self) -> None:
        dark = getattr(self, "_dark_mode", False)
        muted = "#9CA3AF" if dark else "#4B5563"
        subtle_ref = "#52596B" if dark else "#9CA3AF"
        active_col = "#F87171" if dark else "#B91C1C"
        danger_col = "#F87171" if dark else "#B91C1C"
        green_col = "#34D399" if dark else "#107C41"

        self.btn_collapse.setIcon(make_icon("panel_right" if self._sidebar_collapsed else "panel_left", muted, 17))
        self.btn_branch_pill.setIcon(make_icon("store", danger_col, 18))
        for i, (btn, _lbl, ic) in enumerate(self._nav_buttons):
            btn.setIcon(make_icon(ic, active_col if i == self._active_tab_idx else muted, 18))
        self.btn_download_excel.setIcon(make_icon("excel", green_col, 18))
        self.btn_msg_all.setIcon(make_icon("megaphone", muted, 18))
        self.btn_force_upload.setIcon(make_icon("flag", "#FFFFFF", 18))
        self.btn_close_all.setIcon(make_icon("trash", danger_col, 18))
        self.btn_refresh_now.setIcon(make_icon("refresh", subtle_ref, 15))
        if hasattr(self, "btn_start_refresh"):
            self.btn_start_refresh.setIcon(make_icon("refresh", subtle_ref, 15))
        if hasattr(self, "btn_hide_prog"):
            self.btn_hide_prog.setIcon(make_icon("x_close", muted, 13))
        if hasattr(self, "btn_enter_branch"):
            self.btn_enter_branch.setIcon(make_icon("arrow_right", "#FFFFFF", 16))
        theme_ic = make_icon("sun" if dark else "moon", muted, 17)
        info_ic = make_icon("info", muted, 17)
        self.btn_theme.setIcon(theme_ic)
        self.btn_about.setIcon(info_ic)
        self.btn_start_theme.setIcon(theme_ic)
        self.btn_start_about.setIcon(info_ic)

    def _toggle_dark_mode(self) -> None:
        self._dark_mode = not self._dark_mode
        prefs = control_engine.load_prefs()
        prefs["dark_mode"] = self._dark_mode
        control_engine.save_prefs(prefs)
        self._apply_theme(self._dark_mode)

    def _apply_theme(self, dark: bool) -> None:
        app = QApplication.instance()
        if app is not None:
            apply_fusion_palette(app, dark, accent_mode="admin")
            app.setStyleSheet(DARK_QSS if dark else LIGHT_QSS)
        self._refresh_sidebar_icons()
        if hasattr(self, "_refresh_lookup_theme"):
            self._refresh_lookup_theme(dark)
        if hasattr(self, "_refresh_shelf_map_theme"):
            self._refresh_shelf_map_theme(dark)
        if hasattr(self, "_refresh_peresort_icons"):
            self._refresh_peresort_icons()

    def _show_about_dialog(self) -> None:
        AboutDialog(self).exec()

    def activate_from_second_instance(self) -> None:
        if self.isMinimized():
            self.showNormal()
        self.showMaximized()
        self.raise_()
        self.activateWindow()
