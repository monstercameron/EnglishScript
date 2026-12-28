from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
import re

from ._naming import as_call
from .lexer import EnglishError, _strip_comment, read_source


_HEADER = re.compile(r"^Find agreement for ([a-z][a-z0-9 _-]*?) from (-?[0-9]+) through (-?[0-9]+)(?: and ([a-z][a-z0-9 _-]*?) from (-?[0-9]+) through (-?[0-9]+))?:$", re.I)
_WANT = re.compile(r"^([a-z][a-z0-9 _-]*?) wants the ([a-z][a-z0-9 _-]*?)(?: plus the ([a-z][a-z0-9 _-]*))? to be (at least|at most|exactly) (-?[0-9]+)\.$", re.I)
_PREFER_DIRECTION = re.compile(r"^([a-z][a-z0-9 _-]*?) prefers the (smallest|largest) ([a-z][a-z0-9 _-]*)\.$", re.I)
_PREFER_RULE = re.compile(r"^([a-z][a-z0-9 _-]*?) prefers the ([a-z][a-z0-9 _-]*) to be (at least|at most|exactly) (-?[0-9]+)\.$", re.I)
_BALANCE = re.compile(r"^Balance everyone['’]s preferences\.$", re.I)
_MOST = re.compile(r"^Satisfy the most preferences\.$", re.I)
_PRIORITY = re.compile(r"^Give priority to (.+)\.$", re.I)
_RESULT_CALL = re.compile(r"^Call the result ([a-z][a-z0-9 _-]*?)(?: for ([a-z][a-z0-9 _-]*))?\.$", re.I)
_CONFLICTS_CALL = re.compile(r"^Call the conflicts ([a-z][a-z0-9 _-]*)\.$", re.I)
_MAX_RANGE = 256
_MAX_PARTICIPANTS = 8
_MAX_REQUIREMENTS = 32


@dataclass(frozen=True)
class Want:
    participant: str
    display_name: str
    operator: str
    bound: int
    source: str
    line: int
    variables: tuple[str, ...] = ()


@dataclass(frozen=True)
class Preference:
    participant: str
    display_name: str
    direction: str | None
    operator: str | None
    bound: int | None
    source: str
    line: int
    decision: str | None = None


@dataclass(frozen=True)
class Agreement:
    decision: str
    lower: int
    upper: int
    wants: tuple[Want, ...]
    preferences: tuple[Preference, ...]
    participants: tuple[tuple[str, str], ...]
    fairness: str
    priority: tuple[str, ...]
    source_line: int
    outputs: tuple[tuple[str, str, int], ...]
    second_decision: str | None = None
    second_lower: int | None = None
    second_upper: int | None = None
    step: object = 1
    second_step: object = 1


@dataclass(frozen=True)
class Conflict:
    participant: str
    requirement: str
    line: int


@dataclass(frozen=True)
class AgreementResult:
    decision: str
    agreed: bool
    value: int | None
    balanced_satisfaction: Fraction | None
    participant_satisfaction: tuple[tuple[str, Fraction], ...]
    conflicts: tuple[Conflict, ...]
    second_value: int | None = None


def _fail(message, line):
    raise EnglishError(message, line=line, teach="sentence_form")


def _parse_priority(text, line):
    match = _PRIORITY.fullmatch(text)
    if match is None:
        return None
    wording = match.group(1)
    if re.search(r",\s*then\s+", wording, re.I):
        first, last = re.split(r",\s*then\s+", wording, maxsplit=1, flags=re.I)
        names = first.split(",") + [last]
    elif re.search(r"\s+then\s+", wording, re.I):
        names = re.split(r"\s+then\s+", wording, flags=re.I)
    else:
        _fail('Write the order as "Give priority to Alice, then Bob.".', line)
    names = [name.strip() for name in names]
    if len(names) < 2 or any(re.fullmatch(r"[a-z][a-z0-9 _-]*", name, re.I) is None for name in names):
        _fail('Write the order as "Give priority to Alice, then Bob.".', line)
    return tuple(name.casefold() for name in names)


