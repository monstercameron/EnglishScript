from __future__ import annotations

from dataclasses import dataclass
import hashlib
import re

from . import compile_source
from .lexer import first_of_two
from ._connect_adapter import (
    ChoiceSet,
    ConnectChoiceError,
    _extract_private_literals,
    _norm,
    _scrub_private_text,
    format_connect_report,
    parse_choices,
    plan_pair,
    verify_and_write_adapter,
)
from .compiler import base


SUPPORTED_TYPES = {"number", "money", "percent", "time", "yes or no"}
_PRIVATE_DECL_RE = re.compile(r"\b(?:private|confidential|forgettable)\b", re.I)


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


def _needs_adapter_planner(left: Endpoint, right: Endpoint, adapter_mode: bool, choices: ChoiceSet) -> bool:
    if adapter_mode or choices.connect_pairs or choices.matches or choices.omits or choices.optional_defaults or choices.missing_defaults or choices.conversions:
        return True
    if left.kind == "workout" and right.kind == "verb":
        return True
    for ep in (left, right):
        comp = ep.compiler
        for param in ep.params:
            plain = base(param.type)
            if plain in comp.kinds or plain in comp.refinements:
                return True
            if param.type not in SUPPORTED_TYPES and not param.type.startswith("\0measure:"):
                return True
    if len(left.params) == len(right.params):
        for a, b in zip(left.params, right.params):
            if a.type.startswith("\0measure:") and b.type.startswith("\0measure:") and a.type == b.type:
                from ._dimensions import dimensions_for_type
                from ._connect_adapter import _base_units_for_dim
                dims = dimensions_for_type(a.type)
                ba, ua = _base_units_for_dim(left.compiler, dims)
                bb, ub = _base_units_for_dim(right.compiler, dims)
                if ba and bb:
                    if ba[0].name != bb[0].name:
                        return True
                    for uname in set(ua) & set(ub):
                        if ua[uname].scale != ub[uname].scale:
                            return True
    return False


def _program_has_private(compiler) -> bool:
    for kind in compiler.kinds.values():
        if getattr(kind, "private_fields", None):
            return True
        if compiler.forgettable_fields(kind.name):
            return True
    for cs in compiler.choice_sets.values():
        if any(getattr(cs, "private_fields", {}).values()):
            return True
    return False


def _compile_checked(source: str, folder, path):
    try:
        return compile_source(source, folder, path)
    except Exception as error:
        if _PRIVATE_DECL_RE.search(source):
            from .lexer import EnglishError
            if isinstance(error, EnglishError):
                raise EnglishError(
                    "The program with private declarations could not be compiled or proved.",
                    stage=error.stage,
                    teach=error.teach,
                ) from None
        raise


