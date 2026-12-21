from __future__ import annotations

from dataclasses import dataclass

@dataclass(frozen=True)
class JudgedAdjective:
    name: str
    kind: str
    criteria: tuple[str, ...]
    unit: object
    line: object

def definition_ahead(c, s):
    if s.line.terminator != ":" or not s.peek().is_word("a", "an"):
        return False
    return any(s.toks[i].is_word("is") and s.toks[i + 2].is_word("according")
               and s.toks[i + 3].is_word("to") and s.toks[i + 4].is_word("a")
               and s.toks[i + 5].is_word("judge") and s.toks[i + 6].is_word("when")
               for i in range(2, len(s.toks) - 7))


def define(c, s):
    s.next()
    kind = c.read_kind(s)
    s.expect_word("is", teach="adjective_form")
    name = s.next()
    if name.kind != "WORD":
        s.fail("A judged adjective needs one name, such as suspicious.", name, teach="adjective_form")
    s.expect_word("according", teach="judge_form")
    s.expect_word("to", teach="judge_form")
    s.expect_word("a", teach="judge_form")
    s.expect_word("judge", teach="judge_form")
    s.expect_word("when", teach="judge_form")
    c.end(s)
    c.adjective_is_free(s, name)
    earlier = kind.adjectives.clash(name.low, c.unit)
    if earlier is not None:
        s.fail(f'"{name.text}" is already an automatic adjective of {kind.word}.', name, teach="taken")
    criteria = []
    for line in s.line.children:
        from .compiler import Sentence
        row = Sentence(line)
        value = row.next()
        if value.kind != "STRING" or not row.at_end():
            row.fail('Each rubric line is one quoted criterion, such as "It asks for confidential information."',
                     teach="judge_form")
        if not value.value.strip():
            row.fail("A rubric criterion cannot be empty.", value, teach="judge_form")
        criteria.append(value.value.strip())
    if not criteria:
        s.fail("A judged adjective needs at least one quoted rubric criterion.", teach="judge_form")
    registry = _registry(c, kind)
    if registry.clash(name.low, c.unit) is not None:
        s.fail(f'"{name.text}" is already defined as a judged adjective of {kind.word}.', name, teach="taken")
    definition = JudgedAdjective(name.low, kind.name, tuple(criteria), c.unit, s.line)
    registry[name.low] = definition
    c.declare("judged adjective", name.low, s.line, (name.col, name.end - name.col),
              lambda: True, of=kind.word)
    c.adjective_names.add(name.low)


def judge_ahead(c, s):
    return s.peek().is_word("judge") and s.peek(1).is_word("whether")


