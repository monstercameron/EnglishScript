from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from fractions import Fraction

from .lexer import EnglishError


def reconsider_ahead(sentence):
    return sentence.peek().is_word("reconsider") and sentence.peek(1).is_word("whether")


def reconsider(compiler, sentence):
    from .compiler import Expr, Sentence, base, is_opt
    from .runtime import RecordValue, alive
    from . import _judged_adjectives as judged_syntax

    usage = ('Write: Reconsider whether <subject> is <judged adjective> about <evidence> and set '
             '<the same subject>\'s <assessment field> to the assessment.')
    sentence.expect_word("reconsider", hint=usage, teach="judge_form")
    sentence.expect_word("whether", hint=usage, teach="judge_form")
    split = next((index for index in range(sentence.i, len(sentence.toks) - 1)
                  if sentence.toks[index].is_word("is")), None)
    if split is None or split == sentence.i:
        sentence.fail('After "Reconsider whether", name the subject and a judged adjective.',
                      hint=usage, teach="judge_form")
    subject_tokens = sentence.toks[sentence.i:split]
    predicate_at = split + 1
    about_at = next((index for index in range(predicate_at + 1, len(sentence.toks) - 1)
                     if sentence.toks[index].is_word("about")), None)
    if about_at is None or about_at == predicate_at:
        sentence.fail('Name the judged adjective, then write "about <evidence>".',
                      hint=usage, teach="judge_form")
    adjective_tokens = sentence.toks[predicate_at:about_at]
    definition = judged_syntax._definition_for_name(
        compiler, " ".join(token.low for token in adjective_tokens),
    )
    if definition is None:
        sentence.fail('The subject needs a declared judged adjective after "is".',
                      adjective_tokens[0], teach="judge_form")
    conjunction = next((index for index in range(about_at + 1, len(sentence.toks) - 3)
                        if sentence.toks[index].is_word("and")
                        and sentence.toks[index + 1].is_word("set")), None)
    if conjunction is None or conjunction == about_at + 1:
        sentence.fail('Give evidence after "about", then say "and set" the resulting assessment.',
                      hint=usage, teach="judge_form")
    evidence_tokens = sentence.toks[about_at + 1:conjunction]
    tail = sentence.toks[conjunction + 2:-1]
    possessive = next((index for index, token in enumerate(tail) if token.kind == "POS"), None)
    if possessive is None:
        sentence.fail('After "and set", repeat the subject and name its assessment field.',
                      hint=usage, teach="judge_form")
    owner_tokens = tail[:possessive]
    if tuple(token.low for token in owner_tokens) != tuple(token.low for token in subject_tokens):
        sentence.fail('The subject after "set" must be the same one whose evidence was assessed.',
                      owner_tokens[0] if owner_tokens else sentence.peek(), teach="judge_form")
    after = tail[possessive + 1:]
    if len(after) < 4 or [token.low for token in after[-3:]] != ["to", "the", "assessment"]:
        sentence.fail('End with "to the assessment".', after[0] if after else sentence.peek(),
                      hint=usage, teach="judge_form")
    field_name = " ".join(token.low for token in after[:-3])
    if not field_name:
        sentence.fail("Name the field that stores this assessment.", teach="judge_form")

    subject_sentence = Sentence(sentence.line, list(subject_tokens) + [sentence.toks[-1]])
    subject = compiler.expr(subject_sentence)
    compiler.need(subject_sentence, subject)
    compiler.end(subject_sentence)
    evidence_sentence = Sentence(sentence.line, list(evidence_tokens) + [sentence.toks[-1]])
    evidence = compiler.expr(evidence_sentence)
    compiler.need(evidence_sentence, evidence)
    compiler.end(evidence_sentence)
    if not compiler.fits(evidence.type, "text"):
        sentence.fail_span('The evidence after "about" must be text, so the judge receives a stable, reviewable input.',
                           evidence.span, teach="types")
    if subject.type not in compiler.kinds or compiler.kinds[subject.type].is_record:
        sentence.fail_span("A reconsidered subject must be a thing in the world.", subject.span, teach="judge_form")
    actual = judged_syntax.semantic_for(compiler, subject.type, definition.name)
    if actual is None:
        sentence.fail('This judged adjective is not defined for the subject\'s kind.',
                      adjective_tokens[0], teach="judge_form")
    if subject.type != definition.kind and judged_syntax.semantic_for(compiler, subject.type, definition.name) is None:
        sentence.fail('This judged adjective is not visible for the subject\'s kind.',
                      adjective_tokens[0], teach="shared")

    target = compiler.member_expr(subject, field_name)
    compiler.check_target(sentence, target)
    target_type = target.type
    if not is_opt(target_type) or not base(target_type).startswith("assessment of "):
        sentence.fail(f'The "{field_name}" field must have type "assessment of {compiler.describe("percent")}, if any".',
                      owner_tokens[0], teach="types")
    assessment_kind = base(target_type)
    kind = compiler.kinds.get(assessment_kind)
    if kind is None or not getattr(kind, "generic_origin", None) or kind.generic_origin.name != "assessment":
        sentence.fail(f'The "{field_name}" field must use the standard generic assessment record.',
                      owner_tokens[0], teach="types")
    if kind.fields.get("value") != "percent":
        sentence.fail('This judged adjective produces a percent, so its assessment field must be "assessment of percent".',
                      owner_tokens[0], teach="types")
    for required, expected in (("likelihood", "percent?"), ("fingerprint", "text"),
                               ("assessment time", "text"), ("judge provider", "text"),
                               ("superseded mark", "yes or no")):
        if kind.fields.get(required) != expected:
            sentence.fail(f'The generic assessment record needs a "{required}" field of type {expected}.',
                          owner_tokens[0], teach="types")
    if compiler.current_reaction_effects is not None:
        dependencies = getattr(compiler.current_reaction_effects, "assessment_dependencies", None)
        if dependencies is None:
            compiler.current_reaction_effects.assessment_dependencies = dependencies = []
        dependencies.append(((compiler.kinds[subject.type].name, field_name), evidence.field_deps, sentence.line))
    compiler.check_disclosure_sink(sentence, evidence, "a judge")
    compiler.no_change_here(sentence, "reconsider an assessment")
    compiler.record_effect("judge", sentence.line)
    if not compiler.pc_imagined_stack:
        from ._undo_syntax import cannot_be_taken_back
        cannot_be_taken_back(compiler, sentence.line, "records an assessment")
    previous_target = getattr(compiler, "_assessment_write_field", None)
    compiler._assessment_write_field = (compiler.kinds[subject.type].name, field_name)
    slot = f"\0assessment:{compiler.uid()}"
    pending_slot = f"{slot}:pending"
    assessment_expr = Expr(target_type, lambda env, slot=slot: env.vars[slot])
    assessment_expr.text = "the assessment"
    assessment_expr.integrity = "opinion"
    assessment_expr.integrity_from = "a reconsidered judge assessment"
    try:
        assign = compiler.finish_assignment(sentence, target, assessment_expr, assessment_expr)
    finally:
        compiler._assessment_write_field = previous_target
    compiler.asking = True
    subject_fn, evidence_fn = subject.fn, evidence.fn
    predicate = " ".join(token.low for token in adjective_tokens)
    question = f"How likely is this {compiler.kinds[definition.kind].word} to be {predicate}?\n" + \
        "\n".join(f"- {criterion}" for criterion in definition.criteria)
    state_sym = evidence.sym
    field_kind = kind.name
    sentence.i = len(sentence.toks) - 1
    compiler.end(sentence)

    def step(env):
        from .compiler import ask_judge, judge_key, judge_request, no_model

        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        subject_value = alive(subject_fn(env))
        evidence_value = evidence_fn(env)
        canonical = json.dumps(evidence_value, ensure_ascii=False, sort_keys=True,
                               separators=(",", ":"))
        evidence_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        now = _clock(world)
        key_id = (subject_value.serial, field_name)
        state = evidence_value
        request = judge_request(question, state, None)
        cache_key = judge_key(request, world.handler_identity("judge"))
        pending = env.vars.get(pending_slot)
        if pending is None or pending[0] != subject_value.serial or pending[1] != evidence_hash:
            _check_rate_limit(world, key_id, now, sentence.line)
            committed = world.globals.vars.get("\0assessments", {})
            epoch = committed.get("epochs", {}).get(key_id, 0) + 1
            serial = getattr(world, "assessment_request_serial", 0) + 1
            world.assessment_request_serial = serial
            reconsider_key = ("reconsider", epoch, serial, cache_key)
            pending = (subject_value.serial, evidence_hash, epoch, reconsider_key)
            env.vars[pending_slot] = pending
            world.answers.pop(cache_key, None)
        else:
            epoch, reconsider_key = pending[2], pending[3]
        if reconsider_key in world.answers:
            answer = world.answers[reconsider_key]
        elif cache_key in world.answers:
            answer = world.answers.pop(cache_key)
            world.answers[reconsider_key] = answer
        else:
            answer = ask_judge(world, question, state, None)
            world.answers.pop(cache_key, None)
            world.answers[reconsider_key] = answer
        old = target.fn(env)
        provider = _provider_name(world)
        assessed_at = now if isinstance(now, str) else str(now)
        value = RecordValue(field_kind, (
            ("value", answer[0]), ("likelihood", answer[1]), ("fingerprint", evidence_hash),
            ("assessment time", assessed_at), ("judge provider", provider), ("superseded mark", False),
        ))
        env.vars[slot] = value
        before = world.noting(subject_value) if world.reactions else None
        world.changed = True
        assign(env)
        committed = world.globals.vars.get("\0assessments", {})
        epochs = dict(committed.get("epochs", {}))
        epochs[key_id] = epochs.get(key_id, 0) + 1
        history = {key: list(records) for key, records in committed.get("history", {}).items()}
        if old is not None:
            archive = history.setdefault(key_id, [])
            archive.append(old.copy_with({"superseded mark": True}) if hasattr(old, "copy_with") else old)
        world.globals.vars["\0assessments"] = {
            "epoch": committed.get("epoch", 0) + 1,
            "epochs": epochs,
            "history": history,
        }
        env.vars.pop(pending_slot, None)
        if before is not None:
            awaiting, world.awaiting = world.awaiting, False
            try:
                world.react(before)
            finally:
                world.awaiting = awaiting

    step.line = sentence.line
    from .prover import SOpaque
    step.sym = SOpaque("reconsidering a judge assessment", sentence.line)
    return step


