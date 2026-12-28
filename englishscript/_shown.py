"""What a tool may show of a program that has private information.

A tool shows only what private data cannot decide: public state, what is sent, and the sentences that did those.
Anything else is named "(private)" or left out whole, so that neither a count nor an order can tell it."""

import re
from dataclasses import replace

from . import _private_flow as private_flow
from .lexer import EnglishError

PRIVATE = "(private)"

_WORDS = re.compile(r"\b(?:private|confidential|secret|forgettable|sensitive|omitted)\b", re.I)
_QUOTED = re.compile(r'"[^"\n]*"')
_VALUES = re.compile(r'"([^\n]*?)"(?![\w])|-?[$£€]?\d[\d,.]*(?<![,.])')


def names_private(source):
    """Whether the program's own words speak of private information."""
    return bool(_WORDS.search(_QUOTED.sub("", source or "")))


def holds_private(compiler):
    units = [compiler.main, *compiler.chapters.values()]
    return (any(names_private(getattr(unit, "source", None)) for unit in units)
            or any(kind.private_fields for kind in compiler.kinds.values())
            or any(binding.protected for binding in compiler.globals.names.values()))


def message(compiler, error):
    """An error's words can quote a value, and which error it is can follow from one."""
    return PRIVATE if holds_private(compiler) else error.message


def quiet(compiler, error):
    """The error, without any number or quoted text it took from the run of a program with private information.
    A quoted sentence of the program, such as a rule, stays."""
    if not holds_private(compiler):
        return error
    units = [compiler.main, *compiler.chapters.values()]
    written = {line.strip() for unit in units for line in (getattr(unit, "source", None) or "").splitlines()}

    def said(found):
        if found[1] is None:
            return "..."
        return found[0] if found[1] in written else '"..."'
    message = _VALUES.sub(said, error.message)
    if message != error.message:
        error.message, error.hint = message, None
    return error


def public_field(compiler, kind_name, prop):
    kind = compiler.kinds.get(kind_name)
    if kind is None or prop in kind.private_fields or prop in compiler.forgettable_fields(kind.name):
        return False
    declared = kind.fields.get(prop)
    return (declared is not None and compiler.names_things(declared)
            or private_flow.is_public(compiler, ("field", kind_name, prop)))


def _public(recording, key):
    compiler = recording.compiler
    if key[0] == "variable":
        binding = compiler.globals.names.get(key[1])
        return binding is not None and not compiler.is_value_protected(binding)
    return key[0] != "field" or public_field(compiler, recording.things[key[1]][1], key[2])


def public_run(recording):
    """The recording with only what every run makes, whatever the private data says."""
    sentences = recording.sentences
    unconditional = {each.index for each in sentences if each.parent is None and not each.level and not each.reactions}
    changes, introduced = [], set()
    for change in recording.changes:
        if _public(recording, change.key):
            changes.append(change)
        elif change.key[0] == "variable" and change.sentence in unconditional and change.key not in introduced:
            introduced.add(change.key)
            changes.append(replace(change, after=PRIVATE))
    wanted = unconditional | {change.sentence for change in changes if change.sentence is not None} \
        | {each.index for each in sentences if each.answers}
    for index in tuple(wanted):
        while sentences[index].parent is not None and sentences[index].parent not in wanted:
            index = sentences[index].parent
            wanted.add(index)
    number = {old: new for new, old in enumerate(sorted(wanted))}
    kept = [replace(sentences[old], index=new, parent=number.get(sentences[old].parent), problem=None,
                    said=sentences[old].said[:1] if old in unconditional else [])
            for old, new in number.items()]
    boundary = recording.boundary
    return replace(
        recording, sentences=kept,
        changes=[replace(change, sentence=number.get(change.sentence)) for change in changes],
        blocks=[replace(block, sentence=number.get(block.sentence)) for block in recording.blocks],
        boundary=None if boundary is None else replace(boundary, sentence=number.get(boundary.sentence)),
        error=None if recording.error is None else EnglishError(PRIVATE))
