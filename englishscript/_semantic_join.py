from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from fractions import Fraction

from .lexer import EnglishError
from .runtime import Env, RecordValue, Thing, _NeedAnswer, thing_state


def is_semantic_match(s):
    return s.at_words("match", "each") and s.line.terminator == ":"


def _plural_items(value, type_, compiler):
    from .compiler import is_list, is_set, item_type, set_item_type
    if is_list(type_):
        return list(value), item_type(type_)
    if is_set(type_):
        return list(value), set_item_type(type_)
    raise ValueError("semantic matching needs a typed list, set or group")


def _public_state(compiler, kind, item):
    K = compiler.kinds[kind]
    fields = [(name, compiler.runtime_type(type_)) for name, type_ in K.fields.items()
              if name not in K.private_fields and not compiler.type_contains_protected(type_)]
    return thing_state(item, K.word, fields)


def _pair_state(compiler, left_kind, right_kind, left, right):
    return "Left candidate:\n" + _public_state(compiler, left_kind, left) + "\nRight candidate:\n" + _public_state(compiler, right_kind, right)


async def _group_answers_chunked(world, requests, keys, lines):
    from .compiler import group_answers
    for start in range(0, len(requests), 32):
        end = start + 32
        await group_answers(world, requests[start:end], keys[start:end], lines[start:end])


def _exact_blocking_keys(symbol, left_slot, right_slot, left_kind, right_kind, compiler):
    from .prover import SCmp, SBool, SField, SVar

    def side(node):
        if not isinstance(node, SField) or not isinstance(node.target, SVar):
            return None
        if node.target.slot == left_slot and node.prop in compiler.kinds[left_kind].fields:
            return "left", node.prop
        if node.target.slot == right_slot and node.prop in compiler.kinds[right_kind].fields:
            return "right", node.prop
        return None

    def conjunctions(node):
        if isinstance(node, SBool) and node.op == "and":
            for part in node.parts:
                yield from conjunctions(part)
        else:
            yield node

    keys = []
    for part in conjunctions(symbol):
        if not isinstance(part, SCmp) or part.op != "==":
            continue
        left_side, right_side = side(part.left), side(part.right)
        if left_side is None or right_side is None or left_side[0] == right_side[0]:
            continue
        keys.append((left_side[1], right_side[1]))
    return tuple(keys)


def _exact_range_blocking(symbol, left_slot, right_slot, left_kind, right_kind, compiler):
    from .prover import SCmp, SField, SVar

    if not isinstance(symbol, SCmp) or symbol.op not in ("<", "<=", ">", ">="):
        return None

    def side(node):
        if not isinstance(node, SField) or not isinstance(node.target, SVar):
            return None
        if node.target.slot == left_slot and node.prop in compiler.kinds[left_kind].fields:
            return "left", node.prop
        if node.target.slot == right_slot and node.prop in compiler.kinds[right_kind].fields:
            return "right", node.prop
        return None

    first, second = side(symbol.left), side(symbol.right)
    if first is None or second is None or first[0] == second[0]:
        return None
    left_field = first[1] if first[0] == "left" else second[1]
    right_field = first[1] if first[0] == "right" else second[1]
    left_type = compiler.base_prim(compiler.kinds[left_kind].fields[left_field])
    right_type = compiler.base_prim(compiler.kinds[right_kind].fields[right_field])
    exact_types = {"number", "money", "percent", "time"}
    if left_type not in exact_types or right_type not in exact_types:
        return None

    if first[0] == "left":
        right_op = {"<": ">", "<=": ">=", ">": "<", ">=": "<="}[symbol.op]
    else:
        right_op = symbol.op
    return left_field, right_field, right_op


