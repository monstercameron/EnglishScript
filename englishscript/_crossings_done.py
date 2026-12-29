"""What a crossing has done at another place, which stays done when the "Try:" around the crossing fails."""

from __future__ import annotations

from types import SimpleNamespace

from . import _held_edits
from ._locations import _kind_residence
from .lexer import EnglishError
from .runtime import HeldChanges, _untouched

PLACED = ("new", "field", "marks", "removed")


def open_crossing(world, compiler, place: str):
    here = Placed(world, compiler, place)
    return Alone(here) if world.hold is None else Held(here, world.hold)


def put_back(world, since):
    """Do again what crossings have done since `since`, the last one known when the world was noted."""
    while since[1] is not None:
        since = since[1]
        _apply(world, since[0])
        world.changed = True


def _joined(name, edits, value):
    try:
        return _held_edits.replay(edits, value)
    except _held_edits.Unjoinable:
        raise EnglishError(f'This "Try" could clash over "{name}": what was done to it at another place builds on a '
                           "change that isn't kept yet, or that something else has changed since.", stage="run",
                           recoverable=True, teach="strands",
                           hint=f'Make both changes to the {name} inside the same "On ..." block.') from None


def _same_items(one, other):
    """The same value, whatever order a list's items are in."""
    if not (isinstance(one, tuple) and isinstance(other, tuple)):
        return one == other
    left = list(other)
    for item in one:
        if item not in left:
            return False
        left.remove(item)
    return not left


def _apply(world, changes):
    HeldChanges.apply(SimpleNamespace(world=world, joined=_joined), changes)


class Placed:
    def __init__(self, world, compiler, place):
        self.world, self.compiler, self.place = world, compiler, place
        self.kinds = {}

    def holds(self, thing):
        if thing.kind not in self.kinds:
            self.kinds[thing.kind] = _kind_residence(self.compiler, thing.kind)[0] == self.place
        return self.kinds[thing.kind]

    def serials(self):
        return {thing.serial for items in self.world.things.values() for thing in items if self.holds(thing)}

    def owns(self, change, serials):
        return (change[0] in PLACED and self.holds(change[1]) or change[0] == "past" and change[1][1] in serials
                or change[:2] == ("entry", "named") and getattr(change[3], "serial", None) in serials)

    def record(self, changes):
        node = [changes, None]
        self.world.location_committed[1] = node
        self.world.location_committed = node


class Alone:
    """A crossing in a program where nothing else goes on meanwhile."""

    def __init__(self, here):
        self.here, self.adds, self.outer = here, {}, here.world.location_open
        self.things = {thing: (dict(thing.fields), set(thing.marks), thing.removed)
                       for items in here.world.things.values() for thing in items if here.holds(thing)}
        self.past = dict(here.world.past)
        here.world.location_open = self

    def added(self, key, amount):
        self.adds[key] = self.adds.get(key, 0) + amount

    def close(self):
        self.here.world.location_open = self.outer

    def done(self):
        world, here = self.here.world, self.here
        changes, seen = [], set(self.things)
        for kind, items in world.things.items():
            for thing in items:
                if here.holds(thing) and thing not in self.things:
                    changes.append(("new", thing, kind))
                    seen.add(thing)
        for thing in seen:
            fields, marks, removed = self.things.get(thing, ({}, set(), False))
            for name, value in thing.fields.items():
                old = fields.get(name)
                if value is not old and not _untouched(value, old):
                    amount = self.adds.get((thing, name))
                    adding = amount is not None and name in fields and value - old == amount
                    changes.append(("field", thing, name, *(("add", amount) if adding else ("set", value))))
            if thing.marks != marks:
                changes.append(("marks", thing, thing.marks - marks, marks - thing.marks))
            if thing.removed and not removed:
                changes.append(("removed", thing))
        serials = {thing.serial for thing in seen}
        changes += [("past", key, learned) for key, learned in world.past.items()
                    if key[1] in serials and self.past.get(key) != learned]
        changes += [("entry", "named", key, thing) for key, thing in world.named.items()
                    if thing in seen and thing not in self.things]
        here.record(changes)
        outer = self.outer
        while outer is not None:
            if outer.here.place == here.place:
                outer.known(changes)
            outer = outer.outer

    def known(self, changes):
        """What a crossing inside this one has done at the same place is not done again by this one."""
        for what, thing, *rest in changes:
            if what == "new":
                self.things.setdefault(thing, (dict(thing.fields), set(thing.marks), thing.removed))
            elif what == "past":
                self.past[thing] = rest[0]
            elif what in PLACED and thing in self.things:
                fields, marks, removed = self.things[thing]
                if what == "field":
                    name, how, value = rest
                    fields[name] = fields[name] + value if how == "add" else value
                elif what == "marks":
                    marks |= rest[0]
                    marks -= rest[1]
                else:
                    removed = True
                self.things[thing] = fields, marks, removed


