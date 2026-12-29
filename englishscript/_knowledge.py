from __future__ import annotations

from fractions import Fraction
import inspect
from types import SimpleNamespace

from . import _private_flow as private_flow
from ._dependencies import CLOCK, depends_on, recorded
from .lexer import EnglishError
from .runtime import Pause, TaggedValue


def _seconds(value):
    result = Fraction(value)
    if result < 0:
        raise ValueError("a knowledge lifetime cannot be negative")
    return result


def known(value, now, ttl=None, sources=()):
    """Build a known fact, retaining its exact observation time and provenance."""
    now = Fraction(now)
    fields = [("value", value), ("verified at", now), ("sources", tuple(sources))]
    if ttl is not None:
        fields.append(("expires at", now + _seconds(ttl)))
    return TaggedValue("known", tuple(fields))


def unknown():
    return TaggedValue("unknown")


def disputed(claims=(), sources=()):
    return TaggedValue("disputed", (("claims", tuple(claims)), ("sources", tuple(sources))))


def symbolic(tag, value=None, ttl=None):
    from .prover import SKnowledgeValue
    return SKnowledgeValue(tag, value, ttl)


def _knowledge_check(value, wanted, expected, *, assumption=False, negated=False):
    from .prover import SKnowledgeCheck
    return SKnowledgeCheck(value, wanted, expected, assumption, negated)


def status(value, now):
    """Return known, unknown, disputed, or stale without mutating the stored fact."""
    if not isinstance(value, TaggedValue) or value.tag not in {"known", "unknown", "disputed"}:
        raise TypeError("expected an EnglishScript knowledge value")
    if value.tag == "known" and "expires at" in value._map and Fraction(now) >= value.field("expires at"):
        return "stale"
    return value.tag


def is_current(value, now):
    return status(value, now) == "known"


def matches_status(value, expected_status, now, expected_value=None):
    actual = status(value, now)
    if expected_status in ("known", "current"):
        return actual == "known" if expected_value is None else (
            actual == "known" and value.field("value") == expected_value
        )
    return actual == expected_status


def current_value(value, now, line=None):
    state = status(value, now)
    if state != "known":
        messages = {
            "unknown": "The value is unknown; establish it before using it as a plain value.",
            "disputed": "The value is disputed; resolve its claims before using it as a plain value.",
            "stale": "The value is stale; establish it again before using it as a plain value.",
        }
        raise EnglishError(messages[state], line, stage="run", recoverable=True, teach="unknown")
    return value.field("value")


def as_far_as_we_know(value, expected, now):
    """An explicit default assumption: unknown counts as the expectation; conflict does not."""
    state = status(value, now)
    return state == "unknown" or state == "stale" or (state == "known" and value.field("value") == expected)


def schedule_expiry(strands, at, callback):
    """Keep an existing Strands clock awake until a knowledge value expires."""
    at = Fraction(at)

    async def expire():
        await Pause(("time", at))
        result = callback()
        if inspect.isawaitable(result):
            await result

    return strands.begin(expire())


_STATUS_WORDS = {"current", "stale", "known", "unknown", "disputed"}


def _record_clock_read(compiler, line):
    compiler.flow.read(depends_on(CLOCK))
    compiler.record_read_external(line)
    for effects in getattr(compiler, "recorders", ()):
        if effects.direct_reads_external is None:
            effects.direct_reads_external = line


def status_condition_ahead(sentence, left):
    if not left.type.startswith("\0known:") or not sentence.at_word("is"):
        return False
    offset = 1 + int(sentence.peek(1).is_word("not"))
    if sentence.peek(offset).low in _STATUS_WORDS:
        return True
    return sentence.at_words("is", "no", "longer", "current") or sentence.at_words("is", "not", "no", "longer", "current")


