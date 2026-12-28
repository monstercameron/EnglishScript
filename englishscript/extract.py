"""Move selected sentences into a verb of their own, shown before it is done and only where it is proved the same.

    python -m englishscript extract FILE 5-6 price [--called "units=a quantity"] [--called "postage=with a fee"] [--write]

The sentences must be calculations: each makes or changes a variable of the selection and does nothing else.
The compiler reads both programs, and the new verb's steps must be the same operations on the same inputs as the
sentences they replace. Anything else is refused, with the sentence that stands in the way.
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
from collections import Counter
from dataclasses import dataclass, fields, is_dataclass, replace
from pathlib import Path

from . import prover as P
from ._articles import article_for
from ._cases import pin
from ._unasked import Limit
from .compiler import PREPOSITIONS, PRONOUNS, POSSESSIVES, prove_source
from .lexer import EnglishError, chapter_of
from .rename import (
    WORD, Edit, RenameRefused, _Judge, apply_edits, occurrences, read_program, refuse_reserved, refuse_taken, reserved_words,
    whole_vocabulary,
)

FORMAT = 'englishscript.extract-verb'
FORMAT_VERSION = 1
SAMPLES = 200
MOST_SENTENCES = 1_000_000
LINKS = ('at', 'with', 'for', 'by', 'from', 'on', 'over', 'under', 'against', 'to', 'about', 'through', 'as', 'into', 'upon')
VERBS = ('calculate', 'compute', 'figure', 'reckon')
PURE = (P.SConst, P.SVar, P.SField, P.SBin, P.SNeg, P.SAbs, P.SMinMax, P.SRound, P.SCmp, P.SBool, P.SNot, P.SCond, P.SStrConcat)
PLAIN_BLOCKS = ('if', 'otherwise', 'to', 'repeat', 'for')
REASONS = {
    'SCall': 'uses another verb', 'SReturn': 'ends the verb around it', 'SOutput': 'says something',
    'SLoopCtrl': 'leaves a loop', 'SFail': 'stops the work around it', 'SWorkout': 'works out another value',
    'SIf': 'opens a block', 'SLoop': 'opens a block', 'SPromise': 'is a promise about this place',
}


class ExtractRefused(Exception):
    """Nothing was changed. `line` counts from 1, and `suggestion` is something that can be used instead."""

    def __init__(self, message, line=None, sentence=None, suggestion=None):
        super().__init__(message)
        self.line, self.sentence, self.suggestion = line, sentence, suggestion

    def as_dict(self):
        return {'format': FORMAT, 'format_version': FORMAT_VERSION, 'status': 'refused', 'reason': str(self),
                'line': self.line, 'sentence': self.sentence, 'suggestion': self.suggestion}


@dataclass
class Role:
    slot: str
    said: str
    type: str
    shown: str
    link: str | None = None
    name: str = ''
    article: str = 'a'

    @property
    def heading(self):
        return ' '.join(part for part in (self.link, self.article, self.name, f'({self.shown})') if part)


def _refuse_at(line, why, suggestion=None):
    number = line.number + 1
    raise ExtractRefused(f'Line {number} {why}: {line.raw.strip()}', number, line.raw.strip(), suggestion)


def _bodies(steps):
    """Every run of sentences that is carried out one after another."""
    yield steps
    for step in steps:
        if isinstance(step, P.SIf):
            for _, inside in step.branches:
                yield from _bodies(inside)
            yield from _bodies(step.else_steps or ())
        elif isinstance(step, P.SSeq):
            yield from _bodies(step.steps)
        elif step is not None:
            for spec in fields(step) if is_dataclass(step) else ():
                inside = getattr(step, spec.name)
                if spec.name in ('body', 'steps') and isinstance(inside, tuple):
                    yield from _bodies(inside)


def _all_bodies(compiler):
    yield from _bodies(compiler.main_steps_sym)
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if shape.sym_body and chapter_of(shape.line) is None and not shape.line.library:
                yield from _bodies(shape.sym_body)


def _line_of(step):
    line = getattr(step, 'line', None)
    return None if line is None or chapter_of(line) is not None or line.library else int(line.number) - 1


def _pure(node, line, compiler):
    """Refuse what could stop, look outside, or do something. Gives the variables read, in order."""
    if isinstance(node, tuple):
        return [found for part in node for found in _pure(part, line, compiler)]
    if not isinstance(node, tuple(PURE)) or type(node) is P.SMaybeField:
        if P.SConst.__module__ == type(node).__module__ and is_dataclass(node):
            _refuse_at(line, REASONS.get(type(node).__name__, 'holds something that can\'t be moved safely yet'))
        return []
    if isinstance(node, P.SVar):
        return [node]
    if isinstance(node, P.SBin):
        if node.op not in ('+', '-', '*') and not (
                node.op == '/' and isinstance(node.right, P.SConst) and node.right.value):
            _refuse_at(line, 'has a division that could be by zero, or another step that can stop')
    if isinstance(node, P.SField):
        if not isinstance(node.target, (P.SVar, P.SConst)):
            _refuse_at(line, 'reads a property of something other than a named thing')
        family = {node.target.type_, *compiler.ancestors(node.target.type_)}
        if any(node.prop in compiler.kinds[kind].private_fields for kind in family if kind in compiler.kinds):
            _refuse_at(line, 'reads private data')
    return [found for spec in fields(node) if spec.name != 'line' for found in _pure(getattr(node, spec.name), line, compiler)]


def _same(old, new, names):
    """Whether two resolved expressions are the same operation on the same inputs. `names` maps old slots to new ones."""
    if isinstance(old, tuple):
        return isinstance(new, tuple) and len(old) == len(new) and all(_same(one, other, names) for one, other in zip(old, new))
    if isinstance(old, P.SVar):
        return isinstance(new, P.SVar) and names.get(old.slot) == new.slot and old.type_ == new.type_
    if is_dataclass(old):
        return type(old) is type(new) and all(
            _same(getattr(old, spec.name), getattr(new, spec.name), names) for spec in fields(old) if spec.name != 'line')
    return type(old) is type(new) and old == new


def _alike(old, new):
    """Whether two sentences outside the selection were read alike."""
    if isinstance(old, (tuple, list)):
        return type(old) is type(new) and len(old) == len(new) and all(map(_alike, old, new))
    if is_dataclass(old) and type(old).__module__ == P.SConst.__module__:
        return type(old) is type(new) and all(
            _alike(getattr(old, spec.name), getattr(new, spec.name)) for spec in fields(old)
            if spec.name not in ('line', 'proc', 'inv_line', 'inv_clauses', 'loop_id', 'origin'))
    if isinstance(old, (str, int, float, bool, type(None))) or type(old).__name__ == 'Fraction':
        return type(old) is type(new) and old == new
    return type(old) is type(new)


def _selection(reading, first, last):
    if not 0 <= first <= last < len(reading.lines):
        raise ExtractRefused('Those lines are not in the file.')
    here = [line for line in reading.lines[first:last + 1] if line.code]
    if not here:
        raise ExtractRefused('There is no sentence in those lines.')
    for line in here:
        if line.parent != here[0].parent:
            _refuse_at(line, 'is in another block than the first sentence selected')
        if line.last != line.number:
            _refuse_at(line, 'opens a block')
        for tok in line.tokens:
            if tok.is_word(*PRONOUNS, *POSSESSIVES):
                _refuse_at(line, f'says "{tok.text}", which could mean something else in a verb')
    above = here[0].parent
    while above is not None:
        line = reading.lines[above]
        if line.low(0) not in PLAIN_BLOCKS:
            _refuse_at(line, 'opens a block that sentences can\'t be moved out of yet')
        above = line.parent
    after = next((line for line in reading.lines[here[-1].number + 1:] if line.code), None)
    if after is not None and after.parent == here[0].parent:
        for tok in after.tokens:
            if tok.is_word(*PRONOUNS, *POSSESSIVES):
                _refuse_at(after, f'comes straight after and says "{tok.text}", which could then mean something else')
    return here


def _steps(compiler, here):
    numbers = [line.number for line in here]
    for body in _all_bodies(compiler):
        at = next((at for at, step in enumerate(body) if _line_of(step) == numbers[0]), None)
        if at is None:
            continue
        found = body[at:at + len(numbers)]
        if [_line_of(step) for step in found] == numbers:
            return body, at, found
        for line, step in zip(here, found):
            if _line_of(step) != line.number:
                _refuse_at(line, 'is not a sentence that is carried out here')
    _refuse_at(here[0], 'is not a sentence that is carried out here')


def _let(line):
    """(the start of the name, its end, the start of what follows "be") of a plain `Let <name> be ...`, or None."""
    code = line.code
    if line.low(0) != 'let':
        return None
    at = next((k for k, tok in enumerate(code) if tok.is_word('be')), None)
    if at is None or at + 1 >= len(code):
        return None
    named = code[1:at]
    bracket = next((k for k, tok in enumerate(named) if tok.text == '('), len(named))
    if any(tok.is_word('always') for tok in named) or not named[:bracket]:
        return None
    return named[0].start, named[bracket - 1].end, code[at + 1].start


def _elsewhere(reading, words, here, vocabulary):
    """The lines outside the selection that say a variable of it."""
    root = reading.root(here[0].number)
    block = range(root, reading.lines[root].last + 1) if here[0].parent is not None else range(len(reading.lines))
    chosen = {line.number for line in here}
    own = [name.scope for name in reading.names if name.words == words and not name.top and name.scope
           and not name.scope[0] <= here[0].number <= name.scope[1]]
    return [found.line for found in occurrences(reading, [words], vocabulary, block)
            if found.line not in chosen and not any(low <= found.line <= high for low, high in own)]


def _parse_role(text):
    words = str(text).split()
    link = words.pop(0).lower() if words and words[0].lower() in PREPOSITIONS else None
    if words and words[0].lower() in ('a', 'an', 'the'):
        words = words[1:]
    if not words or not all(WORD.match(word) for word in words):
        raise ExtractRefused(f'"{text}" is not a role. Write it as "a quantity" or "at a rate".')
    return link, ' '.join(words)


def _article(name):
    return article_for(name.split()[0]) or ('an' if name[0].lower() in 'aeiou' else 'a')


def _free_name(said, refused):
    """A name for a role that nothing refuses."""
    tries = [f'{word} {said}' for word in ('given', 'chosen', 'stated', 'handed')]
    return next((name for name in tries if refused(name) is None), None)


def _name_roles(roles, wanted, vocabulary, reserved, locals_):
    unknown = [said for said in wanted if said.lower() not in {role.said.lower() for role in roles}]
    if unknown:
        names = ', '.join(f'"{role.said}"' for role in roles) or 'nothing'
        raise ExtractRefused(f'"{unknown[0]}" is not something these sentences need. They need {names}.')
    said = {key.lower(): value for key, value in wanted.items()}
    links, taken = {None}, set()

    def refused(name):
        words = tuple(name.lower().split())
        try:
            refuse_reserved(words, name, reserved)
            refuse_taken(words, name, vocabulary)
        except RenameRefused as problem:
            return problem
        return f'"{name}" is already a name inside the new verb.' if words in taken or words in locals_ else None

    for role in roles:
        link, name = _parse_role(said[role.said.lower()]) if role.said.lower() in said else (
            None, _free_name(role.said, refused) or f'given {role.said}')
        role.name, role.article = name, _article(name)
        if link is not None and link in links:
            other = next(one for one in LINKS if one not in links)
            raise ExtractRefused(f'"{link}" already links another role.', suggestion=f'{other} {role.article} {name}')
        role.link = link
        links.add(link)
        why = refused(name)
        if why is not None:
            spare = _free_name(role.said, refused)
            advice = f' Use "{spare}" for the role instead.' if spare else ''
            raise ExtractRefused(f'{why}{advice}', suggestion=spare) from None
        taken.add(tuple(name.lower().split()))
    left = [link for link in LINKS if link not in links]
    for role in roles[1:]:
        if role.link is None:
            if not left:
                raise ExtractRefused('These sentences need more values than one verb can take. Select fewer.')
            role.link = left.pop(0)


def _name_verb(verb, vocabulary, reserved):
    spare = next((word for word in VERBS if (word,) not in vocabulary and word not in reserved), None)
    if verb is None:
        verb = spare or ''
    words = verb.split()
    try:
        if len(words) != 1 or not WORD.match(words[0]):
            raise RenameRefused(f'"{verb}" is not a verb\'s name: it is one word.')
        refuse_reserved(words, verb, reserved)
        refuse_taken((verb.lower(),), verb, vocabulary)
    except RenameRefused as refused:
        raise ExtractRefused(str(refused) + (f' "{spare}" is free.' if spare else ''), suggestion=spare) from None
    return verb.lower()


def _reworded(reading, here, names, vocabulary, edits=()):
    """Every line of the program, with each value of `names` said by its other name in the selection."""
    edits, targets = list(edits), {tuple(said.lower().split()): name for said, name in names.items()}
    for found in occurrences(reading, targets, vocabulary, [line.number for line in here]):
        toks = reading.lines[found.line].tokens
        at = next(k for k, tok in enumerate(toks) if tok.start == found.start)
        if at and toks[at - 1].kind == 'pos':
            continue
        name = targets[found.words]
        edits.append(Edit(found.line, found.start, found.end, name if at and toks[at - 1].is_word('the') else f'the {name}'))
    return apply_edits('\n'.join(line.raw for line in reading.lines), edits).split('\n')


def _verb_text(verb, roles, gives, here, reading, first, last, vocabulary, result, let, promise=None):
    """The new verb, its body in the words and with the comments of the selection."""
    final = here[-1]
    edits = [] if let is None else [Edit(final.number, final.code[0].start, let[2], 'The answer is ')]
    raws = _reworded(reading, here, {role.said: role.name for role in roles}, vocabulary, edits)
    heading = f'To {" ".join([verb, *(role.heading for role in roles)])}, giving ({gives}):'
    lines = [heading, *([f'  {promise}'] if promise else []), *(f'  {raw.strip()}' if raw.strip() else '' for raw in raws[first:last + 1])]
    if let is None:
        lines.append(f'  The answer is {result}.')
    return lines


def _exact_promise(found, result, roles):
    """The answer written out over the roles, as a promise, or None where it can't be written."""
    names, worth = {role.slot: f'the {role.name}' for role in roles}, {}

    def written(node, over=None):
        if isinstance(node, P.SVar):
            return names[node.slot]
        if type(node) is P.SConst and node.type_ in ('number', 'money', 'percentage') and node.value is not None:
            return P._format_val(node.value, node.type_)
        if type(node) is P.SField and type(node.target) is P.SVar and node.target.slot in names:
            return f"{names[node.target.slot]}'s {node.prop}"
        if type(node) is P.SBin and node.op in ('+', '-', '*', '/'):
            said = f"{written(node.left, node.op if node.op in '*/' else None)} {node.op} {written(node.right, node.op)}"
            return f'({said})' if over in ('-', '*', '/') and (over != '-' or node.op in '+-') else said
        raise LookupError
    try:
        for step in found:
            worth[step.target] = _settled(step.expr, worth)
        return f'By the end, the answer is {written(worth[result.target])}.'
    except LookupError:
        return None


