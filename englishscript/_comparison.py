from __future__ import annotations

from fractions import Fraction

from .lexer import EnglishError
from ._recognize import _read_likelihood, _read_percent, _read_reply
from ._scales import AnchoredScale, expected_value


MAX_RANK_ITEMS = 250


def compare_ahead(c, s):
    return s.peek().is_word("compare") and any(
        s.toks[index].is_word("by") for index in range(s.i + 1, len(s.toks) - 1)
    )


def rank_ahead(c, s):
    return s.peek().is_word("rank") and any(
        s.toks[index].is_word("by") for index in range(s.i + 1, len(s.toks) - 1)
    )


def compare(c, s):
    from .compiler import judgement_group
    from .prover import SCompareResult, SSeq

    usage = 'Write: Compare <first item> and <second item> by "<criterion>" and let <winner> be the result.'
    if "compare" in c.procs:
        s.fail('This could be your verb "compare" or a comparison request. Rename the verb so the sentence reads one way.',
               s.toks[0], teach="ambiguous_name")
    s.next()
    c.no_change_here(s, "ask for a comparison")
    by_index = next((index for index in range(s.i, len(s.toks) - 1)
                     if s.toks[index].is_word("by")), None)
    if by_index is None:
        s.fail('After the two items comes "by" and the criterion.', hint=usage, teach="judge_form")
    candidates = []
    for split in range(s.i + 1, by_index):
        if not s.toks[split].is_word("and"):
            continue
        try:
            first = _expression(c, s.line, s.toks[s.i:split])
            second = _expression(c, s.line, s.toks[split + 1:by_index])
        except Exception:
            continue
        if first.type == second.type:
            candidates.append((split, first, second))
    if len(candidates) != 1:
        if candidates:
            s.fail('The two items in "Compare" have more than one possible division. Put each item in its own value first.',
                   teach="judge_form")
        s.fail('Both values in "Compare" must have the same type.', teach="judge_form")
    split, first, second = candidates[0]
    if first.type != second.type:
        s.fail('Both values in "Compare" must have the same type.', teach="judge_form")
    c.check_disclosure_sink(s, first, "a judge")
    c.check_disclosure_sink(s, second, "a judge")
    criterion_start = by_index + 1
    clause_end = _clause_end(s.toks, criterion_start, ("with", "a", "margin"), ("and", "let"))
    criterion = _expression(c, s.line, s.toks[criterion_start:clause_end])
    if not c.fits(criterion.type, "text"):
        s.fail_span("A comparison criterion is text.", criterion.span, teach="judge_form")
    margin = None
    cursor = clause_end
    if s.toks[cursor].is_word("with"):
        s.i = cursor
        for word in ("with", "a", "margin", "of", "at", "least"):
            s.expect_word(word, hint=usage, teach="judge_form")
        margin = _read_percent(s, usage, "least")
        cursor = s.i
    s.i = cursor
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    result_type = first.type + "?"
    result_name, result_toks, _ = _read_reply(c, s, usage, result_type)
    s.expect_word("be", hint=usage, teach="judge_form")
    s.expect_word("the", hint=usage, teach="judge_form")
    if not s.eat_word("result", "verdict"):
        s.fail('After "be the" write "result" or "verdict".', hint=usage, teach="judge_form")
    likelihood = None
    if s.at_words("and", "let"):
        likelihood = _read_likelihood(c, s, usage, result_name)
    c.end(s)
    c.record_effect("judge", s.line)
    result_slot = c.bind_reply(s, result_name, result_toks, result_type, "comparison by a judge",
                               integrity="opinion", integrity_from="a judge")
    likelihood_slot = None
    if likelihood is not None:
        likelihood_slot = c.bind_reply(s, likelihood[0], likelihood[1], "percent", "comparison by a judge",
                                       integrity="opinion", integrity_from="a judge")
        c.present = c.present | {c.chance_key(("var", likelihood_slot))}
    c.asking = True
    cset = _binary_choice_set(c.unit, s.line)
    question = criterion.fn(None) if criterion.literal else criterion.text
    prompt = f"Choose the item that better satisfies this criterion: {question}"
    prefix = c.uid()

    def forward_state(env):
        left = _render(c, first.fn(env), first.type)
        right = _render(c, second.fn(env), second.type)
        return f"First item:\n{left}\n\nSecond item:\n{right}"

    def reversed_state(env):
        left = _render(c, second.fn(env), second.type)
        right = _render(c, first.fn(env), first.type)
        return f"First item:\n{left}\n\nSecond item:\n{right}"

    slots = (f"\0compare:{prefix}:0", f"\0compare:{prefix}:1")
    children = [
        _judge_child(prompt, forward_state, (), cset, slots[0], s.line, False),
        _judge_child(prompt, reversed_state, (), cset, slots[1], s.line, False),
    ]
    grouped = judgement_group(children)

    def step(env):
        from .compiler import no_model
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        grouped(env)
        first_value, second_value = first.fn(env), second.fn(env)
        preferred_first = debiased_first_probability(env.vars.pop(slots[0]), env.vars.pop(slots[1]))
        separation = abs(2 * preferred_first - 1)
        winner = None if separation == 0 or margin is not None and separation < margin else (
            first_value if preferred_first >= Fraction(1, 2) else second_value
        )
        env.vars[result_slot] = winner
        if likelihood_slot is not None:
            env.vars[likelihood_slot] = max(preferred_first, 1 - preferred_first)

    step.line = s.line
    step.sym = SSeq((grouped.sym, SCompareResult(first.sym, second.sym, result_slot, result_type)))
    return step


