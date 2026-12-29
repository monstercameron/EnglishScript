from __future__ import annotations

import re
from datetime import date

from .lexer import EnglishError


_KIND = re.compile(r'^\s*An? ([a-z][a-z0-9 ]*?) (?:has|also has) (.+)\.$', re.I)
_FIELD = re.compile(r'(?:(?:a|an|some)\s+)?(?:(private)\s+)?(?:(historical)\s+)?([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)', re.I)
_WHEN = r'((?:the )?date "[^"]+"|[^,"()]+?)'
_SET = re.compile(rf'^Set (.+?)\'s ([a-z][a-z0-9 ]*?) to (.+?), effective on {_WHEN}(?:, recorded on {_WHEN})?(?:, by (.+?))?\.$', re.I)
_CORRECT = re.compile(rf'^Correct (.+?)\'s ([a-z][a-z0-9 ]*?) to (.+?), effective on {_WHEN}(?:, recorded on {_WHEN})?(?:, by (.+?))?\.$', re.I)
_LIMITED = re.compile(r'\s*(?:append.only list|(?:list|queue) of (?:at|distinct)) ', re.I)
_PLAIN_SET = re.compile(r'^(?:Set|Correct) (.+?)\'s ([a-z][a-z0-9 ]*?) to (.+)\.$', re.I)
_DATE = re.compile(r'^(?:the )?date "([^"]+)"$', re.I)
_NON_QUERY_PREFIX = re.compile(
    r'^(?:the answer is|let |set |add |subtract |multiply |divide |fail |if |otherwise|'
    r'return |send |save |record |remember |forget |raise |throw |show |print |say |'
    r'write |put |give |take |move |copy |append |remove |insert |delete |clear |empty |'
    r'ask |tell |call |check |assert |require |expect |ensure |imagine |try|while|for each)\b',
    re.I,
)
_AS_OF = re.compile(rf'^(?:(Say) )?(.+?)\'s ([a-z][a-z0-9 ]*?) as of {_WHEN}(?:, as (?:known|recorded) on {_WHEN})?(?: or else (.+))?\.$', re.I)
_AS_RECORDED = re.compile(rf'^(?:(Say) )?(.+?)\'s ([a-z][a-z0-9 ]*?) as (?:known|recorded) on {_WHEN}(?: or else (.+))?\.$', re.I)
_BIND = re.compile(rf'^Let ([a-z][a-z0-9 ]*) be (.+?)\'s ([a-z][a-z0-9 ]*?) as of {_WHEN}(?:, as (?:known|recorded) on {_WHEN})?(?: or else (.+))?\.$', re.I)
_BIND_RECORDED = re.compile(rf'^Let ([a-z][a-z0-9 ]*) be (.+?)\'s ([a-z][a-z0-9 ]*?) as (?:known|recorded) on {_WHEN}(?: or else (.+))?\.$', re.I)
_ANSWER = re.compile(rf'^The answer is (.+?)\'s ([a-z][a-z0-9 ]*?) as of {_WHEN}(?:, as (?:known|recorded) on {_WHEN})?(?: or else (.+))?\.$', re.I)
_ANSWER_RECORDED = re.compile(rf'^The answer is (.+?)\'s ([a-z][a-z0-9 ]*?) as (?:known|recorded) on {_WHEN}(?: or else (.+))?\.$', re.I)
_SET_QUERY = re.compile(rf'^Set (.+?) to (.+?)\'s ([a-z][a-z0-9 ]*?) as of {_WHEN}(?:, as (?:known|recorded) on {_WHEN})?(?: or else (.+))?\.$', re.I)
_SET_QUERY_RECORDED = re.compile(rf'^Set (.+?) to (.+?)\'s ([a-z][a-z0-9 ]*?) as (?:known|recorded) on {_WHEN}(?: or else (.+))?\.$', re.I)
_RETROACTIVE = re.compile(r'^Whenever an? ([a-z][a-z0-9 ]*?)\'s ([a-z][a-z0-9 ]*?) is retroactively changed:$', re.I)
_MUTATING = re.compile(r'^(?:Add|Subtract|Multiply|Divide|Append|Remove|Insert|Delete|Clear|Empty|Shuffle|Sort|Increase|Decrease)\b', re.I)
_GOES_ON = re.compile(r'^(?:Otherwise|If (?:that fails|none exists|none fits)|Either way|Carry out the possibility|Until decided'
                      r'|Maximize|Minimize|Guided by|Accept when)\b', re.I)
_VERSION = re.compile(r'^EnglishScript\s+[0-9]+\.[0-9]+\.\s*$', re.I)
_IN_BRACKETS = re.compile(
    r'\(([^()"]+?)\'s ([a-z][a-z0-9 ]*?) as (?:of ((?:the )?date "[^"]+"|[^,"()]+?)(?:, as (?=known|recorded)|(?= or else |\))))?'
    r'(?:(?:known|recorded) on ((?:the )?date "[^"]+"|[^,"()]+?))?(?: or else ([^()]+|\([^()]*\)))?\)', re.I)
_RULE = re.compile(r"^(?:once an? .+|an? .+?'s .+? (?:is (?:never|always)|may (?:provably )?never) .+)\.$", re.I)


def _key(text):
    return ' '.join(text.casefold().split())


