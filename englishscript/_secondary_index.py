import re

from ._expect_forms import map_code
from .lexer import EnglishError
from ._question_forms import _outside_quotes


_ROW_KIND = re.compile(
    r"^(?P<indent> *)A\s+(?P<name>[a-z][a-z ]*?)\s+is\s+a\s+whole\s+number\s+from\s+"
    r"(?P<low>-?\d+)\s+through\s+(?P<high>-?\d+)\.\s*$",
    re.IGNORECASE,
)
_TABLE = re.compile(
    r"^(?P<indent> *)The (?P<name>[a-z][a-z ]*?) give (?P<columns>.+?) for each row "
    r"\((?P<row_kind>[a-z][a-z ]*)\):\s*$",
    re.IGNORECASE,
)
_INDEX = re.compile(
    r"^(?P<indent> *)The (?P<name>[a-z][a-z ]*?) are also indexed by "
    r"(?P<column>[a-z][a-z ]*)\.\s*$",
    re.IGNORECASE,
)
_NAMED_INDEX = re.compile(
    r"^The (?P<alias>[a-z][a-z ]*?) indexes the (?P<name>[a-z][a-z ]*?) by (?P<column>[a-z][a-z ]*)\.\s*$",
    re.IGNORECASE,
)
_EACH_ROW = re.compile(
    r"^(?P<indent> *)For every (?P<item>[a-z][a-z ]*?) in the (?P<name>[a-z][a-z ]*?):\s*$",
    re.IGNORECASE,
)
_UPPER_BOUND = re.compile(r"\bthe upper bound of (?P<kind>[a-z][a-z ]*)\b", re.IGNORECASE)


_PLAIN_TABLE = re.compile(r"The (?P<name>[a-z][a-z ]*?) are (?P<columns>.+), in that order:", re.IGNORECASE)


def _columns(text, measures, line):
    parts = re.split(r",\s*|\s+and\s+", text)
    result = []
    for part in parts:
        match = re.fullmatch(r"\s*an?\s+([a-z][a-z ]*?)(?:\s+\(([^()]*)\))?\s*", part, re.IGNORECASE)
        if not match:
            raise EnglishError(f'Cannot read fact-table column "{part.strip()}".', line)
        name, kind = match.groups()
        name = " ".join(name.lower().split())
        kind = " ".join(kind.lower().split()) if kind else None
        if kind and kind not in {"text", "number", "whole number", "money", "percent", *measures}:
            result.append(f"{name} ({kind})")
        else:
            result.append(name)
    if not result:
        raise EnglishError("A secondary-indexed table needs at least one column.", line)
    return result


def _split_values(text):
    values = [""]
    for index, piece in enumerate(re.split(r'("(?:[^"\\]|\\.|"")*")', text.strip())):
        first, *rest = [piece] if index % 2 else re.split(r",\s*(?:and\s+)?|\s+and\s+", piece)
        values[-1] += first
        values += rest
    return [value.strip() for value in values]


def _column_names(text):
    return [
        re.sub(r"\s+\([^()]*\)$", "", part.strip()).lower()
        for part in re.split(r",\s*|\s+and\s+", text)
    ]


def _words(text):
    return " ".join(text.lower().split())


def _listed(columns):
    return f"{', '.join(columns[:-1])}{' and ' if len(columns) > 1 else ''}{columns[-1]}"