def _range_candidates(env, lefts, rights, left_slot, right_slot, blocking, range_key, pair_limit, line):
    from ._semantic_filter import _scan_limit_error

    left_field, right_field, right_op = range_key

    def exact_value(value):
        if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
            return None
        return Fraction(value)

    indexed = []
    for position, right in enumerate(rights):
        value = exact_value(right.fields.get(right_field))
        if value is None:
            return None
        indexed.append((value, position, right))
    indexed.sort(key=lambda entry: (entry[0], entry[1]))
    ordered_values = [entry[0] for entry in indexed]

    def bounds(value):
        if right_op == "<":
            return 0, bisect_left(ordered_values, value)
        if right_op == "<=":
            return 0, bisect_right(ordered_values, value)
        if right_op == ">":
            return bisect_right(ordered_values, value), len(indexed)
        return bisect_left(ordered_values, value), len(indexed)

    left_values = []
    for left in lefts:
        value = exact_value(left.fields.get(left_field))
        if value is None:
            return None
        left_values.append(value)

    interval_count = sum(end - start for start, end in (bounds(value) for value in left_values))
    if interval_count > pair_limit:
        raise _scan_limit_error(pair_limit, line)

    pairs = []
    checks = 0
    for left, value in zip(lefts, left_values):
        start, end = bounds(value)
        candidates = sorted(indexed[start:end], key=lambda entry: entry[1])
        for _, _, right in candidates:
            frame = Env(env)
            frame.vars[left_slot] = left
            frame.vars[right_slot] = right
            checks += 1
            if blocking(frame):
                pairs.append((left, right))
                if len(pairs) > pair_limit:
                    raise _scan_limit_error(pair_limit, line)
    return pairs, checks


def _blocking_candidates(env, lefts, rights, left_slot, right_slot, blocking, keys, range_key, pair_limit, line):
    from ._semantic_filter import _scan_limit_error
    from .runtime import _hash_key

    if range_key is not None and not keys:
        ranged = _range_candidates(
            env, lefts, rights, left_slot, right_slot, blocking, range_key, pair_limit, line,
        )
        if ranged is not None:
            return ranged

    if not keys:
        if len(lefts) * len(rights) > pair_limit:
            raise _scan_limit_error(pair_limit, line)
        pairs = []
        checks = 0
        for left in lefts:
            for right in rights:
                frame = Env(env)
                frame.vars[left_slot] = left
                frame.vars[right_slot] = right
                checks += 1
                if blocking(frame):
                    pairs.append((left, right))
                    if len(pairs) > pair_limit:
                        raise _scan_limit_error(pair_limit, line)
        return pairs, checks

    buckets = {}
    for right in rights:
        key = tuple(_hash_key(right.fields.get(right_field)) for _, right_field in keys)
        buckets.setdefault(key, []).append(right)
    pairs = []
    checks = 0
    for left in lefts:
        key = tuple(_hash_key(left.fields.get(left_field)) for left_field, _ in keys)
        for right in buckets.get(key, ()):
            frame = Env(env)
            frame.vars[left_slot] = left
            frame.vars[right_slot] = right
            checks += 1
            if blocking(frame):
                pairs.append((left, right))
                if len(pairs) > pair_limit:
                    raise _scan_limit_error(pair_limit, line)
    return pairs, checks


def _connected_components(edges):
    left_adj = {}
    right_adj = {}
    for edge in edges:
        left_id, right_id, _ = edge
        left_adj.setdefault(left_id, []).append(edge)
        right_adj.setdefault(right_id, []).append(edge)
    seen_left = set()
    seen_right = set()
    components = []
    for start_left in sorted(left_adj):
        if start_left in seen_left:
            continue
        comp_lefts = set()
        comp_rights = set()
        comp_edges = []
        queue = [("L", start_left)]
        seen_left.add(start_left)
        while queue:
            side, node = queue.pop()
            if side == "L":
                comp_lefts.add(node)
                for edge in left_adj.get(node, ()):
                    comp_edges.append(edge)
                    if edge[1] not in seen_right:
                        seen_right.add(edge[1])
                        queue.append(("R", edge[1]))
            else:
                comp_rights.add(node)
                for edge in right_adj.get(node, ()):
                    if edge[0] not in seen_left:
                        seen_left.add(edge[0])
                        queue.append(("L", edge[0]))
        comp_edges.sort(key=lambda item: (item[0], item[1]))
        components.append((sorted(comp_lefts), sorted(comp_rights), comp_edges))
    return components


