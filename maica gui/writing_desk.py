"""Session-local shared writing, with explicit requests and attributed adoption."""
from copy import deepcopy

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout, QWidget,
)
from creative_writing import checked_parts, format_work, writing_prompt
from canonical_text import CanonicalTextEdit


class WritingDesk(QWidget):
    discuss_requested = Signal()
    stop_requested = Signal()
    page_requested = Signal(str)
    keep_requested = Signal(dict)
    read_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts = []
        self.turn_id = ''
        self.editing = None
        self.original_proposal = ''
        self.proposal_mode = ''
        self.saved = ('', [])
        self.reading = False
        layout = QVBoxLayout(self)
        intro = QLabel('Make a little page together. Your approved words stay on the left; her next idea waits '
                       'on the right. Nothing is sent until you invite her.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.title = QLineEdit()
        self.title.setPlaceholderText('A title, if you like')
        self.title.setMaxLength(100)
        self.title.installEventFilter(self)
        layout.addWidget(self.title)
        split = QSplitter(Qt.Orientation.Horizontal)
        left, right = QWidget(), QWidget()
        work, proposal = QVBoxLayout(left), QVBoxLayout(right)
        work.setContentsMargins(0, 0, 8, 0)
        proposal.setContentsMargins(8, 0, 0, 0)
        work.addWidget(QLabel('Approved page - choose a fragment to revise'))
        self.fragments = QListWidget()
        self.fragments.setMaximumHeight(110)
        work.addWidget(self.fragments)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setPlaceholderText('Your shared page will grow here, with both authors visible.')
        work.addWidget(self.preview, 2)
        self.draft = CanonicalTextEdit()
        self.draft.setPlaceholderText('Your next fragment, or a revision of the selected fragment...')
        self.draft.setMaximumHeight(110)
        work.addWidget(self.draft)
        edits = QHBoxLayout()
        self.add_button = QPushButton('Add your fragment')
        self.new_button = QPushButton('New fragment')
        self.remove_button = QPushButton('Remove fragment')
        for button in (self.add_button, self.new_button, self.remove_button):
            edits.addWidget(button)
        work.addLayout(edits)
        self.mode = QComboBox()
        self.mode.addItem('Invite a contribution', 'contribute')
        self.mode.addItem('Discuss the writing', 'discuss')
        proposal.addWidget(self.mode)
        self.direction = CanonicalTextEdit()
        self.direction.setPlaceholderText('An invitation or question. You can also invite her to begin.')
        self.direction.setMaximumHeight(110)
        proposal.addWidget(self.direction)
        proposal.addWidget(QLabel('Monika\'s proposal - not part of the page yet'))
        self.proposal = CanonicalTextEdit()
        self.proposal.setPlaceholderText('A validated final reply appears here. Edit it before adopting, if you like.')
        for editor in (self.preview, self.draft, self.proposal):
            editor.setFont(QFont('Noto Serif', 12))
        proposal.addWidget(self.proposal, 1)
        choices = QHBoxLayout()
        self.adopt_button = QPushButton('Adopt proposal')
        self.discard_button = QPushButton('Discard proposal')
        choices.addWidget(self.adopt_button)
        choices.addWidget(self.discard_button)
        proposal.addLayout(choices)
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([520, 380])
        layout.addWidget(split, 1)
        self.status = QLabel('Local draft for this app session. Save to a thread or export to keep it after closing the app.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.reset_button = QPushButton('New page')
        self.keep_button = QPushButton('Keep for later')
        self.page_button = QPushButton('Make Pressed Page')
        self.read_button = QPushButton('Read page')
        self.ask_button = QPushButton('Invite Monika')
        self.ask_button.setProperty('btnRole', 'primary')
        for button in (self.reset_button, self.keep_button, self.page_button, self.read_button):
            footer.addWidget(button)
        footer.addStretch()
        footer.addWidget(self.ask_button)
        layout.addLayout(footer)
        self.add_button.clicked.connect(self.add_fragment)
        self.new_button.clicked.connect(self.new_fragment)
        self.remove_button.clicked.connect(self.remove_fragment)
        self.fragments.itemClicked.connect(self.select_fragment)
        self.adopt_button.clicked.connect(self.adopt)
        self.discard_button.clicked.connect(self.discard_proposal)
        self.reset_button.clicked.connect(self.reset)
        self.ask_button.clicked.connect(self.ask)
        self.keep_button.clicked.connect(self.keep)
        self.page_button.clicked.connect(lambda: self.with_work(self.page_requested.emit))
        self.read_button.clicked.connect(self.read)
        self.proposal.textChanged.connect(self.update_controls)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.refresh()

    def eventFilter(self, obj, event):
        if obj is self.title and event.type() == QEvent.Type.InputMethod:
            self.title.setProperty('_maica_preedit', event.preeditString())
        return super().eventFilter(obj, event)

    def composing(self):
        return (bool(self.title.property('_maica_preedit')) or any(
            editor.textCursor().block().layout().preeditAreaText()
            for editor in (self.draft, self.direction, self.proposal)))

    def pending_draft(self):
        text = self.draft.canonicalText()
        return text != self.parts[self.editing]['text'] if self.editing is not None else bool(text)

    def dirty(self):
        return ((self.title.text(), self.parts) != self.saved or self.pending_draft()
                or bool(self.proposal.canonicalText() and self.proposal_mode == 'contribute'))

    def confirmed_discard(self):
        if self.composing():
            self.status.setText('Finish composing your text first.')
            return False
        return not self.dirty() or QMessageBox.question(
            self, 'Unsaved shared page', 'Discard unsaved work and proposals? Export or keep the page first to preserve it.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def refresh(self):
        self.fragments.clear()
        for index, part in enumerate(self.parts):
            author = 'You' if part['author'] == 'you' else 'Monika'
            self.fragments.addItem(author + (' (edited)' if part['edited'] else '') + ': ' + part['text'].splitlines()[0][:55])
            self.fragments.item(index).setData(Qt.ItemDataRole.UserRole, index)
        self.preview.setPlainText(format_work(self.parts))
        self.update_controls()

    def update_controls(self):
        busy = bool(self.turn_id)
        for widget in (self.title, self.fragments, self.draft, self.direction, self.mode,
                       self.new_button, self.add_button, self.reset_button, self.discard_button):
            widget.setEnabled(not busy)
        self.proposal.setReadOnly(busy)
        self.remove_button.setEnabled(not busy and self.editing is not None)
        self.adopt_button.setEnabled(not busy and bool(self.original_proposal)
                                     and self.proposal_mode == 'contribute' and bool(self.proposal.canonicalText().strip()))
        for button in (self.keep_button, self.page_button, self.read_button):
            button.setEnabled(not busy and bool(self.parts))
        self.ask_button.setText('Stop reply' if busy else 'Invite Monika')
        self.add_button.setText('Apply revision' if self.editing is not None else 'Add your fragment')
        self.read_button.setText('Stop reading' if self.reading else 'Read page')

    def add_fragment(self):
        if self.turn_id or self.composing():
            return
        parts = deepcopy(self.parts)
        text = self.draft.canonicalText()
        if self.editing is None:
            parts.append(dict(author='you', text=text, edited=False))
        else:
            part = parts[self.editing]
            part['edited'] |= part['author'] == 'monika' and part['text'] != text
            part['text'] = text
        try:
            checked_parts(parts)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.parts, self.editing = parts, None
        self.draft.clear()
        self.refresh()
        self.status.setText('Updated locally. No model request, factual memory or affection change.')

    def new_fragment(self):
        if self.turn_id or self.composing():
            return
        if self.pending_draft() and QMessageBox.question(
            self, 'Unapplied fragment', 'Discard this unapplied fragment?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.editing = None
        self.draft.clear()
        self.update_controls()

    def select_fragment(self, item):
        if self.turn_id or self.composing():
            return
        if self.pending_draft():
            self.status.setText('Apply your fragment, or choose New fragment to discard it before revising another.')
            return
        self.editing = item.data(Qt.ItemDataRole.UserRole)
        self.draft.setPlainText(self.parts[self.editing]['text'])
        self.update_controls()

    def remove_fragment(self):
        if self.turn_id or self.composing() or self.editing is None:
            return
        del self.parts[self.editing]
        self.editing = None
        self.draft.clear()
        self.refresh()

    def prompt(self, language):
        if self.composing() or self.pending_draft():
            raise ValueError('Finish composing and apply your fragment first. It will not be sent silently.')
        return writing_prompt(format_work(self.parts), self.direction.canonicalText(), self.title.text(),
                              language, self.mode.currentData())

    def ask(self):
        if self.turn_id:
            self.stop_requested.emit()
        elif self.original_proposal and self.proposal_mode == 'contribute':
            self.status.setText('Adopt or discard this proposal before inviting another. Your text is unchanged.')
        else:
            self.discuss_requested.emit()

    def begin_discussion(self, turn_id):
        self.original_proposal = ''
        self.proposal.clear()
        self.turn_id = turn_id
        self.proposal_mode = self.mode.currentData()
        self.status.setText('Waiting for a validated final proposal. Nothing will be adopted automatically.')
        self.update_controls()

    def accept_result(self, result):
        if not self.turn_id or result.get('turn_id') != self.turn_id:
            return
        self.turn_id = ''
        if result.get('ok'):
            self.original_proposal = str(result.get('text') or '')
            self.proposal.setPlainText(self.original_proposal)
            self.status.setText('Her proposal is separate. Adopt, edit or discard it; discussion is not added to the work.')
        else:
            self.status.setText('Stopped or failed. Your approved page and unapplied fragment are unchanged.')
        self.update_controls()

    def adopt(self):
        if not self.adopt_button.isEnabled() or self.composing():
            return
        text = self.proposal.canonicalText()
        parts = [*self.parts, dict(author='monika', text=text, edited=text != self.original_proposal)]
        try:
            checked_parts(parts)
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.parts = parts
        self.discard_proposal()
        self.refresh()
        self.status.setText('Adopted locally with attribution. Save or export when you want to keep the page.')

    def discard_proposal(self):
        if self.turn_id or self.composing():
            return
        self.original_proposal = self.proposal_mode = ''
        self.proposal.clear()
        self.update_controls()

    def with_work(self, callback):
        if self.turn_id or self.composing() or self.pending_draft():
            self.status.setText('Finish composing and apply your fragment first.')
            return
        if self.parts:
            callback(format_work(self.parts))

    def keep(self):
        self.with_work(lambda text: self.keep_requested.emit(dict(
            title=self.title.text(), text=text, note='', purpose='creative', work=deepcopy(self.parts))))

    def read(self):
        if self.reading:
            self.stop_requested.emit()
        else:
            self.with_work(self.read_requested.emit)

    def mark_saved(self, text, title):
        if text == format_work(self.parts) and title == self.title.text():
            self.saved = (title, deepcopy(self.parts))
            self.status.setText('Approved page preserved. Unapplied drafts and proposals still need your choice.')

    def reset(self):
        if self.turn_id or not self.confirmed_discard():
            return
        self.parts, self.editing, self.saved = [], None, ('', [])
        self.title.clear()
        self.draft.clear()
        self.direction.clear()
        self.discard_proposal()
        self.refresh()

    def restore(self, item):
        checked_parts(item['work'])
        if self.turn_id or not self.confirmed_discard():
            return False
        self.parts, self.editing = deepcopy(item['work']), None
        self.title.setText(item['title'])
        self.draft.clear()
        self.direction.setPlainText(item['note'])
        self.discard_proposal()
        self.saved = (item['title'], deepcopy(self.parts))
        self.refresh()
        return True
