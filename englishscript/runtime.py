"""What exists while a program runs: things, the world, variables, formatting."""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import math
import os
import re
import sys
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import date as _Date, timedelta as _TimeDelta
from fractions import Fraction
import json as _json

from .lexer import EnglishError


@contextmanager
def no_digit_limit():
    """Let numbers of any length be read and said in full.

    Python refuses to turn an integer of more than 4,300 digits into text (or
    back) by default. Exact arithmetic can easily pass that, so the limit is
    lifted while a program compiles or runs, and put back afterwards.
    """
    get = getattr(sys, "get_int_max_str_digits", None)
    if get is None:  # Python before 3.11 has no limit
        yield
        return
    saved = get()
    sys.set_int_max_str_digits(0)
    try:
        yield
    finally:
        sys.set_int_max_str_digits(saved)


REACTION_LIMIT = 200  # how deeply reactions may set off further reactions
RECURSION_LIMIT = 20_000  # Python frames allowed while English runs: each English call costs several


class _Signal(Exception):
    """Not an error: how Stop, Skip, The answer is and End the program leave a block."""


class _EndProgram(_Signal):
    def __init__(self, status=0):
        super().__init__()
        self.status = int(status)


class Example:
    """A "For example" sentence reached while testing (Program.test)."""

    __slots__ = ("file", "line", "sentence", "held", "fact")

    def __init__(self, file, line, sentence, held, fact):
        self.file = file  # the chapter's file, or None for the program's own
        self.line = line  # its line number
        self.sentence = sentence  # as written
        self.held = held  # did it hold?
        self.fact = fact  # when it didn't: "In fact, ...", if that can be said; otherwise None

    def __repr__(self):
        return f"<Example line {self.line}: {'held' if self.held else 'did not hold'}>"


class Thing:
    """One instance of a kind, e.g. the dragon called Smaug.

    `serial` counts every thing made in a run, across all kinds, from 1, in the
    order they were made. A failed "Try" does not put the count back, so a
    serial is never given twice in one run.
    """

    __slots__ = ("kind", "name", "fields", "marks", "removed", "serial")

    def __init__(self, kind, name, fields, marks=(), serial=0):
        self.kind = kind
        self.name = name
        self.fields = fields
        self.marks = set(marks)  # stored adjectives that are "yes"
        self.removed = False
        self.serial = serial

    def __repr__(self):
        return f"<{self.kind} {self.name}>"