def _split(text):
    parts, start, quoted, depth, index = [], 0, False, 0, 0
    while index < len(text):
        char = text[index]
        if char == '"':
            if quoted and index + 1 < len(text) and text[index + 1] == '"':
                index += 2
                continue
            quoted = not quoted
        elif not quoted:
            if char == '(':
                depth += 1
            elif char == ')':
                depth -= 1
            elif depth == 0 and char == ',':
                parts.append(text[start:index].strip())
                index += 1
                while index < len(text) and text[index].isspace():
                    index += 1
                if text[index:index + 4].casefold() == 'and ':
                    index += 4
                start = index
            elif depth == 0 and text[index:index + 5].casefold() == ' and ':
                parts.append(text[start:index].strip())
                index += 5
                start = index
                continue
        index += 1
    parts.append(text[start:].strip())
    return [part for part in parts if part]


def _date(value):
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise EnglishError(f'"{value}" is not an ISO date.') from error


def _literal(value):
    return '"' + value.replace('"', '""') + '"'


def _written(term):
    """The day a term names in digits, or None if it is held in a name or worked out."""
    match = _DATE.match(term.strip())
    return _date(match[1]) if match else None


def _day(term):
    written = _written(term)
    if written:
        return f'the date {_literal(written)}'
    return 'today' if _key(term) == 'today' else f'({term.strip()})'


def _without_strings(source):
    output, quoted, index = [], False, 0
    while index < len(source):
        char = source[index]
        if char == '"':
            if quoted and index + 1 < len(source) and source[index + 1] == '"':
                output.extend('  ')
                index += 2
                continue
            quoted = not quoted
            output.append(' ')
        else:
            output.append(' ' if quoted and char != '\n' else char)
        index += 1
    return ''.join(output)


def _code_and_fill_ins(line):
    output, quoted, depth, index = [], False, 0, 0
    while index < len(line):
        char = line[index]
        if quoted and not depth and line[index:index + 2] in ('""', '{{', '}}'):
            output.extend('  ')
            index += 2
            continue
        if char == '"' and not depth:
            quoted = not quoted
            output.append('"')
        elif quoted and char == '{':
            depth += 1
            output.append('{')
        elif quoted and depth and char == '}':
            depth -= 1
            output.append('}')
        else:
            output.append(' ' if quoted and not depth else char)
        index += 1
    return ''.join(output)


def _read_ledgers(line, records, find_property):
    names = '|'.join(re.escape(name) for name in sorted({entry['name'] for entry in records}, key=len, reverse=True))
    pattern = rf"(?i)(?<![\w])the (history|corrections) of ([^,:\"{{}}]+?)'s\s+({names})(?![\w'])"
    for match in reversed(list(re.finditer(pattern, _code_and_fill_ins(line)))):
        owner = line[match.start(2):match.end(2)]
        property_ = find_property(owner, match[3])
        if property_ is None:
            continue
        noun = property_['noun']
        corrections = f" and {noun}'s correction is yes" if match[1].casefold() == 'corrections' else ''
        rows = f"({property_['list']} where each {noun}'s holder is {owner}{corrections})"
        line = line[:match.start()] + rows + line[match.end():]
    return line


def _plural(name):
    words = name.split()
    last = words[-1]
    if last.endswith('y') and last[-2:-1].casefold() not in 'aeiou':
        words[-1] = last[:-1] + 'ies'
    elif last.endswith(('s', 'x', 'ch', 'sh')):
        words[-1] = last + 'es'
    else:
        words[-1] = last + 's'
    return ' '.join(words)


def _word_index(index):
    words = ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine',
             'ten', 'eleven', 'twelve', 'thirteen', 'fourteen', 'fifteen', 'sixteen',
             'seventeen', 'eighteen', 'nineteen', 'twenty')
    if index < len(words):
        return words[index]
    return f'many {_word_index(index - len(words))}'


def _properties(declarations):
    properties, cleaned = [], []
    for line in declarations.splitlines():
        kind = _KIND.fullmatch(line)
        if not kind:
            continue
        fields, changed = [], False
        for field in _split(kind[2]):
            match = _FIELD.fullmatch(field)
            if not match:
                continue
            private, historical, name, type_name = match.groups()
            if historical:
                if _LIMITED.match(type_name):
                    raise EnglishError(f"A historical property can't limit its list, and {_key(kind[1])}'s "
                                       f"{_key(name)} does.", teach="types",
                                       hint='Write the plain type, such as "(list of text)".')
                properties.append((_key(kind[1]), _key(name), ' '.join(type_name.split()), bool(private)))
                changed = True
            article = 'a'
            if name[:1] in 'aeiou':
                article = 'an'
            fields.append(f'{article} {"private " if private else ""}{name} ({type_name})')
        if changed:
            cleaned.append((line, line[:kind.start(2)] + ', and '.join(fields) + '.'))
    unique = {}
    for entry in properties:
        key = (entry[0], entry[1])
        if key in unique and unique[key] != entry:
            raise EnglishError(f'Conflicting historical declarations for {entry[0]}\'s {entry[1]}.')
        unique[key] = entry
    return tuple(unique.values()), cleaned


def _record(prop, named=None):
    kind, name, value_type, private = prop
    stem = f'{kind} {name}'
    named = named or name
    return {
        'kind': kind,
        'name': name,
        'type': value_type,
        'private': private,
        'stem': stem,
        'entry': f'{stem} history entry',
        'list': f'{named} records',
        'stamp': f'{stem} history stamp',
        'index': f'{named} stamps' if private else f'{named} records',
        'hook': f'handle retroactive {named}',
        'current': f'current {named}',
    }