def _alternating_lefts(base_edges, alt_edges, start_left, start_right):
    base_pairs = {(left_id, right_id) for left_id, right_id, _ in base_edges}
    alt_pairs = {(left_id, right_id) for left_id, right_id, _ in alt_edges}
    diff_pairs = base_pairs ^ alt_pairs
    left_adj = {}
    right_adj = {}
    for left_id, right_id in diff_pairs:
        left_adj.setdefault(left_id, []).append(right_id)
        right_adj.setdefault(right_id, []).append(left_id)
    seen_left = {start_left}
    seen_right = {start_right}
    queue = [("L", start_left), ("R", start_right)]
    while queue:
        side, node = queue.pop()
        if side == "L":
            for right_id in left_adj.get(node, ()):
                if right_id not in seen_right:
                    seen_right.add(right_id)
                    queue.append(("R", right_id))
        else:
            for left_id in right_adj.get(node, ()):
                if left_id not in seen_left:
                    seen_left.add(left_id)
                    queue.append(("L", left_id))
    return seen_left


def _verify_assignment(lefts, rights, scored, solved, unmatched, ambiguous, threshold):
    eligible_map = {
        (left.serial, right.serial): score
        for left, right, score in scored
        if score >= threshold
    }
    left_ids = {item.serial for item in lefts}
    right_ids = {item.serial for item in rights}
    seen_left = set()
    seen_right = set()
    for left_id, right_id, score in solved:
        if left_id not in left_ids or right_id not in right_ids:
            raise EnglishError("Semantic matching produced an unknown item.", stage="run", teach="fit")
        if left_id in seen_left or right_id in seen_right:
            raise EnglishError("Semantic matching violated its one-to-one assignment check.", stage="run", teach="fit")
        if eligible_map.get((left_id, right_id)) != score or score < threshold:
            raise EnglishError("Semantic matching selected an ineligible pair.", stage="run", teach="fit")
        seen_left.add(left_id)
        seen_right.add(right_id)
    unmatched_ids = {item.serial for item in unmatched}
    ambiguous_ids = {item.serial for item in ambiguous}
    if (len(unmatched_ids) != len(unmatched)
            or len(ambiguous_ids) != len(ambiguous)
            or not seen_left.isdisjoint(unmatched_ids)
            or not seen_left.isdisjoint(ambiguous_ids)
            or not unmatched_ids.isdisjoint(ambiguous_ids)
            or (seen_left | unmatched_ids | ambiguous_ids) != left_ids):
        raise EnglishError("Semantic matching did not partition every left item cleanly.", stage="run", teach="fit")


def _global_assignment(lefts, rights, scored, threshold, margin):
    from .solver import solve_max_weight_matching

    eligible_edges = [
        (left.serial, right.serial, score)
        for left, right, score in scored
        if score >= threshold
    ]
    below_edges = [
        (left.serial, right.serial, score)
        for left, right, score in scored
        if score < threshold
    ]
    solved = []
    ambiguous_ids = set()
    for comp_lefts, comp_rights, comp_edges in _connected_components(eligible_edges):
        comp_solved = solve_max_weight_matching(comp_lefts, comp_rights, comp_edges)
        solved.extend(comp_solved)
        if margin <= 0:
            continue
        base_weight = sum((score for _, _, score in comp_solved), Fraction(0))
        chosen = {(left_id, right_id) for left_id, right_id, _ in comp_solved}
        for left_id, right_id, score in comp_edges:
            if (left_id, right_id) in chosen:
                continue
            rest_edges = [
                edge for edge in comp_edges
                if edge[0] != left_id and edge[1] != right_id
            ]
            if rest_edges:
                rest_lefts = [item for item in comp_lefts if item != left_id]
                rest_rights = [item for item in comp_rights if item != right_id]
                rest_solved = solve_max_weight_matching(rest_lefts, rest_rights, rest_edges)
            else:
                rest_solved = []
            alt_weight = score + sum((weight for _, _, weight in rest_solved), Fraction(0))
            if alt_weight > base_weight:
                raise EnglishError("Semantic matching failed its global assignment check.", stage="run", teach="fit")
            if base_weight - alt_weight < margin:
                alt_edges = [(left_id, right_id, score), *rest_solved]
                ambiguous_ids.update(_alternating_lefts(comp_solved, alt_edges, left_id, right_id))

    if margin > 0 and below_edges:
        while True:
            remaining = [edge for edge in solved if edge[0] not in ambiguous_ids]
            matched_left = {left_id: (right_id, score) for left_id, right_id, score in remaining}
            matched_right = {right_id: (left_id, score) for left_id, right_id, score in remaining}
            added = set()
            for left_id, right_id, score in below_edges:
                if left_id in matched_left and left_id not in ambiguous_ids and right_id not in matched_right:
                    _, chosen_score = matched_left[left_id]
                    if chosen_score - score < margin:
                        added.add(left_id)
                if right_id in matched_right and left_id not in matched_left:
                    winner_left, chosen_score = matched_right[right_id]
                    if winner_left not in ambiguous_ids and chosen_score - score < margin:
                        added.add(winner_left)
            if not added:
                break
            ambiguous_ids.update(added)

    solved.sort(key=lambda item: (item[0], item[1]))
    final_solved = [edge for edge in solved if edge[0] not in ambiguous_ids]
    matched_ids = {left_id for left_id, _, _ in final_solved}
    ambiguous = [left for left in lefts if left.serial in ambiguous_ids]
    unmatched = [left for left in lefts if left.serial not in matched_ids and left.serial not in ambiguous_ids]
    _verify_assignment(lefts, rights, scored, final_solved, unmatched, ambiguous, threshold)
    return final_solved, unmatched, ambiguous


