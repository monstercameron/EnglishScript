"""A sentence that gives something can name it with "let x be the ...", as a verb call does."""

from __future__ import annotations

import re

_JOINED = tuple(
    (re.compile(rf"(?P<sentence>\s*{opening}.+?) and let (?:the )?(?P<name>.+?) be the (?:{what}|result)"
                r"(?P<period>\.?)", re.I))
    for opening, what in (("Take the first of ", "item"), ("List what arrived since ", "list")))


def with_as(text):
    """"Take the first of q and let x be the item." as "Take the first of q as x."."""
    for pattern in _JOINED:
        found = pattern.fullmatch(text)
        if found:
            return f"{found['sentence']} as {found['name']}{found['period']}"
    return text


_IN_AN_AGREEMENT = re.compile(r"Let (?:the )?(?P<name>.+?) be the (?P<what>result|conflicts)(?P<rest>(?: for .+?)?\.)",
                              re.I)


def as_call(text):
    """"Let x be the result for y." of an agreement as "Call the result x for y."."""
    found = _IN_AN_AGREEMENT.fullmatch(text)
    return f"Call the {found['what']} {found['name']}{found['rest']}" if found else text


def names(words, what):
    """Is this "Let x be the <what>." or "Let x be the result.", inside a block that gives one?"""
    return words[:1] == ["let"] and words[-3:] in (["be", "the", what], ["be", "the", "result"])