def join(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def alive(thing):
    """The thing itself, or a problem if it has been removed."""
    if isinstance(thing, RecordValue):
        return thing
    if thing.removed:
        raise EnglishError(f"{thing.name} has been removed, so it can't be used any more.",
                           stage="run", recoverable=True, teach="removed",
                           hint="Check that it is still there before using it, or stop using it once it is removed.")
    return thing


class Env:
    """A chain of variable tables. The root one holds the globals."""

    __slots__ = ("vars", "parent", "world")

    def __init__(self, parent, world=None):
        self.vars = {}
        self.parent = parent
        self.world = world if world is not None else parent.world

    def get(self, name):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise KeyError(name)

    def set(self, name, value):
        env = self
        while env is not None:
            if name in env.vars:
                env.vars[name] = value
                return
            env = env.parent
        raise KeyError(name)


def read_line(prompt):
    """The default way to ask: print the prompt and read a line. None at the end of input."""
    try:
        return input(prompt + " ")
    except EOFError:
        print()
        return None


class Reaction:
    """One "Whenever" sentence, once it has been reached."""

    __slots__ = ("kind", "adjective", "test", "becomes", "thing", "run", "text", "local", "line", "word", "owner_id")

    def __init__(self, kind, adjective, test, becomes, thing, run, text, local=False, line=None, word=None, owner_id=None):
        self.line = line
        self.word = word
        self.local = local
        self.kind = kind
        self.adjective = adjective
        self.test = test
        self.becomes = becomes
        self.thing = thing
        self.run = run
        self.text = text
        self.owner_id = owner_id

    def watches(self):
        target = ("part", id(self.thing)) if isinstance(self.thing, Thing) else self.thing
        return (self.kind, self.adjective, target)


class World:
    def __init__(self, out=print, ask=None, model=None, judge=None, judges=None, web=None, *,
                 err=None, cli_args=(), blocked_env=()):
        self.out = out
        self.err = err if err is not None else (lambda text: print(text, file=sys.stderr))
        self.cli_args = tuple(str(a) for a in cli_args)
        self.blocked_env = frozenset(
            str(k).casefold() if sys.platform == "win32" else str(k) for k in blocked_env
        )
        self.exit_status = 0
        self.ask = ask if ask is not None else read_line
        self.model = model
        self.judge = judge
        self.judges = judges
        self.web = web
        # Every answer a model has given in this run, by its question: the same question about
        # the same state is asked once. Outside the world: a failed "Try" does not forget them.
        self.answers = {}
        self.things = {}  # kind -> [Thing], in order of creation; removed things leave
        self.named = {}  # lowercased name -> Thing
        self.made = {}  # kind -> how many have been made, for default names
        self.libraries = {}  # library name -> that library's own state (outside the world)
        self.globals = Env(None, self)
        self.examples = 0
        self.depth = 0
        self.serials = 0  # how many things have been made, of every kind (Thing.serial)
        self.reactions = []  # [Reaction], in the order written, from when each "Whenever" is reached
        self.reacting = 0  # how deeply reactions are nested
        self.chain = []  # (the reaction's sentence, the thing's name) of each reaction being carried out
        self.settlers = []  # [(Line, run(world))]: each "Whenever everything has settled", once reached
        self.keepers = []  # [(Line, keep(world) -> [what changed])]: each "Keep" sentence, once reached
        self.on_step = []
        self.changed = False  # has the turn being carried out changed anything?
        self.settling = False  # is a settled block being carried out?
        self.rules = {}
        self.superkinds = {}
        self.busy = False
        self.ended = False  # did the program end ("End the program.", or a problem)?
        self.testing = None  # with --test: [Example], every "For example" reached, held or not
        self.trace = None  # with --trace: fn(depth, file, line, sentence, cause) for each sentence carried out
        # (kind, property) -> {value: [Thing], in the order made}: built the first time a
        # group is filtered by "whose <property> is <value>", and kept right through every
        # change (see `changed_field`). Anything that changes things in another way (a
        # failed Try putting things back, an event, a library's verb) throws them away.
        self.indexes = {}
        self.strands = None  # Strands, while a program that waits or does things at once runs
        self.hold = None  # the held changes of the strand being carried out (HeldChanges), or None
        self.awaiting = False  # may a question be waited for (_NeedAnswer) rather than asked at once?
        self.given = {}  # answers waited for, kept for the sentence that is carried out again
        self.thing_parts = {}
        self.kept_owners = {}
        self.kept_order = {}
        self.kept_lists = {}
        self._building_component = []
        self.reaction_strands = {}
        self.on_async_error = None

    def report_async_error(self, error):
        message = getattr(error, "message", None) or str(error)
        if self.on_async_error is not None:
            self.on_async_error(error, message)
        else:
            self.out(f"That could not be done: {message}")

    def new_serial(self):
        self.serials += 1
        return self.serials

    def traced(self, line, cause=None):
        """Tell the trace (Program.run's `trace`) that the sentence on `line` is being
        carried out: (depth, file, line number, sentence, cause). The depth is how far
        the line is indented, plus the verbs, worked-out values and reactions it is in."""
        unit = getattr(line, "unit", None)
        if line.library:
            file = f"the {line.library} library"
        elif unit is not None and getattr(unit, "kind", None) == "chapter":
            file = unit.file
        else:
            file = None
        depth = getattr(line, "level", 0) + self.depth + self.reacting
        self.trace(depth, file, line.number, line.text.strip(), cause)

    # Finding things by a stored property, without a search ---------------------

    @staticmethod
    def _key(value):
        """What a value is indexed under: a thing by itself, anything else by its value."""
        return ("thing", id(value)) if isinstance(value, Thing) else value

    def lookup(self, kind, name, value):
        """The things of `kind` whose stored property `name` is `value`, in the order made."""
        index = self.indexes.get((kind, name))
        if index is None:
            index = self.indexes[(kind, name)] = {}
            for thing in self.things.get(kind, ()):
                index.setdefault(self._key(thing.fields[name]), []).append(thing)
        return index.get(self._key(value), ())

    def ancestors(self, kind):
        chain = []
        cur = kind
        while cur is not None:
            chain.append(cur)
            cur = self.superkinds.get(cur)
        return tuple(chain)

    def is_kind(self, thing, kind):
        if kind == "\0thing":
            return not thing.kind.startswith("\0facts:")
        return kind in self.ancestors(thing.kind)

    def rules_for(self, kind):
        found = []
        for k in self.ancestors(kind):
            found.extend(self.rules.get(k, ()))
        return found

    def base_kind(self, kind, choices):
        for k in self.ancestors(kind):
            if k in choices:
                return k
        return None

    def changed_field(self, thing, name, old):
        for kind in self.ancestors(thing.kind):
            index = self.indexes.get((kind, name))
            if index is None:
                continue
            bucket = index.get(self._key(old))
            if bucket is not None and thing in bucket:
                bucket.remove(thing)
            bucket = index.setdefault(self._key(thing.fields[name]), [])
            at = len(bucket)
            while at > 0 and bucket[at - 1].serial > thing.serial:
                at -= 1
            bucket.insert(at, thing)

    def added(self, thing):
        kinds = set(self.ancestors(thing.kind))
        for (kind, name), index in self.indexes.items():
            if kind in kinds:
                index.setdefault(self._key(thing.fields[name]), []).append(thing)

    def dropped(self, thing):
        kinds = set(self.ancestors(thing.kind))
        for (kind, name), index in self.indexes.items():
            if kind in kinds:
                bucket = index.get(self._key(thing.fields[name]))
                if bucket is not None and thing in bucket:
                    bucket.remove(thing)

    def snapshot(self, env):
        """Everything a failed "Try" must put back. Returns a function that does it."""
        restore = self._snapshot(env)[0]
        hold = self.hold
        if hold is None:
            return restore
        adds, sets = dict(hold.adds), set(hold.sets)

        def put_back():
            restore()
            hold.adds, hold.sets = adds, sets
        return put_back

    def _snapshot(self, env):
        """(restore, states): a function that puts everything back, and each
        thing with the fields, marks and removal it had.

        Values are never changed in place (lists are tuples), so copying each
        table one level deep is enough. The serial count is not put back.
        """
        things = {kind: list(items) for kind, items in self.things.items()}
        seen = set()
        states = []
        for items in self.things.values():
            for thing in items:
                if id(thing) not in seen:
                    seen.add(id(thing))
                    states.append((thing, dict(thing.fields), set(thing.marks), thing.removed))
        tables = []
        while env is not None:
            tables.append((env, dict(env.vars)))
            env = env.parent
        made = dict(self.made)
        thing_parts = {k: list(v) for k, v in self.thing_parts.items()}
        kept_owners = {k: list(v) for k, v in self.kept_owners.items()}
        kept_order = dict(self.kept_order)
        kept_lists = {k: dict(v) for k, v in self.kept_lists.items()}
        keepers = list(self.keepers)
        reactions = list(self.reactions)

        def restore():
            self.indexes = {}
            self.things = things
            for thing, fields, marks, removed in states:
                thing.fields, thing.marks, thing.removed = fields, marks, removed
            for table, values in tables:
                table.vars.clear()
                table.vars.update(values)
            self.made = made
            self.thing_parts = thing_parts
            self.kept_owners = kept_owners
            self.kept_order = kept_order
            self.kept_lists = kept_lists
            self.keepers = keepers
            self.reactions = reactions
        return restore, states

    # Reactions ("Whenever") -------------------------------------------------

    def noting(self, focus=None):
        """What fits each watched adjective now, before something that may change it.

        {(kind, adjective, thing): (test, [(thing, fits)])}. Each adjective is
        worked out once per thing, however many reactions watch it.

        `focus` is the one thing a sentence is about to change, when it changes
        nothing else (a property or a stored adjective of one known thing). Then
        an adjective that reads only its own thing's stored properties can change
        only for that thing, and only that thing is noted for it. An adjective
        that reads anything else (another thing, a worked-out property, a variable
        that can change) is noted for every thing of its kind, as for any sentence.
        """
        watched = {}
        for reaction in self.reactions:
            key = reaction.watches()
            if key in watched:
                continue
            if focus is not None and reaction.local:
                target = reaction.thing if isinstance(reaction.thing, Thing) else (
                    self.named.get(reaction.thing) if reaction.thing is not None else None
                )
                if focus.removed or focus.kind != reaction.kind or (
                        reaction.thing is not None and target is not focus):
                    continue
                items = (focus,)
            elif reaction.thing is None:
                items = self.things.get(reaction.kind, ())
            elif isinstance(reaction.thing, Thing):
                one = reaction.thing
                items = () if one.removed else (one,)
            else:
                one = self.named.get(reaction.thing)
                items = () if one is None or one.removed else (one,)
            test = reaction.test
            watched[key] = (test, [(thing, bool(test(self, thing))) for thing in items])
        return watched

    def react(self, before):
        """Carry out the reactions to what changed since `before` (from noting).

        Only things that existed before can "become"; a thing removed since
        becomes nothing. The things are taken in the order they were made, and
        for each one the reactions in the order they were written.
        """
        due = []
        for key, (test, fits) in before.items():
            for thing, was in fits:
                if thing.removed:
                    continue
                now = bool(test(self, thing))
                if now == was:
                    continue
                for order, reaction in enumerate(self.reactions):
                    if reaction.becomes == now and reaction.watches() == key:
                        due.append((thing.serial, order, thing, reaction))
        due.sort(key=lambda entry: (entry[0], entry[1]))
        for _, _, thing, reaction in due:
            if thing.removed:  # removed by an earlier reaction
                continue
            self.reacting += 1
            self.chain.append((reaction.text, thing.name))
            if self.trace is not None and reaction.line is not None:
                self.reacting -= 1
                self.traced(reaction.line, f"{thing.name} became {'' if reaction.becomes else 'not '}"
                                           f"{reaction.word or reaction.adjective}")
                self.reacting += 1
            try:
                if self.reacting > REACTION_LIMIT:
                    raise EnglishError(
                        f"Reactions keep setting off reactions; I stopped after {REACTION_LIMIT} levels, "
                        + self.circle(), stage="run", teach="depth",
                        hint="Look for a reaction that undoes what set it off, or that sets itself off again.",
                    )
                reaction.run(self, thing)
            finally:
                self.reacting -= 1
                self.chain.pop()

    def circle(self):
        """'in this circle: "Whenever ..." (Robin), then "Whenever ..." (Robin)', when the
        reactions being carried out repeat; otherwise 'at "Whenever ..."'."""
        chain = self.chain
        for size in range(1, len(chain) // 2 + 1):
            if chain[-size:] == chain[-2 * size:-size]:
                # Told from where it began, when the chain went round from its start.
                circle = chain[:size] if chain[:size] == chain[size:2 * size] else chain[-size:]
                steps = ", then ".join(f'"{text}" ({name})' for text, name in circle)
                return f"in this circle: {steps}, and round again."
        return f'at "{chain[-1][0]}".'

    def settle(self, line=None):
        """The end of a turn: if it changed anything, carry out each "Whenever
        everything has settled" block once, in the order written.

        A turn is one top-level sentence (`line`) of the program or of a chapter
        being read, with all it sets off, or one event (World.event, `line` None).
        What a settled block changes sets off reactions as usual, but never another
        settling. A problem in it is a problem of the turn: it gets a trace line
        for the settled block and for the sentence that formed the turn.
        """
        if not self.changed or self.settling:
            return
        self.changed = False
        self.settling = True
        try:
            if self.keepers:
                try:
                    self.keep()
                except EnglishError as error:
                    if error.line is None:
                        error.line = line
                    elif line is not None and error.line is not line and len(error.trace) < 5:
                        error.trace.append(line)
                    raise
            for heading, run in list(self.settlers):
                if self.trace is not None:
                    self.traced(heading, "everything settled" + (f" after line {line.number}" if line else ""))
                try:
                    run(self)
                except EnglishError as error:
                    for where in (heading, line):
                        if where is not None and error.line is not where and len(error.trace) < 5:
                            error.trace.append(where)
                    raise
        finally:
            self.settling = False
            self.changed = False

    KEEP_ROUNDS = 10

    def keep(self):
        """Make every kept property and adjective ("Keep ...") match what it is kept as,
        at the end of a turn and before the settled blocks: again while that changes
        something, up to KEEP_ROUNDS rounds. Their changes set off reactions as usual."""
        for _ in range(self.KEEP_ROUNDS):
            changed = []
            for line, keeper in list(self.keepers):
                if self.trace is not None:
                    self.traced(line, "the end of a turn")
                changed += keeper(self)
            if not changed:
                return
        names = join(dict.fromkeys(changed))
        raise EnglishError(f"These kept values would not settle: after {self.KEEP_ROUNDS} rounds, {names} still "
                           "changed.", stage="run", teach="keep_rounds",
                           hint="Look for kept values that are worked out from each other in a circle.")

    # Events from outside the program ---------------------------------------

    def event(self, change):
        """Bring in something that happened outside the program, such as a click.

        `change()` changes things directly (`thing.fields[...] = ...`,
        `thing.marks.add(...)`, `thing.marks.discard(...)`). It is treated as one
        sentence: the rules are checked for the things it changed, and the
        reactions it sets off are carried out. On a problem, everything is put
        back, as by a failed "Try", and the EnglishError is raised.

        Returns True, or False without calling `change` once the program has
        ended. See englishscript/libraries/__init__.py.
        """
        if self.busy:
            raise RuntimeError(
                "world.event() was called while a sentence or another event is being carried out; "
                "an event can only come in between them."
            )
        if self.ended:
            return False
        self.busy = True
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(limit, RECURSION_LIMIT))
        restore, states = self._snapshot(self.globals)
        try:
            with no_digit_limit():
                before = self.noting() if self.reactions else None
                change()
                self.indexes = {}  # the change was made directly, so the indexes are built again
                self._check_rules(states)
                if before is not None:
                    self.react(before)
                if self.settlers or self.keepers:  # an event is a turn
                    self.changed = True
                    self.settle()
        except _EndProgram:
            self.ended = True  # what was changed stays, as with "End the program." anywhere
        except RecursionError:
            restore()
            raise EnglishError("This program nests more deeply than I can follow.", stage="run", teach="depth") from None
        except BaseException:
            restore()
            raise
        finally:
            self.busy = False
            sys.setrecursionlimit(limit)
        if self.strands is not None:
            self.strands.went_on()
        return True

    def _check_rules(self, states):
        """The never/always rules of every thing whose properties an event changed."""
        for thing, fields, _, _ in sorted(states, key=lambda state: state[0].serial):
            if thing.removed or thing.fields == fields:
                continue
            for rule in self.rules_for(thing.kind):
                if not rule.fn(self, thing):
                    raise EnglishError(f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       hint=f"(It was {thing.name} that changed.)", teach="rule_broken")


# ------------------------------------------------- time, and doing things at once
#
# Section 12. Work that may wait is carried out as a coroutine: a strand. A strand pauses only at
# a wait, by awaiting a Pause, and Strands decides which strand goes on next, in a fixed order, on
# a clock that is real or simulated. A sentence that needs an answer it hasn't got raises
# _NeedAnswer; its strand waits for the answer, and then carries the sentence out again.


class _NeedAnswer(Exception):
    """A question the sentence being carried out has to wait for. `fetch()` is awaited by its
    strand, and keeps the answer where the sentence finds it when it is carried out again."""

    def __init__(self, fetch):
        super().__init__()
        self.fetch = fetch


class Pause:
    """What a strand awaits to wait: ("time", when), ("until", test), ("ask", call),
    ("join", strands) or ("race", race)."""

    __slots__ = ("wait",)

    def __init__(self, wait):
        self.wait = wait

    def __await__(self):
        return (yield self.wait)


class Arrival:
    """A reply that comes at a time on the run's clock, as a replayed recording gives it."""

    __slots__ = ("reply", "at")

    def __init__(self, reply, at):
        self.reply = reply
        self.at = at


def said_time(seconds):
    """'1 second', '90 seconds', '0.5 seconds'."""
    return f"{_number(seconds)} second" + ("" if seconds == 1 else "s")


class Limit:
    """The limit of a "Try within" or a "Try while": its strand is given up at the wait it has
    reached once the time is up or the condition no longer holds."""

    __slots__ = ("deadline", "test", "seconds", "condition")

    def __init__(self, deadline, test, seconds, condition):
        self.deadline = deadline
        self.test = test
        self.seconds = seconds
        self.condition = condition

    def problem(self, interrupted):
        if interrupted:
            error = EnglishError(f'This stopped because "{self.condition}" no longer held.', stage="run",
                                 recoverable=True, teach="interruption")
        else:
            error = EnglishError(f"This took longer than {said_time(self.seconds)}.", stage="run",
                                 recoverable=True, teach="timeout")
        error.owner = self
        return error


class HeldChanges:
    """What a strand's waiting "Try" has changed and not yet applied. While the strand runs, its
    changes are in the world; while it waits they are taken out (`leave`) and kept as what each
    change did, then put back on the world as it is when the strand goes on (`enter`). An Add is
    kept as the amount added, so another strand's change in between is not lost."""

    def __init__(self, world):
        self.world = world
        self.adds = {}  # (thing, property) or ("var", slot) -> how much Add and Subtract changed it, in all
        self.sets = set()  # those keys once something else has changed them too
        self.kept = []
        self.look()

    def look(self):
        """Note the world as other strands see it."""
        world = self.world
        self.things = {kind: list(items) for kind, items in world.things.items()}
        self.states = [(thing, dict(thing.fields), set(thing.marks), thing.removed)
                       for items in world.things.values() for thing in items]
        self.vars = dict(world.globals.vars)

    def added(self, key, amount):
        self.adds[key] = self.adds.get(key, 0) + amount

    def change(self, key, old, new):
        if key not in self.sets and key in self.adds:
            try:
                if new - old == self.adds[key]:
                    return ("add", self.adds[key])
            except TypeError:
                pass
        self.sets.add(key)
        return ("set", new)

    def state(self):
        """The changes made since the world was looked at: [(what, ...)], in a fixed order."""
        world = self.world
        known, changes = set(), []
        for thing, fields, marks, removed in self.states:
            known.add(id(thing))
            for name, value in thing.fields.items():
                old = fields.get(name)
                if value is not old and value != old:
                    changes.append(("field", thing, name) + self.change((thing, name), old, value))
            if thing.marks != marks:
                changes.append(("marks", thing, thing.marks - marks, marks - thing.marks))
            if thing.removed and not removed:
                changes.append(("removed", thing))
        for items in world.things.values():
            changes += [("new", thing) for thing in items if id(thing) not in known]
        for slot, value in world.globals.vars.items():
            old = self.vars.get(slot)
            if slot not in self.vars or (value is not old and value != old):
                changes.append(("var", slot) + self.change(("var", slot), old, value))
        return changes

    def apply(self, changes):
        world = self.world
        for change in changes:
            what = change[0]
            if what == "new":
                world.things.setdefault(change[1].kind, []).append(change[1])
            elif what == "field":
                _, thing, name, how, value = change
                thing.fields[name] = thing.fields[name] + value if how == "add" else value
            elif what == "marks":
                change[1].marks = (change[1].marks | change[2]) - change[3]
            elif what == "removed":
                thing = change[1]
                if thing in world.things.get(thing.kind, ()):
                    world.things[thing.kind].remove(thing)
                thing.removed = True
            else:
                _, slot, how, value = change
                world.globals.vars[slot] = world.globals.vars.get(slot, 0) + value if how == "add" else value
        world.indexes = {}

    def put_outside(self):
        world = self.world
        world.things = self.things
        for thing, fields, marks, removed in self.states:
            thing.fields, thing.marks, thing.removed = fields, marks, removed
        world.globals.vars.clear()
        world.globals.vars.update(self.vars)
        world.indexes = {}

    def leave(self):
        self.kept = self.state()
        self.put_outside()

    def enter(self):
        self.look()
        self.apply(self.kept)
        self.kept = []

    def mark(self):
        return self.state(), dict(self.adds), set(self.sets)

    def rollback(self, mark):
        changes, self.adds, self.sets = mark[0], dict(mark[1]), set(mark[2])
        self.put_outside()
        self.look()
        self.apply(changes)

    def commit(self):
        """Apply the changes as one step: the rules are checked, and the reactions carried out. If a
        rule would be broken, nothing is applied."""
        world = self.world
        changes = self.state()
        self.put_outside()
        before = world.noting() if world.reactions else None
        restore, states = world._snapshot(world.globals)
        self.apply(changes)
        try:
            world._check_rules(states)
        except EnglishError:
            restore()
            raise
        world.changed = True
        if before is not None:
            world.react(before)


class Strand:
    __slots__ = ("coro", "order", "since", "wait", "resume", "done", "failure", "hold", "limits", "alone", "detached", "owner_id")

    def __init__(self, coro, order, now, alone, detached=False, owner_id=None):
        self.coro = coro
        self.order = order
        self.since = now
        self.wait = None
        self.resume = None
        self.done = False
        self.failure = None
        self.hold = None
        self.limits = []
        self.alone = alone
        self.detached = detached
        self.owner_id = owner_id


class Race:
    """The strands of "Whichever finishes first"."""

    __slots__ = ("strands", "winner", "failures")

    def __init__(self):
        self.strands = []
        self.winner = None
        self.failures = []


class Strands:
    """Every strand of a run, and the clock they share (section 12.9)."""

    def __init__(self, world, simulated=False, keeps_going=False):
        self.world = world
        self.simulated = simulated
        self.keeps_going = keeps_going  # does a library keep the program going after its last sentence?
        self.started = time.monotonic()
        self.clock = 0
        self.strands = []
        self.count = 0
        self.current = None
        self.loop = None  # the asyncio loop of an asynchronous run
        self.pending = {}  # asyncio task -> the strand whose question it answers
        self.wake = None
        self.driving = False
        self.shared = False  # may another strand run while one waits? Then a waiting "Try" holds its changes
        self.failure = None  # what ended strands that went on after run_async returned

    def now(self):
        return self.clock if self.simulated else time.monotonic() - self.started

    def begin(self, coro, alone=True, detached=False, owner_id=None):
        strand = Strand(coro, self.count, self.now(), alone, detached=detached, owner_id=owner_id)
        self.count += 1
        self.strands.append(strand)
        return strand

    def abandon_owned(self, owner_ids):
        for strand in list(self.strands):
            if strand.owner_id in owner_ids:
                self.abandon(strand)

    def went_on(self):
        """Something came in from outside (World.event): strands it started may go on."""
        if not self.strands:
            return
        if self.loop is None:
            if not self.driving:
                self.drive(idle=True)
        elif not self.driving:
            self.carry_on()
        elif self.wake is not None and not self.wake.done():
            self.wake.set_result(None)

    def carry_on(self):
        """Go on with the strands after run_async has returned, while the program is kept going."""
        if self.loop is None or self.driving:
            return
        self.driving = True
        task = self.loop.create_task(self.drive_async())
        task.add_done_callback(self.carried_on)

    def wake_async(self):
        if self.wake is not None and not self.wake.done():
            self.wake.set_result(None)
        elif not self.driving and self.strands:
            if self.loop is None:
                try:
                    self.loop = asyncio.get_running_loop()
                except RuntimeError:
                    return
            self.carry_on()

    def carried_on(self, task):
        if not task.cancelled() and task.exception() is not None:
            err = task.exception()
            self.failure = err
            self.world.report_async_error(err)
            self.world.ended = True
            self.close()

    # Holding changes ----------------------------------------------------------

    def hold_begin(self):
        strand = self.current
        if strand.hold is None:
            strand.hold = self.world.hold = HeldChanges(self.world)
            return strand.hold, None
        return strand.hold, strand.hold.mark()

    def hold_end(self, hold, mark, kept):
        if mark is not None:
            if not kept:
                hold.rollback(mark)
            return
        self.current.hold = self.world.hold = None
        if kept:
            hold.commit()
        else:
            hold.put_outside()

    # Going on -------------------------------------------------------------------

    def can_go(self, strand, now):
        wait = strand.wait
        if wait is None:
            return True
        if any(limit.deadline is not None and limit.deadline <= now for limit in strand.limits):
            return True
        kind = wait[0]
        if kind == "time":
            return wait[1] <= now
        if kind == "until":
            return self.holds(strand, wait[1])
        if kind == "join":
            return all(child.done for child in wait[1]) or any(child.failure is not None for child in wait[1])
        if kind == "race":
            race = wait[1]
            return race.winner is not None or all(child.done for child in race.strands)
        return False

    def holds(self, strand, test):
        hold = strand.hold
        if hold is not None:
            hold.enter()
        try:
            return bool(test())
        except EnglishError as error:
            strand.resume = ("throw", error)
            return True
        finally:
            if hold is not None:
                hold.leave()

    def ready(self):
        now, best = self.now(), None
        for strand in self.strands:
            if not strand.done and (best is None or (strand.since, strand.order) < (best.since, best.order)) \
                    and self.can_go(strand, now):
                best = strand
        return best

    def go_on(self, strand):
        """Carry the strand on to its next wait, or to its end."""
        world = self.world
        how, value = strand.resume or ("send", None)
        wait = strand.wait
        if wait is not None and strand.limits:
            given_up = self.given_up(strand)
            if given_up is not None:
                how, value = "throw", given_up
        if wait is not None and how == "throw":
            self.give_up(wait)
        if wait is not None and wait[0] in ("join", "race") and how == "send":
            value = wait[1]
        strand.wait = strand.resume = None
        self.current = strand
        hold = strand.hold
        if hold is not None:
            hold.enter()
        world.hold = hold
        world.busy = True
        try:
            if how == "throw":
                wait = strand.coro.throw(value)
            else:
                wait = strand.coro.send(value)
        except StopIteration:
            strand.done = True
        except BaseException as error:  # noqa: BLE001 - kept for whoever waits for the strand
            strand.done = True
            strand.failure = error
        finally:
            world.busy = False
            world.hold = None
            self.current = None
            if strand.hold is not None:
                strand.hold.leave()
        if strand.done:
            self.strands.remove(strand)
            if strand.failure is not None:
                if strand.alone:
                    raise strand.failure
                if strand.detached:
                    world.report_async_error(strand.failure)
        else:
            self.paused(strand, wait)
        if world.settlers or world.keepers:
            world.busy = True
            try:
                world.settle()
            finally:
                world.busy = False
        for hook in list(world.on_step):
            hook(world)

    def give_up(self, wait):
        """Abandon what a strand waits for: a question's answer is dropped if it comes, and the
        strands it waits for are abandoned at their own waits."""
        if wait[0] == "pending":
            task = self.pending.pop(wait[1], None)
            if task is not None and hasattr(wait[1], "cancel"):
                wait[1].cancel()
        elif wait[0] in ("join", "race"):
            for child in wait[1] if wait[0] == "join" else wait[1].strands:
                self.abandon(child)

    def abandon(self, strand):
        if strand.done:
            return
        strand.done = True
        if strand in self.strands:
            self.strands.remove(strand)
        if strand.wait is not None:
            self.give_up(strand.wait)
        strand.coro.close()

    def given_up(self, strand):
        """The problem of the outermost limit that has given the strand up, or None."""
        now = self.now()
        for limit in strand.limits:
            if limit.test is not None:
                try:
                    held = limit.test()
                except EnglishError as error:
                    return error
                if not held:
                    return limit.problem(True)
            if limit.deadline is not None and limit.deadline <= now:
                return limit.problem(False)
        return None

    def paused(self, strand, wait):
        strand.since = self.now()
        strand.wait = wait
        if wait[0] != "ask":
            return
        try:
            reply = wait[1](self.now)
        except BaseException as error:  # noqa: BLE001 - goes to the strand that asked
            strand.wait, strand.resume = None, ("throw", error)
            return
        if isinstance(reply, Arrival):
            strand.wait, strand.resume = ("time", max(reply.at, self.now())), ("send", reply.reply)
        elif inspect.isawaitable(reply):
            if self.loop is None:
                reply.close() if inspect.iscoroutine(reply) else None
                strand.wait, strand.resume = None, ("throw", EnglishError(
                    "The listener answers only when waited for: run the program with run_async.", stage="run",
                    teach="model_fault"))
                return
            task = self.task(reply)
            self.pending[task] = strand
            strand.wait = ("pending", task)
        else:
            strand.wait, strand.resume = None, ("send", reply)

    def task(self, awaitable):
        try:
            task = asyncio.Task(awaitable, loop=self.loop, eager_start=True)
        except TypeError:
            task = asyncio.ensure_future(awaitable, loop=self.loop)
        task.add_done_callback(lambda done: done.cancelled() or done.exception())
        return task

    def answered(self, task):
        strand = self.pending.pop(task, None)
        if strand is None or strand.done:
            return
        strand.wait = None
        if task.cancelled():
            strand.resume = ("throw", EnglishError("The question was cancelled.", stage="run", recoverable=True,
                                                    teach="model_fault"))
        elif task.exception() is not None:
            strand.resume = ("throw", task.exception())
        else:
            strand.resume = ("send", task.result())

    def next_due(self):
        due = None
        for strand in self.strands:
            times = [limit.deadline for limit in strand.limits if limit.deadline is not None]
            if strand.wait is not None and strand.wait[0] == "time":
                times.append(strand.wait[1])
            if strand.wait is not None and times:
                soonest = min(times)
                due = soonest if due is None else min(due, soonest)
        return due

    def stuck(self):
        """Every strand waits for something that nothing left can bring (section 12.7, rule 3)."""
        waiting = [strand.wait[2] for strand in self.strands if strand.wait is not None and strand.wait[0] == "until"]
        listed = "\n".join(f"  line {line.number}: {line.text.strip()}" for line in waiting if line is not None)
        raise EnglishError("Nothing is left that could change anything, and every strand is waiting.", stage="run",
                           hint="Waiting:\n" + listed if listed else None, teach="stuck")

    def close(self):
        for strand in self.strands:
            strand.coro.close()
        self.strands = []
        self.pending = {}

    def drive(self, idle=False):
        """Carry the strands on until every one has finished; with `idle`, until none can go on now."""
        self.driving = True
        try:
            while self.strands:
                if self.world.ended:
                    self.close()
                    return
                strand = self.ready()
                if strand is not None:
                    self.go_on(strand)
                    continue
                if idle or self.keeps_going and self.next_due() is None:
                    return
                due = self.next_due()
                if due is None:
                    self.stuck()
                if self.simulated:
                    self.clock = max(self.clock, due)
                else:
                    time.sleep(max(0, due - self.now()))
        finally:
            self.driving = False

    async def drive_async(self, idle=False, until=None):
        """Carry the strands on, waiting for answers and for time to pass without holding up the
        host. With `until`, return once that strand has finished, if a library keeps the program
        going; otherwise once every strand has."""
        self.driving = True
        try:
            while self.strands:
                if self.world.ended:
                    self.close()
                    return
                if until is not None and until.done and self.keeps_going:
                    return
                strand = self.ready()
                if strand is not None:
                    self.go_on(strand)
                    continue
                due = self.next_due()
                if due is None and not self.pending:
                    if not self.keeps_going:
                        self.stuck()
                    if until is not None and until.done:
                        return
                if due is not None and self.simulated and not self.pending:
                    self.clock = max(self.clock, due)
                    continue
                self.wake = self.loop.create_future()
                timeout = None if due is None or self.simulated else max(0, due - self.now())
                finished, _ = await asyncio.wait(list(self.pending) + [self.wake], timeout=timeout,
                                                 return_when=asyncio.FIRST_COMPLETED)
                for task in finished:
                    if task is not self.wake:
                        self.answered(task)
            if until is not None and until.failure is not None:
                raise until.failure
        finally:
            self.driving = False
            self.wake = None


# ------------------------------------------------------------------ files


def _reason(error):
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    if isinstance(error, UnicodeError):
        return "it isn't UTF-8 text"
    return str(error) or type(error).__name__


def read_file(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError) as error:
        raise EnglishError(f"I couldn't read the file {path}: {_reason(error)}.",
                           stage="run", recoverable=True, teach="file") from None


def write_file(path, text, append):
    try:
        with open(path, "a" if append else "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    except (OSError, ValueError) as error:
        raise EnglishError(f"I couldn't write to the file {path}: {_reason(error)}.",
                           stage="run", recoverable=True, teach="file") from None


def split_lines(text):
    """Lines split on any line break, without an empty last line."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return tuple(lines)


# ------------------------------------------------------------- reading values

_NUMBER = re.compile(r"-?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")  # digits 0 to 9 only


class Found(str):
    """What a pattern matched. Used as text, it is the text; its named parts are reached with 's."""
    removed = False


def found_in(text, match, parts):
    """The Found for a match (start, end, the places of its parts) of a pattern whose named parts are
    [(name, type)]. A part that matched nothing is nothing; a part "(number)" is read as a number."""
    start, end, places = match
    found = Found(text[start:end])
    found.parts = {}
    for k, (name, type_) in enumerate(parts):
        a, b = places[2 * k], places[2 * k + 1]
        part = None if a is None or b is None else text[a:b]
        found.parts[name] = Fraction(int(part)) if part is not None and type_.startswith("number") else part
    return found


def pattern_match(program, text, pos=0, anchored=False, at_end=False, reached=None):
    """The first match of a pattern in `text` from `pos`, as (start, end, the places of its parts),
    or None. `anchored` makes it start at `pos`, `at_end` makes it end where the text ends.

    The program is a list of steps made by the compiler (Compiler.pattern_program). It is run by a
    machine that follows every way at once, one character at a time, never going back over the text,
    and keeps the ways in the order the pattern prefers them: a match costs at most the text's length
    times the program's. `reached` keeps what follow() works out, for a search that goes on."""
    if program[0][0] == "text":
        return text_match(program[0][1], text, pos, anchored, at_end)
    size, found = len(text), None
    if reached is None:
        reached = {}
    current, seen = [], set()
    follow(program, reached, current, seen, 0, (pos,) + (None,) * program[-1][1], pos, size)
    for i in range(pos, size + 1):
        if found is None and not anchored and i > pos:
            follow(program, reached, current, seen, 0, (i,) + (None,) * program[-1][1], i, size)
        if not current and (anchored or found is not None):
            break
        following, seen = [], set()
        char = text[i] if i < size else None
        for at, places in current:
            step = program[at]
            kind = step[0]
            if kind == "match":
                if not at_end or i == size:
                    found = (places[0], i, places[1:])
                    break
                continue
            if char is not None and (char == step[1] if kind == "is" else step[1](char)):
                follow(program, reached, following, seen, at + 1, places, i + 1, size)
        current = following
    return found


def text_match(wanted, text, pos, anchored, at_end):
    """pattern_match for a pattern that is one quoted text."""
    if at_end:
        start = len(text) - len(wanted)
        fits = start >= pos and text.endswith(wanted) and (not anchored or start == pos)
    else:
        start = pos if anchored else text.find(wanted, pos)
        fits = start >= 0 and text.startswith(wanted, start)
    return (start, start + len(wanted), ()) if fits else None


def follow(program, reached, threads, seen, at, places, i, size):
    """Add to `threads` every step that reads a character, or matches, reachable from step `at`
    without reading one, in the order the pattern prefers them, unless an earlier way reached it."""
    key = (at, i == 0, i == size)
    steps = reached.get(key)
    if steps is None:
        steps = reached[key] = reachable(program, *key)
    for target, saves in steps:
        if target in seen:
            continue
        seen.add(target)
        if saves:
            marked = list(places)
            for part in saves:
                marked[part + 1] = i
            threads.append((target, tuple(marked)))
        else:
            threads.append((target, places))


def reachable(program, at, at_start, at_end):
    """[(step, the places it saves on the way)] for every step that reads a character, or matches,
    reachable from step `at` without reading one, in the order the pattern prefers them."""
    found, seen, stack = [], set(), [(at, ())]
    while stack:
        at, saves = stack.pop()
        if at in seen:
            continue
        seen.add(at)
        step = program[at]
        kind = step[0]
        if kind == "split":
            stack.append((step[2], saves))
            stack.append((step[1], saves))
        elif kind == "jump":
            stack.append((step[1], saves))
        elif kind == "save":
            stack.append((at + 1, saves + (step[1],)))
        elif kind == "start":
            if at_start:
                stack.append((at + 1, saves))
        elif kind == "end":
            if at_end:
                stack.append((at + 1, saves))
        else:
            found.append((at, saves))
    return found


def pattern_matches(program, text):
    """Every match of a pattern in `text`, left to right, none overlapping."""
    found, pos, reached = [], 0, {}
    while pos <= len(text):
        match = pattern_match(program, text, pos, reached=reached)
        if match is None:
            break
        found.append(match)
        pos = match[1] if match[1] > match[0] else match[1] + 1
    return found


def pattern_replaced(program, text, replacement):
    """`text` with each match of a pattern replaced by replacement(match)."""
    pieces, last = [], 0
    for match in pattern_matches(program, text):
        pieces.append(text[last:match[0]])
        pieces.append(replacement(match))
        last = match[1]
    return "".join(pieces) + text[last:]


def is_capital(char):
    return char.isalpha() and char.isupper()


def is_small(char):
    return char.isalpha() and char.islower()


def read_number(text):
    """A number written the way the language writes them, or None."""
    text = text.strip()
    if not _NUMBER.fullmatch(text):
        return None
    try:
        return Fraction(text.replace(",", ""))
    except ValueError:  # more digits than Python will convert
        return None


def read_reply(text, type_):
    """A reply read as `type_`, or None if it can't be. Text is kept as typed."""
    if type_ == "text":
        return text.rstrip("\r\n")
    text = text.strip()
    if type_ == "yes or no":
        low = text.lower()
        if low in ("yes", "y"):
            return True
        if low in ("no", "n"):
            return False
        return None
    if type_ == "money":
        negative = text.startswith("-")
        rest = text[1:].strip() if negative else text
        if rest.startswith("$"):
            rest = rest[1:]
        if rest.startswith("-"):
            return None
        value = read_number(rest)
        if value is None:
            return None
        return -value if negative else value
    if type_ == "percent":
        if not text.endswith("%"):
            return None
        value = read_number(text[:-1])
        return None if value is None else value / 100
    return read_number(text)


# ------------------------------------------------------------- asking a model
#
# "Ask the model" and "Judge" (section 7.8). What is asked is handed to whoever
# listens (World.model, World.judge); what comes back is read and checked here.

@dataclass(frozen=True)
class ImageState:
    """A local image explicitly supplied as the subject of a model question."""
    format: str
    data: bytes = field(repr=False)
    name: str = field(compare=False)

    def __str__(self):
        return self.name

    def fingerprint(self):
        return {"image": self.format, "sha256": hashlib.sha256(self.data).hexdigest()}


def read_image(path):
    limit = 16 * 1024 * 1024
    try:
        with open(path, "rb") as handle:
            data = handle.read(limit + 1)
    except (ValueError, OSError) as error:
        raise EnglishError(f'I could not read the image file "{path}": {error}.', stage="run",
                           recoverable=True, teach="file") from None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpeg"
    else:
        kind = None
    if kind is None or len(data) > limit:
        raise EnglishError(f'The image file "{path}" must be a PNG or JPEG of at most 16 MiB.', stage="run",
                           recoverable=True, teach="file")
    return ImageState(kind, data, os.path.basename(path))


ITEM_PLURALS = {"number": "numbers", "money": "money", "text": "text", "percent": "percentages"}


def expected(shape):
    """What a reply of `shape` has to be, in words: 'a number, such as 7 or 2.5'."""
    kind = shape["type"]
    if shape.get("pattern"):
        said_as = "text that looks like " + shape["pattern"]
    elif kind == "choice":
        words = shape["choices"]
        said_as = "one of " + ", ".join(words[:-1]) + " or " + words[-1]
    elif kind == "list":
        said_as = f"a list of {ITEM_PLURALS[shape['items']]}, one item to a line"
    elif kind == "json":
        said_as = f"JSON matching {shape.get('describe', 'the expected structure')}"
    else:
        said_as = {
            "text": "text", "number": "a number, such as 7 or 2.5",
            "money": "an amount of money, such as $5 or $2.50", "percent": "a percentage, such as 10%",
            "yes or no": "yes or no",
        }[kind]
    if shape["optional"]:
        said_as += ', or "nothing"'
    return said_as


def shortened(text, most=60):
    """A reply as a message quotes it: on one line, and cut short after `most` letters."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most].rstrip() + "..."


def read_model_reply(text, shape):
    """A model's reply read as `shape` (see World.model): (True, the value), or (False, the
    part that could not be read). Each value is read by read_reply, as a person's reply is.
    A list is one item to a line; blank lines are passed over."""
    if shape["optional"] and text.strip().lower() == "nothing":
        return True, None
    kind = shape["type"]
    if kind == "json":
        raw = text.strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if len(lines) >= 2 and lines[-1].strip().startswith("```"):
                raw = "\n".join(lines[1:-1]).strip()
        value = from_json_text(raw, shape["spec"], shape.get("defs"))
        return (False, text) if value is None else (True, value)
    if kind == "choice":
        wanted = " ".join(text.split()).lower()
        for choice in shape["choices"]:
            if choice.lower() == wanted:
                return True, choice
        return False, text
    if kind == "list":
        items = []
        for line in split_lines(text):
            if not line.strip():
                continue
            value = read_reply(line, shape["items"])
            if value is None:
                return False, line
            items.append(value)
        return True, tuple(items)
    value = read_reply(text, kind)
    return (False, text) if value is None else (True, value)


def read_match(text, optional, program, parts):
    """A reply read as a pattern: (True, the match, or nothing for "nothing" when it may be), or
    (False, the reply). The whole reply must match, once spaces and line breaks at its ends are gone."""
    text = text.strip(" \t\r\n")
    if optional and text.lower() == "nothing":
        return True, None
    match = pattern_match(program, text, 0, True, True)
    return (False, text) if match is None else (True, found_in(text, match, parts))


def chance_of(value):
    """A probability a judge gave, as an exact fraction from 0 to 1, or None if it is not one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, Fraction)):
        chance = Fraction(value)
    elif isinstance(value, float) and math.isfinite(value):
        chance = Fraction(repr(value))  # the shortest form, so 0.1 is exactly 1/10
    else:
        return None
    return chance if 0 <= chance <= 1 else None


