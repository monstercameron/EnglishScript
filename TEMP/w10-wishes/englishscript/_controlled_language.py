from __future__ import annotations

from dataclasses import dataclass
from typing import TypeAlias

from .compiler import KEYWORDS, compile_source, prove_source


class ControlledLanguageError(ValueError):
    def __init__(self, language: str, position: int, message: str):
        self.language = language
        self.position = position
        self.message = message
        lead = "Error en el carácter" if language == "es" else "Controlled-language error at character"
        super().__init__(f"{lead} {position + 1}: {message}")


@dataclass(frozen=True)
class Integer:
    value: int


@dataclass(frozen=True)
class Name:
    value: str


@dataclass(frozen=True)
class Arithmetic:
    operator: str
    left: Expression
    right: Expression


Expression: TypeAlias = Integer | Name | Arithmetic


@dataclass(frozen=True)
class Let:
    name: str
    value: Expression


@dataclass(frozen=True)
class Say:
    value: Expression


@dataclass(frozen=True)
class AssertEqual:
    left: Expression
    right: Expression


Statement: TypeAlias = Let | Say | AssertEqual


@dataclass(frozen=True)
class Program:
    statements: tuple[Statement, ...]


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str
    position: int


_WORDS = {
    "en": {
        "let": "let", "be": "be", "say": "say", "in": "in", "every": "every",
        "case": "case", "is": "is", "plus": "+", "minus": "-", "times": "*",
        "divided": "divided", "by": "by", "number": "number", "the": "the",
    },
    "es": {
        "sea": "let", "igual": "be", "a": "a", "diga": "say", "en": "in",
        "todos": "every", "los": "the", "casos": "case", "es": "is",
        "más": "+", "menos": "-", "por": "*", "entre": "/",
        "número": "number", "el": "the",
    },
}
_RESERVED = {word.casefold() for word in KEYWORDS}
_RESERVED.update(word for table in _WORDS.values() for word in table)


def _lex(source: str, language: str) -> list[_Token]:
    if not isinstance(source, str):
        raise TypeError("source must be text")
    if len(source) > 4096:
        raise ControlledLanguageError(language, 4096, "program exceeds the 4096-character limit" if language == "en" else "el programa supera el límite de 4096 caracteres")
    tokens = []
    i = 0
    while i < len(source):
        if len(tokens) >= 2048:
            raise ControlledLanguageError(language, i, "program exceeds the 2048-token limit" if language == "en" else "el programa supera el límite de 2048 tokens")
        char = source[i]
        if char.isspace():
            i += 1
            continue
        if char in "0123456789":
            start = i
            while i < len(source) and source[i] in "0123456789":
                i += 1
            if i - start > 128:
                raise ControlledLanguageError(language, start, "integer literal exceeds the 128-digit limit" if language == "en" else "el entero supera el límite de 128 dígitos")
            tokens.append(_Token("integer", source[start:i], start))
            continue
        if char.isalpha() or char == "_":
            start = i
            i += 1
            while i < len(source) and (source[i].isalpha() or source[i] == "_"):
                i += 1
            value = source[start:i].casefold()
            canonical = _WORDS[language].get(value)
            tokens.append(_Token("word" if canonical is None else canonical, value, start))
            continue
        if char in "+-*/().,":
            tokens.append(_Token(char, char, i))
            i += 1
            continue
        raise ControlledLanguageError(language, i, "carácter no permitido" if language == "es" else "character is not allowed")
    tokens.append(_Token("end", "", len(source)))
    return tokens


