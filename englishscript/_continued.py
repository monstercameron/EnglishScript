"""A comparison that goes on with "and" or "or" and keeps the same subject, as in "is at least 2 and at most 4"."""

from __future__ import annotations

from ._word_hints import shortened_not
from .lexer import EnglishError
from .prover import SBool


_SYMBOLS = ("<", ">", "<=", ">=", "=")


def further(c, s, left, cond, start):
    """`cond` compared `left`, from the token at `start`. Read any "and ..." and "or ..." that compares it again."""
    if not (s.toks[start].is_word("is", "are") or s.toks[start].is_punct(*_SYMBOLS)):
        return cond
    joined = None
    turned = s.toks[start + 1].is_word("not")
    while s.at_word("and", "or"):
        mark = (s.i, len(c.notes))
        op = s.next()
        second = s.peek()
        worded = s.at_word("is", "are")
        if worded:
            s.next()
        negated = s.eat_word("not")
        symbol = s.peek().is_punct(*_SYMBOLS)
        if not (symbol or c.comparator_ahead(s) or worded and s.at_word("between")):
            _refuse_bare_value(s, left, start, op)
            _back(c, s, mark)
            break
        if not (worded or symbol) and _counts_things(c, s):
            _back(c, s, mark)
            break
        if symbol:
            sign = s.next()
            more = c.compare(s, sign.text, left, c.expr(s))
        else:
            more = c.tail(s, left)
        if turned and not negated:
            _refuse_reach(s, left, start, op, second)
        if joined is not None and op.low != joined:
            s.fail('This mixes "and" with "or", so it can be read two ways.', op,
                   hint=f'Say "{left.text}" again and put brackets round the part that belongs together.',
                   teach="and_or")
        joined, turned = op.low, negated
        cond = _both(c, cond, c.negate(more) if negated else more, joined)
    if joined is not None:
        c.joined_on = joined
    return cond


def refuse_in_a_denial(c, s, word):
    """A rule that says "never" or "not" takes one comparison: the next one could be denied or not."""
    if s.at_word("and", "or") and (s.peek(1).is_word("is") or c.comparator_ahead(s, 1)):
        s.fail(f'"{word.low}" in front of a comparison that goes on with "{s.peek().low}" can be read two ways.',
               word, hint="Write each as a rule of its own, on its own line.", teach="and_or")


def atom(c, s):
    """One part of a condition, and the word that went on comparing inside it, if any."""
    held, c.joined_on = c.joined_on, None
    try:
        return c.cond_atom(s), c.joined_on
    finally:
        c.joined_on = held


def _back(c, s, mark):
    s.i = mark[0]
    del c.notes[mark[1]:]


def _counts_things(c, s):
    """Is this "at most 3 dogs are old", a condition of its own, and not a bound on what was compared?"""
    mark = (s.i, len(c.notes))
    try:
        return c.quantified_condition(s) is not None
    except EnglishError:
        return True
    finally:
        _back(c, s, mark)


def _over(s):
    token = s.peek()
    return token.kind == "END" or token.is_punct(",", ".", ":", ")", ";") or token.is_word("and", "or", "then")


def _words(s, first, last):
    return s.line.text[first.col:last.col].strip()


def _refuse_bare_value(s, left, start, op):
    token = s.peek()
    first = _words(s, s.toks[start], op)
    if token.kind == "NUMBER" or token.kind == "STRING":
        s.next()
        if _over(s):
            value = s.line.text[token.col:token.end]
            shortened_not(s, left, first, op, token, value)
            if any(t.is_word("whose") for t in s.toks[max(0, start - 6):start]):
                s.fail(f'"Whose" takes one comparison. For more, write "where" and each one whole.', token,
                       hint=f'For example: "... where its {left.text} {first} {op.low} its {left.text} is {value}".',
                       teach="comparison")
            s.fail(f'After "{op.low}" comes a whole comparison, so say "{left.text}" again.', token,
                   hint=f"Write: {left.text} {first} {op.low} {left.text} is {value}", teach="comparison")
    elif op.low == "or" and token.is_word("more", "less", "fewer"):
        s.next()
        if _over(s):
            number = first.rsplit(" ", 1)[-1]
            bound = "at least" if token.low == "more" else "at most"
            s.fail(f'"or {token.low}" is written "{bound}".', token,
                   hint=f"Write: {left.text} is {bound} {number}", teach="comparison")


def _refuse_reach(s, left, start, op, second):
    first = _words(s, s.toks[start], op)
    rest = _words(s, second, s.toks[s.i])[:s.toks[s.i - 1].end - second.col]
    if rest.startswith(("is ", "are ")):
        rest = rest.split(" ", 1)[1]
    s.fail(f'It is not clear whether "not" also covers what follows "{op.low}".', second,
           hint=f"  (1) {left.text} {first} {op.low} {left.text} is {rest}\n"
                f"  (2) {left.text} {first} {op.low} {left.text} is not {rest}\n"
                "Write the one you mean.", teach="and_or")


def _both(c, first, second, joined):
    a, b = first.fn, second.fn
    cond = type(first)("truth", (lambda env: a(env) and b(env)) if joined == "and" else (lambda env: a(env) or b(env)))
    if joined == "and":
        cond.nt = first.nt | second.nt
    else:
        cond.nf = first.nf | second.nf
    c.propagate_privacy(cond, first, second)
    if first.sym is not None and second.sym is not None:
        cond.sym = SBool(joined, (first.sym, second.sym))
    return cond
