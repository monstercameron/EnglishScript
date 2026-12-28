"""Whole-number amounts: "A mass amount is a whole number of grams." names a unit of its own."""

from __future__ import annotations

from dataclasses import replace
import hashlib
import re


_DECLARATION = re.compile(
    r"(?im)^[ \t]*(?:a|an)\s+([a-z][a-z ]*?\s+amount)\s+is\s+a\s+whole\s+number\s+of\s+([a-z][a-z ]*)\.[ \t]*$"
)


def declared(program):
    """{type name: unit} for every amount the program declares."""
    return {" ".join(name.lower().split()): " ".join(unit.lower().split())
            for name, unit in _DECLARATION.findall(program)}


def _former_code(name):
    """The made-up currency code an amount type went by in files saved before it went by its name."""
    value = int.from_bytes(hashlib.sha256(name.casefold().encode("utf-8")).digest()[:8], "big") % 26 ** 5
    letters = []
    for _ in range(5):
        value, digit = divmod(value, 26)
        letters.append(chr(ord("A") + digit))
    return "".join(letters)


def as_formerly_asked(value, key=None):
    """A model request as it was recorded while amount types went by codes."""
    if isinstance(value, dict):
        return {name: as_formerly_asked(item, name) for name, item in value.items()}
    if isinstance(value, list):
        return [as_formerly_asked(item) for item in value]
    if isinstance(value, str) and value.endswith(" amount") and key == "type":
        return _former_code(value)
    if isinstance(value, str) and value.endswith(" amount") and key == "description":
        return f"{_former_code(value)} amount"
    return value


def _by_first_word(phrases):
    """The phrases that begin with each word, longest first."""
    found = {}
    for words, name in sorted(phrases.items(), key=lambda phrase: len(phrase[0]), reverse=True):
        found.setdefault(words[0], []).append((words, name))
    return found


def _phrase(tokens, index, phrases):
    for words, name in phrases.get(tokens[index].low, ()):
        following = tokens[index:index + len(words)]
        if len(following) == len(words) and all(token.is_word(word) for token, word in zip(following, words)):
            return words, name
    return None


def one_word(tokens, amounts):
    """`tokens` with each amount's name, and its unit after a number, read as the one word naming the type."""
    names = {tuple(name.split()): name for name in amounts}
    units = {tuple(unit.split()): name for name, unit in amounts.items()}
    anywhere, counted = _by_first_word(names), _by_first_word({**names, **units})
    out, index = [], 0
    while index < len(tokens):
        after_number = out and out[-1].kind == "NUMBER"
        found = _phrase(tokens, index, counted if after_number else anywhere)
        if found is None:
            out.append(tokens[index])
            index += 1
            continue
        words, name = found
        out.append(replace(tokens[index], text=name, span_end=tokens[index + len(words) - 1].end))
        index += len(words)
    return out


def joined(line, amounts):
    """`line` with its amounts read as single words; a declaration is left for the parser."""
    if _DECLARATION.match(line.text.strip()):
        return line
    tokens = one_word(line.tokens, amounts)
    return replace(line, tokens=tokens) if len(tokens) != len(line.tokens) or tokens != line.tokens else line
