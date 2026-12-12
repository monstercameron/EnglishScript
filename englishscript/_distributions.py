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


def read_primary(c, s):
    tok = s.peek()
    if tok.kind != "WORD" or not s.peek(1).is_punct("(") or s.peek(1).col != tok.end:
        return None
    name = tok.text.casefold()
    if name not in ("normal", "uniform", "discrete", "p"):
        return None
    from .compiler import Expr
    from .prover import SConst

    def is_empirical(expr):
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

    def require_verified(expr, role):
        if expr.integrity != "verified":
            origin = expr.integrity_from or "an unknown source"
            s.fail_span(
                f"An analytical {role} needs verified input; {origin} is {expr.integrity}.",
                expr.span,
                teach="evidence",
            )

    s.next()
    s.expect_punct("(")
    if name == "p" and s.at_words("independent", "sum", "of"):
        s.next()
        s.next()
        s.next()
        first = c.expr(s)
        c.need(s, first)
        s.expect_word("and")
        second = c.expr(s)
        c.need(s, second)
        first = _independent_sum_expr(c, s, first, second)
    elif name == "discrete":
        probabilities = []
        outcome_fns = []
        inputs = []
        unit = None
        origin = object()
        while True:
            outcome = c.expr(s)
            c.need(s, outcome)
            require_verified(outcome, "discrete outcome")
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
            require_verified(weight, "discrete probability")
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
            return DiscreteDistribution(tuple(fn(env) for fn in outcome_fns), tuple(probabilities), unit, (origin,))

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
        if is_empirical(first) or is_empirical(second):
            s.fail_span("A Judge chance is empirical and cannot enter an analytical probability calculation.", first.span, teach="fit")
        require_verified(first, "probability")
        require_verified(second, "probability threshold")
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
        if isinstance(first.sym, SConst) and isinstance(first.sym.value, (NormalDistribution, UniformDistribution, UniformSumDistribution, DiscreteDistribution)) and second.sym is not None:
            result.sym = AnalyticalProbabilitySym(first.sym.value, second.sym)
        return result
    left_unit = c.base_prim(first.type)
    right_unit = c.base_prim(second.type)
    if is_empirical(first) or is_empirical(second):
        s.fail_span("A Judge chance is empirical and cannot define an analytical distribution.", first.span, teach="fit")
    require_verified(first, "distribution")
    require_verified(second, "distribution")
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


def normal_find_comparison(node):
    from .prover import SCmp, SConst
    if not isinstance(node, SCmp) or node.op != ">=":
        return None
    probability = node.left
    threshold = node.right
    if isinstance(probability, AnalyticalProbabilitySym) and isinstance(probability.distribution, DiscreteDistribution):
        if not isinstance(threshold, SConst) or threshold.type_ != "percent":
            return None
        confidence = Fraction(threshold.value)
        if not 0 < confidence <= 1:
            return None
        cumulative = Fraction(0)
        for outcome, weight in zip(probability.distribution.outcomes, probability.distribution.probabilities):
            cumulative += weight
            if cumulative >= confidence:
                return SCmp(">=", probability.threshold, SConst(outcome, probability.distribution.unit))
        return None
    if not isinstance(probability, AnalyticalProbabilitySym) or not isinstance(probability.distribution, NormalDistribution):
        return None
    if not isinstance(threshold, SConst) or threshold.type_ != "percent":
        return None
    try:
        confidence = Fraction(threshold.value)
        quantile = normal_quantile_upper(confidence)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    bound = probability.distribution.mean + probability.distribution.standard_deviation * quantile
    unit = probability.distribution.unit
    return SCmp(">=", probability.threshold, SConst(bound, unit))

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
    if not isinstance(distribution, (NormalDistribution, UniformDistribution, UniformSumDistribution, DiscreteDistribution, DiscreteUniformSumDistribution)):
        raise TypeError("probability needs an explicit analytical distribution")
    if unit is not None and unit != distribution.unit:
        raise TypeError(f"threshold unit {unit!r} does not match distribution unit {distribution.unit!r}")
    return Fraction(threshold)


def independent_sum(first, second):
    supported = (NormalDistribution, UniformDistribution, UniformSumDistribution, DiscreteDistribution, DiscreteUniformSumDistribution)
    if not isinstance(first, supported) or not isinstance(second, supported):
        raise TypeError("Independent sums need declared analytical distributions.")
    if first.unit != second.unit:
        raise TypeError("An independent sum needs distributions with the same unit.")
    if set(first.sources) & set(second.sources):
        raise ValueError("IndependentSum cannot combine distributions that share a source.")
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
    if set(first.sources) & set(second.sources):
        raise ValueError("IndependentSum cannot combine distributions that share a source.")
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