def verdict_of(result, choices):
    """{choice: chance} from a judge's answer, or None unless it gives one chance from 0
    to 1 to each of the choices and to nothing else. A choice is matched as a reply is."""
    if not isinstance(result, dict):
        return None
    by_word = {choice.lower(): choice for choice in choices}
    found = {}
    for key, value in result.items():
        choice = by_word.get(" ".join(key.split()).lower()) if isinstance(key, str) else None
        chance = chance_of(value)
        if choice is None or choice in found or chance is None:
            return None
        found[choice] = chance
    return found if len(found) == len(choices) else None


def said(value, type_):
    """A value as "Say" says it; a list as the language writes one ("a list of 3, 8 and 5")."""
    if value is None:
        return "nothing"
    type_ = type_.rstrip("?")
    if type_.startswith("list of "):
        items = [said(item, type_[len("list of "):]) for item in value]
        return "a list of " + join(items) if items else "an empty list"
    return fmt(value, type_)


def thing_state(thing, word, fields):
    """A thing written out for a model: "<kind> called <name>", then one "property: value"
    to a line, in the order the kind lists them (section 7.8)."""
    thing = alive(thing)
    lines = [f"{word} called {thing.name}"]
    lines += [f"{name}: {said(thing.fields.get(name), type_)}" for name, type_ in fields]
    return "\n".join(lines)


