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
from tts import clean_tts_text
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
        self.current_path = ''

    def play(self, path):
        self.current_path = str(path)
        self.paths.append(str(path))
        self.texts.append(Path(path).read_text(encoding='utf-8'))
        self.started.emit(str(path))

    def configure(self, *_args):
        pass

    def stop(self):
        self.current_path = ''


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

    def test_final_only_voice_filters_long_nested_and_unclosed_annotations(self):
        text = 'Hello. (' + 'stageword ' * 30 + ') (smiles (softly) while nodding) Stay here. [unfinished action'
        self.controller.begin('one')
        self.controller.finish('one', text)
        wait_until(lambda: bool(self.player.paths))
        self.player.finished.emit(self.player.paths[-1])
        wait_until(lambda: len(self.player.paths) == 2)
        self.assertEqual(self.player.texts, ['Hello.', 'Stay here.'])
        self.player.finished.emit(self.player.paths[-1])
        wait_until(lambda: self.controller._session is None)

    def test_blocked_code_stream_only_speaks_clean_final(self):
        text = 'Hello. ```python\ninternal_command()\n``` Stay here.'
        self.gate.clear()
        self.controller.begin('one')
        for char in text:
            self.controller.append_text('one', char)
        self.assertTrue(self.controller._session.blocked)
        self.controller.finish('one', text)
        self.gate.set()
        wait_until(lambda: bool(self.player.paths))
        self.player.finished.emit(self.player.paths[-1])
        wait_until(lambda: len(self.player.paths) >= 2)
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

    def test_finished_callback_observes_retired_session_and_preserves_next_voice(self):
        old = self.play('old', 'Old voice.')
        metrics, retired = [], []
        self.controller.metrics_ready.connect(metrics.append)

        def replace(event):
            if event['kind'] == 'speech.finished' and event['payload']['turn_id'] == 'old':
                retired.append(self.controller.active_turn_id)
                self.play('new', 'New voice.')

        self.controller.event.connect(replace)
        self.player.finished.emit(old)
        self.assertEqual(retired, [''])
        self.assertEqual([item['status'] for item in metrics], ['finished'])
        self.assertEqual(self.controller.active_turn_id, 'new')
        self.assertEqual(self.player.current_path, self.player.paths[-1])

    def test_cancel_metrics_callback_cannot_stop_replacement_voice(self):
        old = self.play('old', 'Old voice.')
        token = self.controller._session.token
        retired = []

        def replace(summary):
            if summary and summary['status'] == 'cancelled':
                retired.append((token.cancelled, Path(old).exists(), self.player.current_path))
                self.play('new', 'New voice.')

        self.controller.metrics_ready.connect(replace)
        self.controller.cancel('explicit interruption')
        self.controller.metrics_ready.disconnect(replace)
        self.assertEqual(retired, [(True, False, '')])
        self.assertEqual(self.controller.active_turn_id, 'new')
        self.assertEqual(self.player.current_path, self.player.paths[-1])

    def test_finished_metrics_callback_closing_controller_does_not_reclassify_completion(self):
        old = self.play('old', 'Old voice.')
        metrics = []
        self.controller.metrics_ready.connect(metrics.append)

        def close_after_finish(summary):
            if summary and summary['status'] == 'finished':
                self.controller.close()

        self.controller.metrics_ready.connect(close_after_finish)
        self.player.finished.emit(old)
        self.assertEqual([item['status'] for item in metrics], ['finished'])
        self.assertIsNone(self.controller._session)
        self.assertFalse(list(self.root.iterdir()))

    def test_finished_callback_in_queue_mode_starts_next_without_false_cancellation(self):
        self.controller.configure({'language': 'en', 'speech_queue_behavior': 'queue'})
        old = self.play('old', 'Old voice.')
        metrics, retired = [], []
        self.controller.metrics_ready.connect(metrics.append)

        def enqueue(event):
            if event['kind'] == 'speech.finished' and event['payload']['turn_id'] == 'old':
                retired.append(self.controller.active_turn_id)
                self.controller.begin('new')
                self.controller.finish('new', 'New voice.')

        self.controller.event.connect(enqueue)
        self.player.finished.emit(old)
        wait_until(lambda: len(self.player.paths) == 2)
        self.assertEqual(retired, [''])
        self.assertEqual([item['status'] for item in metrics], ['finished'])
        self.assertEqual(self.controller.active_turn_id, 'new')

    def test_audio_finished_callback_sees_completed_segment_state(self):
        old = self.play('old', 'Old voice.')
        session = self.controller._session
        retired = []

        def inspect(event):
            if event['kind'] == 'audio.finished':
                retired.append((session.active, session.playing, session.next_play))

        self.controller.event.connect(inspect)
        self.player.finished.emit(old)
        self.assertEqual(retired, [(None, False, 1)])
        self.assertIsNone(self.controller._session)

    def test_queue_promotes_once_and_ignores_duplicate_old_completion(self):
        self.controller.configure({'language': 'en', 'speech_queue_behavior': 'queue'})
        old = self.play('old', 'Old voice.')
        metrics = []
        self.controller.metrics_ready.connect(metrics.append)
        for turn in ('second', 'third'):
            self.controller.begin(turn)
            self.controller.finish(turn, turn.capitalize() + ' voice.')
        self.player.finished.emit(old)
        wait_until(lambda: len(self.player.paths) == 2)
        second = self.player.paths[-1]
        self.player.finished.emit(old)
        self.assertEqual(self.controller.active_turn_id, 'second')
        self.assertEqual(self.player.current_path, second)
        self.player.finished.emit(second)
        wait_until(lambda: len(self.player.paths) == 3)
        self.player.finished.emit(self.player.paths[-1])
        self.assertIsNone(self.controller._session)
        self.assertEqual(self.player.texts, ['Old voice.', 'Second voice.', 'Third voice.'])
        self.assertEqual([item['status'] for item in metrics], ['finished'] * 3)
        self.assertFalse(list(self.root.iterdir()))

    def test_failure_callback_replacement_suppresses_old_followup_errors(self):
        self.controller.begin('old')
        old = self.controller._session
        old.input_finished = True
        old.next_sequence = 2
        old.failed = {0: 'first failure', 1: 'late failure'}

        def replace(event):
            if event['kind'] == 'speech.failed':
                self.play('new', 'New voice.')

        self.controller.event.connect(replace)
        self.controller._maybe_finish(old)
        failures = [event['payload']['error'] for event in self.events
                    if event['kind'] == 'speech.failed']
        self.assertEqual(failures, ['first failure'])
        self.assertEqual(self.controller.active_turn_id, 'new')
        self.assertEqual(self.player.current_path, self.player.paths[-1])

    def test_new_begin_cannot_overwrite_a_newer_cancellation_callback(self):
        self.play('old', 'Old voice.')

        def replace(summary):
            if summary and summary['status'] == 'cancelled':
                self.play('newest', 'Newest voice.')

        self.controller.metrics_ready.connect(replace)
        self.controller.begin('superseded')
        self.controller.metrics_ready.disconnect(replace)
        self.assertEqual(self.controller.active_turn_id, 'newest')
        self.assertEqual(self.player.current_path, self.player.paths[-1])

    def test_final_restart_cannot_revive_output_closed_by_cancellation_callback(self):
        self.controller.begin('old')
        self.controller.append_text('old', 'Old draft. ')
        wait_until(lambda: bool(self.player.paths))

        def close(summary):
            if summary and summary['status'] == 'cancelled':
                self.controller.close()

        self.controller.metrics_ready.connect(close)
        self.controller.finish('old', 'Corrected reply.')
        self.assertIsNone(self.controller._session)
        self.assertFalse(self.player.current_path)


