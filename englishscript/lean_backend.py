from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from .prover import (
    SAbs,
    SAdj,
    SAnswer,
    SAssign,
    SAtomic,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCall,
    SCmp,
    SCollLen,
    SCond,
    SConst,
    SFail,
    SField,
    SIf,
    SIn,
    SInColl,
    SIsKind,
    SIsNone,
    SIsWhole,
    SJudge,
    SListLit,
    SLoop,
    SMinMax,
    SMustSucceed,
    SMutate,
    SNeg,
    SNoop,
    SNot,
    SOldField,
    SOldVar,
    SOpaque,
    SOrElse,
    SPromise,
    SQuant,
    SRecord,
    SRecordCopy,
    SRefinementCheck,
    SReturn,
    SRound,
    SSeq,
    SSetAdj,
    SStrConcat,
    SStrLen,
    STagged,
    SUnknown,
    SVar,
    SWhether,
    SWorkout,
    SAsk,
)
from .runtime import active_currencies


_LEAN_TEXT = "String"
_NUMERIC_TYPES = frozenset({"number", "money", "percent", "time"})
_ASCII_CLEAN_RE = re.compile(r"[^a-zA-Z0-9]+")
_RAW_SAFE_RE = re.compile(r"^[a-z0-9 _]+$")
_MISSING_LEAN_MSG = (
    'I couldn\'t find "{bin}" on your PATH. '
    "Install Lean 4 or run --prove without --prover lean to use the built-in prover."
)


@dataclass(frozen=True)
class LeanObligation:
    name: str
    source_file: str | None
    line: int
    english_text: str
    lean_code: str


@dataclass(frozen=True)
class LeanVerdict:
    name: str
    status: str
    lean_file: str
    diagnostic: str = ""


class _UnsupportedLean(Exception):
    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


class _NameRegistry:
    def __init__(self):
        self._used: set[str] = set()
        self._mapped: dict[tuple[str, str], str] = {}

    def mangle(self, raw: str, *, namespace: str = "id", prefix: str = "es_") -> str:
        key = (namespace, raw)
        if key in self._mapped:
            return self._mapped[key]
        base = _mangle_atom(raw, prefix=prefix)
        candidate = base
        idx = 2
        while candidate in self._used:
            candidate = f"{base}_{idx}"
            idx += 1
        self._used.add(candidate)
        self._mapped[key] = candidate
        return candidate


def _mangle_atom(raw: str, *, prefix: str = "es_") -> str:
    text = str(raw or "").strip()
    cleaned = _ASCII_CLEAN_RE.sub("_", text).strip("_").lower()
    needs_hash = (not cleaned) or (not _RAW_SAFE_RE.match(text)) or cleaned[0].isdigit()
    if needs_hash:
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]
        body = f"{cleaned}_{digest}" if cleaned else digest
    else:
        body = cleaned
    return f"{prefix}{body}"


def _escape_lean_text(value: str) -> str:
    parts = []
    for ch in value:
        code = ord(ch)
        if ch == "\\":
            parts.append("\\\\")
        elif ch == '"':
            parts.append('\\"')
        elif ch == "\n":
            parts.append("\\n")
        elif ch == "\r":
            parts.append("\\r")
        elif ch == "\t":
            parts.append("\\t")
        elif code < 0x20 or code == 0x7F:
            parts.append(f"\\x{code:02x}")
        else:
            parts.append(ch)
    return '"' + "".join(parts) + '"'


def _line_number(line_obj) -> int:
    if line_obj is None:
        return 0
    num = getattr(line_obj, "number", None)
    if isinstance(num, int):
        return num
    if isinstance(line_obj, int):
        return line_obj
    return 0


def _line_file(line_obj) -> str | None:
    if line_obj is None:
        return None
    unit = getattr(line_obj, "unit", None)
    if unit is None:
        return None
    return getattr(unit, "file", None)


def _line_text(line_obj, fallback: str = "") -> str:
    if line_obj is None:
        return fallback
    text = getattr(line_obj, "text", None)
    if isinstance(text, str) and text.strip():
        return text.strip()
    return fallback


def _is_library_line(line_obj) -> bool:
    return bool(line_obj is not None and getattr(line_obj, "library", None))


def _is_whole_int_literal(val) -> bool:
    if isinstance(val, bool):
        return False
    if isinstance(val, int):
        return True
    if isinstance(val, Fraction):
        return val.denominator == 1
    return False


def _format_int_lit(n: int) -> str:
    if n < 0:
        return f"({n} : Int)"
    return str(n)


def _format_rat_lit(val: Fraction) -> str:
    frac = Fraction(val)
    if frac.denominator == 1:
        return f"(EsRat.ofInt {_format_int_lit(frac.numerator)})"
    return f"(EsRat.mkRat {_format_int_lit(frac.numerator)} {frac.denominator} (by decide))"


def _lean_prelude() -> str:
    lines = [
        "structure EsRat where",
        "  num : Int",
        "  den : Nat",
        "  den_pos : den > 0",
        "",
        "@[simp] def EsRat.ofInt (n : Int) : EsRat :=",
        "  ⟨n, 1, by decide⟩",
        "",
        "@[simp] def EsRat.mkRat (n : Int) (d : Nat) (h : d > 0) : EsRat :=",
        "  ⟨n, d, h⟩",
        "",
        "@[simp] def EsRat.add (a b : EsRat) : EsRat :=",
        "  ⟨a.num * Int.ofNat b.den + b.num * Int.ofNat a.den, a.den * b.den, Nat.mul_pos a.den_pos b.den_pos⟩",
        "",
        "@[simp] def EsRat.sub (a b : EsRat) : EsRat :=",
        "  ⟨a.num * Int.ofNat b.den - b.num * Int.ofNat a.den, a.den * b.den, Nat.mul_pos a.den_pos b.den_pos⟩",
        "",
        "@[simp] def EsRat.mul (a b : EsRat) : EsRat :=",
        "  ⟨a.num * b.num, a.den * b.den, Nat.mul_pos a.den_pos b.den_pos⟩",
        "",
        "@[simp] def EsRat.neg (a : EsRat) : EsRat :=",
        "  ⟨-a.num, a.den, a.den_pos⟩",
        "",
        "@[simp] def EsRat.div (a b : EsRat) : EsRat :=",
        "  if h : b.num = 0 then",
        "    EsRat.ofInt 0",
        "  else if b.num > 0 then",
        "    ⟨a.num * Int.ofNat b.den, a.den * b.num.natAbs, Nat.mul_pos a.den_pos (Nat.pos_of_ne_zero (fun hz => h (Int.natAbs_eq_zero.mp hz)))⟩",
        "  else",
        "    ⟨-(a.num * Int.ofNat b.den), a.den * b.num.natAbs, Nat.mul_pos a.den_pos (Nat.pos_of_ne_zero (fun hz => h (Int.natAbs_eq_zero.mp hz)))⟩",
        "",
        "@[simp] def EsRat.abs (a : EsRat) : EsRat :=",
        "  ⟨if a.num < 0 then -a.num else a.num, a.den, a.den_pos⟩",
        "",
        "@[simp] def EsRat.min (a b : EsRat) : EsRat :=",
        "  if a.num * Int.ofNat b.den ≤ b.num * Int.ofNat a.den then a else b",
        "",
        "@[simp] def EsRat.max (a b : EsRat) : EsRat :=",
        "  if a.num * Int.ofNat b.den ≥ b.num * Int.ofNat a.den then a else b",
        "",
        "@[simp] def EsRat.eq (a b : EsRat) : Prop :=",
        "  a.num * Int.ofNat b.den = b.num * Int.ofNat a.den",
        "",
        "@[simp] def EsRat.le (a b : EsRat) : Prop :=",
        "  a.num * Int.ofNat b.den ≤ b.num * Int.ofNat a.den",
        "",
        "@[simp] def EsRat.lt (a b : EsRat) : Prop :=",
        "  a.num * Int.ofNat b.den < b.num * Int.ofNat a.den",
        "",
        "@[simp] def EsRat.beq (a b : EsRat) : Bool :=",
        "  decide (a.num * Int.ofNat b.den = b.num * Int.ofNat a.den)",
        "",
        "@[simp] def EsRat.isWhole (a : EsRat) : Prop :=",
        "  a.num % Int.ofNat a.den = 0",
        "",
        "instance : Add EsRat := ⟨EsRat.add⟩",
        "instance : Sub EsRat := ⟨EsRat.sub⟩",
        "instance : Mul EsRat := ⟨EsRat.mul⟩",
        "instance : Neg EsRat := ⟨EsRat.neg⟩",
        "instance : LE EsRat := ⟨EsRat.le⟩",
        "instance : LT EsRat := ⟨EsRat.lt⟩",
        "instance : BEq EsRat := ⟨EsRat.beq⟩",
        "",
        "instance (a b : EsRat) : Decidable (EsRat.eq a b) :=",
        "  inferInstanceAs (Decidable (a.num * Int.ofNat b.den = b.num * Int.ofNat a.den))",
        "instance (a b : EsRat) : Decidable (EsRat.le a b) :=",
        "  inferInstanceAs (Decidable (a.num * Int.ofNat b.den ≤ b.num * Int.ofNat a.den))",
        "instance (a b : EsRat) : Decidable (EsRat.lt a b) :=",
        "  inferInstanceAs (Decidable (a.num * Int.ofNat b.den < b.num * Int.ofNat a.den))",
        "instance (a b : EsRat) : Decidable (a ≤ b) :=",
        "  inferInstanceAs (Decidable (EsRat.le a b))",
        "instance (a b : EsRat) : Decidable (a < b) :=",
        "  inferInstanceAs (Decidable (EsRat.lt a b))",
        "instance (a : EsRat) : Decidable (EsRat.isWhole a) :=",
        "  inferInstanceAs (Decidable (a.num % Int.ofNat a.den = 0))",
        "",
        "@[simp] def esIntAbs (x : Int) : Int := if x < 0 then -x else x",
        "@[simp] def esIntMin (a b : Int) : Int := if a ≤ b then a else b",
        "@[simp] def esIntMax (a b : Int) : Int := if a ≥ b then a else b",
    ]
    return "\n".join(lines)


_ESRAT_SIMP_NAMES = (
    "EsRat.ofInt",
    "EsRat.mkRat",
    "EsRat.add",
    "EsRat.sub",
    "EsRat.mul",
    "EsRat.neg",
    "EsRat.div",
    "EsRat.abs",
    "EsRat.min",
    "EsRat.max",
    "EsRat.eq",
    "EsRat.le",
    "EsRat.lt",
    "EsRat.beq",
    "EsRat.isWhole",
    "esIntAbs",
    "esIntMin",
    "esIntMax",
)


def _tactic_block(extra_defs: tuple[str, ...] = (), *, has_forall: bool = False) -> str:
    simp_list = ", ".join((*extra_defs, *_ESRAT_SIMP_NAMES))
    lines = ["by"]
    if has_forall:
        lines.append("  intros")
    lines.append(f"  try simp_all [{simp_list}]")
    lines.append("  repeat (first | constructor | split)")
    lines.append("  all_goals first")
    lines.append("    | decide")
    lines.append("    | omega")
    lines.append("    | (apply Int.mul_nonneg <;> omega)")
    lines.append("    | (apply Int.mul_nonneg_of_nonpos_of_nonpos <;> omega)")
    lines.append("    | grind")
    return "\n".join(lines)


