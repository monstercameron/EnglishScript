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
    pass


_I64_MIN = -(1 << 63)
_I64_MAX = (1 << 63) - 1
_VALID_ORIGINS = {
    "bounded_type",
    "verb_requires",
    "loop_invariant",
    "branch_condition",
    "repeat_count",
    "promise",
}
_VALID_ELIMINATIONS = {"overflow_check", "zero_divisor_check", "refinement_check"}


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
class Instruction:
    opcode: str
    result: Value | None
    operands: tuple[Value | Literal, ...]
    span: Span
    effects: tuple[str, ...] = ()
    incoming: tuple[tuple[str, Value], ...] = ()
    proof_facts: tuple[dict, ...] = ()

    def to_dict(self):
        return {
            "opcode": self.opcode,
            "result": self.result.to_dict() if self.result is not None else None,
            "operands": [operand.to_dict() for operand in self.operands],
            "span": self.span.to_dict(),
            "effects": list(self.effects),
            "incoming": [[block, value.to_dict()] for block, value in self.incoming],
            "proof_facts": [dict(fact) for fact in self.proof_facts],
        }


@dataclass(frozen=True)
class Block:
    id: str
    instructions: tuple[Instruction, ...]
    terminator: Instruction

    def to_dict(self):
        return {"id": self.id, "instructions": [ins.to_dict() for ins in self.instructions],
                "terminator": self.terminator.to_dict()}


@dataclass(frozen=True)
class Function:
    id: str
    name: str
    params: tuple[Value, ...]
    return_type: str
    blocks: tuple[Block, ...]
    effects: tuple[str, ...] = ()
    span: Span | None = None

    def to_dict(self):
        return {"id": self.id, "name": self.name, "params": [v.to_dict() for v in self.params],
                "return_type": self.return_type, "blocks": [b.to_dict() for b in self.blocks],
                "effects": list(self.effects), "span": self.span.to_dict() if self.span else None}


@dataclass(frozen=True)
class Module:
    name: str
    functions: tuple[Function, ...]

    def to_dict(self):
        return {"name": self.name, "functions": [fn.to_dict() for fn in self.functions]}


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


def _safe_value_fingerprint(value: Value, producers: Mapping[str, Instruction]) -> str | None:
    active = set()

    def encode(current: Value):
        if current.id in active:
            return None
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


def verified_interval_fact(instruction: Instruction, producers: Mapping[str, Instruction]) -> tuple[dict, _Interval] | None:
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
        if any(fps.get(op.id) != _safe_value_fingerprint(op, producers) for op in operand_values):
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


def analyze_i64_values(function: Function) -> tuple[set[str], dict[str, tuple[dict, _Interval]], dict[str, dict]]:
    producers = {
        ins.result.id: ins
        for block in function.blocks
        for ins in block.instructions
        if ins.result is not None
    }
    verified: dict[str, tuple[dict, _Interval]] = {}
    const_ints: dict[str, _Interval] = {}
    for ins in producers.values():
        if ins.result.type != _NUM:
            continue
        found = verified_interval_fact(ins, producers)
        if found is not None:
            verified[ins.result.id] = found
        elif ins.opcode == "const" and len(ins.operands) == 1 and isinstance(ins.operands[0], Literal):
            raw = ins.operands[0].value
            if not isinstance(raw, bool) and isinstance(raw, (int, Fraction)):
                frac = Fraction(raw)
                if frac.denominator == 1 and _I64_MIN <= frac.numerator <= _I64_MAX:
                    const_ints[ins.result.id] = _interval_from_const(frac)

    def interval_for(value_id: str) -> _Interval | None:
        if value_id in verified:
            return verified[value_id][1]
        return const_ints.get(value_id)

    i64_values: set[str] = set()
    for vid, (fact, iv) in verified.items():
        ins = producers[vid]
        if ins.opcode in {"const", "copy", "phi", "add", "sub", "mul", "neg", "abs"} and _interval_fits_i64(iv):
            i64_values.add(vid)
    i64_values.update(const_ints)

    changed = True
    while changed:
        changed = False
        for vid in list(i64_values):
            ins = producers[vid]
            if ins.opcode == "const":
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

    non_const_i64 = {vid for vid in i64_values if producers[vid].opcode != "const" or vid in verified}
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


