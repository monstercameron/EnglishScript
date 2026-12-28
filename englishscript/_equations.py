"""Lower explicitly opted-in equations to ordinary worked-out values."""
from __future__ import annotations

import math
import re
from fractions import Fraction

from ._dimensions import Dimensions
from .lexer import SUPERSCRIPTS, EnglishError, _strip_comment
from ._source_map import SourceMap
from .runtime import BUILTIN_CURRENCIES


_SIGNATURE = re.compile(r"^([a-zA-Z]\w*):\s*(.+?)\s*→\s*(.+)\.$")
_EQUATION = re.compile(r"^([a-zA-Z]\w*)\(\s*([a-zA-Z]\w*(?:\s*,\s*[a-zA-Z]\w*)*)\s*\)\s*=\s*(.+)\.$")
_INTERVAL = re.compile(r"([\[(])\s*([^,]+?)\s*,\s*([^,]+?)\s*([\])])")
_PIECEWISE = re.compile(r"^(?:The )?([\w ]+?) of (?:an? )([\w ]+) is:$", re.I)
_WHEN = re.compile(r"^(.+?)\s+when\s+(.+?)\.$", re.I)
_OTHERWISE = re.compile(r"^(.+?)\s+otherwise\.$", re.I)
_TYPE = {"ℚ": "number", "ℝ": "real", "number": "number", "real": "real", "ℤ": "ℤ", "ℕ": "ℕ", "ℕ₀": "ℕ₀"}
_LINKS = ("of", "with", "for", "from")
_REAL_FUNCTIONS = {"exp": "exponential", "ln": "natural logarithm", "sin": "sine", "cos": "cosine",
                   "tan": "tangent", "sigmoid": "sigmoid"}
_NAME = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*")
_CUSTOM_CURRENCY = re.compile(
    r'^\s*([A-Z]{2,5})(?:\s+\(written\s+"([^"]+)"\))?(?:\s+with\s+\d+\s+decimal\s+places)?\s+is\s+a\s+currency\.\s*$'
)
_GUARD_OP = (
    r"\b(?:is at least|is no less than|is greater than or equal to|"
    r"is more than|is greater than|is at most|is no more than|is less than or equal to|"
    r"is less than|is fewer than|is not|is)\b|≥|>=|>|≤|<=|<|≠|!="
)
_GUARD = re.compile(
    rf"^(?P<subject>.+?)\s*(?P<op>{_GUARD_OP})\s*(?P<rhs>.+?)\s*$", re.I)


def _load_currencies(text: str):
    symbols = {symbol: code for code, (symbol, _) in BUILTIN_CURRENCIES.items() if symbol}
    codes = set(BUILTIN_CURRENCIES)
    for line in text.splitlines():
        match = _CUSTOM_CURRENCY.fullmatch(line)
        if not match:
            continue
        code, symbol = match.groups()
        codes.add(code)
        if symbol:
            symbols[symbol] = code
    return symbols, codes


def _load_dimensions(text: str) -> Dimensions:
    try:
        return Dimensions(text)
    except EnglishError:
        return Dimensions("")


def _currency_type(code: str) -> str:
    return "money" if code == "USD" else code


def _measure_type_for(unit, dimensions: Dimensions):
    names = [name for name, value in dimensions.measures.items() if value == unit.dimensions]
    return min(names, key=lambda name: (len(name), name)) if names else None


def _parse_rhs(rhs: str, symbols: dict[str, str], codes: set[str], dimensions: Dimensions):
    rhs = rhs.strip()
    for symbol in sorted(symbols, key=len, reverse=True):
        match = re.fullmatch(rf"(?P<pre>[+-])?\s*{re.escape(symbol)}\s*(?P<num>[+-]?[\d,]+(?:\.\d+)?)", rhs)
        if match:
            if match["pre"] and match["num"][:1] in "+-":
                return None
            sign = match["pre"] or ""
            return ("currency", symbols[symbol]), Fraction((sign + match["num"]).replace(",", ""))
    match = re.fullmatch(r"(?P<num>[+-]?[\d,]+(?:\.\d+)?)(?:\s+(?P<suffix>.+))?", rhs)
    if not match:
        return None
    raw_value = Fraction(match["num"].replace(",", ""))
    suffix = match["suffix"].strip() if match["suffix"] else ""
    if not suffix:
        return ("plain", ""), raw_value
    if suffix in codes:
        return ("currency", suffix), raw_value
    unit = dimensions.units.get(" ".join(suffix.casefold().split()))
    if unit is not None:
        return ("measure", unit.dimensions), unit.offset + raw_value * unit.scale
    return None


