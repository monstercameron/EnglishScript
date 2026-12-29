from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
import re

from .lexer import EnglishError


_KIND = re.compile(r'^\s*An? ([a-z][a-z0-9 ]*?) (?:has|also has) (.+)\.$', re.I)
_RECORD_KIND = re.compile(r'^\s*An? [a-z][a-z0-9 ]*? is a record with\b', re.I)
_FIELD = re.compile(r'(?:(a|an|some)\s+)?(?:(private)\s+)?(?:(historical)\s+)?(?:(forgettable)\s+)?(?:(historical)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)', re.I)
_FORGET = re.compile(
    r'^(\s*)Forget ([a-z][a-z0-9 ]*(?:\s+[a-z][a-z0-9 ]*)*)\'s ([a-z][a-z0-9 ]*?)'
    r'(?:,\s*preserving only anonymous aggregate counts)?\.$',
    re.I,
)
_EXPIRY = re.compile(r'(?i)(?:,\s*)?expiring after\s+([0-9]+(?:\.[0-9]+)?)\s+(seconds?|minutes?|hours?|days?)\s*$')
_UNITS = {'second': 1, 'minute': 60, 'hour': 3600, 'day': 86400}
_KEY = lambda text: ' '.join(text.casefold().split())
_NOT_CHECKED = (
    'files already written',
    'replies already sent',
    'external services',
    'backups',
)
_REPORT_KINDS = ('field', 'cache', 'history', 'provenance')


@dataclass(frozen=True)
class ErasureReport:
    target: str
    epoch: int
    erased_counts: tuple
    total_erased: int
    not_checked: tuple

    @property
    def counts(self):
        return dict(self.erased_counts)

    def format_report(self):
        parts = [f'{kind}: {count}' for kind, count in self.erased_counts if count > 0]
        erased_summary = ', '.join(parts) if parts else 'none'
        not_checked = ', '.join(self.not_checked[:-1]) + f', and {self.not_checked[-1]}'
        return '\n'.join((
            f'Erasure report for {self.target} (retention epoch {self.epoch}):',
            f'Erased in program storage ({self.total_erased} total): {erased_summary}.',
            f'Not checked (outside program reach): {not_checked}.',
        ))

    def __str__(self):
        return self.format_report()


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
        declared_on_line = []
        all_fields_on_line = []
        for item in items:
            field = _FIELD.fullmatch(item)
            if not field:
                if re.search(r'(?i)\bhistorical\b', item) and re.search(r'(?i)\bforgettable\b', item):
                    raise EnglishError('Historical fields cannot be forgettable; their stored history could retain erased data.')
                continue
            article_word, private, hist_before, forgettable, hist_after, name, type_name = field.groups()
            if forgettable and (hist_before or hist_after):
                raise EnglishError('Historical fields cannot be forgettable; their stored history could retain erased data.')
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
        article_word, private, hist_before, forgettable, hist_after, name, type_name = field.groups()
        entry = fields.get((_KEY(kind), _KEY(name)))
        if entry is not None and entry['auto_optional']:
            type_name = type_name + ', if any'
        historical_word = 'historical ' if (hist_before or hist_after) else ''
        cleaned_items.append(
            f'{article_word + " " if article_word else ""}{"private " if private else ""}{historical_word}{name} ({type_name})'
        )

    if len(cleaned_items) <= 1:
        body = ''.join(cleaned_items)
    else:
        body = ', '.join(cleaned_items[:-1]) + ', and ' + cleaned_items[-1]
    prefix = re.match(r'^\s*(An? [a-z][a-z0-9 ]*? (?:has|also has))\s+', line, re.I)
    if prefix is None:
        return line
    return f'{prefix[1]} {body}.'


def with_the_promise(lowered, fields):
    """The lowered text with "forgettable" back in each declaration, for a program written out from it."""
    def promised(line):
        match = _KIND.fullmatch(line)
        if not match:
            return line
        body = match[2]
        for item in _split(body):
            field = _FIELD.fullmatch(item)
            if field and not field[4] and (_KEY(match[1]), _KEY(field[6])) in fields:
                named = f"{'private ' if field[2] else ''}{field[6]}"
                kept = item.replace(named, f"{'private ' if field[2] else ''}forgettable {field[6]}", 1)
                body = body.replace(item, re.sub(r'(?i)^an ', 'a ', kept), 1)
        return line[:match.start(2)] + body + '.'

    return '\n'.join(promised(line) for line in lowered.split('\n')) if fields else lowered


