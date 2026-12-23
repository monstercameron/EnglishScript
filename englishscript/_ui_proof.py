from __future__ import annotations

from copy import copy
from dataclasses import dataclass

from .prover import SBool, SNot


@dataclass(frozen=True)
class UIInvariant:
    target: object
    kind: str
    adjective: str
    condition: object
    line: object
    text: str
    failure_message: str


def negate_condition(condition):
    """Return a condition expression with the same provenance and opposite truth value."""
    inverse = copy(condition)
    inverse.fn = lambda env, fn=condition.fn: not bool(fn(env))
    inverse.sym = SNot(condition.sym) if condition.sym is not None else None
    inverse.text = f"not ({condition.text})" if condition.text else "not this condition"
    inverse.nt, inverse.nf = condition.nf, condition.nt
    inverse.equal = None
    return inverse


def implication(antecedent, consequent):
    if antecedent is None or consequent is None:
        return None
    return SBool("or", (SNot(antecedent), consequent))


def register_keep(compiler, target_key, kind, adjective, condition, line):
    rules = getattr(compiler, "ui_keep_rules", None)
    if rules is None:
        compiler.ui_keep_rules = rules = []
    rules.append((target_key, kind, adjective, condition, line))


def register_invariant(compiler, target, kind, adjective, condition, line, text, failure_message):
    invariants = getattr(compiler, "ui_promises", None)
    if invariants is None:
        compiler.ui_promises = invariants = []
    invariants.append(UIInvariant(target, kind, adjective, condition, line, text, failure_message))
    compiler.has_promises = True


_PRIVACY_DECLARATION = ("no", "confidential", "value", "may", "be", "shown", "in", "any", "public", "panel")


def _privacy_declaration_ahead(sentence):
    tokens = sentence.toks
    start = sentence.i
    if len(tokens) - start < len(_PRIVACY_DECLARATION) + 1:
        return False
    return (
        all(tokens[start + offset].is_word(word) for offset, word in enumerate(_PRIVACY_DECLARATION))
        and tokens[start + len(_PRIVACY_DECLARATION)].kind == "END"
    )


def invariant_ahead(sentence):
    if _privacy_declaration_ahead(sentence):
        return True
    tokens = sentence.toks
    for index in range(sentence.i, len(tokens) - 2):
        if not (tokens[index].is_word("is") and tokens[index + 1].is_word("provably")):
            continue
        modifier = index + 2
        if tokens[modifier].is_word("always"):
            modifier += 1
        if (tokens[modifier].is_word("disabled", "omitted")
                and tokens[modifier + 1].is_word("when", "unless")):
            return True
    return False


def _parse_target(compiler, sentence, marker):
    from ._omission import is_page_kind

    tokens = sentence.toks
    source_tokens = list(tokens[sentence.i:marker])
    end_token = type(tokens[-1])("END", "", tokens[marker].col)
    if len(source_tokens) >= 3 and source_tokens[0].is_word("the"):
        for kind_start in range(2, len(source_tokens)):
            tail_sentence = type(sentence)(sentence.line, source_tokens[kind_start:] + [end_token])
            noun = compiler.match_noun(tail_sentence, singular_only=True)
            if noun is None or noun[1] != len(source_tokens) - kind_start:
                continue
            kind_word, _, kind_key, _ = noun
            noun_kind = compiler.kinds.get(kind_key)
            if noun_kind is None or not is_page_kind(noun_kind, compiler.kinds):
                continue
            inner_sentence = type(sentence)(sentence.line, source_tokens[1:kind_start] + [end_token])
            target = compiler.expr(inner_sentence)
            compiler.end(inner_sentence)
            if target.type not in compiler.kinds or target.sym is None:
                sentence.fail_span("A UI promise needs the name of one page element.", target.span, teach="promise_form")
            if not compiler.is_subkind(target.type, kind_key):
                actual = compiler.kinds[target.type].word
                sentence.fail_span(f'"{target.text}" is a {actual}, not a {kind_word}.', target.span, teach="promise_form")
            return target
    target_sentence = type(sentence)(sentence.line, source_tokens + [end_token])
    target = compiler.expr(target_sentence)
    compiler.end(target_sentence)
    return target


