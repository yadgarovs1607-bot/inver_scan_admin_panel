"""Классические темы Windows (Variant B — Light и Dark)."""

LIGHT_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #F0F0F0;
    color: #1F1F1F;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QWidget {
    color: #1F1F1F;
    font-family: "Segoe UI", Tahoma, sans-serif;
    font-size: 9pt;
}
QScrollArea {
    background: #F0F0F0;
    border: none;
}
QFrame#Sidebar {
    background: #EAEAEA;
    border-right: 1px solid #C8C8C8;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #F5F5F5;
    border-bottom: 1px solid #C8C8C8;
}
QFrame#WinStatusBar {
    background: #EAEAEA;
    border-top: 1px solid #C8C8C8;
}
QLabel#StatusPane {
    color: #333333;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #C8C8C8;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #FFFFFF;
    border: 1px solid #C8C8C8;
    border-radius: 2px;
}
QFrame#KpiCard {
    background: #FFFFFF;
    border: 1px solid #C8C8C8;
    border-radius: 2px;
}
QFrame#TableCard {
    background: #FFFFFF;
    border: 1px solid #B8B8B8;
    border-radius: 2px;
}
QFrame#ProgressStrip {
    background: #E5F1FB;
    border-bottom: 1px solid #99C7EB;
}
QFrame#SidebarDivider {
    background: #C8C8C8;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 2px;
    font-size: 9.5pt;
    font-weight: 800;
}
QLabel#BrandTitle {
    color: #111827;
    font-size: 10.5pt;
    font-weight: 700;
}
QLabel#BrandSub {
    color: #555555;
    font-size: 8pt;
    font-weight: 500;
}
QLabel#NavSection {
    color: #555555;
    font-size: 7.5pt;
    font-weight: 700;
    letter-spacing: 0.6px;
    padding: 4px 6px 2px 6px;
}
QPushButton#BranchSelectorBtn {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #ADADAD;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #E5F1FB;
    border-color: #0078D7;
}
QPushButton#NavPill {
    background: transparent;
    color: #1F1F1F;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #E0E0E0;
    border-color: #C8C8C8;
}
QPushButton#NavPill[active="true"] {
    background: #FFFFFF;
    color: #005A9E;
    border: 1px solid #0078D7;
    border-left: 3px solid #005A9E;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #005A9E;
    color: #FFFFFF;
    border: 1px solid #004578;
    border-radius: 2px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #006CBE;
}
QPushButton#NavPrimary:disabled {
    background: #A0C4E2;
    border-color: #8FB4D4;
    color: #F0F6FA;
}
QPushButton#NavDanger {
    background: #F5F5F5;
    color: #B91C1C;
    border: 1px solid #D4A5A5;
    border-radius: 2px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #FEE2E2;
    border-color: #B91C1C;
    color: #991B1B;
}
QPushButton {
    background: #E1E1E1;
    color: #1F1F1F;
    border: 1px solid #ADADAD;
    border-radius: 2px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #E5F1FB;
    border-color: #0078D7;
}
QPushButton:pressed {
    background: #CCE4F7;
    border-color: #005499;
}
QPushButton:disabled {
    background: #EAEAEA;
    color: #8A8A8A;
    border-color: #CCCCCC;
}
QPushButton#PrimaryBtn {
    background: #005A9E;
    color: #FFFFFF;
    border: 1px solid #004578;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #006CBE;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #991B1B;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
}
QPushButton#DangerPrimary:disabled {
    background: #DCA5A5;
    border-color: #C99090;
    color: #FFFFFF;
}
QPushButton#IconBtn {
    background: transparent;
    color: #444444;
    border: 1px solid transparent;
    border-radius: 2px;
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
    background: #DCDCDC;
    border-color: #B8B8B8;
    color: #111111;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #B91C1C;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
    font-size: 9.5pt;
    font-weight: 800;
}
QPushButton#TableDeleteXBtn:hover {
    background: #FEE2E2;
    border-color: #DC2626;
    color: #991B1B;
}
QLineEdit, QComboBox {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #A0A0A0;
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #0078D7;
}
QComboBox::drop-down {
    border-left: 1px solid #C8C8C8;
    background: #EAEAEA;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #1F1F1F;
    border: 1px solid #A0A0A0;
    selection-background-color: #CCE8FF;
    selection-color: #000000;
    outline: 0;
}
QCheckBox {
    color: #1F1F1F;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #FFFFFF;
    alternate-background-color: #F7F7F7;
    color: #1F1F1F;
    gridline-color: #DCDCDC;
    border: none;
    selection-background-color: #CCE8FF;
    selection-color: #000000;
    outline: 0;
}
QHeaderView::section {
    background: #EAEAEA;
    color: #222222;
    border: none;
    border-right: 1px solid #C8C8C8;
    border-bottom: 1px solid #B0B0B0;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #F0F0F0;
    width: 12px;
    border-left: 1px solid #DCDCDC;
}
QScrollBar::handle:vertical {
    background: #C2C2C2;
    min-height: 28px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover { background: #9E9E9E; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #F0F0F0;
    height: 12px;
    border-top: 1px solid #DCDCDC;
}
QScrollBar::handle:horizontal {
    background: #C2C2C2;
    min-width: 28px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover { background: #9E9E9E; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #FFFFFF;
    border: 1px solid #A0A0A0;
    border-radius: 2px;
    text-align: center;
    color: #111827;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #005A9E;
}
QToolTip {
    background: #FFFFE1;
    color: #000000;
    border: 1px solid #767676;
    padding: 4px 6px;
    font-size: 8.5pt;
}
"""

DARK_QSS = """
QMainWindow, QDialog, QMessageBox {
    background: #1E1E1E;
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
    background: #1E1E1E;
    border: none;
}
QFrame#Sidebar {
    background: #252526;
    border-right: 1px solid #3E3E42;
}
QFrame#TopBar, QFrame#WorkspaceBar {
    background: #2D2D30;
    border-bottom: 1px solid #3E3E42;
}
QFrame#WinStatusBar {
    background: #252526;
    border-top: 1px solid #3E3E42;
}
QLabel#StatusPane {
    color: #CCCCCC;
    font-size: 8.5pt;
    padding: 0 8px;
}
QFrame#StatusSep {
    background: #3E3E42;
    max-width: 1px;
    min-width: 1px;
}
QFrame#Card {
    background: #252526;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#KpiCard {
    background: #252526;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#TableCard {
    background: #1E1E1E;
    border: 1px solid #3E3E42;
    border-radius: 2px;
}
QFrame#ProgressStrip {
    background: #1C2F4A;
    border-bottom: 1px solid #0E639C;
}
QFrame#SidebarDivider {
    background: #3E3E42;
    max-height: 1px;
    min-height: 1px;
}
QLabel#BrandBadge {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 2px;
    font-size: 9.5pt;
    font-weight: 800;
}
QLabel#BrandTitle {
    color: #F3F4F6;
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
QPushButton#BranchSelectorBtn {
    background: #1E1E1E;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#BranchSelectorBtn:hover {
    background: #2D2D30;
    border-color: #0E639C;
}
QPushButton#NavPill {
    background: transparent;
    color: #D4D4D4;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 6px 8px;
    text-align: left;
    font-size: 9pt;
    font-weight: 600;
}
QPushButton#NavPill:hover {
    background: #333337;
    border-color: #4D4D52;
    color: #FFFFFF;
}
QPushButton#NavPill[active="true"] {
    background: #1B2838;
    color: #93C5FD;
    border: 1px solid #0E639C;
    border-left: 3px solid #3B82F6;
    font-weight: 700;
}
QPushButton#NavPrimary {
    background: #0E639C;
    color: #FFFFFF;
    border: 1px solid #1177BB;
    border-radius: 2px;
    padding: 7px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavPrimary:hover {
    background: #1177BB;
}
QPushButton#NavPrimary:disabled {
    background: #26465E;
    border-color: #2E526E;
    color: #8BA9C2;
}
QPushButton#NavDanger {
    background: #2A1E1E;
    color: #F87171;
    border: 1px solid #6B2B2B;
    border-radius: 2px;
    padding: 6px 9px;
    text-align: left;
    font-size: 9pt;
    font-weight: 700;
}
QPushButton#NavDanger:hover {
    background: #3F1D1D;
    border-color: #EF4444;
    color: #FCA5A5;
}
QPushButton {
    background: #333337;
    color: #E5E7EB;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 5px 12px;
    min-height: 24px;
    font-weight: 600;
}
QPushButton:hover {
    background: #3E3E42;
    border-color: #0E639C;
    color: #FFFFFF;
}
QPushButton:pressed {
    background: #2A2A2D;
}
QPushButton:disabled {
    background: #252526;
    color: #6B7280;
    border-color: #333337;
}
QPushButton#PrimaryBtn {
    background: #0E639C;
    color: #FFFFFF;
    border: 1px solid #1177BB;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#PrimaryBtn:hover {
    background: #1177BB;
}
QPushButton#DangerPrimary {
    background: #B91C1C;
    color: #FFFFFF;
    border: 1px solid #DC2626;
    border-radius: 2px;
    padding: 6px 14px;
    font-weight: 700;
}
QPushButton#DangerPrimary:hover {
    background: #DC2626;
}
QPushButton#DangerPrimary:disabled {
    background: #4C2525;
    border-color: #5C2F2F;
    color: #9CA3AF;
}
QPushButton#IconBtn {
    background: transparent;
    color: #A0A0A0;
    border: 1px solid transparent;
    border-radius: 2px;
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
    background: #3E3E42;
    border-color: #555558;
    color: #FFFFFF;
}
QPushButton#TableDeleteXBtn {
    background: transparent;
    color: #F87171;
    border: 1px solid transparent;
    border-radius: 2px;
    padding: 0px;
    min-height: 22px;
    min-width: 24px;
    max-width: 24px;
    font-size: 9.5pt;
    font-weight: 800;
}
QPushButton#TableDeleteXBtn:hover {
    background: rgba(220, 38, 38, 0.22);
    border-color: #EF4444;
    color: #FCA5A5;
}
QLineEdit, QComboBox {
    background: #1E1E1E;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    padding: 4px 8px;
    min-height: 22px;
    font-size: 9pt;
}
QLineEdit:focus, QComboBox:focus {
    border: 1px solid #0E639C;
}
QComboBox::drop-down {
    border-left: 1px solid #3E3E42;
    background: #2D2D30;
    width: 22px;
}
QComboBox QAbstractItemView {
    background: #252526;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    selection-background-color: #094771;
    selection-color: #FFFFFF;
    outline: 0;
}
QCheckBox {
    color: #E5E7EB;
    spacing: 6px;
}
QTableWidget, QTableView {
    background: #1E1E1E;
    alternate-background-color: #232325;
    color: #E5E7EB;
    gridline-color: #333337;
    border: none;
    selection-background-color: #094771;
    selection-color: #FFFFFF;
    outline: 0;
}
QHeaderView::section {
    background: #2D2D30;
    color: #CCCCCC;
    border: none;
    border-right: 1px solid #3E3E42;
    border-bottom: 1px solid #4D4D52;
    padding: 5px 8px;
    font-weight: 700;
    font-size: 8pt;
}
QScrollBar:vertical {
    background: #1E1E1E;
    width: 12px;
    border-left: 1px solid #333337;
}
QScrollBar::handle:vertical {
    background: #424245;
    min-height: 28px;
    margin: 1px;
}
QScrollBar::handle:vertical:hover { background: #5A5A5E; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal {
    background: #1E1E1E;
    height: 12px;
    border-top: 1px solid #333337;
}
QScrollBar::handle:horizontal {
    background: #424245;
    min-width: 28px;
    margin: 1px;
}
QScrollBar::handle:horizontal:hover { background: #5A5A5E; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
QProgressBar {
    background: #1E1E1E;
    border: 1px solid #4D4D52;
    border-radius: 2px;
    text-align: center;
    color: #F3F4F6;
    font-weight: 700;
    height: 18px;
}
QProgressBar::chunk {
    background: #0E639C;
}
QToolTip {
    background: #252526;
    color: #F3F4F6;
    border: 1px solid #4D4D52;
    padding: 4px 6px;
    font-size: 8.5pt;
}
"""
