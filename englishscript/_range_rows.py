"""Small source-to-source lowering for local indexed rows and closed ranges.

The surface forms in this module are intentionally local: a list declaration,
one ``Each entry reads`` block, and an optional pairwise range-disjointness
claim.  They lower to ordinary EnglishScript records, lists, and maps.  The
lowerer performs the finite disjointness check while the row literals are
still available, so a conflicting table is rejected before compilation.
"""
from __future__ import annotations

import re
from fractions import Fraction

from .lexer import EnglishError


_FIELD = re.compile(r"\b(a|an|some)\s+(.+?)\s+\(([^()]*)\)", re.I)
_KIND = re.compile(r"^\s*(?:A|An)\s+(.+?)\s+is a record with\s*:\s*$", re.I)
_SINGLE_KIND = re.compile(r"^\s*(?:A|An)\s+(.+?)\s+is a record with\s+(.+?)\.\s*$", re.I)
_LIST = re.compile(r"^\s*The\s+(.+?)\s+are a list of\s+(.+?)\s+indexed by\s+(.+?)\.\s*$", re.I)
_ENTRY = re.compile(r"^\s*Each entry reads\s+(.+?)\s*:\s*$", re.I)
_PAIR = re.compile(
    r"^For every pair called (?P<left>[\w ]+) and (?P<right>[\w ]+) in (?:the )?(?P<table>[\w ]+):[ \t]*\n"
    r"(?:  If the (?P=left)'s (?P<group>[\w ]+) is the (?P=right)'s (?P=group):[ \t]*\n)?"
    r"(?(group)    |  )Expect the (?P=left)'s (?P<band>[\w ]+) not to overlap the (?P=right)'s (?P=band)\.[ \t]*$",
    re.I | re.M,
)


def _check_pairs(pair, tables, records):
    left, right, plural, partition, field = pair.groups()
    table = next((t for t in tables if t["plural"] == plural.casefold()), None)
    if table is None or left.casefold() == right.casefold():
        raise EnglishError("A pair requires two distinct names and a declared table.")
    fields = {name: kind for name, kind, _ in records[table["kind"]]}
    field = field.casefold()
    partition = partition.casefold() if partition else None
    if partition and partition not in fields:
        raise EnglishError(f'Unknown grouping field "{partition}" in {plural}.')
    if not fields.get(field, "").startswith("closed range of "):
        raise EnglishError(f'Expected a closed range named "{field}" in {plural}.')
    seen = {}
    for row in table["rows"]:
        raw = row["\0raw"]
        group = raw[partition].strip() if partition else ""
        if not group.startswith('"'):
            group = group.casefold()
            if re.fullmatch(r"-?\d+(?:\.\d+)?", group):
                group = Fraction(group)
        match = re.fullmatch(r"(-?\d+(?:\.\d+)?)\s+through\s+(-?\d+(?:\.\d+)?)", raw[field].strip())
        if not match:
            raise EnglishError("Checking disjoint ranges requires literal numeric endpoints.")
        low, high = map(Fraction, match.groups())
        key = raw[table["key"]]
        for earlier_low, earlier_high, earlier_key in seen.setdefault(group, []):
            if low <= earlier_high and earlier_low <= high:
                raise EnglishError(f"The {field} ranges for {earlier_key} and {key} overlap at {max(earlier_low, low)}.",
                                   stage="compile", teach="comparison")
        seen[group].append((low, high, key))


def _fields(block: str):
    fields = []
    for m in _FIELD.finditer(block):
        article = m.group(1).strip().lower()
        name = m.group(2).strip().lower()
        type_ = m.group(3).strip().lower()
        fields.append((name, type_, article == "some"))
    return fields


def _quoted(s: str) -> str:
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _range_kind(element: str) -> str:
    return ("numeric span" if element == "number" else f"{element} span")


def _article(kind: str) -> str:
    return "an" if kind[:1].lower() in "aeiou" else "a"


def _singular_kind(written: str, records: dict[str, list], declared=()) -> str | None:
    written = written.strip().lower()
    if written in records:
        return written
    for kind in (*records, *declared):
        plural = kind[:-1] + "ies" if kind.endswith("y") else kind + "s"
        if plural == written:
            return kind
    return None


def _literal_for(type_: str, value: str, ranges: dict[str, tuple[str, str]]) -> str:
    value = value.strip()
    if type_.startswith("closed range of "):
        if not re.fullmatch(r"(.+?)\s+through\s+(.+)", value, re.I):
            raise EnglishError(f'A value for a closed range must read "first through last": {value}')
        return value
    if type_ == "text":
        if len(value) >= 2 and value[0] == value[-1] == '"':
            return value
        return _quoted(value)
    return value


