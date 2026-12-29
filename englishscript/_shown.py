"""What a tool may show of a program that has private information.

A tool shows only what private data cannot decide: public state, what is sent, and the sentences that did those.
Anything else is named "(private)" or left out whole, so that neither a count nor an order can tell it."""

import functools
import hashlib
import hmac
import inspect
import re
import secrets
from dataclasses import replace

from . import _private_flow as private_flow
from ._reasons import ByType
from .lexer import EnglishError

PRIVATE = "(private)"

_WORDS = re.compile(r"\b(?:private|confidential|secret|forgettable|sensitive|omitted)\b", re.I)
_QUOTED = re.compile(r'"[^"\n]*"')
_VALUES = re.compile(r'"([^\n]*?)"(?![\w])|(?<!line )(?<!section )(?<![\w.,])-?[$£€]?\d[\d,.]*(?<![,.])')


def names_private(source):
    """Whether the program's own words speak of private information."""
    return bool(_WORDS.search(_QUOTED.sub("", source or "")))


_own_key = secrets.token_bytes(32)


def digest(payload, private):
    """What names one version of a source. A plain hash of a source with private values in it would let anyone
    test guesses of them, so it is keyed with the local secret that also signs kept proofs."""
    if not private:
        return hashlib.sha256(payload).hexdigest()
    from ._proof_cache import _secret
    try:
        key = _secret()
    except OSError:
        key = _own_key
    return hmac.new(key, payload, hashlib.sha256).hexdigest()


def holds_private(compiler):
    units = [compiler.main, *compiler.chapters.values()]
    return (any(names_private(getattr(unit, "source", None)) for unit in units)
            or any(kind.private_fields for kind in compiler.kinds.values())
            or bool(private_variables(compiler)))


def private_variables(compiler):
    """The variables that hold something private. A snapshot or a patch is a picture of the world, so when such
    pictures are all there is, they are private only if something in the world is."""
    from ._snapshot_syntax import PATCH, SNAPSHOT
    bound = [binding for binding in compiler.globals.names.values() if binding.protected]
    pictures_only = all(binding.type in (SNAPSHOT, PATCH) and isinstance(binding.protected_from, ByType)
                        for binding in bound)
    return [] if pictures_only and not world_can_hide(compiler) else bound


def world_can_hide(compiler):
    """Whether the world has a kind of thing or a choice with anything private in it, or a page that may.
    It is settled before the proofs, whose keys hold it."""
    if compiler.world_hides is not None:
        return compiler.world_hides
    return (any(compiler.type_contains_protected(name) for name in (*compiler.kinds, *compiler.choice_sets)
                if not name.startswith("\0"))
            or getattr(getattr(compiler, "page_privacy", None), "potentially_sensitive", False))


def carried_note(compiler, file):
    """What to say when a built file that others can read holds what the program calls private."""
    from ._locations import _kind_residence
    from .compiler import article, join_words
    things, homes = [], set()
    for name, kind in compiler.kinds.items():
        above = {field for each in compiler.ancestors(name) if each != name and each in compiler.kinds
                 for field in compiler.kinds[each].private_fields}
        for field in sorted(set(kind.private_fields) - above):
            things.append(f"{article(name)}'s {field}")
            homes.add(_kind_residence(compiler, name)[0])
    things += [binding.name for binding in compiler.globals.names.values()
               if not binding.name.startswith("\0") and compiler.is_value_protected(binding)]
    if not things:
        return ()
    away = sorted(homes - {None, "customer device"})
    advice = (f"The program says where it lives: build with --build-places, and what lives on "
              f"{join_words([f'the {place}' for place in away])} stays there." if away else
              'To keep it on a computer of yours, say that it lives there, as in "A clerk lives on the server.", '
              "and build with --build-places.")
    return (f"{file} holds what is private, and anyone who has the file can read it: {join_words(things)}. {advice}",)


def names_private_value(compiler, label):
    """Whether what a label names, such as "Ada's pin" or "the secret code", is private."""
    names = {field for kind in compiler.kinds.values() for field in kind.private_fields}
    names |= {binding.name for binding in private_variables(compiler)}
    return any(re.search(rf"(?<![\w-]){re.escape(name)}s?(?![\w-])", str(label), re.I) for name in names)


def value_of(compiler, label, shown):
    """How a tool shows the value a label has."""
    if getattr(compiler, "show_private", False) or not names_private_value(compiler, label):
        return shown
    return PRIVATE


def quiet(compiler, error):
    """The error, without the values it took from the run of a program with private information. The names
    the program gives its verbs, kinds and properties stay, as do its sentences and line numbers."""
    if getattr(compiler, "show_private", False) or getattr(error, "as_written", False) or not holds_private(compiler):
        return error
    message = words_without_values(compiler, error.message)
    if message != error.message:
        error.message, error.hint = message, None
    return error


