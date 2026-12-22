from __future__ import annotations

"""Lower opt-in mathematical comprehensions to the English forms they stand for."""

import re
from difflib import SequenceMatcher

from .lexer import EnglishError
from ._source_map import SourceMap, SourceSpan


_NAME = r"[A-Za-z][A-Za-z0-9 _'-]*"
_EACH = re.compile(rf"\bfor\s+([A-Za-z][A-Za-z0-9]*)\s+(?:in\b|∈)\s*", re.I)
_AGGREGATES = {"Σ": "total", "∏": "product", "sum": "total", "Sum": "total", "product": "product",
               "Product": "product"}
_GROUP = re.compile(
    rf'''"(?:[^"]|"")*"|\#[^\n]*|(?P<shorthand>[Σ∏])\s+(?P<item>[A-Za-z][A-Za-z0-9]*)\s+∈\s+(?P<collection>{_NAME})'''
    r"|(?P<aggregate>[Σ∏]|\b(?:[Ss]um|[Pp]roduct)\b)\s*\(|(?P<bracket>[{\[])",
)
_OPENERS = {"(": ")", "{": "}", "[": "]"}


def _open_positions(text):
    depth, quoted = 0, False
    for index, char in enumerate(text):
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char in _OPENERS:
                depth += 1
            elif char in _OPENERS.values():
                depth -= 1
            elif depth == 0:
                yield index


def _closing(text, start):
    depth, quoted = 0, False
    for index in range(start, len(text)):
        char = text[index]
        if char == '"':
            quoted = not quoted
        elif not quoted:
            if char in _OPENERS:
                depth += 1
            elif char in _OPENERS.values():
                depth -= 1
                if depth == 0:
                    return index
    return None


def _split_each(text):
    open_at = set(_open_positions(text))
    headers = [match for match in _EACH.finditer(text) if match.start() in open_at]
    if not headers:
        return None
    if len(headers) > 1:
        raise EnglishError("Put an inner comprehension in brackets of its own.")
    header = headers[0]
    collection, condition = text[header.end():], None
    for index in sorted(_open_positions(collection)):
        separator = re.match(r"\||\bif\b", collection[index:], re.I)
        if separator and (separator.group() == "|" or collection[index - 1:index].isspace()):
            condition = collection[index + separator.end():].strip()
            collection = collection[:index]
            break
    body, collection = text[:header.start()].strip(), collection.strip()
    if not body or not collection or condition == "":
        return None
    return body, header.group(1), collection, condition


def _each_sentence(form, body, variable, collection, condition):
    def owned(text):
        return re.sub(rf"\b{re.escape(variable)}\.(?=[A-Za-z])", variable + "'s ", text)
    tail = f" where {owned(condition)}" if condition else ""
    return f"(the {form} of {owned(body)} for each {variable} in {collection}{tail})"


def _top_level_split(text, delimiter):
    depth = 0
    quoted = False
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == '"':
            if quoted and text[i:i + 2] == '""':
                i += 2
                continue
            quoted = not quoted
        elif not quoted:
            if ch == "(": depth += 1
            elif ch == ")": depth -= 1
            elif depth == 0 and text.startswith(delimiter, i):
                return text[:i].strip(), text[i + len(delimiter):].strip()
        i += 1
    return None


def _code_comment(line):
    quoted = False
    i = 0
    while i < len(line):
        if line[i] == '"':
            if quoted and line[i:i + 2] == '""':
                i += 2
                continue
            quoted = not quoted
        elif line[i] == "#" and not quoted:
            return line[:i], line[i:]
        i += 1
    return line, ""


def _math_opted_in(source, inherited=False):
    for line in source.splitlines():
        active, _ = _code_comment(line)
        active = active.strip()
        if not active:
            continue
        match = re.fullmatch(r"EnglishScript\s+(\d+)\.(\d+)\.", active, re.I)
        return bool(match and tuple(map(int, match.groups())) >= (1, 25)) if match else bool(inherited)
    return bool(inherited)


