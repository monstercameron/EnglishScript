from dataclasses import dataclass
from fractions import Fraction
import math

from . import _policy_syntax as policy_syntax
from . import solver as solver_mod
from .lexer import EnglishError
from .runtime import ESMap, ESSet, Env, alive


def _sentence(line):
    from .compiler import Sentence
    return Sentence(line)


@dataclass
class FindVarDef:
    name: str
    slot: str
    toks: list
    var_type: str
    solver_kind: str
    lo_expr: object = None
    hi_expr: object = None
    domain_fn: object = None
    keys_fn: object = None
    ref_check: object = None
    strict_lo: bool = False
    strict_hi: bool = False
    domain_deps: tuple = ()
    lo_sym: object = None
    hi_sym: object = None
    is_whole: bool = False


def find_chain_ahead(c, line):
    if not line.tokens or not line.tokens[0].is_word("find"):
        return False
    if line.terminator != ":":
        return False
    if len(line.tokens) < 4 or not line.tokens[-2].is_word("where"):
        return False
    if "find" in c.procs:
        _sentence(line).fail(
            'This could be your verb "find" or a "Find ... where:" search block.',
            line.tokens[0],
            hint='Rename your verb "find" so each sentence reads one way.',
            teach="ambiguous_name",
        )
    return True


def is_find_objective_line(line):
    if not line.tokens:
        return False
    w = line.tokens[0].low
    if w in ("maximize", "minimize") and line.terminator == ".":
        return True
    if w == "prefer" and len(line.tokens) == 2 and line.terminator == ":":
        return True
    return False


def is_if_none_exists_line(line):
    toks = line.tokens
    return (
        len(toks) == 4
        and toks[0].is_word("if")
        and toks[1].is_word("none")
        and toks[2].is_word("exists")
        and line.terminator == ":"
    )


def _sym_mentions_any(node, slots):
    if node is None:
        return False
    from .prover import SVar
    if isinstance(node, SVar):
        return node.slot in slots
    if isinstance(node, (tuple, list)):
        return any(_sym_mentions_any(x, slots) for x in node)
    fields = getattr(node, "__dataclass_fields__", None)
    if fields:
        for fn in fields:
            if fn in ("line", "proc", "workout", "op", "type_", "name", "slot", "kind", "prop", "adj", "quant", "domain", "kind_name", "adjs", "var_slot", "eq_prop", "fmt"):
                continue
            if _sym_mentions_any(getattr(node, fn), slots):
                return True
    return False


def _check_nonlinear_sym(node, slots, s, span, _seen_workouts=None):
    if node is None:
        return
    from .prover import SBin, SConvert, SWorkout, rename_sym_roles
    if isinstance(node, (tuple, list)):
        for x in node:
            _check_nonlinear_sym(x, slots, s, span, _seen_workouts)
        return
    if isinstance(node, SBin):
        _check_nonlinear_sym(node.left, slots, s, span, _seen_workouts)
        _check_nonlinear_sym(node.right, slots, s, span, _seen_workouts)
        l_has = _sym_mentions_any(node.left, slots)
        r_has = _sym_mentions_any(node.right, slots)
        if node.op == "*" and l_has and r_has:
            s.fail_span(
                '"Find ... where:" supports linear arithmetic and discrete choices; multiplying two unknown decision values is not supported here.',
                span,
                teach="arith",
            )
        if node.op in ("/", "%") and r_has:
            s.fail_span(
                '"Find ... where:" supports linear arithmetic and discrete choices; dividing by an unknown decision value is not supported here.',
                span,
                teach="arith",
            )
        return
    if isinstance(node, SConvert):
        _check_nonlinear_sym(node.value, slots, s, span, _seen_workouts)
        _check_nonlinear_sym(node.rate, slots, s, span, _seen_workouts)
        if _sym_mentions_any(node.value, slots) and _sym_mentions_any(node.rate, slots):
            s.fail_span(
                '"Find ... where:" supports linear arithmetic and discrete choices; multiplying two unknown decision values is not supported here.',
                span,
                teach="arith",
            )
        return
    if isinstance(node, SWorkout):
        from .prover import SAssign, SIf, SLoop, SSeq, STry
        for a in node.args:
            _check_nonlinear_sym(a, slots, s, span, _seen_workouts)
        w = getattr(node, "workout", None)
        if w is not None and getattr(w, "sym_body", None):
            seen = set() if _seen_workouts is None else set(_seen_workouts)
            if id(w) not in seen:
                seen.add(id(w))
                w_slots = set()
                for p, a in zip(getattr(w, "params", ()), node.args):
                    if _sym_mentions_any(a, slots):
                        w_slots.add(p.name)
                if w_slots:
                    if getattr(w, "has_nonlinear_power", False):
                        s.fail_span(
                            '"Find ... where:" supports linear arithmetic and discrete choices; raising unknown decision values to a power is not supported here.',
                            span,
                            teach="arith",
                        )

                    def walk_w_steps(seq):
                        for st in seq:
                            if st is None:
                                continue
                            if isinstance(st, SAssign) and st.target_kind == "var":
                                _check_nonlinear_sym(st.expr, w_slots, s, span, seen)
                                if _sym_mentions_any(st.expr, w_slots):
                                    w_slots.add(st.target)
                            elif isinstance(st, SSeq):
                                walk_w_steps(st.steps)
                            elif isinstance(st, SIf):
                                for cond_s, br in st.branches:
                                    _check_nonlinear_sym(cond_s, w_slots, s, span, seen)
                                    walk_w_steps(br)
                                walk_w_steps(st.else_steps)
                            elif isinstance(st, STry):
                                walk_w_steps(st.body)
                                for _, h in st.handlers:
                                    walk_w_steps(h)
                                walk_w_steps(st.always_steps)
                            elif isinstance(st, SLoop):
                                _check_nonlinear_sym(st.cond, w_slots, s, span, seen)
                                walk_w_steps(st.body)
                            else:
                                _check_nonlinear_sym(st, w_slots, s, span, seen)

                    walk_w_steps(w.sym_body)
        return
    fields = getattr(node, "__dataclass_fields__", None)
    if fields:
        for fn in fields:
            if fn in ("line", "proc", "workout", "op", "type_", "name", "slot", "kind", "prop", "adj", "quant", "domain", "kind_name", "adjs", "var_slot", "eq_prop", "fmt"):
                continue
            _check_nonlinear_sym(getattr(node, fn), slots, s, span, _seen_workouts)


def _resolve_sym_val(node, env, c=None):
    from .prover import SConst, SVar
    if isinstance(node, SVar):
        try:
            return True, env.get(node.slot)
        except KeyError:
            return False, None
    if isinstance(node, SConst):
        if c is not None and node.type_ in c.kinds and isinstance(node.value, str):
            obj = env.world.named.get(node.value)
            if obj is not None:
                return True, obj
        return True, node.value
    return False, None


