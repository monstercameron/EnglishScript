from __future__ import annotations

import sys
from dataclasses import dataclass, field

from . import _examples
from ._reduce_worker import _Guard
from .lexer import EnglishError, sentence_on
from .runtime import RECURSION_LIMIT, Thing

HISTORY = 20_000
SCANS = 20_000_000
_MISSING = object()


@dataclass
class Change:
    at: int
    sentence: int | None
    key: tuple
    before: object
    after: object
    cause: str = "sentence"
    within: tuple = ()
    labels: tuple = ()


@dataclass(frozen=True)
class Label:
    kind: str
    value: object
    sentence: int | None


@dataclass
class Strand:
    open: list = field(default_factory=list)
    within: list = field(default_factory=list)
    leaf: int | None = None
    imagining: bool = False
    branch: tuple | None = None
    holds: list = field(default_factory=list)
    own: int = 0
    labels: list = field(default_factory=list)


@dataclass
class Stopped:
    at: int
    branch: tuple
    waiting: int | None
    by: tuple | None
    sentence: int | None


@dataclass
class Block:
    imagined: bool
    sentence: int | None
    began: int
    put_back: int | None = None
    by: int | None = None
    held: bool = False
    kept_at: int | None = None
    into: object = None


def settled(block):
    while block.into is not None:
        block = block.into
    return block


@dataclass
class Sentence:
    index: int
    at: int
    file: str | None
    line: int
    text: str
    parent: int | None
    calls: int
    reactions: int
    cause: str | None = None
    names: dict = field(default_factory=dict)
    ended: int | None = None
    queued: list = field(default_factory=list)
    said: list = field(default_factory=list)
    examples: list = field(default_factory=list)
    answers: list = field(default_factory=list)
    problem: object = None
    imagined: bool = False
    level: int = 0


@dataclass
class Boundary:
    at: int
    reason: str
    sentence: int | None


class _Outside(_Guard):
    def __init__(self, recorder):
        super().__init__(".", False)
        self.recorder = recorder
        self.checking = True

    def _refuse(self, what):
        self.recorder.stop(f"it reaches something outside the program that is not recorded ({what})")
        super()._refuse(what)


_guards = []


def _guard(recorder):
    if not _guards:
        _guards.append(_Outside(recorder))
        sys.addaudithook(_guards[0])
    _guards[0].recorder = recorder
    return _guards[0]


class _Full(Exception):
    """Ends a run whose recording is full, when nothing after that is wanted."""


