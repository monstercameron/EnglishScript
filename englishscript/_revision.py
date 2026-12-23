from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import textwrap
from dataclasses import fields, is_dataclass
from typing import Mapping

from ._revision_prelude import prelude_for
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


@dataclass(frozen=True)
class RevisionResult:
    revision: int | None
    error: str | None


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


def _runner_for(contract: SealedContract, implementation: VerifiedImpl, type_prelude: str = ""):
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
    currencies = dict(program.compiler.currencies)
    frozen_body = tuple(owner.body)
    frozen_pre_fns = tuple(owner.pre_fns)
    frozen_params = tuple(owner.params)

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
            if not nested:
                world.depth += 1
            try:
                if not nested and world.depth > CALL_LIMIT:
                    raise EnglishError("Too many nested calls.", stage="run", recoverable=False, teach="depth")
                for step in frozen_body:
                    world.consume_revision_step()
                    step(frame)
            except _Answer as answer:
                return answer.value
            except _StopVerb:
                pass
            finally:
                if not nested:
                    world.depth -= 1
        if contract.return_type is None:
            return None
        raise EnglishError(
            f'"{contract.verb_id}" finished without producing an answer.',
            stage="run",
            recoverable=False,
            teach="promise_broken",
        )

    return invoke


def _valid_implementation(slot: VerbSlot, implementation: VerifiedImpl) -> bool:
    return (
        _contract_is_intact(slot.sealed_contract)
        and _verified_for_contract(slot, implementation)
        and _within_revision_step_allowance(implementation)
    )


def _within_revision_step_allowance(implementation: VerifiedImpl) -> bool:
    from .prover import SCall, SIndirectCall, SLoop, SWorkout, STry

    pending = [getattr(step, "sym", None) for step in implementation.compiled_body]
    examined = len(implementation.compiled_body)
    seen = set()
    while pending:
        node = pending.pop()
        if node is None:
            continue
        if isinstance(node, (tuple, list, set, frozenset)):
            if id(node) in seen:
                continue
            seen.add(id(node))
            pending.extend(node)
            continue
        if isinstance(node, dict):
            if id(node) in seen:
                continue
            seen.add(id(node))
            pending.extend(node.values())
            continue
        if not is_dataclass(node) or id(node) in seen:
            continue
        seen.add(id(node))
        examined += 1
        if examined > _MAX_VERIFIED_STEP_FUEL:
            return False
        if isinstance(node, (SLoop, SCall, SIndirectCall, SWorkout)):
            return False
        if isinstance(node, STry) and node.retry_count_sym is not None:
            return False
        pending.extend(getattr(node, item.name) for item in fields(node))
    return True


def _proof_fingerprint(implementation: VerifiedImpl) -> str | None:
    try:
        return json.dumps(implementation.proof_summary, sort_keys=True, separators=(",", ":"))
    except (TypeError, ValueError):
        return None


def _verify_revision_candidate(slot: VerbSlot, source: str, *, type_prelude: str = ""):
    implementation, error = verify_candidate_rewrite(slot, source, type_prelude=type_prelude)
    if implementation is None:
        return None, error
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
        and _within_revision_step_allowance(checked)
        and _proof_fingerprint(checked) == _proof_fingerprint(implementation)
    )