def _parse_agreement(header):
    match = _HEADER.fullmatch(header.text.strip())
    if match is None:
        _fail('Write "Find agreement for <decision> from <low> through <high>:".', header)
    decision = match.group(1).casefold()
    lower, upper = int(match.group(2)), int(match.group(3))
    second_decision = match.group(4).casefold() if match.group(4) else None
    second_lower = int(match.group(5)) if match.group(5) else None
    second_upper = int(match.group(6)) if match.group(6) else None
    if lower > upper or upper - lower + 1 > _MAX_RANGE:
        _fail(f"An agreement range must contain 1 to {_MAX_RANGE} integer values.", header)
    if second_decision:
        if second_decision == decision:
            _fail("An agreement must name two different decisions.", header)
        if second_lower > second_upper or second_upper - second_lower + 1 > _MAX_RANGE:
            _fail(f"Each agreement range must contain 1 to {_MAX_RANGE} integer values.", header)
    return _parse_block(header, _literal_line, decision, lower, upper, second_decision, second_lower, second_upper)


def _literal_line(child):
    """A want or a preference whose amounts are whole numbers written out."""
    text = child.text.strip()
    want = _WANT.fullmatch(text)
    if want:
        name, variable, second, operator, bound = want.groups()
        return Want(name.casefold(), name, operator.casefold(), int(bound), text, child.number,
                    tuple(item.casefold() for item in (variable, second) if item))
    direction = _PREFER_DIRECTION.fullmatch(text)
    if direction:
        name, choice, variable = direction.groups()
        return Preference(name.casefold(), name, choice.casefold(), None, None, text, child.number, variable.casefold())
    rule = _PREFER_RULE.fullmatch(text)
    if rule:
        name, variable, operator, bound = rule.groups()
        return Preference(name.casefold(), name, None, operator.casefold(), int(bound), text, child.number,
                          variable.casefold())
    return None


def _parse_block(header, read, decision, lower, upper, second_decision=None, second_lower=None, second_upper=None,
                 step=1, second_step=1):
    wants, preferences, participants = [], [], {}
    fairness, priority, fairness_line = "balance", (), None
    outputs = {}
    children = header.children
    if any(child.children for child in children):
        nested = next(child for child in children if child.children)
        _fail("Agreement wants and preferences cannot contain nested blocks.", nested)
    for child in children:
        text = as_call(child.text.strip())
        rank = _parse_priority(text, child)
        result_call = _RESULT_CALL.fullmatch(text)
        conflicts_call = _CONFLICTS_CALL.fullmatch(text)
        if result_call or conflicts_call:
            kind = "value" if result_call else "conflicts"
            name = (result_call or conflicts_call).group(1)
            target = result_call.group(2) if result_call else None
            if target:
                target = target.casefold()
                if target not in (decision, second_decision):
                    _fail("A result call must name one of the decisions in this agreement.", child)
                kind = "value:" + target
            elif result_call and second_decision:
                kind = "value:" + decision
            if kind in outputs:
                _fail("Call each agreement output only once.", child)
            outputs[kind] = (name, child.number)
            continue
        if _BALANCE.fullmatch(text) or _MOST.fullmatch(text) or rank is not None:
            if fairness_line is not None:
                _fail("Choose one agreement fairness rule.", child)
            fairness_line = child
            if _BALANCE.fullmatch(text):
                fairness = "balance"
            elif _MOST.fullmatch(text):
                fairness = "most"
            else:
                fairness = "priority"
                priority = rank
            continue
        found = read(child)
        if found is None:
            _fail('Write a want, a preference, or one fairness rule in this agreement block.', child)
        wanted = isinstance(found, Want)
        if any(item not in (decision, second_decision) for item in (found.variables if wanted else (found.decision,))):
            what = "want" if wanted else "preference"
            if second_decision:
                _fail(f"A {what} must name one of the decisions in this agreement.", child)
            _fail(f'A {what} must name the decision "{decision}".', child)
        participants.setdefault(found.participant, found.display_name)
        (wants if wanted else preferences).append(replace(found, display_name=participants[found.participant]))
    if not wants:
        _fail("An agreement needs at least one hard want.", header)
    if len(participants) > _MAX_PARTICIPANTS or len(wants) + len(preferences) > _MAX_REQUIREMENTS:
        _fail(f"An agreement supports at most {_MAX_PARTICIPANTS} participants and {_MAX_REQUIREMENTS} wants and preferences.", header)
    preference_participants = {preference.participant for preference in preferences}
    if fairness == "priority":
        if len(set(priority)) != len(priority) or set(priority) != preference_participants:
            _fail("Give priority to each participant with preferences exactly once.", fairness_line)
    if not outputs:
        _fail("An agreement needs at least one Call the result or Call the conflicts sentence.", header)
    expected_values = {"value:" + decision} if second_decision else {"value"}
    if second_decision:
        expected_values.add("value:" + second_decision)
    if any(kind.startswith("value") for kind in outputs) and not expected_values.issubset(outputs):
        _fail("Call the result for each decision in this agreement.", header)
    return Agreement(decision, lower, upper, tuple(wants), tuple(preferences), tuple(participants.items()),
                     fairness, priority, header.number,
                     tuple((kind, *outputs[kind]) for kind in outputs),
                     second_decision, second_lower, second_upper, step, second_step)


