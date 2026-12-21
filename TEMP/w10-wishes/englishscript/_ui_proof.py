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


def invariant_ahead(sentence):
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


def parse_invariant(compiler, sentence):
    """Parse an element-level W4 promise from a compiler Sentence cursor."""
    tokens = sentence.toks
    marker = next((i for i in range(sentence.i, len(tokens) - 2)
                   if tokens[i].is_word("is") and tokens[i + 1].is_word("provably")), None)
    if marker is None:
        return None
    source_tokens = list(tokens[sentence.i:marker])
    source_tokens.append(type(tokens[-1])("END", "", tokens[marker].col))
    target_sentence = type(sentence)(sentence.line, source_tokens)
    target = compiler.expr(target_sentence)
    compiler.end(target_sentence)
    if target.type not in compiler.kinds or target.sym is None:
        sentence.fail_span("A UI promise needs the name of one page element.", target.span, teach="promise_form")
    kind = compiler.kinds[target.type]
    from ._omission import is_page_kind
    if not is_page_kind(kind):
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
    from .prover import SNoop
    def step(env):
        return None
    step.sym = SNoop((), sentence.line)
    step.line = sentence.line
    return step


