from dataclasses import dataclass
from fractions import Fraction

from .solver import LinearConstraint, Objective, VarSpec, solve_lp_mip


@dataclass(frozen=True)
class Knob:
    name: str
    original: Fraction
    weight: Fraction = Fraction(1)
    whole: bool = False
    low: Fraction | None = None
    high: Fraction | None = None
    unit: str = 'number'


@dataclass(frozen=True)
class Repair:
    status: str
    values: tuple
    cost: Fraction | None
    conflicts: tuple = ()
    minimal: bool = False


def _exact(value):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ValueError('Wish values and weights must be exact numbers.')
    return Fraction(value)


def solve(knobs, constraints, *, max_nodes=10000, max_pivots=50000, diagnostic_budget=32):
    knobs = tuple(knobs)
    constraints = tuple(constraints)
    if isinstance(diagnostic_budget, bool) or not isinstance(diagnostic_budget, int):
        raise ValueError('The wish diagnostic budget must be a whole number.')
    diagnostic_budget = min(diagnostic_budget, 32)
    if not knobs or len(knobs) > 200:
        raise ValueError('A wish needs between 1 and 200 changeable values.')
    names = [k.name for k in knobs]
    if len(names) != len(set(names)) or any(not name or name.startswith('\0') for name in names):
        raise ValueError('Each changeable value needs a distinct name.')
    if len({k.unit for k in knobs}) != 1:
        raise ValueError('Changeable values in one wish must use the same unit.')
    specs, rules, cost = [], [], {}
    for index, knob in enumerate(knobs):
        original, weight = _exact(knob.original), _exact(knob.weight)
        low = _exact(knob.low) if knob.low is not None else None
        high = _exact(knob.high) if knob.high is not None else None
        if weight <= 0:
            raise ValueError('Every change weight must be greater than zero.')
        if knob.whole and original.denominator != 1:
            raise ValueError('A whole-number value must begin as a whole number.')
        plus, minus = f'\0wish:{index}:plus', f'\0wish:{index}:minus'
        specs.extend((VarSpec(knob.name, 'int' if knob.whole else 'rat', lo=low, hi=high),
                      VarSpec(plus, 'rat', lo=Fraction(0)), VarSpec(minus, 'rat', lo=Fraction(0))))
        rules.append(LinearConstraint({knob.name: Fraction(1), plus: Fraction(-1), minus: Fraction(1)}, '=', original))
        cost[plus] = cost[minus] = weight
    base_rules = tuple(rules)
    for constraint in constraints:
        if constraint.op not in ('=', '==', '<=', '>='):
            raise ValueError('A wish requires closed linear constraints.')
        if any(name not in names for name in constraint.coeffs):
            raise ValueError('A wish constraint names an unknown changeable value.')
        rules.append(LinearConstraint({name: _exact(value) for name, value in constraint.coeffs.items()},
                                      constraint.op, _exact(constraint.rhs), constraint.label))
    result = solve_lp_mip(specs, rules, Objective('min', cost), max_bb_nodes=max_nodes, max_pivots=max_pivots)
    if result.status == 'infeasible':
        groups = []
        for index, constraint in enumerate(rules[len(base_rules):]):
            label = constraint.label or f'condition {index + 1}'
            found = next((group for group in groups if group[0] == label), None)
            if found is None:
                found = [label, []]
                groups.append(found)
            found[1].append(constraint)
        core = list(groups)
        complete = True
        for group in groups:
            if diagnostic_budget <= 0:
                complete = False
                break
            diagnostic_budget -= 1
            trial = [item for item in core if item is not group]
            remaining = list(base_rules) + [rule for _, group_rules in trial for rule in group_rules]
            check = solve_lp_mip(specs, remaining, None, max_bb_nodes=min(max_nodes, 1000),
                                 max_pivots=min(max_pivots, 5000))
            if check.status == 'infeasible':
                core = trial
            elif check.status not in ('optimal', 'feasible'):
                complete = False
        return Repair('infeasible', (), None, tuple(group[0] for group in core), complete)
    if result.status != 'optimal':
        return Repair(result.status, (), None)
    values = tuple((knob.name, result.assignment[knob.name]) for knob in knobs)
    computed = sum((knob.weight * abs(result.assignment[knob.name] - knob.original) for knob in knobs), Fraction(0))
    if computed != result.objective_values[0]:
        raise ArithmeticError('The solver returned an inconsistent repair cost.')
    return Repair('optimal', values, computed)


def ahead(compiler, line):
    return (line.terminator == ':' and len(line.tokens) == 4
            and all(token.is_word(word) for token, word in zip(line.tokens, ('wish', 'for', 'changes')))
            and 'wish' not in compiler.procs)


