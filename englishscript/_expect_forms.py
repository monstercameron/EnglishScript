"""Lower Expect, Require and unique-result checks to ordinary assertions and guards.

Each rewrite works on the sentence's tokens, so quoted words are never changed,
and a verb the program declares keeps its own sentences.
"""

import re

from .lexer import EnglishError, Line, tokenize


_STRING = re.compile(r'("(?:[^"]|"")*")')
_FILL = re.compile(r"\{\{|\}\}|\{([^{}]*)\}")
_VERB = re.compile(r"(?mi)^[ \t]*To (?!work out\b)([a-z]+)")
_FLIPS = (("not ", ""), ("at least ", "less than "), ("at most ", "more than "),
          ("less than ", "at least "), ("more than ", "at most "))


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


def quoted(text):
    return text.replace('"', '""').replace("{", "{{").replace("}", "}}")


def _depths(tokens):
    depth = 0
    for index, token in enumerate(tokens):
        if token.is_punct(")"):
            depth -= 1
        yield index, token, depth
        if token.is_punct("("):
            depth += 1


def _split(sentence):
    """(word, subject, relation, negative, rest, compound) of an Expect or Require sentence."""
    tokens = tokens_of(sentence)
    if not tokens or len(tokens) < 4 or not tokens[0].is_word("expect", "require") or not tokens[-1].is_punct("."):
        return None
    links = [index for index, token, depth in _depths(tokens)
             if depth == 0 and index >= 2 and token.is_word("to") and index + 2 < len(tokens)]
    if not links:
        return None
    link = next((i for i in links if tokens[i + 1].is_word("be", "have", "exist", "contain")), links[0])
    negative = tokens[link - 1].is_word("not")
    end = link - 1 if negative else link
    if end < 2:
        return None
    subject = sentence[tokens[1].col:tokens[end].col].rstrip()
    head = tokens[link + 1]
    tail = tokens[link + 2:-1]
    after = sentence[head.end:tokens[-1].col].strip()
    if head.is_word("be") and tail:
        relation, rest = "is", after
    elif head.is_word("have") and tail:
        relation, rest = "has", after
    elif head.is_word("exist") and not tail:
        relation, rest, negative = "is", "nothing", not negative
    elif head.is_word("contain") and tail:
        relation, rest = "contains", after
    else:
        relation, rest = None, sentence[head.col:tokens[-1].col].strip()
    compound = any(token.is_word("and", "or") for _, token, depth in _depths(tail) if depth == 0)
    return tokens[0].low, subject, relation, negative, rest, compound


def _join(subject, relation, negative, rest):
    if relation == "contains":
        check = f"{subject} contains {rest}"
        return f"not ({check})" if negative else check
    if relation is None:
        return f"{subject} {'not ' if negative else ''}{rest}"
    return f"{subject} {relation} {'not ' if negative else ''}{rest}"


def _negate(subject, relation, negative, rest, compound):
    if compound or relation not in ("is", "has"):
        return f"not ({_join(subject, relation, negative, rest)})"
    if negative:
        return f"{subject} {relation} {rest}"
    for start, other in _FLIPS if relation == "is" else _FLIPS[:1]:
        if rest.casefold().startswith(start):
            return f"{subject} {relation} {other}{rest[len(start):]}"
    return f"{subject} {relation} not {rest}"


def assertion(sentence):
    """The condition an Expect sentence checks, or None."""
    parts = _split(sentence)
    if parts is None or parts[0] != "expect":
        return None
    _, subject, relation, negative, rest, _ = parts
    return _join(subject, relation, negative, rest), subject


def check_lines(sentence, verbs=frozenset()):
    """The sentences one Expect or Require sentence stands for, or None to leave it as written."""
    parts = _split(sentence)
    if parts is None or parts[0] in verbs:
        return None
    word, subject, relation, negative, rest, compound = parts
    check = _join(subject, relation, negative, rest)
    if word == "expect":
        return [f"For example, {check}."]
    return [f"If {_negate(subject, relation, negative, rest, compound)}:",
            f'  Fail because "{quoted(f"Requirement failed: {check}.")}".']


def unique(sentence):
    """(the sentence with "the only one of the ..., if any" read as item 1, the lists to check)."""
    found = []

    def rewrite(text):
        tokens = tokens_of(text)
        if tokens is None:
            return text
        for index, token in enumerate(tokens):
            if token.kind == "STRING":
                changed = _FILL.sub(
                    lambda fill: fill[0] if fill[1] is None else "{" + rewrite(fill[1]) + "}", token.text)
                if changed != token.text:
                    return rewrite(text[:token.col] + changed + text[token.end:])
                continue
            words = tokens[index:index + 5]
            if len(words) < 5 or not all(t.is_word(w) for t, w in zip(words, ("the", "only", "one", "of", "the"))):
                continue
            for end, mark, depth in _depths(tokens[index + 5:]):
                end += index + 5
                if depth < 0:
                    break
                if (depth == 0 and mark.is_punct(",") and end + 2 < len(tokens)
                        and tokens[end + 1].is_word("if") and tokens[end + 2].is_word("any")):
                    items = text[tokens[index + 5].col:mark.col].strip()
                    found.append(items)
                    return rewrite(text[:token.col] + f"item 1 of {items}" + text[tokens[end + 2].end:])
        return text

    return rewrite(sentence), found


def unique_guard(items):
    return [f"If the number of items in {items} is more than 1:",
            f'  Fail because "{quoted(f"Expected at most one result, but {items} has more than one.")}".']


def lower(source: str, verbs=None) -> str:
    """Lower stand-alone checks and optional unique-result expressions.

    Logical lines and their indentation are preserved. A unique-result query
    returns nothing for an empty list and fails with a useful diagnostic if
    the list contains multiple values.
    """
    verbs = declared_verbs(source) if verbs is None else verbs
    output = []
    for line in source.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line
        indent = body[:len(body) - len(body.lstrip(" \t"))]
        sentence = body[len(indent):].rstrip()
        rewritten, lists = unique(sentence) if "only one" in sentence else (sentence, [])
        for items in lists:
            output.extend(indent + guard + ending for guard in unique_guard(items))
        checks = check_lines(rewritten, verbs)
        if checks is not None:
            output.append("\n".join(indent + check for check in checks) + ending)
        elif lists:
            output.append(indent + rewritten + ending)
        else:
            output.append(line)
    return "".join(output)
