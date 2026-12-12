from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import statistics
import tempfile
import time
from types import MappingProxyType

from .pgre import (
    _WORKOUT_PREPS,
    _article,
    _extract_input_specs,
    _format_type,
    _normalize_bound,
    _prepare_calculation_body,
)


@dataclass(frozen=True)
class OptimizationReport:
    accepted: bool
    reason: str | None
    original_operations: int | None
    candidate_operations: int | None
    proof_summary: object
    candidate_sha256: str | None


def _source(original, candidate, specs, return_type, proof_conds, type_prelude):
    roles = []
    bounds = []
    for index, (name, type_name, constraints) in enumerate(specs):
        roles.append(f"{_WORKOUT_PREPS[index]} {_article(name)} ({_format_type(type_name)})")
        for constraint in constraints:
            bound = _normalize_bound(name, constraint)
            if bound:
                bounds.append(f"  This value works only when {bound}.")
    suffix = " " + " ".join(roles) if roles else ""
    conditions = []
    for raw in proof_conds:
        condition = str(raw).strip()
        for prefix in ("in every case,", "in every case ", "by the end,", "by the end "):
            if condition.lower().startswith(prefix):
                condition = condition[len(prefix):].strip()
                break
        if condition:
            conditions.append(f"  By the end, {condition.rstrip('.') }.")
    lines = [type_prelude.strip()] if type_prelude.strip() else []
    if lines:
        lines.append("")
    for name, body in (("original", original), ("candidate", candidate)):
        lines.extend([f"To work out the {name} ({_format_type(return_type)}){suffix}:", *bounds,
                      "  This value never fails.", *conditions, *_prepare_calculation_body(body), ""])
    return "\n".join(lines)


def _operation_count(steps):
    from .prover import SAssign, SAugAssign, SBin, SConst, SNeg, SReturn, SVar

    count = 0

    def expression(node):
        nonlocal count
        if isinstance(node, (SConst, SVar)):
            return
        if isinstance(node, SBin) and node.op in ("+", "-", "*", "/"):
            count += 1
            expression(node.left)
            expression(node.right)
            return
        if isinstance(node, SNeg):
            count += 1
            expression(node.inner)
            return
        raise ValueError("The operation count supports only constants, parameters, and linear arithmetic.")

    for step in steps:
        if isinstance(step, SAssign) and step.target_kind == "var":
            count += 1
            expression(step.expr)
        elif isinstance(step, SAugAssign) and step.target_kind == "var" and step.op in ("+", "-", "*", "/"):
            count += 1
            expression(step.expr)
        elif isinstance(step, SReturn) and step.expr is not None:
            expression(step.expr)
        else:
            raise ValueError("The operation count supports straight-line local assignments and one returned value only.")
    if not steps or type(steps[-1]).__name__ != "SReturn" or sum(type(step).__name__ == "SReturn" for step in steps) != 1:
        raise ValueError("Each implementation must have exactly one final answer.")
    return count


