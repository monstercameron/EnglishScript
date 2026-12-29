"""Shared lexer helpers, source mapping, glossary handling, and errors."""
from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Mapping

from .._source_map import SourceMap, SourceSpan
from ..compiler import KEYWORDS


LANGUAGE_HEADERS = {
    "es": "Este programa está escrito en español.",
    "en": "This program is written in controlled English.",
}

CHAPTER_HEADERS = {
    "es": "Este capítulo está escrito en español.",
    "en": "This chapter is written in controlled English.",
}

_HEADER_LOOKUP = {
    **{header.casefold(): code for code, header in LANGUAGE_HEADERS.items()},
    **{header.casefold(): code for code, header in CHAPTER_HEADERS.items()},
}


class ControlledLanguageError(ValueError):
    def __init__(
        self,
        language: str,
        position: int,
        message: str,
        *,
        line: int | None = None,
        column: int | None = None,
        width: int = 1,
        hint: str = "",
        teach_key: str = "sentence_form",
    ):
        self.language = language
        self.position = position
        self.message = message
        self.line = line
        self.column = column
        self.width = max(1, width)
        self.hint = hint
        self.teach_key = teach_key
        lead = "Error en el carácter" if language == "es" else "Controlled-language error at character"
        super().__init__(f"{lead} {position + 1}: {message}")


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    position: int
    line: int = 1
    indent: int = 0
    column: int = 0
    width: int = 1
    raw: str = ""


@dataclass(frozen=True)
class ParseResult:
    program: object
    offsets: tuple[int, ...]
    spans: dict[int, SourceSpan]
    language: str
    had_header: bool
    learned_grammar: dict[str, tuple[str, str]]
    exports: dict | None = None
    tokens: tuple[Token, ...] = ()


@dataclass(frozen=True)
class LoweredProgram:
    source: str
    source_map: LanguageSourceMap
    program: object
    language: str
    offsets: tuple[int, ...]
    had_header: bool
    learned_grammar: dict[str, tuple[str, str]]


class LanguageSourceMap(SourceMap):
    """Exact character map from canonical English back to original source lines and columns."""

    def __init__(self, text: str, original: str, positions: tuple[SourceSpan | None, ...], language: str = "en"):
        super().__init__(text, original, positions)
        self.language = language

    def locate(self, offset: int, width: int = 1):
        if offset < 0 or offset > len(self.text):
            return None
        if width <= 0 or offset == len(self.text):
            if offset < len(self.positions):
                origin = self.positions[offset]
                return SourceSpan(origin.line, origin.column, 0, origin.synthetic) if origin else None
            if offset:
                origin = self.positions[offset - 1]
                return SourceSpan(origin.line, origin.column + origin.width, 0, origin.synthetic) if origin else None
            return SourceSpan(1, 0, 0)
        end = min(len(self.positions), offset + width)
        there = [k for k in range(offset, end) if self.positions[k] is not None]
        selected = [self.positions[k] for k in there if not self.text[k].isspace()] \
            or [self.positions[k] for k in there]
        if not selected:
            return None
        first = selected[0]
        same_line = [origin for origin in selected if origin.line == first.line]
        start_col = min(origin.column for origin in same_line)
        end_col = max(origin.column + origin.width for origin in same_line)
        return SourceSpan(first.line, start_col, max(1, end_col - start_col), True)

    def locate_whole(self, offset: int, width: int = 1):
        """The author's words for exactly this run, or None when they stand for more of the sentence than it."""
        found = self.locate(offset, width)
        if found is None or width <= 0:
            return None
        end = offset + width
        first = self.text.rfind("\n", 0, offset) + 1
        last = self.text.find("\n", offset)
        last = len(self.text) if last < 0 else last
        article = re.search(r"\b(?:the|an?) +\Z", self.text[first:offset], re.IGNORECASE)
        spared = first + article.start() if article else offset
        for k in (*range(first, spared), *range(end, last)):
            origin = self.positions[k]
            if origin is not None and not self.text[k].isspace() and origin.line == found.line \
                    and found.column <= origin.column \
                    and origin.column + origin.width <= found.column + found.width:
                return None
        return found


