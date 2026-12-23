from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import hmac
import math
from fractions import Fraction
from time import perf_counter_ns
from typing import Callable, Mapping
from decimal import Decimal
import threading
import weakref

from .pgre import SealedContract, VerbSlot, VerifiedImpl, verify_candidate_rewrite
from .lexer import EnglishError
from ._revision import _contract_is_intact, _verified_for_contract


_FALLBACK_EFFECTS = frozenset({"model", "judge"})


@dataclass(frozen=True)
class ConfirmedExample:
    example_id: str
    inputs: Mapping[str, object]
    expected: object
    receipt: str


@dataclass(frozen=True)
class ConfirmedDataset:
    verb_id: str
    contract_sha256: str
    purpose: str
    rows: tuple[ConfirmedExample, ...]
    authority_id: str
    signature: str
    proposal_sha256: str | None = None


class ConfirmationAuthority:
    def __init__(self, authority_id: str, key: bytes):
        if (type(authority_id) is not str or not authority_id.strip() or ":" in authority_id
                or type(key) is not bytes or len(key) < 32):
            raise ValueError("A confirmation authority needs a name and a 32-byte key.")
        self.authority_id = authority_id
        self._key = key

    def confirm(self, example_id: str, inputs: Mapping[str, object], expected: object) -> ConfirmedExample:
        unsigned = ConfirmedExample(example_id, inputs, expected, "")
        signature = hmac.new(self._key, _confirmation_payload(self.authority_id, unsigned), hashlib.sha256).hexdigest()
        return ConfirmedExample(example_id, inputs, expected, f"{self.authority_id}:{signature}")

    def seal_dataset(self, slot: VerbSlot, purpose: str, rows, *, proposal: RuleProposal | None = None) -> ConfirmedDataset:
        if (type(slot) is not VerbSlot or type(slot.sealed_contract) is not SealedContract
                or not _contract_is_intact(slot.sealed_contract) or slot.verb_id != slot.sealed_contract.verb_id):
            raise ValueError("A dataset needs an intact sealed verb contract.")
        if type(purpose) is not str or purpose not in ("training", "holdout"):
            raise ValueError("A dataset purpose must be training or holdout.")
        if purpose == "training":
            if proposal is not None:
                raise ValueError("Training datasets cannot be bound to a holdout proposal.")
            proposal_sha256 = None
        else:
            if (type(proposal) is not RuleProposal or type(proposal.source) is not str
                    or not proposal.source.strip() or not _valid_guard(proposal.guard)):
                raise ValueError("A holdout dataset must be sealed for one valid, non-empty rule proposal.")
            proposal_sha256 = _proposal_fingerprint(proposal)
        if type(rows) not in (tuple, list) or not 1 <= len(rows) <= 2048:
            raise ValueError("A dataset needs a finite non-empty set of confirmed examples.")
        trusted = {self.authority_id: self._key}
        frozen_rows = tuple(rows)
        if any(not _valid_confirmation(row, trusted) for row in frozen_rows):
            raise ValueError("Every dataset row needs this authority's valid confirmation.")
        if len({row.example_id for row in frozen_rows}) != len(frozen_rows):
            raise ValueError("Dataset example identities must be unique.")
        seen = {}
        for row in frozen_rows:
            fingerprint = _input_fingerprint(row.inputs)
            if fingerprint in seen:
                if not _typed_equal(seen[fingerprint], row.expected):
                    raise ValueError("Conflicting confirmed outputs share the same input.")
                raise ValueError("A dataset must use distinct inputs.")
            seen[fingerprint] = row.expected
        unsigned = ConfirmedDataset(slot.verb_id, slot.sealed_contract.contract_sha256, purpose,
                                    frozen_rows, self.authority_id, "", proposal_sha256)
        signature = hmac.new(self._key, _dataset_payload(unsigned), hashlib.sha256).hexdigest()
        return ConfirmedDataset(unsigned.verb_id, unsigned.contract_sha256, purpose,
                                frozen_rows, self.authority_id, signature, proposal_sha256)


@dataclass(frozen=True)
class FieldCondition:
    field: str
    operator: str
    value: object


@dataclass(frozen=True)
class AllConditions:
    conditions: tuple[FieldCondition | AllConditions | AnyConditions, ...]


@dataclass(frozen=True)
class AnyConditions:
    conditions: tuple[FieldCondition | AllConditions | AnyConditions, ...]


@dataclass(frozen=True)
class RuleProposal:
    source: str
    guard: FieldCondition | AllConditions | AnyConditions


@dataclass(frozen=True)
class DistillationPolicy:
    minimum_support: int = 100
    minimum_held_out_matches: int = 1
    minimum_precision: float = 0.99
    maximum_latency_ms: float = 1.0


@dataclass(frozen=True)
class DistillationDriftPolicy:
    sample_every: int = 32
    maximum_samples: int = 1024
    maximum_disagreements: int = 0
    maximum_failures: int = 0


