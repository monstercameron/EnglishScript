from __future__ import annotations

OUTCOME = "approval outcome"
USAGE = 'For example: Wait for the decision on the request id and let the outcome be the decision.'

def wait_for_decision(world, request_id):
    if request_id in getattr(world, "decision_values", {}):
        return world.decision_values[request_id]
    session = getattr(world, "decision_session", None)
    replay = getattr(session, "replay_decision", None)
    if callable(replay):
        outcome = replay(request_id)
        if outcome is not None:
            return outcome
    store = getattr(world, "decision_store", None)
    if store is None:
        from ._decisions import DecisionError
        raise DecisionError("Run this program with a host-configured decision store.")
    requests = store.resume(world.decision_workflow_id, world.program)
    request = next((item for item in requests if item.request_id == request_id), None)
    if request is None:
        from ._decisions import DecisionError
        raise DecisionError("unknown decision request")
    if request.status == "pending":
        if getattr(world, "decision_lock", None) is not None:
            commit = getattr(session, "commit_decisions", None)
            if not callable(commit):
                from ._decisions import DecisionError
                raise DecisionError("a pending decision needs a resumable decision session to commit prior decisions")
            commit()
        from ._decision_resume import DecisionSuspended
        raise DecisionSuspended(request.request_id, request.deadline,
                                {"request_id": request.request_id, "deadline": request.deadline})
    if request.status == "timed_out":
        store.claim_decision(world.decision_workflow_id, request_id, world.program, consume_timeout=True)
        _resume_at_decision(world, request_id, "timed out")
        return "timed out"
    if request.status == "decided":
        choice = store.claim_decision(world.decision_workflow_id, request_id, world.program)
        _resume_at_decision(world, request_id, choice)
        return choice
    if request.status == "consumed":
        from ._decisions import DecisionError
        raise DecisionError("this decision has already been consumed")
    from ._decisions import DecisionError
    raise DecisionError("the decision request has an unknown status")


def _resume_at_decision(world, request_id, outcome):
    session = getattr(world, "decision_session", None)
    resume = getattr(session, "resume_at_decision", None)
    if callable(resume):
        resume(request_id, outcome)


def ahead(compiler, sentence):
    return ("decisions" in compiler.libraries
            and sentence.at_words("wait", "for", "the", "decision", "on"))


def _outcome_name(compiler, sentence):
    from ._comparison import _read_reply

    sentence.expect_word("and")
    sentence.expect_word("let", hint=USAGE, teach="sentence_form")
    name, tokens, _ = _read_reply(compiler, sentence, USAGE, OUTCOME)
    for word in ("be", "the", "decision"):
        sentence.expect_word(word, hint=USAGE, teach="sentence_form")
    return name, tokens


def statement(compiler, sentence):
    from .prover import SAsk, SOpaque, SSeq

    line = sentence.line
    for word in ("wait", "for", "the", "decision", "on"):
        sentence.expect_word(word)
    request_id = compiler.expr(sentence)
    compiler.need(sentence, request_id)
    if compiler.base_prim(request_id.type) != "text":
        sentence.fail("Name an approval request id, which is text.", teach="type")
    named = _outcome_name(compiler, sentence) if sentence.at_word("and") else None
    compiler.end(sentence)
    compiler.check_disclosure_sink(sentence, request_id, "the decision store")
    compiler.record_effect("files", line, replayable=True)
    compiler.record_read_external(line, replayable=True)
    compiler.record_wait(line, replayable=True)
    request_fn = request_id.fn
    slot = None if named is None else compiler.bind_reply(sentence, *named, OUTCOME, "decision on a request")

    def run(env):
        from .libraries.decisions import verb_resolve_the_decision

        request = request_fn(env)
        verb_resolve_the_decision(env.world, request)
        if slot is not None:
            env.vars[slot] = env.world.decision_values[request]

    step = run
    step.sym = SOpaque('"Wait for the decision"', line)
    if slot is not None:
        outcome = SAsk(slot, named[0], "decision", OUTCOME, line, cset=compiler.choice_sets[OUTCOME])
        step.sym = SSeq((step.sym, outcome))
    step.line = line
    return step
