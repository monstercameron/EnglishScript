from __future__ import annotations

from dataclasses import dataclass

from ..compiler import PROBLEM, PROBLEM_ERROR
from ..prover import (
    SAbs,
    SAdj,
    SAssign,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCall,
    SCmp,
    SCollFirst,
    SCollLen,
    SCollUpdate,
    SCond,
    SConst,
    SCreate,
    SEachValue,
    SFail,
    SField,
    SFilter,
    SIf,
    SIn,
    SInColl,
    SIsKind,
    SIsNone,
    SIsWhole,
    SListLit,
    SLoop,
    SLoopCtrl,
    SMapGet,
    SMapLit,
    SMinMax,
    SMustSucceed,
    SNeg,
    SNoop,
    SNot,
    SOpaque,
    SOrElse,
    SPromise,
    SQuant,
    SRecord,
    SRecordCopy,
    SRemove,
    SReturn,
    SRound,
    SSeq,
    SSetAdj,
    SSetLit,
    SStrConcat,
    SStrFirstLast,
    SStrLen,
    SStrSlice,
    SStrTrim,
    STextTest,
    SThingGroup,
    STry,
    SVar,
    SWhether,
    SWordCount,
    SWorkout,
    _parts,
    detail_of,
)


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


def _differs_in_a_strand(steps, inside=(), called=False, seen=frozenset()):
    """The first sentence of a strand that the native build would carry out differently: (what it is, its line)."""
    for step in steps:
        line = getattr(step, "line", None)
        if isinstance(step, SFail) and step.kind == "end":
            return '"End the program." in a sentence done at the same time as others', line
        if not called and isinstance(step, SReturn):
            return '"Stop." in a sentence done at the same time as others', line
        if not called and isinstance(step, SLoopCtrl) and step.loop_id not in inside:
            return "leaving a loop from a sentence done at the same time as others", line
        detail = detail_of(step)
        if isinstance(step, STry) and step.always_steps and detail.get("may_wait") and not detail.get("cleanup"):
            return '"Either way:" in a sentence done at the same time as others, which can be given up', line
        parts = _parts(step)
        if isinstance(step, SOpaque):
            parts = [part for name in ("steps", "body") if (part := detail.get(name))]
            if getattr(step, "loop", None) is not None and not parts:
                parts = [(step.loop,)]
        loops = inside
        if isinstance(step, SLoop):
            loops = (*inside, step.loop_id)
        elif detail.get("loop_id") is not None:
            loops = (*inside, detail["loop_id"])
        for part in parts:
            if found := _differs_in_a_strand(part, loops, called, seen):
                return found
        if isinstance(step, SCall) and id(step.proc) not in seen:
            body = getattr(step.proc, "sym_body", ())
            if found := _differs_in_a_strand(body, (), True, seen | {id(step.proc)}):
                return found
    return None


def _check_strands(steps):
    if found := _differs_in_a_strand(steps):
        _refuse(*found)


def _quoted(text):
    from .c_program import quoted
    return quoted(text)


def _function(names, answers=False):
    from .c_program import Function
    return Function(names, answers)


@dataclass
class _LoopRef:
    loop_id: int


