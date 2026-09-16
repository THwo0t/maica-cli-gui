# -*- coding: utf-8 -*-
"""Test a clean source copy, without personal config, databases, logs or services."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    names = subprocess.check_output(
        ['git', 'ls-files', '-c', '-o', '--exclude-standard', '-z'], cwd=root,
    ).decode('utf-8').split('\0')
    with tempfile.TemporaryDirectory(prefix='maica-validation-') as temporary:
        snapshot = Path(temporary) / 'source'
        for name in dict.fromkeys(filter(None, names)):
            source = root / name
            if not source.is_file() or source.is_symlink():
                continue
            if source.name == 'config.json' or source.suffix == '.db' and name != 'maica cli/data/style.db':
                raise RuntimeError('Private file unexpectedly included in the source manifest')
            target = snapshot / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        environment = dict(os.environ, QT_QPA_PLATFORM='offscreen', PYTHONDONTWRITEBYTECODE='1',
                           MAICA_AUDIT_DIR=str(Path(temporary) / 'audit'),
                           XDG_CACHE_HOME=str(Path(temporary) / 'cache'))
        for package in ('maica cli', 'maica gui', 'monika desktop pet'):
            for path in (snapshot / package).rglob('*.py'):
                compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        for test in ('test_security.py', 'test_data_integrity.py', 'test_vector_integrity.py', 'test_turn_lifecycle.py', 'test_speech_integrity.py', 'test_language_settings.py', 'smoke_tests.py'):
            result = subprocess.run([sys.executable, '-B', str(snapshot / 'maica gui' / test)],
                                    cwd=snapshot, env=environment, timeout=300)
            if result.returncode:
                return result.returncode
    print('Clean-copy regression and smoke tests passed; personal data was not used.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
