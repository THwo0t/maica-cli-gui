# -*- coding: utf-8 -*-
"""Bounded portable data packages, read-only previews and atomic imports."""
from __future__ import annotations

from contextlib import contextmanager, closing
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import stat
import tempfile
from typing import Any
import zipfile

from language_runtime import source_hash
from sfe import PROFILE_FACT_KEYS_EN
from store import Store, PROFILE_DEFAULTS
from system_time import local_timestamp
from return_threads import PROFILE_KEY as THREADS_KEY, decode_threads, merge_threads, ThreadCapacityError

FORMAT = 'maica-cli-gui-user-data'
EXPORT_TABLES = ('profile', 'memories', 'facts', 'summaries', 'events', 'translation_cache')
MAX_TOTAL = 512 * 1024 * 1024
MAX_RECORD = 1024 * 1024
MAX_LEGACY = 32 * 1024 * 1024
PROFILE_FIELDS = set(PROFILE_FACT_KEYS_EN) | {
    'player_name', 'birthday', 'location', 'nicknames', 'affection',
    'relationship_stage', 'first_seen', THREADS_KEY,
}
COLUMNS = {
    'profile': ('key', 'value'),
    'memories': ('text', 'tags', 'importance', 'language', 'created_at', 'updated_at'),
    'facts': ('category', 'text', 'source', 'importance', 'language', 'created_at', 'updated_at'),
    'summaries': ('kind', 'text', 'source_start_id', 'source_end_id', 'importance', 'language', 'created_at', 'updated_at'),
    'events': ('type', 'payload', 'created_at'),
    'translation_cache': ('source_kind', 'source_id', 'source_hash', 'target_language', 'translated_text', 'created_at', 'updated_at'),
}
KINDS = {'memory': 'memories', 'fact': 'facts', 'summary': 'summaries'}


def _json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def _digest(stream) -> str:
    stream.seek(0)
    digest = hashlib.sha256()
    while block := stream.read(1024 * 1024):
        digest.update(block)
    stream.seek(0)
    return digest.hexdigest()


def _record(table: str, raw: Any) -> dict:
    if not isinstance(raw, dict):
        raise ValueError('Package rows must be objects')
    item = dict(raw)
    if len(_json(item)) > MAX_RECORD:
        raise ValueError('Package row exceeds 1 MiB')
    if table == 'profile':
        if not isinstance(item.get('key'), str) or not isinstance(item.get('value'), str):
            raise ValueError('Invalid profile record')
        if item['key'] == 'affection' and not math.isfinite(float(item['value'])):
            raise ValueError('Affection must be finite')
        if item['key'] == 'nicknames':
            names = json.loads(item['value'])
            if not isinstance(names, list) or any(not isinstance(name, str) for name in names):
                raise ValueError('Nicknames must be a JSON list of strings')
        if item['key'] == THREADS_KEY:
            decode_threads(item['value'])
        return item
    if type(item.get('id')) is not int or not 1 <= item['id'] <= 2**63 - 1:
        raise ValueError('Records must have positive integer IDs')
    string_fields = {'created_at', 'updated_at', 'text', 'translated_text', 'type', 'payload',
                     'source_hash', 'source_kind', 'target_language', 'tags', 'language', 'category', 'source', 'kind'}
    defaults = {'tags': '', 'language': '', 'category': 'custom', 'source': 'import',
                'importance': 2, 'kind': 'session', 'source_start_id': 0, 'source_end_id': 0}
    for column in COLUMNS[table]:
        if column not in item and column in defaults:
            item[column] = defaults[column]
        if column not in item:
            raise ValueError('Package is missing a required field: ' + column)
        value = item[column]
        if column in string_fields and not isinstance(value, str):
            raise ValueError('Invalid text field: ' + column)
        if column in {'importance', 'source_start_id', 'source_end_id', 'source_id'} and (
            type(value) is not int or value < 0 or value > 2**63 - 1
        ):
            raise ValueError('Invalid integer field: ' + column)
    if 'importance' in item and not 1 <= item['importance'] <= 5:
        raise ValueError('Importance must be in the range 1-5')
    if 'language' in item and item['language'] not in {'', 'zh', 'en', 'mixed', 'unknown'}:
        raise ValueError('Invalid language')
    if table == 'translation_cache' and item['target_language'] not in {'en', 'zh'}:
        raise ValueError('Invalid translation language')
    return item


def _read_member_bytes(archive: zipfile.ZipFile, name: str, limit: int) -> bytes:
    with archive.open(name) as member:
        data = member.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f'{name} exceeds the allowed size limit')
    return data


