from fractions import Fraction

from .runtime import ESSet


def _sentence(line, tokens):
    from .compiler import Sentence
    return Sentence(line, tokens)


def _clause_start(tokens, start):
    depth = 0
    for i in range(start, len(tokens) - 1):
        tok = tokens[i]
        if tok.is_punct("("):
            depth += 1
        elif tok.is_punct(")"):
            depth = max(0, depth - 1)
        if depth:
            continue
        if (tok.is_word("with") and tokens[i + 1].is_word("at") and tokens[i + 2].is_word("least")):
            return i
        if tok.is_word("and") and tokens[i + 1].is_word("let", "set"):
            return i
    return len(tokens) - 1


def _read_subject(c, s, usage):
    start = s.i
    end = _clause_start(s.toks, start)
    bounded = _sentence(s.line, s.toks[start:end] + [s.toks[-1]])
    value = c.state_value(bounded, usage, "judge_form", sink_name="a judge")
    if not bounded.at_end():
        bounded.fail("This part is not a value that can be recognized.", teach="judge_form")
    state_tokens = tuple(t.low if t.kind == "WORD" else t.text for t in s.toks[start:end])
    s.i = end
    return value, state_tokens


def _read_percent(s, usage, what):
    tok = s.peek()
    if tok.kind == "PERCENT":
        s.next()
        value = tok.value
    elif tok.kind == "NUMBER" and s.peek(1).is_punct("%"):
        s.next()
        s.next()
        value = tok.value
    else:
        s.fail(f'After "{what}" comes a percentage, such as 65%.', tok, hint=usage, teach="judge_form")
    value = Fraction(value)
    high = 1 if tok.kind == "PERCENT" else 100
    if not 0 <= value <= high:
        s.fail("A confidence or margin threshold must be between 0% and 100%.", tok, teach="types")
    return value if tok.kind == "PERCENT" else value / 100


def _read_reply(c, s, usage, result_type, taken=None):
    s.eat_word("the")
    toks = []
    while s.peek().kind == "WORD" and not s.at_word("be"):
        toks.append(s.next())
    if not toks:
        s.fail('After "and let" comes a name for the result.', hint=usage, teach="judge_form")
    c.check_new_name(s, toks, "a name")
    name = " ".join(t.low for t in toks)
    if name == taken:
        s.fail(f'"{name}" already means something here.', toks[0], teach="taken")
    c.name_is_new(s, name, toks[0], local=c.scope is not c.globals,
                  hint="Choose a new name for the result.")
    c.not_an_adjective(s, toks, "the name of a variable")
    annotation = None
    if s.eat_punct("("):
        type_tok = s.peek()
        annotation = c.bracket_type(s)
    else:
        type_tok = toks[0]
    if annotation is not None and annotation != result_type:
        if result_type.endswith("?") and annotation == result_type[:-1]:
            s.fail(
                'Because the result may be uncertain, write "(sentiment, if any)" (or omit the type to infer it, or include "unknown" in sentiment).',
                type_tok,
                hint=f'Write "({result_type})" or omit the type to infer it.',
                teach="types",
            )
        if not c.fits(result_type, annotation):
            s.fail(f'The result of recognition is {c.describe(result_type)}, not {c.describe(annotation)}.',
                   type_tok, hint="Omit the type to infer it, or write the inferred type.", teach="judge_form")
    c.kind_named(s, name, annotation or result_type, (toks[0].col, toks[-1].end), "variable")
    return name, toks, annotation or result_type


def _read_likelihood(c, s, usage, result_name):
    s.expect_word("and", hint=usage, teach="judge_form")
    s.eat_word("let")
    name, toks, type_ = _read_reply(c, s, usage, "percent", taken=result_name)
    s.expect_word("be", hint=usage, teach="judge_form")
    s.expect_word("the", hint=usage, teach="judge_form")
    s.expect_word("likelihood", hint=usage, teach="judge_form")
    return name, toks


