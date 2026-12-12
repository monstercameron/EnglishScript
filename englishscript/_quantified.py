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
    for token, slot in ((left_tok, left_slot), (right_tok, right_slot)):
        binding = Binding(token.low, item_type, focus=item_type in compiler.kinds, slot=slot)
        if coll.protected or compiler.type_contains_protected(item_type):
            binding.protected = True
            binding.protected_from = coll.protected_from or compiler._protected_reason_for_type(item_type)
        binding.role_deps = coll.role_deps
        binding.global_deps = coll.global_deps
        inner.names[token.low] = binding

    compiler.scope = inner
    try:
        body = compiler.condition(sentence)
    finally:
        compiler.scope = outer

    left_expr = _bound_variable(compiler, left_tok, left_slot, item_type, coll)
    right_expr = _bound_variable(compiler, right_tok, right_slot, item_type, coll)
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
    compiler.propagate_privacy(out, coll, left_expr, right_expr, body)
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
        value.protected_from = coll.protected_from or compiler._protected_reason_for_type(item_type)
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
            raise _CantTell("I can't tell whether every pair in this collection meets the condition")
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