def _semantic_pair_match(env, left_values, right_values, left_kind, right_kind, left_slot, right_slot, blocking_keys,
                         range_blocking,
                         blocking, question, state_for, threshold, margin, pair_limit, line):
    from .compiler import ask_judge, judge_key, judge_request, judgement_of, judges_answers

    lefts = _unique_things(left_values)
    rights = _unique_things(right_values)
    candidates, _ = _blocking_candidates(
        env, lefts, rights, left_slot, right_slot, blocking, blocking_keys, range_blocking, pair_limit, line,
    )

    world = env.world
    if candidates and world.judge is None and world.judges is None and world.active_handler("judge") is None:
        from .compiler import no_model
        raise no_model()

    candidates.sort(key=lambda pair: (pair[0].serial, pair[1].serial))
    requests = [judge_request(question, state_for(left, right), None) for left, right in candidates]
    handler_id = world.handler_identity("judge")
    keys = [judge_key(request, handler_id) for request in requests]
    for key in keys:
        if key not in world.answers and key in world.given:
            raise world.given.pop(key)
    needed = []
    seen = set()
    for index, key in enumerate(keys):
        if key not in world.answers and key not in seen:
            needed.append(index)
        seen.add(key)
    if needed:
        if world.judges is not None and not getattr(world.judges, "sequential", False) and world.active_handler("judge") is None:
            if world.awaiting:
                batch_indices = needed
                raise _NeedAnswer(lambda: _group_answers_chunked(
                    world, [requests[index] for index in batch_indices],
                    [keys[index] for index in batch_indices], [line for _ in batch_indices]
                ))
            for start in range(0, len(needed), 32):
                batch = needed[start:start + 32]
                replies = judges_answers(world, [requests[index] for index in batch])
                for index, reply in zip(batch, replies):
                    world.answers[keys[index]] = judgement_of(reply, requests[index])
        else:
            for index in needed:
                request = requests[index]
                ask_judge(world, request["question"], request["state"], None)

    scored = []
    for pair, key in zip(candidates, keys):
        answer = world.answers[key]
        score = answer[0] if isinstance(answer, tuple) else answer
        scored.append((pair[0], pair[1], Fraction(score)))

    solved, unmatched, ambiguous = _global_assignment(lefts, rights, scored, threshold, margin)
    left_by_id = {item.serial: item for item in lefts}
    right_by_id = {item.serial: item for item in rights}
    matches = [
        RecordValue(
            _match_kind(left_kind, right_kind),
            (("left", left_by_id[left_id]), ("right", right_by_id[right_id]),
             ("confidence", score), ("origin", "model_inferred")),
        )
        for left_id, right_id, score in solved
    ]
    return tuple(matches), tuple(unmatched), tuple(ambiguous)