def _parse_rows(source: str, pattern: str, fields, plural: str, ranges):
    names = re.findall(r"\{([^{}]+)\}", pattern)
    if len(names) != len(set(n.lower() for n in names)):
        raise EnglishError("Each entry pattern must name every field once.")
    field_map = {name: type_ for name, type_, _ in fields}
    if len(names) != len(fields) or set(n.lower() for n in names) != set(field_map):
        raise EnglishError("Each entry pattern must name every record field exactly once.")
    pieces, cursor = [], 0
    for n in names:
        i = pattern.index("{" + n + "}", cursor)
        pieces.append(re.escape(pattern[cursor:i]))
        t = field_map[n.lower()]
        pieces.append(r'("(?:\\.|[^"\\])*")' if t == "text" else r"(.+?)")
        cursor = i + len(n) + 2
    pieces.append(re.escape(pattern[cursor:]))
    row_re = re.compile("^" + "".join(pieces) + "$", re.I)
    lines = source.splitlines()
    rows, consumed = [], set()
    i = 0
    while i < len(lines):
        if lines[i].strip() and lines[i][:1].isspace():
            raw = lines[i].strip()
            j = i + 1
            while not raw.rstrip().endswith(".") and j < len(lines):
                raw += " " + lines[j].strip()
                j += 1
            if raw.endswith("."):
                raw = raw[:-1]
            m = row_re.fullmatch(raw)
            if m:
                vals = [x.strip() for x in m.groups()]
                row = {n.lower(): _literal_for(field_map[n.lower()], v, ranges) for n, v in zip(names, vals)}
                row["\0raw"] = {n.lower(): v for n, v in zip(names, vals)}
                rows.append(row)
                consumed.update(range(i, j))
                i = j - 1
        i += 1
    return rows, consumed


