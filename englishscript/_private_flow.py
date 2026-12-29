"""What happens only because of a private value is private too: reaction bodies, and whether a "Try:" fails."""

from contextlib import contextmanager
from copy import copy
from dataclasses import fields, is_dataclass, replace
from types import SimpleNamespace

from . import _policy_syntax as policy, _sets_off
from ._reasons import fullest

NOTHING = frozenset()
RANDOM = "\0the random numbers"
MOST_PARTS = 200
MOST_PATHS = 64


@contextmanager
def decided_by(c, values, line_number):
    """Compile a block whose running at all depends on these adjectives or values."""
    chosen = next((value for value in values if value.protected), None)
    names = NOTHING.union(*(value.global_deps or NOTHING for value in values))
    calls = NOTHING.union(*(value.call_deps or NOTHING for value in values))
    if chosen is not None:
        policy.push_pc_protected(c, chosen.protected_from or "a private value", line_number)
    if names or calls:
        c.pc_dep_stack.append((names, NOTHING, calls))
    try:
        yield
    finally:
        if names or calls:
            c.pc_dep_stack.pop()
        if chosen is not None:
            policy.pop_pc_protected(c)


class Attempt:
    """One "Try:". Its key stands among the things the pc depends on, and turns private at the end
    if anything tried can fail because of private data. A sentence read again, as in a loop, keeps its key."""

    def __init__(self, line, effects, what="the Try", question=None):
        self.what = what
        self.question = question
        self.asker = None
        self.outcome = None
        self.pauses = self.is_race = False
        self.key = f"\0try:{what}:{id(getattr(line, 'unit', None))}:{line.number}:{line.indent}"
        self.line = line
        self.tried = effects
        self.tried_calls = []
        self.handler_calls = []
        self.used = []
        self.supposed = []
        self.supposed_calls = []
        self.direct = frozenset()
        self.early = {}
        self.read_private = None
        self.handling = False
        self.handler_fails = False
        self.contained = False

    @property
    def deps(self):
        return frozenset((self.key,)), NOTHING, NOTHING


def init_private_flow(c):
    c.attempts = []
    c.open_tries = []
    c.own_runs = []
    c.own_waits = None
    c.mocks_used = False
    c.bodies = {}
    c.guards = []
    c.work_alongside = []
    c.rules_kept = set()
    c.times_may_be_negative = False
    c.verifiers = {}
    c.failure_excluded = False
    c.may_fail_on_private = False
    c.guarded_uses = []
    c.example_may_fail = False
    c.random_state = SimpleNamespace(reason=None, global_deps=NOTHING, call_deps=NOTHING)


def random_used(c, values=()):
    """A sentence that uses random numbers changes the ones that come after it, so what decides that it runs, and
    what it draws from, can be told from any later draw."""
    state = c.random_state
    private, source, _ = policy.current_pc_protected(c)
    state.reason = fullest((state.reason, source or "a private value" if private else None,
                            *(value.protected_from or value.text for value in map(c.shape_of, values) if value.protected)))
    names, roles, calls = policy.current_pc_deps(c)
    for value in values:
        names, roles, calls = names | value.global_deps, roles | value.role_deps, calls | value.call_deps
    state.global_deps |= names
    state.call_deps |= calls
    c.record_global_write_roles(RANDOM, roles)


def random_in_attempts(c, tainted):
    """Why the random numbers tell of private data: a marked "Try:" uses them through a verb or a reaction."""
    for attempt in c.attempts:
        if attempt.key in tainted:
            calls = attempt.tried_calls + attempt.supposed_calls + attempt.handler_calls
            changes, _ = reached(c, attempt.tried.changes + attempt.supposed, calls)
            if any(key == ("library", "random") for key, _, _ in changes):
                return tainted[attempt.key]
    return None


def related(c, one, other):
    return one == other or c.is_subkind(one, other) or c.is_subkind(other, one)


@contextmanager
def discarded(c):
    """Nothing a "Suppose:" changes lasts, so those changes can't show whether a "Try:" around it failed.
    They still count towards whether it can fail."""
    keys = {attempt.key for attempt in c.attempts}
    around = [(attempt, len(attempt.tried.changes), len(attempt.tried.called_procs))
              for attempt in c.attempts if _open(c, attempt)]
    sinks = len(c.privacy_global_sinks)
    c.try_called_procs_stack.append([])
    try:
        yield
    finally:
        calls = c.try_called_procs_stack.pop()
        for attempt, changes, called in around:
            attempt.supposed += attempt.tried.changes[changes:]
            attempt.supposed_calls += calls + [proc for proc, _ in attempt.tried.called_procs[called:]]
            del attempt.tried.changes[changes:]
            del attempt.tried.called_procs[called:]
        for index in range(sinks, len(c.privacy_global_sinks)):
            kind, line, span, target, gdeps, cdeps = c.privacy_global_sinks[index]
            if kind in ("store", "kept"):
                c.privacy_global_sinks[index] = (kind, line, span, target, gdeps - keys, cdeps)


