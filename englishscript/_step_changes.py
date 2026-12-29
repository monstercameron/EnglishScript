"""What a named step changed, and how to put it back."""

from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass

from ._real import RealValue
from .lexer import EnglishError

GONE = object()
LEDGERS = ("\0obligations", "\0assessments")
PAGE_ACTIONS = ("\0page:actions", "\0page:history")
QUIET_TABLES = ("made", "past", "provenance_log", "thing_parts", "component_slots", "kept_owners", "kept_order",
                "kept_lists", "beliefs")
LISTED = ("thing_parts", "kept_owners")
ORDERED = ("keepers", "reactions", "settlers")


@dataclass(frozen=True)
class Change:
    section: str
    owner: object
    key: object
    before: object
    after: object


@dataclass
class StepChanges:
    changes: tuple = ()
    quiet: dict = field(default_factory=dict)
    ordered: dict = field(default_factory=dict)


def _copied(value):
    return tuple(value) if type(value) is list else dict(value) if type(value) is dict else value


def _table(mapping):
    return {key: _copied(value) for key, value in mapping.items()}


@dataclass(frozen=True)
class _Picture:
    things: dict
    homes: dict
    variables: dict
    tables: dict
    ordered: dict


def picture(world):
    things = {}
    for thing in (t for items in world.things.values() for t in items):
        things.setdefault(id(thing), (thing, dict(thing.fields), frozenset(thing.marks), thing.removed))
    tables = {name: _table(getattr(world, name)) for name in QUIET_TABLES}
    tables["provenance"] = dict(world.globals.provenance)
    return _Picture(things, {kind: tuple(items) for kind, items in world.things.items()}, dict(world.globals.vars),
                    tables, {name: tuple(getattr(world, name)) for name in ORDERED})


def _same(left, right):
    """Whether a value is untouched. Approximate values count as untouched only when their bits are,
    which is a question about storage that the language's own "is" never asks."""
    if left is right:
        return True
    if type(left) is not type(right):
        return False
    if type(left) is RealValue:
        return left.value == right.value
    try:
        return left == right
    except EnglishError:
        return _same_parts(left, right)


