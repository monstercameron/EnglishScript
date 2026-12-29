"""Whether what is known on a path can be true at once, worked out one independent part at a time."""
from __future__ import annotations

import math
from fractions import Fraction

from .solver import LinTerm, SimplexSolver

MAX_KEPT = 50_000
MAX_SPLITS = 8
_CONSTANT = {"<=": lambda c: c <= 0, "<": lambda c: c < 0, ">=": lambda c: c >= 0, ">": lambda c: c > 0,
             "==": lambda c: c == 0}
_WORDS = ("first", "second", "third", "fourth", "fifth")


class Undecided(Exception):
    """This part needs the complete search."""


class Shape:
    __slots__ = ("fact", "difference", "vids", "holds", "stated")

    def __init__(self, fact, stated):
        term, op, rhs = fact
        self.fact = fact
        self.stated = stated
        self.difference = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
        self.vids = tuple(self.difference.coeffs)
        self.holds = bool(self.vids) or _CONSTANT[op](self.difference.const)


class Likeness:
    """That two values are equal, or that they differ. What is written out connects nothing."""

    __slots__ = ("fact", "vids", "equal")

    def __init__(self, fact, equal):
        self.fact = fact
        self.equal = equal
        self.vids = tuple(item for item in fact if not _is_literal(item))


class KnownParts:
    """Answers that the copies of one path share. A fact is known by its identity, and is kept while it is."""

    def __init__(self):
        self.shapes = {}
        self.lengths = {}
        self.answers = {}

    def _kept(self, fact, kind, option):
        found = self.shapes.get(id(fact))
        if found is None:
            if len(self.shapes) >= MAX_KEPT:
                self.shapes, self.lengths, self.answers = {}, {}, {}
            found = self.shapes[id(fact)] = kind(fact, option)
        return found

    def shape(self, fact, stated=True):
        return self._kept(fact, Shape, stated)

    def like(self, fact):
        return self._kept(fact, Likeness, True)

    def unlike(self, fact):
        return self._kept(fact, Likeness, False)

    def answer(self, part, given, work):
        """What `work` says of a part, which depends on its facts and on what else is `given` about them."""
        key = frozenset(map(id, part)), given
        found = self.answers.get(key)
        if found is None:
            found = self.answers[key] = part, work()
        return found[1]

    def length(self, term, size):
        """The fact that a text whose length is `term` has this many characters."""
        key = id(term), size
        if key not in self.lengths:
            self.lengths[key] = term, "==", Fraction(size)
        return self.lengths[key]


def _parts(shapes):
    """The facts, grouped so that no unknown value appears in two groups."""
    group_of, groups = {}, {}
    for shape in shapes:
        joined = {group_of[vid] for vid in shape.vids if vid in group_of}
        if not joined:
            place = id(shape)
            groups[place] = [shape]
        else:
            place = max(joined, key=lambda one: len(groups[one]))
            for other in joined:
                if other != place:
                    for moved in groups[other]:
                        for vid in moved.vids:
                            group_of[vid] = place
                    groups[place].extend(groups.pop(other))
            groups[place].append(shape)
        for vid in shape.vids:
            group_of[vid] = place
    return groups.values()


def _wholes(shapes, vids, given):
    wholes = {vid for vid in vids if vid in given}
    equal = [shape.difference for shape in shapes
             if shape.stated and shape.fact[1] == "==" and shape.difference.const.denominator == 1]
    changed = True
    while changed:
        changed = False
        for difference in equal:
            loose = [vid for vid in difference.coeffs if vid not in wholes]
            if len(loose) == 1 and abs(difference.coeffs[loose[0]]) == 1 and all(
                    c.denominator == 1 for vid, c in difference.coeffs.items() if vid != loose[0]):
                wholes.add(loose[0])
                changed = True
    return wholes


def _solve(facts, vids, wholes, splits):
    from .prover import _tighten_lin_for_wholes

    solver = SimplexSolver()
    ids = {vid: solver.new_var() for vid in vids}
    for term, op, rhs in facts:
        tight = _tighten_lin_for_wholes(term, op, rhs, wholes)
        if tight is None:
            return False
        term, op, rhs = tight
        renamed = [LinTerm(part.const, {ids[vid]: c for vid, c in part.coeffs.items() if vid in ids})
                   if isinstance(part, LinTerm) else part for part in (term, rhs)]
        solver.add_constraint(renamed[0], op, renamed[1])
    answer = solver.check()
    if answer is None:
        raise Undecided
    if not answer:
        return False
    if not wholes:
        return True
    model = solver.model(len(ids))
    split = next((vid for vid in wholes if model[ids[vid]].denominator != 1), None)
    if split is None:
        return True
    if splits >= MAX_SPLITS:
        raise Undecided
    value, term = model[ids[split]], LinTerm.var(split)
    for op, bound in (("<=", math.floor(value)), (">=", math.ceil(value))):
        if _solve([*facts, (term, op, Fraction(bound))], vids, wholes, splits + 1):
            return True
    return False


