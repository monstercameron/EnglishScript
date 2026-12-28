from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from fractions import Fraction
import hashlib
import json
import re
import textwrap
from typing import Mapping

from ._revision_prelude import helper_prelude_for, prelude_for
from .pgre import (
    SealedContract,
    VerbSlot,
    VerifiedImpl,
    _clean_clause,
    _coerce_runtime_value,
    _format_type,
    _format_verb_param,
    _indent_body,
    _sha256_text,
    verify_candidate_rewrite,
)


REVISION_STEP_FUEL = 100_000
_MAX_VERIFIED_STEP_FUEL = REVISION_STEP_FUEL

_REVISION_CERTIFICATES = {}

_PRE_UPPER_RE = re.compile(
    r"\b(?:the\s+)?([a-z][a-z0-9 ]*?)\s+is\s+(at most|less than)\s+([0-9]+)\b",
    re.I,
)
_ANSWER_WORD_RE = re.compile(r"\bthe\s+answer\b", re.I)


@dataclass(frozen=True)
class RevisionResult:
    revision: int | None
    error: str | None


@dataclass
class _TrialState:
    trial_rev: int
    share_percent: int
    seed: int
    total_calls: int = 0
    trial_calls: int = 0
    matches: int = 0
    differences: int = 0


class _RevisionRuntimeFailure(Exception):
    def __init__(self, detail: str, teach: str = "promise_broken"):
        super().__init__(detail)
        self.detail = detail
        self.teach = teach


def _contract_payload(
    verb_id,
    params,
    return_type,
    pre_texts,
    post_texts,
    changes_only,
    never_fails,
    allowed_effects,
    depends_only_on,
):
    return {
        "verb_id": verb_id,
        "params": [list(param) for param in params],
        "return_type": return_type,
        "pre_texts": list(pre_texts),
        "post_texts": list(post_texts),
        "changes_only": list(changes_only),
        "never_fails": bool(never_fails),
        "allowed_effects": sorted(allowed_effects),
        "depends_only_on": None if depends_only_on is None else sorted(depends_only_on),
    }


def seal_contract(
    verb_id: str,
    params: tuple[tuple[str, str, str], ...],
    return_type: str | None,
    *,
    pre_texts: tuple[str, ...] = (),
    post_texts: tuple[str, ...] = (),
    changes_only: tuple[str, ...] = (),
    never_fails: bool = True,
    allowed_effects: frozenset[str] = frozenset(),
    depends_only_on: frozenset[str] | None = None,
) -> SealedContract:
    normalized_params = tuple((str(prep), str(name), str(kind)) for prep, name, kind in params)
    normalized_pre = tuple(str(item) for item in pre_texts)
    normalized_post = tuple(str(item) for item in post_texts)
    normalized_changes = tuple(str(item) for item in changes_only)
    normalized_effects = frozenset(str(item) for item in allowed_effects)
    normalized_dependencies = None if depends_only_on is None else frozenset(str(item) for item in depends_only_on)
    payload = _contract_payload(
        verb_id,
        normalized_params,
        return_type,
        normalized_pre,
        normalized_post,
        normalized_changes,
        never_fails,
        normalized_effects,
        normalized_dependencies,
    )
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return SealedContract(
        verb_id=verb_id,
        contract_sha256=digest,
        params=normalized_params,
        return_type=return_type,
        pre_texts=normalized_pre,
        post_texts=normalized_post,
        changes_only=normalized_changes,
        never_fails=bool(never_fails),
        allowed_effects=normalized_effects,
        depends_only_on=normalized_dependencies,
    )


def _contract_is_intact(contract: SealedContract) -> bool:
    if not isinstance(contract, SealedContract):
        return False
    payload = _contract_payload(
        contract.verb_id,
        contract.params,
        contract.return_type,
        contract.pre_texts,
        contract.post_texts,
        contract.changes_only,
        contract.never_fails,
        contract.allowed_effects,
        contract.depends_only_on,
    )
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    return digest == contract.contract_sha256


def _verified_for_contract(slot: VerbSlot, implementation: VerifiedImpl) -> bool:
    if not isinstance(implementation, VerifiedImpl):
        return False
    if implementation.verb_id != slot.verb_id or implementation.contract_sha256 != slot.sealed_contract.contract_sha256:
        return False
    if implementation.backend != "prover" or not isinstance(implementation.compiled_body, (list, tuple)):
        return False
    summary = implementation.proof_summary
    if not isinstance(summary, dict) or summary.get("status") != "holds" or summary.get("backend") != "prover":
        return False
    obligations = summary.get("obligations")
    if not isinstance(obligations, (list, tuple)) or not obligations:
        return False
    if any(not isinstance(item, dict) or item.get("status") != "holds" for item in obligations):
        return False
    return implementation.candidate_sha256 == _sha256_text(textwrap.dedent(implementation.source).strip())


def _precondition_upper_bounds(contract: SealedContract) -> dict[str, int]:
    bounds = {}
    param_names = {pname.strip().lower() for _, pname, _ in contract.params}
    for text in contract.pre_texts:
        cleaned = _clean_clause(text, ("this verb works only when ", "this value works only when "))
        for part in re.split(r"\band\b|,", cleaned, flags=re.I):
            for match in _PRE_UPPER_RE.finditer(part.strip()):
                name = " ".join(match.group(1).strip().lower().split())
                if name not in param_names:
                    continue
                op = match.group(2).lower()
                limit = int(match.group(3))
                if op == "less than":
                    limit -= 1
                if limit >= 0:
                    bounds[name] = min(bounds[name], limit) if name in bounds else limit
    return bounds


def _sentence_label(node) -> str:
    line = getattr(node, "line", None)
    text = getattr(line, "text", "").strip() if line is not None else ""
    return f'At "{text}": ' if text else ""


