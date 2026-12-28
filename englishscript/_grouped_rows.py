from __future__ import annotations

import re

from ._expect_forms import map_code


_HEADER = re.compile(
    r"^The (?P<table>[\w ]+?) give (?P<low>\d+) to (?P<high>\d+) "
    r"(?P<plural>[\w ]+?) in order for a (?P<key>[\w ]+?) \((?P<key_type>text|number)\):$",
    re.IGNORECASE,
)
_FIELD = re.compile(r"\{([a-zA-Z][\w ]*)\}")


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def _singular(plural: str) -> str:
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


def _pattern_regex(pattern: str):
    fields = []
    out = []
    pos = 0
    for match in _FIELD.finditer(pattern):
        literal = pattern[pos:match.start()]
        out.append(re.escape(literal))
        field = " ".join(match.group(1).lower().split())
        if field in fields:
            raise ValueError(f'Grouped row pattern lists the "{field}" field more than once.')
        fields.append(field)
        out.append(r'(?P<F%d>"(?:[^"\\]|\\.|"")*"|-?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)' % (len(fields) - 1))
        pos = match.end()
    out.append(re.escape(pattern[pos:]))
    if not fields:
        raise ValueError('A grouped row pattern needs at least one field in braces.')
    regex = re.compile("^" + "".join(out) + "$", re.IGNORECASE)
    return fields, regex


def _grouped_block(lines: list[str], start: int, header: re.Match):
    header_indent = _indent(lines[start])
    block_end = start + 1
    while block_end < len(lines):
        line = lines[block_end]
        if line.strip() and _indent(line) <= header_indent:
            break
        block_end += 1
    children = [i for i in range(start + 1, block_end) if lines[i].strip()]
    if not children:
        raise ValueError(f'Grouped table "{header.group("table")}" has no row pattern or groups.')
    pattern_line = children[0]
    pattern_match = re.fullmatch(r'Each entry reads ("(?:[^"\\]|\\.|"")*")\.', lines[pattern_line].strip(), re.IGNORECASE)
    if _indent(lines[pattern_line]) != header_indent + 2 or not pattern_match:
        raise ValueError('A grouped table starts with an indented "Each entry reads ..." pattern.')
    pattern_text = pattern_match.group(1)[1:-1].replace('""', '"')
    fields, row_regex = _pattern_regex(pattern_text)
    plural = " ".join(header.group("plural").lower().split())
    singular = _singular(plural)
    row_kind = f"{singular} row"
    row_plural = f"{row_kind}s"
    key = " ".join(header.group("key").lower().split())
    table = " ".join(header.group("table").lower().split())
    low, high = int(header.group("low")), int(header.group("high"))
    if low < 1 or high < low:
        raise ValueError(f'Grouped table bounds must satisfy 1 <= minimum <= maximum; got {low} to {high}.')
    field_types = {}
    groups = []
    seen_keys = set()
    row_index = 0
    i = 1
    while i < len(children):
        line_index = children[i]
        group_line = lines[line_index].strip()
        group_indent = _indent(lines[line_index])
        match = re.fullmatch(r'For ("(?:[^"\\]|\\.|"")*"|-?(?:\d+(?:\.\d+)?)):', group_line, re.IGNORECASE)
        if group_indent != header_indent + 2 or not match:
            raise ValueError(f'Expected a "For <key>:" group in grouped table "{table}".')
        raw_key = match.group(1)
        if header.group("key_type").lower() == "text":
            if not raw_key.startswith('"'):
                raise ValueError(f'The key for grouped table "{table}" must be quoted text.')
            key_value = raw_key[1:-1].replace('""', '"')
            key_literal = raw_key
        else:
            if raw_key.startswith('"'):
                raise ValueError(f'The key for grouped table "{table}" must be a number.')
            key_value, key_literal = float(raw_key) if "." in raw_key else int(raw_key), raw_key
        if key_value in seen_keys:
            raise ValueError(f'Grouped table "{table}" lists key {raw_key} more than once.')
        seen_keys.add(key_value)
        i += 1
        rows = []
        while i < len(children) and _indent(lines[children[i]]) > group_indent:
            row_line = lines[children[i]].strip()
            if not row_line.endswith("."):
                raise ValueError(f'Grouped row in "{table}" must end with a period: {row_line}')
            row_text = row_line[:-1]
            parsed = row_regex.fullmatch(row_text)
            if not parsed:
                raise ValueError(f'Grouped row does not match its declared pattern in "{table}": {row_line}')
            vals = {field: parsed.group(f"F{n}") for n, field in enumerate(fields)}
            for field, value in vals.items():
                field_type = "text" if value.startswith('"') else "number"
                if field in field_types and field_types[field] != field_type:
                    raise ValueError(f'Grouped field "{field}" changes type in table "{table}".')
                field_types[field] = field_type
            row_index += 1
            object_name = f'"{table} row {row_index}"'
            props = [f'whose {key} is {key_literal}']
            props.extend(f'whose {field} is {vals[field]}' for field in fields)
            rows.append(f'There is a new {row_kind} called {object_name} ' + " and ".join(props) + ".")
            i += 1
        count = len(rows)
        if not low <= count <= high:
            raise ValueError(f'Grouped table "{table}" key {raw_key} has {count} rows; expected {low} to {high}.')
        groups.extend(rows)
    kind_fields = [f'a {key} ({header.group("key_type").lower()})']
    kind_fields.extend(f'a {field} ({field_types[field]})' for field in fields)
    declaration = f'A {row_kind} has ' + " and ".join(kind_fields) + "."
    return block_end, [declaration, *groups], (table, row_plural, row_kind, key)


def lower(source: str) -> str:
    """Lower bounded, ordered grouped record tables to ordinary kind instances."""
    lines = source.splitlines()
    lowered = []
    lookups = []
    i = 0
    while i < len(lines):
        match = _HEADER.fullmatch(lines[i].strip())
        if match:
            end, replacement, lookup = _grouped_block(lines, i, match)
            lowered.extend(replacement)
            lookups.append(lookup)
            i = end
            continue
        lowered.append(lines[i])
        i += 1
    text = "\n".join(lowered)
    for table, plural, row_kind, key in lookups:
        singular = row_kind.removesuffix(" row")
        lookup_pattern = re.compile(
            rf'(?im)^(?P<indent> *)Let the (?P<name>.+?) be the {re.escape(table)} for (?P<key_expr>.+?) '
            rf'or else fail because (?P<reason>"(?:[^"\\]|\\.|"")*")\.$'
        )
        def expand(match):
            indent = match.group("indent")
            key_expr = match.group("key_expr")
            query = f'all {plural} whose {key} is {key_expr}'
            return (f'{indent}If there is no {row_kind} whose {key} is {key_expr}:\n'
                    f'{indent}  Fail because {match.group("reason")}.\n'
                    f'{indent}Let the {match.group("name")} be {query}.')
        text = lookup_pattern.sub(expand, text)
        text = map_code(text, lambda code: re.sub(
            rf'(?i)\beach {re.escape(singular)}\b', f'each {row_kind}', code))
    return text + ("\n" if source.endswith("\n") and text else "")
