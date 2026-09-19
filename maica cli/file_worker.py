# -*- coding: utf-8 -*-
"""Fixed-operation file worker. Production entry is an isolated bwrap process."""
from __future__ import annotations

import contextlib
import datetime as dt
import json
import os
from pathlib import PurePosixPath
import re
import stat
import sys
import uuid

MAX_READ = 100_000
MAX_FILE = 800_000
MAX_REQUEST = 1_048_576
FIELDS = {
    'list_my_space': ({'path'}, set()),
    'read_my_file': ({'path'}, {'path'}),
    'write_my_file': ({'path', 'content'}, {'path', 'content'}),
    'edit_my_file': ({'path', 'find', 'replace'}, {'path', 'find', 'replace'}),
    'append_to_diary': ({'entry'}, {'entry'}),
    'leave_letter': ({'title', 'body'}, {'title', 'body'}),
    'read_user_file': ({'path'}, {'path'}),
    'list_user_dir': ({'path'}, {'path'}),
}
WRITES = {'write_my_file', 'edit_my_file', 'append_to_diary', 'leave_letter'}


def validate(tool: str, args: dict) -> None:
    if tool not in FIELDS or not isinstance(args, dict):
        raise ValueError('Unknown file operation or invalid arguments')
    allowed, required = FIELDS[tool]
    if set(args) - allowed or required - set(args):
        raise ValueError('Unexpected or missing file tool arguments')
    if any(not isinstance(value, str) or '\0' in value for value in args.values()):
        raise ValueError('File tool arguments must be NUL-free strings')
    if len(json.dumps(args, ensure_ascii=False).encode('utf-8')) > MAX_REQUEST:
        raise ValueError('File tool request is too large')


def _parts(path: str) -> tuple[str, ...]:
    item = PurePosixPath(path)
    if item.is_absolute() or '..' in item.parts or '\\' in path or '\0' in path:
        raise PermissionError('Only relative paths inside an approved root are allowed')
    if any(part.startswith('.maica-') or part == '.audit.log' for part in item.parts):
        raise PermissionError('Reserved internal path')
    return item.parts


@contextlib.contextmanager
def directory(root: str, parts: tuple[str, ...], create: bool = False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    fd = os.open(root, flags)
    try:
        for name in parts:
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


def regular(info: os.stat_result) -> None:
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise PermissionError('Only regular, single-link files are allowed')


def exists(fd: int, name: str) -> bool:
    try:
        regular(os.stat(name, dir_fd=fd, follow_symlinks=False))
        return True
    except FileNotFoundError:
        return False


def read(fd: int, name: str, limit: int) -> bytes:
    handle = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=fd)
    with os.fdopen(handle, 'rb') as stream:
        info = os.fstat(stream.fileno())
        regular(info)
        if info.st_size > limit:
            raise ValueError('File exceeds the operation size limit')
        data = stream.read(limit + 1)
        if len(data) > limit:
            raise ValueError('File exceeds the operation size limit')
        return data


