"""Suggests the "Each time round" sentences a promise needs, after the ordinary prover has settled a copy with them in."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field, is_dataclass
from fractions import Fraction

from ._settle import CHECK_LIMIT
from ._shown import value_of
from .lexer import EnglishError, chapter_of, sentence_on
from .prover import (
    SAssign, SAugAssign, SBin, SBool, SCmp, SConst, SCreate, SField, SIf, SLoop, SLoopCtrl, SNeg, SNoop, SNot,
    SPromise, SReturn, SFail, SSeq, SVar, _format_val,
)
from .runtime import using_currencies

MAX_CANDIDATES = 24
MAX_PATHS = 16
MAX_ROUNDS = 1000
ONE = 'constant'
NUMERIC = ('number', 'money', 'percent')
RELAXED = {'>': 'at least', '>=': 'at least', '<': 'at most', '<=': 'at most'}
ORDER = {'claim': 0, 'total': 1, 'test': 2, 'bound': 3, 'whole': 4}
WHY = {
    'claim': 'this is what the promise says; it is true when the loop starts, and no round breaks it',
    'total': 'what a round adds to one of these it takes from the other, so together they stay the same',
    'test': 'a round only starts while the loop\'s own test holds, and no round goes further than this',
    'bound': 'it is true when the loop starts, and no round takes it past this',
    'whole': 'it starts whole, and each round changes it by a whole amount',
}


class Unfollowed(Exception):
    def __init__(self, line, what):
        self.line, self.what = line, what


@dataclass(frozen=True)
class Candidate:
    loop: int
    kind: str
    text: str


@dataclass
class Loop:
    step: object
    owner: object
    starts: dict
    around: object = None
    limits: list = field(default_factory=list)


def _atom(sym):
    if isinstance(sym, SVar) and sym.type_ in NUMERIC:
        return sym
    if isinstance(sym, SField) and sym.type_ in NUMERIC and isinstance(sym.target, (SVar, SConst)):
        return sym
    return None


def _form(sym, values):
    """This value as a sum of multiples of what a round starts with, or None if it isn't one."""
    if isinstance(sym, SConst) and sym.type_ in NUMERIC and not isinstance(sym.value, bool):
        return {ONE: Fraction(sym.value)} if sym.value else {}
    atom = _atom(sym)
    if atom is not None:
        return values.get(atom, {atom: Fraction(1)})
    if isinstance(sym, SNeg):
        inner = _form(sym.inner, values)
        return None if inner is None else _scaled(inner, -1)
    if isinstance(sym, SBin):
        left, right = _form(sym.left, values), _form(sym.right, values)
        if left is None or right is None:
            return None
        if sym.op in ('+', '-'):
            return _plus(left, _scaled(right, 1 if sym.op == '+' else -1))
        if sym.op == '*' and (_is_constant(left) or _is_constant(right)):
            left, right = (left, right) if _is_constant(right) else (right, left)
            return _scaled(left, right.get(ONE, 0))
        if sym.op == '/' and _is_constant(right) and right:
            return _scaled(left, 1 / right[ONE])
    return None


def _is_constant(form):
    return not set(form) - {ONE}


def _scaled(form, by):
    return {key: value * by for key, value in form.items() if value * by}


def _plus(left, right):
    found = dict(left)
    for key, value in right.items():
        found[key] = found.get(key, 0) + value
    return {key: value for key, value in found.items() if value}


def _written(step):
    """The place a sentence changes, and the value it gives it."""
    if isinstance(step, SAssign) and step.target_kind in ('var', 'field'):
        value = step.expr
    elif isinstance(step, SAugAssign) and step.target_kind in ('var', 'field'):
        value = None
    else:
        return None
    type_ = getattr(step, 'val_type', '') or getattr(value, 'type_', '')
    if step.target_kind == 'var':
        place = SVar(step.target, step.name or str(step.target), type_)
        place = next((one for one in _nodes(value) if isinstance(one, SVar) and one.slot == step.target), place)
    else:
        place = SField(step.target, step.prop, type_)
    if isinstance(step, SAugAssign):
        value = SBin(step.op, SVar(place.slot, place.name, step.expr.type_) if isinstance(place, SVar)
                     else SField(place.target, place.prop, step.expr.type_), step.expr, step.expr.type_)
        place = value.left
    return place, value


