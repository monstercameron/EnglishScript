from dataclasses import dataclass
from fractions import Fraction
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source, prove_source
from englishscript.compiler import Compiler, Program, read_source
from englishscript.lexer import EnglishError
from englishscript.prover import (
    SAbs,
    SAnswer,
    SAssign,
    SAugAssign,
    SBin,
    SBool,
    SCall,
    SCmp,
    SConst,
    SCreate,
    SFail,
    SField,
    SIf,
    SLoop,
    SNeg,
    SNoop,
    SNot,
    SOldField,
    SOldVar,
    SPromise,
    SReturn,
    SSeq,
    STry,
    SVar,
    SWhether,
    SWorkout,
)
from englishscript.runtime import Thing


ROOT = Path(__file__).resolve().parents[1]
SEMANTICS_LEAN = ROOT / "lean" / "Semantics.lean"


class UnsupportedSemanticsFragment(ValueError):
    """Raised when a compiled EnglishScript sym tree uses a construct outside lean/Semantics.lean."""


def _lean_str(value: str) -> str:
    escaped = (
        value.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def _lean_rat(value) -> str:
    frac = Fraction(value)
    return f"(mkRat ({frac.numerator} : Int) ({frac.denominator} : Nat))"


def _lean_list(items) -> str:
    return "[" + ", ".join(items) + "]"


class SymToLeanTranslator:
    """Translate compiled EnglishScript symbolic trees into EnglishScriptSemantics Lean terms."""

    def __init__(self, compiler):
        self.compiler = compiler
        self.kind_names = set(getattr(compiler, "kinds", {}).keys())
        self._verb_ids = {}
        self._verbs = []
        self._workout_ids = {}
        self._workouts = []
        self._active_defs = set()

    def _verb_name(self, proc) -> str:
        key = id(proc)
        if key not in self._verb_ids:
            idx = len(self._verb_ids)
            name = f"verb_{idx}_{proc.verb}"
            self._verb_ids[key] = name
            if key in self._active_defs:
                raise UnsupportedSemanticsFragment(f"recursive Proc({proc.verb}) is outside the Lean semantics fragment")
            self._active_defs.add(key)
            try:
                pre = self.translate_expr(proc.pre_sym) if getattr(proc, "pre_sym", None) is not None else "(.const (.bool true))"
                post = self.translate_expr(proc.post_sym) if getattr(proc, "post_sym", None) is not None else "(.const (.bool true))"
                body_syms = tuple(getattr(step, "sym", None) for step in (proc.body or ()))
                body = self.translate_seq(body_syms)
                params = _lean_list(_lean_str(p.name) for p in proc.params)
                returns = "true" if getattr(proc, "return_type", None) is not None else "false"
                self._verbs.append(
                    f"{{ name := {_lean_str(name)}, params := {params}, pre := {pre}, post := {post}, body := {body}, returnsValue := {returns} }}"
                )
            finally:
                self._active_defs.discard(key)
        return self._verb_ids[key]

    def _workout_name(self, workout) -> str:
        key = id(workout)
        if key not in self._workout_ids:
            idx = len(self._workout_ids)
            name = f"workout_{idx}_{workout.name}"
            self._workout_ids[key] = name
            if key in self._active_defs:
                raise UnsupportedSemanticsFragment(f"recursive Workout({workout.name}) is outside the Lean semantics fragment")
            self._active_defs.add(key)
            try:
                pre = self.translate_expr(workout.pre_sym) if getattr(workout, "pre_sym", None) is not None else "(.const (.bool true))"
                post = self.translate_expr(workout.post_sym) if getattr(workout, "post_sym", None) is not None else "(.const (.bool true))"
                body_syms = tuple(getattr(step, "sym", None) for step in (workout.body or ()))
                body = self.translate_seq(body_syms)
                params = _lean_list(_lean_str(p.name) for p in workout.params)
                self._workouts.append(
                    f"{{ name := {_lean_str(name)}, params := {params}, pre := {pre}, post := {post}, body := {body} }}"
                )
            finally:
                self._active_defs.discard(key)
        return self._workout_ids[key]

    def translate_expr(self, node) -> str:
        if node is None:
            raise UnsupportedSemanticsFragment("None expression is outside the Lean semantics fragment")
        if isinstance(node, SConst):
            if node.type_ == "number" and isinstance(node.value, (int, Fraction)) and not isinstance(node.value, bool):
                return f"(.const (.num {_lean_rat(node.value)}))"
            if node.type_ == "yes or no" and isinstance(node.value, bool):
                return f"(.const (.bool {'true' if node.value else 'false'}))"
            if node.type_ == "text" and isinstance(node.value, str):
                return f"(.const (.text {_lean_str(node.value)}))"
            if node.type_ in self.kind_names and isinstance(node.value, str):
                return f"(.const (.thing {_lean_str(node.value)}))"
            raise UnsupportedSemanticsFragment(f"SConst(type_={node.type_!r}) is outside the Lean semantics fragment")
        if isinstance(node, SVar):
            if not isinstance(node.slot, str):
                raise UnsupportedSemanticsFragment(f"SVar(slot={node.slot!r}) is outside the Lean semantics fragment")
            return f"(.var {_lean_str(node.slot)})"
        if isinstance(node, SOldVar):
            if not isinstance(node.slot, str):
                raise UnsupportedSemanticsFragment(f"SOldVar(slot={node.slot!r}) is outside the Lean semantics fragment")
            return f"(.oldVar {_lean_str(node.slot)})"
        if isinstance(node, SField):
            return f"(.field {self.translate_expr(node.target)} {_lean_str(node.prop)})"
        if isinstance(node, SOldField):
            return f"(.oldField {self.translate_expr(node.target)} {_lean_str(node.prop)})"
        if isinstance(node, SAnswer):
            return ".answer"
        if isinstance(node, SNeg):
            return f"(.neg {self.translate_expr(node.inner)})"
        if isinstance(node, SAbs):
            return f"(.abs {self.translate_expr(node.inner)})"
        if isinstance(node, SBin):
            op_map = {"+": ".add", "-": ".sub", "*": ".mul", "/": ".div"}
            if node.op not in op_map:
                raise UnsupportedSemanticsFragment(f"SBin(op={node.op!r}) is outside the Lean semantics fragment")
            return f"(.bin {op_map[node.op]} {self.translate_expr(node.left)} {self.translate_expr(node.right)})"
        if isinstance(node, SCmp):
            op_map = {"==": ".eq", "!=": ".ne", "<": ".lt", "<=": ".le", ">": ".gt", ">=": ".ge"}
            if node.op not in op_map:
                raise UnsupportedSemanticsFragment(f"SCmp(op={node.op!r}) is outside the Lean semantics fragment")
            return f"(.cmp {op_map[node.op]} {self.translate_expr(node.left)} {self.translate_expr(node.right)})"
        if isinstance(node, SNot):
            return f"(.not {self.translate_expr(node.inner)})"
        if isinstance(node, SBool):
            if node.op not in ("and", "or") or not node.parts:
                raise UnsupportedSemanticsFragment(f"SBool(op={node.op!r}) is outside the Lean semantics fragment")
            ctor = ".and" if node.op == "and" else ".or"
            acc = self.translate_expr(node.parts[0])
            for part in node.parts[1:]:
                acc = f"({ctor} {acc} {self.translate_expr(part)})"
            return acc
        if isinstance(node, SWhether):
            return self.translate_expr(node.cond)
        if isinstance(node, SWorkout):
            wname = self._workout_name(node.workout)
            args = _lean_list(self.translate_expr(arg) for arg in node.args)
            return f"(.workout {_lean_str(wname)} {args})"
        raise UnsupportedSemanticsFragment(f"{type(node).__name__} is outside the Lean semantics fragment")

    def translate_stmt(self, node) -> str:
        if node is None:
            raise UnsupportedSemanticsFragment("None statement is outside the Lean semantics fragment")
        if type(node) is SNoop:
            return ".skip"
        if type(node) is SSeq:
            return self.translate_seq(node.steps)
        if isinstance(node, SAssign):
            if getattr(node, "lifecycle_spec", None) is not None:
                raise UnsupportedSemanticsFragment("SAssign with lifecycle_spec is outside the Lean semantics fragment")
            if node.target_kind == "var":
                if not isinstance(node.target, str):
                    raise UnsupportedSemanticsFragment(f"SAssign(target={node.target!r}) is outside the Lean semantics fragment")
                is_let = "true" if bool(node.name) else "false"
                return f"(.assignVar {_lean_str(node.target)} {self.translate_expr(node.expr)} {is_let})"
            if node.target_kind == "field":
                if not isinstance(node.prop, str):
                    raise UnsupportedSemanticsFragment(f"SAssign(prop={node.prop!r}) is outside the Lean semantics fragment")
                return f"(.assignField {self.translate_expr(node.target)} {_lean_str(node.prop)} {self.translate_expr(node.expr)})"
            raise UnsupportedSemanticsFragment(f"SAssign(target_kind={node.target_kind!r}) is outside the Lean semantics fragment")
        if isinstance(node, SAugAssign):
            op_map = {"+": ".add", "-": ".sub"}
            if node.op not in op_map:
                raise UnsupportedSemanticsFragment(f"SAugAssign(op={node.op!r}) is outside the Lean semantics fragment")
            rhs = self.translate_expr(node.expr)
            if node.target_kind == "var":
                if not isinstance(node.target, str):
                    raise UnsupportedSemanticsFragment(f"SAugAssign(target={node.target!r}) is outside the Lean semantics fragment")
                combined = f"(.bin {op_map[node.op]} (.var {_lean_str(node.target)}) {rhs})"
                return f"(.assignVar {_lean_str(node.target)} {combined} false)"
            if node.target_kind == "field":
                target_lean = self.translate_expr(node.target)
                combined = f"(.bin {op_map[node.op]} (.field {target_lean} {_lean_str(node.prop)}) {rhs})"
                return f"(.assignField {target_lean} {_lean_str(node.prop)} {combined})"
            raise UnsupportedSemanticsFragment(f"SAugAssign(target_kind={node.target_kind!r}) is outside the Lean semantics fragment")
        if isinstance(node, SCreate):
            if node.adjs:
                raise UnsupportedSemanticsFragment("SCreate with stored adjectives is outside the Lean semantics fragment")
            if not isinstance(node.thing_key, str):
                raise UnsupportedSemanticsFragment("SCreate without a named thing_key is outside the Lean semantics fragment")
            if node.slot is not None:
                raise UnsupportedSemanticsFragment("SCreate with local slot binding is outside the Lean semantics fragment")
            fields = _lean_list(f"({_lean_str(k)}, {self.translate_expr(v)})" for k, v in node.fields)
            return f"(.createThing {_lean_str(node.thing_key)} {fields})"
        if isinstance(node, SIf):
            acc = self.translate_seq(node.else_steps)
            for cond, branch_steps in reversed(node.branches):
                acc = f"(.ifElse {self.translate_expr(cond)} {self.translate_seq(branch_steps)} {acc})"
            return acc
        if isinstance(node, SLoop):
            if node.kind == "repeat":
                if node.count_expr is None:
                    raise UnsupportedSemanticsFragment("SLoop(repeat) without count_expr is outside the Lean semantics fragment")
                inv_lean = f"(some {self.translate_expr(node.invariant)})" if node.invariant is not None else "none"
                return f"(.repeatN {self.translate_expr(node.count_expr)} {inv_lean} {self.translate_seq(node.body)})"
            if node.kind == "while":
                if node.cond is None or node.invariant is None or len(node.decreases_exprs) != 1:
                    raise UnsupportedSemanticsFragment(
                        "SLoop(while) requires a condition, an invariant, and one decreasing measure in the Lean semantics fragment"
                    )
                measure_expr = node.decreases_exprs[0][0] if isinstance(node.decreases_exprs[0], tuple) else node.decreases_exprs[0]
                return (
                    f"(.whileLoop {self.translate_expr(node.cond)} "
                    f"{self.translate_expr(node.invariant)} "
                    f"{self.translate_expr(measure_expr)} "
                    f"{self.translate_seq(node.body)})"
                )
            raise UnsupportedSemanticsFragment(f"SLoop(kind={node.kind!r}) is outside the Lean semantics fragment")
        if isinstance(node, SCall):
            vname = self._verb_name(node.proc)
            args = _lean_list(self.translate_expr(arg) for arg in node.args)
            if node.ret_target is not None and not (isinstance(node.ret_target, tuple) and node.ret_target[0] == "var"):
                raise UnsupportedSemanticsFragment(f"SCall(ret_target={node.ret_target!r}) is outside the Lean semantics fragment")
            if node.ret_slot is not None:
                if not isinstance(node.ret_slot, str):
                    raise UnsupportedSemanticsFragment(f"SCall(ret_slot={node.ret_slot!r}) is outside the Lean semantics fragment")
                ret_opt = f"(some {_lean_str(node.ret_slot)})"
                is_let = "true" if bool(node.ret_name) else "false"
            else:
                ret_opt = "none"
                is_let = "false"
            return f"(.callVerb {_lean_str(vname)} {args} {ret_opt} {is_let})"
        if isinstance(node, SReturn):
            if node.is_stop or node.expr is None:
                return "(.returnVal none)"
            return f"(.returnVal (some {self.translate_expr(node.expr)}))"
        if isinstance(node, STry):
            if node.always_steps or node.retry_count_sym is not None or node.retry_wait_sym is not None:
                raise UnsupportedSemanticsFragment("STry with always/retry clauses is outside the Lean semantics fragment")
            if len(node.handlers) > 1:
                raise UnsupportedSemanticsFragment("STry with multiple handlers is outside the Lean semantics fragment")
            if node.handlers:
                clause_name, handler_steps = node.handlers[0]
                if clause_name is not None:
                    raise UnsupportedSemanticsFragment(f"STry with filtered handler {clause_name!r} is outside the Lean semantics fragment")
                handler_lean = self.translate_seq(handler_steps)
            else:
                handler_lean = ".skip"
            return f"(.tryCatch {self.translate_seq(node.body)} {handler_lean})"
        if isinstance(node, SFail):
            return ".fail"
        if isinstance(node, SPromise):
            if node.assumptions:
                raise UnsupportedSemanticsFragment("SPromise with assumptions is outside the Lean semantics fragment")
            return f"(.promise {self.translate_expr(node.cond)})"
        raise UnsupportedSemanticsFragment(f"{type(node).__name__} is outside the Lean semantics fragment")

    def translate_seq(self, steps) -> str:
        result = ".skip"
        for step in reversed(steps):
            result = f"(.seq {self.translate_stmt(step)} {result})"
        return result

    def translate_program(self, program: Program) -> str:
        if getattr(self.compiler, "reactive", False) or getattr(self.compiler, "has_keeps_or_settled", False):
            raise UnsupportedSemanticsFragment("reactive Keep/Whenever program is outside the Lean semantics fragment")
        if any(getattr(k, "rules", ()) or getattr(k, "history_rules", ()) for k in self.compiler.kinds.values()):
            raise UnsupportedSemanticsFragment("kind rules are outside the Lean semantics fragment")
        main_stmt = self.translate_seq(tuple(getattr(step, "sym", None) for step in program.steps))
        verbs_lean = _lean_list(self._verbs)
        workouts_lean = _lean_list(self._workouts)
        return f"{{ env := {{ verbs := {verbs_lean}, workouts := {workouts_lean} }}, main := {main_stmt} }}"


def compile_without_promise_gate(source: str) -> Program:
    compiler = Compiler()
    lines = read_source(
        compiler.prepare_source(source, compiler.main),
        unit=compiler.main,
        source_map=compiler.main.source_map,
    )
    steps = compiler.program(lines)
    compiler.check_conflicts()
    compiler.main.source = source
    return Program(steps, compiler.notes, compiler)


def translate_source_to_lean(source: str) -> tuple[Program, str]:
    program = compile_without_promise_gate(source)
    translator = SymToLeanTranslator(program.compiler)
    lean_program = translator.translate_program(program)
    return program, lean_program


@dataclass(frozen=True)
class SemanticsCase:
    name: str
    source: str
    watch_vars: tuple[str, ...]
    watch_fields: tuple[tuple[str, str], ...] = ()


def _format_py_val(value) -> str:
    if isinstance(value, bool):
        return f"B:{'true' if value else 'false'}"
    if isinstance(value, (int, Fraction)):
        frac = Fraction(value)
        return f"N:{frac.numerator}/{frac.denominator}"
    if isinstance(value, str):
        return f"T:{value}"
    if isinstance(value, Thing):
        return f"H:{value.name.lower()}"
    return f"OTHER:{value!r}"


def _build_differential_cases() -> list[SemanticsCase]:
    cases = []

    for idx, (a, b, flag, tag, expect_bad) in enumerate([
        ("3", "1.5", "yes", "red", False),
        ("2.5", "0.5", "no", "red", False),
        ("-4", "1.25", "yes", "blue", False),
        ("0", "2.25", "yes", "red", True),
        ("7", "-3.5", "no", "blue", True),
        ("1.5", "1.5", "yes", "red", False),
        ("5", "2", "yes", "green", False),
        ("-1.5", "-0.5", "no", "red", False),
        ("10", "4", "yes", "red", True),
        ("0.25", "0.75", "yes", "red", False),
        ("6", "1.5", "no", "blue", False),
        ("9", "3", "yes", "blue", True),
    ]):
        promise_val = "999" if expect_bad else "total"
        src = f'''Use structured English.
Let left be {a}.
Let right be {b}.
Let flag (yes or no) be {flag}.
Let tag be "{tag}".
Let total be left plus right.
If flag is yes and tag is "red":
  Set total to total times 2.
Otherwise if tag is "blue" or not (flag is yes):
  Set total to total minus right.
Otherwise:
  Set total to left divided by 2.
Let same (yes or no) be no.
If tag is "red":
  Set same to yes.
In every case, total is {promise_val}.
'''
        cases.append(SemanticsCase(f"arith_bool_text_{idx}", src, ("left", "right", "total", "same", "tag")))

    for n in range(6):
        for step in (1, 2):
            bad = (n == 3 and step == 2)
            inv = "total is at least 0" if not bad else "total is at most 2"
            src = f'''Use structured English.
Let total be 0.
Repeat {n} times:
  Each time round, {inv}.
  Add {step} to total.
In every case, total is at least 0.
'''
            cases.append(SemanticsCase(f"repeat_{n}_step_{step}", src, ("total",)))

    for bad_count in ("-2", "1.5"):
        src = f'''Use structured English.
Let k be {bad_count}.
Let total be 5.
Try:
  Repeat k times:
    Add 1 to total.
If that fails:
  Add 10 to total.
In every case, total is 15.
'''
        cases.append(SemanticsCase(f"repeat_bad_caught_{bad_count.replace('.', '_').replace('-', 'm')}", src, ("total",)))

    for start, dec, stop_at, bad_inv in [
        ("4", "1", "1", False),
        ("6", "2", "1", False),
        ("1.5", "1", "0", False),
        ("3.5", "1", "0", False),
        ("0", "1", "1", False),
        ("3", "0.5", "0", False),
        ("4", "1", "1", True),
        ("5", "2", "1", True),
    ]:
        cond = f"n is at least {stop_at}" if stop_at == "1" else "n is more than 0"
        inv = "total is at least 0 and n is at least -1" if not bad_inv else "total is at most 1"
        src = f'''Use structured English.
Let n be {start}.
Let total be 0.
While {cond}:
  Each time round, {inv}.
  Each time round, n gets smaller.
  Add 1 to total.
  Subtract {dec} from n.
In every case, total is at least 0.
'''
        cases.append(SemanticsCase(
            f"while_{start.replace('.', '_')}_dec_{dec.replace('.', '_')}_{'bad' if bad_inv else 'ok'}",
            src, ("n", "total"),
        ))

    for val, delta, expect_pre_fail, expect_post_fail in [
        ("4", "2", False, False),
        ("0", "1.5", False, False),
        ("3.5", "0.5", False, False),
        ("-2", "1", True, False),
        ("4", "-1", True, False),
        ("4", "2", False, True),
    ]:
        post_expr = "the answer is at least amount" if not expect_post_fail else "the answer is less than amount"
        src = f'''Use structured English.
To work out the scaled (number) of a base (number):
  This value works only when base is at least 0.
  By the end, the answer is at least 0.
  The answer is base times 1.5.

To bump an amount (number) by a delta (number), giving (number):
  This verb works only when amount is at least 0 and delta is at least 0.
  By the end, {post_expr}.
  The answer is amount plus delta.

Let s be the scaled of {val}.
Bump {val} by {delta} and let y be the result.
In every case, s is at least 0.
'''
        cases.append(SemanticsCase(
            f"verb_workout_{val}_{delta}_{expect_pre_fail}_{expect_post_fail}",
            src, ("s", "y"),
        ))

    for init1, init2, add1, add2, use_alias in [
        ("5", "10", "3", "4", True),
        ("1.5", "2.5", "0.5", "1.5", True),
        ("0", "0", "7", "2", True),
        ("8", "3", "2", "1", False),
        ("4", "4", "6", "0", True),
    ]:
        target_call = "alias" if use_alias else "First"
        src = f'''Use structured English.
A counter has a count (number) and a note (text).
There is a counter called First whose count is {init1} and whose note is "init".
There is a counter called Second whose count is {init2} and whose note is "other".

To advance a box (counter) by a delta (number):
  This verb works only when delta is at least 0 and the box's count is at least 0.
  By the end, the box's count is the box's count as it was plus delta.
  Add delta to the box's count.

Let alias be First.
Advance {target_call} by {add1}.
Add {add2} to Second's count.
Set alias's note to "done".
Let same box (yes or no) be no.
If First is alias and First is not Second:
  Set same box to yes.
In every case, First's count is at least {init1}.
In every case, same box is yes.
'''
        cases.append(SemanticsCase(
            f"thing_alias_{init1}_{init2}_{add1}_{add2}_{use_alias}",
            src,
            ("same box",),
            (("first", "count"), ("first", "note"), ("second", "count"), ("second", "note")),
        ))

    for mode in ("fail_rollback", "div_zero_rollback", "nested_try", "try_succeeds", "pre_fail_not_caught"):
        if mode == "fail_rollback":
            src = '''Use structured English.
A counter has a count (number).
There is a counter called First whose count is 5.
Let alias be First.
Let x be 1.
Try:
  Set x to 99.
  Set alias's count to 88.
  Fail because "abort".
If that fails:
  Add 10 to x.
In every case, x is 11.
In every case, First's count is 5.
'''
            cases.append(SemanticsCase("try_fail_rollback", src, ("x",), (("first", "count"),)))
        elif mode == "div_zero_rollback":
            src = '''Use structured English.
A counter has a count (number).
There is a counter called First whose count is 7.
Let x be 2.
Let denom be 0.
Try:
  Set x to 50.
  Set First's count to 40.
  Set x to 10 divided by denom.
If that fails:
  Add 3 to First's count.
In every case, x is 2.
In every case, First's count is 10.
'''
            cases.append(SemanticsCase("try_div_zero_rollback", src, ("x",), (("first", "count"),)))
        elif mode == "nested_try":
            src = '''Use structured English.
A counter has a count (number).
There is a counter called First whose count is 1.
Let x be 10.
Try:
  Add 5 to x.
  Add 5 to First's count.
  Try:
    Set x to 999.
    Set First's count to 999.
    Fail because "inner".
  If that fails:
    Add 2 to x.
If that fails:
  Set x to 0.
In every case, x is 17.
In every case, First's count is 6.
'''
            cases.append(SemanticsCase("try_nested", src, ("x",), (("first", "count"),)))
        elif mode == "try_succeeds":
            src = '''Use structured English.
A counter has a count (number).
There is a counter called First whose count is 3.
Let x be 4.
Try:
  Add 6 to x.
  Add 2 to First's count.
If that fails:
  Set x to 0.
In every case, x is 10.
In every case, First's count is 5.
'''
            cases.append(SemanticsCase("try_succeeds", src, ("x",), (("first", "count"),)))
        elif mode == "pre_fail_not_caught":
            src = '''Use structured English.
To bump an amount (number), giving (number):
  This verb works only when amount is at least 0.
  The answer is amount plus 1.
Let x be 1.
Try:
  Bump -3 and let y be the result.
If that fails:
  Set x to 99.
'''
            cases.append(SemanticsCase("try_pre_fail_not_caught", src, ("x",)))

    for seed in range(10):
        init_bal = Fraction(10 + seed, 2)
        step_amt = Fraction(1 + (seed % 3), 2)
        rounds = 2 + (seed % 4)
        should_fail_try = (seed % 2 == 0)
        fail_line = '  Fail because "rollback test".\n' if should_fail_try else ""
        src = f'''Use structured English.
A wallet has a balance (number) and a status (text).
There is a wallet called Main whose balance is {init_bal.numerator / init_bal.denominator} and whose status is "open".

To work out the bonus (number) of a base (number):
  This value works only when base is at least 0.
  By the end, the answer is at least 0.
  The answer is base divided by 2.

To deposit an amount (number) into a purse (wallet):
  This verb works only when amount is at least 0 and the purse's balance is at least 0.
  By the end, the purse's balance is the purse's balance as it was plus amount.
  Add amount to the purse's balance.

Let alias be Main.
Let k be {rounds}.
Let bonus total be 0.
While k is at least 1:
  Each time round, k is at least 0 and bonus total is at least 0 and Main's balance is at least 0.
  Each time round, k gets smaller.
  Let b be the bonus of {step_amt.numerator / step_amt.denominator}.
  Add b to bonus total.
  Deposit {step_amt.numerator / step_amt.denominator} into alias.
  Subtract 1 from k.

Try:
  Set alias's status to "pending".
  Add 100 to Main's balance.
{fail_line}If that fails:
  Set Main's status to "safe".

In every case, Main's balance is at least 0.
In every case, bonus total is at least 0.
'''
        cases.append(SemanticsCase(
            f"combined_pipeline_{seed}",
            src,
            ("k", "bonus total"),
            (("main", "balance"), ("main", "status")),
        ))

    for with_distinct_guard in (False, True):
        guard = "amount is more than 0 and the giver is not the taker" if with_distinct_guard else "amount is more than 0"
        src = f'''Use structured English.
A wallet has a balance (number).
There is a wallet called Main whose balance is 100.

To transfer an amount (number) from a giver (wallet) to a taker (wallet):
  This verb works only when {guard}.
  By the end, the giver's balance is the giver's balance as it was minus amount.
  Subtract amount from the giver's balance.
  Add amount to the taker's balance.

Let alias be Main.
Transfer 10 from Main to alias.
In every case, Main's balance is 90.
'''
        cases.append(SemanticsCase(
            f"alias_transfer_guard_{with_distinct_guard}",
            src, (), (("main", "balance"),),
        ))

    rng = random.Random(20260487)
    frac_choices = ("0", "1", "2", "3", "0.5", "1.5", "2.5", "-1", "-0.5")
    text_choices = ("alpha", "beta", "gamma")
    for idx in range(50):
        a = rng.choice(frac_choices)
        b = rng.choice(frac_choices)
        c_init = rng.choice(("1", "2", "3", "4", "1.5", "2.5"))
        dec = rng.choice(("1", "1", "2", "0.5"))
        rep_n = rng.choice((0, 1, 2, 3))
        flag = rng.choice(("yes", "no"))
        t1 = rng.choice(text_choices)
        t2 = rng.choice(text_choices)
        fail_try = rng.choice((True, False))
        div_zero_try = (not fail_try) and rng.choice((True, False))
        bad_promise = rng.choice((True, False))
        use_alias_write = rng.choice((True, False))
        try_body = (
            '  Set x to 777.\n  Set alias\'s val to 777.\n  Fail because "fuzz".\n'
            if fail_try
            else (
                '  Set x to 777.\n  Set x to 1 divided by zero.\n'
                if div_zero_try
                else '  Add 1 to x.\n  Add 0.5 to alias\'s val.\n'
            )
        )
        promise_line = (
            "In every case, x is -999999."
            if bad_promise
            else "In every case, counter is at least -2."
        )
        write_target = "alias" if use_alias_write else "Box"
        src = f'''Use structured English.
A holder has a val (number) and a tag (text).
There is a holder called Box whose val is {a} and whose tag is "{t1}".

To work out the shift (number) of a num (number):
  This value works only when num is at least -10.
  By the end, the answer is num plus 1.
  The answer is num plus 1.

Let alias be Box.
Let x be {b}.
Let zero be 0.
Let flag (yes or no) be {flag}.
Let label be "{t2}".
Let counter be {c_init}.

If flag is yes and Box's tag is label:
  Set x to the shift of x.
Otherwise:
  Add 0.5 to {write_target}'s val.

Repeat {rep_n} times:
  Each time round, counter is at least -2.
  Add 1 to x.

While counter is more than 0:
  Each time round, counter is at least -2.
  Each time round, counter gets smaller.
  Subtract {dec} from counter.
  Add 0.25 to Box's val.

Try:
{try_body}If that fails:
  Add 2 to x.

{promise_line}
'''
        cases.append(SemanticsCase(
            f"fuzz_{idx}",
            src,
            ("x", "counter", "flag", "label"),
            (("box", "val"), ("box", "tag")),
        ))

    return cases


def _lean_harness(translated_cases) -> str:
    entries = []
    for case, lean_prog in translated_cases:
        vars_list = _lean_list(_lean_str(v) for v in case.watch_vars)
        fields_list = _lean_list(f"({_lean_str(tid)}, {_lean_str(f)})" for tid, f in case.watch_fields)
        entries.append(f"    ({_lean_str(case.name)}, {lean_prog}, {vars_list}, {fields_list})")
    body = ",\n".join(entries)
    return f'''{SEMANTICS_LEAN.read_text(encoding="utf-8")}

open EnglishScriptSemantics

def fmtVal : Option Val → String
  | none => "NONE"
  | some (.num r) => s!"N:{{r.num}}/{{r.den}}"
  | some (.bool true) => "B:true"
  | some (.bool false) => "B:false"
  | some (.text s) => s!"T:{{s}}"
  | some (.thing t) => s!"H:{{t}}"

def fmtStatus : StmtStatus → String
  | .normal => "normal"
  | .returned _ => "returned"
  | .runtimeFail => "runtimeFail"
  | .preFailed => "preFailed"

def main : IO Unit := do
  let cases : List (String × Program × List Name × List (ThingId × Name)) := [
{body}
  ]
  for (name, prog, wvars, wfields) in cases do
    let checked := checkProgram prog State.empty
    let fuel := 2000
    match runProgram prog fuel State.empty with
    | none =>
      IO.println s!"{{name}}|outOfFuel|false|{{checked}}||"
    | some res =>
      let oblsOk := res.obls.all (Obligation.holdsAt prog.env fuel)
      let varPairs := wvars.map (fun v => s!"{{v}}={{fmtVal (res.state.getVar v)}}")
      let fieldPairs := wfields.map (fun (t, f) => s!"{{t}}.{{f}}={{fmtVal (res.state.getField t f)}}")
      let vs := String.intercalate ";" varPairs
      let fs := String.intercalate ";" fieldPairs
      IO.println s!"{{name}}|{{fmtStatus res.status}}|{{oblsOk}}|{{checked}}|{{vs}}|{{fs}}"
'''


class LeanSemanticsTests(unittest.TestCase):
    def test_semantics_file_compiles_with_only_standard_axioms_and_no_sorry(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")
        source = SEMANTICS_LEAN.read_text(encoding="utf-8")
        self.assertNotIn("sorry", source)
        self.assertNotIn("native_decide", source)
        probe = (
            source
            + "\n#print axioms EnglishScriptSemantics.checker_sound_and_terminating\n"
            + "#print axioms EnglishScriptSemantics.every_run_sound\n"
            + "#print axioms EnglishScriptSemantics.while_inductive_sound\n"
            + "#print axioms EnglishScriptSymbolic.checkFarkasUnsat_sound\n"
            + "#print axioms EnglishScriptSymbolic.symCheckVerb_sound\n"
            + "#print axioms EnglishScriptSymbolic.symCheckWorkout_sound\n"
            + "#print axioms EnglishScriptSymbolic.symCheckProgram_sound\n"
        )
        completed = subprocess.run(
            [lean, "-M", "4000", "--stdin"],
            input=probe,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        allowed = {"propext", "Classical.choice", "Quot.sound"}
        lines = [line.strip() for line in completed.stdout.splitlines() if "depends on axioms:" in line]
        self.assertEqual(len(lines), 7, completed.stdout)
        for line in lines:
            self.assertNotIn("sorryAx", line)
            self.assertNotIn("ofReduceBool", line)
            bracket = line.split("[", 1)[1].rsplit("]", 1)[0]
            axioms = {item.strip() for item in bracket.split(",") if item.strip()}
            self.assertTrue(axioms <= allowed, f"Unexpected axioms: {axioms}")

    def test_translator_refuses_unsupported_constructs_by_name(self):
        unsupported_samples = [
            ("for_each", "Use structured English.\nA box has a size (number).\nThere is a box called B1 whose size is 1.\nFor each box:\n  Add 1 to the box's size.\n", "SLoop"),
            ("while_no_measure", "Use structured English.\nLet n be 2.\nWhile n is more than 0:\n  Each time round, n is at least 0.\n  Subtract 1 from n.\n", "SLoop(while)"),
            ("reactive", "Use structured English.\nAn order is a kind of thing.\nAn order can be flagged.\nThere is an order called First.\nWhenever First becomes flagged:\n  Say \"hi\".\nNow First is flagged.\n", "reactive"),
            ("kind_rule", "Use structured English.\nAn account has a balance (number).\nAn account's balance is never less than 0.\nThere is an account called Ada whose balance is 10.\n", "kind rules"),
            ("set_adj", "Use structured English.\nAn order is a kind of thing.\nAn order can be flagged.\nThere is an order called First.\nNow First is flagged.\n", "SSetAdj"),
        ]
        for label, src, expected in unsupported_samples:
            with self.subTest(label=label):
                with self.assertRaises(UnsupportedSemanticsFragment) as ctx:
                    translate_source_to_lean(src)
                self.assertIn(expected, str(ctx.exception))

    def test_differential_semantics_and_prover_soundness(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")
        cases = _build_differential_cases()
        self.assertGreaterEqual(len(cases), 100)
        translated = []
        for case in cases:
            program, lean_prog = translate_source_to_lean(case.source)
            translated.append((case, program, lean_prog))

        with tempfile.TemporaryDirectory() as folder:
            harness = Path(folder) / "DiffSemantics.lean"
            harness.write_text(_lean_harness([(c, lp) for c, _, lp in translated]), encoding="utf-8")
            completed = subprocess.run(
                [lean, "-M", "4000", "--run", str(harness)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

        lean_rows = {}
        for line in completed.stdout.splitlines():
            if "|" not in line:
                continue
            name, status, obls_ok, checked, vs, fs = line.split("|", 5)
            var_map = dict(item.split("=", 1) for item in vs.split(";") if item)
            field_map = dict(item.split("=", 1) for item in fs.split(";") if item)
            lean_rows[name] = (status, obls_ok == "true", checked == "true", var_map, field_map)

        self.assertEqual(set(lean_rows), {c.name for c in cases})

        for case, program, _ in translated:
            with self.subTest(case=case.name):
                l_status, l_obls_ok, l_checked, l_vars, l_fields = lean_rows[case.name]
                self.assertNotEqual(l_status, "outOfFuel", f"{case.name} ran out of fuel in Lean")

                if l_checked:
                    self.assertNotEqual(l_status, "preFailed")
                    self.assertTrue(l_obls_ok)

                results, _, _ = prove_source(case.source)
                py_all_hold = bool(results) and all(r.status == "holds" for r in results)
                py_compile_ok = True
                try:
                    compile_source(case.source)
                except EnglishError:
                    py_compile_ok = False

                if l_status == "preFailed" or not l_obls_ok:
                    self.assertFalse(
                        py_all_hold,
                        f"SOUNDNESS BUG in {case.name}: Python prover said holds, Lean had status={l_status}, obls_ok={l_obls_ok}",
                    )
                    self.assertFalse(
                        py_compile_ok,
                        f"SOUNDNESS BUG in {case.name}: compile_source accepted program that failed in Lean",
                    )

                if l_status != "preFailed":
                    py_status = "normal"
                    world = None
                    try:
                        world = program.run(out=lambda *_: None)
                    except EnglishError:
                        py_status = "runtimeFail"
                    self.assertEqual(py_status, l_status, f"Status mismatch on {case.name}")
                    if py_status == "normal":
                        for v in case.watch_vars:
                            self.assertIn(v, world.globals.vars, f"Missing var {v} in {case.name}")
                            self.assertEqual(
                                _format_py_val(world.globals.vars[v]),
                                l_vars[v],
                                f"Var {v} mismatch on {case.name}",
                            )
                        for tid, fname in case.watch_fields:
                            self.assertIn(tid, world.named, f"Missing thing {tid} in {case.name}")
                            self.assertEqual(
                                _format_py_val(world.named[tid].fields[fname]),
                                l_fields[f"{tid}.{fname}"],
                                f"Field {tid}.{fname} mismatch on {case.name}",
                            )


@dataclass(frozen=True)
class _LinExpr:
    const: Fraction
    terms: tuple[tuple[int, Fraction], ...]

    @staticmethod
    def zero():
        return _LinExpr(Fraction(0), ())

    @staticmethod
    def of_rat(r):
        return _LinExpr(Fraction(r), ())

    @staticmethod
    def of_var(vid: int):
        return _LinExpr(Fraction(0), ((vid, Fraction(1)),))

    def add(self, other: "_LinExpr") -> "_LinExpr":
        acc = list(other.terms)
        for x, c in self.terms:
            acc = _py_add_term(x, c, acc)
        return _LinExpr(self.const + other.const, tuple(acc))

    def scale(self, k: Fraction) -> "_LinExpr":
        k = Fraction(k)
        acc = []
        for x, c in reversed(self.terms):
            acc = _py_add_term(x, k * c, acc)
        return _LinExpr(k * self.const, tuple(acc))

    def neg(self) -> "_LinExpr":
        return self.scale(Fraction(-1))

    def sub(self, other: "_LinExpr") -> "_LinExpr":
        return self.add(other.neg())


def _py_add_term(x: int, c: Fraction, terms: list[tuple[int, Fraction]]) -> list[tuple[int, Fraction]]:
    out = list(terms)
    for i, (y, d) in enumerate(out):
        if x == y:
            s = c + d
            if s == 0:
                out.pop(i)
            else:
                out[i] = (y, s)
            return out
    if c != 0:
        out.append((x, c))
    return out


@dataclass(frozen=True)
class _LinFact:
    expr: _LinExpr
    strict: bool

    def negate(self) -> "_LinFact":
        return _LinFact(self.expr.neg(), not self.strict)


def _check_farkas_cert_py(facts: list[_LinFact], cert: list[tuple[int, Fraction]]) -> bool:
    comb = _LinExpr.zero()
    any_strict = False
    for idx, coeff in cert:
        if idx < 0 or idx >= len(facts) or coeff < 0:
            return False
        f = facts[idx]
        if coeff > 0 and f.strict:
            any_strict = True
        comb = comb.add(f.expr.scale(coeff))
    return (not comb.terms) and (comb.const < 0 or (any_strict and comb.const == 0))


def find_farkas_cert(facts: list[_LinFact], max_rows: int = 256) -> list[tuple[int, Fraction]] | None:
    """Find an exact nonnegative rational Farkas certificate proving linear facts unsatisfiable."""
    rows = []
    for idx, f in enumerate(facts):
        tmap = {v: c for v, c in f.expr.terms if c != 0}
        rows.append((f.expr.const, tmap, f.strict, {idx: Fraction(1)}))

    for c, tmap, strict, w in rows:
        if not tmap and (c < 0 or (strict and c == 0)):
            return sorted((k, v) for k, v in w.items() if v > 0)

    while rows:
        var_pos = {}
        var_neg = {}
        for i, (_, tmap, _, _) in enumerate(rows):
            for v, coeff in tmap.items():
                if coeff > 0:
                    var_pos[v] = var_pos.get(v, 0) + 1
                elif coeff < 0:
                    var_neg[v] = var_neg.get(v, 0) + 1
        all_vars = set(var_pos) | set(var_neg)
        if not all_vars:
            break
        elim = min(all_vars, key=lambda v: var_pos.get(v, 0) * var_neg.get(v, 0))
        pos_rows = [r for r in rows if r[1].get(elim, 0) > 0]
        neg_rows = [r for r in rows if r[1].get(elim, 0) < 0]
        zero_rows = [r for r in rows if elim not in r[1]]

        next_rows = list(zero_rows)
        for cp, tp, sp, wp in pos_rows:
            ap = tp[elim]
            for cn, tn, sn, wn in neg_rows:
                an = -tn[elim]
                nc = an * cp + ap * cn
                nt = {}
                for k, v in tp.items():
                    if k != elim:
                        nt[k] = nt.get(k, Fraction(0)) + an * v
                for k, v in tn.items():
                    if k != elim:
                        nt[k] = nt.get(k, Fraction(0)) + ap * v
                nt = {k: v for k, v in nt.items() if v != 0}
                ns = sp or sn
                nw = {}
                for k, v in wp.items():
                    nw[k] = nw.get(k, Fraction(0)) + an * v
                for k, v in wn.items():
                    nw[k] = nw.get(k, Fraction(0)) + ap * v
                scale = max((abs(v) for v in nt.values()), default=Fraction(1))
                if scale > 0:
                    nc = nc / scale
                    nt = {k: v / scale for k, v in nt.items()}
                    nw = {k: v / scale for k, v in nw.items()}
                if not nt:
                    if nc < 0 or (ns and nc == 0):
                        cert = sorted((k, v) for k, v in nw.items() if v > 0)
                        if _check_farkas_cert_py(facts, cert):
                            return cert
                    continue
                next_rows.append((nc, nt, ns, nw))
                if len(next_rows) > max_rows * 2:
                    break
            if len(next_rows) > max_rows * 2:
                break

        best = {}
        for row in next_rows:
            c, tmap, strict, _ = row
            key = (tuple(sorted(tmap.items())), strict)
            prev = best.get(key)
            if prev is None or c < prev[0]:
                best[key] = row
        rows = list(best.values())[:max_rows]

    for c, tmap, strict, w in rows:
        if not tmap and (c < 0 or (strict and c == 0)):
            cert = sorted((k, v) for k, v in w.items() if v > 0)
            if _check_farkas_cert_py(facts, cert):
                return cert
    return None


def _lean_cert(cert: list[tuple[int, Fraction]]) -> str:
    return _lean_list(f"({idx}, {_lean_rat(coeff)})" for idx, coeff in cert)


def _lean_val_kind(kind_tag: str) -> str:
    return {"num": ".num", "bool": ".bool", "text": ".text", "thing": ".thing"}[kind_tag]


def _type_to_val_kind(type_name: str, kind_names: set[str]) -> str:
    if type_name == "number":
        return "num"
    if type_name == "yes or no":
        return "bool"
    if type_name == "text":
        return "text"
    if type_name in kind_names:
        return "thing"
    raise UnsupportedSemanticsFragment(f"type {type_name!r} is outside the Lean symbolic fragment")


def _all_kind_fields(compiler, kind_name: str) -> list[tuple[str, str]]:
    seen = {}
    order = []
    chain = []
    cur = compiler.kinds.get(kind_name)
    while cur is not None:
        chain.append(cur)
        parent = getattr(cur, "parent", None)
        cur = compiler.kinds.get(parent) if isinstance(parent, str) else parent
    for kobj in reversed(chain):
        for fname, ftype in getattr(kobj, "fields", {}).items():
            if fname not in seen:
                order.append(fname)
            seen[fname] = ftype
    return [(fn, seen[fn]) for fn in order]


def _collect_expr_globals(node, local_names: set[str], out: set[str], visited_calls: set[int]):
    if node is None:
        return
    if isinstance(node, (SVar, SOldVar)):
        if isinstance(node.slot, str) and node.slot not in local_names:
            out.add(node.slot)
    elif isinstance(node, (SField, SOldField, SNeg, SAbs, SNot)):
        inner = getattr(node, "target", None) if isinstance(node, (SField, SOldField)) else node.inner
        _collect_expr_globals(inner, local_names, out, visited_calls)
    elif isinstance(node, (SBin, SCmp)):
        _collect_expr_globals(node.left, local_names, out, visited_calls)
        _collect_expr_globals(node.right, local_names, out, visited_calls)
    elif isinstance(node, SBool):
        for part in node.parts:
            _collect_expr_globals(part, local_names, out, visited_calls)
    elif isinstance(node, SWhether):
        _collect_expr_globals(node.cond, local_names, out, visited_calls)
    elif isinstance(node, SWorkout):
        for arg in node.args:
            _collect_expr_globals(arg, local_names, out, visited_calls)
        _collect_callable_globals(node.workout, out, visited_calls)


def _collect_stmt_globals(node, local_names: set[str], out: set[str], visited_calls: set[int]):
    if node is None or type(node) is SNoop or isinstance(node, SFail):
        return
    if type(node) is SSeq:
        for s in node.steps:
            _collect_stmt_globals(s, local_names, out, visited_calls)
    elif isinstance(node, SAssign):
        _collect_expr_globals(node.expr, local_names, out, visited_calls)
        if node.target_kind == "var" and isinstance(node.target, str):
            if bool(node.name):
                local_names.add(node.target)
            elif node.target not in local_names:
                out.add(node.target)
        elif node.target_kind == "field":
            _collect_expr_globals(node.target, local_names, out, visited_calls)
    elif isinstance(node, SAugAssign):
        _collect_expr_globals(node.expr, local_names, out, visited_calls)
        if node.target_kind == "var" and isinstance(node.target, str):
            if node.target not in local_names:
                out.add(node.target)
        elif node.target_kind == "field":
            _collect_expr_globals(node.target, local_names, out, visited_calls)
    elif isinstance(node, SCreate):
        for _, v in node.fields:
            _collect_expr_globals(v, local_names, out, visited_calls)
    elif isinstance(node, SIf):
        for cond, steps in node.branches:
            _collect_expr_globals(cond, local_names, out, visited_calls)
            branch_locals = set(local_names)
            for s in steps:
                _collect_stmt_globals(s, branch_locals, out, visited_calls)
        else_locals = set(local_names)
        for s in node.else_steps:
            _collect_stmt_globals(s, else_locals, out, visited_calls)
    elif isinstance(node, SLoop):
        _collect_expr_globals(node.count_expr, local_names, out, visited_calls)
        _collect_expr_globals(node.cond, local_names, out, visited_calls)
        _collect_expr_globals(node.invariant, local_names, out, visited_calls)
        for d in node.decreases_exprs:
            _collect_expr_globals(d[0] if isinstance(d, tuple) else d, local_names, out, visited_calls)
        loop_locals = set(local_names)
        for s in node.body:
            _collect_stmt_globals(s, loop_locals, out, visited_calls)
    elif isinstance(node, SCall):
        for arg in node.args:
            _collect_expr_globals(arg, local_names, out, visited_calls)
        if node.ret_slot is not None and isinstance(node.ret_slot, str):
            if bool(node.ret_name):
                local_names.add(node.ret_slot)
            elif node.ret_slot not in local_names:
                out.add(node.ret_slot)
        _collect_callable_globals(node.proc, out, visited_calls)
    elif isinstance(node, SReturn):
        _collect_expr_globals(node.expr, local_names, out, visited_calls)
    elif isinstance(node, STry):
        body_locals = set(local_names)
        for s in node.body:
            _collect_stmt_globals(s, body_locals, out, visited_calls)
        for _, hsteps in node.handlers:
            h_locals = set(local_names)
            for s in hsteps:
                _collect_stmt_globals(s, h_locals, out, visited_calls)
    elif isinstance(node, SPromise):
        _collect_expr_globals(node.cond, local_names, out, visited_calls)


def _collect_callable_globals(callable_obj, out: set[str], visited_calls: set[int]):
    key = id(callable_obj)
    if key in visited_calls:
        return
    visited_calls.add(key)
    local_names = {p.name for p in callable_obj.params}
    _collect_expr_globals(getattr(callable_obj, "pre_sym", None), local_names, out, visited_calls)
    _collect_expr_globals(getattr(callable_obj, "post_sym", None), local_names, out, visited_calls)
    for step in (getattr(callable_obj, "body", None) or ()):
        _collect_stmt_globals(getattr(step, "sym", None), local_names, out, visited_calls)


class SymbolicToLeanTranslator(SymToLeanTranslator):
    """Translate user-defined verbs, workouts, specs, and programs for EnglishScriptSymbolic."""

    def __init__(self, compiler):
        super().__init__(compiler)
        self._verb_specs = []
        self._workout_specs = []
        self._py_verbs = {}
        self._py_workouts = {}
        self._py_verb_specs = {}
        self._py_workout_specs = {}

    def _build_callable_spec(self, callable_obj, is_workout: bool):
        params = [(p.name, _type_to_val_kind(p.type, self.kind_names)) for p in callable_obj.params]
        thing_fields = []
        for p in callable_obj.params:
            if p.type in self.kind_names:
                for fname, ftype in _all_kind_fields(self.compiler, p.type):
                    vk = _type_to_val_kind(ftype, self.kind_names)
                    if vk != "text":
                        thing_fields.append((p.name, fname, vk))
        ref_globals = set()
        _collect_callable_globals(callable_obj, ref_globals, set())
        spec_globals = []
        global_names = getattr(self.compiler.globals, "names", {})
        for gname in sorted(ref_globals):
            binding = global_names.get(gname)
            if binding is None:
                raise UnsupportedSemanticsFragment(f"unknown global {gname!r} in symbolic spec")
            gtype = getattr(binding, "type", None)
            vk = _type_to_val_kind(gtype, self.kind_names)
            spec_globals.append((gname, vk))
        if is_workout:
            ret_kind = _type_to_val_kind(callable_obj.type, self.kind_names)
        else:
            rt = getattr(callable_obj, "return_type", None)
            ret_kind = None if rt is None else _type_to_val_kind(rt, self.kind_names)
        return params, thing_fields, spec_globals, ret_kind

    def _verb_name(self, proc) -> str:
        key = id(proc)
        existed = key in self._verb_ids
        name = super()._verb_name(proc)
        if not existed:
            params, thing_fields, spec_globals, ret_kind = self._build_callable_spec(proc, is_workout=False)
            p_lean = _lean_list(f"({_lean_str(n)}, {_lean_val_kind(k)})" for n, k in params)
            tf_lean = _lean_list(f"({_lean_str(p)}, {_lean_str(f)}, {_lean_val_kind(k)})" for p, f, k in thing_fields)
            g_lean = _lean_list(f"({_lean_str(n)}, {_lean_val_kind(k)})" for n, k in spec_globals)
            rk_lean = "none" if ret_kind is None else f"(some {_lean_val_kind(ret_kind)})"
            self._verb_specs.append(
                f"{{ name := {_lean_str(name)}, params := {p_lean}, thingFields := {tf_lean}, globals := {g_lean}, returnKind := {rk_lean} }}"
            )
            pre = self.expr_to_ir(proc.pre_sym) if getattr(proc, "pre_sym", None) is not None else ("const", ("bool", True))
            post = self.expr_to_ir(proc.post_sym) if getattr(proc, "post_sym", None) is not None else ("const", ("bool", True))
            body = self.seq_to_ir(tuple(getattr(step, "sym", None) for step in (proc.body or ())))
            self._py_verbs[name] = {
                "name": name,
                "params": [p.name for p in proc.params],
                "pre": pre,
                "post": post,
                "body": body,
                "returns": ret_kind is not None,
            }
            self._py_verb_specs[name] = {
                "name": name,
                "params": params,
                "thingFields": thing_fields,
                "globals": spec_globals,
                "returnKind": ret_kind,
            }
        return name

    def _workout_name(self, workout) -> str:
        key = id(workout)
        existed = key in self._workout_ids
        name = super()._workout_name(workout)
        if not existed:
            params, thing_fields, spec_globals, ret_kind = self._build_callable_spec(workout, is_workout=True)
            p_lean = _lean_list(f"({_lean_str(n)}, {_lean_val_kind(k)})" for n, k in params)
            tf_lean = _lean_list(f"({_lean_str(p)}, {_lean_str(f)}, {_lean_val_kind(k)})" for p, f, k in thing_fields)
            g_lean = _lean_list(f"({_lean_str(n)}, {_lean_val_kind(k)})" for n, k in spec_globals)
            self._workout_specs.append(
                f"{{ name := {_lean_str(name)}, params := {p_lean}, thingFields := {tf_lean}, globals := {g_lean}, returnKind := {_lean_val_kind(ret_kind)} }}"
            )
            pre = self.expr_to_ir(workout.pre_sym) if getattr(workout, "pre_sym", None) is not None else ("const", ("bool", True))
            post = self.expr_to_ir(workout.post_sym) if getattr(workout, "post_sym", None) is not None else ("const", ("bool", True))
            body = self.seq_to_ir(tuple(getattr(step, "sym", None) for step in (workout.body or ())))
            self._py_workouts[name] = {
                "name": name,
                "params": [p.name for p in workout.params],
                "pre": pre,
                "post": post,
                "body": body,
            }
            self._py_workout_specs[name] = {
                "name": name,
                "params": params,
                "thingFields": thing_fields,
                "globals": spec_globals,
                "returnKind": ret_kind,
            }
        return name

    def expr_to_ir(self, node):
        if isinstance(node, SConst):
            if node.type_ == "number":
                return ("const", ("num", Fraction(node.value)))
            if node.type_ == "yes or no":
                return ("const", ("bool", bool(node.value)))
            if node.type_ == "text":
                return ("const", ("text", str(node.value)))
            return ("const", ("thing", str(node.value)))
        if isinstance(node, SVar):
            return ("var", node.slot)
        if isinstance(node, SOldVar):
            return ("oldVar", node.slot)
        if isinstance(node, SField):
            return ("field", self.expr_to_ir(node.target), node.prop)
        if isinstance(node, SOldField):
            return ("oldField", self.expr_to_ir(node.target), node.prop)
        if isinstance(node, SAnswer):
            return ("answer",)
        if isinstance(node, SNeg):
            return ("neg", self.expr_to_ir(node.inner))
        if isinstance(node, SAbs):
            return ("abs", self.expr_to_ir(node.inner))
        if isinstance(node, SBin):
            return ("bin", node.op, self.expr_to_ir(node.left), self.expr_to_ir(node.right))
        if isinstance(node, SCmp):
            return ("cmp", node.op, self.expr_to_ir(node.left), self.expr_to_ir(node.right))
        if isinstance(node, SNot):
            return ("not", self.expr_to_ir(node.inner))
        if isinstance(node, SBool):
            acc = self.expr_to_ir(node.parts[0])
            for part in node.parts[1:]:
                acc = (node.op, acc, self.expr_to_ir(part))
            return acc
        if isinstance(node, SWhether):
            return self.expr_to_ir(node.cond)
        if isinstance(node, SWorkout):
            return ("workout", self._workout_name(node.workout), [self.expr_to_ir(a) for a in node.args])
        raise UnsupportedSemanticsFragment(f"{type(node).__name__} is outside the Lean symbolic fragment")

    def stmt_to_ir(self, node):
        if type(node) is SNoop:
            return ("skip",)
        if type(node) is SSeq:
            return self.seq_to_ir(node.steps)
        if isinstance(node, SAssign):
            if node.target_kind == "var":
                return ("assignVar", node.target, self.expr_to_ir(node.expr), bool(node.name))
            return ("assignField", self.expr_to_ir(node.target), node.prop, self.expr_to_ir(node.expr))
        if isinstance(node, SAugAssign):
            rhs = self.expr_to_ir(node.expr)
            if node.target_kind == "var":
                return ("assignVar", node.target, ("bin", node.op, ("var", node.target), rhs), False)
            t = self.expr_to_ir(node.target)
            return ("assignField", t, node.prop, ("bin", node.op, ("field", t, node.prop), rhs))
        if isinstance(node, SCreate):
            return ("createThing", node.thing_key, [(k, self.expr_to_ir(v)) for k, v in node.fields])
        if isinstance(node, SIf):
            acc = self.seq_to_ir(node.else_steps)
            for cond, steps in reversed(node.branches):
                acc = ("ifElse", self.expr_to_ir(cond), self.seq_to_ir(steps), acc)
            return acc
        if isinstance(node, SLoop):
            if node.kind == "repeat":
                inv = self.expr_to_ir(node.invariant) if node.invariant is not None else None
                return ("repeatN", self.expr_to_ir(node.count_expr), inv, self.seq_to_ir(node.body))
            measure = node.decreases_exprs[0][0] if isinstance(node.decreases_exprs[0], tuple) else node.decreases_exprs[0]
            return ("whileLoop", self.expr_to_ir(node.cond), self.expr_to_ir(node.invariant), self.expr_to_ir(measure), self.seq_to_ir(node.body))
        if isinstance(node, SCall):
            return ("callVerb", self._verb_name(node.proc), [self.expr_to_ir(a) for a in node.args], node.ret_slot, bool(node.ret_name) if node.ret_slot is not None else False)
        if isinstance(node, SReturn):
            if node.is_stop or node.expr is None:
                return ("returnVal", None)
            return ("returnVal", self.expr_to_ir(node.expr))
        if isinstance(node, STry):
            handler = self.seq_to_ir(node.handlers[0][1]) if node.handlers else ("skip",)
            return ("tryCatch", self.seq_to_ir(node.body), handler)
        if isinstance(node, SFail):
            return ("fail",)
        if isinstance(node, SPromise):
            return ("promise", self.expr_to_ir(node.cond))
        raise UnsupportedSemanticsFragment(f"{type(node).__name__} is outside the Lean symbolic fragment")

    def seq_to_ir(self, steps):
        acc = ("skip",)
        for step in reversed(steps):
            acc = ("seq", self.stmt_to_ir(step), acc)
        return acc

    def translate_symbolic_program(self, program: Program):
        if getattr(self.compiler, "reactive", False) or getattr(self.compiler, "has_keeps_or_settled", False):
            raise UnsupportedSemanticsFragment("reactive Keep/Whenever program is outside the Lean semantics fragment")
        if any(getattr(k, "rules", ()) or getattr(k, "history_rules", ()) for k in self.compiler.kinds.values()):
            raise UnsupportedSemanticsFragment("kind rules are outside the Lean semantics fragment")
        for proc in self.compiler.procs.values():
            if getattr(proc, "unit", None) is self.compiler.main:
                self._verb_name(proc)
        for workout in self.compiler.workouts.values():
            if getattr(workout, "unit", None) is self.compiler.main:
                self._workout_name(workout)
        main_lean = self.translate_seq(tuple(getattr(step, "sym", None) for step in program.steps))
        main_ir = self.seq_to_ir(tuple(getattr(step, "sym", None) for step in program.steps))
        prog_lean = (
            f"{{ env := {{ verbs := {_lean_list(self._verbs)}, workouts := {_lean_list(self._workouts)} }}, "
            f"main := {main_lean} }}"
        )
        spec_lean = (
            f"{{ verbs := {_lean_list(self._verb_specs)}, workouts := {_lean_list(self._workout_specs)} }}"
        )
        ir = {
            "verbs": dict(self._py_verbs),
            "workouts": dict(self._py_workouts),
            "verb_specs": dict(self._py_verb_specs),
            "workout_specs": dict(self._py_workout_specs),
            "main": main_ir,
        }
        return prog_lean, spec_lean, ir


def _py_assoc_get(xs, k):
    for key, val in xs:
        if key == k:
            return (True, val)
    return (False, None)


def _py_assoc_set(xs, k, v):
    out = list(xs)
    for i, (key, _) in enumerate(out):
        if key == k:
            out[i] = (k, v)
            return out
    out.append((k, v))
    return out


def _py_assoc_has(xs, k):
    return any(key == k for key, _ in xs)


def _py_fresh_sym_val(kind: str, nid: int):
    if kind == "num":
        return (("num", _LinExpr.of_var(nid)), nid + 1)
    if kind == "bool":
        return (("bool", ("var", nid)), nid + 1)
    if kind == "thing":
        return (("thing", nid), nid + 1)
    return None


class _PySymHarvester:
    """Mirror EnglishScriptSymbolic in Python solely to harvest untrusted Farkas certificates."""

    def __init__(self, ir: dict):
        self.ir = ir
        self.certs: list[tuple[tuple[int, Fraction], ...]] = []
        self._seen_certs: set[tuple[tuple[int, Fraction], ...]] = set()

    def _check_lin_unsat(self, facts: list[_LinFact]) -> bool:
        n = len(facts)
        for i in range(n):
            if _check_farkas_cert_py(facts, [(i, Fraction(1))]):
                return True
        for i in range(n):
            for j in range(n):
                if _check_farkas_cert_py(facts, [(i, Fraction(1)), (j, Fraction(1))]):
                    return True
        for cert in self.certs:
            if _check_farkas_cert_py(facts, list(cert)):
                return True
        found = find_farkas_cert(facts)
        if found is not None:
            key = tuple(found)
            if key not in self._seen_certs:
                self._seen_certs.add(key)
                self.certs.append(key)
            return True
        return False

    def _known_eq(self, sym, t1, t2):
        return t1 == t2 or any((a == t1 and b == t2) or (a == t2 and b == t1) for a, b in sym["thingEqs"])

    def _known_neq(self, sym, t1, t2):
        return any((a == t1 and b == t2) or (a == t2 and b == t1) for a, b in sym["thingNeqs"])

    def _get_field(self, sym, tid, f, old=False):
        hp = sym["oldHeap"] if old else sym["heap"]
        for (t, fn), sv in hp:
            if fn == f and self._known_eq(sym, t, tid):
                return sv
        return None

    def _get_var(self, sym, x):
        found, opt = _py_assoc_get(sym["locals"], x)
        if found:
            return opt
        if x in sym["maybeLocals"]:
            return None
        found, sv = _py_assoc_get(sym["globals"], x)
        return sv if found else None

    def _set_var(self, sym, x, sv, is_let, in_call):
        ns = dict(sym)
        if in_call:
            if is_let or _py_assoc_has(sym["locals"], x) or x in sym["maybeLocals"]:
                ns["locals"] = _py_assoc_set(sym["locals"], x, sv)
                ns["maybeLocals"] = [y for y in sym["maybeLocals"] if y != x]
            else:
                ns["globals"] = _py_assoc_set(sym["globals"], x, sv)
        else:
            ns["globals"] = _py_assoc_set(sym["globals"], x, sv)
        return ns

    def _ensure_named_thing(self, sym, tid):
        found, sid = _py_assoc_get(sym["namedThings"], tid)
        if found:
            return sid, sym
        sid = sym["nextId"]
        ns = dict(sym)
        ns["namedThings"] = [(tid, sid)] + sym["namedThings"]
        ns["thingNeqs"] = [(sid, s) for _, s in sym["namedThings"]] + sym["thingNeqs"]
        ns["nextId"] = sid + 1
        return sid, ns

    def _assume_bool(self, pos: bool, b, sym):
        tag = b[0]
        if tag == "lit":
            return [sym] if b[1] == pos else []
        if tag == "var":
            x = b[1]
            if any(k == x and v != pos for k, v in sym["boolFacts"]):
                return []
            ns = dict(sym)
            ns["boolFacts"] = [(x, pos)] + sym["boolFacts"]
            return [ns]
        if tag == "lin":
            f = b[1] if pos else b[1].negate()
            facts = [f] + sym["linFacts"]
            if self._check_lin_unsat(facts):
                return []
            ns = dict(sym)
            ns["linFacts"] = facts
            return [ns]
        if tag == "eqThing":
            t1, t2 = b[1], b[2]
            if pos:
                if self._known_neq(sym, t1, t2):
                    return []
                if t1 == t2:
                    return [sym]
                ns = dict(sym)
                ns["thingEqs"] = [(t1, t2)] + sym["thingEqs"]
                return [ns]
            if self._known_eq(sym, t1, t2):
                return []
            ns = dict(sym)
            ns["thingNeqs"] = [(t1, t2)] + sym["thingNeqs"]
            return [ns]
        if tag == "not":
            return self._assume_bool(not pos, b[1], sym)
        if tag == "and":
            if pos:
                out = []
                for s1 in self._assume_bool(True, b[1], sym):
                    out.extend(self._assume_bool(True, b[2], s1))
                return out
            return self._assume_bool(False, b[1], sym) + self._assume_bool(False, b[2], sym)
        if tag == "or":
            if pos:
                return self._assume_bool(True, b[1], sym) + self._assume_bool(True, b[2], sym)
            out = []
            for s1 in self._assume_bool(False, b[1], sym):
                out.extend(self._assume_bool(False, b[2], s1))
            return out
        return [sym]

    def _entails(self, sym, b) -> bool:
        return not self._assume_bool(False, b, sym)

    def _sym_val_eq(self, a, b):
        if a[0] == "num" and b[0] == "num":
            return ("and", ("lin", _LinFact(a[1].sub(b[1]), False)), ("lin", _LinFact(b[1].sub(a[1]), False)))
        if a[0] == "bool" and b[0] == "bool":
            return ("or", ("and", a[1], b[1]), ("and", ("not", a[1]), ("not", b[1])))
        if a[0] == "text" and b[0] == "text":
            return ("lit", a[1] == b[1])
        if a[0] == "thing" and b[0] == "thing":
            return ("eqThing", a[1], b[1])
        return None

    def _assume_heap_eq(self, t1, t2, sym):
        cur = [sym]
        for (ta, fa), va in sym["heap"]:
            if self._known_eq(sym, ta, t1):
                for (tb, fb), vb in sym["heap"]:
                    if fb == fa and self._known_eq(sym, tb, t2):
                        eqb = self._sym_val_eq(va, vb)
                        if eqb is not None:
                            nxt = []
                            for st in cur:
                                nxt.extend(self._assume_bool(True, eqb, st))
                            cur = nxt
        return cur

    def _write_field(self, budget, tid, f, sv, sym):
        unknowns = []
        for (t, fn), _ in sym["heap"]:
            if fn == f and not self._known_eq(sym, t, tid) and not self._known_neq(sym, t, tid):
                if t not in unknowns:
                    unknowns.append(t)
        if not unknowns:
            hp = [((t, fn), sv if (fn == f and self._known_eq(sym, t, tid)) else v) for (t, fn), v in sym["heap"]]
            if not any(fn == f and self._known_eq(sym, t, tid) for (t, fn), _ in hp):
                hp = [((tid, f), sv)] + hp
            ns = dict(sym)
            ns["heap"] = hp
            return [ns]
        if budget == 0:
            hp = []
            for (t, fn), v in sym["heap"]:
                if fn != f or self._known_neq(sym, t, tid):
                    hp.append(((t, fn), v))
                elif self._known_eq(sym, t, tid):
                    hp.append(((t, fn), sv))
            if not any(fn == f and self._known_eq(sym, t, tid) for (t, fn), _ in hp):
                hp = [((tid, f), sv)] + hp
            ns = dict(sym)
            ns["heap"] = hp
            return [ns]
        other = unknowns[0]
        out = []
        for st in self._assume_bool(True, ("eqThing", tid, other), sym):
            for st2 in self._assume_heap_eq(tid, other, st):
                out.extend(self._write_field(budget - 1, tid, f, sv, st2))
        for st in self._assume_bool(False, ("eqThing", tid, other), sym):
            out.extend(self._write_field(budget - 1, tid, f, sv, st))
        return out

    def _expr_workout_free(self, e) -> bool:
        tag = e[0]
        if tag in ("const", "var", "oldVar", "answer"):
            return True
        if tag in ("field", "oldField", "neg", "abs", "not"):
            return self._expr_workout_free(e[1])
        if tag in ("bin", "cmp"):
            return self._expr_workout_free(e[2]) and self._expr_workout_free(e[3])
        if tag in ("and", "or"):
            return self._expr_workout_free(e[1]) and self._expr_workout_free(e[2])
        return False

    def _eval_pure(self, must_succeed: bool, sym, e):
        tag = e[0]
        if tag == "const":
            k, v = e[1]
            if k == "num":
                return [(("num", _LinExpr.of_rat(v)), sym)]
            if k == "bool":
                return [(("bool", ("lit", v)), sym)]
            if k == "text":
                return [(("text", v), sym)]
            sid, ns = self._ensure_named_thing(sym, v)
            return [(("thing", sid), ns)]
        if tag == "var":
            sv = self._get_var(sym, e[1])
            return [(sv, sym)] if sv is not None else None
        if tag == "oldVar":
            found, sv = _py_assoc_get(sym["oldGlobals"], e[1])
            return [(sv, sym)] if found else None
        if tag in ("field", "oldField"):
            ts = self._eval_pure(must_succeed, sym, e[1])
            if ts is None:
                return None
            out = []
            for tv, s1 in ts:
                if tv[0] == "thing":
                    fv = self._get_field(s1, tv[1], e[2], old=(tag == "oldField"))
                    if fv is None:
                        return None
                    out.append((fv, s1))
                elif must_succeed:
                    return None
            return out
        if tag == "answer":
            return [(sym["answer"], sym)] if sym["answer"] is not None else None
        if tag == "neg":
            vs = self._eval_pure(must_succeed, sym, e[1])
            if vs is None:
                return None
            out = []
            for sv, s1 in vs:
                if sv[0] == "num":
                    out.append((("num", sv[1].neg()), s1))
                elif must_succeed:
                    return None
            return out
        if tag == "abs":
            vs = self._eval_pure(must_succeed, sym, e[1])
            if vs is None:
                return None
            out = []
            for sv, s1 in vs:
                if sv[0] == "num":
                    a = sv[1]
                    for s2 in self._assume_bool(True, ("lin", _LinFact(a, False)), s1):
                        out.append((("num", a), s2))
                    for s2 in self._assume_bool(True, ("lin", _LinFact(a.neg(), True)), s1):
                        out.append((("num", a.neg()), s2))
                elif must_succeed:
                    return None
            return out
        if tag == "bin":
            op = e[1]
            ls = self._eval_pure(must_succeed, sym, e[2])
            if ls is None:
                return None
            out = []
            for lv, s1 in ls:
                rs = self._eval_pure(must_succeed, s1, e[3])
                if rs is None:
                    return None
                for rv, s2 in rs:
                    if lv[0] == "num" and rv[0] == "num":
                        a, b = lv[1], rv[1]
                        if op == "+":
                            out.append((("num", a.add(b)), s2))
                        elif op == "-":
                            out.append((("num", a.sub(b)), s2))
                        elif op == "*":
                            if not a.terms:
                                out.append((("num", b.scale(a.const)), s2))
                            elif not b.terms:
                                out.append((("num", a.scale(b.const)), s2))
                            else:
                                nid = s2["nextId"]
                                ns = dict(s2)
                                ns["nextId"] = nid + 1
                                out.append((("num", _LinExpr.of_var(nid)), ns))
                        elif op == "/":
                            if not b.terms:
                                if b.const == 0:
                                    if must_succeed:
                                        return None
                                else:
                                    out.append((("num", a.scale(Fraction(1) / b.const)), s2))
                            else:
                                if must_succeed:
                                    return None
                                nid = s2["nextId"]
                                ns = dict(s2)
                                ns["nextId"] = nid + 1
                                out.append((("num", _LinExpr.of_var(nid)), ns))
                    elif must_succeed:
                        return None
            return out
        if tag == "cmp":
            op = e[1]
            ls = self._eval_pure(must_succeed, sym, e[2])
            if ls is None:
                return None
            out = []
            for lv, s1 in ls:
                rs = self._eval_pure(must_succeed, s1, e[3])
                if rs is None:
                    return None
                for rv, s2 in rs:
                    if op in ("==", "!="):
                        eqb = self._sym_val_eq(lv, rv)
                        if eqb is not None:
                            out.append((("bool", eqb if op == "==" else ("not", eqb)), s2))
                        elif must_succeed:
                            return None
                    elif lv[0] == "num" and rv[0] == "num":
                        a, b = lv[1], rv[1]
                        if op == "<":
                            sb = ("lin", _LinFact(b.sub(a), True))
                        elif op == "<=":
                            sb = ("lin", _LinFact(b.sub(a), False))
                        elif op == ">":
                            sb = ("lin", _LinFact(a.sub(b), True))
                        else:
                            sb = ("lin", _LinFact(a.sub(b), False))
                        out.append((("bool", sb), s2))
                    elif must_succeed:
                        return None
            return out
        if tag == "not":
            vs = self._eval_pure(must_succeed, sym, e[1])
            if vs is None:
                return None
            out = []
            for sv, s1 in vs:
                if sv[0] == "bool":
                    out.append((("bool", ("not", sv[1])), s1))
                elif must_succeed:
                    return None
            return out
        if tag in ("and", "or"):
            ls = self._eval_pure(must_succeed, sym, e[1])
            if ls is None:
                return None
            out = []
            for lv, s1 in ls:
                if lv[0] == "bool":
                    if tag == "and":
                        for sf in self._assume_bool(False, lv[1], s1):
                            out.append((("bool", ("lit", False)), sf))
                        for st in self._assume_bool(True, lv[1], s1):
                            rs = self._eval_pure(must_succeed, st, e[2])
                            if rs is None:
                                return None
                            for rv, s2 in rs:
                                if rv[0] == "bool":
                                    out.append((rv, s2))
                                elif must_succeed:
                                    return None
                    else:
                        for st in self._assume_bool(True, lv[1], s1):
                            out.append((("bool", ("lit", True)), st))
                        for sf in self._assume_bool(False, lv[1], s1):
                            rs = self._eval_pure(must_succeed, sf, e[2])
                            if rs is None:
                                return None
                            for rv, s2 in rs:
                                if rv[0] == "bool":
                                    out.append((rv, s2))
                                elif must_succeed:
                                    return None
                elif must_succeed:
                    return None
            return out
        return None

    def _check_cond(self, sym, cond) -> bool:
        vs = self._eval_pure(True, sym, cond)
        if vs is None:
            return False
        for sv, s1 in vs:
            if sv[0] != "bool" or not self._entails(s1, sv[1]):
                return False
        return True

    def _assume_expr(self, pos: bool, sym, cond):
        vs = self._eval_pure(False, sym, cond)
        if vs is None:
            return None
        out = []
        for sv, s1 in vs:
            if sv[0] == "bool":
                out.extend(self._assume_bool(pos, sv[1], s1))
        return out

    def _modifies_stmt(self, depth, in_call, st):
        def empty():
            return {"globals": [], "locals": [], "letLocals": [], "fields": [], "createsThing": False, "unknownCall": False}
        def merge(a, b):
            return {
                "globals": a["globals"] + [x for x in b["globals"] if x not in a["globals"]],
                "locals": a["locals"] + [x for x in b["locals"] if x not in a["locals"]],
                "letLocals": a["letLocals"] + [x for x in b["letLocals"] if x not in a["letLocals"]],
                "fields": a["fields"] + [x for x in b["fields"] if x not in a["fields"]],
                "createsThing": a["createsThing"] or b["createsThing"],
                "unknownCall": a["unknownCall"] or b["unknownCall"],
            }
        tag = st[0]
        if tag in ("skip", "fail", "promise"):
            return empty()
        if tag == "assignVar":
            _, x, _, is_let = st
            m = empty()
            if in_call:
                if is_let:
                    m["locals"] = [x]
                    m["letLocals"] = [x]
                else:
                    m["globals"] = [x]
                    m["locals"] = [x]
            else:
                m["globals"] = [x]
            return m
        if tag == "assignField":
            m = empty()
            m["fields"] = [st[2]]
            return m
        if tag == "createThing":
            m = empty()
            m["createsThing"] = True
            return m
        if tag == "seq":
            return merge(self._modifies_stmt(depth, in_call, st[1]), self._modifies_stmt(depth, in_call, st[2]))
        if tag == "ifElse":
            return merge(self._modifies_stmt(depth, in_call, st[2]), self._modifies_stmt(depth, in_call, st[3]))
        if tag == "repeatN":
            return self._modifies_stmt(depth, in_call, st[3])
        if tag == "whileLoop":
            return self._modifies_stmt(depth, in_call, st[4])
        if tag == "tryCatch":
            return merge(self._modifies_stmt(depth, in_call, st[1]), self._modifies_stmt(depth, in_call, st[2]))
        if tag == "returnVal":
            return empty()
        if tag == "callVerb":
            _, name, _, ret_var, is_let = st
            m = empty()
            if depth == 0:
                m["unknownCall"] = True
                return m
            vdef = self.ir["verbs"].get(name)
            if vdef is not None:
                bm = self._modifies_stmt(depth - 1, True, vdef["body"])
                m["globals"] = list(bm["globals"])
                m["fields"] = list(bm["fields"])
                m["createsThing"] = bm["createsThing"]
                m["unknownCall"] = bm["unknownCall"]
            if ret_var is not None:
                rm = self._modifies_stmt(depth, in_call, ("assignVar", ret_var, ("const", ("bool", True)), is_let))
                m = merge(m, rm)
            return m
        return empty()

    def _alloc_globals(self, gs, nid):
        if not gs:
            return [], nid
        x, k = gs[0]
        rgs, nid1 = self._alloc_globals(gs[1:], nid)
        fr = _py_fresh_sym_val(k, nid1)
        if fr is None:
            return rgs, nid1
        return [(x, fr[0])] + rgs, fr[1]

    def _alloc_params(self, ps, nid):
        if not ps:
            return [], nid
        x, k = ps[0]
        rls, nid1 = self._alloc_params(ps[1:], nid)
        fr = _py_fresh_sym_val(k, nid1)
        if fr is None:
            return [(x, None)] + rls, nid1
        return [(x, fr[0])] + rls, fr[1]

    def _alloc_thing_fields(self, ls, tfs, nid):
        if not tfs:
            return [], [], nid
        pname, fname, k = tfs[0]
        sub = self._alloc_thing_fields(ls, tfs[1:], nid)
        if sub is None:
            return None
        rhp, rreqs, nid1 = sub
        found, opt = _py_assoc_get(ls, pname)
        if not found or opt is None or opt[0] != "thing":
            return None
        tid = opt[1]
        fr = _py_fresh_sym_val(k, nid1)
        if fr is None:
            return rhp, rreqs, nid1
        return [((tid, fname), fr[0])] + rhp, [(tid, fname, k)] + rreqs, fr[1]

    def _build_sym_from_spec(self, spec):
        ls, nid1 = self._alloc_params(spec["params"], 0)
        gs, nid2 = self._alloc_globals(spec["globals"], nid1)
        sub = self._alloc_thing_fields(ls, spec["thingFields"], nid2)
        if sub is None:
            return None
        hp, freqs, nid3 = sub
        sym0 = {
            "globals": gs,
            "locals": ls,
            "maybeLocals": [],
            "heap": hp,
            "oldGlobals": list(gs),
            "oldHeap": list(hp),
            "answer": None,
            "linFacts": [],
            "boolFacts": [],
            "thingEqs": [],
            "thingNeqs": [],
            "namedThings": [],
            "nextId": nid3,
        }
        return sym0, freqs

    def _havoc_globals(self, m_globals, gs, nid):
        if not gs:
            return [], [], nid
        x, sv = gs[0]
        rgs, rreqs, nid1 = self._havoc_globals(m_globals, gs[1:], nid)
        if x in m_globals:
            fr = _py_fresh_sym_val(sv[0], nid1)
            if fr is None:
                return rgs, rreqs, nid1
            return [(x, fr[0])] + rgs, [(x, sv[0])] + rreqs, fr[1]
        return [(x, sv)] + rgs, rreqs, nid1

    def _havoc_locals(self, m_locals, ls, nid):
        if not ls:
            return [], [], nid
        x, opt = ls[0]
        rls, rreqs, nid1 = self._havoc_locals(m_locals, ls[1:], nid)
        if x in m_locals:
            if opt is not None:
                fr = _py_fresh_sym_val(opt[0], nid1)
                if fr is not None:
                    return [(x, fr[0])] + rls, [(x, opt[0])] + rreqs, fr[1]
            return [(x, None)] + rls, rreqs, nid1
        return [(x, opt)] + rls, rreqs, nid1

    def _havoc_heap(self, creates, m_fields, hp, nid):
        if not hp:
            return [], [], nid
        (t, f), sv = hp[0]
        rhp, rreqs, nid1 = self._havoc_heap(creates, m_fields, hp[1:], nid)
        if creates or f in m_fields:
            fr = _py_fresh_sym_val(sv[0], nid1)
            if fr is None:
                return rhp, rreqs, nid1
            return [((t, f), fr[0])] + rhp, [(t, f, sv[0])] + rreqs, fr[1]
        return [((t, f), sv)] + rhp, rreqs, nid1

    def _havoc_call_globals(self, m_globals, spec_globals, gs, nid):
        if not gs:
            return [], nid
        x, sv = gs[0]
        rgs, nid1 = self._havoc_call_globals(m_globals, spec_globals, gs[1:], nid)
        if x in m_globals:
            found, k = _py_assoc_get(spec_globals, x)
            if found:
                fr = _py_fresh_sym_val(k, nid1)
                if fr is not None:
                    return [(x, fr[0])] + rgs, fr[1]
            return rgs, nid1
        return [(x, sv)] + rgs, nid1

    def _havoc_call_heap(self, creates, m_fields, call_fields, sym, hp, nid):
        if not hp:
            return [], nid
        (t, f), sv = hp[0]
        rhp, nid1 = self._havoc_call_heap(creates, m_fields, call_fields, sym, hp[1:], nid)
        if creates or f in m_fields:
            matched_k = None
            for ts, fs, k in call_fields:
                if fs == f and self._known_eq(sym, ts, t):
                    matched_k = k
                    break
            if matched_k is not None:
                fr = _py_fresh_sym_val(matched_k, nid1)
                if fr is not None:
                    return [((t, f), fr[0])] + rhp, fr[1]
            return rhp, nid1
        return [((t, f), sv)] + rhp, nid1

    def _check_call_thing_fields(self, sym, bound_locals, tfs):
        if not tfs:
            return []
        pname, fname, k = tfs[0]
        rest = self._check_call_thing_fields(sym, bound_locals, tfs[1:])
        if rest is None:
            return None
        found, opt = _py_assoc_get(bound_locals, pname)
        if not found or opt is None or opt[0] != "thing":
            return None
        tid = opt[1]
        fv = self._get_field(sym, tid, fname)
        if fv is None or fv[0] != k:
            return None
        return [(tid, fname, k)] + rest

    def _eval_expr_list(self, sym, args):
        if not args:
            return [([], sym)]
        hs = self._eval_expr(sym, args[0])
        if hs is None:
            return None
        out = []
        for hv, s1 in hs:
            ts = self._eval_expr_list(s1, args[1:])
            if ts is None:
                return None
            for tv, s2 in ts:
                out.append(([hv] + tv, s2))
        return out

    def _eval_expr(self, sym, e):
        if self._expr_workout_free(e):
            return self._eval_pure(False, sym, e)
        tag = e[0]
        if tag == "workout":
            _, name, args = e
            wdef = self.ir["workouts"].get(name)
            wspec = self.ir["workout_specs"].get(name)
            if wdef is None:
                return []
            if wspec is None:
                return None
            arg_states = self._eval_expr_list(sym, args)
            if arg_states is None:
                return None
            out = []
            for arg_vals, s1 in arg_states:
                if len(wdef["params"]) != len(arg_vals):
                    continue
                bound_locals = list(zip(wdef["params"], arg_vals))
                call_fields = self._check_call_thing_fields(s1, bound_locals, wspec["thingFields"])
                if call_fields is None:
                    return None
                sym_callee = dict(s1)
                sym_callee["locals"] = bound_locals
                sym_callee["maybeLocals"] = []
                sym_callee["answer"] = None
                sym_callee["oldGlobals"] = list(s1["globals"])
                sym_callee["oldHeap"] = list(s1["heap"])
                if not self._check_cond(sym_callee, wdef["pre"]):
                    return None
                m = self._modifies_stmt(16, True, wdef["body"])
                fr = _py_fresh_sym_val(wspec["returnKind"], s1["nextId"])
                if fr is None:
                    return None
                rsv, nid1 = fr
                gs_end, nid2 = self._havoc_call_globals(m["globals"], wspec["globals"], s1["globals"], nid1)
                hp_end, nid3 = self._havoc_call_heap(m["createsThing"], m["fields"], call_fields, s1, s1["heap"], nid2)
                sym_end = dict(sym_callee)
                sym_end["globals"] = gs_end
                sym_end["locals"] = [(x, None if x in m["locals"] else opt) for x, opt in bound_locals]
                sym_end["maybeLocals"] = list(m["letLocals"])
                sym_end["heap"] = hp_end
                sym_end["answer"] = rsv
                sym_end["nextId"] = nid3
                ps = self._assume_expr(True, sym_end, wdef["post"])
                if ps is None:
                    ps = [sym_end]
                for sp in ps:
                    sb = dict(sp)
                    sb["globals"] = s1["globals"]
                    sb["locals"] = s1["locals"]
                    sb["maybeLocals"] = s1["maybeLocals"]
                    sb["heap"] = s1["heap"]
                    sb["oldGlobals"] = s1["oldGlobals"]
                    sb["oldHeap"] = s1["oldHeap"]
                    sb["answer"] = s1["answer"]
                    out.append((rsv, sb))
            return out
        if tag in ("neg", "abs", "not"):
            vs = self._eval_expr(sym, e[1])
            if vs is None:
                return None
            out = []
            for sv, s1 in vs:
                if tag == "neg" and sv[0] == "num":
                    out.append((("num", sv[1].neg()), s1))
                elif tag == "not" and sv[0] == "bool":
                    out.append((("bool", ("not", sv[1])), s1))
                elif tag == "abs" and sv[0] == "num":
                    for s2 in self._assume_bool(True, ("lin", _LinFact(sv[1], False)), s1):
                        out.append((sv, s2))
                    for s2 in self._assume_bool(True, ("lin", _LinFact(sv[1].neg(), True)), s1):
                        out.append((("num", sv[1].neg()), s2))
            return out
        if tag in ("bin", "cmp"):
            op = e[1]
            ls = self._eval_expr(sym, e[2])
            if ls is None:
                return None
            out = []
            for lv, s1 in ls:
                rs = self._eval_expr(s1, e[3])
                if rs is None:
                    return None
                for rv, s2 in rs:
                    if tag == "bin" and lv[0] == "num" and rv[0] == "num":
                        a, b = lv[1], rv[1]
                        if op == "+":
                            out.append((("num", a.add(b)), s2))
                        elif op == "-":
                            out.append((("num", a.sub(b)), s2))
                        elif op == "*":
                            if not a.terms:
                                out.append((("num", b.scale(a.const)), s2))
                            elif not b.terms:
                                out.append((("num", a.scale(b.const)), s2))
                            else:
                                nid = s2["nextId"]
                                ns = dict(s2)
                                ns["nextId"] = nid + 1
                                out.append((("num", _LinExpr.of_var(nid)), ns))
                        elif op == "/":
                            if not b.terms:
                                if b.const != 0:
                                    out.append((("num", a.scale(Fraction(1) / b.const)), s2))
                            else:
                                nid = s2["nextId"]
                                ns = dict(s2)
                                ns["nextId"] = nid + 1
                                out.append((("num", _LinExpr.of_var(nid)), ns))
                    elif tag == "cmp":
                        if op in ("==", "!="):
                            eqb = self._sym_val_eq(lv, rv)
                            if eqb is not None:
                                out.append((("bool", eqb if op == "==" else ("not", eqb)), s2))
                        elif lv[0] == "num" and rv[0] == "num":
                            a, b = lv[1], rv[1]
                            f = _LinFact(b.sub(a), op == "<") if op in ("<", "<=") else _LinFact(a.sub(b), op == ">")
                            out.append((("bool", ("lin", f)), s2))
            return out
        if tag in ("and", "or"):
            ls = self._eval_expr(sym, e[1])
            if ls is None:
                return None
            out = []
            for lv, s1 in ls:
                if lv[0] == "bool":
                    if tag == "and":
                        for sf in self._assume_bool(False, lv[1], s1):
                            out.append((("bool", ("lit", False)), sf))
                        for st in self._assume_bool(True, lv[1], s1):
                            rs = self._eval_expr(st, e[2])
                            if rs is None:
                                return None
                            for rv, s2 in rs:
                                if rv[0] == "bool":
                                    out.append((rv, s2))
                    else:
                        for st in self._assume_bool(True, lv[1], s1):
                            out.append((("bool", ("lit", True)), st))
                        for sf in self._assume_bool(False, lv[1], s1):
                            rs = self._eval_expr(sf, e[2])
                            if rs is None:
                                return None
                            for rv, s2 in rs:
                                if rv[0] == "bool":
                                    out.append((rv, s2))
            return out
        return None

    def _check_stmt(self, in_call: bool, post_opt, st, sym):
        tag = st[0]
        if tag == "skip":
            return [sym]
        if tag == "assignVar":
            _, x, e, is_let = st
            evs = self._eval_expr(sym, e)
            if evs is None:
                return None
            return [self._set_var(s1, x, sv, is_let, in_call) for sv, s1 in evs]
        if tag == "assignField":
            _, target, f, e = st
            ts = self._eval_expr(sym, target)
            if ts is None:
                return None
            out = []
            for tv, s1 in ts:
                if tv[0] == "thing":
                    evs = self._eval_expr(s1, e)
                    if evs is None:
                        return None
                    for sv, s2 in evs:
                        out.extend(self._write_field(8, tv[1], f, sv, s2))
            return out
        if tag == "createThing":
            _, tid, fields = st
            cur = [([], sym)]
            for fn, fe in fields:
                nxt = []
                for acc, s1 in cur:
                    vs = self._eval_expr(s1, fe)
                    if vs is None:
                        return None
                    for sv, s2 in vs:
                        nxt.append((acc + [(fn, sv)], s2))
                cur = nxt
            out = []
            for kvs, s1 in cur:
                if _py_assoc_has(s1["namedThings"], tid):
                    return None
                sid, s2 = self._ensure_named_thing(s1, tid)
                ns = dict(s2)
                ns["heap"] = [((sid, fn), sv) for fn, sv in kvs] + s2["heap"]
                out.append(ns)
            return out
        if tag == "seq":
            mid = self._check_stmt(in_call, post_opt, st[1], sym)
            if mid is None:
                return None
            out = []
            for s1 in mid:
                r = self._check_stmt(in_call, post_opt, st[2], s1)
                if r is None:
                    return None
                out.extend(r)
            return out
        if tag == "ifElse":
            _, cond, yes_b, no_b = st
            cvs = self._eval_expr(sym, cond)
            if cvs is None:
                return None
            out = []
            for cv, s1 in cvs:
                if cv[0] == "bool":
                    ys = []
                    for sy in self._assume_bool(True, cv[1], s1):
                        r = self._check_stmt(in_call, post_opt, yes_b, sy)
                        if r is None:
                            return None
                        ys.extend(r)
                    ns = []
                    for sn in self._assume_bool(False, cv[1], s1):
                        r = self._check_stmt(in_call, post_opt, no_b, sn)
                        if r is None:
                            return None
                        ns.extend(r)
                    out.extend(ys + ns)
            return out
        if tag == "repeatN":
            _, count_e, inv_opt, body = st
            cvs = self._eval_expr(sym, count_e)
            if cvs is None:
                return None
            out = []
            for cv, s1 in cvs:
                if cv[0] == "num":
                    r = cv[1]
                    if not r.terms and r.const.denominator == 1 and 0 <= r.const.numerator <= 8:
                        if inv_opt is not None and not self._check_cond(s1, inv_opt):
                            return None
                        cur = [s1]
                        for _ in range(int(r.const.numerator)):
                            nxt = []
                            for st_i in cur:
                                ab = self._check_stmt(in_call, post_opt, body, st_i)
                                if ab is None:
                                    return None
                                for sa in ab:
                                    if inv_opt is not None and not self._check_cond(sa, inv_opt):
                                        return None
                                    nxt.append(sa)
                            cur = nxt
                        out.extend(cur)
                    else:
                        if inv_opt is None or not self._check_cond(s1, inv_opt):
                            return None
                        m = self._modifies_stmt(16, in_call, body)
                        gs1, _, nid1 = self._havoc_globals(m["globals"], s1["globals"], s1["nextId"])
                        ls1, _, nid2 = self._havoc_locals(m["locals"], s1["locals"], nid1)
                        hp1, _, nid3 = self._havoc_heap(m["createsThing"], m["fields"], s1["heap"], nid2)
                        sh = dict(s1)
                        sh["globals"] = gs1
                        sh["locals"] = ls1
                        sh["maybeLocals"] = m["letLocals"] + s1["maybeLocals"]
                        sh["heap"] = hp1
                        sh["nextId"] = nid3
                        loop_states = self._assume_expr(True, sh, inv_opt)
                        if loop_states is None:
                            return None
                        for sl in loop_states:
                            ab = self._check_stmt(in_call, post_opt, body, sl)
                            if ab is None:
                                return None
                            for sa in ab:
                                if not self._check_cond(sa, inv_opt):
                                    return None
                        out.extend(loop_states)
            return out
        if tag == "whileLoop":
            _, cond, inv, measure, body = st
            if not self._check_cond(sym, inv):
                return None
            m = self._modifies_stmt(16, in_call, body)
            gs1, _, nid1 = self._havoc_globals(m["globals"], sym["globals"], sym["nextId"])
            ls1, _, nid2 = self._havoc_locals(m["locals"], sym["locals"], nid1)
            hp1, _, nid3 = self._havoc_heap(m["createsThing"], m["fields"], sym["heap"], nid2)
            sh = dict(sym)
            sh["globals"] = gs1
            sh["locals"] = ls1
            sh["maybeLocals"] = m["letLocals"] + sym["maybeLocals"]
            sh["heap"] = hp1
            sh["nextId"] = nid3
            inv_states = self._assume_expr(True, sh, inv)
            if inv_states is None:
                return None
            out = []
            for si in inv_states:
                cvs = self._eval_expr(si, cond)
                if cvs is None:
                    return None
                for cv, si1 in cvs:
                    if cv[0] == "bool":
                        exits = self._assume_bool(False, cv[1], si1)
                        enters = self._assume_bool(True, cv[1], si1)
                        for sb in enters:
                            m0s = self._eval_pure(True, sb, measure)
                            if m0s is None:
                                return None
                            for mv0, sm0 in m0s:
                                if mv0[0] != "num" or not self._entails(sm0, ("lin", _LinFact(mv0[1], False))):
                                    return None
                                ab = self._check_stmt(in_call, post_opt, body, sm0)
                                if ab is None:
                                    return None
                                for sa in ab:
                                    if not self._check_cond(sa, inv):
                                        return None
                                    m1s = self._eval_pure(True, sa, measure)
                                    if m1s is None:
                                        return None
                                    for mv1, sm1 in m1s:
                                        if mv1[0] != "num":
                                            return None
                                        dec = mv0[1].sub(mv1[1].add(_LinExpr.of_rat(1)))
                                        if not self._entails(sm1, ("lin", _LinFact(dec, False))):
                                            return None
                        out.extend(exits)
            return out
        if tag == "callVerb":
            _, name, args, ret_var, is_let = st
            vdef = self.ir["verbs"].get(name)
            vspec = self.ir["verb_specs"].get(name)
            if vdef is None:
                return []
            if vspec is None:
                return None
            arg_states = self._eval_expr_list(sym, args)
            if arg_states is None:
                return None
            out = []
            for arg_vals, s1 in arg_states:
                if len(vdef["params"]) != len(arg_vals):
                    continue
                bound_locals = list(zip(vdef["params"], arg_vals))
                call_fields = self._check_call_thing_fields(s1, bound_locals, vspec["thingFields"])
                if call_fields is None:
                    return None
                sym_callee = dict(s1)
                sym_callee["locals"] = bound_locals
                sym_callee["maybeLocals"] = []
                sym_callee["answer"] = None
                sym_callee["oldGlobals"] = list(s1["globals"])
                sym_callee["oldHeap"] = list(s1["heap"])
                if not self._check_cond(sym_callee, vdef["pre"]):
                    return None
                m = self._modifies_stmt(16, True, vdef["body"])
                if vdef["returns"]:
                    fr = _py_fresh_sym_val(vspec["returnKind"], s1["nextId"])
                    if fr is None:
                        return None
                    ret_opt, nid1 = fr
                else:
                    ret_opt, nid1 = None, s1["nextId"]
                gs_end, nid2 = self._havoc_call_globals(m["globals"], vspec["globals"], s1["globals"], nid1)
                hp_end, nid3 = self._havoc_call_heap(m["createsThing"], m["fields"], call_fields, s1, s1["heap"], nid2)
                sym_end = dict(sym_callee)
                sym_end["globals"] = gs_end
                sym_end["locals"] = [(x, None if x in m["locals"] else opt) for x, opt in bound_locals]
                sym_end["maybeLocals"] = list(m["letLocals"])
                sym_end["heap"] = hp_end
                sym_end["answer"] = ret_opt
                sym_end["nextId"] = nid3
                ps = self._assume_expr(True, sym_end, vdef["post"])
                if ps is None:
                    ps = [sym_end]
                for sp in ps:
                    sb = dict(sp)
                    sb["locals"] = s1["locals"]
                    sb["maybeLocals"] = s1["maybeLocals"]
                    sb["oldGlobals"] = s1["oldGlobals"]
                    sb["oldHeap"] = s1["oldHeap"]
                    sb["answer"] = s1["answer"]
                    if ret_var is not None and ret_opt is not None:
                        sb = self._set_var(sb, ret_var, ret_opt, is_let, in_call)
                    out.append(sb)
            return out
        if tag == "returnVal":
            e_opt = st[1]
            if e_opt is None:
                if post_opt is not None and not post_opt["returns"]:
                    se = dict(sym)
                    se["answer"] = None
                    if not self._check_cond(se, post_opt["post"]):
                        return None
                return []
            evs = self._eval_expr(sym, e_opt)
            if evs is None or post_opt is None:
                return None
            for sv, s1 in evs:
                se = dict(s1)
                se["answer"] = sv
                if not self._check_cond(se, post_opt["post"]):
                    return None
            return []
        if tag == "tryCatch":
            bs = self._check_stmt(in_call, post_opt, st[1], sym)
            hs = self._check_stmt(in_call, post_opt, st[2], sym)
            if bs is None or hs is None:
                return None
            return bs + hs
        if tag == "fail":
            return []
        if tag == "promise":
            return [sym] if self._check_cond(sym, st[1]) else None
        return None

    def harvest(self, check_main: bool = False) -> list[list[tuple[int, Fraction]]]:
        for name, vdef in self.ir["verbs"].items():
            vspec = self.ir["verb_specs"].get(name)
            if vspec is None:
                continue
            built = self._build_sym_from_spec(vspec)
            if built is None:
                continue
            sym0, _ = built
            pre_states = self._assume_expr(True, sym0, vdef["pre"])
            if pre_states is None:
                continue
            po = {"post": vdef["post"], "returns": vdef["returns"]}
            for s1 in pre_states:
                ends = self._check_stmt(True, po, vdef["body"], s1)
                if ends is not None and not vdef["returns"]:
                    for se in ends:
                        send = dict(se)
                        send["answer"] = None
                        self._check_cond(send, vdef["post"])
        for name, wdef in self.ir["workouts"].items():
            wspec = self.ir["workout_specs"].get(name)
            if wspec is None:
                continue
            built = self._build_sym_from_spec(wspec)
            if built is None:
                continue
            sym0, _ = built
            pre_states = self._assume_expr(True, sym0, wdef["pre"])
            if pre_states is None:
                continue
            po = {"post": wdef["post"], "returns": True}
            for s1 in pre_states:
                self._check_stmt(True, po, wdef["body"], s1)
        if check_main:
            sym0 = {
                "globals": [],
                "locals": [],
                "maybeLocals": [],
                "heap": [],
                "oldGlobals": [],
                "oldHeap": [],
                "answer": None,
                "linFacts": [],
                "boolFacts": [],
                "thingEqs": [],
                "thingNeqs": [],
                "namedThings": [],
                "nextId": 0,
            }
            self._check_stmt(False, None, self.ir["main"], sym0)
        return [list(c) for c in self.certs]


def translate_symbolic_to_lean(source: str, check_main: bool = False):
    program = compile_without_promise_gate(source)
    translator = SymbolicToLeanTranslator(program.compiler)
    prog_lean, spec_lean, ir = translator.translate_symbolic_program(program)
    harvester = _PySymHarvester(ir)
    pool = harvester.harvest(check_main=check_main)
    pool_lean = _lean_list(_lean_cert(c) for c in pool)
    return program, prog_lean, spec_lean, pool_lean, pool


def _run_lean_symbolic_batch(lean: str, entries: list[tuple[str, str, str, str, bool]]) -> dict[str, bool]:
    rows = []
    for name, prog_lean, spec_lean, pool_lean, check_prog in entries:
        mode = "true" if check_prog else "false"
        rows.append(f"    ({_lean_str(name)}, {prog_lean}, {spec_lean}, {pool_lean}, {mode})")
    body = ",\n".join(rows)
    script = f'''{SEMANTICS_LEAN.read_text(encoding="utf-8")}

open EnglishScriptSemantics
open EnglishScriptSymbolic

def main : IO Unit := do
  let cases : List (String × Program × EnvSpec × CertPool × Bool) := [
{body}
  ]
  for (name, prog, specs, pool, checkProg) in cases do
    let ok := if checkProg then symCheckProgram prog specs InitSpec.empty pool
              else symCheckEnv prog.env specs pool
    IO.println s!"{{name}}|{{ok}}"
'''
    with tempfile.TemporaryDirectory() as folder:
        harness = Path(folder) / "SymCheckBatch.lean"
        harness.write_text(script, encoding="utf-8")
        completed = subprocess.run(
            [lean, "-M", "4000", "--run", str(harness)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0:
            raise AssertionError(f"Lean symbolic harness failed:\n{completed.stdout}\n{completed.stderr}")
    out = {}
    for line in completed.stdout.splitlines():
        if "|" in line:
            k, v = line.split("|", 1)
            out[k] = (v == "true")
    return out


@dataclass(frozen=True)
class FuzzVerbCase:
    name: str
    source: str
    runtime_template: str
    param_kinds: tuple[str, ...]
    pre_check: object
    post_check: object
    returns_value: bool


def _fmt_es_num(v: Fraction) -> str:
    if v.denominator == 1:
        return str(v.numerator)
    if v.denominator in (2, 4, 5, 8, 10):
        return str(float(v))
    return f"({v.numerator} divided by {v.denominator})"


def _build_symbolic_fuzz_cases() -> list[FuzzVerbCase]:
    rng = random.Random(2026048702)
    cases: list[FuzzVerbCase] = []

    for idx in range(18):
        c1 = rng.choice([1, 2, 3])
        c2 = rng.choice([1, 2, 3])
        c3 = rng.choice([1, 2])
        lb1 = rng.choice([0, 1, 2])
        lb2 = rng.choice([0, 1, 2])
        lb3 = rng.choice([1, 2])
        exact_min = c1 * lb1 + c2 * lb2 + c3 * lb3
        make_false = (idx % 3 == 2)
        claimed = exact_min + rng.choice([1, 2]) if make_false else exact_min - rng.choice([0, 1])
        use_flag = (idx % 2 == 0)
        if use_flag:
            bonus = rng.choice([0, 1, 2])
            src = f'''Use structured English.
To compute a x (number) with a y (number) by a z (number) for a flag (yes or no), giving (number):
  This verb works only when x is at least {lb1} and y is at least {lb2} and z is at least {lb3}.
  By the end, the answer is at least {claimed}.
  Let total be x times {c1} plus y times {c2} plus z times {c3}.
  If flag is yes:
    Add {bonus} to total.
  Otherwise:
    Add 0 to total.
  In every case, total is at least {claimed}.
  The answer is total.
'''
            rt_tmpl = src.replace("In every case,", "For example,")
            cases.append(FuzzVerbCase(
                f"fuzz_lin_flag_{idx}",
                src,
                rt_tmpl,
                ("num", "num", "num", "bool"),
                lambda x, y, z, f, a=lb1, b=lb2, c=lb3: x >= a and y >= b and z >= c,
                lambda ans, _w, cl=claimed: ans >= cl,
                True,
            ))
        else:
            src = f'''Use structured English.
To compute a x (number) with a y (number) by a z (number), giving (number):
  This verb works only when x is at least {lb1} and y is at least {lb2} and z is at least {lb3}.
  By the end, the answer is at least {claimed}.
  Let total be x times {c1} plus y times {c2} plus z times {c3}.
  In every case, total is at least {claimed}.
  The answer is total.
'''
            rt_tmpl = src.replace("In every case,", "For example,")
            cases.append(FuzzVerbCase(
                f"fuzz_lin_{idx}",
                src,
                rt_tmpl,
                ("num", "num", "num"),
                lambda x, y, z, a=lb1, b=lb2, c=lb3: x >= a and y >= b and z >= c,
                lambda ans, _w, cl=claimed: ans >= cl,
                True,
            ))

    for idx in range(16):
        distinct_guard = (idx % 2 == 0)
        post_mode = idx % 4
        guard = "amount is more than 0 and the giver is not the taker" if distinct_guard else "amount is more than 0"
        if post_mode == 0:
            post = "the giver's balance is the giver's balance as it was minus amount"
            post_fn = lambda _a, st: st["g_after"] == st["g_before"] - st["amt"]
        elif post_mode == 1:
            post = "the giver's balance plus the taker's balance is the giver's balance as it was plus the taker's balance as it was"
            post_fn = lambda _a, st: st["g_after"] + st["t_after"] == st["g_before"] + st["t_before"]
        elif post_mode == 2:
            post = "the taker's balance is the taker's balance as it was plus amount"
            post_fn = lambda _a, st: st["t_after"] == st["t_before"] + st["amt"]
        else:
            post = "the giver's balance is the giver's balance as it was plus amount"
            post_fn = lambda _a, st: st["g_after"] == st["g_before"] + st["amt"]
        src = f'''Use structured English.
A wallet has a balance (number).
To move an amount (number) from a giver (wallet) to a taker (wallet):
  This verb works only when {guard}.
  By the end, {post}.
  Subtract amount from the giver's balance.
  Add amount to the taker's balance.
'''
        cases.append(FuzzVerbCase(
            f"fuzz_alias_{idx}_d{int(distinct_guard)}_m{post_mode}",
            src,
            src,
            ("num", "wallet", "wallet"),
            lambda amt, g_id, t_id, dg=distinct_guard: amt > 0 and ((not dg) or g_id != t_id),
            post_fn,
            False,
        ))

    for idx in range(12):
        bad_pre = (idx % 3 == 1)
        bad_post = (idx % 3 == 2)
        shift = rng.choice([1, 2, 3])
        caller_lb = -1 if bad_pre else 0
        claimed_shift = shift + 2 if bad_post else shift
        src = f'''Use structured English.
To work out the lifted (number) of a base (number):
  This value works only when base is at least 0.
  By the end, the answer is base plus {shift}.
  The answer is base plus {shift}.

To pipeline a x (number), giving (number):
  This verb works only when x is at least {caller_lb}.
  By the end, the answer is at least x plus {claimed_shift}.
  Let y be the lifted of x.
  In every case, y is at least x plus {claimed_shift}.
  The answer is y.
'''
        rt_tmpl = src.replace("In every case,", "For example,")
        cases.append(FuzzVerbCase(
            f"fuzz_call_{idx}",
            src,
            rt_tmpl,
            ("num",),
            lambda x, lb=caller_lb: x >= lb,
            lambda ans, st, cs=claimed_shift: ans >= st["x"] + cs,
            True,
        ))

    for idx in range(10):
        mode = idx % 4
        if mode == 0:
            dec = "1"
            inv = "k is at least 0 and acc is at least 0"
            post = "the answer is at least 0"
            pre_lb = 0
            post_fn = lambda ans, _st: ans >= 0
        elif mode == 1:
            dec = "0.5"
            inv = "k is at least 0 and acc is at least 0"
            post = "the answer is at least 0"
            pre_lb = 0
            post_fn = lambda ans, _st: ans >= 0
        elif mode == 2:
            dec = "1"
            inv = "k is at least 0 and acc is at most 1"
            post = "the answer is at most 1"
            pre_lb = 0
            post_fn = lambda ans, _st: ans <= 1
        else:
            dec = "1"
            inv = "k is at least 0 and acc is at least 0"
            post = "the answer is at least 5"
            pre_lb = 0
            post_fn = lambda ans, _st: ans >= 5
        src = f'''Use structured English.
To countdown a n (number), giving (number):
  This verb works only when n is at least {pre_lb}.
  By the end, {post}.
  Let k be n.
  Let acc be 0.
  While k is at least 1:
    Each time round, {inv}.
    Each time round, k gets smaller.
    Add 1 to acc.
    Subtract {dec} from k.
  The answer is acc.
'''
        cases.append(FuzzVerbCase(
            f"fuzz_while_{idx}_m{mode}",
            src,
            src,
            ("num",),
            lambda n, lb=pre_lb: n >= lb and n <= 20,
            post_fn,
            True,
        ))

    for idx in range(8):
        const_rep = (idx % 2 == 0)
        bad_post = (idx % 4 == 3)
        step = rng.choice([1, 2])
        if const_rep:
            reps = rng.choice([2, 3, 4])
            claimed = reps * step + (1 if bad_post else 0)
            src = f'''Use structured English.
To stepup a base (number), giving (number):
  This verb works only when base is at least 0.
  By the end, the answer is at least base plus {claimed}.
  Let total be base.
  Repeat {reps} times:
    Each time round, total is at least base.
    Add {step} to total.
  The answer is total.
'''
            cases.append(FuzzVerbCase(
                f"fuzz_rep_const_{idx}",
                src,
                src,
                ("num",),
                lambda base: base >= 0,
                lambda ans, st, cl=claimed: ans >= st["x"] + cl,
                True,
            ))
        else:
            claimed_extra = 5 if bad_post else 0
            src = f'''Use structured English.
To stepdyn a base (number) for a reps (number), giving (number):
  This verb works only when base is at least 0 and reps is at least 0.
  By the end, the answer is at least base plus {claimed_extra}.
  Let total be base.
  Repeat reps times:
    Each time round, total is at least base.
    Add {step} to total.
  The answer is total.
'''
            cases.append(FuzzVerbCase(
                f"fuzz_rep_sym_{idx}",
                src,
                src,
                ("num", "num"),
                lambda base, t: base >= 0 and t >= 0 and t.denominator == 1 and t <= 12,
                lambda ans, st, ce=claimed_extra: ans >= st["x"] + ce,
                True,
            ))

    for idx in range(8):
        bad_handler = (idx % 2 == 1)
        handler_add = -5 if bad_handler else 2
        src = f'''Use structured English.
To safely a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is at least x.
  Let res be x.
  Try:
    Set res to -100.
    Fail because "boom".
  If that fails:
    Add {handler_add} to res.
  In every case, res is at least x.
  The answer is res.
'''
        rt_tmpl = src.replace("In every case,", "For example,")
        cases.append(FuzzVerbCase(
            f"fuzz_try_{idx}",
            src,
            rt_tmpl,
            ("num",),
            lambda x: x >= 0,
            lambda ans, st: ans >= st["x"],
            True,
        ))

    return cases


def _run_concrete_inputs_on_fuzz_case(case: FuzzVerbCase, rng: random.Random) -> str | None:
    """Run concrete inputs meeting works-only-when; return failure description or None."""
    num_pool = [Fraction(0), Fraction(1), Fraction(2), Fraction(3), Fraction(5), Fraction(1, 2), Fraction(3, 2), Fraction(-1), Fraction(7, 2)]
    tested = 0
    for trial in range(40):
        if case.param_kinds == ("num", "num", "num", "bool"):
            args = (
                num_pool[trial % len(num_pool)] if trial < 12 else Fraction(rng.randint(-1, 6), rng.choice([1, 2])),
                num_pool[(trial // 2) % len(num_pool)] if trial < 12 else Fraction(rng.randint(-1, 6), rng.choice([1, 2])),
                num_pool[(trial // 3) % len(num_pool)] if trial < 12 else Fraction(rng.randint(0, 6), rng.choice([1, 2])),
                (trial % 2 == 0),
            )
            if not case.pre_check(*args):
                continue
            x, y, z, flag = args
            flag_s = "yes" if flag else "no"
            driver = (
                case.runtime_template
                + f"\nCompute {_fmt_es_num(x)} with {_fmt_es_num(y)} by {_fmt_es_num(z)} for {flag_s} and let outval be the result.\n"
            )
            ctx = {"x": x}
        elif case.param_kinds == ("num", "num", "num"):
            args = (
                num_pool[trial % len(num_pool)] if trial < 12 else Fraction(rng.randint(-1, 6), rng.choice([1, 2])),
                num_pool[(trial // 2) % len(num_pool)] if trial < 12 else Fraction(rng.randint(-1, 6), rng.choice([1, 2])),
                num_pool[(trial // 3) % len(num_pool)] if trial < 12 else Fraction(rng.randint(0, 6), rng.choice([1, 2])),
            )
            if not case.pre_check(*args):
                continue
            x, y, z = args
            driver = (
                case.runtime_template
                + f"\nCompute {_fmt_es_num(x)} with {_fmt_es_num(y)} by {_fmt_es_num(z)} and let outval be the result.\n"
            )
            ctx = {"x": x}
        elif case.param_kinds == ("num", "wallet", "wallet"):
            amt = Fraction(rng.randint(1, 10), rng.choice([1, 2])) if trial >= 4 else Fraction(trial + 1, 2)
            aliased = (trial % 2 == 0)
            g_id = "First"
            t_id = "First" if aliased else "Second"
            if not case.pre_check(amt, g_id, t_id):
                continue
            b1 = Fraction(rng.randint(0, 20), 2)
            b2 = Fraction(rng.randint(0, 20), 2)
            driver = (
                case.runtime_template
                + f"\nThere is a wallet called First whose balance is {_fmt_es_num(b1)}.\n"
                + f"There is a wallet called Second whose balance is {_fmt_es_num(b2)}.\n"
                + f"Move {_fmt_es_num(amt)} from {g_id} to {t_id}.\n"
            )
            ctx = {"amt": amt, "g_before": b1, "t_before": b1 if aliased else b2, "aliased": aliased}
            args = (amt, g_id, t_id, b1, b2)
        elif case.param_kinds == ("num",):
            x = num_pool[trial % len(num_pool)] if trial < 9 else Fraction(rng.randint(-2, 10), rng.choice([1, 2]))
            if not case.pre_check(x):
                continue
            verb_word = "Pipeline" if "To pipeline" in case.source else (
                "Countdown" if "To countdown" in case.source else (
                    "Stepup" if "To stepup" in case.source else "Safely"
                )
            )
            driver = case.runtime_template + f"\n{verb_word} {_fmt_es_num(x)} and let outval be the result.\n"
            ctx = {"x": x}
            args = (x,)
        elif case.param_kinds == ("num", "num"):
            base = Fraction(rng.randint(0, 8), rng.choice([1, 2]))
            times = Fraction(trial % 6)
            if not case.pre_check(base, times):
                continue
            driver = (
                case.runtime_template
                + f"\nStepdyn {_fmt_es_num(base)} for {_fmt_es_num(times)} and let outval be the result.\n"
            )
            ctx = {"x": base, "times": times}
            args = (base, times)
        else:
            continue

        tested += 1
        try:
            prog = compile_without_promise_gate(driver)
            world = prog.run(out=lambda *_: None)
        except EnglishError as exc:
            return f"Runtime error on input {args}: {exc}"

        if case.returns_value:
            ans = Fraction(world.globals.vars["outval"])
            if not case.post_check(ans, ctx):
                return f"By the end broken on input {args}: got {ans}"
        else:
            ctx["g_after"] = Fraction(world.named["first"].fields["balance"])
            ctx["t_after"] = ctx["g_after"] if ctx["aliased"] else Fraction(world.named["second"].fields["balance"])
            if not case.post_check(None, ctx):
                return f"By the end broken on input {args}: state={ctx}"
        if tested >= 20:
            break
    if tested == 0:
        return "No concrete inputs matched works-only-when"
    return None


class LeanSymbolicCheckerTests(unittest.TestCase):
    def test_farkas_certificate_verification_and_rejection(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")

        three_var_src = '''Use structured English.
To blend a x (number) with a y (number) by a z (number), giving (number):
  This verb works only when x is at least 0.5 and y is at least 0.25 and z is at least 0.25.
  By the end, the answer is at least 3.
  The answer is x times 2 plus y times 4 plus z times 4.
'''
        _, prog_lean, spec_lean, pool_lean, pool = translate_symbolic_to_lean(three_var_src)
        self.assertTrue(len(pool) >= 1, "Expected Python Farkas solver to produce a non-trivial certificate")

        nonlinear_src = '''Use structured English.
To squareprod a x (number) with a y (number), giving (number):
  This verb works only when x is at least 0 and y is at least 0.
  By the end, the answer is at least 0.
  The answer is x times y.
'''
        _, nl_prog, nl_spec, nl_pool, _ = translate_symbolic_to_lean(nonlinear_src)

        script = f'''{SEMANTICS_LEAN.read_text(encoding="utf-8")}

open EnglishScriptSemantics
open EnglishScriptSymbolic

def main : IO Unit := do
  let prog : Program := {prog_lean}
  let specs : EnvSpec := {spec_lean}
  let pool : CertPool := {pool_lean}
  IO.println s!"no_pool|{{symCheckEnv prog.env specs []}}"
  IO.println s!"with_pool|{{symCheckEnv prog.env specs pool}}"

  let nlProg : Program := {nl_prog}
  let nlSpecs : EnvSpec := {nl_spec}
  let nlPool : CertPool := {nl_pool}
  IO.println s!"nonlinear|{{symCheckEnv nlProg.env nlSpecs nlPool}}"

  let f0 : LinFact := ⟨⟨mkRat 1 1, [(0, mkRat (-1) 1)]⟩, false⟩
  let f1 : LinFact := ⟨⟨mkRat (-2) 1, [(0, mkRat 1 1)]⟩, false⟩
  let facts : List LinFact := [f0, f1]
  IO.println s!"valid_cert|{{checkFarkasUnsat facts [(0, 1), (1, 1)]}}"
  IO.println s!"neg_weight|{{checkFarkasUnsat facts [(0, -1), (1, 1)]}}"
  IO.println s!"oob_index|{{checkFarkasUnsat facts [(0, 1), (5, 1)]}}"
  IO.println s!"uncanceled|{{checkFarkasUnsat facts [(0, 1), (1, 2)]}}"
  IO.println s!"nonneg_const|{{checkFarkasUnsat [⟨⟨0, [(0, 1)]⟩, false⟩, ⟨⟨0, [(0, -1)]⟩, false⟩] [(0, 1), (1, 1)]}}"
'''
        with tempfile.TemporaryDirectory() as folder:
            harness = Path(folder) / "FarkasTest.lean"
            harness.write_text(script, encoding="utf-8")
            completed = subprocess.run(
                [lean, "-M", "4000", "--run", str(harness)],
                cwd=ROOT,
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)

        results = dict(line.split("|", 1) for line in completed.stdout.splitlines() if "|" in line)
        self.assertEqual(results["no_pool"], "false")
        self.assertEqual(results["with_pool"], "true")
        self.assertEqual(results["nonlinear"], "false")
        self.assertEqual(results["valid_cert"], "true")
        self.assertEqual(results["neg_weight"], "false")
        self.assertEqual(results["oob_index"], "false")
        self.assertEqual(results["uncanceled"], "false")
        self.assertEqual(results["nonneg_const"], "false")

    def test_symbolic_checker_features_and_aliasing(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")

        cases = [
            ("branch_early_return_ok", False, True, '''Use structured English.
To clamp a x (number) for a cap (yes or no), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is at least 0.
  If cap is yes and x is more than 10:
    The answer is 10.
  In every case, x is at least 0.
  The answer is x.
'''),
            ("branch_early_return_bad", False, False, '''Use structured English.
To clamp a x (number) for a cap (yes or no), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is at least 0.
  If cap is yes:
    The answer is -1.
  The answer is x.
'''),
            ("alias_transfer_with_guard_ok", False, True, '''Use structured English.
A wallet has a balance (number).
To transfer an amount (number) from a giver (wallet) to a taker (wallet):
  This verb works only when amount is more than 0 and the giver is not the taker.
  By the end, the giver's balance is the giver's balance as it was minus amount.
  Subtract amount from the giver's balance.
  Add amount to the taker's balance.
'''),
            ("alias_transfer_without_guard_bad", False, False, '''Use structured English.
A wallet has a balance (number).
To transfer an amount (number) from a giver (wallet) to a taker (wallet):
  This verb works only when amount is more than 0.
  By the end, the giver's balance is the giver's balance as it was minus amount.
  Subtract amount from the giver's balance.
  Add amount to the taker's balance.
'''),
            ("alias_transfer_conservation_ok", False, True, '''Use structured English.
A wallet has a balance (number).
To transfer an amount (number) from a giver (wallet) to a taker (wallet):
  This verb works only when amount is more than 0.
  By the end, the giver's balance plus the taker's balance is the giver's balance as it was plus the taker's balance as it was.
  Subtract amount from the giver's balance.
  Add amount to the taker's balance.
'''),
            ("contract_call_ok", False, True, '''Use structured English.
To bump a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is x plus 2.
  The answer is x plus 2.

To caller a n (number), giving (number):
  This verb works only when n is at least 1.
  By the end, the answer is at least 3.
  Bump n and let res be the result.
  The answer is res.
'''),
            ("contract_call_pre_missing_bad", False, False, '''Use structured English.
To bump a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is x plus 2.
  The answer is x plus 2.

To caller a n (number), giving (number):
  By the end, the answer is n plus 2.
  Bump n and let res be the result.
  The answer is res.
'''),
            ("contract_thing_mutation_ok", False, True, '''Use structured English.
A wallet has a balance (number).
To deposit an amount (number) into a purse (wallet):
  This verb works only when amount is at least 0.
  By the end, the purse's balance is the purse's balance as it was plus amount.
  Add amount to the purse's balance.

To double deposit an amount (number) into a purse (wallet):
  This verb works only when amount is at least 0.
  By the end, the purse's balance is the purse's balance as it was plus amount times 2.
  Deposit amount into the purse.
  Deposit amount into the purse.
'''),
            ("workout_contract_ok", False, True, '''Use structured English.
To work out the halved (number) of a base (number):
  This value works only when base is at least 0.
  By the end, the answer is base divided by 2.
  The answer is base divided by 2.

To shrink a x (number), giving (number):
  This verb works only when x is at least 4.
  By the end, the answer is at least 2.
  Let h be the halved of x.
  The answer is h.
'''),
            ("repeat_const_ok", False, True, '''Use structured English.
To addfour a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is x plus 4.
  Let total be x.
  Repeat 4 times:
    Add 1 to total.
  The answer is total.
'''),
            ("repeat_sym_inv_ok", False, True, '''Use structured English.
To keepnonneg a x (number) for a count (number), giving (number):
  This verb works only when x is at least 0 and count is at least 0.
  By the end, the answer is at least 0.
  Let total be x.
  Repeat count times:
    Each time round, total is at least 0.
    Add 1 to total.
  The answer is total.
'''),
            ("repeat_sym_no_inv_bad", False, False, '''Use structured English.
To keepnonneg a x (number) for a count (number), giving (number):
  This verb works only when x is at least 0 and count is at least 0.
  By the end, the answer is at least 0.
  Let total be x.
  Repeat count times:
    Add 1 to total.
  The answer is total.
'''),
            ("while_ok", False, True, '''Use structured English.
To drain a n (number), giving (number):
  This verb works only when n is at least 0.
  By the end, the answer is at least 0.
  Let k be n.
  Let steps be 0.
  While k is at least 1:
    Each time round, k is at least 0 and steps is at least 0.
    Each time round, k gets smaller.
    Add 1 to steps.
    Subtract 1 from k.
  The answer is steps.
'''),
            ("while_small_drop_bad", False, False, '''Use structured English.
To drain a n (number), giving (number):
  This verb works only when n is at least 0.
  By the end, the answer is at least 0.
  Let k be n.
  While k is at least 1:
    Each time round, k is at least 0.
    Each time round, k gets smaller.
    Subtract 0.5 from k.
  The answer is k.
'''),
            ("while_neg_measure_bad", False, False, '''Use structured English.
To drain a n (number), giving (number):
  By the end, the answer is at most 0.
  Let k be n.
  While k is more than -5:
    Each time round, k is at least -6.
    Each time round, k gets smaller.
    Subtract 1 from k.
  The answer is 0.
'''),
            ("try_rollback_ok", False, True, '''Use structured English.
To safeinc a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is at least x.
  Let res be x.
  Try:
    Set res to -99.
    Fail because "abort".
  If that fails:
    Add 1 to res.
  The answer is res.
'''),
            ("try_rollback_bad", False, False, '''Use structured English.
To safeinc a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is at least x.
  Let res be x.
  Try:
    Set res to 99.
    Fail because "abort".
  If that fails:
    Subtract 1 from res.
  The answer is res.
'''),
            ("program_sym_ok", True, True, '''Use structured English.
To bump a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is x plus 1.
  The answer is x plus 1.

Let n be 5.
Bump n and let m be the result.
In every case, m is 6.
'''),
            ("program_sym_bad_call", True, False, '''Use structured English.
To bump a x (number), giving (number):
  This verb works only when x is at least 0.
  By the end, the answer is x plus 1.
  The answer is x plus 1.

Let n be -2.
Bump n and let m be the result.
'''),
        ]

        entries = []
        for name, check_prog, _, src in cases:
            _, prog_lean, spec_lean, pool_lean, _ = translate_symbolic_to_lean(src, check_main=check_prog)
            entries.append((name, prog_lean, spec_lean, pool_lean, check_prog))

        lean_results = _run_lean_symbolic_batch(lean, entries)
        for name, _, expected, _ in cases:
            with self.subTest(case=name):
                self.assertEqual(lean_results[name], expected, f"Unexpected Lean symbolic verdict for {name}")

    def test_differential_fuzzing_symbolic_verbs_with_unknown_inputs(self):
        lean = shutil.which("lean")
        if lean is None:
            self.skipTest("Lean 4 is not installed")

        fuzz_cases = _build_symbolic_fuzz_cases()
        self.assertGreaterEqual(len(fuzz_cases), 70)

        entries = []
        for case in fuzz_cases:
            _, prog_lean, spec_lean, pool_lean, _ = translate_symbolic_to_lean(case.source, check_main=False)
            entries.append((case.name, prog_lean, spec_lean, pool_lean, False))

        lean_verdicts = _run_lean_symbolic_batch(lean, entries)
        rng = random.Random(2026048799)

        lean_holds_count = 0
        py_holds_count = 0
        py_soundness_bugs = []

        for case in fuzz_cases:
            with self.subTest(case=case.name):
                lean_holds = lean_verdicts[case.name]
                py_results, _, _ = prove_source(case.source)
                py_holds = bool(py_results) and all(r.status == "holds" for r in py_results)
                if lean_holds:
                    lean_holds_count += 1
                if py_holds:
                    py_holds_count += 1
                if lean_holds or py_holds:
                    failure = _run_concrete_inputs_on_fuzz_case(case, rng)
                    if lean_holds:
                        self.assertIsNone(
                            failure,
                            f"LEAN SOUNDNESS BUG on {case.name}: {failure}\n{case.source}",
                        )
                    if py_holds and failure is not None:
                        py_soundness_bugs.append((case.name, failure, case.source))

        self.assertGreater(lean_holds_count, 20)
        self.assertGreater(py_holds_count, 20)
        self.assertEqual(
            py_soundness_bugs,
            [],
            "Python prover claimed holds on concrete-failing verb(s): "
            + "; ".join(f"{n}: {f}" for n, f, _ in py_soundness_bugs),
        )


if __name__ == "__main__":
    unittest.main()
