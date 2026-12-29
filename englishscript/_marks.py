"""Marks that travel with values, verbs and control, and the one place they meet real state."""

from contextlib import contextmanager
from dataclasses import dataclass, replace
from itertools import count
from operator import attrgetter

from .lexer import EnglishError


@dataclass(frozen=True)
class Marks:
    imagined: bool = False
    via: frozenset = frozenset()
    opinion: frozenset = frozenset()
    deps: frozenset = frozenset()
    outside: bool = False

    def __or__(self, other):
        if other is self or not (other.deps or other.via or other.opinion or other.imagined):
            return self
        if not (self.deps or self.via or self.opinion or self.imagined):
            return other
        if other.within(self):
            return self
        if self.within(other):
            return other
        return Marks(self.imagined | other.imagined, self.via | other.via,
                     self.opinion | other.opinion, self.deps | other.deps, self.outside | other.outside)

    def within(self, other):
        """Does the other already say all of this?"""
        return (self.deps <= other.deps and self.via <= other.via and self.opinion <= other.opinion
                and self.imagined <= other.imagined and self.outside <= other.outside)

    def __bool__(self):
        return bool(self.imagined or self.via or self.opinion or self.deps)

    @property
    def may_be_imagined(self):
        return self.imagined or bool(self.via)


class ByKind(dict):
    """What is kept by (kind, property) is found through a related kind too. Keys that name something else are
    kept as they are."""

    def __init__(self, related, entries=()):
        super().__init__(entries)
        self.related = related

    def copy(self):
        return ByKind(self.related, self)

    def has(self, key):
        """Is this very kind's property here?"""
        return dict.__contains__(self, key)

    def near(self, key):
        if dict.__contains__(self, key):
            return key
        asked = _property(key)
        if asked is None:
            return None
        for stored in dict.keys(self):
            found = _property(stored)
            if found is not None and found[::2] == asked[::2] and self.related(asked[1], found[1]):
                return stored
        return None

    def __contains__(self, key):
        return self.near(key) is not None

    def __missing__(self, key):
        found = self.near(key)
        if found is None:
            raise KeyError(key)
        return dict.__getitem__(self, found)

    def get(self, key, default=None):
        found = self.near(key)
        return default if found is None else dict.__getitem__(self, found)


def _property(key):
    """A key that names a kind's property, as (tag, kind, property)."""
    if not isinstance(key, tuple) or len(key) != 2:
        return None
    if key[0] == "field" and isinstance(key[1], tuple):
        return ("field", *key[1])
    return ("", *key) if isinstance(key[0], str) and isinstance(key[1], str) else None


NOT_AN_OPINION = "Set {} from something other than a model's or a judge's answer."
TO_REALITY = ('For example: "Adapt guess to reality and let the amount be the result where:", and under it what the '
              'result must meet, such as "the amount is at most 100." Then use the amount here.')


def to_reality(value):
    """The same with the name of `value`, if it has one."""
    named = value is not None and (value.target or (None,))[0] == "var"
    return TO_REALITY.replace("guess", value.text, 1) if named else TO_REALITY


CLEAN = Marks()
IMAGINED = Marks(imagined=True, outside=True)
IN_IMAGINATION = Marks(imagined=True)
"""Marks a value only because an "Imagine" block reads it: `outside` is for what was imagined in any case."""


class Summary:
    """What the body of a verb, worked-out value or definition reads, for those who use it."""

    numbers = count(1)

    def __init__(self):
        self.number = next(self.numbers)
        self.marks = CLEAN
        self.opinion = frozenset()
        self.stands_for = []
        self.timing = False
        self.said = None
        self.given = None
        self.times_given = 0
        self._failing = None

    def gives(self, marks):
        """The body answers here, for reasons and from values with these marks."""
        self.given = marks if self.given is None else self.given | marks
        self.times_given += 1

    def settle_given(self):
        """Once the body is read, its answer is imagined where what it gives is, not wherever it looked at a forecast."""
        if self.given is not None:
            self.marks = replace(self.marks, imagined=self.given.imagined, outside=self.given.outside, via=self.given.via)

    @property
    def failing(self):
        """What decides whether the body fails, which is less than all it reads."""
        if self._failing is None:
            self._failing = Summary()
            self._failing.timing = True
        return self._failing


