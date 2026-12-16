# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules

hidden_pkgs = (
    ['openpyxl', 'PySide6.QtNetwork', 'control_engine', 'ui_icons', 'updater']
    + collect_submodules('control_core')
    + collect_submodules('control_ui')
)

a = Analysis(
    ['inverscan_control.py'],
    pathex=[],
    binaries=[],
    datas=[
        ('config.json', '.'),
        ('assets/inverscan_control.ico', 'assets'),
    ],
    hiddenimports=hidden_pkgs,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='InverScanControl',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    icon='assets/inverscan_control.ico',
    version='version_info.txt',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='InverScanControl',
)
