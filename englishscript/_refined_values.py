"""The limits that a refined type puts on a fresh number, worked out once for each refinement."""
from __future__ import annotations

from ._real_proof import is_approximate
from .solver import LinTerm

_VALUE = "\0ref_tmp"


class Limits:
    """What is learned about unknown number 0 from its refinement alone."""

    def __init__(self, refinement, facts):
        self.refinement = refinement
        self.facts = facts

    def apply(self, state, vid):
        for term, op, rhs in self.facts:
            state.lin.append((_named(term, vid), op, _named(rhs, vid)))


def _named(part, vid):
    if not isinstance(part, LinTerm) or not part.coeffs:
        return part
    return LinTerm(part.const, {vid: part.coeffs[0]})


def _speaks_of_value_only(condition):
    from .prover import SBetween, SBool, SCmp, SConst, SIsWhole, SNot, SVar, _sym_nodes

    return all(isinstance(node, (SBetween, SBool, SCmp, SConst, SIsWhole, SNot)) or type(node) is SVar and node.slot == _VALUE
               for node in _sym_nodes(condition))


def limit_fresh(verifier, state, refinement, value):
    """Limit a number that nothing is known about yet. False when that needs the rest of what is known on the path."""
    found = verifier.limits.get(id(refinement))
    if found is None:
        found = verifier.limits[id(refinement)] = Limits(refinement, _find(verifier, refinement))
    if found.facts is None or value[0] != "rat":
        return False
    (vid,) = value[1].coeffs
    if refinement.whole:
        state.whole_vids.add(vid)
    found.apply(state, vid)
    return True


def _find(verifier, refinement):
    from .prover import PathState, SVar, _CantTell

    if refinement.base_type in verifier.compiler.refinements or is_approximate(refinement.base_type):
        return None
    if refinement.sym_fn is None:
        return ()
    condition = refinement.sym_fn(SVar(_VALUE, "the value", refinement.base_type))
    if condition is None:
        return ()
    if not _speaks_of_value_only(condition):
        return None
    state = PathState()
    vid = state.fresh_var("rat", refinement.base_type, "the value", whole=refinement.whole)
    state.env[_VALUE] = ("rat", LinTerm.var(vid))
    state.var_types[_VALUE] = refinement.base_type
    before = _all_but_facts(state)
    try:
        branches = verifier._split_cond(condition, True, state.copy())
    except _CantTell:
        return ()
    if len(branches) != 1:
        return ()
    return tuple(branches[0].lin) if _all_but_facts(branches[0]) == before else None


def _all_but_facts(state):
    return {name: value for name, value in vars(state.copy()).items() if name not in ("lin", "known_parts")}
