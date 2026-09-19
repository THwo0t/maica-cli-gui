"""Host-local wall time for records; use monotonic clocks for elapsed time."""
from __future__ import annotations

import datetime as dt


def local_now() -> dt.datetime:
    """Resolve the OS timezone for this instant, without a fixed offset cache."""
    return dt.datetime.now().astimezone()


def local_timestamp(timespec: str = 'seconds') -> str:
    return local_now().isoformat(timespec=timespec)


def local_wall_time(value: dt.datetime) -> dt.datetime:
    """Legacy naive values are already local; convert explicitly zoned imports."""
    if value.tzinfo is not None:
        return value.astimezone().replace(tzinfo=None)
    return value


def parse_local_datetime(value: str) -> dt.datetime:
    return local_wall_time(dt.datetime.fromisoformat(value))


def display_local_datetime(value: str) -> str:
    """Render valid profile timestamps locally without rewriting stored values."""
    try:
        return dt.datetime.fromisoformat(value).astimezone().isoformat(timespec='seconds')
    except (TypeError, ValueError, OverflowError):
        return ''
