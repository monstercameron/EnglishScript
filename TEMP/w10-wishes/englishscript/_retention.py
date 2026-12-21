from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from .lexer import EnglishError


_KIND = re.compile(r'^\s*An? ([a-z][a-z0-9 ]*?) (?:has|also has) (.+)\.$', re.I)
_RECORD_KIND = re.compile(r'^\s*An? [a-z][a-z0-9 ]*? is a record with\b', re.I)
_FIELD = re.compile(r'(?:(a|an|some)\s+)?(?:(private)\s+)?(?:(forgettable)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)', re.I)
_FORGET = re.compile(r'^(\s*)Forget ([a-z][a-z0-9 ]*(?:\s+[a-z][a-z0-9 ]*)*)\'s ([a-z][a-z0-9 ]*)\.$', re.I)
_EXPIRY = re.compile(r'(?i)(?:,\s*)?expiring after\s+([0-9]+(?:\.[0-9]+)?)\s+(seconds?|minutes?|hours?|days?)\s*$')
_UNITS = {'second': 1, 'minute': 60, 'hour': 3600, 'day': 86400}
_KEY = lambda text: ' '.join(text.casefold().split())


def _split(text):
    result, start, depth, index = [], 0, 0, 0
    while index < len(text):
        if text[index] == '(':
            depth += 1
        elif text[index] == ')':
            depth -= 1
        elif depth == 0 and text[index] == ',':
            result.append(text[start:index].strip())
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            if text[index:index + 4].casefold() == 'and ':
                index += 4
            start = index
            continue
        elif depth == 0 and text[index:index + 5].casefold() == ' and ':
            result.append(text[start:index].strip())
            index += 5
            start = index
            continue
        index += 1
    result.append(text[start:].strip())
    return [part for part in result if part]


def declarations(source):
    fields = {}
    for line in source.splitlines():
        kind = _KIND.fullmatch(line)
        if not kind:
            if _RECORD_KIND.match(line) and re.search(r'(?i)\bforgettable\b', line):
                raise EnglishError('Forgettable fields in immutable records are unsupported; declare a stored optional field.')
            continue
        body = kind[2]
        expiry = _EXPIRY.search(body)
        ttl_seconds = None
        if re.search(r'(?i)\bexpiring after\b', body) and expiry is None:
            raise EnglishError('Expiration must use a positive numeric duration in seconds, minutes, hours, or days.')
        if expiry:
            ttl_seconds = Fraction(Decimal(expiry[1])) * _UNITS[expiry[2].casefold().rstrip('s')]
            if ttl_seconds <= 0:
                raise EnglishError('A forgettable field must expire after a positive amount of time.')
            body = body[:expiry.start()].rstrip(' ,')
        items = _split(body)
        if re.search(r'(?i)\bhistorical\b', body) and re.search(r'(?i)\bforgettable\b', body):
            raise EnglishError('Historical fields cannot be forgettable; their stored history could retain erased data.')
        declared_on_line = []
        all_fields_on_line = []
        for item in items:
            field = _FIELD.fullmatch(item)
            if not field:
                continue
            article_word, private, forgettable, name, type_name = field.groups()
            all_fields_on_line.append((name, type_name))
            if forgettable:
                key = (_KEY(kind[1]), _KEY(name))
                if key in fields:
                    raise EnglishError(f'Duplicate forgettable declaration for {key[0]}\'s {key[1]}.')
                if 'if any' not in type_name.casefold() and ttl_seconds is None:
                    raise EnglishError(f'Forgettable {key[0]}\'s {key[1]} must be optional so it can be cleared.')
                entry = {'kind': key[0], 'field': key[1], 'private': bool(private), 'type': type_name,
                         'ttl_seconds': None, 'auto_optional': 'if any' not in type_name.casefold()}
                fields[key] = entry
                declared_on_line.append(entry)
        if expiry:
            if not declared_on_line and len(all_fields_on_line) == 1:
                name, type_name = all_fields_on_line[0]
                key = (_KEY(kind[1]), _KEY(name))
                if key in fields:
                    raise EnglishError(f'Duplicate forgettable declaration for {key[0]}\'s {key[1]}.')
                entry = {'kind': key[0], 'field': key[1], 'private': False, 'type': type_name,
                         'ttl_seconds': None, 'auto_optional': 'if any' not in type_name.casefold()}
                fields[key] = entry
                declared_on_line.append(entry)
            if len(declared_on_line) != 1:
                raise EnglishError('Automatic expiration needs exactly one forgettable field in its declaration.')
            declared_on_line[0]['ttl_seconds'] = ttl_seconds
            declared_on_line[0]['auto_optional'] = 'if any' not in declared_on_line[0]['type'].casefold()
    return fields