def _settled(node, worth):
    """The expression with each earlier value of the selection put in its place."""
    if isinstance(node, P.SVar):
        return worth.get(node.slot, node)
    if type(node) is P.SBin:
        return replace(node, left=_settled(node.left, worth), right=_settled(node.right, worth))
    return node


def _promises(results):
    kept = [(str(one.rule_text or (one.line.text.strip() if one.line is not None else '')), one.status) for one in results]
    return Counter(kept)


def _examples(source, folder, name, read):
    """What the program's own examples say, None where it can't be run safely, or why the run was given up."""
    from ._memory import replay_safety_reason
    from .compiler import compile_source
    program = compile_source(source, folder, name, read, prove=False)
    if replay_safety_reason(program) is not None:
        return None
    said, limit = [], Limit(MOST_SENTENCES)
    try:
        world = program.run(out=said.append, err=said.append, ask=lambda _question: None, testing=True, simulated=True, seed=0,
                            trace=limit)
    except EnglishError as error:
        return limit.said or (said, error.message, None)
    return limit.said or (said, None, [(one.held, one.fact) for one in world.testing if hasattr(one, 'held')])


def _shape(compiler, verb):
    return next(shape for _, proc in compiler.procs.every() for shape in proc.shapes if shape.verb.lower() == verb)