class MappedEmitter:
    """Builds canonical English text alongside an exact LanguageSourceMap."""

    def __init__(self, original: str, language: str, tokens: tuple[Token, ...] = (), glossary=None):
        self.original = original
        self.language = language
        self.tokens = tokens
        self.glossary = glossary
        self._chunks: list[tuple[str, SourceSpan | None]] = []

    def write(self, text: str, span: SourceSpan | None = None):
        if text:
            self._chunks.append((text, span))

    def newline(self, span: SourceSpan | None = None):
        self.write("\n", span)

    def build(self) -> tuple[str, LanguageSourceMap]:
        from .places import settle

        text = "".join(chunk for chunk, _span in self._chunks)
        positions = settle(self._chunks, self.tokens, self.language, self.glossary)
        return text, LanguageSourceMap(text, self.original, tuple(positions), self.language)


def detect_language(source: str) -> str | None:
    if not isinstance(source, str):
        return None
    for raw_line in source.splitlines():
        stripped = strip_line_comment(raw_line).strip()
        if not stripped:
            continue
        return _HEADER_LOOKUP.get(stripped.casefold())
    return None


def strip_line_comment(line: str) -> str:
    in_quotes = False
    escaped = False
    for index, ch in enumerate(line):
        if in_quotes:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_quotes = False
        else:
            if ch == '"':
                in_quotes = True
            elif ch == "#":
                return line[:index]
    return line


def line_column(source: str, offset: int) -> tuple[int, int]:
    offset = min(max(offset, 0), len(source))
    line = source.count("\n", 0, offset) + 1
    start = source.rfind("\n", 0, offset) + 1
    return line, offset - start


def key_of(value: str) -> str:
    return value.casefold()


def cap_first(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


def en_article(word: str, capitalized: bool = False) -> str:
    art = "an" if word[:1].casefold() in "aeiouáéíóú" else "a"
    return art.capitalize() if capitalized else art


def span_for_tokens(start_tok: Token, end_tok: Token | None = None) -> SourceSpan:
    if end_tok is None or end_tok.line != start_tok.line:
        return SourceSpan(start_tok.line, start_tok.column, max(1, start_tok.width), True)
    end_col = max(start_tok.column + start_tok.width, end_tok.column + end_tok.width)
    return SourceSpan(start_tok.line, start_tok.column, max(1, end_col - start_tok.column), True)


WORDS = {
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
        "always": "always", "yes": "yes_lit", "repeat": "repeat", "while": "while",
        "try": "try", "fail": "fail", "because": "because",
        "add": "add", "remove": "remove", "stop": "stop", "skip": "skip",
        "can": "can", "now": "now", "whenever": "whenever", "becomes": "becomes",
        "use": "use", "chapter": "chapter", "shares": "shares", "its": "its",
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
        "siempre": "always", "sí": "yes_lit", "repita": "repeat", "mientras": "while",
        "intente": "try", "falle": "fail", "porque": "because",
        "agregue": "add", "quite": "remove", "deténgase": "stop", "salte": "skip",
        "deje": "leave_word", "está": "in_loc_s", "están": "in_loc_p",
        "ahora": "now", "use": "use",
    },
}

RESERVED = {word.casefold() for word in KEYWORDS}
RESERVED.update(word for table in WORDS.values() for word in table)

ES_DEF_TOKENS = {"def_ms": ("m", "s"), "def_fs": ("f", "s"), "def_mp": ("m", "p"), "def_fp": ("f", "p")}
ES_INDEF_TOKENS = {"indef_ms": ("m", "s"), "indef_fs": ("f", "s"), "indef_mp": ("m", "p"), "indef_fp": ("f", "p")}
ES_WHOSE_TOKENS = {"whose_ms": ("m", "s"), "whose_fs": ("f", "s"), "whose_mp": ("m", "p"), "whose_fp": ("f", "p")}
ES_CALLED_TOKENS = {"called_ms": ("m", "s"), "called_fs": ("f", "s"), "called_mp": ("m", "p"), "called_fp": ("f", "p")}

