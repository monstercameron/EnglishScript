from dataclasses import dataclass, field
from fractions import Fraction
from functools import lru_cache
from math import factorial, isqrt


_DISTRIBUTION_TYPE = "\0analytical_distribution:"
_FORMAL_PROBABILITY_TYPE = "\0formal_probability"
_MAX_DISTRIBUTION_OUTCOMES = 100_000
_MAX_MIXED_CDF_TERMS = 1_000_000


@dataclass(frozen=True)
class AnalyticalProbabilitySym:
    distribution: object
    threshold: object


class FormalProbability(Fraction):
    def __str__(self):
        return f"{self.numerator}/{self.denominator} analytical lower bound"


def _independent_sum_expr(c, s, first, second):
    from .compiler import Expr
    from .prover import SConst

    span = (first.span[0], second.span[1])
    if _is_empirical_expr(c, first) or _is_empirical_expr(c, second):
        s.fail_span("A Judge chance is empirical and cannot enter an independent sum.", span, teach="fit")
    if first.integrity != "verified" or second.integrity != "verified":
        s.fail_span("An analytical distribution needs verified input.", span, teach="evidence")
    if not first.type.startswith(_DISTRIBUTION_TYPE) or first.type != second.type:
        s.fail_span("An independent sum needs two analytical distributions with the same unit.", span, teach="fit")
    unit = first.type[len(_DISTRIBUTION_TYPE):]
    left_fn, right_fn = first.fn, second.fn

    def build(env):
        try:
            return independent_sum(left_fn(env), right_fn(env))
        except (TypeError, ValueError) as error:
            if env is None:
                raise
            from .lexer import EnglishError
            raise EnglishError(str(error), stage="run", recoverable=True, teach="fit") from None

    result = Expr(_DISTRIBUTION_TYPE + unit, build, literal=first.literal and second.literal)
    c.propagate_privacy(result, first, second)
    if result.literal:
        try:
            distribution = build(None)
        except (TypeError, ValueError) as error:
            s.fail_span(str(error), span, teach="fit")
        result.fn = lambda env, distribution=distribution: distribution
        result.sym = SConst(distribution, result.type)
    return result


def _is_empirical_expr(c, expr):
    direct = expr.key is not None and c.chance_key(expr.key) in c.present
    judged = expr.integrity == "opinion"
    target = getattr(expr, "target", None)
    cached = (
        isinstance(target, tuple)
        and len(target) >= 4
        and target[0] == "field"
        and (target[3].name, target[2]) in c.opinion_fields
    )
    return direct or judged or cached


def _require_verified_expr(s, expr, role):
    if expr.integrity != "verified":
        origin = expr.integrity_from or "an unknown source"
        s.fail_span(
            f"An analytical {role} needs verified input; {origin} is {expr.integrity}.",
            expr.span,
            teach="evidence",
        )


def _mixture_expr(c, s, start_tok):
    from .compiler import Expr
    from .prover import SConst

    components = []
    weights = []
    inputs = []
    unit = None
    while True:
        component = _read_dist_arg(c, s)
        c.need(s, component)
        if _is_empirical_expr(c, component):
            s.fail_span("A Judge chance is empirical and cannot enter an analytical mixture.", component.span, teach="fit")
        _require_verified_expr(s, component, "mixture component")
        if not component.type.startswith(_DISTRIBUTION_TYPE):
            s.fail_span("Every Mixture component must be a declared analytical distribution.", component.span, teach="fit")
        comp_unit = component.type[len(_DISTRIBUTION_TYPE):]
        if unit is None:
            unit = comp_unit
        elif comp_unit != unit:
            s.fail_span(f"Every Mixture component must use the same {unit} unit.", component.span, teach="fit")
        s.expect_word("at")
        weight = c.expr(s)
        c.need(s, weight)
        if _is_empirical_expr(c, weight):
            s.fail_span("A Judge chance is empirical and cannot weight an analytical mixture.", weight.span, teach="fit")
        _require_verified_expr(s, weight, "mixture weight")
        if c.base_prim(weight.type) != "percent":
            s.fail_span("Every Mixture weight must be a literal percentage.", weight.span, teach="fit")
        if not weight.literal:
            s.fail_span("Every Mixture weight must be a verified literal percentage.", weight.span, teach="evidence")
        probability = Fraction(weight.fn(None))
        if probability < 0:
            s.fail_span("A Mixture weight cannot be negative.", weight.span, teach="fit")
        components.append(component)
        weights.append(probability)
        inputs.extend((component, weight))
        if not s.eat_punct(","):
            break
    s.expect_punct(")")
    span = (start_tok.col, s.prev_end(start_tok.end))
    if sum(weights, Fraction(0)) != 1:
        s.fail_span("Mixture weights must sum exactly to 100%.", span, teach="fit")
    if len(components) > _MAX_DISTRIBUTION_OUTCOMES:
        s.fail_span(f"A Mixture can contain at most {_MAX_DISTRIBUTION_OUTCOMES} components.", span, teach="fit")
    comp_fns = tuple(comp.fn for comp in components)
    weight_tuple = tuple(weights)
    distribution_type = _DISTRIBUTION_TYPE + unit

    def build_mixture(env):
        try:
            return mixture(tuple(fn(env) for fn in comp_fns), weight_tuple)
        except (TypeError, ValueError) as error:
            if env is None:
                raise
            from .lexer import EnglishError
            raise EnglishError(str(error), stage="run", recoverable=True, teach="fit") from None

    result = Expr(distribution_type, build_mixture, literal=all(comp.literal for comp in components))
    c.propagate_privacy(result, *inputs)
    if result.literal:
        try:
            distribution = build_mixture(None)
        except (TypeError, ValueError) as error:
            s.fail_span(str(error), span, teach="fit")
        result.fn = lambda env, distribution=distribution: distribution
        result.sym = SConst(distribution, distribution_type)
    return result


