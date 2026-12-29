from __future__ import annotations

import re
from fractions import Fraction

from ._allowance import release_call
from .lexer import EnglishError
from .runtime import ESSet, Env, Thing, _NeedAnswer, thing_state


def is_semantic_let(s):
    return s.at_words("let") and any(t.is_word("where") for t in s.toks[s.i:]) and s.line.terminator == ":"


def _score(value):
    if value is None:
        return Fraction(0)
    return Fraction(value)


def _scan_limit_error(limit, line):
    return EnglishError(
        f"The semantic scan has more than {limit} items to judge; no items were sent to a judge.",
        line, stage="run", recoverable=True, problem="a scan limit", teach="scan_limit",
    )


def _reserve_judge_batches(world, requests, indices, line):
    if not world.allowance_stack:
        return None
    if world.judges is None or world.active_handler("judge") is not None:
        from ._allowance import _exhausted
        raise _exhausted("An allowance-bounded semantic scan needs a batch judge with a declared execution profile.", line)

    from ._allowance import reserve_call
    from .compiler import fresh_request

    reservations = []
    try:
        for start in range(0, len(indices), 32):
            batch = indices[start:start + 32]
            args = ([fresh_request(requests[index]) for index in batch],)
            reservations.append(reserve_call(world, world.judges, "judges", args))
    except BaseException:
        for reservation in reservations:
            release_call(world, reservation)
        raise
    return reservations


def _reserve_individual_judges(world, requests, indices, line):
    if not world.allowance_stack:
        return None
    if world.active_handler("judge") is not None:
        from ._allowance import _exhausted
        raise _exhausted("An allowance-bounded semantic scan needs a directly profiled judge listener.", line)

    from ._allowance import reserve_call
    from .compiler import fresh_request

    if world.judge is not None:
        listener, kind = world.judge, "judge"
    else:
        listener, kind = world.judges, "judges"
    reservations = []
    try:
        for index in indices:
            request = fresh_request(requests[index])
            args = ((request["question"], request["state"], request["choices"], request["meanings"])
                    if kind == "judge" else ([request],))
            reservations.append(reserve_call(world, listener, kind, args))
    except BaseException:
        for reservation in reservations:
            release_call(world, reservation)
        raise
    return reservations


async def _answer_judge_request(world, request, key, active_handler):
    from .compiler import ProviderValue, ask_judge, fresh_request, judge_answer, judged, judgement_of, metered_answer

    if active_handler is None:
        await judge_answer(world, request, key, False)
        return
    if isinstance(active_handler, ProviderValue):
        ask_judge(world, request["question"], request["state"], None)
        return

    fresh = fresh_request(request)
    if isinstance(active_handler, tuple) and len(active_handler) >= 2:
        listener = active_handler[1]
        batch_listener = active_handler[2] if len(active_handler) > 2 else None
        if listener is not None:
            result = await metered_answer(
                world, "judge", listener, fresh["question"], fresh["state"],
                fresh["choices"], fresh["meanings"],
            )
        else:
            result = judged(
                await metered_answer(world, "judges", batch_listener, [fresh]), [request]
            )[0]
    else:
        result = await metered_answer(
            world, "judge", active_handler, fresh["question"], fresh["state"],
            fresh["choices"], fresh["meanings"],
        )
    world.answers[key] = judgement_of(result, request)


