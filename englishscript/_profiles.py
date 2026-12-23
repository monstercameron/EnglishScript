from __future__ import annotations

import asyncio
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from dataclasses import dataclass, field
from fractions import Fraction
import re
import threading
import time

from .lexer import EnglishError


_DECLARATION = re.compile(r"^([\w ]+?) is a thinking profile with:$", re.I)
_CALLS = re.compile(r"^at most ([0-9]+) model calls?\.$", re.I)
_TOKENS = re.compile(r"^at most ([0-9]+) generated tokens?\.$", re.I)
_TIME = re.compile(r"^within ([0-9]+(?:\.[0-9]+)?) seconds?\.$", re.I)
_EFFORT = re.compile(r"^effort (low|medium|high)\.$", re.I)
_EFFORT_LEVEL = {"low": 0, "medium": 1, "high": 2}
_PROVIDER_CONTEXT = ContextVar("englishscript_provider_context", default=None)


@dataclass(frozen=True)
class Profile:
    name: str
    max_calls: int
    max_generated_tokens: int
    max_seconds: Fraction | None = None
    effort: str = "medium"
    line: object = None
    unit: object = None


@dataclass
class ProfileRun:
    profile: Profile
    clock: object = time.monotonic
    calls: int = 0
    generated_tokens: int = 0
    pending_tokens: list[int] = field(default_factory=list)
    deadline: float = field(init=False)

    def __post_init__(self):
        self.deadline = (None if self.profile.max_seconds is None
                         else self.clock() + float(self.profile.max_seconds))

    def remaining(self):
        return float("inf") if self.deadline is None else self.deadline - self.clock()


@dataclass(frozen=True)
class ProviderCallContext:
    effort: str
    remaining_seconds: float | None


def init(c):
    c.execution_profiles = {}


def visible_profiles(c):
    return {
        name: profile
        for unit_profiles in c.execution_profiles.values()
        for name, profile in unit_profiles.items()
        if c.can_see(profile.unit, name)
    }


def declaration_ahead(s):
    return _DECLARATION.fullmatch(s.line.text.strip()) is not None


def define(c, s):
    c.needs_block(s, True)
    match = _DECLARATION.fullmatch(s.line.text.strip())
    name = " ".join(match[1].casefold().split())
    if not name:
        s.fail("Give this profile a name.", s.peek(), teach="names")
    unit_profiles = c.execution_profiles.setdefault(c.unit, {})
    if name in unit_profiles:
        s.fail(f'The profile "{name}" is already declared.', s.peek(), teach="taken")
    line = s.line
    while not s.at_end():
        s.next()
    c.end(s)
    requirements = {"calls": None, "tokens": None, "seconds": None, "effort": None}
    patterns = (("calls", _CALLS), ("tokens", _TOKENS), ("seconds", _TIME), ("effort", _EFFORT))
    for child in line.children:
        child_text = child.text.strip()
        for key, pattern in patterns:
            found = pattern.fullmatch(child_text)
            if found:
                if requirements[key] is not None:
                    raise EnglishError(f"A profile states its {key} limit twice.", child, teach="taken")
                requirements[key] = found[1]
                break
        else:
            raise EnglishError(
                "A profile states a call limit, response limit, time limit, and effort level.",
                child, teach="sentence_form",
            )
    max_calls = int(requirements["calls"] or 0)
    max_tokens = int(requirements["tokens"] or 0)
    seconds = Fraction(requirements["seconds"]) if requirements["seconds"] is not None else None
    effort = requirements["effort"]
    if max_calls < 1:
        raise EnglishError("A profile needs a positive model-call limit.", line, teach="fit")
    if max_tokens < 1:
        raise EnglishError("A profile needs a positive generated-response limit.", line, teach="fit")
    if seconds is not None and seconds <= 0:
        raise EnglishError("A profile needs a positive time limit in seconds.", line, teach="fit")
    unit_profiles[name] = Profile(name, max_calls, max_tokens, seconds,
                                  effort.casefold() if effort else "medium", line, c.unit)
    from .prover import SNoop
    step = lambda env: None
    step.sym = SNoop()
    return step