def _collect_whole_slots(cond) -> set:
    wholes = set()
    if cond is None:
        return wholes
    if isinstance(cond, SIsWhole):
        if isinstance(cond.target, SVar):
            wholes.add(cond.target.slot)
        return wholes
    if isinstance(cond, SBool) and cond.op == "and":
        for part in cond.parts:
            wholes.update(_collect_whole_slots(part))
    return wholes


def _collect_free_vars(node, out: dict | None = None) -> dict:
    if out is None:
        out = {}
    if node is None:
        return out
    if isinstance(node, (SVar, SOldVar)):
        out.setdefault(node.slot, (node.name, node.type_))
        return out
    if isinstance(node, (SField, SOldField)):
        _collect_free_vars(node.target, out)
        return out
    if isinstance(node, SBin):
        _collect_free_vars(node.left, out)
        _collect_free_vars(node.right, out)
        return out
    if isinstance(node, (SNeg, SAbs, SRound, SMustSucceed)):
        _collect_free_vars(node.inner, out)
        return out
    if isinstance(node, SMinMax):
        _collect_free_vars(node.left, out)
        _collect_free_vars(node.right, out)
        return out
    if isinstance(node, SCmp):
        _collect_free_vars(node.left, out)
        _collect_free_vars(node.right, out)
        return out
    if isinstance(node, SBetween):
        _collect_free_vars(node.val, out)
        _collect_free_vars(node.lo, out)
        _collect_free_vars(node.hi, out)
        return out
    if isinstance(node, SIn):
        _collect_free_vars(node.val, out)
        for opt in node.options:
            _collect_free_vars(opt, out)
        return out
    if isinstance(node, SBool):
        for p in node.parts:
            _collect_free_vars(p, out)
        return out
    if isinstance(node, SNot):
        _collect_free_vars(node.inner, out)
        return out
    if isinstance(node, (SIsNone, SIsWhole, SIsKind, SCollLen)):
        _collect_free_vars(node.target, out)
        return out
    if isinstance(node, SStrLen):
        _collect_free_vars(node.expr, out)
        return out
    if isinstance(node, SStrConcat):
        for p in node.parts:
            _collect_free_vars(p, out)
        return out
    if isinstance(node, SAdj):
        _collect_free_vars(node.target, out)
        return out
    if isinstance(node, SWhether):
        _collect_free_vars(node.cond, out)
        return out
    if isinstance(node, SCond):
        _collect_free_vars(node.cond, out)
        _collect_free_vars(node.then_expr, out)
        _collect_free_vars(node.else_expr, out)
        return out
    if isinstance(node, SOrElse):
        _collect_free_vars(node.left, out)
        _collect_free_vars(node.right, out)
        return out
    if isinstance(node, SInColl):
        _collect_free_vars(node.needle, out)
        _collect_free_vars(node.container, out)
        return out
    if isinstance(node, SListLit):
        for item in node.items:
            _collect_free_vars(item, out)
        return out
    if isinstance(node, SWorkout):
        for arg in node.args:
            _collect_free_vars(arg, out)
        return out
    if isinstance(node, SRecord):
        for _, fval in node.fields:
            _collect_free_vars(fval, out)
        return out
    if isinstance(node, SRecordCopy):
        _collect_free_vars(node.source, out)
        for _, fval in node.updates:
            _collect_free_vars(fval, out)
        return out
    if isinstance(node, STagged):
        for _, fval, _ in node.fields:
            _collect_free_vars(fval, out)
        return out
    if isinstance(node, SQuant):
        _collect_free_vars(node.coll_sym, out)
        for attr in ("lo", "hi", "start", "end"):
            sub = getattr(node, attr, None)
            if sub is not None:
                _collect_free_vars(sub, out)
        inner = {}
        _collect_free_vars(node.body_cond, inner)
        if node.var_slot is not None:
            inner.pop(node.var_slot, None)
        for k, v in inner.items():
            out.setdefault(k, v)
        return out
    return out


def _body_contains_division(node) -> bool:
    if node is None:
        return False
    if isinstance(node, SBin):
        if node.op == "/":
            return True
        return _body_contains_division(node.left) or _body_contains_division(node.right)
    if isinstance(node, (SNeg, SAbs, SRound, SMustSucceed)):
        return _body_contains_division(node.inner)
    if isinstance(node, SMinMax):
        return _body_contains_division(node.left) or _body_contains_division(node.right)
    if isinstance(node, SCond):
        return _body_contains_division(node.then_expr) or _body_contains_division(node.else_expr)
    if isinstance(node, SReturn):
        return _body_contains_division(node.expr)
    if isinstance(node, SAssign):
        return _body_contains_division(node.expr)
    if isinstance(node, SAugAssign):
        return node.op == "/" or _body_contains_division(node.expr)
    if isinstance(node, SIf):
        for _, body in node.branches:
            if any(_body_contains_division(s) for s in body):
                return True
        return any(_body_contains_division(s) for s in node.else_steps)
    if isinstance(node, SSeq):
        return any(_body_contains_division(s) for s in node.steps)
    if isinstance(node, SAtomic):
        return any(_body_contains_division(s) for s in node.body)
    return False


def _body_has_non_whole_const(node) -> bool:
    if node is None:
        return False
    if isinstance(node, SConst):
        return isinstance(node.value, Fraction) and node.value.denominator != 1
    if isinstance(node, SBin):
        return _body_has_non_whole_const(node.left) or _body_has_non_whole_const(node.right)
    if isinstance(node, (SNeg, SAbs, SRound, SMustSucceed)):
        return _body_has_non_whole_const(node.inner)
    if isinstance(node, SMinMax):
        return _body_has_non_whole_const(node.left) or _body_has_non_whole_const(node.right)
    if isinstance(node, SCond):
        return _body_has_non_whole_const(node.then_expr) or _body_has_non_whole_const(node.else_expr)
    if isinstance(node, SReturn):
        return _body_has_non_whole_const(node.expr)
    if isinstance(node, SAssign):
        return _body_has_non_whole_const(node.expr)
    if isinstance(node, SAugAssign):
        return _body_has_non_whole_const(node.expr)
    if isinstance(node, SIf):
        for _, body in node.branches:
            if any(_body_has_non_whole_const(s) for s in body):
                return True
        return any(_body_has_non_whole_const(s) for s in node.else_steps)
    if isinstance(node, SSeq):
        return any(_body_has_non_whole_const(s) for s in node.steps)
    if isinstance(node, SAtomic):
        return any(_body_has_non_whole_const(s) for s in node.body)
    return False


def _steps_end_in_return(steps) -> bool:
    if not steps:
        return False
    last = steps[-1]
    if isinstance(last, SReturn):
        return True
    if isinstance(last, SSeq):
        return _steps_end_in_return(last.steps)
    if isinstance(last, SAtomic):
        return _steps_end_in_return(last.body)
    if isinstance(last, SIf):
        return bool(last.else_steps) and all(_steps_end_in_return(b) for _, b in last.branches) and _steps_end_in_return(last.else_steps)
    return False


def _calls_workout_names(node, out: set | None = None) -> set:
    if out is None:
        out = set()
    if node is None:
        return out
    if isinstance(node, SWorkout):
        w = node.workout
        if w is not None:
            out.add(id(w))
        for arg in node.args:
            _calls_workout_names(arg, out)
        return out
    if isinstance(node, (list, tuple)):
        for item in node:
            _calls_workout_names(item, out)
        return out
    for attr in (
        "left",
        "right",
        "inner",
        "expr",
        "cond",
        "then_expr",
        "else_expr",
        "val",
        "lo",
        "hi",
        "target",
        "needle",
        "container",
        "coll_sym",
        "body_cond",
        "source",
    ):
        sub = getattr(node, attr, None)
        if sub is not None:
            _calls_workout_names(sub, out)
    for attr in ("parts", "options", "items", "steps", "else_steps", "body", "args"):
        sub = getattr(node, attr, None)
        if isinstance(sub, (list, tuple)):
            for item in sub:
                _calls_workout_names(item, out)
    if isinstance(node, SIf):
        for cond, body in node.branches:
            _calls_workout_names(cond, out)
            _calls_workout_names(body, out)
    if isinstance(node, SRecord):
        for _, fv in node.fields:
            _calls_workout_names(fv, out)
    if isinstance(node, SRecordCopy):
        for _, fv in node.updates:
            _calls_workout_names(fv, out)
    if isinstance(node, STagged):
        for _, fv, _ in node.fields:
            _calls_workout_names(fv, out)
    return out


