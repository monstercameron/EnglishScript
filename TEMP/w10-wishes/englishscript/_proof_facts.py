from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from types import MappingProxyType
from collections.abc import Mapping


@dataclass(frozen=True)
class VerifiedFact:
    source: str
    scope: str
    step_index: int
    line: int
    status: str
    assumptions: tuple[str, ...]
    subjects: tuple[str, ...]
    predicate: dict
    promise: object
    condition: object

    def to_dict(self):
        return {
            "source": self.source,
            "scope": self.scope,
            "step_index": self.step_index,
            "line": self.line,
            "status": self.status,
            "assumptions": list(self.assumptions),
            "subjects": list(self.subjects),
            "predicate": _thaw(self.predicate),
        }


def _freeze(value):
    if isinstance(value, Mapping):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        return tuple(_freeze(item) for item in value)
    return value


def _thaw(value):
    if isinstance(value, Mapping):
        return {key: _thaw(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return [_thaw(item) for item in value]
    return value


def canonical_predicate(expr):
    from .prover import SAbs, SBin, SCmp, SConst, SNeg, SNot, SVar

    if isinstance(expr, SConst):
        if expr.type_ == "number" and isinstance(expr.value, (int, Fraction)) and not isinstance(expr.value, bool):
            value = Fraction(expr.value)
            return {"const": {"type": "number", "numerator": value.numerator,
                              "denominator": value.denominator}}
        if expr.type_ == "yes or no" and isinstance(expr.value, bool):
            return {"const": {"type": "yes or no", "value": expr.value}}
        if expr.type_ == "text" and isinstance(expr.value, str):
            return {"const": {"type": "text", "value": expr.value}}
        return None
    if isinstance(expr, SVar):
        if expr.type_ not in ("number", "yes or no", "text") or not isinstance(expr.slot, str):
            return None
        return {"var": {"slot": expr.slot, "type": expr.type_}}
    if isinstance(expr, SBin):
        op = {"+": "add", "-": "sub", "*": "mul", "/": "div", "%": "mod"}.get(expr.op)
        if op is None or expr.type_ != "number":
            return None
        left = canonical_predicate(expr.left)
        right = canonical_predicate(expr.right)
        if left is None or right is None:
            return None
        return {"binary": {"op": op, "type": "number", "left": left, "right": right}}
    if isinstance(expr, SCmp):
        op = {"==": "eq", "!=": "ne", "<": "lt", "<=": "le", ">": "gt", ">=": "ge"}.get(expr.op)
        if op is None:
            return None
        left = canonical_predicate(expr.left)
        right = canonical_predicate(expr.right)
        if left is None or right is None:
            return None
        return {"cmp": op, "left": left, "right": right}
    if isinstance(expr, SNeg):
        if expr.type_ != "number":
            return None
        inner = canonical_predicate(expr.inner)
        return None if inner is None else {"unary": {"op": "neg", "type": "number", "inner": inner}}
    if isinstance(expr, SAbs):
        if expr.type_ != "number":
            return None
        inner = canonical_predicate(expr.inner)
        return None if inner is None else {"unary": {"op": "abs", "type": "number", "inner": inner}}
    if isinstance(expr, SNot):
        inner = canonical_predicate(expr.inner)
        return None if inner is None else {"unary": {"op": "not", "type": "yes or no", "inner": inner}}
    return None


def _subjects(predicate):
    found = set()

    def walk(node):
        if not isinstance(node, Mapping):
            return
        if "var" in node:
            found.add(node["var"]["slot"])
        for value in node.values():
            if isinstance(value, Mapping):
                walk(value)

    walk(predicate)
    return tuple(sorted(found))


def export_verified_facts(program):
    compiler = getattr(program, "compiler", None)
    if compiler is None or not hasattr(compiler, "check_promises"):
        return ()
    from .prover import SPromise

    compiled_results = tuple(getattr(compiler, "proof_results", ()))
    compiled_by_line = {}
    for result in compiled_results:
        line = getattr(result, "line", None)
        if line is not None:
            compiled_by_line.setdefault(id(line), []).append(result)

    promises = []
    for index, step in enumerate(program.steps):
        promise = getattr(step, "sym", None)
        if not isinstance(promise, SPromise) or promise.assumptions:
            continue
        original = [
            result for result in compiled_by_line.get(id(promise.line), ())
            if result.status == "holds"
            and result.message == "holds"
            and result.proof_condition is promise.cond
            and result.assumptions == frozenset()
        ]
        predicate = canonical_predicate(promise.cond)
        if len(original) == 1 and predicate is not None:
            predicate = _freeze(predicate)
            promises.append((index, promise, predicate))
    if not promises:
        return ()

    results = compiler.check_promises(program.steps, linting=True, check_rules=True)
    results_by_line = {}
    for result in results:
        line = getattr(result, "line", None)
        if line is not None:
            results_by_line.setdefault(id(line), []).append(result)

    source = getattr(getattr(compiler, "main", None), "path", None)
    if source is None:
        source = getattr(getattr(compiler, "main", None), "name", None)
    source = str(source or "<memory>")
    facts = []
    for index, promise, predicate in promises:
        matches = [
            result for result in results_by_line.get(id(promise.line), ())
            if result.status == "holds"
            and result.message == "holds"
            and result.proof_condition is promise.cond
            and result.assumptions == frozenset()
        ]
        if len(matches) != 1:
            continue
        facts.append(VerifiedFact(
            source=source,
            scope="main",
            step_index=index,
            line=promise.line.number,
            status="holds",
            assumptions=(),
            subjects=_subjects(predicate),
            predicate=predicate,
            promise=promise,
            condition=promise.cond,
        ))
    return tuple(facts)
