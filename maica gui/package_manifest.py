"""Only explicitly reviewed, hash-pinned public resources may enter a package."""
import hashlib
import json
from pathlib import Path, PurePosixPath


TEXT_SUFFIXES = frozenset({'.py', '.spec', '.md', '.txt', '.json', '.jsonl', '.csv',
                           '.js', '.css', '.html', '.ps1', '.sh', '.yml', '.yaml'})


def resource_digest(path: Path, *, canonical_text: bool = True) -> str:
    data = path.read_bytes()
    if canonical_text and path.suffix.lower() in TEXT_SUFFIXES:
        # Git may normalize CRLF on checkout. All other bytes remain significant.
        data = data.decode('utf-8').replace('\r\n', '\n').encode('utf-8')
    return hashlib.sha256(data).hexdigest()


def validate_manifest(root: Path, manifest_path: Path | None = None) -> list[Path]:
    from package_audit import has_secret_like_content, is_blocked_path
    root = root.resolve()
    manifest = json.loads((manifest_path or root / 'maica gui/package_manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') not in (1, 2) or not isinstance(manifest.get('files'), dict):
        raise ValueError('Unsupported package manifest')
    paths = []
    for name, digest in manifest['files'].items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or '..' in relative.parts or '\\' in name or not relative.parts:
            raise ValueError('Unsafe package manifest path')
        path = root.joinpath(*relative.parts)
        if any(parent.is_symlink() for parent in (path, *path.parents) if parent != root):
            raise ValueError('Linked package resources are not allowed')
        if not path.is_file() or not path.resolve().is_relative_to(root):
            raise ValueError('Missing package resource: ' + name)
        reason = is_blocked_path(path, root) or has_secret_like_content(path)
        if reason:
            raise ValueError('Rejected package resource: ' + name + ': ' + reason)
        if resource_digest(path, canonical_text=manifest['format'] == 2) != digest:
            raise ValueError('Changed public resource requires manifest review: ' + name)
        paths.append(path)
    return paths
