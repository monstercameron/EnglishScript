from __future__ import annotations

from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import PurePath
from collections.abc import Mapping
import hashlib
import json
import math


class IRValidationError(ValueError):
    pass


class UnsupportedSemanticsError(ValueError):
    line = None


_I64_MIN = -(1 << 63)
_I64_MAX = (1 << 63) - 1
_VALID_ORIGINS = {
    "bounded_type",
    "verb_requires",
    "loop_invariant",
    "loop_measure",
    "loop_condition",
    "branch_condition",
    "repeat_count",
    "promise",
    "permanent_property",
    "property_rule",
}
_VALID_ELIMINATIONS = {
    "overflow_check",
    "zero_divisor_check",
    "refinement_check",
    "precondition_check",
    "rule_check",
}
_VALID_PARAM_ATTRIBUTES = {"readonly", "nonnull"}


def is_thing_type(type_name: str | None) -> bool:
    return isinstance(type_name, str) and type_name.startswith("thing:") and len(type_name) > 6


def thing_kind_name(type_name: str) -> str:
    return type_name[6:]


@dataclass(frozen=True)
class KindLayout:
    name: str
    fields: tuple[tuple[str, str, bool, bool], ...]

    def field_map(self) -> dict[str, tuple[int, str, bool, bool]]:
        return {fname: (idx, ftype, is_perm, is_i64) for idx, (fname, ftype, is_perm, is_i64) in enumerate(self.fields)}

    def to_dict(self):
        return {
            "name": self.name,
            "fields": [
                {"name": fname, "type": ftype, "permanent": is_perm, "i64": is_i64}
                for fname, ftype, is_perm, is_i64 in self.fields
            ],
        }


@dataclass(frozen=True)
class Span:
    source: str
    line: int
    column: int
    end_column: int

    def to_dict(self):
        return {"source": self.source, "line": self.line, "column": self.column,
                "end_column": self.end_column}


@dataclass(frozen=True)
class Literal:
    type: str
    value: object

    def to_dict(self):
        value = self.value
        if isinstance(value, Fraction):
            value = {"numerator": value.numerator, "denominator": value.denominator}
        return {"literal": self.type, "value": value}


@dataclass(frozen=True)
class Value:
    id: str
    type: str

    def to_dict(self):
        return {"value": self.id, "type": self.type}


@dataclass(frozen=True)
class ProblemLine:
    id: int
    head: str
    place: str
    after: str

    def to_dict(self):
        return {"id": self.id, "head": self.head, "place": self.place, "after": self.after}


class _ProblemTable:
    def __init__(self, source_name: str):
        self.source_name = source_name
        self._line_ids: dict[int, int] = {}
        self.lines: list[ProblemLine] = []
        self.teachings: dict[str, str] = {}

    def line_id(self, line) -> int:
        if line is None or not getattr(line, "number", None):
            return -1
        key = id(line)
        if key in self._line_ids:
            return self._line_ids[key]
        from .c_program import line_heads
        head, place, after = line_heads(line, self.source_name)
        idx = len(self.lines)
        self._line_ids[key] = idx
        self.lines.append(ProblemLine(idx, head, place, after))
        return idx

    def teach(self, key: str) -> str:
        if not key:
            return ""
        if key not in self.teachings:
            from .c_program import teaching
            _, rule = teaching(key)
            self.teachings[key] = rule
        return key

    def snapshot(self) -> tuple[tuple[ProblemLine, ...], tuple[tuple[str, str], ...]]:
        return tuple(self.lines), tuple(sorted(self.teachings.items()))


@dataclass(frozen=True)
class Instruction:
    opcode: str
    result: Value | None
    operands: tuple[Value | Literal, ...]
    span: Span
    effects: tuple[str, ...] = ()
    incoming: tuple[tuple[str, Value], ...] = ()
    proof_facts: tuple[dict, ...] = ()
    problem: dict | None = None

    def to_dict(self):
        data = {
            "opcode": self.opcode,
            "result": self.result.to_dict() if self.result is not None else None,
            "operands": [operand.to_dict() for operand in self.operands],
            "span": self.span.to_dict(),
            "effects": list(self.effects),
            "incoming": [[block, value.to_dict()] for block, value in self.incoming],
            "proof_facts": [dict(fact) for fact in self.proof_facts],
        }
        if self.problem is not None:
            data["problem"] = dict(self.problem)
        return data


@dataclass(frozen=True)
class Block:
    id: str
    instructions: tuple[Instruction, ...]
    terminator: Instruction

    def to_dict(self):
        return {"id": self.id, "instructions": [ins.to_dict() for ins in self.instructions],
                "terminator": self.terminator.to_dict()}


_VALID_ATTRIBUTES = {"nounwind", "willreturn", "memory(none)", "memory(read)"}


@dataclass(frozen=True)
class Function:
    id: str
    name: str
    params: tuple[Value, ...]
    return_type: str
    blocks: tuple[Block, ...]
    effects: tuple[str, ...] = ()
    span: Span | None = None
    attributes: tuple[str, ...] = ()
    param_intervals: tuple[tuple[str, dict], ...] = ()
    param_attrs: tuple[tuple[str, tuple[str, ...]], ...] = ()

    def to_dict(self):
        data = {
            "id": self.id, "name": self.name, "params": [v.to_dict() for v in self.params],
            "return_type": self.return_type, "blocks": [b.to_dict() for b in self.blocks],
            "effects": list(self.effects), "span": self.span.to_dict() if self.span else None,
            "attributes": list(self.attributes),
            "param_intervals": [[pid, dict(fact)] for pid, fact in self.param_intervals],
        }
        if self.param_attrs:
            data["param_attrs"] = [[pid, list(attrs)] for pid, attrs in self.param_attrs]
        return data


@dataclass(frozen=True)
class Module:
    name: str
    functions: tuple[Function, ...]
    kinds: tuple[KindLayout, ...] = ()
    problem_lines: tuple[ProblemLine, ...] = ()
    problem_teachings: tuple[tuple[str, str], ...] = ()

    def to_dict(self):
        data = {"name": self.name, "functions": [fn.to_dict() for fn in self.functions]}
        if self.kinds:
            data["kinds"] = [k.to_dict() for k in self.kinds]
        if self.problem_lines:
            data["problem_lines"] = [pl.to_dict() for pl in self.problem_lines]
        if self.problem_teachings:
            data["problem_teachings"] = [list(pair) for pair in self.problem_teachings]
        return data


@dataclass(frozen=True)
class _Interval:
    lo: Fraction | None = None
    lo_inclusive: bool = True
    hi: Fraction | None = None
    hi_inclusive: bool = True
    whole: bool = False
    nonzero: bool = False
    provenance: tuple[tuple[str, int, str], ...] = ()


def _encode_fraction(value: Fraction | None):
    if value is None:
        return None
    frac = value if isinstance(value, Fraction) else Fraction(value)
    return {"numerator": frac.numerator, "denominator": frac.denominator}


def _decode_fraction(payload) -> Fraction | None:
    if payload is None:
        return None
    if not isinstance(payload, Mapping) or set(payload) != {"numerator", "denominator"}:
        raise IRValidationError("Invalid rational bound payload in proof fact.")
    num, den = payload["numerator"], payload["denominator"]
    if (isinstance(num, bool) or not isinstance(num, int)
            or isinstance(den, bool) or not isinstance(den, int) or den <= 0):
        raise IRValidationError("Invalid rational numerator or denominator in proof fact.")
    return Fraction(num, den)


def _dedup_provenance(items) -> tuple[tuple[str, int, str], ...]:
    seen = set()
    result = []
    for item in items:
        if item not in seen:
            seen.add(item)
            result.append(item)
    return tuple(result)


def _tighten_interval(iv: _Interval) -> _Interval | None:
    lo, lo_inc, hi, hi_inc = iv.lo, iv.lo_inclusive, iv.hi, iv.hi_inclusive
    if iv.whole:
        if lo is not None:
            lo = Fraction(math.floor(lo) + 1) if not lo_inc else Fraction(math.ceil(lo))
            lo_inc = True
        if hi is not None:
            hi = Fraction(math.ceil(hi) - 1) if not hi_inc else Fraction(math.floor(hi))
            hi_inc = True
    if lo is not None and hi is not None:
        if lo > hi or (lo == hi and not (lo_inc and hi_inc)):
            return None
        if lo == 0 and hi == 0 and iv.nonzero:
            return None
    nz = iv.nonzero
    if lo is not None and (lo > 0 or (lo == 0 and not lo_inc)):
        nz = True
    if hi is not None and (hi < 0 or (hi == 0 and not hi_inc)):
        nz = True
    return _Interval(lo, lo_inc, hi, hi_inc, iv.whole, nz, _dedup_provenance(iv.provenance))


def _interval_fits_i64(iv: _Interval | None) -> bool:
    if iv is None or not iv.whole or iv.lo is None or iv.hi is None:
        return False
    if not iv.lo_inclusive or not iv.hi_inclusive:
        return False
    if iv.lo.denominator != 1 or iv.hi.denominator != 1:
        return False
    return _I64_MIN <= iv.lo.numerator <= iv.hi.numerator <= _I64_MAX


def _interval_from_const(value, provenance=()) -> _Interval:
    frac = value if isinstance(value, Fraction) else Fraction(value)
    return _Interval(frac, True, frac, True, frac.denominator == 1, frac != 0, _dedup_provenance(provenance))


def _interval_intersect(a: _Interval | None, b: _Interval | None) -> _Interval | None:
    if a is None:
        return _tighten_interval(b) if b is not None else None
    if b is None:
        return _tighten_interval(a)
    if a.lo is None:
        lo, lo_inc = b.lo, b.lo_inclusive
    elif b.lo is None:
        lo, lo_inc = a.lo, a.lo_inclusive
    elif a.lo > b.lo:
        lo, lo_inc = a.lo, a.lo_inclusive
    elif b.lo > a.lo:
        lo, lo_inc = b.lo, b.lo_inclusive
    else:
        lo, lo_inc = a.lo, a.lo_inclusive and b.lo_inclusive

    if a.hi is None:
        hi, hi_inc = b.hi, b.hi_inclusive
    elif b.hi is None:
        hi, hi_inc = a.hi, a.hi_inclusive
    elif a.hi < b.hi:
        hi, hi_inc = a.hi, a.hi_inclusive
    elif b.hi < a.hi:
        hi, hi_inc = b.hi, b.hi_inclusive
    else:
        hi, hi_inc = a.hi, a.hi_inclusive and b.hi_inclusive

    merged = _Interval(
        lo, lo_inc, hi, hi_inc,
        a.whole or b.whole,
        a.nonzero or b.nonzero,
        _dedup_provenance(a.provenance + b.provenance),
    )
    return _tighten_interval(merged)


def _interval_join(intervals: list[_Interval | None]) -> _Interval | None:
    if not intervals or any(iv is None for iv in intervals):
        return None
    lo, lo_inc = intervals[0].lo, intervals[0].lo_inclusive
    hi, hi_inc = intervals[0].hi, intervals[0].hi_inclusive
    whole = intervals[0].whole
    nonzero = intervals[0].nonzero
    prov = list(intervals[0].provenance)
    for iv in intervals[1:]:
        if lo is None or iv.lo is None:
            lo, lo_inc = None, True
        elif iv.lo < lo:
            lo, lo_inc = iv.lo, iv.lo_inclusive
        elif iv.lo == lo:
            lo_inc = lo_inc or iv.lo_inclusive
        if hi is None or iv.hi is None:
            hi, hi_inc = None, True
        elif iv.hi > hi:
            hi, hi_inc = iv.hi, iv.hi_inclusive
        elif iv.hi == hi:
            hi_inc = hi_inc or iv.hi_inclusive
        whole = whole and iv.whole
        nonzero = nonzero and iv.nonzero
        prov.extend(iv.provenance)
    return _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, whole, nonzero, _dedup_provenance(prov)))


def _interval_binary(op: str, left: _Interval | None, right: _Interval | None) -> _Interval | None:
    if left is None or right is None:
        return None
    prov = _dedup_provenance(left.provenance + right.provenance)
    if op == "add":
        lo = left.lo + right.lo if left.lo is not None and right.lo is not None else None
        lo_inc = left.lo_inclusive and right.lo_inclusive if lo is not None else True
        hi = left.hi + right.hi if left.hi is not None and right.hi is not None else None
        hi_inc = left.hi_inclusive and right.hi_inclusive if hi is not None else True
        return _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, left.whole and right.whole, False, prov))
    if op == "sub":
        lo = left.lo - right.hi if left.lo is not None and right.hi is not None else None
        lo_inc = left.lo_inclusive and right.hi_inclusive if lo is not None else True
        hi = left.hi - right.lo if left.hi is not None and right.lo is not None else None
        hi_inc = left.hi_inclusive and right.lo_inclusive if hi is not None else True
        return _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, left.whole and right.whole, False, prov))
    if op == "mul":
        whole = left.whole and right.whole
        if (left.lo == 0 and left.hi == 0 and left.lo_inclusive and left.hi_inclusive) or (
            right.lo == 0 and right.hi == 0 and right.lo_inclusive and right.hi_inclusive
        ):
            return _Interval(Fraction(0), True, Fraction(0), True, True, False, prov)
        if left.lo is None or left.hi is None or right.lo is None or right.hi is None:
            return _tighten_interval(_Interval(None, True, None, True, whole, left.nonzero and right.nonzero, prov))
        products = (
            (left.lo * right.lo, left.lo_inclusive and right.lo_inclusive),
            (left.lo * right.hi, left.lo_inclusive and right.hi_inclusive),
            (left.hi * right.lo, left.hi_inclusive and right.lo_inclusive),
            (left.hi * right.hi, left.hi_inclusive and right.hi_inclusive),
        )
        min_val = min(p[0] for p in products)
        max_val = max(p[0] for p in products)
        lo_inc = any(inc for val, inc in products if val == min_val)
        hi_inc = any(inc for val, inc in products if val == max_val)
        return _tighten_interval(_Interval(min_val, lo_inc, max_val, hi_inc, whole, left.nonzero and right.nonzero, prov))
    if op == "div":
        if not right.nonzero:
            return None
        whole = (
            left.whole
            and right.lo is not None
            and right.hi is not None
            and right.lo == right.hi
            and right.lo_inclusive
            and right.hi_inclusive
            and right.lo in (Fraction(1), Fraction(-1))
        )
        if (left.lo is not None and left.hi is not None and right.lo is not None and right.hi is not None
                and ((right.lo > 0) or (right.hi < 0))):
            quotients = (
                (left.lo / right.lo, left.lo_inclusive and right.lo_inclusive),
                (left.lo / right.hi, left.lo_inclusive and right.hi_inclusive),
                (left.hi / right.lo, left.hi_inclusive and right.lo_inclusive),
                (left.hi / right.hi, left.hi_inclusive and right.hi_inclusive),
            )
            min_val = min(q[0] for q in quotients)
            max_val = max(q[0] for q in quotients)
            lo_inc = any(inc for val, inc in quotients if val == min_val)
            hi_inc = any(inc for val, inc in quotients if val == max_val)
            return _tighten_interval(_Interval(min_val, lo_inc, max_val, hi_inc, whole, left.nonzero, prov))
        return _tighten_interval(_Interval(None, True, None, True, whole, left.nonzero, prov))
    return None


def _interval_unary(op: str, inner: _Interval | None) -> _Interval | None:
    if inner is None:
        return None
    if op == "neg":
        lo = -inner.hi if inner.hi is not None else None
        lo_inc = inner.hi_inclusive if lo is not None else True
        hi = -inner.lo if inner.lo is not None else None
        hi_inc = inner.lo_inclusive if hi is not None else True
        return _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, inner.whole, inner.nonzero, inner.provenance))
    if op == "abs":
        if inner.lo is not None and inner.lo >= 0:
            return _tighten_interval(_Interval(inner.lo, inner.lo_inclusive, inner.hi, inner.hi_inclusive, inner.whole, inner.nonzero, inner.provenance))
        if inner.hi is not None and inner.hi <= 0:
            lo = -inner.hi
            hi = -inner.lo if inner.lo is not None else None
            return _tighten_interval(_Interval(lo, inner.hi_inclusive, hi, inner.lo_inclusive if hi is not None else True, inner.whole, inner.nonzero, inner.provenance))
        if inner.lo is not None and inner.hi is not None:
            if -inner.lo > inner.hi:
                hi, hi_inc = -inner.lo, inner.lo_inclusive
            elif inner.hi > -inner.lo:
                hi, hi_inc = inner.hi, inner.hi_inclusive
            else:
                hi, hi_inc = inner.hi, inner.hi_inclusive or inner.lo_inclusive
            return _tighten_interval(_Interval(Fraction(0), not inner.nonzero, hi, hi_inc, inner.whole, inner.nonzero, inner.provenance))
        return _tighten_interval(_Interval(Fraction(0), not inner.nonzero, None, True, inner.whole, inner.nonzero, inner.provenance))
    return None


def _interval_satisfies_bounds(iv: _Interval | None, bounds: tuple, need_whole: bool) -> bool:
    if iv is None:
        return False
    if need_whole and not iv.whole:
        return False
    lo, lo_inc, hi, hi_inc = bounds
    if lo is not None:
        if iv.lo is None:
            return False
        if iv.lo < lo or (iv.lo == lo and not lo_inc and iv.lo_inclusive):
            return False
    if hi is not None:
        if iv.hi is None:
            return False
        if iv.hi > hi or (iv.hi == hi and not hi_inc and iv.hi_inclusive):
            return False
    return True


def _extract_cond_intervals(cond, origin: str, line_num: int, line_text: str, negated: bool = False) -> dict[str, _Interval]:
    from ..prover import SBool, SCmp, SConst, SNot, SVar

    if cond is None:
        return {}
    if isinstance(cond, SNot):
        return _extract_cond_intervals(cond.inner, origin, line_num, line_text, not negated)
    if isinstance(cond, SBool):
        if (cond.op == "and" and not negated) or (cond.op == "or" and negated):
            merged: dict[str, _Interval] = {}
            for part in cond.parts:
                sub = _extract_cond_intervals(part, origin, line_num, line_text, negated)
                for slot, iv in sub.items():
                    if slot in merged:
                        joined = _interval_intersect(merged[slot], iv)
                        if joined is not None:
                            merged[slot] = joined
                    else:
                        merged[slot] = iv
            return merged
        return {}
    if isinstance(cond, SCmp):
        op = cond.op
        if negated:
            op = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}.get(op)
            if op is None:
                return {}
        left, right = cond.left, cond.right
        if isinstance(left, SVar) and isinstance(right, SConst) and right.type_ == _NUM:
            slot, val = left.slot, right.value
        elif isinstance(right, SVar) and isinstance(left, SConst) and left.type_ == _NUM:
            slot, val = right.slot, left.value
            op = {"==": "==", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}[op]
        else:
            return {}
        if isinstance(val, bool) or not isinstance(val, (int, Fraction)):
            return {}
        frac = val if isinstance(val, Fraction) else Fraction(val)
        prov = ((origin, line_num, line_text),)
        if op == ">=":
            iv = _Interval(frac, True, None, True, False, frac > 0, prov)
        elif op == ">":
            iv = _Interval(frac, False, None, True, False, frac >= 0, prov)
        elif op == "<=":
            iv = _Interval(None, True, frac, True, False, frac < 0, prov)
        elif op == "<":
            iv = _Interval(None, True, frac, False, False, frac <= 0, prov)
        elif op == "==":
            iv = _Interval(frac, True, frac, True, frac.denominator == 1, frac != 0, prov)
        elif op == "!=":
            if frac != 0:
                return {}
            iv = _Interval(None, True, None, True, False, True, prov)
        else:
            return {}
        tight = _tighten_interval(iv)
        return {slot: tight} if tight is not None else {}
    return {}


def _plain(value):
    if isinstance(value, Mapping):
        return {key: _plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_plain(item) for item in value)
    if isinstance(value, list):
        return [_plain(item) for item in value]
    return value


def _value_fingerprint(value, instructions):
    definitions = {instruction.result.id: instruction for instruction in instructions if instruction.result is not None}
    active = set()

    def encode(current):
        if current.id in active:
            raise IRValidationError("A cycle was found while fingerprinting an SSA value.")
        instruction = definitions.get(current.id)
        if instruction is None or instruction.result.type != current.type:
            raise IRValidationError(f"SSA value {current.id!r} has no matching definition.")
        active.add(current.id)
        operands = []
        for operand in instruction.operands:
            if isinstance(operand, Value):
                operands.append({"value": encode(operand)})
            else:
                operands.append(operand.to_dict())
        active.remove(current.id)
        return {"type": current.type, "opcode": instruction.opcode, "effects": list(instruction.effects),
                "operands": operands}

    payload = json.dumps(encode(value), ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _safe_value_fingerprint(value: Value, producers: Mapping[str, Instruction], param_ids: set[str] | frozenset[str] = frozenset()) -> str | None:
    active = set()

    def encode(current: Value):
        if current.id in active:
            return None
        if current.id in param_ids:
            return {"type": current.type, "opcode": "param", "id": current.id}
        instruction = producers.get(current.id)
        if instruction is None or instruction.result is None or instruction.result.type != current.type:
            return None
        if instruction.opcode == "phi":
            return {"type": current.type, "opcode": "phi", "id": current.id}
        active.add(current.id)
        operands = []
        for operand in instruction.operands:
            if isinstance(operand, Value):
                encoded = encode(operand)
                if encoded is None:
                    active.remove(current.id)
                    return None
                operands.append({"value": encoded})
            else:
                operands.append(operand.to_dict())
        active.remove(current.id)
        return {"type": current.type, "opcode": instruction.opcode, "effects": list(instruction.effects),
                "operands": operands}

    tree = encode(value)
    if tree is None:
        return None
    payload = json.dumps(tree, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _build_interval_fact(
    value_id: str,
    interval: _Interval,
    eliminated: tuple[str, ...],
    operand_fingerprints: dict[str, str],
) -> dict:
    sources = tuple(
        {"origin": origin, "line": line, "sentence": sentence}
        for origin, line, sentence in interval.provenance
    )
    return {
        "kind": "interval",
        "status": "holds",
        "assumptions": (),
        "origin": interval.provenance[0][0],
        "sources": sources,
        "value_id": value_id,
        "lo": _encode_fraction(interval.lo),
        "lo_inclusive": interval.lo_inclusive,
        "hi": _encode_fraction(interval.hi),
        "hi_inclusive": interval.hi_inclusive,
        "whole": interval.whole,
        "nonzero": interval.nonzero,
        "fits_i64": _interval_fits_i64(interval),
        "eliminated": tuple(eliminated),
        "operand_fingerprints": dict(operand_fingerprints),
    }


def _fact_to_interval(fact: Mapping) -> _Interval | None:
    try:
        lo = _decode_fraction(fact.get("lo"))
        hi = _decode_fraction(fact.get("hi"))
    except IRValidationError:
        return None
    lo_inc = fact.get("lo_inclusive")
    hi_inc = fact.get("hi_inclusive")
    whole = fact.get("whole")
    nonzero = fact.get("nonzero")
    if not all(isinstance(flag, bool) for flag in (lo_inc, hi_inc, whole, nonzero)):
        return None
    sources = fact.get("sources")
    if not isinstance(sources, (tuple, list)) or not sources:
        return None
    provenance = []
    for item in sources:
        if (not isinstance(item, Mapping) or set(item) != {"origin", "line", "sentence"}
                or item["origin"] not in _VALID_ORIGINS
                or isinstance(item["line"], bool) or not isinstance(item["line"], int) or item["line"] < 1
                or not isinstance(item["sentence"], str) or not item["sentence"].strip()):
            return None
        provenance.append((item["origin"], item["line"], item["sentence"]))
    return _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, whole, nonzero, tuple(provenance)))


def _verify_param_interval_fact(param: Value, fact: Mapping) -> tuple[dict, _Interval] | None:
    required = {
        "kind", "status", "assumptions", "origin", "sources", "value_id",
        "lo", "lo_inclusive", "hi", "hi_inclusive", "whole", "nonzero",
        "fits_i64", "eliminated", "operand_fingerprints",
    }
    if not isinstance(fact, Mapping) or fact.get("kind") != "interval" or set(fact) != required:
        return None
    if (fact["status"] != "holds" or fact["assumptions"] not in ((), [])
            or fact["origin"] not in _VALID_ORIGINS
            or fact["value_id"] != param.id
            or not isinstance(fact["fits_i64"], bool)
            or fact["operand_fingerprints"] != {}):
        return None
    interval = _fact_to_interval(fact)
    if interval is None or fact["fits_i64"] != _interval_fits_i64(interval) or fact["nonzero"] != interval.nonzero:
        return None
    return dict(fact), interval