def value_state(value, type_="", label=None):
    """Render any value (record, tagged union, map, set, list, date, scalar) for a model."""
    if value is None:
        return "nothing"
    if isinstance(value, RecordValue):
        heading = label or value.kind
        lines = [heading]
        lines += [f"{k}: {fmt(v, '')}" for k, v in value.fields]
        return "\n".join(lines)
    if isinstance(value, TaggedValue):
        if not value.fields:
            return f"{label}: {value.tag}" if label else value.tag
        heading = f"{label}: {value.tag}" if label else value.tag
        lines = [heading]
        lines += [f"{k}: {fmt(v, '')}" for k, v in value.fields]
        return "\n".join(lines)
    if isinstance(value, ESMap):
        if not value.pairs:
            return "an empty map"
        return "\n".join(f"{fmt(k, '')}: {fmt(v, '')}" for k, v in value.pairs)
    if isinstance(value, ESSet):
        if not value.items:
            return "an empty set"
        return ", ".join(fmt(item, "") for item in value.items)
    if isinstance(value, tuple):
        if not value:
            return "an empty list"
        inner = type_[len("list of "):] if type_.startswith("list of ") else ""
        return ", ".join(said(item, inner) for item in value)
    return said(value, type_)


# -------------------------------------------------------------- formatting


