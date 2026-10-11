"""A small explicit shelf of unfinished questions; one Engine owns continuation."""
import uuid
from copy import deepcopy

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QToolButton, QVBoxLayout, QWidget,
)
from return_threads import validate_fields, continuation_prompt
from canonical_text import CanonicalTextEdit


class ReturnThreadsDialog(QDialog):
    storage_requested = Signal(str, dict)
    discuss_requested = Signal()
    stop_requested = Signal()
    write_requested = Signal(dict)
    dictate_requested = Signal()
    discard_dictation_requested = Signal()
    dictation_target_changed = Signal()
    hidden = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('Threads to return to')
        self.resize(900, 650)
        self.items = []
        self.state = None
        self.selected_id = ''
        self.baseline = dict(title='', text='', note='')
        self.pending = ''
        self.pending_action = ''
        self.writing_receipt = None
        self.pending_writing_receipt = None
        self.pending_writing_prefill = None
        self.turn_id = ''
        self.work = None
        self.dictation_phase = ''
        self.context_generation = 0
        layout = QVBoxLayout(self)
        intro = QLabel('Keep a question or shared page, not every conversation. Saving is local; only Continue '
                       'sends the selected original and note. Shared pages retain their fictional purpose. Nothing resumes automatically.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        shelf = QWidget()
        left = QVBoxLayout(shelf)
        left.setContentsMargins(0, 0, 8, 0)
        self.filter = QComboBox()
        self.filter.addItems(['Open threads', 'Closed threads'])
        left.addWidget(self.filter)
        self.list = QListWidget()
        self.list.setMinimumWidth(170)
        left.addWidget(self.list, 1)
        controls = QHBoxLayout()
        self.new_button = QPushButton('New')
        self.reload_button = QPushButton('Reload')
        controls.addWidget(self.new_button)
        controls.addWidget(self.reload_button)
        left.addLayout(controls)
        splitter.addWidget(shelf)
        detail = QWidget()
        right = QVBoxLayout(detail)
        right.setContentsMargins(8, 0, 0, 0)
        self.title = QLineEdit()
        self.title.installEventFilter(self)
        self.title.setPlaceholderText('An optional short title')
        right.addWidget(self.title)
        right.addWidget(QLabel('Original question or passage (up to 2400 characters)'))
        self.source = CanonicalTextEdit()
        self.source.setPlaceholderText('Your question, or the exact words you chose to come back to...')
        right.addWidget(self.source, 2)
        right.addWidget(QLabel('Your saved note (optional)'))
        self.note = CanonicalTextEdit()
        self.note.setMaximumHeight(80)
        right.addWidget(self.note)
        edits = QHBoxLayout()
        self.save_button = QPushButton('Save locally')
        self.close_thread_button = QPushButton('Close thread')
        self.delete_button = QPushButton('Delete')
        for button in (self.save_button, self.close_thread_button, self.delete_button):
            edits.addWidget(button)
        right.addLayout(edits)
        question_row = QHBoxLayout()
        question_row.addWidget(QLabel('Your question now'), 1)
        self.dictate_button = QToolButton()
        self.dictate_button.setObjectName('threadDictation')
        self.dictate_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.dictate_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.dictation_menu = QMenu(self.dictate_button)
        self.discard_dictation_action = self.dictation_menu.addAction(
            'Discard waiting dictation', self.discard_dictation_requested.emit)
        self.dictate_button.setMenu(self.dictation_menu)
        self.dictate_button.clicked.connect(self.dictate_requested)
        question_row.addWidget(self.dictate_button)
        right.addLayout(question_row)
        disclosure = QLabel('Dictation uses configured STT (possibly cloud). Only microphone audio goes to STT; '
                            'review before Continue. Saved words and notes are not sent to STT.')
        disclosure.setWordWrap(True)
        right.addWidget(disclosure)
        self.question = CanonicalTextEdit()
        self.question.setPlaceholderText('What would you like to discuss now? (optional, not saved with the thread)')
        self.question.setMaximumHeight(65)
        right.addWidget(self.question)
        self.reply = QPlainTextEdit()
        self.reply.setReadOnly(True)
        self.reply.setPlaceholderText('Her new thoughts will appear here, separate from the saved original.')
        right.addWidget(self.reply, 1)
        splitter.addWidget(detail)
        splitter.setSizes([230, 630])
        layout.addWidget(splitter, 1)
        self.status = QLabel('Loading the local shelf. No model request or recording starts here.')
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        footer = QHBoxLayout()
        self.continue_button = QPushButton('Continue with Monika')
        self.continue_button.setProperty('btnRole', 'primary')
        self.write_button = QPushButton('Open shared page')
        self.write_button.clicked.connect(self.open_shared_page)
        back = QPushButton('Back to chat')
        footer.addStretch()
        footer.addWidget(self.write_button)
        footer.addWidget(self.continue_button)
        footer.addWidget(back)
        layout.addLayout(footer)
        self.new_button.clicked.connect(lambda: self.new_thread())
        self.reload_button.clicked.connect(lambda: self.request_storage('load'))
        self.save_button.clicked.connect(lambda: self.request_storage('save'))
        self.close_thread_button.clicked.connect(self.toggle_closed)
        self.delete_button.clicked.connect(self.delete_thread)
        self.continue_button.clicked.connect(self.request_discussion)
        back.clicked.connect(self.close)
        self.filter.currentIndexChanged.connect(self.refresh_list)
        self.list.itemClicked.connect(self.select_item)
        self.list.itemActivated.connect(self.select_item)
        for editor in (self.title, self.source, self.note):
            editor.textChanged.connect(self.update_controls)
        self.filter.currentIndexChanged.connect(self.dictation_target_changed)
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
        self.update_controls()

    def fields(self):
        fields = dict(title=self.title.text(), text=self.source.canonicalText(), note=self.note.canonicalText())
        if self.work is not None:
            fields.update(purpose='creative', work=self.work)
        return fields

    def dirty(self):
        return self.fields() != self.baseline

    def dictation_ready(self):
        item = next((item for item in self.items if item['id'] == self.selected_id), None)
        return bool(self.state is not None and item and not item['closed'] and not self.pending and not self.dirty())

    def dictation_identity(self):
        return (self.context_generation, self.selected_id, deepcopy(self.state), deepcopy(self.fields()),
                self.filter.currentIndex())

    def set_dictation_phase(self, phase):
        self.dictation_phase = phase
        self.update_controls()

    def invalidate_dictation(self, *, storage_changed=False):
        if storage_changed:
            self.state = None
        self.context_generation += 1
        self.dictation_target_changed.emit()

    def hideEvent(self, event):
        self.invalidate_dictation()
        self.hidden.emit()
        super().hideEvent(event)

    def composing(self):
        return (any(editor.textCursor().block().layout().preeditAreaText()
                    for editor in (self.source, self.note, self.question))
                or bool(self.title.property('_maica_preedit')))

    def eventFilter(self, obj, event):
        from PySide6.QtCore import QEvent
        if obj is self.title and event.type() == QEvent.Type.InputMethod:
            self.title.setProperty('_maica_preedit', event.preeditString())
        return super().eventFilter(obj, event)

    def can_leave_draft(self):
        if self.composing():
            self.status.setText('Finish composing your text first.')
            return False
        return not self.dirty() or QMessageBox.question(
            self, 'Unsaved thread', 'Discard these unsaved edits? Saved threads are not changed.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def new_thread(self, text='', note='', title='', work=None):
        if self.pending or self.turn_id or not self.can_leave_draft():
            return False
        self.invalidate_dictation()
        self.writing_receipt = None
        self.selected_id = ''
        self.work = deepcopy(work)
        self.source.setReadOnly(work is not None)
        self.baseline = dict(title='', text='', note='')
        self.title.setText(title)
        self.source.setPlainText(text)
        self.note.setPlainText(note)
        self.question.clear()
        self.reply.clear()
        self.refresh_list()
        self.status.setText('An unsaved thread. Save locally before continuing; no text has been sent.')
        return True

    def prepare_writing_save(self, item):
        if self.pending or self.turn_id or self.dictation_phase:
            return False
        if item['id']:
            if item['expected'] != self.state or not any(old['id'] == item['id'] for old in self.items):
                self.status.setText('Saved threads changed. Reopen the original before updating, or Save as new. Your page is unchanged.')
                return False
            if not self.can_leave_draft():
                return False
        elif not self.new_thread(item['text'], item['note'], item['title'], item['work']):
            return False
        receipt = deepcopy(item['receipt'])
        expected = deepcopy(item['expected'] if item['id'] else self.state)
        if (receipt.get('target_id') != item['id']
                or (receipt.get('expected') is not None and receipt['expected'] != expected)):
            self.status.setText('The shared-page save context changed. Your page is unchanged.')
            return False
        # A new unsaved shelf draft gets its database token at preparation time.
        # An Update already owns its source token and must not be retargeted.
        receipt['expected'] = expected
        if item['id']:
            self.writing_receipt = None
            fields = {key: deepcopy(item[key]) for key in ('id', 'title', 'text', 'note', 'purpose', 'work')}
            self.request_storage('save', fields=fields, expected=expected, writing_receipt=receipt)
        else:
            self.writing_receipt = receipt
        return True

    def refresh_list(self):
        self.list.clear()
        for item in self.items:
            if item['closed'] == bool(self.filter.currentIndex()):
                self.list.addItem(item['title'] or item['text'].splitlines()[0][:70])
                entry = self.list.item(self.list.count() - 1)
                entry.setData(Qt.ItemDataRole.UserRole, item['id'])
                if item['id'] == self.selected_id:
                    self.list.setCurrentItem(entry)
        self.update_controls()

    def select_item(self, entry):
        identifier = entry.data(Qt.ItemDataRole.UserRole)
        if identifier == self.selected_id:
            return
        if self.pending or self.turn_id or not self.can_leave_draft():
            self.refresh_list()
            return
        self.load_item(identifier)

    def load_item(self, identifier):
        item = next((item for item in self.items if item['id'] == identifier), None)
        if item is None:
            return
        self.invalidate_dictation()
        self.writing_receipt = None
        self.selected_id = identifier
        self.work = deepcopy(item.get('work'))
        self.source.setReadOnly(self.work is not None)
        self.baseline = {key: item[key] for key in ('title', 'text', 'note')}
        if self.work is not None:
            self.baseline.update(purpose='creative', work=self.work)
        self.title.setText(item['title'])
        self.source.setPlainText(item['text'])
        self.note.setPlainText(item['note'])
        self.question.clear()
        self.reply.clear()
        self.status.setText('Saved original and note. Continue deliberately, or leave this thread for another day.')
        self.refresh_list()

    def update_controls(self):
        busy = bool(self.pending or self.turn_id)
        reviewing = bool(self.dictation_phase)
        capturing = self.dictation_phase in {'connecting', 'listening', 'finalizing'}
        for widget in (self.title, self.source, self.note, self.question, self.list, self.filter,
                       self.new_button, self.reload_button):
            widget.setEnabled(not busy)
        self.question.setReadOnly(busy or capturing)
        self.reload_button.setEnabled(not busy and not reviewing)
        self.save_button.setEnabled(not busy and not reviewing and self.state is not None)
        item = next((item for item in self.items if item['id'] == self.selected_id), None)
        self.close_thread_button.setText('Reopen thread' if item and item['closed'] else 'Close thread')
        self.close_thread_button.setEnabled(not busy and not reviewing and item is not None)
        self.delete_button.setEnabled(not busy and not reviewing and item is not None)
        self.continue_button.setEnabled(bool(self.turn_id) or (not busy and not reviewing and self.state is not None
                                                             and item is not None and not item['closed']))
        self.continue_button.setText('Stop reply' if self.turn_id else 'Continue with Monika')
        self.write_button.setVisible(self.work is not None)
        self.write_button.setEnabled(not busy and not reviewing and self.state is not None and item is not None)
        self.dictate_button.setEnabled(not busy and self.dictation_phase != 'finalizing'
                                       and (reviewing or self.dictation_ready()))
        self.dictate_button.setText('Finishing...' if self.dictation_phase == 'finalizing'
                                   else 'Finish dictation' if capturing
                                   else 'Insert dictation' if self.dictation_phase == 'pending'
                                   else 'Dictate question')
        self.discard_dictation_action.setEnabled(self.dictation_phase == 'pending')
        self.dictation_target_changed.emit()

    def request_storage(self, action, *, fields=None, expected=None, writing_receipt=None):
        if self.pending or self.turn_id:
            return
        if self.dictation_phase:
            self.status.setText('Finish dictation and insert or discard waiting words before changing saved threads.')
            return
        if self.composing():
            self.status.setText('Finish composing your text before changing this thread.')
            return
        fields = deepcopy(fields) if fields is not None else {**self.fields(), 'id': self.selected_id}
        expected = deepcopy(expected if expected is not None else self.state)
        if action != 'load':
            try:
                validate_fields(fields)
            except ValueError as exc:
                self.status.setText(str(exc))
                return
            if action != 'save' and self.dirty():
                self.status.setText('Save your edits before closing or deleting this thread.')
                return
        self.pending = str(uuid.uuid4())
        self.pending_action = action
        candidate = deepcopy(writing_receipt if writing_receipt is not None else self.writing_receipt)
        matches = (action == 'save' and candidate
                   and candidate.get('target_id') == fields.get('id', '')
                   and candidate.get('expected') == expected
                   and candidate.get('title') == fields.get('title')
                   and candidate.get('work') == fields.get('work'))
        self.pending_writing_receipt = dict(candidate, request_id=self.pending) if matches else None
        self.status.setText('Reading the local shelf...' if action == 'load' else 'Applying this local change...')
        self.update_controls()
        self.storage_requested.emit(action, dict(request_id=self.pending, fields=fields, expected=expected))

    def accept_storage(self, result):
        if not self.pending or result.get('request_id') != self.pending:
            return
        self.pending = ''
        self.pending_action = ''
        self.pending_writing_receipt = None
        if result.get('action') == 'load':
            self.writing_receipt = None
        if result.get('ok'):
            dirty = self.dirty()
            question, reply = self.question.canonicalText(), self.reply.toPlainText()
            self.items, self.state = result['items'], result['state']
            if result.get('action') != 'load':
                identifier = result.get('selected_id', '')
                if identifier:
                    self.load_item(identifier)
                    item = next(item for item in self.items if item['id'] == identifier)
                    self.filter.setCurrentIndex(int(item['closed']))
                else:
                    self.selected_id = ''
                    self.work = None
                    self.source.setReadOnly(False)
                    self.baseline = dict(title='', text='', note='')
                    self.title.clear()
                    self.source.clear()
                    self.note.clear()
                    self.question.clear()
                    self.reply.clear()
                self.status.setText('Saved locally. No model request or factual memory was created.')
            else:
                if self.selected_id and not any(item['id'] == self.selected_id for item in self.items):
                    self.selected_id = ''
                    self.baseline = dict(title='', text='', note='')
                elif self.selected_id and not dirty:
                    self.load_item(self.selected_id)
                self.status.setText('Shelf reloaded; your draft is unchanged. Review edits before saving.')
            if result.get('action') != 'delete':
                self.question.setPlainText(question)
                self.reply.setPlainText(reply)
            self.refresh_list()
        else:
            self.status.setText(str(result.get('error') or 'Could not update the local shelf. Your draft is unchanged.'))
        self.update_controls()

    def open_shared_page(self):
        if self.pending or self.turn_id or self.dictation_phase or self.composing() or self.dirty():
            self.status.setText('Save your edits and finish composing before opening this work.')
            return
        item = next((item for item in self.items if item['id'] == self.selected_id), None)
        if item and item.get('purpose') == 'creative':
            self.write_requested.emit(item)

    def toggle_closed(self):
        item = next((item for item in self.items if item['id'] == self.selected_id), None)
        if item:
            self.request_storage('reopen' if item['closed'] else 'close')

    def delete_thread(self):
        if self.composing() or self.pending or self.turn_id or self.dictation_phase:
            return
        if QMessageBox.question(self, 'Delete saved thread', 'Remove this thread from the local shelf? '
                                'Existing chat history and memories are not deleted.',
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.request_storage('delete')

    def prompt(self, language):
        if self.dictation_phase or self.composing():
            raise ValueError('Finish dictation and composing, then review the question before continuing.')
        if self.state is None:
            raise ValueError('Reload the local shelf before continuing. Your question is unchanged.')
        item = next((item for item in self.items if item['id'] == self.selected_id), None)
        if not item or item['closed'] or self.dirty():
            raise ValueError('Save your edits and choose an open thread before continuing.')
        return continuation_prompt(item, self.question.canonicalText(), language)

    def request_discussion(self):
        if self.turn_id:
            self.stop_requested.emit()
        elif self.dictation_phase:
            self.status.setText('Finish dictation and review or discard the waiting question before continuing.')
        elif self.composing():
            self.status.setText('Finish composing your text before continuing.')
        elif not self.pending:
            self.discuss_requested.emit()

    def begin_discussion(self, turn_id):
        self.turn_id = turn_id
        self.update_controls()
        self.status.setText('Continuing only this selected thread. The final reply also appears in main chat.')

    def accept_result(self, result):
        if not self.turn_id or result.get('turn_id') != self.turn_id:
            return
        self.turn_id = ''
        self.update_controls()
        if result.get('ok'):
            self.reply.setPlainText(str(result.get('text') or ''))
            self.status.setText('Her new thoughts are separate from the original. Close the thread only when you choose.')
        else:
            self.status.setText('Discussion stopped or failed; your saved original and current question are unchanged.')
