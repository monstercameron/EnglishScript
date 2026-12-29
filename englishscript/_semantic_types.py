from __future__ import annotations

from dataclasses import dataclass, fields as dataclass_fields, is_dataclass, replace
from fractions import Fraction
import re

from .lexer import EnglishError


VALUE = "\0composed"


@dataclass(frozen=True)
class HardInvariant:
    description: str
    check: object
    symbolic: object = None


@dataclass(frozen=True)
class SoftGoal:
    description: str
    question: str
    threshold: Fraction = Fraction(4, 5)

    def __post_init__(self):
        threshold = Fraction(str(self.threshold))
        if not 0 <= threshold <= 1:
            raise ValueError("a quality threshold must be between 0 and 1")
        object.__setattr__(self, "threshold", threshold)


@dataclass(frozen=True)
class SemanticRules:
    hard: tuple = ()
    soft: tuple = ()


@dataclass(frozen=True)
class SoftAssessment:
    description: str
    score: Fraction
    threshold: Fraction
    formal: bool = False


def text_invariant(description, source, *, max_words=None, preserve_numbers=False,
                   preserve_dates=False, terms=(), glossary=None):
    from ._language_tasks import violations

    def check(value):
        return isinstance(value, str) and not violations(
            value, source, max_words=max_words, preserve_numbers=preserve_numbers,
            preserve_dates=preserve_dates, terms=terms, glossary=glossary,
        )

    return HardInvariant(description, check)


def check_hard(value, rules, base_check=None):
    if isinstance(rules, SemanticRules):
        rules = rules.hard
    if value is None:
        return True
    if base_check is not None and not base_check(value):
        return False
    return all(rule.check(value) for rule in rules)


def hard_rule_text(rules, base_text=""):
    if isinstance(rules, SemanticRules):
        rules = rules.hard
    parts = [part for part in (base_text, *(rule.description for rule in rules)) if part]
    return "; ".join(parts)


def attach(refinement, rules):
    base_check = refinement.check
    base_symbol = refinement.sym_fn
    refinement.semantic_rules = rules
    refinement.check = lambda value: check_hard(value, rules, base_check)
    if base_symbol is not None:
        refinement.sym_fn = lambda symbol: symbolic_hard_rules(symbol, rules, base_symbol)
    else:
        refinement.sym_fn = None
    refinement.rule_text = hard_rule_text(rules, refinement.rule_text)
    return refinement


def symbolic_hard_rules(value_symbol, rules, base_symbol=None):
    from .prover import SBool

    if isinstance(rules, SemanticRules):
        rules = rules.hard
    terms = []
    if base_symbol is not None:
        term = base_symbol(value_symbol)
        if term is None:
            return None
        terms.append(term)
    for rule in rules:
        if rule.symbolic is None:
            return None
        term = rule.symbolic(value_symbol)
        if term is None:
            return None
        terms.append(term)
    if not terms:
        return None
    return terms[0] if len(terms) == 1 else SBool("and", tuple(terms))


def _needs_judge(world, line):
    if (world.judge is None and world.judges is None
            and world.active_handler("judge") is None):
        raise EnglishError(
            "A judge is required to assess this quality goal. Supply a judge when running the program.",
            line, stage="run", recoverable=True, problem="missing judge", teach="unmet_quality",
        )


def assess_soft(world, subject, goals, line=None):
    if isinstance(goals, SemanticRules):
        goals = goals.soft
    goals = tuple(goals)
    if not goals:
        return ()
    _needs_judge(world, line)
    from .compiler import ask_judge

    assessments = []
    for goal in goals:
        score = Fraction(ask_judge(world, goal.question, subject, None)[0])
        if score < goal.threshold:
            raise EnglishError(
                f'The judge gave "{goal.description}" {score}, below its required {goal.threshold}.',
                line, stage="run", recoverable=True, problem="quality goal", teach="unmet_quality",
            )
        assessments.append(SoftAssessment(goal.description, score, goal.threshold))
    return tuple(assessments)


