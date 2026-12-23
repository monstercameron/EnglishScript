from __future__ import annotations

import hashlib
import math
import re
from datetime import date as _Date
from fractions import Fraction

from .lexer import EnglishError
from .runtime import RecordValue, parse_date, read_number


def _numeric_pattern(currencies):
    symbols = {"$", "€", "£", "¥"} | {symbol for symbol, _places in currencies.values() if symbol}
    symbol_pattern = "|".join(re.escape(symbol) for symbol in sorted(symbols, key=len, reverse=True))
    codes = set(currencies) | {"USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"}
    code_pattern = "|".join(re.escape(code) for code in sorted(codes, key=len, reverse=True))
    symbols_part = rf"(?P<prefix_symbol>{symbol_pattern})?" if symbol_pattern else "(?P<prefix_symbol>)"
    suffix_symbol = rf"(?P<suffix_symbol>{symbol_pattern})?" if symbol_pattern else "(?P<suffix_symbol>)"
    return re.compile(
        rf"(?<![\w.,{re.escape(''.join(symbols))}+\-])"
        rf"(?P<sign>[+-]?)(?:(?P<prefix_code>{code_pattern})\b\s*)?{symbols_part}\s*"
        r"(?P<number>(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
        rf"(?:\s*(?P<suffix_code>{code_pattern})\b)?{suffix_symbol}(?P<percent>%)?"
        r"(?![\w]|,\d|\.(?:\d|\.)|[+-])",
        re.IGNORECASE,
    )


def _currency_markers(match, currencies):
    markers = []
    if match.group("prefix_code"):
        markers.append(match.group("prefix_code").upper())
    if match.group("suffix_code"):
        markers.append(match.group("suffix_code").upper())
    symbols = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
    for code, (symbol, _places) in currencies.items():
        if symbol:
            symbols.setdefault(symbol, code)
    for name in ("prefix_symbol", "suffix_symbol"):
        symbol = match.group(name)
        if symbol:
            markers.append(symbols.get(symbol))
    return markers


def _numeric_value_matches(value, passage, type_, currencies):
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        return False
    if isinstance(value, float) and not math.isfinite(value):
        return False
    wanted = Fraction(value)
    pattern = _numeric_pattern(currencies)
    currency_type = type_ in ("money", *currencies)
    expected_currency = "USD" if type_ == "money" else type_
    for match in pattern.finditer(passage):
        if _cuts_numeric_value(passage, match.start(), match.end(), currencies):
            continue
        markers = _currency_markers(match, currencies)
        if len(set(markers)) > 1 or any(marker is None for marker in markers):
            continue
        if markers and (not currency_type or any(marker != expected_currency for marker in markers)):
            continue
        if (match.group("percent") is not None) != (type_ == "percent"):
            continue
        number = read_number(match.group("number"))
        if number is None:
            continue
        if match.group("sign") == "-":
            number = -number
        if type_ == "percent":
            number /= 100
        if number == wanted:
            return True
    return False

_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)
_MONTHS = {form.casefold(): index for index, name in enumerate(_MONTH_NAMES, 1)
           for form in (name, name[:3])}

_ISO_DATE = re.compile(r"(?<!\w)\d{4}-\d{2}-\d{2}(?!\w)")
_TEXT_DATE = re.compile(
    r"(?<!\w)(?P<month>[A-Za-z]{3,9})\.?\s+"
    r"(?P<day>\d{1,2})(?P<suffix>st|nd|rd|th)?(?:,\s*|\s+)"
    r"(?P<year>\d{4})(?!\w)", re.IGNORECASE,
)


def _date_value_matches(value, passage):
    if isinstance(value, _Date):
        expected = value
    elif isinstance(value, str):
        expected = parse_date(value)
    else:
        return False
    if expected is None:
        return False
    for match in _ISO_DATE.finditer(passage):
        if parse_date(match.group(0)) == expected:
            return True
    for match in _TEXT_DATE.finditer(passage):
        month = _MONTHS.get(match.group("month").casefold())
        if month is None:
            continue
        day = int(match.group("day"))
        suffix = match.group("suffix")
        expected_suffix = "th" if 10 <= day % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(day % 10, "th")
        if suffix and suffix.casefold() != expected_suffix:
            continue
        try:
            parsed = _Date(int(match.group("year")), month, day)
        except ValueError:
            continue
        if parsed == expected:
            return True
    return False


