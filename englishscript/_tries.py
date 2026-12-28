"""How the requests made inside a "Try:" are numbered, so that one asked again has the number it had, and which
answers a new attempt asks for again."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

ASKED_AGAIN = ContextVar("asked_again", default=False)


class Answers(dict):
    """A run's answers by their questions. Each "Try:" around the running strand notes the ones used inside it."""

    def __init__(self, world, found=()):
        super().__init__(found)
        self.world = world

    def __getitem__(self, key):
        note(self.world, key)
        return super().__getitem__(key)

    def __setitem__(self, key, answer):
        note(self.world, key)
        super().__setitem__(key, answer)

    def copy(self):
        return Answers(self.world, self)


class Tried:
    """A "Try:" being carried out, or a strand or an "If that fails:" in one. `asked` has every request that the
    outermost "Try:" has made, by the name of the part that made it and its crossing. `used` has the questions whose
    answers this attempt used, and `earlier` the answers that the attempts before it used."""

    __slots__ = ("name", "parts", "again", "asked", "outer", "attempts", "used", "earlier")

    def __init__(self, name, asked, outer=None):
        self.name = name
        self.asked = asked
        self.outer = outer
        self.attempts = 0
        self.used = set()
        self.earlier = {}
        self.start()

    def start(self):
        self.parts = 0
        self.again = set()

    def part(self):
        self.parts += 1
        return Tried(f"{self.name}.{self.parts}", self.asked, self)

    def number(self, crossing_id, request):
        """The number that this request had in an earlier attempt, or a new one if none sent the same values."""
        asked = self.asked.setdefault((self.name, crossing_id), [])
        found = next((at for at, earlier in enumerate(asked)
                      if (crossing_id, at) not in self.again and earlier == request), None)
        if found is None:
            found = len(asked)
            asked.append(request)
        self.again.add((crossing_id, found))
        return f"{self.name}:{crossing_id}:{found + 1}"


def of_strand(world):
    """The "Try:" blocks the strand that is running is inside."""
    strand = world.strands.current if world.strands is not None else None
    return world.location_tries if strand is None else strand.tries


def for_strand(world):
    """What a new strand's requests are numbered in: a part of the "Try:" that starts it, the same one when that
    "Try:" starts it again."""
    tries = of_strand(world)
    return [tries[-1].part()] if tries else []


def enter(world):
    tries = of_strand(world)
    if tries:
        tries.append(tries[-1].part())
    else:
        world.location_try_seq += 1
        tries.append(Tried(str(world.location_try_seq), {}))
    return tries


def note(world, key):
    tries = of_strand(world)
    each = tries[-1] if tries else None
    while each is not None:
        each.used.add(key)
        each = each.outer


def begin_attempt(world, tries):
    """Start an attempt. One after the first asks its questions again instead of using the answers it failed with."""
    tried = tries[-1]
    tried.start()
    tried.attempts += 1
    for key in tried.used:
        if key in world.answers:
            tried.earlier[key] = world.answers.pop(key)
        world.given.pop(key, None)
    tried.used = set()


def draw_anew(world, tries):
    """An attempt after the first draws its own random numbers, also apart from those of a "Try:" around it or in it."""
    from .runtime import advance_rng_state, split_rng_state

    if tries[-1].attempts > 1:
        world.rng_state = split_rng_state(advance_rng_state(world.rng_state, len(tries)), tries[-1].attempts)


def begin_handling(world, tries):
    """What "If that fails:" asks is never something that the "Try:" asked."""
    tried = tries[-1]
    _keep_earlier(world, tried)
    tries[-1] = Tried(f"{tried.name}.failed", tried.asked, tried.outer)


def leave(world, tries):
    _keep_earlier(world, tries.pop())


def _keep_earlier(world, tried):
    for key, answer in tried.earlier.items():
        world.answers.setdefault(key, answer)
    tried.earlier = {}


def asks_again(world):
    """Is the running strand in an attempt after the first?"""
    tries = of_strand(world)
    each = tries[-1] if tries else None
    while each is not None:
        if each.attempts > 1:
            return True
        each = each.outer
    return False


@contextmanager
def asking(again):
    """While a listener is called: whether the question may be one that an earlier attempt asked."""
    token = ASKED_AGAIN.set(again)
    try:
        yield
    finally:
        ASKED_AGAIN.reset(token)
