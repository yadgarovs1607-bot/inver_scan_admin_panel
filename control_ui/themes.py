"""Корпоративные темы Windows 10/11 (Classic Enterprise — Admin Control: Graphite & Danger Red, Light / Dark)."""

LIGHT_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #F3F4F6;
    color: #111827;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QWidget {
    color: #111827;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QScrollArea {
    background: #F3F4F6;
    border: none;
}
QFrame#Sidebar {
    background: #ECEEF2;
    border-right: 1px solid #D1D5DB;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #FFFFFF;
    border-bottom: 1px solid #D1D5DB;
}
QFrame#WinStatusBar {
    background: #ECEEF2;
    border-top: 1px solid #D1D5DB;
}
QLabel#StatusPane {
    color: #374151;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #CBD5E1;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #FFFFFF;
    border: 1px solid #D1D5DB;
    border-radius: 3px;
}
QFrame#KpiCard {
    background: #FFFFFF;
    border: 1px solid #D1D5DB;
    border-top: 2px solid #DC2626;
    border-radius: 3px;
}
QLabel#KpiTitle {
    color: #4B5563;
    font-size: 8pt;
    font-weight: 600;
    background: transparent;
}
QLabel#KpiValue {
    color: #111827;
    font-size: 15pt;
    font-weight: 700;
    background: transparent;
}
QFrame#TableCard {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 3px;
}
QFrame#ProgressStrip {
    background: #FEF2F2;
    border-bottom: 1px solid #FECACA;
}
QFrame#SidebarDivider {
    background: #D1D5DB;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: transparent;
    border: none;
}
QLabel#BrandTitle {
    color: #16181D;
    font-size: 10.5pt;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #4B5563;
    font-size: 8pt;
    font-weight: 500;
}
QLabel#NavSection {
    color: #4B5563;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
    padding: 4px 6px 2px 6px;
}
QLabel#SidebarMuted {
    color: #4B5563;
    font-size: 8pt;
    font-weight: 600;
}
QLabel#KickerLabel {
    color: #B91C1C;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel#CardDesc {
    color: #4B5563;
    font-size: 9pt;
}
QLabel#SverkaMuted {
    color: #4B5563;
    font-size: 8.5pt;
    font-weight: 600;
    background: transparent;
    border: none;
}
QFrame#SverkaToolbar {
    background: #F8FAFC;
    border-bottom: 1px solid #D1D5DB;
}
QFrame#SverkaLspBar {
    background: #F3F4F6;
    border-bottom: 1px solid #D1D5DB;
}
QFrame#SverkaSheetBar {
    background: #E5E7EB;
    border-top: 1px solid #D1D5DB;
}
QFrame#SverkaBanner {
    background: #ECFDF5;
    border: 1px solid #6EE7B7;
    border-radius: 3px;
}
QLabel#SverkaBannerText {
    color: #065F46;
    font-size: 9pt;
    font-weight: 700;
    background: transparent;
    border: none;
}
QPushButton#BranchSelectorBtn {
    background: #FFFFFF;
    color: #111827;
    border: 1px solid #CBD5E1;
    border-radius: 3px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #FEF2F2;
    border-color: #DC2626;
}
QPushButton#NavPill {
    background: transparent;
    color: #1F2937;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #DFE3EA;
    border-color: #CBD5E1;
    color: #111827;
}
QPushButton#NavPill[active="true"] {
    background: #FFFFFF;
    color: #B91C1C;
    border: 1px solid #FCA5A5;
    border-left: 3px solid #DC2626;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 3px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #DC2626;
}
QPushButton#NavPrimary:disabled {
    background: #DCA5A5;
    border-color: #C99090;
    color: #FFFFFF;
}
QPushButton#NavDanger {
    background: #FFFFFF;
    color: #B91C1C;
    border: 1px solid #FCA5A5;
    border-radius: 3px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #FEE2E2;
    border-color: #DC2626;
    color: #991B1B;
}
QPushButton {
    background: #FFFFFF;
    color: #1F2937;
    border: 1px solid #CBD5E1;
    border-radius: 3px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #FEF2F2;
    border-color: #DC2626;
    color: #991B1B;
}
QPushButton:pressed {
    background: #FEE2E2;
    border-color: #991B1B;
}
QPushButton:disabled {
    background: #F3F4F6;
    color: #9CA3AF;
    border-color: #E5E7EB;
}
QPushButton#PrimaryBtn {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 3px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #DC2626;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn:disabled {
    background: #DCA5A5;
    border-color: #C99090;
    color: #FFFFFF;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 3px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
    color: #FFFFFF;
}
QPushButton#DangerPrimary:disabled {
    background: #DCA5A5;
    border-color: #C99090;
    color: #FFFFFF;
}
QPushButton#ExcelGreen {
    background: #107C41;
    color: #FFFFFF;
    border: 1px solid #0B5A2E;
    border-radius: 3px;
    padding: 5px 12px;
    font-weight: 700;
}
QPushButton#ExcelGreen:hover {
    background: #14944E;
    color: #FFFFFF;
}
QPushButton#ExcelGreen:disabled {
    background: #A7D7BD;
    border-color: #94CAAE;
    color: #F8FAFC;
}
QPushButton#IconBtn {
    background: transparent;
    color: #4B5563;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0px;
    min-height: 0px;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn[collapsed="true"],