def _text_list(values):
    quoted = [f'"{value}"' for value in values]
    if not quoted:
        return "an empty list of text"
    if len(quoted) == 1:
        return "a list of " + quoted[0]
    return "a list of " + ", ".join(quoted[:-1]) + " and " + quoted[-1]


def _replace_line(physical, line, replacement, top_level=False):
    raw = physical[line.number - 1]
    ending = "\r\n" if raw.endswith("\r\n") else "\n" if raw.endswith("\n") else ""
    content = raw[:-len(ending)] if ending else raw
    parsed = _strip_comment(content).rstrip()
    comment_and_tail = content[len(parsed):]
    indent = "" if top_level else content[:len(content) - len(content.lstrip())]
    physical[line.number - 1] = indent + replacement + comment_and_tail + ending


def _erase_line(physical, line):
    raw = physical[line.number - 1]
    physical[line.number - 1] = "".join("\n" if char == "\n" else "\r" if char == "\r" else " " for char in raw)


def _worked_out(header):
    """Does the agreement use an amount that is not a whole number written out, so that it is settled at run time?"""
    amounts = re.findall(r" from (.+?) through (.+?)(?= and [^$]*? from |:$)", header.text.strip(), re.I)
    amounts = [amount for pair in amounts for amount in pair]
    for child in header.children:
        bound = re.search(r" to be (?:at least|at most|exactly) (.+)\.$", child.text.strip(), re.I)
        if bound:
            amounts.append(bound.group(1))
    return any(re.fullmatch(r"-?[0-9]+", amount) is None for amount in amounts)


def extract_agreements(source):
    if not re.search(r"^Find agreement for ", source, re.I | re.M):
        return source, ()
    parsed = read_source(source)
    physical = source.splitlines(keepends=True)
    headers = []
    for line in parsed:
        if line.indent == 0 and re.match(r"^Find agreement for ", line.text.strip(), re.I) and not _worked_out(line):
            headers.append(line)
    if not headers:
        return source, ()
    agreements = {}
    by_header = {}
    for header in headers:
        agreement = _parse_agreement(header)
        if agreement.decision in agreements:
            _fail(f'More than one agreement is named "{agreement.decision}".', header)
        agreements[agreement.decision] = agreement
        by_header[header.number] = agreement
        _erase_line(physical, header)
    for header in headers:
        agreement = by_header[header.number]
        result = solve_agreement(agreement)
        for child in header.children:
            value = _RESULT_CALL.fullmatch(as_call(child.text.strip()))
            conflicts = _CONFLICTS_CALL.fullmatch(as_call(child.text.strip()))
            if value:
                target = value.group(2).casefold() if value.group(2) else agreement.decision
                selected = result.second_value if target == agreement.second_decision else result.value
                rendered = str(selected) if selected is not None else "nothing"
                _replace_line(physical, child, f"Let {value.group(1)} (number, if any) be {rendered}.", True)
            elif conflicts:
                conflict_text = [f"Line {conflict.line} — {conflict.requirement}" for conflict in result.conflicts]
                if any(any(char in text for char in '"{}\\') for text in conflict_text):
                    _fail("A conflict requirement cannot be safely written as text.", child)
                _replace_line(physical, child, f"Let {conflicts.group(1)} (list of text) be {_text_list(conflict_text)}.", True)
            else:
                _erase_line(physical, child)
    return "".join(physical), ()


