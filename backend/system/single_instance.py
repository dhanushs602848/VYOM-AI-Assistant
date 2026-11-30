"""
VYOM Single-Instance Guard using QLocalServer / QLocalSocket.
Prevents duplicate background listeners and brings an existing instance forward.
"""
from PySide6.QtCore import QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from backend.config import SINGLE_INSTANCE_KEY


class SingleInstanceManager(QObject):
    activate_requested = Signal(str)

    def __init__(self, key: str = SINGLE_INSTANCE_KEY, parent=None):
        super().__init__(parent)
        self._key = key
        self._server = None

    def try_notify_existing(self, message: str = "SHOW") -> bool:
        """
        Return True if another VYOM instance is already running (and was notified).
        Return False if no instance is listening and this process may become primary.
        """
        sock = QLocalSocket()
        sock.connectToServer(self._key)
        if sock.waitForConnected(400):
            sock.write(message.encode("utf-8"))
            sock.flush()
            sock.waitForBytesWritten(400)
            sock.disconnectFromServer()
            return True
        return False

    def start_listening(self) -> bool:
        """Listen for secondary launch notifications."""
        self._server = QLocalServer(self)
        # Clean up stale socket after an unclean exit
        QLocalServer.removeServer(self._key)
        if not self._server.listen(self._key):
            return False
        self._server.newConnection.connect(self._on_new_connection)
        return True

    def _on_new_connection(self):
        while self._server and self._server.hasPendingConnections():
            client = self._server.nextPendingConnection()
            if not client:
                continue
            if client.waitForReadyRead(300):
                msg = bytes(client.readAll()).decode("utf-8", errors="ignore").strip() or "SHOW"
            else:
                msg = "SHOW"
            client.disconnectFromServer()
            client.deleteLater()
            self.activate_requested.emit(msg)

    def close(self):
        if self._server:
            self._server.close()
            self._server = None