def _prove_equivalent(compiler, original, candidate):
    from .pgre import _walk_sym_nodes
    from .prover import SAssign, SAugAssign, SVar, Verifier, _CantTell

    if len(original.params) != len(candidate.params):
        return False, "The public parameter signatures differ."
    original_shape = tuple((p.name, p.type, p.prep, p.by_kind) for p in original.params)
    candidate_shape = tuple((p.name, p.type, p.prep, p.by_kind) for p in candidate.params)
    if original_shape != candidate_shape or original.type != candidate.type:
        return False, "The public signatures differ."
    verifier = Verifier(compiler)
    try:
        initial = verifier._init_role_states(
            original.params, original.pre_sym, original.pre_line,
            pre_clauses=getattr(original, "pre_clauses", ()),
        )
        if len(initial) != 1:
            return False, "The input contract does not produce one provable symbolic state."
        base = initial[0].copy()
        bindings = {binding.slot: binding for _, binding in compiler.globals.names.items()}
        parameters = {param.name for param in original.params}
        global_reads = set()
        for owner in (original, candidate):
            local_writes = {
                step.target
                for step in owner.sym_body
                if isinstance(step, (SAssign, SAugAssign)) and step.target_kind == "var"
            }
            if local_writes & bindings.keys():
                return False, "A calculation may not assign to a top-level value."
            global_reads.update(
                node.slot for node in _walk_sym_nodes(owner.sym_body)
                if isinstance(node, SVar)
                and node.slot in bindings
                and node.slot not in parameters
            )
        for slot in sorted(global_reads):
            if slot in base.env:
                continue
            binding = bindings[slot]
            value = verifier._make_unknown_for_type(base, binding.type, slot, source="var")
            base.env[slot] = value
            base.old_env.setdefault(slot, value)
        original_returns = []
        candidate_returns = []
        if verifier._exec_steps(original.sym_body, [base.copy()], return_bucket=original_returns):
            return False, "The original has an unreturned path."
        if verifier._exec_steps(candidate.sym_body, [base.copy()], return_bucket=candidate_returns):
            return False, "The candidate has an unreturned path."
        if len(original_returns) != 1 or len(candidate_returns) != 1:
            return False, "Both implementations must have one straight-line result."
        original_state, left = original_returns[0]
        candidate_state, right = candidate_returns[0]
        if original_state.approx_used or candidate_state.approx_used:
            return False, "A calculation used an approximation."
        if len(original_state.metas) != len(base.metas) or len(candidate_state.metas) != len(base.metas):
            return False, "A calculation introduced an independent unknown value."
        if left[0] == "unknown" or right[0] == "unknown":
            return False, "The prover produced an unknown result."
        left_term = verifier._to_lin(left)
        right_term = verifier._to_lin(right)
        if left_term is None or right_term is None:
            return False, "Equivalence is supported only for exact linear numeric results."
        difference = left_term - right_term
        below = base.copy()
        below.add_lin(difference, "<", 0)
        above = base.copy()
        above.add_lin(difference, ">", 0)
        below_result = below.check_sat()
        above_result = above.check_sat()
        if (not isinstance(below_result, tuple) or not below_result
                or type(below_result[0]) is not bool
                or not isinstance(above_result, tuple) or not above_result
                or type(above_result[0]) is not bool):
            return False, "The prover did not return definite SAT results for both directions."
        below_sat, above_sat = below_result[0], above_result[0]
        if below_sat or above_sat:
            return False, "The prover found inputs on which the results differ."
        if base.approx_used or below.approx_used or above.approx_used:
            return False, "The equivalence proof used an approximation."
        return True, None
    except _CantTell as error:
        return False, f"The prover could not decide equivalence: {error.reason}."
    except Exception:
        return False, "The prover could not complete the equivalence check."


def _prove_unbounded_equivalent(original_source, candidate_source, specs, return_type, type_prelude):
    unbounded_specs = [(name, type_name, []) for name, type_name, _bounds in specs]
    try:
        from .compiler import prove_source
        from .lexer import EnglishError
        source = _source(original_source, candidate_source, unbounded_specs, return_type, [], type_prelude)
        try:
            results, _proved_rules, compiler = prove_source(source)
        except EnglishError as error:
            return False, f"The unbounded proof source could not compile: {error.message}"
        if not results or any(result.status != "holds" for result in results):
            return False, "The implementations do not both satisfy the total calculation contract for every value in their declared types."
        original = compiler.workouts.get("original")
        candidate = compiler.workouts.get("candidate")
        if original is None or candidate is None:
            return False, "The unbounded implementations could not be compiled."
        from .pgre import _check_pure_calculation
        for owner in (original, candidate):
            purity_error = _check_pure_calculation(owner, compiler)
            if purity_error:
                return False, purity_error
            if getattr(owner, "written_globals_set", set()):
                return False, "An unboundedly reviewed calculation may not write global state."
        if original.direct_effects != candidate.direct_effects or original.actual_effects != candidate.actual_effects:
            return False, "The effect summaries differ when input bounds are removed."
        if original.direct_reads_external != candidate.direct_reads_external:
            return False, "The external read summaries differ when input bounds are removed."
        return _prove_equivalent(compiler, original, candidate)
    except Exception:
        return False, "The unbounded equivalence check failed closed."


