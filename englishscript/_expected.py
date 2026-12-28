"""What an Example expects a sentence to say, and the sentence it expects to fail."""

from __future__ import annotations

from dataclasses import replace

from . import _shown
from ._dependencies import ALL_SAID, depends_on, recorded
from ._sentences import sentence
from .lexer import EnglishError, Token
from .prover import SNoop, SUnknown, detailed
from .runtime import Example

SAID = ("what", "is", "said")
FAILS = ("expect", "that", "to", "fail")
EXPECTED, NOTED, OTHERWISE = "\0expected", "\0noted", "\0otherwise"
MARKERS = (EXPECTED, NOTED, OTHERWISE)
HEARD = recorded(SUnknown("text", "what is said is only known while the program runs"))
USAGE = 'For example: "Withdraw 200 from the account." and, on the next line, "Expect that to fail."'
ONLY_A_FAILURE = ('"Expect that to fail." expects a sentence that is carried out to go wrong. It doesn\'t cover '
                  "a sentence that breaks a rule of the language, which is refused before anything runs.")


def _words(line):
    return tuple(token.low for token in line.tokens[:4] if token.kind == "WORD")


def expects_failure(line):
    return _words(line) == FAILS


def _own_verb(c):
    return "expect" in c.procs


def key(line):
    return id(line.unit), int(line.number)


def paired(c, lines):
    """`lines` with each sentence that is expected to fail put in a Try, with a note of how it ended."""
    if _own_verb(c):
        return lines
    made = []
    for line in lines:
        if expects_failure(line):
            made[-1:] = _pair(c, made[-1] if made else None, line)
            continue
        if line.children:
            inside = paired(c, line.children)
            if any(one is not other for one, other in zip(inside, line.children)) or len(inside) != len(line.children):
                line = replace(line, children=inside)
        made.append(line)
    return made


def _marker(line, word, rest=()):
    return sentence(line, [[Token("WORD", word, line.tokens[0].col, span_end=line.tokens[0].end)], list(rest)])


def _refuse(line, message, hint=USAGE):
    first, last = line.tokens[0], line.tokens[3]
    raise EnglishError(message, line, first.col, last.end - first.col, hint, teach="expected_failure")


def unfinished(c, s):
    """Refuse a sentence that begins "Expect that" and doesn't go on with "to fail"."""
    if not s.at_words(*FAILS[:2]) or c.scope.find(FAILS[1]) is not None:
        return
    at = next(at for at, word in enumerate(FAILS) if not s.toks[at].is_word(word))
    s.fail(f'After "{s.line.text.strip()[:s.toks[at - 1].end - s.toks[0].col]}" comes "{FAILS[at]}".', s.toks[at],
           hint=USAGE, teach="expected_failure")


def alone(c, s):
    """The sentence where no other goes with it: refused, except while completion tries its words in an example."""
    line = s.line
    if c.example_block is None:
        _refuse(line, '"Expect that to fail" is only for tests, so it belongs in an "Example" block.')
    s.i = len(FAILS)
    if s.at_words("because", "of"):
        c.caught_kinds(s, {})
    return _ending(c, s, line)


def _pair(c, before, line):
    if line.terminator != "." or line.children:
        _refuse(line, '"Expect that to fail" is a sentence of its own, with nothing under it.')
    if before is None:
        _refuse(line, "No sentence stands before this one, so there is nothing that could fail.")
    first = before.tokens[0]
    if first.text == EXPECTED or first.is_word("expect") or _words(before)[:2] == ("for", "example"):
        _refuse(line, '"that" is the sentence just before this one, and that sentence is itself a check.')
    if before.children or before.terminator != ".":
        _refuse(line, '"that" is one sentence, and what stands before this one is a block.',
                "Put it inside the block, straight after the sentence that should fail, or give the block a verb.")
    if first.is_word("let"):
        _refuse(line, 'A "Let" only gives a value a name, so there is nothing to expect a failure of.',
                "Put it after the sentence that uses the value.")
    c.expected_lines.add(key(before))
    c.example_block.expected.append(line)
    reason, handlers = line.tokens[4:-1], []
    if reason[:1] and reason[0].is_word("because") and reason[1:2] and reason[1].is_word("of"):
        handlers.append(sentence(line, ["If", "that", "fails", reason], ":", [_marker(line, NOTED)]))
        reason = ()
    handlers.append(sentence(line, ["If", "that", "fails"], ":", [_marker(line, OTHERWISE if handlers else NOTED)]))
    return [sentence(before, ["Try"], ":", [before]), *handlers, _marker(line, EXPECTED, reason)]


def ahead(s):
    return s.toks[0].text in MARKERS


def _slot(line):
    return f"{EXPECTED} {int(line.number)}"


