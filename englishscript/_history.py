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
_EVENT = re.compile(r"(?mi)^An? [\w ]+ event is called [\w ]+ with ")
_FORM = re.compile(
    r"(?i)(?:Record an? .+ with |The .+ history is complete\."
    r"|If .+ ever occurred with |Say whether .+ ever occurred with "
    r"|Say how many .+ occurrences match |Say when .+ last occurred with "
    r"|Let the last .+ date with .+ be )"
)


def uses_history(declarations, sentences):
    """Does a file that declares an event say anything about its history?"""
    return bool(_EVENT.search(declarations)) and any(_FORM.match(sentence.strip()) for sentence in sentences)


_EVENT_TIME = re.compile(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.(\d+))?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$')
_MAX_SEQUENCE = 10**20 - 1
_RECORDED = ('identity', 'event time', 'event date', 'sequence', 'order key')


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
    taken = next((name for name in names if name in _RECORDED), None)
    if taken:
        raise EnglishError(f'Every event is recorded with its own {taken}, so a role needs another name.')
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
        definition = next((entry for entry in sorted(roles, key=lambda entry: -len(entry[0]))
                           if chunk.casefold().startswith(entry[0] + ' ')), None)
        role = definition[0] if definition else _key(match[1])
        if role in values or definition is None:
            raise EnglishError(f'Unknown or repeated event role "{role}".')
        values[role] = _role_value(chunk[len(role):], role, definition[2])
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


_STARTS = (r'^(?:If {event} ever occurred|Say whether {event} ever occurred|Say how many {event} occurrences match'
           r'|Say when {event} last occurred|Let the last {event} date with)\b')