def _read_dist_arg(c, s):
    if s.peek().is_punct("("):
        after = s.peek(1)
        if (
            (after.kind == "WORD" and after.is_word("mixture")
             and s.peek(2).is_punct("(") and s.peek(2).col == after.end)
            or (after.is_word("independent") and s.peek(2).is_word("sum") and s.peek(3).is_word("of"))
        ):
            s.next()
            inner = _read_dist_arg(c, s)
            s.expect_punct(")")
            return inner
    tok = s.peek()
    if tok.is_word("mixture") and s.peek(1).is_punct("(") and s.peek(1).col == tok.end:
        return read_primary(c, s)
    if s.at_words("independent", "sum", "of"):
        s.next()
        s.next()
        s.next()
        first = _read_dist_arg(c, s)
        c.need(s, first)
        s.expect_word("and")
        second = _read_dist_arg(c, s)
        c.need(s, second)
        return _independent_sum_expr(c, s, first, second)
    return c.expr(s)


def read_primary(c, s):
    tok = s.peek()
    if tok.kind != "WORD" or not s.peek(1).is_punct("(") or s.peek(1).col != tok.end:
        return None
    name = tok.text.casefold()
    if name not in ("normal", "uniform", "discrete", "mixture", "p"):
        return None
    from .compiler import Expr
    from .prover import SConst, SVar

    s.next()
    s.expect_punct("(")
    if name == "mixture":
        return _mixture_expr(c, s, tok)
    if name == "p":
        first = _read_dist_arg(c, s)
    elif name == "discrete":
        probabilities = []
        outcome_fns = []
        inputs = []
        unit = None
        while True:
            outcome = c.expr(s)
            c.need(s, outcome)
            if _is_empirical_expr(c, outcome):
                s.fail_span("A Judge chance is empirical and cannot define a discrete distribution.", outcome.span, teach="fit")
            _require_verified_expr(s, outcome, "discrete outcome")
            outcome_unit = c.base_prim(outcome.type)
            if unit is None:
                unit = outcome_unit
                allowed = {"number", "time", "money", "percent"}
                if not (unit in allowed or c.is_measure_type(unit)):
                    s.fail_span("Discrete outcomes need a numeric unit.", outcome.span, teach="fit")
            elif outcome_unit != unit:
                s.fail_span(f"Every discrete outcome must use the same {unit} unit.", outcome.span, teach="fit")
            s.expect_word("at")
            weight = c.expr(s)
            c.need(s, weight)
            if _is_empirical_expr(c, weight):
                s.fail_span("A Judge chance is empirical and cannot weight a discrete distribution.", weight.span, teach="fit")
            _require_verified_expr(s, weight, "discrete probability")
            if c.base_prim(weight.type) != "percent":
                s.fail_span("Every Discrete weight must be a literal percentage.", weight.span, teach="fit")
            if not weight.literal:
                s.fail_span("Every Discrete weight must be a verified literal percentage.", weight.span, teach="evidence")
            probability = Fraction(weight.fn(None))
            if probability < 0:
                s.fail_span("A Discrete weight cannot be negative.", weight.span, teach="fit")
            probabilities.append(probability)
            outcome_fns.append(outcome.fn)
            inputs.extend((outcome, weight))
            if not s.eat_punct(","):
                break
        s.expect_punct(")")
        if sum(probabilities, Fraction(0)) != 1:
            s.fail_span("Discrete weights must sum exactly to 100%.", (tok.col, s.prev_end(tok.end)), teach="fit")
        if len(outcome_fns) > _MAX_DISTRIBUTION_OUTCOMES:
            s.fail_span(f"A Discrete distribution can contain at most {_MAX_DISTRIBUTION_OUTCOMES} outcomes.", (tok.col, s.prev_end(tok.end)), teach="fit")
        distribution_type = _DISTRIBUTION_TYPE + unit

        def build_discrete(env):
            return DiscreteDistribution(tuple(fn(env) for fn in outcome_fns), tuple(probabilities), unit)

        result = Expr(distribution_type, build_discrete, literal=all(value.literal for value in inputs[::2]))
        c.propagate_privacy(result, *inputs)
        if result.literal:
            try:
                distribution = build_discrete(None)
            except (TypeError, ValueError) as error:
                s.fail_span(str(error), (tok.col, s.prev_end(tok.end)), teach="fit")
            result.fn = lambda env, distribution=distribution: distribution
            result.sym = SConst(distribution, distribution_type)
        return result
    else:
        first = c.expr(s)
    c.need(s, first)
    s.expect_punct(",")
    second = c.expr(s)
    c.need(s, second)
    s.expect_punct(")")
    if name == "p":
        if _is_empirical_expr(c, first) or _is_empirical_expr(c, second):
            s.fail_span("A Judge chance is empirical and cannot enter an analytical probability calculation.", first.span, teach="fit")
        _require_verified_expr(s, first, "probability")
        _require_verified_expr(s, second, "probability threshold")
        if not first.type.startswith(_DISTRIBUTION_TYPE):
            s.fail_span("P needs an explicitly declared analytical distribution; a Judge chance is empirical.", first.span, teach="fit")
        unit = first.type[len(_DISTRIBUTION_TYPE):]
        if c.base_prim(second.type) != unit:
            s.fail_span(f"P's threshold must use the distribution's {unit} unit.", second.span, teach="fit")
        distribution_fn, threshold_fn = first.fn, second.fn

        def probability(env):
            return FormalProbability(probability_at_most(distribution_fn(env), threshold_fn(env), unit).lower)

        result = Expr(_FORMAL_PROBABILITY_TYPE, probability)
        c.propagate_privacy(result, first, second)
        supported_syms = (
            NormalDistribution, UniformDistribution, UniformSumDistribution,
            DiscreteDistribution, DiscreteUniformSumDistribution, MixtureDistribution,
        )
        if isinstance(first.sym, SConst) and isinstance(first.sym.value, supported_syms) and second.sym is not None:
            result.sym = AnalyticalProbabilitySym(first.sym.value, second.sym)
        elif isinstance(first.sym, SVar) and second.sym is not None:
            result.sym = AnalyticalProbabilitySym(first.sym, second.sym)
        return result
    left_unit = c.base_prim(first.type)
    right_unit = c.base_prim(second.type)
    if _is_empirical_expr(c, first) or _is_empirical_expr(c, second):
        s.fail_span("A Judge chance is empirical and cannot define an analytical distribution.", first.span, teach="fit")
    _require_verified_expr(s, first, "distribution")
    _require_verified_expr(s, second, "distribution")
    allowed = {"number", "time", "money", "percent"}
    if left_unit != right_unit or not (left_unit in allowed or c.is_measure_type(left_unit)):
        s.fail_span(f"{name.capitalize()} needs two values with the same numeric unit.", (first.span[0], second.span[1]), teach="fit")
    left_fn, right_fn = first.fn, second.fn
    distribution_type = _DISTRIBUTION_TYPE + left_unit
    if name == "normal":
        def build(env):
            return NormalDistribution(Fraction(left_fn(env)), Fraction(right_fn(env)), left_unit)
    else:
        def build(env):
            return UniformDistribution(Fraction(left_fn(env)), Fraction(right_fn(env)), left_unit)
    result = Expr(distribution_type, build, literal=first.literal and second.literal)
    c.propagate_privacy(result, first, second)
    if result.literal:
        try:
            distribution = build(None)
        except ValueError as error:
            s.fail_span(str(error), (first.span[0], second.span[1]), teach="fit")
        result.fn = lambda env, distribution=distribution: distribution
        result.sym = SConst(distribution, distribution_type)
    return result