def lower(source, math_symbols=False):
    """Lower set-builder, exact sum, and exact numeric product dual notation.

    Shapes that are not a comprehension raise or are left alone instead of being
    partially interpreted.
    """
    if not _math_opted_in(source, math_symbols):
        return source

    def lower_builder(inner):
        parts = _split_each(inner)
        if parts is None:
            split = _top_level_split(inner, "∈")
            if split is None:
                return "{" + inner + "}"
            variable, rest = split
            split = _top_level_split(rest, "|")
            if split is None:
                raise EnglishError("A set builder needs '| condition' after its collection.")
            if not re.fullmatch(_NAME, variable):
                raise EnglishError("A set builder needs one plain item name before ∈.")
            parts = (variable, variable, *split)
        return _each_sentence("set", *parts)

    def convert(text):
        out, start = [], 0
        while start < len(text):
            match = _GROUP.search(text, start)
            if match is None:
                break
            out.append(text[start:match.start()])
            start = match.end()
            opener = match.group("aggregate") or match.group("bracket")
            if opener is None:
                shorthand = match.group("shorthand")
                if shorthand is None:
                    out.append(match.group())
                else:
                    variable, collection = match.group("item"), match.group("collection").strip()
                    spaces = match.group("collection")[len(match.group("collection").rstrip()):]
                    out.append(_each_sentence(_AGGREGATES[shorthand], variable, variable, collection, None) + spaces)
                continue
            close = _closing(text, start - 1)
            if close is None:
                if opener == "{":
                    raise EnglishError("Close this mathematical set builder with }.")
                out.append(match.group())
                continue
            inner = convert(text[start:close]).strip()
            lowered = lower_group(opener, inner)
            out.append(match.group() + inner + text[close] if lowered is None else lowered)
            start = close + 1
        return "".join(out) + text[start:]

    def lower_group(opener, inner):
        if opener == "{":
            return lower_builder(inner)
        parts = _split_each(inner)
        if parts is not None:
            return _each_sentence("list" if opener == "[" else _AGGREGATES[opener], *parts)
        if opener in ("Σ", "∏"):
            raise EnglishError(f"{opener} needs a value, an item name and a collection, such as {opener} (x for x in scores).")
        return None

    return convert(source)


def lower_with_map(source_map, math_symbols=False):
    """Lower comprehensions while preserving an incoming source map.

    ``source_map`` may be source text or a SourceMap produced by an earlier
    lowering pass. Each generated character is anchored at the replaced source
    span; untouched text retains its original per-character provenance.
    """
    if isinstance(source_map, str):
        lowered = lower(source_map, math_symbols=math_symbols)
        if lowered == source_map:
            return None
        mapped = SourceMap.identity(source_map)
    elif isinstance(source_map, SourceMap):
        mapped = source_map
        lowered = lower(mapped.text, math_symbols=math_symbols)
        if lowered == mapped.text:
            return None
    else:
        raise TypeError("lower_with_map needs source text or a SourceMap.")
    positions = []
    matcher = SequenceMatcher(a=mapped.text, b=lowered, autojunk=False)
    for operation, i1, i2, j1, j2 in matcher.get_opcodes():
        if operation == "equal":
            positions.extend(mapped.positions[i1:i2])
            continue
        if j1 == j2:
            continue
        origin = mapped.locate(i1, 1) if i1 < len(mapped.text) else None
        if origin is None and i1:
            prior = mapped.locate(i1 - 1, 1)
            if prior is not None:
                origin = SourceSpan(prior.line, prior.column + prior.width, 0, prior.synthetic)
        if origin is None and i2 < len(mapped.text):
            origin = mapped.locate(i2, 1)
        span = None if origin is None else SourceSpan(origin.line, origin.column, max(1, origin.width), True)
        positions.extend((span,) * (j2 - j1))
    return SourceMap(lowered, mapped.original, positions)