def verified_interval_fact(instruction: Instruction, producers: Mapping[str, Instruction], param_ids: set[str] | frozenset[str] = frozenset()) -> tuple[dict, _Interval] | None:
    if instruction.result is None:
        return None
    required = {
        "kind", "status", "assumptions", "origin", "sources", "value_id",
        "lo", "lo_inclusive", "hi", "hi_inclusive", "whole", "nonzero",
        "fits_i64", "eliminated", "operand_fingerprints",
    }
    for fact in instruction.proof_facts:
        if not isinstance(fact, Mapping) or fact.get("kind") != "interval":
            continue
        if set(fact) != required:
            continue
        if (fact["status"] != "holds" or fact["assumptions"] not in ((), [])
                or fact["origin"] not in _VALID_ORIGINS
                or fact["value_id"] != instruction.result.id
                or not isinstance(fact["fits_i64"], bool)):
            continue
        eliminated = fact["eliminated"]
        if not isinstance(eliminated, (tuple, list)) or any(item not in _VALID_ELIMINATIONS for item in eliminated):
            continue
        fps = fact["operand_fingerprints"]
        if not isinstance(fps, Mapping):
            continue
        operand_values = [op for op in instruction.operands if isinstance(op, Value)]
        if set(fps) != {op.id for op in operand_values}:
            continue
        if any(fps.get(op.id) != _safe_value_fingerprint(op, producers, param_ids) for op in operand_values):
            continue
        interval = _fact_to_interval(fact)
        if interval is None:
            continue
        if fact["fits_i64"] != _interval_fits_i64(interval):
            continue
        if fact["nonzero"] != interval.nonzero:
            continue
        if instruction.opcode == "const" and len(instruction.operands) == 1 and isinstance(instruction.operands[0], Literal):
            lit_val = instruction.operands[0].value
            if isinstance(lit_val, (int, Fraction)) and not isinstance(lit_val, bool):
                frac = Fraction(lit_val)
                if interval.lo is not None and (frac < interval.lo or (frac == interval.lo and not interval.lo_inclusive)):
                    continue
                if interval.hi is not None and (frac > interval.hi or (frac == interval.hi and not interval.hi_inclusive)):
                    continue
                if interval.whole and frac.denominator != 1:
                    continue
                if interval.nonzero and frac == 0:
                    continue
        return dict(fact), interval
    return None


def analyze_i64_values(
    function: Function,
    *,
    callee_i64_returns: set[str] | frozenset[str] = frozenset(),
    kind_layouts: Mapping[str, KindLayout] | None = None,
    callee_i64_params: Mapping[str, set[int] | frozenset[int]] | None = None,
    blocked_i64_params: set[str] | frozenset[str] = frozenset(),
) -> tuple[set[str], dict[str, tuple[dict, _Interval]], dict[str, dict]]:
    param_map = {param.id: param for param in function.params}
    param_ids = frozenset(param_map)
    layout_map = dict(kind_layouts or {})
    callee_params_map = dict(callee_i64_params or {})
    blocked_params = frozenset(blocked_i64_params)
    producers = {
        ins.result.id: ins
        for block in function.blocks
        for ins in block.instructions
        if ins.result is not None
    }
    verified: dict[str, tuple[dict, _Interval]] = {}
    const_ints: dict[str, _Interval] = {}
    for pid, fact in getattr(function, "param_intervals", ()):
        param = param_map.get(pid)
        if param is not None and param.type == _NUM:
            checked = _verify_param_interval_fact(param, fact)
            if checked is not None:
                verified[pid] = checked
    for ins in producers.values():
        if ins.result.type != _NUM:
            continue
        found = verified_interval_fact(ins, producers, param_ids)
        if found is not None:
            verified[ins.result.id] = found
        elif ins.opcode == "const" and len(ins.operands) == 1 and isinstance(ins.operands[0], Literal):
            raw = ins.operands[0].value
            if not isinstance(raw, bool) and isinstance(raw, (int, Fraction)):
                frac = Fraction(raw)
                if frac.denominator == 1 and _I64_MIN <= frac.numerator <= _I64_MAX:
                    const_ints[ins.result.id] = _interval_from_const(frac)

    def _get_field_is_i64(ins: Instruction) -> bool:
        if ins.opcode != "get_field" or len(ins.operands) < 2:
            return False
        thing_op, field_lit = ins.operands[0], ins.operands[1]
        if not isinstance(thing_op, Value) or not is_thing_type(thing_op.type) or not isinstance(field_lit, Literal):
            return False
        layout = layout_map.get(thing_kind_name(thing_op.type))
        if layout is None:
            return False
        finfo = layout.field_map().get(field_lit.value)
        return bool(finfo is not None and finfo[3])

    def interval_for(value_id: str) -> _Interval | None:
        if value_id in verified:
            return verified[value_id][1]
        return const_ints.get(value_id)

    i64_values: set[str] = set()
    for vid, (fact, iv) in verified.items():
        if vid in param_ids:
            if vid not in blocked_params and _interval_fits_i64(iv):
                i64_values.add(vid)
            continue
        ins = producers[vid]
        if ins.opcode in {"const", "copy", "phi", "add", "sub", "mul", "neg", "abs"} and _interval_fits_i64(iv):
            i64_values.add(vid)
        elif ins.opcode == "get_field" and _get_field_is_i64(ins) and _interval_fits_i64(iv):
            i64_values.add(vid)
        elif (ins.opcode == "call" and ins.operands and isinstance(ins.operands[0], Literal)
                and ins.operands[0].type == "function" and ins.operands[0].value in callee_i64_returns
                and _interval_fits_i64(iv)):
            i64_values.add(vid)
    for vid, ins in producers.items():
        if ins.opcode == "get_field" and ins.result.type == _NUM and _get_field_is_i64(ins):
            i64_values.add(vid)
    i64_values.update(const_ints)

    changed = True
    while changed:
        changed = False
        for vid in list(i64_values):
            if vid in param_ids:
                continue
            ins = producers[vid]
            if ins.opcode == "const":
                continue
            if ins.opcode == "get_field":
                if not _get_field_is_i64(ins):
                    i64_values.remove(vid)
                    changed = True
                continue
            if ins.opcode == "call":
                callee_id = ins.operands[0].value if ins.operands and isinstance(ins.operands[0], Literal) else None
                if callee_id not in callee_i64_returns:
                    i64_values.remove(vid)
                    changed = True
                continue
            if ins.opcode == "copy":
                if not isinstance(ins.operands[0], Value) or ins.operands[0].id not in i64_values:
                    i64_values.remove(vid)
                    changed = True
                continue
            if ins.opcode == "phi":
                if vid not in verified or not all(op.id in i64_values for _, op in ins.incoming):
                    i64_values.remove(vid)
                    changed = True
                continue
            if ins.opcode in {"neg", "abs"}:
                op_id = ins.operands[0].id
                if op_id not in i64_values:
                    i64_values.remove(vid)
                    changed = True
                    continue
                recomputed = _interval_unary(ins.opcode, interval_for(op_id))
                if not _interval_fits_i64(recomputed):
                    i64_values.remove(vid)
                    changed = True
                continue
            if ins.opcode in {"add", "sub", "mul"}:
                l_id, r_id = ins.operands[0].id, ins.operands[1].id
                if vid not in verified or l_id not in i64_values or r_id not in i64_values:
                    i64_values.remove(vid)
                    changed = True
                    continue
                recomputed = _interval_binary(ins.opcode, interval_for(l_id), interval_for(r_id))
                if not _interval_fits_i64(recomputed):
                    i64_values.remove(vid)
                    changed = True
                continue
            i64_values.remove(vid)
            changed = True

    nonzero_divs: dict[str, dict] = {}
    for vid, ins in producers.items():
        if ins.opcode != "div" or ins.result.type != _NUM or len(ins.operands) != 2:
            continue
        found = verified.get(vid)
        if found is None:
            continue
        fact, _iv = found
        if "zero_divisor_check" not in fact["eliminated"]:
            continue
        divisor = ins.operands[1]
        if isinstance(divisor, Value):
            div_iv = interval_for(divisor.id)
            if div_iv is not None and div_iv.lo == 0 and div_iv.hi == 0 and div_iv.lo_inclusive and div_iv.hi_inclusive:
                continue
            source_origins = {item["origin"] for item in fact["sources"]}
            if source_origins == {"bounded_type"} and (div_iv is None or not div_iv.nonzero):
                continue
            nonzero_divs[vid] = fact

    non_const_i64 = {vid for vid in i64_values if vid in param_ids or producers[vid].opcode != "const" or vid in verified}
    used_const_i64: set[str] = set()
    for block in function.blocks:
        for ins in block.instructions:
            if ins.result is not None and ins.result.id in non_const_i64:
                for op in ins.operands:
                    if isinstance(op, Value) and op.id in const_ints:
                        used_const_i64.add(op.id)
                for _, op in ins.incoming:
                    if op.id in const_ints:
                        used_const_i64.add(op.id)
            elif ins.opcode in _COMPARE and len(ins.operands) == 2 and all(isinstance(op, Value) for op in ins.operands):
                l_id, r_id = ins.operands[0].id, ins.operands[1].id
                if l_id in non_const_i64 and r_id in const_ints:
                    used_const_i64.add(r_id)
                elif r_id in non_const_i64 and l_id in const_ints:
                    used_const_i64.add(l_id)
            elif ins.opcode == "call" and ins.operands and isinstance(ins.operands[0], Literal):
                wanted_idxs = callee_params_map.get(ins.operands[0].value, ())
                for arg_idx, arg_op in enumerate(ins.operands[1:]):
                    if arg_idx in wanted_idxs and isinstance(arg_op, Value) and arg_op.id in const_ints:
                        used_const_i64.add(arg_op.id)
            elif ins.opcode == "set_field" and len(ins.operands) == 3:
                thing_op, field_lit, val_op = ins.operands
                if (isinstance(thing_op, Value) and is_thing_type(thing_op.type)
                        and isinstance(field_lit, Literal) and isinstance(val_op, Value)
                        and val_op.id in const_ints):
                    layout = layout_map.get(thing_kind_name(thing_op.type))
                    finfo = layout.field_map().get(field_lit.value) if layout is not None else None
                    if finfo is not None and finfo[3]:
                        used_const_i64.add(val_op.id)
            elif ins.opcode == "div" and ins.result is not None and ins.result.id in nonzero_divs:
                l_id, r_id = ins.operands[0].id, ins.operands[1].id
                if (l_id in non_const_i64 or l_id in const_ints) and (r_id in non_const_i64 or r_id in const_ints):
                    if l_id in const_ints:
                        used_const_i64.add(l_id)
                    if r_id in const_ints:
                        used_const_i64.add(r_id)
    final_i64 = non_const_i64 | used_const_i64
    return final_i64, verified, nonzero_divs


_NUM = "number"
_MONEY = "money"
_PERCENT = "percent"
_BOOL = "yes or no"
_TEXT = "text"
_SUPPORTED = {_NUM, _MONEY, _PERCENT, _BOOL, _TEXT}
_BINARY_NUM = {"add", "sub", "mul", "div", "mod"}
_COMPARE = {"eq", "ne", "lt", "le", "gt", "ge"}
_TERMINATORS = {"jump", "branch", "return"}
_EFFECTS = {"io", "may_fail"}


def _span(line, source):
    number = getattr(line, "number", 1) if line is not None else 1
    text = getattr(line, "text", "") if line is not None else ""
    start = getattr(line, "indent", 0) if line is not None else 0
    return Span(str(source), number, start, len(text))


def _literal_type(type_):
    return type_ if type_ in _SUPPORTED else None


def _function_id_for(prefix: str, name: str, used: set[str]) -> str:
    cleaned = "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in str(name).strip().lower()).strip("_") or "fn"
    base = f"{prefix}_{cleaned}"
    candidate = base
    suffix = 2
    while candidate in used or candidate == "main":
        candidate = f"{base}_{suffix}"
        suffix += 1
    used.add(candidate)
    return candidate


def _collect_call_sites(program, compiler) -> tuple[dict[int, list[tuple[object, object]]], dict[int, set[object]]]:
    from ..prover import SAbs, SAssign, SBin, SBool, SCall, SCmp, SCreate, SField, SIf, SLoop, SNeg, SNot, SRefinementCheck, SReturn, SSeq, SWorkout
    from ..compiler import SOutput

    call_sites: dict[int, list[tuple[object, object]]] = {}
    owner_lines: dict[int, set[object]] = {}
    visited: set[int] = set()

    def walk(node, owner_id: int | None):
        if node is None or id(node) in visited:
            return
        visited.add(id(node))
        nline = getattr(node, "line", None)
        if owner_id is not None and nline is not None:
            owner_lines.setdefault(owner_id, set()).add(id(nline))
        if isinstance(node, SCall):
            callee = getattr(node, "proc", None)
            if callee is not None:
                call_sites.setdefault(id(callee), []).append((owner_id, id(nline) if nline is not None else None))
            for a in getattr(node, "args", ()):
                walk(a, owner_id)
        elif isinstance(node, SWorkout):
            callee = getattr(node, "workout", None)
            if callee is not None:
                call_sites.setdefault(id(callee), []).append((owner_id, id(nline) if nline is not None else None))
            for a in getattr(node, "args", ()):
                walk(a, owner_id)
        elif isinstance(node, SSeq):
            for st in node.steps:
                walk(st, owner_id)
        elif isinstance(node, SAssign):
            walk(node.expr, owner_id)
            if node.target_kind == "field":
                walk(node.target, owner_id)
        elif isinstance(node, SCreate):
            for _, fexpr in getattr(node, "fields", ()):
                walk(fexpr, owner_id)
        elif isinstance(node, SField):
            walk(node.target, owner_id)
        elif isinstance(node, SReturn):
            walk(node.expr, owner_id)
        elif isinstance(node, SRefinementCheck):
            walk(node.val_sym, owner_id)
        elif isinstance(node, SOutput):
            for e in getattr(node, "exprs", ()):
                walk(e, owner_id)
        elif isinstance(node, SIf):
            for cond, body in node.branches:
                walk(cond, owner_id)
                for st in body:
                    walk(st, owner_id)
            for st in node.else_steps:
                walk(st, owner_id)
        elif isinstance(node, SLoop):
            walk(node.count_expr, owner_id)
            walk(node.cond, owner_id)
            for st in node.body:
                walk(st, owner_id)
        elif isinstance(node, SBin):
            walk(node.left, owner_id)
            walk(node.right, owner_id)
        elif isinstance(node, SCmp):
            walk(node.left, owner_id)
            walk(node.right, owner_id)
        elif isinstance(node, SBool):
            for part in node.parts:
                walk(part, owner_id)
        elif isinstance(node, (SNeg, SAbs, SNot)):
            walk(node.inner, owner_id)

    for step in getattr(program, "steps", ()):
        walk(getattr(step, "sym", None), None)
    if compiler is not None:
        for _, obj in _collect_callable_graph(compiler):
            for st in getattr(obj, "sym_body", None) or ():
                walk(st, id(obj))
    return call_sites, owner_lines


def _verified_preconditions_by_callable(program, compiler, *, use_proof_facts: bool = True) -> dict[int, bool]:
    if (not use_proof_facts or compiler is None
            or getattr(compiler, "allow_assumptions", False)
            or getattr(compiler, "assumptions", None)
            or getattr(compiler, "unfinished", None)):
        return {}
    callables = _collect_callable_graph(compiler)
    with_pre = [obj for _, obj in callables if getattr(obj, "pre_clauses", ())]
    if not with_pre:
        return {}
    call_sites, owner_lines = _collect_call_sites(program, compiler)
    from ..prover import Verifier
    verifier = Verifier(compiler, check_rules=False)
    top_syms = tuple(getattr(step, "sym", None) for step in program.steps)
    pre_results = list(verifier.verify_program(top_syms))
    compiler_results = list(getattr(compiler, "proof_results", ()) or ())
    all_results = pre_results + compiler_results
    bad_lines = {
        id(res.line) for res in all_results
        if (res.status != "holds" or res.assumptions) and res.line is not None
    }
    has_global_bad = any(
        (res.status != "holds" or res.assumptions) and res.line is None
        for res in all_results
    )
    if has_global_bad:
        return {id(obj): False for obj in with_pre}
    verified_map: dict[int, bool] = {}
    for obj in with_pre:
        sites = call_sites.get(id(obj), [])
        if not sites:
            verified_map[id(obj)] = False
            continue
        ok = True
        for owner_id, cline_id in sites:
            if cline_id is None or cline_id in bad_lines:
                ok = False
                break
            if owner_id is not None and (owner_lines.get(owner_id, set()) & bad_lines):
                ok = False
                break
        verified_map[id(obj)] = ok
    return verified_map


def _prove_preconditions_for_program(program, compiler) -> bool:
    verified = _verified_preconditions_by_callable(program, compiler, use_proof_facts=True)
    return bool(verified) and all(verified.values())


def _extract_field_rule_interval(rule, kind_name: str, field_name: str, is_permanent: bool) -> _Interval | None:
    from ..prover import SBool, SCmp, SConst, SField, SNot, SVar

    sym = getattr(rule, "sym", None)
    if sym is None:
        return None
    line = getattr(rule, "line", None)
    lnum = getattr(line, "number", 1) if line is not None else 1
    ltext = getattr(rule, "text", "").strip() or (getattr(line, "text", "").strip() if line is not None else "")
    origin = "permanent_property" if is_permanent else "property_rule"
    prov = ((origin, lnum, ltext),)

    def extract(node, negated: bool) -> _Interval | None:
        if isinstance(node, SNot):
            return extract(node.inner, not negated)
        if isinstance(node, SBool):
            if (node.op == "and" and not negated) or (node.op == "or" and negated):
                merged: _Interval | None = None
                for part in node.parts:
                    sub = extract(part, negated)
                    if sub is not None:
                        merged = _interval_intersect(merged, sub)
                return merged
            return None
        if not isinstance(node, SCmp):
            return None
        op = node.op
        if negated:
            op = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}.get(op)
            if op is None:
                return None
        left, right = node.left, node.right
        if (isinstance(left, SField) and isinstance(left.target, SVar)
                and left.prop == field_name and isinstance(right, SConst)
                and not isinstance(right.value, bool) and isinstance(right.value, (int, Fraction))):
            bound = Fraction(right.value)
        elif (isinstance(right, SField) and isinstance(right.target, SVar)
                and right.prop == field_name and isinstance(left, SConst)
                and not isinstance(left.value, bool) and isinstance(left.value, (int, Fraction))):
            op = {"==": "==", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}[op]
            bound = Fraction(left.value)
        else:
            return None
        if op == "==":
            return _tighten_interval(_Interval(bound, True, bound, True, bound.denominator == 1, bound != 0, prov))
        if op == "!=":
            if bound == 0:
                return _Interval(None, True, None, True, False, True, prov)
            return None
        if op == ">=":
            return _tighten_interval(_Interval(bound, True, None, True, False, bound > 0, prov))
        if op == ">":
            return _tighten_interval(_Interval(bound, False, None, True, False, bound >= 0, prov))
        if op == "<=":
            return _tighten_interval(_Interval(None, True, bound, True, False, bound < 0, prov))
        if op == "<":
            return _tighten_interval(_Interval(None, True, bound, False, False, bound <= 0, prov))
        return None

    return extract(sym, False)


def _parents_of_ruled_kinds(kinds):
    """The kinds whose fields may also have to keep a subkind's rule."""
    found = set()
    for kind in kinds.values():
        if kind.rules or kind.history_rules:
            parent = kind.parent
            while parent is not None and parent not in found:
                found.add(parent)
                parent = kinds[parent].parent
    return found


def _collect_kind_layouts_and_rules(
    program,
    compiler,
    *,
    use_proof_facts: bool = True,
    trust_program_rules: bool = True,
) -> tuple[dict[str, KindLayout], dict[str, dict[str, _Interval]], dict[str, list], set[int]]:
    if compiler is None:
        return {}, {}, {}, set()
    from ..prover import SCall, SCreate, SNoop
    kinds_dict = getattr(compiler, "kinds", None) or {}
    rule_line_ids: set[int] = set()
    rule_order_by_kind: dict[str, list] = {}
    rule_lines_by_kind: dict[str, set[int]] = {}
    for kname, K in kinds_dict.items():
        if kname.startswith("\0"):
            continue
        rules = list(getattr(K, "rules", ()) or ())
        rule_order_by_kind[kname] = rules
        for r in rules:
            rline = getattr(r, "line", None)
            if rline is not None:
                rule_line_ids.add(id(rline))
                rule_lines_by_kind.setdefault(kname, set()).add(id(rline))

    first_use_idx: dict[str, int] = {}
    rule_step_idx: dict[int, int] = {}
    for idx, step in enumerate(getattr(program, "steps", ())):
        sline = getattr(step, "line", None)
        sym = getattr(step, "sym", None)
        if sline is not None and id(sline) in rule_line_ids and isinstance(sym, SNoop):
            rule_step_idx[id(sline)] = idx
        if isinstance(sym, SCreate) and sym.kind not in first_use_idx:
            first_use_idx[sym.kind] = idx
        elif isinstance(sym, SCall):
            for p in getattr(getattr(sym, "proc", None), "params", ()):
                if p.type in kinds_dict and p.type not in first_use_idx:
                    first_use_idx[p.type] = idx

    temp_lowerer = _Lowerer("<kinds>", compiler=compiler, use_proof_facts=use_proof_facts)
    ruled_parents = _parents_of_ruled_kinds(kinds_dict)
    layouts: dict[str, KindLayout] = {}
    field_rule_intervals: dict[str, dict[str, _Interval]] = {}
    kind_active_rules: dict[str, list] = {}
    for kname, K in kinds_dict.items():
        if kname.startswith("\0") or getattr(K, "parent", None) is not None or getattr(K, "is_record", False):
            continue
        if getattr(K, "history_rules", ()) or getattr(K, "props", None) or kname in ruled_parents:
            continue
        perm = set(getattr(K, "permanent_fields", ()) or ())
        if not perm:
            continue
        fields_spec = []
        supported_kind = True
        for fname, ftype in getattr(K, "fields", {}).items():
            resolved, ref_iv = temp_lowerer._resolve_numeric_refinement(ftype)
            if resolved not in {_NUM, _BOOL, _PERCENT}:
                supported_kind = False
                break
            field_is_i64 = bool(
                use_proof_facts and trust_program_rules
                and resolved == _NUM and ref_iv is not None and _interval_fits_i64(ref_iv)
            )
            fields_spec.append((fname, resolved, fname in perm, field_is_i64))
        if not supported_kind or not fields_spec:
            continue
        layouts[kname] = KindLayout(kname, tuple(fields_spec))
        rules = rule_order_by_kind.get(kname, [])
        kind_active_rules[kname] = rules
        if not use_proof_facts or not trust_program_rules:
            continue
        first_idx = first_use_idx.get(kname, 10**9)
        fmap: dict[str, _Interval] = {}
        for fname, ftype in getattr(K, "fields", {}).items():
            resolved, ref_iv = temp_lowerer._resolve_numeric_refinement(ftype)
            if resolved != _NUM:
                continue
            merged = ref_iv
            for r in rules:
                rline = getattr(r, "line", None)
                ridx = rule_step_idx.get(id(rline), -1) if rline is not None else -1
                if ridx > first_idx:
                    continue
                riv = _extract_field_rule_interval(r, kname, fname, fname in perm)
                if riv is not None:
                    merged = _interval_intersect(merged, riv)
            if merged is not None and merged.provenance:
                fmap[fname] = merged
        if fmap:
            field_rule_intervals[kname] = fmap
    active_rule_line_ids = {
        lid for kname in layouts for lid in rule_lines_by_kind.get(kname, ())
    }
    return layouts, field_rule_intervals, kind_active_rules, active_rule_line_ids


def _compute_function_attributes(
    compiler,
    callable_obj,
    effects: set[str],
    *,
    is_workout: bool = False,
    contract=None,
    has_unproved_while: bool = False,
    reads_things: bool = False,
    writes_things: bool = False,
    use_proof_facts: bool = True,
) -> tuple[str, ...]:
    if not use_proof_facts:
        return ()
    if (compiler is not None and (getattr(compiler, "allow_assumptions", False)
            or getattr(compiler, "assumptions", None)
            or getattr(compiler, "unfinished", None))):
        return ()
    attrs: list[str] = []
    never_fails_proved = bool(
        (contract is not None and getattr(contract, "never_fails", False))
        or getattr(callable_obj, "never_fails_line", None) is not None
    )
    if never_fails_proved and "may_fail" not in effects and "io" not in effects:
        attrs.append("nounwind")
        if not has_unproved_while:
            attrs.append("willreturn")
    has_external = bool(getattr(callable_obj, "actual_effects", None))
    no_io = "io" not in effects and not has_external
    changes_nothing = bool(
        not writes_things and (
            (contract is not None and not getattr(contract, "changes_only", ()) and not getattr(contract, "allowed_effects", frozenset()))
            or (getattr(callable_obj, "changes_line", None) is not None and not getattr(callable_obj, "changes_only", None))
            or (is_workout and not getattr(callable_obj, "written_fields_set", None) and not getattr(callable_obj, "written_globals_set", None))
        )
    )
    param_names = {getattr(p, "name", None) for p in getattr(callable_obj, "params", ())}
    non_param_reads = set(getattr(callable_obj, "read_sources", None) or ()) - param_names
    reads_nothing = (
        not reads_things
        and not non_param_reads
        and not getattr(callable_obj, "result_field_deps", None)
        and not getattr(callable_obj, "result_global_deps", None)
    )
    if no_io and changes_nothing:
        if reads_nothing:
            attrs.append("memory(none)")
        else:
            attrs.append("memory(read)")
    return tuple(attrs)


