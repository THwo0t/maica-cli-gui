"""Keep literary source characters separate from Qt's normalized document text."""
import re

from PySide6.QtCore import QSignalBlocker
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QPlainTextEdit


def _tokens(text):
    return re.findall(r'\r\n|[\s\S]', text)


def _raw(tokens):
    return ''.join('\u2029' if token in {'\r\n', '\r', '\n'} else token for token in tokens)


class CanonicalTextEdit(QPlainTextEdit):
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._marks = []
        self._rendering = False
        self._new_command = False
        self._step = 0
        self._history = {}
        self.document().undoCommandAdded.connect(self._command_added)
        self.document().contentsChange.connect(self._changed)
        self.setPlainText(text)

    def canonicalText(self):
        raw = self.document().toRawText()
        endings = {start.position(): text for start, end, text in self._marks
                   if end.position() == start.position() + 1}
        result = []
        position = 0
        for char in raw:
            result.append(endings.get(position, '\n') if char == '\u2029' else char)
            position += len(char.encode('utf-16-le', 'surrogatepass')) // 2
        return ''.join(result)

    def _track_endings(self, text, offset=0):
        # Independent cursor endpoints follow individual edits even when Qt
        # coalesces contentsChange. A diff cannot disambiguate repeated paragraphs.
        for token in _tokens(text):
            if token in {'\r\n', '\r', '\u2029'}:
                start = QTextCursor(self.document())
                start.setPosition(offset)
                end = QTextCursor(self.document())
                end.setPosition(offset + 1)
                end.setKeepPositionOnInsert(True)
                self._marks.append((start, end, token))
            offset += len(_raw([token]).encode('utf-16-le', 'surrogatepass')) // 2

    def setPlainText(self, text):
        with QSignalBlocker(self):
            self._marks = []
            self._rendering = True
            try:
                super().setPlainText(text)
            finally:
                self._rendering = False
            self._track_endings(text)
            self._step = self.document().availableUndoSteps()
            self._history = {self._step: text}
            self._new_command = False
        self.textChanged.emit()

    def clear(self):
        self.setPlainText('')

    def _command_added(self):
        if not self._rendering:
            self._new_command = True
            self._history = {step: text for step, text in self._history.items() if step <= self._step}

    def _changed(self, position, removed, added):
        if self._rendering:
            return
        raw = self.document().toRawText()
        step = self.document().availableUndoSteps()
        restored = self._history.get(step)
        if (not self._new_command and step != self._step and restored is not None
                and _raw(_tokens(restored)) == raw):
            self._marks = []
            self._track_endings(restored)
        self._marks = [(start, end, text) for start, end, text in self._marks
                       if end.position() == start.position() + 1]
        self._step = step
        self._history[step] = self.canonicalText()
        self._new_command = False

    def insertPlainText(self, text):
        cursor = self.textCursor()
        start = cursor.selectionStart()
        # Consumers must see the source endings, not Qt's transient LF view.
        with QSignalBlocker(self):
            self._history = {step: value for step, value in self._history.items() if step <= self._step}
            self._rendering = True
            try:
                super().insertPlainText(text)
            finally:
                self._rendering = False
            self._track_endings(text, start)
            self._step = self.document().availableUndoSteps()
            self._history[self._step] = self.canonicalText()
            self._new_command = False
        self.textChanged.emit()

    def insertFromMimeData(self, source):
        self.insertPlainText(source.text())
