from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import math

from .lexer import EnglishError
from . import _snapshots


MAX_REALITIES = 16
MAX_ACTIONS = 32
MAX_REQUIREMENTS = 64
MAX_EVIDENCE_DECISIONS = 16384


@dataclass(frozen=True)
class FieldIs:
    serial: int
    name: str
    value: object


@dataclass(frozen=True, eq=False)
class Reality:
    label: str
    snapshot: _snapshots.WorldSnapshot

    def __eq__(self, other):
        return type(other) is Reality and self.label == other.label

    def __hash__(self):
        return hash((Reality, self.label))

    def __repr__(self):
        return f"Reality({self.label!r})"


@dataclass(frozen=True)
class EvidenceDecision:
    source: str
    reality: str
    retained: bool


@dataclass(frozen=True, eq=False)
class RealitySet:
    realities: tuple[Reality, ...]
    provenance: tuple[EvidenceDecision, ...] = ()

    @property
    def labels(self):
        return tuple(reality.label for reality in self.realities)

    def __repr__(self):
        return "RealitySet(" + ", ".join(repr(label) for label in self.labels) + ")"

    def __str__(self):
        return "Remaining realities: " + ", ".join(self.labels)

    def __eq__(self, other):
        return type(other) is RealitySet and self.labels == other.labels

    def __hash__(self):
        return hash((RealitySet, self.labels))


@dataclass(frozen=True)
class Evidence:
    source: str
    predicate: object


@dataclass(frozen=True)
class CandidateAction:
    label: str
    requirements: tuple[object, ...]


@dataclass(frozen=True)
class ExecutableAction:
    label: str
    run_fn: object
    safe_checks: tuple[object, ...] = ()


class NoSurvivingReality(EnglishError):
    def __init__(self, source, decisions):
        super().__init__(f'No surviving reality after evidence from "{source}".', stage="run", recoverable=True)
        self.source = source
        self.decisions = tuple(decisions)


def _fail(message):
    raise EnglishError(message, stage="run", recoverable=True)


def _text(value, name):
    if type(value) is not str or not value.strip():
        _fail(f"A reality {name} must be nonempty text.")
    return value


def _sequence(value, limit, label):
    if type(value) not in (tuple, list):
        _fail(f"{label} must be a finite tuple or list.")
    if len(value) > limit:
        _fail(f"{label} exceeds its limit of {limit}.")
    return tuple(value)


def _safe_value(value, depth=0):
    if depth > 8:
        _fail("A reality condition value is nested too deeply.")
    if type(value) is Decimal:
        if not value.is_finite():
            _fail("A reality condition cannot contain an infinite or undefined number.")
        return
    if value is None or type(value) in (bool, int, str, bytes, Fraction, date, datetime, timedelta):
        return
    if type(value) is float:
        if not math.isfinite(value):
            _fail("A reality condition cannot contain an infinite or undefined number.")
        return
    if type(value) is tuple and len(value) <= 256:
        for item in value:
            _safe_value(item, depth + 1)
        return
    _fail("A reality condition value must be an immutable scalar or tuple of scalars.")


def _validate_snapshot(snapshot):
    if type(snapshot) is not _snapshots.WorldSnapshot:
        _fail("A bounded reality needs a trusted immutable world snapshot.")
    _snapshots._ensure_trusted(snapshot)
    if snapshot.has_callbacks:
        _fail("A bounded reality cannot use a snapshot with reactive callbacks.")
    world = snapshot._owner_ref()
    from ._retention import validate_restore
    validate_restore(world, snapshot.retention_guard)
    if getattr(world, "_snapshot_public_fields", None) is None:
        _fail("The compiler has not registered public snapshot fields for this world.")
    return snapshot


def create(entries):
    entries = _sequence(entries, MAX_REALITIES, "A reality set")
    realities = []
    for entry in entries:
        if type(entry) not in (tuple, list) or len(entry) != 2:
            _fail("Each reality needs exactly a label and a world snapshot.")
        label, snapshot = entry
        realities.append(Reality(_text(label, "label"), _validate_snapshot(snapshot)))
    realities = tuple(realities)
    if not realities:
        _fail("A reality set needs at least one candidate world.")
    if len(realities) > MAX_REALITIES:
        _fail(f"A reality set is limited to {MAX_REALITIES} candidate worlds.")
    if len({reality.label for reality in realities}) != len(realities):
        _fail("Reality labels must be unique.")
    first = realities[0].snapshot
    if any(item.snapshot.world_id != first.world_id or item.snapshot._token is not first._token for item in realities):
        _fail("Every reality must belong to the same source world.")
    return RealitySet(realities)


def _same_value(left, right):
    if type(left) is not type(right):
        numeric = (int, Fraction, Decimal)
        if type(left) in numeric and type(right) in numeric:
            return Fraction(left) == Fraction(right)
        return False
    if type(left) is tuple:
        return len(left) == len(right) and all(_same_value(a, b) for a, b in zip(left, right))
    return left == right


def _validate_predicate(predicate):
    if type(predicate) is FieldIs:
        if type(predicate.serial) is not int:
            _fail("A field condition needs an integer entity identity.")
        _text(predicate.name, "field name")
        _safe_value(predicate.value)
        return
    _fail("A reality condition must be a supported immutable typed predicate.")