@dataclass(frozen=True)
class DistillationAudit:
    provenance: str
    decision: str
    reason: str
    sample: int
    revision: int | None
    input_sha256: str
    candidate_sha256: str | None
    teacher_sha256: str | None


@dataclass(frozen=True)
class DistillationDecision:
    admitted: bool
    reason: str
    implementation: VerifiedImpl | None = None
    precision: float | None = None
    held_out_matches: int = 0
    max_latency_ms: float | None = None


@dataclass(frozen=True)
class DistilledRule:
    implementation: VerifiedImpl
    guard: FieldCondition | AllConditions | AnyConditions
    evaluate: Callable[[Mapping[str, object]], object]
    provenance: str
    precision: float
    max_latency_ms: float
    drift_policy: DistillationDriftPolicy

    def run(self, inputs: Mapping[str, object], fallback: Callable[[Mapping[str, object]], object], *, world=None):
        admitted = _admission_for(self)
        if not callable(fallback):
            raise TypeError("A fallback callable is required.")
        if admitted is None or not admitted.active:
            return fallback(inputs)
        canonical = _canonical_inputs(inputs)
        if canonical is None:
            return fallback(inputs)
        if not _contract_is_intact(admitted.slot.sealed_contract) or not _verified_for_contract(
            admitted.slot, admitted.implementation
        ) or not _rule_fields_intact(self, admitted):
            _deactivate(admitted, world, "admitted rule or sealed contract changed", 0, canonical)
            return fallback(canonical)
        if not _guard_matches(admitted.guard, canonical):
            return fallback(canonical)
        if admitted.revision is not None:
            if world is None:
                return fallback(canonical)
            if not _runtime_route_matches(admitted, world):
                _deactivate(admitted, world, "active revision is unavailable or changed", 0, canonical)
                return fallback(canonical)
            invoke_candidate = admitted.candidate_invoke
            invoke_teacher = admitted.teacher_invoke
            runtime_world = world
            state = _monitor_state(world, admitted)
            if state["samples"] >= admitted.drift_policy.maximum_samples:
                _deactivate(admitted, world, "bounded drift-sampling budget was exhausted", state["samples"], canonical)
                return fallback(canonical)
        elif admitted.fallback_mode and world is not None:
            return _answer_now(_fallback_steps(admitted, canonical, world), fallback)
        else:
            if world is not None:
                _deactivate(admitted, world, "no admitted active revision is available for drift checks", 0, canonical)
                return fallback(canonical)
            invoke_candidate = None
            invoke_teacher = None
            runtime_world = None
        try:
            answer = invoke_candidate(runtime_world, canonical, nested=False) if invoke_candidate else self.evaluate(canonical)
        except EnglishError as error:
            if error.key == "promise_precondition":
                return fallback(canonical)
            if invoke_teacher is None:
                raise
            return _failed_candidate(admitted, world, canonical, fallback, error)
        except Exception as error:
            if invoke_teacher is None:
                raise
            return _failed_candidate(admitted, world, canonical, fallback, error)
        if invoke_teacher is None:
            return answer
        state["eligible"] += 1
        if state["eligible"] % admitted.drift_policy.sample_every:
            return answer
        state["samples"] += 1
        try:
            teacher_answer = invoke_teacher(world, canonical, nested=False)
        except Exception as error:
            state["failures"] += 1
            _audit(world, admitted, "teacher_failure", type(error).__name__, state["samples"], canonical, answer, None)
            if state["failures"] > admitted.drift_policy.maximum_failures:
                _deactivate(admitted, world, "the admitted route failed during a drift sample", state["samples"], inputs)
            elif state["samples"] >= admitted.drift_policy.maximum_samples:
                _deactivate(admitted, world, "bounded drift-sampling budget was exhausted", state["samples"], inputs)
            return fallback(canonical)
        if not _typed_equal(answer, teacher_answer):
            state["disagreements"] += 1
            _audit(world, admitted, "disagreement", "the fast path disagreed with the admitted route",
                   state["samples"], canonical, answer, teacher_answer)
            if state["disagreements"] > admitted.drift_policy.maximum_disagreements:
                _deactivate(admitted, world, "the fast path disagreed with the admitted route",
                            state["samples"], inputs)
            elif state["samples"] >= admitted.drift_policy.maximum_samples:
                _deactivate(admitted, world, "bounded drift-sampling budget was exhausted", state["samples"], inputs)
            return teacher_answer
        _audit(world, admitted, "sample_matched", "the fast path matched the admitted route",
               state["samples"], canonical, answer, teacher_answer)
        if state["samples"] >= admitted.drift_policy.maximum_samples:
            _deactivate(admitted, world, "bounded drift-sampling budget was exhausted", state["samples"], inputs)
        return answer

    async def run_async(self, inputs: Mapping[str, object], fallback: Callable[[Mapping[str, object]], object], *, world):
        """Run a rule in front of a fallback that may wait for a judge or a model."""
        admitted = _admission_for(self)
        canonical = _canonical_inputs(inputs)
        if (admitted is None or not admitted.active or canonical is None
                or not _guard_matches(admitted.guard, canonical)):
            return await fallback(inputs)
        if not (_contract_is_intact(admitted.slot.sealed_contract)
                and _verified_for_contract(admitted.slot, admitted.implementation)
                and _rule_fields_intact(self, admitted)):
            _deactivate(admitted, world, "admitted rule or sealed contract changed", 0, canonical)
            return await fallback(canonical)
        steps = _fallback_steps(admitted, canonical, world)
        try:
            asked = next(steps)
            while True:
                try:
                    answer = await fallback(asked)
                except Exception as error:
                    asked = steps.throw(error)
                else:
                    asked = steps.send(answer)
        except StopIteration as done:
            return done.value


