"""Read Expect, Require and unique-result checks from a sentence's own words.

Quoted words are single tokens, so they are never changed, and a verb the
program declares keeps its own sentences.
"""

import re
from dataclasses import replace

from .lexer import EnglishError, Line, Token, tokenize
from ._sentences import Text, sentence


_STRING = re.compile(r'("(?:[^"]|"")*")')
_FILL = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
_VERB = re.compile(r"(?mi)^[ \t]*To (?!work out\b)([a-z]+)")
_ONLY = ("the", "only", "one", "of", "the")
_FLIPS = {("at", "least"): ("less", "than"), ("at", "most"): ("more", "than"),
          ("less", "than"): ("at", "least"), ("more", "than"): ("at", "most")}


def map_code(text, transform):
    """Apply `transform` outside quoted words and inside their {fill-ins} only."""
    parts = _STRING.split(text)
    for index, part in enumerate(parts):
        if index % 2:
            parts[index] = _FILL.sub(
                lambda found: found[0] if found[1] is None else "{" + transform(found[1]) + "}", part)
        else:
            parts[index] = transform(part)
    return "".join(parts)


def declared_verbs(source):
    return frozenset(word.casefold() for word in _VERB.findall(source))


def tokens_of(text):
    found = []
    try:
        tokenize(text, Line(0, text, 0), 0, len(text), found)
    except EnglishError:
        return None
    return found


def _depths(tokens):
    depth = 0
    for index, token in enumerate(tokens):
        if token.is_punct(")"):
            depth -= 1
        yield index, token, depth
        if token.is_punct("("):
            depth += 1


def _shape(tokens):
    """(subject, relation, negative, rest, compound) of the words of "Expect X to Y" or "Require X to Y"."""
    if len(tokens) < 3 or not tokens[0].is_word("expect", "require"):
        return None
    links = [index for index, token, depth in _depths(tokens)
             if depth == 0 and index >= 2 and token.is_word("to") and index + 1 < len(tokens)]
    if (not any(tokens[i + 1].is_word("be", "have", "exist", "contain") for i in links)
            and any(depth == 0 and index >= 2 and token.is_word("is", "are", "has", "contains")
                    for index, token, depth in _depths(tokens))):
        return tokens[1:], None, False, [], True
    if not links:
        return None
    link = next((i for i in links if tokens[i + 1].is_word("be", "have", "exist", "contain")), links[0])
    negative = tokens[link - 1].is_word("not")
    end = link - 1 if negative else link
    if end < 2:
        return None
    subject, head, tail = tokens[1:end], tokens[link + 1], tokens[link + 2:]
    if head.is_word("be") and tail:
        relation, rest = "is", tail
    elif head.is_word("have") and tail:
        relation, rest = "has", tail
    elif head.is_word("exist") and not tail:
        relation, rest, negative = "is", ["nothing"], not negative
    elif head.is_word("contain") and tail:
        relation, rest = "contains", tail
    else:
        relation, rest = None, tokens[link + 1:]
    compound = any(token.is_word("and", "or") for _, token, depth in _depths(tail) if depth == 0)
    return subject, relation, negative, rest, compound


def is_check(tokens):
    return _shape(tokens[:-1]) is not None


def _rest(rest):
    return [rest] if rest and not isinstance(rest[0], str) else list(rest)


def _check(subject, relation, negative, rest):
    if relation == "contains":
        parts = [subject, "contains", rest]
        return ["not", "(", *parts, ")"] if negative else parts
    words = [] if relation is None else [relation]
    return [subject, *words, *(["not"] if negative else []), *_rest(rest)]


def _negation(subject, relation, negative, rest, compound):
    if compound or relation not in ("is", "has"):
        return ["not", "(", *_check(subject, relation, negative, rest), ")"]
    if negative:
        return [subject, relation, *_rest(rest)]
    if not isinstance(rest[0], str):
        if rest[0].is_word("not"):
            return [subject, relation, rest[1:]]
        opening = tuple(token.low for token in rest[:2])
        if relation == "is" and opening in _FLIPS:
            return [subject, relation, *_FLIPS[opening], rest[2:]]
    return [subject, relation, "not", *_rest(rest)]


def _written(text, parts):
    """The words of `parts` as they stand in `text`."""
    pieces = []
    for part in parts:
        if isinstance(part, str):
            pieces.append(part)
        elif part:
            pieces.append(text[part[0].col:part[-1].end])
    return " ".join(pieces).replace("( ", "(").replace(" )", ")")