def _piecewise_result_type(value: str, symbols: dict[str, str], codes: set[str], dimensions: Dimensions) -> str:
    text = value.strip()
    for symbol in sorted(symbols, key=len, reverse=True):
        if re.match(rf"^(?:[+-]\s*)?{re.escape(symbol)}\s*(?:[+-]\s*)?\d", text):
            return _currency_type(symbols[symbol])
    code_match = re.fullmatch(r"[+-]?[\d,]+(?:\.\d+)?\s+([A-Z]{2,5})", text)
    if code_match and code_match[1] in codes:
        return _currency_type(code_match[1])
    unit_match = re.fullmatch(r"[+-]?[\d,]+(?:\.\d+)?\s+([a-z][a-z ]*)", text, re.I)
    if unit_match:
        unit = dimensions.units.get(" ".join(unit_match[1].casefold().split()))
        if unit is not None:
            measure = _measure_type_for(unit, dimensions)
            if measure is not None:
                return measure
    return "number"


def _guard_region(condition: str, currencies=None, dimensions: Dimensions | None = None):
    match = _GUARD.fullmatch(re.sub(r"\s+", " ", condition.strip()))
    if not match:
        return None
    if currencies is None:
        currencies = _load_currencies("")
    if dimensions is None:
        dimensions = Dimensions("")
    symbols, codes = currencies
    parsed_rhs = _parse_rhs(match["rhs"], symbols, codes, dimensions)
    if parsed_rhs is None:
        return None
    kind, value = parsed_rhs
    subject = match["subject"].strip().casefold()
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
    return (subject, kind), intervals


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


def _refuse(message, hint=None):
    raise EnglishError(message, stage="compile", hint=hint, teach="working_out")


def _type_of(domain: str) -> str:
    domain = domain.strip()
    if domain in _TYPE:
        return _TYPE[domain]
    if _INTERVAL.fullmatch(domain):
        return domain
    _refuse(f'"{domain}" is not a set of numbers that an equation can use.',
            "Use ℚ, ℝ, ℤ, ℕ, ℕ₀ or an interval such as [0, 1].")


def _signature(match):
    return [_type_of(part) for part in match[2].split("×")], _type_of(match[3])


def _closing(text: str, start: int) -> int:
    """Where the bracket that opens at `start` closes, or -1."""
    depth = 0
    for i in range(start, len(text)):
        depth += (text[i] == "(") - (text[i] == ")")
        if depth == 0:
            return i
    return -1


def _arguments(text: str) -> list[str]:
    parts, depth = [""], 0
    for ch in text:
        depth += (ch == "(") - (ch == ")")
        if ch == "," and depth == 0:
            parts.append("")
        else:
            parts[-1] += ch
    return [part.strip() for part in parts]


def _spoken_name(name: str) -> str:
    """The worked-out value that an equation defines. EnglishScript has its own "the sigmoid of"."""
    return f"{name} function" if name.casefold() in _REAL_FUNCTIONS.values() else name


