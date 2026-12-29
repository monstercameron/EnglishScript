from __future__ import annotations

import math
import re
from decimal import Decimal

from .lexer import EnglishError
from ._total_tables import _enum_values


_READ = re.compile(r'^  Read from ([a-z][a-z0-9 ]*)\.$', re.I)
_LEGACY = re.compile(r'^The (.+?) are (.+?), in that order:$', re.I)
_TYPED = re.compile(r'^The (.+?) give (.+?) for (.+):$', re.I)
_FIELD = re.compile(r'^(?:(?:a|an|some)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)$', re.I)
_KEY = re.compile(r'(?:^|\s+(at|by|on|from|to|toward|against)\s+)(?:each\s+)?(?:(?:a|an)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)', re.I)


def _name(value):
    return ' '.join(value.casefold().split())


def _types(declarations):
    enums, bounds, units = {}, {}, {}
    for m in re.finditer(r'^[ \t]*An? ([^\n]+?) is one of ([^\n.]+(?:\n[ \t]+[^\n.]+)*)\.[ \t]*$', declarations, re.I | re.M):
        enums[_name(m[1])] = {_name(v): ' '.join(v.split()) for v in _enum_values(m[2])}
    for m in re.finditer(r'^\s*An? (.+?) is a whole number (?:from|between) (-?\d+) (?:through|and) (-?\d+)\.\s*$', declarations, re.I | re.M):
        bounds[_name(m[1])] = (int(m[2]), int(m[3]))
    for m in re.finditer(r'^\s*An? (.+?) is a whole number that is at least (-?\d+)\.\s*$', declarations, re.I | re.M):
        bounds[_name(m[1])] = (int(m[2]), None)
    for m in re.finditer(r'^\s*An? (.+?) is a whole number of ([a-z][a-z ]*)\.\s*$', declarations, re.I | re.M):
        units[_name(m[1])] = m[2].strip()
    return enums, bounds, units


def _columns(text):
    parts = re.split(r',\s*(?:and\s+)?|\s+and\s+', text, flags=re.I)
    fields = []
    for part in parts:
        match = _FIELD.fullmatch(part.strip())
        if not match:
            raise EnglishError(f'Expected a typed resource table column: {part}.')
        fields.append((_name(match[1]), _name(match[2])))
    return fields


def _literal(value, typ, types):
    enums, bounds, units = types
    if typ == 'text':
        if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 or c in '{}\u0085\u2028\u2029' for c in value):
            raise EnglishError('A resource text value must be a single line without braces or control characters.')
        return '"' + value.replace('"', '""').replace('{', '{{').replace('}', '}}') + '"'
    if typ in enums:
        if not isinstance(value, str) or _name(value) not in enums[typ]:
            raise EnglishError(f'A resource value must be a declared {typ}.')
        return enums[typ][_name(value)]
    if typ in bounds or typ in units or typ == 'whole number':
        if isinstance(value, bool) or not isinstance(value, int):
            raise EnglishError(f'A resource value for {typ} must be a whole number.')
        if typ in bounds:
            low, high = bounds[typ]
            if value < low or (high is not None and value > high):
                raise EnglishError(f'A resource value for {typ} is outside its declared bounds.')
        return f'{value} {units[typ]}' if typ in units else str(value)
    if typ == 'number':
        if isinstance(value, bool) or not isinstance(value, (int, float)) or (isinstance(value, float) and not math.isfinite(value)):
            raise EnglishError('A resource number must be finite.')
        return format(Decimal(str(value)), 'f')
    raise EnglishError(f'Unknown resource column type "{typ}".')


def _row(record, fields, types):
    if not isinstance(record, dict):
        raise EnglishError('A resource row must be an object.')
    expected = {name for name, _ in fields}
    if set(record) != expected:
        missing = sorted(expected - set(record))
        extra = sorted(set(record) - expected)
        raise EnglishError(f'A resource row has missing fields {missing} and extra fields {extra}.')
    values = []
    for name, typ in fields:
        try:
            values.append(_literal(record[name], typ, types))
        except EnglishError as error:
            raise EnglishError(f'Column "{name}": {error}') from error
    return values


