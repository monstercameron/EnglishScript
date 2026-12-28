"""What a verb does with the verbs it is given, worked out for each call."""

from __future__ import annotations

from copy import copy
from typing import NamedTuple


class GivenVerb(NamedTuple):
    targets: tuple
    binding: object
    opaque: bool


class UnknownPerform(NamedTuple):
    given: GivenVerb
    bounded: bool
    text: str
    type_: str
    line: object


def given_verb(value):
    return GivenVerb(tuple(value.verb_targets or ()), value.verb_binding, bool(value.verb_opaque))


class PassedVerbs:
    def __init__(self):
        self.roles = {}
        self.calls = {}
        self.callees = {}
        self.edges = []
        self.performed = {}
        self.used_outside = {}
        self._own_edges = {}
        self._versions = {}
        self._by_verbs = {}

    def add_role(self, binding):
        self.roles[id(binding)] = binding

    def note_call(self, proc, given, line):
        if getattr(line, "unit", None) is not proc.unit:
            self.used_outside.setdefault(id(proc), line)
        if given:
            self.calls.setdefault((id(proc), id(line)), []).append((proc, line, given))

    def ever_given(self, compiler, owner, binding):
        """Every verb that any call could put in this binding of this verb, once every block has been read."""
        callers = {id(line): caller for caller, _, _, line in compiler.call_edges}
        found, seen, waiting = {}, set(), [(owner, binding)]
        while waiting:
            owner, binding = waiting.pop()
            if (id(owner), id(binding)) in seen:
                continue
            seen.add((id(owner), id(binding)))
            found.update((id(verb), verb) for verb in binding.verb_targets or () if hasattr(verb, "verb"))
            waiting.extend((owner, source) for source in binding.verb_source_bindings)
            if id(binding) not in self.roles:
                continue
            for (callee, _), calls in self.calls.items():
                if callee != id(owner):
                    continue
                for _, line, given in calls:
                    value = given.get(binding.name)
                    if value is None:
                        continue
                    found.update((id(verb), verb) for verb in value.targets if hasattr(verb, "verb"))
                    if value.binding is not None:
                        waiting.append((callers.get(id(line)), value.binding))
        return tuple(found.values())

    def may_run(self, compiler, held, owner, given):
        """The summary of every verb that performing this in `owner` can run, or all those `held` as values where the
        ones that reach it can't be told. Every verb value is made by naming a verb, so it can be no other."""
        callers = {id(line): caller for caller, _, _, line in compiler.call_edges}
        found, seen, waiting = {}, set(), [(owner, given)]
        while waiting:
            owner, value = waiting.pop()
            if value is None or value.opaque or not value.targets and value.binding is None:
                return held
            found.update((verb.summary, True) for verb in value.targets)
            places = [value.binding] if value.binding is not None else []
            while places:
                place = places.pop()
                if (id(owner), id(place)) in seen or getattr(place, "empty", False):
                    continue
                seen.add((id(owner), id(place)))
                is_role = id(place) in self.roles
                if place.verb_opaque or not (is_role or place.verb_targets or place.verb_source_bindings):
                    return held
                found.update((verb.summary, True) for verb in place.verb_targets)
                places.extend(place.verb_source_bindings)
                if is_role:
                    calls = [(line, values) for (callee, _), noted in self.calls.items() if callee == id(owner)
                             for _, line, values in noted]
                    if not calls or owner.summary in held:
                        return held
                    waiting.extend((callers.get(id(line)), values.get(place.name)) for line, values in calls)
        return list(found)

    def settle(self, compiler):
        """Work out every call again now that each verb's block has been read."""
        if self.edges or not self.calls and not any(map(self._filled_later, compiler._all_procs())):
            return self.edges or compiler.call_edges
        for edge in compiler.call_edges:
            self._own_edges.setdefault(id(edge[0]), []).append(edge)
        for caller, callee, tags, line in compiler.call_edges:
            self._add_edge(caller, self.version(callee, line), tags, line)
        for effects in (*(e for _, e in compiler.reaction_effects), *compiler.keeper_effects, *compiler.settled_effects):
            self.called_by(effects)
        in_verbs = {id(line) for _, _, _, line in compiler.call_edges}
        for callee, line in compiler.calls_made:
            if id(line) not in in_verbs:
                self.version(callee, line)
        return self.edges

    def version(self, proc, line, roles=None):
        """This verb as this call uses it: a version for the verbs it is given, or the verb itself when they aren't known."""
        given = {}
        for _, _, values in self.calls.get((id(proc), id(line)), ()):
            for name, value in values.items():
                verbs = self._verbs_of(value, roles or {})
                given[name] = None if verbs is None or given.get(name, ()) is None else (*given.get(name, ()), *verbs)
        given = {name: verbs for name, verbs in given.items() if verbs is not None}
        if not given and not self._filled_later(proc):
            return proc
        key = id(proc), frozenset((name, frozenset(map(id, verbs))) for name, verbs in given.items())
        if key not in self._by_verbs:
            version = self._by_verbs[key] = copy(proc)
            version.version_of = proc
            version.given_verbs = given
            self._versions.setdefault(id(proc), []).append(version)
            self._use_given(proc, version, given)
        return self._by_verbs[key]

    def _filled_later(self, proc):
        """Whether this verb runs one from a list, table or property whose verbs are known now that all is read."""
        return any(self._verbs_of(perform.given, {}) is not None for perform in getattr(proc, "unknown_performs", ()))

    def versions(self, proc=None):
        if proc is not None:
            return self._versions.get(id(proc), ())
        return [version for versions in self._versions.values() for version in versions]

    def ways_run(self, compiler, proc):
        """This verb as each of its calls uses it, and itself where a call gives it a verb that isn't known."""
        versions = self.versions(proc)
        return (*versions, proc) if self._runs_itself(compiler, proc, set()) else tuple(versions)

    def _runs_itself(self, compiler, proc, seen):
        if not self.versions(proc) or id(proc) in self.performed:
            return True
        seen.add(id(proc))
        callers = {id(line): caller for caller, _, _, line in compiler.call_edges}
        for callee, line in compiler.calls_made:
            if callee is proc and self.version(proc, line) is proc:
                caller = callers.get(id(line))
                if caller is None or id(caller) not in seen and self._runs_itself(compiler, caller, seen):
                    return True
        return False

    def performs(self, proc):
        """For each `Perform` of a given verb here: its line, and the verbs it runs or None when they aren't known."""
        given = getattr(proc, "given_verbs", {})
        return [(perform.line, self._verbs_of(perform.given, given)) for perform in getattr(proc, "unknown_performs", ())]

    def called_by(self, effects):
        return [self.version(proc, line) for proc, line in effects.called_procs]

    def calls_from(self, proc):
        if hasattr(proc, "version_of"):
            return self.callees.get(id(proc), ())
        return self.called_by(proc.effects) if proc.effects is not None else ()

    def performed_under(self, proc):
        """The verbs run because they were given to this verb, or to one it uses."""
        seen, waiting, found = set(), [proc], []
        while waiting:
            current = waiting.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if id(current) in self.performed:
                found.append(current)
            waiting.extend(self.callees.get(id(current), ()))
        return found

    def _add_edge(self, caller, callee, tags, line):
        self.edges.append((caller, callee, tags, line))
        self.callees.setdefault(id(caller), []).append(callee)

    def _verbs_of(self, value, roles):
        if value.opaque or not value.targets and value.binding is None:
            return None
        found, seen = list(value.targets), set()
        waiting = [value.binding] if value.binding is not None else []
        while waiting:
            binding = waiting.pop()
            if id(binding) in seen:
                continue
            seen.add(id(binding))
            if id(binding) in self.roles:
                verbs = roles.get(binding.name)
                if verbs is None:
                    return None
                found.extend(verbs)
            elif getattr(binding, "empty", False):
                continue
            elif binding.verb_opaque or not (binding.verb_targets or binding.verb_source_bindings):
                return None
            else:
                found.extend(binding.verb_targets)
                waiting.extend(binding.verb_source_bindings)
        if not all(map(self._effects_known, found)):
            return None
        return tuple({id(verb): verb for verb in found}.values())

    @staticmethod
    def _effects_known(target):
        if not hasattr(target, "verb"):
            return True
        return not (target.effects is None or target.may_be_rewritten or getattr(target, "is_contract_stub", False)
                    or target.unit is not None and target.unit.kind == "library")

    def _use_given(self, proc, version, given):
        for _, callee, tags, line in self._own_edges.get(id(proc), ()):
            self._add_edge(version, self.version(callee, line, given), tags, line)
        version.called_workouts = list(proc.called_workouts)
        unknown = None
        version.all_performs_known = True
        for perform in proc.unknown_performs:
            verbs = self._verbs_of(perform.given, given)
            if verbs is None:
                version.all_performs_known = False
                if not perform.bounded:
                    unknown = unknown or perform
                continue
            for verb in verbs:
                if hasattr(verb, "verb"):
                    self.performed[id(verb)] = verb
                    self._add_edge(version, verb, {}, perform.line)
                else:
                    version.called_workouts.append((verb, perform.line))
        if unknown is not None:
            version.unbounded_perform = unknown.text, unknown.type_, unknown.line
            return
        version.unbounded_perform = None
        version.direct_effects = _without_assumed(proc.direct_effects, proc.sure_effects, proc.assumed_effects)
        version.direct_unmocked_effects = _without_assumed(
            proc.direct_unmocked_effects, proc.sure_unmocked_effects, proc.assumed_effects)
        if "waits" in proc.assumed_effects:
            version.direct_waits = proc.sure_effects.get("waits")


def _without_assumed(effects, sure, assumed):
    return {effect: sure.get(effect, line) for effect, line in effects.items()
            if effect in sure or effect not in assumed}