def rank(c, s):
    from .prover import SRank

    usage = 'Write: Rank <list> by "<criterion>" and let <ordered> be the result.'
    if "rank" in c.procs:
        s.fail('This could be your verb "rank" or a ranking request. Rename the verb so the sentence reads one way.',
               s.toks[0], teach="ambiguous_name")
    s.next()
    c.no_change_here(s, "ask for a ranking")
    by_index = next((index for index in range(s.i, len(s.toks) - 1)
                     if s.toks[index].is_word("by")), None)
    if by_index is None:
        s.fail('After the list comes "by" and the criterion.', hint=usage, teach="judge_form")
    values = _ranked_values(c, s, s.toks[s.i:by_index])
    from .compiler import is_list, item_type
    if not is_list(values.type):
        s.fail_span('"Rank" expects a list of items.', values.span, teach="judge_form")
    c.check_disclosure_sink(s, values, "a judge")
    element_type = item_type(values.type)
    criterion = _expression(c, s.line, s.toks[by_index + 1:_clause_end(s.toks, by_index + 1, ("and", "let"))])
    if not c.fits(criterion.type, "text"):
        s.fail_span("A ranking criterion is text.", criterion.span, teach="judge_form")
    cursor = _clause_end(s.toks, by_index + 1, ("and", "let"))
    s.i = cursor
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    result_name, result_toks, _ = _read_reply(c, s, usage, values.type)
    s.expect_word("be", hint=usage, teach="judge_form")
    s.expect_word("the", hint=usage, teach="judge_form")
    if not s.eat_word("result", "verdict"):
        s.fail('After "be the" write "result" or "verdict".', hint=usage, teach="judge_form")
    c.end(s)
    c.record_effect("judge", s.line)
    result_slot = c.bind_reply(s, result_name, result_toks, values.type, "ranking by a judge",
                               integrity="opinion", integrity_from="a judge")
    c.asking = True
    score_scale = AnchoredScale.define("ranking score", 0, 1,
                                       ((0, "fits the criterion least"), (1, "fits the criterion most")),
                                       unit=c.unit, line=s.line)
    question = criterion.fn(None) if criterion.literal else criterion.text
    prefix = c.uid()

    def step(env):
        from .compiler import judgement_group, no_model
        world = env.world
        original = tuple(values.fn(env))
        if len(original) > MAX_RANK_ITEMS:
            raise EnglishError(
                f"The ranking has more than {MAX_RANK_ITEMS} items to judge; no items were sent to a judge.",
                s.line, stage="run", recoverable=True, problem="a scan limit", teach="scan_limit",
            )
        if not original:
            env.vars[result_slot] = original
            return
        if len(original) == 1:
            env.vars[result_slot] = original
            return
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        prompt = f"Score how well this item satisfies this criterion: {question}"
        cset = score_scale.choice_set()
        slots = []
        children = []
        for index, item in enumerate(original):
            state = _render(c, item, element_type)
            slot = f"\0rank:{prefix}:{index}"
            child = _judge_child(prompt, lambda _env, state=state: state, (), cset, slot, s.line, True)
            slots.append(slot)
            children.append(child)
        judgement_group(children)(env)
        grades = [expected_value(score_scale, env.vars.pop(slot)) for slot in slots]
        order = sorted(range(len(original)), key=lambda index: (-grades[index], index))
        if len(order) != len(original) or set(order) != set(range(len(original))):
            raise EnglishError("The ranking did not preserve every input item exactly once.", s.line,
                               stage="run", teach="model_fault")
        env.vars[result_slot] = tuple(original[index] for index in order)

    step.line = s.line
    step.sym = SRank("the order returned by Rank", s.line,
                     (values.sym,) if values.sym is not None else (),
                     source=values.sym, target_slot=result_slot, target_type=values.type)
    return step


def debiased_first_probability(first_distribution, reversed_distribution):
    first_total = sum(first_distribution.values(), Fraction())
    reverse_total = sum(reversed_distribution.values(), Fraction())
    if first_total <= 0 or reverse_total <= 0:
        from .compiler import bad_judgement
        raise bad_judgement("a chance greater than 0 for at least one choice in each ordering",
                            (first_distribution, reversed_distribution))
    first_support = first_distribution.get("first", Fraction()) / first_total
    reverse_support = reversed_distribution.get("second", Fraction()) / reverse_total
    return (first_support + reverse_support) / 2


