"""Replaying recorded calls of a rewritable verb before a revision is installed."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import json
import sys
import textwrap

from .lexer import EnglishError


SHOWN_CASES = 20
MOST_REVISIONS = 20
BEST_HEAD = '"Install the best revision of <verb> only when, replaying the last N calls:"'


@dataclass(frozen=True)
class Choice:
    limit: int = MOST_REVISIONS
    free: frozenset = frozenset()
    free_answers: bool = False
    preferences: tuple = ()
    reviewed: str | None = None
    policy: tuple = ()


class Reports(list):
    def __init__(self, compare=False):
        super().__init__()
        self.compare = compare


@dataclass(frozen=True)
class Acceptance:
    revision: str
    verb: str
    source: str
    count: int
    measures: tuple
    conditions: tuple
    answers: str | None
    changeable: frozenset
    line: object
    given_types: dict = field(default_factory=dict)
    field_types: dict = field(default_factory=dict)
    candidates: list = field(default_factory=list)
    gives_type: str | None = None
    choice: Choice | None = None


def _state(thing, keys, excluded):
    fields = {name: value for name, value in thing.fields.items() if (thing.kind, name) not in excluded}
    return (fields, frozenset(thing.marks), thing.removed, keys)


def _membership(world):
    found = {}
    for key, items in world.things.items():
        for thing in items:
            found.setdefault(thing, []).append(key)
    return found


def _same(old, new):
    return old is new or (type(old) is type(new) and old == new)


def _present(world, excluded):
    return {thing: _state(thing, tuple(keys), excluded) for thing, keys in _membership(world).items()}


def _difference(world, prior, adds, excluded):
    ops, state = [], dict(prior)
    present = _membership(world)
    for thing in dict.fromkeys((*prior, *present)):
        before = prior.get(thing)
        keys = tuple(present.get(thing, ()))
        if not keys:
            if before is not None and before[3]:
                ops.append(("gone", thing))
                state[thing] = (before[0], before[1], True, ())
            continue
        now = _state(thing, keys, excluded)
        if before is None or not before[3]:
            ops.append(("new", thing, now))
            state[thing] = now
            continue
        changed = False
        for name, value in now[0].items():
            old = before[0].get(name)
            if name in before[0] and _same(old, value):
                continue
            changed = True
            amount = adds.get((thing, name))
            try:
                added = amount is not None and value - old == amount
            except TypeError:
                added = False
            ops.append(("field", thing, name, "add" if added else "set", amount if added else value))
        if now[1] != before[1]:
            changed = True
            ops.append(("marks", thing, now[1] - before[1], before[1] - now[1]))
        if changed:
            state[thing] = now
    ops.sort(key=lambda op: (op[1].serial, op[0] != "new"))
    return tuple(ops), state


class _Calls:
    def __init__(self):
        self.base = None
        self.last = None
        self.records = []
        self.adds = {}
        self.steps = frozenset()
        self.undone_step = None


class ReplayLog:
    def __init__(self, targets, excluded):
        self.calls = {target: _Calls() for target in targets}
        self.excluded = excluded
        self.paused = 0
        self.inside = 0
        self.collecting = None

    def added(self, key, amount):
        if isinstance(key[0], str):
            return
        if self.collecting is not None:
            self.collecting[key] = self.collecting.get(key, 0) + amount
        if self.paused:
            return
        for calls in self.calls.values():
            if calls.base is not None:
                calls.adds[key] = calls.adds.get(key, 0) + amount

    def mark(self):
        return tuple((calls, len(calls.records), calls.base, calls.last, dict(calls.adds), calls.steps,
                      calls.undone_step) for calls in self.calls.values())

    def back(self, mark):
        for calls, length, base, last, adds, steps, undone_step in mark:
            del calls.records[length:]
            calls.base, calls.last, calls.adds = base, last, dict(adds)
            calls.steps, calls.undone_step = steps, undone_step

    def undone(self, name):
        for calls in self.calls.values():
            if name in calls.steps:
                calls.undone_step = name

    def record(self, world, slot_id, arguments, call):
        calls = self.calls.get(slot_id)
        if calls is None or self.paused or self.inside:
            self.inside += 1
            try:
                return call()
            finally:
                self.inside -= 1
        if calls.base is None:
            state = _present(world, self.excluded)
            base = ({key: tuple(items) for key, items in world.things.items()}, state)
            outside = ()
        else:
            base = calls.base
            outside, state = _difference(world, calls.last, calls.adds, self.excluded)
        self.inside += 1
        try:
            result = call()
        finally:
            self.inside -= 1
        inside, after = _difference(world, state, {}, self.excluded)
        calls.base, calls.last, calls.adds = base, after, {}
        calls.records.append((outside, dict(arguments), inside))
        step = getattr(world, "undo_active", None)
        if step is not None:
            calls.steps = calls.steps | {step.name}
        return result


def _insert(items, thing):
    at = len(items)
    while at and items[at - 1].serial > thing.serial:
        at -= 1
    items.insert(at, thing)


def _apply(ops, table):
    touched = []
    for op in ops:
        kind, thing = op[0], op[1]
        if kind == "new":
            fields, marks, removed, keys = op[2]
            thing.fields.update(fields)
            thing.marks, thing.removed = set(marks), removed
            for key in keys:
                items = table.setdefault(key, [])
                if thing not in items:
                    _insert(items, thing)
        elif kind == "gone":
            thing.removed = True
            for items in table.values():
                if thing in items:
                    items.remove(thing)
            continue
        elif kind == "field":
            name, how, value = op[2], op[3], op[4]
            thing.fields[name] = thing.fields[name] + value if how == "add" else value
        else:
            thing.marks = (set(thing.marks) | op[2]) - op[3]
        touched.append(thing)
    return touched


def _rewind(world, calls, start):
    things, state = calls.base
    table = {key: list(items) for key, items in things.items()}
    for thing, (fields, marks, removed, _) in state.items():
        thing.fields.update(fields)
        thing.marks, thing.removed = set(marks), removed
    for outside, _, inside in calls.records[:start]:
        _apply(outside, table)
        _apply(inside, table)
    world.things = table
    world.indexes = {}
    return table


def _known(calls):
    things = dict.fromkeys(calls.base[1])
    for outside, _, inside in calls.records:
        for op in (*outside, *inside):
            things.setdefault(op[1])
    return tuple(things)


class _Broken(Exception):
    pass


def _replay(world, env, spec, calls, start, invoke, finish, trace=None):
    from ._counterfactual_syntax import dry_run
    from ._revision import REVISION_STEP_FUEL, _RevisionRuntimeFailure, _sanitize_rule_reason
    from .runtime import Env

    log = world.replay_log
    trailing, _ = _difference(world, calls.last, calls.adds, log.excluded)
    records = calls.records[start:]
    total = len(records)

    def keep_rules(ops, table, when):
        touched = dict.fromkeys(thing for thing in _apply(ops, table) if thing.kind in spec.changeable)
        world.indexes = {}
        try:
            world._check_rules([(thing, {}, set(), False) for thing in touched])
        except EnglishError as error:
            raise _Broken(f"what the program changed {when} {_sanitize_rule_reason(error)[0]}") from None

    fuel = world.revision_fuel
    log.paused += 1
    world.replaying += 1
    try:
        with dry_run(world, env, extra_things=_known(calls)):
            table = _rewind(world, calls, start)
            answers = []
            for number, (outside, arguments, _) in enumerate(records, 1):
                keep_rules(outside, table, f"before call {number} of {total}")
                world.revision_fuel = REVISION_STEP_FUEL
                if trace is not None:
                    before = _present(world, log.excluded)
                    log.collecting = {}
                try:
                    answers.append(invoke(world, arguments))
                    if trace is not None:
                        ops, _ = _difference(world, before, log.collecting, log.excluded)
                        left, _ = _difference(world, before, {}, log.excluded)
                        trace.append((arguments, ops, answers[-1], left))
                except _RevisionRuntimeFailure as failure:
                    raise _Broken(f"call {number} of {total} {failure.detail}") from None
                except EnglishError as error:
                    if error.teach == "promise_precondition":
                        raise _Broken(f"call {number} of {total} was no longer allowed: {error.message}") from None
                    raise _Broken(f"call {number} of {total} {_sanitize_rule_reason(error)[0]}") from None
            keep_rules(trailing, table, "after the last call")
            scope = Env(env)
            if spec.answers is not None:
                scope.vars[spec.answers] = tuple(answers)
            return finish(scope, tuple(answers))
    finally:
        log.collecting = None
        world.revision_fuel = fuel
        world.replaying -= 1
        log.paused -= 1


def _candidate_invoke(world, spec):
    from ._revision import _prelude_for_world_slot, _runner_for, _verify_revision_candidate

    slot = world.revisions[spec.verb]
    source = textwrap.dedent(spec.source).strip()
    fallback = next(iter(slot.revisions.values()))["type_prelude"]
    prelude = _prelude_for_world_slot(world, spec.verb, source, fallback)
    implementation, error = _verify_revision_candidate(slot, source, type_prelude=prelude)
    if error is not None or implementation is None:
        raise EnglishError(str(error or "The revision could not be proved."), spec.line, stage="run",
                           recoverable=True, teach="promise_broken")
    return _runner_for(slot.sealed_contract, implementation, prelude,
                       live_helper_ids=frozenset(world.revisions) - {spec.verb})


def _measure(spec, scope):
    values = []
    for name, value_fn, _ in spec.measures:
        value = value_fn(scope)
        scope.vars[name] = value
        values.append(value)
    return values


@dataclass
class _Run:
    values: list = field(default_factory=list)
    answers: tuple = ()
    held: list = field(default_factory=list)
    final: dict | None = None
    cases: list | None = None
    problem: str | None = None


def _plain(value):
    from .runtime import Thing

    if isinstance(value, Thing):
        return ("thing", value.serial)
    if isinstance(value, (tuple, list)):
        return tuple(_plain(item) for item in value)
    return value


def _said(value, type_):
    from .runtime import Thing, said

    if isinstance(value, Thing):
        return value.name
    return said(value, type_ or "")


def _final(world, excluded):
    return {thing.serial: (thing.kind, thing.name, dict(thing.fields), frozenset(thing.marks))
            for thing in _membership(world)}


def _attempt(world, env, spec, calls, start, invoke, old, detailed):
    trace = [] if detailed else None

    def finish(scope, answers):
        values = _measure(spec, scope)
        held = []
        if old is not None:
            for (name, _, _), value in zip(spec.measures, old.values):
                scope.vars["old " + name] = value
            if spec.answers is not None:
                scope.vars["old " + spec.answers] = old.answers
            held = [bool(holds(scope)) for _, holds in spec.conditions]
        final = _final(world, world.replay_log.excluded) if detailed else None
        return values, answers, held, final

    try:
        values, answers, held, final = _replay(world, env, spec, calls, start, invoke, finish, trace)
    except _Broken as broken:
        return _Run(cases=trace, problem=str(broken))
    return _Run(values, answers, held, final, trace)


def _change_key(op):
    kind, thing = op[0], op[1]
    if kind == "new":
        fields, marks, *_ = op[2]
        return (thing.serial, kind, thing.kind, thing.name,
                tuple((name, _plain(value)) for name, value in fields.items()), tuple(sorted(marks)))
    if kind == "field":
        return (thing.serial, kind, op[2], op[3], _plain(op[4]))
    if kind == "marks":
        return (thing.serial, kind, tuple(sorted(op[2])), tuple(sorted(op[3])))
    return (thing.serial, kind)


def _change_text(spec, op):
    kind, thing = op[0], op[1]
    if kind == "new":
        return f"a new {thing.kind} called {thing.name} is made"
    if kind == "gone":
        return f"{thing.name} is removed"
    if kind == "marks":
        parts = [f"{thing.name} becomes {mark}" for mark in sorted(op[2])]
        parts += [f"{thing.name} stops being {mark}" for mark in sorted(op[3])]
        return " and ".join(parts)
    name, how, value = op[2], op[3], op[4]
    type_ = spec.field_types.get((thing.kind, name))
    if how == "add":
        way = "goes down" if value < 0 else "goes up"
        return f"{thing.name}'s {name} {way} by {_said(abs(value), type_)}"
    return f"{thing.name}'s {name} becomes {_said(value, type_)}"


def _case_key(spec, case):
    _, _, answer, left = case
    gives = None if spec.answers is None else _plain(answer)
    return (tuple(sorted((_change_key(op) for op in left), key=repr)), gives)


def _case_side(spec, case):
    _, ops, answer, _ = case
    side = {"changes": [_change_text(spec, op) for op in ops]}
    if spec.answers is not None:
        side["gives"] = _said(answer, spec.gives_type)
    return side


def _changed_cases(spec, current, other):
    found = []
    for number, (before, after) in enumerate(zip(current.cases, other.cases), 1):
        if _case_key(spec, before) == _case_key(spec, after):
            continue
        given = {name: _said(value, spec.given_types.get(name)) for name, value in after[0].items()}
        found.append({"call": number, "given": given, "current": _case_side(spec, before),
                      "revision": _case_side(spec, after)})
    return found


def _changed_things(spec, current, other):
    found = []
    for serial in sorted({*current.final, *other.final}):
        before, after = current.final.get(serial), other.final.get(serial)
        if before is None:
            found.append(f"{after[1]} is made only with the revision")
            continue
        if after is None:
            found.append(f"{before[1]} is there only with the version in use")
            continue
        kind, name, fields, marks = before
        if (kind, name) != after[:2]:
            found.append(f"{name} with the version in use is {after[1]} with the revision")
            continue
        for field_name, value in fields.items():
            theirs = after[2].get(field_name)
            if _plain(theirs) == _plain(value):
                continue
            type_ = spec.field_types.get((kind, field_name))
            found.append(f"{name}'s {field_name} is {_said(theirs, type_)} instead of {_said(value, type_)}")
        found += [f"{name} is {mark} only with the revision" for mark in sorted(after[3] - marks)]
        found += [f"{name} is {mark} only with the version in use" for mark in sorted(marks - after[3])]
    return found


def _weigh(spec, current, other):
    report = {"completed": other.problem is None, "accepted": False, "measures": [], "conditions": [],
              "problems": [] if other.problem is None else [f"with the revision, {other.problem}"]}
    if other.cases is not None:
        report["calls_completed"] = len(other.cases)
        report["cases"] = _changed_cases(spec, current, other)
        report["cases_changed"] = len(report["cases"])
    if other.problem is not None:
        return report
    report["measures"] = [{"name": name, "old": _said(before, type_), "new": _said(after, type_)}
                          for (name, _, type_), before, after in zip(spec.measures, current.values, other.values)]
    report["conditions"] = [{"sentence": text, "holds": holds}
                            for (text, _), holds in zip(spec.conditions, other.held)]
    report["accepted"] = all(other.held)
    if other.final is not None:
        report["things"] = _changed_things(spec, current, other)
    return report


def _opened(world, spec):
    from ._revision import revision_slots_are_intact

    refuse = None
    if world.hold is not None:
        refuse = "A revision cannot be changed while a transaction is held."
    elif getattr(world, "reacting", 0):
        refuse = "A revision cannot be installed while a reaction is running."
    elif spec.verb in world.pending_swaps or not revision_slots_are_intact(world):
        refuse = "The sealed revision slots are not ready for a replay."
    elif spec.verb in (getattr(world, "_checked_rules_evidence", None) or {}):
        refuse = "Calls answered by a checked rule cannot be replayed yet."
    elif world.replay_log.calls[spec.verb].undone_step is not None:
        step = world.replay_log.calls[spec.verb].undone_step
        refuse = f'The step called "{step}" made a call of "{spec.verb}" and was undone, so the calls cannot be replayed.'
    if refuse:
        raise EnglishError(refuse, spec.line, stage="run", recoverable=True, teach="promise_broken")

    calls = world.replay_log.calls[spec.verb]
    total = len(calls.records) if calls.base is not None else 0
    start = max(0, total - spec.count)
    header = {"verb": spec.verb, "line": spec.line.number, "calls_asked": spec.count,
              "calls_replayed": total - start}
    slot = world.revisions[spec.verb]
    return calls, start, header, slot.revisions[slot.active_rev]["invoke"], total


def decide(world, env, spec):
    """Replay the calls with the version in use and with the revision. Nothing is changed."""
    calls, start, header, current, total = _opened(world, spec)
    report = {"revision": spec.revision, **header, "accepted": False, "measures": [], "conditions": [],
              "problems": []}
    if not total:
        report["problems"].append("there is no recorded call to replay")
        return report

    candidate = _candidate_invoke(world, spec)
    detailed = isinstance(world.replay_reports, Reports)
    base = _attempt(world, env, spec, calls, start, current, None, detailed)
    if base.problem is not None:
        report["problems"].append(f"with the version in use, {base.problem}")
        return report
    report.update(_weigh(spec, base, _attempt(world, env, spec, calls, start, candidate, base, detailed)))
    return report


def _signature(spec, run):
    final = None if run.final is None else {
        serial: (kind, name, {key: _plain(value) for key, value in fields.items()}, marks)
        for serial, (kind, name, fields, marks) in run.final.items()}
    return (run.problem, _plain(run.values), _plain(run.answers), [_case_key(spec, case) for case in run.cases],
            final)


def compare(world, env, spec):
    """Replay the same calls with every declared revision. Nothing is installed."""
    calls, start, header, current, total = _opened(world, spec)
    report = {**header, "named": spec.revision, "completed": False, "current": [], "candidates": [],
              "problems": []}
    if not total:
        report["problems"].append("there is no recorded call to replay")
        return report

    live = _present(world, world.replay_log.excluded)
    versions = [(None, None, current)]
    for name, source, line in spec.candidates:
        entry = {"revision": name, "declared_line": line}
        try:
            invoke = _candidate_invoke(world, replace(spec, revision=name, source=source))
        except EnglishError as error:
            entry.update(completed=False, accepted=False, measures=[], conditions=[], calls_completed=0,
                         problems=[f"the revision could not be checked: {error.message}"])
            invoke = None
        versions.append((entry, name, invoke))

    base = _attempt(world, env, spec, calls, start, current, None, True)
    if base.problem is not None:
        report["problems"].append(f"with the version in use, {base.problem}")
        return report
    report["current"] = [{"name": name, "value": _said(value, type_)}
                         for (name, _, type_), value in zip(spec.measures, base.values)]
    runs = {}
    for entry, name, invoke in versions[1:]:
        if invoke is not None:
            runs[name] = _attempt(world, env, spec, calls, start, invoke, base, True)

    stable = True
    for entry, name, invoke in reversed(versions):
        if invoke is None:
            continue
        first = base if entry is None else runs[name]
        again = _attempt(world, env, spec, calls, start, invoke, None if entry is None else base, True)
        stable = stable and _signature(spec, first) == _signature(spec, again)

    for entry, name, invoke in versions[1:]:
        if invoke is not None:
            entry.update(_weigh(spec, base, runs[name]))
        report["candidates"].append(entry)
    report["same_in_either_order"] = stable
    report["live_state_unchanged"] = not _difference(world, live, {}, world.replay_log.excluded)[0]
    report["completed"] = (stable and report["live_state_unchanged"]
                           and all(entry["completed"] for entry in report["candidates"]))
    return report


def _sha(text):
    return hashlib.sha256(textwrap.dedent(text).strip().encode("utf-8")).hexdigest()


def _kept(spec, thing_kind, fields):
    return {name: _plain(value) for name, value in fields.items() if (thing_kind, name) not in spec.choice.free}


def _not_allowed(spec, current, other):
    """What the revision does differently that no "may differ" sentence allows."""
    found = []
    for number, (before, after) in enumerate(zip(current.cases, other.cases), 1):
        sides = []
        for _, _, answer, left in (before, after):
            changes = []
            for op in left:
                if op[0] == "field" and (op[1].kind, op[2]) in spec.choice.free:
                    continue
                if op[0] == "new":
                    fields, marks, *_ = op[2]
                    changes.append((op[1].serial, "new", op[1].kind, op[1].name,
                                    tuple(_kept(spec, op[1].kind, fields).items()), tuple(sorted(marks))))
                else:
                    changes.append(_change_key(op))
            gives = None if spec.answers is None or spec.choice.free_answers else _plain(answer)
            sides.append((sorted(changes, key=repr), gives))
        if sides[0] != sides[1]:
            found.append(f"call {number} changes or gives something that may not differ")
    ends = []
    for run in (current, other):
        ends.append({serial: (kind, name, _kept(spec, kind, fields), marks)
                     for serial, (kind, name, fields, marks) in run.final.items()})
    if ends[0] != ends[1]:
        found.append("what is left at the end is not the same")
    return found


def choose(world, env, spec):
    """Replay the calls with each revision considered and rank those that qualify. Nothing is changed."""
    calls, start, header, current, total = _opened(world, spec)
    choice = spec.choice
    considered, left = spec.candidates[:choice.limit], spec.candidates[choice.limit:]
    report = {**header, "choose": True, "completed": False, "accepted": False, "limit": choice.limit,
              "not_considered": [name for name, _, _ in left], "current": [], "candidates": [], "winner": None,
              "tied": [], "review": None, "problems": []}
    if not total:
        report["problems"].append("there is no recorded call to replay")
        return report
    if (choice.free or choice.free_answers) and (world.reactions or world.keepers or world.settlers):
        report["problems"].append('nothing may be allowed to differ while "Whenever" or "Keep" sentences are in '
                                  "force, because a replay does not run them again")
        return report
    base = _attempt(world, env, spec, calls, start, current, None, True)
    if base.problem is not None:
        report["problems"].append(f"with the version in use, {base.problem}")
        return report
    report["current"] = [{"name": name, "value": _said(value, type_)}
                         for (name, _, type_), value in zip(spec.measures, base.values)]
    names = [name for name, _, _ in spec.measures]

    def score(run):
        return tuple(sign * run.values[names.index(name)] for name, sign in choice.preferences)

    scores = {}
    for name, source, line in considered:
        entry = {"revision": name, "declared_line": line, "source_sha256": _sha(source), "completed": False,
                 "qualified": False, "measures": [], "conditions": [], "problems": []}
        report["candidates"].append(entry)
        try:
            invoke = _candidate_invoke(world, replace(spec, revision=name, source=source))
        except EnglishError as error:
            entry["problems"].append(f"the revision could not be checked: {error.message}")
            continue
        run = _attempt(world, env, spec, calls, start, invoke, base, True)
        weighed = _weigh(spec, base, run)
        held = weighed.pop("accepted")
        entry.update(weighed)
        if run.problem is not None:
            continue
        entry["problems"] = _not_allowed(spec, base, run)
        entry["qualified"] = held and not entry["problems"]
        if entry["qualified"]:
            scores[name] = score(run)

    better = {name: found for name, found in scores.items() if found < score(base)}
    if better:
        best = min(better.values())
        winners = [name for name, found in better.items() if found == best]
        if len(winners) == 1:
            report["winner"] = winners[0]
        else:
            report["tied"] = winners
    report["completed"] = True
    evidence = {
        "verb": spec.verb, "calls": spec.count, "policy": choice.policy,
        "in_use": _sha(world.revisions[spec.verb].revisions[world.revisions[spec.verb].active_rev]
                       ["implementation"].source),
        "current": report["current"],
        "workload": [({name: _said(value, spec.given_types.get(name)) for name, value in case[0].items()},
                      _case_side(spec, case)) for case in base.cases],
        "candidates": [{key: value for key, value in entry.items() if key != "declared_line"}
                       for entry in report["candidates"]],
        "not_considered": [(name, _sha(source)) for name, source, _ in left],
    }
    encoded = json.dumps(evidence, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    report["review"] = hashlib.sha256(encoded.encode("utf-8")).hexdigest()[:16]
    report["accepted"] = report["winner"] is not None and choice.reviewed == report["review"]
    report["reviewed"] = choice.reviewed
    return report


def verdict(report):
    """One sentence saying what the search found and whether anything was installed."""
    if report["problems"]:
        return "Nothing was installed: " + "; ".join(report["problems"]) + "."
    if report["winner"]:
        found = f'"{report["winner"]}" is the best of those considered'
    elif report["tied"]:
        found = " and ".join(f'"{name}"' for name in report["tied"]) + " tie for best, so none is chosen"
    elif any(entry["qualified"] for entry in report["candidates"]):
        found = "no revision considered is better than the version in use, which stays"
    else:
        found = "no revision considered meets the requirements, so the version in use stays"
    if report["not_considered"]:
        count = len(report["not_considered"])
        found += f'; {count} {"revision was" if count == 1 else "revisions were"} not considered'
    if report["accepted"]:
        return f"Installed: {found}, and the review digest matches."
    if report["winner"]:
        missing = ("the review digest written here is out of date" if report["reviewed"] else
                   "no review digest is written")
        return (f'Nothing was installed: {found}, and {missing}. To install it, read the report and then add this '
                f'sentence to the block: The review digest is "{report["review"]}".')
    return f"Nothing was installed: {found}."


def rejection(report):
    reasons = [*report["problems"],
               *(f'this did not hold: "{item["sentence"]}"' for item in report["conditions"] if not item["holds"])]
    text = f'Revision "{report["revision"]}" was not accepted: ' + "; ".join(reasons)
    return text if text.endswith((".", '."')) else text + "."


def _difference_lines(found, indent):
    lines = []
    if found.get("cases_changed") is not None:
        lines.append(f'{indent}{found["cases_changed"]} of {found["calls_completed"]} calls came out differently.')
    for case in found.get("cases", ())[:SHOWN_CASES]:
        given = ", ".join(f"{name} {value}" for name, value in case["given"].items())
        lines.append(f'{indent}  call {case["call"]} ({given}):')
        for label, side in (("in use", case["current"]), ("revision", case["revision"])):
            said = "; ".join(side["changes"]) or "nothing changes"
            if "gives" in side:
                said = f'gives {side["gives"]}' + (f'; {said}' if side["changes"] else "")
            lines.append(f"{indent}    {label}: {said}")
    if len(found.get("cases", ())) > SHOWN_CASES:
        lines.append(f'{indent}  and {len(found["cases"]) - SHOWN_CASES} more, listed by --json')
    lines += [f"{indent}at the end: {text}" for text in found.get("things", ())]
    return lines


def _outcome_lines(found, indent):
    lines = [f'{indent}{item["name"]}: {item["old"]} -> {item["new"]}' for item in found["measures"]]
    lines += [f'{indent}{"holds" if item["holds"] else "fails"}: {item["sentence"]}' for item in found["conditions"]]
    lines += [f"{indent}problem: {problem}" for problem in found["problems"]]
    return lines + _difference_lines(found, indent)


def format_reports(reports):
    lines = []
    for report in reports:
        if report.get("choose"):
            lines.append(f'Line {report["line"]}: the best revision of "{report["verb"]}"')
            lines.append(f'  Replayed {report["calls_replayed"]} of the last {report["calls_asked"]} calls.')
            lines += [f'  version in use, {item["name"]}: {item["value"]}' for item in report["current"]]
            for entry in report["candidates"]:
                lines.append(f'  revision "{entry["revision"]}" (line {entry["declared_line"]})')
                lines += _outcome_lines(entry, "    ")
                lines.append("    Qualifies." if entry["qualified"] else "    Does not qualify.")
            if report["not_considered"]:
                named = ", ".join(f'"{name}"' for name in report["not_considered"])
                lines.append(f'  Not considered (the limit is {report["limit"]}): {named}')
            if report["review"]:
                lines.append(f'  Review digest: {report["review"]}')
            lines.append(f"  {verdict(report)}")
            continue
        if "candidates" not in report:
            lines.append(f'Line {report["line"]}: revision "{report["revision"]}" for "{report["verb"]}"')
            lines.append(f'  Replayed {report["calls_replayed"]} of the last {report["calls_asked"]} calls.')
            lines += _outcome_lines(report, "  ")
            lines.append("  Accepted and installed." if report["accepted"]
                         else "  Refused; the version in use stays.")
            continue
        lines.append(f'Line {report["line"]}: the versions of "{report["verb"]}" compared')
        lines.append(f'  Replayed {report["calls_replayed"]} of the last {report["calls_asked"]} calls.')
        lines += [f'  version in use, {item["name"]}: {item["value"]}' for item in report["current"]]
        lines += [f"  problem: {problem}" for problem in report["problems"]]
        for entry in report["candidates"]:
            lines.append(f'  revision "{entry["revision"]}" (line {entry["declared_line"]})')
            lines += _outcome_lines(entry, "    ")
            lines.append("    Would be accepted." if entry["accepted"] else "    Would be refused.")
        if report.get("same_in_either_order") is False:
            lines.append("  problem: the results changed with the order of the runs")
        if report.get("live_state_unchanged") is False:
            lines.append("  problem: a replay changed the program's own state")
        lines.append("  Nothing was installed.")
    return "\n".join(lines)


def _digest(filename):
    try:
        with open(filename, "rb") as handle:
            return hashlib.sha256(handle.read()).hexdigest()
    except OSError:
        return None


def report_program(program, filename, *, as_json=False, compare=False, seed=None, cli_args=()):
    """--check-revisions and --compare-revisions: run with nothing shown, asked or written, and report each replay."""
    from ._revision import REVISION_STEP_FUEL

    seen, problem = Reports(compare), None
    try:
        program.run(out=lambda text: None, err=lambda text: None, ask=lambda question: None, testing=True,
                    simulated=True, seed=seed, cli_args=cli_args, reports=seen)
    except EnglishError as error:
        problem = error
    if as_json:
        payload = {"format": 1, "mode": "compare" if compare else "replay", "program": filename,
                   "source_sha256": _digest(filename), "seed": 0 if seed is None else seed,
                   "evidence": "empirical", "limits": {"steps_per_call": REVISION_STEP_FUEL}, "replays": list(seen)}
        if problem is not None:
            payload["stopped"] = problem.message
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if seen:
            print(format_reports(seen))
            print("Observed on the recorded calls only; nothing here is proved about other calls.")
        elif problem is None:
            print('No "Install ... only when, replaying ..." sentence was reached.')
        if problem is not None:
            print(problem.render(filename), file=sys.stderr)
    passed = "completed" if compare else "accepted"
    return 0 if seen and problem is None and all(report[passed] for report in seen) else 1


def _excluded_fields(compiler):
    found = set()
    for name, kind in compiler.kinds.items():
        for prop in (*compiler.forgettable_fields(name), *compiler.expiring_fields(name)):
            found.add((name, prop))
    return frozenset(found)


def prepare(world, compiler):
    targets = getattr(compiler, "_replay_targets", None)
    if targets:
        world.replay_log = ReplayLog(targets, _excluded_fields(compiler))


def _head(c, s):
    for word in ("only", "when"):
        s.expect_word(word, teach="sentence_form")
    s.eat_punct(",")
    usage = 'Write: Install <revision> only when, replaying the last 100 calls:'
    for word in ("replaying", "the", "last"):
        s.expect_word(word, hint=usage, teach="sentence_form")
    number = s.next()
    if number.kind != "NUMBER" or number.value.denominator != 1 or number.value < 1:
        s.fail("Say how many calls to replay as a whole number of at least 1.", number, teach="count")
    if not s.eat_word("calls"):
        s.expect_word("call", hint=usage, teach="sentence_form")
    c.needs_block(s, True)
    c.end(s)
    return int(number.value)


def _check_private(c, s, expr):
    if expr.protected or (expr.protected_from or "").startswith("forgettable field "):
        s.fail("A replay cannot measure or decide anything by private information.", teach="privacy")
    if expr.integrity == "opinion":
        s.fail("An opinion cannot decide which version of a verb runs.", teach="evidence")


def _read_kinds(c, shape):
    from .compiler import base

    waiting = [param.type for param in shape.params]
    waiting += [target[1] for target in shape.changes_only or () if target[0] in ("field", "object")]
    found = []
    while waiting:
        name = base(waiting.pop())
        if name in c.kinds and name not in found:
            found.append(name)
            waiting.extend(c.kinds[name].fields.values())
    return found


def _choosing(words, child):
    """Which of the sentences that rank revisions a line of the block is, if it is one."""
    if words[:3] == ["consider", "at", "most"]:
        return "limit"
    if words[-2:] == ["may", "differ"]:
        return "free"
    if words[:4] == ["the", "review", "digest", "is"]:
        return "reviewed"
    if words == ["prefer"] and child.terminator == ":":
        return "prefer"
    return None


def _read_limit(c, row, found):
    for word in ("consider", "at", "most"):
        row.expect_word(word, teach="sentence_form")
    number = row.next()
    if number.kind != "NUMBER" or number.value.denominator != 1 or not 1 <= number.value <= MOST_REVISIONS:
        row.fail(f"Consider a whole number of revisions from 1 to {MOST_REVISIONS}.", number, teach="count")
    if not row.eat_word("revisions"):
        row.expect_word("revision", teach="sentence_form")
    c.end(row)
    found["limit"] = int(number.value)


def _read_free(c, row, found, shape, verb):
    if row.at_words("the", "answers"):
        for word in ("the", "answers", "may", "differ"):
            row.expect_word(word, teach="sentence_form")
        c.end(row)
        if shape.return_type is None:
            row.fail(f'"{verb}" gives nothing back, so there are no answers to differ.', teach="promise_broken")
        found["free_answers"] = True
        return
    targets = c.parse_change_targets(row)
    row.expect_word("may", teach="sentence_form")
    row.expect_word("differ", teach="sentence_form")
    c.end(row)
    for target in targets:
        if target[0] != "field" or target[3] is not None:
            row.fail('Name a property of a whole kind, such as "Each delivery\'s slot may differ."',
                     teach="promise_form")
        _, kind, prop, _ = target
        if not any(changed[0] in ("field", "object") and changed[1] == kind and
                   (changed[0] == "object" or changed[2] == prop) for changed in shape.changes_only or ()):
            row.fail(f'"{verb}" does not say it changes a {c.kinds[kind].word}\'s {prop}, so allowing that to '
                     'differ would not mean anything.', teach="promise_broken")
        for name, each in c.kinds.items():
            above, parent = name, each.parent
            while above != kind and parent is not None:
                above, parent = parent, c.kinds[parent].parent
            if above == kind:
                found["free"].add((name, prop))


def _read_preferences(c, row, child, found, measures):
    row.expect_word("prefer", teach="sentence_form")
    types = {title: type_ for title, _, type_ in measures}
    for item in child.children:
        from .compiler import Sentence

        c.line = item
        each = Sentence(item)
        c.needs_block(each, False)
        usage = 'Write: "The smallest <measure>." or "The largest <measure>."'
        each.expect_word("the", hint=usage, teach="sentence_form")
        way = each.next()
        if way.low not in ("smallest", "largest"):
            each.fail(usage, way, teach="sentence_form")
        words = []
        while not each.at_end():
            words.append(each.next())
        title = " ".join(token.low for token in words)
        c.end(each)
        if title not in types:
            each.fail(f'There is no measure called "{title}". Write "Let the {title or "cost"} be ..." above '
                      '"Prefer:".', teach="unknown")
        if c.base_prim(types[title]) not in ("number", "money", "date", "time"):
            each.fail(f'The {title} has no smallest or largest. Prefer by a number, money or a date.',
                      teach="counterfactual")
        if any(name == title for name, _ in found["preferences"]):
            each.fail(f"The {title} is already preferred by above.", teach="taken")
        found["preferences"].append((title, 1 if way.low == "smallest" else -1))


def compile_block(c, s, name, verb, source, best=False):
    """Read the block of "Install <name> only when, replaying the last N calls:"."""
    from ._counterfactual_syntax import asks_a_model, imagined_block, is_inert_value_type
    from ._horizon import _reject_external_effects
    from .compiler import LIST, Binding, Scope, Sentence

    line = s.line
    proc = c.procs.get(verb)
    shape = (getattr(proc, "shapes", ()) or (proc,))[0]
    count = _head(c, s)
    changes = tuple(shape.changes_only or ())
    for kind in _read_kinds(c, shape):
        if c.expiring_fields(kind):
            s.fail(f'"{verb}" reads {c.kinds[kind].word}s, which have properties that expire, so its past calls '
                   'cannot be replayed.', teach="promise_broken")
    if not changes and shape.return_type is None:
        s.fail(f'Calls of "{verb}" change nothing and give nothing, so there is nothing to compare.',
               teach="promise_broken")
    measures, conditions, seen_promise, earlier = [], [], False, {}
    found = {"free": set(), "free_answers": False, "preferences": []}
    policy, said = [], set()
    saved_scope, saved_line = c.scope, c.line
    c.scope = Scope(saved_scope)
    answers = None
    try:
        with imagined_block(c, "Replaying:", line) as block:
            if shape.return_type is not None:
                if c.scope.find("answers") is not None and any(
                        token.kind == "WORD" and token.low == "answers"
                        for child in line.children for token in child.tokens):
                    s.fail('"the answers" could mean your "answers" or what the replayed calls gave. Rename yours.',
                           teach="ambiguous_name")
                answers = "answers"
                binding = Binding(answers, LIST + shape.return_type, let=True,
                                  integrity=shape.returns_integrity or "unverified")
                binding.protected = bool(shape.returns_protected)
                c.scope.names[answers] = binding
                earlier["old " + answers] = binding
            for child in line.children:
                c.line = child
                row = Sentence(child)
                words = [token.low for token in row.toks[:-1]]
                choosing = _choosing(words, child)
                c.needs_block(row, choosing == "prefer")
                text = child.text.strip()
                if choosing != "reviewed":
                    policy.append(text)
                    policy.extend(item.text.strip() for item in child.children)
                if choosing:
                    if not best:
                        row.fail(f"This sentence ranks revisions, so it belongs under {BEST_HEAD}.",
                                 teach="sentence_form")
                    if choosing != "free" and choosing in said:
                        row.fail("This is already said above.", teach="taken")
                    said.add(choosing)
                    if choosing == "limit":
                        _read_limit(c, row, found)
                    elif choosing == "free":
                        _read_free(c, row, found, shape, verb)
                    elif choosing == "prefer":
                        _read_preferences(c, row, child, found, measures)
                    else:
                        for word in ("the", "review", "digest", "is"):
                            row.expect_word(word, teach="sentence_form")
                        digest = row.next()
                        if digest.kind != "STRING" or not digest.value:
                            row.fail("Give the review digest in quotes, as the report writes it.", digest,
                                     teach="quotes")
                        c.end(row)
                        found["reviewed"] = digest.value
                    continue
                if " ".join(words) == "no promise is broken":
                    seen_promise = True
                    continue
                if row.eat_word("let"):
                    for bound in earlier:
                        c.scope.names.pop(bound, None)
                    row.eat_word("the")
                    words = []
                    while not row.at_end() and not row.at_word("be"):
                        words.append(row.next())
                    if not words or any(token.kind != "WORD" for token in words):
                        row.fail("Give the measure a plain name.", teach="let_form")
                    c.check_new_name(row, words, "a name")
                    title = " ".join(token.low for token in words)
                    c.name_is_new(row, title, words[0], local=True)
                    for taken in (title, "old " + title):
                        if c.scope.find(taken) is not None:
                            row.fail(f'"{taken}" already means something here, so give the measure another name.',
                                     words[0], teach="taken")
                    row.expect_word("be", teach="let_form")
                    value = c.expr(row)
                    c.end(row)
                    _check_private(c, row, value)
                    if not is_inert_value_type(c, value.type):
                        row.fail("A measure has to be a number, money, text, a choice or a list of these, "
                                 "not a thing.", words[0], teach="counterfactual")
                    measures.append((title, value.fn, value.type))
                    c.scope.names[title] = Binding(title, value.type, let=True, integrity=value.integrity)
                    earlier["old " + title] = c.scope.names[title]
                    continue
                for bound, source_binding in earlier.items():
                    if bound not in c.scope.names:
                        c.scope.names[bound] = copy = Binding(bound, source_binding.type, let=True,
                                                             integrity=source_binding.integrity)
                        copy.protected = source_binding.protected
                condition = c.condition(row)
                c.end(row)
                _check_private(c, row, condition)
                conditions.append((text, condition.fn))
    finally:
        c.scope, c.line = saved_scope, saved_line
    for param in shape.params:
        shape.disclosed_roles.add(param.name)
        shape.disclosed_role_info.setdefault(param.name, ("a replay report that shows each call", line))
    _reject_external_effects(block.effects, line)
    if asks_a_model(block):
        s.fail("A replay cannot ask a model or a judge.", teach="counterfactual")
    if not conditions and not seen_promise:
        s.fail('Say what must be true, such as "No promise is broken." or '
               '"The late count is less than the old late count."', teach="sentence_form")
    if best and not found["preferences"]:
        s.fail('Say which revision is best, with "Prefer:" and under it sentences such as "The smallest cost."',
               teach="sentence_form")
    if not hasattr(c, "_replay_targets"):
        c._replay_targets, c._replay_specs = {}, []
    c._replay_targets.setdefault(verb, line)
    spec = Acceptance(name, verb, source, count, tuple(measures), tuple(conditions), answers,
                      frozenset(target[1] for target in changes if target[0] in ("field", "object")), line,
                      given_types={param.name: param.type for param in shape.params}, gives_type=shape.return_type,
                      choice=None if not best else Choice(
                          found.get("limit", MOST_REVISIONS), frozenset(found["free"]), found["free_answers"],
                          tuple(found["preferences"]), found.get("reviewed"), tuple(policy)))
    c._replay_specs.append(spec)
    return spec


def _fill(compiler):
    from ._live_upgrades import normalize_candidate_source, slot_id_for_target

    for spec in compiler._replay_specs:
        for kind_name, kind in compiler.kinds.items():
            spec.field_types.update({(kind_name, name): type_ for name, type_ in kind.fields.items()})
        if spec.choice is not None:
            continue
        for name, candidate in getattr(compiler, "_authored_revisions", {}).items():
            if candidate.source and candidate.target in compiler.procs and \
                    slot_id_for_target(compiler, candidate.target) == spec.verb:
                source = normalize_candidate_source(compiler, candidate.target, candidate.source)
                spec.candidates.append((name, source, candidate.line.number))


def check_compiled(compiler):
    """What can only be seen once the whole program has been read."""
    targets = getattr(compiler, "_replay_targets", None)
    if not targets:
        return
    from ._revision_prelude import helper_prelude_for

    line = next(iter(targets.values()))
    if compiler.timed:
        why = ('A program that crosses to another place ("On the <place>:") waits for it, and a program that waits'
               if getattr(compiler, "location_crossings", None) else "A program that waits or does things at once")
        raise EnglishError(f"{why} cannot replay calls yet.", line, stage="compile", teach="strands")
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", (proc,)):
            if not getattr(shape, "may_be_rewritten", False) or shape.verb in targets:
                continue
            _, helpers, _ = helper_prelude_for(compiler, shape)
            for target in targets:
                if target in helpers:
                    raise EnglishError(
                        f'"{shape.verb}" uses "{target}", so its calls cannot be replayed apart. '
                        f'Replay "{shape.verb}" instead.', targets[target],
                        stage="compile", teach="promise_broken")
    _fill(compiler)
