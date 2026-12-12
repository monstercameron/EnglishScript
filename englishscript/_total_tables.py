"""Lower total fact tables keyed by a declared finite enumeration."""
from __future__ import annotations

import re

from .lexer import EnglishError


_ENUM = re.compile(r"^\s*A\s+([\w ]+?)\s+is one of\s+(.+?)\s*$", re.I)
_HEADER = re.compile(
    r"^\s*The\s+(?P<table>[\w ]+?)\s+give\s+(?P<columns>.+?)\s+for each\s+"
    r"(?P<key>[\w ]+?)\s*\((?P<key_type>[\w ]+)\):\s*$", re.I
)
_COLUMN = re.compile(r"^(?:a|an|some)\s+(.+?)\s*\(([^()]+)\)$", re.I)
_ROW = re.compile(r"^\s*(.+?)\s+gives\s+(.+?)\.\s*$", re.I)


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


def _singular(name: str) -> str:
    words = name.split()
    word = words[-1]
    if word.endswith("ies") and len(word) > 3:
        word = word[:-3] + "y"
    elif word.endswith(("ches", "shes", "sses", "xes", "zes")):
        word = word[:-2]
    elif word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    words[-1] = word
    return " ".join(words)


def _value_parts(text: str) -> list[str]:
    return _split_and(text)


def _parse_table(lines: list[str], start: int, header: re.Match, enums: dict[str, tuple[str, ...]]):
    table = " ".join(header["table"].lower().split())
    key = " ".join(header["key"].lower().split())
    key_type = " ".join(header["key_type"].lower().split())
    domain = enums.get(key_type)
    if domain is None:
        raise EnglishError(f'The key "{key}" for table "{table}" needs a declared finite enumeration, but "{key_type}" is not one.')

    columns = []
    for part in _split_and(header["columns"]):
        match = _COLUMN.fullmatch(part)
        if not match:
            raise EnglishError(f'Expected a typed column in the heading for table "{table}": {part}')
        name = " ".join(match[1].lower().split())
        type_name = " ".join(match[2].lower().split())
        columns.append((name, type_name))
    if not columns:
        raise EnglishError(f'Table "{table}" needs at least one value column.')
    names = [name for name, _ in columns]
    if len(names) != len(set(names)):
        raise EnglishError(f'Table "{table}" lists a column more than once.')

    end = start + 1
    while end < len(lines) and (not lines[end].strip() or lines[end][:1].isspace()):
        end += 1
    rows: dict[str, tuple[str, ...]] = {}
    for index in range(start + 1, end):
        raw = lines[index]
        if not raw.strip():
            continue
        if len(raw) - len(raw.lstrip()) != len(lines[start]) - len(lines[start].lstrip()) + 2:
            raise EnglishError(f'Rows in table "{table}" must be indented two spaces below the heading.')
        row = _ROW.fullmatch(raw)
        if not row:
            raise EnglishError(f'Expected a row ending in "gives ... ." in table "{table}": {raw.strip()}')
        row_key = " ".join(row[1].lower().split())
        domain_by_name = {value.casefold(): value for value in domain}
        if row_key not in domain_by_name:
            raise EnglishError(f'Unknown key "{row[1]}" in table "{table}"; it is not a {key_type}.')
        canonical = domain_by_name[row_key]
        if canonical.casefold() in rows:
            raise EnglishError(f'Table "{table}" lists key "{canonical}" more than once.')
        values = _value_parts(row[2])
        if len(values) != len(columns):
            raise EnglishError(f'Key "{canonical}" in table "{table}" has {len(values)} values; expected {len(columns)}.')
        rows[canonical.casefold()] = tuple(values)

    missing = [value for value in domain if value.casefold() not in rows]
    if missing:
        raise EnglishError(f'Table "{table}" is missing key(s): {', '.join(missing)}.')

    row_kind = _singular(table) + " row"
    fields = [(key, key_type), *columns]
    declaration = f'A {row_kind} is a record with ' + " and ".join(
        f'a {name} ({type_name})' for name, type_name in fields
    ) + "."
    choose_rows = []
    for enum_value in domain:
        values = rows[enum_value.casefold()]
        props = [f"whose {key} is {enum_value}"]
        props.extend(f"whose {name} is {value}" for (name, _), value in zip(columns, values))
        choose_rows.append(f"    For {enum_value}, use a {row_kind} " + " and ".join(props) + ".")
    article = "an" if key_type[0] in "aeiou" else "a"
    lookup = [f"To work out the {table} ({row_kind}) for {article} {key} ({key_type}):",
              f"  Choose the answer by the {key}:", *choose_rows]
    return end, [declaration, *lookup], row_kind


def lower(source: str) -> str:
    """Lower total enum-key tables to records and exhaustive lookup verbs."""
    lines = source.splitlines()
    enums = {}
    i = 0
    while i < len(lines):
        match = _ENUM.fullmatch(lines[i])
        if match:
            values = match[2].strip()
            end = i
            while not values.endswith(".") and end + 1 < len(lines) and lines[end + 1][:1].isspace():
                end += 1
                values += " " + lines[end].strip()
            if values.endswith("."):
                enums[" ".join(match[1].lower().split())] = _enum_values(values[:-1])
            i = end
        i += 1

    out = []
    i = 0
    while i < len(lines):
        match = _HEADER.fullmatch(lines[i])
        if not match:
            out.append(lines[i])
            i += 1
            continue
        end, replacement, _ = _parse_table(lines, i, match, enums)
        out.extend(replacement)
        i = end
    result = "\n".join(out)
    return result + ("\n" if source.endswith("\n") and result else "")
