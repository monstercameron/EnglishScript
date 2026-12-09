from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction


MAX_PATHS = 256
MAX_UNKNOWNS = 64
_MISSING = object()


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


def pick_nice_value(lo, lo_strict, hi, hi_strict, current, preferred=()):
    def inside(x):
        if lo is not None:
            if x < lo or (lo_strict and x == lo):
                return False
        if hi is not None:
            if x > hi or (hi_strict and x == hi):
                return False
        return True

    for cand in preferred:
        if inside(cand):
            return cand
    if lo is not None and hi is not None and lo == hi and not lo_strict and not hi_strict:
        return lo
    for cand in (Fraction(0), Fraction(1), Fraction(-1), Fraction(10), Fraction(100)):
        if inside(cand):
            return cand
    if lo is not None and not lo_strict and inside(lo):
        if lo.denominator in (1, 2, 4, 5, 10, 20, 25, 50, 100):
            return lo
    if hi is not None and not hi_strict and inside(hi):
        if hi.denominator in (1, 2, 4, 5, 10, 20, 25, 50, 100):
            return hi
    for denom in (1, 10, 20, 100):
        if lo is not None:
            n = int(lo * denom)
            for k in (n - 1, n, n + 1, n + 2):
                cand = Fraction(k, denom)
                if inside(cand):
                    return cand
        if hi is not None:
            n = int(hi * denom)
            for k in (n + 1, n, n - 1, n - 2):
                cand = Fraction(k, denom)
                if inside(cand):
                    return cand
    return current


def nice_label(name, use_the=True):
    if not name:
        return name
    if len(name) == 1 and name.isalpha():
        return name
    if name.startswith("the ") or "'" in name:
        return name
    return f"the {name}" if use_the else name


@dataclass(frozen=True)
class SymMeta:
    vid: int
    kind: str
    type_: str
    label: str
    domain: tuple = ()
    source: str = ""
    question: str = ""
    subject: str = ""
    choices: tuple = ()
    scale: bool = False
    is_likelihood: bool = False


