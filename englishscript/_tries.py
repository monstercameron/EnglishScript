"""How the requests made inside a "Try:" are numbered, so that one asked again has the number it had."""

from __future__ import annotations


def of_strand(world):
    """The "Try:" blocks the strand that is running is inside, each as [name, requests so far, strands so far]."""
    strand = world.strands.current if world.strands is not None else None
    return world.location_tries if strand is None else strand.tries


def for_strand(world):
    """What a new strand's requests are numbered in: a place of its own in the "Try:" that starts it, the same one
    when that "Try:" starts it again."""
    tries = of_strand(world)
    if not tries:
        return []
    tries[-1][2] += 1
    return [[f"{tries[-1][0]}.{tries[-1][2]}", 0, 0]]


def enter(world):
    world.location_try_seq += 1
    tries = of_strand(world)
    tries.append([world.location_try_seq, 0, 0])
    return tries


def begin_attempt(tries):
    tries[-1][1:] = 0, 0


def leave(tries):
    tries.pop()
