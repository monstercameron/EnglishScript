from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Mapping

from ._distill import (
    ConfirmedDataset,
    DistillationDriftPolicy,
    DistillationPolicy,
    DistilledRule,
    RuleProposal,
    _guard_matches,
    _admission_for,
    _proposal_fingerprint,
    _snapshot_dataset,
    _typed_equal,
    distill_rule,
)
from ._revision import REVISION_STEP_FUEL, _valid_implementation, revision_record_is_intact
from .lexer import EnglishError
from .pgre import VerbSlot
from .runtime import World


@dataclass(frozen=True)
class CheckedRuleEvidence:
    training: ConfirmedDataset
    holdout: ConfirmedDataset
    proposal: RuleProposal
    policy: DistillationPolicy
    drift_policy: DistillationDriftPolicy
    trusted_confirmers: Mapping[str, bytes]


@dataclass(frozen=True)
class _ActiveRule:
    target: str
    slot: VerbSlot
    revision: int
    record: object
    switch_epoch: int
    proposal_sha256: str
    rule: DistilledRule


def _problem(message: str) -> EnglishError:
    return EnglishError(message, stage="run", recoverable=False, teach="promise_broken")


def _world_state(world: World):
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    evidence = getattr(world, "_checked_rules_evidence", None)
    active = getattr(world, "_checked_rules_active", None)
    if type(evidence) is not dict or type(active) is not dict:
        raise _problem("Checked rules have not been bound to this world.")
    return evidence, active


def bind(world: World, checked_rules: Mapping[str, CheckedRuleEvidence] | None) -> None:
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    if hasattr(world, "_checked_rules_evidence"):
        raise _problem("Checked rules can be bound only once to a world.")
    if checked_rules is None:
        copied = {}
    elif not isinstance(checked_rules, Mapping):
        raise _problem("Checked rules must be a mapping by name.")
    else:
        copied = {}
        for name, evidence in checked_rules.items():
            if (type(name) is not str or not name.strip() or type(evidence) is not CheckedRuleEvidence
                    or type(evidence.training) is not ConfirmedDataset
                    or type(evidence.holdout) is not ConfirmedDataset
                    or type(evidence.proposal) is not RuleProposal
                    or type(evidence.policy) is not DistillationPolicy
                    or type(evidence.drift_policy) is not DistillationDriftPolicy):
                raise _problem("Each checked rule needs a name and exact checked evidence.")
            trusted = evidence.trusted_confirmers
            if type(trusted) is not dict or any(type(key) is not str or type(value) is not bytes
                                                for key, value in trusted.items()):
                raise _problem("Trusted confirmation keys must be supplied as a plain mapping.")
            if any(type(dataset) is not ConfirmedDataset or type(dataset.rows) is not tuple
                   or not 1 <= len(dataset.rows) <= 2048 for dataset in (evidence.training, evidence.holdout)):
                raise _problem("Checked evidence datasets must contain 1 to 2,048 rows.")
            training = _snapshot_dataset(evidence.training)
            holdout = _snapshot_dataset(evidence.holdout)
            if training is None or holdout is None:
                raise _problem("Checked evidence needs exact, safely copied signed datasets.")
            copied[name] = CheckedRuleEvidence(
                training,
                holdout,
                evidence.proposal,
                evidence.policy,
                evidence.drift_policy,
                dict(trusted),
            )
    world._checked_rules_switch_epochs = {}
    revisions = {}
    for name, evidence in copied.items():
        target = evidence.training.verb_id
        slot = world.revisions.get(target)
        revision = slot.active_rev if type(slot) is VerbSlot else None
        record = slot.revisions.get(revision) if type(revision) is int else None
        revisions[name] = (target, slot, revision, record,
                           world._checked_rules_switch_epochs.get(target, 0))
    world._checked_rules_epoch = getattr(world, "_checked_rules_epoch", 0) + 1
    world._checked_rules_evidence = copied
    world._checked_rules_revision = revisions
    world._checked_rules_active = {}
    world._checked_rules_spent_proposals = set()


def has_bound_rules(world: World) -> bool:
    if type(world) is not World:
        return False
    evidence = getattr(world, "_checked_rules_evidence", None)
    return type(evidence) is dict and bool(evidence)


