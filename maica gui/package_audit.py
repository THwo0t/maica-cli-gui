#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Audit packaged MAICA GUI output for private files and secret-like strings."""

from __future__ import annotations

import argparse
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
    re.compile(rb'sk-[A-Za-z0-9]{10,}'),
    re.compile(rb'cosyvoice-v3\.5-plus-bailian-[A-Za-z0-9-]+'),
    re.compile(rb'gho_[A-Za-z0-9_]+'),
    re.compile(rb'(?:gh[pusr]_|github_pat_)[A-Za-z0-9_]{10,}'),
]
REQUIRED_RUNTIME_SUFFIXES = {
    'maica gui/live2d_web/dist/index.html',
    'maica gui/live2d_expression_map.json',
    'maica gui/live2d_web/THIRD_PARTY_NOTICES.md',
}


def is_blocked_path(path: Path, root: Path) -> str:
    rel_parts = set(path.relative_to(root).parts)
    if path.name in BLOCKED_NAMES:
        return f'blocked name: {path.name}'
    if path.suffix in BLOCKED_SUFFIXES:
        return f'blocked suffix: {path.suffix}'
    overlap = BLOCKED_PARTS & rel_parts
    if overlap:
        return f'blocked path part: {sorted(overlap)[0]}'
    if path.name.endswith('_meta.jsonl'):
        return 'blocked vector metadata'
    if path.name.endswith(('-wal', '-shm')):
        return 'blocked SQLite sidecar'
    if any(part.endswith('.faiss.generations') for part in rel_parts):
        return 'blocked derived memory index generation'
    return ''


def has_secret_like_content(path: Path) -> str:
    try:
        with path.open('rb') as stream:
            tail = b''
            while chunk := stream.read(1_048_576):
                data = tail + chunk
                for pattern in SECRET_PATTERNS:
                    if pattern.search(data):
                        return 'secret-like credential pattern'
                tail = data[-4096:]
    except OSError:
        return 'unreadable file cannot be audited'
    return ''


def audit(root: Path) -> list[str]:
    findings: list[str] = []
    if not root.exists():
        return [f'missing path: {root}']
    for path in root.rglob('*'):
        if not path.is_file():
            continue
        reason = is_blocked_path(path, root)
        if reason:
            findings.append(f'{path}: {reason}')
            continue
        reason = has_secret_like_content(path)
        if reason:
            findings.append(f'{path}: {reason}')
    return findings


def audit_runtime_files(root: Path) -> list[str]:
    files = {
        path.relative_to(root).as_posix()
        for path in root.rglob('*')
        if path.is_file()
    }
    findings: list[str] = []
    for suffix in sorted(REQUIRED_RUNTIME_SUFFIXES):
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
        findings.extend(audit_runtime_files(root))
    if findings:
        print('package audit failed:')
        for finding in findings:
            print(f'- {finding}')
        return 1
    print(f'package audit ok: {root}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