def connect_sources(
    source_a: str,
    source_b: str,
    *,
    path_a="A.english",
    path_b="B.english",
    folder_a=None,
    folder_b=None,
    unit_adapters=None,
    adapter_path=None,
    choices=None,
    choices_file=None,
    generate_adapter=False,
) -> dict:
    """Compare compiled contracts, prove compatibility, and optionally emit a proved adapter chapter."""
    adapter_mode = bool(adapter_path is not None or generate_adapter)
    parsed_choices = (
        choices
        if isinstance(choices, ChoiceSet)
        else parse_choices(choice_texts=choices, choices_file=choices_file)
    )
    with first_of_two():
        program_a = _compile_checked(source_a, folder_a, path_a)
    program_b = _compile_checked(source_b, folder_b, path_b)
    comp_a, comp_b = program_a.compiler, program_b.compiler
    has_private = _program_has_private(comp_a) or _program_has_private(comp_b)
    private_literals = _extract_private_literals(source_a, comp_a) | _extract_private_literals(source_b, comp_b)

    endpoints_a = _endpoints(comp_a)
    endpoints_b = _endpoints(comp_b)
    candidates = []
    compatible = []
    compatible_plans = []

    selected_pairs = set(parsed_choices.connect_pairs)
    matched_selected_pairs = set()

    for left in endpoints_a:
        for right in endpoints_b:
            pair_key = (_norm(left.name), _norm(right.name))
            if selected_pairs and pair_key not in selected_pairs:
                continue
            if selected_pairs:
                matched_selected_pairs.add(pair_key)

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
                "adapter": None,
                "choices_needed": [],
            }
            use_planner = _needs_adapter_planner(left, right, adapter_mode, parsed_choices)

            if not use_planner:
                if left.kind != right.kind:
                    entry["reason"] = "Operation kinds differ."
                elif not _same_signature(left, right):
                    entry["reason"] = "Typed signatures do not match exactly."
                else:
                    adapter, adapter_error = _unit_adapter(left, right, unit_adapters or {})
                    if adapter_error:
                        entry["reason"] = adapter_error
                        candidates.append(entry)
                        continue
                    entry["privacy"] = {
                        "source": _privacy_restriction(left),
                        "target": _privacy_restriction(right),
                    }
                    entry["authority"] = {
                        "source": _authority_restriction(left),
                        "target": _authority_restriction(right),
                    }
                    privacy_blocked = bool(entry["privacy"]["source"] or entry["privacy"]["target"])
                    guarantee_clauses = _clauses(left.operation, "post")
                    assumption_clauses = _clauses(right.operation, "pre")
                    if not privacy_blocked:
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
                        if entry["status"] == "compatible":
                            entry["adapter"] = adapter
            else:
                entry["privacy"] = {
                    "source": _privacy_restriction(left),
                    "target": _privacy_restriction(right),
                }
                entry["authority"] = {
                    "source": _authority_restriction(left),
                    "target": _authority_restriction(right),
                }
                privacy_blocked = bool(entry["privacy"]["source"] or entry["privacy"]["target"])
                guarantee_clauses = _clauses(left.operation, "post")
                assumption_clauses = _clauses(right.operation, "pre")
                if not privacy_blocked:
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
                    plan, plan_error, needed = plan_pair(
                        left, right, parsed_choices, strict_adapter=adapter_mode
                    )
                    if plan_error is not None:
                        entry["reason"] = _scrub_private_text(plan_error, private_literals, has_private)
                        entry["choices_needed"] = needed
                    else:
                        proof_check = verify_and_write_adapter(
                            [plan],
                            source_a,
                            source_b,
                            path_a=str(path_a),
                            path_b=str(path_b),
                            adapter_path=None,
                            private_literals=private_literals,
                            has_private=has_private,
                        )
                        if proof_check["status"] != "proved":
                            entry["status"] = "incompatible" if any(
                                p["status"] == "fails" for p in proof_check["proofs"]
                            ) else "refused"
                            entry["method"] = "adapter proof"
                            entry["reason"] = proof_check["reason"]
                            entry["proofs"] = proof_check["proofs"]
                        else:
                            entry["status"] = "compatible"
                            entry["method"] = "adapter proof"
                            entry["reason"] = proof_check["reason"]
                            entry["proofs"] = proof_check["proofs"]
                            entry["adapter"] = _plan_metadata(plan)
                            compatible_plans.append((entry, plan))

            candidates.append(entry)
            if entry["status"] == "compatible":
                compatible.append(entry)

    missing_selected = sorted(selected_pairs - matched_selected_pairs)
    report_choices_needed = []
    adapter_written = None
    adapter_sha256 = None
    adapter_source = None
    adapter_proofs = []
    code_generated = False

    if missing_selected:
        pair_desc = ", ".join(f"{a} -> {b}" for a, b in missing_selected)
        reason = f"Chosen connection pair(s) were not found in the exported operations: {pair_desc}."
        status = "refused"
    elif not endpoints_a or not endpoints_b:
        reason = "Each source must export at least one supported verb or workout."
        status = "refused"
    elif not candidates:
        reason = "No public operation pairs have the same exact typed signature."
        status = "refused"
    elif not compatible:
        reason = "No candidate passed every typed and directional contract check."
        status = "refused"
    elif adapter_mode:
        if len(compatible_plans) > 1 and not selected_pairs:
            options = [f"Connect {e['from']} to {e['to']}." for e, _ in compatible_plans]
            report_choices_needed = options
            names = ", ".join(f"{e['from']} -> {e['to']}" for e, _ in compatible_plans)
            reason = (
                f"Multiple operation pairs can be connected ({names}). "
                f'State which pair to connect, for example: "{options[0]}"'
            )
            status = "refused"
        else:
            plans_to_emit = [plan for _, plan in compatible_plans]
            if parsed_choices.conversions and not any(
                t.unit_note is not None for p in plans_to_emit for t in p.transfers
            ):
                reason = "A unit or currency conversion choice was given, but no adapted property used it."
                status = "refused"
            else:
                outcome = verify_and_write_adapter(
                    plans_to_emit,
                    source_a,
                    source_b,
                    path_a=str(path_a),
                    path_b=str(path_b),
                    adapter_path=adapter_path,
                    private_literals=private_literals,
                    has_private=has_private,
                )
                adapter_proofs = outcome["proofs"]
                if outcome["status"] != "proved":
                    status = "refused"
                    reason = outcome["reason"]
                else:
                    status = "compatible"
                    reason = None
                    adapter_source = outcome["source"]
                    adapter_sha256 = outcome["sha256"]
                    adapter_written = outcome["written_path"]
                    code_generated = adapter_written is not None
                    for entry, _ in compatible_plans:
                        entry["code_generated"] = code_generated
    else:
        reason = None
        status = "compatible"

    return {
        "protocol": "EnglishScript Connect Report 1",
        "status": status,
        "read_only": not code_generated,
        "authority_transfer": False,
        "code_generated": code_generated,
        "adapter_written": adapter_written,
        "adapter_sha256": adapter_sha256,
        "adapter_source": adapter_source if adapter_mode and status == "compatible" else None,
        "adapter_proofs": adapter_proofs,
        "choices_needed": report_choices_needed,
        "sources": [
            {"path": str(path_a), "sha256": _sha256(source_a)},
            {"path": str(path_b), "sha256": _sha256(source_b)},
        ],
        "reason": reason,
        "candidates": candidates,
        "limits": [
            "Adapter synthesis is deterministic and offline, using only compiled contracts and explicit human choices.",
            "Ambiguous field mappings, missing properties, optional-to-required defaults, undeclared unit scales, and lossy conversions are refused until an exact choice is supplied.",
            "Every generated adapter chapter pins both source and target contracts and must pass the normal compiler and prover before any file is written.",
            "Private fields, protected values, role views, authority policies, and runtime effects are refused and never transferred.",
            "Lifecycle choreography and multi-step protocol ordering are not synthesized.",
        ],
    }


