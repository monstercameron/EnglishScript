"""Lower explicitly opted-in equations to ordinary worked-out values."""
from __future__ import annotations

import math
import re
from fractions import Fraction

from .lexer import EnglishError, _strip_comment
from ._source_map import SourceMap


_SIGNATURE = re.compile(r"^([a-zA-Z]\w*):\s*(ℚ|ℝ|number|real)\s*→\s*(ℚ|ℝ|number|real)\.$")
_EQUATION = re.compile(r"^([a-zA-Z]\w*)\(([a-zA-Z]\w*)\)\s*=\s*(.+)\.$")
_PIECEWISE = re.compile(r"^(?:The )?([\w ]+?) of (?:an? )([\w ]+) is:$", re.I)
_WHEN = re.compile(r"^(.+?)\s+when\s+(.+?)\.$", re.I)
_OTHERWISE = re.compile(r"^(.+?)\s+otherwise\.$", re.I)
_TYPE = {"ℚ": "number", "ℝ": "real", "number": "number", "real": "real"}
_GUARD = re.compile(
    r"^(?P<subject>.+?)\s*(?P<op>is at least|is no less than|is greater than or equal to|≥|>=|"
    r"is more than|is greater than|>|is at most|is no more than|is less than or equal to|≤|<=|"
    r"is less than|is fewer than|<|is not|≠|!=|is)\s*"
    r"(?P<currency>[$€£])?\s*(?P<number>[+-]?\d+(?:\.\d+)?)\s*$", re.I)


def _guard_region(condition: str):
    match = _GUARD.fullmatch(re.sub(r"\s+", " ", condition.strip()))
    if not match:
        return None
    subject = match["subject"].strip().casefold()
    currency = match["currency"] or ""
    value = Fraction(match["number"])
    op = match["op"].casefold()
    if op in ("is at least", "is no less than", "is greater than or equal to", "≥", ">="):
        intervals = [(value, True, None, False)]
    elif op in ("is more than", "is greater than", ">"):
        intervals = [(value, False, None, False)]
    elif op in ("is at most", "is no more than", "is less than or equal to", "≤", "<="):
        intervals = [(None, False, value, True)]
    elif op in ("is less than", "is fewer than", "<"):
        intervals = [(None, False, value, False)]
    elif op in ("is not", "≠", "!="):
        intervals = [(None, False, value, False), (value, False, None, False)]
    elif op == "is":
        intervals = [(value, True, value, True)]
    else:
        return None
    return (subject, currency), intervals


def _intersection(first, second):
    lo1, li1, hi1, hii1 = first
    lo2, li2, hi2, hii2 = second
    if lo1 is None:
        lo, li = lo2, li2
    elif lo2 is None or lo1 > lo2:
        lo, li = lo1, li1
    elif lo2 > lo1:
        lo, li = lo2, li2
    else:
        lo, li = lo1, li1 and li2
    if hi1 is None:
        hi, hii = hi2, hii2
    elif hi2 is None or hi1 < hi2:
        hi, hii = hi1, hii1
    elif hi2 < hi1:
        hi, hii = hi2, hii2
    else:
        hi, hii = hi1, hii1 and hii2
    if lo is not None and hi is not None and (lo > hi or (lo == hi and not (li and hii))):
        return None
    return lo, li, hi, hii


def _subtract_interval(region, covered):
    overlap = _intersection(region, covered)
    if overlap is None:
        return [region]
    lo, li, hi, hii = region
    cut_lo, cut_li, cut_hi, cut_hii = overlap
    remaining = []
    if cut_lo is not None and (lo is None or lo < cut_lo or (lo == cut_lo and li and not cut_li)):
        left = (lo, li, cut_lo, not cut_li)
        if _intersection(left, left) is not None:
            remaining.append(left)
    if cut_hi is not None and (hi is None or cut_hi < hi or (cut_hi == hi and hii and not cut_hii)):
        right = (cut_hi, not cut_hii, hi, hii)
        if _intersection(right, right) is not None:
            remaining.append(right)
    return remaining


def _covered(regions, earlier):
    remaining = list(regions)
    for cover in earlier:
        remaining = [piece for region in remaining for piece in _subtract_interval(region, cover)]
        if not remaining:
            return True
    return not remaining


