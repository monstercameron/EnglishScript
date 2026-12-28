"""Marks that travel with values, verbs and control, and the one place they meet real state."""

from contextlib import contextmanager
from dataclasses import dataclass, fields

from .lexer import EnglishError


@dataclass(frozen=True)
class Marks:
    imagined: bool = False
    via: frozenset = frozenset()

    def __or__(self, other):
        if not other or other is self:
            return self
        if not self:
            return other
        return Marks(*(getattr(self, f.name) | getattr(other, f.name) for f in fields(self)))

    def __bool__(self):
        return any(getattr(self, f.name) for f in fields(self))


CLEAN = Marks()
IMAGINED = Marks(imagined=True)


class Summary:
    """What the body of a verb, worked-out value or definition reads, for those who use it."""

    def __init__(self):
        self.marks = CLEAN


def used(summary):
    return Marks(via=frozenset((summary,)))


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
        self.marks = self.marks | IMAGINED if value else CLEAN


class Frame:
    """What one sentence, block or expression has read, changed and left."""

    def __init__(self, marks):
        self.pc = marks
        self.marks = marks
        self.seen = marks
        self.left = CLEAN
        self.changed = False

    def read(self, marks):
        self.marks = self.marks | marks
        self.seen = self.seen | marks


class MarkFlow:
    def __init__(self):
        self.frames = []
        self.deferred = []
        self.releasing = 0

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

    def close_sentence(self, leaves):
        sentence = self.frames.pop()
        if not self.frames:
            return
        block = self.frames[-1]
        block.seen = block.seen | sentence.seen
        block.changed = block.changed or sentence.changed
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
        """Read without the sentence depending on it: what "Set" replaces says nothing about what replaces it."""
        frame = self.open(CLEAN)
        try:
            yield frame
        finally:
            self.frames.pop()

    @contextmanager
    def release(self):
        """A sentence that hands a value over to reality, such as "Adapt": nothing it reads goes further."""
        self.releasing += 1
        try:
            yield
        finally:
            self.releasing -= 1
        self.frame.marks = self.frame.seen = CLEAN

    def reaches_real_state(self, marks, line):
        """Refuse marked information at a sentence that changes real state, now or once every body is compiled."""
        if not marks:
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