def recognize(c, s):
    usage = ('For example: "Recognize the sentiment of a note with at least 65% confidence '
             'and let mood be the result."')
    s.expect_word("recognize", hint=usage, teach="judge_form")
    if "recognize" in c.procs:
        s.fail('This could be your verb "recognize" or a recognition request.', s.toks[0],
               hint='Rename your verb "recognize" so each sentence reads one way.', teach="ambiguous_name")
    c.no_change_here(s, "ask for recognition")
    if s.eat_word("whether"):
        return _recognize_taught_concept(c, s, usage)
    multi = bool(s.eat_word("all"))
    if multi:
        s.expect_word("applicable", hint=usage, teach="judge_form")
        key_by_plural = {cs.plural: cs.name for cs in c.choice_names.values() if cs.plural}
        match = c.match_words(s, key_by_plural)
        if match is None:
            s.fail("After \"all applicable\" comes the plural name of a declared choice set.",
                   hint='For example: "Recognize all applicable topics in this note ...".', teach="judge_form")
        cset = c.choice_sets[key_by_plural[match[0]]]
        for _ in range(match[1]):
            s.next()
        s.expect_word("in", hint=usage, teach="judge_form")
    else:
        s.expect_word("the", hint=usage, teach="judge_form")
        found = c.match_choice_set(s)
        if found is None:
            s.fail('After "Recognize the" comes a declared choice set.', hint=usage, teach="judge_form")
        cset, count = found
        for _ in range(count):
            s.next()
        s.expect_word("of", hint=usage, teach="judge_form")

    state_fn, state_tokens = _read_subject(c, s, usage)
    threshold = Fraction(1, 2) if multi else Fraction(0)
    margin = None
    if s.at_words("with", "at", "least"):
        for _ in range(3):
            s.next()
        threshold = _read_percent(s, usage, "least")
        s.expect_word("confidence", hint=usage, teach="judge_form")
        if s.at_words("and", "a", "margin", "of", "at", "least"):
            for _ in range(6):
                s.next()
            margin = _read_percent(s, usage, "least")
            if multi:
                s.fail('"Recognize all applicable" uses a confidence threshold for each choice and cannot use a margin.',
                       teach="judge_form")

    c.record_effect("judge", s.line)
    confidence_given = threshold > 0 or margin is not None
    has_unknown = "unknown" in cset.choices
    inferred_type = (cset.name if not confidence_given or has_unknown else cset.name + "?")
    if multi:
        from .compiler import SET
        inferred_type = SET + cset.name
    s.expect_word("and", hint=usage, teach="judge_form")
    result_name = None
    result_toks = None
    result_type = inferred_type
    target = None
    if s.eat_word("let"):
        result_name, result_toks, result_type = _read_reply(c, s, usage, inferred_type)
        s.expect_word("be", hint=usage, teach="judge_form")
        s.expect_word("the", hint=usage, teach="judge_form")
        s.expect_word("result", hint=usage, teach="judge_form")
    elif s.eat_word("set"):
        target = c.target(s)
        s.expect_word("to", hint=usage, teach="judge_form")
        s.expect_word("the", hint=usage, teach="judge_form")
        s.expect_word("result", hint=usage, teach="judge_form")
        if not c.fits(inferred_type, target.declared):
            s.fail_span(f'The recognition result is {c.describe(inferred_type)}, but {target.text} is {c.describe(target.declared)}.',
                        target.span, teach="fit")
        result_name = target.text
    else:
        s.fail('After "and" write "let <name> be the result" or "set <target> to the result".',
               hint=usage, teach="judge_form")
    likelihood = None
    if s.at_words("and", "let") and result_toks is not None:
        if multi:
            s.fail('"Recognize all applicable" does not return one likelihood; omit the likelihood clause.',
                   s.peek(), teach="judge_form")
        likelihood = _read_likelihood(c, s, usage, result_name)
    elif s.at_words("and", "set"):
        s.fail('The result can be set only once.', s.peek(), teach="judge_form")
    c.end(s)

    result_slot = c.bind_reply(s, result_name, result_toks, result_type, "recognition by a judge",
                               integrity="opinion", integrity_from="a judge") if target is None else f"\0recognize:{c.uid()}"
    target_step = None
    if target is not None:
        from .compiler import Expr
        from .prover import SVar
        result_expr = Expr(inferred_type, lambda env, slot=result_slot: env.vars[slot])
        result_expr.text = "the recognition result"
        result_expr.span = target.span
        result_expr.sym = SVar(result_slot, result_name, inferred_type)
        result_expr.integrity = "opinion"
        result_expr.integrity_from = "a judge"
        target_step = c.finish_assignment(s, target, result_expr, result_expr)
    likelihood_slot = None
    if likelihood is not None:
        likelihood_slot = c.bind_reply(s, likelihood[0], likelihood[1], "percent", "recognition by a judge",
                                       integrity="opinion", integrity_from="a judge")
        c.present = c.present | {c.chance_key(("var", likelihood_slot))}
    c.asking = True

    def prepare(env):
        return state_fn(env)

    def finish_single(env, distribution):
        ordered = [(display, Fraction(distribution[display])) for display in cset.displays]
        ranked = sorted(enumerate(ordered), key=lambda row: (-row[1][1], row[0]))
        best, best_chance = ranked[0][1]
        second = ranked[1][1][1] if len(ranked) > 1 else Fraction(0)
        accepted = best_chance >= threshold and (margin is None or best_chance - second >= margin)
        found = best if accepted else (cset.displays[cset.choices.index("unknown")] if has_unknown else None)
        if result_slot is not None:
            env.vars[result_slot] = found
        if target_step is not None:
            target_step(env)
        if likelihood_slot is not None:
            env.vars[likelihood_slot] = best_chance

    if multi:
        def step(env):
            from .compiler import judgement_group
            from .compiler import judge_request
            requests = []
            state = prepare(env)
            for index, display in enumerate(cset.displays):
                meaning = cset.meanings.get(cset.choices[index])
                question = f'Does this concern "{display}"?'
                if meaning:
                    question += f" This means {meaning}."
                request = judge_request(question, state, None)
                child = _binary_step(request, state_tokens, threshold, s.line)
                requests.append(child)
            grouped = judgement_group(requests)
            grouped(env)
            picked = [env.vars.pop(child._recognize_flag) for child in requests if hasattr(child, "_recognize_flag")]
            env.vars[result_slot] = ESSet(display for display, include in zip(cset.displays, picked) if include)
            if target_step is not None:
                target_step(env)

        recognize_sym = _recognize_sym(result_slot, result_name, result_type, tuple(cset.displays), threshold,
                                       margin, True, likelihood_slot, s.line)
        if target_step is not None:
            from .prover import SSeq
            step.sym = SSeq((recognize_sym, getattr(target_step, "sym", None)))
        else:
            step.sym = recognize_sym
        step.line = s.line
        return step

    def step(env):
        from .compiler import ask_judge_distribution, no_model
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        distribution = ask_judge_distribution(world, f"Which {cset.word} best describes this?", prepare(env), cset)
        finish_single(env, distribution)

    recognize_sym = _recognize_sym(result_slot, result_name, result_type, tuple(cset.displays), threshold,
                                   margin, False, likelihood_slot, s.line)
    if target_step is not None:
        from .prover import SSeq
        step.sym = SSeq((recognize_sym, getattr(target_step, "sym", None)))
    else:
        step.sym = recognize_sym
    return step


