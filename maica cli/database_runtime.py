# -*- coding: utf-8 -*-
"""Connection ownership and serialized, nestable SQLite transactions."""
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
import sqlite3
import threading
import weakref

_LOCKS: dict[str, threading.RLock] = {}
_LOCKS_GUARD = threading.Lock()


class MigrationRequired(RuntimeError):
    def __init__(self, current: int, target: int):
        self.current, self.target = current, target
        super().__init__(f'Database upgrade {current} -> {target} requires approval; a verified backup will be created first.')


class FutureSchemaError(RuntimeError):
    pass


def atomic(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self.transaction():
            return method(self, *args, **kwargs)
    return wrapped


class DatabaseRuntime:
    def __init__(self, path: Path, readonly: bool = False):
        self.path = Path(path).resolve()
        self.readonly = readonly
        if not readonly:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        with _LOCKS_GUARD:
            self._write_lock = _LOCKS.setdefault(str(self.path), threading.RLock())
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._thread_connections: list[tuple[weakref.ReferenceType[threading.Thread], sqlite3.Connection]] = []
        self._closed = False

    def _prune_dead_connections(self) -> None:
        alive: list[tuple[weakref.ReferenceType[threading.Thread], sqlite3.Connection]] = []
        dead: list[sqlite3.Connection] = []
        for ref, connection in self._thread_connections:
            owner = ref()
            if owner is None or not owner.is_alive():
                dead.append(connection)
            else:
                alive.append((ref, connection))
        if not dead:
            return
        self._thread_connections = alive
        dead_ids = {id(c) for c in dead}
        self._connections = [c for c in self._connections if id(c) not in dead_ids]
        for connection in dead:
            try:
                connection.close()
            except sqlite3.Error:
                pass

    @property
    def conn(self) -> sqlite3.Connection:
        with self._write_lock:
            if self._closed:
                raise RuntimeError('Database is closed')
            self._prune_dead_connections()
            connection = getattr(self._local, 'connection', None)
            if connection is None:
                uri = self.path.as_uri() + ('?mode=ro' if self.readonly else '?mode=rwc')
                connection = sqlite3.connect(uri, uri=True, timeout=5, check_same_thread=False)
                connection.row_factory = sqlite3.Row
                connection.execute('PRAGMA busy_timeout=5000')
                connection.execute('PRAGMA trusted_schema=OFF')
                if self.readonly:
                    connection.execute('PRAGMA query_only=ON')
                self._local.connection = connection
                self._local.depth = 0
                self._connections.append(connection)
                self._thread_connections.append((weakref.ref(threading.current_thread()), connection))
            return connection

    def close_current_thread(self) -> None:
        with self._write_lock:
            connection = getattr(self._local, 'connection', None)
            if connection is None:
                return
            self._local.connection = None
            self._local.depth = 0
            self._thread_connections = [(ref, c) for ref, c in self._thread_connections if c is not connection]
            self._connections = [c for c in self._connections if c is not connection]
            try:
                connection.close()
            except sqlite3.Error:
                pass

    @contextmanager
    def mutation_guard(self, check):
        previous = getattr(self._local, 'mutation_check', None)
        self._local.mutation_check = check
        try:
            yield
        finally:
            self._local.mutation_check = previous

    @contextmanager
    def transaction(self, *, write: bool = True):
        if write and self.readonly:
            raise PermissionError('Read-only database')
        with self._write_lock:
            check = getattr(self._local, 'mutation_check', None) if write else None
            if check:
                check()
            conn = self.conn
            depth = self._local.depth
            savepoint = f'maica_transaction_{depth}'
            if depth == 0:
                if conn.in_transaction:
                    raise RuntimeError('An unmanaged transaction must be committed or rolled back first')
                conn.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            else:
                conn.execute(f'SAVEPOINT {savepoint}')
            self._local.depth += 1
            try:
                yield conn
                if check:
                    check()
                if depth:
                    conn.execute(f'RELEASE SAVEPOINT {savepoint}')
                else:
                    conn.commit()
            except BaseException:
                if depth:
                    conn.execute(f'ROLLBACK TO SAVEPOINT {savepoint}')
                    conn.execute(f'RELEASE SAVEPOINT {savepoint}')
                else:
                    conn.rollback()
                raise
            finally:
                self._local.depth = depth

    def _commit(self):
        if not getattr(self._local, 'depth', 0):
            self.conn.commit()

    def _execute_schema(self, script: str):
        # Only constant, trigger-free schema scripts use this helper. Unlike
        # executescript(), execute() does not implicitly commit the transaction.
        for statement in script.split(';'):
            if statement.strip():
                self.conn.execute(statement)

    def close(self):
        with self._write_lock:
            for connection in self._connections:
                connection.close()
            self._connections.clear()
            self._thread_connections.clear()
            self._local.connection = None
            self._local.depth = 0
            self._closed = True
