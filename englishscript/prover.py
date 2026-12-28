from __future__ import annotations

import math
from datetime import date
from dataclasses import dataclass, field, replace, fields as dataclass_fields, is_dataclass
from fractions import Fraction

from .runtime import active_currencies, read_reply, rounded, using_currencies
from .solver import InfVal, ZERO_INF, LinTerm, SimplexSolver
from .lexer import EnglishError
from ._semantic_proof import SSemanticFilter, constrain_semantic_length
from ._real_proof import SRealCall, SRealRound, is_approximate, combine as combine_real, eval_call as eval_real_call, eval_round as eval_real_round
from ._quantified import MAX_FINITE_QUANTIFIER_ITEMS, SQuantifiedPair, split_double_universal, use_pair_rules
from ._positions import POSITION_NODES, SIsPermutation, SItemAt, SPositions, eval_item, split_permutation, split_positions
from ._temporal import (
    STemporalCheck, STemporalOnce, check_lifecycle_eventually, check_once_never,
)
from ._patch_proof import (
    SSnapshotCapture, SSnapshotRead, SPatchValue, SSnapshotRestore, SPatchApply, SPatchWorldSame,
    begin_patch_apply, finish_patch_inverse,
)
from ._undo_syntax import SUndoStep
from ._reaction_reach import ReactionReach
from ._refined_values import limit_fresh
from ._satisfiable import KnownParts, can_hold, settle_equalities
from ._proof_profile import current_profile
from ._witness import Witness
from . import _shown
from . import _products


MAX_PATHS = 1024
MAX_UNKNOWNS = 10_000
_MISSING = object()


def _without_promise(line):
    """Says that a loop has no "Each time round", naming the sentence its author wrote."""
    written = getattr(line, "written", None)
    if written:
        return (f'"{written}" on line {line.number} is a loop with no "Each time round" promise '
                '(write it with "For each" to give it one)')
    return f'the loop on line {line.number} has no "Each time round" promise'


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


def pick_nice_whole_value(lo, lo_strict, hi, hi_strict, current):
    int_lo = None
    if lo is not None:
        int_lo = math.floor(lo) + 1 if lo_strict else math.ceil(lo)
    int_hi = None
    if hi is not None:
        int_hi = math.ceil(hi) - 1 if hi_strict else math.floor(hi)
    if int_lo is not None and int_hi is not None and int_lo > int_hi:
        return current
    for cand in (0, 1, -1, 10, 100):
        if (int_lo is None or cand >= int_lo) and (int_hi is None or cand <= int_hi):
            return Fraction(cand)
    if int_lo is not None:
        return Fraction(int_lo)
    if int_hi is not None:
        return Fraction(int_hi)
    return Fraction(int(current)) if current.denominator == 1 else Fraction(math.floor(current))


def _tighten_lin_for_wholes(term, op, rhs, whole_vids):
    diff = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
    if not diff.coeffs or not all(v in whole_vids for v in diff.coeffs):
        return term, op, rhs
    den_lcm = 1
    for c in diff.coeffs.values():
        den_lcm = math.lcm(den_lcm, c.denominator)
    int_coeffs = {v: int(c * den_lcm) for v, c in diff.coeffs.items()}
    coeff_gcd = 0
    for ic in int_coeffs.values():
        coeff_gcd = math.gcd(coeff_gcd, abs(ic))
    if coeff_gcd == 0:
        return term, op, rhs
    scale = Fraction(den_lcm, coeff_gcd)
    scaled = diff.scale(scale)
    lin_part = LinTerm(Fraction(0), scaled.coeffs)
    rhs_val = -scaled.const
    if op == "==":
        if rhs_val.denominator != 1:
            return None
        return lin_part, "==", rhs_val
    if op == "<=":
        return lin_part, "<=", Fraction(math.floor(rhs_val))
    if op == "<":
        return lin_part, "<=", Fraction(math.ceil(rhs_val) - 1)
    if op == ">=":
        return lin_part, ">=", Fraction(math.ceil(rhs_val))
    if op == ">":
        return lin_part, ">=", Fraction(math.floor(rhs_val) + 1)
    return term, op, rhs


@dataclass(frozen=True)
class CollInfo:
    kind: str
    type_: str
    len_term: object
    known_in: tuple = ()
    known_out: tuple = ()
    entries: tuple = ()
    exact_members: bool = False
    exact_entries: bool = False
    item_facts: tuple = ()
    permutation_group: tuple = ()
    order: tuple = ()


@dataclass(frozen=True)
class ItemFact:
    slot: object
    cond: object
    bindings: tuple = ()
    reads_fields: bool = False
    reads_world: bool = False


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


METHOD_ORIGINS = frozenset((None, "exact_read", "model_inferred", "user_confirmed", "rule_derived"))


class Variables(dict):
    """The values of the variables, and how each may have been obtained. A new value forgets the old origin."""

    def __init__(self, values=()):
        super().__init__(values)
        self.origins = dict(getattr(values, "origins", ()))

    def __setitem__(self, slot, value):
        super().__setitem__(slot, value)
        self.origins.pop(slot, None)

    def update(self, values):
        for slot, value in values.items():
            self[slot] = value


class PathState:
    trail = None
    forgot = False
    called = None
    stopped = False
    products = {}
    bounded = frozenset()

    @property
    def approx_used(self):
        return self.inexact or bool(self.products)

    @approx_used.setter
    def approx_used(self, value):
        self.inexact = bool(value)

    def __init__(self, metas=None, lin=None, eqs=None, neqs=None, domains=None,
                 env=None, fields=None, adjs=None, old_env=None, old_fields=None,
                 written_env=None, written_fields=None, known_judges=None,
                 thing_kinds=None, thing_labels=None, exact_things=None,
                 not_kinds=None, recent_vars=None, role_names=None, next_thing=0,
                 var_types=None, colls=None, str_lens=None, word_counts=None, whole_vids=None,
                 not_whole_terms=None, deferred=None, approx_used=False,
                 structural_parents=None, absent_unique=None, open_world=False,
                 recognition_thresholds=None, grounded_evidence=None, nonnull_vids=None, patch_facts=None,
                 quantifier_witnesses=None, perspective_beliefs=None,
                 perspective_complete=False, text_facts=None, list_origins=None, list_items=None,
                 position_rules=(), pair_rules=(), open_world_kinds=None, known_parts=None):
        self.known_parts = known_parts or KnownParts()
        self.metas = list(metas) if metas is not None else []
        self.lin = list(lin) if lin is not None else []
        self.eqs = list(eqs) if eqs is not None else []
        self.neqs = list(neqs) if neqs is not None else []
        self.domains = {k: set(v) for k, v in (domains or {}).items()}
        self.env = Variables(env) if env is not None else Variables()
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
        self.colls = dict(colls) if colls is not None else {}
        self.text_facts = dict(text_facts or {})
        self.list_origins = dict(list_origins or {})
        self.list_items = dict(list_items or {})
        self.position_rules = position_rules
        self.pair_rules = pair_rules
        self.str_lens = dict(str_lens) if str_lens is not None else {}
        self.word_counts = dict(word_counts) if word_counts is not None else {}
        self.whole_vids = set(whole_vids) if whole_vids is not None else set()
        self.not_whole_terms = list(not_whole_terms) if not_whole_terms is not None else []
        self.deferred = list(deferred) if deferred is not None else []
        self.approx_used = bool(approx_used)
        self.structural_parents = dict(structural_parents) if structural_parents is not None else {}
        self.absent_unique = list(absent_unique) if absent_unique is not None else []
        self.open_world = bool(open_world)
        self.open_world_kinds = set(open_world_kinds) if open_world_kinds is not None else set()
        self.recognition_thresholds = dict(recognition_thresholds or {})
        self.grounded_evidence = dict(grounded_evidence or {})
        self.nonnull_vids = set(nonnull_vids or ())
        self.quantifier_witnesses = dict(quantifier_witnesses or {})
        self.perspective_beliefs = dict(perspective_beliefs or {})
        self.perspective_complete = bool(perspective_complete)
        pf = patch_facts or {}
        self.patch_facts = {
            "snapshots": dict(pf.get("snapshots", {})),
            "snapshot_states": dict(pf.get("snapshot_states", {})),
            "current": dict(pf.get("current", {})),
            "patches": dict(pf.get("patches", {})),
            "pending": dict(pf.get("pending", {})),
            "roundtrips": dict(pf.get("roundtrips", {})),
        }

    def copy(self):
        copied = PathState(
            self.metas, self.lin, self.eqs, self.neqs, self.domains,
            self.env, self.fields, self.adjs, self.old_env, self.old_fields,
            self.written_env, self.written_fields, self.known_judges,
            self.thing_kinds, self.thing_labels, self.exact_things,
            self.not_kinds, self.recent_vars, self.role_names, self.next_thing,
            self.var_types, self.colls, self.str_lens, self.word_counts, self.whole_vids,
            self.not_whole_terms, self.deferred, self.inexact,
            self.structural_parents, self.absent_unique, self.open_world,
            self.recognition_thresholds,
            self.grounded_evidence,
            self.nonnull_vids,
            patch_facts=self.patch_facts,
            quantifier_witnesses=self.quantifier_witnesses,
            perspective_beliefs=self.perspective_beliefs,
            perspective_complete=self.perspective_complete,
            text_facts=self.text_facts,
            list_origins=self.list_origins,
            list_items=self.list_items,
            position_rules=self.position_rules,
            pair_rules=self.pair_rules,
            known_parts=self.known_parts,
            open_world_kinds=self.open_world_kinds,
        )
        copied.trail, copied.forgot, copied.stopped = self.trail, self.forgot, self.stopped
        copied.called = self.called
        copied.products, copied.bounded = self.products, self.bounded
        return copied

    def _copy_from(self, other):
        self.trail, self.forgot, self.stopped = other.trail, other.forgot, other.stopped
        self.called = other.called
        self.metas = other.metas
        self.lin = other.lin
        self.eqs = other.eqs
        self.neqs = other.neqs
        self.domains = other.domains
        self.env = other.env
        self.fields = other.fields
        self.adjs = other.adjs
        self.old_env = other.old_env
        self.old_fields = other.old_fields
        self.written_env = other.written_env
        self.written_fields = other.written_fields
        self.known_judges = other.known_judges
        self.thing_kinds = other.thing_kinds
        self.thing_labels = other.thing_labels
        self.exact_things = other.exact_things
        self.not_kinds = other.not_kinds
        self.recent_vars = other.recent_vars
        self.role_names = other.role_names
        self.next_thing = other.next_thing
        self.var_types = other.var_types
        self.colls = other.colls
        self.text_facts = other.text_facts
        self.list_origins = other.list_origins
        self.list_items = other.list_items
        self.position_rules = other.position_rules
        self.pair_rules = other.pair_rules
        self.str_lens = other.str_lens
        self.word_counts = other.word_counts
        self.whole_vids = other.whole_vids
        self.not_whole_terms = other.not_whole_terms
        self.deferred = other.deferred
        self.inexact, self.products, self.bounded = other.inexact, other.products, other.bounded
        self.structural_parents = other.structural_parents
        self.absent_unique = other.absent_unique
        self.open_world = other.open_world
        self.open_world_kinds = other.open_world_kinds
        self.recognition_thresholds = other.recognition_thresholds
        self.grounded_evidence = other.grounded_evidence
        self.nonnull_vids = other.nonnull_vids
        self.quantifier_witnesses = other.quantifier_witnesses
        self.perspective_beliefs = other.perspective_beliefs
        self.perspective_complete = other.perspective_complete
        self.patch_facts = {key: dict(value) for key, value in other.patch_facts.items()}

    def fresh_var(self, kind, type_, label, domain=(), source="", question="", subject="",
                  choices=(), scale=False, is_likelihood=False, whole=False):
        if len(self.metas) >= MAX_UNKNOWNS:
            raise _CantTell(f"there are more than {MAX_UNKNOWNS} unknown values to track at once")
        vid = len(self.metas)
        self.metas.append(SymMeta(vid, kind, type_, label, tuple(domain), source, question, subject,
                                  tuple(choices), scale, is_likelihood))
        if domain:
            self.domains[("sym", vid)] = set(domain)
        if whole:
            self.whole_vids.add(vid)
        return vid

    def add_lin(self, term, op, rhs=Fraction(0)):
        self.lin.append((term, op, rhs))

    def add_eq(self, a, b):
        self.eqs.append((a, b))
        if isinstance(a, tuple) and isinstance(b, tuple):
            if a[0] == "sym" and a[1] in self.str_lens and b[0] == "lit" and isinstance(b[1], str):
                self.add_lin(self.str_lens[a[1]], "==", Fraction(len(b[1])))
            elif b[0] == "sym" and b[1] in self.str_lens and a[0] == "lit" and isinstance(a[1], str):
                self.add_lin(self.str_lens[b[1]], "==", Fraction(len(a[1])))
            elif a[0] == "sym" and b[0] == "sym" and a[1] in self.str_lens and b[1] in self.str_lens:
                self.add_lin(self.str_lens[a[1]], "==", self.str_lens[b[1]])

    def add_neq(self, a, b):
        self.neqs.append((a, b))

    def note_var(self, slot, label, type_):
        self.recent_vars = [entry for entry in self.recent_vars if entry[0] != slot]
        self.recent_vars.append((slot, label, type_))
        if len(self.recent_vars) > 8:
            self.recent_vars = self.recent_vars[-8:]

    def all_whole_vids(self):
        wholes = set(self.whole_vids)
        changed = True
        while changed:
            changed = False
            for term, op, rhs in self.lin:
                if op != "==":
                    continue
                diff = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
                if diff.const.denominator != 1:
                    continue
                non_whole = [v for v in diff.coeffs if v not in wholes]
                if len(non_whole) == 1:
                    v = non_whole[0]
                    if abs(diff.coeffs[v]) == 1 and all(c.denominator == 1 for k, c in diff.coeffs.items() if k != v):
                        wholes.add(v)
                        changed = True
        return wholes

    def _solve_rat_constraints(self, extra_lin=(), wholes=None):
        if wholes is None:
            wholes = self.all_whole_vids()
        solver = SimplexSolver()
        rat_ids = {}
        for meta in self.metas:
            if meta.kind == "rat":
                rat_ids[meta.vid] = solver.new_var()
        for term, op, rhs in list(self.lin) + list(extra_lin):
            tight = _tighten_lin_for_wholes(term, op, rhs, wholes)
            if tight is None:
                return False, None
            t_term, t_op, t_rhs = tight
            remapped = LinTerm(t_term.const, {rat_ids[k]: v for k, v in t_term.coeffs.items()})
            if isinstance(t_rhs, LinTerm):
                remapped_rhs = LinTerm(t_rhs.const, {rat_ids[k]: v for k, v in t_rhs.coeffs.items()})
            else:
                remapped_rhs = t_rhs
            solver.add_constraint(remapped, t_op, remapped_rhs)
        res = solver.check()
        if res is False:
            return False, None
        if res is None:
            raise _CantTell("the arithmetic took too many steps to decide")
        raw = solver.model(len(rat_ids))
        rat_model = {orig: raw[mapped] for orig, mapped in rat_ids.items()}
        return True, rat_model

    def _find_whole_model(self, wholes, extra_lin=(), depth=0):
        ok, rat_model = self._solve_rat_constraints(extra_lin, wholes)
        if not ok:
            return False, None
        rat_model = self._polish_model(rat_model, wholes, extra_lin)
        bad_vid = next((v for v in wholes if v in rat_model and rat_model[v].denominator != 1), None)
        if bad_vid is None or depth >= 8:
            return True, rat_model
        val = rat_model[bad_vid]
        lo_branch = self._find_whole_model(
            wholes, extra_lin + ((LinTerm.var(bad_vid), "<=", Fraction(math.floor(val))),), depth + 1
        )
        if lo_branch[0]:
            return lo_branch
        return self._find_whole_model(
            wholes, extra_lin + ((LinTerm.var(bad_vid), ">=", Fraction(math.ceil(val))),), depth + 1
        )

    def can_hold(self):
        """Can everything known on this path be true at once?"""
        found, profile = can_hold(self), current_profile()
        if profile is not None:
            profile.solved(found)
        return found

    def check_sat(self, exact=True):
        """An example of this path, for whoever shows it or runs it. It refuses one that isn't exact."""
        found, model = self._search_model() if self.can_hold() else (False, None)
        if not exact:
            return found, model
        if found and any(meta.source == "whole step" and not self._rounds_to(meta, model) for meta in self.metas):
            raise _CantTell("I couldn't settle which step a rounded value lands on")
        if found and any(meta.source == "rem" and not self._is_remainder(meta, model) for meta in self.metas):
            raise _CantTell("I can't work out a remainder by an unknown divisor exactly")
        return found, model

    def _search_model(self):
        settled = settle_equalities(self.eqs, self.neqs, self.domains)
        if settled is None:
            return False, None
        wholes = self.all_whole_vids()
        extra_str_lin = []
        for root, lit in settled.class_lit.items():
            if isinstance(lit, str):
                for m in settled.classes[root]:
                    if isinstance(m, tuple) and m[0] == "sym" and m[1] in self.str_lens:
                        extra_str_lin.append((self.str_lens[m[1]], "==", Fraction(len(lit))))

        ok, rat_model = self._find_whole_model(wholes, tuple(extra_str_lin))
        if not ok:
            return False, None

        for nw_term in self.not_whole_terms:
            if nw_term.const.denominator == 1 and all(v in wholes and c.denominator == 1 for v, c in nw_term.coeffs.items()):
                return False, None
            cur_val = nw_term.eval(rat_model)
            if cur_val.denominator == 1:
                ok_lt, m_lt = self._find_whole_model(wholes, tuple(extra_str_lin) + ((nw_term, "<", cur_val),))
                if ok_lt and nw_term.eval(m_lt).denominator != 1:
                    rat_model = m_lt
                    continue
                ok_gt, m_gt = self._find_whole_model(wholes, tuple(extra_str_lin) + ((nw_term, ">", cur_val),))
                if ok_gt and nw_term.eval(m_gt).denominator != 1:
                    rat_model = m_gt
                    continue
                if not ok_lt and not ok_gt:
                    return False, None
                lo_try = cur_val - Fraction(1, 2)
                hi_try = cur_val + Fraction(1, 2)
                ok_mid, m_mid = self._find_whole_model(wholes, tuple(extra_str_lin) + ((nw_term, "==", hi_try),))
                if ok_mid:
                    rat_model = m_mid
                    continue
                ok_mid2, m_mid2 = self._find_whole_model(wholes, tuple(extra_str_lin) + ((nw_term, "==", lo_try),))
                if ok_mid2:
                    rat_model = m_mid2
                    continue
                if ok_gt:
                    rat_model = m_gt
                elif ok_lt:
                    rat_model = m_lt

        model = {}
        for meta in self.metas:
            if meta.kind == "rat":
                model[meta.vid] = rat_model.get(meta.vid, Fraction(0))
            else:
                model[meta.vid] = self._settled_value(meta, settled)
        return True, model

    @staticmethod
    def _is_remainder(meta, model):
        left, right = (term.const + sum(factor * model.get(vid, Fraction(0)) for vid, factor in term.coeffs.items())
                       for term in meta.subject)
        return right != 0 and model[meta.vid] == left % right

    @staticmethod
    def _rounds_to(meta, model):
        how, const, coeffs = meta.subject
        units = const + sum(factor * model.get(vid, Fraction(0)) for vid, factor in coeffs)
        return model[meta.vid] == rounded(units, Fraction(1), how)

    def _settled_value(self, meta, settled):
        root = settled.find(("sym", meta.vid))
        if root in settled.assignment:
            return settled.assignment[root]
        if meta.kind == "bool":
            return False
        return meta.domain[0] if meta.domain else ""

    def _polish_model(self, model, wholes=None, extra_lin=()):
        if wholes is None:
            wholes = self.whole_vids
        polished = dict(model)
        limits = {}
        for term, op, rhs in (*self.lin, *extra_lin):
            diff = term - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
            for vid in diff.coeffs:
                limits.setdefault(vid, []).append((diff, op))
        rat_metas = [m for m in self.metas if m.kind == "rat"]
        for meta in rat_metas:
            vid = meta.vid
            lo = hi = None
            lo_strict = hi_strict = False
            for diff, op in limits.get(vid, ()):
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
            if vid in wholes:
                polished[vid] = pick_nice_whole_value(lo, lo_strict, hi, hi_strict, polished[vid])
            else:
                pref = (Fraction(0), Fraction(1, 2), Fraction(1)) if meta.type_ == "percent" else (Fraction(0), Fraction(1))
                polished[vid] = pick_nice_value(lo, lo_strict, hi, hi_strict, polished[vid], preferred=pref)
        return polished

    def canonical_key(self):
        def _val_key(v):
            if isinstance(v, tuple) and len(v) >= 2 and v[0] == "rat" and isinstance(v[1], LinTerm):
                return ("rat", v[1].const, tuple(sorted(v[1].coeffs.items())))
            if isinstance(v, tuple) and len(v) == 4 and v[0] == "knowledge":
                return ("knowledge", v[1], _val_key(v[2]), v[3])
            if isinstance(v, tuple) and len(v) == 4 and v[0] == "tagged":
                return ("tagged", v[1], _val_key(v[2]), v[3])
            return v

        def _term_key(t):
            if isinstance(t, LinTerm):
                return (t.const, tuple(sorted(t.coeffs.items())))
            return t

        def _coll_key(c):
            return (
                c.kind, c.type_, _term_key(c.len_term),
                tuple(_val_key(x) for x in c.known_in),
                tuple(_val_key(x) for x in c.known_out),
                tuple((_val_key(k), _val_key(v)) for k, v in c.entries),
                c.exact_members, c.exact_entries,
                tuple((f.slot, id(f.cond), tuple((slot, _val_key(v)) for slot, v in f.bindings))
                      for f in c.item_facts),
                c.permutation_group, c.order,
            )

        return (
            tuple(sorted(((str(k), _val_key(v)) for k, v in self.env.items()), key=lambda x: x[0])),
            tuple(sorted(((str(k), _val_key(v)) for k, v in self.fields.items()), key=lambda x: x[0])),
            tuple(sorted(((str(k), _val_key(v)) for k, v in self.adjs.items()), key=lambda x: x[0])),
            tuple(sorted(self.thing_kinds.items())),
            tuple(sorted((k, frozenset(v)) for k, v in self.not_kinds.items())),
            tuple(sorted((k, _coll_key(v)) for k, v in self.colls.items())),
            tuple(sorted((k, _term_key(v)) for k, v in self.str_lens.items())),
            tuple(sorted((k, _term_key(v)) for k, v in self.word_counts.items())),
            frozenset(self.whole_vids),
            frozenset((_term_key(t), op, _term_key(r)) for t, op, r in self.lin),
            frozenset((_val_key(a), _val_key(b)) for a, b in self.eqs),
            frozenset((_val_key(a), _val_key(b)) for a, b in self.neqs),
            tuple(sorted(((str(k), frozenset(v)) for k, v in self.domains.items()), key=lambda x: x[0])),
            frozenset(self.nonnull_vids),
            frozenset(self.text_facts.items()),
            tuple(sorted((cid, tuple((_term_key(place), _val_key(value)) for place, value in items))
                         for cid, items in self.list_items.items())),
            tuple(id(rule) for rule in (*self.position_rules, *self.pair_rules)),
            tuple(sorted(((k, _val_key(v)) for k, v in self.perspective_beliefs.items()), key=repr)),
            self.perspective_complete,
            tuple((id(d[0]), _val_key(d[5]), d[6]) for d in self.deferred),
            frozenset(self.products.items()),
        )


class _CantTell(Exception):
    def __init__(self, reason, line=None, refusal=False, nonfailing=False):
        super().__init__(reason)
        self.reason = reason
        self.line = line
        self.refusal = refusal
        self.nonfailing = nonfailing


def detailed(node, **parts):
    """Keep on a node what a proof doesn't need but a compiler backend does."""
    object.__setattr__(node, "detail", {**detail_of(node), **parts})
    return node


def detail_of(node):
    return getattr(node, "detail", {})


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
class SMaybeField(SField):
    """A property of a thing that may be nothing: nothing if the thing is. The type is the property's own."""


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
class SIntervalRange:
    low: object
    high: object
    type_: str
    line: object = None


@dataclass(frozen=True)
class SIntervalCondition:
    mode: str
    op: str
    value: object
    threshold: object
    line: object = None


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
    line: object = None


@dataclass(frozen=True)
class SSeq:
    steps: tuple


@dataclass(frozen=True)
class SJudgeScope(SSeq):
    pass


@dataclass(frozen=True)
class SPaired(SSeq):
    """Writes that happen together: rules are checked once, after the last."""


@dataclass(frozen=True)
class SUnderstood:
    """A check on an understood record. It can fail; if not, the fields are present and each rule holds."""
    slot: object
    reason: str
    line: object
    required: tuple = ()
    rules: tuple = ()


@dataclass(frozen=True)
class SMethodOrigin:
    """How a value was obtained: a fixed set of origins, one variable's own, or worked out from several."""
    origins: frozenset = frozenset()
    copied: object = None
    parts: tuple = ()
    optional: bool = False


@dataclass(frozen=True)
class SHasOrigin:
    slot: object
    origin: str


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
    lifecycle_spec: object = None
    origin: object = None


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
    caught_names: tuple = ()
    retry_count_sym: object = None
    retry_wait_sym: object = None
    implicit_failures: tuple = ()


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
    decreases_exprs: tuple = ()
    item_slot: object = None
    source: object = None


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
    may_abstain: bool = False
    canonical_choices: bool = False


@dataclass(frozen=True)
class SPanelCountInputs:
    slots: tuple
    labels: tuple
    perspective_count: int
    mandatory_vote_count: int
    judge_count: int
    line: object = None


@dataclass(frozen=True)
class SScaleAssess:
    slot: object
    name: str
    low: Fraction
    high: Fraction
    question: str
    subject: str
    line: object


@dataclass(frozen=True)
class SRecognize:
    slot: object
    name: str
    result_type: str
    choices: tuple
    threshold: Fraction
    margin: object
    multi_label: bool
    likelihood_slot: object
    line: object


@dataclass(frozen=True)
class SExtract:
    slot: object
    name: str
    source: object
    result_type: str
    fields: tuple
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
    where_sym: object = None
    tool_procs: tuple = ()
    origin: object = None


@dataclass(frozen=True)
class SProposalReadable:
    slot: object
    line: object


@dataclass(frozen=True)
class SProposalFallback:
    slot: object
    line: object
    unreadable: bool = False


@dataclass(frozen=True)
class SRevisionAction:
    target: str
    revision: int | None
    line: object


@dataclass(frozen=True)
class SRevisionRead:
    target: str
    line: object


@dataclass(frozen=True)
class SPromise:
    cond: object
    line: object
    text: str
    assumptions: frozenset = frozenset()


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
    message: object = None


@dataclass(frozen=True)
class SRowOf:
    """The row of a fact table for some keys, or nothing. Each row is its keys, its name and its values."""
    keys: tuple
    rows: tuple
    columns: tuple
    kind: str
    complete: bool


@dataclass(frozen=True)
class SReadAs:
    """A value read as a value type: the value itself where it follows the type's rule, else nothing."""
    inner: object
    type_: str


@dataclass(frozen=True)
class SConvert:
    amount: object
    rate: object
    target_type: str
    line: object


@dataclass(frozen=True)
class SSeedRandom:
    val: object
    line: object


@dataclass(frozen=True)
class SDrawInt:
    lo: object
    hi: object
    ret_slot: object
    ret_name: object
    ret_target: object
    line: object
    ret_type: str = "number"


@dataclass(frozen=True)
class SDrawChance:
    ret_slot: object
    ret_name: object
    ret_target: object
    line: object
    ret_type: str = "percent"


@dataclass(frozen=True)
class SPick:
    source: object
    item_type: str
    ret_slot: object
    ret_name: object
    ret_target: object
    line: object
    ret_type: str = ""


@dataclass(frozen=True)
class SShuffle:
    target: object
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
class STagged:
    choice_set: str
    variant: str
    fields: tuple


@dataclass(frozen=True)
class SCond:
    cond: object
    then_expr: object
    else_expr: object
    type_: str


@dataclass(frozen=True)
class SRound:
    inner: object
    how: str
    type_: str


@dataclass(frozen=True)
class SMustSucceed:
    inner: object
    type_: str
    line: object = None


@dataclass(frozen=True)
class SCollLen:
    target: object


@dataclass(frozen=True)
class SCollFirst:
    target: object
    item_type: str
    line: object = None


@dataclass(frozen=True)
class SListLit:
    items: tuple
    type_: str


@dataclass(frozen=True)
class SSetLit:
    items: tuple
    type_: str


@dataclass(frozen=True)
class SMapLit:
    type_: str


@dataclass(frozen=True)
class SInColl:
    needle: object
    container: object


@dataclass(frozen=True)
class SMapGet:
    mapping: object
    key: object
    val_type: str


@dataclass(frozen=True)
class SCollUpdate:
    op: str
    target: object
    arg1: object
    arg2: object
    type_: str
    line: object = None


@dataclass(frozen=True)
class SStrLen:
    expr: object


@dataclass(frozen=True)
class SWordCount(SStrLen):
    """The number of words of a text."""


@dataclass(frozen=True)
class SAllowanceAmount:
    """Money spent from a named allowance, or left in it."""
    label: str
    limit: Fraction
    capped_by: str = ""


@dataclass(frozen=True)
class STextTest:
    """Whether a text contains, starts with or ends with another."""
    op: str
    left: object
    right: object


TEXT_TESTS = {
    "contains": lambda text, part: part in text,
    "starts with": lambda text, part: text.startswith(part),
    "ends with": lambda text, part: text.endswith(part),
}


@dataclass(frozen=True)
class SStrTrim:
    expr: object


@dataclass(frozen=True)
class SStrSlice:
    expr: object
    start: object
    end: object
    line: object = None


@dataclass(frozen=True)
class SStrFirstLast:
    which: str
    count: object
    expr: object
    line: object = None


@dataclass(frozen=True)
class SStrConcat:
    parts: tuple


@dataclass(frozen=True)
class SIsWhole:
    target: object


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
    loop: object = None


@dataclass(frozen=True)
class SPause:
    """Time passes, and other strands go on. It ends once `until` holds, if there is one."""
    reason: str
    line: object
    exprs: tuple = ()
    length: object = None
    until: object = None


@dataclass(frozen=True)
class SDetached:
    """Work that "Meanwhile" starts: it goes on at the waits of what comes after it."""
    steps: tuple
    line: object


@dataclass(frozen=True)
class SRace:
    """The first strand to finish well wins, and what the others changed is dropped."""
    steps: tuple
    line: object


@dataclass(frozen=True)
class SMayFail:
    """A step that changes nothing and can fail."""
    reason: str
    line: object


@dataclass(frozen=True)
class SRank(SOpaque):
    source: object = None
    target_slot: object = None
    target_type: str = ""


@dataclass(frozen=True)
class SCompareResult:
    left: object
    right: object
    target_slot: object
    target_type: str


@dataclass(frozen=True)
class SAttributedClaim:
    speaker: object
    subject: object
    member_kind: str
    member: str
    value: object
    line: object


@dataclass(frozen=True)
class SAttributedValue:
    speaker: object
    subject: object
    member_kind: str
    member: str
    type_: str
    present: bool = False


@dataclass(frozen=True)
class SKnowledgeValue:
    tag: str
    value: object = None
    ttl: object = None


@dataclass(frozen=True)
class SKnowledgeCheck:
    value: object
    wanted: str = ""
    expected: object = None
    assumption: bool = False
    negated: bool = False


@dataclass(frozen=True)
class SMutate:
    kind: str
    target: object = None
    prop: object = None
    thing_kind: object = None
    exprs: tuple = ()
    line: object = None


@dataclass(frozen=True)
class SRefinementCheck:
    val_sym: object
    ref_name: str
    sym_fn: object
    rule_text: str
    ref_desc: str
    expr_text: str
    line: object
    optional: bool = False


@dataclass(frozen=True)
class SAtomic:
    body: tuple
    line: object


@dataclass(frozen=True)
class SQuant:
    quant: str
    domain: str
    kind_name: object = None
    prop: object = None
    adjs: tuple = ()
    coll_sym: object = None
    var_slot: object = None
    body_cond: object = None
    eq_prop: object = None
    eq_expr: object = None
    line: object = None


@dataclass(frozen=True)
class SFilter:
    source: object
    var_slot: str
    cond: object
    type_: str
    line: object = None


@dataclass(frozen=True)
class SOrdered:
    source: object
    type_: str
    keys: tuple


@dataclass(frozen=True)
class SIsOrdered:
    target: object
    keys: tuple


@dataclass(frozen=True)
class SThingGroup:
    type_: str


@dataclass(frozen=True)
class SEachValue:
    form: str
    source: object
    var_slot: str
    cond: object
    body: object
    type_: str
    item_type: str
    line: object = None


SEQUENCES = (SSeq, SRace, SDetached)
MADE, REMOVED, WORLD, ANYTHING = 1, 2, 3, 4
MOST_ROWS = 12
CHANGE_NOTHING = (SNoop, SPromise, SReturn, SFail, SLoopCtrl, SPause, SMayFail, SRefinementCheck, SJudge)


def _sym_nodes(node):
    if isinstance(node, (tuple, list)):
        for part in node:
            yield from _sym_nodes(part)
    elif is_dataclass(node) and not isinstance(node, type):
        yield node
        for spec in dataclass_fields(node):
            if spec.name != "line":
                yield from _sym_nodes(getattr(node, spec.name))


LASTING_NODES = (
    SConst, SVar, SCmp, STextTest, SBool, SNot, SBetween, SIn, SInColl, SIsNone, SIsWhole, SBin, SNeg, SAbs,
    SMinMax, SWhether, SCond, SCollLen, SStrLen, SStrTrim, SListLit, SSetLit,
    *POSITION_NODES,
)
TOTAL_NODES = (*LASTING_NODES, SField, SIsKind, SOldVar, SOldField, SQuant, SQuantifiedPair)


@dataclass(frozen=True)
class SIndirectCall:
    label: str
    args: tuple
    pure: bool
    line: object
    ret_slot: object = None
    ret_name: object = None
    ret_type: object = None
    ret_target: object = None


@dataclass(frozen=True)
class SFind:
    vars: tuple
    constraints: tuple
    none_body: tuple
    has_none: bool
    line: object = None
    certain: bool = False


@dataclass(frozen=True)
class SSuppose:
    body: tuple
    return_slot: object = None
    return_name: str = ""
    return_type: str = None
    line: object = None
    params: tuple = ()


@dataclass(frozen=True)
class SConsider:
    branches: tuple
    score_expr: object
    provided_cond: object
    none_body: tuple
    has_none: bool
    line: object = None


def rename_sym_roles(node, role_map):
    if node is None or not role_map:
        return node
    if isinstance(node, SAttributedValue):
        return SAttributedValue(rename_sym_roles(node.speaker, role_map),
                                rename_sym_roles(node.subject, role_map),
                                node.member_kind, node.member, node.type_, node.present)
    if isinstance(node, SCompareResult):
        return SCompareResult(rename_sym_roles(node.left, role_map),
                              rename_sym_roles(node.right, role_map),
                              role_map.get(node.target_slot, node.target_slot), node.target_type)
    if isinstance(node, SKnowledgeValue):
        return SKnowledgeValue(node.tag, rename_sym_roles(node.value, role_map), node.ttl)
    if isinstance(node, SKnowledgeCheck):
        return SKnowledgeCheck(rename_sym_roles(node.value, role_map), node.wanted,
                               rename_sym_roles(node.expected, role_map), node.assumption, node.negated)
    if isinstance(node, SVar):
        if node.slot in role_map:
            new_slot = role_map[node.slot]
            return SVar(new_slot, new_slot, node.type_)
        return node
    if isinstance(node, SOldVar):
        if node.slot in role_map:
            new_slot = role_map[node.slot]
            return SOldVar(new_slot, new_slot, node.type_)
        return node
    if isinstance(node, SField):
        return replace(node, target=rename_sym_roles(node.target, role_map))
    if isinstance(node, SOldField):
        return SOldField(rename_sym_roles(node.target, role_map), node.prop, node.type_)
    if isinstance(node, SBin):
        return SBin(node.op, rename_sym_roles(node.left, role_map), rename_sym_roles(node.right, role_map), node.type_)
    if isinstance(node, SNeg):
        return SNeg(rename_sym_roles(node.inner, role_map), node.type_)
    if isinstance(node, SAbs):
        return SAbs(rename_sym_roles(node.inner, role_map), node.type_)
    if isinstance(node, SRealCall):
        return SRealCall(node.name, rename_sym_roles(node.inner, role_map))
    if isinstance(node, SRowOf):
        return replace(node, keys=tuple(rename_sym_roles(key, role_map) for key in node.keys))
    if isinstance(node, (SRealRound, SReadAs)):
        return replace(node, inner=rename_sym_roles(node.inner, role_map))
    if isinstance(node, SMinMax):
        return SMinMax(node.op, rename_sym_roles(node.left, role_map), rename_sym_roles(node.right, role_map), node.type_)
    if isinstance(node, STextTest):
        return STextTest(node.op, rename_sym_roles(node.left, role_map), rename_sym_roles(node.right, role_map))
    if isinstance(node, SCmp):
        return SCmp(node.op, rename_sym_roles(node.left, role_map), rename_sym_roles(node.right, role_map))
    if isinstance(node, SIntervalRange):
        return SIntervalRange(rename_sym_roles(node.low, role_map), rename_sym_roles(node.high, role_map), node.type_, node.line)
    if isinstance(node, SIntervalCondition):
        return SIntervalCondition(node.mode, node.op, rename_sym_roles(node.value, role_map),
                                 rename_sym_roles(node.threshold, role_map), node.line)
    if isinstance(node, SBetween):
        return SBetween(rename_sym_roles(node.val, role_map), rename_sym_roles(node.lo, role_map), rename_sym_roles(node.hi, role_map))
    if isinstance(node, SBool):
        return SBool(node.op, tuple(rename_sym_roles(p, role_map) for p in node.parts))
    if isinstance(node, SNot):
        return SNot(rename_sym_roles(node.inner, role_map))
    if isinstance(node, SIsNone):
        return SIsNone(rename_sym_roles(node.target, role_map))
    if isinstance(node, SIsWhole):
        return SIsWhole(rename_sym_roles(node.target, role_map))
    if isinstance(node, SIsKind):
        return SIsKind(rename_sym_roles(node.target, role_map), node.kind)
    if isinstance(node, SAdj):
        return SAdj(rename_sym_roles(node.target, role_map), node.adj, node.kind)
    if isinstance(node, SCollLen):
        return SCollLen(rename_sym_roles(node.target, role_map))
    if isinstance(node, SCollFirst):
        return SCollFirst(rename_sym_roles(node.target, role_map), node.item_type, node.line)
    if isinstance(node, SStrLen):
        return type(node)(rename_sym_roles(node.expr, role_map))
    if isinstance(node, SIn):
        return SIn(rename_sym_roles(node.val, role_map), tuple(rename_sym_roles(o, role_map) for o in node.options))
    if isinstance(node, POSITION_NODES):
        return node.map(lambda part: rename_sym_roles(part, role_map))
    if isinstance(node, SInColl):
        return SInColl(rename_sym_roles(node.needle, role_map), rename_sym_roles(node.container, role_map))
    if isinstance(node, SSemanticFilter):
        return SSemanticFilter(
            rename_sym_roles(node.source, role_map) if node.source is not None else None,
            role_map.get(node.var_slot, node.var_slot),
            tuple(rename_sym_roles(cond, role_map) for cond in node.pure_conds),
            node.type_, node.max_length, node.judge_limit, node.line,
        )
    if isinstance(node, SFilter):
        return SFilter(
            rename_sym_roles(node.source, role_map), node.var_slot,
            rename_sym_roles(node.cond, role_map), node.type_, node.line,
        )
    if isinstance(node, SOrdered):
        return SOrdered(rename_sym_roles(node.source, role_map), node.type_, node.keys)
    if isinstance(node, SIsOrdered):
        return SIsOrdered(rename_sym_roles(node.target, role_map), node.keys)
    if isinstance(node, SEachValue):
        return SEachValue(
            node.form, rename_sym_roles(node.source, role_map), node.var_slot, rename_sym_roles(node.cond, role_map),
            rename_sym_roles(node.body, role_map), node.type_, node.item_type, node.line,
        )
    if isinstance(node, SQuantifiedPair):
        return SQuantifiedPair(
            rename_sym_roles(node.coll_sym, role_map), node.left_slot, node.right_slot,
            rename_sym_roles(node.body_cond, role_map), node.line,
        )
    if isinstance(node, SQuant):
        return SQuant(
            node.quant, node.domain, node.kind_name, node.prop, node.adjs,
            rename_sym_roles(node.coll_sym, role_map), node.var_slot,
            rename_sym_roles(node.body_cond, role_map), node.eq_prop,
            rename_sym_roles(node.eq_expr, role_map), node.line,
        )
    if isinstance(node, SFind):
        new_vars = tuple(
            (slot, name, vtype, is_whole, rename_sym_roles(lo_s, role_map), rename_sym_roles(hi_s, role_map), skind)
            for slot, name, vtype, is_whole, lo_s, hi_s, skind in node.vars
        )
        new_cs = tuple(rename_sym_roles(c, role_map) for c in node.constraints)
        new_nb = tuple(rename_sym_roles(st, role_map) for st in node.none_body)
        return SFind(new_vars, new_cs, new_nb, node.has_none, node.line)
    if isinstance(node, SSuppose):
        new_body = tuple(rename_sym_roles(st, role_map) for st in node.body)
        new_rslot = role_map.get(node.return_slot, node.return_slot) if node.return_slot is not None else None
        return SSuppose(new_body, new_rslot, node.return_name, node.return_type, node.line)
    if isinstance(node, SConsider):
        new_bs = tuple(tuple(rename_sym_roles(st, role_map) for st in bs) for bs in node.branches)
        new_nb = tuple(rename_sym_roles(st, role_map) for st in node.none_body)
        return SConsider(
            new_bs,
            rename_sym_roles(node.score_expr, role_map),
            rename_sym_roles(node.provided_cond, role_map),
            new_nb,
            node.has_none,
            node.line,
        )
    if isinstance(node, SAssign):
        new_tgt = role_map.get(node.target, node.target) if node.target_kind == "var" else rename_sym_roles(node.target, role_map)
        return SAssign(
            node.target_kind, new_tgt, node.prop,
            rename_sym_roles(node.expr, role_map), node.val_type, node.line,
            node.name, node.is_let, node.kind, node.lifecycle_spec,
        )
    if isinstance(node, SAugAssign):
        new_tgt = role_map.get(node.target, node.target) if node.target_kind == "var" else rename_sym_roles(node.target, role_map)
        return SAugAssign(
            node.op, node.target_kind, new_tgt, node.prop,
            rename_sym_roles(node.expr, role_map), node.line, node.kind,
        )
    if isinstance(node, SSeq):
        return SSeq(tuple(rename_sym_roles(st, role_map) for st in node.steps))
    if isinstance(node, SAtomic):
        return SAtomic(tuple(rename_sym_roles(st, role_map) for st in node.body), node.line)
    if isinstance(node, SIf):
        return SIf(
            tuple((rename_sym_roles(c, role_map), tuple(rename_sym_roles(st, role_map) for st in b)) for c, b in node.branches),
            tuple(rename_sym_roles(st, role_map) for st in node.else_steps),
        )
    if isinstance(node, STry):
        return STry(
            tuple(rename_sym_roles(st, role_map) for st in node.body),
            tuple((k, tuple(rename_sym_roles(st, role_map) for st in hb)) for k, hb in node.handlers),
            tuple(rename_sym_roles(st, role_map) for st in node.always_steps),
            node.line,
            caught_names=node.caught_names,
            retry_count_sym=rename_sym_roles(node.retry_count_sym, role_map),
            retry_wait_sym=rename_sym_roles(node.retry_wait_sym, role_map),
            implicit_failures=node.implicit_failures,
        )
    if isinstance(node, SLoop):
        chosen = tuple((slot, rename_sym_roles(cond, role_map)) for slot, cond in detail_of(node).get("chosen", ()))
        return detailed(SLoop(
            node.kind,
            rename_sym_roles(node.cond, role_map),
            rename_sym_roles(node.invariant, role_map),
            node.inv_line,
            tuple(rename_sym_roles(st, role_map) for st in node.body),
            node.line,
            node.loop_id,
            rename_sym_roles(node.count_expr, role_map),
            tuple((rename_sym_roles(c, role_map), *rest) for c, *rest in node.inv_clauses),
            tuple((rename_sym_roles(d, role_map), *rest) for d, *rest in node.decreases_exprs),
            node.item_slot,
            rename_sym_roles(node.source, role_map),
        ), chosen=chosen, item_kind=detail_of(node).get("item_kind"))
    if isinstance(node, SPromise):
        return SPromise(rename_sym_roles(node.cond, role_map), node.line, node.text, node.assumptions)
    if isinstance(node, SReturn):
        return SReturn(rename_sym_roles(node.expr, role_map), node.line, node.is_stop)
    if isinstance(node, SNoop):
        return SNoop(tuple(rename_sym_roles(e, role_map) for e in node.exprs), node.line)
    if type(node) is SOpaque and node.loop is not None:
        return replace(node, exprs=tuple(rename_sym_roles(e, role_map) for e in node.exprs),
                       loop=rename_sym_roles(node.loop, role_map))
    if isinstance(node, SPause):
        return replace(node, **{name: rename_sym_roles(getattr(node, name), role_map) for name in ("length", "until")},
                       exprs=tuple(rename_sym_roles(expr, role_map) for expr in node.exprs))
    if isinstance(node, SRank):
        return SRank(
            node.reason, node.line,
            tuple(rename_sym_roles(expr, role_map) for expr in node.exprs),
            source=rename_sym_roles(node.source, role_map),
            target_slot=role_map.get(node.target_slot, node.target_slot),
            target_type=node.target_type,
        )
    if isinstance(node, SAttributedClaim):
        return SAttributedClaim(rename_sym_roles(node.speaker, role_map),
                                rename_sym_roles(node.subject, role_map),
                                node.member_kind, node.member,
                                rename_sym_roles(node.value, role_map), node.line)
    if isinstance(node, SRefinementCheck):
        return SRefinementCheck(
            rename_sym_roles(node.expr, role_map),
            node.ref_type,
            node.line,
            node.label,
        )
    return node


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
    assumptions: frozenset = frozenset()
    declassifications: frozenset = frozenset()
    uses_real: bool = False
    proof_condition: object = None
    witness: object = field(default=None, repr=False, compare=False)
    paired: object = None
    cases_run: int = field(default=0, repr=False, compare=False)
    under: object = field(default=None, repr=False, compare=False)


def first_of(steps, line, reason):
    """What "Whichever finishes first" does, or None if a strand leaves the verb or a loop."""
    return None if None in steps or _leaves(steps) else SSeq((SRace(steps, line), SPause(reason, line)))


def strands_in_turn(steps, line, reason):
    """What the strands of "At the same time" do, or None if one of them leaves the verb or a loop."""
    return None if None in steps or _leaves(steps) else SSeq((*steps, SPause(reason, line)))


def _leaves(steps, inside=(), stop_counts=True):
    for step in map(_followable, steps):
        if isinstance(step, SDetached):
            continue
        if isinstance(step, SReturn) and (stop_counts or not step.is_stop) or isinstance(step, SLoopCtrl) and step.loop_id not in inside:
            return True
        loops = (*inside, step.loop_id) if isinstance(step, SLoop) else inside
        if any(_leaves(part, loops, stop_counts) for part in _parts(step)):
            return True
    return False


def _meaning(words, word):
    """What a kind's word means, also where this file can't say it. A word with several hidden meanings has none."""
    found = words.get(word)
    hidden = words.anywhere(word) if found is None and hasattr(words, "anywhere") else ()
    return hidden[0] if len(hidden) == 1 else found


_OBLIGATION_OPAQUES = frozenset({
    "Record an obligation",
    "discharge an obligation",
    "waive an obligation",
    "escalate an obligation",
})


def _is_obligation_opaque(step):
    return type(step) is SOpaque and step.reason in _OBLIGATION_OPAQUES


def _is_verified_calc_opaque(step):
    return type(step) is SOpaque and "verified calculation" in str(step.reason).lower()


def _iter_called_procs(steps):
    for raw in steps:
        step = _followable(raw)
        if step is None:
            continue
        if isinstance(step, SCall):
            yield step.proc, step.args
        elif isinstance(step, SAtomic):
            yield from _iter_called_procs(step.body)
        elif isinstance(step, SEQUENCES):
            yield from _iter_called_procs(step.steps)
        else:
            for part in _parts(step):
                yield from _iter_called_procs(part)


def _parts(step):
    """The blocks of sentences inside a step."""
    if isinstance(step, SIf):
        return [*(body for _, body in step.branches), step.else_steps]
    if isinstance(step, STry):
        return [step.body, *(body for _, body in step.handlers), step.always_steps]
    names = ("steps", "body", "none_body", "branches")
    found = [getattr(step, name, None) for name in names]
    return [part for value in found if isinstance(value, (tuple, list)) and value
            for part in (value if isinstance(value[0], (tuple, list)) else [value])]


def every_as_loop(length, cond, body, loop_id, line, reason, promises):
    """What "Every <length> until <cond>" does: wait, then while the condition doesn't hold, do the block and wait."""
    pause = SPause(reason, line, (length,), length)
    loop = SLoop("while", SNot(cond), body=(*body, pause), line=line, loop_id=loop_id, **promises)
    if promises["inv_line"] is not None or _leaves(body):
        return SSeq((pause, loop))
    return SSeq((pause, loop, SPause(reason, line, until=cond)))


def _keys(changes):
    """What is changed. A library verb that says all that it changes in the program is as harmless as writing a file."""
    for key, *_ in changes:
        yield ("file", key[1]) if key[0] == "library" and (key[2:] == ("said",) or key[1] == "random") else key


def _followable(step):
    """Strands that can't clash do what the same sentences do one after another (section 12.7)."""
    loop = getattr(step, "loop", None)
    return loop if loop is not None and isinstance(step, SOpaque) else step


def _group_loop_steps(steps):
    for index, step in enumerate(steps):
        if isinstance(step, SLoop):
            yield step, steps, index
            yield from _group_loop_steps(step.body)
        elif isinstance(step, SSeq):
            yield from _group_loop_steps(step.steps)
        elif isinstance(step, SIf):
            for _, body in step.branches:
                yield from _group_loop_steps(body)
            yield from _group_loop_steps(step.else_steps)


def _group_statement_lines(steps):
    lines = []
    for step in steps:
        line = getattr(step, "line", None)
        if line is not None:
            lines.append(line.text)
        if isinstance(step, SSeq):
            lines.extend(_group_statement_lines(step.steps))
        elif isinstance(step, SLoop):
            lines.extend(_group_statement_lines(step.body))
        elif isinstance(step, SIf):
            for _, body in step.branches:
                lines.extend(_group_statement_lines(body))
            lines.extend(_group_statement_lines(step.else_steps))
    return tuple(lines)


def _group_nonempty_claim(promise, items_name, item_kind):
    if not isinstance(promise, SPromise):
        return False
    condition = promise.cond
    if not isinstance(condition, SCmp):
        return False
    left, right = condition.left, condition.right
    if (condition.op in (">=", ">") and isinstance(left, SCollLen)
            and isinstance(left.target, SVar) and isinstance(right, SConst)):
        return (left.target.slot == items_name and left.target.name == items_name
                and left.target.type_ == f"list of {item_kind}"
                and right.value == (Fraction(1) if condition.op == ">=" else Fraction(0)))
    if (condition.op in ("<=", "<") and isinstance(right, SCollLen)
            and isinstance(right.target, SVar) and isinstance(left, SConst)):
        return (right.target.slot == items_name and right.target.name == items_name
                and right.target.type_ == f"list of {item_kind}"
                and left.value == (Fraction(1) if condition.op == "<=" else Fraction(0)))
    return False


def _group_key_membership_claim(promise, items_name, key_name, item_kind, field, key_type):
    if not isinstance(promise, SPromise):
        return False
    condition = promise.cond
    if not isinstance(condition, SQuant) or condition.quant != "every" or condition.domain != "coll":
        return False
    collection = condition.coll_sym
    if (not isinstance(collection, SVar) or collection.slot != items_name
            or collection.name != items_name or collection.type_ != f"list of {item_kind}"):
        return False
    comparison = condition.body_cond
    if not isinstance(comparison, SCmp) or comparison.op != "==":
        return False

    def is_member_field(expression):
        return (
            isinstance(expression, SField)
            and expression.prop.casefold() == field.casefold()
            and expression.type_ == key_type
            and isinstance(expression.target, SVar)
            and expression.target.slot == condition.var_slot
            and expression.target.type_ == item_kind
        )

    def is_group_key(expression):
        return (
            isinstance(expression, SVar)
            and expression.slot == key_name
            and expression.name == key_name
            and expression.type_ == key_type
        )

    return (
        is_member_field(comparison.left) and is_group_key(comparison.right)
    ) or (
        is_group_key(comparison.left) and is_member_field(comparison.right)
    )


def sym_value(val, type_):
    if is_approximate(type_):
        from ._real import RealValue
        if isinstance(val, RealValue):
            return ("rat", LinTerm.num(Fraction.from_float(val.value)))
        if isinstance(val, (int, Fraction)):
            from ._real import as_real
            try:
                return ("rat", LinTerm.num(Fraction.from_float(as_real(val).value)))
            except EnglishError:
                raise _CantTell("this real value is outside finite binary64 range") from None
    if type_ == "date" and isinstance(val, date):
        return ("date", LinTerm.num(Fraction(val.toordinal())))
    if (type_ in ("number", "money", "percent", "time") or type_ in active_currencies()
            or isinstance(type_, str) and type_.startswith("\0measure:")) and isinstance(val, (int, Fraction)):
        return ("rat", LinTerm.num(val))
    if type_ == "yes or no" and isinstance(val, bool):
        return ("lit", val)
    if val is None:
        return ("lit", None)
    return ("lit", val)


def _expr_uses_real(expr):
    seen = set()

    def walk(value):
        if value is None or isinstance(value, (str, bytes, int, float, bool, Fraction)):
            return False
        ident = id(value)
        if ident in seen:
            return False
        seen.add(ident)
        if is_approximate(getattr(value, "type_", None)):
            return True
        if isinstance(value, (tuple, list, set, frozenset)):
            return any(walk(item) for item in value)
        if is_dataclass(value):
            return any(walk(getattr(value, field.name)) for field in dataclass_fields(value))
        return False

    return walk(expr)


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
    currencies = active_currencies()
    if type_ in currencies and isinstance(val, Fraction):
        sym, _ = currencies[type_]
        sign = "-" if val < 0 else ""
        return f"{sign}{sym}{_dec(abs(val))}" if sym else f"{sign}{_dec(abs(val))} {type_}"
    if (type_ == "number" or str(type_).startswith("\0measure:")) and isinstance(val, Fraction):
        return _dec(val)
    if type_ == "date" and isinstance(val, (int, Fraction)):
        ordinal = Fraction(val)
        if ordinal.denominator == 1 and date.min.toordinal() <= ordinal <= date.max.toordinal():
            return date.fromordinal(int(ordinal)).isoformat()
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
        self.paired = None
        self.results = []
        self.rule_checked = {}
        self.kind_lines = {}
        self.fields_holding = {}
        self.rule_broken = {}
        self.path_budget = MAX_PATHS
        self.placing_items = False
        self.active_proc = None
        self.waiting_steps = {}
        self.formulas_open = set()
        self.exits_are_checked = True
        self.in_top_level = False
        self.promise_assumptions = frozenset()
        self.has_settled_or_keeps = bool(getattr(compiler, "has_keeps_or_settled", False))
        self.active_pre_checks = set()
        self.fail_record = None
        self.active_fail_bucket = None
        self.expected_line = None
        self.carrying_out = False
        self.own_reactions = None
        self.reaction_reach = ReactionReach(self)
        self.holders = {}
        self.removed_with = {}
        self.limits = {}
        self.repeats = None
        self.profile = current_profile()
        self.active_dec = None
        self.caught_all_depth = 0
        self.caught_kinds_stack = []
        self._tag_seq = 0
        self._rec_seq = 0
        self._coll_seq = 0
        self._lifecycle_failed_lines = set()
        self._authority_failed_lines = set()

    def _is_kind_open(self, state, kind_name):
        if state.open_world:
            return True
        if not state.open_world_kinds:
            return False
        return any(
            self._is_subkind(ok, kind_name) or self._is_subkind(kind_name, ok)
            for ok in state.open_world_kinds
        )

    def _is_failure_caught(self, kind=None):
        if self.caught_all_depth > 0:
            return True
        if kind is not None:
            return any(kind in s for s in self.caught_kinds_stack)
        return False

    def _record_failure(self, status, state, line, reason, cond=None, kind=None):
        if self.fail_record is None or self._is_failure_caught(kind):
            return
        self.fail_record.append((status, state.copy() if state is not None else None, line, reason, cond))

    def _is_whole_term(self, state, term):
        if not isinstance(term, LinTerm):
            return False
        if term.const.denominator != 1:
            return False
        if not term.coeffs:
            return True
        wholes = state.all_whole_vids()
        return all(c.denominator == 1 and v in wholes for v, c in term.coeffs.items())

    def _rounded_to_step(self, value, step, how, state, answer_val):
        out = []
        for st, v in self._eval_expr_branches(value, state, answer_val):
            for nst, size in self._eval_expr_branches(step, st, answer_val):
                if v[0] != "rat" or size[0] != "rat":
                    raise _CantTell("rounding a value that isn't a number")
                if not size[1].is_const() or size[1].const <= 0:
                    raise _CantTell("the step it is rounded to isn't known to be one amount of more than nothing")
                out.extend((branch, ("rat", whole.scale(size[1].const)))
                           for branch, whole in self._whole_steps(nst, v[1].scale(1 / size[1].const), how))
        return out

    def _whole_steps(self, state, units, how):
        """The whole number of steps that rounding gives, and what has to hold for it to be that number."""
        if units.is_const():
            return [(state, LinTerm.num(rounded(units.const, Fraction(1), how)))]
        if self._is_whole_term(state, units):
            return [(state, units)]
        one, half = LinTerm.num(1), LinTerm.num(Fraction(1, 2))
        if how == "down":
            cases = [[(">", units - one), ("<=", units)]]
        elif how == "up":
            cases = [[(">=", units), ("<", units + one)]]
        else:
            cases = [[(">", units - half), ("<=", units + half), (None, ">=")],
                     [(">=", units - half), ("<", units + half), (None, "<")]]
        key = (how, units.const, tuple(sorted(units.coeffs.items())))
        out = []
        for case in cases:
            nst = state.copy()
            vid = next((meta.vid for meta in nst.metas if meta.source == "whole step" and meta.subject == key), None)
            if vid is None:
                vid = nst.fresh_var("rat", "number", "rounded value", source="whole step", subject=key, whole=True)
            whole = LinTerm.var(vid)
            for op, bound in case:
                if op is None:
                    nst.add_lin(units, bound, Fraction(0))
                else:
                    nst.add_lin(whole, op, bound)
            if nst.can_hold():
                out.append((nst, whole))
        return out

    @staticmethod
    def _to_lin(val):
        return val[1] if isinstance(val, tuple) and val[0] == "rat" else None

    def _is_guaranteed_whole(self, state, val):
        t = self._to_lin(val)
        return t is not None and self._is_whole_term(state, t)

    def _word_count_term(self, state, val):
        if isinstance(val, tuple) and val[0] == "lit" and isinstance(val[1], str):
            return LinTerm.num(len(val[1].split()))
        if not (isinstance(val, tuple) and val[0] == "sym"):
            raise _CantTell("counting the words of a value that isn't text")
        vid = val[1]
        if vid not in state.word_counts:
            label = state.metas[vid].label if vid < len(state.metas) else "text"
            count = state.fresh_var("rat", "number", f"the number of words of {label}", source="str_len", whole=True)
            state.word_counts[vid] = LinTerm.var(count)
            state.add_lin(state.word_counts[vid], ">=", Fraction(0))
            for pair in state.eqs:
                other = pair[1] if pair[0] == val else pair[0] if pair[1] == val else None
                if other is not None and other[0] == "lit" and isinstance(other[1], str):
                    state.add_lin(state.word_counts[vid], "==", Fraction(len(other[1].split())))
        return state.word_counts[vid]

    def _str_len_term(self, state, val):
        if isinstance(val, tuple):
            if val[0] == "lit" and isinstance(val[1], str):
                return LinTerm.num(len(val[1]))
            if val[0] == "sym":
                vid = val[1]
                if vid in state.str_lens:
                    return state.str_lens[vid]
                lbl = state.metas[vid].label if vid < len(state.metas) else "text"
                lvid = state.fresh_var("rat", "number", f"the length of {lbl}", source="str_len", whole=True)
                lterm = LinTerm.var(lvid)
                state.add_lin(lterm, ">=", Fraction(0))
                state.str_lens[vid] = lterm
                for a, b in list(state.eqs):
                    if a == val and isinstance(b, tuple) and b[0] == "lit" and isinstance(b[1], str):
                        state.add_lin(lterm, "==", Fraction(len(b[1])))
                    elif b == val and isinstance(a, tuple) and a[0] == "lit" and isinstance(a[1], str):
                        state.add_lin(lterm, "==", Fraction(len(a[1])))
                    elif a == val and isinstance(b, tuple) and b[0] == "sym" and b[1] in state.str_lens:
                        state.add_lin(lterm, "==", state.str_lens[b[1]])
                    elif b == val and isinstance(a, tuple) and a[0] == "sym" and a[1] in state.str_lens:
                        state.add_lin(lterm, "==", state.str_lens[a[1]])
                return lterm
        raise _CantTell("taking the length of a value that isn't text")

    def _semantic_filter_can_fail(self, state, expr, source_value):
        if not (isinstance(source_value, tuple) and source_value[0] == "coll"
                and source_value[1] in state.colls):
            return True
        info = state.colls[source_value[1]]
        if self._provably_holds_lin(state, info.len_term, "<=", Fraction(0)):
            return False
        if not info.exact_members:
            return True
        if not info.known_in:
            return False
        if not expr.pure_conds:
            return True
        condition = expr.pure_conds[0] if len(expr.pure_conds) == 1 else SBool("and", expr.pure_conds)
        for item in info.known_in:
            probe = state.copy()
            probe.env[expr.var_slot] = item
            try:
                if self._split_cond(condition, True, probe):
                    return True
            except _CantTell:
                return True
        return False

    def _grounded_value_evidence(self, state, tid):
        facts = state.grounded_evidence.get((tid, "value"))
        if facts is None:
            return
        passage_key, start_key, end_key, source_value = facts
        nested_kind = state.thing_kinds.get(tid)
        nested_def = self.compiler.kinds.get(nested_kind) if nested_kind else None
        if nested_def is None:
            return
        for prop, type_ in ((passage_key[1], nested_def.fields.get(passage_key[1])),
                            (start_key[1], nested_def.fields.get(start_key[1])),
                            (end_key[1], nested_def.fields.get(end_key[1]))):
            key = (tid, prop)
            if key not in state.fields or (isinstance(state.fields[key], tuple) and state.fields[key][0] == "unknown"):
                if type_ is None:
                    return
                plain = type_[:-1] if type_.endswith("?") else type_
                try:
                    state.fields[key] = self._make_unknown_for_type(
                        state, plain, f"{self._thing_label(state, tid)}'s {prop}", source="field"
                    )
                except _CantTell:
                    return
        passage = state.fields.get(passage_key)
        start = state.fields.get(start_key)
        end = state.fields.get(end_key)
        if not (isinstance(passage, tuple) and passage[0] == "sym"
                and isinstance(start, tuple) and start[0] == "rat"
                and isinstance(end, tuple) and end[0] == "rat"):
            return
        try:
            source_len = self._str_len_term(state, source_value)
            passage_len = self._str_len_term(state, passage)
        except _CantTell:
            return
        state.add_lin(passage_len, ">=", Fraction(1))
        state.add_lin(start[1], ">=", Fraction(1))
        state.add_lin(end[1], "<=", source_len)
        state.add_lin(start[1], "<=", end[1])

    def _apply_grounded_value_fact(self, target, state, answer_val=None):
        if not isinstance(target, SField):
            return
        if target.prop != "value":
            return
        if not (isinstance(target.type_, str) and target.type_.endswith("?")):
            return
        try:
            owner = self._eval_one_val(target.target, state)
        except _CantTell:
            return
        if isinstance(owner, tuple) and owner[0] == "thing":
            self._grounded_value_evidence(state, owner[1])

    @staticmethod
    def _forget_recognition_thresholds(state, slot):
        state.recognition_thresholds.pop(slot, None)
        for result_slot, (likelihood_slot, _threshold) in list(state.recognition_thresholds.items()):
            if likelihood_slot == slot:
                state.recognition_thresholds.pop(result_slot, None)

    @staticmethod
    def _forget_grounded_evidence(state, tid=None):
        for key in list(state.grounded_evidence):
            if tid is None or key[0] == tid:
                state.grounded_evidence.pop(key, None)

    def _alloc_coll(self, state, info):
        self._coll_seq += 1
        cid = f"coll#{self._coll_seq}"
        state.colls[cid] = info
        return ("coll", cid)

    def _written_set(self, state, type_, values):
        known = tuple(v for v in values if not (isinstance(v, tuple) and v[0] == "unknown"))
        exact = len(known) == len(values)
        if exact and all(v[0] == "lit" or (v[0] == "rat" and v[1].is_const()) for v in known):
            distinct = {("lit", v[1]) if v[0] == "lit" else ("rat", v[1].const): v for v in reversed(known)}
            members = tuple(reversed(distinct.values()))
            return CollInfo("set", type_, LinTerm.num(len(members)), members, exact_members=True)
        length = self._length_between(state, 1, LinTerm.num(len(values)), "the number of items in the set")
        return CollInfo("set", type_, length, known, exact_members=exact)

    def _length_between(self, state, low, high, label):
        length = LinTerm.var(state.fresh_var("rat", "number", label, source="coll", whole=True))
        state.add_lin(length, ">=", Fraction(low))
        if high is not None:
            state.add_lin(length, "<=", high)
        return length

    def _permuted_copy(self, state, source_id, type_=None, order=()):
        source = state.colls[source_id]
        if type_ is not None:
            source = replace(source, kind="list", type_=type_)
        result = self._alloc_coll(state, replace(source, permutation_group=(), order=order))
        group = tuple(dict.fromkeys((*(source.permutation_group or (source_id,)), result[1])))
        for peer_id in group:
            if peer_id in state.colls:
                state.colls[peer_id] = replace(state.colls[peer_id], permutation_group=group)
        return result

    def _check_order_keys(self, keys, state):
        if all(stored for _, _, stored in keys):
            return
        self._record_failure("unknown", state, None, "I can't tell whether working out what to order by can fail")
        if self.active_fail_bucket is not None:
            self.active_fail_bucket.append(state.copy())

    def _split_open_interval(self, state, value, cond, threshold, opposite, truth):
        """The states where a claim about an interval with unknown ends is true, or false."""
        always = cond.mode == "always"
        all_meet = state.copy()
        all_meet.add_lin(value, cond.op, threshold)
        none_meet = state.copy()
        none_meet.add_lin(value, opposite, threshold)
        some_can, some_cannot = all_meet.can_hold(), none_meet.can_hold()
        if not some_can or not some_cannot:
            return [state] if some_can == truth else []
        if state.approx_used or not all(
                state.metas[vid].source == "interval" or state.metas[vid].type_.startswith("interval of ")
                for vid in value.coeffs):
            raise _CantTell("this interval depends on something that isn't known exactly", cond.line)
        if truth == always:
            return [all_meet if always else none_meet]
        undecided = state.copy()
        undecided.approx_used = True
        return [undecided]

    def _assume_every_item(self, cond, body, cid, state, answer_val):
        """The states where every item of a list that can't be written out meets a condition."""
        known = state.copy()
        fact = self._item_fact(known, cond.var_slot, body)
        if fact.reads_world:
            raise _CantTell("I can't follow every item in that collection yet")
        known.approx_used = True
        members = []
        for peer in known.colls[cid].permutation_group or (cid,):
            if peer in known.colls:
                info = known.colls[peer]
                members.extend(info.known_in)
                known.colls[peer] = replace(info, item_facts=(*info.item_facts, fact))
        states = [known]
        for value in members:
            states = self._assume_item_facts(states, (fact,), value, answer_val)
        return states

    def _split_is_ordered(self, cond, truth, state, answer_val):
        out = []
        for branch, target in self._eval_expr_branches(cond.target, state, answer_val):
            info = branch.colls.get(target[1]) if isinstance(target, tuple) and target[0] == "coll" else None
            ordered = info is not None and (
                info.order[:len(cond.keys)] == cond.keys or self._provably_holds_lin(branch, info.len_term, "<=", Fraction(1))
            )
            if not ordered:
                raise _CantTell("I can't follow the order of that list yet")
            if truth:
                out.append(branch)
        return out

    def _exact_each_values(self, expr, info, state):
        if info is None or not info.exact_members or len(info.known_in) > MAX_FINITE_QUANTIFIER_ITEMS:
            return None
        paths = [(state, ())]
        for item in info.known_in:
            following = []
            for path, values in paths:
                start = path.copy()
                start.env[expr.var_slot] = item
                passed = [start] if expr.cond is None else self._split_cond(expr.cond, True, start)
                for branch in passed:
                    for worked, value in self._eval_expr_branches(expr.body, branch):
                        following.append((worked, (*values, value)))
                if expr.cond is not None:
                    following.extend((skipped, values) for skipped in self._split_cond(expr.cond, False, start.copy()))
            if len(following) > MAX_FINITE_QUANTIFIER_ITEMS:
                return None
            paths = following
        for path, _ in paths:
            path.env.pop(expr.var_slot, None)
        return paths

    def _gathered(self, expr, state, values):
        if expr.form == "list":
            return self._alloc_coll(state, CollInfo("list", expr.type_, LinTerm.num(len(values)), values, exact_members=True))
        if expr.form == "set":
            if not values:
                return self._alloc_coll(state, CollInfo("set", expr.type_, LinTerm.num(0), exact_members=True))
            return self._alloc_coll(state, self._written_set(state, expr.type_, values))
        terms = [self._to_lin(value) for value in values]
        if any(term is None for term in terms) or is_approximate(expr.type_):
            raise _CantTell("the values that are combined are not exact numbers", expr.line)
        result = LinTerm.num(int(expr.form == "product"))
        for term in terms:
            if expr.form == "total":
                result = result + term
            elif term.is_const():
                result = result.scale(term.const)
            elif result.is_const():
                result = term.scale(result.const)
            else:
                raise _CantTell("the product of several unknown values can't be followed yet", expr.line)
        return ("rat", result)

    def _eval_each_value(self, expr, state, answer_val=None):
        out = []
        for start, source in self._eval_expr_branches(expr.source, state, answer_val):
            info = start.colls.get(source[1]) if isinstance(source, tuple) and source[0] == "coll" else None
            self._check_item_failures(expr, expr.item_type, info, start)
            recording, bucket = self.fail_record, self.active_fail_bucket
            self.fail_record = self.active_fail_bucket = None
            try:
                exact = self._exact_each_values(expr, info, start)
                if exact is not None:
                    out.extend((path, self._gathered(expr, path, values)) for path, values in exact)
                    continue
            except _CantTell:
                pass
            finally:
                self.fail_record, self.active_fail_bucket = recording, bucket
            out.append(self._unknown_each_value(expr, info, start.copy()))
        return out

    def _unknown_each_value(self, expr, info, state):
        if expr.form in ("total", "product"):
            return state, self._make_unknown_for_type(state, expr.type_, f"the {expr.form}", source="var")
        source_length = info.len_term if info is not None else None
        if expr.form == "list" and expr.cond is None and source_length is not None:
            length = source_length
        else:
            some = expr.cond is None and info is not None and self._provably_holds_lin(state, source_length, ">=", Fraction(1))
            length = self._length_between(state, int(some), source_length, f"the number of items in the {expr.form}")
        facts = ()
        if isinstance(expr.body, SVar) and expr.body.slot == expr.var_slot:
            facts = info.item_facts if info is not None else ()
            if expr.cond is not None:
                facts += (self._item_fact(state, expr.var_slot, expr.cond),)
        return state, self._alloc_coll(state, CollInfo(expr.form, expr.type_, length, item_facts=facts))

    def _item_fact(self, state, slot, cond):
        nodes = tuple(_sym_nodes(cond))
        bound = {slot}
        for node in nodes:
            bound.update(getattr(node, name) for name in ("var_slot", "left_slot", "right_slot") if hasattr(node, name))
        bindings = {}
        for node in nodes:
            if isinstance(node, SVar) and node.slot not in bound and node.slot not in bindings:
                try:
                    bindings[node.slot] = self._eval_one_val(node, state)
                except _CantTell as cant:
                    bindings[node.slot] = ("unknown", cant.reason)
        return ItemFact(
            slot, cond, tuple(bindings.items()),
            reads_fields=any(isinstance(node, SField) for node in nodes),
            reads_world=any(not isinstance(node, (*LASTING_NODES, SField)) for node in nodes),
        )

    def _unknown_item(self, state, item_type):
        value = self._make_unknown_for_type(state, item_type, "an item", source="var")
        if value[0] == "thing":
            self._assume_rules_for_thing(state, value[1])
        return value

    def _assume_item_facts(self, states, facts, value, answer_val=None):
        for fact in facts:
            kept = []
            for state in states:
                kept.extend(self._split_with_bindings(
                    fact.cond, state, dict(fact.bindings) | {fact.slot: value}, answer_val,
                ))
            states = kept
        return states

    def _split_with_bindings(self, cond, state, bindings, answer_val=None):
        inner = state.copy()
        saved = {slot: inner.env.get(slot, _MISSING) for slot in bindings}
        inner.env.update(bindings)
        out = self._split_cond(cond, True, inner, answer_val)
        for result in out:
            for slot, value in saved.items():
                if value is _MISSING:
                    result.env.pop(slot, None)
                else:
                    result.env[slot] = value
        return out

    def _check_item_failures(self, expr, item_type, source_info, state):
        if self.fail_record is None and self.active_fail_bucket is None:
            return
        probes = []
        try:
            if source_info is not None and source_info.exact_members and len(source_info.known_in) <= MAX_FINITE_QUANTIFIER_ITEMS:
                probes = [state.copy() for _ in source_info.known_in]
                for probe, value in zip(probes, source_info.known_in):
                    probe.env[expr.var_slot] = value
            else:
                probe = state.copy()
                if source_info is not None:
                    probe.add_lin(source_info.len_term, ">=", Fraction(1))
                value = self._unknown_item(probe, item_type)
                probes = self._assume_item_facts([probe], source_info.item_facts if source_info is not None else (), value)
                for probe in probes:
                    probe.env[expr.var_slot] = value
        except _CantTell:
            pass
        else:
            probes = [probe for probe in probes if probe.can_hold()]
            if not probes:
                return
        if expr.cond is not None:
            try:
                probes = [passed for probe in probes for passed in self._split_cond(expr.cond, True, probe.copy())]
            except _CantTell:
                self._record_item_doubt(expr.cond, state, expr.line, probes)
        body = getattr(expr, "body", None)
        if body is not None:
            try:
                for probe in probes:
                    self._eval_expr_branches(body, probe.copy())
            except _CantTell:
                self._record_item_doubt(body, state, expr.line, probes)

    def _cannot_divide_by_zero(self, divisor, probes):
        for probe in probes:
            try:
                term = self._to_lin(self._eval_one_val(divisor, probe.copy()))
            except _CantTell:
                return False
            if term is None or not (self._provably_holds_lin(probe, term, ">", Fraction(0))
                                    or self._provably_holds_lin(probe, term, "<", Fraction(0))):
                return False
        return bool(probes)

    def _record_item_doubt(self, cond, state, line, probes=()):
        if all(
            isinstance(node, TOTAL_NODES)
            and (getattr(node, "op", None) not in ("/", "%") or self._cannot_divide_by_zero(node.right, probes))
            for node in _sym_nodes(cond)
        ):
            return
        self._record_failure("unknown", state, line, "I can't tell whether working something out for each item can fail")
        if self.active_fail_bucket is not None:
            self.active_fail_bucket.append(state.copy())

    def _change_reach(self, step):
        step = _followable(step)
        if isinstance(step, (SSeq, SAtomic, SIf, SNoop, SPromise, SLoopCtrl, SReturn, SFail, SPause)):
            return "nothing"
        if isinstance(step, SLoop):
            return self._widest_change(step.body)
        if isinstance(step, (SAssign, SAugAssign)) and step.target_kind == "var":
            if step.target not in self.compiler.globals.names:
                return "nothing"
            if not self.compiler.reaction_effects and not self.has_settled_or_keeps:
                return "variables"
        return "everything"

    def _widest_change(self, steps):
        reach = "nothing"
        for step in steps:
            found = self._change_reach(step)
            if isinstance(step, SIf):
                found = self._widest_change([part for _, body in step.branches for part in body] + list(step.else_steps))
            elif isinstance(step, SSeq):
                found = self._widest_change(step.steps)
            elif isinstance(step, SAtomic):
                found = self._widest_change(step.body)
            if found == "everything":
                return found
            if found != "nothing":
                reach = found
        return reach

    def _drop_changed_item_facts(self, states, step):
        reach = self._change_reach(step)
        if reach == "nothing":
            return
        for state in states:
            if reach == "everything":
                state.pair_rules = tuple(rule for rule in state.pair_rules if not rule.reads_fields)
            for cid, info in state.colls.items():
                kept = tuple(f for f in info.item_facts
                             if not (f.reads_world or f.reads_fields and reach == "everything"))
                order = info.order
                if any(name is not None and (reach == "everything" or not stored) for name, _, stored in order):
                    order = ()
                if len(kept) != len(info.item_facts) or order != info.order:
                    state.colls[cid] = replace(info, item_facts=kept, order=order)

    def _loop_items(self, step, state):
        if step.kind != "each" or step.source is None:
            return None
        try:
            value = self._eval_one_val(step.source, state)
        except _CantTell:
            return None
        return state.colls.get(value[1]) if isinstance(value, tuple) and value[0] == "coll" else None

    def _still_chosen(self, step):
        """What was asked of the things of a loop, as far as it is still so of each when its round begins.

        Each comes round once, so a round that changes only its own thing leaves the later ones as they were.
        """
        chosen = detail_of(step).get("chosen", ())
        if not chosen:
            return ()
        slots, fields, adjs, _, _ = self._modified_in(step.body)
        _, others_fields, others_adjs, opaque, _ = self._modified_in(step.body, own=step.item_slot)
        if opaque or step.item_slot in slots:
            return ()
        return tuple(ItemFact(slot, cond) for slot, cond in chosen if cond is not None and self._is_untouched(
            cond, slot, slots, (fields, adjs), (others_fields, others_adjs)))

    def _is_untouched(self, cond, own, slots, changed, changed_elsewhere):
        """Does a condition read nothing that changes, apart from what each round changes of its own thing?"""
        for node in _sym_nodes(cond):
            if isinstance(node, (SField, SAdj)):
                mine = isinstance(node.target, SVar) and node.target.slot == own
                fields, adjs = changed_elsewhere if mine else changed
            if isinstance(node, SField):
                if node.prop in fields or "*" in fields:
                    return False
            elif isinstance(node, SAdj):
                K = self.compiler.kinds.get(node.kind)
                adj = _meaning(K.adjectives, node.adj) if K is not None else None
                if adj is None or node.adj in adjs or "*" in adjs:
                    return False
                if not adj.stored and (getattr(adj, "sym", None) is None or not self._is_untouched(
                        adj.sym, getattr(adj, "owner_kind", None) or node.kind, slots,
                        changed, changed_elsewhere if mine else changed)):
                    return False
            elif not isinstance(node, LASTING_NODES) or isinstance(node, SVar) and node.slot in slots:
                return False
        return True

    def _bind_loop_item(self, step, info, state, facts=()):
        if info is None and not facts:
            return [state]
        try:
            kind = info.type_.split(" of ", 1)[1] if info is not None else detail_of(step)["item_kind"]
            value = self._unknown_item(state, kind)
            if info is not None:
                state.add_lin(info.len_term, ">=", Fraction(1))
                facts = (*info.item_facts, *facts)
            states = self._assume_item_facts([state.copy()], facts, value)
        except _CantTell:
            return [state]
        for bound in states:
            bound.env[step.item_slot] = value
        return states

    def _prove_loop_from_item_facts(self, step, states, return_bucket, loop_stack, fail_bucket):
        starts = [state.copy() for state in states]
        infos = [self._loop_items(step, state) for state in starts]
        if not infos or not all(info is not None and info.item_facts for info in infos):
            return None
        if any(kind for kind in self._scan_unproved_loop(step.body, [ctx["id"] for ctx in loop_stack])[4]):
            return None
        results, failures = self.results, self.fail_record
        self.results, self.fail_record = [], None if failures is None else []
        returned = None if return_bucket is None else []
        failed = None if fail_bucket is None else []
        try:
            out = self._exec_checked_loop(step, starts, returned, loop_stack, failed)
            proved = not self.fail_record and all(result.status == "holds" for result in self.results)
            found = self.results
        except _CantTell:
            proved = False
        finally:
            self.results, self.fail_record = results, failures
        if not proved:
            return None
        results.extend(found)
        if returned:
            return_bucket.extend(returned)
        if failed:
            fail_bucket.extend(failed)
        return out

    def _provably_holds_lin(self, state, term, op, rhs):
        inv = {"<=": ">", "<": ">=", ">=": "<", ">": "<="}[op]
        test = state.copy()
        test.add_lin(term, inv, rhs)
        return not test.can_hold()

    def _provably_eq_vals(self, state, a, b):
        if a == b and isinstance(a, tuple) and a[0] in ("lit", "sym", "thing", "coll", "tagged", "date"):
            return True
        if isinstance(a, tuple) and isinstance(b, tuple) and a[0] == "rat" and b[0] == "rat":
            diff = a[1] - b[1]
            if diff.is_const():
                return diff.const == 0
            st1 = state.copy()
            st1.add_lin(a[1], "<", b[1])
            if st1.can_hold():
                return False
            st2 = state.copy()
            st2.add_lin(a[1], ">", b[1])
            return not st2.can_hold()
        try:
            return len(self._split_val_cmp(state.copy(), "!=", a, b, None)) == 0
        except _CantTell:
            return False

    def _provably_neq_vals(self, state, a, b):
        if isinstance(a, tuple) and isinstance(b, tuple):
            if a[0] == "lit" and b[0] == "lit":
                return a[1] != b[1]
            if a[0] == "rat" and b[0] == "rat":
                diff = a[1] - b[1]
                if diff.is_const():
                    return diff.const != 0
                st = state.copy()
                st.add_lin(a[1], "==", b[1])
                return not st.can_hold()
        try:
            return len(self._split_val_cmp(state.copy(), "==", a, b, None)) == 0
        except _CantTell:
            return False

    def _term_bounds(self, state, term):
        if term.is_const():
            return term.const, False, term.const, False
        var_lo = {}
        var_hi = {}
        for lterm, op, rhs in state.lin:
            diff = lterm - (rhs if isinstance(rhs, LinTerm) else LinTerm.num(rhs))
            if len(diff.coeffs) != 1:
                continue
            (vid, coeff), = diff.coeffs.items()
            bound = -diff.const / coeff
            eff_op = op
            if coeff < 0:
                eff_op = {"<=": ">=", "<": ">", ">=": "<=", ">": "<", "==": "=="}[op]
            if eff_op in (">=", ">", "=="):
                strict = eff_op == ">"
                cur = var_lo.get(vid)
                if cur is None or bound > cur[0] or (bound == cur[0] and strict and not cur[1]):
                    var_lo[vid] = (bound, strict)
            if eff_op in ("<=", "<", "=="):
                strict = eff_op == "<"
                cur = var_hi.get(vid)
                if cur is None or bound < cur[0] or (bound == cur[0] and strict and not cur[1]):
                    var_hi[vid] = (bound, strict)
        lo, lo_s = term.const, False
        hi, hi_s = term.const, False
        lo_ok = True
        hi_ok = True
        for vid, coeff in term.coeffs.items():
            if coeff > 0:
                b_lo = var_lo.get(vid)
                b_hi = var_hi.get(vid)
            else:
                b_lo = var_hi.get(vid)
                b_hi = var_lo.get(vid)
            if b_lo is None:
                lo_ok = False
            elif lo_ok:
                lo = lo + coeff * b_lo[0]
                lo_s = lo_s or b_lo[1]
            if b_hi is None:
                hi_ok = False
            elif hi_ok:
                hi = hi + coeff * b_hi[0]
                hi_s = hi_s or b_hi[1]
        if not lo_ok:
            lo, lo_s = None, False
        if not hi_ok:
            hi, hi_s = None, False
        for probe in (Fraction(0), Fraction(1)):
            if lo is None or probe > lo or (probe == lo and not lo_s):
                if self._provably_holds_lin(state, term, ">", probe):
                    lo, lo_s = probe, True
                elif (lo is None or probe > lo) and self._provably_holds_lin(state, term, ">=", probe):
                    lo, lo_s = probe, False
            if hi is None or probe < hi or (probe == hi and not hi_s):
                if self._provably_holds_lin(state, term, "<", probe):
                    hi, hi_s = probe, True
                elif (hi is None or probe < hi) and self._provably_holds_lin(state, term, "<=", probe):
                    hi, hi_s = probe, False
        return lo, lo_s, hi, hi_s

    @staticmethod
    def _is_structural_subpart(state, child_val, parent_val):
        if not (isinstance(child_val, tuple) and isinstance(parent_val, tuple)):
            return False
        if child_val[0] not in ("tagged", "thing") or parent_val[0] not in ("tagged", "thing"):
            return False
        cur = child_val[1]
        target = parent_val[1]
        seen = set()
        while cur in state.structural_parents and cur not in seen:
            seen.add(cur)
            cur = state.structural_parents[cur]
            if cur == target:
                return True
        return False

    def _is_mutually_recursive(self, owner):
        graph = {}
        for caller, callee, _, _ in getattr(self.compiler, "call_edges", ()):
            if caller is not None and callee is not None:
                graph.setdefault(id(caller), set()).add(id(callee))
        for p in getattr(self.compiler, "all_procs", lambda: ())():
            for cw, _ in getattr(p, "called_workouts", ()):
                graph.setdefault(id(p), set()).add(id(cw))
        for w in getattr(self.compiler, "workouts", {}).values():
            for cw, _ in getattr(w, "called_workouts", ()):
                graph.setdefault(id(w), set()).add(id(cw))
        oid = id(owner)
        first_hop = [n for n in graph.get(oid, ()) if n != oid]
        visited = set(first_hop)
        queue = list(first_hop)
        while queue:
            cur = queue.pop(0)
            if cur == oid:
                return True
            for nxt in graph.get(cur, ()):
                if nxt == oid:
                    return True
                if nxt not in visited:
                    visited.add(nxt)
                    queue.append(nxt)
        return False

    def _check_recursive_call(self, callee, arg_vals, cst, call_line):
        if self.active_dec is None:
            return
        owner, dec_line, dec_sym, dec_role, entry_info, records = self.active_dec
        if getattr(callee, "is_contract_stub", False):
            records.append(("unknown", call_line, "an indirect call through a contract could call back recursively"))
            return
        if callee is not owner:
            return
        if dec_role is not None:
            ridx = next((i for i, p in enumerate(owner.params) if p.name == dec_role), None)
            if ridx is None or ridx >= len(arg_vals):
                records.append(("unknown", call_line, "the recursive argument could not be matched"))
                return
            entry_val = cst.old_env.get(dec_role)
            if entry_val is None:
                entry_val = entry_info.get("role_val")
            if self._is_structural_subpart(cst, arg_vals[ridx], entry_val):
                records.append(("holds", call_line, "holds"))
            else:
                records.append(("fails", call_line, f'the recursive call on line {call_line.number} does not pass a smaller part of "{dec_role}"', cst.copy()))
            return
        entry_term = entry_info.get("term")
        if entry_term is None or dec_sym is None:
            records.append(("unknown", call_line, "the termination measure could not be followed"))
            return
        tmp = cst.copy()
        for param, aval in zip(owner.params, arg_vals):
            tmp.env[param.name] = aval
        try:
            call_pairs = self._eval_expr_branches(dec_sym, tmp)
        except _CantTell as cant:
            records.append(("unknown", call_line, cant.reason))
            return
        for c_st, c_val in call_pairs:
            if not (isinstance(c_val, tuple) and c_val[0] == "rat"):
                records.append(("unknown", call_line, "the termination measure is not a number"))
                return
            call_term = c_val[1]
            neg_st = c_st.copy()
            neg_st.add_lin(entry_term, "<", Fraction(0))
            if neg_st.can_hold():
                records.append(("fails", call_line, f"the measure can be negative at the recursive call on line {call_line.number}", neg_st))
                return
            both_whole = self._is_whole_term(c_st, entry_term) and self._is_whole_term(c_st, call_term)
            bad_st = c_st.copy()
            if both_whole:
                bad_st.add_lin(call_term, ">=", entry_term)
            else:
                bad_st.add_lin(call_term, ">", entry_term - LinTerm.num(Fraction(1)))
            if bad_st.can_hold():
                if bad_st.approx_used:
                    records.append(("unknown", call_line, "the measure involves a product I cannot bound tightly enough"))
                else:
                    records.append(("fails", call_line, f"the recursive call on line {call_line.number} does not make the measure strictly smaller", bad_st))
                return
        records.append(("holds", call_line, "holds"))

    def _check_uniqueness_rules(self, state, tid, kind_name, prop, new_val, line, old_val=None, is_create=False, pre_state=None, fail_bucket=None):
        rules = getattr(self.compiler, "unique_rules", ())
        if not rules or kind_name is None:
            return
        matching = [r for r in rules if r.prop == prop and (
            self._is_subkind(kind_name, r.kind) or tid not in state.exact_things and self._is_subkind(r.kind, kind_name))]
        if not matching:
            return
        for rule in matching:
            self.rule_checked.setdefault(rule.text, True)
            if isinstance(new_val, tuple) and new_val == ("lit", None):
                continue
            if not is_create and old_val is not None and self._provably_eq_vals(state, old_val, new_val):
                continue
            if isinstance(new_val, tuple) and new_val[0] == "unknown":
                self._mark_unique_result(rule, "unknown", line, f'I can\'t tell whether this keeps "{rule.text}"', pre_state, fail_bucket)
                continue
            proved_absent = False
            for ak, ap, aval in state.absent_unique:
                if ap == rule.prop and self._is_subkind(rule.kind, ak) and self._provably_eq_vals(state, aval, new_val):
                    proved_absent = True
                    break
            if proved_absent:
                continue
            collision = None
            all_distinct = True
            for otid, ok in state.thing_kinds.items():
                if otid == tid:
                    continue
                if not (self._is_subkind(ok, rule.kind) or (otid not in state.exact_things and self._is_subkind(rule.kind, ok))):
                    continue
                oval = state.fields.get((otid, rule.prop))
                if oval is None:
                    if self.in_top_level and not self._is_kind_open(state, rule.kind):
                        continue
                    all_distinct = False
                    continue
                if oval == ("lit", None):
                    continue
                if self._provably_eq_vals(state, oval, new_val):
                    collision = otid
                    break
                if not self._provably_neq_vals(state, oval, new_val):
                    all_distinct = False
            if collision is not None:
                other_lbl = self._thing_label(state, collision)
                msg = f'This breaks "{rule.text}": {other_lbl} already has that {rule.prop}.'
                self._mark_unique_result(rule, "fails", line, msg, pre_state, fail_bucket)
                state.stopped = True
                continue
            if all_distinct and self.in_top_level and not self._is_kind_open(state, rule.kind):
                continue
            msg = f'I can\'t tell whether another {rule.kind} already has that {rule.prop} ("{rule.text}").'
            self._mark_unique_result(rule, "unknown", line, msg, pre_state, fail_bucket)

    def _mark_unique_result(self, rule, status, line, msg, pre_state, fail_bucket):
        self.rule_checked[rule.text] = False
        if status == "fails":
            self.rule_broken[rule.text] = True
        if fail_bucket is not None and pre_state is not None:
            fail_bucket.append(pre_state.copy())
        if self.fail_record is not None and pre_state is not None:
            self._record_failure(status, pre_state, line, msg, kind="broken rule")
        if status == "fails" or getattr(rule, "provably", False):
            self.results.append(ProofResult(
                status, line, msg,
                hint=f'Check "there is no {rule.kind} whose {rule.prop} is ..." or "no {rule.kind}\'s {rule.prop} is ..." before setting it.',
                rule_text=rule.text,
                teach="promise_rule",
                is_top_level=self.in_top_level,
            ))

    def _could_equal_vals(self, state, a, b):
        return not self._provably_neq_vals(state, a, b)

    def _dedup_states(self, states):
        if len(states) <= 1:
            return states
        seen = set()
        out = []
        for st in states:
            key = st.canonical_key()
            if key not in seen:
                seen.add(key)
                out.append(st)
        return out

    def _kind_rules(self, kind_key, which="rules"):
        rules = []
        cur = kind_key
        while cur is not None and cur in self.compiler.kinds:
            K = self.compiler.kinds[cur]
            rules.extend(getattr(K, which))
            cur = K.parent
        return rules

    def _rules_of_thing(self, state, tid, kind_key=None, which="rules"):
        """The rules a thing may have to keep: a thing known only by its kind may belong to any subkind."""
        kind_key = state.thing_kinds.get(tid) or kind_key
        rules = self._kind_rules(kind_key, which)
        if kind_key is not None and tid not in state.exact_things:
            for name, kind in self.compiler.kinds.items():
                if name != kind_key and self._is_subkind(name, kind_key):
                    rules.extend(getattr(kind, which))
        return rules

    def _is_subkind(self, sub, anc):
        if sub is None:
            return False
        line = self.kind_lines.get(sub)
        if line is None:
            line = self.kind_lines[sub] = self._kind_line(sub)
        return anc in line

    def _kind_line(self, kind):
        """A kind with every kind above it."""
        line = []
        while kind is not None:
            line.append(kind)
            K = self.compiler.kinds.get(kind)
            kind = K.parent if K is not None else None
        return frozenset(line)

    def _thing_label(self, state, tid):
        if tid in state.thing_labels:
            return state.thing_labels[tid]
        return tid

    def _apply_refinement_to_val(self, state, ref, val, label):
        if ref.whole and isinstance(val, tuple) and val[0] == "rat" and len(val[1].coeffs) == 1 and val[1].const == 0:
            vid, coeff = next(iter(val[1].coeffs.items()))
            if coeff == 1:
                state.whole_vids.add(vid)
        if ref.sym_fn is None:
            return
        slot = "\0ref_tmp"
        saved = state.env.get(slot, _MISSING)
        saved_type = state.var_types.get(slot, _MISSING)
        state.env[slot] = val
        state.var_types[slot] = ref.base_type
        try:
            cond = ref.sym_fn(SVar(slot, label, ref.base_type))
            if cond is not None:
                branches = self._split_cond(cond, True, state)
                if len(branches) == 1:
                    state._copy_from(branches[0])
        except _CantTell:
            pass
        finally:
            if saved is _MISSING:
                state.env.pop(slot, None)
            else:
                state.env[slot] = saved
            if saved_type is _MISSING:
                state.var_types.pop(slot, None)
            else:
                state.var_types[slot] = saved_type

    def _make_unknown_for_type(self, state, type_, label, source="", question="", subject="",
                               choices=(), scale=False, is_likelihood=False):
        opt = type_.endswith("?")
        plain = type_[:-1] if opt else type_
        refs = getattr(self.compiler, "refinements", None)
        if refs and plain in refs:
            ref = refs[plain]
            base_t = (ref.base_type + "?") if opt else ref.base_type
            val = self._make_unknown_for_type(
                state, base_t, label, source=source, question=question, subject=subject,
                choices=choices, scale=scale, is_likelihood=is_likelihood,
            )
            if not limit_fresh(self, state, ref, val):
                self._apply_refinement_to_val(state, ref, val, label)
            return val
        if (plain in ("number", "money", "percent", "time", "real") or plain in self.compiler.currencies
                or isinstance(plain, str) and (plain.startswith("\0measure:") or is_approximate(plain))):
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            vid = state.fresh_var("rat", plain, label, source=source, question=question, subject=subject,
                                  choices=choices, scale=scale, is_likelihood=is_likelihood)
            if is_approximate(plain):
                largest = Fraction.from_float(float.fromhex("0x1.fffffffffffffp+1023"))
                term = LinTerm.var(vid)
                state.add_lin(term, ">=", -largest)
                state.add_lin(term, "<=", largest)
            return ("rat", LinTerm.var(vid))
        if plain.startswith("interval of "):
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            return ("rat", LinTerm.var(state.fresh_var("rat", plain, label, source=source)))
        if plain == "date":
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            vid = state.fresh_var("rat", "date", label, source=source, question=question, subject=subject,
                                  whole=True)
            term = LinTerm.var(vid)
            state.add_lin(term, ">=", Fraction(date.min.toordinal()))
            state.add_lin(term, "<=", Fraction(date.max.toordinal()))
            return ("date", term)
        if plain == "yes or no":
            dom = (True, False, None) if opt else (True, False)
            vid = state.fresh_var("bool", plain, label, domain=dom, source=source, question=question, subject=subject)
            return ("sym", vid)
        if plain in self.compiler.choice_sets:
            cset = self.compiler.choice_sets[plain]
            cdisplays = tuple(cset.displays)
            dom = cdisplays + (None,) if opt else cdisplays
            vid = state.fresh_var("choice", plain, label, domain=dom, source=source, question=question,
                                  subject=subject, choices=cdisplays, scale=scale)
            if getattr(cset, "payloads", None) and any(cset.payloads.values()):
                self._tag_seq += 1
                tid = f"tag#{self._tag_seq}"
                state.thing_labels[tid] = label
                return ("tagged", tid, ("sym", vid), plain)
            return ("sym", vid)
        if plain == "text":
            vid = state.fresh_var("text", plain, label, source=source, question=question, subject=subject)
            if not opt:
                state.nonnull_vids.add(vid)
            return ("sym", vid)
        if plain.startswith("list of ") or plain.startswith("set of ") or plain.startswith("map from "):
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            ckind = "list" if plain.startswith("list of ") else ("set" if plain.startswith("set of ") else "map")
            noun = "entries" if ckind == "map" else "items"
            lvid = state.fresh_var("rat", "number", f"the number of {noun} in {label}", source=source or "var", whole=True)
            lterm = LinTerm.var(lvid)
            state.add_lin(lterm, ">=", Fraction(0))
            return self._alloc_coll(state, CollInfo(ckind, plain, lterm))
        if plain in self.compiler.kinds:
            if opt:
                raise _CantTell(f'"{label}" may be nothing')
            tid = f"thing#{state.next_thing}"
            state.next_thing += 1
            state.thing_kinds[tid] = plain
            state.thing_labels[tid] = label
            return ("thing", tid)
        if plain in self.compiler.contracts or plain.startswith("\0verb:"):
            vid = state.fresh_var("opaque", plain, label, source=source)
            return ("sym", vid)
        raise _CantTell(f'"{label}" is {plain}, which promises don\'t cover yet')

    def _check_nested_workouts(self, expr, state):
        if expr is None:
            return
        if isinstance(expr, SWorkout):
            for arg in expr.args:
                self._check_nested_workouts(arg, state)
            if self.fail_record is not None and getattr(expr.workout, "never_fails_line", None) is None:
                self._record_failure(
                    "fails", state, expr.line,
                    f'"the {expr.workout.name}" does not promise that it never fails',
                )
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
        elif isinstance(expr, SKnowledgeValue):
            self._check_nested_workouts(expr.value, state)
        elif isinstance(expr, SKnowledgeCheck):
            self._check_nested_workouts(expr.value, state)
            self._check_nested_workouts(expr.expected, state)
        elif isinstance(expr, SUnknown):
            for sub in expr.nested:
                self._check_nested_workouts(sub, state)
        elif isinstance(expr, (SBin, SCmp, STextTest, SMinMax, SOrElse)):
            self._check_nested_workouts(expr.left, state)
            self._check_nested_workouts(expr.right, state)
        elif isinstance(expr, (SNeg, SAbs, SRealCall, SRealRound, SReadAs, SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SStrLen, SStrTrim, SRound, SMustSucceed)):
            sub = getattr(expr, "inner", getattr(expr, "target", getattr(expr, "expr", None)))
            self._check_nested_workouts(sub, state)
        elif isinstance(expr, SFilter):
            self._check_nested_workouts(expr.source, state)
            self._record_item_doubt(expr.cond, state, expr.line)
        elif isinstance(expr, SOrdered):
            self._check_nested_workouts(expr.source, state)
            self._check_order_keys(expr.keys, state)
        elif isinstance(expr, SIsOrdered):
            self._check_nested_workouts(expr.target, state)
            self._check_order_keys(expr.keys, state)
        elif isinstance(expr, SEachValue):
            self._check_nested_workouts(expr.source, state)
            self._record_item_doubt((expr.cond, expr.body), state, expr.line)
        elif isinstance(expr, SField):
            self._check_nested_workouts(expr.target, state)
        elif isinstance(expr, SWhether):
            self._check_nested_workouts(expr.cond, state)
        elif isinstance(expr, SIntervalRange):
            self._check_nested_workouts(expr.low, state)
            self._check_nested_workouts(expr.high, state)
        elif isinstance(expr, SIntervalCondition):
            self._check_nested_workouts(expr.value, state)
            self._check_nested_workouts(expr.threshold, state)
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
        elif isinstance(expr, SCond):
            self._check_nested_workouts(expr.cond, state)
            self._check_nested_workouts(expr.then_expr, state)
            self._check_nested_workouts(expr.else_expr, state)
        elif isinstance(expr, STagged):
            for _, fsym, _ in expr.fields:
                self._check_nested_workouts(fsym, state)
        elif isinstance(expr, (SListLit, SSetLit)):
            for it in expr.items:
                self._check_nested_workouts(it, state)
        elif isinstance(expr, POSITION_NODES):
            for part in expr.parts():
                self._check_nested_workouts(part, state)
        elif isinstance(expr, SInColl):
            self._check_nested_workouts(expr.needle, state)
            self._check_nested_workouts(expr.container, state)
        elif isinstance(expr, SMapGet):
            self._check_nested_workouts(expr.mapping, state)
            self._check_nested_workouts(expr.key, state)
        elif isinstance(expr, SCollUpdate):
            self._check_nested_workouts(expr.target, state)
            self._check_nested_workouts(expr.arg1, state)
            self._check_nested_workouts(expr.arg2, state)
        elif isinstance(expr, SStrSlice):
            self._check_nested_workouts(expr.expr, state)
            self._check_nested_workouts(expr.start, state)
            self._check_nested_workouts(expr.end, state)
        elif isinstance(expr, SStrFirstLast):
            self._check_nested_workouts(expr.count, state)
            self._check_nested_workouts(expr.expr, state)
        elif isinstance(expr, SRowOf):
            for key in expr.keys:
                self._check_nested_workouts(key, state)
        elif isinstance(expr, SStrConcat):
            for psym, _ in expr.parts:
                self._check_nested_workouts(psym, state)

    def _record_expr_cant_tell(self, expr, state, line, cant, noun="value"):
        if self.fail_record is None or cant.nonfailing or isinstance(expr, SVar):
            return
        self._record_failure(
            "unknown", state, cant.line or line,
            f"I can't tell whether this {noun} can fail: {cant.reason}",
        )

    def _check_expr_failures(self, expr, state, line=None):
        if self.fail_record is None:
            return
        if expr is None:
            self._record_failure("unknown", state, line, "I can't tell whether this value can fail")
            return
        try:
            self._eval_expr_branches(expr, state.copy())
        except _CantTell as cant:
            self._check_nested_workouts(expr, state)
            self._record_expr_cant_tell(expr, state, line, cant)

    def _eval_one_val(self, expr, state, answer_val=None):
        pairs = self._eval_expr_branches(expr, state, answer_val)
        if not pairs:
            raise _CantTell("no case can reach this value")
        if len(pairs) > 1:
            raise _CantTell("this value splits into several cases here")
        st, val = pairs[0]
        state._copy_from(st)
        return val

    def _eval_expr_branches(self, expr, state, answer_val=None):
        if isinstance(expr, SItemAt):
            return eval_item(self, expr, state, answer_val)
        if isinstance(expr, SCollFirst):
            if expr.target is None:
                raise _CantTell("the source list of the first item is not represented", expr.line)
            if expr.item_type.endswith("?") or expr.item_type == "nothing":
                raise _CantTell("a list item may itself be nothing", expr.line)
            out = []
            for nst, source in self._eval_expr_branches(expr.target, state, answer_val):
                if not (isinstance(source, tuple) and source[0] == "coll" and source[1] in nst.colls):
                    raise _CantTell("the source list of the first item is not exact", expr.line)
                length = nst.colls[source[1]].len_term
                if not isinstance(length, LinTerm) or not length.is_const():
                    raise _CantTell("the exact number of items is not known", expr.line)
                if length.const == 0:
                    out.append((nst, ("lit", None)))
                    continue
                if length.const < 0:
                    raise _CantTell("the source list has an impossible negative length", expr.line)
                out.append((nst, ("list_item", source[1], expr.item_type)))
            return out
        if isinstance(expr, SKnowledgeValue):
            if expr.tag == "known":
                out = []
                for st, value in self._eval_expr_branches(expr.value, state, answer_val):
                    if isinstance(value, tuple) and value[0] == "unknown":
                        raise _CantTell(value[1])
                    out.append((st, ("knowledge", "known", value, expr.ttl)))
                return out
            return [(state, ("knowledge", expr.tag, None, None))]
        if isinstance(expr, SKnowledgeCheck):
            out = []
            for st, value in self._eval_expr_branches(expr.value, state, answer_val):
                if not (isinstance(value, tuple) and value[0] == "knowledge"):
                    raise _CantTell("the knowledge state is not represented exactly")
                _, tag, payload, ttl = value
                actual = "stale" if tag == "known" and ttl is not None and ttl <= 0 else tag
                if expr.assumption:
                    if actual in ("unknown", "stale"):
                        answer = True
                        expected_states = [(st, None)]
                    elif actual != "known":
                        answer = False
                        expected_states = [(st, None)]
                    else:
                        expected_states = []
                        if expr.expected is None:
                            raise _CantTell("the assumed value is not represented exactly")
                        for nst, expected in self._eval_expr_branches(expr.expected, st, answer_val):
                            for equal in self._split_val_cmp(nst.copy(), "==", payload, expected, answer_val):
                                expected_states.append((equal, True))
                            for different in self._split_val_cmp(nst.copy(), "!=", payload, expected, answer_val):
                                expected_states.append((different, False))
                        for nst, answer in expected_states:
                            out.append((nst, ("lit", not answer if expr.negated else answer)))
                        continue
                else:
                    if expr.wanted in ("known", "current") and actual == "unknown":
                        raise _CantTell("unknown knowledge is not affirmative evidence of currentness")
                    answer = actual in (("known", "current") if expr.wanted in ("known", "current") else (expr.wanted,))
                    if answer and expr.wanted in ("known", "current") and expr.expected is not None:
                        expected_states = []
                        for nst, expected in self._eval_expr_branches(expr.expected, st, answer_val):
                            for equal in self._split_val_cmp(nst.copy(), "==", payload, expected, answer_val):
                                expected_states.append((equal, True))
                            for different in self._split_val_cmp(nst.copy(), "!=", payload, expected, answer_val):
                                expected_states.append((different, False))
                        for nst, answer in expected_states:
                            out.append((nst, ("lit", not answer if expr.negated else answer)))
                        continue
                out.append((st, ("lit", not answer if expr.negated else answer)))
            return out
        if isinstance(expr, SAttributedValue):
            out = []
            for st1, speaker in self._eval_expr_branches(expr.speaker, state, answer_val):
                if not (isinstance(speaker, tuple) and speaker[0] == "thing"
                        and not str(speaker[1]).startswith("thing#")):
                    raise _CantTell("the attributed speaker identity is not exact")
                for st2, subject in self._eval_expr_branches(expr.subject, st1, answer_val):
                    if not (isinstance(subject, tuple) and subject[0] == "thing"
                            and not str(subject[1]).startswith("thing#")):
                        raise _CantTell("the attributed subject identity is not exact")
                    key = (speaker[1], subject[1], expr.member_kind, expr.member)
                    if expr.present:
                        if key in st2.perspective_beliefs:
                            value = ("lit", True)
                        elif st2.perspective_complete:
                            value = ("lit", False)
                        else:
                            raise _CantTell("the initial attributed accounts are not known")
                    elif key in st2.perspective_beliefs:
                        value = st2.perspective_beliefs[key]
                    elif st2.perspective_complete:
                        value = ("lit", None)
                    else:
                        raise _CantTell("the initial attributed accounts are not known")
                    if isinstance(value, tuple) and value[0] == "unknown":
                        raise _CantTell(value[1])
                    out.append((st2, value))
            return out
        if isinstance(expr, SSnapshotCapture):
            return [(state.copy(), ("snapshot-candidate", expr))]
        if isinstance(expr, SPatchValue):
            snap = state.patch_facts["snapshots"].get(expr.before_snapshot_slot)
            snap_id = snap[1] if snap is not None and snap[0] == expr.source_world_id else None
            return [(state.copy(), ("patch-candidate", expr, snap_id))]
        if isinstance(expr, SSnapshotRead):
            saved = state.patch_facts["snapshot_states"].get(expr.slot)
            projection = saved[1] if saved is not None else None
            if projection is None or expr.atom.section != "field" or expr.atom.owner is None:
                raise _CantTell("the frozen snapshot field is not represented in the proof state", expr.line)
            value = projection.get((expr.atom.owner, expr.atom.key))
            if value is None:
                raise _CantTell("the frozen snapshot field value is unknown", expr.line)
            return [(state, value)]
        if expr is None:
            raise _CantTell("I can't follow this value yet")
        if isinstance(expr, SOpaque):
            self._check_nested_workouts(expr, state)
            raise _CantTell(expr.reason, expr.line)
        if isinstance(expr, SUnknown):
            form, parts = detail_of(expr).get("exact", (None, None))
            if form == "rounded":
                return self._rounded_to_step(*parts, state, answer_val)
            self._check_nested_workouts(expr, state)
            raise _CantTell(expr.reason)
        if isinstance(expr, SIntervalRange):
            out = []
            inner_type = expr.type_[len("interval of "):]
            for st1, low in self._eval_expr_branches(expr.low, state, answer_val):
                for st2, high in self._eval_expr_branches(expr.high, st1, answer_val):
                    if low[0] != "rat" or high[0] != "rat":
                        raise _CantTell("interval bounds must be exact values the prover can follow", expr.line)
                    if self.fail_record is not None:
                        rev = st2.copy()
                        rev.add_lin(low[1], ">", high[1])
                        if rev.can_hold():
                            self._record_failure("fails", rev, expr.line, "the interval's lower end can be above its upper end")
                        elif not low[1].is_const() or not high[1].is_const():
                            raise _CantTell("interval bounds must be exact values the prover can follow", expr.line, nonfailing=True)
                    if not low[1].is_const() or not high[1].is_const():
                        raise _CantTell("interval bounds must be exact values the prover can follow", expr.line)
                    if low[1].const > high[1].const:
                        raise _CantTell("the interval's lower end is above its upper end", expr.line)
                    vid = st2.fresh_var("rat", inner_type, "a value in the interval", source="interval")
                    term = LinTerm.var(vid)
                    st2.add_lin(term, ">=", low[1].const)
                    st2.add_lin(term, "<=", high[1].const)
                    out.append((st2, ("rat", term)))
            return out
        if isinstance(expr, SConst):
            if expr.type_ in self.compiler.kinds and isinstance(expr.value, str):
                return [(state, ("thing", expr.value))]
            return [(state, sym_value(expr.value, self.compiler.base_prim(expr.type_)))]
        if isinstance(expr, STagged):
            combos = [(state, ())]
            for fname, fsym, ftype in expr.fields:
                nxt = []
                for cst, acc in combos:
                    if fsym is None:
                        nxt.append((cst, acc + ((fname, ("unknown", f'a value of "{fname}" can\'t be followed here')),)))
                    else:
                        try:
                            for nst, fval in self._eval_expr_branches(fsym, cst, answer_val):
                                nxt.append((nst, acc + ((fname, fval),)))
                        except _CantTell as cant:
                            self._check_nested_workouts(fsym, cst)
                            nxt.append((cst.copy(), acc + ((fname, ("unknown", cant.reason)),)))
                combos = nxt
            out = []
            for cst, fvals in combos:
                nst = cst.copy()
                self._tag_seq += 1
                tid = f"tag#{self._tag_seq}"
                nst.thing_labels[tid] = expr.variant
                for fname, fval in fvals:
                    nst.fields[(tid, fname)] = fval
                out.append((nst, ("tagged", tid, ("lit", expr.variant), expr.choice_set)))
            return out
        if isinstance(expr, SCond):
            out = []
            for tst in self._split_cond(expr.cond, True, state.copy(), answer_val):
                out.extend(self._eval_expr_branches(expr.then_expr, tst, answer_val))
            for fst in self._split_cond(expr.cond, False, state.copy(), answer_val):
                out.extend(self._eval_expr_branches(expr.else_expr, fst, answer_val))
            return out
        if isinstance(expr, SRealCall):
            return eval_real_call(self, expr, state, answer_val)
        if isinstance(expr, SRealRound):
            return eval_real_round(self, expr, state, answer_val)
        if isinstance(expr, SRound):
            out = []
            for st, v in self._eval_expr_branches(expr.inner, state, answer_val):
                if v[0] != "rat":
                    raise _CantTell("rounding a value that isn't a number")
                out.extend((nst, ("rat", whole)) for nst, whole in self._whole_steps(st, v[1], expr.how))
            return out
        if isinstance(expr, SMustSucceed):
            out = []
            for st, v in self._or_else_left(expr.inner, state, answer_val):
                if v == ("lit", None):
                    self._record_failure(
                        "fails", st, expr.line,
                        '"or else fail because" can fail when the value is nothing',
                        kind="failure",
                    )
                    continue
                if v[0] in ("rat", "date", "thing", "coll") or (v[0] == "lit" and v[1] is not None):
                    out.append((st, v))
                    continue
                if v[0] == "tagged":
                    is_none = st.copy()
                    is_none.add_eq(v[2], ("lit", None))
                    if is_none.can_hold():
                        self._record_failure(
                            "fails", is_none, expr.line,
                            '"or else fail because" can fail when the value is nothing',
                            kind="failure",
                        )
                    not_none = st.copy()
                    not_none.add_neq(v[2], ("lit", None))
                    if not_none.can_hold():
                        out.append((not_none, v))
                    continue
                is_none = st.copy()
                is_none.add_eq(v, ("lit", None))
                if is_none.can_hold():
                    self._record_failure(
                        "fails", is_none, expr.line,
                        '"or else fail because" can fail when the value is nothing',
                        kind="failure",
                    )
                not_none = st.copy()
                not_none.add_neq(v, ("lit", None))
                if not_none.can_hold():
                    out.append((not_none, v))
            return out
        if isinstance(expr, SListLit):
            combos = [(state, ())]
            for it in expr.items:
                nxt = []
                for cst, acc in combos:
                    if it is None:
                        nxt.append((cst, acc + (("unknown", "item can't be followed"),)))
                    else:
                        try:
                            for nst, val in self._eval_expr_branches(it, cst, answer_val):
                                nxt.append((nst, acc + (val,)))
                        except _CantTell as cant:
                            self._check_nested_workouts(it, cst)
                            nxt.append((cst.copy(), acc + (("unknown", cant.reason),)))
                combos = nxt
            out = []
            for cst, vals in combos:
                nst = cst.copy()
                known_in = tuple(v for v in vals if not (isinstance(v, tuple) and v[0] == "unknown"))
                exact = len(known_in) == len(vals)
                info = CollInfo("list", expr.type_, LinTerm.num(len(vals)), known_in, (), (), exact_members=exact)
                written = self._alloc_coll(nst, info)
                nst.list_origins[written[1]] = ("written", vals)
                out.append((nst, written))
            return out
        if isinstance(expr, SSetLit):
            if not expr.items:
                nst = state.copy()
                info = CollInfo("set", expr.type_, LinTerm.num(0), (), (), (), exact_members=True)
                return [(nst, self._alloc_coll(nst, info))]
            combos = [(state, ())]
            for it in expr.items:
                nxt = []
                for cst, acc in combos:
                    if it is None:
                        nxt.append((cst, acc + (("unknown", "item can't be followed"),)))
                    else:
                        try:
                            for nst, val in self._eval_expr_branches(it, cst, answer_val):
                                nxt.append((nst, acc + (val,)))
                        except _CantTell as cant:
                            self._check_nested_workouts(it, cst)
                            nxt.append((cst.copy(), acc + (("unknown", cant.reason),)))
                combos = nxt
            out = []
            for cst, vals in combos:
                nst = cst.copy()
                info = self._written_set(nst, expr.type_, vals)
                out.append((nst, self._alloc_coll(nst, info)))
            return out
        if isinstance(expr, SMapLit):
            nst = state.copy()
            info = CollInfo("map", expr.type_, LinTerm.num(0), (), (), (), exact_members=True, exact_entries=True)
            return [(nst, self._alloc_coll(nst, info))]
        if isinstance(expr, SCollLen):
            out = []
            for st, val in self._eval_expr_branches(expr.target, state, answer_val):
                if not (isinstance(val, tuple) and val[0] == "coll" and val[1] in st.colls):
                    raise _CantTell("counting a collection I can't follow yet")
                out.append((st, ("rat", st.colls[val[1]].len_term)))
            return out
        if isinstance(expr, SMapGet):
            return self._eval_map_get(expr, state, answer_val)
        if isinstance(expr, SCollUpdate):
            return self._eval_coll_update(expr, state, answer_val)
        if isinstance(expr, SStrLen):
            out = []
            for st, val in self._eval_expr_branches(expr.expr, state, answer_val):
                nst = st.copy()
                term = self._word_count_term if isinstance(expr, SWordCount) else self._str_len_term
                out.append((nst, ("rat", term(nst, val))))
            return out
        if isinstance(expr, SAllowanceAmount):
            nst = state.copy()
            amount = LinTerm.var(nst.fresh_var("rat", "money", expr.label, source="var"))
            nst.add_lin(amount, ">=", Fraction(0))
            if not expr.capped_by or expr.capped_by in self.promise_assumptions:
                nst.add_lin(amount, "<=", expr.limit)
            return [(nst, ("rat", amount))]
        if isinstance(expr, SStrTrim):
            out = []
            for st, val in self._eval_expr_branches(expr.expr, state, answer_val):
                if val[0] == "lit" and isinstance(val[1], str):
                    out.append((st, ("lit", val[1].strip())))
                    continue
                nst = st.copy()
                orig_len = self._str_len_term(nst, val)
                vid = nst.fresh_var("text", "text", "trimmed text", source="str_op")
                lvid = nst.fresh_var("rat", "number", "the length of trimmed text", source="str_len", whole=True)
                lterm = LinTerm.var(lvid)
                nst.add_lin(lterm, ">=", Fraction(0))
                nst.add_lin(lterm, "<=", orig_len)
                nst.str_lens[vid] = lterm
                out.append((nst, ("sym", vid)))
            return out
        if isinstance(expr, SOrdered):
            self._check_order_keys(expr.keys, state)
            out = []
            for branch, source in self._eval_expr_branches(expr.source, state, answer_val):
                if not (isinstance(source, tuple) and source[0] == "coll" and source[1] in branch.colls):
                    raise _CantTell("putting a collection I can't follow in order")
                ordered = branch.copy()
                out.append((ordered, self._permuted_copy(ordered, source[1], expr.type_, expr.keys)))
            return out
        if isinstance(expr, SThingGroup):
            group = state.copy()
            length = self._length_between(group, 0, None, "the number of things in the group")
            return [(group, self._alloc_coll(group, CollInfo("list", expr.type_, length)))]
        if isinstance(expr, SEachValue):
            return self._eval_each_value(expr, state, answer_val)
        if isinstance(expr, SFilter):
            out = []
            for st, src_val in self._eval_expr_branches(expr.source, state, answer_val):
                nst = st.copy()
                ck = "set" if expr.type_.startswith("set of ") else "list"
                lvid = nst.fresh_var("rat", "number", "the number of items in the filtered collection", source="coll", whole=True)
                lterm = LinTerm.var(lvid)
                nst.add_lin(lterm, ">=", Fraction(0))
                facts = ()
                source_info = None
                if isinstance(src_val, tuple) and src_val[0] == "coll" and src_val[1] in nst.colls:
                    source_info = nst.colls[src_val[1]]
                    nst.add_lin(lterm, "<=", source_info.len_term)
                    facts = source_info.item_facts
                self._check_item_failures(expr, expr.type_.split(" of ", 1)[1], source_info, st)
                if expr.cond is not None:
                    facts += (self._item_fact(nst, expr.var_slot, expr.cond),)
                cv = self._alloc_coll(nst, CollInfo(ck, expr.type_, lterm, item_facts=facts))
                out.append((nst, cv))
            return out
        if isinstance(expr, SSemanticFilter):
            sources = self._eval_expr_branches(expr.source, state, answer_val) if expr.source is not None else [(state, None)]
            out = []
            for st, src_val in sources:
                if self._semantic_filter_can_fail(st, expr, src_val):
                    if self.fail_record is not None:
                        self._record_failure("fails", st, expr.line, "a semantic judge or scan limit can fail")
                    if self.active_fail_bucket is not None:
                        self.active_fail_bucket.append(st.copy())
                nst = st.copy()
                ck = "set" if expr.type_.startswith("set of ") else "list"
                item_type = expr.type_[len("set of "):] if ck == "set" else expr.type_[len("list of "):]
                lvid = nst.fresh_var("rat", "number", "the number of items in the semantic result", source="coll", whole=True)
                lterm = LinTerm.var(lvid)
                source_length = None
                if isinstance(src_val, tuple) and src_val[0] == "coll" and src_val[1] in nst.colls:
                    source_length = nst.colls[src_val[1]].len_term
                constrain_semantic_length(nst, lterm, source_length, expr.max_length)
                conditions = list(expr.pure_conds)
                if expr.source is not None:
                    item = SVar(expr.var_slot, "the semantic item", item_type)
                    conditions.append(SInColl(item, expr.source))
                facts = tuple(self._item_fact(nst, expr.var_slot, condition) for condition in conditions)
                cv = self._alloc_coll(nst, CollInfo(ck, expr.type_, lterm, item_facts=facts))
                out.append((nst, cv))
            return out
        if isinstance(expr, SRowOf):
            return self._row_branches(expr, state, answer_val)
        if isinstance(expr, SReadAs):
            return self._read_as_branches(expr, state, answer_val)
        if isinstance(expr, SConvert):
            out = []
            for st, rval in self._eval_expr_branches(expr.rate, state, answer_val):
                rt = self._to_lin(rval)
                if rt is not None:
                    bad = st.copy()
                    bad.add_lin(rt, "<=", Fraction(0))
                    if bad.can_hold():
                        self._record_failure("fails", bad, expr.line,
                                             "an exchange rate may be 0 or less", kind="bad number")
                else:
                    self._record_failure("unknown", st, expr.line,
                                         "an exchange rate could not be proved positive", kind="bad number")
            return self._eval_expr_branches(SBin("*", expr.amount, expr.rate, expr.target_type), state, answer_val)
        if isinstance(expr, SStrSlice):
            return self._eval_str_slice(expr, state, answer_val)
        if isinstance(expr, SStrFirstLast):
            return self._eval_str_first_last(expr, state, answer_val)
        if isinstance(expr, SStrConcat):
            return self._eval_str_concat(expr, state, answer_val)
        if isinstance(expr, SRecord):
            combos = [(state, ())]
            for fname, fsym, ftype in expr.fields:
                nxt = []
                for cst, acc in combos:
                    if fsym is None:
                        nxt.append((cst, acc + ((fname, ("unknown", f'a value of "{fname}" can\'t be followed here')),)))
                    else:
                        try:
                            for nst, fval in self._eval_expr_branches(fsym, cst, answer_val):
                                nxt.append((nst, acc + ((fname, fval),)))
                        except _CantTell as cant:
                            self._check_nested_workouts(fsym, cst)
                            nxt.append((cst.copy(), acc + ((fname, ("unknown", cant.reason)),)))
                combos = nxt
            out = []
            for cst, fvals in combos:
                nst = cst.copy()
                self._rec_seq += 1
                tid = f"rec#{self._rec_seq}"
                nst.thing_kinds[tid] = expr.kind
                nst.thing_labels[tid] = f"a {self.compiler.kinds[expr.kind].word}" if expr.kind in self.compiler.kinds else expr.kind
                nst.exact_things.add(tid)
                for fname, fval in fvals:
                    nst.fields[(tid, fname)] = fval
                out.append((nst, ("thing", tid)))
            return out
        if isinstance(expr, SRecordCopy):
            out = []
            for st, base_val in self._eval_expr_branches(expr.source, state, answer_val):
                nst = st.copy()
                self._rec_seq += 1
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
            if isinstance(answer_val, tuple) and answer_val[0] == "unknown":
                raise _CantTell(answer_val[1])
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
        if isinstance(expr, SMaybeField):
            return self._maybe_field_branches(expr, state, answer_val)
        if isinstance(expr, SField):
            out = []
            for st, target in self._eval_expr_branches(expr.target, state, answer_val):
                if isinstance(target, tuple) and target[0] == "tagged":
                    tid = target[1]
                    key = (tid, expr.prop)
                    if key in st.fields:
                        val = st.fields[key]
                        if isinstance(val, tuple) and val[0] == "unknown":
                            raise _CantTell(val[1])
                        if isinstance(val, tuple) and val[0] in ("tagged", "thing"):
                            st.structural_parents[val[1]] = tid
                        out.append((st, val))
                        continue
                    label = f"{self._thing_label(st, tid)}'s {expr.prop}"
                    val = self._make_unknown_for_type(st, expr.type_, label, source="field")
                    if isinstance(val, tuple) and val[0] in ("tagged", "thing"):
                        st.structural_parents[val[1]] = tid
                    st.fields[key] = val
                    st.old_fields.setdefault(key, val)
                    out.append((st, val))
                    continue
                if not (isinstance(target, tuple) and target[0] == "thing"):
                    raise _CantTell(f'the owner of "{expr.prop}" could not be followed')
                tid = target[1]
                key = self._field_key(st, tid, expr.prop)
                kind_key = st.thing_kinds.get(tid)
                K_rec = self.compiler.kinds.get(kind_key) if kind_key is not None else None
                if key in st.fields:
                    val = st.fields[key]
                    if isinstance(val, tuple) and val[0] == "unknown":
                        raise _CantTell(val[1])
                    if K_rec is not None and K_rec.is_record and isinstance(val, tuple) and val[0] in ("tagged", "thing"):
                        st.structural_parents[val[1]] = tid
                    out.append((st, val))
                    continue
                if kind_key is not None and kind_key in self.compiler.kinds:
                    K = self.compiler.kinds[kind_key]
                    wprop = _meaning(K.props, expr.prop)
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
                if K_rec is not None and K_rec.is_record and isinstance(val, tuple) and val[0] in ("tagged", "thing"):
                    st.structural_parents[val[1]] = tid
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
                if self._read_from_wording(st, tid, expr.prop):
                    raise _CantTell(f'"{self._thing_label(st, tid)}\'s {expr.prop} as it was" could not be tracked')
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
                if v[0] == "real_bounds":
                    out.append((st, ("real_bounds", -v[1])))
                    continue
                if v[0] != "rat":
                    raise _CantTell("negating a value that isn't a number")
                out.append((st, ("rat", -v[1])))
            return out
        if isinstance(expr, SBin):
            if is_approximate(expr.type_):
                return [(st2, combine_real(self, expr.op, st2, lv, rv))
                        for st1, lv in self._eval_expr_branches(expr.left, state, answer_val)
                        for st2, rv in self._eval_expr_branches(expr.right, st1, answer_val)]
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
                            found = _products.multiply(self, st2, lt, rt, expr.type_)
                            if found is None:
                                raise _CantTell("multiplying two unknown values together", nonfailing=True)
                            out.append((found[0], ("rat", found[1])))
                    elif expr.op == "/":
                        if self.fail_record is not None or self.active_fail_bucket is not None:
                            zst = st2.copy()
                            zst.add_lin(rt, "==", Fraction(0))
                            if zst.can_hold():
                                if self.fail_record is not None:
                                    self._record_failure(
                                        "fails", zst, None, "it can divide by zero",
                                        SCmp("==", expr.right, SConst(Fraction(0), "number")),
                                        kind="division by zero",
                                    )
                                if self.active_fail_bucket is not None:
                                    self.active_fail_bucket.append(zst.copy())
                        if rt.is_const():
                            if rt.const == 0:
                                raise _CantTell("division by zero")
                            out.append((st2, ("rat", lt.scale(Fraction(1, 1) / rt.const))))
                        else:
                            raise _CantTell("dividing by an unknown value", nonfailing=True)
                    elif expr.op == "%":
                        if self.fail_record is not None or self.active_fail_bucket is not None:
                            zst = st2.copy()
                            zst.add_lin(rt, "==", Fraction(0))
                            if zst.can_hold():
                                if self.fail_record is not None:
                                    self._record_failure(
                                        "fails", zst, None, "it can divide by zero",
                                        SCmp("==", expr.right, SConst(Fraction(0), "number")),
                                        kind="division by zero",
                                    )
                                if self.active_fail_bucket is not None:
                                    self.active_fail_bucket.append(zst.copy())
                        if lt.is_const() and rt.is_const():
                            if rt.const == 0:
                                raise _CantTell("division by zero")
                            out.append((st2, ("rat", LinTerm.num(lt.const % rt.const))))
                        elif rt.is_const():
                            if rt.const == 0:
                                raise _CantTell("division by zero")
                            out.extend((nst, ("rat", lt - times.scale(rt.const)))
                                       for nst, times in self._whole_steps(st2, lt.scale(1 / rt.const), "down"))
                        elif self._provably_holds_lin(st2, rt, ">", Fraction(0)):
                            nst = st2.copy()
                            is_w = self._is_whole_term(nst, lt) and self._is_whole_term(nst, rt)
                            rvid = nst.fresh_var("rat", expr.type_, "remainder", source="rem",
                                                 subject=(lt, rt), whole=is_w)
                            rterm = LinTerm.var(rvid)
                            nst.add_lin(rterm, ">=", Fraction(0))
                            nst.add_lin(rterm, "<", rt)
                            out.append((nst, ("rat", rterm)))
                        else:
                            raise _CantTell("taking a remainder with an unknown divisor", nonfailing=True)
            return out
        if isinstance(expr, SAbs):
            if expr.type_ == "real":
                raise _CantTell("real arithmetic rounds at runtime, so the exact-number prover cannot certify it")
            out = []
            for st, v in self._eval_expr_branches(expr.inner, state, answer_val):
                if v[0] != "rat":
                    raise _CantTell("absolute value of a non-number")
                if v[1].is_const():
                    out.append((st, ("rat", LinTerm.num(abs(v[1].const)))))
                    continue
                pos = st.copy()
                pos.add_lin(v[1], ">=", Fraction(0))
                if pos.can_hold():
                    out.append((pos, ("rat", v[1])))
                neg = st.copy()
                neg.add_lin(v[1], "<", Fraction(0))
                if neg.can_hold():
                    out.append((neg, ("rat", -v[1])))
            return out
        if isinstance(expr, SMinMax):
            if expr.type_ == "real":
                raise _CantTell("real arithmetic rounds at runtime, so the exact-number prover cannot certify it")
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
                    if ge.can_hold():
                        out.append((ge, rv if expr.op == "min" else lv))
                    lt = st2.copy()
                    lt.add_lin(lv[1], "<", rv[1])
                    if lt.can_hold():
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
            for st, lv in self._or_else_left(expr.left, state, answer_val):
                if lv == ("lit", None):
                    out.extend(self._eval_expr_branches(expr.right, st, answer_val))
                elif lv[0] in ("rat", "date", "thing", "coll") or (lv[0] == "lit" and lv[1] is not None):
                    out.append((st, lv))
                elif lv[0] == "tagged":
                    is_none = st.copy()
                    is_none.add_eq(lv[2], ("lit", None))
                    if is_none.can_hold():
                        out.extend(self._eval_expr_branches(expr.right, is_none, answer_val))
                    not_none = st.copy()
                    not_none.add_neq(lv[2], ("lit", None))
                    if not_none.can_hold():
                        out.append((not_none, lv))
                else:
                    is_none = st.copy()
                    is_none.add_eq(lv, ("lit", None))
                    if is_none.can_hold():
                        out.extend(self._eval_expr_branches(expr.right, is_none, answer_val))
                    not_none = st.copy()
                    not_none.add_neq(lv, ("lit", None))
                    if not_none.can_hold():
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
                self._check_recursive_call(w, arg_vals, st, expr.line)
                closed_policy = getattr(w, "closed_policy", None)
                if closed_policy is not None:
                    policy_state = st.copy()
                    saved_bindings = {}
                    for param, value in zip(closed_policy.params, arg_vals):
                        name = param.name
                        saved_bindings.setdefault(name, (
                            name in st.env, st.env.get(name),
                            name in st.var_types, st.var_types.get(name),
                        ))
                        policy_state.env[name] = value
                        policy_state.var_types[name] = param.type
                    if closed_policy.pre_line is not None:
                        self._check_call_precondition(
                            f'the {w.name}', closed_policy.params, arg_vals,
                            closed_policy.pre_sym, closed_policy.pre_line,
                            policy_state, expr.line,
                            pre_clauses=closed_policy.pre_clauses,
                        )
                    returns = []
                    failures = []
                    self._exec_steps(
                        closed_policy.sym_body, [policy_state],
                        return_bucket=returns, fail_bucket=failures,
                    )

                    def restore_policy_bindings(branch_state):
                        for name, (had_value, value, had_type, type_) in saved_bindings.items():
                            if had_value:
                                branch_state.env[name] = value
                            else:
                                branch_state.env.pop(name, None)
                            if had_type:
                                branch_state.var_types[name] = type_
                            else:
                                branch_state.var_types.pop(name, None)
                    for branch_state, _ in returns:
                        restore_policy_bindings(branch_state)
                    for branch_state in failures:
                        restore_policy_bindings(branch_state)
                    if failures:
                        if self.fail_record is not None:
                            for failed in failures:
                                self._record_failure(
                                    "fails", failed, expr.line,
                                    f'the closed policy "{w.name}" may refuse',
                                    kind="failure",
                                )
                        if self.active_fail_bucket is not None:
                            self.active_fail_bucket.extend(failures)
                        elif self.fail_record is None and not self.carrying_out:
                            raise _CantTell(
                                f'the closed policy "{w.name}" may refuse in this case',
                                expr.line,
                                refusal=True,
                            )
                    out.extend(returns)
                    continue
                answers = self._work_out_formula(w, arg_vals, st, expr.line)
                if answers is not None:
                    out.extend(answers)
                    continue
                if self.fail_record is not None and getattr(w, "never_fails_line", None) is None:
                    self._record_failure(
                        "fails", st, expr.line,
                        f'"the {w.name}" does not promise that it never fails',
                    )
                if self.active_fail_bucket is not None and getattr(w, "never_fails_line", None) is None:
                    fst = st.copy()
                    if getattr(w, "fail_line", None) is not None and getattr(w, "fail_sym", None) is not None and not isinstance(w.fail_sym, SUnknown):
                        for fbranch in self._apply_post_clauses(w.fail_sym, getattr(w, "fail_clauses", ()), st, fst, w.params, arg_vals, None):
                            self.active_fail_bucket.append(fbranch)
                    else:
                        self.active_fail_bucket.append(fst)
                if w.pre_line is not None:
                    self._check_call_precondition(f"the {w.name}", w.params, arg_vals, w.pre_sym, w.pre_line,
                                                  st, expr.line, pre_clauses=getattr(w, "pre_clauses", ()))
                res = self._make_unknown_for_type(st, w.type, f"the {w.name}", source="workout")
                if w.post_line is not None and w.post_sym is not None and not isinstance(w.post_sym, SUnknown):
                    branches = self._apply_post_clauses(
                        w.post_sym, getattr(w, "post_clauses", ()), st, st, w.params, arg_vals, res,
                    )
                    for bst in branches:
                        out.append((bst, res))
                else:
                    out.append((st, res))
            return out
        raise _CantTell("I can't follow this value yet")

    def _work_out_formula(self, workout, arg_vals, state, line):
        """What an equation gives in each of its cases, or None when only its promises can be used."""
        if not getattr(workout, "formula", False) or id(workout) in self.formulas_open:
            return None
        inner = state.copy()
        for param, value in zip(workout.params, arg_vals):
            inner.env[param.name] = value
            inner.var_types[param.name] = param.type
        returns, failures = [], []
        self.formulas_open.add(id(workout))
        try:
            self._exec_steps(workout.sym_body, [inner], return_bucket=returns, fail_bucket=failures)
        except _CantTell:
            return None
        finally:
            self.formulas_open.discard(id(workout))
        if any(isinstance(value, tuple) and value[:1] == ("unknown",) for _, value in returns):
            return None
        for branch in [*failures, *(branch for branch, _ in returns)]:
            branch.env = dict(state.env)
            branch.var_types = dict(state.var_types)
        if failures:
            if self.fail_record is not None:
                for failed in failures:
                    self._record_failure("fails", failed, line, f'"the {workout.name}" may fail', kind="failure")
            if self.active_fail_bucket is not None:
                self.active_fail_bucket.extend(failures)
            elif self.fail_record is None and not self.carrying_out:
                raise _CantTell(f'"the {workout.name}" may fail in this case', line, refusal=True)
        return returns

    def _eval_map_get(self, expr, state, answer_val):
        out = []
        for st1, mval in self._eval_expr_branches(expr.mapping, state, answer_val):
            if not (isinstance(mval, tuple) and mval[0] == "coll" and mval[1] in st1.colls):
                raise _CantTell("reading from a map I can't follow yet")
            cid = mval[1]
            info = st1.colls[cid]
            for st2, kval in self._eval_expr_branches(expr.key, st1, answer_val):
                found_exact = False
                for ek, ev in reversed(info.entries):
                    if self._provably_eq_vals(st2, kval, ek):
                        if isinstance(ev, tuple) and ev[0] == "unknown":
                            raise _CantTell(ev[1])
                        out.append((st2, ev))
                        found_exact = True
                        break
                if found_exact:
                    continue
                if any(self._provably_eq_vals(st2, kval, ok) for ok in info.known_out):
                    out.append((st2, ("lit", None)))
                    continue
                if self._provably_holds_lin(st2, info.len_term, "<=", Fraction(0)):
                    out.append((st2, ("lit", None)))
                    continue
                if info.exact_entries:
                    rem = [st2]
                    for ek, ev in reversed(info.entries):
                        nxt_rem = []
                        for rs in rem:
                            for eq_st in self._split_val_cmp(rs.copy(), "==", kval, ek, answer_val):
                                if isinstance(ev, tuple) and ev[0] == "unknown":
                                    raise _CantTell(ev[1])
                                out.append((eq_st, ev))
                            nxt_rem.extend(self._split_val_cmp(rs.copy(), "!=", kval, ek, answer_val))
                        rem = nxt_rem
                    for rs in rem:
                        out.append((rs, ("lit", None)))
                    continue
                rem = [st2]
                for ek, ev in reversed(info.entries):
                    if self._could_equal_vals(st2, kval, ek):
                        nxt_rem = []
                        for rs in rem:
                            for eq_st in self._split_val_cmp(rs.copy(), "==", kval, ek, answer_val):
                                if isinstance(ev, tuple) and ev[0] == "unknown":
                                    raise _CantTell(ev[1])
                                out.append((eq_st, ev))
                            nxt_rem.extend(self._split_val_cmp(rs.copy(), "!=", kval, ek, answer_val))
                        rem = nxt_rem
                plain_vt = expr.val_type[:-1] if expr.val_type.endswith("?") else expr.val_type
                for rs in rem:
                    absent = rs.copy()
                    absent.colls[cid] = replace(info, known_out=info.known_out + (kval,))
                    if absent.can_hold():
                        out.append((absent, ("lit", None)))
                    present = rs.copy()
                    present.add_lin(info.len_term, ">=", Fraction(1))
                    if present.can_hold():
                        fresh_v = self._make_unknown_for_type(present, plain_vt, "the map entry", source="var")
                        present.colls[cid] = replace(
                            info,
                            known_in=info.known_in + (kval,),
                            entries=info.entries + ((kval, fresh_v),),
                        )
                        out.append((present, fresh_v))
        return out

    def _eval_coll_update(self, expr, state, answer_val):
        out = []
        for st1, cval in self._eval_expr_branches(expr.target, state, answer_val):
            if not (isinstance(cval, tuple) and cval[0] == "coll" and cval[1] in st1.colls):
                raise _CantTell("updating a collection I can't follow yet")
            info = st1.colls[cval[1]]
            if expr.arg1 is None:
                self._check_expr_failures(None, st1, expr.line)
                arg1_pairs = [(st1, ("unknown", "the item or key can't be followed"))]
            else:
                try:
                    arg1_pairs = self._eval_expr_branches(expr.arg1, st1, answer_val)
                except _CantTell as cant:
                    self._check_nested_workouts(expr.arg1, st1)
                    self._record_expr_cant_tell(expr.arg1, st1, expr.line, cant)
                    arg1_pairs = [(st1.copy(), ("unknown", cant.reason))]
            for st2, a1 in arg1_pairs:
                arg2_pairs = [(st2, None)]
                if expr.arg2 is None and expr.op in ("map_set", "list_set_at"):
                    self._check_expr_failures(None, st2, expr.line)
                    arg2_pairs = [(st2, ("unknown", "the new value can't be followed"))]
                elif expr.arg2 is not None:
                    try:
                        arg2_pairs = self._eval_expr_branches(expr.arg2, st2, answer_val)
                    except _CantTell as cant:
                        self._check_nested_workouts(expr.arg2, st2)
                        self._record_expr_cant_tell(expr.arg2, st2, expr.line, cant)
                        arg2_pairs = [(st2.copy(), ("unknown", cant.reason))]
                for st3, a2 in arg2_pairs:
                    nst = st3.copy()
                    a1_unk = isinstance(a1, tuple) and a1[0] == "unknown"
                    a2_unk = isinstance(a2, tuple) and a2[0] == "unknown"
                    if expr.op == "list_add":
                        new_len = info.len_term + LinTerm.num(1)
                        new_in = info.known_in + (() if a1_unk or a1 is None else (a1,))
                        new_out = () if a1_unk else tuple(v for v in info.known_out if not self._could_equal_vals(nst, v, a1))
                        new_info = CollInfo("list", expr.type_, new_len, new_in, new_out, (), exact_members=info.exact_members and not a1_unk)
                        longer = self._alloc_coll(nst, new_info)
                        nst.list_origins[longer[1]] = ("added", cval[1], a1 or ("unknown", "the added item can't be followed"))
                        out.append((nst, longer))
                    elif expr.op == "list_remove_end":
                        if self.fail_record is not None:
                            emp = nst.copy()
                            emp.add_lin(info.len_term, "<=", Fraction(0))
                            if emp.can_hold():
                                self._record_failure(
                                    "fails", emp, expr.line,
                                    "the list can be empty when removing an item",
                                    kind="missing item",
                                )
                        nst.add_lin(info.len_term, ">=", Fraction(1))
                        if not nst.can_hold():
                            continue
                        new_len = info.len_term - LinTerm.num(1)
                        is_empty = self._provably_holds_lin(nst, new_len, "<=", Fraction(0))
                        new_info = CollInfo("list", expr.type_, new_len, (), info.known_out, (), exact_members=is_empty)
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "list_remove_at":
                        if a1_unk or a1 is None or a1[0] != "rat":
                            self._record_failure("unknown", nst, expr.line, "I can't tell whether the item position is in range", kind="missing item")
                            nst.add_lin(info.len_term, ">=", Fraction(1))
                            if not nst.can_hold():
                                continue
                            new_len = info.len_term - LinTerm.num(1)
                            new_info = CollInfo("list", expr.type_, new_len, (), info.known_out, ())
                            out.append((nst, self._alloc_coll(nst, new_info)))
                            continue
                        idx_t = a1[1]
                        if self.fail_record is not None:
                            self._check_list_index_failure(nst, idx_t, info.len_term, expr.line)
                        nst.add_lin(idx_t, ">=", Fraction(1))
                        nst.add_lin(idx_t, "<=", info.len_term)
                        if not nst.can_hold():
                            continue
                        new_len = info.len_term - LinTerm.num(1)
                        is_empty = self._provably_holds_lin(nst, new_len, "<=", Fraction(0))
                        new_info = CollInfo("list", expr.type_, new_len, (), info.known_out, (), exact_members=is_empty)
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "list_set_at":
                        if a1_unk or a1 is None or a1[0] != "rat":
                            self._record_failure("unknown", nst, expr.line, "I can't tell whether the item position is in range", kind="missing item")
                        else:
                            if self.fail_record is not None:
                                self._check_list_index_failure(nst, a1[1], info.len_term, expr.line)
                            nst.add_lin(a1[1], ">=", Fraction(1))
                            nst.add_lin(a1[1], "<=", info.len_term)
                            if not nst.can_hold():
                                continue
                        new_in = () if a2_unk or a2 is None else (a2,)
                        new_out = () if a2_unk else tuple(v for v in info.known_out if not self._could_equal_vals(nst, v, a2))
                        new_info = CollInfo("list", expr.type_, info.len_term, new_in, new_out, ())
                        changed = self._alloc_coll(nst, new_info)
                        if not a1_unk and a1 is not None and a1[0] == "rat" and self._is_whole_term(nst, a1[1]):
                            nst.list_origins[changed[1]] = (
                                "set", cval[1], a1[1], a2 or ("unknown", "the new item can't be followed"))
                        out.append((nst, changed))
                    elif expr.op == "list_remove_val":
                        definitely_in = (not a1_unk and a1 is not None
                                         and any(self._provably_eq_vals(nst, a1, m) for m in info.known_in))
                        definitely_out = (not a1_unk and a1 is not None and (
                            any(self._provably_eq_vals(nst, a1, m) for m in info.known_out)
                            or self._provably_holds_lin(nst, info.len_term, "<=", Fraction(0))
                            or (info.exact_members and all(self._provably_neq_vals(nst, a1, m) for m in info.known_in))
                        ))
                        if definitely_in:
                            new_len = info.len_term - LinTerm.num(1)
                        elif definitely_out:
                            new_len = info.len_term
                        else:
                            lvid = nst.fresh_var("rat", "number", "the number of items in the list", source="coll", whole=True)
                            new_len = LinTerm.var(lvid)
                            nst.add_lin(new_len, ">=", Fraction(0))
                            nst.add_lin(new_len, ">=", info.len_term - LinTerm.num(1))
                            nst.add_lin(new_len, "<=", info.len_term)
                        new_info = CollInfo("list", expr.type_, new_len, (), info.known_out, ())
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "set_add":
                        definitely_in = (not a1_unk and a1 is not None
                                         and any(self._provably_eq_vals(nst, a1, m) for m in info.known_in))
                        definitely_out = (not a1_unk and a1 is not None and (
                            any(self._provably_eq_vals(nst, a1, m) for m in info.known_out)
                            or self._provably_holds_lin(nst, info.len_term, "<=", Fraction(0))
                            or (info.exact_members and all(self._provably_neq_vals(nst, a1, m) for m in info.known_in))
                        ))
                        if definitely_in:
                            new_len = info.len_term
                        elif definitely_out:
                            new_len = info.len_term + LinTerm.num(1)
                        else:
                            lvid = nst.fresh_var("rat", "number", "the number of items in the set", source="coll", whole=True)
                            new_len = LinTerm.var(lvid)
                            nst.add_lin(new_len, ">=", info.len_term)
                            nst.add_lin(new_len, "<=", info.len_term + LinTerm.num(1))
                        new_in = info.known_in + (() if a1_unk or a1 is None else (a1,))
                        new_out = () if a1_unk else tuple(v for v in info.known_out if not self._could_equal_vals(nst, v, a1))
                        new_info = CollInfo("set", expr.type_, new_len, new_in, new_out, (), exact_members=info.exact_members and not a1_unk)
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "set_remove":
                        definitely_in = (not a1_unk and a1 is not None
                                         and any(self._provably_eq_vals(nst, a1, m) for m in info.known_in))
                        definitely_out = (not a1_unk and a1 is not None and (
                            any(self._provably_eq_vals(nst, a1, m) for m in info.known_out)
                            or self._provably_holds_lin(nst, info.len_term, "<=", Fraction(0))
                            or (info.exact_members and all(self._provably_neq_vals(nst, a1, m) for m in info.known_in))
                        ))
                        if definitely_in:
                            new_len = info.len_term - LinTerm.num(1)
                        elif definitely_out:
                            new_len = info.len_term
                        else:
                            lvid = nst.fresh_var("rat", "number", "the number of items in the set", source="coll", whole=True)
                            new_len = LinTerm.var(lvid)
                            nst.add_lin(new_len, ">=", Fraction(0))
                            nst.add_lin(new_len, ">=", info.len_term - LinTerm.num(1))
                            nst.add_lin(new_len, "<=", info.len_term)
                        new_in = () if a1_unk else tuple(v for v in info.known_in if not self._could_equal_vals(nst, v, a1))
                        new_out = info.known_out + (() if a1_unk or a1 is None else (a1,))
                        new_info = CollInfo("set", expr.type_, new_len, new_in, new_out, (), exact_members=info.exact_members and not a1_unk)
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "map_set":
                        definitely_in = (not a1_unk and a1 is not None
                                         and any(self._provably_eq_vals(nst, a1, m) for m in info.known_in))
                        definitely_out = (not a1_unk and a1 is not None and (
                            any(self._provably_eq_vals(nst, a1, m) for m in info.known_out)
                            or self._provably_holds_lin(nst, info.len_term, "<=", Fraction(0))
                            or (info.exact_members and all(self._provably_neq_vals(nst, a1, m) for m in info.known_in))
                        ))
                        if definitely_in:
                            new_len = info.len_term
                        elif definitely_out:
                            new_len = info.len_term + LinTerm.num(1)
                        else:
                            lvid = nst.fresh_var("rat", "number", "the number of entries in the map", source="coll", whole=True)
                            new_len = LinTerm.var(lvid)
                            nst.add_lin(new_len, ">=", info.len_term)
                            nst.add_lin(new_len, "<=", info.len_term + LinTerm.num(1))
                        if a1_unk or a1 is None:
                            new_entries = ()
                            new_in = info.known_in
                            new_out = ()
                        else:
                            kept_entries = tuple(
                                (ek, ev) for ek, ev in info.entries if not self._could_equal_vals(nst, ek, a1)
                            )
                            new_entries = kept_entries + ((a1, a2),)
                            new_in = info.known_in + (a1,)
                            new_out = tuple(v for v in info.known_out if not self._could_equal_vals(nst, v, a1))
                        new_info = CollInfo(
                            "map", expr.type_, new_len, new_in, new_out, new_entries,
                            exact_members=info.exact_members and not a1_unk,
                            exact_entries=info.exact_entries and not a1_unk,
                        )
                        out.append((nst, self._alloc_coll(nst, new_info)))
                    elif expr.op == "map_remove":
                        definitely_in = (not a1_unk and a1 is not None
                                         and any(self._provably_eq_vals(nst, a1, m) for m in info.known_in))
                        definitely_out = (not a1_unk and a1 is not None and (
                            any(self._provably_eq_vals(nst, a1, m) for m in info.known_out)
                            or self._provably_holds_lin(nst, info.len_term, "<=", Fraction(0))
                            or (info.exact_members and all(self._provably_neq_vals(nst, a1, m) for m in info.known_in))
                        ))
                        if definitely_in:
                            new_len = info.len_term - LinTerm.num(1)
                        elif definitely_out:
                            new_len = info.len_term
                        else:
                            lvid = nst.fresh_var("rat", "number", "the number of entries in the map", source="coll", whole=True)
                            new_len = LinTerm.var(lvid)
                            nst.add_lin(new_len, ">=", Fraction(0))
                            nst.add_lin(new_len, ">=", info.len_term - LinTerm.num(1))
                            nst.add_lin(new_len, "<=", info.len_term)
                        if a1_unk or a1 is None:
                            new_entries = ()
                            new_in = ()
                            new_out = info.known_out
                        else:
                            new_entries = tuple((ek, ev) for ek, ev in info.entries if not self._could_equal_vals(nst, ek, a1))
                            new_in = tuple(v for v in info.known_in if not self._could_equal_vals(nst, v, a1))
                            new_out = info.known_out + (a1,)
                        new_info = CollInfo(
                            "map", expr.type_, new_len, new_in, new_out, new_entries,
                            exact_members=info.exact_members and not a1_unk,
                            exact_entries=info.exact_entries and not a1_unk,
                        )
                        out.append((nst, self._alloc_coll(nst, new_info)))
        return out

    def _check_list_index_failure(self, state, idx_t, len_term, line):
        lo_bad = state.copy()
        lo_bad.add_lin(idx_t, "<", Fraction(1))
        if lo_bad.can_hold():
            self._record_failure("fails", lo_bad, line, "the item position can be less than 1", kind="missing item")
            return
        hi_bad = state.copy()
        hi_bad.add_lin(idx_t, ">", len_term)
        if hi_bad.can_hold():
            self._record_failure("fails", hi_bad, line, "the item position can be past the end of the list", kind="missing item")
            return
        if not self._is_whole_term(state, idx_t):
            nw = state.copy()
            nw.not_whole_terms.append(idx_t)
            if nw.can_hold():
                self._record_failure("fails", nw, line, "the item position might not be a whole number", kind="missing item")

    def _eval_str_slice(self, expr, state, answer_val):
        out = []
        for st1, tv in self._eval_expr_branches(expr.expr, state, answer_val):
            for st2, sv in self._eval_expr_branches(expr.start, st1, answer_val):
                for st3, ev in self._eval_expr_branches(expr.end, st2, answer_val):
                    if sv[0] != "rat" or ev[0] != "rat":
                        raise _CantTell("slicing text with positions that aren't numbers")
                    st_t, en_t = sv[1], ev[1]
                    if self.fail_record is not None:
                        s_bad = st3.copy()
                        s_bad.add_lin(st_t, "<", Fraction(1))
                        if s_bad.can_hold():
                            self._record_failure("fails", s_bad, expr.line, "the start position can be less than 1", kind="bad count")
                        e_bad = st3.copy()
                        e_bad.add_lin(en_t, "<", Fraction(0))
                        if e_bad.can_hold():
                            self._record_failure("fails", e_bad, expr.line, "the end position can be negative", kind="bad count")
                        if not self._is_whole_term(st3, st_t):
                            nw = st3.copy()
                            nw.not_whole_terms.append(st_t)
                            if nw.can_hold():
                                self._record_failure("fails", nw, expr.line, "the start position might not be a whole number", kind="bad count")
                        if not self._is_whole_term(st3, en_t):
                            nw = st3.copy()
                            nw.not_whole_terms.append(en_t)
                            if nw.can_hold():
                                self._record_failure("fails", nw, expr.line, "the end position might not be a whole number", kind="bad count")
                    if (tv[0] == "lit" and isinstance(tv[1], str)
                            and st_t.is_const() and en_t.is_const()
                            and st_t.const.denominator == 1 and st_t.const >= 1
                            and en_t.const.denominator == 1 and en_t.const >= 0):
                        a, b = int(st_t.const), int(en_t.const)
                        out.append((st3, ("lit", "" if b < a else tv[1][a - 1:b])))
                        continue
                    if self._provably_holds_lin(st3, en_t, "<", st_t):
                        nst = st3.copy()
                        orig_len = self._str_len_term(nst, tv)
                        vid = nst.fresh_var("text", "text", "sliced text", source="str_op")
                        lvid = nst.fresh_var("rat", "number", "the length of sliced text", source="str_len", whole=True)
                        lterm = LinTerm.var(lvid)
                        nst.add_lin(lterm, "==", Fraction(0))
                        nst.str_lens[vid] = lterm
                        out.append((nst, ("sym", vid)))
                        continue
                    if self._provably_holds_lin(st3, st_t, ">=", Fraction(1)):
                        em = st3.copy()
                        em.add_lin(en_t, "<", st_t)
                        if em.can_hold():
                            vid = em.fresh_var("text", "text", "sliced text", source="str_op")
                            lvid = em.fresh_var("rat", "number", "the length of sliced text", source="str_len", whole=True)
                            lterm = LinTerm.var(lvid)
                            em.add_lin(lterm, "==", Fraction(0))
                            em.str_lens[vid] = lterm
                            out.append((em, ("sym", vid)))
                        ne = st3.copy()
                        ne.add_lin(en_t, ">=", st_t)
                        if ne.can_hold():
                            orig_len = self._str_len_term(ne, tv)
                            vid = ne.fresh_var("text", "text", "sliced text", source="str_op")
                            lvid = ne.fresh_var("rat", "number", "the length of sliced text", source="str_len", whole=True)
                            lterm = LinTerm.var(lvid)
                            ne.add_lin(lterm, ">=", Fraction(0))
                            ne.add_lin(lterm, "<=", orig_len)
                            span = en_t - st_t + LinTerm.num(1)
                            ne.add_lin(lterm, "<=", span)
                            if self._provably_holds_lin(ne, en_t, "<=", orig_len):
                                ne.add_lin(lterm, "==", span)
                            elif self._provably_holds_lin(ne, st_t, "<=", Fraction(1)) and self._provably_holds_lin(ne, orig_len, "<=", en_t):
                                ne.add_lin(lterm, "==", orig_len)
                            else:
                                ne.approx_used = True
                            ne.str_lens[vid] = lterm
                            out.append((ne, ("sym", vid)))
                        continue
                    nst = st3.copy()
                    orig_len = self._str_len_term(nst, tv)
                    vid = nst.fresh_var("text", "text", "sliced text", source="str_op")
                    lvid = nst.fresh_var("rat", "number", "the length of sliced text", source="str_len", whole=True)
                    lterm = LinTerm.var(lvid)
                    nst.add_lin(lterm, ">=", Fraction(0))
                    nst.add_lin(lterm, "<=", orig_len)
                    nst.approx_used = True
                    nst.str_lens[vid] = lterm
                    out.append((nst, ("sym", vid)))
        return out

    def _eval_str_first_last(self, expr, state, answer_val):
        out = []
        for st1, cv in self._eval_expr_branches(expr.count, state, answer_val):
            for st2, tv in self._eval_expr_branches(expr.expr, st1, answer_val):
                if cv[0] != "rat":
                    raise _CantTell("counting letters with a value that isn't a number")
                ct = cv[1]
                if self.fail_record is not None:
                    neg = st2.copy()
                    neg.add_lin(ct, "<", Fraction(0))
                    if neg.can_hold():
                        self._record_failure("fails", neg, expr.line, "the letter count can be negative", kind="bad count")
                    if not self._is_whole_term(st2, ct):
                        nw = st2.copy()
                        nw.not_whole_terms.append(ct)
                        if nw.can_hold():
                            self._record_failure("fails", nw, expr.line, "the letter count might not be a whole number", kind="bad count")
                if tv[0] == "lit" and isinstance(tv[1], str) and ct.is_const() and ct.const.denominator == 1 and ct.const >= 0:
                    n = int(ct.const)
                    res = tv[1][:n] if expr.which == "first" else (tv[1] if n >= len(tv[1]) else tv[1][len(tv[1]) - n:])
                    out.append((st2, ("lit", res)))
                    continue
                nst = st2.copy()
                orig_len = self._str_len_term(nst, tv)
                vid = nst.fresh_var("text", "text", "part of text", source="str_op")
                lvid = nst.fresh_var("rat", "number", "the length of part of text", source="str_len", whole=True)
                lterm = LinTerm.var(lvid)
                nst.add_lin(lterm, ">=", Fraction(0))
                nst.add_lin(lterm, "<=", orig_len)
                if self._provably_holds_lin(nst, ct, ">=", Fraction(0)):
                    nst.add_lin(lterm, "<=", ct)
                    if self._provably_holds_lin(nst, ct, "<=", orig_len):
                        nst.add_lin(lterm, "==", ct)
                    elif self._provably_holds_lin(nst, orig_len, "<=", ct):
                        nst.add_lin(lterm, "==", orig_len)
                nst.str_lens[vid] = lterm
                out.append((nst, ("sym", vid)))
        return out

    def _part_formatted_len(self, state, pval, ptype):
        if ptype == "text":
            if pval is None or (isinstance(pval, tuple) and pval[0] == "unknown"):
                lvid = state.fresh_var("rat", "number", "text part length", source="str_len", whole=True)
                lt = LinTerm.var(lvid)
                state.add_lin(lt, ">=", Fraction(0))
                return lt
            return self._str_len_term(state, pval)
        if isinstance(pval, tuple):
            if pval[0] == "lit":
                if ptype == "yes or no":
                    return LinTerm.num(3 if pval[1] else 2)
                if isinstance(pval[1], str):
                    return LinTerm.num(len(pval[1]))
            if pval[0] == "rat" and pval[1].is_const() and ptype == "number":
                from .runtime import fmt
                return LinTerm.num(len(fmt(pval[1].const, "number")))
            if pval[0] == "rat" and ptype == "number" and self._is_whole_term(state, pval[1]):
                t = pval[1]
                if self._provably_holds_lin(state, t, ">=", Fraction(0)) and self._provably_holds_lin(state, t, "<=", Fraction(9)):
                    return LinTerm.num(1)
                if self._provably_holds_lin(state, t, ">=", Fraction(10)) and self._provably_holds_lin(state, t, "<=", Fraction(99)):
                    return LinTerm.num(2)
                if self._provably_holds_lin(state, t, ">=", Fraction(100)) and self._provably_holds_lin(state, t, "<=", Fraction(999)):
                    return LinTerm.num(3)
        if ptype == "yes or no":
            lvid = state.fresh_var("rat", "number", "yes or no length", source="str_len", whole=True)
            lt = LinTerm.var(lvid)
            state.add_lin(lt, ">=", Fraction(2))
            state.add_lin(lt, "<=", Fraction(3))
            return lt
        plain_t = ptype[:-1] if ptype.endswith("?") else ptype
        if plain_t in self.compiler.choice_sets:
            lens = [len(d) for d in self.compiler.choice_sets[plain_t].displays]
            if lens and min(lens) == max(lens):
                return LinTerm.num(lens[0])
            if lens:
                lvid = state.fresh_var("rat", "number", "choice length", source="str_len", whole=True)
                lt = LinTerm.var(lvid)
                state.add_lin(lt, ">=", Fraction(min(lens)))
                state.add_lin(lt, "<=", Fraction(max(lens)))
                return lt
        lvid = state.fresh_var("rat", "number", "part length", source="str_len", whole=True)
        lt = LinTerm.var(lvid)
        state.add_lin(lt, ">=", Fraction(1))
        return lt

    def _eval_str_concat(self, expr, state, answer_val):
        combos = [(state, ())]
        for psym, ptype in expr.parts:
            nxt = []
            for cst, acc in combos:
                if psym is None:
                    nxt.append((cst, acc + ((None, ptype),)))
                else:
                    try:
                        for nst, pval in self._eval_expr_branches(psym, cst, answer_val):
                            nxt.append((nst, acc + ((pval, ptype),)))
                    except _CantTell as cant:
                        self._check_nested_workouts(psym, cst)
                        nxt.append((cst.copy(), acc + ((("unknown", cant.reason), ptype),)))
            combos = nxt
        out = []
        for cst, pvals in combos:
            if all(isinstance(pv, tuple) and pv[0] == "lit" and isinstance(pv[1], str) and pt == "text" for pv, pt in pvals):
                out.append((cst, ("lit", "".join(pv[1] for pv, _ in pvals))))
                continue
            nst = cst.copy()
            total = LinTerm.num(0)
            for pv, pt in pvals:
                total = total + self._part_formatted_len(nst, pv, pt)
            vid = nst.fresh_var("text", "text", "combined text", source="str_op")
            nst.str_lens[vid] = total
            out.append((nst, ("sym", vid)))
        return out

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
                    state._copy_from(b)
            except _CantTell:
                pass
            finally:
                if saved is _MISSING:
                    state.env.pop(owner_slot, None)
                else:
                    state.env[owner_slot] = saved

    @staticmethod
    def _origins_of(state, slot):
        return getattr(state.env, "origins", {}).get(slot, METHOD_ORIGINS)

    @staticmethod
    def _set_origins(state, slot, origins):
        if not isinstance(state.env, Variables):
            state.env = Variables(state.env)
        state.env.origins[slot] = frozenset(origins)

    def _method_origins(self, state, spec):
        """Every origin the value described by an SMethodOrigin may have."""
        if spec is None:
            return METHOD_ORIGINS
        if spec.copied is not None:
            return self._origins_of(state, spec.copied)
        if not spec.parts:
            return spec.origins
        parts = [self._method_origins(state, part) for part in spec.parts]
        found = set()
        if any("model_inferred" in part for part in parts):
            found.add("model_inferred")
        if not any(part == {"model_inferred"} for part in parts):
            if any(part - {None, "model_inferred"} for part in parts):
                found.add("rule_derived")
            if all(None in part for part in parts):
                found.add(None)
        if spec.optional:
            found.add(None)
        return frozenset(found)

    def _split_cond(self, cond, truth, state, answer_val=None):
        if isinstance(cond, SHasOrigin):
            origins = self._origins_of(state, cond.slot)
            left = origins & {cond.origin} if truth else origins - {cond.origin}
            if not left:
                return []
            narrowed = state.copy()
            self._set_origins(narrowed, cond.slot, left)
            return [narrowed]
        if isinstance(cond, SPatchWorldSame):
            witness = state.patch_facts["roundtrips"].get((cond.world_id, cond.snapshot_slot))
            ref = state.patch_facts["snapshots"].get(cond.snapshot_slot)
            current = state.patch_facts["current"].get(cond.world_id)
            if (witness is None or ref != (cond.world_id, witness.snapshot_id) or current is None
                    or current[:2] != (cond.snapshot_slot, witness.snapshot_id)):
                raise _CantTell("a validated uninterrupted patch round trip is not known", cond.line)
            return [state] if truth else []
        if isinstance(cond, SIsOrdered):
            self._check_order_keys(cond.keys, state)
            return self._split_is_ordered(cond, truth, state, answer_val)
        if cond is None:
            raise _CantTell("I can't follow this condition yet")
        if isinstance(cond, SUnknown):
            self._check_nested_workouts(cond, state)
            raise _CantTell(cond.reason)
        if isinstance(cond, SKnowledgeCheck):
            out = []
            for st, value in self._eval_expr_branches(cond, state, answer_val):
                if not (isinstance(value, tuple) and value[0] == "lit" and isinstance(value[1], bool)):
                    raise _CantTell("the knowledge condition is not a plain yes or no")
                if value[1] == truth:
                    out.append(st)
            return out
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
        if isinstance(cond, SIntervalCondition):
            out = []
            opposite = {"<": ">=", "<=": ">", ">": "<=", ">=": "<"}
            for st1, value in self._eval_expr_branches(cond.value, state, answer_val):
                for st2, threshold in self._eval_expr_branches(cond.threshold, st1, answer_val):
                    if value[0] != "rat" or threshold[0] != "rat":
                        raise _CantTell("this interval comparison is not numeric", cond.line)
                    symbolic_vids = set(value[1].coeffs) | set(threshold[1].coeffs)
                    sources = [st2.metas[vid].source if vid < len(st2.metas) else "" for vid in symbolic_vids]
                    known_ends = not st2.approx_used and all(source == "interval" for source in sources)
                    if not threshold[1].is_const():
                        raise _CantTell("the interval comparison threshold is not known exactly", cond.line)
                    if not known_ends:
                        out.extend(self._split_open_interval(st2, value[1], cond, threshold[1].const,
                                                             opposite[cond.op], truth))
                        continue
                    if cond.mode == "could":
                        probe = st2.copy()
                        probe.add_lin(value[1], cond.op, threshold[1].const)
                        holds = probe.can_hold()
                    elif cond.mode == "always":
                        probe = st2.copy()
                        probe.add_lin(value[1], opposite[cond.op], threshold[1].const)
                        holds = not probe.can_hold()
                    else:
                        raise _CantTell("this interval comparison mode is not supported", cond.line)
                    if holds == truth:
                        out.append(st2)
            return out
        if isinstance(cond, SBetween):
            both = SBool("and", (SCmp(">=", cond.val, cond.lo), SCmp("<=", cond.val, cond.hi)))
            return self._split_cond(both, truth, state, answer_val)
        if isinstance(cond, SIn):
            parts = tuple(SCmp("==", cond.val, opt) for opt in cond.options)
            return self._split_cond(SBool("or", parts), truth, state, answer_val)
        if isinstance(cond, SIsNone):
            tgt = cond.target
            if isinstance(tgt, SField) and tgt.type_.endswith("?"):
                out = []
                for st, owner_val in self._eval_expr_branches(tgt.target, state, answer_val):
                    if owner_val[0] == "thing":
                        tid = owner_val[1]
                        key = self._field_key(st, tid, tgt.prop)
                        if key not in st.fields or (isinstance(st.fields.get(key), tuple) and st.fields[key][0] == "unknown"):
                            nst = st.copy()
                            if truth:
                                nst.fields[key] = ("lit", None)
                            else:
                                plain = tgt.type_[:-1]
                                label = f"{self._thing_label(nst, tid)}'s {tgt.prop}"
                                val = self._make_unknown_for_type(nst, plain, label, source="field")
                                nst.fields[key] = val
                                if val[0] == "thing":
                                    self._assume_rules_for_thing(nst, val[1])
                            if nst.can_hold():
                                if not truth:
                                    self._apply_grounded_value_fact(tgt, nst, answer_val)
                                out.append(nst)
                            continue
                    out.extend(self._split_cond(SCmp("==", tgt, SConst(None, "nothing")), truth, st, answer_val))
                return out
            if isinstance(tgt, SVar) and tgt.type_.endswith("?") and (tgt.slot not in state.env or (isinstance(state.env.get(tgt.slot), tuple) and state.env[tgt.slot][0] == "unknown")):
                nst = state.copy()
                if truth:
                    nst.env[tgt.slot] = ("lit", None)
                else:
                    plain = tgt.type_[:-1]
                    val = self._make_unknown_for_type(nst, plain, nice_label(tgt.name), source="var")
                    nst.env[tgt.slot] = val
                    if val[0] == "thing":
                        self._assume_rules_for_thing(nst, val[1])
                return [nst] if nst.can_hold() else []
            branches = self._split_cond(SCmp("==", cond.target, SConst(None, "nothing")), truth, state, answer_val)
            if not truth and isinstance(tgt, SField):
                for branch in branches:
                    self._apply_grounded_value_fact(tgt, branch, answer_val)
            if not truth and isinstance(tgt, SVar):
                fact = state.recognition_thresholds.get(tgt.slot)
                if fact is not None:
                    likelihood_slot, threshold = fact
                    narrowed = []
                    for branch in branches:
                        likelihood = branch.env.get(likelihood_slot)
                        if isinstance(likelihood, tuple) and likelihood[0] == "rat":
                            branch.add_lin(likelihood[1], ">=", threshold)
                        if branch.can_hold():
                            narrowed.append(branch)
                    branches = narrowed
            return branches
        if isinstance(cond, SIsWhole):
            out = []
            for st, val in self._eval_expr_branches(cond.target, state, answer_val):
                if val[0] != "rat":
                    raise _CantTell("checking whether a non-number is a whole number")
                term = val[1]
                if self._is_whole_term(st, term):
                    if truth:
                        out.append(st)
                    continue
                if term.is_const():
                    if not truth:
                        out.append(st)
                    continue
                if truth:
                    nst = st.copy()
                    if len(term.coeffs) == 1 and term.const.denominator == 1:
                        (vid, coeff), = term.coeffs.items()
                        if abs(coeff) == 1:
                            nst.whole_vids.add(vid)
                        else:
                            wvid = nst.fresh_var("rat", "number", "whole number", source="whole", whole=True)
                            nst.add_lin(term, "==", LinTerm.var(wvid))
                    else:
                        wvid = nst.fresh_var("rat", "number", "whole number", source="whole", whole=True)
                        nst.add_lin(term, "==", LinTerm.var(wvid))
                    if nst.can_hold():
                        out.append(nst)
                else:
                    nst = st.copy()
                    nst.not_whole_terms.append(term)
                    if nst.can_hold():
                        out.append(nst)
            return out
        if isinstance(cond, SPositions):
            return split_positions(self, cond, truth, state, answer_val)
        if isinstance(cond, SIsPermutation):
            return split_permutation(self, cond, truth, state, answer_val)
        if isinstance(cond, SInColl):
            return self._split_in_coll(cond, truth, state, answer_val)
        if isinstance(cond, SQuantifiedPair):
            return split_double_universal(self, cond, truth, state, answer_val)
        if isinstance(cond, SQuant):
            return self._split_quant(cond, truth, state, answer_val)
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
                klife = getattr(self.compiler, "kind_lifecycles", {}).get(kind_key)
                if klife is not None and cond.adj in self.compiler.choice_sets[klife.choice_set].choices:
                    cs = self.compiler.choice_sets[klife.choice_set]
                    disp = dict(zip(cs.choices, cs.displays))[cond.adj]
                    fkey = (tid, klife.prop_name)
                    if fkey not in st.fields:
                        st.fields[fkey] = self._make_unknown_for_type(
                            st, klife.choice_set, f"{self._thing_label(st, tid)}'s state", source="field"
                        )
                    cur_v = st.fields[fkey]
                    if isinstance(cur_v, tuple) and cur_v[0] == "unknown":
                        raise _CantTell(cur_v[1])
                    nst = st.copy()
                    if truth:
                        nst.add_eq(cur_v, ("lit", disp))
                    else:
                        nst.add_neq(cur_v, ("lit", disp))
                    sat = nst.can_hold()
                    if sat:
                        out.append(nst)
                    continue
                adj_obj = _meaning(K.adjectives, cond.adj) if K is not None else None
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
                if nst.can_hold():
                    out.append(nst)
            return out
        if isinstance(cond, SCmp):
            return self._split_cmp(cond, truth, state, answer_val)
        if isinstance(cond, STextTest):
            return self._split_text_test(cond, truth, state, answer_val)
        raise _CantTell("I can't follow this condition yet")

    def _split_text_test(self, cond, truth, state, answer_val):
        out = []
        for left_state, text in self._eval_expr_branches(cond.left, state, answer_val):
            for st, part in self._eval_expr_branches(cond.right, left_state, answer_val):
                if not all(isinstance(value, tuple) and value[0] in ("lit", "sym") for value in (text, part)):
                    raise _CantTell("comparing a text I can't follow yet")
                known = self._known_text_test(st, cond.op, text, part)
                if known is None:
                    st = st.copy()
                    st.text_facts[cond.op, text, part] = truth
                if known in (None, truth):
                    out.append(st)
        return out

    @staticmethod
    def _known_text_test(state, op, text, part):
        """Whether `text` passes the test, from its value or from the tests it passed before."""
        texts, parts = {text}, {part}
        for a, b in state.eqs:
            for same, value in ((texts, text), (parts, part)):
                if value == a:
                    same.add(b)
                elif value == b:
                    same.add(a)
        whole = next((value[1] for value in texts if value[0] == "lit"), None)
        wanted = next((value[1] for value in parts if value[0] == "lit"), None)
        if whole is not None and wanted is not None:
            return TEXT_TESTS[op](whole, wanted)
        if wanted == "" or text == part:
            return True
        for (test, tested, piece), passed in state.text_facts.items():
            if tested not in texts:
                continue
            if piece in parts and (test == op or passed and op == "contains" or not passed and test == "contains"):
                return passed
            if wanted is None or piece[0] != "lit":
                continue
            if passed and (op == "contains" or op == test) and TEXT_TESTS[op](piece[1], wanted):
                return True
            if passed and op == test != "contains" and not TEXT_TESTS[op](wanted, piece[1]):
                return False
            if not passed and (test == "contains" or op == test) and TEXT_TESTS[test](wanted, piece[1]):
                return False
        return None

    def _split_quant(self, cond, truth, state, answer_val):
        if cond.domain == "coll":
            out = []
            for st, cv in self._eval_expr_branches(cond.coll_sym, state, answer_val):
                if not (isinstance(cv, tuple) and cv[0] == "coll" and cv[1] in st.colls):
                    raise _CantTell("quantifying over a collection I can't follow yet")
                info = st.colls[cv[1]]
                if self._provably_holds_lin(st, info.len_term, "<=", Fraction(0)):
                    holds = cond.quant in ("every", "no")
                    if holds == truth:
                        out.append(st)
                    continue
                if info.exact_members:
                    items = info.known_in
                    if len(items) > MAX_FINITE_QUANTIFIER_ITEMS:
                        raise _CantTell("the finite collection has more than 64 items to check")
                    if cond.quant == "every":
                        if truth:
                            cur = [st]
                            for it in items:
                                nxt = []
                                for s0 in cur:
                                    s1 = s0.copy()
                                    saved = s1.env.get(cond.var_slot, _MISSING)
                                    s1.env[cond.var_slot] = it
                                    for s2 in self._split_cond(cond.body_cond, True, s1, answer_val):
                                        if saved is _MISSING:
                                            s2.env.pop(cond.var_slot, None)
                                        else:
                                            s2.env[cond.var_slot] = saved
                                        nxt.append(s2)
                                cur = nxt
                                if len(cur) > self.path_budget:
                                    raise _CantTell("checking every item exceeds the proof path limit")
                            out.extend(cur)
                        else:
                            for it in items:
                                s1 = st.copy()
                                saved = s1.env.get(cond.var_slot, _MISSING)
                                s1.env[cond.var_slot] = it
                                for s2 in self._split_cond(cond.body_cond, False, s1, answer_val):
                                    if saved is _MISSING:
                                        s2.env.pop(cond.var_slot, None)
                                    else:
                                        s2.env[cond.var_slot] = saved
                                    s2.quantifier_witnesses[cond.var_slot] = it
                                    out.append(s2)
                                    if len(out) > self.path_budget:
                                        raise _CantTell("finding a counterexample item exceeds the proof path limit")
                    elif cond.quant == "no":
                        neg = SNot(cond.body_cond)
                        sub = SQuant("every", "coll", coll_sym=cond.coll_sym, var_slot=cond.var_slot, body_cond=neg, line=cond.line)
                        out.extend(self._split_quant(sub, truth, st, answer_val))
                    else:
                        if truth:
                            for it in items:
                                s1 = st.copy()
                                saved = s1.env.get(cond.var_slot, _MISSING)
                                s1.env[cond.var_slot] = it
                                for s2 in self._split_cond(cond.body_cond, True, s1, answer_val):
                                    if saved is _MISSING:
                                        s2.env.pop(cond.var_slot, None)
                                    else:
                                        s2.env[cond.var_slot] = saved
                                    out.append(s2)
                        else:
                            cur = [st]
                            for it in items:
                                nxt = []
                                for s0 in cur:
                                    s1 = s0.copy()
                                    saved = s1.env.get(cond.var_slot, _MISSING)
                                    s1.env[cond.var_slot] = it
                                    for s2 in self._split_cond(cond.body_cond, False, s1, answer_val):
                                        if saved is _MISSING:
                                            s2.env.pop(cond.var_slot, None)
                                        else:
                                            s2.env[cond.var_slot] = saved
                                        nxt.append(s2)
                                cur = nxt
                            out.extend(cur)
                    continue
                elem_t = None
                if info.type_.startswith("list of "):
                    elem_t = info.type_[len("list of "):]
                elif info.type_.startswith("set of "):
                    elem_t = info.type_[len("set of "):]
                if cond.quant in ("every", "no") and elem_t:
                    probe = st.copy()
                    try:
                        fv = self._unknown_item(probe, elem_t)
                        for same in {cv[1], *info.permutation_group} & probe.colls.keys():
                            held = probe.colls[same]
                            probe.colls[same] = replace(held, known_in=(*held.known_in, fv))
                        probe_states = self._assume_item_facts([probe], info.item_facts, fv, answer_val)
                        probe_states = use_pair_rules(self, cv[1], probe_states, (fv,))
                        target_c = cond.body_cond if cond.quant == "every" else SNot(cond.body_cond)
                        all_hold = True
                        for ps in probe_states:
                            ps.env[cond.var_slot] = fv
                            if self._split_cond(target_c, False, ps, answer_val):
                                all_hold = False
                                break
                        if all_hold:
                            if truth:
                                out.append(st)
                            continue
                        if truth:
                            out.extend(self._assume_every_item(cond, target_c, cv[1], st, answer_val))
                            continue
                    except _CantTell:
                        pass
                raise _CantTell("I can't follow every item in that collection yet")
            return self._dedup_states(out)
        if cond.domain in ("kind", "exists"):
            want_absent = (cond.quant == "no" and truth) or (cond.quant == "some" and not truth)
            if want_absent and cond.eq_prop is not None and cond.eq_expr is not None:
                out = []
                for st, eq_val in self._eval_expr_branches(cond.eq_expr, state, answer_val):
                    nst = st.copy()
                    nst.absent_unique.append((cond.kind_name, cond.eq_prop, eq_val))
                    for tid, k in list(nst.thing_kinds.items()):
                        if self._is_subkind(k, cond.kind_name):
                            oval = nst.fields.get((tid, cond.eq_prop))
                            if oval is not None and self._provably_eq_vals(nst, oval, eq_val):
                                nst = None
                                break
                    if nst is not None:
                        out.append(nst)
                return out
            if cond.quant in ("every", "no") and cond.body_cond is not None:
                target_c = cond.body_cond if cond.quant == "every" else SNot(cond.body_cond)
                probe = state.copy()
                try:
                    fv = self._make_unknown_for_type(probe, cond.kind_name, f"a {cond.kind_name}", source="var")
                    if fv[0] == "thing":
                        self._assume_rules_for_thing(probe, fv[1])
                        for adj_name in cond.adjs:
                            probe.adjs[(fv[1], adj_name)] = ("lit", True)
                    probe.env[cond.var_slot] = fv
                    bad = self._split_cond(target_c, False, probe, answer_val)
                    if not bad:
                        return [state] if truth else []
                except _CantTell:
                    pass
                known_tids = [tid for tid, k in state.thing_kinds.items() if self._is_subkind(k, cond.kind_name)]
                for tid in known_tids:
                    if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                        continue
                    s1 = state.copy()
                    s1.env[cond.var_slot] = ("thing", tid)
                    try:
                        viol = self._split_cond(target_c, False, s1, answer_val)
                        sat = self._split_cond(target_c, True, s1.copy(), answer_val)
                    except _CantTell:
                        continue
                    if viol and not sat:
                        return [] if truth else [state]
                if self.in_top_level and not self._is_kind_open(state, cond.kind_name):
                    if not known_tids:
                        return [state] if truth else []
                    if truth:
                        cur = [state]
                        for tid in known_tids:
                            if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                                continue
                            nxt = []
                            for s0 in cur:
                                s1 = s0.copy()
                                saved = s1.env.get(cond.var_slot, _MISSING)
                                s1.env[cond.var_slot] = ("thing", tid)
                                for s2 in self._split_cond(target_c, True, s1, answer_val):
                                    if saved is _MISSING:
                                        s2.env.pop(cond.var_slot, None)
                                    else:
                                        s2.env[cond.var_slot] = saved
                                    nxt.append(s2)
                            cur = nxt
                        return self._dedup_states(cur)
                    out = []
                    for tid in known_tids:
                        if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                            continue
                        s1 = state.copy()
                        saved = s1.env.get(cond.var_slot, _MISSING)
                        s1.env[cond.var_slot] = ("thing", tid)
                        for s2 in self._split_cond(target_c, False, s1, answer_val):
                            if saved is _MISSING:
                                s2.env.pop(cond.var_slot, None)
                            else:
                                s2.env[cond.var_slot] = saved
                            out.append(s2)
                    return self._dedup_states(out)
                return [state] if (cond.eq_prop is not None and not truth) else self._cant_tell_quant()
            if cond.quant == "some":
                known_tids = [tid for tid, k in state.thing_kinds.items() if self._is_subkind(k, cond.kind_name)]
                for tid in known_tids:
                    if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                        continue
                    if cond.body_cond is None:
                        return [state] if truth else []
                    s1 = state.copy()
                    s1.env[cond.var_slot] = ("thing", tid)
                    try:
                        sat = self._split_cond(cond.body_cond, True, s1, answer_val)
                        viol = self._split_cond(cond.body_cond, False, s1.copy(), answer_val)
                    except _CantTell:
                        continue
                    if sat and not viol:
                        return [state] if truth else []
                if self.in_top_level and not self._is_kind_open(state, cond.kind_name):
                    if not known_tids:
                        return [] if truth else [state]
                    if truth:
                        out = []
                        for tid in known_tids:
                            if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                                continue
                            s1 = state.copy()
                            saved = s1.env.get(cond.var_slot, _MISSING)
                            s1.env[cond.var_slot] = ("thing", tid)
                            for s2 in self._split_cond(cond.body_cond, True, s1, answer_val):
                                if saved is _MISSING:
                                    s2.env.pop(cond.var_slot, None)
                                else:
                                    s2.env[cond.var_slot] = saved
                                out.append(s2)
                        return self._dedup_states(out)
                    cur = [state]
                    for tid in known_tids:
                        if cond.adjs and not all(state.adjs.get((tid, a)) == ("lit", True) for a in cond.adjs):
                            continue
                        nxt = []
                        for s0 in cur:
                            s1 = s0.copy()
                            saved = s1.env.get(cond.var_slot, _MISSING)
                            s1.env[cond.var_slot] = ("thing", tid)
                            for s2 in self._split_cond(cond.body_cond, False, s1, answer_val):
                                if saved is _MISSING:
                                    s2.env.pop(cond.var_slot, None)
                                else:
                                    s2.env[cond.var_slot] = saved
                                nxt.append(s2)
                        cur = nxt
                    return self._dedup_states(cur)
                if not truth:
                    return [state]
                if cond.eq_prop is not None:
                    return [state]
                raise _CantTell("I can't tell whether such a thing exists in every world")
        raise _CantTell("I can't follow this quantified condition yet")

    @staticmethod
    def _cant_tell_quant():
        raise _CantTell("I can't tell whether this holds for every thing in the world")

    def _split_in_coll(self, cond, truth, state, answer_val):
        out = []
        for st1, nv in self._eval_expr_branches(cond.needle, state, answer_val):
            for st2, cv in self._eval_expr_branches(cond.container, st1, answer_val):
                if not (isinstance(cv, tuple) and cv[0] == "coll" and cv[1] in st2.colls):
                    raise _CantTell("checking membership in a collection I can't follow yet")
                cid = cv[1]
                info = st2.colls[cid]
                group = info.permutation_group or (cid,)
                peers = [(peer_id, st2.colls[peer_id]) for peer_id in group if peer_id in st2.colls]
                known_in = tuple(value for _, peer in peers for value in peer.known_in)
                known_out = tuple(value for _, peer in peers for value in peer.known_out)
                exact_peer = next((peer for _, peer in peers if peer.exact_members), None)
                if any(self._provably_eq_vals(st2, nv, m) for m in known_in):
                    if truth:
                        out.append(st2)
                    continue
                if (any(self._provably_eq_vals(st2, nv, m) for m in known_out)
                        or self._provably_holds_lin(st2, info.len_term, "<=", Fraction(0))
                        or (exact_peer is not None
                            and all(self._provably_neq_vals(st2, nv, m) for m in exact_peer.known_in))):
                    if not truth:
                        out.append(st2)
                    continue
                if exact_peer is not None:
                    if truth:
                        rem = [st2]
                        for m in exact_peer.known_in:
                            nxt_rem = []
                            for rs in rem:
                                out.extend(self._split_val_cmp(rs.copy(), "==", nv, m, answer_val))
                                nxt_rem.extend(self._split_val_cmp(rs.copy(), "!=", nv, m, answer_val))
                            rem = nxt_rem
                    else:
                        cur = [st2]
                        for m in info.known_in:
                            nxt = []
                            for rs in cur:
                                nxt.extend(self._split_val_cmp(rs.copy(), "!=", nv, m, answer_val))
                            cur = nxt
                        out.extend(cur)
                    continue
                if truth:
                    nst = st2.copy()
                    nst.add_lin(info.len_term, ">=", Fraction(1))
                    for peer_id, peer in peers:
                        nst.colls[peer_id] = replace(peer, known_in=peer.known_in + (nv,))
                    if nst.can_hold():
                        out.append(nst)
                else:
                    cur = [st2]
                    for m in known_in:
                        nxt = []
                        for rs in cur:
                            nxt.extend(self._split_val_cmp(rs.copy(), "!=", nv, m, answer_val))
                        cur = nxt
                    for rs in cur:
                        for peer_id, peer in peers:
                            rs.colls[peer_id] = replace(peer, known_out=peer.known_out + (nv,))
                        out.append(rs)
        return out

    def _split_val_cmp(self, st2, op, lv, rv, answer_val):
        out = []
        if lv[0] == "list_item" or rv[0] == "list_item":
            if op not in ("==", "!="):
                raise _CantTell("the order of list items has not been proved")
            if lv == rv:
                return [st2] if op == "==" else []
            if lv[0] == "list_item" and rv == ("lit", None):
                return [st2] if op == "!=" else []
            if rv[0] == "list_item" and lv == ("lit", None):
                return [st2] if op == "!=" else []
            raise _CantTell("the first item is not ordered by the proof system")
        if lv[0] == "real_bounds" or rv[0] == "real_bounds":
            if op not in ("<", "<=", ">", ">="):
                raise _CantTell("bounded approximate arithmetic cannot certify equality or inequality")
            if lv[0] == "real_bounds" and rv[0] == "rat":
                low = Fraction.from_float(lv[1].low)
                high = Fraction.from_float(lv[1].high)
                if rv[1].is_const():
                    threshold_low = threshold_high = rv[1].const
                else:
                    threshold_low, _, threshold_high, _ = self._term_bounds(st2, rv[1])
                    if threshold_low is None or threshold_high is None:
                        raise _CantTell("bounded approximate comparison needs finite threshold bounds")
                always_true = {"<": high < threshold_low, "<=": high <= threshold_low,
                               ">": low > threshold_high, ">=": low >= threshold_high}[op]
                always_false = {"<": low >= threshold_high, "<=": low > threshold_high,
                                ">": high <= threshold_low, ">=": high < threshold_low}[op]
            elif rv[0] == "real_bounds" and lv[0] == "rat":
                low = Fraction.from_float(rv[1].low)
                high = Fraction.from_float(rv[1].high)
                if lv[1].is_const():
                    threshold_low = threshold_high = lv[1].const
                else:
                    threshold_low, _, threshold_high, _ = self._term_bounds(st2, lv[1])
                    if threshold_low is None or threshold_high is None:
                        raise _CantTell("bounded approximate comparison needs finite threshold bounds")
                reverse_op = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}[op]
                always_true = {"<": high < threshold_low, "<=": high <= threshold_low,
                               ">": low > threshold_high, ">=": low >= threshold_high}[reverse_op]
                always_false = {"<": low >= threshold_high, "<=": low > threshold_high,
                                ">": high <= threshold_low, ">=": high < threshold_low}[reverse_op]
            else:
                raise _CantTell("bounded approximate comparison needs a known exact threshold")
            if always_true:
                out.append(st2)
            elif not always_false:
                raise _CantTell("real arithmetic rounds at runtime; the conservative approximate bounds do not establish this comparison")
            return out
        if lv == ("lit", None) and rv[0] in ("rat", "thing", "coll"):
            if op == "!=":
                out.append(st2)
            return out
        if rv == ("lit", None) and lv[0] in ("rat", "thing", "coll"):
            if op == "!=":
                out.append(st2)
            return out
        if rv == ("lit", None) and lv[0] == "sym" and lv[1] in st2.nonnull_vids:
            if op == "!=":
                out.append(st2)
            return out
        if lv == ("lit", None) and rv[0] == "sym" and rv[1] in st2.nonnull_vids:
            if op == "!=":
                out.append(st2)
            return out
        if lv[0] == "tagged" and rv[0] == "lit":
            return self._split_val_cmp(st2, op, lv[2], rv, answer_val)
        if rv[0] == "tagged" and lv[0] == "lit":
            return self._split_val_cmp(st2, op, lv, rv[2], answer_val)
        if lv[0] == "tagged" and rv[0] == "sym":
            return self._split_val_cmp(st2, op, lv[2], rv, answer_val)
        if rv[0] == "tagged" and lv[0] == "sym":
            return self._split_val_cmp(st2, op, lv, rv[2], answer_val)
        if lv[0] == "tagged" and rv[0] == "tagged":
            if op not in ("==", "!="):
                raise _CantTell("comparing values that aren't numbers")
            if lv[1] == rv[1]:
                if op == "==":
                    out.append(st2)
                return out
            if lv[2][0] == "lit" and rv[2][0] == "lit" and lv[2][1] != rv[2][1]:
                if op == "!=":
                    out.append(st2)
                return out
            cset = self.compiler.choice_sets.get(lv[3])
            if lv[2][0] == "lit" and rv[2][0] == "lit" and lv[2][1] == rv[2][1] and cset is not None:
                pfields = cset.payloads.get(lv[2][1].lower(), {})
                if not pfields:
                    if op == "==":
                        out.append(st2)
                    return out
                if op == "==":
                    cur = [st2]
                    for fname, ftype in pfields.items():
                        nxt = []
                        for cs in cur:
                            lf = cs.fields.get((lv[1], fname))
                            rf = cs.fields.get((rv[1], fname))
                            if lf is None or rf is None:
                                raise _CantTell("comparing two tagged values")
                            nxt.extend(self._split_val_cmp(cs, "==", lf, rf, answer_val))
                        cur = nxt
                    return cur
                for fname, ftype in pfields.items():
                    lf = st2.fields.get((lv[1], fname))
                    rf = st2.fields.get((rv[1], fname))
                    if lf is None or rf is None:
                        raise _CantTell("comparing two tagged values")
                    out.extend(self._split_val_cmp(st2.copy(), "!=", lf, rf, answer_val))
                return out
            if op == "!=":
                diff_tag = self._split_val_cmp(st2.copy(), "!=", lv[2], rv[2], answer_val)
                if diff_tag:
                    return diff_tag
            raise _CantTell("comparing two tagged values")
        if lv[0] == "date" and rv[0] == "date":
            if op == "!=":
                for sub_op in ("<", ">"):
                    st = st2.copy()
                    st.add_lin(lv[1], sub_op, rv[1])
                    if st.can_hold():
                        out.append(st)
            else:
                st = st2.copy()
                st.add_lin(lv[1], op, rv[1])
                if st.can_hold():
                    out.append(st)
            return out
        if lv[0] == "rat" and rv[0] == "rat":
            if op == "!=":
                for sub_op in ("<", ">"):
                    st = st2.copy()
                    st.add_lin(lv[1], sub_op, rv[1])
                    if st.can_hold():
                        out.append(st)
            else:
                st = st2.copy()
                st.add_lin(lv[1], op, rv[1])
                if st.can_hold():
                    out.append(st)
            return out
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
            return out
        st = st2.copy()
        if op == "==":
            st.add_eq(lv, rv)
        else:
            st.add_neq(lv, rv)
        if st.can_hold():
            out.append(st)
        return out

    def _split_cmp(self, cond, truth, state, answer_val):
        op = cond.op
        if not truth:
            op = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}[op]
        out = []
        for st1, lv in self._eval_expr_branches(cond.left, state, answer_val):
            for st2, rv in self._eval_expr_branches(cond.right, st1, answer_val):
                out.extend(self._split_val_cmp(st2, op, lv, rv, answer_val))
        return out

    def _collect_expr_vids(self, val):
        if isinstance(val, tuple):
            if val[0] in ("rat", "date"):
                return set(val[1].coeffs.keys())
            if val[0] == "sym":
                return {val[1]}
            if val[0] == "tagged":
                return self._collect_expr_vids(val[2])
        return set()

    def _collect_cond_refs(self, cond):
        refs = []

        def walk(node):
            if node is None:
                return
            if isinstance(node, SKnowledgeValue):
                walk(node.value)
            elif isinstance(node, SKnowledgeCheck):
                walk(node.value)
                walk(node.expected)
            elif isinstance(node, SAttributedValue):
                walk(node.speaker)
                walk(node.subject)
            elif isinstance(node, SVar):
                refs.append(("var", node.slot, nice_label(node.name), node.type_))
            elif isinstance(node, SField):
                refs.append(("field", node.target, node.prop, node.type_))
                walk(node.target)
            elif isinstance(node, SAnswer):
                refs.append(("answer", None, "the answer", node.type_))
            elif isinstance(node, SIntervalRange):
                walk(node.low)
                walk(node.high)
            elif isinstance(node, SIntervalCondition):
                walk(node.value)
                walk(node.threshold)
            elif isinstance(node, (SBin, SCmp, STextTest, SMinMax, SOrElse)):
                walk(node.left)
                walk(node.right)
            elif isinstance(node, (SNeg, SAbs, SRealCall, SRealRound, SReadAs, SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SStrLen, SStrTrim, SRound, SMustSucceed)):
                walk(getattr(node, "inner", getattr(node, "target", getattr(node, "expr", None))))
            elif isinstance(node, SBetween):
                walk(node.val)
                walk(node.lo)
                walk(node.hi)
            elif isinstance(node, SBool):
                for p in node.parts:
                    walk(p)
            elif isinstance(node, SIn):
                walk(node.val)
            elif isinstance(node, POSITION_NODES):
                for part in node.parts():
                    walk(part)
            elif isinstance(node, SInColl):
                walk(node.needle)
                walk(node.container)
            elif isinstance(node, SMapGet):
                walk(node.mapping)
                walk(node.key)
            elif isinstance(node, SStrSlice):
                walk(node.expr)
                walk(node.start)
                walk(node.end)
            elif isinstance(node, SStrFirstLast):
                walk(node.count)
                walk(node.expr)
            elif isinstance(node, SRowOf):
                for key in node.keys:
                    walk(key)
            elif isinstance(node, SStrConcat):
                for psym, _ in node.parts:
                    walk(psym)
            elif isinstance(node, SQuantifiedPair):
                walk(node.body_cond)
            elif isinstance(node, SQuant):
                walk(node.body_cond)
            elif isinstance(node, SCond):
                walk(node.cond)
                walk(node.then_expr)
                walk(node.else_expr)

        walk(cond)
        return refs

    def _eval_concrete_val(self, val, model, type_):
        if isinstance(val, tuple):
            if val[0] in ("rat", "date"):
                return _format_val(val[1].eval(model), type_)
            if val[0] == "lit":
                return _format_val(val[1], type_)
            if val[0] == "sym":
                return _format_val(model.get(val[1]), type_)
            if val[0] == "tagged":
                return self._eval_concrete_val(val[2], model, type_)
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
            elif kind == "var" and (target in state.env or target in state.quantifier_witnesses):
                sv = state.env.get(target, state.quantifier_witnesses.get(target))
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
                    tid = tpairs[0][1][1] if len(tpairs) == 1 and isinstance(tpairs[0][1], tuple) and tpairs[0][1][0] in ("thing", "tagged") else None
                    pairs = self._eval_expr_branches(SField(target, label, type_), state.copy(), answer_val)
                    if len(pairs) == 1:
                        _, fv = pairs[0]
                        if isinstance(fv, tuple) and fv[0] != "unknown":
                            if isinstance(target, SAnswer):
                                flabel = f"the answer's {label}"
                            elif tid is not None:
                                flabel = f"{self._thing_label(state, tid)}'s {label}"
                            elif isinstance(target, SVar):
                                flabel = f"{nice_label(target.name)}'s {label}"
                            elif isinstance(target, SConst) and isinstance(target.value, str):
                                flabel = f"{self._thing_label(state, target.value)}'s {label}"
                            else:
                                flabel = label
                            old_fv = state.old_fields.get((tid, label)) if tid is not None else None
                            same_as_input = (
                                fv[0] == "rat" and len(fv[1].coeffs) == 1 and fv[1].const == 0
                                and next(iter(fv[1].coeffs)) < len(state.metas)
                                and state.metas[next(iter(fv[1].coeffs))].label == flabel
                                and (old_fv is None or fv == old_fv)
                            )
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
        raw_inputs = [m for m in state.metas if m.source in ("role", "field", "ask", "model", "var", "adj",
                                                               "proposal_readability")
                      and m.vid in model and m.vid in used_vids]
        if not raw_inputs and not filter_inputs:
            raw_inputs = [m for m in state.metas if m.source in ("role", "field", "ask", "model", "var", "adj",
                                                                   "proposal_readability")
                          and m.vid in model]
        earliest_by_label = {}
        for m in raw_inputs:
            earliest_by_label.setdefault(m.label, m)
        inputs = list(earliest_by_label.values())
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
                if m.source == "proposal_candidate_unreadable":
                    continue
                if m.source == "proposal_readability":
                    when_parts.append("a usable reply reaches the acceptance check" if val
                                      else "no usable reply reaches the acceptance check")
                    continue
                if m.source == "adj":
                    if val:
                        when_parts.append(m.label)
                    else:
                        when_parts.append(m.label.replace(" is ", " is not ", 1))
                    continue
                shown = _shown.value_of(self.compiler, m.label, _format_val(val, m.type_))
                if m.source == "model":
                    when_parts.append(f"the model replies {shown} for {m.label}")
                elif m.label in conseq_labels:
                    when_parts.append(f"{m.label} starts at {shown}")
                else:
                    when_parts.append(f"{m.label} is {shown}")

        conseq = []
        for label, shown, verb in raw_conseq:
            shown = _shown.value_of(self.compiler, label, shown)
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

    def _describe_unmet(self, state, model, cond, opening, text, start, line):
        parts, named = self._flatten_conjunction(cond), "that"
        said = text.split(" and ")
        if len(parts) > 1 and len(said) == len(parts):
            for at, part in enumerate(parts):
                leading = part if not at else SBool("and", tuple(parts[:at + 1]))
                if self._check_cond_holds(leading, [start.copy()], line, lambda *seen: "").status != "holds":
                    cond, named = part, f'"{said[at]}"'
                    break
        header = f"{opening}{named} may not hold."
        read = self._values_read(state, model, cond)
        if not read:
            return self._describe_failure(state, model, cond, header, filter_inputs=True)
        return f"{header} This fails when {_join_english(read)}."

    def _values_read(self, state, model, cond):
        """What the things a condition reads hold, in the case that breaks it."""
        found = {}

        def branch(node, at):
            pairs = self._eval_expr_branches(node, at.copy(), None)
            return pairs[0] if len(pairs) == 1 else (at, ("unknown", None))

        def said(at, value, type_):
            if value[0] == "thing":
                label = self._thing_label(at, value[1])
                return "not nothing" if "'s " in str(label) else label
            if value[0] == "lit" and value[1] is None:
                return "nothing"
            return self._eval_concrete_val(value, model, type_)

        def note(label, text):
            if text is not None:
                found.setdefault(label, f"{label} is {_shown.value_of(self.compiler, label, text)}")

        def walk(node, at):
            if isinstance(node, SAdj):
                at, target = branch(node.target, at)
                if target[0] != "thing":
                    return
                K = self.compiler.kinds.get(at.thing_kinds.get(target[1]) or node.kind)
                adj = _meaning(K.adjectives, node.adj) if K is not None else None
                if adj is not None and not adj.stored and getattr(adj, "sym", None) is not None:
                    bound = at.copy()
                    bound.env[getattr(adj, "owner_kind", None) or node.kind] = target
                    walk(adj.sym, bound)
                    return
                holds = bool(self._split_cond(node, True, at.copy()))
                if holds != bool(self._split_cond(node, False, at.copy())):
                    label = f"{self._thing_label(at, target[1])} is"
                    found.setdefault(label, f"{label} {'' if holds else 'not '}{node.adj}")
                return
            if isinstance(node, SField):
                walk(node.target, at)
                owner_state, owner = branch(node.target, at)
                value_state, value = branch(node, owner_state)
                if owner[0] == "thing":
                    note(f"{self._thing_label(owner_state, owner[1])}'s {node.prop}",
                         said(value_state, value, node.type_))
                return
            if isinstance(node, SVar):
                value = at.env.get(node.slot)
                if isinstance(value, tuple) and value[0] not in ("thing", "unknown"):
                    note(nice_label(node.name), said(at, value, node.type_))
                return
            for child in node if isinstance(node, tuple) else (
                    getattr(node, one.name) for one in getattr(node, "__dataclass_fields__", {}).values()):
                walk(child, at)

        try:
            walk(cond, state)
        except _CantTell:
            return []
        return list(found.values())

    def _flatten_conjunction(self, cond):
        if isinstance(cond, SBool) and cond.op == "and":
            out = []
            for p in cond.parts:
                out.extend(self._flatten_conjunction(p))
            return out
        return [cond]

    def _is_disjunctive_cond(self, cond):
        if isinstance(cond, SBool) and cond.op == "or":
            return True
        if isinstance(cond, SIn) and len(cond.options) > 1:
            return True
        if isinstance(cond, SCmp) and cond.op == "!=":
            return True
        if isinstance(cond, SNot):
            inner = cond.inner
            if isinstance(inner, SBool) and inner.op == "and":
                return True
            if isinstance(inner, SBetween):
                return True
        return False

    def _snapshot_for_clause(self, clause, sub, answer_val):
        env_snap = {}
        fields_snap = {}
        old_env_snap = {}
        old_fields_snap = {}
        keys = set()

        def note_val(v):
            if isinstance(v, tuple):
                if v[0] == "rat":
                    keys.update(("vid", vid) for vid in v[1].coeffs)
                elif v[0] == "sym":
                    keys.add(("vid", v[1]))
                elif v[0] == "thing":
                    keys.add(("tid", v[1]))
                elif v[0] == "tagged":
                    keys.add(("tid", v[1]))
                    note_val(v[2])
                elif v[0] == "coll":
                    keys.add(("cid", v[1]))
                    if v[1] in sub.colls:
                        keys.update(("vid", vid) for vid in sub.colls[v[1]].len_term.coeffs)

        if answer_val is not None:
            note_val(answer_val)

        def walk(node):
            if node is None:
                return
            if isinstance(node, SVar):
                if node.slot in sub.env:
                    env_snap[node.slot] = sub.env[node.slot]
                    note_val(sub.env[node.slot])
            elif isinstance(node, SOldVar):
                if node.slot in sub.old_env:
                    old_env_snap[node.slot] = sub.old_env[node.slot]
                    note_val(sub.old_env[node.slot])
            elif isinstance(node, SField):
                walk(node.target)
                tid = None
                if isinstance(node.target, SVar) and node.target.slot in sub.env:
                    tv = sub.env[node.target.slot]
                    if isinstance(tv, tuple) and tv[0] in ("thing", "tagged"):
                        tid = tv[1]
                elif isinstance(node.target, SConst) and isinstance(node.target.value, str):
                    tid = node.target.value
                elif isinstance(node.target, SAnswer) and isinstance(answer_val, tuple) and answer_val[0] in ("thing", "tagged"):
                    tid = answer_val[1]
                if tid is not None:
                    keys.add(("tid", tid))
                    if (tid, node.prop) in sub.fields:
                        fields_snap[(tid, node.prop)] = sub.fields[(tid, node.prop)]
                        note_val(sub.fields[(tid, node.prop)])
            elif isinstance(node, SOldField):
                walk(node.target)
                tid = None
                if isinstance(node.target, SVar) and node.target.slot in sub.env:
                    tv = sub.env[node.target.slot]
                    if isinstance(tv, tuple) and tv[0] in ("thing", "tagged"):
                        tid = tv[1]
                elif isinstance(node.target, SConst) and isinstance(node.target.value, str):
                    tid = node.target.value
                if tid is not None:
                    keys.add(("tid", tid))
                    if (tid, node.prop) in sub.old_fields:
                        old_fields_snap[(tid, node.prop)] = sub.old_fields[(tid, node.prop)]
                        note_val(sub.old_fields[(tid, node.prop)])
            elif isinstance(node, (SBin, SCmp, STextTest, SMinMax, SOrElse)):
                walk(node.left)
                walk(node.right)
            elif isinstance(node, (SNeg, SAbs, SRealCall, SRealRound, SReadAs, SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SStrLen, SStrTrim, SRound, SMustSucceed)):
                walk(getattr(node, "inner", getattr(node, "target", getattr(node, "expr", None))))
            elif isinstance(node, SBetween):
                walk(node.val)
                walk(node.lo)
                walk(node.hi)
            elif isinstance(node, SBool):
                for p in node.parts:
                    walk(p)
            elif isinstance(node, SIn):
                walk(node.val)
            elif isinstance(node, POSITION_NODES):
                for part in node.parts():
                    walk(part)
            elif isinstance(node, SInColl):
                walk(node.needle)
                walk(node.container)
            elif isinstance(node, SMapGet):
                walk(node.mapping)
                walk(node.key)
            elif isinstance(node, SCond):
                walk(node.cond)
                walk(node.then_expr)
                walk(node.else_expr)

        walk(clause)
        return (clause, env_snap, fields_snap, old_env_snap, old_fields_snap, answer_val, frozenset(keys))

    def _eval_deferred_entry(self, st, entry):
        clause, env_snap, fields_snap, old_env_snap, old_fields_snap, ans_val, _ = entry
        sub = st.copy()
        orig_env = dict(sub.env)
        orig_fields = dict(sub.fields)
        orig_old_env = dict(sub.old_env)
        orig_old_fields = dict(sub.old_fields)
        sub.env.update(env_snap)
        sub.fields.update(fields_snap)
        sub.old_env.update(old_env_snap)
        sub.old_fields.update(old_fields_snap)
        try:
            branches = self._split_cond(clause, True, sub, answer_val=ans_val)
        except _CantTell:
            return [st]
        out = []
        for bst in branches:
            new_fields = {
                k: v for k, v in bst.fields.items()
                if k not in orig_fields and (str(k[0]).startswith("tag#") or str(k[0]).startswith("rec#"))
            }
            bst.env = dict(orig_env)
            bst.fields = dict(orig_fields)
            bst.fields.update(new_fields)
            bst.old_env = dict(orig_old_env)
            bst.old_fields = dict(orig_old_fields)
            out.append(bst)
        return out

    def _try_unit_resolve_clause(self, st, entry):
        clause, env_snap, fields_snap, old_env_snap, old_fields_snap, ans_val, _ = entry
        if isinstance(clause, SBool) and clause.op == "or" and len(clause.parts) == 2 and isinstance(clause.parts[0], SNot):
            ante = clause.parts[0].inner
            conseq = clause.parts[1]
            sub = st.copy()
            sub.env.update(env_snap)
            sub.fields.update(fields_snap)
            sub.old_env.update(old_env_snap)
            sub.old_fields.update(old_fields_snap)
            try:
                if not self._split_cond(ante, True, sub.copy(), answer_val=ans_val):
                    return True, [st]
                if not self._split_cond(ante, False, sub.copy(), answer_val=ans_val):
                    return True, self._eval_deferred_entry(st, (conseq, env_snap, fields_snap, old_env_snap, old_fields_snap, ans_val, entry[6]))
            except _CantTell:
                return True, [st]
            return False, None
        return False, None

    def _apply_post_clauses(self, post_sym, post_clauses, cst, nst, params, arg_vals, ret_val):
        raw_clauses = []
        if post_clauses:
            for c_sym, _ in post_clauses:
                if c_sym is not None and not isinstance(c_sym, SUnknown):
                    raw_clauses.extend(self._flatten_conjunction(c_sym))
        elif post_sym is not None and not isinstance(post_sym, SUnknown):
            raw_clauses.extend(self._flatten_conjunction(post_sym))
        if not raw_clauses:
            return [nst]

        eager = [c for c in raw_clauses if not self._is_disjunctive_cond(c)]
        disj = [c for c in raw_clauses if self._is_disjunctive_cond(c)]

        sub = nst.copy()
        saved_env = dict(sub.env)
        sub.old_env = dict(cst.env)
        sub.old_fields = dict(cst.fields)
        for param, aval in zip(params, arg_vals):
            sub.env[param.name] = aval

        cur = [sub]
        for clause in eager:
            nxt = []
            for st in cur:
                try:
                    nxt.extend(self._split_cond(clause, True, st, answer_val=ret_val))
                except _CantTell:
                    nxt.append(st)
            cur = nxt
            if not cur:
                return []

        for clause in disj:
            nxt = []
            for st in cur:
                entry = self._snapshot_for_clause(clause, st, ret_val)
                resolved, res_states = self._try_unit_resolve_clause(st, entry)
                if resolved:
                    nxt.extend(res_states)
                else:
                    st.deferred.append(entry)
                    nxt.append(st)
            cur = nxt
            if not cur:
                return []

        out = []
        for ps in cur:
            for param in params:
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
            out.append(ps)
        return self._dedup_states(out)

    def _propagate_deferred(self, states):
        out = []
        for st in states:
            if not st.deferred:
                out.append(st)
                continue
            cur = [st]
            changed = True
            while changed and cur:
                changed = False
                nxt = []
                for s in cur:
                    if not s.deferred:
                        nxt.append(s)
                        continue
                    kept = []
                    sub_cur = [s]
                    for entry in s.deferred:
                        new_sub = []
                        still_deferred = False
                        for cs in sub_cur:
                            resolved, res_states = self._try_unit_resolve_clause(cs, entry)
                            if resolved:
                                changed = True
                                new_sub.extend(res_states)
                            else:
                                still_deferred = True
                                new_sub.append(cs)
                        sub_cur = new_sub
                        if still_deferred:
                            kept.append(entry)
                        if not sub_cur:
                            break
                    for cs in sub_cur:
                        cs.deferred = list(kept)
                        nxt.append(cs)
                cur = nxt
            out.extend(cur)
        return out

    def _state_focus_keys(self, state, cond, answer_val):
        keys = set()
        if answer_val is not None:
            for vid in self._collect_expr_vids(answer_val):
                keys.add(("vid", vid))
            if isinstance(answer_val, tuple) and answer_val[0] in ("thing", "tagged"):
                keys.add(("tid", answer_val[1]))
            elif isinstance(answer_val, tuple) and answer_val[0] == "coll":
                keys.add(("cid", answer_val[1]))
        if cond is not None:
            for kind, target, label, type_ in self._collect_cond_refs(cond):
                if kind == "var" and target in state.env:
                    v = state.env[target]
                    for vid in self._collect_expr_vids(v):
                        keys.add(("vid", vid))
                    if isinstance(v, tuple) and v[0] in ("thing", "tagged"):
                        keys.add(("tid", v[1]))
                    elif isinstance(v, tuple) and v[0] == "coll":
                        keys.add(("cid", v[1]))
                elif kind == "field":
                    try:
                        tpairs = self._eval_expr_branches(target, state.copy(), answer_val)
                        for _, tv in tpairs:
                            if isinstance(tv, tuple) and tv[0] in ("thing", "tagged"):
                                keys.add(("tid", tv[1]))
                                fv = state.fields.get((tv[1], label))
                                if fv is not None:
                                    for vid in self._collect_expr_vids(fv):
                                        keys.add(("vid", vid))
                    except _CantTell:
                        pass
        adj_graph = {}

        def link(group):
            g = list(group)
            for a in g:
                adj_graph.setdefault(a, set()).update(g)

        for term, _, rhs in state.lin:
            g = {("vid", v) for v in term.coeffs}
            if isinstance(rhs, LinTerm):
                g.update(("vid", v) for v in rhs.coeffs)
            link(g)
        for a, b in state.eqs + state.neqs:
            g = {("vid", v) for v in (self._collect_expr_vids(a) | self._collect_expr_vids(b))}
            link(g)
        for (tid, _), fv in state.fields.items():
            g = {("tid", tid)} | {("vid", v) for v in self._collect_expr_vids(fv)}
            if isinstance(fv, tuple) and fv[0] in ("thing", "tagged"):
                g.add(("tid", fv[1]))
            link(g)
        for cid, cinfo in state.colls.items():
            g = {("cid", cid)} | {("vid", v) for v in cinfo.len_term.coeffs}
            link(g)
        for vid, lterm in [*state.str_lens.items(), *state.word_counts.items()]:
            g = {("vid", vid)} | {("vid", v) for v in lterm.coeffs}
            link(g)

        frontier = list(keys)
        while frontier:
            cur = frontier.pop()
            for nb in adj_graph.get(cur, ()):
                if nb not in keys:
                    keys.add(nb)
                    frontier.append(nb)
        return keys

    def _refine_with_deferred(self, bad, cond, answer_val):
        if not bad.deferred:
            ok = bad.can_hold()
            return [bad] if ok else []
        remaining = list(bad.deferred)
        base = bad.copy()
        base.deferred = []
        focus = self._state_focus_keys(base, cond, answer_val)
        changed = True
        connected = []
        disconnected = []
        while changed:
            changed = False
            nxt_rem = []
            for entry in remaining:
                ekeys = entry[6]
                if not ekeys or (ekeys & focus):
                    connected.append(entry)
                    if ekeys - focus:
                        focus |= ekeys
                        changed = True
                else:
                    nxt_rem.append(entry)
            remaining = nxt_rem
        disconnected = remaining

        cur = [base]
        pending = list(connected)
        while pending and cur:
            progressed = False
            rest = []
            for entry in pending:
                if not cur:
                    break
                all_unit = True
                nxt = []
                for s in cur:
                    resolved, res_states = self._try_unit_resolve_clause(s, entry)
                    if resolved:
                        nxt.extend(res_states)
                    else:
                        all_unit = False
                        break
                if all_unit:
                    cur = nxt
                    progressed = True
                else:
                    rest.append(entry)
            if not cur:
                return []
            if not progressed:
                entry = rest.pop(0)
                nxt = []
                for s in cur:
                    nxt.extend(self._eval_deferred_entry(s, entry))
                    if len(nxt) > self.path_budget:
                        raise _CantTell(f"there are more than {MAX_PATHS} paths through the sentences before this promise")
                cur = nxt
            pending = rest
        if not cur:
            return []
        for entry in disconnected:
            nxt = []
            for s in cur:
                branches = self._eval_deferred_entry(s, entry)
                if branches:
                    nxt.append(branches[0])
            cur = nxt
            if not cur:
                return []
        return cur

    def _check_cond_holds(self, *args, **options):
        """A promise is only read, so a policy that may refuse leaves it unknown."""
        saved_out, self.carrying_out = self.carrying_out, False
        try:
            return self._cond_holds(*args, **options)
        finally:
            self.carrying_out = saved_out

    def _cond_holds(self, cond, states, line, desc, hint=None, answer_fn=None,
                    teach=None, extra_conseq_fn=None, extra_vids_fn=None, filter_inputs=False):
        uses_real = _expr_uses_real(cond)
        if cond is None or isinstance(cond, SUnknown):
            reason = cond.reason if isinstance(cond, SUnknown) else "I can't follow this condition yet"
            return ProofResult(
                "unknown", line,
                f"I can't tell whether this holds in every case: {reason}.",
                hint=hint or 'Check one case while running with "For example, ..." instead.',
                teach="promise_unknown",
                is_top_level=self.in_top_level,
                uses_real=uses_real,
            )
        if not states:
            return ProofResult(
                "holds", line, "holds (never reached)",
                hint="Earlier conditions rule out every path to this sentence.",
                is_top_level=self.in_top_level,
                uses_real=uses_real,
            )
        for st in states:
            ans = answer_fn(st) if answer_fn is not None else None
            try:
                for bad in self._split_cond(cond, False, st.copy(), answer_val=ans):
                    ok, model = bad.check_sat()
                    if not ok:
                        continue
                    if bad.deferred:
                        refined = self._refine_with_deferred(bad, cond, ans)
                        if not refined:
                            continue
                        bad = refined[0]
                        ok, model = bad.check_sat()
                        if not ok:
                            continue
                    if bad.products and not bad.inexact:
                        possible, model = _products.confirm(self, bad, model)
                        if not possible:
                            continue
                    if bad.inexact or model is None or bad.text_facts != st.text_facts:
                        why = ("it depends on an approximate calculation"
                               if uses_real or any(meta.source == "real" for meta in bad.metas)
                               else "it involves a product whose bounds are too loose" if bad.approx_used
                               else "nothing here says what the text holds")
                        return ProofResult(
                            "unknown", line,
                            f"I can't tell whether this holds in every case: {why}.",
                            hint=hint or 'Check one case while running with "For example, ..." instead.',
                            teach="promise_unknown",
                            is_top_level=self.in_top_level,
                            uses_real=uses_real,
                        )
                    ce, transcript = self._format_counterexample(bad, model)
                    extra_c = extra_conseq_fn(bad, model) if extra_conseq_fn is not None else ()
                    extra_v = extra_vids_fn(bad) if extra_vids_fn is not None else None
                    msg = desc(bad, model, ce, ans, extra_c, extra_v)
                    used_hint = hint if hint is not None else self._alias_hint(bad)
                    return ProofResult("fails", line, msg, hint=used_hint, counterexample=ce,
                                       transcript=transcript, teach=teach, is_top_level=self.in_top_level,
                                       uses_real=uses_real, witness=Witness(self.active_proc, bad, model))
            except _CantTell as cant:
                return ProofResult(
                    "unknown", line,
                    f"I can't tell whether this holds in every case: {cant.reason}.",
                    hint=hint or 'Check one case while running with "For example, ..." instead, or add a condition to help.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                    uses_real=uses_real,
                )
        return ProofResult("holds", line, "holds", is_top_level=self.in_top_level,
                           uses_real=uses_real, proof_condition=cond)

    def _format_counterexample(self, state, model):
        ce = {}
        transcript = []
        by_judge_key = {}
        for meta in state.metas:
            if meta.vid in model:
                val = model[meta.vid]
                if meta.source in ("proposal_readability", "proposal_candidate_unreadable"):
                    continue
                ce[meta.label] = _shown.value_of(self.compiler, meta.label, _format_val(val, meta.type_))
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

    def _check_call_precondition(self, name, params, arg_vals, pre_sym, pre_line, state, call_line, pre_clauses=(),
                                 args=()):
        check_key = (name, id(pre_line))
        if check_key in self.active_pre_checks:
            raise _CantTell(f'checking "{name}" leads back to its own "works only when" condition', call_line)
        self.active_pre_checks.add(check_key)
        sub = state.copy()
        saved = {p.name: sub.env.get(p.name, _MISSING) for p in params}
        try:
            origins = [self._origins_of(state, arg.slot) if isinstance(arg, SVar) else METHOD_ORIGINS for arg in args]
            for param, aval in zip(params, arg_vals):
                sub.env[param.name] = aval
            for param, known in zip(params, origins):
                self._set_origins(sub, param.name,
                                  {"rule_derived" if origin == "user_confirmed" else origin for origin in known})
            cap_name = name[0].upper() + name[1:] if name else name
            if self.active_proc is None:
                hint = 'Check it first with an "If" sentence.'
            else:
                kind_word = "value" if hasattr(self.active_proc, "type") and not hasattr(self.active_proc, "verb") else "verb"
                hint = f'Show that it holds before this sentence, with an "If" or in this {kind_word}\'s "works only when".'
            clauses = pre_clauses if pre_clauses else ((pre_sym, pre_line),)
            if self._expected_refusal(clauses, sub, state, call_line):
                return
            for c_sym, c_line in clauses:
                cond_text = c_line.text.strip().split("when ", 1)[-1].rstrip(".")
                res = self._check_cond_holds(
                    c_sym, [sub], call_line,
                    lambda st, m, ce, ans, ec, ev, cs=c_sym, ct=cond_text: self._describe_unmet(
                        st, m, cs, f"{cap_name} works only when {ct}, and here ", ct, sub, call_line,
                    ),
                    hint=hint,
                    teach="promise_precondition",
                )
                if res.status != "holds":
                    self.results.append(res)
                    if self.fail_record is not None:
                        self._record_failure(
                            res.status, sub, call_line,
                            f'"{name}" needs its "works only when" condition to hold before it runs',
                        )
                    break
        finally:
            self.active_pre_checks.discard(check_key)
            for pname, old_v in saved.items():
                if old_v is _MISSING:
                    sub.env.pop(pname, None)
                else:
                    sub.env[pname] = old_v

    def _expected_refusal(self, clauses, sub, state, call_line):
        """Whether an example expects this call to fail and a condition of it is false in every case here.
        The call then goes no further, so nothing is known to go wrong after it."""
        expected = self.expected_line
        if (expected is None or self.active_fail_bucket is None or call_line is None
                or call_line.unit is not expected.unit or call_line.number != expected.number):
            return False
        for condition, _ in clauses:
            if condition is None or isinstance(condition, SUnknown):
                continue
            try:
                allowed = self._split_cond(condition, True, sub.copy())
            except _CantTell:
                continue
            if not any(branch.can_hold() for branch in allowed):
                self.active_fail_bucket.append(state.copy())
                state.add_lin(LinTerm(Fraction(-1)), ">=", Fraction(0))
                return True
        return False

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

    def _own_reactions(self):
        """The reactions that the program's own sentences can set off."""
        if self.own_reactions is None:
            self.own_reactions = [(kind, effects) for kind, effects in self.compiler.reaction_effects
                                  if self.compiler.set_off_by_program(effects)]
        return self.own_reactions

    def _after_mutation_reactions(self, state, kind_key=None, is_global=False):
        if not self.compiler.reaction_effects and not self.has_settled_or_keeps:
            return
        self.reaction_reach.forget(state, kind_key, is_global)

    def _reaction_changes(self, kind_key, is_global):
        """Every kind of change that the reactions to a change may make, in the order they are found."""
        affected = set()
        if kind_key is not None:
            affected.add(kind_key)
        fired = set()
        marked = set()
        settled_done = False
        nonlocal_ids = {id(e) for e in getattr(self.compiler, "nonlocal_reactions", ())}
        found = []

        def forget(key, reason):
            """Note what a change may have touched, once for each kind of change."""
            what = (key[:1] if key[0] == "library" else key[:3], reason)
            if what not in marked:
                marked.add(what)
                found.append((key, reason))

        changed = True
        while changed:
            changed = False
            for reacting, extra in self._own_reactions():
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
                for key in _keys(extra.changes):
                    forget(key, "a reaction may change it")
                    if key[0] in ("field", "mark"):
                        affected.add(key[1])
                    elif key[0] in ("var", "things", "file", "library"):
                        is_global = True
            if self.in_top_level and self.has_settled_or_keeps and not settled_done:
                settled_done = True
                for key in _keys((key, None, None) for key in getattr(self.compiler, "keep_and_settled_changes", ())):
                    forget(key, "a kept value or settled block may change it")
                    if key[0] in ("field", "mark"):
                        if key[1] not in affected:
                            affected.add(key[1])
                            changed = True
                    elif key[0] in ("var", "things", "file", "library"):
                        if not is_global:
                            is_global = True
                            changed = True
        return found

    def _mark_unknown_effect(self, state, key, reason):
        if key[0] == "var":
            slot = key[1].slot
            self._forget_recognition_thresholds(state, slot)
            if slot in state.env and slot not in state.old_env and slot not in state.written_env:
                state.old_env[slot] = state.env[slot]
            state.written_env.add(slot)
            state.env[slot] = ("unknown", reason)
        elif key[0] == "field":
            _, kind, prop, _ = key
            for tid, k in list(state.thing_kinds.items()):
                if self._is_subkind(k, kind) or self._is_subkind(kind, k):
                    if prop in ("value", "passage", "start", "end"):
                        self._forget_grounded_evidence(state, tid)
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
            removed = self._removed_kinds(key[1])
            for tid, k in list(state.thing_kinds.items()):
                for prop in self._fields_holding_removed(k, removed):
                    fkey = (tid, prop)
                    if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                        state.old_fields[fkey] = state.fields[fkey]
                    state.written_fields.add(fkey)
                    state.fields[fkey] = ("unknown", reason)
                    self._evict_thing_judges(state, tid)
            for slot in list(state.env):
                if self._var_holds_removed(state, slot, removed):
                    if slot not in state.old_env and slot not in state.written_env:
                        state.old_env[slot] = state.env[slot]
                    state.written_env.add(slot)
                    state.env[slot] = ("unknown", reason)
            self._evict_thing_judges(state)
        elif key[0] == "library":
            for slot in {binding.slot for binding in self.compiler.globals.names.values()} & set(state.env):
                if slot not in state.old_env and slot not in state.written_env:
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
            st = _followable(st)
            if isinstance(st, SPromise):
                if not any(r.line is st.line for r in self.results):
                    self.results.append(ProofResult(
                        "holds", st.line, "holds (never reached)",
                        hint="Earlier conditions rule out every path to this sentence.",
                        is_top_level=self.in_top_level,
                    ))
            elif isinstance(st, SEQUENCES):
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
            elif isinstance(st, SFind):
                self._record_unreachable_promises(st.none_body)
            elif isinstance(st, SSuppose):
                self._record_unreachable_promises(st.body)
            elif isinstance(st, SConsider):
                for bs in st.branches:
                    self._record_unreachable_promises(bs)
                self._record_unreachable_promises(st.none_body)

    def _exec_steps(self, steps, states, return_bucket=None, loop_stack=(), fail_bucket=None):
        saved_fb, saved_out = self.active_fail_bucket, self.carrying_out
        self.active_fail_bucket, self.carrying_out = fail_bucket, True
        try:
            cur = states
            for idx, step in enumerate(steps):
                if not cur:
                    self._record_unreachable_promises(steps[idx:])
                    break
                if len(cur) > self.path_budget:
                    raise _CantTell(f"there are more than {MAX_PATHS} paths through the sentences before this promise",
                                    getattr(step, "line", None))
                if self.profile is None:
                    cur = self._exec_one(step, cur, return_bucket, loop_stack, fail_bucket)
                else:
                    cur = self._exec_measured(step, cur, return_bucket, loop_stack, fail_bucket)
            return cur
        finally:
            self.active_fail_bucket, self.carrying_out = saved_fb, saved_out

    def _exec_measured(self, step, states, return_bucket, loop_stack, fail_bucket):
        line = getattr(_followable(step), "line", None)
        if not self.profile.enter(line, len(states)):
            raise _CantTell(self.profile.stopped_because, line)
        after = None
        try:
            after = self._exec_one(step, states, return_bucket, loop_stack, fail_bucket)
            return after
        finally:
            self.profile.leave(None if after is None else len(after))

    def _patch_owners(self, fields):
        """The things that have been made, told by a stored property other than the name."""
        return {owner for owner, prop in fields if prop != "name"}

    def _patch_projection(self, state):
        return dict(state.fields)

    def _patch_context(self, state):
        from ._snapshot_syntax import PATCH, SNAPSHOT
        globals_ = {slot: state.env[slot] for slot, binding in self.compiler.globals.names.items()
                    if slot in state.env and binding.type not in (SNAPSHOT, PATCH)}
        return globals_, dict(state.adjs), dict(state.thing_kinds), set(state.exact_things)

    def _patch_update_fields(self, state, fields=None):
        if fields is None:
            state.fields = {key: ("unknown", "the patch may change this field") for key in state.fields}
        else:
            state.fields = dict(fields)
        state.known_judges.clear()
        state.grounded_evidence.clear()
        state.recognition_thresholds.clear()
        state.absent_unique.clear()

    def _patch_forget_world(self, state):
        """Forget everything a patch could change: fields, variables, marks and which things exist."""
        self._patch_update_fields(state)
        unknown = ("unknown", "the patch may change this")
        globals_, marks, _, _ = self._patch_context(state)
        state.env.update(dict.fromkeys(globals_, unknown))
        state.adjs.update(dict.fromkeys(marks, unknown))
        state.exact_things.clear()
        state.open_world = True

    def _patch_return_to(self, state, before):
        """Put back what was known before a patch that has just been reversed."""
        self._patch_update_fields(state, before.fields)
        globals_, marks, _, exact = self._patch_context(before)
        state.env.update(globals_)
        state.adjs.update(marks)
        state.exact_things.update(exact)
        state.open_world = before.open_world

    def _exec_held_patch(self, step, states, fail_bucket):
        """A patch on a held snapshot changes the snapshot and leaves the world alone."""
        slot = step.world_id[1]
        for state in states:
            if fail_bucket is not None:
                fail_bucket.append(state.copy())
            facts = state.patch_facts
            facts["snapshots"].pop(slot, None)
            facts["snapshot_states"].pop(slot, None)
            facts["pending"].clear()
            facts["roundtrips"].clear()
            facts["current"] = {world: ref for world, ref in facts["current"].items() if ref[0] != slot}
        return states

    def _patch_step_mutates_world(self, step):
        if isinstance(step, (SAssign, SAugAssign)):
            return step.target_kind == "field" or step.target in self.compiler.globals.names
        return not isinstance(step, (SPromise, SNoop, SSeq, SAtomic))

    def _exec_patch(self, step, states, fail_bucket):
        if self.compiler.reaction_effects or self.has_settled_or_keeps:
            raise _CantTell("a world with reactive callbacks cannot be restored or patched", step.line)
        if self.fail_record is not None and states:
            self._record_failure("fails", states[0], step.line, getattr(step, "failure_kind", "snapshot restoration"))
        if isinstance(step.world_id, tuple) and step.world_id[0] == "held-world":
            return self._exec_held_patch(step, states, fail_bucket)
        for state in states:
            if fail_bucket is not None:
                failed = state.copy()
                failed.patch_facts["pending"].clear()
                failed.patch_facts["roundtrips"].clear()
                fail_bucket.append(failed)
            facts = state.patch_facts
            world = step.world_id
            current = facts["current"].pop(world, None)
            prior = facts["pending"].pop(world, None)
            facts["roundtrips"].clear()
            before = None
            if isinstance(step, SSnapshotRestore):
                ref = facts["snapshots"].get(step.slot)
                saved = facts["snapshot_states"].get(step.slot)
                if (ref is None or saved is None or ref != (world, saved[0]) or step.authority_key is None
                        or saved[2] != self._patch_context(state)
                        or self._patch_owners(saved[1]) != self._patch_owners(state.fields)):
                    raise _CantTell("I can verify restoration only for changes to stored fields in the same world",
                                    step.line)
                facts["current"][world] = (step.slot, ref[1], step.authority_key)
                self._patch_update_fields(state, saved[1])
                continue
            elif step.inverse:
                witness = finish_patch_inverse(prior[0], step) if prior is not None else None
                if witness is not None:
                    before = prior[1]
                    facts["roundtrips"][(world, witness.snapshot_slot)] = witness
                    facts["current"][world] = (witness.snapshot_slot, witness.snapshot_id, step.authority_key)
            elif current is not None and (len(current) == 2 or current[2] == step.authority_key):
                value = facts["patches"].get(step.patch_id)
                pending = begin_patch_apply(value, step, current[:2])
                if pending is not None:
                    facts["pending"][world] = (pending, state.copy())
            if before is None:
                self._patch_forget_world(state)
            else:
                self._patch_return_to(state, before)
        return states

    def _undo_can_restore(self, rule):
        """Can any reversible step change the property this rule follows?"""
        written = getattr(self.compiler, "undo_written", None)
        if written is None or rule.prop is None:
            return True
        return any(key[0] == "field" and key[2] in (rule.prop, "*")
                   and (key[1] == rule.owner_kind or self.compiler.is_subkind(key[1], rule.owner_kind)
                        or self.compiler.is_subkind(rule.owner_kind, key[1]))
                   for key in written)

    def _exec_one(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        self._drop_changed_item_facts(states, step)
        if self.compiler.works_alongside and self._may_wait(_followable(step)):
            after = self._exec_beside_others(step, states, return_bucket, loop_stack, fail_bucket)
        else:
            after = self._exec_step(step, states, return_bucket, loop_stack, fail_bucket)
        after = [state for state in after if not state.stopped]
        self._drop_changed_item_facts(after, step)
        return after

    def _may_wait(self, step):
        """Does this step itself, apart from the sentences in its blocks, give others time to change something?"""
        found = self.waiting_steps.get(id(step))
        if found is None:
            found = self.waiting_steps[id(step)] = (step, self._gives_way(step))
        return found[1]

    def _gives_way(self, step):
        if isinstance(step, (SPause, SAsk, SJudge, SIndirectCall)):
            return True
        if isinstance(step, STry):
            return step.retry_wait_sym is not None
        if isinstance(step, SCall):
            effects = getattr(step.proc, "actual_effects", {})
            if (getattr(step.proc, "actual_waits", None) or getattr(step.proc, "actual_asks_user", None)
                    or {"model", "judge", "web"} & set(effects)):
                return True
            return any(self._asks(arg) for arg in step.args)
        return any(self._asks(getattr(step, name, None))
                   for name in ("expr", "exprs", "target", "cond", "count_expr", "fields", "source")) or (
            isinstance(step, SIf) and any(self._asks(cond) for cond, _ in step.branches))

    def _asks(self, expr):
        if isinstance(expr, (tuple, list)):
            return any(map(self._asks, expr))
        if isinstance(expr, SWorkout):
            return bool(expr.workout.asks) or self._asks(expr.args)
        return is_dataclass(expr) and type(expr).__module__ == __name__ and any(
            self._asks(getattr(expr, spec.name)) for spec in dataclass_fields(expr) if spec.name != "line")

    def _exec_beside_others(self, step, states, return_bucket, loop_stack, fail_bucket):
        """A step during which other work may change anything that isn't local."""
        if isinstance(_followable(step), (SIf, STry, SLoop, SReturn)):
            raise _CantTell("other work goes on while this waits", getattr(_followable(step), "line", None))
        failed = []
        after = self._exec_step(step, states, return_bucket, loop_stack, None if fail_bucket is None else failed)
        if fail_bucket is not None:
            fail_bucket.extend(map(self._others_worked, failed))
        if isinstance(_followable(step), SPause):
            return after
        return list(map(self._others_worked, after))

    def _others_worked(self, state):
        slots = {binding.slot for binding in self.compiler.globals.names.values() if not binding.fixed}
        after = self._havoc(state, slots, {"*"}, {"*"}, beliefs_mod=True)
        after.absent_unique = []
        after.open_world = True
        return after

    def _exec_step(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        if fail_bucket is not None and isinstance(step, SOpaque) and isinstance(step.loop, SSeq):
            return self._exec_strands(step, states, return_bucket, loop_stack, fail_bucket)
        step = _followable(step)
        if step is None:
            raise _CantTell("I can't follow a sentence here yet")
        if isinstance(step, (SSnapshotRestore, SPatchApply)):
            return self._exec_patch(step, states, fail_bucket)
        if isinstance(step, SUndoStep):
            if self.fail_record is not None and states:
                self._record_failure("fails", states[0], step.line, "undoing a step")
            if self.check_rules:
                for K in self.compiler.kinds.values():
                    for rule in K.history_rules:
                        if not self._undo_can_restore(rule):
                            continue
                        self.rule_checked[rule.text] = False
                        if getattr(rule, "provably", False) and not any(r.rule_text == rule.text for r in self.results):
                            self.results.append(ProofResult(
                                "unknown", step.line or rule.line,
                                f'I can\'t prove "{rule.text.rstrip(".")}" across undoing a step.',
                                hint="Undoing a step can restore an earlier value.",
                                rule_text=rule.text, teach="promise_unknown",
                            ))
            for st in states:
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._patch_forget_world(st)
            return states
        if not isinstance(step, (SSeq, SAtomic)):
            for st in states:
                facts = st.patch_facts
                facts["pending"].clear()
                if facts["current"] and self._patch_step_mutates_world(step):
                    facts["current"].clear()
                    facts["roundtrips"].clear()
        if isinstance(step, (STemporalOnce, STemporalCheck)):
            spec = self.compiler.kind_lifecycles.get(step.kind)
            if spec is None:
                spec = self.compiler.lifecycles.get(step.choice_set)
            choice_set = self.compiler.choice_sets.get(step.choice_set)
            if spec is None or choice_set is None:
                result = None
                result_status = "unknown"
                message = "I can't tell whether this temporal rule holds because the lifecycle is unavailable."
            elif isinstance(step, STemporalOnce):
                result = check_once_never(choice_set.choices, spec.edges, step.trigger, step.forbidden)
                result_status = "holds" if result.status == "holds" else "fails" if result.status == "disproved" else "unknown"
                if result_status == "holds":
                    message = f'After {step.trigger}, no allowed change to {self.compiler.kinds[step.kind].word} reaches {step.forbidden}.'
                elif result_status == "fails":
                    message = (f'A {self.compiler.kinds[step.kind].word} can reach {step.forbidden} after '
                               f'{step.trigger}: {" → ".join(result.trace)}.')
                else:
                    message = f'I cannot tell whether {step.forbidden} is unreachable after {step.trigger}: {result.reason}.'
            else:
                result = check_lifecycle_eventually(
                    choice_set.choices, spec.edges, step.start, step.goals, max_steps=step.max_steps,
                )
                result_status = "holds" if result.status == "holds" else "fails" if result.status == "disproved" else "unknown"
                kind_word = self.compiler.kinds[step.kind].word
                goals = " or ".join(step.goals)
                if result_status == "holds":
                    message = (f'Every allowed path for {kind_word} from {step.start} reaches {goals} '
                               f'within {step.max_steps} state changes.')
                elif result_status == "fails" and result.cycle:
                    message = (f'A {kind_word} can repeat without reaching {goals}: '
                               f'{" → ".join(str(value) for value in result.cycle)}.')
                elif result_status == "fails":
                    message = (f'A {kind_word} can stop at {result.trace[-1]} before reaching {goals}: '
                               f'{" → ".join(str(value) for value in result.trace)}.')
                else:
                    message = (f'I cannot tell whether every {kind_word} reaches {goals} within '
                               f'{step.max_steps} state changes: {result.reason}.')
            self.results.append(ProofResult(
                result_status, step.line, message, teach="promise_unknown" if result_status == "unknown" else "promise_broken",
                is_top_level=self.in_top_level,
            ))
            return states
        if isinstance(step, SNoop):
            for ex in step.exprs:
                for st in states:
                    self._check_nested_workouts(ex, st)
                    self._check_expr_failures(ex, st)
            return states
        if isinstance(step, SAttributedClaim):
            out = []
            for st in states:
                for st1, speaker in self._eval_expr_branches(step.speaker, st.copy()):
                    for st2, subject in self._eval_expr_branches(step.subject, st1):
                        exact = all(isinstance(one, tuple) and one[0] == "thing" and not str(one[1]).startswith("thing#")
                                    for one in (speaker, subject))
                        for st3, value in self._eval_expr_branches(step.value, st2):
                            if not exact or isinstance(value, tuple) and value[0] == "unknown":
                                st3.perspective_beliefs.clear()
                                st3.perspective_complete = False
                            else:
                                st3.perspective_beliefs[(speaker[1], subject[1], step.member_kind, step.member)] = value
                            self._after_mutation_reactions(st3, is_global=True)
                            out.append(st3)
                            if len(out) > self.path_budget:
                                raise _CantTell("tracking attributed claims exceeds the proof path limit", step.line)
            return self._dedup_states(out)
        if isinstance(step, SMutate):
            out = []
            for st in states:
                nst = st.copy()
                for ex in step.exprs:
                    self._check_nested_workouts(ex, nst)
                if step.kind == "var" and step.target is not None:
                    self._forget_recognition_thresholds(nst, step.target)
                    if step.target in nst.env and step.target not in nst.old_env and step.target not in nst.written_env:
                        nst.old_env[step.target] = nst.env[step.target]
                    nst.written_env.add(step.target)
                    nst.env[step.target] = ("unknown", "it was changed in a way I can't follow yet")
                elif step.kind == "field" and step.prop is not None:
                    for tid, k in list(nst.thing_kinds.items()):
                        K = self.compiler.kinds.get(k)
                        if K is not None and step.prop in getattr(K, "permanent_fields", ()):
                            continue
                        if step.thing_kind is None or self._is_subkind(k, step.thing_kind) or self._is_subkind(step.thing_kind, k):
                            fkey = (tid, step.prop)
                            if fkey in nst.fields and fkey not in nst.old_fields and fkey not in nst.written_fields:
                                nst.old_fields[fkey] = nst.fields[fkey]
                            nst.written_fields.add(fkey)
                            nst.fields[fkey] = ("unknown", "it was changed in a way I can't follow yet")
                            self._evict_thing_judges(nst, tid)
                elif step.kind == "simulate":
                    if self.fail_record is not None and not self._is_failure_caught(None):
                        self._record_failure("unknown", nst, step.line, "I can't tell whether the simulation can fail")
                elif step.kind == "library":
                    if self.fail_record is not None:
                        self._record_failure("unknown", nst, step.line, f"I can't tell whether {step.prop} can fail")
                    if fail_bucket is not None:
                        fail_bucket.append(nst.copy())
                    for key in step.target:
                        self._mark_unknown_effect(nst, key, f"{step.prop} may change it")
                self._after_mutation_reactions(nst, kind_key=step.thing_kind, is_global=True)
                out.append(nst)
            return out
        if isinstance(step, SRefinementCheck):
            out = []
            for st in states:
                if step.val_sym is None or step.sym_fn is None:
                    if self.fail_record is not None and not self._is_failure_caught("broken rule"):
                        self._record_failure(
                            "unknown", st, step.line,
                            f'I can\'t tell whether {step.expr_text} fits {step.ref_desc}: {step.rule_text}',
                            kind="broken rule",
                        )
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    out.append(st)
                    continue
                cond = step.sym_fn(step.val_sym)
                if cond is None:
                    if self.fail_record is not None and not self._is_failure_caught("broken rule"):
                        self._record_failure(
                            "unknown", st, step.line,
                            f'I can\'t tell whether {step.expr_text} fits {step.ref_desc}: {step.rule_text}',
                            kind="broken rule",
                        )
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    out.append(st)
                    continue
                if step.optional:
                    cond = SBool("or", (SIsNone(step.val_sym), cond))
                try:
                    bad_branches = self._split_cond(cond, False, st.copy())
                except _CantTell as cant:
                    if self.fail_record is not None and not self._is_failure_caught("broken rule"):
                        self._record_failure(
                            "unknown", st, step.line,
                            f'I can\'t tell whether {step.expr_text} fits {step.ref_desc}: {cant.reason}',
                            kind="broken rule",
                        )
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    out.append(st)
                    continue
                if bad_branches:
                    if self.fail_record is not None and not self._is_failure_caught("broken rule"):
                        guessed = all(bad.text_facts != st.text_facts for bad in bad_branches)
                        self._record_failure(
                            "unknown" if guessed else "fails", bad_branches[0], step.line,
                            f"I can't tell whether {step.expr_text} fits {step.ref_desc}: {step.rule_text}" if guessed
                            else f'{step.expr_text} can break {step.ref_desc}: {step.rule_text}',
                            kind="broken rule", cond=cond,
                        )
                    if fail_bucket is not None:
                        fail_bucket.extend(bad_branches)
                    try:
                        good = self._split_cond(cond, True, st.copy())
                        out.extend(good)
                    except _CantTell:
                        out.append(st)
                else:
                    out.append(st)
            return out
        if isinstance(step, SAtomic):
            out = []
            for st in states:
                pre = st.copy()
                local_fails = []
                ok = self._exec_steps(step.body, [st], return_bucket, loop_stack, fail_bucket=local_fails)
                if local_fails and fail_bucket is not None:
                    fail_bucket.append(pre)
                out.extend(ok)
            return out
        if isinstance(step, SJudgeScope):
            scoped = [state.copy() for state in states]
            for state in scoped:
                state.known_judges.clear()
            return_mark = len(return_bucket) if return_bucket is not None else 0
            fail_mark = len(fail_bucket) if fail_bucket is not None else 0
            loop_marks = [(ctx, len(ctx["skips"]), len(ctx["stops"])) for ctx in loop_stack]
            result = self._exec_steps(step.steps, scoped, return_bucket, loop_stack, fail_bucket)
            for state in result:
                state.known_judges.clear()
            if return_bucket is not None:
                for state, value in return_bucket[return_mark:]:
                    state.known_judges.clear()
            if fail_bucket is not None:
                for state in fail_bucket[fail_mark:]:
                    state.known_judges.clear()
            for ctx, skip_mark, stop_mark in loop_marks:
                for state in ctx["skips"][skip_mark:] + ctx["stops"][stop_mark:]:
                    state.known_judges.clear()
            return result
        if isinstance(step, SPaired) and self.check_rules:
            return self._exec_paired(step, states, fail_bucket)
        if isinstance(step, SSeq):
            return self._exec_steps(step.steps, states, return_bucket, loop_stack, fail_bucket)
        if isinstance(step, SPromise):
            check_states = states
            broken_assumption = None
            if step.assumptions:
                assump_map = getattr(self.compiler, "assumptions", {})
                filtered = []
                for st in states:
                    cur_list = [st.copy()]
                    for aname in sorted(step.assumptions):
                        adef = assump_map.get(aname)
                        if adef is not None and adef.cond_sym is not None:
                            nxt = []
                            for cst in cur_list:
                                try:
                                    sat_t = self._split_cond(adef.cond_sym, True, cst.copy())
                                    if not sat_t and broken_assumption is None:
                                        broken_assumption = aname
                                    nxt.extend(sat_t)
                                except _CantTell:
                                    nxt.append(cst)
                            cur_list = nxt
                    filtered.extend(cur_list)
                check_states = filtered
            if broken_assumption is not None and states and not check_states:
                res = ProofResult(
                    "fails", step.line,
                    f'The formal assumption "{broken_assumption}" is contradicted by earlier changes here, so this promise cannot rely on it.',
                    teach="promise_broken",
                    is_top_level=self.in_top_level,
                    assumptions=frozenset(step.assumptions),
                )
            else:
                self.promise_assumptions = step.assumptions
                try:
                    res = self._check_cond_holds(
                        step.cond, check_states, step.line,
                        lambda st, m, ce, ans, ec, ev: self._describe_failure(st, m, step.cond),
                        teach="promise_broken",
                    )
                finally:
                    self.promise_assumptions = frozenset()
                if step.assumptions:
                    res.assumptions = frozenset(step.assumptions)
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
                if step.expr is None and self.fail_record is not None:
                    self._record_failure("unknown", st, step.line, "I can't tell whether this value can fail")
                try:
                    pairs = self._eval_expr_branches(step.expr, st)
                except _CantTell as cant:
                    self._check_nested_workouts(step.expr, st)
                    self._record_expr_cant_tell(step.expr, st, step.line, cant)
                    pairs = [(st.copy(), ("unknown", cant.reason))]
                for nst, val in pairs:
                    if step.target_kind == "var":
                        self._forget_recognition_thresholds(nst, step.target)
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
                        old_snap = nst.patch_facts["snapshots"].pop(step.target, None)
                        nst.patch_facts["snapshot_states"].pop(step.target, None)
                        old_patch = nst.patch_facts["patches"].pop(step.target, None)
                        if old_snap is not None or old_patch is not None:
                            nst.patch_facts["pending"].clear()
                            nst.patch_facts["roundtrips"].clear()
                            if old_snap is not None and nst.patch_facts["current"].get(old_snap[0]) == (step.target, old_snap[1]):
                                nst.patch_facts["current"][old_snap[0]] = None
                        if isinstance(val, tuple) and val and val[0] == "snapshot-candidate":
                            capture = val[1]
                            nst.patch_facts["snapshots"][step.target] = (capture.world_id, capture.slot)
                            nst.patch_facts["snapshot_states"][step.target] = (
                                capture.slot, self._patch_projection(nst), self._patch_context(nst)
                            )
                            nst.patch_facts["current"][capture.world_id] = (step.target, capture.slot)
                            nst.patch_facts["roundtrips"].clear()
                            val = ("snapshot", step.target, capture.world_id)
                        elif isinstance(val, tuple) and val and val[0] == "patch-candidate":
                            patch_value = replace(val[1], slot=step.target, patch_id=step.target, before_snapshot_id=val[2])
                            nst.patch_facts["patches"][step.target] = patch_value
                            val = ("patch", step.target)
                        origins = self._method_origins(nst, step.origin)
                        nst.env[step.target] = val
                        self._set_origins(nst, step.target, origins)
                        if step.name and step.val_type:
                            nst.note_var(step.target, nice_label(step.name), step.val_type)
                        if step.target in self.compiler.globals.names:
                            self._after_mutation_reactions(nst, is_global=True)
                    elif step.target_kind == "field":
                        try:
                            tpairs = self._eval_expr_branches(step.target, nst)
                        except _CantTell as cant:
                            self._check_nested_workouts(step.target, nst)
                            if self.fail_record is not None and not cant.nonfailing:
                                self._record_failure("unknown", nst, cant.line or step.line, f"I can't tell whether this target can fail: {cant.reason}")
                            if step.prop in ("value", "passage", "start", "end"):
                                self._forget_grounded_evidence(nst)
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
                                if step.prop in ("value", "passage", "start", "end"):
                                    self._forget_grounded_evidence(tst, tid)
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
                                            if not self.paired:
                                                self._assume_rules_for_thing(tst, tid, only_prop=step.prop)
                                fkey = (tid, step.prop)
                                pre_tst = tst.copy()
                                old_val = tst.fields.get(fkey)
                                if fkey not in tst.old_fields and fkey not in tst.written_fields:
                                    if fkey in tst.fields:
                                        tst.old_fields[fkey] = tst.fields[fkey]
                                    elif step.val_type:
                                        try:
                                            init_v = self._make_unknown_for_type(tst, step.val_type, f"{self._thing_label(tst, tid)}'s {step.prop}", source="field")
                                            tst.old_fields[fkey] = init_v
                                            pre_tst.old_fields[fkey] = init_v
                                            pre_tst.fields[fkey] = init_v
                                            old_val = init_v
                                        except _CantTell:
                                            pass
                                if self.check_rules:
                                    self._check_uniqueness_rules(
                                        tst, tid, kind_key, step.prop, val, step.line,
                                        old_val=old_val, is_create=False, pre_state=pre_tst, fail_bucket=fail_bucket,
                                    )
                                life_spec = step.lifecycle_spec
                                if life_spec is None and step.val_type:
                                    plain_vt = step.val_type[:-1] if step.val_type.endswith("?") else step.val_type
                                    life_spec = getattr(self.compiler, "lifecycles", {}).get(plain_vt)
                                if life_spec is not None:
                                    self._check_lifecycle_transition(pre_tst, tid, step.prop, old_val, val, life_spec, step.line, fail_bucket=fail_bucket)
                                tst.written_fields.add(fkey)
                                tst.fields[fkey] = val
                                tst.absent_unique = [
                                    (ak, ap, av) for ak, ap, av in tst.absent_unique
                                    if not (ap == step.prop and kind_key is not None and self._is_subkind(kind_key, ak))
                                ]
                                self._invalidate_unaliased_field(tst, tid, kind_key, step.prop)
                                self._evict_thing_judges(tst, tid)
                                if self.check_rules:
                                    if isinstance(val, tuple) and val[0] == "unknown":
                                        self._mark_rules_unknown_for_prop(kind_key, step.prop)
                                        if self.fail_record is not None and kind_key is not None:
                                            for rule in [*self._rules_of_thing(tst, tid, kind_key),
                                                         *self._rules_of_thing(tst, tid, kind_key, "history_rules")]:
                                                rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
                                                if step.prop in rprops:
                                                    self._record_failure(
                                                        "unknown", tst, step.line,
                                                        f'I can\'t tell whether it can break "{rule.text.rstrip(".")}"',
                                                        kind="broken rule",
                                                    )
                                        if fail_bucket is not None and kind_key is not None and self._rules_of_thing(tst, tid, kind_key):
                                            fail_bucket.append(pre_tst)
                                    elif self.paired is not None:
                                        self.paired.append((tid, step.prop, step.line, step.expr_text, old_val))
                                    else:
                                        self._check_mutation_rules(tst, tid, step.prop, step.line, step.expr_text,
                                                                   pre_state=pre_tst, fail_bucket=fail_bucket)
                                        self._check_history_rules(tst, tid, step.prop, old_val, step.line, step.expr_text,
                                                                  pre_tst, fail_bucket)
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
                        pre_adj = nst.copy()
                        nst.adjs[(tid, step.adj)] = ("lit", step.value)
                        if self.check_rules:
                            self._check_history_rules(nst, tid, line=step.line, pre_state=pre_adj, fail_bucket=fail_bucket)
                        self._invalidate_unaliased_adj(nst, tid, kind_key, step.adj)
                        self._evict_thing_judges(nst, tid)
                        self._after_mutation_reactions(nst, kind_key=kind_key)
                    out.append(nst)
            return out
        if isinstance(step, SIf):
            remaining = states
            done = []
            for number, (cond, body) in enumerate(step.branches):
                taken = []
                not_taken = []
                try:
                    for st in remaining:
                        taken.extend(self._split_cond(cond, True, st.copy()))
                        not_taken.extend(self._split_cond(cond, False, st.copy()))
                except _CantTell as cant:
                    rest = replace(step, branches=step.branches[number:])
                    return done + self._either_branch(rest, remaining, cant.reason, return_bucket, loop_stack, fail_bucket)
                taken = self._propagate_deferred(taken)
                not_taken = self._propagate_deferred(not_taken)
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
            return self._dedup_states(done)
        if isinstance(step, SUnderstood):
            if self.fail_record is not None and states:
                self._record_failure("fails", states[0], step.line, step.reason)
            out = []
            for st in states:
                nst = st.copy()
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._set_origins(nst, step.slot, {"model_inferred"})
                outer = nst.env.get(step.slot)
                known = isinstance(outer, tuple) and outer[0] == "thing"
                for name, type_ in step.required if known else ():
                    nested = nst.fields.get((outer[1], name))
                    if isinstance(nested, tuple) and nested[0] == "thing":
                        try:
                            nst.fields[(nested[1], "value")] = self._make_unknown_for_type(
                                nst, type_, f"understood {name}", source="model")
                        except _CantTell:
                            continue
                kept = [nst]
                for rule in step.rules if known else ():
                    try:
                        kept = [branch for state in kept for branch in self._split_cond(rule, True, state)]
                    except _CantTell:
                        continue
                out.extend(kept)
            return out
        if isinstance(step, SExtract):
            if self.fail_record is not None:
                for state in states:
                    self._record_failure("fails", state, step.line, "asking a model can fail")
            out = []
            for st in states:
                nst = st.copy()
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._forget_recognition_thresholds(nst, step.slot)
                if step.slot in nst.env and step.slot not in nst.old_env and step.slot not in nst.written_env:
                    nst.old_env[step.slot] = nst.env[step.slot]
                try:
                    source_value = self._eval_one_val(step.source, nst)
                    outer = self._make_unknown_for_type(
                        nst, step.result_type, nice_label(step.name), source="model"
                    )
                except _CantTell as cant:
                    source_value = None
                    outer = ("unknown", cant.reason)
                nst.env[step.slot] = outer
                nst.var_types[step.slot] = step.result_type
                nst.written_env.add(step.slot)
                if isinstance(outer, tuple) and outer[0] == "thing":
                    outer_kind = nst.thing_kinds.get(outer[1])
                    outer_def = self.compiler.kinds.get(outer_kind) if outer_kind else None
                    if outer_def is not None:
                        for field_name, _field_type in step.fields:
                            nested_type = outer_def.fields.get(field_name)
                            if nested_type is None:
                                continue
                            try:
                                nested = self._make_unknown_for_type(
                                    nst, nested_type,
                                    f"{self._thing_label(nst, outer[1])}'s {field_name}",
                                    source="model",
                                )
                            except _CantTell:
                                continue
                            nst.fields[(outer[1], field_name)] = nested
                            if not (isinstance(nested, tuple) and nested[0] == "thing"):
                                continue
                            nested_kind = nst.thing_kinds.get(nested[1])
                            nested_def = self.compiler.kinds.get(nested_kind) if nested_kind else None
                            if nested_def is None:
                                continue
                            for prop in nested_def.fields:
                                nst.fields[(nested[1], prop)] = (
                                    "unknown", "the extracted value or its evidence may be absent"
                                )
                            if "value" in nested_def.fields and "passage" in nested_def.fields \
                                    and "start" in nested_def.fields and "end" in nested_def.fields:
                                nst.grounded_evidence[(nested[1], "value")] = (
                                    (nested[1], "passage"), (nested[1], "start"),
                                    (nested[1], "end"), source_value,
                                )
                out.append(nst)
            return out
        if isinstance(step, SScaleAssess):
            if self.fail_record is not None and states:
                self._record_failure("fails", states[0], step.line, "asking a judge can fail")
            out = []
            for st in states:
                nst = st.copy()
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                vid = nst.fresh_var("rat", "number", nice_label(step.name), source="judge",
                                    question=step.question, subject=step.subject)
                term = LinTerm.var(vid)
                nst.add_lin(term, ">=", step.low)
                nst.add_lin(term, "<=", step.high)
                nst.env[step.slot] = ("rat", term)
                nst.var_types[step.slot] = "number"
                out.append(nst)
            return out
        if isinstance(step, SRecognize):
            if self.fail_record is not None:
                for state in states:
                    self._record_failure("fails", state, step.line, "asking a judge can fail")
            out = []
            for st in states:
                nst = st.copy()
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._forget_recognition_thresholds(nst, step.slot)
                if step.likelihood_slot is not None:
                    self._forget_recognition_thresholds(nst, step.likelihood_slot)
                if step.multi_label:
                    value = self._make_unknown_for_type(
                        nst, step.result_type, nice_label(step.name), source="judge"
                    )
                    if isinstance(value, tuple) and value[0] == "coll":
                        info = nst.colls[value[1]]
                        nst.add_lin(info.len_term, "<=", Fraction(len(step.choices)))
                else:
                    value = self._make_unknown_for_type(
                        nst, step.result_type, nice_label(step.name), source="judge",
                        choices=step.choices,
                    )
                nst.env[step.slot] = value
                nst.var_types[step.slot] = step.result_type
                if step.likelihood_slot is not None:
                    likelihood = self._make_unknown_for_type(
                        nst, "percent", "the likelihood", source="judge",
                        choices=step.choices, is_likelihood=True,
                    )
                    if isinstance(likelihood, tuple) and likelihood[0] == "rat":
                        nst.add_lin(likelihood[1], ">=", Fraction(0))
                        nst.add_lin(likelihood[1], "<=", Fraction(1))
                    nst.env[step.likelihood_slot] = likelihood
                    nst.var_types[step.likelihood_slot] = "percent"
                    if not step.multi_label and step.result_type.endswith("?"):
                        nst.recognition_thresholds[step.slot] = (
                            step.likelihood_slot, step.threshold
                        )
                out.append(nst)
            return out
        if isinstance(step, SPanelCountInputs):
            if (not step.slots or len(step.labels) != len(step.slots)
                    or len(set(step.slots)) != len(step.slots) or len(set(step.labels)) != len(step.labels)
                    or any(not isinstance(slot, str) or not slot for slot in step.slots)
                    or any(not isinstance(label, str) or not label for label in step.labels)
                    or type(step.perspective_count) is not int or step.perspective_count < 1
                    or type(step.mandatory_vote_count) is not int
                    or not 0 <= step.mandatory_vote_count <= step.perspective_count
                    or type(step.judge_count) is not int or step.judge_count != step.perspective_count):
                raise _CantTell("the panel vote schedule is unsupported", step.line)
            if self.fail_record is not None:
                for state in states:
                    self._record_failure("fails", state, step.line, "asking a panel judge can fail")
            out = []
            for state in states:
                if fail_bucket is not None:
                    fail_bucket.extend(state.copy() for _ in range(step.judge_count))
                nst = state.copy()
                terms = []
                for slot, label in zip(step.slots, step.labels):
                    vid = nst.fresh_var("rat", "number", label, whole=True)
                    term = LinTerm.var(vid)
                    nst.add_lin(term, ">=", Fraction(0))
                    nst.add_lin(term, "<=", Fraction(step.perspective_count))
                    nst.env[slot] = ("rat", term)
                    nst.var_types[slot] = "number"
                    terms.append(term)
                total = LinTerm(Fraction(0))
                for term in terms:
                    total += term
                nst.add_lin(total, ">=", Fraction(step.mandatory_vote_count))
                nst.add_lin(total, "<=", Fraction(step.perspective_count))
                out.append(nst)
            return out
        if isinstance(step, SJudge):
            if self.fail_record is not None:
                for state in states:
                    self._record_failure("fails", state, step.line, "asking a judge can fail")
            out = []
            for st in states:
                nst = st.copy()
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._forget_recognition_thresholds(nst, step.slot)
                if step.lslot is not None:
                    self._forget_recognition_thresholds(nst, step.lslot)
                q_val = self._eval_judge_text(step.question_expr, step.question_text, nst)
                s_val = self._eval_judge_text(step.subject_expr, step.subject_text, nst)
                cset_key = (step.cset.name, step.may_abstain, step.canonical_choices) if step.cset is not None else None
                if q_val is not None and s_val is not None:
                    q_key = (q_val, s_val, cset_key, step.scale)
                    if q_key in nst.known_judges:
                        val, lval, prev_line = nst.known_judges[q_key]
                        nst.env[step.slot] = val
                        result_type = "percent" if step.cset is None else step.cset.name
                        if step.may_abstain and step.cset is not None:
                            result_type += "?"
                        nst.var_types[step.slot] = result_type
                        if step.lslot is not None:
                            nst.var_types[step.lslot] = "percent"
                            if lval is None:
                                choices = tuple(step.cset.displays)
                                lvid = nst.fresh_var("rat", "percent", nice_label(step.lname), source="judge",
                                                     question=q_val, subject=s_val,
                                                     choices=choices, scale=step.scale,
                                                     is_likelihood=True)
                                nst.add_lin(LinTerm.var(lvid), ">=", Fraction(0))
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
                    choices = tuple(step.cset.choices if step.canonical_choices else step.cset.displays)
                    result_type = step.cset.name + "?" if step.may_abstain else step.cset.name
                    domain = (None,) + choices if step.may_abstain else choices
                    vid = nst.fresh_var("choice", result_type, nice_label(step.name), domain=domain, source="judge",
                                        question=q_str, subject=s_str, choices=choices, scale=step.scale)
                    val = ("sym", vid)
                    lval = None
                    if step.lslot is not None:
                        lvid = nst.fresh_var("rat", "percent", nice_label(step.lname), source="judge",
                                             question=q_str, subject=s_str, choices=choices, scale=step.scale,
                                             is_likelihood=True)
                        nst.add_lin(LinTerm.var(lvid), ">=", Fraction(0))
                        nst.add_lin(LinTerm.var(lvid), "<=", Fraction(1))
                        lval = ("rat", LinTerm.var(lvid))
                        nst.env[step.lslot] = lval
                        nst.var_types[step.lslot] = "percent"
                    nst.env[step.slot] = val
                    nst.var_types[step.slot] = result_type
                    if q_val is not None and s_val is not None:
                        nst.known_judges[(q_val, s_val, cset_key, step.scale)] = (val, lval, step.line)
                    out.append(nst)
            return out
        if isinstance(step, SAsk):
            if self.fail_record is not None and states:
                msg = "asking a model can fail" if step.source == "model" else "asking for a reply can fail"
                self._record_failure("fails", states[0], step.line, msg)
            out = []
            for st in states:
                nst = st.copy()
                self._forget_recognition_thresholds(nst, step.slot)
                if step.tool_procs:
                    self._havoc_for_tool_procs(nst, step.tool_procs)
                if fail_bucket is not None:
                    fail_bucket.append(nst.copy())
                t = step.type_ + "?" if step.optional and not step.type_.endswith("?") else step.type_
                nst.var_types[step.slot] = t
                try:
                    nst.env[step.slot] = self._make_unknown_for_type(nst, t, nice_label(step.name), source=step.source)
                except _CantTell as cant:
                    nst.env[step.slot] = ("unknown", cant.reason)
                if step.origin is not None:
                    self._set_origins(nst, step.slot, step.origin.origins)
                if step.where_sym is not None:
                    wcond = SBool("or", (SIsNone(SVar(step.slot, step.name, t)), step.where_sym)) if step.optional else step.where_sym
                    try:
                        out.extend(self._split_cond(wcond, True, nst))
                        continue
                    except _CantTell:
                        pass
                out.append(nst)
            return out
        if isinstance(step, SProposalReadable):
            out = []
            for st in states:
                nst = st.copy()
                vid = nst.fresh_var("bool", "yes or no", "proposal reply is readable",
                                    domain=(True, False), source="proposal_readability")
                nst.env[step.slot] = ("sym", vid)
                nst.var_types[step.slot] = "yes or no"
                out.append(nst)
            return out
        if isinstance(step, SProposalFallback):
            out = []
            for st in states:
                nst = st.copy()
                value = nst.env.pop(step.slot, None)
                nst.var_types.pop(step.slot, None)
                if step.unreadable:
                    for vid in self._collect_expr_vids(value):
                        nst.metas[vid] = replace(nst.metas[vid], source="proposal_candidate_unreadable")
                out.append(nst)
            return out
        if isinstance(step, (SRevisionAction, SRevisionRead)):
            return states
        if isinstance(step, SCreate):
            out = []
            for st in states:
                pre_st = st.copy()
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
                if K is not None and getattr(self.compiler, "lifecycles", None):
                    for prop, _ in step.fields:
                        ftype = K.fields.get(prop, "")
                        opt_f = ftype.endswith("?")
                        plain_ft = ftype[:-1] if opt_f else ftype
                        life_spec = self.compiler.lifecycles.get(plain_ft)
                        if life_spec is not None and life_spec.initial is not None and prop not in K.permanent_fields:
                            self._check_lifecycle_initial(nst, nst.fields.get((tid, prop)), life_spec, opt_f, step.line, fail_bucket=fail_bucket)
                if step.slot is not None:
                    nst.env[step.slot] = ("thing", tid)
                    nst.var_types[step.slot] = step.kind
                if self.check_rules:
                    for prop, _ in step.fields:
                        val = nst.fields.get((tid, prop))
                        self._check_uniqueness_rules(
                            nst, tid, step.kind, prop, val, step.line,
                            is_create=True, pre_state=pre_st, fail_bucket=fail_bucket,
                        )
                        if isinstance(val, tuple) and val[0] == "unknown":
                            self._mark_rules_unknown_for_prop(step.kind, prop)
                        else:
                            self._check_mutation_rules(nst, tid, prop, step.line, pre_state=pre_st, fail_bucket=fail_bucket)
                    self._check_history_rules(nst, tid, line=step.line, pre_state=pre_st, fail_bucket=fail_bucket)
                nst.absent_unique = [
                    (ak, ap, av) for ak, ap, av in nst.absent_unique
                    if not self._is_subkind(step.kind, ak)
                ]
                self._after_mutation_reactions(nst, kind_key=step.kind)
                for kind, prop in self.compiler.linked_kind_fields:
                    if self._is_subkind(step.kind, kind) and (tid, prop) in nst.fields:
                        nst.fields[(tid, prop)] = ("unknown", "a kept value may change it")
                out.append(nst)
            return out
        if isinstance(step, SRemove):
            if self.fail_record is not None and states:
                self._record_failure(
                    "fails", states[0], step.line,
                    "removing a thing can fail if another thing still refers to it",
                    kind="refused removal",
                )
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
                    rem_kind = nst.thing_kinds.get(tid)
                    nst.perspective_beliefs = {
                        key: value for key, value in nst.perspective_beliefs.items()
                        if key[0] != tid and key[1] != tid
                    }
                    self._invalidate_removed_refs(nst, tid, rem_kind, step.line)
                else:
                    nst.perspective_beliefs.clear()
                    nst.perspective_complete = False
                    rem_kind = nst.thing_kinds.get(tval[1]) if (isinstance(tval, tuple) and tval[0] == "thing") else None
                    self._invalidate_removed_refs(nst, None, rem_kind, step.line)
                self._evict_thing_judges(nst)
                self._after_mutation_reactions(nst, is_global=True)
                out.append(nst)
            return out
        if isinstance(step, STry):
            if step.retry_count_sym is not None:
                self._check_count(step.retry_count_sym, states, step.line, 1, "retry", fail_bucket)
            if step.retry_wait_sym is not None:
                for st in states:
                    try:
                        wval = self._eval_one_val(step.retry_wait_sym, st)
                    except _CantTell:
                        if fail_bucket is not None:
                            fail_bucket.append(st.copy())
                        self._record_failure("unknown", st, step.line, "retry wait could not be checked", kind="bad number")
                        continue
                    wt = self._to_lin(wval)
                    if wt is not None:
                        bad_w = st.copy()
                        bad_w.add_lin(wt, "<", Fraction(0))
                        if bad_w.can_hold():
                            if fail_bucket is not None:
                                fail_bucket.append(bad_w)
                            self._record_failure("fails", bad_w, step.line,
                                                 "wait between attempts may be negative", kind="bad number")
            saved = [st.copy() for st in states]
            local_returns = [] if step.always_steps else return_bucket
            local_loops = tuple({"id": ctx["id"], "skips": [], "stops": []} for ctx in loop_stack) if step.always_steps else loop_stack
            body_fails = []
            has_catch_all = (
                any(tests is None or tests == () for tests, _ in step.handlers)
                or any(cn is None for cn in getattr(step, "caught_names", ()))
            )
            specific_caught = set()
            for cnames in getattr(step, "caught_names", ()):
                if cnames is not None:
                    specific_caught.update(cnames)
            for tests, _ in step.handlers:
                if tests is not None:
                    for test in tests:
                        if isinstance(test, str):
                            specific_caught.add(test)
            implicit_kinds = list(getattr(step, "implicit_failures", ()))
            stry_info = detail_of(step)
            if stry_info.get("within_sym") is not None and "timeout" not in implicit_kinds:
                implicit_kinds.append("timeout")
            if stry_info.get("while_sym") is not None and "interruption" not in implicit_kinds:
                implicit_kinds.append("interruption")
            if not has_catch_all and implicit_kinds and self.fail_record is not None:
                for imp_kind in implicit_kinds:
                    if imp_kind not in specific_caught:
                        for st in saved:
                            self._record_failure(
                                "unknown", st, step.line,
                                f"this try can fail because of {imp_kind}",
                                kind=imp_kind,
                            )
            if has_catch_all:
                self.caught_all_depth += 1
            elif specific_caught:
                self.caught_kinds_stack.append(specific_caught)
            outer, self.expected_line = self.expected_line, step.line if stry_info.get("expects_failure") else None
            try:
                ok_out = self._exec_steps(step.body, states, local_returns, local_loops, fail_bucket=body_fails)
            finally:
                self.expected_line = outer
                if has_catch_all:
                    self.caught_all_depth -= 1
                elif specific_caught:
                    self.caught_kinds_stack.pop()
            fail_out = []
            handler_fails = []
            for _, hbody in step.handlers:
                fail_out.extend(self._exec_steps(hbody, [st.copy() for st in saved], local_returns, local_loops, fail_bucket=handler_fails))
            escaping_fails = list(handler_fails)
            if not has_catch_all:
                escaping_fails.extend(st.copy() for st in saved)
            combined = self._dedup_states(ok_out + fail_out)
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
                        try:
                            for nst, val in self._eval_expr_branches(step.expr, st):
                                return_bucket.append((nst, val))
                        except _CantTell as cant:
                            self._check_nested_workouts(step.expr, st)
                            self._record_expr_cant_tell(step.expr, st, step.line, cant)
                            return_bucket.append((st.copy(), ("unknown", cant.reason)))
                    else:
                        if self.fail_record is not None and not step.is_stop:
                            self._record_failure("unknown", st, step.line, "I can't tell whether this value can fail")
                        return_bucket.append((st, None))
            return []
        if isinstance(step, SFail):
            if step.kind != "end":
                if self.fail_record is not None and states:
                    self._record_failure("fails", states[0], step.line, "it can fail here", kind="failure")
                if fail_bucket is not None:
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
            self._check_authority_denials(step, states)
            return self._exec_call(step, states, fail_bucket=fail_bucket)
        if isinstance(step, SSeedRandom):
            out = []
            for st in states:
                try:
                    val = self._eval_one_val(step.val, st)
                except _CantTell:
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    self._record_failure("unknown", st, step.line, "random seed could not be checked", kind="bad number")
                    out.append(st)
                    continue
                lt = self._to_lin(val)
                if lt is None or not self._is_guaranteed_whole(st, val):
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    self._record_failure("fails", st, step.line, "a numeric random seed must be a whole number", kind="bad number")
                    if lt is not None and lt.is_const() and lt.const.denominator != 1:
                        continue
                out.append(st)
            return out
        if isinstance(step, SDrawInt):
            out = []
            for st in states:
                try:
                    lo_v = self._eval_one_val(step.lo, st)
                    hi_v = self._eval_one_val(step.hi, st)
                except _CantTell:
                    if fail_bucket is not None:
                        fail_bucket.append(st.copy())
                    self._record_failure("unknown", st, step.line, "random draw bounds could not be checked", kind="bad number")
                    nst = st.copy()
                    vid = nst.fresh_var("rat", "number", nice_label(step.ret_name or "result"), source="var", whole=True)
                    out.extend(self._bind_call_result(nst, step, ("rat", LinTerm.var(vid))))
                    continue
                ok_whole = self._is_guaranteed_whole(st, lo_v) and self._is_guaranteed_whole(st, hi_v)
                lo_t, hi_t = self._to_lin(lo_v), self._to_lin(hi_v)
                can_gt = True
                bad_st = st.copy()
                if lo_t is not None and hi_t is not None:
                    bad_st.add_lin(lo_t - hi_t, ">", Fraction(0))
                    can_gt = bad_st.can_hold()
                if not ok_whole or can_gt:
                    if fail_bucket is not None:
                        fail_bucket.append(bad_st if can_gt else st.copy())
                    self._record_failure("fails", bad_st if can_gt else st, step.line,
                                         "random draw bounds may be out of order or not whole numbers", kind="bad number")
                nst = st.copy()
                if lo_t is not None and hi_t is not None:
                    nst.add_lin(lo_t - hi_t, "<=", Fraction(0))
                    if not nst.can_hold():
                        continue
                vid = nst.fresh_var("rat", "number", nice_label(step.ret_name or "result"), source="var", whole=True)
                vterm = LinTerm.var(vid)
                if lo_t is not None:
                    nst.add_lin(vterm - lo_t, ">=", Fraction(0))
                if hi_t is not None:
                    nst.add_lin(vterm - hi_t, "<=", Fraction(0))
                out.extend(self._bind_call_result(nst, step, ("rat", vterm)))
            return out
        if isinstance(step, SDrawChance):
            out = []
            for st in states:
                nst = st.copy()
                vid = nst.fresh_var("rat", "percent", nice_label(step.ret_name or "result"), source="var")
                vterm = LinTerm.var(vid)
                nst.add_lin(vterm, ">=", Fraction(0))
                nst.add_lin(vterm, "<=", Fraction(1))
                out.extend(self._bind_call_result(nst, step, ("rat", vterm)))
            return out
        if isinstance(step, SPick):
            out = []
            for st in states:
                nst = st.copy()
                src_v = None
                try:
                    src_v = self._eval_one_val(step.source, nst)
                except _CantTell:
                    src_v = None
                res_v = ("unknown", "random pick")
                if isinstance(src_v, tuple) and src_v[0] == "coll" and src_v[1] in nst.colls:
                    info = nst.colls[src_v[1]]
                    chk_pos = nst.copy()
                    chk_pos.add_lin(info.len_term, ">", Fraction(0))
                    chk_zero = nst.copy()
                    chk_zero.add_lin(info.len_term, "==", Fraction(0))
                    can_pos = chk_pos.can_hold()
                    can_zero = chk_zero.can_hold()
                    if can_zero and not can_pos:
                        res_v = ("lit", None)
                    elif can_pos and not can_zero:
                        try:
                            res_v = self._make_unknown_for_type(nst, step.item_type, nice_label(step.ret_name or "result"), source="var")
                        except _CantTell as cant:
                            res_v = ("unknown", cant.reason)
                    else:
                        try:
                            res_v = self._make_unknown_for_type(nst, step.item_type + "?", nice_label(step.ret_name or "result"), source="var")
                        except _CantTell as cant:
                            res_v = ("unknown", cant.reason)
                out.extend(self._bind_call_result(nst, step, res_v))
            return out
        if isinstance(step, SShuffle):
            out = []
            for st in states:
                nst = st.copy()
                if step.target is not None:
                    kind = step.target[0]
                    if kind == "var":
                        slot = step.target[1]
                        old_v = nst.env.get(slot)
                        if isinstance(old_v, tuple) and old_v[0] == "coll" and old_v[1] in nst.colls:
                            info = nst.colls[old_v[1]]
                            new_v = self._alloc_coll(nst, CollInfo("list", info.type_, info.len_term, item_facts=info.item_facts))
                            if slot in nst.env and slot not in nst.old_env and slot not in nst.written_env:
                                nst.old_env[slot] = nst.env[slot]
                            nst.written_env.add(slot)
                            nst.env[slot] = new_v
                    elif kind == "field":
                        owner_sym, prop, _ = step.target[1], step.target[2], step.target[3]
                        try:
                            ov = self._eval_one_val(owner_sym, nst)
                        except _CantTell:
                            ov = None
                        if isinstance(ov, tuple) and ov[0] == "thing":
                            key = (ov[1], prop)
                            old_v = nst.fields.get(key)
                            if isinstance(old_v, tuple) and old_v[0] == "coll" and old_v[1] in nst.colls:
                                info = nst.colls[old_v[1]]
                                new_v = self._alloc_coll(nst, CollInfo("list", info.type_, info.len_term, item_facts=info.item_facts))
                                if key in nst.fields and key not in nst.old_fields and key not in nst.written_fields:
                                    nst.old_fields[key] = nst.fields[key]
                                nst.written_fields.add(key)
                                nst.fields[key] = new_v
                out.append(nst)
            return out
        if isinstance(step, SIndirectCall):
            if self.active_dec is not None:
                self.active_dec[5].append(("unknown", step.line, f'performing "{step.label}" could call back recursively'))
            out = []
            for st in states:
                for a in step.args:
                    self._check_nested_workouts(a, st)
                if self.fail_record is not None:
                    self._record_failure("fails", st, step.line, f'"{step.label}" does not promise that it never fails')
                nst = st.copy()
                if not step.pure:
                    nst = self._havoc(
                        nst, set(nst.env), {"*"}, {"*"},
                        unknown_reason=f'performing "{step.label}" may change the world',
                        beliefs_mod=True,
                    )
                    nst.absent_unique = []
                if fail_bucket is not None:
                    fail_bucket.append(nst.copy())
                ret_val = None
                if step.ret_type is not None:
                    try:
                        ret_val = self._make_unknown_for_type(
                            nst, step.ret_type,
                            nice_label(step.ret_name) if step.ret_name else f'the result of "{step.label}"',
                            source="call",
                        )
                    except _CantTell as cant:
                        ret_val = ("unknown", cant.reason)
                out.extend(self._bind_call_result(nst, step, ret_val))
            return self._dedup_states(out)
        if isinstance(step, SFind):
            if self.fail_record is not None and states:
                self._record_failure("fails", states[0], step.line, 'a "Find" block can reach its step limit')
            out = []
            for st in states:
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                fst = st.copy()
                bound_checks = []
                for slot, vname, vtype, is_whole, lo_sym, hi_sym, skind in step.vars:
                    try:
                        val = self._make_unknown_for_type(fst, vtype, nice_label(vname), source="var")
                    except _CantTell as cant:
                        val = ("unknown", cant.reason)
                    fst.env[slot] = val
                    if is_whole and isinstance(val, tuple) and val[0] == "rat":
                        term = val[1]
                        if len(term.coeffs) == 1 and term.const == 0:
                            fst.whole_vids.add(next(iter(term.coeffs)))
                    vref = SVar(slot, vname, vtype)
                    if lo_sym is not None:
                        bound_checks.append(SCmp(">=", vref, lo_sym))
                    if hi_sym is not None:
                        bound_checks.append(SCmp("<=", vref, hi_sym))
                found_states = [fst]
                for cond_sym in tuple(bound_checks) + step.constraints:
                    if cond_sym is None or not found_states:
                        continue
                    nxt = []
                    for cur in found_states:
                        try:
                            nxt.extend(self._split_cond(cond_sym, True, cur.copy()))
                        except _CantTell:
                            nxt.append(cur)
                    found_states = self._propagate_deferred(nxt)
                out.extend(found_states)
                ist = st.copy()
                for slot, vname, vtype, is_whole, lo_sym, hi_sym, skind in step.vars:
                    ist.env[slot] = ("lit", None)
                if step.has_none:
                    out.extend(self._exec_steps(step.none_body, [ist], return_bucket, loop_stack, fail_bucket))
                elif not step.certain:
                    out.append(ist)
            return self._dedup_states(out)
        if isinstance(step, SSuppose):
            out = []
            for st in states:
                ist = [st.copy()]
                for slot, type_ in step.params:
                    ist = self._bind_case(ist, slot, type_, slot)
                inner_ret = []
                inner_fail = []
                try:
                    live = self._exec_steps(step.body, ist, return_bucket=inner_ret, loop_stack=(), fail_bucket=inner_fail)
                except _CantTell as cant:
                    if self._contains_obligation(step.body) or step.return_slot is None and _leaves(step.body):
                        raise
                    if self.check_rules:
                        self._mark_rules_unknown_after(step.body)
                    live, inner_ret, inner_fail = [st], [(st, ("unknown", cant.reason))], [st]
                    if step.return_slot is None:
                        inner_ret = []
                    if self.fail_record is not None:
                        self._record_failure("unknown", st, step.line, f"I can't tell whether what is imagined can fail: {cant.reason}")
                if fail_bucket is not None and inner_fail:
                    fail_bucket.append(st.copy())
                if step.return_slot is not None:
                    if inner_ret:
                        nst = st.copy()
                        if len(inner_ret) == 1:
                            _, rval = inner_ret[0]
                            if isinstance(rval, tuple) and rval[0] == "lit":
                                nst.env[step.return_slot] = rval
                            elif isinstance(rval, tuple) and rval[0] == "rat" and not rval[1].coeffs:
                                nst.env[step.return_slot] = ("rat", LinTerm(rval[1].const, {}))
                            else:
                                try:
                                    nst.env[step.return_slot] = self._make_unknown_for_type(
                                        nst, step.return_type, nice_label(step.return_name), source="var",
                                    )
                                except _CantTell as cant:
                                    nst.env[step.return_slot] = ("unknown", cant.reason)
                        else:
                            try:
                                nst.env[step.return_slot] = self._make_unknown_for_type(
                                    nst, step.return_type, nice_label(step.return_name), source="var",
                                )
                            except _CantTell as cant:
                                nst.env[step.return_slot] = ("unknown", cant.reason)
                        out.append(nst)
                else:
                    if inner_ret and return_bucket is not None:
                        for _, rval in inner_ret:
                            if rval is None:
                                return_bucket.append((st.copy(), None))
                            elif isinstance(rval, tuple) and rval[0] == "lit":
                                return_bucket.append((st.copy(), rval))
                            elif isinstance(rval, tuple) and rval[0] == "rat" and not rval[1].coeffs:
                                return_bucket.append((st.copy(), ("rat", LinTerm(rval[1].const, {}))))
                            else:
                                return_bucket.append((st.copy(), ("unknown", "returned from Suppose")))
                    if live:
                        out.append(st.copy())
            return self._dedup_states(out)
        if isinstance(step, SConsider):
            out = []
            for st in states:
                any_branch_fail = False
                saved_fr = self.fail_record
                for bsteps in step.branches:
                    b_fail = []
                    self.fail_record = None
                    try:
                        b_live = self._exec_steps(bsteps, [st.copy()], return_bucket=return_bucket, loop_stack=(), fail_bucket=b_fail)
                    finally:
                        self.fail_record = saved_fr
                    if b_fail:
                        any_branch_fail = True
                    for bs in b_live:
                        self._check_nested_workouts(step.score_expr, bs)
                        score_fail_rec = []
                        prev_fr = self.fail_record
                        self.fail_record = score_fail_rec
                        try:
                            self._check_expr_failures(step.score_expr, bs)
                            if step.provided_cond is not None:
                                self._check_expr_failures(step.provided_cond, bs)
                        except _CantTell:
                            any_branch_fail = True
                        finally:
                            self.fail_record = prev_fr
                        if score_fail_rec:
                            any_branch_fail = True
                        if step.provided_cond is not None:
                            self._check_nested_workouts(step.provided_cond, bs)
                            try:
                                q_states = self._split_cond(step.provided_cond, True, bs.copy())
                            except _CantTell:
                                any_branch_fail = True
                                q_states = [bs]
                            out.extend(self._propagate_deferred(q_states))
                        else:
                            out.append(bs)
                can_none = step.provided_cond is not None or any_branch_fail or not step.branches
                if can_none:
                    if step.has_none:
                        out.extend(self._exec_steps(step.none_body, [st.copy()], return_bucket, loop_stack, fail_bucket))
                    else:
                        if fail_bucket is not None:
                            fail_bucket.append(st.copy())
                        if self.fail_record is not None:
                            self._record_failure("fails", st, step.line, 'no possibility in "Consider these possibilities:" may fit')
            return self._dedup_states(out)
        if isinstance(step, SRank):
            out = []
            for st in states:
                try:
                    pairs = self._eval_expr_branches(step.source, st)
                except _CantTell as cant:
                    self._check_nested_workouts(step.source, st)
                    pairs = [(st.copy(), ("unknown", cant.reason))]
                for nst, source in pairs:
                    if self.fail_record is not None or fail_bucket is not None:
                        from ._comparison import MAX_RANK_ITEMS
                        info = nst.colls.get(source[1]) if isinstance(source, tuple) and source[0] == "coll" else None
                        length = info.len_term if info is not None else None
                        for limit, reason, kind in (
                            (MAX_RANK_ITEMS, "the ranking can exceed its item limit", "a scan limit"),
                            (1, "asking a judge can fail", None),
                        ):
                            failure = nst.copy()
                            if isinstance(length, LinTerm):
                                failure.add_lin(length, ">", Fraction(limit))
                                if kind is None:
                                    failure.add_lin(length, "<=", Fraction(MAX_RANK_ITEMS))
                                if not failure.can_hold():
                                    continue
                            self._record_failure("fails", failure, step.line, reason, kind=kind)
                            if fail_bucket is not None:
                                fail_bucket.append(failure)
                    if not (isinstance(source, tuple) and source[0] == "coll" and source[1] in nst.colls):
                        nst.env[step.target_slot] = ("unknown", "ranking source is not an exact collection")
                        out.append(nst)
                        continue
                    source_id = source[1]
                    result = self._permuted_copy(nst, source_id)
                    nst.env[step.target_slot] = result
                    nst.var_types[step.target_slot] = step.target_type
                    out.append(nst)
            return self._dedup_states(out)
        if isinstance(step, SCompareResult):
            out = []
            for st in states:
                try:
                    left_pairs = self._eval_expr_branches(step.left, st)
                except _CantTell as cant:
                    branch = st.copy()
                    branch.env[step.target_slot] = ("unknown", cant.reason)
                    branch.var_types[step.target_slot] = step.target_type
                    out.append(branch)
                    continue
                for left_state, left in left_pairs:
                    try:
                        right_pairs = self._eval_expr_branches(step.right, left_state)
                    except _CantTell as cant:
                        branch = left_state.copy()
                        branch.env[step.target_slot] = ("unknown", cant.reason)
                        branch.var_types[step.target_slot] = step.target_type
                        out.append(branch)
                        continue
                    for right_state, right in right_pairs:
                        for result in (left, right, ("lit", None)):
                            branch = right_state.copy()
                            branch.env[step.target_slot] = result
                            branch.var_types[step.target_slot] = step.target_type
                            out.append(branch)
            return self._dedup_states(out)
        if isinstance(step, SPause):
            return self._exec_pause(step, states)
        if isinstance(step, SDetached):
            return self._exec_detached(step, states)
        if isinstance(step, SRace):
            return self._exec_race(step, states, fail_bucket)
        if isinstance(step, SMayFail):
            if self.fail_record is not None and states:
                self._record_failure("fails", states[0], step.line, step.reason)
            if fail_bucket is not None:
                fail_bucket.extend(state.copy() for state in states)
            return states
        if isinstance(step, SOpaque):
            for ex in step.exprs:
                for st in states:
                    self._check_nested_workouts(ex, st)
                    self._check_expr_failures(ex, st)
            if _is_obligation_opaque(step):
                if self.fail_record is not None and states:
                    self._record_failure("unknown", states[0], step.line, f"I can't tell whether {step.reason} can fail")
                if fail_bucket is not None:
                    fail_bucket.extend(st.copy() for st in states)
                out = []
                for st in states:
                    nst = st.copy()
                    nst.open_world_kinds.add("obligation")
                    nst.absent_unique = [
                        (ak, ap, av) for ak, ap, av in nst.absent_unique
                        if not self._is_subkind("obligation", ak)
                    ]
                    if step.reason != "Record an obligation":
                        for tid, k in list(nst.thing_kinds.items()):
                            if self._is_subkind(k, "obligation"):
                                K = self.compiler.kinds.get(k)
                                if K is not None:
                                    for prop in K.fields:
                                        key = (tid, prop)
                                        if key in nst.fields and key not in nst.old_fields and key not in nst.written_fields:
                                            nst.old_fields[key] = nst.fields[key]
                                        nst.written_fields.add(key)
                                        nst.fields[key] = ("unknown", "an obligation changed")
                                    for adj in K.adjectives:
                                        nst.adjs[(tid, adj)] = ("unknown", "an obligation changed")
                                self._evict_thing_judges(nst, tid)
                    ob_kind = self.compiler.kinds.get("obligation")
                    if ob_kind is not None:
                        for prop in ob_kind.fields:
                            self._mark_rules_unknown_for_prop("obligation", prop)
                    self._after_mutation_reactions(nst, kind_key="obligation", is_global=False)
                    out.append(nst)
                return out
            if _is_verified_calc_opaque(step):
                if self.fail_record is not None and states:
                    self._record_failure("unknown", states[0], step.line, f"I can't tell whether {step.reason} can fail")
                if fail_bucket is not None:
                    fail_bucket.extend(st.copy() for st in states)
                return states
            if self.fail_record is not None and states:
                self._record_failure("unknown", states[0], step.line, f"I can't tell whether {step.reason} can fail")
            raise _CantTell(step.reason, step.line)
        return states

    def _exec_pause(self, step, states):
        for state in states:
            for expr in step.exprs:
                self._check_nested_workouts(expr, state)
                self._check_expr_failures(expr, state)
        if self.compiler.works_alongside:
            states = list(map(self._others_worked, states))
        if step.until is not None:
            if self.fail_record is not None and states:
                self._record_failure("unknown", states[0], step.line, "a wait for something may never end")
            return [after for state in states for after in self._waited_for(step.until, state)]
        if step.length is not None and self.fail_record is not None:
            for state in states:
                self._check_length(step, state)
        return states

    def _waited_for(self, cond, state):
        try:
            return self._split_cond(cond, True, state)
        except _CantTell:
            return [state]

    def _check_length(self, step, state):
        try:
            term = self._to_lin(self._eval_one_val(step.length, state))
        except _CantTell:
            term = None
        below = state.copy()
        if term is not None:
            below.add_lin(term, "<", Fraction(0))
        if term is None or below.can_hold():
            self._record_failure("unknown" if term is None else "fails", below, step.line,
                                 "the length of a wait may be negative")

    def _exec_strands(self, step, states, return_bucket, loop_stack, fail_bucket):
        """A strand that fails leaves the others as far as they had come."""
        failed = []
        after = self._exec_steps(step.loop.steps, states, return_bucket, loop_stack, failed)
        variables, fields, adjectives, anything, beliefs = self._modified_in(step.loop.steps)
        fail_bucket.extend(self._others_worked(state) if anything else
                           self._havoc(state, variables, fields, adjectives, beliefs_mod=beliefs) for state in failed)
        return after

    def _exec_detached(self, step, states):
        """Its sentences are checked from whatever state the rest of the program has made by then."""
        checked, self.exits_are_checked = self.exits_are_checked, False
        try:
            self._exec_steps(step.steps, list(map(self._others_worked, states)), [], (), [])
        finally:
            self.exits_are_checked = checked
        return states

    def _exec_race(self, step, states, fail_bucket):
        after, failed = [], []
        for strand in step.steps:
            after.extend(self._exec_steps((strand,), [state.copy() for state in states], None, (), failed))
        if failed and fail_bucket is not None:
            fail_bucket.extend(state.copy() for state in states)
        return after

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

    def _modified_in(self, steps, own=None):
        """What these sentences may change, without what they change directly of the thing in `own`.
        The fourth part says how far the rest reaches: which things there are (MADE), all but the
        variables of this verb (WORLD), or ANYTHING."""
        vars_mod = set()
        fields_mod = set()
        adjs_mod = set()
        kinds_mod = set()
        touches_global = False
        reach = 0
        beliefs_mod = False

        def is_own(target):
            return own is not None and isinstance(target, SVar) and target.slot == own

        def comes_and_goes(kind):
            fields_mod.update(self._fields_holding(kind))

        def walk(seq):
            nonlocal reach, touches_global, beliefs_mod
            for st in seq:
                st = _followable(st)
                if st is not None and self.compiler.works_alongside and self._may_wait(st):
                    reach = max(reach, WORLD)
                    touches_global = True
                    beliefs_mod = True
                if _is_obligation_opaque(st):
                    kinds_mod.add("obligation")
                    if st.reason != "Record an obligation":
                        ob_kind = self.compiler.kinds.get("obligation")
                        if ob_kind is not None:
                            fields_mod.update(ob_kind.fields)
                            adjs_mod.update(ob_kind.adjectives)
                elif _is_verified_calc_opaque(st):
                    continue
                elif st is None or isinstance(st, SOpaque):
                    reach = ANYTHING
                    touches_global = True
                    beliefs_mod = True
                elif isinstance(st, (SSnapshotRestore, SPatchApply, SUndoStep)):
                    reach = ANYTHING
                    touches_global = True
                    beliefs_mod = True
                    fields_mod.add("*")
                    adjs_mod.add("*")
                    vars_mod.update(self.compiler.globals.names)
                elif isinstance(st, SAttributedClaim):
                    touches_global = True
                    beliefs_mod = True
                elif isinstance(st, SIndirectCall):
                    if not st.pure:
                        reach = ANYTHING
                        touches_global = True
                        beliefs_mod = True
                        fields_mod.add("*")
                        adjs_mod.add("*")
                elif isinstance(st, SMutate):
                    touches_global = True
                    if st.kind == "var" and st.target is not None:
                        vars_mod.add(st.target)
                    elif st.kind == "field" and st.prop is not None:
                        fields_mod.add(st.prop)
                        if st.thing_kind is not None:
                            kinds_mod.add(st.thing_kind)
                    elif st.kind == "library":
                        for what, kind, changed, _ in st.target:
                            kinds_mod.add(kind)
                            (fields_mod if what == "field" else adjs_mod).add(changed)
                elif isinstance(st, SEQUENCES):
                    walk(st.steps)
                elif isinstance(st, SAtomic):
                    walk(st.body)
                elif isinstance(st, (SAssign, SAugAssign)):
                    if st.target_kind == "var":
                        vars_mod.add(st.target)
                        if st.target in self.compiler.globals.names:
                            touches_global = True
                    elif st.target_kind == "field":
                        if not is_own(st.target):
                            fields_mod.add(st.prop)
                        if st.thing_kind is not None:
                            kinds_mod.add(st.thing_kind)
                elif isinstance(st, SSetAdj):
                    if not is_own(st.target):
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
                    if own is not None and st.item_slot == own:
                        reach = ANYTHING
                    walk(st.body)
                elif isinstance(st, SFind):
                    for slot, *_ in st.vars:
                        vars_mod.add(slot)
                        if slot in self.compiler.globals.names:
                            touches_global = True
                    walk(st.none_body)
                elif isinstance(st, SSuppose):
                    if st.return_slot is not None:
                        vars_mod.add(st.return_slot)
                        if st.return_slot in self.compiler.globals.names:
                            touches_global = True
                elif isinstance(st, SConsider):
                    for bs in st.branches:
                        walk(bs)
                    walk(st.none_body)
                elif isinstance(st, (SJudge, SAsk)):
                    vars_mod.add(st.slot)
                    if isinstance(st, SJudge) and st.lslot is not None:
                        vars_mod.add(st.lslot)
                    if isinstance(st, SAsk) and st.tool_procs:
                        for tp in st.tool_procs:
                            tp_rw = getattr(tp, "may_be_rewritten", False)
                            if not tp_rw and not self.compiler._proc_mutates_world(tp) and not getattr(tp, "changes_only", None):
                                continue
                            allowed = getattr(tp, "changes_only", None)
                            if allowed is None:
                                reach = ANYTHING
                                touches_global = True
                                beliefs_mod = True
                                fields_mod.add("*")
                                adjs_mod.add("*")
                                for gb in self.compiler.globals.names.values():
                                    vars_mod.add(gb.slot)
                            else:
                                for entry in allowed:
                                    if entry[0] == "var":
                                        vars_mod.add(entry[1].slot)
                                        if entry[1].slot in self.compiler.globals.names:
                                            touches_global = True
                                    elif entry[0] == "field":
                                        fields_mod.add(entry[2])
                                        kinds_mod.add(entry[1])
                                    elif entry[0] == "beliefs":
                                        beliefs_mod = True
                                    else:
                                        reach = ANYTHING
                                        touches_global = True
                                        beliefs_mod = True
                                        fields_mod.add("*")
                                        adjs_mod.add("*")
                elif isinstance(st, SCall):
                    own_roles = {("role", p.name) for p, arg in zip(st.proc.params, st.args) if is_own(arg)}
                    if getattr(st.proc, "may_be_rewritten", False):
                        co = getattr(st.proc, "changes_only", None)
                        if co is None:
                            reach = ANYTHING
                            touches_global = True
                            beliefs_mod = True
                            fields_mod.add("*")
                            adjs_mod.add("*")
                            vars_mod.update(self.compiler.globals.names)
                        else:
                            for entry in co:
                                if entry[0] == "var":
                                    vars_mod.add(entry[1].slot)
                                    if entry[1].slot in self.compiler.globals.names:
                                        touches_global = True
                                elif entry[0] == "field":
                                    if entry[3] not in own_roles:
                                        fields_mod.add(entry[2])
                                    kinds_mod.add(entry[1])
                                elif entry[0] == "mark":
                                    if entry[3] not in own_roles:
                                        adjs_mod.add(self._resolve_adj_name(entry[1], entry[2]))
                                    kinds_mod.add(entry[1])
                                elif entry[0] == "beliefs":
                                    touches_global = True
                                    beliefs_mod = True
                                elif entry[0] == "things":
                                    reach = max(reach, REMOVED)
                                    comes_and_goes(entry[1])
                                    touches_global = True
                                    beliefs_mod = True
                                elif entry[0] != "direct":
                                    touches_global = True
                    else:
                        rw_targets = self._rewritable_call_targets(st.proc)
                        if rw_targets is None:
                            reach = ANYTHING
                            touches_global = True
                            beliefs_mod = True
                            fields_mod.add("*")
                            adjs_mod.add("*")
                            vars_mod.update(self.compiler.globals.names)
                        else:
                            for entry in rw_targets:
                                if entry[0] == "var":
                                    vars_mod.add(entry[1].slot)
                                    if entry[1].slot in self.compiler.globals.names:
                                        touches_global = True
                                elif entry[0] == "field":
                                    fields_mod.add(entry[2])
                                    kinds_mod.add(entry[1])
                                elif entry[0] == "mark":
                                    adjs_mod.add(self._resolve_adj_name(entry[1], entry[2]))
                                    kinds_mod.add(entry[1])
                                elif entry[0] == "beliefs":
                                    touches_global = True
                                    beliefs_mod = True
                                elif entry[0] == "things":
                                    reach = max(reach, REMOVED)
                                    comes_and_goes(entry[1])
                                    touches_global = True
                                    beliefs_mod = True
                                elif entry[0] != "direct":
                                    touches_global = True
                    if st.proc.effects is not None:
                        for key in _keys(st.proc.effects.changes):
                            if key[0] == "var":
                                vars_mod.add(key[1].slot)
                                if key[1].slot in self.compiler.globals.names:
                                    touches_global = True
                            elif key[0] == "field":
                                if key[3] not in own_roles:
                                    fields_mod.add(key[2])
                                kinds_mod.add(key[1])
                            elif key[0] == "mark":
                                if key[3] not in own_roles:
                                    adjs_mod.add(self._resolve_adj_name(key[1], key[2]))
                                kinds_mod.add(key[1])
                            elif key[0] == "beliefs":
                                touches_global = True
                                beliefs_mod = True
                            elif key[0] in ("things", "library", "contract"):
                                reach = max(reach, REMOVED if key[0] == "things" else ANYTHING)
                                if key[0] == "things":
                                    comes_and_goes(key[1])
                                touches_global = True
                                beliefs_mod = True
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
                            reach = ANYTHING
                            touches_global = True
                elif isinstance(st, (SCreate, SRemove)):
                    reach = max(reach, MADE if isinstance(st, SCreate) else REMOVED)
                    touches_global = True
                    beliefs_mod = True
                    if isinstance(st, SCreate):
                        kinds_mod.add(st.kind)
                        if st.slot is not None:
                            vars_mod.add(st.slot)
                    else:
                        comes_and_goes(None)

        walk(steps)
        if self.compiler.reaction_effects or (self.in_top_level and self.has_settled_or_keeps):
            fired = set()
            settled_done = False
            nonlocal_ids = {id(e) for e in getattr(self.compiler, "nonlocal_reactions", ())}
            changed = True
            while changed:
                changed = False
                for reacting, extra in self._own_reactions():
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
                    for key in _keys(extra.changes):
                        if key[0] == "var":
                            vars_mod.add(key[1].slot)
                            touches_global = True
                        elif key[0] == "field":
                            fields_mod.add(key[2])
                            kinds_mod.add(key[1])
                        elif key[0] == "mark":
                            adjs_mod.add(self._resolve_adj_name(key[1], key[2]))
                            kinds_mod.add(key[1])
                        elif key[0] == "beliefs":
                            touches_global = True
                            beliefs_mod = True
                        elif key[0] in ("things", "library", "contract"):
                            reach = max(reach, REMOVED if key[0] == "things" else WORLD)
                            if key[0] == "things":
                                comes_and_goes(key[1])
                            touches_global = True
                            beliefs_mod = True
                if self.in_top_level and self.has_settled_or_keeps and not settled_done:
                    settled_done = True
                    for key in _keys((key, None, None) for key in getattr(self.compiler, "keep_and_settled_changes", ())):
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
                        elif key[0] == "beliefs":
                            touches_global = True
                            beliefs_mod = True
                        elif key[0] in ("things", "library", "contract"):
                            reach = max(reach, REMOVED if key[0] == "things" else WORLD)
                            if key[0] == "things":
                                comes_and_goes(key[1])
                            beliefs_mod = True
                            if not touches_global:
                                touches_global = True
                                changed = True
        return vars_mod, fields_mod, adjs_mod, reach, beliefs_mod

    def _held_kinds(self, type_):
        """The thing kinds held directly or inside a list, set or map of this type."""
        if not isinstance(type_, str):
            return ()
        plain = type_.rstrip("?")
        if plain in self.compiler.kinds:
            return (plain,)
        if plain.startswith("list of "):
            return self._held_kinds(plain[len("list of "):])
        if plain.startswith("set of "):
            return self._held_kinds(plain[len("set of "):])
        if plain.startswith("map from ") and "\0to\0" in plain:
            key_t, val_t = plain[len("map from "):].split("\0to\0", 1)
            return self._held_kinds(key_t) + self._held_kinds(val_t)
        return ()

    def _kinds_overlap(self, first, second):
        if first is None or second is None:
            return True
        return self._is_subkind(first, second) or self._is_subkind(second, first)

    def _removed_kinds(self, kind):
        """The kinds removed when a thing of this kind is removed, or None when any kind may be owned."""
        if kind not in self.removed_with:
            self.removed_with[kind] = self._removed_with(kind)
        return self.removed_with[kind]

    def _removed_with(self, kind):
        if kind is None:
            return None
        if any(getattr(K, "components", ()) for k, K in self.compiler.kinds.items() if self._kinds_overlap(kind, k)):
            return None
        if any(key[0] == "things" for key in getattr(self.compiler, "keep_and_settled_changes", ())):
            return None
        return (kind,)

    def _type_overlaps_removed(self, type_, removed):
        held = self._held_kinds(type_)
        if not held:
            return False
        if removed is None:
            return True
        return any(self._kinds_overlap(rem, kind) for rem in removed for kind in held)

    def _fields_holding_removed(self, kind, removed):
        """The properties of a kind that can hold a thing of a removed kind."""
        if (kind, removed) not in self.fields_holding:
            K = self.compiler.kinds.get(kind)
            self.fields_holding[kind, removed] = [
                prop for prop, type_ in (K.fields.items() if K is not None else ())
                if self._type_overlaps_removed(type_, removed)
            ]
        return self.fields_holding[kind, removed]

    def _var_holds_removed(self, state, slot, removed):
        val = state.env.get(slot)
        if isinstance(val, tuple) and val[0] == "thing":
            kind = state.thing_kinds.get(val[1])
            return removed is None or any(self._kinds_overlap(rem, kind) for rem in removed)
        return self._type_overlaps_removed(self._slot_type(state, slot), removed)

    def _invalidate_removed_refs(self, state, exact_tid, rem_kind, line):
        """Match runtime removal: clear single-thing fields, invalidate collections, owned children and removed variables."""
        removed = self._removed_kinds(rem_kind)
        has_owned = removed is None
        for otid, ok in list(state.thing_kinds.items()):
            K = self.compiler.kinds.get(ok)
            if K is None:
                continue
            perm = getattr(K, "permanent_fields", ())
            for prop, ftype in K.fields.items():
                if prop in perm or not self._type_overlaps_removed(ftype, removed):
                    continue
                fkey = (otid, prop)
                direct = ftype.rstrip("?") in self.compiler.kinds
                if exact_tid is not None and direct and not has_owned:
                    if state.fields.get(fkey) != ("thing", exact_tid):
                        continue
                    if fkey not in state.old_fields and fkey not in state.written_fields:
                        state.old_fields[fkey] = state.fields[fkey]
                    state.written_fields.add(fkey)
                    state.fields[fkey] = ("lit", None)
                    if self.check_rules:
                        self._check_mutation_rules(state, otid, prop, line)
                    continue
                if fkey in state.fields and fkey not in state.old_fields and fkey not in state.written_fields:
                    state.old_fields[fkey] = state.fields[fkey]
                state.written_fields.add(fkey)
                reason = ("a removed thing may have cleared this property" if direct
                          else "removing a thing may change this collection")
                state.fields[fkey] = ("unknown", reason)
                if self.check_rules:
                    self._mark_rules_unknown_for_prop(ok, prop)
        for slot, val in list(state.env.items()):
            if exact_tid is not None and not has_owned:
                hit = (val == ("thing", exact_tid)
                       or isinstance(val, tuple) and val[0] == "coll"
                       and self._type_overlaps_removed(self._slot_type(state, slot), removed))
            else:
                hit = self._var_holds_removed(state, slot, removed)
            if not hit:
                continue
            if slot not in state.old_env and slot not in state.written_env:
                state.old_env[slot] = val
            state.written_env.add(slot)
            state.env[slot] = ("unknown", "a removed thing can't be used any more")

    def _steps_may_remove(self, steps, seen):
        for step in steps:
            step = _followable(step)
            if _is_obligation_opaque(step) or _is_verified_calc_opaque(step):
                continue
            if step is None or isinstance(step, (SRemove, SOpaque, SIndirectCall, SSnapshotRestore, SPatchApply, SUndoStep)):
                return True
            if isinstance(step, SCall):
                if self._proc_removes(step.proc, seen):
                    return True
            elif isinstance(step, SSuppose):
                continue
            elif any(self._steps_may_remove(part, seen) for part in _parts(step)):
                return True
        return False

    def _proc_removes(self, proc, seen=None):
        """Whether this verb, or a verb or reaction it can set off, may remove a thing."""
        seen = set() if seen is None else seen
        if id(proc) in seen:
            return False
        seen.add(id(proc))
        if proc.sym_body is None:
            return proc.library_changes is None
        if self._steps_may_remove(proc.sym_body, seen):
            return True
        if proc.effects is None:
            return False
        kinds = {key[1] for key in _keys(proc.effects.changes) if key[0] in ("field", "mark")}
        touches_global = any(key[0] in ("var", "things", "file", "library", "beliefs") for key in _keys(proc.effects.changes))
        nonlocal_ids = {id(e) for e in getattr(self.compiler, "nonlocal_reactions", ())}
        rx_by_line = {id(rline): sym_body for _, sym_body, rline in getattr(self.compiler, "reactions_sym", ())}
        fired = set()
        changed = True
        while changed:
            changed = False
            for reacting, extra in self._own_reactions():
                if id(extra) in fired:
                    continue
                triggers = (touches_global and id(extra) in nonlocal_ids) or any(
                    self._kinds_overlap(reacting, k) for k in kinds
                )
                if not triggers:
                    continue
                fired.add(id(extra))
                changed = True
                if any(k[0] == "things" for k in _keys(extra.changes)):
                    body = rx_by_line.get(id(getattr(extra, "line", None)))
                    if body is None or self._steps_may_remove(body, seen):
                        return True
                for key in _keys(extra.changes):
                    if key[0] in ("field", "mark"):
                        kinds.add(key[1])
                    elif key[0] in ("var", "things", "file", "library"):
                        touches_global = True
        return False

    def _fields_holding(self, kind):
        """The properties that can hold a thing of this kind or one it owns."""
        if kind in self.holders:
            return self.holders[kind]
        removed = self._removed_kinds(kind)
        self.holders[kind] = {prop for K in self.compiler.kinds.values() for prop, type_ in K.fields.items()
                if self._type_overlaps_removed(type_, removed)}
        return self.holders[kind]

    def _widened(self, reach, states, vars_mod, fields_mod, adjs_mod):
        """These changes, with all that steps reaching this far may change besides."""
        if reach < REMOVED:
            return vars_mod, fields_mod, adjs_mod
        if reach == REMOVED:
            if not states:
                return vars_mod, fields_mod, adjs_mod
            held_slots = {slot for slot in states[0].env if self._var_holds_removed(states[0], slot, None)}
            return set(vars_mod) | held_slots, fields_mod, adjs_mod
        if reach == ANYTHING:
            slots = set(states[0].env) if states else set()
        else:
            slots = {binding.slot for binding in self.compiler.globals.names.values() if not binding.fixed}
        return set(vars_mod) | slots, set(fields_mod) | {"*"}, set(adjs_mod) | {"*"}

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
            if old[0] == "tagged":
                return old[3]
            if old[0] == "coll" and old[1] in state.colls:
                return state.colls[old[1]].type_
        return None

    def _slot_label(self, state, slot):
        b = self.compiler.globals.names.get(slot)
        if b is not None:
            return nice_label(b.name)
        for s_slot, lbl, _ in state.recent_vars:
            if s_slot == slot:
                return lbl
        return nice_label(str(slot))

    def _havoc(self, state, vars_mod, fields_mod, adjs_mod, unknown_reason=None, beliefs_mod=False):
        nst = state.copy()
        nst.forgot = nst.forgot or bool(vars_mod or fields_mod or adjs_mod)
        if beliefs_mod:
            nst.perspective_beliefs.clear()
            nst.perspective_complete = False
        for slot in self.compiler.program_order(vars_mod):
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
            perm = getattr(K, "permanent_fields", ())
            for prop in list(K.fields):
                if prop in perm:
                    continue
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
                st = _followable(st)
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
                elif isinstance(st, SEQUENCES):
                    walk(st.steps)
                elif isinstance(st, SAtomic):
                    walk(st.body)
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
                    if st.inv_line is not None or st.decreases_exprs:
                        has_promise = True
                    if self._expr_has_pre_workout(st.cond) or self._expr_has_pre_workout(st.count_expr):
                        has_pre_call = True
                    walk(st.body)
                elif isinstance(st, SFind):
                    if (
                        any(self._expr_has_pre_workout(lo_s) or self._expr_has_pre_workout(hi_s)
                            for _, _, _, _, lo_s, hi_s, _ in st.vars)
                        or any(self._expr_has_pre_workout(c_s) for c_s in st.constraints)
                    ):
                        has_pre_call = True
                    walk(st.none_body)
                elif isinstance(st, SSuppose):
                    walk(st.body)
                elif isinstance(st, SConsider):
                    if self._expr_has_pre_workout(st.score_expr) or self._expr_has_pre_workout(st.provided_cond):
                        has_pre_call = True
                    for bs in st.branches:
                        walk(bs)
                    walk(st.none_body)

        walk(steps)
        return has_promise, has_return, has_pre_call, has_rule_mut, outer_ctrls

    def _read_from_wording(self, state, tid, prop):
        """Whether this is the typed value of a form field, which is read from its wording each time."""
        from ._form_validation import is_form_kind
        kind = state.thing_kinds.get(tid)
        kinds = self.compiler.kinds
        return (prop == "value" and kind in kinds and prop not in kinds[kind].fields and prop not in kinds[kind].props
                and is_form_kind(self.compiler, kind))

    def _field_key(self, state, tid, prop):
        """Where a property's value is kept, so a form field's value is forgotten when its wording changes."""
        if not self._read_from_wording(state, tid, prop):
            return (tid, prop)
        if (tid, "wording") in state.written_fields:
            raise _CantTell(f"the program wrote {self._thing_label(state, tid)}'s wording, and I can't tell how it reads as a value")
        wording = state.fields.get((tid, "wording"))
        if wording is None:
            wording = self._make_unknown_for_type(state, "text", f"{self._thing_label(state, tid)}'s wording", source="field")
            state.fields[(tid, "wording")] = wording
            state.old_fields.setdefault((tid, "wording"), wording)
        if wording[0] == "unknown":
            raise _CantTell(wording[1])
        return (tid, f"{prop} of {wording!r}")

    def _maybe_field_branches(self, expr, state, answer_val):
        owner = "\0maybe owner"
        out = []
        for st, target in self._eval_expr_branches(expr.target, state, answer_val):
            if target != ("lit", None) and target[0] not in ("thing", "tagged"):
                raise _CantTell(f'the owner of "{expr.prop}" could not be followed')
            if target[0] != "thing":
                missing = st.copy()
                if target[0] == "tagged":
                    missing.add_eq(target[2], ("lit", None))
                    st.add_neq(target[2], ("lit", None))
                if missing.can_hold():
                    out.append((missing, ("lit", None)))
            if target == ("lit", None) or not st.can_hold():
                continue
            st.env[owner] = target
            for found, value in self._eval_expr_branches(SField(SVar(owner, owner, ""), expr.prop, expr.type_), st, answer_val):
                found.env.pop(owner, None)
                out.append((found, value))
        return out

    def _row_branches(self, expr, state, answer_val):
        if len(expr.rows) > MOST_ROWS:
            raise _CantTell("a table with this many rows can't be followed yet")
        states = [(state.copy(), ())]
        for key in expr.keys:
            followed = []
            for st, values in states:
                try:
                    followed += [(after, (*values, value))
                                 for after, value in self._eval_expr_branches(key, st.copy(), answer_val)]
                except _CantTell as cant:
                    if cant.refusal:
                        raise
                    followed.append((st, (*values, ("unknown", "a key"))))
            states = followed
        out = []
        for st, values in states:
            for number, (keys, name, row) in enumerate(expr.rows):
                found = st.copy()
                for value, key in zip(values, keys):
                    self._make_equal(found, value, self._eval_one_val(key, found))
                if not found.can_hold():
                    continue
                tid = f"{expr.kind}:{number}"
                found.thing_kinds[tid] = expr.kind
                found.thing_labels[tid] = name
                for column, cell in zip(expr.columns, row):
                    found.fields[(tid, column)] = self._eval_one_val(cell, found)
                out.append((found, ("thing", tid)))
            if not expr.complete:
                missing = st.copy()
                if len(expr.keys) == 1:
                    for (key,), _, _ in expr.rows:
                        self._make_equal(missing, values[0], self._eval_one_val(key, missing), equal=False)
                if missing.can_hold():
                    out.append((missing, ("lit", None)))
        return out

    def _make_equal(self, state, value, wanted, equal=True):
        if value[0] == "rat" and wanted[0] == "rat":
            if equal:
                state.add_lin(value[1], "==", wanted[1].const)
        elif value[0] in ("lit", "sym") and wanted[0] == "lit":
            (state.add_eq if equal else state.add_neq)(value, wanted)

    def _read_as_branches(self, expr, state, answer_val):
        ref = self.compiler.refinements[expr.type_]
        try:
            values = self._eval_expr_branches(expr.inner, state.copy(), answer_val)
        except _CantTell as cant:
            if cant.refusal:
                raise
            values = [(state.copy(), None)]
        out = []
        for st, value in values:
            if isinstance(value, tuple) and value[0] == "lit" and isinstance(value[1], str) \
                    and ref.base_type in ("number", "money", "percent"):
                read = read_reply(value[1], ref.base_type)
                value = ("lit", None) if read is None else ("rat", LinTerm(read, {}))
            number = isinstance(value, tuple) and value[0] == "rat" and ref.base_type != "text"
            fits = None if not number or value[1].coeffs else ref.check(value[1].const)
            if fits is not True:
                out.append((st.copy(), ("lit", None)))
            if fits is not False and value != ("lit", None):
                if number:
                    self._apply_refinement_to_val(st, ref, value, "the value")
                else:
                    value = self._make_unknown_for_type(st, expr.type_, "the value read", source="var")
                if st.can_hold():
                    out.append((st, value))
        return out

    def _or_else_left(self, left, state, answer_val):
        """The values of what stands before "or else", with nothing as a case of its own when its type needs that."""
        try:
            return self._eval_expr_branches(left, state.copy(), answer_val)
        except _CantTell:
            if not isinstance(left, (SField, SVar)):
                raise
        missing = [(st, ("lit", None)) for st in self._split_cond(SIsNone(left), True, state.copy(), answer_val)]
        present = [pair for st in self._split_cond(SIsNone(left), False, state.copy(), answer_val)
                   for pair in self._eval_expr_branches(left, st, answer_val)]
        return missing + present

    def _expr_has_pre_workout(self, expr):
        if expr is None:
            return False
        if isinstance(expr, SWorkout):
            return expr.workout.pre_line is not None or any(self._expr_has_pre_workout(a) for a in expr.args)
        if isinstance(expr, SKnowledgeValue):
            return self._expr_has_pre_workout(expr.value)
        if isinstance(expr, SKnowledgeCheck):
            return self._expr_has_pre_workout(expr.value) or self._expr_has_pre_workout(expr.expected)
        if isinstance(expr, SUnknown):
            return any(self._expr_has_pre_workout(s) for s in expr.nested)
        if isinstance(expr, SIntervalRange):
            return self._expr_has_pre_workout(expr.low) or self._expr_has_pre_workout(expr.high)
        if isinstance(expr, SIntervalCondition):
            return self._expr_has_pre_workout(expr.value) or self._expr_has_pre_workout(expr.threshold)
        if isinstance(expr, (SBin, SCmp, STextTest, SMinMax, SOrElse)):
            return self._expr_has_pre_workout(expr.left) or self._expr_has_pre_workout(expr.right)
        if isinstance(expr, (SNeg, SAbs, SRealCall, SRealRound, SReadAs, SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SStrLen, SStrTrim, SRound, SMustSucceed)):
            sub = getattr(expr, "inner", getattr(expr, "target", getattr(expr, "expr", None)))
            return self._expr_has_pre_workout(sub)
        if isinstance(expr, SField):
            return self._expr_has_pre_workout(expr.target)
        if isinstance(expr, SWhether):
            return self._expr_has_pre_workout(expr.cond)
        if isinstance(expr, SBetween):
            return any(self._expr_has_pre_workout(x) for x in (expr.val, expr.lo, expr.hi))
        if isinstance(expr, SBool):
            return any(self._expr_has_pre_workout(p) for p in expr.parts)
        if isinstance(expr, SCond):
            return any(self._expr_has_pre_workout(x) for x in (expr.cond, expr.then_expr, expr.else_expr))
        if isinstance(expr, STagged):
            return any(self._expr_has_pre_workout(f) for _, f, _ in expr.fields)
        if isinstance(expr, (SListLit, SSetLit)):
            return any(self._expr_has_pre_workout(it) for it in expr.items)
        if isinstance(expr, POSITION_NODES):
            return any(self._expr_has_pre_workout(part) for part in expr.parts())
        if isinstance(expr, SInColl):
            return self._expr_has_pre_workout(expr.needle) or self._expr_has_pre_workout(expr.container)
        if isinstance(expr, SMapGet):
            return self._expr_has_pre_workout(expr.mapping) or self._expr_has_pre_workout(expr.key)
        if isinstance(expr, SCollUpdate):
            return any(self._expr_has_pre_workout(x) for x in (expr.target, expr.arg1, expr.arg2))
        if isinstance(expr, (SFilter, SSemanticFilter, SEachValue, SOrdered)):
            return self._expr_has_pre_workout(expr.source)
        if isinstance(expr, SStrSlice):
            return any(self._expr_has_pre_workout(x) for x in (expr.expr, expr.start, expr.end))
        if isinstance(expr, SStrFirstLast):
            return self._expr_has_pre_workout(expr.count) or self._expr_has_pre_workout(expr.expr)
        if isinstance(expr, SRowOf):
            return any(self._expr_has_pre_workout(key) for key in expr.keys)
        if isinstance(expr, SStrConcat):
            return any(self._expr_has_pre_workout(p) for p, _ in expr.parts)
        return False

    def _mark_unique_unknown_for_loop(self, line, steps, fields_mod, has_opaque):
        rules = getattr(self.compiler, "unique_rules", ())
        if not rules:
            return
        created_kinds = set()
        has_call = False

        def walk(seq):
            nonlocal has_call
            for st in seq:
                st = _followable(st)
                if isinstance(st, SCreate):
                    created_kinds.add(st.kind)
                elif isinstance(st, SCall):
                    has_call = True
                elif isinstance(st, SEQUENCES):
                    walk(st.steps)
                elif isinstance(st, SAtomic):
                    walk(st.body)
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
                elif isinstance(st, SFind):
                    walk(st.none_body)
                elif isinstance(st, SSuppose):
                    walk(st.body)
                elif isinstance(st, SConsider):
                    for bs in st.branches:
                        walk(bs)
                    walk(st.none_body)

        walk(steps)
        for rule in rules:
            affected = (
                has_opaque
                or has_call
                or "*" in fields_mod
                or rule.prop in fields_mod
                or any(self._is_subkind(ck, rule.kind) for ck in created_kinds)
            )
            if not affected:
                continue
            self.rule_checked[rule.text] = False
            if getattr(rule, "provably", False):
                self.results.append(ProofResult(
                    "unknown", line,
                    f'I can\'t prove "{rule.text}" across this loop without checking every round.',
                    hint='Add an "Each time round" promise or guard every creation and change inside the loop.',
                    rule_text=rule.text, teach="promise_rule", is_top_level=self.in_top_level,
                ))

    def _check_count(self, count, states, line, least, what, fail_bucket):
        """Record a failure when `count` might be less than `least` or not a whole number."""
        for st in states:
            try:
                value = self._eval_one_val(count, st)
            except _CantTell:
                if fail_bucket is not None:
                    fail_bucket.append(st.copy())
                self._record_failure("unknown", st, line, f"{what} count could not be checked", kind="bad count")
                continue
            low, term = st.copy(), self._to_lin(value)
            if term is not None:
                low.add_lin(term, "<", Fraction(least))
            too_low = term is None or low.can_hold()
            if too_low or not self._is_guaranteed_whole(st, value):
                failing = low if too_low else st
                if fail_bucket is not None:
                    fail_bucket.append(failing.copy())
                self._record_failure("fails", low if too_low else None, line, kind="bad count",
                                     reason=f"the {what} count may {f'be less than {least}' if too_low else 'not be a whole number'}")

    def _check_unpromised_loop(self, step, states, return_bucket, loop_stack, fail_bucket):
        """Check the body of a loop that has no "Each time round", from any state a round could start in."""
        results, failures, broken = self.results, self.fail_record, dict(self.rule_broken)
        self.results, self.fail_record = [], None if failures is None else []
        returned = None if return_bucket is None else []
        failed = None if fail_bucket is None else []
        contexts = tuple({**ctx, "skips": [], "stops": []} for ctx in loop_stack)
        try:
            self._exec_checked_loop(step, [st.copy() for st in states], returned, contexts, failed)
            found, new_failures = self.results, self.fail_record
        except _CantTell:
            return False
        finally:
            self.results, self.fail_record, self.rule_broken = results, failures, broken
        missing = _without_promise(step.line)
        unsettled = {result.rule_text for result in found if result.status == "fails"} - {None}
        self.rule_checked.update(dict.fromkeys(unsettled, False))
        unsettled -= self._provable_rules()
        found = [result for result in found if result.rule_text not in unsettled]
        results.extend(result if result.status != "fails" else replace(
            result, status="unknown", counterexample=None, teach="promise_unknown",
            message=f"I can't tell whether this holds on every round: {missing}.",
            hint='Start the loop with "Each time round, <condition>." to state what stays true on every round.',
        ) for result in found)
        if new_failures:
            failures.extend(("unknown", None, line, missing, cond) for _, _, line, _, cond in new_failures)
        if returned:
            return_bucket.extend(returned)
        if failed:
            fail_bucket.extend(failed)
        return True

    def _provable_rules(self):
        return {rule.text for kind in self.compiler.kinds.values() for rule in (*kind.rules, *kind.history_rules)
                if getattr(rule, "provably", False)}

    def _exec_loop(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        if step.count_expr is not None:
            for st in states:
                self._check_nested_workouts(step.count_expr, st)
            if step.kind == "repeat":
                self._check_count(step.count_expr, states, step.line, 0, "repeat", fail_bucket)
        if step.source is not None and self.fail_record is not None:
            for st in states:
                self._check_nested_workouts(step.source, st)
                self._check_expr_failures(step.source, st, step.line)
        vars_mod, fields_mod, adjs_mod, has_opaque, beliefs_mod = self._modified_in(step.body)
        dec_list = getattr(step, "decreases_exprs", ())
        if step.inv_line is None and step.invariant is None and not dec_list:
            proved = self._prove_loop_from_item_facts(step, states, return_bucket, loop_stack, fail_bucket)
            if proved is not None:
                return proved
            group_claims_checked = self._check_group_loop_promises(step, states)
            if step.cond is not None:
                for st in states:
                    self._check_nested_workouts(step.cond, st)
            reason = (f'it is changed by the loop on line {step.line.number}, which has no "Each time round" promise'
                      if not getattr(step.line, "written", None) else _without_promise(step.line))
            outer_ids = [ctx["id"] for ctx in loop_stack]
            has_promise, has_return, has_pre_call, has_rule_mut, outer_ctrls = self._scan_unproved_loop(step.body, outer_ids)
            unsettled = ((has_promise and not group_claims_checked) or has_pre_call or outer_ctrls
                         or (has_return and return_bucket is not None and self.exits_are_checked))
            checked = (unsettled or self.check_rules and has_rule_mut or self.fail_record is not None and states
                       ) and self._check_unpromised_loop(step, states, return_bucket, loop_stack, fail_bucket)
            if self.check_rules and not checked:
                if has_rule_mut:
                    if has_opaque >= WORLD:
                        self._mark_rules_unknown_for_prop(None, "*")
                    else:
                        self._mark_rules_unknown_after(step.body)
                        for prop in fields_mod:
                            self._mark_rules_unknown_for_prop(None, prop)
                self._mark_unique_unknown_for_loop(step.line, step.body, fields_mod, has_opaque)
            if self.fail_record is not None and states and (step.kind == "while" or not checked):
                self._record_failure(
                    "unknown", states[0], step.line,
                    'a loop without an "Each time round" promise was not checked for failures',
                )
            group_count_values = [self._group_size_conservation_value(step, state) for state in states]
            if unsettled and not checked:
                self.results.append(ProofResult(
                    "unknown", step.line,
                    'I can\'t tell what holds inside or after this loop without an "Each time round" promise.',
                    hint='Start this loop with "Each time round, <condition>." to state what stays true on every round.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                ))
            vars_mod, fields_mod, adjs_mod = self._widened(has_opaque, states, vars_mod, fields_mod, adjs_mod)
            out = [self._havoc(st, vars_mod, fields_mod, adjs_mod, unknown_reason=reason,
                                      beliefs_mod=beliefs_mod) for st in states]
            for st, group_count in zip(out, group_count_values):
                if group_count is not None:
                    target, value = group_count
                    st.env[target] = value
            for st in out:
                st.absent_unique = []
                if has_opaque:
                    st.open_world = True
            for ctrl_kind, ctrl_id in outer_ctrls:
                for ctx in reversed(loop_stack):
                    if ctx["id"] == ctrl_id:
                        if ctrl_kind == "skip":
                            ctx["skips"].extend(st.copy() for st in out)
                        elif ctrl_kind == "stop":
                            ctx["stops"].extend(st.copy() for st in out)
                        break
            if has_return and return_bucket is not None and not checked:
                for st in out:
                    return_bucket.append((st, ("unknown", reason)))
            return out
        return self._exec_checked_loop(step, states, return_bucket, loop_stack, fail_bucket)

    def _exec_checked_loop(self, step, states, return_bucket, loop_stack, fail_bucket=None):
        vars_mod, fields_mod, adjs_mod, has_opaque, beliefs_mod = self._modified_in(step.body)
        dec_list = getattr(step, "decreases_exprs", ())
        clauses = step.inv_clauses if step.inv_clauses else (((step.invariant, step.inv_line),) if step.inv_line is not None else ())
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
            if self.check_rules:
                self._mark_unique_unknown_for_loop(step.line, step.body, fields_mod, has_opaque)
            if self.fail_record is not None and states:
                self._record_failure(
                    "unknown", states[0], step.line,
                    'a loop whose "Each time round" promise could not be followed was not checked for failures',
                )
            vars_mod, fields_mod, adjs_mod = self._widened(has_opaque, states, vars_mod, fields_mod, adjs_mod)
            bad_out = [self._havoc(st, vars_mod, fields_mod, adjs_mod,
                                       unknown_reason="an \"Each time round\" promise could not be followed",
                                       beliefs_mod=beliefs_mod) for st in states]
            for st in bad_out:
                st.absent_unique = []
                if has_opaque:
                    st.open_world = True
            return bad_out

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

        vars_mod, fields_mod, adjs_mod = self._widened(has_opaque, states, vars_mod, fields_mod, adjs_mod)

        inductive = []
        still_chosen = self._still_chosen(step)
        for st in states:
            st = st.copy()
            loop_items = self._loop_items(step, st)
            hav = self._havoc(st, vars_mod, fields_mod, adjs_mod, beliefs_mod=beliefs_mod)
            hav.absent_unique = []
            if has_opaque:
                hav.open_world = True
            inv_states = self._split_cond(step.invariant, True, hav) if step.invariant is not None else [hav]
            for inv_st in inv_states:
                if step.kind == "while" and step.cond is not None:
                    inductive.extend(self._split_cond(step.cond, True, inv_st))
                else:
                    inductive.extend(self._bind_loop_item(step, loop_items, inv_st, still_chosen))

        dec_meta = []
        for d_idx, (d_expr, d_line) in enumerate(dec_list):
            if d_expr is None or isinstance(d_expr, SUnknown):
                reason = d_expr.reason if isinstance(d_expr, SUnknown) else "I can't follow this value yet"
                self.results.append(ProofResult(
                    "unknown", d_line,
                    f"I can't tell whether this gets smaller each round: {reason}.",
                    hint='Write "Each time round, <value> gets smaller." using arithmetic I can follow.',
                    teach="promise_unknown",
                    is_top_level=self.in_top_level,
                ))
                dec_meta.append((d_idx, d_expr, d_line, False))
                continue
            nonneg_cond = SCmp(">=", d_expr, SConst(Fraction(0), "number"))
            nn_res = self._check_cond_holds(
                nonneg_cond, inductive, d_line,
                lambda st, m, ce, ans, ec, ev, cs=nonneg_cond: self._describe_failure(
                    st, m, cs, "This measure can be negative while the loop runs."
                ),
                teach="promise_broken",
            )
            if nn_res.status != "holds":
                self.results.append(nn_res)
                dec_meta.append((d_idx, d_expr, d_line, False))
                continue
            snap_ok = True
            snap_inductive = []
            slot_key = ("__dec__", id(d_line), d_idx)
            for ist in inductive:
                try:
                    for nst, val in self._eval_expr_branches(d_expr, ist.copy()):
                        nst.env[slot_key] = val
                        snap_inductive.append(nst)
                except _CantTell as cant:
                    self.results.append(ProofResult(
                        "unknown", d_line,
                        f"I can't tell whether this gets smaller each round: {cant.reason}.",
                        teach="promise_unknown",
                        is_top_level=self.in_top_level,
                    ))
                    snap_ok = False
                    break
            if snap_ok:
                inductive = snap_inductive
                dec_meta.append((d_idx, d_expr, d_line, True))
            else:
                dec_meta.append((d_idx, d_expr, d_line, False))

        ctx = {"id": step.loop_id, "skips": [], "stops": []}
        body_end = self._exec_steps(step.body, inductive, return_bucket, loop_stack + (ctx,), fail_bucket)
        check_end = body_end + ctx["skips"]
        for c_sym, c_line in clauses:
            pres_res = self._check_cond_holds(
                c_sym, check_end, c_line,
                lambda st, m, ce, ans, ec, ev, cs=c_sym: (
                    "This doesn't hold at the end of a round. What \""
                    f'{st.called}" leaves behind is known here only from its "By the end, ..." promises.'
                    if st.called else self._describe_failure(st, m, cs, "This doesn't hold at the end of a round.")),
                teach="promise_broken",
            )
            if entry_ok[id(c_line)]:
                self.results.append(pres_res)

        if dec_meta:
            continuing = []
            if step.kind == "while" and step.cond is not None:
                for cst in check_end:
                    try:
                        continuing.extend(self._split_cond(step.cond, True, cst.copy()))
                    except _CantTell:
                        continuing.append(cst)
            else:
                continuing = check_end
            for d_idx, d_expr, d_line, active in dec_meta:
                if not active:
                    continue
                slot_key = ("__dec__", id(d_line), d_idx)
                dec_cond = SCmp(
                    "<=", d_expr,
                    SBin("-", SVar(slot_key, "previous value", "number"), SConst(Fraction(1), "number"), "number"),
                )
                dec_res = self._check_cond_holds(
                    dec_cond, continuing, d_line,
                    lambda st, m, ce, ans, ec, ev, cs=dec_cond: self._describe_failure(
                        st, m, cs, "This doesn't get smaller by at least 1 on every round."
                    ),
                    teach="promise_broken",
                )
                self.results.append(dec_res)
            for st_list in (ctx["stops"],):
                for s in st_list:
                    for d_idx, _, d_line, _ in dec_meta:
                        s.env.pop(("__dec__", id(d_line), d_idx), None)

        after = []
        for st in states:
            hav = self._havoc(st, vars_mod, fields_mod, adjs_mod, beliefs_mod=beliefs_mod)
            hav.absent_unique = []
            if has_opaque:
                hav.open_world = True
            inv_states = self._split_cond(step.invariant, True, hav) if step.invariant is not None else [hav]
            for inv_st in inv_states:
                if step.kind == "while" and step.cond is not None:
                    after.extend(self._split_cond(step.cond, False, inv_st))
                else:
                    after.append(inv_st)
        after.extend(ctx["stops"])
        return self._dedup_states(after)

    def _either_branch(self, step, states, reason, return_bucket, loop_stack, fail_bucket):
        """Any branch may be taken: each is followed, and what they may change is unknown afterwards."""
        bodies = _parts(step)
        if any(_leaves(body, stop_counts=False) or self._contains_obligation(body) for body in bodies):
            raise _CantTell(reason, step.line)
        if self.fail_record is not None and states:
            self._record_failure("unknown", states[0], step.line, reason)
        if fail_bucket is not None:
            fail_bucket.extend(st.copy() for st in states)
        stopped = None if return_bucket is None else []
        read = {node.prop for cond, _ in step.branches for node in _sym_nodes(cond) if isinstance(node, SField)}
        after, left = [], [self._with_choices(st, read) for st in states]
        for cond, body in (*step.branches, (None, step.else_steps)):
            taken = [st.copy() for st in left] if cond is None else self._as_far_as_known(cond, True, left)
            after += self._exec_steps(body, taken, stopped, loop_stack, fail_bucket)
            left = left if cond is None else self._as_far_as_known(cond, False, left)
        *changed, reach, beliefs = self._modified_in([step])
        changed = self._widened(reach, states, *changed)

        def blurred(state):
            return self._havoc(state, *changed, unknown_reason=reason, beliefs_mod=beliefs)

        if stopped:
            return_bucket.extend((blurred(st), value) for st, value in stopped)
        return self._dedup_states([blurred(st) for st in after])

    def _with_choices(self, state, props):
        """The state with each lost choice in these properties as some choice of its set, so that a condition can narrow it."""
        state = state.copy()
        for (tid, prop), value in list(state.fields.items()):
            kind = self.compiler.kinds.get(state.thing_kinds.get(tid))
            type_ = kind.fields.get(prop, "") if kind and prop in props else ""
            if isinstance(value, tuple) and value[0] == "unknown" and type_.rstrip("?") in self.compiler.choice_sets:
                try:
                    state.fields[(tid, prop)] = self._make_unknown_for_type(state, type_, f"{prop} of {tid}", source="field")
                except _CantTell:
                    break
        return state

    def _as_far_as_known(self, cond, truth, states):
        """The states where the condition comes out so, by its first parts up to one that can't be followed."""
        parts = cond.parts if truth and isinstance(cond, SBool) and cond.op == "and" else (cond,)
        for part in parts:
            try:
                states = [after for st in states for after in self._split_cond(part, truth, st.copy())]
            except _CantTell:
                break
        return [st.copy() for st in states]

    def _contains_obligation(self, steps):
        for st in steps:
            st = _followable(st)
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
            if isinstance(st, SOpaque) and self._contains_obligation(st.exprs):
                return True
            if isinstance(st, SCreate) and any(self._expr_has_pre_workout(e) for _, e in st.fields):
                return True
            if isinstance(st, SRemove) and self._expr_has_pre_workout(st.target):
                return True
            if isinstance(st, SEQUENCES) and self._contains_obligation(st.steps):
                return True
            if isinstance(st, SAtomic) and self._contains_obligation(st.body):
                return True
            if isinstance(st, SIf):
                if any(self._expr_has_pre_workout(c) or self._contains_obligation(b) for c, b in st.branches) or self._contains_obligation(st.else_steps):
                    return True
            if isinstance(st, STry):
                if self._contains_obligation(st.body) or any(self._contains_obligation(h) for _, h in st.handlers) or self._contains_obligation(st.always_steps):
                    return True
            if isinstance(st, SLoop) and (st.inv_line is not None or bool(getattr(st, "decreases_exprs", ()))
                                          or self._expr_has_pre_workout(st.cond)
                                          or self._expr_has_pre_workout(st.count_expr) or self._contains_obligation(st.body)):
                return True
            if isinstance(st, SFind) and (
                any(self._expr_has_pre_workout(lo_s) or self._expr_has_pre_workout(hi_s)
                    for _, _, _, _, lo_s, hi_s, _ in st.vars)
                or any(self._expr_has_pre_workout(c_s) for c_s in st.constraints)
                or self._contains_obligation(st.none_body)
            ):
                return True
            if isinstance(st, SSuppose) and self._contains_obligation(st.body):
                return True
            if isinstance(st, SConsider) and (
                self._expr_has_pre_workout(st.score_expr)
                or self._expr_has_pre_workout(st.provided_cond)
                or any(self._contains_obligation(bs) for bs in st.branches)
                or self._contains_obligation(st.none_body)
            ):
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

    def _forget_expiring_knowledge(self, state):
        def forget(value):
            if (isinstance(value, tuple) and len(value) == 4 and value[0] == "knowledge"
                    and value[1] == "known" and value[3] is not None and value[3] > 0):
                return ("unknown", "elapsed time may have changed the status of this knowledge")
            return value

        state.env = {slot: forget(value) for slot, value in state.env.items()}
        state.fields = {key: forget(value) for key, value in state.fields.items()}

    def _argument_branches(self, arg, param, state):
        """The values an argument may have. An unfollowed value still holds some value of the role's type."""
        try:
            return self._eval_expr_branches(arg, state)
        except _CantTell as cant:
            if cant.refusal or not isinstance(arg, (SVar, SUnknown)):
                raise
            self._check_nested_workouts(arg, state)
            label = nice_label(arg.name if isinstance(arg, SVar) else param.name)
            return [(state, self._make_unknown_for_type(state, param.type, label, source="var"))]

    def _rewritable_call_targets(self, proc, arg_map=None, seen=None):
        if seen is None:
            seen = set()
        pid = id(proc)
        if pid in seen:
            return []
        seen.add(pid)
        body = getattr(proc, "sym_body", None) or ()
        targets = []
        plain_types = ("number", "text", "yes or no", "nothing", "date", "time", "money", "percent")
        for callee, args in _iter_called_procs(body):
            inner_map = {}
            for param, arg in zip(getattr(callee, "params", ()), args):
                if isinstance(arg, SConst) and arg.type_ not in plain_types and isinstance(arg.value, str):
                    inner_map[param.name] = ("thing", arg.value)
                elif isinstance(arg, SVar) and arg_map and arg.slot in arg_map:
                    inner_map[param.name] = arg_map[arg.slot]
            if getattr(callee, "may_be_rewritten", False):
                co = getattr(callee, "changes_only", None)
                if co is None:
                    return None
                for target in co:
                    if target[0] in ("field", "mark") and len(target) > 3 and isinstance(target[3], tuple) and target[3][0] == "role":
                        mapped = inner_map.get(target[3][1])
                        if mapped is not None and isinstance(mapped, tuple) and mapped[0] == "thing":
                            targets.append((target[0], target[1], target[2], mapped))
                        else:
                            targets.append((target[0], target[1], target[2], None))
                    else:
                        targets.append(target)
            else:
                sub = self._rewritable_call_targets(callee, inner_map, seen)
                if sub is None:
                    return None
                targets.extend(sub)
        return targets

    def _havoc_change_targets(self, nst, targets, arg_map, touched_kinds, fallback_all_on_unknown_role=False):
        touched_global = False
        beliefs_mod = False
        for target in targets:
            kind_tag = target[0]
            if kind_tag == "direct":
                continue
            if kind_tag == "var":
                slot = target[1].slot
                if slot in nst.env and slot not in nst.old_env and slot not in nst.written_env:
                    nst.old_env[slot] = nst.env[slot]
                nst.written_env.add(slot)
                touched_global = True
                try:
                    nst.env[slot] = self._make_unknown_for_type(nst, target[1].type, nice_label(target[1].name), source="var")
                except _CantTell as cant:
                    nst.env[slot] = ("unknown", cant.reason)
            elif kind_tag == "field":
                _, kind, prop, owner = target
                touched_kinds.setdefault(kind)
                tids = []
                if owner is None:
                    tids = [tid for tid, k in nst.thing_kinds.items()
                            if self._is_subkind(k, kind) or (tid not in nst.exact_things and self._is_subkind(kind, k))]
                elif isinstance(owner, tuple) and owner[0] == "role":
                    av = arg_map.get(owner[1])
                    if isinstance(av, tuple) and av[0] == "thing":
                        tids = [av[1]]
                    elif fallback_all_on_unknown_role:
                        tids = [tid for tid, k in nst.thing_kinds.items()
                                if self._is_subkind(k, kind) or (tid not in nst.exact_things and self._is_subkind(kind, k))]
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
            elif kind_tag == "mark":
                _, kind, adj_key, owner = target
                adj_name = self._resolve_adj_name(kind, adj_key)
                touched_kinds.setdefault(kind)
                tids = []
                if owner is None:
                    tids = [tid for tid, k in nst.thing_kinds.items()
                            if self._is_subkind(k, kind) or (tid not in nst.exact_things and self._is_subkind(kind, k))]
                elif isinstance(owner, tuple) and owner[0] == "role":
                    av = arg_map.get(owner[1])
                    if isinstance(av, tuple) and av[0] == "thing":
                        tids = [av[1]]
                    elif fallback_all_on_unknown_role:
                        tids = [tid for tid, k in nst.thing_kinds.items()
                                if self._is_subkind(k, kind) or (tid not in nst.exact_things and self._is_subkind(kind, k))]
                elif isinstance(owner, tuple) and owner[0] == "thing":
                    tids = [owner[1]]
                for tid in tids:
                    nst.adjs[(tid, adj_name)] = ("unknown", "a rewritable verb may have changed it")
            elif kind_tag == "beliefs":
                beliefs_mod = True
            elif kind_tag == "things":
                nst.open_world = True
                beliefs_mod = True
                touched_global = True
            elif kind_tag == "file":
                touched_global = True
        return touched_global, beliefs_mod

    def _exec_call(self, step, states, fail_bucket=None):
        proc = step.proc
        out = []
        for st in states:
            arg_combos = [(st, ())]
            for a, param in zip(step.args, proc.params):
                nxt = []
                for cst, acc in arg_combos:
                    for nst, val in self._argument_branches(a, param, cst):
                        nxt.append((nst, acc + (val,)))
                arg_combos = nxt
            for cst, arg_vals in arg_combos:
                self._check_recursive_call(proc, arg_vals, cst, step.line)
                if self.fail_record is not None and getattr(proc, "never_fails_line", None) is None:
                    self._record_failure(
                        "fails", cst, step.line,
                        f'"{proc.verb}" does not promise that it never fails',
                    )
                arg_map = {param.name: aval for param, aval in zip(proc.params, arg_vals)}
                if proc.pre_line is not None:
                    self._check_call_precondition(proc.verb, proc.params, arg_vals, proc.pre_sym, proc.pre_line,
                                                  cst, step.line, pre_clauses=getattr(proc, "pre_clauses", ()),
                                                  args=step.args)
                if proc.post_line is not None and proc.post_sym is not None:
                    self._materialize_for_post(cst, proc.post_sym, arg_map)
                if getattr(proc, "fail_line", None) is not None and getattr(proc, "fail_sym", None) is not None:
                    self._materialize_for_post(cst, proc.fail_sym, arg_map)
                nst = cst.copy()
                touched_kinds = {}
                touched_global = False
                beliefs_mod = bool(getattr(proc, "perspective_claim_line", None))
                if proc.effects is not None:
                    beliefs_mod = beliefs_mod or any(
                        key[0] in ("beliefs", "things", "library", "contract")
                        for key in _keys(proc.effects.changes)
                    )
                is_rewritable = bool(getattr(proc, "may_be_rewritten", False))
                rw_targets = () if is_rewritable else self._rewritable_call_targets(proc, arg_map)
                if (is_rewritable and proc.changes_only is None) or rw_targets is None:
                    touched_global = True
                    beliefs_mod = True
                    nst = self._havoc(
                        nst, set(nst.env), {"*"}, {"*"},
                        unknown_reason=f'"{proc.verb}" may be rewritten without a fixed change limit',
                        beliefs_mod=True,
                    )
                    nst.open_world = True
                elif proc.changes_only is not None:
                    co_global, co_beliefs = self._havoc_change_targets(
                        nst, proc.changes_only, arg_map, touched_kinds,
                        fallback_all_on_unknown_role=is_rewritable,
                    )
                    touched_global = touched_global or co_global
                    beliefs_mod = beliefs_mod or co_beliefs
                    if rw_targets:
                        rw_global, rw_beliefs = self._havoc_change_targets(
                            nst, rw_targets, arg_map, touched_kinds,
                            fallback_all_on_unknown_role=True,
                        )
                        touched_global = touched_global or rw_global
                        beliefs_mod = beliefs_mod or rw_beliefs
                elif proc.effects is not None:
                    reach = self.reaction_reach.of_verb(proc)
                    touched_kinds.update(reach.kinds)
                    touched_global = touched_global or reach.is_global
                    beliefs_mod = beliefs_mod or reach.beliefs
                    vars_mod, fields_mod, adjs_mod = reach.slots, reach.fields, reach.marks
                    if reach.library:
                        vars_mod = vars_mod | set(nst.env)
                        fields_mod = fields_mod | {"*"}
                        adjs_mod = adjs_mod | {"*"}
                    if vars_mod or fields_mod or adjs_mod:
                        nst.called = proc.verb
                    nst = self._havoc(nst, vars_mod, fields_mod, adjs_mod,
                                      unknown_reason=f'"{proc.verb}" uses a library or unconstrained contract' if reach.library else None,
                                      beliefs_mod=beliefs_mod)
                    if reach.things:
                        nst.open_world = True
                        if reach.removed is not None:
                            reach.removed.forget_in(nst)
                    if rw_targets:
                        rw_global, rw_beliefs = self._havoc_change_targets(
                            nst, rw_targets, arg_map, touched_kinds,
                            fallback_all_on_unknown_role=True,
                        )
                        touched_global = touched_global or rw_global
                        beliefs_mod = beliefs_mod or rw_beliefs
                elif rw_targets:
                    rw_global, rw_beliefs = self._havoc_change_targets(
                        nst, rw_targets, arg_map, touched_kinds,
                        fallback_all_on_unknown_role=True,
                    )
                    touched_global = touched_global or rw_global
                    beliefs_mod = beliefs_mod or rw_beliefs
                if beliefs_mod:
                    nst.perspective_beliefs.clear()
                    nst.perspective_complete = False
                if getattr(proc, "direct_waits", None) is not None or getattr(proc, "actual_waits", None):
                    self._forget_expiring_knowledge(nst)
                if (is_rewritable and proc.changes_only is None) or rw_targets is None:
                    nst.absent_unique = []
                elif proc.changes_only is not None or rw_targets:
                    combined_targets = list(proc.changes_only or ()) + list(rw_targets or ())
                    co_fields = {(t[1], t[2]) for t in combined_targets if t[0] == "field"}
                    co_things = [t[1] for t in combined_targets if t[0] == "things"]
                    nst.absent_unique = [
                        (ak, ap, av) for ak, ap, av in nst.absent_unique
                        if not any(fp == ap and (self._is_subkind(fk, ak) or self._is_subkind(ak, fk)) for fk, fp in co_fields)
                        and not any(self._is_subkind(tk, ak) or self._is_subkind(ak, tk) for tk in co_things)
                    ]
                elif proc.effects is not None:
                    reach = self.reaction_reach.of_verb(proc)
                    nst.absent_unique = [] if reach.library else [
                        (ak, ap, av) for ak, ap, av in nst.absent_unique
                        if not any(self._is_subkind(tk, ak) or self._is_subkind(ak, tk) for tk in reach.things)
                        and not any((fp == "*" or fp == ap) and (self._is_subkind(fk, ak) or self._is_subkind(ak, fk))
                                    for fk, fp in reach.kind_fields)
                    ]
                else:
                    nst.absent_unique = []
                if touched_kinds or touched_global:
                    for tk in touched_kinds:
                        self._after_mutation_reactions(nst, kind_key=tk, is_global=touched_global)
                    if not touched_kinds and touched_global:
                        self._after_mutation_reactions(nst, is_global=True)
                elif self.in_top_level and self.has_settled_or_keeps and proc.changes_only is None:
                    self._after_mutation_reactions(nst, is_global=False)
                if fail_bucket is not None and getattr(proc, "never_fails_line", None) is None:
                    fst = nst.copy()
                    if getattr(proc, "fail_line", None) is not None and getattr(proc, "fail_sym", None) is not None and not isinstance(proc.fail_sym, SUnknown):
                        for fbranch in self._apply_post_clauses(proc.fail_sym, getattr(proc, "fail_clauses", ()), cst, fst, proc.params, arg_vals, None):
                            fail_bucket.append(fbranch)
                    else:
                        fail_bucket.append(fst)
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
                    post_states = self._apply_post_clauses(
                        proc.post_sym, getattr(proc, "post_clauses", ()), cst, nst, proc.params, arg_vals, ret_val,
                    )
                    for ps in post_states:
                        out.extend(self._bind_call_result(ps, step, ret_val))
                else:
                    out.extend(self._bind_call_result(nst, step, ret_val))
        return self._dedup_states(out)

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
            call_name = step.proc.verb if hasattr(step, "proc") else step.label
            expr_text = f'the result of "{call_name}"'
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
                    before = tst.fields.get(fkey)
                    tst.written_fields.add(fkey)
                    tst.fields[fkey] = ret_val
                    self._invalidate_unaliased_field(tst, tid, kind_key, fname)
                    self._evict_thing_judges(tst, tid)
                    if self.check_rules:
                        if isinstance(ret_val, tuple) and ret_val[0] == "unknown":
                            self._mark_rules_unknown_for_prop(kind_key, fname)
                        else:
                            self._check_mutation_rules(tst, tid, fname, step.line, expr_text)
                            self._check_history_rules(tst, tid, fname, before, step.line, expr_text)
                    self._after_mutation_reactions(tst, kind_key=kind_key)
                res.append(tst)
            return res
        if rt_kind in ("entry", "item"):
            root = step.ret_target[1]
            call_name = step.proc.verb if hasattr(step, "proc") else step.label
            reason = f'updating a collection with the result of "{call_name}"'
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

    def _mark_rules_unknown_after(self, steps):
        """The rest of these sentences isn't followed, so no rule that they could break is settled."""
        for kind, prop in self._changes_in(steps):
            self._mark_rules_unknown_for_prop(kind, prop)

    def _changes_in(self, steps):
        """The (kind, property) pairs that these sentences may change. None is any kind and "*" any property."""
        found = set()
        for step in steps:
            step = _followable(step)
            if isinstance(step, CHANGE_NOTHING):
                continue
            if isinstance(step, SEQUENCES):
                found |= self._changes_in(step.steps)
            elif isinstance(step, (SAtomic, SLoop, SSuppose)):
                found |= self._changes_in(step.body)
            elif isinstance(step, SIf):
                for _, body in step.branches:
                    found |= self._changes_in(body)
                found |= self._changes_in(step.else_steps)
            elif isinstance(step, STry):
                for body in (step.body, *(handler for _, handler in step.handlers), step.always_steps):
                    found |= self._changes_in(body)
            elif isinstance(step, SFind):
                found |= self._changes_in(step.none_body)
            elif isinstance(step, (SAssign, SAugAssign)) and step.target_kind in ("var", "field"):
                if step.target_kind == "field":
                    found.add((step.thing_kind, step.prop))
            elif isinstance(step, SCreate):
                found.add((step.kind, "*"))
            elif isinstance(step, SOpaque) and "makes" in detail_of(step):
                found |= {(kind, "*") for kind in detail_of(step)["makes"]}
            elif isinstance(step, SRemove):
                found |= {(kind, prop) for kind, K in self.compiler.kinds.items()
                          for prop, type_ in K.fields.items() if self._held_kinds(type_)}
            elif isinstance(step, SSetAdj):
                found |= {(kind, "*") for kind, K in self.compiler.kinds.items() if step.adj in K.adjectives}
            elif isinstance(step, SMutate) and step.kind in ("var", "file", "library"):
                found |= {(key[1], key[2]) for key in step.target if key[0] == "field"} if step.kind == "library" else set()
            elif isinstance(step, SCall) and step.proc.effects is not None and step.ret_target is None:
                found |= self._changes_of(step.proc.effects)
            else:
                return {(None, "*")}
        return found

    def _changes_of(self, effects):
        found = set()
        for key in _keys(effects.changes):
            if key[0] == "field":
                found.add((key[1], key[2]))
            elif key[0] in ("mark", "things"):
                found.add((key[1], "*"))
            elif key[0] != "var":
                found.add((None, "*"))
        return found

    def _mark_rules_unknown_for_prop(self, kind_key, prop, line=None):
        for rule in getattr(self.compiler, "unique_rules", ()):
            if prop in (rule.prop, "*") and (kind_key is None or self._is_subkind(kind_key, rule.kind)
                                             or self._is_subkind(rule.kind, kind_key)):
                self.rule_checked[rule.text] = False
                if getattr(rule, "provably", False) and not any(r.rule_text == rule.text for r in self.results):
                    self.results.append(ProofResult(
                        "unknown", line or rule.line,
                        f'I can\'t prove "{rule.text.rstrip(".")}" for every change.',
                        hint="Guard every creation and change to this property so uniqueness stays provable.",
                        rule_text=rule.text, teach="promise_rule",
                    ))
        for k, K in self.compiler.kinds.items():
            if kind_key is not None and not (self._is_subkind(kind_key, k) or self._is_subkind(k, kind_key)):
                continue
            for rule in [*K.rules, *K.history_rules]:
                rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
                if prop in rprops or prop == "*":
                    self.rule_checked[rule.text] = False
                    if getattr(rule, "provably", False) and not any(r.rule_text == rule.text for r in self.results):
                        self.results.append(ProofResult(
                            "unknown", line or rule.line,
                            f'I can\'t prove "{rule.text.rstrip(".")}" for every change.',
                            hint="Guard every change to this property with a condition that makes the rule provable.",
                            rule_text=rule.text, teach="promise_unknown",
                        ))

    def _names_a_local(self, text):
        """Does this say a name that the verb gives a value inside itself? Its conditions can't say one."""
        from ._walk import walk_statements
        names = set()
        walk_statements(getattr(self.active_proc, "sym_body", None) or (), lambda node: names.add(node.name)
                        if isinstance(node, SAssign) and node.target_kind == "var" and node.name else None)
        words = f" {text} ".replace("'", " ")
        return any(f" {name} " in words for name in names)

    def _rule_guard_hint(self, rule, tid, prop, expr_text, state):
        base_hint = "It is checked while running, and a Try can catch it."
        if self.active_proc is None or not expr_text:
            return base_hint
        label = f"{self._thing_label(state, tid)}'s {prop}"
        if self._names_a_local(expr_text):
            return f'{base_hint} To make sure it never happens, put the sentence under an "If" that checks {label} first.'
        if ("is never less than $0" in rule.text or "is never less than 0" in rule.text) and " - " in expr_text:
            parts = expr_text.split(" - ", 1)
            if len(parts) == 2:
                return f'{base_hint} To make sure it never happens, add to "works only when": {parts[0].strip()} is at least {parts[1].strip()}.'
        if ("is never less than $0" in rule.text or "is never less than 0" in rule.text) and "-" in expr_text:
            parts = expr_text.split("-", 1)
            if len(parts) == 2:
                return f'{base_hint} To make sure it never happens, add to "works only when": {parts[0].strip()} is at least {parts[1].strip()}.'
        return f'{base_hint} To make sure it never happens, guard {label} in "works only when" or an "If" sentence.'

    def _exec_paired(self, step, states, fail_bucket):
        out = []
        for before in states:
            self.paired = []
            failed = None if fail_bucket is None else []
            try:
                after = self._exec_steps(step.steps, [before.copy()], fail_bucket=failed)
                writes = self.paired
            finally:
                self.paired = None
            if failed:
                fail_bucket.append(before.copy())
            for state in after:
                checked = set()
                for tid, prop, line, text, old in writes:
                    for rule in self._rules_of_thing(state, tid):
                        props = getattr(rule, "props", ()) or (getattr(rule, "prop", None),)
                        if prop in props and (tid, id(rule)) not in checked:
                            checked.add((tid, id(rule)))
                            self._check_mutation_rule(rule, state, tid, prop, line, text, before, fail_bucket)
                    self._check_history_rules(state, tid, prop, old, line, text, before, fail_bucket)
            out.extend(after)
        return out

    def _check_mutation_rules(self, state, tid, prop, line, expr_text="", pre_state=None, fail_bucket=None):
        kind_key = state.thing_kinds.get(tid)
        if kind_key is None:
            return
        for rule in self._rules_of_thing(state, tid):
            rprops = getattr(rule, "props", ()) or ((rule.prop,) if getattr(rule, "prop", None) else ())
            if prop not in rprops:
                continue
            self._check_mutation_rule(rule, state, tid, prop, line, expr_text, pre_state, fail_bucket)

    def _check_mutation_rule(self, rule, state, tid, prop, line, expr_text="", pre_state=None, fail_bucket=None):
        kind_key = state.thing_kinds.get(tid)
        if getattr(rule, "sym", None) is None:
            self.rule_checked[rule.text] = False
            if fail_bucket is not None and pre_state is not None:
                fail_bucket.append(pre_state.copy())
            if getattr(rule, "provably", False):
                self.results.append(ProofResult(
                    "unknown", line or rule.line,
                    f'I can\'t prove "{rule.text.rstrip(".")}" here.',
                    hint="Write a provable rule over numbers, money, percentages, choices, or text.",
                    rule_text=rule.text, teach="promise_unknown",
                ))
            return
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
        may_apply = not self._is_subkind(kind_key, owner_slot)
        if res.status == "fails" and may_apply:
            from .compiler import article
            res.status = "unknown"
            res.message = f'I can\'t tell whether this keeps "{rule_clean}" when {self._thing_label(sub, tid)} is {article(owner_slot)}.'
            res.counterexample = res.transcript = None
        if res.status == "fails":
            self.rule_broken[rule.text] = True
            res.rule_text = rule.text
            self.results.append(res)
            if fail_bucket is not None and pre_state is not None:
                fail_bucket.append(pre_state.copy())
            if self.fail_record is not None and not self._is_failure_caught("broken rule"):
                self.fail_record.append(("fails_res", res, line, f'it can break "{rule_clean}"', rule.sym))
        elif res.status == "unknown":
            self.rule_checked[rule.text] = False
            if fail_bucket is not None and pre_state is not None:
                fail_bucket.append(pre_state.copy())
            if may_apply or getattr(rule, "provably", False):
                res.rule_text = rule.text
                self.results.append(res)
            self._record_failure("unknown", sub, line, f'I can\'t tell whether it can break "{rule_clean}"', kind="broken rule")
        if res.status != "holds" and not may_apply:
            self._only_if_allowed(rule, state, owner_slot, tid)

    def _only_if_allowed(self, rule, state, owner_slot, tid):
        """A change that breaks a rule is refused and put back, so what follows it runs only where the rule is kept."""
        kept = state.copy()
        kept.env[owner_slot] = ("thing", tid)
        try:
            branches = [one for one in self._split_cond(rule.sym, True, kept) if one.can_hold()]
        except _CantTell:
            return
        if not branches:
            state.stopped = True
        elif len(branches) == 1:
            env = state.env
            state._copy_from(branches[0])
            state.env = env

    def _check_history_rules(self, state, tid, prop=None, before=None, line=None, expr_text="", pre_state=None,
                             fail_bucket=None):
        """Check a change against the rules about what a thing was before it."""
        for rule in self._rules_of_thing(state, tid, which="history_rules"):
            if rule.prop is not None and rule.prop != prop:
                continue
            if rule.sym is None or before is None or before[0] == "unknown":
                self.rule_checked[rule.text] = False
                if rule.sym is not None:
                    self._mark_rules_unknown_for_prop(rule.owner_kind, prop, line)
                if fail_bucket is not None and pre_state is not None:
                    fail_bucket.append(pre_state.copy())
                self._record_failure("unknown", state, line,
                                     f'I can\'t tell whether it can break "{rule.text.rstrip(".")}"', kind="broken rule")
                continue
            sub = state.copy()
            sub.env["\0before"] = before
            self._check_mutation_rule(rule, sub, tid, prop, line, expr_text, pre_state, fail_bucket)
            env = state.env
            state._copy_from(sub)
            state.env = env

    def _referenced_named_slots(self, owner):
        named_slots = {e.slot for _, e in self.compiler.names.every()}
        if not named_slots:
            return set()
        found = set()
        visited_procs = set()

        def walk_expr(node):
            if node is None:
                return
            if isinstance(node, SConst) and isinstance(node.value, str) and node.value in named_slots:
                found.add(node.value)
            elif isinstance(node, SField):
                walk_expr(node.target)
            elif isinstance(node, SOldField):
                walk_expr(node.target)
            elif isinstance(node, SIntervalRange):
                walk_expr(node.low)
                walk_expr(node.high)
            elif isinstance(node, SIntervalCondition):
                walk_expr(node.value)
                walk_expr(node.threshold)
            elif isinstance(node, (SBin, SCmp, STextTest, SMinMax, SOrElse)):
                walk_expr(node.left)
                walk_expr(node.right)
            elif isinstance(node, (SNeg, SAbs, SRealCall, SRealRound, SReadAs, SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SStrLen, SStrTrim, SRound, SMustSucceed)):
                walk_expr(getattr(node, "inner", getattr(node, "target", getattr(node, "expr", None))))
            elif isinstance(node, SWhether):
                walk_expr(node.cond)
            elif isinstance(node, SBetween):
                walk_expr(node.val)
                walk_expr(node.lo)
                walk_expr(node.hi)
            elif isinstance(node, SBool):
                for p in node.parts:
                    walk_expr(p)
            elif isinstance(node, SIn):
                walk_expr(node.val)
                for o in node.options:
                    walk_expr(o)
            elif isinstance(node, SCond):
                walk_expr(node.cond)
                walk_expr(node.then_expr)
                walk_expr(node.else_expr)
            elif isinstance(node, (SRecord, STagged)):
                for _, f, _ in node.fields:
                    walk_expr(f)
            elif isinstance(node, SRecordCopy):
                walk_expr(node.source)
                for _, f, _ in node.updates:
                    walk_expr(f)
            elif isinstance(node, (SListLit, SSetLit)):
                for it in node.items:
                    walk_expr(it)
            elif isinstance(node, POSITION_NODES):
                for part in node.parts():
                    walk_expr(part)
            elif isinstance(node, SInColl):
                walk_expr(node.needle)
                walk_expr(node.container)
            elif isinstance(node, SMapGet):
                walk_expr(node.mapping)
                walk_expr(node.key)
            elif isinstance(node, SCollUpdate):
                walk_expr(node.target)
                walk_expr(node.arg1)
                walk_expr(node.arg2)
            elif isinstance(node, SStrSlice):
                walk_expr(node.expr)
                walk_expr(node.start)
                walk_expr(node.end)
            elif isinstance(node, SStrFirstLast):
                walk_expr(node.count)
                walk_expr(node.expr)
            elif isinstance(node, SRowOf):
                for key in node.keys:
                    walk_expr(key)
            elif isinstance(node, SStrConcat):
                for p, _ in node.parts:
                    walk_expr(p)
            elif isinstance(node, SWorkout):
                for a in node.args:
                    walk_expr(a)
                if id(node.workout) not in visited_procs:
                    visited_procs.add(id(node.workout))
                    walk_expr(node.workout.pre_sym)
                    walk_expr(node.workout.post_sym)
            elif isinstance(node, SUnknown):
                for s in node.nested:
                    walk_expr(s)

        def walk_steps(steps):
            for st in steps:
                st = _followable(st)
                if st is None:
                    continue
                if isinstance(st, SEQUENCES):
                    walk_steps(st.steps)
                elif isinstance(st, SAtomic):
                    walk_steps(st.body)
                elif isinstance(st, SRefinementCheck):
                    walk_expr(st.val_sym)
                elif isinstance(st, SPromise):
                    walk_expr(st.cond)
                elif isinstance(st, SAssign):
                    walk_expr(st.target if st.target_kind == "field" else None)
                    walk_expr(st.expr)
                elif isinstance(st, SSetAdj):
                    walk_expr(st.target)
                elif isinstance(st, SIf):
                    for c, b in st.branches:
                        walk_expr(c)
                        walk_steps(b)
                    walk_steps(st.else_steps)
                elif isinstance(st, STry):
                    walk_steps(st.body)
                    for _, h in st.handlers:
                        walk_steps(h)
                    walk_steps(st.always_steps)
                elif isinstance(st, SLoop):
                    walk_expr(st.cond)
                    walk_expr(st.count_expr)
                    walk_expr(st.invariant)
                    for d_e, _ in getattr(st, "decreases_exprs", ()):
                        walk_expr(d_e)
                    walk_steps(st.body)
                elif isinstance(st, SReturn):
                    walk_expr(st.expr)
                elif isinstance(st, SCall):
                    for a in st.args:
                        walk_expr(a)
                    if st.ret_target is not None and st.ret_target[0] == "field":
                        walk_expr(st.ret_target[1])
                    if id(st.proc) not in visited_procs:
                        visited_procs.add(id(st.proc))
                        walk_expr(st.proc.pre_sym)
                        walk_expr(st.proc.post_sym)
                elif isinstance(st, (SNoop, SMutate, SOpaque)):
                    for e in st.exprs:
                        walk_expr(e)
                elif isinstance(st, SCreate):
                    for _, e in st.fields:
                        walk_expr(e)
                elif isinstance(st, SRemove):
                    walk_expr(st.target)
                elif isinstance(st, SJudge):
                    walk_expr(st.question_expr)
                    walk_expr(st.subject_expr)
                elif isinstance(st, SFind):
                    for _, _, _, _, lo_s, hi_s, _ in st.vars:
                        walk_expr(lo_s)
                        walk_expr(hi_s)
                    for c_s in st.constraints:
                        walk_expr(c_s)
                    walk_steps(st.none_body)
                elif isinstance(st, SSuppose):
                    walk_steps(st.body)
                elif isinstance(st, SConsider):
                    for bs in st.branches:
                        walk_steps(bs)
                    walk_expr(st.score_expr)
                    walk_expr(st.provided_cond)
                    walk_steps(st.none_body)

        visited_procs.add(id(owner))
        walk_expr(owner.pre_sym)
        walk_expr(owner.post_sym)
        walk_steps(owner.sym_body)
        return found

    def _finalize_never_fails(self, owner_label, nf_line):
        if not self.fail_record:
            return ProofResult("holds", nf_line, "holds")
        cap_owner = owner_label[0].upper() + owner_label[1:] if owner_label else owner_label
        hint = 'Guard it with an "If" sentence, "works only when", or catch it with "Try: ... If that fails:".'
        first_unknown = None
        for entry in self.fail_record:
            status = entry[0]
            if status == "fails_res":
                _, res, fail_line, reason, _ = entry
                where_str = f" (line {fail_line.number})" if fail_line is not None else ""
                return ProofResult(
                    "fails", nf_line,
                    f"{cap_owner} can fail{where_str}: {reason}. {res.message}",
                    hint=hint, counterexample=res.counterexample, transcript=res.transcript,
                    teach="promise_broken", witness=res.witness,
                )
            if status == "fails":
                _, bad_st, fail_line, reason, fail_cond = entry
                if bad_st is not None:
                    if bad_st.deferred:
                        try:
                            refined = self._refine_with_deferred(bad_st, fail_cond, None)
                        except _CantTell as cant:
                            if first_unknown is None:
                                first_unknown = (fail_line, cant.reason)
                            continue
                        if not refined:
                            continue
                        bad_st = refined[0]
                    try:
                        ok, model = bad_st.check_sat()
                        if ok and bad_st.products and not bad_st.inexact:
                            ok, model = _products.confirm(self, bad_st, model)
                            if ok and model is None:
                                raise _CantTell("a product takes a value I can't settle")
                    except _CantTell as cant:
                        if first_unknown is None:
                            first_unknown = (fail_line, f"{reason}, and {cant.reason}")
                        continue
                    if not ok:
                        continue
                    ce, transcript = self._format_counterexample(bad_st, model)
                    where_str = f" (line {fail_line.number})" if fail_line is not None else ""
                    header = f"{cap_owner} can fail{where_str}: {reason}."
                    msg = self._describe_failure(bad_st, model, fail_cond, header=header, filter_inputs=True)
                    return ProofResult(
                        "fails", nf_line, msg, hint=hint, counterexample=ce, transcript=transcript,
                        teach="promise_broken", witness=Witness(self.active_proc, bad_st, model),
                    )
                where_str = f" (line {fail_line.number})" if fail_line is not None else ""
                return ProofResult("fails", nf_line, f"{cap_owner} can fail{where_str}: {reason}.", hint=hint, teach="promise_broken")
            if status == "unknown" and first_unknown is None:
                first_unknown = (entry[2], entry[3])
        if first_unknown is not None:
            fail_line, reason = first_unknown
            where_str = f" (line {fail_line.number})" if fail_line is not None else ""
            return ProofResult(
                "unknown", nf_line,
                f"I can't tell whether {owner_label} never fails{where_str}: {reason}.",
                hint=hint, teach="promise_unknown",
            )
        return ProofResult("holds", nf_line, "holds")

    def _never_fails(self, proc, owner_label, nf_line):
        """The verdict on `This verb never fails.`, which what the verb sets off can also break."""
        from . import _set_off_fails
        result = self._finalize_never_fails(owner_label, nf_line)
        why = _set_off_fails.of(self, proc) if result.status == "holds" else None
        if why is None:
            return result
        return ProofResult("unknown", nf_line, f"I can't tell whether {owner_label} never fails: {why}.",
                           hint="A promise about what it sets off can't be given yet: take the promise away, "
                                "or make what is set off unable to fail.",
                           teach="promise_unknown")

    def _setup_decreases(self, owner, base_states):
        dec_line = getattr(owner, "decreases_line", None)
        if dec_line is None:
            return None
        dec_sym = getattr(owner, "decreases_sym", None)
        dec_role = getattr(owner, "decreases_role", None)
        entry_info = {}
        if dec_role is not None:
            if base_states:
                entry_info["role_val"] = base_states[0].env.get(dec_role)
        elif dec_sym is not None and base_states:
            try:
                pairs = self._eval_expr_branches(dec_sym, base_states[0].copy())
                if len(pairs) == 1 and isinstance(pairs[0][1], tuple) and pairs[0][1][0] == "rat":
                    entry_info["term"] = pairs[0][1][1]
            except _CantTell:
                pass
        records = []
        if self._is_mutually_recursive(owner):
            records.append(("unknown", dec_line, "mutual recursion between verbs or worked-out values cannot be proved to terminate yet"))
        return (owner, dec_line, dec_sym, dec_role, entry_info, records)

    def _finalize_decreases(self, owner_label):
        if self.active_dec is None:
            return None
        _, dec_line, _, _, _, records = self.active_dec
        for rec in records:
            if rec[0] == "fails":
                bad_st = rec[3] if len(rec) > 3 else None
                ce = None
                transcript = None
                if bad_st is not None:
                    try:
                        ok, model = bad_st.check_sat()
                    except _CantTell as cant:
                        return ProofResult(
                            "unknown", dec_line,
                            f"I can't tell whether {owner_label} always terminates: {cant.reason}.",
                            teach="promise_unknown",
                        )
                    if ok:
                        ce, transcript = self._format_counterexample(bad_st, model)
                return ProofResult(
                    "fails", dec_line,
                    f"Termination is not guaranteed in {owner_label}: {rec[2]}.",
                    hint="Guard the recursive call so the measure is at least 0 and strictly smaller on every recursive call.",
                    counterexample=ce, transcript=transcript, teach="promise_broken",
                )
        for rec in records:
            if rec[0] == "unknown":
                return ProofResult(
                    "unknown", dec_line,
                    f"I can't tell whether {owner_label} always terminates: {rec[2]}.",
                    teach="promise_unknown",
                )
        return ProofResult("holds", dec_line, "holds")

    def _verify_fail_clauses(self, owner, fail_states):
        if getattr(owner, "fail_line", None) is None:
            return
        clauses = getattr(owner, "fail_clauses", ()) or ((owner.fail_sym, owner.fail_line),)
        if not fail_states:
            for _, c_line in clauses:
                self.results.append(ProofResult("holds", c_line, "holds (never fails)"))
            return
        for c_sym, c_line in clauses:
            res = self._check_cond_holds(
                c_sym, fail_states, c_line,
                lambda st, m, ce, ans, ec, ev, cs=c_sym: self._describe_failure(st, m, cs, "This doesn't hold on failure in every case.", by_end=True),
                teach="promise_broken",
            )
            self.results.append(res)

    def verify_procedure(self, proc):
        nf_line = getattr(proc, "never_fails_line", None)
        fl_line = getattr(proc, "fail_line", None)
        dec_line = getattr(proc, "decreases_line", None)
        has_obligation = (proc.pre_line is not None or proc.post_line is not None
                          or nf_line is not None or fl_line is not None or dec_line is not None
                          or self._contains_obligation(proc.sym_body) or self.check_rules)
        if not has_obligation:
            return
        self.active_proc = proc
        self.exits_are_checked = proc.post_line is not None
        self.in_top_level = False
        self.fail_record = [] if nf_line is not None else None
        self.active_dec = None
        self.caught_all_depth = 0
        self.caught_kinds_stack = []
        try:
            pre_clauses = getattr(proc, "pre_clauses", ())
            ref_named = self._referenced_named_slots(proc)
            base_states = self._init_role_states(proc.params, proc.pre_sym, proc.pre_line, pre_clauses=pre_clauses, ref_named=ref_named)
            if proc.pre_line is not None:
                sat_base = [st for st in base_states if st.can_hold()]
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
            self.active_dec = self._setup_decreases(proc, base_states)
            returns = []
            fail_states = [] if fl_line is not None else None
            try:
                end_states = self._exec_steps(proc.sym_body, base_states, return_bucket=returns, fail_bucket=fail_states)
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_after(proc.sym_body)
                if nf_line is not None:
                    if self.fail_record and any(e[0] in ("fails", "fails_res") for e in self.fail_record):
                        self.results.append(self._finalize_never_fails(f'"{proc.verb}"', nf_line))
                    else:
                        self.results.append(ProofResult(
                            "unknown", nf_line,
                            f'I can\'t tell whether "{proc.verb}" never fails: {cant.reason}.',
                            teach="promise_unknown",
                        ))
                if dec_line is not None:
                    self.results.append(ProofResult(
                        "unknown", dec_line,
                        f'I can\'t tell whether "{proc.verb}" always terminates: {cant.reason}.',
                        teach="promise_unknown",
                    ))
                if fl_line is not None:
                    self.results.append(ProofResult(
                        "unknown", fl_line,
                        f'I can\'t tell whether "{proc.verb}" keeps its failure promise: {cant.reason}.',
                        teach="promise_unknown",
                    ))
                err_line = proc.post_line or cant.line or proc.line
                if proc.post_line is not None or self._contains_obligation(proc.sym_body):
                    self.results.append(ProofResult(
                        "unknown", err_line,
                        f"I can't tell whether every promise in \"{proc.verb}\" holds: {cant.reason}.",
                        hint='Add a condition to "works only when" or an "Each time round" promise to help.',
                        teach="promise_unknown",
                    ))
                return
            if nf_line is not None:
                self.results.append(self._never_fails(proc, f'"{proc.verb}"', nf_line))
            if dec_line is not None:
                dres = self._finalize_decreases(f'"{proc.verb}"')
                if dres is not None:
                    self.results.append(dres)
            self._verify_fail_clauses(proc, fail_states)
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
            self.exits_are_checked = True
            self.fail_record = None
            self.active_dec = None
            self.caught_all_depth = 0
            self.caught_kinds_stack = []

    def verify_workout(self, workout):
        if not getattr(workout, "open_ways", ()):
            self._verify_answering(workout)
            return
        start, chosen, found = len(self.results), workout.sym_body, []
        try:
            for under in workout.open_ways:
                workout.sym_body = under[1]
                self._verify_answering(workout)
                for result in self.results[start:]:
                    if result.status != "holds":
                        result.under = under
                    found.append(result)
                del self.results[start:]
        finally:
            workout.sym_body = chosen
        said = {result.line.number for result in found if result.status != "holds"}
        for result in found:
            if result.status != "holds":
                self.results.append(result)
            elif result.line.number not in said:
                said.add(result.line.number)
                self.results.append(result)

    def _verify_answering(self, workout):
        nf_line = getattr(workout, "never_fails_line", None)
        fl_line = getattr(workout, "fail_line", None)
        dec_line = getattr(workout, "decreases_line", None)
        has_obligation = (workout.pre_line is not None or workout.post_line is not None
                          or nf_line is not None or fl_line is not None or dec_line is not None
                          or self._contains_obligation(workout.sym_body))
        if not has_obligation:
            return
        self.active_proc = workout
        self.exits_are_checked = workout.post_line is not None
        self.in_top_level = False
        self.fail_record = [] if nf_line is not None else None
        self.active_dec = None
        self.caught_all_depth = 0
        self.caught_kinds_stack = []
        try:
            pre_clauses = getattr(workout, "pre_clauses", ())
            ref_named = self._referenced_named_slots(workout)
            base_states = self._init_role_states(workout.params, workout.pre_sym, workout.pre_line, pre_clauses=pre_clauses, ref_named=ref_named)
            if workout.pre_line is not None:
                sat_base = [st for st in base_states if st.can_hold()]
                if not sat_base:
                    self.results.append(ProofResult(
                        "fails", workout.pre_line,
                        f'The "works only when" condition of "the {workout.name}" can never hold, so it can never be worked out.',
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
            self.active_dec = self._setup_decreases(workout, base_states)
            returns = []
            fail_states = [] if fl_line is not None else None
            try:
                self._exec_steps(workout.sym_body, base_states, return_bucket=returns, fail_bucket=fail_states)
            except _CantTell as cant:
                if nf_line is not None:
                    if self.fail_record and any(e[0] in ("fails", "fails_res") for e in self.fail_record):
                        self.results.append(self._finalize_never_fails(f'"the {workout.name}"', nf_line))
                    else:
                        self.results.append(ProofResult(
                            "unknown", nf_line,
                            f'I can\'t tell whether "the {workout.name}" never fails: {cant.reason}.',
                            teach="promise_unknown",
                        ))
                if dec_line is not None:
                    self.results.append(ProofResult(
                        "unknown", dec_line,
                        f'I can\'t tell whether "the {workout.name}" always terminates: {cant.reason}.',
                        teach="promise_unknown",
                    ))
                if fl_line is not None:
                    self.results.append(ProofResult(
                        "unknown", fl_line,
                        f'I can\'t tell whether "the {workout.name}" keeps its failure promise: {cant.reason}.',
                        teach="promise_unknown",
                    ))
                err_line = workout.post_line or cant.line or workout.line
                if workout.post_line is not None or self._contains_obligation(workout.sym_body):
                    self.results.append(ProofResult(
                        "unknown", err_line,
                        f'I can\'t tell whether every promise in "the {workout.name}" holds: {cant.reason}.',
                        hint='Add a condition to "works only when" or an "Each time round" promise to help.',
                        teach="promise_unknown",
                    ))
                return
            if nf_line is not None:
                self.results.append(self._finalize_never_fails(f'"the {workout.name}"', nf_line))
            if dec_line is not None:
                dres = self._finalize_decreases(f'"the {workout.name}"')
                if dres is not None:
                    self.results.append(dres)
            self._verify_fail_clauses(workout, fail_states)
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
            self.exits_are_checked = True
            self.fail_record = None
            self.active_dec = None
            self.caught_all_depth = 0
            self.caught_kinds_stack = []

    def verify_contract_member(self, provider_name, contract_name, member, impl, role_map, impl_line):
        c_pre_clauses = tuple((rename_sym_roles(cs, role_map), cl) for cs, cl in member.pre_clauses)
        c_pre_sym = rename_sym_roles(member.pre_sym, role_map) if member.pre_sym is not None else None
        c_post_clauses = tuple((rename_sym_roles(cs, role_map), cl) for cs, cl in member.post_clauses)
        c_fail_clauses = tuple((rename_sym_roles(cs, role_map), cl) for cs, cl in member.fail_clauses)
        need_nf = member.never_fails_line is not None
        if not (c_post_clauses or c_fail_clauses or need_nf or impl.pre_line is not None):
            return []
        out_res = []
        self.active_proc = impl
        self.in_top_level = False
        self.fail_record = [] if need_nf else None
        self.active_dec = None
        self.caught_all_depth = 0
        self.caught_kinds_stack = []
        try:
            ref_named = self._referenced_named_slots(impl)
            base_states = self._init_role_states(impl.params, c_pre_sym, member.pre_line, pre_clauses=c_pre_clauses, ref_named=ref_named)
            base_states = [st for st in base_states if st.can_hold()]
            if not base_states:
                return []
            if impl.pre_line is not None:
                iclauses = getattr(impl, "pre_clauses", ()) or ((impl.pre_sym, impl.pre_line),)
                for cs, _ in iclauses:
                    res = self._check_cond_holds(
                        cs, base_states, impl.pre_line,
                        lambda st, m, ce, ans, ec, ev, c=cs: self._describe_failure(
                            st, m, c, f'{provider_name} does not fulfill {contract_name}: "{member.name}" demands a stricter precondition than the contract.'
                        ),
                        teach="promise_broken",
                    )
                    if res.status != "holds":
                        out_res.append(res)
            if not (c_post_clauses or c_fail_clauses or need_nf):
                return out_res
            for st in base_states:
                st.old_env = dict(st.env)
                st.old_fields = dict(st.fields)
                st.written_env = set()
                st.written_fields = set()
            returns = []
            fail_states = [] if c_fail_clauses else None
            try:
                end_states = self._exec_steps(impl.sym_body, base_states, return_bucket=returns, fail_bucket=fail_states)
            except _CantTell as cant:
                out_res.append(ProofResult(
                    "unknown", impl_line,
                    f'{provider_name} could not be proved to fulfill {contract_name} on "{member.name}": {cant.reason}.',
                    teach="promise_unknown",
                ))
                return out_res
            if need_nf:
                nf_res = self._never_fails(impl, f'"{member.name}" in {provider_name}', impl_line)
                if nf_res.status != "holds":
                    nf_res.message = f'{provider_name} does not fulfill {contract_name}: {nf_res.message}'
                    out_res.append(nf_res)
            if c_fail_clauses and fail_states:
                for cs, _ in c_fail_clauses:
                    res = self._check_cond_holds(
                        cs, fail_states, impl_line,
                        lambda st, m, ce, ans, ec, ev, c=cs: self._describe_failure(
                            st, m, c, f'{provider_name} does not fulfill {contract_name} on failure of "{member.name}".', by_end=True
                        ),
                        teach="promise_broken",
                    )
                    if res.status != "holds":
                        out_res.append(res)
            if c_post_clauses:
                is_ret = getattr(impl, "return_type", None) is not None or hasattr(impl, "type")
                all_exits = end_states + [st for st, _ in returns]
                for cs, _ in c_post_clauses:
                    if is_ret:
                        for st, ans in returns:
                            res = self._check_cond_holds(
                                cs, [st], impl_line,
                                lambda s, m, ce, a, ec, ev, c=cs: self._describe_failure(
                                    s, m, c, f'{provider_name} does not fulfill {contract_name} on "{member.name}".', answer_val=a, by_end=True
                                ),
                                answer_fn=lambda _s, a=ans: a,
                                teach="promise_broken",
                            )
                            if res.status != "holds":
                                out_res.append(res)
                                break
                    else:
                        res = self._check_cond_holds(
                            cs, all_exits, impl_line,
                            lambda st, m, ce, ans, ec, ev, c=cs: self._describe_failure(
                                st, m, c, f'{provider_name} does not fulfill {contract_name} on "{member.name}".', by_end=True
                            ),
                            teach="promise_broken",
                        )
                        if res.status != "holds":
                            out_res.append(res)
            return out_res
        finally:
            self.active_proc = None
            self.fail_record = None
            self.active_dec = None
            self.caught_all_depth = 0
            self.caught_kinds_stack = []

    def _preload_world(self, st, only_named=None):
        for slot, expr_sym in getattr(self.compiler, "fixed_syms", {}).items():
            try:
                st.env[slot] = self._eval_one_val(expr_sym, st)
            except _CantTell:
                pass
        for _, entry in self.compiler.names.every():
            slot = entry.slot
            if only_named is not None and slot not in only_named:
                continue
            st.thing_kinds[slot] = entry[1]
            st.thing_labels[slot] = entry[0]
            st.exact_things.add(slot)
            st.fields[(slot, "name")] = ("lit", entry[0])

    def _init_role_states(self, params, pre_sym, pre_line, pre_clauses=(), ref_named=None):
        st = PathState()
        self._preload_world(st, only_named=ref_named)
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
        return self._dedup_states(states)

    def _reaction_state(self, shared_kind):
        """A state with one thing of the kind, where a "Whenever" or a "Keep each" about it starts."""
        st = PathState()
        self._preload_world(st)
        if shared_kind is not None:
            K = self.compiler.kinds.get(shared_kind)
            tid = f"role:{K.word if K else shared_kind}"
            st.thing_kinds[tid] = shared_kind
            st.thing_labels[tid] = nice_label(K.word if K else shared_kind)
            st.env[shared_kind] = ("thing", tid)
            st.role_names = [shared_kind]
            for display, part_kind, slot in getattr(K, "component_parts", {}).values():
                ptid = f"part:{slot}"
                st.thing_kinds[ptid] = part_kind
                st.thing_labels[ptid] = display
                st.env[slot] = ("thing", ptid)
        return st

    def _keeper_state(self, entry):
        """Where a kept property starts, and the sentence that gives it its value."""
        kind_name, fname, thing_slot, expr_sym, ftype, expr_text, line = entry
        if thing_slot is not None:
            st = PathState()
            self._preload_world(st)
            target_sym = SConst(thing_slot, kind_name)
        else:
            K = self.compiler.kinds.get(kind_name)
            st = PathState()
            self._preload_world(st)
            tid = f"role:{K.word if K else kind_name}"
            st.thing_kinds[tid] = kind_name
            st.thing_labels[tid] = nice_label(K.word if K else kind_name)
            st.env[kind_name] = ("thing", tid)
            st.role_names = [kind_name]
            target_sym = SVar(kind_name, K.word if K else kind_name, kind_name)
        assign_step = SAssign("field", target_sym, fname, expr_sym, line,
                              thing_kind=kind_name, val_type=ftype, expr_text=expr_text)
        return st, (assign_step,)

    def _verify_reaction(self, shared_kind, sym_body, line):
        if not self._contains_obligation(sym_body) and not self.check_rules:
            return
        self.active_proc = None
        self.in_top_level = False
        st = self._reaction_state(shared_kind)
        try:
            self._exec_steps(sym_body, [st])
        except _CantTell as cant:
            if self.check_rules:
                self._mark_rules_unknown_after(sym_body)
            if self._contains_obligation(sym_body):
                self.results.append(ProofResult(
                    "unknown", cant.line or line,
                    f"I can't tell whether every promise in this reaction holds: {cant.reason}.",
                    teach="promise_unknown",
                ))

    def _verify_keeps(self):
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
                    self._mark_rules_unknown_after(sym_body)
                if self._contains_obligation(sym_body):
                    self.results.append(ProofResult(
                        "unknown", cant.line or line,
                        f"I can't tell whether every promise when everything has settled holds: {cant.reason}.",
                        teach="promise_unknown",
                    ))
        if self.check_rules:
            for entry in getattr(self.compiler, "keepers_sym", ()):
                self.active_proc = None
                self.in_top_level = False
                st, steps = self._keeper_state(entry)
                try:
                    self._exec_steps(steps, [st])
                except _CantTell:
                    self._mark_rules_unknown_for_prop(entry[0], entry[1])
        self._verify_compensators()

    def _verify_compensators(self):
        for comp in getattr(self.compiler, "undo_compensators", {}).values():
            sym_body = tuple(getattr(st, "sym", None) for st in comp.body)
            if not self._contains_obligation(sym_body) and not self.check_rules:
                continue
            self.active_proc = None
            self.in_top_level = False
            self.exits_are_checked = True
            self.fail_record = None
            self.active_dec = None
            self.caught_all_depth = 0
            self.caught_kinds_stack = []
            base_states = self._init_role_states(comp.params, None, None)
            try:
                self._exec_steps(sym_body, base_states)
            except _CantTell as cant:
                if self.check_rules:
                    self._mark_rules_unknown_after(sym_body)
                if self._contains_obligation(sym_body):
                    self.results.append(ProofResult(
                        "unknown", cant.line or comp.line,
                        f"I can't tell whether every promise in this compensation holds: {cant.reason}.",
                        teach="promise_unknown",
                    ))

    def _check_lifecycle_transition(self, pre_st, tid, prop, old_val, new_val, spec, line, fail_bucket=None):
        lkey = (id(line), getattr(line, "number", 0))
        if lkey in self._lifecycle_failed_lines:
            return
        cs = self.compiler.choice_sets.get(spec.choice_set)
        if cs is None:
            return
        label_word = self.compiler.kinds[spec.kind_shorthand].word if spec.kind_shorthand else cs.word
        disp_map = dict(zip(cs.choices, cs.displays))
        old_tag = old_val[2] if isinstance(old_val, tuple) and old_val[0] == "tagged" else old_val
        new_tag = new_val[2] if isinstance(new_val, tuple) and new_val[0] == "tagged" else new_val
        if old_tag is None:
            try:
                old_tag = self._make_unknown_for_type(
                    pre_st, spec.choice_set, f"{self._thing_label(pre_st, tid)}'s {prop}", source="field"
                )
                if isinstance(old_tag, tuple) and old_tag[0] == "tagged":
                    old_tag = old_tag[2]
            except _CantTell:
                old_tag = ("unknown", "previous state is unknown")
        if (isinstance(old_tag, tuple) and old_tag[0] == "unknown") or (isinstance(new_tag, tuple) and new_tag[0] == "unknown"):
            self._lifecycle_failed_lines.add(lkey)
            self.results.append(ProofResult(
                "fails", line,
                f"Cannot verify that this move on {label_word} obeys its allowed lifecycle transitions.",
                hint=f'Check the current state of {label_word} before moving it.',
                teach="promise_broken",
                is_top_level=self.in_top_level,
            ))
            return
        for dst_low in cs.choices:
            dst_disp = disp_map[dst_low]
            c_st = pre_st.copy()
            c_st.add_eq(new_tag, ("lit", dst_disp))
            sat_dst = c_st.can_hold()
            if not sat_dst:
                continue
            allowed = spec.edges.get(dst_low, frozenset())
            for src_low in allowed:
                if src_low in disp_map:
                    c_st.add_neq(old_tag, ("lit", disp_map[src_low]))
            sat_bad, model = c_st.check_sat(exact=False)
            if sat_bad:
                bad_old = None
                if isinstance(old_tag, tuple) and old_tag[0] == "lit":
                    bad_old = str(old_tag[1])
                elif isinstance(old_tag, tuple) and old_tag[0] == "sym" and model is not None:
                    bad_old = str(model.get(old_tag[1], ""))
                if not bad_old:
                    bad_old = next((disp_map[c] for c in cs.choices if c not in allowed), "another state")
                art_lead = ("An " if label_word and label_word[0].lower() in "aeiou" else "A ") + label_word
                if allowed:
                    allowed_text = _join_english([disp_map[a] for a in sorted(allowed) if a in disp_map])
                    msg = f"{art_lead} may move to {dst_disp} only from {allowed_text}, not from {bad_old}."
                else:
                    msg = f"{art_lead} may not move from {bad_old} to {dst_disp}."
                self._lifecycle_failed_lines.add(lkey)
                self.results.append(ProofResult(
                    "fails", line, msg,
                    hint=f'Check the current state before moving {label_word} to {dst_disp}.',
                    teach="promise_broken",
                    is_top_level=self.in_top_level,
                ))
                if fail_bucket is not None:
                    fail_bucket.append(c_st)
                return

    def _check_lifecycle_initial(self, st, val, spec, is_optional, line, fail_bucket=None):
        lkey = ("init", id(line), getattr(line, "number", 0))
        if lkey in self._lifecycle_failed_lines:
            return
        cs = self.compiler.choice_sets.get(spec.choice_set)
        if cs is None or spec.initial is None:
            return
        disp_map = dict(zip(cs.choices, cs.displays))
        init_disp = disp_map.get(spec.initial, spec.initial)
        label_word = self.compiler.kinds[spec.kind_shorthand].word if spec.kind_shorthand else cs.word
        art_lead = ("An " if label_word and label_word[0].lower() in "aeiou" else "A ") + label_word
        tag = val[2] if isinstance(val, tuple) and val[0] == "tagged" else val
        if tag is None:
            return
        if is_optional and isinstance(tag, tuple) and tag[0] == "lit" and tag[1] is None:
            return
        if isinstance(tag, tuple) and tag[0] == "unknown":
            self._lifecycle_failed_lines.add(lkey)
            self.results.append(ProofResult(
                "fails", line,
                f"Cannot verify that this initial state for {label_word} is {init_disp}.",
                teach="promise_broken",
                is_top_level=self.in_top_level,
            ))
            return
        c_st = st.copy()
        c_st.add_neq(tag, ("lit", init_disp))
        if is_optional:
            c_st.add_neq(tag, ("lit", None))
        sat, model = c_st.check_sat(exact=False)
        if sat:
            bad_v = None
            if isinstance(tag, tuple) and tag[0] == "lit":
                bad_v = str(tag[1])
            elif isinstance(tag, tuple) and tag[0] == "sym" and model is not None:
                bad_v = str(model.get(tag[1], ""))
            if not bad_v:
                bad_v = next((disp_map[c] for c in cs.choices if c != spec.initial), "another state")
            self._lifecycle_failed_lines.add(lkey)
            self.results.append(ProofResult(
                "fails", line,
                f"{art_lead} must begin as {init_disp}, not {bad_v}.",
                teach="promise_broken",
                is_top_level=self.in_top_level,
            ))
            if fail_bucket is not None:
                fail_bucket.append(c_st)

    def _check_authority_denials(self, step, states):
        rules = getattr(self.compiler, "authority_rules", {}).get(step.proc.verb, ())
        if not rules:
            return
        lkey = (id(step.line), getattr(step.line, "number", 0))
        if lkey in self._authority_failed_lines:
            return
        for r in rules:
            if r.kind != "deny_all":
                continue
            if r.cond_sym is None:
                self._authority_failed_lines.add(lkey)
                self.results.append(ProofResult(
                    "fails", step.line,
                    f'"{step.proc.verb}" is forbidden by "{r.text}".',
                    teach="unauthorized_action",
                    is_top_level=self.in_top_level,
                ))
                return
            for st in states:
                bst = st.copy()
                try:
                    arg_vals = [self._eval_one_val(a, bst) for a in step.args]
                except _CantTell:
                    continue
                for p, av in zip(step.proc.params, arg_vals):
                    bst.env[p.name] = av
                try:
                    hits = self._split_cond(r.cond_sym, True, bst)
                except _CantTell:
                    hits = []
                if hits:
                    self._authority_failed_lines.add(lkey)
                    self.results.append(ProofResult(
                        "fails", step.line,
                        f'"{step.proc.verb}" can run when forbidden by "{r.text}".',
                        teach="unauthorized_action",
                        is_top_level=self.in_top_level,
                    ))
                    return

    def check_relational_depends_only(self, owner, forbidden_sources):
        if getattr(owner, "sym_body", None) is None or not owner.sym_body:
            return False
        param_names = {p.name for p in owner.params}
        for src in forbidden_sources:
            head = src.split("'s ", 1)[0]
            if head not in param_names:
                return False

        def expr_disallowed(ex):
            if ex is None:
                return False
            if isinstance(ex, (SUnknown, SOpaque, SWorkout, SAsk, SJudge, SIndirectCall)):
                return True
            if hasattr(ex, "__dataclass_fields__"):
                for fn in ex.__dataclass_fields__:
                    if fn in ("line", "proc", "workout"):
                        continue
                    v = getattr(ex, fn)
                    if isinstance(v, (tuple, list)):
                        if any(expr_disallowed(x) for x in v):
                            return True
                    elif hasattr(v, "__dataclass_fields__"):
                        if expr_disallowed(v):
                            return True
            return False

        def has_disallowed(node):
            if node is None:
                return True
            if isinstance(node, (SLoop, SOpaque, SUnknown, SAsk, SProposalReadable, SProposalFallback,
                                 SRevisionAction, SRevisionRead, SJudge, SIndirectCall, STry, SCall,
                                 SFind, SSuppose, SConsider)):
                return True
            if isinstance(node, SSeq):
                return any(has_disallowed(s) for s in node.steps)
            if isinstance(node, SIf):
                if any(expr_disallowed(c) for c, _ in node.branches):
                    return True
                return any(has_disallowed(s) for _, bs in node.branches for s in bs) or any(has_disallowed(s) for s in node.else_steps)
            if isinstance(node, SAssign):
                return expr_disallowed(node.expr) or expr_disallowed(node.target)
            if isinstance(node, SReturn):
                return expr_disallowed(node.expr)
            return expr_disallowed(node)
        if any(has_disallowed(st) for st in owner.sym_body):
            return False
        st = PathState()
        self._preload_world(st)
        role_a = {}
        role_b = {}
        for p in owner.params:
            base_t = p.type[:-1] if p.type.endswith("?") else p.type
            try:
                va = self._make_unknown_for_type(st, p.type, f"{p.name} (first)", source="role")
            except _CantTell:
                return False
            role_a[p.name] = va
            if p.name in forbidden_sources:
                try:
                    vb = self._make_unknown_for_type(st, p.type, f"{p.name} (second)", source="role")
                except _CantTell:
                    return False
                role_b[p.name] = vb
            elif base_t in self.compiler.kinds:
                K = self.compiler.kinds[base_t]
                tid_a = va[1]
                tid_b = f"thing#{st.next_thing}"
                st.next_thing += 1
                st.thing_kinds[tid_b] = base_t
                st.thing_labels[tid_b] = f"{p.name} (second)"
                role_b[p.name] = ("thing", tid_b)
                for fname, ftype in K.fields.items():
                    key_str = f"{p.name}'s {fname}"
                    try:
                        fa = self._make_unknown_for_type(st, ftype, f"{p.name}'s {fname} (first)", source="field")
                    except _CantTell:
                        return False
                    st.fields[(tid_a, fname)] = fa
                    if key_str in forbidden_sources:
                        try:
                            fb = self._make_unknown_for_type(st, ftype, f"{p.name}'s {fname} (second)", source="field")
                        except _CantTell:
                            return False
                        st.fields[(tid_b, fname)] = fb
                    else:
                        st.fields[(tid_b, fname)] = fa
            else:
                role_b[p.name] = va
        saved_check = self.check_rules
        self.check_rules = False
        try:
            st1 = st.copy()
            st1.env.update(role_a)
            ret1, fail1 = [], []
            self._exec_steps(owner.sym_body, [st1], return_bucket=ret1, fail_bucket=fail1)
            if fail1 or not ret1:
                return False
            for r_st1, val1 in ret1:
                st2 = r_st1.copy()
                st2.env.update(role_b)
                ret2, fail2 = [], []
                self._exec_steps(owner.sym_body, [st2], return_bucket=ret2, fail_bucket=fail2)
                if fail2 or not ret2:
                    return False
                for r_st2, val2 in ret2:
                    diff = r_st2.copy()
                    lt1, lt2 = self._to_lin(val1), self._to_lin(val2)
                    if lt1 is not None and lt2 is not None:
                        d_lt = diff.copy()
                        d_lt.add_lin(lt1 - lt2, "<", Fraction(0))
                        if d_lt.can_hold():
                            return False
                        d_gt = diff.copy()
                        d_gt.add_lin(lt1 - lt2, ">", Fraction(0))
                        if d_gt.can_hold():
                            return False
                    else:
                        diff.add_neq(val1, val2)
                        if diff.can_hold():
                            return False
            return True
        except _CantTell:
            return False
        finally:
            self.check_rules = saved_check

    def _havoc_for_tool_procs(self, nst, tool_procs):
        global_by_slot = {b.slot: b for b in self.compiler.globals.names.values()}
        havoc_all = False
        beliefs_mod = False
        havoc_vars = {}
        havoc_fields = {}
        affected_kinds = {}
        for proc in tool_procs:
            tp_rw = getattr(proc, "may_be_rewritten", False)
            if not tp_rw and not self.compiler._proc_mutates_world(proc) and not getattr(proc, "changes_only", None):
                continue
            allowed = getattr(proc, "changes_only", None)
            if allowed is None:
                havoc_all = True
                beliefs_mod = True
                break
            for entry in allowed:
                if entry[0] == "var":
                    havoc_vars.setdefault(entry[1].slot)
                elif entry[0] == "field":
                    havoc_fields.setdefault((entry[1], entry[2]))
                    affected_kinds.setdefault(entry[1])
                elif entry[0] == "beliefs":
                    beliefs_mod = True
                else:
                    havoc_all = True
                    beliefs_mod = True
                    break
        if not havoc_all and not beliefs_mod and not havoc_vars and not havoc_fields:
            return
        reason = "a mutating tool called by the model may have changed it"

        def _save_old_var(slot):
            if slot in nst.old_env or slot in nst.written_env:
                return
            if slot in nst.env:
                nst.old_env[slot] = nst.env[slot]
                return
            gb = global_by_slot.get(slot)
            vtype = nst.var_types.get(slot) or (gb.type if gb is not None else None)
            if vtype is not None:
                try:
                    nst.old_env[slot] = self._make_unknown_for_type(nst, vtype, self._slot_label(nst, slot), source="var")
                except _CantTell:
                    pass

        def _save_old_field(tid, prop, ftype):
            fkey = (tid, prop)
            if fkey in nst.old_fields or fkey in nst.written_fields:
                return
            if fkey in nst.fields:
                nst.old_fields[fkey] = nst.fields[fkey]
                return
            if ftype is not None:
                try:
                    nst.old_fields[fkey] = self._make_unknown_for_type(
                        nst, ftype, f"{self._thing_label(nst, tid)}'s {prop}", source="field"
                    )
                except _CantTell:
                    pass

        if havoc_all:
            nst.perspective_beliefs.clear()
            nst.perspective_complete = False
            nst.open_world = True
            self._forget_grounded_evidence(nst)
            for gslot in global_by_slot:
                _save_old_var(gslot)
                nst.written_env.add(gslot)
                nst.env[gslot] = ("unknown", reason)
            seen_fkeys = set()
            for tid, k in list(nst.thing_kinds.items()):
                K = self.compiler.kinds.get(k)
                if K is None:
                    continue
                perm = getattr(K, "permanent_fields", ())
                for prop, ftype in list(K.fields.items()):
                    if prop in perm:
                        continue
                    fkey = (tid, prop)
                    seen_fkeys.add(fkey)
                    _save_old_field(tid, prop, ftype)
                    nst.written_fields.add(fkey)
                    nst.fields[fkey] = ("unknown", reason)
            for (tid, prop) in list(nst.fields):
                if (tid, prop) in seen_fkeys:
                    continue
                k = nst.thing_kinds.get(tid)
                K = self.compiler.kinds.get(k) if k else None
                if K is not None and prop in getattr(K, "permanent_fields", ()):
                    continue
                _save_old_field(tid, prop, K.fields.get(prop) if K is not None else None)
                nst.written_fields.add((tid, prop))
                nst.fields[(tid, prop)] = ("unknown", reason)
            for akey in list(nst.adjs):
                nst.adjs[akey] = ("unknown", reason)
            nst.absent_unique = []
            nst.known_judges = {}
            self._after_mutation_reactions(nst, is_global=True)
            return
        for vslot in havoc_vars:
            _save_old_var(vslot)
            nst.written_env.add(vslot)
            nst.env[vslot] = ("unknown", reason)
        for hkind, hprop in havoc_fields:
            for tid, k in list(nst.thing_kinds.items()):
                if self._is_subkind(k, hkind) or self._is_subkind(hkind, k):
                    if hprop in ("value", "passage", "start", "end"):
                        self._forget_grounded_evidence(nst, tid)
                    K = self.compiler.kinds.get(k)
                    ftype = K.fields.get(hprop) if K is not None else None
                    fkey = (tid, hprop)
                    _save_old_field(tid, hprop, ftype)
                    nst.written_fields.add(fkey)
                    nst.fields[fkey] = ("unknown", reason)
                    self._evict_thing_judges(nst, tid)
            nst.absent_unique = [
                (ak, ap, av) for ak, ap, av in nst.absent_unique
                if not (ap == hprop and (self._is_subkind(hkind, ak) or self._is_subkind(ak, hkind)))
            ]
        for akind in affected_kinds:
            self._after_mutation_reactions(nst, kind_key=akind)
        if havoc_vars:
            self._after_mutation_reactions(nst, is_global=True)
        if beliefs_mod:
            nst.perspective_beliefs.clear()
            nst.perspective_complete = False

    def verify_program(self, top_steps):
        with using_currencies(self.compiler.currencies):
            results = self._verify_program_inner(top_steps)
        return results if self.profile is None else self.profile.without_advice(results)

    def _verify_group_loop_promises(self, top_steps):
        from ._group_loops import GroupLoopSpec

        specs = tuple(getattr(self.compiler, "group_loop_specs", ()))
        if not specs:
            return {}
        loops = list(_group_loop_steps(top_steps))
        verified = {}
        for spec in specs:
            if not isinstance(spec, GroupLoopSpec):
                continue
            names = tuple(spec.generated_names)
            if (len(names) != 7 or len(set(names)) != 7 or not spec.source_kind
                    or not spec.key_type or not spec.field):
                continue
            source_loop = next((item for item in loops
                                if item[0].line is not None
                                and item[0].line.unit is spec.unit
                                and item[0].line.number == spec.source_loop_line
                                and item[0].line.text == spec.source_loop_header), None)
            group_loop = next((item for item in loops
                               if item[0].line is not None
                               and item[0].line.unit is spec.unit
                               and item[0].line.number == spec.group_loop_line
                               and item[0].line.text == spec.group_loop_header), None)
            if source_loop is None or group_loop is None:
                continue
            source_node, container, source_index = source_loop
            group_node, group_container, group_index = group_loop
            if (source_node.kind != "each" or group_node.kind != "each"
                    or spec.unit is not group_node.line.unit
                    or container is not group_container or group_index != source_index + 1):
                continue
            if len(spec.source_prelude) > source_index:
                continue
            prelude = container[source_index - len(spec.source_prelude):source_index]
            if _group_statement_lines(prelude) != tuple(spec.source_prelude):
                continue
            if _group_statement_lines(source_node.body) != tuple(spec.source_loop_body):
                continue
            expected_group_body = tuple(spec.group_loop_setup) + tuple(spec.generated_body)
            if _group_statement_lines(group_node.body) != expected_group_body:
                continue
            top_indent = len(group_node.line.text) - len(group_node.line.text.lstrip(" ")) + 2
            setup_count = sum(
                1 for text in spec.group_loop_setup
                if text.strip() and len(text) - len(text.lstrip(" ")) == top_indent
            )
            if setup_count == 0 or len(group_node.body) < setup_count:
                continue
            authored = group_node.body[setup_count:]
            if _group_statement_lines(authored) != tuple(
                    text for text in spec.generated_body if text.strip()):
                continue
            verified[id(group_node)] = (spec, authored)
        return verified

    def _check_group_loop_promises(self, step, states):
        verified = getattr(self, "_group_loop_facts", {}).get(id(step))
        if verified is None:
            return False
        spec, authored = verified
        items_name = spec.generated_names[5]
        key_name = spec.generated_names[4]
        size_update = self._group_size_conservation_update(step, states)
        size_update_step = size_update[3] if size_update is not None else None
        checked = False
        all_checked = True
        for index, promise in enumerate(authored):
            if not isinstance(promise, SPromise):
                if promise is not size_update_step and not self._group_trailing_step_is_pure(
                        promise, spec, authored[:index], states):
                    all_checked = False
                continue
            checked = True
            prefix_is_pure = all(
                isinstance(previous, SPromise)
                or previous is size_update_step
                or self._group_trailing_step_is_pure(previous, spec, authored[:offset], states)
                for offset, previous in enumerate(authored[:index])
            )
            if not prefix_is_pure:
                all_checked = False
                continue
            if _group_key_membership_claim(
                    promise, items_name, key_name, spec.source_kind, spec.field, spec.key_type):
                if not any(existing.line is promise.line for existing in self.results):
                    self.results.append(ProofResult(
                        "holds", promise.line,
                        f"Every item in this group has the same {spec.field} as the group's key.",
                        is_top_level=self.in_top_level,
                    ))
                continue
            if not _group_nonempty_claim(promise, items_name, spec.source_kind):
                all_checked = False
                continue
            proof_states = []
            for state in states:
                checked_state = state.copy()
                length_id = checked_state.fresh_var(
                    "rat", "number", "the number of items in this group", source="group_partition", whole=True,
                )
                length = LinTerm.var(length_id)
                checked_state.add_lin(length, ">=", Fraction(1))
                checked_state.env[items_name] = self._alloc_coll(
                    checked_state, CollInfo("list", f"list of {spec.source_kind}", length),
                )
                checked_state.var_types[items_name] = f"list of {spec.source_kind}"
                proof_states.append(checked_state)
            result = self._check_cond_holds(
                promise.cond, proof_states, promise.line,
                lambda *_: "This group contains at least one source item.",
                teach="promise_broken",
            )
            if result.status == "holds":
                if not any(existing.line is promise.line for existing in self.results):
                    self.results.append(result)
            else:
                all_checked = False
                if not any(existing.line is promise.line for existing in self.results):
                    self.results.append(result)
        return checked and all_checked

    def _group_size_conservation_update(self, step, states=()):
        verified = getattr(self, "_group_loop_facts", {}).get(id(step))
        if verified is None or step.kind != "each":
            return None
        spec, authored = verified
        if self.compiler.reaction_effects or self.has_settled_or_keeps:
            return None
        updates = [item for item in authored
                   if isinstance(item, SAssign) and item.target_kind == "var"]
        if len(updates) != 1:
            return None
        update = updates[0]
        for index, item in enumerate(authored):
            if item is update or isinstance(item, SPromise):
                continue
            if not self._group_trailing_step_is_pure(item, spec, authored[:index], states):
                return None
        if update.target_kind != "var":
            return None
        expression = update.expr
        if (not isinstance(expression, SBin) or expression.op != "+" or expression.type_ != "number"
                or not isinstance(expression.left, SVar)
                or expression.left.slot != update.target or expression.left.type_ != "number"
                or not isinstance(expression.right, SCollLen)
                or not isinstance(expression.right.target, SVar)):
            return None
        items_name = spec.generated_names[5]
        items = expression.right.target
        if (items.slot != items_name or items.name != items_name
                or items.type_ != f"list of {spec.source_kind}"):
            return None
        if update.target in spec.generated_names:
            return None
        return update.target, spec.generated_names[0], spec.source_kind, update

    def _group_size_conservation_value(self, step, state):
        update = self._group_size_conservation_update(step, [state])
        if update is None:
            return None
        target, values_name, source_kind, _ = update
        previous = state.env.get(target)
        values = state.env.get(values_name)
        if (not isinstance(previous, tuple) or len(previous) != 2 or previous[0] != "rat"
                or not isinstance(previous[1], LinTerm)
                or not isinstance(values, tuple) or len(values) != 2 or values[0] != "coll"):
            return None
        collection = state.colls.get(values[1])
        if (collection is None or collection.kind != "list"
                or collection.type_ != f"list of {source_kind}"
                or not isinstance(collection.len_term, LinTerm)):
            return None
        return target, ("rat", previous[1] + collection.len_term)

    def _group_trailing_step_is_pure(self, step, spec, prior_steps, states):
        allowed = (
            SConst, SVar, SField, SBin, SNeg, SAbs, SMinMax, SCmp, SBool,
            SNot, SIsNone, SIsKind, SIsWhole, SCollLen, SInColl, SMapGet,
            SStrLen, SStrTrim, SStrConcat,
            SListLit, SSetLit, SMapLit,
        )

        def pure(expression):
            if expression is None or isinstance(expression, (str, bytes, int, float, bool, Fraction)):
                return True
            if isinstance(expression, (tuple, list)):
                return all(pure(item) for item in expression)
            if not isinstance(expression, allowed):
                return False
            if isinstance(expression, SBin) and expression.op not in ("+", "-", "*"):
                return False
            return all(pure(getattr(expression, field.name))
                       for field in dataclass_fields(expression))

        if isinstance(step, SNoop):
            return all(pure(expression) for expression in step.exprs)
        if not isinstance(step, SAssign) or step.target_kind != "var":
            return False
        if step.target in spec.generated_names or step.target in self.compiler.globals.names:
            return False
        if any(isinstance(previous, SAssign) and previous.target == step.target for previous in prior_steps):
            return False
        if any(step.target in state.env for state in states):
            return False
        return pure(step.expr)

    def _prove_part(self, what, name, line, roots, work):
        """Prove one part of the program, unless an earlier run already proved the same thing."""
        if self.profile is not None:
            with self.profile.part(what, name, line):
                work()
        elif self.repeats is None:
            work()
        else:
            self.repeats.prove(self, what, name, line, roots, work)

    def _verify_top_level(self, top_steps):
        self.in_top_level = True
        self.active_proc = None
        self._group_loop_facts = self._verify_group_loop_promises(top_steps)
        st = PathState()
        self._preload_world(st)
        st.perspective_complete = True
        try:
            if getattr(self.compiler, "ui_promises", ()):
                self._verify_ui_turns(top_steps, st)
            else:
                self._exec_steps(top_steps, [st])
        except _CantTell as cant:
            if self.check_rules:
                self._mark_rules_unknown_after(top_steps)
            if self._contains_obligation(top_steps):
                self.results.append(ProofResult(
                    "unknown", cant.line,
                    f"I can't tell whether every promise holds: {cant.reason}.",
                    teach="promise_unknown",
                    is_top_level=True,
                ))
        self.in_top_level = False

    def _verify_examples(self, top_steps, blocks):
        results, checked, broken = len(self.results), dict(self.rule_checked), dict(self.rule_broken)
        self.in_top_level, self.active_proc = True, None
        from ._examples import beginnings
        reached = {}

        def started(before):
            key = tuple(id(step) for step in before)
            if key not in reached:
                st = PathState()
                self._preload_world(st)
                st.perspective_complete = True
                found = len(self.results)
                try:
                    reached[key] = self._exec_steps(before, [st])
                except _CantTell:
                    reached[key] = [st]
                del self.results[found:]
            return reached[key]

        for block, steps in blocks:
            try:
                states = [state.copy() for before in beginnings(self.compiler, block, top_steps)
                          for state in started(before)]
                for part in block.parts:
                    states = self._bind_case(states, part.slot, part.type, part.name)
                self._exec_steps(steps, states)
            except _CantTell as cant:
                if self._contains_obligation(steps):
                    self.results.append(ProofResult(
                        "unknown", cant.line or block.line,
                        f"I can't tell whether every promise holds: {cant.reason}.", teach="promise_unknown"))
        found = [result for result in self.results[results:] if result.status != "holds"
                 and (result.rule_text is None or result.rule_text in self.compiler.provably_rule_texts)]
        for result in found:
            result.is_top_level = False
        self.results[results:] = found
        self.rule_checked.clear()
        self.rule_checked.update(checked)
        self.rule_broken.clear()
        self.rule_broken.update(broken)
        self.in_top_level = False

    def _bind_case(self, states, slot, type_, name):
        bound = []
        for state in states:
            if type_ not in self.compiler.kinds:
                state.env[slot] = self._make_unknown_for_type(state, type_, name, source="role")
                bound.append(state)
                continue
            for tid, kind in list(state.thing_kinds.items()):
                if self._is_subkind(kind, type_):
                    alias = state.copy()
                    alias.env[slot] = ("thing", tid)
                    bound.append(alias)
            tid = f"case:{name}"
            state.thing_kinds[tid], state.thing_labels[tid] = type_, name
            state.env[slot] = ("thing", tid)
            bound.append(state)
        return self._dedup_states(bound)

    def _verify_program_inner(self, top_steps):
        self._prove_part("top level", None, None, top_steps, lambda: self._verify_top_level(top_steps))
        blocks = [(block, (SNoop(exprs=tuple(part.sym for part in block.parts if part.sym is not None)),
                           *(getattr(step, "sym", None) for step in block.steps)))
                  for block in self.compiler.examples if not block.line.library]
        if blocks:
            from ._examples import beginnings
            self._prove_part("examples", None, None,
                             [top_steps, *((beginnings(self.compiler, block, top_steps), steps) for block, steps in blocks)],
                             lambda: self._verify_examples(top_steps, blocks))
        self.in_top_level = False
        seen_procs = set()
        for _, proc in self.compiler.procs.every():
            for shape in proc.shapes:
                if id(shape) not in seen_procs and shape.unit is not None and not shape.line.library:
                    seen_procs.add(id(shape))
                    self._prove_part("verb", shape.verb, shape.line, shape, lambda shape=shape: self.verify_procedure(shape))
        for _, w in self.compiler.workouts.every():
            if w.unit is not None and not w.line.library:
                self._prove_part("value", w.name, w.line, w, lambda w=w: self.verify_workout(w))
        for reaction in getattr(self.compiler, "reactions_sym", ()):
            line = reaction[2]
            self._prove_part("reaction", line.text.strip().rstrip(":") if line is not None else None, line, reaction,
                             lambda reaction=reaction: self._verify_reaction(*reaction))
        self._prove_part("reactions", None, None,
                         [getattr(self.compiler, name, ()) for name in ("settled_sym", "keepers_sym")], self._verify_keeps)
        for pname, cname, member, impl, role_map, impl_line in getattr(self.compiler, "contract_verifications", ()):
            if getattr(impl, "sym_body", None):
                self.verify_procedure(impl) if hasattr(impl, "verb") else self.verify_workout(impl)
            cres = self.verify_contract_member(pname, cname, member, impl, role_map, impl_line)
            for r in cres:
                self.results.append(r)
        for (_, _), (_, _, rule_line, rule_text) in getattr(self.compiler, "no_opinion_establish_rules", {}).items():
            self.results.append(ProofResult("holds", rule_line, f"Verified: {rule_text.rstrip('.')}.", is_top_level=True))
        return self.results

    def _verify_ui_turns(self, top_steps, initial_state):
        from ._ui_proof import implication

        states = [initial_state]
        promises = tuple(getattr(self.compiler, "ui_promises", ()))
        reached = {id(promise): False for promise in promises}
        active = {id(promise): False for promise in promises}
        last_result = {}
        created = set()
        initially_known = set(initial_state.thing_kinds)
        for step in top_steps:
            try:
                states = self._exec_steps((step,), states)
            except _CantTell as cant:
                for promise in promises:
                    self.results.append(ProofResult(
                        "unknown", promise.line,
                        f"I can't tell whether every promised UI state holds: {cant.reason}.",
                        teach="promise_unknown", is_top_level=True,
                    ))
                return
            if not states:
                break
            if isinstance(step, SCreate) and step.thing_key is not None:
                created.add(step.thing_key)
            created.update(
                tid for state in states for tid in state.thing_kinds if tid not in initially_known
            )
            states = self._settle_ui_keeps(states, getattr(step, "line", None), promises, created)
            if states is None:
                return
            for promise in promises:
                current_number = getattr(getattr(step, "line", None), "number", -1)
                if current_number >= getattr(promise.line, "number", 0):
                    active[id(promise)] = True
                if not active[id(promise)]:
                    continue
                live = [state for state in states
                        if self._ui_target_exists(state, promise.target, promise.kind, created)]
                if not live:
                    continue
                reached[id(promise)] = True
                target = SAdj(promise.target, promise.adjective, promise.kind)
                claim = implication(promise.condition, target)
                result = self._check_cond_holds(
                    claim, live, promise.line,
                    lambda state, model, ce, ans, extra, vids, claim=claim:
                        self._describe_failure(state, model, claim),
                    teach="promise_broken",
                )
                if result.status == "fails":
                    result.message = promise.failure_message
                    result.hint = None
                    result.teach = "promise_broken"
                elif result.status == "unknown":
                    result.message = f"I can't tell whether this UI promise holds in every settled state: {result.message}"
                    result.teach = "promise_unknown"
                if result.status != "holds":
                    self.results.append(result)
                    return
                last_result[id(promise)] = result
        for promise in promises:
            if not reached[id(promise)]:
                self.results.append(ProofResult(
                    "unknown", promise.line,
                    "I can't tell whether this UI promise is reached in a settled state.",
                    teach="promise_unknown", is_top_level=True,
                ))
            else:
                result = last_result[id(promise)]
                result.message = "holds"
                self.results.append(result)

    def _ui_target_exists(self, state, target, kind, created):
        try:
            branches = self._eval_expr_branches(target, state)
        except _CantTell:
            return True
        for _, value in branches:
            if not (isinstance(value, tuple) and value[0] == "thing"):
                continue
            tid = value[1]
            found_kind = state.thing_kinds.get(tid)
            if (tid in created and found_kind is not None
                    and (self._is_subkind(found_kind, kind) or self._is_subkind(kind, found_kind))):
                return True
        return False

    def _settle_ui_keeps(self, states, current_line, promises, created):
        from ._ui_proof import relax_reaction_unknowns
        rules = getattr(self.compiler, "ui_keep_rules", ())
        if not rules:
            return states
        if current_line is None:
            return states
        out = states
        for target_key, kind, adjective, condition, line in rules:
            if line is not None and getattr(current_line, "number", -1) < getattr(line, "number", 0):
                continue
            next_states = []
            for state in out:
                if target_key is None:
                    targets = tuple(
                        tid for tid, found_kind in state.thing_kinds.items()
                        if tid in created and self._is_subkind(found_kind, kind)
                    )
                else:
                    targets = (target_key,) if target_key in created and target_key in state.thing_kinds else ()
                if not targets:
                    next_states.append(state)
                    continue
                if condition is None:
                    reason = "the kept condition has no symbolic form"
                    for promise in promises:
                        self.results.append(ProofResult(
                            "unknown", promise.line,
                            f"I can't tell whether every promised UI state holds: {reason}.",
                            teach="promise_unknown", is_top_level=True,
                        ))
                    return None
                try:
                    known = relax_reaction_unknowns(self, state)
                    branches = (
                        (True, self._split_cond(condition, True, known.copy())),
                        (False, self._split_cond(condition, False, known.copy())),
                    )
                except _CantTell as cant:
                    for promise in promises:
                        self.results.append(ProofResult(
                            "unknown", promise.line,
                            f"I can't tell whether every promised UI state holds: {cant.reason}.",
                            teach="promise_unknown", is_top_level=True,
                        ))
                    return None
                for truth, branch_states in branches:
                    for branch in branch_states:
                        for target in targets:
                            branch.adjs[(target, adjective)] = ("lit", truth)
                        next_states.append(branch)
            out = self._dedup_states(next_states)
        return out