def _sampled(source, changed, roles, gives, here, reading, vocabulary, verb, result, start, folder, name, read):
    """The comparison that `--diff` makes, of a verb with these sentences and one with the call."""
    from .describe import _compare_answers
    names = {role.said: f'probed {role.said}' for role in roles}
    raws = _reworded(reading, here, names, vocabulary)
    links = [None, *LINKS]
    taken = [' '.join(part for part in (links[at], f'a {names[role.said]} ({role.shown})') if part) for at, role in enumerate(roles)]
    heading = f'To {" ".join(["zz_probe", *taken])}, giving ({gives}):\n'
    given = ' '.join(part for role in roles for part in (role.link, f'the {names[role.said]}') if part)

    def beside(text, steps):
        lines = text.splitlines(keepends=True)
        return ''.join([*lines[:start], heading, *(f'  {step}\n' for step in steps), f'  The answer is {result}.\n', *lines[start:]])

    before = beside(source, [raws[line.number].strip() for line in here])
    after = beside(changed, [f'{" ".join(part for part in (verb.capitalize(), given) if part)} and let {result} be the result.'])
    try:
        one, other = (prove_source(text, folder, name, read)[2] for text in (before, after))
        return _compare_answers(one, other, _shape(one, 'zz_probe'), _shape(other, 'zz_probe'), SAMPLES, 0)
    except EnglishError:
        return None