def without_header(compiler, source):
    """Forgettable and expiring properties mean the same in a file without "Use structured English."."""
    compiler.retention_sources.append(source)
    seen = '\n'.join(compiler.retention_sources)
    if not re.search(r'(?i)\bforgettable\b|\bexpiring after\b', seen) or not declarations(seen):
        return None
    from ._source_map import SourceMap
    from ._structured import FrontEnd, _align_source_map

    if compiler.structured is None:
        compiler.structured = FrontEnd(compiler)
    compiler.structured.forgettable_fields.update(forgettable_fields(seen))
    compiler.structured.expiring_fields.update(expiring_fields(seen))
    if compiler.structured.expiring_fields:
        compiler.timed = True
    lowered = lower(source, seen)
    if lowered == source:
        return None
    return _align_source_map(source, lowered, SourceMap.identity(source))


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


def _field_key(thing, field):
    return (getattr(thing, 'serial', None), _KEY(getattr(thing, 'kind', '')), _KEY(field))


def _things_by_serial(world):
    by_serial = {}
    for things in world.things.values():
        for item in things:
            by_serial[getattr(item, 'serial', None)] = item
    for item in world.named.values():
        by_serial[getattr(item, 'serial', None)] = item
    return by_serial


def _cancel_expiry(world, key):
    getattr(world, '_retention_expiry_deadlines', {}).pop(key, None)
    getattr(world, '_retention_expiry_tokens', {}).pop(key, None)
    task = getattr(world, '_retention_expiry_tasks', {}).pop(key, None)
    strands = getattr(world, 'strands', None)
    if task is not None and strands is not None and task is not strands.current and not task.done:
        strands.abandon(task)


def _origins(world):
    """For each copied field, every field its value has passed through."""
    origins = getattr(world, '_retention_origins', None)
    if origins is None:
        origins = world._retention_origins = {}
    return origins


def clear_derivation(world, thing, field):
    """A new value of its own replaces a copied one, so what the copy came from no longer matters."""
    key = _field_key(thing, field)
    if _origins(world).pop(key, None) is not None and key[1:] not in getattr(world, '_forgettable_expirations', {}):
        _cancel_expiry(world, key)


def record_copy(world, source_thing, source_field, target_thing, target_field):
    source = _field_key(source_thing, source_field)
    target = _field_key(target_thing, target_field)
    if source == target:
        return
    origins = _origins(world)
    origins[target] = (frozenset({source}) | origins.get(source, frozenset())) - {target}
    deadlines = getattr(world, '_retention_expiry_deadlines', {})
    deadline = deadlines.get(source)
    if deadline is not None and (target not in deadlines or deadline < deadlines[target]):
        _schedule_expiration_at(world, target_thing, target_field, deadline)


def _copies_of(world, key):
    return tuple(sorted(copy for copy, origins in _origins(world).items() if key in origins and copy != key))


def _remembering_rules(world, field):
    return {id(rule) for rules in world.rules.values() for rule in rules if getattr(rule, 'prop', None) == field}


def _sweep_stores(world, cleared_things):
    counts = {'cache': 0, 'history': 0, 'provenance': 0}
    thing_ids = {id(item) for item, _ in cleared_things}

    unique_index = getattr(world, 'unique_index', None)
    if isinstance(unique_index, dict):
        for target_thing, target_field in cleared_things:
            for ukey, umap in list(unique_index.items()):
                if isinstance(ukey, tuple) and len(ukey) == 2 and _KEY(ukey[1]) == target_field and isinstance(umap, dict):
                    for vkey, owner in list(umap.items()):
                        if owner is target_thing:
                            umap.pop(vkey, None)
                            counts['cache'] += 1

    for target_thing, target_field in cleared_things:
        for rule in _remembering_rules(world, target_field):
            if world.past.pop((rule, target_thing.serial), None) is not None:
                counts['history'] += 1

    gprov = getattr(getattr(world, 'globals', None), 'provenance', None)
    if isinstance(gprov, dict):
        for slot, frame in list(gprov.items()):
            args = getattr(frame, 'args', None)
            entry_states = getattr(frame, 'entry_states', None)
            matches_args = isinstance(args, dict) and any(id(val) in thing_ids for val in args.values())
            matches_states = isinstance(entry_states, dict) and any(tid in thing_ids for tid in entry_states)
            if matches_args or matches_states:
                gprov.pop(slot, None)
                counts['provenance'] += 1

    return counts