def _eval_const_sym(node, env, c=None):
    from .prover import SAbs, SBin, SCollLen, SConst, SField, SMapGet, SMinMax, SNeg, SRound, SVar, SWorkout
    from .runtime import rounded
    if node is None:
        return None
    if isinstance(node, SConst):
        return Fraction(node.value) if isinstance(node.value, (int, Fraction)) and not isinstance(node.value, bool) else None
    if isinstance(node, SVar):
        try:
            val = env.get(node.slot)
        except KeyError:
            return None
        if isinstance(val, (int, Fraction)) and not isinstance(val, bool):
            return Fraction(val)
        return None
    if isinstance(node, SField):
        ok, obj = _resolve_sym_val(node.target, env, c)
        if ok and obj is not None:
            val = None
            if hasattr(obj, "fields") and node.prop in alive(obj).fields:
                val = alive(obj).fields.get(node.prop)
            elif hasattr(obj, "kind") and c is not None:
                found = c.getter(obj.kind, node.prop)
                if found is not None:
                    val = found[1](env.world, alive(obj))
            elif hasattr(obj, "field"):
                val = obj.field(node.prop)
            if isinstance(val, (int, Fraction)) and not isinstance(val, bool):
                return Fraction(val)
        return None
    if isinstance(node, SCollLen):
        ok, val = _resolve_sym_val(node.target, env, c)
        if ok and hasattr(val, "__len__"):
            return Fraction(len(val))
        return None
    if isinstance(node, SMapGet):
        ok_m, m = _resolve_sym_val(node.mapping, env, c)
        ok_k, kv = _resolve_sym_val(node.key, env, c)
        if ok_m and ok_k and hasattr(m, "get") and kv is not None:
            val = m.get(kv)
            if isinstance(val, (int, Fraction)) and not isinstance(val, bool):
                return Fraction(val)
        return None
    if isinstance(node, SAbs):
        inner = _eval_const_sym(node.inner, env, c)
        return abs(inner) if inner is not None else None
    if isinstance(node, SMinMax):
        lv = _eval_const_sym(node.left, env, c)
        rv = _eval_const_sym(node.right, env, c)
        if lv is None or rv is None:
            return None
        return min(lv, rv) if node.op == "min" else max(lv, rv)
    if isinstance(node, SRound):
        inner = _eval_const_sym(node.inner, env, c)
        if inner is not None:
            return Fraction(rounded(inner, Fraction(1), node.how))
        return None
    if isinstance(node, SWorkout):
        from .compiler import CALL_LIMIT, _Answer
        w = getattr(node, "workout", None)
        if w is not None and getattr(w, "body", None) is not None:
            arg_vals = []
            for a in node.args:
                ok_a, av = _resolve_sym_val(a, env, c)
                if ok_a:
                    arg_vals.append(av)
                else:
                    av = _eval_const_sym(a, env, c)
                    if av is None:
                        return None
                    arg_vals.append(av)
            world = env.world
            frame = Env(world.globals)
            for p, v in zip(w.params, arg_vals):
                frame.vars[p.name] = v
            world.depth += 1
            res = None
            try:
                if world.depth > CALL_LIMIT:
                    raise EnglishError("Too many nested calls.", stage="run", recoverable=False, teach="depth")
                for pre_fn, pre_text in getattr(w, "pre_fns", ()):
                    if not pre_fn(frame):
                        raise EnglishError(
                            f'"the {w.name}" works only when {pre_text}.',
                            stage="run", recoverable=True, teach="works_only_when",
                        )
                for st in w.body:
                    st(frame)
            except _Answer as ans:
                res = ans.value
            finally:
                world.depth -= 1
            if isinstance(res, (int, Fraction)) and not isinstance(res, bool):
                return Fraction(res)
        return None
    if isinstance(node, SNeg):
        inner = _eval_const_sym(node.inner, env, c)
        return -inner if inner is not None else None
    if isinstance(node, SBin):
        lv = _eval_const_sym(node.left, env, c)
        rv = _eval_const_sym(node.right, env, c)
        if lv is None or rv is None:
            return None
        if node.op == "+":
            return lv + rv
        if node.op == "-":
            return lv - rv
        if node.op == "*":
            return lv * rv
        if node.op == "/" and rv != 0:
            return lv / rv
    return None


def _extract_affine(node, scalar_slots, env, c=None):
    from .prover import SBin, SConst, SNeg, SVar
    if node is None:
        return None
    if isinstance(node, SVar):
        if node.slot in scalar_slots:
            return ({scalar_slots[node.slot]: Fraction(1)}, Fraction(0))
        val = _eval_const_sym(node, env, c)
        if val is None:
            return None
        return ({}, val)
    if isinstance(node, SConst):
        if isinstance(node.value, (int, Fraction)) and not isinstance(node.value, bool):
            return ({}, Fraction(node.value))
        return None
    if isinstance(node, SNeg):
        inner = _extract_affine(node.inner, scalar_slots, env, c)
        if inner is None:
            return None
        return ({k: -v for k, v in inner[0].items()}, -inner[1])
    if isinstance(node, SBin):
        left = _extract_affine(node.left, scalar_slots, env, c)
        right = _extract_affine(node.right, scalar_slots, env, c)
        if left is None or right is None:
            return None
        lc, lk = left
        rc, rk = right
        if node.op == "+":
            out = dict(lc)
            for k, v in rc.items():
                nv = out.get(k, Fraction(0)) + v
                if nv == 0:
                    out.pop(k, None)
                else:
                    out[k] = nv
            return (out, lk + rk)
        if node.op == "-":
            out = dict(lc)
            for k, v in rc.items():
                nv = out.get(k, Fraction(0)) - v
                if nv == 0:
                    out.pop(k, None)
                else:
                    out[k] = nv
            return (out, lk - rk)
        if node.op == "*":
            if not lc:
                return ({k: v * lk for k, v in rc.items() if v * lk != 0}, rk * lk)
            if not rc:
                return ({k: v * rk for k, v in lc.items() if v * rk != 0}, lk * rk)
            return None
        if node.op == "/" and not rc and rk != 0:
            return ({k: v / rk for k, v in lc.items() if v != 0}, lk / rk)
        return None
    if not _sym_mentions_any(node, set(scalar_slots)):
        val = _eval_const_sym(node, env, c)
        if val is not None:
            return ({}, val)
    return None


def _negate_op(op):
    return {
        "=": "!=",
        "==": "!=",
        "!=": "=",
        "<": ">=",
        "<=": ">",
        ">": "<=",
        ">=": "<",
    }.get(op)


def _extract_linear_constraints(node, scalar_slots, env, label="", c=None):
    from .prover import SBetween, SBool, SCmp, SNot
    if node is None:
        return None
    if isinstance(node, SBool) and node.op == "and":
        out = []
        for p in node.parts:
            sub = _extract_linear_constraints(p, scalar_slots, env, label, c)
            if sub is None:
                return None
            out.extend(sub)
        return out
    if isinstance(node, SNot) and isinstance(node.inner, SCmp):
        nop = _negate_op(node.inner.op)
        if nop is None:
            return None
        return _extract_linear_constraints(SCmp(nop, node.inner.left, node.inner.right), scalar_slots, env, label, c)
    if isinstance(node, SBetween):
        c1 = _extract_linear_constraints(SCmp(">=", node.val, node.lo), scalar_slots, env, label, c)
        c2 = _extract_linear_constraints(SCmp("<=", node.val, node.hi), scalar_slots, env, label, c)
        if c1 is None or c2 is None:
            return None
        return c1 + c2
    if isinstance(node, SCmp):
        left = _extract_affine(node.left, scalar_slots, env, c)
        right = _extract_affine(node.right, scalar_slots, env, c)
        if left is None or right is None:
            return None
        lc, lk = left
        rc, rk = right
        coeffs = dict(lc)
        for k, v in rc.items():
            nv = coeffs.get(k, Fraction(0)) - v
            if nv == 0:
                coeffs.pop(k, None)
            else:
                coeffs[k] = nv
        rhs = rk - lk
        op = "=" if node.op == "==" else node.op
        return [solver_mod.LinearConstraint(coeffs, op, rhs, label=label)]
    return None