def _same_parts(left, right):
    if isinstance(left, (list, tuple)):
        return len(left) == len(right) and all(map(_same, left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(_same(value, right[key]) for key, value in left.items())
    if is_dataclass(left):
        return all(_same(getattr(left, part.name), getattr(right, part.name)) for part in fields(left))
    return False


def _differing(before, after):
    for key in {**before, **after}:
        old, new = before.get(key, GONE), after.get(key, GONE)
        if not _same(old, new):
            yield key, old, new


def _thing_changes(before, after):
    for key in {**before.things, **after.things}:
        old, new = before.things.get(key), after.things.get(key)
        thing = (old or new)[0]
        was = old is not None and not old[3]
        now = not (new[3] if new is not None else thing.removed)
        if not was and now:
            yield Change("made", thing, None, None, (dict(new[1]), new[2]))
        elif was and not now:
            yield Change("removed", thing, None, (old[1], old[2]), None)
        elif was:
            for name, a, b in _differing(old[1], new[1]):
                yield Change("field", thing, name, a, b)
            for mark in sorted(old[2] ^ new[2]):
                yield Change("mark", thing, mark, mark in old[2], mark in new[2])


def keeps_ledger(world, slot):
    return slot in LEDGERS or slot in getattr(world, "history_slots", ())


def between(world, before, after):
    """The changes from one picture of the world to the next."""
    variables = [Change("variable", None, slot, old, new)
                 for slot, old, new in _differing(before.variables, after.variables) if slot not in PAGE_ACTIONS]
    quiet = {name: tuple(_differing(before.tables[name], after.tables[name])) for name in before.tables}
    ordered = {name: (before.ordered[name], after.ordered[name]) for name in ORDERED
               if before.ordered[name] != after.ordered[name]}
    for kind, items in before.homes.items():
        if items != after.homes.get(kind, ()):
            ordered["things", kind] = (items, after.homes.get(kind, ()))
    return StepChanges((*_thing_changes(before, after), *variables), quiet, ordered)


def ledger_change(world, changes):
    return next((c for c in changes.changes if c.section == "variable" and keeps_ledger(world, c.key)), None)


def _now(world, change):
    if change.section == "variable":
        return world.globals.vars.get(change.key, GONE)
    if change.section == "field":
        return change.owner.fields.get(change.key, GONE)
    return change.key in change.owner.marks


def _stands(world, change, value, made_exists):
    if change.section == "made" and made_exists:
        return not change.owner.removed and _same((change.owner.fields, change.owner.marks), (value[0], set(value[1])))
    if change.section in ("made", "removed"):
        return change.owner.removed != ((change.section == "made") == made_exists)
    return not (change.owner is not None and change.owner.removed) and _same(_now(world, change), value)


def stands(world, change, undone):
    """Is this one change as the step left it, or, once undone, as it was before the step?"""
    return _stands(world, change, change.before if undone else change.after, not undone)


def _state(world, change):
    if change.section == "made":
        return change.owner.removed, dict(change.owner.fields), frozenset(change.owner.marks)
    if change.section == "removed":
        return change.owner.removed
    if change.owner is not None and change.owner.removed:
        return GONE
    return _copied(_now(world, change))


def _as_left(change):
    if change.section == "made":
        return False, change.after[0], change.after[1]
    return True if change.section == "removed" else change.after


def note_later(world, line):
    """After each sentence, note for each step which line last changed what the step had changed."""
    for record in world.undo_steps.values():
        if record.reversed_done:
            continue
        for index, change in enumerate(record.changes.changes):
            now = _state(world, change)
            history = record.later.get(index)
            if _same(now, _as_left(change)):
                if history:
                    del record.later[index]
            elif history is None:
                record.later[index] = [(now, line)]
            elif not _same(history[-1][0], now):
                earlier = next((at for at, (value, _) in enumerate(history) if _same(value, now)), None)
                if earlier is None:
                    record.later[index] = [*history[-7:], (now, line)]
                else:
                    del history[earlier + 1:]


def still_stands(world, changes):
    """Whether everything the step changed is still as the step left it."""
    return all(_stands(world, change, change.after, True) for change in changes.changes)


def stands_undone(world, changes):
    return all(_stands(world, change, change.before, False) for change in changes.changes)


def _identity(item):
    return id(item[1]) if type(item) is tuple else id(item)


def _brought_back(before, after, current):
    known = {_identity(item) for item in before}
    kept = known - {_identity(item) for item in after} | {_identity(item) for item in current}
    return [item for item in before if _identity(item) in kept] + [
        item for item in current if _identity(item) not in known]


def _restore_quietly(world, changes):
    for name, rows in changes.quiet.items():
        table = world.globals.provenance if name == "provenance" else getattr(world, name)
        for key, old, new in rows:
            if not _same(_copied(table.get(key, GONE)), new):
                continue
            if old is GONE:
                table.pop(key, None)
            else:
                listed = name in LISTED or type(new) is tuple and type(table.get(key)) is list
                table[key] = list(old) if listed else _copied(old) if type(old) is dict else old


def _restore_order(world, changes):
    for name, (before, after) in changes.ordered.items():
        if type(name) is tuple:
            world.things[name[1]] = _brought_back(before, after, world.things.get(name[1], ()))
        else:
            setattr(world, name, _brought_back(before, after, getattr(world, name)))


def _restore_values(world, changes):
    for change in changes.changes:
        if change.section == "field":
            if change.before is GONE:
                change.owner.fields.pop(change.key, None)
            else:
                change.owner.fields[change.key] = change.before
        elif change.section == "mark":
            (change.owner.marks.add if change.before else change.owner.marks.discard)(change.key)
        elif change.section == "removed":
            fields, marks = change.before
            change.owner.fields, change.owner.marks, change.owner.removed = dict(fields), set(marks), False
        elif change.section == "variable":
            if change.before is GONE:
                world.globals.vars.pop(change.key, None)
            else:
                world.globals.vars[change.key] = change.before


def _remove_made(world, changes, remove):
    made = [change.owner for change in changes.changes if change.section == "made"]
    together = {id(thing) for thing in made}
    for thing in reversed(made):
        if not thing.removed:
            remove(world, thing, together)


def _broken(text, name):
    return EnglishError(f'That would break a rule: "{text}"', stage="run", recoverable=True, teach="rule_broken",
                        hint=f"(It was {name} that would change.)")


def _check_rules(world):
    seen = set()
    for thing in [t for items in world.things.values() for t in items]:
        if id(thing) in seen or thing.removed:
            continue
        seen.add(id(thing))
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise _broken(rule.text, thing.name)
    for rule in world.unique_rules:
        world.index_unique_rule(*rule)
    if world.formal_assumptions:
        world.check_formal_assumptions(None)


def put_back(world, changes, remove):
    """Put back what the step changed, or raise and leave the world as it is."""
    touched = tuple({id(c.owner): c.owner for c in changes.changes if c.owner is not None}.values())
    restore = world.snapshot(world.globals, extra_things=touched)
    try:
        _restore_values(world, changes)
        _restore_order(world, changes)
        _remove_made(world, changes, remove)
        world.indexes = {}
        _check_rules(world)
        _restore_quietly(world, changes)
    except BaseException:
        restore()
        raise


def describe(changes):
    lines = []
    for change in reversed(changes.changes):
        if change.section == "field":
            lines.append(f"restored {change.owner.name}'s {change.key}")
        elif change.section == "mark":
            lines.append(f"{'restored' if change.before else 'removed'} {change.key} on {change.owner.name}")
        elif change.section == "variable" and not change.key.startswith("\0"):
            lines.append(f"restored {change.key}")
        elif change.section in ("made", "removed"):
            lines.append(f"{'removed' if change.section == 'made' else 'restored'} {change.owner.name}")
    return tuple(lines)
