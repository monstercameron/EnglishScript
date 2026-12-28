from __future__ import annotations

from dataclasses import dataclass


MAX_FINITE_QUANTIFIER_ITEMS = 64


@dataclass(frozen=True)
class SQuantifiedPair:
    coll_sym: object
    left_slot: object
    right_slot: object
    body_cond: object
    line: object


COUNT_BOUNDS = (("no more than", "at most "), ("at most", "at most "), ("at least", "at least "), ("exactly", ""),
                ("more than", "more than "), ("fewer than", "less than "), ("less than", "less than "))
COUNT_WORDS = ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


def refuse_counted(c, s):
    """"At most 1 dog is young" counts things, so say the sentence that does."""
    found = next(((words.split(), bound) for words, bound in COUNT_BOUNDS if s.at_words(*words.split())), None)
    if found is None or c.scope.find(s.peek().low) or c.match_words(s, c.names):
        return
    words, bound = found
    number, start = s.peek(len(words)), len(words) + 1
    if number.low in COUNT_WORDS:
        count = str(COUNT_WORDS.index(number.low) + 1)
    elif number.kind == "NUMBER" and number.text.isdigit():
        count = number.text
    else:
        return
    if (bound, count) == ("at least ", "1"):
        return
    if s.peek(start).is_word("of") and s.peek(start + 1).is_word("the"):
        start += 2
    noun = start
    while s.peek(noun).kind == "WORD" and c.match_noun(s, offset=noun) is None:
        noun += 1
    matched = c.match_noun(s, offset=noun) if s.peek(noun).kind == "WORD" else None
    if matched is None:
        return
    after = end = noun + matched[1]
    if s.peek(after).text.startswith("'"):
        return
    while s.peek(end).kind != "END" and not s.peek(end).is_punct(",", ".", ":") and not s.peek(end).is_word("and", "or"):
        end += 1

    def written(first, last):
        return s.line.text[s.peek(first).col:s.peek(last - 1).end] if last > first else ""

    verb = next((at for at in range(end - 1, after - 1, -1) if s.peek(at).is_word("is", "are")), None)
    group = " ".join(filter(None, (written(start, noun), c.plural_type(matched[2]))))
    if verb is None:
        mend = (f'To count them, say what is true of each after "where": '
                f'"the number of {group} where ... is {bound}{count}".')
    else:
        kept = " ".join(filter(None, (group, written(after, verb), "that are", written(verb + 1, end))))
        mend = f"Write: the number of {kept} is {bound}{count}"
    s.fail(f'"{written(0, len(words) + 1)}" does not count things in a condition. {mend}', s.peek(),
           teach="comparison")


def parse_double_universal(compiler, sentence):
    Binding, Env, Expr, Scope, cap, is_list, is_set, set_item_type, item_type_of = _runtime_names()
    if sentence.at_word("forall") and getattr(sentence.line, "math_symbols", False):
        prefix_len = 1
        left_offset = 1
    elif sentence.at_words("for", "every"):
        prefix_len = 2
        left_offset = 2
    else:
        return None
    if sentence.peek(left_offset).kind != "WORD":
        return None
    left_tok = sentence.peek(left_offset)
    separator = sentence.peek(left_offset + 1)
    if separator.text == ",":
        right_offset = left_offset + 2
    elif separator.is_word("and"):
        right_offset = left_offset + 2
    else:
        return None
    right_tok = sentence.peek(right_offset)
    in_offset = right_offset + 1
    if sentence.peek(in_offset).is_word("is") and sentence.peek(in_offset + 1).is_word("in"):
        in_offset += 1
    if right_tok.kind != "WORD" or not sentence.peek(in_offset).is_word("in"):
        return None
    _check_pair_quant_var(compiler, sentence, left_tok)
    _check_pair_quant_var(compiler, sentence, right_tok)
    if left_tok.low == right_tok.low:
        sentence.fail("A two-variable quantifier needs two different names.", right_tok, teach="taken")

    for _ in range(prefix_len):
        sentence.next()
    sentence.next()
    if separator.text == ",":
        sentence.expect_punct(",")
    else:
        sentence.expect_word("and")
    right_tok = sentence.next()
    sentence.eat_word("is")
    sentence.expect_word("in", hint='Write: "forall a, b in the list, ...".', teach="list")
    coll = compiler.expr(sentence)
    compiler.need(sentence, coll)
    if not (is_list(coll.type) or is_set(coll.type)):
        sentence.fail_span(
            f"{cap(coll.text)} is {compiler.describe(coll.type)}, not a finite list or set.",
            coll.span,
            teach="list",
        )
    sentence.expect_punct(",")

    item_type = set_item_type(coll.type) if is_set(coll.type) else item_type_of(coll.type)
    left_slot = f"\0q{compiler.uid()}_{left_tok.low}"
    right_slot = f"\0q{compiler.uid()}_{right_tok.low}"
    outer = compiler.scope
    inner = Scope(outer)
    shown = compiler.shape_of(coll)
    for token, slot in ((left_tok, left_slot), (right_tok, right_slot)):
        binding = Binding(token.low, item_type, focus=item_type in compiler.kinds, slot=slot)
        if shown.protected or compiler.type_contains_protected(item_type):
            binding.protected = True
            binding.protected_from = compiler.reason_or_type(shown.protected_from, shown.protected, item_type)
        binding.role_deps = coll.role_deps
        binding.global_deps = coll.global_deps
        inner.names[token.low] = binding

    compiler.scope = inner
    try:
        body = compiler.condition(sentence)
    finally:
        compiler.scope = outer

    left_expr = _bound_variable(compiler, left_tok, left_slot, item_type, shown)
    right_expr = _bound_variable(compiler, right_tok, right_slot, item_type, shown)
    items_fn, body_fn = coll.fn, body.fn

    def evaluate(env):
        items = items_fn(env)
        for left in items:
            for right in items:
                local = Env(env)
                local.vars[left_slot] = left
                local.vars[right_slot] = right
                if not body_fn(local):
                    return False
        return True

    out = Expr("truth", evaluate)
    named = () if compiler.holds_things(item_type) else (left_expr, right_expr)
    compiler.propagate_privacy(out, shown, *named, body)
    if coll.sym is not None and body.sym is not None:
        out.sym = SQuantifiedPair(coll.sym, left_slot, right_slot, body.sym, sentence.line)
    return out