def _parse_finite_source(c, s, allow_int_range=False):
    from .compiler import LIST, SET, base, is_list, is_set, item_type, set_item_type
    tok = s.peek()
    if allow_int_range and s.at_words("whole", "number", "between"):
        for _ in range(3):
            s.next()
        lo = c.expr(s)
        c.need(s, lo)
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(lo.type) != "number" or c.base_prim(hi.type) != "number":
            s.fail_span("Whole number range bounds must be numbers.", lo.span, teach="fit")
        lf, hf = lo.fn, hi.fn

        def int_dom(env, lf=lf, hf=hf):
            lv = Fraction(lf(env))
            hv = Fraction(hf(env))
            lo_i = math.ceil(lv)
            hi_i = math.floor(hv)
            if lo_i > hi_i:
                return ()
            return tuple(Fraction(v) for v in range(lo_i, hi_i + 1))

        return "number", int_dom, (lo, hi)

    if s.at_word("all"):
        s.next()
        nm = c.match_noun(s)
        if nm is not None and nm[3]:
            for _ in range(nm[1]):
                s.next()
            kname = nm[2]
            if c.kinds[kname].is_record:
                s.fail(f'"{c.kinds[kname].word}" is a record, not a kind of thing in the world.', tok, teach="types")

            def kind_dom(env, kname=kname):
                items = [t for t in env.world.things.get(kname, []) if not t.removed]
                items.sort(key=lambda t: t.serial)
                return tuple(items)

            return kname, kind_dom, ()

    cm = c.match_choice_set(s)
    if cm is not None:
        cset, count = cm
        for _ in range(count):
            s.next()
        if getattr(cset, "payloads", None) and any(cset.payloads.values()):
            s.fail(f'"{cset.word}" has choice properties, which cannot be used as a finite search domain here.', tok, teach="types")
        displays = tuple(cset.displays)
        return cset.name, (lambda env, ds=displays: ds), ()

    rm = c.match_refinement(s, singular_only=False)
    if rm is not None:
        rkey, rcount, _ = rm
        for _ in range(rcount):
            s.next()
        R = c.refinements[rkey]
        if R.finite_values is not None:
            vals = tuple(R.finite_values)
            return rkey, (lambda env, vs=vals: vs), ()
        if R.whole and R.bounds is not None and R.bounds[0] is not None and R.bounds[2] is not None:
            rlo, rlo_inc, rhi, rhi_inc = R.bounds
            lo_i = math.ceil(rlo) if rlo_inc else math.floor(rlo) + 1
            hi_i = math.floor(rhi) if rhi_inc else math.ceil(rhi) - 1
            if hi_i - lo_i > 10_000:
                s.fail(
                    'A finite search group in "Find" can list at most 10,000 values.',
                    tok,
                    teach="types",
                )
            chk = R.check
            if lo_i <= hi_i:
                vals = tuple(
                    Fraction(v) for v in range(lo_i, hi_i + 1)
                    if chk is None or chk(Fraction(v))
                )
            else:
                vals = ()
            return rkey, (lambda env, vs=vals: vs), ()
        s.fail(
            'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
            tok,
            teach="types",
        )

    nm = c.match_noun(s)
    if nm is not None and nm[3]:
        for _ in range(nm[1]):
            s.next()
        kname = nm[2]
        if c.kinds[kname].is_record:
            s.fail(f'"{c.kinds[kname].word}" is a record, not a kind of thing in the world.', tok, teach="types")

        def kind_dom_bare(env, kname=kname):
            items = [t for t in env.world.things.get(kname, []) if not t.removed]
            items.sort(key=lambda t: t.serial)
            return tuple(items)

        return kname, kind_dom_bare, ()

    src_expr = c.primary(s)
    c.need(s, src_expr)
    if is_list(src_expr.type) or is_set(src_expr.type):
        elem_t = set_item_type(src_expr.type) if is_set(src_expr.type) else item_type(src_expr.type)
        sf = src_expr.fn
        return elem_t, (lambda env, sf=sf: tuple(sf(env))), (src_expr,)
    s.fail_span(
        'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
        src_expr.span,
        teach="types",
    )