def _lower_single_callable(
    callable_obj,
    *,
    fn_id: str,
    fn_name: str,
    source: str,
    compiler,
    preconditions_verified: bool,
    fold_constants: bool,
    callee_map: dict[int, Function],
    callee_return_intervals: dict[str, _Interval],
    is_workout: bool = False,
    contract=None,
    use_proof_facts: bool = True,
    kind_layouts: Mapping[str, KindLayout] | None = None,
    kind_rule_intervals: Mapping[str, Mapping[str, _Interval]] | None = None,
    kind_active_rules: Mapping[str, list] | None = None,
    preconditions_by_callable: Mapping[int, bool] | None = None,
    emit_runtime_pre_check: bool = False,
    problems: _ProblemTable | None = None,
    callable_errors: Mapping[int, Exception] | None = None,
) -> tuple[Function, _Interval | None]:
    params_meta = getattr(callable_obj, "params", ())
    line = getattr(callable_obj, "line", None)
    span = _span(line, source)
    layouts = dict(kind_layouts or {})
    emitter = _Lowerer(
        source, (), (), 0, fold_constants,
        compiler=compiler,
        preconditions_verified=preconditions_verified,
        callee_map=callee_map,
        callee_return_intervals=callee_return_intervals,
        use_proof_facts=use_proof_facts,
        kind_layouts=layouts,
        kind_rule_intervals=kind_rule_intervals,
        kind_active_rules=kind_active_rules,
        preconditions_by_callable=preconditions_by_callable,
        problems=problems,
        callable_errors=callable_errors,
    )
    emitter.current_line = line
    raw_ret = getattr(callable_obj, "type", None) if is_workout else getattr(callable_obj, "return_type", None)
    if raw_ret is None:
        resolved_ret = "nothing"
    else:
        resolved_ret, _ = emitter._resolve_numeric_refinement(raw_ret)
        if resolved_ret not in _SUPPORTED:
            raise UnsupportedSemanticsError(f"Unsupported callable return type {raw_ret!r} for {fn_name!r}.")
    emitter.return_type = resolved_ret
    ir_params: list[Value] = []
    param_slots: set[str] = set()
    thing_params: dict[str, str] = {}
    for index, param in enumerate(params_meta):
        if param.type in layouts:
            resolved_type = f"thing:{param.type}"
            ref_iv = None
            thing_params[param.name] = f"p{index}"
        else:
            resolved_type, ref_iv = emitter._resolve_numeric_refinement(param.type)
            if resolved_type not in _SUPPORTED:
                raise UnsupportedSemanticsError(f"Unsupported parameter type {param.type!r} in {fn_name!r}.")
        pval = Value(f"p{index}", resolved_type)
        ir_params.append(pval)
        emitter.param_ids.add(pval.id)
        emitter.values[param.name] = pval
        param_slots.add(param.name)
        if resolved_type == _NUM:
            if use_proof_facts and ref_iv is not None:
                emitter.intervals[pval.id] = ref_iv
                emitter.slot_intervals[param.name] = ref_iv
            elif not use_proof_facts and ref_iv is not None and ref_iv.whole:
                w_iv = _Interval(None, True, None, True, True, False, ())
                emitter.intervals[pval.id] = w_iv
                emitter.slot_intervals[param.name] = w_iv
            if param.type in emitter.refinements:
                emitter.slot_refinements[param.name] = param.type
    pre_clauses = getattr(callable_obj, "pre_clauses", ())
    if use_proof_facts and preconditions_verified and pre_clauses:
        for clause_sym, clause_line in pre_clauses:
            lnum = getattr(clause_line, "number", 1) if clause_line is not None else 1
            ltext = getattr(clause_line, "text", "").strip() if clause_line is not None else ""
            extracted = _extract_cond_intervals(clause_sym, "verb_requires", lnum, ltext)
            for slot, iv in extracted.items():
                if slot in param_slots:
                    emitter._constrain_slot(slot, iv)
    elif emit_runtime_pre_check and pre_clauses:
        owner_label = f"the {fn_name}" if is_workout else fn_name
        for clause_sym, clause_line in pre_clauses:
            cspan = _span(clause_line, source) if clause_line is not None else span
            raw_text = getattr(clause_line, "text", "").strip().rstrip(".") if clause_line is not None else ""
            cleaned = raw_text
            for prefix in ("This verb works only when ", "This value works only when ", "this verb works only when ", "this value works only when "):
                if cleaned.startswith(prefix):
                    cleaned = cleaned[len(prefix):]
                    break
            cond_val = emitter.expression(clause_sym, cspan)
            ok_id = emitter.new_block_id()
            fail_id = emitter.new_block_id()
            emitter.finish(Instruction("branch", None, (cond_val, Literal("block", ok_id), Literal("block", fail_id)), cspan))
            emitter.start(fail_id)
            emitter.emit_fail_message(
                f'"{owner_label}" works only when {cleaned}.',
                cspan,
                line=clause_line or line,
                teach="rule_broken",
            )
            emitter.jump_to(ok_id, cspan)
            emitter.start(ok_id)
    param_intervals: list[tuple[str, dict]] = []
    if use_proof_facts:
        for param, pval in zip(params_meta, ir_params):
            if pval.type == _NUM:
                piv = emitter.slot_intervals.get(param.name) or emitter.intervals.get(pval.id)
                if piv is not None and piv.provenance and (_interval_fits_i64(piv) or piv.nonzero):
                    param_intervals.append((pval.id, _build_interval_fact(pval.id, piv, (), {})))

    sym_body = getattr(callable_obj, "sym_body", None)
    if sym_body:
        emitter.lower_children(sym_body, span)
        if not emitter.block_terminated:
            if resolved_ret != "nothing":
                raise UnsupportedSemanticsError(f"{'Workout' if is_workout else 'Verb'} {fn_name!r} reaches end without returning a value.")
            emitter.finish(Instruction("return", None, (), span))
            emitter.block_terminated = True
    else:
        raise UnsupportedSemanticsError(f"{'Workout' if is_workout else 'Verb'} {fn_name!r} has no symbolic body.")

    written_thing_params = {
        ins.operands[0].id
        for blk in emitter.blocks
        for ins in blk.instructions
        if ins.opcode == "set_field" and ins.operands and isinstance(ins.operands[0], Value)
    }
    reads_things = any(
        ins.opcode == "get_field"
        for blk in emitter.blocks
        for ins in blk.instructions
    )
    writes_things = any(
        ins.opcode == "set_field"
        for blk in emitter.blocks
        for ins in blk.instructions
    )
    param_attrs_list: list[tuple[str, tuple[str, ...]]] = []
    if use_proof_facts:
        for pval in ir_params:
            if is_thing_type(pval.type):
                pattrs = ["nonnull"]
                if pval.id not in written_thing_params:
                    pattrs.insert(0, "readonly")
                param_attrs_list.append((pval.id, tuple(pattrs)))

    attrs = _compute_function_attributes(
        compiler,
        callable_obj,
        emitter.effects,
        is_workout=is_workout,
        contract=contract,
        has_unproved_while=emitter.has_unproved_while,
        reads_things=reads_things,
        writes_things=writes_things,
        use_proof_facts=use_proof_facts,
    )
    fn = Function(
        fn_id,
        fn_name,
        tuple(ir_params),
        resolved_ret,
        tuple(emitter.blocks),
        tuple(sorted(emitter.effects)),
        span,
        attributes=attrs,
        param_intervals=tuple(param_intervals),
        param_attrs=tuple(param_attrs_list),
    )
    ret_iv = _interval_join(emitter.return_intervals) if resolved_ret == _NUM and emitter.return_intervals else None
    return fn, ret_iv


def _body_has_return(steps) -> bool:
    from ..prover import SIf, SLoop, SReturn, SSeq

    for st in steps or ():
        if isinstance(st, SReturn):
            return True
        if isinstance(st, SSeq) and _body_has_return(st.steps):
            return True
        if isinstance(st, SIf):
            if any(_body_has_return(b) for _, b in st.branches) or _body_has_return(st.else_steps):
                return True
        if isinstance(st, SLoop) and _body_has_return(st.body):
            return True
    return False


def _collect_callable_graph(compiler):
    procs_obj = getattr(compiler, "procs", None)
    workouts_obj = getattr(compiler, "workouts", None)
    proc_items = list(procs_obj.values()) if hasattr(procs_obj, "values") else list(procs_obj or ())
    workout_items = list(workouts_obj.values()) if hasattr(workouts_obj, "values") else list(workouts_obj or ())
    ordered = []
    seen = set()
    for p in proc_items:
        for shape in getattr(p, "shapes", (p,)):
            if id(shape) not in seen and getattr(shape, "sym_body", None):
                seen.add(id(shape))
                ordered.append((False, shape))
    for w in workout_items:
        if id(w) not in seen and getattr(w, "sym_body", None):
            seen.add(id(w))
            ordered.append((True, w))
    return ordered


def _callable_deps(is_workout: bool, obj) -> set[int]:
    from ..prover import SCall, SIf, SLoop, SReturn, SSeq, SWorkout, SAssign, SBin, SBool, SCmp, SNeg, SAbs, SNot, SRefinementCheck
    deps: set[int] = set()
    visited: set[int] = set()

    def walk(node):
        if node is None or id(node) in visited:
            return
        visited.add(id(node))
        if isinstance(node, SCall):
            if getattr(node, "proc", None) is not None:
                deps.add(id(node.proc))
            for a in getattr(node, "args", ()):
                walk(a)
        elif isinstance(node, SWorkout):
            if getattr(node, "workout", None) is not None:
                deps.add(id(node.workout))
            for a in getattr(node, "args", ()):
                walk(a)
        elif isinstance(node, SSeq):
            for st in node.steps:
                walk(st)
        elif isinstance(node, SAssign):
            walk(node.expr)
        elif isinstance(node, SReturn):
            walk(node.expr)
        elif isinstance(node, SRefinementCheck):
            walk(node.val_sym)
        elif isinstance(node, SIf):
            for cond, body in node.branches:
                walk(cond)
                for st in body:
                    walk(st)
            for st in node.else_steps:
                walk(st)
        elif isinstance(node, SLoop):
            walk(node.count_expr)
            walk(node.cond)
            for st in node.body:
                walk(st)
        elif isinstance(node, SBin):
            walk(node.left)
            walk(node.right)
        elif isinstance(node, SCmp):
            walk(node.left)
            walk(node.right)
        elif isinstance(node, SBool):
            for part in node.parts:
                walk(part)
        elif isinstance(node, (SNeg, SAbs, SNot)):
            walk(node.inner)

    for st in getattr(obj, "sym_body", None) or ():
        walk(st)
    return deps


def _topo_sort_callables(items):
    by_id = {id(obj): (is_w, obj) for is_w, obj in items}
    deps = {cid: (_callable_deps(is_w, obj) & set(by_id)) for cid, (is_w, obj) in by_id.items()}
    result = []
    temp = set()
    perm = set()
    cyclic = set()

    def visit(cid):
        if cid in perm or cid in cyclic:
            return
        if cid in temp:
            cyclic.add(cid)
            return
        temp.add(cid)
        for dep in deps.get(cid, ()):
            visit(dep)
        temp.discard(cid)
        if cid not in cyclic:
            perm.add(cid)
            result.append(by_id[cid])

    for cid in by_id:
        visit(cid)
    return result


def lower_program(
    program,
    *,
    source_name=None,
    parallel_workers=0,
    fold_constants=False,
    emit_functions=False,
    use_proof_facts=True,
):
    if isinstance(parallel_workers, bool) or not isinstance(parallel_workers, int) or parallel_workers < 0 or parallel_workers > 64:
        raise ValueError("parallel_workers must be a whole number from 0 through 64.")
    source = source_name
    if source is None:
        main = getattr(getattr(program, "compiler", None), "main", None)
        source = getattr(main, "path", None) or getattr(main, "name", None) or "<memory>"
    source = str(source)
    module_name = PurePath(source).stem if source not in ("<memory>", "") else "program"
    from ..prover import SPromise
    promise_steps = {
        index: step.sym
        for index, step in enumerate(program.steps)
        if isinstance(getattr(step, "sym", None), SPromise)
    }
    if promise_steps and use_proof_facts:
        from .._proof_facts import export_verified_facts
        facts = export_verified_facts(program)
    else:
        facts = ()
    compiler = getattr(program, "compiler", None)
    pre_by_callable = _verified_preconditions_by_callable(program, compiler, use_proof_facts=use_proof_facts)
    preconditions_verified = bool(pre_by_callable) and all(pre_by_callable.values())
    kind_layouts, kind_rule_intervals, kind_active_rules, rule_line_ids = _collect_kind_layouts_and_rules(
        program, compiler, use_proof_facts=use_proof_facts, trust_program_rules=True
    )
    callee_map: dict[int, Function] = {}
    callee_return_intervals: dict[str, _Interval] = {}
    callable_errors: dict[int, Exception] = {}
    extra_functions: list[Function] = []
    problems = _ProblemTable(source)
    if compiler is not None:
        callables = _topo_sort_callables(_collect_callable_graph(compiler))
        used_ids: set[str] = set()
        for is_w, obj in callables:
            needs_separate = bool(emit_functions)
            if not needs_separate:
                if not is_w and (getattr(obj, "return_type", None) is not None or _body_has_return(getattr(obj, "sym_body", ()))):
                    needs_separate = True
                elif is_w and len(getattr(obj, "sym_body", ()) or ()) > 1:
                    needs_separate = True
                elif any(p.type in kind_layouts for p in getattr(obj, "params", ())):
                    needs_separate = True
            if not needs_separate:
                continue
            name = obj.name if is_w else obj.verb
            fn_id = _function_id_for("workout" if is_w else "verb", name, used_ids)
            fn_pre_ok = bool(pre_by_callable.get(id(obj), False))
            try:
                fn, ret_iv = _lower_single_callable(
                    obj,
                    fn_id=fn_id,
                    fn_name=name,
                    source=source,
                    compiler=compiler,
                    preconditions_verified=fn_pre_ok,
                    fold_constants=fold_constants,
                    callee_map=callee_map,
                    callee_return_intervals=callee_return_intervals,
                    is_workout=is_w,
                    use_proof_facts=use_proof_facts,
                    kind_layouts=kind_layouts,
                    kind_rule_intervals=kind_rule_intervals,
                    kind_active_rules=kind_active_rules,
                    preconditions_by_callable=pre_by_callable,
                    emit_runtime_pre_check=False,
                    problems=problems,
                    callable_errors=callable_errors,
                )
            except UnsupportedSemanticsError as err:
                callable_errors[id(obj)] = err
                continue
            callee_map[id(obj)] = fn
            if ret_iv is not None:
                callee_return_intervals[fn.id] = ret_iv
            extra_functions.append(fn)
    emitter = _Lowerer(
        source, promise_steps, facts, parallel_workers, fold_constants,
        compiler=compiler, preconditions_verified=preconditions_verified,
        callee_map=callee_map, callee_return_intervals=callee_return_intervals,
        use_proof_facts=use_proof_facts,
        kind_layouts=kind_layouts,
        kind_rule_intervals=kind_rule_intervals,
        kind_active_rules=kind_active_rules,
        rule_line_ids=rule_line_ids,
        preconditions_by_callable=pre_by_callable,
        problems=problems,
        callable_errors=callable_errors,
    )
    emitter.lower_steps(program.steps)
    span = emitter.spans[0] if emitter.spans else Span(source, 1, 0, 0)
    if not emitter.block_terminated:
        emitter.finish(Instruction("return", None, (), span))
    main_fn = Function("main", "main", (), "nothing", tuple(emitter.blocks), tuple(sorted(emitter.effects)), span)
    all_fns = (*extra_functions, main_fn)
    used_kinds = {
        thing_kind_name(v.type)
        for fn in all_fns
        for v in (
            *fn.params,
            *(ins.result for blk in fn.blocks for ins in blk.instructions if ins.result is not None),
        )
        if is_thing_type(v.type)
    }
    module_kinds = tuple(kind_layouts[k] for k in sorted(used_kinds) if k in kind_layouts)
    problem_lines, problem_teachings = problems.snapshot()
    module = Module(
        module_name,
        all_fns,
        kinds=module_kinds,
        problem_lines=problem_lines,
        problem_teachings=problem_teachings,
    )
    verify_module(module)
    return module


def lower_callable_target(
    program,
    target_name: str,
    *,
    source_name: str | None = None,
    fold_constants: bool = False,
    use_proof_facts: bool = True,
    caller_checked_preconditions: bool = False,
) -> tuple[Module, str]:
    compiler = getattr(program, "compiler", None)
    if compiler is None:
        raise UnsupportedSemanticsError("Compiled program has no compiler metadata.")
    source = source_name or getattr(getattr(compiler, "main", None), "path", None) or getattr(getattr(compiler, "main", None), "name", None) or "<callable>"
    source = str(source)
    key = " ".join(target_name.strip().lower().split())
    proc = compiler.procs.get(key) if hasattr(compiler, "procs") else None
    workout = compiler.workouts.get(key) if hasattr(compiler, "workouts") else None
    if proc is not None:
        shapes = getattr(proc, "shapes", (proc,))
        if len(shapes) != 1:
            raise UnsupportedSemanticsError(f"Verb {target_name!r} has multiple overloaded shapes.")
        target_is_workout = False
        target_obj = shapes[0]
    elif workout is not None:
        target_is_workout = True
        target_obj = workout
    else:
        raise UnsupportedSemanticsError(f"No verb or worked-out value named {target_name!r} was found.")
    pre_by_callable = _verified_preconditions_by_callable(program, compiler, use_proof_facts=use_proof_facts)
    kind_layouts, kind_rule_intervals, kind_active_rules, _ = _collect_kind_layouts_and_rules(
        program, compiler, use_proof_facts=use_proof_facts, trust_program_rules=caller_checked_preconditions
    )
    callee_map: dict[int, Function] = {}
    callee_return_intervals: dict[str, _Interval] = {}
    callable_errors: dict[int, Exception] = {}
    functions: list[Function] = []
    used_ids: set[str] = set()
    problems = _ProblemTable(source)
    entry_id = None
    for is_w, obj in _topo_sort_callables(_collect_callable_graph(compiler)):
        name = obj.name if is_w else obj.verb
        is_target = id(obj) == id(target_obj)
        fn_id = _function_id_for("workout" if is_w else "verb", name, used_ids)
        if is_target:
            fn_pre_ok = bool(use_proof_facts and caller_checked_preconditions)
        else:
            fn_pre_ok = bool(pre_by_callable.get(id(obj), False))
        try:
            fn, ret_iv = _lower_single_callable(
                obj,
                fn_id=fn_id,
                fn_name=name,
                source=source,
                compiler=compiler,
                preconditions_verified=fn_pre_ok,
                fold_constants=fold_constants,
                callee_map=callee_map,
                callee_return_intervals=callee_return_intervals,
                is_workout=is_w,
                use_proof_facts=use_proof_facts,
                kind_layouts=kind_layouts,
                kind_rule_intervals=kind_rule_intervals,
                kind_active_rules=kind_active_rules,
                preconditions_by_callable=pre_by_callable,
                emit_runtime_pre_check=(is_target and not fn_pre_ok),
                problems=problems,
                callable_errors=callable_errors,
            )
        except UnsupportedSemanticsError as err:
            if is_target:
                raise
            callable_errors[id(obj)] = err
            continue
        callee_map[id(obj)] = fn
        if ret_iv is not None:
            callee_return_intervals[fn.id] = ret_iv
        functions.append(fn)
        if is_target:
            entry_id = fn.id
    if entry_id is None:
        raise UnsupportedSemanticsError(f"Callable {target_name!r} could not be lowered to native ES-IR.")
    module_name = PurePath(source).stem if source not in ("<callable>", "") else "callable"
    used_kinds = {
        thing_kind_name(v.type)
        for fn in functions
        for v in (
            *fn.params,
            *(ins.result for blk in fn.blocks for ins in blk.instructions if ins.result is not None),
        )
        if is_thing_type(v.type)
    }
    module_kinds = tuple(kind_layouts[k] for k in sorted(used_kinds) if k in kind_layouts)
    problem_lines, problem_teachings = problems.snapshot()
    module = Module(
        module_name,
        tuple(functions),
        kinds=module_kinds,
        problem_lines=problem_lines,
        problem_teachings=problem_teachings,
    )
    verify_module(module)
    return module, entry_id


@dataclass(frozen=True)
class StepBudgetInfo:
    min_steps: int | None
    max_steps: int | None
    has_loop: bool
    exact_formula: tuple[int, tuple[tuple[int, int], ...]] | None = None


def _combine_linear_formulas(a, b):
    if a is None or b is None:
        return None
    base = a[0] + b[0]
    terms: dict[int, int] = {}
    for idx, coeff in a[1]:
        terms[idx] = terms.get(idx, 0) + coeff
    for idx, coeff in b[1]:
        terms[idx] = terms.get(idx, 0) + coeff
    items = tuple((idx, coeff) for idx, coeff in sorted(terms.items()) if coeff != 0)
    return (base, items)


def _scale_linear_formula(factor: int, formula):
    if formula is None:
        return None
    return (formula[0] * factor, tuple((idx, coeff * factor) for idx, coeff in formula[1] if coeff * factor != 0))


