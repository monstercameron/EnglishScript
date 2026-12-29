"""What exists while a program runs: things, the world, variables, formatting."""
from __future__ import annotations

import asyncio
import gc
import hashlib
import inspect
import math
import os
import re
import sys
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import date as _Date, timedelta as _TimeDelta
from fractions import Fraction
import json as _json

from .lexer import EnglishError, sentence_on
from ._allowance import charged_since, forget_charges, put_back_charges, refund
from ._intervals import Interval as _Interval
from ._real import RealValue
from . import _exact, _held_edits, _held_state, _named_work, _sandbox, _running_place, _tries
from ._step_changes import _now, _same as _untouched, keeps_ledger


@contextmanager
def no_digit_limit():
    """Let numbers of any length be read and said in full.

    Python refuses to turn an integer of more than 4,300 digits into text (or
    back) by default. Exact arithmetic can easily pass that, so the limit is
    lifted while a program compiles or runs, and put back afterwards.
    """
    get = getattr(sys, "get_int_max_str_digits", None)
    if get is None:  # Python before 3.11 has no limit
        yield
        return
    saved = get()
    sys.set_int_max_str_digits(0)
    try:
        yield
    finally:
        sys.set_int_max_str_digits(saved)


@contextmanager
def unhurried_collection():
    """Look for unused objects less often. Nearly all that compiling makes is kept until it is done."""
    saved = gc.get_threshold()
    if not 0 < saved[0] < COMPILING_COLLECTION:
        yield
        return
    gc.set_threshold(COMPILING_COLLECTION, *saved[1:])
    try:
        yield
    finally:
        gc.set_threshold(*saved)


COMPILING_COLLECTION = 10_000
REACTION_LIMIT = 200
ANSWERS = ("\0relations", None)  # where World.indexes keeps the relations already worked out
RECURSION_LIMIT = 20_000
BUILTIN_CURRENCIES = {
    "USD": ("$", 2),
    "EUR": ("€", 2),
    "GBP": ("£", 2),
    "JPY": ("¥", 0),
    "CAD": (None, 2),
    "AUD": (None, 2),
    "CHF": (None, 2),
}
_ACTIVE_CURRENCIES = ContextVar("_ACTIVE_CURRENCIES", default=BUILTIN_CURRENCIES)


class Currencies(dict):
    """The currencies a program knows, and what type each field of its records and choices holds."""

    records = {}
    choices = {}
    bases = {}

    def copy(self):
        other = Currencies(self)
        other.records, other.choices, other.bases = self.records, self.choices, self.bases
        return other


def active_currencies():
    return _ACTIVE_CURRENCIES.get()


@contextmanager
def using_currencies(currencies):
    if currencies is None:
        yield
        return
    tok = _ACTIVE_CURRENCIES.set(currencies)
    try:
        yield
    finally:
        _ACTIVE_CURRENCIES.reset(tok)


def is_currency_type(type_):
    plain = type_.rstrip("?")
    return plain == "money" or plain in active_currencies()


def currency_code(type_):
    plain = type_.rstrip("?")
    return "USD" if plain == "money" else plain


def _splitmix64_step(state):
    state = (state + 0x9E3779B97F4A7C15) & 0xFFFFFFFFFFFFFFFF
    z = state
    z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & 0xFFFFFFFFFFFFFFFF
    z = (z ^ (z >> 31)) & 0xFFFFFFFFFFFFFFFF
    return state, z


def split_rng_state(base_state, index):
    state = (base_state + ((index + 1) * 0x9E3779B97F4A7C15)) & 0xFFFFFFFFFFFFFFFF
    _, mixed = _splitmix64_step(state)
    return mixed


def advance_rng_state(base_state, count):
    state = (base_state ^ (((count + 1) * 0xBF58476D1CE4E5B9) & 0xFFFFFFFFFFFFFFFF)) & 0xFFFFFFFFFFFFFFFF
    next_state, _ = _splitmix64_step(state)
    return next_state


def _seed_to_u64(seed):
    if isinstance(seed, str):
        return int.from_bytes(hashlib.sha256(seed.encode("utf-8")).digest()[:8], "big")
    return int(seed) & 0xFFFFFFFFFFFFFFFF


class _Signal(Exception):
    """Not an error: how Stop, Skip, The answer is and End the program leave a block."""


class _EndProgram(_Signal):
    def __init__(self, status=0):
        super().__init__()
        self.status = int(status)


class GivenUp(BaseException):
    """Thrown into a strand that is given up at its wait, so that its "Either way:" is carried out."""


class Example:
    """A "For example" sentence reached while testing (Program.test)."""

    __slots__ = ("file", "line", "sentence", "held", "fact")

    def __init__(self, file, line, sentence, held, fact):
        self.file = file  # the chapter's file, or None for the program's own
        self.line = line  # its line number
        self.sentence = sentence  # as written
        self.held = held  # did it hold?
        self.fact = fact  # when it didn't: "In fact, ...", if that can be said; otherwise None

    def __repr__(self):
        return f"<Example line {self.line}: {'held' if self.held else 'did not hold'}>"


class Thing:
    """One instance of a kind, e.g. the dragon called Smaug.

    `serial` counts every thing made in a run, across all kinds, from 1, in the
    order they were made. A failed "Try" does not put the count back, so a
    serial is never given twice in one run.
    """

    __slots__ = ("kind", "name", "fields", "marks", "removed", "serial")

    def __init__(self, kind, name, fields, marks=(), serial=0):
        self.kind = kind
        self.name = name
        self.fields = fields
        self.marks = set(marks)  # stored adjectives that are "yes"
        self.removed = False
        self.serial = serial

    def __repr__(self):
        return f"<{self.kind} {self.name}>"


class ProviderValue:
    __slots__ = ("name", "contract", "verbs", "workouts")

    def __init__(self, name, contract, verbs, workouts):
        self.name = name
        self.contract = contract
        self.verbs = verbs
        self.workouts = workouts

    def __str__(self):
        return self.name

    def __repr__(self):
        return f"<{self.contract} {self.name}>"


class VerbValue:
    __slots__ = ("name", "fn", "ret_type", "pure", "verb", "waits")

    def __init__(self, name, fn, ret_type=None, pure=False, verb=None, waits=None):
        self.name = name
        self.fn = fn
        self.ret_type = ret_type
        self.pure = pure
        self.verb = verb if verb is not None else id(self)
        self.waits = waits

    def __eq__(self, other):
        return isinstance(other, VerbValue) and self.verb == other.verb

    def __hash__(self):
        return hash(self.verb)

    def __str__(self):
        return self.name

    def __repr__(self):
        return f"<verb {self.name}>"


def join(items):
    items = list(items)
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]


def alive(thing):
    """The thing itself, or a problem if it has been removed."""
    if type(thing) is Thing and not thing.removed:
        return thing
    if isinstance(thing, RecordValue):
        return thing
    if thing.removed:
        raise EnglishError(f"{thing.name} has been removed, so it can't be used any more.",
                           stage="run", recoverable=True, teach="removed",
                           hint="Check that it is still there before using it, or stop using it once it is removed.")
    return thing


class GoneName(EnglishError, KeyError):
    """A name made after the snapshot that the world was put back to."""

    def __init__(self, name):
        super().__init__(f'"{name}" was made after the snapshot that the world was put back to, so it isn\'t there any more.',
                         stage="run", recoverable=True, teach="removed",
                         hint="Take the snapshot after it is made, or make it again before using it.")


def named(world, slot):
    """The thing that a name stands for."""
    try:
        return world.named[slot]
    except KeyError:
        raise GoneName(slot) from None


class NumberTooLong(Exception):
    """A sampled case stored a number too long to go on with."""


class Env:
    """A chain of variable tables. The root one holds the globals."""

    __slots__ = ("vars", "parent", "world", "provenance")

    def __init__(self, parent, world=None):
        self.vars = {}
        self.parent = parent
        self.world = world if world is not None else parent.world
        self.provenance = {}

    def get(self, name):
        env = self
        while env is not None:
            if name in env.vars:
                return env.vars[name]
            env = env.parent
        raise GoneName(name)

    def set(self, name, value):
        bits = self.world.number_bits
        if bits is not None and (
                isinstance(value, Fraction) and value.numerator.bit_length() + value.denominator.bit_length() > bits
                or isinstance(value, (str, tuple)) and len(value) > _sandbox.MOST_LENGTH):
            raise NumberTooLong
        env = self
        while env is not None:
            if name in env.vars:
                if self.world.hold is not None and env.parent is not None:
                    self.world.hold.locals.append((env, name, env.vars[name], value))
                env.vars[name] = value
                return
            env = env.parent
        raise GoneName(name)


def read_line(prompt):
    """The default way to ask: print the prompt and read a line. None at the end of input."""
    try:
        return input(prompt + " ")
    except EOFError:
        print()
        return None


class Reaction:
    """One "Whenever" sentence, once it has been reached."""

    __slots__ = ("kind", "adjective", "test", "becomes", "thing", "run", "text", "local", "line", "word", "owner_id", "handler_snapshot",
                 "effects", "lasts", "first")

    def __init__(self, kind, adjective, test, becomes, thing, run, text, local=False, line=None, word=None, owner_id=None,
                 handler_snapshot=None, effects=None, lasts=None, first=None):
        self.lasts = lasts
        self.first = first
        self.effects = effects
        self.line = line
        self.word = word
        self.local = local
        self.kind = kind
        self.adjective = adjective
        self.test = test
        self.becomes = becomes
        self.thing = thing
        self.run = run
        self.text = text
        self.owner_id = owner_id
        self.handler_snapshot = handler_snapshot

    def watches(self):
        target = ("part", id(self.thing)) if isinstance(self.thing, Thing) else self.thing
        return (self.kind, self.adjective, target)


class _HandlerFrame:
    __slots__ = ("handler", "identity")

    def __init__(self, handler, identity):
        self.handler = handler
        self.identity = identity


