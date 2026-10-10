"""An editable, user-selected literary keepsake. No database or model dependency."""
from dataclasses import dataclass
import datetime as dt
import math
from pathlib import Path

from PySide6.QtCore import QEvent, QIODevice, QRectF, QSaveFile, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPen, QPixmap, QTextDocument
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QVBoxLayout, QWidget,
)
from canonical_text import CanonicalTextEdit

MAX_PAGE_HEIGHT = 4096


@dataclass(frozen=True)
class PressedPage:
    excerpt: str
    title: str = 'A small page'
    note: str = ''
    date: str = ''

    def checked(self):
        if not self.excerpt.strip():
            raise ValueError('Choose a passage before exporting.')
        if len(self.excerpt) > 2400:
            raise ValueError('Choose a passage of at most 2400 characters; your text has not been trimmed.')
        if len(self.title) > 100 or len(self.note) > 240:
            raise ValueError('Use a title under 100 characters and a margin note under 240.')
        return self

    def to_text(self):
        self.checked()
        return '\n\n'.join(filter(None, (self.title, self.date, self.excerpt, self.note))) + '\n'


def render_page(page, width=720):
    page.checked()
    margin = 52
    ink = QColor('#583f43')

    def document(text, family, size):
        doc = QTextDocument()
        doc.setDefaultFont(QFont(family, size))
        doc.setPlainText(text)
        doc.setTextWidth(width - margin * 2)
        return doc

    title = document(page.title, 'Noto Serif', 26)
    body = document(page.excerpt, 'Noto Serif', 17)
    note = document(page.note, 'Noto Sans', 11)
    title_y = 82
    body_y = title_y + math.ceil(title.size().height()) + 40
    note_y = body_y + math.ceil(body.size().height()) + 42
    height = max(480, note_y + math.ceil(note.size().height()) + 98)
    if height > MAX_PAGE_HEIGHT:
        raise ValueError('This passage is too tall for one PNG. Reduce blank lines or export UTF-8 text; your words have not been trimmed.')
    image = QImage(width * 2, height * 2, QImage.Format.Format_ARGB32_Premultiplied)
    if image.isNull():
        raise ValueError('The page image could not be allocated. Your words can still be exported as UTF-8 text.')
    image.setDevicePixelRatio(2)
    image.fill(QColor('#fffaf4'))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    wash = QLinearGradient(0, 0, width, height)
    wash.setColorAt(0, QColor('#fffaf4'))
    wash.setColorAt(1, QColor('#f5e3dd'))
    painter.fillRect(QRectF(0, 0, width, height), wash)
    painter.setPen(QPen(QColor('#c69a86'), 1))
    painter.drawRoundedRect(QRectF(18, 18, width - 36, height - 36), 9, 9)
    painter.setPen(QColor('#a07a6b'))
    font = QFont('Noto Sans', 9)
    font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
    painter.setFont(font)
    painter.drawText(QRectF(margin, 42, width - 2 * margin, 28), 'P R E S S E D  P A G E')
    painter.setPen(ink)
    for doc, y in ((title, title_y), (body, body_y), (note, note_y)):
        painter.save()
        painter.translate(margin, y)
        # Plain documents preserve the chosen words, including CJK and newlines.
        context = doc.documentLayout().PaintContext()
        context.palette.setColor(context.palette.ColorRole.Text, ink)
        doc.documentLayout().draw(painter, context)
        painter.restore()
    painter.setPen(QPen(QColor('#c69a86'), 1))
    painter.drawLine(margin, note_y - 20, margin + 64, note_y - 20)
    painter.setFont(QFont('Noto Sans', 9))
    painter.drawText(QRectF(margin, height - 64, width - margin * 2, 24),
                     Qt.AlignmentFlag.AlignRight, page.date)
    painter.end()
    return image


def export_page(page, target, format):
    page.checked()
    image = render_page(page) if format == 'png' else None
    output = QSaveFile(str(target))
    output.setDirectWriteFallback(False)
    if not output.open(QIODevice.OpenModeFlag.WriteOnly):
        raise OSError('The export destination could not be opened.')
    try:
        if image is not None:
            if not image.save(output, 'PNG'):
                raise OSError('PNG could not be written.')
        else:
            data = page.to_text().encode('utf-8')
            if output.write(data) != len(data):
                raise OSError('UTF-8 text could not be written completely.')
        if not output.commit():
            raise OSError('The export could not be committed.')
    except Exception:
        output.cancelWriting()
        raise


