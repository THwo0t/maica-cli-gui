"""Repeatable synthetic baseline. Never load user config, memories or weights."""
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')


def milliseconds(call):
    start = time.perf_counter()
    result = call()
    return round((time.perf_counter() - start) * 1000, 3), result


def main():
    report = {'python': platform.python_version(), 'platform': platform.system(),
              'scope': 'Synthetic CPU vectors, temporary SQLite, idle offscreen Qt; no API/model/audio latency.'}
    command = [sys.executable, '-B', '-c', f'import sys;sys.path.insert(0,{str(ROOT / "maica cli")!r});import engine']
    report['cold_engine_process_ms'] = milliseconds(lambda: subprocess.run(command, check=True, capture_output=True))[0]
    import numpy as np
    import memory_index
    from engine import MaicaEngine
    from runtime_events import CancellationToken, TurnCancelled
    from store import Store
    encoded = []

    def encode(texts, config, **kwargs):
        encoded.extend(texts)
        vectors = np.array([np.random.default_rng(int.from_bytes(hashlib.sha256(text.encode()).digest()[:8]))
                            .normal(size=1024) for text in texts], dtype='float32')
        return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)

    with tempfile.TemporaryDirectory(prefix='maica-performance-') as temporary:
        base = Path(temporary)
        config = {'auto_backup_enabled': False, 'embedding_enabled': False, 'memory_embedding_enabled': False,
                  'jsonl_logs_enabled': False, 'memory_vector_auto_rebuild': False, 'language': 'en',
                  'embedding_model_path': str(base / 'fake-model'), 'memory_embedding_index_path': str(base / 'index.faiss')}
        Path(config['embedding_model_path']).mkdir()
        (Path(config['embedding_model_path']) / 'config.json').write_text('{}', encoding='utf-8')
        report['warm_engine_open_ms'], engine = milliseconds(lambda: MaicaEngine(config=config, app_dir=base))
        engine.close()
        store = Store(base / 'synthetic.db')
        try:
            with store.transaction():
                identifiers = [store.add_memory(f'Synthetic topic {number}: studying music and mathematics.') for number in range(1000)]
            report['memory_count'] = len(identifiers)
            report['initial_index_ms'], result = milliseconds(lambda: memory_index.build(store, config, encode))
            report['initial_encoded'] = result['encoded']
            search = lambda: memory_index.hydrate(store, memory_index.candidates(store, 'Synthetic study', config, encode, 8, -1))
            report['first_retrieval_ms'] = milliseconds(search)[0]
            report['hot_retrieval_median_ms'] = round(statistics.median(milliseconds(search)[0] for _ in range(10)), 3)
            store.update_memory_text(identifiers[0], 'Edited synthetic topic.')
            report['single_edit_index_ms'], result = milliseconds(lambda: memory_index.build(store, config, encode))
            report['single_edit_encoded'] = result['encoded']
            report['unchanged_index_ms'] = milliseconds(lambda: memory_index.build(store, config, encode))[0]
        finally:
            store.close()
    def cancel():
        token = CancellationToken()
        token.cancel()
        try:
            token.check()
        except TurnCancelled:
            pass
    report['local_cancel_check_median_ms'] = round(statistics.median(milliseconds(cancel)[0] for _ in range(100)), 3)
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    samples = []
    previous = [time.perf_counter()]
    def tick():
        now = time.perf_counter()
        samples.append(max(0, (now - previous[0]) * 1000 - 20))
        previous[0] = now
        if len(samples) >= 50:
            app.quit()
    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(20)
    app.exec()
    timer.stop()
    report['idle_qt_timer_max_delay_ms'] = round(max(samples), 3)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
