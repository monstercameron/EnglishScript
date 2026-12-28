"""Marks that travel with values, verbs and control, and the one place they meet real state."""

from contextlib import contextmanager
from dataclasses import dataclass, fields

from .lexer import EnglishError


@dataclass(frozen=True)
class Marks:
    imagined: bool = False
    via: frozenset = frozenset()
    opinion: frozenset = frozenset()

    def __or__(self, other):
        if not other or other is self:
            return self
        if not self:
            return other
        return Marks(*(getattr(self, f.name) | getattr(other, f.name) for f in fields(self)))

    def __bool__(self):
        return any(getattr(self, f.name) for f in fields(self))

    @property
    def may_be_imagined(self):
        return self.imagined or bool(self.via)


CLEAN = Marks()
IMAGINED = Marks(imagined=True)


class Summary:
    """What the body of a verb, worked-out value or definition reads, for those who use it."""

    def __init__(self):
        self.marks = CLEAN
        self.opinion = frozenset()
        self.stands_for = []


def used(summary):
    return Marks(via=frozenset((summary,)))


def opinions(marks):
    """Whose opinions these are: those read directly, and those of the answers that came through them.

    Where a verb, worked-out value or definition came into it, only the integrity check's verdict on its
    answer counts: a body that reads an opinion, or is handed one, may still answer with something else."""
    if not marks.via:
        return sorted(marks.opinion)
    return sorted(set().union(*(each.opinion for summary in marks.via for each in (summary, *summary.stands_for))))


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
        self.marks = self.marks | IMAGINED if value else Marks(opinion=self.marks.opinion)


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

    def read(self, marks):
        self.marks = self.marks | marks
        self.seen = self.seen | marks


class MarkFlow:
    def __init__(self):
        self.frames = []
        self.deferred = []
        self.claims = []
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

    def wrote(self, kind, prop):
        if self.frames:
            self.frames[-1].writes.add((kind, prop))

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
            parent.seen = parent.seen | block.seen
            parent.changed = parent.changed or block.changed
            parent.writes |= block.writes

    def close_sentence(self, leaves):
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
            block.left = block.left | left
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
        frame.marks = Marks(opinion=frame.marks.opinion)
        frame.seen = Marks(opinion=frame.seen.opinion)

    def confirm(self):
        """A named person stands behind this sentence, so an opinion in it releases here: it is not a claim."""
        if self.frames:
            self.frames[-1].confirmed = True

    def establishes(self, marks, line):
        """Remember that this sentence writes properties while it may hold an opinion."""
        frame = self.frame
        if frame.writes and not frame.confirmed and (marks.opinion or marks.via):
            self.claims.append((marks, frozenset(frame.writes), line))

    def check_claims(self, rules, is_subkind, lint=None):
        """The sink for opinions, after the integrity check: a protected property, written from any opinion."""
        for marks, writes, line in self.claims:
            for kind, prop in sorted(writes):
                rule = next((rule for (of, name), rule in rules.items() if name == prop and is_subkind(kind, of)), None)
                sources = rule and opinions(marks)
                if not sources:
                    continue
                error = EnglishError(
                    f'This sentence establishes {rule[0]}\'s {prop} with {sources[0]} (an opinion), and '
                    f'"{rule[3]}" forbids establishing it from a model\'s or judge\'s opinion alone.',
                    line, line.indent, max(1, len(line.text.strip())), teach="evidence",
                )
                if lint is None:
                    raise error
                if not any(problem.line == line.number for problem in lint.problems):
                    lint.add(error, "error")

    def reaches_real_state(self, marks, line):
        """Refuse imagined information at a sentence that changes real state, now or once every body is compiled."""
        if not marks.may_be_imagined:
            return
        error = EnglishError(
            "This sentence changes real state because of an imagined value. Adapt it to reality first.",
            line, line.indent, max(1, len(line.text.strip())), teach="evidence",
        )
        if marks.imagined:
            raise error
        self.deferred.append((marks, error))

    def check(self, lint=None):
        for marks, error in self.deferred:
            if settled(marks).imagined:
                if lint is None:
                    raise error
                lint.add(error, "error")