def note_failable(c, exprs, waiting=None):
    """An operation that can fail on a private value was read inside these "Try:"s."""
    if c.failure_excluded:
        return
    c.timing.may_fail()
    found = fullest(value.protected_from for value in exprs if c.is_value_protected(value))
    if found is None:
        private, found, _ = policy.current_pc_protected(c)
        if not private:
            note_step(c, "may fail", None)
            return
    c.may_fail_on_private = True
    if waiting is None:
        note_step(c, "fail", found or "a private value")
    else:
        note_step(c, "wait", (waiting, found or "a private value"))
    for owner in _definitions(c):
        owner.fails_on_private = (found or "a private value", on_line(c.line))
    for attempt in c.attempts:
        if _open(c, attempt):
            attempt.read_private = (found or "a private value", on_line(c.line))
        if attempt.handling:
            attempt.handler_fails = True


def _definitions(c):
    """What is being defined here: a verb, a worked-out value, or the effects of a definition or a reaction."""
    return [owner for owner in (c.workout, c.verb, c.current_reaction_effects) if owner is not None]


def _open(c, attempt):
    return any(tried is attempt.tried for tried in c.open_tries)


def note_used(c, used):
    """A definition that can fail on private data passes that on to whatever uses it."""
    note_step(c, "use", used)
    private, source, _ = policy.current_pc_protected(c)
    owner = c.workout or c.verb
    if owner is not None and c.current_reaction_effects is None and c.example_block is None:
        c.guarded_uses.append((owner, used, (source or "a private value") if private else None,
                               policy.current_pc_deps(c), _body(c)[-1]))
    if private:
        note_step(c, "chosen", (source or "a private value", used))
    for owner in _definitions(c):
        if owner is not used:
            owner.private_uses = [*getattr(owner, "private_uses", ()), used]
    for attempt in c.attempts:
        if _open(c, attempt):
            attempt.used.append(used)


def failing_use(items):
    """The first of these, or of what they use, that can fail on private data."""
    waiting, seen = list(items), set()
    for item in waiting:
        if id(item) not in seen:
            seen.add(id(item))
            if getattr(item, "fails_on_private", False):
                return item
            waiting += getattr(item, "private_uses", ())
    return None


def search(c, line, what):
    """What a search over tried steps picks tells which of them failed."""
    from .compiler import Effects

    attempt = Attempt(line, Effects(), what)
    c.attempts.append(attempt)
    return attempt


@contextmanager
def trying(c, attempt):
    """Compile steps the search tries, noting what they change, run and can fail on."""
    c.open_tries.append(attempt.tried)
    c.try_called_procs_stack.append([])
    try:
        yield
    finally:
        called = c.try_called_procs_stack.pop()
        attempt.tried_calls += called
        c.open_tries.pop()
        if c.try_called_procs_stack:
            c.try_called_procs_stack[-1].extend(called)


def on_its_own(c, line, read, surely):
    """Read the body of a reaction. One that runs on its own puts back what it changed when it fails, and the program
    goes on, so what it changes tells whether it failed. What it has sent by then stays sent."""
    from ._outcomes import undone_when_it_fails
    from .compiler import may_wait

    c.tried_changes.append([])
    c.try_called_procs_stack.append([])
    outer, c.own_waits = c.own_waits, SimpleNamespace(line=line, stretches=[])
    try:
        body = read()
        _stretch_ends(c)
    finally:
        c.tried_changes.pop()
        called = c.try_called_procs_stack.pop()
        if c.try_called_procs_stack:
            c.try_called_procs_stack[-1].extend(called)
        stretches, c.own_waits = c.own_waits.stretches, outer
    if surely or may_wait(body):
        c.own_runs.append((c.current_reaction_effects, line))
        changes_before = calls_before = 0
        for changed, calls, deps in stretches:
            undone_when_it_fails(c, changed[changes_before:], calls[calls_before:], deps, line)
            changes_before, calls_before = len(changed), len(calls)
    return body


def _stretch_ends(c):
    left = NOTHING.union(*(frame.left.deps for frame in c.flow.frames))
    c.own_waits.stretches.append((list(c.tried_changes[-1]), list(c.try_called_procs_stack[-1]), left))


def waits_here(c, line):
    """A reaction that waits here surely keeps what it changed before."""
    if c.own_waits is not None and any(line is child for child in c.own_waits.line.children) and _surely_waits(line):
        _stretch_ends(c)


def _surely_waits(line):
    first = line.tokens[0]
    return first.is_word("wait") and not line.tokens[1].is_word("until") or first.is_word("ask") or first.is_word("judge")


def _who_may(c, step):
    """Whether private data can decide that this use of a verb isn't allowed, as (what decides it, the line)."""
    what, line, caught, item = step
    if what != "use" or caught:
        return None
    for each in reached(c, (), (item,))[1]:
        verb = getattr(each, "verb", None)
        if any(rule.has_private_dep for rule in c.authority_rules.get(verb, ())):
            return f'who may "{verb}"', line
    return None


def _passes_on(c, attempt):
    """Whether what handles the failure of this "Try:" uses a verb that can fail itself."""
    return any(_says_fail(each.line) or c.dependencies.can_fail(each.summary)
               for each in reached(c, (), attempt.handler_calls, True)[1] if getattr(each, "line", None) is not None)