def _check(source, changed, body, at, found, result, verb, roles, let, folder, name, read, judge, old):
    """Refuse unless the compiler reads the new program as the same work."""
    fresh = judge.fresh(changed)
    if fresh:
        problem = fresh[0]
        at = problem.get('line')
        text = changed.splitlines()[at - 1].strip() if at and not problem.get('file') else None
        raise ExtractRefused(f'The new program would have a problem at "{text}": {problem.get("message")} Nothing was changed.',
                             sentence=text)
    results, rules, compiler = prove_source(changed, folder, name, read)
    shape = _shape(compiler, verb)
    names = {role.slot: param.name for role, param in zip(roles, shape.params)}
    if [param.type for param in shape.params] != [role.type for role in roles]:
        raise ExtractRefused('The compiler reads the new verb with other types than the sentences had.')
    steps = shape.sym_body
    made = found if let is None else found[:-1]
    same = len(steps) == len(made) + 1 and isinstance(steps[-1], P.SReturn)
    for old_step, new_step in zip(made, steps) if same else ():
        same = same and isinstance(new_step, P.SAssign) and _same(old_step.expr, new_step.expr, names) \
            and old_step.val_type == new_step.val_type
        if not same:
            break
        names[old_step.target] = new_step.target
    if let is None:
        answer = P.SVar(result.target, result.name, result.val_type)
        same = same and isinstance(steps[-1].expr, P.SVar) and names.get(answer.slot) == steps[-1].expr.slot
    else:
        same = same and _same(found[-1].expr, steps[-1].expr, names)
    if not same or shape.return_type != result.val_type or shape.effects.changes or shape.actual_effects:
        raise ExtractRefused('The new verb could not be shown to do the same steps, so nothing was changed.')
    if len(set(names.values())) != len(names):
        raise ExtractRefused('Two names of the selection would become one in the new verb.')

    before = [one for one in _all_bodies(old)]
    after = [one for one in _all_bodies(compiler) if not any(one is part for part in _bodies(steps))]
    alike = len(before) == len(after)
    for one, other in zip(before, after) if alike else ():
        if one is body:
            call = other[at] if len(other) == len(one) - len(found) + 1 else None
            alike = isinstance(call, P.SCall) and call.proc.verb.lower() == verb and [
                getattr(arg, 'slot', None) for arg in call.args] == [role.slot for role in roles]
            one, other = one[:at] + one[at + len(found):], other[:at] + other[at + 1:]
        elif any(inner is body for inner in _bodies(one)):
            continue
        alike = alike and _alike(one, other)
        if not alike:
            break
    if not alike:
        raise ExtractRefused('Another sentence of the program would be read differently, so nothing was changed.')
    return results, rules, compiler