def status_condition(compiler, sentence, left):
    from .compiler import Expr, unwrap_known
    from .prover import SUnknown
    sentence.expect_word("is")
    negated = bool(sentence.eat_word("not"))
    if sentence.at_words("no", "longer", "current"):
        for _ in range(3):
            sentence.next()
        wanted, expected = "stale", None
    else:
        tok = sentence.next()
        wanted = tok.low
        if wanted not in _STATUS_WORDS:
            sentence.fail('After a known value comes "is current", "is stale", "is unknown", "is disputed", or "is known to be ...".', tok, teach="types")
        expected = None
        if wanted == "known":
            if sentence.at_words("to", "be"):
                sentence.next()
                sentence.next()
                expected = compiler.expr(sentence)
            elif sentence.peek().kind == "END" or sentence.at_word("and", "or"):
                pass
            else:
                expected = compiler.expr(sentence)
            if expected is not None:
                underlying = unwrap_known(left.type)
                if not compiler.fits(expected.type, underlying):
                    sentence.fail_span(f'This is {compiler.describe(expected.type)}, not {compiler.describe(underlying)}.', expected.span, teach="fit")
    _record_clock_read(compiler, sentence.line)
    left_fn = left.fn
    expected_fn = expected.fn if expected is not None else None
    def test(env):
        now = env.world.strands.now() if env.world.strands is not None else 0
        answer = matches_status(left_fn(env), wanted, now, expected_fn(env) if expected_fn is not None else None)
        return not answer if negated else answer
    result = Expr("truth", test)
    compiler.propagate_privacy(result, left, *(tuple([expected]) if expected is not None else ()))
    from . import _policy_syntax
    _policy_syntax.propagate_integrity(result, left, *(tuple([expected]) if expected is not None else ()))
    result.sym = (recorded(SUnknown("truth", "knowledge status is not a plain fact"), left,
                           *(() if expected is None else (expected,)))
                  if left.sym is None or compiler.recorders or (expected is not None and expected.sym is None) else
                  _knowledge_check(left.sym, wanted, expected.sym if expected is not None else None,
                                   negated=negated))
    return result


def assumption_ahead(sentence):
    return sentence.at_words("as", "far", "as", "we", "know") and sentence.peek(5).is_punct(",")


def assumption_condition(compiler, sentence):
    from .compiler import Expr, unwrap_known
    from .prover import SUnknown
    for _ in range(5):
        sentence.next()
    sentence.expect_punct(",")
    fact = compiler.expr(sentence)
    if not fact.type.startswith("\0known:"):
        sentence.fail_span('"As far as we know" needs a value of type "known ...".', fact.span, teach="types")
    sentence.expect_word("is")
    expected = compiler.expr(sentence)
    underlying = unwrap_known(fact.type)
    if not compiler.fits(expected.type, underlying):
        sentence.fail_span(f'This is {compiler.describe(expected.type)}, not {compiler.describe(underlying)}.', expected.span, teach="fit")
    _record_clock_read(compiler, sentence.line)
    fact_fn, expected_fn = fact.fn, expected.fn
    result = Expr("truth", lambda env: as_far_as_we_know(
        fact_fn(env), expected_fn(env), env.world.strands.now() if env.world.strands is not None else 0
    ))
    compiler.propagate_privacy(result, fact, expected)
    from . import _policy_syntax
    _policy_syntax.propagate_integrity(result, fact, expected)
    result.sym = (recorded(SUnknown("truth", "an explicit assumption over epistemic state"), fact, expected)
                  if fact.sym is None or expected.sym is None or compiler.recorders else
                  _knowledge_check(fact.sym, "", expected.sym, assumption=True))
    return result


def expiry_reaction_ahead(sentence):
    tokens = sentence.toks[sentence.i:-1]
    return [token.low for token in tokens[-4:]] == ["is", "no", "longer", "current"]


def _watched_fact(compiler, sentence):
    """The knowledge a reaction watches: (kind or None, each(world), source).
    each(world) gives (owner, value) pairs; the owner of a variable's value is None.
    source says whether what is known there is private."""
    from .compiler import base, is_known_type

    compiler_scope = compiler.scope.visible()
    match = compiler.match_words(sentence, compiler_scope)
    if match and is_known_type(compiler_scope[match[0]].type):
        name, count = match
        for _ in range(count):
            sentence.next()
        binding = compiler_scope[name]
        slot = binding.slot
        private = compiler.is_value_protected(binding)
        source = SimpleNamespace(
            protected=private, protected_from=binding.protected_from if private else None,
            global_deps=binding.global_deps | {slot}, call_deps=binding.call_deps)
        return None, lambda world: [(None, world.globals.get(slot))], source
    owner_name = None
    if sentence.eat_word("a", "an"):
        kind = compiler.read_kind(sentence)
    else:
        named = compiler.match_words(sentence, compiler.names)
        if not named:
            sentence.fail('After "Whenever" comes knowledge, such as "a customer\'s debt status".', teach="reaction_form")
        for _ in range(named[1]):
            sentence.next()
        entry = compiler.names[named[0]]
        kind, owner_name = compiler.kinds[entry[1]], entry.slot
    if sentence.peek().kind != "POS":
        sentence.fail(f'After "{kind.word}" comes one of its properties, such as "\'s debt status".', teach="reaction_form")
    sentence.next()
    member = compiler.match_member(sentence, kind.name)
    if member is None or member[0] not in kind.fields:
        compiler.no_member(sentence, kind.name)
    field, count = member
    if not is_known_type(base(kind.fields[field])):
        sentence.fail(f'The {field} of {kind.word} is not knowledge, so it is always current.',
                      teach="reaction_form")
    for _ in range(count):
        sentence.next()

    def each(world):
        if owner_name is not None:
            owners = [world.named.get(owner_name)]
        else:
            owners = world.things.get(kind.name, ())
        return [(thing, thing.fields.get(field)) for thing in owners if thing is not None and not thing.removed]

    private = field in kind.private_fields
    source = SimpleNamespace(protected=private, protected_from=f"{kind.word}'s private {field}" if private else None,
                             global_deps=frozenset(), call_deps=frozenset())
    return kind.name, each, source