def definition_ahead(compiler, sentence, after_name):
    return (
        sentence.line.terminator == ":"
        and sentence.peek(after_name).is_word("is")
        and sentence.peek(after_name + 1).is_word("text")
        and sentence.peek(after_name + 2).is_word("where")
    )


_PLAIN_VERBS = {"be": ("is", "is not"), "have": ("has", "does not have"), "match": ("matches", "does not match"),
                "contain": ("contains", "does not contain"), "start": ("starts", "does not start"),
                "end": ("ends", "does not end"), "come": ("comes", "does not come")}
_MUST = re.compile(r"\bmust (not )?(?:(be) equal to|(" + "|".join(_PLAIN_VERBS) + r"))\b", re.I)


def plain_rule(text):
    """"it must not contain "x"" as the condition "it does not contain "x"", or None without a known verb."""
    found = []

    def plain(match):
        found.append(match)
        return _PLAIN_VERBS[(match[2] or match[3]).lower()][bool(match[1])]

    pieces = re.split(r'("[^"]*")', text)
    pieces[::2] = [_MUST.sub(plain, piece) for piece in pieces[::2]]
    said = "".join(pieces)
    return said if found and not re.search(r"\bmust\b", "".join(pieces[::2])) else None


def _rule_condition(compiler, row, text, word, type_, scope):
    """A `must` rule about "it", as an exact condition on the text kept under VALUE."""
    from ._fallbacks import _in_place
    from .compiler import Binding, Effects, Scope, Sentence

    said = plain_rule(text)
    if said is None:
        row.fail('After "must" comes a condition, such as "contain", "not contain", "start with", "match" or "be at most".',
                 row.peek(), teach="refinement")
    pieces = re.split(r'("[^"]*")', said)
    pieces[::2] = [re.sub(r"\bit\b", f"the {word}", piece, flags=re.I) for piece in pieces[::2]]
    inner = Scope(scope)
    inner.names[word] = Binding(word, type_, let=False, slot=VALUE)
    effects = Effects(inner)
    saved = compiler.scope, compiler.line
    compiler.scope = inner
    try:
        with compiler.recording(effects):
            condition_row = Sentence(_in_place(compiler, f"If {''.join(pieces)}:", row.line))
            condition_row.next()
            condition = compiler.condition(condition_row)
            compiler.end(condition_row)
    finally:
        compiler.scope, compiler.line = saved
    if effects.direct_effects or condition.integrity == "opinion":
        row.fail('A "must" rule is checked exactly, so it cannot ask a model or a judge.',
                 hint='Write "it should ... (at least 85%)" for a matter of judgement.', teach="refinement")
    return condition, effects.reads or effects.called_workouts


def _closed_rule(compiler, row, word):
    from .runtime import Env

    text = row.line.text.strip().rstrip(".")
    condition, reads = _rule_condition(compiler, row, text, word, "text", compiler.globals)
    if reads:
        row.fail(f"A rule of {word} holds for every one of them, so it cannot use a value of the program.", row.peek(),
                 hint=f'Put it where one is written: "Compose a {word} about the order where it must contain the order\'s code '
                      'and let message be the reply."', teach="refinement")

    def check(value):
        env = Env(None, world=())
        env.vars[VALUE] = value
        return bool(condition.fn(env))

    symbolic = None if condition.sym is None else lambda symbol: _said_of(condition.sym, symbol)
    return HardInvariant(re.sub(r"^it (?=must\b)", "", text, flags=re.I), check, symbolic)


def _said_of(node, value):
    """A rule's condition with `value` for the text it is about."""
    from .prover import SVar

    if isinstance(node, SVar) and node.slot == VALUE:
        return value
    if isinstance(node, tuple):
        return tuple(_said_of(part, value) for part in node)
    if is_dataclass(node) and type(node).__module__ == SVar.__module__:
        return replace(node, **{each.name: _said_of(getattr(node, each.name), value) for each in dataclass_fields(node)})
    return node


