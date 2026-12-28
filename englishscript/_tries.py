"""How the requests made inside a "Try:" are numbered, so that one asked again has the number it had."""

from __future__ import annotations


class Tried:
    """A "Try:" being carried out, or a strand or an "If that fails:" in one. `asked` has every request that the
    outermost "Try:" has made, by the name of the part that made it and its crossing."""

    __slots__ = ("name", "parts", "again", "asked")

    def __init__(self, name, asked):
        self.name = name
        self.asked = asked
        self.start()

    def start(self):
        self.parts = 0
        self.again = set()

    def part(self):
        self.parts += 1
        return Tried(f"{self.name}.{self.parts}", self.asked)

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


def begin_attempt(tries):
    tries[-1].start()


def begin_handling(tries):
    """What "If that fails:" asks is never something that the "Try:" asked."""
    tries[-1] = Tried(f"{tries[-1].name}.failed", tries[-1].asked)


def leave(tries):
    tries.pop()
