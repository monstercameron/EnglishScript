"""Offers the exact sentence that could be checked for one that a change file says loosely.

Every offer is built from the program's own names and has already been read by the compiler. It is only
ever shown: the author decides whether it says what was meant.
"""
from __future__ import annotations

import re

from .compiler import base

SAME = "Keep everything else the same."
AMOUNT = r"(\$?\d[\d,]*(?:\.\d+)?%?)"
NOT_LESS = re.compile(r"\b(?:never|not|no one|nobody)\b.*\b(?:less|lower|worse)\b|\bat least (?:what|as much)\b")
NOT_MORE = re.compile(r"\b(?:never|not|no one|nobody)\b.*\b(?:more|higher)\b(?! than (?:before|now|today|they))")
NOT_RISE = re.compile(r"\b(?:never|not|no one|nobody)\b.*\b(?:more|higher)\b than (?:before|now|today|they)")
ALIKE = re.compile(r"\b(?:unchanged|the same|as before|previous)\b")
RISE = re.compile(rf"\b(?:additional|extra|increase|raise|add|more)\b.*?{AMOUNT}|{AMOUNT}\s+(?:more|extra|higher)\b")
FALL = re.compile(rf"\b(?:decrease|reduce|lower|cut|less)\b.*?{AMOUNT}|{AMOUNT}\s+(?:less|lower|off)\b")
BOUND = re.compile(r"\b(?P<how>at least|at most|more than|less than|under|over)\s+(?P<count>\d[\d,]*(?:\.\d+)?)(?!\S*%)\b")
WORDS_FOR_BOUND = {"under": "less than", "over": "more than"}


def suggest(compiler, item, text, readable):
    """The sentences, each accepted by `readable`, that this one may have meant."""
    low = " ".join(text.lower().split()).rstrip(".:")
    said = _results(compiler, item, BOUND.sub("so many", low))
    if not said:
        return []
    who = _who(compiler, item, low)
    if who is None:
        return []
    offers = []
    for result in said:
        offer = SAME if result == SAME else (f"If {who}, {result}." if who else f"{result[0].upper()}{result[1:]}.")
        if offer not in offers and (offer == SAME or readable(offer)):
            offers.append(offer)
    return offers[:3]


def _results(compiler, item, low):
    if NOT_LESS.search(low):
        return ["the answer is at least the old answer"]
    if NOT_RISE.search(low):
        return ["the answer is at most the old answer"]
    if NOT_MORE.search(low):
        tail = low.rsplit("more than", 1)[-1] if "more than" in low else ""
        named = [name for name in _amounts(compiler, item) if name in tail]
        return [f"the answer is at most {name}" for name in named]
    for pattern, sign in ((RISE, "+"), (FALL, "-")):
        found = pattern.search(low)
        if found:
            amount = next(group for group in found.groups() if group).rstrip(".")
            if not amount.endswith("%"):
                return [f"the answer is the old answer {sign} {amount}"]
            sources = _amounts(compiler, item)
            named = [name for name in sources if name in low]
            return [f"the answer is the old answer {sign} {amount} of {name}" for name in (named or [*sources, "the old answer"])]
    return [SAME] if ALIKE.search(low) else []


def _amounts(compiler, item):
    answer = getattr(item, "type", None) or getattr(item, "return_type", None)
    return [f"the {param.name}" for param in item.params if answer and base(param.type) == base(answer)]


def _who(compiler, item, low):
    """The case a sentence speaks of as a condition, "" for every case, None when it can't be told."""
    found = BOUND.search(low)
    if not found:
        return ""
    known = [(param.name, name) for param in item.params if base(param.type) in compiler.kinds
             for name, type_ in compiler.kinds[base(param.type)].fields.items() if base(type_) in ("number", "count")]
    near = [(role, name) for role, name in known
            if any(_alike(word, part) for word in re.findall(r"[a-z]+", low) for part in name.split())]
    chosen = near or known
    if len(chosen) != 1:
        return None
    role, name = chosen[0]
    return f"the {role}'s {name} is {WORDS_FOR_BOUND.get(found['how'], found['how'])} {found['count']}"


def _alike(word, name):
    stem = min(len(word.rstrip("s")), len(name), 6)
    return stem >= 4 and word[:stem] == name[:stem]