def _answer_now(steps, fallback):
    try:
        asked = next(steps)
        while True:
            try:
                answer = fallback(asked)
            except Exception as error:
                asked = steps.throw(error)
            else:
                asked = steps.send(answer)
    except StopIteration as done:
        return done.value


def _fallback_steps(admitted, inputs, world):
    """The answer of a rule in front of a judge or model, yielding the inputs whenever the fallback is asked."""
    if not _fallback_route_matches(admitted, world):
        _deactivate(admitted, world, "fallback verb contract is unavailable or changed", 0, inputs)
        return (yield inputs)
    policy, state = admitted.drift_policy, _monitor_state(world, admitted)
    if state["samples"] >= policy.maximum_samples:
        _deactivate(admitted, world, "bounded drift-sampling budget was exhausted", state["samples"], inputs)
        return (yield inputs)
    state["eligible"] += 1
    try:
        answer = admitted.candidate_invoke(world, inputs, nested=False)
    except Exception as error:
        if getattr(error, "key", None) != "promise_precondition":
            state["failures"] += 1
            _audit(world, admitted, "candidate_failure", type(error).__name__, state["samples"], inputs, None, None)
            if state["failures"] > policy.maximum_failures:
                _deactivate(admitted, world, "the distilled fast path failed", state["samples"], inputs)
        return (yield inputs)
    if state["eligible"] % policy.sample_every:
        return answer
    state["samples"] += 1
    expected, fault = None, None
    try:
        expected = yield inputs
    except Exception as error:
        state["failures"] += 1
        decision, reason = "teacher_failure", type(error).__name__
        if state["failures"] > policy.maximum_failures:
            fault = "the fallback failed during a drift sample"
    else:
        if _typed_equal(answer, expected):
            decision, reason = "sample_matched", "the fast path matched the fallback"
        else:
            state["disagreements"] += 1
            decision, reason = "disagreement", "the fast path disagreed with the fallback"
            if state["disagreements"] > policy.maximum_disagreements:
                fault = reason
    _audit(world, admitted, decision, reason, state["samples"], inputs, answer, expected)
    if fault is None and state["samples"] >= policy.maximum_samples:
        fault = "bounded drift-sampling budget was exhausted"
    if fault is not None:
        _deactivate(admitted, world, fault, state["samples"], inputs)
    return expected if decision == "disagreement" else answer


@dataclass
class _Admission:
    rule_ref: object
    slot: VerbSlot
    implementation: VerifiedImpl
    guard: object
    guard_fingerprint: object
    provenance: str
    evaluate: Callable
    candidate_invoke: Callable
    drift_policy: DistillationDriftPolicy
    revision: int | None
    revision_record: object
    teacher_implementation: VerifiedImpl | None
    teacher_invoke: Callable | None
    fallback_mode: bool = False
    active: bool = True
    monitor_key: object = field(default_factory=object)


_ADMISSIONS = {}
_ADMISSIONS_LOCK = threading.RLock()


def _forget_admission(identity, reference):
    with _ADMISSIONS_LOCK:
        current = _ADMISSIONS.get(identity)
        if current is not None and current.rule_ref is reference:
            _ADMISSIONS.pop(identity, None)


def _register_admission(rule, slot, implementation, guard, provenance, evaluate, candidate_invoke, drift_policy):
    revision = slot.active_rev
    record = slot.revisions.get(revision) if type(revision) is int else None
    teacher_implementation = record.get("implementation") if type(record) is dict else None
    teacher_invoke = record.get("invoke") if type(record) is dict else None
    if (type(record) is not dict or type(teacher_implementation) is not VerifiedImpl
            or not callable(teacher_invoke) or not _verified_for_contract(slot, teacher_implementation)):
        revision = None
        record = None
        teacher_implementation = None
        teacher_invoke = None
    fallback_mode = (revision is None and bool(slot.sealed_contract.allowed_effects & _FALLBACK_EFFECTS))
    identity = id(rule)
    reference = weakref.ref(rule, lambda ref: _forget_admission(identity, ref))
    admitted = _Admission(
        reference, slot, implementation, guard, _guard_fingerprint(guard), provenance, evaluate,
        candidate_invoke, drift_policy, revision, record, teacher_implementation, teacher_invoke,
        fallback_mode=fallback_mode,
    )
    with _ADMISSIONS_LOCK:
        _ADMISSIONS[identity] = admitted
    return admitted


