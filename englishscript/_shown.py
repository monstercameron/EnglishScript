"""What a tool may show of a program that has private information.

A tool shows only what private data cannot decide: public state, what is sent, and the sentences that did those.
Anything else is named "(private)" or left out whole, so that neither a count nor an order can tell it."""

import re

PRIVATE = "(private)"

_WORDS = re.compile(r"\b(?:private|confidential|secret|forgettable|sensitive|omitted)\b", re.I)


def holds_private(compiler):
    units = [compiler.main, *compiler.chapters.values()]
    return (any(_WORDS.search(getattr(unit, "source", None) or "") for unit in units)
            or any(kind.private_fields for kind in compiler.kinds.values())
            or any(binding.protected for binding in compiler.globals.names.values()))


def message(compiler, error):
    """An error's words can quote a value, and which error it is can follow from one."""
    return PRIVATE if holds_private(compiler) else error.message
