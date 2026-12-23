from __future__ import annotations

import re
from dataclasses import dataclass, fields as dataclass_fields, is_dataclass, replace
from fractions import Fraction


RESULT = "\0understood"


@dataclass(frozen=True)
class MustRule:
    text: str
    holds: object
    sym: object
    fields: tuple
    optional: str = ""


@dataclass(frozen=True)
class SoftFieldRule:
    description: str
    question: str
    threshold: Fraction


def definition_ahead(compiler, sentence, after_name):
    return (sentence.peek(after_name).is_word("is")
            and sentence.peek(after_name + 1).is_word("understood")
            and sentence.line.terminator == ":")


def continued_ahead(sentence):
    return sentence.at_words("it", "is", "understood", "from") and sentence.line.terminator == ":"


def define_last_record(compiler, sentence):
    """It is understood from ...: the rules of the record described just before."""
    records = [kind for kind in compiler.kinds.values()
               if kind.is_record and kind.unit is compiler.unit and not kind.name.startswith("\0")
               and kind.line is not None and kind.line.number < sentence.line.number]
    if not records:
        sentence.fail('"It is understood from" follows the description of a record.', teach="types")
    sentence.next()
    return _define_rules(compiler, sentence, max(records, key=lambda kind: kind.line.number))


def define(compiler, sentence, after_name):
    name_tokens, _plural, _ = compiler._scan_a_def_head(sentence.toks)
    name = " ".join(token.low for token in name_tokens)
    kind_match = compiler.match_noun(sentence, offset=1, singular_only=True)
    if kind_match is None:
        sentence.fail(f'"{name}" must first be described as a record.', name_tokens[0], teach="types")
    kind = compiler.kinds[kind_match[2]]
    if not kind.is_record:
        sentence.fail(f'"{name}" must be a record before its understanding rules are given.', name_tokens[0], teach="types")
    sentence.i = after_name
    return _define_rules(compiler, sentence, kind)


def _define_rules(compiler, sentence, kind):
    from .compiler import Sentence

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
    must = []
    soft = []
    for child in sentence.line.children:
        row = Sentence(child)
        if row.at_words("its"):
            must.append(_must_rule(compiler, row, kind))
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
            row.fail('An understanding rule starts with "its <field> must" or "it should".')
    if not must and not soft:
        sentence.fail("Give the understanding type at least one must or should rule.", teach="types")
    kind.understanding_spec = (tuple(must), tuple(soft))


_PLAIN = (
    (r"^not be\b", "is not"),
    (r"^be equal to\b", "is"),
    (r"^be\b", "is"),
    (r"^match\b", "matches"),
    (r"^(contain|start|end|come)\b", r"\1s"),
    (r"^not (contain|start|end|match)\b", r"does not \1"),
)


def _must_rule(compiler, row, kind):
    """its <field>[, if any,] must <condition>: compiled as a condition on the finished record."""
    from ._fallbacks import _in_place
    from .compiler import Binding, Effects, Scope, Sentence

    row.next()
    found = compiler.match_words(row, kind.fields)
    if found is None:
        row.fail(f'"{row.peek().text}" is not a field of {kind.word}.', row.peek(), teach="types")
    field, count = found
    for _ in range(count):
        row.next()
    optional = row.at_words("if", "any") or (row.peek().is_punct(",") and row.peek(1).is_word("if"))
    if optional:
        row.eat_punct(",")
        row.expect_word("if")
        row.expect_word("any")
        row.eat_punct(",")
    must = row.peek()
    if kind.fields[field].endswith("?") and not optional:
        row.fail(f'The {field} may be missing, so write "its {field}, if any, must ...".', must, teach="types")
    row.expect_word("must")
    wanted = row.line.text[must.end:].strip().rstrip(".")
    named = tuple(dict.fromkeys(
        [field] + [match[0] for i in range(row.i, len(row.toks) - 1) if row.toks[i].is_word("its")
                   for match in (compiler.match_words(row, kind.fields, i - row.i + 1),) if match is not None]))
    predicate = next((re.sub(pattern, plain, wanted) for pattern, plain in _PLAIN if re.match(pattern, wanted)), None)
    if predicate is None:
        row.fail('After "must" comes a condition, such as "be between", "be less than its ...", "contain" or "match".',
                 teach="types")
    binding = Binding(kind.word, kind.name, focus=True, let=False, slot=RESULT)
    scope = Scope(compiler.globals)
    scope.names[RESULT] = binding
    effects = Effects(scope)
    saved = compiler.scope, compiler.present, compiler.line
    compiler.scope = scope
    compiler.present = compiler.present | {("field", ("var", RESULT), name) for name in named}
    try:
        with compiler.recording(effects):
            condition_row = Sentence(_in_place(compiler, f"If its {field} {_pattern_article(compiler, predicate)}:", row.line))
            condition_row.next()
            condition = compiler.condition(condition_row)
            compiler.end(condition_row)
    finally:
        compiler.scope, compiler.present, compiler.line = saved
    if effects.direct_effects or condition.integrity == "opinion":
        row.fail('A "must" rule is checked exactly, so it cannot ask a model or a judge.',
                 hint='Write "it should ... (at least 85%)" for a matter of judgement.', teach="types")
    text = re.sub(r"\bits (" + "|".join(sorted(map(re.escape, kind.fields), key=len, reverse=True)) + r")\b",
                  r'"\1"', row.line.text.strip().replace(", if any,", ""), flags=re.I)
    return MustRule(f"The understood {text}", condition.fn, condition.sym, named, field if optional else "")