class _LeanEmitter:
    def __init__(self, program, target_names: set[str] | None = None):
        self.program = program
        self.compiler = getattr(program, "compiler", program)
        self.steps = getattr(program, "steps", ())
        self.target_names = set(target_names) if target_names is not None else None
        self.names = _NameRegistry()
        self.choice_types: dict[str, str] = {}
        self.choice_ctors: dict[tuple[str, str], str] = {}
        self.kind_types: dict[str, str] = {}
        self.kind_fields: dict[str, dict[str, tuple[str, str]]] = {}
        self.kind_adjs: dict[str, dict[str, str]] = {}
        self.workout_defs: dict[int, tuple[str, list[tuple[str, str]], str]] = {}
        self.global_env: dict[object, tuple[str, str]] = {}
        self.decls: list[str] = []
        self.obligations: list[LeanObligation] = []
        self.assumption_names: list[str] = []
        self._currencies = set(getattr(self.compiler, "currencies", {}).keys()) | set(active_currencies().keys())

    def is_numeric_type(self, type_name: str | None) -> bool:
        if not type_name:
            return False
        base = self._unwrap_refinement_base(type_name)
        return base in _NUMERIC_TYPES or base in self._currencies

    def is_whole_type(self, type_name: str | None) -> bool:
        if not type_name:
            return False
        refs = getattr(self.compiler, "refinements", {})
        cur = type_name
        seen = set()
        while cur in refs and cur not in seen:
            seen.add(cur)
            ref = refs[cur]
            if getattr(ref, "whole", False):
                return True
            cur = getattr(ref, "parent", None) or getattr(ref, "base_type", "")
        return type_name in ("whole number", "ℕ", "ℕ₀", "ℤ", "Nat", "Int")

    def _unwrap_refinement_base(self, type_name: str) -> str:
        refs = getattr(self.compiler, "refinements", {})
        cur = type_name
        seen = set()
        while cur in refs and cur not in seen:
            seen.add(cur)
            cur = getattr(refs[cur], "base_type", cur)
        return cur

    def _refinement_bounds(self, type_name: str) -> list[tuple[str, Fraction]]:
        refs = getattr(self.compiler, "refinements", {})
        bounds = []
        cur = type_name
        seen = set()
        while cur in refs and cur not in seen:
            seen.add(cur)
            ref = refs[cur]
            b = getattr(ref, "bounds", None)
            if isinstance(b, tuple) and len(b) == 4:
                lo, lo_strict, hi, hi_strict = b
                if lo is not None:
                    bounds.append((">" if lo_strict else ">=", Fraction(lo)))
                if hi is not None:
                    bounds.append(("<" if hi_strict else "<=", Fraction(hi)))
            cur = getattr(ref, "parent", None)
        if type_name == "ℕ":
            bounds.append((">=", Fraction(1)))
        elif type_name == "ℕ₀":
            bounds.append((">=", Fraction(0)))
        return bounds

    def _sort_for_type(self, type_name: str | None, *, whole: bool = False) -> str:
        if not type_name:
            return "rat"
        if type_name.endswith("?"):
            inner = self._sort_for_type(type_name[:-1], whole=whole)
            return f"option:{inner}"
        if type_name.startswith("list of "):
            inner = self._sort_for_type(type_name[len("list of "):], whole=False)
            return f"list:{inner}"
        if type_name == "yes or no":
            return "bool"
        if type_name == "text":
            return "text"
        if type_name in self.choice_types:
            return f"choice:{type_name}"
        if type_name in self.kind_types:
            return f"kind:{type_name}"
        if whole or self.is_whole_type(type_name):
            return "int"
        if self.is_numeric_type(type_name):
            return "rat"
        raise _UnsupportedLean(f"unsupported value kind {type_name}")

    def _lean_type_for_sort(self, sort: str) -> str:
        if sort == "int":
            return "Int"
        if sort == "rat":
            return "EsRat"
        if sort == "bool":
            return "Bool"
        if sort == "text":
            return _LEAN_TEXT
        if sort.startswith("choice:"):
            return self.choice_types[sort[len("choice:"):]]
        if sort.startswith("kind:"):
            return self.kind_types[sort[len("kind:"):]]
        if sort.startswith("list:"):
            inner = self._lean_type_for_sort(sort[len("list:"):])
            return f"(List {inner})"
        if sort.startswith("option:"):
            inner = self._lean_type_for_sort(sort[len("option:"):])
            return f"(Option {inner})"
        raise _UnsupportedLean(f"unsupported Lean sort {sort}")

    def _coerce(self, code: str, src_sort: str, dst_sort: str) -> str:
        if src_sort == dst_sort:
            return code
        if src_sort == "int" and dst_sort == "rat":
            return f"(EsRat.ofInt {code})"
        if dst_sort.startswith("option:") and dst_sort[len("option:"):] == src_sort:
            return f"(some {code})"
        if dst_sort.startswith("option:rat") and src_sort == "int":
            return f"(some (EsRat.ofInt {code}))"
        raise _UnsupportedLean(f"cannot convert {src_sort} to {dst_sort}")

    def _matches_target(self, ob_name: str, aliases: tuple[str, ...] = ()) -> bool:
        if self.target_names is None:
            return True
        if ob_name in self.target_names:
            return True
        return any(alias in self.target_names for alias in aliases if alias)

    def _emit_choice_sets(self):
        csets = getattr(self.compiler, "choice_sets", {})
        for key, cset in csets.items():
            if _is_library_line(getattr(cset, "line", None)):
                continue
            lname = self.names.mangle(cset.word or key, namespace="type")
            self.choice_types[key] = lname
        for key, cset in csets.items():
            if key not in self.choice_types:
                continue
            lname = self.choice_types[key]
            payloads = getattr(cset, "payloads", {}) or {}
            ctor_lines = []
            can_derive_eq = True
            ok = True
            for choice in cset.choices:
                cname = self.names.mangle(choice, namespace=f"choice:{key}")
                self.choice_ctors[(key, choice)] = f"{lname}.{cname}"
                pfields = payloads.get(choice, {})
                if pfields:
                    arg_parts = []
                    for fname, ftype in pfields.items():
                        try:
                            fsort = self._sort_for_type(ftype)
                            fltype = self._lean_type_for_sort(fsort)
                        except _UnsupportedLean:
                            ok = False
                            break
                        if fsort == "rat" or fsort.startswith("kind:"):
                            can_derive_eq = False
                        mfn = self.names.mangle(fname, namespace=f"cfield:{key}:{choice}")
                        arg_parts.append(f"({mfn} : {fltype})")
                    if not ok:
                        break
                    ctor_lines.append(f"  | {cname} " + " ".join(arg_parts))
                else:
                    ctor_lines.append(f"  | {cname}")
            if not ok:
                del self.choice_types[key]
                continue
            block = [f"inductive {lname} where", *ctor_lines]
            if can_derive_eq:
                block.append("  deriving DecidableEq")
            self.decls.append("\n".join(block))

    def _all_kind_fields(self, kind_key: str) -> dict[str, str]:
        kinds = getattr(self.compiler, "kinds", {})
        chain = []
        cur = kind_key
        seen = set()
        while cur and cur in kinds and cur != "\0thing" and cur not in seen:
            seen.add(cur)
            chain.append(kinds[cur])
            cur = getattr(kinds[cur], "parent", None)
        merged = {}
        for kobj in reversed(chain):
            for fname, ftype in getattr(kobj, "fields", {}).items():
                merged[fname] = ftype
        return merged

    def _all_stored_adjs(self, kind_key: str) -> list[str]:
        kinds = getattr(self.compiler, "kinds", {})
        chain = []
        cur = kind_key
        seen = set()
        while cur and cur in kinds and cur != "\0thing" and cur not in seen:
            seen.add(cur)
            chain.append(kinds[cur])
            cur = getattr(kinds[cur], "parent", None)
        adjs = []
        seen_adj = set()
        for kobj in reversed(chain):
            adj_view = getattr(kobj, "adjectives", None)
            items = adj_view.every() if hasattr(adj_view, "every") else (adj_view.items() if isinstance(adj_view, dict) else ())
            for aname, aobj in items:
                if getattr(aobj, "stored", False) and aname not in seen_adj:
                    seen_adj.add(aname)
                    adjs.append(aname)
        return adjs

    def _emit_kinds(self):
        kinds = getattr(self.compiler, "kinds", {})
        for key, kobj in kinds.items():
            if key == "\0thing" or _is_library_line(getattr(kobj, "line", None)):
                continue
            lname = self.names.mangle(kobj.word or key, namespace="type")
            self.kind_types[key] = lname
        for key, kobj in kinds.items():
            if key not in self.kind_types:
                continue
            lname = self.kind_types[key]
            fields_map = self._all_kind_fields(key)
            adjs_list = self._all_stored_adjs(key)
            field_entries = {}
            adj_entries = {}
            lines = [f"structure {lname} where"]
            ok = True
            for fname, ftype in fields_map.items():
                try:
                    fsort = self._sort_for_type(ftype)
                    fltype = self._lean_type_for_sort(fsort)
                except _UnsupportedLean:
                    ok = False
                    break
                mfn = self.names.mangle(fname, namespace=f"kfield:{key}")
                field_entries[fname] = (mfn, fsort)
                lines.append(f"  {mfn} : {fltype}")
            if not ok:
                del self.kind_types[key]
                continue
            for aname in adjs_list:
                man = self.names.mangle(f"adj_{aname}", namespace=f"kfield:{key}")
                adj_entries[aname] = man
                lines.append(f"  {man} : Bool")
            if len(lines) == 1:
                lines.append("  es_unit : Unit := ()")
            self.kind_fields[key] = field_entries
            self.kind_adjs[key] = adj_entries
            self.decls.append("\n".join(lines))

    def _emit_assumptions(self):
        raw_assumptions = getattr(self.compiler, "assumptions", None)
        if not raw_assumptions:
            return
        if isinstance(raw_assumptions, dict):
            entries = list(raw_assumptions.items())
        elif isinstance(raw_assumptions, (list, tuple)):
            entries = [(getattr(a, "name", f"assumption_{i}"), a) for i, a in enumerate(raw_assumptions, 1)]
        else:
            return
        for key, item in entries:
            if isinstance(item, dict):
                aname = item.get("name") or str(key)
                sym = item.get("sym") or item.get("cond_sym") or item.get("cond")
            else:
                aname = getattr(item, "name", None) or str(key)
                sym = getattr(item, "sym", None) or getattr(item, "cond_sym", None) or getattr(item, "cond", None)
            ax_name = self.names.mangle(f"assumption_{aname}", namespace="axiom")
            if sym is None:
                prop_name = self.names.mangle(f"assumption_prop_{aname}", namespace="axiom")
                self.decls.append(f"opaque {prop_name} : Prop\naxiom {ax_name} : {prop_name}")
                self.assumption_names.append(ax_name)
                continue
            try:
                env = dict(self.global_env)
                free = _collect_free_vars(sym)
                wholes = _collect_whole_slots(sym)
                binders = []
                for slot, (vname, vtype) in free.items():
                    if slot in env:
                        continue
                    vsort = self._sort_for_type(vtype, whole=(slot in wholes))
                    vltype = self._lean_type_for_sort(vsort)
                    mv = self.names.mangle(vname or str(slot), namespace=f"axvar:{ax_name}")
                    env[slot] = (mv, vsort)
                    binders.append(f"({mv} : {vltype})")
                prop = self._lower_prop(sym, env, env)
                if binders:
                    self.decls.append(f"axiom {ax_name} " + " ".join(binders) + f" : {prop}")
                else:
                    self.decls.append(f"axiom {ax_name} : {prop}")
                self.assumption_names.append(ax_name)
            except _UnsupportedLean:
                prop_name = self.names.mangle(f"assumption_prop_{aname}", namespace="axiom")
                self.decls.append(f"opaque {prop_name} : Prop\naxiom {ax_name} : {prop_name}")
                self.assumption_names.append(ax_name)

    def _lower_expr(self, node, env: dict, old_env: dict, answer_info: tuple[str, str] | None = None) -> tuple[str, str]:
        if node is None:
            raise _UnsupportedLean("missing value")
        if isinstance(node, SUnknown):
            raise _UnsupportedLean(node.reason or "unknown value")
        if isinstance(node, SConst):
            val = node.value
            if val is None:
                if node.type_ and node.type_.endswith("?"):
                    return "none", self._sort_for_type(node.type_)
                raise _UnsupportedLean("nothing without optional type")
            if isinstance(val, bool) or node.type_ == "yes or no":
                return ("true" if val else "false"), "bool"
            if node.type_ in self.choice_types and isinstance(val, str):
                ctor = self.choice_ctors.get((node.type_, val.lower())) or self.choice_ctors.get((node.type_, val))
                if ctor is None:
                    raise _UnsupportedLean(f"unknown choice {val}")
                return ctor, f"choice:{node.type_}"
            if isinstance(val, str):
                return _escape_lean_text(val), "text"
            if _is_whole_int_literal(val):
                return _format_int_lit(int(val)), "int"
            if isinstance(val, Fraction):
                return _format_rat_lit(val), "rat"
            raise _UnsupportedLean(f"unsupported constant {type(val).__name__}")
        if isinstance(node, SVar):
            if node.slot in env:
                return env[node.slot]
            if node.name in env:
                return env[node.name]
            raise _UnsupportedLean(f"unbound value {node.name}")
        if isinstance(node, SOldVar):
            if node.slot in old_env:
                return old_env[node.slot]
            if node.name in old_env:
                return old_env[node.name]
            raise _UnsupportedLean(f"unbound previous value {node.name}")
        if isinstance(node, SAnswer):
            if answer_info is None:
                raise _UnsupportedLean("answer out of place")
            return answer_info
        if isinstance(node, SField):
            tcode, tsort = self._lower_expr(node.target, env, old_env, answer_info)
            if not tsort.startswith("kind:"):
                raise _UnsupportedLean("property on non-structure")
            kkey = tsort[len("kind:"):]
            finfo = self.kind_fields.get(kkey, {}).get(node.prop)
            if finfo is None:
                raise _UnsupportedLean(f"unknown property {node.prop}")
            return f"({tcode}).{finfo[0]}", finfo[1]
        if isinstance(node, SOldField):
            tcode, tsort = self._lower_expr(node.target, old_env, old_env, answer_info)
            if not tsort.startswith("kind:"):
                raise _UnsupportedLean("previous property on non-structure")
            kkey = tsort[len("kind:"):]
            finfo = self.kind_fields.get(kkey, {}).get(node.prop)
            if finfo is None:
                raise _UnsupportedLean(f"unknown previous property {node.prop}")
            return f"({tcode}).{finfo[0]}", finfo[1]
        if isinstance(node, SBin):
            lcode, lsort = self._lower_expr(node.left, env, old_env, answer_info)
            rcode, rsort = self._lower_expr(node.right, env, old_env, answer_info)
            if node.op == "/":
                lc = self._coerce(lcode, lsort, "rat")
                rc = self._coerce(rcode, rsort, "rat")
                return f"(EsRat.div {lc} {rc})", "rat"
            if node.op == "%":
                if lsort == "int" and rsort == "int":
                    return f"({lcode} % {rcode})", "int"
                raise _UnsupportedLean("remainder on non-whole values")
            if node.op in ("+", "-", "*"):
                if lsort == "int" and rsort == "int":
                    return f"({lcode} {node.op} {rcode})", "int"
                lc = self._coerce(lcode, lsort, "rat")
                rc = self._coerce(rcode, rsort, "rat")
                fn = {"+": "EsRat.add", "-": "EsRat.sub", "*": "EsRat.mul"}[node.op]
                return f"({fn} {lc} {rc})", "rat"
            raise _UnsupportedLean(f"unsupported arithmetic {node.op}")
        if isinstance(node, SNeg):
            icode, isort = self._lower_expr(node.inner, env, old_env, answer_info)
            if isort == "int":
                return f"(-{icode})", "int"
            return f"(EsRat.neg {self._coerce(icode, isort, 'rat')})", "rat"
        if isinstance(node, SAbs):
            icode, isort = self._lower_expr(node.inner, env, old_env, answer_info)
            if isort == "int":
                return f"(esIntAbs {icode})", "int"
            return f"(EsRat.abs {self._coerce(icode, isort, 'rat')})", "rat"
        if isinstance(node, SMinMax):
            lcode, lsort = self._lower_expr(node.left, env, old_env, answer_info)
            rcode, rsort = self._lower_expr(node.right, env, old_env, answer_info)
            if lsort == "int" and rsort == "int":
                fn = "esIntMin" if node.op == "min" else "esIntMax"
                return f"({fn} {lcode} {rcode})", "int"
            lc = self._coerce(lcode, lsort, "rat")
            rc = self._coerce(rcode, rsort, "rat")
            fn = "EsRat.min" if node.op == "min" else "EsRat.max"
            return f"({fn} {lc} {rc})", "rat"
        if isinstance(node, SWhether):
            prop = self._lower_prop(node.cond, env, old_env, answer_info)
            return f"(decide ({prop}))", "bool"
        if isinstance(node, SCond):
            prop = self._lower_prop(node.cond, env, old_env, answer_info)
            tcode, tsort = self._lower_expr(node.then_expr, env, old_env, answer_info)
            ecode, esort = self._lower_expr(node.else_expr, env, old_env, answer_info)
            if tsort == esort:
                return f"(if {prop} then {tcode} else {ecode})", tsort
            if {tsort, esort} == {"int", "rat"}:
                tc = self._coerce(tcode, tsort, "rat")
                ec = self._coerce(ecode, esort, "rat")
                return f"(if {prop} then {tc} else {ec})", "rat"
            raise _UnsupportedLean("mismatched conditional branches")
        if isinstance(node, SOrElse):
            lcode, lsort = self._lower_expr(node.left, env, old_env, answer_info)
            rcode, rsort = self._lower_expr(node.right, env, old_env, answer_info)
            if lsort.startswith("option:"):
                inner_sort = lsort[len("option:"):]
                rc = self._coerce(rcode, rsort, inner_sort)
                return f"(match {lcode} with | some es_v => es_v | none => {rc})", inner_sort
            raise _UnsupportedLean("fallback on non-optional value")
        if isinstance(node, SWorkout):
            w = node.workout
            if w is None or id(w) not in self.workout_defs:
                raise _UnsupportedLean("unlowered worked-out value")
            wname, wparams, wret = self.workout_defs[id(w)]
            if len(node.args) != len(wparams):
                raise _UnsupportedLean("mismatched argument count")
            rendered_args = []
            for arg, (_, psort) in zip(node.args, wparams):
                acode, asort = self._lower_expr(arg, env, old_env, answer_info)
                rendered_args.append(self._coerce(acode, asort, psort))
            if rendered_args:
                return f"({wname} " + " ".join(rendered_args) + ")", wret
            return wname, wret
        if isinstance(node, SRecord):
            if node.kind not in self.kind_types:
                raise _UnsupportedLean(f"unlowered record {node.kind}")
            ltype = self.kind_types[node.kind]
            fmap = self.kind_fields[node.kind]
            parts = []
            for fname, fval in node.fields:
                if fname not in fmap:
                    raise _UnsupportedLean(f"unknown record field {fname}")
                mfn, fsort = fmap[fname]
                vcode, vsort = self._lower_expr(fval, env, old_env, answer_info)
                parts.append(f"{mfn} := {self._coerce(vcode, vsort, fsort)}")
            return "({ " + ", ".join(parts) + f" }} : {ltype})", f"kind:{node.kind}"
        if isinstance(node, SRecordCopy):
            if node.kind not in self.kind_types:
                raise _UnsupportedLean(f"unlowered record copy {node.kind}")
            scode, ssort = self._lower_expr(node.source, env, old_env, answer_info)
            fmap = self.kind_fields[node.kind]
            parts = []
            for fname, fval in node.updates:
                if fname not in fmap:
                    raise _UnsupportedLean(f"unknown record field {fname}")
                mfn, fsort = fmap[fname]
                vcode, vsort = self._lower_expr(fval, env, old_env, answer_info)
                parts.append(f"{mfn} := {self._coerce(vcode, vsort, fsort)}")
            return f"({{ {scode} with " + ", ".join(parts) + " })", ssort
        if isinstance(node, STagged):
            ctor = self.choice_ctors.get((node.choice_set, node.variant.lower())) or self.choice_ctors.get((node.choice_set, node.variant))
            if ctor is None:
                raise _UnsupportedLean(f"unknown choice variant {node.variant}")
            args = []
            for _, fval, ftype in node.fields:
                vcode, vsort = self._lower_expr(fval, env, old_env, answer_info)
                target_sort = self._sort_for_type(ftype) if ftype else vsort
                args.append(self._coerce(vcode, vsort, target_sort))
            if args:
                return f"({ctor} " + " ".join(args) + ")", f"choice:{node.choice_set}"
            return ctor, f"choice:{node.choice_set}"
        if isinstance(node, SListLit):
            target_sort = self._sort_for_type(node.type_) if node.type_ else None
            elem_sort = target_sort[len("list:"):] if target_sort and target_sort.startswith("list:") else None
            rendered = []
            for item in node.items:
                icode, isort = self._lower_expr(item, env, old_env, answer_info)
                if elem_sort is None:
                    elem_sort = isort
                elif elem_sort != isort and {elem_sort, isort} == {"int", "rat"}:
                    elem_sort = "rat"
                rendered.append((icode, isort))
            if elem_sort is None:
                raise _UnsupportedLean("untyped empty list")
            coerced = [self._coerce(ic, is_, elem_sort) for ic, is_ in rendered]
            return "[" + ", ".join(coerced) + "]", f"list:{elem_sort}"
        if isinstance(node, SCollLen):
            tcode, _ = self._lower_expr(node.target, env, old_env, answer_info)
            return f"(Int.ofNat ({tcode}).length)", "int"
        if isinstance(node, SStrLen):
            ecode, _ = self._lower_expr(node.expr, env, old_env, answer_info)
            return f"(Int.ofNat ({ecode}).length)", "int"
        if isinstance(node, SStrConcat):
            parts = [self._lower_expr(p, env, old_env, answer_info)[0] for p in node.parts]
            if not parts:
                return '""', "text"
            return "(" + " ++ ".join(parts) + ")", "text"
        if isinstance(node, SMustSucceed):
            return self._lower_expr(node.inner, env, old_env, answer_info)
        if isinstance(node, SRound):
            icode, isort = self._lower_expr(node.inner, env, old_env, answer_info)
            if isort == "int":
                return icode, "int"
            raise _UnsupportedLean("rounding non-whole value")
        raise _UnsupportedLean(f"unsupported value {type(node).__name__}")

    def _lower_prop(self, cond, env: dict, old_env: dict, answer_info: tuple[str, str] | None = None) -> str:
        if cond is None:
            return "True"
        if isinstance(cond, SUnknown):
            raise _UnsupportedLean(cond.reason or "unknown condition")
        if isinstance(cond, SConst):
            return "True" if bool(cond.value) else "False"
        if isinstance(cond, SVar):
            vcode, vsort = self._lower_expr(cond, env, old_env, answer_info)
            if vsort == "bool":
                return f"({vcode} = true)"
            raise _UnsupportedLean("non-truth value used as condition")
        if isinstance(cond, SNot):
            return f"(¬ {self._lower_prop(cond.inner, env, old_env, answer_info)})"
        if isinstance(cond, SBool):
            if cond.op == "and":
                if not cond.parts:
                    return "True"
                parts = [self._lower_prop(p, env, old_env, answer_info) for p in cond.parts]
                parts = [p for p in parts if p != "True"]
                if not parts:
                    return "True"
                return "(" + " ∧ ".join(parts) + ")"
            if cond.op == "or":
                if not cond.parts:
                    return "False"
                parts = [self._lower_prop(p, env, old_env, answer_info) for p in cond.parts]
                return "(" + " ∨ ".join(parts) + ")"
            if cond.op == "implies" and len(cond.parts) == 2:
                lhs = self._lower_prop(cond.parts[0], env, old_env, answer_info)
                rhs = self._lower_prop(cond.parts[1], env, old_env, answer_info)
                return f"({lhs} → {rhs})"
            if cond.op == "iff" and len(cond.parts) == 2:
                lhs = self._lower_prop(cond.parts[0], env, old_env, answer_info)
                rhs = self._lower_prop(cond.parts[1], env, old_env, answer_info)
                return f"({lhs} ↔ {rhs})"
            raise _UnsupportedLean(f"unsupported logical connective {cond.op}")
        if isinstance(cond, SCmp):
            if cond.op == "perm":
                lcode, _ = self._lower_expr(cond.left, env, old_env, answer_info)
                rcode, _ = self._lower_expr(cond.right, env, old_env, answer_info)
                return f"(List.Perm {lcode} {rcode})"
            lcode, lsort = self._lower_expr(cond.left, env, old_env, answer_info)
            rcode, rsort = self._lower_expr(cond.right, env, old_env, answer_info)
            if lsort == "int" and rsort == "int":
                sym_map = {"==": "=", "!=": "≠", "<": "<", "<=": "≤", ">": ">", ">=": "≥"}
                if cond.op not in sym_map:
                    raise _UnsupportedLean(f"unsupported comparison {cond.op}")
                return f"({lcode} {sym_map[cond.op]} {rcode})"
            if lsort in ("int", "rat") and rsort in ("int", "rat"):
                lc = self._coerce(lcode, lsort, "rat")
                rc = self._coerce(rcode, rsort, "rat")
                if cond.op == "==":
                    return f"(EsRat.eq {lc} {rc})"
                if cond.op == "!=":
                    return f"(¬ EsRat.eq {lc} {rc})"
                if cond.op == "<":
                    return f"(EsRat.lt {lc} {rc})"
                if cond.op == "<=":
                    return f"(EsRat.le {lc} {rc})"
                if cond.op == ">":
                    return f"(EsRat.lt {rc} {lc})"
                if cond.op == ">=":
                    return f"(EsRat.le {rc} {lc})"
                raise _UnsupportedLean(f"unsupported comparison {cond.op}")
            if lsort != rsort:
                if lsort.startswith("option:") and lsort[len("option:"):] == rsort:
                    rcode = self._coerce(rcode, rsort, lsort)
                elif rsort.startswith("option:") and rsort[len("option:"):] == lsort:
                    lcode = self._coerce(lcode, lsort, rsort)
                else:
                    raise _UnsupportedLean(f"incompatible comparison kinds {lsort} and {rsort}")
            if cond.op == "==":
                return f"({lcode} = {rcode})"
            if cond.op == "!=":
                return f"({lcode} ≠ {rcode})"
            raise _UnsupportedLean(f"unsupported comparison {cond.op}")
        if isinstance(cond, SBetween):
            low_cmp = self._lower_prop(SCmp(">=", cond.val, cond.lo), env, old_env, answer_info)
            hi_cmp = self._lower_prop(SCmp("<=", cond.val, cond.hi), env, old_env, answer_info)
            return f"({low_cmp} ∧ {hi_cmp})"
        if isinstance(cond, SIn):
            if not cond.options:
                return "False"
            parts = [self._lower_prop(SCmp("==", cond.val, opt), env, old_env, answer_info) for opt in cond.options]
            return "(" + " ∨ ".join(parts) + ")"
        if isinstance(cond, SIsWhole):
            tcode, tsort = self._lower_expr(cond.target, env, old_env, answer_info)
            if tsort == "int":
                return "True"
            if tsort == "rat":
                return f"(EsRat.isWhole {tcode})"
            raise _UnsupportedLean("whole check on non-number")
        if isinstance(cond, SIsNone):
            tcode, tsort = self._lower_expr(cond.target, env, old_env, answer_info)
            if tsort.startswith("option:"):
                return f"({tcode} = none)"
            raise _UnsupportedLean("missing check on non-optional value")
        if isinstance(cond, SAdj):
            tcode, tsort = self._lower_expr(cond.target, env, old_env, answer_info)
            if not tsort.startswith("kind:"):
                raise _UnsupportedLean("adjective on non-structure")
            kkey = tsort[len("kind:"):]
            kobj = getattr(self.compiler, "kinds", {}).get(kkey)
            adj_obj = kobj.adjectives.get(cond.adj) if kobj is not None else None
            if adj_obj is not None and not getattr(adj_obj, "stored", False):
                asym = getattr(adj_obj, "sym", None)
                if asym is None:
                    raise _UnsupportedLean(f"unlowered adjective {cond.adj}")
                owner_slot = getattr(adj_obj, "owner_kind", None) or kkey
                sub_env = dict(env)
                sub_env[owner_slot] = (tcode, tsort)
                return self._lower_prop(asym, sub_env, old_env, answer_info)
            man = self.kind_adjs.get(kkey, {}).get(cond.adj)
            if man is None:
                raise _UnsupportedLean(f"unknown adjective {cond.adj}")
            return f"(({tcode}).{man} = true)"
        if isinstance(cond, SInColl):
            ncode, _ = self._lower_expr(cond.needle, env, old_env, answer_info)
            ccode, _ = self._lower_expr(cond.container, env, old_env, answer_info)
            return f"({ncode} ∈ {ccode})"
        if isinstance(cond, SQuant):
            return self._lower_quant(cond, env, old_env, answer_info)
        if isinstance(cond, SIsKind):
            _, tsort = self._lower_expr(cond.target, env, old_env, answer_info)
            if tsort == f"kind:{cond.kind}":
                return "True"
            raise _UnsupportedLean("dynamic subkind check")
        raise _UnsupportedLean(f"unsupported condition {type(cond).__name__}")

    def _lower_quant(self, cond: SQuant, env: dict, old_env: dict, answer_info: tuple[str, str] | None) -> str:
        quant = cond.quant
        domain = cond.domain
        bvar = self.names.mangle(str(cond.var_slot or "x"), namespace=f"qvar:{id(cond)}")
        lo_node = getattr(cond, "lo", None) if getattr(cond, "lo", None) is not None else getattr(cond, "start", None)
        hi_node = getattr(cond, "hi", None) if getattr(cond, "hi", None) is not None else getattr(cond, "end", None)
        if domain in ("range", "range_inc", "range_excl", "discrete_range") or (lo_node is not None and hi_node is not None):
            if lo_node is None or hi_node is None:
                raise _UnsupportedLean("incomplete numeric range")
            lcode, lsort = self._lower_expr(lo_node, env, old_env, answer_info)
            hcode, hsort = self._lower_expr(hi_node, env, old_env, answer_info)
            if lsort != "int" or hsort != "int":
                raise _UnsupportedLean("non-whole range bounds")
            inclusive = getattr(cond, "inclusive", domain != "range_excl")
            hi_op = "≤" if inclusive else "<"
            guard = f"({lcode} ≤ {bvar} ∧ {bvar} {hi_op} {hcode})"
            sub_env = dict(env)
            if cond.var_slot is not None:
                sub_env[cond.var_slot] = (bvar, "int")
            body = self._lower_prop(cond.body_cond, sub_env, old_env, answer_info)
            return self._wrap_quant(quant, f"({bvar} : Int)", guard, body)
        if domain in ("int", "nat", "nat0", "rat"):
            vsort = "rat" if domain == "rat" else "int"
            vltype = self._lean_type_for_sort(vsort)
            guard = None
            if domain == "nat":
                guard = f"({bvar} ≥ 1)"
            elif domain == "nat0":
                guard = f"({bvar} ≥ 0)"
            sub_env = dict(env)
            if cond.var_slot is not None:
                sub_env[cond.var_slot] = (bvar, vsort)
            body = self._lower_prop(cond.body_cond, sub_env, old_env, answer_info)
            return self._wrap_quant(quant, f"({bvar} : {vltype})", guard, body)
        if domain == "coll":
            ccode, csort = self._lower_expr(cond.coll_sym, env, old_env, answer_info)
            if not csort.startswith("list:"):
                raise _UnsupportedLean("collection is not a list")
            esort = csort[len("list:"):]
            eltype = self._lean_type_for_sort(esort)
            guard = f"({bvar} ∈ {ccode})"
            sub_env = dict(env)
            if cond.var_slot is not None:
                sub_env[cond.var_slot] = (bvar, esort)
            body = self._lower_prop(cond.body_cond, sub_env, old_env, answer_info)
            return self._wrap_quant(quant, f"({bvar} : {eltype})", guard, body)
        if domain == "kind" and cond.kind_name in self.kind_types:
            kltype = self.kind_types[cond.kind_name]
            ksort = f"kind:{cond.kind_name}"
            sub_env = dict(env)
            slot_key = cond.var_slot or cond.kind_name
            sub_env[slot_key] = (bvar, ksort)
            guards = []
            for adj_name in cond.adjs:
                guards.append(self._lower_prop(SAdj(SVar(slot_key, str(slot_key), cond.kind_name), adj_name, cond.kind_name), sub_env, old_env, answer_info))
            guard = "(" + " ∧ ".join(guards) + ")" if guards else None
            body = self._lower_prop(cond.body_cond, sub_env, old_env, answer_info)
            return self._wrap_quant(quant, f"({bvar} : {kltype})", guard, body)
        raise _UnsupportedLean(f"unsupported domain {domain}")

    @staticmethod
    def _wrap_quant(quant: str, binder: str, guard: str | None, body: str) -> str:
        if quant in ("every", "forall", "all"):
            if guard:
                return f"(∀ {binder}, {guard} → {body})"
            return f"(∀ {binder}, {body})"
        if quant == "no":
            if guard:
                return f"(∀ {binder}, {guard} → ¬ {body})"
            return f"(∀ {binder}, ¬ {body})"
        if quant in ("some", "exists"):
            if guard:
                return f"(∃ {binder}, {guard} ∧ {body})"
            return f"(∃ {binder}, {body})"
        raise _UnsupportedLean(f"unsupported scope {quant}")

    def _lower_steps_to_expr(self, steps: tuple, env: dict, old_env: dict, ret_sort: str, path_conds: list[str], inline_promises: list[tuple[SPromise, list[str], dict]]) -> str:
        if not steps:
            raise _UnsupportedLean("missing final answer")
        head, tail = steps[0], steps[1:]
        if head is None or isinstance(head, (SNoop, SRefinementCheck)):
            return self._lower_steps_to_expr(tail, env, old_env, ret_sort, path_conds, inline_promises)
        if isinstance(head, SSeq):
            return self._lower_steps_to_expr(tuple(head.steps) + tail, env, old_env, ret_sort, path_conds, inline_promises)
        if isinstance(head, SAtomic):
            return self._lower_steps_to_expr(tuple(head.body) + tail, env, old_env, ret_sort, path_conds, inline_promises)
        if isinstance(head, SPromise):
            inline_promises.append((head, list(path_conds), dict(env)))
            return self._lower_steps_to_expr(tail, env, old_env, ret_sort, path_conds, inline_promises)
        if isinstance(head, SReturn):
            if head.expr is None:
                raise _UnsupportedLean("empty return")
            ecode, esort = self._lower_expr(head.expr, env, old_env)
            return self._coerce(ecode, esort, ret_sort)
        if isinstance(head, SAssign):
            if head.target_kind != "var":
                raise _UnsupportedLean("non-local mutation in pure value")
            ecode, esort = self._lower_expr(head.expr, env, old_env)
            lvar = self.names.mangle(head.name or str(head.target), namespace=f"let:{id(head)}")
            next_env = dict(env)
            next_env[head.target] = (lvar, esort)
            rest = self._lower_steps_to_expr(tail, next_env, old_env, ret_sort, path_conds, inline_promises)
            return f"(let {lvar} := {ecode}; {rest})"
        if isinstance(head, SAugAssign):
            if head.target_kind != "var" or head.target not in env:
                raise _UnsupportedLean("non-local update in pure value")
            prev_code, prev_sort = env[head.target]
            ecode, esort = self._lower_expr(head.expr, env, old_env)
            if head.op == "/":
                val_code = f"(EsRat.div {self._coerce(prev_code, prev_sort, 'rat')} {self._coerce(ecode, esort, 'rat')})"
                val_sort = "rat"
            elif head.op in ("+", "-", "*"):
                if prev_sort == "int" and esort == "int":
                    val_code = f"({prev_code} {head.op} {ecode})"
                    val_sort = "int"
                else:
                    fn = {"+": "EsRat.add", "-": "EsRat.sub", "*": "EsRat.mul"}[head.op]
                    val_code = f"({fn} {self._coerce(prev_code, prev_sort, 'rat')} {self._coerce(ecode, esort, 'rat')})"
                    val_sort = "rat"
            else:
                raise _UnsupportedLean(f"unsupported update {head.op}")
            lvar = self.names.mangle(str(head.target), namespace=f"aug:{id(head)}")
            next_env = dict(env)
            next_env[head.target] = (lvar, val_sort)
            rest = self._lower_steps_to_expr(tail, next_env, old_env, ret_sort, path_conds, inline_promises)
            return f"(let {lvar} := {val_code}; {rest})"
        if isinstance(head, SIf):
            negated: list[str] = []
            parts: list[tuple[str, str]] = []
            for cond, body in head.branches:
                cprop = self._lower_prop(cond, env, old_env)
                bsteps = tuple(body) if _steps_end_in_return(body) else tuple(body) + tail
                bcode = self._lower_steps_to_expr(bsteps, env, old_env, ret_sort, path_conds + negated + [cprop], inline_promises)
                parts.append((cprop, bcode))
                negated.append(f"(¬ {cprop})")
            if head.else_steps:
                esteps = tuple(head.else_steps) if _steps_end_in_return(head.else_steps) else tuple(head.else_steps) + tail
            else:
                esteps = tail
            else_code = self._lower_steps_to_expr(esteps, env, old_env, ret_sort, path_conds + negated, inline_promises)
            out = else_code
            for cprop, bcode in reversed(parts):
                out = f"(if {cprop} then {bcode} else {out})"
            return out
        if isinstance(head, (SLoop, SAsk, SJudge, SFail, SCall, SOpaque, SMutate, SSetAdj)):
            raise _UnsupportedLean(f"imperative or external step {type(head).__name__}")
        raise _UnsupportedLean(f"unsupported step {type(head).__name__}")

    def _build_param_hyps(self, params, pre_clauses, pre_sym) -> tuple[list[tuple[str, str, str]], dict, list[str]]:
        wholes = set()
        clauses = list(pre_clauses) if pre_clauses else ([(pre_sym, None)] if pre_sym is not None else [])
        for c_sym, _ in clauses:
            wholes.update(_collect_whole_slots(c_sym))
        param_specs = []
        env = dict(self.global_env)
        hyps = []
        for param in params:
            is_w = (param.name in wholes) or self.is_whole_type(param.type)
            psort = self._sort_for_type(param.type, whole=is_w)
            pltype = self._lean_type_for_sort(psort)
            mname = self.names.mangle(param.name, namespace=f"param:{id(param)}")
            param_specs.append((mname, psort, pltype))
            env[param.name] = (mname, psort)
            for op, bound in self._refinement_bounds(param.type):
                bnode = SConst(bound, "number")
                vnode = SVar(param.name, param.name, param.type)
                hyps.append(self._lower_prop(SCmp(op, vnode, bnode), env, env))
        for c_sym, _ in clauses:
            if c_sym is None:
                continue
            prop = self._lower_prop(c_sym, env, env)
            if prop != "True":
                hyps.append(prop)
        return param_specs, env, hyps

    def _emit_workouts(self):
        view = getattr(self.compiler, "workouts", None)
        if view is None:
            return
        workouts = [w for _, w in view.every() if w.unit is not None and not _is_library_line(w.line)]
        by_id = {id(w): w for w in workouts}
        ordered = []
        visiting = set()
        visited = set()
        cyclic = set()

        def visit(w):
            wid = id(w)
            if wid in visited:
                return
            if wid in visiting:
                cyclic.add(wid)
                return
            visiting.add(wid)
            for dep_id in _calls_workout_names(w.sym_body):
                if dep_id in by_id:
                    if dep_id == wid or dep_id in visiting:
                        cyclic.add(wid)
                        cyclic.add(dep_id)
                    else:
                        visit(by_id[dep_id])
            visiting.remove(wid)
            visited.add(wid)
            ordered.append(w)

        for w in workouts:
            visit(w)

        for w in ordered:
            aliases = (w.name, f"the {w.name}")
            post_clauses = list(getattr(w, "post_clauses", ()) or ())
            if not post_clauses and getattr(w, "post_line", None) is not None:
                post_clauses = [(w.post_sym, w.post_line)]
            has_inline = self._has_promise_step(w.sym_body)
            is_external = bool(getattr(w, "asks", False) or getattr(w, "actual_effects", None) or getattr(w, "actual_reads_external", None))
            if is_external or id(w) in cyclic:
                for idx, (_, c_line) in enumerate(post_clauses, 1):
                    ob_name = self.names.mangle(f"thm_{w.name}_{_line_number(c_line) or idx}", namespace="thm")
                    if self._matches_target(ob_name, aliases):
                        self.obligations.append(LeanObligation(
                            name=ob_name,
                            source_file=_line_file(c_line or w.line),
                            line=_line_number(c_line or w.line),
                            english_text=_line_text(c_line or w.line, f"promise on {w.name}"),
                            lean_code="",
                        ))
                continue
            try:
                param_specs, env, pre_hyps = self._build_param_hyps(w.params, getattr(w, "pre_clauses", ()), getattr(w, "pre_sym", None))
                all_int_params = all(ps == "int" for _, ps, _ in param_specs)
                want_int_ret = (
                    self.is_numeric_type(w.type)
                    and (
                        self.is_whole_type(w.type)
                        or (
                            all_int_params
                            and not _body_contains_division(SSeq(tuple(w.sym_body)))
                            and not _body_has_non_whole_const(SSeq(tuple(w.sym_body)))
                        )
                    )
                )
                ret_sort = self._sort_for_type(w.type, whole=want_int_ret)
                ret_ltype = self._lean_type_for_sort(ret_sort)
                inline_promises: list[tuple[SPromise, list[str], dict]] = []
                body_code = self._lower_steps_to_expr(tuple(w.sym_body), env, env, ret_sort, [], inline_promises)
            except _UnsupportedLean:
                for idx, (_, c_line) in enumerate(post_clauses, 1):
                    ob_name = self.names.mangle(f"thm_{w.name}_{_line_number(c_line) or idx}", namespace="thm")
                    if self._matches_target(ob_name, aliases):
                        self.obligations.append(LeanObligation(
                            name=ob_name,
                            source_file=_line_file(c_line or w.line),
                            line=_line_number(c_line or w.line),
                            english_text=_line_text(c_line or w.line, f"promise on {w.name}"),
                            lean_code="",
                        ))
                continue

            fn_name = self.names.mangle(w.name, namespace="workout")
            binders = " ".join(f"({mn} : {lt})" for mn, _, lt in param_specs)
            header = f"def {fn_name} {binders} : {ret_ltype} :=" if binders else f"def {fn_name} : {ret_ltype} :="
            self.decls.append(f"{header}\n  {body_code}")
            self.workout_defs[id(w)] = (fn_name, [(mn, ps) for mn, ps, _ in param_specs], ret_sort)

            call_expr = f"({fn_name} " + " ".join(mn for mn, _, _ in param_specs) + ")" if param_specs else fn_name
            answer_info = (call_expr, ret_sort)
            hyp_binders = [f"(h_pre_{i} : {hp})" for i, hp in enumerate(pre_hyps, 1)]
            all_binders = [f"({mn} : {lt})" for mn, _, lt in param_specs] + hyp_binders
            binder_str = " " + " ".join(all_binders) if all_binders else ""

            for idx, (c_sym, c_line) in enumerate(post_clauses, 1):
                ob_name = self.names.mangle(f"thm_{w.name}_{_line_number(c_line) or idx}", namespace="thm")
                if not self._matches_target(ob_name, aliases):
                    continue
                try:
                    goal = self._lower_prop(c_sym, env, env, answer_info)
                    has_q = "∀" in goal
                    tactics = _tactic_block((fn_name,), has_forall=has_q)
                    thm = f"theorem {ob_name}{binder_str} :\n    {goal} := {tactics}"
                except _UnsupportedLean:
                    thm = ""
                self.obligations.append(LeanObligation(
                    name=ob_name,
                    source_file=_line_file(c_line or w.line),
                    line=_line_number(c_line or w.line),
                    english_text=_line_text(c_line or w.line, f"promise on {w.name}"),
                    lean_code=thm,
                ))

            if has_inline:
                for idx, (prom, pconds, penv) in enumerate(inline_promises, 1):
                    ob_name = self.names.mangle(f"thm_{w.name}_inline_{_line_number(prom.line) or idx}", namespace="thm")
                    if not self._matches_target(ob_name, aliases):
                        continue
                    try:
                        goal = self._lower_prop(prom.cond, penv, env)
                        extra_h = [f"(h_path_{j} : {pc})" for j, pc in enumerate(pconds, 1)]
                        ibinders = all_binders + extra_h
                        ibinder_str = " " + " ".join(ibinders) if ibinders else ""
                        tactics = _tactic_block((fn_name,), has_forall=("∀" in goal))
                        thm = f"theorem {ob_name}{ibinder_str} :\n    {goal} := {tactics}"
                    except _UnsupportedLean:
                        thm = ""
                    self.obligations.append(LeanObligation(
                        name=ob_name,
                        source_file=_line_file(prom.line or w.line),
                        line=_line_number(prom.line or w.line),
                        english_text=prom.text or _line_text(prom.line, f"promise in {w.name}"),
                        lean_code=thm,
                    ))

    def _emit_procs(self):
        view = getattr(self.compiler, "procs", None)
        if view is None:
            return
        seen = set()
        for _, proc in view.every():
            for shape in getattr(proc, "shapes", (proc,)):
                if id(shape) in seen or shape.unit is None or _is_library_line(shape.line):
                    continue
                seen.add(id(shape))
                post_clauses = list(getattr(shape, "post_clauses", ()) or ())
                if not post_clauses and getattr(shape, "post_line", None) is not None:
                    post_clauses = [(shape.post_sym, shape.post_line)]
                has_inline = self._has_promise_step(shape.sym_body)
                if not post_clauses and not has_inline:
                    continue
                aliases = (shape.verb,)
                is_external = bool(
                    getattr(shape, "actual_effects", None)
                    or getattr(shape, "actual_reads_external", None)
                    or getattr(shape, "actual_waits", None)
                    or getattr(shape, "actual_ends", None)
                )
                if is_external:
                    for idx, (_, c_line) in enumerate(post_clauses, 1):
                        ob_name = self.names.mangle(f"thm_{shape.verb}_{_line_number(c_line) or idx}", namespace="thm")
                        if self._matches_target(ob_name, aliases):
                            self.obligations.append(LeanObligation(
                                name=ob_name,
                                source_file=_line_file(c_line or shape.line),
                                line=_line_number(c_line or shape.line),
                                english_text=_line_text(c_line or shape.line, f"promise on {shape.verb}"),
                                lean_code="",
                            ))
                    continue
                ret_type = getattr(shape, "return_type", None)
                if ret_type is not None:
                    self._emit_returning_proc(shape, post_clauses, aliases)
                else:
                    self._emit_state_proc(shape, post_clauses, aliases)

    def _emit_returning_proc(self, shape, post_clauses, aliases):
        try:
            param_specs, env, pre_hyps = self._build_param_hyps(shape.params, getattr(shape, "pre_clauses", ()), getattr(shape, "pre_sym", None))
            all_int_params = all(ps == "int" for _, ps, _ in param_specs)
            want_int_ret = (
                self.is_numeric_type(shape.return_type)
                and (
                    self.is_whole_type(shape.return_type)
                    or (
                        all_int_params
                        and not _body_contains_division(SSeq(tuple(shape.sym_body)))
                        and not _body_has_non_whole_const(SSeq(tuple(shape.sym_body)))
                    )
                )
            )
            ret_sort = self._sort_for_type(shape.return_type, whole=want_int_ret)
            ret_ltype = self._lean_type_for_sort(ret_sort)
            inline_promises: list[tuple[SPromise, list[str], dict]] = []
            body_code = self._lower_steps_to_expr(tuple(shape.sym_body), env, env, ret_sort, [], inline_promises)
        except _UnsupportedLean:
            for idx, (_, c_line) in enumerate(post_clauses, 1):
                ob_name = self.names.mangle(f"thm_{shape.verb}_{_line_number(c_line) or idx}", namespace="thm")
                if self._matches_target(ob_name, aliases):
                    self.obligations.append(LeanObligation(
                        name=ob_name,
                        source_file=_line_file(c_line or shape.line),
                        line=_line_number(c_line or shape.line),
                        english_text=_line_text(c_line or shape.line, f"promise on {shape.verb}"),
                        lean_code="",
                    ))
            return
        fn_name = self.names.mangle(shape.verb, namespace="proc")
        binders = " ".join(f"({mn} : {lt})" for mn, _, lt in param_specs)
        header = f"def {fn_name} {binders} : {ret_ltype} :=" if binders else f"def {fn_name} : {ret_ltype} :="
        self.decls.append(f"{header}\n  {body_code}")
        call_expr = f"({fn_name} " + " ".join(mn for mn, _, _ in param_specs) + ")" if param_specs else fn_name
        answer_info = (call_expr, ret_sort)
        all_binders = [f"({mn} : {lt})" for mn, _, lt in param_specs] + [f"(h_pre_{i} : {hp})" for i, hp in enumerate(pre_hyps, 1)]
        binder_str = " " + " ".join(all_binders) if all_binders else ""
        for idx, (c_sym, c_line) in enumerate(post_clauses, 1):
            ob_name = self.names.mangle(f"thm_{shape.verb}_{_line_number(c_line) or idx}", namespace="thm")
            if not self._matches_target(ob_name, aliases):
                continue
            try:
                goal = self._lower_prop(c_sym, env, env, answer_info)
                tactics = _tactic_block((fn_name,), has_forall=("∀" in goal))
                thm = f"theorem {ob_name}{binder_str} :\n    {goal} := {tactics}"
            except _UnsupportedLean:
                thm = ""
            self.obligations.append(LeanObligation(
                name=ob_name,
                source_file=_line_file(c_line or shape.line),
                line=_line_number(c_line or shape.line),
                english_text=_line_text(c_line or shape.line, f"promise on {shape.verb}"),
                lean_code=thm,
            ))

    def _apply_state_steps(self, steps: tuple, env: dict, old_env: dict, path_conds: list[str], inline_promises: list) -> list[tuple[list[str], dict]]:
        states = [(list(path_conds), dict(env))]
        for step in steps:
            if step is None or isinstance(step, (SNoop, SRefinementCheck)):
                continue
            if isinstance(step, SSeq):
                nxt = []
                for pconds, cur_env in states:
                    nxt.extend(self._apply_state_steps(tuple(step.steps), cur_env, old_env, pconds, inline_promises))
                states = nxt
                continue
            if isinstance(step, SAtomic):
                nxt = []
                for pconds, cur_env in states:
                    nxt.extend(self._apply_state_steps(tuple(step.body), cur_env, old_env, pconds, inline_promises))
                states = nxt
                continue
            if isinstance(step, SPromise):
                for pconds, cur_env in states:
                    inline_promises.append((step, list(pconds), dict(cur_env)))
                continue
            if isinstance(step, SAssign):
                nxt = []
                for pconds, cur_env in states:
                    vcode, vsort = self._lower_expr(step.expr, cur_env, old_env)
                    new_env = dict(cur_env)
                    if step.target_kind == "var":
                        new_env[step.target] = (vcode, vsort)
                    elif step.target_kind == "field" and isinstance(step.target, SVar) and step.target.slot in cur_env:
                        tcode, tsort = cur_env[step.target.slot]
                        if not tsort.startswith("kind:"):
                            raise _UnsupportedLean("field update on non-structure")
                        kkey = tsort[len("kind:"):]
                        finfo = self.kind_fields.get(kkey, {}).get(step.prop)
                        if finfo is None:
                            raise _UnsupportedLean(f"unknown property {step.prop}")
                        coerced = self._coerce(vcode, vsort, finfo[1])
                        new_env[step.target.slot] = (f"({{ {tcode} with {finfo[0]} := {coerced} }})", tsort)
                    else:
                        raise _UnsupportedLean("unsupported assignment target")
                    nxt.append((pconds, new_env))
                states = nxt
                continue
            if isinstance(step, SAugAssign):
                nxt = []
                for pconds, cur_env in states:
                    vcode, vsort = self._lower_expr(step.expr, cur_env, old_env)
                    new_env = dict(cur_env)
                    if step.target_kind == "var" and step.target in cur_env:
                        pcode, psort = cur_env[step.target]
                        ncode, nsort = self._combine_aug(step.op, pcode, psort, vcode, vsort)
                        new_env[step.target] = (ncode, nsort)
                    elif step.target_kind == "field" and isinstance(step.target, SVar) and step.target.slot in cur_env:
                        tcode, tsort = cur_env[step.target.slot]
                        if not tsort.startswith("kind:"):
                            raise _UnsupportedLean("field update on non-structure")
                        kkey = tsort[len("kind:"):]
                        finfo = self.kind_fields.get(kkey, {}).get(step.prop)
                        if finfo is None:
                            raise _UnsupportedLean(f"unknown property {step.prop}")
                        pcode = f"({tcode}).{finfo[0]}"
                        ncode, nsort = self._combine_aug(step.op, pcode, finfo[1], vcode, vsort)
                        coerced = self._coerce(ncode, nsort, finfo[1])
                        new_env[step.target.slot] = (f"({{ {tcode} with {finfo[0]} := {coerced} }})", tsort)
                    else:
                        raise _UnsupportedLean("unsupported update target")
                    nxt.append((pconds, new_env))
                states = nxt
                continue
            if isinstance(step, SSetAdj):
                nxt = []
                for pconds, cur_env in states:
                    if isinstance(step.target, SVar) and step.target.slot in cur_env:
                        tcode, tsort = cur_env[step.target.slot]
                        if not tsort.startswith("kind:"):
                            raise _UnsupportedLean("adjective update on non-structure")
                        kkey = tsort[len("kind:"):]
                        man = self.kind_adjs.get(kkey, {}).get(step.adj)
                        if man is None:
                            raise _UnsupportedLean(f"unknown stored adjective {step.adj}")
                        bval = "true" if step.value else "false"
                        new_env = dict(cur_env)
                        new_env[step.target.slot] = (f"({{ {tcode} with {man} := {bval} }})", tsort)
                        nxt.append((pconds, new_env))
                    else:
                        raise _UnsupportedLean("unsupported adjective update target")
                states = nxt
                continue
            if isinstance(step, SIf):
                nxt = []
                for pconds, cur_env in states:
                    negated = []
                    for cond, body in step.branches:
                        cprop = self._lower_prop(cond, cur_env, old_env)
                        nxt.extend(self._apply_state_steps(tuple(body), cur_env, old_env, pconds + negated + [cprop], inline_promises))
                        negated.append(f"(¬ {cprop})")
                    if step.else_steps:
                        nxt.extend(self._apply_state_steps(tuple(step.else_steps), cur_env, old_env, pconds + negated, inline_promises))
                    else:
                        nxt.append((pconds + negated, cur_env))
                states = nxt
                continue
            if isinstance(step, SReturn) and step.is_stop:
                break
            raise _UnsupportedLean(f"unsupported imperative step {type(step).__name__}")
        return states

    def _combine_aug(self, op: str, pcode: str, psort: str, vcode: str, vsort: str) -> tuple[str, str]:
        if op == "/":
            return f"(EsRat.div {self._coerce(pcode, psort, 'rat')} {self._coerce(vcode, vsort, 'rat')})", "rat"
        if op in ("+", "-", "*"):
            if psort == "int" and vsort == "int":
                return f"({pcode} {op} {vcode})", "int"
            fn = {"+": "EsRat.add", "-": "EsRat.sub", "*": "EsRat.mul"}[op]
            return f"({fn} {self._coerce(pcode, psort, 'rat')} {self._coerce(vcode, vsort, 'rat')})", "rat"
        raise _UnsupportedLean(f"unsupported update {op}")

    def _emit_state_proc(self, shape, post_clauses, aliases):
        try:
            param_specs, init_env, pre_hyps = self._build_param_hyps(shape.params, getattr(shape, "pre_clauses", ()), getattr(shape, "pre_sym", None))
            inline_promises = []
            end_states = self._apply_state_steps(tuple(shape.sym_body), init_env, init_env, [], inline_promises)
        except _UnsupportedLean:
            for idx, (_, c_line) in enumerate(post_clauses, 1):
                ob_name = self.names.mangle(f"thm_{shape.verb}_{_line_number(c_line) or idx}", namespace="thm")
                if self._matches_target(ob_name, aliases):
                    self.obligations.append(LeanObligation(
                        name=ob_name,
                        source_file=_line_file(c_line or shape.line),
                        line=_line_number(c_line or shape.line),
                        english_text=_line_text(c_line or shape.line, f"promise on {shape.verb}"),
                        lean_code="",
                    ))
            return
        all_binders = [f"({mn} : {lt})" for mn, _, lt in param_specs] + [f"(h_pre_{i} : {hp})" for i, hp in enumerate(pre_hyps, 1)]
        binder_str = " " + " ".join(all_binders) if all_binders else ""
        for idx, (c_sym, c_line) in enumerate(post_clauses, 1):
            ob_name = self.names.mangle(f"thm_{shape.verb}_{_line_number(c_line) or idx}", namespace="thm")
            if not self._matches_target(ob_name, aliases):
                continue
            try:
                conjuncts = []
                for pconds, end_env in end_states:
                    g = self._lower_prop(c_sym, end_env, init_env)
                    if pconds:
                        guard = " ∧ ".join(pconds)
                        conjuncts.append(f"(({guard}) → {g})")
                    else:
                        conjuncts.append(g)
                goal = "(" + " ∧ ".join(conjuncts) + ")" if conjuncts else "True"
                tactics = _tactic_block(has_forall=("→" in goal or "∀" in goal))
                thm = f"theorem {ob_name}{binder_str} :\n    {goal} := {tactics}"
            except _UnsupportedLean:
                thm = ""
            self.obligations.append(LeanObligation(
                name=ob_name,
                source_file=_line_file(c_line or shape.line),
                line=_line_number(c_line or shape.line),
                english_text=_line_text(c_line or shape.line, f"promise on {shape.verb}"),
                lean_code=thm,
            ))
        for idx, (prom, pconds, penv) in enumerate(inline_promises, 1):
            ob_name = self.names.mangle(f"thm_{shape.verb}_inline_{_line_number(prom.line) or idx}", namespace="thm")
            if not self._matches_target(ob_name, aliases):
                continue
            try:
                goal = self._lower_prop(prom.cond, penv, init_env)
                extra_h = [f"(h_path_{j} : {pc})" for j, pc in enumerate(pconds, 1)]
                ibinders = all_binders + extra_h
                ibinder_str = " " + " ".join(ibinders) if ibinders else ""
                tactics = _tactic_block(has_forall=("∀" in goal))
                thm = f"theorem {ob_name}{ibinder_str} :\n    {goal} := {tactics}"
            except _UnsupportedLean:
                thm = ""
            self.obligations.append(LeanObligation(
                name=ob_name,
                source_file=_line_file(prom.line or shape.line),
                line=_line_number(prom.line or shape.line),
                english_text=prom.text or _line_text(prom.line, f"promise in {shape.verb}"),
                lean_code=thm,
            ))

    def _emit_fixed_globals(self):
        fixed_syms = getattr(self.compiler, "fixed_syms", {})
        for slot, expr_sym in fixed_syms.items():
            try:
                ecode, esort = self._lower_expr(expr_sym, self.global_env, self.global_env)
                eltype = self._lean_type_for_sort(esort)
                gname = self.names.mangle(str(slot), namespace="global")
                self.decls.append(f"def {gname} : {eltype} := {ecode}")
                self.global_env[slot] = (gname, esort)
            except _UnsupportedLean:
                pass

    def _emit_top_level(self):
        top_syms = tuple(getattr(step, "sym", None) for step in self.steps)
        self._walk_top_steps(top_syms, dict(self.global_env), [])

    def _walk_top_steps(self, steps: tuple, env: dict, path_conds: list[str]):
        cur_env = dict(env)
        for step in steps:
            if step is None or isinstance(step, (SNoop, SRefinementCheck)):
                continue
            if isinstance(step, SSeq):
                self._walk_top_steps(tuple(step.steps), cur_env, path_conds)
                continue
            if isinstance(step, SAtomic):
                self._walk_top_steps(tuple(step.body), cur_env, path_conds)
                continue
            if isinstance(step, SAssign):
                if step.target_kind == "var":
                    try:
                        ecode, esort = self._lower_expr(step.expr, cur_env, cur_env)
                        cur_env[step.target] = (ecode, esort)
                    except _UnsupportedLean:
                        cur_env.pop(step.target, None)
                continue
            if isinstance(step, SAugAssign):
                if step.target_kind == "var" and step.target in cur_env:
                    try:
                        pcode, psort = cur_env[step.target]
                        ecode, esort = self._lower_expr(step.expr, cur_env, cur_env)
                        cur_env[step.target] = self._combine_aug(step.op, pcode, psort, ecode, esort)
                    except _UnsupportedLean:
                        cur_env.pop(step.target, None)
                continue
            if isinstance(step, SIf):
                negated = []
                for cond, body in step.branches:
                    try:
                        cprop = self._lower_prop(cond, cur_env, cur_env)
                    except _UnsupportedLean:
                        cprop = None
                    if cprop is not None:
                        self._walk_top_steps(tuple(body), cur_env, path_conds + negated + [cprop])
                        negated.append(f"(¬ {cprop})")
                    else:
                        self._walk_top_steps(tuple(body), cur_env, path_conds)
                if step.else_steps:
                    self._walk_top_steps(tuple(step.else_steps), cur_env, path_conds + negated)
                continue
            if isinstance(step, SPromise):
                if _is_library_line(step.line):
                    continue
                lnum = _line_number(step.line)
                ob_name = self.names.mangle(f"thm_promise_{lnum or (len(self.obligations) + 1)}", namespace="thm")
                aliases = (step.text or "", f"line:{lnum}")
                if not self._matches_target(ob_name, aliases):
                    continue
                try:
                    sub_env = dict(cur_env)
                    free = _collect_free_vars(step.cond)
                    wholes = _collect_whole_slots(step.cond)
                    extra_binders = []
                    for slot, (vname, vtype) in free.items():
                        if slot in sub_env:
                            continue
                        vsort = self._sort_for_type(vtype, whole=(slot in wholes))
                        vltype = self._lean_type_for_sort(vsort)
                        mv = self.names.mangle(vname or str(slot), namespace=f"tvar:{ob_name}")
                        sub_env[slot] = (mv, vsort)
                        extra_binders.append(f"({mv} : {vltype})")
                    goal = self._lower_prop(step.cond, sub_env, sub_env)
                    path_h = [f"(h_path_{j} : {pc})" for j, pc in enumerate(path_conds, 1)]
                    binders = extra_binders + path_h
                    binder_str = " " + " ".join(binders) if binders else ""
                    tactics = _tactic_block(has_forall=("∀" in goal))
                    thm = f"theorem {ob_name}{binder_str} :\n    {goal} := {tactics}"
                except _UnsupportedLean:
                    thm = ""
                self.obligations.append(LeanObligation(
                    name=ob_name,
                    source_file=_line_file(step.line),
                    line=lnum,
                    english_text=step.text or _line_text(step.line, f"promise on line {lnum}"),
                    lean_code=thm,
                ))

    @staticmethod
    def _has_promise_step(steps) -> bool:
        for step in steps or ():
            if isinstance(step, SPromise):
                return True
            if isinstance(step, SSeq) and _LeanEmitter._has_promise_step(step.steps):
                return True
            if isinstance(step, SAtomic) and _LeanEmitter._has_promise_step(step.body):
                return True
            if isinstance(step, SIf):
                if any(_LeanEmitter._has_promise_step(b) for _, b in step.branches):
                    return True
                if _LeanEmitter._has_promise_step(step.else_steps):
                    return True
        return False

    def emit(self) -> tuple[str, list[LeanObligation]]:
        self._emit_choice_sets()
        self._emit_kinds()
        self._emit_fixed_globals()
        self._emit_assumptions()
        self._emit_workouts()
        self._emit_procs()
        self._emit_top_level()
        sections = [_lean_prelude()]
        if self.decls:
            sections.append("\n\n".join(self.decls))
        thm_blocks = [ob.lean_code for ob in self.obligations if ob.lean_code]
        if thm_blocks:
            sections.append("\n\n".join(thm_blocks))
        module_text = "\n\n".join(sections) + "\n"
        return module_text, list(self.obligations)

    def emit_header(self) -> str:
        sections = [_lean_prelude()]
        if self.decls:
            sections.append("\n\n".join(self.decls))
        return "\n\n".join(sections) + "\n"


