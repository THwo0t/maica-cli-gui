"""Image uploads use synthetic pictures, fake providers and temporary state only."""
import base64
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest.mock import patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage, QColor
from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtTest import QTest
from image_composer import ImageComposer, prepare_image
from image_attachments import ImageAttachment, attach_to_messages, MAX_SOURCE_BYTES
from client import OpenAICompatibleClient
from config_defaults import DEFAULT_CONFIG
from engine import MaicaEngine
from runtime_events import CancellationToken
from text_utils import redact_secret

APP = QApplication.instance() or QApplication([])


def wait_until(predicate, timeout=10):
    deadline = time.monotonic() + timeout
    while not predicate() and time.monotonic() < deadline:
        QTest.qWait(20)
    if not predicate():
        raise AssertionError('Qt operation timed out')


def test_config(**kwargs):
    config = dict(DEFAULT_CONFIG, api_base='https://api.deepseek.invalid/v1', api_key_required=False, api_key='',
                  model='deepseek-flash', request_retries=1, jsonl_logs_enabled=True, auto_backup_enabled=False,
                  embedding_enabled=False, memory_embedding_enabled=False, embedding_service_enabled=False,
                  style_enabled=False, example_bank_enabled=False, auto_memory_summary_enabled=False,
                  metadata_extract_enabled=False, tts_enabled=False, tts_provider='off', stt_provider='off',
                  avatar_backend='png', gui_startup_greeting_enabled=False, gui_idle_spire_enabled=False,
                  agent_tools_enabled=False, file_tools_enabled=False, streaming_enabled=False,
                  language='en', mfocus_mode='rule', mtrigger_mode='rule', special_events=[])
    config.update(kwargs)
    return config


def make_image(path, width=80, height=60, image_format='PNG'):
    image = QImage(width, height, QImage.Format.Format_ARGB32)
    image.fill(QColor('crimson'))
    image.setText('Private metadata', 'Do not send GPS or creator metadata')
    assert image.save(str(path), image_format)


class CapturingClient:
    def __init__(self, reply='[smile] I can see a red rectangle.'):
        self.messages = []
        self.reply = reply

    def chat_with_usage(self, messages, overrides=None):
        self.messages.append(messages)
        return {'content': self.reply, 'usage': {'total_tokens': 11}, 'complete': True}

    def chat_stream(self, messages):
        self.messages.append(messages)
        yield self.reply[:10]
        yield self.reply[10:]
        self.last_stream_status = {'complete': True, 'usage': {'total_tokens': 11}}

    def complete_with_tools(self, messages, tools=None, overrides=None):
        self.messages.append(messages)
        return {'message': {'content': self.reply}, 'complete': True, 'usage': {}}


class ImageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='maica-images-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.path = self.base / 'synthetic.png'
        make_image(self.path)
        self.image = prepare_image(str(self.path))
        network = patch('urllib.request.urlopen', side_effect=AssertionError('Unexpected network request'))
        network.start()
        self.addCleanup(network.stop)

    def engine(self, **config):
        engine = MaicaEngine(config=test_config(**config), db_path=self.base / 'test.db', app_dir=self.base)
        self.addCleanup(engine.close)
        engine.client = CapturingClient()
        return engine

    def test_decode_by_content_resize_and_strip_metadata(self):
        make_image(self.path, 2400, 1200)
        renamed = self.base / 'not-an-extension.bin'
        self.path.rename(renamed)
        image = prepare_image(str(renamed))
        self.assertEqual((image.width, image.height), (2048, 1024))
        decoded = QImage.fromData(image.data)
        self.assertEqual(decoded.textKeys(), [])
        self.assertNotIn('data:', repr(image))
        self.assertNotIn('not-an-extension', repr(image))

    def test_reject_unsupported_corrupt_oversized_and_special_files(self):
        invalid = self.base / 'invalid.png'
        for content in (b'<svg><script>bad</script></svg>', self.path.read_bytes()[:24]):
            invalid.write_bytes(content)
            with self.assertRaises(ValueError):
                prepare_image(str(invalid))
        with invalid.open('wb') as stream:
            stream.truncate(MAX_SOURCE_BYTES + 1)
        with self.assertRaisesRegex(ValueError, '10 MiB'):
            prepare_image(str(invalid))
        make_image(invalid, 8193, 1)
        with self.assertRaisesRegex(ValueError, '8192'):
            prepare_image(str(invalid))
        if hasattr(os, 'mkfifo'):
            fifo = self.base / 'pipe.png'
            os.mkfifo(fifo)
            with self.assertRaises(ValueError):
                prepare_image(str(fifo))

    def test_selected_file_snapshot_and_untrusted_paths(self):
        before = self.image.data
        make_image(self.path, 5, 5)
        self.assertEqual(self.image.data, before)
        with self.assertRaises(ValueError):
            attach_to_messages([], [str(self.path)], 'en')
        with self.assertRaises(ValueError):
            attach_to_messages([], [self.image] * 5, 'en')
        with self.assertRaises(ValueError):
            ImageAttachment(b'not an image', 10, 10)

    def test_attach_only_latest_user_without_mutating_history(self):
        messages = [{'role': 'system', 'content': 'System'}, {'role': 'user', 'content': 'Earlier'},
                    {'role': 'assistant', 'content': 'Earlier reply'}, {'role': 'user', 'content': 'Now'},
                    {'role': 'system', 'content': 'Reply in English'}]
        result = attach_to_messages(messages, [self.image], 'en')
        image_message = [m for m in result if isinstance(m['content'], list)]
        self.assertEqual(len(image_message), 1)
        self.assertEqual(image_message[0]['role'], 'user')
        self.assertEqual(image_message[0]['content'][0]['text'], 'Now')
        self.assertEqual(result[-1], messages[-1])
        self.assertEqual(messages[-2]['content'], 'Now')
        self.assertEqual(attach_to_messages(messages, (), 'en'), messages)

    def test_engine_image_turn_then_text_only_without_persisting_images(self):
        engine = self.engine()
        result = engine.chat('What color is it?', images=(self.image,))
        self.assertTrue(result['ok'], result['error'])
        self.assertEqual(result['mfocus_plan']['image_input']['count'], 1)
        self.assertTrue(any(isinstance(m['content'], list) for m in engine.client.messages[0]))
        self.assertTrue(engine.chat('Thank you')['ok'])
        self.assertTrue(all(isinstance(m['content'], str) for m in engine.client.messages[-1]))
        rows = engine.store.recent_messages()
        self.assertEqual(len(rows), 4)
        evidence = json.dumps(rows, ensure_ascii=False) + json.dumps(result, ensure_ascii=False)
        evidence += ''.join(p.read_text(encoding='utf-8') for p in self.base.rglob('*.jsonl'))
        self.assertIn('Attached images: 1', evidence)
        for forbidden in ('data:image', base64.b64encode(self.image.data).decode(), str(self.path), self.image.name):
            self.assertNotIn(forbidden, evidence)

    def test_image_only_zh_stream_and_cancel_are_supported(self):
        engine = self.engine(language='zh', streaming_enabled=True)
        engine.client = CapturingClient('[smile] 我看到一块红色的矩形。')
        events = []
        result = engine.chat('', images=(self.image,), event_callback=events.append)
        self.assertTrue(result['ok'], result['error'])
        self.assertIn('请看看', result['user'])
        self.assertIn('text.delta', [event['kind'] for event in events])
        count = len(engine.store.recent_messages())
        token = CancellationToken()
        token.cancel('Test cancellation')
        cancelled = engine.chat('Hello', images=(self.image,), cancel_token=token)
        self.assertTrue(cancelled['cancelled'])
        self.assertEqual(len(engine.store.recent_messages()), count)

    def test_image_agent_uses_main_provider_not_auxiliary_vision_provider(self):
        engine = self.engine(agent_tools_enabled=True)
        with patch.object(MaicaEngine, '_resolve_agent_client', side_effect=AssertionError('Wrong provider')):
            result = engine.chat('Describe it', images=(self.image,))
        self.assertTrue(result['ok'], result['error'])
        self.assertTrue(any(isinstance(m['content'], list) for m in engine.client.messages[0]))

    def test_image_tool_continuation_retains_provider_protocol_field(self):
        engine = self.engine(agent_tools_enabled=True)
        class ToolClient(CapturingClient):
            def complete_with_tools(self, messages, tools=None, overrides=None):
                if not self.messages:
                    self.messages.append(list(messages))
                    return {'complete': True, 'message': {'content': '', 'reasoning_content': 'synthetic-protocol-value',
                            'tool_calls': [{'id': 'one', 'type': 'function', 'function': {
                                'name': 'test_read_only', 'arguments': '{}'}}]}}
                replay = next(m for m in messages if m.get('tool_calls'))
                if replay.get('reasoning_content') != 'synthetic-protocol-value':
                    raise ValueError('Missing provider continuation field')
                return super().complete_with_tools(messages, tools, overrides)
        engine.client = ToolClient()
        engine.register_tool('test_read_only', {'type': 'function', 'function': {
            'name': 'test_read_only', 'description': 'Synthetic read-only value',
            'parameters': {'type': 'object', 'properties': {}}}}, lambda args: {'ok': True})
        result = engine.chat('Describe it', images=(self.image,))
        self.assertTrue(result['ok'], result['error'])
        self.assertNotIn('synthetic-protocol-value', json.dumps(result))

    def test_client_wire_format_stream_and_nonstream(self):
        messages = attach_to_messages([{'role': 'user', 'content': 'Describe it'}], [self.image], 'en')
        client = OpenAICompatibleClient(test_config())
        calls = []
        def receive(request, **kwargs):
            body = json.loads(request.data)
            calls.append(body)
            self.assertEqual(request.full_url, 'https://api.deepseek.invalid/v1/chat/completions')
            self.assertEqual(body['model'], 'deepseek-flash')
            part = next(m for m in body['messages'] if isinstance(m['content'], list))['content'][1]
            self.assertEqual(part['type'], 'image_url')
            self.assertEqual(base64.b64decode(part['image_url']['url'].split(',', 1)[1]), self.image.data)
            if body['stream']:
                return io.BytesIO(b'data: {"choices":[{"delta":{"content":"Red"},"finish_reason":null}]}\n'
                                  b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n'
                                  b'data: [DONE]\n')
            return io.BytesIO(b'{"choices":[{"message":{"content":"Red"},"finish_reason":"stop"}]}')
        with patch('urllib.request.urlopen', side_effect=receive):
            self.assertEqual(client.chat(messages), 'Red')
            self.assertEqual(''.join(client.chat_stream(messages)), 'Red')
        self.assertEqual(len(calls), 2)
        with patch('client.MAX_REQUEST_BYTES', 100):
            with self.assertRaises(ValueError):
                client.chat(messages)

    def test_image_http_errors_do_not_echo_credentials_or_any_image_content(self):
        client = OpenAICompatibleClient(test_config())
        messages = attach_to_messages([{'role': 'user', 'content': 'Describe it'}], [self.image], 'en')
        secret = 'synthetic-credential-DO-NOT-ECHO'
        for streaming in (False, True):
            error = urllib.error.HTTPError('https://invalid', 401, 'Unauthorized', {},
                                          io.BytesIO(secret.encode() + self.image.data))
            with patch('urllib.request.urlopen', side_effect=error):
                with self.assertRaises(RuntimeError) as caught:
                    list(client.chat_stream(messages)) if streaming else client.chat(messages)
            self.assertIn('authorization failed', str(caught.exception))
            self.assertNotIn(secret, str(caught.exception))
        self.assertEqual(redact_secret(self.image.content_part()['image_url']['url']), '[image data redacted]')

    def test_composer_loading_removal_and_late_result_after_clear(self):
        composer = ImageComposer()
        self.addCleanup(composer.deleteLater)
        errors = []
        composer.error.connect(errors.append)
        composer.add_paths([str(self.path)] * 5)
        self.assertTrue(errors)
        composer.add_paths([str(self.path)])
        wait_until(lambda: not composer.loading)
        self.assertEqual(len(composer.images), 1)
        composer.remove(0)
        self.assertEqual(composer.images, ())
        gate = threading.Event()
        def slow(_):
            gate.wait(3)
            return self.image
        with patch('image_composer.prepare_image', side_effect=slow):
            composer.add_paths([str(self.path)])
            self.assertTrue(composer.loading)
            composer.clear()
            gate.set()
            QTest.qWait(100)
            self.assertFalse(composer.images)
        composer.shutdown()
        composer._accept(composer._ticket, (self.image,), '')
        self.assertFalse(composer.images)

    def test_composer_terminal_handoff_accepts_next_image_before_thread_returns(self):
        composer = ImageComposer()
        self.addCleanup(composer.deleteLater)
        release = threading.Event()
        original_thread = threading.Thread
        workers = []

        def finishing_thread(*, target, **kwargs):
            def run():
                target()
                release.wait(3)
            worker = original_thread(target=run, **kwargs)
            workers.append(worker)
            return worker

        try:
            with patch('image_composer.threading.Thread', side_effect=finishing_thread):
                composer.add_paths([str(self.path)])
                wait_until(lambda: not composer.loading)
                self.assertTrue(workers[0].is_alive())
                self.assertEqual(len(composer.images), 1)
                composer.add_paths([str(self.path)])
                self.assertTrue(composer.loading)
                wait_until(lambda: not composer.loading)
                self.assertEqual(len(composer.images), 2)
        finally:
            release.set()
            for worker in workers:
                worker.join(1)
            composer.shutdown()

    def test_gui_image_only_two_turns_and_layout_keep_draft(self):
        from gui_app import MainWindow
        config_path = self.base / 'config.json'
        config_path.write_text(json.dumps(test_config(jsonl_logs_enabled=False)), encoding='utf-8')
        window = MainWindow(config_path, self.base / 'gui.db', safe_test_mode=True)
        window.show()
        try:
            wait_until(lambda: window.backend_ready_result is not None)
            self.assertTrue(window.backend_ready_result['ok'], window.backend_ready_result.get('error'))
            wait_until(lambda: getattr(window, '_recent_loaded', False))
            client = CapturingClient()
            window.worker.engine.client = client
            window.image_composer.add_paths([str(self.path)])
            wait_until(lambda: not window.image_composer.loading)
            self.assertFalse(window.spire_button.isEnabled())
            window.root_widget.toggle_history()
            self.assertEqual(len(window.image_composer.images), 1)
            window.resize(980, 640)
            QTest.qWait(200)
            self.assertTrue(window.input_box.isVisible())
            window.send_chat()
            wait_until(lambda: window.input_box.isEnabled())
            self.assertEqual(window.image_composer.images, ())
            self.assertTrue(any(isinstance(m['content'], list) for m in client.messages[0]))
            window.input_box.setPlainText('Thank you')
            window.send_chat()
            wait_until(lambda: window.input_box.isEnabled())
            self.assertTrue(all(isinstance(m['content'], str) for m in client.messages[-1]))
            self.assertEqual(len(window.worker.engine.store.recent_messages()), 4)
            self.assertEqual(len(window.chat_log._bubbles), 4)
        finally:
            window.close()
            wait_until(lambda: not window.thread.isRunning())
            window.deleteLater()
            APP.processEvents()


if __name__ == '__main__':
    unittest.main()