def mark_forgotten(world, thing, field):
    key = _field_key(thing, field)
    all_keys = (key, *_copies_of(world, key))
    for entry_key in all_keys:
        _origins(world).pop(entry_key, None)

    tombstones = getattr(world, '_retention_tombstones', None)
    if tombstones is None:
        tombstones = world._retention_tombstones = set()
    by_serial = _things_by_serial(world)
    by_serial[getattr(thing, 'serial', None)] = thing

    field_count = 0
    cleared_things = []
    for entry_key in all_keys:
        _cancel_expiry(world, entry_key)
        newly_forgotten = entry_key not in tombstones
        if newly_forgotten:
            tombstones.add(entry_key)
            world._retention_epoch = getattr(world, '_retention_epoch', 0) + 1
        target_thing = thing if entry_key == key else by_serial.get(entry_key[0])
        target_field = entry_key[2]
        if target_thing is None:
            continue
        cleared_things.append((target_thing, target_field))
        if entry_key == key:
            if newly_forgotten:
                field_count += 1
            if target_field in target_thing.fields:
                target_thing.fields[target_field] = None
        else:
            old_val = target_thing.fields.get(target_field)
            if old_val is not None:
                target_thing.fields[target_field] = None
                field_count += 1
                if world.indexes:
                    world.changed_field(target_thing, target_field, old_val)
            elif newly_forgotten and target_field in target_thing.fields:
                target_thing.fields[target_field] = None

    from ._undo_syntax import forget_steps
    forget_steps(world)
    store_counts = _sweep_stores(world, cleared_things)
    counts = {'field': field_count, **store_counts}
    ordered_counts = tuple((kind, counts[kind]) for kind in _REPORT_KINDS if counts[kind] > 0)
    report = ErasureReport(
        target=f"{_KEY(getattr(thing, 'kind', ''))}'s {_KEY(field)}",
        epoch=epoch(world),
        erased_counts=ordered_counts,
        total_erased=sum(count for _, count in ordered_counts),
        not_checked=_NOT_CHECKED,
    )
    reports = getattr(world, '_retention_reports', None)
    if reports is None:
        reports = world._retention_reports = {}
    reports[key] = report
    world._last_erasure_report = report
    return getattr(world, '_retention_epoch', 0)


def erasure_report(world, thing=None, field=None):
    if thing is None and field is None:
        return getattr(world, '_last_erasure_report', None)
    if thing is None or field is None:
        raise ValueError('Provide both thing and field, or neither for the latest report.')
    return getattr(world, '_retention_reports', {}).get(_field_key(thing, field))


def erasure_report_text(world, thing=None, field=None):
    report = erasure_report(world, thing, field)
    if report is None:
        if thing is not None and field is not None:
            raise EnglishError(
                f"No erasure report exists for {_KEY(getattr(thing, 'kind', ''))}'s {_KEY(field)}.",
                stage='run',
                recoverable=True,
            )
        raise EnglishError('No erasure report exists yet.', stage='run', recoverable=True)
    return report.format_report()


def read_erasure_report_expr(c, s):
    from .compiler import Expr
    from .runtime import alive

    if s.at_words('the', 'last', 'erasure', 'report'):
        for _ in range(4):
            s.next()
        return Expr('text', lambda env: erasure_report_text(env.world))
    if s.at_words('the', 'erasure', 'report', 'for'):
        for _ in range(4):
            s.next()
        owner_expr = c.expr(s)
        if not (isinstance(owner_expr.target, tuple) and owner_expr.target[:1] == ('field',)):
            s.fail_span('Write "the erasure report for <owner>\'s <field>".', owner_expr.span, teach='sentence_form')
        _, owner_target, fname, _ = owner_expr.target
        c.need(s, owner_target)
        owner_fn = owner_target.fn
        return Expr('text', lambda env: erasure_report_text(env.world, alive(owner_fn(env)), fname))
    return None