def _support_bounds(distribution):
    if isinstance(distribution, DiscreteDistribution):
        return distribution.outcomes[0], distribution.outcomes[-1]
    if isinstance(distribution, UniformDistribution):
        return distribution.lower, distribution.upper
    if isinstance(distribution, UniformSumDistribution):
        return (
            sum((lo for lo, _ in distribution.bounds), Fraction(0)),
            sum((hi for _, hi in distribution.bounds), Fraction(0)),
        )
    if isinstance(distribution, DiscreteUniformSumDistribution):
        return (
            distribution.outcomes[0] + sum((lo for lo, _ in distribution.bounds), Fraction(0)),
            distribution.outcomes[-1] + sum((hi for _, hi in distribution.bounds), Fraction(0)),
        )
    if isinstance(distribution, NormalDistribution):
        return (distribution.mean, distribution.mean) if distribution.standard_deviation == 0 else None
    if isinstance(distribution, MixtureDistribution):
        parts = [_support_bounds(comp) for comp in distribution.components]
        if any(part is None for part in parts):
            return None
        return min(part[0] for part in parts), max(part[1] for part in parts)
    return None


def distribution_quantile_upper(distribution, confidence):
    confidence = Fraction(confidence)
    if not 0 < confidence <= 1:
        raise ValueError("confidence must be greater than 0 and at most 1")
    if isinstance(distribution, DiscreteDistribution):
        cumulative = Fraction(0)
        for outcome, weight in zip(distribution.outcomes, distribution.probabilities):
            cumulative += weight
            if cumulative >= confidence:
                return outcome
        return distribution.outcomes[-1]
    if isinstance(distribution, UniformDistribution):
        return distribution.lower + confidence * (distribution.upper - distribution.lower)
    if isinstance(distribution, NormalDistribution):
        if distribution.standard_deviation == 0:
            return distribution.mean
        quantile = normal_quantile_upper(confidence)
        return distribution.mean + distribution.standard_deviation * quantile
    bounds = _support_bounds(distribution)
    if bounds is not None:
        low, high = bounds
        if confidence == 1 or low == high:
            return high
        if probability_at_most(distribution, low).lower >= confidence:
            return low
    else:
        if confidence == 1:
            raise ValueError("an unbounded distribution cannot reach 100% at a finite threshold")
        lows, highs = [], []
        for comp in distribution.components:
            comp_bounds = _support_bounds(comp)
            if comp_bounds is not None:
                lows.append(comp_bounds[0])
                highs.append(comp_bounds[1])
            else:
                lows.append(comp.mean - comp.standard_deviation)
                highs.append(comp.mean + comp.standard_deviation * normal_quantile_upper(confidence))
        low = min(lows)
        high = max(highs)
        step = max(Fraction(1), high - low)
        while probability_at_most(distribution, low).lower >= confidence:
            low -= step
            step *= 2
            if step > Fraction(10 ** 9):
                raise ValueError("distribution quantile search exceeded range")
        step = max(Fraction(1), high - low)
        while probability_at_most(distribution, high).lower < confidence:
            high += step
            step *= 2
            if step > Fraction(10 ** 9):
                raise ValueError("distribution quantile search exceeded range")
    tolerance = Fraction(1, 10 ** 6)
    while high - low > tolerance:
        middle = (low + high) / 2
        if probability_at_most(distribution, middle).lower >= confidence:
            high = middle
        else:
            low = middle
    if probability_at_most(distribution, high).lower < confidence:
        raise ValueError("failed to certify outward quantile upper bound")
    return high