def analyze_callable_steps(
    compiler,
    target_obj,
    param_intervals_by_name: Mapping[str, _Interval] | None = None,
    live_helper_ids: Iterable[str] = (),
) -> StepBudgetInfo:
    from ..prover import SAbs, SAssign, SBin, SBool, SCall, SCmp, SConst, SIf, SLoop, SNeg, SNot, SRefinementCheck, SReturn, SSeq, SVar, SWorkout

    params = getattr(target_obj, "params", ())
    param_index_by_name = {p.name: idx for idx, p in enumerate(params)}
    intervals = dict(param_intervals_by_name or {})
    live_helpers = frozenset(str(h).strip().lower() for h in live_helper_ids)
    visiting: set[int] = set()

    def collect_assigned(stmts) -> set[str]:
        written: set[str] = set()
        for st in stmts or ():
            if isinstance(st, SAssign) and isinstance(st.target, str):
                written.add(st.target)
            elif isinstance(st, SSeq):
                written.update(collect_assigned(st.steps))
            elif isinstance(st, SCall):
                dest = _call_target_slot(st)
                if dest is not None:
                    written.add(dest)
            elif isinstance(st, SIf):
                for _, b in st.branches:
                    written.update(collect_assigned(b))
                written.update(collect_assigned(st.else_steps))
            elif isinstance(st, SLoop):
                written.update(collect_assigned(st.body))
        return written

    mutated_vars = collect_assigned(getattr(target_obj, "sym_body", None) or ())

    def expr_steps(node) -> tuple[int | None, int | None, bool, tuple | None]:
        if node is None:
            return 0, 0, False, (0, ())
        if isinstance(node, SWorkout):
            w = getattr(node, "workout", None)
            if w is None or id(w) in visiting or not getattr(w, "sym_body", None):
                return None, None, False, None
            arg_min, arg_max, arg_loop, arg_form = 0, 0, False, (0, ())
            for arg in getattr(node, "args", ()):
                mn, mx, lp, fm = expr_steps(arg)
                if mn is None or mx is None:
                    return None, None, arg_loop or lp, None
                arg_min += mn
                arg_max += mx
                arg_loop = arg_loop or lp
                arg_form = _combine_linear_formulas(arg_form, fm)
            visiting.add(id(w))
            try:
                sub = analyze_callable_steps(compiler, w, {}, live_helper_ids=live_helpers)
            finally:
                visiting.discard(id(w))
            if sub.min_steps is None or sub.max_steps is None:
                return None, None, arg_loop or sub.has_loop, None
            sub_form = (sub.min_steps, ()) if sub.min_steps == sub.max_steps else None
            return (
                arg_min + sub.min_steps,
                arg_max + sub.max_steps,
                arg_loop or sub.has_loop,
                _combine_linear_formulas(arg_form, sub_form),
            )
        if isinstance(node, SBin):
            lmn, lmx, llp, lfm = expr_steps(node.left)
            rmn, rmx, rlp, rfm = expr_steps(node.right)
            if lmn is None or rmn is None:
                return None, None, llp or rlp, None
            return lmn + rmn, lmx + rmx, llp or rlp, _combine_linear_formulas(lfm, rfm)
        if isinstance(node, SCmp):
            lmn, lmx, llp, lfm = expr_steps(node.left)
            rmn, rmx, rlp, rfm = expr_steps(node.right)
            if lmn is None or rmn is None:
                return None, None, llp or rlp, None
            return lmn + rmn, lmx + rmx, llp or rlp, _combine_linear_formulas(lfm, rfm)
        if isinstance(node, SBool):
            tmn, tmx, tlp, tfm = 0, 0, False, (0, ())
            for part in node.parts:
                mn, mx, lp, fm = expr_steps(part)
                if mn is None:
                    return None, None, tlp or lp, None
                tmn += mn
                tmx += mx
                tlp = tlp or lp
                tfm = _combine_linear_formulas(tfm, fm)
            return tmn, tmx, tlp, tfm
        if isinstance(node, (SNeg, SAbs, SNot)):
            return expr_steps(node.inner)
        return 0, 0, False, (0, ())

    def seq_steps(steps) -> tuple[int | None, int | None, bool, tuple | None, bool]:
        if not steps:
            return 0, 0, False, (0, ()), False
        first = steps[0]
        rest = steps[1:]
        if isinstance(first, SReturn):
            emn, emx, elp, efm = expr_steps(getattr(first, "expr", None))
            if emn is None:
                return None, None, elp, None, True
            return 1 + emn, 1 + emx, elp, _combine_linear_formulas((1, ()), efm), True
        if isinstance(first, SSeq):
            emn, emx, elp, efm = 0, 0, False, (0, ())
            for sub in first.steps:
                if isinstance(sub, SAssign):
                    smn, smx, slp, sfm = expr_steps(sub.expr)
                elif isinstance(sub, SRefinementCheck):
                    smn, smx, slp, sfm = expr_steps(sub.val_sym)
                else:
                    return None, None, True, None, False
                if smn is None:
                    return None, None, elp or slp, None, False
                emn += smn
                emx += smx
                elp = elp or slp
                efm = _combine_linear_formulas(efm, sfm)
            tmn, tmx, tlp, tfm, tret = seq_steps(rest)
            if tmn is None:
                return None, None, elp or tlp, None, tret
            return (
                1 + emn + tmn,
                1 + emx + tmx,
                elp or tlp,
                _combine_linear_formulas(_combine_linear_formulas((1, ()), efm), tfm),
                tret,
            )
        if isinstance(first, SAssign):
            emn, emx, elp, efm = expr_steps(first.expr)
            if emn is None:
                return None, None, elp, None, False
            tmn, tmx, tlp, tfm, tret = seq_steps(rest)
            if tmn is None:
                return None, None, elp or tlp, None, tret
            return (
                1 + emn + tmn,
                1 + emx + tmx,
                elp or tlp,
                _combine_linear_formulas(_combine_linear_formulas((1, ()), efm), tfm),
                tret,
            )
        if isinstance(first, SCall):
            callee = getattr(first, "proc", None)
            if callee is None or id(callee) in visiting or not getattr(callee, "sym_body", None):
                return None, None, False, None, False
            amn, amx, alp, afm = 0, 0, False, (0, ())
            for arg in getattr(first, "args", ()):
                mn, mx, lp, fm = expr_steps(arg)
                if mn is None:
                    return None, None, alp or lp, None, False
                amn += mn
                amx += mx
                alp = alp or lp
                afm = _combine_linear_formulas(afm, fm)
            visiting.add(id(callee))
            try:
                sub = analyze_callable_steps(compiler, callee, {}, live_helper_ids=live_helpers)
            finally:
                visiting.discard(id(callee))
            if sub.min_steps is None or sub.max_steps is None:
                return None, None, alp or sub.has_loop, None, False
            live_overhead = 1 if getattr(callee, "verb", "").strip().lower() in live_helpers else 0
            sub_form = (sub.min_steps + live_overhead, ()) if sub.min_steps == sub.max_steps else None
            tmn, tmx, tlp, tfm, tret = seq_steps(rest)
            if tmn is None:
                return None, None, alp or sub.has_loop or tlp, None, tret
            step_fm = _combine_linear_formulas(_combine_linear_formulas((1, ()), afm), sub_form)
            return (
                1 + amn + sub.min_steps + live_overhead + tmn,
                1 + amx + sub.max_steps + live_overhead + tmx,
                alp or sub.has_loop or tlp,
                _combine_linear_formulas(step_fm, tfm),
                tret,
            )
        if isinstance(first, SIf):
            tmn, tmx, tlp, tfm, tret = seq_steps(rest)
            paths = []
            cond_min, cond_max, cond_loop, cond_form = 0, 0, False, (0, ())
            any_loop = tlp
            all_ret = True
            for cond, body in first.branches:
                cmn, cmx, clp, cfm = expr_steps(cond)
                if cmn is None:
                    return None, None, True, None, False
                cond_min += cmn
                cond_max += cmx
                cond_loop = cond_loop or clp
                cond_form = _combine_linear_formulas(cond_form, cfm)
                bmn, bmx, blp, bfm, bret = seq_steps(body)
                any_loop = any_loop or cond_loop or blp
                if bmn is None:
                    return None, None, any_loop, None, False
                if bret:
                    paths.append((
                        1 + cond_min + bmn,
                        1 + cond_max + bmx,
                        _combine_linear_formulas(_combine_linear_formulas((1, ()), cond_form), bfm),
                    ))
                else:
                    all_ret = False
                    if tmn is None:
                        return None, None, any_loop, None, False
                    paths.append((
                        1 + cond_min + bmn + tmn,
                        1 + cond_max + bmx + tmx,
                        _combine_linear_formulas(
                            _combine_linear_formulas(_combine_linear_formulas((1, ()), cond_form), bfm),
                            tfm,
                        ),
                    ))
            emn, emx, elp, efm, eret = seq_steps(first.else_steps)
            any_loop = any_loop or cond_loop or elp
            if emn is None:
                return None, None, any_loop, None, False
            if eret:
                paths.append((
                    1 + cond_min + emn,
                    1 + cond_max + emx,
                    _combine_linear_formulas(_combine_linear_formulas((1, ()), cond_form), efm),
                ))
            else:
                all_ret = False
                if tmn is None:
                    return None, None, any_loop, None, False
                paths.append((
                    1 + cond_min + emn + tmn,
                    1 + cond_max + emx + tmx,
                    _combine_linear_formulas(
                        _combine_linear_formulas(_combine_linear_formulas((1, ()), cond_form), efm),
                        tfm,
                    ),
                ))
            first_fm = paths[0][2]
            exact_fm = first_fm if (first_fm is not None and all(p[2] == first_fm for p in paths)) else None
            return (
                min(p[0] for p in paths),
                max(p[1] for p in paths),
                any_loop,
                exact_fm,
                all_ret or tret,
            )
        if isinstance(first, SLoop):
            if first.kind != "repeat" or first.count_expr is None:
                return None, None, True, None, False
            bmn, bmx, blp, bfm, bret = seq_steps(first.body)
            if bmn is None or bret:
                return None, None, True, None, False
            count_sym = first.count_expr
            if isinstance(count_sym, SConst) and count_sym.type_ == _NUM and not isinstance(count_sym.value, bool):
                frac = Fraction(count_sym.value)
                if frac.denominator != 1 or frac < 0:
                    return None, None, True, None, False
                n_lo = n_hi = frac.numerator
                loop_fm = _combine_linear_formulas((1, ()), _scale_linear_formula(n_lo, _combine_linear_formulas((1, ()), bfm)))
            elif isinstance(count_sym, SVar):
                if count_sym.slot in mutated_vars:
                    return None, None, True, None, False
                iv = intervals.get(count_sym.slot)
                if (iv is None or not iv.whole or iv.lo is None or iv.hi is None
                        or not iv.lo_inclusive or not iv.hi_inclusive or iv.lo < 0):
                    return None, None, True, None, False
                n_lo, n_hi = iv.lo.numerator, iv.hi.numerator
                pidx = param_index_by_name.get(count_sym.slot)
                if pidx is not None and bfm is not None and bfm[1] == ():
                    loop_fm = (1, ((pidx, 1 + bfm[0]),))
                else:
                    loop_fm = None
            else:
                return None, None, True, None, False
            tmn, tmx, tlp, tfm, tret = seq_steps(rest)
            if tmn is None:
                return None, None, True, None, tret
            return (
                1 + n_lo * (1 + bmn) + tmn,
                1 + n_hi * (1 + bmx) + tmx,
                True,
                _combine_linear_formulas(loop_fm, tfm),
                tret,
            )
        tmn, tmx, tlp, tfm, tret = seq_steps(rest)
        if tmn is None:
            return None, None, tlp, None, tret
        return 1 + tmn, 1 + tmx, tlp, _combine_linear_formulas((1, ()), tfm), tret

    body = getattr(target_obj, "sym_body", None) or ()
    visiting.add(id(target_obj))
    try:
        mn, mx, has_loop, fm, _ret = seq_steps(body)
    finally:
        visiting.discard(id(target_obj))
    return StepBudgetInfo(mn, mx, has_loop, fm)


def lower_callable_revision_with_budget(
    contract,
    implementation,
    type_prelude: str = "",
    *,
    source_name: str = "<revision>",
    fold_constants: bool = False,
    live_helper_ids: Iterable[str] = (),
) -> tuple[Module, str, StepBudgetInfo]:
    from .._revision import _format_type, _format_verb_param, _indent_body
    from ..compiler import compile_source

    allowed = {_NUM, _BOOL}
    if contract.return_type is None:
        raise UnsupportedSemanticsError("In-process revision JIT requires a value-returning verb or worked-out value.")
    params = [_format_verb_param(prep, name, kind) for prep, name, kind in contract.params]
    heading = " ".join([f"To {contract.verb_id}", *params])
    heading += f", giving ({_format_type(contract.return_type)}):"
    body_lines = []
    if contract.changes_only == ():
        body_lines.append("  This verb changes nothing.")
    if contract.never_fails:
        body_lines.append("  This verb never fails.")
    for pre in getattr(contract, "pre_texts", ()):
        clause = pre.strip()
        if not clause.lower().startswith("this verb works only when"):
            clause = f"This verb works only when {clause}"
        if not clause.endswith("."):
            clause += "."
        body_lines.append("  " + clause)
    body_lines.extend(_indent_body(implementation.source, 2))
    full_lines = [type_prelude.strip(), "", heading, *body_lines] if type_prelude.strip() else [heading, *body_lines]
    program = compile_source("\n".join(full_lines) + "\n", name=source_name)
    compiler = program.compiler
    proc = compiler.procs.get(contract.verb_id.lower())
    if proc is None:
        raise UnsupportedSemanticsError(f"Compiled revision {contract.verb_id!r} was not found.")
    shapes = getattr(proc, "shapes", (proc,))
    if len(shapes) != 1:
        raise UnsupportedSemanticsError(f"Revision {contract.verb_id!r} must have a single shape.")
    target_proc = shapes[0]
    temp_lowerer = _Lowerer(source_name, compiler=compiler)
    ret_resolved, _ = temp_lowerer._resolve_numeric_refinement(contract.return_type)
    if ret_resolved not in allowed:
        raise UnsupportedSemanticsError(f"Revision return type {contract.return_type!r} is outside the number/yes-or-no JIT fragment.")
    param_iv_map: dict[str, _Interval] = {}
    for _, pname, pkind in contract.params:
        p_resolved, ref_iv = temp_lowerer._resolve_numeric_refinement(pkind)
        if p_resolved not in allowed:
            raise UnsupportedSemanticsError(f"Revision parameter {pname!r} type {pkind!r} is outside the number/yes-or-no JIT fragment.")
        if ref_iv is not None:
            param_iv_map[pname] = ref_iv
    for clause_sym, clause_line in getattr(target_proc, "pre_clauses", ()):
        lnum = getattr(clause_line, "number", 1) if clause_line is not None else 1
        ltext = getattr(clause_line, "text", "").strip() if clause_line is not None else ""
        extracted = _extract_cond_intervals(clause_sym, "verb_requires", lnum, ltext)
        for slot, iv in extracted.items():
            if slot in param_iv_map:
                joined = _interval_intersect(param_iv_map[slot], iv)
                if joined is not None:
                    param_iv_map[slot] = joined
            else:
                param_iv_map[slot] = iv
    step_budget = analyze_callable_steps(compiler, target_proc, param_iv_map, live_helper_ids=live_helper_ids)
    callee_map: dict[int, Function] = {}
    callee_return_intervals: dict[str, _Interval] = {}
    functions: list[Function] = []
    used_ids: set[str] = set()
    entry_id = None
    for is_w, obj in _topo_sort_callables(_collect_callable_graph(compiler)):
        is_target = id(obj) == id(target_proc)
        name = obj.name if is_w else obj.verb
        fn_id = "es_rev_entry" if is_target else _function_id_for("workout" if is_w else "verb", name, used_ids)
        if is_target:
            used_ids.add(fn_id)
        try:
            fn, ret_iv = _lower_single_callable(
                obj,
                fn_id=fn_id,
                fn_name=name,
                source=source_name,
                compiler=compiler,
                preconditions_verified=True,
                fold_constants=fold_constants,
                callee_map=callee_map,
                callee_return_intervals=callee_return_intervals,
                is_workout=is_w,
                contract=contract if is_target else None,
            )
        except UnsupportedSemanticsError:
            if is_target:
                raise
            continue
        callee_map[id(obj)] = fn
        if ret_iv is not None:
            callee_return_intervals[fn.id] = ret_iv
        functions.append(fn)
        if is_target:
            entry_id = fn.id
    if entry_id is None:
        raise UnsupportedSemanticsError(f"Revision {contract.verb_id!r} could not be lowered to native ES-IR.")
    module = Module("verified_revision", tuple(functions))
    verify_module(module)
    return module, entry_id, step_budget


def lower_callable_revision(contract, implementation, type_prelude: str = "", *, source_name: str = "<revision>", fold_constants: bool = False) -> tuple[Module, str]:
    module, entry_id, _budget = lower_callable_revision_with_budget(
        contract, implementation, type_prelude=type_prelude, source_name=source_name, fold_constants=fold_constants
    )
    return module, entry_id


