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


def plan_repair(world, target_id, events, causal_edges=(), *, caller_asserts_complete=False, allow_callbacks=False):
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
        if not allow_callbacks and snapshot.has_callbacks:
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
    if handoffs and any(handoff.compensator is None for handoff in handoffs):
        return RepairPlan(
            "needs_compensation", target_id, causal_order, (), handoffs,
            True, False, False, False,
            "The causal cone contains irreversible effects without a declared compensation. No internal inverse is offered until these explicit compensation handoffs are resolved.",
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
        if not inverse.changes:
            continue
        try:
            prepared = _patches._prepare_apply(world, inverse, current=simulated, allow_callbacks=allow_callbacks)
        except EnglishError as error:
            return _refused(target_id, status="refused_conflict", event_ids=causal_order,
                            caller_asserts_complete=True, reason=error.message)
        simulated = prepared.replacement
        actions.append(InverseAction(event_id, inverse, len(inverse.changes)))

    if handoffs:
        return RepairPlan(
            "reverse_and_compensate", target_id, causal_order, tuple(actions), handoffs,
            True, False, bool(actions) or bool(handoffs), bool(actions),
            "Internal changes can be reversed in reverse causal order; outside effects cannot be undone and require their declared compensations under human approval.",
        )

    return RepairPlan(
        "unverified_preview", target_id, causal_order, tuple(actions), (),
        True, False, bool(actions), bool(actions),
        "Caller-supplied causal edges are unauthenticated. Inverse patches were prepared against virtual snapshots only; explicit per-change authorization and live world-rule checks are still pending.",
    )


@dataclass(frozen=True)
class TraceObservation:
    event_id: str
    depth: int
    file: str | None
    line: int
    sentence: str
    cause: str | None
    patch: _patches.Patch | None
    repairable: bool
    mark_changes: tuple[tuple[int, str, str, bool, bool], ...]
    state_changed: bool
    emitted_output: int = 0
    field_changes: tuple[tuple[int, str, str], ...] = ()


class TraceObserver:
    def __init__(self, *, classify_internal=None):
        if classify_internal is not None and not callable(classify_internal):
            raise ValueError("classify_internal must be callable")
        self.classify_internal = classify_internal
        self.world = None
        self._before = None
        self._pending = None
        self._pending_output = 0
        self._observations = []
        self._causal_edges = []
        self._cause_stack = []
        self._cause_steps = {}
        self._call_stack = []
        self._call_steps = {}
        self._incoming_cause_signal = None
        self._closed = False
        self._open = []
        self._again = False

    @property
    def observations(self):
        return tuple(self._observations)

    @property
    def repair_events(self):
        return tuple(RepairEvent(item.event_id, item.patch) for item in self._observations
                     if item.repairable and item.patch is not None and item.patch.changes)

    @property
    def causal_edges(self):
        return tuple(self._causal_edges)

    def bind_world(self, world):
        if self.world is not None:
            raise ValueError("trace observer is already bound")
        if self._closed:
            raise ValueError("trace observer is closed")
        self.world = world
        self._before = _snapshots.capture(world)

    def observe_cause(self, signal):
        self._incoming_cause_signal = signal

    def observe_output(self, _text=None):
        if self._pending is not None and not self._closed:
            self._pending_output += 1

    def carry_out(self, line, fn, env):
        """What a sentence changes after the sentences inside it have ended belongs to it, and not to the last of them."""
        env.world.traced(line)
        self._open.append(self._pending)
        try:
            fn(env)
        except EnglishError as error:
            if error.line is None:
                error.line = line
            raise
        finally:
            self._open.pop()
            if self._open and not self._closed and self._pending is not None:
                self._go_back_to(self._open[-1])

    def _worth_keeping(self, now):
        return self._pending is not None and (
            not self._again or self._pending_output > 0 or self._state_changed(self._before, now))

    def _go_back_to(self, outer):
        current = _snapshots.capture(self.world)
        if self._worth_keeping(current):
            self._record_pending(current)
        self._pending, self._pending_output, self._again, self._before = outer, 0, True, current

    def __call__(self, depth, file, line, sentence, cause):
        if self.world is None or self._closed:
            raise ValueError("bind the trace observer to the running world before tracing")
        current = _snapshots.capture(self.world)
        if self._worth_keeping(current):
            completed = self._record_pending(current)
            source_id = self._matching_mark_cause(completed, self._incoming_cause_signal)
            if source_id is not None:
                self._cause_stack.append((source_id, depth + 1))
            else:
                self._cause_stack = [frame for frame in self._cause_stack if depth > frame[1]]
            if completed.cause is None and cause is None and depth > completed.depth:
                self._call_stack.append((completed.event_id, completed.depth))
            else:
                self._call_stack = [frame for frame in self._call_stack if depth > frame[1]]
        else:
            self._cause_stack = [frame for frame in self._cause_stack if depth > frame[1]]
            self._call_stack = [frame for frame in self._call_stack if depth > frame[1]]
        self._incoming_cause_signal = None
        self._again = False
        self._pending = (depth, file, line, sentence, cause)
        self._pending_output = 0
        self._before = current

    def _record_pending(self, after):
        if len(self._observations) >= MAX_EVENTS:
            raise ValueError(f"trace observations exceed the limit of {MAX_EVENTS}")
        depth, file, line, sentence, cause = self._pending
        emitted = self._pending_output
        event_id = f"trace-{len(self._observations) + 1}"
        try:
            patch = _patches.differences(self._before, after, allow_callbacks=True)
        except EnglishError:
            patch = None
        if patch is not None and len(patch.changes) > MAX_CHANGES:
            patch = None
        mark_changes = self._mark_changes(self._before, after)
        field_changes = self._field_changes(self._before, after)
        state_changed = self._state_changed(self._before, after)
        provisional = TraceObservation(
            event_id, depth, file, line, sentence, cause, patch, False,
            mark_changes, state_changed, emitted, field_changes,
        )
        repairable = bool(patch is not None and patch.changes and self.classify_internal
                          and self.classify_internal(provisional))
        observation = TraceObservation(
            event_id, depth, file, line, sentence, cause, patch, repairable,
            mark_changes, state_changed, emitted, field_changes,
        )
        self._observations.append(observation)
        active_cause = next((frame[0] for frame in reversed(self._cause_stack)
                             if depth > frame[1]), None)
        if (active_cause is not None and (state_changed or emitted > 0) and len(self._causal_edges) < MAX_EDGES):
            evidence = (
                "The runtime reaction was triggered by this exact mark transition; this nested sentence changed world state."
                if state_changed
                else "The runtime reaction was triggered by this exact transition; this nested sentence emitted output."
            )
            self._causal_edges.append(CausalEdge(active_cause, event_id, evidence))
            if patch is not None and patch.changes:
                prior_steps = self._cause_steps.setdefault(active_cause, [])
                for prior in reversed(prior_steps):
                    if (prior.patch is not None and prior.patch.changes
                            and _patches.patches_overlap(prior.patch, patch)
                            and len(self._causal_edges) < MAX_EDGES):
                        self._causal_edges.append(CausalEdge(
                            prior.event_id, event_id,
                            "This sentence updated state modified earlier in the same reaction.",
                        ))
                        break
                prior_steps.append(observation)
        elif cause is None and (state_changed or emitted > 0):
            active_call = next((frame[0] for frame in reversed(self._call_stack)
                                if depth > frame[1]), None)
            if active_call is not None and len(self._causal_edges) < MAX_EDGES:
                self._causal_edges.append(CausalEdge(
                    active_call, event_id,
                    "This sentence ran inside the called verb.",
                ))
                if patch is not None and patch.changes:
                    prior_steps = self._call_steps.setdefault(active_call, [])
                    for prior in reversed(prior_steps):
                        if (prior.patch is not None and prior.patch.changes
                                and _patches.patches_overlap(prior.patch, patch)
                                and len(self._causal_edges) < MAX_EDGES):
                            self._causal_edges.append(CausalEdge(
                                prior.event_id, event_id,
                                "This sentence updated state modified earlier in the same called verb.",
                            ))
                            break
                    prior_steps.append(observation)
        return observation

    @staticmethod
    def _matching_mark_cause(observation, signal):
        if observation is None or not isinstance(signal, tuple) or len(signal) != 3:
            return None
        serial, mark, desired = signal
        if not isinstance(serial, int) or isinstance(serial, bool) or not isinstance(mark, str) or not mark:
            return None
        if desired is None and mark == "changes":
            matches = [change for change in observation.field_changes if change[0] == serial]
            return observation.event_id if matches else None
        if not isinstance(desired, bool):
            return None
        matches = [change for change in observation.mark_changes
                   if change[0] == serial and change[2] == mark and change[4] is desired]
        if len(matches) != 1:
            return None
        return observation.event_id

    @staticmethod
    def _field_changes(before, after):
        before_things = {thing.serial: thing for thing in before.things}
        after_things = {thing.serial: thing for thing in after.things}
        result = []
        for serial in sorted(before_things.keys() & after_things.keys()):
            previous = before_things[serial]
            current = after_things[serial]
            if (previous.kind, previous.name) != (current.kind, current.name):
                continue
            prev_fields = dict(previous.fields)
            curr_fields = dict(current.fields)
            for name in sorted(prev_fields.keys() | curr_fields.keys()):
                if prev_fields.get(name, _patches.MISSING) != curr_fields.get(name, _patches.MISSING):
                    result.append((serial, current.name, name))
        return tuple(result)

    @staticmethod
    def _mark_changes(before, after):
        before_things = {thing.serial: thing for thing in before.things}
        after_things = {thing.serial: thing for thing in after.things}
        result = []
        for serial in sorted(before_things.keys() & after_things.keys()):
            previous = before_things[serial]
            current = after_things[serial]
            if (previous.kind, previous.name) != (current.kind, current.name):
                continue
            for mark in sorted(previous.marks ^ current.marks):
                result.append((serial, current.name, mark, mark in previous.marks, mark in current.marks))
        return tuple(result)

    @staticmethod
    def _state_changed(before, after):
        return any(getattr(before, section) != getattr(after, section)
                   for section in ("things", "order", "named", "made", "globals", "provenance"))

    def finish(self, world=None):
        if self._closed:
            return self.observations
        if self.world is None:
            raise ValueError("trace observer was never bound to a world")
        if world is not None and world is not self.world:
            raise ValueError("trace observer cannot finish against another world")
        after = _snapshots.capture(self.world)
        if self._worth_keeping(after):
            self._record_pending(after)
        self._pending = None
        self._pending_output = 0
        self._before = after
        self._closed = True
        return self.observations

    def plan_repair(self, target_id, *, caller_asserts_complete=False, compensators=None):
        if not self._closed:
            raise ValueError("finish the trace observer before planning a repair")
        observed_ids = {item.event_id for item in self._observations}
        if target_id not in observed_ids:
            raise ValueError("target event is absent")
        if not caller_asserts_complete:
            return _refused(
                target_id,
                status="provenance_incomplete",
                reason="No repair actions were planned because the observed causal edges were not confirmed as complete; pass --assume-complete to preview a repair.",
            )
        comp_map = compensators or {}
        target_index = next((index for index, item in enumerate(self._observations)
                             if item.event_id == target_id), 0)
        scope_observations = self._observations[target_index:]
        callers = {edge.cause_id for edge in self.causal_edges}
        events = []
        for item in scope_observations:
            if item.patch is None:
                continue
            effects = ()
            if item.emitted_output > 0:
                effects = (IrreversibleEffect(
                    f"output-{item.event_id}",
                    f"Emitted visible output at line {item.line} (cannot be undone)",
                    comp_map.get(item.line),
                ),)
            include = (
                item.event_id == target_id
                or (item.repairable and bool(item.patch.changes))
                or bool(effects)
                or (item.event_id in callers and bool(item.patch.changes))
            )
            if include:
                events.append(RepairEvent(item.event_id, item.patch, effects))
        event_ids = {event.event_id for event in events}
        outgoing = {event_id: set() for event_id in observed_ids}
        for edge in self.causal_edges:
            outgoing[edge.cause_id].add(edge.consequence_id)
        cone = {target_id}
        pending = [target_id]
        while pending:
            current = pending.pop()
            for next_id in outgoing[current]:
                if next_id not in cone:
                    cone.add(next_id)
                    pending.append(next_id)
        excluded = cone - event_ids
        if excluded:
            return _refused(target_id, status="provenance_incomplete",
                            reason="The target's recorded causal path crosses observations without a safe reversible patch.",
                            event_ids=tuple(item.event_id for item in self._observations if item.event_id in cone),
                            caller_asserts_complete=True)
        edges = tuple(edge for edge in self.causal_edges
                      if edge.cause_id in event_ids and edge.consequence_id in event_ids)
        return plan_repair(self.world, target_id, events, edges,
                           caller_asserts_complete=caller_asserts_complete, allow_callbacks=True)
