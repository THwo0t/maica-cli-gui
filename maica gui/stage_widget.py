"""Qt-only room, avatar host and bounded decorative overlay."""
from __future__ import annotations

import math
import time
from collections import OrderedDict

from PySide6.QtCore import Qt, QRect, QRectF, QPointF, QTimer, QVariantAnimation, QEasingCurve, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QFont, QRadialGradient
from PySide6.QtWidgets import QWidget, QLabel, QStackedWidget
from table_desk import draw_cups


class DecorLayer(QWidget):
    def __init__(self, stage):
        super().__init__(stage)
        self.stage = stage
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, _event):
        stage, state = self.stage, self.stage.state
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        subtle = state.get('gui_motion_level', 'subtle') == 'subtle'
        # A border-local halo does not alter or filter the WebEngine canvas.
        strength = 0.0
        if state.get('speaking') and subtle:
            strength = state.get('amplitude', 0) * 0.5
        elif state.get('thinking') and subtle:
            strength = 0.10 + 0.06 * math.sin(time.monotonic() * 2.0)
        elif state.get('emotion') == 'gentle' and state.get('gui_romantic_effects_enabled', True):
            strength = 0.08
        if strength:
            gradient = QRadialGradient(w / 2, h * .44, max(w, h) * .65)
            gradient.setColorAt(0, QColor(255, 191, 144, 0))
            gradient.setColorAt(.65, QColor(255, 191, 144, 0))
            gradient.setColorAt(1, QColor(232, 161, 138, int(160 * strength)))
            painter.fillRect(self.rect(), gradient)
            painter.setPen(QPen(QColor(237, 172, 170, int(80 + 150 * strength)), 2))
            painter.drawRoundedRect(QRectF(2, 2, w - 4, h - 4), 22, 22)
        events = state.get('events', [])
        if events:
            event = events[0]
            scale = min(1.0, w / 1050, h / 680)
            painter.save()
            painter.translate(22, 24)
            painter.scale(scale, scale)
            painter.setPen(QPen(QColor('#c99b89'), 1))
            painter.setBrush(QColor(255, 249, 244, 238))
            painter.drawRoundedRect(QRectF(0, 0, 174, 108), 12, 12)
            painter.setFont(QFont('Noto Serif', 10))
            painter.setPen(QColor('#77594f'))
            painter.drawText(QRectF(12, 12, 150, 20), Qt.AlignmentFlag.AlignCenter, state.get('date', ''))
            painter.setFont(QFont('Noto Serif', 12))
            title = event['name'] + (f'  +{len(events) - 1}' if len(events) > 1 else '')
            painter.drawText(QRectF(12, 37, 150, 57), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, title)
            kind = event['kind']
            if kind in ('birthday', 'valentine'):
                flowers = stage.assets.pixmap('rose_atelier/birthday-roses.png')
                if not flowers.isNull():
                    painter.drawPixmap(QRectF(-8, max(110, (h - 215) / scale - 202), 135, 202), flowers, QRectF(flowers.rect()))
            elif kind == 'christmas':
                painter.setBrush(QColor('#708e79'))
                tree = QPainterPath()
                tree.moveTo(72, 132)
                tree.lineTo(25, 224)
                tree.lineTo(119, 224)
                tree.closeSubpath()
                painter.drawPath(tree)
                painter.setBrush(QColor('#e5ba78'))
                for x, y in ((65, 170), (86, 194), (51, 208)):
                    painter.drawEllipse(x, y, 7, 7)
            elif kind == 'halloween':
                painter.setBrush(QColor('#dc9b73'))
                painter.drawEllipse(28, 137, 78, 60)
                painter.drawLine(65, 135, 69, 122)
            elif kind == 'new_year':
                painter.setPen(QPen(QColor('#c19a61'), 2))
                for i in range(8):
                    angle = i * math.pi / 4
                    painter.drawLine(QPointF(70 + math.cos(angle) * 13, 165 + math.sin(angle) * 13),
                                     QPointF(70 + math.cos(angle) * 33, 165 + math.sin(angle) * 33))
            painter.restore()
        remaining = state.get('spark_until', 0) - time.monotonic()
        if subtle and remaining > 0 and state.get('visible', True):
            progress = max(0, min(1, 1 - remaining / 1.8))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(215, 154, 131, int(170 * math.sin(math.pi * progress))))
            for i in range(7):
                x = w * (.72 + .025 * math.sin(i * 2.1))
                y = h * .38 - progress * 35 + i * 11
                radius = 2 + i % 3
                painter.drawEllipse(QRectF(x, y, radius * 2, radius * 2))
        if stage.table_snapshot.get('phase') in {'waiting', 'together'}:
            remaining = stage.cup_until - time.monotonic()
            pulse = 1 - max(0, min(1, remaining / 1.2)) if subtle else 0
            draw_cups(painter, stage.table_bounds(), stage.table_snapshot['kind'], pulse)
        painter.end()


