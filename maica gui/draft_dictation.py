"""Owned STT delivery into an explicit, reviewable activity draft."""
import uuid

from PySide6.QtCore import QObject
from PySide6.QtGui import QTextCursor
from text_utils import config_secrets
from tts import compact_tts_error


class DraftDictationController(QObject):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.input = owner.voice_input
        self.desk = self.editor = None
        self.recipient = ''
        self.input_generation = self.scene_generation = None
        self.pending = self.draft_at_start = ''
        self.input.event.connect(self.receive)
        self.input.routed_finished.connect(self.complete)

    def attach(self, desk, editor, *, identity, ready, noun, limit=None, discard_signal=None):
        self.desk, self.editor = desk, editor
        self.identity, self.ready, self.noun, self.limit = identity, ready, noun, limit
        desk.dictate_requested.connect(self.toggle)
        desk.hidden.connect(self.cancel)
        if discard_signal is not None:
            discard_signal.connect(self.discard)

    def text(self):
        return self.editor.canonicalText() if hasattr(self.editor, 'canonicalText') else self.editor.toPlainText()

    def toggle(self):
        desk, owner = self.desk, self.owner
        if desk is None or owner._shutdown_started or not desk.isVisible():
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
        if not self.ready() or desk.turn_id or not owner.input_box.isEnabled() or self.input.busy:
            desk.status.setText(f'Finish the current reply or recording first. Your {self.noun} stays local.')
            return
        owner.cancel_voice_input()
        self.recipient = uuid.uuid4().hex
        self.scene_generation = self.identity()
        self.draft_at_start = self.text()
        desk.set_dictation_phase('connecting')
        if self.input.start(auto_finish=False, recipient=self.recipient):
            self.input_generation = self.input.generation
        else:
            self.retire()
            desk.status.setText(f'Dictation could not start. Your {self.noun} was not changed.')

    def receive(self, event):
        if not self.recipient:
            return
        kind = event.get('kind')
        if kind == 'cancelled':
            self.retire()
            self.desk.status.setText(f'Dictation cancelled. Your {self.noun} was not changed.')
        elif kind in {'connecting', 'listening', 'finalizing'}:
            self.desk.set_dictation_phase(kind)
            self.desk.status.setText('Finishing dictation...' if kind == 'finalizing'
                                     else 'Listening through configured STT. Press Finish dictation when ready.'
                                     if kind == 'listening' else 'Connecting configured STT...')

    def complete(self, recipient, generation, result):
        if recipient != self.recipient or generation != self.input_generation or self.desk is None:
            return
        current = self.identity() == self.scene_generation and self.desk.isVisible()
        self.retire()
        if not current or self.owner._shutdown_started:
            return
        text = result.get('text', '')
        if not result.get('ok') or not isinstance(text, str) or not text.strip():
            message = f'No dictated {self.noun} was added. Your existing draft stays here.'
            if not result.get('ok') and result.get('error') and not result.get('cancelled'):
                error = compact_tts_error(' '.join(str(result['error']).split()),
                                          *config_secrets(self.input.config))
                message += f' STT failed: {error}'
            self.desk.status.setText(message)
            return
        self.pending = text
        if self.desk.composing() or self.text() != self.draft_at_start:
            self.desk.set_dictation_phase('pending')
            self.desk.status.setText('Dictation is waiting. Review your changed/composing draft, then choose Insert dictation.')
        else:
            self.insert()

    def insert(self):
        if not self.pending or self.identity() != self.scene_generation or self.desk.composing():
            return
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        self.editor.setTextCursor(cursor)
        current = self.text()
        prefix = '\n' if current and not current.endswith(('\n', '\r', '\u2028', '\u2029')) else ''
        self.editor.insertPlainText(prefix + self.pending)
        self.pending = ''
        self.desk.set_dictation_phase('')
        self.desk.status.setText(f'Review or edit this dictated {self.noun}. Nothing was sent to Monika.'
                                 + (f' Shorten it to {self.limit} characters before inviting.'
                                    if self.limit and len(self.text()) > self.limit else ''))

    def retire(self):
        self.recipient, self.input_generation = '', None
        if self.desk is not None:
            self.desk.set_dictation_phase('pending' if self.pending else '')

    def cancel(self):
        owned = self.recipient and self.input.session and self.input.session.recipient == self.recipient
        self.retire()
        if owned:
            self.input.cancel()
            self.desk.status.setText(f'Dictation cancelled. Your existing {self.noun} was kept.')

    def discard(self):
        self.pending = ''
        self.cancel()
        self.desk.status.setText('Waiting dictation discarded. Your existing draft was kept.')

    def target_changed(self, *_args):
        if (self.recipient or self.pending) and self.identity() != self.scene_generation:
            self.pending = ''
            self.cancel()