def _value_is_in_passage(value, passage, type_, currencies):
    if value is None:
        return True
    plain = type_.rstrip("?")
    if plain in ("number", "money", "percent", *currencies):
        return _numeric_value_matches(value, passage, plain, currencies)
    if plain == "date":
        return _date_value_matches(value, passage)
    if plain == "yes or no":
        expected = "yes" if value else "no"
        return re.search(rf"(?<!\w){expected}(?!\w)", passage, re.IGNORECASE) is not None
    if isinstance(value, str):
        return _text_occurs(value, passage)
    return _text_occurs(str(value), passage)


def _text_occurs(value, passage):
    token = value
    if not token.strip():
        return False
    before = r"(?<!\w)" if token[0].isalnum() or token[0] == "_" else ""
    after = r"(?!\w)" if token[-1].isalnum() or token[-1] == "_" else ""
    return re.search(before + re.escape(token) + after, passage) is not None


def _occurrences(source, passage):
    start = 0
    while True:
        index = source.find(passage, start)
        if index < 0:
            return
        yield index + 1
        start = index + 1



def _cuts_numeric_value(source, start, end, currencies):
    symbols = {"$", "€", "£", "¥"} | {symbol for symbol, _places in currencies.values() if symbol}
    codes = set(currencies) | {"USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"}
    if start > 0:
        char = source[start - 1]
        if char.isalnum() or char in symbols or char in "+-" or char == ".":
            return True
        if char == "," and start < len(source) and source[start].isdigit() and start > 1 and source[start - 2].isdigit():
            return True
    left = start - 1
    while left >= 0 and source[left].isspace():
        left -= 1
    if left >= 0:
        char = source[left]
        if char in symbols or char in "+-":
            return True
        if char.isalpha():
            word_end = left + 1
            while left >= 0 and source[left].isalpha():
                left -= 1
            if source[left + 1:word_end].upper() in codes:
                return True
    if end < len(source):
        char = source[end]
        if char.isalnum() or char in symbols or char in "+-":
            return True
        if char == "." and end + 1 < len(source) and source[end + 1] in ".0123456789":
            return True
        if char == "," and end + 1 < len(source) and source[end + 1].isdigit():
            return True
    right = end
    while right < len(source) and source[right].isspace():
        right += 1
    if right < len(source):
        char = source[right]
        if char in symbols or char in "+-":
            return True
        if char.isalpha():
            word_end = right
            while word_end < len(source) and source[word_end].isalpha():
                word_end += 1
            if source[right:word_end].upper() in codes:
                return True
    return False

def _ground_field(candidate, source, field_name, field_type, currencies):
    if not isinstance(candidate, RecordValue):
        return None, f'The reply for "{field_name}" was not a record.'
    value = candidate.field("value")
    passage = candidate.field("passage")
    approximate = candidate.field("start")
    if value is None:
        if passage is not None or approximate is not None:
            return None, f'The reply for "{field_name}" gave a passage without a value.'
        return RecordValue("grounded value", (
            ("value", None), ("passage", None), ("start", None), ("end", None),
        )), None
    if not isinstance(passage, str) or not passage:
        return None, f'The quoted passage for "{field_name}" must be exact, non-empty text from the source.'
    starts = tuple(_occurrences(source, passage))
    if not starts:
        return None, f'The quoted passage for "{field_name}" does not appear word-for-word in the source text.'
    if approximate is not None:
        if isinstance(approximate, bool) or not isinstance(approximate, (int, float, Fraction)):
            return None, f'The approximate start for "{field_name}" must be a number.'
        approximate = Fraction(approximate)
        if approximate.denominator != 1 or approximate < 1:
            return None, f'The approximate start for "{field_name}" must be a positive whole number.'
        approximate = int(approximate)
        start = min(starts, key=lambda pos: (abs(pos - approximate), pos))
    else:
        start = starts[0]
    plain_type = field_type.rstrip("?")
    if plain_type in ("number", "money", "percent", *currencies) and _cuts_numeric_value(source, start - 1, start - 1 + len(passage), currencies):
        return None, f'The quoted passage for "{field_name}" cuts through a numeric or currency value in the source.'
    if not _value_is_in_passage(value, passage, field_type, currencies):
        return None, f'The quoted passage for "{field_name}" does not support the extracted value.'
    return RecordValue("grounded value", (
        ("value", value), ("passage", passage), ("start", start),
        ("end", start + len(passage) - 1),
    )), None