def is_forgettable(source, kind, field):
    return (_KEY(kind), _KEY(field)) in declarations(source)


def forgettable_fields(source):
    return tuple(declarations(source))


def expiring_fields(source):
    return {key: item['ttl_seconds'] for key, item in declarations(source).items()
            if item['ttl_seconds'] is not None}


def register_forgettable_fields(world, fields):
    current = set(getattr(world, '_forgettable_fields', ()))
    current.update((_KEY(kind), _KEY(field)) for kind, field in fields)
    world._forgettable_fields = frozenset(current)


def register_expiring_fields(world, fields):
    current = dict(getattr(world, '_forgettable_expirations', {}))
    current.update(((_KEY(kind), _KEY(field)), Fraction(ttl)) for (kind, field), ttl in dict(fields).items())
    world._forgettable_expirations = current


def is_registered_field(world, kind, field):
    return (_KEY(kind), _KEY(field)) in getattr(world, '_forgettable_fields', ())


def assert_snapshot_safe(world):
    declared = getattr(world, '_forgettable_fields', ())
    if not declared:
        return
    raise EnglishError(
        'A world with declared forgettable fields cannot be captured in a snapshot or patch.',
        stage='run',
    )


def validate_external_event(world, states):
    registered = getattr(world, '_forgettable_fields', ())
    if not registered:
        return
    known = {id(thing): (thing, fields) for thing, fields, _, _ in states}
    for thing, fields, _, _ in states:
        for field, value in thing.fields.items():
            if is_registered_field(world, thing.kind, field) and value != fields.get(field):
                raise EnglishError(
                    'External events cannot modify forgettable fields; use a language-managed write.',
                    stage='run',
                )
    inspected = set(known)
    for things in world.things.values():
        for thing in things:
            if id(thing) in inspected:
                continue
            inspected.add(id(thing))
            if any(is_registered_field(world, thing.kind, field) and value is not None
                   for field, value in thing.fields.items()):
                raise EnglishError(
                    'External events cannot create entities with nonempty forgettable fields.',
                    stage='run',
                )


def _clean_declaration(line):
    match = _KIND.fullmatch(line)
    if not match:
        return line
    kind, body = match.groups()
    if not re.search(r'(?i)\bforgettable\b|\bexpiring after\b', body):
        return line
    body = re.sub(r'(?i)(?:,\s*)?expiring after\s+[0-9]+(?:\.[0-9]+)?\s+(?:seconds?|minutes?|hours?|days?)\s*$', '', body)
    fields = declarations(line)

    cleaned_items = []
    for item in _split(body):
        field = _FIELD.fullmatch(item)
        if field is None:
            cleaned_items.append(item)
            continue
        article_word, private, forgettable, name, type_name = field.groups()
        entry = fields.get((_KEY(kind), _KEY(name)))
        if entry is not None and entry['auto_optional']:
            type_name = type_name + ', if any'
        cleaned_items.append(
            f'{article_word + " " if article_word else ""}{"private " if private else ""}{name} ({type_name})'
        )

    if len(cleaned_items) <= 1:
        body = ''.join(cleaned_items)
    else:
        body = ', '.join(cleaned_items[:-1]) + ', and ' + cleaned_items[-1]
    prefix = re.match(r'^\s*(An? [a-z][a-z0-9 ]*? (?:has|also has))\s+', line, re.I)
    if prefix is None:
        return line
    return f'{prefix[1]} {body}.'


