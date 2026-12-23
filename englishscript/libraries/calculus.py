from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import math
import re

from .. import _dimensions
from .._real import RealValue, as_real
from ..lexer import EnglishError


MINIMUM_ENGLISHSCRIPT_VERSION = (1, 24)


SOURCE = """
To work out the symbolic derivative (text) of an expression (text) for a variable (text) is done by the library.
To work out the approximate slope (real) of an expression (text) for a variable (text) at a point (number) is done by the library.
To work out the symbolic antiderivative (text, if any) of an expression (text) for a variable (text) is done by the library.
To work out the approximate definite integral (real) of an expression (text) for a variable (text) from a lower bound (number) to an upper bound (number) with a step count (number) is done by the library.
To work out the approximate partial derivative (real) of an expression (text) for a variable (text) at a point (text) is done by the library.
To work out the simulated value (real) of an expression (text) for a variable (text) from a starting value (real) over a duration (time) at a step (time) is done by the library.
"""


@dataclass(frozen=True)
class QuantityType:
    dimensions: tuple[tuple[str, int], ...] = ()

    def __post_init__(self):
        normalized = _dimensions.combine_dimensions((), self.dimensions)
        if any(not name or isinstance(power, bool) or not isinstance(power, int)
               for name, power in normalized):
            raise ValueError("quantity dimensions need names and whole-number powers")
        object.__setattr__(self, "dimensions", normalized)

    @classmethod
    def from_englishscript_type(cls, type_name):
        dimensions = _dimensions.dimensions_for_type(type_name)
        if dimensions is None:
            raise ValueError(f'"{type_name}" has no declared physical dimensions.')
        return cls(dimensions)

    def divided_by(self, other):
        return QuantityType(_dimensions.combine_dimensions(self.dimensions, other.dimensions, -1))

    def __mul__(self, other):
        return QuantityType(_dimensions.combine_dimensions(self.dimensions, other.dimensions))

    def __str__(self):
        if not self.dimensions:
            return "dimensionless"
        return " ".join(name if power == 1 else f"{name}^{power}" for name, power in self.dimensions)


DIMENSIONLESS = QuantityType()
MAX_SOURCE_LENGTH = 4096
MAX_TOKENS = 128
MAX_AST_NODES = 512
MAX_AST_DEPTH = 48
MAX_LITERAL_DIGITS = 64
MAX_INTEGER_EXPONENT = 256
MAX_CONSTANT_BITS = 4096
MAX_OUTPUT_LENGTH = 16384
MAX_QUADRATURE_STEPS = 100000
MAX_POLY_EXPANSION_DEGREE = 12
MAX_IBP_DEGREE = 8


@dataclass(frozen=True)
class Expr:
    op: str
    value: object = None
    left: Expr | None = None
    right: Expr | None = None
    args: tuple[Expr, ...] = ()


@dataclass(frozen=True)
class TypedExpression:
    expression: Expr
    quantity_type: QuantityType
    source: str


@dataclass(frozen=True)
class Derivative:
    expression: Expr
    quantity_type: QuantityType
    variable: str
    variable_type: QuantityType
    source_type: QuantityType
    source: str

    @property
    def text(self):
        result = format_expression(self.expression)
        if len(result) > MAX_OUTPUT_LENGTH:
            raise ValueError(f"A symbolic result may contain at most {MAX_OUTPUT_LENGTH} characters.")
        return result


@dataclass(frozen=True)
class Integral:
    expression: Expr | None
    quantity_type: QuantityType | None
    variable: str
    variable_type: QuantityType
    source_type: QuantityType
    source: str

    @property
    def text(self):
        if self.expression is None:
            return None
        result = format_expression(self.expression)
        if len(result) > MAX_OUTPUT_LENGTH:
            raise ValueError(f"A symbolic result may contain at most {MAX_OUTPUT_LENGTH} characters.")
        return result


@dataclass(frozen=True)
class ADResult:
    value: RealValue
    derivative: RealValue
    value_type: QuantityType
    derivative_type: QuantityType


@dataclass(frozen=True)
class QuadratureResult:
    value: RealValue
    quantity_type: QuantityType
    lower: RealValue
    upper: RealValue
    steps: int
    method: str


_TOKEN = re.compile(r"\s*(?:(\d+(?:\.\d+)?)|([A-Za-z_][A-Za-z0-9_]*)|(\*\*|[()+\-*/^,]))")
_FUNCTIONS = frozenset({"sin", "cos", "exp", "log", "sqrt"})


class _Parser:
    def __init__(self, source):
        self.source = source.strip()
        self.tokens = self._tokens(self.source)
        self.index = 0

    @staticmethod
    def _tokens(source):
        if len(source) > MAX_SOURCE_LENGTH:
            raise ValueError(f"An expression may contain at most {MAX_SOURCE_LENGTH} characters.")
        result, position = [], 0
        while position < len(source):
            match = _TOKEN.match(source, position)
            if not match:
                raise ValueError(f'Unsupported expression syntax near "{source[position:]}".')
            number, name, operator = match.groups()
            if number is not None and len(number.replace(".", "")) > MAX_LITERAL_DIGITS:
                raise ValueError(f"A numeric literal may contain at most {MAX_LITERAL_DIGITS} digits.")
            result.append(number or name or operator)
            if len(result) > MAX_TOKENS:
                raise ValueError(f"An expression may contain at most {MAX_TOKENS} tokens.")
            position = match.end()
        depth = maximum = 0
        for token in result:
            if token == "(":
                depth += 1
                maximum = max(maximum, depth)
            elif token == ")":
                depth -= 1
        if maximum > MAX_AST_DEPTH:
            raise ValueError(f"Expression nesting may be at most {MAX_AST_DEPTH} levels.")
        return result

    def parse(self):
        if not self.tokens:
            raise ValueError("An expression cannot be empty.")
        result = self._add()
        if self.index != len(self.tokens):
            raise ValueError(f'Unexpected "{self._peek()}" after the expression.')
        return result

    def _add(self):
        result = self._multiply()
        while self._peek() in ("+", "-"):
            operator = self._take()
            result = Expr(operator, left=result, right=self._multiply())
        return result

    def _multiply(self):
        result = self._unary()
        while self._peek() in ("*", "/"):
            operator = self._take()
            result = Expr(operator, left=result, right=self._unary())
        return result

    def _unary(self):
        if self._peek() in ("+", "-"):
            operator = self._take()
            value = self._unary()
            return value if operator == "+" else Expr("neg", left=value)
        return self._power()

    def _power(self):
        left = self._atom()
        if self._peek() in ("^", "**"):
            self._take()
            return Expr("^", left=left, right=self._unary())
        return left

    def _atom(self):
        token = self._take()
        if token == "(":
            result = self._add()
            self._expect(")")
            return result
        if re.fullmatch(r"\d+(?:\.\d+)?", token):
            return Expr("constant", Fraction(token))
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", token):
            name = token.casefold()
            if name in _FUNCTIONS and self._peek() == "(":
                self._take()
                args = [self._add()]
                while self._peek() == ",":
                    self._take()
                    args.append(self._add())
                self._expect(")")
                if len(args) != 1:
                    raise ValueError(f"{name} takes one argument.")
                return Expr("call", name, args=tuple(args))
            return Expr("variable", name)
        raise ValueError(f'Expected a number, name or parenthesized expression; found "{token}".')

    def _peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def _take(self):
        token = self._peek()
        if token is None:
            raise ValueError("The expression ends too soon.")
        self.index += 1
        return token

    def _expect(self, value):
        actual = self._take()
        if actual != value:
            raise ValueError(f'Expected "{value}"; found "{actual}".')