def _collect_tick_targets(node, tick_key: str, out: list):
    if node is None:
        return
    if isinstance(node, (tuple, list)):
        for item in node:
            _collect_tick_targets(item, tick_key, out)
        return
    d = detail_of(node)
    exact = d.get("exact")
    if isinstance(exact, tuple) and len(exact) == 2 and exact[0] == "tick_start":
        tkey, target = exact[1]
        if tkey == tick_key and target is not None and not any(t == target for t in out):
            out.append(target)
        return
    if isinstance(node, SSeq):
        _collect_tick_targets(node.steps, tick_key, out)
    elif isinstance(node, SIf):
        for cond, body in node.branches:
            _collect_tick_targets(cond, tick_key, out)
            _collect_tick_targets(body, tick_key, out)
        _collect_tick_targets(node.else_steps, tick_key, out)
    elif isinstance(node, SLoop):
        _collect_tick_targets(node.cond, tick_key, out)
        _collect_tick_targets(node.count_expr, tick_key, out)
        _collect_tick_targets(node.source, tick_key, out)
        _collect_tick_targets(node.body, tick_key, out)
    elif isinstance(node, STry):
        _collect_tick_targets(node.body, tick_key, out)
        for _, hbody in node.handlers:
            _collect_tick_targets(hbody, tick_key, out)
        _collect_tick_targets(node.always_steps, tick_key, out)
        _collect_tick_targets(node.retry_count_sym, tick_key, out)
        _collect_tick_targets(node.retry_wait_sym, tick_key, out)
        _collect_tick_targets(d.get("within_sym"), tick_key, out)
        _collect_tick_targets(d.get("while_sym"), tick_key, out)
    elif isinstance(node, SOpaque):
        _collect_tick_targets(node.exprs, tick_key, out)
        _collect_tick_targets(node.loop, tick_key, out)
        _collect_tick_targets(d.get("body"), tick_key, out)
        _collect_tick_targets(d.get("steps"), tick_key, out)
        _collect_tick_targets(d.get("cond"), tick_key, out)
        _collect_tick_targets(d.get("seconds"), tick_key, out)
    elif isinstance(node, (SAssign, SAugAssign)):
        _collect_tick_targets(node.target, tick_key, out)
        _collect_tick_targets(node.expr, tick_key, out)
    elif isinstance(node, (SReturn, SCreate, SRemove, SSetAdj, SCall, SWorkout, SNoop, SFail, SPromise)):
        for attr in ("expr", "args", "fields", "target", "exprs", "conditions", "assumptions"):
            if hasattr(node, attr):
                _collect_tick_targets(getattr(node, attr), tick_key, out)
        for v in d.values():
            if not isinstance(v, (str, int, float, bool, type(None))):
                _collect_tick_targets(v, tick_key, out)
    elif isinstance(node, (SBin, SCmp, SMinMax, SIn, SInColl, SMapGet, SOrElse)):
        for attr in ("left", "right", "value", "collection", "mapping", "key", "expr", "fallback", "needle", "haystack"):
            if hasattr(node, attr):
                _collect_tick_targets(getattr(node, attr), tick_key, out)
    elif isinstance(node, (SNeg, SAbs, SNot, SRound, SIsWhole, SIsNone, SIsKind, SWhether, SField, SAdj, SCollLen, SCollFirst, SStrLen, SWordCount, SStrTrim)):
        for attr in ("inner", "target", "cond", "collection", "text"):
            if hasattr(node, attr):
                _collect_tick_targets(getattr(node, attr), tick_key, out)
    elif isinstance(node, (SBetween, SCond, SStrSlice, SStrFirstLast, STextTest, SCollUpdate, SRecord, SRecordCopy, SListLit, SSetLit, SMapLit, SStrConcat, SBool, SFilter, SQuant, SEachValue, SThingGroup, SMustSucceed)):
        for attr in ("val", "lo", "hi", "cond", "then_expr", "else_expr", "text", "start", "end", "count", "part", "parts", "items", "entries", "fields", "updates", "collection", "source", "expr", "pred", "body"):
            if hasattr(node, attr):
                _collect_tick_targets(getattr(node, attr), tick_key, out)
    else:
        for attr in ("parts", "args", "expr", "left", "right", "inner", "target", "cond", "items", "steps"):
            if hasattr(node, attr):
                _collect_tick_targets(getattr(node, attr), tick_key, out)