def _full_line(regions):
    return _covered([(None, False, None, False)], regions)


def _integer_regions(regions):
    result = []
    for lo, li, hi, hii in regions:
        integer_lo = None if lo is None else (math.ceil(lo) if li else math.floor(lo) + 1)
        integer_hi = None if hi is None else (math.floor(hi) if hii else math.ceil(hi) - 1)
        if integer_lo is None or integer_hi is None or integer_lo <= integer_hi:
            result.append((integer_lo, integer_lo is not None, integer_hi, integer_hi is not None))
    return result


def _merge_integer_regions(regions):
    ordered = sorted(regions, key=lambda region: (region[0] is not None,
                                                  region[0] if region[0] is not None else 0))
    merged = []
    for lo, _, hi, _ in ordered:
        if not merged:
            merged.append([lo, hi])
            continue
        prior_lo, prior_hi = merged[-1]
        if prior_hi is None or lo is None or lo <= prior_hi + 1:
            if prior_hi is None or hi is None:
                merged[-1][1] = None
            else:
                merged[-1][1] = max(prior_hi, hi)
        else:
            merged.append([lo, hi])
    return merged


def _integer_covered(regions, earlier):
    covers = _merge_integer_regions(earlier)
    for lo, _, hi, _ in regions:
        if not any((cover_lo is None or (lo is not None and cover_lo <= lo))
                   and (cover_hi is None or (hi is not None and cover_hi >= hi))
                   for cover_lo, cover_hi in covers):
            return False
    return True


def _has_required_field(source: str, argument: str, subject: str) -> bool:
    field = re.fullmatch(r"its ([\w ]+)", subject.strip(), re.I)
    if not field:
        return False
    arg_pattern = re.escape(argument.strip())
    field_pattern = re.escape(field[1].strip())
    declaration = re.compile(
        rf"^\s*A(?:n)?\s+{arg_pattern}\s+(?:is a record with|has)\b(?P<fields>[^\n.]*)",
        re.I | re.M)
    for match in declaration.finditer(source):
        for property_type in re.finditer(rf"\b{field_pattern}\s+\(([^)]*)\)", match["fields"], re.I):
            return "if any" not in property_type[1].casefold()
    return False


def _has_whole_number_field(source: str, argument: str, subject: str) -> bool:
    field = re.fullmatch(r"its ([\w ]+)", subject.strip(), re.I)
    if not field:
        return False
    arg_pattern = re.escape(argument.strip())
    field_pattern = re.escape(field[1].strip())
    declaration = re.compile(
        rf"^\s*A(?:n)?\s+{arg_pattern}\s+(?:is a record with|has)\b(?P<fields>[^\n.]*)",
        re.I | re.M)
    for match in declaration.finditer(source):
        for property_type in re.finditer(rf"\b{field_pattern}\s+\(([^)]*)\)", match["fields"], re.I):
            type_name = property_type[1].strip()
            if re.fullmatch(r"whole number", type_name, re.I):
                return True
            alias = re.compile(
                rf"^\s*A(?:n)?\s+{re.escape(type_name)}\s+is\s+a\s+whole\s+number\b",
                re.I | re.M)
            if alias.search(source):
                return True
    return False


def _expression(text: str, variable: str) -> str:
    if '"' in text or "'" in text or "(" in text or ")" in text:
        raise EnglishError("Quoted text or extra parentheses are not supported here; write the calculation as an EnglishScript workout.",
                           stage="compile", teach="working_out")
    text = text.strip().replace("²", "^2").replace("³", "^3")
    text = text.replace("×", "*").replace("÷", "/")
    text = re.sub(r"(?<![\w.])(\d+(?:\.\d+)?)([a-zA-Z]\w*)\^(-?\d+)",
                  r"\1 * (the \2 raised to the power of \3)", text)
    text = re.sub(r"\b([a-zA-Z]\w*)\s*\^\s*(-?\d+)\b", r"(the \1 raised to the power of \2)", text)
    text = re.sub(r"(?<![\w.])(?P<n>\d+(?:\.\d+)?)\s*(?P<v>[a-zA-Z]\w*)\b",
                  r"\g<n> * the \g<v>", text)
    text = re.sub(rf"(?<!the )\b{re.escape(variable)}\b", f"the {variable}", text)
    if re.search(r"\b[a-zA-Z_]\w*\s*\(", text):
        raise EnglishError("Parenthesized function calls are not supported in equations; write an EnglishScript workout call.",
                           stage="compile", teach="working_out")
    return text


