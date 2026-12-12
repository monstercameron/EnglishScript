from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from .lexer import Line

from ._controlled_language import (
    ControlledLanguageError,
    Program,
    lower,
    parse_with_offsets,
)
from .compiler import compile_source, prove_source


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


def _line_column(source: str, offset: int) -> tuple[int, int]:
    offset = min(max(offset, 0), len(source))
    line = source.count("\n", 0, offset) + 1
    start = source.rfind("\n", 0, offset) + 1
    return line, offset - start


def _lowered_line_origins(source: str, program: Program, starts: tuple[int, ...]) -> tuple[tuple[int, int, str], ...]:
    origins = []
    for index, (start, statement) in enumerate(zip(starts, program.statements)):
        line, column = _line_column(source, start)
        end = starts[index + 1] if index + 1 < len(starts) else len(source)
        text = " ".join(part.strip() for part in source[start:end].strip().splitlines())
        count = len(lower(Program((statement,))).splitlines())
        origins.extend([(line, column, text)] * count)
    return tuple(origins)


def remap_proof_lines(proved, source: str, language: str, glossary=None):
    if not isinstance(proved, tuple) or len(proved) != 3:
        return proved
    results, proved_rules, compiler = proved
    if not isinstance(results, (list, tuple)):
        return proved
    try:
        program, offsets = parse_with_offsets(source, language, glossary)
    except (ControlledLanguageError, TypeError, ValueError):
        return proved
    if compiler.main.source != lower(program):
        return proved
    origins = _lowered_line_origins(source, program, offsets)
    mapped = []
    changed = False
    for result in results:
        native_line = getattr(result, "line", None)
        generated_number = getattr(native_line, "number", None)
        if not isinstance(generated_number, int) or not 0 < generated_number <= len(origins):
            mapped.append(result)
            continue
        source_number, _column, source_text = origins[generated_number - 1]
        shown_result = copy(result)
        shown_result.line = Line(source_number, source_text, _column, raw=source_text)
        mapped.append(shown_result)
        changed = True
    if not changed:
        return proved
    return type(results)(mapped), proved_rules, compiler


_KEY_DIAGNOSTICS = {
    "unknown_variable": (
        "This name is used before it is introduced.",
        "Introduce it with a 'Let' sentence before using it.",
        "Este nombre se usa antes de presentarlo.",
        "Preséntalo con una oración que empiece por «Sea» antes de usarlo.",
    ),
    "types": (
        "This value does not fit the stated type.",
        "Check that the value and the type use the same kind of data.",
        "Este valor no corresponde al tipo indicado.",
        "Comprueba que el valor y el tipo sean compatibles.",
    ),
    "sentence_form": (
        "This sentence does not follow a supported form.",
        "Rewrite it using one of the forms shown in the language examples.",
        "Esta oración no sigue una forma admitida.",
        "Reescríbela con uno de los modelos de la guía del lenguaje.",
    ),
    "period": (
        "A sentence is missing its ending period.",
        "Add a period at the end of the sentence.",
        "Falta el punto final de una oración.",
        "Añade un punto al final de la oración.",
    ),
    "indent": (
        "The lines in this block do not line up.",
        "Indent the block's lines by the same number of spaces.",
        "Las líneas de este bloque no están alineadas.",
        "Indenta todas las líneas del bloque con la misma cantidad de espacios.",
    ),
    "article": (
        "A name needs an article here.",
        "Add 'a', 'an', or 'the' before the name.",
        "Aquí el nombre necesita un artículo.",
        "Añade «un», «una» o «el» antes del nombre.",
    ),
    "reserved": (
        "This name is already a word in the language.",
        "Choose a different name.",
        "Este nombre ya es una palabra del lenguaje.",
        "Elige otro nombre.",
    ),
    "unknown": (
        "This name is used before it is introduced.",
        "Introduce the name before using it.",
        "Este nombre se usa antes de presentarlo.",
        "Presenta el nombre antes de usarlo.",
    ),
    "unknown_kind": (
        "This kind is used before it is described.",
        "Describe the kind before using it.",
        "Este tipo se usa antes de describirlo.",
        "Describe el tipo antes de usarlo.",
    ),
}


def _compiler_diagnostic(error, source: str, program: Program, offsets: tuple[int, ...], language: str) -> ControlledDiagnosticError:
    origins = _lowered_line_origins(source, program, offsets)
    generated_line = getattr(getattr(error, "line", None), "number", None)
    origin = origins[generated_line - 1] if isinstance(generated_line, int) and 0 < generated_line <= len(origins) else None
    details = _KEY_DIAGNOSTICS.get(getattr(error, "key", None))
    if language == "es":
        message, hint = (details[2], details[3]) if details else (
            "Hay un problema en esta oración.",
            f"Motivo original: {getattr(error, 'message', str(error))}",
        )
    else:
        message, hint = (details[0], details[1]) if details else (
            getattr(error, "message", str(error)),
            "Review the original compiler reason and correct this sentence.",
        )
    diagnostic = ControlledDiagnostic(language, *(origin[:2] if origin else (None, None)), 1, message, hint)
    return ControlledDiagnosticError(diagnostic, error)


def compile_controlled_with_diagnostics(source: str, language: str = "en", glossary=None, *, prove: bool = False):
    try:
        program, offsets = parse_with_offsets(source, language, glossary)
    except ControlledLanguageError as error:
        line, column = _line_column(source, error.position)
        diagnostic = ControlledDiagnostic(language, line, column, 1, error.message, "")
        raise ControlledDiagnosticError(diagnostic, error) from None
    try:
        lowered = lower(program)
        return (prove_source if prove else compile_source)(lowered)
    except Exception as error:
        from .lexer import EnglishError

        if not isinstance(error, EnglishError):
            raise
        raise _compiler_diagnostic(error, source, program, offsets, language) from None


def remap_compiler_error(error, source: str, program: Program, language: str = "en", glossary=None) -> ControlledDiagnosticError:
    parsed, offsets = parse_with_offsets(source, language, glossary)
    if parsed != program:
        raise ValueError("source and program must describe the same controlled-language input")
    return _compiler_diagnostic(error, source, program, offsets, language)