def is_forgotten(world, thing, field):
    return _field_key(thing, field) in getattr(world, '_retention_tombstones', ())


def _said(by_serial, key):
    thing = by_serial.get(key[0])
    return None if thing is None else [thing.kind, thing.name, key[2]]


def to_keep(world):
    """What was forgotten and which values are copies, by the things' names, for a file read by a later run."""
    by_serial = _things_by_serial(world)

    def names(keys):
        return sorted(said for said in (_said(by_serial, key) for key in keys) if said is not None)

    return {'forgotten': names(getattr(world, '_retention_tombstones', ())),
            'copies': sorted([_said(by_serial, copy), names(sources)] for copy, sources in _origins(world).items()
                             if _said(by_serial, copy) is not None)}


def take_up(world, kept):
    """The other half of `to_keep`: what was forgotten stays so, and each copy is known by where it came from."""
    by_name = {(thing.kind, thing.name): thing for things in world.things.values() for thing in things}

    def key(said):
        kind, name, field = said
        thing = by_name.get((kind, name))
        return None if thing is None else _field_key(thing, field)

    forgotten = {key(said) for said in kept['forgotten']} - {None}
    world._retention_tombstones = getattr(world, '_retention_tombstones', set()) | forgotten
    world._retention_epoch = max(getattr(world, '_retention_epoch', 0), len(world._retention_tombstones))
    world._retention_origins = {key(copy): frozenset({key(source) for source in sources} - {None})
                                for copy, sources in kept['copies'] if key(copy) is not None}
    redact_forgotten(world)


def redact_forgotten(world):
    tombstones = getattr(world, '_retention_tombstones', ())
    if not tombstones:
        return
    by_serial = _things_by_serial(world)
    cleared_things = []
    for serial, kind, field in tombstones:
        thing = by_serial.get(serial)
        if thing is not None and _KEY(getattr(thing, 'kind', '')) == kind and field in thing.fields:
            thing.fields[field] = None
            cleared_things.append((thing, field))
    if cleared_things:
        _sweep_stores(world, cleared_things)


def assert_writable(world, thing, field, value):
    if is_forgotten(world, thing, field) and value is not None:
        raise EnglishError(f'{thing.kind}\'s {field} was forgotten and cannot be restored.', stage='run')


def _schedule_expiration_at(world, thing, field, deadline):
    if world.strands is None:
        raise EnglishError('Automatic field expiration needs the program clock.', stage='run')
    key = _field_key(thing, field)
    tokens = getattr(world, '_retention_expiry_tokens', None)
    if tokens is None:
        tokens = world._retention_expiry_tokens = {}
    deadlines = getattr(world, '_retention_expiry_deadlines', None)
    if deadlines is None:
        deadlines = world._retention_expiry_deadlines = {}
    tasks = getattr(world, '_retention_expiry_tasks', None)
    if tasks is None:
        tasks = world._retention_expiry_tasks = {}
    previous = tasks.pop(key, None)
    if previous is not None and previous is not world.strands.current and not previous.done:
        world.strands.abandon(previous)
    token = object()
    tokens[key] = token
    deadlines[key] = deadline
    tasks[key] = _schedule_expiration_callback(world, thing, field, key, token, deadline)


def schedule_expiration(world, thing, field):
    ttl = getattr(world, '_forgettable_expirations', {}).get(
        (_KEY(getattr(thing, 'kind', '')), _KEY(field))
    )
    if ttl is None:
        return
    if world.strands is None:
        raise EnglishError('Automatic field expiration needs the program clock.', stage='run')
    _schedule_expiration_at(world, thing, field, world.strands.now() + Fraction(ttl))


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
            dict(getattr(world, '_retention_expiry_tasks', {})),
            dict(_origins(world)))


def restore_expiry_state(world, state):
    deadlines, tokens, tasks, origins = state
    world._retention_origins = dict(origins)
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
    for key, deadline in list(deadlines.items()):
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
