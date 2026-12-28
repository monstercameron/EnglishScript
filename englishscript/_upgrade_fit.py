"""Whether a replacement chapter fits the program that is running, and the values it carries on with."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path

from .lexer import EnglishError
from .runtime import Thing


def path_key(path):
    return os.path.normcase(os.path.abspath(path))


class KeptPlaces:
    """Where every version of a chapter keeps its variables, things and adjectives, so that a new one finds them."""

    def __init__(self, chapter):
        self.main = None
        self.chapter_number = chapter.unit.number
        self.numbers, self.slots = {}, {}
        for revision in chapter.revisions.values():
            compiler = revision.program.compiler
            self.main = chapter.unit if revision.rev_id == 1 else compiler.main
            for used in compiler.chapters.values():
                self.numbers.setdefault(used.path, used.number)
            self._keep_all(compiler)

    def _keep_all(self, compiler):
        for binding in dict.values(compiler.globals.names):
            self._keep(binding.unit, binding.name, binding.slot)
        for view in (compiler.names, compiler.problem_kinds):
            for name, entry in view.every():
                self._keep(entry.unit, name, entry.slot)
        for kind in compiler.kinds.values():
            for name, adjective in kind.adjectives.every():
                if adjective.stored:
                    self._keep(adjective.unit, name, adjective.mark)

    def _keep(self, unit, name, slot):
        if unit is not None and slot is not None:
            self.slots.setdefault((self._number(unit), name), slot)

    def _number(self, unit):
        return self.chapter_number if unit is self.main else self.numbers.get(unit.path, unit.number)

    def slot(self, name, unit):
        number = self._number(unit)
        return self.slots.get((number, name), f"{name}\0{number}")


@dataclass
class ChapterValues:
    """What a replacement adds to the values in use: its new variables, and those that are always one value."""

    new: dict = field(default_factory=dict)
    fixed: dict = field(default_factory=dict)


def _bindings(compiler):
    return {binding.slot: binding for binding in dict.values(compiler.globals.names) if binding.unit is not None}


def _holds_thing(value):
    if isinstance(value, Thing):
        return True
    if isinstance(value, dict):
        return any(_holds_thing(part) for pair in value.items() for part in pair)
    return isinstance(value, (tuple, list, set, frozenset)) and any(map(_holds_thing, value))


def values_in_use(compiler, unit, world):
    return ChapterValues(fixed={
        slot: world.globals.vars[slot] for slot, binding in _bindings(compiler).items()
        if binding.fixed and binding.unit is unit and slot in world.globals.vars})


def chapter_values(chapter, new_compiler, new_world, line):
    old, known_things, new = {}, set(), _bindings(new_compiler)
    for revision in chapter.revisions.values():
        old |= _bindings(revision.program.compiler)
        known_things |= {entry.slot for _, entry in revision.program.compiler.names.every()}
    for name, entry in new_compiler.names.every():
        if entry.slot not in known_things:
            raise EnglishError(f'The replacement chapter makes a new thing called "{entry[0]}", and a chapter that is '
                               "replaced keeps the things it has.", line, stage="run", recoverable=True, teach="chapter",
                               hint="Make it in the program instead, or inside a verb.")
    values = ChapterValues()
    for slot, binding in new.items():
        before = old.get(slot)
        if before is not None and before.type != binding.type:
            raise EnglishError(f'The replacement chapter changes the type of the variable "{binding.name}".',
                               line, stage="run", recoverable=True, teach="fit",
                               hint="Keep the sort of value it had, or give the new variable another name.")
        kept = before is not None and not (binding.fixed and binding.unit is new_compiler.main)
        if kept or slot not in new_world.globals.vars:
            continue
        value = new_world.globals.vars[slot]
        if _holds_thing(value):
            if before is not None:
                continue
            raise EnglishError(f'The replacement chapter adds the variable "{binding.name}", which holds a thing.',
                               line, stage="run", recoverable=True, teach="chapter",
                               hint="Look the thing up inside the verb that uses it.")
        (values.fixed if binding.fixed else values.new)[slot] = value
    return values


def carry_on(world, values):
    for slot, value in values.new.items():
        world.globals.vars.setdefault(slot, value)
    world.globals.vars.update(values.fixed)


def check_running_program(world, chapter_key, data):
    """Compile the running program again with this chapter in place, so that every check its callers passed is made again."""
    from .compiler import compile_source

    compiler, live = world.revision_compiler, world.live_upgrades
    _check_waits(compiler, live.chapters[chapter_key], data)
    texts = {path: unit.source for path, unit in compiler.chapters.items() if isinstance(unit.source, str)}
    folders = {}
    for key, chapter in live.chapters.items():
        used = _chosen_revision(live, key, chapter, chapter_key, data)
        texts[chapter.unit.path] = used.source
        if used.folder:
            folders[path_key(chapter.unit.folder)] = Path(used.folder)

    def read(path):
        text = texts.get(path_key(path))
        if text is not None:
            return text
        text = compiler.read(path) if compiler.read is not None else None
        moved = folders.get(path_key(Path(path).parent))
        if text is None and not Path(path).is_file() and moved is not None and (moved / Path(path).name).is_file():
            return (moved / Path(path).name).read_text(encoding="utf-8-sig")
        return text

    try:
        compile_source(compiler.main.source, folder=compiler.main.folder, name=compiler.main.file, read=read,
                       unfinished=True, prove=False)
    except EnglishError as error:
        slot = live.chapters[chapter_key]
        raise EnglishError(_refusal(slot, data, error), error.line, stage="run", recoverable=True,
                           teach=error.key) from error


def _check_waits(compiler, chapter, data):
    """A sentence already read as one that never waits can't start waiting."""
    from .compiler import may_wait, where

    for key, before in chapter.revisions[1].procs.items():
        after, line = data.procs.get(key), compiler.passed_verbs.used_outside.get(id(before))
        if after is None or line is None or after.actual_waits is None or may_wait(before.body):
            continue
        raise EnglishError(
            f'The {chapter.unit.name} chapter can\'t be replaced while this program runs: "{after.verb}" now waits '
            f"(line {after.actual_waits[0].number} of the replacement). This sentence relied on the old version "
            f'({where(line)}): "{line.text.strip()}"', line, stage="run", recoverable=True, teach="strands")