@contextmanager
def _stage(source: str | Path, expected_fingerprint: str = ''):
    """Stream ZIP rows to an ephemeral SQLite staging DB; never extract paths."""
    with tempfile.TemporaryDirectory(prefix='maica-import-') as directory, \
         closing(sqlite3.connect(Path(directory) / 'stage.db')) as staging, \
         Path(source).open('rb') as stream:
        fingerprint = _digest(stream)
        if expected_fingerprint and fingerprint != expected_fingerprint:
            raise ValueError('Package changed after preview; preview it again')
        staging.row_factory = sqlite3.Row
        staging.execute('CREATE TABLE rows (table_name TEXT, source_id TEXT, hash TEXT, body TEXT, PRIMARY KEY(table_name, source_id))')
        staging.execute('CREATE TABLE mapped (table_name TEXT, source_id TEXT, local_id INTEGER, PRIMARY KEY(table_name, source_id))')
        counts = {table: 0 for table in EXPORT_TABLES}
        with zipfile.ZipFile(stream) as archive:
            members = archive.infolist()
            names = [member.filename for member in members]
            allowed = {'manifest.json', 'user_data.json'} | {table + '.jsonl' for table in EXPORT_TABLES}
            if not 1 <= len(names) <= 16 or len(set(names)) != len(names) or set(names) - allowed:
                raise ValueError('Unexpected or duplicate ZIP members')
            if sum(member.file_size for member in members) > MAX_TOTAL:
                raise ValueError('Package exceeds the 512 MiB expanded limit')
            if any(member.flag_bits & 1 or stat.S_ISLNK(member.external_attr >> 16) for member in members):
                raise ValueError('Encrypted members and symbolic links are not allowed')
            if 'manifest.json' not in names or archive.getinfo('manifest.json').file_size > MAX_RECORD:
                raise ValueError('Missing or oversized manifest')
            manifest = json.loads(_read_member_bytes(archive, 'manifest.json', MAX_RECORD).decode('utf-8'))
            if not isinstance(manifest, dict) or manifest.get('format') != FORMAT or manifest.get('version') not in (1, 2):
                raise ValueError('Unsupported package format or version')

            def add(table, item):
                item = _record(table, item)
                identifier = str(item['key'] if table == 'profile' else item['id'])
                staging.execute('INSERT INTO rows VALUES (?, ?, ?, ?)',
                                (table, identifier, hashlib.sha256(_json(item)).hexdigest(), _json(item).decode('utf-8')))
                counts[table] += 1

            if manifest['version'] == 1:
                if set(names) != {'manifest.json', 'user_data.json'} or archive.getinfo('user_data.json').file_size > MAX_LEGACY:
                    raise ValueError('Legacy packages are limited to 32 MiB; re-export larger data as v2')
                payload = json.loads(_read_member_bytes(archive, 'user_data.json', MAX_LEGACY).decode('utf-8'))
                if not isinstance(payload, dict) or payload.get('format') != FORMAT or payload.get('version') != 1:
                    raise ValueError('Legacy manifest and payload disagree')
                tables = payload.get('tables')
                if not isinstance(tables, dict) or set(tables) - set(EXPORT_TABLES):
                    raise ValueError('Unexpected legacy data tables')
                for table, rows in tables.items():
                    if not isinstance(rows, list):
                        raise ValueError('Invalid table rows')
                    for item in rows:
                        add(table, item)
                origin = 'legacy:' + fingerprint
            else:
                declared = manifest.get('tables')
                if not isinstance(declared, dict) or set(declared) - set(EXPORT_TABLES):
                    raise ValueError('Invalid declared tables')
                if set(names) != {'manifest.json'} | {table + '.jsonl' for table in declared}:
                    raise ValueError('Manifest does not match ZIP members')
                origin = manifest.get('source_db_id')
                if not isinstance(origin, str) or not origin or len(origin) > 128:
                    raise ValueError('Missing source database identity')
                total = 0
                for table in declared:
                    with archive.open(table + '.jsonl') as member:
                        while line := member.readline(MAX_RECORD + 1):
                            total += len(line)
                            if len(line) > MAX_RECORD or total > MAX_TOTAL:
                                raise ValueError('Expanded data exceeds the package limits')
                            add(table, json.loads(line.decode('utf-8')))
                    if type(declared[table]) is not int or counts[table] != declared[table]:
                        raise ValueError('Manifest record counts do not match data')
            if _digest(stream) != fingerprint:
                raise ValueError('Package changed while it was being read')
        staging.commit()
        yield {'conn': staging, 'manifest': manifest, 'origin': origin,
               'fingerprint': fingerprint, 'tables': counts}


