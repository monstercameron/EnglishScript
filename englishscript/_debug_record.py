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
    held: object = None


@dataclass
class Strand:
    open: list = field(default_factory=list)
    within: list = field(default_factory=list)
    leaf: int | None = None
    imagining: bool = False
    branch: tuple | None = None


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

    def strand_began(self, strand):
        self.strands[strand] = Strand(list(self.open), list(self.within), None, self.imagining)

    def race_branch(self, strand, line):
        self.strands[strand].branch = (*_place(line), sentence_on(line))

    def strand_resumes(self):
        self.look()

    def strand_resumed(self, strand):
        self.look(record=False)
        context = self.strands.setdefault(strand, Strand())
        self.turns.append((self.open, self.leaf, self.within, self.imagining, context))
        self.open, self.leaf, self.within, self.imagining = (
            context.open, context.leaf, context.within, context.imagining)

    def strand_pauses(self):
        self.look()

    def strand_paused(self):
        leaf, imagining = self.leaf, self.imagining
        self.open, self.leaf, self.within, self.imagining, context = self.turns.pop()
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

    def undoing(self):
        self.look()

    def undone(self, dropped=None):
        self.look("put back")
        if dropped is not None:
            self.hold_joined(dropped, None)

    def hold_joined(self, hold, parent):
        for change in self.changes:
            if change.held is hold:
                change.held = parent

    def hold_dropped(self, hold):
        if self.boundary is not None:
            return
        taken = {}
        for change in self.changes:
            if change.held is hold:
                taken[change.key] = (taken[change.key][0] if change.key in taken else change.before), change.after
                change.held = None
        current = self.current()
        self.changes += [Change(self.tick(), current, key, after, before, "put back")
                         for key, (before, after) in taken.items() if not _same(before, after)]
        self.look(record=False)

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
        if world is None or self.boundary is not None:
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
        if found:
            current = self.current()
            within = tuple(self.blocks.index(block) for block in self.within)
            self.changes += [Change(self.tick(), current, key, before, after, cause, within)
                             for key, before, after in found]
        if self.scanned > SCANS or len(self.changes) > 10 * self.limit:
            self.stop("the history it keeps is full")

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
    if compiler.timed or compiler.has_detached_work or compiler.keeps_going:
        raise ValueError("This program waits, or does several things at once. Its steps can't be recorded one by one yet.")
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
    recorder = Recorder(limit, stops)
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
                     error, compiler)