def define(compiler, sentence):
    from .compiler import Refinement, pluralize
    from .prover import SConst

    sentence.next()
    name_tokens, name = compiler.read_new_type_words(sentence, "the name of a value type")
    first = name_tokens[0]
    last = name_tokens[-1]
    compiler.not_an_adjective(sentence, name_tokens, "the name of a value type")
    if (compiler.nouns.clash(name, compiler.unit) is not None or name in compiler.choice_names
            or compiler.refinement_names.clash(name, compiler.unit) is not None):
        sentence.fail_span(f'"{name}" already names a type here.', (first.col, last.end), teach="taken")
    plural = pluralize(name)
    plural_tokens = None
    if sentence.eat_punct("("):
        plural_tokens, plural = compiler.read_plural_clause(
            sentence, "a value type", name,
            'For example: "A badge (plural badges) is text where:"',
        )
        if plural == name:
            sentence.fail(f'A value type\'s plural must differ from its name ("{name}").', plural_tokens[0], teach="kind_names")
        compiler.check_new_name(sentence, plural_tokens, "a plural")
        compiler.not_an_adjective(sentence, plural_tokens, "the plural of a value type")
        if compiler.nouns.clash(plural, compiler.unit) is not None or compiler.refinement_names.clash(plural, compiler.unit) is not None:
            sentence.fail_span(f'"{plural}" already names a type here.',
                               (plural_tokens[0].col, plural_tokens[-1].end), teach="taken")
    sentence.expect_word("is", teach="refinement")
    sentence.expect_word("text", teach="refinement")
    sentence.expect_word("where", teach="refinement")
    compiler.end(sentence)
    hard = []
    soft = []
    for line in sentence.line.children:
        row = compiler_sentence(line)
        if row.at_words("it", "must", "contain", "the", "value", "of"):
            for _ in range(6):
                row.next()
            context = compiler.primary(row)
            compiler.need(row, context)
            if compiler.base_prim(context.type) != "text":
                row.fail_span(
                    "A captured context value must be fixed text known before this type is declared.",
                    context.span, teach="refinement",
                )
            from ._compile_time import EvaluationError, evaluate
            try:
                captured = evaluate(context.sym, compiler.fixed_syms,
                                    refinements=compiler.refinements)
            except EvaluationError:
                row.fail_span(
                    "A captured context value must be fixed text known before this type is declared.",
                    context.span, teach="refinement",
                )
            if not isinstance(captured, str):
                row.fail_span(
                    "A captured context value must be fixed text known before this type is declared.",
                    context.span, teach="refinement",
                )
            if not captured:
                row.fail_span("A captured context value cannot be empty.", context.span, teach="refinement")
            compiler.end(row)
            hard.append(text_invariant("must contain its captured context value", captured, terms=(captured,)))
        elif row.at_words("it", "must", "contain") and row.peek(3).kind != "STRING":
            row.fail('A fixed text invariant needs quoted text after "must contain".', row.peek(3),
                     hint='Write: it must contain "ORD-42".', teach="refinement")
        elif row.at_words("it", "must", "contain") and not row.peek(3).value:
            row.fail("A required phrase cannot be empty.", row.peek(3), teach="refinement")
        elif any(token.is_word("must") for token in row.toks):
            hard.append(_closed_rule(compiler, row, name))
        elif row.at_words("it", "should"):
            for _ in range(2):
                row.next()
            phrase_start = row.peek().col
            opening = next((index for index in range(row.i, len(row.toks))
                            if row.toks[index].is_punct("(")), None)
            if opening is None or opening == row.i:
                row.fail('A soft quality goal needs a description and a threshold, such as "it should be respectful (at least 85%)".',
                         row.peek(), teach="refinement")
            phrase = row.line.text[phrase_start:row.toks[opening].col].strip().rstrip(".")
            if not phrase:
                row.fail("Name the quality goal after 'it should'.", row.peek(), teach="refinement")
            row.i = opening
            row.expect_punct("(")
            row.expect_word("at", teach="refinement")
            row.expect_word("least", teach="refinement")
            threshold_expr = compiler.primary(row)
            compiler.need(row, threshold_expr)
            if threshold_expr.type != "percent" or not threshold_expr.literal:
                row.fail_span("A quality goal needs a fixed percentage threshold.", threshold_expr.span,
                              teach="refinement")
            threshold = Fraction(threshold_expr.fn(None))
            if not 0 <= threshold <= 1:
                row.fail_span("A quality threshold must be from 0% through 100%.", threshold_expr.span,
                              teach="refinement")
            row.expect_punct(")")
            compiler.end(row)
            cleaned = re.sub(r"^be\s+", "", phrase, flags=re.IGNORECASE)
            question = (f"Is the reply {cleaned}? Give your chance." if phrase.lower().startswith("be ")
                        else f"Does the reply {phrase}? Give your chance.")
            soft.append(SoftGoal(phrase, question, threshold))
        else:
            row.fail('Each rule here says what the text must or should be.', row.peek(),
                     hint='Such as "it must not contain "refund"", "the number of words in it must be at most 200" or '
                          '"it should be respectful (at least 85%)".', teach="refinement")
    if not hard and not soft:
        sentence.fail("Give this semantic type at least one hard rule or quality goal.", teach="refinement")
    rules = SemanticRules(tuple(hard), tuple(soft))
    key = name
    if (not compiler.unit.shares_name(name) or compiler.unit.aliased or key in compiler.refinements
            or key in compiler.kinds or key in compiler.choice_sets):
        key = f"{name} of {compiler.unit.title}"
        while key in compiler.refinements or key in compiler.kinds or key in compiler.choice_sets:
            key += "'"
    refinement = Refinement(
        name=key, word=name, plural=plural, base_type="text", check=lambda value: isinstance(value, str),
        sym_fn=None, rule_text="text", unit=compiler.unit, line=sentence.line,
        semantic_rules=rules,
    )
    attach(refinement, rules)
    refinement.sym_fn = lambda symbol: symbolic_hard_rules(symbol, rules) if rules.hard else SConst(True, "yes or no")
    compiler.refinements[key] = refinement
    compiler.refinement_names[name] = (key, False)
    compiler.refinement_names[plural] = (key, True)
    compiler.defines("value type", name, sentence.line, first.col, last.end - first.col)
    if plural_tokens is not None and plural != pluralize(name):
        compiler.defines("plural of a value type", plural, sentence.line,
                         plural_tokens[0].col, plural_tokens[-1].end - plural_tokens[0].col, of=name)