def _recognize_taught_concept(c, s, usage):
    """Recognize whether a typed subject fits a named, explicitly taught concept."""
    entries = c.concepts.every() if hasattr(c.concepts, "every") else c.concepts.items()
    visible = [(str(name).casefold(), concept) for name, concept in entries]
    # Find a concept name immediately after the predicate's ``is``. Match the
    # longest known name first so multiword names stay unambiguous.
    match = None
    is_index = None
    end_index = None
    names = sorted(visible, key=lambda pair: len(pair[0].split()), reverse=True)
    for pos in range(s.i, len(s.toks) - 1):
        if not s.toks[pos].is_word("is"):
            continue
        for name, concept in names:
            words = name.split()
            candidate = s.toks[pos + 1:pos + 1 + len(words)]
            if len(candidate) == len(words) and all(
                tok.kind == "WORD" and tok.low == word for tok, word in zip(candidate, words)
            ):
                following = pos + 1 + len(words)
                if following < len(s.toks) - 1 and not (
                    s.toks[following].is_word("with") or
                    s.toks[following].is_word("and")
                ):
                    continue
                match, is_index, end_index = concept, pos, following
                break
        if match is not None:
            break
    if match is None:
        s.fail('After "Recognize whether" write a subject, "is", and a declared taught concept.',
               hint='For example: "Recognize whether the message is urgent with at least 75% confidence and let urgent be the result."',
               teach="judge_form")

    subject_tokens = s.toks[s.i:is_index]
    if not subject_tokens:
        s.fail('After "Recognize whether" comes the subject to be judged.', teach="judge_form")
    bounded = _sentence(s.line, subject_tokens + [s.toks[-1]])
    subject = c.state_value(bounded, usage, "judge_form", sink_name="a judge")
    if not bounded.at_end():
        bounded.fail("This part is not a value that can be recognized.", teach="judge_form")
    expected_kind = match.subject_kind.casefold()
    subject_sym = c.last_state_sym
    subject_type = getattr(subject_sym, "type_", None)
    if subject_type is None:
        s.fail("This subject has no type that a judge can recognize.", teach="judge_form")
    if not c.fits(subject_type, expected_kind):
        s.fail(f'The taught concept "{match.name}" is for {c.describe(expected_kind)}, not {c.describe(subject_type)}.',
               teach="judge_form")
    s.i = end_index

    threshold = Fraction(1, 2)
    if s.at_words("with", "at", "least"):
        for _ in range(3):
            s.next()
        threshold = _read_percent(s, usage, "least")
        s.expect_word("confidence", hint=usage, teach="judge_form")
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    result_name, result_toks, _ = _read_reply(c, s, usage, "yes or no")
    s.expect_word("be", hint=usage, teach="judge_form")
    s.expect_word("the", hint=usage, teach="judge_form")
    s.expect_word("result", hint=usage, teach="judge_form")
    likelihood = None
    if s.at_words("and", "let"):
        likelihood = _read_likelihood(c, s, usage, result_name)
    c.end(s)
    result_slot = c.bind_reply(s, result_name, result_toks, "yes or no", "recognition by a judge",
                               integrity="opinion", integrity_from=f'the judge of "{match.name}"')
    likelihood_slot = None
    if likelihood is not None:
        likelihood_slot = c.bind_reply(s, likelihood[0], likelihood[1], "percent", "recognition by a judge",
                                       integrity="opinion", integrity_from=f'the judge of "{match.name}"')
        c.present = c.present | {c.chance_key(("var", likelihood_slot))}
    c.record_effect("judge", s.line)
    c.asking = True

    question = match.judge_question()
    subject_text = " ".join(tok.low if tok.kind == "WORD" else tok.text for tok in subject_tokens)

    def step(env):
        from .compiler import ask_judge, no_model
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        answer = ask_judge(world, match.judge_question(), subject(env), None)
        score = Fraction(answer[0])
        env.vars[result_slot] = score >= threshold
        if likelihood_slot is not None:
            env.vars[likelihood_slot] = score

    from .prover import SConst, SJudge
    step.sym = SJudge(result_slot, likelihood_slot, result_name,
                      likelihood[0] if likelihood is not None else None,
                      SConst(question, "text"), subject_sym, question, subject_text,
                      None, False, s.line)
    step.line = s.line
    return step


