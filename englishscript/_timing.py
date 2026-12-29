"""When a strand goes on, and how a block of strands comes out, tells of the values it waited on."""

from contextlib import contextmanager
from dataclasses import replace
from itertools import count

from . import _marks
from . import _policy_syntax as policy
from . import _private_flow as private_flow
from . import _turns as turns
from .lexer import EnglishError

NOTHING = frozenset()
PACE = "\0pace:"
SENT = "\0sent:"
NEVER_FAIL = ("say", "let", "if", "while", "for", "imagine", "adapt", "try", "stop", "skip")
EXACT = ("number", "money", "percent", "time")
PLAIN = (*EXACT, "text", "yes or no")


def cannot_fail(c, sym):
    """Is this value only read, compared, joined or worked out in ways that always succeed?"""
    from . import prover as p

    waiting = [sym]
    while waiting:
        each = waiting.pop()
        if isinstance(each, (p.SConst, p.SVar)):
            continue
        if isinstance(each, p.SField):
            waiting.append(each.target)
        elif isinstance(each, p.SAdj):
            kind = c.kinds.get(each.kind)
            adjective = kind.adjectives.get(each.adj) if kind is not None else None
            if not getattr(adjective, "stored", False):
                return False
            waiting.append(each.target)
        elif isinstance(each, p.SBin):
            known = each.op in ("+", "-", "*") or "safe" in p.detail_of(each) or (
                each.op == "/" and isinstance(each.right, p.SConst) and bool(each.right.value))
            if not known or each.type_ not in EXACT:
                return False
            waiting += (each.left, each.right)
        elif isinstance(each, (p.SNeg, p.SAbs, p.SNot)):
            waiting.append(each.inner)
        elif isinstance(each, (p.SCmp, p.SMinMax, p.SOrElse, p.STextTest)):
            waiting += (each.left, each.right)
        elif isinstance(each, (p.SStrLen, p.SStrTrim)):
            waiting.append(each.expr)
        elif isinstance(each, p.SUnknown) and p.detail_of(each).get("exact", ("",))[0] == "the verb":
            continue
        elif isinstance(each, p.SWhether):
            waiting.append(each.cond)
        elif isinstance(each, p.SBetween):
            waiting += (each.val, each.lo, each.hi)
        elif isinstance(each, p.SBool):
            waiting += each.parts
        elif isinstance(each, (p.SIsNone, p.SIsKind)):
            waiting.append(each.target)
        elif isinstance(each, p.SStrConcat):
            waiting += (part for part, _ in each.parts)
        else:
            return False
    return True


def _performs(line, verb):
    """Is this "Perform (the verb <verb>)", which hands it nothing? Naming the verb there is no reading of its answer."""
    said = " ".join(token.low for token in line.tokens)
    start = f"perform ( the verb {verb} ) "
    return said.startswith(start) and said.removeprefix(start).startswith((".", "and let ", "and ignore "))


def never_fails(line):
    """Can a sentence like this fail only where a value in it does?"""
    words = line.tokens
    if not words:
        return False
    if words[0].is_word("repeat"):
        return words[1].kind == "NUMBER"
    if len(words) > 4 and words[-4].is_word("over") and words[0].is_word("imagine", "compare"):
        return words[0].is_word("compare")
    if [word.low for word in words[:5]] == ["explain", "when", "the", "choice", "of"]:
        return True
    if not words[0].is_word(*NEVER_FAIL):
        return False
    if words[0].is_word("let"):
        name = next((at for at, token in enumerate(words) if token.is_word("be")), len(words))
        return not any(token.is_punct("(") for token in words[:name])
    return True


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

    def found(self, tainted, callable_taint, in_order):
        self.who = self.who or named(self.names, self.calls, tainted, callable_taint, in_order)
        return self.who


def named(names, calls, tainted, callable_taint, in_order):
    """The private value behind the first of these names, or else of these verbs, that has one."""
    who = next((tainted[name] for name in in_order(names) if name in tainted), None)
    return who or next((why for call in in_order(calls) if (why := callable_taint(call)) is not None), None)


