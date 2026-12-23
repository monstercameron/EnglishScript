"""Typed, inert outputs from bounded model proposal requests."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .lexer import EnglishError


MAX_PROPOSALS = 20
MAX_REVISION_ROUNDS = 5


def distinct(values):
    """Whether values contain no equal pair, including unhashable records."""
    return all(values[left] != values[right]
               for left in range(len(values))
               for right in range(left + 1, len(values)))


def candidate_check(count):
    return lambda values: isinstance(values, (tuple, list)) and len(values) == count and distinct(values)


def request_candidates(world, question, about, shape, count, *, where_check=None, where_text=None):
    """Ask once through the ordinary model request path, with bounded format retries."""
    from . import compiler

    if isinstance(count, bool) or not isinstance(count, int) or not 1 <= count <= MAX_PROPOSALS:
        raise ValueError(f"count must be a whole number from 1 through {MAX_PROPOSALS}")
    if shape.get("type") != "list":
        raise ValueError("a proposal reply must have list shape")
    shape = {"choices": None, "items": None, "optional": False, **shape}
    check = candidate_check(count)
    item_name = shape.get("items") or "text"
    requirement = f"exactly {count} distinct {item_name} items in list order"
    if where_text:
        requirement += "; " + where_text
    prompt = f"{question} Return exactly {count} distinct items, one item to a line."
    if where_text:
        prompt += f" The list must also satisfy: {where_text}."

    def fits(values):
        return check(values) and (where_check is None or where_check(values))

    return compiler.ask_model(world, prompt, about, shape, where_check=fits, where_text=requirement)


def request_value(world, question, about, shape, *, where_check=None, where_text=None):
    from . import compiler

    return compiler.ask_model(world, question, about, shape,
                             where_check=where_check, where_text=where_text)


def revise_bounded(original, critique, revise, preserves, rounds, *, score=None):
    """Keep the highest-scoring valid value; stop when a candidate breaks a rule."""
    if isinstance(rounds, bool) or not isinstance(rounds, int) or not 0 <= rounds <= MAX_REVISION_ROUNDS:
        raise ValueError(f"rounds must be a whole number from 0 through {MAX_REVISION_ROUNDS}")
    if not callable(critique) or not callable(revise) or not callable(preserves):
        raise TypeError("critique, revise and preserves must be callable")
    if score is not None and not callable(score):
        raise TypeError("score must be callable")
    best = original
    best_score = _proposal_score(score, original) if score is not None else None
    transcript = []
    for number in range(1, rounds + 1):
        try:
            feedback = critique(best)
            candidate = revise(best, feedback)
        except EnglishError as error:
            if not error.recoverable:
                raise
            transcript.append((number, best, None, None, False))
            break
        accepted = bool(preserves(candidate))
        transcript.append((number, best, feedback, candidate, accepted))
        if not accepted:
            break
        if score is None:
            best = candidate
        else:
            candidate_score = _proposal_score(score, candidate)
            if candidate_score > best_score:
                best = candidate
                best_score = candidate_score
    return best, tuple(transcript)


def _proposal_score(score, candidate):
    value = score(candidate)
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise TypeError("a proposal score must be an exact number")
    return Fraction(value)


def ahead(sentence):
    if sentence.at_words("propose", "until"):
        return False
    if sentence.at_word("propose") or sentence.at_word("imagine"):
        return sentence.peek(1).kind == "NUMBER"
    if sentence.at_word("plan"):
        return sentence.peek(1).kind in ("STRING", "WORD")
    if sentence.at_word("revise"):
        return True
    return False


def statement(compiler, sentence):
    mode = sentence.next().low
    usage = (f'Write: {mode.title()} 3 responses for "Draft a response." and let '
             'drafts (list of text) be the result.')
    if mode in ("propose", "imagine"):
        count_expr = compiler.primary(sentence)
        compiler.need(sentence, count_expr)
        if compiler.base_prim(count_expr.type) != "number" or not count_expr.literal:
            sentence.fail('Propose and Imagine need a fixed whole-number count.', hint=usage,
                          teach="model_form")
        count_value = count_expr.fn(None)
        if count_value.denominator != 1 or not 1 <= count_value <= MAX_PROPOSALS:
            sentence.fail_span(f'The count must be a whole number from 1 through {MAX_PROPOSALS}.',
                               count_expr.span, hint=usage, teach="model_form")
        count = int(count_value)
    elif mode == "plan":
        count = 1
    elif mode == "revise":
        return _revise(compiler, sentence, usage)
    question = compiler.question_text(sentence, usage, "model_form")
    compiler.check_disclosure_sink(sentence, question, "a model")
    about_fn = (compiler.state_value(sentence, usage, "model_form", sink_name="a model")
                if sentence.eat_word("about") else None)
    sentence.expect_word("and", hint=usage, teach="model_form")
    sentence.expect_word("let", hint=usage, teach="model_form")
    name, tokens, type_, type_token = compiler.reply_name(sentence, usage, "model_form")
    shape = compiler.reply_shape(type_)
    if shape is None:
        sentence.fail(f'I cannot ask a model for {compiler.describe(type_)}.', type_token,
                      hint=usage, teach="model_form")
    for word in ("be", "the", "result"):
        sentence.expect_word(word, hint=usage, teach="model_form")
    rule = _result_rule(compiler, sentence, name, type_)
    compiler.end(sentence)
    slot = compiler.bind_reply(sentence, name, tokens, type_, "an unverified model proposal",
                               integrity="opinion", integrity_from=f"a {mode}")
    binding = compiler.scope.names[slot]
    binding.imagined = mode == "imagine"
    from .compiler import base, is_list
    if mode != "plan":
        if not is_list(type_):
            sentence.fail_span("Propose and Imagine return a list of typed items.",
                               (type_token.col, sentence.prev_end(type_token.col)), teach="types")
    elif is_list(type_):
        sentence.fail_span("Plan returns one typed proposal value.",
                           (type_token.col, sentence.prev_end(type_token.col)), teach="types")
    question_fn = question.fn
    compiler.asking = True
    compiler.record_effect("model", sentence.line)

    def step(env):
        if env.world.model is None and env.world.active_handler("model") is None:
            from .compiler import no_model
            raise no_model()
        check = rule.check(env) if rule is not None else None
        where_text = rule.text if rule is not None else None
        if mode == "plan":
            env.vars[slot] = request_value(env.world, question_fn(env),
                                           about_fn(env) if about_fn is not None else None,
                                           shape, where_check=check, where_text=where_text)
        else:
            env.vars[slot] = request_candidates(env.world, question_fn(env),
                                                about_fn(env) if about_fn is not None else None,
                                                shape, count, where_check=check, where_text=where_text)

    from .prover import SAsk, SBool, SCmp, SCollLen, SConst, SVar

    known = [rule.sym] if rule is not None and rule.sym is not None else []
    if mode != "plan":
        length = SCollLen(SVar(slot, name, base(type_)))
        known.append(SCmp("==", length, SConst(Fraction(count), "number")))
    step.sym = SAsk(slot, name, "model", base(type_), sentence.line,
                    where_sym=SBool("and", tuple(known)) if known else None)
    return step


@dataclass(frozen=True)
class ResultRule:
    """The condition after "where" that a model's result has to meet."""
    holds: object
    slot: str
    text: str
    sym: object

    def check(self, env):
        from .compiler import Env

        def met(candidate):
            local = Env(env)
            local.vars[self.slot] = candidate
            return bool(self.holds(local))
        return met


