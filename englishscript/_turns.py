"""Whether a turn changes anything decides whether "Whenever everything has settled" runs, and it must not tell of private data."""

from . import _private_flow as private_flow

SURE = ("set", "add", "subtract", "now")
PERHAPS = ("if", "when", "unless", "while", "for", "each", "every", "all")


class Change:
    """A sentence that changes something, itself or through a verb, and what decides whether and when it does."""

    def __init__(self, c, proc, cause):
        self.proc, self.cause, self.line = proc, cause, c.line
        self.moment, self.owner = c.timing.now, c.verb


class Turns:
    def __init__(self, c):
        self.c = c
        self.blocks = []
        self.found, self.ended, self.used = [], [], []
        self.opaque = False
        self.lasts = {}
        self._shows = self._loose = None

    @property
    def in_strand(self):
        return self.c.strand_scope is not None

    @property
    def at_once(self):
        """Is this in a reaction carried out at once? Something has changed already in its turn."""
        verb = self.c.verb
        return verb is not None and verb.verb == "whenever" and not self.in_strand

    @property
    def never_settled(self):
        """The program's own sentences before the first settled block are over when it is reached."""
        return self.c.verb is None and not self.in_strand and not self.c.settled_effects

    def is_real(self, key):
        c = self.c
        if c.example_block is not None or c.counterfactual_stack and not any(
                block.is_consider for block in c.counterfactual_stack):
            return False
        return key[0] != "var" or key[1] is not None and key[1].slot in c.globals.names

    def is_sure(self):
        """An earlier sentence of this block, or of one round it, has already changed something in the same turn."""
        return any(moment is self.c.timing.now for block in self.blocks for moment in block)

    def changes(self, key, cause):
        if not self.is_real(key):
            return
        self.note(None, cause)
        line = self.c.line
        if self.blocks and not line.children and line.tokens and line.tokens[0].is_word(*SURE) \
                and not any(token.is_word(*PERHAPS) for token in line.tokens):
            self.blocks[-1].append(self.c.timing.now)

    def calls(self, proc, cause):
        if self.is_real(("call",)):
            self.note(proc, cause)

    def note(self, proc, cause):
        if not (self.at_once or self.never_settled or self.is_sure()):
            self.found.append(Change(self.c, proc, cause))

    def uses(self, callee):
        if not self.at_once:
            self.used.append((self.c.verb, callee))

    def performs(self):
        self.opaque = self.opaque or not self.at_once

    def ends(self, line):
        """A sentence of the program itself is over, and so is its turn."""
        c = self.c
        if line.indent == 0 and c.verb is None and c.workout is None and c.settled_effects and c.timing.now is not None:
            self.ended.append((c.timing.now, line))

    def shows(self):
        """The first settled block that changes public state or sends, if any."""
        if self._shows is None:
            c = self.c
            self._shows = [effects for effects in c.settled_effects if self.reveals(effects)]
        return next(iter(self._shows), None)

    def reveals(self, effects):
        c = self.c
        changes, ran = private_flow.reached(c, effects.changes, [proc for proc, _ in effects.called_procs])
        return any(getattr(item, "actual_effects", None) or private_flow.charges(c, item, set())
                   for item in (effects, *ran)) or any(private_flow.is_public(c, key) for key, _, _ in changes)

    def outside_reactions(self):
        """The verbs that something other than a reaction carried out at once can use."""
        if self._loose is not None:
            return self._loose
        inner = {}
        for owner, callee in self.used:
            inner.setdefault(id(owner), []).append(callee)
        known = {id(callee) for _, callee in self.used}
        loose, waiting = set(), list(inner.keys() - known)
        while waiting:
            for callee in inner.get(waiting.pop(), ()):
                if id(callee) not in loose:
                    loose.add(id(callee))
                    waiting.append(id(callee))
        self._loose = loose
        return loose

    def matters(self, change, loose):
        owner = change.owner
        if owner is not None and getattr(owner, "summary", None) is not None and not self.opaque \
                and id(owner) not in loose and owner.verb not in ("meanwhile", "supervise worker", "whenever_async"):
            return False
        return change.proc is None or self.changes_something(change.proc)

    def changes_something(self, proc):
        if id(proc) not in self.lasts:
            self.lasts[id(proc)] = any(map(self.lasting, private_flow.reached(self.c, (), [proc])[0]))
        return self.lasts[id(proc)]

    def lasting(self, change):
        key = change[0]
        return key[0] != "var" or key[1] is not None and key[1].slot in self.c.globals.names

    def settle_roles(self):
        """A verb that changes something only for some values of what it is given shows them."""
        if self.shows() is None:
            return False
        more = False
        for change in self.found:
            owner, roles = change.owner, set(change.cause.roles)
            if change.moment is not None and self.c.timing.shown(change.moment):
                roles |= change.moment.roles
            if owner is None or not roles - set(owner.stored_roles) or not self.matters(change, self.outside_reactions()):
                continue
            for role in roles - set(owner.stored_roles):
                owner.stored_roles.add(role)
                owner.stored_role_info[role] = (f"what line {self.shows().line.number} does when everything has settled",
                                                change.line)
                more = True
        return more

    def refusals(self, tainted, callable_taint):
        settled = self.shows()
        if settled is None:
            return
        does = (f'sets off "Whenever everything has settled:" on line {settled.line.number}, which changes public state '
                "or sends outside, so it would reveal private data")
        loose = self.outside_reactions()
        for change in self.found:
            who = change.cause.found(tainted, callable_taint, self.c.program_order)
            when = None if change.moment is None else tainted.get(change.moment.key)
            if (who or when) and self.matters(change, loose):
                yield change.line, (
                    f"What changes here {does}: {when}." if when else
                    f"What changes here {does}: {who} decides whether anything changes. "
                    "In the same verb, first make a change that always happens.")
        for moment, line in self.ended:
            if (when := tainted.get(moment.key)) is not None:
                yield line, f"The end of this sentence {does}: {when}."
