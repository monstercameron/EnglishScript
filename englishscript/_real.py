"""Finite IEEE-754 values and the explicit boundary back to exact arithmetic.

The compiler keeps the language's exactness and dimension information in its
static type. This module only owns the runtime payload for approximate values.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction

from .lexer import EnglishError


def _bad(message):
    return EnglishError(message, stage="run", recoverable=True, teach="rounding")


def _finite(value):
    if isinstance(value, complex):
        raise _bad("A real calculation cannot produce a complex number.")
    try:
        result = float(value)
    except (OverflowError, TypeError, ValueError):
        raise _bad("This value is too large or is not a real number.") from None
    if not math.isfinite(result):
        raise _bad("A real calculation must stay finite; it produced infinity or not-a-number.")
    return result


def _operand(value):
    return value.value if isinstance(value, RealValue) else _finite(value)


@dataclass(frozen=True, slots=True, eq=False)
class RealValue:
    """A finite binary64 payload. It deliberately has no exact-equality meaning."""

    value: float

    def __post_init__(self):
        object.__setattr__(self, "value", _finite(self.value))

    def __float__(self):
        return self.value

    def __repr__(self):
        return f"RealValue({self.value!r})"

    def __str__(self):
        return repr(self.value)

    def __eq__(self, other):
        raise _bad('Approximate real values have no exact equality; compare with "is at most" or "is at least".')

    __hash__ = None

    def _binary(self, other, op):
        try:
            return RealValue(op(self.value, _operand(other)))
        except EnglishError:
            raise
        except (ArithmeticError, ValueError, OverflowError):
            raise _bad("This real calculation is outside the finite real numbers.") from None

    def __add__(self, other): return self._binary(other, lambda a, b: a + b)
    def __radd__(self, other): return self + other
    def __sub__(self, other): return self._binary(other, lambda a, b: a - b)
    def __rsub__(self, other): return RealValue(_operand(other) - self.value)
    def __mul__(self, other): return self._binary(other, lambda a, b: a * b)
    def __rmul__(self, other): return self * other

    def __truediv__(self, other):
        if _operand(other) == 0.0:
            raise _bad("A real value cannot be divided by zero.")
        return self._binary(other, lambda a, b: a / b)

    def __rtruediv__(self, other):
        if self.value == 0.0:
            raise _bad("A real value cannot be divided by zero.")
        return RealValue(_operand(other) / self.value)

    def __pow__(self, other): return real_power(self, other)
    def __neg__(self): return RealValue(-self.value)
    def __abs__(self): return RealValue(abs(self.value))

    def __lt__(self, other): return self.value < (other.value if isinstance(other, RealValue) else other)
    def __le__(self, other): return self.value <= (other.value if isinstance(other, RealValue) else other)
    def __gt__(self, other): return self.value > (other.value if isinstance(other, RealValue) else other)
    def __ge__(self, other): return self.value >= (other.value if isinstance(other, RealValue) else other)


def as_real(value):
    """Promote an exact finite number or return an existing real unchanged."""
    return value if isinstance(value, RealValue) else RealValue(_finite(value))


def _directed_float(value, direction):
    try:
        rounded = float(value)
    except (OverflowError, ValueError):
        raise _bad("A real interval cannot enclose a value outside finite binary64 numbers.") from None
    if not math.isfinite(rounded):
        raise _bad("A real interval cannot enclose a value outside finite binary64 numbers.")
    represented = Fraction.from_float(rounded)
    if direction == "down" and represented > value:
        rounded = math.nextafter(rounded, -math.inf)
    elif direction == "up" and represented < value:
        rounded = math.nextafter(rounded, math.inf)
    if not math.isfinite(rounded):
        raise _bad("A real interval cannot enclose a value outside finite binary64 numbers.")
    return rounded


@dataclass(frozen=True, slots=True)
class RealEnclosure:
    """A closed interval of finite binary64 endpoints for approximate values."""

    low: float
    high: float

    def __post_init__(self):
        low, high = _finite(self.low), _finite(self.high)
        if low > high:
            raise _bad("A real interval's lower end cannot be above its upper end.")
        object.__setattr__(self, "low", low)
        object.__setattr__(self, "high", high)

    @classmethod
    def point(cls, value):
        value = _operand(value)
        return cls(value, value)

    @classmethod
    def from_exact_bounds(cls, low, high):
        low, high = Fraction(low), Fraction(high)
        if low > high:
            raise _bad("A real interval's lower end cannot be above its upper end.")
        return cls(_directed_float(low, "down"), _directed_float(high, "up"))

    def __add__(self, other):
        if not isinstance(other, RealEnclosure):
            other = self.point(other)
        exact_low = Fraction.from_float(self.low) + Fraction.from_float(other.low)
        exact_high = Fraction.from_float(self.high) + Fraction.from_float(other.high)
        return RealEnclosure(_directed_float(exact_low, "down"),
                             _directed_float(exact_high, "up"))

    def __radd__(self, other):
        return self + other

    def __neg__(self):
        return RealEnclosure(-self.high, -self.low)

    def __sub__(self, other):
        return self + -other

    def __mul__(self, other):
        return self._corners(other, lambda a, b: a * b)

    def __truediv__(self, other):
        if other.low <= 0 <= other.high:
            raise _bad("A real value cannot be divided by zero.")
        return self._corners(other, lambda a, b: a / b)

    def _corners(self, other, op):
        found = [op(Fraction.from_float(a), Fraction.from_float(b))
                 for a in (self.low, self.high) for b in (other.low, other.high)]
        return RealEnclosure.from_exact_bounds(min(found), max(found))


def exact_square_root(value):
    """The square root of a perfect square such as 9 or 1/4, or None."""
    if isinstance(value, bool) or not isinstance(value, (int, Fraction)) or value < 0:
        return None
    value = Fraction(value)
    root = Fraction(math.isqrt(value.numerator), math.isqrt(value.denominator))
    return root if root * root == value else None


def real_sqrt(value):
    x = _operand(value)
    if x < 0:
        raise _bad("A negative number has no real square root.")
    return _checked_math(math.sqrt, x)


def real_exp(value):
    result = _checked_math(math.exp, _operand(value))
    if result.value == 0.0:
        return RealValue(math.nextafter(0.0, math.inf))
    return result


def real_log(value):
    x = _operand(value)
    if x <= 0:
        raise _bad("The natural logarithm needs a number greater than zero.")
    return _checked_math(math.log, x)


def real_sin(value): return _checked_math(math.sin, _operand(value))
def real_cos(value): return _checked_math(math.cos, _operand(value))
def real_tan(value): return _checked_math(math.tan, _operand(value))


def real_sigmoid(value):
    x = _operand(value)
    # Avoid exp overflow while retaining useful precision at both tails.
    if x >= 0:
        z = math.exp(-x)
        result = 1.0 / (1.0 + z)
        if result == 1.0:
            result = math.nextafter(1.0, 0.0)
        return RealValue(result)
    z = math.exp(x)
    result = z / (1.0 + z)
    if result == 0.0:
        result = math.nextafter(0.0, math.inf)
    return RealValue(result)


def real_power(base, exponent):
    a, b = _operand(base), _operand(exponent)
    if a == 0.0 and b < 0.0:
        raise _bad("Zero cannot be raised to a negative power.")
    if a < 0.0 and not b.is_integer():
        raise _bad("A negative number cannot be raised to a non-whole real power.")
    return _checked_math(pow, a, b)


def _checked_math(fn, *args):
    try:
        return RealValue(fn(*args))
    except EnglishError:
        raise
    except (ArithmeticError, ValueError, OverflowError):
        raise _bad("This real calculation is outside the finite real numbers.") from None


def real_to_exact(value, *, places=None, step=None, how="nearest"):
    """Quantize a finite real to an exact Fraction at an explicit gate.

    Exactly one of ``places`` or ``step`` is required. Nearest ties go away
    from zero, matching EnglishScript's exact ``rounded`` operation.
    """
    if not isinstance(value, RealValue):
        raise TypeError("real_to_exact expects a RealValue")
    if (places is None) == (step is None):
        raise ValueError("Choose exactly one rounding gate: places or step")
    exact = Fraction(repr(value.value)) if how == "nearest" else Fraction(value.value)
    if places is not None:
        if isinstance(places, bool) or not isinstance(places, int) or places < 0:
            raise _bad("Decimal places must be a non-negative whole number.")
        quantum = Fraction(1, 10 ** places)
    else:
        try:
            quantum = Fraction(step)
        except (TypeError, ValueError, ZeroDivisionError):
            raise _bad("The rounding step must be an exact number greater than zero.") from None
        if quantum <= 0:
            raise _bad("The rounding step must be greater than zero.")
    count = exact / quantum
    if how == "up":
        whole = -((-count).__floor__())
    elif how == "down":
        whole = count.__floor__()
    elif how == "nearest":
        whole = (abs(count.numerator) * 2 + count.denominator) // (2 * count.denominator)
        if count < 0:
            whole = -whole
    else:
        raise ValueError('how must be "nearest", "up", or "down"')
    return whole * quantum