class _Expression:
    """The right side of an equation, as an EnglishScript value."""

    def __init__(self, variables, functions, real_functions):
        self.variables = variables
        self.functions = functions
        self.real = False
        self.real_functions = real_functions

    def read(self, text: str) -> str:
        if '"' in text or "'" in text:
            _refuse("An equation works on numbers, not on quoted text.")
        text = text.replace("×", "*").replace("÷", "/")
        out, i = [], 0
        while i < len(text):
            name = _NAME.match(text, i)
            if name and (i == 0 or not text[i - 1] == "_"):
                piece, i = self.name(text, name)
            elif text[i] == "^":
                exponent, i = self.exponent(text, i)
                piece = f" raised to the power of ({exponent})"
            else:
                if text[i] in SUPERSCRIPTS:
                    _, end = self.exponent(text, i)
                    piece, i = text[i:end], end
                else:
                    self.real = self.real or text[i] == "√"
                    piece, i = text[i], i + 1
            out.append(piece)
        return "".join(out).strip()

    def name(self, text, match):
        name, end = match[0], match.end()
        if text[end:end + 1] == "(" and name not in self.variables:
            close = _closing(text, end)
            low = name.casefold()
            if close < 0 or low not in self.functions and low not in _REAL_FUNCTIONS:
                _refuse(f'"{name}" is not a function that this file defines.',
                        f'Define it first, as in "{name}(x) = x + 1.".')
            values = [self.read(part) for part in _arguments(text[end + 1:close])]
            if low not in self.functions:
                self.real = True
                return f"(the {_REAL_FUNCTIONS[low]} of ({values[0]}))", close + 1
            self.real = self.real or low in self.real_functions
            return f"({_call(self.functions[low], values)})", close + 1
        if text[end:end + 1] == "(":
            _refuse(f'{name} is a number, not a function.', f"Write {name} * (...) to multiply.")
        if name == "e" and name not in self.variables:
            self.real = True
            exponent, end = self.exponent(text, end)
            return f"(the exponential of ({exponent}))", end
        return name, end

    def exponent(self, text, start):
        """The exponent written at `start`, raised or after "^", and where it ends. No exponent is 1."""
        end = start
        while end < len(text) and text[end] in SUPERSCRIPTS:
            end += 1
        written = "".join(SUPERSCRIPTS[ch] for ch in text[start:end])
        if not written:
            if text[start:start + 1] != "^":
                return "1", start
            start += 1
            end = _closing(text, start) + 1 if text[start:start + 1] == "(" else 0
            plain = re.compile(r"\s*-?\s*(?:\d+(?:\.\d+)?|[a-zA-Z][a-zA-Z0-9_]*)").match(text, start)
            if not end and plain is None:
                _refuse('After "^" comes a number, a name or brackets.')
            end = end or plain.end()
            written = text[start:end].strip()
        self.real = self.real or re.fullmatch(r"\(?\s*[+-]?\s*\d+\s*\)?", written) is None
        return self.read(written), end


def _call(name: str, values: list[str]) -> str:
    if len(values) > len(_LINKS):
        _refuse(f"An equation takes at most {len(_LINKS)} values.")
    given = (value if re.fullmatch(r"[\w.]+", value) else f"({value})" for value in values)
    return f"the {_spoken_name(name)} " + " ".join(f"{link} {value}" for link, value in zip(_LINKS, given))


