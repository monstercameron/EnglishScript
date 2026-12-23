"""Plan draws from one source over many days, when everything else is known in advance."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate
import re

from ._information import bind_result_outputs
from .lexer import EnglishError


MAX_PERIODS = 365


@dataclass(frozen=True)
class DrawPlan:
    draws: tuple[Fraction, ...]
    total_cost: Fraction


def _least_totals(needs, daily_limit):
    """The smallest running totals that meet every need, when a day adds at most the daily limit."""
    totals = list(needs)
    if daily_limit is not None:
        for day in range(len(totals) - 2, -1, -1):
            totals[day] = max(totals[day], totals[day + 1] - daily_limit)
    return list(accumulate(totals, max))


def _totals_that_fit(balances, floor, ceiling, daily_limit, total_limit):
    totals = _least_totals([max(Fraction(0), floor - balance) for balance in balances], daily_limit)
    fits = (
        (daily_limit is None or totals[0] <= daily_limit)
        and (total_limit is None or totals[-1] <= total_limit)
        and (ceiling is None or all(balance + total <= ceiling for balance, total in zip(balances, totals)))
    )
    return totals if fits else None


def plan_draws(opening, flows, floor, *, ceiling=None, daily_limit=None, total_limit=None, rate=Fraction(0), per_day=False):
    """The latest and cheapest draws that keep the balance in its bounds, or the first day no draws can."""
    balances = list(accumulate(flows, initial=opening))[1:]
    totals = _totals_that_fit(balances, floor, ceiling, daily_limit, total_limit)
    if totals is None:
        works, fails = 0, len(balances)
        while fails - works > 1:
            middle = (works + fails) // 2
            if _totals_that_fit(balances[:middle], floor, ceiling, daily_limit, total_limit) is None:
                fails = middle
            else:
                works = middle
        return None, fails
    draws = tuple(now - before for before, now in zip([Fraction(0), *totals], totals))
    return DrawPlan(draws, rate * (sum(totals) if per_day else totals[-1])), None


_HEADER = re.compile(
    r'^Look ([0-9]+) (?:days?|periods?) ahead for (cash|stock), '
    r'giving the ([\w ]+?) \(text\), '
    r'the ([\w ]+?) \(([^()\n]+?), if any\), '
    r'the ([\w ]+?) \(list of ([^()\n]+?)\), '
    r'the ([\w ]+?) \(([^()\n]+?), if any\), '
    r'and the ([\w ]+?) \(number, if any\):$',
    re.I,
)
_AMOUNTS = {
    "start": re.compile(r'^Start with (.+)\.$', re.I),
    "floor": re.compile(r'^Keep at least (.+)\.$', re.I),
    "ceiling": re.compile(r'^Keep at most (.+)\.$', re.I),
    "flows": re.compile(r'^With (?:daily |period )?flows (.+)\.$', re.I),
}
_FLOW = re.compile(r'^(?:On (?:day|period) ([0-9]+)|Every (?:day|period)), (receive|add|spend|use) (.+)\.$', re.I)
_SOURCE = re.compile(
    r'^(?:Credit line|Allow) up to (?:(.+?) per (?:day|period)(?:, at most (.+?) in total)?|(.+?) in total)'
    r', costing (.+?)(?: per (?:dollar|unit))?( per (?:day|period))?\.$',
    re.I,
)


def plan_ahead(s):
    return _HEADER.fullmatch(s.line.text.strip()) is not None


class _Rows:
    """Reads the rows under the heading, and remembers what the results depend on."""

    def __init__(self, compiler, amount_type):
        self.compiler = compiler
        self.amount_type = amount_type
        self.sources = []

    def value(self, line, text, *types):
        from .compiler import Sentence
        from .lexer import read_source

        parsed = read_source(f"{text}.", unit=getattr(line, "unit", None))[0]
        parsed.number = line.number
        s = Sentence(parsed)
        value = self.compiler.expr(s)
        self.compiler.need(s, value)
        self.compiler.end(s)
        allowed = types or (self.amount_type,)
        if value.type not in allowed:
            wanted = " or ".join(self.compiler.describe(type_) for type_ in allowed)
            raise EnglishError(f'"{text}" must be {wanted}, not {self.compiler.describe(value.type)}.', line, teach="fit")
        self.sources.append(value)
        return value.fn


def _carry_privacy(compiler, bindings, sources):
    from .compiler import Expr

    combined = compiler.propagate_privacy(Expr("text", None), *sources)
    for binding in bindings:
        for name in ("protected", "protected_from", "role_deps", "global_deps", "source_deps", "call_deps",
                     "integrity", "integrity_from", "field_deps"):
            setattr(binding, name, getattr(combined, name))


def plan(c, s):
    from .compiler import Effects
    from ._horizon import _found_later
    from .prover import SSeq

    line = s.line
    header = _HEADER.fullmatch(line.text.strip())
    periods = int(header[1])
    cash = header[2].casefold() == "cash"
    amount_type = "money" if cash else "number"
    cost_type = " ".join(header[9].casefold().split())
    if not 1 <= periods <= MAX_PERIODS:
        raise EnglishError(f"A plan covers from 1 to {MAX_PERIODS} days.", line, teach="fit")
    if header[5].casefold() != amount_type or header[7].casefold() != ("money" if cash else "numbers"):
        raise EnglishError(f'For {header[2].casefold()}, the first action and the plan hold {amount_type}.', line, teach="fit")
    if cost_type not in (("money",) if cash else ("number", "money")):
        raise EnglishError(f'The total cost cannot be "{cost_type}, if any" here.', line, teach="fit")
    c.needs_block(s, True)
    while not s.at_end():
        s.next()
    c.end(s)

    rows = _Rows(c, amount_type)
    amounts, dated, limits = {}, [], None
    effects = Effects()
    with c.recording(effects):
        for child in line.children:
            if child.children:
                raise EnglishError("A row of this plan has no block of its own.", child, teach="sentence_form")
            text = child.text.strip()
            name, match = next(((name, found) for name, pattern in _AMOUNTS.items()
                                if (found := pattern.fullmatch(text))), (None, None))
            flow, source = _FLOW.fullmatch(text), _SOURCE.fullmatch(text)
            if match:
                if name in amounts:
                    raise EnglishError("This is already stated above.", child, teach="taken")
                amounts[name] = rows.value(child, match[1], *((f"list of {amount_type}",) if name == "flows" else ()))
            elif flow:
                day = int(flow[1]) if flow[1] else None
                if day is not None and not 1 <= day <= periods:
                    raise EnglishError(f"Day {day} is outside this plan, which has {periods}.", child, teach="fit")
                sign = 1 if flow[2].casefold() in ("receive", "add") else -1
                dated.append((day, sign, rows.value(child, flow[3])))
            elif source:
                if limits is not None:
                    raise EnglishError("A plan draws from one source.", child, teach="taken")
                daily, both, total = source[1], source[2], source[3]
                limits = {
                    "daily_limit": rows.value(child, daily) if daily else None,
                    "total_limit": rows.value(child, both or total) if both or total else None,
                    "rate": rows.value(child, source[4], *(("number", "percent", "money") if cash else (cost_type,))),
                }
                per_day = source[5] is not None
            else:
                raise EnglishError(
                    'Use "Start with", "Keep at least", "Keep at most", "On day 3, spend", "Every day, receive", '
                    '"With flows", or "Credit line up to ... per day, costing ...".', child, teach="sentence_form",
                )
    if (effects.direct_effects or effects.direct_unmocked_effects or effects.direct_asks_user is not None
            or effects.direct_reads_external is not None):
        raise EnglishError("A row of this plan cannot ask, read or write anything outside the program.", line, teach="fit")
    for name, wording in (("start", "Start with"), ("floor", "Keep at least")):
        if name not in amounts:
            raise EnglishError(f'This plan needs "{wording} <amount>."', line, teach="fit")
    if limits is None:
        raise EnglishError('This plan needs a source, such as "Credit line up to $50 per day, costing 5%."', line, teach="fit")

    leading = len(line.text) - len(line.text.lstrip())
    types = {3: "text", 4: f"{amount_type}?", 6: f"list of {amount_type}", 8: f"{cost_type}?", 10: "number?"}
    bindings = bind_result_outputs(c, s, line, tuple(
        (" ".join(header[group].casefold().split()), type_, leading + header.start(group), leading + header.end(group))
        for group, type_ in types.items()
    ))
    _carry_privacy(c, bindings, rows.sources)

    def problem(message):
        return EnglishError(message, line, stage="run", recoverable=True, teach="fit")

    def amount(env, fn, *, below_zero=False):
        value = fn(env)
        if value < 0 and not below_zero:
            raise problem("A flow, a limit and a cost cannot be less than zero.")
        if cash and (value * 100).denominator != 1:
            raise problem("Every amount in a cash plan is in whole cents.")
        return value

    def execute(env):
        flows = [Fraction(0)] * periods
        if "flows" in amounts:
            flows = [amount(env, lambda _, item=item: item, below_zero=True) for item in amounts["flows"](env)]
            if len(flows) != periods:
                raise problem(f"The list of flows has {len(flows)} items, and the plan has {periods} days.")
        for day, sign, fn in dated:
            change = sign * amount(env, fn)
            for index in range(periods) if day is None else (day - 1,):
                flows[index] += change
        rate = limits["rate"](env)
        if rate < 0:
            raise problem("A flow, a limit and a cost cannot be less than zero.")
        result, failing_day = plan_draws(
            amount(env, amounts["start"], below_zero=True), flows, amount(env, amounts["floor"], below_zero=True),
            ceiling=amount(env, amounts["ceiling"], below_zero=True) if "ceiling" in amounts else None,
            daily_limit=amount(env, limits["daily_limit"]) if limits["daily_limit"] else None,
            total_limit=amount(env, limits["total_limit"]) if limits["total_limit"] else None,
            rate=rate, per_day=per_day,
        )
        if result is None:
            values = ("nothing works", None, (), None, Fraction(failing_day))
        else:
            values = ("planned", result.draws[0], result.draws, result.total_cost, None)
        for binding, value in zip(bindings, values):
            env.vars[binding.slot] = value

    execute.sym = SSeq(_found_later(bindings, line))
    return execute
