"""Opt-in local pet client. Only the running GUI owns the engine and permissions."""
import hashlib
import json
import os
from pathlib import Path

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket


NAME = 'maica-pet-' + hashlib.sha256((str(Path(__file__).resolve().parent) + str(getattr(os, 'getuid', lambda: 0)())).encode('utf-8')).hexdigest()[:16]


class PetLinkServer(QObject):
    requested = Signal()

    def __init__(self, parent=None, name=NAME):
        super().__init__(parent)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._accept)
        self.server.listen(name)  # Never remove another instance's endpoint.
        self.clients = set()
        self.pending = None
        self.expected_turn = ''

    def _accept(self):
        while self.server.hasPendingConnections():
            client = self.server.nextPendingConnection()
            if len(self.clients) >= 4:
                client.abort()
                client.deleteLater()
                continue
            self.clients.add(client)
            client.setReadBufferSize(1025)
            client.readyRead.connect(lambda c=client: self._read(c))
            client.disconnected.connect(lambda c=client: self._drop(c))

    def _drop(self, client):
        self.clients.discard(client)
        if self.pending is client:
            self.pending = None
            self.expected_turn = ''
        try:
            client.deleteLater()
        except RuntimeError:
            pass

    def _read(self, client):
        if client not in self.clients:
            return
        if client.bytesAvailable() > 1024:
            client.abort()
            return
        if not client.canReadLine():
            return
        try:
            request = json.loads(bytes(client.readLine()).decode('utf-8'))
        except (ValueError, UnicodeError):
            client.abort()
            return
        if request == {'kind': 'hello'}:
            self._send(client, {'ok': True, 'kind': 'ready'})
        elif request == {'kind': 'spire'} and self.pending is None:
            self.pending = client
            self.requested.emit()
        else:
            self._send(client, {'ok': False, 'error': 'Unsupported request or GUI busy'})
        if client.canReadLine():
            QTimer.singleShot(0, lambda: self._read(client))

    @staticmethod
    def _send(client, result):
        if client.state() == QLocalSocket.LocalSocketState.ConnectedState:
            client.write((json.dumps(result, ensure_ascii=False) + '\n').encode('utf-8'))

    def complete(self, result):
        if self.pending is None or result.get('turn_id', '') != self.expected_turn:
            return
        client, self.pending = self.pending, None
        self.expected_turn = ''
        self._send(client, {'ok': bool(result.get('ok')), 'text': str(result.get('text') or '')[:32000],
                            'emotion': str(result.get('emotion') or 'neutral')[:40],
                            'error': '' if result.get('ok') else 'GUI request did not complete'})

    def close(self):
        for client in list(self.clients):
            client.abort()
        self.server.close()


class PetLinkClient(QObject):
    said = Signal(str, str)
    status = Signal(str)
    connected_changed = Signal(bool)

    def __init__(self, parent=None, name=NAME):
        super().__init__(parent)
        self.name = name
        self.enabled = False
        self.busy = False
        self.socket = QLocalSocket(self)
        self.socket.connected.connect(lambda: self._send('hello'))
        self.socket.readyRead.connect(self._read)
        self.socket.errorOccurred.connect(self._on_error)
        self.socket.disconnected.connect(self._disconnected)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.close)
        self.socket.setReadBufferSize(131073)

    def _on_error(self, _err):
        was_enabled = self.enabled
        self.enabled = False
        self.busy = False
        self.timer.stop()
        self.connected_changed.emit(False)
        if was_enabled:
            self.status.emit('Start the MAICA GUI, then enable the link again.')

    def set_enabled(self, enabled):
        self.close()
        self.enabled = bool(enabled)
        if self.enabled:
            self.socket.connectToServer(self.name)

    def _send(self, kind):
        self.socket.write((json.dumps({'kind': kind}) + '\n').encode('utf-8'))

    def request(self):
        if not self.enabled or self.busy:
            return
        if self.socket.state() != QLocalSocket.LocalSocketState.ConnectedState:
            self.status.emit('Start the MAICA GUI, then enable the link again.')
            return
        self.busy = True
        self.timer.start(180000)
        self._send('spire')

    def _read(self):
        if self.socket.bytesAvailable() > 131072:
            self.close()
            return
        while self.socket.canReadLine():
            try:
                result = json.loads(bytes(self.socket.readLine()).decode('utf-8'))
            except (ValueError, UnicodeError):
                self.close()
                return
            if result.get('kind') == 'ready':
                self.connected_changed.emit(True)
                self.status.emit('Linked to the running GUI. No separate engine is created.')
                continue
            self.busy = False
            self.timer.stop()
            if result.get('ok') and result.get('text'):
                self.said.emit(str(result['text']), str(result.get('emotion') or 'smile'))
            else:
                self.status.emit('The main GUI is busy or the request was cancelled.')

    def _disconnected(self):
        was_enabled = self.enabled
        self.enabled = False
        self.busy = False
        self.timer.stop()
        self.connected_changed.emit(False)
        if was_enabled:
            self.status.emit('Disconnected from MAICA GUI; switched back to offline mode.')

    def close(self):
        self.enabled = False
        self.busy = False
        self.timer.stop()
        self.connected_changed.emit(False)
        self.socket.abort()
