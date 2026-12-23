"""Compatibility facade over englishscript._languages.diagnostics."""
from __future__ import annotations

from copy import copy

from .compiler import compile_source, prove_source
from .lexer import Line
from ._controlled_language import (
    ControlledLanguageError,
    Program,
    lower,
    parse_with_offsets,
)
from ._languages.base import line_column
from ._languages.diagnostics import (
    ControlledDiagnostic,
    ControlledDiagnosticError,
    ENGLISH_KEY_DIAGNOSTICS,
    SPANISH_KEY_DIAGNOSTICS,
    format_diagnostic,
)


def _lowered_line_origins(source: str, program: Program, starts: tuple[int, ...]) -> tuple[tuple[int, int, str], ...]:
    origins = []
    for index, (start, statement) in enumerate(zip(starts, program.statements)):
        line, column = line_column(source, start)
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


def _compiler_diagnostic(error, source: str, program: Program, offsets: tuple[int, ...], language: str) -> ControlledDiagnosticError:
    origins = _lowered_line_origins(source, program, offsets)
    generated_line = getattr(getattr(error, "line", None), "number", None)
    origin = origins[generated_line - 1] if isinstance(generated_line, int) and 0 < generated_line <= len(origins) else None
    key = getattr(error, "key", None)
    if language == "es":
        details = SPANISH_KEY_DIAGNOSTICS.get(key)
        message, hint = details if details else (
            "Hay un problema en esta oración.",
            f"Motivo original: {getattr(error, 'message', str(error))}",
        )
    else:
        details = ENGLISH_KEY_DIAGNOSTICS.get(key)
        message, hint = details if details else (
            getattr(error, "message", str(error)),
            "Review the original compiler reason and correct this sentence.",
        )
    diagnostic = ControlledDiagnostic(language, *(origin[:2] if origin else (None, None)), 1, message, hint)
    return ControlledDiagnosticError(diagnostic, error)


def compile_controlled_with_diagnostics(source: str, language: str = "en", glossary=None, *, prove: bool = False):
    try:
        program, offsets = parse_with_offsets(source, language, glossary)
    except ControlledLanguageError as error:
        line, column = line_column(source, error.position)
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