def lower(source: str) -> str:
    """Lower local indexed record tables and closed-range row patterns.

    Unrecognized text passes through unchanged.  The transform is generic in
    the record, fields, index key and range element type.
    """
    lines = source.splitlines()
    records: dict[str, list[tuple[str, str]]] = {}
    ranges: dict[str, tuple[str, str]] = {}
    range_aliases: dict[str, str] = {}
    record_blocks = {}
    declared_types = set()
    for line in lines:
        m = re.match(r"^\s*(?:A|An)\s+(.+?)\s+is\b", line, re.I)
        if m:
            declared_types.add(m.group(1).strip().lower())
    range_fields = set()
    i = 0
    while i < len(lines):
        m = _KIND.match(lines[i])
        single = _SINGLE_KIND.match(lines[i]) if not m else None
        if not m and not single:
            i += 1
            continue
        kind = (m or single).group(1).strip().lower()
        if single:
            block = single.group(2).strip()
            record_blocks[kind] = (i, i + 1, block)
            flds = _fields(block)
            records[kind] = flds
            for field, type_, _ in flds:
                if type_.startswith("closed range of "):
                    original_element = type_[len("closed range of "):].strip()
                    element = _singular_kind(original_element, records, declared_types) or original_element
                    range_aliases[original_element] = element
                    range_name = _range_kind(element)
                    ranges[element] = (range_name, range_name)
                    range_fields.add(field)
            i += 1
            continue
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or lines[j][:1].isspace()):
            j += 1
        block = " ".join(x.strip() for x in lines[i + 1:j] if x.strip())
        record_blocks[kind] = (i, j, block)
        flds = _fields(block)
        records[kind] = flds
        for field, type_, _ in flds:
            if type_.startswith("closed range of "):
                original_element = type_[len("closed range of "):].strip()
                element = _singular_kind(original_element, records, declared_types) or original_element
                range_aliases[original_element] = element
                range_name = _range_kind(element)
                ranges[element] = (range_name, range_name)
                range_fields.add(field)
        i = j

    tables = []
    for line_no, line in enumerate(lines):
        lm = _LIST.match(line)
        if not lm:
            continue
        plural, written_kind, key = (x.strip().lower() for x in lm.groups())
        km = _singular_kind(written_kind, records, declared_types)
        if km is None:
            continue
        entry_i = next((j for j in range(line_no + 1, len(lines)) if _ENTRY.match(lines[j])), None)
        if entry_i is None:
            continue
        pm = _ENTRY.match(lines[entry_i])
        pattern = pm.group(1).strip()
        while not pattern.endswith('"') and entry_i + 1 < len(lines):
            entry_i += 1
            pattern += " " + lines[entry_i].strip()
        pattern = pattern.rstrip().removesuffix(":").strip()
        if len(pattern) >= 2 and pattern[0] == pattern[-1] == '"':
            pattern = pattern[1:-1]
        rows, consumed = _parse_rows("\n".join(lines[entry_i + 1:]), pattern,
                                     records[km], plural, ranges)
        consumed = {entry_i + 1 + idx for idx in consumed}
        for row in rows:
            for f, t, _ in records[km]:
                if t.startswith("closed range of "):
                    inner = t[len("closed range of "):].strip()
                    inner = _singular_kind(inner, records, declared_types) or inner
                    raw = row["\0raw"][f]
                    a, b = re.fullmatch(r"(.+?)\s+through\s+(.+)", raw, re.I).groups()
                    numeric = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*", a) and re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*", b)
                    if numeric and Fraction(a) > Fraction(b):
                        raise EnglishError(f"A closed range must start at or before it ends: {raw}.", stage="compile", teach="comparison")
                    row[f] = (f"(a {ranges[inner][0]} whose lower endpoint is {a.strip()} "
                              f"and whose upper endpoint is {b.strip()})")
        if any(row["\0raw"].get(key.lower(), "").strip().lower() == other["\0raw"].get(key.lower(), "").strip().lower()
               for n, row in enumerate(rows) for other in rows[n + 1:]):
            raise EnglishError(f"The {key} index for {plural} has duplicate keys.", stage="compile", teach="names")
        tables.append(dict(plural=plural, kind=km, key=key, pattern_line=line_no,
                           entry_start=next(j for j in range(line_no + 1, len(lines)) if _ENTRY.match(lines[j])),
                           rows=rows, row_indices=consumed, entry_i=entry_i))

    replaced = set()
    for pair in _PAIR.finditer(source):
        _check_pairs(pair, tables, records)
        pair_first_line = source[:pair.start()].count("\n")
        pair_last_line = source[:pair.end()].count("\n")
        replaced.update(range(pair_first_line, pair_last_line + 1))
    for table in tables:
        replaced.add(table["entry_start"])
        replaced.update(table["row_indices"])
        for idx in range(table["pattern_line"] + 1, table["entry_start"]):
            if idx > table["pattern_line"] and lines[idx].strip() and not lines[idx][:1].isspace():
                break
            replaced.add(idx)
    out = []
    for i, line in enumerate(lines):
        if i in replaced:
            continue
        lm = _LIST.match(line)
        if lm and any(t["pattern_line"] == i for t in tables):
            plural, written_kind, key = (x.strip().lower() for x in lm.groups())
            kind = _singular_kind(written_kind, records, declared_types)
            table_id = plural.replace(' ', '_')
            list_name = f"rows_{table_id}"
            index_name = f"indexed_{plural.replace(' ', '_')}"
            out.append(f"Let {list_name} be an empty list of {plural}.")
            key_type = {field: type_ for field, type_, _ in records[kind]}.get(key, "text")
            out.append(f"Let {index_name} be an empty map from {key_type} to {kind}.")
            table = next(t for t in tables if t["pattern_line"] == i)
            for n, row in enumerate(table["rows"], 1):
                values = [f"whose {field} {'are' if plural_field else 'is'} {row[field]}"
                          for field, _, plural_field in records[kind]]
                init = ", and ".join(values)
                var = f"stored_{table_id}_{n}"
                out.append(f"Let {var} be {_article(kind)} {kind} {init}.")
                out.append(f"Add {var} to {list_name}.")
                out.append(f"Set the entry for {row[key]} in {index_name} to {var}.")
            continue
        kind_match = _KIND.match(line) or _SINGLE_KIND.match(line)
        if kind_match:
            kind = kind_match.group(1).strip().lower()
            used_ranges = [
                _singular_kind(type_[len("closed range of "):].strip(), records, declared_types)
                or type_[len("closed range of "):].strip()
                for _, type_, _ in records.get(kind, ())
                if type_.startswith("closed range of ")
            ]
            for element in dict.fromkeys(used_ranges):
                range_name = ranges[element][0]
                out.append(f"A {range_name} is a record with a lower endpoint ({element}) and an upper endpoint ({element}).")
        new_line = line
        for original_element, element in range_aliases.items():
            name = ranges[element][0]
            new_line = re.sub(r"closed range of\s+" + re.escape(original_element) + r"\b", name, new_line, flags=re.I)
        out.append(new_line)
    result = "\n".join(out)
    for table in tables:
        index_name = f"indexed_{table['plural'].replace(' ', '_')}"
        list_name = f"rows_{table['plural'].replace(' ', '_')}"
        result = re.sub(r"\bthe\s+" + re.escape(table["plural"]) + r"\s+for\s+(.+?)(?=\s+or\s+else|[,.?])",
                        lambda m: f"the entry for {m.group(1)} in {index_name}", result, flags=re.I)
        result = re.sub(r"\bin\s+the\s+" + re.escape(table["plural"]) + r"\b",
                        f"in {list_name}", result, flags=re.I)
        result = re.sub(r"\bthe\s+" + re.escape(table["plural"]) + r"(?=\s+where\b)",
                        list_name, result, flags=re.I)
    if ranges:
        def lower_membership(m):
            range_expr = m.group(3).strip()
            field = re.search(r"([\w]+)\s*$", range_expr)
            if not field or field.group(1).lower() not in range_fields:
                return m.group(0)
            value = m.group(2).strip()
            return (f"{m.group(1)}{value} is at least {range_expr}'s lower endpoint "
                    f"and {value} is at most {range_expr}'s upper endpoint{m.group(4)}")

        result = re.sub(
            r"((?:\bIf\s+|\bwhen\s+|\band\s+|\bor\s+)?)"
            r"([\w]+(?:\s+[\w]+)?(?:'s\s+[\w]+)?)\s+is in\s+([^\n.:,]+?)([.:?,])",
            lower_membership,
            result,
            flags=re.I,
        )
    return result + ("\n" if source.endswith("\n") else "")
