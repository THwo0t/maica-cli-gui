"""Canonical local build. Never install dependencies or copy personal folders."""
import argparse
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from package_audit import audit, audit_runtime_files
from package_manifest import validate_manifest

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=ROOT / 'dist')
    parser.add_argument('--without-vectors', action='store_true', help='Build an explicitly non-vector package')
    parser.add_argument('--check', action='store_true', help='Validate build inputs without building')
    args = parser.parse_args()
    required = ['PyInstaller', 'PySide6', 'websocket', 'numpy']
    if not args.without_vectors:
        required += ['torch', 'transformers', 'sentence_transformers', 'faiss']
    missing = [name for name in required if importlib.util.find_spec(name) is None]
    if missing:
        raise SystemExit('Install build dependencies in this Python environment first: ' + ', '.join(missing))
    paths = validate_manifest(ROOT)
    print(f'Validated {len(paths)} hash-pinned public resources.', flush=True)
    if args.check:
        return 0
    environment = dict(os.environ, PYTHONUTF8='1', MAICA_PACKAGE_VECTORS='0' if args.without_vectors else '1')
    with tempfile.TemporaryDirectory(prefix='maica-build-') as work:
        subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
                        '--workpath', work, '--distpath', str(args.output.resolve()),
                        str(ROOT / 'maica gui/maica_gui.spec')], cwd=ROOT, env=environment, check=True)
    target = args.output.resolve() / 'maica-gui'
    shutil.copyfile(ROOT / 'maica gui/docs/BINARY_QUICKSTART.txt', target / 'README.txt')
    findings = audit(target) + audit_runtime_files(target, require_quickstart=True)
    if findings:
        raise SystemExit('Package audit failed:\n' + '\n'.join(findings))
    executable = target / ('maica-gui.exe' if sys.platform == 'win32' else 'maica-gui')
    with tempfile.TemporaryDirectory(prefix='maica-package-test-') as temporary:
        test_env = dict(environment, QT_QPA_PLATFORM='offscreen', XDG_DATA_HOME=temporary, LOCALAPPDATA=temporary)
        subprocess.run([str(executable), '--self-test'], cwd=temporary, env=test_env, timeout=90, check=True)
        service = target / ('maica-embedding-service.exe' if sys.platform == 'win32' else 'maica-embedding-service')
        test_env.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
        subprocess.run([str(service), '--help' if args.without_vectors else '--check-dependencies'],
                       cwd=temporary, env=test_env, timeout=90, check=True)
        sys.path.insert(0, str(ROOT / 'maica cli'))
        from embedding_service_runtime import EmbeddingProcess
        from embedding_service_client import health
        from store import Store
        store = Store(Path(temporary) / 'service.db')
        try:
            config = {'language': 'en', 'embedding_model_path': str(Path(temporary) / 'no-model'),
                      'memory_embedding_enabled': False, 'memory_vector_auto_rebuild': False}
            process = EmbeddingProcess([str(service)], store, config)
            try:
                if not health(config).get('ok'):
                    raise RuntimeError('Native embedding service handshake failed')
            finally:
                process.close()
        finally:
            store.close()
    print('Native package audit and isolated resource startup passed:', target)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
