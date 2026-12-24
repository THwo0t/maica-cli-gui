"""Discover maintained files without descending into private or upstream trees."""
from pathlib import Path
import subprocess

MAINTAINED = {'maica cli', 'maica gui', 'monika desktop pet', 'maica gui assets', '.github'}
EXCLUDED = {'node_modules', '__pycache__', 'logs', 'backups', '.safe_test', '.tts_cache',
            '.live2d_models', 'mas_raw', 'results', 'chibi_raw'}
PRIVATE_NAMES = {'config.json', 'pet_config.json', 'pet_state.json',
                 'config.json.tmp', 'pet_config.json.tmp', 'pet_state.json.tmp'}
TEXT_SUFFIXES = {'.py', '.spec', '.md', '.txt', '.json', '.jsonl', '.js', '.css', '.html', '.ps1', '.sh', '.yml'}


def is_maintained(name: str) -> bool:
    path = Path(name)
    return (bool(path.parts) and (path.parts[0] in MAINTAINED or len(path.parts) == 1)
            and not (set(path.parts) & EXCLUDED) and path.name not in PRIVATE_NAMES
            and '.broken-' not in path.name
            and not any(part.endswith('.faiss.generations') for part in path.parts)
            and not path.name.endswith(('_meta.jsonl', '-wal', '-shm', '-journal'))
            and (path.suffix not in {'.db', '.sqlite', '.sqlite3', '.bak', '.faiss', '.safetensors'}
                 or name == 'maica cli/data/style.db'))


def maintained_files(root: Path) -> list[Path]:
    root = root.resolve()
    if (root / '.git').exists():
        raw = subprocess.check_output(['git', 'ls-files', '-c', '-o', '--exclude-standard', '-z'], cwd=root)
        names = raw.decode('utf-8').split('\0')
    else:
        # Source archives have no Git metadata; these are clean, bounded roots.
        import os
        names = [item.name for item in root.iterdir() if item.is_file()]
        for directory in MAINTAINED:
            for parent, directories, files in os.walk(root / directory):
                directories[:] = [name for name in directories if name not in EXCLUDED
                                  and not name.endswith('.faiss.generations')
                                  and not (Path(parent) / name).is_symlink()]
                names.extend((Path(parent) / name).relative_to(root).as_posix() for name in files)
    return sorted(root / name for name in set(filter(None, names))
                  if is_maintained(name) and (root / name).is_file() and not (root / name).is_symlink())


def python_sources(root: Path) -> list[Path]:
    return [path for path in maintained_files(root) if path.suffix in {'.py', '.spec'}]
