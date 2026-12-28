"""Counts in the limits and goals of "Find", "Wish" and "Adapt".

A count such as "the number of firms" is worked out once, before the search, unless it reads
something that the search is still choosing.
"""

from contextlib import contextmanager
from copy import copy
from dataclasses import dataclass

from .prover import SUnknown, detail_of, detailed


@dataclass(frozen=True)
class Count:
    text: str
    fn: object
    reads: dict
    properties: frozenset
    globals: frozenset
    fixed: bool


@contextmanager
def in_a_limit(c):
    saved, c.limit_reads = c.limit_reads, []
    try:
        yield
    finally:
        c.limit_reads = saved


def reads_so_far(c):
    return None if c.limit_reads is None else len(c.limit_reads)


def noted(c, s, the, start, out):
    """Keep on a count in a limit how to work it out and what it reads."""
    if start is not None:
        reads = {binding.slot: binding.name for binding in c.limit_reads[start:]}
        text = s.line.text[the.col:s.prev_end(the.end)]
        known = copy(out.sym) if out.sym else SUnknown("number", "I can't follow this value yet")
        fixed = not any(slot in c.find_decision_slots for slot in reads)
        out.sym = detailed(known, count=Count(text, out.fn, reads, out.field_deps, out.global_deps, fixed))
    return out


def count_of(node):
    return detail_of(node).get("count")


def what_moves(count, slots):
    """The value being chosen that this count reads, as the author wrote it."""
    return next((name for slot, name in count.reads.items() if slot in slots), None)


def counts_in(node, seen=None):
    seen = set() if seen is None else seen
    if id(node) in seen:
        return
    seen.add(id(node))
    if isinstance(node, (tuple, list)):
        parts = node
    else:
        if count_of(node) is not None:
            yield count_of(node)
        fields = getattr(node, "__dataclass_fields__", ())
        parts = [getattr(node, name) for name in fields if name not in ("line", "workout", "proc")]
    for part in parts:
        yield from counts_in(part, seen)


def refuse_moving(s, value, slots, needs, hint=None):
    """Refuse a count that would change while the search goes on."""
    for count in counts_in(value.sym):
        moved = what_moves(count, slots)
        if moved is not None:
            s.fail_span(f'"{count.text}" depends on {moved}, which is still being chosen here, and {needs}.',
                        value.span, hint=hint or "Count with a value that is already known.", teach="arith")


def refuse_proposed(c, s, value, changes):
    """Refuse a count that reads what a wish proposes to change: it could mean before or after the change."""
    from .prover import SField

    for count in counts_in(value.sym):
        for original in changes:
            sym = original.sym
            if isinstance(sym, SField):
                kinds = c.ancestors(sym.target.type_)
                read = any(prop == sym.prop and (kind in kinds or sym.target.type_ in c.ancestors(kind))
                           for kind, prop in count.properties)
            else:
                read = sym.slot in count.globals or what_moves(count, {sym.slot}) is not None
            if read:
                s.fail_span(f'"{count.text}" depends on {original.text}, which this wish proposes to change, '
                            f'so the count could mean before or after the change.', value.span,
                            hint="To count as things are now, do it before the wish: "
                                 f"Let the current count be {count.text}.", teach="arith")
