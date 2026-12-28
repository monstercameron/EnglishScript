"""Multilingual controlled-grammar front ends sharing one typed syntax tree."""
from __future__ import annotations

from pathlib import Path

from .base import (
    CHAPTER_HEADERS,
    ControlledLanguageError,
    LANGUAGE_HEADERS,
    LanguageSourceMap,
    LoweredProgram,
    ParseResult,
    detect_language,
    validate_glossary,
)
from .diagnostics import (
    ControlledDiagnostic,
    ControlledDiagnosticError,
    SPANISH_CATEGORIES,
    SPANISH_RULES,
    format_diagnostic,
    frontend_error_to_english_error,
    localize_error,
    localize_problem,
    remap_line_from_source_map,
    remap_proof_results,
    render_english_error_es,
    render_mark_es,
    render_problem_es,
    should_suppress_warning,
    spanish_rule_text,
    spanish_tally,
)
from .en import EnglishParser, lower_to_english, render_english
from .es import SpanishParser, render_spanish
from .ir import Program


LANGUAGES = {
    "en": EnglishParser,
    "es": SpanishParser,
}


def get_parser(language: str):
    parser_cls = LANGUAGES.get(language)
    if parser_cls is None:
        raise ValueError("language must be 'en' or 'es'")
    return parser_cls


def parse_with_meta(
    source: str,
    language: str = "en",
    glossary=None,
    *,
    fill_ins: bool = True,
    max_chars: int = 65536,
    max_tokens: int = 16384,
    max_statements: int = 2048,
    max_operations: int = 4096,
    folder: Path | str | None = None,
    read=None,
) -> ParseResult:
    parser_cls = get_parser(language)
    parser = parser_cls(
        source,
        glossary,
        fill_ins=fill_ins,
        max_chars=max_chars,
        max_tokens=max_tokens,
        max_statements=max_statements,
        max_operations=max_operations,
        folder=folder,
        read=read,
    )
    return parser.parse_program()


def parse(
    source: str,
    language: str = "en",
    glossary=None,
    *,
    fill_ins: bool = True,
    max_chars: int = 65536,
    max_tokens: int = 16384,
    max_statements: int = 2048,
    max_operations: int = 4096,
    folder: Path | str | None = None,
    read=None,
) -> Program:
    return parse_with_meta(
        source,
        language,
        glossary,
        fill_ins=fill_ins,
        max_chars=max_chars,
        max_tokens=max_tokens,
        max_statements=max_statements,
        max_operations=max_operations,
        folder=folder,
        read=read,
    ).program


def render(
    program: Program,
    language: str = "en",
    glossary=None,
    *,
    learned_grammar: dict | None = None,
    header: bool = False,
    fill_ins: bool = True,
) -> str:
    if language == "en":
        return render_english(program, glossary, header=header, fill_ins=fill_ins)
    if language == "es":
        return render_spanish(program, glossary, learned_grammar=learned_grammar, header=header, fill_ins=fill_ins)
    raise ValueError("language must be 'en' or 'es'")


def lower(program: Program) -> str:
    text, _source_map = lower_to_english(program)
    return text


def lower_with_map(
    source: str,
    language: str | None = None,
    glossary=None,
    *,
    fill_ins: bool = True,
    folder: Path | str | None = None,
    read=None,
) -> LoweredProgram:
    lang = language or detect_language(source)
    if lang is None:
        raise ValueError("language must be 'en' or 'es'")
    parsed = parse_with_meta(source, lang, glossary, fill_ins=fill_ins, folder=folder, read=read)
    canonical, source_map = lower_to_english(
        parsed.program, parsed.spans, source, lang, parsed.tokens, validate_glossary(glossary))
    return LoweredProgram(
        source=canonical,
        source_map=source_map,
        program=parsed.program,
        language=lang,
        offsets=parsed.offsets,
        had_header=parsed.had_header,
        learned_grammar=parsed.learned_grammar,
    )


def prepare_multilingual(source: str, unit=None, read=None) -> LoweredProgram | None:
    language = detect_language(source)
    if language is None:
        return None
    folder = getattr(unit, "folder", None) if unit is not None else None
    try:
        lowered = lower_with_map(source, language=language, fill_ins=True, folder=folder, read=read)
    except ControlledLanguageError as error:
        refused = frontend_error_to_english_error(error, source)
        refused.line.unit = unit
        raise refused from None
    if unit is not None:
        unit.source_map = lowered.source_map
        unit.source_language = lowered.language
        unit.multilingual = lowered
    return lowered


def translate_source(
    source: str,
    target_language: str,
    *,
    source_language: str | None = None,
    glossary=None,
    header: bool | None = None,
    fill_ins: bool = True,
    folder: Path | str | None = None,
    read=None,
) -> str:
    lang = source_language or detect_language(source)
    if lang is None:
        raise ValueError("language must be 'en' or 'es'")
    parsed = parse_with_meta(source, lang, glossary, fill_ins=fill_ins, folder=folder, read=read)
    include_header = parsed.had_header if header is None else header
    learned = parsed.learned_grammar if (lang == "es" and target_language == "es") else None
    rendered = render(
        parsed.program,
        target_language,
        glossary,
        learned_grammar=learned,
        header=include_header,
        fill_ins=fill_ins,
    )
    if parse(rendered, target_language, glossary, fill_ins=fill_ins, folder=folder, read=read) != parsed.program:
        raise ControlledLanguageError(
            target_language,
            0,
            "the translated program did not preserve its meaning"
            if target_language == "en"
            else "la traducción no conservó el mismo significado",
        )
    return rendered


def format_source(
    source: str,
    language: str | None = None,
    glossary=None,
    *,
    folder: Path | str | None = None,
    read=None,
) -> str | None:
    lang = language or detect_language(source)
    if lang is None:
        return None
    return translate_source(source, lang, source_language=lang, glossary=glossary, folder=folder, read=read)


__all__ = [
    "CHAPTER_HEADERS",
    "ControlledDiagnostic",
    "ControlledDiagnosticError",
    "ControlledLanguageError",
    "LANGUAGE_HEADERS",
    "LANGUAGES",
    "LanguageSourceMap",
    "LoweredProgram",
    "ParseResult",
    "Program",
    "SPANISH_CATEGORIES",
    "SPANISH_RULES",
    "detect_language",
    "format_diagnostic",
    "format_source",
    "frontend_error_to_english_error",
    "get_parser",
    "localize_error",
    "localize_problem",
    "lower",
    "lower_with_map",
    "parse",
    "parse_with_meta",
    "prepare_multilingual",
    "remap_line_from_source_map",
    "remap_proof_results",
    "render",
    "render_english_error_es",
    "render_mark_es",
    "render_problem_es",
    "should_suppress_warning",
    "spanish_rule_text",
    "spanish_tally",
    "translate_source",
    "validate_glossary",
]