def relax_reaction_unknowns(verifier, state):
    """The state with every value a reaction may change free to be anything of its type."""
    from .prover import _CantTell

    relaxed = state.copy()
    for slot, value in list(relaxed.env.items()):
        if isinstance(value, tuple) and value == ("unknown", "a reaction may change it"):
            var_type = relaxed.var_types.get(slot)
            if var_type is None:
                binding = verifier.compiler.globals.names.get(slot)
                var_type = binding.type if binding is not None else None
            if var_type is not None:
                try:
                    relaxed.env[slot] = verifier._make_unknown_for_type(relaxed, var_type, str(slot), source="var")
                except _CantTell:
                    pass
    for (tid, prop), value in list(relaxed.fields.items()):
        if isinstance(value, tuple) and value == ("unknown", "a reaction may change it"):
            kind_key = relaxed.thing_kinds.get(tid)
            kind = verifier.compiler.kinds.get(kind_key) if kind_key is not None else None
            field_type = kind.fields.get(prop) if kind is not None else None
            if field_type is not None:
                try:
                    relaxed.fields[(tid, prop)] = verifier._make_unknown_for_type(
                        relaxed, field_type, f"{verifier._thing_label(relaxed, tid)}'s {prop}", source="field"
                    )
                except _CantTell:
                    pass
    return relaxed


def parse_invariant(compiler, sentence):
    """Read a promise about one page element, or the rule about public panels."""
    from .prover import SNoop

    if _privacy_declaration_ahead(sentence):
        for word in _PRIVACY_DECLARATION:
            sentence.expect_word(word, teach="promise_form")
        compiler.end(sentence)
        def step(env):
            return None
        step.sym = SNoop((), sentence.line)
        step.line = sentence.line
        return step

    tokens = sentence.toks
    marker = next((i for i in range(sentence.i, len(tokens) - 2)
                   if tokens[i].is_word("is") and tokens[i + 1].is_word("provably")), None)
    if marker is None:
        return None
    target = _parse_target(compiler, sentence, marker)
    if target.type not in compiler.kinds or target.sym is None:
        sentence.fail_span("A UI promise needs the name of one page element.", target.span, teach="promise_form")
    kind = compiler.kinds[target.type]
    from ._omission import is_page_kind
    if not is_page_kind(kind, compiler.kinds):
        sentence.fail_span("A UI promise needs the name of one page element.", target.span, teach="promise_form")

    sentence.i = marker + 2
    sentence.eat_word("always")
    adjective_token = sentence.next()
    adjective = kind.adjectives.get(adjective_token.low) if adjective_token.kind == "WORD" else None
    if adjective is None or adjective.name not in ("disabled", "omitted"):
        sentence.fail("A UI promise can check whether a page element is disabled or omitted.", adjective_token,
                      teach="promise_form")
    unless = bool(sentence.eat_word("unless"))
    if not unless:
        sentence.expect_word("when", hint="For example: \"Checkout is provably disabled when item count is 0.\"",
                             teach="promise_form")
    condition_start = sentence.peek().col
    condition = compiler.condition(sentence)
    condition_end = sentence.prev_end(condition_start)
    condition_text = sentence.line.text[condition_start:condition_end].strip()
    condition.text = condition_text
    compiler.end(sentence)
    if condition.sym is None:
        sentence.fail("I can't prove this UI condition yet.", teach="promise_unknown")
    if unless:
        condition = negate_condition(condition)
    display = target.text
    relation = "unless" if unless else "when"
    if adjective.name == "disabled":
        failure = f"{display} can remain enabled {relation} {condition_text}."
    else:
        failure = f"{display} can remain present {relation} {condition_text}."
    register_invariant(
        compiler, target.sym, target.type, adjective.name, condition.sym, sentence.line,
        sentence.line.text.strip(), failure,
    )
    def step(env):
        return None
    step.sym = SNoop((), sentence.line)
    step.line = sentence.line
    return step
