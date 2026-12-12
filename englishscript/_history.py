from __future__ import annotations

import re
from datetime import datetime, timezone

from .lexer import EnglishError, _strip_comment


_DECLARATION = re.compile(
    r'^\s*An? ([a-z][a-z0-9 ]*?) event is called ([a-z][a-z0-9 ]*?) with (.+)\.\s*$',
    re.I,
)
_ROLE = re.compile(r'(?:(?:a|an|some)\s+)?(?:(private)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)', re.I)
_RECORD = re.compile(
    r'^Record an? ([a-z][a-z0-9 ]*?) with (.+)\.$', re.I
)
_COMPLETE = re.compile(r'^The ([a-z][a-z0-9 ]*?) history is complete\.$', re.I)
_HISTORY_CLAIM = re.compile(r'^The ([a-z][a-z0-9 ]*?) history is ([a-z][a-z0-9 ]*)\.$', re.I)
_EVENT_TIME = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.(\d+))?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$')
_MAX_SEQUENCE = 10**20 - 1


def _key(value):
    return ' '.join(value.casefold().split())


def _split_roles(text):
    chunks = re.split(r',\s*(?:and\s+)?|\s+and\s+', text)
    roles = []
    for chunk in chunks:
        match = _ROLE.fullmatch(chunk.strip())
        if not match:
            raise EnglishError(f'Expected a typed role in the event declaration: {chunk.strip()}.')
        roles.append((_key(match[2]), 'private ' if match[1] else '', _key(match[3])))
    names = [role[0] for role in roles]
    if len(names) < 1 or len(names) != len(set(names)):
        raise EnglishError('An event needs one or more uniquely named participant roles.')
    return roles


def _quoted(text, what):
    match = re.fullmatch(r'"((?:[^"\r\n]|"")*)"', text.strip())
    if not match:
        raise EnglishError(f'The {what} must be a quoted text identity.')
    value = match[1].replace('""', '"')
    if not value or any(ord(c) < 32 or c in '{}\u0085\u2028\u2029' for c in value):
        raise EnglishError(f'The {what} must be non-empty single-line text without braces.')
    return value


def _role_value(source, role, kind):
    if kind == 'text':
        return _literal(_quoted(source, role))
    value = source.strip()
    if not value or any(char in value for char in '\r\n{}\u0085\u2028\u2029'):
        raise EnglishError(f'The {role} must be one typed EnglishScript value.')
    return value


def _split_values(text):
    parts, start, quoted, index = [], 0, False, 0
    while index < len(text):
        char = text[index]
        if char == '"':
            if quoted and index + 1 < len(text) and text[index + 1] == '"':
                index += 2
                continue
            quoted = not quoted
        elif not quoted and char == ',':
            parts.append(text[start:index].strip())
            index += 1
            while index < len(text) and text[index].isspace():
                index += 1
            if text[index:index + 4].casefold() == 'and ':
                index += 4
            start = index
        elif not quoted and text[index:index + 5].casefold() == ' and ':
            parts.append(text[start:index].strip())
            index += 5
            start = index
            continue
        index += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _fields(text, expected):
    values = {}
    for chunk in _split_values(text):
        match = next((name for name in sorted(expected, key=len, reverse=True)
                      if chunk.casefold().startswith(name + ' ')), None)
        if not match:
            raise EnglishError(f'Expected a named event value: {chunk.strip()}.')
        name = match
        if name in values:
            raise EnglishError(f'The event repeats the "{name}" value.')
        values[name] = chunk[len(name):].strip()
    return values


def _literal(value):
    return '"' + value.replace('"', '""') + '"'


def _identity_query(event, role_values):
    if not role_values:
        return f'({event} history)'
    clauses = [f'event\'s {role} is {value}' for role, value in role_values]
    return f'({event} history where each event\'s {role_values[0][0]} is {role_values[0][1]}' + ''.join(f' and {clause}' for clause in clauses[1:]) + ')'


def _query_roles(text, roles):
    values = {}
    text = text or ''
    if not text.strip():
        return []
    for chunk in _split_values(text):
        match = re.fullmatch(r'([a-z][a-z0-9 ]*?)\s+(.+)', chunk, re.I)
        if not match:
            raise EnglishError(f'Expected a value for each event role: {chunk}.')
        role = _key(match[1])
        definition = next((entry for entry in roles if entry[0] == role), None)
        if role in values or definition is None:
            raise EnglishError(f'Unknown or repeated event role "{role}".')
        values[role] = _role_value(match[2], role, definition[2])
    return [(name, values[name]) for name, _, _ in roles if name in values]