def _unique_things(values):
    found = {}
    for value in values:
        if not isinstance(value, Thing):
            raise EnglishError("Semantic matching needs things with stable identities.", stage="run", teach="fit")
        found.setdefault(value.serial, value)
    return list(found[key] for key in sorted(found))


def _match_kind(left_kind, right_kind):
    return f"\0inferred_match:{left_kind}:{right_kind}"


def _private_reference(text, kind, compiler):
    return next((field for field in compiler.kinds[kind].fields
                 if field in compiler.kinds[kind].private_fields and re.search(r"(?<!\w)" + re.escape(field) + r"(?!\w)", text, re.IGNORECASE)), None)


def compile_semantic_match(compiler, sentence):
    from . import _policy_syntax as policy_syntax
    from .compiler import Binding, Expr, Kind, SAssign, SSeq, Sentence, Scope, asking, is_list, is_set, item_type, set_item_type
    from ._semantic_filter import _pure_filter
    from .prover import SUnknown

    s = sentence
    s.next()
    s.expect_word("each", teach="sentence_form")
    left_token = s.next()
    if left_token.kind != "WORD":
        s.fail('After "Match each" write one name for the left item.', left_token, teach="names")
    left_name = left_token.low
    if not s.eat_word("in"):
        s.fail('After the left item name comes "in" and its list or group.', teach="list")
    left_start = s.i
    boundary = None
    for index in range(left_start, len(s.toks) - 3):
        if all(s.toks[index + offset].is_word(word) for offset, word in enumerate(("to", "at", "most", "one"))):
            boundary = index
            break
    if boundary is None:
        s.fail('Match each item "to at most one" item in the other list.', teach="sentence_form")
    left_source_sentence = Sentence(s.line, s.toks[left_start:boundary] + [s.toks[-1]])
    left_source = compiler.whole_value(left_source_sentence, None)
    compiler.end(left_source_sentence)
    s.i = boundary + 4
    right_token = s.next()
    if right_token.kind != "WORD":
        s.fail('After "to at most one" write one name for the right item.', right_token, teach="names")
    right_name = right_token.low
    if not s.eat_word("in"):
        s.fail('After the right item name comes "in" and its list or group.', teach="list")
    right_source_sentence = Sentence(s.line, s.toks[s.i:-1] + [s.toks[-1]])
    right_source = compiler.whole_value(right_source_sentence, None)
    compiler.end(right_source_sentence)

    if is_list(left_source.type):
        left_kind = item_type(left_source.type)
    elif is_set(left_source.type):
        left_kind = set_item_type(left_source.type)
    else:
        s.fail_span(f'The left side is {compiler.describe(left_source.type)}, not a typed list or set.',
                    left_source.span, teach="list")
    if is_list(right_source.type):
        right_kind = item_type(right_source.type)
    elif is_set(right_source.type):
        right_kind = set_item_type(right_source.type)
    else:
        s.fail_span(f'The right side is {compiler.describe(right_source.type)}, not a typed list or set.',
                    right_source.span, teach="list")
    if left_kind not in compiler.kinds or compiler.kinds[left_kind].is_record or right_kind not in compiler.kinds or compiler.kinds[right_kind].is_record:
        s.fail_span("Semantic matching needs two lists of things, not records.", left_source.span, teach="list")
    if left_source.protected or right_source.protected:
        s.fail_span("You cannot send private data to a semantic matcher.", left_source.span, teach="privacy")
    if left_name == right_name or compiler.scope.find(left_name) is not None or compiler.scope.find(right_name) is not None:
        s.fail_span("Choose two new names for the items being matched.", (left_token.col, right_token.end), teach="taken")

    pair_slot_left = f"\0join_left_{compiler.uid()}"
    pair_slot_right = f"\0join_right_{compiler.uid()}"
    pair_scope = Scope(compiler.scope)
    pair_scope.names[left_name] = Binding(left_name, left_kind, focus=True, slot=pair_slot_left)
    pair_scope.names[right_name] = Binding(right_name, right_kind, focus=True, slot=pair_slot_right)

    if not s.line.children:
        s.fail('A semantic match needs a blocking rule, judge condition, pair limit and output names indented beneath it.', teach="list")
    blocking, criterion, threshold, margin, pair_limit = None, None, None, Fraction(0), None
    outputs = None
    saved_scope = compiler.scope
    compiler.scope = pair_scope
    try:
        for child in s.line.children:
            child_line = child.text.strip()
            low = child_line.casefold()
            child_sentence = Sentence(child)
            if low.startswith("only pair when "):
                if blocking is not None:
                    child_sentence.fail('Write one "Only pair when" blocking rule.', teach="sentence_form")
                predicate = child_sentence.toks[3:-1] + [child_sentence.toks[-1]]
                predicate_sentence = Sentence(child, predicate)
                blocking = compiler.condition(predicate_sentence)
                compiler.end(predicate_sentence)
                if blocking.protected:
                    predicate_sentence.fail_span("The blocking rule reads private data.", blocking.span, teach="privacy")
                if not _pure_filter(compiler, blocking):
                    predicate_sentence.fail_span('The blocking rule must be pure and cannot ask a model, change the world or read outside it.',
                                                  blocking.span, teach="effect")
                continue
            if low.startswith("judge whether they are "):
                if criterion is not None:
                    child_sentence.fail('Write one "Judge whether they are" condition.', teach="judge_form")
                child_sentence.i = 4
                qtok = child_sentence.next()
                if qtok.kind != "STRING":
                    child_sentence.fail('Quote the correspondence question after "Judge whether they are".', qtok, teach="judge_form")
                criterion = qtok.value
                for word in ("with", "at", "least"):
                    child_sentence.expect_word(word, teach="judge_form")
                pct = child_sentence.next()
                if pct.kind != "PERCENT" or not (0 <= pct.value <= 1):
                    child_sentence.fail('Give a confidence from 0% to 100%.', pct, teach="judge_form")
                threshold = pct.value
                child_sentence.expect_word("confidence", teach="judge_form")
                if child_sentence.eat_word("and"):
                    child_sentence.eat_word("a")
                    child_sentence.expect_word("margin", teach="judge_form")
                    child_sentence.eat_word("of")
                    child_sentence.expect_word("at", teach="judge_form")
                    child_sentence.expect_word("least", teach="judge_form")
                    margin_tok = child_sentence.next()
                    if margin_tok.kind != "PERCENT" or not (0 <= margin_tok.value <= 1):
                        child_sentence.fail('Give a margin from 0% to 100%.', margin_tok, teach="judge_form")
                    margin = margin_tok.value
                compiler.end(child_sentence)
                private = _private_reference(criterion, left_kind, compiler) or _private_reference(criterion, right_kind, compiler)
                if private:
                    child_sentence.fail(f'The judge condition refers to the private "{private}" property.', teach="privacy")
                continue
            if low.startswith("judge at most "):
                if pair_limit is not None:
                    child_sentence.fail('Write one "Judge at most ... pairs." limit.', teach="count")
                words = child_line[:-1].split()
                try:
                    pair_limit = int(words[3])
                except (IndexError, ValueError):
                    child_sentence.fail('Write "Judge at most 500 pairs."', teach="count")
                if pair_limit < 1 or str(pair_limit) != words[3] or words[4:] != ["pairs"]:
                    child_sentence.fail('The pair limit is a whole number greater than zero, followed by "pairs".', teach="count")
                continue
            if low.startswith("let "):
                if outputs is not None:
                    child_sentence.fail('Write one "Let ... be the matches, ..." output line.', teach="let_form")
                found = re.fullmatch(
                    r"Let\s+([A-Za-z][A-Za-z0-9_]*)\s+be\s+the\s+matches,\s+([A-Za-z][A-Za-z0-9_]*)\s+be\s+the\s+unmatched\s+and\s+([A-Za-z][A-Za-z0-9_]*)\s+be\s+the\s+ambiguous\.",
                    child_line,
                    re.IGNORECASE,
                )
                if not found:
                    child_sentence.fail('Write: "Let matches be the matches, missing be the unmatched and unclear be the ambiguous."', teach="let_form")
                outputs = found.groups()
                continue
            child_sentence.fail('A semantic match block has a blocking rule, a judge condition, a pair limit and its three result names.', teach="sentence_form")
    finally:
        compiler.scope = saved_scope

    if blocking is None:
        s.fail('"Match each ..." needs a pure System 0 "Only pair when" blocking rule.', teach="sentence_form")
    if criterion is None:
        s.fail('A semantic match needs a "Judge whether they are ..." condition.', teach="judge_form")
    if pair_limit is None:
        s.fail('Add "Judge at most <N> pairs." to bound model calls.', teach="scan_limit")
    if outputs is None:
        s.fail('A semantic match names its matches, unmatched items and ambiguous items.', teach="let_form")
    if len(set(outputs)) != 3 or any(compiler.scope.find(name) is not None for name in outputs):
        s.fail_span("The three semantic match result names must be new and distinct.", (s.line.indent, len(s.line.text)), teach="taken")
    if s.line.terminator != ":":
        s.fail('A semantic match opens a block, so it ends with a colon.', s.peek(), teach="colon")

    type_key = _match_kind(left_kind, right_kind)
    if type_key not in compiler.kinds:
        compiler.kinds[type_key] = Kind(
            type_key, "inferred matches", s.line,
            fields={"left": left_kind, "right": right_kind, "confidence": "percent", "origin": "text"},
            word="inferred match", is_record=True,
        )
    match_type = "list of " + type_key
    output_types = (match_type, "list of " + left_kind, "list of " + left_kind)
    output_slots = []
    output_bindings = []
    for name, type_ in zip(outputs, output_types):
        compiler.check_new_name(s, [next(tok for tok in s.toks if tok.is_word(name))] if any(tok.is_word(name) for tok in s.toks) else [left_token], "a name")
        compiler.name_is_new(s, name, left_token, local=compiler.scope is not compiler.globals)
        binding = Binding(name, type_, let=True, integrity="opinion", integrity_from="a semantic judge")
        binding.role_deps = left_source.role_deps | right_source.role_deps
        binding.global_deps = left_source.global_deps | right_source.global_deps
        binding.call_deps = left_source.call_deps | right_source.call_deps
        binding.source_deps = left_source.source_deps | right_source.source_deps
        binding.field_deps = left_source.field_deps | right_source.field_deps
        if compiler.scope is compiler.globals:
            binding.unit = compiler.unit
            binding.slot = compiler.slot(name, compiler.unit)
        policy_syntax.mark_binding_from_pc(compiler, binding)
        policy_syntax.mark_binding_integrity_from_pc(compiler, binding)
        compiler.scope.names[binding.slot] = binding
        compiler.declare("variable", name, s.line, (left_token.col, left_token.end - left_token.col),
                         lambda b=binding: b.reads > 0, type_=type_)
        output_slots.append(binding.slot)
        output_bindings.append(binding)

    compiler.record_effect("judge", s.line)
    compiler.asking = True
    blocking_fn = blocking.fn
    blocking_keys = _exact_blocking_keys(blocking.sym, pair_slot_left, pair_slot_right,
                                         left_kind, right_kind, compiler)
    range_blocking = _exact_range_blocking(blocking.sym, pair_slot_left, pair_slot_right,
                                           left_kind, right_kind, compiler)
    left_fn, right_fn = left_source.fn, right_source.fn
    state_for = lambda left, right, c=compiler, lk=left_kind, rk=right_kind: _pair_state(c, lk, rk, left, right)
    question = f"Does this pair satisfy: {criterion}?"

    def step(env):
        matched, unmatched, ambiguous = _semantic_pair_match(
            env, left_fn(env), right_fn(env), left_kind, right_kind, pair_slot_left, pair_slot_right, blocking_keys,
            range_blocking, blocking_fn, question, state_for, threshold, margin, pair_limit, s.line,
        )
        for slot, values in zip(output_slots, (matched, unmatched, ambiguous)):
            env.vars[slot] = values

    unknowns = tuple(SUnknown(type_, "semantic entity resolution result") for type_ in output_types)
    step.sym = SSeq(tuple(
        SAssign("var", slot, None, unknown, s.line, name=name, val_type=type_, expr_text=name)
        for slot, unknown, name, type_ in zip(output_slots, unknowns, outputs, output_types)
    ))
    step.line = s.line
    asking(step)
    return step