def program_words(compiler):
    """The program's own sentences and, apart from what it quotes, its own names. A message may repeat these."""
    units = [compiler.main, *compiler.chapters.values()]
    lines = [line.strip() for unit in units for line in (getattr(unit, "source", None) or "").splitlines()]
    sentences = {*lines, *(rule.text for kind in compiler.kinds.values() for rule in (*kind.rules, *kind.history_rules))}
    names = "\n".join(_QUOTED.sub("", line) for line in lines if not line.startswith("#")).casefold()
    return sentences, names


def words_without_values(compiler, message):
    sentences, names = program_words(compiler)

    def said(found):
        if found[1] is None:
            return PRIVATE
        quoted = found[1]
        written = quoted in sentences or quoted.rstrip(".") + "." in sentences or (
            not any(map(str.isdigit, quoted)) and re.search(rf"(?<![\w-]){re.escape(quoted.casefold())}(?![\w-])", names))
        return found[0] if written else f'"{PRIVATE}"'
    return _VALUES.sub(said, message)


def quieted(run):
    """A run of a program says its own problems the way a tool would."""
    if inspect.iscoroutinefunction(run):
        @functools.wraps(run)
        async def running(program, *args, **options):
            try:
                return await run(program, *args, **options)
            except EnglishError as error:
                quiet(program.compiler, error)
                raise
    else:
        @functools.wraps(run)
        def running(program, *args, **options):
            try:
                return run(program, *args, **options)
            except EnglishError as error:
                quiet(program.compiler, error)
                raise
    return running


def may_tell_whether_it_stopped(compiler):
    """Whether "stopped" or "finished" may be written in something meant to be shared."""
    return getattr(compiler, "show_private", False) or not private_flow.can_stop(compiler)


def untold_stops(found):
    """A test report as data, with a case that stopped told only as one that did not pass."""
    found["problem"] = None
    for run in found["runs"]:
        if run["status"] == "stopped":
            run["status"], run["problem"] = "failed", None
    for row in found["summaries"]:
        row["failed"], row["stopped"] = row["failed"] + row["stopped"], 0


def public_field(compiler, kind_name, prop):
    kind = compiler.kinds.get(kind_name)
    if kind is None or prop in kind.private_fields or prop in compiler.forgettable_fields(kind.name):
        return False
    declared = kind.fields.get(prop)
    return (declared is None or compiler.names_things(declared)
            or not compiler.type_contains_protected(declared))


def _public(recording, key):
    compiler = recording.compiler
    if key[0] == "variable":
        binding = compiler.globals.names.get(key[1])
        return binding is not None and not compiler.is_value_protected(binding)
    if key[0] == "adjective":
        kind = compiler.kinds[recording.things[key[1]][1]]
        return not any(adjective.protected for _, adjective in kind.adjectives.every() if adjective.mark == key[2])
    return key[0] != "field" or public_field(compiler, recording.things[key[1]][1], key[2])


def _problem(recording):
    """What stopped the run, when private data can't have decided that it stopped."""
    if not may_tell_whether_it_stopped(recording.compiler):
        return EnglishError(PRIVATE)
    if getattr(recording.error, "as_written", False):
        return EnglishError(recording.error.message)
    return EnglishError(words_without_values(recording.compiler, recording.error.message))


def _reaction_headings(recording, wanted, changes):
    """{index: what set it off} for the heading of each reaction that has a sentence in `wanted`. The thing is
    named only if a public change of the sentence that set the reaction off names it."""
    named = {}
    for change in changes:
        if change.key[0] == "field":
            named.setdefault(change.sentence, set()).add(recording.things[change.key[1]][0])
    latest, found = {}, {}
    for each in recording.sentences:
        block = each.parent, each.reactions
        if each.cause is not None:
            latest[block] = each
        elif each.index in wanted and each.reactions and block in latest:
            heading = latest[block]
            told = any(heading.cause.startswith(f"{name} ") for name in named.get(heading.parent, ()))
            found[heading.index] = heading.cause if told else "something changed"
    return found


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
    headings = _reaction_headings(recording, wanted, changes)
    wanted |= headings.keys()
    number = {old: new for new, old in enumerate(sorted(wanted))}
    kept = [replace(sentences[old], index=new, parent=number.get(sentences[old].parent), problem=None,
                    cause=headings.get(old, sentences[old].cause),
                    said=sentences[old].said[:1] if old in unconditional else [])
            for old, new in number.items()]
    boundary = recording.boundary
    told = may_tell_whether_it_stopped(recording.compiler)

    def renumbered(change):
        labels = tuple(replace(label, sentence=number.get(label.sentence)) for label in change.labels
                       if told or label.kind != "attempt")
        return replace(change, sentence=number.get(change.sentence), labels=labels)
    return replace(
        recording, sentences=kept,
        changes=[renumbered(change) for change in changes],
        flips=[renumbered(flip) for flip in recording.flips if _public(recording, flip.key)],
        failures={},
        blocks=[replace(block, sentence=number.get(block.sentence)) for block in recording.blocks],
        boundary=None if boundary is None else replace(boundary, sentence=number.get(boundary.sentence)),
        error=None if recording.error is None else _problem(recording))
