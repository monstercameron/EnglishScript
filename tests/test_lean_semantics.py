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
        probe = (
            source
            + "\n#print axioms EnglishScriptSemantics.checker_sound_and_terminating\n"
            + "#print axioms EnglishScriptSemantics.every_run_sound\n"
            + "#print axioms EnglishScriptSemantics.while_inductive_sound\n"
        )
        completed = subprocess.run(
            [lean, "--stdin"],
            input=probe,
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(completed.returncode, 0, completed.stdout + completed.stderr)
        allowed = {"propext", "Classical.choice", "Quot.sound"}
        lines = [line.strip() for line in completed.stdout.splitlines() if "depends on axioms:" in line]
        self.assertEqual(len(lines), 3, completed.stdout)
        for line in lines:
            self.assertNotIn("sorryAx", line)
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
                [lean, "--run", str(harness)],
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


if __name__ == "__main__":
    unittest.main()
