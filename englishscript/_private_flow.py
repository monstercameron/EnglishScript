"""What happens only because of a private value is private too: reaction bodies, and whether a "Try:" fails."""

from contextlib import contextmanager
from copy import copy
from itertools import count
from types import SimpleNamespace

from . import _policy_syntax as policy

NOTHING = frozenset()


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
    if anything tried can fail because of private data."""

    numbers = count(1)

    def __init__(self, line, effects, what="the Try", question=None):
        self.what = what
        self.question = question
        self.outcome = None
        self.key = f"\0try:{next(self.numbers)}"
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
            if kind == "store":
                c.privacy_global_sinks[index] = (kind, line, span, target, gdeps - keys, cdeps)


def note_failable(c, exprs):
    """An operation that can fail on a private value was read inside these "Try:"s."""
    c.timing.may_fail()
    found = next((value.protected_from for value in exprs if c.is_value_protected(value)), None)
    if found is None:
        private, found, _ = policy.current_pc_protected(c)
        if not private:
            return
    for owner in _definitions(c):
        owner.fails_on_private = (found or "a private value", c.line.number)
    for attempt in c.attempts:
        if _open(c, attempt):
            attempt.read_private = (found or "a private value", c.line.number)
        if attempt.handling:
            attempt.handler_fails = True


def _definitions(c):
    """What is being defined here: a verb, a worked-out value, or the effects of a definition or a reaction."""
    return [owner for owner in (c.workout, c.verb, c.current_reaction_effects) if owner is not None]


def _open(c, attempt):
    return any(tried is attempt.tried for tried in c.open_tries)


def note_used(c, used):
    """A definition that can fail on private data passes that on to whatever uses it."""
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


def reached(c, changes, calls):
    """Everything that trying these changes and calls can change or run, reactions included."""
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
                source = f"the private rule on line {line.number}"
                break
    if source is None:
        if attempt.read_private is not None:
            source = "private data ({}) used on line {}".format(*attempt.read_private)
        elif attempt.outcome is not None and attempt.outcome.why is not None:
            source = f"private data: {attempt.outcome.why}"
        else:
            failing = failing_use([*ran, *attempt.used])
            if failing is not None:
                verb = getattr(failing, "verb", None)
                source = (f'private data that "{verb}" uses' if verb and not verb.startswith("whenever")
                          else "private data ({}) used on line {}".format(*failing.fails_on_private))
    if source is None:
        return None
    question = attempt.question or f"whether {attempt.what} on line {attempt.line.number} fails"
    return f"{question} depends on {source}"


def taint_attempts(c, tainted):
    """Mark the "Try:"s that can fail because of private data; True when one more was marked."""
    changed = False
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
        K = c.kinds[key[1]]
        declared = K.fields.get(key[2])
        return not (key[2] in K.private_fields or (declared is not None and c.type_contains_protected(declared)))
    return True


def would_reveal(c, kind, target, gdeps, src):
    """The message for a sentence refused because of a marked "Try:", or None when another reason applies."""
    keys = [a.key for a in c.attempts] + [key for m in c.timing.moments for key in (m.key, m.sent)]
    if not any(key in gdeps and c.privacy_global_tainted.get(key) == src for key in keys):
        return None
    if kind == "sink":
        what = f"sending to {target}"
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


def refusals(c, tainted):
    """The changes a marked "Try:" makes through verbs and reactions, which no sentence in it shows."""
    for attempt in c.attempts:
        why = tainted.get(attempt.key)
        if why is None:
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
