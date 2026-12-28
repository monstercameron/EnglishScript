"""When a strand goes on, and how a block of strands comes out, tells of the values it waited on."""

from contextlib import contextmanager
from itertools import count

from . import _marks
from . import _policy_syntax as policy
from . import _private_flow as private_flow

NOTHING = frozenset()
PACE = "\0pace:"
SENT = "\0sent:"


def waits(proc):
    return getattr(proc, "direct_waits", None) is not None or getattr(proc, "actual_waits", None) is not None


def inside(line, outer):
    waiting = [outer]
    while waiting:
        each = waiting.pop()
        if each is line:
            return True
        waiting.extend(each.children)
    return False


def quoted(line):
    return f'line {line.number} ("{line.text.strip()}")'


class Cause:
    """Values that decide something: a private one by name, or names and verbs that may turn out private."""

    def __init__(self, c, values=(), pc=True):
        self.who, self.names, self.calls, self.roles = None, NOTHING, NOTHING, NOTHING
        for value in values:
            if self.who is None and c.is_value_protected(value):
                self.who = value.protected_from or value.text
            self.add(value.global_deps, value.role_deps, value.call_deps)
        if pc:
            active, source, _ = policy.current_pc_protected(c)
            if active and self.who is None:
                self.who = source or "a private value"
            self.add(*policy.current_pc_deps(c))

    def add(self, names, roles, calls):
        self.names |= frozenset(name for name in names if not str(name).startswith(PACE))
        self.roles |= roles
        self.calls |= calls

    def found(self, tainted, callable_taint):
        if self.who is None:
            self.who = next((tainted[name] for name in self.names if name in tainted), None)
        if self.who is None:
            self.who = next((why for call in self.calls if (why := callable_taint(call)) is not None), None)
        return self.who


class Moment:
    """A point a strand reaches, and what decided when it is reached."""

    numbers = count(1)

    def __init__(self, timing, line, before):
        number = next(self.numbers)
        self.key, self.sent = f"{PACE}{number}", f"{SENT}{number}"
        self.line = line
        self.owner = timing.c.verb
        self.before = [moment for moment in before if moment is not None]
        self.cause = None
        self.calls = []
        self.watched, self.raced = timing.watched > 0, timing.raced > 0
        self.why = None
        self.roles = set()
        self.own = _marks.CLEAN
        self.chain, self.summary = _marks.Summary(), _marks.Summary()
        self.chain.timing = self.summary.timing = True
        timing.moments.append(self)

    @property
    def waited(self):
        return self.cause is not None or any(waits(proc) for proc, _, _ in self.calls)

    def holds_for(self, flag):
        return getattr(self, flag) or getattr(self.owner, f"timing_{flag}", False)


class Record:
    """What one sentence has read and called so far, and how its blocks follow one another."""

    def __init__(self, line, start, mark):
        self.line, self.start, self.mark = line, start, mark
        self.reads, self.calls = [], []
        self.waits = self.parallel = False
        self.branches = line.tokens and line.tokens[0].is_word("if")
        self.ends = []