class Recorder:
    def __init__(self, limit=HISTORY, stops=False):
        self.limit, self.stops = limit, stops
        self.clock = 0
        self.scanned = 0
        self.sentences = []
        self.changes = []
        self.blocks = []
        self.boundary = None
        self.stopping = False
        self.open = []
        self.leaf = None
        self.within = []
        self.world = None
        self.imagining = False
        self.fields = {}
        self.marks = {}
        self.vars = {}
        self.things = {}
        self.tested = 0
        self.strands = {}
        self.turns = []
        self.stopped = []
        self.applying = False
        self.holds = []
        self.adjectives = {}
        self.truths = {}
        self.flips = []
        self.labels = []
        self.failures = {}

    def step_began(self, name):
        return self.label("step", name)

    def attempt_began(self, number):
        return self.label("attempt", number)

    def label(self, kind, value):
        self.look()
        label = Label(kind, value, self.current())
        marked = self.labels, len(self.labels), label
        self.labels.append(label)
        return marked

    def label_ended(self, marked):
        if marked is not None:
            self.look()
            del marked[0][marked[1]:]

    def attempt_failed(self, marked, error):
        if marked is not None:
            if self.boundary is None:
                self.failures[marked[2]] = error, None if error.line is None else _place(error.line)
            self.label_ended(marked)

    def strand_began(self, strand):
        self.strands[strand] = Strand(list(self.open), list(self.within), None, self.imagining, None, list(self.holds),
                                      len(self.holds), list(self.labels))

    def race_branch(self, strand, line):
        context = self.strands[strand]
        context.branch = (*_place(line), sentence_on(line))
        context.holds.append(self.tentative())

    def tentative(self):
        block = Block(self.imagining, self.current(), self.tick(), held=True)
        self.blocks.append(block)
        return block

    def strand_resumes(self):
        self.look()

    def strand_resumed(self, strand):
        self.look(record=False)
        context = self.strands.setdefault(strand, Strand())
        self.turns.append((self.open, self.leaf, self.within, self.imagining, self.holds, self.labels, context))
        self.open, self.leaf, self.within, self.imagining, self.holds, self.labels = (
            context.open, context.leaf, context.within, context.imagining, context.holds, context.labels)

    def strand_pauses(self):
        self.look()

    def strand_paused(self):
        leaf, imagining = self.leaf, self.imagining
        self.open, self.leaf, self.within, self.imagining, self.holds, self.labels, context = self.turns.pop()
        context.leaf, context.imagining = leaf, imagining
        self.look(record=False)

    def strand_abandoned(self, strand):
        context = self.strands.get(strand)
        if context is None or context.branch is None or self.boundary is not None:
            return
        self.look()
        waiting = context.leaf if context.leaf is not None else context.open[-1] if context.open else None
        by = self.turns[-1][-1].branch if self.turns else None
        self.stopped.append(Stopped(self.tick(), context.branch, waiting, by, self.current()))

    def strand_dropped(self, strand):
        context = self.strands.get(strand)
        if context is not None:
            while len(context.holds) > context.own:
                self.settle(context.holds.pop(), "put back")

    def hold_began(self):
        self.look()
        self.holds.append(self.tentative())

    def hold_kept(self):
        self.applying = False
        self.look()
        if self.holds:
            block = self.holds.pop()
            if self.holds:
                block.into = self.holds[-1]
            else:
                self.settle(block, "kept")

    def hold_put_back(self):
        self.applying = False
        self.look(record=False)
        if self.holds:
            self.settle(self.holds.pop(), "put back")

    def settle(self, block, cause):
        if self.boundary is not None:
            return
        if cause == "kept":
            block.kept_at = self.tick()
        else:
            block.put_back, block.by = self.tick(), self.current()
        current = self.current()
        for log in (self.changes, self.flips):
            touched = {change.key: None for change in log
                       if any(settled(self.blocks[number]) is block for number in change.within)}
            final = {change.key: change.after for change in log if change.key in touched}
            log += [Change(self.tick(), current, key, final[key], self.value_of(key), cause)
                    for key in touched if not _same(final[key], self.value_of(key))]

    def undoing(self):
        self.look()

    def undone(self):
        self.look("put back")

    def committing(self):
        self.look()
        self.applying = True

    def committed(self):
        self.applying = False
        self.look(record=False)

    def value_of(self, key):
        if key[0] == "adjective":
            return self.truths.get(key, False)
        if key[0] == "variable":
            return self.vars.get(key[1], _MISSING)
        if key[0] == "thing":
            return key[1] in self.fields
        if key[0] == "field":
            return self.fields.get(key[1], {}).get(key[2], _MISSING)
        return key[2] in self.marks.get(key[1], ())

    def attach(self, world):
        self.world = world
        snapshot, imagined = world._snapshot, world.imagined

        def watched(env, extra_things=()):
            restore, states = snapshot(env, extra_things=extra_things)
            if self.boundary is not None:
                return restore, states
            self.look()
            block = Block(self.imagining, self.current(), self.tick())
            self.blocks.append(block)
            self.within.append(block)

            def put_back():
                self.look()
                restore()
                if self.boundary is None:
                    self.leave(block)
                    block.put_back, block.by = self.tick(), self.current()
                    self.look("put back")
            return put_back, states

        def tried(env, extra_things=()):
            before, self.imagining = self.imagining, True
            try:
                return imagined(env, extra_things=extra_things)
            finally:
                self.imagining = before
        world._snapshot, world.imagined, world.traced = watched, tried, self.heading

    def leave(self, block):
        if block in self.within:
            del self.within[self.within.index(block):]

    def tick(self):
        self.clock += 1
        return self.clock

    def current(self):
        if self.leaf is not None:
            return self.leaf
        return self.open[-1] if self.open else None

    def stop(self, reason):
        if self.boundary is None and not self.stopping:
            self.stopping = True
            self.look()
            self.boundary = Boundary(self.tick(), reason, self.current())
            if self.stops:
                raise _Full

    def look(self, cause="sentence", record=True):
        world = self.world
        if world is None or self.boundary is not None or self.applying:
            return
        seen = set()
        found = []
        for kind, items in list(world.things.items()):
            if kind.startswith("\0"):
                continue
            for thing in items:
                serial = thing.serial
                if serial in seen:
                    continue
                seen.add(serial)
                self.scanned += len(thing.fields) + 1
                old = self.fields.get(serial)
                if old is None:
                    self.things[serial] = (thing.name, thing.kind)
                    found.append((("thing", serial), False, True))
                    old = {}
                if old != thing.fields:
                    found += [(("field", serial, name), old.get(name, _MISSING), value)
                              for name, value in thing.fields.items()
                              if name not in old or not _same(old[name], value)]
                    self.fields[serial] = dict(thing.fields)
                elif serial not in self.fields:
                    self.fields[serial] = dict(thing.fields)
                marks = self.marks.get(serial, frozenset())
                if marks != thing.marks:
                    found += [(("mark", serial, mark), mark in marks, mark in thing.marks)
                              for mark in sorted(marks ^ thing.marks, key=str)]
                    self.marks[serial] = frozenset(thing.marks)
        for serial in [serial for serial in self.fields if serial not in seen]:
            found.append((("thing", serial), True, False))
            found += [(("field", serial, name), value, _MISSING) for name, value in self.fields.pop(serial).items()]
            found += [(("mark", serial, mark), True, False) for mark in sorted(self.marks.pop(serial, ()), key=str)]
        now = world.globals.vars
        self.scanned += len(now)
        if now != self.vars:
            for name in [*self.vars, *(name for name in now if name not in self.vars)]:
                before, after = self.vars.get(name, _MISSING), now.get(name, _MISSING)
                if not _same(before, after):
                    found.append((("variable", name), before, after))
            self.vars = dict(now)
        flipped = self.weigh() if found else []
        if found and record:
            current = self.current()
            within = tuple(self.blocks.index(block) for block in [*self.within, *self.holds])
            labels = tuple(self.labels)
            self.changes += [Change(self.tick(), current, key, before, after, cause, within, labels)
                             for key, before, after in found]
            self.flips += [Change(self.tick(), current, key, before, after, cause, within, labels)
                           for key, before, after in flipped]
        if self.scanned > SCANS or len(self.changes) > 10 * self.limit:
            self.stop("the history it keeps is full")

    def weigh(self):
        flipped = []
        for kind, items in list(self.world.things.items()):
            for thing in () if kind.startswith("\0") else items:
                for adjective in self.adjectives.get(thing.kind, ()):
                    self.scanned += 1
                    key = ("adjective", thing.serial, adjective.mark)
                    try:
                        now = bool(adjective.fn(self.world, thing))
                    except EnglishError:
                        continue
                    was = self.truths.get(key, _MISSING)
                    if was is not now:
                        self.truths[key] = now
                        if was is not _MISSING or now:
                            flipped.append((key, was, now))
        return flipped

    def names(self, env):
        found = {}
        while env is not None and env is not self.world.globals:
            for name, value in env.vars.items():
                found.setdefault(name, value)
            env = env.parent
        return found

    def begin(self, line, cause=None, env=None):
        if self.boundary is None and len(self.sentences) >= self.limit:
            self.stop(f"it keeps at most {self.limit:,} sentences of history")
        if self.boundary is not None:
            if self.stops:
                raise _Full
            return None
        self.look()
        world = self.world
        sentence = Sentence(
            len(self.sentences), self.tick(), *_place(line), sentence_on(line), self.open[-1] if self.open else None, world.depth,
            world.reacting + (cause is not None), cause, self.names(env) if env is not None else {},
            imagined=any(block.imagined for block in self.within), level=getattr(line, "level", 0))
        self.sentences.append(sentence)
        self.leaf = sentence.index
        return sentence

    def __call__(self, depth, file, line, sentence, cause):
        pass

    def heading(self, line, cause=None, cause_signal=None):
        if not line.library:
            self.begin(line, cause)

    def queued(self, due):
        if self.boundary is not None:
            return
        self.look()
        current = self.current()
        if current is not None:
            self.sentences[current].queued += [
                (self.tick(), reaction.text, thing.name, _place(reaction.line)[1] if reaction.line is not None else None)
                for thing, reaction in due]

    def carry_out(self, line, fn, env):
        sentence = None
        if not line.library:
            sentence = self.begin(line, env=env)
        depth, held = len(self.open), len(self.within)
        if sentence is not None:
            self.open.append(sentence.index)
            self.leaf = None
        try:
            fn(env)
        except EnglishError as error:
            if error.line is None:
                error.line = line
            if sentence is not None and self.boundary is None and not getattr(error, "_debug_seen", False):
                error._debug_seen = True
                sentence.problem = error
            raise
        finally:
            if sentence is not None:
                self.leaf = None
                self.look()
                if self.boundary is None:
                    sentence.ended = self.tick()
                    reached = self.world.testing or ()
                    sentence.examples += reached[self.tested:]
                    self.tested = len(reached)
                del self.open[depth:]
                del self.within[held:]

    async def carry_out_waiting(self, line, fn, env):
        sentence = None
        if not line.library:
            sentence = self.begin(line, env=env)
        mine, held = self.open, len(self.within)
        depth = len(mine)
        if sentence is not None:
            mine.append(sentence.index)
            self.leaf = None
        try:
            await fn(env)
        except EnglishError as error:
            if error.line is None:
                error.line = line
            if sentence is not None and self.boundary is None and not getattr(error, "_debug_seen", False):
                error._debug_seen = True
                sentence.problem = error
            raise
        finally:
            if sentence is not None and self.open is mine:
                self.leaf = None
                self.look()
                if self.boundary is None:
                    sentence.ended = self.tick()
                    reached = self.world.testing or ()
                    sentence.examples += reached[self.tested:]
                    self.tested = len(reached)
                del self.open[depth:]
                del self.within[held:]

    def say(self, text):
        current = self.current()
        if self.boundary is None and current is not None:
            self.sentences[current].said.append((self.tick(), str(text)))

    def answered(self, kind, question, answer, complaint):
        current = self.current()
        if self.boundary is None and current is not None:
            self.sentences[current].answers.append((self.tick(), kind, question, answer, complaint))


