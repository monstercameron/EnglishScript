"""Compile independent For-each loops to work-out-in-parallel, apply-in-order C11."""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction

from ..compiler import base, is_list, is_opt, is_set, item_type, set_item_type
from ..prover import (
    SAbs,
    SAdj,
    SAssign,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCmp,
    SCond,
    SConst,
    SField,
    SIf,
    SIsWhole,
    SLoop,
    SLoopCtrl,
    SMinMax,
    SNeg,
    SNoop,
    SNot,
    SPromise,
    SReturn,
    SRound,
    SSeq,
    SVar,
    SWhether,
    SWorkout,
    detail_of,
)


_NUM_TYPES = frozenset({"number", "money", "percent"})
_BOOL_TYPES = frozenset({"yes or no", "truth"})
_I64_MAX = (1 << 63) - 1
_U32_MAX = (1 << 32) - 1


def _kind_tag(type_name) -> str | None:
    if type_name is None or is_opt(type_name):
        return None
    plain = base(type_name)
    if plain in _NUM_TYPES:
        return "num"
    if plain in _BOOL_TYPES:
        return "bool"
    return None


def _flat_steps(steps):
    out = []
    for st in steps:
        if st is None:
            return None
        if type(st) is SSeq:
            sub = _flat_steps(st.steps)
            if sub is None:
                return None
            out.extend(sub)
        else:
            out.append(st)
    return out


def _expr_uses_var(expr, target_slot) -> bool:
    if expr is None:
        return True
    if isinstance(expr, SVar):
        return expr.slot == target_slot
    if isinstance(expr, SConst):
        return False
    if isinstance(expr, (SField, SAdj)):
        return _expr_uses_var(expr.target, target_slot)
    if isinstance(expr, (SNeg, SAbs, SNot, SRound)):
        return _expr_uses_var(expr.inner, target_slot)
    if isinstance(expr, SIsWhole):
        return _expr_uses_var(expr.target, target_slot)
    if isinstance(expr, SWhether):
        return _expr_uses_var(expr.cond, target_slot)
    if isinstance(expr, (SBin, SCmp, SMinMax)):
        return _expr_uses_var(expr.left, target_slot) or _expr_uses_var(expr.right, target_slot)
    if isinstance(expr, SBetween):
        return (
            _expr_uses_var(expr.val, target_slot)
            or _expr_uses_var(expr.lo, target_slot)
            or _expr_uses_var(expr.hi, target_slot)
        )
    if isinstance(expr, SBool):
        return any(_expr_uses_var(p, target_slot) for p in expr.parts)
    if isinstance(expr, SCond):
        return (
            _expr_uses_var(expr.cond, target_slot)
            or _expr_uses_var(expr.then_expr, target_slot)
            or _expr_uses_var(expr.else_expr, target_slot)
        )
    if isinstance(expr, SWorkout):
        return any(_expr_uses_var(a, target_slot) for a in expr.args)
    return True


def _rule_expr_is_self_local(expr, self_slots: set, kind) -> bool:
    if expr is None:
        return False
    if isinstance(expr, SConst):
        return True
    if isinstance(expr, SField):
        if not isinstance(expr.target, SVar) or expr.target.slot not in self_slots:
            return False
        return expr.prop in kind.fields
    if isinstance(expr, SAdj):
        if not isinstance(expr.target, SVar) or expr.target.slot not in self_slots:
            return False
        adj = kind.adjectives.get(expr.adj)
        return adj is not None and adj.stored and not adj.roles
    if isinstance(expr, (SNeg, SAbs, SNot, SRound)):
        return _rule_expr_is_self_local(expr.inner, self_slots, kind)
    if isinstance(expr, SIsWhole):
        return _rule_expr_is_self_local(expr.target, self_slots, kind)
    if isinstance(expr, SWhether):
        return _rule_expr_is_self_local(expr.cond, self_slots, kind)
    if isinstance(expr, (SBin, SCmp, SMinMax)):
        return (
            _rule_expr_is_self_local(expr.left, self_slots, kind)
            and _rule_expr_is_self_local(expr.right, self_slots, kind)
        )
    if isinstance(expr, SBetween):
        return (
            _rule_expr_is_self_local(expr.val, self_slots, kind)
            and _rule_expr_is_self_local(expr.lo, self_slots, kind)
            and _rule_expr_is_self_local(expr.hi, self_slots, kind)
        )
    if isinstance(expr, SBool):
        return bool(expr.parts) and all(_rule_expr_is_self_local(p, self_slots, kind) for p in expr.parts)
    if isinstance(expr, SCond):
        return (
            _rule_expr_is_self_local(expr.cond, self_slots, kind)
            and _rule_expr_is_self_local(expr.then_expr, self_slots, kind)
            and _rule_expr_is_self_local(expr.else_expr, self_slots, kind)
        )
    return False


def _collect_stated_rules(steps, out: list):
    if not steps:
        return
    for st in steps:
        sym = getattr(st, "sym", st)
        if sym is None:
            continue
        if type(sym) is SSeq:
            _collect_stated_rules(sym.steps, out)
        elif type(sym) is SNoop:
            d = detail_of(sym)
            if d.get("sentence") == "rule" and d.get("rule") is not None:
                out.append(d["rule"])
        elif isinstance(sym, SIf):
            for _, b in sym.branches:
                _collect_stated_rules(b, out)
            _collect_stated_rules(sym.else_steps, out)
        elif isinstance(sym, SLoop):
            _collect_stated_rules(sym.body, out)


def _check_kind_rules(generator, item_kind_name: str) -> tuple[bool, bool]:
    compiler = generator.compiler
    stated = []
    _collect_stated_rules(generator.program.steps, stated)
    for proc in getattr(compiler, "procs", {}).values():
        if getattr(proc, "sym_body", None):
            _collect_stated_rules(proc.sym_body, stated)
    seen_rules = {}
    relevant_ancestors = set()
    for kind in generator.kinds:
        ancs = compiler.ancestors(kind.name)
        if item_kind_name in ancs:
            relevant_ancestors.update(ancs)
            for anc in ancs:
                ak = compiler.kinds.get(anc)
                if ak is None:
                    continue
                for rule in getattr(ak, "rules", ()):
                    seen_rules[id(rule)] = (rule, kind)
    for rule in stated:
        if getattr(rule, "owner_kind", None) in relevant_ancestors:
            okind = compiler.kinds.get(rule.owner_kind)
            if okind is not None:
                seen_rules[id(rule)] = (rule, okind)
    for _, _, rule in generator.rules:
        if getattr(rule, "owner_kind", None) in relevant_ancestors:
            okind = compiler.kinds.get(rule.owner_kind)
            if okind is not None:
                seen_rules[id(rule)] = (rule, okind)
    for rule, kind in seen_rules.values():
        sym = rule.sym if rule.sym is not None else getattr(rule, "unless_nothing", None)
        if sym is None:
            return (False, True)
        self_slots = {rule.owner_kind, kind.name}
        if not _rule_expr_is_self_local(sym, self_slots, kind):
            return (False, True)
    return (True, bool(seen_rules))