class Moment:
    """A point a strand reaches, and what decided when it is reached."""

    numbers = count(1)

    def __init__(self, timing, line):
        number = next(self.numbers)
        self.key, self.sent = f"{PACE}{number}", f"{SENT}{number}"
        self.line = line
        self.before = []
        self.cause = None
        self.calls = []
        self.owner, self.watched, self.raced = None, False, False
        self.why = None
        self.roles = set()
        self.own = _marks.CLEAN
        self.chain, self.summary = _marks.Summary(), _marks.Summary()
        self.chain.timing = self.summary.timing = True

    def comes_after(self, moments):
        self.before.extend(each for each in moments if each is not None and each not in self.before)

    @property
    def waited(self):
        return self.cause is not None or any(waits(proc) for proc, _, _ in self.calls)

    def holds_for(self, flag):
        return getattr(self, flag) or getattr(self.owner, f"timing_{flag}", False)


class Record:
    """What one sentence has read and called so far, and how its blocks follow one another."""

    def __init__(self, line, start, mark, body=None):
        self.line, self.start, self.mark, self.body = line, start, mark, body
        self.failing = self.left = _marks.CLEAN
        self.reads, self.calls = [], []
        self.asked = self.only_stores = None
        self.waits =self.parallel = self.strands = self.lets_others_work = False
        self.branches = line.tokens and line.tokens[0].is_word("if")
        self.ends = []