def compile_wish(compiler, lines, index):
    from . import _find_syntax
    from . import _policy_syntax
    from .compiler import Binding, Expr, Scope, Sentence, base, is_opt
    from .lexer import EnglishError
    from .prover import SBetween, SBin, SBool, SCmp, SConst, SField, SIsWhole, SNeg, SOpaque, SVar

    line = lines[index]
    if not line.children:
        Sentence(line).fail('List changeable values and required conditions inside this wish.', teach='sentence_form')
    saved_scope = compiler.scope
    decisions = Scope(saved_scope)
    changes, rules, rule_lines, domains = [], [], [], {}
    requirement_seen = False
    unit = None

    def affine(node):
        if isinstance(node, (SVar, SConst)):
            return True
        if isinstance(node, SNeg):
            return affine(node.inner)
        if isinstance(node, SBin):
            return node.op in ('+', '-', '*', '/') and affine(node.left) and affine(node.right)
        return False

    def condition_allowed(node):
        if isinstance(node, SCmp):
            return node.op in ('==', '=', '<=', '>=') and affine(node.left) and affine(node.right)
        if isinstance(node, SBetween):
            return affine(node.val) and affine(node.lo) and affine(node.hi)
        if isinstance(node, SBool) and node.op == 'and':
            return all(condition_allowed(part) for part in node.parts)
        return False

    def range_refinement(ref):
        if not ref.whole or ref.base_type != 'number' or ref.bounds is None or ref.sym_fn is None:
            return None
        lo, lo_closed, hi, hi_closed = ref.bounds
        if lo is None or hi is None or not lo_closed or not hi_closed:
            return None
        probe = SVar('\0wish:domain', 'wish domain', 'number')
        def range_only(node):
            if isinstance(node, SIsWhole):
                return node.target == probe
            if isinstance(node, SBetween):
                return node.val == probe and isinstance(node.lo, SConst) and isinstance(node.hi, SConst)
            if isinstance(node, SCmp):
                return (node.op in ('<', '<=', '>', '>=') and node.left == probe
                        and isinstance(node.right, SConst))
            if isinstance(node, SBool) and node.op == 'and':
                return all(range_only(part) for part in node.parts)
            return False
        return (Fraction(lo), Fraction(hi)) if range_only(ref.sym_fn(probe)) else None

    try:
        for child in line.children:
            compiler.line = child
            sentence = Sentence(child)
            compiler.needs_block(sentence, False)
            if sentence.eat_word('propose'):
                if requirement_seen:
                    sentence.fail('List changeable values before the required conditions.', teach='sentence_form')
                names = []
                while sentence.peek().kind == 'WORD' and not sentence.at_word('for'):
                    names.append(sentence.next())
                if not names:
                    sentence.fail('Give the proposed value a name.', teach='let_form')
                sentence.expect_word('for')
                compiler.scope = saved_scope
                original = compiler.expr(sentence)
                compiler.need(sentence, original)
                if not isinstance(original.sym, (SVar, SField)) or is_opt(original.declared):
                    sentence.fail_span('Choose a non-optional stored value to change.', original.span, teach='fit')
                if isinstance(original.sym, SField):
                    owner = getattr(original.sym.target, 'type_', None)
                    if owner not in compiler.kinds or original.sym.prop not in compiler.kinds[owner].fields:
                        sentence.fail_span('Choose a stored property to change.', original.span, teach='fit')
                original_type = base(original.type)
                base_type = compiler.base_prim(original_type)
                refinement = compiler.refinements.get(original_type)
                domain = range_refinement(refinement) if refinement is not None else None
                if (refinement is not None and domain is None) or base_type not in ('number', 'money', 'percent', 'time'):
                    sentence.fail_span('Choose an exact number, money, percentage or time.', original.span, teach='fit')
                source_unit = refinement.base_type if refinement is not None else original_type
                if unit is not None and source_unit != unit:
                    sentence.fail_span('All values in one wish must use the same unit.', original.span, teach='fit')
                unit = source_unit
                sentence.expect_word('with')
                sentence.expect_word('weight')
                weight_token = sentence.next()
                if weight_token.kind != 'NUMBER' or weight_token.value <= 0:
                    sentence.fail('A change weight must be a positive number.', weight_token, teach='fit')
                compiler.end(sentence)
                compiler.check_new_name(sentence, names, 'a name')
                name = ' '.join(token.low for token in names)
                compiler.name_is_new(sentence, name, names[0], local=saved_scope is not compiler.globals)
                if name in decisions.names:
                    sentence.fail('Each proposed value needs a distinct name.', names[0], teach='taken')
                if any(entry[3].sym == original.sym for entry in changes):
                    sentence.fail('Each stored value can be proposed only once.', teach='taken')
                slot = f'\0wish:{compiler.uid()}'
                decisions.names[name] = Binding(name, original.type, let=True, slot=slot)
                domains[slot] = domain
                changes.append((name, names, slot, original, Fraction(weight_token.value), child))
            elif sentence.eat_word('require'):
                requirement_seen = True
                if not changes:
                    sentence.fail('List a changeable value before its conditions.', teach='sentence_form')
                compiler.scope = decisions
                condition = compiler.condition(sentence)
                compiler.end(sentence)
                if not condition_allowed(condition.sym):
                    sentence.fail('A wish needs closed linear conditions.', teach='arith')
                _find_syntax._check_nonlinear_sym(condition.sym, {entry[2] for entry in changes},
                                                 sentence, condition.span)
                rules.append(condition)
                rule_lines.append(child)
            else:
                sentence.fail('Inside a wish, write Propose or Require.', teach='sentence_form')
    finally:
        compiler.scope = saved_scope
        compiler.line = line
    if not changes or not rules:
        Sentence(line).fail('A wish needs changeable values and required conditions.', teach='sentence_form')
    metadata = Expr(changes[0][3].type, lambda env: None)
    compiler.propagate_privacy(metadata, *(entry[3] for entry in changes), *rules)
    compiler.record_oracle_dep(*(entry[3] for entry in changes), *rules)
    if metadata.protected:
        _policy_syntax.mark_try_protected(compiler, metadata.protected_from or 'a wish', line.number)
    if metadata.integrity == 'opinion':
        _policy_syntax.mark_try_opinion(compiler, metadata.integrity_from or 'a wish', line.number)
    output_slots = []
    for name, names, _, original, _, child in changes:
        compiler.line = child
        out = compiler.bind_reply(Sentence(child), name, names, original.type, 'the proposed change',
                                  integrity=metadata.integrity, integrity_from=metadata.integrity_from)
        binding = saved_scope.names[out]
        binding.protected = metadata.protected
        binding.protected_from = metadata.protected_from
        binding.global_deps = metadata.global_deps
        binding.role_deps = metadata.role_deps
        binding.call_deps = metadata.call_deps
        binding.field_deps = metadata.field_deps
        binding.source_deps = metadata.source_deps
        _policy_syntax.mark_binding_from_pc(compiler, binding)
        output_slots.append(out)
    compiler.line = line
    slot_names = {entry[2]: entry[0] for entry in changes}

    def step(env):
        choices = []
        targets = set()
        for name, _, slot, original, weight, _ in changes:
            symbol = original.sym
            if isinstance(symbol, SVar):
                target = ('variable', symbol.slot)
            else:
                resolved, owner = _find_syntax._resolve_sym_val(symbol.target, env, compiler)
                if not resolved:
                    raise EnglishError('The wished-for property could not be found.', line,
                                       stage='run', recoverable=True, teach='fit')
                target = ('field', id(owner), symbol.prop)
            if target in targets:
                raise EnglishError('Each stored value can be proposed only once.', line,
                                   stage='run', recoverable=True, teach='taken')
            targets.add(target)
            domain = domains[slot]
            low, high = domain if domain is not None else (None, None)
            choices.append(Knob(name, _exact(original.fn(env)), weight, whole=domain is not None,
                                low=low, high=high, unit=unit))
        constraints = []
        for condition, rule_line in zip(rules, rule_lines):
            label = f'line {rule_line.number}: {rule_line.text.strip()}'
            extracted = _find_syntax._extract_linear_constraints(condition.sym, slot_names, env, label=label, c=compiler)
            if extracted is None:
                raise EnglishError('The wish condition could not be evaluated as a linear rule.', line,
                                   stage='run', recoverable=True, teach='arith')
            constraints.extend(extracted)
        result = solve(choices, constraints)
        if result.status != 'optimal':
            detail = ''
            if result.status == 'infeasible' and result.conflicts:
                detail = ' Conflicting conditions: ' + '; '.join(result.conflicts) + '.'
            raise EnglishError(f'The wish has no proven optimal repair ({result.status}).{detail}', line,
                               stage='run', recoverable=True, teach='fail')
        values = dict(result.values)
        for (name, *_), out in zip(changes, output_slots):
            env.vars[out] = values[name]

    step.sym = SOpaque('Wish for changes', line)
    return index + 1, compiler.located(line, step)