def expiry_reaction(compiler, sentence, start):
    """Whenever <knowledge> is no longer current: the block runs when a known value expires."""
    from .compiler import Effects, Env, Proc, Scope, carry_out
    from .prover import SNoop

    if (compiler.scope is not compiler.globals or compiler.verb is not None or compiler.workout is not None
            or compiler.comp_stack):
        sentence.fail("A knowledge expiry reaction belongs at the top level.", start, teach="top_level")
    kind, each, source = _watched_fact(compiler, sentence)
    for word in ("is", "no", "longer", "current"):
        sentence.expect_word(word, teach="reaction_form")
    compiler.end(sentence)
    compiler.timed = compiler.strands_started = True
    scope = compiler.subject_scope(kind) if kind is not None else Scope(compiler.globals)
    effects = Effects(scope)
    effects.line = sentence.line
    outer = compiler.current_reaction_effects
    compiler.current_reaction_effects = effects
    try:
        with (compiler.fresh(verb=Proc("whenever_async", [], sentence.line)), compiler.recording(effects),
              private_flow.decided_by(compiler, (source,), sentence.line.number)):
            body = compiler.block(sentence.line.children, scope)
    finally:
        compiler.current_reaction_effects = outer
    compiler.nonlocal_reactions.append(effects)
    compiler.reactions_sym.append((kind, tuple(getattr(step, "sym", None) for step in body), sentence.line))

    def step(env):
        world = env.world
        watched = {}

        def refresh(target):
            present = {None if owner is None else owner.serial: (owner, value) for owner, value in each(target)}
            for key in [key for key, (value, _) in watched.items() if key not in present or present[key][1] is not value]:
                pending = watched.pop(key)[1]
                if pending is not None:
                    target.strands.abandon(pending)
            for key, (owner, value) in present.items():
                if key not in watched:
                    watched[key] = (value, watch(target, key, owner, value))

        def watch(target, key, owner, value):
            if not isinstance(value, TaggedValue) or value.tag != "known" or "expires at" not in value._map:
                return None

            async def fire():
                watched[key] = (value, None)
                frame = Env(target.globals)
                if kind is not None:
                    frame.vars[kind] = owner
                await carry_out(body, frame)

            return schedule_expiry(target.strands, value.field("expires at"), fire)

        world.on_step.append(refresh)
        refresh(world)

    step.sym = SNoop()
    return step


def read_lifetime(sentence):
    from .compiler import TIME_UNITS

    amount = sentence.peek()
    if amount.kind != "NUMBER" or sentence.peek(1).kind != "WORD" or sentence.peek(1).low not in TIME_UNITS:
        sentence.fail('A knowledge lifetime is a number followed by a time unit, such as "30 days".', amount, teach="types")
    sentence.next()
    return amount.value * TIME_UNITS[sentence.next().low]


def declare_lifetime(compiler, sentence, kind, field, type_):
    """, considered current for <time>: after a property that holds knowledge."""
    from .compiler import base, is_known_type

    sentence.next()
    start = sentence.peek()
    for _ in range(3):
        sentence.next()
    if not is_known_type(base(type_)) or kind.is_record:
        sentence.fail(f'Only a "known" property of a thing can go out of date, such as "(known number)".',
                      start, teach="types")
    compiler.lifetimes[(kind.name, field)] = read_lifetime(sentence)


def with_lifetime(compiler, value, kind, field):
    """`value` as the property keeps it: knowledge that gives no lifetime takes the property's."""
    from copy import copy
    from .prover import SKnowledgeValue

    lifetime = next((compiler.lifetimes[(owner, field)] for owner in compiler.ancestors(kind.name)
                     if (owner, field) in compiler.lifetimes), None)
    if lifetime is None:
        return value
    inner, sym = value.fn, value.sym
    kept = copy(value)
    kept.fn = lambda env: _lasting(inner(env), lifetime)
    if not isinstance(sym, SKnowledgeValue):
        kept.sym = None
    elif sym.tag == "known" and sym.ttl is None:
        kept.sym = SKnowledgeValue(sym.tag, sym.value, lifetime)
    return kept


def _lasting(value, lifetime):
    if value is None or value.tag != "known" or "expires at" in value._map:
        return value
    return TaggedValue("known", (*value._map.items(), ("expires at", value.field("verified at") + lifetime)))