def _says_fail(line):
    return any(token.is_word("fail") for token in line.tokens) or any(map(_says_fail, line.children))


def _put_back(c, owner, line, fails, tainted):
    """The change of a reaction that runs on its own which tells of its failure on private data, or None. What it
    changed before its last wait stays; what comes after the failure is never reached."""
    steps = c.bodies.get(id(owner), (owner, ()))[1]
    places, waiting = {}, 0
    for child in line.children:
        surely = _surely_waits(child) and (child.tokens[0].is_word("wait") or not c.mocks_used)
        lines = [child]
        for each in lines:
            places[id(each)] = waiting, surely
            lines += each.children
        waiting += surely
    failures = [(at, fails(step) or _who_may(c, step)) for at, step in enumerate(steps)]
    for attempt in c.attempts:
        if id(attempt.line) in places and _passes_on(c, attempt):
            why = cause(c, attempt, tainted)
            if why is not None:
                at = next((at for at, step in enumerate(steps) if step[1].number >= attempt.line.number), len(steps))
                failures.append((at, (why.partition(" depends on ")[2], attempt.line)))
    for at, failed in failures:
        if failed is None:
            continue
        stretch, _ = places.get(id(failed[1]), (0, False))
        for index, (what, where, _, item) in enumerate(steps):
            begun, across = places.get(id(where), (0, False))
            if what not in ("change", "use") or index < at and begun != stretch and not (across and begun + 1 == stretch):
                continue
            changes, ran = reached(c, (item,), (), True) if what == "change" else reached(c, (), (item,), True)
            if any(is_public(c, key) for key, _, _ in changes) or any(charges(c, each, set()) for each in ran):
                return where, failed
    return None


@contextmanager
def answered(c, line, asker, place):
    """Compile what a request has another place do. Whoever asks is told whether it was done."""
    from .compiler import Effects

    request = Attempt(line, Effects(), f"the request to the {place}",
                      question=f"Whether the request to the {place} on line {line.number} fails")
    request.asker = asker
    c.attempts.append(request)
    with trying(c, request):
        yield


def settle_handlers(attempt, catches_all, lines):
    """A "Try:" holds on to its failure when it catches every one and nothing in its handlers can pass it on."""
    attempt.contained = (catches_all and not attempt.handler_calls and not attempt.handler_fails
                         and not any(map(_may_leave, lines)))


def _may_leave(line):
    return any(token.is_word("fail") or token.is_word("end") or token.is_word("stop") for token in line.tokens) \
        or any(map(_may_leave, line.children))


def sending(c, line, index):
    """Note what a send written straight in a "Try:" comes after. Sends in loops, verbs and reactions
    are left out: they may run again, or after a later step has already failed."""
    attempt = next((a for a in reversed(c.attempts) if _open(c, a)), None)
    if attempt is None or id(line) not in attempt.direct or attempt.key in c.pc_exit_deps[0]:
        return
    attempt.early[index] = (
        len(attempt.tried.changes), len(attempt.tried.called_procs), len(c.try_called_procs_stack[-1]),
        len(attempt.used), len(attempt.supposed), len(attempt.supposed_calls), attempt.read_private)


def sent_early(c, index, key, tainted):
    """A send that nothing able to fail on private data comes before is made in every run, so
    how the "Try:" ends can't be told from it, as long as the failure goes no further than the "Try:"."""
    attempt = next((a for a in c.attempts if a.key == key and a.contained and index in a.early), None)
    if attempt is None:
        return False
    changes, called, calls, used, supposed, supposed_calls, read_private = attempt.early[index]
    before = copy(attempt)
    before.tried = SimpleNamespace(changes=attempt.tried.changes[:changes],
                                   called_procs=attempt.tried.called_procs[:called])
    before.tried_calls = attempt.tried_calls[:calls]
    before.used = attempt.used[:used]
    before.supposed = attempt.supposed[:supposed]
    before.supposed_calls = attempt.supposed_calls[:supposed_calls]
    before.read_private = read_private
    return cause(c, before, tainted) is None


def choice(attempt, bindings):
    for binding in bindings:
        binding.global_deps = binding.global_deps | {attempt.key}


def reached(c, changes, calls, exactly=False):
    """Everything that trying these changes and calls can change or run, reactions included. With `exactly`, a reaction
    only counts when one of the changes is to something that it is known to watch."""
    changes = list(changes)
    ran, seen, fired = [], set(), set()
    waiting = list(calls)
    nonlocal_ids = {id(e) for e in c.nonlocal_reactions}
    while True:
        while waiting:
            proc = waiting.pop()
            if id(proc) in seen:
                continue
            seen.add(id(proc))
            ran.append(proc)
            inner = getattr(proc, "effects", None)
            if inner is not None:
                changes += inner.changes
                waiting += [p for p, _ in inner.called_procs]
        kinds = {key[1] for key, _, _ in changes if key[0] in ("field", "mark")}
        elsewhere = any(key[0] in ("var", "things", "file", "library", "beliefs") for key, _, _ in changes)
        more = False
        for reacting, extra in c.reaction_effects:
            if id(extra) in fired:
                continue
            if exactly and id(extra) not in nonlocal_ids and not any(
                    key[0] in ("field", "mark") and related(c, reacting, key[1]) and _sets_off.touches(extra, key, how)
                    for key, how, _ in changes):
                continue
            if (elsewhere and id(extra) in nonlocal_ids) or any(related(c, reacting, kind) for kind in kinds):
                fired.add(id(extra))
                more = True
                ran.append(extra)
                changes += extra.changes
                waiting += [p for p, _ in extra.called_procs]
        if not more and not waiting:
            return changes, ran


