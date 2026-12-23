"""Localized diagnostics and exact source-map remapping for multilingual programs."""
from __future__ import annotations

from copy import copy
from dataclasses import dataclass
import re

from ..lexer import EnglishError, Line
from .base import ControlledLanguageError, line_column


@dataclass(frozen=True)
class ControlledDiagnostic:
    language: str
    line: int | None
    column: int | None
    width: int
    message: str
    hint: str


class ControlledDiagnosticError(ValueError):
    def __init__(self, diagnostic: ControlledDiagnostic, original_error=None):
        self.diagnostic = diagnostic
        self.original_error = original_error
        self.line = diagnostic.line
        self.column = diagnostic.column
        self.width = diagnostic.width
        self.message = diagnostic.message
        self.hint = diagnostic.hint
        super().__init__(format_diagnostic(diagnostic))


def format_diagnostic(diagnostic: ControlledDiagnostic) -> str:
    if diagnostic.language == "es":
        where = "" if diagnostic.line is None else f"Línea {diagnostic.line}, columna {(diagnostic.column or 0) + 1}: "
    else:
        where = "" if diagnostic.line is None else f"Line {diagnostic.line}, column {(diagnostic.column or 0) + 1}: "
    return where + diagnostic.message + (" " + diagnostic.hint if diagnostic.hint else "")


SPANISH_KEY_DIAGNOSTICS: dict[str, tuple[str, str]] = {
    "unknown_variable": (
        "Este nombre se usa antes de presentarlo.",
        "Preséntalo con una oración que empiece por «Sea» antes de usarlo.",
    ),
    "types": (
        "Este valor no corresponde al tipo indicado.",
        "Comprueba que el valor y el tipo sean compatibles.",
    ),
    "sentence_form": (
        "Esta oración no sigue una forma admitida.",
        "Reescríbela con uno de los modelos de la guía del lenguaje.",
    ),
    "period": (
        "Falta el punto final de una oración.",
        "Añade un punto al final de la oración.",
    ),
    "colon": (
        "Una oración que abre un bloque termina con dos puntos (:).",
        "Añade dos puntos al final y sangra el bloque debajo.",
    ),
    "indent": (
        "Las líneas de este bloque no están alineadas.",
        "Indenta todas las líneas del bloque con la misma cantidad de espacios.",
    ),
    "tabs": (
        "Esta línea usa tabulaciones para la sangría.",
        "Usa espacios en lugar de tabulaciones.",
    ),
    "article": (
        "Aquí el nombre necesita un artículo.",
        "Añade «un», «una», «el» o «la» antes del nombre.",
    ),
    "reserved": (
        "Este nombre ya es una palabra reservada del lenguaje.",
        "Elige otro nombre.",
    ),
    "unknown": (
        "Este nombre se usa antes de presentarlo.",
        "Presenta el nombre antes de usarlo.",
    ),
    "unknown_kind": (
        "Este tipo se usa antes de describirlo.",
        "Describe el tipo antes de usarlo.",
    ),
    "unknown_property": (
        "Esta cosa no tiene esa propiedad.",
        "Revisa las propiedades declaradas para su tipo.",
    ),
    "unknown_verb": (
        "Este verbo se usa antes de definirlo.",
        "Define el verbo con «Para ...:» antes de llamarlo.",
    ),
    "taken": (
        "Este nombre ya tiene otro significado en este punto.",
        "Elige un nombre distinto.",
    ),
    "top_level": (
        "Las definiciones van en el nivel superior, no dentro de un bloque.",
        "Mueve esta definición fuera del bloque.",
    ),
    "empty_block": (
        "Este bloque no tiene ninguna instrucción.",
        "Añade al menos una instrucción con sangría debajo.",
    ),
    "otherwise": (
        "«Si no:» debe ir justo después de un bloque «Si:», con la misma sangría.",
        "Alinea «Si no:» con su «Si».",
    ),
    "try": (
        "Un bloque «Intente:» debe ir seguido de «Si eso falla:» con la misma sangría.",
        "Añade «Si eso falla:» justo debajo de «Intente:».",
    ),
    "division_by_zero": (
        "No se puede dividir entre cero.",
        "Comprueba que el divisor no sea cero antes de dividir.",
    ),
    "broken_rule": (
        "Este cambio rompería una regla declarada.",
        "Ajusta el valor o protege el cambio con «Intente:».",
    ),
    "missing_item": (
        "No existe un elemento en esa posición de la lista.",
        "Comprueba la cantidad de elementos antes de cambiar esa posición.",
    ),
    "bad_count": (
        "La cantidad de repeticiones debe ser un número entero no negativo.",
        "Usa un número entero mayor o igual que cero.",
    ),
    "promise_effects": (
        "Este verbo promete no producir efectos externos, pero realiza una acción externa.",
        "Quita la acción externa o elimina la promesa de no producir efectos externos.",
    ),
    "promise_changes": (
        "Este verbo promete no cambiar el estado, pero modifica un valor guardado.",
        "Quita el cambio o elimina esa promesa.",
    ),
    "promise_precondition": (
        "No se puede garantizar que se cumpla la condición previa del verbo o cálculo aquí.",
        "Comprueba la condición con «Si» antes de usarlo.",
    ),
    "promise_postcondition": (
        "No se cumple la promesa al terminar este verbo o cálculo.",
        "Revisa los pasos para que la condición se cumpla en todos los caminos.",
    ),
    "promise_never_fails": (
        "Este verbo promete no fallar nunca, pero puede fallar aquí.",
        "Maneja el posible fallo o quita la promesa «Este verbo nunca falla.».",
    ),
    "promise_rule": (
        "Este cambio puede romper una regla del tipo.",
        "Asegura con una condición previa que el valor respete la regla.",
    ),
    "workout_pure": (
        "Un cálculo no puede cambiar el mundo ni decir texto.",
        "Usa solo variables locales y «La respuesta es ...» dentro de «Para calcular».",
    ),
    "workout_return": (
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Asegúrate de que cada rama termine con «La respuesta es ...».",
    ),
}