def ledgers(everything):
    """The record of each historical property in these files. What a program saved is kept under these names, so the
    first kind to have a property keeps the plain name and only another kind's gets a longer one."""
    records, taken = {}, set()
    for prop in _properties(everything)[0]:
        kind, name = prop[:2]
        records[f'{kind} {name}'] = _record(prop, f'{kind} {name}' if name in taken else name)
        taken.add(name)
    return records


_GENERATED = (r'(?:known correction|next history sequence|logged history entry|logged history stamp|current entries'
              r'|current result|(?:[a-z][a-z0-9 ]* )?history result) (?:many )*[a-z]+')


def plainly(text, records):
    """This message without the names of the sentences a dated change was turned into."""
    if not text or not records:
        return text
    for record in sorted(records, key=lambda record: -len(record['list'])):
        kept = re.escape(record['list'])
        history = f"history of a {record['kind']}'s {record['name']}"
        text = text.replace(f"{record['entry']}'s private value", f"{record['kind']}'s private {record['name']}")
        text = re.sub(rf"line (\d+) \(\"[^\n]*?{kept}[^\n]*?\"\)(?= (?:fails|runs|is|happens|decides))", r'line \1', text)
        text = re.sub(rf", the {kept}(?=[,.])|the {kept}, ", '', text)
        text = text.replace(f"list of {_plural(record['entry'])}", history)
        text = re.sub(rf"(?:the )?{kept}\b", f'the {history}', text)
        text = re.sub(rf"\(the {re.escape(history)} where each \w+'s holder is ([^()]+?)( and \w+'s correction is yes)?\)",
                      lambda read, name=record['name']:
                      f"the {'corrections' if read[2] else 'history'} of {read[1]}'s {name}", text)
    text = re.sub(rf", the {_GENERATED}(?=[,.])|the {_GENERATED}, ", '', text)
    text = re.sub(rf'"Adapt {_GENERATED} to reality', '"Adapt guess to reality', text)
    text = re.sub(rf"(?:the )?known correction (?:many )*[a-z]+'s value", 'the value already recorded', text)
    return text


def _refuse_reading(read, result_type):
    spare = {'money': ' or else $0', 'number': ' or else 0', 'text': ' or else ""'}.get(result_type, '')
    raise EnglishError(f'In the middle of a sentence a dated reading of {read} goes in brackets.',
                       hint=f'Write it like this: ({read} as of the date "2026-01-01"{spare}).')


def _is_changed(verb, masked, start):
    """Is what stands here the thing this sentence changes, not something it only reads?"""
    words = {'add': 'to|into', 'append': 'to|into', 'insert': 'into', 'subtract': 'from', 'remove': 'from',
             'delete': 'from', 'multiply': 'by', 'divide': 'by', 'increase': 'by', 'decrease': 'by'}.get(verb)
    found = [match.start() for match in re.finditer(rf'(?i)(?<![\w])(?:{words})(?![\w])', masked)] if words else []
    if not found:
        return True
    return start < found[0] if words == 'by' else start > found[-1]


def public_ledgers(declarations):
    """The generated records that hold nothing private: which thing they belong to tells nothing of its private
    properties. A private property keeps a second log of dates alone, so that its values are never looked at."""
    records = [_record(item) for item in _properties(declarations)[0]]
    return {record['stamp' if record['private'] else 'entry'] for record in records}


def _matches(record, owner, effective=None, recorded=None):
    terms = []
    if effective is not None:
        terms.append(f'{record["noun"]}\'s effective date is {effective}')
    if recorded is not None:
        terms.append(f'{record["noun"]}\'s recorded date is {recorded}')
    return f'({record["list"]} where each {record["noun"]}\'s holder is {owner}' + ''.join(f' and {term}' for term in terms) + ')'


def _ordered(rows):
    return f'(({rows} in order of sequence) in order of recorded date) in order of effective date'


def _query(record, owner, effective, recorded=None):
    effective_date = _day(effective)
    rows = _matches(record, owner)
    effective_rows = f'({rows} where each {record["noun"]}\'s effective date is at most {effective_date})'
    if recorded is not None:
        recorded_date = _day(recorded)
        effective_rows = f'({effective_rows} where each {record["noun"]}\'s recorded date is at most {recorded_date})'
    return f"(the last of ({_ordered(effective_rows)}))'s value"


def _current_query(record, owner):
    rows = _matches(record, owner)
    noun = record['noun']
    current_rows = f'({rows} where each {noun}\'s effective date is at most today and {noun}\'s recorded date is at most today)'
    return f"(the last of ({_ordered(current_rows)}))'s value"


def _current_getter(record):
    name = record['current']
    result_type = record['type']
    kind = record['kind']
    return [
        f'To work out the {name} ({result_type}) for a {kind} ({kind}):',
        f'  The answer is {_current_query(record, kind)} or else {kind}\'s {record["name"]}.',
    ]


