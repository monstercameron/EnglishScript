"""Total fact tables keyed by a declared finite enumeration."""
from __future__ import annotations

import re

from ._grouped_rows import _singular
from .lexer import EnglishError


_ENUM = re.compile(r"A\s+([\w ]+?)\s+is one of\s+(.+?)\.", re.I)
HEADER = re.compile(
    r"The\s+(?P<table>[\w ]+?)\s+give\s+(?P<columns>.+?)\s+for each\s+"
    r"(?P<key>[\w ]+?)\s*\((?P<key_type>[\w ]+)\):", re.I
)
_COLUMN = re.compile(r"^(?:a|an|some)\s+(.+?)\s*\(([^()]+)\)$", re.I)
_ROW = re.compile(r"(.+?)\s+gives\s+(.+?)\.", re.I)


def _split_and(text: str) -> list[str]:
    parts = []
    start = 0
    quoted = False
    depth = 0
    i = 0
    while i < len(text):
        char = text[i]
        if char == '"':
            if quoted and i + 1 < len(text) and text[i + 1] == '"':
                i += 2
                continue
            quoted = not quoted
        elif not quoted:
            if char == "(":
                depth += 1
            elif char == ")":
                depth -= 1
            elif depth == 0 and text[i:i + 5].casefold() == " and ":
                parts.append(text[start:i].strip())
                start = i + 5
                i += 4
        i += 1
    parts.append(text[start:].strip())
    return parts


def _enum_values(text: str) -> tuple[str, ...]:
    text = re.sub(r"\s+or\s+", ",", text.strip(), flags=re.I)
    text = re.sub(r",\s*and\s+", ",", text, flags=re.I)
    values = tuple(part.strip() for part in text.split(",") if part.strip())
    return values


def enumerations(lines):
    """The values of each set of choices a file describes, by name."""
    found = (_ENUM.fullmatch(line.text.strip()) for line in lines if not line.children)
    return {" ".join(match[1].lower().split()): _enum_values(match[2]) for match in found if match}


def build(line, header, enums):
    """The sentences a total table stands for, each with the line it comes from."""
    table = " ".join(header["table"].lower().split())
    key = " ".join(header["key"].lower().split())
    key_type = " ".join(header["key_type"].lower().split())
    domain = enums.get(key_type)
    if domain is None:
        raise EnglishError(f'The key "{key}" for table "{table}" needs a declared finite enumeration, '
                           f'but "{key_type}" is not one.', line)

    columns = []
    for part in _split_and(header["columns"]):
        match = _COLUMN.fullmatch(part)
        if not match:
            raise EnglishError(f'Expected a typed column in the heading for table "{table}": {part}', line)
        columns.append((" ".join(match[1].lower().split()), " ".join(match[2].lower().split())))
    names = [name for name, _ in columns]
    if len(names) != len(set(names)):
        raise EnglishError(f'Table "{table}" lists a column more than once.', line)

    rows = {}
    domain_by_name = {value.casefold(): value for value in domain}
    for child in line.children:
        if child.indent != line.indent + 2:
            raise EnglishError(f'Rows in table "{table}" must be indented two spaces below the heading.', child)
        row = _ROW.fullmatch(child.text.strip())
        if not row or child.children:
            raise EnglishError(f'Expected a row ending in "gives ... ." in table "{table}": {child.text.strip()}',
                               child)
        row_key = " ".join(row[1].lower().split())
        if row_key not in domain_by_name:
            raise EnglishError(f'Unknown key "{row[1]}" in table "{table}"; it is not a {key_type}.', child)
        if row_key in rows:
            raise EnglishError(f'Table "{table}" lists key "{domain_by_name[row_key]}" more than once.', child)
        values = _split_and(row[2])
        if len(values) != len(columns):
            raise EnglishError(f'Key "{domain_by_name[row_key]}" in table "{table}" has {len(values)} values; '
                               f'expected {len(columns)}.', child)
        rows[row_key] = (values, child)

    missing = [value for value in domain if value.casefold() not in rows]
    if missing:
        raise EnglishError(f'Table "{table}" is missing key(s): {", ".join(missing)}.', line)

    row_kind = _singular(table) + " row"
    fields = " and ".join(f"a {name} ({type_name})" for name, type_name in [(key, key_type), *columns])
    article = "an" if key_type[0] in "aeiou" else "a"
    sentences = [(f"A {row_kind} is a record with {fields}.", line),
                 (f"To work out the {table} ({row_kind}) for {article} {key} ({key_type}):", line),
                 (f"  Choose the answer by the {key}:", line)]
    for value in domain:
        values, child = rows[value.casefold()]
        properties = " and ".join([f"whose {key} is {value}",
                                   *(f"whose {name} is {written}" for name, written in zip(names, values))])
        sentences.append((f"    For {value}, use a {row_kind} {properties}.", child))
    return sentences