def _word_number(number):
    words = ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine',
             'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen',
             'seventeen', 'eighteen', 'nineteen', 'twenty')
    if number < len(words):
        return words[number]
    return f'many {_word_number(number - len(words))}'


def _parse_declaration(declarations):
    found = []
    for line in declarations.splitlines():
        match = _DECLARATION.fullmatch(line)
        if match:
            found.append((_key(match[1]), _key(match[2]), _split_roles(match[3])))
    if len(found) != 1:
        raise EnglishError('History expansion needs exactly one event declaration: “An <event> event is called <verb> with <role> (<type>).”.')
    return found[0]


def _time_and_sequence(values):
    try:
        raw_time = _quoted(values['event time'], 'event time')
    except KeyError as error:
        raise EnglishError('An event needs an ISO 8601 event time with a timezone.') from error
    match = _EVENT_TIME.fullmatch(raw_time)
    if match is None:
        raise EnglishError('An event time must use YYYY-MM-DDTHH:MM:SS, an optional fraction of at most six digits, and Z or ±HH:MM.')
    fraction = match[1]
    if fraction is not None and len(fraction) > 6:
        raise EnglishError('Event time precision is limited to six fractional digits; no precision may be discarded.')
    if match[2] == '-00:00':
        raise EnglishError('An event time cannot use -00:00 because that offset means the timezone is unknown.')
    try:
        timestamp = datetime.fromisoformat(raw_time[:-1] + '+00:00' if raw_time.endswith('Z') else raw_time)
        if timestamp.tzinfo is None or timestamp.utcoffset() is None:
            raise EnglishError('An event time needs an explicit timezone.')
        timestamp = timestamp.astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise EnglishError('The event time is outside the supported calendar range.') from error
    try:
        raw_sequence = values['sequence']
    except KeyError as error:
        raise EnglishError('An event needs a whole-number sequence.') from error
    if len(raw_sequence) > 20:
        raise EnglishError(f'An event sequence cannot exceed {_MAX_SEQUENCE}; its order key has room for twenty digits.')
    try:
        sequence = int(raw_sequence)
    except ValueError as error:
        raise EnglishError('An event needs a whole-number sequence.') from error
    if sequence < 0 or str(sequence) != raw_sequence:
        raise EnglishError('An event sequence must be a canonical non-negative whole number.')
    if sequence > _MAX_SEQUENCE:
        raise EnglishError(f'An event sequence cannot exceed {_MAX_SEQUENCE}; its order key has room for twenty digits.')
    canonical_time = timestamp.isoformat(timespec='microseconds').replace('+00:00', 'Z')
    order = canonical_time + f'#{sequence:020d}'
    return timestamp, sequence, order


def _fill_ins(text):
    found = []
    index = 0
    while index < len(text):
        if text[index] != "{":
            index += 1
            continue
        if text[index:index + 2] == "{{":
            index += 2
            continue
        start = index + 1
        depth = 1
        quoted = False
        index += 1
        while index < len(text) and depth:
            char = text[index]
            if char == '"':
                if quoted and text[index:index + 2] == '""':
                    index += 2
                    continue
                quoted = not quoted
            elif not quoted and text[index:index + 2] == "{{":
                index += 2
                continue
            elif not quoted and char == "{":
                depth += 1
            elif not quoted and char == "}":
                depth -= 1
                if depth == 0:
                    found.append(text[start:index])
                    index += 1
                    break
            index += 1
    return found


def _author_words(line):
    text = _strip_comment(line)
    words = []
    index = 0
    while index < len(text):
        if text[index] != '"':
            words.append(text[index])
            index += 1
            continue
        index += 1
        body = []
        while index < len(text):
            if text[index:index + 2] == '""':
                body.append('"')
                index += 2
                continue
            if text[index] == '"':
                index += 1
                break
            body.append(text[index])
            index += 1
        words.append(" ")
        words.extend(_fill_ins(''.join(body)))
        words.append(" ")
    return ''.join(words)


def _reject_history_slot_access(source, event, history_name, type_name):
    names = (
        re.compile(rf"\b{re.escape(event)}\s+history\b", re.I),
        re.compile(rf"\b{re.escape(type_name)}\b", re.I),
        re.compile(r"\boccurrence[0-9]+\b", re.I),
    )
    number_words = r"(?:many\s+)*(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)"
    names += (re.compile(rf"\bmatching occurrences\s+{number_words}\b", re.I),
              re.compile(rf"\blatest\s+{number_words}\b", re.I))
    for line in source.splitlines():
        if _COMPLETE.fullmatch(line.strip()) and not line[:1].isspace():
            continue
        words = _author_words(line)
        if any(pattern.search(words) for pattern in names):
            raise EnglishError(f'The generated history ledger and occurrence values are not source-level names; use the event history questions instead.', teach='privacy')