def _plan_metadata(plan) -> dict:
    mappings = []
    conversions = []
    for transfer in plan.transfers:
        item = {
            "target": transfer.target_slot.name,
            "source": transfer.source_slot.name if transfer.source_slot is not None else None,
            "matched_by": transfer.matched_by,
        }
        if transfer.scale_factor != 1:
            item["scale_factor"] = f"{transfer.scale_factor.numerator}/{transfer.scale_factor.denominator}"
        if transfer.currency_rate is not None:
            item["currency_rate"] = f"{transfer.currency_rate.numerator}/{transfer.currency_rate.denominator}"
        if transfer.optional_default is not None:
            item["optional_default"] = transfer.optional_default
        if transfer.missing_default is not None:
            item["missing_default"] = transfer.missing_default
        mappings.append(item)
        if transfer.unit_note is not None:
            conversions.append({
                "target": transfer.target_slot.name,
                "source": transfer.source_slot.name if transfer.source_slot is not None else None,
                **transfer.unit_note,
            })
    return {
        "kind": "verified contract adapter",
        "mode": plan.mode,
        "mappings": mappings,
        "conversions": conversions,
        "omitted": [slot.name for slot in plan.omitted_sources],
    }


def _unit_adapter(source, target, requested):
    from ._dimensions import dimensions_for_type, has_origin

    if not isinstance(requested, dict):
        return None, "Unit adapters must be supplied as a parameter-index mapping."
    if len(requested) > 1:
        return None, "Only one unit conversion can be adapted in a connection."
    conversions = []
    for raw_position, units in requested.items():
        try:
            position = int(raw_position)
        except (TypeError, ValueError):
            return None, "A unit adapter parameter must use a valid zero-based parameter index."
        if position < 0 or position >= len(source.params):
            return None, "A unit adapter refers to a parameter that does not exist."
        if not isinstance(units, (tuple, list)) or len(units) != 2:
            return None, "A unit adapter must name one source unit and one target unit."
        source_param, target_param = source.params[position], target.params[position]
        dimensions = dimensions_for_type(source_param.type)
        if dimensions is None or not dimensions or has_origin(dimensions):
            return None, "Unit adapters require a linear measure parameter."
        source_unit = _find_unit(source.compiler, units[0])
        target_unit = _find_unit(target.compiler, units[1])
        if source_unit is None or target_unit is None:
            return None, "A selected unit is not declared and visible in its compiled program."
        if source_unit.dimensions != dimensions or target_unit.dimensions != dimensions:
            return None, "Selected units must have the parameter's exact compiled dimension."
        if source_unit.affine or target_unit.affine or source_unit.offset or target_unit.offset:
            return None, "Affine unit conversions are not supported by this adapter."
        if source_unit.name == target_unit.name and source.compiler is target.compiler:
            return None, "A unit adapter must convert between distinct unit declarations."
        factor = source_unit.scale / target_unit.scale
        conversions.append({
            "parameter": position,
            "source_name": source_param.name,
            "target_name": target_param.name,
            "from_unit": source_unit.name,
            "to_unit": target_unit.name,
            "factor": f"{factor.numerator}/{factor.denominator}",
            "formula": f"target = source * {factor.numerator}/{factor.denominator}",
            "exact": True,
        })
    return (None if not conversions else {"kind": "exact linear unit conversion", "parameters": conversions}), None


def _find_unit(compiler, name):
    registry = getattr(compiler, "measure_registry", None)
    if registry is None:
        return None
    key = " ".join(str(name).casefold().split())
    unit = registry.units.get(key)
    return unit if unit is not None else None


def _sha256(source):
    from . import _shown
    return _shown.digest(source.encode("utf-8"), _shown.names_private(source))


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
    effects = set(getattr(endpoint.operation, "actual_effects", None) or ())
    effects |= set(getattr(endpoint.operation, "may_effects", None) or ())
    if effects - {"user"}:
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
        kind = compiler.kinds.get(base(param.type))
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
            if any(not state.can_hold() for state in states):
                return {"status": "refused", "method": "unknown",
                        "reason": "A source assumption has no concrete satisfiable state."}
            for state in states:
                failures = source_v._split_cond(guarantee, False, state.copy())
                if any(failure.can_hold() for failure in failures):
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
                                   if probe.can_hold()]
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
