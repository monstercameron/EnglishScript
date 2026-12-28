"""What happens only because of a private value is private too: reaction bodies, and whether a "Try:" fails."""

from contextlib import contextmanager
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

    def __init__(self, line, effects, what="the Try"):
        self.what = what
        self.key = f"\0try:{next(self.numbers)}"
        self.line = line
        self.tried = effects
        self.tried_calls = []
        self.handler_calls = []
        self.copied = []
        self.read_private = None
        self.only_read = False

    @property
    def deps(self):
        return frozenset((self.key,)), NOTHING, NOTHING


def init_private_flow(c):
    c.attempts = []
    c.open_tries = []


def related(c, one, other):
    return one == other or c.is_subkind(one, other) or c.is_subkind(other, one)


def note_failable(c, exprs):
    """An operation that can fail on a private value was read inside these "Try:"s."""
    found = next((value for value in exprs if c.is_value_protected(value)), None)
    if found is None:
        return
    owner = c.workout or c.verb
    if owner is not None:
        owner.fails_on_private = True
    for attempt in c.attempts:
        if attempt.tried in c.open_tries:
            attempt.read_private = (found.protected_from or "a private value", c.line.number)


def choice(c, line, what, tried, bindings):
    """What a search over tried steps picks tells which of them failed."""
    attempt = Attempt(line, SimpleNamespace(changes=[], called_procs=[]), what)
    attempt.copied = list(tried)
    c.attempts.append(attempt)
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
    calls = attempt.tried_calls + [proc for proc, _ in attempt.tried.called_procs]
    changes, ran = reached(c, attempt.tried.changes + attempt.copied, calls)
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
    attempt.only_read = False
    if source is None:
        if attempt.read_private is not None:
            source = "private data ({}) used on line {}".format(*attempt.read_private)
        else:
            verb = next((item.verb for item in ran
                         if hasattr(item, "verb") and getattr(item, "fails_on_private", False)), None)
            if verb is not None:
                source = f'private data that "{verb}" uses'
        attempt.only_read = source is not None
    if source is None:
        return None
    return f"whether {attempt.what} on line {attempt.line.number} fails depends on {source}"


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


def may_still_send(c):
    """The marked "Try:"s that only used private data: what they send is checked where it is sent."""
    return {attempt.key for attempt in c.attempts if attempt.only_read}


def would_reveal(c, kind, target, gdeps, src):
    """The message for a sentence refused because of a marked "Try:", or None when another reason applies."""
    if not any(a.key in gdeps and c.privacy_global_tainted.get(a.key) == src for a in c.attempts):
        return None
    if kind == "sink":
        what = f"sending to {target}"
    else:
        what = target if target.startswith(("creating ", "removing ")) else f"changing {target}"
    return f"{what[0].upper()}{what[1:]} here would reveal private data: {src}."


def refusals(c, tainted):
    """The changes a marked "Try:" makes through verbs and reactions, which no sentence in it shows."""
    for attempt in c.attempts:
        why = tainted.get(attempt.key)
        if why is None:
            continue
        for direct, calls in ((attempt.tried.changes, attempt.tried_calls), ((), attempt.handler_calls)):
            changes, ran = reached(c, direct, calls)
            sends = not attempt.only_read and any(getattr(item, "actual_effects", None) for item in ran)
            if sends or any(is_public(c, key) for key, _, _ in changes):
                yield attempt.line, (
                    f"This \"Try:\" changes public state or sends outside, but {why}, so the change would reveal it."
                )
                break