def statement(c, s):
    line, word = s.line, s.next().text
    if word != EXPECTED:
        c.end(s)
        return _note(line, word == NOTED)
    return _ending(c, s, line)


def _ending(c, s, line):
    """The end of the sentence, and the step that says whether the one before it failed as expected."""
    reason = None
    if s.eat_word("because"):
        reason = c.expr(s)
        c.need(s, reason)
        if c.base_prim(reason.type) != "text":
            s.fail_span(f"The reason of a failure is a text, not {c.describe(reason.type)}.", reason.span,
                        hint='For example: Expect that to fail because "there is not enough money".', teach="types")
    c.end(s)

    def step(env):
        error, fits = env.vars.pop(_slot(line), (None, False))
        wanted = reason.fn(env) if reason is not None and error is not None else None
        held = error is not None and fits and (wanted is None or wanted == error.message)
        fact = None if held else _why_not(c, error, reason is not None or not fits)
        record(env.world, line, held, fact)
    step.sym = detailed(SNoop(exprs=(reason.sym,) if reason is not None and reason.sym is not None else ()),
                        sentence="expected failure")
    return step


def _note(line, fits):
    def step(env):
        from .compiler import PROBLEM_ERROR
        env.parent.vars[_slot(line)] = env.vars[PROBLEM_ERROR], fits
    step.sym = detailed(SNoop(), sentence="expected failure")
    return step


def _why_not(c, error, reasoned):
    if not _shown.may_tell_whether_it_stopped(c):
        return "I don't show how it ended: that depends on private information."
    if error is None:
        return "It did not fail."
    if reasoned and getattr(error, "unmet", False):
        return f'{error.message} A refusal by "works only when" has no other reason: write only "Expect that to fail."'
    return f"It failed for another reason: {_shown.quiet(c, error).message}"


def record(world, line, held, fact):
    from ._languages import remap_line_from_source_map
    shown = remap_line_from_source_map(line)
    unit = line.unit
    file = unit.file if unit is not None and unit.kind == "chapter" else None
    world.examples += held
    if world.testing is not None:
        world.testing.append(Example(file, shown.number, shown.text.strip(), held, fact))


class Guards:
    """While an example that expects a failure runs, a verb or worked-out value checks its "works only when"."""

    def __init__(self, c, block):
        self.kept = []
        if not block.expected:
            return
        owners = [shape for _, proc in c.procs.every() for shape in proc.shapes]
        owners += [workout for _, workout in c.workouts.every()]
        for owner in owners:
            if getattr(owner, "pre_fns", ()) and owner.body is not None:
                self.kept.append((owner, owner.body))

    def __enter__(self):
        for owner, body in self.kept:
            owner.body = [_guard(owner), *body]

    def __exit__(self, *_):
        for owner, body in self.kept:
            owner.body = body


def _guard(owner):
    def check(env):
        for allowed, said in owner.pre_fns:
            if not allowed(env):
                error = EnglishError(f'It is refused by "{said}."', stage="run", recoverable=True,
                                     teach="promise_precondition")
                error.unmet = True
                raise error
    check.line = owner.pre_line
    return check


def said_ahead(s):
    return s.at_words(*SAID)


def said(c, s):
    """What is said since the example's first sentence, one line for each time something is said."""
    from .compiler import Expr
    start = s.peek()
    for _ in SAID:
        s.next()
    checks = s.line.tokens[0].is_word("expect") or _words(s.line)[:2] == ("for", "example")
    if c.example_block is None or not checks:
        s.fail_span('"What is said" is only for an "Expect" sentence in an "Example" block.',
                    (start.col, s.prev_end(start.col)),
                    hint='For example: Expect what is said to be "Hello".', teach="expected_words")
    c.example_block.listens = True
    found = Expr("text", lambda env: "\n".join(env.world.said_in_example))
    found.sym = HEARD
    c.flow.read(depends_on(ALL_SAID))
    return c.stamp(s, found, start.col)


def heard(subject, env):
    """What was said, for a check of it that doesn't hold, or None for any other check."""
    if subject.sym is not HEARD:
        return None
    lines = env.world.said_in_example
    if not lines:
        return "In fact, nothing was said."
    return "In fact, this was said: " + ", then ".join(f'"{line}"' for line in lines) + "."


def listen(world):
    world.said_in_example = lines = []

    def noting(say):
        def saying(text):
            lines.append(text)
            return say(text)
        return saying
    world.out, world.err = noting(world.out), noting(world.err)


def explain(c, error):
    """A sentence refused before anything runs is not the failure that was expected."""
    line = getattr(error, "line", None)
    if line is None or getattr(line, "unit", None) is None or key(line) not in c.expected_lines:
        return
    if error.key in ("promise_precondition", "expected_failure"):
        return
    error.hint = f"{error.hint} {ONLY_A_FAILURE}" if error.hint else ONLY_A_FAILURE
