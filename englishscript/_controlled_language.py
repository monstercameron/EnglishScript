from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Mapping, TypeAlias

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
class Money:
    value: int


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Name:
    value: str


@dataclass(frozen=True)
class Arithmetic:
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class WorkOut:
    name: str
    argument: Expression


@dataclass(frozen=True)
class FieldRead:
    instance: str
    property: str


Expression: TypeAlias = Integer | Money | Text | Name | Arithmetic | WorkOut | FieldRead


@dataclass(frozen=True)
class Let:
    name: str
    value: Expression
    type_name: str = "number"


@dataclass(frozen=True)
class Say:
    value: Expression


@dataclass(frozen=True)
class AssertEqual:
    left: Expression
    right: Expression


@dataclass(frozen=True)
class Property:
    name: str
    type_name: str


@dataclass(frozen=True)
class KindDecl:
    name: str
    properties: tuple[Property, ...] = ()


@dataclass(frozen=True)
class InstanceDecl:
    kind: str
    name: str
    fields: tuple[tuple[str, Expression], ...]


@dataclass(frozen=True)
class VerbDecl:
    name: str
    parameter: str
    parameter_type: str


@dataclass(frozen=True)
class VerbCall:
    name: str
    argument: Expression


@dataclass(frozen=True)
class WorkOutDecl:
    name: str
    parameter: str
    answer: Expression


Statement: TypeAlias = Let | Say | AssertEqual | KindDecl | InstanceDecl | VerbDecl | VerbCall | WorkOutDecl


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
        "divided": "divided", "by": "by", "number": "number_type", "text": "text_type", "money": "money_type", "the": "the",
        "a": "a", "kind": "kind", "of": "of", "thing": "thing", "to": "to",
        "work": "work", "out": "out", "answer": "answer",
        "has": "has", "there": "there", "called": "called", "whose": "whose", "and": "and",
    },
    "es": {
        "sea": "let", "igual": "be", "a": "a", "diga": "say", "en": "in",
        "todos": "every", "los": "the", "casos": "case", "es": "is",
        "más": "+", "menos": "-", "por": "*", "entre": "/",
        "número": "number_type", "texto": "text_type", "dinero": "money_type", "el": "the", "un": "a", "una": "a",
        "tipo": "kind", "de": "of", "cosa": "thing", "para": "to", "calcular": "calculate",
        "la": "the", "respuesta": "answer", "al": "to_the",
        "tiene": "has", "hay": "there", "llamado": "called", "llamada": "called", "cuyo": "whose", "cuya": "whose", "y": "and",
    },
}
_RESERVED = {word.casefold() for word in KEYWORDS}
_RESERVED.update(word for table in _WORDS.values() for word in table)


def _validate_glossary(glossary, language):
    if glossary is None:
        return {}
    if not isinstance(glossary, Mapping):
        raise TypeError("glossary must map canonical names to language forms")
    normalized = {}
    canonical_names = set()
    for canonical, forms in glossary.items():
        if not isinstance(canonical, str) or not canonical.isalpha() or canonical.casefold() in _RESERVED:
            raise ValueError("glossary keys must be non-reserved names")
        if canonical.casefold() in canonical_names:
            raise ValueError("glossary canonical names must be unique ignoring case")
        canonical_names.add(canonical.casefold())
        if not isinstance(forms, Mapping) or set(forms) - {"en", "es"}:
            raise ValueError("glossary forms must map 'en' and/or 'es' to names")
        normalized_forms = {}
        for locale, form in forms.items():
            if not isinstance(form, str) or not form.isalpha() or form.casefold() in _RESERVED:
                raise ValueError("glossary forms must be non-reserved names")
            normalized_forms[locale] = form
        normalized[canonical] = normalized_forms
    for locale in ("en", "es"):
        displayed = set()
        for canonical, forms in normalized.items():
            key = forms.get(locale, canonical).casefold()
            if key in displayed:
                raise ValueError("glossary forms and fallback names must be unique within a language")
            displayed.add(key)
    return normalized


