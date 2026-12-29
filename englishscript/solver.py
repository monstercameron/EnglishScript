from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import heapq
import itertools
import math
from typing import Callable

from .lexer import EnglishError


class InfVal:
    __slots__ = ("r", "d")

    def __init__(self, r, d=Fraction(0)):
        self.r = r if isinstance(r, Fraction) else Fraction(r)
        self.d = d if isinstance(d, Fraction) else Fraction(d)

    def __eq__(self, other):
        return isinstance(other, InfVal) and self.r == other.r and self.d == other.d

    def __lt__(self, other):
        return self.r < other.r or (self.r == other.r and self.d < other.d)

    def __le__(self, other):
        return self.r < other.r or (self.r == other.r and self.d <= other.d)

    def __gt__(self, other):
        return self.r > other.r or (self.r == other.r and self.d > other.d)

    def __ge__(self, other):
        return self.r > other.r or (self.r == other.r and self.d >= other.d)

    def __add__(self, other):
        return InfVal(self.r + other.r, self.d + other.d)

    def __sub__(self, other):
        return InfVal(self.r - other.r, self.d - other.d)

    def scale(self, k):
        return InfVal(self.r * k, self.d * k)

    def __repr__(self):
        return f"InfVal({self.r}, {self.d})"


ZERO_INF = InfVal(0, 0)


class LinTerm:
    __slots__ = ("const", "coeffs")

    def __init__(self, const=Fraction(0), coeffs=None):
        self.const = const if isinstance(const, Fraction) else Fraction(const)
        self.coeffs = {k: v for k, v in (coeffs or {}).items() if v != 0}

    @staticmethod
    def var(vid):
        return LinTerm(Fraction(0), {vid: Fraction(1)})

    @staticmethod
    def num(value):
        return LinTerm(Fraction(value), {})

    def is_const(self):
        return not self.coeffs

    def __add__(self, other):
        coeffs = dict(self.coeffs)
        for k, v in other.coeffs.items():
            nv = coeffs.get(k, Fraction(0)) + v
            if nv == 0:
                coeffs.pop(k, None)
            else:
                coeffs[k] = nv
        return LinTerm(self.const + other.const, coeffs)

    def __sub__(self, other):
        return self + other.scale(Fraction(-1))

    def __neg__(self):
        return self.scale(Fraction(-1))

    def scale(self, k):
        k = k if isinstance(k, Fraction) else Fraction(k)
        if k == 0:
            return LinTerm(Fraction(0), {})
        return LinTerm(self.const * k, {v: c * k for v, c in self.coeffs.items()})

    def eval(self, model):
        total = self.const
        for vid, coeff in self.coeffs.items():
            total += coeff * model.get(vid, Fraction(0))
        return total

    def __repr__(self):
        return f"LinTerm({self.const}, {self.coeffs})"


class SimplexSolver:
    def __init__(self):
        self.nvars = 0
        self.lo = []
        self.hi = []
        self.val = []
        self.basic = {}
        self.col_rows = {}
        self.unsat = False

    def new_var(self, lo=None, hi=None):
        vid = self.nvars
        self.nvars += 1
        self.lo.append(lo)
        self.hi.append(hi)
        init = ZERO_INF
        if lo is not None and init < lo:
            init = lo
        if hi is not None and init > hi:
            init = hi
        self.val.append(init)
        self.col_rows[vid] = set()
        if lo is not None and hi is not None and lo > hi:
            self.unsat = True
        return vid

    def _update_nb(self, nb, new_val):
        diff = new_val - self.val[nb]
        if diff == ZERO_INF:
            return
        self.val[nb] = new_val
        for b in self.col_rows[nb]:
            coeff = self.basic[b][nb]
            self.val[b] = self.val[b] + diff.scale(coeff)

    def _pivot(self, b, nb):
        row = self.basic.pop(b)
        coeff = row.pop(nb)
        for col in row:
            self.col_rows[col].discard(b)
        self.col_rows[nb].discard(b)

        inv = Fraction(1, 1) / coeff
        new_row = {b: inv}
        for col, c in row.items():
            new_row[col] = -c * inv
        self.basic[nb] = new_row
        for col in new_row:
            self.col_rows[col].add(nb)

        affected = list(self.col_rows[nb])
        for other in affected:
            if other == nb:
                continue
            orow = self.basic[other]
            factor = orow.pop(nb)
            self.col_rows[nb].discard(other)
            for col, c in new_row.items():
                nv = orow.get(col, Fraction(0)) + factor * c
                if nv == 0:
                    if col in orow:
                        del orow[col]
                        self.col_rows[col].discard(other)
                else:
                    orow[col] = nv
                    self.col_rows[col].add(other)

    def _pivot_and_update(self, b, nb, new_b_val):
        coeff = self.basic[b][nb]
        theta = (new_b_val - self.val[b]).scale(Fraction(1, 1) / coeff)
        self.val[b] = new_b_val
        self.val[nb] = self.val[nb] + theta
        for other in list(self.col_rows[nb]):
            if other != b:
                self.val[other] = self.val[other] + theta.scale(self.basic[other][nb])
        self._pivot(b, nb)

    def tighten_lo(self, vid, bound):
        if self.lo[vid] is not None and bound <= self.lo[vid]:
            return
        self.lo[vid] = bound
        if self.hi[vid] is not None and self.lo[vid] > self.hi[vid]:
            self.unsat = True
            return
        if vid not in self.basic and self.val[vid] < bound:
            self._update_nb(vid, bound)

    def tighten_hi(self, vid, bound):
        if self.hi[vid] is not None and bound >= self.hi[vid]:
            return
        self.hi[vid] = bound
        if self.lo[vid] is not None and self.lo[vid] > self.hi[vid]:
            self.unsat = True
            return
        if vid not in self.basic and self.val[vid] > bound:
            self._update_nb(vid, bound)

    def add_constraint(self, term, op, rhs=Fraction(0)):
        if self.unsat:
            return
        diff = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
        if diff.is_const():
            c = diff.const
            ok = {
                "<=": c <= 0,
                "<": c < 0,
                ">=": c >= 0,
                ">": c > 0,
                "==": c == 0,
            }[op]
            if not ok:
                self.unsat = True
            return
        if len(diff.coeffs) == 1:
            (vid, coeff), = diff.coeffs.items()
            target = -diff.const / coeff
            if coeff < 0:
                op = {"<=": ">=", "<": ">", ">=": "<=", ">": "<", "==": "=="}[op]
            if op == "<=":
                self.tighten_hi(vid, InfVal(target, 0))
            elif op == "<":
                self.tighten_hi(vid, InfVal(target, -1))
            elif op == ">=":
                self.tighten_lo(vid, InfVal(target, 0))
            elif op == ">":
                self.tighten_lo(vid, InfVal(target, 1))
            elif op == "==":
                self.tighten_lo(vid, InfVal(target, 0))
                self.tighten_hi(vid, InfVal(target, 0))
            return

        expanded = {}
        for vid, coeff in diff.coeffs.items():
            if vid in self.basic:
                for nb, c in self.basic[vid].items():
                    nv = expanded.get(nb, Fraction(0)) + coeff * c
                    if nv == 0:
                        expanded.pop(nb, None)
                    else:
                        expanded[nb] = nv
            else:
                nv = expanded.get(vid, Fraction(0)) + coeff
                if nv == 0:
                    expanded.pop(vid, None)
                else:
                    expanded[vid] = nv

        slack = self.new_var()
        self.basic[slack] = expanded
        val = ZERO_INF
        for nb, c in expanded.items():
            self.col_rows[nb].add(slack)
            val = val + self.val[nb].scale(c)
        self.val[slack] = val
        rhs_val = -diff.const
        if op == "<=":
            self.tighten_hi(slack, InfVal(rhs_val, 0))
        elif op == "<":
            self.tighten_hi(slack, InfVal(rhs_val, -1))
        elif op == ">=":
            self.tighten_lo(slack, InfVal(rhs_val, 0))
        elif op == ">":
            self.tighten_lo(slack, InfVal(rhs_val, 1))
        elif op == "==":
            self.tighten_lo(slack, InfVal(rhs_val, 0))
            self.tighten_hi(slack, InfVal(rhs_val, 0))

    def check(self, max_pivots=100000):
        if self.unsat:
            return False
        for _ in range(max_pivots):
            violating = None
            need_up = False
            for b in sorted(self.basic):
                if self.lo[b] is not None and self.val[b] < self.lo[b]:
                    violating = b
                    need_up = True
                    break
                if self.hi[b] is not None and self.val[b] > self.hi[b]:
                    violating = b
                    need_up = False
                    break
            if violating is None:
                return True
            row = self.basic[violating]
            chosen = None
            for nb in sorted(row):
                c = row[nb]
                if need_up:
                    can_move = (c > 0 and (self.hi[nb] is None or self.val[nb] < self.hi[nb])) or \
                               (c < 0 and (self.lo[nb] is None or self.val[nb] > self.lo[nb]))
                else:
                    can_move = (c < 0 and (self.hi[nb] is None or self.val[nb] < self.hi[nb])) or \
                               (c > 0 and (self.lo[nb] is None or self.val[nb] > self.lo[nb]))
                if can_move:
                    chosen = nb
                    break
            if chosen is None:
                self.unsat = True
                return False
            target = self.lo[violating] if need_up else self.hi[violating]
            self._pivot_and_update(violating, chosen, target)
        return None

    def model(self, count):
        delta_max = None
        for vid in range(self.nvars):
            v = self.val[vid]
            lo = self.lo[vid]
            if lo is not None and v.r > lo.r and v.d < lo.d:
                cand = (v.r - lo.r) / (lo.d - v.d)
                if delta_max is None or cand < delta_max:
                    delta_max = cand
            hi = self.hi[vid]
            if hi is not None and v.r < hi.r and v.d > hi.d:
                cand = (hi.r - v.r) / (v.d - hi.d)
                if delta_max is None or cand < delta_max:
                    delta_max = cand
        if delta_max is None:
            delta = Fraction(1, 20)
        else:
            delta = None
            for cand in (Fraction(1), Fraction(1, 2), Fraction(1, 10), Fraction(1, 20), Fraction(1, 100), Fraction(1, 1000)):
                if cand < delta_max:
                    delta = cand
                    break
            if delta is None:
                delta = delta_max / 2
        return {vid: self.val[vid].r + self.val[vid].d * delta for vid in range(count)}