ENGLISH_KEY_DIAGNOSTICS: dict[str, tuple[str, str]] = {
    "unknown_variable": (
        "This name is used before it is introduced.",
        "Introduce it with a 'Let' sentence before using it.",
    ),
    "types": (
        "This value does not fit the stated type.",
        "Check that the value and the type use the same kind of data.",
    ),
    "sentence_form": (
        "This sentence does not follow a supported form.",
        "Rewrite it using one of the forms shown in the language examples.",
    ),
    "period": (
        "A sentence is missing its ending period.",
        "Add a period at the end of the sentence.",
    ),
    "indent": (
        "The lines in this block do not line up.",
        "Indent the block's lines by the same number of spaces.",
    ),
    "article": (
        "A name needs an article here.",
        "Add 'a', 'an', or 'the' before the name.",
    ),
    "reserved": (
        "This name is already a word in the language.",
        "Choose a different name.",
    ),
    "unknown": (
        "This name is used before it is introduced.",
        "Introduce the name before using it.",
    ),
    "unknown_kind": (
        "This kind is used before it is described.",
        "Describe the kind before using it.",
    ),
}

_SPANISH_MESSAGE_PATTERNS: tuple[tuple[re.Pattern, str, str], ...] = (
    (
        re.compile(r"can't divide by zero", re.I),
        "No se puede dividir entre cero.",
        "Comprueba que el divisor no sea cero o protege el cálculo con «Intente:».",
    ),
    (
        re.compile(r"would break a rule", re.I),
        "Este cambio rompería una regla declarada.",
        "Asegura que el nuevo valor cumpla la regla o usa «Intente:».",
    ),
    (
        re.compile(r"There is no item .+ of", re.I),
        "No existe un elemento en esa posición de la lista.",
        "Comprueba la cantidad de elementos antes de modificar la lista.",
    ),
    (
        re.compile(r"can't repeat something .+ times", re.I),
        "La cantidad de repeticiones debe ser un número entero no negativo.",
        "Usa un número entero mayor o igual que 0 en «Repita».",
    ),
    (
        re.compile(r"produces no external effects|external effect", re.I),
        "Este verbo promete no producir efectos externos, pero produce uno.",
        "Elimina la acción externa o quita la promesa «Este verbo no produce efectos externos.».",
    ),
    (
        re.compile(r"never fails", re.I),
        "Este verbo promete no fallar nunca, pero aquí puede fallar.",
        "Evita el posible fallo o quita «Este verbo nunca falla.».",
    ),
    (
        re.compile(r"doesn't hold in every case|does not hold in every case", re.I),
        "Esta promesa no se cumple en todos los casos.",
        "",
    ),
    (
        re.compile(r"works only when", re.I),
        "No se ha demostrado que se cumpla la condición previa requerida aquí.",
        "Comprueba la condición con «Si» antes de usar el verbo o el cálculo.",
    ),
    (
        re.compile(r"gives no answer|reaches no answer|every path.*answer", re.I),
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Añade «La respuesta es ...» en todos los caminos.",
    ),
    (
        re.compile(r"working out.*cannot|cannot.*inside.*work out|changes nothing", re.I),
        "Un cálculo no puede cambiar cosas externas ni decir texto.",
        "Mantén los cambios de estado y «Diga» fuera de «Para calcular».",
    ),
    (
        re.compile(r"not every path|ends without an answer", re.I),
        "No todos los caminos de este cálculo devuelven una respuesta.",
        "Añade «La respuesta es ...» al final.",
    ),
)

