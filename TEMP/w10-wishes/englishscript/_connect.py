from __future__ import annotations

from dataclasses import dataclass
import hashlib

from . import compile_source


SUPPORTED_TYPES = {"number", "money", "percent", "time", "yes or no"}


@dataclass(frozen=True)
class Endpoint:
    compiler: object
    operation: object
    kind: str

    @property
    def params(self):
        return self.operation.params

    @property
    def name(self):
        return self.operation.verb if self.kind == "verb" else self.operation.name


def connect_sources(source_a: str, source_b: str, *, path_a="A.english", path_b="B.english",
                    folder_a=None, folder_b=None) -> dict:
    """Compare exact compiled signatures and prove directional post-to-pre entailment."""
    program_a = compile_source(source_a, folder_a, path_a)
    program_b = compile_source(source_b, folder_b, path_b)
    comp_a, comp_b = program_a.compiler, program_b.compiler
    endpoints_a = _endpoints(comp_a)
    endpoints_b = _endpoints(comp_b)
    candidates = []
    compatible = []

    for left in endpoints_a:
        for right in endpoints_b:
            signature_a = _signature(left)
            signature_b = _signature(right)
            entry = {
                "from": left.name,
                "to": right.name,
                "source_signature": signature_a,
                "target_signature": signature_b,
                "status": "refused",
                "method": "none",
                "reason": None,
                "guarantees": [],
                "assumptions": [],
                "counterexample": None,
                "privacy": {"source": "not_checked", "target": "not_checked"},
                "authority": {"source": "not_checked", "target": "not_checked"},
                "authority_transfer": False,
                "code_generated": False,
            }
            if left.kind != right.kind:
                entry["reason"] = "Operation kinds differ."
            elif not _same_signature(left, right):
                entry["reason"] = "Typed signatures do not match exactly."
            else:
                entry["privacy"] = {
                    "source": _privacy_restriction(left),
                    "target": _privacy_restriction(right),
                }
                entry["authority"] = {
                    "source": _authority_restriction(left),
                    "target": _authority_restriction(right),
                }
                guarantee_clauses = _clauses(left.operation, "post")
                assumption_clauses = _clauses(right.operation, "pre")
                entry["guarantees"] = [_clause_text(item) for item in guarantee_clauses]
                entry["assumptions"] = [_clause_text(item) for item in assumption_clauses]
                reason = (
                    _endpoint_restriction(left)
                    or _endpoint_restriction(right)
                    or entry["privacy"]["source"]
                    or entry["privacy"]["target"]
                    or entry["authority"]["source"]
                    or entry["authority"]["target"]
                )
                if reason:
                    entry["reason"] = reason
                elif not guarantee_clauses:
                    entry["reason"] = "The source operation has no explicit postcondition guarantee."
                elif not assumption_clauses:
                    entry["reason"] = "The target operation has no explicit precondition assumption."
                else:
                    result = _entails(left, right, guarantee_clauses, assumption_clauses)
                    entry.update(result)
            candidates.append(entry)
            if entry["status"] == "compatible":
                compatible.append(entry)

    if not endpoints_a or not endpoints_b:
        reason = "Each source must export at least one supported verb or workout."
        status = "refused"
    elif not candidates:
        reason = "No public operation pairs have the same exact typed signature."
        status = "refused"
    elif not compatible:
        reason = "No candidate passed every typed and directional contract check."
        status = "refused"
    else:
        reason = None
        status = "compatible"
    return {
        "protocol": "EnglishScript Connect Report 1",
        "status": status,
        "read_only": True,
        "authority_transfer": False,
        "code_generated": False,
        "sources": [
            {"path": str(path_a), "sha256": _sha256(source_a)},
            {"path": str(path_b), "sha256": _sha256(source_b)},
        ],
        "reason": reason,
        "candidates": candidates,
        "limits": [
            "Pairs are candidates based on exact compiled parameter shapes; names do not establish shared meaning.",
            "Only explicit, proved linear numeric and Boolean pre/post clauses are checked.",
            "Role views, authority, privacy flow, lifecycle, protocol ordering, and runtime behavior are not transferred.",
            "No adapter code is generated and no input program is run.",
        ],
    }