def _check_revision_step_allowance(contract: SealedContract, implementation: VerifiedImpl) -> tuple[bool, str | None]:
    from .prover import SCall, SConst, SIf, SIndirectCall, SLoop, SSeq, STry, SVar, SWorkout

    upper_bounds = _precondition_upper_bounds(contract)

    def expr_cost(node, visiting):
        if node is None:
            return 0, None
        total = 0
        stack = [node]
        seen = set()
        while stack:
            cur = stack.pop()
            if cur is None:
                continue
            cid = id(cur)
            if cid in seen:
                continue
            if isinstance(cur, (tuple, list, set, frozenset)):
                seen.add(cid)
                stack.extend(cur)
                continue
            if isinstance(cur, dict):
                seen.add(cid)
                stack.extend(cur.values())
                continue
            if not is_dataclass(cur):
                continue
            cls_name = type(cur).__name__
            if cls_name in ("Proc", "Workout", "Line", "Kind", "ChoiceSet", "Unit", "Param", "Refinement"):
                continue
            seen.add(cid)
            if isinstance(cur, SWorkout):
                w = cur.workout
                if w is None or getattr(w, "sym_body", None) is None:
                    return 0, f"{_sentence_label(cur)}this value call has no static step bound."
                key = f"workout:{w.name}"
                if key in visiting:
                    return 0, f'{_sentence_label(cur)}recursive calls to "{w.name}" have no static step bound.'
                sub, err = seq_cost(w.sym_body, visiting | {key})
                if err is not None:
                    return 0, err
                total += 1 + sub
                if total > _MAX_VERIFIED_STEP_FUEL:
                    return 0, f"{_sentence_label(cur)}this call exceeds the step allowance of {_MAX_VERIFIED_STEP_FUEL}."
                continue
            for item in fields(cur):
                stack.append(getattr(cur, item.name))
        return total, None

    def step_cost(node, visiting):
        if node is None:
            return 1, None
        if isinstance(node, SSeq):
            return seq_cost(node.steps, visiting)
        if isinstance(node, SIf):
            cond_total = 0
            branch_max = 0
            for b_cond, b_steps in node.branches:
                cc, err = expr_cost(b_cond, visiting)
                if err is not None:
                    return 0, err
                cond_total += cc
                bc, err = seq_cost(b_steps, visiting)
                if err is not None:
                    return 0, err
                branch_max = max(branch_max, bc)
            ec, err = seq_cost(node.else_steps, visiting)
            if err is not None:
                return 0, err
            total = 1 + cond_total + max(branch_max, ec)
            if total > _MAX_VERIFIED_STEP_FUEL:
                return 0, f"{_sentence_label(node)}this branch exceeds the step allowance of {_MAX_VERIFIED_STEP_FUEL}."
            return total, None
        if isinstance(node, SLoop):
            if node.kind != "repeat":
                return 0, f'{_sentence_label(node)}only bounded "Repeat ... times:" loops are allowed in a revision.'
            if node.invariant is None:
                return 0, f'{_sentence_label(node)}a loop in a revision needs an "Each time round" promise.'
            bound = None
            if isinstance(node.count_expr, SConst) and isinstance(node.count_expr.value, (int, Fraction)):
                val = Fraction(node.count_expr.value)
                if val.denominator == 1 and val >= 0:
                    bound = int(val)
            elif isinstance(node.count_expr, SVar):
                slot_name = str(node.count_expr.slot).strip().lower()
                if slot_name in upper_bounds:
                    bound = upper_bounds[slot_name]
            if bound is None:
                return 0, (
                    f"{_sentence_label(node)}a loop in a revision must repeat a fixed whole number of times "
                    "or a count bounded in the contract."
                )
            b_cost, err = seq_cost(node.body, visiting)
            if err is not None:
                return 0, err
            total = 1 + bound * (1 + b_cost)
            if total > _MAX_VERIFIED_STEP_FUEL:
                return 0, (
                    f"{_sentence_label(node)}this loop has no static execution bound within the deterministic "
                    f"step allowance (up to {total} steps, limit {_MAX_VERIFIED_STEP_FUEL})."
                )
            return total, None
        if isinstance(node, SCall):
            callee = node.proc
            if callee is None or getattr(callee, "sym_body", None) is None:
                return 0, f"{_sentence_label(node)}this helper verb call has no static step bound."
            key = f"proc:{callee.verb}"
            if key in visiting:
                return 0, f'{_sentence_label(node)}recursive calls to "{callee.verb}" are not allowed in a revision.'
            arg_cost = 0
            for arg in getattr(node, "args", ()):
                ac, err = expr_cost(arg, visiting)
                if err is not None:
                    return 0, err
                arg_cost += ac
            sub, err = seq_cost(callee.sym_body, visiting | {key})
            if err is not None:
                return 0, err
            total = 1 + arg_cost + sub
            if total > _MAX_VERIFIED_STEP_FUEL:
                return 0, f'{_sentence_label(node)}calling "{callee.verb}" exceeds the step allowance of {_MAX_VERIFIED_STEP_FUEL}.'
            return total, None
        if isinstance(node, SIndirectCall):
            return 0, f"{_sentence_label(node)}indirect verb calls have no static step bound."
        if isinstance(node, STry):
            if node.retry_count_sym is not None:
                return 0, f"{_sentence_label(node)}retried Try blocks have no static step bound."
            b_cost, err = seq_cost(node.body, visiting)
            if err is not None:
                return 0, err
            h_max = 0
            for handler_entry in node.handlers:
                h_steps = handler_entry[1] if isinstance(handler_entry, tuple) and len(handler_entry) >= 2 else handler_entry
                hc, err = seq_cost(h_steps if isinstance(h_steps, (tuple, list)) else (), visiting)
                if err is not None:
                    return 0, err
                h_max = max(h_max, hc)
            f_cost, err = seq_cost(node.always_steps, visiting)
            if err is not None:
                return 0, err
            total = 1 + b_cost + h_max + f_cost
            if total > _MAX_VERIFIED_STEP_FUEL:
                return 0, f"{_sentence_label(node)}this block exceeds the step allowance of {_MAX_VERIFIED_STEP_FUEL}."
            return total, None
        extra, err = expr_cost(node, visiting)
        if err is not None:
            return 0, err
        return 1 + extra, None

    def seq_cost(seq, visiting):
        total = 0
        for item in seq:
            c, err = step_cost(item, visiting)
            if err is not None:
                return 0, err
            total += c
            if total > _MAX_VERIFIED_STEP_FUEL:
                return 0, f"{_sentence_label(item)}the revision exceeds the step allowance of {_MAX_VERIFIED_STEP_FUEL}."
        return total, None

    syms = tuple(getattr(step, "sym", None) for step in implementation.compiled_body)
    _, err = seq_cost(syms, {f"proc:{contract.verb_id}"})
    return (err is None), err


def _within_revision_step_allowance(implementation: VerifiedImpl, contract: SealedContract | None = None) -> bool:
    if contract is None:
        contract = seal_contract(implementation.verb_id, (), None)
    ok, _ = _check_revision_step_allowance(contract, implementation)
    return ok


def _compile_runtime_post_checks(contract: SealedContract, type_prelude: str):
    from .compiler import _Answer, compile_source
    from .lexer import EnglishError
    from .runtime import Env, no_digit_limit, using_currencies

    checks = []
    used_preps = ("of", "with", "for", "from", "by", "on", "at", "to", "about", "over", "under", "into", "against")
    for idx, raw_post in enumerate(contract.post_texts):
        cleaned = _clean_clause(raw_post, ("by the end,", "by the end ", "on success,", "on success "))
        if not cleaned or "the old " in cleaned.lower():
            continue
        rewritten = _ANSWER_WORD_RE.sub("the checked answer", cleaned)
        param_parts = []
        param_names = []
        for pidx, (_, pname, ptype) in enumerate(contract.params):
            prep = used_preps[pidx % len(used_preps)]
            param_parts.append(_format_verb_param(prep, pname, ptype))
            param_names.append((pname, ptype))
        has_answer = contract.return_type is not None and _ANSWER_WORD_RE.search(cleaned) is not None
        if has_answer:
            prep = used_preps[len(contract.params) % len(used_preps)]
            param_parts.append(_format_verb_param(prep, "checked answer", contract.return_type))
        head = f"To work out the promise check {idx} (yes or no)"
        if param_parts:
            head += " " + " ".join(param_parts)
        lines = []
        if type_prelude.strip():
            lines.extend((type_prelude.strip(), ""))
        lines.extend((
            head + ":",
            f"  If {rewritten}:",
            "    The answer is yes.",
            "  The answer is no.",
        ))
        try:
            prog = compile_source("\n".join(lines) + "\n")
        except EnglishError:
            continue
        workout = prog.compiler.workouts.get(f"promise check {idx}")
        if workout is None or workout.body is None:
            continue
        w_body = tuple(workout.body)
        w_currencies = dict(prog.compiler.currencies)
        clause_text = f"By the end, {cleaned}."

        def make_checker(body=w_body, curr=w_currencies, pnames=tuple(n for n, _ in param_names), needs_ans=has_answer):
            def check(world, frame_vars, answer_value):
                cframe = Env(world.globals)
                for pn in pnames:
                    cframe.vars[pn] = frame_vars[pn]
                if needs_ans:
                    cframe.vars["checked answer"] = answer_value
                with no_digit_limit(), using_currencies(curr):
                    try:
                        for st in body:
                            st(cframe)
                    except _Answer as ans:
                        return bool(ans.value)
                return False

            return check

        checks.append((make_checker(), clause_text))
    return tuple(checks)


