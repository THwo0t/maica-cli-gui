# -*- coding: utf-8 -*-
"""Test a clean source copy, without personal config, databases, logs or services."""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from source_inventory import is_maintained, maintained_files, python_sources


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--committed', action='store_true',
                        help='Test HEAD blobs rather than working-tree files; requires Git')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    if args.committed:
        entries = subprocess.check_output(['git', 'ls-tree', '-rz', '--full-tree', 'HEAD'], cwd=root)
        names = []
        for entry in entries.split(b'\0'):
            if not entry:
                continue
            metadata, raw_name = entry.split(b'\t', 1)
            name = raw_name.decode('utf-8')
            if metadata.split()[0] in (b'100644', b'100755') and is_maintained(name):
                names.append(name)
    else:
        names = [path.relative_to(root).as_posix() for path in maintained_files(root)]
    with tempfile.TemporaryDirectory(prefix='maica-validation-') as temporary:
        snapshot = Path(temporary) / 'source'
        for name in dict.fromkeys(filter(None, names)):
            source = root / name
            if not args.committed and (not source.is_file() or source.is_symlink()):
                continue
            if source.name == 'config.json' or source.suffix == '.db' and name != 'maica cli/data/style.db':
                raise RuntimeError('Private file unexpectedly included in the source manifest')
            target = snapshot / name
            target.parent.mkdir(parents=True, exist_ok=True)
            if args.committed:
                target.write_bytes(subprocess.check_output(['git', 'show', 'HEAD:' + name], cwd=root))
            else:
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
    print(('Committed-snapshot' if args.committed else 'Clean-copy')
          + ' regression and smoke tests passed; personal data was not used.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
