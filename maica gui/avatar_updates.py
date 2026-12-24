"""Bound high-rate audio updates to the avatar's local display clock."""
from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer


class MouthUpdates(QObject):
    def __init__(self, deliver: Callable[[float], None], parent: QObject | None = None):
        super().__init__(parent)
        self.deliver = deliver
        self.pending: float | None = None
        self.last: float | None = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(17)
        self.timer.timeout.connect(self.flush)

    def push(self, value: float) -> None:
        self.pending = value
        if not self.timer.isActive() and self.pending != self.last:
            self.timer.start()

    def flush(self) -> None:
        value, self.pending = self.pending, None
        if value is not None and value != self.last:
            self.last = value
            self.deliver(value)

    def reset(self) -> None:
        self.timer.stop()
        self.pending = None
        self.last = None


class AvatarVisibility(QObject):
    def __init__(self, view, changed: Callable[[bool], None]):
        super().__init__(view)
        self.view = view
        self._window = view.window()
        self.changed = changed
        self.last: bool | None = None
        self._disposed = False
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self.refresh)
        view.installEventFilter(self)
        if self._window is not None and self._window is not view:
            self._window.installEventFilter(self)

    def eventFilter(self, _watched, event):
        if self._disposed:
            return False
        if event.type() in {QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.WindowStateChange}:
            self._timer.start()
        return False

    def refresh(self) -> None:
        if self._disposed:
            return
        try:
            window = self.view.window()
            visible = self.view.isVisible() and (window is None or not window.isMinimized())
        except RuntimeError:
            self.dispose()
            return
        if visible != self.last:
            self.last = visible
            self.changed(visible)

    def dispose(self) -> None:
        if self._disposed:
            return
        self._disposed = True
        self._timer.stop()
        for target in (self.view, self._window):
            if target is not None:
                try:
                    target.removeEventFilter(self)
                except RuntimeError:
                    pass