ES_DEF = {("m", "s"): "el", ("f", "s"): "la", ("m", "p"): "los", ("f", "p"): "las"}
ES_INDEF = {("m", "s"): "un", ("f", "s"): "una", ("m", "p"): "unos", ("f", "p"): "unas"}
ES_WHOSE = {("m", "s"): "cuyo", ("f", "s"): "cuya", ("m", "p"): "cuyos", ("f", "p"): "cuyas"}
ES_CALLED = {("m", "s"): "llamado", ("f", "s"): "llamada", ("m", "p"): "llamados", ("f", "p"): "llamadas"}
ES_OF_DEF = {("m", "s"): "del ", ("f", "s"): "de la ", ("m", "p"): "de los ", ("f", "p"): "de las "}

ES_BUILTIN_NOUNS = {
    "producto": ("m", "s"),
    "precio": ("m", "s"),
    "valor": ("m", "s"),
    "total": ("m", "s"),
    "doble": ("m", "s"),
}

ROLE_PREPS_EN = {"from": "from", "to": "to", "with": "with", "for": "for", "of": "of"}
ROLE_PREPS_ES = {"from": "from", "to_role": "to", "with": "with", "to": "for", "of": "of"}
ROLE_PREP_WORDS = {
    "en": {"from": "from", "to": "to", "with": "with", "for": "for", "of": "of"},
    "es": {"from": "desde", "to": "hacia", "with": "con", "for": "para", "of": "de"},
}


def es_pluralize(word: str) -> str:
    low = word.casefold()
    if not low:
        return word
    if low.endswith("z"):
        return word[:-1] + "ces"
    if low[-1] in "aeiouáéíóú":
        return word + "s"
    if low.endswith(("s", "x")):
        return word
    return word + "es"


def es_adj_form(base: str, gender: str, number: str) -> str:
    if not base:
        return base
    low = base.casefold()
    stem = base
    if gender == "f" and low.endswith("o"):
        stem = base[:-1] + "a"
    elif gender == "m" and low.endswith("a") and len(base) > 3:
        stem = base
    if number == "p":
        return es_pluralize(stem)
    return stem


def es_adj_forms(base: str) -> set[str]:
    return {
        es_adj_form(base, g, n).casefold()
        for g in ("m", "f")
        for n in ("s", "p")
    } | {base.casefold()}


def validate_glossary(glossary) -> dict:
    if glossary is None:
        return {}
    if not isinstance(glossary, Mapping):
        raise TypeError("glossary must map canonical names to language forms")
    normalized = {}
    canonical_names = set()
    for canonical, forms in glossary.items():
        if not isinstance(canonical, str) or not canonical.isalpha() or canonical.casefold() in RESERVED:
            raise ValueError("glossary keys must be non-reserved names")
        if canonical.casefold() in canonical_names:
            raise ValueError("glossary canonical names must be unique ignoring case")
        canonical_names.add(canonical.casefold())
        if not isinstance(forms, Mapping) or set(forms) - {"en", "es", "gender", "number", "plural"}:
            raise ValueError("glossary forms must map 'en', 'es', 'gender', 'number', and/or 'plural'")
        normalized_forms = {}
        for locale in ("en", "es"):
            if locale in forms:
                form = forms[locale]
                if not isinstance(form, str) or not form.isalpha() or form.casefold() in RESERVED:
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
        if "plural" in forms:
            plural = forms["plural"]
            if not isinstance(plural, str) or not plural.isalpha() or plural.casefold() in RESERVED:
                raise ValueError("glossary plural must be a non-reserved name")
            normalized_forms["plural"] = plural
        normalized[canonical] = normalized_forms
    for locale in ("en", "es"):
        displayed = set()
        for canonical, forms in normalized.items():
            key = forms.get(locale, canonical).casefold()
            if key in displayed:
                raise ValueError("glossary forms and fallback names must be unique within a language")
            displayed.add(key)
    return normalized


def read_name(value: str, language: str, glossary: dict) -> str:
    for canonical, forms in glossary.items():
        if forms.get(language, canonical).casefold() == value.casefold():
            return canonical
    return value


def shown_name(value: str, language: str, glossary: dict) -> str:
    return glossary.get(value, {}).get(language, value)


