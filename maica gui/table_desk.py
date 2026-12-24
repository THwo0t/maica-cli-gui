"""One local symbolic scene object and an explicit invitation, not a new engine."""
import math

from PySide6.QtCore import QEvent, QRectF, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QLinearGradient
from PySide6.QtWidgets import (
    QComboBox, QDialog, QHBoxLayout, QLabel, QMenu, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout, QWidget,
)

from table_scene import table_prompt


def draw_cups(painter, bounds, kind='tea', pulse=0.0):
    """Original 200x116 vector art, shared by the sheet and stage."""
    painter.save()
    painter.translate(bounds.x(), bounds.y())
    painter.scale(bounds.width() / 200, bounds.height() / 116)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    fill = {'tea': '#6f9685', 'coffee': '#b58d73', 'cocoa': '#c98e9a',
            'water': '#8ea8bc'}.get(kind, '#c39b85')
    painter.setPen(QPen(QColor('#bc927a'), 1.5))
    painter.setBrush(QColor('#e5c7ac'))
    painter.drawEllipse(QRectF(0, 91, 200, 24))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor('#f6e5d0'), 1))
    painter.drawEllipse(QRectF(5, 94, 190, 15))
    for x, y, size in ((12, 17, .86), (104, 8, 1.0)):
        painter.save()
        painter.translate(x, y)
        painter.scale(size, size)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(102, 67, 57, 20))
        painter.drawEllipse(QRectF(-2, 82, 94, 15))
        painter.setPen(QPen(QColor('#ba9380'), 1.5))
        painter.setBrush(QColor('#fff6eb'))
        painter.drawEllipse(QRectF(-4, 76, 92, 15))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor('#c39b85'), 7))
        painter.drawEllipse(QRectF(59, 37, 24, 30))
        body = QPainterPath()
        body.moveTo(5, 30)
        body.cubicTo(4, 81, 16, 84, 34, 84)
        body.cubicTo(56, 84, 64, 79, 65, 30)
        body.closeSubpath()
        gradient = QLinearGradient(5, 30, 65, 84)
        gradient.setColorAt(0, QColor('#fffdf7'))
        gradient.setColorAt(1, QColor('#e9d5c8'))
        painter.setPen(QPen(QColor('#ba9380'), 1.5))
        painter.setBrush(gradient)
        painter.drawPath(body)
        painter.setBrush(QColor(fill))
        painter.drawEllipse(QRectF(5, 24, 60, 13))
        painter.setPen(QPen(QColor('#f9eee3'), 1.4))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QRectF(9, 27, 52, 7))
        painter.setPen(QPen(QColor(fill), 2.2))
        mark = QPainterPath()
        mark.moveTo(25, 52)
        mark.cubicTo(35, 35, 35, 71, 45, 52)
        painter.drawPath(mark)
        painter.setPen(QPen(QColor(249, 239, 226, 135), 2.2))
        lift = math.sin(math.pi * pulse) * 5
        for offset in ((19, 36, 50) if kind in {'tea', 'coffee', 'cocoa'} else ()):
            steam = QPainterPath()
            steam.moveTo(offset, 19 - lift)
            steam.cubicTo(offset - 6, 11 - lift, offset + 5, 8 - lift, offset, 1 - lift)
            painter.drawPath(steam)
        painter.restore()
    painter.restore()


class CupPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.kind = 'tea'
        self.pulse = 0.0
        self.setFixedHeight(105)
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(650)
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.valueChanged.connect(self.animate)

    def animate(self, value):
        self.pulse = float(value)
        self.update()

    def refresh(self, kind, animate=False):
        self.kind = kind
        self.animation.stop()
        self.pulse = 0.0
        if animate and self.isVisible():
            self.animation.start()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        draw_cups(painter, QRectF((self.width() - 172) / 2, 0, 172, 100), self.kind, self.pulse)

    def hideEvent(self, event):
        self.animation.stop()
        super().hideEvent(event)


