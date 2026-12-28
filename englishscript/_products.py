"""Products of two unknown numbers, for the prover.

A product is multiplied out, and each pair of unknowns has one name in a state, however it is written. All that is known
of it follows from the bounds of its factors, so a proof never needs the product itself. A failing case is told only
when its factors really multiply to its products."""
from __future__ import annotations

from collections import Counter
from fractions import Fraction

from .solver import LinTerm

MOST_PARTS = 8
MOST_FACTORS = 6
TRIED = (1, 2, -1, 10, 100, 0)


def multiply(prover, state, left, right, type_):
    """(the state, the term) of two unknown terms multiplied, or None when nothing is known of the product."""
    state, made = state.copy(), {vid: factors for factors, vid in state.products.items()}
    pairs = [(one, other, tuple(sorted((*made.get(one, (one,)), *made.get(other, (other,))))))
             for one in left.coeffs for other in right.coeffs]
    if len(pairs) > MOST_PARTS or any(len(factors) > MOST_FACTORS for *_, factors in pairs):
        whole = prover._is_whole_term(state, left) and prover._is_whole_term(state, right)
        product = LinTerm.var(state.fresh_var('rat', type_, 'product', source='mul', whole=whole))
        state.inexact = True
        return (state, product) if _bound(prover, state, product, left, right) else None
    product = LinTerm.num(left.const * right.const)
    product += LinTerm(0, {vid: worth * right.const for vid, worth in left.coeffs.items()})
    product += LinTerm(0, {vid: worth * left.const for vid, worth in right.coeffs.items()})
    for one, other, factors in pairs:
        vid = state.products.get(factors)
        if vid is None:
            vid = state.fresh_var('rat', type_, 'product', source='mul',
                                  whole=all(prover._is_whole_term(state, LinTerm.var(part)) for part in factors))
            state.products = {**state.products, factors: vid}
        product += LinTerm(0, {vid: left.coeffs[one] * right.coeffs[other]})
        _bound(prover, state, LinTerm.var(vid), LinTerm.var(one), LinTerm.var(other))
    if len(pairs) > 1 or left.const or right.const:
        _bound(prover, state, product, left, right)
    return state, product


def _bound(prover, state, product, left, right):
    """Add what the bounds of two factors say of their product. False when they say nothing."""
    low, low_open, high, high_open = prover._term_bounds(state, left)
    low2, low2_open, high2, high2_open = prover._term_bounds(state, right)
    same = not (left - right).coeffs and left.const == right.const
    key = (_key(product), _key(left), low, low_open, high, high_open, _key(right), low2, low2_open, high2, high2_open)
    if key in state.bounded:
        return True
    state.bounded = state.bounded | {key}
    before = len(state.lin)
    if low is not None and low == high:
        state.add_lin(product, '==', right.scale(low))
    elif low2 is not None and low2 == high2:
        state.add_lin(product, '==', left.scale(low2))
    else:
        for end, opened, end2, opened2, op in (
                (low, low_open, low2, low2_open, '>='), (high, high_open, high2, high2_open, '>='),
                (low, low_open, high2, high2_open, '<='), (high, high_open, low2, low2_open, '<=')):
            if end is not None and end2 is not None:
                state.add_lin(product, op.rstrip('=') if opened and opened2 else op,
                              right.scale(end) + left.scale(end2) - LinTerm.num(end * end2))
        if same:
            state.add_lin(product, '>=', Fraction(0))
            if prover._is_whole_term(state, left):
                state.add_lin(product, '>=', left)
                state.add_lin(product, '>=', -left)
    return len(state.lin) > before


def _key(term):
    return term.const, tuple(sorted(term.coeffs.items()))


def confirm(prover, state, model):
    """(whether the state can be true at all, the case with real products or None)."""
    if _is_real(state, model):
        return True, model
    known = state.copy()
    for factors, vid in state.products.items():
        for at in range(len(factors)):
            rest = (*factors[:at], *factors[at + 1:])
            other = rest[0] if len(rest) == 1 else state.products.get(rest)
            if other is not None:
                _bound(prover, known, LinTerm.var(vid), LinTerm.var(factors[at]), LinTerm.var(other))
    found, model = known.check_sat()
    if not found:
        return False, None
    if _is_real(state, model):
        return True, model
    fixed = _to_fix(state)
    for values in ({vid: model[vid] for vid in fixed}, *({vid: Fraction(value) for vid in fixed} for value in TRIED)):
        case = known.copy()
        for vid, value in values.items():
            case.add_lin(LinTerm.var(vid), '==', value)
        for factors, vid in state.products.items():
            term, left = LinTerm.num(1), None
            for one in factors:
                if one in values:
                    term = term.scale(values[one])
                else:
                    left = one
            case.add_lin(LinTerm.var(vid), '==', term if left is None else LinTerm.var(left).scale(term.const))
        found, tried = case.check_sat()
        if found and _is_real(state, tried):
            return True, tried
    return True, None


def _is_real(state, model):
    for factors, vid in state.products.items():
        worth = Fraction(1)
        for one in factors:
            worth *= model.get(one, Fraction(0))
        if model.get(vid, Fraction(0)) != worth:
            return False
    return True


def _to_fix(state):
    """Enough factors that every product has at most one other."""
    uses = Counter(one for factors in state.products for one in set(factors))
    fixed = set()
    for factors in state.products:
        left = sorted((one for one in factors if one not in fixed), key=lambda one: (-uses[one], one))
        fixed.update(left[:-1])
    return sorted(fixed)