_ENGLISH_ONLY_WARNING_KEYS = frozenset({"a_an", "some_plural", "capital", "is_are"})


def lookup_spanish_message(key: str | None, english_message: str) -> tuple[str, str] | None:
    if key and key in SPANISH_KEY_DIAGNOSTICS:
        return SPANISH_KEY_DIAGNOSTICS[key]
    for pattern, msg, hint in _SPANISH_MESSAGE_PATTERNS:
        if pattern.search(english_message or ""):
            return msg, hint
    return None


def frontend_error_to_english_error(error: ControlledLanguageError, source: str) -> EnglishError:
    line_num = error.line
    col = error.column
    if line_num is None or col is None:
        line_num, col = line_column(source, error.position)
    lines = source.splitlines()
    raw_text = lines[line_num - 1] if 0 < line_num <= len(lines) else ""
    line_obj = Line(line_num, raw_text, len(raw_text) - len(raw_text.lstrip()), raw=raw_text)
    eng = EnglishError(
        error.message,
        line_obj,
        col,
        max(1, error.width),
        error.hint or None,
        teach="sentence_form",
    )
    eng.language = error.language
    eng.source_language = error.language
    return eng


def localize_error(error: EnglishError, language: str | None) -> EnglishError:
    if language != "es":
        return error
    if getattr(error, "language", None) == "es":
        return error
    found = lookup_spanish_message(getattr(error, "key", None), getattr(error, "message", ""))
    if found is not None:
        es_msg, es_hint = found
        original_msg = getattr(error, "message", "")
        if es_hint:
            error.message = es_msg
            error.hint = es_hint
        else:
            error.message = es_msg
            if original_msg and original_msg != es_msg:
                error.hint = f"Detalle: {original_msg}" + (f" {error.hint}" if error.hint else "")
    error.language = "es"
    return error


def should_suppress_warning(teach_key: str | None, language: str | None) -> bool:
    return language == "es" and teach_key in _ENGLISH_ONLY_WARNING_KEYS


def localize_problem(problem, language: str | None, teach_key: str | None = None):
    if language != "es":
        return problem
    found = lookup_spanish_message(teach_key, problem.message)
    if found is not None:
        es_msg, es_hint = found
        if es_hint:
            problem.message = es_msg
            problem.hint = es_hint
        else:
            original = problem.message
            problem.message = es_msg
            if original and original != es_msg:
                problem.hint = f"Detalle: {original}" + (f" {problem.hint}" if problem.hint else "")
    return problem


def remap_line_from_source_map(line: Line | None) -> Line | None:
    if line is None or getattr(line, "source_map", None) is None:
        return line
    origin = line.original_at(None)
    if origin is None:
        origin = line.original_at(0, max(1, len(line.text)))
    if origin is None:
        return line
    source_text = line.source_map.line_text(origin.line)
    if source_text is None:
        return line
    return Line(origin.line, source_text, origin.column, raw=source_text, unit=line.unit)


def remap_proof_results(proved):
    if not isinstance(proved, tuple) or len(proved) != 3:
        return proved
    results, proved_rules, compiler = proved
    if not isinstance(results, (list, tuple)):
        return proved
    source_map = getattr(getattr(compiler, "main", None), "source_map", None)
    if source_map is None:
        return proved
    mapped = []
    changed = False
    for result in results:
        native_line = getattr(result, "line", None)
        remapped_line = remap_line_from_source_map(native_line)
        if remapped_line is not native_line:
            shown = copy(result)
            shown.line = remapped_line
            mapped.append(shown)
            changed = True
        else:
            mapped.append(result)
    if not changed:
        return proved
    return type(results)(mapped), proved_rules, compiler
