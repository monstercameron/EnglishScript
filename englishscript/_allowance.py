from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from fractions import Fraction

from ._dependencies import SPENDING, depends_on
from .lexer import EnglishError


PROVIDER_LIMITS = "provider limits"


@dataclass(frozen=True)
class Allowance:
    name: str
    limit: Fraction
    line: object = None
    title: str = ""


@dataclass(frozen=True)
class ExecutionProfile:
    max_input_tokens: int
    max_output_tokens: int
    input_usd_per_million: Fraction
    output_usd_per_million: Fraction

    def __post_init__(self):
        if isinstance(self.max_input_tokens, bool) or not isinstance(self.max_input_tokens, int) or self.max_input_tokens < 0:
            raise ValueError("max_input_tokens must be a nonnegative integer")
        if isinstance(self.max_output_tokens, bool) or not isinstance(self.max_output_tokens, int) or self.max_output_tokens < 0:
            raise ValueError("max_output_tokens must be a nonnegative integer")
        object.__setattr__(self, "input_usd_per_million", _fraction(self.input_usd_per_million))
        object.__setattr__(self, "output_usd_per_million", _fraction(self.output_usd_per_million))
        if self.input_usd_per_million < 0 or self.output_usd_per_million < 0:
            raise ValueError("token prices cannot be negative")

    @property
    def worst_case_cost(self):
        return Fraction(
            self.max_input_tokens * self.input_usd_per_million
            + self.max_output_tokens * self.output_usd_per_million,
            1_000_000,
        )

    def actual_cost(self, input_tokens, output_tokens):
        self._check_profile_bounds(input_tokens, output_tokens)
        return self.reported_cost(input_tokens, output_tokens)

    def reported_cost(self, input_tokens, output_tokens):
        if isinstance(input_tokens, bool) or not isinstance(input_tokens, int) or input_tokens < 0:
            raise ValueError("reported input token usage must be a nonnegative integer")
        if isinstance(output_tokens, bool) or not isinstance(output_tokens, int) or output_tokens < 0:
            raise ValueError("reported output token usage must be a nonnegative integer")
        return Fraction(
            input_tokens * self.input_usd_per_million
            + output_tokens * self.output_usd_per_million,
            1_000_000,
        )

    def _check_profile_bounds(self, input_tokens, output_tokens):
        if isinstance(input_tokens, bool) or not isinstance(input_tokens, int) or not 0 <= input_tokens <= self.max_input_tokens:
            raise ValueError("reported input token usage exceeds the declared profile")
        if isinstance(output_tokens, bool) or not isinstance(output_tokens, int) or not 0 <= output_tokens <= self.max_output_tokens:
            raise ValueError("reported output token usage exceeds the declared profile")


@dataclass(frozen=True)
class MeteredReply:
    answer: object
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class AllowanceFrame:
    key: object
    limit: Fraction
    name: str


@dataclass(frozen=True)
class Reservation:
    keys: tuple
    worst_case: Fraction
    profile: ExecutionProfile


def _fraction(value):
    if isinstance(value, bool) or isinstance(value, float):
        raise ValueError("allowance money must be an exact integer, fraction, or decimal string")
    if isinstance(value, Fraction):
        return value
    return Fraction(value)


def _declared_spend(steps):
    from .prover import SCall, SIf, SIndirectCall, SLoop, SSeq, STry, SConst, detail_of

    def walk(items, active):
        total = Fraction(0)
        found = False
        for item in items:
            amount, present = one(item, active)
            total += amount
            found = found or present
        return total, found

    def certain(choices):
        return (min(amount for amount, _ in choices), all(present for _, present in choices)) \
            if choices else (Fraction(0), False)

    def verb(proc, active):
        if any(proc is running for running in active):
            return Fraction(0), False
        total, found = walk(getattr(proc, "sym_body", ()), active + (proc,))
        expression = getattr(proc, "spends_expr", None)
        if expression is not None and expression.literal:
            total += max(Fraction(0), _fraction(expression.fn(None)))
            found = True
        return total, found

    def one(item, active):
        if isinstance(item, SSeq):
            return walk(item.steps, active)
        if isinstance(item, SCall):
            return verb(item.proc, active)
        if isinstance(item, SIndirectCall):
            return certain([verb(target, active) for target in detail_of(item).get("targets", ())])
        if isinstance(item, SLoop) and item.kind == "repeat" and isinstance(item.count_expr, SConst):
            amount, present = walk(item.body, active)
            count = max(0, int(_fraction(item.count_expr.value)))
            return amount * count, present and count > 0
        if isinstance(item, SIf):
            return certain([walk(body, active) for body in [body for _, body in item.branches] + [item.else_steps]])
        if isinstance(item, STry):
            return walk(item.always_steps, active)
        return Fraction(0), False

    return walk(steps, ())