def _part_can_hold(shapes, whole_vids):
    vids = dict.fromkeys(vid for shape in shapes for vid in shape.vids)
    wholes = _wholes(shapes, vids, whole_vids)
    facts = [shape.fact for shape in shapes]
    if _solve(facts, vids, wholes, 0):
        return True
    if wholes and _solve(facts, vids, wholes, MAX_SPLITS + 1):
        raise Undecided
    return False


class Settled:
    """Values that meet every equality, for each group of values that must be equal."""

    __slots__ = ("find", "classes", "class_lit", "assignment")

    def __init__(self, find, classes, class_lit, assignment):
        self.find = find
        self.classes = classes
        self.class_lit = class_lit
        self.assignment = assignment


def settle_equalities(eqs, neqs, domains):
    """Texts, choices and marks that meet every equality, or None when there are none."""
    parent = {}

    def find(x):
        while parent.get(x, x) != x:
            parent[x] = parent.get(parent[x], parent[x])
            x = parent[x]
        return x

    for a, b in eqs:
        ra, rb = find(a), find(b)
        if ra != rb:
            if _is_literal(ra):
                parent[rb] = ra
            else:
                parent[ra] = rb

    classes = {}
    for item in (*(item for pair in eqs for item in pair), *domains, *(item for pair in neqs for item in pair)):
        classes.setdefault(find(item), set()).add(item)

    class_lit = {}
    class_dom = {}
    for root, members in classes.items():
        lits = {member[1] for member in members if _is_literal(member)}
        if len(lits) > 1:
            return None
        allowed = [domains[member] for member in members if member in domains]
        dom = set.intersection(*map(set, allowed)) if allowed else None
        if lits:
            lit = next(iter(lits))
            if dom is not None and lit not in dom:
                return None
            class_lit[root] = lit
            class_dom[root] = {lit}
        elif dom is not None:
            if not dom:
                return None
            class_dom[root] = dom

    unlike = {}
    for a, b in neqs:
        ra, rb = find(a), find(b)
        if ra == rb or ra in class_lit and rb in class_lit and class_lit[ra] == class_lit[rb]:
            return None
        for one, other in ((ra, rb), (rb, ra)):
            unlike.setdefault(one, set()).add(other)
            if one in class_lit and other in class_dom:
                class_dom[other] = class_dom[other] - {class_lit[one]}
                if not class_dom[other]:
                    return None
    assignment = _assign([root for root in classes if root not in class_lit], unlike, class_lit, class_dom)
    return None if assignment is None else Settled(find, classes, class_lit, assignment)


def _assign(roots, unlike, class_lit, class_dom):
    """A value for each group, unlike those it must differ from. Any text will do where nothing limits it."""
    assignment = dict(class_lit)
    any_text = [_WORDS[k] if k < len(_WORDS) else f"text {k + 1}" for k in range(len(roots) + len(class_lit) + 2)]

    def assign(place):
        if place == len(roots):
            return True
        root = roots[place]
        taken = {assignment[other] for other in unlike.get(root, ()) if other in assignment}
        for value in sorted(class_dom[root], key=str) if root in class_dom else any_text:
            if value not in taken:
                assignment[root] = value
                if assign(place + 1):
                    return True
                del assignment[root]
        return False

    return assignment if assign(0) else None


def _is_literal(item):
    return isinstance(item, tuple) and item[0] == "lit"


def can_hold(state):
    """What `check_sat` answers first, without looking for an example.

    A sum is impossible only when one of its independent parts is, and possible when all of them are.
    A part whose whole numbers take a search is left to `check_sat`, so that both always agree."""
    if state.not_whole_terms:
        return state._search_model()[0]
    known = state.known_parts
    lengths = _settled_lengths(state, known)
    if lengths is None:
        return False
    shapes = []
    for shape in (*map(known.shape, state.lin), *(known.shape(fact, stated=False) for fact in lengths)):
        if not shape.holds:
            return False
        if shape.vids:
            shapes.append(shape)
    try:
        for part in _parts(shapes):
            given = frozenset(vid for shape in part for vid in shape.vids if vid in state.whole_vids)
            if not known.answer(part, given, lambda: _part_can_hold(part, given)):
                return False
    except Undecided:
        return state._search_model()[0]
    return True


def _settled_lengths(state, known):
    """The text lengths that the equalities settle, or None when the equalities can't all be true."""
    if not all(state.domains.values()):
        return None
    lengths = []
    for part in _parts([*map(known.like, state.eqs), *map(known.unlike, state.neqs)]):
        domains = {item: state.domains[item] for shape in part for item in shape.vids if item in state.domains}
        given = frozenset((item, frozenset(allowed)) for item, allowed in domains.items())
        texts = known.answer(part, given, lambda: _part_texts(part, domains))
        if texts is None:
            return None
        lengths.extend(known.length(state.str_lens[vid], size) for vid, size in texts if vid in state.str_lens)
    return lengths


def _part_texts(part, domains):
    """The length of each unknown text that this part of the equalities writes out, or None."""
    settled = settle_equalities([shape.fact for shape in part if shape.equal],
                                [shape.fact for shape in part if not shape.equal], domains)
    if settled is None:
        return None
    return [(item[1], len(text)) for root, text in settled.class_lit.items() if isinstance(text, str)
            for item in settled.classes[root] if isinstance(item, tuple) and item[0] == "sym"]