def fmt(value, type_):
    """Render a value the way a person would write it."""
    if value is None:
        return "nothing"
    type_ = type_.rstrip("?")  # "money?" is money that turned out to be there
    if type_ == "money":
        cents = scaled(value, 2)
        sign = "-" if cents < 0 else ""
        dollars, rest = divmod(abs(cents), 100)
        return f"{sign}${dollars:,}" + (f".{rest:02d}" if rest else "")
    if type_ == "number":
        return _number(value)
    if type_ == "percent":
        return _number(Fraction(value) * 100) + "%"
    if type_ in ("truth", "yes or no") or (not type_ and isinstance(value, bool)):
        return "yes" if value else "no"
    if not type_ and isinstance(value, Fraction):
        return _number(value)
    if type_ == "time":
        return said_time(value)
    if type_ == "date" or isinstance(value, _Date):
        return value.isoformat()
    if isinstance(value, RecordValue):
        parts = [f"{k} is {fmt(v, '')}" for k, v in value.fields]
        return f"{value.kind} ({', '.join(parts)})"
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        parts = [f"{k} is {fmt(v, '')}" for k, v in value.fields]
        return f"{value.tag} ({', '.join(parts)})"
    if isinstance(value, ESMap):
        parts = [f"{fmt(k, '')}: {fmt(v, '')}" for k, v in value.pairs]
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, ESSet):
        return ", ".join(fmt(item, "") for item in value.items)
    if isinstance(value, Thing):
        return value.name
    return str(value)