def _input_scope(inputs, cases=None):
    specs, error = _extract_input_specs(inputs)
    declared = [] if error else [
        {"name": name, "type": type_name, "specified_bounds": list(bounds)}
        for name, type_name, bounds in specs
    ]
    return {
        "equivalence": "all values permitted by each declared input type; specification bounds are not assumed",
        "contract_guarantees": "verified under the input bounds shown below",
        "benchmark": f"only the {len(cases)} supplied named-input cases" if isinstance(cases, list) else "not measured",
        "declared_inputs": declared,
    }


def verify_optimization(
    original_source: str,
    candidate_source: str,
    inputs: list[dict],
    return_type: str,
    proof_conds: list[str],
    *,
    type_prelude: str = "",
) -> OptimizationReport:
    def reject(reason, old_count=None, new_count=None, summary=None):
        return OptimizationReport(False, reason, old_count, new_count,
                                  MappingProxyType(dict(summary or {"status": "rejected"})), None)

    if not isinstance(original_source, str) or not original_source.strip():
        return reject("The original implementation is empty.")
    if not isinstance(candidate_source, str) or not candidate_source.strip():
        return reject("The candidate implementation is empty.")
    specs, error = _extract_input_specs(inputs)
    if error:
        return reject(error)
    if len(specs) > len(_WORKOUT_PREPS):
        return reject(f"At most {len(_WORKOUT_PREPS)} inputs are supported.")
    try:
        from .pgre import verify_candidate_calculation
        original_proof, original_error = verify_candidate_calculation(
            original_source, inputs, return_type, proof_conds, type_prelude=type_prelude,
        )
        candidate_proof, candidate_error = verify_candidate_calculation(
            candidate_source, inputs, return_type, proof_conds, type_prelude=type_prelude,
        )
        if original_error or original_proof is None:
            return reject(f"The original fails its verified contract: {original_error or 'unknown proof result'}")
        if candidate_error or candidate_proof is None:
            return reject(f"The candidate fails its verified contract: {candidate_error or 'unknown proof result'}")
        program_source = _source(original_source, candidate_source, specs, return_type, proof_conds, type_prelude)
        from .compiler import prove_source
        from .lexer import EnglishError
        try:
            results, _proved_rules, compiler = prove_source(program_source)
        except EnglishError as error:
            return reject(error.message)
        if not results or any(result.status != "holds" for result in results):
            return reject("The combined source did not prove every contract obligation.")
        original = compiler.workouts.get("original")
        candidate = compiler.workouts.get("candidate")
        if original is None or candidate is None:
            return reject("The paired implementations could not be compiled.")
        from .pgre import _check_pure_calculation
        for owner in (original, candidate):
            purity_error = _check_pure_calculation(owner, compiler)
            if purity_error:
                return reject(purity_error)
            if getattr(owner, "written_globals_set", set()):
                return reject("A verified optimization may not write global state.")
        if original.direct_effects != candidate.direct_effects or original.actual_effects != candidate.actual_effects:
            return reject("The effect summaries differ.")
        if original.direct_reads_external != candidate.direct_reads_external:
            return reject("The external read summaries differ.")
        try:
            old_count = _operation_count(original.sym_body)
            new_count = _operation_count(candidate.sym_body)
        except ValueError as error:
            return reject(str(error))
        equivalent, reason = _prove_equivalent(compiler, original, candidate)
        if not equivalent:
            return reject(reason, old_count, new_count, {
                "status": "rejected",
                "bounded_equivalence": "not proved",
                "equivalence_scope": "the explicit input bounds in the review specification",
                "input_scope": _input_scope(inputs),
            })
        summary_data = {
            "status": "holds",
            "backend": "EnglishScript prover",
            "equivalence": "proved",
            "bounded_equivalence": "proved under explicit specification bounds",
            "unbounded_equivalence": "checking",
            "equivalence_scope": "all values permitted by declared input types; explicit specification bounds omitted",
            "input_scope": _input_scope(inputs),
            "signature": "preserved",
            "effects": "equal and pure",
            "guarantees": "proved for both implementations",
            "original_guarantees": original_proof.proof_summary["checked"],
            "candidate_guarantees": candidate_proof.proof_summary["checked"],
            "operation_metric": "proved symbolic arithmetic and local assignment nodes",
        }
        unbounded, unbounded_reason = _prove_unbounded_equivalent(
            original_source, candidate_source, specs, return_type, type_prelude,
        )
        if not unbounded:
            summary_data["status"] = "rejected"
            summary_data["equivalence"] = "not proved over all values in the declared types"
            summary_data["bounded_equivalence"] = "proved only under explicit specification bounds"
            summary_data["unbounded_equivalence"] = "not proved"
            summary_data["bounded_evidence_limit"] = "Bounded equivalence cannot authorize applying a standalone source without matching runtime guards."
            return reject(
                f"The candidate is equivalent only under the specification bounds; applying it requires equivalence for every value in the declared types. {unbounded_reason}",
                old_count, new_count, summary_data,
            )
        summary_data["unbounded_equivalence"] = "proved"
        summary = MappingProxyType(summary_data)
        if new_count >= old_count:
            return reject("The candidate is equivalent and safe but does not reduce the deterministic operation count.",
                          old_count, new_count, summary)
        candidate_hash = hashlib.sha256(candidate_source.encode("utf-8")).hexdigest()
        return OptimizationReport(True, None, old_count, new_count, summary, candidate_hash)
    except Exception:
        return reject("Optimization verification failed closed.")