@dataclass(frozen=True)
class VarSpec:
    name: str
    kind: str
    lo: Fraction | None = None
    hi: Fraction | None = None
    domain: tuple[object, ...] = ()
    keys: tuple[object, ...] = ()


@dataclass(frozen=True)
class LinearConstraint:
    coeffs: dict[str, Fraction]
    op: str
    rhs: Fraction
    label: str = ""


@dataclass(frozen=True)
class Objective:
    direction: str
    coeffs: dict[str, Fraction]
    const: Fraction = Fraction(0)
    eval_fn: Callable[[dict[str, object]], Fraction] | None = None


@dataclass(frozen=True)
class SolveResult:
    status: str
    assignment: dict[str, object]
    objective_values: tuple[Fraction, ...]
    steps_used: int
    primal_verified: bool = False
    guidance_calls: int = 0
    groups: tuple = ()


@dataclass
class ConstraintModel:
    vars: list[VarSpec] = field(default_factory=list)
    linear: list[LinearConstraint] = field(default_factory=list)
    all_different: list[tuple[str, ...]] = field(default_factory=list)
    predicates: list[Callable[[dict[str, object]], bool]] = field(default_factory=list)
    objectives: list[Objective] = field(default_factory=list)


def _as_fraction(value: object) -> Fraction:
    if isinstance(value, Fraction):
        return value
    if isinstance(value, bool):
        raise ValueError("Expected a numeric value.")
    return Fraction(value)


def _normalize_op(op: str) -> str:
    if op == "==":
        return "="
    return op


def _check_relation(lhs: Fraction, op: str, rhs: Fraction) -> bool:
    op = _normalize_op(op)
    if op == "<=":
        return lhs <= rhs
    if op == "<":
        return lhs < rhs
    if op == ">=":
        return lhs >= rhs
    if op == ">":
        return lhs > rhs
    if op == "=":
        return lhs == rhs
    if op == "!=":
        return lhs != rhs
    raise ValueError(f"Unsupported relation: {op}")


def verify_primal(model: ConstraintModel, assignment: dict[str, object]) -> bool:
    if not isinstance(assignment, dict):
        return False
    if set(assignment) != {variable.name for variable in model.vars}:
        return False
    try:
        for variable in model.vars:
            value = assignment[variable.name]
            if variable.kind in ("int", "rat"):
                number = _as_fraction(value)
                if variable.kind == "int" and number.denominator != 1:
                    return False
                if variable.lo is not None and number < _as_fraction(variable.lo):
                    return False
                if variable.hi is not None and number > _as_fraction(variable.hi):
                    return False
                if variable.domain and not any(
                    number == _as_fraction(option) for option in variable.domain
                ):
                    return False
            elif variable.kind == "choice":
                if not any(_same_candidate(value, option) for option in variable.domain):
                    return False
            elif variable.kind == "subset":
                if not isinstance(value, (tuple, list)):
                    return False
                if any(not any(_same_candidate(item, option) for option in variable.domain)
                       for item in value):
                    return False
                if any(_same_candidate(value[i], value[j])
                       for i in range(len(value)) for j in range(i + 1, len(value))):
                    return False
            elif variable.kind == "assign":
                if not isinstance(value, dict) or len(value) != len(variable.keys):
                    return False
                if any(key not in value for key in variable.keys):
                    return False
                if any(not any(_same_candidate(value[key], option) for option in variable.domain)
                       for key in variable.keys):
                    return False
            else:
                return False
        for constraint in model.linear:
            lhs = sum(
                (_as_fraction(coefficient) * _as_fraction(assignment[name])
                 for name, coefficient in constraint.coeffs.items()),
                Fraction(0),
            )
            if not _check_relation(lhs, constraint.op, _as_fraction(constraint.rhs)):
                return False
        for group in model.all_different:
            if len(group) == 1 and group[0] in assignment and isinstance(assignment[group[0]], dict):
                values = list(assignment[group[0]].values())
            else:
                values = [assignment[name] for name in group]
            if any(_same_candidate(values[i], values[j])
                   for i in range(len(values)) for j in range(i + 1, len(values))):
                return False
        return all(predicate(dict(assignment)) is True for predicate in model.predicates)
    except Exception:
        return False


def _eval_objective(objective: Objective, assignment: dict[str, object]) -> Fraction:
    if objective.eval_fn is not None:
        return _as_fraction(objective.eval_fn(assignment))
    total = _as_fraction(objective.const)
    for name, coeff in objective.coeffs.items():
        c = _as_fraction(coeff)
        if c != 0:
            total += c * _as_fraction(assignment[name])
    return total


def _objective_rank(objectives: list[Objective], values: tuple[Fraction, ...]) -> tuple[Fraction, ...]:
    ranked = []
    for obj, val in zip(objectives, values):
        ranked.append(val if obj.direction == "max" else -val)
    return tuple(ranked)


def _tighten_int_constraint(
    coeffs: dict[str, Fraction],
    op: str,
    rhs: Fraction,
    int_names: set[str],
) -> tuple[dict[str, Fraction], str, Fraction] | None:
    op = _normalize_op(op)
    nz = {k: _as_fraction(v) for k, v in coeffs.items() if _as_fraction(v) != 0}
    rhs = _as_fraction(rhs)
    if not nz or not all(k in int_names for k in nz):
        return nz, op, rhs
    if op == "!=":
        return nz, op, rhs
    den_lcm = 1
    for c in nz.values():
        den_lcm = math.lcm(den_lcm, c.denominator)
    int_coeffs = {k: int(c * den_lcm) for k, c in nz.items()}
    coeff_gcd = 0
    for ic in int_coeffs.values():
        coeff_gcd = math.gcd(coeff_gcd, abs(ic))
    if coeff_gcd == 0:
        return nz, op, rhs
    scale = Fraction(den_lcm, coeff_gcd)
    scaled_coeffs = {k: c * scale for k, c in nz.items()}
    scaled_rhs = rhs * scale
    if op == "=":
        if scaled_rhs.denominator != 1:
            return None
        return scaled_coeffs, "=", scaled_rhs
    if op == "<=":
        return scaled_coeffs, "<=", Fraction(math.floor(scaled_rhs))
    if op == "<":
        return scaled_coeffs, "<=", Fraction(math.ceil(scaled_rhs) - 1)
    if op == ">=":
        return scaled_coeffs, ">=", Fraction(math.ceil(scaled_rhs))
    if op == ">":
        return scaled_coeffs, ">=", Fraction(math.floor(scaled_rhs) + 1)
    return nz, op, rhs


def _tableau_pivot(
    rows: list[list[Fraction]],
    basis: list[int],
    obj: list[Fraction] | None,
    leave_row: int,
    enter_col: int,
) -> None:
    piv_row = rows[leave_row]
    piv = piv_row[enter_col]
    inv = Fraction(1, 1) / piv
    width = len(piv_row)
    if inv != 1:
        for j in range(width):
            if piv_row[j] != 0:
                piv_row[j] *= inv
    for r, row in enumerate(rows):
        if r == leave_row:
            continue
        factor = row[enter_col]
        if factor != 0:
            for j in range(width):
                if piv_row[j] != 0:
                    row[j] -= factor * piv_row[j]
    if obj is not None:
        factor = obj[enter_col]
        if factor != 0:
            rhs_col = width - 1
            for j in range(rhs_col):
                if piv_row[j] != 0:
                    obj[j] -= factor * piv_row[j]
            if piv_row[rhs_col] != 0:
                obj[rhs_col] += factor * piv_row[rhs_col]
    basis[leave_row] = enter_col


def _simplex_phase(
    rows: list[list[Fraction]],
    basis: list[int],
    obj: list[Fraction],
    max_pivots: int,
) -> tuple[str, int]:
    num_cols = len(obj) - 1
    pivots = 0
    while True:
        enter_col = -1
        for j in range(num_cols):
            if obj[j] < 0:
                enter_col = j
                break
        if enter_col == -1:
            return "optimal", pivots
        if pivots >= max_pivots:
            return "limit", pivots
        leave_row = -1
        best_ratio = None
        for i, row in enumerate(rows):
            a = row[enter_col]
            if a > 0:
                ratio = row[num_cols] / a
                if (
                    best_ratio is None
                    or ratio < best_ratio
                    or (ratio == best_ratio and basis[i] < basis[leave_row])
                ):
                    best_ratio = ratio
                    leave_row = i
        if leave_row == -1:
            return "unbounded", pivots
        _tableau_pivot(rows, basis, obj, leave_row, enter_col)
        pivots += 1


