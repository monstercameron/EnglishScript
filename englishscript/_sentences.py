"""Build a sentence from another sentence's words, keeping the line as it was written.

A form that stands for other sentences hands the parser their words. Its own
words keep their places, so a message shows what the author wrote.
"""

from dataclasses import replace
from fractions import Fraction

from .lexer import Line, Token, tokenize


def quoted(text):
    return text.replace('"', '""').replace("{", "{{").replace("}", "}}")


class Text:
    """A new quoted text whose value is exactly `value`."""

    def __init__(self, value):
        self.value = value


def _made(part, col):
    if isinstance(part, Text):
        raw = f'"{quoted(part.value)}"'
        found = []
        tokenize(raw, Line(0, raw, 0), 0, len(raw), found)
        return replace(found[0], col=col, span_end=col)
    if isinstance(part, int):
        return Token("NUMBER", str(part), col, Fraction(part), col)
    return Token("WORD" if part[0].isalpha() else "PUNCT", part, col, span_end=col)


def sentence(trigger, parts, terminator=".", children=()):
    """A line like `trigger` whose words are `parts`: each a word or mark, a whole
    number, a Text, or a list of the trigger's own tokens."""
    tokens = []
    col = trigger.tokens[0].col
    for index, part in enumerate(parts):
        if isinstance(part, list):
            tokens.extend(part)
            if part:
                col = part[-1].end
            continue
        following = next((later for later in parts[index + 1:] if isinstance(later, list) and later), None)
        tokens.append(_made(part, max(col, following[0].col) if following else col))
    end = trigger.tokens[-1]
    tokens.append(Token("END", "", end.col, span_end=end.col))
    return replace(trigger, tokens=tokens, terminator=terminator, children=list(children), after=None)
