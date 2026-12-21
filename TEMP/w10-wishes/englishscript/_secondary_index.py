import re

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


def _columns(text, measures):
    parts = re.split(r",\s*|\s+and\s+", text)
    result = []
    for part in parts:
        match = re.fullmatch(r"\s*an?\s+([a-z][a-z ]*?)(?:\s+\(([^()]*)\))?\s*", part, re.IGNORECASE)
        if not match:
            raise EnglishError(f'Cannot read fact-table column "{part.strip()}".')
        name, kind = match.groups()
        name = " ".join(name.lower().split())
        kind = " ".join(kind.lower().split()) if kind else None
        if kind and kind not in {"text", "number", "whole number", "money", "percent", *measures}:
            result.append(f"{name} ({kind})")
        else:
            result.append(name)
    if not result:
        raise EnglishError("A secondary-indexed table needs at least one column.")
    return result


def _split_values(text):
    return [value.strip() for value in re.split(r",\s*|\s+and\s+", text.strip())]


def _column_names(text):
    return [
        re.sub(r"\s+\([^()]*\)$", "", part.strip()).lower()
        for part in re.split(r",\s*|\s+and\s+", text)
    ]


def _lower_table(name, columns, lines):
    heading = f"The {name} are {', '.join(columns[:-1])}{' and ' if len(columns) > 1 else ''}{columns[-1]}, in that order:"
    table_lines = [heading]
    rows = []
    for line in lines:
        match = re.fullmatch(r'\s*(\d+)\s+gives\s+(.+?)\.\s*', line)
        if not match:
            table_lines.append(line)
            continue
        key, payload = match.groups()
        values = _split_values(payload)
        if len(values) != len(columns):
            raise EnglishError(f'The row {key} gives {len(values)} values for {len(columns)} columns.')
        row = f'  "{key}" has {" and ".join(values)}.'
        rows.append((key, values, row))
        table_lines.append(row)
    if len(rows) != len(lines):
        raise EnglishError(f'The {name} table has a row that does not start with a whole-number row key and "gives".')
    return table_lines, rows


