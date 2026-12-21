from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .lexer import EnglishError


@dataclass(frozen=True)
class HardFieldRule:
    field: str
    low: Fraction
    high: Fraction
    type: str
    optional: bool = False


@dataclass(frozen=True)
class SoftFieldRule:
    description: str
    question: str
    threshold: Fraction


def definition_ahead(compiler, sentence, after_name):
    return (sentence.peek(after_name).is_word("is")
            and sentence.peek(after_name + 1).is_word("understood")
            and sentence.line.terminator == ":")


def define(compiler, sentence, after_name):
    from .compiler import Sentence, base

    name_tokens, _plural, _ = compiler._scan_a_def_head(sentence.toks)
    name = " ".join(token.low for token in name_tokens)
    kind_match = compiler.match_noun(sentence, offset=1, singular_only=True)
    if kind_match is None:
        sentence.fail(f'"{name}" must first be described as a record.', name_tokens[0], teach="types")
    kind = compiler.kinds[kind_match[2]]
    if not kind.is_record:
        sentence.fail(f'"{name}" must be a record before its understanding rules are given.', name_tokens[0], teach="types")
    sentence.i = after_name
    sentence.expect_word("is")
    sentence.expect_word("understood")
    sentence.expect_word("from")
    source_words = []
    while not sentence.at_end() and not sentence.at_word("grounded"):
        source_words.append(sentence.next())
    if not source_words:
        sentence.fail('Say what kind of source this record is understood from.')
    if not any(token.is_word("text") for token in source_words):
        sentence.fail('A grounded understanding source must be text, written as "a message (text)".',
                      source_words[0], teach="types")
    if sentence.eat_punct(","):
        pass
    sentence.expect_word("grounded")
    sentence.expect_word("in")
    sentence.expect_word("its")
    sentence.expect_word("passages")
    sentence.expect_punct(",")
    sentence.expect_word("where")
    compiler.end(sentence)
    hard = []
    soft = []
    for child in sentence.line.children:
        row = Sentence(child)
        if row.at_words("its"):
            row.next()
            field_tokens = []
            while not row.at_word("must") and not row.at_end():
                field_tokens.append(row.next())
            while field_tokens and field_tokens[-1].is_punct(","):
                field_tokens.pop()
            optional = len(field_tokens) >= 2 and field_tokens[-2].is_word("if") and field_tokens[-1].is_word("any")
            if optional:
                field_tokens = field_tokens[:-2]
                while field_tokens and field_tokens[-1].is_punct(","):
                    field_tokens.pop()
            field = " ".join(token.low for token in field_tokens)
            if field not in kind.fields:
                row.fail(f'"{field}" is not a field of {name}.', field_tokens[0] if field_tokens else row.peek(), teach="types")
            row.expect_word("must")
            field_type = kind.fields[field]
            if row.eat_word("match"):
                row.eat_word("the")
                named = []
                while not row.at_end() and not row.at_word("pattern"):
                    named.append(row.next())
                row.expect_word("pattern")
                compiler.end(row)
                pattern_type = base(field_type)
                refinement = compiler.refinements.get(pattern_type)
                pattern = compiler.match_kinds.get(pattern_type)
                expected_name = refinement.word if refinement is not None and refinement.pattern_ref is not None else (pattern.name if pattern is not None else None)
                if not optional or expected_name is None or " ".join(t.low for t in named) != expected_name:
                    row.fail(f'The pattern rule for "{field}" must repeat its declared pattern type and say "if any".', teach="types")
            else:
                row.expect_word("be")
                row.expect_word("between")
                low = compiler.primary(row)
                compiler.need(row, low)
                row.expect_word("and")
                high = compiler.primary(row)
                compiler.need(row, high)
                compiler.end(row)
                expected = base(field_type)
                if low.type != expected or high.type != expected or not low.literal or not high.literal:
                    row.fail(f'The bounds for "{field}" must be fixed values of its declared type ({field_type}).', teach="types")
                lo = Fraction(low.fn(None))
                hi = Fraction(high.fn(None))
                if lo > hi:
                    row.fail(f'The lower bound for "{field}" comes after its upper bound.', teach="types")
                hard.append(HardFieldRule(field, lo, hi, expected, optional))
        elif row.at_words("it", "should"):
            row.next()
            row.next()
            start = row.peek().col
            opening = next((i for i in range(row.i, len(row.toks)) if row.toks[i].is_punct("(")), None)
            if opening is None:
                row.fail('A quality goal needs a threshold, such as "it should be faithful (at least 85%)".')
            description = child.text[start:row.toks[opening].col].strip().rstrip(".")
            row.i = opening
            row.expect_punct("(")
            row.expect_word("at")
            row.expect_word("least")
            threshold = compiler.primary(row)
            compiler.need(row, threshold)
            if threshold.type != "percent" or not threshold.literal:
                row.fail("A quality goal needs a fixed percentage threshold.", threshold.span)
            amount = Fraction(threshold.fn(None))
            row.expect_punct(")")
            compiler.end(row)
            soft.append(SoftFieldRule(description,
                                      f"Does the extracted record {description}? Give your chance.", amount))
        else:
            row.fail('An understanding rule starts with "its <field> must be between" or "it should".')
    if not hard and not soft:
        sentence.fail("Give the understanding type at least one must or should rule.", teach="types")
    kind.understanding_spec = (tuple(hard), tuple(soft))


