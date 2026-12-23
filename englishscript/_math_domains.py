from __future__ import annotations

from fractions import Fraction
import math

from . import _dimensions
from .lexer import EnglishError


_DOMAINS = {
    "ℕ": ("number", Fraction(1), True, None, False, True),
    "Nat": ("number", Fraction(1), True, None, False, True),
    "ℕ₀": ("number", Fraction(0), True, None, False, True),
    "Nat0": ("number", Fraction(0), True, None, False, True),
    "ℤ": ("number", None, False, None, False, True),
    "Int": ("number", None, False, None, False, True),
    "ℚ": ("number", None, False, None, False, False),
    "Rat": ("number", None, False, None, False, False),
    "ℝ": ("real", None, False, None, False, False),
    "Real": ("real", None, False, None, False, False),
}


def _add_refinement(c, label, base_type, interval, whole=False, name=None, display=None):
    from .compiler import Refinement, SBool, SCmp, SConst, SIsWhole
    lo, loi, hi, hii = interval
    def check(v):
        if whole:
            try:
                if Fraction(v).denominator != 1:
                    return False
            except (TypeError, ValueError, ZeroDivisionError):
                return False
        try:
            if lo is not None and (v < lo if loi else v <= lo):
                return False
            if hi is not None and (v > hi if hii else v >= hi):
                return False
            if base_type == "real":
                return math.isfinite(float(v))
            return True
        except (TypeError, ValueError, OverflowError):
            return False
    def sym(sv):
        parts = []
        if whole:
            parts.append(SIsWhole(sv))
        if lo is not None:
            parts.append(SCmp(">=" if loi else ">", sv, SConst(lo, base_type)))
        if hi is not None:
            parts.append(SCmp("<=" if hii else "<", sv, SConst(hi, base_type)))
        return None if not parts else parts[0] if len(parts) == 1 else SBool("and", tuple(parts))
    key = f"\0mathdomain:{label}:{name or ''}"
    if name:
        key = name if c.unit.shares_name(name) else f"{name} of {c.unit.title}"
        while key in c.refinements or key in c.kinds or key in c.choice_sets:
            key += "'"
    low = "−∞" if lo is None else str(lo)
    high = "∞" if hi is None else str(hi)
    rules = f"{label}: {low}{' inclusive' if loi else ' exclusive'} to {high}{' inclusive' if hii else ' exclusive'}"
    if whole:
        rules += ", whole"
    word = name or display or label
    r = Refinement(key, word, word + "s", base_type, whole=whole,
                   check=check, sym_fn=sym, rule_text=rules, unit=c.unit,
                   line=c.line, bounds=interval)
    c.refinements[key] = r
    if name:
        c.refinement_names[name] = (key, False)
        c.refinement_names[r.plural] = (key, True)
        c.defines("value type", name, c.line, 0, len(name))
    return key


def read_domain_type(c, s, name=None):
    tok = s.peek()
    label = tok.text
    if tok.kind not in ("WORD", "MATH_DOMAIN"):
        return None
    if label == "ℝ" or label.casefold() == "real":
        if (s.peek(1).is_word("is") and s.peek(2).is_word("at") and s.peek(3).is_word("least")
                and s.peek(4).kind == "NUMBER" and s.peek(4).value == 0):
            for _ in range(5):
                s.next()
            return _add_refinement(c, "ℝ≥0", "real", (Fraction(0), True, None, False), name=name,
                                   display="non-negative approximate real number")
        if s.peek(1).is_punct(">=") and s.peek(2).kind == "NUMBER" and s.peek(2).value == 0:
            for _ in range(3):
                s.next()
            return _add_refinement(c, "ℝ≥0", "real", (Fraction(0), True, None, False), name=name,
                                   display="non-negative approximate real number")
        s.next()
        return "real" if name is None else _add_refinement(c, "ℝ", "real", (None, False, None, False), name=name)
    if label not in _DOMAINS and label.lower() not in ("nat", "nat0", "int", "rat"):
        return None
    key = label if label in _DOMAINS else label.lower().capitalize()
    if key not in _DOMAINS:
        return None
    s.next()
    base_type, lo, loi, hi, hii, whole = _DOMAINS[key]
    display = {
        "ℕ": "positive whole number", "Nat": "positive whole number",
        "ℕ₀": "non-negative whole number", "Nat0": "non-negative whole number",
        "ℤ": "integer", "Int": "integer", "ℚ": "rational number", "Rat": "rational number",
    }[key]
    return _add_refinement(c, key, base_type, (lo, loi, hi, hii), whole, name=name, display=display)


def interval_ahead(s, offset=0):
    if s.peek(offset).is_punct("["):
        return True
    if not s.peek(offset).is_punct("("):
        return False
    second = s.peek(offset + 1)
    if second.kind in ("NUMBER", "PERCENT", "MONEY") or second.text in ("+", "-"):
        return True
    return second.kind == "MATH_DOMAIN" and second.text == "∞"

