"""System timezone and isolated diary regressions; synthetic data only."""
import contextlib
import datetime as dt
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / 'maica cli'), str(ROOT / 'maica gui')]

import file_worker
import sandbox
from data_portability import export_user_data
from engine import write_jsonl_log
from mfocus import build_mfocus_context, days_between, special_events_for_today, status_summary
from runtime_events import TurnRuntime
from session_state import settle_affection
from sfe import _days_between, profile_sfe_facts
from store import Store
from style import StyleStore
from system_time import display_local_datetime, local_now, local_timestamp, parse_local_datetime


@contextlib.contextmanager
def timezone(name):
    if not hasattr(time, 'tzset'):
        raise unittest.SkipTest('Process timezone overrides require tzset')
    try:
        with patch.dict(os.environ, {'TZ': name}):
            time.tzset()
            yield
    finally:
        time.tzset()


class SystemTimeTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix='maica-clock-')
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)

    def store(self):
        store = Store(self.base / 'fixture.db')
        self.addCleanup(store.close)
        return store

    def test_timestamp_follows_each_system_timezone_and_preserves_instant(self):
        for name, offset in [('UTC-8', 8), ('UTC+5', -5), ('UTC-5:45', 5.75)]:
            with self.subTest(name=name), timezone(name):
                before = time.time()
                now = local_now()
                after = time.time()
                self.assertEqual(now.utcoffset(), dt.timedelta(hours=offset))
                # datetime stores microseconds; time.time may retain finer precision.
                self.assertLessEqual(before - 1e-6, now.timestamp())
                self.assertLessEqual(now.timestamp(), after + 1e-6)
                self.assertEqual(dt.datetime.fromisoformat(local_timestamp()).utcoffset(), now.utcoffset())

    def test_imported_dates_are_converted_but_naive_legacy_dates_stay_local(self):
        with timezone('UTC-8'):
            end = dt.datetime(2026, 1, 2, 2)
            value = '2026-01-01T18:30:00Z'
            self.assertEqual(parse_local_datetime(value), dt.datetime(2026, 1, 2, 2, 30))
            self.assertEqual(days_between(value, end), 0)
            self.assertEqual(_days_between(value, end), 0)
            self.assertEqual(parse_local_datetime('2026-01-01T18:30:00'), dt.datetime(2026, 1, 1, 18, 30))
            self.assertEqual(display_local_datetime(value), '2026-01-02T02:30:00+08:00')
            self.assertEqual(display_local_datetime('not a timestamp'), '')
            facts = profile_sfe_facts({'last_seen': value}, 200, 'en')
            self.assertIn('2026-01-02T02:30:00+08:00', '\n'.join(facts))
        with timezone('UTC+5'):
            self.assertEqual(parse_local_datetime('2026-01-02T02:00:00Z').date(), dt.date(2026, 1, 1))

    def test_dst_uses_offset_at_recorded_instant(self):
        with timezone('EST5EDT,M3.2.0,M11.1.0'):
            self.assertEqual(display_local_datetime('2026-01-01T12:00:00Z'), '2026-01-01T07:00:00-05:00')
            self.assertEqual(display_local_datetime('2026-07-01T12:00:00Z'), '2026-07-01T08:00:00-04:00')
            # Both copies of the repeated autumn hour retain their own offset.
            self.assertEqual(display_local_datetime('2026-11-01T05:30:00Z'), '2026-11-01T01:30:00-04:00')
            self.assertEqual(display_local_datetime('2026-11-01T06:30:00Z'), '2026-11-01T01:30:00-05:00')

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux file worker')
    def test_diary_requires_trusted_aware_timestamp_and_preserves_old_content(self):
        for value in (None, '', 'invalid', '2026-01-02T00:30:00'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                file_worker.execute('append_to_diary', {'entry': 'test'}, str(self.base), host_local_time=value)
        self.assertFalse((self.base / 'diary').exists())
        for offset in ('+08:00', '-05:00', '+05:45'):
            stamp = '2026-01-02T00:30:00' + offset
            file_worker.execute('append_to_diary', {'entry': 'Synthetic entry'}, str(self.base), host_local_time=stamp)
            content = (self.base / 'diary/diary.md').read_text(encoding='utf-8')
            self.assertIn('### 2026-01-02T00:30' + offset, content)
        before = content
        file_worker.execute('append_to_diary', {'entry': 'Next entry'}, str(self.base), host_local_time=stamp)
        self.assertEqual((self.base / 'diary/diary.md.bak').read_text(encoding='utf-8'), before)
        with self.assertRaises(ValueError):
            file_worker.validate('append_to_diary', {'entry': 'test', 'host_local_time': stamp})

    def test_real_isolation_transports_fresh_host_time_without_mounting_timezone(self):
        with patch.dict(os.environ, {'MAICA_AUDIT_DIR': str(self.base / 'audit')}):
            status = sandbox.isolation_status(refresh=True)
            if not status['available']:
                if os.environ.get('MAICA_REQUIRE_OS_ISOLATION') == '1':
                    self.fail(str(status))
                self.skipTest(str(status))
            root = self.base / 'Monika'
            root.mkdir()
            for name, offset in [('UTC-8', '+08:00'), ('UTC+5', '-05:00')]:
                with self.subTest(name=name), timezone(name):
                    before = local_timestamp('minutes')
                    result = sandbox._run(root, [], {'tool': 'append_to_diary', 'args': {'entry': 'Fixture'},
                                                    'host_local_time': '1990-01-01T00:00:00+00:00'})
                    after = local_timestamp('minutes')
                    self.assertTrue(result['ok'], result)
                    header = (root / 'diary/diary.md').read_text(encoding='utf-8').split('### ')[-1].splitlines()[0]
                    self.assertIn(header, (before, after))
                    self.assertTrue(header.endswith(offset))
            self.assertTrue(status['available'])

    def test_events_logs_and_export_manifests_have_local_offsets(self):
        with timezone('UTC-5:45'):
            event = TurnRuntime().emit('turn.started')
            self.assertTrue(event['created_at'].endswith('+05:45'))
            write_jsonl_log({'jsonl_logs_path': 'logs'}, {'event': 'fixture'}, self.base)
            records = list((self.base / 'logs').glob('*/*.jsonl'))
            self.assertEqual(len(records), 1)
            record = json.loads(records[0].read_text(encoding='utf-8'))
            self.assertTrue(record['time'].endswith('+05:45'))
            self.assertEqual(records[0].stem, record['time'][:10])
            store = self.store()
            store.add_memory('Synthetic record')
            target = self.base / 'export.zip'
            export_user_data(store, target)
            with zipfile.ZipFile(target) as archive:
                manifest = json.loads(archive.read('manifest.json'))
                self.assertTrue(manifest['exported_at'].endswith('+05:45'))
                exported = json.loads(archive.read('memories.jsonl').splitlines()[0])
                self.assertEqual(exported['created_at'], store.all_memories()[0]['created_at'])

    @unittest.skipUnless(sys.platform.startswith('linux'), 'Linux secure audit writer')
    def test_host_audit_is_local_and_stays_outside_sandbox(self):
        with timezone('UTC+5'), patch.dict(os.environ, {'MAICA_AUDIT_DIR': str(self.base / 'audit')}):
            sandbox.audit({'sandbox_root': str(self.base / 'Monika')}, 'fixture', {})
            record = json.loads(sandbox.audit_path().read_text(encoding='utf-8'))
            self.assertTrue(record['created_at'].endswith('-05:00'))

    def test_style_import_overrides_legacy_utc_default_without_rewriting_rows(self):
        with contextlib.closing(sqlite3.connect(self.base / 'style.db')) as legacy:
            legacy.execute('''CREATE TABLE style_examples (
                id INTEGER PRIMARY KEY, source_file TEXT NOT NULL, source_id TEXT DEFAULT '',
                language TEXT DEFAULT 'zh', category TEXT DEFAULT 'daily', emotion TEXT DEFAULT 'neutral',
                user_text TEXT DEFAULT '', assistant_text TEXT NOT NULL, tags TEXT DEFAULT '',
                created_at TEXT DEFAULT CURRENT_TIMESTAMP)''')
            legacy.commit()
        style = StyleStore(self.base / 'style.db')
        self.addCleanup(style.close)
        style.conn.execute("INSERT INTO style_examples(source_file, assistant_text, created_at) VALUES ('old', 'old', '2020-01-01 00:00:00')")
        source = self.base / 'fixture.jsonl'
        source.write_text(json.dumps({'messages': [{'role': 'user', 'content': 'Hello'},
                                                   {'role': 'assistant', 'content': 'Hello there!'}]}) + '\n', encoding='utf-8')
        with timezone('UTC-8'):
            self.assertEqual(style.import_jsonl_file(source)['imported'], 1)
        rows = style.conn.execute('SELECT created_at FROM style_examples ORDER BY id').fetchall()
        self.assertEqual(rows[0]['created_at'], '2020-01-01 00:00:00')
        self.assertTrue(rows[1]['created_at'].endswith('+08:00'))

    def test_bilingual_prompt_and_status_show_system_local_time(self):
        with timezone('UTC-8'):
            store = self.store()
            store.set_profile_value('last_seen', '2026-01-01T18:00:00Z')
            now = dt.datetime.fromisoformat('2026-01-02T03:00:00+08:00')
            for language in ('en', 'zh'):
                config = {'language': language, 'mfocus_mode': 'rule', 'sfe_enabled': False,
                          'response_planner_mode': 'example_only', 'special_events': []}
                with patch('mfocus.local_now', return_value=now):
                    context, _ = build_mfocus_context(store, config, 'Hello')
                self.assertIn('2026-01-02T03:00+08:00', context)
                self.assertIn('2026-01-02T02:00:00+08:00', context)
                self.assertNotIn('2026-01-01T18:00:00Z', context)
                self.assertEqual(status_summary(store, config)['last_seen'], '2026-01-02T02:00:00+08:00')

    def test_absence_and_events_use_local_calendar_days(self):
        with timezone('UTC-8'):
            store = self.store()
            store.set_profile_value('last_seen', '2026-01-01T18:00:00Z')
            before = store.affection()
            settle_affection(store, {'affection_absence_grace_days': 0}, lambda *args: [], dt.datetime(2026, 1, 2, 3))
            self.assertEqual(store.affection(), before)
            local_date = parse_local_datetime('2025-12-31T18:00:00Z').date()
            events = special_events_for_today({}, {'language': 'en'}, local_date)
            self.assertTrue(any(event['name'] == 'New Year' for event in events))

    def test_legacy_database_clock_and_offset_activity_guard(self):
        with timezone('UTC-8'):
            store = self.store()
            self.assertIsNone(dt.datetime.fromisoformat(store.now()).tzinfo)
            store.set_profile_value('last_seen', '2026-01-01T18:00:00Z')
            with patch.object(store, 'now', return_value='2026-01-02T01:00:00'):
                store.record_activity()
            self.assertEqual(store.get_profile_value('last_seen'), '2026-01-01T18:00:00Z')
            with patch.object(store, 'now', return_value='2026-01-02T03:00:00'):
                store.record_activity()
            self.assertEqual(store.get_profile_value('last_seen'), '2026-01-02T03:00:00')


if __name__ == '__main__':
    unittest.main()
