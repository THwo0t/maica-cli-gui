"""Extracted GUI component; shared window API remains compatible."""
from __future__ import annotations
from typing import Any
from PySide6.QtCore import Qt, Signal, QPropertyAnimation
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

class MessageBubble(QFrame):
    """A single rounded, shadowed chat bubble (real widget, not rich text)."""

    body_changed = Signal(str)
    passage_requested = Signal(str)

    def __init__(self, role: str, text: str, name: str = '', meta: str = '') -> None:
        super().__init__()
        self.role = role
        self.setObjectName({
            'user': 'bubbleUser',
            'monika': 'bubbleMonika',
            'system': 'bubbleSystem',
            'notice': 'bubbleNotice',
        }.get(role, 'bubbleSystem'))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(3)

        if name:
            self.name_label = QLabel(name)
            self.name_label.setTextFormat(Qt.TextFormat.PlainText)
            self.name_label.setObjectName('bubbleName')
            layout.addWidget(self.name_label)

        self.body_label = QLabel(text)
        self.body_label.setTextFormat(Qt.TextFormat.PlainText)
        self.body_label.setObjectName('bubbleBody')
        self.body_label.setWordWrap(True)
        self.body_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.body_label)

        self.meta_label: QLabel | None = None
        if meta:
            self.meta_label = QLabel(meta)
            self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
            self.meta_label.setObjectName('bubbleMeta')
            layout.addWidget(self.meta_label)

        if role in {'user', 'monika'}:
            self.body_label.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self.body_label.customContextMenuRequested.connect(self._passage_menu)
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(22)
            shadow.setOffset(0, 4)
            shadow.setColor(QColor(20, 10, 18, 70))
            self.setGraphicsEffect(shadow)

    def _passage_menu(self, point):
        menu = QMenu(self)
        passage = self.body_label.selectedText() or self.body_label.text()
        menu.addAction('Copy passage', lambda: QApplication.clipboard().setText(passage))
        menu.addAction('Keep this passage...', lambda: self.passage_requested.emit(passage))
        menu.exec(self.body_label.mapToGlobal(point))

    def set_body(self, text: str) -> None:
        self.body_label.setText(text)
        self.body_changed.emit(text)

    def set_meta(self, meta: str) -> None:
        if self.meta_label is None:
            self.meta_label = QLabel(meta)
            self.meta_label.setTextFormat(Qt.TextFormat.PlainText)
            self.meta_label.setObjectName('bubbleMeta')
            self.layout().addWidget(self.meta_label)
        else:
            self.meta_label.setText(meta)
        self.meta_label.hide()
        self.setToolTip(meta)


