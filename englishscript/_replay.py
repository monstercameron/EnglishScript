"""Replaying recorded calls of a rewritable verb before a revision is installed."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
import hashlib
import json
import sys
import textwrap

from .lexer import EnglishError


SHOWN_CASES = 20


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
                        trace.append((arguments, ops, answers[-1]))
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
    _, ops, answer = case
    gives = None if spec.answers is None else _plain(answer)
    return (tuple(sorted((_change_key(op) for op in ops), key=repr)), gives)


def _case_side(spec, case):
    _, ops, answer = case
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

    waiting = [param.type for param in shape.params] + [target[1] for target in shape.changes_only or ()]
    found = []
    while waiting:
        name = base(waiting.pop())
        if name in c.kinds and name not in found:
            found.append(name)
            waiting.extend(c.kinds[name].fields.values())
    return found


def compile_block(c, s, name, verb, source):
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
                c.needs_block(row, False)
                text = child.text.strip()
                if " ".join(token.low for token in row.toks[:-1]) == "no promise is broken":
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
    if not hasattr(c, "_replay_targets"):
        c._replay_targets, c._replay_specs = {}, []
    c._replay_targets.setdefault(verb, line)
    spec = Acceptance(name, verb, source, count, tuple(measures), tuple(conditions), answers,
                      frozenset(target[1] for target in changes), line,
                      given_types={param.name: param.type for param in shape.params}, gives_type=shape.return_type)
    c._replay_specs.append(spec)
    return spec


def _fill(compiler):
    from ._live_upgrades import normalize_candidate_source, slot_id_for_target

    for spec in compiler._replay_specs:
        for kind_name, kind in compiler.kinds.items():
            spec.field_types.update({(kind_name, name): type_ for name, type_ in kind.fields.items()})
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
        raise EnglishError("A program that waits or does things at once cannot replay calls yet.", line,
                           stage="compile", teach="strands")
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