def _judge_child(question, state_fn, state_tokens, cset, slot, line, scale):
    from .compiler import ask_judge, judge_request, no_model
    from .prover import SJudge

    def prepare(env):
        return judge_request(question, state_fn(env), cset, scale)

    def finish(env, answer):
        distribution = getattr(answer, "distribution", None)
        if distribution is None:
            from .compiler import bad_judgement
            raise bad_judgement("a chance for every choice", answer)
        env.vars[slot] = distribution

    def child(env):
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        request = prepare(env)
        finish(env, ask_judge(world, request["question"], request["state"], cset, scale))

    child.line = line
    child.answers = False
    child.leaves = False
    child.judging = {"state": (state_tokens, None), "sets": [slot], "reads": set(), "prepare": prepare, "finish": finish}
    child.sym = SJudge(slot, None, "comparison", None, None, None, question, " ".join(state_tokens), cset, scale, line)
    return child


def _binary_choice_set(unit, line):
    from .compiler import ChoiceSet
    return ChoiceSet("comparison", "comparison", ["first", "second"], unit=unit, line=line,
                     displays=["first", "second"])


def _expression(c, line, tokens):
    from .compiler import Sentence
    sub = Sentence(line, list(tokens) + [line.tokens[-1]])
    expr = c.expr(sub)
    c.need(sub, expr)
    c.end(sub)
    return expr


def _clause_end(tokens, start, *phrases):
    depth = 0
    for index in range(start, len(tokens) - 1):
        token = tokens[index]
        if token.is_punct("("):
            depth += 1
        elif token.is_punct(")"):
            depth = max(0, depth - 1)
        if depth:
            continue
        if any(index + len(phrase) < len(tokens)
               and all(tokens[index + offset].is_word(word) for offset, word in enumerate(phrase))
               for phrase in phrases):
            return index
    return len(tokens) - 1


def _render(c, value, type_):
    from .compiler import said
    written = c.written_state(type_)
    return said(value, c.runtime_type(type_)) if written is None else written(value)


def _ranked_values(c, s, tokens):
    """The list to rank: a list value, or every thing of a kind named by its plural ("the articles")."""
    from .compiler import LIST, Expr, Sentence

    named = Sentence(s.line, list(tokens) + [s.toks[-1]])
    named.eat_word("all")
    named.eat_word("the")
    match = c.match_noun(named, plural_only=True)
    if match is None or named.peek(match[1]).kind != "END" or c.scope.find(named.peek().low):
        return _expression(c, s.line, tokens)
    group = c.collection(named, plural=True)
    c.end(named)
    out = Expr(LIST + group.kind, lambda env: tuple(group.fn(env)))
    c.propagate_privacy(out, group)
    return out


def relation_ahead(c, s):
    """Is this "Judge whether <one> <verb> <other> and let <chance> be the chance"?"""
    return s.at_words("judge", "whether") and "judge" not in c.procs and len(s.toks) > 4 and s.toks[-2].is_word("chance")


def judge_relation(c, s):
    """Judge whether <one> <verb> <other> and let <chance> (percent) be the chance."""
    from .compiler import KEYWORDS, ask_judge, no_model
    from .prover import SJudge

    usage = "Write: Judge whether the invoice contradicts the purchase order and let risk (percent) be the chance."
    c.no_change_here(s, "ask a judge")
    s.next()
    s.next()
    ends = _clause_end(s.toks, s.i, ("and", "let"))
    readings = []
    for split in range(s.i + 1, ends - 1):
        verb = s.toks[split]
        if verb.kind != "WORD" or not verb.low.endswith("s") or verb.low in KEYWORDS:
            continue
        try:
            readings.append((verb.low, _expression(c, s.line, s.toks[s.i:split]), _expression(c, s.line, s.toks[split + 1:ends])))
        except EnglishError:
            continue
    if len(readings) != 1:
        s.fail('After "Judge whether" come two values with one verb between them, such as "the invoice contradicts '
               'the purchase order".', s.peek(), hint=usage, teach="judge_form")
    verb, first, second = readings[0]
    for value in (first, second):
        c.check_disclosure_sink(s, value, "a judge")
    s.i = ends
    s.expect_word("and", hint=usage, teach="judge_form")
    s.expect_word("let", hint=usage, teach="judge_form")
    name, name_toks, type_, type_tok = c.reply_name(s, usage, "judge_form")
    if type_ != "percent":
        s.fail(f'A chance is a percentage, so "{name}" is written "{name} (percent)".', type_tok, teach="judge_form")
    for word in ("be", "the", "chance"):
        s.expect_word(word, hint=usage, teach="judge_form")
    c.end(s)
    c.record_effect("judge", s.line)
    c.asking = True
    slot = c.bind_reply(s, name, name_toks, "percent", "the judgement", integrity="opinion", integrity_from="a judge")
    c.present = c.present | {c.chance_key(("var", slot))}
    question = f"Is it true that the first item {verb} the second item? Give your chance."

    def step(env):
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler("judge") is None:
            raise no_model()
        about = (f"First item:\n{_render(c, first.fn(env), first.type)}\n\n"
                 f"Second item:\n{_render(c, second.fn(env), second.type)}")
        env.vars[slot] = ask_judge(world, question, about, None)[0]

    step.line = s.line
    step.sym = SJudge(slot, None, name, None, None, None, question, f"{first.text} and {second.text}", None, False, s.line)
    return step
