# -*- coding: utf-8 -*-
"""Registered file capabilities; all file access goes through the isolated broker."""
from __future__ import annotations

from typing import Any
import sandbox

OPERATIONS = {
    'list_my_space': ('List a folder in your sandbox.', ('path',), ()),
    'read_my_file': ('Read a UTF-8 file in your sandbox.', ('path',), ('path',)),
    'write_my_file': ('Write a sandbox file, retaining a backup.', ('path', 'content'), ('path', 'content')),
    'edit_my_file': ('Replace text in a sandbox file.', ('path', 'find', 'replace'), ('path', 'find', 'replace')),
    'append_to_diary': ('Append to your sandbox diary.', ('entry',), ('entry',)),
    'leave_letter': ('Write a letter inside your sandbox.', ('title', 'body'), ('title', 'body')),
    'read_user_file': ('Read a UTF-8 file inside an explicitly approved read-only folder.', ('path',), ('path',)),
    'list_user_dir': ('List an explicitly approved read-only folder.', ('path',), ('path',)),
}


def build_file_tools(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    def info(args: dict) -> dict:
        if args != {}:
            raise ValueError('get_file_space_info takes no arguments')
        return sandbox.permission_info(config)

    result = {'get_file_space_info': {
        'schema': {'type': 'function', 'function': {
            'name': 'get_file_space_info',
            'description': 'Report the real filesystem boundary and availability. Never invent paths. Unavailable means no file operations are permitted.',
            'parameters': {'type': 'object', 'properties': {}, 'additionalProperties': False}}},
        'run': info,
    }}
    if not sandbox.permission_info(config)['available']:
        return result
    for name, (description, fields, required) in OPERATIONS.items():
        result[name] = {
            'schema': {'type': 'function', 'function': {
                'name': name, 'description': description,
                'parameters': {'type': 'object', 'properties': {key: {'type': 'string'} for key in fields},
                               'required': list(required), 'additionalProperties': False}}},
            'run': lambda args, operation=name: sandbox.invoke(config, operation, args),
        }
    return result