class _Lowerer:
    def __init__(
        self,
        source,
        promise_steps=(),
        proof_facts=(),
        parallel_workers=0,
        fold_constants=False,
        compiler=None,
        preconditions_verified=False,
        callee_map=None,
        callee_return_intervals=None,
        use_proof_facts=True,
        kind_layouts=None,
        kind_rule_intervals=None,
        kind_active_rules=None,
        rule_line_ids=None,
        preconditions_by_callable=None,
        problems=None,
        callable_errors=None,
    ):
        self.fold_constants = fold_constants
        self.source = source
        self.compiler = compiler
        self.use_proof_facts = bool(use_proof_facts)
        self.problems = problems if problems is not None else _ProblemTable(source)
        self.callable_errors: dict[int, Exception] = dict(callable_errors or {})
        self.current_line = None
        self.inline_call_lines: list[int] = []
        self.refinements = getattr(compiler, "refinements", {}) or {}
        self.compiler_proof_results = tuple(getattr(compiler, "proof_results", ()) or ())
        self.allow_assumptions = bool(
            getattr(compiler, "allow_assumptions", False)
            or getattr(compiler, "assumptions", None)
            or getattr(compiler, "unfinished", None)
        )
        self.preconditions_verified = bool(preconditions_verified) and not self.allow_assumptions and self.use_proof_facts
        self.preconditions_by_callable: dict[int, bool] = dict(preconditions_by_callable or {})
        self.kind_layouts: dict[str, KindLayout] = dict(kind_layouts or {})
        self.kind_rule_intervals: dict[str, dict[str, _Interval]] = {
            k: dict(v) for k, v in (kind_rule_intervals or {}).items()
        }
        self.kind_active_rules: dict[str, list] = {
            k: list(v) for k, v in (kind_active_rules or {}).items()
        }
        self.rule_line_ids: set[int] = set(rule_line_ids or ())
        self.activated_rule_lines: set[int] = set()
        self.named_things: dict[str, Value] = {}
        self.has_unproved_while: bool = False
        self.callee_map: dict[int, Function] = dict(callee_map or {})
        self.callee_return_intervals: dict[str, _Interval] = dict(callee_return_intervals or {})
        self.param_ids: set[str] = set()
        self.return_type: str = "nothing"
        self.return_intervals: list[_Interval | None] = []
        self.block_terminated: bool = False
        self.instructions = []
        self.spans = []
        self.blocks = []
        self.block_id = "b0"
        self.next_block = 1
        self.effects = set()
        self.values = {}
        self.constant_values = {}
        self.intervals: dict[str, _Interval] = {}
        self.slot_intervals: dict[str, _Interval] = {}
        self.slot_refinements: dict[str, str] = {}
        self.next_value = 0
        self.promise_steps = promise_steps
        self.proof_facts = {fact.step_index: fact for fact in proof_facts}
        self.pending_facts = []
        self.current_step_index = -1
        self.control_depth = 0
        self.top_level_direct_if = False
        self.parallel_workers = parallel_workers
        self.active_procs = set()
        self.eliminated_refinement_note: tuple[str, int, str] | None = None

    def _problem_meta(
        self,
        line=None,
        *,
        message: str = "",
        prefix: str = "",
        suffix: str = "",
        hint: str = "",
        teach: str = "",
        prop: str = "",
    ) -> dict:
        target_line = line if line is not None else self.current_line
        lid = self.problems.line_id(target_line)
        tkey = self.problems.teach(teach) if teach else ""
        meta: dict = {"line": lid}
        if message:
            meta["message"] = message
        if prefix:
            meta["prefix"] = prefix
        if suffix:
            meta["suffix"] = suffix
        if hint:
            meta["hint"] = hint
        if tkey:
            meta["teach"] = tkey
        if prop:
            meta["prop"] = prop
        if self.inline_call_lines:
            meta["inline_trace"] = tuple(reversed(self.inline_call_lines))
        return meta

    def emit_fail_message(self, message: str, span: Span, *, line=None, hint: str = "", teach: str = "rule_broken") -> None:
        meta = self._problem_meta(line, message=message, hint=hint, teach=teach)
        self.instructions.append(Instruction("fail", None, (Literal(_TEXT, message),), span, ("may_fail",), problem=meta))
        self.spans.append(span)
        self.effects.add("may_fail")

    def emit_fail_value(
        self,
        value: Value,
        suffix: str,
        span: Span,
        *,
        line=None,
        prefix: str = "",
        hint: str = "",
        teach: str = "rule_broken",
    ) -> None:
        meta = self._problem_meta(line, prefix=prefix, suffix=suffix, hint=hint, teach=teach)
        self.instructions.append(Instruction("fail", None, (value, Literal(_TEXT, suffix)), span, ("may_fail",), problem=meta))
        self.spans.append(span)
        self.effects.add("may_fail")

    def emit_fail_field(
        self,
        thing: Value,
        message: str,
        old_val: Value,
        new_val: Value,
        prop: str,
        span: Span,
        *,
        line=None,
        teach: str = "rule_broken",
    ) -> None:
        meta = self._problem_meta(line, message=message, prop=prop, teach=teach)
        self.instructions.append(
            Instruction("fail", None, (thing, Literal(_TEXT, message), old_val, new_val), span, ("may_fail",), problem=meta)
        )
        self.spans.append(span)
        self.effects.add("may_fail")

    def _all_producers(self) -> dict[str, Instruction]:
        producers = {
            ins.result.id: ins
            for block in self.blocks
            for ins in block.instructions
            if ins.result is not None
        }
        for ins in self.instructions:
            if ins.result is not None:
                producers[ins.result.id] = ins
        return producers

    def _resolve_numeric_refinement(self, type_name: str | None) -> tuple[str | None, _Interval | None]:
        if not type_name or type_name in _SUPPORTED:
            return type_name, None
        current = type_name
        seen = set()
        merged: _Interval | None = None
        while current in self.refinements and current not in seen:
            seen.add(current)
            ref = self.refinements[current]
            if ref.base_type != _NUM and ref.base_type not in self.refinements:
                return None, None
            line = getattr(ref, "line", None)
            line_num = getattr(line, "number", 1) if line is not None else 1
            line_text = getattr(line, "text", "").strip() if line is not None else f"{ref.name} ({ref.rule_text})"
            prov = (("bounded_type", line_num, line_text),)
            bounds = getattr(ref, "bounds", None)
            if bounds is not None:
                lo, lo_inc, hi, hi_inc = bounds
                iv = _tighten_interval(_Interval(lo, lo_inc, hi, hi_inc, bool(ref.whole), False, prov))
                if iv is not None:
                    merged = _interval_intersect(merged, iv)
            elif getattr(ref, "whole", False):
                iv = _Interval(None, True, None, True, True, False, prov)
                merged = _interval_intersect(merged, iv)
            current = ref.parent or ref.base_type
        if current == _NUM:
            return _NUM, merged
        return None, None

    def _is_verified_line(self, line, condition=None) -> bool:
        if not self.use_proof_facts or line is None or self.allow_assumptions:
            return False
        matches = [
            result for result in self.compiler_proof_results
            if getattr(result, "line", None) is line
            and result.status == "holds"
            and result.message == "holds"
            and result.assumptions == frozenset()
            and (condition is None or result.proof_condition is condition)
        ]
        if not matches:
            return False
        any_bad = any(
            getattr(result, "line", None) is line
            and (result.status != "holds" or result.assumptions)
            for result in self.compiler_proof_results
        )
        return not any_bad

    def _interval_of(self, value: Value) -> _Interval | None:
        return self.intervals.get(value.id)

    def _operand_fingerprints(self, operands) -> dict[str, str]:
        producers = self._all_producers()
        fps = {}
        for operand in operands:
            if isinstance(operand, Value):
                fp = _safe_value_fingerprint(operand, producers, self.param_ids)
                if fp is not None:
                    fps[operand.id] = fp
        return fps

    def value(self, type_, span, opcode, operands=(), effects=(), proof_facts=(), interval=None, problem=None):
        if type_ not in _SUPPORTED and not is_thing_type(type_):
            raise UnsupportedSemanticsError(f"Unsupported ES-IR value type {type_!r} at {span.source}:{span.line}.")
        value = Value(f"v{self.next_value}", type_)
        self.next_value += 1
        self.instructions.append(
            Instruction(opcode, value, tuple(operands), span, tuple(sorted(effects)), proof_facts=tuple(proof_facts), problem=problem)
        )
        if opcode == "const" and type_ == _NUM and len(operands) == 1:
            literal = operands[0]
            if isinstance(literal, Literal) and literal.type == _NUM:
                self.constant_values[value.id] = literal.value
                if interval is None:
                    interval = _interval_from_const(literal.value)
        elif opcode == "neg" and len(operands) == 1 and isinstance(operands[0], Value):
            if operands[0].id in self.constant_values:
                self.constant_values[value.id] = -self.constant_values[operands[0].id]
        if interval is not None:
            self.intervals[value.id] = interval
        self.spans.append(span)
        self.effects.update(effects)
        return value

    def _attach_interval_fact(self, value: Value, interval: _Interval, eliminated: tuple[str, ...] = ()):
        if not self.use_proof_facts or not interval.provenance:
            return
        for index in range(len(self.instructions) - 1, -1, -1):
            ins = self.instructions[index]
            if ins.result is not None and ins.result.id == value.id:
                fps = self._operand_fingerprints(ins.operands)
                if len(fps) != len({op.id for op in ins.operands if isinstance(op, Value)}):
                    return
                prev_elim = ()
                for existing_fact in ins.proof_facts:
                    if isinstance(existing_fact, Mapping) and existing_fact.get("kind") == "interval":
                        prev_elim = tuple(existing_fact.get("eliminated", ()))
                merged_elim = tuple(dict.fromkeys((*prev_elim, *eliminated)))
                fact = _build_interval_fact(value.id, interval, merged_elim, fps)
                existing = tuple(f for f in ins.proof_facts if not (isinstance(f, Mapping) and f.get("kind") == "interval"))
                self.instructions[index] = replace(ins, proof_facts=existing + (fact,))
                return

    def _constrain_slot(self, slot: str, extra: _Interval):
        if not self.use_proof_facts or slot not in self.values:
            return
        val = self.values[slot]
        if val.type != _NUM:
            return
        current = self.slot_intervals.get(slot) or self.intervals.get(val.id)
        merged = _interval_intersect(current, extra)
        if merged is not None:
            self.slot_intervals[slot] = merged
            self.intervals[val.id] = merged

    def expression(self, sym, span):
        from ..prover import SAbs, SBin, SBool, SCmp, SConst, SField, SNeg, SNot, SVar, SWorkout

        if isinstance(sym, SField):
            target_val = self.expression(sym.target, span)
            if not is_thing_type(target_val.type):
                raise UnsupportedSemanticsError(f"Unsupported property read on {target_val.type!r} at {span.source}:{span.line}.")
            kname = thing_kind_name(target_val.type)
            layout = self.kind_layouts.get(kname)
            if layout is None:
                raise UnsupportedSemanticsError(f"Unknown kind {kname!r} at {span.source}:{span.line}.")
            finfo = layout.field_map().get(sym.prop)
            if finfo is None:
                raise UnsupportedSemanticsError(f"Unknown property {sym.prop!r} on kind {kname!r} at {span.source}:{span.line}.")
            _fidx, ftype, is_perm, _is_i64 = finfo
            rule_iv = self.kind_rule_intervals.get(kname, {}).get(sym.prop) if self.use_proof_facts else None
            val = self.value(
                ftype,
                span,
                "get_field",
                (target_val, Literal("field", sym.prop), Literal("permanent", bool(is_perm and self.use_proof_facts))),
                interval=rule_iv,
            )
            if rule_iv is not None and rule_iv.provenance and (_interval_fits_i64(rule_iv) or rule_iv.nonzero):
                self._attach_interval_fact(val, rule_iv)
            return val
        if isinstance(sym, SConst):
            if sym.type_ in self.kind_layouts and isinstance(sym.value, str):
                thing_key = sym.value.strip().lower()
                if thing_key not in self.named_things:
                    raise UnsupportedSemanticsError(f"Thing {sym.value!r} is referenced before creation at {span.source}:{span.line}.")
                return self.named_things[thing_key]
            resolved_type, ref_iv = self._resolve_numeric_refinement(sym.type_)
            type_ = _literal_type(resolved_type)
            if type_ is None:
                raise UnsupportedSemanticsError(f"Unsupported constant type {sym.type_!r} at {span.source}:{span.line}.")
            if type_ in {_NUM, _MONEY, _PERCENT} and (not isinstance(sym.value, (int, Fraction)) or isinstance(sym.value, bool)):
                raise UnsupportedSemanticsError(f"Unsupported {type_} constant at {span.source}:{span.line}.")
            if type_ == _BOOL and not isinstance(sym.value, bool):
                raise UnsupportedSemanticsError(f"Unsupported yes-or-no constant at {span.source}:{span.line}.")
            if type_ == _TEXT and not isinstance(sym.value, str):
                raise UnsupportedSemanticsError(f"Unsupported text constant at {span.source}:{span.line}.")
            iv = _interval_intersect(_interval_from_const(sym.value), ref_iv if self.use_proof_facts else None) if type_ == _NUM else None
            val = self.value(type_, span, "const", (Literal(type_, sym.value),), interval=iv)
            if iv is not None and iv.provenance:
                self._attach_interval_fact(val, iv)
            return val
        if isinstance(sym, SVar):
            if sym.slot not in self.values:
                raise UnsupportedSemanticsError(f"Variable {sym.name!r} has no earlier supported SSA definition at {span.source}:{span.line}.")
            val = self.values[sym.slot]
            if val.type == _NUM:
                slot_iv = self.slot_intervals.get(sym.slot)
                if slot_iv is not None and slot_iv.provenance:
                    existing = self.intervals.get(val.id)
                    merged = _interval_intersect(existing, slot_iv)
                    if merged is not None:
                        self.intervals[val.id] = merged
            return val
        if isinstance(sym, SBool):
            if sym.op not in {"and", "or"} or not sym.parts:
                raise UnsupportedSemanticsError(f"Unsupported boolean combinator {sym.op!r} at {span.source}:{span.line}.")
            acc = self.expression(sym.parts[0], span)
            for part in sym.parts[1:]:
                rhs = self.expression(part, span)
                acc = self.value(_BOOL, span, sym.op, (acc, rhs))
            return acc
        if isinstance(sym, SBin):
            op = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}.get(sym.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported arithmetic operator {sym.op!r} at {span.source}:{span.line}.")
            resolved_type = self._resolve_numeric_refinement(sym.type_)[0] or sym.type_
            if self.fold_constants and op in {"add", "sub"} and resolved_type == _NUM:
                folded = _bounded_integer_result(sym.left, sym.right, op, self.values, self.constant_values)
                if folded is not None:
                    l_prov = ()
                    if isinstance(sym.left, SVar) and sym.left.slot in self.values:
                        liv = self._interval_of(self.values[sym.left.slot])
                        if liv is not None:
                            l_prov = liv.provenance
                    r_prov = ()
                    if isinstance(sym.right, SVar) and sym.right.slot in self.values:
                        riv = self._interval_of(self.values[sym.right.slot])
                        if riv is not None:
                            r_prov = riv.provenance
                    prov = _dedup_provenance(l_prov + r_prov)
                    iv = _interval_from_const(folded, prov)
                    val = self.value(_NUM, span, "const", (Literal(_NUM, folded),), interval=iv)
                    if prov:
                        self._attach_interval_fact(val, iv)
                    return val
            left = self.expression(sym.left, span)
            right = self.expression(sym.right, span)
            if resolved_type not in _SUPPORTED:
                raise UnsupportedSemanticsError(f"Unsupported arithmetic result type {sym.type_!r} at {span.source}:{span.line}.")
            if resolved_type == _MONEY:
                if op in {"add", "sub"} and left.type == _MONEY and right.type == _MONEY:
                    pass
                elif op == "mul" and ((left.type == _MONEY and right.type in {_NUM, _PERCENT})
                                        or (right.type == _MONEY and left.type in {_NUM, _PERCENT})):
                    if right.type == _MONEY:
                        left, right = right, left
                elif op == "div" and left.type == _MONEY and right.type in {_NUM, _PERCENT}:
                    pass
                else:
                    raise UnsupportedSemanticsError(f"Unsupported money arithmetic shape for {op!r} at {span.source}:{span.line}.")
                effects = ("may_fail",) if op in {"div", "mod"} else ()
                div_problem = None
                if "may_fail" in effects:
                    from ..prover import detail_of
                    hint_text = (detail_of(sym).get("hint") or "") if op == "div" else ""
                    msg = "I can't divide by zero." if op == "div" else "I can't divide by zero, so there is no remainder."
                    div_problem = self._problem_meta(getattr(sym, "line", None), message=msg, hint=hint_text, teach="zero")
                return self.value(_MONEY, span, op, (left, right), effects, problem=div_problem)
            elif _MONEY in {left.type, right.type}:
                raise UnsupportedSemanticsError(f"Mixed money and scalar arithmetic is not supported at {span.source}:{span.line}.")
            l_iv = self._interval_of(left) if resolved_type == _NUM else None
            r_iv = self._interval_of(right) if resolved_type == _NUM else None
            res_iv = _interval_binary(op, l_iv, r_iv) if resolved_type == _NUM else None
            eliminated = []
            effects = ("may_fail",) if op in {"div", "mod"} else ()
            if self.use_proof_facts and resolved_type == _NUM and op in {"add", "sub", "mul"}:
                if (res_iv is not None and res_iv.provenance
                        and _interval_fits_i64(l_iv) and _interval_fits_i64(r_iv) and _interval_fits_i64(res_iv)):
                    eliminated.append("overflow_check")
            elif self.use_proof_facts and resolved_type == _NUM and op == "div":
                if r_iv is not None and r_iv.nonzero and r_iv.provenance:
                    effects = ()
                    eliminated.append("zero_divisor_check")
                    if res_iv is None:
                        res_iv = _Interval(None, True, None, True, False, False, r_iv.provenance)
                    elif not res_iv.provenance:
                        res_iv = replace(res_iv, provenance=r_iv.provenance)
            div_problem = None
            if "may_fail" in effects:
                from ..prover import detail_of
                hint_text = (detail_of(sym).get("hint") or "") if op == "div" else ""
                msg = "I can't divide by zero." if op == "div" else "I can't divide by zero, so there is no remainder."
                div_problem = self._problem_meta(getattr(sym, "line", None), message=msg, hint=hint_text, teach="zero")
            val = self.value(resolved_type, span, op, (left, right), effects, interval=res_iv, problem=div_problem)
            if res_iv is not None and res_iv.provenance and (eliminated or _interval_fits_i64(res_iv) or res_iv.nonzero):
                self._attach_interval_fact(val, res_iv, tuple(eliminated))
            return val
        if isinstance(sym, SCmp):
            op = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}.get(sym.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported comparison {sym.op!r} at {span.source}:{span.line}.")
            left = self.expression(sym.left, span)
            right = self.expression(sym.right, span)
            if left.type != right.type:
                raise UnsupportedSemanticsError(f"Comparison operands have incompatible types ({left.type!r} vs {right.type!r}) at {span.source}:{span.line}.")
            if left.type == _BOOL:
                if op not in {"eq", "ne"}:
                    raise UnsupportedSemanticsError(f"Boolean comparison {op!r} is not supported at {span.source}:{span.line}.")
            elif left.type not in {_NUM, _MONEY, _PERCENT}:
                raise UnsupportedSemanticsError(f"Comparing {left.type!r} values is not supported in native ES-IR at {span.source}:{span.line}.")
            return self.value(_BOOL, span, op, (left, right))
        if isinstance(sym, SNeg):
            resolved_type, ref_iv = self._resolve_numeric_refinement(sym.type_)
            if (resolved_type == _NUM and isinstance(sym.inner, SConst)
                    and sym.inner.type_ == _NUM and not isinstance(sym.inner.value, bool)
                    and isinstance(sym.inner.value, (int, Fraction))
                    and Fraction(sym.inner.value) == Fraction(1 << 63)):
                neg_val = Fraction(_I64_MIN)
                iv = _interval_intersect(_interval_from_const(neg_val), ref_iv)
                val = self.value(_NUM, span, "const", (Literal(_NUM, neg_val),), interval=iv)
                if iv is not None and iv.provenance:
                    self._attach_interval_fact(val, iv)
                return val
            inner = self.expression(sym.inner, span)
            in_iv = self._interval_of(inner) if resolved_type == _NUM else None
            res_iv = _interval_unary("neg", in_iv) if resolved_type == _NUM else None
            eliminated = ("overflow_check",) if (res_iv is not None and res_iv.provenance and _interval_fits_i64(in_iv) and _interval_fits_i64(res_iv)) else ()
            val = self.value(resolved_type or sym.type_, span, "neg", (inner,), interval=res_iv)
            if res_iv is not None and res_iv.provenance and (eliminated or _interval_fits_i64(res_iv) or res_iv.nonzero):
                self._attach_interval_fact(val, res_iv, eliminated)
            return val
        if isinstance(sym, SAbs):
            resolved_type, _ = self._resolve_numeric_refinement(sym.type_)
            if resolved_type == _MONEY:
                raise UnsupportedSemanticsError(f"Money absolute value is not supported in native ES-IR at {span.source}:{span.line}.")
            inner = self.expression(sym.inner, span)
            in_iv = self._interval_of(inner) if resolved_type == _NUM else None
            res_iv = _interval_unary("abs", in_iv) if resolved_type == _NUM else None
            eliminated = ("overflow_check",) if (res_iv is not None and res_iv.provenance and _interval_fits_i64(in_iv) and _interval_fits_i64(res_iv)) else ()
            val = self.value(resolved_type or sym.type_, span, "abs", (inner,), interval=res_iv)
            if res_iv is not None and res_iv.provenance and (eliminated or _interval_fits_i64(res_iv) or res_iv.nonzero):
                self._attach_interval_fact(val, res_iv, eliminated)
            return val
        if isinstance(sym, SNot):
            return self.value(_BOOL, span, "not", (self.expression(sym.inner, span),))
        if isinstance(sym, SWorkout):
            return self.lower_workout(sym, span)
        raise UnsupportedSemanticsError(f"Unsupported compiled expression {type(sym).__name__} at {span.source}:{span.line}.")

    def _apply_preconditions(self, pre_clauses, param_slots, call_line, pre_line, callee_id=None):
        if not self.use_proof_facts or self.allow_assumptions or not pre_clauses:
            return
        if callee_id is not None and callee_id in self.preconditions_by_callable:
            if not self.preconditions_by_callable[callee_id]:
                return
        elif not self.preconditions_verified:
            return
        target_line_ids = {id(ln) for ln in (call_line, pre_line) if ln is not None}
        if any(
            id(getattr(r, "line", None)) in target_line_ids
            and (r.status != "holds" or r.assumptions)
            for r in self.compiler_proof_results
        ):
            return
        for clause_sym, clause_line in pre_clauses:
            lnum = getattr(clause_line, "number", 1) if clause_line is not None else 1
            ltext = getattr(clause_line, "text", "").strip() if clause_line is not None else ""
            extracted = _extract_cond_intervals(clause_sym, "verb_requires", lnum, ltext)
            for slot, iv in extracted.items():
                if slot in param_slots:
                    self._constrain_slot(slot, iv)

    def lower_workout(self, sym, span):
        workout = sym.workout
        call_line = getattr(sym, "line", None) or self.current_line
        if id(workout) in self.callee_map:
            callee = self.callee_map[id(workout)]
            arg_vals = [self.expression(arg, span) for arg in sym.args]
            if len(arg_vals) != len(callee.params):
                raise UnsupportedSemanticsError(f"Workout argument mismatch for {workout.name!r} at {span.source}:{span.line}.")
            ret_iv = self.callee_return_intervals.get(callee.id)
            call_prob = {"call_line": self.problems.line_id(call_line)} if "may_fail" in callee.effects else None
            res = self.value(
                callee.return_type,
                span,
                "call",
                (Literal("function", callee.id), *arg_vals),
                callee.effects,
                interval=ret_iv,
                problem=call_prob,
            )
            if ret_iv is not None and ret_iv.provenance and (_interval_fits_i64(ret_iv) or ret_iv.nonzero):
                self._attach_interval_fact(res, ret_iv)
            return res
        if id(workout) in self.active_procs:
            raise UnsupportedSemanticsError(f"Recursive workout {workout.name!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        from ..prover import SReturn
        sym_body = getattr(workout, "sym_body", None)
        if not sym_body or len(sym_body) != 1 or not isinstance(sym_body[0], SReturn) or sym_body[0].expr is None:
            if id(workout) in self.callable_errors:
                raise self.callable_errors[id(workout)]
            raise UnsupportedSemanticsError(f"Complex workout {workout.name!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        ans_sym = sym_body[0].expr
        params = getattr(workout, "params", ())
        if len(params) != len(sym.args):
            raise UnsupportedSemanticsError(f"Workout argument mismatch for {workout.name!r} at {span.source}:{span.line}.")
        arg_vals = [self.expression(arg, span) for arg in sym.args]
        saved_values = dict(self.values)
        saved_slot_iv = dict(self.slot_intervals)
        saved_slot_ref = dict(self.slot_refinements)
        saved_line = self.current_line
        call_lid = self.problems.line_id(call_line)
        self.active_procs.add(id(workout))
        if call_lid >= 0:
            self.inline_call_lines.append(call_lid)
        try:
            param_slots = {}
            for param, val in zip(params, arg_vals):
                slot = param.name
                param_slots.setdefault(slot)
                resolved_type, ref_iv = self._resolve_numeric_refinement(param.type)
                if resolved_type != val.type:
                    raise UnsupportedSemanticsError(f"Workout parameter {param.name!r} type mismatch at {span.source}:{span.line}.")
                bound_val = self.value(val.type, span, "copy", (val,), interval=self._interval_of(val))
                self.values[slot] = bound_val
                if val.type == _NUM:
                    iv = _interval_intersect(self._interval_of(val), ref_iv)
                    if iv is not None:
                        self.intervals[bound_val.id] = iv
                        self.slot_intervals[slot] = iv
            self._apply_preconditions(
                getattr(workout, "pre_clauses", ()),
                param_slots,
                getattr(sym, "line", None),
                getattr(workout, "pre_line", None),
                callee_id=id(workout),
            )
            for slot in param_slots:
                val = self.values[slot]
                iv = self.slot_intervals.get(slot)
                if iv is not None and iv.provenance:
                    self._attach_interval_fact(val, iv)
            ret_line = getattr(sym_body[0], "line", None)
            if ret_line is not None:
                self.current_line = ret_line
            return self.expression(ans_sym, _span(ret_line, self.source) if ret_line is not None else span)
        finally:
            if call_lid >= 0:
                self.inline_call_lines.pop()
            self.current_line = saved_line
            self.active_procs.discard(id(workout))
            self.values = saved_values
            self.slot_intervals = saved_slot_iv
            self.slot_refinements = saved_slot_ref

    def lower_call(self, sym, span):
        proc = sym.proc
        call_line = getattr(sym, "line", None) or self.current_line
        if id(proc) in self.callee_map:
            callee = self.callee_map[id(proc)]
            arg_vals = [self.expression(arg, span) for arg in sym.args]
            if len(arg_vals) != len(callee.params):
                raise UnsupportedSemanticsError(f"Verb argument mismatch for {proc.verb!r} at {span.source}:{span.line}.")
            call_prob = {"call_line": self.problems.line_id(call_line)} if "may_fail" in callee.effects else None
            if callee.return_type == "nothing":
                self.instructions.append(
                    Instruction("call", None, (Literal("function", callee.id), *arg_vals), span, callee.effects, problem=call_prob)
                )
                self.spans.append(span)
                self.effects.update(callee.effects)
            else:
                ret_iv = self.callee_return_intervals.get(callee.id)
                res = self.value(
                    callee.return_type,
                    span,
                    "call",
                    (Literal("function", callee.id), *arg_vals),
                    callee.effects,
                    interval=ret_iv,
                    problem=call_prob,
                )
                if ret_iv is not None and ret_iv.provenance and (_interval_fits_i64(ret_iv) or ret_iv.nonzero):
                    self._attach_interval_fact(res, ret_iv)
                dest_slot = _call_target_slot(sym)
                if sym.ret_target is not None and dest_slot is None:
                    raise UnsupportedSemanticsError(
                        f"Unsupported verb result target {sym.ret_target!r} at {span.source}:{span.line}."
                    )
                if dest_slot is not None:
                    self.values[dest_slot] = res
                    if ret_iv is not None and callee.return_type == _NUM:
                        self.slot_intervals[dest_slot] = ret_iv
                    else:
                        self.slot_intervals.pop(dest_slot, None)
            self.pending_facts.clear()
            return
        if id(proc) in self.active_procs:
            raise UnsupportedSemanticsError(f"Recursive verb call {proc.verb!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        if id(proc) in self.callable_errors:
            raise self.callable_errors[id(proc)]
        if getattr(proc, "return_type", None) is not None or sym.ret_slot is not None or sym.ret_target is not None:
            raise UnsupportedSemanticsError(f"Value-returning verb call {proc.verb!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        sym_body = getattr(proc, "sym_body", None)
        if not sym_body:
            raise UnsupportedSemanticsError(f"Verb {proc.verb!r} has no symbolic body for native lowering at {span.source}:{span.line}.")
        params = getattr(proc, "params", ())
        if len(params) != len(sym.args):
            raise UnsupportedSemanticsError(f"Verb argument mismatch for {proc.verb!r} at {span.source}:{span.line}.")
        arg_vals = [self.expression(arg, span) for arg in sym.args]
        outer_slots = set(self.values)
        saved_shadowed = {}
        saved_shadowed_iv = {}
        saved_shadowed_ref = {}
        saved_line = self.current_line
        call_lid = self.problems.line_id(call_line)
        param_slots = {}
        self.active_procs.add(id(proc))
        if call_lid >= 0:
            self.inline_call_lines.append(call_lid)
        try:
            for param, val in zip(params, arg_vals):
                slot = param.name
                param_slots.setdefault(slot)
                if slot in self.values:
                    saved_shadowed[slot] = self.values[slot]
                if slot in self.slot_intervals:
                    saved_shadowed_iv[slot] = self.slot_intervals[slot]
                if slot in self.slot_refinements:
                    saved_shadowed_ref[slot] = self.slot_refinements[slot]
                resolved_type, ref_iv = self._resolve_numeric_refinement(param.type)
                if resolved_type != val.type:
                    raise UnsupportedSemanticsError(f"Verb parameter {param.name!r} type mismatch at {span.source}:{span.line}.")
                bound_val = self.value(val.type, span, "copy", (val,), interval=self._interval_of(val))
                self.values[slot] = bound_val
                if val.type == _NUM:
                    iv = _interval_intersect(self._interval_of(val), ref_iv)
                    if iv is not None:
                        self.intervals[bound_val.id] = iv
                        self.slot_intervals[slot] = iv
                    if param.type in self.refinements:
                        self.slot_refinements[slot] = param.type
            self._apply_preconditions(
                getattr(proc, "pre_clauses", ()),
                param_slots,
                getattr(sym, "line", None),
                getattr(proc, "pre_line", None),
                callee_id=id(proc),
            )
            for slot in param_slots:
                val = self.values[slot]
                iv = self.slot_intervals.get(slot)
                if iv is not None and iv.provenance:
                    self._attach_interval_fact(val, iv)
            self.control_depth += 1
            try:
                self.lower_children(sym_body, span)
            finally:
                self.control_depth -= 1
        finally:
            if call_lid >= 0:
                self.inline_call_lines.pop()
            self.current_line = saved_line
            self.active_procs.discard(id(proc))
            for slot in list(self.values):
                if slot not in outer_slots:
                    self.values.pop(slot, None)
                    self.slot_intervals.pop(slot, None)
                    self.slot_refinements.pop(slot, None)
            for slot in param_slots:
                if slot in saved_shadowed:
                    self.values[slot] = saved_shadowed[slot]
                else:
                    self.values.pop(slot, None)
                if slot in saved_shadowed_iv:
                    self.slot_intervals[slot] = saved_shadowed_iv[slot]
                else:
                    self.slot_intervals.pop(slot, None)
                if slot in saved_shadowed_ref:
                    self.slot_refinements[slot] = saved_shadowed_ref[slot]
                else:
                    self.slot_refinements.pop(slot, None)
        self.pending_facts.clear()

    def _emit_refinement_value_check(self, val: Value, ref_name: str, span: Span) -> _Interval | None:
        ref = self.refinements.get(ref_name)
        if ref is None or getattr(ref, "pattern_ref", None) is not None or getattr(ref, "semantic_rules", None):
            raise UnsupportedSemanticsError(f"Unsupported refinement {ref_name!r} at {span.source}:{span.line}.")
        resolved_type, ref_iv = self._resolve_numeric_refinement(ref_name)
        if resolved_type != _NUM or ref_iv is None:
            raise UnsupportedSemanticsError(f"Unsupported refinement {ref_name!r} at {span.source}:{span.line}.")
        val_iv = self._interval_of(val)
        bounds = (ref_iv.lo, ref_iv.lo_inclusive, ref_iv.hi, ref_iv.hi_inclusive)
        if self.use_proof_facts and _interval_satisfies_bounds(val_iv, bounds, ref_iv.whole):
            if val_iv is not None and val_iv.provenance:
                self.eliminated_refinement_note = val_iv.provenance[0]
            return _interval_intersect(val_iv, ref_iv)
        checks = []
        if ref_iv.whole and not (val_iv is not None and val_iv.whole):
            checks.append(self.value(_BOOL, span, "is_whole", (val,)))
        if ref_iv.lo is not None:
            lo_val = self.value(_NUM, span, "const", (Literal(_NUM, ref_iv.lo),))
            checks.append(self.value(_BOOL, span, "ge" if ref_iv.lo_inclusive else "gt", (val, lo_val)))
        if ref_iv.hi is not None:
            hi_val = self.value(_NUM, span, "const", (Literal(_NUM, ref_iv.hi),))
            checks.append(self.value(_BOOL, span, "le" if ref_iv.hi_inclusive else "lt", (val, hi_val)))
        if checks:
            cond = checks[0]
            for extra in checks[1:]:
                cond = self.value(_BOOL, span, "and", (cond, extra))
            ok_id = self.new_block_id()
            fail_id = self.new_block_id()
            desc = self.compiler.describe(ref_name) if self.compiler is not None and hasattr(self.compiler, "describe") else f"a {ref_name}"
            suffix = f" does not fit {desc}: {ref.rule_text}."
            self.finish(Instruction("branch", None, (cond, Literal("block", ok_id), Literal("block", fail_id)), span))
            self.start(fail_id)
            self.emit_fail_value(val, suffix, span, teach="rule_broken")
            self.jump_to(ok_id, span)
            self.start(ok_id)
        if self.use_proof_facts:
            merged = _interval_intersect(val_iv, ref_iv)
            if merged is not None:
                self.intervals[val.id] = merged
            return merged
        return None

    def lower_refinement_check(self, sym, span):
        val = self.expression(sym.val_sym, span)
        self._emit_refinement_value_check(val, sym.ref_name, span)

    def _rule_holds_statically(self, rule, kind_name: str, field_intervals: Mapping[str, _Interval | None]) -> bool:
        if not self.use_proof_facts:
            return False
        from ..prover import SBool, SCmp, SConst, SField, SNot, SVar

        def check(node, negated: bool) -> bool:
            if isinstance(node, SNot):
                return check(node.inner, not negated)
            if isinstance(node, SBool):
                if (node.op == "and" and not negated) or (node.op == "or" and negated):
                    return all(check(p, negated) for p in node.parts)
                if (node.op == "or" and not negated) or (node.op == "and" and negated):
                    return any(check(p, negated) for p in node.parts)
                return False
            if not isinstance(node, SCmp):
                return False
            op = node.op
            if negated:
                op = {"==": "!=", "!=": "==", "<": ">=", "<=": ">", ">": "<=", ">=": "<"}.get(op)
                if op is None:
                    return False
            left, right = node.left, node.right
            if (isinstance(left, SField) and isinstance(left.target, SVar)
                    and isinstance(right, SConst) and not isinstance(right.value, bool)
                    and isinstance(right.value, (int, Fraction))):
                iv = field_intervals.get(left.prop)
                bound = Fraction(right.value)
            elif (isinstance(right, SField) and isinstance(right.target, SVar)
                    and isinstance(left, SConst) and not isinstance(left.value, bool)
                    and isinstance(left.value, (int, Fraction))):
                op = {"==": "==", "!=": "!=", "<": ">", "<=": ">=", ">": "<", ">=": "<="}[op]
                iv = field_intervals.get(right.prop)
                bound = Fraction(left.value)
            else:
                return False
            if iv is None:
                return False
            if op == "!=":
                if bound == 0 and iv.nonzero:
                    return True
                if iv.lo is not None and (iv.lo > bound or (iv.lo == bound and not iv.lo_inclusive)):
                    return True
                if iv.hi is not None and (iv.hi < bound or (iv.hi == bound and not iv.hi_inclusive)):
                    return True
                return False
            if op == "==":
                return iv.lo == bound and iv.hi == bound and iv.lo_inclusive and iv.hi_inclusive
            if op == ">=":
                return iv.lo is not None and iv.lo >= bound
            if op == ">":
                return iv.lo is not None and (iv.lo > bound or (iv.lo == bound and not iv.lo_inclusive))
            if op == "<=":
                return iv.hi is not None and iv.hi <= bound
            if op == "<":
                return iv.hi is not None and (iv.hi < bound or (iv.hi == bound and not iv.hi_inclusive))
            return False

        return check(getattr(rule, "sym", None), False)

    def _emit_rule_cond(self, node, field_vals: Mapping[str, Value], span: Span) -> Value:
        from ..prover import SAbs, SBin, SBool, SCmp, SConst, SField, SNeg, SNot, SVar

        if isinstance(node, SField) and isinstance(node.target, SVar):
            if node.prop not in field_vals:
                raise UnsupportedSemanticsError(f"Rule references unknown property {node.prop!r} at {span.source}:{span.line}.")
            return field_vals[node.prop]
        if isinstance(node, SConst):
            return self.expression(node, span)
        if isinstance(node, SNot):
            return self.value(_BOOL, span, "not", (self._emit_rule_cond(node.inner, field_vals, span),))
        if isinstance(node, SBool):
            acc = self._emit_rule_cond(node.parts[0], field_vals, span)
            for part in node.parts[1:]:
                acc = self.value(_BOOL, span, node.op, (acc, self._emit_rule_cond(part, field_vals, span)))
            return acc
        if isinstance(node, SCmp):
            op = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}.get(node.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported rule comparison {node.op!r} at {span.source}:{span.line}.")
            left = self._emit_rule_cond(node.left, field_vals, span)
            right = self._emit_rule_cond(node.right, field_vals, span)
            return self.value(_BOOL, span, op, (left, right))
        if isinstance(node, SBin):
            op = {"+": "add", "-": "sub", "*": "mul", "/": "div"}.get(node.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported rule arithmetic {node.op!r} at {span.source}:{span.line}.")
            left = self._emit_rule_cond(node.left, field_vals, span)
            right = self._emit_rule_cond(node.right, field_vals, span)
            effects = ("may_fail",) if op == "div" else ()
            return self.value(_NUM, span, op, (left, right), effects)
        if isinstance(node, SNeg):
            return self.value(_NUM, span, "neg", (self._emit_rule_cond(node.inner, field_vals, span),))
        if isinstance(node, SAbs):
            return self.value(_NUM, span, "abs", (self._emit_rule_cond(node.inner, field_vals, span),))
        raise UnsupportedSemanticsError(f"Unsupported rule expression {type(node).__name__} at {span.source}:{span.line}.")

    def lower_create(self, sym, span):
        kname = sym.kind
        layout = self.kind_layouts.get(kname)
        if layout is None:
            raise UnsupportedSemanticsError(f"Unsupported kind {kname!r} at {span.source}:{span.line}.")
        if getattr(sym, "adjs", ()):
            raise UnsupportedSemanticsError(f"Adjectives on kind {kname!r} are not supported in native ES-IR at {span.source}:{span.line}.")
        K = self.compiler.kinds.get(kname) if self.compiler is not None else None
        raw_field_types = getattr(K, "fields", {}) if K is not None else {}
        given = {fname: fexpr for fname, fexpr in getattr(sym, "fields", ())}
        field_vals: dict[str, Value] = {}
        field_ivs: dict[str, _Interval | None] = {}
        for fname, ftype, _is_perm, _is_i64 in layout.fields:
            if fname in given:
                val = self.expression(given[fname], span)
            elif ftype == _NUM:
                val = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),), interval=_interval_from_const(Fraction(0)))
            elif ftype == _BOOL:
                val = self.value(_BOOL, span, "const", (Literal(_BOOL, False),))
            else:
                raise UnsupportedSemanticsError(f"Missing initial value for {kname}.{fname} at {span.source}:{span.line}.")
            raw_ft = raw_field_types.get(fname)
            if raw_ft in self.refinements:
                self._emit_refinement_value_check(val, raw_ft, span)
            field_vals[fname] = val
            field_ivs[fname] = self._interval_of(val)
        rules = self.kind_active_rules.get(kname, [])
        display = getattr(sym, "display", None) or sym.thing_key
        for rule in rules:
            rline = getattr(rule, "line", None)
            if rline is not None and id(rline) in self.rule_line_ids and id(rline) not in self.activated_rule_lines:
                continue
            if self._rule_holds_statically(rule, kname, field_ivs):
                continue
            cond_val = self._emit_rule_cond(rule.sym, field_vals, span)
            ok_id = self.new_block_id()
            fail_id = self.new_block_id()
            self.finish(Instruction("branch", None, (cond_val, Literal("block", ok_id), Literal("block", fail_id)), span))
            self.start(fail_id)
            self.emit_fail_message(f'{display} would break a rule: "{rule.text}"', span, line=getattr(sym, "line", None), teach="rule_broken")
            self.jump_to(ok_id, span)
            self.start(ok_id)
        thing_val = self.value(f"thing:{kname}", span, "alloc_thing", (Literal("kind", kname), Literal(_TEXT, str(display or ""))))
        for fname, _ftype, _is_perm, _is_i64 in layout.fields:
            self.instructions.append(Instruction("set_field", None, (thing_val, Literal("field", fname), field_vals[fname]), span))
            self.spans.append(span)
        if getattr(sym, "thing_key", None):
            self.named_things[sym.thing_key.strip().lower()] = thing_val
        if getattr(sym, "slot", None):
            self.values[sym.slot] = thing_val

    def lower_field_assign(self, sym, span):
        target_val = self.expression(sym.target, span)
        if not is_thing_type(target_val.type):
            raise UnsupportedSemanticsError(f"Unsupported field assignment on {target_val.type!r} at {span.source}:{span.line}.")
        kname = thing_kind_name(target_val.type)
        layout = self.kind_layouts.get(kname)
        if layout is None:
            raise UnsupportedSemanticsError(f"Unknown kind {kname!r} at {span.source}:{span.line}.")
        finfo = layout.field_map().get(sym.prop)
        if finfo is None:
            raise UnsupportedSemanticsError(f"Unknown property {sym.prop!r} on kind {kname!r} at {span.source}:{span.line}.")
        _idx, ftype, is_perm, _is_i64 = finfo
        if is_perm:
            raise UnsupportedSemanticsError(f"Permanent property {kname}.{sym.prop} cannot be mutated at {span.source}:{span.line}.")
        new_val = self.expression(sym.expr, span)
        if new_val.type != ftype:
            raise UnsupportedSemanticsError(f"Property assignment type mismatch for {kname}.{sym.prop} at {span.source}:{span.line}.")
        K = self.compiler.kinds.get(kname) if self.compiler is not None else None
        raw_ft = getattr(K, "fields", {}).get(sym.prop) if K is not None else None
        if raw_ft in self.refinements:
            self._emit_refinement_value_check(new_val, raw_ft, span)
        rules = self.kind_active_rules.get(kname, [])
        relevant = [
            r for r in rules
            if (getattr(r, "prop", None) == sym.prop or sym.prop in (getattr(r, "props", ()) or ()))
            and not (getattr(r, "line", None) is not None and id(r.line) in self.rule_line_ids and id(r.line) not in self.activated_rule_lines and self.rule_line_ids)
        ]
        if relevant:
            field_vals: dict[str, Value] = {}
            field_ivs: dict[str, _Interval | None] = {}
            for fn, ft, fp, _ in layout.fields:
                if fn == sym.prop:
                    field_vals[fn] = new_val
                    field_ivs[fn] = self._interval_of(new_val)
                else:
                    riv = self.kind_rule_intervals.get(kname, {}).get(fn) if self.use_proof_facts else None
                    field_vals[fn] = self.value(
                        ft, span, "get_field",
                        (target_val, Literal("field", fn), Literal("permanent", bool(fp and self.use_proof_facts))),
                        interval=riv,
                    )
                    field_ivs[fn] = riv
            is_secret = sym.prop in getattr(K, "private_fields", ()) if K is not None else False
            old_val: Value | None = None
            for rule in relevant:
                if self._rule_holds_statically(rule, kname, field_ivs):
                    continue
                if not is_secret and old_val is None:
                    old_val = self.value(
                        ftype, span, "get_field",
                        (target_val, Literal("field", sym.prop), Literal("permanent", False)),
                    )
                cond_val = self._emit_rule_cond(rule.sym, field_vals, span)
                ok_id = self.new_block_id()
                fail_id = self.new_block_id()
                self.finish(Instruction("branch", None, (cond_val, Literal("block", ok_id), Literal("block", fail_id)), span))
                self.start(fail_id)
                msg = f'That would break a rule: "{rule.text}"'
                if is_secret:
                    self.emit_fail_message(
                        msg,
                        span,
                        line=getattr(sym, "line", None),
                        hint="A private property cannot be shown in this error message.",
                        teach="rule_broken",
                    )
                else:
                    self.emit_fail_field(
                        target_val,
                        msg,
                        old_val,
                        new_val,
                        sym.prop,
                        span,
                        line=getattr(sym, "line", None),
                        teach="rule_broken",
                    )
                self.jump_to(ok_id, span)
                self.start(ok_id)
        self.instructions.append(Instruction("set_field", None, (target_val, Literal("field", sym.prop), new_val), span))
        self.spans.append(span)

    def lower_sym(self, sym, span):
        from ..compiler import SOutput
        from ..prover import SAssign, SCall, SCreate, SIf, SLoop, SNoop, SPromise, SRefinementCheck, SReturn, SSeedRandom, SSeq

        if self.block_terminated:
            return
        own_line = getattr(sym, "line", None)
        own_span = _span(own_line, self.source) if own_line is not None else span
        prev_line = self.current_line
        if own_line is not None:
            self.current_line = own_line
        try:
            self._lower_sym_inner(sym, span, own_span)
        except UnsupportedSemanticsError as error:
            if error.line is None:
                error.line = self.current_line
            raise
        finally:
            self.current_line = prev_line

    def _lower_sym_inner(self, sym, span, own_span):
        from ..compiler import SOutput
        from ..prover import SAssign, SCall, SCreate, SIf, SLoop, SNoop, SPromise, SRefinementCheck, SReturn, SSeedRandom, SSeq, detail_of

        if detail_of(sym).get("sentence") == "transfer":
            raise UnsupportedSemanticsError(f'"Transfer" is not supported at {own_span.source}:{own_span.line}.')
        if isinstance(sym, SSeq):
            for child in sym.steps:
                if self.block_terminated:
                    break
                self.lower_sym(child, own_span)
            return
        if isinstance(sym, SCreate):
            self.lower_create(sym, own_span)
            return
        if isinstance(sym, SReturn):
            if self.active_procs:
                raise UnsupportedSemanticsError(f"Early return inside an inlined verb is not supported at {own_span.source}:{own_span.line}.")
            if self.return_type == "nothing":
                if getattr(sym, "expr", None) is not None:
                    raise UnsupportedSemanticsError(f"Void function returns a value at {own_span.source}:{own_span.line}.")
                self.finish(Instruction("return", None, (), own_span))
                self.block_terminated = True
                return
            if getattr(sym, "expr", None) is None:
                raise UnsupportedSemanticsError(f"Missing return expression at {own_span.source}:{own_span.line}.")
            val = self.expression(sym.expr, own_span)
            if val.type != self.return_type:
                raise UnsupportedSemanticsError(f"Return type mismatch at {own_span.source}:{own_span.line}: expected {self.return_type}, got {val.type}.")
            self.return_intervals.append(self._interval_of(val))
            self.finish(Instruction("return", None, (val,), own_span))
            self.block_terminated = True
            return
        if isinstance(sym, SRefinementCheck):
            self.lower_refinement_check(sym, own_span)
            return
        if isinstance(sym, SCall):
            self.lower_call(sym, own_span)
            return
        if isinstance(sym, SAssign):
            if sym.target_kind == "field":
                self.lower_field_assign(sym, own_span)
                return
            if sym.target_kind != "var":
                raise UnsupportedSemanticsError(f"Unsupported assignment target {sym.target_kind!r} at {span.source}:{span.line}.")
            if sym.expr is None:
                raise UnsupportedSemanticsError(f"Assignment without a compiled value at {span.source}:{span.line}.")
            result = self.expression(sym.expr, span)
            resolved_want, ref_iv = self._resolve_numeric_refinement(sym.val_type) if sym.val_type else (None, None)
            if sym.val_type and resolved_want != result.type:
                raise UnsupportedSemanticsError(f"Assignment type mismatch at {span.source}:{span.line}: expected {sym.val_type}, got {result.type}.")
            elim_note = self.eliminated_refinement_note
            self.eliminated_refinement_note = None
            if result.type == _NUM and self.use_proof_facts:
                merged_iv = self._interval_of(result)
                if ref_iv is not None:
                    merged_iv = _interval_intersect(merged_iv, ref_iv)
                elif sym.target in self.slot_refinements:
                    _, existing_ref_iv = self._resolve_numeric_refinement(self.slot_refinements[sym.target])
                    if existing_ref_iv is not None:
                        merged_iv = _interval_intersect(merged_iv, existing_ref_iv)
                if elim_note is not None and merged_iv is not None:
                    merged_iv = replace(merged_iv, provenance=_dedup_provenance(merged_iv.provenance + (elim_note,)))
                if merged_iv is not None and merged_iv.provenance:
                    needs_copy = any(
                        ins.result is not None and ins.result.id == result.id and ins.opcode not in {"const", "copy", "add", "sub", "mul", "div", "neg", "abs"}
                        for ins in self.instructions
                    )
                    if needs_copy or result.id not in {ins.result.id for ins in self.instructions if ins.result is not None}:
                        result = self.value(_NUM, span, "copy", (result,), interval=merged_iv)
                    else:
                        self.intervals[result.id] = merged_iv
                    eliminated = ("refinement_check",) if elim_note is not None else ()
                    self._attach_interval_fact(result, merged_iv, eliminated)
                    self.slot_intervals[sym.target] = merged_iv
                elif merged_iv is not None:
                    self.slot_intervals[sym.target] = merged_iv
                else:
                    self.slot_intervals.pop(sym.target, None)
                if sym.val_type and sym.val_type in self.refinements:
                    self.slot_refinements[sym.target] = sym.val_type
            else:
                self.slot_intervals.pop(sym.target, None)
                if result.type == _NUM and sym.val_type and sym.val_type in self.refinements:
                    self.slot_refinements[sym.target] = sym.val_type
            self.values[sym.target] = result
            return
        if isinstance(sym, SIf):
            self.lower_if(sym, own_span)
            return
        if isinstance(sym, SLoop):
            if sym.kind == "while" and sym.cond is not None:
                self.lower_while(sym, own_span)
                return
            if sym.kind != "repeat" or sym.count_expr is None:
                raise UnsupportedSemanticsError(f"Only Repeat and While loops are supported at {own_span.source}:{own_span.line}.")
            self.lower_repeat(sym, own_span)
            return
        if isinstance(sym, SPromise):
            if not self.use_proof_facts:
                return
            fact = self.proof_facts.get(self.current_step_index)
            if (fact is not None and self.promise_steps.get(self.current_step_index) is sym
                    and fact.promise is sym and fact.condition is sym.cond
                    and fact.status == "holds" and fact.scope == "main" and not fact.assumptions):
                slots = dict(self.values)
                values = {slot: slots.get(slot) for slot in fact.subjects}
                if any(value is None for value in values.values()):
                    raise UnsupportedSemanticsError(f"A verified proof subject has no compiled value at {own_span.source}:{own_span.line}.")
                instructions = [ins for block in self.blocks for ins in block.instructions] + self.instructions
                fingerprints = {slot: _value_fingerprint(value, instructions) for slot, value in values.items()}
                self.pending_facts.append((fact, values, fingerprints))
                ltext = getattr(sym.line, "text", "").strip() if sym.line is not None else ""
                extracted = _extract_cond_intervals(sym.cond, "promise", own_span.line, ltext)
                for slot, iv in extracted.items():
                    self._constrain_slot(slot, iv)
                return
            if self._is_verified_line(sym.line, sym.cond):
                ltext = getattr(sym.line, "text", "").strip() if sym.line is not None else ""
                extracted = _extract_cond_intervals(sym.cond, "promise", own_span.line, ltext)
                if extracted:
                    for slot, iv in extracted.items():
                        self._constrain_slot(slot, iv)
                    return
            raise UnsupportedSemanticsError(f"The compiled promise has no supported verified proof fact at {own_span.source}:{own_span.line}.")
        if isinstance(sym, SSeedRandom):
            raise UnsupportedSemanticsError(f"Random seed mutation is not supported in native ES-IR at {own_span.source}:{own_span.line}.")
        if isinstance(sym, SOutput):
            if sym.to_error:
                raise UnsupportedSemanticsError(f"Writing to the error stream is not supported at {span.source}:{span.line}.")
            if len(sym.exprs) != 1:
                raise UnsupportedSemanticsError(f"Only one scalar Say value is supported at {span.source}:{span.line}.")
            result = self.expression(sym.exprs[0], span)
            resolved_out, _ = self._resolve_numeric_refinement(sym.value_type)
            if resolved_out != result.type:
                raise UnsupportedSemanticsError(f"Say type mismatch at {span.source}:{span.line}.")
            if result.type == _PERCENT:
                raise UnsupportedSemanticsError(f"Percent formatting is not supported in native ES-IR at {span.source}:{span.line}.")
            self.instructions.append(Instruction("output", None, (result,), span, ("io",)))
            self.spans.append(span)
            self.effects.add("io")
            return
        if isinstance(sym, SNoop):
            step_line = getattr(sym, "line", None)
            if step_line is not None and id(step_line) in self.rule_line_ids:
                self.activated_rule_lines.add(id(step_line))
                return
            if self.current_step_index >= 0 and self.compiler is not None:
                raw_step = getattr(self, "_current_raw_step", None)
                raw_line = getattr(raw_step, "line", None)
                if raw_line is not None and id(raw_line) in self.rule_line_ids:
                    self.activated_rule_lines.add(id(raw_line))
                    return
            raise UnsupportedSemanticsError(f"An unclassified compiler no-op may have runtime effects; refusing native lowering at {own_span.source}:{own_span.line}.")
        raise UnsupportedSemanticsError(f"Unsupported compiled statement {type(sym).__name__} at {span.source}:{span.line}.")

    def new_block_id(self):
        block_id = f"b{self.next_block}"
        self.next_block += 1
        return block_id

    def start(self, block_id):
        self.block_id = block_id
        self.instructions = []
        self.block_terminated = False

    def finish(self, terminator):
        self.blocks.append(Block(self.block_id, tuple(self.instructions), terminator))
        self.block_terminated = True

    def jump_to(self, target, span):
        self.finish(Instruction("jump", None, (Literal("block", target),), span))

    def lower_if(self, sym, span):
        if not sym.branches:
            raise UnsupportedSemanticsError(f"An empty conditional is not supported at {span.source}:{span.line}.")
        if any(condition is None for condition, _ in sym.branches):
            raise UnsupportedSemanticsError(f"An unconditional or implicit conditional branch is not supported at {span.source}:{span.line}.")
        base_values = dict(self.values)
        base_slot_intervals = dict(self.slot_intervals)
        base_intervals = dict(self.intervals)
        merge_id = self.new_block_id()
        incoming = []
        branches = list(sym.branches)
        is_top_level = self.control_depth == 0 and self.top_level_direct_if
        accumulated_else_intervals = dict(base_slot_intervals)
        for index, (condition, body) in enumerate(branches):
            cond_value = self.expression(condition, span)
            body_id = self.new_block_id()
            false_id = self.new_block_id()
            cond_line = getattr(condition, "line", None) or getattr(sym, "line", None)
            branch_span = _span(cond_line, self.source) if cond_line is not None else span
            line_text = getattr(cond_line, "text", "").strip() if cond_line is not None else f"If condition on line {branch_span.line}"
            proof_facts = self.matching_proof_facts(condition, branch_span) if is_top_level else ()
            self.finish(Instruction("branch", None,
                                    (cond_value, Literal("block", body_id), Literal("block", false_id)),
                                    branch_span, proof_facts=proof_facts))
            self.start(body_id)
            self.values = dict(base_values)
            self.slot_intervals = dict(accumulated_else_intervals)
            self.intervals = dict(base_intervals)
            then_facts = _extract_cond_intervals(condition, "branch_condition", branch_span.line, line_text, negated=False)
            for slot, iv in then_facts.items():
                self._constrain_slot(slot, iv)
            self.control_depth += 1
            self.lower_children(body, span)
            self.control_depth -= 1
            if not self.block_terminated:
                body_values = dict(self.values)
                body_slot_iv = dict(self.slot_intervals)
                body_exit = self.block_id
                self.jump_to(merge_id, span)
                incoming.append((body_exit, body_values, body_slot_iv))
            else_facts = _extract_cond_intervals(condition, "branch_condition", branch_span.line, f"Otherwise ({line_text})", negated=True)
            for slot, iv in else_facts.items():
                if slot in base_values and base_values[slot].type == _NUM:
                    cur = accumulated_else_intervals.get(slot) or base_intervals.get(base_values[slot].id)
                    merged_else = _interval_intersect(cur, iv)
                    if merged_else is not None:
                        accumulated_else_intervals[slot] = merged_else
            self.start(false_id)
            self.values = dict(base_values)
            self.slot_intervals = dict(accumulated_else_intervals)
            self.intervals = dict(base_intervals)
            for slot, iv in accumulated_else_intervals.items():
                if slot in self.values and self.values[slot].type == _NUM:
                    self.intervals[self.values[slot].id] = iv
        self.control_depth += 1
        self.lower_children(sym.else_steps, span)
        self.control_depth -= 1
        if not self.block_terminated:
            else_values = dict(self.values)
            else_slot_iv = dict(self.slot_intervals)
            else_exit = self.block_id
            self.jump_to(merge_id, span)
            incoming.append((else_exit, else_values, else_slot_iv))
        if not incoming:
            self.block_terminated = True
            return
        self.start(merge_id)
        merged = {}
        merged_slot_iv = {}
        self.intervals.update(base_intervals)
        slots = set.intersection(*(set(values) for _, values, _ in incoming)) if incoming else set()
        for slot in sorted(slots, key=str):
            values = [(pred, env[slot]) for pred, env, _ in incoming]
            distinct = {value.id for _, value in values}
            if len(distinct) == 1:
                merged[slot] = values[0][1]
                if slot in base_slot_intervals:
                    merged_slot_iv[slot] = base_slot_intervals[slot]
                continue
            type_ = values[0][1].type
            if any(value.type != type_ for _, value in values):
                raise UnsupportedSemanticsError(f"Conditional assigns incompatible types to {slot!r} at {span.source}:{span.line}.")
            phi = Value(f"v{self.next_value}", type_)
            self.next_value += 1
            phi_iv = None
            phi_facts = ()
            if type_ == _NUM:
                in_ivs = [s_iv.get(slot) or self.intervals.get(env[slot].id) for _, env, s_iv in incoming]
                joined = _interval_join(in_ivs)
                if joined is not None:
                    phi_iv = joined
                    self.intervals[phi.id] = joined
                    merged_slot_iv[slot] = joined
                    if joined.provenance and (_interval_fits_i64(joined) or joined.nonzero):
                        phi_facts = (_build_interval_fact(phi.id, joined, (), {}),)
            self.instructions.append(Instruction("phi", phi, (), span, incoming=tuple(values), proof_facts=phi_facts))
            self.spans.append(span)
            merged[slot] = phi
        self.values = merged
        self.slot_intervals = merged_slot_iv
        if is_top_level:
            self.pending_facts.clear()

    def matching_proof_facts(self, condition, span):
        from .._proof_facts import canonical_predicate

        predicate = canonical_predicate(condition)
        if predicate is None or not _simple_proof_predicate(predicate):
            return ()
        matched = []
        for fact, original_values, original_fingerprints in self.pending_facts:
            if (fact.step_index >= self.current_step_index or fact.line >= span.line
                    or fact.source != span.source or fact.scope != "main" or fact.status != "holds"
                    or fact.assumptions or fact.predicate != predicate):
                continue
            if not fact.subjects or any(
                original_values.get(slot) is None
                or self.values.get(slot) is None
                or original_values[slot].id != self.values[slot].id
                or original_fingerprints.get(slot) != _value_fingerprint(
                    self.values[slot], [ins for block in self.blocks for ins in block.instructions] + self.instructions
                )
                for slot in fact.subjects
            ):
                continue
            matched.append({
                "source": fact.source,
                "scope": fact.scope,
                "step_index": fact.step_index,
                "line": fact.line,
                "status": fact.status,
                "assumptions": tuple(fact.assumptions),
                "subjects": tuple(fact.subjects),
                "value_ids": {slot: original_values[slot].id for slot in fact.subjects},
                "value_fingerprints": dict(original_fingerprints),
                "predicate": _plain(fact.predicate),
            })
        return tuple(matched)

    def lower_children(self, children, default_span):
        for child in children:
            if self.block_terminated:
                break
            child_span = _span(getattr(child, "line", None), self.source) if getattr(child, "line", None) is not None else default_span
            self.lower_sym(child, child_span)

    def _verified_loop_invariants(self, sym) -> dict[str, _Interval]:
        if not self.use_proof_facts:
            return {}
        inv_line = getattr(sym, "inv_line", None)
        if inv_line is None or not self._is_verified_line(inv_line):
            return {}
        clauses = getattr(sym, "inv_clauses", ())
        merged: dict[str, _Interval] = {}
        if clauses:
            for clause_sym, clause_line in clauses:
                ln = clause_line or inv_line
                if clause_line is not None and not self._is_verified_line(clause_line):
                    continue
                extracted = _extract_cond_intervals(
                    clause_sym, "loop_invariant", getattr(ln, "number", 1), getattr(ln, "text", "").strip()
                )
                for slot, iv in extracted.items():
                    if slot in merged:
                        joined = _interval_intersect(merged[slot], iv)
                        if joined is not None:
                            merged[slot] = joined
                    else:
                        merged[slot] = iv
        elif getattr(sym, "inv_sym", None) is not None:
            merged = _extract_cond_intervals(
                sym.inv_sym, "loop_invariant", getattr(inv_line, "number", 1), getattr(inv_line, "text", "").strip()
            )
        return merged

    def _field_interval(self, node) -> _Interval | None:
        from ..prover import SField, SVar

        if not self.use_proof_facts or not isinstance(node, SField) or not isinstance(node.target, SVar):
            return None
        target_val = self.values.get(node.target.slot)
        if target_val is None or not is_thing_type(target_val.type):
            return None
        kname = thing_kind_name(target_val.type)
        return self.kind_rule_intervals.get(kname, {}).get(node.prop)

    def _eval_sym_interval(self, node, slot_ivs: Mapping[str, _Interval]) -> _Interval | None:
        from ..prover import SAbs, SBin, SConst, SField, SNeg, SVar

        if isinstance(node, SConst) and node.type_ == _NUM and not isinstance(node.value, bool) and isinstance(node.value, (int, Fraction)):
            return _interval_from_const(node.value)
        if isinstance(node, SVar):
            if node.slot in slot_ivs:
                return slot_ivs[node.slot]
            if node.slot in self.values:
                return self.intervals.get(self.values[node.slot].id)
            return None
        if isinstance(node, SField):
            return self._field_interval(node)
        if isinstance(node, SBin) and node.op in {"+", "-", "*"}:
            op = {"+": "add", "-": "sub", "*": "mul"}[node.op]
            return _interval_binary(op, self._eval_sym_interval(node.left, slot_ivs), self._eval_sym_interval(node.right, slot_ivs))
        if isinstance(node, SNeg):
            return _interval_unary("neg", self._eval_sym_interval(node.inner, slot_ivs))
        if isinstance(node, SAbs):
            return _interval_unary("abs", self._eval_sym_interval(node.inner, slot_ivs))
        return None

    def _verified_loop_measure(self, sym, base_slot_iv: Mapping[str, _Interval]) -> tuple[object, object, int | None] | None:
        if not self.use_proof_facts or self.allow_assumptions:
            return None
        dec_list = getattr(sym, "decreases_exprs", ())
        if not dec_list:
            return None
        for d_expr, d_line in dec_list:
            if d_expr is None or d_line is None:
                continue
            if not self._is_verified_line(d_line):
                continue
            init_iv = self._eval_sym_interval(d_expr, base_slot_iv)
            max_iters: int | None = None
            if init_iv is not None and init_iv.hi is not None and init_iv.hi >= 0:
                max_iters = math.floor(init_iv.hi) + 1
            return d_expr, d_line, max_iters
        return None

    def _slot_loop_preserves_whole(self, slot: str, body, whole_slots: set[str]) -> bool:
        from ..prover import SAbs, SAssign, SBin, SConst, SField, SIf, SLoop, SNeg, SSeq, SVar

        def expr_is_whole(expr) -> bool:
            if isinstance(expr, SConst) and expr.type_ == _NUM:
                return not isinstance(expr.value, bool) and isinstance(expr.value, (int, Fraction)) and Fraction(expr.value).denominator == 1
            if isinstance(expr, SVar):
                if expr.slot in whole_slots:
                    return True
                _, ref_iv = self._resolve_numeric_refinement(expr.type_)
                return bool(ref_iv and ref_iv.whole)
            if isinstance(expr, SField) and isinstance(expr.target, SVar):
                target_val = self.values.get(expr.target.slot)
                if target_val is not None and is_thing_type(target_val.type):
                    kname = thing_kind_name(target_val.type)
                    K = self.compiler.kinds.get(kname) if self.compiler is not None else None
                    raw_ft = getattr(K, "fields", {}).get(expr.prop) if K is not None else None
                    if raw_ft is not None:
                        _, ref_iv = self._resolve_numeric_refinement(raw_ft)
                        if ref_iv is not None and ref_iv.whole:
                            return True
                    riv = self.kind_rule_intervals.get(kname, {}).get(expr.prop)
                    if riv is not None and riv.whole:
                        return True
                return False
            if isinstance(expr, SBin) and expr.op in {"+", "-", "*"}:
                return expr_is_whole(expr.left) and expr_is_whole(expr.right)
            if isinstance(expr, (SNeg, SAbs)):
                return expr_is_whole(expr.inner)
            return False

        def walk(steps) -> bool:
            for st in steps:
                if isinstance(st, SAssign) and st.target_kind == "var" and st.target == slot:
                    if st.expr is None or not expr_is_whole(st.expr):
                        return False
                elif isinstance(st, SSeq):
                    if not walk(st.steps):
                        return False
                elif isinstance(st, SIf):
                    for _, branch_body in st.branches:
                        if not walk(branch_body):
                            return False
                    if not walk(st.else_steps):
                        return False
                elif isinstance(st, SLoop):
                    if not walk(st.body):
                        return False
            return True

        return slot in whole_slots and walk(body)

    def _repeat_accumulator_interval(
        self,
        slot: str,
        sym,
        count: int,
        init_iv: _Interval | None,
        base_slot_iv: dict[str, _Interval],
        carried: set[str],
        loop_text: str,
        span: Span,
        *,
        origin: str = "repeat_count",
        origin_line: int | None = None,
        carried_bounds: Mapping[str, _Interval] | None = None,
    ) -> _Interval | None:
        from ..prover import SAbs, SAssign, SBin, SConst, SField, SIf, SLoop, SNeg, SSeq, SVar

        if init_iv is None or init_iv.lo is None or init_iv.hi is None:
            return None
        deltas: list[_Interval] = []
        extra_bounds = dict(carried_bounds or {})

        def eval_delta(node) -> _Interval | None:
            if isinstance(node, SConst) and node.type_ == _NUM and not isinstance(node.value, bool) and isinstance(node.value, (int, Fraction)):
                return _interval_from_const(node.value)
            if isinstance(node, SVar):
                if node.slot == slot:
                    return None
                if node.slot not in carried:
                    return base_slot_iv.get(node.slot) or (self.intervals.get(self.values[node.slot].id) if node.slot in self.values else None)
                if node.slot in extra_bounds:
                    return extra_bounds[node.slot]
                return None
            if isinstance(node, SField):
                if isinstance(node.target, SVar) and node.target.slot not in carried:
                    return self._field_interval(node)
                return None
            if isinstance(node, SBin) and node.op in {"+", "-", "*"}:
                op = {"+": "add", "-": "sub", "*": "mul"}[node.op]
                return _interval_binary(op, eval_delta(node.left), eval_delta(node.right))
            if isinstance(node, SNeg):
                return _interval_unary("neg", eval_delta(node.inner))
            if isinstance(node, SAbs):
                return _interval_unary("abs", eval_delta(node.inner))
            return None

        def peel_slot(node) -> list[tuple[int, object]] | None:
            if isinstance(node, SVar) and node.slot == slot:
                return []
            if isinstance(node, SBin) and node.op == "+":
                left_terms = peel_slot(node.left)
                if left_terms is not None:
                    return left_terms + [(1, node.right)]
                right_terms = peel_slot(node.right)
                if right_terms is not None:
                    return right_terms + [(1, node.left)]
                return None
            if isinstance(node, SBin) and node.op == "-":
                left_terms = peel_slot(node.left)
                if left_terms is not None:
                    return left_terms + [(-1, node.right)]
                return None
            return None

        def collect(steps) -> bool:
            for st in steps:
                if isinstance(st, SAssign) and st.target_kind == "var" and st.target == slot:
                    terms = peel_slot(st.expr)
                    if not terms:
                        return False
                    total_d: _Interval | None = None
                    for sign, term in terms:
                        t_iv = eval_delta(term)
                        if t_iv is None or t_iv.lo is None or t_iv.hi is None:
                            return False
                        if sign < 0:
                            t_iv = _interval_unary("neg", t_iv)
                        total_d = t_iv if total_d is None else _interval_binary("add", total_d, t_iv)
                        if total_d is None or total_d.lo is None or total_d.hi is None:
                            return False
                    deltas.append(total_d)
                elif isinstance(st, SSeq):
                    if not collect(st.steps):
                        return False
                elif isinstance(st, (SIf, SLoop)):
                    if slot in _assigned_slots(st.body if isinstance(st, SLoop) else sum((b for _, b in st.branches), ()) + st.else_steps):
                        return False
            return True

        if not collect(sym.body) or len(deltas) != 1:
            return None
        step_iv = deltas[0]
        lnum = origin_line if origin_line is not None else span.line
        prov = _dedup_provenance(init_iv.provenance + step_iv.provenance + ((origin, lnum, loop_text),))
        total_lo = init_iv.lo + count * min(Fraction(0), step_iv.lo)
        total_hi = init_iv.hi + count * max(Fraction(0), step_iv.hi)
        return _tighten_interval(_Interval(
            total_lo, init_iv.lo_inclusive and step_iv.lo_inclusive,
            total_hi, init_iv.hi_inclusive and step_iv.hi_inclusive,
            init_iv.whole and step_iv.whole,
            False,
            prov,
        ))

    def lower_while(self, sym, span):
        from ..compiler import LOOP_LIMIT
        from ..prover import SNot, SVar

        loop_line = getattr(sym, "line", None)
        loop_text = getattr(loop_line, "text", "").strip() if loop_line is not None else "While loop"
        carried_slots = _assigned_slots(sym.body)
        base_values = dict(self.values)
        base_slot_iv = dict(self.slot_intervals)
        carried_set = {slot for slot in carried_slots if slot in base_values}
        carried_slots = sorted(carried_set, key=str)
        inv_map = self._verified_loop_invariants(sym)
        measure_info = self._verified_loop_measure(sym, base_slot_iv)
        if measure_info is None:
            self.has_unproved_while = True
        needs_turn_limit = not (
            self.use_proof_facts
            and measure_info is not None
            and measure_info[2] is not None
            and measure_info[2] <= LOOP_LIMIT
        )

        whole_slots = {
            slot for slot, val in base_values.items()
            if val.type == _NUM and (
                (base_slot_iv.get(slot) or self.intervals.get(val.id)) is not None
                and (base_slot_iv.get(slot) or self.intervals.get(val.id)).whole
            )
        }
        preserved_whole = {
            slot for slot in carried_slots
            if self._slot_loop_preserves_whole(slot, sym.body, whole_slots)
        }

        turn_zero = None
        turn_one = None
        turn_limit_val = None
        turn_prov = (("repeat_count", span.line, loop_text),)
        if needs_turn_limit:
            tz_iv = _interval_from_const(Fraction(0), turn_prov)
            to_iv = _interval_from_const(Fraction(1), turn_prov)
            tl_iv = _interval_from_const(Fraction(LOOP_LIMIT), turn_prov)
            turn_zero = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),), interval=tz_iv)
            self._attach_interval_fact(turn_zero, tz_iv)
            turn_one = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(1)),), interval=to_iv)
            self._attach_interval_fact(turn_one, to_iv)
            turn_limit_val = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(LOOP_LIMIT)),), interval=tl_iv)
            self._attach_interval_fact(turn_limit_val, tl_iv)

        preheader = self.block_id
        header = self.new_block_id()
        body = self.new_block_id()
        exit_block = self.new_block_id()
        self.jump_to(header, span)

        self.start(header)
        loop_values = {}
        loop_slot_iv: dict[str, _Interval] = {}
        if self.use_proof_facts:
            for slot, iv in base_slot_iv.items():
                if slot not in carried_set:
                    loop_slot_iv[slot] = iv
            for slot, iv in inv_map.items():
                if slot not in carried_set and slot in base_values and base_values[slot].type == _NUM:
                    cur = loop_slot_iv.get(slot) or self.intervals.get(base_values[slot].id)
                    merged = _interval_intersect(cur, iv)
                    if merged is not None:
                        loop_slot_iv[slot] = merged
                        self.intervals[base_values[slot].id] = merged

        carried_bounds: dict[str, _Interval] = {}
        if self.use_proof_facts:
            for slot in carried_slots:
                if base_values[slot].type != _NUM:
                    continue
                civ: _Interval | None = None
                if slot in inv_map:
                    civ = inv_map[slot]
                if slot in self.slot_refinements:
                    _, ref_iv = self._resolve_numeric_refinement(self.slot_refinements[slot])
                    civ = _interval_intersect(civ, ref_iv)
                if measure_info is not None:
                    d_expr, d_line, max_iters = measure_info
                    d_lnum = getattr(d_line, "number", span.line)
                    d_text = getattr(d_line, "text", "").strip() or loop_text
                    if isinstance(d_expr, SVar) and d_expr.slot == slot:
                        init_iv = base_slot_iv.get(slot) or self.intervals.get(base_values[slot].id)
                        if init_iv is not None and init_iv.hi is not None:
                            m_prov = _dedup_provenance(init_iv.provenance + (("loop_measure", d_lnum, d_text),))
                            m_iv = _tighten_interval(_Interval(
                                Fraction(0), True, init_iv.hi, init_iv.hi_inclusive,
                                slot in preserved_whole, False, m_prov,
                            ))
                            civ = _interval_intersect(civ, m_iv)
                if civ is not None and slot in preserved_whole and not civ.whole:
                    civ = _tighten_interval(replace(civ, whole=True))
                if civ is not None:
                    carried_bounds[slot] = civ

        phi_nodes = []
        turn_phi_val = None
        turn_phi_node = None
        if needs_turn_limit:
            turn_phi_val = Value(f"v{self.next_value}", _NUM)
            self.next_value += 1
            t_iv = _tighten_interval(_Interval(Fraction(0), True, Fraction(LOOP_LIMIT), True, True, False, turn_prov))
            self.intervals[turn_phi_val.id] = t_iv
            t_facts = (_build_interval_fact(turn_phi_val.id, t_iv, (), {}),)
            turn_phi_node = Instruction("phi", turn_phi_val, (), span, proof_facts=t_facts)
            phi_nodes.append(turn_phi_node)
        for slot in carried_slots:
            value = Value(f"v{self.next_value}", base_values[slot].type)
            self.next_value += 1
            loop_values[slot] = value
            carried_iv: _Interval | None = None
            if value.type == _NUM and self.use_proof_facts:
                carried_iv = carried_bounds.get(slot)
                if measure_info is not None:
                    _d_expr, d_line, max_iters = measure_info
                    if max_iters is not None:
                        d_lnum = getattr(d_line, "number", span.line)
                        d_text = getattr(d_line, "text", "").strip() or loop_text
                        acc_iv = self._repeat_accumulator_interval(
                            slot, sym, max_iters,
                            base_slot_iv.get(slot) or self.intervals.get(base_values[slot].id),
                            base_slot_iv, carried_set, d_text, span,
                            origin="loop_measure",
                            origin_line=d_lnum,
                            carried_bounds=carried_bounds,
                        )
                        if acc_iv is not None:
                            carried_iv = _interval_intersect(carried_iv, acc_iv)
                if carried_iv is not None and slot in preserved_whole and not carried_iv.whole:
                    carried_iv = _tighten_interval(replace(carried_iv, whole=True))
                if carried_iv is not None:
                    self.intervals[value.id] = carried_iv
                    loop_slot_iv[slot] = carried_iv
            elif value.type == _NUM and not self.use_proof_facts and slot in preserved_whole:
                w_iv = _Interval(None, True, None, True, True, False, ())
                self.intervals[value.id] = w_iv
                loop_slot_iv[slot] = w_iv
            phi_facts = ()
            if carried_iv is not None and carried_iv.provenance and (_interval_fits_i64(carried_iv) or carried_iv.nonzero):
                phi_facts = (_build_interval_fact(value.id, carried_iv, (), {}),)
            phi_nodes.append(Instruction("phi", value, (), span, proof_facts=phi_facts))

        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        self.instructions.extend(phi_nodes)
        condition = self.expression(sym.cond, span)
        if condition.type != _BOOL:
            raise UnsupportedSemanticsError(f"While condition must be a yes-or-no value at {span.source}:{span.line}.")
        self.finish(Instruction("branch", None, (condition, Literal("block", body), Literal("block", exit_block)), span))
        header_index = len(self.blocks) - 1

        self.start(body)
        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        next_turn = None
        if needs_turn_limit:
            next_t_iv = _tighten_interval(_Interval(Fraction(1), True, Fraction(LOOP_LIMIT + 1), True, True, False, turn_prov))
            next_turn = self.value(_NUM, span, "add", (turn_phi_val, turn_one), interval=next_t_iv)
            self._attach_interval_fact(next_turn, next_t_iv, ("overflow_check",))
            over_limit = self.value(_BOOL, span, "gt", (next_turn, turn_limit_val))
            limit_fail_id = self.new_block_id()
            limit_ok_id = self.new_block_id()
            self.finish(Instruction("branch", None, (over_limit, Literal("block", limit_fail_id), Literal("block", limit_ok_id)), span))
            self.start(limit_fail_id)
            self.emit_fail_message(
                f"This loop has gone round {LOOP_LIMIT:,} times, so I stopped it.",
                span,
                line=loop_line,
                hint="Look at what its condition tests: something in the block has to change it.",
                teach="loop_limit",
            )
            self.jump_to(limit_ok_id, span)
            self.start(limit_ok_id)
        if self.use_proof_facts:
            cond_facts = _extract_cond_intervals(sym.cond, "loop_condition", span.line, loop_text, negated=False)
            for slot, iv in cond_facts.items():
                self._constrain_slot(slot, iv)
        self.control_depth += 1
        self.lower_children(sym.body, span)
        self.control_depth -= 1
        if self.block_terminated:
            raise UnsupportedSemanticsError(f"Early return inside a While loop is not supported in native ES-IR at {span.source}:{span.line}.")
        body_values = dict(self.values)
        latch = self.block_id
        self.jump_to(header, span)
        if len(self.blocks) == 0 or self.blocks[header_index].id != header:
            raise IRValidationError("Internal loop block ordering failure.")
        phis = []
        carried_phis = phi_nodes[1:] if needs_turn_limit else phi_nodes
        if needs_turn_limit:
            phis.append(replace(turn_phi_node, incoming=((preheader, turn_zero), (latch, next_turn))))
        for slot, phi in zip(carried_slots, carried_phis):
            next_value = body_values.get(slot)
            if next_value is None:
                raise UnsupportedSemanticsError(f"Loop body does not preserve carried value {slot!r} at {span.source}:{span.line}.")
            initial_value = base_values[slot]
            phis.append(replace(phi, incoming=((preheader, initial_value), (latch, next_value))))
        header_block = self.blocks[header_index]
        self.blocks[header_index] = replace(header_block, instructions=tuple(phis) + header_block.instructions[len(phi_nodes):])
        self.spans.extend(span for _ in phis)
        self.start(exit_block)
        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        if self.use_proof_facts:
            exit_facts = _extract_cond_intervals(SNot(sym.cond), "loop_condition", span.line, loop_text, negated=False)
            for slot, iv in exit_facts.items():
                self._constrain_slot(slot, iv)
        self.pending_facts.clear()

    def lower_repeat(self, sym, span):
        from ..prover import SConst

        count_sym = sym.count_expr
        loop_line = getattr(sym, "line", None)
        dynamic_count_val = None
        count_bound: Fraction | None = None
        if isinstance(count_sym, SConst):
            count = count_sym.value
            if count_sym.type_ != _NUM or not isinstance(count, (int, Fraction)) or isinstance(count, bool):
                raise UnsupportedSemanticsError(f"Repeat count must be an exact number at {span.source}:{span.line}.")
            count = Fraction(count)
            if count.denominator != 1 or count < 0:
                raise UnsupportedSemanticsError(f"Repeat count must be a nonnegative whole number at {span.source}:{span.line}.")
            if self.parallel_workers > 1 and self._parallel_reduction(sym, count, span):
                return
            count_bound = count
        else:
            dynamic_count_val = self.expression(count_sym, span)
            if dynamic_count_val.type != _NUM:
                raise UnsupportedSemanticsError(f"Repeat count must be a number at {span.source}:{span.line}.")
            c_iv = self._interval_of(dynamic_count_val) if self.use_proof_facts else None
            is_param_count = dynamic_count_val.id in self.param_ids
            has_proved_nonneg = bool(c_iv is not None and c_iv.provenance and c_iv.lo is not None and c_iv.lo >= 0)
            if not is_param_count and not has_proved_nonneg:
                raise UnsupportedSemanticsError(
                    f"Repeat count must be a compiled constant or proved nonnegative count at {span.source}:{span.line}."
                )
            known_nonneg = bool(c_iv is not None and c_iv.lo is not None and c_iv.lo >= 0)
            known_whole = bool(c_iv is not None and c_iv.whole)
            if (c_iv is not None and c_iv.provenance and known_whole and known_nonneg
                    and c_iv.hi is not None and c_iv.hi_inclusive and c_iv.hi <= _I64_MAX):
                count_bound = c_iv.hi
            checks = []
            if not known_nonneg:
                zero_chk = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),))
                checks.append(self.value(_BOOL, span, "ge", (dynamic_count_val, zero_chk)))
            if not known_whole:
                checks.append(self.value(_BOOL, span, "is_whole", (dynamic_count_val,)))
            if checks:
                ok_cond = checks[0]
                for extra in checks[1:]:
                    ok_cond = self.value(_BOOL, span, "and", (ok_cond, extra))
                ok_id = self.new_block_id()
                fail_id = self.new_block_id()
                self.finish(Instruction("branch", None, (ok_cond, Literal("block", ok_id), Literal("block", fail_id)), span))
                self.start(fail_id)
                self.emit_fail_value(
                    dynamic_count_val,
                    " times.",
                    span,
                    line=loop_line,
                    prefix="I can't repeat something ",
                    hint="Repeat takes a whole number that is not negative.",
                    teach="count",
                )
                self.jump_to(ok_id, span)
                self.start(ok_id)
        loop_text = getattr(loop_line, "text", "").strip() if loop_line is not None else (
            f"Repeat {count_bound.numerator} times:" if count_bound is not None else "Repeat loop"
        )
        carried_slots = _assigned_slots(sym.body)
        base_values = dict(self.values)
        base_slot_iv = dict(self.slot_intervals)
        carried_set = {slot for slot in carried_slots if slot in base_values}
        carried_slots = sorted(carried_set, key=str)
        inv_map = self._verified_loop_invariants(sym)

        whole_slots = {
            slot for slot, val in base_values.items()
            if val.type == _NUM and (
                (base_slot_iv.get(slot) or self.intervals.get(val.id)) is not None
                and (base_slot_iv.get(slot) or self.intervals.get(val.id)).whole
            )
        }
        preserved_whole = {
            slot for slot in carried_slots
            if self._slot_loop_preserves_whole(slot, sym.body, whole_slots)
        }

        bounded_counter = count_bound is not None
        repeat_prov = (("repeat_count", span.line, loop_text),) if (self.use_proof_facts and bounded_counter) else ()
        zero_iv = _interval_from_const(Fraction(0), repeat_prov)
        one_iv = _interval_from_const(Fraction(1), repeat_prov)
        if dynamic_count_val is None:
            count_val_iv = _interval_from_const(count_bound, repeat_prov)
            count_value = self.value(_NUM, span, "const", (Literal(_NUM, count_bound),), interval=count_val_iv)
            if self.use_proof_facts and _interval_fits_i64(count_val_iv):
                self._attach_interval_fact(count_value, count_val_iv)
        else:
            count_value = dynamic_count_val
        zero = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),), interval=zero_iv)
        if self.use_proof_facts and bounded_counter:
            self._attach_interval_fact(zero, zero_iv)
        one = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(1)),), interval=one_iv)
        if self.use_proof_facts and bounded_counter:
            self._attach_interval_fact(one, one_iv)

        preheader = self.block_id
        header = self.new_block_id()
        body = self.new_block_id()
        exit_block = self.new_block_id()
        self.jump_to(header, span)

        self.start(header)
        counter = Value(f"v{self.next_value}", _NUM)
        self.next_value += 1
        counter_header_iv = _tighten_interval(_Interval(Fraction(0), True, count_bound, True, True, False, repeat_prov)) if (self.use_proof_facts and bounded_counter) else None
        counter_body_iv = _tighten_interval(_Interval(Fraction(0), True, max(Fraction(0), count_bound - 1), True, True, False, repeat_prov)) if (self.use_proof_facts and bounded_counter) else None
        counter_facts = (_build_interval_fact(counter.id, counter_header_iv, (), {}),) if (counter_header_iv is not None and _interval_fits_i64(counter_header_iv)) else ()
        phi_nodes = [Instruction("phi", counter, (), span, proof_facts=counter_facts)]
        if counter_header_iv is not None:
            self.intervals[counter.id] = counter_header_iv

        loop_values = {}
        loop_slot_iv: dict[str, _Interval] = {}
        if self.use_proof_facts:
            for slot, iv in base_slot_iv.items():
                if slot not in carried_set:
                    loop_slot_iv[slot] = iv
            for slot, iv in inv_map.items():
                if slot not in carried_set and slot in base_values and base_values[slot].type == _NUM:
                    cur = loop_slot_iv.get(slot) or self.intervals.get(base_values[slot].id)
                    merged = _interval_intersect(cur, iv)
                    if merged is not None:
                        loop_slot_iv[slot] = merged
                        self.intervals[base_values[slot].id] = merged

        for slot in carried_slots:
            value = Value(f"v{self.next_value}", base_values[slot].type)
            self.next_value += 1
            loop_values[slot] = value
            carried_iv: _Interval | None = None
            if value.type == _NUM and self.use_proof_facts:
                if slot in inv_map:
                    carried_iv = inv_map[slot]
                if slot in self.slot_refinements:
                    _, ref_iv = self._resolve_numeric_refinement(self.slot_refinements[slot])
                    carried_iv = _interval_intersect(carried_iv, ref_iv)
                if bounded_counter:
                    acc_iv = self._repeat_accumulator_interval(
                        slot, sym, count_bound.numerator,
                        base_slot_iv.get(slot) or self.intervals.get(base_values[slot].id),
                        base_slot_iv, carried_set, loop_text, span,
                    )
                    if acc_iv is not None:
                        carried_iv = _interval_intersect(carried_iv, acc_iv)
                if carried_iv is not None and slot in preserved_whole and not carried_iv.whole:
                    carried_iv = _tighten_interval(replace(carried_iv, whole=True))
                if carried_iv is not None:
                    self.intervals[value.id] = carried_iv
                    loop_slot_iv[slot] = carried_iv
            elif value.type == _NUM and not self.use_proof_facts and slot in preserved_whole:
                w_iv = _Interval(None, True, None, True, True, False, ())
                self.intervals[value.id] = w_iv
                loop_slot_iv[slot] = w_iv
            phi_facts = ()
            if carried_iv is not None and carried_iv.provenance and (_interval_fits_i64(carried_iv) or carried_iv.nonzero):
                phi_facts = (_build_interval_fact(value.id, carried_iv, (), {}),)
            phi_nodes.append(Instruction("phi", value, (), span, proof_facts=phi_facts))

        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        self.instructions.extend(phi_nodes)
        condition = self.value(_BOOL, span, "lt", (counter, count_value))
        self.finish(Instruction("branch", None,
                                (condition, Literal("block", body), Literal("block", exit_block)), span))
        header_index = len(self.blocks) - 1

        self.start(body)
        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        if counter_body_iv is not None and count_bound is not None and count_bound > 0:
            self.intervals[counter.id] = counter_body_iv
        self.control_depth += 1
        self.lower_children(sym.body, span)
        self.control_depth -= 1
        if self.block_terminated:
            raise UnsupportedSemanticsError(f"Early return inside a Repeat loop is not supported in native ES-IR at {span.source}:{span.line}.")
        body_values = dict(self.values)
        latch = self.block_id
        next_counter_iv = _interval_binary("add", self.intervals.get(counter.id), one_iv) if (self.use_proof_facts and bounded_counter) else None
        next_elim = ("overflow_check",) if (self.use_proof_facts and bounded_counter and _interval_fits_i64(self.intervals.get(counter.id)) and _interval_fits_i64(next_counter_iv)) else ()
        next_counter = self.value(_NUM, span, "add", (counter, one), interval=next_counter_iv)
        if self.use_proof_facts and bounded_counter and next_counter_iv is not None and next_counter_iv.provenance and next_elim:
            self._attach_interval_fact(next_counter, next_counter_iv, next_elim)
        self.jump_to(header, span)
        if len(self.blocks) == 0 or self.blocks[header_index].id != header:
            raise IRValidationError("Internal loop block ordering failure.")
        backedge = [(latch, next_counter)]
        phis = [replace(phi_nodes[0], incoming=((preheader, zero), *backedge))]
        for slot, phi in zip(carried_slots, phi_nodes[1:]):
            next_value = body_values.get(slot)
            if next_value is None:
                raise UnsupportedSemanticsError(f"Loop body does not preserve carried value {slot!r} at {span.source}:{span.line}.")
            initial_value = base_values[slot]
            phis.append(replace(phi, incoming=((preheader, initial_value), (latch, next_value))))
        header_block = self.blocks[header_index]
        self.blocks[header_index] = replace(header_block, instructions=tuple(phis) + header_block.instructions[len(phi_nodes):])
        self.spans.extend(span for _ in phis)
        self.start(exit_block)
        self.values = {**base_values, **loop_values}
        self.slot_intervals = dict(loop_slot_iv)
        self.intervals[counter.id] = counter_header_iv
        self.pending_facts.clear()

    def _parallel_reduction(self, sym, count, span):
        from ..prover import SAssign, SBin, SConst, SVar

        if len(sym.body) != 1 or not isinstance(sym.body[0], SAssign):
            return False
        update = sym.body[0]
        if update.target_kind != "var" or update.target not in self.values or not isinstance(update.expr, SBin):
            return False
        if update.expr.op != "+" or not isinstance(update.expr.left, SVar) or update.expr.left.slot != update.target:
            return False
        step = update.expr.right
        if not isinstance(step, SConst) or step.type_ != _NUM:
            return False
        delta = Fraction(step.value)
        if delta.denominator != 1:
            return False
        initial = self._constant_value(self.values[update.target])
        if initial is None or initial.denominator != 1:
            return False
        initial = initial.numerator
        delta = delta.numerator
        iterations = count.numerator
        reduction = iterations * delta
        final = initial + reduction
        if not (0 <= iterations <= _I64_MAX and _I64_MIN <= initial <= _I64_MAX and _I64_MIN <= delta <= _I64_MAX
                and _I64_MIN <= reduction <= _I64_MAX and _I64_MIN <= final <= _I64_MAX):
            return False
        result = Value(f"v{self.next_value}", _NUM)
        self.next_value += 1
        self.instructions.append(Instruction(
            "parallel_sum", result,
            (Literal("i64", initial), Literal("i64", iterations), Literal("i64", delta),
             Literal("i64", self.parallel_workers)), span,
        ))
        self.spans.append(span)
        self.values[update.target] = result
        return True

    def _constant_value(self, value):
        return self.constant_values.get(value.id)

    def lower_steps(self, steps):
        from ..prover import SIf

        for index, step in enumerate(steps):
            sym = getattr(step, "sym", None)
            line = getattr(step, "line", None)
            span = _span(line, self.source)
            if sym is None:
                error = UnsupportedSemanticsError(f"Compiled step has no symbolic form at {span.source}:{span.line}.")
                error.line = line
                raise error
            self.current_step_index = index
            self._current_raw_step = step
            self.current_line = line
            self.top_level_direct_if = isinstance(sym, SIf)
            self.lower_sym(sym, span)