def normal_find_comparison(node, env=None):
    from .prover import SCmp, SConst, SVar
    if not isinstance(node, SCmp) or node.op != ">=":
        return None
    probability = node.left
    threshold = node.right
    if not isinstance(probability, AnalyticalProbabilitySym):
        return None
    distribution = probability.distribution
    if isinstance(distribution, SVar):
        if env is None:
            return None
        distribution = env.get(distribution.slot)
    if not isinstance(threshold, SConst) or threshold.type_ != "percent":
        return None
    try:
        bound = distribution_quantile_upper(distribution, Fraction(threshold.value))
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    return SCmp(">=", probability.threshold, SConst(bound, distribution.unit))

@dataclass(frozen=True)
class ProbabilityInterval:
    lower: Fraction
    upper: Fraction
    conditional_on: str

    def __post_init__(self):
        if not 0 <= self.lower <= self.upper <= 1:
            raise ValueError("probability bounds must form an interval from 0 to 1")

    def guarantees_at_least(self, threshold):
        threshold = Fraction(threshold)
        if not 0 <= threshold <= 1:
            raise ValueError("a probability threshold must be from 0 to 1")
        return self.lower >= threshold

    def __str__(self):
        return f"between {self.lower} and {self.upper}, conditional on {self.conditional_on}"


@dataclass(frozen=True)
class NormalDistribution:
    mean: Fraction
    standard_deviation: Fraction
    unit: str = "number"
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "mean", Fraction(self.mean))
        object.__setattr__(self, "standard_deviation", Fraction(self.standard_deviation))
        if self.standard_deviation < 0:
            raise ValueError("a normal distribution cannot have a negative standard deviation")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        object.__setattr__(self, "sources", tuple(self.sources) or (object(),))

    def __str__(self):
        return f"Normal({self.mean}, {self.standard_deviation}) in {self.unit}"


@dataclass(frozen=True)
class UniformDistribution:
    lower: Fraction
    upper: Fraction
    unit: str = "number"
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "lower", Fraction(self.lower))
        object.__setattr__(self, "upper", Fraction(self.upper))
        if self.upper <= self.lower:
            raise ValueError("a uniform distribution needs an upper bound greater than its lower bound")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        object.__setattr__(self, "sources", tuple(self.sources) or (object(),))

    def __str__(self):
        return f"Uniform({self.lower}, {self.upper}) in {self.unit}"


@dataclass(frozen=True)
class UniformSumDistribution:
    bounds: tuple
    unit: str
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        bounds = tuple((Fraction(lower), Fraction(upper)) for lower, upper in self.bounds)
        if len(bounds) < 2 or any(upper <= lower for lower, upper in bounds):
            raise ValueError("a uniform sum needs at least two nonempty ranges")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        object.__setattr__(self, "bounds", bounds)
        object.__setattr__(self, "sources", tuple(self.sources) or (object(),))

    def __str__(self):
        return f"a sum of {len(self.bounds)} independent uniform values in {self.unit}"