class Held:
    """A crossing inside a "Try:" that holds its changes: what it does at the other place is applied at once."""

    def __init__(self, here, hold):
        self.here, self.hold = here, hold
        self.before, self.adds, self.sets = hold.state(), dict(hold.adds), set(hold.sets)
        self.edits = {key: list(edits) for key, edits in hold.edits.items()}

    def close(self):
        pass

    def done(self):
        world, here, hold = self.here.world, self.here, self.hold
        hold.take_charges()
        after, serials = hold.state(), here.serials()
        before = [change for change in self.before if here.owns(change, serials)]
        done = list(self.beyond(before, [change for change in after if here.owns(change, serials)]))
        seen = {change[1:3]: change[1].fields[change[2]] for change in done if change[0] == "field"}
        restore = world._snapshot(world.globals)[0]
        adds, sets, edits = hold.adds, hold.sets, hold.edits
        try:
            _publish(hold, done)
        except BaseException:
            hold.look()
            restore()
            raise
        hold.adds = {key: amount for key, amount in adds.items() if not self.placed(key)}
        hold.adds.update((key, amount) for key, amount in self.adds.items() if self.placed(key))
        hold.sets = {key for key in sets if not self.placed(key)} | {key for key in self.sets if self.placed(key)}
        hold.edits = {key: made for key, made in edits.items() if not self.placed(key)}
        hold.edits.update((key, made) for key, made in self.edits.items() if self.placed(key))
        hold.look()
        outside = {key: key[0].fields.get(key[1]) for key in seen}
        clashes = set(hold.clashes)
        hold.apply([change for change in after if not here.owns(change, serials)] + before)
        hold.clashes = clashes
        for key, value in seen.items():
            self.see(key, value, outside[key])
        here.record(done)

    def see(self, key, value, outside):
        """Leave the "Try:" with the value it saw at the other place, holding only what isn't done there yet."""
        hold, (thing, name) = self.hold, key
        if key not in hold.sets and key in hold.edits:
            try:
                if _same_items(_held_edits.replay(hold.edits[key], outside), value):
                    return
            except _held_edits.Unjoinable:
                pass
            del hold.edits[key]
        elif thing.fields[name] == value:
            return
        thing.fields[name] = value
        edits = None if key in hold.sets else _held_edits.between(outside, value, None)
        if edits is None:
            hold.sets.add(key)
        else:
            hold.edited(key, edits)

    def placed(self, key):
        return key[0] != "var" and self.here.holds(key[0])

    def beyond(self, before, after):
        """What `after` changes that `before` had not."""
        marks = {change[1]: change[2:] for change in before if change[0] == "marks"}
        for change in after:
            if change[0] == "marks":
                gained, lost = marks.pop(change[1], (set(), set()))
                yield ("marks", change[1], (change[2] - gained) | (lost - change[3]),
                       (change[3] - lost) | (gained - change[2]))
            elif change[0] == "field" and change[3] == "add":
                amount = change[4] - self.adds.get(change[1:3], 0)
                if amount:
                    yield change[:4] + (amount,)
            elif change[0] == "field" and change[3] == "edit":
                gone = [edit[1] for old in before if old[:4] == change[:4] for edit in old[4] if edit[0] == "gone"]
                made = [edit for edit in change[4][len(self.edits.get(change[1:3], ())):]
                        if edit[0] != "gone" or not any(edit[1] is thing for thing in gone)]
                if made:
                    yield change[:4] + (made,)
            elif change not in before:
                yield change
        for thing, (gained, lost) in marks.items():
            yield ("marks", thing, lost, gained)
        yield from self.taken_back(before, after)

    def taken_back(self, before, after):
        """What was done to a property that is again as it was before the "Try:", so `after` leaves it out."""
        hold, there = self.hold, {change[1:3] for change in after if change[0] == "field"}
        for change in before:
            key = change[1:3]
            if change[0] != "field" or key in there:
                continue
            if key in hold.sets or change[3] == "set":
                yield change[:3] + ("set", change[1].fields[change[2]])
            elif change[3] == "add":
                yield change[:4] + (hold.adds.get(key, 0) - self.adds.get(key, 0),)
            else:
                yield change[:4] + (hold.edits.get(key, [])[len(self.edits.get(key, ())):],)


def _publish(hold, changes):
    """Apply changes to the world as others see it, leaving out what is still held."""
    world, parent = hold.world, hold.parent
    hold.put_outside()
    if parent is None:
        restore = world._snapshot(world.globals)[0]
        try:
            _apply(world, changes)
            for unique in world.unique_rules:
                world.index_unique_rule(*unique)
        except BaseException:
            restore()
            raise
        hold.changed_before = True
        return
    parent.take_charges()
    kept = parent.state()
    try:
        _publish(parent, changes)
    finally:
        parent.look()
        parent.apply(kept)