def replace(fd: int, name: str, data: bytes) -> None:
    if len(data) > MAX_FILE:
        raise ValueError('Updated file exceeds the write size limit')
    exists(fd, name)
    temporary = '.maica-' + uuid.uuid4().hex
    handle = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
    try:
        with os.fdopen(handle, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        exists(fd, name)
        os.replace(temporary, name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
    finally:
        try:
            os.unlink(temporary, dir_fd=fd)
        except FileNotFoundError:
            pass


def execute(tool: str, args: dict, root: str = '/sandbox', *, host_local_time: str | None = None) -> dict:
    """Not a host fallback: root override is only for isolated unit fixtures."""
    validate(tool, args)
    path = args.get('path', '.')
    content = args.get('content', '')
    if tool == 'append_to_diary':
        path = 'diary/diary.md'
        if not args['entry'].strip():
            raise ValueError('Diary entry is empty')
        if not isinstance(host_local_time, str):
            raise ValueError('A trusted host timestamp is required')
        timestamp = dt.datetime.fromisoformat(host_local_time)
        if timestamp.utcoffset() is None:
            raise ValueError('The host timestamp must include a timezone offset')
        content = '\n### ' + timestamp.isoformat(timespec='minutes') + '\n' + args['entry'] + '\n'
    elif tool == 'leave_letter':
        title = args['title'].strip()
        name = re.sub(r'[^\w\- ]+', '', title)[:60].strip().replace(' ', '_') or 'untitled'
        path = 'letters/' + name + '.md'
        content = '# ' + title + '\n\n' + args['body']
    parts = _parts(path)
    if tool.startswith('list_'):
        with directory(root, parts) as fd:
            items = []
            with os.scandir(fd) as entries:
                for item in entries:
                    if item.name.startswith('.') or item.is_symlink():
                        continue
                    items.append(item.name + ('/' if item.is_dir(follow_symlinks=False) else ''))
                    if len(items) >= 200:
                        break
        return {'ok': True, 'path': path, 'items': sorted(items)}
    if not parts:
        raise ValueError('A file path is required')
    with directory(root, parts[:-1], create=tool in WRITES) as fd:
        name = parts[-1]
        if tool.startswith('read_'):
            data = read(fd, name, MAX_READ)
            return {'ok': True, 'path': path, 'content': data.decode('utf-8'), 'truncated': False}
        if len(content) > 200_000:
            raise ValueError('Text exceeds the write character limit')
        original = read(fd, name, MAX_FILE) if exists(fd, name) else None
        if tool == 'edit_my_file':
            if original is None:
                raise FileNotFoundError('The file does not exist')
            if not args['find']:
                raise ValueError('Find text is empty')
            before = original.decode('utf-8')
            if args['find'] not in before:
                raise ValueError('Find text not present')
            content = before.replace(args['find'], args['replace'])
        elif tool == 'append_to_diary':
            content = (original or b'').decode('utf-8') + content
        data = content.encode('utf-8')
        if len(data) > MAX_FILE or len(content) > 200_000:
            raise ValueError('Updated file exceeds the write size limit')
        if original is not None:
            replace(fd, name + '.bak', original)
        replace(fd, name, data)
    return {'ok': True, 'path': path, 'bytes': len(data)}


def main() -> None:
    import resource
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_FILE * 2, MAX_FILE * 2))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
    resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024, 256 * 1024 * 1024))
    request = sys.stdin.buffer.read(MAX_REQUEST + 1)
    try:
        if len(request) > MAX_REQUEST:
            raise ValueError('Request too large')
        data = json.loads(request.decode('utf-8'))
        if data.get('tool') == '__probe__':
            status = dict(line.split(':', 1) for line in open('/proc/self/status', encoding='utf-8') if ':' in line)
            result = {'ok': True, 'net_ns': os.readlink('/proc/self/ns/net'),
                      'no_new_privs': status['NoNewPrivs'].strip() == '1',
                      'capabilities_dropped': int(status['CapEff'].strip(), 16) == 0,
                      'home_hidden': not os.path.exists('/home') and not os.path.exists('/root'),
                      'clean_environment': set(os.environ) <= {'PATH', 'LANG', 'LC_ALL', 'LC_CTYPE', 'PWD'},
                      'environment_names': sorted(os.environ)}
        else:
            mount = data.get('mount', '/sandbox')
            if mount != '/sandbox' and not re.fullmatch(r'/readonly/\d+', mount):
                raise PermissionError('Invalid mount')
            if mount != '/sandbox' and data.get('tool') not in {'read_user_file', 'list_user_dir'}:
                raise PermissionError('Read-only mount')
            result = execute(data['tool'], data['args'], mount, host_local_time=data.get('host_local_time'))
    except Exception as exc:
        # Never echo tool arguments, content, or the interpreter exception text.
        result = {'ok': False, 'error': type(exc).__name__ + ': file operation rejected'}
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