def _admission_for(rule):
    with _ADMISSIONS_LOCK:
        admitted = _ADMISSIONS.get(id(rule))
        if admitted is None or admitted.rule_ref() is not rule:
            return None
        return admitted


def _rule_fields_intact(rule, admitted):
    try:
        return (
            rule.implementation is admitted.implementation
            and rule.guard is admitted.guard
            and rule.evaluate is admitted.evaluate
            and rule.provenance == admitted.provenance
            and rule.drift_policy is admitted.drift_policy
            and _guard_fingerprint(rule.guard) == admitted.guard_fingerprint
        )
    except (AttributeError, TypeError, ValueError):
        return False


def _runtime_route_matches(admitted, world):
    from .runtime import World
    if type(world) is not World:
        return False
    slot = admitted.slot
    if world.revisions.get(slot.verb_id) is not slot or slot.active_rev != admitted.revision:
        return False
    record = slot.revisions.get(admitted.revision)
    return (
        record is admitted.revision_record
        and type(record) is dict
        and record.get("implementation") is admitted.teacher_implementation
        and record.get("invoke") is admitted.teacher_invoke
        and _verified_for_contract(slot, admitted.teacher_implementation)
    )


def _fallback_route_matches(admitted, world):
    slots = getattr(world, "_checked_rule_fallback_slots", None)
    slot = admitted.slot
    return type(slots) is dict and slots.get(slot.verb_id) is slot and _contract_is_intact(slot.sealed_contract)


def _monitor_state(world, admitted):
    state_map = getattr(world, "_distillation_monitor", None)
    if type(state_map) is not dict:
        state_map = {}
        world._distillation_monitor = state_map
    return state_map.setdefault(admitted.monitor_key, {"eligible": 0, "samples": 0, "disagreements": 0, "failures": 0})


def _digest(value):
    try:
        return hashlib.sha256(repr(_typed_fingerprint(value)).encode("utf-8")).hexdigest()
    except (TypeError, ValueError, RecursionError):
        return None


def _audit(world, admitted, decision, reason, sample, inputs, candidate, teacher):
    if world is None:
        return
    rows = getattr(world, "distillation_audit", None)
    if type(rows) is not list:
        rows = []
        world.distillation_audit = rows
    rows.append(DistillationAudit(
        admitted.provenance, decision, reason, sample, admitted.revision,
        _digest(inputs), _digest(candidate), _digest(teacher),
    ))


def _deactivate(admitted, world, reason, sample, inputs):
    with _ADMISSIONS_LOCK:
        if not admitted.active:
            return
        admitted.active = False
    _audit(world, admitted, "deactivated", reason, sample, inputs, None, None)


def _failed_candidate(admitted, world, inputs, fallback, error):
    state = _monitor_state(world, admitted)
    state["eligible"] += 1
    state["failures"] += 1
    _audit(world, admitted, "candidate_failure", type(error).__name__, state["samples"], inputs, None, None)
    if state["failures"] > admitted.drift_policy.maximum_failures:
        _deactivate(admitted, world, "the distilled fast path failed", state["samples"], inputs)
    if admitted.teacher_invoke is not None:
        try:
            return admitted.teacher_invoke(world, inputs, nested=False)
        except Exception:
            pass
    return fallback(inputs)


_VALUE_NODE_LIMIT = 4096


def _consume_value_node(budget):
    if budget is None:
        budget = [_VALUE_NODE_LIMIT]
    budget[0] -= 1
    if budget[0] < 0:
        raise TypeError("Attested values exceed the supported size.")
    return budget


def _typed_fingerprint(value, depth=0, budget=None):
    budget = _consume_value_node(budget)
    if depth > 32:
        raise TypeError
    if type(value) is dict:
        fields = []
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError
            fields.append((key, _typed_fingerprint(item, depth + 1, budget)))
        return "dict", tuple(sorted(fields))
    if type(value) is list:
        return "list", tuple(_typed_fingerprint(item, depth + 1, budget) for item in value)
    if type(value) is tuple:
        return "tuple", tuple(_typed_fingerprint(item, depth + 1, budget) for item in value)
    if type(value) is Fraction:
        return "Fraction", value.numerator, value.denominator
    if type(value) is Decimal:
        if not value.is_finite():
            raise TypeError
        return "Decimal", str(value)
    if type(value) is float:
        if not math.isfinite(value):
            raise TypeError
        return "float", value.hex()
    if type(value) in (int, bool, str, bytes, type(None)):
        return type(value).__name__, value
    raise TypeError


