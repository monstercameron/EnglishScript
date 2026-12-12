from __future__ import annotations

from fractions import Fraction
import inspect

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
    result.sym = (SUnknown("truth", "knowledge status is not a plain fact")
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
    result.sym = (SUnknown("truth", "an explicit assumption over epistemic state")
                  if fact.sym is None or expected.sym is None or compiler.recorders else
                  _knowledge_check(fact.sym, "", expected.sym, assumption=True))
    return result