def _parse_decision_type(c, s, name, toks):
    from .compiler import LIST, MAP, SET, is_list, is_set, item_type, make_map_type, set_item_type
    tok = s.peek()
    slot = c.slot(name, c.unit) if c.scope is c.globals else name

    if s.at_words("whole", "number", "between"):
        for _ in range(3):
            s.next()
        lo = c.expr(s)
        c.need(s, lo)
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(lo.type) != "number" or c.base_prim(hi.type) != "number":
            s.fail_span("Bounds for a whole number must be numbers.", lo.span, teach="fit")
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type="number", solver_kind="int",
            lo_expr=lo, hi_expr=hi, domain_deps=(lo, hi), lo_sym=lo.sym, hi_sym=hi.sym, is_whole=True,
        )

    if s.at_words("number", "between"):
        s.next()
        s.next()
        lo = c.expr(s)
        c.need(s, lo)
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(lo.type) != "number" or c.base_prim(hi.type) != "number":
            s.fail_span("Bounds for a number must be numbers.", lo.span, teach="fit")
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type="number", solver_kind="rat",
            lo_expr=lo, hi_expr=hi, domain_deps=(lo, hi), lo_sym=lo.sym, hi_sym=hi.sym, is_whole=False,
        )

    if s.at_words("money", "between") or (tok.kind == "WORD" and tok.text in c.currencies and s.peek(1).is_word("between")):
        if tok.low == "money":
            s.next()
            cur_t = "money"
        else:
            cur_t = c.currency_type(s.next().text)
        s.next()
        lo = c.expr(s)
        c.need(s, lo)
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(lo.type) != cur_t or c.base_prim(hi.type) != cur_t:
            s.fail_span(f"Bounds for {c.describe(cur_t)} must be {c.describe(cur_t)}.", lo.span, teach="fit")
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type=cur_t, solver_kind="rat",
            lo_expr=lo, hi_expr=hi, domain_deps=(lo, hi), lo_sym=lo.sym, hi_sym=hi.sym, is_whole=False,
        )

    if s.at_words("percent", "between"):
        s.next()
        s.next()
        lo = c.expr(s)
        c.need(s, lo)
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(lo.type) != "percent" or c.base_prim(hi.type) != "percent":
            s.fail_span("Bounds for a percentage must be percentages.", lo.span, teach="fit")
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type="percent", solver_kind="rat",
            lo_expr=lo, hi_expr=hi, domain_deps=(lo, hi), lo_sym=lo.sym, hi_sym=hi.sym, is_whole=False,
        )

    if s.at_words("time", "between"):
        s.next()
        s.next()
        lo = c.expr(s)
        c.need(s, lo)
        if c.base_prim(lo.type) != "time":
            s.fail_span(f'Bounds for a length of time must be lengths of time, not {c.describe(lo.type)}.', lo.span, teach="time")
        s.expect_word("and", teach="between")
        hi = c.expr(s)
        c.need(s, hi)
        if c.base_prim(hi.type) != "time":
            s.fail_span(f'Bounds for a length of time must be lengths of time, not {c.describe(hi.type)}.', hi.span, teach="time")
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type="time", solver_kind="rat",
            lo_expr=lo, hi_expr=hi, domain_deps=(lo, hi), lo_sym=lo.sym, hi_sym=hi.sym, is_whole=False,
        )

    if s.at_words("map", "from"):
        s.next()
        s.next()
        key_t, keys_fn, kdeps = _parse_finite_source(c, s, allow_int_range=False)
        s.expect_word("to", teach="types")
        val_t, vals_fn, vdeps = _parse_finite_source(c, s, allow_int_range=True)
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type=make_map_type(key_t, val_t),
            solver_kind="assign", keys_fn=keys_fn, domain_fn=vals_fn,
            domain_deps=kdeps + vdeps,
        )

    if s.at_words("set", "of"):
        s.next()
        s.next()
        elem_t, dom_fn, ddeps = _parse_finite_source(c, s, allow_int_range=False)
        if s.eat_word("from"):
            src_e = c.expr(s)
            c.need(s, src_e)
            if not (is_list(src_e.type) or is_set(src_e.type)):
                s.fail_span(f'"from" needs a list or set, not {c.describe(src_e.type)}.', src_e.span, teach="list")
            src_item = set_item_type(src_e.type) if is_set(src_e.type) else item_type(src_e.type)
            if not c.fits(src_item, elem_t):
                s.fail_span(f"{src_e.text} does not hold {c.plural_type(elem_t)}.", src_e.span, teach="fit")
            sf = src_e.fn
            dom_fn = lambda env, sf=sf: tuple(sf(env))
            ddeps = ddeps + (src_e,)
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type=SET + elem_t,
            solver_kind="subset", domain_fn=dom_fn, domain_deps=ddeps,
        )

    cm = c.match_choice_set(s)
    if cm is not None:
        cset, count = cm
        for _ in range(count):
            s.next()
        if getattr(cset, "payloads", None) and any(cset.payloads.values()):
            s.fail(f'"{cset.word}" has choice properties, which cannot be used in "Find".', tok, teach="types")
        displays = tuple(cset.displays)
        return FindVarDef(
            name=name, slot=slot, toks=toks, var_type=cset.name,
            solver_kind="choice", domain_fn=(lambda env, ds=displays: ds),
        )

    rm = c.match_refinement(s, singular_only=True)
    if rm is not None:
        rkey, rcount, _ = rm
        for _ in range(rcount):
            s.next()
        R = c.refinements[rkey]
        if R.finite_values is not None:
            vals = tuple(R.finite_values)
            skind = "int" if R.whole else ("rat" if R.base_type in ("number", "money", "percent", "time") or R.base_type in c.currencies else "choice")
            return FindVarDef(
                name=name, slot=slot, toks=toks, var_type=rkey,
                solver_kind=skind, domain_fn=(lambda env, vs=vals: vs),
                ref_check=R.check, is_whole=bool(R.whole),
            )
        if R.bounds is not None and R.bounds[0] is not None and R.bounds[2] is not None:
            from .compiler import Expr
            from .prover import SConst
            rlo, rlo_inc, rhi, rhi_inc = R.bounds
            if R.base_type == "date":
                import datetime
                if isinstance(rlo, datetime.date) and isinstance(rhi, datetime.date):
                    d_lo = rlo if rlo_inc else (rlo + datetime.timedelta(days=1))
                    d_hi = rhi if rhi_inc else (rhi - datetime.timedelta(days=1))
                    span_days = (d_hi - d_lo).days
                    if span_days <= 10_000:
                        days = tuple(d_lo + datetime.timedelta(days=k) for k in range(max(0, span_days + 1))) if d_lo <= d_hi else ()
                        return FindVarDef(
                            name=name, slot=slot, toks=toks, var_type=rkey,
                            solver_kind="choice", domain_fn=(lambda env, ds=days: ds),
                            ref_check=R.check, is_whole=False,
                        )
                s.fail(
                    'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
                    tok,
                    teach="types",
                )
            if R.base_type not in ("number", "money", "percent", "time") and R.base_type not in c.currencies:
                s.fail(
                    'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
                    tok,
                    teach="types",
                )
            rt_low = f" {(R.rule_text or '').lower()} "
            is_simple_iv = (
                R.parent is None
                and R.pattern_ref is None
                and " or " not in rt_low
                and " not " not in rt_low
                and "divisible" not in rt_low
                and "multiple" not in rt_low
                and "even" not in rt_low
                and "odd" not in rt_low
            )
            chk_fn = None if is_simple_iv else R.check
            if R.whole:
                lo_v = Fraction(math.ceil(rlo) if rlo_inc else math.floor(rlo) + 1)
                hi_v = Fraction(math.floor(rhi) if rhi_inc else math.ceil(rhi) - 1)
                return FindVarDef(
                    name=name, slot=slot, toks=toks, var_type=rkey, solver_kind="int",
                    lo_expr=Expr(R.base_type, lambda env, v=lo_v: v),
                    hi_expr=Expr(R.base_type, lambda env, v=hi_v: v),
                    lo_sym=SConst(lo_v, R.base_type), hi_sym=SConst(hi_v, R.base_type),
                    ref_check=chk_fn, is_whole=True,
                )
            if chk_fn is not None:
                s.fail(
                    'A continuous range in "Find" can only use simple bounds, not extra divisibility or custom rules.',
                    tok,
                    teach="types",
                )
            return FindVarDef(
                name=name, slot=slot, toks=toks, var_type=rkey, solver_kind="rat",
                lo_expr=Expr(R.base_type, lambda env, v=rlo: v),
                hi_expr=Expr(R.base_type, lambda env, v=rhi: v),
                lo_sym=SConst(rlo, R.base_type), hi_sym=SConst(rhi, R.base_type),
                strict_lo=not rlo_inc, strict_hi=not rhi_inc,
                ref_check=None, is_whole=False,
            )
        s.fail(
            'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
            tok,
            teach="types",
        )

    s.fail(
        'Every value in "Find" needs a finite range or finite set of choices (for example, "whole number between 0 and 100").',
        tok,
        teach="types",
    )


def _parse_find_header(c, s):
    s.expect_word("find", teach="sentence_form")
    var_defs = []
    seen_names = set()
    while True:
        if not s.eat_word("a", "an"):
            s.fail('After "Find" comes "a" or "an" and a name with its range in brackets, such as "Find a quantity (whole number between 1 and 10) where:".',
                   s.peek(), teach="sentence_form")
        ntoks = []
        while s.peek().kind == "WORD" and not s.at_word("where", "within"):
            ntoks.append(s.next())
        if not ntoks:
            s.fail('After "a" or "an" comes a name for the value to find.', s.peek(), teach="sentence_form")
        c.check_new_name(s, ntoks, "a variable")
        name = " ".join(t.low for t in ntoks)
        if name in seen_names:
            s.fail(f'"{name}" is listed twice in this "Find".', ntoks[0], teach="taken")
        c.name_is_new(s, name, ntoks[0], local=c.scope is not c.globals)
        c.not_an_adjective(s, ntoks, "the name of a variable")
        if not s.eat_punct("("):
            s.fail(f'Give "{name}" a finite range or set of choices in brackets, such as "{name} (whole number between 1 and 10)".',
                   s.peek(), teach="types")
        vdef = _parse_decision_type(c, s, name, ntoks)
        s.expect_punct(")")
        seen_names.add(name)
        var_defs.append(vdef)
        if s.eat_punct(","):
            s.eat_word("and")
            continue
        if s.eat_word("and"):
            continue
        break

    max_steps = 100_000
    if s.eat_word("within"):
        st_expr = c.expr(s)
        c.need(s, st_expr)
        if not st_expr.literal or c.base_prim(st_expr.type) != "number":
            s.fail_span('"within ... steps" needs a written whole number.', st_expr.span, teach="count")
        nval = Fraction(st_expr.fn(None))
        if nval.denominator != 1 or nval < 1:
            s.fail_span('"within ... steps" needs a whole number of at least 1.', st_expr.span, teach="count")
        max_steps = int(nval)
        if not s.eat_word("steps", "step"):
            s.expect_word("steps", teach="sentence_form")

    s.expect_word("where", teach="sentence_form")
    c.end(s)
    return var_defs, max_steps