def _place(line):
    unit = getattr(line, "unit", None)
    origin = line.original_at(None) if line.source_map is not None else None
    return (unit.file if unit is not None and unit.kind == "chapter" else None), origin.line if origin else line.number


def _same(one, other):
    if one is other:
        return True
    if one is _MISSING or other is _MISSING or type(one) is not type(other):
        return False
    return not isinstance(one, Thing) and one == other


@dataclass
class Recording:
    sentences: list
    changes: list
    blocks: list
    boundary: Boundary | None
    things: dict
    results: tuple
    error: object
    compiler: object
    stopped: list = field(default_factory=list)
    flips: list = field(default_factory=list)
    failures: dict = field(default_factory=dict)


def reads_only_stored(adjective):
    effects = adjective.effects
    return not (adjective.stored or adjective.roles or adjective.call_deps or effects is None
                or effects.direct_reads_external or effects.direct_asks_user or effects.direct_waits
                or effects.called_workouts or effects.referenced_callables or effects.uses_opaque_verb
                or effects.uses_contract_dispatch)


def _listeners(recorder, path):
    if path is None:
        return {}
    from .models import Transcript
    transcript = Transcript(path)
    exchange = transcript._exchange

    def recorded(kind, question, state, request, listen, clock):
        try:
            answer = exchange(kind, question, state, request, listen, clock)
        except EnglishError as error:
            if error.message.startswith("Nothing was recorded for the question"):
                recorder.stop("the recorded answers have nothing for the question asked there")
            raise
        recorder.answered(kind, question, answer, request.get("complaint"))
        return answer
    transcript._exchange = recorded
    return {"model": transcript.model, "judge": transcript.judge, "judges": transcript.judges}