def _parse_query(stripped):
    if not re.search(r"'s [a-z][a-z0-9 ]*? as (?:of|known on|recorded on) ", _without_strings(stripped), re.I):
        return None
    match = _BIND.fullmatch(stripped)
    if match:
        variable, owner, prop_name, effective, recorded, fallback = match.groups()
        return ('let', variable, owner, prop_name, effective, recorded, fallback)
    match = _BIND_RECORDED.fullmatch(stripped)
    if match:
        variable, owner, prop_name, recorded, fallback = match.groups()
        return ('let', variable, owner, prop_name, recorded, recorded, fallback)
    match = _ANSWER.fullmatch(stripped)
    if match:
        owner, prop_name, effective, recorded, fallback = match.groups()
        return ('answer', None, owner, prop_name, effective, recorded, fallback)
    match = _ANSWER_RECORDED.fullmatch(stripped)
    if match:
        owner, prop_name, recorded, fallback = match.groups()
        return ('answer', None, owner, prop_name, recorded, recorded, fallback)
    match = _SET_QUERY.fullmatch(stripped)
    if match:
        target, owner, prop_name, effective, recorded, fallback = match.groups()
        return ('set', target, owner, prop_name, effective, recorded, fallback)
    match = _SET_QUERY_RECORDED.fullmatch(stripped)
    if match:
        target, owner, prop_name, recorded, fallback = match.groups()
        return ('set', target, owner, prop_name, recorded, recorded, fallback)
    match = _AS_OF.fullmatch(stripped)
    if match:
        say_prefix, owner, prop_name, effective, recorded, fallback = match.groups()
        if say_prefix or not _NON_QUERY_PREFIX.match(owner.strip()):
            return ('say', None, owner, prop_name, effective, recorded, fallback)
    match = _AS_RECORDED.fullmatch(stripped)
    if match:
        say_prefix, owner, prop_name, recorded, fallback = match.groups()
        if say_prefix or not _NON_QUERY_PREFIX.match(owner.strip()):
            return ('say', None, owner, prop_name, recorded, recorded, fallback)
    return None


_DECLARED = re.compile(r'^(?:A|An) [^\n"#]*?\bha(?:s|ve) [^\n"#]*?\bhistorical [a-z][a-z0-9 ]*\(', re.M)


def dated(source):
    """Does this file keep a property's history, or change or read one as of a date?"""
    if _DECLARED.search(source):
        return True
    if not any(words in source for words in ("effective on", " as of ", " as known on ", " as recorded on ",
                                             "retroactively changed")):
        return False
    return any(_SET.fullmatch(text) or _CORRECT.fullmatch(text) or _RETROACTIVE.fullmatch(text)
               or _parse_query(text) is not None for text in map(str.strip, source.splitlines()))


def _read_in_brackets(line, find_property):
    """A dated reading in brackets is a value like any other, wherever the brackets stand."""
    outside = _code_and_fill_ins(line)
    for match in reversed(list(_IN_BRACKETS.finditer(line))):
        owner, name, effective, recorded, fallback = match.groups()
        if outside[match.start()] != '(' or not (effective or recorded):
            continue
        record = find_property(owner, name)
        if record is None:
            continue
        value = _query(record, owner, effective or recorded, recorded)
        instead = f' or else {fallback}' if fallback else ''
        line = f'{line[:match.start()]}({value}{instead}){line[match.end():]}'
    return line


def _date_query_lines(record, owner, effective, recorded, variable, indent, output_unknown=True, fallback=None):
    expression = _query(record, owner, effective, recorded)
    if fallback is not None and not output_unknown:
        return [indent + f'Let {variable} be {expression} or else {fallback}.']
    lines = [indent + f'Let {variable} be {expression}.']
    if output_unknown:
        if fallback is not None:
            lines.append(indent + f'Say {variable} or else {fallback}.')
        else:
            lines.extend([
                indent + f'If {variable} is nothing:',
                indent + '  Say "unknown".',
                indent + 'Otherwise:',
                indent + f'  Say {variable}.',
            ])
    return lines


def _rewrite_hooks(lines, records, declarations):
    """Turn each "is retroactively changed" reaction into a verb that a write for a past date uses."""
    hooks = set()
    for index, line in enumerate(lines):
        match = _RETROACTIVE.fullmatch(line)
        if not match:
            continue
        record = records.get(_key(f'{match[1]} {match[2]}'))
        if record is None:
            raise EnglishError(f'"{match[2]}" is not a historical property of a {match[1]}.')
        if record['stem'] in hooks:
            raise EnglishError(f'Say only once what happens when a {match[1]}\'s {match[2]} is retroactively changed.')
        if any(change and _key(change[2]) == record['name'] for earlier in lines[:index]
               for change in [_SET.fullmatch(earlier.strip()) or _CORRECT.fullmatch(earlier.strip())]):
            raise EnglishError(f'Say what happens when a {match[1]}\'s {match[2]} is retroactively changed before the first sentence that changes it.')
        for body in lines[index + 1:]:
            if body.strip() and not body[:1].isspace():
                break
            change = _SET.fullmatch(body.strip()) or _CORRECT.fullmatch(body.strip())
            if change and _key(change[2]) == record['name']:
                raise EnglishError(f'A reaction to a changed {record["name"]} cannot change {record["name"]} again.')
        hooks.add(record['stem'])
        lines[index] = f'To {record["hook"]} for a {record["kind"]} ({record["kind"]}) from an effective date (date):'
    changed = {_key(match[2]) for match in (_SET.fullmatch(line.strip()) or _CORRECT.fullmatch(line.strip())
                                            for line in lines) if match}
    written = {_key(f'{match[1]} {match[2]}') for match in map(_RETROACTIVE.fullmatch, declarations.splitlines())
               if match and _key(match[2]) in changed}
    if written - hooks:
        raise EnglishError('Write "is retroactively changed" in the same file as the sentences that change the property.')
    return hooks