def _try_parse_all_different(c, s, var_defs):
    by_name = {v.name: v for v in var_defs}
    toks = s.toks[:-1]
    if len(toks) < 4:
        return None
    if len(toks) >= 5 and toks[-3].is_word("are") and toks[-2].is_word("all") and toks[-1].is_word("different"):
        if toks[0].is_word("all", "the") and toks[1].is_word("values") and toks[2].is_word("of"):
            pass
        else:
            saved_i = s.i
            names = []
            ok = True
            while s.i < len(toks) - 3:
                s.eat_word("the")
                m = c.match_words(s, by_name)
                if m is None:
                    ok = False
                    break
                names.append(m[0])
                for _ in range(m[1]):
                    s.next()
                if s.eat_punct(","):
                    s.eat_word("and")
                    continue
                if s.eat_word("and"):
                    continue
                break
            if ok and s.i == len(toks) - 3 and len(names) >= 2:
                return tuple(names)
            s.i = saved_i
    if len(toks) >= 5 and toks[-2].is_word("are") and toks[-1].is_word("different"):
        if toks[0].is_word("all", "the") and toks[1].is_word("values") and toks[2].is_word("of"):
            saved_i = s.i
            s.i = 3
            s.eat_word("the")
            m = c.match_words(s, by_name)
            if m is not None and s.i + m[1] == len(toks) - 2:
                v = by_name[m[0]]
                if v.solver_kind == "assign":
                    return (v.name,)
            s.i = saved_i
    if len(toks) >= 5 and toks[-3].is_word("are") and toks[-2].is_word("all") and toks[-1].is_word("different"):
        if toks[-4].is_word("values") and toks[-5].kind == "POS":
            saved_i = s.i
            s.eat_word("the")
            m = c.match_words(s, by_name)
            if m is not None and s.i + m[1] == len(toks) - 5:
                v = by_name[m[0]]
                if v.solver_kind == "assign":
                    return (v.name,)
            s.i = saved_i
    return None


def _is_imperative_line(line):
    if not line.tokens:
        return False
    w = line.tokens[0].low
    return w in (
        "say", "set", "let", "add", "subtract", "multiply", "divide", "remove",
        "now", "ask", "judge", "write", "send", "wait", "stop", "skip", "end",
        "fail", "try", "repeat", "while", "acting", "using", "authorize",
        "revoke", "establish", "release", "draw", "pick", "shuffle", "perform",
        "remember", "forget", "keep", "whenever", "there", "find",
    )


def _compile_where_lines(c, lines, var_defs, scalar_slots, decision_slots, taint_acc, where_syms):
    from .compiler import Binding, Scope, is_list, is_set, item_type, set_item_type
    all_diff_groups = []
    entries = []
    for child_line in lines:
        c.line = child_line
        if c.linting(child_line):
            c.lint.capital(child_line)
        cs = _sentence(child_line)
        if child_line.tokens and child_line.tokens[0].is_word("for") and len(child_line.tokens) >= 4 and child_line.tokens[1].is_word("each"):
            c.needs_block(cs, True)
            cs.next()
            cs.next()
            ltoks = []
            while cs.peek().kind == "WORD" and not cs.at_word("in"):
                ltoks.append(cs.next())
            if not ltoks or not cs.eat_word("in"):
                cs.fail('Inside "Find ... where:", write "For each <name> in <list or group>:".', child_line.tokens[0], teach="loop_form")
            lname = " ".join(t.low for t in ltoks)
            c.check_new_name(cs, ltoks, "a variable")
            if c.scope.find(lname) is not None:
                cs.fail(f'"{lname}" already means something here.', ltoks[0], teach="taken")
            src_type, src_fn, src_deps = _parse_finite_source(c, cs, allow_int_range=False)
            c.end(cs)
            for de in src_deps:
                taint_acc.append(de)
            loop_scope = Scope(c.scope)
            lb = Binding(lname, src_type, focus=src_type in c.kinds)
            loop_scope.names[lname] = lb
            saved_scope = c.scope
            c.scope = loop_scope
            try:
                sub_entries, sub_ad = _compile_where_lines(
                    c, child_line.children, var_defs, scalar_slots, decision_slots, taint_acc, []
                )
            finally:
                c.scope = saved_scope
            all_diff_groups.extend(sub_ad)
            is_dyn_src = any(_sym_mentions_any(de.sym, decision_slots) for de in src_deps)
            entries.append(("foreach_dyn" if is_dyn_src else "foreach", lname, src_fn, sub_entries, child_line))
            continue

        if _is_imperative_line(child_line):
            cs.fail(
                'Only pure System 0 rules may appear inside "Find ... where:", never model calls, web requests, or changes to the world.',
                child_line.tokens[0],
                teach="working_out",
            )
        c.needs_block(cs, False)
        ad = _try_parse_all_different(c, cs, var_defs)
        if ad is not None:
            all_diff_groups.append(ad)
            continue

        saved_effects = len(c.workout.direct_effects) if c.workout is not None else (len(c.verb.direct_effects) if c.verb is not None else 0)
        cond = c.condition(cs)
        c.end(cs)
        cur_eff = len(c.workout.direct_effects) if c.workout is not None else (len(c.verb.direct_effects) if c.verb is not None else 0)
        if cur_eff != saved_effects or c.asking:
            cs.fail(
                'Only pure System 0 rules may appear inside "Find ... where:", never model calls, web requests, or changes to the world.',
                child_line.tokens[0],
                teach="working_out",
            )
        _check_nonlinear_sym(cond.sym, decision_slots, cs, cond.span)
        taint_acc.append(cond)
        if cond.sym is not None:
            where_syms.append(cond.sym)
        entries.append(("cond", cond, child_line))
    return entries, all_diff_groups


def _parse_objective_expr(c, s, decision_slots, scalar_slots, has_rat, taint_acc):
    val = c.expr(s)
    c.end(s)
    c.need(s, val)
    bp = c.base_prim(val.type)
    if bp not in ("number", "money", "percent", "time") and bp not in c.currencies:
        s.fail_span(
            f'An optimization goal must be a number, money, percentage, or time, not {c.describe(val.type)}.',
            val.span,
            teach="fit",
        )
    _check_nonlinear_sym(val.sym, decision_slots, s, val.span)
    taint_acc.append(val)
    return val


def _check_strict_on_rat_objective(entries, rat_slots, var_defs, all_diff_groups, find_line, c):
    from .prover import SBetween, SBool, SCmp, SNot

    rat_names = {vd.name for vd in var_defs if vd.solver_kind == "rat"}
    for group in all_diff_groups:
        if any(g in rat_names for g in group):
            raise EnglishError(
                'A continuous range cannot use "all different" together with Maximize, Minimize, or Prefer.',
                find_line, find_line.indent, max(1, len(find_line.text.strip())), teach="arith",
            )

    for vd in var_defs:
        if vd.solver_kind == "rat" and (vd.strict_lo or vd.strict_hi):
            raise EnglishError(
                'A continuous range cannot use strict "<", ">", or "is not" together with Maximize, Minimize, or Prefer.',
                find_line, find_line.indent, max(1, len(find_line.text.strip())), teach="arith",
            )

    def walk(node, line, negated=False):
        if node is None:
            return
        if isinstance(node, SBool):
            for p in node.parts:
                walk(p, line, negated)
        elif isinstance(node, SNot):
            walk(node.inner, line, not negated)
        elif isinstance(node, SBetween):
            if negated and (
                _sym_mentions_any(node.val, rat_slots)
                or _sym_mentions_any(node.lo, rat_slots)
                or _sym_mentions_any(node.hi, rat_slots)
            ):
                raise EnglishError(
                    'A continuous range cannot use strict "<", ">", or "is not" together with Maximize, Minimize, or Prefer.',
                    line, line.indent, max(1, len(line.text.strip())), teach="arith",
                )
        elif isinstance(node, SCmp):
            eff_op = _negate_op(node.op) if negated else node.op
            if eff_op in ("<", ">", "!=") and (_sym_mentions_any(node.left, rat_slots) or _sym_mentions_any(node.right, rat_slots)):
                raise EnglishError(
                    'A continuous range cannot use strict "<", ">", or "is not" together with Maximize, Minimize, or Prefer.',
                    line, line.indent, max(1, len(line.text.strip())), teach="arith",
                )

    for entry in entries:
        if entry[0] == "cond":
            walk(entry[1].sym, entry[2], False)
        elif entry[0] in ("foreach", "foreach_dyn"):
            _check_strict_on_rat_objective(entry[3], rat_slots, (), (), find_line, c)


