"""
InverScan Control — Точка входа (Windows Desktop Admin Panel).
Логика разделена на пакеты `control_core/` и `control_ui/`.
"""

import sys

from PySide6.QtCore import Qt
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication

from control_ui.constants import APP_VERSION, SINGLE_INSTANCE_KEY
from control_ui.main_window import InverScanControlWindow


def main() -> None:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("InverScan Control")
    app.setApplicationVersion(APP_VERSION)
    app.setStyle("Fusion")

    probe = QLocalSocket()
    probe.connectToServer(SINGLE_INSTANCE_KEY)
    if probe.waitForConnected(250):
        probe.write(b"ACTIVATE")
        probe.flush()
        probe.waitForBytesWritten(250)
        probe.disconnectFromServer()
        sys.exit(0)

    QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
    ipc = QLocalServer()
    ipc.listen(SINGLE_INSTANCE_KEY)

    def _release_ipc() -> None:
        try:
            ipc.close()
            QLocalServer.removeServer(SINGLE_INSTANCE_KEY)
        except Exception:
            pass

    win = InverScanControlWindow(on_release_single_instance=_release_ipc)

    def _on_second() -> None:
        while ipc.hasPendingConnections():
            c = ipc.nextPendingConnection()
            if c:
                c.waitForReadyRead(100)
                c.readAll()
                c.close()
                c.deleteLater()
        win.activate_from_second_instance()

    ipc.newConnection.connect(_on_second)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