def _calls(text: str, names: set[str]) -> str:
    if not names:
        return text
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True)))
                         + r")\s*\(\s*([\w.+-]+)\s*\)", re.I)
    output = []
    i = 0
    quote = None
    while i < len(text):
        if quote:
            if text[i] == "\\":
                output.append(text[i:i + 2])
                i += 2
                continue
            if text[i] == quote:
                quote = None
            output.append(text[i])
            i += 1
            continue
        if text[i] == '"':
            quote = text[i]
            output.append(text[i])
            i += 1
            continue
        if text[i] == "#":
            output.append(text[i:])
            break
        match = pattern.match(text, i)
        if match:
            output.append(f"the {match[1]} of {match[2]}")
            i = match.end()
        else:
            output.append(text[i])
            i += 1
    return "".join(output)


def _replace(mapped: SourceMap, start: int, end: int, replacement: str, origins: list[int]) -> SourceMap:
    from ._source_map import SourceSpan

    generated = []
    chunks = replacement.splitlines(keepends=True)
    if not chunks and replacement:
        chunks = [replacement]
    if len(chunks) != len(origins):
        raise ValueError("Equation source mapping lost a generated line.")
    source_lines = mapped.text.splitlines(keepends=True)
    source_offsets = []
    source_offset = 0
    for source_line in source_lines:
        source_offsets.append(source_offset)
        source_offset += len(source_line)
    for chunk, line_number in zip(chunks, origins):
        current_origin = mapped.locate(source_offsets[line_number - 1], 1) if 0 < line_number <= len(source_offsets) else None
        if current_origin is None:
            anchor = None
        else:
            original_lines = mapped.original.splitlines()
            width = current_origin.width
            if not current_origin.synthetic and current_origin.column == 0 and current_origin.line <= len(original_lines):
                width = len(original_lines[current_origin.line - 1])
            anchor = SourceSpan(current_origin.line, current_origin.column, width, True)
        generated.extend([anchor] * len(chunk))
    return SourceMap(mapped.text[:start] + replacement + mapped.text[end:], mapped.original,
                     mapped.positions[:start] + tuple(generated) + mapped.positions[end:])