def keep_public(c, s, amount):
    """What remains of an allowance can be read, and shows in which charge fails, so no private amount goes into it."""
    if amount.protected:
        s.fail_span(f"A charge or a limit can't come from private data ({amount.protected_from or amount.text}), "
                    "because anyone can read what remains of an allowance, or see which later charge fails.",
                    amount.span, hint="Charge an amount worked out from public data.", teach="privacy")
    c.record_store_role_deps("what remains of an allowance", s.line, amount.role_deps)
    if amount.global_deps or amount.call_deps:
        c.privacy_global_sinks.append(("store", s.line, amount.span, "what remains of an allowance",
                                       amount.global_deps, amount.call_deps))


def charged_body(c, proc):
    """The verb's body, led by its declared charge so that every way of running it pays."""
    if proc.spends_expr is None:
        return proc.body
    from .prover import SNoop

    in_usd = c.base_prim(proc.spends_type) in {"money", "USD"}

    def step(env):
        charge(env, proc, in_usd)

    step.sym = SNoop()
    step.line = getattr(proc.body[0], "line", proc.line) if proc.body else proc.line
    step.declared_charge = True
    return [step, *proc.body]


def charge(env, proc, in_usd):
    world = env.world
    if not world.allowance_stack:
        return
    if not in_usd:
        raise _exhausted(f'"{proc.verb}" spends {proc.spends_type}, which an allowance in USD cannot cover.', proc.line)
    cost = proc.spends_expr.fn(env)
    if cost < 0:
        raise _exhausted(f'"{proc.verb}" declares a charge below $0.', proc.line)
    for key in reserve_cost(
        world, cost, line=proc.line,
        message=lambda cost, left: f'"{proc.verb}" spends {_money(cost)}, but only {_money(left)} remains in its allowance.',
    ):
        record_charge(world, "allowance", key, _fraction(cost), cannot_be_undone(proc))


def cannot_be_undone(proc):
    """Whether what the verb does reaches outside the program, so that its charge stays when the rest is put back."""
    from .compiler import outside_effects

    return bool(outside_effects(getattr(proc, "actual_effects", None) or {})) \
        or getattr(proc, "actual_asks_user", None) is not None


def record_charge(world, what, key, amount, stays):
    """Note a declared charge already taken from an allowance or a delegated limit, so that it can be given back."""
    entry = (what, key, stays)
    world.charges[entry] = world.charges.get(entry, 0) + amount


def charged_since(world, mark):
    return {entry: total - mark.get(entry, 0) for entry, total in world.charges.items() if total != mark.get(entry, 0)}


def _take(world, what, key, amount):
    if what == "allowance":
        spent = world.external_spend.get(key, Fraction(0)) + amount
        if spent:
            world.external_spend[key] = spent
        else:
            world.external_spend.pop(key, None)
        return
    for grant in world.authorizations:
        if grant["number"] == key:
            grant["remaining"] -= amount


def refund(world, amounts):
    for (what, key, stays), amount in amounts.items():
        _take(world, what, key, -amount)
        record_charge(world, what, key, -amount, stays)


def put_back_charges(world, mark):
    """After the world is put back as it was at `mark`: give back the charges made since, except those that stay."""
    for entry in {**mark, **world.charges}:
        what, key, stays = entry
        since = world.charges.get(entry, 0) - mark.get(entry, 0)
        if not stays:
            if what == "allowance":
                _take(world, what, key, -since)
            world.charges[entry] = mark.get(entry, 0)
        elif what == "grant":
            _take(world, what, key, since)


def forget_charges(world, mark):
    """After a simulated run has been put back: what stays in a real failure never happened in this one."""
    for entry in {**mark, **world.charges}:
        what, key, stays = entry
        if stays:
            _take(world, what, key, mark.get(entry, 0) - world.charges.get(entry, 0))
            world.charges[entry] = mark.get(entry, 0)