@dataclass(frozen=True)
class DiscreteDistribution:
    outcomes: tuple
    probabilities: tuple
    unit: str = "number"
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        outcomes = tuple(Fraction(value) for value in self.outcomes)
        probabilities = tuple(Fraction(value) for value in self.probabilities)
        if not outcomes or len(outcomes) != len(probabilities):
            raise ValueError("a discrete distribution needs matching, nonempty outcomes and probabilities")
        if any(probability < 0 for probability in probabilities) or sum(probabilities, Fraction(0)) != 1:
            raise ValueError("discrete probabilities must be nonnegative and sum exactly to 1")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        combined = {}
        for outcome, probability in zip(outcomes, probabilities):
            combined[outcome] = combined.get(outcome, Fraction(0)) + probability
        ordered = tuple(sorted(combined.items()))
        object.__setattr__(self, "outcomes", tuple(outcome for outcome, _ in ordered))
        object.__setattr__(self, "probabilities", tuple(probability for _, probability in ordered))
        object.__setattr__(self, "sources", tuple(self.sources) or (object(),))

    def __str__(self):
        return f"a discrete distribution over {len(self.outcomes)} values in {self.unit}"


@dataclass(frozen=True)
class DiscreteUniformSumDistribution:
    outcomes: tuple
    probabilities: tuple
    bounds: tuple
    unit: str
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        discrete = DiscreteDistribution(self.outcomes, self.probabilities, self.unit)
        bounds = tuple((Fraction(lower), Fraction(upper)) for lower, upper in self.bounds)
        if not bounds or any(upper <= lower for lower, upper in bounds):
            raise ValueError("a discrete-uniform sum needs at least one nonempty uniform range")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        if len(bounds) > 16:
            raise ValueError("an exact uniform sum can contain at most 16 independent distributions")
        if len(discrete.outcomes) * (1 << len(bounds)) > _MAX_MIXED_CDF_TERMS:
            raise ValueError(f"An exact mixed CDF can require at most {_MAX_MIXED_CDF_TERMS} outcome terms.")
        object.__setattr__(self, "outcomes", discrete.outcomes)
        object.__setattr__(self, "probabilities", discrete.probabilities)
        object.__setattr__(self, "bounds", bounds)
        object.__setattr__(self, "sources", tuple(self.sources) or (object(),))

    def __str__(self):
        return f"a sum of {len(self.outcomes)} discrete values and {len(self.bounds)} independent uniform values in {self.unit}"


@dataclass(frozen=True)
class MixtureDistribution:
    components: tuple
    weights: tuple
    unit: str = "number"
    sources: tuple = field(default=(), repr=False, compare=False)

    def __post_init__(self):
        base_types = (
            NormalDistribution, UniformDistribution, UniformSumDistribution,
            DiscreteDistribution, DiscreteUniformSumDistribution, MixtureDistribution,
        )
        raw_components = tuple(self.components)
        raw_weights = tuple(Fraction(weight) for weight in self.weights)
        if not raw_components or len(raw_components) != len(raw_weights):
            raise ValueError("a mixture distribution needs matching, nonempty components and weights")
        if any(weight < 0 for weight in raw_weights) or sum(raw_weights, Fraction(0)) != 1:
            raise ValueError("mixture weights must be nonnegative and sum exactly to 1")
        if not self.unit:
            raise ValueError("a distribution needs an explicit unit")
        flat_components = []
        flat_weights = []
        collected_sources = list(self.sources)
        for component, weight in zip(raw_components, raw_weights):
            if isinstance(component, EmpiricalChance):
                raise TypeError("an empirical Judge chance cannot enter an analytical mixture")
            if not isinstance(component, base_types):
                raise TypeError("every mixture component must be a declared analytical distribution")
            if component.unit != self.unit:
                raise TypeError(f"mixture component unit {component.unit!r} does not match {self.unit!r}")
            for source in component.sources:
                if source not in collected_sources:
                    collected_sources.append(source)
            if weight == 0:
                continue
            if isinstance(component, MixtureDistribution):
                for sub_comp, sub_weight in zip(component.components, component.weights):
                    flat_components.append(sub_comp)
                    flat_weights.append(weight * sub_weight)
            else:
                flat_components.append(component)
                flat_weights.append(weight)
        if not flat_components:
            raise ValueError("a mixture distribution needs at least one positive-weight component")
        if len(flat_components) > _MAX_DISTRIBUTION_OUTCOMES:
            raise ValueError(f"a mixture can contain at most {_MAX_DISTRIBUTION_OUTCOMES} components")
        object.__setattr__(self, "components", tuple(flat_components))
        object.__setattr__(self, "weights", tuple(flat_weights))
        object.__setattr__(self, "sources", tuple(collected_sources) or (object(),))

    def __str__(self):
        return f"a mixture of {len(self.components)} distributions in {self.unit}"


def mixture(components, weights):
    components = tuple(components)
    if not components:
        raise ValueError("a mixture distribution needs at least one component")
    if isinstance(components[0], EmpiricalChance):
        raise TypeError("an empirical Judge chance cannot enter an analytical mixture")
    unit = getattr(components[0], "unit", None)
    if not unit:
        raise TypeError("every mixture component must be a declared analytical distribution")
    return MixtureDistribution(components, weights, unit)


