"""A failing case found after a loop or a call is a guess. It counts only if a run breaks the promise or the rule."""
from __future__ import annotations

import copy
import re
from fractions import Fraction

from .lexer import EnglishError

WORKED_OUT = {'call', 'workout'}
REACHES_OUT = {'web', 'files'}
ANSWERS = ('yes', '1', 'x')
JUDGED = ('in every case', 'by the end', 'on success', 'each time round', 'this verb never fails', 'this value never fails')
OUTSIDE = {'model', 'judge', 'web', 'files', 'asks'}
MOST_CASES = 60
MOST_SENTENCES = 40_000


def is_a_guess(result):
    """Whether the prover had already forgotten something on the way to this failing case."""
    if result.status != 'fails' or result.witness is None or result.teach == 'promise_precondition':
        return False
    said = result.line.text.strip().casefold()
    if result.rule_text is None and (not said.startswith(JUDGED) or 'gets smaller' in said):
        return False
    state = result.witness.state
    return state.forgot or any(meta.source in WORKED_OUT for meta in state.metas)


def _never_fails(result):
    return result.rule_text is None and result.line.text.strip().casefold().startswith(JUDGED[-2:])


def breaks(compiler, steps, result):
    """Whether a run broke it, or it turns only on what a model may answer. A fixed number of cases is tried."""
    from .compiler import Program
    state = result.witness.state
    if not state.forgot and all(meta.label.removeprefix('the ') in compiler.verified_calculations
                                for meta in state.metas if meta.source in WORKED_OUT):
        return True
    if compiler.libraries or getattr(compiler, 'project', None) is not None or REACHES_OUT & set(compiler.replay_barriers):
        return False
    if _never_fails(result) and (OUTSIDE & set(getattr(result.witness.owner, 'actual_effects', ()) or ())
                                 or getattr(result.witness.owner, 'actual_asks_user', None)):
        return True
    program = Program(steps, compiler.notes, compiler)
    edges = _edges(compiler, steps)
    if result.witness.owner is None:
        return _breaks_whole(program, result, edges)
    return _breaks_verb(program, result, edges)


def _edges(compiler, steps):
    """The numbers the program names, and those just beside them, nearest to the start of the program first."""
    from . import prover
    from ._walk import walk
    found = []

    def visit(node):
        if isinstance(node, prover.SConst) and isinstance(node.value, Fraction) and node.value not in found:
            found.append(node.value)
    walk([getattr(step, 'sym', None) for step in steps], visit)
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            walk([shape.sym_body, shape.pre_sym, getattr(shape, 'post_sym', None)], visit)
    for kind in compiler.kinds.values():
        walk([getattr(rule, 'sym', None) for rule in (*kind.rules, *kind.history_rules)], visit)
    return list(dict.fromkeys([Fraction(0), *found, *(one + 1 for one in found), *(one - 1 for one in found)]))


def _other_models(witness, edges):
    """The solver's own case, then each unknown larger, smaller or at an edge, then all at one edge. All keep what is known."""
    from .prover import _CantTell
    from .solver import LinTerm
    unknowns = [(LinTerm(0, {meta.vid: Fraction(1)}), witness.model[meta.vid]) for meta in witness.state.metas
                if meta.source in ('role', 'field', 'ask', 'model', '') and isinstance(witness.model.get(meta.vid), Fraction)]
    yield witness.model
    tries = [[(term, side, value)] for term, value in unknowns for side in ('>', '<')]
    for edge in edges:
        tries += [[(term, '==', edge)] for term, _ in unknowns]
        if len(unknowns) > 1:
            tries.append([(term, '==', edge) for term, _ in unknowns])
    for wanted in tries[:MOST_CASES]:
        other = witness.state.copy()
        for term, side, value in wanted:
            other.add_lin(term, side, value)
        try:
            found, model = other.check_sat()
        except _CantTell:
            continue
        if found:
            yield model


class _Budget:
    """What one doubtful result may spend, counted in cases and sentences, so the verdict is the same on any machine."""

    def __init__(self):
        from ._cases import _Limit
        self.cases, self.sentences = MOST_CASES, _Limit()
        self.sentences.left = MOST_SENTENCES

    def next_case(self):
        self.cases -= 1
        return self.cases >= 0 and not self.sentences.reached


