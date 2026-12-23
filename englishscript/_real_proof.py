"""What the prover knows about approximate calculations: a range that holds whatever the rounding."""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from ._real import RealEnclosure, as_real, real_exp, real_log, real_sigmoid, real_sqrt
from .lexer import EnglishError

LARGEST = Fraction.from_float(float.fromhex("0x1.fffffffffffffp+1023"))
APPROXIMATE = "\0approximate:"
ROUNDS = "real arithmetic rounds at runtime, so the exact-number prover cannot certify it"
RANGES = {
    "sigmoid": ((">", 0), ("<", 1)),
    "exponential": ((">", 0),),
    "square root": ((">=", 0),),
    "sine": ((">=", -1), ("<=", 1)),
    "cosine": ((">=", -1), ("<=", 1)),
}
RISING = {"sigmoid": real_sigmoid, "exponential": real_exp, "natural logarithm": real_log, "square root": real_sqrt}
SLACK = Fraction(1, 2 ** 40)


def approximate_type(type_):
    """The type of an amount multiplied by an approximate number, until it is rounded."""
    return APPROXIMATE + type_


def approximate_amount(type_):
    return type_.removeprefix(APPROXIMATE) if type_.startswith(APPROXIMATE) else None


def is_approximate(type_):
    return type_ == "real" or isinstance(type_, str) and type_.startswith(APPROXIMATE)


def written_number(sym):
    """The value of a number written out in the program, such as 9 or 1/4, or None."""
    from .prover import SBin, SConst

    if isinstance(sym, SConst):
        return sym.value
    if isinstance(sym, SBin) and sym.op == "/" and isinstance(sym.left, SConst) and isinstance(sym.right, SConst):
        return Fraction(sym.left.value) / sym.right.value if sym.right.value else None
    return None


@dataclass(frozen=True)
class SRealCall:
    """An approximate function such as the sigmoid of a value."""
    name: str
    inner: object
    type_: str = "real"


@dataclass(frozen=True)
class SRealRound:
    """An exact number that an approximate value is rounded to."""
    inner: object
    step: Fraction
    how: str
    type_: str


def eval_call(verifier, expr, state, answer_val):
    from .prover import LinTerm, _CantTell

    try:
        branches = verifier._eval_expr_branches(expr.inner, state, answer_val)
    except _CantTell:
        verifier._check_nested_workouts(expr.inner, state)
        branches = [(state, None)]
    out = []
    for branch, given in branches:
        verifier._record_failure("unknown", branch, None, f"I can't tell whether the {expr.name} can be worked out")
        if verifier.active_fail_bucket is not None:
            verifier.active_fail_bucket.append(branch.copy())
        known = branch.copy()
        value = LinTerm.var(known.fresh_var("rat", "real", f"the {expr.name}", source="real"))
        for op, bound in ((">=", -LARGEST), ("<=", LARGEST), *RANGES.get(expr.name, ()),
                          *rising_ends(verifier, expr.name, branch, given)):
            known.add_lin(value, op, Fraction(bound))
        known.approx_used = True
        out.append((known, ("rat", value)))
    return out


def rising_ends(verifier, name, state, given):
    """The ends of a function that only rises, with room for rounding unless the machine rounds it exactly."""
    from .prover import _CantTell

    if given is None or name not in RISING:
        return
    try:
        ends = enclosure(verifier, state, given)
    except _CantTell:
        return
    for op, end, side in ((">=", ends.low, -1), ("<=", ends.high, 1)):
        try:
            reached = Fraction(RISING[name](end).value)
        except EnglishError:
            continue
        slack = 0 if name == "square root" else SLACK * max(abs(reached), 1)
        yield op, reached + side * slack


def enclosure(verifier, state, value):
    """The range an approximate or exact number lies in."""
    from .prover import _CantTell

    if value[0] == "real_bounds":
        return value[1]
    if value[0] != "rat":
        raise _CantTell(ROUNDS)
    if value[1].is_const():
        return RealEnclosure.point(as_real(value[1].const))
    low, _, high, _ = verifier._term_bounds(state, value[1])
    if low is None or high is None:
        raise _CantTell(ROUNDS)
    return RealEnclosure.from_exact_bounds(low, high)


def combine(verifier, op, state, left, right):
    """The range of a rounded sum, difference, product or quotient."""
    from .prover import _CantTell

    try:
        a, b = enclosure(verifier, state, left), enclosure(verifier, state, right)
        if op == "+":
            return ("real_bounds", a + b)
        if op == "-":
            return ("real_bounds", a - b)
        if op == "*":
            return ("real_bounds", a * b)
        if op == "/" and not b.low <= 0 <= b.high:
            return ("real_bounds", a / b)
    except EnglishError:
        pass
    raise _CantTell(ROUNDS)


def eval_round(verifier, expr, state, answer_val):
    from ._real import RealValue, real_to_exact
    from .prover import LinTerm

    out = []
    for branch, value in verifier._eval_expr_branches(expr.inner, state, answer_val):
        bounds = enclosure(verifier, branch, value)
        known = branch.copy()
        term = LinTerm.var(known.fresh_var("rat", expr.type_, "rounded value", source="round"))
        for op, end in ((">=", bounds.low), ("<=", bounds.high)):
            known.add_lin(term, op, real_to_exact(RealValue(end), step=expr.step, how=expr.how))
        known.approx_used = True
        out.append((known, ("rat", term)))
    return out