def init_allowance_state(c):
    c.allowances = {}
    c.allowance_compile_stack = []


def allowance_ahead(s):
    return s.at_words("an", "allowance", "called")


def define_allowance(c, s):
    c.needs_block(s, False)
    if c.scope is not c.globals:
        s.fail('Declare an allowance at the top level of the program.', s.peek(), teach="top_level")
    for _ in range(3):
        s.next()
    name_tokens = []
    while not s.at_end() and not s.at_words("has", "a", "limit"):
        name_tokens.append(s.next())
    if not name_tokens:
        s.fail('Give the allowance a name after "An allowance called".', s.peek(), teach="sentence_form")
    name = " ".join(tok.low for tok in name_tokens)
    if name in c.allowances:
        s.fail_span(f'An allowance called "{name}" is already declared.',
                    (name_tokens[0].col, name_tokens[-1].end), teach="taken")
    s.expect_word("has", teach="sentence_form")
    s.expect_word("a", teach="sentence_form")
    s.expect_word("limit", teach="sentence_form")
    s.expect_word("of", teach="sentence_form")
    limit = c.expr(s)
    c.need(s, limit)
    if limit.type not in {"money", "USD"}:
        s.fail_span('An allowance limit must be an amount in USD, such as "$5.00".', limit.span, teach="fit")
    if not limit.literal:
        s.fail_span("A named allowance needs a fixed dollar limit.", limit.span, teach="promise_form")
    value = limit.fn(None)
    if value < 0:
        s.fail_span("An allowance limit cannot be less than $0.", limit.span, teach="fit")
    c.end(s)
    c.allowances[name] = Allowance(name, Fraction(value), s.line, " ".join(tok.text for tok in name_tokens))
    from .prover import SNoop
    step = lambda env: None
    step.sym = SNoop()
    return step


def within_allowance_ahead(s):
    return s.at_words("within", "an", "allowance", "of") and s.line.terminator == ":"


