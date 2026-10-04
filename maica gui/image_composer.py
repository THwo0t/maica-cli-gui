"""User-selected images: asynchronous local preparation, removable in-memory previews."""
from __future__ import annotations

import os
from pathlib import Path
import stat
import threading

from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QSize, Qt, Signal, Slot
from PySide6.QtGui import QImage, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import QWidget, QHBoxLayout, QLabel, QPushButton, QFileDialog

from image_attachments import (
    ImageAttachment, MAX_IMAGES, MAX_IMAGE_BYTES, MAX_SOURCE_BYTES,
    MAX_SOURCE_EDGE, MAX_SOURCE_PIXELS, MAX_IMAGE_EDGE,
)


def prepare_image(path: str) -> ImageAttachment:
    """Only invoked for explicit picker selections. Does not grant tools file access."""
    flags = os.O_RDONLY | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_CLOEXEC', 0)
    try:
        fd = os.open(path, flags)
        with os.fdopen(fd, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise ValueError('Choose a regular image file.')
            if info.st_size > MAX_SOURCE_BYTES:
                raise ValueError('Each source image must be 10 MiB or smaller.')
            data = stream.read(MAX_SOURCE_BYTES + 1)
        if len(data) > MAX_SOURCE_BYTES:
            raise ValueError('Each source image must be 10 MiB or smaller.')
    except OSError:
        raise ValueError('Cannot read the selected image. Check its location and permissions.') from None
    source = QBuffer()
    source.setData(QByteArray(data))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    reader = QImageReader(source)
    reader.setDecideFormatFromContent(True)
    if bytes(reader.format()).lower() not in {b'jpeg', b'jpg', b'png', b'gif', b'webp'}:
        raise ValueError('Choose a JPEG, PNG, GIF or WebP image.')
    size = reader.size()
    if (size.width() <= 0 or size.height() <= 0 or max(size.width(), size.height()) > MAX_SOURCE_EDGE
            or size.width() * size.height() > MAX_SOURCE_PIXELS):
        raise ValueError('Image exceeds 8192 pixels per side or 24 megapixels, or has invalid dimensions.')
    animated = reader.supportsAnimation()
    reader.setAutoTransform(True)
    reader.setScaledSize(size.scaled(QSize(MAX_IMAGE_EDGE, MAX_IMAGE_EDGE), Qt.AspectRatioMode.KeepAspectRatio)
                         if max(size.width(), size.height()) > MAX_IMAGE_EDGE else size)
    decoded = reader.read()
    if decoded.isNull():
        raise ValueError('The selected image is damaged or cannot be decoded.')
    if max(decoded.width(), decoded.height()) > MAX_IMAGE_EDGE:
        decoded = decoded.scaled(MAX_IMAGE_EDGE, MAX_IMAGE_EDGE, Qt.AspectRatioMode.KeepAspectRatio,
                                 Qt.TransformationMode.SmoothTransformation)
    # A fresh canvas strips EXIF/text metadata and gives transparent pixels a white background.
    clean = QImage(decoded.size(), QImage.Format.Format_RGB888)
    clean.fill(Qt.GlobalColor.white)
    painter = QPainter(clean)
    painter.drawImage(0, 0, decoded)
    painter.end()
    output = QBuffer()
    output.open(QIODevice.OpenModeFlag.WriteOnly)
    if not clean.save(output, 'JPEG', 90) or output.size() > MAX_IMAGE_BYTES:
        raise ValueError('The prepared image is too large. Choose a smaller image.')
    name = ''.join(char for char in Path(path).name if char.isprintable())[:80] or 'Image'
    return ImageAttachment(bytes(output.data()), clean.width(), clean.height(), name, animated)


class ImageComposer(QWidget):
    changed = Signal()
    error = Signal(str)
    _prepared = Signal(int, object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.images: tuple[ImageAttachment, ...] = ()
        self.loading = False
        self._busy = False
        self._closed = False
        self._ticket = 0
        self._preparation_thread = None
        self._cancel_preparation = threading.Event()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.button = QPushButton('Image')
        self.button.setProperty('btnRole', 'ghost')
        self.button.setToolTip('Attach images to the next message. Nothing is uploaded until Send.')
        self.button.clicked.connect(self.choose_images)
        layout.addWidget(self.button)
        self.tray = QWidget()
        self.tray_layout = QHBoxLayout(self.tray)
        self.tray_layout.setContentsMargins(0, 0, 0, 0)
        self.tray_layout.setSpacing(6)
        layout.addWidget(self.tray)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.info, 1)
        self.clear_button = QPushButton('Clear images')
        self.clear_button.clicked.connect(self.clear)
        layout.addWidget(self.clear_button)
        self._prepared.connect(self._accept, Qt.ConnectionType.QueuedConnection)
        self._refresh()

    @Slot()
    def choose_images(self):
        if self.loading or self._busy or self._closed:
            return
        paths, _ = QFileDialog.getOpenFileNames(self, 'Attach images (sent only when you press Send)', '',
                                              'Images (*.png *.jpg *.jpeg *.webp *.gif);;All files (*)')
        if paths:
            self.add_paths(paths)

    def add_paths(self, paths):
        if self.loading or self._busy or self._closed:
            return
        paths = tuple(paths)
        if not paths:
            return
        if self._preparation_thread is not None and self._preparation_thread.is_alive():
            self.error.emit('Previous image preparation is finishing. Please try again in a moment.')
            return
        if len(self.images) + len(paths) > MAX_IMAGES:
            self.error.emit(f'Attach at most {MAX_IMAGES} images per message. Remove an image first.')
            return
        self._ticket += 1
        ticket = self._ticket
        self.loading = True
        self._cancel_preparation = threading.Event()
        cancelled = self._cancel_preparation
        self._refresh()
        self.changed.emit()

        def run():
            images, error = (), ''
            try:
                prepared = []
                for path in paths:
                    if cancelled.is_set():
                        return
                    prepared.append(prepare_image(path))
                images = tuple(prepared)
            except Exception as exc:
                # Do not leak full file paths or unexpected decoder exception details.
                error = str(exc) if isinstance(exc, ValueError) else 'Image preparation failed. Try another file.'
            try:
                self._prepared.emit(ticket, images, error)
            except RuntimeError:
                pass  # The window was destroyed while decoding.
        self._preparation_thread = threading.Thread(target=run, daemon=True, name='maica-image-preparation')
        self._preparation_thread.start()

    @Slot(int, object, str)
    def _accept(self, ticket, images, error):
        if self._closed or ticket != self._ticket:
            return
        # This signal is terminal: the worker has no decoding left, even if its
        # Python thread is still returning from emit when the queued slot runs.
        self._preparation_thread = None
        self.loading = False
        if error:
            self.error.emit(error)
        else:
            self.images += tuple(images)
        self._refresh()
        self.changed.emit()

    def remove(self, index):
        if self._busy or self.loading:
            return
        self.images = tuple(image for i, image in enumerate(self.images) if i != index)
        self._refresh()
        self.changed.emit()

    def clear(self):
        self._cancel_preparation.set()
        self._ticket += 1
        self.loading = False
        self.images = ()
        self._refresh()
        self.changed.emit()

    def take(self):
        if self.loading:
            raise ValueError('Please wait for image preparation to finish.')
        images = self.images
        self.clear()
        return images

    def set_busy(self, busy):
        self._busy = busy
        self._refresh()

    def shutdown(self):
        self._closed = True
        self.clear()

    def _refresh(self):
        while self.tray_layout.count():
            child = self.tray_layout.takeAt(0).widget()
            child.hide()
            child.deleteLater()
        for i, image in enumerate(self.images):
            item = QWidget()
            row = QHBoxLayout(item)
            row.setContentsMargins(0, 0, 0, 0)
            thumbnail = QLabel()
            pixmap = QPixmap()
            pixmap.loadFromData(image.data, 'JPEG')
            thumbnail.setPixmap(pixmap.scaled(52, 42, Qt.AspectRatioMode.KeepAspectRatio,
                                               Qt.TransformationMode.SmoothTransformation))
            thumbnail.setToolTip(f'{image.name} ({image.width} x {image.height})')
            row.addWidget(thumbnail)
            remove = QPushButton('x')
            remove.setAccessibleName(f'Remove image {i + 1}')
            remove.setToolTip(f'Remove image {i + 1}')
            remove.clicked.connect(lambda checked=False, index=i: self.remove(index))
            remove.setEnabled(not self._busy and not self.loading)
            row.addWidget(remove)
            self.tray_layout.addWidget(item)
        self.tray.setVisible(bool(self.images))
        self.clear_button.setVisible(bool(self.images) or self.loading)
        self.clear_button.setEnabled(not self._busy)
        self.button.setEnabled(not self._busy and not self.loading and len(self.images) < MAX_IMAGES)
        text = 'Preparing locally...' if self.loading else (
            f'{len(self.images)} image(s). Sent with Send; not saved.' if self.images else '')
        if any(image.first_frame_only for image in self.images):
            text += ' Animated images: first frame only.'
        self.info.setText(text)
        self.info.setWordWrap(True)
