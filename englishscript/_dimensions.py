from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction

from .lexer import EnglishError


_EXACT_NUMBER = r"-?[\d,]+(?:\.\d+)?(?:/\d+)?"
_UNIT_NAME = r"[a-z]+(?:\s+(?!(?:is|when|whose|may)\b)[a-z]+)*?"
_BASE_UNIT = re.compile(
    rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})(?:\s+\(plural\s+([a-z][a-z ]*)\))?\s+is a unit of ([a-z][a-z ]*)\.\s*$"
)
_AFFINE_BASE_UNIT = re.compile(
    rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})(?:\s+\(plural\s+([a-z][a-z ]*)\))?\s+is an affine unit of ([a-z][a-z ]*)\.\s*$"
)
_AFFINE_DERIVED_UNIT = re.compile(
    rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})(?:\s+\(plural\s+([a-z][a-z ]*)\))?\s+is\s+({_EXACT_NUMBER})\s+([a-z][a-z ]*)\s+with zero at\s+({_EXACT_NUMBER})\s+([a-z][a-z ]*)\.\s*$"
)
_DERIVED_UNIT = re.compile(
    rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})(?:\s+\(plural\s+([a-z][a-z ]*)\))?\s+is\s+([\d,]+(?:\.\d+)?)\s+([a-z][a-z ]*)\.\s*$"
)
_COMPOUND = re.compile(
    rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})\s+is\s+(?:a\s+)?([a-z][a-z ]*?)\s+per\s+([a-z][a-z ]*(?:\s+per\s+[a-z][a-z ]*)*)\.\s*$"
)
_POWER = re.compile(rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})\s+is\s+(?:a\s+)?(square|cubic)\s+([a-z][a-z ]*)\.\s*$")
_PRODUCT = re.compile(rf"(?im)^\s*(?:a|an)\s+({_UNIT_NAME})\s+is\s+([a-z][a-z ]*?)\s+\*\s+([a-z][a-z ]*?)\.\s*$")


@dataclass(frozen=True)
class Unit:
    name: str
    plural: str
    dimensions: tuple[tuple[str, int], ...]
    scale: Fraction
    offset: Fraction = Fraction(0)
    affine: bool = False


def _key(name: str) -> str:
    return " ".join(name.casefold().split())


def _dimensions(parts):
    merged = {}
    for dimension, exponent in parts:
        merged[dimension] = merged.get(dimension, 0) + exponent
    return tuple(sorted((name, power) for name, power in merged.items() if power))


def has_origin(dimensions):
    return any(name.startswith("\0absolute:") for name, _ in dimensions or ())


def _require_linear(dimensions):
    if has_origin(dimensions):
        raise EnglishError("An absolute affine measure cannot be multiplied, divided, or raised to a power.")


def _multiply(left, right, sign=1):
    _require_linear((*left, *right))
    return _dimensions((*left, *((name, sign * power) for name, power in right)))


def _parse_number(value):
    try:
        return Fraction(value.replace(",", ""))
    except (ValueError, ZeroDivisionError) as error:
        raise EnglishError("A unit scale or offset must be an exact number.") from error


def raised(unit, power):
    word = {2: "square", 3: "cubic"}[power]
    _require_linear(unit.dimensions)
    return Unit(f"{word} {unit.name}", f"{word} {unit.plural}",
                tuple((name, exponent * power) for name, exponent in unit.dimensions), unit.scale ** power)


def type_for(dimensions):
    dimensions = _dimensions(dimensions)
    if any(name.startswith("\0absolute:") and power != 1 for name, power in dimensions):
        raise EnglishError("An absolute affine measure cannot be multiplied, divided, or raised to a power.")
    if not dimensions:
        return "number"
    if dimensions == (("time", 1),):
        return "time"
    encoded = ";".join(f"{name}={power}" for name, power in dimensions)
    return "\0measure:" + encoded


def combine_dimensions(left, right, sign=1):
    return _multiply(left, right, sign)


def dimensions_for_type(type_):
    if type_ == "time":
        return (("time", 1),)
    if type_ == "number":
        return ()
    if not isinstance(type_, str) or not type_.startswith("\0measure:"):
        return None
    dimensions = []
    for part in type_[len("\0measure:"):].split(";"):
        name, power = part.rsplit("=", 1)
        dimensions.append((name, int(power)))
    return tuple(dimensions)


