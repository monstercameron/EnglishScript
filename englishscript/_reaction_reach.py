"""What a change may set off, worked out once and then forgotten in bulk."""
from __future__ import annotations

from itertools import groupby

_GROUNDED = frozenset(("value", "passage", "start", "end"))


class KindReach:
    """The properties and marks of one kind that a run of changes makes unknown, and where each was first named."""

    __slots__ = ("fields", "marks", "grounded", "judged")

    def __init__(self, verifier, changes, known):
        self.fields, self.marks = {}, {}
        self.grounded = self.judged = False
        for place, (key, reason) in enumerate(changes):
            what, kind = key[:2]
            if what == "things":
                names = verifier._fields_holding_removed(known, verifier._removed_kinds(kind))
            elif what in ("field", "mark") and (
                    verifier._is_subkind(known, kind) or verifier._is_subkind(kind, known)):
                names = (key[2],) if what == "field" else (verifier._resolve_adj_name(kind, key[2]),)
                self.grounded = self.grounded or what == "field" and key[2] in _GROUNDED
                self.judged = True
            else:
                continue
            facts = self.marks if what == "mark" else self.fields
            for order, name in enumerate(names):
                first = facts[name][1] if name in facts else (place, order)
                facts[name] = ("unknown", reason), first


class Forgotten:
    """The facts that a run of changes makes unknown, for one set of things."""

    def __init__(self):
        self.things = {}
        self.fields, self.marks = {}, {}
        self.first_named = {}
        self.grounded, self.judged = [], []

    def add(self, tid, kind, reach):
        self.things[tid] = kind
        for facts, found in (("field", self.fields), ("mark", self.marks)):
            for name, (unknown, first) in (reach.fields if facts == "field" else reach.marks).items():
                found[tid, name] = unknown
                self.first_named[facts, tid, name] = first
        if reach.grounded:
            self.grounded.append(tid)
        if reach.judged:
            self.judged.append(tid)

    def set_unknown(self, what, forgotten, facts, thing_kinds):
        fresh = forgotten.keys() - facts.keys()
        if fresh:
            place = {tid: number for number, tid in enumerate(thing_kinds)}

            def named(key):
                run, order = self.first_named[(what, *key)]
                return run, place[key[0]], order

            facts.update(dict.fromkeys(sorted(fresh, key=named)))
        facts.update(forgotten)