def _nodes(root):
    waiting = [root]
    while waiting:
        each = waiting.pop()
        if isinstance(each, (tuple, list)):
            waiting.extend(reversed(each))
        elif is_dataclass(each) and not isinstance(each, type) and type(each).__name__.startswith('S'):
            yield each
            waiting.extend(reversed([getattr(each, name) for name in each.__dataclass_fields__ if name not in ('line', 'proc')]))


class Reader:
    """Finds the loops of a program, and what each round of them does."""

    def __init__(self, compiler):
        self.compiler = compiler
        self.names, self.roles, self.loops, self.promises = {}, {}, [], []
        self.owners = [(None, compiler.main_steps_sym, (), None)]
        for _, proc in compiler.procs.every():
            self.owners += [(shape.line, shape.sym_body, shape.params, shape) for shape in proc.shapes]
        for _, workout in compiler.workouts.every():
            self.owners.append((workout.line, workout.sym_body, workout.params, workout))
        self.answers = {}
        for owner, steps, params, _ in self.owners:
            if owner is not None and not self.is_ours(owner):
                continue
            self.current = owner
            self.roles[self.key(owner)] = {param.name for param in params}
            self.follow(steps, {}, None)
            answers = [node.expr for node in _nodes(steps) if isinstance(node, SReturn) and node.expr is not None]
            if len(answers) == 1:
                self.answers[self.key(owner)] = answers[0]

    @staticmethod
    def key(line):
        return None if line is None else line.number

    @staticmethod
    def is_ours(line):
        return line is not None and chapter_of(line) is None and line.library is None

    def follow(self, steps, starts, around):
        for step in steps or ():
            if isinstance(step, SSeq):
                self.follow(step.steps, starts, around)
            elif isinstance(step, SCreate):
                self.names[step.thing_key] = step.display
                for name, value in step.fields:
                    form = _form(value, starts)
                    if form is not None and getattr(value, 'type_', None) in NUMERIC:
                        starts[SField(SConst(step.thing_key, step.kind), name, value.type_)] = form
            elif isinstance(step, SPromise):
                self.promises.append((step, self.current, around))
            elif isinstance(step, SLoop) and self.is_ours(step.line):
                loop = Loop(step, self.current, dict(starts), around)
                self.loops.append(loop)
                changed = {place for place, _ in filter(None, map(_written, _nodes(step.body)))}
                self.follow(step.body, {place: form for place, form in starts.items() if place not in changed}, loop)
                for place in changed:
                    starts.pop(place, None)
            elif isinstance(step, SIf):
                for _, body in step.branches:
                    self.follow(body, dict(starts), around)
                self.follow(step.else_steps, dict(starts), around)
                for place, _ in filter(None, map(_written, _nodes(step))):
                    starts.pop(place, None)
            elif (written := _written(step)) is not None:
                if isinstance(written[0], SVar) and step.line.text.strip().lower().startswith(f'let the {written[0].name} '):
                    self.roles[self.key(self.current)].add(written[0].name)
                form = _form(written[1], starts)
                starts.pop(written[0], None)
                if form is not None:
                    starts[written[0]] = form

    def rounds(self, loop):
        """What each way through a round changes, as sums of what the round started with."""
        rows = []

        def go(steps, values):
            """Each way on from here that comes to the end of these sentences: what has been changed."""
            ways = [values]
            for step in steps or ():
                found = []
                for now in ways:
                    found += take(step, now)
                ways = found[:MAX_PATHS]
                if len(found) > MAX_PATHS:
                    raise Unfollowed(step.line, f'more than {MAX_PATHS} ways through a round')
            return ways

        def take(step, now):
            if isinstance(step, SSeq):
                return go(step.steps, now)
            if isinstance(step, SIf):
                return [way for _, body in step.branches for way in go(body, now)] + go(step.else_steps, now)
            if isinstance(step, SLoopCtrl):
                if step.kind == 'skip' and step.loop_id == loop.step.loop_id:
                    rows.append(now)
                return []
            if isinstance(step, (SReturn, SFail)):
                return []
            if isinstance(step, SLoop):
                rows.extend(go(step.body, {}))
                return [now]
            written = _written(step)
            if written is not None:
                place, value = written
                if place.type_ in NUMERIC:
                    now = {**now, place: _form(value, {**{key: form for key, form in now.items() if form is not None}})
                           if not any(now.get(node, {}) is None for node in _nodes(value) if _atom(node)) else None}
                    if now[place] is None:
                        self.limit(loop, step.line, f'it changes {self.say(place, loop.owner)} by more than adding, subtracting '
                                                    'or multiplying by a plain number')
                return [now]
            if not isinstance(step, (SNoop, SPromise)):
                self.limit(loop, getattr(step, 'line', None) or loop.step.line, 'what it changes isn\'t followed here')
            return [now]

        rows += go(loop.step.body, {})
        return rows

    def limit(self, loop, line, what):
        if all(one[0] is not line for one in loop.limits):
            loop.limits.append((line, what))

    def say(self, atom, owner):
        roles = self.roles.get(self.key(owner), ())
        if isinstance(atom, SVar):
            return f'the {atom.name}' if atom.slot in roles or atom.name in roles else atom.name
        if isinstance(atom.target, SConst):
            holder = self.names.get(atom.target.value, str(atom.target.value))
        else:
            holder = f'the {atom.target.name}'
        return f"{holder}'s {atom.prop}"

    def sum(self, form, owner, type_):
        said = ''
        for atom, by in form.items():
            size = abs(by)
            if atom is ONE:
                text = _format_val(size, type_)
            else:
                text = self.say(atom, owner) if size == 1 else f'{_format_val(size, "number")} * {self.say(atom, owner)}'
            said += (' - ' if by < 0 else ' + ') + text if said else ('-' if by < 0 else '') + text
        return said or _format_val(Fraction(0), type_)

    def candidates(self, at, claims):
        loop = self.loops[at]
        try:
            rows = self.rounds(loop)
        except Unfollowed as stop:
            self.limit(loop, stop.line, stop.what)
            rows = []
        steps = {}
        for row in rows:
            for place in row:
                steps.setdefault(place, [])
        for place, changes in steps.items():
            for row in rows:
                after = row.get(place, {place: Fraction(1)})
                changes.append(None if after is None else _plus(after, {place: Fraction(-1)}))
        found = [Candidate(at, 'claim', text) for text in claims]
        for type_ in NUMERIC:
            places = [place for place, changes in steps.items() if place.type_ == type_ and None not in changes]
            found += [Candidate(at, 'total', text) for text in self.totals(loop, places, steps, type_)]
        for part in self.tests(loop.step.cond):
            left, right = _form(part.left, {}), _form(part.right, {})
            type_ = getattr(part.left, 'type_', None)
            if left and right is not None and type_ in NUMERIC:
                found.append(Candidate(at, 'test', f'{self.sum(left, loop.owner, type_)} is {RELAXED[part.op]} '
                                                   f'{self.sum(right, loop.owner, type_)}'))
        for place, changes in steps.items():
            found += [Candidate(at, kind, text) for kind, text in self.bounds(loop, place, changes)]
        return list({one.text: one for one in reversed(found)}.values())[::-1]

    @staticmethod
    def tests(cond):
        waiting = [cond]
        while waiting:
            each = waiting.pop(0)
            if isinstance(each, SBool) and each.op == 'and':
                waiting.extend(each.parts)
            elif isinstance(each, SCmp) and each.op in RELAXED:
                yield each

    def totals(self, loop, places, steps, type_):
        """Sums that every way through a round leaves as they were."""
        columns = [{(row, key): value for row, change in enumerate(steps[place]) for key, value in change.items()}
                   for place in places]
        for weights in _balanced(columns):
            shared = _whole_numbers(weights)
            total = {place: by for place, by in zip(places, shared) if by}
            if len(total) < 2:
                continue
            start = {}
            for place, by in total.items():
                if place not in loop.starts:
                    break
                start = _plus(start, _scaled(loop.starts[place], by))
            else:
                yield f'{self.sum(total, loop.owner, type_)} is {self.sum(start, loop.owner, type_)}'

    def bounds(self, loop, place, changes):
        name, start = self.say(place, loop.owner), loop.starts.get(place)
        signs = {(change.get(ONE, 0) > 0) - (change.get(ONE, 0) < 0) if _is_constant(change) else None
                 for change in changes if change is not None}
        if start is not None:
            first = self.sum(start, loop.owner, place.type_)
            if -1 not in signs:
                yield 'bound', f'{name} is at least {first}'
            if 1 not in signs:
                yield 'bound', f'{name} is at most {first}'
        if start is None or not _is_constant(start) or start.get(ONE, 0) > 0:
            yield 'bound', f'{name} is at least {_format_val(Fraction(0), place.type_)}'
        if place.type_ == 'number' and None not in changes and all(
                value.denominator == 1 for change in (*changes, start or {}) for value in change.values()):
            yield 'whole', f'{name} is a whole number'


