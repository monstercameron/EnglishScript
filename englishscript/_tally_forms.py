"""Tallies: maps from a choice or text to a number, read and changed as counts.

A missing count reads as zero, and a count that is written stays a
nonnegative whole number.
"""

from dataclasses import replace

from .lexer import EnglishError
from ._sentences import Text, sentence


_NEGATIVE = "Tally values must be nonnegative whole numbers."
_ORDINALS = ("second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth")


def singular(item):
    """The spelling of a plural name as a map key."""
    lower = item.lower()
    if lower.endswith("ies") and len(item) > 3:
        return item[:-3] + "y"
    if lower.endswith(("ses", "xes", "zes", "ches", "shes")):
        return item[:-2]
    if lower.endswith("s") and not lower.endswith("ss"):
        return item[:-1]
    return item


def _key(tokens):
    last = tokens[-1]
    if last.kind != "WORD" or singular(last.text) == last.text:
        return tokens
    return [*tokens[:-1], replace(last, text=singular(last.text), span_end=last.end)]


def _find(tokens, start, *words):
    """Where `words` stand next, outside brackets and at or after `start`, or None."""
    depth = 0
    for index in range(start, len(tokens)):
        token = tokens[index]
        if token.is_punct("("):
            depth += 1
        elif token.is_punct(")"):
            depth -= 1
            if depth < 0:
                return None
        elif depth == 0 and all(t.is_word(w) for t, w in zip(tokens[index:index + len(words)], words)) \
                and index + len(words) <= len(tokens):
            return index
    return None


def with_map_types(line):
    """`line` with "tally of moods" read as "map from mood to number" where a type stands."""
    tokens = list(line.tokens)
    index = 1
    changed = False
    while index < len(tokens) - 3:
        before, tally, of, item = tokens[index - 1:index + 3]
        if (tally.is_word("tally") and of.is_word("of") and item.kind == "WORD"
                and (before.is_punct("(") or before.is_word("empty", "of", "to"))):
            made = sentence(line, ["map", "from", singular(item.text), "to", "number"]).tokens[:-1]
            tokens[index:index + 3] = [replace(token, col=tally.col, span_end=item.end) for token in made]
            changed = True
        index += 1
    return replace(line, tokens=tokens) if changed else line


class Names:
    """Names for the values a change works through, unused by the program."""

    def __init__(self, program):
        self.program = program.casefold()
        self.used = set()

    def fresh(self, stem):
        for name in (stem, *(f"{stem} {ordinal}" for ordinal in _ORDINALS),
                     *(f"{stem} {'next ' * extra}total" for extra in range(1, 200))):
            if name not in self.used and name not in self.program:
                self.used.add(name)
                return name.split()
        raise EnglishError("A file changes too many tallies to name their values.")


def _fail(line, message):
    fail = sentence(line, ["Fail", "because", Text(message)])
    fail.indent += 2
    fail.fails_as = "Changing a count can fail, when it would not stay a whole number of at least 0"
    return fail


def _stored(line, name, value, entry_key, mapping):
    """Check the worked-out count `name` and store it."""
    checked = ["If", "the", *name, "is"]
    return [
        sentence(line, ["Let", "the", *name, "be", *value]),
        sentence(line, [*checked, "less", "than", 0], ":", [_fail(line, _NEGATIVE)]),
        sentence(line, [*checked, "not", "a", "whole", "number"], ":", [_fail(line, _NEGATIVE)]),
        sentence(line, ["Set", "the", "entry", "for", entry_key, "in", mapping, "to", "the", *name]),
    ]


