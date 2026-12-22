from ._comparison import _binary_choice_set, _expression, _render, debiased_first_probability
from ._recognize import _read_percent


RELATIONS = (
    (('means', 'the', 'same', 'as'), 'mean the same thing as'),
    (('discusses',), 'discuss'),
    (('resembles',), 'resemble'),
    (('is', 'relevant', 'to'), 'be relevant to'),
    (('contradicts',), 'contradict'),
    (('satisfies', 'the', 'intention', 'of'), 'satisfy the intention of'),
    (('is', 'preferable', 'to'), 'be preferable to'),
)


def ahead(s):
    return s.at_words('according', 'to', 'a', 'judge')


def share_requests(steps):
    for first, *others in _runs(steps):
        first['asked_next'].extend(other['prepare'] for other in others)


def _runs(steps):
    run, leaves = [], False
    for step in steps:
        comparison = getattr(step, 'comparison', None)
        if run and (leaves or comparison is None or comparison['items'] != run[0]['items']):
            yield run
            run = []
        if comparison is not None:
            run.append(comparison)
            leaves = step.branch_leaves
    if run:
        yield run


def _requests_ahead(prepares, env):
    from .lexer import EnglishError

    requests = []
    for prepare in prepares:
        try:
            requests.extend(prepare(env))
        except EnglishError:
            break
    return requests


def condition(c, s):
    from .compiler import Expr, ask_judges, no_model
    from .prover import SCmp, SConst, SJudge, SVar

    if not ((s.line.tokens[0].is_word('if') and s.i == 1) or
            (s.line.tokens[0].is_word('otherwise') and s.line.tokens[1].is_word('if') and s.i == 2)):
        s.fail('Use this comparison in an If condition.', teach='judge_form')

    start = s.i
    for word in ('according', 'to', 'a', 'judge'):
        s.expect_word(word, teach='judge_form')
    s.expect_punct(',')
    c.no_change_here(s, 'ask for a judgement')
    begin = s.i
    matches = []
    for i in range(begin + 1, len(s.toks) - 1):
        for words, relation in RELATIONS:
            if all(s.toks[i + j].is_word(word) for j, word in enumerate(words)
                   if i + j < len(s.toks)) and i + len(words) < len(s.toks):
                matches.append((i, words, relation))
    if len(matches) != 1:
        s.fail('Name one explicit semantic comparison after "according to a judge".', teach='judge_form')
    at, words, relation = matches[0]
    end = next((i for i in range(at + len(words), len(s.toks) - 3)
                if all(s.toks[i + j].is_word(w) for j, w in enumerate(('with', 'at', 'least')))), None)
    if end is None:
        s.fail('Give a confidence threshold with "with at least 80% confidence".', teach='judge_form')
    by = None
    if relation == 'be preferable to':
        by = next((i for i in range(at + len(words), end) if s.toks[i].is_word('by')), None)
        if by is None:
            s.fail('Give a criterion after "by".', teach='judge_form')
    left = _expression(c, s.line, s.toks[begin:at])
    right = _expression(c, s.line, s.toks[at + len(words):by if by is not None else end])
    criterion = _expression(c, s.line, s.toks[by + 1:end]) if by is not None else None
    for value in (left, right, criterion):
        if value is not None:
            c.check_disclosure_sink(s, value, 'a judge')
    if criterion is not None and criterion.type != 'text':
        s.fail_span('The comparison criterion must be text.', criterion.span, teach='judge_form')
    s.i = end
    for word in ('with', 'at', 'least'):
        s.expect_word(word, teach='judge_form')
    threshold = _read_percent(s, '', 'least')
    s.expect_word('confidence', teach='judge_form')
    if not s.at_end():
        s.fail('Put this semantic comparison in its own If condition.', teach='judge_form')
    c.record_effect('judge', s.line)
    c.asks = True
    cset = _binary_choice_set(c.unit, s.line) if criterion is not None else None

    def prepare(env):
        first = _render(c, left.fn(env), left.type)
        second = _render(c, right.fn(env), right.type)
        state = f'First item:\n{first}\n\nSecond item:\n{second}'
        if criterion is None:
            return [(f'Does the first item {relation} the second item?', state, None)]
        question = f'Choose the item that better satisfies this criterion: {criterion.fn(env)}'
        swapped = f'First item:\n{second}\n\nSecond item:\n{first}'
        return [(question, state, cset), (question, swapped, cset)]

    asked_next = []

    def ask(env):
        world = env.world
        if world.judge is None and world.judges is None and world.active_handler('judge') is None:
            raise no_model()
        answers = ask_judges(world, prepare(env), lambda: _requests_ahead(asked_next, env))
        if criterion is None:
            return answers[0][0] >= threshold
        forward, reverse = answers
        if forward.distribution is None or reverse.distribution is None:
            from .compiler import bad_judgement
            raise bad_judgement('a chance for each choice', (forward, reverse))
        return debiased_first_probability(forward.distribution, reverse.distribution) >= threshold

    operands = [value for value in (left, right, criterion) if value is not None]
    if all(value.key is not None or value.literal for value in operands):
        ask.comparison = {'items': (left.text, right.text), 'prepare': prepare, 'asked_next': asked_next}
    ask.semantic_judgement = True
    slot = f'\0semantic-comparison:{c.uid()}'
    question_text = f'Does the first item {relation} the second item?'
    if criterion is not None:
        question_text = '\0semantic comparison:' + slot
    question_sym = SConst(question_text, 'text')
    subject_sym = None
    if (isinstance(left.sym, SConst) and isinstance(right.sym, SConst)
            and isinstance(left.sym.value, str) and isinstance(right.sym.value, str)):
        subject_sym = SConst(f'First item:\n{left.sym.value}\n\nSecond item:\n{right.sym.value}', 'text')
    ask.semantic_judge_sym = SJudge(slot, None, 'semantic confidence', None, question_sym, subject_sym,
                                   question_text, '', None, False, s.line)
    result = Expr('truth', ask)
    c.propagate_privacy(result, *(value for value in (left, right, criterion) if value is not None))
    result.integrity = 'opinion'
    result.integrity_from = 'a judge'
    result.sym = SCmp('>=', SVar(slot, 'semantic confidence', 'percent'), SConst(threshold, 'percent'))
    return c.stamp(s, result, s.toks[start].col)