def _verb_cases(compiler, result, edges):
    from . import _cases
    from ._witness import Witness
    witness, owner = result.witness, result.witness.owner
    text = result.line.text.strip()
    made = {'id': 'case', 'owner': _cases.describe_owner(compiler, owner), 'transcript': _cases._transcript(result),
            'obligation': {'text': text, 'shape': 'never fails' if result.rule_text else _cases._shape(text)}, 'assumed': []}
    names = {one.name for one in owner.params}
    given, first = set(), None
    for model in _other_models(witness, edges):
        try:
            reader = _cases._Reader(compiler, Witness(owner, witness.state, model), dict(result.counterexample or {}))
            case = {**made, 'inputs': {one.name: reader.value(reader.env.get(one.name), one.type, one.name) for one in owner.params},
                    'facts': reader.facts(names)}
        except _cases.Unsupported:
            continue
        written = repr((case['inputs'], case['facts']))
        if written not in given:
            given.add(written)
            first = first or case
            yield case
    for at, leaf in enumerate(_leaves(first) if first is not None else ()):
        if _is_number(leaf['value']):
            others = [str(edge) for edge in edges]
        elif isinstance(leaf['value'], bool):
            others = [not leaf['value']]
        else:
            others = getattr(compiler.choice_sets.get(leaf['type']), 'displays', ())
        for other in others:
            case = copy.deepcopy(first)
            list(_leaves(case))[at]['value'] = other
            written = repr((case['inputs'], case['facts']))
            if written not in given:
                given.add(written)
                yield case


def _leaves(case):
    left = [*reversed((*case['inputs'].values(), *case['facts']))]
    while left:
        item = left.pop()
        if 'fields' in item:
            left.extend(reversed(item['fields'].values()))
        elif 'value' in item:
            yield item


def _is_number(value):
    try:
        Fraction(value)
    except (TypeError, ValueError):
        return False
    return not isinstance(value, bool)


def _breaks_verb(program, result, edges):
    from . import _cases
    budget = _Budget()
    try:
        for case in _verb_cases(program.compiler, result, edges):
            if not budget.next_case():
                return False
            verdict, seen = _cases.replay(program, case, budget.sentences)
            result.cases_run += verdict != _cases.SKIPPED
            if verdict == _cases.STILL_FAILS and (result.rule_text is None or result.rule_text in seen):
                _say_what_happened(result, _plainly(program.compiler, {**case['inputs'], **{one['name']: one for one in case['facts']}}),
                                   seen)
                return True
    except _cases.Private:
        pass
    return False


def _plainly(compiler, inputs):
    from ._shown import value_of
    from .runtime import fmt
    shown = {}
    for name, given in inputs.items():
        label = name if "'s " in name else f'the {name}'
        for prop, value in given['fields'].items() if 'fields' in given else [(None, given)]:
            if 'value' in value and 'fields' not in value:
                said = f"{label}'s {prop}" if prop else label
                shown[said] = value_of(compiler, said, _written(value, fmt))
    return shown


def _written(value, fmt):
    from .prover import _format_val
    said = value['value']
    if isinstance(said, str) and value['type'] != 'text':
        try:
            return _format_val(Fraction(said), value['type'])
        except ValueError:
            return said
    return f'"{said}"' if value['type'] == 'text' else fmt(said, value['type'])


def _say_what_happened(result, shown, seen):
    given = ' and '.join(f'{name} {value}' for name, value in shown.items())
    result.counterexample = shown
    if result.rule_text is not None:
        result.message = _rule_said(result) + (f' Run with {given}, it does.' if given else ' It does when it is run.')
        return
    if _never_fails(result):
        cause = re.split(r'(?<=\.) (?=This can break|This fails|When |Here )', result.message)[0]
        result.message = f"{cause} {f'Run with {given}, it' if given else 'When run, it'} fails."
        return
    kind = 'by the end ' if result.line.text.strip().casefold().startswith('by the end') else ''
    seen = seen.removeprefix('In fact, ').rstrip('.')
    said = '' if seen == 'The promise did not hold' else f': {seen[:1].lower()}{seen[1:]}'
    result.message = f"This doesn't hold {kind}in every case. {f'Run with {given}, it' if given else 'When run, it'} breaks{said}."


def _rule_said(result):
    return f'This can break "{result.rule_text.rstrip(".")}".'