def private_rules(c, tainted):
    for K in c.kinds.values():
        for rule in (*K.rules, *K.history_rules):
            if getattr(rule, "reads_private", rule.has_private_dep) or any(dep in tainted for dep in getattr(rule, "global_deps", ())):
                yield K.name, rule.props, getattr(rule, "reads", NOTHING), rule.line
    for unique in c.unique_rules:
        if unique.prop in c.kinds[unique.kind].private_fields:
            yield unique.kind, (unique.prop,), NOTHING, unique.line


def can_break(c, key, kind, props, reads):
    if key[0] == "things":
        return related(c, key[1], kind)
    if key[0] not in ("field", "mark"):
        return False
    name = key[2]
    if related(c, key[1], kind) and (key[0] == "mark" or name == "*" or name in props):
        return True
    return any(field == name and related(c, key[1], owner) for owner, field in reads)


def cause(c, attempt, tainted):
    """Why whether this "Try:" fails tells of private data, or None."""
    calls = attempt.tried_calls + attempt.supposed_calls + [proc for proc, _ in attempt.tried.called_procs]
    changes, ran = reached(c, attempt.tried.changes + attempt.supposed, calls)
    source = None
    for item in ran:
        verb = getattr(item, "verb", None)
        if any(rule.has_private_dep for rule in c.authority_rules.get(verb, ())):
            source = f'who may "{verb}"'
            break
    if source is None:
        opaque = any(key == ("library", "perform") for key, _, _ in changes)
        for kind, props, reads, line in private_rules(c, tainted):
            if opaque or any(can_break(c, key, kind, props, reads) for key, _, _ in changes):
                source = f"the private rule {on_line(line)}"
                break
    if source is None:
        if attempt.read_private is not None:
            source = "private data ({}) used {}".format(*attempt.read_private)
        elif attempt.outcome is not None and attempt.outcome.why is not None:
            source = f"private data: {attempt.outcome.why}"
        else:
            failing = failing_use([*ran, *attempt.used])
            if failing is not None:
                verb = getattr(failing, "verb", None)
                source = (f'private data that "{verb}" uses' if verb and not verb.startswith("whenever")
                          else "private data ({}) used {}".format(*failing.fails_on_private))
    if source is None:
        return None
    question = attempt.question or f"whether {attempt.what} {on_line(attempt.line)} fails"
    return f"{question} depends on {source}"


def on_line(line):
    """The line of a sentence, with its file when that is not the program's own."""
    if line.unit is None or line.unit.kind == "program":
        return f"on line {line.number}"
    return f"on line {line.number} of {line.unit.title}"


def _can_tell_anything(c, tainted):
    """Is there any private data, rule or wait in the program that `cause` could name?"""
    return (c.may_fail_on_private or any(True for _ in private_rules(c, tainted))
            or any(rule.has_private_dep for rules in c.authority_rules.values() for rule in rules)
            or any(attempt.outcome is not None and attempt.outcome.why is not None for attempt in c.attempts))


def taint_attempts(c, tainted):
    """Mark the "Try:"s that can fail because of private data; True when one more was marked."""
    changed = False
    if not _can_tell_anything(c, tainted):
        return False
    for attempt in c.attempts:
        if attempt.key not in tainted:
            why = cause(c, attempt, tainted)
            if why is not None:
                tainted[attempt.key] = why
                changed = True
    return changed


def is_public(c, key):
    if key[0] == "var":
        binding = key[1]
        return binding is not None and binding.slot in c.globals.names and not c.is_value_protected(binding)
    if key[0] == "field":
        return key[2] not in c.kinds[key[1]].private_fields
    return True


def would_reveal(c, kind, target, gdeps, src):
    """The message for a sentence refused because of a marked "Try:", or None when another reason applies."""
    keys = [a.key for a in c.attempts] + [key for m in c.timing.moments for key in (m.key, m.sent)]
    if not any(key in gdeps and c.privacy_global_tainted.get(key) == src for key in keys):
        return None
    if kind == "sink":
        what = policy.sent_to(target)
    else:
        what = target if target.startswith(("creating ", "removing ")) else f"changing {target}"
    return f"{what[0].upper()}{what[1:]} here would reveal private data: {src}."


def charges(c, proc, seen):
    """Whether running this takes money from an allowance, itself or through a verb it calls."""
    if id(proc) in seen:
        return False
    seen.add(id(proc))
    return getattr(proc, "spends_expr", None) is not None or any(
        charges(c, callee, seen) for caller, callee, *_ in c.call_edges if caller is proc)