def _typed_equal(left, right):
    try:
        return _typed_fingerprint(left) == _typed_fingerprint(right)
    except (TypeError, ValueError, RecursionError):
        return False


def _confirmation_payload(authority_id, row):
    value = (authority_id, row.example_id, _typed_fingerprint(row.inputs), _typed_fingerprint(row.expected))
    return repr(value).encode("utf-8")


def _dataset_payload(dataset):
    rows = tuple((row.example_id, _typed_fingerprint(row.inputs),
                  _typed_fingerprint(row.expected), row.receipt) for row in dataset.rows)
    return repr((dataset.verb_id, dataset.contract_sha256, dataset.purpose,
                 dataset.authority_id, dataset.proposal_sha256, rows)).encode("utf-8")


def _proposal_fingerprint(proposal):
    value = (proposal.source, _guard_fingerprint(proposal.guard))
    return hashlib.sha256(repr(value).encode("utf-8", errors="surrogatepass")).hexdigest()


def _snapshot_attested_value(value, depth=0, budget=None):
    budget = _consume_value_node(budget)
    if depth > 32:
        raise TypeError("Attested values exceed the supported depth.")
    if type(value) is dict:
        copied = {}
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError("Attested mapping keys must be text.")
            copied[key] = _snapshot_attested_value(item, depth + 1, budget)
        return copied
    if type(value) is list:
        return [_snapshot_attested_value(item, depth + 1, budget) for item in value]
    if type(value) is tuple:
        return tuple(_snapshot_attested_value(item, depth + 1, budget) for item in value)
    if type(value) in (int, float, Fraction, Decimal, str, bool, bytes, type(None)):
        return value
    raise TypeError("Attested values must be deterministic built-in values.")


def _snapshot_dataset(dataset):
    if (type(dataset) is not ConfirmedDataset or type(dataset.rows) is not tuple
            or not 1 <= len(dataset.rows) <= 2048
            or any(type(value) is not str for value in (dataset.verb_id, dataset.contract_sha256,
                                                         dataset.purpose, dataset.authority_id,
                                                         dataset.signature))
            or (dataset.proposal_sha256 is not None and type(dataset.proposal_sha256) is not str)):
        return None
    try:
        rows = []
        for row in dataset.rows:
            if (type(row) is not ConfirmedExample or type(row.example_id) is not str
                    or type(row.inputs) is not dict or type(row.receipt) is not str):
                return None
            rows.append(ConfirmedExample(row.example_id, _snapshot_attested_value(row.inputs),
                                         _snapshot_attested_value(row.expected), row.receipt))
        rows = tuple(rows)
        return ConfirmedDataset(dataset.verb_id, dataset.contract_sha256, dataset.purpose,
                                rows, dataset.authority_id, dataset.signature, dataset.proposal_sha256)
    except (AttributeError, RuntimeError, TypeError, ValueError, RecursionError):
        return None


def _valid_dataset(slot, dataset, purpose, authorities, *, proposal_sha256=None):
    if (type(slot) is not VerbSlot or type(slot.sealed_contract) is not SealedContract
            or not _contract_is_intact(slot.sealed_contract) or type(dataset) is not ConfirmedDataset
            or dataset.verb_id != slot.sealed_contract.verb_id
            or dataset.verb_id != slot.verb_id
            or dataset.contract_sha256 != slot.sealed_contract.contract_sha256
            or dataset.purpose != purpose or type(dataset.rows) is not tuple
            or not 1 <= len(dataset.rows) <= 2048 or type(dataset.authority_id) is not str
            or type(dataset.signature) is not str
            or (dataset.proposal_sha256 is not None and
                (type(dataset.proposal_sha256) is not str or len(dataset.proposal_sha256) != 64
                 or any(character not in "0123456789abcdef" for character in dataset.proposal_sha256)))
            or dataset.proposal_sha256 != proposal_sha256):
        return False
    key = authorities.get(dataset.authority_id) if type(authorities) is dict else None
    if type(key) is not bytes or len(key) < 32:
        return False
    try:
        if any(not _valid_confirmation(row, authorities) for row in dataset.rows):
            return False
        if len({row.example_id for row in dataset.rows}) != len(dataset.rows):
            return False
        if len({_input_fingerprint(row.inputs) for row in dataset.rows}) != len(dataset.rows):
            return False
        expected = hmac.new(key, _dataset_payload(dataset), hashlib.sha256).hexdigest()
        return hmac.compare_digest(dataset.signature, expected)
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return False


def _valid_confirmation(row, authorities):
    if (type(row) is not ConfirmedExample or type(row.example_id) is not str
            or not row.example_id.strip() or type(row.receipt) is not str or ":" not in row.receipt):
        return False
    authority_id, signature = row.receipt.split(":", 1)
    key = authorities.get(authority_id)
    if not isinstance(key, bytes) or len(key) < 32:
        return False
    try:
        expected = hmac.new(key, _confirmation_payload(authority_id, row), hashlib.sha256).hexdigest()
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return False
    try:
        return hmac.compare_digest(signature, expected)
    except (TypeError, ValueError, UnicodeError):
        return False


