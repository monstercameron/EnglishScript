from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Callable, Mapping

from ._distill import (
    ConfirmedDataset,
    DistillationDriftPolicy,
    DistillationPolicy,
    DistilledRule,
    RuleProposal,
    _FALLBACK_EFFECTS,
    _admission_for,
    _guard_matches,
    _proposal_fingerprint,
    _snapshot_dataset,
    _typed_equal,
    distill_rule,
)
from ._revision import (
    REVISION_STEP_FUEL,
    _contract_is_intact,
    _valid_implementation,
    revision_record_is_intact,
    seal_contract,
)
from .lexer import EnglishError
from .pgre import SealedContract, VerbSlot
from .runtime import World


@dataclass(frozen=True)
class CheckedRuleEvidence:
    training: ConfirmedDataset
    holdout: ConfirmedDataset
    proposal: RuleProposal
    policy: DistillationPolicy
    drift_policy: DistillationDriftPolicy
    trusted_confirmers: Mapping[str, bytes]
    type_prelude: str = ""


@dataclass(frozen=True)
class _ActiveRule:
    target: str
    slot: VerbSlot
    revision: int | None
    record: object
    switch_epoch: int
    proposal_sha256: str
    rule: DistilledRule
    is_fallback: bool = False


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


def _fallback_slots(world: World):
    slots = getattr(world, "_checked_rule_fallback_slots", None)
    if type(slots) is not dict:
        slots = {}
        world._checked_rule_fallback_slots = slots
    return slots


def _fallback_preludes(world: World):
    preludes = getattr(world, "_checked_rule_fallback_preludes", None)
    if type(preludes) is not dict:
        preludes = {}
        world._checked_rule_fallback_preludes = preludes
    return preludes


def register_fallback_verb(world: World, contract: SealedContract, *, type_prelude: str = "") -> VerbSlot:
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    if type(contract) is not SealedContract or not _contract_is_intact(contract):
        raise _problem("A fallback verb needs an intact sealed contract.")
    if contract.changes_only or not (contract.allowed_effects <= _FALLBACK_EFFECTS):
        raise _problem("A fallback verb for checked rules must change nothing and use only model or judge effects.")
    if not contract.allowed_effects:
        raise _problem("A fallback verb contract must declare model or judge fallback effects.")
    if type(type_prelude) is not str:
        raise _problem("Type declarations must be text.")
    slots = _fallback_slots(world)
    if contract.verb_id in slots or contract.verb_id in world.revisions:
        raise _problem(f'A checked-rule target for "{contract.verb_id}" is already registered.')
    slot = VerbSlot(contract.verb_id, contract, {}, 1)
    slots[contract.verb_id] = slot
    _fallback_preludes(world)[contract.verb_id] = type_prelude
    return slot


def _prelude_for_proc(compiler, proc) -> str:
    used = {proc.return_type} | {param.type for param in proc.params}
    lines = []
    for name, cset in getattr(compiler, "choice_sets", {}).items():
        if name in used and getattr(cset, "line", None) is not None and getattr(cset.line, "text", None):
            lines.append(cset.line.text.strip())
    for name, refinement in getattr(compiler, "refinements", {}).items():
        if name in used and getattr(refinement, "line", None) is not None and getattr(refinement.line, "text", None):
            lines.append(refinement.line.text.strip())
    return "\n".join(lines)


def _contract_for_proc(proc) -> SealedContract:
    if len(getattr(proc, "shapes", ()) or ()) > 1:
        raise _problem("A verb that uses checked rules needs one shape.")
    if proc.changes_only != ():
        raise _problem('A verb that uses checked rules has to promise "This verb changes nothing."')
    effects = frozenset(proc.actual_effects)
    if not effects or not effects <= _FALLBACK_EFFECTS:
        raise _problem("A verb that uses checked rules asks a judge or a model, and has no other outside effect.")
    return seal_contract(
        proc.verb,
        tuple((param.prep or "", param.name, param.type) for param in proc.params),
        proc.return_type,
        pre_texts=tuple(line.text.strip() for _, line in proc.pre_clauses),
        post_texts=tuple(line.text.strip() for _, line in proc.post_clauses),
        changes_only=(),
        never_fails=True,
        allowed_effects=effects,
        depends_only_on=None,
    )


def _checked_rule_procs(compiler):
    found = {id(shape): shape for _, proc in compiler.procs.every() for shape in getattr(proc, "shapes", (proc,))
             if getattr(shape, "may_use_checked_rules", False)}
    return tuple(found.values())


def validate_compiled_program(compiler) -> None:
    for proc in _checked_rule_procs(compiler):
        try:
            _contract_for_proc(proc)
        except EnglishError as error:
            raise EnglishError(error.message, proc.checked_rules_line, teach="promise_broken") from None


