"""Local indexed rows and closed ranges.

The forms are local to a file: a list declaration, one ``Each entry reads`` block, and an optional claim that
no two ranges overlap. They stand for ordinary records, lists and maps. The overlap check is made while the
rows are still literals, so a conflicting table is refused before the program runs.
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
_IS = re.compile(r"^\s*(?:A|An)\s+(.+?)\s+is\b", re.I)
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


def _row_pattern(written, fields, line):
    pattern = written.strip().removesuffix(":").strip()
    if len(pattern) >= 2 and pattern[0] == pattern[-1] == '"':
        pattern = pattern[1:-1]
    names = re.findall(r"\{([^{}]+)\}", pattern)
    if len(names) != len(set(n.lower() for n in names)):
        raise EnglishError("Each entry pattern must name every field once.", line)
    field_map = {name: type_ for name, type_, _ in fields}
    if len(names) != len(fields) or set(n.lower() for n in names) != set(field_map):
        raise EnglishError("Each entry pattern must name every record field exactly once.", line)
    pieces, cursor = [], 0
    for n in names:
        i = pattern.index("{" + n + "}", cursor)
        pieces.append(re.escape(pattern[cursor:i]))
        pieces.append(r'("(?:\\.|[^"\\])*")' if field_map[n.lower()] == "text" else r"(.+?)")
        cursor = i + len(n) + 2
    pieces.append(re.escape(pattern[cursor:]))
    return [n.lower() for n in names], field_map, re.compile("".join(pieces), re.I)


class Tables:
    """The indexed lists of one file and the closed ranges its records hold."""

    def __init__(self, lines):
        self.records, self.ranges, self.aliases, self.range_fields = {}, {}, {}, set()
        self.declared = {match[1].strip().lower() for line in lines if (match := _IS.match(line.text.strip()))}
        for line in lines:
            self._read_record(line)
        self.tables, self.dropped = {}, set()
        for number, line in enumerate(lines):
            listed = _LIST.match(line.text.strip())
            if not listed or line.children:
                continue
            plural, written_kind, key = (x.strip().lower() for x in listed.groups())
            kind = _singular_kind(written_kind, self.records, self.declared)
            entry = next((later for later in lines[number + 1:] if _ENTRY.match(later.text.strip())), None)
            if kind is None or entry is None:
                continue
            self.tables[id(line)] = dict(plural=plural, kind=kind, key=key, line=line,
                                         rows=self._rows(entry, plural, kind, key))
            self.dropped.add(id(entry))
        by_name = list(self.tables.values())
        for line in lines:
            if not line.text.strip().lower().startswith("for every pair called "):
                continue
            pair = _PAIR.fullmatch("\n".join(_written(line)))
            if pair:
                try:
                    _check_pairs(pair, by_name, self.records)
                except EnglishError as error:
                    error.line = line
                    raise
                self.dropped.add(id(line))

    def _read_record(self, line):
        text = line.text.strip()
        block = _KIND.match(text)
        single = None if block else _SINGLE_KIND.match(text)
        if not block and not single:
            return
        kind = (block or single).group(1).strip().lower()
        body = single.group(2) if single else " ".join(child.text.strip() for child in line.children)
        self.records[kind] = _fields(body.strip())
        for field, type_, _ in self.records[kind]:
            if type_.startswith("closed range of "):
                written = type_[len("closed range of "):].strip()
                element = self._element(written)
                self.aliases[written] = element
                self.ranges[element] = _range_kind(element)
                self.range_fields.add(field)

    def _element(self, written):
        return _singular_kind(written, self.records, self.declared) or written

    def _rows(self, entry, plural, kind, key):
        names, types, pattern = _row_pattern(_ENTRY.match(entry.text.strip())[1], self.records[kind], entry)
        rows, keys = [], set()
        for child, sentence in _rows_written(entry.children):
            written = sentence.removesuffix(".")
            found = pattern.fullmatch(written)
            if not found or child.children:
                raise EnglishError(f"This row isn't written as {_ENTRY.match(entry.text.strip())[1]}.", child,
                                   hint="Each part in braces is a value, and the other words stay as they are.")
            raw = {name: value.strip() for name, value in zip(names, found.groups())}
            try:
                row = {name: _literal_for(types[name], value, self.ranges) for name, value in raw.items()}
            except EnglishError as error:
                error.line = child
                raise
            for name, type_, _ in self.records[kind]:
                if type_.startswith("closed range of "):
                    low, high = re.fullmatch(r"(.+?)\s+through\s+(.+)", raw[name], re.I).groups()
                    number = r"\s*-?\d+(?:\.\d+)?\s*"
                    if re.fullmatch(number, low) and re.fullmatch(number, high) and Fraction(low) > Fraction(high):
                        raise EnglishError(f'"{raw[name]}" starts after it ends.', child, teach="comparison",
                                           hint=f"Put the smaller one first: {high.strip()} through {low.strip()}.")
                    span = self.ranges[self._element(type_[len("closed range of "):].strip())]
                    row[name] = (f"(a {span} whose lower endpoint is {low.strip()} "
                                 f"and whose upper endpoint is {high.strip()})")
            index = raw.get(key, "").lower()
            if index in keys:
                raise EnglishError(f"The {key} index for {plural} has duplicate keys.", child, teach="names")
            keys.add(index)
            row["\0raw"] = raw
            rows.append((row, child))
        return [dict(row, **{"\0line": child}) for row, child in rows]

    def declaration(self, line):
        """The sentences a record with ranges or an indexed list stands for, each with its line, or None."""
        if id(line) in self.dropped:
            return []
        table = self.tables.get(id(line))
        if table:
            return self._listed(table)
        text = line.text.strip()
        match = _KIND.match(text) or _SINGLE_KIND.match(text)
        fields = self.records.get(match[1].strip().lower(), ()) if match else ()
        spans = dict.fromkeys(self._element(type_[len("closed range of "):].strip())
                              for _, type_, _ in fields if type_.startswith("closed range of "))
        if not spans:
            return None
        sentences = [(f"A {self.ranges[element]} is a record with a lower endpoint ({element}) "
                      f"and an upper endpoint ({element}).", line) for element in spans]
        sentences.append((self._named(text), line))
        sentences += [("  " + self._named(child.text.strip()), child) for child in line.children]
        return sentences

    def _named(self, text):
        for written, element in self.aliases.items():
            text = re.sub(r"closed range of\s+" + re.escape(written) + r"\b", self.ranges[element], text, flags=re.I)
        return text

    def _listed(self, table):
        plural, kind, key, line = table["plural"], table["kind"], table["key"], table["line"]
        table_id = plural.replace(" ", "_")
        rows, index = f"rows_{table_id}", f"indexed_{table_id}"
        key_type = {field: type_ for field, type_, _ in self.records[kind]}.get(key, "text")
        sentences = [(f"Let {rows} be an empty list of {plural}.", line),
                     (f"Let {index} be an empty map from {key_type} to {kind}.", line)]
        for number, row in enumerate(table["rows"], 1):
            values = ", and ".join(f"whose {field} {'are' if several else 'is'} {row[field]}"
                                   for field, _, several in self.records[kind])
            stored, source = f"stored_{table_id}_{number}", row["\0line"]
            sentences += [(f"Let {stored} be {_article(kind)} {kind} {values}.", source),
                          (f"Add {stored} to {rows}.", source),
                          (f"Set the entry for {row[key]} in {index} to {stored}.", source)]
        return sentences

    def sentence(self, text):
        """`text` with its lookups in the indexed lists and its range tests written out."""
        for table in self.tables.values():
            table_id = table["plural"].replace(" ", "_")
            plural = re.escape(table["plural"])
            text = re.sub(r"\bthe\s+" + plural + r"\s+for\s+(.+?)(?=\s+or\s+else|[,.?])",
                          lambda m: f"the entry for {m.group(1)} in indexed_{table_id}", text, flags=re.I)
            text = re.sub(r"\bin\s+the\s+" + plural + r"\b", f"in rows_{table_id}", text, flags=re.I)
            text = re.sub(r"\bthe\s+" + plural + r"(?=\s+where\b)", f"rows_{table_id}", text, flags=re.I)
        if not self.ranges:
            return text

        def membership(m):
            range_expr = m.group(3).strip()
            field = re.search(r"([\w]+)\s*$", range_expr)
            if not field or field.group(1).lower() not in self.range_fields:
                return m.group(0)
            value = m.group(2).strip()
            return (f"{m.group(1)}{value} is at least {range_expr}'s lower endpoint "
                    f"and {value} is at most {range_expr}'s upper endpoint{m.group(4)}")

        return re.sub(
            r"((?:\bIf\s+|\bwhen\s+|\band\s+|\bor\s+)?)"
            r"([\w]+(?:\s+[\w]+)?(?:'s\s+[\w]+)?)\s+is in\s+([^\n.:,]+?)([.:?,])",
            membership, text, flags=re.I)


def _rows_written(children):
    parts = []
    for child in children:
        parts.append(child)
        if child.text.rstrip().endswith(".") or child is children[-1]:
            yield parts[0], " ".join(part.text.strip() for part in parts)
            parts = []


def _written(line):
    yield " " * line.indent + line.text.strip()
    for child in line.children:
        yield from _written(child)