def _solve_lp_relaxation(
    var_order: list[str],
    bounds: dict[str, tuple[Fraction | None, Fraction | None]],
    constraints: list[tuple[dict[str, Fraction], str, Fraction]],
    objective: Objective | None,
    max_pivots: int,
) -> tuple[str, dict[str, Fraction], Fraction | None, int]:
    fixed: dict[str, Fraction] = {}
    var_map: dict[str, tuple[str, Fraction, int, int]] = {}
    num_u = 0

    for name in var_order:
        lo, hi = bounds[name]
        if lo is not None and hi is not None and lo > hi:
            return "infeasible", {}, None, 0
        if lo is not None and hi is not None and lo == hi:
            fixed[name] = lo
        elif lo is not None:
            var_map[name] = ("lo", lo, num_u, -1)
            num_u += 1
        elif hi is not None:
            var_map[name] = ("hi", hi, num_u, -1)
            num_u += 1
        else:
            var_map[name] = ("free", Fraction(0), num_u, num_u + 1)
            num_u += 2

    std_rows: list[tuple[dict[int, Fraction], str, Fraction]] = []

    for name in var_order:
        lo, hi = bounds[name]
        if name in var_map and var_map[name][0] == "lo" and hi is not None:
            _, lo_val, u_idx, _ = var_map[name]
            std_rows.append(({u_idx: Fraction(1)}, "<=", hi - lo_val))

    for coeffs, op, rhs in constraints:
        row_coeffs: dict[int, Fraction] = {}
        adj_rhs = rhs
        for name, c in coeffs.items():
            if c == 0:
                continue
            if name in fixed:
                adj_rhs -= c * fixed[name]
            elif name in var_map:
                mode, shift, idx1, idx2 = var_map[name]
                if mode == "lo":
                    adj_rhs -= c * shift
                    nv = row_coeffs.get(idx1, Fraction(0)) + c
                    if nv == 0:
                        row_coeffs.pop(idx1, None)
                    else:
                        row_coeffs[idx1] = nv
                elif mode == "hi":
                    adj_rhs -= c * shift
                    nv = row_coeffs.get(idx1, Fraction(0)) - c
                    if nv == 0:
                        row_coeffs.pop(idx1, None)
                    else:
                        row_coeffs[idx1] = nv
                else:
                    nv1 = row_coeffs.get(idx1, Fraction(0)) + c
                    if nv1 == 0:
                        row_coeffs.pop(idx1, None)
                    else:
                        row_coeffs[idx1] = nv1
                    nv2 = row_coeffs.get(idx2, Fraction(0)) - c
                    if nv2 == 0:
                        row_coeffs.pop(idx2, None)
                    else:
                        row_coeffs[idx2] = nv2
            else:
                continue
        if not row_coeffs:
            if not _check_relation(Fraction(0), op, adj_rhs):
                return "infeasible", {}, None, 0
            continue
        std_rows.append((row_coeffs, op, adj_rhs))

    slack_count = 0
    for _, op, _ in std_rows:
        if op in ("<=", ">="):
            slack_count += 1

    num_orig = num_u + slack_count
    next_slack = num_u
    row_specs: list[tuple[dict[int, Fraction], Fraction, int | None]] = []
    art_rows: list[int] = []

    for row_coeffs, op, adj_rhs in std_rows:
        rc = dict(row_coeffs)
        rhs_val = adj_rhs
        basic_col: int | None = None
        if op == "<=":
            s_col = next_slack
            next_slack += 1
            if rhs_val >= 0:
                rc[s_col] = Fraction(1)
                basic_col = s_col
            else:
                rc = {k: -v for k, v in rc.items()}
                rc[s_col] = Fraction(-1)
                rhs_val = -rhs_val
        elif op == ">=":
            s_col = next_slack
            next_slack += 1
            if rhs_val <= 0:
                rc = {k: -v for k, v in rc.items()}
                rc[s_col] = Fraction(1)
                rhs_val = -rhs_val
                basic_col = s_col
            else:
                rc[s_col] = Fraction(-1)
        else:
            if rhs_val < 0:
                rc = {k: -v for k, v in rc.items()}
                rhs_val = -rhs_val
        if basic_col is None:
            art_rows.append(len(row_specs))
        row_specs.append((rc, rhs_val, basic_col))

    num_art = len(art_rows)
    total_cols = num_orig + num_art
    rows: list[list[Fraction]] = []
    basis: list[int] = []
    next_art = num_orig

    for rc, rhs_val, basic_col in row_specs:
        row = [Fraction(0)] * (total_cols + 1)
        for col, val in rc.items():
            row[col] = val
        row[total_cols] = rhs_val
        if basic_col is None:
            row[next_art] = Fraction(1)
            basis.append(next_art)
            next_art += 1
        else:
            basis.append(basic_col)
        rows.append(row)

    pivots_used = 0
    if num_art > 0:
        p1_obj = [Fraction(0)] * (total_cols + 1)
        for col in range(num_orig, total_cols):
            p1_obj[col] = Fraction(1)
        for i, bv in enumerate(basis):
            if bv >= num_orig:
                for j in range(total_cols):
                    if rows[i][j] != 0:
                        p1_obj[j] -= rows[i][j]
                p1_obj[total_cols] += rows[i][total_cols]
        status, used = _simplex_phase(rows, basis, p1_obj, max_pivots)
        pivots_used += used
        if status == "limit":
            return "limit", {}, None, pivots_used
        if p1_obj[total_cols] > 0:
            return "infeasible", {}, None, pivots_used
        i = 0
        while i < len(rows):
            if basis[i] >= num_orig:
                piv_col = None
                for j in range(num_orig):
                    if rows[i][j] != 0:
                        piv_col = j
                        break
                if piv_col is not None:
                    _tableau_pivot(rows, basis, None, i, piv_col)
                    i += 1
                else:
                    rows.pop(i)
                    basis.pop(i)
            else:
                i += 1
        rows = [row[:num_orig] + [row[total_cols]] for row in rows]

    if objective is not None:
        p2_obj = [Fraction(0)] * (num_orig + 1)
        sign = Fraction(-1) if objective.direction == "max" else Fraction(1)
        for name, coeff in objective.coeffs.items():
            c = _as_fraction(coeff) * sign
            if c == 0 or name not in var_map:
                continue
            mode, _, idx1, idx2 = var_map[name]
            if mode == "lo":
                p2_obj[idx1] += c
            elif mode == "hi":
                p2_obj[idx1] -= c
            else:
                p2_obj[idx1] += c
                p2_obj[idx2] -= c
        for i, bv in enumerate(basis):
            factor = p2_obj[bv]
            if factor != 0:
                for j in range(num_orig):
                    if rows[i][j] != 0:
                        p2_obj[j] -= factor * rows[i][j]
                if rows[i][num_orig] != 0:
                    p2_obj[num_orig] += factor * rows[i][num_orig]
        remaining = max(0, max_pivots - pivots_used)
        status, used = _simplex_phase(rows, basis, p2_obj, remaining)
        pivots_used += used
        if status in ("limit", "unbounded"):
            return status, {}, None, pivots_used

    u_vals = [Fraction(0)] * num_orig
    for i, bv in enumerate(basis):
        u_vals[bv] = rows[i][num_orig]

    assignment: dict[str, Fraction] = {}
    for name in var_order:
        if name in fixed:
            assignment[name] = fixed[name]
        else:
            mode, shift, idx1, idx2 = var_map[name]
            if mode == "lo":
                assignment[name] = shift + u_vals[idx1]
            elif mode == "hi":
                assignment[name] = shift - u_vals[idx1]
            else:
                assignment[name] = u_vals[idx1] - u_vals[idx2]

    if objective is None:
        return "feasible", assignment, None, pivots_used
    obj_val = _eval_objective(objective, assignment)
    return "optimal", assignment, obj_val, pivots_used


def _solve_strict_feasibility(
    var_order: list[str],
    bounds: dict[str, tuple[Fraction | None, Fraction | None]],
    constraints: list[tuple[dict[str, Fraction], str, Fraction]],
    max_pivots: int,
) -> tuple[str, dict[str, Fraction], int]:
    solver = SimplexSolver()
    vids: dict[str, int] = {}
    for name in var_order:
        lo, hi = bounds[name]
        lo_inf = InfVal(lo, 0) if lo is not None else None
        hi_inf = InfVal(hi, 0) if hi is not None else None
        vids[name] = solver.new_var(lo_inf, hi_inf)
    for coeffs, op, rhs in constraints:
        lin_op = "==" if op == "=" else op
        term = LinTerm(Fraction(0), {vids[k]: v for k, v in coeffs.items() if k in vids and v != 0})
        solver.add_constraint(term, lin_op, rhs)
    ok = solver.check(max_pivots=max_pivots)
    if ok is None:
        return "limit", {}, max_pivots
    if not ok:
        return "infeasible", {}, 1
    raw = solver.model(len(var_order))
    return "feasible", {name: raw[vids[name]] for name in var_order}, 1


def _initial_numeric_bounds(vars_list: list[VarSpec]) -> dict[str, tuple[Fraction | None, Fraction | None]]:
    bounds: dict[str, tuple[Fraction | None, Fraction | None]] = {}
    for var in vars_list:
        lo = _as_fraction(var.lo) if var.lo is not None else None
        hi = _as_fraction(var.hi) if var.hi is not None else None
        if var.domain:
            dom_vals = [_as_fraction(v) for v in var.domain]
            d_lo = min(dom_vals)
            d_hi = max(dom_vals)
            lo = d_lo if lo is None else max(lo, d_lo)
            hi = d_hi if hi is None else min(hi, d_hi)
        if var.kind == "int":
            if lo is not None:
                lo = Fraction(math.ceil(lo))
            if hi is not None:
                hi = Fraction(math.floor(hi))
        bounds[var.name] = (lo, hi)
    return bounds