def _balanced(columns):
    """Weights for these columns, one set for each way they cancel out in every row."""
    rows = [[column.get(key, Fraction(0)) for column in columns] for key in dict.fromkeys(key for one in columns for key in one)]
    pivots, at = [], 0
    for column in range(len(columns)):
        pivot = next((row for row in range(at, len(rows)) if rows[row][column]), None)
        if pivot is None:
            continue
        rows[at], rows[pivot] = rows[pivot], rows[at]
        rows[at] = [value / rows[at][column] for value in rows[at]]
        for row in range(len(rows)):
            if row != at and rows[row][column]:
                rows[row] = [value - rows[row][column] * lead for value, lead in zip(rows[row], rows[at])]
        pivots.append(column)
        at += 1
    for free in (column for column in range(len(columns)) if column not in pivots):
        weights = [Fraction(0)] * len(columns)
        weights[free] = Fraction(1)
        for row, column in enumerate(pivots):
            weights[column] = -rows[row][free]
        yield weights


def _whole_numbers(weights):
    size = math.lcm(*(weight.denominator for weight in weights))
    whole = [weight * size for weight in weights]
    shared = math.gcd(*(int(weight) for weight in whole)) or 1
    first = next(weight for weight in whole if weight)
    return [weight / shared * (1 if first > 0 else -1) for weight in whole]


