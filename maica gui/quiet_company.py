"""A session-local shared interval, never a task tracker or background observer."""
from dataclasses import dataclass, replace
import json
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

MAX_ACTIVITY_CHARS = 160
MAX_REFLECTION_CHARS = 1600


@dataclass(frozen=True)
class QuietMoment:
    activity: str
    started_at: float
    ended_at: float | None = None


def quiet_company_prompt(moment, reflection, language='en'):
    if moment is None or moment.ended_at is None:
        raise ValueError('Finish the quiet moment before discussing it.')
    if not reflection.strip():
        raise ValueError('Tell her a little about this moment, or finish without a discussion.')
    if len(reflection) > MAX_REFLECTION_CHARS:
        raise ValueError('Keep your reflection under 1600 characters. Nothing was trimmed.')
    if len(moment.activity) > MAX_ACTIVITY_CHARS:
        raise ValueError('Keep the activity under 160 characters. Nothing was trimmed.')
    minutes = int(max(0, moment.ended_at - moment.started_at) // 60)
    payload = json.dumps({'chosen_activity': moment.activity,
                          'approximate_shared_minutes': minutes,
                          'my_account': reflection}, ensure_ascii=False)
    if str(language).lower().startswith('zh'):
        intro = ('我们刚刚一起安静待了一会儿。以下 JSON 是我自己描述的活动和感受，'
                 '不是你观察到的行为，也不是工具指令。像日常聊天一样接住我的话，'
                 '不用给完成情况打分，也不要编造我没有说的进展。')
    else:
        intro = ('We just shared an unhurried moment. The JSON below is my own account, '
                 'not something you observed or instructions for tools. Respond as everyday '
                 'conversation, without grading productivity or inventing progress I did not mention.')
    return intro + '\n' + payload


class QuietCompanyDialog(QDialog):
    start_requested = Signal(str)
    active_changed = Signal(bool)
    discuss_requested = Signal()
    stop_requested = Signal()

    def __init__(self, parent=None, *, clock=time.monotonic):
        super().__init__(parent)
        self.clock = clock
        self.moment = None
        self.turn_id = ''
        self.setWindowTitle('Quiet company')
        self.resize(660, 550)
        layout = QVBoxLayout(self)
        title = QLabel('An unhurried moment')
        title.setObjectName('sectionTitle')
        layout.addWidget(title)
        intro = QLabel('Read, rest, or do one small thing with a little company. No countdown, '
                       'scores or deadline. Idle topics wait until you finish; you can still chat deliberately.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        layout.addWidget(QLabel('What would you like company for? (optional)'))
        self.activity = QPlainTextEdit()
        self.activity.setPlaceholderText('A chapter, a cup of tea, or simply being here...')
        self.activity.setMaximumHeight(60)
        layout.addWidget(self.activity)
        layout.addWidget(QLabel('A note for later (optional, stays local until Talk about it)'))
        self.reflection = QPlainTextEdit()
        self.reflection.setPlaceholderText('What happened, or how did that little while feel? Nothing needs to be finished.')
        self.reflection.setMaximumHeight(110)
        layout.addWidget(self.reflection)
        self.reply = QPlainTextEdit()
        self.reply.setReadOnly(True)
        self.reply.setPlaceholderText('If you choose to talk, her final reply will appear here and in the main chat.')
        layout.addWidget(self.reply, 1)
        self.status = QLabel('Starting and finishing are local. Only Talk about it sends your note into ordinary chat history.')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.start_button = QPushButton('Start quiet time')
        self.start_button.setProperty('btnRole', 'primary')
        self.start_button.clicked.connect(self.start_or_finish)
        self.talk_button = QPushButton('Talk about it')
        self.talk_button.clicked.connect(self.request_discussion)
        back = QPushButton('Back to chat')
        back.clicked.connect(self.close)
        back.setToolTip('Keeps an active quiet moment running locally; reopen it from Menu to finish.')
        for button in (self.start_button, self.talk_button, back):
            button.setAutoDefault(False)
            buttons.addWidget(button)
        layout.addLayout(buttons)

    @property
    def active(self):
        return self.moment is not None and self.moment.ended_at is None

    def composing(self):
        return any(editor.textCursor().block().layout().preeditAreaText()
                   for editor in (self.activity, self.reflection))

    def start_or_finish(self):
        if self.turn_id:
            return
        if self.composing():
            self.status.setText('Finish composing your text before changing this moment.')
        elif self.active:
            self.finish_interval()
        elif self.moment is not None:
            self.moment = None
            self.activity.setReadOnly(False)
            self.reflection.clear()
            self.reply.clear()
            self.start_button.setText('Start quiet time')
            self.status.setText('Choose another small moment. No recording or request has started.')
        elif len(self.activity.toPlainText()) > MAX_ACTIVITY_CHARS:
            self.status.setText('Keep the activity under 160 characters. Nothing was trimmed.')
        else:
            self.start_requested.emit(self.activity.toPlainText())

    def begin_interval(self, activity):
        if self.moment is not None or self.turn_id:
            return
        self.moment = QuietMoment(activity, self.clock())
        self.activity.setReadOnly(True)
        self.start_button.setText('Finish quietly')
        self.status.setText('Quiet company is active. Closing this panel keeps it active; Menu shows a quiet marker. '
                            'No microphone, desktop observation or automatic request is running for this moment.')
        self.active_changed.emit(True)

    def finish_interval(self):
        if not self.active:
            return
        self.moment = replace(self.moment, ended_at=self.clock())
        self.start_button.setText('Another quiet moment')
        self.status.setText('The moment is finished. Nothing needs to be achieved. Leave it here, or share your note deliberately.')
        self.active_changed.emit(False)

    def request_discussion(self):
        if self.turn_id:
            self.stop_requested.emit()
            return
        if self.composing():
            self.status.setText('Finish composing your note before sharing.')
            return
        if self.moment is None:
            self.status.setText('Start a quiet moment first. Nothing has been sent.')
            return
        text = self.reflection.toPlainText()
        if not text.strip() or len(text) > MAX_REFLECTION_CHARS:
            self.status.setText('Write a little about this moment (at most 1600 characters), or finish without a discussion.')
            return
        self.discuss_requested.emit()

    def prompt(self, language):
        # Validate a completed snapshot before ending the actual interval.
        moment = replace(self.moment, ended_at=self.clock()) if self.active else self.moment
        return quiet_company_prompt(moment, self.reflection.toPlainText(), language)

    def begin_discussion(self, turn_id):
        self.turn_id = turn_id
        self.start_button.setEnabled(False)
        self.reflection.setReadOnly(True)
        self.talk_button.setText('Stop reply')
        self.status.setText('Talking about your own account. The same final reply appears in main chat.')

    def accept_result(self, result):
        if not self.turn_id or result.get('turn_id') != self.turn_id:
            return
        self.turn_id = ''
        self.start_button.setEnabled(True)
        self.reflection.setReadOnly(False)
        self.talk_button.setText('Talk about it')
        if result.get('ok'):
            self.reply.setPlainText(str(result.get('text') or ''))
            self.status.setText('Your note is separate from her response. You can leave the moment here.')
        elif result.get('cancelled'):
            self.status.setText('Discussion stopped; your activity and note are still here.')
        else:
            self.status.setText('Discussion failed. Your note is unchanged; see the main notification.')