class World:
    pairing = False
    number_bits = None

    def __init__(self, out=print, ask=None, model=None, judge=None, judges=None, web=None, *,
                 err=None, cli_args=(), blocked_env=(), seed=None, testing=False):
        self._out = out
        self.output_buffer = None
        self.err = err if err is not None else (lambda text: print(text, file=sys.stderr))
        self.cli_args = tuple(str(a) for a in cli_args)
        self.blocked_env = frozenset(
            str(k).casefold() if sys.platform == "win32" else str(k) for k in blocked_env
        )
        if seed is None:
            seed = 0 if testing else int.from_bytes(os.urandom(8), "big")
        self.random_seed = seed
        self.rng_state = _seed_to_u64(seed)
        self.max_threads = None
        self._gil_warning_emitted = False
        self._fraction_cls = Fraction
        self.exit_status = 0
        self.ask = ask if ask is not None else read_line
        self.model = model
        self.judge = judge
        self.judges = judges
        self.web = web
        # Every answer a model has given in this run, by its question: the same question about
        # the same state is asked once. Outside the world: a failed "Try" does not forget them, though
        # its next attempt asks again.
        self.answers = _tries.Answers(self)
        self.things = {}  # kind -> [Thing], in order of creation; removed things leave
        self.named = {}  # lowercased name -> Thing
        self.made = {}  # kind -> how many have been made, for default names
        self.libraries = {}  # library name -> that library's own state (outside the world)
        self.globals = Env(None, self)
        self.examples = 0
        self.find_certificates = []
        self.depth = 0
        self.serials = 0  # how many things have been made, of every kind (Thing.serial)
        self.project = None
        self.reactions = []  # [Reaction], in the order written, from when each "Whenever" is reached
        self.reacting = 0  # how deeply reactions are nested
        self.chain = []  # (the reaction's sentence, the thing's name) of each reaction being carried out
        self.settlers = []  # [(Line, run(world))]: each "Whenever everything has settled", once reached
        self.keepers = []  # [(Line, keep(world) -> [what changed])]: each "Keep" sentence, once reached
        self.on_step = []
        self.scripts = {}
        self.asker = None  # the strand whose question is being put to a person
        self.observations = []
        self.questions_asked = {}
        self.changed = False  # has the turn being carried out changed anything?
        self.settling = False  # is a settled block being carried out?
        self.rules = {}
        self.keeps_history = False  # is any of the rules about what a thing was before?
        self.searches = []  # the questions about relations being worked out, outermost first
        self.past = {}  # (id of the rule, serial of the thing) -> what the rule remembers
        self.unique_rules = []
        self.unique_index = {}
        self.superkinds = {}
        self.busy = False
        self.ended = False  # did the program end ("End the program.", or a problem)?
        self.testing = None  # with --test: [Example], every "For example" reached, held or not
        self.trace = None  # with --trace: fn(depth, file, line, sentence, cause) for each sentence carried out
        # (kind, property) -> {value: [Thing], in the order made}: built the first time a
        # group is filtered by "whose <property> is <value>", and kept right through every
        # change (see `changed_field`). Anything that changes things in another way (a
        # failed Try putting things back, an event, a library's verb) throws them away.
        self.indexes = {}
        self.strands = None  # Strands, while a program that waits or does things at once runs
        self.hold = None  # the held changes of the strand being carried out (HeldChanges), or None
        self.awaiting = False  # may a question be waited for (_NeedAnswer) rather than asked at once?
        self.given = {}  # answers waited for, kept for the sentence that is carried out again
        self.thing_parts = {}
        self.component_slots = {}
        self.kept_owners = {}
        self.kept_order = {}
        self.kept_lists = {}
        self._building_component = []
        self.reaction_strands = {}
        self.lasting = {}  # (id of the reaction, serial of the thing) -> the count that began when it came to fit
        self.on_async_error = None
        self.handler_stacks = {}
        self._next_handler_identity = 0
        self.actor_stack = []
        self.authorizations = []
        self.grants_made = 0
        self.supervisors = {}
        self.model_tainted = False
        self.in_test_mode = bool(testing)
        self.offline_from_caller = False
        self.sandboxed = False
        self.sandbox_shelf = None
        self.hosted = 0
        self.today_override = None
        self.assumptions = {}
        self.formal_assumptions = []
        self.revisions = {}
        self.pending_swaps = {}
        self.revision_compiler = None
        self.revision_previous = {}
        self.revision_trials = {}
        self.revision_rollback_reasons = {}
        self.live_upgrades = None
        self.code_epoch = 0
        self.revision_fuel = None
        self.replay_log = None
        self.replay_reports = []
        self.replaying = 0
        self.external_spend = {}
        self.charges = {}
        self.has_origins = False
        self.allowance_stack = []
        self.confirmed_caches = {}
        self.provenance_log = {}
        self.beliefs = {}
        self.belief_clock = 0
        self.trace_stack = []
        self.last_workout_trace = None
        self.trace_transcript = None
        self.tool_traces = []
        self.places = None
        self.location_ledger = {}
        self.location_committed = [None, None]
        self.location_open = None
        self.location_tries = []
        self.location_place = None
        self.location_try_seq = 0

    def asked_about(self, channel, what):
        counts = self.questions_asked.setdefault(channel, {})
        counts[what] = counts.get(what, 0) + 1

    def active_handler(self, ability):
        stack = self.handler_stacks.get(ability)
        return stack[-1].handler if stack else None

    def consume_revision_step(self):
        if self.sandboxed:
            _sandbox.step()
        strand = self.strands.current if self.strands is not None else None
        target = strand if strand is not None else self
        remaining = target.revision_fuel
        if remaining is None:
            return
        target.revision_fuel = remaining - 1
        if target.revision_fuel < 0:
            raise EnglishError(
                "A verified revision exceeded its deterministic step allowance.",
                stage="run", recoverable=False, teach="loop_limit",
            )

    def out(self, text):
        if self.output_buffer is None:
            self._out(text)
        else:
            self.output_buffer.append(text)

    def push_handler(self, ability, handler):
        self._next_handler_identity += 1
        frame = _HandlerFrame(handler, self._next_handler_identity)
        self.handler_stacks.setdefault(ability, []).append(frame)

    def pop_handler(self, ability):
        stack = self.handler_stacks.get(ability)
        if stack:
            stack.pop()

    def snapshot_handlers(self):
        return {k: list(v) for k, v in self.handler_stacks.items() if v}

    def handler_identity(self, ability):
        stack = self.handler_stacks.get(ability)
        return stack[-1].identity if stack else None

    def check_formal_assumptions(self, line=None):
        for name, check_fn, decl_line in () if self.pairing else self.formal_assumptions:
            if not check_fn(self):
                raise EnglishError(
                    f'The formal assumption "{name}" no longer holds.',
                    line or decl_line,
                    stage="run",
                    recoverable=True,
                    teach="broken_assumption",
                )

    def _commit_pending_swaps(self):
        if not self.pending_swaps:
            return
        from ._revision import revision_record_is_intact, revision_slots_are_intact

        if not isinstance(self.pending_swaps, dict):
            raise EnglishError("The pending code swaps are damaged; none were applied.", stage="run")
        pending = tuple(self.pending_swaps.items())
        if any(not isinstance(slot_id, str) or isinstance(rev_id, bool) or not isinstance(rev_id, int)
               for slot_id, rev_id in pending):
            raise EnglishError("I could not match a verb or revision. No revisions changed.",
                               stage="run")
        if isinstance(self.code_epoch, bool) or not isinstance(self.code_epoch, int) or self.code_epoch < 0:
            raise EnglishError("The code revision epoch is damaged; none were applied.", stage="run")
        checked_switch_epochs = getattr(self, "_checked_rules_switch_epochs", None)
        if checked_switch_epochs is not None and (
            type(checked_switch_epochs) is not dict
            or any(type(slot_id) is not str or type(epoch) is not int or epoch < 0
                   for slot_id, epoch in checked_switch_epochs.items())
        ):
            raise EnglishError("The checked-rule revision history is damaged; none were applied.", stage="run")
        if not revision_slots_are_intact(self):
            raise EnglishError("The pending code swaps are damaged; none were applied.", stage="run")

        swaps = []
        events = []
        for offset, (slot_id, rev_id) in enumerate(pending, 1):
            slot = self.revisions.get(slot_id)
            record = slot.revisions.get(rev_id) if slot is not None else None
            if slot is None or not revision_record_is_intact(slot, rev_id, record):
                raise EnglishError("A pending code swap points to a missing or damaged revision; none were applied.",
                                   stage="run")
            implementation = record["implementation"]
            swaps.append((slot_id, rev_id))
            event = {
                "slot_id": slot_id,
                "epoch": self.code_epoch + offset,
                "contract_sha256": implementation.contract_sha256,
                "source_sha256": implementation.candidate_sha256,
                "old_revision": slot.active_rev,
                "new_revision": rev_id,
            }
            if self.strands is not None:
                event["at"] = self.strands.now()
            events.append(event)

        ledger = getattr(self, "revision_ledger", None)
        transcript = self.trace_transcript
        prepared_transcript = None
        transcript_is_prepared = False
        if transcript is not None and ledger is not None:
            raise EnglishError(
                "A revision ledger and a transcript cannot be used together for code swaps; none were applied.",
                stage="run",
            )
        elif transcript is not None and callable(getattr(transcript, "prepare_code_swaps", None)):
            prepared_transcript = transcript.prepare_code_swaps(tuple(events))
            transcript_is_prepared = True

        if ledger is not None:
            commit = getattr(ledger, "commit", None)
            if not callable(commit):
                raise EnglishError("The revision ledger cannot commit this batch; none were applied.", stage="run")
            commit(self, tuple(swaps))

        if transcript is not None:
            if transcript_is_prepared:
                transcript.commit_prepared_code_swaps(prepared_transcript)
            else:
                record_batch = getattr(transcript, "record_code_swaps", None)
                if callable(record_batch):
                    record_batch(tuple(events))
                elif callable(getattr(transcript, "record_code_swap", None)):
                    if len(events) > 1:
                        raise EnglishError(
                            "A multi-slot code swap needs an atomic transcript batch; none were applied.",
                            stage="run",
                        )
                    for event in events:
                        transcript.record_code_swap(event["slot_id"], event["new_revision"], event["epoch"])

        for slot_id, rev_id in pending:
            slot = self.revisions[slot_id]
            if slot.active_rev != rev_id:
                if checked_switch_epochs is not None:
                    checked_switch_epochs[slot_id] = checked_switch_epochs.get(slot_id, 0) + 1
                checked_rules = getattr(self, "_checked_rules_active", None)
                if type(checked_rules) is dict:
                    for name, active_rule in tuple(checked_rules.items()):
                        if getattr(active_rule, "target", None) == slot_id:
                            del checked_rules[name]
                            self._checked_rules_epoch += 1
            slot.active_rev = rev_id
        self.code_epoch += len(pending)
        self.pending_swaps.clear()
        from .native.jit import reconcile_world_jit
        reconcile_world_jit(self)

    @property
    def offline(self):
        return self.testing is not None or self.in_test_mode or self.offline_from_caller or self.sandboxed

    def may_write(self, what):
        if self.sandboxed:
            raise EnglishError(f"A program run by the sandbox cannot {what}.", stage="run", recoverable=True,
                               teach="file")
        return not self.offline

    def current_auth_date(self):
        if self.in_test_mode or (self.strands is not None and self.strands.simulated):
            return today_date(self)
        return _Date.today()

    def grant_authorization(self, grantor, grantee, verb_name, limit=None, currency=None, until=None, line=None):
        if self.model_tainted:
            raise EnglishError(
                "A model cannot grant or change authorizations.",
                line, stage="run", recoverable=True, teach="unauthorized_action",
            )
        if self.actor_stack:
            if any(frame is not grantor for frame in self.actor_stack):
                active = self.actor_stack[-1]
                aname = getattr(active, "name", str(active))
                gname = getattr(grantor, "name", str(grantor))
                raise EnglishError(
                    f"{aname} cannot grant authorization on behalf of {gname}.",
                    line, stage="run", recoverable=True, teach="unauthorized_action",
                )
        if limit is not None and limit < 0:
            raise EnglishError(
                "An authorization limit cannot be negative.",
                line, stage="run", recoverable=True, teach="unauthorized_action",
            )
        self.grants_made += 1
        self.authorizations.append({
            "number": self.grants_made,
            "grantor": grantor,
            "grantee": grantee,
            "verb": verb_name,
            "limit": limit,
            "remaining": limit,
            "currency": currency,
            "until": until,
            "revoked": False,
        })

    def revoke_authorization(self, grantor, grantee, verb_name, line=None):
        if self.model_tainted:
            raise EnglishError(
                "A model cannot revoke authorizations.",
                line, stage="run", recoverable=True, teach="unauthorized_action",
            )
        if self.actor_stack:
            for active in self.actor_stack:
                if active is not grantor and active is not grantee:
                    aname = getattr(active, "name", str(active))
                    raise EnglishError(
                        f"{aname} is not allowed to revoke that authorization.",
                        line, stage="run", recoverable=True, teach="unauthorized_action",
                    )
        for grant in self.authorizations:
            if grant["grantor"] is grantor and grant["grantee"] is grantee and grant["verb"] == verb_name:
                grant["revoked"] = True

    def report_async_error(self, error):
        message = getattr(error, "message", None) or str(error)
        if self.on_async_error is not None:
            self.on_async_error(error, message)
        else:
            self.out(f"That could not be done: {message}")

    def new_serial(self):
        self.serials += 1
        return self.serials

    def heard(self, what, *said):
        told = getattr(self.trace, what, None)
        if told is not None:
            return told(*said)

    def traced(self, line, cause=None, cause_signal=None):
        """Tell the trace (Program.run's `trace`) that the sentence on `line` is being
        carried out: (depth, file, line number, sentence, cause). The depth is how far
        the line is indented, plus the verbs, worked-out values and reactions it is in."""
        unit = getattr(line, "unit", None)
        if line.library:
            file = f"the {line.library} library"
        elif unit is not None and getattr(unit, "kind", None) == "chapter":
            file = unit.file
        else:
            file = None
        depth = getattr(line, "level", 0) + self.depth + self.reacting
        observe_cause = getattr(self.trace, "observe_cause", None)
        if cause_signal is not None and callable(observe_cause):
            observe_cause(cause_signal)
        said = sentence_on(line)
        if said != line.text.strip():
            origin = line.original_at(None)
            if origin is not None and origin.synthetic:
                return
        self.trace(depth, file, line.number, said, cause)

    # Finding things by a stored property, without a search ---------------------

    @staticmethod
    def _key(value):
        """What a value is indexed under: a thing by itself, anything else by its value."""
        return ("thing", id(value)) if isinstance(value, Thing) else value

    def lookup(self, kind, name, value):
        """The things of `kind` whose stored property `name` is `value`, in the order made."""
        index = self.indexes.get((kind, name))
        if index is None:
            index = self.indexes[(kind, name)] = {}
            for thing in self.things.get(kind, ()):
                index.setdefault(self._key(thing.fields[name]), []).append(thing)
        return index.get(self._key(value), ())

    def ancestors(self, kind):
        if kind is not None and self.superkinds.get(kind) is None:
            return (kind,)
        chain = []
        cur = kind
        while cur is not None:
            chain.append(cur)
            cur = self.superkinds.get(cur)
        return tuple(chain)

    def is_kind(self, thing, kind):
        if kind == "\0thing":
            return not thing.kind.startswith("\0facts:")
        return kind in self.ancestors(thing.kind)

    def rules_for(self, kind):
        found = []
        if not self.rules:
            return found
        for k in self.ancestors(kind):
            found.extend(self.rules.get(k, ()))
        return found

    def remember(self, thing):
        """Once a change to `thing` stands, keep what the rules about its history need."""
        if self.keeps_history:
            for rule in self.rules_for(thing.kind):
                keep = getattr(rule, "remember", None)
                if keep is not None:
                    key = (id(rule), thing.serial)
                    self.past[key] = keep(self, thing, self.past.get(key))

    def remember_changes(self, states):
        if self.keeps_history:
            before = {id(thing): (fields, marks) for thing, fields, marks, _ in states}
            for items in list(self.things.values()):
                for thing in items:
                    old = before.get(id(thing))
                    if old is None or old[1] != thing.marks or not _untouched(thing.fields, old[0]):
                        self.remember(thing)

    def mark(self, thing, mark, on):
        """Give `thing` a stored adjective, or take it away, unless its history rules it out."""
        before = set(thing.marks)
        (thing.marks.add if on else thing.marks.discard)(mark)
        self.indexes.pop(ANSWERS, None)
        if self.keeps_history and thing.marks != before:
            for rule in self.rules_for(thing.kind):
                if hasattr(rule, "remember") and not rule.fn(self, thing):
                    thing.marks = before
                    raise EnglishError(f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       hint=f"(It was {thing.name} that would change.)", teach="rule_broken")
            self.remember(thing)

    def base_kind(self, kind, choices):
        while kind is not None:
            if kind in choices:
                return kind
            kind = self.superkinds.get(kind)
        return None

    def changed_field(self, thing, name, old):
        self.indexes.pop(ANSWERS, None)
        for kind in self.ancestors(thing.kind):
            index = self.indexes.get((kind, name))
            if index is None:
                continue
            bucket = index.get(self._key(old))
            if bucket is not None and thing in bucket:
                bucket.remove(thing)
            bucket = index.setdefault(self._key(thing.fields[name]), [])
            at = len(bucket)
            while at > 0 and bucket[at - 1].serial > thing.serial:
                at -= 1
            bucket.insert(at, thing)

    def added(self, thing):
        self.indexes.pop(ANSWERS, None)
        kinds = set(self.ancestors(thing.kind))
        for (kind, name), index in self.indexes.items():
            if kind in kinds:
                index.setdefault(self._key(thing.fields[name]), []).append(thing)

    def dropped(self, thing):
        self.indexes.pop(ANSWERS, None)
        kinds = set(self.ancestors(thing.kind))
        for (kind, name), index in self.indexes.items():
            if kind in kinds:
                bucket = index.get(self._key(thing.fields[name]))
                if bucket is not None and thing in bucket:
                    bucket.remove(thing)

    def snapshot(self, env, extra_things=()):
        """Everything a failed "Try" must put back. Returns a function that does it."""
        restore = self._snapshot(env, extra_things=extra_things)[0]
        hold = self.hold
        if hold is None:
            return restore
        adds, sets, fired, later = dict(hold.adds), set(hold.sets), set(hold.fired), len(hold.later)
        stale, clashes, undone = dict(hold.stale), set(hold.clashes), len(hold.undone)
        edits = {key: list(made) for key, made in hold.edits.items()}
        derived, brought = set(hold.derived), dict(hold.brought)

        def put_back():
            restore()
            hold.adds, hold.sets, hold.fired, hold.stale = dict(adds), set(sets), set(fired), dict(stale)
            hold.edits, hold.clashes = {key: list(made) for key, made in edits.items()}, set(clashes)
            hold.derived, hold.brought = set(derived), dict(brought)
            del hold.later[later:]
            del hold.undone[undone:]
        return put_back

    def imagined(self, env, extra_things=()):
        """As `snapshot`, for a block that only tries something out: what it carried out never happened either."""
        restore, put_back = self.snapshot(env, extra_things=extra_things), self.carried_out()
        charges = dict(self.charges)

        def forget():
            restore()
            put_back()
            forget_charges(self, charges)
        return forget

    def carried_out(self):
        """What a failed "Try" keeps: the compensations carried out and the calls counted. Returns a function that puts it back."""
        steps = getattr(self, "undo_steps", {})
        records = {name: (record, {**vars(record), "compensated_log": list(record.compensated_log)})
                   for name, record in steps.items()}
        trials = [(trial, dict(vars(trial))) for trial in self.revision_trials.values()]

        def put_back():
            for name in [name for name in getattr(self, "undo_steps", {}) if name not in records]:
                del self.undo_steps[name]
            for name, (record, was) in records.items():
                vars(record).update(was, compensated_log=list(was["compensated_log"]))
                self.undo_steps[name] = record
            for trial, was in trials:
                vars(trial).update(was)
        return put_back

    def _snapshot(self, env, extra_things=()):
        """(restore, states): a function that puts everything back, and each
        thing with the fields, marks and removal it had.

        Values are never changed in place (lists are tuples), so copying each
        table one level deep is enough. The serial count is not put back.
        """
        things = {kind: list(items) for kind, items in self.things.items()}
        every = {id(thing): thing for items in things.values() for thing in items}
        for thing in extra_things:
            every[id(thing)] = thing
        states = [(thing, thing.fields.copy(), set(thing.marks), thing.removed) for thing in every.values()]
        tables = []
        while env is not None:
            tables.append((env, dict(env.vars), dict(env.provenance)))
            env = env.parent
        made = dict(self.made)
        named = dict(self.named)
        thing_parts = {k: list(v) for k, v in self.thing_parts.items()}
        component_slots = {k: dict(v) for k, v in self.component_slots.items()}
        kept_owners = {k: list(v) for k, v in self.kept_owners.items()}
        kept_order = dict(self.kept_order)
        kept_lists = {k: dict(v) for k, v in self.kept_lists.items()}
        keepers = list(self.keepers)
        reactions = list(self.reactions)
        settlers = list(self.settlers)
        lasting = dict(self.lasting)
        past = dict(self.past)
        unique_rules = list(self.unique_rules)
        unique_index = {k: dict(v) for k, v in self.unique_index.items()}
        rng_state = self.rng_state
        random_seed = self.random_seed
        changed = self.changed
        today_override = self.today_override
        authorizations = [dict(g) for g in self.authorizations]
        assumptions = dict(self.assumptions)
        formal_assumptions = list(self.formal_assumptions)
        confirmed_caches = {k: dict(v) for k, v in self.confirmed_caches.items()}
        provenance_log = dict(self.provenance_log)
        beliefs = dict(self.beliefs)
        belief_clock = self.belief_clock
        allowance_stack = list(self.allowance_stack)
        find_certificates = list(self.find_certificates)
        charges = dict(self.charges)
        undo_steps = {name: (step, step.reversed_done, step.reversed_log)
                      for name, step in getattr(self, "undo_steps", {}).items()}
        from ._retention import expiry_state
        retention_expiry = expiry_state(self)
        replay_mark = self.replay_log.mark() if self.replay_log is not None else None
        begun = 0 if self.strands is None else self.strands.count
        crossed = self.location_committed

        def restore():
            if self.strands is not None:
                self.strands.put_back(begun)
            self.indexes = {}
            self.things = {kind: list(items) for kind, items in things.items()}
            self.named = dict(named)
            for thing, fields, marks, removed in states:
                thing.fields, thing.marks, thing.removed = dict(fields), set(marks), removed
            for table, values, provs in tables:
                table.vars.clear()
                table.vars.update(values)
                table.provenance.clear()
                table.provenance.update(provs)
            self.made = dict(made)
            self.thing_parts = {k: list(v) for k, v in thing_parts.items()}
            self.component_slots = {k: dict(v) for k, v in component_slots.items()}
            self.kept_owners = {k: list(v) for k, v in kept_owners.items()}
            self.kept_order = dict(kept_order)
            self.kept_lists = {k: dict(v) for k, v in kept_lists.items()}
            self.keepers = list(keepers)
            self.reactions = list(reactions)
            self.settlers = list(settlers)
            self.lasting = dict(lasting)
            self.past = dict(past)
            self.unique_rules = list(unique_rules)
            self.unique_index = {k: dict(v) for k, v in unique_index.items()}
            self.rng_state = rng_state
            self.random_seed = random_seed
            self.changed = changed
            self.today_override = today_override
            self.authorizations = [dict(g) for g in authorizations]
            put_back_charges(self, charges)
            self.assumptions = dict(assumptions)
            self.formal_assumptions = list(formal_assumptions)
            self.confirmed_caches = {k: dict(v) for k, v in confirmed_caches.items()}
            self.provenance_log = dict(provenance_log)
            self.beliefs = dict(beliefs)
            self.belief_clock = belief_clock
            self.allowance_stack = list(allowance_stack)
            self.find_certificates[:] = find_certificates
            if replay_mark is not None:
                self.replay_log.back(replay_mark)
            cur_undo = getattr(self, "undo_steps", None)
            if cur_undo is not None:
                for k in list(cur_undo):
                    if k not in undo_steps and not _step_leaves_effects(cur_undo[k]):
                        del cur_undo[k]
                for k, (step, reversed_done, reversed_log) in undo_steps.items():
                    step.reversed_done, step.reversed_log = reversed_done, reversed_log
                    if cur_undo.get(k) is None or not _step_leaves_effects(cur_undo[k]):
                        cur_undo[k] = step
            from ._retention import restore_expiry_state
            restore_expiry_state(self, retention_expiry)
            from ._retention import redact_forgotten
            redact_forgotten(self)
            if crossed[1] is not None:
                from ._crossings_done import put_back
                put_back(self, crossed)
        return restore, states

    def seed_random(self, seed):
        self.random_seed = seed
        self.rng_state = _seed_to_u64(seed)

    def next_u64(self):
        self.rng_state, z = _splitmix64_step(self.rng_state)
        return z

    def next_below(self, span):
        if span <= 1:
            return 0
        limit = (1 << 64) - ((1 << 64) % span)
        while True:
            z = self.next_u64()
            if z < limit:
                return z % span

    def draw_int(self, lo, hi):
        if lo.denominator != 1 or hi.denominator != 1:
            raise EnglishError(
                'The ends of "Draw a whole number from ... to ..." must be whole numbers.',
                stage="run", recoverable=True, teach="rounding",
            )
        lo_i, hi_i = int(lo), int(hi)
        if lo_i > hi_i:
            raise EnglishError(
                f"The first number ({lo_i}) cannot be greater than the second ({hi_i}).",
                stage="run", recoverable=True, teach="rounding",
            )
        return self._fraction_cls(lo_i + self.next_below(hi_i - lo_i + 1))

    def draw_chance(self):
        return self._fraction_cls(self.next_u64() >> 11, 1 << 53)

    def pick_item(self, items):
        if not items:
            return None
        return items[self.next_below(len(items))]

    def shuffle_items(self, items):
        arr = list(items)
        for i in range(len(arr) - 1, 0, -1):
            j = self.next_below(i + 1)
            arr[i], arr[j] = arr[j], arr[i]
        return tuple(arr)

    def _thing_ancestors(self, kind):
        out = []
        cur = kind
        while cur is not None:
            out.append(cur)
            cur = self.superkinds.get(cur)
        return out

    def add_unique_rule(self, kind, prop, rule_text, val_type):
        self.unique_rules.append((kind, prop, rule_text, val_type))
        self.index_unique_rule(kind, prop, rule_text, val_type)

    def index_unique_rule(self, kind, prop, rule_text, val_type):
        idx = {}
        seen = set()
        for thing in self.things.get(kind, ()):
            if thing.removed or id(thing) in seen:
                continue
            seen.add(id(thing))
            val = thing.fields.get(prop)
            if val is None:
                continue
            key = self._key(val)
            other = idx.get(key)
            if other is not None and other is not thing:
                raise EnglishError(
                    f'This breaks "{rule_text}": {other.name} and {thing.name} both have {prop} {fmt(val, val_type)}.',
                    stage="run", recoverable=True, teach="rule_broken",
                )
            idx[key] = thing
        self.unique_index[(kind, prop)] = idx

    def register_thing_unique(self, thing):
        ancs = set(self._thing_ancestors(thing.kind))
        for rk, rp, rtext, vtype in self.unique_rules:
            if rk not in ancs:
                continue
            val = thing.fields.get(rp)
            if val is None:
                continue
            key = self._key(val)
            idx = self.unique_index.setdefault((rk, rp), {})
            other = idx.get(key)
            if other is not None and other is not thing and not other.removed:
                raise EnglishError(
                    f'This breaks "{rtext}": {other.name} already has {rp} {fmt(val, vtype)}.',
                    stage="run", recoverable=True, teach="rule_broken",
                )
        for rk, rp, _, _ in self.unique_rules:
            if rk not in ancs:
                continue
            val = thing.fields.get(rp)
            if val is not None:
                self.unique_index.setdefault((rk, rp), {})[self._key(val)] = thing

    def check_and_update_unique(self, thing, prop, old_val, new_val):
        if not self.unique_rules:
            return
        ancs = set(self._thing_ancestors(thing.kind))
        matching = [(rk, rp, rtext, vtype) for rk, rp, rtext, vtype in self.unique_rules if rp == prop and rk in ancs]
        if not matching:
            return
        if new_val is not None:
            nkey = self._key(new_val)
            for rk, rp, rtext, vtype in matching:
                idx = self.unique_index.setdefault((rk, rp), {})
                other = idx.get(nkey)
                if other is not None and other is not thing and not other.removed:
                    raise EnglishError(
                        f'This breaks "{rtext}": {other.name} already has {rp} {fmt(new_val, vtype)}.',
                        stage="run", recoverable=True, teach="rule_broken",
                    )
        okey = self._key(old_val) if old_val is not None else None
        nkey = self._key(new_val) if new_val is not None else None
        for rk, rp, _, _ in matching:
            idx = self.unique_index.setdefault((rk, rp), {})
            if okey is not None and idx.get(okey) is thing:
                del idx[okey]
            if nkey is not None:
                idx[nkey] = thing

    def unregister_thing_unique(self, thing):
        ancs = set(self._thing_ancestors(thing.kind))
        for rk, rp, _, _ in self.unique_rules:
            if rk not in ancs:
                continue
            val = thing.fields.get(rp)
            if val is None:
                continue
            idx = self.unique_index.get((rk, rp))
            if idx is not None:
                key = self._key(val)
                if idx.get(key) is thing:
                    del idx[key]

    # Reactions ("Whenever") -------------------------------------------------

    def noting(self, focus=None):
        """What fits each watched adjective now, before something that may change it.

        {(kind, adjective, thing): (test, [(thing, fits)])}. Each adjective is
        worked out once per thing, however many reactions watch it.

        `focus` is the one thing a sentence is about to change, when it changes
        nothing else (a property or a stored adjective of one known thing). Then
        an adjective that reads only its own thing's stored properties can change
        only for that thing, and only that thing is noted for it. An adjective
        that reads anything else (another thing, a worked-out property, a variable
        that can change) is noted for every thing of its kind, as for any sentence.
        """
        watched = {}
        for reaction in self.reactions:
            key = reaction.watches()
            if key in watched:
                continue
            if focus is not None and reaction.local:
                target = reaction.thing if isinstance(reaction.thing, Thing) else (
                    self.named.get(reaction.thing) if reaction.thing is not None else None
                )
                if focus.removed or focus.kind != reaction.kind or (
                        reaction.thing is not None and target is not focus):
                    continue
                items = (focus,)
            elif reaction.thing is None:
                items = self.things.get(reaction.kind, ())
            elif isinstance(reaction.thing, Thing):
                one = reaction.thing
                items = () if one.removed else (one,)
            else:
                one = self.named.get(reaction.thing)
                items = () if one is None or one.removed else (one,)
            test = reaction.test
            watched[key] = (test, [(thing, self.noted(test, thing)) for thing in items])
        return watched

    def noted(self, test, thing):
        """What a reaction compares before and after a sentence: the watched value, or whether the adjective fits."""
        found = test(self, thing)
        return found if getattr(test, "watches_value", False) else bool(found)

    def as_set_off(self, start):
        """`start`, to be called later under the abilities, person and allowance that hold now."""
        kept = self.snapshot_handlers(), list(self.actor_stack), self.model_tainted, list(self.allowance_stack)
        place = _running_place.now(self)

        def later():
            saved = self.handler_stacks, self.actor_stack, self.model_tainted, self.allowance_stack
            self.handler_stacks, self.actor_stack, self.model_tainted, self.allowance_stack = kept
            try:
                with _running_place.at(self, place):
                    start()
            finally:
                self.handler_stacks, self.actor_stack, self.model_tainted, self.allowance_stack = saved
        return later

    def react(self, before, done=(), again=()):
        """Carry out the reactions to what changed since `before` (from noting).

        Only things that existed before can "become"; a thing removed since
        becomes nothing. The things are taken in the order they were made, and
        for each one the reactions in the order they were written. Those in `done`,
        (reaction, thing), have run already. Those in `again` run whether or not anything they watch changed.
        """
        self.set_off(before, done, again)
        if any(reaction.lasts is not None for reaction in self.reactions):
            from ._lasting import follow
            follow(self)

    def set_off(self, before, done, again):
        due = []
        for key, (test, fits) in before.items():
            for thing, was in fits:
                if thing.removed:
                    continue
                now = self.noted(test, thing)
                if now == was:
                    continue
                for order, reaction in enumerate(self.reactions):
                    if reaction.becomes in (None, now) and reaction.watches() == key:
                        due.append((thing.serial, order, thing, reaction))
        if not due:
            return
        found = {(reaction, thing) for _, _, thing, reaction in due}
        due += [(thing.serial, self.reactions.index(reaction), thing, reaction)
                for reaction, thing in again if (reaction, thing) not in found and reaction in self.reactions]
        due.sort(key=lambda entry: (entry[0], entry[1]))
        if due and self.trace is not None and hasattr(self.trace, "queued"):
            self.trace.queued([(thing, reaction) for _, _, thing, reaction in due])
        from ._live_upgrades import turn_pin_scope
        with turn_pin_scope(self):
            for _, _, thing, reaction in due:
                if thing.removed or (reaction, thing) in done:
                    continue
                if reaction.lasts is not None:
                    from ._lasting import changed
                    changed(self, reaction, thing)
                    continue
                if reaction.first is not None:
                    if reaction.first.over(self, thing) and (reaction, thing) not in again:
                        continue
                    if not reaction.first.late:
                        reaction.first.mark(self, thing)
                hold = self.hold
                if hold is not None:
                    hold.fired.add((reaction, thing))
                    hold.stale.pop((reaction, thing), None)
                    charged, since = dict(self.charges), hold.before_reaction()
                self.reacting += 1
                self.chain.append((reaction.text, thing.name))
                if self.trace is not None and reaction.line is not None:
                    self.reacting -= 1
                    word = reaction.word or reaction.adjective
                    happened = (f"{thing.name} changed" if reaction.becomes is None else
                                f"{thing.name} became {'' if reaction.becomes else 'not '}{word}")
                    self.traced(reaction.line, happened,
                                (thing.serial, reaction.word or reaction.adjective, reaction.becomes))
                    self.reacting += 1
                try:
                    if self.reacting > REACTION_LIMIT:
                        raise EnglishError(
                            f"Reactions keep setting off reactions; I stopped after {REACTION_LIMIT} levels, "
                            + self.circle(), stage="run", teach="depth",
                            hint="Look for a reaction that undoes what set it off, or that sets itself off again.",
                        )
                    with _running_place.at(self, getattr(reaction.effects, "home", None)):
                        reaction.run(self, thing)
                    if hold is not None:
                        hold.after_reaction((reaction, thing), since)
                        if self.charges != charged:
                            hold.charged.add((reaction, thing))
                finally:
                    self.reacting -= 1
                    self.chain.pop()

    def circle(self):
        """'in this circle: "Whenever ..." (Robin), then "Whenever ..." (Robin)', when the
        reactions being carried out repeat; otherwise 'at "Whenever ..."'."""
        chain = self.chain
        for size in range(1, len(chain) // 2 + 1):
            if chain[-size:] == chain[-2 * size:-size]:
                # Told from where it began, when the chain went round from its start.
                circle = chain[:size] if chain[:size] == chain[size:2 * size] else chain[-size:]
                steps = ", then ".join(f'"{text}" ({name})' for text, name in circle)
                return f"in this circle: {steps}, and round again."
        return f'at "{chain[-1][0]}".'

    def settle(self, line=None):
        """The end of a turn: if it changed anything, carry out each "Whenever
        everything has settled" block once, in the order written.

        A turn is one top-level sentence (`line`) of the program or of a chapter
        being read, with all it sets off, or one event (World.event, `line` None).
        What a settled block changes sets off reactions as usual, but never another
        settling. A problem in it is a problem of the turn: it gets a trace line
        for the settled block and for the sentence that formed the turn.
        """
        if self.settling:
            return
        self._commit_pending_swaps()
        if self.live_upgrades is not None:
            from ._live_upgrades import commit_pending
            commit_pending(self)
        if not self.changed:
            return
        self.changed = False
        self.settling = True
        try:
            self._keep_up(line)
            self.changed = False
            for heading, run in list(self.settlers):
                if self.trace is not None:
                    self.traced(heading, "everything settled" + (f" after line {line.number}" if line else ""))
                try:
                    run(self)
                except EnglishError as error:
                    for where in (heading, line):
                        if where is not None and error.line is not where and len(error.trace) < 5:
                            error.trace.append(where)
                    raise
            if self.changed:
                self._keep_up(line)
        finally:
            self.settling = False
            self.changed = False

    def keep_before_waiting(self, line):
        """A wait ends the turn, so the kept values are worked out before "Wait until" first looks."""
        with _sandbox.turn(self):
            self._keep_up(line)

    def _keep_up(self, line):
        """Put the kept values right, naming the sentence that formed the turn if that goes wrong."""
        if not self.keepers:
            return
        try:
            self.keep()
        except EnglishError as error:
            if error.line is None:
                error.line = line
            elif line is not None and error.line is not line and len(error.trace) < 5:
                error.trace.append(line)
            raise

    KEEP_ROUNDS = 10

    def keep(self):
        """Make every kept property and adjective ("Keep ...") match what it is kept as,
        at the end of a turn, before the settled blocks and after any change they make: again while that changes
        something, up to KEEP_ROUNDS rounds. Their changes set off reactions as usual."""
        for _ in range(self.KEEP_ROUNDS):
            changed = []
            for line, keeper in list(self.keepers):
                if self.trace is not None:
                    self.traced(line, "the end of a turn")
                changed += keeper(self)
            if not changed:
                return
        names = join(dict.fromkeys(changed))
        raise EnglishError(f"These kept values would not settle: after {self.KEEP_ROUNDS} rounds, {names} still "
                           "changed.", stage="run", teach="keep_rounds",
                           hint="Look for kept values that are worked out from each other in a circle.")

    # Events from outside the program ---------------------------------------

    def event(self, change):
        """Bring in something that happened outside the program, such as a click.

        `change()` changes things directly (`thing.fields[...] = ...`,
        `thing.marks.add(...)`, `thing.marks.discard(...)`). It is treated as one
        sentence: the rules are checked for the things it changed, and the
        reactions it sets off are carried out. On a problem, everything is put
        back, as by a failed "Try", and the EnglishError is raised.

        Returns True, or False without calling `change` once the program has
        ended. See englishscript/libraries/__init__.py.
        """
        with _sandbox.turn(self):
            return self._event(change)

    def _event(self, change):
        if self.busy:
            raise RuntimeError(
                "world.event() was called while a sentence or another event is being carried out; "
                "an event can only come in between them."
            )
        if self.ended:
            return False
        self.busy = True
        limit = sys.getrecursionlimit()
        sys.setrecursionlimit(max(limit, RECURSION_LIMIT))
        restore, states = self._snapshot(self.globals)
        try:
            with no_digit_limit(), using_currencies(getattr(self, "currencies", None)):
                before = self.noting() if self.reactions else None
                change()
                if getattr(self, "_forgettable_fields", None):
                    from ._retention import validate_external_event
                    validate_external_event(self, states)
                self.indexes = {}  # the change was made directly, so the indexes are built again
                self._check_rules(states)
                self.remember_changes(states)
                if before is not None:
                    self.react(before)
                if self.settlers or self.keepers:  # an event is a turn
                    self.changed = True
                    self.settle()
        except _EndProgram:
            self.ended = True  # what was changed stays, as with "End the program." anywhere
        except RecursionError:
            restore()
            raise EnglishError("This program nests more deeply than I can follow.", stage="run", teach="depth") from None
        except EnglishError as error:
            restore()
            from ._undecided import at_event
            with no_digit_limit(), using_currencies(getattr(self, "currencies", None)):
                if not at_event(self, error):
                    raise
        except BaseException:
            restore()
            raise
        finally:
            self.busy = False
            sys.setrecursionlimit(limit)
        if self.strands is not None:
            self.strands.went_on()
        return True

    def _check_rules(self, states):
        """The never/always rules of every thing whose properties an event changed."""
        for thing, fields, marks, _ in sorted(states, key=lambda state: state[0].serial):
            same = _untouched(thing.fields, fields)
            if thing.removed or same and thing.marks == marks:
                continue
            for rule in self.rules_for(thing.kind):
                if same and not hasattr(rule, "remember"):
                    continue
                if not rule.fn(self, thing):
                    raise EnglishError(f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       hint=f"(It was {thing.name} that changed.)", teach="rule_broken")


# ------------------------------------------------- time, and doing things at once
#
# Section 12. Work that may wait is carried out as a coroutine: a strand. A strand pauses only at
# a wait, by awaiting a Pause, and Strands decides which strand goes on next, in a fixed order, on
# a clock that is real or simulated. A sentence that needs an answer it hasn't got raises
# _NeedAnswer; its strand waits for the answer, and then carries the sentence out again.


class _NeedAnswer(Exception):
    """A question the sentence being carried out has to wait for. `fetch()` is awaited by its
    strand, and keeps the answer where the sentence finds it when it is carried out again."""

    def __init__(self, fetch):
        super().__init__()
        self.fetch = fetch


class Pause:
    """What a strand awaits to wait: ("time", when), ("until", test), ("ask", call),
    ("join", strands) or ("race", race)."""

    __slots__ = ("wait",)

    def __init__(self, wait):
        self.wait = wait

    def __await__(self):
        return (yield self.wait)


class Arrival:
    """A reply that comes at a time on the run's clock, as a replayed recording gives it."""

    __slots__ = ("reply", "at")

    def __init__(self, reply, at):
        self.reply = reply
        self.at = at


def said_time(seconds):
    """'1 second', '90 seconds', '0.5 seconds'."""
    return f"{_number(seconds)} second" + ("" if seconds == 1 else "s")


class Limit:
    """The limit of a "Try within" or a "Try while": its strand is given up at the wait it has
    reached once the time is up or the condition no longer holds."""

    __slots__ = ("deadline", "test", "seconds", "condition")

    def __init__(self, deadline, test, seconds, condition):
        self.deadline = deadline
        self.test = test
        self.seconds = seconds
        self.condition = condition

    def problem(self, interrupted):
        if interrupted:
            error = EnglishError(f'This stopped because "{self.condition}" no longer held.', stage="run",
                                 recoverable=True, teach="interruption")
        else:
            error = EnglishError(f"This took longer than {said_time(self.seconds)}.", stage="run",
                                 recoverable=True, teach="timeout")
        error.owner = self
        return error


def _step_leaves_effects(step):
    from .compiler import outside_effects
    if step.uncompensated_effects:
        return True
    return any(
        outside_effects(getattr(proc, "actual_effects", None) or {})
        or getattr(proc, "actual_asks_user", None) is not None
        for proc, _ in step.calls
    )


def _same_cache_entry(old, new):
    return (
        old is new
        or (
            type(old) is type(new)
            and type(getattr(old, "value", None)) is type(getattr(new, "value", None))
            and old == new
        )
    )


def remembered_too(held, other):
    """What a history rule remembers, keeping what was once reached in `other` ("may never become")."""
    if held is None:
        return other
    pairs = all(type(memory) is tuple and len(memory) == 2 and all(type(flag) is bool for flag in memory)
                for memory in (held, other))
    return (held[0] or other[0], held[1]) if pairs else held


DATA_CHANGES = ("new", "field", "marks", "removed", "var", "past")  # what a settled block follows


class HeldChanges:
    """What a strand's waiting "Try" has changed and not yet applied. While the strand runs, its
    changes are in the world; while it waits they are taken out (`leave`) and kept as what each
    change did, then put back on the world as it is when the strand goes on (`enter`). An Add is
    kept as the amount added, so another strand's change in between is not lost."""

    def __init__(self, world, parent=None):
        self.steps_done = []
        self.world = world
        self.adds = {}  # (thing, property) or ("var", slot) -> how much Add and Subtract changed it, in all
        self.sets = set()  # those keys once something else has changed them too
        self.edits = {}  # the same keys -> what was done to the list, set or map there
        self.clashes = set()  # the names of those an edit could not be joined to
        self.derived = set()  # (thing, property) worked out from what was there, so no later change may sit under it
        self.derived_left = []  # those changed here, each with its value for others when last taken out
        self.undone = []  # what "Undo" put back here, which must not overwrite anything newer
        self.undone_left = []  # each of those with its value for others when these changes were last taken out
        self.kept = []
        self.locals = []  # (table, name, value before, value after) for each change to a variable of a verb
        self.charges = {}
        self.fired = set()  # (reaction, thing): run already, so not again when these are applied
        self.runs = 0  # how many reactions have run here
        self.brought = {}  # (reaction, thing) -> what it added here, or None where that is not all it did
        self.triggers = {}  # (reaction, thing) -> what it watches, for others, when these changes were last taken out
        self.overtaken = set()  # (reaction, thing) whose watched value others have changed since
        self.later = []  # reactions that run on their own, started only once these are applied
        self.stale = {}  # (reaction, thing) run already -> the name of what it read that has changed since
        self.charged = set()  # (reaction, thing) whose run was charged for
        self.outside = None  # what others could change, as it was when these changes were last taken out
        self.clashed = set()  # keys of what history rules remember that others have changed since it was learned here
        self.parent = parent  # the holding "Try:" this strand was started inside, whose changes these sit on
        self.changed_before = world.changed  # whether the turn had changed something without these
        self.counted_before = _held_state.counted(world)
        self.counted_left = None  # the counters when these changes were last taken out
        self.others = set()  # the counters others have moved since these changes began
        self.look()

    def look(self):
        """Note the world as other strands see it."""
        world = self.world
        self.charges_seen = dict(world.charges)
        self.things = {kind: list(items) for kind, items in world.things.items()}
        each_once = {id(thing): thing for items in world.things.values() for thing in items}
        self.states = [(thing, dict(thing.fields), set(thing.marks), thing.removed) for thing in each_once.values()]
        self.vars = dict(world.globals.vars)
        self.past = dict(world.past)
        self.unique_index = {rule: dict(holders) for rule, holders in world.unique_index.items()}
        self.confirmed_caches = {name: dict(entries) for name, entries in world.confirmed_caches.items()}
        self.held = _held_state.taken(world)

    def moved_by_others(self):
        if self.counted_left is not None:
            now = _held_state.counted(self.world)
            self.others.update(key for key in {*now, *self.counted_left}
                               if now.get(key) != self.counted_left.get(key))
            self.counted_left = None

    def give_back(self):
        """For changes that are dropped: the counters go back too, where no one else has moved them."""
        self.moved_by_others()
        _held_state.give_back(self.world, self.counted_before, self.others)

    def added(self, key, amount):
        self.adds[key] = self.adds.get(key, 0) + amount

    def edited(self, key, edits):
        if edits:
            self.edits.setdefault(key, []).extend(edits)

    def change(self, key, old, new, gone=()):
        if key[0] == "var" and keeps_ledger(self.world, key[1]):
            edits = _held_edits.recorded(old, new)
            if edits:
                return ("edit", edits)
        if key not in self.sets and key in self.adds:
            try:
                if new - old == self.adds[key]:
                    return ("add", self.adds[key])
            except (TypeError, EnglishError):
                pass
        if key not in self.sets and isinstance(old, (tuple, ESMap, ESSet)):
            edits = self.edits.get(key, []) + [("gone", thing) for thing in gone if _held_edits.holds(old, thing)]
            if edits:
                try:
                    if _held_edits.replay(edits, old) == new:
                        return ("edit", edits)
                except _held_edits.Unjoinable:
                    return ("edit", edits)
        self.sets.add(key)
        return ("set", new)

    def state(self):
        """The changes made since the world was looked at: [(what, ...)], in a fixed order."""
        world = self.world
        known, changes = set(), []
        gone = [thing for thing, _, _, removed in self.states if thing.removed and not removed]
        for thing, fields, marks, removed in self.states:
            known.add(id(thing))
            for name, value in thing.fields.items():
                old = fields.get(name)
                if value is not old and not _untouched(value, old):
                    changes.append(("field", thing, name) + self.change((thing, name), old, value, gone))
            if thing.marks != marks:
                changes.append(("marks", thing, thing.marks - marks, marks - thing.marks))
            if thing.removed and not removed:
                changes.append(("removed", thing))
        for kind, items in world.things.items():
            changes += [("new", thing, kind) for thing in items if id(thing) not in known]
        for slot, value in world.globals.vars.items():
            old = self.vars.get(slot)
            if slot not in self.vars or not _untouched(value, old):
                changes.append(("var", slot) + self.change(("var", slot), old, value, gone))
        for name, entries in world.confirmed_caches.items():
            old_entries = self.confirmed_caches.get(name)
            if old_entries is None:
                changes.append(("cache_table", name))
                old_entries = {}
            for key, entry in entries.items():
                if key not in old_entries or not _same_cache_entry(old_entries[key], entry):
                    changes.append(("cache", name, key, entry))
            for key in old_entries:
                if key not in entries:
                    changes.append(("cache_del", name, key))
        for key, learned in world.past.items():
            if key not in self.past or self.past[key] != learned:
                changes.append(("past", key, learned))
        return changes + _held_state.differences(self.held, world)

    def apply(self, changes):
        world = self.world
        for change in changes:
            what = change[0]
            if _held_state.apply(world, change):
                continue
            if what == "new":
                items = world.things.setdefault(change[2], [])
                at = len(items)
                while at and items[at - 1].serial > change[1].serial:
                    at -= 1
                items.insert(at, change[1])
            elif what == "field":
                _, thing, name, how, value = change
                if how == "add":
                    thing.fields[name] = thing.fields[name] + value
                else:
                    if how == "edit":
                        value = self.joined(name, value, thing.fields[name])
                    from ._retention import assert_writable, is_registered_field, mark_forgotten
                    assert_writable(world, thing, name, value)
                    thing.fields[name] = value
                    if is_registered_field(world, thing.kind, name) and value is None:
                        mark_forgotten(world, thing, name)
            elif what == "marks":
                change[1].marks = (change[1].marks | change[2]) - change[3]
            elif what == "removed":
                thing = change[1]
                for items in world.things.values():
                    if thing in items:
                        items.remove(thing)
                thing.removed = True
            elif what == "past":
                world.past[change[1]] = change[2]
            elif what == "cache_table":
                world.confirmed_caches.setdefault(change[1], {})
            elif what == "cache":
                world.confirmed_caches.setdefault(change[1], {})[change[2]] = change[3]
            elif what == "cache_del":
                table = world.confirmed_caches.get(change[1])
                if table is not None:
                    table.pop(change[2], None)
            else:
                _, slot, how, value = change
                if how == "edit":
                    value = self.joined(slot, value, world.globals.vars.get(slot))
                world.globals.vars[slot] = world.globals.vars.get(slot, 0) + value if how == "add" else value
        world.indexes = {}
        for kind, prop, _, _ in world.unique_rules:
            world.unique_index[kind, prop] = {world._key(thing.fields[prop]): thing
                                              for thing in world.things.get(kind, ())
                                              if not thing.removed and thing.fields.get(prop) is not None}

    def joined(self, name, edits, value):
        try:
            return _held_edits.replay(edits, value)
        except _held_edits.Unjoinable:
            self.clashes.add(next(part for part in str(name).split("\0") if part))
            return value

    def cannot_join(self, changes):
        """The name of something these changes can't be applied to without losing what others did."""
        world = self.world
        for change in changes:
            what = change[0]
            if what not in ("field", "var") or change[-2] != "edit":
                continue
            name, edits = change[-3], change[-1]
            current = change[1].fields[name] if what == "field" else world.globals.vars.get(name)
            self.joined(name, edits, current)
            if any(isinstance(item, Thing) and item.removed for item in _held_edits.brought_in(edits)):
                self.clashes.add(name)
        return min(self.clashes, default=None)

    def put_outside(self):
        world = self.world
        world.things = self.things
        for thing, fields, marks, removed in self.states:
            thing.fields, thing.marks, thing.removed = fields, marks, removed
        world.globals.vars.clear()
        world.globals.vars.update(self.vars)
        world.past = dict(self.past)
        world.unique_index = {rule: dict(holders) for rule, holders in self.unique_index.items()}
        world.confirmed_caches = {name: dict(entries) for name, entries in self.confirmed_caches.items()}
        _held_state.put_back(world, self.held)
        world.indexes = {}
        from ._retention import redact_forgotten
        redact_forgotten(world)

    def take_charges(self):
        """Add the charges this strand has made since it last looked to those it holds."""
        for entry, amount in charged_since(self.world, self.charges_seen).items():
            self.charges[entry] = self.charges.get(entry, 0) + amount
        self.charges_seen = dict(self.world.charges)

    def refund_charges(self, since):
        if self.world.hold is self:
            self.take_charges()
        refund(self.world, {entry: amount - since.get(entry, 0) for entry, amount in self.charges.items()
                            if not entry[2] and amount != since.get(entry, 0)})
        self.charges = {entry: amount if entry[2] else since.get(entry, 0) for entry, amount in self.charges.items()}
        self.charges_seen = dict(self.world.charges)

    def leave(self):
        self.take_charges()
        self.kept = self.state()
        self.counted_left = _held_state.counted(self.world)
        self.put_outside()
        self.derived_left = [(change[1], change[2], change[1].fields.get(change[2])) for change in self.kept
                             if change[0] == "field" and (change[1], change[2]) in self.derived]
        self.triggers = {entry: self.world.noted(entry[0].test, entry[1])
                         for entry in self.fired if not entry[1].removed}
        self.leave_parent()
        self.undone_left = [(change, _now(self.world, change)) for change in self.undone]
        self.outside = self.seen_now() if self.fired else None

    def leave_parent(self):
        if self.parent is not None:
            self.parent.charges_seen = dict(self.world.charges)
            self.parent.leave()

    def discard(self):
        """Put the world back as it was before this strand's changes, for good."""
        self.drop_locals()
        self.put_outside()
        self.leave_parent()
        self.give_back()
        self.not_settled()
        self.world.heard("hold_put_back")

    def not_settled(self):
        """What is held or dropped is no change for "Whenever everything has settled:" to follow."""
        hold = self
        while hold.parent is not None:
            hold = hold.parent
        self.world.changed = hold.changed_before

    def into_parent(self):
        """Keep these changes as the enclosing hold's own, to be applied or dropped with its."""
        self.take_charges()
        self.state()
        parent = self.parent
        for key, amount in self.adds.items():
            if key not in self.sets:
                parent.added(key, amount)
        parent.sets |= self.sets
        for key, edits in self.edits.items():
            if key not in self.sets:
                parent.edited(key, edits)
        parent.clashes |= self.clashes
        parent.derived |= self.derived
        parent.undone += self.undone
        parent.locals += self.locals
        for entry, amount in self.charges.items():
            parent.charges[entry] = parent.charges.get(entry, 0) + amount
        parent.steps_done.extend(self.steps_done)
        parent.fired |= self.fired
        for entry, brought in self.brought.items():
            parent.brought[entry] = None if entry in parent.brought else brought
        parent.overtaken |= self.overtaken
        parent.later.extend(self.later)
        parent.stale.update(self.stale)
        parent.charged |= self.charged
        parent.clashed |= self.clashed
        self.leave_parent()

    def enter(self):
        if self.outside is not None:
            self.note_stale()
        if self.parent is not None:
            self.parent.enter()
        self.moved_by_others()
        self.overtaken.update(entry for entry, left in self.triggers.items()
                              if not entry[1].removed and self.world.noted(entry[0].test, entry[1]) != left)
        self.clashed.update(change[1] for change in self.kept
                            if change[0] == "past" and self.world.past.get(change[1]) != self.past.get(change[1]))
        self.changed_before = self.world.changed
        self.clashes.update(change[2] if change[0] == "field" else change[1].name for change in self.kept
                            if change[0] in ("field", "marks", "removed") and change[1].removed)
        self.clashes.update(self.undone_since_changed())
        self.clashes.update(f"{thing.name}'s {name}" for thing, name, seen in self.derived_left
                            if not _untouched(seen, thing.fields.get(name)))
        self.look()
        self.apply(self.kept)
        self.kept = []

    def undone_since_changed(self):
        """The names of what an "Undo" here put back and others have changed since these changes were taken out."""
        return {change.key for change, old in self.undone_left if not _untouched(old, _now(self.world, change))}

    def keep_up(self):
        """Now that the strand's changes are back, carry out what time has brought to the obligations made in
        them, and work the kept values out again from what the strand sees."""
        world = self.world
        outer, world.hold = world.hold, self
        try:
            self.fall_due()
            if world.keepers:
                world.keep()
        finally:
            world.hold = outer

    def fall_due(self):
        """An obligation made here is hidden from the clock the others run by, until these changes are applied."""
        world = self.world
        obligations = world.things.get("obligation")
        if not obligations:
            return
        from ._obligations import transition
        outside, now = self.things.get("obligation", ()), world.strands.now()
        for each in list(obligations):
            if each not in outside and each.fields["status"] == "pending" and each.fields["due at"] <= now:
                transition(world, each, "overdue")

    def seen_now(self):
        world = self.world
        seen = {}
        for kind, items in world.things.items():
            seen["things", kind] = tuple(items)
            for thing in items:
                seen["marks", thing] = set(thing.marks)
                for name, value in thing.fields.items():
                    seen["field", thing, name] = value
        for slot, value in world.globals.vars.items():
            seen["var", slot] = value
        return seen

    def note_stale(self):
        """Which reactions already run here read something that others have changed since."""
        moved = {}
        now = self.seen_now()
        for key, value in now.items():
            old = self.outside.get(key)
            if value is old or _untouched(value, old) or key[0] in ("marks", "things") and value == old:
                continue
            if key[0] == "field":
                moved["field", key[2]] = key[2]
            elif key[0] == "var":
                moved["var", key[1]] = None
            else:
                moved[key[0], None if key[0] == "marks" else key[1]] = None
        self.outside = None
        for reaction, thing in self.fired:
            effects = reaction.effects
            if effects is None or getattr(effects, "slow", False):
                continue
            for key, _ in effects.reads:
                if key[0] == "var":
                    read = ("var", key[1].slot)
                elif key[0] == "field":
                    read = ("field", key[2])
                elif key[0] == "mark":
                    read = ("marks", None)
                else:
                    read = key[:2]
                if read in moved or read == ("field", "*") and any(each[0] == "field" for each in moved):
                    name = moved.get(read) or (key[1].name if key[0] == "var" else str(key[1]))
                    self.stale[reaction, thing] = name
                    break

    def before_reaction(self):
        self.runs += 1
        return dict(self.adds), sum(map(len, self.edits.values())), self.runs, dict(self.world.charges)

    def after_reaction(self, entry, since):
        """Keep what the run added, to take out again if others run it for the same change meanwhile."""
        adds, edited, runs, charges = since
        changes = getattr(entry[0].effects, "changes", None)
        if (entry in self.brought or changes is None or runs != self.runs or charges != self.world.charges
                or edited != sum(map(len, self.edits.values()))
                or any(how != "add" or key[0] not in ("field", "var") for key, how, _ in changes)):
            self.brought[entry] = None
        else:
            self.brought[entry] = {key: amount - adds[key] if key in adds else amount
                                   for key, amount in self.adds.items() if key not in adds or amount != adds[key]}

    def run_already(self):
        """What each reaction overtaken by others sees here, before these changes are taken out to be applied."""
        return {entry: self.world.noted(entry[0].test, entry[1])
                for entry in sorted(self.overtaken & self.fired, key=lambda each: each[1].serial)
                if not entry[1].removed}

    def once_only(self, changes, held):
        """Where these changes no longer alter what a reaction watches, others have made them and run it:
        `changes` without what it did here, and the name of a thing where that can't be taken out."""
        spare = {}
        for entry, value in held.items():
            reaction, thing = entry
            if thing.removed or self.world.noted(reaction.test, thing) != value:
                continue
            self.stale.pop(entry, None)
            brought = self.brought.get(entry)
            if brought is None:
                made = getattr(reaction.effects, "changes", None)
                if made is None or any(how != "set" or key[0] not in ("field", "mark", "var") for key, how, _ in made):
                    return changes, thing.name
                continue
            for key, amount in brought.items():
                spare[key] = spare[key] + amount if key in spare else amount
        kept = []
        for change in changes:
            if change[0] in ("field", "var") and change[-2] == "add":
                key = (change[1], change[2]) if change[0] == "field" else ("var", change[1])
                if key in spare:
                    change = change[:-1] + (change[-1] - spare[key],)
            kept.append(change)
        return kept, None

    def can_repeat(self, reaction, thing):
        """Would running this reaction again only work its values out again?"""
        if (reaction, thing) in self.charged or getattr(reaction.effects, "outside", True):
            return False
        kept = self.world.globals.vars
        return all(how == "set" or key[0] == "var" and key[1].slot not in kept
                   for key, how, _ in reaction.effects.changes)

    def mark(self):
        self.take_charges()
        return (self.state(), dict(self.adds), set(self.sets), len(self.steps_done), dict(self.charges),
                set(self.fired), len(self.later), dict(self.stale), _held_state.counted(self.world), set(self.others),
                {key: list(edits) for key, edits in self.edits.items()}, set(self.clashes), len(self.undone),
                set(self.derived), dict(self.brought), len(self.locals))

    def drop_locals(self, since=0):
        """Put back the variables of verbs, but for those that another strand has changed since."""
        for env, name, before, after in reversed(self.locals[since:]):
            if env.vars.get(name) is after:
                env.vars[name] = before
        del self.locals[since:]

    def drop_steps(self, since=0):
        """A step done in what is dropped was never done, unless it carried out something that stays. Nor was
        anything set off, which is kept here under no name."""
        steps = getattr(self.world, "undo_steps", {})
        set_off = {strand.order for name, strand in self.steps_done[since:] if name is None}
        for name, earlier in reversed(self.steps_done[since:]):
            if name is None:
                if earlier.first in set_off:
                    self.world.strands.abandon(earlier)
                    _named_work.never_started(self.world, earlier)
                continue
            if name in steps and _step_leaves_effects(steps[name]):
                continue
            if earlier is None:
                steps.pop(name, None)
            else:
                steps[name] = earlier
        del self.steps_done[since:]

    def rollback(self, mark):
        self.drop_steps(mark[3])
        self.refund_charges(mark[4])
        changes, self.adds, self.sets = mark[0], dict(mark[1]), set(mark[2])
        self.edits, self.clashes = {key: list(edits) for key, edits in mark[10].items()}, set(mark[11])
        del self.undone[mark[12]:]
        self.derived = set(mark[13])
        self.brought = dict(mark[14])
        self.drop_locals(mark[15])
        self.fired = set(mark[5])
        del self.later[mark[6]:]
        self.stale = dict(mark[7])
        self.put_outside()
        _held_state.give_back(self.world, mark[8], self.others - mark[9])
        self.look()
        self.apply(changes)

    def commit(self):
        try:
            self.apply_as_one()
        except BaseException:
            self.world.heard("hold_put_back")
            raise
        self.world.heard("hold_kept")

    def apply_as_one(self):
        """Apply the changes as one step: the rules are checked, the reactions that wait for it are
        started, and those that only the two sets of changes together set off are carried out. If a
        rule would be broken, nothing is applied."""
        if self.parent is not None:
            self.into_parent()
            return
        world = self.world
        held = self.run_already()
        changes = self.state()
        learned = {change[1]: change[2] for change in changes if change[0] == "past" and change[1] in self.clashed}
        changes = [change for change in changes if change[0] != "past" or change[1] not in self.clashed]
        world.heard("committing")
        self.put_outside()
        self.not_settled()
        changes, twice = self.once_only(changes, held)
        if twice is None and self.clashed:
            from ._lasting import ran_twice
            twice = ran_twice(world, self.clashed, held, self.fired)
        stuck = next((name for entry, name in self.stale.items() if not self.can_repeat(*entry)), None)
        lost = self.cannot_join(changes)
        if twice is not None:
            self.drop_steps()
            self.give_back()
            self.refund_charges({})
            raise EnglishError(
                f'This "Try" could clash over "{twice}": something else made the same change while the "Try" waited, '
                "and what the reaction did here can't be taken out again.",
                stage="run", recoverable=True, teach="strands",
                hint="Wait before making the change, not after it.")
        if stuck is not None or lost is not None:
            self.drop_steps()
            self.give_back()
            self.refund_charges({})
            if stuck is None:
                raise EnglishError(
                    f'This "Try" could clash over "{lost}": something else changed it while the "Try" waited, and '
                    "the two changes can't both be kept.",
                    stage="run", recoverable=True, teach="strands",
                    hint="Wait before making the change, not after it.")
            raise EnglishError(
                f'This "Try" could clash over "{stuck}": something else changed it while the "Try" waited, after a '
                "reaction here had read it, so the result would depend on which went first.",
                stage="run", recoverable=True, teach="strands",
                hint='Wait before making the change, or work the value out after the "Try".')
        before = world.noting() if world.reactions else None
        restore, states = world._snapshot(world.globals)
        self.apply(changes)
        world.heard("committed")
        begun = None if world.strands is None else world.strands.count
        try:
            world._check_rules(states)
            for unique in world.unique_rules:
                world.index_unique_rule(*unique)
            world.remember_changes(states)
            for key, memory in learned.items():
                world.past[key] = remembered_too(world.past.get(key), memory)
            if learned or any(change[0] in DATA_CHANGES for change in changes):
                world.changed = True
            later, self.later = self.later, []
            for start in later:
                start()
            if before is not None:
                world.react(before, self.fired - self.stale.keys(), self.stale)
        except EnglishError:
            restore()
            self.not_settled()
            if begun is not None:
                world.strands.put_back(begun)
            self.drop_steps()
            self.give_back()
            self.refund_charges({})
            raise


STRAND_STACKS = ("handler_stacks", "actor_stack", "model_tainted", "allowance_stack", "output_buffer", "depth")


class Strand:
    __slots__ = (
        "coro", "order", "since", "wait", "resume", "done", "failure", "hold", "limits",
        "alone", "detached", "owner_id", "handler_stacks", "actor_stack", "model_tainted", "allowance_stack",
        "output_buffer", "supervised_owner", "revision_pins", "revision_fuel",
        "_page_guarded_route_mount_scope", "first", "tries", "place", "undoes", "depth",
    )

    def __init__(self, coro, order, now, alone, detached=False, owner_id=None,
                 handler_stacks=None, actor_stack=None, model_tainted=False, allowance_stack=None,
                 output_buffer=None, supervised_owner=False, undoes=False):
        self.undoes = undoes
        self.depth = 0
        self.coro = coro
        self.order = order
        self.since = now
        self.wait = None
        self.resume = None
        self.done = False
        self.failure = None
        self.hold = None
        self.limits = []
        self.alone = alone
        self.detached = detached
        self.owner_id = owner_id
        self.handler_stacks = handler_stacks if handler_stacks is not None else {}
        self.actor_stack = list(actor_stack) if actor_stack is not None else []
        self.model_tainted = bool(model_tainted)
        self.allowance_stack = list(allowance_stack) if allowance_stack is not None else []
        self.output_buffer = output_buffer
        self.supervised_owner = bool(supervised_owner)
        self.revision_pins = {}
        self.revision_fuel = None
        self.first = None
        self.tries = []
        self.place = None


class Race:
    """The strands of "Whichever succeeds first"."""

    __slots__ = ("strands", "winner", "left", "failure")

    def __init__(self):
        self.strands = []
        self.winner = None
        self.left = None  # how the winner left its sentence: Stop, Skip, End the program
        self.failure = None  # the problem of the strand that failed last


class Strands:
    """Every strand of a run, and the clock they share (section 12.9)."""

    def __init__(self, world, simulated=False, keeps_going=False):
        self.world = world
        self.simulated = simulated
        self.keeps_going = keeps_going  # does a library keep the program going after its last sentence?
        self.started = time.monotonic()
        self.clock = 0
        self.strands = []
        self.count = 0
        self.current = None
        self.loop = None  # the asyncio loop of an asynchronous run
        self.pending = {}  # asyncio task -> the strand whose question it answers
        self.wake = None
        self.driving = False
        self.shared = False  # may another strand run while one waits? Then a waiting "Try" holds its changes
        self.failure = None  # what ended strands that went on after run_async returned
        self.failure_handlers = {}

    def now(self):
        return self.clock if self.simulated else time.monotonic() - self.started

    def begin(self, coro, alone=True, detached=False, owner_id=None, output_buffer=None,
              supervised_owner=False, undoes=False):
        """`undoes` says that a failure puts back what the strand changed since its last wait, as in a reaction that
        runs on its own. The strands it waits for do the same."""
        world = self.world
        if self.current is not None and not alone and self.current.undoes:
            undoes = True
        if self.current is not None and self.current.supervised_owner:
            supervised_owner = True
            if owner_id is None:
                owner_id = self.current.owner_id
        strand = Strand(
            coro, self.count, self.now(), alone, detached=detached, owner_id=owner_id,
            handler_stacks=world.snapshot_handlers(),
            actor_stack=world.actor_stack,
            model_tainted=world.model_tainted,
            allowance_stack=world.allowance_stack,
            output_buffer=(self.current.output_buffer if output_buffer is None and self.current is not None
                           else output_buffer),
            supervised_owner=supervised_owner,
            undoes=undoes,
        )
        strand.tries = _tries.for_strand(world)
        strand.place = _running_place.now(world)
        strand.depth = world.depth
        self.count += 1
        self.strands.append(strand)
        self.follows([self.current], strand)
        world.heard("strand_began", strand)
        return strand

    def follows(self, before, after):
        for script in self.world.scripts.values():
            for strand in before:
                script.follows(strand, after)

    def set_off(self, coro, instead_of=None, **given):
        """Begin work that a sentence sets off and doesn't wait for. If what the sentence did is put back, the work
        never starts, unless it stands in for a run (`instead_of`) that was set off before."""
        strand = self.begin(coro, **given)
        strand.first = strand.order if instead_of is None or instead_of.first is None else instead_of.first
        if self.world.hold is not None:
            self.world.hold.steps_done.append((None, strand))
        return strand

    def put_back(self, count):
        """Give up the work set off since there had been `count` strands."""
        for strand in [each for each in self.strands if each.first is not None and each.first >= count]:
            self.abandon(strand)
            _named_work.never_started(self.world, strand)

    def on_owner_failure(self, owner_id, handler):
        self.failure_handlers[owner_id] = handler

    def abandon_owned(self, owner_ids):
        for strand in list(self.strands):
            if strand.owner_id in owner_ids:
                self.abandon(strand)

    def went_on(self):
        """Something came in from outside (World.event): strands it started may go on."""
        if not self.strands:
            return
        if self.loop is None:
            if not self.driving:
                self.drive(idle=True)
        elif not self.driving:
            self.carry_on()
        elif self.wake is not None and not self.wake.done():
            self.wake.set_result(None)

    def carry_on(self):
        """Go on with the strands after run_async has returned, while the program is kept going."""
        if self.loop is None or self.driving:
            return
        self.driving = True
        task = self.loop.create_task(self.drive_async())
        task.add_done_callback(self.carried_on)

    def wake_async(self):
        if self.wake is not None and not self.wake.done():
            self.wake.set_result(None)
        elif not self.driving and self.strands:
            if self.loop is None:
                try:
                    self.loop = asyncio.get_running_loop()
                except RuntimeError:
                    return
            self.carry_on()

    def carried_on(self, task):
        if not task.cancelled() and task.exception() is not None:
            err = task.exception()
            self.failure = err
            self.world.report_async_error(err)
            self.world.ended = True
            self.close()

    # Holding changes ----------------------------------------------------------

    def hold_begin(self):
        strand = self.current
        if strand.hold is None:
            strand.hold = self.world.hold = HeldChanges(self.world)
            self.world.heard("hold_began")
            return strand.hold, None
        self.world.heard("hold_began")
        return strand.hold, strand.hold.mark()

    def hold_end(self, hold, mark, kept):
        if self.world.hold is not hold:
            # Given up while it waited: its changes are already set aside, and the world is others' now.
            if not kept:
                since = (0, {}) if mark is None else (mark[3], mark[4])
                if mark is None:
                    hold.give_back()
                hold.drop_locals(0 if mark is None else mark[15])
                hold.drop_steps(since[0])
                hold.refund_charges(since[1])
            return
        if mark is not None:
            if not kept:
                self.world.heard("undoing")
                hold.rollback(mark)
                self.world.heard("undone")
            self.world.heard("hold_kept" if kept else "hold_put_back")
            return
        hold.take_charges()
        self.current.hold = self.world.hold = None
        if kept:
            try:
                hold.commit()
            except BaseException:
                hold.drop_locals()
                raise
        else:
            hold.drop_locals()
            hold.drop_steps()
            hold.refund_charges({})
            self.world.heard("undoing")
            hold.put_outside()
            self.world.heard("undone")
            self.world.heard("hold_put_back")
            hold.give_back()
            hold.not_settled()

    # Going on -------------------------------------------------------------------

    def can_go(self, strand, now):
        wait = strand.wait
        if wait is None:
            return True
        if strand.limits and any(limit.deadline is not None and limit.deadline <= now for limit in strand.limits):
            return True
        kind = wait[0]
        if kind == "time":
            return _exact.at_most(wait[1], now)
        if kind == "while":
            return _exact.at_most(wait[1], now) or not wait[2]()
        if kind == "until":
            return self.holds(strand, wait[1])
        if kind == "join":
            return all(child.done for child in wait[1]) or any(child.failure is not None for child in wait[1])
        if kind == "join_any":
            return any(child.done for child in wait[1])
        if kind == "pending_group":
            return all(task.done() for task in wait[1])
        if kind == "race":
            race = wait[1]
            return race.winner is not None or all(child.done for child in race.strands)
        return False

    def holds(self, strand, test):
        hold = strand.hold
        if hold is not None:
            hold.enter()
        try:
            if hold is not None:
                hold.keep_up()
            return bool(test())
        except EnglishError as error:
            strand.resume = ("throw", error)
            return True
        finally:
            if hold is not None:
                hold.leave()

    def moment(self):
        """The time to go by: the earliest end of a wait or limit that has passed, or else now, so that
        a run that falls behind still carries things on in the order in which they came due."""
        now, due = self.now(), self.strands_due()
        return now if due is None else min(now, due)

    def ready(self):
        now, best = self.moment(), None
        for strand in self.strands:
            if not strand.done and (best is None or (strand.since, strand.order) < (best.since, best.order)) \
                    and self.can_go(strand, now):
                best = strand
        return best

    def go_on(self, strand):
        """Carry the strand on to its next wait, or to its end."""
        world = self.world
        how, value = strand.resume or ("send", None)
        wait = strand.wait
        if wait is not None and strand.limits:
            given_up = self.given_up(strand)
            if given_up is not None:
                how, value = "throw", given_up
        if wait is not None and how == "throw":
            self.give_up(wait)
        if wait is not None and wait[0] in ("join", "join_any", "race") and how == "send":
            value = wait[1]
            self.follows([value.winner] if wait[0] == "race" else [child for child in value if child.done], strand)
        strand.wait = strand.resume = None
        self.current = strand
        hold = strand.hold
        world.heard("strand_resumes")
        put_all_back = world.snapshot(world.globals) if strand.undoes else None
        if hold is not None:
            hold.enter()
        world.heard("strand_resumed", strand)
        saved_depth, world.depth = world.depth, strand.depth
        saved_handlers = world.handler_stacks
        saved_actors = world.actor_stack
        saved_tainted = world.model_tainted
        saved_allowances = world.allowance_stack
        saved_output_buffer = world.output_buffer
        world.handler_stacks = strand.handler_stacks
        world.actor_stack = strand.actor_stack
        world.model_tainted = strand.model_tainted
        world.allowance_stack = strand.allowance_stack
        world.output_buffer = strand.output_buffer
        world.hold = hold
        world.busy = True
        put_back = world.snapshot(world.globals) if strand.supervised_owner else None
        try:
            with _sandbox.turn(world):
                if hold is not None and how != "throw":
                    try:
                        hold.keep_up()
                    except EnglishError as error:
                        how, value = "throw", error
                if how == "throw":
                    wait = strand.coro.throw(value)
                else:
                    wait = strand.coro.send(value)
        except StopIteration:
            strand.done = True
        except BaseException as error:  # noqa: BLE001 - kept for whoever waits for the strand
            strand.done = True
            strand.failure = error
            if put_back is not None and isinstance(error, EnglishError) and error.recoverable:
                put_back()
            elif put_all_back is not None and strand.hold is None and not isinstance(error, _Signal):
                put_all_back()
        finally:
            world.heard("strand_pauses")
            strand.depth, world.depth = world.depth, saved_depth
            strand.handler_stacks = world.handler_stacks
            strand.actor_stack = world.actor_stack
            strand.model_tainted = world.model_tainted
            strand.allowance_stack = world.allowance_stack
            strand.output_buffer = world.output_buffer
            world.handler_stacks = saved_handlers
            world.actor_stack = saved_actors
            world.model_tainted = saved_tainted
            world.allowance_stack = saved_allowances
            world.output_buffer = saved_output_buffer
            world.busy = False
            world.hold = None
            self.current = None
            if strand.hold is not None:
                strand.hold.leave()
                strand.hold.not_settled()
            world.heard("strand_paused")
        if strand.done:
            self.strands.remove(strand)
            strand.revision_pins.clear()
            strand.revision_fuel = None
            if strand.failure is not None:
                handler = self.failure_handlers.pop(strand.owner_id, None)
                if handler is not None and isinstance(strand.failure, EnglishError) and strand.failure.recoverable:
                    handler(strand.failure)
                elif handler is not None:
                    raise strand.failure
                elif strand.alone:
                    raise strand.failure
                if strand.detached and isinstance(strand.failure, _EndProgram):
                    world.ended, world.exit_status = True, strand.failure.status
                elif strand.detached:
                    world.report_async_error(strand.failure)
        else:
            self.paused(strand, wait)
        if world.settlers or world.keepers:
            world.busy = True
            try:
                world.settle()
            finally:
                world.busy = False
        for hook in list(world.on_step):
            hook(world)

    def give_up(self, wait):
        """Abandon what a strand waits for: a question's answer is dropped if it comes, and the
        strands it waits for are abandoned at their own waits."""
        if wait[0] == "pending":
            task = self.pending.pop(wait[1], None)
            if task is not None and hasattr(wait[1], "cancel"):
                wait[1].cancel()
        elif wait[0] in ("join", "join_any", "race"):
            for child in wait[1] if wait[0] in ("join", "join_any") else wait[1].strands:
                self.abandon(child)

    def abandon(self, strand):
        if strand.done:
            return
        self.world.heard("strand_abandoned", strand)
        strand.done = True
        strand.revision_pins.clear()
        strand.revision_fuel = None
        if strand in self.strands:
            self.strands.remove(strand)
        if strand.wait is not None:
            self.give_up(strand.wait)
        try:
            if inspect.getcoroutinestate(strand.coro) == inspect.CORO_SUSPENDED:
                self.clean_up(strand)
        finally:
            strand.coro.close()
            self.world.heard("strand_dropped", strand)

    def clean_up(self, strand):
        """Carry out each "Either way:" that a strand given up at its wait stands in, up to that block's first wait."""
        world, hold = self.world, strand.hold
        outer, busy, current = world.hold, world.busy, self.current
        stacks = {name: getattr(world, name) for name in STRAND_STACKS}
        world.heard("strand_resumes")
        if outer is not None and outer is not hold:
            outer.leave()
        if hold is not None and hold is not outer:
            hold.enter()
        world.heard("strand_resumed", strand)
        for name in STRAND_STACKS:
            setattr(world, name, getattr(strand, name))
        world.hold, world.busy, self.current = hold, True, strand
        try:
            self.give_up(strand.coro.throw(GivenUp()))
        except _EndProgram:
            raise
        except (GivenUp, StopIteration, _Signal):
            pass
        except EnglishError as error:
            world.report_async_error(error)
        finally:
            world.heard("strand_pauses")
            if hold is not None and hold is not outer and strand.hold is not None:
                hold.leave()
                hold.not_settled()
            for name, value in stacks.items():
                setattr(world, name, value)
            world.hold, world.busy, self.current = outer, busy, current
            if outer is not None and outer is not hold:
                outer.enter()
            world.heard("strand_paused")

    def given_up(self, strand):
        """The problem of the outermost limit that has given the strand up, or None."""
        now = self.moment()
        for limit in strand.limits:
            if limit.test is not None:
                try:
                    held = limit.test()
                except EnglishError as error:
                    return error
                if not held:
                    return limit.problem(True)
            if limit.deadline is not None and limit.deadline <= now:
                return limit.problem(False)
        return None

    def paused(self, strand, wait):
        strand.since = self.now()
        strand.wait = wait
        if wait[0] != "ask":
            return
        try:
            reply = wait[1](self.now)
        except BaseException as error:  # noqa: BLE001 - goes to the strand that asked
            strand.wait, strand.resume = None, ("throw", error)
            return
        if isinstance(reply, Arrival):
            strand.wait, strand.resume = ("time", max(reply.at, self.now())), ("send", reply.reply)
        elif inspect.isawaitable(reply):
            if self.loop is None:
                reply.close() if inspect.iscoroutine(reply) else None
                strand.wait, strand.resume = None, ("throw", EnglishError(
                    "The listener answers only when waited for: run the program with run_async.", stage="run",
                    teach="model_fault"))
                return
            task = self.task(reply)
            self.pending[task] = strand
            strand.wait = ("pending", task)
        else:
            strand.wait, strand.resume = None, ("send", reply)

    def task(self, awaitable):
        try:
            task = asyncio.Task(awaitable, loop=self.loop, eager_start=True)
        except TypeError:
            task = asyncio.ensure_future(awaitable, loop=self.loop)
        task.add_done_callback(lambda done: done.cancelled() or done.exception())
        return task

    def answered(self, task):
        strand = self.pending.pop(task, None)
        if strand is None or strand.done:
            return
        strand.wait = None
        if task.cancelled():
            strand.resume = ("throw", EnglishError("The question was cancelled.", stage="run", recoverable=True,
                                                    teach="model_fault"))
        elif task.exception() is not None:
            strand.resume = ("throw", task.exception())
        else:
            strand.resume = ("send", task.result())

    def strands_due(self):
        due = None
        for strand in self.strands:
            if strand.wait is None:
                continue
            for limit in strand.limits:
                if limit.deadline is not None and (due is None or limit.deadline < due):
                    due = limit.deadline
            if strand.wait[0] in ("time", "while") and (due is None or _exact.less(strand.wait[1], due)):
                due = strand.wait[1]
        return due

    def next_due(self):
        due = self.strands_due()
        if self.strands:
            from ._deadlines import next_due as obligation_due
            obligation = obligation_due(self.world)
            if obligation is not None:
                due = obligation if due is None else min(due, obligation)
        return due

    def stuck(self):
        """Every strand waits for something that nothing left can bring (section 12.7, rule 3)."""
        waiting = [strand.wait[2] for strand in self.strands if strand.wait is not None and strand.wait[0] == "until"]
        listed = "\n".join(f"  line {line.number}: {line.text.strip()}" for line in waiting if line is not None)
        raise EnglishError("Nothing is left that could change anything, and every strand is waiting.", stage="run",
                           hint="Waiting:\n" + listed if listed else None, teach="stuck")

    def close(self):
        for strand in self.strands:
            try:
                strand.coro.close()
            finally:
                strand.revision_pins.clear()
                strand.revision_fuel = None
        self.strands = []
        self.pending = {}

    def drive(self, idle=False):
        """Carry the strands on until every one has finished; with `idle`, until none can go on now."""
        self.driving = True
        try:
            while self.strands:
                if self.world.ended:
                    self.close()
                    return
                from ._deadlines import fire_due
                with _sandbox.turn(self.world):
                    fire_due(self.world, self.now())
                strand = self.ready()
                if strand is not None:
                    self.go_on(strand)
                    continue
                if idle or self.keeps_going and self.next_due() is None:
                    return
                due = self.next_due()
                if due is None:
                    self.stuck()
                if self.simulated:
                    self.clock = max(self.clock, due)
                else:
                    time.sleep(max(0, due - self.now()))
        finally:
            self.driving = False

    async def drive_async(self, idle=False, until=None):
        """Carry the strands on, waiting for answers and for time to pass without holding up the
        host. With `until`, return once that strand has finished, if a library keeps the program
        going; otherwise once every strand has."""
        self.driving = True
        try:
            while self.strands:
                if self.world.ended:
                    self.close()
                    return
                from ._deadlines import fire_due
                with _sandbox.turn(self.world):
                    fire_due(self.world, self.now())
                if until is not None and until.done and self.keeps_going:
                    return
                strand = self.ready()
                if strand is not None:
                    self.go_on(strand)
                    continue
                due = self.next_due()
                pending_tasks = list(self.pending)
                for waiting in self.strands:
                    if waiting.wait is not None and waiting.wait[0] == "pending_group":
                        pending_tasks.extend(waiting.wait[1])
                pending_tasks = list(dict.fromkeys(pending_tasks))
                if due is None and not pending_tasks:
                    if not self.keeps_going:
                        self.stuck()
                    if until is not None and until.done:
                        return
                if due is not None and self.simulated and not self.pending:
                    self.clock = max(self.clock, due)
                    continue
                self.wake = self.loop.create_future()
                timeout = None if due is None or self.simulated else max(0, due - self.now())
                finished, _ = await asyncio.wait(pending_tasks + [self.wake], timeout=timeout,
                                                 return_when=asyncio.FIRST_COMPLETED)
                for task in finished:
                    if task is not self.wake:
                        self.answered(task)
            if until is not None and until.failure is not None:
                raise until.failure
        finally:
            self.driving = False
            self.wake = None


async def join_bounded(strands, works, limit):
    current = strands.current
    pending = iter(works)
    active = []
    records = []
    flushed = 0
    exhausted = False

    def flush_ready():
        nonlocal flushed
        while flushed < len(records) and records[flushed][0].done:
            for text in records[flushed][1]:
                strands.world.out(text)
            flushed += 1

    def start_next():
        nonlocal exhausted
        while not exhausted and len(active) < limit:
            try:
                work = next(pending)
            except StopIteration:
                exhausted = True
                break
            output_buffer = []
            child = strands.begin(work, alone=False, output_buffer=output_buffer)
            child.hold = current.hold
            child.limits = list(current.limits)
            active.append(child)
            records.append((child, output_buffer))

    try:
        start_next()
        while active:
            await Pause(("join_any", active))
            flush_ready()
            failed = next((child for child in active if child.failure is not None), None)
            if failed is not None:
                raise failed.failure
            active[:] = [child for child in active if not child.done]
            start_next()
    except BaseException as error:
        waiting = [child.wait[1] for child in active
                   if child.wait is not None and child.wait[0] == "pending"]
        for child in active:
            strands.abandon(child)
        if waiting and not isinstance(error, GeneratorExit):
            await Pause(("pending_group", waiting))
        flush_ready()
        raise
    finally:
        for work in pending:
            close = getattr(work, "close", None)
            if close is not None:
                close()


# ------------------------------------------------------------------ files


def _reason(error):
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    if isinstance(error, UnicodeError):
        return "it isn't UTF-8 text"
    return str(error) or type(error).__name__


def read_file(path):
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except (OSError, ValueError) as error:
        raise EnglishError(f"I couldn't read the file {path}: {_reason(error)}.",
                           stage="run", recoverable=True, teach="file") from None


def read_lines(path):
    """The lines that split_lines(read_file(path)) gives, read from the file as they are needed."""
    try:
        with open(path, encoding="utf-8") as handle:
            before = os.fstat(handle.fileno())
            for line in handle:
                now = os.fstat(handle.fileno())
                if (now.st_size, now.st_mtime_ns) != (before.st_size, before.st_mtime_ns):
                    raise EnglishError(f"The file {path} changed while it was being read.", stage="run",
                                       recoverable=True, teach="file")
                yield line.removesuffix("\n")
    except (OSError, ValueError) as error:
        raise EnglishError(f"I couldn't read the file {path}: {_reason(error)}.",
                           stage="run", recoverable=True, teach="file") from None


def write_file(path, text, append):
    try:
        with open(path, "a" if append else "w", encoding="utf-8", newline="") as handle:
            handle.write(text)
    except (OSError, ValueError) as error:
        raise EnglishError(f"I couldn't write to the file {path}: {_reason(error)}.",
                           stage="run", recoverable=True, teach="file") from None


def split_lines(text):
    """Lines split on any line break, without an empty last line."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    return tuple(lines)


# ------------------------------------------------------------- reading values

_NUMBER = re.compile(r"-?(?:[1-9][0-9]{0,2}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?")  # digits 0 to 9 only


class Found(str):
    """What a pattern matched. Used as text, it is the text; its named parts are reached with 's."""
    removed = False


def found_in(text, match, parts):
    """The Found for a match (start, end, the places of its parts) of a pattern whose named parts are
    [(name, type)]. A part that matched nothing is nothing; a part "(number)" is read as a number."""
    start, end, places = match
    found = Found(text[start:end])
    found.parts = {}
    for k, (name, type_) in enumerate(parts):
        a, b = places[2 * k], places[2 * k + 1]
        part = None if a is None or b is None else text[a:b]
        found.parts[name] = Fraction(int(part)) if part is not None and type_.startswith("number") else part
    return found


def pattern_match(program, text, pos=0, anchored=False, at_end=False, reached=None):
    """The first match of a pattern in `text` from `pos`, as (start, end, the places of its parts),
    or None. `anchored` makes it start at `pos`, `at_end` makes it end where the text ends.

    The program is a list of steps made by the compiler (Compiler.pattern_program). It is run by a
    machine that follows every way at once, one character at a time, never going back over the text,
    and keeps the ways in the order the pattern prefers them: a match costs at most the text's length
    times the program's. `reached` keeps what follow() works out, for a search that goes on."""
    if program[0][0] == "text":
        return text_match(program[0][1], text, pos, anchored, at_end)
    size, found = len(text), None
    if reached is None:
        reached = {}
    current, seen = [], set()
    follow(program, reached, current, seen, 0, (pos,) + (None,) * program[-1][1], pos, size)
    for i in range(pos, size + 1):
        if found is None and not anchored and i > pos:
            follow(program, reached, current, seen, 0, (i,) + (None,) * program[-1][1], i, size)
        if not current and (anchored or found is not None):
            break
        following, seen = [], set()
        char = text[i] if i < size else None
        for at, places in current:
            step = program[at]
            kind = step[0]
            if kind == "match":
                if not at_end or i == size:
                    found = (places[0], i, places[1:])
                    break
                continue
            if char is not None and (char == step[1] if kind == "is" else step[1](char)):
                follow(program, reached, following, seen, at + 1, places, i + 1, size)
        current = following
    return found


def text_match(wanted, text, pos, anchored, at_end):
    """pattern_match for a pattern that is one quoted text."""
    if at_end:
        start = len(text) - len(wanted)
        fits = start >= pos and text.endswith(wanted) and (not anchored or start == pos)
    else:
        start = pos if anchored else text.find(wanted, pos)
        fits = start >= 0 and text.startswith(wanted, start)
    return (start, start + len(wanted), ()) if fits else None


def follow(program, reached, threads, seen, at, places, i, size):
    """Add to `threads` every step that reads a character, or matches, reachable from step `at`
    without reading one, in the order the pattern prefers them, unless an earlier way reached it."""
    key = (at, i == 0, i == size)
    steps = reached.get(key)
    if steps is None:
        steps = reached[key] = reachable(program, *key)
    for target, saves in steps:
        if target in seen:
            continue
        seen.add(target)
        if saves:
            marked = list(places)
            for part in saves:
                marked[part + 1] = i
            threads.append((target, tuple(marked)))
        else:
            threads.append((target, places))


def reachable(program, at, at_start, at_end):
    """[(step, the places it saves on the way)] for every step that reads a character, or matches,
    reachable from step `at` without reading one, in the order the pattern prefers them."""
    found, seen, stack = [], set(), [(at, ())]
    while stack:
        at, saves = stack.pop()
        if at in seen:
            continue
        seen.add(at)
        step = program[at]
        kind = step[0]
        if kind == "split":
            stack.append((step[2], saves))
            stack.append((step[1], saves))
        elif kind == "jump":
            stack.append((step[1], saves))
        elif kind == "save":
            stack.append((at + 1, saves + (step[1],)))
        elif kind == "start":
            if at_start:
                stack.append((at + 1, saves))
        elif kind == "end":
            if at_end:
                stack.append((at + 1, saves))
        else:
            found.append((at, saves))
    return found


def pattern_matches(program, text):
    """Every match of a pattern in `text`, left to right, none overlapping."""
    found, pos, reached = [], 0, {}
    while pos <= len(text):
        match = pattern_match(program, text, pos, reached=reached)
        if match is None:
            break
        found.append(match)
        pos = match[1] if match[1] > match[0] else match[1] + 1
    return found


def pattern_replaced(program, text, replacement):
    """`text` with each match of a pattern replaced by replacement(match)."""
    pieces, last = [], 0
    for match in pattern_matches(program, text):
        pieces.append(text[last:match[0]])
        pieces.append(replacement(match))
        last = match[1]
    return "".join(pieces) + text[last:]


def is_capital(char):
    return char.isalpha() and char.isupper()


def is_small(char):
    return char.isalpha() and char.islower()


def read_number(text):
    """A number written the way the language writes them, or None."""
    text = text.strip()
    if not _NUMBER.fullmatch(text):
        return None
    try:
        return Fraction(text.replace(",", ""))
    except ValueError:  # more digits than Python will convert
        return None


def read_interval(text, type_):
    """A reply such as "$8,000 to $12,000" as an interval, or None."""
    from ._intervals import Interval
    ends = [read_reply(end, type_) for end in text.removeprefix("from ").split(" to ")]
    if len(ends) != 2 or None in ends or ends[0] > ends[1]:
        return None
    return Interval(*ends)


def read_reply(text, type_):
    """A reply read as `type_`, or None if it can't be. Text is kept as typed."""
    if type_ == "text":
        return text.rstrip("\r\n")
    text = text.strip()
    if type_.startswith("interval of "):
        return read_interval(text, type_[len("interval of "):])
    if type_ == "date":
        return parse_date(text)
    if type_ == "yes or no":
        low = text.lower()
        if low in ("yes", "y"):
            return True
        if low in ("no", "n"):
            return False
        return None
    currencies = active_currencies()
    if type_ == "money" or type_ in currencies:
        code = "USD" if type_ == "money" else type_
        sym = "$" if type_ == "money" else currencies[type_][0]
        negative = text.startswith("-")
        rest = text[1:].strip() if negative else text
        if sym and rest.startswith(sym):
            rest = rest[len(sym):].strip()
        elif rest.endswith(" " + code):
            rest = rest[:-(len(code) + 1)].strip()
        if rest.startswith("-"):
            return None
        value = read_number(rest)
        if value is None:
            return None
        return -value if negative else value
    if type_ == "percent":
        if not text.endswith("%"):
            return None
        value = read_number(text[:-1])
        return None if value is None else value / 100
    return read_number(text)


# ------------------------------------------------------------- asking a model
#
# "Ask the model" and "Judge" (section 7.8). What is asked is handed to whoever
# listens (World.model, World.judge); what comes back is read and checked here.

@dataclass(frozen=True)
class ImageState:
    """A local image explicitly supplied as the subject of a model question."""
    format: str
    data: bytes = field(repr=False)
    name: str = field(compare=False)

    def __str__(self):
        return self.name

    def fingerprint(self):
        return {"image": self.format, "sha256": hashlib.sha256(self.data).hexdigest()}


def read_image(path):
    limit = 16 * 1024 * 1024
    try:
        with open(path, "rb") as handle:
            data = handle.read(limit + 1)
    except (ValueError, OSError) as error:
        raise EnglishError(f'I could not read the image file "{path}": {error}.', stage="run",
                           recoverable=True, teach="file") from None
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "jpeg"
    else:
        kind = None
    if kind is None or len(data) > limit:
        raise EnglishError(f'The image file "{path}" must be a PNG or JPEG of at most 16 MiB.', stage="run",
                           recoverable=True, teach="file")
    return ImageState(kind, data, os.path.basename(path))


ITEM_PLURALS = {"number": "numbers", "money": "money", "text": "text", "percent": "percentages"}


def expected(shape):
    """What a reply of `shape` has to be, in words: 'a number, such as 7 or 2.5'."""
    kind = shape["type"]
    if shape.get("pattern"):
        said_as = "text that looks like " + shape["pattern"]
    elif kind == "choice":
        words = shape["choices"]
        said_as = "one of " + ", ".join(words[:-1]) + " or " + words[-1]
    elif kind == "list":
        said_as = f"a list of {ITEM_PLURALS[shape['items']]}, one item to a line"
    elif kind == "json":
        said_as = f"JSON matching {shape.get('describe', 'the expected structure')}"
    else:
        said_as = {
            "text": "text", "number": "a number, such as 7 or 2.5",
            "money": "an amount of money, such as $5 or $2.50", "percent": "a percentage, such as 10%",
            "yes or no": "yes or no",
            "interval of number": "a range of numbers, such as 5 to 8",
            "interval of percent": "a range of percentages, such as 5% to 8%",
        }.get(kind, "a range of amounts, such as $5 to $8")
    if shape["optional"]:
        said_as += ', or "nothing"'
    return said_as


def shortened(text, most=60):
    """A reply as a message quotes it: on one line, and cut short after `most` letters."""
    text = " ".join(str(text).split())
    return text if len(text) <= most else text[:most].rstrip() + "..."


def read_model_reply(text, shape):
    """A model's reply read as `shape` (see World.model): (True, the value), or (False, the
    part that could not be read). Each value is read by read_reply, as a person's reply is.
    A list is one item to a line; blank lines are passed over."""
    if shape["optional"] and text.strip().lower() == "nothing":
        return True, None
    kind = shape["type"]
    if kind == "json":
        raw = text.strip()
        if raw.startswith("```"):
            lines = raw.splitlines()
            if len(lines) >= 2 and lines[-1].strip().startswith("```"):
                raw = "\n".join(lines[1:-1]).strip()
        value = from_json_text(raw, shape["spec"], shape.get("defs"))
        return (False, text) if value is None else (True, value)
    if kind == "choice":
        wanted = " ".join(text.split()).lower()
        for choice in shape["choices"]:
            if choice.lower() == wanted:
                return True, choice
        return False, text
    if kind == "list":
        items = []
        for line in split_lines(text):
            if not line.strip():
                continue
            value = read_reply(line, shape["items"])
            if value is None:
                return False, line
            items.append(value)
        return True, tuple(items)
    value = read_reply(text, kind)
    return (False, text) if value is None else (True, value)


def read_match(text, optional, program, parts):
    """A reply read as a pattern: (True, the match, or nothing for "nothing" when it may be), or
    (False, the reply). The whole reply must match, once spaces and line breaks at its ends are gone."""
    text = text.strip(" \t\r\n")
    if optional and text.lower() == "nothing":
        return True, None
    match = pattern_match(program, text, 0, True, True)
    return (False, text) if match is None else (True, found_in(text, match, parts))


def chance_of(value):
    """A probability a judge gave, as an exact fraction from 0 to 1, or None if it is not one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, Fraction)):
        chance = Fraction(value)
    elif isinstance(value, float) and math.isfinite(value):
        chance = Fraction(repr(value))  # the shortest form, so 0.1 is exactly 1/10
    else:
        return None
    return chance if 0 <= chance <= 1 else None


def verdict_of(result, choices):
    """{choice: chance} from a judge's answer, or None unless it gives one chance from 0
    to 1 to each of the choices and to nothing else. A choice is matched as a reply is."""
    if not isinstance(result, dict):
        return None
    by_word = {choice.lower(): choice for choice in choices}
    found = {}
    for key, value in result.items():
        choice = by_word.get(" ".join(key.split()).lower()) if isinstance(key, str) else None
        chance = chance_of(value)
        if choice is None or choice in found or chance is None:
            return None
        found[choice] = chance
    return found if len(found) == len(choices) else None


def said(value, type_):
    """A value as it is written for a model or a record of a run; a list as the language writes one
    ("a list of 3, 8 and 5")."""
    if value is None:
        return "nothing"
    type_ = type_.rstrip("?")
    if type_.startswith("list of "):
        items = [said(item, type_[len("list of "):]) for item in value]
        return "a list of " + join(items) if items else "an empty list"
    return as_recorded(value, type_)


def as_recorded(value, type_):
    """Recorded answers and replayed runs are found by this text, so inside a record, choice, set or map only a
    measure keeps its type, though "Say" gives amounts their signs."""
    if value is None:
        return "nothing"
    type_ = type_.rstrip("?")
    if type_ in getattr(active_currencies(), "bases", {}):
        type_ = ""
    if isinstance(value, RecordValue) and not (value.kind == "\0explanation" and "summary" in value._map):
        held = held_types(value, "")
        parts = [f"{k} is {_held_as_recorded(v, held.get(k, ''))}" for k, v in value.fields]
        return f"{value.kind.rpartition(chr(0))[2]} ({', '.join(parts)})"
    if isinstance(value, TaggedValue) and value.fields:
        held = held_types(value, "")
        parts = [f"{k} is {_held_as_recorded(v, held.get(k, ''))}" for k, v in value.fields]
        return f"{value.tag} ({', '.join(parts)})"
    if isinstance(value, ESMap):
        key_type, value_type = map_part_types(type_)
        parts = [f"{_held_as_recorded(k, key_type)}: {_held_as_recorded(v, value_type)}" for k, v in value.pairs]
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, ESSet):
        item_type = type_.removeprefix("set of ")
        return ", ".join(_held_as_recorded(item, item_type) for item in value.items)
    if type(value) is tuple:
        return str(value)
    return fmt(value, type_)


def _held_as_recorded(value, type_):
    if "\0measure:" not in type_:
        return as_recorded(value, "")
    if type_.startswith("list of ") and isinstance(value, tuple):
        return "(" + ", ".join(_held_as_recorded(item, type_.removeprefix("list of ")) for item in value) + ")"
    return as_recorded(value, type_)


def thing_state(thing, word, fields):
    """A thing written out for a model: "<kind> called <name>", then one "property: value"
    to a line, in the order the kind lists them (section 7.8)."""
    thing = alive(thing)
    lines = [f"{word} called {thing.name}"]
    lines += [f"{name}: {said(thing.fields.get(name), type_)}" for name, type_ in fields]
    return "\n".join(lines)


def value_state(value, type_="", label=None):
    """Render any value (record, tagged union, map, set, list, date, scalar) for a model. Recorded answers are found by this
    text, so amounts in a view, record, set or map stay plain numbers, though "Say" gives them their sign."""
    if value is None:
        return "nothing"
    if isinstance(value, RecordValue):
        heading = label or value.kind
        lines = [heading]
        lines += [f"{k}: {as_recorded(v, '')}" for k, v in value.fields]
        return "\n".join(lines)
    if isinstance(value, TaggedValue):
        if not value.fields:
            return f"{label}: {value.tag}" if label else value.tag
        heading = f"{label}: {value.tag}" if label else value.tag
        lines = [heading]
        lines += [f"{k}: {as_recorded(v, '')}" for k, v in value.fields]
        return "\n".join(lines)
    if isinstance(value, ESMap):
        if not value.pairs:
            return "an empty map"
        return "\n".join(f"{as_recorded(k, '')}: {as_recorded(v, '')}" for k, v in value.pairs)
    if isinstance(value, ESSet):
        if not value.items:
            return "an empty set"
        return ", ".join(as_recorded(item, "") for item in value.items)
    if isinstance(value, tuple):
        if not value:
            return "an empty list"
        inner = type_[len("list of "):] if type_.startswith("list of ") else ""
        return ", ".join(said(item, inner) for item in value)
    return said(value, type_)


# -------------------------------------------------------------- formatting


_REALITY_SET_TYPE = None


def _is_reality_set(value):
    global _REALITY_SET_TYPE
    if _REALITY_SET_TYPE is None:
        if type(value).__name__ != "RealitySet":
            return False
        from ._realities import RealitySet
        _REALITY_SET_TYPE = RealitySet
    return type(value) is _REALITY_SET_TYPE


def fmt(value, type_):
    """Render a value the way a person would write it."""
    if value is None:
        return "nothing"
    if _is_reality_set(value):
        return str(value)
    type_ = type_.rstrip("?")  # "money?" is money that turned out to be there
    type_ = getattr(active_currencies(), "bases", {}).get(type_, type_)
    if type_.startswith("\0forecast:"):
        return value.field("breakdown")
    if type_.startswith("\0recommendation:"):
        return value.field("choice") or "nothing"
    if isinstance(value, RealValue):
        return repr(value.value)
    if type_.startswith("interval of "):
        ends = type_[len("interval of "):]
        return f"{fmt(value.lo, ends)} to {fmt(value.hi, ends)}"
    if type_ == "money":
        cents = scaled(value, 2)
        sign = "-" if cents < 0 else ""
        dollars, rest = divmod(abs(cents), 100)
        return f"{sign}${dollars:,}" + (f".{rest:02d}" if rest else "")
    currencies = active_currencies()
    if type_ in currencies:
        sym, dec = currencies[type_]
        if sym == "":
            return _number(value)
        units = scaled(value, dec)
        sign = "-" if units < 0 else ""
        if dec == 0:
            num_s = f"{abs(units):,}"
        else:
            whole, rest = divmod(abs(units), 10 ** dec)
            num_s = f"{whole:,}" + (f".{rest:0{dec}d}" if rest else "")
        return f"{sign}{sym}{num_s}" if sym else f"{sign}{num_s} {type_}"
    if type_ == "tensor" and hasattr(value, "shape") and hasattr(value, "to_list"):
        return f"Tensor[{value.shape}]: {value.to_list()}"
    if type_ == "number":
        return _number(value)
    if type_ == "percent":
        return _number(Fraction(value) * 100) + "%"
    if type_ in ("truth", "yes or no") or (not type_ and isinstance(value, bool)):
        return "yes" if value else "no"
    if not type_ and isinstance(value, Fraction):
        return _number(value)
    if type_ == "time":
        return said_time(value)
    if type_ == "date" or isinstance(value, _Date):
        return value.isoformat()
    if isinstance(value, RecordValue):
        if value.kind == "\0explanation" and "summary" in value._map:
            return str(value._map["summary"])
        held = held_types(value, type_)
        parts = [f"{k} is {fmt(v, held.get(k, ''))}" for k, v in value.fields]
        return f"{value.kind.rpartition(chr(0))[2]} ({', '.join(parts)})"
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        held = held_types(value, type_)
        parts = [f"{k} is {fmt(v, held.get(k, ''))}" for k, v in value.fields]
        return f"{value.tag} ({', '.join(parts)})"
    if isinstance(value, ESMap):
        key_type, value_type = map_part_types(type_)
        parts = [f"{fmt(k, key_type)}: {fmt(v, value_type)}" for k, v in value.pairs]
        return "{" + ", ".join(parts) + "}"
    if isinstance(value, ESSet):
        item_type = type_.removeprefix("set of ")
        return ", ".join(fmt(item, item_type) for item in value.items)
    if type(value) is tuple:
        item_type = type_.removeprefix("list of ")
        return "(" + ", ".join(fmt(item, item_type) for item in value) + ")"
    if isinstance(value, Thing):
        return value.name
    if getattr(type(value), "__str__", None) is Fraction.__str__ and (value * 10000).denominator == 1:
        return _number(value)
    return str(value)


def held_types(value, type_):
    """What type each field of this record or choice holds, so it is said as it is on its own."""
    known = active_currencies()
    if isinstance(value, RecordValue):
        return getattr(known, "records", {}).get(value.kind, {})
    tag, choices = value.tag.lower(), getattr(known, "choices", {})
    if tag in choices.get(type_.rstrip("?"), {}):
        return choices[type_.rstrip("?")][tag]
    names = {name for name, _ in value.fields}
    fits = [tags[tag] for tags in choices.values() if tag in tags and names <= tags[tag].keys()]
    return fits[0] if fits and all(fields == fits[0] for fields in fits) else {}


def map_part_types(type_):
    key, _, value = type_.rstrip("?").removeprefix("map from ").partition("\0to\0")
    return key, value


def scaled(value, places):
    """The value times 10 ** places, rounded to a whole number on the exact fraction:
    a half is rounded away from zero. Never through a float."""
    if not hasattr(value, "_numerator"):
        value = Fraction(value)
    num = value._numerator * (10 ** places)
    den = value._denominator
    whole = (abs(num) * 2 + den) // (2 * den)
    return -whole if num < 0 else whole


def _number(value):
    """A number to at most four places, rounded exactly; never "-0"."""
    if not hasattr(value, "_numerator"):
        value = Fraction(value)
    if value._denominator == 1:
        return f"{value._numerator:,}"
    n = scaled(value, 4)
    sign = "-" if n < 0 else ""
    whole, rest = divmod(abs(n), 10_000)
    return f"{sign}{whole:,}" + f".{rest:04d}".rstrip("0").rstrip(".")


# ------------------------------------------------------------- arithmetic

PLACES = 12  # how many decimal places a power or a root that does not come out exactly is worked out to


def _problem(message, hint=None, teach="rounding"):
    return EnglishError(message, stage="run", recoverable=True, hint=hint, teach=teach)


def remainder(value, divisor):
    """What is left after taking away the divisor as many whole times as it goes,
    rounding down: it has the sign of the divisor (or is 0), so the remainder of
    -7 divided by 2 is 1, and of 7 divided by -2 is -1."""
    if divisor == 0:
        raise _problem("I can't divide by zero, so there is no remainder.", teach="zero")
    if type(value) is Fraction and type(divisor) is Fraction and value._denominator == divisor._denominator == 1:
        return _exact.whole(value._numerator % divisor._numerator)
    if hasattr(value, "_numerator") and hasattr(divisor, "_numerator"):
        return value - divisor * ((value._numerator * divisor._denominator) // (value._denominator * divisor._numerator))
    return value - divisor * (Fraction(value) / divisor).__floor__()


def rounded(value, step, how):
    """The value rounded to a whole number of steps: "nearest" (a half away from
    zero), "up" or "down" (towards more and towards less)."""
    if step <= 0:
        raise _problem(f"A value is rounded to the nearest step of more than nothing, not {_plain(step)}.",
                       teach="rounding")
    count = Fraction(value) / step
    if how == "up":
        whole = -((-count).__floor__())
    elif how == "down":
        whole = count.__floor__()
    else:
        whole = (abs(count.numerator) * 2 + count.denominator) // (2 * count.denominator)
        whole = -whole if count < 0 else whole
    return whole * step


def _plain(value):
    return _number(value)


def _root(n, k):
    """The whole k-th root of the whole number n >= 0, rounded down."""
    if n < 2:
        return n
    x = 1 << ((n.bit_length() + k - 1) // k)  # more than the root
    while True:
        y = ((k - 1) * x + n // x ** (k - 1)) // k
        if y >= x:
            return x
        x = y


def _to_places(value, k):
    """The k-th root of the fraction `value` >= 0, exactly if it is a fraction, else to PLACES places,
    a half rounded away from zero."""
    value = Fraction(value)
    p, q = value.numerator, value.denominator
    rp, rq = _root(p, k), _root(q, k)
    if rp ** k == p and rq ** k == q:
        return Fraction(rp, rq)
    scale = 10 ** (PLACES + 1)
    tenfold = _root(p * scale ** k // q, k)  # the root times 10 ** (PLACES + 1), rounded down
    return Fraction((tenfold + 5) // 10, 10 ** PLACES)


def square_root(value):
    if value < 0:
        raise _problem(f"A negative number, {_plain(value)}, has no square root.", teach="rounding")
    return _to_places(value, 2)


def power(base, exponent):
    """The base raised to the power: exact for a whole exponent; otherwise worked out
    to PLACES decimal places from the exact fractions, never through a float."""
    base, exponent = Fraction(base), Fraction(exponent)
    if exponent.denominator == 1:
        if base == 0 and exponent < 0:
            raise _problem("Nothing raised to a negative power: that would divide by zero.", teach="zero")
        return base ** int(exponent)
    if base < 0:
        raise _problem(f"A negative number, {_plain(base)}, can't be raised to a power that is not whole.",
                       teach="rounding")
    if base == 0:
        if exponent < 0:
            raise _problem("Nothing raised to a negative power: that would divide by zero.", teach="zero")
        return Fraction(0)
    whole = base ** abs(exponent.numerator)  # then the root, then turned over if the power is negative
    root = _to_places(whole, exponent.denominator) if exponent > 0 else _to_places(1 / whole, exponent.denominator)
    return root


def _hash_key(value):
    if isinstance(value, Thing):
        return ("thing", id(value))
    if isinstance(value, tuple):
        return ("tuple", tuple(_hash_key(item) for item in value))
    if isinstance(value, RecordValue):
        return ("record", value.kind, tuple((k, _hash_key(v)) for k, v in value.fields))
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        return ("tagged", value.tag, tuple((k, _hash_key(v)) for k, v in value.fields))
    if isinstance(value, ESSet):
        return ("set", frozenset(_hash_key(item) for item in value.items))
    if isinstance(value, ESMap):
        return ("map", tuple((_hash_key(k), _hash_key(v)) for k, v in value.pairs))
    return value


class ESMap:
    __slots__ = ("pairs", "_index")

    def __init__(self, pairs=()):
        seen = {}
        ordered = []
        for k, v in pairs:
            hk = _hash_key(k)
            if hk in seen:
                idx = seen[hk]
                ordered[idx] = (k, v)
            else:
                seen[hk] = len(ordered)
                ordered.append((k, v))
        self.pairs = tuple(ordered)
        self._index = {hk: v for hk, (_, v) in zip(seen.keys(), ordered)}

    def get(self, key):
        return self._index.get(_hash_key(key), None)

    def __contains__(self, key):
        return _hash_key(key) in self._index

    def __len__(self):
        return len(self.pairs)

    def keys(self):
        return tuple(k for k, _ in self.pairs)

    def values(self):
        return tuple(v for _, v in self.pairs)

    def with_entry(self, key, value):
        return ESMap(self.pairs + ((key, value),))

    def without_entry(self, key):
        hk = _hash_key(key)
        if hk not in self._index:
            return self
        return ESMap(tuple((k, v) for k, v in self.pairs if _hash_key(k) != hk))

    def without_thing(self, thing):
        changed = False
        kept = []
        for k, v in self.pairs:
            if k is thing or v is thing:
                changed = True
                continue
            kept.append((k, v))
        return ESMap(tuple(kept)) if changed else self

    def __eq__(self, other):
        if not isinstance(other, ESMap):
            return False
        if len(self.pairs) != len(other.pairs):
            return False
        return self._index == other._index

    def __repr__(self):
        return f"ESMap({list(self.pairs)!r})"


class ESSet:
    __slots__ = ("items", "_seen")

    def __init__(self, items=()):
        seen = set()
        ordered = []
        for item in items:
            hk = _hash_key(item)
            if hk not in seen:
                seen.add(hk)
                ordered.append(item)
        self.items = tuple(ordered)
        self._seen = frozenset(seen)

    def __contains__(self, item):
        return _hash_key(item) in self._seen

    def __len__(self):
        return len(self.items)

    def __iter__(self):
        return iter(self.items)

    def with_item(self, item):
        if _hash_key(item) in self._seen:
            return self
        return ESSet(self.items + (item,))

    def without_item(self, item):
        hk = _hash_key(item)
        if hk not in self._seen:
            return self
        return ESSet(tuple(x for x in self.items if _hash_key(x) != hk))

    def without_thing(self, thing):
        if _hash_key(thing) not in self._seen:
            return self
        return ESSet(tuple(x for x in self.items if x is not thing))

    def __eq__(self, other):
        if not isinstance(other, ESSet):
            return False
        return self._seen == other._seen

    def __repr__(self):
        return f"ESSet({list(self.items)!r})"


class TaggedValue:
    __slots__ = ("tag", "fields", "_map")

    def __init__(self, tag, fields=()):
        self.tag = str(tag)
        self.fields = tuple(fields)
        self._map = dict(self.fields)

    def field(self, name):
        return self._map[name]

    def __eq__(self, other):
        if isinstance(other, TaggedValue):
            return self.tag == other.tag and self._map == other._map
        if isinstance(other, str) and not self.fields:
            return self.tag == other
        return False

    def __hash__(self):
        if not self.fields:
            return hash(self.tag)
        return hash((self.tag, tuple((k, _hash_key(v)) for k, v in self.fields)))

    def __str__(self):
        return self.tag

    def __repr__(self):
        return f"TaggedValue({self.tag!r}, {list(self.fields)!r})"


class RecordValue:
    __slots__ = ("kind", "fields", "_map")

    def __init__(self, kind, fields=()):
        self.kind = str(kind)
        self.fields = tuple(fields)
        self._map = dict(self.fields)

    def field(self, name):
        return self._map[name]

    def copy_with(self, updates):
        return RecordValue(self.kind, tuple((k, updates[k] if k in updates else v) for k, v in self.fields))

    def __eq__(self, other):
        return isinstance(other, RecordValue) and self.kind == other.kind and self._map == other._map

    def __hash__(self):
        return hash((self.kind, tuple((k, _hash_key(v)) for k, v in self.fields)))

    def __str__(self):
        return fmt(self, "")

    def __repr__(self):
        return f"RecordValue({self.kind!r}, {list(self.fields)!r})"


EMPTY_MAP = ESMap()
EMPTY_SET = ESSet()

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def parse_date(text):
    raw = str(text).strip()
    if len(raw) != 10 or raw[4] != "-" or raw[7] != "-":
        return None
    try:
        return _Date.fromisoformat(raw)
    except ValueError:
        return None


def today_date(world=None):
    if world is not None:
        clk = world.active_handler("clock")
        if clk is not None:
            return clk
        if getattr(world, "today_override", None) is not None:
            return world.today_override
    return _Date.today()


def tomorrow_date(world=None):
    return today_date(world) + _TimeDelta(days=1)


def yesterday_date(world=None):
    return today_date(world) - _TimeDelta(days=1)


def date_add_days(value, days):
    frac = Fraction(days)
    if frac.denominator != 1:
        raise _problem("A date shifts by a whole number of days.", teach="types")
    return value + _TimeDelta(days=int(frac))


def date_diff_days(start, end):
    return Fraction((end - start).days)


def date_weekday(value):
    return _WEEKDAYS[value.weekday()]


def clamp_value(value, low, high, type_=""):
    if low > high:
        raise _problem(f"The lower bound ({fmt(low, type_)}) is more than the upper bound ({fmt(high, type_)}).", teach="rounding")
    if value < low:
        return low
    if value > high:
        return high
    return value


def _field_values_equal(a, b):
    if isinstance(a, Thing) or isinstance(b, Thing):
        return a is b
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(_field_values_equal(x, y) for x, y in zip(a, b))
    return a == b


def same_values(a, b):
    if isinstance(a, Thing) and isinstance(b, Thing):
        a = alive(a)
        b = alive(b)
        if a.kind != b.kind or a.marks != b.marks or a.fields.keys() != b.fields.keys():
            return False
        return all(_field_values_equal(a.fields[k], b.fields[k]) for k in a.fields)
    if isinstance(a, tuple) and isinstance(b, tuple):
        return len(a) == len(b) and all(_field_values_equal(x, y) for x, y in zip(a, b))
    return a == b


def unique_items(items):
    seen = set()
    out = []
    for item in items:
        hk = _hash_key(item)
        if hk not in seen:
            seen.add(hk)
            out.append(item)
    return tuple(out)


def _to_json_obj(value, type_="", seen=None, spec=None, defs=None):
    if value is None:
        return None
    if _is_reality_set(value):
        return list(value.labels)
    if isinstance(spec, tuple) and spec[0] == "ref" and defs is not None:
        spec = defs.get(spec[1])
    if isinstance(spec, tuple) and spec[0] == "opt":
        spec = spec[1]
        if isinstance(spec, tuple) and spec[0] == "ref" and defs is not None:
            spec = defs.get(spec[1])
    if isinstance(spec, tuple) and spec[0] == "refined":
        spec = spec[1]
    base = spec[0] if (isinstance(spec, tuple) and len(spec) == 1 and isinstance(spec[0], str)) else type_.rstrip("?")
    if base in ("yes or no", "truth") or isinstance(value, bool):
        return bool(value)
    currencies = active_currencies()
    if base in ("number", "money", "percent") or base in currencies or isinstance(value, (int, Fraction)):
        frac = Fraction(value)
        if base == "money":
            return float(scaled(frac, 2)) / 100.0
        if base in currencies:
            dec = currencies[base][1]
            return int(scaled(frac, 0)) if dec == 0 else float(scaled(frac, dec)) / (10 ** dec)
        return int(frac.numerator) if frac.denominator == 1 else float(frac)
    if base == "date" or isinstance(value, _Date):
        return value.isoformat()
    if isinstance(value, RecordValue):
        fspecs = dict(spec[2]) if (isinstance(spec, tuple) and spec[0] == "record") else {}
        return {k: _to_json_obj(v, seen=seen, spec=fspecs.get(k), defs=defs) for k, v in value.fields}
    if isinstance(value, TaggedValue):
        if not value.fields:
            return value.tag
        vspecs = {}
        if isinstance(spec, tuple) and spec[0] == "union":
            vspecs = dict(spec[2].get(value.tag, ()))
        return {"variant": value.tag, **{k: _to_json_obj(v, seen=seen, spec=vspecs.get(k), defs=defs) for k, v in value.fields}}
    if isinstance(value, ESMap):
        val_spec = spec[2] if (isinstance(spec, tuple) and spec[0] == "map") else None
        def json_key(k):
            if isinstance(k, Thing):
                return k.name
            if isinstance(k, _Date):
                return k.isoformat()
            if isinstance(k, (int, Fraction)) and not isinstance(k, bool):
                frac = Fraction(k)
                return str(frac.numerator) if frac.denominator == 1 else str(float(frac))
            return str(k)
        return {json_key(k): _to_json_obj(v, seen=seen, spec=val_spec, defs=defs) for k, v in value.pairs}
    if isinstance(value, ESSet):
        elem_spec = spec[1] if (isinstance(spec, tuple) and spec[0] == "set") else None
        return [_to_json_obj(item, seen=seen, spec=elem_spec, defs=defs) for item in value.items]
    if isinstance(value, tuple):
        elem_spec = spec[1] if (isinstance(spec, tuple) and spec[0] == "list") else None
        return [_to_json_obj(item, seen=seen, spec=elem_spec, defs=defs) for item in value]
    if isinstance(value, Thing):
        active = set() if seen is None else seen
        tid = id(value)
        if tid in active:
            raise _problem(f"{value.name} points back to itself, so it can't be turned into JSON.", teach="types")
        active.add(tid)
        try:
            return {"name": value.name, **{k: _to_json_obj(v, seen=active) for k, v in value.fields.items()}}
        finally:
            active.discard(tid)
    if isinstance(value, _Interval):
        inner = base[len("interval of "):] if isinstance(base, str) and base.startswith("interval of ") else ""
        return {"low": _to_json_obj(value.lo, type_=inner), "high": _to_json_obj(value.hi, type_=inner)}
    return str(value)


def to_json_text(value, type_="", spec=None, defs=None):
    return _json.dumps(_to_json_obj(value, type_, spec=spec, defs=defs), ensure_ascii=False)


def _norm_field_key(name):
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _lookup_json_field(obj, field_name):
    if field_name in obj:
        return obj[field_name]
    target = _norm_field_key(field_name)
    for key, val in obj.items():
        if _norm_field_key(key) == target:
            return val
    return _MISSING_JSON


def _from_json_typed(obj, spec, defs=None, depth=0):
    if depth > 64:
        return _MISSING_JSON
    kind = spec[0]
    if kind == "ref":
        if defs is None or spec[1] not in defs:
            return _MISSING_JSON
        return _from_json_typed(obj, defs[spec[1]], defs, depth + 1)
    if kind == "opt":
        if obj is None:
            return None
        return _from_json_typed(obj, spec[1], defs, depth)
    if kind == "refined":
        val = _from_json_typed(obj, spec[1], defs, depth)
        if val is _MISSING_JSON:
            return _MISSING_JSON
        return val if spec[2](val) else _MISSING_JSON
    if obj is None:
        return _MISSING_JSON
    if kind == "text":
        return obj if isinstance(obj, str) else _MISSING_JSON
    if kind == "pattern":
        read, found = read_match(obj, False, *spec[1:]) if isinstance(obj, str) else (False, None)
        return found if read else _MISSING_JSON
    if kind == "yes or no":
        return obj if isinstance(obj, bool) else _MISSING_JSON
    if kind == "percent":
        if isinstance(obj, str):
            raw = obj.strip()
            if raw.endswith("%"):
                try:
                    return Fraction(raw[:-1].replace(",", "").strip()) / 100
                except ValueError:
                    return _MISSING_JSON
            return _MISSING_JSON
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "money" or kind in active_currencies():
        if isinstance(obj, str):
            val = read_reply(obj, kind)
            return val if val is not None else _MISSING_JSON
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "number":
        if isinstance(obj, bool) or not isinstance(obj, (int, float)):
            return _MISSING_JSON
        if isinstance(obj, float) and not math.isfinite(obj):
            return _MISSING_JSON
        return Fraction(str(obj))
    if kind == "date":
        if not isinstance(obj, str):
            return _MISSING_JSON
        parsed = parse_date(obj)
        return parsed if parsed is not None else _MISSING_JSON
    if kind == "choice":
        allowed = spec[1]
        if isinstance(obj, str) and obj in allowed:
            return obj
        return _MISSING_JSON
    if kind == "record":
        if not isinstance(obj, dict):
            return _MISSING_JSON
        rec_name, fields = spec[1], spec[2]
        out = []
        for fname, fspec in fields:
            raw = _lookup_json_field(obj, fname)
            if raw is _MISSING_JSON:
                if fspec[0] == "opt":
                    out.append((fname, None))
                    continue
                return _MISSING_JSON
            val = _from_json_typed(raw, fspec, defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append((fname, val))
        return RecordValue(rec_name, out)
    if kind == "union":
        variants = spec[2]
        if isinstance(obj, str):
            if obj in variants and not variants[obj]:
                return TaggedValue(obj, ())
            return _MISSING_JSON
        if not isinstance(obj, dict):
            return _MISSING_JSON
        tag = obj.get("variant")
        if not isinstance(tag, str) or tag not in variants:
            return _MISSING_JSON
        vfields = variants[tag]
        if not vfields:
            return TaggedValue(tag, ())
        out = []
        for fname, fspec in vfields:
            raw = _lookup_json_field(obj, fname)
            if raw is _MISSING_JSON:
                if fspec[0] == "opt":
                    out.append((fname, None))
                    continue
                return _MISSING_JSON
            val = _from_json_typed(raw, fspec, defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append((fname, val))
        return TaggedValue(tag, out)
    if kind == "list":
        if not isinstance(obj, list):
            return _MISSING_JSON
        out = []
        for item in obj:
            val = _from_json_typed(item, spec[1], defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append(val)
        return tuple(out)
    if kind == "set":
        if not isinstance(obj, list):
            return _MISSING_JSON
        out = []
        for item in obj:
            val = _from_json_typed(item, spec[1], defs, depth + 1)
            if val is _MISSING_JSON:
                return _MISSING_JSON
            out.append(val)
        return ESSet(out)
    if kind == "map":
        if not isinstance(obj, dict):
            return _MISSING_JSON
        pairs = []
        key_spec, val_spec = spec[1], spec[2]
        seen = set()
        for rk, rv in obj.items():
            k = _from_json_key(rk, key_spec, defs, depth + 1)
            if k is _MISSING_JSON or k in seen:
                return _MISSING_JSON
            seen.add(k)
            v = _from_json_typed(rv, val_spec, defs, depth + 1)
            if v is _MISSING_JSON:
                return _MISSING_JSON
            pairs.append((k, v))
        return ESMap(pairs)
    return _MISSING_JSON


_MISSING_JSON = object()


def _from_json_key(text, spec, defs, depth):
    """A map's key, which JSON can only hold as text, read as the kind of value the map is keyed by."""
    kind = spec[0]
    if kind == "refined":
        key = _from_json_key(text, spec[1], defs, depth)
        return key if key is not _MISSING_JSON and spec[2](key) else _MISSING_JSON
    if kind in ("number", "money", "percent") or kind in active_currencies():
        try:
            return Fraction(text)
        except (ValueError, ZeroDivisionError):
            pass
    return _from_json_typed(text, spec, defs, depth)


def from_json_text(text, spec, defs=None):
    try:
        parsed = _json.loads(str(text))
    except (ValueError, TypeError, RecursionError):
        return None
    result = _from_json_typed(parsed, spec, defs, 0)
    return None if result is _MISSING_JSON else result