class Copies:
    """The program with sentences added in memory, each read and proved as a program of its own."""

    def __init__(self, source, folder, name, read, limit):
        self.source, self.where, self.limit = source, (folder, name, read), limit
        self.newline = '\r\n' if '\r\n' in source else '\n'
        self.lines = source.split(self.newline)
        self.known, self.proofs = {}, 0
        self.places = []

    def place(self, loop):
        line = loop.step.line
        clauses = [one for _, one in loop.step.inv_clauses] or ([loop.step.inv_line] if loop.step.inv_line is not None else [])
        after = max([line.end_number or line.number, *(one.end_number or one.number for one in clauses)])
        first = line.children[0]
        written = self.lines[first.number - 1]
        self.places.append((after, written[:len(written) - len(written.lstrip())]))

    def order(self, chosen):
        """From the last place to the first, so that adding one sentence moves no place still to come."""
        return sorted(range(len(chosen)), key=lambda at: (self.places[chosen[at].loop][0], at), reverse=True)

    def text(self, chosen):
        lines = list(self.lines)
        for at in self.order(chosen):
            after, pad = self.places[chosen[at].loop]
            lines.insert(after, f'{pad}{sentence(chosen[at])}')
        return self.newline.join(lines)

    def prove(self, chosen):
        """The results with these sentences in: (each added sentence's own verdict, the others by where they were written)."""
        from .compiler import prove_source
        chosen = tuple(chosen)
        if chosen in self.known:
            return self.known[chosen]
        if self.proofs >= self.limit:
            raise Enough
        self.proofs += 1
        self.known[chosen] = None
        added = {}
        for at in self.order(chosen):
            added = {other: number + 1 for other, number in added.items()}
            added[at] = self.places[chosen[at].loop][0] + 1
        by_line = {number: at for at, number in added.items()}
        try:
            results, _, _ = prove_source(self.text(chosen), *self.where)
        except EnglishError as error:
            number = getattr(getattr(error, 'line', None), 'number', None)
            self.known[chosen] = by_line.get(number), None
            return self.known[chosen]
        own, others = {at: [] for at in range(len(chosen))}, {}
        for one in results:
            if one.line is not None and Reader.is_ours(one.line) and one.line.number in by_line:
                own[by_line[one.line.number]].append(one)
                continue
            others.setdefault(self.key(one, sorted(by_line)), []).append(one)
        self.known[chosen] = own, others
        return self.known[chosen]

    @staticmethod
    def key(result, added=()):
        line = result.line
        if line is None:
            return None, None, result.rule_text
        if not Reader.is_ours(line):
            return str(getattr(line, 'unit', None) or line.library), line.number, result.rule_text
        return '', line.number - sum(1 for number in added if number < line.number), result.rule_text


