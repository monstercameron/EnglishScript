from __future__ import annotations

from datetime import timedelta

from .._decisions import DecisionError
from ..lexer import EnglishError

NAME = "decisions"
LIBRARY_EFFECTS = {
    "verbs": {
        "request approval": {"effects": ("files",), "reads_external": True},
        "resolve the decision": {"effects": ("files",), "reads_external": True},
        "take the decision": {"effects": ("files",), "reads_external": True},
    },
    "values": {
        "current approval request id": {"reads_external": True},
        "recorded decision": {"reads_external": True},
    },
}

SOURCE = """
An approval outcome is one of approved, rejected or timed out.
To request approval for a subject (text) from an actor (text) with a prompt (text) within a period (time) as a request key (text) is done by the library.
To resolve the decision for a request id (text) is done by the library.
To work out the current approval request id (text) is done by the library.
To take the decision for a request id (text) is done by the library.
To work out the recorded decision (text, if any) for a request id (text) is done by the library.
"""


def _store(world):
    if world.offline:
        who = "A program run by the sandbox" if world.sandboxed else "A test run"
        raise EnglishError(f"{who} asks nobody for a decision and records none.", stage="run",
                           recoverable=True)
    store = getattr(world, "decision_store", None)
    if store is None:
        raise EnglishError("Run this program with a host-configured decision store.", stage="run")
    return store


def verb_request_approval(world, subject, actor, prompt, period, request_key):
    try:
        request_keys = getattr(world, "decision_request_keys", None)
        if request_keys is None:
            request_keys = world.decision_request_keys = set()
        if request_key in request_keys:
            raise DecisionError("this approval request key has already been used in this run")
        seconds = float(period)
        if not 0 < seconds < 3153600000:
            raise DecisionError("the approval period must be greater than zero and less than 100 years")
        store = _store(world)
        request = store.request(
            world.decision_workflow_id, world.program, subject=subject, actor=actor,
            choices=("approved", "rejected"), prompt=prompt,
            deadline=store.clock() + timedelta(seconds=seconds), request_key=request_key,
        )
        request_keys.add(request_key)
        world.decision_request_id = request.request_id
    except DecisionError as error:
        raise EnglishError(str(error), stage="run") from error


def value_current_approval_request_id(world):
    return getattr(world, "decision_request_id", None) or ""


def verb_resolve_the_decision(world, request_id):
    _store(world)
    try:
        choice = wait_for_decision(world, request_id)
    except DecisionError as error:
        raise EnglishError(str(error), stage="run") from error
    world.decision_values[request_id] = choice


def wait_for_decision(world, request_id):
    from .._decision_wait import wait_for_decision as wait

    return wait(world, request_id)


def verb_take_the_decision(world, request_id):
    store = _store(world)
    if request_id in world.decision_values:
        return
    session = getattr(world, "decision_session", None)
    replay = getattr(session, "replay_decision", None)
    if callable(replay):
        choice = replay(request_id)
        if choice is not None:
            world.decision_values[request_id] = choice
            return
    try:
        choice = store.claim_decision(world.decision_workflow_id, request_id, world.program)
    except DecisionError as error:
        raise EnglishError(str(error), stage="run") from error
    if choice is not None:
        world.decision_values[request_id] = choice
        resume = getattr(session, "resume_at_decision", None)
        if callable(resume):
            resume(request_id, choice)


def value_recorded_decision(world, request_id):
    _store(world)
    return world.decision_values.get(request_id)