QPushButton#NavPill[collapsed="true"],
QPushButton#NavPrimary[collapsed="true"],
QPushButton#NavDanger[collapsed="true"] {
    padding: 0px;
    text-align: center;
    min-height: 32px;
    max-height: 32px;
}
QPushButton#IconBtn:hover {
    background: #DFE3EA;
    border-color: #CBD5E1;
    color: #111827;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #B91C1C;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
}
QPushButton#TableDeleteXBtn:hover {
    background: #FEE2E2;
    border-color: #DC2626;
    color: #991B1B;
}
QLineEdit, QComboBox {
    background: #FFFFFF;
    color: #111827;
    border: 1px solid #CBD5E1;
    border-radius: 3px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #DC2626;
}
QComboBox::drop-down {
    border-left: 1px solid #D1D5DB;
    background: #F3F4F6;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #111827;
    border: 1px solid #CBD5E1;
    selection-background-color: #FEE2E2;
    selection-color: #991B1B;
    outline: 0;
}
QCheckBox {
    color: #1F2937;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #FFFFFF;
    alternate-background-color: #F8FAFC;
    color: #111827;
    gridline-color: #E2E8F0;
    border: none;
    selection-background-color: #FEE2E2;
    selection-color: #7F1D1D;
    outline: 0;
}
QHeaderView::section {
    background: #ECEEF2;
    color: #1F2937;
    border: none;
    border-right: 1px solid #D1D5DB;
    border-bottom: 1px solid #CBD5E1;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #F3F4F6;
    width: 12px;
    border-left: 1px solid #E2E8F0;
}
QScrollBar::handle:vertical {
    background: #CBD5E1;
    min-height: 28px;
    margin: 1px;
    border-radius: 2px;
}
QScrollBar::handle:vertical:hover { background: #94A3B8; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #F3F4F6;
    height: 12px;
    border-top: 1px solid #E2E8F0;
}
QScrollBar::handle:horizontal {
    background: #CBD5E1;
    min-width: 28px;
    margin: 1px;
    border-radius: 2px;
}
QScrollBar::handle:horizontal:hover { background: #94A3B8; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-radius: 3px;
    text-align: center;
    color: #111827;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #DC2626;
}