class Enough(Exception):
    pass


def sentence(candidate):
    return f'Each time round, {candidate.text}.'


def _settled(results):
    return bool(results) and all(one.status == 'holds' for one in results)


def _reached(results):
    return any('never reached' not in (one.message or '') for one in results)


class Search:
    def __init__(self, copies, before):
        self.copies, self.before, self.finished = copies, before, True

    def standing(self, chosen):
        """The most of these that are true at the start of every round, each relying on nothing but the others."""
        chosen = tuple(chosen)
        while chosen:
            own, others = self.copies.prove(chosen)
            if others is None:
                if own is None:
                    if len(chosen) == 1:
                        return ()
                    kept = tuple(one for one in chosen if self.copies.prove((one,))[1] is not None)
                    if kept == chosen:
                        return ()
                    chosen = kept
                else:
                    chosen = chosen[:own] + chosen[own + 1:]
                continue
            kept = tuple(one for at, one in enumerate(chosen) if _settled(own[at]))
            if kept == chosen:
                return chosen
            chosen = kept
        return ()

    def enough(self, goal, chosen):
        """Do these sentences all hold, settle the goal, and lose nothing that held before?"""
        own, others = self.copies.prove(chosen)
        if others is None or not all(_settled(own[at]) for at in range(len(chosen))):
            return False
        now = others.get(goal)
        if not _settled(now) or not _reached(now):
            return False
        return all(_settled(others.get(key)) and _reached(others[key]) == _reached(results)
                   for key, results in self.before.items() if _settled(results))

    def fewest(self, goal, standing):
        ranked = sorted(standing, key=lambda one: (ORDER[one.kind], len(one.text), one.loop, one.text))
        chosen, self.finished = tuple(standing), False
        try:
            for one in ranked:
                if self.enough(goal, (one,)):
                    self.finished = True
                    return (one,)
            for one in reversed(ranked):
                fewer = self.standing(other for other in chosen if other is not one) if one in chosen else ()
                if fewer and self.enough(goal, fewer):
                    chosen = fewer
            self.finished = True
        except Enough:
            pass
        return chosen


def _claims(reader, line, key):
    """What a promise says, in the words a loop of the same body could use."""
    text = line.text.strip().rstrip('.')
    opening = re.match(r'(In every case|By the end|Here), ', text)
    if opening is None:
        return []
    text = text[opening.end():]
    answer = reader.answers.get(key)
    if re.search(r'\bthe answer\b', text, re.IGNORECASE):
        form = None if answer is None else _form(answer, {})
        if not form:
            return []
        text = re.sub(r'\bthe answer\b', lambda _: reader.sum(form, line if key is None else _owner(reader, key), answer.type_),
                      text, flags=re.IGNORECASE)
    parts = text.split(' and ')
    return [text] if len(parts) == 1 or ' or ' in text or 'between' in text else [text, *parts]


def _owner(reader, key):
    return next(owner for owner, *_ in reader.owners if reader.key(owner) == key)


def _owner_of(reader, line):
    """The verb or worked-out value this line is written in."""
    def holds(outer):
        return outer is line or any(holds(child) for child in outer.children)

    return next((owner for owner, *_ in reader.owners if owner is not None and holds(owner)), None)