def used(summary):
    return Marks(via=frozenset((summary,)))


def opinions(marks):
    """Whose opinions these are: those read directly, and those of the answers that came through them.

    Where a verb, worked-out value or definition came into it, only the integrity check's verdict on its
    answer counts: a body that reads an opinion, or is handed one, may still answer with something else."""
    callables = [summary for summary in marks.via if not summary.timing]
    if not callables:
        return sorted(marks.opinion)
    return sorted(set().union(*(each.opinion for summary in callables for each in (summary, *summary.stands_for))))


def comes_from_imagined(marks, known):
    """Once every body is compiled: is any of this imagined? `known` keeps the answers of one check."""
    if marks.imagined:
        return True
    new, waiting = set(), {summary for summary in marks.via if summary not in known}
    while waiting:
        new |= waiting
        found = frozenset().union(*(summary.marks.via for summary in waiting)) - new
        waiting = {summary for summary in found if summary not in known}
    if new:
        imagined = {summary for summary, answer in known.items() if answer}
        known.update(dict.fromkeys(new, False))
        marked = [summary for summary in new
                  if summary.marks.imagined or not imagined.isdisjoint(summary.marks.via)]
        users = {}
        if marked:
            for summary in new:
                for source in summary.marks.via:
                    users.setdefault(source, []).append(summary)
        while marked:
            summary = marked.pop()
            known[summary] = True
            marked.extend(user for user in users.get(summary, ()) if not known[user])
    return any(known[summary] for summary in marks.via)


def imagined_cause(marks):
    """The imagined value that decided when a sentence is done or whether it fails, and which sentence, if one did."""
    as_compiled = attrgetter("number")
    seen, waiting = set(), sorted(marks.via, key=as_compiled)
    while waiting:
        summary = waiting.pop(0)
        if summary in seen:
            continue
        seen.add(summary)
        if summary.said is not None:
            values, what = summary.said
            text = next((text for read, text in values if settled(read).imagined), None)
            if text is not None:
                return f"{text} decides {what}"
        waiting.extend(sorted(summary.marks.via, key=as_compiled))
    return None


def settled(marks):
    """The marks with those of every callable they came through, once all bodies are compiled."""
    seen, waiting = set(), list(marks.via)
    while waiting:
        summary = waiting.pop()
        if summary in seen:
            continue
        seen.add(summary)
        marks = marks | summary.marks
        waiting.extend(summary.marks.via)
    return marks


class MarkedValue:
    __slots__ = ()

    @property
    def imagined(self):
        return self.marks.imagined

    @imagined.setter
    def imagined(self, value):
        self.marks = self.marks | IMAGINED if value else unimagined(self.marks)

    def imagined_as(self, *sources):
        """Imagined just where one of these is, and from outside an "Imagine" just where one of them is."""
        every = [getattr(source, "marks", CLEAN) for source in sources]
        found = [marks for marks in every if marks.imagined]
        self.marks = unimagined(self.marks) if not found else self.marks | Marks(
            imagined=True, outside=any(marks.outside for marks in found))


def unimagined(marks):
    return replace(marks, imagined=False, outside=False, via=frozenset())


def _without(marks, places):
    return replace(marks, deps=marks.deps - places) if marks.deps & places else marks


class Frame:
    """What one sentence, block or expression has read, changed and left."""

    def __init__(self, marks):
        self.pc = marks
        self.marks = marks
        self.seen = marks
        self.left = CLEAN
        self.changed = False
        self.writes = set()
        self.confirmed = False
        self.line = None
        self.origin = {}
        self.hooked = False
        self.stopped = CLEAN
        self.catching = False
        self.caught = False
        self.may_fail = False
        self.superseded = frozenset()
        self.again = frozenset()
        self.touched = frozenset()

    def read(self, marks):
        self.again |= marks.deps & self.marks.deps
        if marks.deps and self.line is not None:
            for place in marks.deps - self.marks.deps:
                self.origin.setdefault(place, self.line)
        self.marks = self.marks | marks
        self.seen = self.seen | marks


