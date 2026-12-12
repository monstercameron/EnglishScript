from __future__ import annotations

from fractions import Fraction


class IntervalError(ValueError):
    pass


class Interval:
    __slots__ = ("lo", "hi", "_terms", "_sources", "_exact")

    def __init__(self, lo, hi, *, _terms=None, _sources=None):
        lo = _fraction(lo)
        hi = _fraction(hi)
        if lo > hi:
            raise IntervalError("an interval's lower end cannot be above its upper end")
        if _terms is None:
            source = object()
            terms = {source: Fraction(1)}
            sources = {source: (lo, hi)}
            exact = True
        else:
            terms = {key: _fraction(value) for key, value in _terms.items() if value}
            sources = dict(_sources or {})
            lo, hi = _affine_bounds(terms, sources)
            exact = True
        self.lo = lo
        self.hi = hi
        self._terms = terms
        self._sources = sources
        self._exact = exact

    @classmethod
    def _from_affine(cls, terms, sources):
        lo, hi = _affine_bounds(terms, sources)
        return cls(lo, hi, _terms=terms, _sources=sources)

    @classmethod
    def _from_bounds(cls, lo, hi, *, exact=True, sources=None):
        result = object.__new__(cls)
        result.lo = _fraction(lo)
        result.hi = _fraction(hi)
        if result.lo > result.hi:
            raise IntervalError("an interval's lower end cannot be above its upper end")
        result._terms = None
        result._sources = dict(sources or {})
        result._exact = bool(exact)
        return result

    @property
    def is_affine(self):
        return self._terms is not None

    @property
    def is_point(self):
        return self.lo == self.hi

    @property
    def is_exact(self):
        return self._exact

    def same_expression(self, other):
        if self is other:
            return True
        return (isinstance(other, Interval) and self.is_affine and other.is_affine
                and self._terms == other._terms and self._sources == other._sources)

    def scale(self, factor):
        factor = _fraction(factor)
        if self._terms is None:
            ends = (self.lo * factor, self.hi * factor)
            return self._from_bounds(min(ends), max(ends), exact=self.is_exact,
                                     sources=self._sources)
        if factor == 0:
            return self._from_affine({}, {})
        return self._from_affine(
            {source: coefficient * factor for source, coefficient in self._terms.items()},
            self._sources,
        )

    def __add__(self, other):
        if not isinstance(other, Interval):
            other = _fraction(other)
            return self._shift(other)
        if self._terms is None or other._terms is None:
            return self._from_bounds(self.lo + other.lo, self.hi + other.hi,
                                     exact=self._independent_exact(other),
                                     sources=self._source_union(other))
        terms, sources = _combine(self, other, Fraction(1))
        return self._from_affine(terms, sources)

    def _shift(self, amount):
        if amount == 0:
            return self
        if self._terms is None:
            return self._from_bounds(self.lo + amount, self.hi + amount,
                                     exact=self.is_exact, sources=self._sources)
        return _from_affine_constant(self, amount)

    def __radd__(self, other):
        return self + other

    def __neg__(self):
        return self.scale(-1)

    def __abs__(self):
        if self.lo <= 0 <= self.hi:
            low = Fraction(0)
        else:
            low = min(abs(self.lo), abs(self.hi))
        high = max(abs(self.lo), abs(self.hi))
        return self._from_bounds(low, high, exact=self.is_exact, sources=self._sources)

    def __sub__(self, other):
        if not isinstance(other, Interval):
            return self._shift(-_fraction(other))
        if self.same_expression(other):
            return self._from_affine({}, {})
        if self._terms is None or other._terms is None:
            return self._from_bounds(self.lo - other.hi, self.hi - other.lo,
                                     exact=self._independent_exact(other),
                                     sources=self._source_union(other))
        terms, sources = _combine(self, other, Fraction(-1))
        return self._from_affine(terms, sources)

    def __rsub__(self, other):
        return (-self)._shift(_fraction(other))

    def __mul__(self, other):
        if not isinstance(other, Interval):
            return self.scale(other)
        if self.same_expression(other):
            high = max(self.lo * self.lo, self.hi * self.hi)
            low = Fraction(0) if self.lo <= 0 <= self.hi else min(self.lo * self.lo, self.hi * self.hi)
            return self._from_bounds(low, high, exact=self.is_exact)
        if self.is_point:
            return other.scale(self.lo)
        if other.is_point:
            return self.scale(other.lo)
        products = (self.lo * other.lo, self.lo * other.hi,
                    self.hi * other.lo, self.hi * other.hi)
        return self._from_bounds(min(products), max(products),
                                 exact=self._independent_exact(other),
                                 sources=self._source_union(other))

    def __rmul__(self, other):
        return self * other

    def __truediv__(self, other):
        if isinstance(other, Interval):
            if other.lo <= 0 <= other.hi:
                raise IntervalError("cannot divide by an interval that includes zero")
            if self.same_expression(other):
                return self._from_affine({None: Fraction(1)}, {})
            reciprocals = (Fraction(1, 1) / other.lo, Fraction(1, 1) / other.hi)
            inverse = self._from_bounds(min(reciprocals), max(reciprocals),
                                        exact=other.is_exact, sources=other._sources)
            return self * inverse
        divisor = _fraction(other)
        if divisor == 0:
            raise IntervalError("cannot divide by zero")
        return self.scale(Fraction(1, 1) / divisor)

    def __rtruediv__(self, other):
        return Interval(other, other) / self

    def __repr__(self):
        return f"Interval({self.lo!r}, {self.hi!r})"

    def _source_union(self, other):
        return {**self._sources, **other._sources}

    def _independent_exact(self, other):
        return (self.is_exact and other.is_exact
                and self._sources.keys().isdisjoint(other._sources))

    def __eq__(self, other):
        return isinstance(other, Interval) and self.lo == other.lo and self.hi == other.hi