class Simulation:
    """Goes through a loop with the values the program starts it with, in exact arithmetic."""

    def __init__(self, loop):
        self.loop = loop
        self.values = {place: form.get(ONE, Fraction(0)) for place, form in loop.starts.items() if _is_constant(form)}

    def value(self, sym):
        if isinstance(sym, SConst):
            return sym.value
        if _atom(sym) is not None and sym in self.values:
            return self.values[sym]
        if isinstance(sym, SNeg):
            return -self.value(sym.inner)
        if isinstance(sym, SBin) and sym.op in ('+', '-', '*', '/'):
            left, right = self.value(sym.left), self.value(sym.right)
            if sym.op == '/' and not right:
                raise Unfollowed(None, 'a division by zero')
            return left + right if sym.op == '+' else left - right if sym.op == '-' else left * right if sym.op == '*' else left / right
        if isinstance(sym, SCmp) and sym.op in COMPARE:
            return COMPARE[sym.op](self.value(sym.left), self.value(sym.right))
        if isinstance(sym, SBool):
            found = [self.value(part) for part in sym.parts]
            return all(found) if sym.op == 'and' else any(found)
        if isinstance(sym, SNot):
            return not self.value(sym.inner)
        raise Unfollowed(None, 'a value')

    def run(self, steps):
        for step in steps or ():
            if isinstance(step, SSeq):
                left = self.run(step.steps)
            elif isinstance(step, SIf):
                body = next((body for cond, body in step.branches if self.value(cond)), step.else_steps)
                left = self.run(body)
            elif isinstance(step, SLoopCtrl) and step.loop_id == self.loop.step.loop_id:
                left = step.kind
            elif (written := _written(step)) is not None:
                self.values[written[0]] = self.value(written[1])
                left = None
            elif isinstance(step, (SNoop, SPromise)):
                left = None
            else:
                raise Unfollowed(step.line, 'a sentence')
            if left is not None:
                return left
        return None

    def first_broken(self, claim, reader):
        """The first round after which this is no longer true, or None."""
        loop = self.loop.step
        try:
            count = None if loop.kind != 'repeat' else self.value(loop.count_expr)
            if loop.kind not in ('while', 'repeat') or not self.value(claim):
                return None
            shown = [node for node in dict.fromkeys(node for node in _nodes(claim) if _atom(node))]
            for number in range(1, MAX_ROUNDS + 1):
                if count is not None and number > count or loop.cond is not None and not self.value(loop.cond):
                    return None
                before = [self.values[place] for place in shown]
                left = self.run(loop.body)
                if not self.value(claim):
                    return {'round': number,
                            'values': [{'value': name, 'before': value_of(reader.compiler, name, _format_val(old, place.type_)),
                                        'after': value_of(reader.compiler, name,
                                                          _format_val(self.values[place], place.type_))}
                                       for name, place, old in zip((reader.say(one, self.loop.owner) for one in shown),
                                                                   shown, before)]}
                if left == 'stop':
                    return None
        except (Unfollowed, KeyError, TypeError):
            return None
        return None


COMPARE = {
    '>': lambda a, b: a > b, '>=': lambda a, b: a >= b, '<': lambda a, b: a < b, '<=': lambda a, b: a <= b,
    '==': lambda a, b: a == b, '!=': lambda a, b: a != b,
}


def suggest_loop_promises(source, folder=None, name=None, read=None, *, limit=CHECK_LIMIT):
    """The sentences that would settle this program's undecided promises, as data. The source is never changed."""
    from .compiler import prove_source
    results, _, compiler = prove_source(source, folder, name, read)
    with using_currencies(compiler.currencies):
        return _suggested(source, folder, name, read, results, compiler, limit)


