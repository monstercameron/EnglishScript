from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import re

from .lexer import EnglishError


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


def assess_soft(world, subject, goals, line=None):
    if isinstance(goals, SemanticRules):
        goals = goals.soft
    goals = tuple(goals)
    if not goals:
        return ()
    if (world.judge is None and world.judges is None
            and world.active_handler("judge") is None):
        raise EnglishError(
            "A judge is required to assess this quality goal. Supply a judge when running the program.",
            line, stage="run", recoverable=True, problem="missing judge", teach="unmet_quality",
        )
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


def define(compiler, sentence):
    from .compiler import Refinement, pluralize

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
        elif row.at_words("it", "must", "contain"):
            for _ in range(3):
                row.next()
            if row.peek().kind != "STRING":
                row.fail('A fixed text invariant needs quoted text after "must contain".', row.peek(),
                         hint='Write: it must contain "ORD-42".', teach="refinement")
            phrase = row.next().value
            if not phrase:
                row.fail("A required phrase cannot be empty.", row.peek(), teach="refinement")
            compiler.end(row)
            hard.append(text_invariant(f'must contain "{phrase}"', phrase, terms=(phrase,)))
        elif row.at_words("the", "number", "of", "words", "in", "it", "must", "be", "at", "most"):
            for _ in range(10):
                row.next()
            limit_expr = compiler.primary(row)
            compiler.need(row, limit_expr)
            if (compiler.base_prim(limit_expr.type) != "number" or not limit_expr.literal
                    or limit_expr.fn(None).denominator != 1 or limit_expr.fn(None) < 0):
                row.fail_span('The word limit must be a fixed non-negative whole number.', limit_expr.span,
                              teach="count")
            compiler.end(row)
            limit = int(limit_expr.fn(None))
            hard.append(text_invariant(f"must have at most {limit} words", "", max_words=limit))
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
            row.fail('A semantic type row starts with "it must contain", "the number of words in it must be at most", or "it should".',
                     row.peek(), teach="refinement")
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