def solve_lp_mip(
    vars: list[VarSpec],
    constraints: list[LinearConstraint],
    objective: Objective | None,
    *,
    max_bb_nodes: int = 10_000,
    max_pivots: int = 50_000,
) -> SolveResult:
    var_order = [v.name for v in vars]
    int_vars = [v.name for v in vars if v.kind == "int"]
    int_set = set(int_vars)
    root_bounds = _initial_numeric_bounds(vars)

    for name in var_order:
        lo, hi = root_bounds[name]
        if lo is not None and hi is not None and lo > hi:
            return SolveResult("infeasible", {}, (), 0)

    prepared: list[tuple[dict[str, Fraction], str, Fraction]] = []
    has_strict = False
    for c in constraints:
        tight = _tighten_int_constraint(c.coeffs, c.op, c.rhs, int_set)
        if tight is None:
            return SolveResult("infeasible", {}, (), 0)
        coeffs, op, rhs = tight
        if not coeffs:
            if not _check_relation(Fraction(0), op, rhs):
                return SolveResult("infeasible", {}, (), 0)
            continue
        if op in ("<", ">"):
            has_strict = True
        prepared.append((coeffs, op, rhs))

    if has_strict and objective is None and not int_vars:
        st, asg, steps = _solve_strict_feasibility(var_order, root_bounds, prepared, max_pivots)
        return SolveResult(st, dict(asg), (), steps)

    relaxed_constraints = [
        (coeffs, "<=" if op == "<" else (">=" if op == ">" else op), rhs)
        for coeffs, op, rhs in prepared
    ]

    if not int_vars:
        st, asg, obj_val, pivots = _solve_lp_relaxation(
            var_order, root_bounds, relaxed_constraints, objective, max_pivots
        )
        if st in ("infeasible", "unbounded", "limit"):
            return SolveResult(st, {}, (), pivots)
        if has_strict:
            for coeffs, op, rhs in prepared:
                lhs = sum((c * asg[k] for k, c in coeffs.items()), Fraction(0))
                if not _check_relation(lhs, op, rhs):
                    return SolveResult("infeasible", {}, (), pivots)
        objs = (obj_val,) if obj_val is not None else ()
        return SolveResult(st, dict(asg), objs, pivots)

    pivots_used = 0
    nodes_explored = 0
    hit_limit = False
    best_assignment: dict[str, Fraction] | None = None
    best_obj: Fraction | None = None

    def eval_node(
        node_bounds: dict[str, tuple[Fraction | None, Fraction | None]],
        node_obj: Objective | None,
    ) -> tuple[str, dict[str, Fraction], Fraction | None]:
        nonlocal pivots_used, nodes_explored
        nodes_explored += 1
        rem_pivots = max(0, max_pivots - pivots_used)
        st, asg, oval, used = _solve_lp_relaxation(
            var_order, node_bounds, relaxed_constraints, node_obj, rem_pivots
        )
        pivots_used += used
        return st, asg, oval

    root_st, root_asg, root_obj = eval_node(root_bounds, objective)
    if root_st == "infeasible":
        return SolveResult("infeasible", {}, (), pivots_used + nodes_explored)
    if root_st == "limit":
        return SolveResult("limit", {}, (), pivots_used + nodes_explored)
    if root_st == "unbounded":
        feas = solve_lp_mip(
            vars,
            constraints,
            None,
            max_bb_nodes=max(1, max_bb_nodes - nodes_explored),
            max_pivots=max(1, max_pivots - pivots_used),
        )
        total_steps = pivots_used + nodes_explored + feas.steps_used
        if feas.status in ("feasible", "optimal"):
            return SolveResult("unbounded", {}, (), total_steps)
        return SolveResult(feas.status, {}, (), total_steps)

    def first_fractional(asg: dict[str, Fraction]) -> str | None:
        chosen = None
        best_dist = None
        for name in int_vars:
            val = asg[name]
            if val.denominator != 1:
                frac = val - Fraction(math.floor(val))
                dist = abs(frac - Fraction(1, 2))
                if best_dist is None or dist < best_dist:
                    best_dist = dist
                    chosen = name
        return chosen

    def is_better(cand: Fraction, incumbent: Fraction | None) -> bool:
        if incumbent is None:
            return True
        if objective is not None and objective.direction == "max":
            return cand > incumbent
        return cand < incumbent

    def can_prune(lp_val: Fraction | None) -> bool:
        if objective is None or best_obj is None or lp_val is None:
            return False
        if objective.direction == "max":
            return lp_val <= best_obj
        return lp_val >= best_obj

    def priority_key(lp_val: Fraction | None, tie: int) -> tuple[Fraction, int]:
        if objective is None or lp_val is None:
            return (Fraction(0), tie)
        return (-lp_val if objective.direction == "max" else lp_val, tie)

    tie_counter = 0
    heap: list[tuple[tuple[Fraction, int], dict[str, tuple[Fraction | None, Fraction | None]], dict[str, Fraction], Fraction | None]] = []
    heapq.heappush(heap, (priority_key(root_obj, tie_counter), root_bounds, root_asg, root_obj))

    while heap:
        _, cur_bounds, cur_asg, cur_obj = heapq.heappop(heap)
        if can_prune(cur_obj):
            continue
        frac_var = first_fractional(cur_asg)
        if frac_var is None:
            cand_asg = cur_asg
            cand_obj = cur_obj
            if has_strict:
                ok_strict = True
                for coeffs, op, rhs in prepared:
                    lhs = sum((c * cand_asg[k] for k, c in coeffs.items()), Fraction(0))
                    if not _check_relation(lhs, op, rhs):
                        ok_strict = False
                        break
                if not ok_strict:
                    fixed_bounds = dict(cur_bounds)
                    for iname in int_vars:
                        iv = cur_asg[iname]
                        fixed_bounds[iname] = (iv, iv)
                    rem_p = max(0, max_pivots - pivots_used)
                    s_st, s_asg, s_steps = _solve_strict_feasibility(var_order, fixed_bounds, prepared, rem_p)
                    pivots_used += s_steps
                    if s_st == "limit":
                        hit_limit = True
                        break
                    if s_st != "feasible":
                        excl_children: list[dict[str, tuple[Fraction | None, Fraction | None]]] = []
                        prefix_bounds = dict(cur_bounds)
                        for iname in int_vars:
                            iv = cur_asg[iname]
                            i_lo, i_hi = prefix_bounds[iname]
                            if i_lo is None or iv - 1 >= i_lo:
                                left_b = dict(prefix_bounds)
                                left_b[iname] = (i_lo, iv - 1 if i_hi is None else min(i_hi, iv - 1))
                                excl_children.append(left_b)
                            if i_hi is None or iv + 1 <= i_hi:
                                right_b = dict(prefix_bounds)
                                right_b[iname] = (iv + 1 if i_lo is None else max(i_lo, iv + 1), i_hi)
                                excl_children.append(right_b)
                            prefix_bounds[iname] = (iv, iv)
                        for child_bounds in excl_children:
                            if nodes_explored >= max_bb_nodes or pivots_used >= max_pivots:
                                hit_limit = True
                                break
                            c_st, c_asg, c_obj = eval_node(child_bounds, objective)
                            if c_st == "limit":
                                hit_limit = True
                                break
                            if c_st == "infeasible":
                                continue
                            if c_st == "unbounded":
                                return SolveResult("unbounded", {}, (), pivots_used + nodes_explored)
                            if not can_prune(c_obj):
                                tie_counter += 1
                                heapq.heappush(heap, (priority_key(c_obj, tie_counter), child_bounds, c_asg, c_obj))
                        if hit_limit:
                            break
                        continue
                    cand_asg = s_asg
                    if objective is not None:
                        cand_obj = _eval_objective(objective, cand_asg)
            if objective is None:
                return SolveResult("feasible", dict(cand_asg), (), pivots_used + nodes_explored)
            if cand_obj is not None and is_better(cand_obj, best_obj):
                best_obj = cand_obj
                best_assignment = cand_asg
            continue

        val = cur_asg[frac_var]
        fl = Fraction(math.floor(val))
        ce = Fraction(math.ceil(val))
        cur_lo, cur_hi = cur_bounds[frac_var]
        children: list[dict[str, tuple[Fraction | None, Fraction | None]]] = []
        if cur_lo is None or fl >= cur_lo:
            left_bounds = dict(cur_bounds)
            left_bounds[frac_var] = (cur_lo, fl if cur_hi is None else min(cur_hi, fl))
            children.append(left_bounds)
        if cur_hi is None or ce <= cur_hi:
            right_bounds = dict(cur_bounds)
            right_bounds[frac_var] = (ce if cur_lo is None else max(cur_lo, ce), cur_hi)
            children.append(right_bounds)

        for child_bounds in children:
            if nodes_explored >= max_bb_nodes or pivots_used >= max_pivots:
                hit_limit = True
                break
            st, asg, oval = eval_node(child_bounds, objective)
            if st == "limit":
                hit_limit = True
                break
            if st in ("infeasible", "unbounded"):
                continue
            if can_prune(oval):
                continue
            tie_counter += 1
            heapq.heappush(heap, (priority_key(oval, tie_counter), child_bounds, asg, oval))
        if hit_limit:
            break

    total_steps = pivots_used + nodes_explored
    if hit_limit:
        objs = (best_obj,) if best_obj is not None else ()
        return SolveResult("limit", dict(best_assignment or {}), objs, total_steps)
    if best_assignment is None:
        return SolveResult("infeasible", {}, (), total_steps)
    objs = (best_obj,) if best_obj is not None else ()
    status = "optimal" if objective is not None else "feasible"
    return SolveResult(status, dict(best_assignment), objs, total_steps)


def _solve_lexicographic_lp_mip(
    model: ConstraintModel,
    max_steps: int,
) -> SolveResult:
    cur_constraints = list(model.linear)
    total_steps = 0
    if not model.objectives:
        res = solve_lp_mip(
            model.vars,
            cur_constraints,
            None,
            max_bb_nodes=max(1, max_steps),
            max_pivots=max(1, max_steps),
        )
        if res.steps_used > max_steps and res.status != "limit":
            return SolveResult("limit", dict(res.assignment), res.objective_values, res.steps_used)
        return res

    opt_vals: list[Fraction] = []
    last_assignment: dict[str, object] = {}
    for obj in model.objectives:
        budget = max(1, max_steps - total_steps)
        res = solve_lp_mip(
            model.vars,
            cur_constraints,
            obj,
            max_bb_nodes=budget,
            max_pivots=budget,
        )
        total_steps += res.steps_used
        if res.status != "optimal" or total_steps > max_steps:
            status = "limit" if total_steps > max_steps else res.status
            return SolveResult(status, res.assignment, tuple(opt_vals), total_steps)
        val = res.objective_values[0]
        opt_vals.append(val)
        last_assignment = res.assignment
        cur_constraints.append(
            LinearConstraint(
                coeffs={k: _as_fraction(v) for k, v in obj.coeffs.items()},
                op="=",
                rhs=val - _as_fraction(obj.const),
            )
        )
    return SolveResult("optimal", last_assignment, tuple(opt_vals), total_steps)