def shows_it_ran(c, verb, stops_sees_depth=False):
    """What could tell someone that this verb was called, as the end of a sentence about it, or None. Saying things
    and changing private properties can't, as in a sentence written under the check itself. With `stops_sees_depth`,
    verbs that only call one another again are left to `stops`, which refuses what would then go unsent."""
    changes, ran = reached(c, (), [verb], True)
    left_to_stops = stops_sees_depth and all(hasattr(each, "actual_effects") for each in ran)
    for item in ran:
        inner = getattr(item, "effects", None) or item
        if not left_to_stops and any(
                each is item for each in reached(c, inner.changes, [p for p, _ in inner.called_procs], True)[1]):
            return "can set itself off again, so it may never come back"
        proc = item if hasattr(item, "actual_effects") else None
        if proc is None:
            if item.direct_effects:
                return "sets off a reaction that says or sends something"
            continue
        if set(proc.actual_effects) - {"user"} or proc.actual_asks_user:
            return "asks or sends something"
        if charges(c, proc, set()):
            return "takes from an allowance"
        if getattr(proc, "undo_compensator", None) is not None or c.authority_rules.get(proc.verb):
            return "is recorded for undoing or needs permission"
        steps = {what for what, *_ in c.bodies.get(id(proc), (proc, ()))[1]}
        if (proc.pre_line or proc.post_line or proc.fail_line or "pause" in steps
                or ways_out(c, proc, deep=not stops_sees_depth)):
            return "can fail, end the program or wait"
        if getattr(proc, "generator_yields", 0) or steps & {"send", "strand", "worker"}:
            return "sends something or starts work of its own"
    scopes = [set(proc.effects.boundary.names.values()) for proc in ran
              if getattr(getattr(proc, "effects", None), "boundary", None) is not None]
    for key, _, _ in changes:
        if key[0] == "var" and (any(key[1] in scope for scope in scopes) or key[1].slot not in c.globals.names):
            continue
        if key[0] != "field" or key[1] not in c.kinds or key[2] not in c.kinds[key[1]].private_fields:
            return "changes something that is not private"
    return None


def refusals(c, tainted):
    """The changes a marked "Try:" makes through verbs and reactions, which no sentence in it shows."""
    for attempt in c.attempts:
        why = tainted.get(attempt.key)
        if why is None:
            continue
        if attempt.asker is not None:
            yield attempt.line, f"{why}, and the {attempt.asker} is told whether it does, which would reveal it."
            continue
        for direct, calls in ((attempt.tried.changes, attempt.tried_calls), ((), attempt.handler_calls)):
            changes, ran = reached(c, direct, calls)
            sends = any(getattr(item, "actual_effects", None) or charges(c, item, set()) for item in ran)
            if sends or any(is_public(c, key) for key, _, _ in changes):
                yield attempt.line, (
                    f'This {"block" if attempt.question else chr(34) + "Try:" + chr(34)} changes public state or sends '
                    f"outside, but {why}, so the change would reveal it."
                )
                break


def note_step(c, what, item, line=None):
    """What each body does, in order: a failure nothing catches ends the program before what follows."""
    if c.example_block is not None:
        c.example_may_fail = c.example_may_fail or what in ("fail", "wait") and not c.flow.caught()
        return
    _body(c).append((what, line or c.line, c.flow.caught(), item))


def note_ending(c):
    """The program ends here, whatever a "Try:" around this handles."""
    private, source, _ = policy.current_pc_protected(c)
    note_step(c, "end", (source or "a private value") if private else None)


def note_stalling(c, condition, line):
    """A wait until something holds may never go on, unless a time limit or a race around it does."""
    if c.timing.watched:
        return
    private, source, _ = policy.current_pc_protected(c)
    if c.is_value_protected(condition):
        private, source = True, condition.protected_from
    note_step(c, "stall", (source or "a private value") if private else None, line)


@contextmanager
def alongside(c, strands=()):
    """Compile work that goes on beside the rest of the program, or these strands beside each other.
    What one sends can come after what ends the program in another. These strands start in order, so only after a wait."""
    start = len(_body(c))
    yield
    c.work_alongside.append((_body(c)[start:], strands))


def ways_out(c, used, ends=False, seen=None, deep=True):
    """How running this can keep what follows from being reached, for any reason at all: "end", "stall", "fail", "deep"
    or None. With `ends`, a failure is caught. Without `deep`, using itself too deeply does not count."""
    seen = set() if seen is None else seen
    if (id(used), ends) in seen:
        return None
    seen.add((id(used), ends))
    for what, _, caught, item in c.bodies.get(id(used), (used, ()))[1]:
        if what in ("end", "stall"):
            return what
        if what == "deep" and deep:
            return "deep"
        if what in ("may fail","fail", "wait") and not (ends or caught):
            return "fail"
        if what == "use" and (found := ways_out(c, item, ends or caught, seen, deep)):
            return found
    return None


