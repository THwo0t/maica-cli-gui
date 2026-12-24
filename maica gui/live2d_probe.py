"""Render a real local model in isolation; never open the Engine or user state."""
import argparse
import json
from pathlib import Path
import sys
import time

from PySide6.QtWidgets import QApplication, QLabel, QStackedWidget
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtGui import QImage
from avatar_live2d import EmbeddedLive2DDriver
from live2d_model import builtin_live2d_model_path


def pump(app, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)


def has_visual_content(image: QImage) -> bool:
    if image.isNull():
        return False
    rgba = image.convertToFormat(QImage.Format.Format_RGBA8888)
    pixels = bytes(rgba.constBits())
    background = pixels[:4]
    return any(pixels[offset + 3] and pixels[offset:offset + 4] != background
               for offset in range(0, len(pixels), 4))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', type=Path, help='Defaults to the bundled Monika .p2lrt model')
    parser.add_argument('--core', type=Path, help='Required only for Cubism 4 (.model3.json) models')
    parser.add_argument('--mapping', type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--load-only', action='store_true',
                        help='Check compiled source compatibility, not motion bindings or a finished rig')
    args = parser.parse_args()
    model_path = args.model.resolve() if args.model else builtin_live2d_model_path()
    if model_path is None:
        raise RuntimeError('No Live2D model supplied and built-in Monika .p2lrt is missing')
    if model_path.suffix.lower() != '.p2lrt' and args.core is None:
        parser.error('--core is required for Cubism 4 (.model3.json) models')
    app = QApplication.instance() or QApplication([])
    stack = QStackedWidget()
    stack.resize(600, 760)
    png = QLabel('Loading local avatar')
    stack.addWidget(png)
    statuses = []
    driver = EmbeddedLive2DDriver({
        'avatar_backend': 'embedded_live2d',
        'live2d_model_path': str(model_path),
        'live2d_core_path': str(args.core.resolve()) if args.core else '',
        'live2d_expression_map_path': str(args.mapping.resolve()) if args.mapping else '',
    }, stack, png, on_status=statuses.append)
    stack.show()
    driver.start()
    try:
        deadline = time.monotonic() + 30
        while 'model.loaded' not in statuses and time.monotonic() < deadline:
            pump(app, .05)
            if any(status.startswith(('error:', 'unavailable:')) for status in statuses):
                raise RuntimeError(statuses[-1])
        if 'model.loaded' not in statuses:
            raise RuntimeError('Real renderer did not report model.loaded')
        args.output.mkdir(parents=True, exist_ok=True)
        pump(app, .5)
        driver.inspect()
        pump(app, .1)
        before = dict(driver.capabilities)
        if not before.get('parameters') or not before.get('frames'):
            raise RuntimeError('Loaded model has no live parameters or rendered frames')
        if before.get('modelBounds', {}).get('width', 0) < 200:
            raise RuntimeError('Avatar does not fill its intended stage')
        frame = driver.view.grab().toImage()
        if not frame.save(str(args.output / 'idle.png')):
            raise RuntimeError('Could not save the isolated renderer capture')
        if not has_visual_content(frame):
            raise RuntimeError('Renderer capture is blank; loaded metadata is not visual acceptance')
        if args.load_only:
            report = {'loaded': True, 'capabilities': before, 'statuses': statuses,
                      'scope': 'Compiled-model load only; no motion-binding or visual-completion acceptance'}
            (args.output / 'report.json').write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            print(json.dumps({'loaded': True, 'load_only': True,
                              'parameters': len(before['parameters'])}))
            return 0
        driver.set_speaking(True)
        driver.set_mouth_open(.8)
        pump(app, .7)
        driver.inspect()
        pump(app, .1)
        speaking = dict(driver.capabilities)
        mouth = set(before['mouthParameters'])
        if mouth and not any(entry['id'] in mouth and entry['value'] > .3 for entry in speaking['parameters']):
            raise RuntimeError('Speech events did not open a real model mouth parameter')
        driver.view.grab().save(str(args.output / 'speaking.png'))
        driver.set_emotion('shy')
        pump(app, .5)
        driver.view.grab().save(str(args.output / 'shy.png'))
        driver.set_speaking(False)
        stack.hide()
        pump(app, .15)
        driver.inspect()
        pump(app, .1)
        paused = dict(driver.capabilities)
        pump(app, .2)
        driver.inspect()
        pump(app, .1)
        if driver.capabilities.get('frames') != paused.get('frames'):
            raise RuntimeError('Hidden model is still rendering')
        stack.show()
        pump(app, .3)
        driver.inspect()
        pump(app, .1)
        if driver.capabilities.get('frames', 0) <= paused.get('frames', 0):
            raise RuntimeError('Visible model did not resume rendering')
        report = {'loaded': True, 'idle': before, 'speaking': speaking, 'pause_resume': True,
                  'statuses': statuses, 'scope': 'Real Cubism rig, local renderer, no chat or TTS API'}
        (args.output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
        print(json.dumps({'loaded': True, 'parameters': len(before['parameters']),
                          'mouth_parameters': before['mouthParameters'], 'pause_resume': True}))
        return 0
    finally:
        driver.dispose()
        stack.close()
        pump(app, .1)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        app.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


if __name__ == '__main__':
    raise SystemExit(main())