class PressedPageDialog(QDialog):
    exported = Signal(str, str)

    def __init__(self, excerpt, parent=None, today=None):
        super().__init__(parent)
        self.setWindowTitle('Pressed Page')
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(940, 660)
        self.date = (today or dt.datetime.now().astimezone().date()).isoformat()
        layout = QVBoxLayout(self)
        explanation = QLabel('A passage you chose, with a little room in the margin. Nothing is saved until you export.')
        explanation.setWordWrap(True)
        layout.addWidget(explanation)
        body = QHBoxLayout()
        editor = QWidget()
        form = QFormLayout(editor)
        self.title = QLineEdit('A small page')
        self.title.setMaxLength(100)
        self.excerpt = CanonicalTextEdit(excerpt)
        self.excerpt.setMinimumWidth(260)
        self.note = CanonicalTextEdit()
        self.note.setPlaceholderText('An optional thought of your own...')
        self.note.setMaximumHeight(96)
        form.addRow('Title', self.title)
        form.addRow('Passage', self.excerpt)
        form.addRow('Margin note', self.note)
        body.addWidget(editor, 1)
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self._preview_image = QImage()
        self._preview_width = 0
        self.preview_scroller = QScrollArea()
        self.preview_scroller.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop)
        self.preview_scroller.setWidget(self.preview)
        self._preview_viewport = self.preview_scroller.viewport()
        self._preview_viewport.installEventFilter(self)
        body.addWidget(self.preview_scroller, 1)
        layout.addLayout(body, 1)
        self.status = QLabel('')
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        buttons = QHBoxLayout()
        self.image_button = QPushButton('Export PNG')
        self.text_button = QPushButton('Export UTF-8 text')
        close = QPushButton('Close')
        self.image_button.clicked.connect(lambda: self.export('png'))
        self.text_button.clicked.connect(lambda: self.export('txt'))
        close.clicked.connect(self.close)
        buttons.addStretch()
        for button in (self.image_button, self.text_button, close):
            buttons.addWidget(button)
        layout.addLayout(buttons)
        self.refresh_timer = QTimer(self)
        self.refresh_timer.setSingleShot(True)
        self.refresh_timer.setInterval(100)
        self.refresh_timer.timeout.connect(self.refresh)
        for widget in (self.title, self.excerpt, self.note):
            widget.textChanged.connect(lambda: self.refresh_timer.start())
        self.refresh()

    def page(self):
        return PressedPage(self.excerpt.canonicalText(), self.title.text(), self.note.canonicalText(), self.date)

    def refresh(self):
        self._preview_image = QImage()
        self.preview.clear()
        self.preview.setFixedSize(0, 0)
        try:
            page = self.page().checked()
        except ValueError as exc:
            self.status.setText(str(exc))
            self.image_button.setEnabled(False)
            self.text_button.setEnabled(False)
            return
        self.text_button.setEnabled(True)
        try:
            self._preview_image = render_page(page)
            self._preview_width = 0
            self._resize_preview()
            self.status.setText('Preview uses your selected words, not a generated quotation.')
            self.image_button.setEnabled(True)
        except ValueError as exc:
            self.status.setText(str(exc))
            self.image_button.setEnabled(False)

    def eventFilter(self, watched, event):
        # Child-destruction events must not dereference the deleted scroll area.
        if event.type() == QEvent.Type.Resize and watched is self._preview_viewport:
            self._resize_preview()
        return super().eventFilter(watched, event)

    def closeEvent(self, event):
        self.refresh_timer.stop()
        self._preview_viewport.removeEventFilter(self)
        super().closeEvent(event)

    def _resize_preview(self):
        image = self._preview_image
        if image.isNull():
            return
        ratio = image.devicePixelRatio()
        width = min(int(image.width() / ratio), max(1, self.preview_scroller.viewport().width()))
        if width == self._preview_width:
            return
        self._preview_width = width
        preview = QPixmap.fromImage(image).scaledToWidth(round(width * ratio), Qt.TransformationMode.SmoothTransformation)
        self.preview.setPixmap(preview)
        self.preview.setFixedSize(width, math.ceil(preview.deviceIndependentSize().height()))

    def export(self, format):
        target, _ = QFileDialog.getSaveFileName(self, 'Export Pressed Page',
            str(Path.home() / f'pressed-page-{self.date}.{format}'),
            'PNG image (*.png)' if format == 'png' else 'UTF-8 text (*.txt)')
        if not target:
            return
        try:
            page = self.page()
            export_page(page, target, format)
            self.exported.emit(page.excerpt, page.title)
            self.status.setText('Exported. No memory, model request or automatic library entry was created.')
        except (OSError, ValueError) as exc:
            self.status.setText(str(exc))