def _chosen_revision(live, key, chapter, changing_key, data):
    if key == changing_key:
        return data
    if key in live.pending_chapters:
        return live.pending_chapters[key][1]
    return chapter.revisions[live.pending_chapter_restores.get(key, chapter.active_rev)]


def _refusal(chapter, data, error):
    from .compiler import where

    name = chapter.unit.name
    gained = list(_gained_effects(chapter.revisions[chapter.active_rev], data))
    told = [f'"{verb}" now {effect}' for verb, effect in gained if verb.casefold() in _words_near(error)]
    told = told or [f'"{verb}" now {effect}' for verb, effect in gained]
    relied = ""
    if error.line is not None:
        relied = f' This sentence relied on the old version ({where(error.line)}): "{error.line.text.strip()}"'
    because = f'{"; ".join(told)}. ' if told else ""
    return f"The {name} chapter can't be replaced while this program runs: {because}{error.message}{relied}"


def _words_near(error):
    return f"{error.message} {error.line.text if error.line is not None else ''}".casefold()


def _gained_effects(old, new):
    for key, after in new.procs.items():
        before = old.procs.get(key)
        if before is None:
            continue
        had = dict(_effects_of(before, old.program.compiler))
        for effect, words in _effects_of(after, new.program.compiler):
            if effect not in had:
                yield after.verb, words


def _effects_of(proc, compiler):
    from .compiler import EFFECT_LABELS

    def at(line):
        return f" (line {line.number} of the replacement)" if line is not None else ""

    for effect, (line, _) in proc.actual_effects.items():
        yield effect, EFFECT_LABELS.get(effect, f"uses {effect}") + at(line)
    for attribute, words in (("actual_asks_user", "asks a person"), ("actual_waits", "waits"),
                             ("actual_ends", "ends the program"),
                             ("actual_reads_external", "reads outside information")):
        found = getattr(proc, attribute)
        if found is not None:
            yield attribute, words + at(found[0])
    if compiler._proc_mutates_world(proc):
        yield "changes", "changes what the program keeps"
    for role in sorted(proc.disclosed_roles):
        yield f"shows {role}", f"shows its {role} to someone else"