class Ledger:
    """One file's reading of an event's history: what each of its sentences stands for."""

    def __init__(self, declarations, sentences):
        self.event, _, self.roles = _parse_declaration(declarations)
        self.expected = {role for role, _, _ in self.roles} | {'identity', 'event time', 'sequence'}
        self.type_name = f'{self.event} occurrence'
        self.name = f'{self.event} history'
        fields = ['an identity (text)', 'an event time (text)', 'an event date (date)', 'a sequence (number)',
                  'an order key (text)']
        fields.extend(f'a {privacy}{role} ({kind})' for role, privacy, kind in self.roles)
        self.preamble = [f'A {self.type_name} is a record with ' + ', '.join(fields) + '.',
                         f'Let {self.name} be an empty list of {self.type_name}s.']
        coverage = 0
        for sentence in sentences:
            found = _COMPLETE.fullmatch(sentence.strip())
            if found:
                if sentence[:1].isspace():
                    raise EnglishError("This says something about the whole history, so it isn't written under "
                                       "another sentence.", hint="Start it at the left edge.")
                if _key(found[1]) != self.event:
                    raise EnglishError(f"There is no {_key(found[1])} history here, only a {self.event} history.",
                                       hint=f"Write: The {self.event} history is complete.")
                coverage += 1
            else:
                claim = _HISTORY_CLAIM.fullmatch(sentence.strip())
                if claim and _key(claim[1]) == self.event:
                    raise EnglishError(f"I don't know this sentence about the {self.event} history.",
                                       hint=f"If no {self.event} is missing, write: The {self.event} history is complete.")
        if coverage > 1:
            raise EnglishError(f'"The {self.event} history is complete." is written twice.', hint="Keep one of the two.")
        self.complete = bool(coverage)
        self.records = self.queries = 0

    def starts(self, sentence):
        """Is this a sentence that needs the history to have been made?"""
        stripped = sentence.strip()
        return bool(_RECORD.fullmatch(stripped) or _COMPLETE.fullmatch(stripped)
                    or re.match(_STARTS.format(event=re.escape(self.event)), stripped, re.I))

    def check(self, sentence):
        """Refuse a sentence that names the ledger or its values."""
        if not (_COMPLETE.fullmatch(sentence.strip()) and not sentence[:1].isspace()):
            _reject_history_slot_access(sentence, self.event, self.name, self.type_name)

    def sentences(self, stripped):
        """The sentences `stripped` stands for, [] for one that only declares, or None."""
        event, roles, expected = self.event, self.roles, self.expected
        type_name, history_name, complete = self.type_name, self.name, self.complete
        if _DECLARATION.fullmatch(stripped) or _COMPLETE.fullmatch(stripped):
            return []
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
            self.records += 1
            variable = f'occurrence{self.records}'
            alias = f'prior{self.records}'
            matches = f'({history_name} where each {alias}\'s identity is {_literal(identity)})'
            made = [
                f'If the number of items in ({history_name} where each simultaneous\'s order key is {_literal(order)} and simultaneous\'s identity is not {_literal(identity)}) is more than 0:',
                '  Fail because "Two events cannot share the same time and sequence.".',
                f'If the number of items in {matches} is 0:',
                f'  Let {variable} be a {type_name} {init_text}.',
                f'  Add {variable} to {history_name}.',
                'Otherwise:',
            ]
            checks = [('identity', _literal(identity)), ('event time', _literal(event_time)),
                      ('event date', event_date), ('sequence', str(sequence)), ('order key', _literal(order))]
            checks.extend(role_values)
            changed = ' or '.join(
                f'(the first of {matches})\'s {field} is not {value}' for field, value in checks
            )
            return [
                *made,
                f'  If {changed}:',
                '    Fail because "An occurrence identity was reused for different event data.".',
            ]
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
            count = f'the number of items in {matches}'
            if query_kind == 'if':
                if not complete:
                    raise EnglishError('An incomplete history cannot prove an “ever” condition; query whether the answer is yes or unknown.')
                return [f'If {count} is more than 0:']
            if query_kind == 'whether':
                return [f'If {count} is more than 0:', '  Say "yes".', 'Otherwise:',
                        f'  Say "{"no" if complete else "unknown"}".']
            if query_kind == 'count':
                return [f'If "{complete}" is "True":', f'  Say {count}.', 'Otherwise:', '  Say "unknown".']
            if query_kind == 'last' and not complete:
                return ['Say "unknown".']
            ordinal = _word_number(self.queries)
            self.queries += 1
            matching = f'matching occurrences {ordinal}'
            if query_kind == 'bind_date':
                return [f'Let {matching} be {matches}.',
                        f'Let {result_name} be (the last of ({matching} in order of order key))\'s event date.']
            latest = f'latest {ordinal}'
            return [f'Let {matching} be {matches}.',
                    f'Let {latest} be (the last of ({matching} in order of order key))\'s event date.',
                    f'If {latest} is nothing:', '  Say "no recorded event".', 'Otherwise:', f'  Say {latest}.']
        return None


def expand(source, declarations, history_names=None):
    """`source` with its history sentences written out, the ledger ahead of the first block that uses it."""
    lines = source.splitlines()
    ledger = Ledger(declarations, lines)
    for line in lines:
        ledger.check(line)
    output, made = [], False
    for index, line in enumerate(lines):
        if not made and line.strip() and not line[:1].isspace():
            block = [line]
            for later in lines[index + 1:]:
                if later.strip() and not later[:1].isspace():
                    break
                block.append(later)
            if any(ledger.starts(each) for each in block):
                output.extend(ledger.preamble)
                made = True
        texts = ledger.sentences(line.strip()) if line.strip() else None
        indent = line[:len(line) - len(line.lstrip())]
        output.extend([line] if texts is None else [indent + text for text in texts])
    if history_names is not None:
        history_names.append(ledger.name)
    return '\n'.join(output) + ('\n' if source.endswith('\n') else '')


def resolved_slots(compiler):
    slots = set()
    for unit, name in compiler.history_bindings:
        matches = [binding.slot for binding in compiler.globals.names.values()
                   if binding.unit is unit and binding.name == name]
        if len(matches) != 1:
            raise EnglishError(f'The generated history "{name}" has no unique global binding.', teach='privacy')
        slots.add(matches[0])
    return frozenset(slots)