def prepare_compiled_program(world: World, compiler) -> None:
    for proc in _checked_rule_procs(compiler):
        register_fallback_verb(world, _contract_for_proc(proc), type_prelude=_prelude_for_proc(compiler, proc))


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
                    or type(evidence.drift_policy) is not DistillationDriftPolicy
                    or type(evidence.type_prelude) is not str):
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
                evidence.type_prelude,
            )
    world._checked_rules_switch_epochs = {}
    fallback_slots = _fallback_slots(world)
    revisions = {}
    for name, evidence in copied.items():
        target = evidence.training.verb_id
        slot = world.revisions.get(target)
        if type(slot) is VerbSlot:
            revision = slot.active_rev
            record = slot.revisions.get(revision) if type(revision) is int else None
            revisions[name] = (target, slot, revision, record,
                               world._checked_rules_switch_epochs.get(target, 0), False)
        elif target in fallback_slots and type(fallback_slots[target]) is VerbSlot:
            revisions[name] = (target, fallback_slots[target], None, None,
                               world._checked_rules_switch_epochs.get(target, 0), True)
        else:
            revisions[name] = (target, None, None, None,
                               world._checked_rules_switch_epochs.get(target, 0), False)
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
    if name in active:
        raise _problem(f'Checked rule "{name}" is already installed.')
    evidence = evidence_by_name[name]
    spent_proposals = getattr(world, "_checked_rules_spent_proposals", None)
    if type(spent_proposals) is not set:
        raise _problem("The checked-rule admission history is damaged.")
    bound_revisions = getattr(world, "_checked_rules_revision", None)
    if type(bound_revisions) is not dict:
        raise _problem("The checked-rule revision binding is damaged.")
    bound_entry = bound_revisions.get(name)
    if bound_entry is None or len(bound_entry) != 6:
        raise _problem("The checked-rule revision binding is damaged.")
    target_snapshot, bound_slot, bound_revision, bound_record, bound_switch_epoch, is_fallback = bound_entry
    if target_snapshot != target:
        raise _problem("The checked evidence was bound to a different target verb.")
    if evidence.training.verb_id != target:
        raise _problem("The checked evidence belongs to a different target verb.")
    switch_epochs = getattr(world, "_checked_rules_switch_epochs", None)
    if type(switch_epochs) is not dict:
        raise _problem("The checked-rule revision history is damaged.")
    switch_epoch = switch_epochs.get(target, 0)
    if type(switch_epoch) is not int or switch_epoch != bound_switch_epoch:
        raise _problem("The target revision changed after the checked evidence was bound.")
    proposal_sha256 = _proposal_fingerprint(evidence.proposal)
    if (target, proposal_sha256) in spent_proposals:
        raise _problem("This checked rule was disabled after drift and cannot be admitted again in this world.")

    if is_fallback:
        fallback_slots = _fallback_slots(world)
        slot = fallback_slots.get(target)
        if type(slot) is not VerbSlot or slot is not bound_slot or slot.verb_id != target:
            raise _problem(f'No fallback contract is available for "{target}".')
        if not _contract_is_intact(slot.sealed_contract):
            raise _problem("The target fallback contract is unavailable or damaged.")
        prelude = evidence.type_prelude or _fallback_preludes(world).get(target, "")
        rule, decision = distill_rule(
            slot,
            evidence.training,
            evidence.holdout,
            evidence.proposal,
            policy=evidence.policy,
            drift_policy=evidence.drift_policy,
            trusted_confirmers=evidence.trusted_confirmers,
            type_prelude=prelude,
        )
        if rule is None or not decision.admitted:
            raise _problem(f'Checked rule "{name}" was not admitted: {decision.reason}')
        if not _valid_implementation(slot, rule.implementation):
            raise _problem("The admitted rule exceeds the revision's static execution allowance.")
        if fallback_slots.get(target) is not slot or not _contract_is_intact(slot.sealed_contract):
            raise _problem("The target fallback contract changed while the checked rule was being admitted.")
        active[name] = _ActiveRule(target, slot, None, None, switch_epoch, proposal_sha256, rule, is_fallback=True)
        world._checked_rules_epoch += 1
        return rule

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
    teacher = record["invoke"]
    rule, decision = distill_rule(
        slot,
        evidence.training,
        evidence.holdout,
        evidence.proposal,
        policy=evidence.policy,
        drift_policy=evidence.drift_policy,
        trusted_confirmers=evidence.trusted_confirmers,
        type_prelude=evidence.type_prelude,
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
    active[name] = _ActiveRule(target, slot, revision, record, switch_epoch, proposal_sha256, rule, is_fallback=False)
    world._checked_rules_epoch += 1
    return rule


def _withdraw_if_drifted(world: World, name: str, installed: _ActiveRule) -> None:
    admission = _admission_for(installed.rule)
    if admission is not None and admission.active:
        return
    if world._checked_rules_active.get(name) is installed:
        del world._checked_rules_active[name]
    world._checked_rules_spent_proposals.add((installed.target, installed.proposal_sha256))
    world._checked_rules_epoch += 1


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


def _route_valid(world: World, active: dict, name: str, installed: _ActiveRule):
    strand = world.strands.current if world.strands is not None else None
    if getattr(world, "hold", None) is not None:
        return False
    if installed.is_fallback:
        fallback_slots = _fallback_slots(world)
        if fallback_slots.get(installed.target) is not installed.slot or not _contract_is_intact(installed.slot.sealed_contract):
            if active.get(name) is installed:
                del active[name]
                world._checked_rules_epoch += 1
            return False
        return True
    selected_revision = (strand.revision_pins.setdefault(installed.target, installed.slot.active_rev)
                         if strand is not None else installed.slot.active_rev)
    switch_epochs = getattr(world, "_checked_rules_switch_epochs", None)
    switch_epoch = switch_epochs.get(installed.target, 0) if type(switch_epochs) is dict else None
    if switch_epoch != installed.switch_epoch:
        if active.get(name) is installed:
            del active[name]
            world._checked_rules_epoch += 1
        return False
    if selected_revision != installed.revision:
        return False
    if (world.revisions.get(installed.target) is not installed.slot
            or installed.slot.active_rev != installed.revision
            or installed.slot.revisions.get(installed.revision) is not installed.record
            or not revision_record_is_intact(installed.slot, installed.revision, installed.record)):
        if active.get(name) is installed:
            del active[name]
            world._checked_rules_epoch += 1
        return False
    return True


def _select(world: World, target: str, inputs: Mapping[str, object]):
    """The first admitted rule for a verb whose guard fits the inputs, or None."""
    if type(world) is not World:
        raise _problem("Checked rules need a real world.")
    active = getattr(world, "_checked_rules_active", None)
    if type(active) is not dict:
        return None
    for name, installed in tuple(active.items()):
        if (installed.target == target and _route_valid(world, active, name, installed)
                and _guard_matches(installed.rule.guard, inputs)):
            return name, installed
    return None


@contextmanager
def _rule_running(world: World, name: str, installed: _ActiveRule):
    strand = world.strands.current if world.strands is not None else None
    fuel_target = strand if strand is not None else world
    owns_fuel = fuel_target.revision_fuel is None
    if owns_fuel:
        fuel_target.revision_fuel = REVISION_STEP_FUEL
    try:
        yield
    finally:
        if owns_fuel:
            fuel_target.revision_fuel = None
        _withdraw_if_drifted(world, name, installed)


def apply(
    world: World,
    target: str,
    inputs: Mapping[str, object],
    fallback: Callable[[Mapping[str, object]], object],
):
    selected = _select(world, target, inputs)
    if selected is None:
        return fallback(inputs)
    with _rule_running(world, *selected):
        return selected[1].rule.run(inputs, fallback, world=world)


async def apply_async(
    world: World,
    target: str,
    inputs: Mapping[str, object],
    fallback: Callable[[Mapping[str, object]], object],
):
    selected = _select(world, target, inputs)
    if selected is None:
        return await fallback(inputs)
    with _rule_running(world, *selected):
        return await selected[1].rule.run_async(inputs, fallback, world=world)


def routed_body(proc, body):
    """The body of a verb that may use checked rules: a rule that fits answers before the body is asked."""
    from .compiler import _Answer, carry_out, may_wait

    def inputs_of(frame):
        return {param.name: frame.vars[param.name] for param in proc.params}

    def routed(frame):
        return _select(frame.world, proc.verb, inputs_of(frame)) is not None

    def written(frame):
        try:
            for step in body:
                frame.world.consume_revision_step()
                step(frame)
        except _Answer as found:
            return found.value

    async def written_waiting(frame):
        try:
            await carry_out(body, frame)
        except _Answer as found:
            return found.value

    def step(frame):
        if not routed(frame):
            for each in body:
                frame.world.consume_revision_step()
                each(frame)
            return
        raise _Answer(apply(frame.world, proc.verb, inputs_of(frame), lambda _: written(frame)))

    async def waiting(frame):
        if not routed(frame):
            await carry_out(body, frame)
            return
        raise _Answer(await apply_async(frame.world, proc.verb, inputs_of(frame), lambda _: written_waiting(frame)))

    if may_wait(body):
        step.waits = waiting
    return [step]
