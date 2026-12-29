"""The place that the sentence being carried out is on, or None outside every "On <place>:"."""

from __future__ import annotations

from contextlib import contextmanager


def now(world):
    strand = world.strands.current if world.strands is not None else None
    return world.location_place if strand is None else strand.place


def _move(world, place):
    strand = world.strands.current if world.strands is not None else None
    if strand is None:
        world.location_place = place
    else:
        strand.place = place


@contextmanager
def at(world, place):
    before = now(world)
    _move(world, place)
    try:
        yield
    finally:
        _move(world, before)