@dataclass(frozen=True)
class EmpiricalChance:
    value: Fraction
    source: str

    def __post_init__(self):
        object.__setattr__(self, "value", Fraction(self.value))
        if not 0 <= self.value <= 1:
            raise ValueError("an empirical chance must be from 0 to 1")
        if not self.source:
            raise ValueError("empirical confidence must name its source")

    def __str__(self):
        return f"{self.value} empirical chance from {self.source}"


def _threshold_for(distribution, threshold, unit):
    if isinstance(distribution, EmpiricalChance):
        raise TypeError("an empirical Judge chance is not an analytical distribution")
    if not isinstance(distribution, (NormalDistribution, UniformDistribution, UniformSumDistribution, DiscreteDistribution, DiscreteUniformSumDistribution, MixtureDistribution)):
        raise TypeError("probability needs an explicit analytical distribution")
    if unit is not None and unit != distribution.unit:
        raise TypeError(f"threshold unit {unit!r} does not match distribution unit {distribution.unit!r}")
    return Fraction(threshold)


def _with_fresh_source(distribution):
    origin = (object(),)
    if isinstance(distribution, NormalDistribution):
        return NormalDistribution(distribution.mean, distribution.standard_deviation, distribution.unit, origin)
    if isinstance(distribution, UniformDistribution):
        return UniformDistribution(distribution.lower, distribution.upper, distribution.unit, origin)
    if isinstance(distribution, UniformSumDistribution):
        return UniformSumDistribution(distribution.bounds, distribution.unit, origin)
    if isinstance(distribution, DiscreteDistribution):
        return DiscreteDistribution(distribution.outcomes, distribution.probabilities, distribution.unit, origin)
    if isinstance(distribution, DiscreteUniformSumDistribution):
        return DiscreteUniformSumDistribution(distribution.outcomes, distribution.probabilities, distribution.bounds, distribution.unit, origin)
    return distribution


def _mixture_parts(distribution):
    if isinstance(distribution, MixtureDistribution):
        return distribution.components, distribution.weights
    return (distribution,), (Fraction(1),)


def independent_sum(first, second):
    supported = (NormalDistribution, UniformDistribution, UniformSumDistribution, DiscreteDistribution, DiscreteUniformSumDistribution, MixtureDistribution)
    if not isinstance(first, supported) or not isinstance(second, supported):
        raise TypeError("Independent sums need declared analytical distributions.")
    if first.unit != second.unit:
        raise TypeError("An independent sum needs distributions with the same unit.")
    if set(first.sources) & set(second.sources):
        raise ValueError("IndependentSum cannot combine distributions that share a source.")
    if isinstance(first, MixtureDistribution) or isinstance(second, MixtureDistribution):
        left_comps, left_weights = _mixture_parts(first)
        right_comps, right_weights = _mixture_parts(second)
        if len(left_comps) * len(right_comps) > _MAX_DISTRIBUTION_OUTCOMES:
            raise ValueError(f"An independent sum can expand to at most {_MAX_DISTRIBUTION_OUTCOMES} mixture components.")
        combined_comps = []
        combined_weights = []
        for lc, lw in zip(left_comps, left_weights):
            for rc, rw in zip(right_comps, right_weights):
                combined_comps.append(independent_sum(_with_fresh_source(lc), _with_fresh_source(rc)))
                combined_weights.append(lw * rw)
        return MixtureDistribution(tuple(combined_comps), tuple(combined_weights), first.unit, first.sources + second.sources)
    if (isinstance(first, DiscreteDistribution) and isinstance(second, NormalDistribution)) or (
        isinstance(first, NormalDistribution) and isinstance(second, DiscreteDistribution)
    ):
        discrete = first if isinstance(first, DiscreteDistribution) else second
        normal = second if isinstance(second, NormalDistribution) else first
        if len(discrete.outcomes) > _MAX_DISTRIBUTION_OUTCOMES:
            raise ValueError(f"An independent sum can expand to at most {_MAX_DISTRIBUTION_OUTCOMES} mixture components.")
        combined_sources = first.sources + second.sources
        components = tuple(
            NormalDistribution(normal.mean + outcome, normal.standard_deviation, first.unit, combined_sources)
            for outcome in discrete.outcomes
        )
        return MixtureDistribution(components, discrete.probabilities, first.unit, combined_sources)
    if isinstance(first, (DiscreteDistribution, DiscreteUniformSumDistribution)) or isinstance(second, (DiscreteDistribution, DiscreteUniformSumDistribution)):
        if isinstance(first, NormalDistribution) or isinstance(second, NormalDistribution):
            raise TypeError("An independent sum cannot mix Normal distributions with discrete or Uniform distributions.")
        first_outcomes, first_probabilities = _discrete_component(first)
        second_outcomes, second_probabilities = _discrete_component(second)
        work = len(first_outcomes) * len(second_outcomes)
        if work > _MAX_DISTRIBUTION_OUTCOMES:
            raise ValueError(f"An independent sum can expand to at most {_MAX_DISTRIBUTION_OUTCOMES} discrete outcomes.")
        outcomes = tuple(left + right for left in first_outcomes for right in second_outcomes)
        probabilities = tuple(left_weight * right_weight for left_weight in first_probabilities for right_weight in second_probabilities)
        first_bounds = _uniform_component(first)
        second_bounds = _uniform_component(second)
        bounds = first_bounds + second_bounds
        if bounds:
            if len(outcomes) * (1 << min(len(bounds), 16)) > _MAX_MIXED_CDF_TERMS:
                raise ValueError(f"An exact mixed CDF can require at most {_MAX_MIXED_CDF_TERMS} outcome terms.")
            return DiscreteUniformSumDistribution(outcomes, probabilities, bounds, first.unit, first.sources + second.sources)
        return DiscreteDistribution(outcomes, probabilities, first.unit, first.sources + second.sources)
    if isinstance(first, (UniformDistribution, UniformSumDistribution)) and isinstance(
        second, (UniformDistribution, UniformSumDistribution)
    ):
        first_bounds = first.bounds if isinstance(first, UniformSumDistribution) else ((first.lower, first.upper),)
        second_bounds = second.bounds if isinstance(second, UniformSumDistribution) else ((second.lower, second.upper),)
        return UniformSumDistribution(first_bounds + second_bounds, first.unit, first.sources + second.sources)
    if not isinstance(first, NormalDistribution) or not isinstance(second, NormalDistribution):
        raise TypeError("An independent sum cannot mix Normal and Uniform distributions.")
    variance = first.standard_deviation ** 2 + second.standard_deviation ** 2
    numerator_root = isqrt(variance.numerator)
    denominator_root = isqrt(variance.denominator)
    if numerator_root ** 2 != variance.numerator or denominator_root ** 2 != variance.denominator:
        raise ValueError("IndependentSum needs an exactly rational combined standard deviation; this sum has an irrational one.")
    return NormalDistribution(
        first.mean + second.mean,
        Fraction(numerator_root, denominator_root),
        first.unit,
        first.sources + second.sources,
    )