def _body(c):
    owner = c.current_reaction_effects or c.workout or c.verb
    return c.bodies.setdefault(id(owner), (owner, []))[1]


def round_starts(c):
    return len(_body(c))


def round_repeats(c, start):
    """A second round comes after whatever failed in the first. Twice is all a step needs to be listed."""
    steps = _body(c)
    once = {(what, id(line), caught, item if isinstance(item, str) else id(item)): (what, line, caught, item)
            for what, line, caught, item in steps[start:]}
    steps[start:] = [*once.values(), *once.values()]


def can_stop(c):
    """Whether private data can decide that a run ends early: something uncaught that can fail on it."""
    rules = tuple(private_rules(c, c.privacy_global_tainted))
    return c.example_may_fail or any(_decides_to_leave(c, step) for _, steps in c.bodies.values() for step in steps) or any(
        not caught and (what in ("fail", "wait") or what == "change" and any(
        can_break(c, item[0], kind, props, reads) and (line.number, rule.number) not in c.rules_kept
        for kind, props, reads, rule in rules)) for _, steps in c.bodies.values() for what, line, caught, item in steps)


def _decides_to_leave(c, step, ends=False):
    """How private data can keep what follows from being reached here though nothing fails on it, as (what decides it,
    the line, how), or None."""
    what, line, caught, item = step
    if what in ("end", "stall", "deep"):
        return item and (item, line, what)
    if what == "chosen":
        source, used = item
        how = ways_out(c, used, ends or caught)
        return how and (source, line, how)
    return None


def stops(c, tainted):
    """The sends that a failure on private data, caught by nothing, would keep from happening, or an end or a wait."""
    rules = tuple(private_rules(c, tainted))
    if not rules and not c.own_runs and not any(what in ("fail", "wait") and not caught or what in ("end", "stall", "chosen", "deep")
                             for _, steps in c.bodies.values() for what, _, caught, _ in steps):
        return
    failing, sending, reactions, settled = {}, {}, {}, []

    def events(owner):
        return c.bodies.get(id(owner), (owner, ()))[1]

    def set_off(change):
        key = change[0][:3], getattr(change[1], "on", None)
        if key not in reactions:
            reactions[key] = reached(c, (change,), (), exactly=True)[1]
        return reactions[key]

    def fails(step, ends=False):
        """Why what follows this may never be reached, as (what decides it, the line, how, the settled block it is in).
        With `ends`, a failure is caught."""
        what, line, caught, item = step
        if what == "change" and settled:
            source, how, block = settled[0]
            return source, line, how, block
        if what in ("end", "stall", "chosen", "deep"):
            return _decides_to_leave(c, step, ends)
        ends = ends or caught
        if what == "fail" and not ends:
            return item, line, "fail"
        if what == "wait" and not ends:
            stored_only, source = item
            return (source, line, "fail") if c.times_may_be_negative or not stored_only or "files" in c.replay_barriers \
                or "web" in c.replay_barriers else None
        if what == "change":
            key = item[0]
            for kind, props, reads, rule in rules if not ends else ():
                if can_break(c, key, kind, props, reads) and (line.number, rule.number) not in c.rules_kept:
                    return f"the private rule {on_line(rule)}", line, "fail"
            found = next(filter(None, (body_fails(each, ends) for each in set_off(item))), None)
        elif what == "use":
            found = body_fails(item, ends)
        elif what == "strand":
            found = next(filter(lambda found: found and found[2] != "stall", map(fails, events(item))), None)
        else:
            return None
        return None if found is None else (found[0], line, *found[2:])

    def sends(step):
        what, _, _, item = step
        if what == "send":
            return item
        if what == "change":
            return next(filter(None, map(body_sends, (*set_off(item), *c.settled_effects))), None)
        return body_sends(item) if what in ("use", "strand", "worker") else None

    def body_fails(owner, ends=False):
        key = id(owner), ends
        if key not in failing:
            failing[key] = None
            failing[key] = next(filter(None, (fails(step, ends) for step in events(owner))), None)
        return failing[key]

    def body_sends(owner):
        if id(owner) not in sending:
            sending[id(owner)] = None
            sending[id(owner)] = next(filter(None, map(sends, events(owner))), None)
        return sending[id(owner)]

    after_turn = [(found[0], found[2], block.line) for block in c.settled_effects
                  for found in (body_fails(block),) if found is not None]
    for owner, line in c.own_runs:
        told = _put_back(c, owner, line, fails, tainted)
        if told is not None:
            where, (source, failed, *_) = told
            yield where, (
                f"This change would reveal private data: the reaction {on_line(line)} runs on its own, and line "
                f'{failed.number}, "{failed.text.strip()}", can fail because of {source}. What the reaction changed since '
                "its last wait is then put back, and the rest of it is left out, while the program goes on. Guard what "
                'can fail with an "If", or put it in a "Try:" whose "If that fails:" carries on.')
    failing.clear()
    settled += after_turn[:1]
    for _, steps in c.bodies.values():
        failed = None
        for step in steps:
            sink = failed and sends(step)
            if sink:
                yield step[1], _stopped(failed, sink)
                break
            failed = failed or fails(step)
    for steps, strands in c.work_alongside:
        parts = [[step for step in steps if _inside(step[1], strand)] for strand in strands] or [steps]
        for part in parts:
            late = _after_a_wait(c, part, sends, not strands)
            if late is None:
                continue
            mine = set(map(id, part))
            elsewhere = steps if strands else (step for _, body in c.bodies.values() for step in body)
            failed = next((found for step in elsewhere if id(step) not in mine and step[0] not in ("use", "strand")
                           for found in (fails(step),) if found and found[2] != "stall"), None)
            if failed is not None:
                yield late[0], _stopped(failed, late[1], beside=True)