def always_compare(value, operator, threshold):
    """Whether every value in an interval satisfies a strict or inclusive comparison."""
    threshold = _fraction(threshold)
    if operator == "<":
        result = value.hi < threshold
    elif operator == "<=":
        result = value.hi <= threshold
    elif operator == ">":
        result = value.lo > threshold
    elif operator == ">=":
        result = value.lo >= threshold
    elif operator == "==":
        result = value.is_point and value.lo == threshold
    elif operator == "!=":
        result = threshold < value.lo or threshold > value.hi
    else:
        raise ValueError(f"unsupported interval comparison: {operator}")
    if not result and not value.is_exact:
        raise IntervalError("the interval is only an enclosure, so this comparison is unknown")
    return result


def could_compare(value, operator, threshold):
    """Whether some value in an interval satisfies a comparison."""
    threshold = _fraction(threshold)
    if not value.is_exact:
        raise IntervalError("the interval is only an enclosure, so possibility is unknown")
    if operator == "<":
        return value.lo < threshold
    if operator == "<=":
        return value.lo <= threshold
    if operator == ">":
        return value.hi > threshold
    if operator == ">=":
        return value.hi >= threshold
    if operator == "==":
        return value.lo <= threshold <= value.hi
    if operator == "!=":
        return not value.is_point or value.lo != threshold
    raise ValueError(f"unsupported interval comparison: {operator}")


def never_compare(value, operator, threshold):
    """Whether no value in an interval satisfies a comparison."""
    return not could_compare(value, operator, threshold)


def _fraction(value):
    if isinstance(value, bool):
        raise TypeError("an interval end must be an exact number")
    try:
        return value if isinstance(value, Fraction) else Fraction(value)
    except (TypeError, ValueError, ZeroDivisionError, OverflowError) as exc:
        raise TypeError("an interval end must be an exact number") from exc


def _affine_bounds(terms, sources):
    lo = hi = Fraction(0)
    for source, coefficient in terms.items():
        if source is None:
            lo += coefficient
            hi += coefficient
            continue
        if source not in sources:
            raise ValueError("missing bounds for an interval source")
        source_lo, source_hi = sources[source]
        ends = (coefficient * source_lo, coefficient * source_hi)
        lo += min(ends)
        hi += max(ends)
    return lo, hi


def _combine(left, right, right_scale):
    terms = dict(left._terms)
    for source, coefficient in right._terms.items():
        updated = terms.get(source, Fraction(0)) + right_scale * coefficient
        if updated:
            terms[source] = updated
        else:
            terms.pop(source, None)
    sources = dict(left._sources)
    for source, bounds in right._sources.items():
        if source in sources and sources[source] != bounds:
            raise ValueError("one interval source cannot have two sets of bounds")
        sources[source] = bounds
    return terms, sources


def _from_affine_constant(interval, amount):
    if interval._terms is None:
        return interval._from_bounds(interval.lo + amount, interval.hi + amount)
    terms = dict(interval._terms)
    if amount:
        terms[None] = terms.get(None, Fraction(0)) + amount
    return interval._from_affine(terms, interval._sources)