def verify_module(module):
    if not isinstance(module, Module):
        raise IRValidationError("Expected an ES-IR Module.")
    function_ids = [fn.id for fn in module.functions]
    if len(function_ids) != len(set(function_ids)):
        raise IRValidationError("Function IDs must be unique.")
    if not module.functions:
        raise IRValidationError("An ES-IR module needs at least one function.")
    kind_map: dict[str, KindLayout] = {}
    for layout in getattr(module, "kinds", ()):
        if not isinstance(layout, KindLayout) or not layout.name or layout.name in kind_map:
            raise IRValidationError("Invalid or duplicate KindLayout in Module.")
        seen_fields = set()
        for fname, ftype, is_perm, is_i64 in layout.fields:
            if not fname or fname in seen_fields or ftype not in _SUPPORTED or not isinstance(is_perm, bool) or not isinstance(is_i64, bool):
                raise IRValidationError(f"Invalid field {fname!r} in KindLayout {layout.name!r}.")
            seen_fields.add(fname)
        kind_map[layout.name] = layout
    function_map = {fn.id: fn for fn in module.functions}
    for fn in module.functions:
        _verify_function(fn, function_map, kind_map)


def _verify_function(fn, function_map=None, kind_map=None):
    if not fn.id or not fn.name or not fn.blocks:
        raise IRValidationError("A function needs an ID, name, and at least one block.")
    kinds = dict(kind_map or {})
    if fn.return_type not in _SUPPORTED | {"nothing"}:
        raise IRValidationError(f"Function {fn.name!r} has unsupported return type {fn.return_type!r}.")
    if any(effect not in _EFFECTS for effect in fn.effects):
        raise IRValidationError(f"Function {fn.name!r} has an unknown effect.")
    if any(attr not in _VALID_ATTRIBUTES for attr in getattr(fn, "attributes", ())):
        raise IRValidationError(f"Function {fn.name!r} has an unknown attribute.")
    block_ids = [block.id for block in fn.blocks]
    if len(block_ids) != len(set(block_ids)):
        raise IRValidationError(f"Function {fn.name!r} has duplicate block IDs.")
    blocks = {block.id: block for block in fn.blocks}
    predecessors = {block_id: set() for block_id in block_ids}
    for block in fn.blocks:
        term = block.terminator
        if term.opcode not in _TERMINATORS or term.result is not None:
            raise IRValidationError(f"Block {block.id!r} must end in a jump, branch, or return.")
        if term.effects or term.incoming:
            raise IRValidationError(f"Terminator in block {block.id!r} cannot have effects or phi inputs.")
        if term.opcode == "jump":
            if len(term.operands) != 1:
                raise IRValidationError(f"Jump in block {block.id!r} needs exactly one target.")
            target = _block_operand(term.operands, 0, block.id)
            if target not in blocks:
                raise IRValidationError(f"Terminator in block {block.id!r} targets missing block {target!r}.")
            predecessors[target].add(block.id)
        elif term.opcode == "branch":
            if len(term.operands) != 3 or not isinstance(term.operands[0], Value) or term.operands[0].type != _BOOL:
                raise IRValidationError(f"Branch in block {block.id!r} needs a yes-or-no condition and two targets.")
            left = _block_operand(term.operands, 1, block.id)
            right = _block_operand(term.operands, 2, block.id)
            if left not in blocks or right not in blocks:
                raise IRValidationError(f"Branch in block {block.id!r} targets a missing block.")
            predecessors[left].add(block.id)
            predecessors[right].add(block.id)
        elif term.opcode == "return":
            if fn.return_type == "nothing":
                if term.operands:
                    raise IRValidationError(f"Void function {fn.name!r} returns a value.")
            elif len(term.operands) != 1 or not isinstance(term.operands[0], Value) or term.operands[0].type != fn.return_type:
                raise IRValidationError(f"Return type mismatch in function {fn.name!r}.")
    params = {}
    for param in fn.params:
        if param.type not in _SUPPORTED and not (is_thing_type(param.type) and thing_kind_name(param.type) in kinds):
            raise IRValidationError(f"Parameter {param.id!r} has unsupported type {param.type!r}.")
        if param.id in params:
            raise IRValidationError(f"Duplicate parameter value {param.id!r}.")
        params[param.id] = param.type
    for pid, pattrs in getattr(fn, "param_attrs", ()):
        if pid not in params or any(a not in _VALID_PARAM_ATTRIBUTES for a in pattrs):
            raise IRValidationError(f"Invalid parameter attribute on {pid!r} in function {fn.name!r}.")
    definitions = {param.id: (param, None, -1) for param in fn.params}
    instruction_defs = {}
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode in _TERMINATORS:
                raise IRValidationError(f"Terminator appears as an instruction in block {block.id!r}.")
            if ins.result is not None:
                if ins.result.id in definitions:
                    raise IRValidationError(f"SSA value {ins.result.id!r} is defined more than once.")
                definitions[ins.result.id] = (ins.result, block.id, index)
                instruction_defs[ins.result.id] = ins
            if any(effect not in _EFFECTS for effect in ins.effects):
                raise IRValidationError(f"Instruction {ins.opcode!r} has an unknown effect.")
            if not set(ins.effects).issubset(set(fn.effects)):
                raise IRValidationError(f"Function {fn.name!r} omits an instruction effect.")
            _verify_instruction(ins, fn.name, function_map, kinds)
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode == "phi":
                incoming_blocks = [pred for pred, _ in ins.incoming]
                if len(incoming_blocks) != len(set(incoming_blocks)) or set(incoming_blocks) != predecessors[block.id]:
                    raise IRValidationError(f"Phi in block {block.id!r} must have one input from each predecessor.")
                if not ins.result or any(value.type != ins.result.type for _, value in ins.incoming):
                    raise IRValidationError(f"Phi in block {block.id!r} has inconsistent value types.")
            elif ins.incoming:
                raise IRValidationError("Only phi instructions may have incoming values.")
            for operand in ins.operands:
                if isinstance(operand, Value):
                    if operand.id not in definitions:
                        raise IRValidationError(f"Use of undefined SSA value {operand.id!r}.")
                    if definitions[operand.id][0].type != operand.type:
                        raise IRValidationError(f"SSA value {operand.id!r} is used with a different type.")
        for operand in block.terminator.operands:
            if isinstance(operand, Value):
                if operand.id not in definitions:
                    raise IRValidationError(f"Use of undefined SSA value {operand.id!r}.")
                if definitions[operand.id][0].type != operand.type:
                    raise IRValidationError(f"SSA value {operand.id!r} is used with a different type.")
    dominators = _dominators(blocks, predecessors, fn.blocks[0].id)
    for block in fn.blocks:
        for index, ins in enumerate(block.instructions):
            if ins.opcode == "phi":
                uses = ins.incoming
            else:
                uses = tuple((block.id, value) for value in ins.operands if isinstance(value, Value))
            for pred, value in uses:
                _verify_dominating_use(value, pred, definitions, dominators, len(blocks[pred].instructions))
        for value in block.terminator.operands:
            if isinstance(value, Value):
                _verify_dominating_use(value, block.id, definitions, dominators, len(block.instructions))


