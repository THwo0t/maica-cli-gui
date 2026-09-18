"""Synthetic room-paint/cache and event-replay measurements; never opens user state."""
import json
import math
import os
from pathlib import Path
import statistics
import time

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from test_presentation import Owner, APP


def rss_kib():
    try:
        fields = Path('/proc/self/status').read_text(encoding='utf-8').splitlines()
        return int(next(line for line in fields if line.startswith('VmRSS:')).split()[1])
    except (OSError, StopIteration):
        return None


def measure(callback, count):
    samples = []
    for _ in range(count):
        start = time.perf_counter()
        callback()
        samples.append((time.perf_counter() - start) * 1000)
    return round(statistics.median(samples), 3)


def main():
    start = time.perf_counter()
    window = Owner()
    window.resize(1280, 800)
    window.show()
    QTest.qWait(80)
    stage, c = window.shell.stage, window.presentation
    cold_ms = (time.perf_counter() - start) * 1000
    pixmap = stage.background
    # v0.13.7's background path rescaled its pixmap in every paintEvent. Compare
    # that operation to the cache, on the SAME new artwork/size (not whole apps).
    dpr = stage.devicePixelRatioF()
    legacy = measure(lambda: pixmap.scaled(round(stage.width() * dpr), round(stage.height() * dpr),
                     Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                     Qt.TransformationMode.SmoothTransformation), 40)
    cached = measure(lambda: stage._scaled(pixmap), 40)
    c.expect('synthetic-performance-turn')
    c.speech({'kind': 'speech.started', 'payload': {'turn_id': c.turn_id}})
    c.speech({'kind': 'audio.started', 'payload': {'turn_id': c.turn_id}})
    delays, grabs = [], []
    last = time.monotonic()
    def timer_tick():
        nonlocal last
        now = time.monotonic()
        delays.append(max(0, (now - last) * 1000 - 16))
        last = now
    timer = QTimer()
    timer.setInterval(16)
    timer.timeout.connect(timer_tick)
    timer.start()
    rss_before = rss_kib()
    cache_before = stage.cache_builds
    rss_cycles = []
    for cycle in range(3):
        for i in range(60):
            c.speech({'kind': 'audio.amplitude', 'payload': {'turn_id': c.turn_id, 'value': .5 + .4 * math.sin(i)}})
            start = time.perf_counter()
            stage.grab()
            grabs.append((time.perf_counter() - start) * 1000)
            QTest.qWait(34)
        rss_cycles.append(rss_kib())
    timer.stop()
    output = {
        'qt_platform': APP.platformName(), 'logical_window': '1280x800', 'dpr': dpr,
        'cold_window_and_art_ms_including_80ms_settle': round(cold_ms, 3),
        'legacy_rescale_median_ms_same_image': legacy, 'cached_lookup_median_ms': cached,
        'synthetic_scene_grab_median_ms': round(statistics.median(grabs), 3),
        'synthetic_scene_grab_p95_ms': round(sorted(grabs)[int(len(grabs) * .95)], 3),
        'max_16ms_timer_delay_ms': round(max(delays, default=0), 3),
        'background_cache_builds_during_180_events': stage.cache_builds - cache_before,
        'rss_before_kib': rss_before, 'rss_after_each_60_event_cycle_kib': rss_cycles,
        'scope': 'Synthetic PNG rendering only; no live TTS, GPU Live2D, API or model inference.',
    }
    window.shell.close_effects()
    window.close()
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
