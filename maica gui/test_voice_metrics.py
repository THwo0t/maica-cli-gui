"""Voice timing ownership, payload exclusion and interruption replay."""
import json
import os
from pathlib import Path
import sys
import threading
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'maica cli'))
from voice_metrics import TimingSession, VoiceMetrics
from voice_input import VoiceInputController
from speech import SpeechController
from test_pcm_audio import StreamPlayer, wait_until


class TimingTests(unittest.TestCase):
    def test_first_phase_only_and_single_completion(self):
        now = [10.0]
        timing = TimingSession('speech', clock=lambda: now[0])
        now[0] = 10.1
        timing.mark('input_ready')
        now[0] = 10.4
        timing.mark('input_ready')
        timing.mark('segment_ready')
        now[0] = 10.5
        timing.mark('audio_started')
        now[0] = 11
        self.assertEqual(timing.finish('finished'), {
            'origin': 'speech', 'status': 'finished', 'duration_ms': 1000.0,
            'phases_ms': {'input_ready': 100.0, 'segment_ready': 400.0, 'audio_started': 500.0}})
        self.assertIsNone(timing.finish('cancelled'))

    def test_failed_speech_cannot_be_reported_as_success(self):
        timing = TimingSession('speech')
        timing.failed = True
        self.assertEqual(timing.finish('finished')['status'], 'failed')

    def test_bound_and_explicit_payload_allowlist(self):
        metrics = VoiceMetrics()
        self.assertIn('not measured', metrics.describe())
        for _ in range(30):
            metrics.record({'origin': 'recognition', 'status': 'finished', 'duration_ms': 100,
                'text': 'Private spoken words', 'path': '/private/audio', 'turn_id': 'private-id',
                'phases_ms': {'transcript': 30, 'secret-text': 15, 'listening': float('nan')}})
        snapshot = metrics.snapshot()
        self.assertEqual(len(snapshot['sessions']), 24)
        self.assertEqual(snapshot['sessions'][-1]['phases_ms'], {'transcript': 30})
        self.assertNotIn('Private', json.dumps(snapshot))
        self.assertNotIn('/private/', json.dumps(snapshot))
        snapshot['sessions'][-1]['phases_ms']['transcript'] = 999
        self.assertEqual(metrics.snapshot()['sessions'][-1]['phases_ms']['transcript'], 30)

    def test_missing_and_cancelled_stages_are_not_fabricated(self):
        metrics = VoiceMetrics()
        metrics.record(TimingSession('speech').finish('cancelled'))
        self.assertIn('first playback not reached', metrics.describe())
        self.assertNotIn('input_ready', metrics.snapshot()['sessions'][0]['phases_ms'])
        metrics.record({'origin': 'speech', 'status': 'finished', 'duration_ms': float('inf')})
        self.assertEqual(len(metrics.records), 1)


class ReplayTests(unittest.TestCase):
    def test_two_speech_turns_and_cancel_discard_late_audio(self):
        gate, started = threading.Event(), threading.Event()
        class Provider:
            def synthesize_stream(self, text, on_audio, token):
                if text.startswith('Old'):
                    started.set()
                    gate.wait(2)
                token.check()
                on_audio(b'\0\0' * 100)
        player = StreamPlayer()
        controller = SpeechController({'language': 'en'}, player=player,
                                      provider_factory=lambda _: Provider())
        metrics = VoiceMetrics()
        controller.metrics_ready.connect(metrics.record)
        try:
            controller.begin('old')
            controller.finish('old', 'Old reply.')
            self.assertTrue(started.wait(1))
            controller.cancel()
            for turn in ('next', 'last'):
                controller.begin(turn)
                controller.finish(turn, 'A complete reply.')
                wait_until(lambda: controller._session.pending == 0 and controller._session.playing)
                player.finished.emit(str(player.artifacts[-1].path))
                self.assertIsNone(controller._session)
            gate.set()
            wait_until(lambda: not controller._owned_streams)
            statuses = [item['status'] for item in metrics.records]
            self.assertEqual(statuses, ['cancelled', 'finished', 'finished'])
            self.assertEqual(len(player.artifacts), 2)
            for item in list(metrics.records)[1:]:
                self.assertLessEqual(item['phases_ms']['input_ready'], item['phases_ms']['segment_ready'])
                self.assertLessEqual(item['phases_ms']['segment_ready'], item['phases_ms']['audio_started'])
        finally:
            gate.set()
            controller.close()
            controller._executor.shutdown(wait=True)

    def test_input_timing_does_not_include_transcript_or_late_result(self):
        gate, started = threading.Event(), threading.Event()
        calls = []
        class Provider:
            def listen_stream(self, update, stop, token):
                calls.append(1)
                if len(calls) == 1:
                    started.set()
                    gate.wait(2)
                update({'kind': 'listening'})
                update({'kind': 'transcript', 'text': 'Private spoken words'})
                return {'ok': True, 'text': 'Private spoken words'}
        controller = VoiceInputController(provider_factory=lambda _: Provider())
        metrics = VoiceMetrics()
        controller.metrics_ready.connect(metrics.record)
        try:
            controller.start()
            self.assertTrue(started.wait(1))
            controller.cancel()
            controller.start()
            wait_until(lambda: not controller.busy)
            gate.set()
            self.assertEqual([item['status'] for item in metrics.records], ['cancelled', 'finished'])
            self.assertIn('transcript', metrics.records[-1]['phases_ms'])
            self.assertNotIn('Private spoken words', json.dumps(metrics.snapshot()))
        finally:
            gate.set()
            controller.close()


if __name__ == '__main__':
    unittest.main()