def _register_record(c, key, word, fields, line):
    from .compiler import Kind, View

    kind = Kind(key, word + "s", line, word=word, is_record=True, unit=c.unit)
    kind.fields = dict(fields)
    kind.props = View(lambda _word, _value: False)
    kind.adjectives = View(lambda _word, _value: False)
    c.kinds[key] = kind
    return key


def _derived_types(c, source_kind, source_fields, line):
    unique = f"{c.unit.number if c.unit else 0}:{source_kind}:{line.number}"
    outer_key = "\0grounded:" + unique
    outer_word = "grounded " + c.kinds[source_kind].word
    provenance_key = "\0grounded-provenance:" + unique
    _register_record(c, provenance_key, "extracted provenance", (
        ("origin", "text"), ("start", "number"), ("end", "number"),
    ), line)
    c.kinds[provenance_key].sealed_evidence = True
    nested = {}
    for field_name, field_type in source_fields.items():
        nested_key = f"\0grounded-value:{unique}:{field_name}"
        _register_record(c, nested_key, "grounded value", (
            ("value", field_type.rstrip("?") + "?"),
            ("passage", "text?"), ("start", "number?"), ("end", "number?"),
            ("provenance", provenance_key + "?"),
        ), line)
        c.kinds[nested_key].present_together = frozenset(("value", "passage", "start", "end", "provenance"))
        c.kinds[nested_key].sealed_evidence = True
        nested[field_name] = nested_key
    _register_record(c, outer_key, outer_word, nested.items(), line)
    c.kinds[outer_key].sealed_evidence = True
    request_key = "\0grounded-request:" + unique
    request_fields = []
    request_nested = {}
    for field_name, field_type in source_fields.items():
        request_nested_key = f"\0grounded-request-field:{unique}:{field_name}"
        _register_record(c, request_nested_key, "extraction request", (
            ("value", field_type.rstrip("?") + "?"),
            ("passage", "text?"), ("start", "number?"),
        ), line)
        request_fields.append((field_name, request_nested_key))
        request_nested[field_name] = request_nested_key
    _register_record(c, request_key, "extraction request", request_fields, line)
    c.kinds[outer_key].private_fields = set(c.kinds[source_kind].private_fields)
    return outer_key, request_key, provenance_key


def _parse_name_and_type(c, s, wanted_type, usage):
    from .compiler import base

    s.expect_word("and", hint=usage, teach="model_form")
    s.expect_word("let", hint=usage, teach="model_form")
    s.eat_word("the")
    toks = []
    while s.peek().kind == "WORD" and not s.at_word("be"):
        toks.append(s.next())
    if not toks:
        s.fail(f'After "and let" comes a name for the extraction.', hint=usage, teach="model_form")
    c.check_new_name(s, toks, "a name")
    name = " ".join(token.low for token in toks)
    c.name_is_new(s, name, toks[0], local=c.scope is not c.globals,
                  hint="Choose a new name for the extraction.")
    c.not_an_adjective(s, toks, "the name of a variable")
    if s.eat_punct("("):
        said_type = []
        while not s.at_end() and not s.peek().is_punct(")"):
            said_type.append(s.next())
        s.expect_punct(")")
        expected = "grounded " + c.kinds[base(wanted_type)].word.removeprefix("grounded ")
        if " ".join(token.low for token in said_type) != expected:
            s.fail(f'The result of Extract is {c.describe(wanted_type)}, not "{" ".join(t.text for t in said_type)}".',
                   said_type[0] if said_type else s.peek(), teach="types")
    for word in ("be", "the", "result"):
        s.expect_word(word, hint=usage, teach="model_form")
    c.made(name, "a variable", s.line)
    return name, toks


def extract(c, s):
    usage = 'Write: Extract a record from source text and let the result (grounded record) be the result.'
    s.expect_word("extract", hint=usage, teach="model_form")
    s.eat_word("a", "an")
    kind_match = c.match_noun(s, singular_only=True)
    if kind_match is None:
        s.fail('Extract needs a record kind, such as "an invoice info".', s.peek(), teach="types")
    _, word_count, source_kind, _ = kind_match
    for _ in range(word_count):
        s.next()
    kind = c.kinds[source_kind]
    if not kind.is_record:
        s.fail(f'"Extract" fills a record type, such as "a {kind.word}".', s.peek(-1), teach="types")
    s.expect_word("from", hint=usage, teach="model_form")
    source = c.expr(s)
    return extract_parsed(c, s, kind, source)