def compiler_sentence(line):
    from .compiler import Sentence

    return Sentence(line)


def assessment_ahead(sentence):
    return sentence.at_words("assess", "the", "quality", "goals", "of")


def assess_statement(compiler, sentence):
    sentence.expect_word("assess", teach="refinement")
    sentence.expect_word("the", teach="refinement")
    sentence.expect_word("quality", teach="refinement")
    sentence.expect_word("goals", teach="refinement")
    sentence.expect_word("of", teach="refinement")
    value = compiler.expr(sentence)
    compiler.need(sentence, value)
    from .compiler import base, unwrap_verified

    key = base(unwrap_verified(value.type))
    refinement = compiler.refinements.get(key)
    if refinement is None or refinement.semantic_rules is None:
        sentence.fail_span('Assess quality goals only for a value with a semantic type.', value.span,
                           hint='Define its type with "it should ... (at least N%)".', teach="refinement")
    if not refinement.semantic_rules.soft:
        sentence.fail_span(f'The {refinement.word} type has no quality goals to assess.', value.span,
                           teach="refinement")
    sentence.expect_word("and", teach="refinement")
    sentence.expect_word("let", teach="refinement")
    name, name_tokens, result_type, type_token = compiler.reply_name(
        sentence,
        'Write: Assess the quality goals of reply and let confidence (percent) be the result.',
        "refinement",
        after="and let",
    )
    if result_type != "percent":
        sentence.fail(f'A quality assessment is a percentage, so "{name}" is written "{name} (percent)".',
                      type_token, teach="refinement")
    sentence.expect_word("be", teach="refinement")
    sentence.expect_word("the", teach="refinement")
    sentence.expect_word("result", teach="refinement")
    compiler.end(sentence)
    compiler.check_disclosure_sink(sentence, value, "a judge")
    compiler.asking = True
    compiler.record_effect("judge", sentence.line)
    slot = compiler.bind_reply(sentence, name, name_tokens, "percent", "the quality assessment",
                               integrity="opinion", integrity_from="a judge")

    def step(env):
        candidate = value.fn(env)
        assessments = assess_soft(env.world, candidate, refinement.semantic_rules, sentence.line)
        env.vars[slot] = min(item.score for item in assessments)

    from .prover import SJudge, SOpaque, SSeq

    judgements = tuple(
        SJudge(slot, None, name, None, None, value.sym, goal.question, value.text, None, False, sentence.line)
        for goal in refinement.semantic_rules.soft
    )
    step.sym = SSeq(judgements + (SOpaque("a semantic quality assessment can fail", sentence.line),))
    return step