def with_profile_ahead(c, s):
    match = re.fullmatch(r"With\s+([\w ]+):", s.line.text.strip(), re.I)
    return bool(match and " ".join(match[1].casefold().split()) in visible_profiles(c))


def with_profile(c, s):
    from .compiler import carry_out, may_wait

    s.expect_word("with")
    profiles = visible_profiles(c)
    found = c.match_words(s, profiles)
    if found is None:
        s.fail("Name a declared profile after With.", s.peek(), teach="unknown")
    name, count = found
    for _ in range(count):
        s.next()
    line = s.line
    c.needs_block(s, True)
    c.end(s)
    body = c.block(line.children)
    profile = profiles[name]

    @contextmanager
    def active(env):
        run = ProfileRun(profile)
        env.world.push_handler("execution_profile", run)
        try:
            yield run
        finally:
            env.world.pop_handler("execution_profile")

    def step(env):
        with active(env):
            c.run_block(body, env)

    from .prover import SSeq
    symbols = tuple(getattr(sentence, "sym", None) for sentence in body)
    step.sym = SSeq(symbols) if all(symbol is not None for symbol in symbols) else None
    step.answers = c.answers(body)
    step.leaves = c.leaves(body)
    if may_wait(body):
        async def waiting(env):
            from .runtime import Env
            with active(env):
                await carry_out(body, Env(env))
        step.waits = waiting
    return step


def active_runs(world):
    return tuple(frame.handler for frame in world.handler_stacks.get("execution_profile", ()))


def active_effort(world):
    runs = active_runs(world)
    return min((run.profile.effort for run in runs), key=lambda effort: _EFFORT_LEVEL[effort], default=None)


def current_provider_context():
    return _PROVIDER_CONTEXT.get()


@contextmanager
def _provider_scope(runs):
    if not runs:
        yield
        return
    effort = min((run.profile.effort for run in runs), key=lambda item: _EFFORT_LEVEL[item])
    timed = [run.remaining() for run in runs if run.deadline is not None]
    context = ProviderCallContext(effort, max(0.0, min(timed)) if timed else None)
    token = _PROVIDER_CONTEXT.set(context)
    try:
        yield context
    finally:
        _PROVIDER_CONTEXT.reset(token)


def _listener_profile(listener, kind, args, runs):
    base = getattr(listener, "f4_profile", None)
    if base is None:
        base = getattr(getattr(listener, "__self__", None), "f4_profile", None)
    if isinstance(base, dict):
        base = base.get(kind)
    if callable(base):
        base = base(kind, *args)
    from ._allowance import ExecutionProfile
    if not isinstance(base, ExecutionProfile):
        _exhausted("An active profile cannot call a listener whose response bound is unknown.", runs[-1].profile.line)
    return base


def preflight_calls(world, calls):
    runs = active_runs(world)
    if not runs:
        return
    calls = tuple(calls)
    if not calls:
        return
    _check_deadlines(runs)
    exhausted = next((run for run in reversed(runs)
                      if run.calls + len(calls) > run.profile.max_calls), None)
    if exhausted is not None:
        _exhausted("An active profile does not have enough model calls for the entire scan.", exhausted.profile.line)
    bounds = [_listener_profile(listener, kind, args, runs).max_output_tokens
              for listener, kind, args in calls]
    needed_tokens = sum(bounds)
    for run in runs:
        remaining = run.profile.max_generated_tokens - run.generated_tokens - sum(run.pending_tokens)
        if needed_tokens > remaining:
            _exhausted("An active profile cannot cover the reserved responses for the entire scan.", run.profile.line)