def _bound_variable(compiler, token, slot, item_type, coll):
    from .prover import SVar
    _, _, Expr, _, _, _, _, _, _ = _runtime_names()

    value = Expr(item_type, lambda env, sl=slot: env.get(sl))
    value.span = (token.col, token.end)
    value.text = token.text
    value.sym = SVar(slot, token.text, item_type)
    if coll.protected or compiler.type_contains_protected(item_type):
        value.protected = True
        value.protected_from = compiler.reason_or_type(coll.protected_from, coll.protected, item_type)
    value.role_deps = coll.role_deps
    value.global_deps = coll.global_deps
    return value


def _check_pair_quant_var(compiler, sentence, token):
    if token.low in ("a", "an"):
        if compiler.scope.find(token.low) or token.low in compiler.names or token.low in compiler.workouts:
            sentence.fail(f'"{token.text}" already means something here; choose another word.', token, teach="taken")
        return
    compiler._check_quant_var(sentence, token)


def split_double_universal(verifier, cond, truth, state, answer_val=None):
    from .prover import _CantTell

    out = []
    for initial, collection in verifier._eval_expr_branches(cond.coll_sym, state, answer_val):
        if not (isinstance(collection, tuple) and collection[0] == "coll"
                and collection[1] in initial.colls):
            raise _CantTell("the quantified collection cannot be followed")
        info = initial.colls[collection[1]]
        if not info.exact_members:
            follow = _assume_every_pair if truth else _find_pair
            out.extend(follow(verifier, cond, collection[1], initial, answer_val))
            continue
        items = info.known_in
        if len(items) > 64:
            raise _CantTell("the finite collection has more than 64 items to check in pairs")
        if truth:
            current = [initial]
            for left in items:
                for right in items:
                    following = []
                    for base in current:
                        candidate = base.copy()
                        old_left = candidate.env.get(cond.left_slot, _MISSING)
                        old_right = candidate.env.get(cond.right_slot, _MISSING)
                        candidate.env[cond.left_slot] = left
                        candidate.env[cond.right_slot] = right
                        states = verifier._split_cond(cond.body_cond, True, candidate, answer_val)
                        _restore_slots(states, cond, old_left, old_right)
                        following.extend(states)
                    current = verifier._dedup_states(following)
                    if len(current) > verifier.path_budget:
                        raise _CantTell("checking every pair exceeds the proof path limit")
                    if not current:
                        break
                if not current:
                    break
            out.extend(current)
        else:
            for left in items:
                for right in items:
                    candidate = initial.copy()
                    candidate.env[cond.left_slot] = left
                    candidate.env[cond.right_slot] = right
                    states = verifier._split_cond(cond.body_cond, False, candidate, answer_val)
                    out.extend(states)
                    if len(out) > verifier.path_budget:
                        raise _CantTell("finding a counterexample pair exceeds the proof path limit")
    return verifier._dedup_states(out)