def certificate_entries(compiler, file):
    """The rules of every such type for a certificate: (what always holds, what only a judge can say)."""
    always, judged = [], []
    for refinement in compiler.refinements.values():
        rules = refinement.semantic_rules
        if rules is None:
            continue
        place = {"file": file, "line": refinement.line.number}
        always += [{"kind": "type rule", "status": "holds", **place, "claim": f"{refinement.word}: {rule.description}",
                    "detail": "Checked each time a value of this type is made."} for rule in rules.hard]
        judged += [{"category": "quality goal", **place,
                    "claim": f"{refinement.word}: should {goal.description} (at least {float(goal.threshold):.0%})",
                    "detail": "A judge scores this goal on each run. It is never assumed by the prover."} for goal in rules.soft]
    return always, judged


_COMPOSE = 'Write: Compose a customer response about the order and let message be the reply.'


def compose_ahead(compiler, sentence):
    return (sentence.at_word("compose") and not compiler.verbs_ahead(sentence)
            and sentence.line.terminator != ":")


def _type_named(compiler, sentence):
    """The type with `must` and `should` rules named after "Compose a"."""
    if not sentence.eat_word("a", "an"):
        sentence.fail('After "Compose" comes the kind of text to write.', hint=_COMPOSE, teach="refinement")
    found = compiler.match_refinement(sentence, singular_only=True)
    refinement = compiler.refinements[found[0]] if found is not None else None
    if refinement is None or refinement.semantic_rules is None:
        sentence.fail('"Compose" writes a kind of text that has rules of its own.', sentence.peek(),
                      hint='Describe it first: "A customer response is text where:", with a rule on each line below.',
                      teach="refinement")
    for _ in range(found[1]):
        sentence.next()
    return found[0], refinement


def _compose_state(compiler, sentence):
    from .compiler import project_read, read_image

    compiler.last_state_sym = None
    if sentence.at_words("the", "image", "in", "the", "file"):
        for _ in range(5):
            sentence.next()
        path_expr = compiler.file_name(sentence)
        compiler.check_disclosure_sink(sentence, path_expr, "a model")
        path_fn = path_expr.fn
        return (lambda env: read_image(project_read(env, path_fn(env)))), bool(path_expr.imagined)
    value = compiler.expr(sentence)
    compiler.need(sentence, value)
    compiler.check_disclosure_sink(sentence, value, "a model")
    compiler.last_state_sym = value.sym
    written = compiler.written_state(value.type)
    if written is not None:
        value_fn = value.fn
        return (lambda env: written(value_fn(env))), bool(value.imagined)
    sentence.fail_span(
        f"A question is about text, a thing, a record, a choice, a date or a collection, but {value.text} is {compiler.describe(value.type)}.",
        value.span,
        hint='To hand over another value, fill it into a text, such as "{the count}".',
        teach="refinement",
    )