def extract_parsed(c, s, kind, source, *, capture_source=False, broken=None):
    usage = 'Write: Extract a record from source text and let the result (grounded record) be the result.'
    c.need(s, source)
    if not c.fits(source.type, "text"):
        s.fail_span('"Extract ... from ..." expects text to read from.', source.span, teach="types")
    c.check_disclosure_sink(s, source, "a model")
    outer_type, request_type, provenance_type = _derived_types(c, kind.name, kind.fields, s.line)
    name, toks = _parse_name_and_type(c, s, outer_type, usage)
    c.end(s)
    slot = c.bind_reply(s, name, toks, outer_type, source="grounded extraction",
                        integrity="unverified", integrity_from="a grounded extraction")
    c.propagate_privacy(c.scope.names[slot], source)
    shape = c.reply_shape(request_type)
    if shape is None:
        s.fail('Extract cannot ask for this record because its fields cannot be read from JSON.', teach="model_form")
    qf, sf = source.fn, source.sym
    field_types = tuple(kind.fields.items())
    model_question = "Extract each field from the source text. For each field, give its typed value, an exact non-empty quoted passage that supports it, and an approximate 1-based start offset; use null for a field that is absent."
    c.asking = True
    c.record_effect("model", s.line)

    source_slot = f"\0extract-source:{slot}:{s.line.number}"
    missing = object()

    def step(env):
        from . import compiler

        if env.world.model is None and env.world.active_handler("model") is None:
            raise compiler.no_model()
        original = env.vars.get(source_slot, missing)
        if original is missing:
            original = qf(env)
            env.vars[source_slot] = original
        if not isinstance(original, str):
            env.vars.pop(source_slot, None)
            raise EnglishError('"Extract ... from ..." expects text to read from.', s.line, stage="run", recoverable=True)
        origin_id = "sha256:" + hashlib.sha256(original.encode("utf-8")).hexdigest()
        attempt_key = ("extract-attempt", slot, s.line.number)
        complaint_key = ("extract-complaint", slot, s.line.number)
        attempt = env.world.answers.get(attempt_key, 0)
        complaint = env.world.answers.get(complaint_key)
        try:
            while attempt < 3:
                question = model_question
                if attempt:
                    question += f" Correction after attempt {attempt}: " + complaint
                reply = compiler.ask_model(env.world, question, original, shape)
                grounded = []
                complaint = None
                rule_broken = False
                for field_name, field_type in field_types:
                    candidate = reply.field(field_name)
                    result, complaint = _ground_field(candidate, original, field_name, field_type, c.currencies)
                    if complaint:
                        break
                    grounded.append((field_name, result))
                if complaint is None:
                    completed = []
                    for field_name, result in grounded:
                        if result.field("value") is None:
                            provenance = None
                        else:
                            provenance = RecordValue(provenance_type, (
                                ("origin", origin_id), ("start", result.field("start")),
                                ("end", result.field("end")),
                            ))
                        completed.append((field_name, RecordValue(
                            result.kind, result.fields + (("provenance", provenance),),
                        )))
                    found = RecordValue(outer_type, completed)
                    complaint = broken(env, found) if broken is not None else None
                    rule_broken = complaint is not None
                if complaint is None:
                    env.vars[slot] = found
                    env.vars.pop(source_slot, None)
                    env.world.answers.pop(attempt_key, None)
                    env.world.answers.pop(complaint_key, None)
                    return original if capture_source else None
                if attempt == 2:
                    break
                attempt += 1
                env.world.answers[attempt_key] = attempt
                env.world.answers[complaint_key] = complaint
        except compiler._NeedAnswer:
            raise
        except Exception:
            env.vars.pop(source_slot, None)
            env.world.answers.pop(attempt_key, None)
            env.world.answers.pop(complaint_key, None)
            raise
        env.vars.pop(source_slot, None)
        env.world.answers.pop(attempt_key, None)
        env.world.answers.pop(complaint_key, None)
        if rule_broken:
            raise EnglishError(complaint, s.line, stage="run", recoverable=True, problem="must rule", teach="unmet_quality")
        raise EnglishError(complaint or "The extraction could not be grounded.", s.line, stage="run",
                           recoverable=True, problem="ungrounded extraction", teach="ungrounded_extraction")

    from .prover import SExtract

    step.sym = SExtract(slot, name, sf, outer_type, field_types, s.line) if sf is not None else None
    return step