def lower_program(program, *, source_name=None, parallel_workers=0, fold_constants=False):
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
    if promise_steps:
        from .._proof_facts import export_verified_facts
        facts = export_verified_facts(program)
    else:
        facts = ()
    compiler = getattr(program, "compiler", None)
    preconditions_verified = False
    if (compiler is not None and not getattr(compiler, "allow_assumptions", False)
            and not getattr(compiler, "assumptions", None)
            and not getattr(compiler, "unfinished", None)):
        procs_obj = getattr(compiler, "procs", None)
        workouts_obj = getattr(compiler, "workouts", None)
        proc_items = procs_obj.values() if hasattr(procs_obj, "values") else (procs_obj or ())
        workout_items = workouts_obj.values() if hasattr(workouts_obj, "values") else (workouts_obj or ())
        has_pre = any(getattr(proc, "pre_clauses", ()) for proc in proc_items) or any(
            getattr(workout, "pre_clauses", ()) for workout in workout_items
        )
        if has_pre:
            from ..prover import Verifier
            verifier = Verifier(compiler, check_rules=False)
            top_syms = tuple(getattr(step, "sym", None) for step in program.steps)
            pre_results = verifier.verify_program(top_syms)
            preconditions_verified = all(
                res.status == "holds" and not res.assumptions for res in pre_results
            )
    emitter = _Lowerer(
        source, promise_steps, facts, parallel_workers, fold_constants,
        compiler=compiler, preconditions_verified=preconditions_verified,
    )
    emitter.lower_steps(program.steps)
    span = emitter.spans[0] if emitter.spans else Span(source, 1, 0, 0)
    emitter.finish(Instruction("return", None, (), span))
    fn = Function("main", "main", (), "nothing", tuple(emitter.blocks), tuple(sorted(emitter.effects)), span)
    module = Module(module_name, (fn,))
    verify_module(module)
    return module