class Dimensions:
    def __init__(self, declarations: str):
        self.units: dict[str, Unit] = {}
        self.measures: dict[str, tuple[tuple[str, int], ...]] = {"time": (("time", 1),)}
        self._add_unit("millisecond", "milliseconds", (("time", 1),), Fraction(1, 1000))
        self._add_unit("second", "seconds", (("time", 1),), Fraction(1))
        self._add_unit("minute", "minutes", (("time", 1),), Fraction(60))
        self._add_unit("hour", "hours", (("time", 1),), Fraction(3600))
        self._read(declarations)

    def _add_unit(self, name, plural, dimensions, scale, offset=Fraction(0), affine=False):
        from .compiler import pluralize
        name, plural = _key(name), _key(plural or pluralize(name))
        if scale <= 0:
            raise EnglishError("A unit scale must be greater than 0.")
        unit = Unit(name, plural, dimensions, scale, offset, affine)
        for alias in (name, plural):
            existing = self.units.get(alias)
            if existing is not None and existing != unit:
                raise EnglishError(f'The unit "{name}" is declared more than once.')
        self.units[name] = unit
        self.units[plural] = unit

    def add_base_unit(self, name, plural, measure, affine=False):
        dimensions = self._measure(measure, affine=affine)
        return self._add_unit(name, plural, dimensions, Fraction(1), affine=affine)

    def add_derived_unit(self, name, plural, scale, base_unit):
        unit = self.units.get(_key(base_unit))
        if unit is None:
            raise EnglishError(f'The base unit "{base_unit}" has not been declared.')
        return self._add_unit(name, plural, unit.dimensions, _parse_number(str(scale)) * unit.scale,
                              unit.offset, unit.affine)

    def add_affine_unit(self, name, plural, scale, base_unit, zero, zero_unit):
        unit = self.units.get(_key(base_unit))
        if unit is None:
            raise EnglishError(f'The base unit "{base_unit}" has not been declared.')
        if not unit.affine:
            raise EnglishError(f'The base unit "{base_unit}" is not an affine unit.')
        offset_unit = self.units.get(_key(zero_unit))
        if offset_unit is None:
            raise EnglishError(f'The zero unit "{zero_unit}" has not been declared.')
        if offset_unit.dimensions != unit.dimensions:
            raise EnglishError("An affine unit's zero must use a unit of the same measure.")
        factor = _parse_number(str(scale)) * unit.scale
        if factor <= 0:
            raise EnglishError("A unit scale must be greater than 0.")
        offset = offset_unit.offset + _parse_number(str(zero)) * offset_unit.scale
        return self._add_unit(name, plural, unit.dimensions, factor, offset, True)

    def add_compound_measure(self, name, measures):
        pieces = list(measures)
        dimensions = self._measure(pieces[0])
        for denominator in pieces[1:]:
            dimensions = _multiply(dimensions, self._measure(denominator), -1)
        self.measures[_key(name)] = dimensions
        return dimensions

    def register_declaration(self, line):
        match = _AFFINE_BASE_UNIT.fullmatch(line)
        if match:
            name, plural, measure = match.groups()
            self.add_base_unit(name, plural, measure, affine=True)
            return True
        match = _AFFINE_DERIVED_UNIT.fullmatch(line)
        if match:
            name, plural, scale, base, zero, zero_unit = match.groups()
            self.add_affine_unit(name, plural, scale, base, zero, zero_unit)
            return True
        match = _BASE_UNIT.fullmatch(line)
        if match:
            name, plural, measure = match.groups()
            self.add_base_unit(name, plural, measure)
            return True
        match = _DERIVED_UNIT.fullmatch(line)
        if match:
            name, plural, scale, base = match.groups()
            self.add_derived_unit(name, plural, scale, base)
            return True
        match = _COMPOUND.fullmatch(line)
        if match:
            name, numerator, denominators = match.groups()
            self.add_compound_measure(name, (numerator, *re.split(r"\s+per\s+", denominators)))
            return True
        match = _POWER.fullmatch(line)
        if match:
            name, power, measure = match.groups()
            count = 2 if power.casefold() == "square" else 3
            dimensions = _dimensions(
                (base, exponent * count) for base, exponent in self._measure(measure)
            )
            _require_linear(dimensions)
            self.measures[_key(name)] = dimensions
            return True
        match = _PRODUCT.fullmatch(line)
        if match:
            name, left, right = match.groups()
            self.measures[_key(name)] = _multiply(self._measure(left), self._measure(right))
            return True
        return False

    @staticmethod
    def is_declaration(line):
        return any(pattern.fullmatch(line) for pattern in (_AFFINE_BASE_UNIT, _AFFINE_DERIVED_UNIT,
                                                            _BASE_UNIT, _DERIVED_UNIT, _COMPOUND, _POWER, _PRODUCT))

    @staticmethod
    def declared_names(line):
        for pattern in (_AFFINE_BASE_UNIT, _AFFINE_DERIVED_UNIT, _BASE_UNIT, _DERIVED_UNIT, _COMPOUND, _POWER, _PRODUCT):
            match = pattern.fullmatch(line)
            if match:
                measured = pattern in (_AFFINE_BASE_UNIT, _BASE_UNIT)
                return {_key(match.group(1))} | ({_key(match.group(3))} if measured else set())
        return set()

    def _measure(self, name, affine=False):
        name = _key(name)
        if name == "usd":
            name = "money"
        if name not in self.measures:
            self.measures[name] = ((f"\0absolute:{name}", 1),) if affine else ((name, 1),)
        return self.measures[name]

    def _read(self, source):
        lines = source.splitlines()
        for line in lines:
            if _AFFINE_BASE_UNIT.fullmatch(line):
                self.register_declaration(line)
        for line in lines:
            if _BASE_UNIT.fullmatch(line):
                self.register_declaration(line)
        for line in lines:
            if _AFFINE_DERIVED_UNIT.fullmatch(line):
                self.register_declaration(line)
        for line in lines:
            if _DERIVED_UNIT.fullmatch(line):
                self.register_declaration(line)
        for line in lines:
            if _COMPOUND.fullmatch(line) or _POWER.fullmatch(line) or _PRODUCT.fullmatch(line):
                self.register_declaration(line)