QPushButton#SubtleRefreshBtn {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 0px;
    min-height: 0px;
}
QPushButton#SubtleRefreshBtn:hover {
    background: #E5E7EB;
    border-color: #CBD5E1;
}
QPushButton#SubtleRefreshBtn:pressed {
    background: #D1D5DB;
}
QPushButton#SubtleRefreshBtn:disabled {
    background: transparent;
    border-color: transparent;
}
QToolTip {
    background: #16181D;
    color: #F8FAFC;
    border: 1px solid #374151;
    padding: 4px 7px;
    font-size: 8.5pt;
}
"""

DARK_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #16181D;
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
    background: #16181D;
    border: none;
}
QFrame#Sidebar {
    background: #1C1F26;
    border-right: 1px solid #2E333E;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #20242C;
    border-bottom: 1px solid #2E333E;
}
QFrame#WinStatusBar {
    background: #1C1F26;
    border-top: 1px solid #2E333E;
}
QLabel#StatusPane {
    color: #CBD5E1;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #2E333E;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #1F222A;
    border: 1px solid #2E333E;
    border-radius: 3px;
}
QFrame#KpiCard {
    background: #1F222A;
    border: 1px solid #2E333E;
    border-top: 2px solid #EF4444;
    border-radius: 3px;
}
QLabel#KpiTitle {
    color: #9CA3AF;
    font-size: 8pt;
    font-weight: 600;
    background: transparent;
}
QLabel#KpiValue {
    color: #F8FAFC;
    font-size: 15pt;
    font-weight: 700;
    background: transparent;
}
QFrame#TableCard {
    background: #181A1F;
    border: 1px solid #2E333E;
    border-radius: 3px;
}
QFrame#ProgressStrip {
    background: #331619;
    border-bottom: 1px solid #991B1B;
}
QFrame#SidebarDivider {
    background: #2E333E;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: transparent;
    border: none;
}
QLabel#BrandTitle {
    color: #F8FAFC;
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
QLabel#SidebarMuted {
    color: #9CA3AF;
    font-size: 8pt;
    font-weight: 600;
}
QLabel#KickerLabel {
    color: #F87171;
    font-size: 8pt;
    font-weight: 700;
    letter-spacing: 0.6px;
}
QLabel#CardDesc {
    color: #9CA3AF;
    font-size: 9pt;
}
QLabel#SverkaMuted {
    color: #9CA3AF;
    font-size: 8.5pt;
    font-weight: 600;
    background: transparent;
    border: none;
}
QFrame#SverkaToolbar {
    background: #20242C;
    border-bottom: 1px solid #2E333E;
}
QFrame#SverkaLspBar {
    background: #1C1F26;
    border-bottom: 1px solid #2E333E;
}
QFrame#SverkaSheetBar {
    background: #1C1F26;
    border-top: 1px solid #2E333E;
}
QFrame#SverkaBanner {
    background: #102B20;
    border: 1px solid #16A34A;
    border-radius: 3px;
}
QLabel#SverkaBannerText {
    color: #A7F3D0;
    font-size: 9pt;
    font-weight: 700;
    background: transparent;
    border: none;
}
QPushButton#BranchSelectorBtn {
    background: #16181D;
    color: #F3F4F6;
    border: 1px solid #3B404E;
    border-radius: 3px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #262A34;
    border-color: #EF4444;
}
QPushButton#NavPill {
    background: transparent;
    color: #D1D5DB;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #282C36;
    border-color: #3B404E;
    color: #FFFFFF;
}
QPushButton#NavPill[active="true"] {
    background: #2F171A;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
    border-left: 3px solid #EF4444;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 3px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #DC2626;
}
QPushButton#NavPrimary:disabled {
    background: #4C2326;
    border-color: #5C2B2F;
    color: #9CA3AF;
}
QPushButton#NavDanger {
    background: #29181A;
    color: #F87171;
    border: 1px solid #6B262B;
    border-radius: 3px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #3D1A1E;
    border-color: #EF4444;
    color: #FCA5A5;
}
QPushButton {
    background: #282C36;
    color: #E5E7EB;
    border: 1px solid #3B404E;
    border-radius: 3px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #323744;
    border-color: #EF4444;
    color: #FFFFFF;
}
QPushButton:pressed {
    background: #20232B;
}
QPushButton:disabled {
    background: #1F222A;
    color: #6B7280;
    border-color: #2B303B;
}
QPushButton#PrimaryBtn {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 3px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #DC2626;
    color: #FFFFFF;
}
QPushButton#PrimaryBtn:disabled {
    background: #4C2326;
    border-color: #5C2B2F;
    color: #9CA3AF;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 3px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
    color: #FFFFFF;
}
QPushButton#DangerPrimary:disabled {
    background: #4C2326;
    border-color: #5C2B2F;
    color: #9CA3AF;
}
QPushButton#ExcelGreen {
    background: #107C41;
    color: #FFFFFF;
    border: 1px solid #16A34A;
    border-radius: 3px;
    padding: 5px 12px;
    font-weight: 700;
}
QPushButton#ExcelGreen:hover {
    background: #14944E;
    color: #FFFFFF;
}
QPushButton#ExcelGreen:disabled {
    background: #1A3A29;
    border-color: #224B35;
    color: #6B947E;
}
QPushButton#IconBtn {
    background: transparent;
    color: #9CA3AF;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0px;
    min-height: 0px;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn[collapsed="true"],
QPushButton#NavPill[collapsed="true"],
QPushButton#NavPrimary[collapsed="true"],
QPushButton#NavDanger[collapsed="true"] {
    padding: 0px;
    text-align: center;
    min-height: 32px;
    max-height: 32px;
}
QPushButton#IconBtn:hover {
    background: #323744;
    border-color: #454C5E;
    color: #FFFFFF;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #F87171;
    border: 1px solid transparent;
    border-radius: 3px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
}
QPushButton#TableDeleteXBtn:hover {
    background: rgba(239, 68, 68, 0.22);
    border-color: #EF4444;
    color: #FCA5A5;
}
QLineEdit, QComboBox {
    background: #16181D;
    color: #F3F4F6;
    border: 1px solid #3B404E;
    border-radius: 3px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #EF4444;
}
QComboBox::drop-down {
    border-left: 1px solid #2E333E;
    background: #20242C;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #1F222A;
    color: #F3F4F6;
    border: 1px solid #3B404E;
    selection-background-color: #5C1D22;
    selection-color: #FFFFFF;
    outline: 0;
}
QCheckBox {
    color: #E5E7EB;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #181A1F;
    alternate-background-color: #1D2028;
    color: #E5E7EB;
    gridline-color: #2A2F3A;
    border: none;
    selection-background-color: #5C1D22;
    selection-color: #FFFFFF;
    outline: 0;
}
QHeaderView::section {
    background: #20242C;
    color: #CBD5E1;
    border: none;
    border-right: 1px solid #2E333E;
    border-bottom: 1px solid #3B404E;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #181A1F;
    width: 12px;
    border-left: 1px solid #2A2F3A;
}
QScrollBar::handle:vertical {
    background: #3B404E;
    min-height: 28px;
    margin: 1px;
    border-radius: 2px;
}
QScrollBar::handle:vertical:hover { background: #52596B; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #181A1F;
    height: 12px;
    border-top: 1px solid #2A2F3A;
}
QScrollBar::handle:horizontal {
    background: #3B404E;
    min-width: 28px;
    margin: 1px;
    border-radius: 2px;
}
QScrollBar::handle:horizontal:hover { background: #52596B; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #16181D;
    border: 1px solid #3B404E;
    border-radius: 3px;
    text-align: center;
    color: #F3F4F6;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #DC2626;
}

QPushButton#SubtleRefreshBtn {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 0px;
    min-height: 0px;
}
QPushButton#SubtleRefreshBtn:hover {
    background: #2C303A;
    border-color: #3B404E;
}
QPushButton#SubtleRefreshBtn:pressed {
    background: #22262E;
}
QPushButton#SubtleRefreshBtn:disabled {
    background: transparent;
    border-color: transparent;
}
QToolTip {
    background: #262A33;
    color: #F3F4F6;
    border: 1px solid #3B404E;
    padding: 4px 7px;
    font-size: 8.5pt;
}
"""