def _matches(snapshot, predicate):
    _validate_predicate(predicate)
    record = next((item for item in snapshot.things if item.serial == predicate.serial and not item.removed), None)
    if record is None:
        return False
    world = snapshot._owner_ref()
    public_fields = world._snapshot_public_fields
    if (record.kind, predicate.name) not in public_fields:
        _fail(f'Snapshots cannot test private or undeclared field "{predicate.name}".')
    from ._retention import validate_snapshot_read
    validate_snapshot_read(world, snapshot.retention_guard, record.serial, record.kind, predicate.name)
    for name, value in record.fields:
        if name == predicate.name:
            _safe_value(value)
            return _same_value(value, predicate.value)
    return False


def prune(reality_set, evidence):
    _validate_set(reality_set)
    if type(evidence) is not Evidence:
        _fail("Pruning needs typed evidence with a source.")
    source = _text(evidence.source, "evidence source")
    _validate_predicate(evidence.predicate)
    if len(reality_set.provenance) + len(reality_set.realities) > MAX_EVIDENCE_DECISIONS:
        _fail(f"Reality evidence history is limited to {MAX_EVIDENCE_DECISIONS} decisions.")
    decisions = tuple(EvidenceDecision(source, reality.label, _matches(reality.snapshot, evidence.predicate))
                      for reality in reality_set.realities)
    survivors = tuple(reality for reality, decision in zip(reality_set.realities, decisions) if decision.retained)
    provenance = reality_set.provenance + decisions
    if not survivors:
        raise NoSurvivingReality(source, provenance)
    return RealitySet(survivors, provenance)


def _validate_set(reality_set):
    if (type(reality_set) is not RealitySet or type(reality_set.realities) is not tuple
            or not reality_set.realities or len(reality_set.realities) > MAX_REALITIES
            or type(reality_set.provenance) is not tuple
            or len(reality_set.provenance) > MAX_EVIDENCE_DECISIONS):
        _fail("A bounded reality set must contain between 1 and 16 candidate worlds.")
    if any(type(reality) is not Reality for reality in reality_set.realities):
        _fail("A reality set contains an unsupported candidate.")
    first = _validate_snapshot(reality_set.realities[0].snapshot)
    for decision in reality_set.provenance:
        if type(decision) is not EvidenceDecision or type(decision.retained) is not bool:
            _fail("Reality provenance contains an unsupported entry.")
        _text(decision.source, "evidence source")
        _text(decision.reality, "label")
    labels = set()
    for reality in reality_set.realities:
        _text(reality.label, "label")
        if reality.label in labels:
            _fail("Reality labels must be unique.")
        labels.add(reality.label)
        snapshot = _validate_snapshot(reality.snapshot)
        if snapshot.world_id != first.world_id or snapshot._token is not first._token:
            _fail("Every reality must belong to the same source world.")


def appropriate_in_all(reality_set, actions):
    _validate_set(reality_set)
    candidates = _sequence(actions, MAX_ACTIONS, "An action catalog")
    labels = set()
    accepted = []
    for action in candidates:
        if type(action) is not CandidateAction:
            _fail("An action candidate needs a label and typed requirements.")
        label = _text(action.label, "action label")
        if label in labels:
            _fail("Action labels must be unique.")
        labels.add(label)
        requirements = _sequence(action.requirements, MAX_REQUIREMENTS, "An action's requirements")
        for requirement in requirements:
            _validate_predicate(requirement)
        if all(all(_matches(reality.snapshot, requirement) for requirement in requirements)
               for reality in reality_set.realities):
            accepted.append(action)
    return tuple(accepted)


def evaluate_executable_actions(world, env, reality_set, actions):
    """Simulate each executable action in every surviving reality without mutating the real world."""
    _validate_set(reality_set)
    candidates = _sequence(actions, MAX_ACTIONS, "An action catalog")
    labels = set()
    for action in candidates:
        if type(action) is not ExecutableAction or not callable(action.run_fn):
            _fail("Each executable candidate action needs a label and steps.")
        label = _text(action.label, "action label")
        if label in labels:
            _fail("Action labels must be unique.")
        labels.add(label)

    return tuple(action for action in candidates
                 if all(_fits(world, env, reality.snapshot, action) for reality in reality_set.realities))


def _fits(world, env, snapshot, action):
    """Whether the action works in one reality; the real world is left alone."""
    from ._counterfactual_syntax import dry_run
    from .runtime import Env

    named, provenance = dict(world.globals.vars), dict(world.globals.provenance)
    with dry_run(world, env, tuple(thing for _, thing in snapshot._entity_refs)):
        _snapshots.restore(world, snapshot)
        for slot in named.keys() - world.globals.vars.keys():
            world.globals.vars[slot] = named[slot]
            if slot in provenance:
                world.globals.provenance[slot] = provenance[slot]
        imagined = Env(env)
        try:
            action.run_fn(imagined)
            return all(bool(check(imagined)) for check in action.safe_checks)
        except EnglishError as error:
            if not error.recoverable or error.key == "no_model":
                raise
            return False