def _binary_step(request, state_tokens, threshold, line):
    from .compiler import ask_judge

    flag = f"\0recognize:{id(request)}"

    def prepare(env):
        return request

    def finish(env, answer):
        env.vars[flag] = answer[0] >= threshold

    def step(env):
        request_now = prepare(env)
        answer = ask_judge(env.world, request_now["question"], request_now["state"], None)
        finish(env, answer)

    step.judging = {"state": (state_tokens, None), "sets": [flag], "reads": set(), "prepare": prepare, "finish": finish}
    step.sym = None
    step.line = line
    step._recognize_flag = flag
    return step


def _recognize_sym(slot, name, result_type, choices, threshold, margin, multi, likelihood_slot, line):
    from .prover import SRecognize
    return SRecognize(slot, name, result_type, choices, threshold, margin, multi, likelihood_slot, line)


def recognize_ahead(c, s):
    if not s.at_word("recognize"):
        return False
    candidate = (s.at_words("recognize", "the") or s.at_words("recognize", "all", "applicable")
                 or s.at_words("recognize", "whether"))
    if candidate and "recognize" in c.procs:
        s.fail('This could be your verb "recognize" or a recognition request.', s.toks[0],
               hint='Rename your verb "recognize" so each sentence reads one way.', teach="ambiguous_name")
    return candidate
