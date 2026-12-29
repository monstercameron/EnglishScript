""""The attempt" in "Try up to ... times": which attempt this is, from 1."""

from fractions import Fraction

NAME = "attempt"
SLOT = "\0attempt "


def is_attempt(slot):
    return isinstance(slot, str) and slot.startswith(SLOT)


def scope_of(c, line):
    """The scope of the block and of its delay."""
    from .compiler import Binding, Scope

    scope = Scope(c.scope)
    scope.names[NAME] = Binding(NAME, "number", fixed=True, slot=f"{SLOT}{line.number}")
    return scope


def refuse_two_meanings(c, s, binding):
    """Refuse "the attempt" where the program has given that name to something of its own."""
    sent_here = c.verb is not None and c.verb.verb.startswith("handle crossing ")
    if sent_here or not is_attempt(binding.slot):
        return
    scope = c.scope
    while scope is not None:
        found = scope.find(NAME)
        if found is None:
            break
        if not is_attempt(found.slot):
            _two_meanings(s)
        scope = scope.parent


def _two_meanings(s):
    s.fail('"The attempt" can be read two ways here: the number of this attempt, and the attempt this program names itself.',
           hint='Give the one of the program another name, such as "the booking".', teach="ambiguous_name")


def refuse_a_change(s, expr):
    if is_attempt(expr.target[1]):
        s.fail_span('"The attempt" is counted by "Try up to", so it can\'t be changed.', expr.span, teach="changeable")


def refuse_a_new_one(c, s, name, tok):
    found = c.scope.find(name)
    if found is not None and is_attempt(found.slot):
        s.fail('Inside "Try up to", "the attempt" is the number of this attempt.', tok,
               hint="Choose another name for this one.", teach="taken")


def only_in_a_retry(s):
    """Refuse "the attempt" where nothing is tried again."""
    s.fail('"The attempt" only means something inside a "Try up to ... times:" block, or in its delay.', s.peek(), teach="place")


def ends_them(s, tries):
    """Whether this "If that fails" says "without trying again"."""
    if not (s.at_word("without") or s.peek().is_punct(",") and s.peek(1).is_word("without")):
        return False
    if not s.eat_punct(","):
        s.fail('A comma goes before "without trying again".', s.peek(), teach="try")
    start = s.peek()
    for word in ("without", "trying", "again"):
        s.expect_word(word, hint='Write "If that fails because of <a kind of problem>, without trying again:".', teach="try")
    if not tries:
        s.fail('Only "Try up to ... times:" tries again, so a "Try:" needs no "without trying again".', start,
               hint='Leave out ", without trying again".', teach="try")
    return True


def refuse_no_second_one(final, line):
    """Refuse a "Try up to" whose every clause ends it."""
    if final and all(final):
        from .compiler import Sentence

        Sentence(line).fail('Every "If that fails" here says "without trying again", so there is never a second attempt.', line.tokens[0],
                            hint='Write "Try:" and leave out ", without trying again", or say which problems are worth another '
                                 "attempt.", teach="try")


def refuse_a_delay_below_zero(c, s, delay, scope):
    """Refuse a delay that is negative in every attempt."""
    from . import _private_flow
    from .prover import SCmp, SConst, SVar

    number = SVar(scope.names[NAME].slot, NAME, "number")
    if delay.sym is not None and _private_flow.never(
            c, SCmp(">=", delay.sym, SConst(0, "time")), [(SCmp(">=", number, SConst(1, "number")), True)]):
        s.fail_span("The wait between attempts cannot be negative.", delay.span, teach="rounding")


def numbered(env, slot, number):
    """The variables of one attempt."""
    from .runtime import Env

    inner = Env(env)
    inner.vars[slot] = Fraction(number)
    return inner