def glossary_es_grammar(canonical: str, glossary: dict, learned: dict | None = None) -> tuple[str, str] | None:
    if learned:
        found = learned.get(key_of(canonical))
        if found is not None:
            return found
    entry = glossary.get(canonical)
    if entry is None:
        for key, forms in glossary.items():
            if key_of(key) == key_of(canonical):
                entry = forms
                break
    if entry and "gender" in entry:
        return entry["gender"], entry.get("number", "s")
    shown = shown_name(canonical, "es", glossary)
    builtin = ES_BUILTIN_NOUNS.get(key_of(shown))
    if builtin is not None:
        return builtin
    if len(shown) == 1 and shown.isalpha():
        return ("m", "s")
    return None


def require_es_grammar(canonical: str, glossary: dict, learned: dict | None = None) -> tuple[str, str]:
    found = glossary_es_grammar(canonical, glossary, learned)
    if found is not None:
        return found
    shown = shown_name(canonical, "es", glossary)
    raise ControlledLanguageError(
        "es",
        0,
        f"se desconoce el género gramatical de '{shown}'; declárelo en el glosario con 'gender' ('m' o 'f')",
        line=1,
        column=0,
        teach_key="article",
    )


def grammar_label_es(gn: tuple[str, str]) -> str:
    gender = "masculino" if gn[0] == "m" else "femenino"
    number = "singular" if gn[1] == "s" else "plural"
    return f"{gender} {number}"