@dataclass
class _LoopPlan:
    item_slot: object
    item_kind_name: str
    item_kind: object
    group: object
    pos_slot: object
    has_rules: bool
    read_fields: dict[str, str] = field(default_factory=dict)
    written_fields: dict[str, str] = field(default_factory=dict)
    uses_marks: bool = False
    read_outers: dict[object, str] = field(default_factory=dict)
    acc_outers: dict[object, object] = field(default_factory=dict)
    local_vars: dict[object, str] = field(default_factory=dict)
    workouts: list = field(default_factory=list)
    workout_ids: set[int] = field(default_factory=set)
    workout_costs: dict[int, int] = field(default_factory=dict)
    body_cost: int = 1


class _Analyzer:
    def __init__(self, generator, plan: _LoopPlan, outer_loop_id):
        self.generator = generator
        self.compiler = generator.compiler
        self.plan = plan
        self.outer_loop_id = outer_loop_id
        self._active_workouts: set[int] = set()

    def _outer_var_kind(self, slot) -> str | None:
        if slot in self.generator.now.names:
            return None
        binding = self.compiler.globals.names.get(slot)
        if binding is None:
            return None
        return _kind_tag(getattr(binding, "type", None))

    def _resolve_outer_slot(self, slot, fallback_type=None) -> str | None:
        if slot in self.generator.now.names:
            return _kind_tag(fallback_type)
        if slot in self.compiler.globals.names:
            b = self.compiler.globals.names[slot]
            return _kind_tag(getattr(b, "type", None) or fallback_type)
        return None

    def check_expr(self, expr, locals_map: dict, allow_item: bool) -> tuple[str | None, int]:
        if expr is None:
            return (None, 0)
        if isinstance(expr, SConst):
            if isinstance(expr.value, bool):
                return ("bool", 1)
            if isinstance(expr.value, (int, Fraction)):
                frac = Fraction(expr.value)
                if abs(frac.numerator) > _I64_MAX or frac.denominator > _U32_MAX:
                    return (None, 0)
                return ("num", 1)
            return (None, 0)
        if isinstance(expr, SVar):
            slot = expr.slot
            if allow_item and slot == self.plan.item_slot:
                return (None, 0)
            if allow_item and self.plan.pos_slot is not None and slot == self.plan.pos_slot:
                return ("num", 1)
            if slot in locals_map:
                return (locals_map[slot], 1)
            if slot in self.plan.acc_outers:
                return (None, 0)
            k = self._resolve_outer_slot(slot, getattr(expr, "type_", None))
            if k is None:
                return (None, 0)
            prev = self.plan.read_outers.get(slot)
            if prev is not None and prev != k:
                return (None, 0)
            self.plan.read_outers[slot] = k
            return (k, 1)
        if isinstance(expr, SField):
            if not allow_item or not isinstance(expr.target, SVar) or expr.target.slot != self.plan.item_slot:
                return (None, 0)
            if expr.prop not in self.plan.item_kind.fields:
                return (None, 0)
            ftype = self.plan.item_kind.fields[expr.prop]
            k = _kind_tag(ftype)
            if k is None:
                return (None, 0)
            self.plan.read_fields[expr.prop] = k
            return (k, 1)
        if isinstance(expr, SAdj):
            if not allow_item or not isinstance(expr.target, SVar) or expr.target.slot != self.plan.item_slot:
                return (None, 0)
            adj = self.plan.item_kind.adjectives.get(expr.adj)
            if adj is None or not adj.stored or adj.roles:
                return (None, 0)
            if adj.mark not in self.generator.marks:
                return (None, 0)
            self.plan.uses_marks = True
            return ("bool", 1)
        if isinstance(expr, (SNeg, SAbs)):
            k, c = self.check_expr(expr.inner, locals_map, allow_item)
            return ("num", c + 1) if k == "num" else (None, 0)
        if isinstance(expr, SRound):
            if expr.how not in ("nearest", "up", "down"):
                return (None, 0)
            k, c = self.check_expr(expr.inner, locals_map, allow_item)
            return ("num", c + 6) if k == "num" else (None, 0)
        if isinstance(expr, SIsWhole):
            k, c = self.check_expr(expr.target, locals_map, allow_item)
            return ("bool", c + 1) if k == "num" else (None, 0)
        if isinstance(expr, SNot):
            k, c = self.check_expr(expr.inner, locals_map, allow_item)
            return ("bool", c + 1) if k == "bool" else (None, 0)
        if isinstance(expr, SWhether):
            k, c = self.check_expr(expr.cond, locals_map, allow_item)
            return ("bool", c) if k == "bool" else (None, 0)
        if isinstance(expr, SBin):
            if expr.op not in ("+", "-", "*", "/", "%"):
                return (None, 0)
            if _kind_tag(getattr(expr, "type_", "number")) != "num":
                return (None, 0)
            kl, cl = self.check_expr(expr.left, locals_map, allow_item)
            kr, cr = self.check_expr(expr.right, locals_map, allow_item)
            if kl != "num" or kr != "num":
                return (None, 0)
            op_cost = 1 if expr.op in ("+", "-") else (2 if expr.op == "*" else 8)
            return ("num", cl + cr + op_cost)
        if isinstance(expr, SMinMax):
            if expr.op not in ("min", "max"):
                return (None, 0)
            kl, cl = self.check_expr(expr.left, locals_map, allow_item)
            kr, cr = self.check_expr(expr.right, locals_map, allow_item)
            if kl != "num" or kr != "num":
                return (None, 0)
            return ("num", cl + cr + 2)
        if isinstance(expr, SCmp):
            if expr.op not in ("==", "!=", "<", "<=", ">", ">="):
                return (None, 0)
            kl, cl = self.check_expr(expr.left, locals_map, allow_item)
            kr, cr = self.check_expr(expr.right, locals_map, allow_item)
            if kl is None or kr is None or kl != kr:
                return (None, 0)
            if expr.op not in ("==", "!=") and kl != "num":
                return (None, 0)
            return ("bool", cl + cr + 2)
        if isinstance(expr, SBetween):
            kv, cv = self.check_expr(expr.val, locals_map, allow_item)
            kl, cl = self.check_expr(expr.lo, locals_map, allow_item)
            kh, ch = self.check_expr(expr.hi, locals_map, allow_item)
            if kv != "num" or kl != "num" or kh != "num":
                return (None, 0)
            return ("bool", cv + cl + ch + 3)
        if isinstance(expr, SBool):
            if expr.op not in ("and", "or") or not expr.parts:
                return (None, 0)
            total = 0
            for p in expr.parts:
                kp, cp = self.check_expr(p, locals_map, allow_item)
                if kp != "bool":
                    return (None, 0)
                total += cp
            return ("bool", total + len(expr.parts))
        if isinstance(expr, SCond):
            kc, cc = self.check_expr(expr.cond, locals_map, allow_item)
            kt, ct = self.check_expr(expr.then_expr, locals_map, allow_item)
            ke, ce = self.check_expr(expr.else_expr, locals_map, allow_item)
            if kc != "bool" or kt is None or kt != ke:
                return (None, 0)
            return (kt, cc + max(ct, ce) + 1)
        if isinstance(expr, SWorkout):
            workout = expr.workout
            ret_k = self._check_workout(workout)
            if ret_k is None or len(expr.args) != len(workout.params):
                return (None, 0)
            arg_cost = 0
            for arg, param in zip(expr.args, workout.params):
                ak, ac = self.check_expr(arg, locals_map, allow_item)
                pk = _kind_tag(param.type)
                if ak is None or ak != pk:
                    return (None, 0)
                arg_cost += ac
            return (ret_k, arg_cost + 4 + self.plan.workout_costs.get(id(workout), 4))
        return (None, 0)

    def _check_workout(self, workout) -> str | None:
        wid = id(workout)
        ret_k = _kind_tag(getattr(workout, "type", None))
        if ret_k is None:
            return None
        if wid in self.plan.workout_ids:
            return ret_k
        if wid in self._active_workouts:
            return None
        if workout.body is None or not workout.sym_body or getattr(workout.unit, "kind", None) == "library":
            return None
        for flag in ("spends_expr", "generator_type", "asks", "traced_for_explain"):
            if getattr(workout, flag, None):
                return None
        w_locals = {}
        for p in workout.params:
            pk = _kind_tag(p.type)
            if pk is None:
                return None
            w_locals[p.name] = pk
        self._active_workouts.add(wid)
        try:
            ok, cost = self._check_workout_steps(workout.sym_body, w_locals, ret_k, set())
            if not ok:
                return None
            self.plan.workout_ids.add(wid)
            self.plan.workouts.append(workout)
            self.plan.workout_costs[wid] = max(cost, 1)
            return ret_k
        finally:
            self._active_workouts.discard(wid)

    def _check_workout_steps(self, steps, locals_map: dict, ret_k: str, active_loops: set) -> tuple[bool, int]:
        flat = _flat_steps(steps)
        if flat is None:
            return (False, 0)
        total = 0
        for st in flat:
            if isinstance(st, SPromise):
                if st.assumptions:
                    return (False, 0)
                continue
            if isinstance(st, SReturn):
                if st.expr is None or st.is_stop:
                    return (False, 0)
                ek, ec = self.check_expr(st.expr, locals_map, allow_item=False)
                if ek != ret_k:
                    return (False, 0)
                total += ec + 1
                continue
            if isinstance(st, SAssign):
                if st.lifecycle_spec is not None or st.target_kind != "var":
                    return (False, 0)
                slot = st.target
                is_new = bool(st.name) or str(slot).startswith("\0inside:")
                ek, ec = self.check_expr(st.expr, locals_map, allow_item=False)
                if ek is None:
                    return (False, 0)
                if is_new:
                    prev = locals_map.get(slot)
                    if prev is not None and prev != ek:
                        return (False, 0)
                    locals_map[slot] = ek
                else:
                    if slot not in locals_map or locals_map[slot] != ek:
                        return (False, 0)
                total += ec + 1
                continue
            if isinstance(st, SIf):
                br_max = 0
                for cond, bsteps in st.branches:
                    ck, cc = self.check_expr(cond, locals_map, allow_item=False)
                    if ck != "bool":
                        return (False, 0)
                    bok, bc = self._check_workout_steps(bsteps, dict(locals_map), ret_k, active_loops)
                    if not bok:
                        return (False, 0)
                    br_max = max(br_max, cc + bc)
                eok, ec = self._check_workout_steps(st.else_steps, dict(locals_map), ret_k, active_loops)
                if not eok:
                    return (False, 0)
                total += 1 + max(br_max, ec)
                continue
            if isinstance(st, SLoop) and st.kind == "repeat" and st.count_expr is not None:
                ck, cc = self.check_expr(st.count_expr, locals_map, allow_item=False)
                if ck != "num":
                    return (False, 0)
                bok, bc = self._check_workout_steps(st.body, dict(locals_map), ret_k, active_loops | {st.loop_id})
                if not bok:
                    return (False, 0)
                mult = _repeat_cost_mult(st.count_expr)
                total += cc + bc * mult
                continue
            if isinstance(st, SLoopCtrl):
                if st.loop_id not in active_loops or st.kind not in ("stop", "skip"):
                    return (False, 0)
                continue
            return (False, 0)
        return (True, total)

    def _match_outer_acc(self, st, locals_map: dict):
        if isinstance(st, SAugAssign):
            if st.target_kind != "var" or st.op not in ("+", "-"):
                return None
            slot = st.target
            if slot in locals_map or slot == self.plan.item_slot or slot == self.plan.pos_slot:
                return None
            if self._resolve_outer_slot(slot, getattr(st, "val_type", None)) != "num":
                return None
            if _expr_uses_var(st.expr, slot):
                return None
            return (slot, st.op, st.expr)
        if isinstance(st, SAssign):
            if st.target_kind != "var" or st.name or st.lifecycle_spec is not None:
                return None
            slot = st.target
            if slot in locals_map or slot == self.plan.item_slot or slot == self.plan.pos_slot:
                return None
            if not isinstance(st.expr, SBin) or st.expr.op not in ("+", "-"):
                return None
            if self._resolve_outer_slot(slot, getattr(st, "val_type", None)) != "num":
                return None
            left, right = st.expr.left, st.expr.right
            if isinstance(left, SVar) and left.slot == slot and not _expr_uses_var(right, slot):
                return (slot, st.expr.op, right)
            if st.expr.op == "+" and isinstance(right, SVar) and right.slot == slot and not _expr_uses_var(left, slot):
                return (slot, "+", left)
        return None

    def check_body_steps(
        self,
        steps,
        locals_map: dict,
        active_loops: set,
        in_repeat: bool,
        written_on_path: list[str],
    ) -> tuple[bool, int, list[str]]:
        flat = _flat_steps(steps)
        if flat is None:
            return (False, 0, written_on_path)
        total = 0
        cur_written = list(written_on_path)
        for st in flat:
            if isinstance(st, SPromise):
                if st.assumptions:
                    return (False, 0, cur_written)
                continue
            acc_match = self._match_outer_acc(st, locals_map)
            if acc_match is not None:
                slot, _, delta_expr = acc_match
                if slot in self.plan.read_outers:
                    return (False, 0, cur_written)
                dk, dc = self.check_expr(delta_expr, locals_map, allow_item=True)
                if dk != "num":
                    return (False, 0, cur_written)
                self.plan.acc_outers.setdefault(slot, getattr(st, "line", None))
                total += dc + 1
                continue
            if isinstance(st, SAssign):
                if st.lifecycle_spec is not None:
                    return (False, 0, cur_written)
                if st.target_kind == "var":
                    slot = st.target
                    if slot == self.plan.item_slot or (self.plan.pos_slot is not None and slot == self.plan.pos_slot):
                        return (False, 0, cur_written)
                    is_new = bool(st.name) or str(slot).startswith("\0inside:")
                    ek, ec = self.check_expr(st.expr, locals_map, allow_item=True)
                    if ek is None:
                        return (False, 0, cur_written)
                    if is_new:
                        if slot in self.generator.now.names or slot in self.compiler.globals.names:
                            return (False, 0, cur_written)
                        prev = self.plan.local_vars.get(slot)
                        if prev is not None and prev != ek:
                            return (False, 0, cur_written)
                        self.plan.local_vars[slot] = ek
                        locals_map[slot] = ek
                    else:
                        if slot not in locals_map or locals_map[slot] != ek:
                            return (False, 0, cur_written)
                    total += ec + 1
                    continue
                if st.target_kind == "field":
                    if not isinstance(st.target, SVar) or st.target.slot != self.plan.item_slot:
                        return (False, 0, cur_written)
                    prop = st.prop
                    if prop not in self.plan.item_kind.fields or prop in self.plan.item_kind.permanent_fields:
                        return (False, 0, cur_written)
                    fk = _kind_tag(self.plan.item_kind.fields[prop])
                    if fk is None:
                        return (False, 0, cur_written)
                    ek, ec = self.check_expr(st.expr, locals_map, allow_item=True)
                    if ek != fk:
                        return (False, 0, cur_written)
                    if self.plan.has_rules:
                        if in_repeat:
                            return (False, 0, cur_written)
                        if prop in cur_written:
                            return (False, 0, cur_written)
                        if prop in self.plan.written_fields:
                            order = list(self.plan.written_fields)
                            pidx = order.index(prop)
                            if any(order.index(w) > pidx for w in cur_written if w in order):
                                return (False, 0, cur_written)
                        cur_written.append(prop)
                    self.plan.read_fields.setdefault(prop, fk)
                    self.plan.written_fields[prop] = fk
                    total += ec + 1
                    continue
                return (False, 0, cur_written)
            if isinstance(st, SIf):
                br_max = 0
                merged_written = list(cur_written)
                for cond, bsteps in st.branches:
                    ck, cc = self.check_expr(cond, locals_map, allow_item=True)
                    if ck != "bool":
                        return (False, 0, cur_written)
                    bok, bc, bw = self.check_body_steps(bsteps, dict(locals_map), active_loops, in_repeat, list(cur_written))
                    if not bok:
                        return (False, 0, cur_written)
                    br_max = max(br_max, cc + bc)
                    for w in bw:
                        if w not in merged_written:
                            merged_written.append(w)
                eok, ec, ew = self.check_body_steps(st.else_steps, dict(locals_map), active_loops, in_repeat, list(cur_written))
                if not eok:
                    return (False, 0, cur_written)
                for w in ew:
                    if w not in merged_written:
                        merged_written.append(w)
                cur_written = merged_written
                total += 1 + max(br_max, ec)
                continue
            if isinstance(st, SLoop) and st.kind == "repeat" and st.count_expr is not None:
                ck, cc = self.check_expr(st.count_expr, locals_map, allow_item=True)
                if ck != "num":
                    return (False, 0, cur_written)
                bok, bc, bw = self.check_body_steps(
                    st.body,
                    dict(locals_map),
                    active_loops | {st.loop_id},
                    True,
                    list(cur_written),
                )
                if not bok:
                    return (False, 0, cur_written)
                cur_written = bw
                total += cc + bc * _repeat_cost_mult(st.count_expr)
                continue
            if isinstance(st, SLoopCtrl):
                if st.loop_id not in active_loops or st.kind not in ("stop", "skip"):
                    return (False, 0, cur_written)
                continue
            return (False, 0, cur_written)
        return (True, total, cur_written)