def _result_rule(compiler, sentence, name, type_):
    if not sentence.eat_word("where"):
        return None
    from .compiler import Binding, Scope

    start = sentence.peek().col
    slot = compiler.slot(name, compiler.unit) if compiler.scope is compiler.globals else name
    scope = Scope(compiler.scope)
    scope.names[slot] = Binding(name, type_, focus=True, let=False, slot=slot)
    outer, compiler.scope = compiler.scope, scope
    try:
        condition = compiler.condition(sentence)
    finally:
        compiler.scope = outer
    compiler.check_disclosure_sink(sentence, condition, "a model constraint")
    text = sentence.line.text[start:sentence.prev_end(start)].strip()
    return ResultRule(condition.fn, slot, text, condition.sym)


def _revise(compiler, sentence, usage):
    sentence.eat_word("the")
    original = compiler.expr(sentence)
    compiler.need(sentence, original)
    if not compiler.fits(original.type, "text"):
        sentence.fail_span("Revise starts with text.", original.span, teach="types")
    sentence.expect_word("using", hint=usage, teach="model_form")
    if sentence.peek().kind != "STRING":
        sentence.fail('After "using", give a quoted quality rubric.', hint=usage, teach="model_form")
    rubric = sentence.next().value
    sentence.expect_word("up", hint=usage, teach="model_form")
    sentence.expect_word("to", hint=usage, teach="model_form")
    rounds_expr = compiler.primary(sentence)
    compiler.need(sentence, rounds_expr)
    if compiler.base_prim(rounds_expr.type) != "number" or not rounds_expr.literal:
        sentence.fail('The revision round limit must be a fixed whole number.', hint=usage,
                      teach="model_form")
    rounds_value = rounds_expr.fn(None)
    if rounds_value.denominator != 1 or not 1 <= rounds_value <= MAX_REVISION_ROUNDS:
        sentence.fail_span(f'The revision limit must be a whole number from 1 through {MAX_REVISION_ROUNDS}.',
                           rounds_expr.span, teach="model_form")
    rounds = int(rounds_value)
    sentence.expect_word("rounds", hint=usage, teach="model_form")
    term_fns = []
    if sentence.eat_word("preserving"):
        while True:
            if sentence.peek().kind == "STRING":
                token = sentence.next()
                if not token.value:
                    sentence.fail("A preserved term cannot be empty.", token, teach="model_form")
                value = token.value
                term_fns.append(lambda env, value=value: value)
            else:
                term = compiler.primary(sentence)
                compiler.need(sentence, term)
                if not compiler.fits(term.type, "text"):
                    sentence.fail_span("A preserved value must be required text.", term.span, teach="model_form")
                compiler.check_disclosure_sink(sentence, term, "a model")
                term_fns.append(term.fn)
            if sentence.at_words("and", "let"):
                break
            if sentence.eat_punct(",") or sentence.eat_word("and"):
                if sentence.at_word("let"):
                    break
                continue
            else:
                break
    sentence.expect_word("and", hint=usage, teach="model_form")
    sentence.expect_word("let", hint=usage, teach="model_form")
    name, tokens, type_, type_token = compiler.reply_name(sentence, usage, "model_form")
    if type_ != "text":
        sentence.fail_span("A revised draft is text.", (type_token.col, sentence.prev_end(type_token.col)),
                           teach="types")
    sentence.expect_word("be", hint=usage, teach="model_form")
    sentence.expect_word("the", hint=usage, teach="model_form")
    sentence.expect_word("result", hint=usage, teach="model_form")
    rule = _result_rule(compiler, sentence, name, "text")
    score_expr = None
    score_slot = None
    if sentence.eat_punct(","):
        sentence.expect_word("scored", hint=usage, teach="model_form")
        sentence.expect_word("by", hint=usage, teach="model_form")
        from .compiler import Binding, Scope

        score_slot = compiler.slot(name, compiler.unit) if compiler.scope is compiler.globals else name
        score_scope = Scope(compiler.scope)
        score_scope.names[score_slot] = Binding(name, "text", focus=True, let=False, slot=score_slot,
                                                 integrity="opinion", integrity_from="a model")
        old_scope = compiler.scope
        old_pure_measure = compiler.in_pure_measure
        compiler.scope = score_scope
        compiler.in_pure_measure = True
        try:
            score_expr = compiler.expr(sentence)
        finally:
            compiler.scope = old_scope
            compiler.in_pure_measure = old_pure_measure
        compiler.need(sentence, score_expr)
        if compiler.base_prim(score_expr.type) != "number":
            sentence.fail_span("A preference score must be a required number.", score_expr.span,
                               teach="types")
        compiler.check_disclosure_sink(sentence, score_expr, "a model")
    compiler.end(sentence)
    compiler.check_disclosure_sink(sentence, original, "a model")
    slot = compiler.bind_reply(sentence, name, tokens, "text", "a bounded model revision",
                               integrity="opinion", integrity_from="a model")
    original_fn = original.fn
    compiler.asking = True
    compiler.record_effect("model", sentence.line)
    line = sentence.line

    def step(env):
        if env.world.model is None and env.world.active_handler("model") is None:
            from .compiler import no_model
            raise no_model()
        text = original_fn(env)
        terms = tuple(fn(env) for fn in term_fns)
        if any(not isinstance(term, str) or not term for term in terms):
            raise EnglishError("A preserved value must be non-empty text.", line,
                               stage="run", teach="unmet_quality")
        if any(term not in text for term in terms):
            raise EnglishError("The original draft does not contain every required term.", line,
                               stage="run", teach="unmet_quality")
        meets_rule = rule.check(env) if rule is not None else lambda draft: True
        if not meets_rule(text):
            raise EnglishError(f"The original draft does not meet the condition: {rule.text}.", line,
                               stage="run", teach="unmet_quality")
        wanted = f"Keep this true: {rule.text}. " if rule is not None else ""
        round_number = [0]

        def critique(draft):
            round_number[0] += 1
            prompt = (f'Revision round {round_number[0]}. Critique this draft using this rubric: '
                      f'"{rubric}". Return only actionable critique.')
            return request_value(env.world, prompt, draft, {"type": "text", "choices": None,
                                    "items": None, "optional": False})

        def improve(draft, feedback):
            prompt = (f'Revision round {round_number[0]}. Revise the supplied draft using this critique: {feedback}. '
                      f'Apply this rubric: "{rubric}". Preserve every required term exactly: '
                      f'{", ".join(terms) if terms else "none"}. {wanted}Return only the revised draft.')
            return request_value(env.world, prompt, draft, {"type": "text", "choices": None,
                                    "items": None, "optional": False})

        def preserves(draft):
            return isinstance(draft, str) and all(term in draft for term in terms) and meets_rule(draft)

        score = None
        if score_expr is not None:
            from .compiler import Env

            def score(candidate):
                local = Env(env)
                local.vars[score_slot] = candidate
                return score_expr.fn(local)

        best, _transcript = revise_bounded(text, critique, improve, preserves, rounds, score=score)
        env.vars[slot] = best

    from .prover import SAsk

    step.sym = SAsk(slot, name, "model", "text", line, where_sym=rule.sym if rule is not None else None)
    return step