def _satisfies(want, values):
    names = want.variables or ()
    total = sum(values[name] for name in names)
    if want.operator == "at least":
        return total >= want.bound
    if want.operator == "at most":
        return total <= want.bound
    return total == want.bound


def _choices(lower, upper, step):
    return tuple(lower + step * count for count in range(int((upper - lower) // step) + 1))


def _values(spec, wants):
    first = _choices(spec.lower, spec.upper, spec.step)
    if spec.second_decision is None:
        candidates = ({spec.decision: value} for value in first)
    else:
        second = _choices(spec.second_lower, spec.second_upper, spec.second_step)
        candidates = ({spec.decision: left, spec.second_decision: right} for left in first for right in second)
    return [values for values in candidates if all(_satisfies(want, values) for want in wants)]


def _minimal_conflict(spec):
    core = list(spec.wants)
    for want in tuple(core):
        candidate = [item for item in core if item is not want]
        if not _values(spec, candidate):
            core = candidate
    return tuple(Conflict(item.display_name, item.source, item.line) for item in core)


def _score(preference, value, lower, upper):
    span = upper - lower
    if preference.direction == "smallest":
        return Fraction(upper - value, span) if span else Fraction(1)
    if preference.direction == "largest":
        return Fraction(value - lower, span) if span else Fraction(1)
    if preference.operator == "exactly":
        return Fraction(int(value == preference.bound))
    if preference.operator == "at least":
        if value >= preference.bound or preference.bound <= lower:
            return Fraction(1)
        return Fraction(value - lower, preference.bound - lower) if preference.bound != lower else Fraction(1)
    if value <= preference.bound or preference.bound >= upper:
        return Fraction(1)
    return Fraction(upper - value, upper - preference.bound) if preference.bound != upper else Fraction(1)


def _preference_satisfied(preference, value, lower, upper):
    if preference.direction == "smallest":
        return value == lower
    if preference.direction == "largest":
        return value == upper
    if preference.operator == "at least":
        return value >= preference.bound
    if preference.operator == "at most":
        return value <= preference.bound
    return value == preference.bound


def solve_agreement(spec):
    feasible = _values(spec, spec.wants)
    if not feasible:
        return AgreementResult(spec.decision, False, None, None, (), _minimal_conflict(spec))
    bounds = {spec.decision: (min(values[spec.decision] for values in feasible),
                              max(values[spec.decision] for values in feasible))}
    if spec.second_decision:
        bounds[spec.second_decision] = (min(values[spec.second_decision] for values in feasible),
                                        max(values[spec.second_decision] for values in feasible))
    participant_values = []
    for participant, name in spec.participants:
        prefs = [p for p in spec.preferences if p.participant == participant]
        if prefs:
            participant_values.append((participant, name, prefs))
    ranked = []
    for values in feasible:
        scores = tuple((participant, name,
                        sum((_score(pref, values[pref.decision or spec.decision], *bounds[pref.decision or spec.decision])
                             for pref in prefs), Fraction(0)) / len(prefs))
                       for participant, name, prefs in participant_values)
        floor = min((score for _, _, score in scores), default=Fraction(1))
        most = sum(_preference_satisfied(pref, values[pref.decision or spec.decision],
                                         *bounds[pref.decision or spec.decision])
                   for pref in spec.preferences)
        total = sum((score for _, _, score in scores), Fraction(0))
        tie = tuple(-values[name] for name in (spec.decision, spec.second_decision) if name)
        if spec.fairness == "most":
            rank = (most, floor, total, *tie)
        elif spec.fairness == "priority":
            priority = tuple(next((score for key, _, score in scores if key == person), Fraction(1))
                             for person in spec.priority)
            rank = (*priority, floor, total, *tie)
        else:
            rank = (floor, total, *tie)
        ranked.append((rank, values, floor, scores))
    _, values, floor, scores = max(ranked, key=lambda item: item[0])
    return AgreementResult(spec.decision, True, values[spec.decision], floor,
                           tuple((name, score) for _, name, score in scores), (),
                           values.get(spec.second_decision) if spec.second_decision else None)


def ahead(s):
    return s.at_words("find", "agreement", "for")


def statement(c, s):
    from . import _fallbacks as fallbacks_syntax
    from . import _policy_syntax as policy_syntax
    from .compiler import Expr, Sentence

    for _ in range(3):
        s.next()
    decisions = [_read_decision(c, s)]
    if s.eat_word("and"):
        decisions.append(_read_decision(c, s))
    c.needs_block(s, True)
    c.end(s)
    kinds = {name: low.type for name, low, _, _ in decisions}
    amounts = [amount for _, *parts in decisions for amount in parts if amount is not None]

    def read(child):
        line = Sentence(child)
        found = _read_line(c, line, kinds)
        if found is not None:
            c.end(line)
            if found.bound is not None:
                amounts.append(found.bound)
        return found

    first, second = decisions[0], decisions[1] if len(decisions) == 2 else (None, None, None, None)
    spec = _parse_block(s.line, read, first[0], first[1], first[2], *second[:3], first[3], second[3])
    metadata = Expr("number", lambda _env: None)
    c.propagate_privacy(metadata, *amounts)
    c.record_oracle_dep(*amounts)
    if metadata.protected:
        policy_syntax.mark_try_protected(c, metadata.protected_from or "an agreement", s.line.number)
    if metadata.integrity == "opinion":
        policy_syntax.mark_try_opinion(c, metadata.integrity_from or "an agreement", s.line.number)
    slots = {kind: _call(c, s, kind, name, line, kinds, spec, metadata) for kind, name, line in spec.outputs}

    def step(env):
        result = solve_agreement(_worked(spec, env))
        for kind, slot in slots.items():
            if kind == "conflicts":
                value = tuple(f"Line {item.line} — {item.requirement}" for item in result.conflicts)
            else:
                value = result.second_value if kind == f"value:{spec.second_decision}" else result.value
            env.vars[slot] = value
            fallbacks_syntax.store_origin(env, slot, fallbacks_syntax.origin_of(env, metadata, value))

    from .prover import SAssign, SSeq, SUnknown

    step.sym = SSeq(tuple(
        SAssign("var", slot, None, SUnknown(_output_type(kind, kinds, spec), "an agreement"), s.line, name=name,
                val_type=_output_type(kind, kinds, spec), expr_text="an agreement")
        for (kind, name, _), slot in zip(spec.outputs, slots.values())))
    return step


def _output_type(kind, kinds, spec):
    return "list of text" if kind == "conflicts" else kinds[kind.partition(":")[2] or spec.decision] + "?"


def _call(c, s, kind, name, line, kinds, spec, metadata):
    from . import _policy_syntax as policy_syntax
    from .compiler import Sentence

    child = next(child for child in s.line.children if child.number == line)
    called = Sentence(child)
    words = name.lower().split()
    before = 0 if called.at_word("let") else 2
    called.i = next(i for i in range(len(called.toks)) if called.toks[i].low == words[0] and i > before)
    toks = [called.next() for _ in words]
    c.check_new_name(called, toks, "a name")
    c.name_is_new(called, " ".join(words), toks[0], local=c.scope is not c.globals)
    slot = c.bind_reply(
        called, " ".join(words), toks, _output_type(kind, kinds, spec), "an agreement",
        integrity=metadata.integrity, integrity_from=metadata.integrity_from,
    )
    binding = c.scope.names[slot]
    binding.imagined = metadata.imagined or bool(c.pc_imagined_stack)
    if metadata.protected:
        binding.protected = True
        binding.protected_from = metadata.protected_from or "an agreement"
    elif c.type_contains_protected(binding.type):
        binding.protected = True
        binding.protected_from = c._protected_reason_for_type(binding.type)
    binding.global_deps = binding.global_deps | metadata.global_deps
    binding.role_deps = binding.role_deps | metadata.role_deps
    binding.call_deps = binding.call_deps | metadata.call_deps
    binding.field_deps = binding.field_deps | metadata.field_deps
    binding.source_deps = binding.source_deps | metadata.source_deps | policy_syntax.current_pc_source_deps(c)
    policy_syntax.mark_binding_from_pc(c, binding)
    return slot


def _read_decision(c, s):
    words = []
    while s.peek().kind == "WORD" and not s.at_word("from"):
        words.append(s.next().low)
    usage = 'For example: "Find agreement for price from $700 through $1,200 in steps of $10:".'
    if not words:
        s.fail('After "Find agreement for" comes the name of what is being decided.', hint=usage, teach="sentence_form")
    s.expect_word("from", hint=usage, teach="sentence_form")
    low = _amount(c, s)
    s.expect_word("through", hint=usage, teach="sentence_form")
    high = _amount(c, s, low.type)
    size = None
    if s.at_words("in", "steps", "of"):
        for _ in range(3):
            s.next()
        size = _amount(c, s, low.type)
    return " ".join(words), low, high, size


def _amount(c, s, wanted=None):
    amount = c.expr(s)
    c.need(s, amount)
    kind = c.base_prim(amount.type)
    if not (kind in ("number", "money", "percent", "time") or kind in c.currencies or c.is_measure_type(kind)):
        s.fail_span(f"An agreement is about an amount, and {amount.text} is {c.describe(amount.type)}.", amount.span,
                    teach="types")
    if wanted is not None and kind != wanted:
        s.fail_span(f"This needs {c.describe(wanted)}, and {amount.text} is {c.describe(amount.type)}.", amount.span,
                    teach="fit")
    amount.type = kind
    return amount


def _read_line(c, s, kinds):
    words = []
    while s.peek().kind == "WORD" and not s.at_word("wants", "prefers"):
        words.append(s.next().text)
    if not words or not s.at_word("wants", "prefers"):
        return None
    name, wants, text = " ".join(words), s.next().low == "wants", s.line.text.strip()
    s.expect_word("the", teach="sentence_form")
    direction = None if wants else s.eat_word("smallest", "largest")
    named = [_named(s, kinds)]
    if wants and s.at_words("plus", "the"):
        s.next()
        s.next()
        named.append(_named(s, kinds))
        if kinds[named[0]] != kinds[named[1]]:
            s.fail(f"The {named[0]} and the {named[1]} are different sorts of amount, so they can't be added.",
                   teach="fit")
    if direction is not None:
        return Preference(name.casefold(), name, direction.low, None, None, text, s.line.number, named[0])
    s.expect_word("to", teach="sentence_form")
    s.expect_word("be", teach="sentence_form")
    if s.eat_word("exactly"):
        operator = "exactly"
    elif s.at_words("at", "least") or s.at_words("at", "most"):
        operator = f"{s.next().low} {s.next().low}"
    else:
        s.fail('After "to be" comes "at least", "at most" or "exactly".', teach="sentence_form")
    bound = _amount(c, s, kinds[named[0]])
    if wants:
        return Want(name.casefold(), name, operator, bound, text, s.line.number, tuple(named))
    return Preference(name.casefold(), name, None, operator, bound, text, s.line.number, named[0])


def _named(s, kinds):
    for name in sorted(kinds, key=len, reverse=True):
        if s.at_words(*name.split()):
            for _ in name.split():
                s.next()
            return name
    s.fail("This must name one of the decisions in this agreement: " + " or ".join(f'"{name}"' for name in kinds) + ".",
           teach="sentence_form")


def _worked(spec, env):
    def value(amount):
        return amount.fn(env) if hasattr(amount, "fn") else 1 if amount is None else amount

    worked = replace(
        spec, lower=value(spec.lower), upper=value(spec.upper), step=value(spec.step),
        second_lower=value(spec.second_lower), second_upper=value(spec.second_upper),
        second_step=value(spec.second_step),
        wants=tuple(replace(want, bound=value(want.bound)) for want in spec.wants),
        preferences=tuple(preference if preference.bound is None else replace(preference, bound=value(preference.bound))
                          for preference in spec.preferences))
    ranges = [(spec.decision, worked.lower, worked.upper, worked.step)]
    if spec.second_decision:
        ranges.append((spec.second_decision, worked.second_lower, worked.second_upper, worked.second_step))
    for name, lower, upper, size in ranges:
        if size <= 0 or lower > upper or (upper - lower) // size + 1 > _MAX_RANGE:
            raise EnglishError(f"The range for {name} must contain 1 to {_MAX_RANGE} values.", stage="run",
                               recoverable=True, hint='A larger step makes fewer values: "in steps of $10".',
                               teach="count")
    return worked