def check_reassessment_cycles(effects, triggers):
    dependencies = getattr(effects, "assessment_dependencies", ())
    watched_fields = set().union(*(getattr(adj, "field_deps", ()) for _, _, adj, _, _, _ in triggers))
    targets = {target for target, _, _ in dependencies}
    graph = {target: set() for target in targets}
    for target, evidence_fields, _ in dependencies:
        for dependency in evidence_fields:
            if dependency in targets:
                graph[dependency].add(target)

    def closes_cycle(start):
        visited = {start}
        pending = list(graph[start])
        while pending:
            following = pending.pop()
            if following == start:
                return True
            if following not in visited:
                visited.add(following)
                pending.extend(graph[following])
        return False

    for watched, _, line in dependencies:
        if watched in watched_fields and closes_cycle(watched):
            if watched in graph[watched]:
                message = (
                    "This reaction watches the assessment field that it uses as its own evidence. "
                    "Reconsideration would change that evidence and trigger another reconsideration."
                )
            else:
                message = (
                    "This reaction watches an assessment in a cycle of mutually dependent assessment evidence. "
                    "Changing one assessment could trigger the cycle again."
                )
            raise EnglishError(
                message,
                line, stage="compile", problem="reassessment cycle", teach="judge_form",
            )


def refuses_manual_write(compiler, sentence, target):
    if target.target is None or target.target[0] != "field":
        return
    _, _, name, kind = target.target
    if not kind.is_record and getattr(kind, "fields", {}).get(name, "").startswith("assessment of ") \
            and getattr(compiler, "_assessment_write_field", None) != (kind.name, name):
        sentence.fail_span(f'{kind.word.capitalize()}\'s {name} stores a reconciled assessment. Fill it with "Reconsider".',
                           target.span, teach="judge_form")


