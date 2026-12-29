from __future__ import annotations

from fractions import Fraction

from .lexer import EnglishError
from .prover import (
    SAbs, SAssign, SAugAssign, SBetween, SBin, SBool, SCmp, SCollFirst, SCollLen, SCollUpdate, SCond, SConst,
    SEachValue, SFilter, SIf, SIn, SInColl, SIsNone, SIsWhole, SListLit, SLoop, SLoopCtrl, SMinMax, SNeg, SNot, SOrElse,
    SPromise, SReturn, SRound, SSeq, SSetLit, SStrConcat, SStrLen, SStrTrim, STextTest, SVar, SWhether,
    SWordCount, SWorkout, TEXT_TESTS,
)
from .runtime import ESSet, fmt, remainder, rounded


MAX_NUMBER_BITS = 16384
MAX_TEXT = 100000
MAX_ITEMS = 10000


class EvaluationError(ValueError):
    pass


def ahead(s):
    return s.at_words('before', 'running') and s.peek(2).is_punct(',') and s.peek(3).is_word('let')


def statement(compiler, s):
    if compiler.scope is not compiler.globals:
        s.fail('Before running constants belong at the top level.', teach='let_form')
    for _ in range(3):
        s.next()
    compiler._compile_time_active = True
    try:
        return compiler.let(s)
    finally:
        compiler._compile_time_active = False


def names_block(s):
    words = ('be', 'worked', 'out', 'before', 'running')
    return (s.line.terminator == ':' and len(s.toks) > len(words)
            and all(token.is_word(word) for token, word in zip(s.toks[-len(words) - 1:], words)))


def block_ahead(s):
    return s.at_word('worked') and s.i == len(s.toks) - 5 and names_block(s)


def block(compiler, s, name, declared):
    from .compiler import Effects, Expr, Scope, Workout

    start = s.peek().col
    if compiler.scope is not compiler.globals:
        s.fail('Before running constants belong at the top level.', teach='let_form')
    if declared is None:
        s.fail(f'What sort of value is "the {name}"?', hint=f'Say so in brackets: "Let the {name} (number) always be '
               'worked out before running:".', teach='let_form')
    compiler.needs_block(s, True)
    for _ in range(4):
        s.next()
    workout = Workout(name, declared, [], s.line, unit=compiler.unit)
    scope = Scope(compiler.globals)
    workout.effects = Effects(scope)
    with compiler.fresh(workout=workout), compiler.recording(workout.effects):
        workout.body = compiler.block(s.line.children, scope)
    workout.sym_body = tuple(getattr(step, 'sym', None) for step in workout.body)
    if compiler.lacks_answer(s.line, workout.body):
        s.fail('Not every path through this block reaches an answer.', s.toks[0],
               hint='Finish the block with "The answer is ...".', teach='answer_paths')
    value = compiler.stamp(s, Expr(declared, None), start)
    value.sym = SWorkout(workout, (), s.line)
    return value


def constant(value, type_):
    kinds = {tuple: ('list of ', SListLit), ESSet: ('set of ', SSetLit)}
    prefix, literal = kinds.get(type(value), (None, None))
    if literal is None:
        return SConst(value, type_)
    return literal(tuple(constant(item, type_[len(prefix):]) for item in value), type_)


def fold(compiler, s, value, fixed):
    if not fixed:
        s.fail('A value worked out before running must say "always".', teach='let_form')
    if value.type == 'real':
        s.fail_span('An approximate real value cannot be worked out before running. Use an ordinary "Let" sentence.',
                    value.span, teach='rounding')
    try:
        result = evaluate(value.sym, compiler.fixed_syms, refinements=compiler.refinements)
    except EvaluationError as error:
        s.fail_span(str(error), value.span, teach='let_form')
    value.fn = lambda env, result=result: result
    value.sym = constant(result, value.type)
    value.literal = True
    return value


class _Answer(Exception):
    pass


class _LoopControl(Exception):
    pass


def _bounded(value):
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, Fraction)):
        number = Fraction(value)
        if max(number.numerator.bit_length(), number.denominator.bit_length()) > MAX_NUMBER_BITS:
            raise EvaluationError('This before running value is too large.')
        return value
    if isinstance(value, str) and len(value) <= MAX_TEXT:
        return value
    if isinstance(value, (tuple, ESSet)) and len(value) <= MAX_ITEMS:
        return value
    raise EvaluationError('This value cannot be worked out before running.')


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise EvaluationError('This arithmetic cannot be worked out before running.')
    return value


COMPARE = {
    '==': lambda left, right: left == right, '!=': lambda left, right: left != right,
    '<': lambda left, right: left < right, '<=': lambda left, right: left <= right,
    '>': lambda left, right: left > right, '>=': lambda left, right: left >= right,
}