def _breaks_whole(program, result, edges):
    from .prover import Verifier
    witness, budget = result.witness, _Budget()
    if any(one['kind'] == 'judge' for one in result.transcript or ()):
        if result.rule_text is not None:
            return False
        result.cases_run += 1
        return program.compiler._replay_verify(program.steps, result)
    if getattr(program.compiler, 'has_revisions', False):
        from ._revision import validate_compiled_program
        try:
            validate_compiled_program(program.compiler)
        except EnglishError:
            return False
    verifier = Verifier(program.compiler, check_rules=False)
    given = set()
    for model in _other_models(witness, edges):
        entries = verifier._format_counterexample(witness.state, model)[1]
        answers = tuple((one['kind'], str(one['value']).strip('"')) for one in entries if one['kind'] in ('ask', 'model'))
        if answers in given:
            continue
        given.add(answers)
        if not budget.next_case():
            return False
        result.cases_run += 1
        if _run_whole(program, result, answers, budget):
            return True
    return False


def _run_whole(program, result, answers, budget):
    """Run the program's own sentences with these answers. Any answer that is allowed makes a real case."""
    left = {kind: [value for one, value in answers if one == kind] for kind in ('ask', 'model')}
    broken, extra, values, used = [], [], {}, []

    def answer(kind, question):
        if left[kind]:
            said = left[kind].pop(0)
        else:
            extra.append(kind)
            if len(extra) > 20:
                raise EnglishError('This case has no answer for that.', stage='run')
            said = ANSWERS[len(extra) % len(ANSWERS) - 1]
        used.append({'kind': kind, 'label': question, 'value': f'"{said}"', 'question': question})
        return said

    def remember(env):
        broken.append(result.line)
        for slot, binding in program.compiler.globals.names.items():
            for label in (binding.name, f'the {binding.name}'):
                if label in result.counterexample and slot in env.world.globals.vars and not binding.protected:
                    values[label] = env.world.globals.vars[slot], binding.type

    worlds = []

    def watch(env):
        worlds.append(env)
        env.world.trace = budget.sentences
        env.world.proving_check = lambda line, ok: remember(env) if (
            not ok and line is result.line and not broken and result.rule_text is None) else None
    watch.line = None
    ready = type(program)([watch, *program.steps], program.notes, program.compiler)
    try:
        ready.run(out=lambda _text: None, err=lambda _text: None, ask=lambda question: answer('ask', question),
                  model=lambda question, *_: answer('model', question), testing=True, simulated=True, seed=0)
    except EnglishError as error:
        if result.rule_text is not None and result.rule_text in error.message and worlds:
            remember(worlds[0])
    if not broken:
        return False
    result.transcript = used
    from .prover import _format_val
    result.counterexample = {name: _format_val(value, type_) for name, (value, type_) in values.items()}
    given = ' and '.join(f'{name} is {value}' for name, value in result.counterexample.items())
    if result.rule_text is not None:
        result.message = _rule_said(result) + (f' It does when {given}.' if given else ' It does when it is run.')
    else:
        result.message = f"This doesn't hold in every case. {f'It fails when {given}' if given else 'It failed when it was run'}."
    return True


def leave_open(result):
    before = 'a loop or another verb comes before it, and ' + (
        "I didn't see a case break it in the cases I ran." if result.cases_run else "I couldn't run a case to find out.")
    _, one_round, case = result.message.partition("This doesn't hold at the end of a round.")
    if result.rule_text is not None:
        result.message = f'I can\'t tell whether this keeps "{result.rule_text.rstrip(".")}": {before}'
    elif _never_fails(result):
        name = result.message.partition('" can fail')[0].strip('"')
        result.message = f'I can\'t tell whether "{name[:1].lower()}{name[1:]}" never fails: {before.replace("break it", "fail")}'
    elif one_round:
        result.message = ("I can't tell whether this holds in every round: from a round that starts as promised, "
                          f"it doesn't hold at the end of a round.{case}")
    else:
        result.message = f"I can't tell whether this holds in every case: {before}"
    result.status, result.teach = 'unknown', 'promise_unknown'
    result.hint = result.hint or ('Say what stays true: "Each time round, ..." in the loop, or "By the end, ..." in the other verb. '
                                  'Or check one case while running with "For example, ...".')
    result.counterexample = result.transcript = result.witness = None