def understand_ahead(sentence):
    return sentence.at_word("understand")


def understand(compiler, sentence):
    from .compiler import Sentence, base
    from . import _grounded
    from ._semantic_types import SoftGoal, assess_soft
    from .prover import SOpaque, SSeq

    tokens = sentence.toks
    source_start = sentence.i + 1
    as_index = next((i for i, token in enumerate(tokens)
                     if i >= source_start and token.is_word("as")), None)
    if as_index is None or as_index <= source_start:
        sentence.fail('Write "Understand <source> as <record> and let <name> be the result."')
    source_sentence = Sentence(sentence.line, tokens=tokens[source_start:as_index] + [tokens[-1]])
    source = compiler.expr(source_sentence)
    compiler.need(source_sentence, source)
    if not source_sentence.at_end():
        source_sentence.fail('Give one message before "as", then name the kind of record to read.')
    sentence.i = as_index + 1
    sentence.eat_word("a", "an")
    match = compiler.match_noun(sentence, singular_only=True)
    if match is None:
        sentence.fail("Name a record type after 'as'.", sentence.peek())
    kind = compiler.kinds[match[2]]
    if not kind.is_record or not hasattr(kind, "understanding_spec"):
        sentence.fail(f'"{kind.word}" has no understanding rules.', sentence.peek(), teach="types")
    for _ in range(match[1]):
        sentence.next()
    before = set(compiler.scope.names)
    step = _grounded.extract_parsed(compiler, sentence, kind, source, capture_source=True)
    added = [binding for key, binding in compiler.scope.names.items() if key not in before]
    if len(added) != 1:
        sentence.fail("Understand must bind exactly one result name.")
    binding = added[0]
    hard, soft = kind.understanding_spec
    if soft:
        compiler.check_disclosure_sink(sentence, source, "a judge")
        compiler.asking = True
        compiler.record_effect("judge", sentence.line)
    original_step = step

    def run(env):
        source_value = original_step(env)
        value = env.vars[binding.slot]
        for rule in hard:
            grounded = value.field(rule.field)
            found = grounded.field("value") if grounded is not None else None
            if found is None:
                if not rule.optional:
                    raise EnglishError(f'The understood "{rule.field}" is required.', sentence.line,
                                       stage="run", recoverable=True, problem="must rule", teach="unmet_quality")
            elif not rule.low <= Fraction(found) <= rule.high:
                raise EnglishError(f'The understood "{rule.field}" must be between {rule.low} and {rule.high}.',
                                   sentence.line, stage="run", recoverable=True, problem="must rule", teach="unmet_quality")
        if soft:
            detail = "; ".join(f"{key}: {val.field('value') if val is not None else None}"
                                for key, val in value.fields)
            subject = f"Source: {source_value}\nExtracted: {detail}"
            goals = tuple(SoftGoal(rule.description, rule.question, rule.threshold) for rule in soft)
            assess_soft(env.world, subject, goals, sentence.line)

    run.line = sentence.line
    proof_steps = [getattr(step, "sym", None)]
    if hard:
        proof_steps.append(SOpaque("a hard understanding rule can fail", sentence.line))
    if soft:
        proof_steps.append(SOpaque("assessing an empirical quality goal can fail", sentence.line))
    run.sym = SSeq(tuple(proof_steps))
    run.answers = getattr(step, "answers", False)
    run.leaves = getattr(step, "leaves", False)
    return run
