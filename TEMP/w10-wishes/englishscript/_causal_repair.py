from __future__ import annotations

from dataclasses import dataclass
import heapq

from . import _patches, _snapshots
from .lexer import EnglishError


MAX_EVENTS = 128
MAX_EDGES = 512
MAX_CHANGES = 4096
MAX_EFFECTS = 512
MAX_WORLD_ITEMS = 100_000


@dataclass(frozen=True)
class IrreversibleEffect:
    effect_id: str
    description: str
    compensator: str | None = None


@dataclass(frozen=True)
class RepairEvent:
    event_id: str
    patch: _patches.Patch
    irreversible_effects: tuple[IrreversibleEffect, ...] = ()


@dataclass(frozen=True)
class CausalEdge:
    cause_id: str
    consequence_id: str
    evidence: str


@dataclass(frozen=True)
class InverseAction:
    event_id: str
    patch: _patches.Patch
    changed_atoms: int
    authorization_required: bool = True


@dataclass(frozen=True)
class CompensationHandoff:
    event_id: str
    effect_id: str
    description: str
    compensator: str | None
    status: str
    executed: bool = False


@dataclass(frozen=True)
class RepairPlan:
    status: str
    target_id: str
    event_ids: tuple[str, ...]
    inverse_actions: tuple[InverseAction, ...]
    compensation_handoffs: tuple[CompensationHandoff, ...]
    caller_asserts_complete: bool
    provenance_authenticated: bool
    authorization_pending: bool
    world_rules_pending: bool
    reason: str | None = None


def _bounded_tuple(values, maximum, name):
    if isinstance(values, (str, bytes)):
        raise ValueError(f"{name} must be a finite sequence")
    result = []
    for value in values:
        if len(result) >= maximum:
            raise ValueError(f"{name} exceeds the limit of {maximum}")
        result.append(value)
    return tuple(result)


def _topological_order(event_ids, edges):
    outgoing = {event_id: set() for event_id in event_ids}
    incoming = {event_id: 0 for event_id in event_ids}
    for edge in edges:
        if edge.consequence_id not in outgoing[edge.cause_id]:
            outgoing[edge.cause_id].add(edge.consequence_id)
            incoming[edge.consequence_id] += 1
    positions = {event_id: index for index, event_id in enumerate(event_ids)}
    ready = [(positions[event_id], event_id) for event_id in event_ids if incoming[event_id] == 0]
    heapq.heapify(ready)
    ordered = []
    while ready:
        _, event_id = heapq.heappop(ready)
        ordered.append(event_id)
        for next_id in sorted(outgoing[event_id], key=positions.__getitem__):
            incoming[next_id] -= 1
            if incoming[next_id] == 0:
                heapq.heappush(ready, (positions[next_id], next_id))
    if len(ordered) != len(event_ids):
        raise ValueError("causal edges contain a cycle")
    return tuple(ordered), outgoing


def _reachable(start, outgoing):
    found = set()
    pending = list(outgoing[start])
    while pending:
        node = pending.pop()
        if node in found:
            continue
        found.add(node)
        pending.extend(outgoing[node])
    return found


def _refused(target_id, *, status, reason, event_ids=(), caller_asserts_complete=False):
    return RepairPlan(status, target_id, tuple(event_ids), (), (), caller_asserts_complete,
                      False, False, False, reason)


def _handoffs(event_ids, by_id):
    result = []
    for event_id in event_ids:
        for effect in by_id[event_id].irreversible_effects:
            status = ("declared_compensator_requires_human_approval" if effect.compensator
                      else "no_compensator_declared_manual_review_required")
            result.append(CompensationHandoff(
                event_id, effect.effect_id, effect.description, effect.compensator, status, False))
    return tuple(result)