def judge(c, s):
    from .compiler import Expr, Sentence, base, is_opt
    from .prover import SConst, SJudge, SSeq, SVar

    usage = ('Write: Judge whether <subject> is <judged adjective> and set <the same subject>\'s judged '
             '<adjective> to the assessment.')
    if "judge" in c.procs:
        s.fail('This could be your verb "judge" or an assessment request. Rename the verb so the sentence reads one way.',
               s.peek(), teach="ambiguous_name")
    s.next()
    s.expect_word("whether", hint=usage, teach="judge_form")
    match = None
    for index in range(s.i + 1, len(s.toks) - 4):
        if not s.toks[index].is_word("is") or not s.toks[index + 2].is_word("and") \
                or not s.toks[index + 3].is_word("set"):
            continue
        definition = _definition_for_name(c, s.toks[index + 1].low)
        if definition is not None:
            match = (index, definition)
            break
    if match is None:
        s.fail('After "Judge whether <subject> is", write a declared judged adjective.', hint=usage, teach="judge_form")
    split, definition = match
    subject_tokens = s.toks[s.i:split]
    subject_sentence = Sentence(s.line, list(subject_tokens) + [s.toks[-1]])
    subject = c.expr(subject_sentence)
    c.need(subject_sentence, subject)
    c.end(subject_sentence)
    if subject.type not in c.kinds:
        s.fail_span(f'This judged adjective belongs to a kind of thing, not {c.describe(subject.type)}.',
                    (subject_tokens[0].col, subject_tokens[-1].end), teach="judge_form")
    definition = semantic_for(c, subject.type, s.toks[split + 1].low)
    if definition is None:
        s.fail_span(f'No judged adjective called "{s.toks[split + 1].text}" is defined for {c.describe(subject.type)}.',
                    (subject_tokens[0].col, subject_tokens[-1].end), teach="judge_form")
    tail = s.toks[split + 4:-1]
    possessive = next((i for i, token in enumerate(tail) if token.kind == "POS"), None)
    if possessive is None:
        s.fail('After "and set", repeat the subject, then name its judged assessment field.', hint=usage,
               teach="judge_form")
    owner_tokens = tail[:possessive]
    if tuple(t.low for t in owner_tokens) != tuple(t.low for t in subject_tokens):
        s.fail('The subject named after "set" must be the same subject that was judged.',
               owner_tokens[0] if owner_tokens else s.peek(), hint=usage, teach="judge_form")
    after = tail[possessive + 1:]
    if len(after) < 5 or [token.low for token in after[-3:]] != ["to", "the", "assessment"] \
            or not after[0].is_word("judged"):
        s.fail('After the subject\'s possessive, write "judged <name> to the assessment".',
               after[0] if after else s.peek(), hint=usage, teach="judge_form")
    field_name = " ".join(token.low for token in after[:-3])
    found = c.getter(subject.type, field_name)
    if found is None:
        s.fail(f'{c.kinds[subject.type].word.capitalize()} needs a "{field_name} (percent, if any)" field to cache this judgement.',
               owner_tokens[0], hint=f'Add: "A {c.kinds[subject.type].word} has a {field_name} (percent, if any)."',
               teach="unknown_property")
    field_type = found[0]
    if not (is_opt(field_type) and base(field_type) == "percent"):
        s.fail(f'The "{field_name}" field must be a percentage that may be nothing before it is judged.',
               owner_tokens[0], teach="types")
    if subject.type != definition.kind:
        derived = semantic_for(c, subject.type, definition.name)
        if derived is None:
            s.fail(f'This judged adjective is not visible for {c.kinds[subject.type].word}.',
                   owner_tokens[0], teach="shared")
    c.no_change_here(s, "ask for a judgement")
    if not (subject.protected and not c.is_value_protected(subject)
            and subject.protected_from == c._protected_reason_for_type(subject.type)):
        c.check_disclosure_sink(s, subject, "a judge")
    c.record_effect("judge", s.line)
    target = c.member_expr(subject, field_name)
    c.check_target(s, target)
    slot = f"\0judged-adjective:{c.uid()}"
    value = Expr("percent", lambda env, slot=slot: env.vars[slot])
    value.text = "the assessment"
    value.span = (after[-1].col, after[-1].end)
    value.sym = SVar(slot, "the assessment", "percent")
    value.integrity = "opinion"
    value.integrity_from = "a judged adjective"
    previous = getattr(c, "_judged_write_field", None)
    c._judged_write_field = (c.kinds[subject.type].name, field_name)
    try:
        assign = c.finish_assignment(s, target, value, value)
    finally:
        c._judged_write_field = previous
    from .compiler import thing_state
    from .runtime import alive
    subject_fn = subject.fn
    kind = c.kinds[subject.type]
    public_fields = [(name, c.runtime_type(field_type)) for name, field_type in kind.fields.items()
                     if name not in kind.private_fields and not name.startswith("judged ")
                     and not c.type_contains_protected(field_type)]

    def state_fn(env):
        return thing_state(alive(subject_fn(env)), kind.word, public_fields)

    question = f"How likely is this {c.kinds[definition.kind].word} to be {definition.name}?\n" + \
        "\n".join(f"- {criterion}" for criterion in definition.criteria)
    text_state = " ".join(t.low if t.kind == "WORD" else t.text for t in subject_tokens)
    state_sym = subject.sym
    s.i = len(s.toks) - 1
    c.end(s)

    def step(env):
        from .compiler import ask_judge, no_model
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        answer = ask_judge(world, question, state_fn(env), None)
        env.vars[slot] = answer[0]
        assign(env)

    step.line = s.line
    step.sym = SSeq((SJudge(slot, None, "the assessment", None, SConst(question, "text"), state_sym,
                            question, text_state, None, False, s.line), assign.sym))
    c.asking = True
    return step


def refuse_implicit(c, s, token, kind):
    definition = semantic_for(c, kind, token.low)
    if definition is not None:
        s.fail(f'"{token.text}" is judged by a model, not worked out automatically. Call "Judge whether ... is '
               f'{token.text}" first, then read its cached judged assessment field.', token,
               teach="judge_form")


def is_cached_field(c, kind, field):
    found = c.getter(kind.name, field)
    if not field.startswith("judged ") or found is None:
        return False
    from .compiler import base, is_opt
    return is_opt(found[0]) and base(found[0]) == "percent"


def refuses_manual_write(c, s, target):
    if target.target is None or target.target[0] != "field":
        return
    _, _, name, kind = target.target
    if is_cached_field(c, kind, name) and getattr(c, "_judged_write_field", None) != (kind.name, name):
        s.fail_span(f'{cap(kind.word)}\'s {name} is a cached judgement. Set it by explicitly judging the subject.',
                    target.span, teach="judge_form")


def semantic_for(c, kind, name):
    for ancestor in c.ancestors(kind):
        if ancestor not in c.kinds:
            continue
        for definition in _registry(c, c.kinds[ancestor]).values():
            if definition.name == name:
                return definition
    return None


def _definition_for_name(c, name):
    return next((definition for kind in c.kinds
                 for definition in _registry(c, c.kinds[kind]).values()
                 if definition.name == name), None)


def _registry(c, kind):
    from .compiler import View
    registry = getattr(kind, "judged_adjectives", None)
    if registry is None:
        registry = View(lambda name, definition: c.can_see(definition.unit, name), c.index_words)
        kind.judged_adjectives = registry
    return registry


def cap(text):
    return text[:1].upper() + text[1:]