def _sanitize_rule_reason(error) -> tuple[str, str]:
    msg = getattr(error, "message", "") or str(error)
    m = re.search(r'That would break a rule:\s*"([^"]+)"', msg)
    if m:
        return f'broke the rule "{m.group(1)}"', "rule_broken"
    if getattr(error, "teach", None) == "loop_limit" or getattr(error, "key", None) == "loop_limit" or "step allowance" in msg.lower():
        return "exceeded its step allowance", "loop_limit"
    return "failed while running", "promise_broken"


def _runner_for(
    contract: SealedContract,
    implementation: VerifiedImpl,
    type_prelude: str = "",
    *,
    live_helper_ids: frozenset[str] = frozenset(),
):
    from .compiler import CALL_LIMIT, _Answer, _StopVerb, compile_source
    from .lexer import EnglishError
    from .runtime import Env, no_digit_limit, using_currencies

    is_workout = contract.verb_id.lower().startswith("workout:")
    if is_workout:
        name = contract.verb_id.split(":", 1)[1].strip()
        name = name[4:] if name.lower().startswith("the ") else name
        head = [f"To work out the {name} ({_format_type(contract.return_type or 'number')})"]
        params = [_format_verb_param(prep, pname, ptype) for prep, pname, ptype in contract.params]
        if params:
            head.append(" ".join(params))
        heading = " ".join(head) + ":"
        lookup = name.lower()
        subject = "value"
    else:
        params = [_format_verb_param(prep, pname, ptype) for prep, pname, ptype in contract.params]
        head = [f"To {contract.verb_id}"]
        if params:
            head.append(" ".join(params))
        heading = " ".join(head)
        if contract.return_type:
            heading += f", giving ({_format_type(contract.return_type)})"
        heading += ":"
        lookup = contract.verb_id.lower()
        subject = "verb"

    lines = []
    if type_prelude.strip():
        lines.extend((type_prelude.strip(), ""))
    lines.append(heading)
    for raw_pre in contract.pre_texts:
        cleaned = _clean_clause(raw_pre, ("this verb works only when ", "this value works only when "))
        if cleaned:
            lines.append(f"  This {subject} works only when {cleaned}.")
    if not is_workout:
        if not contract.changes_only:
            lines.append("  This verb changes nothing.")
        else:
            targets = ", ".join(contract.changes_only[:-1])
            if targets:
                targets += " and " + contract.changes_only[-1]
            else:
                targets = contract.changes_only[0]
            lines.append(f"  This verb changes only {targets}.")
        if not contract.allowed_effects:
            lines.append("  This verb produces no external effects.")
    lines.append(f"  This {subject} never fails.")
    for raw_post in contract.post_texts:
        cleaned = _clean_clause(raw_post, ("by the end,", "by the end ", "on success,", "on success "))
        if cleaned:
            lines.append(f"  By the end, {cleaned}.")
    lines.extend(_indent_body(implementation.source, 2))
    program = compile_source("\n".join(lines) + "\n")
    owner = program.compiler.workouts.get(lookup) if is_workout else program.compiler.procs.get(lookup)
    if not is_workout and owner is not None and len(owner.shapes) > 1:
        wanted = frozenset(prep or None for prep, _, _ in contract.params)
        owner = next((shape for shape in owner.shapes if shape.prepositions() == wanted), None)
    if owner is None or owner.body is None:
        raise ValueError("The verified revision could not be prepared for dispatch.")
    if len(owner.params) != len(contract.params):
        raise ValueError("The verified revision no longer matches its sealed input shape.")
    for param, (_, expected_name, expected_type) in zip(owner.params, contract.params):
        if param.name.lower() != expected_name.lower() or param.type != expected_type:
            raise ValueError("The verified revision no longer matches its sealed input shape.")

    for h_id in live_helper_ids:
        if h_id == lookup:
            continue
        h_proc = program.compiler.procs.get(h_id)
        if h_proc is None or h_proc.body is None:
            continue
        h_params = tuple(h_proc.params)
        h_has_return = h_proc.return_type is not None

        def make_live_helper(hid=h_id, hps=h_params, ret=h_has_return):
            def run_live(frame):
                args = {p.name: frame.vars[p.name] for p in hps}
                val = dispatch_revision(frame.world, hid, args, nested=True)
                if ret:
                    raise _Answer(val)

            return [run_live]

        h_proc.body = [step for step in h_proc.body if getattr(step, "declared_charge", False)] + make_live_helper()

    currencies = dict(program.compiler.currencies)
    frozen_body = tuple(step for step in owner.body if not getattr(step, "declared_charge", False))
    frozen_pre_fns = tuple(owner.pre_fns)
    frozen_params = tuple(owner.params)
    frozen_post_fns = _compile_runtime_post_checks(contract, type_prelude)

    def invoke(world, arguments, *, nested=False):
        if not isinstance(arguments, Mapping):
            raise ValueError("Inputs must be supplied by name in a mapping.")
        normalized = {str(key).strip().lower(): value for key, value in arguments.items()}
        wanted = {param.name.lower() for param in frozen_params}
        extras = sorted(set(normalized) - wanted)
        missing = [param.name for param in frozen_params if param.name.lower() not in normalized]
        if extras:
            raise ValueError(f"Unexpected values for: {', '.join(extras)}.")
        if missing:
            raise ValueError(f"Missing values for: {', '.join(missing)}.")
        frame = Env(world.globals)
        with no_digit_limit(), using_currencies(currencies):
            for param in frozen_params:
                frame.vars[param.name] = _coerce_runtime_value(
                    normalized[param.name.lower()], param.type, currencies, program.compiler
                )
            for pre_fn, pre_text in frozen_pre_fns:
                if not pre_fn(frame):
                    raise EnglishError(
                        f'"{contract.verb_id}" works only when {pre_text}.',
                        stage="run",
                        recoverable=True,
                        teach="promise_precondition",
                    )
            _, states = world._snapshot(world.globals)
            if not nested:
                world.depth += 1
            answered = False
            result_value = None
            try:
                if not nested and world.depth > CALL_LIMIT:
                    raise _RevisionRuntimeFailure("exceeded the nested call limit")
                for step in frozen_body:
                    world.consume_revision_step()
                    step(frame)
            except _Answer as answer:
                answered = True
                result_value = answer.value
            except _StopVerb:
                pass
            except _RevisionRuntimeFailure:
                raise
            except EnglishError as error:
                if getattr(error, "teach", None) == "loop_limit" or getattr(error, "key", None) == "loop_limit":
                    raise
                detail, teach = _sanitize_rule_reason(error)
                raise _RevisionRuntimeFailure(detail, teach=teach) from None
            finally:
                if not nested:
                    world.depth -= 1
            if contract.return_type is not None and not answered:
                raise _RevisionRuntimeFailure("finished without producing an answer")
            try:
                world._check_rules(states)
            except EnglishError as error:
                if getattr(error, "teach", None) == "loop_limit" or getattr(error, "key", None) == "loop_limit":
                    raise
                detail, teach = _sanitize_rule_reason(error)
                raise _RevisionRuntimeFailure(detail, teach=teach) from None
            for post_fn, post_text in frozen_post_fns:
                try:
                    ok = post_fn(world, frame.vars, result_value)
                except Exception:
                    ok = False
                if not ok:
                    raise _RevisionRuntimeFailure(f'broke the promise "{post_text}"')
            return result_value

    return invoke