def _quantity(value):
    if isinstance(value, QuantityType):
        return value
    if isinstance(value, str):
        return QuantityType.from_englishscript_type(value)
    return QuantityType(tuple(value))


def _environment(variables):
    return {name.casefold(): _quantity(type_) for name, type_ in (variables or {}).items()}


def _infer(node, variables):
    if node.op == "constant":
        return DIMENSIONLESS
    if node.op == "variable":
        return variables.get(node.value, DIMENSIONLESS)
    if node.op == "neg":
        return _infer(node.left, variables)
    if node.op in {"+", "-"}:
        left, right = _infer(node.left, variables), _infer(node.right, variables)
        if left != right:
            raise ValueError(f"Cannot add quantities with dimensions {left} and {right}.")
        return left
    if node.op in {"*", "/"}:
        left, right = _infer(node.left, variables), _infer(node.right, variables)
        if node.op == "/" and _constant(node.right) == 0:
            raise ValueError("An expression cannot divide by zero.")
        return left * right if node.op == "*" else left.divided_by(right)
    if node.op == "^":
        base_type, exponent_type = _infer(node.left, variables), _infer(node.right, variables)
        if exponent_type != DIMENSIONLESS:
            raise ValueError("An exponent must be dimensionless.")
        exponent = _constant(node.right)
        if exponent is not None and max(abs(exponent.numerator), exponent.denominator) > MAX_INTEGER_EXPONENT:
            raise ValueError(f"An exponent may have numerator and denominator at most {MAX_INTEGER_EXPONENT}.")
        if exponent is not None and exponent < 0 and _constant(node.left) == 0:
            raise ValueError("Zero cannot be raised to a negative power.")
        _constant(node)  # bounds exact constant growth before a result can be allocated
        if exponent is None:
            if base_type != DIMENSIONLESS:
                raise ValueError("A dimensioned quantity needs a fixed whole-number exponent.")
            return DIMENSIONLESS
        if exponent.denominator != 1:
            if base_type != DIMENSIONLESS:
                raise ValueError("A dimensioned quantity needs a whole-number exponent.")
            return DIMENSIONLESS
        power = exponent.numerator
        if abs(power) > MAX_INTEGER_EXPONENT:
            raise ValueError(f"An integer exponent may be at most {MAX_INTEGER_EXPONENT} in magnitude.")
        return QuantityType(tuple((name, dimension_power * power)
                                  for name, dimension_power in base_type.dimensions))
    if node.op == "call":
        arg_type = _infer(node.args[0], variables)
        if node.value == "sqrt":
            if any(power % 2 for _, power in arg_type.dimensions):
                raise ValueError("A square root needs even powers in every physical dimension.")
            return QuantityType(tuple((name, power // 2) for name, power in arg_type.dimensions))
        if arg_type != DIMENSIONLESS:
            raise ValueError(f"{node.value} needs a dimensionless argument, not {arg_type}.")
        return DIMENSIONLESS
    raise ValueError(f"Unsupported expression operation: {node.op}")


def _constant(node):
    if node.op == "constant":
        return node.value
    if node.op == "neg":
        value = _constant(node.left)
        return None if value is None else -value
    if node.op in {"+", "-", "*", "/", "^"}:
        left, right = _constant(node.left), _constant(node.right)
        if left is None or right is None:
            return None
        try:
            if node.op == "+": result = left + right
            elif node.op == "-": result = left - right
            elif node.op == "*": result = left * right
            elif node.op == "/": result = None if right == 0 else left / right
            elif right.denominator == 1:
                exponent = right.numerator
                if abs(exponent) > MAX_INTEGER_EXPONENT:
                    raise ValueError(f"A constant exponent may be at most {MAX_INTEGER_EXPONENT} in magnitude.")
                if left == 0 and exponent < 0:
                    raise ValueError("Zero cannot be raised to a negative power.")
                estimate = max(left.numerator.bit_length(), left.denominator.bit_length(), 1) * abs(exponent)
                if estimate > MAX_CONSTANT_BITS:
                    raise ValueError(f"A constant result may contain at most {MAX_CONSTANT_BITS} bits.")
                result = left ** exponent
            else: return None
            if result is not None and max(result.numerator.bit_length(), result.denominator.bit_length()) > MAX_CONSTANT_BITS:
                raise ValueError(f"A constant result may contain at most {MAX_CONSTANT_BITS} bits.")
            return result
        except ValueError:
            raise
        except (ArithmeticError, OverflowError, TypeError):
            return None
    return None


def parse_expression(source, variables=None):
    expression = _Parser(source).parse()
    _check_expression_bounds(expression)
    return TypedExpression(expression, _infer(expression, _environment(variables)), source)


def _check_expression_bounds(node):
    seen = 0

    def visit(current, depth):
        nonlocal seen
        seen += 1
        if seen > MAX_AST_NODES:
            raise ValueError(f"An expression may contain at most {MAX_AST_NODES} syntax nodes.")
        if depth > MAX_AST_DEPTH:
            raise ValueError(f"Expression nesting may be at most {MAX_AST_DEPTH} levels.")
        if current.left is not None:
            visit(current.left, depth + 1)
        if current.right is not None:
            visit(current.right, depth + 1)
        for argument in current.args:
            visit(argument, depth + 1)

    visit(node, 1)


def _const(value):
    return Expr("constant", Fraction(value))


def _is_const(node, value=None):
    return node.op == "constant" and (value is None or node.value == value)


def _neg(node):
    if _is_const(node):
        return _const(-node.value)
    if node.op == "neg":
        return node.left
    return Expr("neg", left=node)


def _add(left, right):
    if _is_const(left, 0):
        return right
    if _is_const(right, 0):
        return left
    if _is_const(left) and _is_const(right):
        return _const(left.value + right.value)
    if right.op == "neg":
        return _sub(left, right.left)
    return Expr("+", left=left, right=right)


def _sub(left, right):
    if _is_const(right, 0):
        return left
    if _is_const(left) and _is_const(right):
        return _const(left.value - right.value)
    return Expr("-", left=left, right=right)


def _mul(left, right):
    if _is_const(left, 0) or _is_const(right, 0):
        return _const(0)
    if _is_const(left, 1):
        return right
    if _is_const(right, 1):
        return left
    if _is_const(left) and _is_const(right):
        return _const(left.value * right.value)
    if _is_const(left) and right.op == "*" and _is_const(right.left):
        return _mul(_const(left.value * right.left.value), right.right)
    return Expr("*", left=left, right=right)


def _div(left, right):
    if _is_const(left, 0):
        return _const(0)
    if _is_const(right, 1):
        return left
    if _is_const(right, -1):
        return _neg(left)
    if _is_const(left) and _is_const(right) and right.value:
        return _const(left.value / right.value)
    return Expr("/", left=left, right=right)


def _pow(left, right):
    exponent = _constant(right)
    if exponent == 0:
        return _const(1)
    if exponent == 1:
        return left
    if exponent is not None and exponent.denominator == 1 and abs(exponent.numerator) > MAX_INTEGER_EXPONENT:
        raise ValueError(f"An integer exponent may be at most {MAX_INTEGER_EXPONENT} in magnitude.")
    if _is_const(left) and exponent is not None and exponent.denominator == 1:
        if left.value == 0 and exponent < 0:
            raise ValueError("Zero cannot be raised to a negative power.")
        return _const(_constant(Expr("^", left=left, right=right)))
    return Expr("^", left=left, right=right)


def _call(name, value):
    return Expr("call", name, args=(value,))


def _differentiate(node, variable):
    if node.op == "constant":
        return _const(0)
    if node.op == "variable":
        return _const(1 if node.value == variable else 0)
    if node.op == "neg":
        return _neg(_differentiate(node.left, variable))
    if node.op == "+":
        return _add(_differentiate(node.left, variable), _differentiate(node.right, variable))
    if node.op == "-":
        return _sub(_differentiate(node.left, variable), _differentiate(node.right, variable))
    if node.op == "*":
        return _add(
            _mul(_differentiate(node.left, variable), node.right),
            _mul(node.left, _differentiate(node.right, variable)),
        )
    if node.op == "/":
        numerator = _sub(
            _mul(_differentiate(node.left, variable), node.right),
            _mul(node.left, _differentiate(node.right, variable)),
        )
        return _div(numerator, _pow(node.right, _const(2)))
    if node.op == "^":
        exponent = _constant(node.right)
        left_derivative = _differentiate(node.left, variable)
        if exponent is not None:
            return _mul(_mul(_const(exponent), _pow(node.left, _const(exponent - 1))), left_derivative)
        right_derivative = _differentiate(node.right, variable)
        logarithmic = _add(
            _mul(right_derivative, _call("log", node.left)),
            _div(_mul(node.right, left_derivative), node.left),
        )
        return _mul(_pow(node.left, node.right), logarithmic)
    if node.op == "call":
        argument = node.args[0]
        derivative = _differentiate(argument, variable)
        if node.value == "sin":
            return _mul(_call("cos", argument), derivative)
        if node.value == "cos":
            return _neg(_mul(_call("sin", argument), derivative))
        if node.value == "exp":
            return _mul(_call("exp", argument), derivative)
        if node.value == "log":
            return _div(derivative, argument)
        if node.value == "sqrt":
            return _div(derivative, _mul(_const(2), _call("sqrt", argument)))
    raise ValueError(f"No derivative rule is defined for {node.op}.")


def differentiate(source, variable, variables=None):
    variable = variable.casefold()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
        raise ValueError("The differentiation variable must be one identifier.")
    environment = _environment(variables)
    variable_type = environment.get(variable, DIMENSIONLESS)
    typed = parse_expression(source, environment)
    expression = _differentiate(typed.expression, variable)
    _check_expression_bounds(expression)
    derivative_type = typed.quantity_type.divided_by(variable_type)
    return Derivative(expression, derivative_type, variable, variable_type, typed.quantity_type, source)


def _integrate(node, variable, depth=0):
    if not _depends_on(node, variable):
        return _mul(node, Expr("variable", variable))
    if node.op == "variable" and node.value == variable:
        return _div(_pow(node, _const(2)), _const(2))
    if node.op == "neg":
        result = _integrate(node.left, variable, depth)
        return None if result is None else _neg(result)
    if node.op == "+":
        left, right = _integrate(node.left, variable, depth), _integrate(node.right, variable, depth)
        if left is not None and right is not None:
            return _add(left, right)
    if node.op == "-":
        left, right = _integrate(node.left, variable, depth), _integrate(node.right, variable, depth)
        if left is not None and right is not None:
            return _sub(left, right)
    if node.op == "*":
        if not _depends_on(node.left, variable):
            result = _integrate(node.right, variable, depth)
            return None if result is None else _mul(node.left, result)
        if not _depends_on(node.right, variable):
            result = _integrate(node.left, variable, depth)
            return None if result is None else _mul(node.right, result)
    if node.op == "/":
        if not _depends_on(node.right, variable):
            result = _integrate(node.left, variable, depth)
            return None if result is None else _div(result, node.right)
        if node.left.op in {"+", "-"} and _monomial(node.right, variable) is not None:
            left = _integrate(_div(node.left.left, node.right), variable, depth)
            right = _integrate(_div(node.left.right, node.right), variable, depth)
            if left is not None and right is not None:
                return _add(left, right) if node.left.op == "+" else _sub(left, right)
    monomial = _monomial(node, variable)
    if monomial is not None:
        return _integrate_monomial(monomial[0], monomial[1], variable)
    elementary = _integrate_elementary(node, variable)
    if elementary is not None:
        return elementary
    poly = _as_polynomial(node, variable, MAX_POLY_EXPANSION_DEGREE)
    if poly is not None:
        return _integrate_polynomial(poly, variable)
    if depth == 0:
        by_parts = _integrate_by_parts(node, variable)
        if by_parts is not None:
            return by_parts
        substituted = _integrate_u_substitution(node, variable)
        if substituted is not None:
            return substituted
    return None


def _integrate_monomial(coefficient, exponent, variable):
    variable_node = Expr("variable", variable)
    if exponent == -1:
        return _mul(coefficient, _call("log", variable_node))
    raised = exponent + 1
    primitive = _div(_pow(variable_node, _const(raised)), _const(raised))
    return _mul(coefficient, primitive)


def _affine(node, variable):
    """Return (a, b) with a independent of variable when node == a * variable + b, else None."""
    if not _depends_on(node, variable):
        return _const(0), node
    if node.op == "variable" and node.value == variable:
        return _const(1), _const(0)
    if node.op == "neg":
        inner = _affine(node.left, variable)
        return None if inner is None else (_neg(inner[0]), _neg(inner[1]))
    if node.op in {"+", "-"}:
        left, right = _affine(node.left, variable), _affine(node.right, variable)
        if left is None or right is None:
            return None
        if node.op == "+":
            return _add(left[0], right[0]), _add(left[1], right[1])
        return _sub(left[0], right[0]), _sub(left[1], right[1])
    if node.op == "*":
        if not _depends_on(node.left, variable):
            inner = _affine(node.right, variable)
            return None if inner is None else (_mul(node.left, inner[0]), _mul(node.left, inner[1]))
        if not _depends_on(node.right, variable):
            inner = _affine(node.left, variable)
            return None if inner is None else (_mul(inner[0], node.right), _mul(inner[1], node.right))
    if node.op == "/" and not _depends_on(node.right, variable):
        inner = _affine(node.left, variable)
        return None if inner is None else (_div(inner[0], node.right), _div(inner[1], node.right))
    return None


def _integrate_elementary(node, variable):
    if node.op == "^":
        exponent = _constant(node.right)
        if exponent is not None and exponent != -1:
            affine = _affine(node.left, variable)
            if affine is not None and not _is_const(affine[0], 0):
                raised = exponent + 1
                divisor = _mul(affine[0], _const(raised))
                return _div(_pow(node.left, _const(raised)), divisor)
    if node.op == "/" and not _depends_on(node.left, variable):
        if node.right.op == "call" and node.right.value == "sqrt":
            arg = node.right.args[0]
            affine = _affine(arg, variable)
            if affine is not None and not _is_const(affine[0], 0):
                return _div(_mul(_mul(node.left, _const(2)), _call("sqrt", arg)), affine[0])
        if node.right.op == "^":
            exponent = _constant(node.right.right)
            if exponent is not None and exponent != 1:
                affine = _affine(node.right.left, variable)
                if affine is not None and not _is_const(affine[0], 0):
                    raised = 1 - exponent
                    divisor = _mul(affine[0], _const(raised))
                    return _div(_mul(node.left, _pow(node.right.left, _const(raised))), divisor)
    if node.op == "call":
        arg = node.args[0]
        if node.value == "log":
            if arg.op == "variable" and arg.value == variable:
                primitive = _sub(_mul(arg, _call("log", arg)), arg)
                derivative = _differentiate(primitive, variable)
                if _integral_derivative_matches(derivative, node, variable):
                    return primitive
            return None
        affine = _affine(arg, variable)
        if affine is not None and not _is_const(affine[0], 0):
            slope = affine[0]
            if node.value == "sin":
                return _div(_neg(_call("cos", arg)), slope)
            if node.value == "cos":
                return _div(_call("sin", arg), slope)
            if node.value == "exp":
                return _div(_call("exp", arg), slope)
            if node.value == "sqrt":
                raised = Fraction(3, 2)
                return _div(_pow(arg, _const(raised)), _mul(slope, _const(raised)))
    return None


def _as_polynomial(node, variable, max_degree):
    """Expand node into {degree: coeff_expr} if it is a polynomial in variable up to max_degree."""
    if not _depends_on(node, variable):
        return {0: node}
    if node.op == "variable" and node.value == variable:
        return {1: _const(1)}
    if node.op == "neg":
        inner = _as_polynomial(node.left, variable, max_degree)
        return None if inner is None else {deg: _neg(coeff) for deg, coeff in inner.items()}
    if node.op in {"+", "-"}:
        left = _as_polynomial(node.left, variable, max_degree)
        right = _as_polynomial(node.right, variable, max_degree)
        if left is None or right is None:
            return None
        out = dict(left)
        for deg, coeff in right.items():
            combined = _add(out[deg], coeff) if deg in out and node.op == "+" else (
                _sub(out[deg], coeff) if deg in out else (coeff if node.op == "+" else _neg(coeff))
            )
            if _is_const(combined, 0):
                out.pop(deg, None)
            else:
                out[deg] = combined
        return out
    if node.op == "*":
        left = _as_polynomial(node.left, variable, max_degree)
        right = _as_polynomial(node.right, variable, max_degree)
        if left is None or right is None:
            return None
        if not left or not right:
            return {}
        if max(left) + max(right) > max_degree:
            return None
        out = {}
        for d1, c1 in left.items():
            for d2, c2 in right.items():
                deg = d1 + d2
                term = _mul(c1, c2)
                out[deg] = _add(out[deg], term) if deg in out else term
        return {deg: coeff for deg, coeff in out.items() if not _is_const(coeff, 0)}
    if node.op == "/" and not _depends_on(node.right, variable):
        inner = _as_polynomial(node.left, variable, max_degree)
        return None if inner is None else {deg: _div(coeff, node.right) for deg, coeff in inner.items()}
    if node.op == "^":
        exponent = _constant(node.right)
        if exponent is not None and exponent.denominator == 1 and 0 <= exponent.numerator <= max_degree:
            base = _as_polynomial(node.left, variable, max_degree)
            if base is None:
                return None
            n = exponent.numerator
            if n == 0:
                return {0: _const(1)}
            if base and max(base) * n > max_degree:
                return None
            acc = {0: _const(1)}
            for _ in range(n):
                nxt = {}
                for d1, c1 in acc.items():
                    for d2, c2 in base.items():
                        deg = d1 + d2
                        term = _mul(c1, c2)
                        nxt[deg] = _add(nxt[deg], term) if deg in nxt else term
                acc = {deg: coeff for deg, coeff in nxt.items() if not _is_const(coeff, 0)}
            return acc
    return None


def _poly_to_expr(poly, variable):
    if not poly:
        return _const(0)
    variable_node = Expr("variable", variable)
    total = None
    for deg in sorted(poly, reverse=True):
        coeff = poly[deg]
        term = coeff if deg == 0 else _mul(coeff, _pow(variable_node, _const(deg)))
        total = term if total is None else _add(total, term)
    return total


def _integrate_polynomial(poly, variable):
    if not poly:
        return _const(0)
    total = None
    for deg in sorted(poly, reverse=True):
        term = _integrate_monomial(poly[deg], Fraction(deg), variable)
        total = term if total is None else _add(total, term)
    return total


def _flatten_product(node):
    if node.op == "*":
        return _flatten_product(node.left) + _flatten_product(node.right)
    return [node]


def _product_expr(factors):
    result = _const(1)
    for factor in factors:
        result = _mul(result, factor)
    return result


def _integrate_by_parts(node, variable):
    if node.op != "*":
        return None
    factors = _flatten_product(node)
    special_indices = [
        i for i, factor in enumerate(factors)
        if factor.op == "call" and factor.value in {"exp", "sin", "cos", "log"}
    ]
    if len(special_indices) != 1:
        return None
    special = factors[special_indices[0]]
    rest = _product_expr(factor for i, factor in enumerate(factors) if i != special_indices[0])
    poly = _as_polynomial(rest, variable, MAX_IBP_DEGREE)
    if poly is None or not poly or max(poly) == 0:
        return None
    if special.value == "log":
        arg = special.args[0]
        if not (arg.op == "variable" and arg.value == variable):
            return None
        integrated_poly = {deg + 1: _div(coeff, _const(deg + 1)) for deg, coeff in poly.items()}
        q_expr = _poly_to_expr(integrated_poly, variable)
        q_over_x = {deg - 1: coeff for deg, coeff in integrated_poly.items()}
        tail = _integrate_polynomial(q_over_x, variable)
        return _sub(_mul(q_expr, special), tail)
    affine = _affine(special.args[0], variable)
    if affine is None or _is_const(affine[0], 0):
        return None
    current_poly = rest
    current_special = special
    total = None
    sign = 1
    for _ in range(max(poly) + 1):
        antideriv = _integrate(current_special, variable, depth=1)
        if antideriv is None:
            return None
        piece = _mul(current_poly, antideriv)
        piece = piece if sign == 1 else _neg(piece)
        total = piece if total is None else _add(total, piece)
        next_poly = _differentiate(current_poly, variable)
        poly_next = _as_polynomial(next_poly, variable, MAX_IBP_DEGREE)
        if poly_next is None or not poly_next:
            break
        current_poly = _poly_to_expr(poly_next, variable)
        current_special = antideriv
        sign = -sign
    return total


def _is_manifestly_positive(node, variable):
    value = _constant(node)
    if value is not None:
        return value > 0
    if node.op == "call" and node.value == "exp":
        return True
    if node.op == "^":
        exponent = _constant(node.right)
        if exponent is not None and exponent.denominator == 1 and exponent.numerator > 0 and exponent.numerator % 2 == 0:
            return False
    if node.op == "+":
        return (
            (_is_manifestly_positive(node.left, variable) and _is_manifestly_nonnegative(node.right, variable))
            or (_is_manifestly_nonnegative(node.left, variable) and _is_manifestly_positive(node.right, variable))
        )
    if node.op == "*":
        return _is_manifestly_positive(node.left, variable) and _is_manifestly_positive(node.right, variable)
    return False


def _is_manifestly_nonnegative(node, variable):
    value = _constant(node)
    if value is not None:
        return value >= 0
    if _is_manifestly_positive(node, variable):
        return True
    if node.op == "^":
        exponent = _constant(node.right)
        if exponent is not None and exponent.denominator == 1 and exponent.numerator >= 0 and exponent.numerator % 2 == 0:
            return True
    if node.op == "+":
        return _is_manifestly_nonnegative(node.left, variable) and _is_manifestly_nonnegative(node.right, variable)
    if node.op == "*":
        return _is_manifestly_nonnegative(node.left, variable) and _is_manifestly_nonnegative(node.right, variable)
    return False


def _collect_u_candidates(node, variable):
    found = []
    seen = set()

    def visit(current):
        if current is None or not _depends_on(current, variable):
            return
        if current.op == "call":
            arg = current.args[0]
            if _depends_on(arg, variable) and not (arg.op == "variable" and arg.value == variable):
                if arg not in seen:
                    seen.add(arg)
                    found.append(arg)
            if current not in seen:
                seen.add(current)
                found.append(current)
            visit(arg)
            return
        if current.op == "^":
            base = current.left
            if _depends_on(base, variable) and not (base.op == "variable" and base.value == variable):
                if base not in seen:
                    seen.add(base)
                    found.append(base)
            visit(current.left)
            visit(current.right)
            return
        if current.op == "/":
            denom = current.right
            if _depends_on(denom, variable) and not (denom.op == "variable" and denom.value == variable):
                if denom not in seen:
                    seen.add(denom)
                    found.append(denom)
            visit(current.left)
            visit(current.right)
            return
        visit(current.left)
        visit(current.right)

    visit(node)
    return found


def _replace_subexpr(node, target, replacement):
    if node == target:
        return replacement
    if node.op == "neg":
        return _neg(_replace_subexpr(node.left, target, replacement))
    if node.op in {"+", "-", "*", "/", "^"}:
        left = _replace_subexpr(node.left, target, replacement)
        right = _replace_subexpr(node.right, target, replacement)
        return {"+": _add, "-": _sub, "*": _mul, "/": _div, "^": _pow}[node.op](left, right)
    if node.op == "call":
        return _call(node.value, _replace_subexpr(node.args[0], target, replacement))
    return node


def _constant_ratio(numerator, denominator, variable):
    """Return constant ratio c (independent of variable) when numerator == c * denominator, else None."""
    if numerator == denominator:
        return _const(1)
    if numerator == _neg(denominator) or _neg(numerator) == denominator:
        return _const(-1)
    p_num = _as_polynomial(numerator, variable, MAX_POLY_EXPANSION_DEGREE)
    p_den = _as_polynomial(denominator, variable, MAX_POLY_EXPANSION_DEGREE)
    if p_num is not None and p_den is not None and p_den:
        if set(p_num) != set(p_den):
            return None
        lead = max(p_den)
        ratio = _div(p_num[lead], p_den[lead])
        if _depends_on(ratio, variable):
            return None
        for deg in p_den:
            diff = _sub(p_num[deg], _mul(ratio, p_den[deg]))
            val = _constant(diff)
            if val is None:
                if diff != _const(0):
                    return None
            elif val != 0:
                return None
        return ratio
    num_factors = _flatten_product(numerator)
    den_factors = _flatten_product(denominator)
    num_consts, num_vars = [], []
    for factor in num_factors:
        (num_vars if _depends_on(factor, variable) else num_consts).append(factor)
    den_consts, den_vars = [], []
    for factor in den_factors:
        (den_vars if _depends_on(factor, variable) else den_consts).append(factor)
    if num_vars == den_vars:
        return _div(_product_expr(num_consts), _product_expr(den_consts))
    return None


def _contains_log(node, target_var):
    if node.op == "call" and node.value == "log" and _depends_on(node.args[0], target_var):
        return True
    return ((node.left is not None and _contains_log(node.left, target_var))
            or (node.right is not None and _contains_log(node.right, target_var))
            or any(_contains_log(arg, target_var) for arg in node.args))


def _integrate_u_substitution(node, variable):
    dummy_name = "\0u"
    dummy = Expr("variable", dummy_name)
    for u in _collect_u_candidates(node, variable):
        du = _differentiate(u, variable)
        if _is_const(du, 0):
            continue
        if node.op == "/":
            ratio = _constant_ratio(node.left, du, variable)
            if ratio is not None:
                body_denom = _replace_subexpr(node.right, u, dummy)
                if not _depends_on(body_denom, variable):
                    if body_denom == dummy and not _is_manifestly_positive(u, variable):
                        continue
                    integrand_u = _div(_const(1), body_denom)
                    antideriv_u = _integrate(integrand_u, dummy_name, depth=1)
                    if antideriv_u is not None:
                        if _contains_log(antideriv_u, dummy_name) and not _is_manifestly_positive(u, variable):
                            continue
                        return _mul(ratio, _replace_subexpr(antideriv_u, dummy, u))
        if node.op == "*":
            factors = _flatten_product(node)
            for idx in range(len(factors)):
                kept = factors[idx]
                others = _product_expr(factor for j, factor in enumerate(factors) if j != idx)
                ratio = _constant_ratio(others, du, variable)
                if ratio is not None:
                    body = _replace_subexpr(kept, u, dummy)
                    if not _depends_on(body, variable):
                        antideriv_u = _integrate(body, dummy_name, depth=1)
                        if antideriv_u is not None:
                            if _contains_log(antideriv_u, dummy_name) and not _is_manifestly_positive(u, variable):
                                continue
                            return _mul(ratio, _replace_subexpr(antideriv_u, dummy, u))
                ratio_rev = _constant_ratio(kept, du, variable)
                if ratio_rev is not None:
                    body_rev = _replace_subexpr(others, u, dummy)
                    if not _depends_on(body_rev, variable):
                        antideriv_u = _integrate(body_rev, dummy_name, depth=1)
                        if antideriv_u is not None:
                            if _contains_log(antideriv_u, dummy_name) and not _is_manifestly_positive(u, variable):
                                continue
                            return _mul(ratio_rev, _replace_subexpr(antideriv_u, dummy, u))
    return None


def _integral_derivative_matches(derivative, integrand, variable):
    variable_node = Expr("variable", variable)
    if not (integrand.op == "call" and integrand.value == "log"
            and integrand.args[0] == variable_node):
        return False

    def simplify(node):
        if node.left is None and node.right is None and not node.args:
            return node
        if node.op == "call":
            return _call(node.value, simplify(node.args[0]))
        if node.op == "neg":
            return _neg(simplify(node.left))
        if node.op in {"+", "-", "*", "/", "^"}:
            left, right = simplify(node.left), simplify(node.right)
            if node.op == "-" and left.op == "+":
                if left.left == right:
                    return left.right
                if left.right == right:
                    return left.left
            if node.op == "*" and (
                left == variable_node and right.op == "/" and _is_const(right.left, 1)
                and right.right == variable_node
                or right == variable_node and left.op == "/" and _is_const(left.left, 1)
                and left.right == variable_node
            ):
                return _const(1)
            if node.op == "/" and left == variable_node and right == variable_node:
                return _const(1)
            return {"+": _add, "-": _sub, "*": _mul, "/": _div, "^": _pow}[node.op](left, right)
        return node

    return simplify(derivative) == simplify(integrand)


def _free_variables(node):
    if node.op == "variable":
        return {node.value}
    out = set()
    if node.left is not None:
        out.update(_free_variables(node.left))
    if node.right is not None:
        out.update(_free_variables(node.right))
    for arg in node.args:
        out.update(_free_variables(arg))
    return out


def _verify_antiderivative(derivative, integrand, variable):
    """Verify F'(x) == f(x) algebraically or across deterministic in-domain sample points."""
    if derivative == integrand or _integral_derivative_matches(derivative, integrand, variable):
        return True
    p_der = _as_polynomial(derivative, variable, MAX_POLY_EXPANSION_DEGREE)
    p_int = _as_polynomial(integrand, variable, MAX_POLY_EXPANSION_DEGREE)
    if p_der is not None and p_int is not None:
        if set(p_der) == set(p_int):
            all_const_match = True
            for deg in p_der:
                diff = _constant(_sub(p_der[deg], p_int[deg]))
                if diff is None or diff != 0:
                    all_const_match = False
                    break
            if all_const_match:
                return True
    other_vars = sorted((_free_variables(derivative) | _free_variables(integrand)) - {variable})
    base_env = {name: 1.13 + 0.37 * idx for idx, name in enumerate(other_vars)}
    samples = (0.37, 0.73, 1.19, 1.63, 2.29)
    checked = 0
    der_typed = TypedExpression(derivative, DIMENSIONLESS, "")
    int_typed = TypedExpression(integrand, DIMENSIONLESS, "")
    for point in samples:
        env = dict(base_env)
        env[variable] = point
        try:
            lhs = evaluate_expression(der_typed, env).value
            rhs = evaluate_expression(int_typed, env).value
        except ValueError:
            continue
        if abs(lhs - rhs) > 1e-8 * max(1.0, abs(rhs)):
            return False
        checked += 1
    return checked >= 3


def _monomial(node, variable):
    if not _depends_on(node, variable):
        return node, Fraction(0)
    if node.op == "variable" and node.value == variable:
        return _const(1), Fraction(1)
    if node.op == "neg":
        inner = _monomial(node.left, variable)
        return None if inner is None else (_neg(inner[0]), inner[1])
    if node.op == "^":
        exponent = _constant(node.right)
        if exponent is not None:
            if node.left.op == "variable" and node.left.value == variable:
                return _const(1), exponent
            if exponent.denominator == 1:
                inner = _monomial(node.left, variable)
                if inner is not None:
                    return _pow(inner[0], node.right), inner[1] * exponent
    if node.op == "call" and node.value == "sqrt":
        if node.args[0].op == "variable" and node.args[0].value == variable:
            return _const(1), Fraction(1, 2)
    if node.op == "*":
        left, right = _monomial(node.left, variable), _monomial(node.right, variable)
        if left is not None and right is not None:
            return _mul(left[0], right[0]), left[1] + right[1]
    if node.op == "/":
        left, right = _monomial(node.left, variable), _monomial(node.right, variable)
        if left is not None and right is not None:
            return _div(left[0], right[0]), left[1] - right[1]
    return None


def integrate(source, variable, variables=None):
    variable = variable.casefold()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
        raise ValueError("The integration variable must be one identifier.")
    environment = _environment(variables)
    variable_type = environment.get(variable, DIMENSIONLESS)
    typed = parse_expression(source, environment)
    expression = _integrate(typed.expression, variable)
    if expression is not None:
        _check_expression_bounds(expression)
        try:
            _infer(expression, environment)
            _constant(expression)
            derivative = _differentiate(expression, variable)
        except ValueError:
            expression = None
        else:
            if not _verify_antiderivative(derivative, typed.expression, variable):
                expression = None
    return Integral(expression, None if expression is None else typed.quantity_type * variable_type,
                    variable, variable_type, typed.quantity_type, source)


def _precedence(node):
    return {"+": 1, "-": 1, "*": 2, "/": 2, "^": 3, "neg": 4}.get(node.op, 5)


def format_expression(node, parent=0):
    if node.op == "constant":
        value = node.value
        return _format_fraction(value)
    if node.op == "variable":
        return node.value
    if node.op == "call":
        return f"{node.value}({format_expression(node.args[0])})"
    if node.op == "neg":
        text = "-" + format_expression(node.left, _precedence(node))
    else:
        op = "^" if node.op == "^" else node.op
        left_parent = _precedence(node) + (1 if node.op == "^" else 0)
        right_parent = _precedence(node) + (1 if node.op in {"-", "/"} else 0)
        left = format_expression(node.left, left_parent)
        if node.op == "^" and node.left.op == "neg":
            left = f"({format_expression(node.left)})"
        right = format_expression(node.right, right_parent)
        if node.op == "^" and _constant(node.right) is not None and _constant(node.right).denominator != 1:
            right = f"({right})"
        text = f"{left} {op} {right}"
    return f"({text})" if _precedence(node) < parent else text


def _format_fraction(value):
    if value.denominator == 1:
        return str(value.numerator)
    denominator = value.denominator
    twos = fives = 0
    while denominator % 2 == 0:
        denominator //= 2
        twos += 1
    while denominator % 5 == 0:
        denominator //= 5
        fives += 1
    if denominator != 1:
        return f"{value.numerator}/{value.denominator}"
    places = max(twos, fives)
    scaled = value.numerator * (10 ** places // value.denominator)
    sign = "-" if scaled < 0 else ""
    digits = str(abs(scaled)).rjust(places + 1, "0")
    whole, fraction = digits[:-places], digits[-places:]
    return sign + whole + "." + fraction.rstrip("0")


def _finite(value):
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("A numerical derivative must remain finite.")
    return result


def _depends_on(node, variable):
    if node.op == "variable":
        return node.value == variable
    return ((node.left is not None and _depends_on(node.left, variable))
            or (node.right is not None and _depends_on(node.right, variable))
            or any(_depends_on(argument, variable) for argument in node.args))


def _dual(node, values, variable):
    if node.op == "constant":
        return float(node.value), 0.0
    if node.op == "variable":
        if node.value not in values:
            raise ValueError(f'No value was supplied for "{node.value}".')
        value = _finite(values[node.value])
        return value, 1.0 if node.value == variable else 0.0
    if node.op == "neg":
        value, tangent = _dual(node.left, values, variable)
        return -value, -tangent
    if node.op in {"+", "-", "*", "/", "^"}:
        left, left_d = _dual(node.left, values, variable)
        right, right_d = _dual(node.right, values, variable)
        if node.op == "+": return left + right, left_d + right_d
        if node.op == "-": return left - right, left_d - right_d
        if node.op == "*": return left * right, left_d * right + left * right_d
        if node.op == "/":
            if right == 0:
                raise ValueError("A numerical derivative cannot divide by zero.")
            return left / right, (left_d * right - left * right_d) / (right * right)
        if left == 0 and right < 0:
            raise ValueError("Zero cannot be raised to a negative power.")
        exponent_varies = _depends_on(node.right, variable)
        if left < 0 and (exponent_varies or not right.is_integer()):
            raise ValueError("A varying or non-whole power of a negative base is not real-valued.")
        value = left ** right
        if right == 0 and not exponent_varies:
            return value, 0.0
        if right_d == 0:
            return value, right * (left ** (right - 1)) * left_d
        if left <= 0:
            raise ValueError("A variable exponent needs a positive base.")
        return value, value * (right_d * math.log(left) + right * left_d / left)
    if node.op == "call":
        value, tangent = _dual(node.args[0], values, variable)
        if node.value == "sin": return math.sin(value), math.cos(value) * tangent
        if node.value == "cos": return math.cos(value), -math.sin(value) * tangent
        if node.value == "exp":
            result = math.exp(value)
            return result, result * tangent
        if node.value == "log":
            if value <= 0:
                raise ValueError("The logarithm needs a positive value.")
            return math.log(value), tangent / value
        if node.value == "sqrt":
            if value < 0:
                raise ValueError("A square root needs a non-negative value.")
            result = math.sqrt(value)
            if result == 0:
                raise ValueError("The square root is singular at zero; its derivative is not established there.")
            return result, tangent / (2 * result) if result else 0.0
    raise ValueError(f"No numerical derivative rule is defined for {node.op}.")


def _reverse_pass(node, values):
    tape = []

    def evaluate(current):
        if current.op == "constant":
            value, parents = float(current.value), ()
        elif current.op == "variable":
            if current.value not in values:
                raise ValueError(f'No value was supplied for "{current.value}".')
            value, parents = _finite(values[current.value]), ()
        elif current.op == "neg":
            child = evaluate(current.left)
            value, parents = -tape[child][0], ((child, -1.0),)
        elif current.op in {"+", "-", "*", "/", "^"}:
            left_id, right_id = evaluate(current.left), evaluate(current.right)
            left, right = tape[left_id][0], tape[right_id][0]
            if current.op == "+":
                value, parents = left + right, ((left_id, 1.0), (right_id, 1.0))
            elif current.op == "-":
                value, parents = left - right, ((left_id, 1.0), (right_id, -1.0))
            elif current.op == "*":
                value, parents = left * right, ((left_id, right), (right_id, left))
            elif current.op == "/":
                if right == 0:
                    raise ValueError("A numerical derivative cannot divide by zero.")
                value = left / right
                parents = ((left_id, 1 / right), (right_id, -left / (right * right)))
            else:
                if left == 0 and right < 0:
                    raise ValueError("Zero cannot be raised to a negative power.")
                exponent_varies = any(_depends_on(current.right, name) for name in values)
                if left < 0 and (exponent_varies or not right.is_integer()):
                    raise ValueError("A varying or non-whole power of a negative base is not real-valued.")
                value = left ** right
                if right == 0 and not exponent_varies:
                    parents = ((left_id, 0.0), (right_id, 0.0))
                elif right.is_integer() or left > 0:
                    left_partial = right * (left ** (right - 1))
                    right_partial = value * math.log(left) if left > 0 else 0.0
                    parents = ((left_id, left_partial), (right_id, right_partial))
                else:
                    raise ValueError("A varying or non-whole power of a negative base is not real-valued.")
        elif current.op == "call":
            child = evaluate(current.args[0])
            argument = tape[child][0]
            if current.value == "sin": value, partial = math.sin(argument), math.cos(argument)
            elif current.value == "cos": value, partial = math.cos(argument), -math.sin(argument)
            elif current.value == "exp":
                value = math.exp(argument)
                partial = value
            elif current.value == "log":
                if argument <= 0:
                    raise ValueError("The logarithm needs a positive value.")
                value, partial = math.log(argument), 1 / argument
            elif current.value == "sqrt":
                if argument < 0:
                    raise ValueError("A square root needs a non-negative value.")
                value = math.sqrt(argument)
                if value == 0:
                    raise ValueError("The square root is singular at zero; its derivative is not established there.")
                partial = 1 / (2 * value)
            parents = ((child, partial),)
        else:
            raise ValueError(f"No numerical derivative rule is defined for {current.op}.")
        value = _finite(value)
        tape.append((value, parents, current))
        return len(tape) - 1

    root = evaluate(node)
    adjoints = [0.0] * len(tape)
    adjoints[root] = 1.0
    for index in range(root, -1, -1):
        upstream = adjoints[index]
        for parent, local in tape[index][1]:
            adjoints[parent] += upstream * local
    gradients = {}
    for index, (_, _, current) in enumerate(tape):
        if current.op == "variable":
            gradients[current.value] = gradients.get(current.value, 0.0) + adjoints[index]
    return tape[root][0], gradients


def evaluate_expression(source, values, variables=None):
    environment = _environment(variables)
    typed = source if isinstance(source, TypedExpression) else parse_expression(source, environment)
    if not isinstance(values, dict):
        raise ValueError("Expression values must be a name-to-value mapping.")
    normalized = {name.casefold(): value for name, value in values.items()}

    def evaluate(node):
        if node.op == "constant":
            return float(node.value)
        if node.op == "variable":
            if node.value not in normalized:
                raise ValueError(f'No value was supplied for "{node.value}".')
            return _finite(normalized[node.value])
        if node.op == "neg":
            return -evaluate(node.left)
        if node.op in {"+", "-", "*", "/", "^"}:
            left, right = evaluate(node.left), evaluate(node.right)
            if node.op == "+": return left + right
            if node.op == "-": return left - right
            if node.op == "*": return left * right
            if node.op == "/":
                if right == 0:
                    raise ValueError("An expression cannot divide by zero.")
                return left / right
            if left == 0 and right < 0:
                raise ValueError("Zero cannot be raised to a negative power.")
            if left < 0 and not right.is_integer():
                raise ValueError("A non-whole power of a negative base is not real-valued.")
            return left ** right
        if node.op == "call":
            argument = evaluate(node.args[0])
            if node.value == "sin": return math.sin(argument)
            if node.value == "cos": return math.cos(argument)
            if node.value == "exp": return math.exp(argument)
            if node.value == "log":
                if argument <= 0:
                    raise ValueError("The logarithm needs a positive value.")
                return math.log(argument)
            if node.value == "sqrt":
                if argument < 0:
                    raise ValueError("A square root needs a non-negative value.")
                return math.sqrt(argument)
        raise ValueError(f"No numerical evaluation rule is defined for {node.op}.")

    try:
        return as_real(_finite(evaluate(typed.expression)))
    except ValueError:
        raise
    except (ArithmeticError, TypeError, OverflowError):
        raise ValueError("This expression is outside finite real values.") from None


def value_and_derivative(source, variable, at, variables=None):
    environment = _environment(variables)
    variable = variable.casefold()
    derivative = differentiate(source, variable, environment)
    if isinstance(at, dict):
        values = {key.casefold(): value for key, value in at.items()}
    else:
        values = {variable: at}
    try:
        value, partials = _reverse_pass(parse_expression(source, environment).expression, values)
        slope = partials.get(variable, 0.0)
        value = as_real(_finite(value))
        slope = as_real(_finite(slope))
    except ValueError:
        raise
    except (ArithmeticError, TypeError, OverflowError):
        raise ValueError("This numerical derivative is outside finite real values.") from None
    return ADResult(value, slope, derivative.source_type, derivative.quantity_type)


def gradient(source, at, variables=None):
    if not isinstance(at, dict) or not at:
        raise ValueError("A gradient needs a nonempty name-to-value mapping.")
    environment = _environment(variables)
    values = {name.casefold(): value for name, value in at.items()}
    typed = parse_expression(source, environment)
    try:
        value, partials = _reverse_pass(typed.expression, values)
        real_value = as_real(_finite(value))
        results = {}
        for name in at:
            key = name.casefold()
            variable_type = environment.get(key, DIMENSIONLESS)
            slope = as_real(_finite(partials.get(key, 0.0)))
            results[name] = ADResult(real_value, slope, typed.quantity_type,
                                     typed.quantity_type.divided_by(variable_type))
        return results
    except ValueError:
        raise
    except (ArithmeticError, TypeError, OverflowError):
        raise ValueError("This numerical derivative is outside finite real values.") from None


def _parse_values(source):
    values = {}
    for part in source.split(","):
        match = re.fullmatch(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(-?\d+(?:\.\d+)?)\s*", part)
        if not match:
            raise ValueError('Values must be written as comma-separated name = number pairs.')
        name, value = match.groups()
        key = name.casefold()
        if key in values:
            raise ValueError(f'Only one value may be supplied for "{name}".')
        values[key] = Fraction(value)
    if not values:
        raise ValueError("At least one variable value is required.")
    return values


def value_symbolic_derivative(world, expression, variable):
    try:
        return differentiate(expression, variable).text
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None


def value_approximate_slope(world, expression, variable, point):
    try:
        result = value_and_derivative(expression, variable, point)
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None
    except ArithmeticError:
        raise EnglishError("This approximate derivative is outside finite real values.", stage="run",
                           recoverable=True, teach="rounding") from None
    return result.derivative


def approximate_integral(source, variable, lower, upper, steps, *, variables=None):
    """Explicit composite Simpson numerical quadrature returning a Tier-2 approximate real."""
    variable = variable.casefold()
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", variable):
        raise ValueError("The integration variable must be one identifier.")
    try:
        step_frac = Fraction(steps) if not isinstance(steps, RealValue) else Fraction(repr(steps.value))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("The step count must be a positive whole number.") from None
    if step_frac.denominator != 1 or step_frac.numerator <= 0:
        raise ValueError("The step count must be a positive whole number.")
    panels = step_frac.numerator if step_frac.numerator % 2 == 0 else step_frac.numerator * 2
    if panels > MAX_QUADRATURE_STEPS:
        raise ValueError(f"Numerical integration may use at most {MAX_QUADRATURE_STEPS} panels.")
    a = _finite(lower.value if isinstance(lower, RealValue) else lower)
    b = _finite(upper.value if isinstance(upper, RealValue) else upper)
    environment = _environment(variables)
    variable_type = environment.get(variable, DIMENSIONLESS)
    typed = parse_expression(source, environment)
    extra = _free_variables(typed.expression) - {variable}
    if extra:
        raise ValueError(f'No value was supplied for "{min(extra)}".')
    result_type = typed.quantity_type * variable_type
    if a == b:
        return QuadratureResult(as_real(0.0), result_type, as_real(a), as_real(b), panels, "Simpson")
    h = (b - a) / panels
    total = (
        evaluate_expression(typed, {variable: a}, environment).value
        + evaluate_expression(typed, {variable: b}, environment).value
    )
    for index in range(1, panels):
        point = a + index * h
        weight = 4.0 if index % 2 == 1 else 2.0
        total += weight * evaluate_expression(typed, {variable: point}, environment).value
    area = _finite(total * h / 3.0)
    return QuadratureResult(as_real(area), result_type, as_real(a), as_real(b), panels, "Simpson")


def value_symbolic_antiderivative(world, expression, variable):
    try:
        return integrate(expression, variable).text
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None


def value_approximate_definite_integral(world, expression, variable, lower_bound, upper_bound, step_count):
    try:
        return approximate_integral(expression, variable, lower_bound, upper_bound, step_count).value
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None


def value_approximate_partial_derivative(world, expression, variable, point):
    try:
        return gradient(expression, _parse_values(point))[variable.casefold()].derivative
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None


def value_simulated_value(world, expression, variable, starting_value, duration, step):
    from . import dynamics

    variable = variable.casefold()
    if not variable.isidentifier() or variable in {"t", "duration"}:
        raise EnglishError('Give the simulated value a one-word name other than "t" or "duration".', stage="run", recoverable=True)
    try:
        solution = dynamics.solve_ode(
            {variable: expression}, {variable: starting_value}, {variable: DIMENSIONLESS},
            duration, step, time_dimension=dynamics.TIME, time_variable="t",
            parameters={"duration": duration}, parameter_dimensions={"duration": dynamics.TIME},
        )
    except ValueError as error:
        raise EnglishError(str(error), stage="run", recoverable=True, teach="rounding") from None
    return solution.states[-1][variable]


__all__ = [
    "QuantityType", "TypedExpression", "Derivative", "Integral", "ADResult", "QuadratureResult",
    "DIMENSIONLESS", "MAX_QUADRATURE_STEPS",
    "parse_expression", "differentiate", "integrate", "approximate_integral", "evaluate_expression",
    "value_and_derivative", "gradient", "format_expression", "value_simulated_value",
    "value_approximate_definite_integral",
]