def assertion(text):
    """(condition, subject) of an Expect sentence, or None."""
    tokens = tokens_of(text)
    if not tokens or not tokens[0].is_word("expect") or not tokens[-1].is_punct("."):
        return None
    shape = _shape(tokens[:-1])
    if shape is None:
        return None
    return _written(text, _check(*shape[:4])), _written(text, [shape[0]])


def check_lines(line):
    """The sentences one Expect or Require line stands for, or None."""
    words = line.tokens[:-1]
    shape = _shape(words)
    if shape is None:
        return None
    if words[0].is_word("expect"):
        return [sentence(line, ["For", "example", ",", *_check(*shape[:4])])]
    reason = f"Requirement failed: {_written(line.text, _check(*shape[:4]))}."
    fail = sentence(line, ["Fail", "because", Text(reason)])
    fail.indent += 2
    return [sentence(line, ["If", *_negation(*shape)], ":", [fail])]


def statement(compiler, s):
    """An Expect or Require sentence that no verb of the program starts, or None."""
    line = s.line
    from . import _expected
    if _expected.expects_failure(line):
        return _expected.alone(compiler, s)
    _expected.unfinished(compiler, s)
    if line.terminator != "." or line.children:
        return None
    made = check_lines(line)
    if made is None:
        return None
    if s.peek().is_word("expect"):
        return compiler.example(type(s)(made[0]))
    step = compiler.sentence(made, 0)[1]
    compiler.line = line
    return step


def unfinished(s):
    """Refuse an Expect or Require sentence that doesn't say what should be so."""
    word = s.toks[0].text
    s.fail(f'"{word}" needs "to" after what it is about, as in "to be", "to have" or "to contain".', s.toks[-1],
           hint=f'For example: "{word} the total to be 5."', teach="sentence_form")


def _unique_at(tokens):
    for index in range(len(tokens) - len(_ONLY)):
        if not all(token.is_word(word) for token, word in zip(tokens[index:], _ONLY)):
            continue
        for end, mark, depth in _depths(tokens[index + len(_ONLY):]):
            end += index + len(_ONLY)
            if depth < 0:
                break
            if (depth == 0 and mark.is_punct(",") and end + 2 < len(tokens)
                    and tokens[end + 1].is_word("if") and tokens[end + 2].is_word("any")):
                return index, index + len(_ONLY), end
    return None


def _unique_in_text(text, found):
    tokens = tokens_of(text)
    at = tokens and _unique_at(tokens)
    if not at:
        return text
    start, items, comma = at
    wanted = text[tokens[items].col:tokens[comma].col].strip()
    found.append(wanted)
    return _unique_in_text(
        f"{text[:tokens[start].col]}item 1 of {wanted}{text[tokens[comma + 2].end:]}", found)


def _placed(text, wanted):
    at = max(text.find(wanted), 0)
    return [replace(token, col=token.col + at, span_end=token.end + at) for token in tokens_of(wanted)]


def _filled_in(line, found):
    """`line` with "the only one" read as item 1 inside fill-ins, which the parser reads from the text."""
    text = line.text
    for token in reversed(line.tokens):
        if token.kind != "STRING":
            continue
        changed = _FILL.sub(
            lambda fill: fill[0] if fill[1] is None else "{" + _unique_in_text(fill[1], found) + "}", token.text)
        text = text[:token.col] + changed + text[token.end:]
    if not found:
        return line
    tokens = tokens_of(text)
    if tokens[-1].is_punct(".", ":"):
        tokens.pop()
    end = len(text) - 1
    return replace(line, text=text, tokens=[*tokens, Token("END", "", end, span_end=end)], segments=[])


def unique(line):
    """The sentences a line holding "the only one of the ..., if any" stands for, or None."""
    filled = []
    line = _filled_in(line, filled)
    words = list(line.tokens[:-1])
    found = [_placed(line.text, wanted) for wanted in filled]
    while at := _unique_at(words):
        start, items, comma = at
        wanted = words[items:comma]
        found.append(wanted)
        words[start:comma + 3] = [
            *sentence(line, ["item", 1, "of"]).tokens[:-1], *wanted]
    if not found:
        return None
    guards = []
    for items in found:
        named = line.text[items[0].col:items[-1].end]
        fail = sentence(line, ["Fail", "because", Text(f"Expected at most one result, but {named} has more than one.")])
        fail.indent += 2
        guards.append(sentence(line, ["If", "the", "number", "of", "items", "in", items, "is", "more", "than", 1],
                               ":", [fail]))
    rewritten = sentence(line, [words], line.terminator, line.children)
    return [*guards, rewritten]