class Timing:
    def __init__(self, c):
        self.c = c
        self.now = None
        self.watched = self.raced = 0
        self.records, self.called_after, self.used, self.log = [], [], [], []
        self.trying = []
        self.made, self.bodies, self.failures = {}, {}, {}
        self.can_break, self.leads_to, self.maybe = set(), {}, []
        self.turns = turns.Turns(c)
        self.starters, self.pausing, self.done_by = {}, set(), {}
        self.sleeps = {}
        self.replaced = []

    @property
    def moments(self):
        return self.made.values()

    def reached(self, line, before, what="done"):
        """The moment of this sentence: the same one each time a loop's block is compiled again."""
        verb = self.c.verb
        key = id(line), what, None if verb is None else verb.verb
        moment = self.made.get(key)
        if moment is None:
            moment = self.made[key] = Moment(self, line)
        moment.owner = verb
        moment.watched = moment.watched or self.watched > 0
        moment.raced = moment.raced or self.raced > 0
        moment.comes_after(before)
        return moment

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
        self.records.append(Record(line, self.now, len(self.log),
                                   tuple(map(id, (self.c.workout, self.c.verb, self.c.current_reaction_effects)))))
        self.records[-1].used = len(self.used)
        return self.records[-1]

    def end(self, record, frame, done):
        self.records.pop()
        if not done:
            return
        if record.lets_others_work:
            private_flow.forget_checks(self.c)
        if record.line.tokens and record.line.tokens[0].is_word("adapt") and self.body is not None:
            self.can_break.add(self.body)
        if not record.only_stores and not never_fails(record.line) and not self.answers_plainly(record.line):
            self.may_fail(record)
        self.leave(record, frame)
        before = [*record.ends, self.now] if record.ends else [self.now]
        if record.waits or record.calls:
            self.now = self.moment(record, before, self.before_result(record, frame.marks))
        elif record.ends:
            self.now = self.joined(record.line, before)
        outer = self.records[-1] if self.records else None
        if outer is not None and outer.parallel:
            outer.ends.append(self.now)
            self.now = outer.start
        self.turns.ends(record.line)

    def changes(self, key):
        self.turns.changes(key, Cause(self.c))

    def leave(self, record, frame):
        """What decides whether this sentence fails decides whether everything after it in the same body happens."""
        if record.failing.may_be_imagined:
            summary = self.failures.get(id(record.line))
            if summary is None:
                summary = self.failures[id(record.line)] = _marks.Summary()
                summary.timing = True
            summary.marks |= replace(record.failing, deps=NOTHING, opinion=NOTHING)
            summary.said = (self.log[record.mark:], f"whether {quoted(record.line)} fails")
            record.left |= _marks.used(summary)
        frame.left |= record.left
        if self.records and self.records[-1].body == record.body:
            self.records[-1].left |= record.left

    def reaches_the_rest(self, record, left):
        """In a loop, or a block of strands, what leaves early also decides whether the calls written before it happen."""
        if left.may_be_imagined:
            self.c.imagined_call_sites += [
                (callee, (("an imagined condition", (line.indent, line.indent + len(line.text.strip())), left),), line)
                for callee, line in self.used[record.used:]]

    def answers_plainly(self, line):
        """Is this "The answer is ..." where the answer has no rule of its own, and no promise, to break?"""
        owner = self.c.counterfactual_return or self.c.verb
        return (owner is not None and getattr(owner, "post_line", None) is None
                and line.tokens and line.tokens[0].is_word("the")
                and line.tokens[1].is_word("answer") and owner.return_type in PLAIN)

    def joined(self, line, before):
        found = list(dict.fromkeys(moment for moment in before if moment is not None))
        return found[0] if len(found) == 1 else self.reached(line, found, "joined") if found else None

    def moment(self, record, before, marks):
        moment = self.reached(record.line, before)
        moment.calls = record.calls
        if record.waits and not (record.calls and not record.line.children):
            moment.cause = Cause(self.c, record.reads)
        moment.own |= self.from_outside(marks)
        moment.chain.said = (self.log[record.mark:], f"when {quoted(record.line)} is done")
        return moment

    def read(self, value):
        if self.records:
            self.records[-1].reads.append(value)
        self.note_body()
        marks = self.from_outside(value.marks)
        if marks.may_be_imagined and not self.adapting:
            self.log.append((marks, value.text))
        matters = self.trying or marks.may_be_imagined or self.c.flow.here.may_be_imagined
        if (matters or self.body is not None and self.body not in self.can_break) and not cannot_fail(self.c, value.sym):
            self.may_fail()

    def from_outside(self, marks):
        """In an "Imagine", only what was imagined before it tells of anything: the rest is the block's own question."""
        if marks.outside or not marks.imagined or not any(block.is_imagined for block in self.c.counterfactual_stack):
            return marks
        return replace(marks, imagined=False)

    def imagined_read(self):
        """The imagined value this sentence, or the nearest one round it, has read."""
        return next((value.text for record in reversed(self.records) for value in record.reads
                     if value.text and value.marks.imagined), None)

    def may_fail(self, record=None):
        """Something here can fail on what this expression or sentence has read, or on whether it is reached.
        That "Adapt" refuses a value is a real outcome."""
        self.note_body()
        callee, line = (None, None) if record is None else (self.only_calls(record), record.line)
        caught = self.c.flow.caught()
        if self.body is not None and callee is None and not caught:
            self.can_break.add(self.body)
        if self.adapting:
            return
        frames = self.c.flow.frames
        read = [frame.marks for frame in frames]
        if record is not None and frames and frames[-1].line is line:
            read[-1] = self.before_result(record, read[-1])
        for attempt in self.trying:
            for marks in read[attempt.depth:]:
                if marks.may_be_imagined:
                    attempt.failing |= self.if_it_can(callee, self.from_outside(marks), line)
        if caught:
            return
        failing = _marks.CLEAN
        for marks in read:
            if marks.may_be_imagined:
                failing |= self.from_outside(marks)
        failing = self.if_it_can(callee, failing, line)
        self.leaving(failing, record)
        owner = self.body
        if owner is not None:
            owner.failing.marks |= failing
            if owner.failing.marks.may_be_imagined:
                owner.failing.said = self.log[self.bodies[owner]:], f'whether "{self.c.verb.verb}" fails'

    @property
    def adapting(self):
        return any(record.line.tokens and record.line.tokens[0].is_word("adapt") for record in self.records)

    @property
    def body(self):
        """The summary of the verb being compiled, if any."""
        return None if self.c.verb is None else self.c.verb.summary

    def note_body(self):
        """A verb's body starts with the first promise or sentence read for it."""
        if self.body is not None:
            self.bodies.setdefault(self.body, len(self.log))

    def uses(self, callee):
        """A verb is used here, and may fail."""
        self.used.append((callee, self.c.line))
        if self.records:
            self.records[-1].asked = self.c.flow.here
        self.turns.uses(callee)
        if self.c.strand_scope is None:
            self.done_by.setdefault(id(self.c.verb), []).append(callee)
        failing = _marks.used(callee.summary.failing)
        for attempt in self.trying:
            attempt.failing |= failing
        if not self.c.flow.caught():
            self.leaving(failing)
            if self.body is not None:
                self.body.failing.marks |= failing
                self.leads_to.setdefault(self.body, []).append(callee)

    def before_result(self, record, marks):
        """What the sentence had read when it called a verb whose result it only names or ignores: the result
        comes after the verb is done, so it says nothing about whether the verb failed, or when it was done."""
        callee = None if record.asked is None else self.only_calls(record)
        plain = callee is not None
        if plain and _performs(record.line, callee.verb) and callee.summary not in self.c.flow.condition().via:
            record.asked = replace(record.asked, via=record.asked.via - {callee.summary})
        said = " ".join(token.low for token in record.line.tokens).rstrip(" .")
        named = " and let " in said and said.endswith(" be the result") or said.endswith(" and ignore the result")
        return record.asked if plain and named else marks

    def stores(self, plainly):
        """A sentence that only puts plain values in names of its own can fail only where a value in it does."""
        if self.records:
            record = self.records[-1]
            record.only_stores = plainly and record.only_stores is not False

    def only_calls(self, record):
        """The verb this sentence does, if doing it is all that can fail in it."""
        callees = [callee for callee, line in self.used[record.used:] if line is record.line]
        verb = getattr(callees[0], "verb", None) if len(callees) == 1 else None
        if not verb:
            return None
        if _performs(record.line, verb):
            return callees[0]
        plain = not any(token.is_punct("(") for token in record.line.tokens)
        return callees[0] if plain and record.line.text.strip().lower().startswith(verb) else None

    def if_it_can(self, callee, failing, line):
        """What these marks decide, if it turns out that the verb can fail at all."""
        if callee is None or not failing.may_be_imagined:
            return failing
        summary = self.failures.setdefault((id(line), callee.summary), _marks.Summary())
        summary.timing = True
        self.maybe.append((summary, callee, failing))
        return _marks.used(summary)

    def can_fail(self, callee):
        return (callee.summary not in self.bodies or callee.summary in self.can_break
                or callee.pre_line is not None or callee.post_line is not None
                or any(role.type not in PLAIN and role.type not in self.c.kinds for role in callee.params))

    def settle_failures(self):
        """Once every body is compiled: which verbs can fail at all, so that doing the others decides nothing."""
        changed = True
        while changed:
            changed = False
            for summary, callees in self.leads_to.items():
                if summary not in self.can_break and any(map(self.can_fail, callees)):
                    self.can_break.add(summary)
                    changed = True
        for summary, callee, failing in self.maybe:
            if self.can_fail(callee):
                summary.marks |= failing

    def leaving(self, failing, record=None):
        """A failure decided by these marks leaves the body from this sentence."""
        record = record or (self.records[-1] if self.records else None)
        if record is not None:
            record.failing |= failing

    def let_others_work(self):
        """Other work can run while this sentence is done. What it reads itself is read before that."""
        if self.records and not self.c.line.children:
            self.records[-1].lets_others_work = True
        else:
            private_flow.forget_checks(self.c)

    def waiting(self):
        if self.records:
            self.records[-1].waits = True
        if self.c.line.tokens and self.c.line.tokens[0].is_word("meanwhile"):
            return
        self.let_others_work()
        for attempt in self.trying:
            attempt.pauses = True
        if self.c.strand_scope is None:
            self.pausing.add(id(self.c.verb))

    def called(self, proc, args):
        """`args` are those of a privacy call site: {role: (private, from, roles, span, names, calls)}."""
        cause = Cause(self.c)
        self.turns.calls(proc, cause)
        if self.records:
            self.records[-1].calls.append((proc, args, cause))
        if self.now is not None:
            self.called_after.append((proc, self.now, self.c.line))

    def imagined_around(self, value):
        """Whether an imagined value is read here, or decides that this is reached."""
        return value.marks.may_be_imagined or any(frame.marks.may_be_imagined for frame in self.c.flow.frames)

    def replaces(self, binding, marks):
        """A variable gets a new value. Outside the block that made it, the old one may still stand once this block
        is over, because the block may not have run."""
        if binding.slot not in self.c.scope.names and self.replaced and id(binding) not in self.replaced[-1]:
            old = binding.marks
            if self.c.globals.names.get(binding.slot) is binding and binding.type not in self.c.kinds:
                self.c.dependencies.rests_on(("var", binding.slot, binding.name), old.deps, self.c.line)
                old = replace(old, deps=NOTHING)
            self.replaced[-1][id(binding)] = binding, old
        binding.marks = marks

    def enter_block(self):
        self.replaced.append({})
        self.turns.blocks.append([])
        record = self.records[-1] if self.records else None
        if record is None or not record.branches:
            return None
        self.now = record.start
        return record

    def leave_block(self, record):
        for binding, marks in self.replaced.pop().values():
            binding.marks = binding.marks | marks
        self.turns.blocks.pop()
        if record is not None:
            record.ends.append(self.now)

    @contextmanager
    def apart(self, verb=None):
        """A body with a timeline of its own: a detached strand's, or a verb's, which starts when it is called."""
        kept = self.now, self.watched, self.raced
        blocks, self.turns.blocks = self.turns.blocks, []
        if verb is not None:
            self.now, self.watched, self.raced = None, 0, 0
        try:
            yield
        finally:
            if verb is not None:
                verb.timing_end = self.now
            self.now, self.watched, self.raced = kept
            self.turns.blocks = blocks

    @contextmanager
    def strands(self, raced=True):
        """Each sentence directly inside starts when the block does; "raced" when the order they send in shows."""
        record = self.records[-1]
        record.parallel = record.strands = True
        self.raced += raced
        try:
            yield
        finally:
            self.raced -= raced
            record.parallel = False

    def round(self, line, together):
        """The start of any round of a loop, which comes after every round before it."""
        record = self.records[-1] if self.records else None
        if record is not None:
            record.strands = True
        moment = self.reached(line, [self.now], "round")
        if together:
            moment.raced = True
        if record is not None and record.waits:
            moment.cause = Cause(self.c, record.reads)
            moment.own |= self.c.flow.here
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
        attempt.summary = self.failures.get(attempt.key)
        if attempt.summary is None:
            attempt.summary = self.failures[attempt.key] = _marks.Summary()
            attempt.summary.timing = True
        attempt.mark = len(self.log)
        attempt.depth, attempt.failing = len(self.c.flow.frames), _marks.CLEAN
        self.trying = [each for each in self.trying if each.depth < attempt.depth] + [attempt]
        self.c.flow.read(_marks.used(attempt.summary))

    def pauses(self):
        """The sentence waits between its own blocks, as "Try up to ... times" does before what handles the failure."""
        self.now = self.moment(self.records[-1], [self.now], self.c.flow.frame.marks)

    def closes(self, attempt, timed, raced=False):
        """The block's outcome is known: note what it was decided by."""
        record = self.records[-1]
        self.trying = [each for each in self.trying if each.depth < attempt.depth]
        attempt.summary.marks = attempt.failing
        attempt.summary.said = (self.log[attempt.mark:], attempt.question or f"whether {quoted(attempt.line)} fails")
        if timed:
            before = record.ends if raced else [self.now]
            outcome = self.reached(attempt.line, before, "outcome")
            outcome.watched = True
            outcome.cause = Cause(self.c, record.reads)
            outcome.own |= self.from_outside(self.c.flow.frame.marks)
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
        self.settle_failures()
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

    def check_imagined_sends(self):
        """Refuse what strands started together send after an imagined wait: the order they send in shows it."""
        known, raced = {}, {moment.sent: moment for moment in self.moments if moment.holds_for("raced")}
        sent = [(line, name) for kind, line, _, _, names, _ in self.c.privacy_global_sinks if kind == "sink"
                for name in names & raced.keys()]
        sent += [(line, moment.sent) for proc, moment, line in self.called_after
                 if moment.sent in raced and getattr(proc, "actual_effects", None)]
        for line, name in sent:
            marks = _marks.used(raced[name].chain)
            if not _marks.comes_from_imagined(marks, known):
                continue
            cause = _marks.imagined_cause(marks)
            error = EnglishError(
                "This sentence sends outside in an order that depends on an imagined value"
                f"{': ' + cause if cause else ''}. Adapt it to reality first.",
                line, line.indent, max(1, len(line.text.strip())), teach="evidence", hint=_marks.TO_REALITY,
            )
            if self.c.lint is None:
                raise error
            self.c.lint.add(error, "error")

    def sleeps_here(self, line):
        """This sentence of a verb or a reaction waits for a time or a condition, not for an answer."""
        if self.c.verb is not None:
            self.sleeps.setdefault(id(self.c.verb), line)

    def starts_strand(self):
        """This sentence of a verb or a reaction starts work that goes on after it."""
        c = self.c
        owner = c.current_reaction_effects or c.verb
        if owner is not None:
            self.starters.setdefault(id(owner), c.line)

    def pauses_in(self, verbs):
        """Does any of these verbs wait, other than by starting work that goes on by itself?"""
        seen, waiting = set(), list(verbs)
        while waiting:
            verb = waiting.pop()
            if id(verb) in self.pausing:
                return True
            if id(verb) not in seen:
                seen.add(id(verb))
                waiting += self.done_by.get(id(verb), ())
        return False

    def check_strands_left_running(self):
        """Refuse work that would go on without the changes a "Try" that waits holds, or after losing a race."""
        if not self.starters:
            return
        for attempt in self.c.attempts:
            race = attempt.is_race
            if not race and (attempt.question or not attempt.pauses and not self.pauses_in(attempt.tried_calls)):
                continue
            ran = private_flow.reached(self.c, attempt.tried.changes, attempt.tried_calls)[1]
            found = next((item for item in ran if id(item) in self.starters), None)
            if found is None:
                continue
            start = self.starters[id(found)]
            verb = getattr(found, "verb", None)
            who = f'"{verb}"' if verb else "a reaction to what it changes"
            what = "The sentences here that don't finish first are given up" if race else \
                'This "Try" waits, so its changes are held until it ends'
            error = EnglishError(
                f'{what}, but {who} starts work with "Meanwhile" on line {start.number}, '
                "which would go on whatever happens here.", attempt.line, attempt.line.indent,
                max(1, len(attempt.line.text.strip())), teach="strand_place",
                hint=f'Move {who if verb else "that change"} before or after this block, or do its work with '
                     '"At the same time:".')
            if self.c.lint is None:
                raise error
            self.c.lint.add(error, "error")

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
                who = moment.cause.found(tainted, callable_taint, self.c.program_order)
                why = why or who and f"{who} {when}"
                roles |= moment.cause.roles
            for proc, args, cause in moment.calls:
                if not waits(proc):
                    continue
                who = cause.found(tainted, callable_taint, self.c.program_order)
                why = why or who and f"{who} {when}"
                roles |= cause.roles
                end = getattr(proc, "timing_end", None)
                if end is None:
                    continue
                why = why or end.why
                for role in (role for role in args if role in end.roles):
                    private, source, given, _, names, calls = args[role]
                    who = source if private and source else named(names, calls, tainted, callable_taint, self.c.program_order)
                    why = why or who and f"{who} {when}"
                    roles |= given
            if why != moment.why or roles != moment.roles:
                moment.why, moment.roles, changed = why, roles, True
            shown = self.shown(moment)
            for key, applies in ((moment.key, shown), (moment.sent, shown or moment.holds_for("raced"))):
                if why and applies and key not in tainted:
                    tainted[key], changed = why, True
        roles, turns = self.settle_roles(), self.turns.settle_roles()
        return roles or turns or changed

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

    def refusals(self, tainted, callable_taint):
        """Verbs called after a private moment that change public state or send, which no sentence there shows,
        and turns that private data decides."""
        yield from self.turns.refusals(tainted, callable_taint)
        for proc, moment, line in self.called_after:
            why = tainted.get(moment.key) or tainted.get(moment.sent)
            if why is not None and self.reveals(proc, moment.key in tainted):
                yield line, (f'Calling "{proc.verb}" here changes public state or sends outside, '
                             f"which would reveal private data: {why}.")