def lex_source(
    source: str,
    language: str,
    *,
    max_chars: int = 65536,
    max_tokens: int = 16384,
    base_line: int = 1,
    base_column: int = 0,
    base_offset: int = 0,
) -> tuple[list[Token], bool]:
    if not isinstance(source, str):
        raise TypeError("source must be text")
    if len(source) > max_chars:
        raise ControlledLanguageError(
            language,
            base_offset + max_chars,
            f"program exceeds the {max_chars}-character limit"
            if language == "en"
            else f"el programa supera el límite de {max_chars} caracteres",
            line=base_line,
            column=0,
            teach_key="sentence_form",
        )
    tokens: list[Token] = []
    i = 0
    line = base_line
    line_start = 0
    line_indent: int | None = None
    had_header = False
    header_checked = base_offset > 0

    while i < len(source):
        if not header_checked:
            line_end = source.find("\n", i)
            if line_end == -1:
                line_end = len(source)
            raw_line = source[i:line_end]
            stripped = strip_line_comment(raw_line).strip()
            if not stripped:
                i = line_end + (1 if line_end < len(source) else 0)
                line += 1
                line_start = i
                line_indent = None
                continue
            header_checked = True
            detected = _HEADER_LOOKUP.get(stripped.casefold())
            if detected is not None:
                if detected != language:
                    col = i - line_start
                    raise ControlledLanguageError(
                        language,
                        base_offset + i,
                        f"language header declares '{detected}', not '{language}'"
                        if language == "en"
                        else f"la primera línea declara el idioma '{detected}', no '{language}'",
                        line=line,
                        column=col,
                        width=len(stripped),
                        teach_key="sentence_form",
                    )
                had_header = True
                i = line_end + (1 if line_end < len(source) else 0)
                line += 1
                line_start = i
                line_indent = None
                continue

        if len(tokens) >= max_tokens:
            ln, col = line_column(source, i)
            raise ControlledLanguageError(
                language,
                base_offset + i,
                f"program exceeds the {max_tokens}-token limit"
                if language == "en"
                else f"el programa supera el límite de {max_tokens} tokens",
                line=base_line + ln - 1,
                column=col,
                teach_key="sentence_form",
            )
        char = source[i]
        if char == "\n":
            i += 1
            line += 1
            line_start = i
            line_indent = None
            continue
        if char == "\t" and line_indent is None:
            col = (i - line_start) + (base_column if line == base_line else 0)
            raise ControlledLanguageError(
                language,
                base_offset + i,
                "indent with spaces, not tabs" if language == "en" else "use espacios para la sangría, no tabulaciones",
                line=line,
                column=col,
                teach_key="tabs",
            )
        if char.isspace():
            i += 1
            continue
        if char == "#":
            end_of_line = source.find("\n", i)
            i = len(source) if end_of_line == -1 else end_of_line
            continue
        col = (i - line_start) + (base_column if line == base_line else 0)
        if line_indent is None:
            line_indent = i - line_start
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
                        base_offset + start,
                        "decimal literal exceeds the 128-digit limit"
                        if language == "en"
                        else "el decimal supera el límite de 128 dígitos",
                        line=line,
                        column=col,
                        width=len(raw),
                        teach_key="number_form",
                    )
                tokens.append(Token("decimal", raw, base_offset + start, line, line_indent, col, len(raw), raw))
            else:
                raw = source[start:i]
                if len(raw) > 128:
                    raise ControlledLanguageError(
                        language,
                        base_offset + start,
                        "integer literal exceeds the 128-digit limit"
                        if language == "en"
                        else "el entero supera el límite de 128 dígitos",
                        line=line,
                        column=col,
                        width=len(raw),
                        teach_key="number_form",
                    )
                tokens.append(Token("integer", raw, base_offset + start, line, line_indent, col, len(raw), raw))
            continue
        if char == '"':
            start = i
            try:
                value, length = json.JSONDecoder().raw_decode(source[i:])
            except json.JSONDecodeError:
                raise ControlledLanguageError(
                    language,
                    base_offset + start,
                    "invalid quoted text" if language == "en" else "texto entre comillas no válido",
                    line=line,
                    column=col,
                    teach_key="quotes",
                ) from None
            if not isinstance(value, str):
                raise ControlledLanguageError(
                    language,
                    base_offset + start,
                    "expected quoted text" if language == "en" else "se esperaba texto entre comillas",
                    line=line,
                    column=col,
                    teach_key="quotes",
                )
            if any(ch in value for ch in "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029\x00“”"):
                raise ControlledLanguageError(
                    language,
                    base_offset + start,
                    "quoted text cannot contain a newline or line separators, curly double quotes, or NUL"
                    if language == "en"
                    else "el texto entre comillas no puede contener separadores de línea, comillas curvas ni NUL",
                    line=line,
                    column=col,
                    width=length,
                    teach_key="quotes",
                )
            raw = source[start:start + length]
            i += length
            tokens.append(Token("text", value, base_offset + start, line, line_indent, col, length, raw))
            continue
        if language == "en" and source[i:i + 2] in ("'s", "’s"):
            after = i + 2
            if after == len(source) or not (source[after].isalpha() or source[after] == "_"):
                tokens.append(Token("'s", "'s", base_offset + i, line, line_indent, col, 2, source[i:i + 2]))
                i += 2
                continue
        if char.isalpha() or char == "_":
            start = i
            i += 1
            while i < len(source) and (source[i].isalpha() or source[i] == "_"):
                i += 1
            value = source[start:i]
            canonical = WORDS[language].get(value.casefold())
            tokens.append(Token("word" if canonical is None else canonical, value, base_offset + start, line, line_indent, col, len(value), value))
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
                    base_offset + start,
                    "expected a dollar amount with up to two decimal places"
                    if language == "en"
                    else "se esperaba una cantidad en dólares con hasta dos decimales",
                    line=line,
                    column=col,
                    teach_key="number_form",
                )
            if len(whole) > 18:
                raise ControlledLanguageError(
                    language,
                    base_offset + start,
                    "money amount exceeds the 18-digit limit"
                    if language == "en"
                    else "la cantidad de dinero supera el límite de 18 dígitos",
                    line=line,
                    column=col,
                    width=i - start,
                    teach_key="number_form",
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
                        base_offset + fraction_start + 2,
                        "money amounts support at most two decimal places"
                        if language == "en"
                        else "las cantidades de dinero admiten como máximo dos decimales",
                        line=line,
                        column=col + (fraction_start + 2 - start),
                        teach_key="number_form",
                    )
            cents = int(whole) * 100 + int((fraction + "00")[:2])
            raw = source[start:i]
            tokens.append(Token("money", str(cents), base_offset + start, line, line_indent, col, len(raw), raw))
            continue
        if char in "+-*/().,:":
            tokens.append(Token(char, char, base_offset + i, line, line_indent, col, 1, char))
            i += 1
            continue
        raise ControlledLanguageError(
            language,
            base_offset + i,
            "carácter no permitido" if language == "es" else "character is not allowed",
            line=line,
            column=col,
            teach_key="semicolon" if char == ";" else "marks",
        )
    tokens.append(Token("end", "", base_offset + len(source), line + 1, 0, 0, 1, ""))
    return tokens, had_header