def _read_name(value, language, glossary):
    for canonical, forms in glossary.items():
        if forms.get(language, canonical).casefold() == value.casefold():
            return canonical
    return value


def _shown_name(value, language, glossary):
    return glossary.get(value, {}).get(language, value)


def _key(value):
    return value.casefold()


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
        if char == '"':
            start = i
            try:
                value, length = json.JSONDecoder().raw_decode(source[i:])
            except json.JSONDecodeError:
                raise ControlledLanguageError(language, start, "invalid quoted text" if language == "en" else "texto entre comillas no válido") from None
            if not isinstance(value, str):
                raise ControlledLanguageError(language, start, "expected quoted text" if language == "en" else "se esperaba texto entre comillas")
            if any(char in value for char in "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029\x00“”"):
                raise ControlledLanguageError(language, start, "quoted text cannot contain a newline or line separators, curly double quotes, or NUL" if language == "en" else "el texto entre comillas no puede contener separadores de línea, comillas curvas ni NUL")
            i += length
            tokens.append(_Token("text", value, start))
            continue
        if char.isalpha() or char == "_":
            start = i
            i += 1
            while i < len(source) and (source[i].isalpha() or source[i] == "_"):
                i += 1
            value = source[start:i]
            canonical = _WORDS[language].get(value.casefold())
            tokens.append(_Token("word" if canonical is None else canonical, value, start))
            continue
        if char == "$":
            start = i
            i += 1
            digits = i
            while i < len(source) and source[i] in "0123456789":
                i += 1
            whole = source[digits:i]
            if not whole:
                raise ControlledLanguageError(language, start, "expected a dollar amount with up to two decimal places" if language == "en" else "se esperaba una cantidad en dólares con hasta dos decimales")
            if len(whole) > 18:
                raise ControlledLanguageError(language, start, "money amount exceeds the 18-digit limit" if language == "en" else "la cantidad de dinero supera el límite de 18 dígitos")
            fraction = ""
            if i + 1 < len(source) and source[i] == "." and source[i + 1].isdigit():
                i += 1
                fraction_start = i
                while i < len(source) and source[i] in "0123456789":
                    i += 1
                fraction = source[fraction_start:i]
                if len(fraction) > 2:
                    raise ControlledLanguageError(language, fraction_start + 2, "money amounts support at most two decimal places" if language == "en" else "las cantidades de dinero admiten como máximo dos decimales")
            cents = int(whole) * 100 + int((fraction + "00")[:2])
            tokens.append(_Token("money", str(cents), start))
            continue
        if char in "+-*/().,:":
            tokens.append(_Token(char, char, i))
            i += 1
            continue
        raise ControlledLanguageError(language, i, "carácter no permitido" if language == "es" else "character is not allowed")
    tokens.append(_Token("end", "", len(source)))
    return tokens


