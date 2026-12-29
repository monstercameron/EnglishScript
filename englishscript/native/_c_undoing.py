from __future__ import annotations

from ..compiler import PROBLEM, PROBLEM_ERROR, SOutput, base
from ..prover import SVar, detail_of


def _refuse(what, line=None):
    from .c_program import refuse
    refuse(what, line)


def _quoted(text):
    from .c_program import quoted
    return quoted(text)


class Undoing:
    """Atomic groups, retry loops, removal with contents, type limits and simple counterfactuals."""

    supports = frozenset()

    def other_tables(self):
        out = list(super().other_tables())
        entries = []
        for kind in self.kinds:
            for name in self.fields:
                ftype = kind.fields.get(name)
                plain = base(self.compiler.runtime_type(ftype)) if ftype is not None else ""
                entries.append(str(self.kind_ids[plain]) if plain in self.kind_ids else "-1")
        out.append(f"const short es_field_kinds[] = {{{', '.join(entries) or '-1'}}};")
        return out

    def statement_SAtomic(self, step, line):
        attempt = self.fresh("atomic")
        self.put(f"es_attempt {attempt};")
        self.put(f"es_try(&{attempt}, false);")
        with self.indented(f"if (!setjmp({attempt}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("try", attempt)]
            self.now.trying += 1
            self.statements(step.body, line)
            self.now.trying -= 1
            self.now.leaving = self.now.leaving[:-1]
            self.put(f"es_tried(&{attempt});")
        with self.indented_again():
            self.put(f"es_failed(&{attempt});")
            self.put("es_raise_now();")

    def statement_SRefinementCheck(self, step, line):
        if step.sym_fn is None or step.val_sym is None:
            _refuse("this type limit", line)
        ref = self.compiler.refinements.get(step.ref_name)
        if ref is None:
            _refuse("this type limit", line)
        base_t = ref.base_type
        letter = self.shown_as(base_t, line)
        val = self.temporary(self.value(step.val_sym, line))
        slot = f"\0ref:{self.fresh()}"
        self.now.names[slot] = val
        try:
            check_sym = step.sym_fn(SVar(slot, "", base_t))
            if check_sym is None:
                _refuse("this type limit", line)
            tail = _quoted(f" does not fit {step.ref_desc}: {step.rule_text}.")
            if step.optional:
                with self.indented(f"if ({val}.tag != ES_NOTHING) {{"):
                    cond = self.condition(check_sym, line)
                    with self.indented(f"if (!({cond})) {{"):
                        parts = self.fresh("parts")
                        self.put(f"esv {parts}[] = {{es_show({val}, '{letter}'), es_words({tail})}};")
                        self.put(f"es_fail(es_join({parts}, 2), es_nothing(), ES_T_RULE, true);")
            else:
                cond = self.condition(check_sym, line)
                with self.indented(f"if (!({cond})) {{"):
                    parts = self.fresh("parts")
                    self.put(f"esv {parts}[] = {{es_show({val}, '{letter}'), es_words({tail})}};")
                    self.put(f"es_fail(es_join({parts}, 2), es_nothing(), ES_T_RULE, true);")
        finally:
            self.now.names.pop(slot, None)

    def statement_SUndoStep(self, step, line):
        _refuse("undoing named steps", line)

    def statement_SSuppose(self, step, line):
        from .c_program import nodes
        if any(type(node) is SOutput and node.to_error for node in nodes(step.body)):
            _refuse("writing to the error stream inside Suppose or Imagine", line)
        if step.return_slot is not None:
            _refuse("returning values from Imagine blocks", line)
        attempt = self.fresh("suppose")
        saved_leaving = self.now.leaving
        self.put(f"es_attempt {attempt};")
        self.put(f"es_try(&{attempt}, false);")
        with self.indented(f"if (!setjmp({attempt}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("undo", attempt)]
            self.now.trying += 1
            self.statements(step.body, line)
            self.now.trying -= 1
            self.now.leaving = saved_leaving
            self.put(f"es_failed(&{attempt});")
        with self.indented_again():
            self.put(f"es_failed(&{attempt});")
            self.put("es_raise_now();")

    def try_with_retries(self, step, line):
        if step.retry_wait_sym is not None:
            _refuse("waiting between Try attempts", line)
        lower = line.text.strip().rstrip(":").strip().lower()
        if not lower.startswith("try up to ") or " within " in lower or " while " in lower:
            _refuse("this kind of Try", line)
        if not step.always_steps:
            self.retry_attempt(step, line)
            return
        cleanup = detail_of(step).get("cleanup")
        if cleanup is None:
            _refuse("this kind of Try", line)
        guard = self.fresh("guard")
        self.put(f"es_attempt {guard};")
        self.put(f"es_try(&{guard}, true);")
        with self.indented(f"if (!setjmp({guard}.place)) {{", "} else {"):
            self.now.leaving = self.now.leaving + [("either", (step.always_steps, line)), ("try", guard)]
            self.retry_attempt(step, line)
            self.now.leaving = self.now.leaving[:-2]
            self.put(f"es_tried(&{guard});")
            self.statements(step.always_steps, line)
        with self.indented_again():
            message, hint, problem = self.keep_problem(guard)
            with self.indented("if (es_now.recoverable) {"):
                if cleanup:
                    self.clean_up(step.always_steps, line)
                else:
                    self.statements(step.always_steps, line)
            self.put(f"es_raise(&{problem}, {message}, {hint});")

    def number_the_attempt(self, step, index):
        slot = detail_of(step).get("attempt_slot")
        if slot is not None:
            self.now.names[slot] = self.now.local()
            self.put(f"es_set(&{self.now.names[slot]}, es_int({index} + 1));")

    def retry_attempt(self, step, line):
        max_tries = self.temporary(f"es_retry_count({self.value(step.retry_count_sym, line)})", "int64_t")
        idx = self.fresh("try_idx")
        with self.indented(f"for (int64_t {idx} = 0; {idx} < {max_tries}; {idx}++) {{"):
            attempt = self.fresh("attempt")
            self.number_the_attempt(step, idx)
            self.put(f"es_attempt {attempt};")
            self.put(f"es_try(&{attempt}, false);")
            with self.indented(f"if (!setjmp({attempt}.place)) {{", "} else {"):
                self.now.leaving = self.now.leaving + [("try", attempt)]
                self.now.trying += 1
                self.statements(step.body, line)
                self.now.trying -= 1
                self.now.leaving = self.now.leaving[:-1]
                self.put(f"es_tried(&{attempt});")
                self.put("break;")
            with self.indented_again():
                message, hint, problem = self.keep_problem(attempt)
                self.put("if (!es_now.recoverable) es_raise_now();")
                self.put(f"if ({idx} + 1 < {max_tries} && {self.worth_another_attempt(step)}) continue;")
                for (_, body), names in zip(step.handlers, step.caught_names):
                    with self.indented(f"if ({self.caught(names)}) {{", "} else {"):
                        saved = dict(self.now.names)
                        self.now.names[PROBLEM] = message
                        self.now.names[PROBLEM_ERROR] = (message, hint, problem)
                        self.statements(body, line)
                        self.now.names = saved
                        self.put("break;")
                self.now.depth += 1
                self.put("es_raise_now();")
                self.now.depth -= 1
                for _ in step.handlers:
                    self.put("}")

    def remove_everything_inside(self, step, line):
        self.put(f"es_remove_thing_and_inside({self.value(step.target, line)});")