def _bind_decision_env(base_env, var_defs, asg):
    inner = Env(base_env)
    for vd in var_defs:
        raw = asg[vd.name]
        if vd.solver_kind == "assign":
            inner.vars[vd.slot] = ESMap(tuple(raw.items())) if isinstance(raw, dict) else raw
        elif vd.solver_kind == "subset":
            inner.vars[vd.slot] = ESSet(raw) if not isinstance(raw, ESSet) else raw
        else:
            inner.vars[vd.slot] = raw
    return inner


def _wrap_result_value(vd, raw):
    if vd.solver_kind == "assign":
        return ESMap(tuple(raw.items())) if isinstance(raw, dict) else raw
    if vd.solver_kind == "subset":
        return ESSet(raw) if not isinstance(raw, ESSet) else raw
    return raw


def find_chain(c, lines, i):
    from .compiler import Binding, Scope, may_wait, opt
    from .prover import SFind
    line = lines[i]
    c.line = line
    s = _sentence(line)
    c.needs_block(s, True)

    saved_find_eff = c.current_find_effects
    saved_rec = list(c.recorders)
    find_eff = c._make_find_effects(c.scope)
    c.current_find_effects = find_eff
    c.recorders.append(find_eff)
    try:
        var_defs, max_steps = _parse_find_header(c, s)
    except Exception:
        c.recorders[:] = saved_rec
        c.current_find_effects = saved_find_eff
        raise
    if not line.children:
        c.recorders[:] = saved_rec
        c.current_find_effects = saved_find_eff
        s.fail('After "Find ... where:", list at least one rule indented underneath.', line.tokens[0], teach="sentence_form")

    decision_scope = Scope(c.scope)
    find_eff.boundary = decision_scope
    decision_slots = set()
    scalar_slots = {}
    rat_slots = set()
    for vd in var_defs:
        b = Binding(vd.name, vd.var_type, let=True, slot=vd.slot)
        decision_scope.names[vd.name] = b
        decision_slots.add(vd.slot)
        if vd.solver_kind in ("int", "rat"):
            scalar_slots[vd.slot] = vd.name
        if vd.solver_kind == "rat":
            rat_slots.add(vd.slot)

    taint_acc = []
    for vd in var_defs:
        taint_acc.extend(vd.domain_deps)
    where_syms = []

    saved_scope = c.scope
    saved_in_find = c.in_find_where
    saved_slots = c.find_decision_slots
    saved_asking = c.asking
    c.scope = decision_scope
    c.in_find_where += 1
    c.find_decision_slots = decision_slots
    c.asking = False
    try:
        entries, all_diff_groups = _compile_where_lines(
            c, line.children, var_defs, scalar_slots, decision_slots, taint_acc, where_syms
        )
        i += 1
        objectives_spec = []
        if i < len(lines) and is_find_objective_line(lines[i]):
            oline = lines[i]
            c.line = oline
            if c.linting(oline):
                c.lint.capital(oline)
            os = _sentence(oline)
            if oline.tokens[0].is_word("maximize", "minimize"):
                direction = "max" if oline.tokens[0].is_word("maximize") else "min"
                os.next()
                oexpr = _parse_objective_expr(c, os, decision_slots, scalar_slots, bool(rat_slots), taint_acc)
                objectives_spec.append((direction, oexpr, oline))
                i += 1
            else:
                os.next()
                c.end(os)
                if not oline.children:
                    os.fail('After "Prefer:", list "The smallest ..." or "The largest ..." indented underneath.',
                            oline.tokens[0], teach="sentence_form")
                for pline in oline.children:
                    c.line = pline
                    if c.linting(pline):
                        c.lint.capital(pline)
                    ps = _sentence(pline)
                    c.needs_block(ps, False)
                    the_tok = ps.peek()
                    ps.expect_word("the", teach="sentence_form")
                    if ps.eat_word("smallest"):
                        pdir = "min"
                    elif ps.eat_word("largest"):
                        pdir = "max"
                    else:
                        ps.fail('Inside "Prefer:", write "The smallest <value>." or "The largest <value>.".',
                                ps.peek(), teach="sentence_form")
                    pk = ps.peek()
                    needs_the = (
                        pk.kind == "WORD"
                        and not ps.at_word("the")
                        and not c.match_words(ps, c.scope.visible())
                        and (
                            pk.low in (
                                "total", "number", "length", "first", "last", "entry",
                                "keys", "values", "absolute", "smaller", "larger",
                                "square", "remainder", "size", "sum", "average",
                            )
                            or c.match_words(ps, c.workouts)
                        )
                    )
                    if needs_the:
                        from .compiler import Sentence
                        ps = Sentence(pline, [the_tok] + ps.toks[ps.i:])
                    pexpr = _parse_objective_expr(c, ps, decision_slots, scalar_slots, bool(rat_slots), taint_acc)
                    objectives_spec.append((pdir, pexpr, pline))
                i += 1
            if i < len(lines) and is_find_objective_line(lines[i]):
                c.line = lines[i]
                _sentence(lines[i]).fail(
                    'Use a single "Prefer:" block for multiple optimization goals instead of repeating Maximize or Minimize.',
                    lines[i].tokens[0],
                    teach="sentence_form",
                )
    finally:
        c.recorders[:] = saved_rec
        c.current_find_effects = saved_find_eff
        c.asking = saved_asking
        c.find_decision_slots = saved_slots
        c.in_find_where = saved_in_find
        c.scope = saved_scope

    if (
        find_eff.changes
        or find_eff.direct_effects
        or find_eff.direct_reads_external is not None
        or find_eff.direct_asks_user is not None
        or find_eff.direct_waits is not None
        or find_eff.direct_ends is not None
        or find_eff.uses_opaque_verb
        or find_eff.uses_contract_dispatch
    ):
        raise EnglishError(
            'Only pure System 0 rules may appear inside "Find ... where:", never model calls, web requests, or changes to the world.',
            line, line.indent, max(1, len(line.text.strip())), teach="working_out",
        )
    c.find_where_checks.append((find_eff, line))

    if objectives_spec and rat_slots:
        _check_strict_on_rat_objective(entries, rat_slots, var_defs, all_diff_groups, line, c)

    find_prot = False
    find_pfrom = None
    find_gdeps = set()
    find_rdeps = set()
    find_cdeps = set()
    find_fdeps = set()
    find_sdeps = set()
    find_int = "verified"
    find_ifrom = None
    c.record_oracle_dep(*[ex for ex in taint_acc if ex is not None])
    for ex in taint_acc:
        if ex is None:
            continue
        if c.is_value_protected(ex):
            find_prot = True
            find_pfrom = find_pfrom or ex.protected_from or getattr(ex, "text", None)
        find_gdeps.update(getattr(ex, "global_deps", ()))
        find_rdeps.update(getattr(ex, "role_deps", ()))
        find_cdeps.update(getattr(ex, "call_deps", ()))
        find_fdeps.update(getattr(ex, "field_deps", ()))
        find_sdeps.update(getattr(ex, "source_deps", ()))
        find_int, find_ifrom = policy_syntax.min_integrity(
            find_int, find_ifrom, getattr(ex, "integrity", "verified"),
            getattr(ex, "integrity_from", None) or getattr(ex, "text", None),
        )
    pc_act, pc_src, pc_ln = policy_syntax.current_pc_protected(c)
    if pc_act:
        find_prot = True
        find_pfrom = find_pfrom or pc_src
    pc_ilvl, pc_isrc, pc_iln = policy_syntax.current_pc_integrity(c)
    if pc_ilvl == "opinion":
        find_int = "opinion"
        find_ifrom = find_ifrom or pc_isrc
    pg, pr, pc = policy_syntax.current_pc_deps(c)
    find_gdeps.update(pg)
    find_rdeps.update(pr)
    find_cdeps.update(pc)
    ig, ir, ic, ifd = policy_syntax.current_pc_integrity_deps(c)
    find_gdeps.update(ig)
    find_rdeps.update(ir)
    find_cdeps.update(ic)
    find_fdeps.update(ifd)
    find_sdeps.update(policy_syntax.current_pc_source_deps(c))

    if find_prot:
        policy_syntax.mark_try_protected(c, find_pfrom or "a Find rule", line.number)
    if find_int == "opinion":
        policy_syntax.mark_try_opinion(c, find_ifrom or "a Find rule", line.number)

    fg_fs = frozenset(find_gdeps)
    fr_fs = frozenset(find_rdeps)
    fc_fs = frozenset(find_cdeps)
    ff_fs = frozenset(find_fdeps)
    fs_fs = frozenset(find_sdeps)

    none_steps = None
    none_leaves = False
    if i < len(lines) and is_if_none_exists_line(lines[i]):
        nline = lines[i]
        c.line = nline
        if c.linting(nline):
            c.lint.capital(nline)
        ns = _sentence(nline)
        c.needs_block(ns, True)
        if find_prot:
            policy_syntax.push_pc_protected(c, find_pfrom or "a Find rule", line.number)
        if find_int == "opinion":
            policy_syntax.push_pc_integrity(c, "opinion", find_ifrom or "a Find rule", line.number)
        if fg_fs or fr_fs or fc_fs:
            c.pc_dep_stack.append((fg_fs, fr_fs, fc_fs))
        if fg_fs or fr_fs or fc_fs or ff_fs:
            c.pc_integrity_deps_stack.append((fg_fs, fr_fs, fc_fs, ff_fs))
        if fs_fs:
            c.pc_source_deps_stack.append(fs_fs)
        try:
            none_steps = c.block(nline.children)
        finally:
            if find_prot:
                policy_syntax.pop_pc_protected(c)
            if find_int == "opinion":
                policy_syntax.pop_pc_integrity(c)
            if fg_fs or fr_fs or fc_fs:
                c.pc_dep_stack.pop()
            if fg_fs or fr_fs or fc_fs or ff_fs:
                c.pc_integrity_deps_stack.pop()
            if fs_fs:
                c.pc_source_deps_stack.pop()
        none_leaves = c.leaves(none_steps)
        if none_leaves:
            if find_prot and c.pc_exit_protected is None:
                c.pc_exit_protected = (find_pfrom or "a Find rule", line.number)
            if find_int == "opinion" and c.pc_exit_integrity is None:
                c.pc_exit_integrity = ("opinion", find_ifrom or "a Find rule", line.number)
            if fg_fs or fr_fs or fc_fs:
                c.pc_exit_deps = (
                    c.pc_exit_deps[0] | fg_fs,
                    c.pc_exit_deps[1] | fr_fs,
                    c.pc_exit_deps[2] | fc_fs,
                )
            if fg_fs or fr_fs or fc_fs or ff_fs:
                c.pc_exit_integrity_deps = (
                    c.pc_exit_integrity_deps[0] | fg_fs,
                    c.pc_exit_integrity_deps[1] | fr_fs,
                    c.pc_exit_integrity_deps[2] | fc_fs,
                    c.pc_exit_integrity_deps[3] | ff_fs,
                )
        i += 1

    if len(var_defs) > 1 and none_steps is None:
        s.fail(
            'A "Find" with more than one value needs an "If none exists:" block.',
            line.tokens[0],
            hint='Add "If none exists:" after the Find block to say what to do when no solution exists.',
            teach="sentence_form",
        )

    is_optional_out = not none_leaves
    for vd in var_defs:
        out_t = opt(vd.var_type) if is_optional_out else vd.var_type
        b = Binding(vd.name, out_t, let=True, slot=vd.slot)
        if c.scope is c.globals:
            b.unit = c.unit
        if find_prot or c.type_contains_protected(out_t):
            b.protected = True
            b.protected_from = find_pfrom or c._protected_reason_for_type(out_t)
        b.global_deps = fg_fs
        b.role_deps = fr_fs
        b.call_deps = fc_fs
        b.field_deps = ff_fs
        b.source_deps = fs_fs
        b.integrity = find_int
        b.integrity_from = find_ifrom
        if c.scope is c.globals and b.integrity == "opinion":
            policy_syntax.record_opinion_write(c, "global", b.slot, b.integrity_from or "Find", line.number)
        c.scope.names[b.slot] = b
        c.declare("variable", vd.name, line, (vd.toks[0].col, vd.toks[-1].end - vd.toks[0].col),
                  lambda b=b: b.reads > 0, type_=out_t)

    run_block = c.run_block
    has_rat_vars = bool(rat_slots)

    def _build_and_solve(env):
        specs = []
        extra_linear = []
        extra_preds = []
        for vd in var_defs:
            if vd.solver_kind in ("int", "rat"):
                if vd.domain_fn is not None:
                    dom = tuple(vd.domain_fn(env))
                    specs.append(solver_mod.VarSpec(vd.name, vd.solver_kind, domain=dom))
                else:
                    lo_v = Fraction(vd.lo_expr.fn(env))
                    hi_v = Fraction(vd.hi_expr.fn(env))
                    specs.append(solver_mod.VarSpec(vd.name, vd.solver_kind, lo=lo_v, hi=hi_v))
                    if vd.strict_lo:
                        extra_linear.append(solver_mod.LinearConstraint({vd.name: Fraction(1)}, ">", lo_v))
                    if vd.strict_hi:
                        extra_linear.append(solver_mod.LinearConstraint({vd.name: Fraction(1)}, "<", hi_v))
                if vd.ref_check is not None:
                    chk = vd.ref_check
                    vname = vd.name
                    extra_preds.append(lambda asg, chk=chk, vname=vname: bool(chk(asg[vname])))
            elif vd.solver_kind == "choice":
                dom = tuple(vd.domain_fn(env))
                if vd.ref_check is not None:
                    dom = tuple(v for v in dom if vd.ref_check(v))
                specs.append(solver_mod.VarSpec(vd.name, "choice", domain=dom))
            elif vd.solver_kind == "subset":
                dom = tuple(vd.domain_fn(env))
                specs.append(solver_mod.VarSpec(vd.name, "subset", domain=dom))
            elif vd.solver_kind == "assign":
                ks = tuple(vd.keys_fn(env))
                dom = tuple(vd.domain_fn(env))
                specs.append(solver_mod.VarSpec(vd.name, "assign", keys=ks, domain=dom))

        linear_list = list(extra_linear)
        preds = list(extra_preds)

        def _eval_dyn_entries(ent_list, cur_ev):
            for e in ent_list:
                if e[0] in ("foreach", "foreach_dyn"):
                    _, ln2, sfn2, sub2, _ = e
                    for el in sfn2(cur_ev):
                        se = Env(cur_ev)
                        se.vars[ln2] = el
                        if not _eval_dyn_entries(sub2, se):
                            return False
                elif e[0] == "cond":
                    if not bool(e[1].fn(cur_ev)):
                        return False
            return True

        def collect_entries(ent_list, cur_env):
            for entry in ent_list:
                if entry[0] == "foreach":
                    _, lname, sfn, sub_entries, _ = entry
                    for elem in sfn(cur_env):
                        sub_env = Env(cur_env)
                        sub_env.vars[lname] = elem
                        collect_entries(sub_entries, sub_env)
                elif entry[0] == "foreach_dyn":
                    _, lname, sfn, sub_entries, fline = entry
                    if has_rat_vars:
                        def _sub_has_rat(el):
                            for e in el:
                                if e[0] == "cond" and _sym_mentions_any(e[1].sym, rat_slots):
                                    return True
                                if e[0] in ("foreach", "foreach_dyn") and _sub_has_rat(e[3]):
                                    return True
                            return False
                        if _sub_has_rat(sub_entries):
                            raise EnglishError(
                                '"Find ... where:" supports only linear rules over continuous ranges.',
                                fline, stage="run", recoverable=True, teach="arith",
                            )
                    captured = cur_env

                    def dyn_pred(asg, entry=entry, captured=captured):
                        ev = _bind_decision_env(captured, var_defs, asg)
                        return _eval_dyn_entries([entry], ev)

                    preds.append(dyn_pred)
                elif entry[0] == "cond":
                    cond = entry[1]
                    cline = entry[2]
                    extracted = _extract_linear_constraints(cond.sym, scalar_slots, cur_env, label=cline.text.strip(), c=c)
                    if extracted is not None:
                        linear_list.extend(extracted)
                    else:
                        if has_rat_vars and _sym_mentions_any(cond.sym, rat_slots):
                            raise EnglishError(
                                '"Find ... where:" supports only linear rules over continuous ranges.',
                                cline, stage="run", recoverable=True, teach="arith",
                            )
                        cfn = cond.fn
                        captured = cur_env

                        def pred(asg, cfn=cfn, captured=captured):
                            ev = _bind_decision_env(captured, var_defs, asg)
                            return bool(cfn(ev))

                        preds.append(pred)

        collect_entries(entries, env)

        objs = []
        for odir, oexpr, oline in objectives_spec:
            aff = _extract_affine(oexpr.sym, scalar_slots, env, c=c)
            if aff is not None:
                objs.append(solver_mod.Objective(odir, aff[0], aff[1]))
            else:
                if has_rat_vars and _sym_mentions_any(oexpr.sym, rat_slots):
                    raise EnglishError(
                        'An optimization goal over a continuous range must be linear.',
                        oline, stage="run", recoverable=True, teach="arith",
                    )
                ofn = oexpr.fn

                def oeval(asg, ofn=ofn, env=env):
                    ev = _bind_decision_env(env, var_defs, asg)
                    return Fraction(ofn(ev))

                objs.append(solver_mod.Objective(odir, {}, Fraction(0), eval_fn=oeval))

        model = solver_mod.ConstraintModel(
            vars=specs,
            linear=linear_list,
            all_different=list(all_diff_groups),
            predicates=preds,
            objectives=objs,
        )
        return solver_mod.solve_model(model, max_steps=max_steps)

    def step(env):
        res = _build_and_solve(env)
        if res.status == "limit":
            unit = "step" if max_steps == 1 else "steps"
            raise EnglishError(
                f'This "Find" reached its limit of {max_steps} {unit} before finishing.',
                line, stage="run", recoverable=True, teach="search_limit",
            )
        if res.status == "unbounded":
            raise EnglishError(
                'This optimization has no finite best value.',
                line, stage="run", recoverable=True, teach="unbounded_optimization",
            )
        if res.status in ("optimal", "feasible"):
            for vd in var_defs:
                env.vars[vd.slot] = _wrap_result_value(vd, res.assignment[vd.name])
            return
        for vd in var_defs:
            env.vars[vd.slot] = None
        if none_steps is not None:
            run_block(none_steps, env)

    if none_steps is not None and may_wait(none_steps):
        from .compiler import carry_out

        async def waiting(env):
            res = _build_and_solve(env)
            if res.status == "limit":
                unit = "step" if max_steps == 1 else "steps"
                raise EnglishError(
                    f'This "Find" reached its limit of {max_steps} {unit} before finishing.',
                    line, stage="run", recoverable=True, teach="search_limit",
                )
            if res.status == "unbounded":
                raise EnglishError(
                    'This optimization has no finite best value.',
                    line, stage="run", recoverable=True, teach="unbounded_optimization",
                )
            if res.status in ("optimal", "feasible"):
                for vd in var_defs:
                    env.vars[vd.slot] = _wrap_result_value(vd, res.assignment[vd.name])
                return
            for vd in var_defs:
                env.vars[vd.slot] = None
            await carry_out(none_steps, Env(env))

        step.waits = waiting

    sym_vars = tuple(
        (vd.slot, vd.name, vd.var_type, vd.is_whole, vd.lo_sym, vd.hi_sym, vd.solver_kind)
        for vd in var_defs
    )
    none_sym = tuple(getattr(st, "sym", None) for st in none_steps) if none_steps is not None else ()
    step.sym = SFind(
        vars=sym_vars,
        constraints=tuple(where_syms),
        none_body=none_sym,
        has_none=none_steps is not None,
        line=line,
    )
    return i, step


