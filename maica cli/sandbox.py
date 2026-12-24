# -*- coding: utf-8 -*-
"""Fail-closed filesystem broker. Only the isolated worker performs tool I/O."""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import uuid

from system_time import local_timestamp

DEFAULT_SUBDIRS = ('letters', 'diary', 'notes')
AUDIT_FILE = 'file-tools.jsonl'
_LOCK = threading.RLock()
_STATUS: tuple[float, dict] | None = None
from app_paths import CLI_DIR
WORKER = CLI_DIR / 'file_worker.py'
MAX_REQUEST = 1_048_576


def _absolute(path: str | Path) -> Path:
    raw = Path(path).expanduser()
    if '..' in raw.parts:
        raise PermissionError('Parent traversal is not allowed')
    return Path(os.path.abspath(raw))


def sandbox_root(config: dict[str, Any]) -> Path:
    return _absolute(str(config.get('sandbox_root') or '').strip() or Path.home() / 'Monika')


def readonly_roots(config: dict[str, Any]) -> list[Path]:
    raw = config.get('sandbox_readonly_allowlist') or []
    if not isinstance(raw, list):
        raise ValueError('Read-only allowlist must be a list of directories')
    return list(dict.fromkeys(_absolute(item) for item in raw))


def _within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


@contextlib.contextmanager
def open_directory(path: Path, create: bool = False):
    """Pin the directory without following any symlink in its ancestry."""
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open('/', flags)
    try:
        for name in path.parts[1:]:
            if create:
                try:
                    os.mkdir(name, 0o700, dir_fd=fd)
                except FileExistsError:
                    pass
            next_fd = os.open(name, flags, dir_fd=fd)
            os.close(fd)
            fd = next_fd
        yield fd
    finally:
        os.close(fd)


def audit_path() -> Path:
    base = os.environ.get('MAICA_AUDIT_DIR')
    return _absolute(base) / AUDIT_FILE if base else _absolute(
        Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'maica'
    ) / AUDIT_FILE


def validate_roots(config: dict[str, Any]) -> None:
    protected = [Path.home(), WORKER.parent, Path('/usr'), Path('/etc'), audit_path().parent]
    protected.extend(_absolute(path) for path in config.get('_sandbox_private_paths', []))
    for root in [sandbox_root(config), *readonly_roots(config)]:
        if root == Path('/') or any(_within(path, root) for path in protected):
            raise PermissionError('A sandbox mount would expose protected application or account data')
        for private in (Path.home() / '.ssh', Path.home() / '.config', Path.home() / '.codex'):
            if _within(root, private):
                raise PermissionError('Private account directories cannot be mounted')


def ensure_sandbox(config: dict[str, Any]) -> Path:
    validate_roots(config)
    root = sandbox_root(config)
    with open_directory(root, create=True):
        pass
    for sub in DEFAULT_SUBDIRS:
        with open_directory(root / sub, create=True):
            pass
    return root


def audit(config: dict[str, Any], action: str, detail: Any) -> None:
    """Host-only append; failures deliberately propagate to deny a tool action."""
    target = audit_path()
    if any(_within(target, root) for root in [sandbox_root(config), *readonly_roots(config)]):
        raise PermissionError('Audit storage must be outside every tool mount')
    record = {'created_at': local_timestamp(),
              'action': action, 'detail': detail}
    data = (json.dumps(record, ensure_ascii=False) + '\n').encode('utf-8')
    with _LOCK, open_directory(target.parent, create=True) as fd:
        handle = os.open(target.name, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                         0o600, dir_fd=fd)
        with os.fdopen(handle, 'ab') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                raise PermissionError('Audit target is not a private regular file')
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())


def _resolve(config: dict, user_path: str, writable: bool) -> tuple[Path, int, str]:
    root = sandbox_root(config)
    value = str(user_path or '.')
    if value.startswith('sandbox://'):
        value = value[len('sandbox://'):] or '.'
    candidate = _absolute(Path(value) if Path(value).is_absolute() else root / value)
    roots = [root] if writable else [root, *readonly_roots(config)]
    for index, allowed in enumerate(roots):
        if _within(candidate, allowed):
            relative = candidate.relative_to(allowed)
            current = allowed
            for name in relative.parts:
                current = current / name
                try:
                    info = current.lstat()
                except FileNotFoundError:
                    break
                if stat.S_ISLNK(info.st_mode) or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1):
                    raise PermissionError('Symbolic links and hard-linked files are not allowed')
            return candidate, index, relative.as_posix()
    raise PermissionError('Path is outside the recorded filesystem boundary')


def resolve_writable(config: dict, user_path: str) -> Path:
    try:
        return _resolve(config, user_path, True)[0]
    except (ValueError, PermissionError):
        audit(config, 'deny_write', {'path_hash': hashlib.sha256(str(user_path).encode()).hexdigest()})
        raise


def resolve_readable(config: dict, user_path: str) -> Path:
    try:
        return _resolve(config, user_path, False)[0]
    except (ValueError, PermissionError):
        audit(config, 'deny_read', {'path_hash': hashlib.sha256(str(user_path).encode()).hexdigest()})
        raise


def _system_lib_args() -> list[str]:
    args: list[str] = []
    for mount in ('/lib', '/lib64'):
        path = Path(mount)
        if path.is_symlink():
            real = os.path.realpath(mount)
            if real == '/usr' or real.startswith('/usr/'):
                args.extend(['--symlink', real.lstrip('/'), mount])
            elif Path(real).is_dir():
                args.extend(['--ro-bind', mount, mount])
        elif path.is_dir():
            args.extend(['--ro-bind', mount, mount])
    return args


