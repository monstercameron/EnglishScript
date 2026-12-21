from __future__ import annotations

"""Lower a deliberately small, opt-in mathematical comprehension grammar.

Supported forms use declared collection names, which lets this pass preserve the
collection's existing set/list distinction and reject products with invalid units.
"""

import re
from difflib import SequenceMatcher

from .lexer import EnglishError
from ._source_map import SourceMap, SourceSpan


_HEADER = re.compile(r"(?im)^\s*EnglishScript\s+([0-9]+)\.([0-9]+)\.")
_COLLECTION = re.compile(
    r"(?im)^\s*Let\s+([a-z][a-z0-9 _'-]*?)\s*\(\s*(list|set)\s+of\s+([a-z][a-z0-9 _\'-]*)\s*\)\s+be\s+"
)
_NAME = r"[A-Za-z][A-Za-z0-9 _'-]*"


def _declared_collections(source):
    return {m.group(1).strip().casefold(): (m.group(2).casefold(), m.group(3).strip().casefold().rstrip("s"))
            for m in _COLLECTION.finditer(source)}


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


def _replace_unquoted(source, pattern, replacement):
    output = []
    for line in source.splitlines(keepends=True):
        code, comment = _code_comment(line)
        parts = re.split(r'("(?:[^"]|"")*")', code)
        for i in range(0, len(parts), 2):
            parts[i] = pattern.sub(replacement, parts[i])
        output.append("".join(parts) + comment)
    return "".join(output)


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

    This pass intentionally accepts only one-line expressions over named,
    declared collections. Unsupported shapes raise instead of being partially
    interpreted.
    """
    if not _math_opted_in(source, math_symbols):
        return source
    collections = _declared_collections(source)
    helpers = []
    serial = 0

    def _lower_builder(inner, collections):
        identity = re.fullmatch(rf"([A-Za-z][A-Za-z0-9]*)\s+for\s+([A-Za-z][A-Za-z0-9]*)\s+(?:in|∈)\s+({_NAME})\s*(?:\||if)\s*(.+)", inner, re.I)
        if identity:
            expression, variable, collection, condition = identity.groups()
            if expression.casefold() != variable.casefold():
                raise EnglishError("A transformed set builder needs a named pure transform; this form supports identity elements.")
            inner = f"{variable} ∈ {collection} | {condition}"
        split = _top_level_split(inner, "∈")
        if split is None:
            return "{" + inner + "}"
        variable, rest = split
        split = _top_level_split(rest, "|")
        if split is None:
            raise EnglishError("A set builder needs '| condition' after its collection.")
        collection, condition = split
        info = collections.get(collection.casefold())
        if info is None or info[0] != "set":
            raise EnglishError("A set builder needs a declared set name as its source.")
        if not re.fullmatch(_NAME, variable):
            raise EnglishError("A set builder needs one plain item name before ∈.")
        condition = re.sub(rf"\b{re.escape(variable)}\.", variable + "'s ", condition)
        if condition.casefold().startswith(variable.casefold() + "'s "):
            return f"{collection} where each {condition}"
        condition = re.sub(rf"^{re.escape(variable)}\s+", "", condition, flags=re.I)
        return f"{collection} where each {variable} {condition}"

    def aggregate(match):
        nonlocal serial
        symbol, inner = match.group(1), match.group(2).strip()
        split = re.fullmatch(rf"([A-Za-z][A-Za-z0-9]*(?:\.[A-Za-z][A-Za-z0-9 _'-]*)?)\s+for\s+([A-Za-z][A-Za-z0-9]*)\s+in\s+({_NAME})", inner, re.I)
        if not split:
            raise EnglishError(f"{symbol} accepts an item name over a declared collection name.")
        expression, variable, collection = split.groups()
        if variable.casefold() != collection.casefold() and not expression.casefold().startswith(variable.casefold() + ".") and expression.casefold() != variable.casefold():
            raise EnglishError("Write the item itself or one of its stored properties to add or multiply.")
        info = collections.get(collection.casefold())
        if info is None:
            raise EnglishError("A mathematical aggregate needs a declared numeric list or set.")
        shape, item_type = info
        if symbol == "∏":
            if item_type != "number":
                raise EnglishError("A product comprehension accepts numbers; money and percentages are not multiplicative units.")
            serial += 1
            words = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                     "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
                     "eighteen", "nineteen", "twenty")
            if serial > len(words):
                raise EnglishError("A source may use at most twenty generated product comprehensions.")
            routine = f"mathematical product {words[serial - 1]}"
            collection_type = f"{shape} of numbers"
            helpers.append(
                f"To work out the {routine} (number) for a values ({collection_type}):\n"
                "  Let result (number) be 1.\n"
                "  For each value in values:\n"
                "    Set result to result * value.\n"
                "  The answer is result.\n"
            )
            return f"the {routine} for {collection}"
        if expression.casefold() == variable.casefold():
            if item_type not in ("number", "money", "percent"):
                raise EnglishError("A sum comprehension needs numeric items.")
            serial += 1
            words = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
                     "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
                     "eighteen", "nineteen", "twenty")
            if serial > len(words):
                raise EnglishError("A source may use at most twenty generated aggregate comprehensions.")
            routine = f"mathematical sum {words[serial - 1]}"
            collection_type = f"{shape} of {item_type}s"
            zero = {"number": "0", "money": "$0", "percent": "0%"}[item_type]
            helpers.append(
                f"To work out the {routine} ({item_type}) for a values ({collection_type}):\n"
                f"  Let result ({item_type}) be {zero}.\n"
                "  For each value in values:\n"
                "    Set result to result + value.\n"
                "  The answer is result.\n"
            )
            return f"the {routine} for {collection}"
        prop = expression.split(".", 1)[1].strip()
        prop = re.sub(r"\s+", " ", prop)
        return f"the total {prop} of {collection}"

    # Rewrite only balanced brace groups outside strings.
    out = []
    i = 0
    quoted = False
    while i < len(source):
        if source[i] == '"':
            if quoted and source[i:i + 2] == '""':
                out.append('""'); i += 2; continue
            quoted = not quoted
            out.append(source[i]); i += 1; continue
        if not quoted and source[i] == "#":
            end = source.find("\n", i)
            if end < 0:
                out.append(source[i:]); break
            out.append(source[i:end + 1]); i = end + 1; continue
        if not quoted and source[i] == "{":
            depth, j, in_quote = 1, i + 1, False
            while j < len(source) and depth:
                ch = source[j]
                if ch == '"': in_quote = not in_quote
                elif not in_quote and ch == "{": depth += 1
                elif not in_quote and ch == "}": depth -= 1
                j += 1
            if depth:
                raise EnglishError("Close this mathematical set builder with }.")
            group = source[i + 1:j - 1].strip()
            out.append(_lower_builder(group, collections)); i = j; continue
        out.append(source[i]); i += 1
    source = "".join(out)

    shorthand = re.compile(rf"(Σ|∏)\s+([A-Za-z][A-Za-z0-9]*)\s+∈\s+({_NAME})")
    source = _replace_unquoted(source, shorthand, lambda m: f"{m.group(1)} ({m.group(2)} for {m.group(2)} in {m.group(3)})")
    agg = re.compile(r"(Σ|∏)\s*\(\s*([^()]+?)\s*\)")
    source = _replace_unquoted(source, agg, lambda m: aggregate(m))
    if helpers:
        # Place helpers after the version line and before source declarations.
        lines = source.splitlines(keepends=True)
        first = next((i for i, line in enumerate(lines) if _HEADER.match(line)), -1)
        lines.insert(first + 1, "\n" + "\n".join(helpers) + "\n")
        source = "".join(lines)
    return source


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