@dataclass(frozen=True)
class PairRule:
    """A condition known to hold for every two items of a list or set."""
    collections: tuple
    cond: SQuantifiedPair
    bindings: tuple
    reads_fields: bool
    answer: object


def _assume_every_pair(verifier, cond, cid, state, answer_val):
    from .prover import _CantTell

    known = state.copy()
    fact = verifier._item_fact(known, cond.left_slot, cond.body_cond)
    if fact.reads_world:
        raise _CantTell("I can't follow every pair in this collection yet")
    known.approx_used = True
    bindings = tuple((slot, value) for slot, value in fact.bindings if slot != cond.right_slot)
    same = known.colls[cid].permutation_group or (cid,)
    known.pair_rules = (*known.pair_rules, PairRule(same, cond, bindings, fact.reads_fields, answer_val))
    return [known]


def _find_pair(verifier, cond, cid, state, answer_val):
    """The states where two items of the collection break the condition."""
    origin = state.list_origins.get(cid)
    if origin is not None and origin[0] == "added":
        _, before, added = origin
        out = _find_pair(verifier, cond, before, state, answer_val)
        out.extend(_breaking(verifier, cond, state, added, added, answer_val))
        for branch, member in _members(verifier, before, state):
            out.extend(_breaking(verifier, cond, branch, added, member, answer_val))
            out.extend(_breaking(verifier, cond, branch, member, added, answer_val))
        return out
    out = []
    for first, left in _members(verifier, cid, state):
        first = use_pair_rules(verifier, cid, [first], (left,))
        out.extend(found for branch in first for found in _breaking(verifier, cond, branch, left, left, answer_val))
        for branch in first:
            for second, right in _members(verifier, cid, branch):
                for ruled in use_pair_rules(verifier, cid, [second], (left, right)):
                    out.extend(_breaking(verifier, cond, ruled, left, right, answer_val))
    return out


def _members(verifier, cid, state):
    """An item of the collection that could be any of them."""
    origin = state.list_origins.get(cid)
    if origin is not None and origin[0] == "added":
        return [*_members(verifier, origin[1], state), (state.copy(), origin[2])]
    info = state.colls[cid]
    branch = state.copy()
    branch.add_lin(info.len_term, ">=", 1)
    if not branch.can_hold():
        return []
    if info.known_in or info.known_out or info.exact_members:
        branch.approx_used = True
    value = verifier._unknown_item(branch, info.type_.split(" of ", 1)[1])
    return [(found, value) for found in verifier._assume_item_facts([branch], info.item_facts, value)]


def use_pair_rules(verifier, cid, states, members):
    """The states where the known pair conditions hold between these members."""
    out = []
    for state in states:
        ruled = [state]
        for rule in state.pair_rules:
            if cid not in rule.collections:
                continue
            for left in members:
                for right in members:
                    bindings = dict(rule.bindings) | {rule.cond.left_slot: left, rule.cond.right_slot: right}
                    ruled = [after for branch in ruled for after in
                             verifier._split_with_bindings(rule.cond.body_cond, branch, bindings, rule.answer)]
        out.extend(ruled)
    return out


def _breaking(verifier, cond, state, left, right, answer_val):
    from .prover import _CantTell

    for value in (left, right):
        if value[0] == "unknown":
            raise _CantTell(value[1])
    branch = state.copy()
    old_left = branch.env.get(cond.left_slot, _MISSING)
    old_right = branch.env.get(cond.right_slot, _MISSING)
    branch.env[cond.left_slot], branch.env[cond.right_slot] = left, right
    states = verifier._split_cond(cond.body_cond, False, branch, answer_val)
    _restore_slots(states, cond, old_left, old_right)
    return states


_MISSING = object()


def _restore_slots(states, cond, old_left, old_right):
    for state in states:
        if old_left is _MISSING:
            state.env.pop(cond.left_slot, None)
        else:
            state.env[cond.left_slot] = old_left
        if old_right is _MISSING:
            state.env.pop(cond.right_slot, None)
        else:
            state.env[cond.right_slot] = old_right


def _runtime_names():
    from . import compiler

    return compiler.Binding, compiler.Env, compiler.Expr, compiler.Scope, compiler.cap, compiler.is_list, compiler.is_set, compiler.set_item_type, compiler.item_type