def _valid_guard(guard, depth=0):
    if depth > 8:
        return False
    if type(guard) is FieldCondition:
        if (type(guard.field) is not str or not guard.field.strip() or type(guard.operator) is not str
                or guard.operator not in ("equals", "greater_than", "at_least", "contains")):
            return False
        if guard.operator == "contains":
            return type(guard.value) is str
        if guard.operator == "equals" and type(guard.value) is bool:
            return True
        if type(guard.value) is Decimal:
            return guard.value.is_finite()
        return type(guard.value) in (int, str, Fraction) or (
            type(guard.value) is float and math.isfinite(guard.value)
        )
    if type(guard) in (AllConditions, AnyConditions):
        return (type(guard.conditions) is tuple and 0 < len(guard.conditions) <= 32
                and all(_valid_guard(item, depth + 1) for item in guard.conditions))
    return False


def _canonical_inputs(inputs):
    if not isinstance(inputs, Mapping):
        return None
    normalized = {}
    try:
        for key, value in inputs.items():
            if type(key) is not str:
                return None
            name = key.strip().lower()
            if not name or name in normalized:
                return None
            normalized[name] = value
    except (AttributeError, RuntimeError, TypeError, ValueError):
        return None
    return normalized


def _guard_fields(guard):
    if type(guard) is FieldCondition:
        return (guard,)
    return tuple(condition for item in guard.conditions for condition in _guard_fields(item))


def _guard_fits_contract(guard, contract):
    params = {name.strip().lower(): type_name.casefold() for _, name, type_name in contract.params}
    numeric_types = {"number", "money", "percent", "integer", "whole number", "count"}
    for condition in _guard_fields(guard):
        param_type = params.get(condition.field.strip().lower())
        if param_type is None:
            return False
        if condition.operator == "contains" and param_type not in {"text", "string"}:
            return False
        if condition.operator in ("greater_than", "at_least") and param_type not in numeric_types:
            return False
        if condition.operator == "equals":
            if param_type == "yes or no":
                if type(condition.value) is not bool:
                    return False
            elif param_type in numeric_types:
                if type(condition.value) not in (int, float, Fraction, Decimal):
                    return False
            elif type(condition.value) is not str:
                return False
    return True


def _guard_fingerprint(guard):
    if type(guard) is FieldCondition:
        return "field", guard.field.strip().lower(), guard.operator, _freeze(guard.value)
    return ("all" if type(guard) is AllConditions else "any",
            tuple(_guard_fingerprint(item) for item in guard.conditions))


def _guard_matches(guard, inputs):
    normalized = _canonical_inputs(inputs)
    if normalized is None:
        return False
    return _matches_normalized(guard, normalized)


def _matches_normalized(guard, inputs):
    if type(guard) is AllConditions:
        return all(_matches_normalized(item, inputs) for item in guard.conditions)
    if type(guard) is AnyConditions:
        return any(_matches_normalized(item, inputs) for item in guard.conditions)
    actual = inputs.get(guard.field.strip().lower())
    try:
        _freeze(actual)
    except TypeError:
        return False
    if guard.operator == "contains":
        return type(actual) is str and guard.value.casefold() in actual.casefold()
    numeric = (int, float, Fraction, Decimal)
    if type(actual) not in (str, int, float, Fraction, Decimal, bool):
        return False
    if type(actual) is not type(guard.value) and not (
        type(actual) in numeric and type(guard.value) in numeric
    ):
        return False
    if type(actual) in numeric and type(guard.value) in numeric:
        actual = Fraction(str(actual)) if type(actual) is float else Fraction(actual)
        expected = Fraction(str(guard.value)) if type(guard.value) is float else Fraction(guard.value)
    else:
        expected = guard.value
    if guard.operator == "equals":
        return actual == expected
    if guard.operator == "greater_than":
        return actual > expected
    return actual >= expected


def _input_fingerprint(inputs: Mapping[str, object]) -> tuple:
    if type(inputs) is not dict:
        raise TypeError("Example inputs must be a mapping.")
    try:
        normalized_inputs = _canonical_inputs(inputs)
        if normalized_inputs is None:
            raise TypeError
        normalized = [(key, _freeze(value)) for key, value in normalized_inputs.items()]
        return "mapping", tuple(sorted(normalized))
    except TypeError as error:
        raise TypeError("Example inputs must contain deterministic values.") from error