class Run:
    """Changes to properties, marks, variables and which things there are, that can be forgotten together."""

    def __init__(self, verifier, changes):
        self.verifier = verifier
        self.changes = changes
        self.kinds = {}
        self.known = Forgotten()
        self.slots = dict.fromkeys(key[1].slot for key, _ in changes if key[0] == "var")
        self.removes = any(key[0] == "things" for key, _ in changes)
        self.reasons = {}

    def forgotten(self, thing_kinds):
        if self.known.things != thing_kinds:
            if not self.known.things.items() <= thing_kinds.items():
                self.known = Forgotten()
            for tid, kind in thing_kinds.items():
                if tid not in self.known.things:
                    if kind not in self.kinds:
                        self.kinds[kind] = KindReach(self.verifier, self.changes, kind)
                    self.known.add(tid, kind, self.kinds[kind])
        return self.known

    def reason_for(self, state, slot):
        """Why a variable is unknown afterwards, or None when nothing here can change it."""
        value = state.env.get(slot)
        held = isinstance(value, tuple) and value[0] == "thing"
        kind = state.thing_kinds.get(value[1]) if held else None
        type_ = None if held else self.verifier._slot_type(state, slot)
        settled = self.settled_type(state, slot)
        case = (slot if slot in self.slots else None, held, kind, type_, settled)
        if case not in self.reasons:
            self.reasons[case] = self.last_reason(slot, held, kind, type_, settled)
        return self.reasons[case]

    def settled_type(self, state, slot):
        if slot in state.var_types:
            return state.var_types[slot]
        binding = self.verifier.compiler.globals.names.get(slot)
        return binding.type if binding is not None else None

    def last_reason(self, slot, held, kind, type_, settled):
        found = None
        for key, reason in self.changes:
            if key[0] == "var":
                hit = key[1].slot == slot
            elif key[0] == "things":
                removed = self.verifier._removed_kinds(key[1])
                hit = (removed is None or any(self.verifier._kinds_overlap(rem, kind) for rem in removed)) if held \
                    else self.verifier._type_overlaps_removed(type_, removed)
            else:
                continue
            if hit:
                found, held, type_ = reason, False, settled
        return found

    def forget_variables(self, state):
        if state.recognition_thresholds:
            for slot in self.slots:
                self.verifier._forget_recognition_thresholds(state, slot)
        if self.removes:
            slots = [*state.env, *(slot for slot in self.slots if slot not in state.env)]
        else:
            slots = self.slots
        for slot, reason in [(slot, self.reason_for(state, slot)) for slot in slots]:
            if reason is None:
                continue
            if slot in state.env and slot not in state.old_env and slot not in state.written_env:
                state.old_env[slot] = state.env[slot]
            state.written_env.add(slot)
            state.env[slot] = ("unknown", reason)

    def forget_in(self, state):
        known = self.forgotten(state.thing_kinds)
        changed = known.fields.keys() - state.written_fields
        if changed:
            for key in [key for key in state.fields if key in changed and key not in state.old_fields]:
                state.old_fields[key] = state.fields[key]
            state.written_fields |= changed
        known.set_unknown("field", known.fields, state.fields, state.thing_kinds)
        known.set_unknown("mark", known.marks, state.adjs, state.thing_kinds)
        if self.slots or self.removes:
            self.forget_variables(state)
        if state.grounded_evidence:
            for tid in known.grounded:
                self.verifier._forget_grounded_evidence(state, tid)
        if state.known_judges:
            for tid in (None,) if self.removes else known.judged:
                self.verifier._evict_thing_judges(state, tid)


class VerbReach:
    """What carrying out a verb may change, with all that its changes may set off."""

    def __init__(self, verifier, proc):
        from .prover import _keys

        keys = tuple(dict.fromkeys(_keys(verifier.compiler.with_reactions(proc.effects).changes)))
        self.proc = proc
        self.slots = {key[1].slot for key in keys if key[0] == "var"}
        self.fields = {key[2] for key in keys if key[0] == "field"}
        self.marks = {verifier._resolve_adj_name(key[1], key[2]) for key in keys if key[0] == "mark"}
        self.kinds = dict.fromkeys(key[1] for key in keys if key[0] in ("field", "mark"))
        self.kind_fields = {(key[1], key[2]) for key in keys if key[0] == "field"}
        self.things = tuple(key[1] for key in keys if key[0] == "things")
        self.library = any(key[0] in ("library", "contract") for key in keys)
        self.beliefs = bool(self.things) or self.library or any(key[0] == "beliefs" for key in keys)
        self.is_global = any(key[0] in ("var", "things", "file", "library", "contract") for key in keys)
        self.removed = None
        if self.things and verifier._proc_removes(proc):
            reason = f'"{proc.verb}" creates or removes things'
            self.removed = Run(verifier, tuple((("things", kind), reason) for kind in self.things))


class ReactionReach:
    def __init__(self, verifier):
        self.verifier = verifier
        self.runs = {}
        self.verbs = {}

    def of_verb(self, proc):
        if id(proc) not in self.verbs:
            self.verbs[id(proc)] = VerbReach(self.verifier, proc)
        return self.verbs[id(proc)]

    def forget(self, state, kind_key, is_global):
        scope = (kind_key, bool(is_global), self.verifier.in_top_level)
        if scope not in self.runs:
            changes = [change for change in self.verifier._reaction_changes(kind_key, is_global) if change[0][0] != "file"]
            self.runs[scope] = tuple(
                (alone, tuple(run) if alone else Run(self.verifier, tuple(run)))
                for alone, run in groupby(changes, lambda change: change[0][0] == "library"))
        for alone, run in self.runs[scope]:
            if alone:
                for key, reason in run:
                    self.verifier._mark_unknown_effect(state, key, reason)
            else:
                run.forget_in(state)