def _still_promised(reading, old_results, old_rules, results, rules):
    """What is promised now, or a refusal that names the first promise that was lost."""
    before, after = _promises(old_results), _promises(results)
    worse = [(text, status) for text, status in after if status != 'holds' and after[text, status] > before[text, status]]
    worse += [(text, 'no longer proved') for text in old_rules or () if text not in (rules or ())]
    worse += [(text, 'no longer proved') for (text, status), count in before.items()
              if status == 'holds' and after[text, status] < count and not any(text == one for one, _ in worse)]
    if worse:
        text, status = worse[0]
        said = {'fails': 'does not hold', 'unknown': "can't be told"}.get(status, status)
        line = next((line for line in reading.lines if line.raw.strip().split('#')[0].strip() == text), None)
        raise ExtractRefused(f'After this change a promise {said}: {text} The prover goes by what the new verb promises, '
                             'not by its steps, so nothing was changed.', None if line is None else line.number + 1, text)
    return after


def _type_text(compiler, type_):
    said = compiler.type_text(type_)
    return 'USD' if said == 'money' else said


def extract(source, first, last, verb=None, roles=None, folder=None, name=None, read=None, *, samples=True):
    """The checked extraction of lines `first` to `last` (counting from 1), as data, or ExtractRefused."""
    reading, others = read_program(source, folder, name, read)
    here = _selection(reading, first - 1, last - 1)
    vocabulary, reserved = whole_vocabulary(reading, others), reserved_words()
    try:
        judge = _Judge(source, folder, name, [], read)
        old_results, old_rules, old = prove_source(source, folder, name, read)
    except (EnglishError, RenameRefused) as error:
        raise ExtractRefused(f'The program has to be read without problems first: {error}') from None
    if getattr(old.main, 'source_map', None) or getattr(old.main, 'source_language', None):
        raise ExtractRefused('A program in structured or translated English can\'t be changed this way yet.')
    body, at, found = _steps(old, here)
    made, needed, called = {}, {}, {}
    for line, step in zip(here, found):
        if getattr(step.line, 'end_number', None) not in (None, line.number + 1):
            _refuse_at(line, 'goes on over more than one line')
        if not isinstance(step, P.SAssign):
            _refuse_at(line, REASONS.get(type(step).__name__, 'does more than calculate a value'))
        if step.target_kind != 'var':
            _refuse_at(line, 'changes a property that the rest of the program can see')
        if step.lifecycle_spec is not None:
            _refuse_at(line, 'sets a value with a life of its own')
        for one in _pure(step.expr, line, old):
            if one.slot not in made:
                needed.setdefault(one.slot, one)
        if _let(line) is None and step.target not in made:
            _refuse_at(line, 'changes a variable from outside the selection')
        if _let(line) is not None and step.target not in made and any(
                isinstance(one, P.SAssign) and one.target_kind == 'var' and one.target == step.target for one in body[:at]):
            _refuse_at(line, 'makes a variable that was already there')
        shown = _let(line)
        called.setdefault(step.target, line.raw[shown[0]:shown[1]] if shown else step.target)
        made[step.target] = step
    used = {slot: lines for slot, step in made.items()
            if (lines := _elsewhere(reading, tuple(called[slot].lower().split()), here, vocabulary))}
    if len(used) > 1:
        said = ' and '.join(f'"{called[slot]}" (line {lines[0] + 1})' for slot, lines in used.items())
        raise ExtractRefused(f'More than one value is used after these sentences: {said}. A verb gives one answer, so select '
                             'fewer sentences, or move the sentences that use the others into the selection.',
                             next(iter(used.values()))[0] + 1)
    result = made[next(iter(used), found[-1].target)]
    kept_as = called[result.target]
    for name_ in needed.values():
        binding = old.globals.names.get(name_.slot)
        if binding is not None and getattr(binding, 'protected', False):
            line = next(line for line in here if name_.name.lower() in line.raw.lower())
            _refuse_at(line, 'reads private data')
    wanted = [Role(slot, one.name, one.type_, _type_text(old, one.type_)) for slot, one in needed.items()]
    gives = _type_text(old, result.val_type)
    verb = _name_verb(verb, vocabulary, reserved)
    locals_ = {tuple(one.lower().split()) for one in called.values()}
    _name_roles(wanted, dict(roles or {}), vocabulary, reserved, locals_)

    let = _let(here[-1])
    if let is not None and (found[-1].target != result.target or getattr(found[-1].expr, 'type_', result.val_type) != result.val_type):
        let = None
    values = ' '.join(part for role in wanted for part in (role.link, role.said) if part)
    call = f'{verb.capitalize()}{" " + values if values else ""} and let {kept_as} be the result.'
    raws = [line.raw for line in reading.lines]
    top = reading.root(here[0].number)
    while top > 0 and raws[top - 1].strip().startswith('#') and not reading.lines[top - 1].code:
        top -= 1
    start, end = min(top, first - 1), last
    ending = '\r\n' if '\r\n' in source else '\n'
    whole = source.splitlines(keepends=True)
    tail = whole[end - 1][len(raws[end - 1]):]

    def attempt(promise):
        lines = _verb_text(verb, wanted, gives, here, reading, first - 1, last - 1, vocabulary, kept_as, let, promise)
        fresh = [*([''] if start and raws[start - 1].strip() else []), *lines, '', *raws[start:first - 1],
                 here[0].raw[:here[0].indent] + call]
        replaced = ending.join(fresh)
        changed = ''.join(whole[:start]) + replaced + tail + ''.join(whole[end:])
        results, rules, _ = _check(source, changed, body, at, found, result, verb, wanted, let, folder, name, read, judge, old)
        return lines, replaced, changed, _still_promised(reading, old_results, old_rules, results, rules)

    promise = None
    try:
        lines, replaced, changed, after = attempt(None)
    except ExtractRefused as refused:
        promise = _exact_promise(found, result, wanted) if old_results or old_rules else None
        if promise is None:
            raise
        try:
            lines, replaced, changed, after = attempt(promise)
        except ExtractRefused:
            raise refused from None
    ran = _examples(source, folder, name, read)
    runs = ran if isinstance(ran, str) else _examples(changed, folder, name, read)
    stopped = runs if isinstance(runs, str) else None
    if stopped is not None:
        ran = runs = None
    if ran != runs:
        raise ExtractRefused('The two programs were run and did not do the same, so nothing was changed.')
    sampled = _sampled(source, changed, wanted, gives, here, reading, vocabulary, verb, kept_as, start, folder, name, read) if samples else None
    if sampled is not None and sampled.get('status') == 'changed':
        raise ExtractRefused(f'A case gives another answer: {sampled.get("witness")}')
    label = Path(name).name if name else 'program.english'
    return {
        'format': FORMAT, 'format_version': FORMAT_VERSION, 'status': 'ready', 'file': name, 'source_sha256': pin(source),
        'verb': verb, 'heading': lines[0], 'call': call,
        'inputs': [{'value': role.said, 'role': role.name, 'link': role.link, 'type': role.shown} for role in wanted],
        'answer': {'value': kept_as, 'type': gives},
        'promise': promise,
        'kept_inside': [called[slot] for slot in made if slot != result.target],
        'evidence': {
            'steps': 'the compiler reads the same operations on the same inputs, and every other sentence as before',
            'promises': dict(Counter(status for _, status in after.elements())),
            'ran_alike': ran is not None,
            **({} if stopped is None else {'run_stopped': stopped}),
            'sampled': None if sampled is None else sampled.get('comparable_runs', sampled.get('samples_run')),
        },
        'edit': {'first': start + 1, 'last': end, 'text': replaced},
        'diff': ''.join(difflib.unified_diff(source.splitlines(True), changed.splitlines(True), label, label)),
        'text': changed,
    }


