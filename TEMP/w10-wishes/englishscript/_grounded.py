from __future__ import annotations

import re
from fractions import Fraction

from .lexer import EnglishError
from .runtime import RecordValue, read_reply


def _numeric_tokens(passage, currencies):
    symbols = sorted({"$", "€", "£", "¥"} | {symbol for symbol, _places in currencies.values() if symbol},
                     key=len, reverse=True)
    symbol_pattern = "|".join(re.escape(symbol) for symbol in symbols)
    prefix = rf"(?:{symbol_pattern})?" if symbol_pattern else ""
    codes = set(currencies) | {"USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"}
    code_pattern = "|".join(re.escape(code) for code in sorted(codes, key=len, reverse=True))
    pattern = re.compile(
        rf"(?<![\w.]){prefix}"
        r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
        rf"(?:\s*(?:{code_pattern})\b|%)?(?!\w)",
        re.IGNORECASE,
    )
    return [match.group(0).strip() for match in pattern.finditer(passage)]


def _token_has_matching_currency(token, type_, currencies):
    upper = token.upper()
    clean = token.lstrip("+-").strip()
    symbols = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}
    symbols.update({symbol: code for code, (symbol, _places) in currencies.items() if symbol})
    marker = next((code for symbol, code in sorted(symbols.items(), key=lambda item: len(item[0]), reverse=True)
                   if clean.startswith(symbol)), None)
    if marker is None:
        codes = set(currencies) | {"USD", "EUR", "GBP", "JPY", "CAD", "AUD", "CHF"}
        marker_match = re.search(rf"\b({'|'.join(re.escape(code) for code in codes)})\b", upper)
        if marker_match:
            marker = marker_match.group(1)
    if marker is not None and type_ == "money":
        expected = "USD"
    else:
        expected = type_ if type_ != "money" else "USD"
    return marker is None or marker == expected


def _numeric_value_matches(value, passage, type_, currencies):
    if isinstance(value, bool) or not isinstance(value, (int, float, Fraction)):
        return False
    wanted = Fraction(value)
    for token in _numeric_tokens(passage, currencies):
        if type_ in ("money", *currencies) and not _token_has_matching_currency(token, type_, currencies):
            continue
        parsed = read_reply(token, type_)
        if parsed is not None and parsed == wanted:
            return True
    return False


def _value_is_in_passage(value, passage, type_, currencies):
    if value is None:
        return True
    plain = type_.rstrip("?")
    if plain in ("number", "money", "percent", *currencies):
        return _numeric_value_matches(value, passage, plain, currencies)
    if plain == "date":
        return _text_occurs(str(value), passage)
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
    nested = {}
    for field_name, field_type in source_fields.items():
        nested_key = f"\0grounded-value:{unique}:{field_name}"
        _register_record(c, nested_key, "grounded value", (
            ("value", field_type.rstrip("?") + "?"),
            ("passage", "text?"), ("start", "number?"), ("end", "number?"),
        ), line)
        c.kinds[nested_key].present_together = frozenset(("value", "passage", "start", "end"))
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
    return outer_key, request_key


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


def extract_parsed(c, s, kind, source, *, capture_source=False):
    usage = 'Write: Extract a record from source text and let the result (grounded record) be the result.'
    c.need(s, source)
    if source.type != "text":
        s.fail_span('"Extract ... from ..." expects text to read from.', source.span, teach="types")
    c.check_disclosure_sink(s, source, "a model")
    outer_type, request_type = _derived_types(c, kind.name, kind.fields, s.line)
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
                for field_name, field_type in field_types:
                    candidate = reply.field(field_name)
                    result, complaint = _ground_field(candidate, original, field_name, field_type, c.currencies)
                    if complaint:
                        break
                    grounded.append((field_name, result))
                if complaint is None:
                    env.vars[slot] = RecordValue(outer_type, grounded)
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
        raise EnglishError(complaint or "The extraction could not be grounded.", s.line, stage="run",
                           recoverable=True, problem="ungrounded extraction", teach="ungrounded_extraction")

    from .prover import SExtract

    step.sym = SExtract(slot, name, sf, outer_type, field_types, s.line) if sf is not None else None
    return step