def _valid_implementation(slot: VerbSlot, implementation: VerifiedImpl) -> bool:
    return (
        _contract_is_intact(slot.sealed_contract)
        and _verified_for_contract(slot, implementation)
        and _within_revision_step_allowance(implementation, slot.sealed_contract)
    )


def _proof_fingerprint(implementation: VerifiedImpl) -> str | None:
    try:
        return json.dumps(implementation.proof_summary, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return None


def _verify_revision_candidate(slot: VerbSlot, source: str, *, type_prelude: str = ""):
    implementation, error = verify_candidate_rewrite(slot, source, type_prelude=type_prelude)
    if implementation is None:
        return None, error
    step_ok, step_error = _check_revision_step_allowance(slot.sealed_contract, implementation)
    if not step_ok:
        return None, step_error or "The candidate has no static execution bound within the deterministic step allowance."
    admission = {
        "contract_sha256": implementation.contract_sha256,
        "candidate_sha256": implementation.candidate_sha256,
        "type_prelude_sha256": _sha256_text(type_prelude),
    }
    implementation.proof_summary["admission_sha256"] = hashlib.sha256(
        json.dumps(admission, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return implementation, error


def _proof_matches_admission(slot: VerbSlot, implementation: VerifiedImpl, type_prelude: str) -> bool:
    checked, error = _verify_revision_candidate(
        slot,
        implementation.source,
        type_prelude=type_prelude,
    )
    return (
        error is None
        and checked is not None
        and checked.backend == implementation.backend
        and checked.contract_sha256 == implementation.contract_sha256
        and checked.candidate_sha256 == implementation.candidate_sha256
        and _within_revision_step_allowance(checked, slot.sealed_contract)
        and _proof_fingerprint(checked) == _proof_fingerprint(implementation)
    )


def _active_bodies_for_world(world, overrides: dict[str, str] | None = None) -> dict[str, str]:
    bodies = {}
    for sid, slot in world.revisions.items():
        rev = world.pending_swaps.get(sid, slot.active_rev)
        rec = slot.revisions.get(rev)
        if isinstance(rec, dict) and isinstance(rec.get("implementation"), VerifiedImpl):
            bodies[sid] = rec["implementation"].source
    if overrides:
        bodies.update(overrides)
    return bodies


def _compute_helper_deps(
    world,
    implementation: VerifiedImpl,
    *,
    overrides: dict[str, tuple[int, str]] | None = None,
) -> tuple[tuple[str, int, str], ...]:
    called = implementation.proof_summary.get("called_helpers", ()) if isinstance(implementation.proof_summary, dict) else ()
    deps = []
    for h_id in sorted(set(called)):
        if overrides and h_id in overrides:
            h_rev, h_sha = overrides[h_id]
            deps.append((h_id, h_rev, h_sha))
            continue
        h_slot = world.revisions.get(h_id) if world is not None else None
        if h_slot is None:
            continue
        h_rev = world.pending_swaps.get(h_id, h_slot.active_rev)
        h_rec = h_slot.revisions.get(h_rev)
        if isinstance(h_rec, dict) and isinstance(h_rec.get("implementation"), VerifiedImpl):
            deps.append((h_id, h_rev, h_rec["implementation"].candidate_sha256))
    return tuple(deps)


def _prelude_for_world_slot(world, slot_id: str, candidate_source: str, fallback_prelude: str = "", *, body_overrides=None) -> str:
    compiler = world.revision_compiler
    if compiler is not None:
        proc = compiler.procs.get(slot_id)
        if proc is not None:
            shapes = getattr(proc, "shapes", ()) or (proc,)
            if len(shapes) == 1:
                active_bodies = _active_bodies_for_world(world, overrides=body_overrides)
                prelude, _, _ = helper_prelude_for(
                    compiler, shapes[0], candidate_source, active_bodies=active_bodies
                )
                return prelude
    if not fallback_prelude:
        slot = world.revisions.get(slot_id)
        if slot is not None:
            rec = slot.revisions.get(slot.active_rev) or slot.revisions.get(1)
            if isinstance(rec, dict) and rec.get("type_prelude"):
                return rec["type_prelude"]
    return fallback_prelude


def register_verified_revision(
    slot: VerbSlot,
    revision_id: int,
    implementation: VerifiedImpl,
    invoke,
    *,
    type_prelude: str = "",
    helper_deps: tuple[tuple[str, int, str], ...] = (),
) -> bool:
    if isinstance(revision_id, bool) or not isinstance(revision_id, int) or revision_id < 1:
        return False
    if (
        not callable(invoke)
        or not _valid_implementation(slot, implementation)
        or not _proof_matches_admission(slot, implementation, type_prelude)
    ):
        return False
    record = slot.revisions.get(revision_id)
    if not isinstance(record, dict) or record.get("implementation") is not implementation or record.get("invoke") is not invoke:
        return False
    if set(record) != {"implementation", "invoke", "type_prelude"} or record.get("type_prelude") != type_prelude:
        return False
    fingerprint = _proof_fingerprint(implementation)
    if fingerprint is None:
        return False
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot:
        registry = (slot, slot.sealed_contract, {}, None)
        _REVISION_CERTIFICATES[id(slot)] = registry
    if registry[1] is not slot.sealed_contract:
        return False
    registry[2][revision_id] = (
        record,
        implementation,
        invoke,
        implementation.source,
        implementation.candidate_sha256,
        implementation.contract_sha256,
        fingerprint,
        type_prelude,
        tuple(helper_deps),
    )
    return True


def bind_revision_slot(world, slot: VerbSlot) -> bool:
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot or registry[1] is not slot.sealed_contract:
        return False
    if world.revisions.get(slot.verb_id) is not slot:
        return False
    if any(not revision_record_is_intact(slot, revision_id) for revision_id in slot.revisions):
        return False
    _REVISION_CERTIFICATES[id(slot)] = (slot, slot.sealed_contract, registry[2], world)
    return True


def _helper_deps_for(slot: VerbSlot, revision_id: int) -> tuple[tuple[str, int, str], ...]:
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot:
        return ()
    cert = registry[2].get(revision_id)
    if cert is None or len(cert) < 9:
        return ()
    return cert[8]


def _helper_deps_hold(world, deps: tuple[tuple[str, int, str], ...], *, strand=None, pending_ok: bool = False) -> tuple[bool, str | None]:
    for h_id, expected_rev, expected_sha in deps:
        h_slot = world.revisions.get(h_id)
        if h_slot is None:
            return False, f'Helper verb "{h_id}" is no longer available; the old proof cannot stand.'
        if strand is not None and h_id in strand.revision_pins:
            actual_rev = strand.revision_pins[h_id]
        elif pending_ok and h_id in world.pending_swaps:
            actual_rev = world.pending_swaps[h_id]
        else:
            actual_rev = h_slot.active_rev
        h_rec = h_slot.revisions.get(actual_rev)
        if (
            actual_rev != expected_rev
            or not isinstance(h_rec, dict)
            or not isinstance(h_rec.get("implementation"), VerifiedImpl)
            or h_rec["implementation"].candidate_sha256 != expected_sha
        ):
            return False, f'Helper verb "{h_id}" changed after this revision was proved; the old proof cannot stand.'
    return True, None


def revision_record_is_intact(slot: VerbSlot, revision_id: int, record=None) -> bool:
    if not isinstance(slot, VerbSlot) or isinstance(revision_id, bool) or not isinstance(revision_id, int):
        return False
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot or registry[1] is not slot.sealed_contract:
        return False
    certificate = registry[2].get(revision_id)
    actual = slot.revisions.get(revision_id)
    if certificate is None or not _contract_is_intact(slot.sealed_contract):
        return False
    certified_record, implementation, invoke, source, candidate_hash, contract_hash, proof_fingerprint, type_prelude = certificate[:8]
    if actual is not certified_record or (record is not None and record is not certified_record):
        return False
    if not isinstance(actual, dict) or set(actual) != {"implementation", "invoke", "type_prelude"}:
        return False
    if actual.get("implementation") is not implementation or actual.get("invoke") is not invoke or actual.get("type_prelude") != type_prelude:
        return False
    if not callable(invoke) or implementation.source != source or implementation.candidate_sha256 != candidate_hash:
        return False
    if implementation.contract_sha256 != contract_hash or contract_hash != slot.sealed_contract.contract_sha256:
        return False
    if _proof_fingerprint(implementation) != proof_fingerprint:
        return False
    return _valid_implementation(slot, implementation)


def revision_slots_are_intact(world) -> bool:
    for slot_id, slot in world.revisions.items():
        registry = _REVISION_CERTIFICATES.get(id(slot)) if isinstance(slot, VerbSlot) else None
        if not isinstance(slot, VerbSlot) or slot.verb_id != slot_id or not _contract_is_intact(slot.sealed_contract):
            return False
        if registry is None or registry[0] is not slot or registry[3] is not world:
            return False
        if not slot.revisions or slot.active_rev not in slot.revisions:
            return False
        for revision_id, record in slot.revisions.items():
            if not revision_record_is_intact(slot, revision_id, record):
                return False
        pending = world.pending_swaps.get(slot_id)
        if pending is not None and not revision_record_is_intact(slot, pending):
            return False
        effective_rev = pending if pending is not None else slot.active_rev
        deps_ok, _ = _helper_deps_hold(world, _helper_deps_for(slot, effective_rev), pending_ok=True)
        if not deps_ok:
            return False
    return True


def _record_previous_rev(world, slot: VerbSlot, new_rev: int):
    if slot.active_rev != new_rev:
        world.revision_previous[slot.verb_id] = slot.active_rev


def _previous_rev_for(world, slot: VerbSlot) -> int | None:
    for earlier in (world.revision_previous.get(slot.verb_id), 1):
        if earlier in slot.revisions and earlier != slot.active_rev:
            return earlier
    return None


def get_last_rollback_reason(world, slot_id: str) -> str:
    return world.revision_rollback_reasons.get(slot_id, "")


def get_trial_stats(world, slot_id: str) -> tuple[int, int, int]:
    trial = world.revision_trials.get(slot_id)
    if trial is None:
        return (0, 0, 0)
    return (trial.trial_calls, trial.matches, trial.differences)


def _reverify_dependents_for_helper_change(world, changed_slot_id: str, new_rev: int, new_impl: VerifiedImpl) -> str | None:
    overrides_body = {changed_slot_id: new_impl.source}
    overrides_dep = {changed_slot_id: (new_rev, new_impl.candidate_sha256)}
    live_ids = frozenset(world.revisions.keys())
    pending_updates = []

    for caller_id, caller_slot in world.revisions.items():
        if caller_id == changed_slot_id:
            continue
        revs_to_check = {world.pending_swaps.get(caller_id, caller_slot.active_rev)}
        trial = world.revision_trials.get(caller_id)
        if trial is not None:
            revs_to_check.add(trial.trial_rev)
        for rev_id in sorted(revs_to_check):
            deps = _helper_deps_for(caller_slot, rev_id)
            if not any(h_id == changed_slot_id for h_id, _, _ in deps):
                continue
            current_rec = caller_slot.revisions.get(rev_id)
            if not isinstance(current_rec, dict) or not isinstance(current_rec.get("implementation"), VerifiedImpl):
                return f'Dependent verb "{caller_id}" is not intact.'
            caller_source = current_rec["implementation"].source
            new_prelude = _prelude_for_world_slot(
                world,
                caller_id,
                caller_source,
                current_rec["type_prelude"],
                body_overrides=overrides_body,
            )
            checked, err = _verify_revision_candidate(caller_slot, caller_source, type_prelude=new_prelude)
            if err is not None or checked is None or not _valid_implementation(caller_slot, checked):
                reason = err or "proof no longer holds"
                return (
                    f'Cannot replace helper "{changed_slot_id}" because "{caller_id}" '
                    f'no longer proves against it: {reason}'
                )
            try:
                new_invoke = _runner_for(
                    caller_slot.sealed_contract,
                    checked,
                    new_prelude,
                    live_helper_ids=live_ids - {caller_id},
                )
            except Exception as error:
                return f'Cannot replace helper "{changed_slot_id}": dependent "{caller_id}" could not be prepared ({error}).'
            new_deps = _compute_helper_deps(world, checked, overrides=overrides_dep)
            pending_updates.append((caller_slot, rev_id, checked, new_invoke, new_prelude, new_deps))

    for caller_slot, rev_id, checked, new_invoke, new_prelude, new_deps in pending_updates:
        caller_slot.revisions[rev_id] = {
            "implementation": checked,
            "invoke": new_invoke,
            "type_prelude": new_prelude,
        }
        if not register_verified_revision(
            caller_slot,
            rev_id,
            checked,
            new_invoke,
            type_prelude=new_prelude,
            helper_deps=new_deps,
        ):
            return f'Could not re-certify dependent verb "{caller_slot.verb_id}".'
    return None


def validate_compiled_program(compiler) -> None:
    from .lexer import EnglishError
    from . import _live_upgrades

    rewritable_shapes = []
    seen = set()
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if id(shape) in seen or not getattr(shape, "may_be_rewritten", False):
                continue
            seen.add(id(shape))
            rewritable_shapes.append(shape)

    for shape in rewritable_shapes:
        try:
            shape.revision_contract = _contract_for_proc(shape)
        except Exception as error:
            raise EnglishError(
                str(error) or "The rewritable verb could not be verified.",
                getattr(shape, "rewritable_line", None) or getattr(shape, "line", None),
                stage="compile",
                recoverable=False,
                teach="promise_broken",
            ) from None

    for shape in rewritable_shapes:
        try:
            contract = shape.revision_contract
            shape.revision_prelude = prelude_for(compiler, shape)
            slot = VerbSlot(contract.verb_id, contract, {}, 1)
            implementation, error = _verify_revision_candidate(
                slot, shape.revision_source, type_prelude=shape.revision_prelude
            )
            if error is not None or implementation is None or not _valid_implementation(slot, implementation):
                raise ValueError(error or "The original verb could not be proved.")
            shape.initial_revision = implementation
        except Exception as error:
            raise EnglishError(
                str(error) or "The rewritable verb could not be verified.",
                getattr(shape, "rewritable_line", None) or getattr(shape, "line", None),
                stage="compile",
                recoverable=False,
                teach="promise_broken",
            ) from None

    _live_upgrades.validate_compiled_program(compiler)


def initialize_revisions(world, contract: SealedContract, initial: VerifiedImpl, *, type_prelude: str = "") -> tuple[VerbSlot | None, str | None]:
    if not _contract_is_intact(contract):
        return None, "The sealed contract is damaged."
    slot = VerbSlot(contract.verb_id, contract, {}, 1)
    if not isinstance(initial, VerifiedImpl):
        return None, "The initial revision does not match the sealed contract or has no complete proof."
    checked, proof_error = _verify_revision_candidate(slot, initial.source, type_prelude=type_prelude)
    if proof_error is not None or checked is None or not _valid_implementation(slot, checked):
        return None, proof_error or "The initial revision does not match the sealed contract or has no complete proof."
    live_ids = frozenset(world.revisions.keys())
    try:
        invoke = _runner_for(contract, checked, type_prelude, live_helper_ids=live_ids)
    except Exception as error:
        return None, str(error) or "The initial revision could not be prepared for dispatch."
    helper_deps = _compute_helper_deps(world, checked)
    slot.revisions[1] = {"implementation": checked, "invoke": invoke, "type_prelude": type_prelude}
    if not register_verified_revision(slot, 1, checked, invoke, type_prelude=type_prelude, helper_deps=helper_deps):
        return None, "The initial revision could not be certified for dispatch."
    if contract.verb_id in world.revisions:
        return None, f'A revision slot for "{contract.verb_id}" already exists.'
    world.revisions[contract.verb_id] = slot
    if not bind_revision_slot(world, slot):
        del world.revisions[contract.verb_id]
        return None, "The initial revision could not be bound to its world."
    return slot, None


def _certify_candidate_for_world(world, slot_id: str, candidate_source: str, type_prelude: str = "", *, reuse_active: bool = False) -> tuple[int | None, VerifiedImpl | None, str | None]:
    slot = world.revisions.get(slot_id)
    if slot is None:
        return None, None, f'No revision slot is registered for "{slot_id}".'
    if not _contract_is_intact(slot.sealed_contract) or not revision_slots_are_intact(world):
        return None, None, "The sealed contract is damaged."
    effective_prelude = _prelude_for_world_slot(world, slot_id, candidate_source, type_prelude)
    implementation, error = _verify_revision_candidate(slot, candidate_source, type_prelude=effective_prelude)
    if error is not None:
        return None, None, error
    if implementation is None or not _valid_implementation(slot, implementation):
        return None, None, "The candidate did not pass every required proof."
    cleaned_source = textwrap.dedent(candidate_source).strip()
    for rev_id, rec in sorted(slot.revisions.items()):
        if rev_id == slot.active_rev and not reuse_active:
            continue
        existing = rec.get("implementation") if isinstance(rec, dict) else None
        if (
            existing is not None
            and textwrap.dedent(existing.source).strip() == cleaned_source
            and rec.get("type_prelude") == effective_prelude
            and revision_record_is_intact(slot, rev_id, rec)
        ):
            deps_ok, _ = _helper_deps_hold(world, _helper_deps_for(slot, rev_id), pending_ok=True)
            if deps_ok:
                return rev_id, existing, None
    live_ids = frozenset(world.revisions.keys()) - {slot_id}
    try:
        invoke = _runner_for(slot.sealed_contract, implementation, effective_prelude, live_helper_ids=live_ids)
    except Exception as error:
        return None, None, str(error) or "The candidate could not be prepared for dispatch."
    helper_deps = _compute_helper_deps(world, implementation)
    next_revision = max(slot.revisions, default=0) + 1
    slot.revisions[next_revision] = {
        "implementation": implementation,
        "invoke": invoke,
        "type_prelude": effective_prelude,
    }
    if not register_verified_revision(
        slot,
        next_revision,
        implementation,
        invoke,
        type_prelude=effective_prelude,
        helper_deps=helper_deps,
    ):
        del slot.revisions[next_revision]
        return None, None, "The candidate could not be certified for dispatch."
    return next_revision, implementation, None


def offer_revision(world, slot_id: str, candidate_source: str, *, type_prelude: str = "") -> RevisionResult:
    if getattr(world, "reacting", 0):
        return RevisionResult(None, "A revision cannot be installed while a reaction is running.")
    if slot_id in world.pending_swaps:
        return RevisionResult(None, f'A revision for "{slot_id}" is already waiting for the end of this turn.')
    slot = world.revisions.get(slot_id)
    if slot is None:
        return RevisionResult(None, f'No revision slot is registered for "{slot_id}".')
    next_revision, implementation, error = _certify_candidate_for_world(world, slot_id, candidate_source, type_prelude)
    if error is not None or next_revision is None or implementation is None:
        return RevisionResult(None, error or "The candidate did not pass every required proof.")
    dep_error = _reverify_dependents_for_helper_change(world, slot_id, next_revision, implementation)
    if dep_error is not None:
        return RevisionResult(None, dep_error)
    world.revision_trials.pop(slot_id, None)
    _record_previous_rev(world, slot, next_revision)
    world.pending_swaps[slot_id] = next_revision
    from .native.jit import _attach_inproc_jit_to_revision
    _attach_inproc_jit_to_revision(
        world, slot_id, next_revision, type_prelude=type_prelude,
        warn_on_fallback=False, only_if_profitable=True,
    )
    return RevisionResult(next_revision, None)


def start_trial_rollout(
    world,
    slot_id: str,
    candidate_source: str,
    share_percent: int,
    *,
    seed: int = 0,
    type_prelude: str = "",
) -> RevisionResult:
    if getattr(world, "reacting", 0):
        return RevisionResult(None, "A trial revision cannot be started while a reaction is running.")
    if isinstance(share_percent, bool) or not isinstance(share_percent, int) or not 1 <= share_percent <= 99:
        return RevisionResult(None, "A trial share must be a whole percentage from 1% to 99%.")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        return RevisionResult(None, "A trial seed must be a non-negative whole number.")
    trial_rev, _, error = _certify_candidate_for_world(world, slot_id, candidate_source, type_prelude, reuse_active=True)
    if error is not None or trial_rev is None:
        return RevisionResult(None, error or "The trial revision did not pass every required proof.")
    world.revision_trials[slot_id] = _TrialState(trial_rev=trial_rev, share_percent=share_percent, seed=seed)
    from .native.jit import _attach_inproc_jit_to_revision
    _attach_inproc_jit_to_revision(
        world, slot_id, trial_rev, type_prelude=type_prelude,
        warn_on_fallback=False, only_if_profitable=True,
    )
    return RevisionResult(trial_rev, None)


def restore_revision(world, slot_id: str, revision: int, *, _internal_rollback: bool = False) -> str | None:
    if not _internal_rollback and getattr(world, "reacting", 0):
        return "A revision cannot be restored while a reaction is running."
    if slot_id in world.pending_swaps:
        return f'A revision for "{slot_id}" is already waiting for the end of this turn.'
    slot = world.revisions.get(slot_id)
    if slot is None:
        return f'No revision slot is registered for "{slot_id}".'
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot or registry[3] is not world:
        return f'No certified revision slot is registered for "{slot_id}".'
    if isinstance(revision, bool) or not isinstance(revision, int) or revision not in slot.revisions:
        return f'Revision {revision} does not exist for "{slot_id}".'
    if not revision_record_is_intact(slot, revision):
        return f'Revision {revision} is not certified for "{slot_id}".'
    target_impl = slot.revisions[revision]["implementation"]
    deps_ok, deps_err = _helper_deps_hold(world, _helper_deps_for(slot, revision), pending_ok=True)
    if not deps_ok:
        rec = slot.revisions[revision]
        new_prelude = _prelude_for_world_slot(world, slot_id, target_impl.source, rec["type_prelude"])
        checked, err = _verify_revision_candidate(slot, target_impl.source, type_prelude=new_prelude)
        if err is not None or checked is None or not _valid_implementation(slot, checked):
            return err or deps_err or f'Revision {revision} of "{slot_id}" no longer proves against current helpers.'
        live_ids = frozenset(world.revisions.keys()) - {slot_id}
        invoke = _runner_for(slot.sealed_contract, checked, new_prelude, live_helper_ids=live_ids)
        slot.revisions[revision] = {"implementation": checked, "invoke": invoke, "type_prelude": new_prelude}
        if not register_verified_revision(
            slot, revision, checked, invoke, type_prelude=new_prelude, helper_deps=_compute_helper_deps(world, checked)
        ):
            return f'Revision {revision} could not be re-certified for "{slot_id}".'
        target_impl = checked
    dep_error = _reverify_dependents_for_helper_change(world, slot_id, revision, target_impl)
    if dep_error is not None:
        return dep_error
    world.revision_trials.pop(slot_id, None)
    _record_previous_rev(world, slot, revision)
    world.pending_swaps[slot_id] = revision
    from .native.jit import _attach_inproc_jit_to_revision
    _attach_inproc_jit_to_revision(
        world, slot_id, revision, warn_on_fallback=False, only_if_profitable=True,
    )
    return None


def _state_signature(world) -> tuple:
    seen = set()
    rows = []
    for items in world.things.values():
        for thing in items:
            if id(thing) in seen:
                continue
            seen.add(id(thing))
            rows.append((thing.serial, tuple(sorted(thing.fields.items())), tuple(sorted(thing.marks)), thing.removed))
    rows.sort(key=lambda row: row[0])
    return tuple(rows)


def _select_trial_bucket(slot_id: str, trial: _TrialState, call_index: int) -> int:
    digest = hashlib.sha256(f"{slot_id}:{trial.trial_rev}:{trial.seed}:{call_index}".encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % 100


def _roll_back(world, slot, revision: int) -> bool:
    """Go back to the revision before this one, if the verbs that use it still prove against it."""
    earlier = _previous_rev_for(world, slot)
    if earlier is None or slot.active_rev != revision:
        return False
    waiting, world.pending_swaps = world.pending_swaps, {}
    try:
        if restore_revision(world, slot.verb_id, earlier, _internal_rollback=True) is not None:
            return False
        world._commit_pending_swaps()
    finally:
        world.pending_swaps = waiting
    return True


def _run_guarded_revision(world, slot, slot_id: str, revision: int, arguments, *, nested: bool, strand, is_trial: bool):
    from .lexer import EnglishError

    record = slot.revisions.get(revision)
    if not revision_record_is_intact(slot, revision, record):
        raise ValueError(f'Revision {revision} is not executable.')
    deps = _helper_deps_for(slot, revision)
    deps_ok, deps_err = _helper_deps_hold(world, deps, strand=strand)
    if not deps_ok:
        raise EnglishError(deps_err or f'A helper for "{slot_id}" changed after proof.', stage="run", recoverable=True, teach="promise_broken")
    if strand is not None:
        for h_id, expected_rev, _ in deps:
            strand.revision_pins.setdefault(h_id, expected_rev)

    restore, _ = world._snapshot(world.globals)
    try:
        def fallback(inputs):
            return record["invoke"](world, inputs, nested=nested)

        if not is_trial and not world.replaying and getattr(world, "_checked_rules_evidence", None):
            from ._checked_rules import apply
            return apply(world, slot_id, arguments, fallback)
        return fallback(arguments)
    except EnglishError:
        restore()
        raise
    except _RevisionRuntimeFailure as failure:
        restore()
        if world.replaying:
            raise _RevisionRuntimeFailure(f'used "{slot_id}", which {failure.detail}', teach=failure.teach) from None
        if is_trial:
            world.revision_trials.pop(slot_id, None)
            reason = (
                f'Trial revision {revision} of "{slot_id}" {failure.detail} '
                f'and was cancelled; revision {slot.active_rev} remains active.'
            )
            world.revision_rollback_reasons[slot_id] = reason
            raise EnglishError(reason, stage="run", recoverable=True, teach=failure.teach) from None
        if _roll_back(world, slot, revision):
            reason = (
                f'Revision {revision} of "{slot_id}" {failure.detail} '
                f'and was rolled back to revision {slot.active_rev}.'
            )
            world.revision_rollback_reasons[slot_id] = reason
            raise EnglishError(reason, stage="run", recoverable=True, teach=failure.teach) from None
        reason = f'Revision {revision} of "{slot_id}" {failure.detail}.'
        world.revision_rollback_reasons[slot_id] = reason
        raise EnglishError(reason, stage="run", recoverable=True, teach=failure.teach) from None


def dispatch_revision(world, slot_id: str, arguments: Mapping[str, object], *, nested: bool = False):
    slot = world.revisions.get(slot_id)
    if slot is None:
        raise ValueError(f'No revision slot is registered for "{slot_id}".')
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot or registry[3] is not world or slot.verb_id != slot_id:
        raise ValueError(f'Revision slot "{slot_id}" is not certified.')
    strand = world.strands.current if world.strands is not None else None
    target = strand if strand is not None else world
    owns_fuel = target.revision_fuel is None
    if owns_fuel:
        target.revision_fuel = REVISION_STEP_FUEL
    try:
        if world.replay_log is None:
            return _dispatch_slot(world, slot, slot_id, arguments, nested=nested, strand=strand)
        return world.replay_log.record(
            world, slot_id, arguments,
            lambda: _dispatch_slot(world, slot, slot_id, arguments, nested=nested, strand=strand),
        )
    finally:
        if owns_fuel:
            target.revision_fuel = None


def _dispatch_slot(world, slot, slot_id: str, arguments, *, nested: bool, strand):
    trial = None if world.replaying else world.revision_trials.get(slot_id)
    if trial is not None and (strand is None or slot_id not in strand.revision_pins):
        trial.total_calls += 1
        use_trial = _select_trial_bucket(slot_id, trial, trial.total_calls) < trial.share_percent
        if use_trial:
            if strand is not None:
                strand.revision_pins[slot_id] = trial.trial_rev
            restore_base = world.imagined(world.globals)
            base_ok = True
            base_result = None
            base_sig = None
            try:
                base_result = _run_guarded_revision(
                    world, slot, slot_id, slot.active_rev, arguments,
                    nested=nested, strand=None, is_trial=False,
                )
                base_sig = _state_signature(world)
            except Exception:
                base_ok = False
            finally:
                restore_base()
            trial_result = _run_guarded_revision(
                world, slot, slot_id, trial.trial_rev, arguments,
                nested=nested, strand=strand, is_trial=True,
            )
            trial_sig = _state_signature(world)
            trial.trial_calls += 1
            if base_ok and base_result == trial_result and base_sig == trial_sig:
                trial.matches += 1
            else:
                trial.differences += 1
            return trial_result
        if strand is not None:
            strand.revision_pins[slot_id] = slot.active_rev
        return _run_guarded_revision(
            world, slot, slot_id, slot.active_rev, arguments,
            nested=nested, strand=strand, is_trial=False,
        )

    if strand is None:
        revision = slot.active_rev
    else:
        revision = strand.revision_pins.setdefault(slot_id, slot.active_rev)
    return _run_guarded_revision(
        world, slot, slot_id, revision, arguments,
        nested=nested, strand=strand, is_trial=False,
    )


def dispatch_compiled_proc(world, proc, frame):
    from .lexer import EnglishError

    if proc.verb not in world.revisions:
        raise EnglishError(
            f'"{proc.verb}" has no verified active revision.',
            getattr(proc, "rewritable_line", None) or proc.line,
            stage="run",
            recoverable=False,
            teach="promise_broken",
        )
    if proc.spends_expr is not None:
        proc.body[0](frame)
    return dispatch_revision(
        world,
        proc.verb,
        {param.name: frame.vars[param.name] for param in proc.params},
        nested=True,
    )


def _line_texts(line):
    for child in sorted(getattr(line, "children", ()) or (), key=lambda item: item.number):
        yield child
        yield from _line_texts(child)


def _contract_for_proc(proc) -> SealedContract:
    if len(getattr(proc, "shapes", ()) or ()) > 1:
        raise ValueError("A rewritable verb needs one fixed shape.")
    if proc.changes_only is None or not proc.no_external_line:
        raise ValueError('A rewritable verb must promise what it changes and that it produces no external effects.')
    if proc.return_type is None and not proc.changes_only:
        raise ValueError("A rewritable verb must give a value back or change a stored value.")
    if proc.never_fails_line is None:
        raise ValueError('A rewritable verb must promise that it never fails.')
    if not proc.post_clauses:
        raise ValueError("A rewritable verb must state at least one result promise.")
    contract_lines = {
        id(line)
        for _, line in (*getattr(proc, "pre_clauses", ()), *getattr(proc, "post_clauses", ()), *getattr(proc, "fail_clauses", ()))
    }
    for name in ("changes_line", "never_fails_line", "no_external_line", "rewritable_line", "pre_line", "post_line", "fail_line", "decreases_line"):
        line = getattr(proc, name, None)
        if line is not None:
            contract_lines.add(id(line))
    body_lines = [line.text for line in _line_texts(proc.line) if id(line) not in contract_lines]
    proc.revision_source = "\n".join(body_lines)
    params = tuple((param.prep or "", param.name, param.type) for param in proc.params)
    pre_texts = tuple(line.text.strip() for _, line in getattr(proc, "pre_clauses", ()))
    post_texts = tuple(line.text.strip() for _, line in getattr(proc, "post_clauses", ()))
    return seal_contract(
        proc.verb,
        params,
        proc.return_type,
        pre_texts=pre_texts,
        post_texts=post_texts,
        changes_only=(_clean_clause(proc.changes_line.text, ("this verb changes only ",)),) if proc.changes_only else (),
        never_fails=True,
        allowed_effects=frozenset(),
        depends_only_on=None,
    )


def prepare_compiled_program(world, compiler) -> None:
    from .lexer import EnglishError

    world.revision_compiler = compiler
    shapes = []
    seen = set()
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if id(shape) in seen or not getattr(shape, "may_be_rewritten", False):
                continue
            seen.add(id(shape))
            shapes.append(shape)

    all_ids = frozenset(shape.revision_contract.verb_id for shape in shapes if getattr(shape, "revision_contract", None) is not None)
    created = []
    for shape in shapes:
        try:
            contract = getattr(shape, "revision_contract", None)
            candidate = getattr(shape, "initial_revision", None)
            slot = VerbSlot(contract.verb_id, contract, {}, 1) if contract is not None else None
            if slot is None or not _valid_implementation(slot, candidate):
                raise ValueError("The rewritable verb has no complete compile-time proof.")
            if contract.verb_id in world.revisions:
                raise ValueError(f'A revision slot for "{contract.verb_id}" already exists.')
            prelude = shape.revision_prelude
            invoke = _runner_for(contract, candidate, prelude, live_helper_ids=all_ids - {contract.verb_id})
            slot.revisions[1] = {"implementation": candidate, "invoke": invoke, "type_prelude": prelude}
            world.revisions[contract.verb_id] = slot
            created.append((shape, slot, candidate, invoke, prelude))
        except Exception as error:
            raise EnglishError(
                str(error) or "The rewritable verb could not be verified.",
                getattr(shape, "line", None),
                stage="run",
                recoverable=False,
                teach="promise_broken",
            ) from None

    for shape, slot, candidate, invoke, prelude in created:
        try:
            helper_deps = _compute_helper_deps(world, candidate)
            if not register_verified_revision(slot, 1, candidate, invoke, type_prelude=prelude, helper_deps=helper_deps):
                raise ValueError("The original revision could not be certified for dispatch.")
            if not bind_revision_slot(world, slot):
                del world.revisions[slot.verb_id]
                raise ValueError("The original revision could not be bound to its world.")
        except Exception as error:
            raise EnglishError(
                str(error) or "The rewritable verb could not be verified.",
                getattr(shape, "line", None),
                stage="run",
                recoverable=False,
                teach="promise_broken",
            ) from None

    if shapes:
        from .native.jit import enable_world_jit
        enable_world_jit(world, only_if_profitable=True)
    from ._replay import prepare
    prepare(world, compiler)
    from . import _live_upgrades
    _live_upgrades.prepare_compiled_program(world, compiler)