def render(report):
    lines = [report['diff'].rstrip(), '', f'New verb   {report["heading"]}', f'Call       {report["call"]}']
    for item in report['inputs']:
        lines.append(f'Takes      {item["value"]} ({item["type"]}) as "{item["role"]}"')
    lines.append(f'Gives      {report["answer"]["value"]} ({report["answer"]["type"]})')
    if report['kept_inside']:
        lines.append(f'Inside     {", ".join(report["kept_inside"])}')
    if report['promise']:
        lines.append(f'Promises   {report["promise"]}')
        lines.append('           It is proved, and a promise that uses these sentences needs it.')
    evidence = report['evidence']
    lines.append(f'Checked    {evidence["steps"]}')
    if evidence['ran_alike']:
        lines.append('           Both programs were run with their examples and did the same.')
    if evidence.get('run_stopped'):
        lines.append(f'Not run    {evidence["run_stopped"]}')
    if evidence['sampled']:
        lines.append(f'           {evidence["sampled"]} sample cases gave the same answers.')
    lines += ['', f'Source     {report["source_sha256"]}']
    if report['inputs']:
        given = report['inputs'][0]['value']
        lines.append(f'Change a role with --called "{given}=a better name", and apply this with --write.')
    return '\n'.join(lines)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding='utf-8')
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(prog='python -m englishscript extract',
                                     description='Move selected calculations into a verb, if the result is proved the same.')
    parser.add_argument('file', help='a .english file')
    parser.add_argument('lines', help='the sentences to move, such as 5-6')
    parser.add_argument('verb', nargs='?', help='the new verb, one word')
    parser.add_argument('--called', action='append', default=[], metavar='VALUE=ROLE',
                        help='what to call a value in the verb, such as "unit cost=at a rate"')
    parser.add_argument('--write', action='store_true', help='change the file instead of showing the change')
    parser.add_argument('--expect', metavar='SHA256', help='refuse unless the file is still the one that was previewed')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args(argv)
    first, _, last = args.lines.partition('-')
    if not first.isdigit() or last and not last.isdigit():
        parser.error('write the lines as 5 or 5-6')
    roles = {}
    for item in args.called:
        value, equals, role = item.partition('=')
        if not equals:
            parser.error('write a role as "unit cost=at a rate"')
        roles[value.strip()] = role.strip()
    path, writing = Path(args.file), False
    try:
        with open(path, encoding='utf-8', newline='') as handle:
            source = handle.read()
        if args.expect and pin(source) != args.expect.lower():
            raise ExtractRefused('The file has changed since it was previewed. Look at a new preview first.')
        report = extract(source, int(first), int(last or first), args.verb, roles, path.parent, args.file)
        if args.write:
            with open(path, encoding='utf-8', newline='') as handle:
                if handle.read() != source:
                    raise ExtractRefused('The file changed while it was being checked. Nothing was written.')
            writing = True
            with open(path, 'w', encoding='utf-8', newline='') as handle:
                handle.write(report['text'])
    except (OSError, UnicodeError) as error:
        from ._command_line import cannot_open, cannot_write
        print((cannot_write if writing else cannot_open)(args.file, error), file=sys.stderr)
        return 1
    except ExtractRefused as refused:
        if args.json:
            print(json.dumps(refused.as_dict(), ensure_ascii=False, indent=2))
        else:
            print(f'Refused: {refused}', file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps({**report, 'written': args.write}, ensure_ascii=False, indent=2))
    else:
        print(render(report) if not args.write else f'Moved lines {args.lines} into "{report["verb"]}".')
    return 0


if __name__ == '__main__':
    sys.exit(main())