class PathState:
    def __init__(self, metas=None, lin=None, eqs=None, neqs=None, domains=None,
                 env=None, fields=None, adjs=None, old_env=None, old_fields=None,
                 written_env=None, written_fields=None, known_judges=None,
                 thing_kinds=None, thing_labels=None, exact_things=None,
                 not_kinds=None, recent_vars=None, role_names=None, next_thing=0,
                 var_types=None):
        self.metas = list(metas) if metas is not None else []
        self.lin = list(lin) if lin is not None else []
        self.eqs = list(eqs) if eqs is not None else []
        self.neqs = list(neqs) if neqs is not None else []
        self.domains = {k: set(v) for k, v in (domains or {}).items()}
        self.env = dict(env) if env is not None else {}
        self.fields = dict(fields) if fields is not None else {}
        self.adjs = dict(adjs) if adjs is not None else {}
        self.old_env = dict(old_env) if old_env is not None else {}
        self.old_fields = dict(old_fields) if old_fields is not None else {}
        self.written_env = set(written_env) if written_env is not None else set()
        self.written_fields = set(written_fields) if written_fields is not None else set()
        self.known_judges = dict(known_judges) if known_judges is not None else {}
        self.thing_kinds = dict(thing_kinds) if thing_kinds is not None else {}
        self.thing_labels = dict(thing_labels) if thing_labels is not None else {}
        self.exact_things = set(exact_things) if exact_things is not None else set()
        self.not_kinds = {k: set(v) for k, v in (not_kinds or {}).items()}
        self.recent_vars = list(recent_vars) if recent_vars is not None else []
        self.role_names = list(role_names) if role_names is not None else []
        self.next_thing = next_thing
        self.var_types = dict(var_types) if var_types is not None else {}

    def copy(self):
        return PathState(
            self.metas, self.lin, self.eqs, self.neqs, self.domains,
            self.env, self.fields, self.adjs, self.old_env, self.old_fields,
            self.written_env, self.written_fields, self.known_judges,
            self.thing_kinds, self.thing_labels, self.exact_things,
            self.not_kinds, self.recent_vars, self.role_names, self.next_thing,
            self.var_types,
        )

    def fresh_var(self, kind, type_, label, domain=(), source="", question="", subject="",
                  choices=(), scale=False, is_likelihood=False):
        if len(self.metas) >= MAX_UNKNOWNS:
            raise _CantTell(f"there are more than {MAX_UNKNOWNS} unknown values to track at once")
        vid = len(self.metas)
        self.metas.append(SymMeta(vid, kind, type_, label, tuple(domain), source, question, subject,
                                  tuple(choices), scale, is_likelihood))
        if domain:
            self.domains[("sym", vid)] = set(domain)
        return vid

    def add_lin(self, term, op, rhs=Fraction(0)):
        self.lin.append((term, op, rhs))

    def add_eq(self, a, b):
        self.eqs.append((a, b))

    def add_neq(self, a, b):
        self.neqs.append((a, b))

    def note_var(self, slot, label, type_):
        self.recent_vars = [entry for entry in self.recent_vars if entry[0] != slot]
        self.recent_vars.append((slot, label, type_))
        if len(self.recent_vars) > 8:
            self.recent_vars = self.recent_vars[-8:]

    def check_sat(self):
        parent = {}

        def find(x):
            while parent.get(x, x) != x:
                parent[x] = parent.get(parent[x], parent[x])
                x = parent[x]
            return x

        def union(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                if isinstance(ra, tuple) and ra[0] == "lit":
                    parent[rb] = ra
                else:
                    parent[ra] = rb

        for a, b in self.eqs:
            union(a, b)

        classes = {}
        for a, b in self.eqs:
            for item in (a, b):
                classes.setdefault(find(item), set()).add(item)
        for item in self.domains:
            classes.setdefault(find(item), set()).add(item)
        for a, b in self.neqs:
            for item in (a, b):
                classes.setdefault(find(item), set()).add(item)

        class_lit = {}
        class_dom = {}
        for root, members in classes.items():
            lits = {m[1] for m in members if isinstance(m, tuple) and m[0] == "lit"}
            if len(lits) > 1:
                return False, None
            dom = None
            for m in members:
                if m in self.domains:
                    dom = set(self.domains[m]) if dom is None else dom & self.domains[m]
            if lits:
                lit = next(iter(lits))
                if dom is not None and lit not in dom:
                    return False, None
                class_lit[root] = lit
                class_dom[root] = {lit}
            elif dom is not None:
                if not dom:
                    return False, None
                class_dom[root] = dom

        for a, b in self.neqs:
            ra, rb = find(a), find(b)
            if ra == rb:
                return False, None
            if ra in class_lit and rb in class_lit and class_lit[ra] == class_lit[rb]:
                return False, None
            if ra in class_lit and rb in class_dom:
                class_dom[rb] = class_dom[rb] - {class_lit[ra]}
                if not class_dom[rb]:
                    return False, None
            if rb in class_lit and ra in class_dom:
                class_dom[ra] = class_dom[ra] - {class_lit[rb]}
                if not class_dom[ra]:
                    return False, None

        discrete_model = self._solve_discrete(find, classes, class_lit, class_dom)
        if discrete_model is None:
            return False, None

        solver = SimplexSolver()
        rat_ids = {}
        for meta in self.metas:
            if meta.kind == "rat":
                rat_ids[meta.vid] = solver.new_var()
        for term, op, rhs in self.lin:
            remapped = LinTerm(term.const, {rat_ids[k]: v for k, v in term.coeffs.items()})
            if isinstance(rhs, LinTerm):
                remapped_rhs = LinTerm(rhs.const, {rat_ids[k]: v for k, v in rhs.coeffs.items()})
            else:
                remapped_rhs = rhs
            solver.add_constraint(remapped, op, remapped_rhs)
        res = solver.check()
        if res is False:
            return False, None
        if res is None:
            raise _CantTell("the arithmetic took too many steps to decide")
        raw = solver.model(len(rat_ids))
        rat_model = {orig: raw[mapped] for orig, mapped in rat_ids.items()}
        rat_model = self._polish_model(rat_model)
        model = {}
        for meta in self.metas:
            if meta.kind == "rat":
                model[meta.vid] = rat_model.get(meta.vid, Fraction(0))
            else:
                model[meta.vid] = discrete_model.get(("sym", meta.vid))
        return True, model

    def _solve_discrete(self, find, classes, class_lit, class_dom):
        roots = [r for r in classes if r not in class_lit]
        neq_pairs = [(find(a), find(b)) for a, b in self.neqs]
        assignment = dict(class_lit)

        def valid(r, val):
            for a, b in neq_pairs:
                if a == r and b in assignment and assignment[b] == val:
                    return False
                if b == r and a in assignment and assignment[a] == val:
                    return False
            return True

        def backtrack(idx):
            if idx == len(roots):
                return True
            r = roots[idx]
            if r in class_dom:
                candidates = sorted(class_dom[r], key=lambda x: (str(x),))
            else:
                words = ("first", "second", "third", "fourth", "fifth")
                candidates = [words[k] if k < len(words) else f"text {k + 1}" for k in range(len(roots) + 2)]
            for cand in candidates:
                if valid(r, cand):
                    assignment[r] = cand
                    if backtrack(idx + 1):
                        return True
                    del assignment[r]
            return False

        if not backtrack(0):
            return None
        out = {}
        for meta in self.metas:
            if meta.kind != "rat":
                key = ("sym", meta.vid)
                root = find(key)
                if root in assignment:
                    out[key] = assignment[root]
                elif meta.kind == "bool":
                    out[key] = False
                elif meta.domain:
                    out[key] = meta.domain[0]
                else:
                    out[key] = ""
        return out

    def _polish_model(self, model):
        polished = dict(model)
        rat_metas = [m for m in self.metas if m.kind == "rat"]
        for meta in rat_metas:
            vid = meta.vid
            lo = hi = None
            lo_strict = hi_strict = False
            for term, op, rhs in self.lin:
                diff = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
                if vid not in diff.coeffs:
                    continue
                coeff = diff.coeffs[vid]
                rest = diff.const + sum(c * polished[k] for k, c in diff.coeffs.items() if k != vid)
                bound = -rest / coeff
                eff_op = op
                if coeff < 0:
                    eff_op = {"<=": ">=", "<": ">", ">=": "<=", ">": "<", "==": "=="}[op]
                if eff_op in ("<=", "<", "=="):
                    strict = eff_op == "<"
                    if hi is None or bound < hi or (bound == hi and strict and not hi_strict):
                        hi, hi_strict = bound, strict
                if eff_op in (">=", ">", "=="):
                    strict = eff_op == ">"
                    if lo is None or bound > lo or (bound == lo and strict and not lo_strict):
                        lo, lo_strict = bound, strict
            pref = (Fraction(0), Fraction(1, 2), Fraction(1)) if meta.type_ == "percent" else (Fraction(0), Fraction(1))
            polished[vid] = pick_nice_value(lo, lo_strict, hi, hi_strict, polished[vid], preferred=pref)
        return polished


class _CantTell(Exception):
    def __init__(self, reason, line=None):
        super().__init__(reason)
        self.reason = reason
        self.line = line


@dataclass(frozen=True)
class SConst:
    value: object
    type_: str


@dataclass(frozen=True)
class SVar:
    slot: object
    name: str
    type_: str


@dataclass(frozen=True)
class SField:
    target: object
    prop: str
    type_: str


@dataclass(frozen=True)
class SAdj:
    target: object
    adj: str
    kind: str


@dataclass(frozen=True)
class SOldVar:
    slot: object
    name: str
    type_: str


@dataclass(frozen=True)
class SOldField:
    target: object
    prop: str
    type_: str


@dataclass(frozen=True)
class SAnswer:
    type_: str


@dataclass(frozen=True)
class SBin:
    op: str
    left: object
    right: object
    type_: str


@dataclass(frozen=True)
class SNeg:
    inner: object
    type_: str


@dataclass(frozen=True)
class SAbs:
    inner: object
    type_: str


@dataclass(frozen=True)
class SMinMax:
    op: str
    left: object
    right: object
    type_: str


@dataclass(frozen=True)
class SWhether:
    cond: object


@dataclass(frozen=True)
class SOrElse:
    left: object
    right: object
    type_: str


@dataclass(frozen=True)
class SCmp:
    op: str
    left: object
    right: object


@dataclass(frozen=True)
class SBetween:
    val: object
    lo: object
    hi: object


@dataclass(frozen=True)
class SIn:
    val: object
    options: tuple


@dataclass(frozen=True)
class SBool:
    op: str
    parts: tuple


@dataclass(frozen=True)
class SNot:
    inner: object


@dataclass(frozen=True)
class SIsNone:
    target: object


@dataclass(frozen=True)
class SIsKind:
    target: object
    kind: str


@dataclass(frozen=True)
class SWorkout:
    workout: object
    args: tuple
    line: object


@dataclass(frozen=True)
class SUnknown:
    type_: str
    reason: str
    nested: tuple = ()


@dataclass(frozen=True)
class SNoop:
    exprs: tuple = ()


@dataclass(frozen=True)
class SSeq:
    steps: tuple


@dataclass(frozen=True)
class SAssign:
    target_kind: str
    target: object
    prop: object
    expr: object
    line: object
    thing_kind: object = None
    name: str = ""
    val_type: str = ""
    expr_text: str = ""


@dataclass(frozen=True)
class SAugAssign:
    op: str
    target_kind: str
    target: object
    prop: object
    expr: object
    line: object
    thing_kind: object = None


@dataclass(frozen=True)
class SSetAdj:
    target: object
    adj: str
    value: bool
    line: object


@dataclass(frozen=True)
class SIf:
    branches: tuple
    else_steps: tuple
    line: object


@dataclass(frozen=True)
class STry:
    body: tuple
    handlers: tuple
    always_steps: tuple
    line: object


@dataclass(frozen=True)
class SLoop:
    kind: str
    cond: object
    invariant: object
    inv_line: object
    body: tuple
    line: object
    loop_id: object = None
    count_expr: object = None
    inv_clauses: tuple = ()


@dataclass(frozen=True)
class SJudge:
    slot: object
    lslot: object
    name: str
    lname: object
    question_expr: object
    subject_expr: object
    question_text: str
    subject_text: str
    cset: object
    scale: bool
    line: object


@dataclass(frozen=True)
class SAsk:
    slot: object
    name: str
    source: str
    type_: str
    line: object
    prompt: str = ""
    cset: object = None
    optional: bool = False


@dataclass(frozen=True)
class SPromise:
    cond: object
    line: object
    text: str


@dataclass(frozen=True)
class SCall:
    proc: object
    args: tuple
    line: object
    ret_slot: object = None
    ret_name: object = None
    ret_type: object = None
    ret_target: object = None


@dataclass(frozen=True)
class SReturn:
    expr: object
    line: object
    is_stop: bool = False


@dataclass(frozen=True)
class SFail:
    kind: object
    line: object


@dataclass(frozen=True)
class SRecord:
    kind: str
    fields: tuple


@dataclass(frozen=True)
class SRecordCopy:
    kind: str
    source: object
    updates: tuple


@dataclass(frozen=True)
class SCreate:
    kind: str
    thing_key: object
    fields: tuple
    adjs: tuple
    line: object
    slot: object = None
    display: str = ""
    var_name: str = ""


@dataclass(frozen=True)
class SRemove:
    target: object
    line: object


@dataclass(frozen=True)
class SLoopCtrl:
    kind: str
    loop_id: object
    line: object


@dataclass(frozen=True)
class SOpaque:
    reason: str
    line: object
    exprs: tuple = ()


@dataclass(frozen=True)
class SMutate:
    kind: str
    target: object = None
    prop: object = None
    thing_kind: object = None
    exprs: tuple = ()
    line: object = None


@dataclass
class ProofResult:
    status: str
    line: object
    message: str
    hint: str = None
    counterexample: dict = None
    transcript: list = None
    rule_text: str = None
    teach: str = None
    is_top_level: bool = False
    col: int = None
    width: int = None


def sym_value(val, type_):
    if type_ in ("number", "money", "percent") and isinstance(val, (int, Fraction)):
        return ("rat", LinTerm.num(val))
    if type_ == "yes or no" and isinstance(val, bool):
        return ("lit", val)
    if val is None:
        return ("lit", None)
    return ("lit", val)


def _format_val(val, type_):
    if val is None:
        return "nothing"
    if type_ == "yes or no":
        return "yes" if val else "no"
    if type_ == "text":
        return f'"{val}"'
    if type_ == "percent" and isinstance(val, Fraction):
        pct = val * 100
        return f"{_dec(pct)}%"
    if type_ == "money" and isinstance(val, Fraction):
        sign = "-" if val < 0 else ""
        return f"{sign}${_dec(abs(val))}"
    if type_ == "number" and isinstance(val, Fraction):
        return _dec(val)
    return str(val)


def _dec(frac):
    frac = Fraction(frac)
    if frac.denominator == 1:
        return str(frac.numerator)
    d = frac.denominator
    twos = fives = 0
    while d % 2 == 0:
        d //= 2
        twos += 1
    while d % 5 == 0:
        d //= 5
        fives += 1
    if d == 1:
        places = max(twos, fives)
        scaled = abs(frac.numerator) * (2 ** (places - twos)) * (5 ** (places - fives))
        digits = str(scaled).rjust(places + 1, "0")
        s = digits[:-places] + "." + digits[-places:]
        s = s.rstrip("0").rstrip(".")
        return ("-" if frac < 0 else "") + s
    return f"{frac.numerator}/{frac.denominator}"


def _join_english(items):
    if not items:
        return ""
    if len(items) == 1:
        return items[0]
    if any(" and " in item for item in items[:-1]):
        return ", ".join(items[:-1]) + ", and " + items[-1]
    return ", ".join(items[:-1]) + " and " + items[-1]


class Verifier:
    def __init__(self, compiler, check_rules=False):
        self.compiler = compiler
        self.check_rules = check_rules
        self.results = []
        self.rule_checked = {}
        self.rule_broken = {}
        self.path_budget = MAX_PATHS
        self.active_proc = None
        self.in_top_level = False
        self.has_settled_or_keeps = bool(getattr(compiler, "has_keeps_or_settled", False))
        self.active_pre_checks = set()

    def _kind_rules(self, kind_key):
        rules = []
        cur = kind_key
        while cur is not None and cur in self.compiler.kinds:
            K = self.compiler.kinds[cur]
            rules.extend(K.rules)
            cur = K.parent
        return rules

    def _is_subkind(self, sub, anc):
        cur = sub
        while cur is not None:
            if cur == anc:
                return True
            K = self.compiler.kinds.get(cur)
            cur = K.parent if K is not None else None
        return False

    def _thing_label(self, state, tid):
        if tid in state.thing_labels:
            return state.thing_labels[tid]
        return tid

    def _make_unknown_for_type(self, state, type_, label, source="", question="", subject="",
                               choices=(), scale=False, is_likelihood=False):
        opt = type_.endswith("?")
        plain = type_[:-1] if opt else type_
        if plain in ("number", "money", "percent"):
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            vid = state.fresh_var("rat", plain, label, source=source, question=question, subject=subject,
                                  choices=choices, scale=scale, is_likelihood=is_likelihood)
            return ("rat", LinTerm.var(vid))
        if plain == "yes or no":
            dom = (True, False, None) if opt else (True, False)
            vid = state.fresh_var("bool", plain, label, domain=dom, source=source, question=question, subject=subject)
            return ("sym", vid)
        if plain in self.compiler.choice_sets:
            cdisplays = tuple(self.compiler.choice_sets[plain].displays)
            dom = cdisplays + (None,) if opt else cdisplays
            vid = state.fresh_var("choice", plain, label, domain=dom, source=source, question=question,
                                  subject=subject, choices=cdisplays, scale=scale)
            return ("sym", vid)
        if plain == "text":
            vid = state.fresh_var("text", plain, label, source=source, question=question, subject=subject)
            return ("sym", vid)
        if plain in self.compiler.kinds:
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            tid = f"thing#{state.next_thing}"
            state.next_thing += 1
            state.thing_kinds[tid] = plain
            state.thing_labels[tid] = label
            return ("thing", tid)
        raise _CantTell(f'"{label}" is {plain}, which promises don\'t cover yet')

    def _check_nested_workouts(self, expr, state):
        if expr is None:
            return
        if isinstance(expr, SWorkout):
            for arg in expr.args:
                self._check_nested_workouts(arg, state)
            try:
                arg_vals = [self._eval_one_val(a, state) for a in expr.args]
            except _CantTell as cant:
                if expr.workout.pre_line is not None:
                    self.results.append(ProofResult(
                        "unknown", expr.line,
                        f'I can\'t tell whether "the {expr.workout.name}" can be worked out here: {cant.reason}.',
                        hint='Check it first with an "If" sentence.',
                        teach="promise_precondition",
                        is_top_level=self.in_top_level,
                    ))
                return
            if expr.workout.pre_line is not None:
                self._check_call_precondition(f"the {expr.workout.name}", expr.workout.params, arg_vals,
                                              expr.workout.pre_sym, expr.workout.pre_line, state, expr.line,
                                              pre_clauses=getattr(expr.workout, "pre_clauses", ()))
        elif isinstance(expr, SUnknown):
            for sub in expr.nested:
                self._check_nested_workouts(sub, state)
        elif isinstance(expr, (SBin, SCmp, SMinMax, SOrElse)):
            self._check_nested_workouts(expr.left, state)
            self._check_nested_workouts(expr.right, state)
        elif isinstance(expr, (SNeg, SAbs, SNot, SIsNone)):
            self._check_nested_workouts(getattr(expr, "inner", getattr(expr, "target", None)), state)
        elif isinstance(expr, SField):
            self._check_nested_workouts(expr.target, state)
        elif isinstance(expr, SWhether):
            self._check_nested_workouts(expr.cond, state)
        elif isinstance(expr, SBetween):
            self._check_nested_workouts(expr.val, state)
            self._check_nested_workouts(expr.lo, state)
            self._check_nested_workouts(expr.hi, state)
        elif isinstance(expr, SBool):
            for p in expr.parts:
                self._check_nested_workouts(p, state)
        elif isinstance(expr, SIn):
            self._check_nested_workouts(expr.val, state)
            for o in expr.options:
                self._check_nested_workouts(o, state)

    def _eval_one_val(self, expr, state, answer_val=None):
        pairs = self._eval_expr_branches(expr, state, answer_val)
        if not pairs:
            raise _CantTell("no case can reach this value")
        if len(pairs) > 1:
            raise _CantTell("this value splits into several cases here")
        st, val = pairs[0]
        state.metas = st.metas
        state.lin = st.lin
        state.eqs = st.eqs
        state.neqs = st.neqs
        state.domains = st.domains
        state.fields = st.fields
        state.old_fields = st.old_fields
        state.env = st.env
        state.old_env = st.old_env
        state.thing_kinds = st.thing_kinds
        state.thing_labels = st.thing_labels
        state.next_thing = st.next_thing
        return val

    def _eval_expr_branches(self, expr, state, answer_val=None):
        if expr is None:
            raise _CantTell("I can't follow this value yet")
        if isinstance(expr, SUnknown):
            self._check_nested_workouts(expr, state)
            raise _CantTell(expr.reason)
        if isinstance(expr, SConst):
            if expr.type_ in self.compiler.kinds and isinstance(expr.value, str):
                return [(state, ("thing", expr.value))]
            return [(state, sym_value(expr.value, expr.type_))]
        if isinstance(expr, SRecord):
            self._rec_seq = getattr(self, "_rec_seq", 0) + 1
            tid = f"rec#{self._rec_seq}"
            state.thing_kinds[tid] = expr.kind
            state.thing_labels[tid] = f"a {self.compiler.kinds[expr.kind].word}" if expr.kind in self.compiler.kinds else expr.kind
            state.exact_things.add(tid)
            for fname, fsym, ftype in expr.fields:
                if fsym is None:
                    fval = ("unknown", f'a value of "{fname}" can\'t be followed here')
                else:
                    try:
                        fval = self._eval_one_val(fsym, state, answer_val)
                    except _CantTell as cant:
                        fval = ("unknown", cant.reason)
                state.fields[(tid, fname)] = fval
            return [(state, ("thing", tid))]
        if isinstance(expr, SRecordCopy):
            out = []
            for st, base_val in self._eval_expr_branches(expr.source, state, answer_val):
                nst = st.copy()
                self._rec_seq = getattr(self, "_rec_seq", 0) + 1
                tid = f"rec#{self._rec_seq}"
                nst.thing_kinds[tid] = expr.kind
                nst.thing_labels[tid] = f"a copy of {self.compiler.kinds[expr.kind].word}" if expr.kind in self.compiler.kinds else f"a copy of {expr.kind}"
                nst.exact_things.add(tid)
                K = self.compiler.kinds.get(expr.kind)
                src_tid = base_val[1] if (isinstance(base_val, tuple) and base_val[0] == "thing") else None
                updated_names = {fname for fname, _, _ in expr.updates}
                if K is not None and src_tid is not None:
                    for fname, ftype in K.fields.items():
                        if fname in updated_names:
                            continue
                        if (src_tid, fname) not in nst.fields:
                            try:
                                fv = self._make_unknown_for_type(
                                    nst, ftype, f"{self._thing_label(nst, src_tid)}'s {fname}", source="field"
                                )
                                nst.fields[(src_tid, fname)] = fv
                                nst.old_fields.setdefault((src_tid, fname), fv)
                            except _CantTell as cant:
                                nst.fields[(src_tid, fname)] = ("unknown", cant.reason)
                        nst.fields[(tid, fname)] = nst.fields[(src_tid, fname)]
                for fname, fsym, ftype in expr.updates:
                    if fsym is None:
                        fval = ("unknown", f'a value of "{fname}" can\'t be followed here')
                    else:
                        try:
                            fval = self._eval_one_val(fsym, nst, answer_val)
                        except _CantTell as cant:
                            fval = ("unknown", cant.reason)
                    nst.fields[(tid, fname)] = fval
                out.append((nst, ("thing", tid)))
            return out
        if isinstance(expr, SAnswer):
            if answer_val is None:
                raise _CantTell('"the answer" has no value here')
            return [(state, answer_val)]
        if isinstance(expr, SVar):
            if expr.slot in state.env:
                val = state.env[expr.slot]
                if isinstance(val, tuple) and val[0] == "unknown":
                    raise _CantTell(val[1])
                return [(state, val)]
            if expr.slot in state.written_env:
                raise _CantTell(f'"{nice_label(expr.name)}" was changed in a way I can\'t follow yet')
            val = self._make_unknown_for_type(state, expr.type_, nice_label(expr.name), source="var")
            state.env[expr.slot] = val
            state.old_env.setdefault(expr.slot, val)
            return [(state, val)]
        if isinstance(expr, SOldVar):
            if expr.slot in state.old_env:
                val = state.old_env[expr.slot]
                if isinstance(val, tuple) and val[0] == "unknown":
                    raise _CantTell(val[1])
                return [(state, val)]
            if expr.slot not in state.written_env:
                val = self._make_unknown_for_type(state, expr.type_, nice_label(expr.name), source="var")
                state.env[expr.slot] = val
                state.old_env[expr.slot] = val
                return [(state, val)]
            raise _CantTell(f'"{nice_label(expr.name)} as it was" could not be tracked')
        if isinstance(expr, SField):
            out = []
            for st, target in self._eval_expr_branches(expr.target, state, answer_val):
                if not (isinstance(target, tuple) and target[0] == "thing"):
                    raise _CantTell(f'the owner of "{expr.prop}" could not be followed')
                tid = target[1]
                key = (tid, expr.prop)
                if key in st.fields:
                    val = st.fields[key]
                    if isinstance(val, tuple) and val[0] == "unknown":
                        raise _CantTell(val[1])
                    out.append((st, val))
                    continue
                kind_key = st.thing_kinds.get(tid)
                if kind_key is not None and kind_key in self.compiler.kinds:
                    K = self.compiler.kinds[kind_key]
                    wprop = K.props.get(expr.prop)
                    if wprop is not None:
                        if getattr(wprop, "sym", None) is None:
                            raise _CantTell(f'I can\'t follow the worked-out property "{expr.prop}" yet')
                        owner_slot = getattr(wprop, "owner_kind", None) or kind_key
                        saved = st.env.get(owner_slot, _MISSING)
                        st.env[owner_slot] = target
                        try:
                            for pst, pval in self._eval_expr_branches(wprop.sym, st, answer_val):
                                if saved is _MISSING:
                                    pst.env.pop(owner_slot, None)
                                else:
                                    pst.env[owner_slot] = saved
                                out.append((pst, pval))
                        finally:
                            if saved is _MISSING:
                                st.env.pop(owner_slot, None)
                            else:
                                st.env[owner_slot] = saved
                        continue
                if key in st.written_fields:
                    raise _CantTell(f'{self._thing_label(st, tid)}\'s {expr.prop} was changed in a way I can\'t follow yet')
                label = f"{self._thing_label(st, tid)}'s {expr.prop}"
                val = self._make_unknown_for_type(st, expr.type_, label, source="field")
                st.fields[key] = val
                st.old_fields.setdefault(key, val)
                self._assume_rules_for_thing(st, tid, only_prop=expr.prop)
                out.append((st, val))
            return out
        if isinstance(expr, SOldField):
            out = []
            for st, target in self._eval_expr_branches(expr.target, state, answer_val):
                if not (isinstance(target, tuple) and target[0] == "thing"):
                    raise _CantTell(f'"{expr.prop} as it was" could not be followed')
                tid = target[1]
                key = (tid, expr.prop)
                if key in st.old_fields:
                    val = st.old_fields[key]
                    if isinstance(val, tuple) and val[0] == "unknown":
                        raise _CantTell(val[1])
                    out.append((st, val))
                    continue
                if key not in st.written_fields:
                    label = f"{self._thing_label(st, tid)}'s {expr.prop}"
                    val = self._make_unknown_for_type(st, expr.type_, label, source="field")
                    st.fields[key] = val
                    st.old_fields[key] = val
                    self._assume_rules_for_thing(st, tid, only_prop=expr.prop)
                    out.append((st, val))
                    continue
                raise _CantTell(f'"{self._thing_label(st, tid)}\'s {expr.prop} as it was" could not be tracked')
            return out
        if isinstance(expr, SNeg):
            out = []
            for st, v in self._eval_expr_branches(expr.inner, state, answer_val):
                if v[0] != "rat":
                    raise _CantTell("negating a value that isn't a number")
                out.append((st, ("rat", -v[1])))
            return out
        if isinstance(expr, SBin):
            out = []
            for st1, lv in self._eval_expr_branches(expr.left, state, answer_val):
                for st2, rv in self._eval_expr_branches(expr.right, st1, answer_val):
                    if lv[0] != "rat" or rv[0] != "rat":
                        raise _CantTell("arithmetic on a value that isn't a number")
                    lt, rt = lv[1], rv[1]
                    if expr.op == "+":
                        out.append((st2, ("rat", lt + rt)))
                    elif expr.op == "-":
                        out.append((st2, ("rat", lt - rt)))
                    elif expr.op == "*":
                        if lt.is_const():
                            out.append((st2, ("rat", rt.scale(lt.const))))
                        elif rt.is_const():
                            out.append((st2, ("rat", lt.scale(rt.const))))
                        else:
                            raise _CantTell("multiplying two unknown values together")
                    elif expr.op == "/":
                        if rt.is_const():
                            if rt.const == 0:
                                raise _CantTell("division by zero")
                            out.append((st2, ("rat", lt.scale(Fraction(1, 1) / rt.const))))
                        else:
                            raise _CantTell("dividing by an unknown value")
            return out
        if isinstance(expr, SAbs):
            out = []
            for st, v in self._eval_expr_branches(expr.inner, state, answer_val):
                if v[0] != "rat":
                    raise _CantTell("absolute value of a non-number")
                if v[1].is_const():
                    out.append((st, ("rat", LinTerm.num(abs(v[1].const)))))
                    continue
                pos = st.copy()
                pos.add_lin(v[1], ">=", Fraction(0))
                if pos.check_sat()[0]:
                    out.append((pos, ("rat", v[1])))
                neg = st.copy()
                neg.add_lin(v[1], "<", Fraction(0))
                if neg.check_sat()[0]:
                    out.append((neg, ("rat", -v[1])))
            return out
        if isinstance(expr, SMinMax):
            out = []
            for st1, lv in self._eval_expr_branches(expr.left, state, answer_val):
                for st2, rv in self._eval_expr_branches(expr.right, st1, answer_val):
                    if lv[0] != "rat" or rv[0] != "rat":
                        raise _CantTell("taking the larger or smaller of values that aren't numbers")
                    if lv[1].is_const() and rv[1].is_const():
                        res = min(lv[1].const, rv[1].const) if expr.op == "min" else max(lv[1].const, rv[1].const)
                        out.append((st2, ("rat", LinTerm.num(res))))
                        continue
                    ge = st2.copy()
                    ge.add_lin(lv[1], ">=", rv[1])
                    if ge.check_sat()[0]:
                        out.append((ge, rv if expr.op == "min" else lv))
                    lt = st2.copy()
                    lt.add_lin(lv[1], "<", rv[1])
                    if lt.check_sat()[0]:
                        out.append((lt, lv if expr.op == "min" else rv))
            return out
        if isinstance(expr, SWhether):
            out = []
            for t_st in self._split_cond(expr.cond, True, state.copy(), answer_val):
                out.append((t_st, ("lit", True)))
            for f_st in self._split_cond(expr.cond, False, state.copy(), answer_val):
                out.append((f_st, ("lit", False)))
            return out
        if isinstance(expr, SOrElse):
            out = []
            for st, lv in self._eval_expr_branches(expr.left, state, answer_val):
                if lv == ("lit", None):
                    out.extend(self._eval_expr_branches(expr.right, st, answer_val))
                elif lv[0] in ("rat", "thing") or (lv[0] == "lit" and lv[1] is not None):
                    out.append((st, lv))
                else:
                    is_none = st.copy()
                    is_none.add_eq(lv, ("lit", None))
                    if is_none.check_sat()[0]:
                        out.extend(self._eval_expr_branches(expr.right, is_none, answer_val))
                    not_none = st.copy()
                    not_none.add_neq(lv, ("lit", None))
                    if not_none.check_sat()[0]:
                        out.append((not_none, lv))
            return out
        if isinstance(expr, SWorkout):
            w = expr.workout
            arg_combos = [(state, ())]
            for a in expr.args:
                nxt = []
                for st, acc in arg_combos:
                    for nst, val in self._eval_expr_branches(a, st, answer_val):
                        nxt.append((nst, acc + (val,)))
                arg_combos = nxt
            out = []
            for st, arg_vals in arg_combos:
                if w.pre_line is not None:
                    self._check_call_precondition(f"the {w.name}", w.params, arg_vals, w.pre_sym, w.pre_line,
                                                  st, expr.line, pre_clauses=getattr(w, "pre_clauses", ()))
                res = self._make_unknown_for_type(st, w.type, f"the {w.name}", source="workout")
                if w.post_line is not None:
                    if w.post_sym is None or isinstance(w.post_sym, SUnknown):
                        out.append((st, res))
                        continue
                    saved = {p.name: st.env.get(p.name, _MISSING) for p in w.params}
                    for param, aval in zip(w.params, arg_vals):
                        st.env[param.name] = aval
                    try:
                        branches = self._split_cond(w.post_sym, True, st, answer_val=res)
                    except _CantTell:
                        branches = [st]
                    finally:
                        for pname, old_v in saved.items():
                            if old_v is _MISSING:
                                st.env.pop(pname, None)
                            else:
                                st.env[pname] = old_v
                    for bst in branches:
                        for pname, old_v in saved.items():
                            if old_v is _MISSING:
                                bst.env.pop(pname, None)
                            else:
                                bst.env[pname] = old_v
                        out.append((bst, res))
                else:
                    out.append((st, res))
            return out
        raise _CantTell("I can't follow this value yet")

    def _assume_rules_for_thing(self, state, tid, only_prop=None):
        kind_key = state.thing_kinds.get(tid)
        if kind_key is None:
            return
        for rule in self._kind_rules(kind_key):
            if getattr(rule, "sym", None) is None:
                continue
            rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
            if only_prop is not None and only_prop not in rprops:
                continue
            if only_prop is not None and any((tid, p) not in state.fields for p in rprops if p != only_prop):
                continue
            owner_slot = getattr(rule, "owner_kind", None) or kind_key
            saved = state.env.get(owner_slot, _MISSING)
            state.env[owner_slot] = ("thing", tid)
            try:
                branches = self._split_cond(rule.sym, True, state)
                if len(branches) == 1:
                    b = branches[0]
                    state.metas = b.metas
                    state.lin = b.lin
                    state.eqs = b.eqs
                    state.neqs = b.neqs
                    state.domains = b.domains
                    state.fields = b.fields
                    state.old_fields = b.old_fields
            except _CantTell:
                pass
            finally:
                if saved is _MISSING:
                    state.env.pop(owner_slot, None)
                else:
                    state.env[owner_slot] = saved

    def _split_cond(self, cond, truth, state, answer_val=None):
        if cond is None:
            raise _CantTell("I can't follow this condition yet")
        if isinstance(cond, SUnknown):
            self._check_nested_workouts(cond, state)
            raise _CantTell(cond.reason)
        if isinstance(cond, SConst):
            return [state] if bool(cond.value) == truth else []
        if isinstance(cond, SNot):
            return self._split_cond(cond.inner, not truth, state, answer_val)
        if isinstance(cond, SBool):
            if (cond.op == "and" and truth) or (cond.op == "or" and not truth):
                cur = [state]
                for part in cond.parts:
                    nxt = []
                    for st in cur:
                        nxt.extend(self._split_cond(part, truth, st, answer_val))
                    cur = nxt
                    if not cur:
                        return []
                return cur
            out = []
            remaining = [state]
            for part in cond.parts:
                nxt_remaining = []
                for st in remaining:
                    out.extend(self._split_cond(part, truth, st.copy(), answer_val))
                    nxt_remaining.extend(self._split_cond(part, not truth, st.copy(), answer_val))
                remaining = nxt_remaining
                if not remaining:
                    break
            return out
        if isinstance(cond, SBetween):
            both = SBool("and", (SCmp(">=", cond.val, cond.lo), SCmp("<=", cond.val, cond.hi)))
            return self._split_cond(both, truth, state, answer_val)
        if isinstance(cond, SIn):
            parts = tuple(SCmp("==", cond.val, opt) for opt in cond.options)
            return self._split_cond(SBool("or", parts), truth, state, answer_val)
        if isinstance(cond, SIsNone):
            return self._split_cond(SCmp("==", cond.target, SConst(None, "nothing")), truth, state, answer_val)
        if isinstance(cond, SIsKind):
            out = []
            for st, val in self._eval_expr_branches(cond.target, state, answer_val):
                if val == ("lit", None):
                    if not truth:
                        out.append(st)
                    continue
                if isinstance(val, tuple) and val[0] == "thing":
                    tid = val[1]
                    cur_kind = st.thing_kinds.get(tid)
                    if cur_kind is None:
                        raise _CantTell("checking the kind of an unknown thing")
                    if self._is_subkind(cur_kind, cond.kind):
                        if truth:
                            out.append(st)
                    elif tid in st.exact_things or not self._is_subkind(cond.kind, cur_kind):
                        if not truth:
                            out.append(st)
                    elif cond.kind in st.not_kinds.get(tid, ()):
                        if not truth:
                            out.append(st)
                    else:
                        nst = st.copy()
                        if truth:
                            nst.thing_kinds[tid] = cond.kind
                            out.append(nst)
                        else:
                            nst.not_kinds.setdefault(tid, set()).add(cond.kind)
                            out.append(nst)
                    continue
                raise _CantTell("checking the kind of an unknown value")
            return out
        if isinstance(cond, SAdj):
            out = []
            for st, target in self._eval_expr_branches(cond.target, state, answer_val):
                if not (isinstance(target, tuple) and target[0] == "thing"):
                    raise _CantTell(f'checking "{cond.adj}" on an unknown thing')
                tid = target[1]
                kind_key = st.thing_kinds.get(tid) or cond.kind
                K = self.compiler.kinds.get(kind_key)
                adj_obj = K.adjectives.get(cond.adj) if K is not None else None
                if adj_obj is not None and not adj_obj.stored:
                    if getattr(adj_obj, "sym", None) is None:
                        raise _CantTell(f'I can\'t follow the adjective "{cond.adj}" yet')
                    owner_slot = getattr(adj_obj, "owner_kind", None) or kind_key
                    saved = st.env.get(owner_slot, _MISSING)
                    st.env[owner_slot] = target
                    try:
                        branches = self._split_cond(adj_obj.sym, truth, st, answer_val)
                    finally:
                        if saved is _MISSING:
                            st.env.pop(owner_slot, None)
                        else:
                            st.env[owner_slot] = saved
                    for bst in branches:
                        if saved is _MISSING:
                            bst.env.pop(owner_slot, None)
                        else:
                            bst.env[owner_slot] = saved
                        out.append(bst)
                    continue
                key = (tid, cond.adj)
                if key not in st.adjs:
                    label = f"{self._thing_label(st, tid)} is {cond.adj}"
                    vid = st.fresh_var("bool", "yes or no", label, domain=(True, False), source="adj")
                    st.adjs[key] = ("sym", vid)
                val = st.adjs[key]
                if isinstance(val, tuple) and val[0] == "unknown":
                    raise _CantTell(val[1])
                nst = st.copy()
                nst.add_eq(val, ("lit", True if truth else False))
                if nst.check_sat()[0]:
                    out.append(nst)
            return out
        if isinstance(cond, SCmp):
            return self._split_cmp(cond, truth, state, answer_val)
        raise _CantTell("I can't follow this condition yet")

    def _split_cmp(self, cond, truth, state, answer_val):
        op = cond.op
        if not truth:
            op = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}[op]
        out = []
        for st1, lv in self._eval_expr_branches(cond.left, state, answer_val):
            for st2, rv in self._eval_expr_branches(cond.right, st1, answer_val):
                if lv == ("lit", None) and rv[0] in ("rat", "thing"):
                    if op == "!=":
                        out.append(st2)
                    continue
                if rv == ("lit", None) and lv[0] in ("rat", "thing"):
                    if op == "!=":
                        out.append(st2)
                    continue
                if lv[0] == "rat" and rv[0] == "rat":
                    if op == "!=":
                        for sub_op in ("<", ">"):
                            st = st2.copy()
                            st.add_lin(lv[1], sub_op, rv[1])
                            if st.check_sat()[0]:
                                out.append(st)
                    else:
                        st = st2.copy()
                        st.add_lin(lv[1], op, rv[1])
                        if st.check_sat()[0]:
                            out.append(st)
                    continue
                if op not in ("==", "!="):
                    raise _CantTell("comparing values that aren't numbers")
                if lv[0] == "thing" and rv[0] == "thing":
                    lk = st2.thing_kinds.get(lv[1])
                    rk = st2.thing_kinds.get(rv[1])
                    K_l = self.compiler.kinds.get(lk) if lk else None
                    K_r = self.compiler.kinds.get(rk) if rk else None
                    is_rec = ((K_l is not None and K_l.is_record) or (K_r is not None and K_r.is_record)
                              or lv[1].startswith("rec#") or rv[1].startswith("rec#"))
                    if is_rec:
                        if lv[1] == rv[1]:
                            if op == "==":
                                out.append(st2)
                        elif K_l is not None and K_l is K_r and K_l.fields:
                            for fname, ftype in K_l.fields.items():
                                fk = self.compiler.kinds.get(ftype[:-1] if ftype.endswith("?") else ftype)
                                if fk is not None and fk.is_record:
                                    raise _CantTell("comparing records that hold other records")
                            if op == "==":
                                cur = [st2]
                                for fname, ftype in K_l.fields.items():
                                    nxt = []
                                    for cs in cur:
                                        lf = SField(SConst(lv[1], lk), fname, ftype)
                                        rf = SField(SConst(rv[1], rk), fname, ftype)
                                        nxt.extend(self._split_cmp(SCmp("==", lf, rf), True, cs, answer_val))
                                    cur = nxt
                                out.extend(cur)
                            else:
                                for fname, ftype in K_l.fields.items():
                                    lf = SField(SConst(lv[1], lk), fname, ftype)
                                    rf = SField(SConst(rv[1], rk), fname, ftype)
                                    out.extend(self._split_cmp(SCmp("!=", lf, rf), True, st2.copy(), answer_val))
                        else:
                            raise _CantTell("comparing two records")
                    elif lv[1].startswith("thing#") or rv[1].startswith("thing#"):
                        if lv[1] == rv[1]:
                            if op == "==":
                                out.append(st2)
                        else:
                            raise _CantTell("comparing two things that might be the same thing")
                    else:
                        holds = lv[1] == rv[1]
                        if (op == "==" and holds) or (op == "!=" and not holds):
                            out.append(st2)
                    continue
                st = st2.copy()
                if op == "==":
                    st.add_eq(lv, rv)
                else:
                    st.add_neq(lv, rv)
                if st.check_sat()[0]:
                    out.append(st)
        return out

    def _collect_expr_vids(self, val):
        if isinstance(val, tuple):
            if val[0] == "rat":
                return set(val[1].coeffs.keys())
            if val[0] == "sym":
                return {val[1]}
        return set()

    def _collect_cond_refs(self, cond):
        refs = []

        def walk(node):
            if node is None:
                return
            if isinstance(node, SVar):
                refs.append(("var", node.slot, nice_label(node.name), node.type_))
            elif isinstance(node, SField):
                refs.append(("field", node.target, node.prop, node.type_))
                walk(node.target)
            elif isinstance(node, SAnswer):
                refs.append(("answer", None, "the answer", node.type_))
            elif isinstance(node, (SBin, SCmp, SMinMax, SOrElse)):
                walk(node.left)
                walk(node.right)
            elif isinstance(node, (SNeg, SAbs, SNot, SIsNone, SIsKind)):
                walk(getattr(node, "inner", getattr(node, "target", None)))
            elif isinstance(node, SBetween):
                walk(node.val)
                walk(node.lo)
                walk(node.hi)
            elif isinstance(node, SBool):
                for p in node.parts:
                    walk(p)
            elif isinstance(node, SIn):
                walk(node.val)

        walk(cond)
        return refs

    def _eval_concrete_val(self, val, model, type_):
        if isinstance(val, tuple):
            if val[0] == "rat":
                return _format_val(val[1].eval(model), type_)
            if val[0] == "lit":
                return _format_val(val[1], type_)
            if val[0] == "sym":
                return _format_val(model.get(val[1]), type_)
        return None

    def _consequence_clauses(self, state, model, cond, answer_val=None, extra_conseq=(), by_end=False):
        clauses = []
        seen = set()

        def add(label, text, verb="is"):
            if text is not None and label not in seen:
                seen.add(label)
                clauses.append((label, text, verb))

        for label, text in extra_conseq:
            add(label, text, "becomes")

        for slot, label, type_ in state.recent_vars:
            if slot in state.env:
                sv = state.env[slot]
                if isinstance(sv, tuple) and sv[0] != "unknown":
                    if sv[0] == "rat" and len(sv[1].coeffs) == 1 and sv[1].const == 0:
                        vid = next(iter(sv[1].coeffs))
                        if state.metas[vid].label == label:
                            continue
                    if sv[0] == "sym" and state.metas[sv[1]].label == label:
                        continue
                    add(label, self._eval_concrete_val(sv, model, type_))

        for kind, target, label, type_ in self._collect_cond_refs(cond):
            if kind == "answer" and answer_val is not None:
                add("the answer", self._eval_concrete_val(answer_val, model, type_))
            elif kind == "var" and target in state.env:
                sv = state.env[target]
                if isinstance(sv, tuple) and sv[0] != "unknown":
                    if sv[0] == "rat" and len(sv[1].coeffs) == 1 and sv[1].const == 0:
                        vid = next(iter(sv[1].coeffs))
                        if state.metas[vid].label == label:
                            if by_end and target in state.written_env:
                                add(label, self._eval_concrete_val(sv, model, type_), "stays")
                            continue
                    if sv[0] == "sym" and state.metas[sv[1]].label == label:
                        if by_end and target in state.written_env:
                            add(label, self._eval_concrete_val(sv, model, type_), "stays")
                        continue
                    add(label, self._eval_concrete_val(sv, model, type_))
            elif kind == "field":
                try:
                    tpairs = self._eval_expr_branches(target, state.copy(), answer_val)
                    tid = tpairs[0][1][1] if len(tpairs) == 1 and isinstance(tpairs[0][1], tuple) and tpairs[0][1][0] == "thing" else None
                    pairs = self._eval_expr_branches(SField(target, label, type_), state.copy(), answer_val)
                    if len(pairs) == 1:
                        _, fv = pairs[0]
                        if isinstance(fv, tuple) and fv[0] != "unknown":
                            if tid is not None:
                                flabel = f"{self._thing_label(state, tid)}'s {label}"
                            elif isinstance(target, SVar):
                                flabel = f"{nice_label(target.name)}'s {label}"
                            elif isinstance(target, SConst) and isinstance(target.value, str):
                                flabel = f"{self._thing_label(state, target.value)}'s {label}"
                            else:
                                flabel = label
                            same_as_input = (fv[0] == "rat" and len(fv[1].coeffs) == 1 and fv[1].const == 0
                                             and state.metas[next(iter(fv[1].coeffs))].label == flabel)
                            if same_as_input:
                                if by_end and tid is not None and (tid, label) in state.written_fields:
                                    add(flabel, self._eval_concrete_val(fv, model, type_), "stays")
                            else:
                                add(flabel, self._eval_concrete_val(fv, model, type_))
                except _CantTell:
                    pass
        return clauses

    def _alias_clauses(self, state):
        by_tid = {}
        for rname in state.role_names:
            val = state.env.get(rname)
            if isinstance(val, tuple) and val[0] == "thing":
                by_tid.setdefault(val[1], []).append(rname)
        clauses = []
        named_slots = {e.slot for _, e in self.compiler.names.every()}
        for tid, rnames in by_tid.items():
            if len(rnames) > 1:
                if tid in named_slots:
                    quant = "both" if len(rnames) == 2 else "all"
                    clauses.append(f"{_join_english([nice_label(r) for r in rnames])} are {quant} {self._thing_label(state, tid)}")
                else:
                    kind_key = state.thing_kinds.get(tid)
                    word = self.compiler.kinds[kind_key].word if kind_key in self.compiler.kinds else "thing"
                    clauses.append(f"{_join_english([nice_label(r) for r in rnames])} are the same {word}")
            elif len(rnames) == 1 and tid in named_slots:
                clauses.append(f"{nice_label(rnames[0])} is {self._thing_label(state, tid)}")
        return clauses

    def _alias_hint(self, state):
        if self.active_proc is None:
            return None
        by_tid = {}
        for rname in state.role_names:
            val = state.env.get(rname)
            if isinstance(val, tuple) and val[0] == "thing":
                by_tid.setdefault(val[1], []).append(rname)
        guards = []
        named_slots = {e.slot for _, e in self.compiler.names.every()}
        for tid, rnames in by_tid.items():
            if len(rnames) > 1:
                for i in range(len(rnames)):
                    for j in range(i + 1, len(rnames)):
                        guards.append(f"{nice_label(rnames[i])} is not {nice_label(rnames[j])}")
            elif len(rnames) == 1 and tid in named_slots:
                guards.append(f"{nice_label(rnames[0])} is not {self._thing_label(state, tid)}")
        if not guards:
            return None
        kind_word = "value" if hasattr(self.active_proc, "type") and not hasattr(self.active_proc, "verb") else "verb"
        return f'Try adding to "This {kind_word} works only when": {" and ".join(guards)}.'

    def _relevant_vids(self, state, cond, answer_val=None, extra_vids=None):
        vids = set(extra_vids or ())
        if answer_val is not None:
            vids |= self._collect_expr_vids(answer_val)
        for kind, target, label, type_ in self._collect_cond_refs(cond):
            if kind == "var" and target in state.env:
                vids |= self._collect_expr_vids(state.env[target])
            elif kind == "field":
                try:
                    pairs = self._eval_expr_branches(SField(target, label, type_), state.copy(), answer_val)
                    for _, fv in pairs:
                        vids |= self._collect_expr_vids(fv)
                except _CantTell:
                    pass
        for slot, _, _ in state.recent_vars:
            if slot in state.env:
                vids |= self._collect_expr_vids(state.env[slot])
        for term, op, rhs in state.lin:
            if (len(term.coeffs) == 1 and term.const == 0 and not isinstance(rhs, LinTerm)
                    and op in (">=", "<=") and rhs in (Fraction(0), Fraction(1))):
                only_vid = next(iter(term.coeffs))
                only_coeff = term.coeffs[only_vid]
                if only_coeff == 1 and only_vid < len(state.metas) and state.metas[only_vid].type_ == "percent":
                    continue
            vids |= set(term.coeffs.keys())
            if isinstance(rhs, LinTerm):
                vids |= set(rhs.coeffs.keys())
        for a, b in state.eqs + state.neqs:
            vids |= self._collect_expr_vids(a) | self._collect_expr_vids(b)
        return vids

    def _describe_failure(self, state, model, cond, header="This doesn't hold in every case.",
                          answer_val=None, extra_conseq=(), extra_vids=None, filter_inputs=False,
                          by_end=False):
        used_vids = self._relevant_vids(state, cond, answer_val, extra_vids)
        judges = [m for m in state.metas if m.source == "judge" and m.vid in model
                  and (not filter_inputs or m.vid in used_vids)]
        raw_inputs = [m for m in state.metas if m.source in ("role", "field", "ask", "model", "var", "adj")
                      and m.vid in model and m.vid in used_vids]
        if not raw_inputs and not filter_inputs:
            raw_inputs = [m for m in state.metas if m.source in ("role", "field", "ask", "model", "var", "adj")
                          and m.vid in model]
        latest_by_label = {}
        for m in raw_inputs:
            latest_by_label[m.label] = m
        inputs = list(latest_by_label.values())
        aliases = self._alias_clauses(state)
        raw_conseq = self._consequence_clauses(state, model, cond, answer_val, extra_conseq, by_end=by_end)
        conseq_labels = {label for label, _, _ in raw_conseq}
        input_labels = {m.label for m in inputs}

        when_parts = []
        if aliases:
            when_parts.extend(aliases)
        if judges:
            j_items = []
            for m in judges:
                shown = _format_val(model[m.vid], m.type_)
                if m.kind == "choice":
                    j_items.append(f"{shown} for {m.label}")
                else:
                    j_items.append(f"{m.label} {shown}")
            when_parts.append("the judge gives " + _join_english(j_items))
        if inputs:
            for m in inputs:
                val = model[m.vid]
                if m.source == "adj":
                    if val:
                        when_parts.append(m.label)
                    else:
                        when_parts.append(m.label.replace(" is ", " is not ", 1))
                    continue
                shown = _format_val(val, m.type_)
                if m.source == "model":
                    when_parts.append(f"the model replies {shown} for {m.label}")
                elif m.label in conseq_labels:
                    when_parts.append(f"{m.label} starts at {shown}")
                else:
                    when_parts.append(f"{m.label} is {shown}")

        conseq = []
        for label, shown, verb in raw_conseq:
            if verb == "stays":
                conseq.append(f"{label} stays {shown}")
            elif verb == "becomes" and label in input_labels:
                conseq.append(f"{label} becomes {shown}")
            elif by_end and label in input_labels:
                conseq.append(f"{label} ends up {shown}")
            elif label in input_labels:
                conseq.append(f"{label} becomes {shown}")
            else:
                conseq.append(f"{label} is {shown}")

        if when_parts and conseq:
            return f"{header} When {_join_english(when_parts)}, {_join_english(conseq)}."
        if when_parts:
            return f"{header} This fails when {_join_english(when_parts)}."
        if conseq:
            return f"{header} Here {_join_english(conseq)}."
        return header

    def _check_cond_holds(self, cond, states, line, desc, hint=None, answer_fn=None,
                          teach=None, extra_conseq_fn=None, extra_vids_fn=None, filter_inputs=False):
        if cond is None or isinstance(cond, SUnknown):
            reason = cond.reason if isinstance(cond, SUnknown) else "I can't follow this condition yet"
            return ProofResult(
                "unknown", line,
                f"I can't tell whether this holds in every case: {reason}.",
                hint=hint or 'Check one case while running with "For example, ..." instead.',
                teach="promise_unknown",
                is_top_level=self.in_top_level,
            )
        if not states:
            return ProofResult(
                "holds", line, "holds (never reached)",
                hint="Earlier conditions rule out every path to this sentence.",
                is_top_level=self.in_top_level,
            )
        for st in states:
            ans = answer_fn(st) if answer_fn is not None else None
            try:
                failing = self._split_cond(cond, False, st.copy(), answer_val=ans)
            except _CantTell as cant:
                return ProofResult(
                    "unknown", line,
                    f"I can't tell whether this holds in every case: {cant.reason}.",
                    hint=hint or 'Check one case while running with "For example, ..." instead, or add a condition to help.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                )
            for bad in failing:
                ok, model = bad.check_sat()
                if ok:
                    ce, transcript = self._format_counterexample(bad, model)
                    extra_c = extra_conseq_fn(bad, model) if extra_conseq_fn is not None else ()
                    extra_v = extra_vids_fn(bad) if extra_vids_fn is not None else None
                    msg = desc(bad, model, ce, ans, extra_c, extra_v)
                    used_hint = hint if hint is not None else self._alias_hint(bad)
                    return ProofResult("fails", line, msg, hint=used_hint, counterexample=ce,
                                       transcript=transcript, teach=teach, is_top_level=self.in_top_level)
        return ProofResult("holds", line, "holds", is_top_level=self.in_top_level)

    def _format_counterexample(self, state, model):
        ce = {}
        transcript = []
        by_judge_key = {}
        for meta in state.metas:
            if meta.vid in model:
                val = model[meta.vid]
                ce[meta.label] = _format_val(val, meta.type_)
                if meta.source == "judge":
                    jkey = (meta.question, meta.subject, meta.choices, meta.scale)
                    if meta.is_likelihood and jkey in by_judge_key:
                        by_judge_key[jkey]["likelihood"] = float(val) if isinstance(val, Fraction) else val
                    else:
                        entry = {
                            "kind": "judge",
                            "question": meta.question,
                            "subject": meta.subject,
                            "choices": list(meta.choices) if meta.choices else None,
                            "scale": meta.scale,
                            "label": meta.label,
                            "value": float(val) if isinstance(val, Fraction) else val,
                            "likelihood": None,
                            "display": _format_val(val, meta.type_),
                        }
                        by_judge_key[jkey] = entry
                        transcript.append(entry)
                elif meta.source in ("ask", "model"):
                    transcript.append({
                        "kind": meta.source,
                        "label": meta.label,
                        "value": _format_val(val, meta.type_),
                    })
        return ce, transcript

    def _check_call_precondition(self, name, params, arg_vals, pre_sym, pre_line, state, call_line, pre_clauses=()):
        check_key = (name, id(pre_line))
        if check_key in self.active_pre_checks:
            raise _CantTell(f'checking "{name}" leads back to its own "works only when" condition', call_line)
        self.active_pre_checks.add(check_key)
        sub = state.copy()
        saved = {p.name: sub.env.get(p.name, _MISSING) for p in params}
        try:
            for param, aval in zip(params, arg_vals):
                sub.env[param.name] = aval
            cap_name = name[0].upper() + name[1:] if name else name
            if self.active_proc is None:
                hint = 'Check it first with an "If" sentence.'
            else:
                kind_word = "value" if hasattr(self.active_proc, "type") and not hasattr(self.active_proc, "verb") else "verb"
                hint = f'Show that it holds before this sentence, with an "If" or in this {kind_word}\'s "works only when".'
            clauses = pre_clauses if pre_clauses else ((pre_sym, pre_line),)
            for c_sym, c_line in clauses:
                cond_text = c_line.text.strip().split("when ", 1)[-1].rstrip(".")
                res = self._check_cond_holds(
                    c_sym, [sub], call_line,
                    lambda st, m, ce, ans, ec, ev, cs=c_sym, ct=cond_text: self._describe_failure(
                        st, m, cs,
                        f"{cap_name} works only when {ct}, and here that may not hold.",
                        filter_inputs=True,
                    ),
                    hint=hint,
                    teach="promise_precondition",
                )
                if res.status != "holds":
                    self.results.append(res)
                    break
        finally:
            self.active_pre_checks.discard(check_key)
            for pname, old_v in saved.items():
                if old_v is _MISSING:
                    sub.env.pop(pname, None)
                else:
                    sub.env[pname] = old_v

    def _evict_thing_judges(self, state, tid=None):
        if not state.known_judges:
            return
        if tid is None or str(tid).startswith("thing#"):
            for k in list(state.known_judges):
                if isinstance(k[1], str) and k[1].startswith("thing:"):
                    state.known_judges.pop(k, None)
        else:
            needle = f"thing:{tid}"
            for k in list(state.known_judges):
                if k[1] == needle:
                    state.known_judges.pop(k, None)

    def _invalidate_unaliased_field(self, state, tid, kind_key, prop):
        if kind_key is None:
            return
        is_unaliased = str(tid).startswith("thing#")
        for otid, ok in list(state.thing_kinds.items()):
            if otid == tid:
                continue
            if not (self._is_subkind(ok, kind_key) or self._is_subkind(kind_key, ok)):
                continue
            if is_unaliased or str(otid).startswith("thing#"):
                fkey = (otid, prop)
                if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                    state.old_fields[fkey] = state.fields[fkey]
                state.written_fields.add(fkey)
                state.fields[fkey] = ("unknown", "another thing of the same kind may have changed it")
                self._evict_thing_judges(state, otid)

    def _invalidate_unaliased_adj(self, state, tid, kind_key, adj_name):
        if kind_key is None:
            return
        is_unaliased = str(tid).startswith("thing#")
        for otid, ok in list(state.thing_kinds.items()):
            if otid == tid:
                continue
            if not (self._is_subkind(ok, kind_key) or self._is_subkind(kind_key, ok)):
                continue
            if is_unaliased or str(otid).startswith("thing#"):
                state.adjs[(otid, adj_name)] = ("unknown", "another thing of the same kind may have changed it")
                self._evict_thing_judges(state, otid)

    def _resolve_adj_name(self, kind, adj_key):
        K = self.compiler.kinds.get(kind)
        if K is not None:
            for aname, aobj in K.adjectives.items():
                if aobj.mark == adj_key or aname == adj_key:
                    return aname
        return adj_key

    def _after_mutation_reactions(self, state, kind_key=None, is_global=False):
        if not self.compiler.reaction_effects and not self.has_settled_or_keeps:
            return
        affected = set()
        if kind_key is not None:
            affected.add(kind_key)
        fired = set()
        settled_done = False
        nonlocal_ids = {id(e) for e in getattr(self.compiler, "nonlocal_reactions", ())}
        changed = True
        while changed:
            changed = False
            for reacting, extra in self.compiler.reaction_effects:
                if id(extra) in fired:
                    continue
                triggers = (is_global and id(extra) in nonlocal_ids) or any(
                    reacting == k or self._is_subkind(k, reacting) or self._is_subkind(reacting, k)
                    for k in affected
                )
                if not triggers:
                    continue
                fired.add(id(extra))
                changed = True
                for key, _, _ in extra.changes:
                    self._mark_unknown_effect(state, key, "a reaction may change it")
                    if key[0] in ("field", "mark"):
                        affected.add(key[1])
                    elif key[0] in ("var", "things", "file", "library"):
                        is_global = True
            if self.in_top_level and self.has_settled_or_keeps and not settled_done:
                settled_done = True
                for key in getattr(self.compiler, "keep_and_settled_changes", ()):
                    self._mark_unknown_effect(state, key, "a kept value or settled block may change it")
                    if key[0] in ("field", "mark"):
                        if key[1] not in affected:
                            affected.add(key[1])
                            changed = True
                    elif key[0] in ("var", "things", "file", "library"):
                        if not is_global:
                            is_global = True
                            changed = True

    def _mark_unknown_effect(self, state, key, reason):
        if key[0] == "var":
            slot = key[1].slot
            if slot in state.env and slot not in state.old_env and slot not in state.written_env:
                state.old_env[slot] = state.env[slot]
            state.written_env.add(slot)
            state.env[slot] = ("unknown", reason)
        elif key[0] == "field":
            _, kind, prop, _ = key
            for tid, k in list(state.thing_kinds.items()):
                if self._is_subkind(k, kind) or self._is_subkind(kind, k):
                    fkey = (tid, prop)
                    if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                        state.old_fields[fkey] = state.fields[fkey]
                    state.written_fields.add(fkey)
                    state.fields[fkey] = ("unknown", reason)
                    self._evict_thing_judges(state, tid)
        elif key[0] == "mark":
            _, kind, adj_key, _ = key
            adj_name = self._resolve_adj_name(kind, adj_key)
            for tid, k in list(state.thing_kinds.items()):
                if self._is_subkind(k, kind) or self._is_subkind(kind, k):
                    state.adjs[(tid, adj_name)] = ("unknown", reason)
                    self._evict_thing_judges(state, tid)
        elif key[0] == "things":
            removed_kind = key[1]
            for tid, k in list(state.thing_kinds.items()):
                K = self.compiler.kinds.get(k)
                if K is None:
                    continue
                for prop, ftype in K.fields.items():
                    bt = ftype[:-1] if ftype.endswith("?") else ftype
                    if bt in self.compiler.kinds and (self._is_subkind(removed_kind, bt) or self._is_subkind(bt, removed_kind)):
                        fkey = (tid, prop)
                        if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                            state.old_fields[fkey] = state.fields[fkey]
                        state.written_fields.add(fkey)
                        state.fields[fkey] = ("unknown", reason)
                        self._evict_thing_judges(state, tid)
            self._evict_thing_judges(state)
        elif key[0] == "library":
            for slot in list(state.env):
                if slot in state.env and slot not in state.old_env and slot not in state.written_env:
                    state.old_env[slot] = state.env[slot]
                state.written_env.add(slot)
                state.env[slot] = ("unknown", reason)
            for tid, k in list(state.thing_kinds.items()):
                K = self.compiler.kinds.get(k)
                if K is None:
                    continue
                for prop in K.fields:
                    fkey = (tid, prop)
                    if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                        state.old_fields[fkey] = state.fields[fkey]
                    state.written_fields.add(fkey)
                    state.fields[fkey] = ("unknown", reason)
            for akey in list(state.adjs):
                state.adjs[akey] = ("unknown", reason)
            self._evict_thing_judges(state)

    def _record_unreachable_promises(self, steps):
        for st in steps:
            if isinstance(st, SPromise):
                if not any(r.line is st.line for r in self.results):
                    self.results.append(ProofResult(
                        "holds", st.line, "holds (never reached)",
                        hint="Earlier conditions rule out every path to this sentence.",
                        is_top_level=self.in_top_level,
                    ))
            elif isinstance(st, SSeq):
                self._record_unreachable_promises(st.steps)
            elif isinstance(st, SIf):
                for _, b in st.branches:
                    self._record_unreachable_promises(b)
                self._record_unreachable_promises(st.else_steps)
            elif isinstance(st, STry):
                self._record_unreachable_promises(st.body)
                for _, h in st.handlers:
                    self._record_unreachable_promises(h)
                self._record_unreachable_promises(st.always_steps)
            elif isinstance(st, SLoop):
                self._record_unreachable_promises(st.body)

    def _exec_steps(self, steps, states, return_bucket=None, loop_stack=(), fail_bucket=None):
        cur = states
        for idx, step in enumerate(steps):
            if not cur:
                self._record_unreachable_promises(steps[idx:])
                break
            if len(cur) > self.path_budget:
                raise _CantTell(f"there are more than {MAX_PATHS} paths through the sentences before this promise",
                                getattr(step, "line", None))
            cur = self._exec_one(step, cur, return_bucket, loop_stack, fail_bucket)
        return cur

    def _exec_one(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        if step is None:
            raise _CantTell("I can't follow a sentence here yet")
        if isinstance(step, SNoop):
            for ex in step.exprs:
                for st in states:
                    self._check_nested_workouts(ex, st)
            return states
        if isinstance(step, SMutate):
            out = []
            for st in states:
                nst = st.copy()
                for ex in step.exprs:
                    self._check_nested_workouts(ex, nst)
                if step.kind == "var" and step.target is not None:
                    if step.target in nst.env and step.target not in nst.old_env and step.target not in nst.written_env:
                        nst.old_env[step.target] = nst.env[step.target]
                    nst.written_env.add(step.target)
                    nst.env[step.target] = ("unknown", "it was changed in a way I can't follow yet")
                elif step.kind == "field" and step.prop is not None:
                    for tid, k in list(nst.thing_kinds.items()):
                        if step.thing_kind is None or self._is_subkind(k, step.thing_kind) or self._is_subkind(step.thing_kind, k):
                            fkey = (tid, step.prop)
                            if fkey in nst.fields and fkey not in nst.old_fields and fkey not in nst.written_fields:
                                nst.old_fields[fkey] = nst.fields[fkey]
                            nst.written_fields.add(fkey)
                            nst.fields[fkey] = ("unknown", "it was changed in a way I can't follow yet")
                            self._evict_thing_judges(nst, tid)
                self._after_mutation_reactions(nst, kind_key=step.thing_kind, is_global=True)
                out.append(nst)
            return out
        if isinstance(step, SSeq):
            return self._exec_steps(step.steps, states, return_bucket, loop_stack, fail_bucket)
        if isinstance(step, SPromise):
            res = self._check_cond_holds(
                step.cond, states, step.line,
                lambda st, m, ce, ans, ec, ev: self._describe_failure(st, m, step.cond),
                teach="promise_broken",
            )
            self.results.append(res)
            out = []
            for st in states:
                try:
                    out.extend(self._split_cond(step.cond, True, st))
                except _CantTell:
                    out.append(st)
            return out
        if isinstance(step, SAssign):
            out = []
            for st in states:
                try:
                    pairs = self._eval_expr_branches(step.expr, st)
                except _CantTell as cant:
                    self._check_nested_workouts(step.expr, st)
                    pairs = [(st.copy(), ("unknown", cant.reason))]
                for nst, val in pairs:
                    if step.target_kind == "var":
                        if step.val_type:
                            nst.var_types[step.target] = step.val_type
                        if step.target in nst.env and step.target not in nst.old_env and step.target not in nst.written_env:
                            nst.old_env[step.target] = nst.env[step.target]
                        elif (self.active_proc is not None and step.target in self.compiler.globals.names
                              and step.target not in nst.old_env and step.target not in nst.written_env and step.val_type):
                            try:
                                init_v = self._make_unknown_for_type(nst, step.val_type, nice_label(step.name or str(step.target)), source="var")
                                nst.old_env[step.target] = init_v
                            except _CantTell:
                                pass
                        nst.written_env.add(step.target)
                        nst.env[step.target] = val
                        if step.name and step.val_type:
                            nst.note_var(step.target, nice_label(step.name), step.val_type)
                        if step.target in self.compiler.globals.names:
                            self._after_mutation_reactions(nst, is_global=True)
                    elif step.target_kind == "field":
                        try:
                            tpairs = self._eval_expr_branches(step.target, nst)
                        except _CantTell as cant:
                            self._check_nested_workouts(step.target, nst)
                            if self.check_rules:
                                self._mark_rules_unknown_for_prop(step.thing_kind, step.prop)
                            for otid, ok in list(nst.thing_kinds.items()):
                                if step.thing_kind is None or self._is_subkind(ok, step.thing_kind) or self._is_subkind(step.thing_kind, ok):
                                    fkey = (otid, step.prop)
                                    if fkey in nst.fields and fkey not in nst.old_fields and fkey not in nst.written_fields:
                                        nst.old_fields[fkey] = nst.fields[fkey]
                                    nst.written_fields.add(fkey)
                                    nst.fields[fkey] = ("unknown", cant.reason)
                                    self._evict_thing_judges(nst, otid)
                            self._after_mutation_reactions(nst, kind_key=step.thing_kind, is_global=True)
                            out.append(nst)
                            continue
                        for tst, tval in tpairs:
                            if isinstance(tval, tuple) and tval[0] == "thing":
                                tid = tval[1]
                                kind_key = tst.thing_kinds.get(tid) or step.thing_kind
                                if self.check_rules and kind_key is not None:
                                    K = self.compiler.kinds.get(kind_key)
                                    for rule in self._kind_rules(kind_key):
                                        rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
                                        if step.prop in rprops and len(rprops) > 1 and K is not None:
                                            for rp in rprops:
                                                if (tid, rp) not in tst.fields and rp in K.fields:
                                                    try:
                                                        tst.fields[(tid, rp)] = self._make_unknown_for_type(
                                                            tst, K.fields[rp], f"{self._thing_label(tst, tid)}'s {rp}", source="field"
                                                        )
                                                        tst.old_fields.setdefault((tid, rp), tst.fields[(tid, rp)])
                                                    except _CantTell:
                                                        pass
                                            self._assume_rules_for_thing(tst, tid, only_prop=step.prop)
                                fkey = (tid, step.prop)
                                if fkey not in tst.old_fields and fkey not in tst.written_fields:
                                    if fkey in tst.fields:
                                        tst.old_fields[fkey] = tst.fields[fkey]
                                    elif step.val_type:
                                        try:
                                            init_v = self._make_unknown_for_type(tst, step.val_type, f"{self._thing_label(tst, tid)}'s {step.prop}", source="field")
                                            tst.old_fields[fkey] = init_v
                                        except _CantTell:
                                            pass
                                tst.written_fields.add(fkey)
                                tst.fields[fkey] = val
                                self._invalidate_unaliased_field(tst, tid, kind_key, step.prop)
                                self._evict_thing_judges(tst, tid)
                                if self.check_rules:
                                    if isinstance(val, tuple) and val[0] == "unknown":
                                        self._mark_rules_unknown_for_prop(kind_key, step.prop)
                                    else:
                                        self._check_mutation_rules(tst, tid, step.prop, step.line, step.expr_text)
                                self._after_mutation_reactions(tst, kind_key=kind_key)
                            out.append(tst)
                        continue
                    out.append(nst)
            return out
        if isinstance(step, SSetAdj):
            out = []
            for st in states:
                for nst, tval in self._eval_expr_branches(step.target, st.copy()):
                    if isinstance(tval, tuple) and tval[0] == "thing":
                        tid = tval[1]
                        kind_key = nst.thing_kinds.get(tid)
                        nst.adjs[(tid, step.adj)] = ("lit", step.value)
                        self._invalidate_unaliased_adj(nst, tid, kind_key, step.adj)
                        self._evict_thing_judges(nst, tid)
                        self._after_mutation_reactions(nst, kind_key=kind_key)
                    out.append(nst)
            return out
        if isinstance(step, SIf):
            remaining = states
            done = []
            for cond, body in step.branches:
                taken = []
                not_taken = []
                for st in remaining:
                    taken.extend(self._split_cond(cond, True, st.copy()))
                    not_taken.extend(self._split_cond(cond, False, st.copy()))
                if taken:
                    done.extend(self._exec_steps(body, taken, return_bucket, loop_stack, fail_bucket))
                else:
                    self._record_unreachable_promises(body)
                remaining = not_taken
                if not remaining:
                    break
            if remaining:
                done.extend(self._exec_steps(step.else_steps, remaining, return_bucket, loop_stack, fail_bucket))
            else:
                self._record_unreachable_promises(step.else_steps)
            return done
        if isinstance(step, SJudge):
            out = []
            for st in states:
                nst = st.copy()
                q_val = self._eval_judge_text(step.question_expr, step.question_text, nst)
                s_val = self._eval_judge_text(step.subject_expr, step.subject_text, nst)
                cset_key = step.cset.name if step.cset is not None else None
                if q_val is not None and s_val is not None:
                    q_key = (q_val, s_val, cset_key, step.scale)
                    if q_key in nst.known_judges:
                        val, lval, prev_line = nst.known_judges[q_key]
                        nst.env[step.slot] = val
                        nst.var_types[step.slot] = "percent" if step.cset is None else step.cset.name
                        if step.lslot is not None:
                            nst.var_types[step.lslot] = "percent"
                            if lval is None:
                                choices = tuple(step.cset.displays)
                                lvid = nst.fresh_var("rat", "percent", nice_label(step.lname), source="judge",
                                                     question=q_val, subject=s_val,
                                                     choices=choices, scale=step.scale,
                                                     is_likelihood=True)
                                lo_bound = Fraction(1, len(choices)) if (not step.scale and choices) else Fraction(0)
                                nst.add_lin(LinTerm.var(lvid), ">=", lo_bound)
                                nst.add_lin(LinTerm.var(lvid), "<=", Fraction(1))
                                lval = ("rat", LinTerm.var(lvid))
                                nst.known_judges[q_key] = (val, lval, prev_line)
                            nst.env[step.lslot] = lval
                        out.append(nst)
                        continue
                else:
                    for (pq, _, pcset, pscale), (_, _, pline) in nst.known_judges.items():
                        if pcset == cset_key and pscale == step.scale and (q_val is None or pq == q_val):
                            raise _CantTell(f"the judgements on lines {pline.number} and {step.line.number} might or might not ask the same question", step.line)
                q_str = q_val if q_val is not None else step.question_text
                s_str = s_val if s_val is not None else step.subject_text
                if step.cset is None:
                    vid = nst.fresh_var("rat", "percent", nice_label(step.name), source="judge",
                                        question=q_str, subject=s_str)
                    nst.add_lin(LinTerm.var(vid), ">=", Fraction(0))
                    nst.add_lin(LinTerm.var(vid), "<=", Fraction(1))
                    val = ("rat", LinTerm.var(vid))
                    nst.env[step.slot] = val
                    nst.var_types[step.slot] = "percent"
                    if q_val is not None and s_val is not None:
                        nst.known_judges[(q_val, s_val, cset_key, step.scale)] = (val, None, step.line)
                    out.append(nst)
                else:
                    choices = tuple(step.cset.displays)
                    vid = nst.fresh_var("choice", step.cset.name, nice_label(step.name), domain=choices, source="judge",
                                        question=q_str, subject=s_str, choices=choices, scale=step.scale)
                    val = ("sym", vid)
                    lval = None
                    if step.lslot is not None:
                        lvid = nst.fresh_var("rat", "percent", nice_label(step.lname), source="judge",
                                             question=q_str, subject=s_str, choices=choices, scale=step.scale,
                                             is_likelihood=True)
                        lo_bound = Fraction(1, len(choices)) if (not step.scale and choices) else Fraction(0)
                        nst.add_lin(LinTerm.var(lvid), ">=", lo_bound)
                        nst.add_lin(LinTerm.var(lvid), "<=", Fraction(1))
                        lval = ("rat", LinTerm.var(lvid))
                        nst.env[step.lslot] = lval
                        nst.var_types[step.lslot] = "percent"
                    nst.env[step.slot] = val
                    nst.var_types[step.slot] = step.cset.name
                    if q_val is not None and s_val is not None:
                        nst.known_judges[(q_val, s_val, cset_key, step.scale)] = (val, lval, step.line)
                    out.append(nst)
            return out
        if isinstance(step, SAsk):
            out = []
            for st in states:
                nst = st.copy()
                t = step.type_ + "?" if step.optional and not step.type_.endswith("?") else step.type_
                nst.var_types[step.slot] = t
                try:
                    nst.env[step.slot] = self._make_unknown_for_type(nst, t, nice_label(step.name), source=step.source)
                except _CantTell as cant:
                    nst.env[step.slot] = ("unknown", cant.reason)
                out.append(nst)
            return out
        if isinstance(step, SCreate):
            out = []
            for st in states:
                nst = st.copy()
                tid = step.thing_key if step.thing_key is not None else f"new#{nst.next_thing}"
                if step.thing_key is None:
                    nst.next_thing += 1
                nst.thing_kinds[tid] = step.kind
                nst.exact_things.add(tid)
                nst.thing_labels[tid] = step.display or (nice_label(step.var_name) if step.var_name else tid)
                if step.display:
                    nst.fields[(tid, "name")] = ("lit", step.display)
                K = self.compiler.kinds.get(step.kind)
                if K is not None:
                    for adj_name, adj in K.adjectives.every():
                        if adj.stored:
                            nst.adjs[(tid, adj_name)] = ("lit", adj_name in step.adjs)
                for prop, fexpr in step.fields:
                    try:
                        nst.fields[(tid, prop)] = self._eval_one_val(fexpr, nst)
                    except _CantTell as cant:
                        self._check_nested_workouts(fexpr, nst)
                        nst.fields[(tid, prop)] = ("unknown", cant.reason)
                if step.slot is not None:
                    nst.env[step.slot] = ("thing", tid)
                    nst.var_types[step.slot] = step.kind
                if self.check_rules:
                    for prop, _ in step.fields:
                        val = nst.fields.get((tid, prop))
                        if isinstance(val, tuple) and val[0] == "unknown":
                            self._mark_rules_unknown_for_prop(step.kind, prop)
                        else:
                            self._check_mutation_rules(nst, tid, prop, step.line)
                self._after_mutation_reactions(nst, kind_key=step.kind)
                out.append(nst)
            return out
        if isinstance(step, SRemove):
            out = []
            for st in states:
                nst = st.copy()
                try:
                    tval = self._eval_one_val(step.target, nst)
                except _CantTell:
                    self._check_nested_workouts(step.target, nst)
                    tval = None
                if isinstance(tval, tuple) and tval[0] == "thing" and not str(tval[1]).startswith("thing#"):
                    tid = tval[1]
                    for fkey, fval in list(nst.fields.items()):
                        if fval == ("thing", tid):
                            if fkey not in nst.old_fields and fkey not in nst.written_fields:
                                nst.old_fields[fkey] = fval
                            nst.written_fields.add(fkey)
                            nst.fields[fkey] = ("lit", None)
                            if self.check_rules:
                                self._check_mutation_rules(nst, fkey[0], fkey[1], step.line)
                else:
                    rem_kind = nst.thing_kinds.get(tval[1]) if (isinstance(tval, tuple) and tval[0] == "thing") else None
                    for otid, ok in list(nst.thing_kinds.items()):
                        K = self.compiler.kinds.get(ok)
                        if K is None:
                            continue
                        for prop, ftype in K.fields.items():
                            bt = ftype[:-1] if ftype.endswith("?") else ftype
                            if bt in self.compiler.kinds and (rem_kind is None or self._is_subkind(rem_kind, bt) or self._is_subkind(bt, rem_kind)):
                                fkey = (otid, prop)
                                if fkey in nst.fields and fkey not in nst.old_fields and fkey not in nst.written_fields:
                                    nst.old_fields[fkey] = nst.fields[fkey]
                                nst.written_fields.add(fkey)
                                nst.fields[fkey] = ("unknown", "a removed thing may have cleared this property")
                                if self.check_rules:
                                    self._mark_rules_unknown_for_prop(ok, prop)
                self._evict_thing_judges(nst)
                self._after_mutation_reactions(nst, is_global=True)
                out.append(nst)
            return out
        if isinstance(step, STry):
            saved = [st.copy() for st in states]
            local_returns = [] if step.always_steps else return_bucket
            local_loops = tuple({"id": ctx["id"], "skips": [], "stops": []} for ctx in loop_stack) if step.always_steps else loop_stack
            body_fails = []
            ok_out = self._exec_steps(step.body, states, local_returns, local_loops, fail_bucket=body_fails)
            fail_out = []
            handler_fails = []
            has_catch_all = any(tests is None for tests, _ in step.handlers)
            for _, hbody in step.handlers:
                fail_out.extend(self._exec_steps(hbody, [st.copy() for st in saved], local_returns, local_loops, fail_bucket=handler_fails))
            escaping_fails = list(handler_fails)
            if not has_catch_all:
                escaping_fails.extend(st.copy() for st in saved)
            combined = ok_out + fail_out
            if step.always_steps:
                combined = self._exec_steps(step.always_steps, combined, return_bucket, loop_stack, fail_bucket)
                for ret_st, ret_val in local_returns:
                    for after_st in self._exec_steps(step.always_steps, [ret_st], return_bucket, loop_stack, fail_bucket):
                        if return_bucket is not None:
                            return_bucket.append((after_st, ret_val))
                for orig_ctx, loc_ctx in zip(loop_stack, local_loops):
                    if loc_ctx["skips"]:
                        orig_ctx["skips"].extend(self._exec_steps(step.always_steps, loc_ctx["skips"], return_bucket, loop_stack, fail_bucket))
                    if loc_ctx["stops"]:
                        orig_ctx["stops"].extend(self._exec_steps(step.always_steps, loc_ctx["stops"], return_bucket, loop_stack, fail_bucket))
                if escaping_fails:
                    after_fails = self._exec_steps(step.always_steps, escaping_fails, return_bucket, loop_stack, fail_bucket)
                    if fail_bucket is not None:
                        fail_bucket.extend(after_fails)
            elif fail_bucket is not None and escaping_fails:
                fail_bucket.extend(escaping_fails)
            return combined
        if isinstance(step, SReturn):
            if return_bucket is not None:
                for st in states:
                    if step.expr is not None:
                        for nst, val in self._eval_expr_branches(step.expr, st):
                            return_bucket.append((nst, val))
                    else:
                        return_bucket.append((st, None))
            return []
        if isinstance(step, SFail):
            if step.kind != "end" and fail_bucket is not None:
                fail_bucket.extend(st.copy() for st in states)
            return []
        if isinstance(step, SLoopCtrl):
            for ctx in reversed(loop_stack):
                if ctx["id"] == step.loop_id:
                    if step.kind == "skip":
                        ctx["skips"].extend(states)
                    elif step.kind == "stop":
                        ctx["stops"].extend(states)
                    break
            return []
        if isinstance(step, SLoop):
            return self._exec_loop(step, states, return_bucket, loop_stack, fail_bucket)
        if isinstance(step, SCall):
            return self._exec_call(step, states)
        if isinstance(step, SOpaque):
            for ex in step.exprs:
                for st in states:
                    self._check_nested_workouts(ex, st)
            raise _CantTell(step.reason, step.line)
        return states

    def _eval_judge_text(self, expr, fallback_text, state):
        if expr is None:
            return None
        try:
            pairs = self._eval_expr_branches(expr, state.copy())
        except _CantTell:
            return None
        if len(pairs) == 1:
            _, val = pairs[0]
            if val[0] == "lit" and isinstance(val[1], str):
                return val[1]
            if val[0] == "thing":
                return f"thing:{val[1]}"
        return None

    def _modified_in(self, steps):
        vars_mod = set()
        fields_mod = set()
        adjs_mod = set()
        kinds_mod = set()
        touches_global = False
        has_opaque = False

        def walk(seq):
            nonlocal has_opaque, touches_global
            for st in seq:
                if st is None or isinstance(st, SOpaque):
                    has_opaque = True
                    touches_global = True
                elif isinstance(st, SMutate):
                    touches_global = True
                    if st.kind == "var" and st.target is not None:
                        vars_mod.add(st.target)
                    elif st.kind == "field" and st.prop is not None:
                        fields_mod.add(st.prop)
                        if st.thing_kind is not None:
                            kinds_mod.add(st.thing_kind)
                elif isinstance(st, SSeq):
                    walk(st.steps)
                elif isinstance(st, (SAssign, SAugAssign)):
                    if st.target_kind == "var":
                        vars_mod.add(st.target)
                        if st.target in self.compiler.globals.names:
                            touches_global = True
                    elif st.target_kind == "field":
                        fields_mod.add(st.prop)
                        if st.thing_kind is not None:
                            kinds_mod.add(st.thing_kind)
                elif isinstance(st, SSetAdj):
                    adjs_mod.add(st.adj)
                    for k, K in self.compiler.kinds.items():
                        if st.adj in K.adjectives:
                            kinds_mod.add(k)
                elif isinstance(st, SIf):
                    for _, b in st.branches:
                        walk(b)
                    walk(st.else_steps)
                elif isinstance(st, STry):
                    walk(st.body)
                    for _, h in st.handlers:
                        walk(h)
                    walk(st.always_steps)
                elif isinstance(st, SLoop):
                    walk(st.body)
                elif isinstance(st, (SJudge, SAsk)):
                    vars_mod.add(st.slot)
                    if isinstance(st, SJudge) and st.lslot is not None:
                        vars_mod.add(st.lslot)
                elif isinstance(st, SCall):
                    if st.proc.effects is not None:
                        for key, _, _ in st.proc.effects.changes:
                            if key[0] == "var":
                                vars_mod.add(key[1].slot)
                                if key[1].slot in self.compiler.globals.names:
                                    touches_global = True
                            elif key[0] == "field":
                                fields_mod.add(key[2])
                                kinds_mod.add(key[1])
                            elif key[0] == "mark":
                                adjs_mod.add(self._resolve_adj_name(key[1], key[2]))
                                kinds_mod.add(key[1])
                            elif key[0] in ("things", "library"):
                                has_opaque = True
                                touches_global = True
                    if st.ret_slot is not None:
                        vars_mod.add(st.ret_slot)
                        if st.ret_slot in self.compiler.globals.names:
                            touches_global = True
                    if st.ret_target is not None:
                        rt_kind = st.ret_target[0]
                        if rt_kind == "var":
                            vars_mod.add(st.ret_target[1])
                            if st.ret_target[1] in self.compiler.globals.names:
                                touches_global = True
                        elif rt_kind == "field":
                            fields_mod.add(st.ret_target[2])
                            if st.ret_target[3] is not None:
                                kinds_mod.add(st.ret_target[3])
                        elif rt_kind in ("entry", "item"):
                            has_opaque = True
                            touches_global = True
                elif isinstance(st, (SCreate, SRemove)):
                    has_opaque = True
                    touches_global = True
                    if isinstance(st, SCreate):
                        kinds_mod.add(st.kind)

        walk(steps)
        if self.compiler.reaction_effects or (self.in_top_level and self.has_settled_or_keeps):
            fired = set()
            settled_done = False
            nonlocal_ids = {id(e) for e in getattr(self.compiler, "nonlocal_reactions", ())}
            changed = True
            while changed:
                changed = False
                for reacting, extra in self.compiler.reaction_effects:
                    if id(extra) in fired:
                        continue
                    triggers = (touches_global and id(extra) in nonlocal_ids) or any(
                        reacting == k or self._is_subkind(k, reacting) or self._is_subkind(reacting, k)
                        for k in kinds_mod
                    )
                    if not triggers:
                        continue
                    fired.add(id(extra))
                    changed = True
                    for key, _, _ in extra.changes:
                        if key[0] == "var":
                            vars_mod.add(key[1].slot)
                            touches_global = True
                        elif key[0] == "field":
                            fields_mod.add(key[2])
                            kinds_mod.add(key[1])
                        elif key[0] == "mark":
                            adjs_mod.add(self._resolve_adj_name(key[1], key[2]))
                            kinds_mod.add(key[1])
                        elif key[0] in ("things", "library"):
                            has_opaque = True
                            touches_global = True
                if self.in_top_level and self.has_settled_or_keeps and not settled_done:
                    settled_done = True
                    for key in getattr(self.compiler, "keep_and_settled_changes", ()):
                        if key[0] == "var":
                            vars_mod.add(key[1].slot)
                            if not touches_global:
                                touches_global = True
                                changed = True
                        elif key[0] == "field":
                            fields_mod.add(key[2])
                            if key[1] not in kinds_mod:
                                kinds_mod.add(key[1])
                                changed = True
                        elif key[0] == "mark":
                            adjs_mod.add(self._resolve_adj_name(key[1], key[2]))
                            if key[1] not in kinds_mod:
                                kinds_mod.add(key[1])
                                changed = True
                        elif key[0] in ("things", "library"):
                            has_opaque = True
                            if not touches_global:
                                touches_global = True
                                changed = True
        return vars_mod, fields_mod, adjs_mod, has_opaque

    def _slot_type(self, state, slot):
        if slot in state.var_types:
            return state.var_types[slot]
        b = self.compiler.globals.names.get(slot)
        if b is not None:
            return b.type
        old = state.env.get(slot)
        if isinstance(old, tuple):
            if old[0] == "rat":
                if len(old[1].coeffs) == 1:
                    vid = next(iter(old[1].coeffs))
                    if vid < len(state.metas):
                        return state.metas[vid].type_
                return "number"
            if old[0] == "sym" and old[1] < len(state.metas):
                return state.metas[old[1]].type_
            if old[0] == "lit":
                if isinstance(old[1], bool):
                    return "yes or no"
                if isinstance(old[1], str):
                    return "text"
            if old[0] == "thing":
                return state.thing_kinds.get(old[1])
        return None

    def _slot_label(self, state, slot):
        b = self.compiler.globals.names.get(slot)
        if b is not None:
            return nice_label(b.name)
        for s_slot, lbl, _ in state.recent_vars:
            if s_slot == slot:
                return lbl
        return nice_label(str(slot))

    def _havoc(self, state, vars_mod, fields_mod, adjs_mod, unknown_reason=None):
        nst = state.copy()
        for slot in vars_mod:
            if slot in nst.env and slot not in nst.old_env and slot not in nst.written_env:
                nst.old_env[slot] = nst.env[slot]
            nst.written_env.add(slot)
            if unknown_reason is not None:
                nst.env[slot] = ("unknown", unknown_reason)
            else:
                vtype = self._slot_type(nst, slot)
                if vtype is not None:
                    try:
                        nst.env[slot] = self._make_unknown_for_type(nst, vtype, self._slot_label(nst, slot), source="var")
                    except _CantTell:
                        nst.env.pop(slot, None)
                else:
                    nst.env.pop(slot, None)
        for tid, k in list(nst.thing_kinds.items()):
            K = self.compiler.kinds.get(k)
            if K is None:
                continue
            for prop in list(K.fields):
                if prop in fields_mod or "*" in fields_mod:
                    key = (tid, prop)
                    if key not in nst.old_fields and key not in nst.written_fields:
                        if key in nst.fields:
                            nst.old_fields[key] = nst.fields[key]
                        else:
                            try:
                                nst.old_fields[key] = self._make_unknown_for_type(
                                    nst, K.fields[prop], f"{self._thing_label(nst, tid)}'s {prop}", source="field"
                                )
                            except _CantTell:
                                pass
                    nst.written_fields.add(key)
                    if unknown_reason is not None:
                        nst.fields[key] = ("unknown", unknown_reason)
                    else:
                        try:
                            nst.fields[key] = self._make_unknown_for_type(
                                nst, K.fields[prop], f"{self._thing_label(nst, tid)}'s {prop}", source="field"
                            )
                        except _CantTell:
                            nst.fields.pop(key, None)
                    self._evict_thing_judges(nst, tid)
        for key in list(nst.adjs):
            if key[1] in adjs_mod or "*" in adjs_mod:
                if unknown_reason is not None:
                    nst.adjs[key] = ("unknown", unknown_reason)
                else:
                    nst.adjs.pop(key, None)
                self._evict_thing_judges(nst, key[0])
        return nst

    def _scan_unproved_loop(self, steps, outer_ids=()):
        has_promise = has_return = has_pre_call = has_rule_mut = False
        outer_ctrls = []
        outer_set = set(outer_ids)

        def walk(seq):
            nonlocal has_promise, has_return, has_pre_call, has_rule_mut
            for st in seq:
                if isinstance(st, SPromise):
                    has_promise = True
                elif isinstance(st, SReturn):
                    has_return = True
                    if self._expr_has_pre_workout(st.expr):
                        has_pre_call = True
                elif isinstance(st, SCall):
                    if st.proc.pre_line is not None or any(self._expr_has_pre_workout(a) for a in st.args):
                        has_pre_call = True
                elif isinstance(st, SAssign):
                    if st.target_kind == "field":
                        has_rule_mut = True
                    if self._expr_has_pre_workout(st.expr) or (st.target_kind == "field" and self._expr_has_pre_workout(st.target)):
                        has_pre_call = True
                elif isinstance(st, (SNoop, SMutate, SOpaque)):
                    if any(self._expr_has_pre_workout(e) for e in st.exprs):
                        has_pre_call = True
                elif isinstance(st, SCreate):
                    has_rule_mut = True
                    if any(self._expr_has_pre_workout(e) for _, e in st.fields):
                        has_pre_call = True
                elif isinstance(st, SRemove):
                    has_rule_mut = True
                    if self._expr_has_pre_workout(st.target):
                        has_pre_call = True
                elif isinstance(st, SLoopCtrl):
                    if st.loop_id in outer_set:
                        outer_ctrls.append((st.kind, st.loop_id))
                elif isinstance(st, SSeq):
                    walk(st.steps)
                elif isinstance(st, SIf):
                    for c, b in st.branches:
                        if self._expr_has_pre_workout(c):
                            has_pre_call = True
                        walk(b)
                    walk(st.else_steps)
                elif isinstance(st, STry):
                    walk(st.body)
                    for _, h in st.handlers:
                        walk(h)
                    walk(st.always_steps)
                elif isinstance(st, SLoop):
                    if st.inv_line is not None:
                        has_promise = True
                    if self._expr_has_pre_workout(st.cond) or self._expr_has_pre_workout(st.count_expr):
                        has_pre_call = True
                    walk(st.body)

        walk(steps)
        return has_promise, has_return, has_pre_call, has_rule_mut, outer_ctrls

    def _expr_has_pre_workout(self, expr):
        if expr is None:
            return False
        if isinstance(expr, SWorkout):
            return expr.workout.pre_line is not None or any(self._expr_has_pre_workout(a) for a in expr.args)
        if isinstance(expr, SUnknown):
            return any(self._expr_has_pre_workout(s) for s in expr.nested)
        if isinstance(expr, (SBin, SCmp, SMinMax, SOrElse)):
            return self._expr_has_pre_workout(expr.left) or self._expr_has_pre_workout(expr.right)
        if isinstance(expr, (SNeg, SAbs, SNot, SIsNone, SIsKind)):
            return self._expr_has_pre_workout(getattr(expr, "inner", getattr(expr, "target", None)))
        if isinstance(expr, SField):
            return self._expr_has_pre_workout(expr.target)
        if isinstance(expr, SWhether):
            return self._expr_has_pre_workout(expr.cond)
        if isinstance(expr, SBetween):
            return any(self._expr_has_pre_workout(x) for x in (expr.val, expr.lo, expr.hi))
        if isinstance(expr, SBool):
            return any(self._expr_has_pre_workout(p) for p in expr.parts)
        return False

    def _exec_loop(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        if step.count_expr is not None:
            for st in states:
                self._check_nested_workouts(step.count_expr, st)
        vars_mod, fields_mod, adjs_mod, has_opaque = self._modified_in(step.body)
        if step.inv_line is None:
            if step.cond is not None:
                for st in states:
                    self._check_nested_workouts(step.cond, st)
            reason = f'it is changed by the loop on line {step.line.number}, which has no "Each time round" promise'
            outer_ids = [ctx["id"] for ctx in loop_stack]
            has_promise, has_return, has_pre_call, has_rule_mut, outer_ctrls = self._scan_unproved_loop(step.body, outer_ids)
            if has_rule_mut and self.check_rules:
                if has_opaque:
                    self._mark_rules_unknown_for_prop(None, "*")
                else:
                    for prop in fields_mod:
                        self._mark_rules_unknown_for_prop(None, prop)
            if has_promise or has_pre_call or outer_ctrls or (has_return and return_bucket is not None):
                self.results.append(ProofResult(
                    "unknown", step.line,
                    'I can\'t tell what holds inside or after this loop without an "Each time round" promise.',
                    hint='Start this loop with "Each time round, <condition>." to state what stays true on every round.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                ))
            if has_opaque:
                vars_mod = set(vars_mod) | set(states[0].env) if states else vars_mod
                fields_mod = set(fields_mod) | {"*"}
                adjs_mod = set(adjs_mod) | {"*"}
            out = [self._havoc(st, vars_mod, fields_mod, adjs_mod, unknown_reason=reason) for st in states]
            for ctrl_kind, ctrl_id in outer_ctrls:
                for ctx in reversed(loop_stack):
                    if ctx["id"] == ctrl_id:
                        if ctrl_kind == "skip":
                            ctx["skips"].extend(st.copy() for st in out)
                        elif ctrl_kind == "stop":
                            ctx["stops"].extend(st.copy() for st in out)
                        break
            if has_return and return_bucket is not None:
                for st in out:
                    return_bucket.append((st, ("unknown", reason)))
            return out

        clauses = step.inv_clauses if step.inv_clauses else ((step.invariant, step.inv_line),)
        bad_clauses = []
        for c_sym, c_line in clauses:
            if c_sym is None or isinstance(c_sym, SUnknown):
                reason = c_sym.reason if isinstance(c_sym, SUnknown) else "I can't follow this condition yet"
                self.results.append(ProofResult(
                    "unknown", c_line,
                    f"I can't tell whether this holds in every case: {reason}.",
                    hint='Write "Each time round" with comparisons and arithmetic I can follow.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                ))
                bad_clauses.append(c_line)
        if bad_clauses:
            return [self._havoc(st, vars_mod, fields_mod, adjs_mod, unknown_reason="an \"Each time round\" promise could not be followed") for st in states]

        entry_ok = {}
        for c_sym, c_line in clauses:
            entry_res = self._check_cond_holds(
                c_sym, states, c_line,
                lambda st, m, ce, ans, ec, ev, cs=c_sym: self._describe_failure(st, m, cs, "This doesn't hold when the loop starts."),
                teach="promise_broken",
            )
            entry_ok[id(c_line)] = entry_res.status == "holds"
            if entry_res.status != "holds":
                self.results.append(entry_res)

        if has_opaque:
            vars_mod = set(vars_mod) | (set(states[0].env) if states else set())
            fields_mod = set(fields_mod) | {"*"}
            adjs_mod = set(adjs_mod) | {"*"}

        inductive = []
        for st in states:
            hav = self._havoc(st, vars_mod, fields_mod, adjs_mod)
            for inv_st in self._split_cond(step.invariant, True, hav):
                if step.kind == "while" and step.cond is not None:
                    inductive.extend(self._split_cond(step.cond, True, inv_st))
                else:
                    inductive.append(inv_st)

        ctx = {"id": step.loop_id, "skips": [], "stops": []}
        body_end = self._exec_steps(step.body, inductive, return_bucket, loop_stack + (ctx,), fail_bucket)
        check_end = body_end + ctx["skips"]
        for c_sym, c_line in clauses:
            pres_res = self._check_cond_holds(
                c_sym, check_end, c_line,
                lambda st, m, ce, ans, ec, ev, cs=c_sym: self._describe_failure(st, m, cs, "This doesn't hold at the end of a round."),
                teach="promise_broken",
            )
            if entry_ok[id(c_line)]:
                self.results.append(pres_res)

        after = []
        for st in states:
            hav = self._havoc(st, vars_mod, fields_mod, adjs_mod)
            for inv_st in self._split_cond(step.invariant, True, hav):
                if step.kind == "while" and step.cond is not None:
                    after.extend(self._split_cond(step.cond, False, inv_st))
                else:
                    after.append(inv_st)
        after.extend(ctx["stops"])
        return after

    def _contains_obligation(self, steps):
        for st in steps:
            if isinstance(st, SPromise):
                return True
            if isinstance(st, SReturn) and self._expr_has_pre_workout(st.expr):
                return True
            if isinstance(st, SCall) and (st.proc.pre_line is not None or any(self._expr_has_pre_workout(a) for a in st.args)):
                return True
            if isinstance(st, SAssign) and (self._expr_has_pre_workout(st.expr) or (st.target_kind == "field" and self._expr_has_pre_workout(st.target))):
                return True
            if isinstance(st, (SNoop, SMutate, SOpaque)) and any(self._expr_has_pre_workout(e) for e in st.exprs):
                return True
            if isinstance(st, SCreate) and any(self._expr_has_pre_workout(e) for _, e in st.fields):
                return True
            if isinstance(st, SRemove) and self._expr_has_pre_workout(st.target):
                return True
            if isinstance(st, SSeq) and self._contains_obligation(st.steps):
                return True
            if isinstance(st, SIf):
                if any(self._expr_has_pre_workout(c) or self._contains_obligation(b) for c, b in st.branches) or self._contains_obligation(st.else_steps):
                    return True
            if isinstance(st, STry):
                if self._contains_obligation(st.body) or any(self._contains_obligation(h) for _, h in st.handlers) or self._contains_obligation(st.always_steps):
                    return True
            if isinstance(st, SLoop) and (st.inv_line is not None or self._expr_has_pre_workout(st.cond)
                                          or self._expr_has_pre_workout(st.count_expr) or self._contains_obligation(st.body)):
                return True
        return False

    def _materialize_for_post(self, state, post_sym, arg_map):
        if post_sym is None or isinstance(post_sym, SUnknown):
            return
        for kind, target, label, type_ in self._collect_cond_refs(post_sym):
            if kind == "var" and target in self.compiler.globals.names and target not in state.env:
                b = self.compiler.globals.names[target]
                try:
                    val = self._make_unknown_for_type(state, b.type, nice_label(b.name), source="var")
                    state.env[target] = val
                    if target not in state.written_env:
                        state.old_env.setdefault(target, val)
                except _CantTell:
                    pass
            elif kind == "field":
                tid = None
                if isinstance(target, SVar):
                    av = arg_map.get(target.slot) or state.env.get(target.slot)
                    if isinstance(av, tuple) and av[0] == "thing":
                        tid = av[1]
                elif isinstance(target, SConst) and isinstance(target.value, str):
                    tid = target.value
                if tid is not None and (tid, label) not in state.fields:
                    k = state.thing_kinds.get(tid)
                    K = self.compiler.kinds.get(k)
                    if K is not None and label in K.fields:
                        try:
                            val = self._make_unknown_for_type(state, K.fields[label], f"{self._thing_label(state, tid)}'s {label}", source="field")
                            state.fields[(tid, label)] = val
                            if (tid, label) not in state.written_fields:
                                state.old_fields.setdefault((tid, label), val)
                        except _CantTell:
                            pass

    def _exec_call(self, step, states):
        proc = step.proc
        out = []
        for st in states:
            arg_combos = [(st, ())]
            for a in step.args:
                nxt = []
                for cst, acc in arg_combos:
                    for nst, val in self._eval_expr_branches(a, cst):
                        nxt.append((nst, acc + (val,)))
                arg_combos = nxt
            for cst, arg_vals in arg_combos:
                arg_map = {param.name: aval for param, aval in zip(proc.params, arg_vals)}
                if proc.pre_line is not None:
                    self._check_call_precondition(proc.verb, proc.params, arg_vals, proc.pre_sym, proc.pre_line,
                                                  cst, step.line, pre_clauses=getattr(proc, "pre_clauses", ()))
                if proc.post_line is not None and proc.post_sym is not None:
                    self._materialize_for_post(cst, proc.post_sym, arg_map)
                nst = cst.copy()
                touched_kinds = set()
                touched_global = False
                if proc.changes_only is not None:
                    for target in proc.changes_only:
                        if target[0] == "var":
                            slot = target[1].slot
                            if slot in nst.env and slot not in nst.old_env and slot not in nst.written_env:
                                nst.old_env[slot] = nst.env[slot]
                            nst.written_env.add(slot)
                            touched_global = True
                            try:
                                nst.env[slot] = self._make_unknown_for_type(nst, target[1].type, nice_label(target[1].name), source="var")
                            except _CantTell as cant:
                                nst.env[slot] = ("unknown", cant.reason)
                        elif target[0] == "field":
                            _, kind, prop, owner = target
                            touched_kinds.add(kind)
                            tids = []
                            if owner is None:
                                tids = [tid for tid, k in nst.thing_kinds.items()
                                        if self._is_subkind(k, kind) or (tid not in nst.exact_things and self._is_subkind(kind, k))]
                            elif isinstance(owner, tuple) and owner[0] == "role":
                                av = arg_map.get(owner[1])
                                if isinstance(av, tuple) and av[0] == "thing":
                                    tids = [av[1]]
                            elif isinstance(owner, tuple) and owner[0] == "thing":
                                tids = [owner[1]]
                            for tid in tids:
                                key = (tid, prop)
                                if key in nst.fields and key not in nst.old_fields and key not in nst.written_fields:
                                    nst.old_fields[key] = nst.fields[key]
                                nst.written_fields.add(key)
                                K = self.compiler.kinds.get(nst.thing_kinds.get(tid, kind))
                                ftype = K.fields.get(prop, "number") if K else "number"
                                try:
                                    nst.fields[key] = self._make_unknown_for_type(nst, ftype, f"{self._thing_label(nst, tid)}'s {prop}", source="field")
                                except _CantTell as cant:
                                    nst.fields[key] = ("unknown", cant.reason)
                                self._invalidate_unaliased_field(nst, tid, nst.thing_kinds.get(tid, kind), prop)
                                self._evict_thing_judges(nst, tid)
                        elif target[0] == "file":
                            touched_global = True
                elif proc.effects is not None:
                    whole = self.compiler.with_reactions(proc.effects)
                    vars_mod = {k[1].slot for k, _, _ in whole.changes if k[0] == "var"}
                    fields_mod = {k[2] for k, _, _ in whole.changes if k[0] == "field"}
                    adjs_mod = {self._resolve_adj_name(k[1], k[2]) for k, _, _ in whole.changes if k[0] == "mark"}
                    for k, _, _ in whole.changes:
                        if k[0] in ("field", "mark"):
                            touched_kinds.add(k[1])
                        elif k[0] in ("var", "things", "file", "library"):
                            touched_global = True
                    has_library = any(k[0] == "library" for k, _, _ in whole.changes)
                    things_kinds = [k[1] for k, _, _ in whole.changes if k[0] == "things"]
                    if has_library:
                        vars_mod = set(vars_mod) | set(nst.env)
                        fields_mod = set(fields_mod) | {"*"}
                        adjs_mod = set(adjs_mod) | {"*"}
                    nst = self._havoc(nst, vars_mod, fields_mod, adjs_mod,
                                      unknown_reason=f'"{proc.verb}" uses a library' if has_library else None)
                    for tk in things_kinds:
                        self._mark_unknown_effect(nst, ("things", tk), f'"{proc.verb}" creates or removes things')
                if touched_kinds or touched_global:
                    for tk in touched_kinds:
                        self._after_mutation_reactions(nst, kind_key=tk, is_global=touched_global)
                    if not touched_kinds and touched_global:
                        self._after_mutation_reactions(nst, is_global=True)
                elif self.in_top_level and self.has_settled_or_keeps and proc.changes_only is None:
                    self._after_mutation_reactions(nst, is_global=False)
                ret_val = None
                if getattr(proc, "return_type", None) is not None:
                    try:
                        ret_val = self._make_unknown_for_type(
                            nst, proc.return_type,
                            nice_label(step.ret_name) if step.ret_name else f'the result of "{proc.verb}"',
                            source="call",
                        )
                    except _CantTell as cant:
                        ret_val = ("unknown", cant.reason)
                if proc.post_line is not None and proc.post_sym is not None and not isinstance(proc.post_sym, SUnknown):
                    sub = nst.copy()
                    saved_env = dict(sub.env)
                    sub.old_env = dict(cst.env)
                    sub.old_fields = dict(cst.fields)
                    for param, aval in zip(proc.params, arg_vals):
                        sub.env[param.name] = aval
                    post_states = self._split_cond(proc.post_sym, True, sub, answer_val=ret_val)
                    for ps in post_states:
                        for param in proc.params:
                            if param.name in saved_env:
                                ps.env[param.name] = saved_env[param.name]
                            else:
                                ps.env.pop(param.name, None)
                        merged_old_env = dict(nst.old_env)
                        merged_old_env.update(cst.old_env)
                        merged_old_fields = dict(nst.old_fields)
                        merged_old_fields.update(cst.old_fields)
                        ps.old_env = merged_old_env
                        ps.old_fields = merged_old_fields
                        out.extend(self._bind_call_result(ps, step, ret_val))
                else:
                    out.extend(self._bind_call_result(nst, step, ret_val))
        return out

    def _bind_call_result(self, st, step, ret_val):
        if ret_val is None:
            return [st]
        if step.ret_slot is not None:
            st.env[step.ret_slot] = ret_val
            if step.ret_name and step.ret_type:
                st.note_var(step.ret_slot, nice_label(step.ret_name), step.ret_type)
            if step.ret_slot in self.compiler.globals.names:
                self._after_mutation_reactions(st, is_global=True)
            return [st]
        if step.ret_target is None:
            return [st]
        rt_kind = step.ret_target[0]
        if rt_kind == "var":
            slot = step.ret_target[1]
            if slot not in st.old_env and slot not in st.written_env:
                if slot in st.env:
                    st.old_env[slot] = st.env[slot]
                elif step.ret_type:
                    try:
                        st.old_env[slot] = self._make_unknown_for_type(st, step.ret_type, nice_label(step.ret_name or slot), source="var")
                    except _CantTell:
                        pass
            st.written_env.add(slot)
            st.env[slot] = ret_val
            if step.ret_name and step.ret_type:
                st.note_var(slot, nice_label(step.ret_name), step.ret_type)
            if slot in self.compiler.globals.names:
                self._after_mutation_reactions(st, is_global=True)
            return [st]
        if rt_kind == "field":
            _, owner_sym, fname, kind_name, val_type = step.ret_target
            try:
                tpairs = self._eval_expr_branches(owner_sym, st)
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(kind_name, fname)
                for otid, ok in list(st.thing_kinds.items()):
                    if kind_name is None or self._is_subkind(ok, kind_name) or self._is_subkind(kind_name, ok):
                        fkey = (otid, fname)
                        if fkey in st.fields and fkey not in st.old_fields and fkey not in st.written_fields:
                            st.old_fields[fkey] = st.fields[fkey]
                        st.written_fields.add(fkey)
                        st.fields[fkey] = ("unknown", cant.reason)
                        self._evict_thing_judges(st, otid)
                self._after_mutation_reactions(st, kind_key=kind_name, is_global=True)
                return [st]
            res = []
            expr_text = f'the result of "{step.proc.verb}"'
            for tst, tval in tpairs:
                if isinstance(tval, tuple) and tval[0] == "thing":
                    tid = tval[1]
                    kind_key = tst.thing_kinds.get(tid) or kind_name
                    if self.check_rules and kind_key is not None:
                        K = self.compiler.kinds.get(kind_key)
                        for rule in self._kind_rules(kind_key):
                            rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
                            if fname in rprops and len(rprops) > 1 and K is not None:
                                for rp in rprops:
                                    if (tid, rp) not in tst.fields and rp in K.fields:
                                        try:
                                            tst.fields[(tid, rp)] = self._make_unknown_for_type(
                                                tst, K.fields[rp], f"{self._thing_label(tst, tid)}'s {rp}", source="field"
                                            )
                                            tst.old_fields.setdefault((tid, rp), tst.fields[(tid, rp)])
                                        except _CantTell:
                                            pass
                                self._assume_rules_for_thing(tst, tid, only_prop=fname)
                    fkey = (tid, fname)
                    if fkey not in tst.old_fields and fkey not in tst.written_fields:
                        if fkey in tst.fields:
                            tst.old_fields[fkey] = tst.fields[fkey]
                        elif val_type:
                            try:
                                tst.old_fields[fkey] = self._make_unknown_for_type(
                                    tst, val_type, f"{self._thing_label(tst, tid)}'s {fname}", source="field"
                                )
                            except _CantTell:
                                pass
                    tst.written_fields.add(fkey)
                    tst.fields[fkey] = ret_val
                    self._invalidate_unaliased_field(tst, tid, kind_key, fname)
                    self._evict_thing_judges(tst, tid)
                    if self.check_rules:
                        if isinstance(ret_val, tuple) and ret_val[0] == "unknown":
                            self._mark_rules_unknown_for_prop(kind_key, fname)
                        else:
                            self._check_mutation_rules(tst, tid, fname, step.line, expr_text)
                    self._after_mutation_reactions(tst, kind_key=kind_key)
                res.append(tst)
            return res
        if rt_kind in ("entry", "item"):
            root = step.ret_target[1]
            reason = f'updating a collection with the result of "{step.proc.verb}"'
            if root is not None and root[0] == "var":
                slot = root[1]
                st.written_env.add(slot)
                st.env[slot] = ("unknown", reason)
                if slot in self.compiler.globals.names:
                    self._after_mutation_reactions(st, is_global=True)
            elif root is not None and root[0] == "field":
                _, owner_sym, fname, kind_name = root
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(kind_name, fname)
                for otid, ok in list(st.thing_kinds.items()):
                    if kind_name is None or self._is_subkind(ok, kind_name) or self._is_subkind(kind_name, ok):
                        fkey = (otid, fname)
                        st.written_fields.add(fkey)
                        st.fields[fkey] = ("unknown", reason)
                        self._evict_thing_judges(st, otid)
                self._after_mutation_reactions(st, kind_key=kind_name, is_global=True)
            return [st]
        return [st]

    def _mark_rules_unknown_for_prop(self, kind_key, prop):
        for k, K in self.compiler.kinds.items():
            if kind_key is not None and not (self._is_subkind(kind_key, k) or self._is_subkind(k, kind_key)):
                continue
            for rule in K.rules:
                rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
                if prop in rprops or prop == "*":
                    self.rule_checked[rule.text] = False

    def _rule_guard_hint(self, rule, tid, prop, expr_text, state):
        base_hint = "It is checked while running, and a Try can catch it."
        if self.active_proc is None or not expr_text:
            return base_hint
        label = f"{self._thing_label(state, tid)}'s {prop}"
        if ("is never less than $0" in rule.text or "is never less than 0" in rule.text) and " - " in expr_text:
            parts = expr_text.split(" - ", 1)
            if len(parts) == 2:
                return f'{base_hint} To make sure it never happens, add to "works only when": {parts[0].strip()} is at least {parts[1].strip()}.'
        if ("is never less than $0" in rule.text or "is never less than 0" in rule.text) and "-" in expr_text:
            parts = expr_text.split("-", 1)
            if len(parts) == 2:
                return f'{base_hint} To make sure it never happens, add to "works only when": {parts[0].strip()} is at least {parts[1].strip()}.'
        return f'{base_hint} To make sure it never happens, guard {label} in "works only when" or an "If" sentence.'

    def _check_mutation_rules(self, state, tid, prop, line, expr_text=""):
        kind_key = state.thing_kinds.get(tid)
        if kind_key is None:
            return
        for rule in self._kind_rules(kind_key):
            rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
            if prop not in rprops:
                continue
            if getattr(rule, "sym", None) is None:
                self.rule_checked[rule.text] = False
                continue
            self.rule_checked.setdefault(rule.text, True)
            owner_slot = getattr(rule, "owner_kind", None) or kind_key
            sub = state.copy()
            sub.env[owner_slot] = ("thing", tid)
            K = self.compiler.kinds.get(kind_key)
            ftype = K.fields.get(prop, "number") if K else "number"
            mut_val = sub.fields.get((tid, prop))
            flabel = f"{self._thing_label(sub, tid)}'s {prop}"
            rule_clean = rule.text.rstrip(".")
            hint = self._rule_guard_hint(rule, tid, prop, expr_text, sub)

            def extra_c(st, m, mv=mut_val, fl=flabel, ft=ftype):
                shown = self._eval_concrete_val(mv, m, ft)
                return ((fl, shown),) if shown is not None else ()

            def extra_v(st, mv=mut_val):
                return self._collect_expr_vids(mv)

            res = self._check_cond_holds(
                rule.sym, [sub], line,
                lambda st, m, ce, ans, ec, ev, rc=rule_clean: self._describe_failure(
                    st, m, rule.sym, f'This can break "{rc}".',
                    extra_conseq=ec, extra_vids=ev, filter_inputs=True,
                ),
                hint=hint,
                teach="promise_rule",
                extra_conseq_fn=extra_c,
                extra_vids_fn=extra_v,
                filter_inputs=True,
            )
            if res.status == "fails":
                self.rule_broken[rule.text] = True
                res.rule_text = rule.text
                self.results.append(res)
            elif res.status == "unknown":
                self.rule_checked[rule.text] = False

    def verify_procedure(self, proc):
        has_obligation = (proc.pre_line is not None or proc.post_line is not None
                          or self._contains_obligation(proc.sym_body) or self.check_rules)
        if not has_obligation:
            return
        self.active_proc = proc
        self.in_top_level = False
        try:
            pre_clauses = getattr(proc, "pre_clauses", ())
            base_states = self._init_role_states(proc.params, proc.pre_sym, proc.pre_line, pre_clauses=pre_clauses)
            if proc.pre_line is not None:
                sat_base = [st for st in base_states if st.check_sat()[0]]
                if not sat_base:
                    self.results.append(ProofResult(
                        "fails", proc.pre_line,
                        f'The "works only when" condition of "{proc.verb}" can never hold, so nothing inside can ever run.',
                        hint="Check for two conditions that contradict each other.",
                        teach="promise_broken",
                    ))
                    return
                base_states = sat_base
            for st in base_states:
                st.old_env = dict(st.env)
                st.old_fields = dict(st.fields)
                st.written_env = set()
                st.written_fields = set()
            returns = []
            try:
                end_states = self._exec_steps(proc.sym_body, base_states, return_bucket=returns)
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(None, "*")
                err_line = proc.post_line or cant.line or proc.line
                if proc.post_line is not None or self._contains_obligation(proc.sym_body):
                    self.results.append(ProofResult(
                        "unknown", err_line,
                        f"I can't tell whether every promise in \"{proc.verb}\" holds: {cant.reason}.",
                        hint='Add a condition to "works only when" or an "Each time round" promise to help.',
                        teach="promise_unknown",
                    ))
                return
            all_exits = end_states + [st for st, _ in returns]
            if proc.post_line is not None:
                clauses = getattr(proc, "post_clauses", ()) or ((proc.post_sym, proc.post_line),)
                if getattr(proc, "return_type", None) is not None:
                    for c_sym, c_line in clauses:
                        failed_res = None
                        for st, ans in returns:
                            res = self._check_cond_holds(
                                c_sym, [st], c_line,
                                lambda s, m, ce, a, ec, ev, cs=c_sym: self._describe_failure(
                                    s, m, cs, "This doesn't hold by the end in every case.", answer_val=a, by_end=True
                                ),
                                answer_fn=lambda _s, a=ans: a,
                                teach="promise_broken",
                            )
                            if res.status != "holds":
                                failed_res = res
                                break
                        self.results.append(failed_res if failed_res is not None else ProofResult("holds", c_line, "holds"))
                else:
                    for c_sym, c_line in clauses:
                        res = self._check_cond_holds(
                            c_sym, all_exits, c_line,
                            lambda st, m, ce, ans, ec, ev, cs=c_sym: self._describe_failure(st, m, cs, "This doesn't hold by the end in every case.", by_end=True),
                            teach="promise_broken",
                        )
                        self.results.append(res)
        finally:
            self.active_proc = None

    def verify_workout(self, workout):
        has_obligation = (workout.pre_line is not None or workout.post_line is not None
                          or self._contains_obligation(workout.sym_body))
        if not has_obligation:
            return
        self.active_proc = workout
        self.in_top_level = False
        try:
            pre_clauses = getattr(workout, "pre_clauses", ())
            base_states = self._init_role_states(workout.params, workout.pre_sym, workout.pre_line, pre_clauses=pre_clauses)
            if workout.pre_line is not None:
                sat_base = [st for st in base_states if st.check_sat()[0]]
                if not sat_base:
                    self.results.append(ProofResult(
                        "fails", workout.pre_line,
                        f'The "works only when" condition of "the {workout.name}" can never hold, so it can never be worked out.',
                        hint="Check for two conditions that contradict each other.",
                        teach="promise_broken",
                    ))
                    return
                base_states = sat_base
            returns = []
            try:
                self._exec_steps(workout.sym_body, base_states, return_bucket=returns)
            except _CantTell as cant:
                err_line = workout.post_line or cant.line or workout.line
                if workout.post_line is not None or self._contains_obligation(workout.sym_body):
                    self.results.append(ProofResult(
                        "unknown", err_line,
                        f'I can\'t tell whether every promise in "the {workout.name}" holds: {cant.reason}.',
                        hint='Add a condition to "works only when" or an "Each time round" promise to help.',
                        teach="promise_unknown",
                    ))
                return
            if workout.post_line is not None:
                clauses = getattr(workout, "post_clauses", ()) or ((workout.post_sym, workout.post_line),)
                for c_sym, c_line in clauses:
                    failed_res = None
                    for st, ans in returns:
                        res = self._check_cond_holds(
                            c_sym, [st], c_line,
                            lambda s, m, ce, a, ec, ev, cs=c_sym: self._describe_failure(s, m, cs, "This doesn't hold by the end in every case.", answer_val=a, by_end=True),
                            answer_fn=lambda _s, a=ans: a,
                            teach="promise_broken",
                        )
                        if res.status != "holds":
                            failed_res = res
                            break
                    self.results.append(failed_res if failed_res is not None else ProofResult("holds", c_line, "holds"))
        finally:
            self.active_proc = None

    def _preload_world(self, st):
        for slot, expr_sym in getattr(self.compiler, "fixed_syms", {}).items():
            try:
                st.env[slot] = self._eval_one_val(expr_sym, st)
            except _CantTell:
                pass
        for _, entry in self.compiler.names.every():
            slot = entry.slot
            st.thing_kinds[slot] = entry[1]
            st.thing_labels[slot] = entry[0]
            st.exact_things.add(slot)
            st.fields[(slot, "name")] = ("lit", entry[0])

    def _init_role_states(self, params, pre_sym, pre_line, pre_clauses=()):
        st = PathState()
        self._preload_world(st)
        st.role_names = [p.name for p in params]
        thing_params = []
        for param in params:
            st.var_types[param.name] = param.type
            if param.type in self.compiler.kinds:
                thing_params.append(param)
            else:
                try:
                    st.env[param.name] = self._make_unknown_for_type(st, param.type, nice_label(param.name), source="role")
                except _CantTell as cant:
                    st.env[param.name] = ("unknown", cant.reason)
        states = [st]
        for param in thing_params:
            nxt = []
            for cur in states:
                existing = [tid for tid, k in cur.thing_kinds.items()
                            if self._is_subkind(k, param.type) or (tid not in cur.exact_things and self._is_subkind(param.type, k))]
                for tid in existing:
                    alias = cur.copy()
                    if not self._is_subkind(cur.thing_kinds[tid], param.type):
                        alias.thing_kinds[tid] = param.type
                    alias.env[param.name] = ("thing", tid)
                    nxt.append(alias)
                fresh = cur.copy()
                tid = f"role:{param.name}"
                while tid in fresh.thing_kinds:
                    tid += "'"
                fresh.thing_kinds[tid] = param.type
                fresh.thing_labels[tid] = nice_label(param.name)
                fresh.env[param.name] = ("thing", tid)
                nxt.append(fresh)
            states = nxt
            if len(states) > MAX_PATHS:
                break
        clauses = pre_clauses if pre_clauses else (((pre_sym, pre_line),) if pre_line is not None else ())
        for c_sym, _ in clauses:
            if c_sym is None or isinstance(c_sym, SUnknown):
                continue
            filtered = []
            for cur in states:
                try:
                    filtered.extend(self._split_cond(c_sym, True, cur))
                except _CantTell:
                    filtered.append(cur)
            states = filtered
        return states

    def _verify_reactions_and_keeps(self):
        for shared_kind, sym_body, line in getattr(self.compiler, "reactions_sym", ()):
            if not self._contains_obligation(sym_body) and not self.check_rules:
                continue
            self.active_proc = None
            self.in_top_level = False
            st = PathState()
            self._preload_world(st)
            if shared_kind is not None:
                K = self.compiler.kinds.get(shared_kind)
                tid = f"role:{K.word if K else shared_kind}"
                st.thing_kinds[tid] = shared_kind
                st.thing_labels[tid] = nice_label(K.word if K else shared_kind)
                st.env[shared_kind] = ("thing", tid)
                st.role_names = [shared_kind]
            try:
                self._exec_steps(sym_body, [st])
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(None, "*")
                if self._contains_obligation(sym_body):
                    self.results.append(ProofResult(
                        "unknown", cant.line or line,
                        f"I can't tell whether every promise in this reaction holds: {cant.reason}.",
                        teach="promise_unknown",
                    ))
        for sym_body, line in getattr(self.compiler, "settled_sym", ()):
            if not self._contains_obligation(sym_body) and not self.check_rules:
                continue
            self.active_proc = None
            self.in_top_level = False
            st = PathState()
            self._preload_world(st)
            try:
                self._exec_steps(sym_body, [st])
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(None, "*")
                if self._contains_obligation(sym_body):
                    self.results.append(ProofResult(
                        "unknown", cant.line or line,
                        f"I can't tell whether every promise when everything has settled holds: {cant.reason}.",
                        teach="promise_unknown",
                    ))
        if self.check_rules:
            for kind_name, fname, thing_slot, expr_sym, ftype, expr_text, line in getattr(self.compiler, "keepers_sym", ()):
                self.active_proc = None
                self.in_top_level = False
                st = PathState()
                self._preload_world(st)
                if thing_slot is not None:
                    target_sym = SConst(thing_slot, kind_name)
                else:
                    K = self.compiler.kinds.get(kind_name)
                    tid = f"role:{K.word if K else kind_name}"
                    st.thing_kinds[tid] = kind_name
                    st.thing_labels[tid] = nice_label(K.word if K else kind_name)
                    st.env[kind_name] = ("thing", tid)
                    st.role_names = [kind_name]
                    target_sym = SVar(kind_name, K.word if K else kind_name, kind_name)
                assign_step = SAssign("field", target_sym, fname, expr_sym, line,
                                      thing_kind=kind_name, val_type=ftype, expr_text=expr_text)
                try:
                    self._exec_steps((assign_step,), [st])
                except _CantTell:
                    self._mark_rules_unknown_for_prop(kind_name, fname)

    def verify_program(self, top_steps):
        self.in_top_level = True
        self.active_proc = None
        st = PathState()
        self._preload_world(st)
        try:
            self._exec_steps(top_steps, [st])
        except _CantTell as cant:
            if self.check_rules:
                self._mark_rules_unknown_for_prop(None, "*")
            if self._contains_obligation(top_steps):
                self.results.append(ProofResult(
                    "unknown", cant.line,
                    f"I can't tell whether every promise holds: {cant.reason}.",
                    teach="promise_unknown",
                    is_top_level=True,
                ))
        self.in_top_level = False
        seen_procs = set()
        for _, proc in self.compiler.procs.every():
            for shape in proc.shapes:
                if id(shape) not in seen_procs and shape.unit is not None and not shape.line.library:
                    seen_procs.add(id(shape))
                    self.verify_procedure(shape)
        for _, w in self.compiler.workouts.every():
            if w.unit is not None and not w.line.library:
                self.verify_workout(w)
        self._verify_reactions_and_keeps()
        return self.results