def _repeat_cost_mult(count_expr) -> int:
    if isinstance(count_expr, SConst) and isinstance(count_expr.value, (int, Fraction)):
        f = Fraction(count_expr.value)
        if f.denominator == 1 and f.numerator >= 0:
            return max(1, min(int(f.numerator), 10000))
    return 16


class _PureCEmitter:
    def __init__(self, generator, plan: _LoopPlan, ctx_name: str, workout_names: dict[int, str], fail_stmt: str, var_types: dict):
        self.generator = generator
        self.plan = plan
        self.ctx_name = ctx_name
        self.workout_names = workout_names
        self.fail_stmt = fail_stmt
        self.var_types = var_types
        self.tmp = 0
        self.lines: list[str] = []
        self.depth = 1

    def fresh(self, prefix="t") -> str:
        self.tmp += 1
        return f"p_{prefix}_{self.tmp}"

    def put(self, text: str):
        self.lines.append("    " * self.depth + text)

    def _c_type(self, tag: str) -> str:
        return "es_frac_t" if tag == "num" else "bool"

    def emit_expr(self, expr, var_map: dict, allow_item: bool) -> str:
        if isinstance(expr, SConst):
            if isinstance(expr.value, bool):
                return "true" if expr.value else "false"
            frac = Fraction(expr.value)
            return f"((es_frac_t){{INT64_C({frac.numerator}), {frac.denominator}u}})"
        if isinstance(expr, SVar):
            slot = expr.slot
            if allow_item and self.plan.pos_slot is not None and slot == self.plan.pos_slot:
                return "par_pos"
            if slot in var_map:
                return var_map[slot]
            return f"{self.ctx_name}->outer_{self._outer_idx(slot)}"
        if isinstance(expr, SField):
            return f"fld_{self._field_idx(expr.prop)}"
        if isinstance(expr, SAdj):
            adj = self.plan.item_kind.adjectives[expr.adj]
            bit = self.generator.marks[adj.mark]
            return f"((par_marks & (UINT64_C(1) << {bit})) != 0)"
        if isinstance(expr, SNeg):
            inner = self.emit_expr(expr.inner, var_map, allow_item)
            out = self.fresh("neg")
            self.put(f"es_frac_t {out};")
            self.put(f"if (!es_frac_neg({inner}, &{out})) {{ {self.fail_stmt} }}")
            return out
        if isinstance(expr, SAbs):
            inner = self.emit_expr(expr.inner, var_map, allow_item)
            out = self.fresh("abs")
            self.put(f"es_frac_t {out};")
            self.put(f"if (!es_frac_abs({inner}, &{out})) {{ {self.fail_stmt} }}")
            return out
        if isinstance(expr, SRound):
            inner = self.emit_expr(expr.inner, var_map, allow_item)
            how = {"nearest": "n", "up": "u", "down": "d"}[expr.how]
            out = self.fresh("rnd")
            self.put(f"es_frac_t {out};")
            self.put(f"if (!es_frac_round({inner}, '{how}', &{out})) {{ {self.fail_stmt} }}")
            return out
        if isinstance(expr, SIsWhole):
            inner = self.emit_expr(expr.target, var_map, allow_item)
            return f"es_frac_is_whole({inner})"
        if isinstance(expr, SNot):
            inner = self.emit_expr(expr.inner, var_map, allow_item)
            return f"(!({inner}))"
        if isinstance(expr, SWhether):
            return self.emit_expr(expr.cond, var_map, allow_item)
        if isinstance(expr, SBin):
            left = self.emit_expr(expr.left, var_map, allow_item)
            right = self.emit_expr(expr.right, var_map, allow_item)
            fn = {"+": "es_frac_add", "-": "es_frac_sub", "*": "es_frac_mul", "/": "es_frac_div", "%": "es_frac_rem"}[expr.op]
            out = self.fresh("bin")
            self.put(f"es_frac_t {out};")
            self.put(f"if (!{fn}({left}, {right}, &{out})) {{ {self.fail_stmt} }}")
            return out
        if isinstance(expr, SMinMax):
            left = self.emit_expr(expr.left, var_map, allow_item)
            right = self.emit_expr(expr.right, var_map, allow_item)
            out = self.fresh("mm")
            cmp_op = "<" if expr.op == "min" else ">"
            self.put(f"es_frac_t {out} = es_frac_cmp({right}, {left}) {cmp_op} 0 ? {right} : {left};")
            return out
        if isinstance(expr, SCmp):
            left = self.emit_expr(expr.left, var_map, allow_item)
            right = self.emit_expr(expr.right, var_map, allow_item)
            lk = self._expr_is_bool(expr.left, var_map, allow_item)
            if lk:
                return f"(({left}) {expr.op} ({right}))"
            return f"(es_frac_cmp({left}, {right}) {expr.op} 0)"
        if isinstance(expr, SBetween):
            val = self.emit_expr(expr.val, var_map, allow_item)
            lo = self.emit_expr(expr.lo, var_map, allow_item)
            out = self.fresh("btw")
            self.put(f"bool {out} = es_frac_cmp({val}, {lo}) >= 0;")
            self.put(f"if ({out}) {{")
            self.depth += 1
            hi = self.emit_expr(expr.hi, var_map, allow_item)
            self.put(f"{out} = es_frac_cmp({val}, {hi}) <= 0;")
            self.depth -= 1
            self.put("}")
            return out
        if isinstance(expr, SBool):
            out = self.fresh("bool")
            first = self.emit_expr(expr.parts[0], var_map, allow_item)
            self.put(f"bool {out} = {first};")
            guard = out if expr.op == "and" else f"!{out}"
            for part in expr.parts[1:]:
                self.put(f"if ({guard}) {{")
                self.depth += 1
                val = self.emit_expr(part, var_map, allow_item)
                self.put(f"{out} = {val};")
                self.depth -= 1
                self.put("}")
            return out
        if isinstance(expr, SCond):
            test = self.emit_expr(expr.cond, var_map, allow_item)
            is_b = self._expr_is_bool(expr.then_expr, var_map, allow_item)
            out = self.fresh("cond")
            self.put(f"{'bool' if is_b else 'es_frac_t'} {out};")
            self.put(f"if ({test}) {{")
            self.depth += 1
            tv = self.emit_expr(expr.then_expr, var_map, allow_item)
            self.put(f"{out} = {tv};")
            self.depth -= 1
            self.put("} else {")
            self.depth += 1
            ev = self.emit_expr(expr.else_expr, var_map, allow_item)
            self.put(f"{out} = {ev};")
            self.depth -= 1
            self.put("}")
            return out
        if isinstance(expr, SWorkout):
            wname = self.workout_names[id(expr.workout)]
            ret_k = _kind_tag(expr.workout.type)
            args = [self.emit_expr(a, var_map, allow_item) for a in expr.args]
            out = self.fresh("wk")
            self.put(f"{self._c_type(ret_k)} {out};")
            call_args = ", ".join([self.ctx_name, *args, f"&{out}"])
            self.put(f"if (!{wname}({call_args})) {{ {self.fail_stmt} }}")
            return out
        raise AssertionError(f"Unexpected pure expr: {type(expr).__name__}")

    def _outer_idx(self, slot) -> int:
        return list(self.plan.read_outers).index(slot)

    def _field_idx(self, prop: str) -> int:
        return list(self.plan.read_fields).index(prop)

    def _written_idx(self, prop: str) -> int:
        return list(self.plan.written_fields).index(prop)

    def _acc_idx(self, slot) -> int:
        return list(self.plan.acc_outers).index(slot)

    def _expr_is_bool(self, expr, var_map: dict, allow_item: bool) -> bool:
        if isinstance(expr, SConst):
            return isinstance(expr.value, bool)
        if isinstance(expr, SVar):
            slot = expr.slot
            if allow_item and self.plan.pos_slot is not None and slot == self.plan.pos_slot:
                return False
            if slot in var_map:
                if slot in self.var_types:
                    return self.var_types[slot] == "bool"
                return getattr(expr, "type_", None) in _BOOL_TYPES
            return self.plan.read_outers.get(slot) == "bool"
        if isinstance(expr, SField):
            return self.plan.read_fields.get(expr.prop) == "bool"
        if isinstance(expr, (SAdj, SCmp, SBetween, SBool, SNot, SWhether, SIsWhole)):
            return True
        if isinstance(expr, SCond):
            return self._expr_is_bool(expr.then_expr, var_map, allow_item)
        if isinstance(expr, SWorkout):
            return _kind_tag(expr.workout.type) == "bool"
        return False

    def emit_workout_steps(self, steps, var_map: dict, loop_labels: dict):
        for st in _flat_steps(steps):
            if isinstance(st, SPromise):
                continue
            if isinstance(st, SReturn):
                val = self.emit_expr(st.expr, var_map, allow_item=False)
                self.put(f"*par_out = {val};")
                self.put("return true;")
                continue
            if isinstance(st, SAssign):
                val = self.emit_expr(st.expr, var_map, allow_item=False)
                self.put(f"{var_map[st.target]} = {val};")
                continue
            if isinstance(st, SIf):
                self._emit_if(st, var_map, loop_labels, is_workout=True)
                continue
            if isinstance(st, SLoop):
                self._emit_repeat(st, var_map, loop_labels, is_workout=True)
                continue
            if isinstance(st, SLoopCtrl):
                lbl = loop_labels[st.loop_id]
                self.put(f"goto {'wskip' if st.kind == 'skip' else 'wstop'}_{lbl};")

    def emit_body_steps(self, steps, var_map: dict, loop_labels: dict, line):
        for st in _flat_steps(steps):
            st_line = getattr(st, "line", None) or line
            if isinstance(st, SPromise):
                continue
            if self._try_emit_acc(st, var_map):
                continue
            if isinstance(st, SAssign):
                if st.target_kind == "var":
                    val = self.emit_expr(st.expr, var_map, allow_item=True)
                    self.put(f"{var_map[st.target]} = {val};")
                elif st.target_kind == "field":
                    val = self.emit_expr(st.expr, var_map, allow_item=True)
                    fidx = self._field_idx(st.prop)
                    widx = self._written_idx(st.prop)
                    lid = self.generator.line_id(st_line)
                    self.put(f"fld_{fidx} = {val};")
                    self.put(f"wmask |= (UINT64_C(1) << {widx});")
                    self.put(f"wline_{widx} = {lid};")
                continue
            if isinstance(st, SIf):
                self._emit_if(st, var_map, loop_labels, is_workout=False, line=st_line)
                continue
            if isinstance(st, SLoop):
                self._emit_repeat(st, var_map, loop_labels, is_workout=False, line=st_line)
                continue
            if isinstance(st, SLoopCtrl):
                lbl = loop_labels[st.loop_id]
                self.put(f"goto {'pskip' if st.kind == 'skip' else 'pstop'}_{lbl};")

    def _try_emit_acc(self, st, var_map: dict) -> bool:
        if isinstance(st, SAugAssign) and st.target_kind == "var" and st.target in self.plan.acc_outers:
            aidx = self._acc_idx(st.target)
            dv = self.emit_expr(st.expr, var_map, allow_item=True)
            fn = "es_frac_add" if st.op == "+" else "es_frac_sub"
            self.put(f"if (!{fn}(acc_{aidx}, {dv}, &acc_{aidx})) {{ {self.fail_stmt} }}")
            return True
        if isinstance(st, SAssign) and st.target_kind == "var" and st.target in self.plan.acc_outers:
            aidx = self._acc_idx(st.target)
            left, right = st.expr.left, st.expr.right
            delta_expr = right if (isinstance(left, SVar) and left.slot == st.target) else left
            dv = self.emit_expr(delta_expr, var_map, allow_item=True)
            fn = "es_frac_add" if st.expr.op == "+" else "es_frac_sub"
            self.put(f"if (!{fn}(acc_{aidx}, {dv}, &acc_{aidx})) {{ {self.fail_stmt} }}")
            return True
        return False

    def _emit_if(self, st: SIf, var_map: dict, loop_labels: dict, is_workout: bool, line=None):
        branches = list(st.branches)
        def rec(idx):
            if idx >= len(branches):
                if is_workout:
                    self.emit_workout_steps(st.else_steps, var_map, loop_labels)
                else:
                    self.emit_body_steps(st.else_steps, var_map, loop_labels, line)
                return
            cond, body = branches[idx]
            cv = self.emit_expr(cond, var_map, allow_item=not is_workout)
            self.put(f"if ({cv}) {{")
            self.depth += 1
            if is_workout:
                self.emit_workout_steps(body, var_map, loop_labels)
            else:
                self.emit_body_steps(body, var_map, loop_labels, line)
            self.depth -= 1
            if idx + 1 < len(branches) or st.else_steps:
                self.put("} else {")
                self.depth += 1
                rec(idx + 1)
                self.depth -= 1
                self.put("}")
            else:
                self.put("}")
        rec(0)

    def _emit_repeat(self, st: SLoop, var_map: dict, loop_labels: dict, is_workout: bool, line=None):
        cv = self.emit_expr(st.count_expr, var_map, allow_item=not is_workout)
        cnt = self.fresh("repn")
        idx = self.fresh("repi")
        lbl = self.fresh("lbl")
        prefix = "w" if is_workout else "p"
        self.put(f"int64_t {cnt} = 0;")
        self.put(f"if (!es_frac_repeat_count({cv}, &{cnt})) {{ {self.fail_stmt} }}")
        self.put(f"for (int64_t {idx} = 0; {idx} < {cnt}; ++{idx}) {{")
        self.depth += 1
        next_labels = dict(loop_labels)
        next_labels[st.loop_id] = lbl
        if is_workout:
            self.emit_workout_steps(st.body, var_map, next_labels)
        else:
            self.emit_body_steps(st.body, var_map, next_labels, line)
        self.put(f"{prefix}skip_{lbl}: __attribute__((unused));")
        self.depth -= 1
        self.put("}")
        self.put(f"{prefix}stop_{lbl}: __attribute__((unused));")


