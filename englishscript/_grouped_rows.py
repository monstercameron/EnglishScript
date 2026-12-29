"""Grouped tables: rows under a key, in order, each read by one written pattern."""

import re
from dataclasses import dataclass

from ._expect_forms import map_code
from .lexer import EnglishError


HEADER = re.compile(
    r"^The (?P<table>[\w ]+?) give (?P<low>\d+) to (?P<high>\d+) "
    r"(?P<plural>[\w ]+?) in order for a (?P<key>[\w ]+?) \((?P<key_type>text|number)\):$",
    re.IGNORECASE,
)
_QUOTED = r'"(?:[^"\\]|\\.|"")*"'
_ENTRY = re.compile(rf"Each entry reads ({_QUOTED})\.", re.IGNORECASE)
_GROUP = re.compile(rf"For ({_QUOTED}|-?(?:\d+(?:\.\d+)?)):", re.IGNORECASE)
_LOOKUP = re.compile(
    rf"Let the (?P<name>.+?) be the (?P<table>[\w ]+?) for (?P<key_expr>.+?) "
    rf"or else fail because (?P<reason>{_QUOTED})\.",
    re.IGNORECASE,
)
_FIELD = re.compile(r"\{([a-zA-Z][\w ]*)\}")
_VALUE = r'("(?:[^"\\]|\\.|"")*"|-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)'


@dataclass(frozen=True)
class Table:
    name: str
    plural: str
    singular: str
    key: str

    @property
    def row_kind(self):
        return f"{self.singular} row"


def _words(text):
    return " ".join(text.lower().split())


def _singular(plural):
    words = plural.split()
    word = words[-1]
    if word.endswith("ies") and len(word) > 3:
        word = word[:-3] + "y"
    elif word.endswith(("ches", "shes", "sses", "xes", "zes")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    words[-1] = word
    return " ".join(words)


def _table(header):
    plural = _words(header["plural"])
    return Table(_words(header["table"]), plural, _singular(plural), _words(header["key"]))


def declared(lines):
    """The grouped tables of a file, by name."""
    headers = (HEADER.fullmatch(line.text.strip()) for line in lines if line.children)
    return {table.name: table for table in (_table(header) for header in headers if header)}


def _pattern(line):
    entry = _ENTRY.fullmatch(line.text.strip())
    if not entry or line.children:
        raise EnglishError("The first line under this heading says how each row is written.", line,
                           hint='For example: Each entry reads "{service} at {hour}".')
    pattern = entry[1][1:-1].replace('""', '"')
    fields, out, position = [], [], 0
    for match in _FIELD.finditer(pattern):
        field = _words(match[1])
        if field in fields:
            raise EnglishError(f'"{{{field}}}" is listed twice.', line, hint="Give each part of the row its own name.")
        fields.append(field)
        out.append(re.escape(pattern[position:match.start()]) + _VALUE)
        position = match.end()
    if not fields:
        raise EnglishError("This says nothing that differs from row to row.", line,
                           hint='Put each part that differs in braces, such as "{service} at {hour}".')
    return fields, re.compile("".join(out) + re.escape(pattern[position:]), re.IGNORECASE), pattern


def build(line, header):
    """The sentences a grouped table stands for, each with the line it comes from."""
    table = _table(header)
    low, high = int(header["low"]), int(header["high"])
    if low < 1 or high < low:
        raise EnglishError(f'"{low} to {high}" goes from a smaller number of rows to a larger one, and starts at 1 or more.',
                           line, hint=f'For example: "give 1 to {max(high, 1)}".')
    if not line.children:
        raise EnglishError(f"The {table.name} have no rows.", line,
                           hint='Say how a row is written, such as: Each entry reads "{service} at {hour}". '
                                f'Then list the rows for each {table.key}.')
    fields, row, pattern = _pattern(line.children[0])
    numbered = header["key_type"].lower() == "number"
    types, keys, rows = {}, set(), []
    for group in line.children[1:]:
        found = _GROUP.fullmatch(group.text.strip())
        if not found:
            raise EnglishError(f"This line doesn't say which {table.key} the next rows are for.", group,
                               hint=f"For example: {'For 3:' if numbered else 'For ' + chr(34) + 'Main Street' + chr(34) + ':'}")
        key = found[1]
        if numbered == key.startswith('"'):
            raise EnglishError(f"The {table.key} is {'a number' if numbered else 'a text'}, and {key} is "
                               f"{'a text' if numbered else 'a number'}.", group,
                               hint="Write it without quotes." if numbered else f'Write: For "{key}":')
        value = float(key) if numbered else key[1:-1].replace('""', '"')
        if value in keys:
            raise EnglishError(f"{key} is listed twice.", group, hint=f"Put all the rows for {key} in one place.")
        keys.add(value)
        for entry in group.children:
            written = entry.text.strip()
            if not written.endswith(".") or entry.children:
                raise EnglishError("A row is one sentence, so it ends with a period.", entry)
            parsed = row.fullmatch(written[:-1])
            if not parsed:
                raise EnglishError(f'This row isn\'t written as "{pattern}".', entry,
                                   hint="Each part in braces is a number or a text in quotes, and the other words "
                                        "stay as they are.")
            for field, part in zip(fields, parsed.groups()):
                part_type = "text" if part.startswith('"') else "number"
                if types.setdefault(field, part_type) != part_type:
                    raise EnglishError(f"The {field} is a {part_type} here and a {types[field]} in a row above.", entry,
                                       hint=f"Write every {field} the same way, all in quotes or all as numbers.")
            properties = " and ".join(f"whose {name} is {part}"
                                      for name, part in [(table.key, key), *zip(fields, parsed.groups())])
            rows.append((f'There is a new {table.row_kind} called "{table.name} row {len(rows) + 1}" {properties}.',
                         entry))
        count = len(group.children)
        if not low <= count <= high:
            raise EnglishError(f"{key} has {count} {'row' if count == 1 else 'rows'}, and the heading says "
                               f"{low} to {high}.", group, hint="Change the rows, or change the numbers in the heading.")
    declarations = [f'a {table.key} ({header["key_type"].lower()})']
    declarations += [f"a {field} ({types[field]})" for field in fields if field in types]
    return [(f"A {table.row_kind} has {' and '.join(declarations)}.", line), *rows]


def sentence(text, tables):
    """The sentences that a lookup in a grouped table, or a loop over its rows, stands for."""
    found = _LOOKUP.fullmatch(text)
    table = tables.get(_words(found["table"])) if found else None
    if table:
        matching = f"whose {table.key} is {found['key_expr']}"
        return [f"If there is no {table.row_kind} {matching}:",
                f"  Fail because {found['reason']}.",
                f"Let the {found['name']} be all {table.row_kind}s {matching}."]
    changed = text
    for table in tables.values():
        changed = map_code(changed, lambda code: re.sub(
            rf"(?i)\beach {re.escape(table.singular)}\b(?! row\b)", f"each {table.row_kind}", code))
    return [changed] if changed != text else None