def statement(c, s):
    c.needs_block(s, True)
    for _ in range(4):
        s.next()
    limit_expr = c.expr(s)
    c.need(s, limit_expr)
    if limit_expr.type not in {"money", "USD"}:
        s.fail_span('"Within an allowance of" needs an amount in USD.', limit_expr.span, teach="fit")
    if getattr(limit_expr, "integrity", None) == "opinion":
        s.fail_span("An allowance limit cannot come from a model opinion.", limit_expr.span, teach="evidence")
    source = None
    if s.eat_word("from"):
        matches = c.match_words(s, c.allowances)
        if matches is None:
            s.fail(f'I don\'t know a named allowance starting with "{s.peek().text}".', s.peek(), teach="unknown")
        source, count = matches
        for _ in range(count):
            s.next()
    c.end(s)
    from ._private_flow import note_failable
    note_failable(c, (limit_expr,))
    if not limit_expr.literal:
        c.flow.may_fail()
        c.dependencies.rests_on(SPENDING, limit_expr.marks.deps, s.line)
    literal_limit = Fraction(limit_expr.fn(None)) if limit_expr.literal else None
    if literal_limit is not None and literal_limit < 0:
        s.fail_span("An allowance limit cannot be less than $0.", limit_expr.span, teach="fit")
    if c.allowance_compile_stack and literal_limit is not None:
        outer = c.allowance_compile_stack[-1]
        if outer is not None and literal_limit > outer:
            s.fail_span(
                f"This inner allowance ({_money(literal_limit)}) exceeds the enclosing allowance ({_money(outer)}).",
                limit_expr.span,
                teach="promise_form",
            )
    if source is not None and literal_limit is not None and literal_limit > c.allowances[source].limit:
        s.fail_span(
            f'This allowance ({_money(literal_limit)}) exceeds "{source}" ({_money(c.allowances[source].limit)}).',
            limit_expr.span,
            teach="promise_form",
        )
    line = s.line
    from .compiler import Effects
    c.allowance_compile_stack.append(literal_limit)
    try:
        with c.recording(Effects(of_rounds=True)) as inside:
            body = c.block(line.children)
    finally:
        c.allowance_compile_stack.pop()
    if inside.called_procs or {"model", "judge", "web"} & set(inside.direct_effects):
        keep_public(c, s, limit_expr)
    spend_bound, has_declared_spend = _declared_spend(tuple(getattr(sentence, "sym", None) for sentence in body))
    if has_declared_spend:
        if literal_limit is None:
            s.fail("A spending allowance needs a fixed limit to check its cumulative charge.", s.peek(), teach="promise_unknown")
        if spend_bound > literal_limit:
            s.fail(
                f"The declared charges total {_money(spend_bound)}, which exceeds this allowance ({_money(literal_limit)}).",
                s.peek(), teach="promise_form",
            )
    c.end(s)
    limit_fn = limit_expr.fn
    source_allowance = c.allowances.get(source) if source is not None else None

    @contextmanager
    def with_frames(env):
        value = limit_fn(env)
        if isinstance(value, bool) or not isinstance(value, (int, Fraction)) or value < 0:
            raise _exhausted("The allowance limit must be a nonnegative exact USD amount.", line)
        value = Fraction(value)
        outer_frames = env.world.allowance_stack
        if any(value > frame.limit for frame in outer_frames):
            raise _exhausted("This inner allowance exceeds its enclosing allowance.", line)
        frames = [AllowanceFrame(object(), value, "this request")]
        if source_allowance is not None:
            frames.append(AllowanceFrame(
                ("named-allowance", source_allowance.name),
                source_allowance.limit,
                source_allowance.name,
            ))
        env.world.allowance_stack.extend(frames)
        try:
            yield
        finally:
            del env.world.allowance_stack[-len(frames):]

    def step(env):
        with with_frames(env):
            c.run_block(body, env)

    from .compiler import carry_out, may_wait
    from .prover import SNoop, SSeq
    step.sym = SSeq(tuple(
        symbol if symbol is not None else SNoop(line=getattr(sentence, "line", line))
        for sentence in body
        for symbol in (getattr(sentence, "sym", None),)
    ))
    step.answers = c.answers(body)
    step.leaves = c.leaves(body)
    if may_wait(body):
        async def waiting(env):
            from .runtime import Env
            with with_frames(env):
                await carry_out(body, Env(env))
        step.waits = waiting
    return step


def remaining_allowance_ahead(c, s):
    if not c.allowances:
        return None
    words = c.match_words(s, c.allowances)
    if words is None:
        return None
    name, count = words
    pos = s.peek(count)
    return name if pos.kind == "POS" and s.peek(count + 1).is_word("remaining") and s.peek(count + 2).is_word("allowance") else None


def remaining_allowance(c, s, name):
    from .compiler import Expr
    start = s.peek().col
    for _ in name.split():
        s.next()
    if s.peek().kind != "POS":
        s.fail('After a named allowance, write "\'s remaining allowance".', s.peek(), teach="sentence_form")
    s.next()
    s.expect_word("remaining", teach="sentence_form")
    s.expect_word("allowance", teach="sentence_form")
    allowance = c.allowances[name]
    expr = Expr("money", lambda env, a=allowance: remaining(env.world, a))
    expr.text = f"{allowance.title}'s remaining allowance"
    from .prover import SAllowanceAmount
    expr.sym = SAllowanceAmount(expr.text, allowance.limit)
    c.flow.read(depends_on(SPENDING))
    return c.stamp(s, expr, start)


def total_spending_ahead(c, s):
    at = 1 if s.at_word("the") else 0
    if not c.allowances or not s.peek(at).is_word("total") or not s.peek(at + 1).is_word("spending") \
            or not s.peek(at + 2).is_word("from"):
        return None
    found = c.match_words(s, c.allowances, at + 3)
    return None if found is None else (found[0], at + 3 + found[1])


def total_spending(c, s, found):
    from .compiler import Expr
    from .prover import SAllowanceAmount

    name, count = found
    start = s.peek().col
    for _ in range(count):
        s.next()
    allowance = c.allowances[name]
    expr = Expr("money", lambda env: spent_from(env.world, allowance))
    expr.text = f"the total spending from {allowance.title}"
    expr.sym = SAllowanceAmount(expr.text, allowance.limit, PROVIDER_LIMITS)
    c.flow.read(depends_on(SPENDING))
    return c.stamp(s, expr, start)


