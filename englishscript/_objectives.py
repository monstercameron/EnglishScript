from dataclasses import replace
from fractions import Fraction

from .solver import ConstraintModel, LinearConstraint, Objective, SolveResult, solve_model


def _fraction(value):
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)):
        raise ValueError("Priorities need exact rational numbers.")
    return Fraction(value)


def solve_priorities(model, tiers, *, max_steps=100_000):
    if not isinstance(model, ConstraintModel) or model.objectives:
        raise ValueError("Priorities need a Find model without existing objectives.")
    if isinstance(max_steps, bool) or not isinstance(max_steps, int) or max_steps <= 0:
        raise ValueError("The search budget must be a positive whole number.")
    names = set()
    for var in model.vars:
        if var.name in names or var.kind not in ("int", "rat"):
            raise ValueError("Priorities support distinct numeric decision values only.")
        names.add(var.name)
        if not var.domain and (var.lo is None or var.hi is None):
            raise ValueError("Each prioritized decision value needs finite bounds.")
    if not tiers or any(not tier for tier in tiers):
        raise ValueError("Each priority needs at least one weighted objective.")
    checked = []
    for tier in tiers:
        row = []
        for item in tier:
            if not isinstance(item, (tuple, list)) or len(item) not in (2, 3):
                raise ValueError("Each weighted objective needs an objective, a weight, and optionally a normalization scale.")
            objective, weight = item[:2]
            normalization_scale = item[2] if len(item) == 3 else None
            if not isinstance(objective, Objective) or objective.direction not in ("min", "max") or objective.eval_fn is not None:
                raise ValueError("Priorities support affine numeric objectives only.")
            if not set(objective.coeffs).issubset(names):
                raise ValueError("An objective refers to an unknown decision value.")
            weight = _fraction(weight)
            if weight <= 0:
                raise ValueError("Each objective weight must be positive.")
            if normalization_scale is not None:
                normalization_scale = _fraction(normalization_scale)
                if normalization_scale <= 0:
                    raise ValueError("Each objective normalization scale must be positive.")
            coeffs = {name: _fraction(value) for name, value in objective.coeffs.items()}
            normalized_objective = Objective(objective.direction, coeffs, _fraction(objective.const))
            row.append((normalized_objective, weight, normalization_scale))
        checked.append(row)
    used = 0
    scores = []
    constraints = list(model.linear)

    def run(objectives):
        nonlocal used
        if used >= max_steps:
            return SolveResult("limit", {}, (), 0)
        current = replace(model, linear=list(constraints), objectives=objectives)
        result = solve_model(current, max_steps=max_steps - used)
        used += result.steps_used
        return result

    for tier in checked:
        bounds = []
        for objective, weight, normalization_scale in tier:
            extrema = []
            for direction in ("min", "max"):
                result = run([replace(objective, direction=direction)])
                if result.status != "optimal":
                    return SolveResult(result.status, {}, tuple(scores), used)
                extrema.append(result.objective_values[0])
            bounds.append((objective, weight, normalization_scale, extrema[0], extrema[1]))
        total_weight = sum(weight for _, weight, _, _, _ in bounds)
        coefficients = {}
        constant = Fraction(0)
        for objective, weight, normalization_scale, low, high in bounds:
            if high == low:
                continue
            normalizer = normalization_scale or (high - low)
            scale = weight / total_weight / normalizer
            if objective.direction == "min":
                scale = -scale
                constant += weight / total_weight * high / normalizer
            else:
                constant -= weight / total_weight * low / normalizer
            constant += scale * objective.const
            for name, coefficient in objective.coeffs.items():
                coefficients[name] = coefficients.get(name, Fraction(0)) + scale * coefficient
        combined = Objective("max", coefficients, constant)
        result = run([combined])
        if result.status != "optimal":
            return SolveResult(result.status, {}, tuple(scores), used)
        score = result.objective_values[0]
        scores.append(score)
        constraints.append(LinearConstraint(coefficients, "=", score - constant))
    tie_breakers = [Objective("min", {name: Fraction(1)}) for name in sorted(names)]
    result = run(tie_breakers)
    if result.status not in ("optimal", "feasible"):
        return SolveResult(result.status, {}, tuple(scores), used)
    return SolveResult("optimal", result.assignment, tuple(scores), used)
