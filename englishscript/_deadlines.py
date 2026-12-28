import math
from fractions import Fraction

from . import _obligations
from .runtime import Thing


def next_due(world):
    due = []
    for obligation in _obligations.items(world):
        if not isinstance(obligation, Thing) or obligation.removed or obligation.kind != 'obligation':
            continue
        if obligation.fields.get('status') != 'pending':
            continue
        value = obligation.fields.get('due at')
        due.append(_obligations._instant(value))
    return min(due) if due else None


def fire_due(world, now):
    if isinstance(now, float):
        if not math.isfinite(now):
            raise _obligations._error('A scheduler deadline must use an exact finite time.')
        now = Fraction.from_float(now)
    if not _obligations.items(world):
        return 0
    instant = _obligations._instant(now)
    if world.ended or world.busy or world.hold is not None:
        return 0
    overdue = [obligation for obligation in _obligations.items(world)
               if isinstance(obligation, Thing) and not obligation.removed
               and obligation.kind == 'obligation' and obligation.fields.get('status') == 'pending'
               and _obligations._instant(obligation.fields.get('due at')) <= instant]
    if not overdue:
        return 0

    if not world.event(lambda: _obligations.mark_due(world, instant, notify=False)):
        return 0
    return len(overdue)