def emit_lean_module(program, *, target_names: set[str] | None = None) -> tuple[str, list[LeanObligation]]:
    emitter = _LeanEmitter(program, target_names=target_names)
    return emitter.emit()


def _run_lean_file(lean_path: Path, lean_bin: str, timeout_seconds: float) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [lean_bin, str(lean_path)],
            capture_output=True,
            text=True,
            timeout=max(1.0, float(timeout_seconds)),
            check=False,
        )
    except subprocess.TimeoutExpired:
        return False, "Lean did not finish within the time limit."
    except OSError:
        return False, "Lean could not be started on this machine."
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if "sorry" in combined.lower():
        return False, "Lean reported an unfinished proof."
    if proc.returncode != 0:
        return False, "Lean could not confirm this promise."
    return True, ""


def check_with_lean(
    program,
    *,
    lean_bin: str = "lean",
    timeout_seconds: int = 30,
    target_names: set[str] | None = None,
) -> list[LeanVerdict]:
    emitter = _LeanEmitter(program, target_names=target_names)
    module_text, obligations = emitter.emit()

    resolved_bin = shutil.which(lean_bin)
    if resolved_bin is None:
        diag = _MISSING_LEAN_MSG.format(bin=lean_bin)
        if not obligations:
            return [LeanVerdict(name="program", status="unavailable", lean_file="", diagnostic=diag)]
        return [
            LeanVerdict(name=ob.name, status="unavailable", lean_file="", diagnostic=diag)
            for ob in obligations
        ]

    if not obligations:
        return []

    checkable = [ob for ob in obligations if ob.lean_code]
    header_text = emitter.emit_header()
    verdicts_by_name: dict[str, LeanVerdict] = {}

    for ob in obligations:
        if not ob.lean_code:
            verdicts_by_name[ob.name] = LeanVerdict(
                name=ob.name,
                status="unknown",
                lean_file="",
                diagnostic="This promise uses features outside the Lean checker.",
            )

    if checkable:
        deadline = time.monotonic() + max(1.0, float(timeout_seconds))
        with tempfile.TemporaryDirectory(prefix="englishscript_lean_") as tmp_dir:
            tmp_root = Path(tmp_dir)
            full_path = tmp_root / "module.lean"
            full_path.write_text(module_text, encoding="utf-8")
            remaining = max(1.0, deadline - time.monotonic())
            ok, diag = _run_lean_file(full_path, resolved_bin, remaining)
            if ok:
                for ob in checkable:
                    verdicts_by_name[ob.name] = LeanVerdict(
                        name=ob.name,
                        status="holds",
                        lean_file=str(full_path),
                        diagnostic="",
                    )
            elif len(checkable) == 1:
                ob = checkable[0]
                verdicts_by_name[ob.name] = LeanVerdict(
                    name=ob.name,
                    status="unknown",
                    lean_file=str(full_path),
                    diagnostic=diag,
                )
            else:
                for idx, ob in enumerate(checkable, 1):
                    remaining = deadline - time.monotonic()
                    single_path = tmp_root / f"ob_{idx}.lean"
                    single_path.write_text(header_text + "\n" + ob.lean_code + "\n", encoding="utf-8")
                    if remaining <= 0:
                        verdicts_by_name[ob.name] = LeanVerdict(
                            name=ob.name,
                            status="unknown",
                            lean_file=str(single_path),
                            diagnostic="Lean did not finish within the time limit.",
                        )
                        continue
                    ob_ok, ob_diag = _run_lean_file(single_path, resolved_bin, remaining)
                    verdicts_by_name[ob.name] = LeanVerdict(
                        name=ob.name,
                        status="holds" if ob_ok else "unknown",
                        lean_file=str(single_path),
                        diagnostic="" if ob_ok else ob_diag,
                    )

    return [verdicts_by_name[ob.name] for ob in obligations]