def _inside(line, outer):
    return line is outer or any(_inside(line, child) for child in outer.children)


def _after_a_wait(c, steps, sends, waited):
    """The first of these steps that sends once others may have gone on, as (its line, what it sends to). A question
    is sent before it waits for its answer, so its own wait counts only from the next step on."""
    asked = None
    for step in steps:
        waited = waited or asked is not None and (step[0] == "pause" or step[1] is not asked)
        sink = sends(step)
        if sink and (waited or step[0] == "use" and _waits(c, step[3])):
            return step[1], sink
        if step[0] == "pause" or step[0] == "use" and _waits(c, step[3]):
            asked = step[1]
    return None


def _waits(c, used, seen=None):
    seen = set() if seen is None else seen
    if id(used) in seen:
        return False
    seen.add(id(used))
    return any(what == "pause" or what == "use" and _waits(c, item, seen)
               for what, _, _, item in c.bodies.get(id(used), (used, ()))[1])


def _stopped(failed, sink, beside=False):
    source, line, how, *block = failed
    first = "may come first" if beside else "comes first"
    if how == "deep":
        return (f'This sends to {sink}, but "{line.text.strip()}" on line {line.number} {first}, and private data '
                f"({source}) decides whether or how deeply it calls itself: it can use itself again, so it may never "
                "come back. So whether this is sent would reveal it. Send this first, or let public data decide it.")
    if how in ("end", "stall"):
        does = "make it end the program" if how == "end" else "keep it waiting for ever"
        if block:
            does += f', through "Whenever everything has settled:" on line {block[0].number}'
        return (f'This sends to {sink}, but "{line.text.strip()}" on line {line.number} {first}, and private data '
                f"({source}) can {does}. So whether this is sent would reveal it. " + (
                    "Send this whether or not the program ends, before anything private can end it."
                    if how == "end" else 'Send it before that wait, or put the wait in a "Try within <time>:" that handles '
                                         "the timeout."))
    if block:
        fails = (f'sets off "Whenever everything has settled:" on line {block[0].number}, which can fail because of '
                 f"{source}")
        where = "what can fail inside that block"
    else:
        fails = f"can fail because of {source}"
        where = f"line {line.number}"
    return (f'This sends to {sink}, but "{line.text.strip()}" on line {line.number} {first}, it {fails}, '
            "and nothing catches that. When it fails the program ends, so whether this is sent would reveal it. "
            f'Guard a division or a wait with an "If" that rules the failing value out, or put {where} in a "Try:" whose '
            '"If that fails:" carries on, so the same is sent either way.')


@contextmanager
def guarded(c, facts):
    """Compile what runs only when these conditions came out this way."""
    c.guards.append(([fact for fact in facts if fact[0] is not None], len(_body(c)), len(c.loops)))
    try:
        yield
    finally:
        c.guards.pop()


def forget_checks(c):
    """While this waits, other work can change what was checked before, except the roles of the verb."""
    roles = {role.name for role in c.verb.params} if c.verb is not None else set()
    for facts, _, _ in c.guards:
        facts[:] = [fact for fact in facts if _reads(fact[0]) <= roles]


def _reads(sym):
    """The stored properties and variables a condition or value reads."""
    from .prover import SField, SVar

    waiting, found, seen = [sym], set(), {}
    while waiting:
        each = waiting.pop()
        if id(each) in seen:
            continue
        seen[id(each)] = each
        if isinstance(each, SField):
            found.add(each)
        elif isinstance(each, SVar):
            found.add(each.slot)
        if is_dataclass(each):
            waiting += (getattr(each, field.name) for field in fields(each))
        elif isinstance(each, (tuple, list)):
            waiting += each
    return found


def _size(value):
    """How many parts a value has written out in full, where the prover would read a shared part each time.

    A value that holds itself, as a call of a value that calls itself does, can't be written out: it is
    larger than any number."""
    sizes, opened, waiting = {}, set(), [value]
    while waiting:
        each = waiting[-1]
        if id(each) in sizes:
            waiting.pop()
            continue
        parts = ([getattr(each, field.name) for field in fields(each)] if is_dataclass(each)
                 else list(each) if isinstance(each, (tuple, list)) else [])
        unsized = [part for part in parts if id(part) not in sizes]
        if unsized:
            if any(id(part) in opened for part in unsized):
                return float("inf")
            opened.add(id(each))
            waiting += unsized
        else:
            sizes[id(each)] = 1 + sum(sizes[id(part)] for part in parts)
            opened.discard(id(each))
            waiting.pop()
    return sizes[id(value)]