def _freeze(value, depth=0, budget=None):
    budget = _consume_value_node(budget)
    if depth > 32:
        raise TypeError
    if type(value) is dict:
        normalized = []
        for key, item in value.items():
            if type(key) is not str:
                raise TypeError
            normalized.append((key.strip().lower(), _freeze(item, depth + 1, budget)))
        if len({key for key, _ in normalized}) != len(normalized):
            raise TypeError
        return "dict", tuple(sorted(normalized))
    if type(value) is tuple:
        return "tuple", tuple(_freeze(item, depth + 1, budget) for item in value)
    if type(value) is list:
        return "list", tuple(_freeze(item, depth + 1, budget) for item in value)
    if type(value) in (int, float, Fraction, Decimal):
        if type(value) is float and not math.isfinite(value):
            raise TypeError
        if type(value) is Decimal and not value.is_finite():
            raise TypeError
        number = Fraction(str(value)) if type(value) is float else Fraction(value)
        return "number", number.numerator, number.denominator
    if type(value) in (str, bool, bytes, type(None)):
        return (type(value).__name__, value)
    raise TypeError


def _reject(reason: str) -> DistillationDecision:
    return DistillationDecision(False, reason)


def _valid_drift_policy(policy):
    return (
        type(policy) is DistillationDriftPolicy
        and type(policy.sample_every) is int
        and type(policy.maximum_samples) is int
        and type(policy.maximum_disagreements) is int
        and type(policy.maximum_failures) is int
        and 1 <= policy.sample_every <= 10_000
        and 1 <= policy.maximum_samples <= 100_000
        and 0 <= policy.maximum_disagreements < policy.maximum_samples
        and 0 <= policy.maximum_failures < policy.maximum_samples
    )