def lower(source, declarations_source=None):
    declaration_source = declarations_source if declarations_source is not None else source
    fields = declarations(declaration_source)
    if not fields:
        if re.search(r'(?mi)^\s*Forget\b', source):
            raise EnglishError('Forget needs a declared forgettable field.')
        return source
    rewritten = []
    named_kinds = {}
    for match in re.finditer(r'(?mi)^There is an? ([a-z][a-z0-9 ]*?) called ([a-z][a-z0-9 ]*?)(?: whose | with |\.|$)', declaration_source):
        named_kinds[_KEY(match[2])] = _KEY(match[1])
    for line in source.splitlines():
        match = _FORGET.fullmatch(line)
        if match:
            indent, owner, field = match.groups()
            field_key = _KEY(field)
            candidates = [entry for (kind, name), entry in fields.items() if name == field_key]
            if not candidates:
                raise EnglishError(f'Cannot forget {owner}\'s {field}: the field is not declared forgettable.')
            owner_kind = named_kinds.get(_KEY(owner))
            if owner_kind is None:
                raise EnglishError('Forget requires a declared named owner so the target kind can be checked.')
            matching = [entry for entry in candidates if entry['kind'] == owner_kind]
            if len(matching) != 1:
                raise EnglishError(f'Cannot determine which {owner}\'s {field} is meant by Forget.')
            rewritten.append(f'{indent}Set {owner}\'s {field} to nothing.')
        else:
            rewritten.append(_clean_declaration(line) if _KIND.fullmatch(line) else line)
    return '\n'.join(rewritten) + ('\n' if source.endswith('\n') else '')


def mark_forgotten(world, thing, field):
    key = (getattr(thing, 'serial', None), _KEY(getattr(thing, 'kind', '')), _KEY(field))
    getattr(world, '_retention_expiry_deadlines', {}).pop(key, None)
    getattr(world, '_retention_expiry_tokens', {}).pop(key, None)
    task = getattr(world, '_retention_expiry_tasks', {}).pop(key, None)
    strands = getattr(world, 'strands', None)
    if task is not None and strands is not None and task is not strands.current and not task.done:
        strands.abandon(task)
    tombstones = getattr(world, '_retention_tombstones', None)
    if tombstones is None:
        tombstones = world._retention_tombstones = set()
    if key not in tombstones:
        tombstones.add(key)
        world._retention_epoch = getattr(world, '_retention_epoch', 0) + 1
    return getattr(world, '_retention_epoch', 0)


def is_forgotten(world, thing, field):
    key = (getattr(thing, 'serial', None), _KEY(getattr(thing, 'kind', '')), _KEY(field))
    return key in getattr(world, '_retention_tombstones', ())


def redact_forgotten(world):
    tombstones = getattr(world, '_retention_tombstones', ())
    if not tombstones:
        return
    by_serial = {}
    for things in world.things.values():
        for thing in things:
            by_serial[getattr(thing, 'serial', None)] = thing
    for thing in world.named.values():
        by_serial[getattr(thing, 'serial', None)] = thing
    for serial, kind, field in tombstones:
        thing = by_serial.get(serial)
        if thing is not None and _KEY(getattr(thing, 'kind', '')) == kind and field in thing.fields:
            thing.fields[field] = None


def assert_writable(world, thing, field, value):
    if is_forgotten(world, thing, field) and value is not None:
        raise EnglishError(f'{thing.kind}\'s {field} was forgotten and cannot be restored.', stage='run')


def schedule_expiration(world, thing, field):
    ttl = getattr(world, '_forgettable_expirations', {}).get(
        (_KEY(getattr(thing, 'kind', '')), _KEY(field))
    )
    if ttl is None:
        return
    if world.strands is None:
        raise EnglishError('Automatic field expiration needs the program clock.', stage='run')
    key = (getattr(thing, 'serial', None), _KEY(getattr(thing, 'kind', '')), _KEY(field))
    tokens = getattr(world, '_retention_expiry_tokens', None)
    if tokens is None:
        tokens = world._retention_expiry_tokens = {}
    deadlines = getattr(world, '_retention_expiry_deadlines', None)
    if deadlines is None:
        deadlines = world._retention_expiry_deadlines = {}
    token = object()
    deadline = world.strands.now() + Fraction(ttl)
    tasks = getattr(world, '_retention_expiry_tasks', None)
    if tasks is None:
        tasks = world._retention_expiry_tasks = {}
    previous = tasks.pop(key, None)
    if previous is not None and previous is not world.strands.current and not previous.done:
        world.strands.abandon(previous)
    tokens[key] = token
    deadlines[key] = deadline

    tasks[key] = _schedule_expiration_callback(world, thing, field, key, token, deadline)


