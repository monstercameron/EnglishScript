from fractions import Fraction

from .prover import SBin, SBool, SCmp, SConst, SIf, SNeg, SNot, SReturn, SSeq, SVar, SWorkout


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
    value.sym = SConst(result, value.type)
    value.literal = True
    return value


def evaluate(sym, fixed=None, limit=100000, refinements=None):
    remaining = [limit]
    fixed = fixed or {}
    refinements = refinements or {}
    seen = set()

    def bounded(value):
        if value is None or isinstance(value, bool):
            return value
        if isinstance(value, (int, Fraction)):
            number = Fraction(value)
            if number.numerator.bit_length() > 16384 or number.denominator.bit_length() > 16384:
                raise EvaluationError('This before running value is too large.')
            return value
        if isinstance(value, str) and len(value) <= 100000:
            return value
        raise EvaluationError('This value cannot be worked out before running.')

    def visit(node, local=None):
        local = local or {}
        remaining[0] -= 1
        if remaining[0] < 0:
            raise EvaluationError('Working out this value before running exceeded the step limit.')
        if getattr(node, 'type_', None) == 'real':
            raise EvaluationError('An approximate real value cannot be worked out before running.')
        if isinstance(node, SConst):
            return bounded(node.value)
        if isinstance(node, SVar):
            if node.slot in local:
                return local[node.slot]
            if node.slot not in fixed or node.slot in seen:
                raise EvaluationError('Before running may read only earlier constant values.')
            seen.add(node.slot)
            try:
                return visit(fixed[node.slot], {})
            finally:
                seen.remove(node.slot)
        if isinstance(node, SNeg):
            return bounded(-visit(node.inner, local))
        if isinstance(node, SBin) and node.op in ('+', '-', '*', '/'):
            left, right = visit(node.left, local), visit(node.right, local)
            if not isinstance(left, (int, Fraction)) or isinstance(left, bool) or not isinstance(right, (int, Fraction)) or isinstance(right, bool):
                raise EvaluationError('This arithmetic cannot be worked out before running.')
            if node.op == '+':
                result = left + right
            elif node.op == '-':
                result = left - right
            elif node.op == '*':
                result = left * right
            elif right == 0:
                raise EvaluationError("I can't divide by zero before running.")
            else:
                result = Fraction(left) / Fraction(right)
            return bounded(result)
        if isinstance(node, SCmp):
            left, right = visit(node.left, local), visit(node.right, local)
            if node.op == '==':
                return left == right
            if node.op == '!=':
                return left != right
            if node.op == '<':
                return left < right
            if node.op == '<=':
                return left <= right
            if node.op == '>':
                return left > right
            if node.op == '>=':
                return left >= right
        if isinstance(node, SNot):
            return not visit(node.inner, local)
        if isinstance(node, SBool):
            if node.op == 'and':
                return all(visit(part, local) for part in node.parts)
            if node.op == 'or':
                return any(visit(part, local) for part in node.parts)
        if isinstance(node, SWorkout):
            workout = node.workout
            if workout.type == 'real' or any(param.type == 'real' for param in workout.params):
                raise EvaluationError('An approximate real value cannot be worked out before running.')
            if (workout.body is None or workout.asks or not workout.sym_body
                    or workout.pre_clauses or workout.post_clauses or workout.fail_clauses
                    or workout.never_fails_line or workout.decreases_sym
                    or workout.type in refinements
                    or any(param.type in refinements for param in workout.params)):
                raise EvaluationError('This worked-out value cannot be evaluated before running.')
            values = [visit(arg, local) for arg in node.args]
            if len(values) != len(workout.params):
                raise EvaluationError('This worked-out value cannot be evaluated before running.')
            scope = {param.name: value for param, value in zip(workout.params, values)}
            try:
                run(workout.sym_body, scope)
            except Returned as answer:
                return bounded(answer.value)
            raise EvaluationError('This worked-out value has no answer before running.')
        raise EvaluationError('This expression cannot be worked out before running; use pure constants and arithmetic.')

    class Returned(Exception):
        def __init__(self, value):
            self.value = value

    def run(steps, local):
        for step in steps:
            remaining[0] -= 1
            if remaining[0] < 0:
                raise EvaluationError('Working out this value before running exceeded the step limit.')
            if isinstance(step, SReturn) and not step.is_stop:
                raise Returned(visit(step.expr, local))
            if isinstance(step, SSeq):
                run(step.steps, local)
            elif isinstance(step, SIf):
                for condition, body in step.branches:
                    if visit(condition, local):
                        run(body, local)
                        break
                else:
                    run(step.else_steps, local)
            elif not isinstance(step, (SReturn, SSeq)):
                raise EvaluationError('This worked-out value cannot be evaluated before running.')

    try:
        return visit(sym)
    except RecursionError:
        raise EvaluationError('This before running value is nested too deeply.') from None