def distill_rule(
    slot: VerbSlot,
    confirmed: ConfirmedDataset,
    held_out: ConfirmedDataset,
    proposal: RuleProposal,
    *,
    policy: DistillationPolicy = DistillationPolicy(),
    drift_policy: DistillationDriftPolicy = DistillationDriftPolicy(),
    trusted_confirmers: Mapping[str, bytes],
    type_prelude: str = "",
) -> tuple[DistilledRule | None, DistillationDecision]:
    """Admit a pure fast path only after sealed-contract and disjoint parity gates."""
    if type(slot) is not VerbSlot or type(slot.sealed_contract) is not SealedContract:
        return None, _reject("A real sealed verb contract is required.")
    from ._revision import _contract_is_intact, seal_contract
    if not _contract_is_intact(slot.sealed_contract):
        return None, _reject("The sealed verb contract is not intact.")
    if type(type_prelude) is not str:
        return None, _reject("Type declarations must be text.")
    if type(proposal) is not RuleProposal or not isinstance(proposal.source, str) or not proposal.source.strip():
        return None, _reject("A non-empty rule proposal is required.")
    if not _valid_guard(proposal.guard):
        return None, _reject("The proposal guard must use supported immutable field conditions.")
    if not _guard_fits_contract(proposal.guard, slot.sealed_contract):
        return None, _reject("The proposal guard refers to a field or value type outside the sealed inputs.")
    if slot.sealed_contract.changes_only or not (slot.sealed_contract.allowed_effects <= _FALLBACK_EFFECTS):
        return None, _reject("Distilled rules require a no-mutation contract with at most model or judge fallback effects.")
    if type(policy) is not DistillationPolicy:
        return None, _reject("A valid distillation policy is required.")
    if (type(policy.minimum_support) is not int or type(policy.minimum_held_out_matches) is not int
            or policy.minimum_support < 1 or policy.minimum_held_out_matches < 1):
        return None, _reject("Support thresholds must be positive.")
    if (type(policy.minimum_precision) not in (int, float) or type(policy.maximum_latency_ms) not in (int, float)
            or not math.isfinite(policy.minimum_precision) or not math.isfinite(policy.maximum_latency_ms)
            or not 0 < policy.minimum_precision <= 1 or policy.maximum_latency_ms <= 0):
        return None, _reject("The admission thresholds are invalid.")
    if not _valid_drift_policy(drift_policy):
        return None, _reject("The drift-sampling policy must have bounded positive limits.")
    if type(trusted_confirmers) is not dict or any(
        type(name) is not str or not name.strip() or type(key) is not bytes or len(key) < 32
        for name, key in trusted_confirmers.items()
    ):
        return None, _reject("Trusted confirmation keys must be supplied as a plain mapping.")

    proposal_sha256 = _proposal_fingerprint(proposal)
    confirmed_snapshot = _snapshot_dataset(confirmed)
    held_out_snapshot = _snapshot_dataset(held_out)
    if (confirmed_snapshot is None or held_out_snapshot is None
            or not _valid_dataset(slot, confirmed_snapshot, "training", trusted_confirmers)
            or not _valid_dataset(slot, held_out_snapshot, "holdout", trusted_confirmers,
                                  proposal_sha256=proposal_sha256)):
        return None, _reject("Training and held-out inputs must be separately sealed for this contract, purpose, and proposal.")
    confirmed = confirmed_snapshot.rows
    held_out = held_out_snapshot.rows
    train_ids = {row.example_id for row in confirmed}
    test_ids = {row.example_id for row in held_out}
    if len(train_ids) != len(confirmed) or len(test_ids) != len(held_out):
        return None, _reject("Example identities must be unique within each split.")
    if train_ids & test_ids:
        return None, _reject("Training and held-out sample identities must be unique across splits.")
    train_inputs = {_input_fingerprint(row.inputs) for row in confirmed}
    test_inputs = {_input_fingerprint(row.inputs) for row in held_out}
    if len(train_inputs) != len(confirmed) or len(test_inputs) != len(held_out):
        return None, _reject("Training and held-out examples must not repeat an input.")
    if train_inputs & test_inputs:
        return None, _reject("Training and held-out examples must be disjoint by input.")

    if slot.sealed_contract.allowed_effects:
        pure_contract = seal_contract(
            slot.sealed_contract.verb_id,
            slot.sealed_contract.params,
            slot.sealed_contract.return_type,
            pre_texts=slot.sealed_contract.pre_texts,
            post_texts=slot.sealed_contract.post_texts,
            changes_only=(),
            never_fails=slot.sealed_contract.never_fails,
            allowed_effects=frozenset(),
            depends_only_on=slot.sealed_contract.depends_only_on,
        )
        proof_slot = VerbSlot(slot.verb_id, pure_contract, {}, 1)
    else:
        pure_contract = slot.sealed_contract
        proof_slot = slot
    if type_prelude:
        implementation, proof_error = verify_candidate_rewrite(proof_slot, proposal.source, type_prelude=type_prelude)
    else:
        implementation, proof_error = verify_candidate_rewrite(proof_slot, proposal.source)
    if implementation is None:
        detail = proof_error or "the proof result was unknown"
        return None, _reject(f"The sealed-contract proof gate refused the rule: {detail}")
    if slot.sealed_contract.allowed_effects:
        implementation = VerifiedImpl(
            implementation.verb_id,
            slot.sealed_contract.contract_sha256,
            implementation.candidate_sha256,
            implementation.source,
            implementation.compiled_body,
            implementation.proof_summary,
            implementation.backend,
        )
    from ._revision import _valid_implementation
    if not _valid_implementation(slot, implementation):
        return None, _reject("The proved rule exceeds the static revision execution allowance.")

    try:
        from ._revision import _runner_for
        from .runtime import World
        invoke = _runner_for(pure_contract, implementation, type_prelude=type_prelude)
    except Exception as error:
        return None, _reject(f"The proved implementation could not be prepared: {type(error).__name__}.")

    def evaluate(inputs):
        return invoke(World(out=lambda _text: None), inputs)

    support = 0
    for row in confirmed:
        try:
            if _guard_matches(proposal.guard, row.inputs):
                support += 1
                if not _typed_equal(evaluate(row.inputs), row.expected):
                    return None, _reject("The candidate disagrees with a confirmed example.")
        except Exception as error:
            return None, _reject(f"The confirmed-example evaluator failed: {type(error).__name__}.")
    if support < policy.minimum_support:
        return None, _reject("The matching confirmed corpus does not meet minimum support.")

    matches = 0
    correct = 0
    elapsed = []
    for row in held_out:
        try:
            if not _guard_matches(proposal.guard, row.inputs):
                continue
            start = perf_counter_ns()
            answer = evaluate(row.inputs)
            duration = (perf_counter_ns() - start) / 1_000_000
        except Exception as error:
            return None, _reject(f"The held-out evaluator failed: {type(error).__name__}.")
        matches += 1
        elapsed.append(duration)
        if _typed_equal(answer, row.expected):
            correct += 1

    if matches < policy.minimum_held_out_matches:
        return None, _reject("The candidate did not cover enough held-out examples.")
    precision = correct / matches
    max_latency = max(elapsed)
    if precision < policy.minimum_precision:
        return None, _reject("Held-out precision is below the admission threshold.")
    if precision < 1.0:
        return None, _reject("A held-out regression blocks admission.")
    if max_latency >= policy.maximum_latency_ms:
        return None, _reject("Measured latency is not below the admission limit.")

    guard_hash = hashlib.sha256(repr(_guard_fingerprint(proposal.guard)).encode("utf-8")).hexdigest()
    rule = DistilledRule(
        implementation=implementation,
        guard=proposal.guard,
        evaluate=evaluate,
        provenance=f"distilled_rule({implementation.candidate_sha256}:{guard_hash})",
        precision=precision,
        max_latency_ms=max_latency,
        drift_policy=drift_policy,
    )
    candidate_invoke = invoke
    _register_admission(rule, slot, implementation, proposal.guard, rule.provenance,
                        evaluate, candidate_invoke, drift_policy)
    return rule, DistillationDecision(True, "Both sealed-contract and held-out gates hold.",
                                      implementation, precision, matches, max_latency)