def assumptions_of(c, sym):
    """The assumptions a promise about spending depends on, declared so that reports can name them."""
    from ._policy_syntax import AssumptionDef
    from .prover import SAllowanceAmount, _sym_nodes

    if not any(isinstance(node, SAllowanceAmount) and node.capped_by for node in _sym_nodes(sym)):
        return frozenset()
    c.assumptions.setdefault(PROVIDER_LIMITS, AssumptionDef(
        PROVIDER_LIMITS, None, prose="every model provider stays within its declared token limits and prices"))
    return frozenset((PROVIDER_LIMITS,))


def spent_from(world, allowance):
    return world.external_spend.get(("named-allowance", allowance.name), Fraction(0))


def remaining(world, allowance):
    return max(Fraction(0), allowance.limit - spent_from(world, allowance))


def reserve_cost(world, cost, *, line=None, require_active=False, message=None, missing_message=None, frames=None):
    cost = _fraction(cost)
    if cost < 0:
        raise ValueError("reserved cost cannot be negative")
    frames = tuple(world.allowance_stack) if frames is None else tuple(frames)
    if not frames:
        if require_active:
            raise _exhausted(missing_message or "This action needs an active allowance.", line)
        return None
    caps = {}
    for frame in frames:
        if frame.key in caps:
            caps[frame.key] = min(caps[frame.key], frame.limit)
        else:
            caps[frame.key] = frame.limit
    for key, limit in caps.items():
        spent = world.external_spend.get(key, Fraction(0))
        if spent + cost > limit:
            left = max(Fraction(0), limit - spent)
            detail = message(cost, left) if message is not None else "This cost exceeds the remaining allowance."
            raise _exhausted(detail, line)
    for key in caps:
        world.external_spend[key] = world.external_spend.get(key, Fraction(0)) + cost
    return tuple(caps)


def reserve_call(world, listener, kind, args):
    frames = tuple(world.allowance_stack)
    if not frames:
        return None
    profile = getattr(listener, "f4_profile", None)
    if profile is None:
        profile = getattr(getattr(listener, "__self__", None), "f4_profile", None)
    if isinstance(profile, dict):
        profile = profile.get(kind)
    if callable(profile):
        profile = profile(kind, *args)
    if not isinstance(profile, ExecutionProfile):
        raise _exhausted("The active allowance cannot call a listener without a declared execution profile.")
    worst_case = profile.worst_case_cost
    keys = reserve_cost(
        world, worst_case,
        message=lambda cost, left: f'This call needs up to {_money(cost)}, but only {_money(left)} remains in its allowance.',
        frames=frames,
    )
    return Reservation(keys, worst_case, profile)


def release_call(world, reservation):
    if reservation is None:
        return
    for key in reservation.keys:
        remaining = world.external_spend.get(key, Fraction(0)) - reservation.worst_case
        if remaining > 0:
            world.external_spend[key] = remaining
        else:
            world.external_spend.pop(key, None)


def settle_call(world, reservation, reply):
    from .runtime import Arrival
    if isinstance(reply, Arrival):
        return Arrival(settle_call(world, reservation, reply.reply), reply.at)
    if isinstance(reply, MeteredReply):
        if reservation is None:
            return reply.answer
        try:
            actual = reservation.profile.reported_cost(reply.input_tokens, reply.output_tokens)
        except ValueError as error:
            raise _exhausted(f"The listener reported invalid token usage: {error}.") from None
        adjustment = actual - reservation.worst_case
        for key in reservation.keys:
            world.external_spend[key] += adjustment
        try:
            reservation.profile._check_profile_bounds(reply.input_tokens, reply.output_tokens)
        except ValueError as error:
            raise _exhausted(f"The listener reported usage outside its declared profile: {error}.") from None
        if actual > reservation.worst_case:
            raise _exhausted("The listener's reported cost exceeded its reserved worst-case allowance.")
        return reply.answer
    return reply


def _money(amount):
    return f"${amount:.2f}" if isinstance(amount, Fraction) and (amount * 100).denominator == 1 else f"${amount}"


def _exhausted(message, line=None):
    return EnglishError(
        message,
        line,
        stage="run",
        recoverable=True,
        problem="exhausted allowance",
        teach="exhausted_allowance",
    )
