"""An explicit recipient of the existing STT controller, never a second recorder."""
import uuid

from PySide6.QtCore import QObject
from PySide6.QtGui import QTextCursor


class TableDictationController(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.input = owner.voice_input
        self.desk = None
        self.recipient = ''
        self.input_generation = None
        self.scene_generation = None
        self.pending = ''
        self.draft_at_start = ''
        self.input.event.connect(self.receive)
        self.input.routed_finished.connect(self.complete)

    def attach(self, desk):
        self.desk = desk
        desk.dictate_requested.connect(self.toggle)
        desk.hidden.connect(self.cancel)
        desk.changed.connect(self.scene_changed)

    def toggle(self):
        desk, owner = self.desk, self.owner
        if desk is None or owner._shutdown_started:
            return
        if self.recipient:
            if self.input.session and self.input.session.generation == self.input_generation:
                self.input.finish()
            return
        if desk.composing() or owner._composer_is_composing():
            desk.status.setText('Finish composing first. No recording or insertion was started.')
            return
        if self.pending:
            self.insert()
            return
        if desk.phase != 'together' or desk.turn_id or not owner.input_box.isEnabled() or self.input.busy:
            desk.status.setText('Finish the current reply or recording first. Your thought stays local.')
            return
        owner.cancel_voice_input()
        owner.stop_tts()
        self.recipient = uuid.uuid4().hex
        self.scene_generation = desk.generation
        self.draft_at_start = desk.thought.toPlainText()
        desk.set_dictation_phase('connecting')
        desk.status.setText('Connecting dictation. Only this deliberate capture uses your configured STT.')
        if self.input.start(auto_finish=False, recipient=self.recipient):
            self.input_generation = self.input.generation
        else:
            self.retire()
            desk.status.setText('Dictation could not start. Your thought was not changed.')

    def receive(self, event):
        if not self.recipient:
            return
        kind = event.get('kind')
        if kind == 'cancelled':
            self.retire()
            self.desk.status.setText('Dictation cancelled. Your thought was not changed.')
        elif kind in {'connecting', 'listening', 'finalizing'}:
            self.desk.set_dictation_phase(kind)
            self.desk.status.setText('Finishing dictation...' if kind == 'finalizing'
                                     else 'Listening to this thought. Press Finish dictation when ready.'
                                     if kind == 'listening' else 'Connecting dictation...')

    def complete(self, recipient, generation, result):
        if recipient != self.recipient or generation != self.input_generation or self.desk is None:
            return
        current = self.desk.generation == self.scene_generation and self.desk.isVisible()
        self.retire()
        if not current:
            return
        text = result.get('text', '')
        if not result.get('ok') or not isinstance(text, str) or not text.strip():
            self.desk.status.setText('No dictated thought was added. Your existing draft stays here.')
            return
        self.pending = text
        if self.desk.composing() or self.desk.thought.toPlainText() != self.draft_at_start:
            self.desk.set_dictation_phase('pending')
            self.desk.status.setText('Dictation is waiting. Review your changed/composing draft, then choose Insert dictation.')
        else:
            self.insert()

    def insert(self):
        if not self.pending or self.desk.generation != self.scene_generation:
            return
        if self.desk.composing():
            return
        cursor = self.desk.thought.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        if not self.desk.thought.document().isEmpty() and not self.desk.thought.toPlainText().endswith('\n'):
            cursor.insertText('\n')
        cursor.insertText(self.pending)
        cursor.endEditBlock()
        self.desk.thought.setTextCursor(cursor)
        self.pending = ''
        self.desk.set_dictation_phase('')
        self.desk.status.setText('Review or edit this dictated thought. Nothing was sent to Monika.'
                                + (' Shorten it to 800 characters before inviting.'
                                   if len(self.desk.thought.toPlainText()) > 800 else ''))

    def retire(self):
        self.recipient, self.input_generation = '', None
        if self.desk is not None:
            self.desk.set_dictation_phase('pending' if self.pending else '')

    def cancel(self):
        owned = self.recipient and self.input.session and self.input.session.recipient == self.recipient
        self.retire()
        if owned:
            self.input.cancel()
            self.desk.status.setText('Dictation cancelled. Your existing thought was kept.')

    def scene_changed(self, _snapshot):
        self.pending = ''
        self.cancel()
