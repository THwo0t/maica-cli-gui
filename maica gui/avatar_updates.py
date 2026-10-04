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
        self.changed = changed
        self.last: bool | None = None
        view.installEventFilter(self)
        view.window().installEventFilter(self)

    def eventFilter(self, _watched, event):
        if event.type() in {QEvent.Type.Show, QEvent.Type.Hide, QEvent.Type.WindowStateChange}:
            QTimer.singleShot(0, self.refresh)
        return False

    def refresh(self) -> None:
        visible = self.view.isVisible() and not self.view.window().isMinimized()
        if visible != self.last:
            self.last = visible
            self.changed(visible)