class Timing:
    def __init__(self, c):
        self.c = c
        self.now = None
        self.watched = self.raced = 0
        self.records, self.moments, self.called_after, self.log = [], [], [], []

    @property
    def deps(self):
        return NOTHING if self.now is None else frozenset((self.now.key,))

    @property
    def sending(self):
        return NOTHING if self.now is None else frozenset((self.now.sent,))

    @property
    def marks(self):
        return _marks.CLEAN if self.now is None else _marks.used(self.now.summary)

    def begin(self, line):
        self.records.append(Record(line, self.now, len(self.log)))
        return self.records[-1]

    def end(self, record, frame, done):
        self.records.pop()
        if not done:
            return
        before = [*record.ends, self.now] if record.ends else [self.now]
        if record.waits or record.calls:
            self.now = self.moment(record, before, frame.marks)
        elif record.ends:
            self.now = self.joined(record.line, before)
        outer = self.records[-1] if self.records else None
        if outer is not None and outer.parallel:
            outer.ends.append(self.now)
            self.now = outer.start

    def joined(self, line, before):
        found = list(dict.fromkeys(moment for moment in before if moment is not None))
        return found[0] if len(found) == 1 else Moment(self, line, found) if found else None

    def moment(self, record, before, marks):
        moment = Moment(self, record.line, before)
        moment.calls = record.calls
        if record.waits and not (record.calls and not record.line.children):
            moment.cause = Cause(self.c, record.reads)
        moment.own = marks
        moment.chain.said = (self.log[record.mark:], f"when {quoted(record.line)} is done")
        return moment

    def read(self, value):
        if self.records:
            self.records[-1].reads.append(value)
        if value.marks.may_be_imagined:
            self.log.append((value.marks, value.text))

    def waiting(self):
        if self.records:
            self.records[-1].waits = True

    def called(self, proc, args):
        """`args` are those of a privacy call site: {role: (private, from, roles, span, names, calls)}."""
        if self.records:
            self.records[-1].calls.append((proc, args, Cause(self.c)))
        if self.now is not None:
            self.called_after.append((proc, self.now, self.c.line))

    def enter_block(self):
        record = self.records[-1] if self.records else None
        if record is None or not record.branches:
            return None
        self.now = record.start
        return record

    def leave_block(self, record):
        if record is not None:
            record.ends.append(self.now)

    @contextmanager
    def apart(self, verb=None):
        """A body with a timeline of its own: a detached strand's, or a verb's, which starts when it is called."""
        kept = self.now, self.watched, self.raced
        if verb is not None:
            self.now, self.watched, self.raced = None, 0, 0
        try:
            yield
        finally:
            if verb is not None:
                verb.timing_end = self.now
            self.now, self.watched, self.raced = kept

    @contextmanager
    def strands(self, raced=True):
        """Each sentence directly inside starts when the block does; "raced" when the order they send in shows."""
        record = self.records[-1]
        record.parallel = True
        self.raced += raced
        try:
            yield
        finally:
            self.raced -= raced
            record.parallel = False

    def round(self, line, together):
        """The start of any round of a loop, which comes after every round before it."""
        record = self.records[-1] if self.records else None
        moment = Moment(self, line, [self.now])
        if together:
            moment.raced = True
        if record is not None and record.waits:
            moment.cause = Cause(self.c, record.reads)
            moment.own = self.c.flow.here
            moment.chain.said = (self.log[record.mark:], f"when {quoted(record.line)} is done")
        return moment

    @contextmanager
    def limited(self, applies):
        self.watched += applies
        try:
            yield
        finally:
            self.watched -= applies

    def opens(self, attempt):
        """Everything in this block, and in what handles its failure, depends on how it comes out."""
        attempt.summary = _marks.Summary()
        attempt.summary.timing = True
        attempt.mark = len(self.log)
        self.c.flow.read(_marks.used(attempt.summary))

    def pauses(self):
        """The sentence waits between its own blocks, as "Try up to ... times" does before what handles the failure."""
        self.now = self.moment(self.records[-1], [self.now], self.c.flow.frame.marks)

    def closes(self, attempt, timed, raced=False):
        """The block's outcome is known: note what it was decided by."""
        record = self.records[-1]
        attempt.summary.marks = self.c.flow.frame.seen
        attempt.summary.said = (self.log[attempt.mark:], attempt.question or f"whether {quoted(attempt.line)} fails")
        if timed:
            before = record.ends if raced else [self.now]
            outcome = Moment(self, attempt.line, before)
            outcome.watched = True
            outcome.cause = Cause(self.c, record.reads)
            outcome.own = self.c.flow.frame.marks
            outcome.chain.said = attempt.summary.said
            attempt.outcome = outcome
            attempt.summary.marks |= _marks.used(outcome.chain)
            if not raced:
                self.now = outcome

    @contextmanager
    def outcome(self, attempt, timed, strands=False):
        """A block of strands, or of a worker, whose sentences depend on how it comes out."""
        c = self.c
        c.attempts.append(attempt)
        self.opens(attempt)
        c.pc_dep_stack.append(attempt.deps)
        c.open_tries.append(attempt.tried)
        c.try_saw_protected_stack.append(None)
        c.try_called_procs_stack.append([])
        try:
            with self.limited(strands):
                yield
        finally:
            attempt.tried_calls = c.try_called_procs_stack.pop()
            attempt.saw = c.try_saw_protected_stack.pop()
            c.open_tries.pop()
            c.pc_dep_stack.pop()
            if c.try_called_procs_stack:
                c.try_called_procs_stack[-1].extend(attempt.tried_calls)
        self.closes(attempt, timed, raced=strands)

    @property
    def alongside(self):
        """Can another strand, a page or a service see when this one does something?"""
        return self.c.has_detached_work or self.c.keeps_going or "service" in self.c.libraries

    def shown(self, moment):
        return self.alongside or moment.holds_for("watched")

    def settle_marks(self):
        """Once every verb's waits are known: which moments can be seen, and what imagined values decided them."""
        changed = True
        while changed:
            changed = False
            for moment in self.moments:
                for flag in ("watched", "raced"):
                    if moment.holds_for(flag):
                        for proc, _, _ in moment.calls:
                            if not getattr(proc, f"timing_{flag}", False):
                                setattr(proc, f"timing_{flag}", True)
                                changed = True
        for moment in self.moments:
            marks = _marks.CLEAN
            for earlier in moment.before:
                marks |= _marks.used(earlier.chain)
            if moment.waited:
                marks |= moment.own
            for proc, _, _ in moment.calls:
                end = getattr(proc, "timing_end", None)
                if end is not None:
                    marks |= _marks.used(end.chain)
            moment.chain.marks = marks
            if self.shown(moment):
                moment.summary.marks = _marks.used(moment.chain)

    def settle(self, tainted, callable_taint):
        """Mark the moments private values decided; True when anything more was marked."""
        changed = False
        for moment in self.moments:
            why, roles = moment.why, set(moment.roles)
            for earlier in moment.before:
                why = why or earlier.why
                roles |= earlier.roles
            when = f"decides when {quoted(moment.line)} is done"
            if moment.cause is not None:
                who = moment.cause.found(tainted, callable_taint)
                why = why or who and f"{who} {when}"
                roles |= moment.cause.roles
            for proc, args, cause in moment.calls:
                if not waits(proc):
                    continue
                who = cause.found(tainted, callable_taint)
                why = why or who and f"{who} {when}"
                roles |= cause.roles
                end = getattr(proc, "timing_end", None)
                if end is None:
                    continue
                why = why or end.why
                for role in end.roles & set(args):
                    private, source, given, _, names, calls = args[role]
                    who = source if private else next((tainted[name] for name in names if name in tainted), None)
                    who = who or next((said for call in calls if (said := callable_taint(call)) is not None), None)
                    why = why or who and f"{who} {when}"
                    roles |= given
            if why != moment.why or roles != moment.roles:
                moment.why, moment.roles, changed = why, roles, True
            shown = self.shown(moment)
            for key, applies in ((moment.key, shown), (moment.sent, shown or moment.holds_for("raced"))):
                if why and applies and key not in tainted:
                    tainted[key], changed = why, True
        return self.settle_roles() or changed

    def settle_roles(self):
        """A verb that waits on what it is given shows it in all it does afterwards."""
        moments = {key: moment for moment in self.moments if moment.roles and moment.owner is not None
                   for key in (moment.key, moment.sent)}
        changed = False

        def shows(moment, sends, target, line):
            nonlocal changed
            owner = moment.owner
            names = "disclosed" if sends else "stored"
            found = getattr(owner, f"{names}_roles")
            for role in moment.roles - set(found):
                found.add(role)
                getattr(owner, f"{names}_role_info")[role] = (target, line)
                changed = True

        for kind, line, _, target, names, _ in self.c.privacy_global_sinks:
            for name in names & moments.keys():
                moment = moments[name]
                if not inside(line, moment.owner.line):
                    continue
                if self.shown(moment) or kind == "sink" and moment.holds_for("raced"):
                    plain = target.startswith(("creating ", "removing "))
                    shows(moment, kind == "sink", target if kind == "sink" or plain else f"changing {target}", line)
        for proc, moment, line in self.called_after:
            if moment.key in moments and self.shown(moment) and self.reveals(proc, True):
                shows(moment, False, f'changing public state through "{proc.verb}"', line)
        for moment in moments.values():
            owner = moment.owner
            if moment.key in owner.result_global_deps and moment.roles - set(owner.result_depends_on_roles) \
                    and self.shown(moment):
                owner.result_depends_on_roles.update(moment.roles)
                changed = True
        return changed

    def reveals(self, proc, changes_show):
        changes, ran = private_flow.reached(self.c, (), [proc])
        return any(getattr(item, "actual_effects", None) for item in ran) or (
            changes_show and any(private_flow.is_public(self.c, key) for key, _, _ in changes))

    def refusals(self, tainted):
        """Verbs called after a private moment that change public state or send, which no sentence there shows."""
        for proc, moment, line in self.called_after:
            why = tainted.get(moment.key) or tainted.get(moment.sent)
            if why is not None and self.reveals(proc, moment.key in tainted):
                yield line, (f'Calling "{proc.verb}" here changes public state or sends outside, '
                             f"which would reveal private data: {why}.")
