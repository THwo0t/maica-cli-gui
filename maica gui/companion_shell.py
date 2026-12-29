"""Character-first desktop layout; a single history widget and input survive view changes."""
from __future__ import annotations

import math

from PySide6.QtCore import Qt, QRect, QRectF, QTimer, QVariantAnimation, QEasingCurve
from PySide6.QtWidgets import (
    QWidget, QFrame, QLabel, QPushButton, QTextEdit, QPlainTextEdit,
    QVBoxLayout, QHBoxLayout, QMenu, QDialog, QGraphicsOpacityEffect, QListWidget, QProgressBar,
)
from chat_widgets import ChatLog
from stage_widget import StageWidget
from image_composer import ImageComposer


class CompanionShell(QWidget):
    def __init__(self, owner, assets):
        super().__init__(owner)
        self.owner = owner
        self.mode = 'stage'
        self.motion = 'subtle'
        self.history_open = False
        self._wide = True
        self._target_width = 0
        self._notifications = []
        self._last_notice = ''
        self._theme = None
        self._scroll_restore = None
        self._latest_user = None
        self._latest_monika = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 10)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title_column = QVBoxLayout()
        title_column.setSpacing(0)
        title = QLabel('Monika')
        title.setObjectName('atelierTitle')
        self.subtitle = QLabel('ROSE ATELIER  /  A little space, just for us.')
        self.subtitle.setObjectName('atelierSubtitle')
        title_column.addWidget(title)
        title_column.addWidget(self.subtitle)
        header.addLayout(title_column)
        header.addStretch()
        self.status_label = QLabel('Welcome back')
        self.status_label.setObjectName('presenceStatus')
        header.addWidget(self.status_label)
        self.history_button = QPushButton('History')
        self.history_button.setCheckable(True)
        self.history_button.clicked.connect(self.toggle_history)
        header.addWidget(self.history_button)
        menu_button = QPushButton('Menu')
        self.menu_button = menu_button
        header.addWidget(menu_button)
        layout.addLayout(header)

        self.setup_card = QFrame()
        self.setup_card.setObjectName('latestCard')
        setup_row = QHBoxLayout(self.setup_card)
        self.setup_hint = QLabel()
        self.setup_hint.setWordWrap(True)
        self.setup_hint.setTextFormat(Qt.TextFormat.PlainText)
        setup_row.addWidget(self.setup_hint, 1)
        setup_button = QPushButton('Set up connection')
        setup_button.clicked.connect(owner.open_connection_setup)
        setup_row.addWidget(setup_button)
        self.setup_card.hide()
        layout.addWidget(self.setup_card)

        body = QHBoxLayout()
        body.setSpacing(12)
        self.stage = StageWidget(assets)
        self.avatar_label, self.avatar_stack = self.stage.avatar_label, self.stage.avatar_stack
        body.addWidget(self.stage, 1)
        self.history_panel = QFrame()
        self.history_panel.setObjectName('historyPanel')
        history_layout = QVBoxLayout(self.history_panel)
        history_layout.setContentsMargins(14, 14, 14, 12)
        history_title = QLabel('Our conversation')
        history_title.setObjectName('sectionTitle')
        history_layout.addWidget(history_title)
        self.chat_log = ChatLog()
        history_layout.addWidget(self.chat_log, 1)
        self.back_to_latest = QPushButton('Back to latest')
        self.back_to_latest.clicked.connect(self.chat_log.jump_to_latest)
        self.chat_log.at_latest_changed.connect(lambda latest: self.back_to_latest.setVisible(not latest))
        self.back_to_latest.hide()
        history_layout.addWidget(self.back_to_latest)
        body.addWidget(self.history_panel)
        self.history_panel.hide()
        layout.addLayout(body, 1)

        self.latest = QFrame(self.stage)
        self.latest.setObjectName('latestCard')
        latest_layout = QVBoxLayout(self.latest)
        latest_layout.setContentsMargins(18, 10, 18, 12)
        latest_layout.setSpacing(4)
        self.user_line = QLabel('')
        self.user_line.setObjectName('latestUser')
        self.user_line.setTextFormat(Qt.TextFormat.PlainText)
        self.user_line.setMaximumHeight(42)
        self.user_line.setWordWrap(True)
        self.user_line.hide()
        latest_layout.addWidget(self.user_line)
        self.reply = QTextEdit()
        self.reply.setReadOnly(True)
        self.reply.setObjectName('latestReply')
        self.reply.setFrameShape(QFrame.Shape.NoFrame)
        self.reply.setPlaceholderText('A quiet moment, just for us.')
        self.reply.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.reply.customContextMenuRequested.connect(self._reply_menu)
        latest_layout.addWidget(self.reply, 1)
        self.latest_effect = QGraphicsOpacityEffect(self.latest)
        self.latest.setGraphicsEffect(self.latest_effect)
        self.reveal = QVariantAnimation(self)
        self.reveal.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.reveal.valueChanged.connect(self._reveal)
        self._reveal_progress = 1.0
        self.chat_log.message_added.connect(self._message_added)
        self.chat_log.cleared.connect(self._cleared)
        self.chat_log.passage_requested.connect(owner.open_pressed_page)
        self.stage.avatar_resized.connect(self._place_latest)

        self.image_composer = ImageComposer(self)
        self.image_composer.error.connect(self.notify)
        layout.addWidget(self.image_composer)
        self.voice_status = QLabel('')
        self.voice_status.setObjectName('notificationStatus')
        self.voice_status.setTextFormat(Qt.TextFormat.PlainText)
        self.voice_status.setWordWrap(True)
        self.voice_status.setMaximumHeight(42)
        self.voice_status.hide()
        voice_row = QHBoxLayout()
        voice_row.addWidget(self.voice_status, 1)
        self.input_level = QProgressBar()
        self.input_level.setRange(0, 100)
        self.input_level.setTextVisible(False)
        self.input_level.setFixedSize(84, 6)
        self.input_level.setAccessibleName('Microphone input level')
        self.input_level.setToolTip('Live input level; kept locally, not stored in chat.')
        self.input_level.setStyleSheet('QProgressBar { border: none; background: #eed7de; border-radius: 3px; } '
                                      'QProgressBar::chunk { background: #bd6c88; border-radius: 3px; }')
        self.input_level.hide()
        voice_row.addWidget(self.input_level)
        layout.addLayout(voice_row)
        composer = QHBoxLayout()
        composer.setSpacing(8)
        self.input_box = QTextEdit()
        self.input_box.setObjectName('inputBox')
        self.input_box.setPlaceholderText('Tell me what is on your mind...   Ctrl+Enter to send')
        self.input_box.setToolTip('Ctrl+Enter sends committed text. Esc stops voice and the current reply; IME composition keeps its own keys.')
        self.input_box.setFixedHeight(64)
        # Keep QTextEdit's native input-method defaults for fcitx/IBus.
        self.input_box.installEventFilter(owner)
        composer.addWidget(self.input_box, 1)
        self.listen_button = QPushButton('Listen')
        self.listen_button.setToolTip('Click to listen/finish, or hold F8 in this window. Voice > Hold-to-talk button enables press/release.')
        self.listen_button.clicked.connect(owner.listen_once)
        composer.addWidget(self.listen_button)
        self.send_button = QPushButton('Send')
        self.send_button.setProperty('btnRole', 'primary')
        self.send_button.setMinimumWidth(90)
        self.send_button.clicked.connect(owner.send_or_cancel)
        composer.addWidget(self.send_button)
        layout.addLayout(composer)

        footer = QHBoxLayout()
        self.spire_button = QPushButton("Let's talk")
        self.spire_button.setProperty('btnRole', 'ghost')
        self.spire_button.setToolTip('Start a companion topic. A draft is used as the topic hint.')
        self.spire_button.clicked.connect(owner.send_spire)
        footer.addWidget(self.spire_button)
        self.voice_button = QPushButton('Voice')
        self.voice_button.setProperty('btnRole', 'ghost')
        voice_menu = QMenu(self.voice_button)
        self.voice_action = voice_menu.addAction('Enable voice')
        self.voice_action.setCheckable(True)
        self.voice_action.triggered.connect(owner.toggle_tts)
        self.conversation_action = voice_menu.addAction('Voice conversation')
        self.conversation_action.setCheckable(True)
        self.conversation_action.triggered.connect(owner.toggle_voice_conversation)
        self.hold_action = voice_menu.addAction('Hold-to-talk button (F8 also works)')
        self.hold_action.setCheckable(True)
        self.hold_action.triggered.connect(owner.toggle_hold_to_talk)
        voice_menu.addAction('Cancel recording', owner.cancel_voice_input)
        voice_menu.addAction('Stop playback', owner.stop_tts)
        voice_menu.addAction('Stop voice and reply (Esc)', owner.interrupt_interaction)
        self.insert_dictation_action = voice_menu.addAction('Insert recognized text', owner.insert_recognized_text)
        self.discard_dictation_action = voice_menu.addAction('Discard recognized text', owner.discard_recognized_text)
        self.set_dictation_pending(False)
        self.voice_button.setMenu(voice_menu)
        footer.addWidget(self.voice_button)
        footer.addStretch()
        self.notice_label = QLabel('')
        self.notice_label.setObjectName('notificationStatus')
        self.notice_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notice_label.setMinimumWidth(0)
        from PySide6.QtWidgets import QSizePolicy
        self.notice_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        footer.addWidget(self.notice_label, 1)
        self.notifications_button = QPushButton('Notifications')
        self.notifications_button.setProperty('btnRole', 'ghost')
        self.notifications_button.clicked.connect(self.show_notifications)
        footer.addWidget(self.notifications_button)
        layout.addLayout(footer)

        self.context_label = QLabel(self)
        self.context_label.hide()
        self.debug_panel = QPlainTextEdit()
        self.debug_panel.setObjectName('debugPanel')
        self.debug_panel.setReadOnly(True)
        self.debug_panel.setMaximumHeight(150)
        self.debug_panel.hide()
        layout.addWidget(self.debug_panel)
        menu = QMenu(menu_button)
        for label, handler in (
            ('Settings', owner.open_settings), ('Data', owner.open_data_manager),
            ('Details', self.show_details), ('Diagnostics', owner.export_diagnostics),
            ('Evaluation', owner.open_eval), ('Desktop pet', owner.toggle_pet),
            ('Debug', owner.toggle_debug_panel),
            ('Threads to return to', owner.open_return_threads),
            ('Pressed Page', owner.open_pressed_page),
        ):
            menu.addAction(label, handler)
        together = self.together_menu = QMenu('Together', menu)
        menu.addMenu(together)
        for label, handler in (
            ('Read together', owner.open_reading_desk),
            ('Listen together', owner.open_listening_desk),
            ('A second cup', owner.open_table_desk),
            ('Quiet company', owner.open_quiet_company),
        ):
            together.addAction(label, handler)
        menu.addSeparator()
        menu.addAction('Toggle Stage / Split', self.toggle_layout)
        menu.addAction('Clear displayed chat', self.chat_log.clear)
        menu_button.setMenu(menu)
        # Keep adapter attributes for integrations without adding extra visible controls.
        for name, handler in (
            ('tts_button', owner.toggle_tts), ('stop_tts_button', owner.stop_tts),
            ('data_button', owner.open_data_manager), ('settings_button', owner.open_settings),
            ('diagnostics_button', owner.export_diagnostics), ('eval_button', owner.open_eval),
            ('pet_button', owner.toggle_pet), ('debug_button', owner.toggle_debug_panel),
            ('clear_button', self.chat_log.clear),
        ):
            button = QPushButton(self)
            button.clicked.connect(handler)
            button.hide()
            setattr(self, name, button)
        self.panel_animation = QVariantAnimation(self)
        self.panel_animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self.panel_animation.valueChanged.connect(self._panel_width)
        self.panel_animation.finished.connect(self._panel_done)

    def set_voice_status(self, text):
        self.voice_status.setText(text[-240:])
        self.voice_status.setVisible(bool(text))

    def set_quiet_company(self, active):
        self.menu_button.setText('Menu (quiet)' if active else 'Menu')
        self.menu_button.setToolTip('Quiet company is active. Reopen it from Menu to finish.' if active else '')

    def set_input_level(self, value=None, *, active=False):
        if not active:
            self.input_level.setValue(0)
        elif value is not None:
            level = float(value)
            self.input_level.setValue(round(min(1., max(0., level) * 4) * 100) if math.isfinite(level) else 0)
        self.input_level.setVisible(active)

    def set_dictation_pending(self, pending):
        self.insert_dictation_action.setVisible(pending)
        self.insert_dictation_action.setEnabled(pending and self.input_box.isEnabled())
        self.discard_dictation_action.setVisible(pending)

    def set_connection_hint(self, text):
        self.setup_hint.setText(text)
        self.setup_card.setVisible(bool(text))

    def _reply_menu(self, point):
        menu = self.reply.createStandardContextMenu()
        menu.addSeparator()
        action = menu.addAction('Keep this passage...')
        action.triggered.connect(lambda: self.owner.open_pressed_page(
            self.reply.textCursor().selectedText().replace('\u2029', '\n') or self.reply.toPlainText()))
        menu.exec(self.reply.mapToGlobal(point))

    def set_voice_conversation(self, enabled):
        self.conversation_action.setChecked(enabled)
        self.voice_button.setToolTip('Voice conversation active — microphone resumes after playback.'
                                     if enabled else 'Voice playback and microphone controls')

    def toggle_history(self):
        self.history_open = not self.history_open
        if self.mode == 'split' and not self.history_open:
            self.owner.apply_local_appearance({'gui_layout_mode': 'stage'})
            return
        self._layout_history(animate=True)

    def toggle_layout(self):
        mode = 'split' if self.mode == 'stage' else 'stage'
        self.history_open = mode == 'split'
        self.owner.apply_local_appearance({'gui_layout_mode': mode})

    def apply_state(self, state):
        previous = self.mode
        self.mode = state['gui_layout_mode']
        self.motion = state['gui_motion_level']
        if previous != self.mode:
            self.history_open = self.mode == 'split'
        self.chat_log.motion_level = self.motion
        if self.motion == 'off' or not state.get('visible', True):
            self.panel_animation.stop()
            self._panel_done()
            self.reveal.stop()
            self._reveal(1.0)
            self.chat_log.stop_animations()
        self.stage.apply_state(state)
        theme = (state['gui_visual_theme'], state['background'] == 'night')
        if theme != self._theme:
            self._theme = theme
            from gui_theme import atelier_style_sheet
            self.owner.setStyleSheet(atelier_style_sheet(theme[1], classic=theme[0] == 'classic'))
            self.subtitle.setText(('CLASSIC' if theme[0] == 'classic' else 'ROSE ATELIER')
                                  + '  /  A little space, just for us.')
        events = state.get('events', [])
        self.stage.setToolTip('\n'.join(event['name'] for event in events))
        self._layout_history(animate=False, preserve_animation=True)

    def _layout_history(self, animate=False, preserve_animation=False):
        show = self.history_open or self.mode == 'split'
        wide = self.width() >= 960
        self._wide = wide
        self.history_button.setChecked(show)
        self.stage.setVisible(wide or not show)
        target = min(max(320, round(self.width() * .36)), max(300, self.width() - 480)) if wide and show else 0
        if not wide and show:
            target = max(300, self.width() - 40)
        if target != self._target_width and self._scroll_restore is None:
            self._scroll_restore = (self.chat_log.verticalScrollBar().value(), self.chat_log._stick_bottom)
        if preserve_animation and self.panel_animation.state() == QVariantAnimation.State.Running:
            return
        if animate and wide and self.motion != 'off' and self.isVisible():
            self.panel_animation.stop()
            self.history_panel.show()
            self.panel_animation.setDuration(220 if self.motion == 'subtle' else 100)
            self.panel_animation.setStartValue(self.history_panel.width() if self._target_width else 0)
            self.panel_animation.setEndValue(target)
            self._target_width = target
            self.panel_animation.start()
        else:
            self.panel_animation.stop()
            self._target_width = target
            self._panel_done()
        self.latest.setVisible(self.mode == 'stage')
        self._place_latest()

    def _panel_width(self, value):
        self.history_panel.setFixedWidth(max(0, int(value)))

    def _panel_done(self):
        self.history_panel.setVisible(self._target_width > 0)
        self.history_panel.setFixedWidth(self._target_width)
        QTimer.singleShot(0, self._restore_scroll)

    def _restore_scroll(self):
        if self._scroll_restore is None:
            return
        value, bottom = self._scroll_restore
        self.chat_log._stick_bottom = bottom
        if bottom:
            self.chat_log.jump_to_latest()
        else:
            self.chat_log.verticalScrollBar().setValue(value)
        if self.history_panel.isVisible():
            self._scroll_restore = None

    def _place_latest(self):
        width = min(1000, max(120, self.stage.width() - 40))
        stage_h = max(120, self.stage.height())
        max_h = min(178, max(72, round(stage_h * 0.36)))
        height = min(max_h, max(72, round(stage_h * 0.26)))
        offset = round(6 * (1 - self._reveal_progress)) if self.motion == 'subtle' else 0
        resting_top = self.stage.height() - height - 16
        resting_rect = QRect((self.stage.width() - width) // 2, resting_top, width, height)
        self.latest.setGeometry(resting_rect.x(), resting_top + offset, width, height)
        self.stage.table_obstacle = QRectF(self.latest.geometry()) if self.mode == 'stage' else QRectF()
        self.stage.set_dialogue_rect(resting_rect if self.mode == 'stage' else QRect())
        self.stage.decor.update()
        self.latest.raise_()

    def _reveal(self, value):
        self._reveal_progress = float(value)
        self.latest_effect.setOpacity(float(value))
        self._place_latest()

    def _message_added(self, bubble):
        if bubble.role == 'user':
            self._latest_user = bubble
        elif bubble.role == 'monika':
            self._latest_monika = bubble
            self.reply.verticalScrollBar().setValue(0)
        else:
            return
        bubble.body_changed.connect(lambda text, source=bubble: self._body_changed(source, text))
        self._body_changed(bubble, bubble.body_label.text())
        if self.motion != 'off' and self.latest.isVisible():
            self.reveal.stop()
            self.reveal.setDuration(180 if self.motion == 'subtle' else 100)
            self.reveal.setStartValue(.3)
            self.reveal.setEndValue(1.0)
            self.reveal.start()

    def _body_changed(self, bubble, text):
        if bubble is self._latest_user:
            # Latest user preview is compact; its full body stays selectable in History.
            self.user_line.setText('You  /  ' + text)
            self.user_line.setToolTip(text)
            self.user_line.setVisible(bool(text))
        elif bubble is self._latest_monika:
            bar = self.reply.verticalScrollBar()
            previous, bottom = bar.value(), bar.value() >= bar.maximum() - 4
            self.reply.setPlainText(text)
            bar.setValue(bar.maximum() if bottom else previous)

    def _cleared(self):
        self._latest_user = self._latest_monika = None
        self.user_line.clear()
        self.user_line.hide()
        self.reply.clear()

    def notify(self, text):
        self._notifications.append(text)
        self._notifications = self._notifications[-200:]
        self._last_notice = text
        self._elide_notice()
        self.notice_label.setToolTip(text)
        important = any(term in text.lower() for term in ('error', 'failed', 'denied', 'permission', 'approval', 'disabled'))
        dark_bg = bool(self._theme and (self._theme[1] or self._theme[0] == 'classic'))
        notice_color = '#f497ad' if dark_bg else '#aa314e'
        self.notice_label.setStyleSheet(f'color: {notice_color}; font-weight: 600;' if important else '')
        self.notifications_button.setText('Notifications' + (' !' if important else ''))

    def _elide_notice(self):
        self.notice_label.setText(self.notice_label.fontMetrics().elidedText(
            self._last_notice.replace('\n', ' '), Qt.TextElideMode.ElideRight, max(10, self.notice_label.width())))

    def _text_dialog(self, title, text, events=()):
        dialog = QDialog(self.owner)
        dialog.setWindowTitle(title)
        dialog.resize(660, 460)
        layout = QVBoxLayout(dialog)
        view = QPlainTextEdit()
        view.setReadOnly(True)
        view.setPlainText(text)
        layout.addWidget(view)
        if events:
            layout.addWidget(QLabel("Today's moments"))
            cards = QListWidget()
            cards.setObjectName('momentCards')
            cards.addItems([event['name'] for event in events])
            layout.addWidget(cards)
        close = QPushButton('Close')
        close.clicked.connect(dialog.accept)
        layout.addWidget(close)
        dialog.exec()

    def show_notifications(self):
        self._text_dialog('Notifications', '\n\n'.join(self._notifications))

    def show_details(self):
        meta = self._latest_monika.meta_label.text() if self._latest_monika and self._latest_monika.meta_label else ''
        events = self.stage.state.get('events', [])
        self._text_dialog('Companion details', self.context_label.text() + '\n\n' + meta
                          + '\n\nAvatar: ' + self.owner.avatar_status_text()
                          + '\n\n' + self.owner.voice_metrics.describe(), events)

    def set_voice(self, enabled):
        self.voice_action.setChecked(enabled)
        self.voice_button.setText('Voice on' if enabled else 'Voice off')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'panel_animation'):
            self._layout_history()
            self._elide_notice()

    def close_effects(self):
        self.stage.close_effects()
        self.panel_animation.stop()
        self.reveal.stop()
        self.chat_log.stop_animations()