class _Parser:
    def __init__(self, source: str, language: str, glossary=None):
        self.language = language
        self.tokens = _lex(source, language)
        self.i = 0
        self.names: set[str] = set()
        self.variable_types: dict[str, str] = {}
        self.kinds: dict[str, dict[str, str]] = {}
        self.instances: dict[str, str] = {}
        self.verbs: dict[str, str] = {}
        self.worked_out: set[str] = set()
        self.glossary = _validate_glossary(glossary, language)
        self.consumed_terminator = False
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
        return _read_name(token.value, self.language, self.glossary)

    def expression(self, minimum=0, primary_only=False) -> Expression:
        self.depth += 1
        try:
            if self.depth > 64:
                self.fail("this calculation exceeds 64 levels of nesting", "el cálculo supera los 64 niveles de anidamiento")
            token = self.token
            if token.kind == "integer":
                self.i += 1
                left: Expression = Integer(int(token.value))
            elif token.kind == "money":
                self.i += 1
                left = Money(int(token.value))
            elif token.kind == "text":
                self.i += 1
                left = Text(token.value)
            elif token.kind == "word":
                value = self.name()
                if _key(value) not in self.names:
                    self.fail(f"variable '{value}' is used before it is defined", f"la variable '{value}' se usa antes de definirse")
                left = Name(value)
            elif token.kind in {"the", "to_the"}:
                self.i += 1
                function = self.name()
                self.take("of", "expected 'of' after the value name", "se esperaba 'de' después del nombre")
                if _key(function) in self.worked_out:
                    argument = self.expression(primary_only=True)
                    if self.type_of(argument) != "number":
                        self.fail("worked-out value requires a number", "el cálculo requiere un número")
                    left = WorkOut(function, argument)
                else:
                    instance = self.name()
                    kind = self.instances.get(_key(instance))
                    if kind is None:
                        self.fail(f"instance '{instance}' is not defined", f"la instancia '{instance}' no está definida")
                    properties = self.kinds.get(_key(kind), {})
                    if _key(function) not in properties:
                        self.fail(f"instance '{instance}' has no field '{function}'", f"la instancia '{instance}' no tiene el campo '{function}'")
                    left = FieldRead(instance, function)
            elif token.kind == "(":
                self.i += 1
                left = self.expression()
                self.take(")", "expected ')'", "se esperaba ')'")
            else:
                self.fail("write a whole number, a name, or a calculation in parentheses", "escriba un número entero, un nombre o un cálculo entre paréntesis")
            precedence = {"+": 10, "-": 10, "*": 20, "/": 20}
            while not primary_only:
                operator = self.operator()
                rank = precedence.get(operator, -1)
                if rank < minimum:
                    break
                self.consume_operator(operator)
                right = self.expression(rank + 1)
                if self.type_of(left) != "number" or self.type_of(right) != "number":
                    self.fail("arithmetic requires numbers", "la aritmética requiere números")
                self.operation_count += 1
                if self.operation_count > 256:
                    self.fail("program exceeds the 256-arithmetic-operation limit", "el programa supera el límite de 256 operaciones aritméticas")
                left = Arithmetic(operator, left, right)
            return left
        finally:
            self.depth -= 1

    def type_of(self, expression):
        if isinstance(expression, (Integer, Arithmetic, WorkOut)):
            return "number"
        if isinstance(expression, Money):
            return "money"
        if isinstance(expression, FieldRead):
            kind = self.instances.get(_key(expression.instance))
            return self.kinds.get(_key(kind), {}).get(_key(expression.property), "unknown")
        if isinstance(expression, Text):
            return "text"
        return self.variable_types.get(_key(expression.value), "unknown")

    def declared_type(self):
        types = {"number_type": "number", "money_type": "money", "text_type": "text"}
        if self.token.kind in types:
            result = types[self.token.kind]
            self.i += 1
            return result
        self.fail("expected type 'number', 'money', or 'text'", "se esperaba el tipo 'número', 'dinero' o 'texto'")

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
        self.consumed_terminator = False
        if self.token.kind == "a":
            self.i += 1
            name = self.name()
            if self.token.kind == "is":
                self.i += 1
                self.take("a", "expected 'a kind of thing'", "se esperaba 'un tipo de cosa'")
                self.take("kind", "expected 'kind of thing'", "se esperaba 'tipo de cosa'")
                self.take("of", "expected 'of thing'", "se esperaba 'de cosa'")
                self.take("thing", "expected 'thing'", "se esperaba 'cosa'")
                properties = ()
            elif self.token.kind == "has":
                self.i += 1
                fields = []
                while True:
                    if self.token.kind == "a":
                        self.i += 1
                    field = self.name()
                    self.take("(", "expected a field type", "se esperaba el tipo del campo")
                    field_type = self.declared_type()
                    self.take(")", "expected ')' after the field type", "se esperaba ')' después del tipo")
                    if any(_key(item.name) == _key(field) for item in fields):
                        self.fail(f"field '{field}' is declared twice", f"el campo '{field}' está declarado dos veces")
                    fields.append(Property(field, field_type))
                    if self.token.kind != "and":
                        break
                    self.i += 1
                properties = tuple(fields)
            else:
                self.fail("expected 'is a kind of thing' or 'has a typed field'", "se esperaba 'es un tipo de cosa' o 'tiene un campo tipado'")
            if _key(name) in self.kinds:
                self.fail(f"kind '{name}' is already declared", f"el tipo '{name}' ya está declarado")
            self.kinds[_key(name)] = {_key(item.name): item.type_name for item in properties}
            return KindDecl(name, properties)
        if self.token.kind == "there":
            self.i += 1
            if self.language == "en":
                self.take("is", "expected 'There is'", "se esperaba 'Hay'")
            self.take("a", "expected an instance kind", "se esperaba el tipo de instancia")
            kind = self.name()
            kind_key = _key(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
            self.take("called", "expected 'called' and an instance name", "se esperaba 'llamado' y un nombre")
            instance = self.name()
            if _key(instance) in self.instances:
                self.fail(f"instance '{instance}' is already defined", f"la instancia '{instance}' ya está definida")
            values = {}
            while self.token.kind == "whose":
                self.i += 1
                field = self.name()
                field_key = _key(field)
                fields = self.kinds[kind_key]
                if field_key not in fields:
                    self.fail(f"kind '{kind}' has no field '{field}'", f"el tipo '{kind}' no tiene el campo '{field}'")
                self.take("is", "expected 'is' before the field value", "se esperaba 'es' antes del valor")
                value = self.expression()
                if self.type_of(value) != fields[field_key]:
                    self.fail(f"field '{field}' requires {fields[field_key]}", f"el campo '{field}' requiere {fields[field_key]}")
                values[field_key] = value
                if self.token.kind != "and":
                    break
                self.i += 1
                self.take("whose", "expected 'whose' before the next field", "se esperaba 'cuyo' antes del siguiente campo")
                self.i -= 1
            missing = set(self.kinds[kind_key]) - set(values)
            if missing:
                self.fail(f"instance is missing field '{sorted(missing)[0]}'", f"a la instancia le falta el campo '{sorted(missing)[0]}'")
            self.instances[_key(instance)] = kind
            return InstanceDecl(kind, instance, tuple(values.items()))
        if self.token.kind == "to":
            self.i += 1
            if self.token.kind in {"work", "calculate"}:
                self.i += 1
                if self.language == "en":
                    self.take("out", "expected 'work out'", "se esperaba 'calcular'")
                if self.token.kind == "the":
                    self.i += 1
                name = self.name()
                self.take("(", "expected '(number)' after the calculated name", "se esperaba '(número)' después del nombre del cálculo")
                if self.declared_type() != "number":
                    self.fail("a calculated value must return a number", "un cálculo debe devolver un número")
                self.take(")", "expected ')' after the result type", "se esperaba ')' después del tipo del resultado")
                self.take("of", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
                self.take("a", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
                parameter = self.name()
                self.take("(", "expected '(number)' after the parameter", "se esperaba '(número)' después del parámetro")
                if self.declared_type() != "number":
                    self.fail("a calculated value requires a number parameter", "el cálculo requiere un parámetro numérico")
                self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
                self.take(":", "expected ':' before the answer", "se esperaba ':' antes de la respuesta")
                self.take("the", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                self.take("answer", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                self.take("is", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                key = _key(parameter)
                if key in self.names:
                    self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido")
                self.names.add(key)
                self.variable_types[key] = "number"
                answer = self.expression()
                if self.type_of(answer) != "number":
                    self.fail("the answer must be numeric", "la respuesta debe ser numérica")
                self.names.remove(key)
                self.variable_types.pop(key, None)
                self.take(".", "expected '.' after the answer", "se esperaba '.' después de la respuesta")
                if _key(name) in self.worked_out:
                    self.fail(f"calculated value '{name}' is already defined", f"el cálculo '{name}' ya está definido")
                self.worked_out.add(_key(name))
                self.consumed_terminator = True
                return WorkOutDecl(name, parameter, answer)
            name = self.name()
            self.take("a", "expected 'a' before the parameter", "se esperaba 'un' antes del parámetro")
            parameter = self.name()
            self.take("(", "expected a parameter type", "se esperaba un tipo de parámetro")
            parameter_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
            self.take(":", "expected ':' before the verb body", "se esperaba ':' antes del cuerpo del verbo")
            self.take("say", "a typed verb body must say its parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
            key = _key(parameter)
            if key in self.names:
                self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido")
            self.names.add(key)
            self.variable_types[key] = parameter_type
            body = self.expression()
            self.names.remove(key)
            self.variable_types.pop(key, None)
            if not isinstance(body, Name) or _key(body.value) != key:
                self.fail("a typed verb body must say its actual parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
            self.take(".", "expected '.' after the verb body", "se esperaba '.' después del cuerpo del verbo")
            if _key(name) in self.verbs:
                self.fail(f"verb '{name}' is already defined", f"el verbo '{name}' ya está definido")
            self.verbs[_key(name)] = parameter_type
            self.consumed_terminator = True
            return VerbDecl(name, parameter, parameter_type)
        if self.token.kind == "let":
            self.i += 1
            name = self.name()
            key = _key(name)
            if key in self.names:
                self.fail(f"variable '{name}' is already defined", f"la variable '{name}' ya está definida")
            self.take("(", "expected a value type after the variable name", "se esperaba un tipo después del nombre")
            value_type = self.declared_type()
            self.take(")", "expected ')' after the type", "se esperaba ')' después del tipo")
            if self.language == "es":
                self.take("be", "expected 'igual a'", "se esperaba 'igual a'")
                if self.token.kind != "to_the":
                    self.take("a", "expected 'igual a' or 'igual al'", "se esperaba 'igual a' o 'igual al'")
            else:
                self.take("be", "expected 'be'", "se esperaba 'igual a'")
            value = self.expression()
            if self.type_of(value) != value_type:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
            self.names.add(key)
            self.variable_types[key] = value_type
            return Let(name, value, value_type)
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
            right = self.expression()
            if self.type_of(left) != self.type_of(right):
                self.fail("an assertion compares values of the same type", "una afirmación compara valores del mismo tipo")
            return AssertEqual(left, right)
        if self.token.kind == "word" and _key(_read_name(self.token.value, self.language, self.glossary)) in self.verbs:
            name = self.name()
            argument = self.expression()
            if self.type_of(argument) != self.verbs[_key(name)]:
                self.fail(f"verb '{name}' received an argument of the wrong type", f"el verbo '{name}' recibió un argumento de tipo incorrecto")
            return VerbCall(name, argument)
        self.fail("expected Let, Say, or an assertion; a declared verb call must name a declared verb", "se esperaba Sea, Diga o una afirmación")

def parse_with_offsets(source: str, language: str = "en", glossary=None) -> tuple[Program, tuple[int, ...]]:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    parser = _Parser(source, language, glossary)
    statements = []
    offsets = []
    while parser.token.kind != "end":
        if len(statements) >= 256:
            parser.fail("please use at most 256 instructions", "use como máximo 256 instrucciones")
        offsets.append(parser.token.position)
        statements.append(parser.statement())
        if parser.consumed_terminator:
            continue
        if parser.token.kind == ".":
            parser.i += 1
        elif parser.token.kind != "end":
            parser.fail("put a period between instructions", "ponga un punto entre instrucciones")
    return Program(tuple(statements)), tuple(offsets)


def parse(source: str, language: str = "en", glossary=None) -> Program:
    return parse_with_offsets(source, language, glossary)[0]


def _render_expr(expr: Expression, language: str, parent=0, glossary=None) -> str:
    return _render_expression(expr, _OPERATOR_WORDS[language], parent, language, glossary or {})


def render(program: Program, language: str = "en", glossary=None) -> str:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    glossary = _validate_glossary(glossary, language)
    show = lambda value: _shown_name(value, language, glossary)
    lines = []
    for statement in program.statements:
        if isinstance(statement, Let):
            shown_type = statement.type_name if language == "en" else {"number": "número", "money": "dinero", "text": "texto"}[statement.type_name]
            if language == "en":
                line = f"Let {show(statement.name)} ({shown_type}) be {_render_expr(statement.value, language, glossary=glossary)}"
            elif isinstance(statement.value, WorkOut):
                value = statement.value
                line = f"Sea {show(statement.name)} ({shown_type}) igual al {show(value.name)} de {_render_expr(value.argument, language, glossary=glossary)}"
            else:
                line = f"Sea {show(statement.name)} ({shown_type}) igual a {_render_expr(statement.value, language, glossary=glossary)}"
        elif isinstance(statement, Say):
            line = f"{'Say' if language == 'en' else 'Diga'} {_render_expr(statement.value, language, glossary=glossary)}"
        elif isinstance(statement, AssertEqual):
            prefix = "In every case" if language == "en" else "En todos los casos"
            verb = "is" if language == "en" else "es"
            lines.append(f"{prefix}, {_render_expr(statement.left, language, glossary=glossary)} {verb} {_render_expr(statement.right, language, glossary=glossary)}.")
            continue
        elif isinstance(statement, KindDecl):
            if statement.properties:
                props = []
                for prop in statement.properties:
                    if language == "en":
                        article = "an" if prop.name[:1].casefold() in "aeiou" else "a"
                        type_name = prop.type_name
                        props.append(f"{article} {show(prop.name)} ({type_name})")
                    else:
                        article = "una" if show(prop.name).casefold().endswith("a") else "un"
                        type_name = {"number": "número", "money": "dinero", "text": "texto"}[prop.type_name]
                        props.append(f"{article} {show(prop.name)} ({type_name})")
                line = f"A {show(statement.name)} has " + " and ".join(props) if language == "en" else f"Un {show(statement.name)} tiene " + " y ".join(props)
            else:
                line = f"A {show(statement.name)} is a kind of thing" if language == "en" else f"Un {show(statement.name)} es un tipo de cosa"
        elif isinstance(statement, InstanceDecl):
            if language == "en":
                fields = " and ".join(f"whose {show(key)} is {_render_expr(value, language, glossary=glossary)}" for key, value in statement.fields)
                line = f"There is a {show(statement.kind)} called {show(statement.name)}" + (f" {fields}" if fields else "")
            else:
                fields = " y ".join(f"cuyo {show(key)} es {_render_expr(value, language, glossary=glossary)}" for key, value in statement.fields)
                line = f"Hay un {show(statement.kind)} llamado {show(statement.name)}" + (f" {fields}" if fields else "")
        elif isinstance(statement, VerbDecl):
            if language == "en":
                line = f"To {show(statement.name)} a {show(statement.parameter)} ({statement.parameter_type}): Say {show(statement.parameter)}."
            else:
                kind = {"number": "número", "money": "dinero", "text": "texto"}[statement.parameter_type]
                line = f"Para {show(statement.name)} un {show(statement.parameter)} ({kind}): Diga {show(statement.parameter)}."
            lines.append(line)
            continue
        elif isinstance(statement, VerbCall):
            line = f"{show(statement.name)} {_render_expr(statement.argument, language, glossary=glossary)}"
        elif isinstance(statement, WorkOutDecl):
            if language == "en":
                line = f"To work out the {show(statement.name)} (number) of a {show(statement.parameter)} (number): The answer is {_render_expr(statement.answer, language, glossary=glossary)}."
            else:
                line = f"Para calcular el {show(statement.name)} (número) de un {show(statement.parameter)} (número): La respuesta es {_render_expr(statement.answer, language, glossary=glossary)}."
            lines.append(line)
            continue
        else:
            raise TypeError(f"unsupported statement: {type(statement).__name__}")
        lines.append(line + ".")
    return "\n".join(lines) + ("\n" if lines else "")


_OPERATOR_WORDS = {
    "en": {"+": "plus", "-": "minus", "*": "times", "/": "divided by"},
    "es": {"+": "más", "-": "menos", "*": "por", "/": "entre"},
}
_OPERATOR_SYMBOLS = {"+": "+", "-": "-", "*": "*", "/": "/"}


def _render_expression(expr: Expression, operators: dict[str, str], parent=0, language="en", glossary=None, native=False) -> str:
    if isinstance(expr, Integer):
        return str(expr.value)
    if isinstance(expr, Money):
        return f"${expr.value // 100}.{expr.value % 100:02d}"
    if isinstance(expr, FieldRead):
        first, last = ("the", "of") if language == "en" else ("el", "de")
        return f"{first} {_shown_name(expr.property, language, glossary or {})} {last} {_shown_name(expr.instance, language, glossary or {})}"
    if isinstance(expr, Text):
        if native:
            return '"' + expr.value.replace('"', '""').replace("{", "{{").replace("}", "}}") + '"'
        return json.dumps(expr.value, ensure_ascii=False)
    if isinstance(expr, Name):
        return _shown_name(expr.value, language, glossary or {})
    if isinstance(expr, WorkOut):
        first, last = ("the", "of") if language == "en" else ("el", "de")
        argument = _render_expression(expr.argument, operators, 0, language, glossary, native)
        if isinstance(expr.argument, Arithmetic):
            argument = f"({argument})"
        return f"{first} {_shown_name(expr.name, language, glossary or {})} {last} {argument}"
    precedence = 10 if expr.operator in "+-" else 20
    result = f"{_render_expression(expr.left, operators, precedence, language, glossary, native)} {operators[expr.operator]} {_render_expression(expr.right, operators, precedence + 1, language, glossary, native)}"
    return f"({result})" if precedence < parent else result


def _native_expr(expr: Expression, parent=0) -> str:
    return _render_expression(expr, _OPERATOR_SYMBOLS, parent, "en", native=True)


def lower(program: Program) -> str:
    lines = []
    for statement in program.statements:
        if isinstance(statement, Let):
            lines.append(f"Let the {statement.name} ({statement.type_name}) be {_native_expr(statement.value)}.")
        elif isinstance(statement, Say):
            lines.append(f"Say {_native_expr(statement.value)}.")
        elif isinstance(statement, AssertEqual):
            lines.append(f"In every case, {_native_expr(statement.left)} is {_native_expr(statement.right)}.")
        elif isinstance(statement, KindDecl):
            if statement.properties:
                props = []
                for prop in statement.properties:
                    article = "an" if prop.name[:1].casefold() in "aeiou" else "a"
                    props.append(f"{article} {prop.name} ({prop.type_name})")
                lines.append(f"A {statement.name} has " + " and ".join(props) + ".")
            else:
                lines.append(f"A {statement.name} is a kind of thing.")
        elif isinstance(statement, InstanceDecl):
            fields = " and ".join(f"whose {key} is {_native_expr(value)}" for key, value in statement.fields)
            lines.append(f"There is a {statement.kind} called {statement.name}" + (f" {fields}" if fields else "") + ".")
        elif isinstance(statement, VerbDecl):
            lines.append(f"To {statement.name} a {statement.parameter} ({statement.parameter_type}):\n  Say {statement.parameter}.")
        elif isinstance(statement, VerbCall):
            lines.append(f"{statement.name} {_native_expr(statement.argument)}.")
        elif isinstance(statement, WorkOutDecl):
            lines.append(f"To work out the {statement.name} (number) of a {statement.parameter} (number):\n  The answer is {_native_expr(statement.answer)}.")
        else:
            raise TypeError(f"unsupported statement: {type(statement).__name__}")
    return "\n".join(lines) + ("\n" if lines else "")


def compile_controlled(source: str, language: str = "en", glossary=None):
    return compile_source(lower(parse(source, language, glossary)))


def prove_controlled(source: str, language: str = "en", glossary=None):
    return prove_source(lower(parse(source, language, glossary)))