def export_user_data(store: Store, target_zip: str | Path, include_events: bool = True) -> dict:
    target = Path(target_zip).expanduser().absolute()
    if target == store.path or target.suffix.lower() != '.zip':
        raise ValueError('Export destination must be a ZIP file, not the database')
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.maica-export-', suffix='.zip', dir=target.parent)
    os.close(fd)
    counts = {}
    total = 0
    try:
        with store.transaction(write=False), zipfile.ZipFile(name, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for table in EXPORT_TABLES:
                if table == 'events' and not include_events:
                    continue
                counts[table] = 0
                with archive.open(table + '.jsonl', 'w') as member:
                    for row in store.conn.execute(f'SELECT * FROM {table} ORDER BY 1'):
                        if table == 'profile' and row['key'] not in PROFILE_FIELDS:
                            continue
                        line = _json(dict(row)) + b'\n'
                        total += len(line)
                        if len(line) > MAX_RECORD or total > MAX_TOTAL - MAX_RECORD:
                            raise ValueError('Export exceeds package limits')
                        member.write(line)
                        counts[table] += 1
            manifest = {'format': FORMAT, 'version': 2, 'source_db_id': store.database_state()['db_id'],
                        'exported_at': local_timestamp(), 'tables': counts}
            archive.writestr('manifest.json', _json(manifest))
        with open(name, 'rb') as stream:
            os.fsync(stream.fileno())
        os.replace(name, target)
    finally:
        Path(name).unlink(missing_ok=True)
    return {'ok': True, 'path': str(target), 'tables': counts, 'version': 2}


def _rows(stage, table):
    for row in stage['conn'].execute('SELECT * FROM rows WHERE table_name=? ORDER BY rowid', (table,)):
        yield row, json.loads(row['body'])


def _prior(store, stage, table, row):
    return store.conn.execute(
        'SELECT local_id FROM import_records WHERE origin=? AND table_name=? AND source_id=? '
        'ORDER BY (source_hash=?) DESC, rowid DESC LIMIT 1',
        (stage['origin'], table, row['source_id'], row['hash']),
    ).fetchone()


def _cache_target(store, stage, item):
    table = KINDS.get(item['source_kind'])
    if not table:
        return None
    mapping = stage['conn'].execute('SELECT local_id FROM mapped WHERE table_name=? AND source_id=?',
                                    (table, str(item['source_id']))).fetchone()
    if not mapping:
        return None
    # Negative IDs exist only in read-only previews, for records not yet inserted.
    if mapping['local_id'] < 0:
        original = stage['conn'].execute('SELECT body FROM rows WHERE table_name=? AND source_id=?',
                                         (table, str(item['source_id']))).fetchone()
        return mapping['local_id'] if original and source_hash(json.loads(original['body'])['text']) == item['source_hash'] else None
    current = store.conn.execute(f'SELECT text FROM {table} WHERE id=?', (mapping['local_id'],)).fetchone()
    if not current or source_hash(current['text']) != item['source_hash']:
        return None
    return mapping['local_id']


def _process(store, stage, *, apply=False, replace=False, overwrite_profile=False):
    stats = {table: dict(new=0, duplicate=0, conflict=0, skipped=0) for table in EXPORT_TABLES}
    conn = store.conn
    staging = stage['conn']
    staging.execute('DELETE FROM mapped')
    for table in EXPORT_TABLES:
        for row, item in _rows(stage, table):
            status = 'new'
            local_id = None
            if table == 'profile':
                if item['key'] not in PROFILE_FIELDS:
                    status = 'skipped'
                else:
                    old = None if replace else conn.execute('SELECT value FROM profile WHERE key=?', (item['key'],)).fetchone()
                    status = 'new' if old is None else 'duplicate' if old['value'] == item['value'] else 'conflict'
                    if item['key'] == THREADS_KEY:
                        merged, counts = merge_threads(old['value'] if old else '', item['value'], overwrite=overwrite_profile)
                        stats[THREADS_KEY] = counts
                        if apply:
                            conn.execute('INSERT INTO profile(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                         (THREADS_KEY, merged))
                    elif apply and (old is None or overwrite_profile):
                        conn.execute('INSERT INTO profile(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                                     (item['key'], item['value']))
                stats[table][status] += 1
                continue
            prior = None if replace else _prior(store, stage, table, row)
            if prior:
                local_id = int(prior['local_id'])
                current = conn.execute(f'SELECT * FROM {table} WHERE id=?', (local_id,)).fetchone()
                if current is None:
                    status = 'skipped'
                elif table in ('memories', 'facts', 'summaries') and any(
                    current[field] != item[field] for field in COLUMNS[table]
                    if field not in {'created_at', 'updated_at', 'kind', 'source_start_id', 'source_end_id'}
                ):
                    status = 'conflict'
                else:
                    status = 'duplicate'
            if table == 'translation_cache':
                mapped = _cache_target(store, stage, item)
                if mapped is None:
                    status = 'skipped'
                else:
                    item = dict(item, source_id=mapped)
                    existing = conn.execute(
                        'SELECT id FROM translation_cache WHERE source_kind=? AND source_id=? AND source_hash=? AND target_language=?',
                        (item['source_kind'], mapped, item['source_hash'], item['target_language']),
                    ).fetchone()
                    if existing:
                        status, local_id = 'duplicate', existing['id']
            if apply and status == 'new':
                values = dict(item)
                if table == 'summaries':
                    values.update(kind='imported', source_start_id=0, source_end_id=0)
                columns = COLUMNS[table]
                cursor = conn.execute(
                    f'INSERT INTO {table}({", ".join(columns)}) VALUES ({", ".join("?" for _ in columns)})',
                    [values[column] for column in columns],
                )
                local_id = cursor.lastrowid
            if not apply and status == 'new' and table in ('memories', 'facts', 'summaries'):
                local_id = -item['id']
            if apply and local_id is not None:
                conn.execute(
                    'INSERT OR IGNORE INTO import_records VALUES (?,?,?,?,?)',
                    (stage['origin'], table, row['source_id'], row['hash'], str(local_id)),
                )
            if table in ('memories', 'facts', 'summaries') and local_id is not None and status != 'skipped':
                staging.execute('INSERT OR REPLACE INTO mapped VALUES (?,?,?)', (table, row['source_id'], local_id))
            stats[table][status] += 1
    return stats


def preview_user_data(source_zip: str | Path, store: Store | None = None, *, replace: bool = False,
                      overwrite_profile: bool = False, all_modes: bool = False) -> dict:
    with _stage(source_zip) as stage:
        result = {'ok': True, 'format': FORMAT, 'version': stage['manifest']['version'],
                  'exported_at': stage['manifest'].get('exported_at'), 'tables': stage['tables'],
                  'fingerprint': stage['fingerprint'], 'source_db_id': stage['origin']}
        if store:
            with store.transaction(write=False):
                result['database_state'] = store.database_state()
                if all_modes:
                    modes = {}
                    for name, replacing in (('merge', False), ('replace', True)):
                        try:
                            changes = _process(store, stage, replace=replacing, overwrite_profile=overwrite_profile)
                            modes[name] = {'ok': True, 'changes': changes, 'error': ''}
                        except ThreadCapacityError as exc:
                            modes[name] = {'ok': False, 'changes': None, 'error': str(exc)}
                    result['modes'] = modes
                    result['changes'] = modes['replace' if replace else 'merge']['changes']
                else:
                    result['changes'] = _process(store, stage, replace=replace, overwrite_profile=overwrite_profile)
        return result


def import_user_data(store: Store, source_zip: str | Path, replace: bool = False, *,
                     expected_fingerprint: str = '', expected_state: dict | None = None,
                     overwrite_profile: bool = False, replacement_confirmed: bool = False) -> dict:
    if replace and not replacement_confirmed:
        raise PermissionError('Replacement requires explicit confirmation')
    with _stage(source_zip, expected_fingerprint) as stage, store._write_lock:
        if expected_state and store.database_state() != expected_state:
            raise ValueError('Database changed after preview; preview the package again')
        backup = store.backup_database(keep=12)
        if backup is None:
            raise RuntimeError('Import requires a verified database backup')
        with store.transaction():
            if expected_state and store.database_state() != expected_state:
                raise ValueError('Database changed after preview; no import performed')
            if replace:
                for table in (*EXPORT_TABLES, 'messages', 'token_usage', 'maintenance_state', 'import_records'):
                    store.conn.execute(f'DELETE FROM {table}')
                for key, value in PROFILE_DEFAULTS.items():
                    store.conn.execute('INSERT INTO profile VALUES (?,?)', (key, value))
            stats = _process(store, stage, apply=True, replace=replace, overwrite_profile=overwrite_profile or replace)
            store.mark_memory_vector_dirty('user_data_imported')
            store.bump_revision(invalidate=True)
            store.add_event('user_data_imported', {'fingerprint': stage['fingerprint'], 'replace': replace, 'counts': stats})
        return {'ok': True, 'backup': str(backup), 'counts': {table: row['new'] for table, row in stats.items()}, 'changes': stats}