def _suggested(source, folder, name, read, results, compiler, limit):
    copies = Copies(source, folder, name, read, limit)
    before = {}
    for one in results:
        before.setdefault(copies.key(one), []).append(one)
    reader = Reader(compiler)
    for loop in reader.loops:
        copies.place(loop)
    search = Search(copies, before)
    report = {'suggestions': [], 'unsettled': [],
              'elsewhere': sum(1 for key, found in before.items() if key[0] != '' and any(one.status == 'unknown' for one in found))}
    waiting = [key for key, found in before.items()
               if key[0] == '' and key[2] is None and any(one.status == 'unknown' for one in found)
               and not any(one.status == 'fails' for one in found)]
    ran_out = False
    while waiting:
        goal = waiting.pop(0)
        line = before[goal][0].line
        owner = _owner_of(reader, line)
        near = [at for at, loop in enumerate(reader.loops) if reader.key(loop.owner) == reader.key(owner)
                and (owner is not None or loop.step.line.number <= line.number)]
        chosen, candidates = (), []
        if near and not ran_out:
            claims = _claims(reader, line, reader.key(owner))
            each = [reader.candidates(at, claims) for at in near]
            for at, own in zip(near, each):
                nested = [Candidate(at, one.kind, one.text) for other, found in zip(near, each) for one in found
                          if other != at and (reader.loops[other].around is reader.loops[at]
                                              or reader.loops[at].around is reader.loops[other])]
                candidates += list({one.text: one for one in reversed(own + nested)}.values())[::-1][:MAX_CANDIDATES]
            try:
                candidates.sort(key=lambda one: (one.loop, ORDER[one.kind], len(one.text), one.text))
                standing = search.standing(candidates)
                chosen = search.fewest(goal, standing) if standing and search.enough(goal, standing) else ()
            except Enough:
                ran_out, chosen = True, ()
        if not chosen:
            report['unsettled'].append(_unsettled(reader, before[goal][0], owner, near, candidates, ran_out))
            continue
        _, others = copies.prove(chosen)
        settled = [goal] + [key for key in waiting if _settled(others.get(key)) and _reached(others[key])]
        waiting = [key for key in waiting if key not in settled]
        report['suggestions'].append({
            'evidence': 'proved', 'fewest': search.finished,
            'add': [{'sentence': sentence(one), 'after_line': copies.places[one.loop][0],
                     'text': f'{copies.places[one.loop][1]}{sentence(one)}',
                     'loop': _place(reader.loops[one.loop].step.line), 'because': WHY[one.kind]} for one in chosen],
            'settles': [_place(before[key][0].line) for key in settled],
            'assumptions': sorted({name for key in settled for one in others[key] for name in one.assumptions}),
        })
    report['proofs'] = copies.proofs
    return report


def _place(line):
    return {'line': line.number, 'sentence': sentence_on(line)}


def _unsettled(reader, result, owner, near, candidates, ran_out):
    found = {**_place(result.line), 'reason': None, 'limits': [], 'broken_round': None}
    if ran_out:
        found['reason'] = 'the search stopped at its limit first; --limit raises it'
        return found
    if not near:
        found['reason'] = 'no loop before it in the same body was found, so an "Each time round" sentence can\'t settle it'
        return found
    found['reason'] = f'none of the {len(candidates)} sentences tried settles it' if candidates else 'there was no sentence to try'
    limits = {id(line): (line, what) for at in near for line, what in reader.loops[at].limits if line is not None}
    found['limits'] = [{**_place(line), 'why': what} for line, what in limits.values()]
    claim = next((step for step, _, _ in reader.promises if step.line is result.line), None)
    for at in reversed(near):
        broken = None if claim is None else Simulation(reader.loops[at]).first_broken(claim.cond, reader)
        if broken is not None:
            found['broken_round'] = {**broken, 'loop': _place(reader.loops[at].step.line)}
            break
    return found


def written(report):
    lines = []
    for one in report['suggestions']:
        shown = None
        for added in one['add']:
            if added['loop'] != shown:
                shown = added['loop']
                lines += ['', f'Proved. Add after line {added["after_line"]}, in the loop on line {shown["line"]} ({shown["sentence"]})']
            lines += [f'  {added["sentence"]}', f'    {added["because"][0].upper()}{added["because"][1:]}.']
        lines += ['  With that, the prover settles:']
        lines += [f'    line {claim["line"]}: {claim["sentence"]}' for claim in one['settles']]
        if one['assumptions']:
            lines.append(f'  It relies on what the program already assumes: {", ".join(one["assumptions"])}.')
        if not one['fewest']:
            lines.append('  Fewer sentences may do: the search stopped at its limit first.')
    for one in report['unsettled']:
        lines += ['', f'No loop sentence found for line {one["line"]}: {one["sentence"]}',
                  f'  {one["reason"][0].upper()}{one["reason"][1:]}.']
        lines += [f'  Not followed: line {place["line"]} ({place["sentence"]}): {place["why"]}.' for place in one['limits']]
        if one['broken_round'] is not None:
            broken = one['broken_round']
            lines.append(f'  It stops being true after round {broken["round"]} of the loop on line {broken["loop"]["line"]}: '
                         + ', '.join(f'{value["value"]} goes from {value["before"]} to {value["after"]}'
                                     for value in broken['values']) + '.')
    if report['elsewhere']:
        lines += ['', f'{report["elsewhere"]} undecided in chapters or libraries. Run this on the chapter itself.']
    return lines
