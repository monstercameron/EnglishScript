import re

from .lexer import EnglishError, Line, Token, tokenize


_DEFER = re.compile(r"^\s*before\s+leaving\s*:\s*$", re.IGNORECASE)


def _is_defer(line):
    return bool(_DEFER.fullmatch(line.text))


def _check_cleanup(line):
    if not line.children:
        raise EnglishError('"Before leaving:" needs at least one sentence in its block.',
                           line, 0, len(line.text), teach="empty_block")
    pending = list(line.children)
    while pending:
        child = pending.pop()
        words = [token.low for token in child.tokens if token.kind == "WORD"]
        exits = (
            words == ["stop"]
            or words[:2] == ["stop", "repeating"]
            or words[:3] == ["stop", "at", "this"]
            or words[:3] == ["the", "answer", "is"]
            or words[:2] == ["skip", "this"]
            or words[:3] == ["end", "the", "program"]
        )
        if exits:
            raise EnglishError('"Before leaving:" cannot contain a sentence that leaves its block.',
                               child, 0, len(child.text), teach="leaving_form")
        pending.extend(child.children)


def _generated(text, anchor, children=None, deferred_cleanup=False):
    line = Line(anchor.number, text, anchor.indent, unit=anchor.unit,
                math_symbols=anchor.math_symbols, children=list(children or ()))
    line.terminator = ":"
    tokens = []
    tokenize(text, line, 0, len(text), tokens)
    if tokens and tokens[-1].is_punct(":", "."):
        tokens.pop()
    tokens.append(Token("END", "", len(text) - 1))
    line.tokens = tokens
    if deferred_cleanup:
        line._deferred_cleanup = True
    return line


def lower_lines(lines):
    """Expand lexical cleanup directives on already parsed lines."""
    first = next((i for i, line in enumerate(lines) if _is_defer(line)), None)
    if first is None:
        return lines

    directive = lines[first]
    _check_cleanup(directive)
    prefix = lines[:first]
    rest = lower_lines(lines[first + 1:])
    if not rest:
        return prefix + directive.children

    return prefix + _wrapped(directive, rest)


def _wrapped(directive, rest):
    """The "Try:" and "Either way:" lines a directive stands for: the same two each time a loop's block is compiled
    again, so what is recorded against a line is recorded once."""
    made = getattr(directive, "_lowered", None)
    if made is None or list(map(id, made[0].children)) != list(map(id, rest)):
        tried = _generated("Try:", directive, rest)
        either = _generated("Either way:", directive, directive.children, deferred_cleanup=True)
        tried.after = either
        made = directive._lowered = (tried, either)
    return list(made)