class Time:
    """Time and cooperative strands (Wait, Every, Meanwhile, At the same time, Whichever, Try within/while)."""

    supports = frozenset({"timed"})

    def has_time(self):
        return bool(getattr(self.compiler, "timed", False))

    def time_shared(self):
        return bool(getattr(self.compiler, "strands_started", False))

    def _tick_map(self):
        return self.__dict__.setdefault("_active_tick_maps", {})

    def _captured_locals(self):
        items = []
        for slot, expr in self.now.names.items():
            if slot in (PROBLEM, PROBLEM_ERROR):
                continue
            if isinstance(expr, str):
                items.append((slot, expr))
        return items

    def _emit_cond_helper(self, cond_sym, line):
        tag = self.fresh("tcond")
        captured = self._captured_locals()
        env_type = f"{tag}_env"
        if captured:
            fields = [f"    esv *p{i};" for i in range(len(captured))]
            self.declarations.append(f"typedef struct {{\n" + "\n".join(fields) + f"\n}} {env_type};")
        fn_name = f"{tag}_fn"
        head = f"static bool {fn_name}(void *raw)"
        self.declarations.append(head + ";")
        inner_names = {}
        for i, (slot, _) in enumerate(captured):
            inner_names[slot] = f"(*env->p{i})"
        outer, self.now = self.now, _function(inner_names)
        self.now.line = line
        try:
            if captured:
                self.put(f"{env_type} *env = ({env_type} *)raw;")
            else:
                self.put("(void)raw;")
            self.put(f"es_line = {self.line_id(line)};")
            res = self.condition(cond_sym, line)
            self.put(f"bool ok = {res};")
            self.put("es_leave(&f);")
            self.put("return ok;")
            self.functions += self.function_text(head, self.now, -1, False, "")
        finally:
            self.now = outer
        if captured:
            env_var = self.fresh("cenv")
            inits = ", ".join(f"&({expr})" for _, expr in captured)
            self.put(f"{env_type} {env_var} = {{{inits}}};")
            return fn_name, f"&{env_var}"
        return fn_name, "NULL"

    def _emit_strand_body(self, steps, line, *, by_value: bool, extra_slots: tuple = (), loop_obj=None):
        tag = self.fresh("strand")
        captured = self._captured_locals()
        env_type = f"{tag}_env"
        fn_name = f"{tag}_fn"
        free_name = f"{tag}_free"
        has_env = bool(captured or extra_slots)
        if has_env:
            fields = []
            for i in range(len(captured)):
                fields.append(f"    esv v{i};" if by_value else f"    esv *p{i};")
            for j in range(len(extra_slots)):
                fields.append(f"    esv e{j};")
            self.declarations.append(f"typedef struct {{\n" + "\n".join(fields) + f"\n}} {env_type};")
        self.declarations.append(f"static void {fn_name}(void *raw);")
        if has_env:
            self.declarations.append(f"static void {free_name}(void *raw);")
            free_lines = [f"static void {free_name}(void *raw) {{", f"    {env_type} *env = ({env_type} *)raw;"]
            if by_value:
                for i in range(len(captured)):
                    free_lines.append(f"    es_let_go(env->v{i});")
            for j in range(len(extra_slots)):
                free_lines.append(f"    es_let_go(env->e{j});")
            free_lines += ["    free(env);", "}", ""]
            self.functions += free_lines
        inner_names = {}
        for i, (slot, _) in enumerate(captured):
            inner_names[slot] = f"env->v{i}" if by_value else f"(*env->p{i})"
        for j, slot in enumerate(extra_slots):
            inner_names[slot] = f"env->e{j}"
        outer, self.now = self.now, _function(inner_names)
        self.now.line = line
        try:
            if has_env:
                self.put(f"{env_type} *env = ({env_type} *)raw;")
            else:
                self.put("(void)raw;")
            if loop_obj is not None:
                with self.loop(loop_obj):
                    self.statements(steps, line)
                ending = f"stop_{self.loop_name(loop_obj.loop_id)}: __attribute__((unused));\ndone: __attribute__((unused));\nes_leave(&f);"
            else:
                self.statements(steps, line)
                ending = "done: __attribute__((unused));\nes_leave(&f);"
            self.functions += self.function_text(f"static void {fn_name}(void *raw)", self.now, -1, False, ending)
        finally:
            self.now = outer
        return env_type if has_env else None, fn_name, (free_name if has_env else "NULL"), captured

    def _alloc_env(self, env_type, captured, by_value: bool, extra_exprs: tuple = ()):
        if env_type is None:
            return "NULL"
        var = self.fresh("senv")
        self.put(f"{env_type} *{var} = ({env_type} *)calloc(1, sizeof({env_type}));")
        for i, (_, expr) in enumerate(captured):
            if by_value:
                self.put(f"{var}->v{i} = es_hold({expr});")
            else:
                self.put(f"{var}->p{i} = &({expr});")
        for j, expr in enumerate(extra_exprs):
            self.put(f"{var}->e{j} = es_hold({expr});")
        return var

    def time_opaque(self, step, line):
        detail = detail_of(step)
        form = detail.get("time_form")
        if form == "wait_time":
            sec = self.value(detail["seconds"], line)
            self.put(f"es_time_wait({sec});")
            return True
        if form == "wait_until":
            fn_name, env_ptr = self._emit_cond_helper(detail["cond"], line)
            trimmed = line.text.strip() if line is not None else ""
            self.put(f"es_time_wait_until({fn_name}, {env_ptr}, {self.line_id(line)}, {_quoted(trimmed)});")
            return True
        if form == "meanwhile":
            body = detail["body"]
            env_type, fn_name, free_name, captured = self._emit_strand_body(body, line, by_value=True)
            env_ptr = self._alloc_env(env_type, captured, by_value=True)
            self.put(f"es_time_spawn({fn_name}, {free_name}, {env_ptr});")
            return True
        if form in ("together", "whichever"):
            steps = detail["steps"]
            if not steps:
                return True
            _check_strands(steps)
            works_var = self.fresh("works")
            self.put(f"es_strand_work {works_var}[{len(steps)}];")
            for idx, sub in enumerate(steps):
                sub_line = getattr(sub, "line", None) or line
                env_type, fn_name, free_name, captured = self._emit_strand_body((sub,), sub_line, by_value=False)
                env_ptr = self._alloc_env(env_type, captured, by_value=False)
                self.put(f"{works_var}[{idx}] = (es_strand_work){{{fn_name}, {free_name}, {env_ptr}}};")
            call = "es_time_join" if form == "together" else "es_time_race"
            self.put(f"{call}({works_var}, {len(steps)});")
            return True
        if form == "every":
            self._emit_every(step, detail, line)
            return True
        return False

    def _emit_every(self, step, detail, line):
        sec_var = self.now.local()
        self.put(f"es_set(&{sec_var}, {self.value(detail['seconds'], line)});")
        self.put(f"es_line = {self.line_id(line)};")
        self.put(f"es_time_check_every({sec_var});")
        loop_id = detail["loop_id"]
        loop_ref = _LoopRef(loop_id)
        tick_key = detail.get("tick_key")
        tick_targets = []
        if detail.get("tick_used") and tick_key:
            _collect_tick_targets(detail["body"], tick_key, tick_targets)
        tick_locals = []
        for target in tick_targets:
            loc = self.now.local()
            tick_locals.append((target, loc))
        if tick_key and tick_locals:
            self._tick_map()[tick_key] = tick_locals
        try:
            with self.indented("for (;;) {"):
                self.put(f"es_line = {self.line_id(line)};")
                self.put(f"es_time_wait({sec_var});")
                self.put(f"if ({self.condition(detail['cond'], line)}) break;")
                for target, loc in tick_locals:
                    self.put(f"es_set(&{loc}, {self.value(target, line)});")
                self.put("es_tidy(f.pool);")
                with self.loop(loop_ref):
                    self.statements(detail["body"], line)
            self.put(f"stop_{self.loop_name(loop_id)}: __attribute__((unused));")
        finally:
            if tick_key and tick_key in self._tick_map():
                del self._tick_map()[tick_key]

    def exact_tick_start(self, type_, line, tick_key, target):
        entries = self._tick_map().get(tick_key, ())
        for sym, loc in entries:
            if sym == target:
                return loc
        _refuse("a value at the start of this tick", line)

    def for_each_together(self, step, line):
        loop = getattr(step, "loop", None)
        if loop is None or getattr(loop, "kind", None) != "each":
            return False
        detail = detail_of(loop)
        if "group" not in detail or loop.item_slot is None:
            return False
        group = detail["group"]
        if group is None and loop.source is None:
            return False
        limit = detail.get("limit")
        limit_sym = detail.get("limit_sym")
        source = self.now.local()
        self.put(f"es_set(&{source}, {self.group(group, line) if group else self.value(loop.source, line)});")
        self.put("es_tidy(f.pool);")
        if limit is None and limit_sym is None:
            from ._parallel_loops import parallel_loop
            if parallel_loop(self, loop, line, source):
                self.put(f"stop_{self.loop_name(loop.loop_id)}: __attribute__((unused));")
                return True
        _check_strands((loop,))
        pos_slot = detail.get("position")
        extra_slots = (loop.item_slot,) + ((pos_slot,) if pos_slot is not None else ())
        env_type, fn_name, free_name, captured = self._emit_strand_body(
            loop.body, line, by_value=False, extra_slots=extra_slots, loop_obj=loop
        )
        alias_var = self.fresh("alias")
        self.put(f"bool {alias_var} = false;")
        if not group:
            i_var, j_var = self.fresh("ai"), self.fresh("aj")
            with self.indented(f"for (size_t {i_var} = 0; {i_var} < es_size({source}) && !{alias_var}; {i_var}++) {{"):
                self.put(f"esv a_it = es_item({source}, {i_var});")
                self.put("if (a_it.tag != ES_THING) continue;")
                with self.indented(f"for (size_t {j_var} = {i_var} + 1; {j_var} < es_size({source}); {j_var}++) {{"):
                    self.put(f"esv b_it = es_item({source}, {j_var});")
                    self.put(f"if (b_it.tag == ES_THING && a_it.u.object == b_it.u.object) {{ {alias_var} = true; break; }}")
        with self.indented(f"if ({alias_var}) {{", "} else {"):
            at, place = self.fresh("at"), self.temporary("0", "int64_t")
            with self.indented(f"for (size_t {at} = 0; {at} < es_size({source}); {at}++) {{"):
                self.put(f"{place}++;")
                self.store(loop.item_slot, f"es_item({source}, {at})", line, new=True)
                if pos_slot is not None:
                    self.store(pos_slot, f"es_int({place})", line, new=True)
                with self.loop(loop):
                    self.statements(loop.body, line)
            self.put(f"(void){place};")
        with self.indented_again():
            lim_expr = None
            if limit_sym is not None:
                lim_var = self.now.local()
                self.put(f"es_set(&{lim_var}, {self.value(limit_sym, line)});")
                lim_expr = lim_var
            elif limit is not None:
                lim_expr = f"es_int({int(limit)})"
            n_var = self.fresh("sn")
            cnt_var = self.fresh("sc")
            works_var = self.fresh("works")
            at = self.fresh("at")
            place = self.fresh("pos")
            self.put(f"size_t {n_var} = es_size({source});")
            self.put(f"es_strand_work *{works_var} = {n_var} ? (es_strand_work *)calloc({n_var}, sizeof(es_strand_work)) : NULL;")
            self.put(f"size_t {cnt_var} = 0;")
            self.put(f"int64_t {place} = 0;")
            with self.indented(f"for (size_t {at} = 0; {at} < {n_var}; {at}++) {{"):
                self.put(f"esv it = es_item({source}, {at});")
                if group:
                    self.put("if (es_thing_of(it)->removed) continue;")
                self.put(f"{place}++;")
                extras = ("it",) + ((f"es_int({place})",) if pos_slot is not None else ())
                env_ptr = self._alloc_env(env_type, captured, by_value=False, extra_exprs=extras)
                self.put(f"{works_var}[{cnt_var}++] = (es_strand_work){{{fn_name}, {free_name}, {env_ptr}}};")
            guard = self.fresh("wguard")
            self.put(f"es_attempt {guard};")
            self.put(f"es_try(&{guard}, true);")
            with self.indented(f"if (!setjmp({guard}.place)) {{", "} else {"):
                if lim_expr is not None:
                    self.put(f"es_time_join_bounded({works_var}, {cnt_var}, {lim_expr});")
                else:
                    self.put(f"es_time_join({works_var}, {cnt_var});")
                self.put(f"es_tried(&{guard});")
                self.put(f"free({works_var});")
            with self.indented_again():
                self.put(f"es_failed(&{guard});")
                self.put(f"free({works_var});")
                self.put("es_raise_now();")
        self.put(f"stop_{self.loop_name(loop.loop_id)}: __attribute__((unused));")
        return True

    def time_try(self, step, line):
        detail = detail_of(step)
        within_sym = detail.get("within_sym")
        while_sym = detail.get("while_sym")
        while_text = detail.get("while_text")
        may_wait_flag = bool(detail.get("may_wait"))
        has_retry = step.retry_count_sym is not None or step.retry_wait_sym is not None
        needs_time = (
            within_sym is not None
            or while_sym is not None
            or has_retry
            or (self.has_time() and (self.time_shared() or may_wait_flag))
        )
        if not needs_time:
            return False
        cleanup = detail.get("cleanup")
        if cleanup is None:
            _refuse("this kind of Try", line)
        caught = {name for names in step.caught_names for name in names or step.implicit_failures}
        nested = self.now is not self.main or any(what == "try" for what, _ in self.now.leaving)
        if nested and not caught.issuperset(step.implicit_failures):
            _refuse('a "Try within" or "Try while" inside another Try or a verb, '
                    'whose own "If that fails:" does not catch its limit', line)
        if not step.always_steps:
            self._emit_time_attempt(step, detail, line, cleanup)
            return True
        guard = self.fresh("guard")
        self.put(f"es_attempt {guard};")
        self.put(f"es_try(&{guard}, true);")
        with self.indented(f"if (!setjmp({guard}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("either", (step.always_steps, line)), ("try", guard)]
            if cleanup:
                self._emit_time_attempt(step, detail, line, cleanup)
            else:
                self._emit_time_attempt(step, detail, line, cleanup)
            self.now.leaving = self.now.leaving[:-2]
            self.put(f"es_tried(&{guard});")
            self.statements(step.always_steps, line)
        with self.indented_again():
            message, hint, problem = self.keep_problem(guard)
            if cleanup:
                with self.indented("if (es_now.recoverable || es_time_is_abandoned()) {"):
                    self.clean_up(step.always_steps, line)
            else:
                with self.indented("if (es_now.recoverable && !es_time_is_abandoned()) {"):
                    self.statements(step.always_steps, line)
            self.put(f"es_raise(&{problem}, {message}, {hint});")
        return True

    def _emit_time_attempt(self, step, detail, line, cleanup):
        within_sym = detail.get("within_sym")
        while_sym = detail.get("while_sym")
        while_text = detail.get("while_text") or ""
        may_wait_flag = bool(detail.get("may_wait"))
        max_tries = self.fresh("tries")
        delay_var = self.now.local() if step.retry_wait_sym is not None else None
        if step.retry_count_sym is not None:
            rc_val = self.now.local()
            self.put(f"es_set(&{rc_val}, {self.value(step.retry_count_sym, line)});")
            with self.indented(f"if ({rc_val}.tag != ES_NUMBER || {rc_val}.den != 1 || {rc_val}.u.num < 1) {{"):
                self.put(
                    f'esv parts[] = {{es_words("\\"Try up to\\" needs a whole number of at least 1, not "), '
                    f'es_show({rc_val}, \'n\'), es_words(".")}};'
                )
                self.put("es_fail(es_join(parts, 3), es_nothing(), ES_T_COUNT, true);")
            self.put(f"int64_t {max_tries} = {rc_val}.u.num;")
        else:
            self.put(f"int64_t {max_tries} = 1;")
        if delay_var is not None:
            self.put(f"es_set(&{delay_var}, {self.value(step.retry_wait_sym, line)});")
            with self.indented(f"if (es_compare({delay_var}, es_int(0)) < 0) {{"):
                self.put('es_fail(es_words("The wait between attempts cannot be negative."), es_nothing(), ES_T_ROUNDING, true);')

        tidx = self.fresh("tidx")
        with self.indented(f"for (int64_t {tidx} = 0; {tidx} < {max_tries}; {tidx}++) {{"):
            lim_var = self.fresh("lim")
            hold_var = self.fresh("hold")
            use_hold = self.time_shared() and may_wait_flag
            if within_sym is not None or while_sym is not None:
                sec_expr = self.value(within_sym, line) if within_sym is not None else "es_nothing()"
                has_sec = "true" if within_sym is not None else "false"
                if while_sym is not None:
                    cfn, cenv = self._emit_cond_helper(while_sym, line)
                else:
                    cfn, cenv = "NULL", "NULL"
                self.put(
                    f"es_limit_t *{lim_var} = es_time_limit_push({has_sec}, {sec_expr}, {cfn}, {cenv}, "
                    f"{_quoted(while_text)}, {self.line_id(line)});"
                )
            else:
                self.put(f"es_limit_t *{lim_var} = NULL;")
            begins, outside = len(self.now.lines), dict(self._captured_locals())
            self.written.append(set())
            self.put(f"es_hold_guard {hold_var} = es_time_hold_begin({'true' if use_hold else 'false'});")
            attempt = self.fresh("attempt")
            self.put(f"es_attempt {attempt};")
            keeps_undo = "true" if (cleanup or use_hold) else "false"
            self.put(f"es_try(&{attempt}, {keeps_undo});")
            commit_fail = self.fresh("cfail")
            self.put(f"bool {commit_fail} = false;")
            with self.indented(f"if (!setjmp({attempt}.place)) {{", "} else {"):
                self.now.leaving = self.now.leaving + [("try", attempt)]
                self.now.trying += 1
                self.put(f"es_time_limit_check({lim_var});")
                self.statements(step.body, line)
                changed = self.written.pop()
                before = [(place, self.now.local()) for slot, place in outside.items()
                          if use_hold and not cleanup and slot in changed]
                self.now.trying -= 1
                self.now.leaving = self.now.leaving[:-1]
                self.put(f"es_tried(&{attempt});")
                self.put(f"es_time_limit_pop({lim_var});")
                if use_hold:
                    cguard = self.fresh("cguard")
                    self.put(f"es_attempt {cguard};")
                    self.put(f"es_try(&{cguard}, true);")
                    with self.indented(f"if (!setjmp({cguard}.place)) {{", "} else {"):
                        self.put(f"es_time_hold_end({hold_var}, true);")
                        self.put(f"es_tried(&{cguard});")
                        self.put("break;")
                    with self.indented_again():
                        self.put(f"es_failed(&{cguard});")
                        self._put_back(before)
                        self.put(f"{commit_fail} = true;")
                else:
                    self.put("break;")
            with self.indented_again():
                message, hint, problem = self.keep_problem(attempt)
                self.put(f"es_time_limit_pop({lim_var});")
                if use_hold:
                    self.put(f"es_time_hold_end({hold_var}, {'true' if cleanup else 'false'});")
                    self._put_back(before)
                self.put("if (es_time_is_abandoned() || !es_now.recoverable) es_raise_now();")
                self.put(f"if (!es_time_matches_limit({lim_var})) es_raise_now();")
                self.put(f"{commit_fail} = true;")
            indent = "    " * self.now.depth
            self.now.lines[begins:begins] = [f"{indent}es_set(&{kept}, {place});" for place, kept in before]
            with self.indented(f"if ({commit_fail}) {{"):
                self._emit_retry_or_handle(step, tidx, max_tries, delay_var, line)
            self.put(f"(void){lim_var}; (void){hold_var};")

    def _put_back(self, before):
        for place, kept in before:
            self.put(f"es_set(&{place}, {kept});")

    def _emit_retry_or_handle(self, step, tidx, max_tries, delay_var, line):
        msg_var = self.now.local()
        hint_var = self.now.local()
        prob_var = self.fresh("prob")
        self.put(f"es_set(&{msg_var}, es_now.message);")
        self.put(f"es_set(&{hint_var}, es_now.hint);")
        self.put(f"es_problem {prob_var} = es_now;")
        self.put(f"(void){prob_var};")
        if step.handlers:
            match_parts = [self.caught(names, prob_var) for names in step.caught_names]
            any_match = " || ".join(f"({p})" for p in match_parts)
        else:
            any_match = "true"
        with self.indented(f"if ({tidx} + 1 < {max_tries} && ({any_match})) {{"):
            if delay_var is not None:
                self.put(f"es_time_wait_delay({delay_var});")
            self.put("continue;")
        for (_, body), names in zip(step.handlers, step.caught_names):
            with self.indented(f"if ({self.caught(names, prob_var)}) {{", "} else {"):
                saved = dict(self.now.names)
                self.now.names[PROBLEM] = msg_var
                self.now.names[PROBLEM_ERROR] = (msg_var, hint_var, prob_var)
                self.statements(body, line)
                self.now.names = saved
                self.put("break;")
        self.now.depth += 1
        self.put(f"es_raise(&{prob_var}, {msg_var}, {hint_var});")
        self.now.depth -= 1
        for _ in step.handlers:
            self.put("}")

    def time_first_values(self):
        if not self.has_time():
            return []
        shared = "true" if self.time_shared() else "false"
        return [f"    es_time_init(g, {len(self.globals)}, {shared});"]
