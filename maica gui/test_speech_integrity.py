"""Deterministic speech ownership and local renderer security regressions."""
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import uuid

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from PySide6.QtCore import QObject, QUrl, Signal
from PySide6.QtWidgets import QApplication, QLabel
from speech import SpeechController
from speech_text import SentenceSegmenter, StreamingSpeechFilter
from live2d_access import Live2DResourcePolicy

APP = QApplication.instance() or QApplication([])


class Player(QObject):
    started = Signal(str)
    amplitude = Signal(float)
    amplitude_for = Signal(str, float)
    finished = Signal(str)
    failed = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.paths = []
        self.texts = []

    def play(self, path):
        self.paths.append(str(path))
        self.texts.append(Path(path).read_text(encoding='utf-8'))
        self.started.emit(str(path))

    def configure(self, *_args):
        pass

    def stop(self):
        pass


def wait_until(predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        APP.processEvents()
        time.sleep(.005)
    assert predicate(), 'Asynchronous test did not complete'


class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.player = Player()
        self.gate = threading.Event()
        self.gate.set()
        self.created = []
        owner = self
        class Provider:
            def synthesize_file(self, text, token):
                owner.gate.wait(3)
                path = owner.root / (uuid.uuid4().hex + '.wav')
                path.write_text(text, encoding='utf-8')
                owner.created.append(path)
                return path
        self.controller = SpeechController({'language': 'en'}, provider_factory=lambda _: Provider(), player=self.player)
        self.events = []
        self.controller.event.connect(self.events.append)

    def tearDown(self):
        self.gate.set()
        self.controller.close()
        self.controller._executor.shutdown(wait=True, cancel_futures=True)
        APP.processEvents()
        self.temp.cleanup()

    def play(self, turn, text):
        before = len(self.player.paths)
        self.controller.begin(turn)
        self.controller.finish(turn, text)
        wait_until(lambda: len(self.player.paths) > before)
        return self.player.paths[-1]

    def test_metadata_across_every_character(self):
        text = '[smile] Hello. (She nods. And smiles.) *Looks up. Shyly.* Stay here.'
        self.controller.begin('one')
        for char in text:
            self.controller.append_text('one', char)
        self.controller.finish('one', 'Hello. Stay here.')
        wait_until(lambda: bool(self.player.paths))
        self.player.finished.emit(self.player.paths[-1])
        wait_until(lambda: len(self.player.paths) == 2)
        self.assertEqual(self.player.texts, ['Hello.', 'Stay here.'])

    def test_late_finished_error_and_amplitude_cannot_advance_new_session(self):
        old = self.play('old', 'Old voice.')
        new = self.play('new', 'New voice. Next sentence.')
        session = self.controller._session
        self.player.finished.emit(old)
        self.player.failed.emit(old, 'late error')
        count = len(self.events)
        self.player.amplitude_for.emit(old, 1.0)
        self.assertEqual(len(self.events), count)
        self.assertEqual(session.next_play, 0)
        self.assertEqual(str(session.active.path), new)
        self.assertFalse(Path(old).exists())
        self.player.finished.emit(new)
        wait_until(lambda: len(self.player.paths) == 3)

    def test_close_cleans_late_and_active_artifacts(self):
        self.play('first', 'Playing voice.')
        self.gate.clear()
        self.controller.begin('late')
        self.controller.finish('late', 'Pending voice.')
        time.sleep(.02)
        self.controller.close()
        self.gate.set()
        self.controller._executor.shutdown(wait=True)
        APP.processEvents()
        self.assertFalse(list(self.root.iterdir()))

    def test_final_rewrite_replaces_draft(self):
        self.controller.begin('same')
        self.controller.append_text('same', 'Draft reply. ')
        wait_until(lambda: bool(self.player.paths))
        old = self.player.paths[-1]
        self.controller.finish('same', 'Correct reply.')
        wait_until(lambda: len(self.player.paths) == 2)
        self.player.finished.emit(old)
        self.assertEqual(self.controller._session.next_play, 0)
        self.assertEqual(self.player.texts, ['Draft reply.', 'Correct reply.'])

    def test_json_and_code_wait_for_final(self):
        for raw in ('{"text": "Hello.", "emotion": "smile"}', '```json\n{"text": "Hello."}\n```'):
            self.controller.begin(raw)
            for char in raw:
                self.controller.append_text(raw, char)
            self.assertEqual(self.controller._session.next_sequence, 0)
            self.controller.cancel()

    def test_language_snapshot_and_concurrency_limit(self):
        self.controller.begin('one')
        self.controller.configure({'language': 'zh', 'speech_max_concurrency': 2})
        self.assertEqual(self.controller._session.config['language'], 'en')
        self.assertEqual(SpeechController._configured_workers({'speech_max_concurrency': 10}), 2)

    def test_active_turn_identity_tracks_quiet_output_reset(self):
        self.assertEqual(self.controller.active_turn_id, '')
        self.controller.begin('one')
        self.assertEqual(self.controller.active_turn_id, 'one')
        self.controller.configure({'audio_output_device': 'Synthetic output'})
        self.assertEqual(self.controller.active_turn_id, '')
        self.controller.begin('two')
        self.controller.close()
        self.assertEqual(self.controller.active_turn_id, '')


class TextTests(unittest.TestCase):
    def test_decimals_abbreviations_ellipsis_and_chinese(self):
        segmenter = SentenceSegmenter()
        self.assertEqual(segmenter.feed('Dr. Ada measured 3.'), [])
        self.assertEqual(segmenter.feed('14 units. Fine... Wait?! ', final=True),
                         ['Dr. Ada measured 3.14 units.', 'Fine...', 'Wait?!'])
        self.assertEqual(SentenceSegmenter().feed('你好！！真的……好。', final=True), ['你好！！', '真的……', '好。'])

    def test_unclosed_actions_never_escape(self):
        filter_ = StreamingSpeechFilter()
        self.assertEqual(filter_.feed('Hi. (turns ['), 'Hi.  ')
        self.assertEqual(filter_.feed('smile] toward you. Still moving'), '')
        self.assertEqual(filter_.feed(') Welcome.'), ' Welcome.')

    def test_resource_allowlist_and_replaced_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            web = root / 'web'
            web.mkdir()
            (web / 'index.html').write_text('test', encoding='utf-8')
            model = root / 'model.model3.json'
            model.write_text(json.dumps({'FileReferences': {'Moc': 'model.moc3'}}), encoding='utf-8')
            moc = root / 'model.moc3'
            moc.write_bytes(b'MOC3')
            core = root / 'core.js'
            core.write_text('test', encoding='utf-8')
            private = root / 'private.txt'
            private.write_text('test only', encoding='utf-8')
            policy = Live2DResourcePolicy(web, model, core)
            self.assertTrue(policy.allows(QUrl.fromLocalFile(str(moc))))
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(moc)), script=True))
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(private))))
            self.assertFalse(policy.allows(QUrl('https://example.com')))
            self.assertFalse(policy.allows(QUrl('data:text/html,test')))
            moc.unlink()
            moc.symlink_to(private)
            self.assertFalse(policy.allows(QUrl.fromLocalFile(str(moc))))

    def test_avatar_callbacks_queued_and_generation_guarded(self):
        from avatar_controller import AvatarController
        label = QLabel()
        controller = AvatarController.__new__(AvatarController)
        QObject.__init__(controller, label)
        controller._generation = 2
        calls = []
        controller.on_token = lambda text: calls.append((text, threading.get_ident()))
        from PySide6.QtCore import Qt
        controller._driver_event.connect(controller._dispatch_driver_event, Qt.ConnectionType.QueuedConnection)
        thread = threading.Thread(target=lambda: (controller._driver_event.emit(1, 'token', 'stale'), controller._driver_event.emit(2, 'token', 'fake-token')))
        thread.start()
        thread.join()
        self.assertFalse(calls)
        APP.processEvents()
        self.assertEqual(calls, [('fake-token', threading.get_ident())])


if __name__ == '__main__':
    unittest.main()