def _endpoint(c, s):
    tok = s.peek()
    sign = 1
    if s.eat_punct("-"):
        sign = -1
    elif s.eat_punct("+"):
        pass
    tok = s.peek()
    if tok.kind == "MATH_DOMAIN" and tok.text == "∞":
        s.next()
        return None, None, "-infinity" if sign < 0 else "infinity"
    if tok.kind == "NUMBER":
        s.next()
        value = tok.value
        unit_expression = c.measure_unit_expression_ahead(s, 0)
        if unit_expression is not None:
            dimensions, scale, count, _, origin = unit_expression
            for _ in range(count):
                s.next()
            return sign * value * scale + origin, _dimensions.type_for(dimensions), None
        return sign * value, "number", None
    if tok.kind == "PERCENT":
        s.next()
        return sign * tok.value, "percent", None
    if tok.kind == "MONEY":
        s.next()
        return sign * tok.value, tok.text[0], None
    s.fail("An interval endpoint must be a number, percent, money amount, measured value or infinity.", tok, teach="refinement")


def read_interval_type(c, s, name=None):
    if not s.peek().is_punct("[", "("):
        return None
    first = s.next()
    opening = first.text
    lo, lo_type, lo_inf = _endpoint(c, s)
    s.expect_punct(",")
    hi, hi_type, hi_inf = _endpoint(c, s)
    closing = s.peek()
    if not closing.is_punct("]", ")"):
        s.fail("Close this interval with ] or ).", closing, teach="refinement")
    s.next()
    if lo_inf:
        if lo_inf != "-infinity":
            s.fail("A lower infinite endpoint must be negative infinity.", closing, teach="refinement")
        if opening == "[":
            s.fail("Infinity cannot be an included endpoint.", closing, teach="refinement")
    if hi_inf:
        if hi_inf != "infinity":
            s.fail("An upper infinite endpoint must be positive infinity.", closing, teach="refinement")
        if closing.text == "]":
            s.fail("Infinity cannot be an included endpoint.", closing, teach="refinement")
    if s.at_word("in") and {lo_type, hi_type} <= {"number", None}:
        s.next()
        dimensions, scale, origin = _shared_unit(c, s)
        lo, hi = (None if end is None else end * scale + origin for end in (lo, hi))
        lo_type = hi_type = _dimensions.type_for(dimensions)
        closing = s.toks[s.i - 1]
    endpoint_types = {x for x in (lo_type, hi_type) if x is not None}
    if len(endpoint_types) > 1:
        s.fail("Both interval endpoints must use the same exact type.", closing, teach="refinement")
    base_type = next(iter(endpoint_types), "number")
    if base_type in c.currency_symbols:
        base_type = c.currency_symbols[base_type]
    interval = (lo, opening == "[", hi, closing.text == "]")
    if c._interval_empty(interval):
        s.fail("This interval contains no values.", closing, teach="refinement")
    label = s.line.text[first.col:closing.end]
    return _add_refinement(c, label, base_type, interval, name=name)


def _shared_unit(c, s):
    """The unit after "in" that both endpoints are written in: degrees Celsius, or just Celsius."""
    written = c.measure_unit_expression_ahead(s, 0)
    if written is not None:
        for _ in range(written[2]):
            s.next()
        return written[0], written[1], written[4]
    tok = s.next()
    found = {id(unit): unit for words, unit in c.measure_registry.units.items() if words.split()[-1:] == [tok.low]}
    if len(found) != 1:
        s.fail(f'I don\'t know the unit "{tok.text}".', tok, hint="Define it first, for example: "
               '"A degree Celsius (plural degrees Celsius) is 1 kelvin with zero at 273.15 kelvins."',
               teach="refinement")
    unit = next(iter(found.values()))
    return unit.dimensions, unit.scale, unit.offset


def names_domain(tok):
    return tok.kind in ("WORD", "MATH_DOMAIN") and (tok.text in _DOMAINS and tok.text not in ("Real", "Int", "Rat"))


def read_property_domain(c, s, left):
    """The refinement after "<property> belongs to", which must hold the property's own type."""
    tok = s.peek()
    key = read_domain_type(c, s) or read_interval_type(c, s)
    if key is None:
        s.fail('After "belongs to" comes an interval such as [0, 10], or a number domain such as ℕ.', tok,
               teach="refinement")
    wanted, own = c.base_prim(key), c.base_prim(left.type)
    if wanted == own:
        return c.refinements.get(key)
    if wanted == "real":
        zero = "$0" if own == "money" else "0"
        s.fail(f"{left.text} is {c.describe(own)}, which is exact, and ℝ is approximate.", tok,
               hint=f'Write "belongs to [{zero}, ∞)" or "is never less than {zero}" instead.', teach="fit")
    s.fail(f"{left.text} is {c.describe(own)}, but this domain holds {c.describe(wanted)}.", tok, teach="fit")


def define_interval_refinement(c, s):
    s.next()
    toks, name = c.read_new_type_words(s, "the name of a value type")
    c.not_an_adjective(s, toks, "the name of a value type")
    ktok = toks[0]
    if c.nouns.clash(name, c.unit) is not None or name in c.choice_names or c.refinement_names.clash(name, c.unit) is not None:
        s.fail_span(f'"{name}" already names a type here.', (ktok.col, toks[-1].end), teach="taken")
    if not s.eat_word("is"):
        s.expect_word("belongs", teach="refinement")
        s.expect_word("to", teach="refinement")
    if read_domain_type(c, s, name=name) is None and read_interval_type(c, s, name=name) is None:
        s.fail("Expected an interval or a number domain here.", teach="refinement")
    c.end(s)