def _sha256(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _endpoints(compiler):
    found = []
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if shape.unit is not compiler.main or getattr(shape.line, "library", None):
                continue
            if not shape.unit.shares_name(shape.verb):
                continue
            found.append(Endpoint(compiler, shape, "verb"))
    for _, workout in compiler.workouts.every():
        if workout.unit is not compiler.main or getattr(workout.line, "library", None):
            continue
        if not workout.unit.shares_name(workout.name):
            continue
        found.append(Endpoint(compiler, workout, "workout"))
    return found


def _signature(endpoint):
    compiler = endpoint.compiler
    return {
        "kind": endpoint.kind,
        "parameters": [
            {"position": i, "preposition": p.prep, "type": compiler.type_text(p.type),
             "canonical_type": p.type}
            for i, p in enumerate(endpoint.params)
        ],
        "result": (compiler.type_text(endpoint.operation.type)
                   if endpoint.kind == "workout" else None),
    }


def _same_signature(left, right):
    if len(left.params) != len(right.params):
        return False
    if left.kind == "workout" and left.operation.type != right.operation.type:
        return False
    for a, b in zip(left.params, right.params):
        if a.prep != b.prep or a.type != b.type:
            return False
        if a.type not in SUPPORTED_TYPES and not a.type.startswith("\0measure:"):
            return False
    return True


def _endpoint_restriction(endpoint):
    if (getattr(endpoint.operation, "actual_effects", None) or
            getattr(endpoint.operation, "may_effects", None)):
        return "Operations declaring runtime effects are outside this report."
    if getattr(endpoint.operation, "asks", None) or getattr(endpoint.operation, "returns_protected", False):
        return "Interactive or protected-result operations are outside this report."
    return None


def _authority_restriction(endpoint):
    from ._contracts import authority_rules_for
    if getattr(endpoint.operation, "needs_actor", False) or authority_rules_for(endpoint.compiler, endpoint.name):
        return "Authority policy cannot be transferred or discharged by this report."
    return None


def _privacy_restriction(endpoint):
    compiler = endpoint.compiler
    operation = endpoint.operation
    if getattr(operation, "returns_protected", False):
        return "The operation returns protected data."
    for param in endpoint.params:
        if compiler.type_contains_protected(param.type):
            return f'The "{param.name}" parameter contains protected data.'
        kind = compiler.kinds.get(param.type)
        if kind is not None and getattr(kind, "private_fields", None):
            return f'The "{param.name}" parameter has private fields.'
    if endpoint.kind == "workout" and compiler.type_contains_protected(operation.type):
        return "The workout returns protected data."
    views = [
        view for view in getattr(compiler, "role_views", {}).values()
        if getattr(view, "line", None) is not None
        and getattr(view.line, "library", None) is None
    ]
    if views:
        names = ", ".join(sorted({view.role for view in views}))
        return f"Role-view disclosure rules for {names} cannot be checked for this transfer."
    private_kinds = [
        kind for kind in compiler.kinds.values()
        if getattr(kind, "private_fields", None)
    ]
    if private_kinds and (_clauses(operation, "pre") or _clauses(operation, "post")):
        return "The program declares private fields, and contract privacy dependencies are not tracked by this report."
    return None


def _clauses(operation, which):
    clauses = tuple(getattr(operation, f"{which}_clauses", ()) or ())
    if clauses:
        return clauses
    sym = getattr(operation, f"{which}_sym", None)
    line = getattr(operation, f"{which}_line", None)
    return ((sym, line),) if sym is not None else ()


def _clause_text(clause):
    _sym, line = clause
    return line.text.strip() if line is not None else "<unlabelled contract clause>"


def _entails(source, target, guarantees, assumptions):
    from .describe import _eval_sym_val_in_model, _format_val, _alias_role_values
    from .prover import SUnknown, Verifier, _CantTell

    source_v = Verifier(source.compiler, check_rules=False)
    target_v = Verifier(target.compiler, check_rules=False)
    source_op = source.operation
    try:
        states = source_v._init_role_states(
            source.params,
            getattr(source_op, "pre_sym", None),
            getattr(source_op, "pre_line", None),
            pre_clauses=_clauses(source_op, "pre"),
        )
        if not states:
            return {"status": "refused", "method": "symbolic implication",
                    "reason": "The source assumptions have no known reachable input."}
        for guarantee, _ in guarantees:
            if guarantee is None or isinstance(guarantee, SUnknown):
                return {"status": "refused", "method": "symbolic implication",
                        "reason": "A source guarantee is opaque or unknown."}
            if any(not state.check_sat()[0] for state in states):
                return {"status": "refused", "method": "unknown",
                        "reason": "A source assumption has no concrete satisfiable state."}
            for state in states:
                failures = source_v._split_cond(guarantee, False, state.copy())
                if any(failure.check_sat()[0] for failure in failures):
                    return {"status": "refused", "method": "unknown",
                            "reason": "A source guarantee is not proved to hold on every reachable input."}
            next_states = []
            for state in states:
                next_states.extend(source_v._split_cond(guarantee, True, state.copy()))
            if not next_states:
                return {"status": "refused", "method": "symbolic implication",
                        "reason": "The source guarantees have no known reachable state."}
            states = next_states

        for assumption, _ in assumptions:
            if assumption is None or isinstance(assumption, SUnknown):
                return {"status": "refused", "method": "symbolic implication",
                        "reason": "A target assumption is opaque or unknown."}
            for state in states:
                input_state = state.copy()
                aliased = _alias_role_values(state, source.params, target.params)
                counterexamples = [probe for probe in target_v._split_cond(assumption, False, aliased)
                                   if probe.check_sat()[0]]
                if counterexamples:
                    probe = counterexamples[0]
                    sat, model = probe.check_sat()
                    witness = {}
                    if sat:
                        for param in source.params:
                            value = _eval_sym_val_in_model(input_state.env.get(param.name), model)
                            if value is not None:
                                witness[param.name] = _format_val(value, param.type)
                    return {
                        "status": "incompatible",
                        "method": "symbolic counterexample",
                        "reason": "The source guarantees do not entail every target assumption.",
                        "counterexample": witness,
                    }
        return {"status": "compatible", "method": "symbolic implication",
                "reason": "Every target assumption follows from the source preconditions and guarantees."}
    except (_CantTell, ValueError, TypeError, ArithmeticError) as error:
        return {"status": "refused", "method": "unknown",
                "reason": f"The contract fragment is not supported: {getattr(error, 'reason', str(error))}."}