def _block_operand(operands, index, source):
    if len(operands) <= index or not isinstance(operands[index], Literal) or operands[index].type != "block":
        raise IRValidationError(f"Terminator in block {source!r} has an invalid target.")
    target = operands[index].value
    if not isinstance(target, str):
        raise IRValidationError(f"Terminator in block {source!r} has an invalid target ID.")
    return target


def _simple_proof_predicate(predicate):
    if (not isinstance(predicate, Mapping) or set(predicate) != {"cmp", "left", "right"}
            or predicate["cmp"] not in {"eq", "ne", "lt", "le", "gt", "ge"}):
        return False

    def valid_term(term):
        if not isinstance(term, Mapping) or len(term) != 1:
            return False
        if "var" in term:
            value = term["var"]
            return (isinstance(value, Mapping) and set(value) == {"slot", "type"}
                    and isinstance(value["slot"], str) and value["slot"]
                    and value["type"] in {_NUM, _BOOL, _TEXT})
        if "const" in term:
            value = term["const"]
            if not isinstance(value, Mapping) or "type" not in value:
                return False
            if value["type"] == _NUM:
                return (set(value) == {"type", "numerator", "denominator"}
                        and isinstance(value["numerator"], int) and not isinstance(value["numerator"], bool)
                        and isinstance(value["denominator"], int) and not isinstance(value["denominator"], bool)
                        and value["denominator"] > 0)
            if value["type"] == _BOOL:
                return set(value) == {"type", "value"} and isinstance(value["value"], bool)
            if value["type"] == _TEXT:
                return set(value) == {"type", "value"} and isinstance(value["value"], str)
        return False

    return valid_term(predicate["left"]) and valid_term(predicate["right"])


