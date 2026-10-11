"""Session-local shared writing, with explicit requests and attributed adoption."""
from copy import deepcopy
import uuid

from PySide6.QtCore import QEvent, QItemSelectionModel, QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
    QMenu, QPlainTextEdit, QPushButton, QSplitter, QToolButton, QVBoxLayout, QWidget,
)
from creative_writing import checked_parts, format_work, writing_prompt
from canonical_text import CanonicalTextEdit


class FragmentList(QListWidget):
    def __init__(self, desk):
        super().__init__(desk)
        self.desk = desk

    def selectionCommand(self, index, event=None):
        desk = self.desk
        if desk.turn_id or desk.dictation_phase or desk.composing() or desk.pending_draft():
            # Refuse before Qt applies selection; restoring currentRow in its
            # change signal is too early to prevent a later mouse/key highlight.
            return QItemSelectionModel.SelectionFlag.NoUpdate
        return super().selectionCommand(index, event)


class WritingDesk(QWidget):
    discuss_requested = Signal()
    stop_requested = Signal()
    page_requested = Signal(str)
    keep_requested = Signal(dict)
    read_requested = Signal(str)
    pause_requested = Signal()
    dictate_requested = Signal()
    discard_dictation_requested = Signal()
    dictation_target_changed = Signal()
    hidden = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.parts = []
        self.turn_id = ''
        self.editing = None
        self.original_proposal = ''
        self.proposal_mode = ''
        self.revision_target = None
        self.work_generation = 0
        self.page_id = str(uuid.uuid4())
        self.source_thread = None
        self.saved = ('', [])
        self.reading = False
        self.reading_paused = False
        self.reading_source = 'Write page'
        self.dictation_phase = ''
        layout = QVBoxLayout(self)
        intro = QLabel('Make a little page together. Your approved words stay on the left; her next idea waits '
                       'on the right. Only an invitation sends a dialogue request.')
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
        self.fragments = FragmentList(self)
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
        voice = QHBoxLayout()
        hint = QLabel('Dictation sends audio to configured STT (possibly cloud); words stay an unapplied draft.')
        hint.setWordWrap(True)
        voice.addWidget(hint, 1)
        self.dictate_button = QToolButton()
        self.dictate_button.setObjectName('writingDictation')
        self.dictate_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.dictate_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.dictation_menu = QMenu(self.dictate_button)
        self.discard_dictation_action = self.dictation_menu.addAction('Discard waiting dictation', self.discard_dictation_requested.emit)
        self.dictate_button.setMenu(self.dictation_menu)
        self.dictate_button.clicked.connect(self.dictate_requested)
        voice.addWidget(self.dictate_button)
        work.addLayout(voice)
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
        self.mode.addItem('Revise selected fragment', 'revise')
        proposal.addWidget(self.mode)
        self.revision_hint = QLabel()
        self.revision_hint.setWordWrap(True)
        self.revision_hint.setTextFormat(Qt.TextFormat.PlainText)
        proposal.addWidget(self.revision_hint)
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
        self.keep_button = QToolButton()
        self.keep_button.setObjectName('writingSave')
        self.keep_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.keep_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.save_menu = QMenu(self.keep_button)
        self.save_menu.addAction('Save as new', lambda: self.keep(save_as_new=True))
        self.page_button = QPushButton('Make Pressed Page')
        self.read_button = QPushButton('Read page')
        self.stop_read_button = QPushButton('Stop')
        self.stop_read_button.clicked.connect(self.stop_requested.emit)
        self.stop_read_button.hide()
        self.read_button.setToolTip('Pause keeps the submitted page and audio. Already started synthesis may continue.')
        self.ask_button = QPushButton('Invite Monika')
        self.ask_button.setProperty('btnRole', 'primary')
        for button in (self.reset_button, self.keep_button, self.page_button, self.read_button, self.stop_read_button):
            footer.addWidget(button)
        footer.addStretch()
        footer.addWidget(self.ask_button)
        layout.addLayout(footer)
        self.add_button.clicked.connect(self.add_fragment)
        self.new_button.clicked.connect(self.new_fragment)
        self.remove_button.clicked.connect(self.remove_fragment)
        self.fragments.currentItemChanged.connect(
            lambda item, previous: self.select_fragment(item) if item is not None else None)
        self.fragments.itemSelectionChanged.connect(self.update_controls)
        self.adopt_button.clicked.connect(self.adopt)
        self.discard_button.clicked.connect(self.discard_proposal)
        self.reset_button.clicked.connect(self.reset)
        self.ask_button.clicked.connect(self.ask)
        self.keep_button.clicked.connect(lambda: self.keep())
        self.page_button.clicked.connect(lambda: self.with_work(self.page_requested.emit))
        self.read_button.clicked.connect(self.read)
        self.proposal.textChanged.connect(self.update_controls)
        self.mode.currentIndexChanged.connect(self.update_controls)
        self.draft.textChanged.connect(self.update_controls)
        self.title.textChanged.connect(self.update_controls)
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
        part = self.selected_part()
        return text != part['text'] if part is not None else bool(text)

    def dictation_identity(self):
        return (self.page_id, self.work_generation, self.editing, self.fragments.currentRow(),
                tuple(item.data(Qt.ItemDataRole.UserRole) for item in self.fragments.selectedItems()))

    def set_dictation_phase(self, phase):
        self.dictation_phase = phase
        self.update_controls()

    def hideEvent(self, event):
        self.hidden.emit()
        super().hideEvent(event)

    def selected_part(self):
        return (self.parts[self.editing] if self.editing is not None
                and 0 <= self.editing < len(self.parts) else None)

    def selection_matches(self):
        items = self.fragments.selectedItems()
        return (self.selected_part() is not None and self.fragments.currentRow() == self.editing
                and len(items) == 1 and self.fragments.row(items[0]) == self.editing
                and items[0].data(Qt.ItemDataRole.UserRole) == self.editing)

    def revision_matches(self):
        target = self.revision_target
        return (target is not None and self.selection_matches() and self.work_generation == target['generation']
                and self.editing == target['index'] and self.parts == target['parts']
                and self.title.text() == target['title'])

    def proposed_parts(self):
        text = self.proposal.canonicalText()
        part = dict(author='monika', text=text, edited=text != self.original_proposal)
        if self.proposal_mode == 'revise':
            if not self.revision_matches():
                raise ValueError('The target or page changed. Keep this proposal, or discard it and request a new rewrite.')
            if self.pending_draft():
                raise ValueError('Apply or discard your unapplied fragment before replacing it.')
            parts = deepcopy(self.parts)
            parts[self.revision_target['index']] = part
        else:
            parts = [*self.parts, part]
        return checked_parts(parts)

    def dirty(self):
        return ((self.title.text(), self.parts) != self.saved or self.pending_draft()
                or self.dictation_phase == 'pending'
                or bool(self.proposal.canonicalText() and self.proposal_mode in {'contribute', 'revise'}))

    def confirmed_discard(self):
        if self.composing():
            self.status.setText('Finish composing your text first.')
            return False
        return not self.dirty() or QMessageBox.question(
            self, 'Unsaved shared page', 'Discard unsaved work and proposals? Export or keep the page first to preserve it.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    def refresh(self):
        with QSignalBlocker(self.fragments):
            self.fragments.clear()
            for index, part in enumerate(self.parts):
                author = 'You' if part['author'] == 'you' else 'Monika'
                self.fragments.addItem(author + (' (edited)' if part['edited'] else '') + ': ' + part['text'].splitlines()[0][:55])
                self.fragments.item(index).setData(Qt.ItemDataRole.UserRole, index)
            if self.selected_part() is not None:
                self.fragments.setCurrentRow(self.editing, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.preview.setPlainText(format_work(self.parts))
        self.update_controls()

    def update_controls(self):
        busy = bool(self.turn_id)
        capturing = self.dictation_phase in {'connecting', 'listening', 'finalizing'}
        reviewing = bool(self.dictation_phase)
        for widget in (self.title, self.fragments, self.draft, self.direction, self.mode,
                       self.new_button, self.add_button, self.reset_button, self.discard_button):
            widget.setEnabled(not busy)
        for widget in (self.title, self.fragments, self.direction, self.mode, self.new_button, self.discard_button):
            widget.setEnabled(not busy and not capturing)
        self.draft.setReadOnly(capturing)
        self.add_button.setEnabled(not busy and not reviewing)
        self.proposal.setReadOnly(busy)
        self.remove_button.setEnabled(not busy and not reviewing and self.selection_matches())
        reason = ''
        try:
            self.proposed_parts()
        except ValueError as exc:
            reason = str(exc)
        self.adopt_button.setEnabled(not busy and not reviewing and bool(self.original_proposal) and not reason
                                     and self.proposal_mode in {'contribute', 'revise'}
                                     and self.mode.currentData() == self.proposal_mode)
        self.adopt_button.setToolTip(reason)
        revising = self.proposal_mode == 'revise' or self.mode.currentData() == 'revise'
        self.adopt_button.setText('Replace selected fragment' if self.proposal_mode == 'revise' else 'Adopt proposal')
        self.revision_hint.setVisible(revising)
        if revising:
            target = self.revision_target
            index = target['index'] if target else self.editing
            source = target['parts'][index] if target else self.selected_part()
            if source is None:
                hint = 'Select an approved fragment on the left, then give a rewrite direction.'
            else:
                author = 'You' if source['author'] == 'you' else 'Monika'
                hint = (f'Rewrite fragment {index + 1} ({author}). Original stays on the left. '
                        'Replacing credits this version to Monika; edited means your changes to her proposal.')
                if target and not self.revision_matches():
                    hint += ' Target changed: replacement is blocked.'
            self.revision_hint.setText(hint)
        for button in (self.keep_button, self.page_button, self.read_button):
            button.setEnabled(not busy and not reviewing and bool(self.parts))
        self.keep_button.setText('Update saved page' if self.source_thread else 'Keep for later')
        self.keep_button.setMenu(self.save_menu if self.source_thread else None)
        self.keep_button.setToolTip('Update the original saved thread, or use the arrow to save a separate new work.'
                                   if self.source_thread else 'Review a new thread and choose Save locally.')
        self.ask_button.setText('Stop reply' if busy else 'Invite Monika')
        self.ask_button.setEnabled(busy or not reviewing)
        self.dictate_button.setEnabled(not busy and self.dictation_phase != 'finalizing')
        self.dictate_button.setText('Finishing...' if self.dictation_phase == 'finalizing'
                                   else 'Finish dictation' if capturing
                                   else 'Insert dictation' if self.dictation_phase == 'pending'
                                   else 'Dictate fragment')
        self.discard_dictation_action.setEnabled(self.dictation_phase == 'pending')
        self.add_button.setText('Apply revision' if self.editing is not None else 'Add your fragment')
        self.read_button.setEnabled(self.reading or (not busy and not reviewing and bool(self.parts)))
        source = self.reading_source
        verb = 'Continue' if self.reading_paused else 'Pause'
        self.read_button.setText(f'{verb} {source.split()[0]}' if self.reading else 'Read page')
        self.read_button.setToolTip(
            f'{verb} the {source} submitted when narration started. '
            'Edits and the other tab do not replace that text or audio.' if self.reading else
            'Read the approved page. Unapplied drafts and proposals are not narrated.')
        self.stop_read_button.setVisible(self.reading)
        self.dictation_target_changed.emit()

    def add_fragment(self):
        if self.turn_id or self.dictation_phase or self.composing():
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
        self.work_generation += int(parts != self.parts)
        self.parts, self.editing = parts, None
        self.draft.clear()
        self.refresh()
        self.status.setText('Updated locally. No model request, factual memory or affection change.')

    def new_fragment(self):
        if self.turn_id or self.dictation_phase or self.composing():
            return
        if self.pending_draft() and QMessageBox.question(
            self, 'Unapplied fragment', 'Discard this unapplied fragment?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.editing = None
        with QSignalBlocker(self.fragments):
            self.fragments.setCurrentRow(-1, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.draft.clear()
        self.update_controls()

    def select_fragment(self, item):
        if self.turn_id or self.dictation_phase or self.composing() or self.pending_draft():
            with QSignalBlocker(self.fragments):
                self.fragments.setCurrentRow(self.editing if self.editing is not None else -1,
                                             QItemSelectionModel.SelectionFlag.ClearAndSelect)
            if self.pending_draft():
                self.status.setText('Apply your fragment, or choose New fragment to discard it before revising another.')
            return
        self.editing = item.data(Qt.ItemDataRole.UserRole)
        with QSignalBlocker(self.fragments):
            self.fragments.setCurrentRow(self.editing, QItemSelectionModel.SelectionFlag.ClearAndSelect)
        self.draft.setPlainText(self.parts[self.editing]['text'])
        self.update_controls()

    def remove_fragment(self):
        if self.turn_id or self.dictation_phase or self.composing() or not self.selection_matches():
            return
        del self.parts[self.editing]
        self.work_generation += 1
        self.editing = None
        self.draft.clear()
        self.refresh()

    def prompt(self, language):
        if self.dictation_phase or self.composing() or self.pending_draft():
            raise ValueError('Finish composing and apply your fragment first. It will not be sent silently.')
        mode = self.mode.currentData()
        if mode == 'revise' and not self.selection_matches():
            raise ValueError('Select an approved fragment to revise.')
        revision = dict(index=self.editing, part=self.selected_part()) if mode == 'revise' else None
        return writing_prompt(format_work(self.parts), self.direction.canonicalText(), self.title.text(),
                              language, mode, revision)

    def ask(self):
        if self.turn_id:
            self.stop_requested.emit()
        elif self.dictation_phase:
            self.status.setText('Finish or discard dictation, then review and apply your fragment first.')
        elif self.original_proposal and self.proposal_mode in {'contribute', 'revise'}:
            self.status.setText('Adopt or discard this proposal before inviting another. Your text is unchanged.')
        else:
            self.discuss_requested.emit()

    def begin_discussion(self, turn_id):
        self.original_proposal = ''
        self.proposal.clear()
        self.turn_id = turn_id
        self.proposal_mode = self.mode.currentData()
        self.revision_target = (dict(index=self.editing, parts=deepcopy(self.parts), title=self.title.text(),
                                     generation=self.work_generation)
                                if self.proposal_mode == 'revise' and self.selected_part() is not None else None)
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
            if self.proposal_mode in {'contribute', 'revise'}:
                try:
                    self.proposed_parts()
                except ValueError as exc:
                    self.status.setText('Original unchanged. ' + str(exc))
        else:
            self.status.setText('Stopped or failed. Your approved page and unapplied fragment are unchanged.')
        self.update_controls()

    def adopt(self):
        if self.turn_id or self.dictation_phase or self.composing() or self.proposal_mode not in {'contribute', 'revise'}:
            return
        if not self.original_proposal or self.mode.currentData() != self.proposal_mode:
            self.status.setText('Choose the proposal\'s original mode before adopting it, or discard it.')
            return
        try:
            parts = self.proposed_parts()
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        replacing = self.proposal_mode == 'revise'
        self.work_generation += int(parts != self.parts)
        self.parts = parts
        if replacing:
            self.draft.setPlainText(parts[self.revision_target['index']]['text'])
        self.discard_proposal()
        self.refresh()
        self.status.setText('Adopted locally with attribution. Save or export when you want to keep the page.')

    def discard_proposal(self):
        if self.turn_id or self.composing():
            return
        self.original_proposal = self.proposal_mode = ''
        self.revision_target = None
        self.proposal.clear()
        self.update_controls()

    def with_work(self, callback):
        if self.turn_id or self.dictation_phase or self.composing() or self.pending_draft():
            self.status.setText('Finish composing and apply your fragment first.')
            return
        if self.parts:
            callback(format_work(self.parts))

    def keep(self, *, save_as_new=False):
        def request(text):
            source = self.source_thread
            updating = bool(source and not save_as_new)
            target_id = source['item']['id'] if updating else ''
            expected = deepcopy(source['state']) if updating else None
            receipt = dict(page_id=self.page_id, generation=self.work_generation,
                           title=self.title.text(), work=deepcopy(self.parts),
                           target_id=target_id, expected=expected)
            self.keep_requested.emit(dict(
                title=self.title.text(), text=text, note=source['item']['note'] if source else '',
                purpose='creative', work=deepcopy(self.parts),
                id=target_id, expected=deepcopy(expected), receipt=receipt))
        self.with_work(request)

    def accept_save(self, result, receipt):
        if (not receipt or not receipt.get('request_id') or result.get('action') != 'save'
                or receipt['request_id'] != result.get('request_id')
                or receipt['page_id'] != self.page_id or receipt['generation'] != self.work_generation):
            return
        if not result.get('ok'):
            self.status.setText(str(result.get('error') or 'Not saved. Your page is unchanged.'))
            return
        item = next((item for item in result.get('items', [])
                     if item['id'] == result.get('selected_id')), None)
        state, expected = result.get('state') or {}, receipt.get('expected') or {}
        if (not item or item.get('purpose') != 'creative'
                or any(state.get(key) != expected.get(key) for key in ('db_id', 'epoch'))
                or (receipt.get('target_id') and item['id'] != receipt['target_id'])
                or item['title'] != receipt['title'] or item['work'] != receipt['work']
                or (self.title.text(), self.parts) != (receipt['title'], receipt['work'])):
            return
        self.source_thread = dict(item=deepcopy(item), state=deepcopy(state))
        self.mark_saved(item['text'], item['title'])
        self.update_controls()

    def read(self):
        if self.reading:
            self.pause_requested.emit()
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
        self.page_id = str(uuid.uuid4())
        self.source_thread = None
        self.work_generation += 1
        self.title.clear()
        self.draft.clear()
        self.direction.clear()
        self.discard_proposal()
        self.refresh()

    def restore(self, item, state=None):
        checked_parts(item['work'])
        if self.turn_id or not self.confirmed_discard():
            return False
        self.parts, self.editing = deepcopy(item['work']), None
        self.page_id = str(uuid.uuid4())
        self.source_thread = dict(item=deepcopy(item), state=deepcopy(state)) if state and item.get('id') else None
        self.work_generation += 1
        self.title.setText(item['title'])
        self.draft.clear()
        self.direction.setPlainText(item['note'])
        self.discard_proposal()
        self.saved = (item['title'], deepcopy(self.parts))
        self.refresh()
        if self.source_thread:
            self.status.setText('Opened a saved page. Update keeps its original thread and note; Save as new makes a separate copy.'
                                + (' This thread stays closed.' if item['closed'] else ''))
        return True