def scaled(value, places):
    """The value times 10 ** places, rounded to a whole number on the exact fraction:
    a half is rounded away from zero. Never through a float."""
    n = Fraction(value) * 10 ** places
    whole = (abs(n.numerator) * 2 + n.denominator) // (2 * n.denominator)  # floor(|n| + 1/2)
    return -whole if n < 0 else whole


def _number(value):
    """A number to at most four places, rounded exactly; never "-0"."""
    value = Fraction(value)
    if value.denominator == 1:
        return f"{value.numerator:,}"
    n = scaled(value, 4)
    sign = "-" if n < 0 else ""
    whole, rest = divmod(abs(n), 10_000)
    return f"{sign}{whole:,}" + f".{rest:04d}".rstrip("0").rstrip(".")


# ------------------------------------------------------------- arithmetic

PLACES = 12  # how many decimal places a power or a root that does not come out exactly is worked out to


def _problem(message, hint=None, teach="rounding"):
    return EnglishError(message, stage="run", recoverable=True, hint=hint, teach=teach)


def remainder(value, divisor):
    """What is left after taking away the divisor as many whole times as it goes,
    rounding down: it has the sign of the divisor (or is 0), so the remainder of
    -7 divided by 2 is 1, and of 7 divided by -2 is -1."""
    if divisor == 0:
        raise _problem("I can't divide by zero, so there is no remainder.", teach="zero")
    return value - divisor * (Fraction(value) / divisor).__floor__()