def _verify_instruction(ins, function_name, function_map=None, kind_map=None):
    result = ins.result
    args = ins.operands
    kinds = dict(kind_map or {})
    if ins.opcode == "is_whole":
        if result is None or result.type != _BOOL or len(args) != 1 or not isinstance(args[0], Value) or args[0].type not in {_NUM, _PERCENT} or ins.effects:
            raise IRValidationError("is_whole requires one numeric operand and a yes-or-no result.")
        return
    if ins.opcode == "fail":
        if result is not None or ins.effects != ("may_fail",):
            raise IRValidationError("fail produces no result and must carry the may_fail effect.")
        if len(args) == 1 and isinstance(args[0], Literal) and args[0].type == _TEXT and isinstance(args[0].value, str):
            return
        if (len(args) == 2 and isinstance(args[0], Value) and args[0].type in {_NUM, _PERCENT}
                and isinstance(args[1], Literal) and args[1].type == _TEXT and isinstance(args[1].value, str)):
            return
        if (len(args) == 4 and isinstance(args[0], Value) and is_thing_type(args[0].type)
                and isinstance(args[1], Literal) and args[1].type == _TEXT and isinstance(args[1].value, str)
                and isinstance(args[2], Value) and isinstance(args[3], Value)
                and args[2].type == args[3].type and args[2].type in _SUPPORTED):
            return
        raise IRValidationError("fail requires a text literal message, a numeric value with suffix, or a thing field-rule failure.")
    if ins.opcode == "alloc_thing":
        valid_len = len(args) in {1, 2}
        valid_name = len(args) == 1 or (isinstance(args[1], Literal) and args[1].type == _TEXT and isinstance(args[1].value, str))
        if (result is None or not is_thing_type(result.type) or not valid_len or not valid_name
                or not isinstance(args[0], Literal) or args[0].type != "kind"
                or args[0].value != thing_kind_name(result.type) or ins.effects):
            raise IRValidationError("alloc_thing needs a matching kind literal and thing result.")
        if args[0].value not in kinds:
            raise IRValidationError(f"alloc_thing references unknown kind {args[0].value!r}.")
        return
    if ins.opcode == "get_field":
        if (result is None or len(args) != 3 or not isinstance(args[0], Value) or not is_thing_type(args[0].type)
                or not isinstance(args[1], Literal) or args[1].type != "field" or not isinstance(args[1].value, str)
                or not isinstance(args[2], Literal) or args[2].type != "permanent" or not isinstance(args[2].value, bool)
                or ins.effects):
            raise IRValidationError("get_field requires a thing value, field literal, and permanent flag.")
        layout = kinds.get(thing_kind_name(args[0].type))
        if layout is None or args[1].value not in layout.field_map():
            raise IRValidationError(f"get_field references unknown field {args[1].value!r}.")
        _idx, ftype, is_perm, _is_i64 = layout.field_map()[args[1].value]
        if result.type != ftype or (args[2].value and not is_perm):
            raise IRValidationError(f"get_field type or permanence mismatch for {args[1].value!r}.")
        return
    if ins.opcode == "set_field":
        if (result is not None or len(args) != 3 or not isinstance(args[0], Value) or not is_thing_type(args[0].type)
                or not isinstance(args[1], Literal) or args[1].type != "field" or not isinstance(args[1].value, str)
                or not isinstance(args[2], Value) or ins.effects):
            raise IRValidationError("set_field requires a thing value, field literal, and value.")
        layout = kinds.get(thing_kind_name(args[0].type))
        if layout is None or args[1].value not in layout.field_map():
            raise IRValidationError(f"set_field references unknown field {args[1].value!r}.")
        _idx, ftype, _is_perm, _is_i64 = layout.field_map()[args[1].value]
        if args[2].type != ftype:
            raise IRValidationError(f"set_field value type mismatch for {args[1].value!r}.")
        return
    if ins.opcode == "call":
        if not args or not isinstance(args[0], Literal) or args[0].type != "function" or not isinstance(args[0].value, str):
            raise IRValidationError("call requires a function literal as its first operand.")
        if any(not isinstance(arg, Value) for arg in args[1:]):
            raise IRValidationError("call arguments must be SSA values.")
        if function_map is not None:
            callee = function_map.get(args[0].value)
            if callee is None:
                raise IRValidationError(f"call targets unknown function {args[0].value!r}.")
            if len(args) - 1 != len(callee.params):
                raise IRValidationError(f"call to {callee.id!r} has wrong argument count.")
            for arg, param in zip(args[1:], callee.params):
                if arg.type != param.type:
                    raise IRValidationError(f"call to {callee.id!r} argument type mismatch.")
            if callee.return_type == "nothing":
                if result is not None:
                    raise IRValidationError(f"call to void function {callee.id!r} cannot produce a result.")
            elif result is None or result.type != callee.return_type:
                raise IRValidationError(f"call to {callee.id!r} result type mismatch.")
            if not set(callee.effects).issubset(set(ins.effects)):
                raise IRValidationError(f"call to {callee.id!r} omits callee effects.")
        return
    if ins.opcode == "parallel_sum":
        if (result is None or result.type != _NUM or len(args) != 4
                or any(not isinstance(arg, Literal) or arg.type != "i64" or isinstance(arg.value, bool)
                       or not isinstance(arg.value, int) for arg in args)
                or ins.effects):
            raise IRValidationError("parallel_sum needs four exact whole-number constants and a number result.")
        initial, count, delta, workers = (arg.value for arg in args)
        reduction = count * delta
        final = initial + reduction
        if (count < 0 or count >= 1 << 63 or workers < 2 or workers > 64
                or not (_I64_MIN <= initial <= _I64_MAX)
                or not (_I64_MIN <= delta <= _I64_MAX)
                or not (_I64_MIN <= reduction <= _I64_MAX)
                or not (_I64_MIN <= final <= _I64_MAX)):
            raise IRValidationError("parallel_sum constants do not satisfy the bounded exact-integer proof.")
        return
    if ins.opcode == "const":
        if result is None or len(args) != 1 or not isinstance(args[0], Literal) or args[0].type != result.type:
            raise IRValidationError("A const instruction needs one same-typed literal result.")
        if result.type not in _SUPPORTED:
            raise IRValidationError(f"Unsupported IR type {result.type!r}.")
        value = args[0].value
        valid = ((result.type in {_NUM, _MONEY, _PERCENT} and isinstance(value, (int, Fraction)) and not isinstance(value, bool))
                 or (result.type == _BOOL and isinstance(value, bool))
                 or (result.type == _TEXT and isinstance(value, str)))
        if not valid:
            raise IRValidationError(f"Literal payload does not match type {result.type!r}.")
        if ins.effects:
            raise IRValidationError("const cannot have effects.")
        return
    if ins.opcode == "copy":
        if result is None or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != result.type:
            raise IRValidationError("A copy instruction needs one same-typed SSA operand.")
        if ins.effects:
            raise IRValidationError("copy cannot have effects.")
        return
    if ins.opcode in _BINARY_NUM:
        if result is None or len(args) != 2 or any(not isinstance(arg, Value) for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two SSA operands and a result.")
        if result.type == _MONEY:
            valid_money = (
                (ins.opcode in {"add", "sub"} and args[0].type == args[1].type == _MONEY)
                or (ins.opcode == "mul" and (
                    (args[0].type == _MONEY and args[1].type in {_NUM, _PERCENT})
                    or (args[1].type == _MONEY and args[0].type in {_NUM, _PERCENT})
                ))
                or (ins.opcode == "div" and args[0].type == _MONEY and args[1].type in {_NUM, _PERCENT})
            )
            if not valid_money:
                raise IRValidationError(f"Money {ins.opcode} has an unsupported operand shape.")
        elif result.type != _NUM or any(arg.type != _NUM for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two number operands and a number result.")
        if ins.opcode == "div":
            if ins.effects not in {(), ("may_fail",)}:
                raise IRValidationError("div has incorrect effects.")
        else:
            expected = ("may_fail",) if ins.opcode == "mod" else ()
            if ins.effects != expected:
                raise IRValidationError(f"{ins.opcode} has incorrect effects.")
        return
    if ins.opcode in {"neg", "abs"}:
        type_ = _MONEY if ins.opcode == "neg" and result is not None and result.type == _MONEY else _NUM
        if result is None or result.type != type_ or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != type_:
            raise IRValidationError(f"{ins.opcode} requires one number operand and result, or one USD money operand for negation.")
        if ins.effects:
            raise IRValidationError(f"{ins.opcode} cannot have effects.")
        return
    if ins.opcode in _COMPARE:
        if result is None or result.type != _BOOL or len(args) != 2 or any(not isinstance(arg, Value) for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two values and a yes-or-no result.")
        if args[0].type != args[1].type:
            raise IRValidationError(f"{ins.opcode} requires operands of the same type.")
        if args[0].type == _BOOL:
            if ins.opcode not in {"eq", "ne"}:
                raise IRValidationError(f"{ins.opcode} cannot order yes-or-no values.")
        elif args[0].type not in {_NUM, _MONEY, _PERCENT}:
            raise IRValidationError(f"{ins.opcode} currently compares two numbers, percents, or USD money values.")
        if ins.effects:
            raise IRValidationError(f"{ins.opcode} cannot have effects.")
        return
    if ins.opcode == "not":
        if result is None or result.type != _BOOL or len(args) != 1 or not isinstance(args[0], Value) or args[0].type != _BOOL:
            raise IRValidationError("not requires one yes-or-no operand and result.")
        if ins.effects:
            raise IRValidationError("not cannot have effects.")
        return
    if ins.opcode in {"and", "or"}:
        if result is None or result.type != _BOOL or len(args) != 2 or any(not isinstance(arg, Value) or arg.type != _BOOL for arg in args):
            raise IRValidationError(f"{ins.opcode} requires two yes-or-no operands and result.")
        if ins.effects:
            raise IRValidationError(f"{ins.opcode} cannot have effects.")
        return
    if ins.opcode == "phi":
        if result is None or args:
            raise IRValidationError("A phi instruction needs a result and uses incoming values only.")
        if ins.effects:
            raise IRValidationError("phi cannot have effects.")
        return
    if ins.opcode == "output":
        if result is not None or len(args) != 1 or not isinstance(args[0], Value) or args[0].type not in {_NUM, _MONEY, _BOOL, _TEXT} or ins.effects != ("io",):
            raise IRValidationError("output requires one scalar value and the io effect.")
        return
    raise IRValidationError(f"Unknown instruction {ins.opcode!r} in function {function_name!r}.")


def _dominators(blocks, predecessors, entry):
    reachable = set()
    stack = [entry]
    while stack:
        current = stack.pop()
        if current in reachable:
            continue
        reachable.add(current)
        term = blocks[current].terminator
        if term.opcode == "jump":
            stack.append(_block_operand(term.operands, 0, current))
        elif term.opcode == "branch":
            stack.extend((_block_operand(term.operands, 1, current), _block_operand(term.operands, 2, current)))
    dom = {node: ({node} if node == entry else set(reachable)) for node in reachable}
    changed = True
    while changed:
        changed = False
        for node in reachable - {entry}:
            preds = predecessors[node] & reachable
            new = {node} | (set.intersection(*(dom[pred] for pred in preds)) if preds else set())
            if new != dom[node]:
                dom[node] = new
                changed = True
    return dom


def _bounded_integer_result(left, right, opcode, values, constant_values):
    from ..prover import SConst, SVar

    def constant(sym):
        if isinstance(sym, SConst) and sym.type_ == _NUM:
            return sym.value
        if isinstance(sym, SVar) and sym.slot in values:
            return constant_values.get(values[sym.slot].id)
        return None

    left_value, right_value = constant(left), constant(right)
    if left_value is None or right_value is None:
        return None
    if any(isinstance(value, bool) or not isinstance(value, (int, Fraction)) or Fraction(value).denominator != 1
           for value in (left_value, right_value)):
        return None
    left_value, right_value = int(left_value), int(right_value)
    if not _I64_MIN <= left_value <= _I64_MAX or not _I64_MIN <= right_value <= _I64_MAX:
        return None
    result = left_value + right_value if opcode == "add" else left_value - right_value
    return result if _I64_MIN <= result <= _I64_MAX else None


def _call_target_slot(step) -> str | None:
    ret_slot = getattr(step, "ret_slot", None)
    if isinstance(ret_slot, str):
        return ret_slot
    ret_target = getattr(step, "ret_target", None)
    if isinstance(ret_target, tuple) and len(ret_target) >= 2 and ret_target[0] == "var" and isinstance(ret_target[1], str):
        return ret_target[1]
    return None


def _assigned_slots(steps):
    from ..prover import SAssign, SCall, SIf, SLoop, SSeq

    slots = set()
    for step in steps:
        if isinstance(step, SAssign) and step.target_kind == "var":
            slots.add(step.target)
        elif isinstance(step, SCall):
            dest = _call_target_slot(step)
            if dest is not None:
                slots.add(dest)
        elif isinstance(step, SSeq):
            slots.update(_assigned_slots(step.steps))
        elif isinstance(step, SIf):
            for _, body in step.branches:
                slots.update(_assigned_slots(body))
            slots.update(_assigned_slots(step.else_steps))
        elif isinstance(step, SLoop):
            slots.update(_assigned_slots(step.body))
    return slots


def _verify_dominating_use(value, use_block, definitions, dominators, use_index):
    _, def_block, def_index = definitions[value.id]
    if def_block is None:
        return
    if def_block == use_block:
        if def_index >= use_index:
            raise IRValidationError(f"SSA value {value.id!r} does not dominate its use.")
    elif use_block in dominators and def_block not in dominators[use_block]:
        raise IRValidationError(f"SSA value {value.id!r} does not dominate its use.")
