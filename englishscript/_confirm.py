"""A failing case found after a loop or a call is a guess. It counts only if running it breaks the promise."""
from __future__ import annotations

from .lexer import EnglishError

WORKED_OUT = {'call', 'workout'}
REACHES_OUT = {'web', 'files'}
ANSWERS = ('yes', '1', 'x')


def is_a_guess(result):
    """Whether the prover had already forgotten something on the way to this failing case."""
    if result.status != 'fails' or result.rule_text is not None or result.witness is None or result.teach == 'promise_precondition':
        return False
    said = result.line.text.strip().casefold()
    if not said.startswith(('in every case', 'by the end', 'on success', 'each time round')) or 'gets smaller' in said:
        return False
    state = result.witness.state
    return state.forgot or any(meta.source in WORKED_OUT for meta in state.metas)


def breaks(compiler, steps, result):
    """Whether the promise was seen to fail when this case was run, or turns only on what a model may answer."""
    from . import _cases
    from .compiler import Program
    state = result.witness.state
    if not state.forgot and all(meta.label.removeprefix('the ') in compiler.verified_calculations
                                for meta in state.metas if meta.source in WORKED_OUT):
        return True
    program = Program(steps, compiler.notes, compiler)
    if compiler.libraries or getattr(compiler, 'project', None) is not None or REACHES_OUT & set(compiler.replay_barriers):
        return False
    owner = result.witness.owner
    if owner is None:
        return _run_whole(program, result)
    text = result.line.text.strip()
    case = {'id': 'case', 'owner': _cases.describe_owner(compiler, owner), 'transcript': _cases._transcript(result),
            'obligation': {'text': text, 'shape': _cases._shape(text)}, 'facts': [], 'assumed': []}
    try:
        reader = _cases._Reader(compiler, result.witness, dict(result.counterexample or {}))
        case['inputs'] = {one.name: reader.value(reader.env.get(one.name), one.type, one.name) for one in owner.params}
        case['facts'] = reader.facts({one.name for one in owner.params})
    except (_cases.Private, _cases.Unsupported):
        return False
    verdict, seen = _cases.replay(program, case)
    if verdict != _cases.STILL_FAILS:
        return False
    shown = _plainly(compiler, {**case['inputs'], **{one['name']: one for one in case['facts']}})
    _say_what_happened(result, shown, seen)
    return True


def _plainly(compiler, inputs):
    from .runtime import fmt
    shown = {}
    for name, given in inputs.items():
        label = name if "'s " in name else f'the {name}'
        for prop, value in given['fields'].items() if 'fields' in given else [(None, given)]:
            if 'value' in value and 'fields' not in value:
                shown[f"{label}'s {prop}" if prop else label] = _written(value, fmt)
    return shown


def _written(value, fmt):
    from fractions import Fraction
    from .prover import _format_val
    said = value['value']
    if isinstance(said, str) and value['type'] != 'text':
        try:
            return _format_val(Fraction(said), value['type'])
        except ValueError:
            return said
    return fmt(said, value['type'])


def _say_what_happened(result, shown, seen):
    given = ' and '.join(f'{name} {value}' for name, value in shown.items())
    kind = 'by the end ' if result.line.text.strip().casefold().startswith('by the end') else ''
    seen = seen.removeprefix('In fact, ').rstrip('.')
    said = '' if seen == 'The promise did not hold' else f': {seen[:1].lower()}{seen[1:]}'
    result.message = f"This doesn't hold {kind}in every case. {f'Run with {given}, it' if given else 'When run, it'} breaks{said}."
    result.counterexample = shown


def _run_whole(program, result):
    from ._cases import _Limit
    entries = [dict(one) for one in result.transcript or ()]
    if any(one['kind'] == 'judge' for one in entries):
        return program.compiler._replay_verify(program.steps, result)
    left = {kind: [str(one['value']).strip('"') for one in entries if one['kind'] == kind] for kind in ('ask', 'model')}
    broken, extra, values = [], [], {}

    def answer(kind):
        if left[kind]:
            return left[kind].pop(0)
        extra.append(kind)
        if len(extra) > 20:
            raise EnglishError('This case has no answer for that.', stage='run')
        return ANSWERS[len(extra) % len(ANSWERS) - 1]

    def watch(env):
        def check(line, ok):
            if not ok and line is result.line and not broken:
                broken.append(line)
                for slot, binding in program.compiler.globals.names.items():
                    for label in (binding.name, f'the {binding.name}'):
                        if label in result.counterexample and slot in env.world.globals.vars and not binding.protected:
                            values[label] = env.world.globals.vars[slot], binding.type

        env.world.trace = _Limit()
        env.world.proving_check = check
    watch.line = None
    ready = type(program)([watch, *program.steps], program.notes, program.compiler)
    try:
        if getattr(program.compiler, 'has_revisions', False):
            from ._revision import validate_compiled_program
            validate_compiled_program(program.compiler)
        ready.run(out=lambda _text: None, err=lambda _text: None, ask=lambda _question: answer('ask'),
                  model=lambda *_: answer('model'), testing=True, simulated=True, seed=0)
    except EnglishError:
        pass
    if not broken:
        return False
    from .prover import _format_val
    result.counterexample = {name: _format_val(value, type_) for name, (value, type_) in values.items()}
    given = ' and '.join(f'{name} is {value}' for name, value in result.counterexample.items())
    result.message = f"This doesn't hold in every case. {f'It fails when {given}' if given else 'It failed when it was run'}."
    return True


def leave_open(result):
    result.status, result.teach = 'unknown', 'promise_unknown'
    _, one_round, case = result.message.partition("This doesn't hold at the end of a round.")
    result.message = ("I can't tell whether this holds in every round: from a round that starts as promised, "
                      f"it doesn't hold at the end of a round.{case}") if one_round else ("I can't tell whether this holds in every case: a loop or another verb comes before it, and I didn't see "
                      'a case break it when I ran one.')
    result.hint = result.hint or ('Say what stays true: "Each time round, ..." in the loop, or "By the end, ..." in the other verb. '
                                  'Or check one case while running with "For example, ...".')
    result.counterexample = result.transcript = result.witness = None