def _pattern_article(compiler, predicate):
    """"matches the order code pattern" reads as the condition "matches an order code"."""
    from .compiler import article

    match = re.fullmatch(r"matches (?:the )?(.+?) pattern", predicate)
    return predicate if match is None else f"matches {article(match.group(1))}"


def understand_ahead(sentence):
    return sentence.at_word("understand")


def understand(compiler, sentence):
    from .compiler import Sentence, base
    from . import _grounded
    from ._fallbacks import mark_inferred
    from ._semantic_types import SoftGoal, assess_soft
    from .prover import SSeq, SUnderstood, SVar
    from .runtime import Env, RecordValue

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
    must, soft = kind.understanding_spec

    def broken(env, found):
        """The first must rule the grounded record breaks, as a sentence for the model."""
        values = {name: grounded.field("value") for name, grounded in found.fields}
        checked = Env(env.world.globals)
        checked.vars[RESULT] = RecordValue(kind.name, tuple(values.items()))
        for rule in must:
            missing = next((name for name in rule.fields if values[name] is None), None)
            if missing is not None and missing == rule.optional:
                continue
            if missing is not None:
                return f'The understood "{missing}" is required.'
            if not rule.holds(checked):
                return rule.text
        return None

    before = set(compiler.scope.names)
    step = _grounded.extract_parsed(compiler, sentence, kind, source, capture_source=True, broken=broken)
    added = [binding for key, binding in compiler.scope.names.items() if key not in before]
    if len(added) != 1:
        sentence.fail("Understand must bind exactly one result name.")
    binding = added[0]
    required = {name for rule in must if not rule.optional for name in rule.fields}
    compiler.present = compiler.present | {("field", ("field", ("var", binding.slot), name), "value") for name in required}
    if soft:
        compiler.check_disclosure_sink(sentence, source, "a judge")
        compiler.asking = True
        compiler.record_effect("judge", sentence.line)
    original_step = step

    def run(env):
        source_value = original_step(env)
        value = env.vars[binding.slot]
        mark_inferred(env, binding.slot)
        if soft:
            detail = "; ".join(f"{key}: {val.field('value') if val is not None else None}"
                                for key, val in value.fields)
            subject = f"Source: {source_value}\nExtracted: {detail}"
            goals = tuple(SoftGoal(rule.description, rule.question, rule.threshold) for rule in soft)
            assess_soft(env.world, subject, goals, sentence.line)

    run.line = sentence.line
    proof_steps = [getattr(step, "sym", None)]
    if must:
        outer = compiler.kinds[binding.type]
        result = SVar(binding.slot, binding.name, binding.type)
        proof_steps.append(SUnderstood(
            binding.slot, "a hard understanding rule can fail", sentence.line,
            tuple((name, base(kind.fields[name])) for name in sorted(required)),
            tuple(_about_result(rule.sym, result, outer) for rule in must if not rule.optional and rule.sym is not None)))
    if soft:
        proof_steps.append(SUnderstood(
            binding.slot, "assessing an empirical quality goal can fail", sentence.line))
    run.sym = SSeq(tuple(proof_steps))
    run.answers = getattr(step, "answers", False)
    run.leaves = getattr(step, "leaves", False)
    return run


def _about_result(node, result, outer):
    """A must rule's condition, said of the grounded result instead of the plain record."""
    from .prover import SField, SVar

    if isinstance(node, SField) and isinstance(node.target, SVar) and node.target.slot == RESULT:
        return SField(SField(result, node.prop, outer.fields[node.prop]), "value", node.type_)
    if isinstance(node, tuple):
        return tuple(_about_result(part, result, outer) for part in node)
    if is_dataclass(node) and type(node).__module__ == SField.__module__:
        return replace(node, **{each.name: _about_result(getattr(node, each.name), result, outer)
                                for each in dataclass_fields(node)})
    return node
