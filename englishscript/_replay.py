"""Replaying recorded calls of a rewritable verb before a revision is installed."""
from __future__ import annotations

from dataclasses import dataclass
import json
import sys
import textwrap

from .lexer import EnglishError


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


def _difference(world, prior, adds, excluded):
    ops, state = [], dict(prior)
    present = _membership(world)
    for thing in {*prior, *present}:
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

    def added(self, key, amount):
        if self.paused or isinstance(key[0], str):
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
            state = {thing: _state(thing, tuple(keys), self.excluded) for thing, keys in _membership(world).items()}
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


def _replay(world, env, spec, calls, start, invoke, finish):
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
                try:
                    answers.append(invoke(world, arguments))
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


def decide(world, env, spec):
    """Replay the calls with the version in use and with the revision. Nothing is changed."""
    from ._revision import revision_slots_are_intact
    from .runtime import fmt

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
    report = {
        "revision": spec.revision, "verb": spec.verb, "line": spec.line.number, "accepted": False,
        "calls_asked": spec.count, "calls_replayed": total - start, "measures": [], "conditions": [], "problems": [],
    }
    if not total:
        report["problems"].append("there is no recorded call to replay")
        return report

    candidate = _candidate_invoke(world, spec)
    slot = world.revisions[spec.verb]
    current = slot.revisions[slot.active_rev]["invoke"]

    try:
        old, old_answers = _replay(world, env, spec, calls, start, current,
                                   lambda scope, answers: (_measure(spec, scope), answers))
    except _Broken as broken:
        report["problems"].append(f"with the version in use, {broken}")
        return report

    def judge(scope, answers):
        new = _measure(spec, scope)
        for (name, _, _), value in zip(spec.measures, old):
            scope.vars["old " + name] = value
        if spec.answers is not None:
            scope.vars["old " + spec.answers] = old_answers
        return new, [bool(holds(scope)) for _, holds in spec.conditions]

    try:
        new, held = _replay(world, env, spec, calls, start, candidate, judge)
    except _Broken as broken:
        report["problems"].append(f"with the revision, {broken}")
        return report

    report["measures"] = [{"name": name, "old": fmt(before, type_), "new": fmt(after, type_)}
                          for (name, _, type_), before, after in zip(spec.measures, old, new)]
    report["conditions"] = [{"sentence": text, "holds": holds} for (text, _), holds in zip(spec.conditions, held)]
    report["accepted"] = all(held)
    return report


def rejection(report):
    reasons = [*report["problems"],
               *(f'this did not hold: "{item["sentence"]}"' for item in report["conditions"] if not item["holds"])]
    text = f'Revision "{report["revision"]}" was not accepted: ' + "; ".join(reasons)
    return text if text.endswith((".", '."')) else text + "."


def format_reports(reports):
    lines = []
    for report in reports:
        lines.append(f'Line {report["line"]}: revision "{report["revision"]}" for "{report["verb"]}"')
        lines.append(f'  Replayed {report["calls_replayed"]} of the last {report["calls_asked"]} calls.')
        for item in report["measures"]:
            lines.append(f'  {item["name"]}: {item["old"]} -> {item["new"]}')
        for item in report["conditions"]:
            lines.append(f'  {"holds" if item["holds"] else "fails"}: {item["sentence"]}')
        for problem in report["problems"]:
            lines.append(f"  problem: {problem}")
        lines.append("  Accepted and installed." if report["accepted"] else "  Refused; the version in use stays.")
    return "\n".join(lines)


def report_program(program, filename, *, as_json=False, seed=None, cli_args=()):
    """--replay: run with nothing shown, asked or written, and report each replay. 1 if any was refused or none ran."""
    seen, problem = [], None
    try:
        program.run(out=lambda text: None, err=lambda text: None, ask=lambda question: None, testing=True,
                    simulated=True, seed=seed, cli_args=cli_args, reports=seen)
    except EnglishError as error:
        problem = error
    if as_json:
        payload = {"replays": seen}
        if problem is not None:
            payload["stopped"] = problem.message
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        if seen:
            print(format_reports(seen))
        elif problem is None:
            print('No "Install ... only when, replaying ..." sentence was reached.')
        if problem is not None:
            print(problem.render(filename), file=sys.stderr)
    return 0 if seen and problem is None and all(report["accepted"] for report in seen) else 1


def _excluded_fields(compiler):
    found = set()
    for name, kind in compiler.kinds.items():
        for field in (*compiler.forgettable_fields(name), *compiler.expiring_fields(name)):
            found.add((name, field))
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
        c_names = c.scope.names
        c.scope, c.line = saved_scope, saved_line
    read_old = answers is not None and "old " + answers in c_names and c_names["old " + answers].reads
    if answers is not None and (binding.reads or read_old):
        for param in shape.params:
            shape.disclosed_roles.add(param.name)
            shape.disclosed_role_info.setdefault(param.name, ("a replay report that shows the answers", line))
    _reject_external_effects(block.effects, line)
    if asks_a_model(block):
        s.fail("A replay cannot ask a model or a judge.", teach="counterfactual")
    if not conditions and not seen_promise:
        s.fail('Say what must be true, such as "No promise is broken." or '
               '"The late count is less than the old late count."', teach="sentence_form")
    if not hasattr(c, "_replay_targets"):
        c._replay_targets = {}
    c._replay_targets.setdefault(verb, line)
    return Acceptance(name, verb, source, count, tuple(measures), tuple(conditions), answers,
                      frozenset(target[1] for target in changes), line)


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