def _same_candidate(a: object, b: object) -> bool:
    if isinstance(a, bool) != isinstance(b, bool):
        return False
    return a == b


def _validate_branch_order(candidates: list[object], proposed: object) -> list[object]:
    if not isinstance(proposed, (list, tuple)) or len(proposed) != len(candidates):
        return candidates
    used = [False] * len(candidates)
    reordered: list[object] = []
    for item in proposed:
        matched_idx = -1
        for i, orig in enumerate(candidates):
            if not used[i] and _same_candidate(item, orig):
                matched_idx = i
                break
        if matched_idx == -1:
            return candidates
        used[matched_idx] = True
        reordered.append(candidates[matched_idx])
    return reordered


def _max_bipartite_cardinality(adj: list[list[int]], right_count: int) -> int:
    match_r = [-1] * right_count
    matched = 0
    for u in range(len(adj)):
        seen = [False] * right_count
        if _augment_unweighted(u, adj, seen, match_r):
            matched += 1
    return matched


def _augment_unweighted(u: int, adj: list[list[int]], seen: list[bool], match_r: list[int]) -> bool:
    for v in adj[u]:
        if seen[v]:
            continue
        seen[v] = True
        if match_r[v] == -1 or _augment_unweighted(match_r[v], adj, seen, match_r):
            match_r[v] = u
            return True
    return False


def _propagate_all_different(
    domains: dict[str, list[object]],
    groups: list[tuple[str, ...]],
    bounds: dict[str, tuple[Fraction | None, Fraction | None]] | None = None,
) -> bool:
    changed = True
    while changed:
        changed = False
        for group in groups:
            if len(set(group)) < len(group):
                return False
            fixed_vals: list[tuple[str, object]] = []
            for name in group:
                dom = domains.get(name)
                if dom is not None:
                    if not dom:
                        return False
                    if len(dom) == 1:
                        fixed_vals.append((name, dom[0]))
                elif bounds is not None and name in bounds:
                    lo, hi = bounds[name]
                    if lo is not None and hi is not None:
                        if lo > hi:
                            return False
                        if lo == hi:
                            fixed_vals.append((name, lo))
            for idx_a, (na, va) in enumerate(fixed_vals):
                for nb, vb in fixed_vals[idx_a + 1:]:
                    if _same_candidate(va, vb):
                        return False
                for other in group:
                    if other == na or other not in domains:
                        continue
                    odom = domains[other]
                    filtered = [x for x in odom if not _same_candidate(x, va)]
                    if len(filtered) != len(odom):
                        if not filtered:
                            return False
                        domains[other] = filtered
                        changed = True
            pair_map: dict[tuple[object, object], list[str]] = {}
            for name in group:
                dom = domains.get(name)
                if dom is not None and len(dom) == 2:
                    try:
                        key = (dom[0], dom[1])
                        hash(key)
                    except TypeError:
                        continue
                    pair_map.setdefault(key, []).append(name)
            for (v1, v2), holders in pair_map.items():
                if len(holders) > 2:
                    return False
                if len(holders) == 2:
                    holder_set = set(holders)
                    for other in group:
                        if other in holder_set or other not in domains:
                            continue
                        odom = domains[other]
                        filtered = [
                            x for x in odom
                            if not _same_candidate(x, v1) and not _same_candidate(x, v2)
                        ]
                        if len(filtered) != len(odom):
                            if not filtered:
                                return False
                            domains[other] = filtered
                            changed = True
    for group in groups:
        active = [name for name in group if name in domains]
        if len(active) <= 1:
            continue
        val_list: list[object] = []
        adj: list[list[int]] = []
        for name in active:
            row: list[int] = []
            for v in domains[name]:
                idx = -1
                for j, existing in enumerate(val_list):
                    if _same_candidate(v, existing):
                        idx = j
                        break
                if idx == -1:
                    idx = len(val_list)
                    val_list.append(v)
                row.append(idx)
            adj.append(row)
        if len(val_list) < len(active):
            return False
        if len(active) >= 3 and _max_bipartite_cardinality(adj, len(val_list)) < len(active):
            return False
    return True


def _propagate_linear_bounds(
    bounds: dict[str, tuple[Fraction | None, Fraction | None]],
    domains: dict[str, list[object]],
    int_set: set[str],
    constraints: list[tuple[dict[str, Fraction], str, Fraction]],
) -> bool:
    for name, dom in domains.items():
        if name in bounds:
            if not dom:
                return False
            d_lo = min(_as_fraction(v) for v in dom)
            d_hi = max(_as_fraction(v) for v in dom)
            b_lo, b_hi = bounds[name]
            n_lo = d_lo if b_lo is None else max(b_lo, d_lo)
            n_hi = d_hi if b_hi is None else min(b_hi, d_hi)
            if n_lo > n_hi:
                return False
            bounds[name] = (n_lo, n_hi)

    expanded: list[tuple[dict[str, Fraction], str, Fraction]] = []
    for coeffs, op, rhs in constraints:
        if op == "=":
            expanded.append((coeffs, "<=", rhs))
            expanded.append(({k: -v for k, v in coeffs.items()}, "<=", -rhs))
        elif op == ">=":
            expanded.append(({k: -v for k, v in coeffs.items()}, "<=", -rhs))
        elif op == ">":
            expanded.append(({k: -v for k, v in coeffs.items()}, "<", -rhs))
        else:
            expanded.append((coeffs, op, rhs))

    changed = True
    passes = 0
    while changed and passes < 64:
        changed = False
        passes += 1
        for coeffs, op, rhs in expanded:
            if op == "!=":
                unfixed = []
                fixed_sum = Fraction(0)
                for k, c in coeffs.items():
                    lo, hi = bounds[k]
                    if lo is not None and hi is not None and lo == hi:
                        fixed_sum += c * lo
                    else:
                        unfixed.append((k, c))
                if not unfixed:
                    if fixed_sum == rhs:
                        return False
                elif len(unfixed) == 1:
                    k, c = unfixed[0]
                    forbid = (rhs - fixed_sum) / c
                    if k in domains:
                        old_dom = domains[k]
                        new_dom = [v for v in old_dom if _as_fraction(v) != forbid]
                        if len(new_dom) != len(old_dom):
                            if not new_dom:
                                return False
                            domains[k] = new_dom
                            bounds[k] = (min(_as_fraction(v) for v in new_dom), max(_as_fraction(v) for v in new_dom))
                            changed = True
                continue

            strict = op == "<"
            min_terms: dict[str, Fraction | None] = {}
            missing_min: list[str] = []
            total_min = Fraction(0)
            for k, c in coeffs.items():
                lo, hi = bounds[k]
                if c > 0:
                    if lo is None:
                        min_terms[k] = None
                        missing_min.append(k)
                    else:
                        t = c * lo
                        min_terms[k] = t
                        total_min += t
                else:
                    if hi is None:
                        min_terms[k] = None
                        missing_min.append(k)
                    else:
                        t = c * hi
                        min_terms[k] = t
                        total_min += t

            if not missing_min:
                if total_min > rhs or (strict and total_min >= rhs):
                    return False

            if len(missing_min) > 1:
                continue

            for k, c in coeffs.items():
                if missing_min and missing_min[0] != k:
                    continue
                other_min = total_min if min_terms[k] is None else (total_min - min_terms[k])
                rem = rhs - other_min
                lo, hi = bounds[k]
                if c > 0:
                    cand = rem / c
                    if k in int_set:
                        new_hi = Fraction(math.ceil(cand) - 1) if strict else Fraction(math.floor(cand))
                    else:
                        new_hi = cand
                    if hi is None or new_hi < hi:
                        if lo is not None and lo > new_hi:
                            return False
                        bounds[k] = (lo, new_hi)
                        changed = True
                        if k in domains:
                            new_dom = [v for v in domains[k] if _as_fraction(v) <= new_hi]
                            if not new_dom:
                                return False
                            domains[k] = new_dom
                            bounds[k] = (min(_as_fraction(v) for v in new_dom), max(_as_fraction(v) for v in new_dom))
                else:
                    cand = rem / c
                    if k in int_set:
                        new_lo = Fraction(math.floor(cand) + 1) if strict else Fraction(math.ceil(cand))
                    else:
                        new_lo = cand
                    if lo is None or new_lo > lo:
                        if hi is not None and new_lo > hi:
                            return False
                        bounds[k] = (new_lo, hi)
                        changed = True
                        if k in domains:
                            new_dom = [v for v in domains[k] if _as_fraction(v) >= new_lo]
                            if not new_dom:
                                return False
                            domains[k] = new_dom
                            bounds[k] = (min(_as_fraction(v) for v in new_dom), max(_as_fraction(v) for v in new_dom))
    return True


def _objective_upper_bound(
    obj: Objective,
    bounds: dict[str, tuple[Fraction | None, Fraction | None]],
) -> Fraction | None:
    if obj.eval_fn is not None:
        return None
    sign = Fraction(1) if obj.direction == "max" else Fraction(-1)
    total = _as_fraction(obj.const) * sign
    for name, coeff in obj.coeffs.items():
        c = _as_fraction(coeff) * sign
        if c == 0:
            continue
        lo, hi = bounds.get(name, (None, None))
        if c > 0:
            if hi is None:
                return None
            total += c * hi
        else:
            if lo is None:
                return None
            total += c * lo
    return total


