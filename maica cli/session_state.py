# -*- coding: utf-8 -*-
"""Engine-owned activity heartbeat and once-per-date affection settlement."""
import datetime as dt
import threading

from system_time import local_wall_time, parse_local_datetime


def settle_affection(store, config, events_for_today, now=None):
    now = local_wall_time(now or dt.datetime.now())
    with store.transaction():
        profile = store.get_profile()
        try:
            seen = parse_local_datetime(profile.get('last_seen') or '')
            away_days = max(0, (now.date() - seen.date()).days)
        except (ValueError, TypeError):
            away_days = 0
        minimum = float(config.get('affection_min', -100))
        maximum = float(config.get('affection_max', 10000))
        key = 'absence_decay:' + now.date().isoformat()
        grace = max(0, int(config.get('affection_absence_grace_days', 7)))
        if config.get('affection_absence_decay_enabled', True) and away_days > grace and profile.get(key) != 'done':
            requested = -min(max(0.0, float(config.get('affection_absence_max_decay', 25))),
                             (away_days - grace) * max(0.0, float(config.get('affection_absence_daily_decay', 0.25))))
            before = store.affection()
            after = store.set_affection(before + requested, minimum, maximum)
            store.add_event('affection_absence_decay', {'days': away_days, 'delta': after - before})
            store.set_profile_value(key, 'done')
        for event in events_for_today(profile, config, now.date()):
            event_id = str(event.get('id') or event.get('name') or 'special-event')
            key = 'event_bonus:' + now.date().isoformat() + ':' + event_id
            if store.get_profile_value(key) == 'done':
                continue
            before = store.affection()
            after = store.set_affection(before + max(0.0, float(config.get('affection_event_bonus', 2))), minimum, maximum)
            store.add_event('affection_event_bonus', {'event': event_id, 'delta': after - before})
            store.set_profile_value(key, 'done')


class SessionHeartbeat:
    def __init__(self, store):
        self.store = store
        self.stop = threading.Event()
        self.store.begin_session()
        self.store.record_activity()
        self.thread = threading.Thread(target=self._run, name='session-heartbeat', daemon=True)
        self.thread.start()

    def _run(self):
        while not self.stop.wait(60):
            try:
                self.store.record_activity()
            except Exception:
                return

    def close(self):
        if self.stop.is_set():
            return
        self.stop.set()
        self.thread.join(timeout=2)
        self.store.end_session()