def expand(source, declarations, history_names=None):
    event, _, roles = _parse_declaration(declarations)
    expected = {role for role, _, _ in roles} | {'identity', 'event time', 'sequence'}
    type_name = f'{event} occurrence'
    history_name = f'{event} history'
    _reject_history_slot_access(source, event, history_name, type_name)
    fields = [f'an identity (text)', f'an event time (text)', f'an event date (date)', f'a sequence (number)', f'an order key (text)']
    fields.extend(f'a {privacy}{role} ({kind})' for role, privacy, kind in roles)
    preamble = [f'A {type_name} is a record with ' + ', '.join(fields) + '.',
                f'Let {history_name} be an empty list of {type_name}s.']
    lines = source.splitlines()
    start = next((index for index, line in enumerate(lines)
                  if _RECORD.fullmatch(line.strip()) or _COMPLETE.fullmatch(line.strip())
                  or re.match(rf'^(?:If {re.escape(event)} ever occurred|Say whether {re.escape(event)} ever occurred|Say how many {re.escape(event)} occurrences match|Say when {re.escape(event)} last occurred|Let the last {re.escape(event)} date with)\b', line.strip(), re.I)), 0)
    if start < len(lines) and lines[start][:1].isspace():
        current_indent = len(lines[start]) - len(lines[start].lstrip())
        for index in range(start - 1, -1, -1):
            candidate = lines[index]
            if not candidate.strip() or not candidate.rstrip().endswith(':'):
                continue
            indent = len(candidate) - len(candidate.lstrip())
            if indent < current_indent:
                start = index
                current_indent = indent
                if indent == 0:
                    break
    output = []
    query_number = 0
    coverage_lines = []
    for line in lines:
        stripped = line.strip()
        coverage = _COMPLETE.fullmatch(stripped)
        if coverage:
            if line[:1].isspace():
                raise EnglishError('History completeness is top-level metadata and cannot be conditional.')
            if _key(coverage[1]) != event:
                raise EnglishError(f'Only the {event} history is declared here.')
            coverage_lines.append(line)
        else:
            claim = _HISTORY_CLAIM.fullmatch(stripped)
            if claim and _key(claim[1]) == event:
                raise EnglishError(f'Write “The {event} history is complete.” exactly to declare full coverage.')
    if len(coverage_lines) > 1:
        raise EnglishError(f'The {event} history completeness declaration must appear once.')
    complete = bool(coverage_lines)
    for line_number, line in enumerate(lines):
        if line_number == start:
            output.extend(preamble)
        stripped = line.strip()
        if not stripped:
            output.append(line)
            continue
        if _DECLARATION.fullmatch(stripped):
            continue
        completeness = _COMPLETE.fullmatch(stripped)
        if completeness:
            continue
        record = _RECORD.fullmatch(stripped)
        if record:
            if _key(record[1]) != event:
                raise EnglishError(f'This history records {event} events, not {record[1]}.')
            values = _fields(record[2], expected)
            if set(values) != expected:
                raise EnglishError(f'An event needs exactly these values: {", ".join(sorted(expected))}.')
            identity = _quoted(values['identity'], 'event identity')
            timestamp, sequence, order = _time_and_sequence(values)
            role_values = [(role, _role_value(values[role], role, kind)) for role, _, kind in roles]
            event_time = timestamp.isoformat(timespec='microseconds').replace('+00:00', 'Z')
            event_date = f'the date {_literal(timestamp.date().isoformat())}'
            init = [('identity', _literal(identity)), ('event time', _literal(event_time)), ('event date', event_date), ('sequence', str(sequence)), ('order key', _literal(order))]
            init.extend(role_values)
            init_text = ' and '.join(f"whose {name} is {value}" for name, value in init)
            variable = f'occurrence{len(output)}'
            alias = f'prior{len(output)}'
            matches = f'({history_name} where each {alias}\'s identity is {_literal(identity)})'
            indent = line[:len(line) - len(line.lstrip())]
            output.extend([
                indent + f'If the number of items in ({history_name} where each simultaneous\'s order key is {_literal(order)} and simultaneous\'s identity is not {_literal(identity)}) is more than 0:',
                indent + '  Fail because "Two events cannot share the same time and sequence.".',
                indent + f'If the number of items in {matches} is 0:',
                indent + f'  Let {variable} be a {type_name} {init_text}.',
                indent + f'  Add {variable} to {history_name}.',
                indent + 'Otherwise:',
            ])
            checks = [('identity', _literal(identity)), ('event time', _literal(event_time)),
                      ('event date', event_date), ('sequence', str(sequence)), ('order key', _literal(order))]
            checks.extend(role_values)
            changed = ' or '.join(
                f'the {field} of the first of {matches} is not {value}' for field, value in checks
            )
            output.extend([
                indent + f'  If {changed}:',
                indent + '    Fail because "An occurrence identity was reused for different event data.".',
            ])
            continue
        query_forms = (
            ('if', rf'If {re.escape(event)} ever occurred(?: with (.*))?:'),
            ('whether', rf'Say whether {re.escape(event)} ever occurred(?: with (.*))?\.'),
            ('count', rf'Say how many {re.escape(event)} occurrences match(?: (.*))?\.'),
            ('last', rf'Say when {re.escape(event)} last occurred(?: with (.*))?\.'),
        )
        query_kind, query_values = None, None
        for kind, pattern in query_forms:
            query = re.fullmatch(pattern, stripped, re.I)
            if query:
                query_kind, query_values = kind, query[1]
                break
        binding = re.fullmatch(rf'Let the last {re.escape(event)} date(?: with (.*))? be ([a-z][a-z0-9 ]*)\.', stripped, re.I)
        if binding:
            if not complete:
                raise EnglishError('An incomplete history cannot prove the last event date; declare the history complete or keep the result unknown.')
            query_kind, query_values = 'bind_date', binding[1] or ''
            result_name = _key(binding[2])
        else:
            result_name = None
        if query_kind:
            role_values = _query_roles(query_values, roles)
            if any(private for _, private, _ in roles):
                raise EnglishError('A history query cannot reveal whether restricted events exist, even when it omits the private role.', teach='privacy')
            matches = _identity_query(event, role_values)
            indent = line[:len(line) - len(line.lstrip())]
            count = f'the number of items in {matches}'
            if query_kind == 'if':
                if not complete:
                    raise EnglishError('An incomplete history cannot prove an “ever” condition; query whether the answer is yes or unknown.')
                output.append(indent + f'If {count} is more than 0:')
            elif query_kind == 'whether':
                output.extend([
                    indent + f'If {count} is more than 0:',
                    indent + '  Say "yes".',
                    indent + 'Otherwise:',
                    indent + f'  Say "{"no" if complete else "unknown"}".',
                ])
            elif query_kind == 'count':
                output.extend([
                    indent + f'If "{complete}" is "True":',
                    indent + f'  Say {count}.',
                    indent + 'Otherwise:',
                    indent + '  Say "unknown".',
                ])
            elif query_kind == 'bind_date':
                ordinal = _word_number(query_number)
                query_number += 1
                matching = f'matching occurrences {ordinal}'
                output.extend([
                    indent + f'Let {matching} be {matches}.',
                    indent + f'Let {result_name} be the event date of the last of ({matching} in order of order key).',
                ])
            else:
                if complete:
                    ordinal = _word_number(query_number)
                    query_number += 1
                    matching = f'matching occurrences {ordinal}'
                    latest = f'latest {ordinal}'
                    output.extend([
                        indent + f'Let {matching} be {matches}.',
                        indent + f'Let {latest} be the event date of the last of ({matching} in order of order key).',
                        indent + f'If {latest} is nothing:',
                        indent + '  Say "no recorded event".',
                        indent + 'Otherwise:',
                        indent + f'  Say {latest}.',
                    ])
                else:
                    output.append(indent + 'Say "unknown".')
            continue
        output.append(line)
    if history_names is not None:
        history_names.append(history_name)
    return '\n'.join(output) + ('\n' if source.endswith('\n') else '')


def resolved_slots(compiler):
    structured = compiler.structured
    if structured is None:
        return frozenset()
    slots = set()
    for unit, name in structured.history_bindings:
        matches = [binding.slot for binding in compiler.globals.names.values()
                   if binding.unit is unit and binding.name == name]
        if len(matches) != 1:
            raise EnglishError(f'The generated history "{name}" has no unique global binding.', teach='privacy')
        slots.add(matches[0])
    return frozenset(slots)