class _Lowerer:
    def __init__(self, source, promise_steps=(), proof_facts=(), parallel_workers=0, fold_constants=False, compiler=None, preconditions_verified=False):
        self.fold_constants = fold_constants
        self.source = source
        self.compiler = compiler
        self.refinements = getattr(compiler, "refinements", {}) or {}
        self.compiler_proof_results = tuple(getattr(compiler, "proof_results", ()) or ())
        self.allow_assumptions = bool(
            getattr(compiler, "allow_assumptions", False)
            or getattr(compiler, "assumptions", None)
            or getattr(compiler, "unfinished", None)
        )
        self.preconditions_verified = bool(preconditions_verified) and not self.allow_assumptions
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
        if line is None or self.allow_assumptions:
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
                fp = _safe_value_fingerprint(operand, producers)
                if fp is not None:
                    fps[operand.id] = fp
        return fps

    def value(self, type_, span, opcode, operands=(), effects=(), proof_facts=(), interval=None):
        if type_ not in _SUPPORTED:
            raise UnsupportedSemanticsError(f"Unsupported ES-IR value type {type_!r} at {span.source}:{span.line}.")
        value = Value(f"v{self.next_value}", type_)
        self.next_value += 1
        self.instructions.append(Instruction(opcode, value, tuple(operands), span, tuple(sorted(effects)), proof_facts=tuple(proof_facts)))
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
        if not interval.provenance:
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
        if slot not in self.values:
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
        from ..prover import SAbs, SBin, SBool, SCmp, SConst, SNeg, SNot, SVar, SWorkout

        if isinstance(sym, SConst):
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
            iv = _interval_intersect(_interval_from_const(sym.value), ref_iv) if type_ == _NUM else None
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
                return self.value(_MONEY, span, op, (left, right), effects)
            elif _MONEY in {left.type, right.type}:
                raise UnsupportedSemanticsError(f"Mixed money and scalar arithmetic is not supported at {span.source}:{span.line}.")
            l_iv = self._interval_of(left) if resolved_type == _NUM else None
            r_iv = self._interval_of(right) if resolved_type == _NUM else None
            res_iv = _interval_binary(op, l_iv, r_iv) if resolved_type == _NUM else None
            eliminated = []
            effects = ("may_fail",) if op in {"div", "mod"} else ()
            if resolved_type == _NUM and op in {"add", "sub", "mul"}:
                if (res_iv is not None and res_iv.provenance
                        and _interval_fits_i64(l_iv) and _interval_fits_i64(r_iv) and _interval_fits_i64(res_iv)):
                    eliminated.append("overflow_check")
            elif resolved_type == _NUM and op == "div":
                if r_iv is not None and r_iv.nonzero and r_iv.provenance:
                    effects = ()
                    eliminated.append("zero_divisor_check")
                    if res_iv is None:
                        res_iv = _Interval(None, True, None, True, False, False, r_iv.provenance)
                    elif not res_iv.provenance:
                        res_iv = replace(res_iv, provenance=r_iv.provenance)
            val = self.value(resolved_type, span, op, (left, right), effects, interval=res_iv)
            if res_iv is not None and res_iv.provenance and (eliminated or _interval_fits_i64(res_iv) or res_iv.nonzero):
                self._attach_interval_fact(val, res_iv, tuple(eliminated))
            return val
        if isinstance(sym, SCmp):
            op = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}.get(sym.op)
            if op is None:
                raise UnsupportedSemanticsError(f"Unsupported comparison {sym.op!r} at {span.source}:{span.line}.")
            left = self.expression(sym.left, span)
            right = self.expression(sym.right, span)
            if _MONEY in {left.type, right.type} and (left.type != _MONEY or right.type != _MONEY):
                raise UnsupportedSemanticsError(f"Money comparisons require two USD money values at {span.source}:{span.line}.")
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

    def _apply_preconditions(self, pre_clauses, param_slots, call_line, pre_line):
        if self.allow_assumptions or not self.preconditions_verified or not pre_clauses:
            return
        if any(
            getattr(r, "line", None) in {call_line, pre_line}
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
        if id(workout) in self.active_procs:
            raise UnsupportedSemanticsError(f"Recursive workout {workout.name!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        ans_sym = getattr(workout, "answer_sym", None)
        if ans_sym is None or getattr(workout, "body_syms", None):
            raise UnsupportedSemanticsError(f"Complex workout {workout.name!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        params = getattr(workout, "params", ())
        if len(params) != len(sym.args):
            raise UnsupportedSemanticsError(f"Workout argument mismatch for {workout.name!r} at {span.source}:{span.line}.")
        arg_vals = [self.expression(arg, span) for arg in sym.args]
        saved_values = dict(self.values)
        saved_slot_iv = dict(self.slot_intervals)
        saved_slot_ref = dict(self.slot_refinements)
        self.active_procs.add(id(workout))
        try:
            param_slots = set()
            for param, val in zip(params, arg_vals):
                slot = param.name
                param_slots.add(slot)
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
            )
            for slot in param_slots:
                val = self.values[slot]
                iv = self.slot_intervals.get(slot)
                if iv is not None and iv.provenance:
                    self._attach_interval_fact(val, iv)
            return self.expression(ans_sym, span)
        finally:
            self.active_procs.discard(id(workout))
            self.values = saved_values
            self.slot_intervals = saved_slot_iv
            self.slot_refinements = saved_slot_ref

    def lower_call(self, sym, span):
        proc = sym.proc
        if id(proc) in self.active_procs:
            raise UnsupportedSemanticsError(f"Recursive verb call {proc.verb!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        if getattr(proc, "return_type", None) is not None or sym.ret_slot is not None:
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
        param_slots = set()
        self.active_procs.add(id(proc))
        try:
            for param, val in zip(params, arg_vals):
                slot = param.name
                param_slots.add(slot)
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

    def lower_refinement_check(self, sym, span):
        ref = self.refinements.get(sym.ref_name)
        if ref is None or getattr(ref, "pattern_ref", None) is not None or getattr(ref, "semantic_rules", None):
            raise UnsupportedSemanticsError(f"Unsupported compiled statement SRefinementCheck at {span.source}:{span.line}.")
        resolved_type, ref_iv = self._resolve_numeric_refinement(sym.ref_name)
        if resolved_type != _NUM or ref_iv is None:
            raise UnsupportedSemanticsError(f"Unsupported compiled statement SRefinementCheck at {span.source}:{span.line}.")
        val = self.expression(sym.val_sym, span)
        val_iv = self._interval_of(val)
        bounds = (ref_iv.lo, ref_iv.lo_inclusive, ref_iv.hi, ref_iv.hi_inclusive)
        if _interval_satisfies_bounds(val_iv, bounds, ref_iv.whole):
            if val_iv is not None and val_iv.provenance:
                self.eliminated_refinement_note = val_iv.provenance[0]
            return
        if ref_iv.whole and not (val_iv is not None and val_iv.whole):
            raise UnsupportedSemanticsError(f"Runtime whole-number refinement check for {sym.ref_name!r} is not supported in native ES-IR at {span.source}:{span.line}.")
        checks = []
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
            self.finish(Instruction("branch", None, (cond, Literal("block", ok_id), Literal("block", fail_id)), span))
            self.start(fail_id)
            one = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(1)),))
            zero = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),))
            self.value(_NUM, span, "div", (one, zero), ("may_fail",))
            self.jump_to(ok_id, span)
            self.start(ok_id)
        merged = _interval_intersect(val_iv, ref_iv)
        if merged is not None:
            self.intervals[val.id] = merged

    def lower_sym(self, sym, span):
        from ..compiler import SOutput
        from ..prover import SAssign, SCall, SIf, SLoop, SNoop, SPromise, SRefinementCheck, SSeedRandom, SSeq

        own_span = _span(getattr(sym, "line", None), self.source) if getattr(sym, "line", None) is not None else span

        if isinstance(sym, SSeq):
            for child in sym.steps:
                self.lower_sym(child, own_span)
            return
        if isinstance(sym, SRefinementCheck):
            self.lower_refinement_check(sym, own_span)
            return
        if isinstance(sym, SCall):
            self.lower_call(sym, own_span)
            return
        if isinstance(sym, SAssign):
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
            if result.type == _NUM:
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
            self.values[sym.target] = result
            return
        if isinstance(sym, SIf):
            self.lower_if(sym, own_span)
            return
        if isinstance(sym, SLoop):
            if sym.kind != "repeat" or sym.count_expr is None:
                raise UnsupportedSemanticsError(f"Only deterministic counted Repeat loops are supported at {own_span.source}:{own_span.line}.")
            self.lower_repeat(sym, own_span)
            return
        if isinstance(sym, SPromise):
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
            raise UnsupportedSemanticsError(f"An unclassified compiler no-op may have runtime effects; refusing native lowering at {own_span.source}:{own_span.line}.")
        raise UnsupportedSemanticsError(f"Unsupported compiled statement {type(sym).__name__} at {span.source}:{span.line}.")

    def new_block_id(self):
        block_id = f"b{self.next_block}"
        self.next_block += 1
        return block_id

    def start(self, block_id):
        self.block_id = block_id
        self.instructions = []

    def finish(self, terminator):
        self.blocks.append(Block(self.block_id, tuple(self.instructions), terminator))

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
        else_values = dict(self.values)
        else_slot_iv = dict(self.slot_intervals)
        else_exit = self.block_id
        self.jump_to(merge_id, span)
        incoming.append((else_exit, else_values, else_slot_iv))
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
            child_span = _span(getattr(child, "line", None), self.source) if getattr(child, "line", None) is not None else default_span
            self.lower_sym(child, child_span)

    def _verified_loop_invariants(self, sym) -> dict[str, _Interval]:
        inv_line = getattr(sym, "inv_line", None)
        if inv_line is None or not self._is_verified_line(inv_line):
            return {}
        clauses = getattr(sym, "inv_clauses", ())
        merged: dict[str, _Interval] = {}
        if clauses:
            for clause_sym, clause_line in clauses:
                ln = clause_line or inv_line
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

    def _slot_loop_preserves_whole(self, slot: str, body, whole_slots: set[str]) -> bool:
        from ..prover import SAbs, SAssign, SBin, SConst, SIf, SLoop, SNeg, SSeq, SVar

        def expr_is_whole(expr) -> bool:
            if isinstance(expr, SConst) and expr.type_ == _NUM:
                return not isinstance(expr.value, bool) and isinstance(expr.value, (int, Fraction)) and Fraction(expr.value).denominator == 1
            if isinstance(expr, SVar):
                if expr.slot in whole_slots:
                    return True
                _, ref_iv = self._resolve_numeric_refinement(expr.type_)
                return bool(ref_iv and ref_iv.whole)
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

    def _repeat_accumulator_interval(self, slot: str, sym, count: int, init_iv: _Interval | None, base_slot_iv: dict[str, _Interval], carried: set[str], loop_text: str, span: Span) -> _Interval | None:
        from ..prover import SAssign, SBin, SConst, SIf, SLoop, SSeq, SVar

        if init_iv is None or init_iv.lo is None or init_iv.hi is None:
            return None
        deltas: list[_Interval] = []

        def collect(steps) -> bool:
            for st in steps:
                if isinstance(st, SAssign) and st.target_kind == "var" and st.target == slot:
                    if not isinstance(st.expr, SBin) or st.expr.op not in {"+", "-"}:
                        return False
                    if not isinstance(st.expr.left, SVar) or st.expr.left.slot != slot:
                        return False
                    rhs = st.expr.right
                    if isinstance(rhs, SConst) and rhs.type_ == _NUM and not isinstance(rhs.value, bool) and isinstance(rhs.value, (int, Fraction)):
                        d_iv = _interval_from_const(rhs.value)
                    elif isinstance(rhs, SVar) and rhs.slot not in carried:
                        d_iv = base_slot_iv.get(rhs.slot) or self.intervals.get(self.values[rhs.slot].id) if rhs.slot in self.values else None
                    else:
                        return False
                    if d_iv is None or d_iv.lo is None or d_iv.hi is None:
                        return False
                    if st.expr.op == "-":
                        d_iv = _interval_unary("neg", d_iv)
                    deltas.append(d_iv)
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
        prov = _dedup_provenance(init_iv.provenance + step_iv.provenance + (("repeat_count", span.line, loop_text),))
        total_lo = init_iv.lo + count * min(Fraction(0), step_iv.lo)
        total_hi = init_iv.hi + count * max(Fraction(0), step_iv.hi)
        return _tighten_interval(_Interval(
            total_lo, init_iv.lo_inclusive and step_iv.lo_inclusive,
            total_hi, init_iv.hi_inclusive and step_iv.hi_inclusive,
            init_iv.whole and step_iv.whole,
            False,
            prov,
        ))

    def lower_repeat(self, sym, span):
        from ..prover import SConst

        count_sym = sym.count_expr
        if not isinstance(count_sym, SConst):
            raise UnsupportedSemanticsError(f"Repeat count must be a compiled constant for native lowering at {span.source}:{span.line}.")
        count = count_sym.value
        if count_sym.type_ != _NUM or not isinstance(count, (int, Fraction)) or isinstance(count, bool):
            raise UnsupportedSemanticsError(f"Repeat count must be an exact number at {span.source}:{span.line}.")
        count = Fraction(count)
        if count.denominator != 1 or count < 0:
            raise UnsupportedSemanticsError(f"Repeat count must be a nonnegative whole number at {span.source}:{span.line}.")
        if self.parallel_workers > 1 and self._parallel_reduction(sym, count, span):
            return
        loop_line = getattr(sym, "line", None)
        loop_text = getattr(loop_line, "text", "").strip() if loop_line is not None else f"Repeat {count.numerator} times:"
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

        repeat_prov = (("repeat_count", span.line, loop_text),)
        count_val_iv = _interval_from_const(count, repeat_prov)
        zero_iv = _interval_from_const(Fraction(0), repeat_prov)
        one_iv = _interval_from_const(Fraction(1), repeat_prov)
        count_value = self.value(_NUM, span, "const", (Literal(_NUM, count),), interval=count_val_iv)
        if _interval_fits_i64(count_val_iv):
            self._attach_interval_fact(count_value, count_val_iv)
        zero = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(0)),), interval=zero_iv)
        self._attach_interval_fact(zero, zero_iv)
        one = self.value(_NUM, span, "const", (Literal(_NUM, Fraction(1)),), interval=one_iv)
        self._attach_interval_fact(one, one_iv)

        preheader = self.block_id
        header = self.new_block_id()
        body = self.new_block_id()
        exit_block = self.new_block_id()
        self.jump_to(header, span)

        self.start(header)
        counter = Value(f"v{self.next_value}", _NUM)
        self.next_value += 1
        counter_header_iv = _tighten_interval(_Interval(Fraction(0), True, count, True, True, False, repeat_prov))
        counter_body_iv = _tighten_interval(_Interval(Fraction(0), True, max(Fraction(0), count - 1), True, True, False, repeat_prov))
        counter_facts = (_build_interval_fact(counter.id, counter_header_iv, (), {}),) if _interval_fits_i64(counter_header_iv) else ()
        phi_nodes = [Instruction("phi", counter, (), span, proof_facts=counter_facts)]
        self.intervals[counter.id] = counter_header_iv

        loop_values = {}
        loop_slot_iv: dict[str, _Interval] = {}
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
            if value.type == _NUM:
                if slot in inv_map:
                    carried_iv = inv_map[slot]
                if slot in self.slot_refinements:
                    _, ref_iv = self._resolve_numeric_refinement(self.slot_refinements[slot])
                    carried_iv = _interval_intersect(carried_iv, ref_iv)
                acc_iv = self._repeat_accumulator_interval(
                    slot, sym, count.numerator,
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
        if count > 0:
            self.intervals[counter.id] = counter_body_iv
        self.control_depth += 1
        self.lower_children(sym.body, span)
        self.control_depth -= 1
        body_values = dict(self.values)
        latch = self.block_id
        next_counter_iv = _interval_binary("add", self.intervals.get(counter.id), one_iv)
        next_elim = ("overflow_check",) if (_interval_fits_i64(self.intervals.get(counter.id)) and _interval_fits_i64(next_counter_iv)) else ()
        next_counter = self.value(_NUM, span, "add", (counter, one), interval=next_counter_iv)
        if next_counter_iv is not None and next_counter_iv.provenance and next_elim:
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
                raise UnsupportedSemanticsError(f"Compiled step has no symbolic form at {span.source}:{span.line}.")
            self.current_step_index = index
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
    for fn in module.functions:
        _verify_function(fn)


def _verify_function(fn):
    if not fn.id or not fn.name or not fn.blocks:
        raise IRValidationError("A function needs an ID, name, and at least one block.")
    if fn.return_type not in _SUPPORTED | {"nothing"}:
        raise IRValidationError(f"Function {fn.name!r} has unsupported return type {fn.return_type!r}.")
    if any(effect not in _EFFECTS for effect in fn.effects):
        raise IRValidationError(f"Function {fn.name!r} has an unknown effect.")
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
        if param.type not in _SUPPORTED:
            raise IRValidationError(f"Parameter {param.id!r} has unsupported type {param.type!r}.")
        if param.id in params:
            raise IRValidationError(f"Duplicate parameter value {param.id!r}.")
        params[param.id] = param.type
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
            _verify_instruction(ins, fn.name)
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


def _verify_instruction(ins, function_name):
    result = ins.result
    args = ins.operands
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


def _assigned_slots(steps):
    from ..prover import SAssign, SIf, SLoop, SSeq

    slots = set()
    for step in steps:
        if isinstance(step, SAssign) and step.target_kind == "var":
            slots.add(step.target)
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