class TableDeskDialog(QDialog):
    changed = Signal(object)
    discuss_requested = Signal()
    stop_requested = Signal()
    dictate_requested = Signal()
    discard_dictation_requested = Signal()
    page_requested = Signal(object)
    hidden = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('A second cup')
        self.resize(590, 610)
        self.phase, self.kind, self.chosen_drink = 'empty', 'tea', ''
        self.generation = 0
        self.turn_id = ''
        self.pending = None
        self.exchanges = []
        self.last_completed = None
        self.preedit = set()
        self.motion = 'subtle'
        self.dictation_phase = ''
        layout = QVBoxLayout(self)
        title = QLabel('A second cup')
        title.setStyleSheet('font-family: "Noto Serif", Georgia, serif; font-size: 24px;')
        layout.addWidget(title)
        intro = QLabel('A small ritual, at your pace. Cup actions are offline; Monika receives dialogue only when invited.')
        intro.setWordWrap(True)
        layout.addWidget(intro)
        self.preview = CupPreview(self)
        layout.addWidget(self.preview)
        choice = QHBoxLayout()
        choice.addWidget(QLabel('Your drink'))
        self.drink = QComboBox()
        self.drink.setEditable(True)
        for text, kind in (('Tea', 'tea'), ('Coffee', 'coffee'), ('Cocoa', 'cocoa'), ('Water', 'water')):
            self.drink.addItem(text, kind)
        self.drink.lineEdit().setPlaceholderText('Or name your own drink')
        choice.addWidget(self.drink, 1)
        layout.addLayout(choice)
        buttons = QHBoxLayout()
        self.place_button = QPushButton('Place our cups')
        self.back_button = QPushButton("I'm back")
        self.away_button = QPushButton('Put them away')
        for button, handler in ((self.place_button, self.place), (self.back_button, self.back),
                                (self.away_button, self.put_away)):
            button.clicked.connect(handler)
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.caption = QLabel('Choose a drink, or type its name. No preparation timer.')
        self.caption.setWordWrap(True)
        layout.addWidget(self.caption)
        self.thought = QPlainTextEdit()
        self.thought.setPlaceholderText('A thought to share, if you have one... (up to 800 characters)')
        self.thought.setFixedHeight(72)
        layout.addWidget(self.thought)
        voice = QHBoxLayout()
        hint = QLabel('Dictation sends audio to your configured STT (possibly cloud). Text stays a draft until Invite.')
        hint.setWordWrap(True)
        voice.addWidget(hint, 1)
        self.dictate_button = QToolButton()
        self.dictate_button.setObjectName('tableDictation')
        self.dictate_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self.dictate_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        self.dictation_menu = QMenu(self.dictate_button)
        self.discard_dictation_action = self.dictation_menu.addAction(
            'Discard waiting dictation', self.discard_dictation_requested.emit)
        self.dictate_button.setMenu(self.dictation_menu)
        self.dictate_button.clicked.connect(self.dictate_requested)
        voice.addWidget(self.dictate_button)
        layout.addLayout(voice)
        self.ask_button = QPushButton('Invite Monika')
        self.ask_button.clicked.connect(self.ask)
        invitation = QHBoxLayout()
        invitation.addWidget(self.ask_button, 1)
        self.keep_button = QPushButton('Keep this moment')
        self.keep_button.setToolTip('Preview the last completed invitation. Nothing is saved until you export.')
        self.keep_button.clicked.connect(self.keep)
        invitation.addWidget(self.keep_button)
        layout.addLayout(invitation)
        self.reply = QPlainTextEdit()
        self.reply.setReadOnly(True)
        self.reply.setPlaceholderText('Her reply appears here only after your invitation.')
        self.reply.setMinimumHeight(90)
        layout.addWidget(self.reply, 1)
        self.status = QLabel('Local choices do not update memory or affection.')
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        for field in (self.drink.lineEdit(), self.thought):
            field.installEventFilter(self)
        self.update_controls()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.InputMethod:
            if event.preeditString():
                self.preedit.add(watched)
            else:
                self.preedit.discard(watched)
        return super().eventFilter(watched, event)

    def composing(self):
        if self.preedit:
            self.status.setText('Finish composing your text first. No Monika invitation was sent.')
            return True
        return False

    def snapshot(self):
        return dict(phase=self.phase, kind=self.kind, generation=self.generation)

    def changed_local(self):
        self.preview.refresh(self.kind, self.motion == 'subtle')
        self.update_controls()
        self.changed.emit(self.snapshot())

    def apply_motion(self, level):
        self.motion = level
        if level != 'subtle':
            self.preview.animation.stop()
            self.preview.pulse = 0.0
            self.preview.update()

    def place(self):
        if self.turn_id or self.phase not in {'empty', 'finished'} or self.composing():
            return
        drink = self.drink.currentText()
        try:
            table_prompt(drink, 'together')
        except ValueError as exc:
            self.status.setText(str(exc))
            return
        self.chosen_drink = drink
        self.kind = self.drink.currentData() if drink == self.drink.itemText(self.drink.currentIndex()) else 'custom'
        self.phase = 'waiting'
        self.generation += 1
        self.exchanges.clear()
        self.last_completed = None
        self.reply.clear()
        self.caption.setText('A place is waiting. Come back when you choose; nothing is timed or inferred.')
        self.status.setText('Cups placed locally. No message was sent.')
        self.changed_local()

    def back(self):
        if self.turn_id or self.phase != 'waiting' or self.composing():
            return
        self.phase = 'together'
        self.caption.setText('You reported coming back. Sit quietly, or invite Monika with a thought below.')
        self.status.setText('Welcome back to the table. Inviting her is optional.')
        self.changed_local()

    def put_away(self):
        if self.turn_id or self.phase not in {'waiting', 'together'} or self.composing():
            return
        self.phase = 'finished'
        self.generation += 1
        self.exchanges.clear()
        self.caption.setText('The cups are away. Your draft and her last reply remain in this sheet.')
        self.status.setText('Moment ended locally. No farewell or memory was generated.')
        self.changed_local()

    def prompt(self, language):
        if self.composing():
            raise ValueError('Finish composing your text before inviting Monika.')
        return table_prompt(self.chosen_drink, self.phase, self.thought.toPlainText(), self.exchanges, language)

    def ask(self):
        if self.turn_id:
            self.stop_requested.emit()
        elif not self.dictation_phase and not self.composing():
            self.discuss_requested.emit()

    def begin_discussion(self, turn_id):
        self.turn_id = turn_id
        self.pending = dict(generation=self.generation, thought=self.thought.toPlainText(), drink=self.chosen_drink)
        self.status.setText('Sharing this invitation through the existing conversation. Stop remains available.')
        self.update_controls()

    def set_dictation_phase(self, phase):
        self.dictation_phase = phase
        self.update_controls()

    def accept_result(self, result):
        if not self.turn_id or result.get('turn_id') != self.turn_id:
            return
        pending, self.pending, self.turn_id = self.pending, None, ''
        self.update_controls()
        if pending['generation'] != self.generation:
            return
        if result.get('ok') and str(result.get('text') or '').strip():
            text = str(result.get('text') or '')
            self.reply.setPlainText(text)
            self.exchanges.append(dict(thought=pending['thought'], reply=text))
            self.exchanges = self.exchanges[-2:]
            self.last_completed = (pending['drink'], pending['thought'], text)
            self.status.setText('Only this moment is carried into your next invitation. Nothing became a factual memory.')
        else:
            self.status.setText('Invitation cancelled; your thought stays here.' if result.get('cancelled')
                               else 'Invitation failed; your thought stays here. See the main notification.')
        self.update_controls()

    def keep(self):
        if (not self.isVisible() or self.turn_id or self.dictation_phase
                or self.last_completed is None or self.composing()):
            return
        drink, thought, reply = self.last_completed
        words = '\n\n'.join(([f'Your invitation:\n{thought}'] if thought else [])
                             + [f'Monika:\n{reply}'])
        self.page_requested.emit(dict(excerpt=words, title='A second cup', note=f'Chosen drink: {drink}'))

    def update_controls(self):
        busy = bool(self.turn_id)
        self.drink.setEnabled(not busy and self.phase in {'empty', 'finished'})
        self.place_button.setEnabled(not busy and self.phase in {'empty', 'finished'})
        self.back_button.setEnabled(not busy and self.phase == 'waiting')
        self.away_button.setEnabled(not busy and self.phase in {'waiting', 'together'})
        capturing = self.dictation_phase in {'connecting', 'listening', 'finalizing'}
        self.keep_button.setEnabled(not busy and not self.dictation_phase and self.last_completed is not None)
        self.thought.setReadOnly(busy or capturing)
        self.ask_button.setEnabled(busy or self.phase == 'together' and not self.dictation_phase)
        self.ask_button.setText('Stop reply' if busy else 'Invite Monika')
        self.dictate_button.setEnabled(not busy and self.phase == 'together'
                                       and self.dictation_phase != 'finalizing')
        self.dictate_button.setText('Finishing...' if self.dictation_phase == 'finalizing'
                                   else 'Finish dictation' if capturing
                                   else 'Insert dictation' if self.dictation_phase == 'pending'
                                   else 'Dictate thought')
        self.discard_dictation_action.setEnabled(self.dictation_phase == 'pending')
        self.dictate_button.setMenu(self.dictation_menu if self.dictation_phase == 'pending' else None)

    def hideEvent(self, event):
        self.hidden.emit()
        if self.turn_id:
            self.stop_requested.emit()
            self.pending, self.turn_id = None, ''
            self.update_controls()
        self.preview.animation.stop()
        super().hideEvent(event)