class Tables:
    """The tables of one file that have a row for every number of a range, and the indexes of its tables."""

    def __init__(self, lines, measures):
        self.measures = set(measures)
        self.kinds = {}
        self.rows = {}
        self.indexes = []
        self.loops = 0
        headed = set()
        for line in lines:
            text = line.text.strip()
            kind = _ROW_KIND.fullmatch(text)
            if kind:
                self.kinds[_words(kind["name"])] = (int(kind["low"]), int(kind["high"]))
            table = _TABLE.fullmatch(text) if line.children else None
            if table:
                self.rows[_words(table["name"])] = _words(table["row_kind"])
            plain = _PLAIN_TABLE.fullmatch(text) if line.children else None
            if table or plain:
                headed.add(_words((table or plain)["name"]))
            index = not line.children and (_INDEX.fullmatch(text) or _NAMED_INDEX.fullmatch(text))
            if index:
                self.indexes.append((line, _words(index["name"]), _words(index["column"]),
                                     _words(index.groupdict().get("alias") or "")))
        self.names = set(self.rows)
        self.secondary = []
        for line, table, column, alias in self.indexes:
            if table not in headed:
                raise EnglishError(f'The table "{table}" must be declared before it can be indexed.', line)
            name = alias or f"{table} {column} index"
            if name in self.names:
                raise EnglishError(f'The name "{name}" is already used for a table or index.', line)
            self.names.add(name)
            self.secondary.append((line, table, column, name))

    def declaration(self, line):
        """The sentences a table or an index stands for, each with the line it comes from, or None."""
        text = line.text.strip()
        if not line.children:
            return [] if any(line is written for written, *_ in self.secondary) else None
        header = _TABLE.fullmatch(text)
        if header:
            columns, rows = self._finite(line, header)
            sentences = [(f"The {_words(header['name'])} are {_listed(columns)}, in that order:", line)]
            sentences += [(f'  "{key}" has {" and ".join(values)}.', row) for key, values, row in rows]
            return sentences + self._indexes(line, _words(header["name"]), columns, rows)
        header = _PLAIN_TABLE.fullmatch(text)
        if not header or not any(table == _words(header["name"]) for _, table, _, _ in self.secondary):
            return None
        rows = []
        for child in line.children:
            row = re.fullmatch(r'"([^"]+)" has (.+)\.', child.text.strip())
            if row:
                rows.append((row[1], _split_values(row[2]), child))
        sentences = [(text, line), *((f"  {child.text.strip()}", child) for child in line.children)]
        return sentences + self._indexes(line, _words(header["name"]), _column_names(header["columns"]), rows,
                                         header["columns"])

    def _finite(self, line, header):
        name, row_kind = _words(header["name"]), _words(header["row_kind"])
        columns = _columns(header["columns"], self.measures, line)
        if row_kind not in self.kinds:
            raise EnglishError(f'The row kind "{row_kind}" needs a finite whole-number range declaration.', line)
        low, high = self.kinds[row_kind]
        if low < 0 or high < low or high - low > 10000:
            raise EnglishError(f"The bounds for {row_kind} must be a finite, nonnegative whole-number range.", line)
        rows = []
        for child in line.children:
            row = re.fullmatch(r"(\d+)\s+gives\s+(.+?)\.", child.text.strip())
            if not row or child.children:
                raise EnglishError(
                    f'The {name} table has a row that does not start with a whole-number row key and "gives".', child)
            values = _split_values(row[2])
            if len(values) != len(columns):
                raise EnglishError(f"The row {row[1]} gives {len(values)} values for {len(columns)} columns.", child)
            rows.append((row[1], values, child))
        row_keys = {int(key) for key, _, _ in rows}
        expected = set(range(low, high + 1))
        if row_keys != expected:
            missing = sorted(expected - row_keys)
            detail = (f"missing row {missing[0]}" if missing
                      else f"row {sorted(row_keys - expected)[0]} is outside the declared range")
            raise EnglishError(f"The {name} table does not cover its {row_kind} range: {detail}.", line)
        return columns, rows

    def _indexes(self, line, table, columns, rows, heading=None):
        names = _column_names(heading or ", ".join(columns))
        sentences = []
        for written, indexed, column, name in self.secondary:
            if indexed != table:
                continue
            if column not in names:
                raise EnglishError(f'The "{column}" column is not declared in the {table} table.', written)
            position = names.index(column)
            sentences.append((f"The {name} are {heading or _listed(columns)}, in that order:", line))
            for _, values, row in rows:
                key = values[position]
                key = key if key.startswith('"') else f'"{key}"'
                sentences.append((f'  {key} has {" and ".join(values)}.', row))
        return sentences

    def every(self, text):
        """The sentences "For every ... in the ...:" stands for, ahead of its body, or None."""
        found = _EACH_ROW.fullmatch(text)
        table = _words(found["name"]) if found else None
        if table not in self.rows:
            return None
        low, high = self.kinds[self.rows[table]]
        item = _words(found["item"])
        self.loops += 1
        key, keys = f"finite_row_key_{self.loops}", f"finite_row_keys_{self.loops}"
        return [f"Let {keys} be a list of {', '.join(f'\"{n}\"' for n in range(low, high + 1))}.",
                f"For each {key} in {keys}:",
                f'  Let {item} be the {table} for {key} or else fail because "Missing row in {table}.".']

    def sentence(self, text):
        """`text` with the upper bounds and table lookups it names written out."""
        def upper_bound(match):
            kind = _words(match["kind"])
            return str(self.kinds[kind][1]) if kind in self.kinds else match[0]

        if self.kinds:
            text = map_code(text, lambda code: _UPPER_BOUND.sub(upper_bound, code))
        for _, table, column, name in self.secondary:
            phrase = re.compile(
                rf"\bthe {re.escape(table)} by {re.escape(column)} for "
                rf"(?P<key>the [a-z][a-z ]*?)(?=\s+or\s+else|[.,;:]|$)",
                re.IGNORECASE,
            )
            text = _outside_quotes(text, lambda code: phrase.sub(
                lambda match: f'the {name} for "{{{match["key"]}}}"', code))
        if self.names:
            names = "|".join(re.escape(name) for name in sorted(self.names, key=lambda name: (-len(name), name)))
            primary = re.compile(
                rf"\bthe (?P<table>{names}) for (?P<key>[^\n.,;]+?)(?=\s+or\s+else|[.,;:]|$)",
                re.IGNORECASE,
            )
            text = _outside_quotes(text, lambda code: primary.sub(
                lambda match: f'the {match["table"]} for "{{{match["key"].strip()}}}"', code))
        return text