def _preflight_semantic_judges(world, requests, indices, batched, active_handler):
    from ._profiles import preflight_calls
    from .compiler import fresh_request

    calls = []
    if batched:
        for start in range(0, len(indices), 32):
            batch = indices[start:start + 32]
            args = ([fresh_request(requests[index]) for index in batch],)
            calls.append((world.judges, "judges", args))
    elif active_handler is not None:
        if isinstance(active_handler, tuple) and len(active_handler) >= 2:
            listener = active_handler[1]
            batch_listener = active_handler[2] if len(active_handler) > 2 else None
            if listener is not None:
                for index in indices:
                    request = fresh_request(requests[index])
                    args = (request["question"], request["state"], request["choices"], request["meanings"])
                    calls.append((listener, "judge", args))
            elif batch_listener is not None:
                calls.extend(
                    (batch_listener, "judges", ([fresh_request(requests[index])],))
                    for index in indices
                )
            else:
                calls.extend(
                    (None, "judges", ([fresh_request(requests[index])],))
                    for index in indices
                )
        elif callable(active_handler):
            for index in indices:
                request = fresh_request(requests[index])
                args = (request["question"], request["state"], request["choices"], request["meanings"])
                calls.append((active_handler, "judge", args))
    elif world.judge is not None:
        for index in indices:
            request = fresh_request(requests[index])
            args = (request["question"], request["state"], request["choices"], request["meanings"])
            calls.append((world.judge, "judge", args))
    elif world.judges is not None:
        for index in indices:
            calls.append((world.judges, "judges", ([fresh_request(requests[index])],)))
    preflight_calls(world, calls)


def filter_semantically(env, source, kind, pure_filters, item_slot, question, state_for,
                        threshold, judge_limit, top_k=None, set_result=False, line=None):
    from .compiler import judge_key, judge_request, judgement_of, judges_answers

    candidates = []
    for original_index, item in enumerate(source):
        frame = Env(env)
        frame.vars[item_slot] = item
        if all(test(frame) for test in pure_filters):
            candidates.append((original_index, item))

    if judge_limit is not None and len(candidates) > judge_limit:
        raise _scan_limit_error(judge_limit, line)

    world = env.world
    if candidates and world.judge is None and world.judges is None and world.active_handler("judge") is None:
        from .compiler import no_model
        raise no_model()

    requests = []
    for _, item in candidates:
        state = state_for(item)
        requests.append(judge_request(question, state, None))

    active_judge = world.active_handler("judge")
    handler_id = world.handler_identity("judge")
    keys = [judge_key(request, handler_id) for request in requests]
    for key in keys:
        if key not in world.answers and key in world.given:
            raise world.given.pop(key)
    scores = {}
    needed = []
    seen = set()
    for index, key in enumerate(keys):
        if key not in world.answers and key not in seen:
            needed.append(index)
        seen.add(key)

    if needed:
        if judge_limit is None and not world.allowance_stack:
            from ._allowance import _exhausted
            raise _exhausted("This semantic scan needs an active allowance or an explicit judge limit.", line)
        batched = (world.judges is not None and not getattr(world.judges, "sequential", False)
                   and active_judge is None)
        _preflight_semantic_judges(world, requests, needed, batched, active_judge)
        if batched:
            reservations = _reserve_judge_batches(world, requests, needed, line)
            batches = [needed[start:start + 32] for start in range(0, len(needed), 32)]
            if world.awaiting:
                from .compiler import group_answers

                async def answer_all_batches():
                    try:
                        for index, batch in enumerate(batches):
                            reservation = reservations[index] if reservations is not None else None
                            release_call(world, reservation)
                            if reservations is not None:
                                reservations[index] = None
                            await group_answers(
                                world, [requests[index] for index in batch],
                                [keys[index] for index in batch], [line for _ in batch],
                            )
                    finally:
                        for reservation in reservations or ():
                            release_call(world, reservation)

                raise _NeedAnswer(answer_all_batches)
            try:
                for batch_index, batch in enumerate(batches):
                    reservation = reservations[batch_index] if reservations is not None else None
                    release_call(world, reservation)
                    if reservations is not None:
                        reservations[batch_index] = None
                    replies = judges_answers(world, [requests[index] for index in batch])
                    for index, reply in zip(batch, replies):
                        world.answers[keys[index]] = judgement_of(reply, requests[index])
            finally:
                for reservation in reservations or ():
                    release_call(world, reservation)
        else:
            reservations = _reserve_individual_judges(world, requests, needed, line)
            if world.awaiting:
                async def answer_individual_judges():
                    try:
                        for position, (index, reservation) in enumerate(
                            zip(needed, reservations or [None] * len(needed))
                        ):
                            release_call(world, reservation)
                            if reservations is not None:
                                reservations[position] = None
                            await _answer_judge_request(world, requests[index], keys[index], active_judge)
                    finally:
                        for reservation in reservations or ():
                            release_call(world, reservation)

                raise _NeedAnswer(answer_individual_judges)
            try:
                from .compiler import ask_judge
                for position, index in enumerate(needed):
                    reservation = reservations[position] if reservations is not None else None
                    release_call(world, reservation)
                    if reservations is not None:
                        reservations[position] = None
                    request = requests[index]
                    ask_judge(world, request["question"], request["state"], None)
            finally:
                for reservation in reservations or ():
                    release_call(world, reservation)

    for index, key in enumerate(keys):
        stored = world.answers[key]
        scores[index] = _score(stored[0] if isinstance(stored, tuple) else stored)

    accepted = [(idx, item, scores[idx]) for idx, (orig, item) in enumerate(candidates)
                if scores[idx] >= threshold]
    if top_k is not None:
        accepted.sort(key=lambda entry: (-entry[2], _serial(entry[1], entry[0])))
        accepted = accepted[:top_k]
    else:
        accepted.sort(key=lambda entry: entry[0])
    values = [item for _, item, _ in accepted]
    return ESSet(values) if set_result else tuple(values)