def compose(compiler, sentence):
    """Compose a <type> [about <value>] [where <rules>] and let <name> be the reply."""
    from . import _fallbacks, _policy_syntax
    from .compiler import MODEL_TRIES, article, ask_model, no_model, shortened
    from .prover import SAsk, SSeq, SUnderstood, SVar
    from .runtime import Env

    compiler.no_change_here(sentence, "ask anything")
    sentence.next()
    key, refinement = _type_named(compiler, sentence)
    rules = refinement.semantic_rules
    state, about_imagined = (_compose_state(compiler, sentence)
                             if sentence.eat_word("about") else (None, False))
    contextual, contextual_text = None, None
    if sentence.eat_word("where"):
        ends = next((index for index in range(sentence.i, len(sentence.toks) - 1)
                     if sentence.toks[index].is_word("and") and sentence.toks[index + 1].is_word("let")), None)
        if ends is None:
            sentence.fail("The sentence does not say what to call the text.", hint=_COMPOSE, teach="refinement")
        contextual_text = sentence.line.text[sentence.peek().col:sentence.toks[ends].col].strip()
        contextual, _ = _rule_condition(compiler, sentence, contextual_text, refinement.word, key, compiler.scope)
        compiler.check_disclosure_sink(sentence, contextual, "a model constraint")
        sentence.i = ends
    if state is None and contextual is None:
        _policy_syntax.check_pc_sink(compiler, sentence, "a model")
    sentence.expect_word("and", hint=_COMPOSE, teach="refinement")
    sentence.expect_word("let", hint=_COMPOSE, teach="refinement")
    name, name_tokens, _, _ = compiler.reply_name(sentence, _COMPOSE, "refinement", type_=key)
    for word in ("be", "the", "reply"):
        sentence.expect_word(word, hint=_COMPOSE, teach="refinement")
    compiler.end(sentence)
    slot = compiler.bind_reply(sentence, name, name_tokens, key, "the model's reply", integrity="opinion",
                               integrity_from="a model")
    if about_imagined or bool(getattr(contextual, "imagined", False)) or bool(compiler.pc_imagined_stack):
        compiler.scope.names[slot].imagined = True
    compiler.asking = True
    compiler.record_effect("model", sentence.line)
    if rules.soft:
        compiler.record_effect("judge", sentence.line)
    shape = compiler.reply_shape(key)
    asked = f"Write {article(refinement.word)}. Return only its text."
    if rules.hard:
        asked += " Rules: " + "; ".join(re.sub(r"^(?=must\b)", "it ", rule.description) for rule in rules.hard) + "."
    if rules.soft:
        asked += f" It should {'; it should '.join(goal.description for goal in rules.soft)}."

    def step(env):
        world = env.world
        if world.model is None and world.active_handler("model") is None:
            raise no_model()
        if rules.soft:
            _needs_judge(world, sentence.line)

        def fits(candidate):
            checked = Env(env)
            checked.vars[VALUE] = candidate
            return bool(contextual.fn(checked))

        about = state(env) if state is not None else None
        complaint = None
        for attempt in range(1, MODEL_TRIES + 1):
            candidate = ask_model(world, asked, about, shape, where_check=fits if contextual is not None else None,
                                  where_text=contextual_text, complaint=complaint)
            try:
                assess_soft(world, candidate, rules, sentence.line)
                break
            except EnglishError as unmet:
                if unmet.problem != "quality goal" or attempt == MODEL_TRIES:
                    raise
                complaint = f'Attempt {attempt} was "{shortened(candidate)}". {unmet.message}'
        env.vars[slot] = candidate
        _fallbacks.mark_inferred(env, slot)

    value = SVar(slot, name, key)
    asking = SAsk(slot, name, "model", key, sentence.line, origin=_fallbacks.inferred_sym(False),
                  where_sym=None if contextual is None or contextual.sym is None else _said_of(contextual.sym, value))
    judged = (SUnderstood(slot, "a quality goal may not be met", sentence.line),) if rules.soft else ()
    step.sym = SSeq((asking, *judged))
    return step