def _discrete_component(distribution):
    if isinstance(distribution, DiscreteUniformSumDistribution):
        return distribution.outcomes, distribution.probabilities
    if isinstance(distribution, DiscreteDistribution):
        return distribution.outcomes, distribution.probabilities
    return (Fraction(0),), (Fraction(1),)


def _uniform_component(distribution):
    if isinstance(distribution, DiscreteUniformSumDistribution):
        return distribution.bounds
    if isinstance(distribution, UniformSumDistribution):
        return distribution.bounds
    if isinstance(distribution, UniformDistribution):
        return ((distribution.lower, distribution.upper),)
    return ()


def _uniform_sum_probability_at_most(bounds, threshold):
    count = len(bounds)
    if count > 16:
        raise ValueError("an exact uniform sum can contain at most 16 independent distributions")
    shift = sum((lower for lower, _ in bounds), Fraction(0))
    width_product = Fraction(1)
    for lower, upper in bounds:
        width_product *= upper - lower
    numerator = Fraction(0)
    for mask in range(1 << count):
        offset = shift
        sign = 1
        for index, (lower, upper) in enumerate(bounds):
            if mask & (1 << index):
                offset += upper - lower
                sign = -sign
        excess = threshold - offset
        if excess > 0:
            numerator += sign * excess ** count
    probability = numerator / (factorial(count) * width_product)
    return min(Fraction(1), max(Fraction(0), probability))


def probability_at_most(distribution, threshold, unit=None):
    threshold = _threshold_for(distribution, threshold, unit)
    if isinstance(distribution, UniformDistribution):
        if threshold < distribution.lower:
            probability = Fraction(0)
        elif threshold >= distribution.upper:
            probability = Fraction(1)
        else:
            probability = (threshold - distribution.lower) / (distribution.upper - distribution.lower)
        return ProbabilityInterval(probability, probability, "the declared uniform distribution")
    if isinstance(distribution, UniformSumDistribution):
        probability = _uniform_sum_probability_at_most(distribution.bounds, threshold)
        return ProbabilityInterval(probability, probability, "the declared independent uniform distributions")
    if isinstance(distribution, DiscreteUniformSumDistribution):
        probability = sum(
            (weight * _uniform_sum_probability_at_most(distribution.bounds, threshold - outcome)
             for outcome, weight in zip(distribution.outcomes, distribution.probabilities)),
            Fraction(0),
        )
        return ProbabilityInterval(probability, probability, "the declared independent discrete and uniform distributions")
    if isinstance(distribution, MixtureDistribution):
        intervals = [probability_at_most(component, threshold, unit) for component in distribution.components]
        lower = sum((weight * interval.lower for weight, interval in zip(distribution.weights, intervals)), Fraction(0))
        upper = sum((weight * interval.upper for weight, interval in zip(distribution.weights, intervals)), Fraction(0))
        return ProbabilityInterval(lower, upper, "the declared finite mixture distribution")
    if isinstance(distribution, DiscreteDistribution):
        probability = sum(
            (weight for outcome, weight in zip(distribution.outcomes, distribution.probabilities) if outcome <= threshold),
            Fraction(0),
        )
        return ProbabilityInterval(probability, probability, "the declared discrete distribution")
    distance = threshold - distribution.mean
    deviation = distribution.standard_deviation
    if deviation == 0:
        probability = Fraction(1) if threshold >= distribution.mean else Fraction(0)
        return ProbabilityInterval(probability, probability, "the declared degenerate normal distribution")
    z = distance / deviation
    lower, upper = _normal_standard_cdf_bounds(z)
    return ProbabilityInterval(lower, upper, "the declared normal distribution with rational outward bounds")