def _calls(text: str, names: dict[str, str]) -> str:
    """Turn f(10) into "the f of 10", outside quoted text and in its fill-ins."""
    if not names:
        return text
    pattern = re.compile(r"\b(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")\(", re.I)
    output, i, quoted = [], 0, False
    while i < len(text):
        if text[i] == '"':
            quoted = not quoted
        elif quoted and text[i] == "{" and text[i:i + 2] != "{{" and "}" in text[i:]:
            close = text.index("}", i)
            output.append("{" + _calls(text[i + 1:close], names) + "}")
            i = close + 1
            continue
        elif quoted and text[i:i + 2] == "{{":
            output.append("{{")
            i += 2
            continue
        elif not quoted and text[i] == "#":
            output.append(text[i:])
            break
        match = None if quoted else pattern.match(text, i)
        close = _closing(text, match.end() - 1) if match and (i == 0 or not text[i - 1].isalnum()) else -1
        if close < 0:
            output.append(text[i])
            i += 1
            continue
        call = _call(names[match[1].casefold()], [_calls(part, names)
                                                  for part in _arguments(text[match.end():close])])
        followed = text[close + 1:].lstrip()[:1]
        output.append(f"({call})" if followed and followed in "*/+-^" or text[close + 1:close + 2] in SUPERSCRIPTS
                      else call)
        i = close + 1
    return "".join(output)


def _worked_out(equation, signature, names, real_functions) -> str:
    name, variables, expression = equation[1], _arguments(equation[2]), equation[3]
    reader = _Expression(variables, names, real_functions)
    value = reader.read(expression)
    given, result = signature or (["number"] * len(variables), "real" if reader.real else "number")
    if len(given) != len(variables):
        _refuse(f"The signature of {name} takes {len(given)} values, but its equation takes {len(variables)}.")
    if result == "real" or reader.real or "real" in given:
        real_functions.add(name.casefold())
    interval = _INTERVAL.fullmatch(result)
    checked = interval if name.casefold() in real_functions else None
    parameters = " ".join(f"{link} {'an' if variable[0].lower() in 'aeioux' else 'a'} {variable} ({kind})"
                          for link, variable, kind in zip(_LINKS, variables, given))
    lines = [f"To work out the {_spoken_name(name)} ({'real' if checked else result}) {parameters}:"]
    if checked:
        lines += [f"  Let the outcome (real) be {value}."]
        outside = _outside(checked)
        if outside:
            lines += [f"  If {outside}:",
                      f'    Fail because "{name} gave a value outside {result}.".']
        lines += ["  The answer is the outcome."]
    else:
        lines += [f"  The answer is {value}."]
    return "\n".join(lines)


def _outside(interval) -> str:
    opening, low, high, closing = interval.groups()
    parts = []
    if "∞" not in low:
        parts.append(f"the outcome is {'less than' if opening == '[' else 'at most'} {low}")
    if "∞" not in high:
        parts.append(f"the outcome is {'more than' if closing == ']' else 'at least'} {high}")
    return " or ".join(parts)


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
    result = SourceMap(mapped.text[:start] + replacement + mapped.text[end:], mapped.original,
                       mapped.positions[:start] + tuple(generated) + mapped.positions[end:])
    if getattr(mapped, "case_maps", None):
        result.case_maps = mapped.case_maps
    return result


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
        if not first or first.casefold() == "use structured english.":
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
            signatures[match[1].casefold()] = match
    equations = {match[1].casefold(): match[1] for line in lines
                 if not line[:1].isspace()
                 and (match := _EQUATION.fullmatch(line.rstrip("\r\n")))}
    signatures = {name: _signature(match) for name, match in signatures.items() if name in equations}
    real_functions = {name for name, (_, result) in signatures.items() if result == "real"}
    currencies = _load_currencies(text)
    dimensions = _load_dimensions(text)

    replacements = []
    formulas = {_spoken_name(name).casefold() for name in equations.values()}
    index = 0
    while index < len(lines):
        raw = lines[index]
        content = raw.rstrip("\r\n")
        if content[:1].isspace():
            changed = content if _EQUATION.fullmatch(content.strip()) else _calls(content, equations)
            if changed != content:
                replacements.append((offsets[index], offsets[index] + len(content), changed, [index + 1]))
            index += 1
            continue
        signature = _SIGNATURE.fullmatch(content)
        if signature and signature[1].casefold() in equations:
            replacements.append((offsets[index], offsets[index] + len(content), "", []))
            index += 1
            continue
        equation = _EQUATION.fullmatch(content)
        if equation:
            replacement = _worked_out(equation, signatures.get(equation[1].casefold()), equations, real_functions)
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
                parsed_guard = _guard_region(condition, currencies, dimensions)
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
        result_type = _piecewise_result_type(value, currencies[0], currencies[1], dimensions)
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
        formulas.add(" ".join(name.casefold().split()))
        replacements.append((offsets[index], offsets[j - 1] + len(lines[j - 1].rstrip("\r\n")), replacement, origins))
        index = j

    if not replacements:
        return None
    mapped = input_map or SourceMap.identity(text)
    for start, end, replacement, origins in reversed(replacements):
        mapped = _replace(mapped, start, end, replacement, origins)
    mapped.formulas = formulas
    return mapped