class _Evaluator:
    def __init__(self, fixed, limit, refinements):
        self.fixed, self.remaining, self.refinements = fixed, limit, refinements
        self.reading = set()

    def spend(self, steps=1):
        self.remaining -= steps
        if self.remaining < 0:
            raise EvaluationError('Working out this value before running exceeded the step limit.')

    def visit(self, node, local):
        self.spend()
        if getattr(node, 'type_', None) == 'real':
            raise EvaluationError('An approximate real value cannot be worked out before running.')
        work = self.VALUES.get(type(node))
        if work is None:
            raise EvaluationError('This expression cannot be worked out before running; use pure constants and arithmetic.')
        return _bounded(work(self, node, local))

    def variable(self, node, local):
        if node.slot in local:
            return local[node.slot]
        if node.slot not in self.fixed or node.slot in self.reading:
            raise EvaluationError('Before running may read only earlier constant values.')
        self.reading.add(node.slot)
        try:
            return self.visit(self.fixed[node.slot], {})
        finally:
            self.reading.remove(node.slot)

    def arithmetic(self, node, local):
        left, right = _number(self.visit(node.left, local)), _number(self.visit(node.right, local))
        if node.op == '+':
            return left + right
        if node.op == '-':
            return left - right
        if node.op == '*':
            return left * right
        if node.op not in ('/', '%'):
            raise EvaluationError('This arithmetic cannot be worked out before running.')
        if right == 0:
            raise EvaluationError("I can't divide by zero before running.")
        return Fraction(left) / Fraction(right) if node.op == '/' else remainder(left, right)

    def comparison(self, node, local):
        return COMPARE[node.op](self.visit(node.left, local), self.visit(node.right, local))

    def between(self, node, local):
        return self.visit(node.lo, local) <= self.visit(node.val, local) <= self.visit(node.hi, local)

    def logic(self, node, local):
        return (all if node.op == 'and' else any)(self.visit(part, local) for part in node.parts)

    def choice(self, node, local):
        return self.visit(node.then_expr if self.visit(node.cond, local) else node.else_expr, local)

    def fallback(self, node, local):
        value = self.visit(node.left, local)
        return self.visit(node.right, local) if value is None else value

    def extreme(self, node, local):
        return (max if node.op == 'max' else min)(self.visit(node.left, local), self.visit(node.right, local))

    def written(self, node, local):
        items = tuple(self.visit(item, local) for item in node.items)
        return ESSet(items) if isinstance(node, SSetLit) else items

    def first(self, node, local):
        return next(iter(self.visit(node.target, local)), None)

    def joined(self, node, local):
        return ''.join(fmt(self.visit(part, local), type_) for part, type_ in node.parts)

    def contains(self, node, local):
        needle, items = self.visit(node.needle, local), self.visit(node.container, local)
        self.spend(len(items))
        return needle in items

    def each(self, node, local):
        for item in self.visit(node.source, local):
            inner = {**local, node.var_slot: item}
            if node.cond is None or self.visit(node.cond, inner):
                yield item, inner

    def kept(self, node, local):
        items = tuple(item for item, _ in self.each(node, local))
        return ESSet(items) if node.type_.startswith('set of ') else items

    def gathered(self, node, local):
        values = [self.visit(node.body, inner) for _, inner in self.each(node, local)]
        if node.form in ('list', 'set'):
            return tuple(values) if node.form == 'list' else ESSet(values)
        result = Fraction(node.form == 'product')
        for value in values:
            result = _bounded(result + value if node.form == 'total' else result * value)
        return result

    def updated(self, node, local):
        items = self.visit(node.target, local)
        self.spend(len(items))
        value = self.visit(node.arg1, local)
        if node.op == 'list_add':
            return (*items, value)
        if node.op == 'set_add':
            return ESSet((*items, value))
        if node.op == 'set_remove':
            return ESSet(item for item in items if item != value)
        if node.op == 'list_remove_val':
            place = items.index(value) if value in items else len(items)
        elif node.op == 'list_remove_end':
            place = 0 if value == 'first' else len(items) - 1
        elif node.op in ('list_remove_at', 'list_set_at') and _number(value).denominator == 1:
            place = int(value) - 1
        else:
            place = None
        if place is None or not items and node.op != 'list_remove_val' or not 0 <= place <= len(items):
            raise EvaluationError('This list has no such item to change before running.')
        if place == len(items) and node.op != 'list_remove_val':
            raise EvaluationError('This list has no such item to change before running.')
        changed = (self.visit(node.arg2, local),) if node.op == 'list_set_at' else ()
        return items[:place] + changed + items[place + 1:]

    def workout(self, node, local):
        workout = node.workout
        if workout.type == 'real' or any(param.type == 'real' for param in workout.params):
            raise EvaluationError('An approximate real value cannot be worked out before running.')
        if (workout.body is None or workout.asks or not workout.sym_body
                or workout.pre_clauses or workout.post_clauses or workout.fail_clauses
                or workout.never_fails_line or workout.decreases_sym
                or len(node.args) != len(workout.params)):
            raise EvaluationError('This worked-out value cannot be evaluated before running.')
        scope = {param.name: self.fitting(self.visit(arg, local), param.type)
                 for param, arg in zip(workout.params, node.args)}
        try:
            self.run(workout.sym_body, scope)
        except _Answer as answer:
            return self.fitting(answer.args[0], workout.type)
        raise EvaluationError('This worked-out value has no answer before running.')

    def fitting(self, value, type_):
        refinement = self.refinements.get(type_)
        if refinement is not None and not refinement.check(value):
            raise EvaluationError(f'This value does not fit {type_}: {refinement.rule_text}.')
        return value

    def run(self, steps, local):
        for step in steps:
            self.spend()
            if isinstance(step, SReturn) and not step.is_stop:
                raise _Answer(self.visit(step.expr, local))
            if isinstance(step, SSeq):
                self.run(step.steps, local)
            elif isinstance(step, SIf):
                self.branch(step, local)
            elif isinstance(step, SAssign) and step.target_kind == 'var' and self.owned(step, local):
                local[step.target] = self.visit(step.expr, local)
            elif isinstance(step, SAugAssign) and step.target_kind == 'var' and self.owned(step, local):
                local[step.target] = self.visit(SBin(step.op, SVar(step.target, '', ''), step.expr, ''), local)
            elif isinstance(step, SLoop):
                self.loop(step, local)
            elif isinstance(step, SLoopCtrl):
                raise _LoopControl(step.kind, step.loop_id)
            elif isinstance(step, SPromise) and step.cond is not None:
                if not self.visit(step.cond, local):
                    raise EvaluationError('A promise in this value does not hold.')
            else:
                raise EvaluationError('This worked-out value cannot be evaluated before running.')

    def owned(self, step, local):
        return step.target in local or step.target not in self.fixed

    def branch(self, step, local):
        for condition, body in step.branches:
            if self.visit(condition, local):
                return self.run(body, local)
        return self.run(step.else_steps, local)

    def loop(self, step, local):
        if step.inv_line is not None or step.decreases_exprs:
            raise EvaluationError('A loop with an "Each time round" promise cannot be worked out before running.')
        for _ in self.rounds(step, local):
            self.spend()
            try:
                self.run(step.body, local)
            except _LoopControl as control:
                kind, loop_id = control.args
                if loop_id != step.loop_id:
                    raise
                if kind == 'stop':
                    break

    def rounds(self, step, local):
        if step.kind == 'each' and step.source is not None:
            for item in self.visit(step.source, local):
                local[step.item_slot] = item
                yield
        elif step.kind == 'repeat' and step.count_expr is not None:
            count = _number(self.visit(step.count_expr, local))
            if count.denominator != 1 or count < 0:
                raise EvaluationError('Repeat takes a whole number that is not negative.')
            for _ in range(int(count)):
                yield
        elif step.kind == 'while' and step.cond is not None:
            while self.visit(step.cond, local):
                yield
        else:
            raise EvaluationError('This loop cannot be worked out before running.')

    VALUES = {
        SConst: lambda self, node, local: node.value,
        SVar: variable, SBin: arithmetic, SCmp: comparison, SBetween: between, SBool: logic, SCond: choice,
        SMinMax: extreme, SListLit: written, SSetLit: written, SCollFirst: first, SStrConcat: joined,
        SOrElse: fallback, SInColl: contains, SFilter: kept, SEachValue: gathered, SCollUpdate: updated, SWorkout: workout,
        SNeg: lambda self, node, local: -_number(self.visit(node.inner, local)),
        SAbs: lambda self, node, local: abs(_number(self.visit(node.inner, local))),
        SNot: lambda self, node, local: not self.visit(node.inner, local),
        SIsNone: lambda self, node, local: self.visit(node.target, local) is None,
        SWhether: lambda self, node, local: self.visit(node.cond, local),
        SIn: lambda self, node, local: self.visit(node.val, local) in [self.visit(one, local) for one in node.options],
        SIsWhole: lambda self, node, local: _number(self.visit(node.target, local)).denominator == 1,
        SRound: lambda self, node, local: rounded(_number(self.visit(node.inner, local)), Fraction(1), node.how),
        SCollLen: lambda self, node, local: Fraction(len(self.visit(node.target, local))),
        SStrLen: lambda self, node, local: Fraction(len(self.visit(node.expr, local))),
        SWordCount: lambda self, node, local: Fraction(len(self.visit(node.expr, local).split())),
        STextTest: lambda self, node, local: TEXT_TESTS[node.op](self.visit(node.left, local), self.visit(node.right, local)),
        SStrTrim: lambda self, node, local: self.visit(node.expr, local).strip(),
    }


def evaluate(sym, fixed=None, limit=100000, refinements=None):
    try:
        return _Evaluator(fixed or {}, limit, refinements or {}).visit(sym, {})
    except RecursionError:
        raise EvaluationError('This before running value is nested too deeply.') from None
    except EnglishError as error:
        raise EvaluationError(error.message) from None