def lower(source: str, declarations="") -> str:
    """Lower finite row-keyed tables and declared secondary fact-table indexes."""
    lines = source.splitlines()
    from ._amount_forms import codes
    measures = {name.casefold() for name in codes(declarations or source)}
    kinds = {}
    for line in lines:
        match = _ROW_KIND.fullmatch(line)
        if match:
            low, high = int(match["low"]), int(match["high"])
            kinds[" ".join(match["name"].lower().split())] = (low, high)

    output = []
    indexes = []
    table_kinds = {}
    generated_binder = 0
    i = 0
    while i < len(lines):
        table_match = _TABLE.fullmatch(lines[i])
        if not table_match:
            index_match = _INDEX.fullmatch(lines[i]) or _NAMED_INDEX.fullmatch(lines[i])
            if index_match:
                alias = index_match.groupdict().get("alias")
                indexes.append((" ".join(index_match["name"].lower().split()),
                                " ".join(index_match["column"].lower().split()),
                                " ".join(alias.lower().split()) if alias else None))
                i += 1
                continue
            row_kind_match = _ROW_KIND.fullmatch(lines[i])
            if row_kind_match and any(
                table and table["row_kind"].lower() == row_kind_match["name"].lower()
                for table in (_TABLE.fullmatch(line) for line in lines)
            ):
                output.append(
                    f'{row_kind_match["indent"]}A {row_kind_match["name"]} is a whole number between '
                    f'{row_kind_match["low"]} and {row_kind_match["high"]}.'
                )
                i += 1
                continue
            each_match = _EACH_ROW.fullmatch(lines[i])
            if each_match:
                name = " ".join(each_match["name"].lower().split())
                row_kind = table_kinds.get(name)
                if row_kind is None:
                    output.append(lines[i])
                else:
                    low, high = kinds[row_kind]
                    item = " ".join(each_match["item"].lower().split())
                    table = " ".join(name.split())
                    generated_binder += 1
                    var = f"finite_row_key_{generated_binder}"
                    row_values = f"finite_rows_{generated_binder}"
                    values = ", ".join(str(n) for n in range(low, high + 1))
                    output.append(f'{each_match["indent"]}Let {row_values} be a list of {values}.')
                    output.append(f'{each_match["indent"]}For each {var} in {row_values}:')
                    output.append(
                        f'{each_match["indent"]}  Let {item} be the {table} for "{{{var}}}" '
                        f'or else fail because "Missing row in {table}.".'
                    )
                i += 1
                continue
            output.append(lines[i])
            i += 1
            continue

        name = " ".join(table_match["name"].lower().split())
        columns = _columns(table_match["columns"], measures)
        row_kind = " ".join(table_match["row_kind"].lower().split())
        if row_kind not in kinds:
            raise EnglishError(f'The row kind "{row_kind}" needs a finite whole-number range declaration.')
        low, high = kinds[row_kind]
        if low < 0 or high < low or high - low > 10000:
            raise EnglishError(f'The bounds for {row_kind} must be a finite, nonnegative whole-number range.')
        block_indent = len(table_match["indent"])
        j = i + 1
        row_lines = []
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > block_indent):
            if lines[j].strip():
                row_lines.append(lines[j])
            j += 1
        table_lines, rows = _lower_table(name, columns, row_lines)
        row_keys = {int(key) for key, _, _ in rows}
        expected_keys = set(range(low, high + 1))
        if row_keys != expected_keys:
            missing = sorted(expected_keys - row_keys)
            extra = sorted(row_keys - expected_keys)
            detail = f'missing row {missing[0]}' if missing else f'row {extra[0]} is outside the declared range'
            raise EnglishError(f'The {name} table does not cover its {row_kind} range: {detail}.')
        table_kinds[name] = row_kind
        output.extend(table_lines)
        i = j

    resolved = []
    for line in output:
        resolved.append(_UPPER_BOUND.sub(
            lambda match: str(kinds.get(" ".join(match["kind"].lower().split()), (0, None))[1])
            if " ".join(match["kind"].lower().split()) in kinds else match[0],
            line,
        ))
    output = resolved

    generated = []
    secondary_names = []
    lookup_names = set(table_kinds)
    for table_name, column, alias in indexes:
        table = next((
            (idx, found_name, found_columns, data)
            for idx, found_name, found_columns, data in _find_lowered_tables(output)
            if found_name == table_name
        ), None)
        if table is None:
            raise EnglishError(f'The table "{table_name}" must be declared before it can be indexed.')
        idx, _, columns, data = table
        if column not in columns:
            raise EnglishError(f'The "{column}" column is not declared in the {table_name} table.')
        position = columns.index(column)
        secondary_name = alias or f"{table_name} {column} index"
        if secondary_name in lookup_names:
            raise EnglishError(f'The name "{secondary_name}" is already used for a table or index.')
        lookup_names.add(secondary_name)
        secondary_names.append((table_name, column, secondary_name))
        table_lines = [
            next(line for line in output[idx:]
                 if re.fullmatch(rf'The {re.escape(table_name)} are .+, in that order:', line))
        ]
        heading_columns = re.fullmatch(r'The .+ are (.+), in that order:', table_lines[0])[1]
        secondary = [f'The {secondary_name} are {heading_columns}, in that order:']
        for _, values in data:
            key = values[position]
            if not key.startswith('"'):
                key = f'"{key}"'
            secondary.append(f'  {key} has {" and ".join(values)}.')
        end = idx + 1
        while end < len(output) and (not output[end].strip() or output[end].startswith("  ")):
            end += 1
        generated.append((end, secondary))

    for position, secondary in sorted(generated, reverse=True):
        output[position:position] = secondary

    for table_name, column, secondary_name in secondary_names:
        phrase = re.compile(
            rf"\bthe {re.escape(table_name)} by {re.escape(column)} for "
            rf"(?P<key>the [a-z][a-z ]*?)(?=\s+or\s+else|[.,;:]|$)",
            re.IGNORECASE,
        )
        output = [_outside_quotes(line, lambda text: phrase.sub(
            lambda match: f'the {secondary_name} for "{{{match["key"]}}}"', text
        )) for line in output]

    table_names = sorted(lookup_names, key=lambda name: (-len(name), name))
    if table_names:
        names = "|".join(re.escape(name) for name in table_names)
        primary = re.compile(
            rf"\bthe (?P<table>{names}) for (?P<key>[^\n.,;]+?)(?=\s+or\s+else|[.,;:]|$)",
            re.IGNORECASE,
        )
        output = [_outside_quotes(line, lambda text: primary.sub(
            lambda match: f'the {match["table"]} for "{{{match["key"].strip()}}}"', text
        )) for line in output]

    return "\n".join(output) + ("\n" if source.endswith("\n") else "")


def _find_lowered_tables(lines):
    i = 0
    while i < len(lines):
        match = re.fullmatch(r'The ([a-z][a-z ]*?) are (.+), in that order:', lines[i], re.IGNORECASE)
        if not match:
            i += 1
            continue
        name = " ".join(match[1].lower().split())
        columns = _column_names(match[2])
        j = i + 1
        data = []
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith("  ")):
            row = re.fullmatch(r'\s*"([^"]+)" has (.+)\.\s*', lines[j])
            if row:
                data.append((row[1], _split_values(row[2])))
            elif lines[j].strip():
                break
            j += 1
        yield i, name, columns, data
        i = j