def register_verified_revision(
    slot: VerbSlot,
    revision_id: int,
    implementation: VerifiedImpl,
    invoke,
    *,
    type_prelude: str = "",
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
    certified_record, implementation, invoke, source, candidate_hash, contract_hash, proof_fingerprint, type_prelude = certificate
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
    return True


def validate_compiled_program(compiler) -> None:
    from .lexer import EnglishError

    seen = set()
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if id(shape) in seen or not getattr(shape, "may_be_rewritten", False):
                continue
            seen.add(id(shape))
            try:
                contract = _contract_for_proc(shape)
                shape.revision_prelude = prelude_for(compiler, shape)
                slot = VerbSlot(contract.verb_id, contract, {}, 1)
                implementation, error = _verify_revision_candidate(
                    slot, shape.revision_source, type_prelude=shape.revision_prelude
                )
                if error is not None or implementation is None or not _valid_implementation(slot, implementation):
                    raise ValueError(error or "The original verb could not be proved.")
                shape.revision_contract = contract
                shape.initial_revision = implementation
            except Exception as error:
                raise EnglishError(
                    str(error) or "The rewritable verb could not be verified.",
                    getattr(shape, "rewritable_line", None) or getattr(shape, "line", None),
                    stage="compile",
                    recoverable=False,
                    teach="promise_broken",
                ) from None


def initialize_revisions(world, contract: SealedContract, initial: VerifiedImpl, *, type_prelude: str = "") -> tuple[VerbSlot | None, str | None]:
    if not _contract_is_intact(contract):
        return None, "The sealed contract is damaged."
    slot = VerbSlot(contract.verb_id, contract, {}, 1)
    if not isinstance(initial, VerifiedImpl):
        return None, "The initial revision does not match the sealed contract or has no complete proof."
    checked, proof_error = _verify_revision_candidate(slot, initial.source, type_prelude=type_prelude)
    if checked is not None and not _within_revision_step_allowance(checked):
        return None, "The initial revision has no static execution bound within the deterministic step allowance."
    if proof_error is not None or checked is None or not _valid_implementation(slot, checked):
        return None, proof_error or "The initial revision does not match the sealed contract or has no complete proof."
    try:
        invoke = _runner_for(contract, checked, type_prelude)
    except Exception as error:
        return None, str(error) or "The initial revision could not be prepared for dispatch."
    slot.revisions[1] = {"implementation": checked, "invoke": invoke, "type_prelude": type_prelude}
    if not register_verified_revision(slot, 1, checked, invoke, type_prelude=type_prelude):
        return None, "The initial revision could not be certified for dispatch."
    if contract.verb_id in world.revisions:
        return None, f'A revision slot for "{contract.verb_id}" already exists.'
    world.revisions[contract.verb_id] = slot
    if not bind_revision_slot(world, slot):
        del world.revisions[contract.verb_id]
        return None, "The initial revision could not be bound to its world."
    return slot, None


def offer_revision(world, slot_id: str, candidate_source: str, *, type_prelude: str = "") -> RevisionResult:
    slot = world.revisions.get(slot_id)
    if slot is None:
        return RevisionResult(None, f'No revision slot is registered for "{slot_id}".')
    if not _contract_is_intact(slot.sealed_contract) or not revision_slots_are_intact(world):
        return RevisionResult(None, "The sealed contract is damaged.")
    implementation, error = _verify_revision_candidate(slot, candidate_source, type_prelude=type_prelude)
    if error is not None:
        return RevisionResult(None, error)
    if implementation is None or not _valid_implementation(slot, implementation):
        if implementation is not None and not _within_revision_step_allowance(implementation):
            return RevisionResult(None, "The candidate has no static execution bound within the deterministic step allowance.")
        return RevisionResult(None, "The candidate did not pass every required proof.")
    try:
        invoke = _runner_for(slot.sealed_contract, implementation, type_prelude)
    except Exception as error:
        return RevisionResult(None, str(error) or "The candidate could not be prepared for dispatch.")
    next_revision = max(slot.revisions, default=0) + 1
    slot.revisions[next_revision] = {"implementation": implementation, "invoke": invoke, "type_prelude": type_prelude}
    if not register_verified_revision(slot, next_revision, implementation, invoke, type_prelude=type_prelude):
        del slot.revisions[next_revision]
        return RevisionResult(None, "The candidate could not be certified for dispatch.")
    world.pending_swaps[slot_id] = next_revision
    return RevisionResult(next_revision, None)


def restore_revision(world, slot_id: str, revision: int) -> str | None:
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
    world.pending_swaps[slot_id] = revision
    return None


def dispatch_revision(world, slot_id: str, arguments: Mapping[str, object], *, nested: bool = False):
    slot = world.revisions.get(slot_id)
    if slot is None:
        raise ValueError(f'No revision slot is registered for "{slot_id}".')
    registry = _REVISION_CERTIFICATES.get(id(slot))
    if registry is None or registry[0] is not slot or registry[3] is not world or slot.verb_id != slot_id:
        raise ValueError(f'Revision slot "{slot_id}" is not certified.')
    strand = world.strands.current if world.strands is not None else None
    if strand is None:
        revision = slot.active_rev
    else:
        revision = strand.revision_pins.setdefault(slot_id, slot.active_rev)
    record = slot.revisions.get(revision)
    if not revision_record_is_intact(slot, revision, record):
        raise ValueError(f'Revision {revision} is not executable.')
    target = strand if strand is not None else world
    owns_fuel = target.revision_fuel is None
    if owns_fuel:
        target.revision_fuel = REVISION_STEP_FUEL
    try:
        def fallback(inputs):
            return record["invoke"](world, inputs, nested=nested)

        if getattr(world, "_checked_rules_evidence", None):
            from ._checked_rules import apply
            return apply(world, slot_id, arguments, fallback)
        return fallback(arguments)
    finally:
        if owns_fuel:
            target.revision_fuel = None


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

    seen = set()
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if id(shape) in seen or not getattr(shape, "may_be_rewritten", False):
                continue
            seen.add(id(shape))
            try:
                contract = getattr(shape, "revision_contract", None)
                candidate = getattr(shape, "initial_revision", None)
                slot = VerbSlot(contract.verb_id, contract, {}, 1) if contract is not None else None
                if slot is None or not _valid_implementation(slot, candidate):
                    raise ValueError("The rewritable verb has no complete compile-time proof.")
                if contract.verb_id in world.revisions:
                    raise ValueError(f'A revision slot for "{contract.verb_id}" already exists.')
                prelude = shape.revision_prelude
                invoke = _runner_for(contract, candidate, prelude)
                slot.revisions[1] = {"implementation": candidate, "invoke": invoke, "type_prelude": prelude}
                if not register_verified_revision(slot, 1, candidate, invoke, type_prelude=prelude):
                    raise ValueError("The original revision could not be certified for dispatch.")
                world.revisions[contract.verb_id] = slot
                if not bind_revision_slot(world, slot):
                    del world.revisions[contract.verb_id]
                    raise ValueError("The original revision could not be bound to its world.")
            except Exception as error:
                raise EnglishError(
                    str(error) or "The rewritable verb could not be verified.",
                    getattr(shape, "line", None),
                    stage="run",
                    recoverable=False,
                    teach="promise_broken",
                ) from None