def _is_pure_lp_mip(model: ConstraintModel, branch_scorer: object) -> bool:
    if branch_scorer is not None:
        return False
    if model.all_different or model.predicates:
        return False
    for obj in model.objectives:
        if obj.eval_fn is not None:
            return False
    for v in model.vars:
        if v.kind not in ("int", "rat"):
            return False
        if v.domain:
            return False
    for c in model.linear:
        if _normalize_op(c.op) == "!=":
            return False
    return True


def solve_model(
    model: ConstraintModel,
    *,
    max_steps: int = 100_000,
    branch_scorer: Callable[[dict[str, object], str, list[object]], list[object]] | None = None,
    max_guidance_calls: int = 0,
) -> SolveResult:
    if _is_pure_lp_mip(model, branch_scorer):
        return _solve_lexicographic_lp_mip(model, max_steps)

    numeric_vars: list[VarSpec] = []
    rat_vars: list[VarSpec] = []
    int_set: set[str] = set()
    bounds: dict[str, tuple[Fraction | None, Fraction | None]] = {}
    domains: dict[str, list[object]] = {}
    var_order: list[str] = []
    assign_groups: dict[str, list[tuple[object, str]]] = {}
    subset_bits: dict[str, list[tuple[object, str]]] = {}
    large_int_vars: set[str] = set()

    for var in model.vars:
        if var.kind == "int":
            numeric_vars.append(var)
            int_set.add(var.name)
            var_order.append(var.name)
            lo = _as_fraction(var.lo) if var.lo is not None else None
            hi = _as_fraction(var.hi) if var.hi is not None else None
            if var.domain:
                vals = [_as_fraction(v) for v in var.domain]
                if lo is not None:
                    vals = [v for v in vals if v >= lo]
                if hi is not None:
                    vals = [v for v in vals if v <= hi]
                if not vals:
                    return SolveResult("infeasible", {}, (), 0)
                domains[var.name] = list(vals)
                bounds[var.name] = (min(vals), max(vals))
            else:
                if lo is not None:
                    lo = Fraction(math.ceil(lo))
                if hi is not None:
                    hi = Fraction(math.floor(hi))
                if lo is not None and hi is not None and lo > hi:
                    return SolveResult("infeasible", {}, (), 0)
                bounds[var.name] = (lo, hi)
                if lo is not None and hi is not None and int(hi - lo) + 1 <= 256:
                    domains[var.name] = [Fraction(v) for v in range(int(lo), int(hi) + 1)]
                else:
                    large_int_vars.add(var.name)
        elif var.kind == "rat":
            numeric_vars.append(var)
            lo = _as_fraction(var.lo) if var.lo is not None else None
            hi = _as_fraction(var.hi) if var.hi is not None else None
            if var.domain:
                vals = [_as_fraction(v) for v in var.domain]
                if lo is not None:
                    vals = [v for v in vals if v >= lo]
                if hi is not None:
                    vals = [v for v in vals if v <= hi]
                if not vals:
                    return SolveResult("infeasible", {}, (), 0)
                var_order.append(var.name)
                domains[var.name] = list(vals)
                bounds[var.name] = (min(vals), max(vals))
            else:
                if lo is not None and hi is not None and lo > hi:
                    return SolveResult("infeasible", {}, (), 0)
                rat_vars.append(var)
                bounds[var.name] = (lo, hi)
        elif var.kind == "choice":
            if not var.domain:
                return SolveResult("infeasible", {}, (), 0)
            var_order.append(var.name)
            domains[var.name] = list(var.domain)
        elif var.kind == "subset":
            items = tuple(var.domain)
            if len(items) <= 8:
                subsets: list[object] = []
                for r in range(len(items) + 1):
                    for combo in itertools.combinations(items, r):
                        subsets.append(combo)
                var_order.append(var.name)
                domains[var.name] = subsets
            else:
                slots: list[tuple[object, str]] = []
                for idx, elem in enumerate(items):
                    slot_name = f"__sub_{var.name}_{idx}"
                    var_order.append(slot_name)
                    domains[slot_name] = [False, True]
                    slots.append((elem, slot_name))
                subset_bits[var.name] = slots
        elif var.kind == "assign":
            if var.keys and not var.domain:
                return SolveResult("infeasible", {}, (), 0)
            slots = []
            for idx, key in enumerate(var.keys):
                slot_name = f"__asg_{var.name}_{idx}"
                var_order.append(slot_name)
                domains[slot_name] = list(var.domain)
                slots.append((key, slot_name))
            assign_groups[var.name] = slots
        else:
            raise ValueError(f"Unsupported variable kind: {var.kind}")

    all_diff_groups: list[tuple[str, ...]] = []
    extra_neq_linear: list[LinearConstraint] = []
    rat_names = {v.name for v in rat_vars}
    num_names_set = {v.name for v in numeric_vars}
    for group in model.all_different:
        if len(set(group)) < len(group):
            return SolveResult("infeasible", {}, (), 0)
        if len(group) == 1 and group[0] in assign_groups:
            slot_names = tuple(slot_name for _, slot_name in assign_groups[group[0]])
            if len(slot_names) > 1:
                all_diff_groups.append(slot_names)
        else:
            all_diff_groups.append(group)
            if any(g in rat_names for g in group):
                for idx_a in range(len(group)):
                    for idx_b in range(idx_a + 1, len(group)):
                        ga, gb = group[idx_a], group[idx_b]
                        if ga in num_names_set and gb in num_names_set:
                            extra_neq_linear.append(
                                LinearConstraint({ga: Fraction(1), gb: Fraction(-1)}, "!=", Fraction(0))
                            )

    prepared_linear: list[tuple[dict[str, Fraction], str, Fraction]] = []
    for c in list(model.linear) + extra_neq_linear:
        tight = _tighten_int_constraint(c.coeffs, c.op, c.rhs, int_set)
        if tight is None:
            return SolveResult("infeasible", {}, (), 0)
        coeffs, op, rhs = tight
        if not coeffs:
            if not _check_relation(Fraction(0), op, rhs):
                return SolveResult("infeasible", {}, (), 0)
            continue
        prepared_linear.append((coeffs, op, rhs))

    if prepared_linear:
        if not _propagate_linear_bounds(bounds, domains, int_set, prepared_linear):
            return SolveResult("infeasible", {}, (), 0)
        for name in list(large_int_vars):
            lo, hi = bounds[name]
            if lo is not None and hi is not None and int(hi - lo) + 1 <= 256:
                domains[name] = [Fraction(v) for v in range(int(lo), int(hi) + 1)]
                large_int_vars.remove(name)

    if all_diff_groups and not _propagate_all_different(domains, all_diff_groups, bounds):
        return SolveResult("infeasible", {}, (), 0)

    def build_user_assignment(
        cur_domains: dict[str, list[object]],
        cur_bounds: dict[str, tuple[Fraction | None, Fraction | None]],
        rat_values: dict[str, Fraction] | None = None,
    ) -> dict[str, object]:
        out: dict[str, object] = {}
        for var in model.vars:
            if var.name in assign_groups:
                mapping: dict[object, object] = {}
                complete = True
                for key, slot_name in assign_groups[var.name]:
                    dom = cur_domains[slot_name]
                    if len(dom) == 1:
                        mapping[key] = dom[0]
                    else:
                        complete = False
                if complete:
                    out[var.name] = mapping
            elif var.name in subset_bits:
                picked = []
                complete = True
                for elem, slot_name in subset_bits[var.name]:
                    dom = cur_domains[slot_name]
                    if len(dom) == 1:
                        if dom[0]:
                            picked.append(elem)
                    else:
                        complete = False
                if complete:
                    out[var.name] = tuple(picked)
            elif rat_values is not None and var.name in rat_values:
                out[var.name] = rat_values[var.name]
            elif var.name in cur_domains:
                if len(cur_domains[var.name]) == 1:
                    out[var.name] = cur_domains[var.name][0]
            elif var.name in cur_bounds:
                lo, hi = cur_bounds[var.name]
                if lo is not None and hi is not None and lo == hi:
                    out[var.name] = lo
        return out

    def solve_continuous_tail(
        cur_domains: dict[str, list[object]],
        cur_bounds: dict[str, tuple[Fraction | None, Fraction | None]],
    ) -> tuple[str, dict[str, Fraction]]:
        nonlocal steps_used
        if not rat_vars:
            return "ok", {}
        tail_vars = [
            VarSpec(v.name, "rat", lo=cur_bounds[v.name][0], hi=cur_bounds[v.name][1])
            for v in rat_vars
        ]
        eq_ineq_constraints: list[LinearConstraint] = []
        neq_constraints: list[LinearConstraint] = []
        for coeffs, op, rhs in prepared_linear:
            rem_coeffs: dict[str, Fraction] = {}
            adj_rhs = rhs
            for k, c in coeffs.items():
                if k in cur_domains and len(cur_domains[k]) == 1:
                    adj_rhs -= c * _as_fraction(cur_domains[k][0])
                elif k in cur_bounds and cur_bounds[k][0] is not None and cur_bounds[k][0] == cur_bounds[k][1]:
                    adj_rhs -= c * cur_bounds[k][0]
                else:
                    rem_coeffs[k] = c
            if not rem_coeffs:
                if not _check_relation(Fraction(0), op, adj_rhs):
                    return "infeasible", {}
            elif op == "!=":
                neq_constraints.append(LinearConstraint(rem_coeffs, "!=", adj_rhs))
            else:
                eq_ineq_constraints.append(LinearConstraint(rem_coeffs, op, adj_rhs))
        tail_objectives: list[Objective] = []
        for obj in model.objectives:
            rem_c = {k: _as_fraction(c) for k, c in obj.coeffs.items() if any(v.name == k for v in rat_vars)}
            if rem_c:
                tail_objectives.append(Objective(obj.direction, rem_c, Fraction(0)))

        def _solve_tail_branch(
            base_cs: list[LinearConstraint],
            rem_neqs: list[LinearConstraint],
        ) -> tuple[str, dict[str, Fraction], tuple[Fraction, ...] | None]:
            nonlocal steps_used
            if steps_used >= max_steps:
                return "limit", {}, None
            if not rem_neqs:
                sub_model = ConstraintModel(
                    vars=tail_vars,
                    linear=base_cs,
                    objectives=tail_objectives,
                )
                res = _solve_lexicographic_lp_mip(sub_model, max(1, max_steps - steps_used))
                steps_used += res.steps_used
                if res.status in ("optimal", "feasible"):
                    asg = {k: _as_fraction(v) for k, v in res.assignment.items()}
                    rk = _objective_rank(tail_objectives, tuple(_eval_objective(o, asg) for o in tail_objectives)) if tail_objectives else ()
                    return "ok", asg, rk
                return res.status, {}, None
            first = rem_neqs[0]
            rest = rem_neqs[1:]
            best_b_asg: dict[str, Fraction] | None = None
            best_b_rk: tuple[Fraction, ...] | None = None
            any_limit = False
            for split_op in ("<", ">"):
                br_cs = base_cs + [LinearConstraint(first.coeffs, split_op, first.rhs)]
                st_b, asg_b, rk_b = _solve_tail_branch(br_cs, rest)
                if st_b == "unbounded":
                    return "unbounded", {}, None
                if st_b == "limit":
                    any_limit = True
                    continue
                if st_b == "ok":
                    if not tail_objectives:
                        return "ok", asg_b, ()
                    if best_b_rk is None or (rk_b is not None and rk_b > best_b_rk):
                        best_b_rk = rk_b
                        best_b_asg = asg_b
            if best_b_asg is not None:
                return "ok", best_b_asg, best_b_rk
            if any_limit:
                return "limit", {}, None
            return "infeasible", {}, None

        st_out, asg_out, _ = _solve_tail_branch(eq_ineq_constraints, neq_constraints)
        return st_out, asg_out

    steps_used = 0
    guidance_calls = 0
    hit_limit = False
    hit_unbounded = False
    best_assignment: dict[str, object] | None = None
    best_obj_vals: tuple[Fraction, ...] | None = None
    best_rank: tuple[Fraction, ...] | None = None

    def _check_user_all_different(asg: dict[str, object]) -> bool:
        for group in model.all_different:
            if len(group) == 1 and group[0] in assign_groups:
                mapping = asg.get(group[0])
                if isinstance(mapping, dict):
                    vals = list(mapping.values())
                    for idx_a in range(len(vals)):
                        for idx_b in range(idx_a + 1, len(vals)):
                            if _same_candidate(vals[idx_a], vals[idx_b]):
                                return False
            else:
                for idx_a in range(len(group)):
                    for idx_b in range(idx_a + 1, len(group)):
                        if _same_candidate(asg.get(group[idx_a]), asg.get(group[idx_b])):
                            return False
        return True

    def linear_relaxation_feasible(
        cur_bounds: dict[str, tuple[Fraction | None, Fraction | None]],
    ) -> bool:
        if not prepared_linear or len(prepared_linear) < 2:
            return True
        if any(op == "!=" for _, op, _ in prepared_linear):
            return True
        num_names = [v.name for v in numeric_vars]
        if not num_names:
            return True
        st, _, _ = _solve_strict_feasibility(num_names, cur_bounds, prepared_linear, 2000)
        return st != "infeasible"

    def search(
        cur_domains: dict[str, list[object]],
        cur_bounds: dict[str, tuple[Fraction | None, Fraction | None]],
        depth: int,
    ) -> bool:
        nonlocal steps_used, guidance_calls, hit_limit, hit_unbounded
        nonlocal best_assignment, best_obj_vals, best_rank

        if steps_used >= max_steps:
            hit_limit = True
            return False
        steps_used += 1

        if prepared_linear:
            if not _propagate_linear_bounds(cur_bounds, cur_domains, int_set, prepared_linear):
                return False
        if all_diff_groups:
            if not _propagate_all_different(cur_domains, all_diff_groups, cur_bounds):
                return False

        if model.objectives and best_rank is not None:
            ub0 = _objective_upper_bound(model.objectives[0], cur_bounds)
            if ub0 is not None:
                if len(model.objectives) == 1:
                    if ub0 <= best_rank[0]:
                        return False
                else:
                    if ub0 < best_rank[0]:
                        return False

        if depth <= 6 and not linear_relaxation_feasible(cur_bounds):
            return False

        chosen_var: str | None = None
        chosen_size: int | None = None
        for name in var_order:
            if name in cur_domains:
                sz = len(cur_domains[name])
                if sz == 0:
                    return False
                if sz > 1:
                    if chosen_size is None or sz < chosen_size:
                        chosen_size = sz
                        chosen_var = name
                        if sz == 2:
                            break
            elif name in cur_bounds:
                lo, hi = cur_bounds[name]
                if lo is not None and hi is not None:
                    if lo > hi:
                        return False
                    if lo == hi:
                        continue
                    sz = int(hi - lo) + 1
                    if chosen_size is None or sz < chosen_size:
                        chosen_size = sz
                        chosen_var = name
                else:
                    if chosen_var is None:
                        chosen_var = name

        if chosen_var is None:
            tail_st, rat_vals = solve_continuous_tail(cur_domains, cur_bounds)
            if tail_st == "unbounded":
                hit_unbounded = True
                return True
            if tail_st == "limit":
                hit_limit = True
                return False
            if tail_st != "ok":
                return False
            asg = build_user_assignment(cur_domains, cur_bounds, rat_vals)
            for coeffs, op, rhs in prepared_linear:
                lhs = sum((c * _as_fraction(asg[k]) for k, c in coeffs.items()), Fraction(0))
                if not _check_relation(lhs, op, rhs):
                    return False
            if model.all_different and not _check_user_all_different(asg):
                return False
            for pred in model.predicates:
                if not pred(asg):
                    return False
            if not model.objectives:
                best_assignment = asg
                best_obj_vals = ()
                return True
            vals = tuple(_eval_objective(obj, asg) for obj in model.objectives)
            rank = _objective_rank(model.objectives, vals)
            if best_rank is None or rank > best_rank:
                best_rank = rank
                best_obj_vals = vals
                best_assignment = asg
            return False

        if chosen_var in cur_domains:
            candidates = list(cur_domains[chosen_var])
            if (
                branch_scorer is not None
                and depth <= 4
                and guidance_calls < max_guidance_calls
                and len(candidates) > 1
            ):
                guidance_calls += 1
                partial = build_user_assignment(cur_domains, cur_bounds)
                try:
                    proposed = branch_scorer(partial, chosen_var, list(candidates))
                    candidates = _validate_branch_order(candidates, proposed)
                except EnglishError:
                    raise
                except Exception:
                    pass
            for val in candidates:
                next_domains = {k: list(v) for k, v in cur_domains.items()}
                next_bounds = dict(cur_bounds)
                next_domains[chosen_var] = [val]
                if chosen_var in next_bounds:
                    fv = _as_fraction(val)
                    next_bounds[chosen_var] = (fv, fv)
                if search(next_domains, next_bounds, depth + 1):
                    return True
                if hit_limit:
                    return False
            return False

        lo, hi = cur_bounds[chosen_var]
        if lo is not None and hi is not None:
            if int(hi - lo) + 1 <= 256:
                next_domains = {k: list(v) for k, v in cur_domains.items()}
                next_domains[chosen_var] = [Fraction(v) for v in range(int(lo), int(hi) + 1)]
                return search(next_domains, dict(cur_bounds), depth)
            mid = Fraction(math.floor((lo + hi) / 2))
            splits = [(lo, mid), (mid + 1, hi)]
        elif lo is not None:
            splits = [(lo, lo), (lo + 1, None)]
        elif hi is not None:
            splits = [(hi, hi), (None, hi - 1)]
        else:
            splits = [(Fraction(0), None), (None, Fraction(-1))]

        for s_lo, s_hi in splits:
            next_domains = {k: list(v) for k, v in cur_domains.items()}
            next_bounds = dict(cur_bounds)
            next_bounds[chosen_var] = (s_lo, s_hi)
            if search(next_domains, next_bounds, depth + 1):
                return True
            if hit_limit:
                return False
        return False

    search(domains, bounds, 0)

    if hit_unbounded:
        return SolveResult("unbounded", {}, (), steps_used, guidance_calls=guidance_calls)
    if hit_limit:
        return SolveResult("limit", dict(best_assignment or {}), best_obj_vals or (), steps_used,
                           guidance_calls=guidance_calls)
    if best_assignment is None:
        return SolveResult("infeasible", {}, (), steps_used, guidance_calls=guidance_calls)
    status = "optimal" if model.objectives else "feasible"
    return SolveResult(status, best_assignment, best_obj_vals or (), steps_used,
                       guidance_calls=guidance_calls)


