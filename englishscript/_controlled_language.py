from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _calendar_date
import json
import re
from typing import Mapping, TypeAlias

from .compiler import KEYWORDS, compile_source, pluralize, prove_source


class ControlledLanguageError(ValueError):
    def __init__(self, language: str, position: int, message: str):
        self.language = language
        self.position = position
        self.message = message
        lead = "Error en el carácter" if language == "es" else "Controlled-language error at character"
        super().__init__(f"{lead} {position + 1}: {message}")


_DECIMAL_RE = re.compile(r"^[0-9]+\.[0-9]+$")
_DATE_RE = re.compile(r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")


@dataclass(frozen=True)
class Integer:
    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
            raise ValueError("Integer requires a non-negative int; use Negate for negative values")


@dataclass(frozen=True)
class Decimal:
    value: str

    def __post_init__(self):
        if not isinstance(self.value, str) or not _DECIMAL_RE.match(self.value):
            raise ValueError("Decimal requires a non-negative decimal string like '1.5'; use Negate for negative values")


@dataclass(frozen=True)
class Money:
    value: int

    def __post_init__(self):
        if isinstance(self.value, bool) or not isinstance(self.value, int) or self.value < 0:
            raise ValueError("Money requires non-negative integer cents; use Negate for negative amounts")


@dataclass(frozen=True)
class DateLiteral:
    value: str

    def __post_init__(self):
        if not isinstance(self.value, str) or not _DATE_RE.match(self.value):
            raise ValueError("DateLiteral requires an ISO date string YYYY-MM-DD")
        _calendar_date.fromisoformat(self.value)


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Name:
    value: str


@dataclass(frozen=True)
class Negate:
    operand: Expression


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


@dataclass(frozen=True)
class RecordValue:
    record: str
    fields: tuple[tuple[str, Expression], ...]


Expression: TypeAlias = (
    Integer | Decimal | Money | DateLiteral | Text | Name | Negate | Arithmetic | WorkOut | FieldRead | RecordValue
)


@dataclass(frozen=True)
class Comparison:
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class Logical:
    operator: str
    left: Condition
    right: Condition


Condition: TypeAlias = Comparison | Logical


@dataclass(frozen=True)
class Let:
    name: str
    value: Expression
    type_name: str = "number"


@dataclass(frozen=True)
class SetVar:
    name: str
    value: Expression


@dataclass(frozen=True)
class SetField:
    instance: str
    property: str
    value: Expression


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
class RecordDecl:
    name: str
    properties: tuple[Property, ...]


@dataclass(frozen=True)
class InstanceDecl:
    kind: str
    name: str
    fields: tuple[tuple[str, Expression], ...]


@dataclass(frozen=True)
class KindRule:
    kind: str
    property: str
    relation: str
    bound: Expression


@dataclass(frozen=True)
class VerbPromise:
    kind: str
    condition: Condition | None = None


@dataclass(frozen=True)
class VerbRole:
    preposition: str | None
    name: str
    type_name: str


@dataclass(frozen=True)
class VerbDecl:
    name: str
    roles: tuple[VerbRole, ...]
    promises: tuple[VerbPromise, ...] = ()
    body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class VerbCall:
    name: str
    arguments: tuple[tuple[str | None, Expression], ...]


@dataclass(frozen=True)
class WorkOutDecl:
    name: str
    parameter: str
    answer: Expression


@dataclass(frozen=True)
class IfStmt:
    condition: Condition
    then_body: tuple[Statement, ...]
    else_body: tuple[Statement, ...] = ()


@dataclass(frozen=True)
class ForEach:
    kind: str
    body: tuple[Statement, ...]


Statement: TypeAlias = (
    Let | SetVar | SetField | Say | AssertEqual | KindDecl | RecordDecl
    | InstanceDecl | KindRule | VerbDecl | VerbCall | WorkOutDecl | IfStmt | ForEach
)


@dataclass(frozen=True)
class Program:
    statements: tuple[Statement, ...]


@dataclass(frozen=True)
class _Token:
    kind: str
    value: str
    position: int
    line: int = 1
    indent: int = 0
    column: int = 0


_WORDS = {
    "en": {
        "let": "let", "be": "be", "say": "say", "in": "in", "every": "every",
        "case": "case", "is": "is", "plus": "+", "minus": "minus_word", "times": "*",
        "divided": "divided", "by": "by",
        "number": "number_type", "text": "text_type", "money": "money_type", "date": "date_type",
        "the": "the", "a": "a", "an": "a",
        "kind": "kind", "of": "of", "thing": "thing", "to": "to",
        "from": "from", "with": "with",
        "work": "work", "out": "out", "answer": "answer",
        "has": "has", "there": "there", "called": "called", "whose": "whose", "and": "and",
        "record": "record", "set": "set",
        "if": "if", "otherwise": "otherwise", "for": "for", "each": "each",
        "not": "not", "greater": "greater", "more": "more", "less": "less", "than": "than",
        "at": "at", "least": "least", "most": "most", "or": "or",
        "this": "this", "verb": "verb", "never": "never", "fails": "fails",
        "produces": "produces", "no": "no", "external": "external", "effects": "effects",
        "works": "works", "only": "only", "when": "when", "on": "on", "success": "success",
    },
    "es": {
        "sea": "let", "igual": "be", "a": "a_prep", "diga": "say", "en": "in",
        "todos": "every", "casos": "case",
        "es": "is_s", "son": "is_p",
        "más": "+", "menos": "minus_word", "por": "*", "entre": "/",
        "número": "number_type", "texto": "text_type", "dinero": "money_type", "fecha": "date_type",
        "el": "def_ms", "la": "def_fs", "los": "def_mp", "las": "def_fp",
        "un": "indef_ms", "una": "indef_fs", "unos": "indef_mp", "unas": "indef_fp",
        "del": "of_def_ms", "al": "to_def_ms",
        "tipo": "kind", "de": "of", "cosa": "thing", "para": "to", "calcular": "calculate",
        "respuesta": "answer",
        "tiene": "has_s", "tienen": "has_p", "hay": "there",
        "llamado": "called_ms", "llamada": "called_fs", "llamados": "called_mp", "llamadas": "called_fp",
        "cuyo": "whose_ms", "cuya": "whose_fs", "cuyos": "whose_mp", "cuyas": "whose_fp",
        "y": "and", "registro": "record", "con": "with", "desde": "from", "hacia": "to_role",
        "fije": "set", "si": "if", "no": "not", "cada": "each",
        "mayor": "greater_s", "mayores": "greater_p", "menor": "less_s", "menores": "less_p",
        "que": "than", "como": "as_word", "máximo": "most", "o": "or",
        "este": "this", "verbo": "verb", "nunca": "never", "falla": "fails",
        "produce": "produces", "efectos": "effects", "externos": "external",
        "solo": "only", "funciona": "works", "cuando": "when", "tener": "have", "éxito": "success",
    },
}
_RESERVED = {word.casefold() for word in KEYWORDS}
_RESERVED.update(word for table in _WORDS.values() for word in table)

_ES_DEF_TOKENS = {"def_ms": ("m", "s"), "def_fs": ("f", "s"), "def_mp": ("m", "p"), "def_fp": ("f", "p")}
_ES_INDEF_TOKENS = {"indef_ms": ("m", "s"), "indef_fs": ("f", "s"), "indef_mp": ("m", "p"), "indef_fp": ("f", "p")}
_ES_WHOSE_TOKENS = {"whose_ms": ("m", "s"), "whose_fs": ("f", "s"), "whose_mp": ("m", "p"), "whose_fp": ("f", "p")}
_ES_CALLED_TOKENS = {"called_ms": ("m", "s"), "called_fs": ("f", "s"), "called_mp": ("m", "p"), "called_fp": ("f", "p")}

_ES_DEF = {("m", "s"): "el", ("f", "s"): "la", ("m", "p"): "los", ("f", "p"): "las"}
_ES_INDEF = {("m", "s"): "un", ("f", "s"): "una", ("m", "p"): "unos", ("f", "p"): "unas"}
_ES_WHOSE = {("m", "s"): "cuyo", ("f", "s"): "cuya", ("m", "p"): "cuyos", ("f", "p"): "cuyas"}
_ES_CALLED = {("m", "s"): "llamado", ("f", "s"): "llamada", ("m", "p"): "llamados", ("f", "p"): "llamadas"}
_ES_OF_DEF = {("m", "s"): "del ", ("f", "s"): "de la ", ("m", "p"): "de los ", ("f", "p"): "de las "}

_ES_BUILTIN_NOUNS = {
    "producto": ("m", "s"),
    "precio": ("m", "s"),
    "valor": ("m", "s"),
    "total": ("m", "s"),
    "doble": ("m", "s"),
}

_ROLE_PREPS_EN = {"from": "from", "to": "to", "with": "with"}
_ROLE_PREPS_ES = {"from": "from", "to_role": "to", "with": "with"}
_ROLE_PREP_WORDS = {
    "en": {"from": "from", "to": "to", "with": "with"},
    "es": {"from": "desde", "to": "hacia", "with": "con"},
}


def _validate_glossary(glossary):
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
        if not isinstance(forms, Mapping) or set(forms) - {"en", "es", "gender", "number"}:
            raise ValueError("glossary forms must map 'en', 'es', 'gender', and/or 'number'")
        normalized_forms = {}
        for locale in ("en", "es"):
            if locale in forms:
                form = forms[locale]
                if not isinstance(form, str) or not form.isalpha() or form.casefold() in _RESERVED:
                    raise ValueError("glossary forms must be non-reserved names")
                normalized_forms[locale] = form
        if "gender" in forms:
            gender = forms["gender"]
            if gender not in ("m", "f"):
                raise ValueError("glossary gender must be 'm' or 'f'")
            normalized_forms["gender"] = gender
        if "number" in forms:
            number = forms["number"]
            if number not in ("s", "p"):
                raise ValueError("glossary number must be 's' or 'p'")
            normalized_forms["number"] = number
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


def _glossary_es_grammar(canonical: str, glossary: dict) -> tuple[str, str] | None:
    entry = glossary.get(canonical)
    if entry is None:
        for key, forms in glossary.items():
            if _key(key) == _key(canonical):
                entry = forms
                break
    if entry and "gender" in entry:
        return entry["gender"], entry.get("number", "s")
    shown = _shown_name(canonical, "es", glossary)
    builtin = _ES_BUILTIN_NOUNS.get(_key(shown))
    if builtin is not None:
        return builtin
    if len(shown) == 1 and shown.isalpha():
        return ("m", "s")
    return None


def _require_es_grammar(canonical: str, glossary: dict) -> tuple[str, str]:
    found = _glossary_es_grammar(canonical, glossary)
    if found is not None:
        return found
    shown = _shown_name(canonical, "es", glossary)
    raise ControlledLanguageError(
        "es",
        0,
        f"se desconoce el género gramatical de '{shown}'; declárelo en el glosario con 'gender' ('m' o 'f')",
    )


def _key(value):
    return value.casefold()


def _en_article(word: str, capitalized: bool = False) -> str:
    art = "an" if word[:1].casefold() in "aeiou" else "a"
    return art.capitalize() if capitalized else art


def _cap_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def _grammar_label_es(gn: tuple[str, str]) -> str:
    gender = "masculino" if gn[0] == "m" else "femenino"
    number = "singular" if gn[1] == "s" else "plural"
    return f"{gender} {number}"


def _lex(source: str, language: str) -> list[_Token]:
    if not isinstance(source, str):
        raise TypeError("source must be text")
    if len(source) > 4096:
        raise ControlledLanguageError(
            language,
            4096,
            "program exceeds the 4096-character limit" if language == "en" else "el programa supera el límite de 4096 caracteres",
        )
    tokens = []
    i = 0
    line = 1
    line_start = 0
    line_indent = None
    while i < len(source):
        if len(tokens) >= 2048:
            raise ControlledLanguageError(
                language,
                i,
                "program exceeds the 2048-token limit" if language == "en" else "el programa supera el límite de 2048 tokens",
            )
        char = source[i]
        if char == "\n":
            i += 1
            line += 1
            line_start = i
            line_indent = None
            continue
        if char.isspace():
            i += 1
            continue
        col = i - line_start
        if line_indent is None:
            line_indent = col
        if char in "0123456789":
            start = i
            while i < len(source) and source[i] in "0123456789":
                i += 1
            if i + 1 < len(source) and source[i] == "." and source[i + 1] in "0123456789":
                i += 1
                while i < len(source) and source[i] in "0123456789":
                    i += 1
                raw = source[start:i]
                if len(raw) - 1 > 128:
                    raise ControlledLanguageError(
                        language,
                        start,
                        "decimal literal exceeds the 128-digit limit" if language == "en" else "el decimal supera el límite de 128 dígitos",
                    )
                tokens.append(_Token("decimal", raw, start, line, line_indent, col))
            else:
                if i - start > 128:
                    raise ControlledLanguageError(
                        language,
                        start,
                        "integer literal exceeds the 128-digit limit" if language == "en" else "el entero supera el límite de 128 dígitos",
                    )
                tokens.append(_Token("integer", source[start:i], start, line, line_indent, col))
            continue
        if char == '"':
            start = i
            try:
                value, length = json.JSONDecoder().raw_decode(source[i:])
            except json.JSONDecodeError:
                raise ControlledLanguageError(
                    language,
                    start,
                    "invalid quoted text" if language == "en" else "texto entre comillas no válido",
                ) from None
            if not isinstance(value, str):
                raise ControlledLanguageError(
                    language,
                    start,
                    "expected quoted text" if language == "en" else "se esperaba texto entre comillas",
                )
            if any(ch in value for ch in "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029\x00“”"):
                raise ControlledLanguageError(
                    language,
                    start,
                    "quoted text cannot contain a newline or line separators, curly double quotes, or NUL"
                    if language == "en"
                    else "el texto entre comillas no puede contener separadores de línea, comillas curvas ni NUL",
                )
            i += length
            tokens.append(_Token("text", value, start, line, line_indent, col))
            continue
        if language == "en" and source[i:i + 2] in ("'s", "’s"):
            after = i + 2
            if after == len(source) or not (source[after].isalpha() or source[after] == "_"):
                tokens.append(_Token("'s", "'s", i, line, line_indent, col))
                i += 2
                continue
        if char.isalpha() or char == "_":
            start = i
            i += 1
            while i < len(source) and (source[i].isalpha() or source[i] == "_"):
                i += 1
            value = source[start:i]
            canonical = _WORDS[language].get(value.casefold())
            tokens.append(_Token("word" if canonical is None else canonical, value, start, line, line_indent, col))
            continue
        if char == "$":
            start = i
            i += 1
            digits = i
            while i < len(source) and source[i] in "0123456789":
                i += 1
            whole = source[digits:i]
            if not whole:
                raise ControlledLanguageError(
                    language,
                    start,
                    "expected a dollar amount with up to two decimal places"
                    if language == "en"
                    else "se esperaba una cantidad en dólares con hasta dos decimales",
                )
            if len(whole) > 18:
                raise ControlledLanguageError(
                    language,
                    start,
                    "money amount exceeds the 18-digit limit" if language == "en" else "la cantidad de dinero supera el límite de 18 dígitos",
                )
            fraction = ""
            if i + 1 < len(source) and source[i] == "." and source[i + 1] in "0123456789":
                i += 1
                fraction_start = i
                while i < len(source) and source[i] in "0123456789":
                    i += 1
                fraction = source[fraction_start:i]
                if len(fraction) > 2:
                    raise ControlledLanguageError(
                        language,
                        fraction_start + 2,
                        "money amounts support at most two decimal places"
                        if language == "en"
                        else "las cantidades de dinero admiten como máximo dos decimales",
                    )
            cents = int(whole) * 100 + int((fraction + "00")[:2])
            tokens.append(_Token("money", str(cents), start, line, line_indent, col))
            continue
        if char in "+-*/().,:":
            tokens.append(_Token(char, char, i, line, line_indent, col))
            i += 1
            continue
        raise ControlledLanguageError(language, i, "carácter no permitido" if language == "es" else "character is not allowed")
    tokens.append(_Token("end", "", len(source), line + 1, 0, 0))
    return tokens


def _is_constant_expr(expr: Expression) -> bool:
    if isinstance(expr, (Integer, Decimal, Money, DateLiteral)):
        return True
    if isinstance(expr, Negate):
        return _is_constant_expr(expr.operand)
    if isinstance(expr, Arithmetic):
        return _is_constant_expr(expr.left) and _is_constant_expr(expr.right)
    return False


class _Parser:
    def __init__(self, source: str, language: str, glossary=None):
        self.language = language
        self.tokens = _lex(source, language)
        self.i = 0
        self.names: dict[str, str] = {}
        self.variable_types: dict[str, str] = {}
        self.kinds: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {}
        self.records: dict[str, tuple[str, dict[str, tuple[str, str]]]] = {}
        self.kind_plurals: set[str] = set()
        self.all_fields: set[str] = set()
        self.instances: dict[str, tuple[str, str]] = {}
        self.verbs: dict[str, tuple[str, tuple[VerbRole, ...]]] = {}
        self.worked_out: dict[str, str] = {}
        self.loop_kinds: list[str] = []
        self.noun_grammar: dict[str, tuple[str, str]] = {}
        self.glossary = _validate_glossary(glossary)
        self.consumed_terminator = False
        self.depth = 0
        self.operation_count = 0
        self.statement_count = 0

    @property
    def token(self):
        return self.tokens[self.i]

    def peek(self, offset=1):
        index = self.i + offset
        return self.tokens[index] if index < len(self.tokens) else self.tokens[-1]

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
            self.fail(
                "variable names must contain only core-supported letters and cannot be reserved",
                "los nombres solo pueden contener letras admitidas y no reservadas",
            )
        self.i += 1
        return _read_name(token.value, self.language, self.glossary)

    def _register_es_grammar(self, canonical: str, gn: tuple[str, str]):
        if self.language != "es":
            return
        declared = _glossary_es_grammar(canonical, self.glossary)
        key = _key(canonical)
        existing = self.noun_grammar.get(key)
        expected = declared if declared is not None else existing
        if expected is not None and expected != gn:
            shown = _shown_name(canonical, "es", self.glossary)
            self.fail(
                f"Spanish gender/number mismatch for '{shown}'",
                f"el artículo o adjetivo de '{shown}' debe ser {_grammar_label_es(expected)}, no {_grammar_label_es(gn)}",
            )
        self.noun_grammar[key] = gn

    def _check_es_grammar(self, canonical: str, gn: tuple[str, str]):
        if self.language != "es":
            return
        key = _key(canonical)
        expected = self.noun_grammar.get(key) or _glossary_es_grammar(canonical, self.glossary)
        if expected is None:
            shown = _shown_name(canonical, "es", self.glossary)
            self.fail(
                f"unknown Spanish gender for '{shown}'",
                f"se desconoce el género gramatical de '{shown}'",
            )
        if expected != gn:
            shown = _shown_name(canonical, "es", self.glossary)
            self.fail(
                f"Spanish gender/number mismatch for '{shown}'",
                f"concordancia incorrecta para '{shown}': se esperaba {_grammar_label_es(expected)}, no {_grammar_label_es(gn)}",
            )

    def _es_grammar_of(self, canonical: str) -> tuple[str, str]:
        key = _key(canonical)
        found = self.noun_grammar.get(key) or _glossary_es_grammar(canonical, self.glossary)
        if found is None:
            shown = _shown_name(canonical, "es", self.glossary)
            self.fail(
                f"unknown Spanish gender for '{shown}'",
                f"se desconoce el género gramatical de '{shown}'",
            )
        return found

    def _take_es_indef(self) -> tuple[str, str]:
        if self.token.kind not in _ES_INDEF_TOKENS:
            self.fail("expected an indefinite article", "se esperaba un artículo indefinido ('un', 'una', 'unos' o 'unas')")
        gn = _ES_INDEF_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_def(self) -> tuple[str, str]:
        if self.token.kind not in _ES_DEF_TOKENS:
            self.fail("expected a definite article", "se esperaba un artículo definido ('el', 'la', 'los' o 'las')")
        gn = _ES_DEF_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_whose(self) -> tuple[str, str]:
        if self.token.kind not in _ES_WHOSE_TOKENS:
            self.fail("expected 'whose'", "se esperaba 'cuyo', 'cuya', 'cuyos' o 'cuyas'")
        gn = _ES_WHOSE_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_called(self) -> tuple[str, str]:
        if self.token.kind not in _ES_CALLED_TOKENS:
            self.fail("expected 'called'", "se esperaba 'llamado', 'llamada', 'llamados' o 'llamadas'")
        gn = _ES_CALLED_TOKENS[self.token.kind]
        self.i += 1
        return gn

    def _take_es_is(self, number: str):
        expected = "is_p" if number == "p" else "is_s"
        if self.token.kind != expected:
            self.fail(
                "expected 'is'",
                "se esperaba 'son' para un sujeto plural" if number == "p" else "se esperaba 'es' para un sujeto singular",
            )
        self.i += 1

    def _finish_set_field(self, owner: str, prop: str) -> SetField:
        canon_owner, canon_prop, expected, mutable, _is_loop = self._resolve_field(owner, prop)
        if not mutable:
            self.fail(
                f"record '{canon_owner}' is immutable and its fields cannot be changed",
                f"el registro '{canon_owner}' es inmutable y sus campos no pueden cambiarse",
            )
        self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor")
        value = self.expression()
        if self.type_of(value) != expected:
            self.fail(f"field '{canon_prop}' requires {expected}", f"el campo '{canon_prop}' requiere {expected}")
        return SetField(canon_owner, canon_prop, value)

    def _check_top_name_free(self, name: str):
        key = _key(name)
        if (
            key in self.names
            or key in self.kinds
            or key in self.records
            or key in self.kind_plurals
            or key in self.instances
            or key in self.worked_out
        ):
            self.fail(f"'{name}' is already defined", f"'{name}' ya está definido")

    def _register_type_plural(self, name: str):
        pl = _key(pluralize(name))
        if pl != _key(name):
            if (
                pl in self.names
                or pl in self.kinds
                or pl in self.records
                or pl in self.kind_plurals
                or pl in self.instances
                or pl in self.worked_out
            ):
                self.fail(
                    f"plural form '{pl}' of '{name}' conflicts with an existing name",
                    f"el plural '{pl}' de '{name}' entra en conflicto con un nombre existente",
                )
            self.kind_plurals.add(pl)

    def _fields_for_type(self, type_name: str) -> dict[str, tuple[str, str]] | None:
        key = _key(type_name)
        if key in self.kinds:
            return self.kinds[key][1]
        if key in self.records:
            return self.records[key][1]
        return None

    def _owner_info(self, owner: str) -> tuple[str, str, bool, bool] | None:
        key = _key(owner)
        if key in self.instances:
            canon_inst, kind_name = self.instances[key]
            return canon_inst, kind_name, True, False
        if key in self.variable_types:
            var_type = self.variable_types[key]
            canon_var = self.names[key]
            if _key(var_type) in self.kinds:
                return canon_var, var_type, True, False
            if _key(var_type) in self.records:
                return canon_var, var_type, False, False
        for loop_kind in reversed(self.loop_kinds):
            if _key(loop_kind) == key:
                return loop_kind, loop_kind, True, True
        return None

    def _resolve_field(self, owner: str, prop: str) -> tuple[str, str, str, bool, bool]:
        info = self._owner_info(owner)
        if info is None:
            self.fail(f"instance '{owner}' is not defined", f"la instancia '{owner}' no está definida")
        canon_owner, owner_type, mutable, is_loop = info
        fields = self._fields_for_type(owner_type) or {}
        prop_key = _key(prop)
        if prop_key not in fields:
            self.fail(f"instance '{owner}' has no field '{prop}'", f"la instancia '{owner}' no tiene el campo '{prop}'")
        canon_prop, field_type = fields[prop_key]
        return canon_owner, canon_prop, field_type, mutable, is_loop

    def _parse_property_list(self) -> tuple[Property, ...]:
        fields = []
        while True:
            if self.language == "en":
                if self.token.kind == "a":
                    self.i += 1
                field = self.name()
            else:
                gn = self._take_es_indef()
                field = self.name()
                self._register_es_grammar(field, gn)
            if _key(field) in self.worked_out:
                self.fail(
                    f"field '{field}' cannot share the name of a calculated value",
                    f"el campo '{field}' no puede compartir nombre con un cálculo",
                )
            self.take("(", "expected a field type", "se esperaba el tipo del campo")
            field_type = self.declared_type()
            self.take(")", "expected ')' after the field type", "se esperaba ')' después del tipo")
            if any(_key(item.name) == _key(field) for item in fields):
                self.fail(f"field '{field}' is declared twice", f"el campo '{field}' está declarado dos veces")
            fields.append(Property(field, field_type))
            if self.token.kind != "and":
                break
            self.i += 1
        return tuple(fields)

    def _parse_whose_fields(self, type_name: str, fields_schema: dict[str, tuple[str, str]]) -> tuple[tuple[str, Expression], ...]:
        values = {}
        ordered = []
        while (self.language == "en" and self.token.kind == "whose") or (
            self.language == "es" and self.token.kind in _ES_WHOSE_TOKENS
        ):
            if self.language == "en":
                self.i += 1
                field = self.name()
                field_key = _key(field)
                if field_key not in fields_schema:
                    self.fail(f"kind '{type_name}' has no field '{field}'", f"el tipo '{type_name}' no tiene el campo '{field}'")
                canon_field, expected = fields_schema[field_key]
                if field_key in values:
                    self.fail(f"field '{canon_field}' is given twice", f"el campo '{canon_field}' está repetido")
                self.take("is", "expected 'is' before the field value", "se esperaba 'es' antes del valor")
            else:
                whose_gn = self._take_es_whose()
                field = self.name()
                field_key = _key(field)
                if field_key not in fields_schema:
                    self.fail(f"kind '{type_name}' has no field '{field}'", f"el tipo '{type_name}' no tiene el campo '{field}'")
                canon_field, expected = fields_schema[field_key]
                self._check_es_grammar(canon_field, whose_gn)
                if field_key in values:
                    self.fail(f"field '{canon_field}' is given twice", f"el campo '{canon_field}' está repetido")
                self._take_es_is(whose_gn[1])
            value = self.expression(allow_unparenthesized_record=False)
            if self.type_of(value) != expected:
                self.fail(f"field '{canon_field}' requires {expected}", f"el campo '{canon_field}' requiere {expected}")
            values[field_key] = value
            ordered.append((canon_field, value))
            if self.token.kind != "and":
                break
            nxt = self.peek().kind
            if not ((self.language == "en" and nxt == "whose") or (self.language == "es" and nxt in _ES_WHOSE_TOKENS)):
                break
            self.i += 1
        missing = set(fields_schema) - set(values)
        if missing:
            missing_name = fields_schema[sorted(missing)[0]][0]
            self.fail(f"instance is missing field '{missing_name}'", f"a la instancia le falta el campo '{missing_name}'")
        return tuple(ordered)

    def _parse_es_owner_after_of(self) -> tuple[str, bool]:
        if self.token.kind == "of_def_ms":
            self.i += 1
            owner = self.name()
            self._check_es_grammar(owner, ("m", "s"))
            return owner, True
        self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo")
        if self.token.kind == "def_ms":
            self.fail(
                "Spanish 'de el' must contract to 'del'",
                "en español 'de el' debe contraerse a 'del'",
            )
        if self.token.kind in _ES_DEF_TOKENS:
            gn = self._take_es_def()
            owner = self.name()
            self._check_es_grammar(owner, gn)
            return owner, True
        owner = self.name()
        return owner, False

    def _parse_es_field_or_workout_or_loop(self, art_gn: tuple[str, str], allow_date: bool = True) -> Expression:
        if allow_date and self.token.kind == "date_type":
            if art_gn != ("f", "s"):
                self.fail("date literals use feminine singular 'la fecha'", "las fechas deben escribirse con 'la fecha'")
            self.i += 1
            tok = self.take("text", "expected an ISO date in quotes", "se esperaba una fecha ISO entre comillas")
            return self._make_date(tok.value)
        target_name = self.name()
        target_key = _key(target_name)
        if self.token.kind not in ("of", "of_def_ms"):
            for loop_kind in reversed(self.loop_kinds):
                if _key(loop_kind) == target_key:
                    self._check_es_grammar(loop_kind, art_gn)
                    return Name(loop_kind)
            self.fail("expected 'of' after the value name", "se esperaba 'de' después del nombre")
        if target_key in self.worked_out:
            canon_work = self.worked_out[target_key]
            self._check_es_grammar(canon_work, art_gn)
            if self.token.kind == "of_def_ms":
                self.i += 1
                argument = self._parse_es_field_or_workout_or_loop(("m", "s"), allow_date=False)
            else:
                self.take("of", "expected 'of'", "se esperaba 'de'")
                if self.token.kind == "def_ms":
                    self.fail("Spanish 'de el' must contract to 'del'", "en español 'de el' debe contraerse a 'del'")
                argument = self.expression(primary_only=True)
            if self.type_of(argument) != "number":
                self.fail("worked-out value requires a number", "el cálculo requiere un número")
            return WorkOut(canon_work, argument)
        owner, had_article = self._parse_es_owner_after_of()
        canon_owner, canon_prop, _ftype, _mut, is_loop = self._resolve_field(owner, target_name)
        self._check_es_grammar(canon_prop, art_gn)
        if is_loop and not had_article:
            gn = self._es_grammar_of(canon_owner)
            expected_phrase = _ES_OF_DEF[gn].strip()
            self.fail(
                f"expected '{expected_phrase} {canon_owner}'",
                f"use '{expected_phrase} {_shown_name(canon_owner, 'es', self.glossary)}' para el elemento del bucle",
            )
        if not is_loop and had_article:
            self.fail(
                "do not use a definite article before a named instance or variable",
                "no use artículo definido antes de un nombre propio o variable",
            )
        return FieldRead(canon_owner, canon_prop)

    def _make_date(self, raw: str) -> DateLiteral:
        if not _DATE_RE.match(raw):
            self.fail("expected a date in YYYY-MM-DD format", "se esperaba una fecha con formato AAAA-MM-DD")
        try:
            _calendar_date.fromisoformat(raw)
        except ValueError:
            self.fail(f"'{raw}' is not a valid calendar date", f"'{raw}' no es una fecha válida del calendario")
        return DateLiteral(raw)

    def _parse_es_target_value(self) -> Expression:
        if self.token.kind == "to_def_ms":
            self.i += 1
            return self.expression(leading_es_el=True)
        self.take("a_prep", "expected 'a' before the value", "se esperaba 'a' antes del valor")
        if self.token.kind == "def_ms":
            self.fail("Spanish 'a el' must contract to 'al'", "en español 'a el' debe contraerse a 'al'")
        return self.expression()

    def expression(
        self,
        minimum=0,
        primary_only=False,
        allow_unparenthesized_record=True,
        leading_es_el=False,
    ) -> Expression:
        self.depth += 1
        try:
            if self.depth > 64:
                self.fail("this calculation exceeds 64 levels of nesting", "el cálculo supera los 64 niveles de anidamiento")
            if leading_es_el:
                left: Expression = self._parse_es_field_or_workout_or_loop(("m", "s"), allow_date=False)
            else:
                token = self.token
                if token.kind == "-":
                    self.i += 1
                    operand = self.expression(primary_only=True, allow_unparenthesized_record=False)
                    if self.type_of(operand) not in ("number", "money"):
                        self.fail("negation requires a number or money", "la negación requiere un número o dinero")
                    self.operation_count += 1
                    if self.operation_count > 256:
                        self.fail("program exceeds the 256-arithmetic-operation limit", "el programa supera el límite de 256 operaciones aritméticas")
                    left = Negate(operand)
                elif token.kind == "integer":
                    self.i += 1
                    left = Integer(int(token.value))
                elif token.kind == "decimal":
                    self.i += 1
                    left = Decimal(token.value)
                elif token.kind == "money":
                    self.i += 1
                    left = Money(int(token.value))
                elif token.kind == "text":
                    self.i += 1
                    left = Text(token.value)
                elif (self.language == "en" and token.kind == "a") or (
                    self.language == "es" and token.kind in _ES_INDEF_TOKENS
                ):
                    if not allow_unparenthesized_record:
                        self.fail(
                            "wrap nested record values in parentheses",
                            "envuelva los valores de registro anidados entre paréntesis",
                        )
                    if self.language == "en":
                        self.i += 1
                        rec_name = self.name()
                    else:
                        art_gn = self._take_es_indef()
                        rec_name = self.name()
                    rec_key = _key(rec_name)
                    if rec_key not in self.records:
                        self.fail(f"record '{rec_name}' is not declared", f"el registro '{rec_name}' no está declarado")
                    canon_rec, rec_fields = self.records[rec_key]
                    if self.language == "es":
                        self._check_es_grammar(canon_rec, art_gn)
                    fields = self._parse_whose_fields(canon_rec, rec_fields)
                    left = RecordValue(canon_rec, fields)
                elif token.kind == "word":
                    value = self.name()
                    key = _key(value)
                    if self.language == "en" and self.token.kind == "'s":
                        self.i += 1
                        prop = self.name()
                        canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(value, prop)
                        left = FieldRead(canon_owner, canon_prop)
                    else:
                        if key in self.names:
                            left = Name(self.names[key])
                        elif key in self.instances:
                            left = Name(self.instances[key][0])
                        else:
                            loop_match = next((k for k in reversed(self.loop_kinds) if _key(k) == key), None)
                            if loop_match is None:
                                self.fail(
                                    f"variable '{value}' is used before it is defined",
                                    f"la variable '{value}' se usa antes de definirse",
                                )
                            left = Name(loop_match)
                elif self.language == "en" and token.kind == "the":
                    self.i += 1
                    if self.token.kind == "date_type":
                        self.i += 1
                        tok = self.take("text", "expected an ISO date in quotes", "se esperaba una fecha ISO entre comillas")
                        left = self._make_date(tok.value)
                    else:
                        head = self.name()
                        head_key = _key(head)
                        if self.token.kind == "'s":
                            self.i += 1
                            prop = self.name()
                            canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(head, prop)
                            left = FieldRead(canon_owner, canon_prop)
                        elif self.token.kind == "of":
                            self.i += 1
                            if head_key in self.worked_out:
                                canon_work = self.worked_out[head_key]
                                argument = self.expression(primary_only=True)
                                if self.type_of(argument) != "number":
                                    self.fail("worked-out value requires a number", "el cálculo requiere un número")
                                left = WorkOut(canon_work, argument)
                            else:
                                if self.token.kind == "the":
                                    self.i += 1
                                owner = self.name()
                                canon_owner, canon_prop, _ft, _mut, _is_loop = self._resolve_field(owner, head)
                                left = FieldRead(canon_owner, canon_prop)
                        else:
                            loop_match = next((k for k in reversed(self.loop_kinds) if _key(k) == head_key), None)
                            if loop_match is None:
                                self.fail("expected 'of' or \"'s\" after 'the <name>'", "se esperaba 'de' después del nombre")
                            left = Name(loop_match)
                elif self.language == "es" and token.kind in _ES_DEF_TOKENS:
                    art_gn = self._take_es_def()
                    left = self._parse_es_field_or_workout_or_loop(art_gn, allow_date=True)
                elif token.kind == "(":
                    self.i += 1
                    left = self.expression(allow_unparenthesized_record=True)
                    self.take(")", "expected ')'", "se esperaba ')'")
                else:
                    self.fail(
                        "write a whole number, a name, or a calculation in parentheses",
                        "escriba un número entero, un nombre o un cálculo entre paréntesis",
                    )
            precedence = {"+": 10, "-": 10, "*": 20, "/": 20}
            while not primary_only:
                operator = self.operator()
                rank = precedence.get(operator, -1)
                if rank < minimum:
                    break
                self.consume_operator(operator)
                right = self.expression(rank + 1, allow_unparenthesized_record=False)
                lt = self.type_of(left)
                rt = self.type_of(right)
                if operator in ("+", "-") and lt == "money" and rt == "money":
                    pass
                elif lt != "number" or rt != "number":
                    self.fail("arithmetic requires numbers", "la aritmética requiere números")
                self.operation_count += 1
                if self.operation_count > 256:
                    self.fail(
                        "program exceeds the 256-arithmetic-operation limit",
                        "el programa supera el límite de 256 operaciones aritméticas",
                    )
                left = Arithmetic(operator, left, right)
            return left
        finally:
            self.depth -= 1

    def _expr_es_number(self, expr: Expression) -> str:
        if isinstance(expr, FieldRead):
            return self._es_grammar_of(expr.property)[1]
        if isinstance(expr, WorkOut):
            return self._es_grammar_of(expr.name)[1]
        if isinstance(expr, Name) and any(_key(k) == _key(expr.value) for k in self.loop_kinds):
            return self._es_grammar_of(expr.value)[1]
        return "s"

    def condition(self) -> Condition:
        left = self._comparison()
        op = None
        while self.token.kind in ("and", "or"):
            current = self.token.kind
            if op is not None and current != op:
                self.fail(
                    "do not mix 'and' with 'or' in one condition",
                    "no mezcle 'y' con 'o' en la misma condición",
                )
            op = current
            self.i += 1
            right = self._comparison()
            left = Logical(current, left, right)
        return left

    def _comparison(self) -> Comparison:
        left = self.expression()
        left_num = self._expr_es_number(left) if self.language == "es" else "s"
        operator = self._parse_comparator(left_num)
        right = self.expression()
        lt = self.type_of(left)
        rt = self.type_of(right)
        if lt != rt:
            self.fail("a comparison requires values of the same type", "una comparación requiere valores del mismo tipo")
        if operator in (">", "<", ">=", "<=") and lt not in ("number", "money", "date"):
            self.fail(
                "ordering comparisons require numbers, money, or dates",
                "las comparaciones de orden requieren números, dinero o fechas",
            )
        return Comparison(operator, left, right)

    def _parse_comparator(self, es_number: str = "s") -> str:
        if self.language == "en":
            self.take("is", "expected a comparison starting with 'is'", "se esperaba una comparación")
            if self.token.kind == "not":
                self.i += 1
                return "!="
            if self.token.kind in ("greater", "more"):
                self.i += 1
                self.take("than", "expected 'than' after 'greater' or 'more'", "se esperaba 'que'")
                return ">"
            if self.token.kind == "less":
                self.i += 1
                self.take("than", "expected 'than' after 'less'", "se esperaba 'que'")
                return "<"
            if self.token.kind == "at":
                self.i += 1
                if self.token.kind == "least":
                    self.i += 1
                    return ">="
                if self.token.kind == "most":
                    self.i += 1
                    return "<="
                self.fail("expected 'least' or 'most' after 'at'", "se esperaba 'menos' o 'máximo'")
            return "=="
        if self.token.kind == "not":
            self.i += 1
            self._take_es_is(es_number)
            return "!="
        self._take_es_is(es_number)
        greater_tok = "greater_p" if es_number == "p" else "greater_s"
        less_tok = "less_p" if es_number == "p" else "less_s"
        if self.token.kind == greater_tok:
            self.i += 1
            self.take("than", "expected 'than'", "se esperaba 'que' después de 'mayor'")
            return ">"
        if self.token.kind == less_tok:
            self.i += 1
            self.take("than", "expected 'than'", "se esperaba 'que' después de 'menor'")
            return "<"
        if self.token.kind in ("greater_s", "greater_p", "less_s", "less_p"):
            self.fail(
                "Spanish comparator does not agree in number",
                "el adjetivo comparativo no concuerda en número con el sujeto",
            )
        if self.token.kind == "to_def_ms" and self.peek().kind == "minus_word":
            self.i += 2
            return ">="
        if self.token.kind == "as_word" and self.peek().kind == "most":
            self.i += 2
            return "<="
        return "=="

    def type_of(self, expression: Expression) -> str:
        if isinstance(expression, (Integer, Decimal, WorkOut)):
            return "number"
        if isinstance(expression, Negate):
            return self.type_of(expression.operand)
        if isinstance(expression, Arithmetic):
            return self.type_of(expression.left)
        if isinstance(expression, Money):
            return "money"
        if isinstance(expression, DateLiteral):
            return "date"
        if isinstance(expression, RecordValue):
            return expression.record
        if isinstance(expression, FieldRead):
            info = self._owner_info(expression.instance)
            if info is None:
                return "unknown"
            fields = self._fields_for_type(info[1]) or {}
            entry = fields.get(_key(expression.property))
            return entry[1] if entry else "unknown"
        if isinstance(expression, Text):
            return "text"
        key = _key(expression.value)
        if key in self.variable_types:
            return self.variable_types[key]
        if key in self.instances:
            return self.instances[key][1]
        for loop_kind in reversed(self.loop_kinds):
            if _key(loop_kind) == key:
                return loop_kind
        return "unknown"

    def declared_type(self) -> str:
        types = {"number_type": "number", "money_type": "money", "text_type": "text", "date_type": "date"}
        if self.token.kind in types:
            result = types[self.token.kind]
            self.i += 1
            return result
        if self.token.kind == "word":
            candidate = _read_name(self.token.value, self.language, self.glossary)
            key = _key(candidate)
            if key in self.kinds:
                self.i += 1
                return self.kinds[key][0]
            if key in self.records:
                self.i += 1
                return self.records[key][0]
        self.fail(
            "expected type 'number', 'money', 'text', 'date', or a declared kind or record",
            "se esperaba el tipo 'número', 'dinero', 'texto', 'fecha' o un tipo o registro declarado",
        )

    def operator(self):
        if self.token.kind in {"+", "-", "*", "/"}:
            return self.token.kind
        if self.token.kind == "minus_word":
            return "-"
        if self.token.kind == "divided" and self.i + 1 < len(self.tokens) and self.tokens[self.i + 1].kind == "by":
            return "/"
        return None

    def consume_operator(self, operator):
        if operator == "/" and self.token.kind == "divided":
            self.i += 2
        else:
            self.i += 1

    def _parse_block(self, header_indent: int, colon_line: int, allow_promises: bool = False):
        if self.token.kind == "end" or self.token.line == colon_line:
            self.fail("expected an indented block on the next line", "se esperaba un bloque con sangría en la siguiente línea")
        if self.token.indent <= header_indent:
            self.fail("expected an indented block", "se esperaba un bloque con sangría")
        block_indent = self.token.indent
        promises = []
        body = []
        saved_names = dict(self.names)
        saved_types = dict(self.variable_types)
        try:
            while self.token.kind != "end":
                if self.token.indent < block_indent:
                    break
                if self.token.indent > block_indent:
                    self.fail("this line is indented further than its block", "sangría inesperada dentro del bloque")
                if allow_promises and not body and self._promise_ahead():
                    promises.append(self._parse_verb_promise())
                    self.take(".", "expected '.' after promise", "se esperaba '.' después de la promesa")
                    continue
                self._count_statement()
                stmt = self.statement(in_block=True)
                body.append(stmt)
                if self.consumed_terminator:
                    continue
                self.take(".", "put a period between instructions", "ponga un punto entre instrucciones")
        finally:
            self.names = saved_names
            self.variable_types = saved_types
        if not body:
            self.fail("expected at least one instruction inside the block", "se esperaba al menos una instrucción dentro del bloque")
        return tuple(promises), tuple(body)

    def _count_statement(self):
        self.statement_count += 1
        if self.statement_count > 256:
            self.fail("please use at most 256 instructions", "use como máximo 256 instrucciones")

    def _promise_ahead(self) -> bool:
        if self.token.kind == "this" and self.peek().kind == "verb":
            return True
        if self.language == "en" and self.token.kind == "on" and self.peek().kind == "success":
            return True
        if self.language == "es" and self.token.kind == "to_def_ms" and self.peek().kind == "have":
            return True
        return False

    def _parse_verb_promise(self) -> VerbPromise:
        if self.token.kind == "this":
            self.i += 1
            self.take("verb", "expected 'verb' after 'this'", "se esperaba 'verbo' después de 'este'")
            if self.token.kind == "never":
                self.i += 1
                self.take("fails", "expected 'fails' after 'never'", "se esperaba 'falla' después de 'nunca'")
                return VerbPromise("never_fails")
            if self.language == "en" and self.token.kind == "produces":
                self.i += 1
                self.take("no", "expected 'no external effects'", "se esperaba 'no produce efectos externos'")
                self.take("external", "expected 'external effects'", "se esperaba 'efectos externos'")
                self.take("effects", "expected 'effects'", "se esperaba 'efectos'")
                return VerbPromise("no_external")
            if self.language == "es" and self.token.kind == "not":
                self.i += 1
                self.take("produces", "expected 'produces'", "se esperaba 'produce' después de 'no'")
                self.take("effects", "expected 'effects'", "se esperaba 'efectos externos'")
                self.take("external", "expected 'external'", "se esperaba 'externos' después de 'efectos'")
                return VerbPromise("no_external")
            if self.language == "en" and self.token.kind == "works":
                self.i += 1
                self.take("only", "expected 'only when'", "se esperaba 'solo funciona cuando'")
                self.take("when", "expected 'when'", "se esperaba 'cuando'")
                return VerbPromise("requires", self.condition())
            if self.language == "es" and self.token.kind == "only":
                self.i += 1
                self.take("works", "expected 'works'", "se esperaba 'funciona' después de 'solo'")
                self.take("when", "expected 'when'", "se esperaba 'cuando'")
                return VerbPromise("requires", self.condition())
            self.fail(
                "unsupported verb promise; use 'never fails', 'produces no external effects', or 'works only when'",
                "promesa de verbo no admitida; use 'nunca falla', 'no produce efectos externos' o 'solo funciona cuando'",
            )
        if self.language == "en":
            self.take("on", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
            self.take("success", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
        else:
            self.take("to_def_ms", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
            self.take("have", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
            self.take("success", "expected 'On success,'", "se esperaba 'Al tener éxito,'")
        self.take(",", "expected ',' after 'On success'", "se esperaba ',' después de 'Al tener éxito'")
        return VerbPromise("ensures", self.condition())

    def _finish_kind_rule(self, kind: str, prop: str, prop_num: str = "s") -> KindRule:
        kind_key = _key(kind)
        if kind_key not in self.kinds:
            self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
        canon_kind, fields = self.kinds[kind_key]
        prop_key = _key(prop)
        if prop_key not in fields:
            self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'")
        canon_prop, expected = fields[prop_key]
        if self.language == "en":
            self.take("is", "expected 'is never'", "se esperaba 'nunca es'")
            self.take("never", "expected 'never'", "se esperaba 'nunca'")
            if self.token.kind == "less":
                self.i += 1
                self.take("than", "expected 'than' after 'less'", "se esperaba 'que' después de 'menor'")
                relation = "at_least"
            elif self.token.kind in ("greater", "more"):
                self.i += 1
                self.take("than", "expected 'than' after 'more'", "se esperaba 'que' después de 'mayor'")
                relation = "at_most"
            else:
                self.fail("expected 'less than' or 'more than' after 'never'", "se esperaba 'menor que' o 'mayor que'")
        else:
            self.take("never", "expected 'is never'", "se esperaba 'nunca es'")
            self._take_es_is(prop_num)
            less_tok = "less_p" if prop_num == "p" else "less_s"
            greater_tok = "greater_p" if prop_num == "p" else "greater_s"
            if self.token.kind == less_tok:
                self.i += 1
                self.take("than", "expected 'than' after 'less'", "se esperaba 'que' después de 'menor'")
                relation = "at_least"
            elif self.token.kind == greater_tok:
                self.i += 1
                self.take("than", "expected 'than' after 'more'", "se esperaba 'que' después de 'mayor'")
                relation = "at_most"
            else:
                self.fail(
                    "expected 'less than' or 'more than' after 'never'",
                    "se esperaba 'menor que'/'menores que' o 'mayor que'/'mayores que' acorde al número",
                )
        bound = self.expression()
        if not _is_constant_expr(bound):
            self.fail(
                "kind rule bound must be a constant value",
                "el límite de una regla de tipo debe ser un valor constante",
            )
        if expected not in ("number", "money", "date") or self.type_of(bound) != expected:
            self.fail(f"kind rule bound must be {expected}", f"el límite de la regla debe ser {expected}")
        return KindRule(canon_kind, canon_prop, relation, bound)

    def _parse_kind_rule_es(self) -> KindRule:
        prop_gn = self._take_es_def()
        prop = self.name()
        self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo")
        kind_gn = self._take_es_indef()
        kind = self.name()
        kind_key = _key(kind)
        if kind_key not in self.kinds:
            self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
        canon_kind, fields = self.kinds[kind_key]
        self._check_es_grammar(canon_kind, kind_gn)
        prop_key = _key(prop)
        if prop_key not in fields:
            self.fail(f"kind '{canon_kind}' has no field '{prop}'", f"el tipo '{canon_kind}' no tiene el campo '{prop}'")
        canon_prop = fields[prop_key][0]
        self._check_es_grammar(canon_prop, prop_gn)
        return self._finish_kind_rule(canon_kind, canon_prop, prop_gn[1])

    def _parse_verb_roles(self) -> tuple[VerbRole, ...]:
        roles: list[VerbRole] = []
        used_preps: set[str] = set()
        used_names: set[str] = set()
        prep_map = _ROLE_PREPS_EN if self.language == "en" else _ROLE_PREPS_ES
        while True:
            prep: str | None = None
            if roles:
                if self.token.kind not in prep_map:
                    break
                prep = prep_map[self.token.kind]
                if prep in used_preps:
                    self.fail(
                        f"role preposition '{prep}' is used twice in the same verb",
                        f"la preposición de rol '{_ROLE_PREP_WORDS['es'][prep]}' está repetida en el mismo verbo",
                    )
                used_preps.add(prep)
                self.i += 1
            if self.language == "en":
                self.take("a", "expected 'a' or 'an' before the parameter", "se esperaba 'un' o 'una' antes del parámetro")
                param = self.name()
            else:
                param_gn = self._take_es_indef()
                param = self.name()
                self._register_es_grammar(param, param_gn)
            param_key = _key(param)
            if param_key in self.names or param_key in used_names or param_key in self.worked_out or param_key in self.kind_plurals:
                self.fail(f"parameter '{param}' is already defined", f"el parámetro '{param}' ya está definido")
            self.take("(", "expected a parameter type", "se esperaba un tipo de parámetro")
            param_type = self.declared_type()
            self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
            used_names.add(param_key)
            roles.append(VerbRole(prep, param, param_type))
        return tuple(roles)

    def _ensure_line_start(self, start_token: _Token):
        if start_token.column != start_token.indent:
            self.fail(
                "a sentence that opens a block starts on its own line",
                "las instrucciones con bloque deben comenzar en su propia línea",
            )

    def statement(self, in_block: bool = False) -> Statement:
        self.consumed_terminator = False
        start_tok = self.token
        header_indent = start_tok.indent

        if self.language == "en" and self.token.kind == "the":
            if in_block:
                self.fail("kind rules belong at the top level", "las reglas de tipo pertenecen al nivel superior")
            self.i += 1
            prop = self.name()
            self.take("of", "expected 'of' after field name", "se esperaba 'de' después del campo")
            self.take("a", "expected 'a' before kind name", "se esperaba 'un' o 'una' antes del tipo")
            kind = self.name()
            return self._finish_kind_rule(kind, prop)

        if self.language == "es" and self.token.kind in _ES_DEF_TOKENS:
            if in_block:
                self.fail("kind rules belong at the top level", "las reglas de tipo pertenecen al nivel superior")
            return self._parse_kind_rule_es()

        if (self.language == "en" and self.token.kind == "a") or (
            self.language == "es" and self.token.kind in _ES_INDEF_TOKENS
        ):
            if in_block:
                self.fail(
                    "kind and record declarations belong at the top level",
                    "las declaraciones de tipos y registros pertenecen al nivel superior",
                )
            if self.language == "en" and self.peek(2).kind == "'s":
                self.i += 1
                kind = self.name()
                self.take("'s", "expected \"'s\" after kind name", "se esperaba posesión")
                prop = self.name()
                return self._finish_kind_rule(kind, prop)
            if self.language == "en":
                self.i += 1
                name = self.name()
                noun_gn = ("m", "s")
            else:
                noun_gn = self._take_es_indef()
                name = self.name()
                self._register_es_grammar(name, noun_gn)
            self._check_top_name_free(name)
            is_kind = self.token.kind == ("is" if self.language == "en" else ("is_p" if noun_gn[1] == "p" else "is_s"))
            has_kind = self.token.kind == ("has" if self.language == "en" else ("has_p" if noun_gn[1] == "p" else "has_s"))
            if is_kind:
                self.i += 1
                if self.language == "en":
                    self.take("a", "expected 'a kind of thing' or 'a record with'", "se esperaba 'un tipo de cosa' o 'un registro con'")
                else:
                    self.take("indef_ms", "expected 'a'", "se esperaba 'un' antes de 'tipo' o 'registro'")
                if self.token.kind == "record":
                    self.i += 1
                    self.take("with", "expected 'with' after 'record'", "se esperaba 'con' después de 'registro'")
                    properties = self._parse_property_list()
                    self.records[_key(name)] = (name, {_key(item.name): (item.name, item.type_name) for item in properties})
                    self._register_type_plural(name)
                    self.all_fields.update(_key(item.name) for item in properties)
                    return RecordDecl(name, properties)
                self.take("kind", "expected 'kind of thing'", "se esperaba 'tipo de cosa'")
                self.take("of", "expected 'of thing'", "se esperaba 'de cosa'")
                self.take("thing", "expected 'thing'", "se esperaba 'cosa'")
                properties = ()
            elif has_kind:
                self.i += 1
                properties = self._parse_property_list()
            else:
                self.fail(
                    "expected 'is a kind of thing', 'is a record with', or 'has a typed field'",
                    "se esperaba 'es un tipo de cosa', 'es un registro con' o 'tiene un campo tipado' acorde al número",
                )
            self.kinds[_key(name)] = (name, {_key(item.name): (item.name, item.type_name) for item in properties})
            self._register_type_plural(name)
            self.all_fields.update(_key(item.name) for item in properties)
            return KindDecl(name, properties)

        if self.token.kind == "there":
            if in_block:
                self.fail("named instances belong at the top level", "las instancias con nombre pertenecen al nivel superior")
            self.i += 1
            if self.language == "en":
                self.take("is", "expected 'There is'", "se esperaba 'Hay'")
                self.take("a", "expected an instance kind", "se esperaba el tipo de instancia")
                kind = self.name()
                kind_key = _key(kind)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
                canon_kind, kind_fields = self.kinds[kind_key]
                self.take("called", "expected 'called' and an instance name", "se esperaba 'llamado' y un nombre")
            else:
                kind_gn = self._take_es_indef()
                kind = self.name()
                kind_key = _key(kind)
                if kind_key not in self.kinds:
                    self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
                canon_kind, kind_fields = self.kinds[kind_key]
                self._check_es_grammar(canon_kind, kind_gn)
                called_gn = self._take_es_called()
                if called_gn != kind_gn:
                    self.fail(
                        "Spanish 'llamado/llamada' must agree with the kind's gender and number",
                        f"se esperaba '{_ES_CALLED[kind_gn]}' para concordar con '{_shown_name(canon_kind, 'es', self.glossary)}'",
                    )
            instance = self.name()
            self._check_top_name_free(instance)
            fields = self._parse_whose_fields(canon_kind, kind_fields)
            self.instances[_key(instance)] = (instance, canon_kind)
            return InstanceDecl(canon_kind, instance, fields)

        if self.token.kind == "for" or (self.language == "es" and self.token.kind == "to" and self.peek().kind == "each"):
            self._ensure_line_start(start_tok)
            self.i += 1
            self.take("each", "expected 'each' after 'For'", "se esperaba 'cada' después de 'Para'")
            kind = self.name()
            kind_key = _key(kind)
            if kind_key not in self.kinds:
                self.fail(f"kind '{kind}' is not declared", f"el tipo '{kind}' no está declarado")
            canon_kind = self.kinds[kind_key][0]
            if self.language == "es" and self._es_grammar_of(canon_kind)[1] == "p":
                self.fail(
                    "Spanish 'Para cada' requires a singular kind",
                    "en español 'Para cada' requiere un tipo en singular",
                )
            if any(_key(active) == kind_key for active in self.loop_kinds) or kind_key in self.names:
                self.fail(
                    f"there is already a '{canon_kind}' in scope here",
                    f"ya hay un '{_shown_name(canon_kind, 'es', self.glossary)}' en este ámbito",
                )
            colon = self.take(":", "expected ':' after 'For each <kind>'", "se esperaba ':' después de 'Para cada <tipo>'")
            self.loop_kinds.append(canon_kind)
            try:
                _, body = self._parse_block(header_indent, colon.line)
            finally:
                self.loop_kinds.pop()
            self.consumed_terminator = True
            return ForEach(canon_kind, body)

        if self.token.kind == "if":
            self._ensure_line_start(start_tok)
            self.i += 1
            cond = self.condition()
            colon = self.take(":", "expected ':' after condition", "se esperaba ':' después de la condición")
            _, then_body = self._parse_block(header_indent, colon.line)
            else_body: tuple[Statement, ...] = ()
            if self.language == "en" and self.token.kind == "otherwise" and self.token.indent == header_indent:
                self.i += 1
                else_colon = self.take(":", "expected ':' after 'Otherwise'", "se esperaba ':' después de 'Si no'")
                _, else_body = self._parse_block(header_indent, else_colon.line)
            elif self.language == "es" and self.token.kind == "if" and self.peek().kind == "not" and self.token.indent == header_indent:
                self.i += 2
                else_colon = self.take(":", "expected ':' after 'Otherwise'", "se esperaba ':' después de 'Si no'")
                _, else_body = self._parse_block(header_indent, else_colon.line)
            self.consumed_terminator = True
            return IfStmt(cond, then_body, else_body)

        if self.token.kind == "to":
            if in_block:
                self.fail("verb declarations belong at the top level", "las declaraciones de verbos pertenecen al nivel superior")
            self._ensure_line_start(start_tok)
            self.i += 1
            if self.token.kind in {"work", "calculate"}:
                self.i += 1
                if self.language == "en":
                    self.take("out", "expected 'work out'", "se esperaba 'calcular'")
                    if self.token.kind == "the":
                        self.i += 1
                    name = self.name()
                else:
                    work_gn = self._take_es_def()
                    name = self.name()
                    self._register_es_grammar(name, work_gn)
                self._check_top_name_free(name)
                if _key(name) in self.all_fields:
                    self.fail(
                        f"calculated value '{name}' cannot share a name with a field",
                        f"el cálculo '{name}' no puede compartir nombre con un campo",
                    )
                self.take("(", "expected '(number)' after the calculated name", "se esperaba '(número)' después del nombre del cálculo")
                if self.declared_type() != "number":
                    self.fail("a calculated value must return a number", "un cálculo debe devolver un número")
                self.take(")", "expected ')' after the result type", "se esperaba ')' después del tipo del resultado")
                self.take("of", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
                if self.language == "en":
                    self.take("a", "expected 'of a' before the parameter", "se esperaba 'de un' antes del parámetro")
                    parameter = self.name()
                else:
                    param_gn = self._take_es_indef()
                    parameter = self.name()
                    self._register_es_grammar(parameter, param_gn)
                self.take("(", "expected '(number)' after the parameter", "se esperaba '(número)' después del parámetro")
                if self.declared_type() != "number":
                    self.fail("a calculated value requires a number parameter", "el cálculo requiere un parámetro numérico")
                self.take(")", "expected ')' after the parameter type", "se esperaba ')' después del tipo del parámetro")
                colon = self.take(":", "expected ':' before the answer", "se esperaba ':' antes de la respuesta")
                if self.token.line != colon.line and self.token.indent <= header_indent:
                    self.fail("expected an indented answer line", "se esperaba la respuesta con sangría")
                if self.language == "en":
                    self.take("the", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("answer", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("is", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                else:
                    self.take("def_fs", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("answer", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                    self.take("is_s", "expected 'The answer is'", "se esperaba 'La respuesta es'")
                key = _key(parameter)
                if key in self.names:
                    self.fail(f"parameter '{parameter}' is already defined", f"el parámetro '{parameter}' ya está definido")
                self.names[key] = parameter
                self.variable_types[key] = "number"
                try:
                    answer = self.expression()
                    if self.type_of(answer) != "number":
                        self.fail("the answer must be numeric", "la respuesta debe ser numérica")
                finally:
                    self.names.pop(key, None)
                    self.variable_types.pop(key, None)
                self.take(".", "expected '.' after the answer", "se esperaba '.' después de la respuesta")
                self.worked_out[_key(name)] = name
                self.consumed_terminator = True
                return WorkOutDecl(name, parameter, answer)
            name = self.name()
            if _key(name) in self.verbs:
                self.fail(f"verb '{name}' is already defined", f"el verbo '{name}' ya está definido")
            roles = self._parse_verb_roles()
            colon = self.take(":", "expected ':' before the verb body", "se esperaba ':' antes del cuerpo del verbo")
            if self.token.line == colon.line:
                if len(roles) != 1:
                    self.fail("expected an indented block on the next line", "se esperaba un bloque con sangría en la siguiente línea")
                role = roles[0]
                key = _key(role.name)
                self.take("say", "a typed verb body must say its parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
                self.names[key] = role.name
                self.variable_types[key] = role.type_name
                try:
                    body_expr = self.expression()
                finally:
                    self.names.pop(key, None)
                    self.variable_types.pop(key, None)
                if not isinstance(body_expr, Name) or _key(body_expr.value) != key:
                    self.fail("a typed verb body must say its actual parameter", "el cuerpo de un verbo tipado debe decir su parámetro")
                self.take(".", "expected '.' after the verb body", "se esperaba '.' después del cuerpo del verbo")
                self.verbs[_key(name)] = (name, roles)
                self.consumed_terminator = True
                return VerbDecl(name, roles, (), (Say(Name(role.name)),))
            for role in roles:
                rkey = _key(role.name)
                self.names[rkey] = role.name
                self.variable_types[rkey] = role.type_name
            try:
                promises, body = self._parse_block(header_indent, colon.line, allow_promises=True)
            finally:
                for role in roles:
                    rkey = _key(role.name)
                    self.names.pop(rkey, None)
                    self.variable_types.pop(rkey, None)
            self.verbs[_key(name)] = (name, roles)
            self.consumed_terminator = True
            return VerbDecl(name, roles, promises, body)

        if self.token.kind == "let":
            self.i += 1
            name = self.name()
            key = _key(name)
            if key in self.names:
                self.fail(f"variable '{name}' is already defined", f"la variable '{name}' ya está definida")
            if key in self.kinds or key in self.records or key in self.kind_plurals or key in self.instances or key in self.worked_out:
                self.fail(f"'{name}' already names a kind, record, instance, or calculation", f"'{name}' ya nombra un tipo, registro, instancia o cálculo")
            self.take("(", "expected a value type after the variable name", "se esperaba un tipo después del nombre")
            value_type = self.declared_type()
            self.take(")", "expected ')' after the type", "se esperaba ')' después del tipo")
            if self.language == "es":
                self.take("be", "expected 'igual a'", "se esperaba 'igual a'")
                value = self._parse_es_target_value()
            else:
                self.take("be", "expected 'be'", "se esperaba 'igual a'")
                value = self.expression()
            if self.type_of(value) != value_type:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
            self.names[key] = name
            self.variable_types[key] = value_type
            return Let(name, value, value_type)

        if self.token.kind == "set":
            self.i += 1
            if self.language == "en":
                if self.token.kind == "the":
                    self.i += 1
                    first = self.name()
                    if self.token.kind == "'s":
                        self.i += 1
                        return self._finish_set_field(first, self.name())
                    self.take("of", "expected 'of' or \"'s\" in field assignment", "se esperaba 'de'")
                    if self.token.kind == "the":
                        self.i += 1
                    return self._finish_set_field(self.name(), first)
                if self.token.kind == "word" and self.peek().kind == "'s":
                    owner = self.name()
                    self.i += 1
                    return self._finish_set_field(owner, self.name())
                var_name = self.name()
                key = _key(var_name)
                if key not in self.names:
                    self.fail(f"variable '{var_name}' is used before it is defined", f"la variable '{var_name}' se usa antes de definirse")
                self.take("to", "expected 'to' before the new value", "se esperaba 'a' antes del nuevo valor")
                value = self.expression()
                if self.type_of(value) != self.variable_types[key]:
                    self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
                return SetVar(self.names[key], value)
            if self.token.kind in _ES_DEF_TOKENS:
                prop_gn = self._take_es_def()
                prop = self.name()
                owner, had_article = self._parse_es_owner_after_of()
                canon_owner, canon_prop, expected, mutable, is_loop = self._resolve_field(owner, prop)
                self._check_es_grammar(canon_prop, prop_gn)
                if is_loop and not had_article:
                    gn = self._es_grammar_of(canon_owner)
                    expected_phrase = _ES_OF_DEF[gn].strip()
                    self.fail(
                        f"expected '{expected_phrase} {canon_owner}'",
                        f"use '{expected_phrase} {_shown_name(canon_owner, 'es', self.glossary)}' para el elemento del bucle",
                    )
                if not is_loop and had_article:
                    self.fail(
                        "do not use a definite article before a named instance or variable",
                        "no use artículo definido antes de un nombre propio o variable",
                    )
                if not mutable:
                    self.fail(
                        f"record '{canon_owner}' is immutable and its fields cannot be changed",
                        f"el registro '{canon_owner}' es inmutable y sus campos no pueden cambiarse",
                    )
                value = self._parse_es_target_value()
                if self.type_of(value) != expected:
                    self.fail(f"field '{canon_prop}' requires {expected}", f"el campo '{canon_prop}' requiere {expected}")
                return SetField(canon_owner, canon_prop, value)
            var_name = self.name()
            key = _key(var_name)
            if key not in self.names:
                self.fail(f"variable '{var_name}' is used before it is defined", f"la variable '{var_name}' se usa antes de definirse")
            value = self._parse_es_target_value()
            if self.type_of(value) != self.variable_types[key]:
                self.fail("the value does not match the declared type", "el valor no coincide con el tipo declarado")
            return SetVar(self.names[key], value)

        if self.token.kind == "say":
            self.i += 1
            return Say(self.expression())

        if self.token.kind == "in":
            if self.loop_kinds:
                self.fail(
                    "'In every case' cannot appear inside a 'For each' loop",
                    "'En todos los casos' no puede aparecer dentro de un bucle 'Para cada'",
                )
            self.i += 1
            self.take("every", "expected 'every case'", "se esperaba 'todos los casos'")
            if self.language == "es":
                self.take("def_mp", "expected 'todos los casos'", "se esperaba 'todos los casos'")
            self.take("case", "expected 'every case'", "se esperaba 'todos los casos'")
            self.take(",", "expected ',' after 'every case'", "se esperaba ',' después de 'todos los casos'")
            left = self.expression()
            if self.language == "en":
                self.take("is", "expected 'is'", "se esperaba 'es'")
            else:
                self._take_es_is(self._expr_es_number(left))
            right = self.expression()
            if self.type_of(left) != self.type_of(right):
                self.fail("an assertion compares values of the same type", "una afirmación compara valores del mismo tipo")
            return AssertEqual(left, right)

        if self.token.kind == "word" and _key(_read_name(self.token.value, self.language, self.glossary)) in self.verbs:
            raw_name = self.name()
            canon_verb, roles = self.verbs[_key(raw_name)]
            prep_map = _ROLE_PREPS_EN if self.language == "en" else _ROLE_PREPS_ES
            args = []
            for index, role in enumerate(roles):
                prep = None
                if index > 0:
                    expected_word = _ROLE_PREP_WORDS[self.language][role.preposition]
                    if self.token.kind not in prep_map or prep_map[self.token.kind] != role.preposition:
                        self.fail(
                            f"expected '{expected_word}' before the next argument of '{canon_verb}'",
                            f"se esperaba '{expected_word}' antes del siguiente argumento de '{_shown_name(canon_verb, 'es', self.glossary)}'",
                        )
                    prep = role.preposition
                    self.i += 1
                arg = self.expression()
                if self.type_of(arg) != role.type_name:
                    self.fail(
                        f"verb '{canon_verb}' received an argument of the wrong type",
                        f"el verbo '{_shown_name(canon_verb, 'es', self.glossary)}' recibió un argumento de tipo incorrecto",
                    )
                args.append((prep, arg))
            return VerbCall(canon_verb, tuple(args))

        self.fail(
            "expected Let, Say, or an assertion; a declared verb call must name a declared verb",
            "se esperaba Sea, Diga o una afirmación; una llamada debe nombrar un verbo declarado",
        )


def parse_with_offsets(source: str, language: str = "en", glossary=None) -> tuple[Program, tuple[int, ...]]:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    parser = _Parser(source, language, glossary)
    statements = []
    offsets = []
    while parser.token.kind != "end":
        if parser.token.indent != 0:
            parser.fail("this line should not be indented", "sangría inesperada en el nivel superior")
        parser._count_statement()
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


_OPERATOR_WORDS = {
    "en": {"+": "plus", "-": "minus", "*": "times", "/": "divided by"},
    "es": {"+": "más", "-": "menos", "*": "por", "/": "entre"},
}
_OPERATOR_SYMBOLS = {"+": "+", "-": "-", "*": "*", "/": "/"}


def _validate_logical(cond: Condition, outer_op: str | None = None):
    if isinstance(cond, Logical):
        if cond.operator not in ("and", "or"):
            raise ValueError(f"unsupported logical operator: {cond.operator}")
        if outer_op is not None and cond.operator != outer_op:
            raise ValueError("cannot mix 'and' and 'or' in one condition")
        if isinstance(cond.right, Logical):
            raise ValueError("Logical conditions must be left-associated")
        _validate_logical(cond.left, cond.operator)


def _render_type(type_name: str, language: str, glossary: dict) -> str:
    if language == "en":
        return {"number": "number", "money": "money", "text": "text", "date": "date"}.get(
            type_name, _shown_name(type_name, language, glossary)
        )
    return {"number": "número", "money": "dinero", "text": "texto", "date": "fecha"}.get(
        type_name, _shown_name(type_name, language, glossary)
    )


def _expr_es_number_for_render(expr: Expression, glossary: dict, loop_kinds: frozenset) -> str:
    if isinstance(expr, FieldRead):
        return _require_es_grammar(expr.property, glossary)[1]
    if isinstance(expr, WorkOut):
        return _require_es_grammar(expr.name, glossary)[1]
    if isinstance(expr, Name) and _key(expr.value) in loop_kinds:
        return _require_es_grammar(expr.value, glossary)[1]
    return "s"


def _es_attach_a(rendered_val: str) -> str:
    if rendered_val.startswith("el "):
        return "al " + rendered_val[3:]
    return "a " + rendered_val


def _render_expression(
    expr: Expression,
    operators: dict[str, str],
    parent: int = 0,
    language: str = "en",
    glossary: dict | None = None,
    native: bool = False,
    loop_kinds: frozenset = frozenset(),
) -> str:
    glossary = glossary or {}
    show = (lambda v: v) if native else (lambda v: _shown_name(v, language, glossary))
    if isinstance(expr, Integer):
        return str(expr.value)
    if isinstance(expr, Decimal):
        return expr.value
    if isinstance(expr, Money):
        return f"${expr.value // 100}.{expr.value % 100:02d}"
    if isinstance(expr, DateLiteral):
        if language == "en" or native:
            return f'the date "{expr.value}"'
        return f'la fecha "{expr.value}"'
    if isinstance(expr, Negate):
        inner = _render_expression(expr.operand, operators, 0, language, glossary, native, loop_kinds)
        if isinstance(expr.operand, (Integer, Decimal, Money, Name)) and not (
            isinstance(expr.operand, Name) and _key(expr.operand.value) in loop_kinds
        ):
            return f"-{inner}"
        return f"-({inner})"
    if isinstance(expr, FieldRead):
        if language == "en" or native:
            owner_shown = show(expr.instance)
            owner = f"the {owner_shown}" if _key(expr.instance) in loop_kinds else owner_shown
            return f"{owner}'s {show(expr.property)}"
        prop_gn = _require_es_grammar(expr.property, glossary)
        prop_art = _ES_DEF[prop_gn]
        owner_shown = show(expr.instance)
        if _key(expr.instance) in loop_kinds:
            owner_gn = _require_es_grammar(expr.instance, glossary)
            return f"{prop_art} {show(expr.property)} {_ES_OF_DEF[owner_gn]}{owner_shown}"
        return f"{prop_art} {show(expr.property)} de {owner_shown}"
    if isinstance(expr, RecordValue):
        rname = show(expr.record)
        rendered_fields = []
        for field_key, field_val in expr.fields:
            val_text = _render_expression(field_val, operators, 0, language, glossary, native, loop_kinds)
            if isinstance(field_val, RecordValue):
                val_text = f"({val_text})"
            if language == "en" or native:
                rendered_fields.append(f"whose {show(field_key)} is {val_text}")
            else:
                fgn = _require_es_grammar(field_key, glossary)
                verb = "son" if fgn[1] == "p" else "es"
                rendered_fields.append(f"{_ES_WHOSE[fgn]} {show(field_key)} {verb} {val_text}")
        if language == "en" or native:
            return f"{_en_article(rname)} {rname} " + " and ".join(rendered_fields)
        rgn = _require_es_grammar(expr.record, glossary)
        return f"{_ES_INDEF[rgn]} {rname} " + " y ".join(rendered_fields)
    if isinstance(expr, Text):
        if native:
            return '"' + expr.value.replace('"', '""').replace("{", "{{").replace("}", "}}") + '"'
        return json.dumps(expr.value, ensure_ascii=False)
    if isinstance(expr, Name):
        owner = show(expr.value)
        if _key(expr.value) in loop_kinds:
            if language == "en" or native:
                return f"the {owner}"
            gn = _require_es_grammar(expr.value, glossary)
            return f"{_ES_DEF[gn]} {owner}"
        return owner
    if isinstance(expr, WorkOut):
        argument = _render_expression(expr.argument, operators, 0, language, glossary, native, loop_kinds)
        if isinstance(expr.argument, (Arithmetic, Negate, FieldRead, WorkOut)):
            argument = f"({argument})"
        if language == "en" or native:
            return f"the {show(expr.name)} of {argument}"
        wgn = _require_es_grammar(expr.name, glossary)
        return f"{_ES_DEF[wgn]} {show(expr.name)} de {argument}"
    precedence = 10 if expr.operator in "+-" else 20
    left_text = _render_expression(expr.left, operators, precedence, language, glossary, native, loop_kinds)
    right_text = _render_expression(expr.right, operators, precedence + 1, language, glossary, native, loop_kinds)
    if native and isinstance(expr.right, Negate) and expr.operator == "-":
        right_text = f"({right_text})"
    result = f"{left_text} {operators[expr.operator]} {right_text}"
    return f"({result})" if precedence < parent else result


def _render_condition(
    cond: Condition,
    language: str,
    glossary: dict,
    native: bool = False,
    loop_kinds: frozenset = frozenset(),
) -> str:
    _validate_logical(cond)
    if isinstance(cond, Logical):
        joiner = ("and" if cond.operator == "and" else "or") if (language == "en" or native) else ("y" if cond.operator == "and" else "o")
        return (
            f"{_render_condition(cond.left, language, glossary, native, loop_kinds)} "
            f"{joiner} "
            f"{_render_condition(cond.right, language, glossary, native, loop_kinds)}"
        )
    operators = _OPERATOR_SYMBOLS if native else _OPERATOR_WORDS[language]
    left = _render_expression(cond.left, operators, 0, language, glossary, native, loop_kinds)
    right = _render_expression(cond.right, operators, 0, language, glossary, native, loop_kinds)
    if language == "en" or native:
        ops_en = {"==": "is", "!=": "is not", ">": "is greater than", "<": "is less than", ">=": "is at least", "<=": "is at most"}
        return f"{left} {ops_en[cond.operator]} {right}"
    num = _expr_es_number_for_render(cond.left, glossary, loop_kinds)
    if num == "p":
        ops_es = {"==": "son", "!=": "no son", ">": "son mayores que", "<": "son menores que", ">=": "son al menos", "<=": "son como máximo"}
    else:
        ops_es = {"==": "es", "!=": "no es", ">": "es mayor que", "<": "es menor que", ">=": "es al menos", "<=": "es como máximo"}
    return f"{left} {ops_es[cond.operator]} {right}"


def _render_promise(
    promise: VerbPromise,
    language: str,
    glossary: dict,
    native: bool = False,
    loop_kinds: frozenset = frozenset(),
) -> str:
    if promise.kind == "never_fails":
        return "This verb never fails." if (language == "en" or native) else "Este verbo nunca falla."
    if promise.kind == "no_external":
        return "This verb produces no external effects." if (language == "en" or native) else "Este verbo no produce efectos externos."
    if promise.kind == "requires":
        cond = _render_condition(promise.condition, language, glossary, native, loop_kinds)
        return f"This verb works only when {cond}." if (language == "en" or native) else f"Este verbo solo funciona cuando {cond}."
    if promise.kind == "ensures":
        cond = _render_condition(promise.condition, language, glossary, native, loop_kinds)
        return f"On success, {cond}." if (language == "en" or native) else f"Al tener éxito, {cond}."
    raise TypeError(f"unsupported promise: {promise.kind}")


def _render_props(properties: tuple[Property, ...], language: str, glossary: dict, native: bool = False) -> str:
    show = (lambda v: v) if native else (lambda v: _shown_name(v, language, glossary))
    props = []
    for prop in properties:
        shown = show(prop.name)
        if language == "en" or native:
            tname = prop.type_name if native else _render_type(prop.type_name, "en", glossary)
            props.append(f"{_en_article(shown)} {shown} ({tname})")
        else:
            pgn = _require_es_grammar(prop.name, glossary)
            tname = _render_type(prop.type_name, "es", glossary)
            props.append(f"{_ES_INDEF[pgn]} {shown} ({tname})")
    return (" and " if (language == "en" or native) else " y ").join(props)


def _render_roles(roles: tuple[VerbRole, ...], language: str, glossary: dict, native: bool = False) -> str:
    show = (lambda v: v) if native else (lambda v: _shown_name(v, language, glossary))
    parts = []
    for index, role in enumerate(roles):
        shown = show(role.name)
        if language == "en" or native:
            tname = role.type_name if native else _render_type(role.type_name, "en", glossary)
            piece = f"{_en_article(shown)} {shown} ({tname})"
            if index > 0:
                piece = f"{_ROLE_PREP_WORDS['en'][role.preposition]} {piece}"
        else:
            rgn = _require_es_grammar(role.name, glossary)
            tname = _render_type(role.type_name, "es", glossary)
            piece = f"{_ES_INDEF[rgn]} {shown} ({tname})"
            if index > 0:
                piece = f"{_ROLE_PREP_WORDS['es'][role.preposition]} {piece}"
        parts.append(piece)
    return " ".join(parts)


def _emit_statement(
    statement: Statement,
    language: str,
    glossary: dict,
    indent: int = 0,
    native: bool = False,
    loop_kinds: frozenset = frozenset(),
) -> list[str]:
    pad = " " * indent
    operators = _OPERATOR_SYMBOLS if native else _OPERATOR_WORDS[language]
    show = (lambda v: v) if native else (lambda v: _shown_name(v, language, glossary))
    expr_str = lambda e: _render_expression(e, operators, 0, language, glossary, native, loop_kinds)

    if isinstance(statement, Let):
        shown_type = statement.type_name if native else _render_type(statement.type_name, language, glossary)
        rendered_val = expr_str(statement.value)
        if native:
            return [f"{pad}Let the {statement.name} ({shown_type}) be {rendered_val}."]
        if language == "en":
            return [f"{pad}Let {show(statement.name)} ({shown_type}) be {rendered_val}."]
        return [f"{pad}Sea {show(statement.name)} ({shown_type}) igual {_es_attach_a(rendered_val)}."]
    if isinstance(statement, SetVar):
        rendered_val = expr_str(statement.value)
        if native:
            return [f"{pad}Set the {statement.name} to {rendered_val}."]
        if language == "en":
            return [f"{pad}Set {show(statement.name)} to {rendered_val}."]
        return [f"{pad}Fije {show(statement.name)} {_es_attach_a(rendered_val)}."]
    if isinstance(statement, SetField):
        rendered_val = expr_str(statement.value)
        if language == "en" or native:
            owner_shown = show(statement.instance)
            owner = f"the {owner_shown}" if _key(statement.instance) in loop_kinds else owner_shown
            return [f"{pad}Set {owner}'s {show(statement.property)} to {rendered_val}."]
        prop_gn = _require_es_grammar(statement.property, glossary)
        owner_shown = show(statement.instance)
        if _key(statement.instance) in loop_kinds:
            owner_gn = _require_es_grammar(statement.instance, glossary)
            target = f"{_ES_DEF[prop_gn]} {show(statement.property)} {_ES_OF_DEF[owner_gn]}{owner_shown}"
        else:
            target = f"{_ES_DEF[prop_gn]} {show(statement.property)} de {owner_shown}"
        return [f"{pad}Fije {target} {_es_attach_a(rendered_val)}."]
    if isinstance(statement, Say):
        verb = "Say" if (language == "en" or native) else "Diga"
        return [f"{pad}{verb} {expr_str(statement.value)}."]
    if isinstance(statement, AssertEqual):
        if language == "en" or native:
            return [f"{pad}In every case, {expr_str(statement.left)} is {expr_str(statement.right)}."]
        verb = "son" if _expr_es_number_for_render(statement.left, glossary, loop_kinds) == "p" else "es"
        return [f"{pad}En todos los casos, {expr_str(statement.left)} {verb} {expr_str(statement.right)}."]
    if isinstance(statement, KindDecl):
        shown = show(statement.name)
        if language == "en" or native:
            art = _en_article(shown, capitalized=True)
            if statement.properties:
                return [f"{pad}{art} {shown} has {_render_props(statement.properties, 'en', glossary, native)}."]
            return [f"{pad}{art} {shown} is a kind of thing."]
        kgn = _require_es_grammar(statement.name, glossary)
        art = _cap_first(_ES_INDEF[kgn])
        if statement.properties:
            verb = "tienen" if kgn[1] == "p" else "tiene"
            return [f"{pad}{art} {shown} {verb} {_render_props(statement.properties, 'es', glossary)}."]
        verb = "son" if kgn[1] == "p" else "es"
        return [f"{pad}{art} {shown} {verb} un tipo de cosa."]
    if isinstance(statement, RecordDecl):
        shown = show(statement.name)
        if language == "en" or native:
            art = _en_article(shown, capitalized=True)
            return [f"{pad}{art} {shown} is a record with {_render_props(statement.properties, 'en', glossary, native)}."]
        rgn = _require_es_grammar(statement.name, glossary)
        art = _cap_first(_ES_INDEF[rgn])
        verb = "son" if rgn[1] == "p" else "es"
        return [f"{pad}{art} {shown} {verb} un registro con {_render_props(statement.properties, 'es', glossary)}."]
    if isinstance(statement, InstanceDecl):
        kshown = show(statement.kind)
        ishown = show(statement.name)
        rendered_fields = []
        for fkey, fval in statement.fields:
            val_text = expr_str(fval)
            if isinstance(fval, RecordValue):
                val_text = f"({val_text})"
            if language == "en" or native:
                rendered_fields.append(f"whose {show(fkey)} is {val_text}")
            else:
                fgn = _require_es_grammar(fkey, glossary)
                verb = "son" if fgn[1] == "p" else "es"
                rendered_fields.append(f"{_ES_WHOSE[fgn]} {show(fkey)} {verb} {val_text}")
        if language == "en" or native:
            suffix = " " + " and ".join(rendered_fields) if rendered_fields else ""
            return [f"{pad}There is {_en_article(kshown)} {kshown} called {ishown}{suffix}."]
        kgn = _require_es_grammar(statement.kind, glossary)
        suffix = " " + " y ".join(rendered_fields) if rendered_fields else ""
        return [f"{pad}Hay {_ES_INDEF[kgn]} {kshown} {_ES_CALLED[kgn]} {ishown}{suffix}."]
    if isinstance(statement, KindRule):
        bound = expr_str(statement.bound)
        kshown = show(statement.kind)
        pshown = show(statement.property)
        if language == "en" or native:
            art = _en_article(kshown, capitalized=True)
            rel = "less than" if statement.relation == "at_least" else "more than"
            return [f"{pad}{art} {kshown}'s {pshown} is never {rel} {bound}."]
        pgn = _require_es_grammar(statement.property, glossary)
        kgn = _require_es_grammar(statement.kind, glossary)
        if pgn[1] == "p":
            verb = "son"
            rel = "menores que" if statement.relation == "at_least" else "mayores que"
        else:
            verb = "es"
            rel = "menor que" if statement.relation == "at_least" else "mayor que"
        return [f"{pad}{_cap_first(_ES_DEF[pgn])} {pshown} de {_ES_INDEF[kgn]} {kshown} nunca {verb} {rel} {bound}."]
    if isinstance(statement, IfStmt):
        cond = _render_condition(statement.condition, language, glossary, native, loop_kinds)
        out = [f"{pad}{'If' if (language == 'en' or native) else 'Si'} {cond}:"]
        for inner in statement.then_body:
            out.extend(_emit_statement(inner, language, glossary, indent + 2, native, loop_kinds))
        if statement.else_body:
            out.append(f"{pad}{'Otherwise:' if (language == 'en' or native) else 'Si no:'}")
            for inner in statement.else_body:
                out.extend(_emit_statement(inner, language, glossary, indent + 2, native, loop_kinds))
        return out
    if isinstance(statement, ForEach):
        inner_loops = loop_kinds | {_key(statement.kind)}
        head = f"For each {show(statement.kind)}:" if (language == "en" or native) else f"Para cada {show(statement.kind)}:"
        out = [pad + head]
        for inner in statement.body:
            out.extend(_emit_statement(inner, language, glossary, indent + 2, native, inner_loops))
        return out
    if isinstance(statement, VerbDecl):
        if not statement.roles or not statement.body:
            raise ValueError("VerbDecl requires at least one role and at least one body statement")
        roles_str = _render_roles(statement.roles, language, glossary, native)
        lead = "To" if (language == "en" or native) else "Para"
        out = [f"{pad}{lead} {show(statement.name)} {roles_str}:"]
        for promise in statement.promises:
            out.append(" " * (indent + 2) + _render_promise(promise, language, glossary, native, loop_kinds))
        for inner in statement.body:
            out.extend(_emit_statement(inner, language, glossary, indent + 2, native, loop_kinds))
        return out
    if isinstance(statement, VerbCall):
        if not statement.arguments:
            raise ValueError("VerbCall requires at least one argument")
        verb_text = _cap_first(show(statement.name))
        parts = [verb_text]
        for index, (prep, arg) in enumerate(statement.arguments):
            if index > 0:
                if prep not in _ROLE_PREP_WORDS["en"]:
                    raise ValueError(f"unsupported role preposition: {prep}")
                parts.append(_ROLE_PREP_WORDS["en" if (language == "en" or native) else "es"][prep])
            parts.append(expr_str(arg))
        return [f"{pad}{' '.join(parts)}."]
    if isinstance(statement, WorkOutDecl):
        ans = expr_str(statement.answer)
        if language == "en" or native:
            p = show(statement.parameter)
            return [
                f"{pad}To work out the {show(statement.name)} (number) of {_en_article(p)} {p} (number):",
                f"{pad}  The answer is {ans}.",
            ]
        wgn = _require_es_grammar(statement.name, glossary)
        pgn = _require_es_grammar(statement.parameter, glossary)
        return [
            f"{pad}Para calcular {_ES_DEF[wgn]} {show(statement.name)} (número) de {_ES_INDEF[pgn]} {show(statement.parameter)} (número):",
            f"{pad}  La respuesta es {ans}.",
        ]
    raise TypeError(f"unsupported statement: {type(statement).__name__}")


def _emit_program(program: Program, language: str, glossary: dict, native: bool) -> str:
    lines = []
    for statement in program.statements:
        lines.extend(_emit_statement(statement, language, glossary, 0, native))
    return "\n".join(lines) + ("\n" if lines else "")


def render(program: Program, language: str = "en", glossary=None) -> str:
    if language not in _WORDS:
        raise ValueError("language must be 'en' or 'es'")
    normalized = _validate_glossary(glossary)
    return _emit_program(program, language, normalized, native=False)


def lower(program: Program) -> str:
    return _emit_program(program, "en", {}, native=True)


def compile_controlled(source: str, language: str = "en", glossary=None):
    return compile_source(lower(parse(source, language, glossary)))


def prove_controlled(source: str, language: str = "en", glossary=None):
    return prove_source(lower(parse(source, language, glossary)))
