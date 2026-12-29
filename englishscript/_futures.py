"""Forecasts written "Imagine <label> over <n> days:", the choice between them, and where the choice turns."""

import json
from fractions import Fraction

from . import _naming
from .lexer import EnglishError

MAX_ROWS = 64
MAX_OPTIONS = 8
PERIODS = {"day": 1, "days": 1, "week": 7, "weeks": 7}
COUNTS = {"no": 0, "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
          "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
MONEY_FIELDS = ("expected contribution", "worst contribution", "best contribution", "cost today",
                "later contribution", "later cost")
ROW_WORDS = frozenset(("have", "has", "a", "an", "no", "with", "without", "and", "on", "day", "neither", "nothing"))
ROW_USAGE = 'An outcome is a chance and what happens, such as "20% return with one contact." or "20% have neither.".'


def _horizon_at(s):
    toks = s.toks
    if len(toks) < 5 or s.line.terminator != ":":
        return None
    over, number, period = toks[-4], toks[-3], toks[-2]
    if not (over.is_word("over") and number.kind == "NUMBER" and period.is_word(*PERIODS)):
        return None
    if number.value.denominator != 1 or number.value < 1:
        return None
    return int(number.value) * PERIODS[period.low]


def forecast_ahead(s):
    return s.peek().is_word("imagine") and _horizon_at(s) is not None


def comparison_ahead(s):
    return s.peek().is_word("compare") and _horizon_at(s) is not None


def turning_point_ahead(s):
    return s.at_words("explain", "when", "the", "choice", "of")


def _sentence(line, tokens=None):
    from .compiler import Sentence

    return Sentence(line, line.tokens if tokens is None else [*tokens, line.tokens[-1]])


def _value(c, line, tokens, sources, maybe=False):
    s = _sentence(line, tokens)
    value = c.expr(s)
    if not (maybe and value.type.endswith("?")):
        c.need(s, value)
    c.end(s)
    sources.append(value)
    return value


def _phrase(tokens):
    words = [t.text.lower() for t in tokens]
    while words and words[0] == "the":
        words = words[1:]
    return " ".join(words)


def _currencies(types):
    return " and ".join("$" if one == "money" else one for one in sorted(types))


def _fail(line, message, hint=None):
    raise EnglishError(message, line, teach="fit", hint=hint)


def _same_word(token, word, plural=False):
    return token.kind == "WORD" and (token.low == word or plural and token.low in (word + "s", word + "es"))


def _event_at(tokens, i, events):
    for name in sorted(events, key=len, reverse=True):
        words = name.split()
        if i + len(words) <= len(tokens) and all(
                _same_word(tokens[i + k], word, k == len(words) - 1) for k, word in enumerate(words)):
            return name, i + len(words)
    return None, i


def _outcome(line, tokens, events):
    """(how many of each event, the day of each one placed), or None where this isn't an outcome."""
    i, n = 0, len(tokens)
    if i < n and tokens[i].is_word("have", "has"):
        i += 1
    if i == n - 1 and tokens[i].is_word("neither", "nothing"):
        return {}, {}
    counts, days, twice = {}, {}, None
    while i < n:
        without = tokens[i].is_word("without")
        if without:
            i += 1
        count = None
        if i < n and tokens[i].kind == "NUMBER" and tokens[i].value.denominator == 1:
            count, i = int(tokens[i].value), i + 1
        elif i < n and tokens[i].kind == "WORD" and tokens[i].low in COUNTS:
            count, i = COUNTS[tokens[i].low], i + 1
        name, i = _event_at(tokens, i, events)
        if name is None or without and count not in (None, 1):
            return None
        if name in counts:
            twice = name
        counts[name] = 0 if without else 1 if count is None else count
        if i + 2 < n and tokens[i].is_word("on") and tokens[i + 1].is_word("day") and tokens[i + 2].kind == "NUMBER":
            days[name], i = tokens[i + 2].value, i + 3
        if i == n:
            break
        separated = False
        while i < n and (tokens[i].is_punct(",") or tokens[i].is_word("and", "with")):
            i, separated = i + 1, True
        if not (separated or i < n and tokens[i].is_word("without")):
            return None
    if not counts:
        return None
    if twice is not None:
        _fail(line, f'"{twice}" is listed twice in this outcome. Say how many once.')
    return {name: count for name, count in counts.items() if count}, days


def _terms(tokens, sign=1):
    """A sum or difference as (sign, its part), so a chance can be followed as one of its parts varies."""
    parts, depth, start, current = [], 0, 0, sign
    for i, token in enumerate(tokens):
        if token.is_punct("("):
            depth += 1
        elif token.is_punct(")"):
            depth -= 1
        elif depth == 0 and i > start and (token.is_punct("+") or token.is_punct("-")
                                           or token.is_word("plus", "minus")):
            parts.append((current, tokens[start:i]))
            current = sign if token.is_punct("+") or token.is_word("plus") else -sign
            start = i + 1
    parts.append((current, tokens[start:]))
    found = []
    for part_sign, part in parts:
        if len(part) > 2 and part[0].is_punct("(") and part[-1].is_punct(")") and _closes_at_the_end(part):
            found.extend(_terms(part[1:-1], part_sign))
        elif len(part) > 1 and (part[0].is_punct("-") or part[0].is_word("minus")):
            found.extend(_terms(part[1:], -part_sign))
        elif part:
            found.append((part_sign, part))
    return found


def _closes_at_the_end(part):
    depth = 0
    for i, token in enumerate(part):
        depth += 1 if token.is_punct("(") else -1 if token.is_punct(")") else 0
        if depth == 0:
            return i == len(part) - 1
    return False


def _record_kind(c, key, word, fields):
    from .compiler import Kind

    if key not in c.kinds:
        kind = Kind(key, word + "s", None, word=word, is_record=True)
        kind.unit = None
        kind.fields.update(fields)
        kind.private_fields = set()
        c.kinds[key] = kind
        c.member_names.update(fields)
    return key


def _forecast_kind(c, amount_type, optional, horizon):
    mark = "?" if optional else ""
    word = f"forecast over {horizon} days" + ("" if amount_type == "money" else f" in {amount_type}")
    fields = {name: amount_type + mark for name in MONEY_FIELDS}
    fields.update({"loss chance": "percent" + mark, "breakdown": "text", "gap": "text?", "workings": "text"})
    return _record_kind(c, f"\0forecast:{amount_type}{mark}:{horizon}", word, fields)


def _decimals(amount_type):
    from .runtime import active_currencies

    return 2 if amount_type == "money" else active_currencies()[amount_type][1]


def _read_name(c, line, words):
    s = _sentence(line)
    tokens = []
    if s.eat_word("let"):
        while s.peek().kind == "WORD" and not s.at_word("be"):
            tokens.append(s.next())
        for word in ("be", "the"):
            s.expect_word(word, teach="sentence_form", hint=f"Write: Let <name> be the {words[-1]}.")
        s.next()
    else:
        for word in words:
            s.expect_word(word, teach="sentence_form",
                          hint=f'Write: {" ".join(words).capitalize()} <name>.')
        while s.peek().kind == "WORD":
            tokens.append(s.next())
    if tokens and tokens[0].is_word("the"):
        tokens = tokens[1:]
    if not tokens:
        _fail(line, f'"{" ".join(words).capitalize()}" needs a name after it.')
    c.end(s)
    c.check_new_name(s, tokens, "a variable")
    return " ".join(t.low for t in tokens), tokens


def _bind(c, line, name, tokens, kind, sources, what, fails=False):
    from .compiler import Expr

    meta = Expr(kind, None)
    c.propagate_privacy(meta, *sources)
    if fails:
        c.record_oracle_dep(*sources)
    integrity = "unverified" if meta.integrity == "verified" else meta.integrity
    slot = c.bind_reply(_sentence(line), name, tokens, kind, what, integrity=integrity,
                        integrity_from=meta.integrity_from or what)
    binding = c.scope.names[slot]
    binding.let = True
    for attribute in ("protected", "protected_from", "role_deps", "global_deps", "source_deps", "call_deps",
                      "field_deps"):
        setattr(binding, attribute, getattr(meta, attribute))
    binding.imagined = True
    return slot


def _worked_out(c, line, slot, name, kind, sources, fails=False, shown=()):
    """`shown` are values that are only told of in what the forecast says about itself."""
    from ._dependencies import recorded
    from ._private_flow import note_failable
    from .prover import SAssign, SMayFail, SSeq, SUnknown

    answer = recorded(SUnknown(kind, "the answer of a forecast"), *sources, *shown)
    made = SAssign("var", slot, None, answer, line, name=name, val_type=kind)
    if not fails:
        return SSeq((made,))
    note_failable(c, tuple(sources))
    return SSeq((recorded(SMayFail("a forecast can fail", line), *sources, *shown), made))


def _without_effects(c, line, effects, what):
    if (effects.direct_effects or effects.direct_unmocked_effects or effects.direct_asks_user is not None
            or effects.direct_reads_external is not None):
        _fail(line, f"A sentence of {what} cannot ask, read or write anything outside the program.")


def _problem(line, message):
    return EnglishError(message, line, stage="run", recoverable=True, teach="fit")


def _amount_type(c, line, value):
    from .compiler import base

    type_ = base(value.type) if value.type.endswith("?") else value.type
    if type_ != "money" and type_ not in c.currencies:
        _fail(line, f"An amount here must be money, not {c.describe(value.type)}.")
    return type_


def forecast(c, s):
    from .compiler import Effects

    line = s.line
    horizon = _horizon_at(s)
    if len(s.toks) == 5:
        _fail(line, 'Say what is being imagined, as in "Imagine granting the upgrade over 90 days:".')
    c.needs_block(s, True)
    while not s.at_end():
        s.next()

    spend, events, table, call = None, {}, None, None
    sources, amount_types = [], set()
    effects = Effects()
    with c.recording(effects):
        for child in line.children:
            toks = child.tokens[:-1]
            first = toks[0].low if toks and toks[0].kind == "WORD" else None
            if first == "consider" and [t.text.lower() for t in toks[1:]] == ["these", "outcomes"]:
                if table is not None:
                    _fail(child, "A forecast has one table of outcomes.")
                if child.terminator != ":" or not child.children:
                    _fail(child, 'List the outcomes under "Consider these outcomes:".')
                table = child
                continue
            if child.children:
                _fail(child, "Only the table of outcomes has a block of its own here.")
            if first == "spend" and len(toks) > 2 and toks[-1].is_word("today"):
                if spend is not None:
                    _fail(child, "What is spent today is already stated above.")
                value = _value(c, child, toks[1:-1], sources, maybe=True)
                amount_types.add(_amount_type(c, child, value))
                spend = value, _phrase(toks[1:-1])
            elif first == "within" and len(toks) > 6 and toks[1].kind == "NUMBER" and toks[2].is_word(*PERIODS):
                days = toks[1].value * PERIODS[toks[2].low]
                rest = toks[4:] if toks[3].is_punct(",") else toks[3:]
                verb = next((i for i, t in enumerate(rest) if t.is_word("costs", "contributes", "earns")), None)
                if verb is None or verb < 2 or not rest[0].is_word("each", "a", "an") or verb == len(rest) - 1:
                    _fail(child, 'Write: Within 7 days, each contact costs $5.')
                name = " ".join(t.low for t in rest[1:verb])
                if name in events or name + "s" in events or name.removesuffix("s") in events:
                    _fail(child, f'What each "{name}" is worth is already stated above.')
                if not 1 <= days <= horizon:
                    _fail(child, f"This window is {days} days, and the forecast covers {horizon}.")
                value = _value(c, child, rest[verb + 1:], sources, maybe=True)
                amount_types.add(_amount_type(c, child, value))
                events[name] = {"days": int(days), "sign": -1 if rest[verb].is_word("costs") else 1,
                                "value": value, "words": _phrase(rest[verb + 1:])}
            elif first == "call" or _naming.names([t.low for t in toks], "forecast"):
                if call is not None:
                    _fail(child, "A forecast is named once.")
                call = child
            else:
                _fail(child, 'A forecast takes "Spend $8 today.", "Within 90 days, each return contributes $50.", '
                      '"Consider these outcomes:" and "Let <name> be the forecast.".')
        if table is None:
            _fail(line, 'A forecast needs "Consider these outcomes:" with a chance for each.')
        if call is None:
            _fail(line, 'A forecast ends by naming it: "Let express service be the forecast.".')
        if len(amount_types) > 1:
            _fail(line, f"A forecast is in one currency, and this one has {_currencies(amount_types)}.",
                  hint="Write every amount in the same currency.")
        rows = _rows(c, table, events, sources)
    _without_effects(c, line, effects, "a forecast")
    amount_type = amount_types.pop() if amount_types else "money"
    optional = any(source.type.endswith("?") for source in sources)

    chances = [row["weight"] for row in rows]
    if all(chance.literal for chance in chances):
        given = [chance.fn(None) for chance in chances]
        if any(share < 0 for share in given):
            _fail(table, "A chance can't be below 0%.")
        if sum(given) != 1:
            _fail(table, f"The chances of these outcomes total {_percent(sum(given))}, not 100%.",
                  hint="Give every outcome, including the one where nothing happens.")

    name, tokens = _read_name(c, call, ("call", "the", "forecast"))
    kind = _forecast_kind(c, amount_type, optional, horizon)
    slot = _bind(c, call, name, tokens, kind, sources, "a forecast", fails=True)
    scale = 10 ** _decimals(amount_type)

    def amount(env, value):
        found = value.fn(env)
        if found is not None and found < 0:
            raise _problem(line, 'An amount here can\'t be less than zero. Say "costs" or "contributes" instead.')
        return found

    def execute(env):
        cost = Fraction(0) if spend is None else amount(env, spend[0])
        units = {event: amount(env, info["value"]) for event, info in events.items()}
        gaps = []
        if cost is None:
            gaps.append("what is spent today is missing")
        gaps.extend(f'what each "{event}" is worth is missing' for event, unit in units.items() if unit is None)
        table_of = []
        for row in rows:
            share = row["weight"].fn(env)
            if share is None:
                gaps.append(f'the chance of "{row["says"]}" is missing')
            elif share < 0:
                raise _problem(row["line"], "A chance can't be below 0%.")
            net = None
            if cost is not None and all(units[event] is not None for event in row["counts"]):
                net = sum((events[event]["sign"] * units[event] * count
                           for event, count in row["counts"].items()), Fraction(0)) - cost
            terms = []
            for sign, key, part in row["terms"]:
                held = part.fn(env) if part is not None else None
                terms.append([sign, key, None if held is None else str(held)])
            table_of.append({"says": row["says"], "counts": row["counts"], "chance": share, "net": net,
                             "terms": terms})
        complete = not gaps
        if complete and sum(row["chance"] for row in table_of) != 1:
            raise _problem(table, "The chances of these outcomes don't total 100%.")
        values = dict.fromkeys((*MONEY_FIELDS, "loss chance"))
        values["cost today"] = cost
        if complete:
            possible = [row for row in table_of if row["chance"] > 0]
            later = {sign: sum((row["chance"] * sum((units[event] * count for event, count in row["counts"].items()
                                                     if events[event]["sign"] == sign), Fraction(0))
                                for row in possible), Fraction(0)) for sign in (1, -1)}
            values.update({
                "expected contribution": later[1] - later[-1] - cost,
                "worst contribution": min(row["net"] for row in possible),
                "best contribution": max(row["net"] for row in possible),
                "later contribution": later[1], "later cost": later[-1],
                "loss chance": sum((row["chance"] for row in possible if row["net"] < 0), Fraction(0)),
            })
            if any((values[field] * scale).denominator != 1 for field in MONEY_FIELDS):
                raise _problem(line, "A total of this forecast comes to a fraction of a cent, which money can't "
                               "hold. Use amounts or chances that come out in whole cents.")
        workings = {
            "name": name, "horizon": horizon, "currency": amount_type, "cost today": _text(cost),
            "events": {event: {"days": info["days"], "each": _text(units[event]), "sign": info["sign"],
                               "words": info["words"]} for event, info in events.items()},
            "spend words": "" if spend is None else spend[1],
            "expected": _text(values["expected contribution"]), "gaps": gaps,
            "outcomes": [{**row, "chance": _text(row["chance"]), "net": _text(row["net"])} for row in table_of],
        }
        fields = [(field, values[field]) for field in (*MONEY_FIELDS, "loss chance")]
        fields.append(("breakdown", _breakdown(name, horizon, amount_type, values, events, units, table_of, gaps)))
        fields.append(("gap", "; ".join(gaps) if gaps else None))
        fields.append(("workings", json.dumps(workings)))
        env.vars[slot] = _record(kind, fields)

    shown = [value for row in rows for _, _, value in row["terms"] if value is not None]
    execute.sym = _worked_out(c, line, slot, name, kind, sources, fails=True, shown=shown)
    return execute


def _rows(c, table, events, sources):
    if len(table.children) > MAX_ROWS:
        _fail(table, f"A table of outcomes has at most {MAX_ROWS} rows, and this one has {len(table.children)}.")
    rows, seen = [], {}
    for child in table.children:
        if child.children:
            _fail(child, "A row of this table has no block of its own.")
        toks = child.tokens[:-1]
        found = next(((i, outcome) for i in range(1, len(toks))
                      if (outcome := _outcome(child, toks[i:], events)) is not None), None)
        if found is None:
            known = ", ".join(events) or "none yet"
            having = next((i for i, token in enumerate(toks) if token.is_word("have", "has")), len(toks))
            strange = next((token.text for token in toks[having:] if token.kind == "WORD" and token.low not in COUNTS
                            and token.low not in ROW_WORDS
                            and not any(_same_word(token, word, True) for event in events for word in event.split())), None)
            said = "" if strange is None else f'"{strange}" isn\'t an event of this forecast. '
            _fail(child, said + ROW_USAGE,
                  hint=f'Every event needs its "Within ..." sentence first. Events here: {known}.')
        split, (counts, days) = found
        for event, day in days.items():
            if day.denominator != 1 or not 1 <= day <= events[event]["days"]:
                _fail(child, f'Day {day} is outside the {events[event]["days"]} days in which a "{event}" counts.')
        same = tuple(sorted(counts.items()))
        if same in seen:
            _fail(child, "This outcome is already in the table. Add the two chances into one row.")
        seen[same] = child
        weight = _value(c, child, toks[:split], sources, maybe=True)
        if weight.type.rstrip("?") != "percent":
            _fail(child, f'A chance is a percentage such as "20%", not {c.describe(weight.type)}.')
        terms = []
        parts = _terms(toks[:split])
        for sign, part in parts:
            if len(parts) == 1:
                terms.append((sign, _phrase(part), weight))
                continue
            value = _value(c, child, part, [], maybe=True) if _reads_alone(part) else None
            terms.append((sign, _phrase(part), value))
        says = " ".join(child.text.strip().rstrip(".").split())
        rows.append({"line": child, "weight": weight, "terms": terms, "counts": counts, "says": says})
    return rows


def _reads_alone(part):
    return not any(t.is_word("of", "or", "times", "divided") for t in part) and not any(
        t.is_punct("*") or t.is_punct("/") for t in part)


def _record(kind, fields):
    from .runtime import RecordValue

    return RecordValue(kind, tuple(fields))


def _text(value):
    return None if value is None else str(value)


def _percent(value):
    scaled_by = value * 100 * 1000000
    if scaled_by.denominator != 1:
        return f"{value * 100}%"
    whole = value * 100
    if whole.denominator == 1:
        return f"{whole.numerator}%"
    return f"{float(whole):.6f}".rstrip("0") + "%"


def _money(value, amount_type):
    from .runtime import fmt

    return "unknown" if value is None else fmt(value, amount_type)


def _breakdown(name, horizon, amount_type, values, events, units, table, gaps):
    said = [f"{name}, over {horizon} days, if the stated chances hold."]
    said.append(f"Spent today: {_money(values['cost today'], amount_type)}.")
    for event, info in events.items():
        often = sum((row["chance"] * row["counts"].get(event, 0) for row in table if row["chance"] is not None),
                    Fraction(0))
        unknown = any(row["chance"] is None and row["counts"].get(event, 0) for row in table)
        total = None if unknown or units[event] is None else often * units[event] * info["sign"]
        said.append(f"{event.capitalize()} within {info['days']} days: "
                    f"{'an unknown number' if unknown else _percent(often)} expected, "
                    f"{_money(units[event], amount_type)} each, {_money(total, amount_type)}.")
    for row in table:
        chance = "an unknown chance" if row["chance"] is None else _percent(row["chance"])
        said.append(f"Outcome with {chance}: {_money(row['net'], amount_type)}.")
    if gaps:
        said.append("Incomplete: " + "; ".join(gaps) + ".")
    else:
        said.append(f"Expected contribution: {_money(values['expected contribution'], amount_type)}. Worst: "
                    f"{_money(values['worst contribution'], amount_type)}. Chance of a loss: "
                    f"{_percent(values['loss chance'])}.")
    return "\n".join(said)


def _is_forecast(value):
    return value.type.startswith("\0forecast:")


def comparison(c, s):
    from .compiler import Effects

    line = s.line
    horizon = _horizon_at(s)
    c.needs_block(s, True)
    named = s.toks[1:-4]
    while not s.at_end():
        s.next()
    parts, part = [], []
    for token in named:
        if token.is_word("and") or token.is_punct(","):
            if part:
                parts.append(part)
            part = []
        else:
            part.append(token)
    parts.append(part)
    parts = [part for part in parts if part]
    if not 2 <= len(parts) <= MAX_OPTIONS:
        _fail(line, f"Compare from 2 to {MAX_OPTIONS} forecasts, as in "
              '"Compare standard service and express service over 90 days:".')

    sources, options, currencies = [], [], set()
    required, budget, prefers, lower_cost, review, call = [], None, None, None, None, None
    effects = Effects()
    with c.recording(effects):
        for part in parts:
            option = _value(c, line, part, sources)
            said = " ".join(t.text for t in part)
            if not _is_forecast(option):
                _fail(line, f'"{said}" is {c.describe(option.type)}, not a forecast.')
            _, currency, span = option.type.split(":")
            if int(span) != horizon:
                _fail(line, f'"{said}" covers {span} days, and this compares over {horizon}.')
            currencies.add(currency.rstrip("?"))
            options.append(option)
        if len(currencies) > 1:
            _fail(line, f"These forecasts are in different currencies: {_currencies(currencies)}.",
                  hint="Compare forecasts whose amounts are in the same currency.")
        currency = currencies.pop()
        if len({" ".join(t.low for t in part) for part in parts}) != len(parts):
            _fail(line, "Each forecast is compared once.")
        for child in line.children:
            if child.children:
                _fail(child, "A rule of this comparison has no block of its own.")
            toks = child.tokens[:-1]
            words = [t.low if t.kind == "WORD" else t.text for t in toks]
            if words[:5] == ["require", "every", "outcome", "to", "have"] and len(words) > 5:
                rest, wanted = words[5:], True
                if rest[0] in ("a", "an", "one", "no"):
                    wanted, rest = rest[0] != "no", rest[1:]
                if not rest:
                    _fail(child, "Name the event every outcome must have, or have none of.")
                required.append((" ".join(rest), wanted))
            elif words[:3] == ["spend", "at", "most"] and words[-1] == "today" and len(words) > 4:
                if budget is not None:
                    _fail(child, "What may be spent today is already stated above.")
                budget = _value(c, child, toks[3:-1], sources)
                if _amount_type(c, child, budget) != currency or budget.type.endswith("?"):
                    _fail(child, f"The budget must be a known amount in {currency}.")
            elif words[:2] == ["prefer", "the"] and words[2:3] in (["largest"], ["greatest"]) and words[3:] in (
                    ["expected", "contribution"], ["expected", "net", "contribution"]):
                prefers = child
            elif words[:5] == ["when", "tied", ",", "prefer", "the"] and words[5:] in (
                    ["smallest", "cost", "today"], ["lower", "cost", "today"]):
                lower_cost = child
            elif words == ["if", "still", "tied", ",", "ask", "for", "review"]:
                review = child
            elif words[:1] == ["call"] or _naming.names(words, "recommendation"):
                if call is not None:
                    _fail(child, "A recommendation is named once.")
                call = child
            else:
                _fail(child, 'A comparison takes "Require every outcome to have a refund.", '
                      '"Spend at most $8 today.", "Prefer the largest expected contribution.", '
                      '"When tied, prefer the smallest cost today.", "If still tied, ask for review." and '
                      '"Let <name> be the recommendation.".')
    _without_effects(c, line, effects, "a comparison")
    if prefers is None:
        _fail(line, 'Say what to prefer: "Prefer the largest expected contribution.".')
    if call is None:
        _fail(line, 'End by naming the answer: "Let the preferred service be the recommendation.".')

    name, tokens = _read_name(c, call, ("call", "the", "recommendation"))
    kind = _record_kind(c, f"\0recommendation:{currency}", "recommendation",
                        {"choice": "text?", "reason": "text", "workings": "text"})
    slot = _bind(c, call, name, tokens, kind, sources, "a recommendation")
    readers = [option.fn for option in options]
    budget_of = budget.fn if budget is not None else None

    def execute(env):
        read = [json.loads(reader(env).field("workings")) for reader in readers]
        limit = None if budget_of is None else budget_of(env)
        data = {"currency": currency, "horizon": horizon, "required": required,
                "budget": _text(limit), "lower cost": lower_cost is not None, "options": read}
        choice, reason, excluded = _choose(data)
        env.vars[slot] = _record(kind, (
            ("choice", choice), ("reason", reason),
            ("workings", json.dumps({**data, "choice": choice, "excluded": excluded}))))

    execute.sym = _worked_out(c, line, slot, name, kind, sources)
    return execute


def _broken_rule(option, required, possible):
    for event, wanted in required:
        for number, row in enumerate(option["outcomes"]):
            if possible(number, row) and bool(_count(row, event)) != wanted:
                return (f'an outcome ("{row["says"]}") has {"no " if wanted else "a "}{event}, and every outcome '
                        f'must have {"one" if wanted else "none"}')
    return None


def _count(row, event):
    return row["counts"].get(event) or row["counts"].get(event.removesuffix("s")) or 0


def _over_budget(option, limit, currency):
    if limit is not None and Fraction(option["cost today"]) > limit:
        return (f"it costs {_money(Fraction(option['cost today']), currency)} today, and the budget is "
                f"{_money(limit, currency)}")
    return None


def _ranked(eligible, lower_cost):
    """The options that lead, from (name, expected, cost today)."""
    best = max(expected for _, expected, _ in eligible)
    leading = [each for each in eligible if each[1] == best]
    if len(leading) > 1 and lower_cost:
        least = min(cost for _, _, cost in leading)
        leading = [each for each in leading if each[2] == least]
    return [name for name, _, _ in leading]


def _choose(data):
    currency = data["currency"]
    limit = None if data["budget"] is None else Fraction(data["budget"])
    said, excluded, eligible, unresolved = [], {}, [], []
    names = [option["name"] for option in data["options"]]
    if len(set(names)) != len(names):
        return None, "Two of these forecasts have the same name, so there is no telling them apart.", {}
    for option in data["options"]:
        name = option["name"]
        if option["gaps"]:
            unresolved.append(f"{name} is incomplete: {'; '.join(option['gaps'])}")
            continue
        why = (_broken_rule(option, data["required"], lambda number, row: Fraction(row["chance"]) > 0)
               or _over_budget(option, limit, currency))
        if why:
            excluded[name] = why
        else:
            eligible.append((name, Fraction(option["expected"]), Fraction(option["cost today"])))
    for option in data["options"]:
        if not option["gaps"]:
            said.append(f"{option['name']}: expected {_money(Fraction(option['expected']), currency)}, "
                        f"{_money(Fraction(option['cost today']), currency)} today.")
    for name, why in excluded.items():
        said.append(f"{name} may not be chosen: {why}.")
    choice = None
    if unresolved:
        said.extend(line + "." for line in unresolved)
        said.append("Nothing is recommended until that is known.")
    elif not eligible:
        said.append("No option may be chosen, so nothing is recommended.")
    else:
        leading = _ranked(eligible, data["lower cost"])
        if len(leading) > 1:
            said.append(f"{' and '.join(leading)} are still tied, so this needs review.")
        else:
            choice = leading[0]
            mine = next(each for each in eligible if each[0] == choice)
            others = [each for each in eligible if each[0] != choice]
            if not others:
                said.append(f"{choice} is the only option that may be chosen.")
            else:
                second = max(others, key=lambda each: each[1])
                if mine[1] == second[1]:
                    said.append(f"{choice} ties {second[0]} and costs less today.")
                else:
                    said.append(f"{choice} is expected to contribute {_money(mine[1] - second[1], currency)} "
                                f"more than {second[0]}.")
            said.append("This holds only if the stated chances do.")
    return choice, "\n".join(said), excluded


def turning_point(c, s):
    line = s.line
    c.needs_block(s, False)
    usage = ('Write: Explain when the choice of <recommendation> changes as <percentage> varies from 60% to 90%, '
             'and let <name> (text) be the explanation.')
    toks = s.toks[:-1]

    def find(start, *words):
        for i in range(start, len(toks) - len(words) + 1):
            if all(toks[i + k].is_word(word) for k, word in enumerate(words)):
                return i
        _fail(line, usage)

    changes = find(5, "changes", "as")
    varies = find(changes + 2, "varies", "from")
    to = find(varies + 2, "to")
    let = find(to + 1, "and", "let")
    end = let - 1 if toks[let - 1].is_punct(",") else let
    sources = []
    subject = _value(c, line, toks[5:changes], sources)
    if not subject.type.startswith("\0recommendation:"):
        _fail(line, f'"{_phrase(toks[5:changes])}" is {c.describe(subject.type)}, not a recommendation made by '
              '"Compare ... over ...:".')
    varied = _phrase(toks[changes + 2:varies])
    bounds = [_value(c, line, toks[varies + 2:to], sources), _value(c, line, toks[to + 1:end], sources)]
    for value in (_value(c, line, toks[changes + 2:varies], sources), *bounds):
        if value.type != "percent":
            _fail(line, f"The value that varies, and its ends, are percentages, not {c.describe(value.type)}.")
    s.i = let + 2
    s.eat_word("the")
    tokens = []
    while s.peek().kind == "WORD" and not s.at_word("be"):
        tokens.append(s.next())
    if not tokens:
        _fail(line, usage)
    s.expect_punct("(")
    wanted = c.bracket_type(s)
    if wanted != "text":
        _fail(line, "The explanation is text.")
    for word in ("be", "the", "explanation"):
        s.expect_word(word, hint=usage, teach="sentence_form")
    c.end(s)
    c.check_new_name(s, tokens, "a variable")
    name = " ".join(t.low for t in tokens)
    slot = _bind(c, line, name, tokens, "text", sources, "a comparison")
    if all(bound.literal for bound in bounds) and not 0 <= bounds[0].fn(None) < bounds[1].fn(None) <= 1:
        _fail(line, "The range goes from a smaller percentage to a larger one, between 0% and 100%.")
    subject_of, low_of, high_of = subject.fn, bounds[0].fn, bounds[1].fn

    def execute(env):
        data = json.loads(subject_of(env).field("workings"))
        low, high = low_of(env), high_of(env)
        env.vars[slot] = (_turns(data, varied, low, high) if 0 <= low < high <= 1 else
                          "This can't be worked out: the range goes from a smaller percentage to a larger one, "
                          "between 0% and 100%.")

    execute.sym = _worked_out(c, line, slot, name, "text", sources)
    return execute


def _mentions(text, varied):
    return f" {varied} " in f" {text} "


def _line_of(option, varied):
    """How each chance and the expected contribution move with the varied value, or why that can't be said."""
    name = option["name"]
    words = [option["spend words"], *(event["words"] for event in option["events"].values())]
    if any(_mentions(each, varied) for each in words):
        return None, f"an amount in {name} depends on it, and only chances may vary"
    rows, at, used = [], None, False
    for row in option["outcomes"]:
        slope = 0
        for sign, key, held in row["terms"]:
            if key == varied:
                slope, at, used = slope + sign, Fraction(held), True
            elif _mentions(key, varied):
                return None, (f'a chance in {name} uses it in a way other than adding or subtracting ("{key}"), '
                              "so the turning point can't be worked out exactly")
        rows.append((Fraction(row["chance"]), slope))
    if sum(slope for _, slope in rows):
        return None, f"the chances of {name} don't stay at 100% as it varies, so this isn't a table of chances"
    nets = [Fraction(row["net"]) for row in option["outcomes"]]
    value = sum((chance * net for (chance, _), net in zip(rows, nets)), Fraction(0))
    change = sum((slope * net for (_, slope), net in zip(rows, nets)), Fraction(0))
    at = Fraction(0) if at is None else at
    return {"rows": rows, "at": at, "start": value - change * at, "rise": change, "used": used}, None


def _turns(data, varied, low, high):
    currency = data["currency"]
    incomplete = [option["name"] for option in data["options"] if option["gaps"]]
    if incomplete:
        return f"This can't be worked out: {' and '.join(incomplete)} is incomplete."
    moving = {}
    for option in data["options"]:
        line, problem = _line_of(option, varied)
        if problem:
            return f"This can't be worked out: {problem}."
        moving[option["name"]] = line
    if not any(line["used"] for line in moving.values()):
        return (f"This can't be worked out: no chance is written with the {varied}. Write the chances that "
                "depend on it with it.")
    said = []
    first, last = low, high
    for line in moving.values():
        for chance, slope in line["rows"]:
            if not slope:
                if chance < 0:
                    return "This can't be worked out: a chance is below 0%."
                continue
            zero = line["at"] - chance / slope
            if slope > 0:
                first = max(first, zero)
            else:
                last = min(last, zero)
    if first > last:
        return (f"No value of the {varied} from {_percent(low)} to {_percent(high)} gives a table of chances, "
                "since some chance would be below 0%.")
    if first > low:
        said.append(f"Below {_percent(first)} some chance would be below 0%, so those values are left out.")
    if last < high:
        said.append(f"Above {_percent(last)} some chance would be below 0%, so those values are left out.")

    limit = None if data["budget"] is None else Fraction(data["budget"])
    eligible = []
    for option in data["options"]:
        name, line = option["name"], moving[option["name"]]

        def possible(number, row, rows=line["rows"], at=line["at"]):
            chance, slope = rows[number]
            return chance + slope * (first - at) > 0 or chance + slope * (last - at) > 0

        why = _broken_rule(option, data["required"], possible) or _over_budget(option, limit, currency)
        if why:
            said.append(f"{name} stays out at every value: {why}.")
        else:
            eligible.append((name, line, Fraction(option["cost today"])))
    if not eligible:
        said.append("No option may be chosen at any value.")
        return " ".join(said)

    def expected(line, p):
        return line["start"] + line["rise"] * p

    def winner(p):
        leading = _ranked([(name, expected(line, p), cost) for name, line, cost in eligible], data["lower cost"])
        return leading[0] if len(leading) == 1 else None

    points = {first, last}
    for i, (_, one, _) in enumerate(eligible):
        for _, other, _ in eligible[i + 1:]:
            if one["rise"] != other["rise"]:
                crossing = (other["start"] - one["start"]) / (one["rise"] - other["rise"])
                if first < crossing < last:
                    points.add(crossing)
    points = sorted(points)
    between = [winner((a + b) / 2) for a, b in zip(points, points[1:])] or [winner(first)]
    turns = [(i, p) for i, p in enumerate(points[1:-1], 1)
             if not between[i - 1] == winner(p) == between[i]]

    def said_of(name):
        return name or "review (a tie)"

    if not turns:
        said.append(f"The choice stays {said_of(between[0])} from {_percent(first)} to {_percent(last)}.")
        for end in (first, last):
            if winner(end) != between[0]:
                said.append(f"At exactly {_percent(end)} it is {said_of(winner(end))}.")
    for i, p in turns:
        at, below, above = winner(p), between[i - 1], between[i]
        value = max(expected(line, p) for _, line, _ in eligible)
        side = ("the lower side includes equality" if at == below
                else "the upper side includes equality" if at == above else "equality belongs to neither side")
        said.append(f"The choice turns at {_percent(p)} of the {varied}: {said_of(below)} below it and "
                    f"{said_of(above)} above it. At exactly {_percent(p)} the best are worth "
                    f"{_money(value, currency)} and the choice is {said_of(at)}; {side}.")
    said.append("Only the chances written with it vary; everything else is held as stated.")
    return " ".join(said)
