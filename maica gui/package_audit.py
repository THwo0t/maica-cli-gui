#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit packaged MAICA GUI output for private files and secret-like strings."""

from __future__ import annotations

import argparse
import hashlib
import re
from pathlib import Path


BLOCKED_NAMES = {
    'config.json',
    'maica_cli.db',
}
BLOCKED_SUFFIXES = {
    '.db',
    '.faiss',
    '.safetensors',
    '.bak',
    '.sqlite',
    '.sqlite3',
    '.moc3',
}
BLOCKED_PARTS = {
    'logs',
    'backups',
    '.tts_cache',
    '.safe_test',
    'mas_raw',
    'Qwen3-Embedding-0.6B',
}
SECRET_PATTERNS = [
    re.compile(rb'(?<![A-Za-z0-9_-])sk-(?:(?:proj|svcacct|or-v1)-[A-Za-z0-9_-]{20,}|[A-Za-z0-9]{20,})'),
    re.compile(rb'cosyvoice-v3\.5-plus-bailian-[A-Za-z0-9-]+'),
    re.compile(rb'(?<![A-Za-z0-9_])gh[opusr]_[A-Za-z0-9]{20,}'),
    re.compile(rb'(?<![A-Za-z0-9_])github_pat_[A-Za-z0-9_]{20,}'),
]
SECRET_PREFIXES = [(b'sk-',), (b'cosyvoice-v3.5-plus-bailian-',),
                   (b'gho_', b'ghp_', b'ghu_', b'ghs_', b'ghr_'), (b'github_pat_',)]
REQUIRED_RUNTIME_SUFFIXES = {
    'maica gui/live2d_web/dist/index.html',
    'maica gui/live2d_expression_map.json',
    'maica gui/live2d_web/THIRD_PARTY_NOTICES.md',
    'maica cli/data/style.db',
    'maica cli/data/dialogue_examples_en.jsonl',
    'maica cli/data/dialogue_examples_zh.jsonl',
    'maica cli/version.py',
    'maica gui/package_manifest.json',
    'maica gui assets/runtime/rose_atelier/room-day.png',
    'maica gui assets/runtime/rose_atelier/room-night.png',
    'maica gui assets/runtime/rose_atelier/room-rain.png',
    'maica gui assets/runtime/rose_atelier/birthday-roses.png',
    'maica gui assets/runtime/rose_atelier/PROVENANCE.md',
}

# Reviewed public style data, not a wildcard exception for arbitrary databases.
PUBLIC_STYLE_HASH = '9f537483f98b27ee9c72b5ed875c0c7af86a242a717e0a9474943880715795d1'


def is_blocked_path(path: Path, root: Path) -> str:
    rel_parts = set(path.relative_to(root).parts)
    relative = path.relative_to(root).as_posix()
    if relative in {'maica cli/data/style.db', '_internal/maica cli/data/style.db'}:
        return '' if hashlib.sha256(path.read_bytes()).hexdigest() == PUBLIC_STYLE_HASH else 'unreviewed public database'
    if path.is_symlink() and not path.resolve().is_relative_to(root.resolve()):
        return 'external package symlink'
    if path.name.lower().endswith(('.model3.json', 'live2dcubismcore.min.js', 'live2dcubismcore.js')):
        return 'user model or proprietary Core must not be bundled'
    if path.name in BLOCKED_NAMES:
        return f'blocked name: {path.name}'
    if path.suffix in BLOCKED_SUFFIXES:
        return f'blocked suffix: {path.suffix}'
    overlap = BLOCKED_PARTS & rel_parts
    if overlap:
        return f'blocked path part: {sorted(overlap)[0]}'
    if path.name.endswith('_meta.jsonl'):
        return 'blocked vector metadata'
    if path.name.endswith(('-wal', '-shm', '-journal')):
        return 'blocked SQLite sidecar'
    if '.broken-' in path.name:
        return 'blocked quarantined config file'
    if path.name in {'config.json.tmp', 'pet_config.json.tmp', 'pet_state.json.tmp'}:
        return 'blocked temporary config file'
    if any(part.endswith('.faiss.generations') for part in rel_parts):
        return 'blocked derived memory index generation'
    return ''


def has_secret_like_content(path: Path) -> str:
    try:
        with path.open('rb') as stream:
            tail = b''
            while chunk := stream.read(1_048_576):
                data = tail + chunk
                for pattern, prefixes in zip(SECRET_PATTERNS, SECRET_PREFIXES):
                    if any(prefix in data for prefix in prefixes) and pattern.search(data):
                        return 'secret-like credential pattern'
                tail = data[-4096:]
    except OSError:
        return 'unreadable file cannot be audited'
    return ''


def audit(root: Path) -> list[str]:
    findings: list[str] = []
    scanned = set()
    if not root.exists():
        return [f'missing path: {root}']
    for path in root.rglob('*'):
        if path.is_symlink() and not path.resolve().is_relative_to(root.resolve()):
            findings.append(f'{path}: external package symlink')
            continue
        if not path.is_file():
            continue
        reason = is_blocked_path(path, root)
        if reason:
            findings.append(f'{path}: {reason}')
            continue
        info = path.stat()
        identity = ('inode', info.st_dev, info.st_ino) if info.st_ino else ('path', str(path.resolve()))
        if identity in scanned:
            continue
        scanned.add(identity)
        reason = has_secret_like_content(path)
        if reason:
            findings.append(f'{path}: {reason}')
    return findings


def audit_runtime_files(root: Path, *, require_quickstart: bool = False) -> list[str]:
    files = {
        path.relative_to(root).as_posix()
        for path in root.rglob('*')
        if path.is_file()
    }
    findings: list[str] = []
    required = REQUIRED_RUNTIME_SUFFIXES | ({'README.txt'} if require_quickstart else set())
    for suffix in sorted(required):
        if not any(path == suffix or path.endswith('/' + suffix) for path in files):
            findings.append(f'missing packaged runtime file: {suffix}')
    if not any('/maica gui/live2d_web/dist/assets/' in '/' + path and path.endswith('.js') for path in files):
        findings.append('missing packaged Live2D JavaScript bundle')
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description='Audit MAICA GUI package output')
    parser.add_argument('path', nargs='?', default='dist/maica-gui')
    parser.add_argument('--require-runtime', action='store_true')
    args = parser.parse_args()
    root = Path(args.path).resolve()
    findings = audit(root)
    if args.require_runtime:
        findings.extend(audit_runtime_files(root, require_quickstart=True))
    if findings:
        print('package audit failed:')
        for finding in findings:
            print(f'- {finding}')
        return 1
    print(f'package audit ok: {root}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