def check_find_purity_post(c, linting=False):
    errors = []
    for eff, line in getattr(c, "find_where_checks", ()):
        visited = set()
        stack = []
        for item in getattr(eff, "called_workouts", ()):
            stack.append(item[0] if isinstance(item, tuple) else item)
        for item in getattr(eff, "referenced_callables", ()):
            stack.append(item[0] if isinstance(item, tuple) else item)
        for vb in getattr(eff, "referenced_verb_bindings", ()):
            if getattr(vb, "verb_opaque", False):
                stack.append(("opaque",))
            else:
                stack.extend(getattr(vb, "verb_targets", ()))
        bad = bool(getattr(eff, "uses_opaque_verb", False))
        while stack and not bad:
            cur = stack.pop()
            if isinstance(cur, tuple) and cur == ("opaque",):
                bad = True
                break
            if cur is None or id(cur) in visited:
                continue
            visited.add(id(cur))
            if (
                getattr(cur, "changes", None)
                or getattr(cur, "direct_effects", None)
                or getattr(cur, "actual_effects", None)
                or getattr(cur, "asks", False)
                or getattr(cur, "direct_asks_user", None) is not None
                or getattr(cur, "direct_waits", None) is not None
                or getattr(cur, "actual_waits", False)
                or getattr(cur, "direct_ends", None) is not None
                or getattr(cur, "actual_ends", False)
                or getattr(cur, "direct_reads_external", None) is not None
                or getattr(cur, "actual_reads_external", None) is not None
                or getattr(cur, "uses_contract_dispatch", False)
                or getattr(cur, "uses_opaque_verb", False)
            ):
                bad = True
                break
            for item in getattr(cur, "called_workouts", ()):
                stack.append(item[0] if isinstance(item, tuple) else item)
            for item in getattr(cur, "called_procs", ()):
                stack.append(item[0] if isinstance(item, tuple) else item)
            for item in getattr(cur, "referenced_callables", ()):
                stack.append(item[0] if isinstance(item, tuple) else item)
            for vb in getattr(cur, "referenced_verb_bindings", ()):
                if getattr(vb, "verb_opaque", False):
                    stack.append(("opaque",))
                else:
                    stack.extend(getattr(vb, "verb_targets", ()))
        if bad:
            errors.append(EnglishError(
                'Only pure System 0 rules may appear inside "Find ... where:", never model calls, web requests, or changes to the world.',
                line, line.indent, max(1, len(line.text.strip())), teach="working_out",
            ))
    if errors:
        if linting and c.lint is not None:
            for e in errors:
                c.lint.add(e, "error")
        else:
            raise errors[0]
