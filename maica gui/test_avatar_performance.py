"""Local display-clock regression tests; no model, credentials or database."""
import os
from pathlib import Path
import shutil
import subprocess
import time
import unittest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtWidgets import QApplication, QLabel, QWidget
from avatar_updates import AvatarVisibility, MouthUpdates

APP = QApplication.instance() or QApplication([])


class AvatarPerformanceTests(unittest.TestCase):
    def test_mouth_bursts_deliver_only_latest_value(self):
        values = []
        channel = MouthUpdates(values.append)
        for index in range(1000):
            channel.push(index / 1000)
        self.assertEqual(values, [])
        channel.flush()
        self.assertEqual(values, [.999])
        channel.push(.999)
        channel.flush()
        self.assertEqual(values, [.999])
        channel.reset()

    def test_reset_drops_late_audio_and_zero_is_delivered(self):
        values = []
        channel = MouthUpdates(values.append)
        channel.push(.8)
        channel.reset()
        channel.flush()
        self.assertEqual(values, [])
        channel.push(0)
        channel.flush()
        self.assertEqual(values, [0])
        channel.reset()

    def test_mouth_delivery_does_not_wait_for_a_new_audio_event(self):
        values = []
        channel = MouthUpdates(values.append)
        channel.push(.75)
        deadline = time.monotonic() + 1
        while not values and time.monotonic() < deadline:
            APP.processEvents()
            time.sleep(.002)
        self.assertEqual(values, [.75])
        channel.reset()

    def test_hidden_and_minimized_views_pause_rendering(self):
        values = []
        window = QWidget()
        view = QLabel(window)
        visibility = AvatarVisibility(view, values.append)
        visibility.refresh()
        self.assertEqual(values, [False])
        window.show()
        APP.processEvents()
        visibility.refresh()
        self.assertEqual(values[-1], True)
        window.showMinimized()
        APP.processEvents()
        visibility.refresh()
        self.assertEqual(values[-1], False)
        window.close()
        APP.processEvents()

    @unittest.skipUnless(shutil.which('node'), 'Node is only required for renderer development tests')
    def test_actual_parameter_controller(self):
        directory = Path(__file__).parent / 'live2d_web'
        tests = sorted(str(path) for path in (directory / 'test').glob('*.test.js'))
        self.assertTrue(tests, 'Renderer regression suite must be included in a clean checkout')
        # Run directly: restricted hosts may refuse Node's test-runner IPC workers.
        for script in tests:
            subprocess.run(['node', script], cwd=directory, check=True, timeout=30)


if __name__ == '__main__':
    unittest.main()