def lower_with_map(source: str | SourceMap, math_symbols: bool = False) -> SourceMap | None:
    """Lower top-level equations in files that opt into math symbols by version.

    Generated characters map to the exact original declaration lines. The existing
    EnglishScript 1.25 version header is the opt-in and remains untouched.
    """
    input_map = source if isinstance(source, SourceMap) else None
    text = source.text if input_map else source
    lines = text.splitlines(keepends=True)
    version = None
    for line in text.splitlines():
        first = _strip_comment(line).strip()
        if not first:
            continue
        version = re.fullmatch(r"EnglishScript\s+([0-9]+)\.([0-9]+)\.", first, re.I)
        break
    enabled = (tuple(map(int, version.groups())) >= (1, 25) if version
               else math_symbols)
    if not enabled:
        return None
    signatures: dict[str, tuple[str, str]] = {}
    offsets = []
    offset = 0
    for line in lines:
        offsets.append(offset)
        offset += len(line)
    for line in lines:
        if line[:1].isspace():
            continue
        match = _SIGNATURE.fullmatch(line.rstrip("\r\n"))
        if match:
            signatures[match[1].casefold()] = (_TYPE[match[3]], _TYPE[match[2]])
    equations = {match[1].casefold() for line in lines
                 if not line[:1].isspace()
                 and (match := _EQUATION.fullmatch(line.rstrip("\r\n")))}

    replacements = []
    index = 0
    while index < len(lines):
        raw = lines[index]
        content = raw.rstrip("\r\n")
        if content[:1].isspace():
            index += 1
            continue
        signature = _SIGNATURE.fullmatch(content)
        if signature and signature[1].casefold() in equations:
            replacements.append((offsets[index], offsets[index] + len(content), "", []))
            index += 1
            continue
        equation = _EQUATION.fullmatch(content)
        if equation:
            name, variable, expression = equation.groups()
            result, argument = signatures.get(name.casefold(), ("number", "number"))
            body = _expression(expression, variable)
            article = "an" if variable[:1].lower() in "aeiou" else "a"
            replacement = (f"To work out the {name} ({result}) of {article} {variable} ({argument}):\n"
                           f"  The answer is {body}.")
            replacements.append((offsets[index], offsets[index] + len(content), replacement,
                                 [index + 1] * len(replacement.splitlines(keepends=True))))
            index += 1
            continue
        piecewise = _PIECEWISE.fullmatch(content)
        if not piecewise:
            changed = _calls(content, equations)
            if changed != content:
                replacements.append((offsets[index], offsets[index] + len(content), changed, [index + 1]))
            index += 1
            continue
        name, argument = (part.strip() for part in piecewise.groups())
        rows = []
        guarded_regions: dict[tuple[str, str], list[tuple]] = {}
        all_guard_regions: dict[tuple[str, str], list[tuple]] = {}
        integer_guard_keys = set()
        j = index + 1
        while j < len(lines) and len(lines[j]) - len(lines[j].lstrip(" ")) == 2:
            row = lines[j].strip()
            match = _WHEN.fullmatch(row)
            otherwise = _OTHERWISE.fullmatch(row)
            if match:
                condition = match[2].strip()
                parsed_guard = _guard_region(condition)
                if parsed_guard:
                    key, regions = parsed_guard
                    if _has_whole_number_field(text, argument, key[0]):
                        integer_guard_keys.add(key)
                        regions = _integer_regions(regions)
                    earlier = guarded_regions.setdefault(key, [])
                    is_covered = (_integer_covered(regions, earlier) if key in integer_guard_keys
                                   else _covered(regions, earlier))
                    if is_covered:
                        raise EnglishError(
                            "This piecewise row is never reached: earlier guards always match it.",
                            stage="compile", teach="working_out")
                    earlier.extend(regions)
                    all_guard_regions.setdefault(key, []).extend(regions)
                rows.append((match[1].strip(), condition, j))
            elif otherwise:
                rows.append((otherwise[1].strip(), None, j))
            else:
                break
            j += 1
        if not rows:
            index += 1
            continue
        value = rows[0][0]
        result_type = "money" if value.startswith(("$", "€", "£")) else "number"
        article = "an" if argument[:1].lower() in "aeiou" else "a"
        otherwise_rows = [n for n, row in enumerate(rows) if row[1] is None]
        if len(otherwise_rows) > 1 or (otherwise_rows and otherwise_rows[0] != len(rows) - 1):
            raise EnglishError('A piecewise definition has at most one final "otherwise" row.',
                               stage="compile", teach="working_out")
        if not otherwise_rows and any(
            ((key in integer_guard_keys and _integer_covered([(None, False, None, False)], regions))
             or (key not in integer_guard_keys and _full_line(regions)))
            and _has_required_field(text, argument, key[0])
            for key, regions in all_guard_regions.items()
        ):
            rows.append((rows[-1][0], None, rows[-1][2]))
        output = [f"To work out the {name} ({result_type}) of {article} {argument} ({argument}):"]
        origins = [index + 1]
        depth = 1
        for row_index, (value, condition, source_row) in enumerate(rows):
            if condition is None:
                output.append("  " * depth + "Otherwise:")
                origins.append(source_row + 1)
                indentation = "  " * (depth + 1)
            else:
                condition = condition.replace("its ", f"the {argument}'s ")
                condition = condition.replace("≥", " is at least ").replace("≤", " is at most ").replace("≠", " is not ")
                condition = re.sub(r"\s+", " ", condition).strip()
                if row_index:
                    output.append("  " * depth + "Otherwise:")
                    origins.append(source_row + 1)
                    depth += 1
                output.append("  " * depth + f"If {condition}:")
                origins.append(source_row + 1)
                indentation = "  " * (depth + 1)
            output.append(indentation + f"The answer is {value}.")
            origins.append(source_row + 1)
        replacement = "\n".join(output)
        replacements.append((offsets[index], offsets[j - 1] + len(lines[j - 1].rstrip("\r\n")), replacement, origins))
        index = j

    if not replacements:
        return None
    mapped = input_map or SourceMap.identity(text)
    for start, end, replacement, origins in reversed(replacements):
        mapped = _replace(mapped, start, end, replacement, origins)
    return mapped