@dataclass(frozen=True)
class ImprovementReview:
    accepted: bool
    reason: str | None
    report: OptimizationReport
    benchmark: object
    baseline_sha256: str
    candidate_sha256: str
    review_sha256: str
    applied: bool = False


def _sha256_text(source):
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


def _review_sha256(original_source, candidate_source, spec):
    reviewed_spec = {
        key: value for key, value in spec.items()
        if key not in {"measurements", "benchmark_measurements", "benchmark_evidence"}
    }
    pinned = {
        "baseline_sha256": _sha256_text(original_source),
        "candidate_sha256": _sha256_text(candidate_source),
        "spec": reviewed_spec,
    }
    encoded = json.dumps(pinned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _benchmark_pair(original, candidate, cases, rounds, iterations):
    samples = {"original": [], "candidate": []}
    for name, evaluator in (("original", original), ("candidate", candidate)):
        for case in cases:
            evaluator(case)
    for round_number in range(rounds + 1):
        order = (("original", original), ("candidate", candidate))
        if round_number % 2:
            order = tuple(reversed(order))
        if round_number == 0:
            for _, evaluator in order:
                for case in cases:
                    evaluator(case)
            continue
        for name, evaluator in order:
            started = time.perf_counter_ns()
            for _ in range(iterations):
                for case in cases:
                    evaluator(case)
            elapsed = time.perf_counter_ns() - started
            samples[name].append(elapsed / (iterations * len(cases)))
    original_median = statistics.median(samples["original"])
    candidate_median = statistics.median(samples["candidate"])
    if original_median <= 0 or candidate_median <= 0:
        raise ValueError("The benchmark timer did not produce positive measurements.")
    speedup = original_median / candidate_median
    evidence = {
        "method": "perf_counter_ns paired repeated evaluator runs",
        "rounds": rounds,
        "iterations_per_case_per_round": iterations,
        "case_count": len(cases),
        "calls_per_implementation_per_round": iterations * len(cases),
        "original_ns_per_case_median": original_median,
        "candidate_ns_per_case_median": candidate_median,
        "original_ns_per_case_samples": samples["original"],
        "candidate_ns_per_case_samples": samples["candidate"],
        "observed_speedup": speedup,
        "candidate_measured_faster": candidate_median < original_median,
    }
    return evidence


def review_improvement(
    original_source,
    candidate_source,
    inputs,
    return_type,
    proof_conds,
    cases,
    *,
    type_prelude="",
    rounds=5,
    iterations=1000,
    review_spec=None,
):
    spec = review_spec if review_spec is not None else {
        "inputs": inputs,
        "return_type": return_type,
        "proof_conds": proof_conds,
        "cases": cases,
        "type_prelude": type_prelude,
        "rounds": rounds,
        "iterations": iterations,
    }
    review_hash = _review_sha256(original_source, candidate_source, spec)
    report = verify_optimization(
        original_source, candidate_source, inputs, return_type, proof_conds,
        type_prelude=type_prelude,
    )
    baseline_hash = _sha256_text(original_source)
    candidate_hash = _sha256_text(candidate_source)
    failed_benchmark = MappingProxyType({"status": "not-run"})
    if not report.accepted:
        return ImprovementReview(False, report.reason, report, failed_benchmark,
                                 baseline_hash, candidate_hash, review_hash)
    if not isinstance(cases, list) or not cases or any(not isinstance(case, dict) for case in cases):
        return ImprovementReview(False, "Measured review requires at least one named-input case.", report,
                                 failed_benchmark, baseline_hash, candidate_hash, review_hash)
    if type(rounds) is not int or rounds < 3:
        return ImprovementReview(False, "Measured review requires at least three timed rounds.", report,
                                 failed_benchmark, baseline_hash, candidate_hash, review_hash)
    if type(iterations) is not int or iterations < 1:
        return ImprovementReview(False, "Measured review requires at least one iteration per case.", report,
                                 failed_benchmark, baseline_hash, candidate_hash, review_hash)
    try:
        from .pgre import verify_candidate_calculation
        original, error = verify_candidate_calculation(
            original_source, inputs, return_type, proof_conds, type_prelude=type_prelude,
        )
        if error or original is None:
            raise ValueError("The original could not be prepared for measurement.")
        candidate, error = verify_candidate_calculation(
            candidate_source, inputs, return_type, proof_conds, type_prelude=type_prelude,
        )
        if error or candidate is None:
            raise ValueError("The candidate could not be prepared for measurement.")
        specs, spec_error = _extract_input_specs(inputs)
        if spec_error:
            raise ValueError(spec_error)
        from ._verified_calculation import _build_input_checker, _calculation_source
        bound_source = _calculation_source(original_source, specs, return_type, proof_conds, type_prelude)
        check_inputs = _build_input_checker(bound_source)
        for case in cases:
            check_inputs(case)
        evidence = _benchmark_pair(original.evaluator, candidate.evaluator, cases, rounds, iterations)
    except Exception as error:
        return ImprovementReview(False, f"Measured review failed closed: {error}", report,
                                 failed_benchmark, baseline_hash, candidate_hash, review_hash)
    if not evidence["candidate_measured_faster"]:
        return ImprovementReview(False, "The candidate is proved equivalent but was not faster in the measured benchmark.",
                                 report, MappingProxyType(evidence), baseline_hash, candidate_hash, review_hash)
    return ImprovementReview(True, None, report, MappingProxyType(evidence), baseline_hash, candidate_hash, review_hash)


def _read_review_spec(path):
    with open(path, encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("The review specification must be a JSON object.")
    required = ("inputs", "return_type", "proof_conds", "cases")
    missing = [key for key in required if key not in data]
    if missing:
        raise ValueError("The review specification is missing: " + ", ".join(missing) + ".")
    return data


_REVIEWER_LIMITS = (
    "The command cannot authenticate reviewer identity or authority. The review digest binds source and specification contents, "
    "not file paths; benchmark results cover only the supplied cases and do not prove speed on unseen inputs."
)


def _review_payload(review, applied=False, inputs=None, cases=None):
    return {
        "accepted": review.accepted,
        "reason": review.reason,
        "proof": dict(review.report.proof_summary),
        "original_operations": review.report.original_operations,
        "candidate_operations": review.report.candidate_operations,
        "benchmark": dict(review.benchmark),
        "input_scope": _input_scope(inputs or [], cases),
        "reviewer_limits": _REVIEWER_LIMITS,
        "baseline_sha256": review.baseline_sha256,
        "candidate_sha256": review.candidate_sha256,
        "review_sha256": review.review_sha256,
        "pinned_sha256": review.candidate_sha256 if applied else None,
        "applied": bool(applied),
    }


def _accept_candidate(original_path, candidate_path, spec_path, original_source, candidate_source, spec, review,
                      supplied_review_sha256):
    original_file = Path(original_path)
    candidate_file = Path(candidate_path)
    if original_file.resolve() == candidate_file.resolve():
        return False, "The baseline and candidate must be separate files."
    try:
        if supplied_review_sha256 != review.review_sha256:
            return False, "The supplied review digest does not match this baseline, candidate, and specification."
        if _sha256_text(original_file.read_text(encoding="utf-8")) != review.baseline_sha256:
            return False, "The baseline changed during review; nothing was applied."
        if _sha256_text(candidate_file.read_text(encoding="utf-8")) != review.candidate_sha256:
            return False, "The candidate changed during review; nothing was applied."
        fresh_original = original_file.read_text(encoding="utf-8")
        fresh_candidate = candidate_file.read_text(encoding="utf-8")
        with open(spec_path, encoding="utf-8") as handle:
            fresh_spec = json.load(handle)
        if _review_sha256(fresh_original, fresh_candidate, fresh_spec) != supplied_review_sha256:
            return False, "The reviewed files or specification changed; nothing was applied."
        repeated = review_improvement(
            fresh_original, fresh_candidate, fresh_spec["inputs"], fresh_spec["return_type"],
            fresh_spec["proof_conds"], fresh_spec["cases"],
            type_prelude=fresh_spec.get("type_prelude", ""),
            rounds=fresh_spec.get("rounds", 5), iterations=fresh_spec.get("iterations", 1000),
            review_spec=fresh_spec,
        )
        if not repeated.accepted or repeated.review_sha256 != supplied_review_sha256:
            return False, "The candidate did not pass fresh proof and benchmark checks; nothing was applied."
        current_original = original_file.read_text(encoding="utf-8")
        current_candidate = candidate_file.read_text(encoding="utf-8")
        with open(spec_path, encoding="utf-8") as handle:
            current_spec = json.load(handle)
        if _review_sha256(current_original, current_candidate, current_spec) != supplied_review_sha256:
            return False, "The reviewed files or specification changed before acceptance; nothing was applied."
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=original_file.parent,
                                         prefix=original_file.name + ".", suffix=".review", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(candidate_source)
            handle.flush()
            os.fsync(handle.fileno())
        if _sha256_text(temporary.read_text(encoding="utf-8")) != review.candidate_sha256:
            temporary.unlink(missing_ok=True)
            return False, "The staged candidate did not match its pinned hash; nothing was applied."
        staged_original = original_file.read_text(encoding="utf-8")
        staged_candidate = candidate_file.read_text(encoding="utf-8")
        with open(spec_path, encoding="utf-8") as handle:
            staged_spec = json.load(handle)
        if _review_sha256(staged_original, staged_candidate, staged_spec) != supplied_review_sha256:
            temporary.unlink(missing_ok=True)
            return False, "The reviewed files or specification changed before acceptance; nothing was applied."
        os.replace(temporary, original_file)
        if _sha256_text(original_file.read_text(encoding="utf-8")) != review.candidate_sha256:
            return False, "The accepted file did not match its pinned hash."
        return True, None
    except Exception as error:
        try:
            if "temporary" in locals():
                temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return False, f"Acceptance failed closed: {error}"


def improvement_cli(argv=None):
    import argparse

    parser = argparse.ArgumentParser(
        prog="python -m englishscript improve",
        description="Prove, measure, review, and optionally apply a pure calculation improvement.",
    )
    parser.add_argument("original", help="the current .english source to protect")
    parser.add_argument("candidate", help="the proposed .english source")
    parser.add_argument("--spec", required=True, metavar="JSON",
                        help="inputs, return_type, proof_conds, cases, and optional benchmark settings")
    parser.add_argument("--accept", metavar="REVIEW_SHA256",
                        help="apply only the exact baseline, candidate, and specification identified by this review digest")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        original_path = Path(args.original)
        candidate_path = Path(args.candidate)
        original_source = original_path.read_text(encoding="utf-8")
        candidate_source = candidate_path.read_text(encoding="utf-8")
        spec = _read_review_spec(args.spec)
        review_hash = _review_sha256(original_source, candidate_source, spec)
        if args.accept is not None and args.accept != review_hash:
            report = verify_optimization(
                original_source, candidate_source, spec["inputs"], spec["return_type"], spec["proof_conds"],
                type_prelude=spec.get("type_prelude", ""),
            )
            review = ImprovementReview(False,
                                       "The supplied review digest does not match this baseline, candidate, and specification.",
                                       report, MappingProxyType({"status": "not-run"}),
                                       _sha256_text(original_source), _sha256_text(candidate_source), review_hash)
        else:
            review = review_improvement(
                original_source, candidate_source, spec["inputs"], spec["return_type"], spec["proof_conds"],
                spec["cases"], type_prelude=spec.get("type_prelude", ""),
                rounds=spec.get("rounds", 5), iterations=spec.get("iterations", 1000), review_spec=spec,
            )
    except (OSError, ValueError, TypeError, json.JSONDecodeError) as error:
        parser.error(str(error))
    applied = False
    if args.accept is not None:
        if not review.accepted:
            review = ImprovementReview(False, review.reason or "The review did not pass.", review.report,
                                       review.benchmark, review.baseline_sha256, review.candidate_sha256,
                                       review.review_sha256)
        else:
            applied, reason = _accept_candidate(args.original, args.candidate, args.spec, original_source,
                                                candidate_source, spec, review, args.accept)
            if not applied:
                review = ImprovementReview(False, reason, review.report, review.benchmark,
                                           review.baseline_sha256, review.candidate_sha256, review.review_sha256)
    payload = _review_payload(review, applied, spec["inputs"], spec["cases"])
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        status = "ACCEPTED AND APPLIED" if applied else "PROVED AND MEASURED" if review.accepted else "REFUSED"
        print(status)
        if review.reason:
            print(review.reason)
        scope = payload["input_scope"]
        print(f"Equivalence scope: {scope['equivalence']}.")
        print(f"Contract scope: {scope['contract_guarantees']}; benchmark scope: {scope['benchmark']}.")
        print(f"Reviewer limits: {_REVIEWER_LIMITS}")
        if review.accepted:
            print(f"Proof: {review.report.proof_summary['equivalence']} equivalence; "
                  f"{review.report.original_operations} → {review.report.candidate_operations} operations.")
            print(f"Measured median: {review.benchmark['original_ns_per_case_median']:.1f} → "
                  f"{review.benchmark['candidate_ns_per_case_median']:.1f} ns/case "
                  f"({review.benchmark['observed_speedup']:.3f}×).")
            print(f"Candidate SHA-256: {review.candidate_sha256}")
            if applied:
                print("The reviewed candidate was reverified, pinned, and applied to the original file.")
            else:
                print("No files were changed. Review the evidence, then rerun with --accept "
                      f"{review.review_sha256} to apply this exact review.")
    return 0 if review.accepted else 1
