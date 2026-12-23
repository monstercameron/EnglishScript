from dataclasses import dataclass
from fractions import Fraction
import math
import re

from . import _omission
from .runtime import parse_date, read_match, read_reply

EMAIL_TYPE = "email"
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*"
    r"\.[A-Za-z]{2,}$"
)


def is_email_text(value):
    """Return True when value is a valid email address string."""
    if not isinstance(value, str) or not _EMAIL_RE.fullmatch(value):
        return False
    local = value.split("@", 1)[0]
    return not local.startswith(".") and not local.endswith(".") and ".." not in local


def read_email(raw):
    if not isinstance(raw, str):
        return None
    cleaned = raw.rstrip("\r\n")
    return cleaned if is_email_text(cleaned) else None


def ensure_email_type(compiler):
    """Register the built-in email value type on compiler when not already taken."""
    existing = compiler.refinements.get(EMAIL_TYPE)
    if existing is not None:
        return existing.name
    if EMAIL_TYPE in compiler.kinds or EMAIL_TYPE in compiler.choice_names:
        return None
    from .compiler import Refinement
    unit = compiler.library_units.get("page")
    refinement = Refinement(
        name=EMAIL_TYPE,
        word="email",
        plural="emails",
        base_type="text",
        check=is_email_text,
        sym_fn=None,
        rule_text="must be an email address",
        unit=unit,
    )
    compiler.refinements[EMAIL_TYPE] = refinement
    compiler.refinement_names["email"] = (EMAIL_TYPE, False)
    compiler.refinement_names["emails"] = (EMAIL_TYPE, True)
    builtin = getattr(compiler, "builtin_email_types", None)
    if builtin is None:
        builtin = set()
        compiler.builtin_email_types = builtin
    builtin.add(EMAIL_TYPE)
    return EMAIL_TYPE


def is_email_type(compiler, type_):
    """Return True when type_ is the built-in email type or refines it."""
    builtin = getattr(compiler, "builtin_email_types", ())
    if not builtin:
        return False
    current = type_
    seen = set()
    while current is not None and current not in seen:
        if current in builtin:
            return True
        seen.add(current)
        refinement = compiler.refinements.get(current)
        current = refinement.parent if refinement is not None else None
    return False


class FormFields(dict):
    def __init__(self):
        super().__init__()
        self.form_type = None
        self.form_spec = None


@dataclass(frozen=True)
class FormValue:
    expected: str
    reader: object
    check: object = None
    input_type: str = "text"
    input_mode: str | None = None
    minimum: object = None
    maximum: object = None
    step: object = None
    pattern: object = None
    minimum_length: object = None
    maximum_length: object = None

    def read(self, raw):
        try:
            value = self.reader(raw)
        except (TypeError, ValueError, ArithmeticError):
            return None
        if value is None:
            return None
        if self.check is not None:
            try:
                if not self.check(value):
                    return None
            except Exception:
                return None
        return value


def value_for(world, thing):
    specs = getattr(world, "page_form_values", {})
    spec = specs.get(thing)
    if spec is None:
        return None
    return spec.read(thing.fields.get("wording", ""))


def is_valid(world, thing):
    return value_for(world, thing) is not None


def spec_for(world, thing):
    return getattr(world, "page_form_values", {}).get(thing)


def is_form_kind(compiler, kind):
    page_kind = compiler.kinds.get(kind)
    return _omission.is_page_kind(page_kind, compiler.kinds) and (
        compiler.is_subkind(kind, "field") or compiler.is_subkind(kind, "editor")
    )


def attach(world, thing, spec):
    specs = getattr(world, "page_form_values", None)
    if specs is None:
        specs = {}
        world.page_form_values = specs
    specs[thing] = spec
    return spec


def make_spec(compiler, type_):
    refinement = compiler.refinements.get(type_)
    pattern = compiler.match_kinds.get(type_)
    choices = compiler.choice_sets.get(type_)
    base_type = refinement.base_type if refinement is not None else type_
    if pattern is not None:
        def reader(raw, pattern=pattern):
            matched, value = read_match(raw, False, pattern.program, pattern.parts)
            return value if matched else None
    elif choices is not None:
        by_display = {display.casefold(): value for display, value in zip(choices.displays, choices.choices)}
        reader = lambda raw, by_display=by_display: by_display.get(" ".join(raw.split()).casefold())
    elif base_type == "date":
        reader = parse_date
    elif base_type == "text":
        reader = lambda raw: raw.rstrip("\r\n")
    elif base_type in ("number", "money", "percent", "yes or no") or base_type in compiler.currencies:
        reader = lambda raw, kind=base_type: read_reply(raw, kind)
    else:
        return None
    input_type = "text"
    input_mode = None
    if base_type in ("number", "money", "percent") or base_type in compiler.currencies:
        input_type = "number"
        input_mode = "numeric" if refinement is not None and refinement.whole else "decimal"
    elif base_type == "date":
        input_type = "date"
    elif is_email_type(compiler, type_):
        input_type = "email"
        input_mode = "email"
    minimum = maximum = step = None
    if refinement is not None and refinement.bounds is not None and base_type in ("number", "money", "percent"):
        low, low_inclusive, high, high_inclusive = refinement.bounds
        if low is not None:
            minimum = _numeric_bound(low, low_inclusive, refinement.whole, True)
        if high is not None:
            maximum = _numeric_bound(high, high_inclusive, refinement.whole, False)
        step = "1" if refinement.whole else None
    pattern_ref = refinement.pattern_ref if refinement is not None else pattern
    html_pattern = _html_pattern(pattern_ref) if pattern_ref is not None else None
    minimum_length = maximum_length = None
    if refinement is not None and refinement.length_bounds is not None:
        low, low_inclusive, high, high_inclusive = refinement.length_bounds
        if low is not None:
            minimum_length = _integer_lower_bound(low, low_inclusive)
        if high is not None:
            maximum_length = _integer_upper_bound(high, high_inclusive)
    return FormValue(compiler.type_text(type_), reader,
                     refinement.check if refinement is not None else None,
                     input_type, input_mode, minimum, maximum, step, html_pattern,
                     minimum_length, maximum_length)


