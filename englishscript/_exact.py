"""Arithmetic and comparison on exact numbers, with the answers Fraction gives and without its checks of each side.

Each function takes two closures and gives one. What isn't a pair of plain Fractions is left to the ordinary operator.
"""
from __future__ import annotations

from fractions import Fraction
from math import gcd

_new = object.__new__


def whole(number):
    out = _new(Fraction)
    out._numerator = number
    out._denominator = 1
    return out


def _over(top, bottom):
    if bottom == 1:
        return whole(top)
    shared = gcd(top, bottom)
    out = _new(Fraction)
    out._numerator = top // shared
    out._denominator = bottom // shared
    return out


def adding(lf, rf):
    def fn(env):
        a, b = lf(env), rf(env)
        if type(a) is Fraction and type(b) is Fraction and a._denominator == b._denominator:
            return _over(a._numerator + b._numerator, a._denominator)
        return a + b
    return fn


def subtracting(lf, rf):
    def fn(env):
        a, b = lf(env), rf(env)
        if type(a) is Fraction and type(b) is Fraction and a._denominator == b._denominator:
            return _over(a._numerator - b._numerator, a._denominator)
        return a - b
    return fn


def multiplying(lf, rf):
    def fn(env):
        a, b = lf(env), rf(env)
        if type(a) is Fraction and type(b) is Fraction and a._denominator == 1 and b._denominator == 1:
            return whole(a._numerator * b._numerator)
        return a * b
    return fn


def quotient(a, b):
    """a / b, for a b that isn't 0."""
    if type(a) is Fraction and type(b) is Fraction and a._denominator == 1 and b._denominator == 1:
        found, left = divmod(a._numerator, b._numerator)
        if not left:
            return whole(found)
    return a / b


def divides(a, b):
    """Is a / b a whole number, for a b that isn't 0?"""
    if type(a) is Fraction and type(b) is Fraction and a._denominator == 1 and b._denominator == 1:
        return not a._numerator % b._numerator
    return (a / b).denominator == 1


def is_zero(value):
    return not value._numerator if type(value) is Fraction else value == 0


def equal(a, b):
    if type(a) is Fraction and type(b) is Fraction:
        return a._numerator == b._numerator and a._denominator == b._denominator
    return a == b


def less(a, b):
    if type(a) is Fraction and type(b) is Fraction:
        if a._denominator == b._denominator:
            return a._numerator < b._numerator
        return a._numerator * b._denominator < b._numerator * a._denominator
    return a < b


def at_most(a, b):
    if type(a) is Fraction and type(b) is Fraction:
        if a._denominator == b._denominator:
            return a._numerator <= b._numerator
        return a._numerator * b._denominator <= b._numerator * a._denominator
    return a <= b


def more(a, b):
    return less(b, a) if type(a) is Fraction and type(b) is Fraction else a > b


def at_least(a, b):
    return at_most(b, a) if type(a) is Fraction and type(b) is Fraction else a >= b