def _run(root: Path, readonly: list[Path], request: dict) -> dict:
    if not sys.platform.startswith('linux') or not shutil.which('bwrap'):
        raise PermissionError('System filesystem isolation is unavailable')
    # The isolated worker cannot read the host timezone. Send a trusted clock
    # separately from model arguments; never mount /etc or inherit extra env.
    request = {**request, 'host_local_time': local_timestamp()}
    encoded = json.dumps(request, ensure_ascii=False).encode('utf-8')
    if len(encoded) > MAX_REQUEST:
        raise ValueError('Tool request exceeds the size limit')
    with contextlib.ExitStack() as stack:
        root_fd = stack.enter_context(open_directory(root))
        read_fds = [stack.enter_context(open_directory(path)) for path in readonly]
        worker_fd = os.open(WORKER, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        stack.callback(os.close, worker_fd)
        command = [shutil.which('bwrap'), '--unshare-all', '--die-with-parent', '--new-session',
                   '--cap-drop', 'ALL', '--clearenv', '--setenv', 'PATH', '/usr/bin',
                   '--setenv', 'LANG', 'C.UTF-8', '--ro-bind', '/usr', '/usr',
                   *_system_lib_args(),
                   '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
                   '--ro-bind', f'/proc/self/fd/{worker_fd}', '/app/file_worker.py',
                   '--bind', f'/proc/self/fd/{root_fd}', '/sandbox']
        for index, fd in enumerate(read_fds):
            command.extend(['--ro-bind', f'/proc/self/fd/{fd}', f'/readonly/{index}'])
        command.extend(['--chdir', '/sandbox', '--', '/usr/bin/python3', '-I', '-B', '/app/file_worker.py'])
        result = subprocess.run(command, input=encoded, capture_output=True, timeout=10,
                                env={'PATH': '/usr/bin', 'LANG': 'C.UTF-8'},
                                pass_fds=(root_fd, worker_fd, *read_fds), close_fds=True)
    if result.returncode or len(result.stdout) > MAX_REQUEST:
        raise PermissionError('Isolated file worker failed; file tools remain disabled')
    output = json.loads(result.stdout.decode('utf-8'))
    if not isinstance(output, dict):
        raise PermissionError('Invalid isolated worker response')
    return output


def isolation_status(refresh: bool = False) -> dict:
    global _STATUS
    with _LOCK:
        if not refresh and _STATUS is not None and time.monotonic() - _STATUS[0] < 30:
            return dict(_STATUS[1])
        result = {'available': False, 'backend': 'bubblewrap', 'error': 'System isolation is unavailable; file tools are disabled'}
        try:
            with tempfile.TemporaryDirectory(prefix='maica-isolation-') as temporary:
                probe = _run(Path(temporary), [], {'tool': '__probe__'})
            valid = all(probe.get(key) for key in ('ok', 'no_new_privs', 'capabilities_dropped', 'home_hidden', 'clean_environment'))
            if valid and probe.get('net_ns') != os.readlink('/proc/self/ns/net'):
                result = {'available': True, 'backend': 'bubblewrap', 'error': ''}
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
        _STATUS = (time.monotonic(), result)
        return dict(result)


def permission_info(config: dict[str, Any]) -> dict[str, Any]:
    status = isolation_status()
    writable_root = ''
    ro_roots: list[str] = []
    try:
        writable_root = str(sandbox_root(config))
        ro_roots = [str(path) for path in readonly_roots(config)]
        validate_roots(config)
    except (ValueError, PermissionError) as exc:
        status = {**status, 'available': False, 'error': str(exc)}
    return {'logical_root': 'sandbox://', 'writable_root': writable_root,
            'readonly_roots': ro_roots,
            'write_policy': 'sandbox_only', 'external_read_policy': 'explicit_allowlist_only',
            'external_write_allowed': False, 'default_folders': list(DEFAULT_SUBDIRS),
            'max_read_bytes': 100_000, 'max_write_characters': 200_000, **status}


def invoke(config: dict, tool: str, args: dict) -> dict:
    from file_worker import validate
    validate(tool, args)
    with _LOCK:
        request_id = uuid.uuid4().hex
        metadata = {'request_id': request_id, 'tool': tool}
        audit(config, 'requested', metadata)
        try:
            if not isolation_status()['available']:
                raise PermissionError('File tools require working system isolation')
            validate_roots(config)
            root = ensure_sandbox(config)
            readonly = readonly_roots(config)
            mount, relative = '/sandbox', None
            target_readonly: Path | None = None
            if 'path' in args:
                resolved, index, relative = _resolve(config, args['path'], tool not in {'read_user_file', 'list_user_dir'})
                if index:
                    target_readonly = readonly[index - 1]
                    mount = '/readonly/0'
                metadata['path'] = relative
            parameters = dict(args)
            if relative is not None:
                parameters['path'] = relative
            mounted_readonly = [target_readonly] if target_readonly is not None else []
            output = _run(root, mounted_readonly, {'tool': tool, 'args': parameters, 'mount': mount})
            if not output.get('ok'):
                raise PermissionError(str(output.get('error') or 'File operation rejected'))
            if 'path' in output:
                actual = (root if target_readonly is None else target_readonly) / output['path']
                output.update({'resolved_path': str(actual), 'logical_path':
                               'sandbox://' + output['path'] if mount == '/sandbox' else str(actual)})
        except Exception:
            audit(config, 'rejected', metadata)
            raise
        # If this fails, the earlier intent record remains; never claim rollback.
        audit(config, 'completed', metadata)
        return output
