from .prover import SAnswer, SCmp, SCollLen, SConst


FORMS = {
    ('always', 'gives', 'one', 'answer'): 'one',
    ('gives', 'at', 'most', 'one', 'answer'): 'optional',
    ('gives', 'at', 'least', 'one', 'answer'): 'nonempty',
    ('may', 'give', 'several', 'answers'): 'several',
}


def proves_nonempty(expression):
    from .prover import SListLit, SSetLit

    return bool(getattr(expression, 'nonempty', False)) or (
        isinstance(expression.sym, (SListLit, SSetLit))
        and bool(expression.sym.items)
    )


MIRRORED = {'<': '>', '<=': '>=', '>': '<', '>=': '<=', '=': '='}


def counted_facts(op, left, right):
    nothing = frozenset()
    if left.counts is None and right.counts is not None:
        left, right, op = right, left, MIRRORED[op]
    if left.counts is None or not isinstance(right.sym, SConst) or isinstance(right.sym.value, bool):
        return nothing, nothing
    limit, some = right.sym.value, frozenset({('some', left.counts)})
    present = op in ('>=', '=') and limit > 0 or op == '>' and limit >= 0
    absent = op == '<' and limit > 0 or op == '<=' and limit >= 0 or op == '=' and limit == 0
    return some if present else nothing, some if absent else nothing


def parse(compiler, sentence, owner, line, is_workout, post_clauses):
    from .compiler import is_list, is_opt, is_set

    kind = 'value' if is_workout else 'verb'
    other = 'verb' if is_workout else 'value'
    matched = next(((words, value) for words, value in FORMS.items()
                    if sentence.at_words('this', kind, *words)), None)
    form = matched[1] if matched else None
    wrong = any(sentence.at_words('this', other, *words) for words in FORMS)
    if wrong:
        sentence.fail(f'Write "This {kind} ..." for this declaration.', sentence.toks[1], teach='promise_form')
    if form is None:
        return False
    if getattr(owner, '_multiplicity_line', None) is not None:
        sentence.fail('This answer multiplicity is already declared.', sentence.toks[0], teach='promise_form')
    return_type = owner.type if is_workout else owner.return_type
    if return_type is None:
        sentence.fail('Answer multiplicity requires a value-returning verb.', sentence.toks[0], teach='promise_form')
    optional = is_opt(return_type)
    collection = is_list(return_type) or is_set(return_type)
    if form == 'one' and (optional or collection):
        sentence.fail('One answer requires a non-optional single value.', sentence.toks[0], teach='promise_form')
    if form == 'optional' and (not optional or collection):
        sentence.fail('At most one answer requires a single value marked if any.', sentence.toks[0], teach='promise_form')
    if form in ('nonempty', 'several') and (optional or not collection):
        sentence.fail('Several answers require a non-optional list or set.', sentence.toks[0], teach='promise_form')
    for _ in range(2 + len(matched[0])):
        sentence.next()
    compiler.end(sentence)
    if form != 'several':
        if owner.never_fails_line is not None:
            sentence.fail('This declaration already includes never failing.', sentence.toks[0], teach='promise_form')
        owner.never_fails_line = line
    if form == 'nonempty':
        post_clauses.append((SCmp('>=', SCollLen(SAnswer(return_type)), SConst(1, 'number')), line))
    owner._multiplicity_line = line
    owner._answer_multiplicity = form
    compiler.has_promises = True
    return True
