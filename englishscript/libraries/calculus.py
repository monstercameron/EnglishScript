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
    return Expr("*", left=left, right=right)


def _div(left, right):
    if _is_const(left, 0):
        return _const(0)
    if _is_const(right, 1):
        return left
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


def _integrate(node, variable):
    if not _depends_on(node, variable):
        return _mul(node, Expr("variable", variable))
    if node.op == "variable" and node.value == variable:
        return _div(_pow(node, _const(2)), _const(2))
    if node.op == "neg":
        result = _integrate(node.left, variable)
        return None if result is None else _neg(result)
    if node.op == "+":
        left, right = _integrate(node.left, variable), _integrate(node.right, variable)
        return None if left is None or right is None else _add(left, right)
    if node.op == "-":
        left, right = _integrate(node.left, variable), _integrate(node.right, variable)
        return None if left is None or right is None else _sub(left, right)
    if node.op == "*":
        if not _depends_on(node.left, variable):
            result = _integrate(node.right, variable)
            return None if result is None else _mul(node.left, result)
        if not _depends_on(node.right, variable):
            result = _integrate(node.left, variable)
            return None if result is None else _mul(node.right, result)
        left_monomial, right_monomial = _monomial(node.left, variable), _monomial(node.right, variable)
        if left_monomial is not None and right_monomial is not None:
            coefficient = _mul(left_monomial[0], right_monomial[0])
            exponent = left_monomial[1] + right_monomial[1]
            if exponent == -1:
                return None
            primitive = _div(_pow(Expr("variable", variable), _const(exponent + 1)), _const(exponent + 1))
            return _mul(coefficient, primitive)
    if node.op == "^" and node.left.op == "variable" and node.left.value == variable:
        exponent = _constant(node.right)
        if exponent is not None and exponent != -1:
            raised = exponent + 1
            return _div(_pow(node.left, _const(raised)), _const(raised))
    if node.op == "call" and node.args[0].op == "variable" and node.args[0].value == variable:
        if node.value == "sin":
            return _neg(_call("cos", node.args[0]))
        if node.value == "cos":
            return _call("sin", node.args[0])
        if node.value == "exp":
            return _call("exp", node.args[0])
        if node.value == "log":
            argument = node.args[0]
            primitive = _sub(_mul(argument, _call("log", argument)), argument)
            derivative = _differentiate(primitive, variable)
            if _integral_derivative_matches(derivative, node, variable):
                return primitive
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


def _monomial(node, variable):
    if not _depends_on(node, variable):
        return node, Fraction(0)
    if node.op == "variable" and node.value == variable:
        return _const(1), Fraction(1)
    if node.op == "^" and node.left.op == "variable" and node.left.value == variable:
        exponent = _constant(node.right)
        if exponent is not None:
            return _const(1), exponent
    if node.op == "*":
        left, right = _monomial(node.left, variable), _monomial(node.right, variable)
        if left is not None and right is not None:
            return _mul(left[0], right[0]), left[1] + right[1]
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
        _infer(expression, environment)
        _constant(expression)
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


def value_symbolic_antiderivative(world, expression, variable):
    try:
        return integrate(expression, variable).text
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
    "QuantityType", "TypedExpression", "Derivative", "Integral", "ADResult", "DIMENSIONLESS",
    "parse_expression", "differentiate", "integrate", "evaluate_expression", "value_and_derivative",
    "gradient", "format_expression", "value_simulated_value",
]