def change(line, names):
    """The sentences a change to a count stands for, or None."""
    words = line.tokens[:-1]
    if line.terminator != "." or line.children or not words:
        return None
    verb = words[0].low
    if verb == "set" and _find(words, 1, "the", "count", "of") == 1:
        link = _find(words, 4, "in")
        to = link and _find(words, link + 2, "to")
        if not to or to + 1 >= len(words) or link == 4:
            return None
        key, mapping, value = _key(words[4:link]), words[link + 1:to], words[to + 1:]
        return _stored(line, names.fresh("pending value"), ["(", value, ")"], key, mapping)
    if verb not in ("add", "subtract"):
        return None
    joint = _find(words, 2, "to" if verb == "add" else "from", "the", "count", "of")
    link = joint and _find(words, joint + 4, "in")
    if not link or link == joint + 4 or link + 1 >= len(words):
        return None
    amount, key, mapping = words[1:joint], _key(words[joint + 4:link]), words[link + 1:]
    count = ["(", "the", "entry", "for", key, "in", mapping, "or", "else", 0, ")"]
    if verb == "add":
        return _stored(line, names.fresh("pending value"), ["(", *count, "+", "(", amount, ")", ")"], key, mapping)
    written = line.text[amount[0].col:amount[-1].end]
    item = line.text[words[joint + 4].col:words[link - 1].end]
    underflow = _fail(line, f"The count of {item} would go below 0: there are fewer than {written} to subtract.")
    name = names.fresh("remaining value")
    return [
        sentence(line, ["If", *count, "is", "less", "than", "(", amount, ")"], ":", [underflow]),
        *_stored(line, name, [*count, "-", "(", amount, ")"], key, mapping),
    ]


def _worked_out(compiler, s, start):
    """Where a reading of "the count of ..." as a property or worked-out value ends, or None."""
    mark = len(compiler.notes)
    compiler.reading_count_property = True
    try:
        s.i = start
        compiler.primary(s)
        return s.i
    except EnglishError:
        return None
    finally:
        compiler.reading_count_property = False
        s.i = start + 1
        del compiler.notes[mark:]


def _tally_entry(compiler, s, link):
    """The value "the count of <key> in <tally>" comes to, leaving `s` after it."""
    words = s.toks
    key = _key(words[s.i + 2:link])
    s.i = link + 1
    compiler.primary(s)
    end = s.i
    mapping = words[link + 1:end]
    made = sentence(s.line, ["(", "the", "entry", "for", key, "in", mapping, "or", "else", 0, ")"])
    value = compiler.primary(type(s)(made))
    s.i = end
    return value


def count(compiler, s, the):
    """"the count of <key> in <tally>", or None where the words are not a tally's."""
    if compiler.reading_count_property or not s.at_words("count", "of"):
        return None
    link = _find(s.toks, s.i + 2, "in")
    if link is None or link == s.i + 2 or any(token.is_word("is", "are") for token in s.toks[s.i + 2:link]):
        return None
    start = s.i
    own = "count" in compiler.member_names or "count" in compiler.workouts
    own_end = _worked_out(compiler, s, start - 1) if own else None
    s.i = start
    before = tuple(token.low for token in s.toks[max(start - 3, 0):start - 1])
    taken = before in (("entry", "for"), ("position", "of"))
    mark = len(compiler.notes)
    try:
        value = _tally_entry(compiler, s, link)
    except EnglishError:
        s.i = start
        del compiler.notes[mark:]
        if own:
            return None
        raise
    if own_end is not None and (own_end >= s.i or taken):
        said = s.line.text[the.col:s.toks[s.i - 1].end]
        key = s.line.text[s.toks[start + 2].col:s.toks[link - 1].end]
        mapping = s.line.text[s.toks[link + 1].col:s.toks[s.i - 1].end]
        s.fail_span(f'"{said}" has two readings: your own "count", worked out from what follows "of", '
                    f'and the count of "{key}" in the tally "{mapping}".', (the.col, s.toks[s.i - 1].end),
                    hint=f'For the tally, write "(the entry for {singular(key)} in {mapping} or else 0)". '
                         'For the other, rename the worked-out value.', teach="ambiguous_name")
    return compiler.stamp(s, value, the.col)
