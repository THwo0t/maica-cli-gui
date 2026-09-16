# -*- coding: utf-8 -*-
"""Test a clean source copy, without personal config, databases, logs or services."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from source_inventory import maintained_files, python_sources


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    names = [path.relative_to(root).as_posix() for path in maintained_files(root)]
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
        for path in python_sources(snapshot):
            compile(path.read_text(encoding='utf-8'), str(path), 'exec')
        tests = sorted(path.name for path in (snapshot / 'maica gui').glob('test_*.py')) + ['smoke_tests.py']
        for test in tests:
            result = subprocess.run([sys.executable, '-B', str(snapshot / 'maica gui' / test)],
                                    cwd=snapshot, env=environment, timeout=300)
            if result.returncode:
                return result.returncode
    print('Clean-copy regression and smoke tests passed; personal data was not used.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