class ChatLog(QScrollArea):
    """Scrollable column of MessageBubble widgets with messenger-style alignment."""

    message_added = Signal(object)
    cleared = Signal()
    at_latest_changed = Signal(bool)
    passage_requested = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName('chatLog')
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._container = QWidget()
        self._container.setObjectName('chatContainer')
        self._column = QVBoxLayout(self._container)
        self._column.setContentsMargins(14, 14, 14, 14)
        self._column.setSpacing(4)
        self._column.addStretch(1)
        self.setWidget(self._container)
        self._bubbles: list[MessageBubble] = []
        self.motion_level = 'subtle'
        self._animations = []
        # Messenger-style "stick to bottom": when content grows (new bubble or a
        # bulk history load), jump to the newest message unless the user has
        # scrolled up. This also fixes history loading starting at the top.
        self._stick_bottom = True
        bar = self.verticalScrollBar()
        bar.rangeChanged.connect(self._on_range_changed)
        bar.valueChanged.connect(self._on_value_changed)

    def _on_value_changed(self, value: int) -> None:
        bar = self.verticalScrollBar()
        self._stick_bottom = value >= bar.maximum() - 4
        self.at_latest_changed.emit(self._stick_bottom)

    def _on_range_changed(self, _min: int, _max: int) -> None:
        if self._stick_bottom:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())

    def _add(self, bubble: MessageBubble, align: str) -> None:
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        if align == 'right':
            row.addStretch(1)
            row.addWidget(bubble)
        elif align == 'center':
            row.addStretch(1)
            row.addWidget(bubble)
            row.addStretch(1)
        else:
            row.addWidget(bubble)
            row.addStretch(1)
        holder = QWidget()
        holder.setLayout(row)
        # Insert before the trailing stretch so bubbles stack top-to-bottom.
        self._column.insertWidget(self._column.count() - 1, holder)
        self._bubbles.append(bubble)
        bubble.passage_requested.connect(self.passage_requested.emit)
        self._apply_width(bubble)
        if bubble.meta_label is not None:
            bubble.meta_label.hide()
            bubble.setToolTip(bubble.meta_label.text())
        self.message_added.emit(bubble)
        if self.isVisible() and self.motion_level != 'off':
            # Qt cannot reliably render nested graphics effects while the history
            # panel resizes. Use the row fade instead of a nested bubble shadow.
            bubble.setGraphicsEffect(None)
            effect = QGraphicsOpacityEffect(holder)
            holder.setGraphicsEffect(effect)
            animation = QPropertyAnimation(effect, b'opacity', holder)
            animation.setDuration(180 if self.motion_level == 'subtle' else 100)
            animation.setStartValue(.35)
            animation.setEndValue(1.0)
            self._animations.append((animation, effect))
            animation.finished.connect(lambda: self._finish_animation(animation, effect))
            animation.start()
        # Scrolling to the newest bubble is handled by the stick-to-bottom
        # range handler once the layout settles.

    def _apply_width(self, bubble: MessageBubble) -> None:
        viewport_width = max(280, self.viewport().width())
        cap = 0.86 if bubble.role in {'system', 'notice'} else 0.66
        bubble.setMaximumWidth(int(viewport_width * cap))

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        for bubble in self._bubbles:
            self._apply_width(bubble)

    def _scroll_to_bottom(self) -> None:
        if not self._stick_bottom:
            return
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())

    def jump_to_latest(self) -> None:
        self._stick_bottom = True
        self._scroll_to_bottom()
        self.at_latest_changed.emit(True)

    def _finish_animation(self, animation, effect):
        effect.setOpacity(1.0)
        if (animation, effect) in self._animations:
            self._animations.remove((animation, effect))

    def stop_animations(self):
        for animation, effect in list(self._animations):
            animation.stop()
            self._finish_animation(animation, effect)

    def hideEvent(self, event):
        self.stop_animations()
        super().hideEvent(event)

    def add_system(self, text: str) -> None:
        self._add(MessageBubble('system', text), 'center')

    def add_notice(self, text: str) -> None:
        self._add(MessageBubble('notice', text), 'center')

    def add_user(self, text: str, images=()) -> None:
        bubble = MessageBubble('user', text, name='You')
        if images:
            # Avoid nesting a raster thumbnail shadow inside the row fade effect.
            bubble.setGraphicsEffect(None)
            previews = QHBoxLayout()
            for image in images:
                label = QLabel()
                pixmap = QPixmap()
                pixmap.loadFromData(image.data, 'JPEG')
                # Keep only a small in-memory thumbnail in the displayed history.
                label.setPixmap(pixmap.scaled(64, 64, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
                previews.addWidget(label)
            bubble.layout().addLayout(previews)
        self._add(bubble, 'right')

    def add_monika(self, text: str, meta: str = '') -> None:
        self._add(MessageBubble('monika', text, name='Monika', meta=meta), 'left')

    def start_stream(self) -> MessageBubble:
        bubble = MessageBubble('monika', '', name='Monika')
        self._add(bubble, 'left')
        return bubble

    def clear(self) -> None:
        self.stop_animations()
        for bubble in self._bubbles:
            holder = bubble.parentWidget()
            if holder is not None:
                holder.setParent(None)
                holder.deleteLater()
        self._bubbles.clear()
        self._stick_bottom = True
        self.cleared.emit()