def record(program, example=None, *, seed=None, replay=None, limit=HISTORY, stops=False):
    from .compiler import Program
    compiler = program.compiler
    if compiler.keeps_going:
        raise ValueError("This program keeps going after its last sentence. Its steps can't be recorded one by one yet.")
    if getattr(compiler, "has_revisions", False):
        raise ValueError("This program rewrites its own verbs as it runs. Its steps can't be recorded one by one yet.")
    steps = program.steps
    if example is not None:
        scenarios = _examples.scenarios(compiler)
        names = {key[-1].casefold(): value for key, value in scenarios.items()}
        if example.casefold() not in names:
            known = ", ".join(f'"{key[-1]}"' for key in scenarios)
            raise ValueError(f'There is no example called "{example}". ' + (f"There are {known}." if known else "The program has none."))
        steps = [*steps, *names[example.casefold()]]
    recorder = Recorder(limit, stops or compiler.timed)
    recorder.adjectives = {
        name: tuple({adjective.mark: adjective for _, adjective in kind.adjectives.every()
                     if reads_only_stored(adjective)}.values())
        for name, kind in compiler.kinds.items()}
    listeners = _listeners(recorder, replay)
    guard = _guard(recorder)
    before = sys.getrecursionlimit()
    error = None
    sys.setrecursionlimit(max(before, 2 * RECURSION_LIMIT))
    guard.checking = False
    try:
        Program(steps, program.notes, compiler).run(
            out=recorder.say, err=lambda text: None, ask=lambda question: None, testing=True, simulated=True, seed=seed,
            trace=recorder, **listeners)
    except EnglishError as problem:
        error = problem
    except Exception:
        if recorder.boundary is None:
            raise
    finally:
        guard.checking = True
        sys.setrecursionlimit(before)
    recorder.leaf = None
    recorder.look()
    results = tuple((item.file, item.line, item.sentence, item.held, item.fact) for item in recorder.world.testing or ())
    return Recording(recorder.sentences, recorder.changes, recorder.blocks, recorder.boundary, recorder.things, results,
                     error, compiler, recorder.stopped, recorder.flips, recorder.failures)