def rounded(value, step, how):
    """The value rounded to a whole number of steps: "nearest" (a half away from
    zero), "up" or "down" (towards more and towards less)."""
    if step <= 0:
        raise _problem(f"A value is rounded to the nearest step of more than nothing, not {_plain(step)}.",
                       teach="rounding")
    count = Fraction(value) / step
    if how == "up":
        whole = -((-count).__floor__())
    elif how == "down":
        whole = count.__floor__()
    else:
        whole = (abs(count.numerator) * 2 + count.denominator) // (2 * count.denominator)
        whole = -whole if count < 0 else whole
    return whole * step


def _plain(value):
    return _number(value)


def _root(n, k):
    """The whole k-th root of the whole number n >= 0, rounded down."""
    if n < 2:
        return n
    x = 1 << ((n.bit_length() + k - 1) // k)  # more than the root
    while True:
        y = ((k - 1) * x + n // x ** (k - 1)) // k
        if y >= x:
            return x
        x = y


def _to_places(value, k):
    """The k-th root of the fraction `value` >= 0, exactly if it is a fraction, else to PLACES places,
    a half rounded away from zero."""
    value = Fraction(value)
    p, q = value.numerator, value.denominator
    rp, rq = _root(p, k), _root(q, k)
    if rp ** k == p and rq ** k == q:
        return Fraction(rp, rq)
    scale = 10 ** (PLACES + 1)
    tenfold = _root(p * scale ** k // q, k)  # the root times 10 ** (PLACES + 1), rounded down
    return Fraction((tenfold + 5) // 10, 10 ** PLACES)


def square_root(value):
    if value < 0:
        raise _problem(f"A negative number, {_plain(value)}, has no square root.", teach="rounding")
    return _to_places(value, 2)


def power(base, exponent):
    """The base raised to the power: exact for a whole exponent; otherwise worked out
    to PLACES decimal places from the exact fractions, never through a float."""
    base, exponent = Fraction(base), Fraction(exponent)
    if exponent.denominator == 1:
        if base == 0 and exponent < 0:
            raise _problem("Nothing raised to a negative power: that would divide by zero.", teach="zero")
        return base ** int(exponent)
    if base < 0:
        raise _problem(f"A negative number, {_plain(base)}, can't be raised to a power that is not whole.",
                       teach="rounding")
    if base == 0:
        if exponent < 0:
            raise _problem("Nothing raised to a negative power: that would divide by zero.", teach="zero")
        return Fraction(0)
    whole = base ** abs(exponent.numerator)  # then the root, then turned over if the power is negative
    root = _to_places(whole, exponent.denominator) if exponent > 0 else _to_places(1 / whole, exponent.denominator)
    return root


def _hash_key(value):
    if isinstance(value, Thing):
        return ("thing", id(value))
    if isinstance(value, tuple):
        return ("tuple", tuple(_hash_key(item) for item in value))
    if isinstance(value, RecordValue):
        return ("record", value.kind, tuple((k, _hash_key(v)) for k, v in value.fields))
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        return ("tagged", value.tag, tuple((k, _hash_key(v)) for k, v in value.fields))
    if isinstance(value, ESSet):
        return ("set", frozenset(_hash_key(item) for item in value.items))
    if isinstance(value, ESMap):
        return ("map", tuple((_hash_key(k), _hash_key(v)) for k, v in value.pairs))
    return value


class ESMap:
    __slots__ = ("pairs", "_index")

    def __init__(self, pairs=()):
        seen = {}
        ordered = []
        for k, v in pairs:
            hk = _hash_key(k)
            if hk in seen:
                idx = seen[hk]
                ordered[idx] = (k, v)
            else:
                seen[hk] = len(ordered)
                ordered.append((k, v))
        self.pairs = tuple(ordered)
        self._index = {hk: v for hk, (_, v) in zip(seen.keys(), ordered)}

    def get(self, key):
        return self._index.get(_hash_key(key), None)

    def __contains__(self, key):
        return _hash_key(key) in self._index

    def __len__(self):
        return len(self.pairs)

    def keys(self):
        return tuple(k for k, _ in self.pairs)

    def values(self):
        return tuple(v for _, v in self.pairs)

    def with_entry(self, key, value):
        return ESMap(self.pairs + ((key, value),))

    def without_entry(self, key):
        hk = _hash_key(key)
        if hk not in self._index:
            return self
        return ESMap(tuple((k, v) for k, v in self.pairs if _hash_key(k) != hk))

    def without_thing(self, thing):
        changed = False
        kept = []
        for k, v in self.pairs:
            if k is thing or v is thing:
                changed = True
                continue
            kept.append((k, v))
        return ESMap(tuple(kept)) if changed else self

    def __eq__(self, other):
        if not isinstance(other, ESMap):
            return False
        if len(self.pairs) != len(other.pairs):
            return False
        return self._index == other._index

    def __repr__(self):
        return f"ESMap({list(self.pairs)!r})"


class ESSet:
    __slots__ = ("items", "_seen")

    def __init__(self, items=()):
        seen = set()
        ordered = []
        for item in items:
            hk = _hash_key(item)
            if hk not in seen:
                seen.add(hk)
                ordered.append(item)
        self.items = tuple(ordered)
        self._seen = frozenset(seen)

    def __contains__(self, item):
        return _hash_key(item) in self._seen

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def with_item(self, item):
        if _hash_key(item) in self._seen:
            return self
        return ESSet(self.items + (item,))

    def without_item(self, item):
        hk = _hash_key(item)
        if hk not in self._seen:
            return self
        return ESSet(tuple(x for x in self.items if _hash_key(x) != hk))

    def without_thing(self, thing):
        if _hash_key(thing) not in self._seen:
            return self
        return ESSet(tuple(x for x in self.items if x is not thing))

    def __eq__(self, other):
        if not isinstance(other, ESSet):
            return False
        return self._seen == other._seen

    def __repr__(self):
        return f"ESSet({list(self.items)!r})"


class TaggedValue:
    __slots__ = ("tag", "fields", "_map")

    def __init__(self, tag, fields=()):
        self.tag = str(tag)
        self.fields = tuple(fields)
        self._map = dict(self.fields)

    def field(self, name):
        return self._map[name]

    def __eq__(self, other):
        if isinstance(other, TaggedValue):
            return self.tag == other.tag and self._map == other._map
        if isinstance(other, str) and not self.fields:
            return self.tag == other
        return False

    def __hash__(self):
        if not self.fields:
            return hash(self.tag)
        return hash((self.tag, tuple((k, _hash_key(v)) for k, v in self.fields)))

    def __str__(self):
        return self.tag

    def __repr__(self):
        return f"TaggedValue({self.tag!r}, {list(self.fields)!r})"


class RecordValue:
    __slots__ = ("kind", "fields", "_map")

    def __init__(self, kind, fields=()):
        self.kind = str(kind)
        self.fields = tuple(fields)
        self._map = dict(self.fields)

    def field(self, name):
        return self._map[name]

    def copy_with(self, updates):
        return RecordValue(self.kind, tuple((k, updates[k] if k in updates else v) for k, v in self.fields))

    def __eq__(self, other):
        return isinstance(other, RecordValue) and self.kind == other.kind and self._map == other._map

    def __hash__(self):
        return hash((self.kind, tuple((k, _hash_key(v)) for k, v in self.fields)))

    def __str__(self):
        return fmt(self, "")

    def __repr__(self):
        return f"RecordValue({self.kind!r}, {list(self.fields)!r})"


EMPTY_MAP = ESMap()
EMPTY_SET = ESSet()

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def parse_date(text):
    raw = str(text).strip()
    if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return _Date.fromisoformat(raw)
    except ValueError:
        return None


def today_date(world=None):
    if world is not None and getattr(world, "today_override", None) is not None:
        return world.today_override
    return _Date.today()


def date_add_days(value, days):
    frac = Fraction(days)
    if frac.denominator != 1:
        raise _problem("A date shifts by a whole number of days.", teach="types")
    return value + _TimeDelta(days=int(frac))


def date_diff_days(start, end):
    return Fraction((end - start).days)


def date_weekday(value):
    return _WEEKDAYS[value.weekday()]


def clamp_value(value, low, high, type_=""):
    if low > high:
        raise _problem(f"The lower bound ({fmt(low, type_)}) is more than the upper bound ({fmt(high, type_)}).", teach="rounding")
    if value < low:
        return low
    if value > high:
        return high
    return value


def unique_items(items):
    seen = set()
    out = []
    for item in items:
        hk = _hash_key(item)
        if hk not in seen:
            seen.add(hk)
            out.append(item)
    return tuple(out)


def _to_json_obj(value, type_="", seen=None, spec=None, defs=None):
    if value is None:
        return None
    if isinstance(spec, tuple) and spec[0] == "ref" and defs is not None:
        spec = defs.get(spec[1])
    if isinstance(spec, tuple) and spec[0] == "opt":
        spec = spec[1]
        if isinstance(spec, tuple) and spec[0] == "ref" and defs is not None:
            spec = defs.get(spec[1])
    base = spec[0] if (isinstance(spec, tuple) and len(spec) == 1 and isinstance(spec[0], str)) else type_.rstrip("?")
    if base in ("yes or no", "truth") or isinstance(value, bool):
        return bool(value)
    if base in ("number", "money", "percent") or isinstance(value, (int, Fraction)):
        frac = Fraction(value)
        if base == "money":
            return float(scaled(frac, 2)) / 100.0
        return int(frac.numerator) if frac.denominator == 1 else float(frac)
    if base == "date" or isinstance(value, _Date):
        return value.isoformat()
    if isinstance(value, RecordValue):
        fspecs = dict(spec[2]) if (isinstance(spec, tuple) and spec[0] == "record") else {}
        return {k: _to_json_obj(v, seen=seen, spec=fspecs.get(k), defs=defs) for k, v in value.fields}
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        vspecs = {}
        if isinstance(spec, tuple) and spec[0] == "union":
            vspecs = dict(spec[2].get(value.tag, ()))
        return {"variant": value.tag, **{k: _to_json_obj(v, seen=seen, spec=vspecs.get(k), defs=defs) for k, v in value.fields}}
    if isinstance(value, ESMap):
        val_spec = spec[2] if (isinstance(spec, tuple) and spec[0] == "map") else None
        def json_key(k):
            if isinstance(k, Thing):
                return k.name
            if isinstance(k, _Date):
                return k.isoformat()
            if isinstance(k, (int, Fraction)) and not isinstance(k, bool):
                frac = Fraction(k)
                return str(frac.numerator) if frac.denominator == 1 else str(float(frac))
            return str(k)
        return {json_key(k): _to_json_obj(v, seen=seen, spec=val_spec, defs=defs) for k, v in value.pairs}
    if isinstance(value, ESSet):
        elem_spec = spec[1] if (isinstance(spec, tuple) and spec[0] == "set") else None
        return [_to_json_obj(item, seen=seen, spec=elem_spec, defs=defs) for item in value.items]
    if isinstance(value, tuple):
        elem_spec = spec[1] if (isinstance(spec, tuple) and spec[0] == "list") else None
        return [_to_json_obj(item, seen=seen, spec=elem_spec, defs=defs) for item in value]
    if isinstance(value, Thing):
        active = set() if seen is None else seen
        tid = id(value)
        if tid in active:
            raise _problem(f"{value.name} points back to itself, so it can't be turned into JSON.", teach="types")
        active.add(tid)
        try:
            return {"name": value.name, **{k: _to_json_obj(v, seen=active) for k, v in value.fields.items()}}
        finally:
            active.discard(tid)
    return str(value)


def to_json_text(value, type_="", spec=None, defs=None):
    return _json.dumps(_to_json_obj(value, type_, spec=spec, defs=defs), ensure_ascii=False)


def _norm_field_key(name):
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _lookup_json_field(obj, field_name):
    if field_name in obj:
        return obj[field_name]
    target = _norm_field_key(field_name)
    for key, val in obj.items():
        if _norm_field_key(key) == target:
            return val
    return _MISSING_JSON


def _from_json_typed(obj, spec, defs=None, depth=0):
    if depth > 64:
        return _MISSING_JSON
    kind = spec[0]
    if kind == "ref":
        if defs is None or spec[1] not in defs:
            return _MISSING_JSON
        return _from_json_typed(obj, defs[spec[1]], defs, depth + 1)
    if kind == "opt":
        if obj is None:
            return None
        return _from_json_typed(obj, spec[1], defs, depth)
    if obj is None:
        return _MISSING_JSON
    if kind == "text":
        return obj if isinstance(obj, str) else _MISSING_JSON
    if kind == "yes or no":
        return obj if isinstance(obj, bool) else _MISSING_JSON
    if kind == "percent":
        if isinstance(obj, str):
            raw = obj.strip()
            if raw.endswith("%"):
                try:
                    return Fraction(raw[:-1].replace(",", "").strip()) / 100
                except ValueError:
                    return _MISSING_JSON
            return _MISSING_JSON
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "money":
        if isinstance(obj, str):
            raw = obj.strip()
            if raw.startswith("$") or raw.startswith("-$"):
                sign = -1 if raw.startswith("-") else 1
                num = raw.lstrip("-").lstrip("$").replace(",", "").strip()
                try:
                    return sign * Fraction(num)
                except ValueError:
                    return _MISSING_JSON
            return _MISSING_JSON
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "number":
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "date":
        if not isinstance(obj, str):
            return _MISSING_JSON
        parsed = parse_date(obj)
        return parsed if parsed is not None else _MISSING_JSON
    if kind == "choice":
        allowed = spec[1]
        if isinstance(obj, str) and obj in allowed:
            return obj
        return _MISSING_JSON
    if kind == "record":
        if not isinstance(obj, dict):
            return _MISSING_JSON
        rec_name, fields = spec[1], spec[2]
        out = []
        for fname, fspec in fields:
            raw = _lookup_json_field(obj, fname)
            if raw is _MISSING_JSON:
                if fspec[0] == "opt":
                    out.append((fname, None))
                    continue
                return _MISSING_JSON
            val = _from_json_typed(raw, fspec, defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append((fname, val))
        return RecordValue(rec_name, out)
    if kind == "union":
        variants = spec[2]
        if isinstance(obj, str):
            if obj in variants and not variants[obj]:
                return TaggedValue(obj, ())
            return _MISSING_JSON
        if not isinstance(obj, dict):
            return _MISSING_JSON
        tag = obj.get("variant")
        if not isinstance(tag, str) or tag not in variants:
            return _MISSING_JSON
        vfields = variants[tag]
        if not vfields:
            return TaggedValue(tag, ())
        out = []
        for fname, fspec in vfields:
            raw = _lookup_json_field(obj, fname)
            if raw is _MISSING_JSON:
                if fspec[0] == "opt":
                    out.append((fname, None))
                    continue
                return _MISSING_JSON
            val = _from_json_typed(raw, fspec, defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append((fname, val))
        return TaggedValue(tag, out)
    if kind == "list":
        if not isinstance(obj, list):
            return _MISSING_JSON
        out = []
        for item in obj:
            val = _from_json_typed(item, spec[1], defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append(val)
        return tuple(out)
    if kind == "set":
        if not isinstance(obj, list):
            return _MISSING_JSON
        out = []
        for item in obj:
            val = _from_json_typed(item, spec[1], defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append(val)
        return ESSet(out)
    if kind == "map":
        if not isinstance(obj, dict):
            return _MISSING_JSON
        pairs = []
        key_spec, val_spec = spec[1], spec[2]
        for rk, rv in obj.items():
            if key_spec[0] == "text":
                k = rk
            elif key_spec[0] in ("number", "money", "percent"):
                try:
                    k = Fraction(rk)
                except ValueError:
                    return _MISSING_JSON
            elif key_spec[0] == "date":
                k = parse_date(rk)
                if k is None:
                    return _MISSING_JSON
            elif key_spec[0] == "choice":
                if rk not in key_spec[1]:
                    return _MISSING_JSON
                k = rk
            else:
                return _MISSING_JSON
            v = _from_json_typed(rv, val_spec, defs, depth + 1)
            if v is _MISSING_JSON:
                return _MISSING_JSON
            pairs.append((k, v))
        return ESMap(pairs)
    return _MISSING_JSON


_MISSING_JSON = object()


def from_json_text(text, spec, defs=None):
    try:
        parsed = _json.loads(str(text))
    except (ValueError, TypeError, RecursionError):
        return None
    result = _from_json_typed(parsed, spec, defs, 0)
    return None if result is _MISSING_JSON else result