def reserve_call(world, listener, kind, args=()):
    runs = active_runs(world)
    if not runs:
        return None
    _check_deadlines(runs)
    exhausted = [run for run in runs if run.calls >= run.profile.max_calls]
    if exhausted:
        _exhausted("An active profile has no model calls remaining.", exhausted[-1].profile.line)
    base = _listener_profile(listener, kind, args, runs)
    for run in runs:
        remaining = run.profile.max_generated_tokens - run.generated_tokens - sum(run.pending_tokens)
        if base.max_output_tokens > remaining:
            _exhausted("An active profile cannot call a listener with this response bound.", run.profile.line)
    for run in runs:
        run.calls += 1
        run.pending_tokens.append(base.max_output_tokens)
    return runs, base.max_output_tokens


def observe_reply(reservation, reply):
    from .runtime import Arrival
    from ._allowance import MeteredReply

    if reservation is None:
        return reply
    runs, reserved = reservation
    _check_deadlines(runs)
    if isinstance(reply, Arrival):
        return Arrival(observe_reply(reservation, reply.reply), reply.at)
    if not isinstance(reply, MeteredReply):
        _exhausted("An active profile needs a listener that reports generated usage.", runs[-1].profile.line)
    for run in runs:
        if not run.pending_tokens:
            _exhausted("An active profile has no reservation for this reply.", run.profile.line)
        if reserved not in run.pending_tokens:
            _exhausted("An active profile has no matching reservation for this reply.", run.profile.line)
        if reply.output_tokens > reserved:
            _exhausted("The listener exceeded its reserved response bound.", run.profile.line)
        if run.generated_tokens + reply.output_tokens > run.profile.max_generated_tokens:
            _exhausted("An active profile's generated response limit was exceeded.", run.profile.line)
    for run in runs:
        run.pending_tokens.remove(reserved)
        run.generated_tokens += reply.output_tokens
    return reply


async def await_reply(reservation, awaitable):
    if reservation is None:
        return await awaitable
    runs, _ = reservation
    remaining = min(run.remaining() for run in runs)
    if remaining <= 0:
        if hasattr(awaitable, "close"):
            awaitable.close()
        _check_deadlines(runs)
    try:
        with _provider_scope(runs):
            if remaining == float("inf"):
                reply = await awaitable
            else:
                reply = await asyncio.wait_for(awaitable, timeout=remaining)
            _check_deadlines(runs)
            return reply
    except asyncio.TimeoutError:
        _check_deadlines(runs)
        _exhausted("The active profile's time limit was exceeded.", runs[-1].profile.line)


def check_deadline(reservation):
    if reservation is not None:
        _check_deadlines(reservation[0])


def invoke_sync(reservation, callback, *args):
    """Call a listener under its profiles' deadline, or inline where threads can't start, as in a browser."""
    check_deadline(reservation)
    if reservation is None:
        return callback(*args)
    runs = reservation[0]
    with _provider_scope(runs) as context:
        remaining = context.remaining_seconds
        if remaining is None:
            reply = callback(*args)
        else:
            if remaining <= 0:
                _check_deadlines(runs)
                _exhausted("The active profile's time limit was exceeded.", runs[-1].profile.line)
            copied = copy_context()
            done = threading.Event()
            cancelled = threading.Event()
            result = []
            error = []

            def worker():
                if cancelled.is_set():
                    done.set()
                    return
                try:
                    result.append(copied.run(callback, *args))
                except BaseException as caught:
                    error.append(caught)
                finally:
                    done.set()

            try:
                threading.Thread(target=worker, daemon=True).start()
            except RuntimeError:
                worker()
            if not done.wait(remaining):
                cancelled.set()
                _check_deadlines(runs)
                earliest = min((run for run in runs if run.deadline is not None), key=lambda run: run.deadline)
                _exhausted("The active profile's time limit was exceeded.", earliest.profile.line)
            if error:
                raise error[0]
            reply = result[0]
    check_deadline(reservation)
    return reply


def _check_deadlines(runs):
    expired = [run for run in runs if run.deadline is not None and run.remaining() <= 0]
    if expired:
        _exhausted("The active profile's time limit was exceeded.", expired[-1].profile.line)


def _exhausted(message, line=None):
    raise EnglishError(message, line, stage="run", recoverable=True,
                       problem="model budget", teach="model_budget")