class MarkFlow:
    def __init__(self):
        self.frames = []
        self.deferred = []
        self.claims = []
        self.after_reactions = []
        self.releasing = []

    @property
    def frame(self):
        return self.frames[-1] if self.frames else None

    @property
    def here(self):
        return self.frames[-1].marks if self.frames else CLEAN

    def read(self, marks):
        if self.frames:
            self.frames[-1].read(marks)

    def changed(self):
        if self.frames:
            self.frames[-1].changed = True

    def wrote(self, place):
        if self.frames:
            self.frames[-1].writes.add(place)

    def within_a_recorded_body(self):
        return any(frame.hooked for frame in self.frames)

    def caught(self):
        """Whether a failure here stays inside a "Try:" that handles every kind."""
        return any(frame.catching for frame in self.frames)

    def condition(self):
        """Why the sentence being compiled runs at all, without what it reads itself."""
        return next((frame.pc for frame in reversed(self.frames) if frame.line is not None), CLEAN)

    def origin_of(self, place):
        """The line of the outermost sentence that read this place, for a path that shows where a choice was made."""
        return next((frame.origin[place] for frame in self.frames if place in frame.origin), None)

    @contextmanager
    def under(self, marks):
        """Compile a block that happens at all only because of `marks`, which say why it runs."""
        self.open(self.here | marks).hooked = True
        try:
            yield
        finally:
            self.close_block()

    def here_left(self):
        """What decided that something was left early in the block being compiled, so far."""
        return self.frames[-1].left if self.frames else CLEAN

    def rests_only_on(self, marks):
        """What this sentence gives is imagined just where `marks` are. Everything else it saw stays."""
        if self.frames:
            frame = self.frames[-1]
            found = marks | frame.pc
            frame.seen = replace(frame.seen, imagined=found.imagined, outside=found.outside) | Marks(via=found.via)

    def may_fail(self):
        """Working out what is being read can fail."""
        if self.frames:
            self.frames[-1].may_fail = True

    def rests_on_all_seen(self):
        """What this sentence gives, and whether it goes through, is decided by everything in its block."""
        if self.frames:
            frame = self.frames[-1]
            frame.read(Marks(deps=(frame.seen.deps | frame.left.deps) - {("imagined",)}))

    def undone(self):
        """What was left early inside a block that only tries things out says nothing about what follows it."""
        if self.frames:
            self.frames[-1].left = CLEAN

    def open(self, marks):
        frame = Frame(marks)
        self.frames.append(frame)
        return frame

    def close_block(self):
        block = self.frames.pop()
        if self.frames:
            parent = self.frames[-1]
            parent.left = parent.left | block.left
            parent.stopped = parent.stopped | block.stopped
            parent.seen = parent.seen | block.seen
            parent.changed = parent.changed or block.changed
            parent.writes |= block.writes

    def close_sentence(self, leaves, failing=False):
        sentence = self.frames.pop()
        if not self.frames:
            return
        block = self.frames[-1]
        block.seen = block.seen | sentence.seen
        block.changed = block.changed or sentence.changed
        if not sentence.confirmed:
            block.writes |= sentence.writes
        if leaves is not None:
            left = sentence.left | (sentence.pc if leaves else CLEAN)
            if sentence.superseded:
                block.left = _without(block.left, sentence.superseded)
                block.marks = _without(block.marks, sentence.superseded)
            block.left = block.left | left
            block.stopped = block.stopped | sentence.stopped | (sentence.pc if leaves and not failing else CLEAN)
            block.read(left)

    @contextmanager
    def value(self):
        parent = self.frame
        frame = self.open(CLEAN)
        try:
            yield frame
        finally:
            self.frames.pop()
            if parent is not None:
                parent.read(frame.marks)
                parent.left = parent.left | frame.left
                parent.stopped = parent.stopped | frame.stopped
                parent.may_fail = parent.may_fail or frame.may_fail
                parent.touched |= frame.touched

    @contextmanager
    def aside(self):
        """Read without the sentence depending on it, as for what "Set" replaces, or a provider's own bodies."""
        frame = self.open(CLEAN)
        try:
            yield frame
        finally:
            self.frames.pop()

    @contextmanager
    def release(self, dimension):
        """A sentence that hands a value over, such as "Adapt" for imagination: nothing it reads stays imagined."""
        self.releasing.append(dimension)
        try:
            yield
        finally:
            self.releasing.pop()
        frame = self.frame
        frame.marks = unimagined(frame.marks)
        frame.seen = unimagined(frame.seen)

    def reads_target(self, read, replaced):
        """Take over what finding the target of a change read. `replaced` names the property whose old value the
        change throws away: reading it once is only how the sentence names it."""
        once = frozenset(place for place in read.marks.deps - read.again
                         if place[0] == "field" and place[2] == replaced)
        self.read(_without(read.marks, once))
        self.touches(read.touched)

    def touches(self, kinds):
        """Something of each of these kinds is used here, which fails once it has been removed."""
        if self.frames:
            self.frames[-1].touched |= frozenset(kinds)

    def confirm(self):
        """A named person stands behind this sentence, so an opinion in it releases here: it is not a claim."""
        if self.frames:
            self.frames[-1].confirmed = True

    def establishes(self, marks, line):
        """Remember that this sentence writes properties while it may hold an opinion."""
        frame = self.frame
        if frame.writes and not frame.confirmed and (marks.opinion or marks.via):
            fields_written = frozenset(place[1:3] for place in frame.writes if place[0] == "field")
            if fields_written:
                unnamed = frozenset(place[1:3] for place in frame.writes if place[0] == "generic")
                self.claims.append((marks, fields_written, unnamed, line))

    def check_claims(self, rules, is_subkind, stored, lint=None):
        """The sink for opinions, after the integrity check: a protected property, written from any opinion. A
        write that names no thing may reach a thing of a narrower kind, and that kind's rule with it."""
        for marks, writes, unnamed, line in self.claims:
            for kind, prop in sorted(writes):
                rule = rules.get((kind, prop))
                sources = rule and opinions(marks)
                if rule is None and (kind, prop) in unnamed:
                    rule = next((rule for (of, name), rule in rules.items() if name == prop and is_subkind(of, kind)), None)
                    sources = rule and (opinions(marks) or sorted(
                        stored[place[1:3]][0] for place in marks.deps
                        if place[0] == "field" and place[1:3] in stored))
                if not sources:
                    continue
                error = EnglishError(
                    f'This sentence sets {rule[0]}\'s {prop} from {sources[0]} (an opinion), and the program says '
                    f'"{rule[3]}"',
                    line, line.indent, max(1, len(line.text.strip())), teach="evidence",
                    hint=NOT_AN_OPINION.format(f"the {prop}"),
                )
                if lint is None:
                    raise error
                if not any(problem.line == line.number for problem in lint.problems):
                    lint.add(error, "error")

    def reaches_real_state(self, marks, line, does="changes real state", value=None):
        """Refuse imagined information at a sentence that changes real state, now or once every body is compiled.
        `does` says what else the sentence does in the real world, such as waiting, and `value` which one it is."""
        reactions = frozenset(place for place in marks.deps if place[0] in ("sets off", "fails", "stops"))
        if not marks.may_be_imagined and not reactions:
            return
        named = f" ({value})" if value else ""
        error = EnglishError(
            f"This sentence {does} because of an imagined value{named}. Adapt it to reality first.",
            line, line.indent, max(1, len(line.text.strip())), teach="evidence", hint=TO_REALITY,
        )
        if marks.imagined:
            raise error
        if reactions:
            self.after_reactions.append((reactions, error))
        if not marks.may_be_imagined:
            return
        self.deferred.append((marks, error))

    def check(self, lint=None):
        known = {}
        everything = Marks(via=frozenset().union(*(marks.via for marks, _ in self.deferred)))
        if not comes_from_imagined(everything, known):
            return
        for marks, error in self.deferred:
            if comes_from_imagined(marks, known):
                cause = imagined_cause(marks)
                if cause is not None:
                    error = EnglishError(
                        f"{error.message.partition(' an imagined value.')[0]} an imagined value: {cause}. "
                        "Adapt it to reality first.",
                        error.line, error.line.indent, max(1, len(error.line.text.strip())), teach="evidence",
                        hint=TO_REALITY,
                    )
                if lint is None:
                    raise error
                lint.add(error, "error")