def _integer_lower_bound(value, inclusive):
    value = Fraction(value)
    return math.ceil(value) if inclusive else math.floor(value) + 1


def _integer_upper_bound(value, inclusive):
    value = Fraction(value)
    return math.floor(value) if inclusive else math.ceil(value) - 1


def _number_text(value):
    value = Fraction(value)
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        return None
    places = max(twos, fives)
    scaled = value.numerator * (10 ** places) // value.denominator
    if places == 0:
        return str(scaled)
    sign = "-" if scaled < 0 else ""
    digits = str(abs(scaled)).rjust(places + 1, "0")
    whole, decimal = digits[:-places], digits[-places:].rstrip("0")
    return sign + whole + ("." + decimal if decimal else "")


def _numeric_bound(value, inclusive, whole, lower):
    value = Fraction(value)
    if whole:
        adjusted = (_integer_lower_bound(value, inclusive) if lower
                    else _integer_upper_bound(value, inclusive))
        return str(adjusted)
    if not inclusive:
        return None
    return _number_text(value)


def _html_pattern(pattern):
    expression = _pattern_expression(pattern.pieces)
    return expression


def _pattern_expression(piece):
    kind = piece[0]
    if kind == "seq":
        return "".join(_pattern_expression(child) for child in piece[1])
    if kind == "text":
        return "".join("\\" + char if char in r"\^$.*+?()[]{}|" else char
                       for char in piece[1])
    if kind == "one":
        return _character_class(piece[1])
    if kind == "count":
        atom, low, high = _character_class(piece[1]), piece[2], piece[3]
        if low == 1 and high == 1:
            return atom
        if high is None:
            quantifier = "{" + str(low) + ",}"
        elif low == 0 and high == 1:
            quantifier = "?"
        elif low == high:
            quantifier = "{" + str(low) + "}"
        else:
            quantifier = "{" + str(low) + "," + str(high) + "}"
        return "(?:" + atom + ")" + quantifier
    if kind == "perhaps":
        return "(?:" + _pattern_expression(piece[1]) + ")?"
    if kind == "one of":
        return "(?:" + "|".join(_pattern_expression(option) for option in piece[1]) + ")"
    if kind == "pattern":
        return _pattern_expression(piece[1].pieces)
    if kind == "any text":
        return "[\\s\\S]*"
    if kind in ("start", "end"):
        return ""
    return "[\\s\\S]*"


def _character_class(predicate):
    characters = getattr(predicate, "__self__", None)
    if isinstance(characters, frozenset) and getattr(predicate, "__name__", "") == "__contains__":
        return "[" + "".join("\\u{" + format(ord(char), "x") + "}" for char in sorted(characters)) + "]"
    if predicate is str.isalpha:
        return r"\p{L}"
    if predicate is str.isdigit:
        return r"\p{N}"
    defaults = getattr(predicate, "__defaults__", None) or ()
    if len(defaults) == 2 and defaults[0] in (str.isalpha, str.isdigit):
        other = getattr(defaults[1], "__self__", None)
        if isinstance(other, frozenset) and all(char.isdigit() for char in other):
            return r"[\p{L}\p{N}]"
    return r"[\s\S]"


def _matched_type_length(compiler, sentence):
    lengths = []
    for match in (
        compiler.match_generic(sentence),
        compiler.match_contract(sentence, singular_only=True),
        compiler.match_noun(sentence, singular_only=True),
        compiler.match_choice_set(sentence),
        compiler.match_refinement(sentence, singular_only=True),
    ):
        if match is not None:
            lengths.append(match[1])
    return max(lengths, default=0)


def parse_expectation(compiler, sentence, kind):
    if not (compiler.is_subkind(kind.name, "field") or compiler.is_subkind(kind.name, "editor")):
        sentence.fail(f"A {kind.word} cannot expect a typed value.", sentence.peek(), teach="props_of")
    if not sentence.eat_word("expecting"):
        return None, None
    if "value" in kind.fields or "value" in kind.props:
        sentence.fail(f'A {kind.word} already has its own "value" property, so "expecting" would be unclear.',
                      teach="unknown_property")
    if not sentence.eat_word("a", "an"):
        sentence.fail('After "expecting" comes "a" or "an" and a value type.', teach="thing_form")
    type_ = None
    matched_len = _matched_type_length(compiler, sentence)
    if sentence.at_words("email", "address") and matched_len < 2:
        sentence.next()
        sentence.next()
        type_ = ensure_email_type(compiler)
    elif sentence.at_word("email") and matched_len == 0:
        sentence.next()
        type_ = ensure_email_type(compiler)
    if type_ is None:
        type_ = compiler.read_type_name(sentence)
    spec = make_spec(compiler, type_)
    if spec is None:
        sentence.fail(f'"expecting" accepts readable value types, not {compiler.describe(type_)}.',
                      teach="fit")
    return type_, spec