def expand(source, declarations, chapter='', everything=None):
    at = [None]
    try:
        return _expand(source, declarations, chapter, ledgers(everything or declarations), at)
    except EnglishError as error:
        error.sentence = at[0]
        raise


def _expand(source, declarations, chapter, named, at):
    properties, _ = _properties(declarations)
    if not properties:
        return source
    local_properties, local_cleaned = _properties(source)
    records = {_key(f'{item[0]} {item[1]}'): dict(named[f'{item[0]} {item[1]}']) for item in properties}
    local_keys = {(kind, name) for kind, name, _, _ in local_properties}
    taken = _without_strings(source)
    noun = next((word for word in ('row', 'posting', 'jotting')
                 if not re.search(rf'(?i)(?<![\w]){word}(?![\w\'])', taken)), 'row')
    for entry in records.values():
        entry['noun'] = noun
    list_names = [entry['list'] for entry in records.values()]
    entry_names = [entry['entry'] for entry in records.values()]
    if len(list_names) != len(set(map(_key, list_names))) or len(entry_names) != len(set(map(_key, entry_names))):
        raise EnglishError('Historical property names collide across their generated logs.')

    def find_property(owner, prop_name):
        candidates = [entry for entry in records.values() if entry['name'] == _key(prop_name)]
        if len(candidates) == 1:
            return candidates[0]
        owner_name = _key(owner.strip().strip('"'))
        if owner_name.startswith('the '):
            owner_name = owner_name[4:]
        typed_owner = next((entry for entry in candidates if entry['kind'] == owner_name), None)
        if typed_owner:
            return typed_owner
        named_kinds = {}
        for match in re.finditer(r'(?mi)^\s*There is an? ([a-z][a-z0-9 ]*?) called ([a-z][a-z0-9 ]*?)(?= whose | with |[,.]|$)',
                                 declarations):
            named_kinds[_key(match[2])] = _key(match[1])
        owner_kind = named_kinds.get(owner_name)
        typed_owner = next((entry for entry in candidates if entry['kind'] == owner_kind), None)
        if typed_owner:
            return typed_owner
        if candidates:
            raise EnglishError(
                f'More than one kind has a historical {prop_name}, and I can\'t tell which one "{owner}" is.',
                hint=f'Do it in a verb for one kind, such as "To ... a {candidates[0]["kind"]}:", and say '
                     f'"the {candidates[0]["kind"]}\'s {prop_name}".')
        return None

    owner_names = set()
    entity_names = set()
    for text in (declarations, source):
        for line in text.splitlines():
            kind = _KIND.fullmatch(line)
            if kind:
                owner_names.add(_key(kind[1]))
            entity = re.match(r'(?i)^\s*There is an? [a-z][a-z0-9 ]*? called ([a-z][a-z0-9 ]*?)(?: whose | with |\.|$)', line)
            if entity:
                owner_names.add(_key(entity[1]))
                entity_names.add(_key(entity[1]))
            variable = re.match(r'(?i)^\s*Let ([a-z][a-z0-9 ]*) be ', line)
            if variable:
                owner_names.add(_key(variable[1]))
            typed_variable = re.match(r'(?i)^\s*Let ([a-z][a-z0-9 ]*?)\s*\([^)]*\) be ', line)
            if typed_variable:
                owner_names.add(_key(typed_variable[1]))
            parameter = re.match(r'(?i)^\s*To .+?\b(?:into|for|from|with) (?:a |an |the )?([a-z][a-z0-9 ]*?)\s*:', line)
            if parameter:
                owner_names.add(_key(parameter[1]))
            iteration = re.match(r'(?i)^\s*For each ([a-z][a-z0-9 ]*) in ', line)
            if iteration:
                owner_names.add(_key(iteration[1]))

    rule_sentences = [line.strip() for text in (declarations, source) for line in _without_strings(text).splitlines()
                      if _RULE.match(line.strip())]

    def ruled(property_):
        about = re.compile(rf"(?i)^(?:once )?an? {re.escape(property_['kind'])}\b.*(?<![\w]){re.escape(property_['name'])}(?![\w])")
        return any(about.match(sentence) for sentence in rule_sentences)

    def current_accesses(line):
        stripped = at[0] = line.strip()
        if (not stripped or _SET.fullmatch(stripped) or _CORRECT.fullmatch(stripped) or _PLAIN_SET.fullmatch(stripped)
                or _RULE.match(stripped) or _parse_query(stripped) is not None
                or _KIND.fullmatch(stripped) or re.match(r'^(?:There is|Use |This chapter shares|Only |To |Chapter |Section )', stripped, re.I)):
            return []
        masked = _without_strings(line)
        accesses = []
        for property_ in records.values():
            pattern = re.compile(
                rf"(?i)(?<![\w])([a-z][a-z0-9]*(?:\s+[a-z][a-z0-9]*)*?)'s\s+{re.escape(property_['name'])}(?![\w])"
            )
            for match in pattern.finditer(masked):
                phrase = match.group(1)
                words = phrase.split()
                owner = next((candidate for start in range(len(words))
                              if (candidate := ' '.join(words[start:]))
                              and (_key(candidate[4:]) if _key(candidate).startswith('the ') else _key(candidate)) in owner_names
                              and find_property(candidate, property_['name']) is property_), None)
                if not owner:
                    continue
                owner_start = match.end(1) - len(owner)
                accesses.append((owner_start, match.end(), line[owner_start:owner_start + len(owner)], property_))
        selected, end = [], -1
        for access in sorted(accesses, key=lambda item: (item[0], -(item[1] - item[0]))):
            if access[0] >= end:
                selected.append(access)
                end = access[1]
        for _, end_index, owner, property_ in selected:
            rest = line[end_index:]
            if re.match(r'(?i)\s+as (?:of|known on|recorded on)\b', rest):
                _refuse_reading(f"{owner}'s {property_['name']}", property_['type'])
        mutation = _MUTATING.match(stripped)
        if mutation:
            changed = next((item for item in selected if _is_changed(mutation[0].lower(), masked, item[0])), None)
            if changed:
                prop_name = changed[3]['name']
                raise EnglishError(f'Changing historical {prop_name} with this operation is unsupported; use an effective-dated Set.')
        return selected

    def rewrite_current_accesses(line):
        replacements = []
        for start_index, end_index, owner, property_ in current_accesses(line):
            target = owner.strip()
            normalized_target = _key(target)
            if not normalized_target.startswith('the ') and normalized_target not in entity_names:
                target = f'the {target}'
            replacements.append((start_index, end_index,
                                 f'the {property_["current"]} for {target}'))
        rewritten = line
        for start_index, end_index, value in reversed(replacements):
            rewritten = rewritten[:start_index] + value + rewritten[end_index:]
        return rewritten

    lines = [_read_in_brackets(_read_ledgers(line, records.values(), find_property), find_property)
             for line in source.splitlines()]
    ledger_reads = tuple(f"({name} where each {noun}'s holder is " for name in list_names)

    def reads_history(line):
        return any(read in line for read in ledger_reads) or current_accesses(line)

    index = 0
    while index < len(lines):
        line = lines[index]
        otherwise_if = re.fullmatch(r'(\s*)Otherwise,? if (.+):', line, re.I)
        if not otherwise_if or not reads_history(line):
            index += 1
            continue
        indent, condition = otherwise_if.groups()
        base_indent = len(indent)
        chain = [indent + 'Otherwise:']
        cursor = index
        while cursor < len(lines):
            branch_indent = lines[cursor][:len(lines[cursor]) - len(lines[cursor].lstrip())]
            branch = lines[cursor].strip()
            conditional = re.fullmatch(r'Otherwise,? if (.+):', branch, re.I)
            plain = re.fullmatch(r'Otherwise:', branch, re.I)
            if len(branch_indent) != base_indent or not (conditional or plain):
                break
            if conditional:
                header = 'If ' + conditional[1] + ':' if cursor == index else 'Otherwise if ' + conditional[1] + ':'
            else:
                header = 'Otherwise:'
            chain.append(indent + '  ' + header)
            cursor += 1
            while cursor < len(lines):
                candidate = lines[cursor]
                if candidate.strip() and len(candidate) - len(candidate.lstrip()) <= base_indent:
                    break
                chain.append('  ' + candidate if candidate.strip() else candidate)
                cursor += 1
            if cursor >= len(lines) or not lines[cursor].strip().startswith('Otherwise'):
                break
        lines[index:cursor] = chain
        index = index + len(chain)
    hooks = _rewrite_hooks(lines, records, declarations)
    actions = []
    for index, line in enumerate(lines):
        stripped = line.strip()
        if (_SET.fullmatch(stripped) or _CORRECT.fullmatch(stripped)
                or _parse_query(stripped) is not None
                or reads_history(line)):
            actions.append(index)
    start = actions[0] if actions else len(lines)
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
        while start and _GOES_ON.match(lines[start]) is not None:
            start = next((index for index in range(start - 1, -1, -1)
                          if lines[index].strip() and not lines[index][:1].isspace()), 0)
    getter_records = {entry['stem']: entry for entry in records.values()
                      if chapter and (entry['kind'], entry['name']) in local_keys}
    for line in lines:
        stripped = line.strip()
        source_text = _SET.fullmatch(stripped) or _CORRECT.fullmatch(stripped)
        candidates = list(current_accesses(line))
        if source_text:
            candidates.extend(current_accesses(source_text.group(3)))
        parsed_query = _parse_query(stripped)
        if parsed_query and parsed_query[6] is not None:
            candidates.extend(current_accesses(parsed_query[6]))
        for _, _, _, property_ in candidates:
            getter_records[property_['stem']] = property_
    preamble = []
    shared_names = []
    for entry in records.values():
        if (entry['kind'], entry['name']) not in local_keys:
            continue
        shared_names.extend((entry['list'], entry['entry']))
        preamble.append(
            f'A {entry["entry"]} is a record with a holder ({entry["kind"]}), '
            f'an effective date (date), a recorded date (date), an entered date (date), a sequence (number), '
            f'an asserted actor (text), a correction (yes or no), and a {"private " if entry["private"] else ""}value ({entry["type"]}).'
        )
        preamble.append(f'Let {entry["list"]} be an empty list of {_plural(entry["entry"])}.')
        if entry['private']:
            shared_names.extend((entry['index'], entry['stamp']))
            preamble.append(
                f'A {entry["stamp"]} is a record with a holder ({entry["kind"]}), '
                f'an effective date (date), and a recorded date (date).'
            )
            preamble.append(f'Let {entry["index"]} be an empty list of {_plural(entry["stamp"])}.')
    for property_ in getter_records.values():
        if (property_['kind'], property_['name']) in local_keys:
            preamble.extend(_current_getter(property_))
            shared_names.append(property_['current'])
    share_line = next((i for i, line in enumerate(lines)
                       if re.fullmatch(r'\s*This chapter shares only .+\.', line, re.I)), None)
    if shared_names and share_line is None and not chapter:
        lines.insert(1 if lines and _VERSION.match(lines[0]) else 0,
                     f'This chapter shares only {" and ".join(shared_names)}.')
        start += 1
    elif shared_names and share_line is not None:
        existing = lines[share_line].strip()[len('This chapter shares only '):-1]
        lines[share_line] = f'This chapter shares only {existing}, {" and ".join(shared_names)}.'
    for original, replacement in local_cleaned:
        if original in lines:
            lines[lines.index(original)] = replacement
    code = _without_strings(source)
    generated_names = list_names + entry_names + [entry['hook'] for entry in records.values()]
    generated_names.extend(name for entry in records.values() if entry['private']
                           for name in (entry['index'], entry['stamp']))
    temp_counter = 0
    for line in lines:
        stripped = line.strip()
        if _SET.fullmatch(stripped) or _CORRECT.fullmatch(stripped):
            generated_names.extend((f'known correction {_word_index(temp_counter)}',
                                    f'next history sequence {_word_index(temp_counter)}',
                                    f'logged history entry {_word_index(temp_counter)}',
                                    f'logged history stamp {_word_index(temp_counter)}',
                                    f'current entries {_word_index(temp_counter)}',
                                    f'current result {_word_index(temp_counter)}'))
            temp_counter += 1
        elif (parsed_query := _parse_query(stripped)) is not None and parsed_query[0] != 'let':
            generated_names.append(f'{chapter}history result {_word_index(temp_counter)}')
            temp_counter += 1
    generated_names.extend(property_['current'] for property_ in getter_records.values())
    for name in generated_names:
        if re.search(rf'(?<![\w]){re.escape(name)}(?![\w])', code, re.I):
            raise EnglishError(f'The name "{name}" is reserved for historical records.')

    output = []
    temporary = 0
    static_recorded = {}
    for index, line in enumerate(lines):
        if index == start:
            output.extend(preamble)
        stripped = at[0] = line.strip()
        indent = line[:len(line) - len(line.lstrip())]
        if stripped.endswith(':') and re.match(r'^(?:If |Otherwise|Try:|While |For each |To |Suppose:)', stripped, re.I):
            static_recorded.clear()
        matched = False
        is_correction = False
        write = _SET.fullmatch(stripped)
        if write is None:
            write = _CORRECT.fullmatch(stripped)
            is_correction = write is not None
        if write:
            owner, prop_name = write.group(1).strip(), _key(write.group(2))
            property_ = find_property(owner, prop_name)
            if property_:
                effective = _written(write.group(4))
                recorded = _written(write.group(5)) if write.group(5) else None
                effective_expr = _day(write.group(4))
                if is_correction and effective is not None and recorded is not None and effective > recorded:
                    raise EnglishError('A retroactive correction cannot have an effective date after its recorded date.')
                if not indent:
                    holder_key = (_key(owner), property_['stem'])
                    if recorded is not None:
                        previous_recorded = static_recorded.get(holder_key)
                        if previous_recorded is not None and recorded < previous_recorded:
                            raise EnglishError('Historical recorded dates cannot move backwards for this holder.')
                        static_recorded[holder_key] = recorded
                    else:
                        static_recorded.pop(holder_key, None)
                recorded_expr = _day(write.group(5)) if write.group(5) else 'today'
                actor = write.group(6).strip() if write.group(6) else '"system"'
                if actor.startswith('"'):
                    actor = _literal(actor[1:-1].replace('""', '"'))
                value = rewrite_current_accesses(write.group(3).strip())
                index = {**property_, 'list': property_['index']}
                rows = _matches(index, owner, effective_expr, recorded_expr)
                collision = f'the number of items in {rows}'
                ordinal = _word_index(temporary)
                duplicate_name = f'known correction {ordinal}'
                seq_name = f'next history sequence {ordinal}'
                entry_name = f'logged history entry {ordinal}'
                stamp_name = f'logged history stamp {ordinal}'
                correction_flag = 'yes' if is_correction else 'no'
                temporary += 1
                if is_correction:
                    output.extend([
                        indent + f'If {effective_expr} is more than {recorded_expr}:',
                        indent + '  Fail because "A retroactive correction cannot have an effective date after its recorded date.".',
                        indent + f'If the number of items in ({property_["index"]} where each {noun}\'s holder is {owner} and {noun}\'s effective date is at most {effective_expr}) is 0:',
                        indent + '  Fail because "A retroactive correction requires an existing historical entry on or before the effective date.".',
                    ])
                collide = 'Fail because "Historical entries collide at the same effective and recorded times: one date was entered twice on one day, so neither entry is newer. Say when the first was recorded, with recorded on.".'
                if property_['private']:
                    on_collision = [indent + '  ' + collide]
                else:
                    on_collision = [
                        indent + f'  Let {duplicate_name} be the last of ({_ordered(rows)}).',
                        indent + f'  If {duplicate_name}\'s value is not {value} or {duplicate_name}\'s asserted actor is not {actor}:',
                        indent + '    ' + collide,
                    ]
                if ruled(property_):
                    output.extend([
                        indent + f'If {effective_expr} is more than today:',
                        indent + f'  Fail because "A rule is about {property_["name"]}, so it can\'t be dated ahead of today: nothing would check the rule when the date came.".',
                    ])
                output.extend([
                    indent + f'If {collision} is more than 0:',
                    *on_collision,
                    indent + 'Otherwise:',
                    indent + f'  If {recorded_expr} is more than today:',
                    indent + '    Fail because "A historical fact cannot be recorded in the future.".',
                    indent + f'  If the number of items in ({property_["index"]} where each {noun}\'s holder is {owner} and {noun}\'s recorded date is more than {recorded_expr}) is more than 0:',
                    indent + '    Fail because "Historical recorded dates cannot move backwards for this holder.".',
                    indent + f'  Let {seq_name} be the number of items in {property_["index"]} plus 1.',
                    indent + f'  Let {entry_name} be a {property_["entry"]} whose holder is {owner} and whose effective date is {effective_expr} and whose recorded date is {recorded_expr} and whose entered date is today and whose sequence is {seq_name} and whose asserted actor is {actor} and whose correction is {correction_flag} and whose value is {value}.',
                    indent + f'  Add {entry_name} to {property_["list"]}.',
                    *([indent + f'  Let {stamp_name} be a {property_["stamp"]} whose holder is {owner} and whose effective date is {effective_expr} and whose recorded date is {recorded_expr}.',
                       indent + f'  Add {stamp_name} to {property_["index"]}.'] if property_['private'] else []),
                    indent + f'  Let current entries {ordinal} be ({property_["list"]} where each {noun}\'s holder is {owner} and {noun}\'s effective date is at most today and {noun}\'s recorded date is at most today).',
                    indent + f'  If the number of items in current entries {ordinal} is more than 0:',
                    indent + f'    Let current result {ordinal} be (the last of ({_ordered(f"current entries {ordinal}")}))\'s value.',
                    indent + f'    If current result {ordinal} is not nothing:',
                    indent + f'      Set {owner}\'s {prop_name} to current result {ordinal}.',
                ])
                if property_['stem'] in hooks:
                    output.extend([
                        indent + f'  If {effective_expr} is less than {recorded_expr}:',
                        indent + f'    {property_["hook"].capitalize()} for {owner} from {effective_expr}.',
                    ])
                matched = True
        elif _PLAIN_SET.fullmatch(stripped):
            plain_write = _PLAIN_SET.fullmatch(stripped)
            property_ = find_property(plain_write.group(1).strip(), plain_write.group(2))
            if property_:
                form = stripped[:-1] + ', effective on the date "2026-01-01".'
                if ' effective on ' in stripped:
                    form = re.sub(r'(?i),?\s+effective on ', ', effective on ', stripped)
                raise EnglishError(
                    f'Changing historical {property_["name"]} needs an effective date.',
                    hint=f'Say when it takes effect: {form}', teach="sentence_form",
                )
        if not matched:
            parsed_query = _parse_query(stripped)
            if parsed_query is not None:
                kind, target, owner, prop_name, effective, recorded, fallback = parsed_query
                property_ = find_property(owner, prop_name)
                if property_:
                    fallback_expr = rewrite_current_accesses(fallback.strip()) if fallback is not None else None
                    eff_iso = effective
                    rec_iso = recorded
                    if kind == 'let':
                        output.extend(_date_query_lines(property_, owner.strip(), eff_iso, rec_iso, _key(target), indent, False, fallback_expr))
                    elif kind == 'say':
                        variable = f'{chapter}history result {_word_index(temporary)}'
                        temporary += 1
                        output.extend(_date_query_lines(property_, owner.strip(), eff_iso, rec_iso, variable, indent, True, fallback_expr))
                    elif kind == 'answer':
                        variable = f'{chapter}history result {_word_index(temporary)}'
                        temporary += 1
                        output.extend(_date_query_lines(property_, owner.strip(), eff_iso, rec_iso, variable, indent, False))
                        suffix = f' or else {fallback_expr}' if fallback_expr is not None else ''
                        output.append(indent + f'The answer is {variable}{suffix}.')
                    elif kind == 'set':
                        variable = f'{chapter}history result {_word_index(temporary)}'
                        temporary += 1
                        output.extend(_date_query_lines(property_, owner.strip(), eff_iso, rec_iso, variable, indent, False))
                        suffix = f' or else {fallback_expr}' if fallback_expr is not None else ''
                        output.append(indent + f'Set {target.strip()} to {variable}{suffix}.')
                    matched = True
        if not matched:
            accesses = current_accesses(line)
            if accesses:
                output.append(rewrite_current_accesses(line))
                matched = True
        if not matched:
            output.append(line)
    if start == len(lines):
        output.extend(preamble)
    return '\n'.join(output) + ('\n' if source.endswith('\n') else '')