def _atan_bounds(value, terms):
    value = Fraction(value)
    total = Fraction(0)
    power = value
    square = value * value
    for index in range(terms):
        term = power / (2 * index + 1)
        total += term if index % 2 == 0 else -term
        power *= square
    next_term = power / (2 * terms + 1)
    following = total + (next_term if terms % 2 == 0 else -next_term)
    return min(total, following), max(total, following)


@lru_cache(maxsize=1)
def _inverse_sqrt_two_pi_bounds():
    atan_five = _atan_bounds(Fraction(1, 5), 60)
    atan_239 = _atan_bounds(Fraction(1, 239), 20)
    pi_lower = 16 * atan_five[0] - 4 * atan_239[1]
    pi_upper = 16 * atan_five[1] - 4 * atan_239[0]
    scale = 10 ** 60
    q_lower = 2 * pi_lower
    q_upper = 2 * pi_upper
    lower_root = isqrt((q_lower.numerator * scale * scale) // q_lower.denominator)
    upper_root = isqrt((q_upper.numerator * scale * scale) // q_upper.denominator) + 1
    return Fraction(scale, upper_root), Fraction(scale, lower_root)


def _positive_normal_cdf_bounds(z):
    z = Fraction(z)
    if z == 0:
        return Fraction(1, 2), Fraction(1, 2)
    if z > 12:
        half_square = z * z / 2
        denom = Fraction(1)
        term = Fraction(1)
        for index in range(1, 51):
            term = term * half_square / index
            denom += term
        tail_upper = Fraction(1, 2) / (z * denom)
        return max(Fraction(0), Fraction(1) - tail_upper), Fraction(1)
    term = z
    total = Fraction(0)
    index = 0
    tolerance = Fraction(1, 10 ** 40)
    while True:
        total += term if index % 2 == 0 else -term
        next_index = index + 1
        next_term = term * z * z * Fraction(2 * index + 1, 2 * (index + 1) * (2 * index + 3))
        decreasing = z * z * Fraction(2 * index + 1, 2 * (index + 1) * (2 * index + 3)) < 1
        if decreasing and abs(next_term) <= tolerance:
            next_total = total + (next_term if next_index % 2 == 0 else -next_term)
            series_lower, series_upper = min(total, next_total), max(total, next_total)
            break
        term = next_term
        index = next_index
        if index > 10000:
            raise ValueError("normal probability bound exceeded the supported series range")
    scale_lower, scale_upper = _inverse_sqrt_two_pi_bounds()
    lower = Fraction(1, 2) + series_lower * scale_lower
    upper = Fraction(1, 2) + series_upper * scale_upper
    return max(Fraction(0), lower), min(Fraction(1), upper)


def _normal_standard_cdf_bounds(z):
    z = Fraction(z)
    if z < 0:
        lower, upper = _positive_normal_cdf_bounds(-z)
        return 1 - upper, 1 - lower
    return _positive_normal_cdf_bounds(z)


def normal_quantile_upper(confidence):
    confidence = Fraction(confidence)
    if not 0 < confidence < 1:
        raise ValueError("confidence must be greater than 0 and less than 1")
    if confidence <= Fraction(1, 2):
        return Fraction(0)
    low = Fraction(0)
    high = Fraction(1)
    while _positive_normal_cdf_bounds(high)[0] < confidence:
        high *= 2
        if high > 12:
            raise ValueError("confidence is too close to 1 for the supported exact quantile search")
    tolerance = Fraction(1, 10 ** 6)
    while high - low > tolerance:
        middle = (low + high) / 2
        if _positive_normal_cdf_bounds(middle)[0] >= confidence:
            high = middle
        else:
            low = middle
    return high


def normal_departure_limit(deadline, delivery, confidence, unit=None):
    if not isinstance(delivery, NormalDistribution):
        if isinstance(delivery, EmpiricalChance):
            raise TypeError("an empirical Judge chance cannot model delivery time")
        raise TypeError("a departure limit needs a declared normal distribution")
    if unit is not None and unit != delivery.unit:
        raise TypeError(f"deadline unit {unit!r} does not match distribution unit {delivery.unit!r}")
    deadline = Fraction(deadline)
    quantile_bound = normal_quantile_upper(confidence)
    limit = deadline - delivery.mean - delivery.standard_deviation * quantile_bound
    guaranteed = _normal_standard_cdf_bounds(quantile_bound)[0]
    return limit, ProbabilityInterval(guaranteed, Fraction(1), "the declared normal distribution with an outward quantile bound")