def _standing(c, facts, mark, depth):
    """Nothing since the check can have changed what it read."""
    if len(c.loops) != depth:
        return False
    read = set().union(*(_reads(sym) for sym, _ in facts))
    names = {item if isinstance(item, str) else item.prop for item in read}
    reacts = c.reactive and any(not isinstance(item, str) or item in c.globals.names for item in read)
    return not any(what == "use" or what == "change" and (reacts or item[0][0] in ("var", "field", "mark")
                   and (item[0][2] if item[0][0] != "var" else getattr(item[0][1], "slot", None)) in names)
                   for what, _, _, item in _body(c)[mark:])


def never(c, bad, facts=()):
    """Whether what is known here leaves no way for `bad` to hold. The prover is asked; "can't tell" is no."""
    from . import prover as p

    if bad is None or any(sym is None for sym, _ in facts):
        return False
    try:
        facts = [*facts, *(fact for held, mark, depth in c.guards if _standing(c, held, mark, depth) for fact in held)]
        if _size((bad, *(sym for sym, _ in facts))) > MOST_PARTS:
            return False
        owner = id(c.workout or c.verb)
        if owner not in c.verifiers:
            c.verifiers[owner] = p.Verifier(c, check_rules=True)
        verifier = c.verifiers[owner]
        verifier.path_budget = MOST_PATHS
        states = [p.PathState()]
        read = set().union(_reads(bad), *(_reads(sym) for sym, _ in facts))
        owned = [item for item in read if not isinstance(item, str) and getattr(item.target, "type_", None) in c.kinds]
        for item in owned:
            kind = item.target.type_
            for rule in () if c.atomic_stack else verifier._kind_rules(kind):
                if item.prop not in rule.props or getattr(rule, "sym", None) is None:
                    continue
                stated = _about(rule, item.target)
                states = [after for state in states for after in verifier._split_cond(stated, True, state)]
                if len(states) > MOST_PATHS:
                    return False
        for sym, truth in facts:
            states = [after for state in states for after in verifier._split_cond(sym, truth, state)]
            if len(states) > MOST_PATHS:
                return False
        return not any(after.can_hold() for state in states for after in verifier._split_cond(bad, True, state))
    except Exception:
        return False


def _about(rule, owner, changed=None, value=None):
    """A rule said of this thing, with what one property is about to become."""
    from .prover import SField, SVar

    slot = getattr(rule, "owner_kind", None)

    done = {}

    def said(node):
        if id(node) not in done:
            done[id(node)] = (node, said_once(node))
        return done[id(node)][1]

    def said_once(node):
        if isinstance(node, SField) and isinstance(node.target, SVar) and node.target.slot == slot:
            return value if node.prop == changed else replace(node, target=owner)
        if is_dataclass(node):
            return replace(node, **{field.name: said(getattr(node, field.name)) for field in fields(node) if field.init})
        if isinstance(node, tuple):
            return tuple(map(said, node))
        return node
    return said(rule.sym)


def note_kept(c, owner, prop, value, line):
    """Note the rules this change can't break. True when it can break none of them."""
    from .prover import SNot

    kind = getattr(owner.sym, "type_", None)
    if owner.sym is None or value.sym is None or kind not in c.kinds:
        return False
    key = ("field", kind, prop)
    affected = [rule for each in c.kinds.values() for rule in (*each.rules, *each.history_rules)
                if can_break(c, key, each.name, rule.props, getattr(rule, "reads", NOTHING))]
    if affected and not (c.pc_protected_stack or any(getattr(rule, "reads_private", rule.has_private_dep)
                                                     for each in c.kinds.values() for rule in each.rules)):
        return False
    own = c.kinds[kind].rules
    held = [(_about(rule, owner.sym), True) for rule in own if prop in rule.props and getattr(rule, "sym", None) is not None]
    safe = not any(unique.prop == prop and related(c, kind, unique.kind) for unique in c.unique_rules)
    for rule in affected:
        if (held and rule in own and prop in rule.props and getattr(rule, "sym", None) is not None
                and never(c, SNot(_about(rule, owner.sym, prop, value.sym)), held)):
            c.rules_kept.add((line.number, rule.line.number))
        else:
            safe = False
    return safe


@contextmanager
def excluding(c, excluded):
    """What can't happen here doesn't count as a way to fail."""
    before, c.failure_excluded = c.failure_excluded, excluded
    try:
        yield
    finally:
        c.failure_excluded = before


def divisor_is_safe(c, value):
    from .prover import SCmp, SConst

    return value.sym is not None and never(c, SCmp("==", value.sym, SConst(0, value.type)))


def wait_is_safe(c, value):
    """Whether this length of time can't be negative here."""
    from .prover import SCmp, SConst

    return value.sym is not None and never(c, SCmp("<", value.sym, SConst(0, "time")))


def note_time_stored(c, value, type_):
    if "time" in str(type_) and not (value.literal and value.fn(None) is not None and value.fn(None) >= 0):
        c.times_may_be_negative = True
