"""Explicit, window-local voice gestures; no global keyboard or microphone hook."""
from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QWidget


def _is_webengine_descendant(widget):
    cur = widget
    while cur is not None:
        if any(('WebEngine' in cls.__name__ or 'Quick' in cls.__name__) for cls in type(cur).__mro__):
            return True
        cur = cur.parentWidget()
    return False


class HoldToTalk(QObject):
    changed = Signal()

    def __init__(self, owner, button, begin, finish, cancel, click):
        super().__init__(owner)
        self.owner, self.button = owner, button
        self.begin, self.finish, self.cancel, self.click = begin, finish, cancel, click
        self.button_mode = False
        self.generation = None
        self.source = ''
        self.closed = False
        self._watched: set[QWidget] = set()
        button.clicked.disconnect(click)
        button.clicked.connect(self._clicked)
        button.pressed.connect(self._pressed)
        button.released.connect(lambda: self.release('button'))
        # Avoid QApplication.installEventFilter: PySide6 6.12 crashes wrapping
        # internal QtQuick/Chromium objects inside sendThroughApplicationEventFilters.
        self._watch(self.owner)
        self._watch(self.button)
        self._watch(getattr(self.owner, 'input_box', None))
        app = QApplication.instance()
        if app is not None:
            focused = app.focusWidget()
            if isinstance(focused, QWidget) and focused.window() is self.owner:
                self._watch(focused)
            app.focusChanged.connect(self._on_focus_changed)
            app.applicationStateChanged.connect(self._on_app_state_changed)

    def _watch(self, widget):
        if (self.closed or not isinstance(widget, QWidget)
                or widget in self._watched or _is_webengine_descendant(widget)):
            return
        self._watched.add(widget)
        widget.installEventFilter(self)
        widget.destroyed.connect(lambda *_args, w=widget: self._watched.discard(w))

    def _on_focus_changed(self, _old, new):
        if not self.closed and isinstance(new, QWidget) and new.window() is self.owner:
            self._watch(new)

    def _on_app_state_changed(self, state):
        if state != Qt.ApplicationState.ApplicationActive:
            self.abandon()

    @property
    def held(self):
        return self.generation is not None

    def set_button_mode(self, enabled):
        self.abandon()
        self.button_mode = bool(enabled)
        self.changed.emit()

    def _clicked(self):
        if not self.closed and (not self.button_mode or (
                not self.held and self.owner.voice_input.busy
                and self.owner.voice_input.phase != 'finalizing')):
            self.click()

    def _pressed(self):
        if self.button_mode:
            self.press('button')

    def press(self, source):
        if self.closed or self.held:
            return
        generation = self.begin()
        if generation is not None:
            self.generation, self.source = generation, source
            self.changed.emit()

    def retire(self):
        self.generation, self.source = None, ''

    def release(self, source):
        if self.held and self.source == source:
            generation = self.generation
            self.retire()
            self.finish(generation)
            self.changed.emit()

    def abandon(self):
        if self.held:
            generation = self.generation
            self.retire()
            self.cancel(generation)
            self.changed.emit()

    def eventFilter(self, watched, event):
        kind = event.type()
        if ((watched is self.owner and kind in {QEvent.Type.WindowDeactivate, QEvent.Type.Hide})
                or kind == QEvent.Type.ApplicationDeactivate):
            self.abandon()
        elif kind == QEvent.Type.MouseButtonRelease and watched is self.button:
            # Qt may release outside the button without emitting clicked/released.
            if event.button() == Qt.MouseButton.LeftButton:
                self.release('button')
        elif kind in {QEvent.Type.KeyPress, QEvent.Type.KeyRelease} and event.key() == Qt.Key.Key_F8:
            if kind == QEvent.Type.KeyRelease and self.source == 'key':
                if not event.isAutoRepeat():
                    self.release('key')
                return True
            if (isinstance(watched, QWidget) and watched.window() is self.owner
                    and QApplication.activeWindow() is self.owner
                    and QApplication.activePopupWidget() is None
                    and QApplication.activeModalWidget() is None
                    and event.modifiers() == Qt.KeyboardModifier.NoModifier):
                if kind == QEvent.Type.KeyPress and not event.isAutoRepeat():
                    self.press('key')
                return True
        return False

    def close(self):
        self.closed = True
        self.abandon()
        app = QApplication.instance()
        if app is not None:
            for signal, slot in (
                (app.focusChanged, self._on_focus_changed),
                (app.applicationStateChanged, self._on_app_state_changed),
            ):
                try:
                    signal.disconnect(slot)
                except (RuntimeError, TypeError):
                    pass
        for widget in list(self._watched):
            try:
                widget.removeEventFilter(self)
            except RuntimeError:
                pass
        self._watched.clear()