def _clock(world):
    strands = getattr(world, "strands", None)
    if strands is not None:
        return strands.now()
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _check_rate_limit(world, key, now, line):
    rates = getattr(world, "judge_forms", None)
    if rates is None:
        world.judge_forms = rates = {}
    if isinstance(now, (int, float, Fraction)):
        moment = float(now)
    else:
        moment = time.monotonic()
    recent = [stamp for stamp in rates.get(key, ()) if moment - stamp < 60]
    if len(recent) >= 5:
        raise EnglishError("This subject has already been reconsidered five times in the last minute.",
                           line, stage="run", recoverable=True, problem="assessment rate limit",
                           teach="judge_form")
    recent.append(moment)
    rates[key] = recent


def _provider_name(world):
    active = world.active_handler("judge")
    if active is not None:
        return getattr(active, "name", None) or getattr(active, "__name__", None) or type(active).__name__
    listener = world.judge or world.judges
    if listener is None:
        return "unknown"
    return getattr(listener, "name", None) or getattr(listener, "__name__", None) or type(listener).__name__


def watched_properties(triggers):
    """What a reaction watches: {(kind, property)}, or (kind, "is <adjective>") for a stored adjective."""
    watched = set()
    for kind, _, adjective, _, _, _ in triggers:
        watched |= set(adjective.field_deps)
        if adjective.stored:
            watched.add((kind.name, f"is {adjective.name}"))
    return watched


def check_cycles_between_reactions(compiler):
    """Refuse a judgement that sets off reactions which change its own evidence and ask for it again."""
    reactions = list({id(effects): effects for _, effects in compiler.reaction_effects}.values())
    asking = [effects for effects in reactions if getattr(effects, "assessment_dependencies", None)]
    if not asking:
        return

    def meets(first, second):
        return first[1] == second[1] and (compiler.is_subkind(first[0], second[0])
                                          or compiler.is_subkind(second[0], first[0]))

    def reached_from(start):
        reached, pending = {start}, [start]
        while pending:
            changed = pending.pop()
            for effects in reactions:
                if any(meets(changed, watched) for watched in getattr(effects, "watched", ())):
                    new = _changed_properties(effects) - reached
                    reached |= new
                    pending.extend(new)
        return reached

    for effects in asking:
        for target, evidence, line in effects.assessment_dependencies:
            reached = reached_from(target)
            if any(meets(one, other) for one in reached for other in evidence) and any(
                    meets(one, other) for one in reached for other in effects.watched):
                raise EnglishError(
                    f"This judgement would ask for itself again: a reaction to its {target[1]} changes the evidence "
                    "it is about.", line, stage="compile", problem="reassessment cycle", teach="judge_form",
                    hint="Let the later reaction change something that this judgement does not read.")


def _changed_properties(effects):
    return {(key[1], key[2] if key[0] == "field" else f"is {key[2]}")
            for key, _, _ in effects.changes if key[0] in ("field", "mark")}