def solve_max_weight_matching(
    left_ids: list[int],
    right_ids: list[int],
    edges: list[tuple[int, int, Fraction]],
) -> list[tuple[int, int, Fraction]]:
    lefts = sorted(set(left_ids))
    rights = sorted(set(right_ids))
    if not lefts or not rights or not edges:
        return []

    left_index = {lid: i + 1 for i, lid in enumerate(lefts)}
    right_index = {rid: j + 1 for j, rid in enumerate(rights)}
    edge_map: dict[tuple[int, int], Fraction] = {}
    max_w = Fraction(0)

    for lid, rid, weight in edges:
        if lid not in left_index or rid not in right_index:
            continue
        w = _as_fraction(weight)
        if w <= 0:
            continue
        pair = (left_index[lid], right_index[rid])
        if pair not in edge_map or w > edge_map[pair]:
            edge_map[pair] = w
            if w > max_w:
                max_w = w

    if not edge_map:
        return []

    size = max(len(lefts), len(rights))
    scale = math.lcm(*(w.denominator for w in edge_map.values()))
    cost = [[int(max_w * scale)] * (size + 1) for _ in range(size + 1)]
    for (i, j), w in edge_map.items():
        cost[i][j] = int((max_w - w) * scale)

    u = [0] * (size + 1)
    v = [0] * (size + 1)
    p = [0] * (size + 1)
    way = [0] * (size + 1)

    for i in range(1, size + 1):
        p[0] = i
        j0 = 0
        minv: list[int | None] = [None] * (size + 1)
        used = [False] * (size + 1)
        while True:
            used[j0] = True
            i0 = p[j0]
            delta: int | None = None
            j1 = 0
            for j in range(1, size + 1):
                if not used[j]:
                    cur = cost[i0][j] - u[i0] - v[j]
                    if minv[j] is None or cur < minv[j]:
                        minv[j] = cur
                        way[j] = j0
                    if delta is None or minv[j] < delta:
                        delta = minv[j]
                        j1 = j
            assert delta is not None
            for j in range(size + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                elif minv[j] is not None:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while True:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
            if j0 == 0:
                break

    matched: list[tuple[int, int, Fraction]] = []
    for j in range(1, len(rights) + 1):
        i = p[j]
        if 1 <= i <= len(lefts) and (i, j) in edge_map:
            matched.append((lefts[i - 1], rights[j - 1], edge_map[(i, j)]))
    matched.sort(key=lambda item: (item[0], item[1]))
    return matched


def _expand_neq_paths(paths: list[list[LinearConstraint]]) -> list[list[LinearConstraint]]:
    expanded: list[list[LinearConstraint]] = []
    for path in paths:
        branches: list[list[LinearConstraint]] = [[]]
        for c in path:
            op = _normalize_op(c.op)
            if op == "!=":
                left = [b + [LinearConstraint(c.coeffs, "<", c.rhs, c.label)] for b in branches]
                right = [b + [LinearConstraint(c.coeffs, ">", c.rhs, c.label)] for b in branches]
                branches = left + right
            else:
                for b in branches:
                    b.append(LinearConstraint(c.coeffs, op, c.rhs, c.label))
        expanded.extend(branches)
    return expanded


def _solve_single_recourse_path(
    current_frac: dict[str, Fraction],
    act_vars: list[str],
    path: list[LinearConstraint],
    strict_eps: Fraction = Fraction(0),
    integer_vars: set[str] | None = None,
    integer_steps: dict[str, Fraction] | None = None,
) -> dict[str, Fraction] | None:
    lp_vars: list[VarSpec] = []
    dp_names: dict[str, str] = {}
    dm_names: dict[str, str] = {}
    obj_coeffs: dict[str, Fraction] = {}

    integer_vars = integer_vars or set()
    integer_steps = integer_steps or {}
    for idx, name in enumerate(act_vars):
        dp = f"__dp_{idx}"
        dm = f"__dm_{idx}"
        dp_names[name] = dp
        dm_names[name] = dm
        step = integer_steps.get(name, Fraction(1) if name in integer_vars else None)
        kind = "int" if step is not None else "rat"
        step = step or Fraction(1)
        lp_vars.append(VarSpec(dp, kind, lo=Fraction(0)))
        lp_vars.append(VarSpec(dm, kind, lo=Fraction(0)))
        obj_coeffs[dp] = step
        obj_coeffs[dm] = step

    lp_constraints: list[LinearConstraint] = []
    for c in path:
        op = _normalize_op(c.op)
        rhs = _as_fraction(c.rhs)
        coeffs: dict[str, Fraction] = {}
        for var_name, raw_coeff in c.coeffs.items():
            coeff = _as_fraction(raw_coeff)
            if coeff == 0:
                continue
            rhs -= coeff * current_frac.get(var_name, Fraction(0))
            if var_name in dp_names:
                step = integer_steps.get(var_name, Fraction(1) if var_name in integer_vars else None) or Fraction(1)
                coeffs[dp_names[var_name]] = coeff * step
                coeffs[dm_names[var_name]] = -coeff * step
        if op == "<":
            op = "<="
            rhs -= strict_eps
        elif op == ">":
            op = ">="
            rhs += strict_eps
        lp_constraints.append(LinearConstraint(coeffs, op, rhs, c.label))

    objective = Objective("min", obj_coeffs, Fraction(0))
    res = solve_lp_mip(lp_vars, lp_constraints, objective)
    if res.status not in ("optimal", "feasible"):
        return None
    deltas: dict[str, Fraction] = {}
    for name in act_vars:
        step = integer_steps.get(name, Fraction(1) if name in integer_vars else None) or Fraction(1)
        delta = step * (_as_fraction(res.assignment[dp_names[name]]) - _as_fraction(res.assignment[dm_names[name]]))
        if delta != 0:
            deltas[name] = delta
    return deltas


def _recourse_satisfies_path(
    current_frac: dict[str, Fraction],
    deltas: dict[str, Fraction],
    path: list[LinearConstraint],
) -> bool:
    for c in path:
        lhs = Fraction(0)
        for name, coeff in c.coeffs.items():
            val = current_frac.get(name, Fraction(0)) + deltas.get(name, Fraction(0))
            lhs += _as_fraction(coeff) * val
        if not _check_relation(lhs, c.op, _as_fraction(c.rhs)):
            return False
    return True


def solve_min_l1_recourse(
    current: dict[str, Fraction],
    actionable: set[str],
    target_paths: list[list[LinearConstraint]],
    integer_vars: set[str] | None = None,
    integer_steps: dict[str, Fraction] | None = None,
) -> list[dict[str, Fraction]]:
    current_frac = {k: _as_fraction(v) for k, v in current.items()}
    act_vars = sorted(actionable)
    expanded_paths = _expand_neq_paths(target_paths)

    candidates: list[dict[str, Fraction]] = []
    seen: set[tuple[tuple[str, Fraction], ...]] = set()

    for path in expanded_paths:
        has_strict = any(_normalize_op(c.op) in ("<", ">") for c in path)
        sol = _solve_single_recourse_path(current_frac, act_vars, path, Fraction(0), integer_vars, integer_steps)
        if sol is None:
            continue
        if has_strict and not _recourse_satisfies_path(current_frac, sol, path):
            sol = None
            for eps in (Fraction(1, 1000000), Fraction(1, 10000), Fraction(1, 1000), Fraction(1, 100), Fraction(1)):
                trial = _solve_single_recourse_path(current_frac, act_vars, path, eps, integer_vars, integer_steps)
                if trial is not None and _recourse_satisfies_path(current_frac, trial, path):
                    sol = trial
                    break
            if sol is None:
                continue
        key = tuple(sorted(sol.items()))
        if key not in seen:
            seen.add(key)
            candidates.append(sol)

    candidates.sort(
        key=lambda rec: (
            sum((abs(v) for v in rec.values()), Fraction(0)),
            len(rec),
            tuple(sorted(rec.items())),
        )
    )
    return candidates


def normal_cdf(x: float, mean: float, sd: float) -> float:
    sd_f = float(sd)
    if sd_f <= 0.0:
        raise ValueError("Standard deviation must be positive.")
    return 0.5 * (1.0 + math.erf((float(x) - float(mean)) / (sd_f * math.sqrt(2.0))))


def normal_quantile_bounds(p: Fraction) -> tuple[Fraction, Fraction]:
    p_frac = _as_fraction(p)
    if p_frac <= 0 or p_frac >= 1:
        raise ValueError("Probability must lie strictly between 0 and 1.")
    if p_frac == Fraction(1, 2):
        return (Fraction(0), Fraction(0))

    target = float(p_frac)
    target_lo = math.nextafter(target, -math.inf)
    target_hi = math.nextafter(target, math.inf)

    lo_a = Fraction(-8)
    lo_b = Fraction(8)
    while normal_cdf(float(lo_a), 0.0, 1.0) > target_lo and lo_a > -64:
        lo_a *= 2
    while normal_cdf(float(lo_b), 0.0, 1.0) < target_hi and lo_b < 64:
        lo_b *= 2

    scale = 10_000_000
    tol = Fraction(1, scale)

    a_lo, b_lo = lo_a, lo_b
    for _ in range(60):
        if b_lo - a_lo <= tol:
            break
        mid = (a_lo + b_lo) / 2
        if normal_cdf(float(mid), 0.0, 1.0) < target_lo:
            a_lo = mid
        else:
            b_lo = mid

    a_hi, b_hi = lo_a, lo_b
    for _ in range(60):
        if b_hi - a_hi <= tol:
            break
        mid = (a_hi + b_hi) / 2
        if normal_cdf(float(mid), 0.0, 1.0) > target_hi:
            b_hi = mid
        else:
            a_hi = mid

    lo = Fraction(math.floor(a_lo * scale), scale)
    hi = Fraction(math.ceil(b_hi * scale), scale)

    while normal_cdf(float(lo), 0.0, 1.0) > target and lo > -64:
        lo -= tol
    while normal_cdf(float(hi), 0.0, 1.0) < target and hi < 64:
        hi += tol

    return (lo, hi)


def tight_interval_bounds(
    expr_coeffs: dict[int, Fraction],
    const: Fraction,
    var_bounds: dict[int, tuple[Fraction, Fraction]],
) -> tuple[Fraction, Fraction]:
    lo = _as_fraction(const)
    hi = lo
    for vid, coeff in expr_coeffs.items():
        c = _as_fraction(coeff)
        if c == 0:
            continue
        v_lo_raw, v_hi_raw = var_bounds[vid]
        v_lo = _as_fraction(v_lo_raw)
        v_hi = _as_fraction(v_hi_raw)
        if v_lo > v_hi:
            raise ValueError("Lower bound cannot exceed upper bound.")
        if c > 0:
            lo += c * v_lo
            hi += c * v_hi
        else:
            lo += c * v_hi
            hi += c * v_lo
    return (lo, hi)