def _schedule_expiration_callback(world, thing, field, key, token, deadline):
    tokens = world._retention_expiry_tokens
    deadlines = world._retention_expiry_deadlines

    async def expire():
        if tokens.get(key) is not token or deadlines.get(key) != deadline or is_forgotten(world, thing, field):
            return
        if field not in thing.fields or thing.fields[field] is None:
            return
        old = thing.fields[field]
        world.check_and_update_unique(thing, field, old, None)
        thing.fields[field] = None
        if world.indexes:
            world.changed_field(thing, field, old)
        mark_forgotten(world, thing, field)
        world.changed = True

    from ._knowledge import schedule_expiry as schedule
    return schedule(world.strands, deadline, expire)


def expiry_state(world):
    return (dict(getattr(world, '_retention_expiry_deadlines', {})),
            dict(getattr(world, '_retention_expiry_tokens', {})),
            dict(getattr(world, '_retention_expiry_tasks', {})))


def restore_expiry_state(world, state):
    deadlines, tokens, tasks = state
    current_deadlines = getattr(world, '_retention_expiry_deadlines', None)
    if current_deadlines is None:
        current_deadlines = world._retention_expiry_deadlines = {}
    current_tokens = getattr(world, '_retention_expiry_tokens', None)
    if current_tokens is None:
        current_tokens = world._retention_expiry_tokens = {}
    current_tasks = getattr(world, '_retention_expiry_tasks', None)
    if current_tasks is None:
        current_tasks = world._retention_expiry_tasks = {}
    strands = getattr(world, 'strands', None)
    for key, task in list(current_tasks.items()):
        if task is not tasks.get(key) and strands is not None and task is not strands.current and not task.done:
            strands.abandon(task)
    current_deadlines.clear()
    current_deadlines.update(deadlines)
    current_tokens.clear()
    current_tokens.update(tokens)
    current_tasks.clear()
    current_tasks.update(tasks)
    things = {getattr(thing, 'serial', None): thing
              for group in world.things.values() for thing in group}
    for key, deadline in deadlines.items():
        thing = things.get(key[0])
        if (thing is None or is_forgotten(world, thing, key[2]) or thing.fields.get(key[2]) is None):
            current_deadlines.pop(key, None)
            current_tokens.pop(key, None)
            current_tasks.pop(key, None)
            continue
        task = current_tasks.get(key)
        if task is None or task.done:
            current_tasks[key] = _schedule_expiration_callback(
                world, thing, key[2], key, tokens[key], deadline
            )


def assert_expiration_write_allowed(world, thing, field):
    registered = (_KEY(getattr(thing, 'kind', '')), _KEY(field))
    if registered in getattr(world, '_forgettable_expirations', {}) and world.hold is not None:
        raise EnglishError(
            'An expiring field cannot be changed inside a held or suspending Try.', stage='run'
        )


def assert_expiration_create_allowed(world, kind, fields):
    expiring = getattr(world, '_forgettable_expirations', {})
    if world.hold is not None and any(
            value is not None and (_KEY(kind), _KEY(field)) in expiring
            for field, value in fields.items()):
        raise EnglishError(
            'An entity with an expiring field cannot be created inside a held or suspending Try.', stage='run'
        )


def epoch(world):
    return getattr(world, '_retention_epoch', 0)


def retention_guard(world):
    return epoch(world), frozenset(getattr(world, '_retention_tombstones', ()))


def validate_restore(world, captured_epoch):
    if captured_epoch != retention_guard(world):
        raise EnglishError('This snapshot predates forgetting and cannot restore erased data.', stage='run')


def validate_snapshot_read(world, captured_guard, serial, kind, field):
    captured_tombstones = captured_guard[1] if isinstance(captured_guard, tuple) and len(captured_guard) == 2 else frozenset()
    key = (serial, _KEY(kind), _KEY(field))
    if key in getattr(world, '_retention_tombstones', ()) and key not in captured_tombstones:
        raise EnglishError('This snapshot predates forgetting and cannot reveal erased data.', stage='run')