def _serial(item, fallback):
    return item.serial if isinstance(item, Thing) else fallback


def public_thing_state(compiler, kind, item):
    K = compiler.kinds[kind]
    fields = [(name, compiler.runtime_type(type_)) for name, type_ in K.fields.items()
              if name not in K.private_fields and not compiler.type_contains_protected(type_)]
    return thing_state(item, K.word, fields)


def _pure_filter(c, expression):
    dependencies = expression.call_deps
    for _, proc in c.procs.every():
        if id(proc) in dependencies and not c._looks_pure_now(proc):
            return False
    for _, workout in c.workouts.every():
        if id(workout) in dependencies and (
            workout.asks or workout.direct_effects or workout.actual_effects
            or workout.direct_reads_external is not None or workout.actual_reads_external is not None
        ):
            return False
    return True


def compile_semantic_let(compiler, sentence):
    from . import _policy_syntax as policy_syntax
    from .compiler import Binding, Expr, SAssign, Sentence, asking, is_list, is_set, item_type, set_item_type
    from ._semantic_proof import SSemanticFilter

    s = sentence
    s.next()
    s.eat_word("the")
    name_tokens = []
    while s.peek().kind == "WORD" and not s.at_word("be"):
        name_tokens.append(s.next())
    if not name_tokens:
        s.fail('After "Let" comes the name of the variable, as in "Let matches be all articles where:".', teach="let_form")
    name = " ".join(t.low for t in name_tokens)
    compiler.check_new_name(s, name_tokens, "a name")
    compiler.name_is_new(s, name, name_tokens[0], local=compiler.scope is not compiler.globals)
    declared = compiler.bracket_type(s) if s.eat_punct("(") else None
    s.expect_word("be", teach="let_form")
    source_start = s.i
    where_at = next((i for i in range(source_start, len(s.toks)) if s.toks[i].is_word("where")), None)
    if where_at is None:
        s.fail('A semantic collection query ends its heading with "where:".', teach="list")
    query = Sentence(s.line, s.toks[source_start:where_at] + [s.toks[-1]])
    if query.at_word("all") or compiler.noun_ahead(query, plural_only=True):
        coll = compiler.collection(query, plural=True)
        compiler.end(query)
        kind = coll.kind
        source = Expr("list of " + kind, lambda env, fn=coll.fn: tuple(fn(env)))
        source.protected = coll.protected
        source.protected_from = coll.protected_from
        source.role_deps, source.global_deps = coll.role_deps, coll.global_deps
        source.call_deps, source.source_deps = coll.call_deps, coll.source_deps
        source.integrity, source.integrity_from = coll.integrity, coll.integrity_from
        source.field_deps = coll.field_deps
    else:
        source = compiler.whole_value(query, declared)
        compiler.end(query)
        if is_list(source.type):
            kind = item_type(source.type)
        elif is_set(source.type):
            kind = set_item_type(source.type)
        else:
            s.fail_span(f'A semantic "where:" filters a typed list, set or group, not {compiler.describe(source.type)}.',
                        source.span, teach="list")
    if kind not in compiler.kinds or compiler.kinds[kind].is_record:
        s.fail_span("A semantic collection needs items of one declared kind.", source.span, teach="list")
    if source.protected:
        s.fail_span(f'You cannot send private data ({source.protected_from or compiler._protected_reason_for_type(kind)}) to a judge.',
                    source.span, teach="privacy")
    if s.line.terminator != ":":
        s.fail('A semantic collection query opens a block, so it ends with a colon.', s.peek(), teach="colon")
    children = s.line.children
    if not children:
        s.fail('A semantic "where:" needs its conditions and judge clause indented underneath it.', teach="list")

    slot = f"\0semantic_item_{compiler.uid()}"
    child_scope = compiler.scope.__class__(compiler.scope)
    binding = Binding(compiler.kinds[kind].word, kind, focus=True, slot=slot)
    child_scope.names[binding.name] = binding
    child_scope.names["\0it"] = Binding("\0it", kind, focus=True, slot=slot)
    if source.protected:
        binding.protected = True
        binding.protected_from = source.protected_from

    pure_filters, pure_syms, question, threshold, judge_limit, top_k = [], [], None, None, None, None
    saved_scope = compiler.scope
    compiler.scope = child_scope
    try:
        for child in children:
            line = child.text.strip()
            low = line.casefold()
            if low.startswith("according to a judge,"):
                if question is not None:
                    Sentence(child).fail("A semantic collection has one judge condition.", teach="judge_form")
                body = line[len("According to a judge,"):].strip()
                marker = " with at least "
                pivot = body.casefold().rfind(marker)
                suffix = " confidence."
                if pivot < 0 or not body.casefold().endswith(suffix):
                    Sentence(child).fail('After "According to a judge," give a condition and its minimum confidence.', teach="judge_form")
                condition_text = body[:pivot].strip().rstrip(".")
                limit_text = body[pivot + len(marker):-len(suffix)].strip()
                private_reference = next(
                    (field for field in compiler.kinds[kind].fields
                     if field in compiler.kinds[kind].private_fields and re.search(r"(?<!\w)" + re.escape(field) + r"(?!\w)", condition_text, re.IGNORECASE)),
                    None,
                )
                if private_reference is not None:
                    Sentence(child).fail(
                        f'The judge condition refers to the private "{private_reference}" property of {compiler.kinds[kind].word}.',
                        teach="privacy",
                    )
                if not limit_text.endswith("%"):
                    Sentence(child).fail('A judge confidence is a percentage, such as "with at least 80% confidence."', teach="judge_form")
                try:
                    threshold = Fraction(limit_text[:-1].replace(",", "")) / 100
                except (ValueError, ZeroDivisionError):
                    Sentence(child).fail('A judge confidence is a percentage from 0% to 100%.', teach="judge_form")
                if not 0 <= threshold <= 1:
                    Sentence(child).fail('A judge confidence is a percentage from 0% to 100%.', teach="judge_form")
                question = "Is this true: " + condition_text + "?"
                continue
            if low.startswith("judge at most "):
                if judge_limit is not None:
                    Sentence(child).fail('Write one "Judge at most ..." limit.', teach="count")
                words = child.text.strip().split()
                try:
                    judge_limit = int(words[3])
                except (ValueError, IndexError):
                    Sentence(child).fail('Write "Judge at most 100 articles."', teach="count")
                if judge_limit < 1 or str(judge_limit) != words[3].rstrip("."):
                    Sentence(child).fail('The judge limit is a whole number greater than zero.', teach="count")
                target = " ".join(words[4:]).rstrip(".").casefold()
                if target not in (compiler.kinds[kind].plural, "items"):
                    Sentence(child).fail(
                        f'Name the items being judged: "Judge at most {judge_limit} {compiler.kinds[kind].plural}."',
                        teach="count",
                    )
                continue
            if low.startswith("keep the ") and low.endswith(" most relevant."):
                if top_k is not None:
                    Sentence(child).fail('Write one "Keep the ... most relevant." limit.', teach="count")
                words = child.text.strip().split()
                try:
                    top_k = int(words[2])
                except (ValueError, IndexError):
                    Sentence(child).fail('Write "Keep the 5 most relevant."', teach="count")
                if top_k < 0 or str(top_k) != words[2]:
                    Sentence(child).fail('The relevance limit is a whole number zero or greater.', teach="count")
                continue
            pure_line = Sentence(child)
            pure_line.i = 0
            cond = compiler.condition(pure_line)
            compiler.end(pure_line)
            if not _pure_filter(compiler, cond):
                pure_line.fail_span(
                    'A semantic "where:" pushes down only conditions that are pure and do not ask a model, change the world or read outside it.',
                    cond.span, teach="effect",
                )
            if cond.protected:
                pure_line.fail_span(f'This condition reads private data ({cond.protected_from or cond.text}), which cannot be sent to a judge.',
                                    cond.span, teach="privacy")
            pure_filters.append(cond.fn)
            pure_syms.append(cond.sym)
    finally:
        compiler.scope = saved_scope
    s.i = where_at
    s.expect_word("where")
    compiler.end(s)
    if question is None:
        s.fail('A semantic "where:" needs a line beginning "According to a judge,".', teach="judge_form")
    if judge_limit is None and not compiler.allowance_compile_stack:
        s.fail('A semantic "where:" block needs an upper limit on judged items ("Judge at most <N> items.") or an enclosing "Within an allowance of" block with a declared judge profile.', teach="scan_limit")
    compiler.record_effect("judge", s.line)
    compiler.asking = True

    is_set_result = declared is not None and is_set(declared)
    result_type = declared or ("set of " + kind if is_set(source.type) else "list of " + kind)
    if not (is_list(result_type) or is_set(result_type)) or (is_list(result_type) and item_type(result_type) != kind) or (is_set(result_type) and set_item_type(result_type) != kind):
        s.fail_span(f'"{name}" must hold a list or set of {compiler.kinds[kind].plural}.', source.span, teach="fit")
    cfn = source.fn
    state_for = lambda item, c=compiler, k=kind: public_thing_state(c, k, item)
    out = Expr(result_type, lambda env: filter_semantically(
        env, cfn(env), kind, pure_filters, slot, question, state_for, threshold, judge_limit,
        top_k, is_set_result, s.line,
    ))
    compiler.propagate_privacy(out, source)
    out.integrity = "opinion"
    out.integrity_from = "a semantic judge"
    compiler.kind_named(s, name, result_type, (name_tokens[0].col, name_tokens[-1].end), "variable")
    compiler.made(name, "a variable", s.line)
    result_binding = Binding(name, result_type, let=True)
    result_binding.role_deps = source.role_deps
    result_binding.global_deps = source.global_deps
    result_binding.call_deps = source.call_deps
    result_binding.source_deps = source.source_deps
    result_binding.field_deps = source.field_deps
    result_binding.integrity = "opinion"
    result_binding.integrity_from = "a semantic judge"
    if compiler.scope is compiler.globals:
        result_binding.unit = compiler.unit
        result_binding.slot = compiler.slot(name, compiler.unit)
        policy_syntax.record_opinion_write(compiler, "global", result_binding.slot, out, s.line)
    policy_syntax.mark_binding_from_pc(compiler, result_binding)
    policy_syntax.mark_binding_integrity_from_pc(compiler, result_binding)
    compiler.scope.names[result_binding.slot] = result_binding
    slot_out = result_binding.slot
    compiler.declare("variable", name, s.line, (name_tokens[0].col, name_tokens[-1].end - name_tokens[0].col),
                      lambda: result_binding.reads > 0, type_=result_type)
    def step(env):
        env.vars[slot_out] = out.fn(env)
    semantic_sym = SSemanticFilter(
        source.sym, slot, tuple(item for item in pure_syms if item is not None),
        result_type, top_k, judge_limit, s.line,
    )
    step.sym = SAssign(
        "var", slot_out, None, semantic_sym, s.line,
        name=name, val_type=result_type, expr_text=f'the semantic result for {name}',
    )
    step.line = s.line
    asking(step)
    return step