class StageWidget(QWidget):
    avatar_resized = Signal()

    def __init__(self, assets, parent=None):
        super().__init__(parent)
        self.assets = assets
        self.state = {}
        self.table_snapshot = {}
        self.table_obstacle = QRectF()
        self._dialogue_rect = QRect()
        self._last_avatar_ratio = 1.0
        self.cup_until = 0.0
        self.background_key = None
        self.background = None
        self.old_background = None
        self.fade = 1.0
        self.scaled_cache = OrderedDict()
        self.cache_builds = 0
        self.avatar_label = QLabel(self)
        self.avatar_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.avatar_stack = QStackedWidget(self)
        self.avatar_stack.setStyleSheet('QStackedWidget { background: transparent; border: none; }')
        self.avatar_stack.addWidget(self.avatar_label)
        self.avatar_stack.currentChanged.connect(self._on_avatar_widget_changed)
        self.decor = DecorLayer(self)
        self.animation = QVariantAnimation(self)
        self.animation.setEasingCurve(QEasingCurve.Type.InOutSine)
        self.animation.valueChanged.connect(self._fade)
        self.animation.finished.connect(self._fade_finished)
        self.timer = QTimer(self)
        self.timer.setInterval(34)
        self.timer.timeout.connect(self._animate)
        self.geometry_timer = QTimer(self)
        self.geometry_timer.setSingleShot(True)
        self.geometry_timer.timeout.connect(self.avatar_resized)
        self.setMinimumSize(200, 200)

    def apply_state(self, state):
        self.state = dict(state)
        if state.get('gui_motion_level', 'subtle') != 'subtle' or not state.get('visible', True):
            self.cup_until = 0.0
        key = (state.get('gui_visual_theme', 'rose_gold'), state.get('background', 'day'))
        if key != self.background_key:
            self.background_key = key
            self.old_background = self.background
            self.background = self.assets.scene_background(*key)
            self.animation.stop()
            duration = {'off': 0, 'reduced': 120, 'subtle': 600}[state.get('gui_motion_level', 'subtle')]
            if self.old_background is not None and duration and self.isVisible():
                self.animation.setDuration(duration)
                self.animation.setStartValue(0.0)
                self.animation.setEndValue(1.0)
                self.animation.start()
            else:
                self.fade = 1.0
        if state.get('gui_motion_level') == 'off' or not state.get('visible', True):
            self.animation.stop()
            self._fade_finished()
        self._sync_timer()
        self.decor.update()
        self.update()

    def set_table_state(self, snapshot):
        self.table_snapshot = dict(snapshot)
        self.cup_until = (time.monotonic() + 1.2 if self.isVisible()
                          and self.state.get('visible', True)
                          and self.state.get('gui_motion_level', 'subtle') == 'subtle'
                          and snapshot.get('phase') in {'waiting', 'together'} else 0.0)
        self._sync_timer()
        self.decor.update()

    def table_bounds(self):
        width = min(150, self.width() * .21)
        height = width * 116 / 200
        bottom = (self.table_obstacle.top() - 12 if not self.table_obstacle.isEmpty()
                  else self.height() * .86)
        return QRectF(self.width() - width - 22, max(8, bottom - height), width, height)

    def _sync_timer(self):
        active = (self.isVisible() and self.state.get('visible', True)
                  and self.state.get('gui_motion_level', 'subtle') == 'subtle'
                  and (self.state.get('thinking') or self.state.get('spark_until', 0) > time.monotonic()
                       or self.cup_until > time.monotonic()))
        if active and not self.timer.isActive():
            self.timer.start()
        elif not active:
            self.timer.stop()

    def _animate(self):
        self.decor.update()
        self._sync_timer()

    def _fade(self, value):
        self.fade = float(value)
        self.update()

    def _fade_finished(self):
        self.fade = 1.0
        self.old_background = None
        self.update()

    def _scaled(self, pixmap):
        dpr = self.devicePixelRatioF()
        key = (pixmap.cacheKey(), self.width(), self.height(), dpr)
        if key not in self.scaled_cache:
            scaled = pixmap.scaled(round(self.width() * dpr), round(self.height() * dpr),
                                   Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                   Qt.TransformationMode.SmoothTransformation)
            scaled.setDevicePixelRatio(dpr)
            self.scaled_cache[key] = scaled
            self.cache_builds += 1
            while len(self.scaled_cache) > 4:
                self.scaled_cache.popitem(last=False)
        self.scaled_cache.move_to_end(key)
        return self.scaled_cache[key]

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.rect()), 22, 22)
        painter.setClipPath(clip)
        painter.fillRect(self.rect(), QColor('#e4cfc4'))
        for pixmap, opacity in ((self.old_background, 1.0), (self.background, self.fade)):
            if pixmap is None or pixmap.isNull():
                continue
            scaled = self._scaled(pixmap)
            painter.setOpacity(opacity)
            painter.drawPixmap(round((self.width() - scaled.deviceIndependentSize().width()) / 2),
                               round((self.height() - scaled.deviceIndependentSize().height()) / 2), scaled)
        painter.end()

    def set_dialogue_rect(self, rect: QRect) -> None:
        normalized = QRect(rect) if rect and not rect.isEmpty() else QRect()
        if normalized == self._dialogue_rect:
            return
        self._dialogue_rect = normalized
        self._sync_avatar_geometry(schedule_refresh=True)

    def _uses_dialogue_clearance(self) -> bool:
        return (
            not self._dialogue_rect.isEmpty()
            and self.avatar_stack.currentWidget() is not self.avatar_label
        )

    def dialogue_visible_height_ratio(self) -> float:
        full_h = max(100, self.height() - 12)
        if self._dialogue_rect.isEmpty():
            return 1.0
        clipped_h = max(48, min(full_h, self._dialogue_rect.top() - 8))
        return max(0.25, min(1.0, clipped_h / full_h))

    def _avatar_target_rect(self) -> QRect:
        full_h = max(100, self.height() - 12)
        if self._uses_dialogue_clearance():
            clipped_h = max(48, min(full_h, self._dialogue_rect.top() - 8))
            return QRect(0, 8, self.width(), clipped_h)
        return QRect(0, 8, self.width(), full_h)

    def _sync_avatar_geometry(self, *, schedule_refresh: bool = False) -> None:
        target = self._avatar_target_rect()
        ratio = self.dialogue_visible_height_ratio() if self._uses_dialogue_clearance() else 1.0
        changed = target != self.avatar_stack.geometry() or abs(ratio - self._last_avatar_ratio) > 1e-4
        if target != self.avatar_stack.geometry():
            self.avatar_stack.setGeometry(target)
        self._last_avatar_ratio = ratio
        if schedule_refresh and changed:
            self.geometry_timer.start(0)

    def _on_avatar_widget_changed(self, _index: int) -> None:
        self._sync_avatar_geometry(schedule_refresh=True)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # The entire existing 1280x850 PNG sprite remains intact, including its desk;
        # translucent QWebEngineView avatars (QQuickWidget WA_AlwaysStackOnTop) stay
        # strictly above the stage dialogue card so they never occlude dialogue text.
        self._sync_avatar_geometry(schedule_refresh=False)
        self.decor.setGeometry(self.rect())
        self.decor.raise_()
        self.avatar_resized.emit()
        self.geometry_timer.start(0)

    def hideEvent(self, event):
        self.cup_until = 0.0
        self.timer.stop()
        self.animation.stop()
        self._fade_finished()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.geometry_timer.start(0)
        self._sync_timer()

    def close_effects(self):
        self.cup_until = 0.0
        self.timer.stop()
        self.geometry_timer.stop()
        self.animation.stop()
