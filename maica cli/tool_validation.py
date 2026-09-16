# -*- coding: utf-8 -*-
"""Validate the small JSON schema subset used by registered tools."""
import json
import math


def validate_arguments(schema: dict, value, depth: int = 0) -> None:
    if depth > 12 or len(json.dumps(value, ensure_ascii=False).encode('utf-8')) > 1_048_576:
        raise ValueError('Tool arguments exceed resource limits')
    kind = schema.get('type')
    types = {'object': dict, 'array': list, 'string': str, 'boolean': bool,
             'integer': int, 'number': (int, float), 'null': type(None)}
    if kind in types and (not isinstance(value, types[kind]) or
                          (kind in {'number', 'integer'} and isinstance(value, bool))):
        raise ValueError('Tool argument type mismatch')
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError('Non-finite tool number')
    if 'enum' in schema and value not in schema['enum']:
        raise ValueError('Tool argument is not an allowed value')
    if kind == 'object':
        properties = schema.get('properties', {})
        if set(schema.get('required', [])) - value.keys() or value.keys() - properties.keys():
            raise ValueError('Missing or unknown tool argument')
        for key, item in value.items():
            validate_arguments(properties[key], item, depth + 1)
    elif kind == 'array':
        for item in value:
            validate_arguments(schema.get('items', {}), item, depth + 1)
    elif kind in {'integer', 'number'}:
        if value < schema.get('minimum', -math.inf) or value > schema.get('maximum', math.inf):
            raise ValueError('Tool argument outside the allowed range')