def install(world: World, name: str, target: str) -> DistilledRule:
    evidence_by_name, active = _world_state(world)
    if world.hold is not None:
        raise _problem("A checked rule cannot be installed inside a held transaction.")
    if type(name) is not str or not name.strip() or type(target) is not str or not target.strip():
        raise _problem("A checked rule needs a name and target verb.")
    if name not in evidence_by_name:
        raise _problem(f'No checked evidence is bound for "{name}".')
    if active:
        raise _problem("Only one checked rule may be installed in a world at a time.")
    if name in active:
        raise _problem(f'Checked rule "{name}" is already installed.')
    evidence = evidence_by_name[name]
    spent_proposals = getattr(world, "_checked_rules_spent_proposals", None)
    if type(spent_proposals) is not set:
        raise _problem("The checked-rule admission history is damaged.")
    bound_revisions = getattr(world, "_checked_rules_revision", None)
    if type(bound_revisions) is not dict:
        raise _problem("The checked-rule revision binding is damaged.")
    target_snapshot, bound_slot, bound_revision, bound_record, bound_switch_epoch = bound_revisions.get(
        name, (None, None, None, None, None)
    )
    if target_snapshot != target:
        raise _problem("The checked evidence was bound to a different target verb.")
    if evidence.training.verb_id != target:
        raise _problem("The checked evidence belongs to a different target verb.")
    slot = world.revisions.get(target)
    if type(slot) is not VerbSlot or slot.verb_id != target:
        raise _problem(f'No proved revision is available for "{target}".')
    revision = slot.active_rev
    record = slot.revisions.get(revision)
    if type(revision) is not int or not revision_record_is_intact(slot, revision, record):
        raise _problem("The target's active revision is unavailable or damaged.")
    if (bound_slot is not slot or bound_revision != revision or bound_record is not record
            or not revision_record_is_intact(slot, bound_revision, bound_record)):
        raise _problem("The target revision changed after the checked evidence was bound.")
    switch_epochs = getattr(world, "_checked_rules_switch_epochs", None)
    if type(switch_epochs) is not dict:
        raise _problem("The checked-rule revision history is damaged.")
    switch_epoch = switch_epochs.get(target, 0)
    if type(switch_epoch) is not int or switch_epoch != bound_switch_epoch:
        raise _problem("The target revision changed after the checked evidence was bound.")
    proposal_sha256 = _proposal_fingerprint(evidence.proposal)
    if (target, proposal_sha256) in spent_proposals:
        raise _problem("This checked rule was disabled after drift and cannot be admitted again in this world.")
    teacher = record["invoke"]
    rule, decision = distill_rule(
        slot,
        evidence.training,
        evidence.holdout,
        evidence.proposal,
        policy=evidence.policy,
        drift_policy=evidence.drift_policy,
        trusted_confirmers=evidence.trusted_confirmers,
    )
    if rule is None or not decision.admitted:
        raise _problem(f'Checked rule "{name}" was not admitted: {decision.reason}')
    if not _valid_implementation(slot, rule.implementation):
        raise _problem("The admitted rule exceeds the revision's static execution allowance.")
    fuel_target = world.strands.current if world.strands is not None else None
    if fuel_target is None:
        fuel_target = world
    owns_fuel = fuel_target.revision_fuel is None
    if owns_fuel:
        fuel_target.revision_fuel = REVISION_STEP_FUEL
    try:
        for dataset in (evidence.training, evidence.holdout):
            for row in dataset.rows:
                if not _guard_matches(evidence.proposal.guard, row.inputs):
                    continue
                try:
                    answer = teacher(world, row.inputs, nested=False)
                except Exception as error:
                    raise _problem(f"The active revision could not check signed evidence ({type(error).__name__}).") from error
                if not _typed_equal(answer, row.expected):
                    raise _problem("Signed evidence does not match the target's active revision.")
    finally:
        if owns_fuel:
            fuel_target.revision_fuel = None
    if (world.revisions.get(target) is not slot or slot.active_rev != revision
            or slot.revisions.get(revision) is not record
            or not revision_record_is_intact(slot, revision, record)
            or world._checked_rules_switch_epochs.get(target, 0) != switch_epoch):
        raise _problem("The target revision changed while the checked rule was being admitted.")
    active[name] = _ActiveRule(target, slot, revision, record, switch_epoch, proposal_sha256, rule)
    world._checked_rules_epoch += 1
    return rule


def withdraw(world: World, name: str, target: str) -> None:
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    if world.hold is not None:
        raise _problem("A checked rule cannot be withdrawn inside a held transaction.")
    active = getattr(world, "_checked_rules_active", None)
    if type(active) is not dict:
        active = {}
    if type(name) is not str or type(target) is not str:
        raise _problem("A checked rule needs a name and target verb.")
    installed = active.get(name)
    if installed is None:
        return
    if installed.target != target:
        raise _problem("The checked rule is installed for a different target verb.")
    admission = _admission_for(installed.rule)
    if admission is not None and not admission.active:
        spent = getattr(world, "_checked_rules_spent_proposals", None)
        if type(spent) is not set:
            raise _problem("The checked-rule admission history is damaged.")
        spent.add((installed.target, installed.proposal_sha256))
    del active[name]
    world._checked_rules_epoch += 1


def apply(
    world: World,
    target: str,
    inputs: Mapping[str, object],
    fallback: Callable[[Mapping[str, object]], object],
):
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    active = getattr(world, "_checked_rules_active", None)
    if type(active) is not dict:
        active = {}
    if not callable(fallback):
        raise _problem("A checked-rule fallback is required.")
    installed = next((value for value in active.values() if value.target == target), None)
    if installed is None:
        return fallback(inputs)
    strand = world.strands.current if world.strands is not None else None
    selected_revision = (strand.revision_pins.setdefault(target, installed.slot.active_rev)
                         if strand is not None else installed.slot.active_rev)
    switch_epochs = getattr(world, "_checked_rules_switch_epochs", None)
    switch_epoch = switch_epochs.get(target, 0) if type(switch_epochs) is dict else None
    if switch_epoch != installed.switch_epoch:
        for name, value in tuple(active.items()):
            if value is installed:
                del active[name]
                world._checked_rules_epoch += 1
        return fallback(inputs)
    if getattr(world, "hold", None) is not None or selected_revision != installed.revision:
        return fallback(inputs)
    if (world.revisions.get(target) is not installed.slot
            or installed.slot.active_rev != installed.revision
            or installed.slot.revisions.get(installed.revision) is not installed.record
            or not revision_record_is_intact(installed.slot, installed.revision, installed.record)):
        for name, value in tuple(active.items()):
            if value is installed:
                del active[name]
                world._checked_rules_epoch += 1
        return fallback(inputs)
    fuel_target = strand if strand is not None else world
    owns_fuel = fuel_target.revision_fuel is None
    if owns_fuel:
        fuel_target.revision_fuel = REVISION_STEP_FUEL
    try:
        return installed.rule.run(inputs, fallback, world=world)
    finally:
        if owns_fuel:
            fuel_target.revision_fuel = None