def _collect_workout_locals(steps, out: dict, analyzer: _Analyzer):
    flat = _flat_steps(steps) or []
    for st in flat:
        if isinstance(st, SAssign) and st.target_kind == "var":
            if st.target not in out:
                ek, _ = analyzer.check_expr(st.expr, out, allow_item=False)
                if ek is not None:
                    out[st.target] = ek
        elif isinstance(st, SIf):
            for _, b in st.branches:
                _collect_workout_locals(b, out, analyzer)
            _collect_workout_locals(st.else_steps, out, analyzer)
        elif isinstance(st, SLoop):
            _collect_workout_locals(st.body, out, analyzer)


def parallel_loop(generator, step, line, source) -> bool:
    """Emit a parallel-compute, sequential-apply C11 loop when provably equivalent, else return False."""
    if not isinstance(step, SLoop) or step.kind != "each" or step.item_slot is None:
        return False
    detail = detail_of(step)
    if "group" not in detail or detail.get("limit") is not None or detail.get("limit_sym") is not None:
        return False
    group = detail["group"]
    pos_slot = detail.get("position")
    if group is not None:
        item_kind_name = group["kind"]
    else:
        if step.source is None:
            return False
        src_type = getattr(step.source, "type_", None)
        if not (is_list(src_type) or is_set(src_type)):
            return False
        elem_type = set_item_type(src_type) if is_set(src_type) else item_type(src_type)
        if is_opt(elem_type) or not generator.is_thing(elem_type):
            return False
        item_kind_name = base(elem_type)
    if item_kind_name not in generator.kind_ids:
        return False
    item_kind = generator.compiler.kinds.get(item_kind_name)
    if item_kind is None or item_kind.is_record or item_kind.kept:
        return False
    for flag in (
        "reaction_effects",
        "settled_effects",
        "settled_sym",
        "keeper_effects",
        "keepers_sym",
        "kept_things",
        "unique_rules",
    ):
        if getattr(generator.compiler, flag, None):
            return False

    rules_ok, has_rules = _check_kind_rules(generator, item_kind_name)
    if not rules_ok:
        return False

    plan = _LoopPlan(
        item_slot=step.item_slot,
        item_kind_name=item_kind_name,
        item_kind=item_kind,
        group=group,
        pos_slot=pos_slot,
        has_rules=has_rules,
    )
    analyzer = _Analyzer(generator, plan, step.loop_id)
    ok, body_cost, _ = analyzer.check_body_steps(step.body, {}, set(), False, [])
    if not ok:
        return False
    if not plan.written_fields and not plan.acc_outers:
        return False
    if set(plan.read_outers) & set(plan.acc_outers):
        return False
    if len(plan.written_fields) > 64:
        return False
    plan.body_cost = max(1, body_cost)

    for slot in plan.read_outers:
        if slot not in generator.now.names and slot not in generator.compiler.globals.names:
            return False
    for slot in plan.acc_outers:
        if slot not in generator.now.names and slot not in generator.compiler.globals.names:
            return False

    tag = generator.fresh("par")
    ctx_type = f"{tag}_ctx_t"
    body_fn = f"{tag}_body"

    read_fields_list = list(plan.read_fields.items())
    written_fields_list = list(plan.written_fields.items())
    read_outers_list = list(plan.read_outers.items())
    acc_outers_list = list(plan.acc_outers.items())
    local_vars_list = list(plan.local_vars.items())

    ctx_lines = [f"typedef struct {{"]
    ctx_lines.append("    size_t count;")
    for idx, (_, k) in enumerate(read_fields_list):
        ctx_lines.append(f"    const {'es_frac_t' if k == 'num' else 'bool'} *in_f_{idx};")
    if plan.uses_marks:
        ctx_lines.append("    const uint64_t *in_marks;")
    for idx, (_, k) in enumerate(read_outers_list):
        ctx_lines.append(f"    {'es_frac_t' if k == 'num' else 'bool'} outer_{idx};")
    for idx, (_, k) in enumerate(written_fields_list):
        ctx_lines.append(f"    {'es_frac_t' if k == 'num' else 'bool'} *res_f_{idx};")
        ctx_lines.append(f"    int *res_line_{idx};")
    if written_fields_list:
        ctx_lines.append("    uint64_t *res_mask;")
    for idx, _ in enumerate(acc_outers_list):
        ctx_lines.append(f"    es_frac_t *res_acc_{idx};")
    ctx_lines.append("    _Atomic int *any_fallback;")
    ctx_lines.append(f"}} {ctx_type};")
    generator.declarations.append("\n".join(ctx_lines))

    workout_names = {}
    for w_idx, workout in enumerate(plan.workouts):
        wname = f"{tag}_work_{w_idx}"
        workout_names[id(workout)] = wname
        ret_k = _kind_tag(workout.type)
        ret_c = "es_frac_t" if ret_k == "num" else "bool"
        param_decls = [f"const {ctx_type} *ctx"]
        w_var_map = {}
        w_types = {}
        for p_idx, p in enumerate(workout.params):
            pk = _kind_tag(p.type)
            pname = f"wp_{p_idx}"
            param_decls.append(f"{'es_frac_t' if pk == 'num' else 'bool'} {pname}")
            w_var_map[p.name] = pname
            w_types[p.name] = pk
        param_decls.append(f"{ret_c} *par_out")
        head = f"static bool {wname}({', '.join(param_decls)})"
        generator.declarations.append(head + ";")

        _collect_workout_locals(workout.sym_body, w_types, analyzer)
        emitter = _PureCEmitter(generator, plan, "ctx", workout_names, "return false;", w_types)
        loc_idx = 0
        for lslot, lk in w_types.items():
            if lslot not in w_var_map:
                cname = f"wl_{loc_idx}"
                loc_idx += 1
                w_var_map[lslot] = cname
                init = "{0, 1}" if lk == "num" else "false"
                emitter.put(f"{'es_frac_t' if lk == 'num' else 'bool'} {cname} = {init};")
        emitter.emit_workout_steps(workout.sym_body, w_var_map, {})
        emitter.put("return false;")
        generator.functions += [head + " {", *emitter.lines, "}", ""]

    body_head = f"static void {body_fn}(size_t start, size_t end, size_t worker_index, void *raw_ctx)"
    generator.declarations.append(body_head + ";")
    b_emit = _PureCEmitter(
        generator,
        plan,
        "ctx",
        workout_names,
        "atomic_store_explicit(ctx->any_fallback, 1, memory_order_relaxed); return;",
        plan.local_vars,
    )
    b_emit.put(f"const {ctx_type} *ctx = (const {ctx_type} *)raw_ctx;")
    b_emit.put("(void)worker_index;")
    b_emit.put("if (atomic_load_explicit(ctx->any_fallback, memory_order_relaxed)) return;")
    b_emit.put("for (size_t i = start; i < end; ++i) {")
    b_emit.depth += 1
    b_emit.put("if (atomic_load_explicit(ctx->any_fallback, memory_order_relaxed)) return;")
    if plan.pos_slot is not None:
        b_emit.put("es_frac_t par_pos = {(int64_t)(i + 1), 1u};")
    if plan.uses_marks:
        b_emit.put("uint64_t par_marks = ctx->in_marks[i];")
    for idx, (_, k) in enumerate(read_fields_list):
        b_emit.put(f"{'es_frac_t' if k == 'num' else 'bool'} fld_{idx} = ctx->in_f_{idx}[i];")
    if written_fields_list:
        b_emit.put("uint64_t wmask = 0;")
        for idx, _ in enumerate(written_fields_list):
            b_emit.put(f"int wline_{idx} = 0;")
    for idx, _ in enumerate(acc_outers_list):
        b_emit.put(f"es_frac_t acc_{idx} = {{0, 1u}};")
    b_var_map = {}
    for idx, (lslot, lk) in enumerate(local_vars_list):
        cname = f"loc_{idx}"
        b_var_map[lslot] = cname
        init = "{0, 1u}" if lk == "num" else "false"
        b_emit.put(f"{'es_frac_t' if lk == 'num' else 'bool'} {cname} = {init};")
    b_emit.emit_body_steps(step.body, b_var_map, {}, line)
    if written_fields_list:
        b_emit.put("ctx->res_mask[i] = wmask;")
        for widx, (prop, _) in enumerate(written_fields_list):
            fidx = list(plan.read_fields).index(prop)
            b_emit.put(f"ctx->res_f_{widx}[i] = fld_{fidx};")
            b_emit.put(f"ctx->res_line_{widx}[i] = wline_{widx};")
    for aidx, _ in enumerate(acc_outers_list):
        b_emit.put(f"ctx->res_acc_{aidx}[i] = acc_{aidx};")
    b_emit.depth -= 1
    b_emit.put("}")
    generator.functions += [body_head + " {", *b_emit.lines, "}", ""]

    done_var = f"{tag}_done"
    generator.put(f"bool {done_var} = false;")
    with generator.indented("{"):
        generator.put(f"size_t {tag}_raw_n = es_size({source});")
        generator.put(f"size_t {tag}_workers = es_pool_choose_workers({tag}_raw_n, {plan.body_cost}u);")
        with generator.indented(f"if ({tag}_workers > 1) {{"):
            generator.put(f"bool {tag}_ok = true;")
            generator.put(f"{ctx_type} {tag}_ctx = {{0}};")
            for idx, (oslot, okind) in enumerate(read_outers_list):
                oexpr = generator.place(oslot, line)
                if okind == "num":
                    generator.put(f"if ({oexpr}.tag != ES_NUMBER) {tag}_ok = false;")
                    generator.put(f"else {tag}_ctx.outer_{idx} = (es_frac_t){{{oexpr}.u.num, {oexpr}.den}};")
                else:
                    generator.put(f"if ({oexpr}.tag != ES_BOOL) {tag}_ok = false;")
                    generator.put(f"else {tag}_ctx.outer_{idx} = es_true({oexpr});")
            with generator.indented(f"if ({tag}_ok) {{"):
                sizes = [f"{tag}_raw_n * sizeof(esv) + 128"]
                if group is None:
                    sizes.append(f"{tag}_raw_n * sizeof(const void *) + 128")
                for _, k in read_fields_list:
                    sizes.append(f"{tag}_raw_n * sizeof({'es_frac_t' if k == 'num' else 'bool'}) + 128")
                if plan.uses_marks:
                    sizes.append(f"{tag}_raw_n * sizeof(uint64_t) + 128")
                for _, k in written_fields_list:
                    sizes.append(f"{tag}_raw_n * sizeof({'es_frac_t' if k == 'num' else 'bool'}) + 128")
                    sizes.append(f"{tag}_raw_n * sizeof(int) + 128")
                if written_fields_list:
                    sizes.append(f"{tag}_raw_n * sizeof(uint64_t) + 128")
                for _ in acc_outers_list:
                    sizes.append(f"{tag}_raw_n * sizeof(es_frac_t) + 128")
                generator.put(f"size_t {tag}_bytes = {' + '.join(sizes)};")
                generator.put(f"unsigned char *{tag}_buf = (unsigned char *)es_pool_scratch_acquire({tag}_bytes);")
                with generator.indented(f"if ({tag}_buf) {{"):
                    generator.put(f"uintptr_t {tag}_cur = (uintptr_t){tag}_buf;")
                    def alloc_arr(var_name: str, ctype: str):
                        generator.put(f"{tag}_cur = ({tag}_cur + 127u) & ~(uintptr_t)127u;")
                        generator.put(f"{ctype} *{var_name} = ({ctype} *){tag}_cur;")
                        generator.put(f"{tag}_cur += {tag}_raw_n * sizeof({ctype});")
                    alloc_arr(f"{tag}_things", "esv")
                    if group is None:
                        alloc_arr(f"{tag}_ptrs", "const void *")
                    for idx, (_, k) in enumerate(read_fields_list):
                        ctype = "es_frac_t" if k == "num" else "bool"
                        alloc_arr(f"{tag}_in_f_{idx}", ctype)
                        generator.put(f"{tag}_ctx.in_f_{idx} = {tag}_in_f_{idx};")
                    if plan.uses_marks:
                        alloc_arr(f"{tag}_in_marks", "uint64_t")
                        generator.put(f"{tag}_ctx.in_marks = {tag}_in_marks;")
                    for idx, (_, k) in enumerate(written_fields_list):
                        ctype = "es_frac_t" if k == "num" else "bool"
                        alloc_arr(f"{tag}_res_f_{idx}", ctype)
                        alloc_arr(f"{tag}_res_line_{idx}", "int")
                        generator.put(f"{tag}_ctx.res_f_{idx} = {tag}_res_f_{idx};")
                        generator.put(f"{tag}_ctx.res_line_{idx} = {tag}_res_line_{idx};")
                    if written_fields_list:
                        alloc_arr(f"{tag}_res_mask", "uint64_t")
                        generator.put(f"{tag}_ctx.res_mask = {tag}_res_mask;")
                    for idx, _ in enumerate(acc_outers_list):
                        alloc_arr(f"{tag}_res_acc_{idx}", "es_frac_t")
                        generator.put(f"{tag}_ctx.res_acc_{idx} = {tag}_res_acc_{idx};")

                    generator.put(f"size_t {tag}_n = 0;")
                    with generator.indented(f"for (size_t {tag}_i = 0; {tag}_i < {tag}_raw_n; ++{tag}_i) {{"):
                        generator.put(f"esv {tag}_it = es_item({source}, {tag}_i);")
                        if group is not None:
                            generator.put(f"if (es_thing_of({tag}_it)->removed) continue;")
                        else:
                            generator.put(f"if ({tag}_it.tag != ES_THING || es_thing_of({tag}_it)->removed) {{ {tag}_ok = false; break; }}")
                            generator.put(f"{tag}_ptrs[{tag}_n] = (const void *){tag}_it.u.object;")
                        generator.put(f"{tag}_things[{tag}_n] = {tag}_it;")
                        if plan.uses_marks:
                            generator.put(f"{tag}_in_marks[{tag}_n] = es_thing_of({tag}_it)->marks;")
                        for idx, (prop, k) in enumerate(read_fields_list):
                            fid = generator.fields[prop]
                            generator.put(f"esv {tag}_fv_{idx} = *es_field({tag}_it, {fid});")
                            if k == "num":
                                generator.put(f"if ({tag}_fv_{idx}.tag != ES_NUMBER) {{ {tag}_ok = false; break; }}")
                                generator.put(f"{tag}_in_f_{idx}[{tag}_n] = (es_frac_t){{{tag}_fv_{idx}.u.num, {tag}_fv_{idx}.den}};")
                            else:
                                generator.put(f"if ({tag}_fv_{idx}.tag != ES_BOOL) {{ {tag}_ok = false; break; }}")
                                generator.put(f"{tag}_in_f_{idx}[{tag}_n] = es_true({tag}_fv_{idx});")
                        generator.put(f"{tag}_n++;")
                    if group is None:
                        generator.put(f"if ({tag}_ok && !es_ptrs_unique({tag}_ptrs, {tag}_n)) {tag}_ok = false;")
                    with generator.indented(f"if ({tag}_ok && {tag}_n >= 2) {{"):
                        generator.put(f"_Atomic int {tag}_fb = 0;")
                        generator.put(f"{tag}_ctx.count = {tag}_n;")
                        generator.put(f"{tag}_ctx.any_fallback = &{tag}_fb;")
                        generator.put(f"size_t {tag}_chunk = ({tag}_n + {tag}_workers * 8 - 1) / ({tag}_workers * 8);")
                        generator.put(f"{tag}_chunk = (({tag}_chunk + 127u) / 128u) * 128u;")
                        generator.put(f"if ({tag}_chunk == 0) {tag}_chunk = 128u;")
                        generator.put(f"if ({tag}_n <= 128u) {tag}_chunk = ({tag}_n + {tag}_workers - 1) / {tag}_workers;")
                        generator.put(f"if ({tag}_chunk == 0) {tag}_chunk = 1u;")
                        generator.put(f"es_pool_run_force({tag}_n, {tag}_chunk, {body_fn}, &{tag}_ctx, {tag}_workers);")
                        with generator.indented(f"if (!atomic_load_explicit(&{tag}_fb, memory_order_acquire)) {{"):
                            acc_locals = []
                            for aidx, (aslot, _) in enumerate(acc_outers_list):
                                aloc = generator.now.local()
                                acc_locals.append(aloc)
                                generator.put(f"es_set(&{aloc}, {generator.place(aslot, line)});")
                            with generator.indented(f"for (size_t {tag}_i = 0; {tag}_i < {tag}_n; ++{tag}_i) {{"):
                                if written_fields_list:
                                    generator.put(f"uint64_t {tag}_wm = {tag}_res_mask[{tag}_i];")
                                    for widx, (prop, k) in enumerate(written_fields_list):
                                        fid = generator.fields[prop]
                                        secret = "true" if prop in item_kind.private_fields else "false"
                                        ftype = item_kind.fields[prop]
                                        shown = generator.shown_as(ftype, line)
                                        val_c = (
                                            f"es_ratio({tag}_res_f_{widx}[{tag}_i].num, {tag}_res_f_{widx}[{tag}_i].den)"
                                            if k == "num"
                                            else f"es_bool({tag}_res_f_{widx}[{tag}_i])"
                                        )
                                        with generator.indented(f"if ({tag}_wm & (UINT64_C(1) << {widx})) {{"):
                                            generator.put(f"es_line = {tag}_res_line_{widx}[{tag}_i];")
                                            generator.put(f"es_change({tag}_things[{tag}_i], {fid}, {val_c}, '{shown}', {secret});")
                                for aidx, aloc in enumerate(acc_locals):
                                    generator.put(
                                        f"if ({tag}_res_acc_{aidx}[{tag}_i].num != 0) "
                                        f"es_set(&{aloc}, es_add({aloc}, es_ratio({tag}_res_acc_{aidx}[{tag}_i].num, {tag}_res_acc_{aidx}[{tag}_i].den)));"
                                    )
                                generator.put(f"if (({tag}_i & 255u) == 255u) es_tidy(f.pool);")
                            for aidx, (aslot, aline) in enumerate(acc_outers_list):
                                generator.put(f"es_line = {generator.line_id(aline or line)};")
                                generator.store(aslot, acc_locals[aidx], aline or line)
                            generator.put("es_tidy(f.pool);")
                            generator.put(f"{done_var} = true;")
                    generator.put(f"es_pool_scratch_release({tag}_buf);")

    with generator.indented(f"if (!{done_var}) {{"):
        at = generator.fresh("at")
        place = generator.temporary("0", "int64_t")
        with generator.indented(f"for (size_t {at} = 0; {at} < es_size({source}); {at}++) {{"):
            if group:
                generator.put(f"if (es_thing_of(es_item({source}, {at}))->removed) continue;")
            generator.put(f"{place}++;")
            generator.store(step.item_slot, f"es_item({source}, {at})", line, new=True)
            if pos_slot is not None:
                generator.store(pos_slot, f"es_int({place})", line, new=True)
            with generator.loop(step):
                generator.statements(step.body, line)
        generator.put(f"(void){place};")

    return True