def plan_repair(world, target_id, events, causal_edges=(), *, caller_asserts_complete=False):
    events = _bounded_tuple(events, MAX_EVENTS, "events")
    causal_edges = _bounded_tuple(causal_edges, MAX_EDGES, "causal edges")
    if not isinstance(target_id, str) or not target_id.strip() or len(target_id) > 256:
        raise ValueError("target event id must be non-empty text of at most 256 characters")
    if not isinstance(caller_asserts_complete, bool):
        raise ValueError("caller_asserts_complete must be yes or no")
    if any(not isinstance(event, RepairEvent) for event in events):
        raise ValueError("every event must be a RepairEvent")
    ids = [event.event_id for event in events]
    if any(not isinstance(event_id, str) or not event_id.strip() or len(event_id) > 256 for event_id in ids):
        raise ValueError("event ids must be non-empty text of at most 256 characters")
    if len(set(ids)) != len(ids):
        raise ValueError("event ids must be unique")
    by_id = {event.event_id: event for event in events}
    if target_id not in by_id:
        raise ValueError("target event is absent")
    if any(not isinstance(edge, CausalEdge) for edge in causal_edges):
        raise ValueError("every causal edge must be a CausalEdge")
    for edge in causal_edges:
        if edge.cause_id not in by_id or edge.consequence_id not in by_id:
            raise ValueError("causal edge names an absent event")
        if edge.cause_id == edge.consequence_id:
            raise ValueError("causal edge cannot point to the same event")
        if not isinstance(edge.evidence, str) or not edge.evidence.strip() or len(edge.evidence) > 1024:
            raise ValueError("every causal edge needs explicit evidence of at most 1024 characters")
    ordered, outgoing = _topological_order(ids, causal_edges)
    if not caller_asserts_complete:
        return _refused(target_id, status="provenance_incomplete",
                        reason="No repair actions were planned because the caller did not assert that the supplied causal edges are complete.")

    try:
        snapshot = _snapshots.capture(world)
        if snapshot.has_callbacks:
            return _refused(target_id, status="refused_world", caller_asserts_complete=True,
                            reason="World has reactive callbacks; inverse actions cannot be safely applied.")
        section_names = ("order", "named", "made", "globals", "provenance")
        item_count = len(snapshot.things) + sum(len(getattr(snapshot, name)) for name in section_names)
        item_count += sum(len(thing.fields) + len(thing.marks) + 1 for thing in snapshot.things)
        if item_count > MAX_WORLD_ITEMS:
            return _refused(target_id, status="refused_world", caller_asserts_complete=True,
                            reason=f"World snapshot exceeds the limit of {MAX_WORLD_ITEMS} items.")
        _patches._check_immutable_values(snapshot)
    except EnglishError as error:
        return _refused(target_id, status="refused_world", caller_asserts_complete=True,
                        reason=error.message)

    patch_count = 0
    effect_count = 0
    reverse_by_event = {}
    for event in events:
        patch = event.patch
        if not isinstance(patch, _patches.Patch):
            return _refused(target_id, status="refused_patch", caller_asserts_complete=True,
                            reason=f"Event {event.event_id} does not contain an immutable patch.")
        if (patch.world_id != snapshot.world_id or patch._token is not snapshot._token
                or patch._retention_guard != snapshot.retention_guard
                or patch._history_guard != snapshot.history_guard
                or patch._history_slots != snapshot.history_slots):
            return _refused(target_id, status="refused_patch", caller_asserts_complete=True,
                            reason=f"Event {event.event_id} has a patch for another or stale world snapshot.")
        try:
            reverse_by_event[event.event_id] = _patches.reverse(patch)
        except EnglishError as error:
            return _refused(target_id, status="refused_patch", caller_asserts_complete=True,
                            reason=f"Event {event.event_id} has an unusable patch: {error.message}")
        patch_count += len(patch.changes)
        if patch_count > MAX_CHANGES:
            raise ValueError(f"patch changes exceed the limit of {MAX_CHANGES}")
        effects = event.irreversible_effects
        if not isinstance(effects, tuple) or any(not isinstance(effect, IrreversibleEffect) for effect in effects):
            raise ValueError(f"Event {event.event_id} irreversible effects must be an immutable tuple")
        effect_count += len(effects)
        if effect_count > MAX_EFFECTS:
            raise ValueError(f"irreversible effects exceed the limit of {MAX_EFFECTS}")
        effect_ids = [effect.effect_id for effect in effects]
        if (any(not isinstance(value, str) or not value.strip() or len(value) > 256 for value in effect_ids)
                or len(set(effect_ids)) != len(effect_ids)
                or any(not isinstance(effect.description, str) or not effect.description.strip() or len(effect.description) > 2048 for effect in effects)
                or any(effect.compensator is not None and (not isinstance(effect.compensator, str) or not effect.compensator.strip() or len(effect.compensator) > 2048) for effect in effects)):
            raise ValueError(f"Event {event.event_id} contains invalid irreversible-effect metadata")

    cone = {target_id} | _reachable(target_id, outgoing)
    causal_order = tuple(event_id for event_id in ordered if event_id in cone)
    reverse_order = tuple(reversed(causal_order))
    handoffs = _handoffs(reverse_order, by_id)
    if handoffs:
        return RepairPlan(
            "needs_compensation", target_id, causal_order, (), handoffs,
            True, False, False, False,
            "The causal cone contains irreversible effects. No internal inverse is offered until these explicit compensation handoffs are resolved.",
        )

    for index, left_id in enumerate(ids):
        for right_id in ids[index + 1:]:
            if left_id not in cone and right_id not in cone:
                continue
            if not _patches.patches_overlap(by_id[left_id].patch, by_id[right_id].patch):
                continue
            if right_id not in _reachable(left_id, outgoing) and left_id not in _reachable(right_id, outgoing):
                return _refused(target_id, status="refused_conflict", event_ids=causal_order,
                                caller_asserts_complete=True,
                                reason=f"Events {left_id} and {right_id} both write a location, but no causal edge orders them.")

    actions = []
    simulated = snapshot
    for event_id in reverse_order:
        inverse = reverse_by_event[event_id]
        try:
            prepared = _patches._prepare_apply(world, inverse, current=simulated)
        except EnglishError as error:
            return _refused(target_id, status="refused_conflict", event_ids=causal_order,
                            caller_asserts_complete=True, reason=error.message)
        simulated = prepared.replacement
        actions.append(InverseAction(event_id, inverse, len(inverse.changes)))

    return RepairPlan(
        "unverified_preview", target_id, causal_order, tuple(actions), (),
        True, False, bool(actions), bool(actions),
        "Caller-supplied causal edges are unauthenticated. Inverse patches were prepared against virtual snapshots only; explicit per-change authorization and live world-rule checks are still pending.",
    )