class TextTests(unittest.TestCase):
    def test_final_cleaner_removes_long_annotations_without_length_cutoff(self):
        for opening, closing in (('(', ')'), ('\uff08', '\uff09'), ('[', ']'),
                                 ('\u3010', '\u3011'), ('{', '}'), ('*', '*')):
            with self.subTest(opening=opening):
                text = 'Hello. ' + opening + 'stageword ' * 30 + closing + ' Stay.'
                self.assertEqual(clean_tts_text(text), 'Hello. Stay.')

    def test_final_cleaner_removes_nested_annotations(self):
        for annotation in ('(smiles (softly) while nodding)', '[action [smile] toward you]',
                           '\uff08\u5fae\u7b11\uff08\u8f7b\u8f7b\uff09\u70b9\u5934\uff09',
                           '\u3010\u52a8\u4f5c\u3010\u5fae\u7b11\u3011\u3011',
                           '{action: {type: nod}}'):
            with self.subTest(annotation=annotation):
                self.assertEqual(clean_tts_text('Hello. ' + annotation + ' Stay.'), 'Hello. Stay.')

    def test_final_cleaner_drops_unclosed_annotation_tail(self):
        for opening in ('(', '\uff08', '[', '\u3010', '{', '*'):
            with self.subTest(opening=opening):
                self.assertEqual(clean_tts_text('Hello. ' + opening + 'unfinished action'), 'Hello.')

    def test_final_cleaner_removes_closed_code_and_preserves_dialogue(self):
        for code in ('`internal_command()`', '```python\ninternal_command()\n```',
                     '````text\ninternal_command()\n````'):
            with self.subTest(code=code):
                self.assertEqual(clean_tts_text('Hello. ' + code + ' Stay.'), 'Hello. Stay.')
        self.assertEqual(clean_tts_text('Hello. `unfinished code'), 'Hello.')

    def test_raw_nested_json_is_not_read_as_dialogue(self):
        self.assertEqual(clean_tts_text('{"text":"Hello.","action":{"type":"nod"}}'), '')

    def test_stream_and_final_agree_on_nested_annotations(self):
        text = 'Hello. {action: {type: nod}} (with `an unfinished code marker) *leans `near* Stay.'
        filter_ = StreamingSpeechFilter()
        streamed = ''.join(filter_.feed(char) for char in text)
        self.assertFalse(filter_.blocked)
        self.assertEqual(clean_tts_text(streamed), 'Hello. Stay.')
        self.assertEqual(clean_tts_text(text), 'Hello. Stay.')

    def test_plain_dialogue_and_cleanup_idempotence(self):
        for text in ("I missed you. You're welcome.", 'Dr. Ada measured 3.14 units.',
                     '\u6211\u5728\u8fd9\u91cc\u3002\u6162\u6162\u8bf4\uff0c\u6211\u4eec\u4e0d\u7740\u6025\u3002'):
            with self.subTest(text=text):
                self.assertEqual(clean_tts_text(text), text)
                self.assertEqual(clean_tts_text(clean_tts_text(text)), text)
        self.assertEqual(clean_tts_text('Hello.*leans closer*Stay.'), 'Hello. Stay.')
        self.assertEqual(clean_tts_text('[smile] Hello.\n[debug] hidden\nStill internal'), 'Hello.')

    def test_final_code_delimiters_match_complete_runs(self):
        self.assertEqual(clean_tts_text('Hello. ``internal `detail` `` Stay.'), 'Hello. Stay.')
        for text in ('Hello. `internal`` Stay.', 'Hello. ```internal`` Stay.'):
            with self.subTest(text=text):
                self.assertEqual(clean_tts_text(text), 'Hello.')

    def test_internal_debug_tail_is_withheld_across_chunks(self):
        for marker in ('[debug]', '[DEBUG]', '[MTrigger-model: update]'):
            with self.subTest(marker=marker):
                text = 'Hello.\n' + marker + ' internal status\nStill internal'
                filter_ = StreamingSpeechFilter()
                streamed = ''.join(filter_.feed(char) for char in text)
                self.assertTrue(filter_.blocked)
                self.assertEqual(clean_tts_text(streamed), 'Hello.')
                self.assertEqual(clean_tts_text(text), 'Hello.')

    def test_debug_inside_opaque_spans_does_not_truncate_following_dialogue(self):
        for span in ('(nods [debug] internally)', '```text\n[debug] internal\n```'):
            with self.subTest(span=span):
                self.assertEqual(clean_tts_text('Hello. ' + span + ' Stay.'), 'Hello. Stay.')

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