class _Parser:
    def __init__(self, source: str, language: str):
        self.language = language
        self.tokens = _lex(source, language)
        self.i = 0
        self.names: set[str] = set()
        self.depth = 0
        self.operation_count = 0

    @property
    def token(self):
        return self.tokens[self.i]

    def fail(self, english: str, spanish: str):
        raise ControlledLanguageError(self.language, self.token.position, spanish if self.language == "es" else english)

    def take(self, kind: str, english: str, spanish: str):
        if self.token.kind != kind:
            self.fail(english, spanish)
        token = self.token
        self.i += 1
        return token

    def name(self) -> str:
        if self.token.kind != "word":
            self.fail("reserved words cannot be variable names", "las palabras reservadas no pueden ser nombres de variable")
        token = self.token
        if not token.value.isalpha() or token.value.casefold() in _RESERVED or token.value.startswith("__"):
            self.fail("variable names must contain only core-supported letters and cannot be reserved", "los nombres solo pueden contener letras admitidas y no reservadas")
        self.i += 1
        return token.value

    def expression(self, minimum=0) -> Expression:
        self.depth += 1
        try:
            if self.depth > 64:
                self.fail("this calculation exceeds 64 levels of nesting", "el cálculo supera los 64 niveles de anidamiento")
            token = self.token
            if token.kind == "integer":
                self.i += 1
                left: Expression = Integer(int(token.value))
            elif token.kind == "word":
                value = self.name()
                if value not in self.names:
                    self.fail(f"variable '{value}' is used before it is defined", f"la variable '{value}' se usa antes de definirse")
                left = Name(value)
            elif token.kind == "(":
                self.i += 1
                left = self.expression()
                self.take(")", "expected ')'", "se esperaba ')'")
            else:
                self.fail("write a whole number, a name, or a calculation in parentheses", "escriba un número entero, un nombre o un cálculo entre paréntesis")
            precedence = {"+": 10, "-": 10, "*": 20, "/": 20}
            while True:
                operator = self.operator()
                rank = precedence.get(operator, -1)
                if rank < minimum:
                    break
                self.consume_operator(operator)
                right = self.expression(rank + 1)
                self.operation_count += 1
                if self.operation_count > 256:
                    self.fail("program exceeds the 256-arithmetic-operation limit", "el programa supera el límite de 256 operaciones aritméticas")
                left = Arithmetic(operator, left, right)
            return left
        finally:
            self.depth -= 1

    def operator(self):
        if self.token.kind in {"+", "-", "*", "/"}:
            return self.token.kind
        if self.token.kind == "divided" and self.i + 1 < len(self.tokens) and self.tokens[self.i + 1].kind == "by":
            return "/"
        return None

    def consume_operator(self, operator):
        if operator == "/" and self.token.kind == "divided":
            self.i += 2
        else:
            self.i += 1

    def statement(self) -> Statement:
        if self.token.kind == "let":
            self.i += 1
            name = self.name()
            if name in self.names:
                self.fail(f"variable '{name}' is already defined", f"la variable '{name}' ya está definida")
            self.take("(", "expected '(number)' after the variable name", "se esperaba '(número)' después del nombre")
            self.take("number", "expected the type 'number'", "se esperaba el tipo 'número'")
            self.take(")", "expected ')' after the type", "se esperaba ')' después del tipo")
            if self.language == "es":
                self.take("be", "expected 'igual a'", "se esperaba 'igual a'")
                self.take("a", "expected 'igual a'", "se esperaba 'igual a'")
            else:
                self.take("be", "expected 'be'", "se esperaba 'be'")
            value = self.expression()
            self.names.add(name)
            return Let(name, value)
        if self.token.kind == "say":
            self.i += 1
            return Say(self.expression())
        if self.token.kind == "in":
            self.i += 1
            self.take("every", "expected 'every case'", "se esperaba 'todos los casos'")
            if self.language == "es":
                self.take("the", "expected 'todos los casos'", "se esperaba 'todos los casos'")
            self.take("case", "expected 'every case'", "se esperaba 'todos los casos'")
            self.take(",", "expected ',' after 'every case'", "se esperaba ',' después de 'todos los casos'")
            left = self.expression()
            self.take("is", "expected 'is'", "se esperaba 'es'")
            return AssertEqual(left, self.expression())
        self.fail("expected Let, Say, or an assertion", "se esperaba Sea, Diga o una afirmación")


def parse(source: str, language: str = "en") -> Program:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    parser = _Parser(source, language)
    statements = []
    while parser.token.kind != "end":
        if len(statements) >= 256:
            parser.fail("please use at most 256 instructions", "use como máximo 256 instrucciones")
        statements.append(parser.statement())
        if parser.token.kind == ".":
            parser.i += 1
        elif parser.token.kind != "end":
            parser.fail("put a period between instructions", "ponga un punto entre instrucciones")
    return Program(tuple(statements))


def _render_expr(expr: Expression, language: str, parent=0) -> str:
    return _render_expression(expr, _OPERATOR_WORDS[language], parent)


def render(program: Program, language: str = "en") -> str:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    lines = []
    for statement in program.statements:
        if isinstance(statement, Let):
            if language == "en":
                line = f"Let {statement.name} (number) be {_render_expr(statement.value, language)}"
            else:
                line = f"Sea {statement.name} (número) igual a {_render_expr(statement.value, language)}"
        elif isinstance(statement, Say):
            line = f"{'Say' if language == 'en' else 'Diga'} {_render_expr(statement.value, language)}"
        else:
            prefix = "In every case" if language == "en" else "En todos los casos"
            verb = "is" if language == "en" else "es"
            line = f"{prefix}, {_render_expr(statement.left, language)} {verb} {_render_expr(statement.right, language)}"
        lines.append(line + ".")
    return "\n".join(lines) + ("\n" if lines else "")


_OPERATOR_WORDS = {
    "en": {"+": "plus", "-": "minus", "*": "times", "/": "divided by"},
    "es": {"+": "más", "-": "menos", "*": "por", "/": "entre"},
}
_OPERATOR_SYMBOLS = {"+": "+", "-": "-", "*": "*", "/": "/"}


def _render_expression(expr: Expression, operators: dict[str, str], parent=0) -> str:
    if isinstance(expr, Integer):
        return str(expr.value)
    if isinstance(expr, Name):
        return expr.value
    precedence = 10 if expr.operator in "+-" else 20
    result = f"{_render_expression(expr.left, operators, precedence)} {operators[expr.operator]} {_render_expression(expr.right, operators, precedence + 1)}"
    return f"({result})" if precedence < parent else result


def _native_expr(expr: Expression, parent=0) -> str:
    return _render_expression(expr, _OPERATOR_SYMBOLS, parent)


def lower(program: Program) -> str:
    lines = []
    for statement in program.statements:
        if isinstance(statement, Let):
            lines.append(f"Let the {statement.name} (number) be {_native_expr(statement.value)}.")
        elif isinstance(statement, Say):
            lines.append(f"Say {_native_expr(statement.value)}.")
        else:
            lines.append(f"In every case, {_native_expr(statement.left)} is {_native_expr(statement.right)}.")
    return "\n".join(lines) + ("\n" if lines else "")


def compile_controlled(source: str, language: str = "en"):
    return compile_source(lower(parse(source, language)))


def prove_controlled(source: str, language: str = "en"):
    return prove_source(lower(parse(source, language)))