def expand_tables(source, load, declarations):
    lines = source.splitlines()
    types = _types((declarations or '') + '\n' + source)
    output = []
    for index, line in enumerate(lines):
        read = _READ.fullmatch(line)
        if not read:
            output.append(line)
            continue
        if not output or index == 0:
            raise EnglishError('Read from must appear directly below a table heading.')
        header = output[-1]
        legacy, typed = _LEGACY.fullmatch(header), _TYPED.fullmatch(header)
        extended = re.fullmatch(r'The (.+?) are (.+?) for (.+?), in that order:', header, re.I)
        if extended:
            legacy = None
        if not legacy and not typed and not extended:
            raise EnglishError('Read from must appear directly below a supported table heading.')
        if index + 1 < len(lines) and lines[index + 1].startswith('  ') and lines[index + 1].strip():
            raise EnglishError('A resource table cannot mix imported and inline rows.')
        data = load(read[1])
        if legacy:
            columns = _columns(legacy[2])
            if not isinstance(data, dict):
                raise EnglishError('A keyed resource table must be a JSON object.')
            names = [n for n, _ in columns]
            if len(names) != len(set(names)):
                raise EnglishError('A resource table cannot repeat a column.')
            rendered = [name if typ in {'text', 'number', 'whole number'} or typ in types[1] or typ in types[2] else f'{name} ({typ})' for name, typ in columns]
            output[-1] = f'The {legacy[1]} are ' + ', '.join(rendered[:-1]) + (' and ' if len(rendered) > 1 else '') + rendered[-1] + ', in that order:'
            for key, row in data.items():
                try:
                    key_literal = _literal(key, 'text', types)
                    values = _row(row, columns, types)
                except EnglishError as error:
                    raise EnglishError(f'Resource "{read[1]}", key {key!r}: {error}') from error
                output.append(f'  {key_literal} has ' + ', '.join(values) + '.')
            continue
        columns = _columns(extended[2] if extended else typed[2])
        key_text = extended[3] if extended else typed[3]
        keys = []
        cursor = 0
        separators = []
        for match in _KEY.finditer(key_text):
            if match.start() != cursor:
                raise EnglishError(f'Cannot read resource table key: {key_text}.')
            separators.append(match[1])
            keys.append((_name(match[2]), _name(match[3])))
            cursor = match.end()
        if not keys or cursor != len(key_text):
            raise EnglishError(f'Cannot read resource table key: {key_text}.')
        fields = keys + columns
        names = [n for n, _ in fields]
        if len(names) != len(set(names)):
            raise EnglishError('A resource table cannot repeat a field.')
        if isinstance(data, dict) and len(keys) == 1 and keys[0][1] in {'text', *types[0]}:
            data = [dict(row, **{keys[0][0]: key}) if isinstance(row, dict) and keys[0][0] not in row else None for key, row in data.items()]
        if not isinstance(data, list):
            raise EnglishError(f'Resource "{read[1]}" must be a JSON array or a single-key object.')
        if extended:
            if keys[0][1] != 'text' or len(keys) > 2 or (len(keys) == 2 and (keys[1][1] != 'number' or separators[1].casefold() != 'from')):
                raise EnglishError('An ordered resource table needs a text key and an optional numeric threshold.')
            rendered = [name if typ in {'text', 'number', 'whole number'} or typ in types[1] or typ in types[2] else f'{name} ({typ})' for name, typ in columns]
            output[-1] = f'The {extended[1]} are ' + ', '.join(rendered[:-1]) + (' and ' if len(rendered) > 1 else '') + rendered[-1] + ', in that order:'
        seen = set()
        for row_number, record in enumerate(data, 1):
            try:
                values = _row(record, fields, types)
            except EnglishError as error:
                raise EnglishError(f'Resource "{read[1]}", row {row_number}: {error}') from error
            identity = tuple(values[:len(keys)])
            if identity in seen:
                raise EnglishError(f'Resource "{read[1]}", row {row_number}: duplicate key {identity}.')
            seen.add(identity)
            key_literal = values[0] + ''.join(f' {sep} {value}' for sep, value in zip(separators[1:], values[1:len(keys)]))
            output.append(f'  {key_literal} {"has" if extended else "gives"} ' + ', '.join(values[len(keys):]) + '.')
    result = '\n'.join(output)
    return result + ('\n' if source.endswith('\n') and result else '')
