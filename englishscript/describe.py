from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
import copy
import hashlib
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
from types import SimpleNamespace

from .compiler import (
    Compiler,
    _Answer,
    base,
    cap,
    compile_source,
    is_list,
    is_map,
    is_opt,
    is_set,
    is_verb_type,
    item_type,
    map_types,
    prove_source,
    set_item_type,
)
from ._contracts import actor_may_call, authority_rule_metadata, authority_rules_for
from . import _choices, _placeholders, _undecided
from . import _dynamics_syntax
from ._explain_syntax import EXPLANATION_KIND
from ._words import program_words, word_lines
from ._role_views import confidential_shown
from ._semantic_types import certificate_entries
from ._teaching import (
    TeachingConcept,
    link_concept_evaluation,
    normalize_eval_summary,
    summarize_failure_categories,
)
from ._questions import (
    add_source_evidence,
    critic_request_state,
    guarded_lines,
    missing_find_policy_questions,
    parse_critic_reply,
    stated_facts,
    time_limit_questions,
    web_mutation_questions,
)
from ._intent import goal_questions, review_notes
from ._memory import (compare_pinned_examples, incident_changes, original_behavior, replay, replay_incident,
                      read_with_reasons, reasons_in, replay_safety_reason, separate_rule_metadata)
from .imports import import_parts
from .lexer import EnglishError, chapter_of, first_of_two, read_source
from ._walk import walk as walk_nodes, walk_statements
from ._semantic_proof import SSemanticFilter
from .prover import (
    LinTerm,
    SAbs,
    SAssign,
    SAsk,
    SAtomic,
    SAugAssign,
    SBetween,
    SBin,
    SBool,
    SCall,
    SCmp,
    STextTest,
    SCollUpdate,
    SCond,
    SConst,
    SCreate,
    SField,
    SEachValue,
    SFilter,
    SIf,
    SIsNone,
    SJudge,
    SRecognize,
    SLoop,
    SMapGet,
    SMinMax,
    SMustSucceed,
    SMutate,
    SNeg,
    SNoop,
    SNot,
    SOpaque,
    SOrElse,
    SQuant,
    SRemove,
    SReturn,
    SFind,
    SSeq,
    SSetAdj,
    STry,
    SUnknown,
    SVar,
    SWorkout,
    Verifier,
    _CantTell,
    _format_val,
    rename_sym_roles,
)
from .runtime import (
    ESMap,
    ESSet,
    Env,
    NumberTooLong,
    RecordValue,
    TaggedValue,
    Thing,
    World,
    _seed_to_u64,
    _splitmix64_step,
    is_currency_type,
    no_digit_limit,
    using_currencies,
)


@dataclass(frozen=True)
class GuaranteeCertificate:
    file: str
    ast_sha256: str
    unconditional: list[dict]
    conditional: list[dict]
    empirical: list[dict]
    declassifications: list[dict]
    panels: list[dict]
    concepts: list[dict] = field(default_factory=list)
    guided_finds: list[dict] = field(default_factory=list)
    choices: list[dict] = field(default_factory=list)
    open_questions: list[dict] = field(default_factory=list)


def _parse_guided_call_cap(line):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    if (len(toks) < 11
            or not (toks[0].is_word("guided") and toks[1].is_word("by")
                    and toks[2].is_word("a") and toks[3].is_word("judge")
                    and toks[4].is_word("estimating"))):
        return None
    for idx in range(5, len(toks) - 5):
        if (toks[idx].is_word("using") and toks[idx + 1].is_word("at")
                and toks[idx + 2].is_word("most") and toks[idx + 3].kind == "NUMBER"
                and toks[idx + 4].is_word("judge") and toks[idx + 5].is_word("calls")):
            return int(Fraction(toks[idx + 3].value))
    return None


def _is_find_header_line(line):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    return line.terminator == ":" and len(toks) >= 3 and toks[0].is_word("find") and toks[-1].is_word("where")


def _is_find_followup_line(line):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    if not toks:
        return False
    if toks[0].is_word("maximize", "minimize") and line.terminator == ".":
        return True
    if toks[0].is_word("prefer") and len(toks) == 1 and line.terminator == ":":
        return True
    return False


def _collect_guided_finds_in_lines(lines, default_file, out, seen):
    seq = list(lines or ())
    idx = 0
    while idx < len(seq):
        line = seq[idx]
        if _is_find_header_line(line):
            j = idx + 1
            while j < len(seq) and _is_find_followup_line(seq[j]):
                j += 1
            if j < len(seq):
                cap_count = _parse_guided_call_cap(seq[j])
                if cap_count is not None:
                    f_name = _line_file(line, default_file)
                    f_num = _line_number(line)
                    g_num = _line_number(seq[j])
                    key = (f_name, f_num, g_num)
                    if key not in seen:
                        seen.add(key)
                        out.append({
                            "file": f_name,
                            "line": f_num,
                            "guidance_line": g_num,
                            "claim": _line_text(line),
                            "max_judge_calls": cap_count,
                            "solution_validity": "exact",
                            "solution_check": (
                                "Every returned solution is checked exactly against every variable domain, "
                                "hard constraint, and predicate."
                            ),
                            "guidance_category": "empirical",
                            "guidance_scope": "search order only",
                            "guidance_note": (
                                "The judge only affected the order of the search; running out of judge calls "
                                "falls back to the ordinary deterministic search without an error."
                            ),
                        })
        if line.children:
            _collect_guided_finds_in_lines(line.children, default_file, out, seen)
        idx += 1


def _guided_find_records(compiler, parsed_lines, display_file):
    records = []
    seen = set()
    _collect_guided_finds_in_lines(parsed_lines, display_file, records, seen)
    seen_units = {id(compiler.main)}
    for ch_key, unit in getattr(compiler, "chapters", {}).items():
        if id(unit) in seen_units or getattr(unit, "kind", None) == "library":
            continue
        seen_units.add(id(unit))
        ch_text = getattr(unit, "source", None)
        if ch_text is None:
            try:
                ch_text = compiler.chapter_text(Path(ch_key))
            except OSError:
                continue
        _collect_guided_finds_in_lines(read_with_reasons(ch_text, unit)[0], display_file, records, seen)
    return records


def _render_guided_find_markdown_lines(guided_finds):
    out = []
    for item in guided_finds:
        noun = "call" if item["max_judge_calls"] == 1 else "calls"
        out.append(
            f'- **{item["claim"]}** (line {item["line"]}; guidance line {item["guidance_line"]}, '
            f'at most {item["max_judge_calls"]} judge {noun})'
        )
        out.append(f'  - Solution check: {item["solution_check"]}')
        out.append(f'  - Search guidance: Empirical only — {item["guidance_note"]}')
    return out


def _format_failure_categories(failure_categories):
    if not failure_categories:
        return "none"
    return ", ".join(f"{category}: {count}" for category, count in failure_categories.items())


def _taught_concept_records(compiler, display_file, eval_summary, *, redact_subjects=False):
    registry = getattr(compiler, "concepts", None)
    if registry is None:
        return []
    items = registry.every() if hasattr(registry, "every") else (
        registry.items() if isinstance(registry, dict) else registry
    )
    records = []
    seen = set()
    for entry in items:
        item = entry[1] if isinstance(entry, tuple) and len(entry) == 2 else entry
        if getattr(getattr(item, "line", None), "library", None):
            continue
        concept = item if isinstance(item, TeachingConcept) else TeachingConcept.from_mapping(item)
        key = concept.name.casefold()
        if key in seen:
            continue
        seen.add(key)
        records.append(link_concept_evaluation(
            concept,
            eval_summary,
            file=_line_file(concept.line, display_file),
            redact_subjects=redact_subjects,
        ))
    return records


def _concept_empirical_entry(record):
    short_hash = record["concept_hash"][:12]
    status = record["link_status"]
    evaluation = record.get("evaluation")
    categories = _format_failure_categories(record.get("failure_categories"))
    if status == "linked" and evaluation is not None:
        verdict = "passed" if record["passed"] else "failed"
        claim = (
            f'Taught concept "{record["name"]}" (sha256:{short_hash}): '
            f'{evaluation["passed_count"]}/{evaluation["total"]} held-out cases passed '
            f'({evaluation["pass_rate_percent"]:.1f}%, {verdict})'
        )
        parts = [f"Failure categories: {categories}."]
        if evaluation.get("provider"):
            prov = evaluation["provider"]
            if evaluation.get("provider_version"):
                prov += f' ({evaluation["provider_version"]})'
            parts.append(f"Provider: {prov}.")
        if evaluation.get("evaluated_at"):
            parts.append(f'Evaluated: {evaluation["evaluated_at"]}.')
        parts.append(record["evidence_limit"])
        detail = " ".join(parts)
    elif status == "stale_concept":
        claim = f'Taught concept "{record["name"]}" (sha256:{short_hash}): stale evaluation (concept changed)'
        detail = f"Failure categories: {categories}. Re-run --eval after editing the concept definition or examples."
    elif status == "stale_suite":
        claim = f'Taught concept "{record["name"]}" (sha256:{short_hash}): stale evaluation (held-out suite changed)'
        detail = f"Failure categories: {categories}. Re-run --eval after editing held-out test cases."
    elif status == "missing_held_out_cases":
        claim = f'Taught concept "{record["name"]}" (sha256:{short_hash}): no held-out test cases'
        detail = f"Failure categories: {categories}. Add held-out Test cases: before publishing an evaluation link."
    elif status == "incomplete" and evaluation is not None:
        claim = (
            f'Taught concept "{record["name"]}" (sha256:{short_hash}): '
            f'incomplete evaluation ({evaluation["total"]}/{record["held_out_case_count"]} held-out cases)'
        )
        detail = f"Failure categories: {categories}. {record['evidence_limit']}"
    else:
        claim = (
            f'Taught concept "{record["name"]}" (sha256:{short_hash}): '
            f'unlinked ({record["held_out_case_count"]} held-out cases not yet linked)'
        )
        detail = f"Run --eval and link the evaluation report. {record['evidence_limit']}"
    return {
        "category": "taught_concept",
        "file": record["file"],
        "line": record["line"],
        "claim": claim,
        "detail": detail,
        "concept_hash": record["concept_hash"],
        "suite_hash": record["suite_hash"],
        "link_status": status,
        "guarantee_status": record["guarantee_status"],
        "failure_categories": record["failure_categories"],
    }


def _render_concept_markdown_lines(concepts):
    out = []
    for concept in concepts:
        c_short = concept["concept_hash"][:12]
        s_short = concept["suite_hash"][:12]
        out.append(
            f'- **{concept["name"]}** (`{concept["subject_kind"]}`; '
            f'concept `sha256:{c_short}`, suite `sha256:{s_short}`)'
        )
        if concept.get("definition"):
            out.append(f'  - Meaning: {concept["definition"]}')
        status = concept["link_status"]
        evaluation = concept.get("evaluation")
        if status == "linked" and evaluation is not None:
            verdict = "passed" if concept["passed"] else "failed"
            meta = []
            if evaluation.get("provider"):
                prov = evaluation["provider"]
                if evaluation.get("provider_version"):
                    prov += f' ({evaluation["provider_version"]})'
                meta.append(f"provider: {prov}")
            if evaluation.get("evaluated_at"):
                meta.append(f'evaluated: {evaluation["evaluated_at"]}')
            suffix = f" ({'; '.join(meta)})" if meta else ""
            out.append(
                f'  - Held-out evaluation: {evaluation["passed_count"]}/{evaluation["total"]} passed '
                f'({evaluation["pass_rate_percent"]:.1f}%) — {verdict}{suffix}'
            )
        elif status == "stale_concept":
            got = (evaluation.get("concept_hash") or "none")[:12] if evaluation else "none"
            out.append(
                f"  - Held-out evaluation: stale — concept definition or examples changed "
                f"(expected `sha256:{c_short}`, evaluated `sha256:{got}`)."
            )
        elif status == "stale_suite":
            got = (evaluation.get("suite_hash") or "none")[:12] if evaluation else "none"
            out.append(
                f"  - Held-out evaluation: stale — held-out test cases changed "
                f"(expected `sha256:{s_short}`, evaluated `sha256:{got}`)."
            )
        elif status == "missing_held_out_cases":
            out.append("  - Held-out evaluation: missing — no held-out `Test cases:` declared.")
        elif status == "incomplete" and evaluation is not None:
            out.append(
                f'  - Held-out evaluation: incomplete — {evaluation["total"]} of '
                f'{concept["held_out_case_count"]} held-out cases evaluated.'
            )
        else:
            out.append(
                f'  - Held-out evaluation: unlinked — {concept["held_out_case_count"]} held-out '
                f'case(s) declared; no matching evaluation report linked.'
            )
        out.append(f'  - Failure categories: {_format_failure_categories(concept.get("failure_categories"))}')
        if evaluation:
            for warning in evaluation.get("warnings") or ():
                text = str(warning).strip()
                if text.lower().startswith("warning:"):
                    out.append(f"  - {text}")
                else:
                    out.append(f"  - Warning: {text}")
        out.append(f'  - Evidence limit: {concept["evidence_limit"]}')
    return out


def _panel_audit_records(compiler):
    records = []
    for key, panel, unit in getattr(compiler, "panel_definitions", ()):
        if hasattr(compiler, "can_see") and not compiler.can_see(unit, key):
            continue
        perspectives = []
        aliases = []
        personas = []
        for perspective in panel.perspectives:
            alias = getattr(perspective, "provider_spec", None)
            if alias is None:
                personas.append(perspective.name)
            else:
                aliases.append(alias)
            perspectives.append({
                "name": perspective.name,
                "declaration": "same-provider persona; no provider alias declared" if alias is None
                else "provider alias requested",
                "requested_provider_alias": alias,
                "declared_provider_family": getattr(perspective, "provider_family", None),
                "runtime_binding": "not established by static source",
            })
        if aliases:
            independence = "Cross-provider independence is unverified; requested aliases do not prove actual bindings."
        else:
            independence = (
                "Unqualified personas use the runtime judge channel; model identity and independence are not "
                "established by static source. Their errors may correlate."
            )
        records.append({
            "name": panel.name,
            "perspectives": perspectives,
            "same_provider_personas": personas,
            "requested_provider_aliases": list(dict.fromkeys(aliases)),
            "provider_bindings": "unverified from static source",
            "independence": independence,
            "accuracy": "empirical",
        })
    return records


def _normalize_piece(piece):
    kind = piece.kind
    if kind == "WORD":
        return f"W:{piece.low}"
    if kind == "STRING":
        return f"S:{json.dumps(piece.value, ensure_ascii=False)}"
    if kind == "NUMBER":
        return f"N:{piece.value}"
    if kind == "MONEY":
        prefix = piece.text[:1]
        return f"M:{prefix}{piece.value}"
    if kind == "PERCENT":
        return f"P:{piece.value}"
    if kind == "POS":
        return "POS:'s"
    if kind == "PUNCT":
        return f"U:{piece.text}"
    if kind == "END":
        return "END"
    return f"{kind}:{piece.text}"


def _serialize_lines(lines, out):
    for line in lines:
        parts = [_normalize_piece(tok) for tok in line.tokens if tok.kind != "END"]
        out.append("L:" + "|".join(parts) + "|T:" + (line.terminator or "."))
        if line.children:
            out.append("INDENT")
            _serialize_lines(line.children, out)
            out.append("DEDENT")


def _discover_chapter_sources(lines, base_folder, main_folder, visited, collected):
    for line in lines:
        toks = line.tokens
        if len(toks) >= 3 and toks[0].is_word("use") and toks[1].is_word("the"):
            parsed = import_parts(toks[2:])
            if parsed is not None:
                kind, groups, book, _, err = parsed
                if err is None and kind in ("chapter", "chapters"):
                    book_words = [t.low for t in book]
                    target_folder = base_folder
                    if book_words and base_folder is not None:
                        near = base_folder / "_".join(book_words)
                        far = main_folder / "_".join(book_words) if main_folder is not None else near
                        if far.is_dir() and not near.is_dir():
                            target_folder = main_folder
                    if target_folder is not None:
                        for group in groups:
                            words = [t.low for t in group]
                            if not words:
                                continue
                            path = Compiler.chapter_file(target_folder, words, book_words)
                            key = os.path.normcase(os.path.abspath(path))
                            if key in visited or not path.is_file():
                                continue
                            visited.add(key)
                            try:
                                text = path.read_text(encoding="utf-8")
                            except OSError:
                                continue
                            rel = (
                                os.path.relpath(path, main_folder).replace(os.sep, "/")
                                if main_folder is not None
                                else path.name
                            )
                            ch_lines, _ = read_with_reasons(text)
                            collected.append((rel, text))
                            _discover_chapter_sources(ch_lines, path.parent, main_folder, visited, collected)
        if line.children:
            _discover_chapter_sources(line.children, base_folder, main_folder, visited, collected)


def _pin_project(source, folder, name, compiler):
    """What a pin says of project.english and the resources beside it, when the program is read with them."""
    from ._project_inputs import project_beside
    from ._sections import project_files

    files = project_files(compiler if compiler is not None else SimpleNamespace(
        project=project_beside(source, folder, name))) or {}
    return [f"PROJECT:{file}:" + ("absent" if data is None else hashlib.sha256(data).hexdigest())
            for file, data in sorted(files.items())]


def _pin_text(text, chunks):
    from ._sections import spellings

    lines, said = read_with_reasons(text)
    _serialize_lines(lines, chunks)
    chunks += [f"SPELLED:{word}" for line in lines for word in spellings(line)]
    chunks += reasons_in(lines, said)
    return lines


def compute_ast_sha256(source, *, folder=None, name=None, program=None) -> str:
    chunks = ["FILE:<main>"]
    main_lines = _pin_text(source, chunks)
    compiler = getattr(program, "compiler", program) if program is not None else None
    if compiler is not None and hasattr(compiler, "chapters"):
        seen_paths = set()
        main_path = getattr(getattr(compiler, "main", None), "path", None)
        if main_path is not None:
            seen_paths.add(os.path.normcase(os.path.abspath(main_path)))
        ordered_units = []
        for key, unit in compiler.chapters.items():
            if unit is getattr(compiler, "main", None):
                continue
            norm_key = os.path.normcase(os.path.abspath(key))
            if norm_key in seen_paths:
                continue
            seen_paths.add(norm_key)
            ordered_units.append((key, unit))
        for extra in getattr(compiler, "constitutions", ()):
            u_path = getattr(extra, "path", None)
            if u_path is not None:
                norm_key = os.path.normcase(os.path.abspath(u_path))
                if norm_key not in seen_paths:
                    seen_paths.add(norm_key)
                    ordered_units.append((str(u_path), extra))
        for key, unit in ordered_units:
            label = getattr(unit, "file", None) or getattr(unit, "name", None) or Path(key).name
            ch_text = getattr(unit, "source", None)
            if ch_text is None:
                try:
                    ch_text = compiler.chapter_text(Path(key))
                except OSError:
                    continue
            chunks.append(f"FILE:{label}")
            _pin_text(ch_text, chunks)
    else:
        base_folder = Path(folder) if folder is not None else None
        visited = set()
        if base_folder is not None and name:
            visited.add(os.path.normcase(os.path.abspath(base_folder / Path(name).name)))
        collected = []
        _discover_chapter_sources(main_lines, base_folder, base_folder, visited, collected)
        for label, ch_text in collected:
            chunks.append(f"FILE:{label}")
            _pin_text(ch_text, chunks)
    chunks += _pin_project(source, folder, name, compiler if hasattr(compiler, "chapters") else None)
    from . import _shown
    payload = "\n".join(chunks).encode("utf-8")
    return _shown.digest(payload, any(map(_shown.names_private, chunks)))


def _line_file(line, default_file):
    if line is None:
        return default_file
    ch = chapter_of(line)
    if ch is not None and ch.file:
        return ch.file
    unit_file = getattr(getattr(line, "unit", None), "file", None)
    return unit_file or default_file


def _line_number(line):
    return getattr(line, "number", None) if line is not None else None


def _format_exact_amount(value):
    value = Fraction(value)
    places = 0
    scale = 1
    while scale % value.denominator:
        places += 1
        scale *= 10
        if places > 20:
            return str(value)
    digits = str(abs(value.numerator) * (scale // value.denominator)).rjust(places + 1, "0")
    if places:
        digits = digits[:-places] + "." + digits[-places:]
        digits = digits.rstrip("0").rstrip(".")
    return ("-" if value < 0 else "") + digits


def _line_text(line):
    if line is None:
        return ""
    return (getattr(line, "text", "") or "").strip()


def _normalize_declassification(entry, default_file):
    if isinstance(entry, dict):
        return {
            "file": entry.get("file") or default_file,
            "line": entry.get("line"),
            "name": entry.get("name", ""),
            "reason": entry.get("reason", ""),
        }
    if isinstance(entry, tuple) and len(entry) >= 4:
        return {
            "file": entry[0] or default_file,
            "line": entry[1],
            "name": entry[2],
            "reason": entry[3],
        }
    return {
        "file": getattr(entry, "file", None) or default_file,
        "line": getattr(entry, "line", None),
        "name": getattr(entry, "name", ""),
        "reason": getattr(entry, "reason", ""),
    }


def _compile_full_steps(source, folder=None, name=None):
    with no_digit_limit():
        compiler = Compiler(folder, name)
        lines = compiler.read_main(source)
        steps = compiler.program(lines)
    compiler.check_conflicts()
    results = compiler.check_promises(steps, linting=True, check_rules=True)
    return steps, results, compiler.proved_rules, compiler, lines


_MODEL_DETAIL = "Model reply is empirical and validated only on each run."
_EMPIRICAL_SENTENCES = (
    (("ask", "the", "model"), "model", _MODEL_DETAIL),
    (("ask", "the", "web"), "web", "External web call depends on live network responses."),
    *(((word,), "model", _MODEL_DETAIL)
      for word in ("understand", "extract", "interpret", "summarize", "rewrite", "translate")),
    (("it", "should"), "judge", "A judge's opinion is empirical. It is asked for on each run and never proved."),
)


def _scan_lines_for_empirical(lines, default_file, empirical, seen_keys, verbs=()):
    for line in lines:
        words = [token.low if token.kind == "WORD" else "" for token in line.tokens[:3]]
        found = next(((category, detail) for start, category, detail in _EMPIRICAL_SENTENCES
                      if tuple(words[:len(start)]) == start and start[0] not in verbs), None)
        if found is not None:
            category, detail = found
            key = (category, _line_file(line, default_file), line.number)
            if key not in seen_keys:
                seen_keys.add(key)
                empirical.append({
                    "category": category,
                    "file": key[1],
                    "line": line.number,
                    "claim": _line_text(line),
                    "detail": detail,
                })
        if line.children:
            _scan_lines_for_empirical(line.children, default_file, empirical, seen_keys, verbs)


def _is_real_type(type_):
    if not isinstance(type_, str):
        return False
    plain = base(type_)
    return plain == "real" or plain.startswith("real ")


def build_certificate(
    source,
    *,
    folder=None,
    name=None,
    eval_summary=None,
    prover="simplex",
    lean_bin="lean",
    lean_timeout=30,
    proved=None,
) -> GuaranteeCertificate:
    if proved is not None:
        results, proved_rules, compiler = proved
    else:
        results, proved_rules, compiler = prove_source(
            source, folder=folder, name=name, prover=prover, lean_bin=lean_bin, lean_timeout=lean_timeout,
        )
    display_file = name or getattr(compiler.main, "file", None) or "<program>"
    digest = compute_ast_sha256(source, folder=folder, name=name, program=compiler)
    raw_decls = getattr(compiler, "declassifications", ())
    declassifications = [_normalize_declassification(d, display_file) for d in raw_decls]
    unconditional = []
    conditional = []
    empirical = []
    seen_emp = set()
    panels = _panel_audit_records(compiler)
    for panel in panels:
        key = ("panel_accuracy", panel["name"])
        if key not in seen_emp:
            seen_emp.add(key)
            empirical.append({
                "category": "panel_accuracy",
                "file": display_file,
                "line": None,
                "claim": f'accuracy of panel "{panel["name"]}"',
                "detail": "Empirical only. Agreement rules may be proved; model accuracy is not proved by this certificate.",
            })

    resting_on, rules_rest_on = _placeholders.resting(compiler)
    for res in results:
        if res.status != "holds":
            continue
        assumptions = sorted(str(a) for a in getattr(res, "assumptions", ()) or ()) + resting_on(res.line)
        res_decls = sorted(str(d) for d in getattr(res, "declassifications", ()) or ())
        adaptations = sorted(str(a) for a in getattr(res, "adaptations", ()) or ())
        m9_assumptions = sorted(str(m) for m in getattr(res, "m9_assumptions", ()) or ())
        uses_real = bool(getattr(res, "uses_real", False))
        is_emp = bool(getattr(res, "empirical", False))
        f_name = _line_file(res.line, display_file)
        l_num = _line_number(res.line)
        claim = res.rule_text or _line_text(res.line) or res.message
        if uses_real or is_emp:
            key = ("numerical" if uses_real else "empirical", f_name, l_num, claim)
            if key not in seen_emp:
                seen_emp.add(key)
                empirical.append({
                    "category": "numerical" if uses_real else "empirical",
                    "file": f_name,
                    "line": l_num,
                    "claim": claim,
                    "detail": "Approximate real arithmetic tolerance check.",
                })
        elif assumptions or res_decls or adaptations or m9_assumptions:
            conditional.append({
                "kind": "rule" if res.rule_text else "promise",
                "status": "holds",
                "file": f_name,
                "line": l_num,
                "claim": claim,
                "assumptions": assumptions,
                "declassifications": res_decls,
                "adaptations": adaptations,
                "m9_assumptions": m9_assumptions,
                **(res.paired or {}),
            })
        else:
            unconditional.append({
                "kind": "rule" if res.rule_text else "promise",
                "status": "holds",
                "file": f_name,
                "line": l_num,
                "claim": claim,
                "detail": res.message,
                **(res.paired or {}),
            })

    proved_set = set(proved_rules or ())
    recorded_rule_texts = {item["claim"] for item in unconditional + conditional}
    for K in compiler.kinds.values():
        if K.name == "\0thing":
            continue
        for rule in [*K.rules, *K.history_rules]:
            if rule.text in proved_set and rule.text not in recorded_rule_texts:
                recorded_rule_texts.add(rule.text)
                rule_assumptions = sorted(str(a) for a in getattr(rule, "assumptions", ()) or ()) + rules_rest_on
                rule_decls = sorted(str(d) for d in getattr(rule, "declassifications", ()) or ())
                rule_adapt = sorted(str(a) for a in getattr(rule, "adaptations", ()) or ())
                rule_m9 = sorted(str(m) for m in getattr(rule, "m9_assumptions", ()) or ())
                f_name = _line_file(rule.line, display_file)
                l_num = _line_number(rule.line)
                if getattr(rule, "uses_real", False):
                    key = ("numerical", f_name, l_num, rule.text)
                    if key not in seen_emp:
                        seen_emp.add(key)
                        empirical.append({
                            "category": "numerical",
                            "file": f_name,
                            "line": l_num,
                            "claim": rule.text,
                            "detail": "Rule uses approximate real arithmetic.",
                        })
                elif rule_assumptions or rule_decls or rule_adapt or rule_m9:
                    conditional.append({
                        "kind": "rule",
                        "status": "holds",
                        "file": f_name,
                        "line": l_num,
                        "claim": rule.text,
                        "assumptions": rule_assumptions,
                        "declassifications": rule_decls,
                        "adaptations": rule_adapt,
                        "m9_assumptions": rule_m9,
                    })
                else:
                    unconditional.append({
                        "kind": "rule",
                        "status": "holds",
                        "file": f_name,
                        "line": l_num,
                        "claim": rule.text,
                        "detail": "Rule proved for every change.",
                    })

    always, judged = certificate_entries(compiler, display_file)
    unconditional += always
    empirical += judged
    empirical += _dynamics_syntax.certificate_entries(compiler, display_file)

    seen_adaptations = set()
    for adaptation in getattr(compiler, "adaptations", ()) or ():
        file_name = adaptation.get("file") or display_file
        line_number = adaptation.get("line")
        key = (file_name, line_number)
        if key in seen_adaptations:
            continue
        seen_adaptations.add(key)
        conditional.append({
            "kind": "adaptation",
            "status": "recorded",
            "file": file_name,
            "line": line_number,
            "claim": "An imagined value was adapted through a projection for use in reality.",
            "assumptions": [],
            "declassifications": [],
            "adaptations": [],
            "m9_assumptions": [],
            "detail": (
                "Recorded at compile time. The source expression, projection, and result name are omitted; "
                "this entry does not claim that the projection is sound or proved."
            ),
        })

    def record_step(step):
        if isinstance(step, SAssign) and isinstance(step.expr, SSemanticFilter):
            line = step.expr.line or step.line
            f_name = _line_file(line, display_file)
            l_num = _line_number(line)
            key = ("semantic_filter", f_name, l_num)
            if key not in seen_emp:
                seen_emp.add(key)
                empirical.append({
                    "category": "semantic_filter",
                    "file": f_name,
                    "line": l_num,
                    "claim": _line_text(line) or f"semantic filter {step.name}",
                    "detail": "The filter selects items using model judgement; this selection is empirical and is not universally proved.",
                })
        elif isinstance(step, SRecognize):
            f_name = _line_file(step.line, display_file)
            l_num = _line_number(step.line)
            key = ("recognition", f_name, l_num)
            if key not in seen_emp:
                seen_emp.add(key)
                thresholded = step.threshold > 0 or step.margin is not None
                detail = (
                    "The threshold decision is deterministic from returned scores, but this certificate cannot "
                    "establish that the selected runtime judge's scores are calibrated."
                    if thresholded else
                    "Model recognition is empirical; score calibration is not proved by this certificate."
                )
                empirical.append({
                    "category": "recognition",
                    "file": f_name,
                    "line": l_num,
                    "claim": _line_text(step.line),
                    "detail": detail,
                })
        elif isinstance(step, SJudge):
            f_name = _line_file(step.line, display_file)
            l_num = _line_number(step.line)
            key = ("judge", f_name, l_num)
            if key not in seen_emp:
                seen_emp.add(key)
                empirical.append({
                    "category": "judge",
                    "file": f_name,
                    "line": l_num,
                    "claim": _line_text(step.line) or step.question_text,
                    "detail": "Model judgement is empirical and never guaranteed universally.",
                })
        elif isinstance(step, SAsk) and step.source in ("model", "web"):
            f_name = _line_file(step.line, display_file)
            l_num = _line_number(step.line)
            key = (step.source, f_name, l_num)
            if key not in seen_emp:
                seen_emp.add(key)
                empirical.append({
                    "category": step.source,
                    "file": f_name,
                    "line": l_num,
                    "claim": _line_text(step.line) or step.prompt or step.name,
                    "detail": (
                        "Model reply is empirical and validated only on each run."
                        if step.source == "model"
                        else "External web call depends on live network responses."
                    ),
                })

    seen_procs = set()
    walk_statements(getattr(compiler, "main_steps_sym", ()), record_step)

    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) not in seen_procs and shape.unit is not None and not getattr(shape.line, "library", None):
                seen_procs.add(id(shape))
                walk_statements(shape.sym_body, record_step)
    for _, w in compiler.workouts.every():
        if w.unit is not None and not getattr(w.line, "library", None):
            if w.asks:
                f_name = _line_file(w.line, display_file)
                l_num = _line_number(w.line)
                key = ("model", f_name, l_num)
                if key not in seen_emp:
                    seen_emp.add(key)
                    empirical.append({
                        "category": "model",
                        "file": f_name,
                        "line": l_num,
                        "claim": f"the {w.name}",
                        "detail": "Worked-out value asks a model and is empirical.",
                    })
            walk_statements(w.sym_body, record_step)
    for _, sym_body, _ in getattr(compiler, "reactions_sym", ()):
        walk_statements(sym_body, record_step)
    for sym_body, _ in getattr(compiler, "settled_sym", ()):
        walk_statements(sym_body, record_step)

    parsed_lines, _ = read_with_reasons(source, compiler.main)
    _scan_lines_for_empirical(parsed_lines, display_file, empirical, seen_emp, compiler.procs)
    for _, note, line in review_notes(compiler):
        empirical.append({
            "category": "review_note",
            "file": _line_file(line, display_file),
            "line": line.number,
            "claim": cap(note) + ".",
            "detail": "A person has to check this. The compiler cannot tell, and nothing here is proved.",
        })

    for ptest in getattr(compiler, "property_tests", ()):
        raw_line = ptest.get("line") if isinstance(ptest, dict) else getattr(ptest, "line", None)
        f_name = _line_file(raw_line, display_file)
        l_num = _line_number(raw_line)
        count = ptest.get("count") if isinstance(ptest, dict) else getattr(ptest, "count", None)
        empirical.append({
            "category": "property_test",
            "file": f_name,
            "line": l_num,
            "claim": f"Generated property check ({count} cases)" if count else "Generated property check",
            "detail": "Sampled cases test examples and do not constitute a universal proof.",
        })

    for goal in getattr(compiler, "should_goals", ()):
        if isinstance(goal, dict):
            empirical.append({
                "category": "quality_goal",
                "file": goal.get("file") or display_file,
                "line": goal.get("line"),
                "claim": goal.get("text") or goal.get("claim", ""),
                "detail": "Soft quality goal is evaluated empirically.",
            })
        else:
            empirical.append({
                "category": "quality_goal",
                "file": _line_file(getattr(goal, "line", None), display_file),
                "line": _line_number(getattr(goal, "line", None)),
                "claim": getattr(goal, "text", str(goal)),
                "detail": "Soft quality goal is evaluated empirically.",
            })

    for item in getattr(compiler, "dynamic_a11y", ()) or getattr(compiler, "dynamic_contrast", ()):
        if isinstance(item, dict):
            empirical.append({
                "category": "accessibility",
                "file": item.get("file") or display_file,
                "line": item.get("line"),
                "claim": item.get("claim") or item.get("text", "Dynamic contrast check"),
                "detail": item.get("detail") or "Dynamic color contrast checked on actual theme values.",
            })
        else:
            empirical.append({
                "category": "accessibility",
                "file": display_file,
                "line": None,
                "claim": str(item),
                "detail": "Dynamic color contrast checked on actual theme values.",
            })

    for b in compiler.globals.names.values():
        if _is_real_type(b.type):
            key = ("numerical_type", b.name)
            if key not in seen_emp:
                seen_emp.add(key)
                empirical.append({
                    "category": "numerical",
                    "file": display_file,
                    "line": _line_number(getattr(b, "line", None)),
                    "claim": f'"{b.name}" uses approximate real arithmetic',
                    "detail": "Approximate real values carry finite floating precision.",
                })

    cert_concepts = _taught_concept_records(compiler, display_file, eval_summary)
    link_by_name = {item["name"].casefold(): item for item in cert_concepts}
    for item in cert_concepts:
        empirical.append(_concept_empirical_entry(item))

    if eval_summary is not None:
        normalized = normalize_eval_summary(eval_summary)
        if isinstance(eval_summary, dict) and "concepts" not in eval_summary and "name" not in eval_summary:
            empirical.append({
                "category": "eval",
                "file": display_file,
                "line": None,
                "claim": eval_summary.get("summary") or "Held-out concept evaluation",
                "detail": json.dumps(eval_summary, ensure_ascii=False, sort_keys=True),
            })
        elif normalized is not None and (hasattr(eval_summary, "concepts") or isinstance(eval_summary, (dict, os.PathLike))):
            enriched_concepts = []
            for entry in normalized["concepts"]:
                if isinstance(entry, dict):
                    enriched = dict(entry)
                    if "failure_categories" not in enriched:
                        enriched["failure_categories"] = summarize_failure_categories(entry.get("cases", ()))
                    linked = link_by_name.get(str(entry.get("name", "")).casefold())
                    if linked is not None:
                        enriched["link_status"] = linked["link_status"]
                    enriched_concepts.append(enriched)
                else:
                    enriched_concepts.append(entry)
            passed = bool(normalized["passed"])
            payload = {"passed": passed, "concepts": enriched_concepts}
            for key in ("warnings", "evaluated_at", "provider", "provider_version"):
                value = normalized.get(key)
                if value is not None:
                    payload[key] = value
            empirical.append({
                "category": "eval",
                "file": display_file,
                "line": None,
                "claim": f"Held-out concept evaluation ({len(enriched_concepts)} concepts, {'passed' if passed else 'failed'})",
                "detail": json.dumps(payload, ensure_ascii=False, default=str),
            })
        elif isinstance(eval_summary, list):
            for entry in eval_summary:
                if isinstance(entry, dict):
                    enriched = dict(entry)
                    if "cases" in enriched and "failure_categories" not in enriched:
                        enriched["failure_categories"] = summarize_failure_categories(enriched.get("cases", ()))
                    empirical.append({
                        "category": "eval",
                        "file": display_file,
                        "line": None,
                        "claim": enriched.get("claim", "Held-out concept evaluation"),
                        "detail": json.dumps(enriched, ensure_ascii=False, default=str),
                    })
                else:
                    empirical.append({
                        "category": "eval",
                        "file": display_file,
                        "line": None,
                        "claim": str(entry),
                        "detail": str(entry),
                    })

    cert_guided_finds = _guided_find_records(compiler, parsed_lines, display_file)
    for item in cert_guided_finds:
        unconditional.append({
            "kind": "guided_find",
            "status": "holds",
            "file": item["file"],
            "line": item["line"],
            "claim": (
                f'Guided Find ({item["claim"]}): solutions are checked exactly against every '
                f'variable domain, hard constraint, and predicate.'
            ),
            "detail": (
                "Exact primal verification checks every returned solution; the judge only affected "
                "the order of the search."
            ),
        })
        noun = "call" if item["max_judge_calls"] == 1 else "calls"
        empirical.append({
            "category": "guided_find_ordering",
            "file": item["file"],
            "line": item["guidance_line"],
            "find_line": item["line"],
            "max_judge_calls": item["max_judge_calls"],
            "claim": f'Guided Find ({item["claim"]}): judge search order (at most {item["max_judge_calls"]} judge {noun})',
            "detail": item["guidance_note"],
        })

    return GuaranteeCertificate(
        file=display_file,
        ast_sha256=digest,
        unconditional=unconditional,
        conditional=conditional,
        empirical=empirical,
        declassifications=declassifications,
        panels=panels,
        concepts=cert_concepts,
        guided_finds=cert_guided_finds,
        choices=_choices.made(compiler),
        open_questions=_undecided.still_open(compiler),
    )


def render_certificate(cert: GuaranteeCertificate, *, fmt: str = "markdown") -> str:
    if fmt == "json":
        payload = {
            "file": cert.file,
            "ast_sha256": cert.ast_sha256,
            "unconditional": cert.unconditional,
            "conditional": cert.conditional,
            "empirical": cert.empirical,
            "declassifications": cert.declassifications,
            "panels": cert.panels,
            "concepts": cert.concepts,
            "guided_finds": cert.guided_finds,
        }
        if cert.choices:
            payload["choices"] = cert.choices
        if cert.open_questions:
            payload["open_questions"] = cert.open_questions
        return json.dumps(payload, indent=2, ensure_ascii=False)
    if fmt != "markdown":
        raise EnglishError("Choose one of: markdown, json.", teach="sentence_form")

    out = [
        "# Guarantee Certificate",
        "",
        f"- File: `{cert.file}`",
        f"- Program digest (SHA-256): `{cert.ast_sha256}`",
        "",
        "## Unconditional Guarantees",
        "",
    ]
    if not cert.unconditional:
        out.append("_None._")
    else:
        for item in cert.unconditional:
            loc = f"line {item['line']}" if item.get("line") is not None else "program"
            out.append(f"- [{item.get('kind', 'promise')}] ({loc}) {item.get('claim', '')}")
            if item.get("varied"):
                out.append(f"  - Changed: {', '.join(item['varied'])}. Compared: {', '.join(item['observed'])}.")
                out.append(f"  - Over {item['domain']}; {item['method']}. Not compared: {item['not_compared']}.")

    conditional_guarantees = [item for item in cert.conditional if item.get("status") != "recorded"]
    recorded_adaptations = [item for item in cert.conditional if item.get("status") == "recorded"]
    out.extend(["", "## Conditional Guarantees", ""])
    if not conditional_guarantees:
        out.append("_None._")
    else:
        for item in conditional_guarantees:
            loc = f"line {item['line']}" if item.get("line") is not None else "program"
            deps = []
            if item.get("assumptions"):
                deps.append("assumptions: " + ", ".join(item["assumptions"]))
            if item.get("declassifications"):
                deps.append("releases: " + ", ".join(item["declassifications"]))
            if item.get("adaptations"):
                deps.append("adaptations: " + ", ".join(item["adaptations"]))
            if item.get("m9_assumptions"):
                deps.append("distributions: " + ", ".join(item["m9_assumptions"]))
            suffix = f" ({'; '.join(deps)})" if deps else ""
            out.append(f"- [{item.get('kind', 'promise')}] ({loc}) {item.get('claim', '')}{suffix}")

    out.extend(["", "## Recorded Adaptation Disclosures", ""])
    if not recorded_adaptations:
        out.append("_None._")
    else:
        for item in recorded_adaptations:
            loc = f"{item.get('file', cert.file)}, line {item['line']}" if item.get("line") is not None else item.get("file", cert.file)
            out.append(f"- ({loc}) {item.get('claim', '')} {item.get('detail', '')}")

    out.extend(["", "## Declared Review Panels", ""])
    if not cert.panels:
        out.append("_None._")
    else:
        for panel in cert.panels:
            out.append(f'- **{panel["name"]}** ({len(panel["perspectives"])} declared perspectives)')
            for perspective in panel["perspectives"]:
                label = perspective["declaration"]
                alias = perspective.get("requested_provider_alias")
                if alias is not None:
                    label += f' (`{alias}` requested; binding unverified)'
                family = perspective.get("declared_provider_family")
                if family is not None:
                    label += f' (declared family: `{family}`)'
                out.append(f'  - `{perspective["name"]}`: {label}.')
            out.append(f'  - Independence: {panel["independence"]}')
            out.append(f'  - Accuracy: empirical; actual accuracy is not proved.')

    out.extend(["", "## Taught Concepts", ""])
    if not cert.concepts:
        out.append("_None._")
    else:
        out.extend(_render_concept_markdown_lines(cert.concepts))

    out.extend(["", "## Guided Searches", ""])
    if not cert.guided_finds:
        out.append("_None._")
    else:
        out.extend(_render_guided_find_markdown_lines(cert.guided_finds))

    out.extend(["", "## Empirical Properties", ""])
    if not cert.empirical:
        out.append("_None._")
    else:
        for item in cert.empirical:
            loc = f"line {item['line']}" if item.get("line") is not None else "program"
            out.append(f"- [{item.get('category', 'empirical')}] ({loc}) {item.get('claim', '')} — {item.get('detail', '')}")

    if cert.choices:
        out.extend(["", "## Choices Made On Purpose", "", "These are decisions, not guarantees.", ""])
        for item in cert.choices:
            out.append(f"- ({item['file']}, line {item['line']}) {item['sentence']}")

    if cert.open_questions:
        out.extend(["", "## Open Questions", ""])
        for item in cert.open_questions:
            out.append(f"- ({item['file']}, line {item['line']}) It is undecided whether {item['question']}.")

    out.extend(["", "## Declassification Ledger", ""])
    if not cert.declassifications:
        out.append("_None._")
    else:
        for d in cert.declassifications:
            loc = f"{d.get('file', cert.file)}, line {d['line']}" if d.get("line") is not None else d.get("file", cert.file)
            out.append(f'- `{d.get("name", "")}` ({loc}): "{d.get("reason", "")}"')

    return "\n".join(out) + "\n"


def _slugify(text):
    slug = re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")
    return slug or "action"


def _json_safe(value):
    if isinstance(value, Fraction):
        return int(value) if value.denominator == 1 else float(value)
    if isinstance(value, (int, float, bool, str)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, set):
        return sorted(_json_safe(v) for v in value)
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return str(value)


def _kind_ancestors(compiler, kind_key):
    chain = []
    cur = kind_key
    seen = set()
    while cur is not None and cur not in seen:
        seen.add(cur)
        chain.append(cur)
        K = compiler.kinds.get(cur)
        cur = K.parent if K is not None else None
    return chain


def _role_view_for(compiler, actor_key, kind_key):
    views = getattr(compiler, "role_views", None)
    if not views:
        return None
    for a_key in _kind_ancestors(compiler, actor_key):
        K_a = compiler.kinds.get(a_key)
        names = [a_key] + ([K_a.word.lower()] if K_a is not None else [])
        for aname in names:
            if (aname, kind_key) in views:
                return views[(aname, kind_key)]
            K_k = compiler.kinds.get(kind_key)
            if K_k is not None and (aname, K_k.word.lower()) in views:
                return views[(aname, K_k.word.lower())]
    return None


def _type_to_json_schema(compiler, type_, *, for_public_response=True, seen_kinds=None, actor_key=None):
    if seen_kinds is None:
        seen_kinds = frozenset()
    if type_ is None:
        return {"type": "object"}
    if is_opt(type_):
        inner = _type_to_json_schema(
            compiler, base(type_), for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
        )
        return {"anyOf": [inner, {"type": "null"}]}
    if is_list(type_):
        return {
            "type": "array",
            "items": _type_to_json_schema(
                compiler, item_type(type_), for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
            ),
        }
    if is_set(type_):
        return {
            "type": "array",
            "uniqueItems": True,
            "items": _type_to_json_schema(
                compiler, set_item_type(type_), for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
            ),
        }
    if is_map(type_):
        _, vtype = map_types(type_)
        return {
            "type": "object",
            "additionalProperties": _type_to_json_schema(
                compiler, vtype, for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
            ),
        }
    if type_ == "text":
        return {"type": "string"}
    if type_ == "number":
        return {"type": "number"}
    if _is_real_type(type_):
        return {"type": "number", "x-approximate": True}
    if type_ == "percent":
        return {"type": "number", "x-unit": "percent"}
    if type_ == "time":
        return {"type": "number", "x-unit": "seconds"}
    if type_ == "date":
        return {"type": "string", "format": "date"}
    if type_ == "yes or no":
        return {"type": "boolean"}
    if type_ == "money" or type_ in compiler.currencies:
        code = "USD" if type_ == "money" else type_
        return {"type": "number", "x-currency": code}
    if compiler.is_measure_type(type_):
        return {"type": "number", "x-unit": compiler.base_unit(type_)}
    if is_verb_type(type_):
        return {"type": "string", "description": compiler.type_text(type_)}
    if type_ in compiler.refinements:
        ref = compiler.refinements[type_]
        schema = _type_to_json_schema(
            compiler, ref.base_type, for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
        )
        if ref.whole and schema.get("type") == "number":
            schema["type"] = "integer"
        if ref.bounds is not None:
            lo, lo_inc, hi, hi_inc = ref.bounds if len(ref.bounds) == 4 else (ref.bounds[0], True, ref.bounds[1], True)
            if lo is not None:
                schema["minimum" if lo_inc else "exclusiveMinimum"] = _json_safe(lo)
            if hi is not None:
                schema["maximum" if hi_inc else "exclusiveMaximum"] = _json_safe(hi)
        if ref.finite_values:
            schema["enum"] = [_json_safe(v) for v in ref.finite_values]
        if ref.rule_text:
            schema["description"] = ref.rule_text
        if ref.pattern_ref is not None:
            schema["patternDescription"] = getattr(ref.pattern_ref, "looks", "")
        if ref.length_bounds is not None:
            lo, lo_inc, hi, hi_inc = (
                ref.length_bounds if len(ref.length_bounds) == 4
                else (ref.length_bounds[0], True, ref.length_bounds[1], True)
            )
            if lo is not None:
                schema["minLength"] = math.ceil(lo) if lo_inc else math.floor(lo) + 1
            if hi is not None:
                schema["maxLength"] = math.floor(hi) if hi_inc else math.ceil(hi) - 1
        if ref.length_values:
            schema["x-length-values"] = [int(v) for v in ref.length_values]
        return schema
    if type_ in compiler.choice_sets:
        cs = compiler.choice_sets[type_]
        choices = list(cs.displays or cs.choices)
        if not cs.payloads:
            return {"type": "string", "enum": choices}
        if type_ in seen_kinds:
            return {"type": "object", "title": cs.word}
        seen_kinds = seen_kinds | {type_}
        variants = []
        for choice_low, display in zip(cs.choices, choices):
            pfields = cs.payloads.get(choice_low, {})
            priv = cs.private_fields.get(choice_low, set())
            props = {"variant": {"type": "string", "enum": [display]}}
            req = ["variant"]
            for fname, ftype in pfields.items():
                is_priv = fname in priv
                if is_priv and for_public_response:
                    continue
                fschema = _type_to_json_schema(
                    compiler, ftype, for_public_response=for_public_response, seen_kinds=seen_kinds, actor_key=actor_key
                )
                if is_priv:
                    fschema["disclosed"] = False
                props[fname] = fschema
                if not is_opt(ftype):
                    req.append(fname)
            variants.append({"type": "object", "properties": props, "required": req})
        return {"oneOf": variants}
    if type_ in compiler.kinds:
        K = compiler.kinds[type_]
        if type_ in seen_kinds:
            return {"type": "object", "title": K.word}
        next_seen = seen_kinds | {type_}
        view = _role_view_for(compiler, actor_key, type_) if actor_key is not None else None
        allowed_fields = set(getattr(view, "shows", ())) if view is not None and getattr(view, "shows", None) is not None else None
        hidden_fields = set(getattr(view, "never_reveal", ())) if view is not None else set()
        props = {}
        req = []
        for fname, ftype in K.fields.items():
            is_priv = fname in K.private_fields or fname in hidden_fields
            if allowed_fields is not None and fname not in allowed_fields:
                continue
            if is_priv and for_public_response:
                continue
            fschema = _type_to_json_schema(
                compiler, ftype, for_public_response=for_public_response, seen_kinds=next_seen, actor_key=actor_key
            )
            if is_priv:
                fschema["disclosed"] = False
            props[fname] = fschema
            if not is_opt(ftype) and fname not in K.starts:
                req.append(fname)
        out = {"type": "object", "title": K.word, "properties": props}
        if req:
            out["required"] = req
        return out
    return {"type": "string", "description": str(type_)}


def _extract_clause_texts(clauses, fallback_line):
    texts = []
    for item in clauses or ():
        line = item[1] if isinstance(item, tuple) and len(item) >= 2 else None
        txt = _line_text(line)
        if txt:
            texts.append(txt)
    if not texts and fallback_line is not None:
        txt = _line_text(fallback_line)
        if txt:
            texts.append(txt)
    return texts


def _extract_authority_for_verb(compiler, verb_name):
    return authority_rules_for(compiler, verb_name)


def _actor_allowed_for_verb(compiler, actor_key, proc):
    if not _extract_authority_for_verb(compiler, proc.verb):
        return not getattr(proc, "needs_actor", False)
    return actor_may_call(compiler, actor_key, proc.verb)


def _item_guarantee_tier(item_line, cert, has_empirical=False):
    if has_empirical:
        return "empirical"
    lnum = _line_number(item_line)
    if lnum is None:
        return "unchecked"
    item_file = _line_file(item_line, cert.file)
    for e in cert.empirical:
        if e.get("line") == lnum and e.get("file") == item_file:
            return "empirical"
    for c in cert.conditional:
        if c.get("line") == lnum and c.get("file") == item_file:
            return "conditional"
    for u in cert.unconditional:
        if u.get("line") == lnum and u.get("file") == item_file:
            return "unconditional"
    return "unchecked"


def _format_changes_only(changes_only):
    if changes_only is None:
        return None
    out = []
    for entry in changes_only:
        if isinstance(entry, tuple):
            out.append(" ".join(str(getattr(x, "name", x)) for x in entry if x is not None))
        else:
            out.append(str(entry))
    return out


def _private_name_tokens(compiler):
    names = set()
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing":
            continue
        for fname in K.private_fields:
            names.add(fname.lower())
        for pname, prop in K.props.every():
            if getattr(prop, "protected", False):
                names.add(pname.lower())
    for binding in compiler.globals.names.values():
        if getattr(binding, "protected", False):
            names.add(binding.name.lower())
    return names


def _parse_fixed_usd(toks):
    if len(toks) == 1 and toks[0].kind == "MONEY" and toks[0].text.startswith("$"):
        return Fraction(toks[0].value)
    if (len(toks) == 2 and toks[0].kind == "NUMBER"
            and toks[1].kind == "WORD" and toks[1].low in ("usd", "dollar", "dollars")):
        return Fraction(toks[0].value)
    return None


def _expr_touches_private(toks, private_names):
    if any(tok.kind == "STRING" for tok in toks):
        return True
    if not private_names:
        return False
    words = [tok.low for tok in toks if tok.kind == "WORD"]
    for i in range(len(words)):
        for j in range(i + 1, min(len(words) + 1, i + 5)):
            if " ".join(words[i:j]) in private_names:
                return True
    return False


def _parse_spending_scope_line(line, compiler, actor_key, private_names):
    toks = [tok for tok in line.tokens if tok.kind != "END"]
    if (line.terminator != ":" or len(toks) < 5
            or not (toks[0].is_word("within") and toks[1].is_word("an")
                    and toks[2].is_word("allowance") and toks[3].is_word("of"))):
        return None
    body_toks = toks[4:]
    from_allowance = None
    expr_toks = body_toks
    allowances = getattr(compiler, "allowances", {}) or {}
    for idx in range(len(body_toks) - 1, 0, -1):
        if body_toks[idx].is_word("from") and all(t.kind == "WORD" for t in body_toks[idx + 1:]):
            cand = " ".join(t.low for t in body_toks[idx + 1:])
            if cand in allowances:
                from_allowance = cand
                expr_toks = body_toks[:idx]
                break
    fixed_amount = _parse_fixed_usd(expr_toks)
    if expr_toks:
        start_col = expr_toks[0].col
        last = expr_toks[-1]
        end_col = last.span_end if getattr(last, "span_end", None) is not None else last.col + len(last.text)
        raw_expr = line.text[start_col:end_col].strip()
    else:
        raw_expr = ""
    if fixed_amount is not None:
        disclosed = True
        limit_usd = _format_exact_amount(fixed_amount)
        expression = raw_expr
    else:
        disclosed = actor_key is None and not _expr_touches_private(expr_toks, private_names)
        limit_usd = None
        expression = raw_expr if disclosed else None
    from_limit = allowances[from_allowance].limit if from_allowance is not None else None
    return {
        "fixed_amount": fixed_amount,
        "limit_usd": limit_usd,
        "disclosed": disclosed,
        "expression": expression,
        "from_allowance": from_allowance,
        "from_limit": from_limit,
        "from_allowance_limit_usd": _format_exact_amount(from_limit) if from_limit is not None else None,
    }


def _called_verbs_in_lines(lines, user_verbs, allowed_verbs):
    found = []
    seen = set()

    def walk(seq):
        for ln in seq:
            toks = [tok for tok in ln.tokens if tok.kind != "END"]
            words = []
            for tok in toks:
                if tok.kind != "WORD":
                    break
                words.append(tok.low)
            for count in range(len(words), 0, -1):
                cand = " ".join(words[:count])
                if cand in user_verbs:
                    if (allowed_verbs is None or cand in allowed_verbs) and cand not in seen:
                        seen.add(cand)
                        found.append(cand)
                    break
            if ln.children:
                walk(ln.children)

    walk(lines)
    return found


def _collect_spending_scopes(
    lines,
    compiler,
    *,
    owner_kind,
    owner,
    actor_key,
    user_verbs,
    allowed_verbs,
    private_names,
    display_file,
    enclosing=(),
    skip_top_decls=False,
):
    scopes = []
    for ln in lines or ():
        toks = [tok for tok in ln.tokens if tok.kind != "END"]
        if skip_top_decls and toks:
            if toks[0].is_word("to"):
                continue
            if toks[0].is_word("whenever", "every") or (
                len(toks) >= 2 and toks[0].is_word("when") and ln.terminator == ":"
            ):
                scopes.extend(_collect_spending_scopes(
                    ln.children,
                    compiler,
                    owner_kind="reaction",
                    owner=f"reaction at line {ln.number}",
                    actor_key=actor_key,
                    user_verbs=user_verbs,
                    allowed_verbs=allowed_verbs,
                    private_names=private_names,
                    display_file=display_file,
                    enclosing=enclosing,
                    skip_top_decls=False,
                ))
                continue
        parsed = _parse_spending_scope_line(ln, compiler, actor_key, private_names)
        if parsed is not None:
            enclosing_fixed = [
                amount
                for parent in enclosing
                for amount in (parent["fixed_amount"], parent["from_limit"])
                if amount is not None
            ]
            all_fixed = list(enclosing_fixed)
            if parsed["fixed_amount"] is not None:
                all_fixed.append(parsed["fixed_amount"])
            if parsed["from_limit"] is not None:
                all_fixed.append(parsed["from_limit"])
            active_named = []
            for parent in enclosing:
                if parent["from_allowance"] and parent["from_allowance"] not in active_named:
                    active_named.append(parent["from_allowance"])
            if parsed["from_allowance"] and parsed["from_allowance"] not in active_named:
                active_named.append(parsed["from_allowance"])
            has_dynamic = parsed["fixed_amount"] is None or any(
                parent["fixed_amount"] is None for parent in enclosing
            )
            scope_line = _line_number(ln)
            scopes.append({
                "owner_kind": owner_kind,
                "owner": owner,
                "file": _line_file(ln, display_file),
                "line": scope_line,
                "end_line": _subtree_end_line(ln),
                "depth": len(enclosing) + 1,
                "parent_line": enclosing[-1]["line"] if enclosing else None,
                "disclosed": parsed["disclosed"],
                "expression": parsed["expression"],
                "limit_usd": parsed["limit_usd"],
                "has_dynamic_limit": has_dynamic,
                "from_allowance": parsed["from_allowance"],
                "from_allowance_limit_usd": parsed["from_allowance_limit_usd"],
                "active_named_allowances": active_named,
                "enclosing_limit_usd": _format_exact_amount(min(enclosing_fixed)) if enclosing_fixed else None,
                "effective_limit_usd": _format_exact_amount(min(all_fixed)) if all_fixed else None,
                "called_verbs": _called_verbs_in_lines(ln.children, user_verbs, allowed_verbs),
            })
            next_enclosing = (*enclosing, {
                "line": scope_line,
                "fixed_amount": parsed["fixed_amount"],
                "from_allowance": parsed["from_allowance"],
                "from_limit": parsed["from_limit"],
            })
            scopes.extend(_collect_spending_scopes(
                ln.children,
                compiler,
                owner_kind=owner_kind,
                owner=owner,
                actor_key=actor_key,
                user_verbs=user_verbs,
                allowed_verbs=allowed_verbs,
                private_names=private_names,
                display_file=display_file,
                enclosing=next_enclosing,
                skip_top_decls=False,
            ))
        elif ln.children:
            scopes.extend(_collect_spending_scopes(
                ln.children,
                compiler,
                owner_kind=owner_kind,
                owner=owner,
                actor_key=actor_key,
                user_verbs=user_verbs,
                allowed_verbs=allowed_verbs,
                private_names=private_names,
                display_file=display_file,
                enclosing=enclosing,
                skip_top_decls=False,
            ))
    return scopes


def _format_spending_scope_line(scope):
    if scope["disclosed"]:
        if scope["limit_usd"] is not None:
            head = f"within ${scope['limit_usd']} USD"
        else:
            head = f"within {scope['expression']}"
    else:
        head = "within a dynamic allowance (withheld)"
    if scope["from_allowance"]:
        head += f" from `{scope['from_allowance']}`"
        if scope["from_allowance_limit_usd"] is not None:
            head += f" (named cap ${scope['from_allowance_limit_usd']} USD)"
    notes = []
    if scope["enclosing_limit_usd"] is not None:
        notes.append(f"enclosing cap ${scope['enclosing_limit_usd']} USD")
    if scope["effective_limit_usd"] is not None:
        if scope["has_dynamic_limit"]:
            notes.append(f"bounded by fixed cap ${scope['effective_limit_usd']} USD")
        else:
            notes.append(f"effective cap ${scope['effective_limit_usd']} USD")
    if scope["called_verbs"]:
        notes.append("calls: " + ", ".join(scope["called_verbs"]))
    suffix = f" [{'; '.join(notes)}]" if notes else ""
    return f"{head}{suffix}"


def _find_kind_key(compiler, role_name):
    want = role_name.strip().lower()
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing":
            continue
        if k_key.lower() == want or K.word.lower() == want:
            return k_key
    return None


def _discover_roles(compiler, actor_key):
    if actor_key is not None:
        return [(compiler.kinds[actor_key].word, actor_key)]
    seed_kind_keys = set()
    view_only_roles = []
    seen_view_only = set()
    for rules in (getattr(compiler, "authority_rules", {}) or {}).values():
        for rule in rules:
            for ak in (getattr(rule, "actor_kinds", ()) or ()):
                found = _find_kind_key(compiler, str(ak))
                if found is not None:
                    seed_kind_keys.add(found)
            ak_one = getattr(rule, "actor_kind", None)
            if ak_one is not None:
                found = _find_kind_key(compiler, str(ak_one))
                if found is not None:
                    seed_kind_keys.add(found)
    for (_, _), view in getattr(compiler, "role_views", {}).items():
        if getattr(view.line, "library", None):
            continue
        found = _find_kind_key(compiler, view.role)
        if found is not None:
            seed_kind_keys.add(found)
        else:
            low = view.role.lower()
            if low not in seen_view_only:
                seen_view_only.add(low)
                view_only_roles.append(view.role)

    roles = []
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing" or getattr(K.line, "library", None):
            continue
        if seed_kind_keys.intersection(_kind_ancestors(compiler, k_key)):
            roles.append((K.word, k_key))
    for role_name in view_only_roles:
        roles.append((role_name, None))
    return roles


def _role_name_set(compiler, role_name, role_kind_key):
    names = {role_name.lower()}
    if role_kind_key is not None:
        for anc in _kind_ancestors(compiler, role_kind_key):
            names.add(str(anc).lower())
            K = compiler.kinds.get(anc)
            if K is not None:
                names.add(K.word.lower())
    return names


def _role_allows_verb(compiler, role_name, role_kind_key, shape):
    if role_kind_key is not None:
        return _actor_allowed_for_verb(compiler, role_kind_key, shape)
    rules = _extract_authority_for_verb(compiler, shape.verb)
    if not rules:
        return not getattr(shape, "needs_actor", False)
    names = {role_name.lower()}
    only_rules = [r for r in rules if getattr(r, "kind", None) == "only"]
    if only_rules and not any(
        names.intersection(str(a).lower() for a in (getattr(r, "actor_kinds", ()) or ()))
        for r in only_rules
    ):
        return False
    allow_rules = [r for r in rules if getattr(r, "kind", None) == "allow"]
    if allow_rules:
        if not any(getattr(r, "actor_kind", None) and str(r.actor_kind).lower() in names for r in allow_rules):
            return False
    elif not only_rules:
        return False
    if any(getattr(r, "kind", None) == "deny_all" and getattr(r, "cond_fn", None) is None for r in rules):
        return False
    return True


def _format_rule_text_safe(meta):
    if meta["private_condition"] or meta["rule"] == "withheld":
        return "A conditional rule depends on private information; its details are withheld."
    return meta["rule"]


def _refusal_reasons_for_verb(compiler, role_name, role_kind_key, shape):
    rules = _extract_authority_for_verb(compiler, shape.verb)
    names = _role_name_set(compiler, role_name, role_kind_key)
    reasons = []
    for r in rules:
        meta = authority_rule_metadata(r)
        if meta["kind"] == "deny_all" and not meta["conditional"]:
            reasons.append(_format_rule_text_safe(meta))
    only_rules = [r for r in rules if getattr(r, "kind", None) == "only"]
    for r in only_rules:
        actors = {str(a).lower() for a in (getattr(r, "actor_kinds", ()) or ())}
        if not names.intersection(actors):
            reasons.append(_format_rule_text_safe(authority_rule_metadata(r)))
    allow_rules = [r for r in rules if getattr(r, "kind", None) == "allow"]
    if allow_rules and not any(
        getattr(r, "actor_kind", None) and str(r.actor_kind).lower() in names for r in allow_rules
    ):
        public_allows = [
            _format_rule_text_safe(authority_rule_metadata(r))
            for r in allow_rules
        ]
        reasons.extend(public_allows)
    if not reasons:
        if getattr(shape, "needs_actor", False) and not rules:
            reasons.append("This verb requires an actor, and no authority rule permits this role.")
        else:
            reasons.append("Not permitted by this verb's authority rules.")
    return list(dict.fromkeys(reasons))


def _conditional_refusals_for_verb(compiler, role_name, role_kind_key, shape):
    rules = _extract_authority_for_verb(compiler, shape.verb)
    names = _role_name_set(compiler, role_name, role_kind_key)
    refusals = []
    for r in rules:
        meta = authority_rule_metadata(r)
        if meta["kind"] == "deny_all" and meta["conditional"]:
            refusals.append({
                "verb": shape.verb,
                "usage": shape.usage(),
                "kind": "deny_all",
                "private_condition": meta["private_condition"],
                "reason": _format_rule_text_safe(meta),
            })
        elif meta["kind"] == "deny_model":
            refusals.append({
                "verb": shape.verb,
                "usage": shape.usage(),
                "kind": "deny_model",
                "private_condition": meta["private_condition"],
                "reason": _format_rule_text_safe(meta),
            })
        elif meta["kind"] in ("allow", "only") and meta["conditional"]:
            actors = {str(a).lower() for a in meta["actors"]}
            if names.intersection(actors):
                reason = (
                    "A conditional rule depends on private information; its details are withheld."
                    if meta["private_condition"]
                    else f'Refused unless {meta["condition"]}.'
                )
                refusals.append({
                    "verb": shape.verb,
                    "usage": shape.usage(),
                    "kind": meta["kind"],
                    "private_condition": meta["private_condition"],
                    "reason": reason,
                })
    return refusals


def _build_role_entry(compiler, role_name, role_kind_key, verb_entries_by_id, all_shapes, *, redact_for_actor):
    may_do = []
    refused_verbs = []
    withheld_verbs = 0
    conditional_refusals = []
    for shape in all_shapes:
        if _role_allows_verb(compiler, role_name, role_kind_key, shape):
            entry = verb_entries_by_id[id(shape)]
            conds = _conditional_refusals_for_verb(compiler, role_name, role_kind_key, shape)
            conditional_refusals.extend(conds)
            may_do.append({
                "verb": entry["verb"],
                "usage": entry["usage"],
                "line": entry["line"],
                "conditional": bool(conds),
                "authority": entry["authority"],
                "preconditions": entry["preconditions"],
                "postconditions": entry["postconditions"],
                "changes_only": entry["changes_only"],
                "never_fails": entry["never_fails"],
                "actual_effects": entry["actual_effects"],
                "allowance": entry["allowance"],
                "spending_scopes": entry["spending_scopes"],
                "guarantee_tier": entry["guarantee_tier"],
            })
        elif redact_for_actor:
            withheld_verbs += 1
        else:
            refused_verbs.append({
                "verb": shape.verb,
                "usage": shape.usage(),
                "line": _line_number(shape.line),
                "reasons": _refusal_reasons_for_verb(compiler, role_name, role_kind_key, shape),
            })

    may_see = []
    non_disclosure = []
    views = getattr(compiler, "role_views", {}) or {}
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing" or getattr(K.line, "library", None):
            continue
        view = (
            _role_view_for(compiler, role_kind_key, k_key)
            if role_kind_key is not None
            else views.get((role_name.lower(), k_key))
        )
        if view is None or getattr(view.line, "library", None):
            continue
        conf_shown = [] if redact_for_actor else confidential_shown(compiler, view)
        may_see.append({
            "kind": K.word,
            "view_role": view.role,
            "inherited_from": view.role if view.role.lower() != role_name.lower() else None,
            "shows": list(view.shows),
            "confidential_shown": conf_shown,
            "never_reveal_count": len(view.never_reveal),
        })
        if view.never_reveal:
            if redact_for_actor:
                non_disclosure.append({
                    "kind": K.word,
                    "view_role": view.role,
                    "count": len(view.never_reveal),
                    "details": "withheld",
                })
            else:
                non_disclosure.append({
                    "kind": K.word,
                    "view_role": view.role,
                    "properties": list(view.never_reveal),
                })

    parent_word = None
    if role_kind_key is not None and role_kind_key in compiler.kinds:
        p = compiler.kinds[role_kind_key].parent
        if p in compiler.kinds:
            parent_word = compiler.kinds[p].word

    return {
        "role": role_name,
        "parent": parent_word,
        "may_do": may_do,
        "may_see": may_see,
        "refused": {
            "verbs": refused_verbs,
            "withheld_verb_count": withheld_verbs,
            "conditional_refusals": conditional_refusals,
            "non_disclosure": non_disclosure,
        },
    }


def _render_role_markdown_lines(role_entry, topics=("do", "see", "refuse")):
    parent_s = f" (kind of {role_entry['parent']})" if role_entry.get("parent") else ""
    out = [f"### {role_entry['role']}{parent_s}"]
    if "do" in topics:
        out.append("- **May do:**")
        if not role_entry["may_do"]:
            out.append("  - _Nothing permitted._")
        else:
            for item in role_entry["may_do"]:
                details = [f"tier: {item['guarantee_tier']}"]
                if item["preconditions"]:
                    details.append("when: " + "; ".join(item["preconditions"]))
                if item["postconditions"]:
                    details.append("guarantees: " + "; ".join(item["postconditions"]))
                if item["changes_only"] is not None:
                    details.append("changes only: " + (", ".join(item["changes_only"]) or "nothing"))
                if item["never_fails"]:
                    details.append("never fails")
                allowance = item["allowance"]
                if allowance["declared"]:
                    if allowance["disclosed"]:
                        if allowance["fixed_amount_usd"] is not None:
                            details.append(f"spends ${allowance['fixed_amount_usd']} USD")
                        else:
                            details.append(f"spends {allowance['expression']}")
                    else:
                        details.append("spend withheld")
                for scope in item["spending_scopes"]:
                    details.append(_format_spending_scope_line(scope))
                out.append(f"  - `{item['usage']}` ({'; '.join(details)})")
    if "see" in topics:
        out.append("- **May see:**")
        if not role_entry["may_see"]:
            out.append("  - _No role views declared._")
        else:
            for view in role_entry["may_see"]:
                via = f" (inherited from {view['inherited_from']})" if view.get("inherited_from") else ""
                conf = (
                    f" [stays confidential: {', '.join(view['confidential_shown'])}]"
                    if view.get("confidential_shown") else ""
                )
                out.append(f"  - `{view['kind']}` via {view['view_role']} view{via}: {', '.join(view['shows'])}{conf}")
    if "refuse" in topics:
        refused = role_entry["refused"]
        out.append("- **Refused:**")
        withheld = refused["withheld_verb_count"]
        has_any = bool(refused["verbs"] or withheld or refused["conditional_refusals"] or refused["non_disclosure"])
        if not has_any:
            out.append("  - _None._")
        else:
            for item in refused["verbs"]:
                out.append(f"  - Verb `{item['usage']}` — " + " ".join(item["reasons"]))
            if withheld:
                out.append(f"  - {withheld} other {'verb is' if withheld == 1 else 'verbs are'} not permitted (names withheld).")
            for item in refused["conditional_refusals"]:
                out.append(f"  - Conditional refusal on `{item['usage']}` — {item['reason']}")
            for item in refused["non_disclosure"]:
                if "properties" in item:
                    out.append(
                        f"  - View of `{item['kind']}` may never reveal: "
                        + ", ".join(item["properties"])
                    )
                else:
                    noun = "rule" if item["count"] == 1 else "rules"
                    out.append(
                        f"  - View of `{item['kind']}` has {item['count']} non-disclosure {noun} (details withheld)."
                    )
    out.append("")
    return out


def _describe_model(source, folder=None, name=None, actor=None, eval_summary=None):
    results, proved_rules, compiler = prove_source(source, folder=folder, name=name)
    cert = build_certificate(
        source, folder=folder, name=name, eval_summary=eval_summary, proved=(results, proved_rules, compiler)
    )
    display_file = PureWindowsPath(name or getattr(compiler.main, "file", None) or "<program>").name
    actor_key = None
    actor_word = None
    if actor is not None:
        want = actor.strip().lower()
        for k_key, K in compiler.kinds.items():
            if k_key == "\0thing":
                continue
            if K.word.lower() == want or k_key.lower() == want:
                actor_key = k_key
                actor_word = K.word
                break
        if actor_key is None:
            raise EnglishError(f'This program has no actor kind called "{actor}".', teach="unknown_kind")

    kinds_info = []
    for k_key, K in compiler.kinds.items():
        if (k_key in ("\0thing", EXPLANATION_KIND) or k_key.startswith(("\0forecast:", "\0recommendation:"))
                or getattr(K.line, "library", None)):
            continue
        view = _role_view_for(compiler, actor_key, k_key) if actor_key is not None else None
        allowed_fields = set(getattr(view, "shows", ())) if view is not None and getattr(view, "shows", None) is not None else None
        hidden_fields = set(getattr(view, "never_reveal", ())) if view is not None else set()
        fields_info = []
        for fname, ftype in K.fields.items():
            if allowed_fields is not None and fname not in allowed_fields:
                continue
            is_priv = fname in K.private_fields or fname in hidden_fields
            if actor_key is not None and is_priv:
                continue
            fentry = {
                "name": fname,
                "type": compiler.type_text(ftype),
                "private": is_priv,
                "disclosed": not is_priv,
                "permanent": fname in K.permanent_fields,
                "schema": ({"disclosed": False} if is_priv else _type_to_json_schema(
                    compiler, ftype, for_public_response=True, actor_key=actor_key
                )),
            }
            fields_info.append(fentry)
        props_info = []
        for pname, prop in K.props.every():
            if getattr(prop.unit, "kind", None) == "library":
                continue
            if allowed_fields is not None and pname not in allowed_fields:
                continue
            is_priv = bool(prop.protected) or pname in hidden_fields
            if actor_key is not None and is_priv:
                continue
            props_info.append({
                "name": pname,
                "type": compiler.type_text(prop.type),
                "private": is_priv,
                "disclosed": not is_priv,
            })
        adjs_info = [
            {"name": aname, "stored": bool(adj.stored)}
            for aname, adj in K.adjectives.every()
            if not getattr(adj.line, "library", None)
            and (allowed_fields is None or aname in allowed_fields)
        ]
        rules_info = [
            {
                "text": "withheld" if getattr(r, "has_private_dep", False) else r.text,
                "private_dependency": bool(getattr(r, "has_private_dep", False)),
                "provably": bool(r.provably),
                "line": _line_number(r.line),
            }
            for r in [*K.rules, *K.history_rules]
            if not getattr(r.line, "library", None)
        ]
        lifecycle = getattr(K, "lifecycle", None)
        kentry = {
            "name": K.word,
            "plural": K.plural,
            "parent": compiler.kinds[K.parent].word if K.parent in compiler.kinds else None,
            "is_record": bool(K.is_record),
            "fields": fields_info,
            "computed_properties": props_info,
            "adjectives": adjs_info,
            "rules": rules_info,
        }
        if lifecycle is not None:
            kentry["lifecycle"] = _json_safe(lifecycle)
        kinds_info.append(kentry)

    choice_sets_info = []
    for cs in compiler.choice_sets.values():
        if getattr(cs.line, "library", None):
            continue
        cs_entry = {
            "name": cs.word,
            "choices": list(cs.displays or cs.choices),
            "has_payloads": bool(cs.payloads),
        }
        lifecycle = getattr(cs, "lifecycle", None)
        if lifecycle is not None:
            cs_entry["lifecycle"] = _json_safe(lifecycle)
        choice_sets_info.append(cs_entry)

    refinements_info = []
    for ref in compiler.refinements.values():
        if getattr(ref.line, "library", None):
            continue
        refinements_info.append({
            "name": ref.word,
            "base_type": compiler.type_text(ref.base_type),
            "whole": bool(ref.whole),
            "rule": ref.rule_text,
            "bounds": _json_safe(ref.bounds) if ref.bounds is not None else None,
            "schema": _type_to_json_schema(compiler, ref.name, for_public_response=True, actor_key=actor_key),
        })

    private_names = _private_name_tokens(compiler)
    all_shapes = []
    seen_procs = set()
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) in seen_procs or shape.unit is None or getattr(shape.line, "library", None):
                continue
            seen_procs.add(id(shape))
            all_shapes.append(shape)
    user_verbs = {shape.verb.lower() for shape in all_shapes}
    allowed_verbs = (
        {shape.verb.lower() for shape in all_shapes if _actor_allowed_for_verb(compiler, actor_key, shape)}
        if actor_key is not None else None
    )

    verbs_info = []
    verb_entries_by_id = {}
    all_spending_scopes = []
    for shape in all_shapes:
        allowed_here = actor_key is None or _actor_allowed_for_verb(compiler, actor_key, shape)
        params_info = []
        for p in shape.params:
            params_info.append({
                "name": p.name,
                "prep": p.prep,
                "type": compiler.type_text(p.type),
                "required": not is_opt(p.type),
                "schema": _type_to_json_schema(compiler, p.type, for_public_response=True, actor_key=actor_key),
            })
        auth = _extract_authority_for_verb(compiler, shape.verb)
        spend = getattr(shape, "spends_expr", None)
        spend_private = bool(spend is not None and getattr(spend, "protected", False))
        spend_disclosed = spend is not None and not (actor_key is not None and (spend_private or not spend.literal))
        allowance_info = {
            "declared": spend is not None,
            "disclosed": spend is None or spend_disclosed,
            "expression": (
                getattr(spend, "text", "") if spend_disclosed
                else None
            ),
            "fixed_amount_usd": None,
            "basis": "This verb spends" if spend_disclosed else None,
        }
        if spend is not None and spend.literal and spend_disclosed:
            amount = Fraction(spend.fn(None))
            allowance_info["fixed_amount_usd"] = _format_exact_amount(amount)
        verb_scopes = _collect_spending_scopes(
            getattr(shape.line, "children", ()),
            compiler,
            owner_kind="verb",
            owner=shape.verb,
            actor_key=actor_key,
            user_verbs=user_verbs,
            allowed_verbs=allowed_verbs,
            private_names=private_names,
            display_file=display_file,
        )
        has_ai = any(e in (shape.actual_effects or {}) for e in ("model", "judge", "web"))
        tier = _item_guarantee_tier(shape.post_line or shape.never_fails_line or shape.line, cert, has_empirical=has_ai)
        purpose = compiler.intents.get(shape.verb)
        entry = {
            "verb": shape.verb,
            "usage": shape.usage(),
            "line": _line_number(shape.line),
            "params": params_info,
            "return_type": compiler.type_text(shape.return_type) if shape.return_type else None,
            "return_schema": (
                _type_to_json_schema(compiler, shape.return_type, for_public_response=True, actor_key=actor_key)
                if shape.return_type and not shape.returns_protected
                else None
            ),
            "returns_protected": bool(shape.returns_protected),
            "preconditions": _extract_clause_texts(shape.pre_clauses, shape.pre_line),
            "postconditions": _extract_clause_texts(shape.post_clauses, shape.post_line),
            "changes_only": _format_changes_only(shape.changes_only),
            "never_fails": shape.never_fails_line is not None,
            "purpose": purpose.purpose if purpose is not None else None,
            "review_notes": [cap(note) + "." for note, _ in shape.review_notes],
            "may_effects": sorted(shape.may_effects) if shape.may_effects else [],
            "forbid_effects": sorted(shape.forbid_effects) if shape.forbid_effects else [],
            "actual_effects": sorted((shape.actual_effects or {}).keys()),
            "needs_actor": bool(getattr(shape, "needs_actor", False)),
            "authority": [authority_rule_metadata(a) for a in auth],
            "allowance": allowance_info,
            "spending_scopes": verb_scopes,
            "guarantee_tier": tier,
        }
        verb_entries_by_id[id(shape)] = entry
        if allowed_here:
            verbs_info.append(entry)
            all_spending_scopes.extend(verb_scopes)

    workouts_info = []
    for _, w in compiler.workouts.every():
        if w.unit is None or getattr(w.line, "library", None):
            continue
        if actor_key is not None and getattr(w, "needs_actor", False):
            continue
        params_info = []
        for p in w.params:
            params_info.append({
                "name": p.name,
                "prep": p.prep,
                "type": compiler.type_text(p.type),
                "required": not is_opt(p.type),
                "schema": _type_to_json_schema(compiler, p.type, for_public_response=True, actor_key=actor_key),
            })
        workout_scopes = _collect_spending_scopes(
            getattr(w.line, "children", ()),
            compiler,
            owner_kind="workout",
            owner=w.name,
            actor_key=actor_key,
            user_verbs=user_verbs,
            allowed_verbs=allowed_verbs,
            private_names=private_names,
            display_file=display_file,
        )
        all_spending_scopes.extend(workout_scopes)
        has_ai = bool(w.asks) or any(e in (w.actual_effects or {}) for e in ("model", "judge", "web"))
        tier = _item_guarantee_tier(w.post_line or w.never_fails_line or w.line, cert, has_empirical=has_ai)
        workouts_info.append({
            "name": w.name,
            "usage": w.usage(),
            "line": _line_number(w.line),
            "params": params_info,
            "return_type": compiler.type_text(w.type),
            "return_schema": (
                _type_to_json_schema(compiler, w.type, for_public_response=True, actor_key=actor_key)
                if not w.returns_protected
                else None
            ),
            "returns_protected": bool(w.returns_protected),
            "preconditions": _extract_clause_texts(w.pre_clauses, w.pre_line),
            "postconditions": _extract_clause_texts(w.post_clauses, w.post_line),
            "actual_effects": sorted((w.actual_effects or {}).keys()),
            "needs_actor": bool(getattr(w, "needs_actor", False)),
            "never_fails": w.never_fails_line is not None,
            "asks_model": bool(w.asks),
            "spending_scopes": workout_scopes,
            "guarantee_tier": tier,
        })

    main_lines, _ = read_with_reasons(source, compiler.main)
    all_spending_scopes.extend(_collect_spending_scopes(
        main_lines,
        compiler,
        owner_kind="program",
        owner=None,
        actor_key=actor_key,
        user_verbs=user_verbs,
        allowed_verbs=allowed_verbs,
        private_names=private_names,
        display_file=display_file,
        skip_top_decls=True,
    ))
    seen_chapter_units = {id(compiler.main)}
    for ch_key, unit in getattr(compiler, "chapters", {}).items():
        if id(unit) in seen_chapter_units or getattr(unit, "kind", None) == "library":
            continue
        seen_chapter_units.add(id(unit))
        ch_text = getattr(unit, "source", None)
        if ch_text is None:
            try:
                ch_text = compiler.chapter_text(Path(ch_key))
            except OSError:
                continue
        all_spending_scopes.extend(_collect_spending_scopes(
            read_with_reasons(ch_text, unit)[0],
            compiler,
            owner_kind="program",
            owner=getattr(unit, "file", None) or getattr(unit, "name", None),
            actor_key=actor_key,
            user_verbs=user_verbs,
            allowed_verbs=allowed_verbs,
            private_names=private_names,
            display_file=display_file,
            skip_top_decls=True,
        ))

    role_views = []
    actor_roles = set()
    if actor_key is not None:
        for actor_ancestor in _kind_ancestors(compiler, actor_key):
            actor_roles.add(actor_ancestor.lower())
            ancestor_kind = compiler.kinds.get(actor_ancestor)
            if ancestor_kind is not None:
                actor_roles.add(ancestor_kind.word.lower())
    for (_, kind_key), view in getattr(compiler, "role_views", {}).items():
        kind = compiler.kinds.get(kind_key)
        if kind is None or getattr(view.line, "library", None):
            continue
        if actor_roles and view.role.lower() not in actor_roles:
            continue
        role_views.append({
            "role": view.role,
            "kind": kind.word,
            "shows": list(view.shows),
            "never_reveal_count": len(view.never_reveal),
        })

    roles_info = [
        _build_role_entry(
            compiler,
            role_name,
            role_kind_key,
            verb_entries_by_id,
            all_shapes,
            redact_for_actor=(actor_key is not None),
        )
        for role_name, role_kind_key in _discover_roles(compiler, actor_key)
    ]

    concepts_info = (
        _taught_concept_records(compiler, display_file, eval_summary, redact_subjects=True)
        if actor_key is not None else cert.concepts
    )

    info = {
        "file": display_file,
        "ast_sha256": cert.ast_sha256,
        "actor": actor_word,
        "kinds": kinds_info,
        "role_views": role_views,
        "roles": roles_info,
        "choice_sets": choice_sets_info,
        "refinements": refinements_info,
        "verbs": verbs_info,
        "allowances": [
            {"name": allowance.name, "limit_usd": _format_exact_amount(allowance.limit), "line": _line_number(allowance.line)}
            for allowance in getattr(compiler, "allowances", {}).values()
        ],
        "spending_scopes": all_spending_scopes,
        "workouts": workouts_info,
        "concepts": concepts_info,
        "guided_finds": cert.guided_finds,
        "guarantees": {
            "unconditional": len(cert.unconditional),
            "conditional": len(cert.conditional),
            "empirical": len(cert.empirical),
            "declassifications": len(cert.declassifications),
        },
    }
    open_places = [{"place": choice.place, "file": choice.unit.file, "line": choice.line.number,
                    "sentence": choice.sentence} for choice in _choices.chosen(compiler) if choice.shape == "reach"]
    if open_places:
        info["open_places"] = open_places
    if actor_key is None:
        info["words"] = program_words(compiler, source, display_file)
    return info, compiler, cert, actor_key, verb_entries_by_id, all_shapes


def _render_describe_markdown(info):
    out = [
        f"# Program Description: `{info['file']}`",
        "",
        f"- Program digest (SHA-256): `{info['ast_sha256']}`",
    ]
    if info["actor"]:
        out.append(f"- Filtered for actor: `{info['actor']}`")
    g = info["guarantees"]
    out.append(
        f"- Guarantees: {g['unconditional']} unconditional, {g['conditional']} conditional, "
        f"{g['empirical']} empirical, {g['declassifications']} releases"
    )
    out.extend(["", "## Kinds", ""])
    if not info["kinds"]:
        out.append("_None._")
    else:
        for k in info["kinds"]:
            parent_s = f" (kind of {k['parent']})" if k["parent"] else ""
            out.append(f"### {k['name']}{parent_s}")
            for f in k["fields"]:
                priv_s = " [not disclosed]" if not f["disclosed"] else ""
                out.append(f"- `{f['name']}` ({f['type']}){priv_s}")
            for r in k["rules"]:
                out.append(f"- Rule: {r['text']}")
            out.append("")

    out.extend(["## Role Views", ""])
    if not info["role_views"]:
        out.append("_None._")
    else:
        for view in info["role_views"]:
            out.append(
                f"- {view['role']} view of {view['kind']} shows: "
                + ", ".join(view["shows"])
                + "."
            )

    if info.get("roles"):
        out.extend(["", "## Roles", ""])
        for role_entry in info["roles"]:
            out.extend(_render_role_markdown_lines(role_entry))

    out.extend(["## Verbs", ""])
    if not info["verbs"]:
        out.append("_None._")
    else:
        for v in info["verbs"]:
            out.append(f"### `{v['usage']}`")
            if v["purpose"]:
                out.append(f"- Purpose: {v['purpose']}")
            out.append(f"- Guarantee tier: {v['guarantee_tier']}")
            for authority in v["authority"]:
                if authority["rule"] == "withheld":
                    out.append("- Authority: a conditional rule depends on private information; its details are withheld.")
                else:
                    out.append(f"- Authority: {authority['rule']}")
            if v["preconditions"]:
                out.append("- Preconditions: " + "; ".join(v["preconditions"]))
            if v["postconditions"]:
                out.append("- Postconditions: " + "; ".join(v["postconditions"]))
            if v["changes_only"] is not None:
                out.append("- Changes only: " + (", ".join(v["changes_only"]) or "nothing"))
            if v["never_fails"]:
                out.append("- Never fails: yes")
            if v["review_notes"]:
                out.append("- For a person to check: " + " ".join(v["review_notes"]))
            if v["actual_effects"]:
                out.append("- Effects: " + ", ".join(v["actual_effects"]))
            allowance = v["allowance"]
            if allowance["declared"]:
                if allowance["disclosed"]:
                    if allowance["fixed_amount_usd"] is not None:
                        out.append(f"- Each call spends ${allowance['fixed_amount_usd']} USD.")
                    else:
                        out.append(f"- Declared spend: {allowance['expression']}")
                else:
                    out.append("- Declared spend: withheld")
            for scope in v.get("spending_scopes") or ():
                out.append(f"- Spending scope (line {scope['line']}): {_format_spending_scope_line(scope)}")
            out.append("")

    out.extend(["## Named Allowances", ""])
    if not info["allowances"]:
        out.append("_None._")
    else:
        for allowance in info["allowances"]:
            out.append(f"- `{allowance['name']}`: ${allowance['limit_usd']} USD")

    if info.get("spending_scopes"):
        out.extend(["", "## Spending Scopes", ""])
        for scope in info["spending_scopes"]:
            loc = (
                f"{scope['owner_kind']} `{scope['owner']}`"
                if scope["owner"] else scope["owner_kind"]
            )
            span = (
                f"lines {scope['line']}..{scope['end_line']}"
                if scope["end_line"] and scope["end_line"] != scope["line"]
                else f"line {scope['line']}"
            )
            indent = "  " * max(0, scope["depth"] - 1)
            out.append(f"{indent}- {loc} ({span}): {_format_spending_scope_line(scope)}")

    out.extend(["", "## Worked-Out Values", ""])
    if not info["workouts"]:
        out.append("_None._")
    else:
        for w in info["workouts"]:
            out.append(f"### `{w['usage']}` -> `{w['return_type']}`")
            out.append(f"- Guarantee tier: {w['guarantee_tier']}")
            if w["preconditions"]:
                out.append("- Preconditions: " + "; ".join(w["preconditions"]))
            if w["postconditions"]:
                out.append("- Postconditions: " + "; ".join(w["postconditions"]))
            if w["never_fails"]:
                out.append("- Never fails: yes")
            for scope in w.get("spending_scopes") or ():
                out.append(f"- Spending scope (line {scope['line']}): {_format_spending_scope_line(scope)}")
            out.append("")

    if info.get("concepts"):
        out.extend(["", "## Taught Concepts", ""])
        out.extend(_render_concept_markdown_lines(info["concepts"]))

    if info.get("guided_finds"):
        out.extend(["", "## Guided Searches", ""])
        out.extend(_render_guided_find_markdown_lines(info["guided_finds"]))

    if info.get("open_places"):
        out.extend(["", "## Places That Don't Ask Who Is There", ""])
        for item in info["open_places"]:
            out.append(f"- ({item['file']}, line {item['line']}) {item['sentence']}")

    if info.get("words"):
        out.extend(["", "## Words", "", "Every word the program defines, where it is defined, and what each verb "
                    "and each reaction changes.",
                    "", *word_lines(info["words"])])

    return "\n".join(out).rstrip() + "\n"


def _render_describe_openapi(info, compiler, actor_key):
    schemas = {}
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing" or getattr(K.line, "library", None):
            continue
        schemas[K.word] = _type_to_json_schema(compiler, k_key, for_public_response=True, actor_key=actor_key)
    for cs in compiler.choice_sets.values():
        if getattr(cs.line, "library", None):
            continue
        schemas[cs.word] = _type_to_json_schema(compiler, cs.name, for_public_response=True, actor_key=actor_key)
    for ref in compiler.refinements.values():
        if getattr(ref.line, "library", None):
            continue
        schemas[ref.word] = _type_to_json_schema(compiler, ref.name, for_public_response=True, actor_key=actor_key)

    paths = {}
    for v in info["verbs"]:
        op_id = f"verb_{_slugify(v['verb'])}"
        path_key = f"/verbs/{_slugify(v['verb'])}"
        if path_key in paths:
            suffix = "_".join(_slugify(p["name"]) for p in v["params"]) or str(v["line"] or "alt")
            path_key = f"{path_key}_{suffix}"
            op_id = f"{op_id}_{suffix}"
        req_props = {}
        req_names = []
        for p in v["params"]:
            req_props[p["name"]] = p["schema"]
            if p["required"]:
                req_names.append(p["name"])
        resp_schema = (
            v["return_schema"]
            if v["return_schema"] is not None
            else ({"type": "object", "properties": {"disclosed": {"type": "boolean", "enum": [False]}}}
                  if v["returns_protected"]
                  else {"type": "object", "properties": {"ok": {"type": "boolean"}}})
        )
        paths[path_key] = {
            "post": {
                "operationId": op_id,
                "summary": v["usage"],
                "x-guarantee-tier": v["guarantee_tier"],
                "x-never-fails": v["never_fails"],
                "x-preconditions": v["preconditions"],
                "x-postconditions": v["postconditions"],
                "x-changes-only": v["changes_only"],
                "x-may-effects": v["may_effects"],
                "x-forbid-effects": v["forbid_effects"],
                "x-actual-effects": v["actual_effects"],
                "x-needs-actor": v["needs_actor"],
                "x-authority": v["authority"],
                "x-allowance": v["allowance"],
                "x-spending-scopes": v["spending_scopes"],
                "requestBody": {
                    "required": bool(req_names),
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": req_props,
                                "required": req_names,
                            }
                        }
                    },
                },
                "responses": {
                    "200": {
                        "description": "Completed action",
                        "content": {"application/json": {"schema": resp_schema}},
                    }
                },
            }
        }
    for w in info["workouts"]:
        op_id = f"value_{_slugify(w['name'])}"
        path_key = f"/values/{_slugify(w['name'])}"
        req_props = {}
        req_names = []
        for p in w["params"]:
            req_props[p["name"]] = p["schema"]
            if p["required"]:
                req_names.append(p["name"])
        resp_schema = (
            {"type": "object", "properties": {"result": w["return_schema"]}, "required": ["result"]}
            if w["return_schema"] is not None
            else {"type": "object", "properties": {"disclosed": {"type": "boolean", "enum": [False]}}}
        )
        paths[path_key] = {
            "post": {
                "operationId": op_id,
                "summary": w["usage"],
                "x-guarantee-tier": w["guarantee_tier"],
                "x-never-fails": w["never_fails"],
                "x-preconditions": w["preconditions"],
                "x-postconditions": w["postconditions"],
                "x-actual-effects": w["actual_effects"],
                "x-needs-actor": w["needs_actor"],
                "x-spending-scopes": w["spending_scopes"],
                "requestBody": {
                    "required": bool(req_names),
                    "content": {
                        "application/json": {
                            "schema": {
                                "type": "object",
                                "properties": req_props,
                                "required": req_names,
                            }
                        }
                    },
                },
                "responses": {
                    "200": {
                        "description": "Computed answer",
                        "content": {"application/json": {"schema": resp_schema}},
                    }
                },
            }
        }

    doc = {
        "openapi": "3.1.0",
        "info": {
            "title": info["file"],
            "version": "1.0.0",
            "x-ast-sha256": info["ast_sha256"],
        },
        "x-allowances": info["allowances"],
        "x-spending-scopes": info["spending_scopes"],
        "x-roles": info["roles"],
        "x-concepts": info["concepts"],
        "paths": paths,
        "components": {"schemas": schemas},
    }
    return json.dumps(doc, indent=2, ensure_ascii=False)


def _render_describe_mcp(info):
    tools = []
    used_names = set()
    for v in info["verbs"]:
        tname = _slugify(v["verb"])
        if tname in used_names:
            tname = f"{tname}_{v['line'] or len(tools)}"
        used_names.add(tname)
        props = {p["name"]: p["schema"] for p in v["params"]}
        req = [p["name"] for p in v["params"] if p["required"]]
        tool = {
            "name": tname,
            "description": v["usage"],
            "inputSchema": {
                "type": "object",
                "properties": props,
                "required": req,
            },
            "annotations": {
                "readOnlyHint": v["changes_only"] == [] and not v["actual_effects"],
                "guaranteeTier": v["guarantee_tier"],
                "preconditions": v["preconditions"],
                "postconditions": v["postconditions"],
                "changesOnly": v["changes_only"],
                "neverFails": v["never_fails"],
                "effects": v["actual_effects"],
                "mayEffects": v["may_effects"],
                "forbidEffects": v["forbid_effects"],
                "needsActor": v["needs_actor"],
                "authority": v["authority"],
                "allowance": v["allowance"],
                "spendingScopes": v["spending_scopes"],
            },
        }
        if v["return_schema"] is not None:
            tool["outputSchema"] = v["return_schema"]
        elif v["returns_protected"]:
            tool["annotations"]["disclosed"] = False
        tools.append(tool)

    for w in info["workouts"]:
        tname = f"work_out_{_slugify(w['name'])}"
        if tname in used_names:
            tname = f"{tname}_{w['line'] or len(tools)}"
        used_names.add(tname)
        props = {p["name"]: p["schema"] for p in w["params"]}
        req = [p["name"] for p in w["params"] if p["required"]]
        tool = {
            "name": tname,
            "description": w["usage"],
            "inputSchema": {
                "type": "object",
                "properties": props,
                "required": req,
            },
            "annotations": {
                "readOnlyHint": True,
                "guaranteeTier": w["guarantee_tier"],
                "preconditions": w["preconditions"],
                "postconditions": w["postconditions"],
                "neverFails": w["never_fails"],
                "asksModel": w["asks_model"],
                "effects": w["actual_effects"],
                "needsActor": w["needs_actor"],
            },
        }
        if w["return_schema"] is not None:
            tool["outputSchema"] = w["return_schema"]
        elif w["returns_protected"]:
            tool["annotations"]["disclosed"] = False
        tools.append(tool)

    return json.dumps({
        "file": info["file"],
        "ast_sha256": info["ast_sha256"],
        "allowances": info["allowances"],
        "spendingScopes": info["spending_scopes"],
        "roles": info["roles"],
        "concepts": info["concepts"],
        "tools": tools,
    }, indent=2, ensure_ascii=False)


def _parse_role_question(question, compiler, known_roles):
    raw = str(question or "").strip()
    if not raw:
        raise EnglishError("Ask a non-empty question about a role.", teach="sentence_form")
    cleaned = re.sub(r"[?!.]+$", "", raw).strip()
    low = " ".join(cleaned.lower().split())
    words = re.findall(r"[a-z']+", low)

    negated_do = bool(re.search(r"\b(?:not|cannot|can't|never)\s+(?:allowed\s+to\s+)?(?:do|call|run|perform)\b", low))
    negated_see = bool(re.search(r"\b(?:not|cannot|can't|never)\s+(?:allowed\s+to\s+)?(?:see|view|read|show|reveal)\b", low))
    wants_everything = "everything" in words
    topics = []
    if wants_everything or (not negated_do and any(w in words for w in ("do", "call", "run", "perform", "permitted", "allowed"))):
        topics.append("do")
    if wants_everything or (not negated_see and any(w in words for w in ("see", "view", "views", "visible", "read", "show"))):
        topics.append("see")
    if wants_everything or negated_do or negated_see or any(w in words for w in ("refuse", "refused", "refusals", "deny", "denied", "cannot", "can't", "forbidden", "blocked", "never", "reveal")):
        topics.append("refuse")
    if not topics:
        topics = ["do", "see", "refuse"]

    all_role_markers = ("each role", "every role", "all roles", "every actor", "each actor", "all actors")
    if any(marker in low for marker in all_role_markers) or re.search(r"\broles\b", low):
        return None, tuple(topics)

    candidates = []
    seen = set()
    for role_name, role_kind_key in known_roles:
        key = role_name.lower()
        if key not in seen:
            seen.add(key)
            candidates.append((role_name, role_kind_key))
    for k_key, K in compiler.kinds.items():
        if k_key == "\0thing" or getattr(K.line, "library", None):
            continue
        key = K.word.lower()
        if key not in seen:
            seen.add(key)
            candidates.append((K.word, k_key))
    candidates.sort(key=lambda pair: len(pair[0]), reverse=True)
    for role_name, role_kind_key in candidates:
        if re.search(r"(?<![a-z0-9_])" + re.escape(role_name.lower()) + r"(?![a-z0-9_])", low):
            return (role_name, role_kind_key), tuple(topics)

    match = re.search(
        r"\b(?:a|an|the)\s+([a-z][a-z0-9 ]*?)\s+(?:may|can|cannot|can't|is|are|must|do|see|refuse)\b",
        low,
    )
    if match:
        missing = match.group(1).strip()
        if missing not in ("role", "actor", "program"):
            raise EnglishError(f'This program has no role called "{missing}".', teach="unknown_kind")
    return None, tuple(topics)


def describe_role_question(source, question, *, folder=None, name=None, fmt="markdown", eval_summary=None) -> str:
    """Answer an author-facing question about what one or every role may do, see, and refuse."""
    if fmt not in ("markdown", "json"):
        raise EnglishError("Choose one of: markdown, json.", teach="sentence_form")
    info, compiler, _, _, verb_entries_by_id, all_shapes = _describe_model(
        source, folder=folder, name=name, actor=None, eval_summary=eval_summary
    )
    known_roles = _discover_roles(compiler, None)
    target, topics = _parse_role_question(question, compiler, known_roles)
    if target is None:
        selected = list(info["roles"])
    else:
        role_name, role_kind_key = target
        existing = next((entry for entry in info["roles"] if entry["role"].lower() == role_name.lower()), None)
        if existing is not None:
            selected = [existing]
        else:
            selected = [
                _build_role_entry(
                    compiler,
                    role_name,
                    role_kind_key,
                    verb_entries_by_id,
                    all_shapes,
                    redact_for_actor=False,
                )
            ]

    filtered_roles = []
    for entry in selected:
        item = {"role": entry["role"], "parent": entry["parent"]}
        if "do" in topics:
            item["may_do"] = entry["may_do"]
        if "see" in topics:
            item["may_see"] = entry["may_see"]
        if "refuse" in topics:
            item["refused"] = entry["refused"]
        filtered_roles.append(item)

    if fmt == "json":
        return json.dumps({
            "file": info["file"],
            "ast_sha256": info["ast_sha256"],
            "question": question,
            "topics": list(topics),
            "roles": filtered_roles,
        }, indent=2, ensure_ascii=False)

    out = [
        f"# Role Question: {question.strip()}",
        "",
        f"- File: `{info['file']}`",
        f"- Program digest (SHA-256): `{info['ast_sha256']}`",
        "",
    ]
    if not selected:
        out.append("_No roles are declared in this program._")
    else:
        for entry in selected:
            out.extend(_render_role_markdown_lines(entry, topics=topics))
    return "\n".join(out).rstrip() + "\n"


def describe_program(source, *, folder=None, name=None, fmt="markdown", actor=None, eval_summary=None, question=None) -> str:
    if question is not None:
        return describe_role_question(
            source, question, folder=folder, name=name, fmt=fmt, eval_summary=eval_summary
        )
    if fmt not in ("markdown", "json", "openapi", "mcp-tools"):
        raise EnglishError("Choose one of: markdown, json, openapi, mcp-tools.", teach="sentence_form")
    info, compiler, _, actor_key, _, _ = _describe_model(
        source, folder=folder, name=name, actor=actor, eval_summary=eval_summary
    )
    if fmt == "json":
        return json.dumps(info, indent=2, ensure_ascii=False)
    if fmt == "markdown":
        return _render_describe_markdown(info)
    if fmt == "openapi":
        return _render_describe_openapi(info, compiler, actor_key)
    return _render_describe_mcp(info)


def _remap_vid(vid, shared_count, offset):
    return vid if vid < shared_count else vid + offset


def _remap_term(term, shared_count, offset):
    if not isinstance(term, LinTerm):
        return term
    return LinTerm(term.const, {_remap_vid(k, shared_count, offset): v for k, v in term.coeffs.items()})


def _remap_sym_val(val, shared_count, offset):
    if isinstance(val, tuple) and val:
        tag = val[0]
        if tag == "rat":
            return ("rat", _remap_term(val[1], shared_count, offset))
        if tag == "sym":
            return ("sym", _remap_vid(val[1], shared_count, offset))
    return val


SHARED_SOURCES = {"field", "var", "adj"}


def _outside_names(state):
    return {meta.label.removeprefix("the ") for meta in state.metas if meta.source == "var"}


def _outside_values(state, read):
    """What a value read outside its roles: properties by thing, and the program's own variables by name."""
    slots = {}
    for slot, value in state.env.items():
        if isinstance(slot, str) and slot.split("\0")[0] in read:
            slots.setdefault(slot.split("\0")[0], []).append(value)
    variables = {("variable", name): values[0] for name, values in slots.items() if len(values) == 1}
    marks = {("adjective", *key): value for key, value in state.adjs.items()}
    return {**state.fields, **marks, **{key: value for key, value in variables.items() if value is not None}}


def _share_outside_values(merged, old_st, new_st, base_count):
    """Both versions are asked about one world, so what both of them read there is the same."""
    offset = len(old_st.metas) - base_count
    read = _outside_names(old_st) | _outside_names(new_st)
    old, new = _outside_values(old_st, read), _outside_values(new_st, read)
    for key in old.keys() & new.keys():
        ours, theirs = old[key], _remap_sym_val(new[key], base_count, offset)
        if ours == theirs:
            continue
        tags = {ours[0] if isinstance(ours, tuple) else None, theirs[0] if isinstance(theirs, tuple) else None}
        if tags == {"lit", "sym"} and ("lit", None) in (ours, theirs):
            found = theirs if ours == ("lit", None) else ours
            if any(meta.vid == found[1] and not is_opt(meta.type_) for meta in merged.metas):
                merged.add_neq(found, found)
                continue
        if tags == {"rat"}:
            merged.add_lin(ours[1] - theirs[1], "==", Fraction(0))
        elif tags <= {"lit", "sym"}:
            merged.add_eq(ours, theirs)
        else:
            raise _CantTell("two versions read a value that can't be compared here")


def _merge_path_states(base_count, old_st, old_ans, new_st, new_ans, share=True):
    merged = old_st.copy()
    offset = len(old_st.metas) - base_count
    for meta in new_st.metas[base_count:]:
        new_vid = meta.vid + offset
        merged.metas.append(
            type(meta)(
                new_vid,
                meta.kind,
                meta.type_,
                meta.label,
                meta.domain,
                meta.source,
                meta.question,
                meta.subject,
                meta.choices,
                meta.scale,
                meta.is_likelihood,
            )
        )
    for term, op, rhs in new_st.lin:
        merged.lin.append((
            _remap_term(term, base_count, offset),
            op,
            _remap_term(rhs, base_count, offset) if isinstance(rhs, LinTerm) else rhs,
        ))
    for a, b in new_st.eqs:
        merged.eqs.append((_remap_sym_val(a, base_count, offset), _remap_sym_val(b, base_count, offset)))
    for a, b in new_st.neqs:
        merged.neqs.append((_remap_sym_val(a, base_count, offset), _remap_sym_val(b, base_count, offset)))
    for k, dom in new_st.domains.items():
        rk = _remap_sym_val(k, base_count, offset)
        if rk in merged.domains:
            merged.domains[rk] = merged.domains[rk] & set(dom)
        else:
            merged.domains[rk] = set(dom)
    for wv in new_st.whole_vids:
        merged.whole_vids.add(_remap_vid(wv, base_count, offset))
    for nwt in new_st.not_whole_terms:
        merged.not_whole_terms.append(_remap_term(nwt, base_count, offset))
    if share:
        _share_outside_values(merged, old_st, new_st, base_count)
    remapped_new_ans = _remap_sym_val(new_ans, base_count, offset)
    return merged, old_ans, remapped_new_ans


def _eval_sym_val_in_model(val, model):
    if isinstance(val, tuple) and val:
        tag = val[0]
        if tag == "rat":
            return val[1].eval(model)
        if tag == "lit":
            return val[1]
        if tag == "sym":
            return model.get(val[1])
    return None


def _extract_witness(merged, model, params, old_ans, new_ans, ret_type):
    inputs = {}
    for p in params:
        val = merged.env.get(p.name)
        concrete = _eval_sym_val_in_model(val, model)
        if concrete is not None:
            inputs[p.name] = _format_val(concrete, p.type)
    for meta in merged.metas:
        if meta.source in ("field", "var") and meta.label not in inputs:
            term = ("rat", LinTerm(0, {meta.vid: Fraction(1)})) if meta.kind == "rat" else ("sym", meta.vid)
            concrete = _eval_sym_val_in_model(term, model)
            if concrete is not None:
                inputs[meta.label] = _format_val(concrete, meta.type_)
    old_c = _eval_sym_val_in_model(old_ans, model)
    new_c = _eval_sym_val_in_model(new_ans, model)
    return {
        "inputs": inputs,
        "old_value": _format_val(old_c, ret_type) if old_c is not None else str(old_ans),
        "new_value": _format_val(new_c, ret_type) if new_c is not None else str(new_ans),
    }


def _has_loop_or_opaque(steps):
    found = [False]

    def visit(step):
        if isinstance(step, (SLoop, SOpaque, SUnknown, SJudge, SAsk)):
            found[0] = True

    walk_statements(steps, visit)
    return found[0]


def _accepts_more(old_v, new_v, old_w, new_w):
    """An input the new version answers and the old one refuses, or None when there is none."""
    clauses = getattr(old_w, "pre_clauses", ()) or (((old_w.pre_sym, old_w.pre_line),) if old_w.pre_sym is not None else ())
    if not clauses:
        return None
    for state in new_v._init_role_states(new_w.params, new_w.pre_sym, new_w.pre_line,
                                         pre_clauses=getattr(new_w, "pre_clauses", ())):
        if not state.can_hold():
            continue
        renamed = _alias_role_values(state, new_w.params, old_w.params)
        for condition, _ in clauses:
            if condition is None or isinstance(condition, SUnknown):
                raise _CantTell("a condition on the inputs can't be followed")
            for refused in old_v._split_cond(condition, False, renamed.copy()):
                found, model = refused.check_sat()
                if found:
                    values = {p.name: _eval_sym_val_in_model(refused.env.get(p.name), model) for p in old_w.params}
                    return {p.name: _format_val(values[p.name], p.type) for p in old_w.params
                            if values[p.name] is not None}
    return None


def _symbolic_compare_workouts(old_compiler, new_compiler, old_w, new_w):
    """Follow both versions' steps. A difference counts only where each version is seen to agree with itself."""
    found = _follow_both(old_compiler, new_compiler, old_w, new_w)
    if found is None or found["status"] != "changed":
        return found
    for compiler, workout in ((old_compiler, old_w), (new_compiler, new_w)):
        itself = _follow_both(compiler, compiler, workout, workout)
        if itself is None or itself["status"] == "changed":
            return None
    return found


def _follow_both(old_compiler, new_compiler, old_w, new_w):
    if old_w.asks or new_w.asks:
        return None
    if not old_w.sym_body or not new_w.sym_body:
        return None
    if _has_loop_or_opaque(old_w.sym_body) or _has_loop_or_opaque(new_w.sym_body):
        return None
    old_v = Verifier(old_compiler, check_rules=False)
    new_v = Verifier(new_compiler, check_rules=False)
    try:
        base_states = old_v._init_role_states(
            old_w.params,
            old_w.pre_sym,
            old_w.pre_line,
            pre_clauses=getattr(old_w, "pre_clauses", ()),
        )
        base_states = [st for st in base_states if st.can_hold()]
        if not base_states:
            return {
                "name": old_w.name,
                "kind": "workout",
                "status": "inconclusive",
                "method": "symbolic",
                "empirical": False,
                "note": "The previous workout has no symbolically reachable input, so equivalence is not established.",
            }
        cases = []
        for base_st in base_states:
            base_count = len(base_st.metas)
            old_returns = []
            new_returns = []
            old_fails = []
            new_fails = []
            new_sts = [_alias_role_values(base_st, old_w.params, new_w.params)]
            new_clauses = getattr(new_w, "pre_clauses", ())
            if not new_clauses and new_w.pre_sym is not None:
                new_clauses = ((new_w.pre_sym, new_w.pre_line),)
            for c_sym, _ in new_clauses:
                if c_sym is None or isinstance(c_sym, SUnknown):
                    return None
                try:
                    accepted_sts = []
                    for new_st in new_sts:
                        excluded = [st for st in new_v._split_cond(c_sym, False, new_st.copy()) if st.can_hold()]
                        if excluded:
                            probe = excluded[0]
                            _, model = probe.check_sat()
                            inputs = {}
                            for p in old_w.params:
                                concrete = _eval_sym_val_in_model(probe.env.get(p.name), model)
                                if concrete is not None:
                                    inputs[p.name] = _format_val(concrete, p.type)
                            return {
                                "name": old_w.name,
                                "kind": "workout",
                                "status": "changed",
                                "change": "precondition",
                                "method": "symbolic",
                                "empirical": False,
                                "witness": {
                                    "inputs": inputs,
                                    "old_value": "accepted by the previous precondition",
                                    "new_value": "rejected by the new precondition",
                                },
                                "note": "The new precondition excludes an input accepted by the previous version.",
                            }
                        accepted_sts.extend(new_v._split_cond(c_sym, True, new_st))
                    if not accepted_sts:
                        return None
                    new_sts = accepted_sts
                except _CantTell:
                    return None
            for new_st in new_sts:
                new_v._exec_steps(new_w.sym_body, [new_st], return_bucket=new_returns, fail_bucket=new_fails)
            old_v._exec_steps(old_w.sym_body, [base_st.copy()], return_bucket=old_returns, fail_bucket=old_fails)
            if not old_returns or not new_returns:
                return None
            for old_st, old_ans in old_returns:
                if old_st.approx_used or (isinstance(old_ans, tuple) and old_ans and old_ans[0] == "unknown"):
                    return None
                for new_st, new_ans in new_returns:
                    if new_st.approx_used or (isinstance(new_ans, tuple) and new_ans and new_ans[0] == "unknown"):
                        return None
                    merged, oa, na = _merge_path_states(base_count, old_st, old_ans, new_st, new_ans)
                    sat_pair = merged.can_hold()
                    if not sat_pair:
                        continue
                    if not (isinstance(oa, tuple) and isinstance(na, tuple)):
                        return None
                    probes = []
                    if oa[0] == na[0] == "rat":
                        diff_term = oa[1] - na[1]
                        if diff_term.is_const() and diff_term.const == 0:
                            continue
                        for op, direction in (("<", "higher"), (">", "lower")):
                            probe = merged.copy()
                            probe.add_lin(diff_term, op, Fraction(0))
                            probes.append((probe, direction))
                    elif oa[0] in ("lit", "sym") and na[0] in ("lit", "sym"):
                        if oa == na:
                            continue
                        probe = merged.copy()
                        probe.add_neq(oa, na)
                        probes.append((probe, "different"))
                    else:
                        return None
                    for probe, direction in probes:
                        ok, model = probe.check_sat()
                        if not ok:
                            continue
                        if any(meta.source not in SHARED_SOURCES for meta in merged.metas[base_count:]):
                            return None
                        cases.append({**_extract_witness(probe, model, old_w.params, oa, na, old_w.type),
                                      "direction": direction})
            if old_fails or new_fails:
                return None
        if cases:
            directions = {case["direction"] for case in cases}
            return {
                "name": old_w.name,
                "kind": "workout",
                "status": "changed",
                "method": "symbolic",
                "empirical": False,
                "witness": {key: cases[0][key] for key in ("inputs", "old_value", "new_value")},
                "cases": cases,
                "direction": directions.pop() if len(directions) == 1 else "mixed",
            }
        wider = _accepts_more(old_v, new_v, old_w, new_w)
        if wider is not None:
            return {
                "name": old_w.name,
                "kind": "workout",
                "status": "changed",
                "change": "precondition",
                "method": "symbolic",
                "empirical": False,
                "witness": {
                    "inputs": wider,
                    "old_value": "rejected by the previous precondition",
                    "new_value": "accepted by the new precondition",
                },
                "note": "The new version accepts an input that the previous version refused.",
            }
        return {
            "name": old_w.name,
            "kind": "workout",
            "status": "equivalent",
            "method": "symbolic",
            "empirical": False,
            "note": "Proved identical on all paths satisfying both preconditions.",
        }
    except _CantTell:
        return None


class _SplitMixRng:
    def __init__(self, seed):
        self.state = _seed_to_u64(seed)

    def next_u64(self):
        self.state, z = _splitmix64_step(self.state)
        return z

    def randint(self, lo, hi):
        if lo >= hi:
            return lo
        span = hi - lo + 1
        return lo + (self.next_u64() % span)

    def choice(self, items):
        return items[self.next_u64() % len(items)]


def _sample_value(compiler, type_, rng, depth=0):
    if is_opt(type_):
        if rng.randint(0, 4) == 0:
            return None
        return _sample_value(compiler, base(type_), rng, depth)
    if type_ == "number":
        if rng.randint(0, 2) == 0:
            return Fraction(rng.randint(-50, 200), rng.choice((1, 2, 4, 10)))
        return Fraction(rng.randint(-50, 200))
    if type_ == "money" or type_ in compiler.currencies:
        return Fraction(rng.randint(0, 50000), 100)
    if type_ == "percent":
        return Fraction(rng.randint(0, 100), 100)
    if type_ == "time":
        return Fraction(rng.randint(0, 3600))
    if type_ == "yes or no":
        return bool(rng.randint(0, 1))
    if type_ == "text":
        pool = ("", "a", "alpha", "beta", "guest", "vip", "test", "urgent")
        return rng.choice(pool)
    if type_ == "date":
        return date(2026, 1, 1) + timedelta(days=rng.randint(-400, 400))
    if type_ in compiler.choice_sets:
        cs = compiler.choice_sets[type_]
        variants = list(zip(cs.choices, cs.displays or cs.choices))
        if depth >= 2 and variants:
            def nested(variant):
                return sum(base(t) in compiler.choice_sets or base(t) in compiler.kinds
                           for t in cs.payloads.get(variant[0], {}).values())
            fewest = min(map(nested, variants))
            variants = [v for v in variants if nested(v) == fewest]
        if not variants:
            return ""
        low, display = rng.choice(variants)
        payload = cs.payloads.get(low)
        if not payload:
            return display
        return TaggedValue(display, tuple((name, _sample_value(compiler, ftype, rng, depth + 1))
                                          for name, ftype in payload.items()))
    if type_ in compiler.refinements:
        ref = compiler.refinements[type_]
        if ref.finite_values:
            return rng.choice(list(ref.finite_values))
        if ref.bounds is not None:
            lo = ref.bounds[0] if ref.bounds[0] is not None else Fraction(0)
            hi = ref.bounds[2] if len(ref.bounds) == 4 and ref.bounds[2] is not None else (
                ref.bounds[1] if len(ref.bounds) == 2 and ref.bounds[1] is not None else lo + Fraction(100)
            )
            if ref.whole:
                ilo = int(lo) if lo == int(lo) else int(lo) + 1
                ihi = int(hi)
                return Fraction(rng.randint(ilo, max(ilo, ihi)))
            return lo + (hi - lo) * Fraction(rng.randint(0, 100), 100)
        return _sample_value(compiler, ref.base_type, rng, depth + 1)
    if is_list(type_) or is_set(type_):
        n = rng.randint(0, 4) if depth < 2 else 0
        inner = item_type(type_) if is_list(type_) else set_item_type(type_)
        items = [_sample_value(compiler, inner, rng, depth + 1) for _ in range(n)]
        return tuple(items) if is_list(type_) else ESSet(items)
    if is_map(type_):
        n = rng.randint(0, 4) if depth < 2 else 0
        return ESMap([[_sample_value(compiler, of, rng, depth + 1) for of in map_types(type_)] for _ in range(n)])
    if type_ in compiler.kinds and depth < 6:
        K = compiler.kinds[type_]
        fields = {}
        for fname, ftype in K.fields.items():
            fields[fname] = _sample_value(compiler, ftype, rng, depth + 1)
        if K.is_record:
            return RecordValue(type_, tuple(fields.items()))
        return Thing(type_, f"sample_{rng.randint(1, 999)}", fields, serial=rng.randint(1, 100000))
    return Fraction(rng.randint(0, 50))


SAMPLE_STEPS = 10_000
SAMPLE_STOPS = 100
SAMPLE_BITS = 10_000


class _Stopped(str):
    """A sampled case given up on. Nothing is known of its answer, so it is never compared."""


def _eval_workout_concrete(world, workout, arg_map):
    frame = Env(world.globals)
    for k, v in arg_map.items():
        frame.vars[k] = v
    strand = world.strands.current if world.strands is not None else None
    meter = world if strand is None else strand
    before, meter.revision_fuel = meter.revision_fuel, SAMPLE_STEPS
    bits, world.number_bits = world.number_bits, SAMPLE_BITS
    try:
        for predicate, _text in getattr(workout, "pre_fns", ()):
            if not predicate(frame):
                return False, "outside precondition"
        for step in workout.body:
            world.consume_revision_step()
            step(frame)
    except _Answer as ans:
        return True, ans.value
    except EnglishError as err:
        if meter.revision_fuel < 0:
            return False, _Stopped(f"stopped after {SAMPLE_STEPS:,} steps")
        return False, err.message
    except RecursionError:
        return False, _Stopped("stopped: its calls nest too deeply")
    except NumberTooLong:
        return False, _Stopped(f"stopped when a number passed {SAMPLE_BITS:,} bits")
    finally:
        meter.revision_fuel = before
        world.number_bits = bits
    return False, "finished without an answer"


def _empirical_compare_workouts(old_compiler, new_compiler, old_w, new_w, samples, seed):
    rng = _SplitMixRng(seed)
    old_world = World(out=lambda _t: None, ask=lambda _q: None, testing=True)
    new_world = World(out=lambda _t: None, ask=lambda _q: None, testing=True)
    old_world.currencies = old_compiler.currencies.copy()
    new_world.currencies = new_compiler.currencies.copy()
    valid_runs = other_messages = 0
    attempted_runs = max(1, samples)
    stopped, first_stop = 0, None
    attempt_index = 0
    for attempt_index in range(1, attempted_runs + 1):
        args = {}
        for p in old_w.params:
            args[p.name] = _sample_value(old_compiler, p.type, rng)
        new_args = {
            new_p.name: args[old_p.name]
            for old_p, new_p in zip(old_w.params, new_w.params)
        }
        with no_digit_limit(), using_currencies(old_world.currencies):
            ok_old, val_old = _eval_workout_concrete(old_world, old_w, args)
        if isinstance(val_old, _Stopped):
            ok_new, val_new = False, val_old
        else:
            with no_digit_limit(), using_currencies(new_world.currencies):
                ok_new, val_new = _eval_workout_concrete(new_world, new_w, new_args)
        if isinstance(val_old, _Stopped) or isinstance(val_new, _Stopped):
            if first_stop is None:
                given = " and ".join(f"{p.name} is {_format_val(args[p.name], p.type)}" for p in old_w.params)
                first_stop = f"{val_old if isinstance(val_old, _Stopped) else val_new}" + (f" when {given}" if given else "")
            stopped += 1
            if stopped >= SAMPLE_STOPS:
                break
            continue
        if not ok_old and not ok_new:
            other_messages += val_old != val_new
            continue
        valid_runs += 1
        if ok_old != ok_new or val_old != val_new:
            inputs_fmt = {p.name: _format_val(args[p.name], p.type) for p in old_w.params}
            return {
                "name": old_w.name,
                "kind": "workout",
                "status": "changed",
                "method": "empirical",
                "empirical": True,
                "samples_run": attempt_index,
                "comparable_runs": valid_runs,
                "witness": {
                    "inputs": inputs_fmt,
                    "old_value": _format_val(val_old, old_w.type) if ok_old else f"failed: {val_old}",
                    "new_value": _format_val(val_new, new_w.type) if ok_new else f"failed: {val_new}",
                },
                "note": f"A difference was found in empirical sample {attempt_index}; the rest of the input space was not universally proved.",
            }
    return {
        "name": old_w.name,
        "kind": "workout",
        "status": "no_difference_found" if valid_runs else "inconclusive",
        "method": "empirical",
        "empirical": True,
        "samples_run": attempt_index,
        "comparable_runs": valid_runs,
        "stopped_runs": stopped,
        "note": (f"Tested across {valid_runs if stopped else attempt_index} cases, not universally proved."
                 if valid_runs else
                 f"No sampled case produced a result in either version across {attempt_index} tests; no comparison was possible.")
                + (f" {stopped} {'case was' if stopped == 1 else 'cases were'} not compared ({first_stop})." if stopped else "")
                + (f" Sampling ended early, after {stopped} of those." if stopped >= SAMPLE_STOPS else "")
                + (f" In {other_messages} of them both versions stopped, with different messages." if other_messages else ""),
    }


def _params_signature(params):
    return tuple((p.prep, p.type) for p in params)


def _alias_role_values(state, source_params, target_params):
    aliased = state.copy()
    for source, target in zip(source_params, target_params):
        if source.name in state.env:
            aliased.env[target.name] = state.env[source.name]
            aliased.var_types[target.name] = target.type
    return aliased


def _promise_key(res):
    return res.rule_text or _line_text(res.line) or res.message


def _dropped_promises(new_compiler, old, new, verify):
    """Check what the old version promised of a value or a verb, and the new one no longer says, on the new steps."""
    kept = set(_extract_clause_texts(new.post_clauses, new.post_line))
    roles = {before.name: after.name for before, after in zip(old.params, new.params)}
    found = {}
    for condition, line in old.post_clauses:
        if _line_text(line) in kept or isinstance(condition, SUnknown):
            continue
        checked = copy.copy(new)
        checked.post_clauses = ((rename_sym_roles(condition, roles), line),)
        checked.post_sym, checked.post_line = checked.post_clauses[0]
        checked.never_fails_line = checked.fail_line = checked.decreases_line = None
        verifier = Verifier(new_compiler, check_rules=False)
        getattr(verifier, verify)(checked)
        result = next((result for result in verifier.results if result.line is line), None)
        if result is not None:
            found[_line_text(line)] = {"status": result.status, "message": result.message}
    return found


def _only_answers(proc):
    return proc.return_type is not None and not proc.effects.changes and not (
        proc.actual_effects or proc.actual_reads_external or proc.actual_asks_user or proc.actual_waits)


def _compare_answers(old_compiler, new_compiler, old, new, samples, seed):
    """Compare two versions of a verb that only gives a value back, as a worked-out value would be."""
    if not (_only_answers(old) and _only_answers(new)):
        return None
    old, new = (SimpleNamespace(**vars(proc), name=proc.verb, type=proc.return_type, asks=False) for proc in (old, new))
    found = (_symbolic_compare_workouts(old_compiler, new_compiler, old, new)
             or _empirical_compare_workouts(old_compiler, new_compiler, old, new, samples, seed))
    return {**found, "kind": "verb"}


def _description_changes(old_compiler, new_compiler):
    """Properties that a kind gained, lost or gave another type, for kinds that both versions describe."""
    def described(compiler):
        return {kind.word: {name: compiler.type_text(type_) for name, type_ in kind.fields.items()}
                for kind in compiler.kinds.values() if kind.unit is not None and not getattr(kind.line, "library", None)}

    old, new = described(old_compiler), described(new_compiler)
    changes = []
    for word in sorted(old.keys() & new.keys()):
        for name in sorted(old[word].keys() | new[word].keys()):
            before, after = old[word].get(name), new[word].get(name)
            if before != after:
                changes.append({"kind": word, "property": name, "old_type": before, "new_type": after})
    return changes


def _compare_definitions(old_compiler, new_compiler, old, new, samples, seed):
    if old.kind == "verb":
        return _compare_answers(old_compiler, new_compiler, old.item, new.item, samples, seed) or {
            "name": old.name,
            "kind": "verb",
            "status": "skipped",
            "method": "not_compared",
            "empirical": False,
            "note": "Procedure behavior is not checked by this diff; matching signatures do not establish equivalence.",
        }
    symbolic = _symbolic_compare_workouts(old_compiler, new_compiler, old.item, new.item)
    if symbolic is not None:
        return symbolic
    if not old.item.asks and not new.item.asks:
        return _empirical_compare_workouts(old_compiler, new_compiler, old.item, new.item, samples, seed)
    return {
        "name": old.name,
        "kind": "workout",
        "status": "skipped",
        "method": "empirical",
        "empirical": True,
        "note": "Model-backed worked-out value cannot be compared deterministically.",
    }


def semantic_diff(old_source, new_source, *, old_folder=None, new_folder=None, old_name=None, new_name=None,
                  samples=500, seed=0) -> dict:
    from ._sections import (
        changes_inside, divide, file_changes, match, names_shown, read_alike, restated, sentence_changes,
        shapes_moved,
    )

    with first_of_two():
        old_results, old_proved_rules, old_compiler = prove_source(old_source, folder=old_folder, name=old_name)
    new_results, new_proved_rules, new_compiler = prove_source(new_source, folder=new_folder, name=new_name)
    old_sha = compute_ast_sha256(old_source, folder=old_folder, program=old_compiler)
    new_sha = compute_ast_sha256(new_source, folder=new_folder, program=new_compiler)

    old_taught, old_sentences, old_implied = divide(old_compiler)
    new_taught, new_sentences, new_implied = divide(new_compiler)
    old_all, new_all = [*old_taught.values(), *old_implied], [*new_taught.values(), *new_implied]
    pairs, gone, come = match(old_all, new_all)
    shown = names_shown(old_all, new_all)
    added_values, removed_values, added_verbs, removed_verbs = (
        sorted(shown[id(one)] for one in side if one.kind == kind)
        for kind in ("value", "verb") for side in (come, gone))
    signature_changes, compared, moved, alike = [], [], [], []
    for old, new in pairs:
        name, kind, change = shown[id(old)], "workout" if old.kind == "value" else "verb", None
        if old.unit != new.unit:
            moved.append({"name": name, "old_file": old.unit or None, "new_file": new.unit or None})
        if _params_signature(old.item.params) != _params_signature(new.item.params):
            change = "roles or answer kind" if old.kind == "value" else "roles"
        elif (old.item.type != new.item.type if old.kind == "value" else old.item.return_type != new.item.return_type):
            change = "roles or answer kind"
        if change:
            signature_changes.append({
                "name": old.name,
                "kind": kind,
                "message": f'In the previous version, "{name}" takes different {change} than in the new version, so they cannot be compared automatically.',
            })
            continue
        alike.append((old, new))
        compared.append({**_compare_definitions(old_compiler, new_compiler, old, new, samples, seed),
                         "shown": name, "file": old.unit or None,
                         "same_sentences": old.text == new.text and read_alike(old, new)})

    old_holding = {_promise_key(r) for r in old_results if r.status == "holds"} | set(old_proved_rules or ())
    new_holding = {_promise_key(r) for r in new_results if r.status == "holds"} | set(new_proved_rules or ())
    new_failed_map = {_promise_key(r): r.status for r in new_results if r.status != "holds"}

    preserved_promises = sorted(old_holding & new_holding)
    dropped, dropped_by_pair = {}, []
    for old, new in alike:
        found = _dropped_promises(new_compiler, old.item, new.item,
                                  "verify_workout" if old.kind == "value" else "verify_procedure")
        dropped_by_pair.append((old, new, found))
        for claim, result in found.items():
            if claim not in dropped or result["status"] != "holds":
                dropped[claim] = result
    broken_promises, unstated_promises = [], []
    said_again = set().union(*(restated(old, new) for old, new in alike))
    for claim in sorted(old_holding - new_holding):
        again = dropped.get(claim)
        if again is not None and again["status"] == "holds":
            if claim not in said_again:
                unstated_promises.append(claim)
            continue
        broken_promises.append({
            "claim": claim,
            "new_status": again["status"] if again else new_failed_map.get(claim, "removed_or_unproved"),
            **({"message": again["message"]} if again else {}),
        })
    new_promises = sorted(new_holding - old_holding)
    told = {*unstated_promises, *(item["claim"] for item in broken_promises)}
    changes = sentence_changes(old_compiler, old_sentences, new_compiler, new_sentences)
    changes += shapes_moved(old_taught.values(), new_taught.values())
    for old, new, found in dropped_by_pair:
        for entry in changes_inside(old, new, shown[id(old)]):
            claim = entry["old"] if entry["new"] is None else None
            if claim in found and claim not in told:
                if found[claim]["status"] == "holds":
                    unstated_promises.append(claim)
                else:
                    broken_promises.append({"claim": claim, "new_status": found[claim]["status"],
                                            "message": found[claim]["message"], "of": shown[id(old)]})
            elif claim is None or claim not in told:
                changes.append(entry)
    changes += file_changes(old_compiler, new_compiler)

    report = {
        "old_ast_sha256": old_sha,
        "new_ast_sha256": new_sha,
        "identical_ast": old_sha == new_sha,
        "compared": compared,
        "added_values": added_values,
        "removed_values": removed_values,
        "added_verbs": added_verbs,
        "removed_verbs": removed_verbs,
        "signature_changes": signature_changes,
        "description_changes": _description_changes(old_compiler, new_compiler),
        "preserved_promises": preserved_promises,
        "broken_promises": broken_promises,
        "unstated_promises": unstated_promises,
        "new_promises": new_promises,
        "sentence_changes": changes,
        "moved": moved,
        "seed": seed,
        "samples": samples,
    }
    return {**report, **_conclude(report)}


def _conclude(report):
    """Equivalent is said only when the programs are identical, or everything was proved to come to the same."""
    from ._regression import comparison_changed

    changed = comparison_changed(report)
    identical = report["identical_ast"] and not (changed or report["sentence_changes"] or report["moved"])
    not_compared = [] if identical else [
        {"name": item["shown"], "reason": item["note"]} for item in report["compared"]
        if item["status"] not in ("equivalent", "changed")]
    if changed:
        verdict = "changed"
    elif not_compared or report["sentence_changes"] or report["moved"]:
        verdict = "not_settled"
    else:
        verdict = "equivalent"
    return {"verdict": verdict, "identical": identical, "not_compared": not_compared}


def _cond_mentions_slot(cond, slot):
    found = [False]

    def visit(node):
        if isinstance(node, SVar) and node.slot == slot:
            found[0] = True

    walk_nodes(cond, visit)
    return found[0]


def _cond_has_threshold_cmp(cond, slot):
    found = [False]

    def visit(node):
        if isinstance(node, SCmp) and node.op in (">=", ">", "<=", "<"):
            if _cond_mentions_slot(node.left, slot) or _cond_mentions_slot(node.right, slot):
                found[0] = True

    walk_nodes(cond, visit)
    return found[0]


def _cond_has_between(cond, slot):
    found = [False]

    def visit(node):
        if isinstance(node, SBetween) and _cond_mentions_slot(node.val, slot):
            found[0] = True

    walk_nodes(cond, visit)
    return found[0]


def _step_mutates_state(step):
    mutated = [False]

    def visit(s):
        if isinstance(s, SAssign) and s.target_kind in ("field", "global"):
            mutated[0] = True
        elif isinstance(s, (SAugAssign, SSetAdj, SCreate, SRemove, SMutate, SCollUpdate)):
            if isinstance(s, SAugAssign) and s.target_kind == "local":
                return
            mutated[0] = True

    walk_statements((step,), visit)
    return mutated[0]


def _steps_have_ai_call(steps):
    found = [False]

    def visit(s):
        if isinstance(s, SJudge):
            found[0] = True
        elif isinstance(s, SAsk) and s.source == "model":
            found[0] = True
        elif isinstance(s, SCall) and s.proc is not None:
            if any(k in (s.proc.actual_effects or {}) for k in ("model", "judge")):
                found[0] = True

    walk_statements(steps, visit)
    return found[0]


def _scan_lines_for_acting_or_find(lines):
    has_acting = False

    def walk(seq):
        nonlocal has_acting
        for line in seq:
            toks = line.tokens
            if len(toks) >= 2 and toks[0].is_word("acting") and toks[1].is_word("as"):
                has_acting = True
            if line.children:
                walk(line.children)

    walk(lines)
    return has_acting


def _is_money_type(compiler, type_):
    if not isinstance(type_, str):
        return False
    plain = base(type_)
    return plain == "money" or plain in compiler.currencies or is_currency_type(plain)


def _walk_questions_block(steps, compiler, display_file, proved_set, questions, seen, *, caught_all=False, caught_kinds=frozenset(), judge_slots=None, enclosing_never_fails=False):
    if judge_slots is None:
        judge_slots = {}
    local_judges = dict(judge_slots)
    if not steps:
        return
    for step in steps:
        if step is None:
            continue
        if isinstance(step, SSeq):
            _walk_questions_block(
                step.steps, compiler, display_file, proved_set, questions, seen,
                caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            continue
        if isinstance(step, SAtomic):
            _walk_questions_block(
                step.body, compiler, display_file, proved_set, questions, seen,
                caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            continue
        if isinstance(step, STry):
            has_all = caught_all or any(tests is None for tests, _ in step.handlers)
            extra = set(caught_kinds)
            for cnames in getattr(step, "caught_names", ()):
                if cnames is not None:
                    extra.update(str(c).lower() for c in cnames)
            _walk_questions_block(
                step.body, compiler, display_file, proved_set, questions, seen,
                caught_all=has_all, caught_kinds=frozenset(extra), judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            for _, hbody in step.handlers:
                _walk_questions_block(
                    hbody, compiler, display_file, proved_set, questions, seen,
                    caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                    enclosing_never_fails=enclosing_never_fails,
                )
            _walk_questions_block(
                step.always_steps, compiler, display_file, proved_set, questions, seen,
                caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            continue
        if isinstance(step, SJudge):
            if step.lslot is not None:
                local_judges[step.lslot] = (step.lname or "likelihood", step.line)
            if step.cset is None and step.slot is not None:
                local_judges[step.slot] = (step.name or "chance", step.line)
            protected = caught_all or any("model" in k for k in caught_kinds)
            if not protected:
                key = ("unprotected_external_call", _line_file(step.line, display_file), _line_number(step.line))
                if key not in seen:
                    seen.add(key)
                    questions.append({
                        "check": "unprotected_external_call",
                        "severity": "question",
                        "file": key[1],
                        "line": key[2],
                        "question": "What should happen here if no model is available?",
                        "detail": 'Wrap this "Judge" call in a "Try:" block with an "If that fails:" fallback.',
                        "source": "static",
                        "advisory": False,
                    })
            continue
        if isinstance(step, SAsk) and step.source in ("model", "web"):
            need = "model" if step.source == "model" else "web"
            protected = caught_all or any(need in k for k in caught_kinds)
            if not protected:
                key = ("unprotected_external_call", _line_file(step.line, display_file), _line_number(step.line))
                if key not in seen:
                    seen.add(key)
                    what = "no model is available" if step.source == "model" else "the web request fails"
                    questions.append({
                        "check": "unprotected_external_call",
                        "severity": "question",
                        "file": key[1],
                        "line": key[2],
                        "question": f"What should happen here if {what}?",
                        "detail": 'Add a "Try:" block with an explicit fallback for external failures.',
                        "source": "static",
                        "advisory": False,
                    })
            continue
        if isinstance(step, SIf):
            for jslot, (jname, _) in local_judges.items():
                if len(step.branches) == 1:
                    cond, _ = step.branches[0]
                    if _cond_has_threshold_cmp(cond, jslot) and not _cond_has_between(cond, jslot):
                        key = ("judge_binary_threshold", _line_file(step.line, display_file), _line_number(step.line))
                        if key not in seen:
                            seen.add(key)
                            questions.append({
                                "check": "judge_binary_threshold",
                                "severity": "question",
                                "file": key[1],
                                "line": key[2],
                                "question": f'Should borderline "{jname}" values go to review instead of a single binary cutoff?',
                                "detail": 'A single cutoff on a judge chance leaves no uncertainty band for human review.',
                                "source": "static",
                                "advisory": False,
                            })
            for cond, body in step.branches:
                _check_expr_gaps(cond, step.line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)
                _walk_questions_block(
                    body, compiler, display_file, proved_set, questions, seen,
                    caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                    enclosing_never_fails=enclosing_never_fails,
                )
            _walk_questions_block(
                step.else_steps, compiler, display_file, proved_set, questions, seen,
                caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            continue
        if isinstance(step, SLoop):
            _check_expr_gaps(step.cond, step.line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)
            _walk_questions_block(
                step.body, compiler, display_file, proved_set, questions, seen,
                caught_all=caught_all, caught_kinds=caught_kinds, judge_slots=local_judges,
                enclosing_never_fails=enclosing_never_fails,
            )
            continue
        if isinstance(step, SAssign):
            _check_expr_gaps(step.expr, step.line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)
        elif isinstance(step, SAugAssign):
            _check_expr_gaps(step.expr, step.line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)
            if step.op == "/" and not enclosing_never_fails:
                if not (isinstance(step.expr, SConst) and step.expr.value not in (0, Fraction(0))):
                    key = ("unguarded_money_or_division", _line_file(step.line, display_file), _line_number(step.line))
                    if key not in seen:
                        seen.add(key)
                        questions.append({
                            "check": "unguarded_money_or_division",
                            "severity": "question",
                            "file": key[1],
                            "line": key[2],
                            "question": "Can this divisor ever be zero?",
                            "detail": "Add a zero check or a proved non-zero rule before dividing.",
                            "source": "static",
                            "advisory": False,
                        })
            elif step.op == "-" and not enclosing_never_fails:
                is_money = False
                has_proved_guard = False
                if step.target_kind == "field" and step.thing_kind in compiler.kinds:
                    K = compiler.kinds[step.thing_kind]
                    ftype = K.fields.get(step.prop)
                    is_money = _is_money_type(compiler, ftype)
                    has_proved_guard = any(r.text in proved_set and r.prop == step.prop for r in K.rules)
                elif step.target_kind in ("local", "global") and isinstance(step.expr, (SConst, SVar, SField, SBin)):
                    is_money = _is_money_type(compiler, getattr(step.expr, "type_", None))
                if is_money and not has_proved_guard:
                    key = ("unguarded_money_or_division", _line_file(step.line, display_file), _line_number(step.line))
                    if key not in seen:
                        seen.add(key)
                        questions.append({
                            "check": "unguarded_money_or_division",
                            "severity": "question",
                            "file": key[1],
                            "line": key[2],
                            "question": "Can this monetary subtraction drop below zero?",
                            "detail": "Add a proved non-negative rule or check funds before subtracting money.",
                            "source": "static",
                            "advisory": False,
                        })
        elif isinstance(step, SReturn):
            _check_expr_gaps(step.expr, step.line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)
        elif isinstance(step, SNoop):
            for ex in step.exprs:
                _check_expr_gaps(ex, None, compiler, display_file, proved_set, questions, seen, enclosing_never_fails)


def _check_expr_gaps(expr, line, compiler, display_file, proved_set, questions, seen, enclosing_never_fails):
    if expr is None:
        return

    def visit(node):
        if isinstance(node, SBin) and node.op == "/" and not enclosing_never_fails:
            if not (isinstance(node.right, SConst) and node.right.value not in (0, Fraction(0))):
                key = ("unguarded_money_or_division", _line_file(line, display_file), _line_number(line))
                if key not in seen:
                    seen.add(key)
                    questions.append({
                        "check": "unguarded_money_or_division",
                        "severity": "question",
                        "file": key[1],
                        "line": key[2],
                        "question": "Can this divisor ever be zero?",
                        "detail": "Add a zero check or a proved non-zero precondition before dividing.",
                        "source": "static",
                        "advisory": False,
                    })
        elif isinstance(node, SBin) and node.op == "-" and _is_money_type(compiler, node.type_) and not enclosing_never_fails:
            key = ("unguarded_money_or_division", _line_file(line, display_file), _line_number(line))
            if key not in seen:
                seen.add(key)
                questions.append({
                    "check": "unguarded_money_or_division",
                    "severity": "question",
                    "file": key[1],
                    "line": key[2],
                    "question": "Can this monetary subtraction produce a negative amount?",
                    "detail": "Guard the subtraction or add a proved non-negative guarantee.",
                    "source": "static",
                    "advisory": False,
                })
        elif isinstance(node, SMustSucceed):
            nline = node.line or line
            key = ("unhandled_optional_or_find", _line_file(nline, display_file), _line_number(nline))
            if key not in seen:
                seen.add(key)
                questions.append({
                    "check": "unhandled_optional_or_find",
                    "severity": "question",
                    "file": key[1],
                    "line": key[2],
                    "question": "Should a missing value here fall back gracefully instead of failing abruptly?",
                    "detail": 'This lookup uses "or else fail because ..." with no graceful fallback.',
                    "source": "static",
                    "advisory": False,
                })

    walk_nodes(expr, visit)

    lookups = []
    fallback_branches = []

    def collect_lookups(node):
        if isinstance(node, SMapGet):
            lookups.append(node)
        elif isinstance(node, SOrElse):
            fallback_branches.append(node.left)
        elif isinstance(node, SMustSucceed):
            fallback_branches.append(node.inner)
        elif isinstance(node, SIsNone):
            fallback_branches.append(node.target)

    walk_nodes(expr, collect_lookups)
    handled = set()
    for branch in fallback_branches:
        walk_nodes(branch, lambda node: handled.add(id(node)) if isinstance(node, SMapGet) else None)
    for lookup in lookups:
        if id(lookup) in handled:
            continue
        key = ("unhandled_optional_lookup", _line_file(line, display_file), _line_number(line))
        if key not in seen:
            seen.add(key)
            questions.append({
                "check": key[0],
                "severity": "question",
                "file": key[1],
                "line": key[2],
                "question": "What should happen when this map has no entry for the key?",
                "detail": 'Give this optional lookup an "or else" value or handle "nothing" explicitly.',
                "source": "static",
                "advisory": False,
            })


def _check_lifecycle_and_authority_and_privacy_gaps(top_steps, compiler, display_file, parsed_lines, questions, seen):
    has_acting = _scan_lines_for_acting_or_find(parsed_lines)
    auth_rules = getattr(compiler, "authority_rules", ()) or ()
    uses_authority = bool(auth_rules) or has_acting or any(
        getattr(shape, "needs_actor", False)
        for _, proc in compiler.procs.every()
        for shape in proc.shapes
        if not getattr(shape.line, "library", None)
    )

    mutated_choice_fields = {}
    all_steps = [tuple(getattr(st, "sym", None) for st in top_steps)]
    seen_procs = set()
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) in seen_procs or shape.unit is None or getattr(shape.line, "library", None):
                continue
            seen_procs.add(id(shape))
            all_steps.append(shape.sym_body)
            if uses_authority:
                mutates = bool(shape.changes_only) or any(_step_mutates_state(s) for s in shape.sym_body)
                if mutates:
                    v_auth = _extract_authority_for_verb(compiler, shape.verb)
                    if not v_auth and not getattr(shape, "needs_actor", False):
                        key = ("unguarded_mutating_verb", _line_file(shape.line, display_file), _line_number(shape.line))
                        if key not in seen:
                            seen.add(key)
                            questions.append({
                                "check": "unguarded_mutating_verb",
                                "severity": "question",
                                "file": key[1],
                                "line": key[2],
                                "question": f'Who is allowed to run "{shape.verb}"?',
                                "detail": 'This state-changing verb has no authority rule in a program that uses authority.',
                                "source": "static",
                                "advisory": False,
                            })

    for _, w in compiler.workouts.every():
        if w.unit is not None and not getattr(w.line, "library", None):
            all_steps.append(w.sym_body)
    for _, rbody, _ in getattr(compiler, "reactions_sym", ()):
        all_steps.append(rbody)
    for sbody, _ in getattr(compiler, "settled_sym", ()):
        all_steps.append(sbody)

    def collect_mutations(step):
        if isinstance(step, SAssign) and step.target_kind == "field" and step.thing_kind in compiler.kinds:
            K = compiler.kinds[step.thing_kind]
            ftype = base(K.fields.get(step.prop, ""))
            if ftype in compiler.choice_sets:
                mutated_choice_fields.setdefault((K.name, step.prop, ftype), (K, step.prop, compiler.choice_sets[ftype], step.line))

    for seq in all_steps:
        walk_statements(seq, collect_mutations)

    find_nodes = []
    for seq in all_steps:
        walk_statements(seq, lambda step: find_nodes.append(step) if isinstance(step, SFind) else None)
    for question in missing_find_policy_questions(find_nodes, display_file):
        key = (question["check"], question["file"], question["line"])
        if key not in seen:
            seen.add(key)
            questions.append(question)

    for K, prop, cs, mline in mutated_choice_fields.values():
        if getattr(cs, "lifecycle", None) is None and getattr(K, "lifecycle", None) is None:
            key = ("unmanaged_status_lifecycle", _line_file(mline, display_file), _line_number(mline))
            if key not in seen:
                seen.add(key)
                questions.append({
                    "check": "unmanaged_status_lifecycle",
                    "severity": "question",
                    "file": key[1],
                    "line": key[2],
                    "question": f'Which transitions are allowed for {K.word}\'s "{prop}" ({cs.word})?',
                    "detail": f'"{prop}" is mutated, but "{cs.word}" has no "begins as" / "may move from ... to ..." lifecycle.',
                    "source": "static",
                    "advisory": False,
                })

    priv_kinds = {k: K for k, K in compiler.kinds.items() if K.private_fields and k != "\0thing"}
    if priv_kinds:
        seen_procs2 = set()
        for _, proc in compiler.procs.every():
            for shape in proc.shapes:
                if id(shape) in seen_procs2 or shape.unit is None or getattr(shape.line, "library", None):
                    continue
                seen_procs2.add(id(shape))
                uses_priv_kind = any(base(p.type) in priv_kinds for p in shape.params)
                has_ai = _steps_have_ai_call(shape.sym_body) or any(
                    e in (shape.actual_effects or {}) for e in ("model", "judge")
                )
                if uses_priv_kind and has_ai and not getattr(shape, "depends_only_on", None):
                    key = ("confidential_near_ai_without_depends", _line_file(shape.line, display_file), _line_number(shape.line))
                    if key not in seen:
                        seen.add(key)
                        questions.append({
                            "check": "confidential_near_ai_without_depends",
                            "severity": "question",
                            "file": key[1],
                            "line": key[2],
                            "question": f'Which non-private fields should "{shape.verb}" be allowed to depend on near its model call?',
                            "detail": 'Add an explicit "depends only on" contract to separate private fields from AI calls.',
                            "source": "static",
                            "advisory": False,
                        })
        for _, w in compiler.workouts.every():
            if w.unit is None or getattr(w.line, "library", None):
                continue
            uses_priv_kind = any(base(p.type) in priv_kinds for p in w.params)
            has_ai = bool(w.asks) or _steps_have_ai_call(w.sym_body) or any(
                e in (w.actual_effects or {}) for e in ("model", "judge")
            )
            if uses_priv_kind and has_ai and not getattr(w, "depends_only_on", None):
                key = ("confidential_near_ai_without_depends", _line_file(w.line, display_file), _line_number(w.line))
                if key not in seen:
                    seen.add(key)
                    questions.append({
                        "check": "confidential_near_ai_without_depends",
                        "severity": "question",
                        "file": key[1],
                        "line": key[2],
                        "question": f'Which non-private fields should "the {w.name}" depend on near its model call?',
                        "detail": 'Add "The answer depends only on ..." to isolate private fields from AI calls.',
                        "source": "static",
                        "advisory": False,
                    })
        top_syms = tuple(getattr(st, "sym", None) for st in top_steps)
        if _steps_have_ai_call(top_syms):
            any_contract = any(
                getattr(w, "depends_only_on", None) for _, w in compiler.workouts.every()
            ) or any(
                getattr(s, "depends_only_on", None) for _, p in compiler.procs.every() for s in p.shapes
            )
            if not any_contract:
                first_ai = [None]

                def find_ai(step):
                    if first_ai[0] is None and (isinstance(step, SJudge) or (isinstance(step, SAsk) and step.source == "model")):
                        first_ai[0] = step.line

                walk_statements(top_syms, find_ai)
                fline = first_ai[0]
                key = ("confidential_near_ai_without_depends", _line_file(fline, display_file), _line_number(fline))
                if fline is not None and key not in seen:
                    seen.add(key)
                    questions.append({
                        "check": "confidential_near_ai_without_depends",
                        "severity": "question",
                        "file": key[1],
                        "line": key[2],
                        "question": "Should model calls near kinds with private fields be guarded by an explicit dependency contract?",
                        "detail": 'This program defines private fields and calls a model with no "depends only on" contract.',
                        "source": "static",
                        "advisory": False,
                    })


def analyze_questions(source, *, folder=None, name=None, critic_model=None) -> list[dict]:
    steps, results, proved_rules, compiler, parsed_lines = _compile_full_steps(source, folder=folder, name=name)
    display_file = name or getattr(compiler.main, "file", None) or "<program>"
    proved_set = set(proved_rules or ())
    proved_nf_lines = {id(r.line) for r in results if r.status == "holds" and r.line is not None}
    questions = []
    seen = set()

    top_syms = tuple(getattr(st, "sym", None) for st in steps)
    _walk_questions_block(top_syms, compiler, display_file, proved_set, questions, seen)
    guarded = guarded_lines(top_syms)

    seen_procs = set()
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if id(shape) in seen_procs or shape.unit is None or getattr(shape.line, "library", None):
                continue
            seen_procs.add(id(shape))
            nf_ok = shape.never_fails_line is not None and id(shape.never_fails_line) in proved_nf_lines
            _walk_questions_block(
                shape.sym_body, compiler, display_file, proved_set, questions, seen,
                enclosing_never_fails=nf_ok,
            )
            guarded += guarded_lines(shape.sym_body, stated_facts(shape))
    for _, w in compiler.workouts.every():
        if w.unit is not None and not getattr(w.line, "library", None):
            nf_ok = w.never_fails_line is not None and id(w.never_fails_line) in proved_nf_lines
            _walk_questions_block(
                w.sym_body, compiler, display_file, proved_set, questions, seen,
                enclosing_never_fails=nf_ok,
            )
            guarded += guarded_lines(w.sym_body, stated_facts(w))
    for _, rbody, _ in getattr(compiler, "reactions_sym", ()):
        _walk_questions_block(rbody, compiler, display_file, proved_set, questions, seen)
        guarded += guarded_lines(rbody)
    for sbody, _ in getattr(compiler, "settled_sym", ()):
        _walk_questions_block(sbody, compiler, display_file, proved_set, questions, seen)
        guarded += guarded_lines(sbody)
    guarded = {(_line_file(line, display_file), line.number) for line in guarded}
    questions = [question for question in questions if question["check"] != "unguarded_money_or_division"
                 or (question["file"], question["line"]) not in guarded]

    _check_lifecycle_and_authority_and_privacy_gaps(steps, compiler, display_file, parsed_lines, questions, seen)
    questions.extend(goal_questions(compiler, display_file))
    questions.extend(web_mutation_questions(compiler, parsed_lines, display_file))
    questions.extend(time_limit_questions(compiler, parsed_lines, display_file))
    add_source_evidence(questions, parsed_lines, display_file)
    if getattr(compiler, "undecided", None) is not None:
        from ._question_cases import open_question_reports
        questions.extend(open_question_reports(source, folder, name, compiler))

    if critic_model is not None:
        if not callable(critic_model):
            raise TypeError("critic_model must be a callable model listener")
        summary_json = describe_program(source, folder=folder, name=name, fmt="json")
        static_questions = [
            question for question in questions
            if question.get("source") == "static"
        ]
        state_payload = critic_request_state(json.loads(summary_json), static_questions)
        shape = {"type": "text", "choices": None, "items": None, "optional": False}
        prompt = (
            "Review the serialized program structure and the static specification questions. "
            "Ask concise domain questions about missing edge cases, business policies, or unclear responsibilities. "
            "Return only a JSON array of up to 20 plain-text questions. Use [] if there are no additional questions."
        )
        items = parse_critic_reply(critic_model(prompt, state_payload, shape, None))
        for question in items:
            questions.append({
                "check": "critic_review",
                "severity": "advisory",
                "file": display_file,
                "line": None,
                "question": question,
                "detail": "Advisory question from read-only review model.",
                "source": "critic",
                "advisory": True,
            })

    return questions


def _find_line_node(lines, target_line):
    for ln in lines:
        end_num = ln.end_number or ln.number
        if ln.number <= target_line <= end_num:
            return ln
        if ln.children:
            hit = _find_line_node(ln.children, target_line)
            if hit is not None:
                return hit
    return None


def _subtree_end_line(node):
    end_num = node.end_number or node.number
    for child in node.children:
        end_num = max(end_num, _subtree_end_line(child))
    return end_num


def _safe_resolve_under(base_dir, rel_path):
    base_resolved = Path(base_dir).resolve()
    candidate = (base_resolved / rel_path).resolve()
    try:
        candidate.relative_to(base_resolved)
    except ValueError:
        return None
    return candidate


def _query_git_history(file_path, line, repo_root=None):
    try:
        import subprocess
    except Exception:
        return None
    target = Path(file_path)
    if not target.is_file():
        return None
    cwd = Path(repo_root) if repo_root is not None else target.parent
    try:
        blame = subprocess.run(
            ["git", "-C", str(cwd), "blame", f"-L{line},{line}", "--porcelain", "--", str(target)],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except Exception:
        return None
    if blame.returncode != 0 or not blame.stdout.strip():
        return None
    lines = blame.stdout.splitlines()
    commit = lines[0].split()[0] if lines else ""
    if not commit or set(commit) == {"0"}:
        return None
    author = ""
    summary = ""
    previous = None
    for ln in lines[1:]:
        if ln.startswith("author "):
            author = ln[len("author "):].strip()
        elif ln.startswith("summary "):
            summary = ln[len("summary "):].strip()
        elif ln.startswith("previous "):
            previous = tuple(ln[len("previous "):].strip().split(" ", 1))
    date_str = ""
    try:
        log_proc = subprocess.run(
            ["git", "-C", str(cwd), "log", "-n", "1", "--format=%ad", "--date=short", commit],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if log_proc.returncode == 0:
            date_str = log_proc.stdout.strip()
    except Exception:
        pass
    return {
        "commit": commit,
        "author": author,
        "date": date_str,
        "summary": summary,
        "previous": previous,
    }


def explain_why(source, line, *, folder=None, name=None, repo_root=None) -> dict:
    raw_lines = source.splitlines()
    display_file = name or "<program>"
    if line < 1 or line > len(raw_lines):
        raise EnglishError(
            f'File "{display_file}" has only {len(raw_lines)} lines (asked for line {line}).',
            teach="sentence_form",
        )
    clean_source, source_metadata = separate_rule_metadata(source)
    _, _, compiler = prove_source(clean_source, folder=folder, name=name)
    parsed_lines = read_source(clean_source, unit=compiler.main)
    node = _find_line_node(parsed_lines, line)
    lookup_line = node.number if node is not None else line
    rule_metadata = getattr(compiler, "rule_metadata", None) or {}
    meta = rule_metadata.get(line) or rule_metadata.get(lookup_line) or source_metadata.get(line) or source_metadata.get(lookup_line)
    reason = None
    verified_by = None
    historical_program = None
    historical_sha256 = None
    if isinstance(meta, dict):
        reason = meta.get("reason") or meta.get("because")
        verified_by = meta.get("verified_by")
        historical_program = meta.get("historical_program")
        historical_sha256 = meta.get("historical_sha256")
    elif meta is not None:
        reason = getattr(meta, "reason", None) or getattr(meta, "because", None)
        verified_by = getattr(meta, "verified_by", None)
        historical_program = getattr(meta, "historical_program", None)
        historical_sha256 = getattr(meta, "historical_sha256", None)

    replay_info = replay_incident(source, folder, name, verified_by) if verified_by and folder is not None else None
    historical_info = (
        compare_pinned_examples(folder, historical_program, historical_sha256, clean_source, candidate_name=name)
        if historical_program and historical_sha256 and folder is not None else None
    )

    git_info = None
    if name:
        candidate_path = Path(name)
        if not candidate_path.is_absolute() and folder is not None:
            candidate_path = Path(folder) / candidate_path
        if candidate_path.is_file():
            git_info = _query_git_history(candidate_path, line, repo_root=repo_root)

    original = original_behavior(source, folder, name, git_info, verified_by) if git_info and folder is not None else None

    found = bool(reason or verified_by or historical_program or git_info)
    if not found:
        summary = "No recorded reason or incident explains why this rule was added."
    else:
        parts = []
        if reason:
            parts.append(f'Reason: "{reason}"')
        if verified_by:
            replay_status = replay_info.get("status", "unchecked") if replay_info else "unchecked"
            parts.append(f'Incident transcript: "{verified_by}" ({replay_status})')
        if historical_program:
            comparison_status = historical_info.get("status", "unchecked") if historical_info else "unchecked"
            parts.append(f'Historical program: "{historical_program}" ({comparison_status})')
        if git_info:
            parts.append(f"Commit {git_info['commit'][:8]} ({git_info['date']}): {git_info['summary']}")
        summary = " | ".join(parts)

    return {
        "file": display_file,
        "line": line,
        "text": raw_lines[line - 1].strip(),
        "found": found,
        "reason": reason,
        "verified_by": verified_by,
        "replay": replay_info,
        "historical_program": historical_program,
        "historical_sha256": historical_sha256,
        "historical_comparison": historical_info,
        "git": git_info,
        "original": original,
        "summary": summary,
    }


def _run_examples_safely(source, folder=None, name=None):
    try:
        program = compile_source(source, folder=folder, name=name, prove=False)
    except EnglishError as err:
        return False, [], err.message
    unsafe = replay_safety_reason(program)
    if unsafe:
        return None, [], unsafe
    run = replay(program)
    return (True, run["examples"], None) if run["status"] == "finished" else (False, [], run["detail"])


def _own_shapes(compiler):
    return {
        (shape.verb, shape.prepositions()): shape
        for _, proc in compiler.procs.every() for shape in proc.shapes
        if shape.unit is not None and not getattr(shape.line, "library", None)
    }


def _limits_of(compiler, shape):
    """Every sentence that narrows who may use a verb, with what, and what it may do."""
    limits = [("accepts calls it used to refuse", text) for text in _extract_clause_texts(shape.pre_clauses, shape.pre_line)]
    limits += [("may be used by more actors", rule["rule"])
               for rule in map(authority_rule_metadata, compiler.authority_rules.get(shape.verb, ()))]
    if shape.needs_actor:
        limits.append(("may be used without an actor", "This verb needs an actor."))
    limits += [("may reach further outside the program", phrase) for _, phrase in shape.forbid_lines.values()]
    if shape.changes_line is not None:
        limits.append(("may change more", _line_text(shape.changes_line)))
    return limits


def _loosened(old_compiler, new_compiler):
    """What the program allows without the removed lines that it refused with them."""
    new_shapes = _own_shapes(new_compiler)
    found = []
    for key, old in _own_shapes(old_compiler).items():
        if key not in new_shapes:
            continue
        kept = _limits_of(new_compiler, new_shapes[key])
        found += [{"verb": old.verb, "line": _line_number(old.line), "effect": effect, "limit": text}
                  for effect, text in dict.fromkeys(_limits_of(old_compiler, old)) if (effect, text) not in kept]
    kept = {rule.text for kind in new_compiler.kinds.values() for rule in [*kind.rules, *kind.history_rules]}
    found += [{"verb": None, "line": _line_number(rule.line), "effect": "is no longer refused", "limit": rule.text}
              for kind in old_compiler.kinds.values() for rule in [*kind.rules, *kind.history_rules]
              if rule.text not in kept]
    return found


def _incidents_without(source, modified_source, metadata, folder, name):
    """Replay every recorded incident with and without the removed lines."""
    if folder is None:
        return []
    incidents = []
    paths = dict.fromkeys(record["verified_by"] for record in metadata.values() if record["verified_by"])
    for path in paths:
        before = replay_incident(source, folder, name, path)
        after = replay_incident(modified_source, folder, name, path)
        change = incident_changes(before, after)
        incidents.append({
            "path": path, "before": before, "after": after, "change": change,
            "returns": before["status"] == "replayed" and change is not None,
        })
    return incidents


def _changed_values(old_source, new_source, folder):
    report = semantic_diff(old_source, new_source, old_folder=folder, new_folder=folder)
    return [item for item in report["compared"] if item["status"] == "changed"]


def simulate_removal(source, line, *, folder=None, name=None) -> dict:
    raw_lines = source.splitlines()
    display_file = name or "<program>"
    if line < 1 or line > len(raw_lines):
        raise EnglishError(
            f'File "{display_file}" has only {len(raw_lines)} lines (asked for line {line}).',
            teach="sentence_form",
        )
    clean_source, metadata = separate_rule_metadata(source)
    old_results, old_proved_rules, old_compiler = prove_source(clean_source, folder=folder, name=name)
    parsed_lines = read_source(clean_source, unit=old_compiler.main)
    target_node = _find_line_node(parsed_lines, line)
    if target_node is not None:
        start_line = target_node.number
        end_line = _subtree_end_line(target_node)
    else:
        start_line = line
        end_line = line

    removed_text = "\n".join(raw_lines[start_line - 1:end_line])
    modified_lines = clean_source.splitlines()
    for idx in range(start_line - 1, end_line):
        modified_lines[idx] = ""
    modified_source = "\n".join(modified_lines) + ("\n" if source.endswith("\n") else "")

    old_test_status, old_examples, old_test_err = _run_examples_safely(clean_source, folder=folder, name=name)
    old_held_examples = {
        (ex.line, ex.sentence) for ex in old_examples if ex.held and not (start_line <= ex.line <= end_line)
    } if old_test_status is True else set()

    try:
        new_results, new_proved_rules, new_compiler = prove_source(modified_source, folder=folder, name=name)
    except EnglishError as err:
        err_line = err.line.number if err.line is not None else None
        summary = f"Removing line {line} stops the program from compiling: {err.message}"
        return {
            "file": display_file,
            "removed_lines": [start_line, end_line],
            "removed_text": removed_text,
            "compiles": False,
            "compile_error": err.message,
            "error_line": err_line,
            "flipped_promises": [],
            "flipped_rules": [],
            "broken_tests": [],
            "examples_status": "unchecked",
            "loosened": [],
            "changed_values": [],
            "incidents": [],
            "summary": summary,
        }

    new_by_line = {}
    for res in new_results:
        lnum = _line_number(res.line)
        if lnum is not None:
            new_by_line.setdefault(lnum, {})[_line_text(res.line)] = res

    flipped_promises = []
    for res in old_results:
        if res.status != "holds":
            continue
        lnum = _line_number(res.line)
        if lnum is not None and start_line <= lnum <= end_line:
            continue
        nxt = new_by_line.get(lnum, {}).get(_line_text(res.line)) if lnum is not None else None
        if nxt is not None and nxt.status != "holds":
            flipped_promises.append({
                "line": lnum,
                "claim": _promise_key(res),
                "old_status": "holds",
                "new_status": nxt.status,
                "message": nxt.message,
            })

    old_rule_lines = {}
    for K in old_compiler.kinds.values():
        for rule in [*K.rules, *K.history_rules]:
            old_rule_lines[rule.text] = _line_number(rule.line)

    new_proved_set = set(new_proved_rules or ())
    flipped_rules = []
    for rtext in sorted(set(old_proved_rules or ()) - new_proved_set):
        rl = old_rule_lines.get(rtext)
        if rl is not None and start_line <= rl <= end_line:
            continue
        flipped_rules.append({"line": rl, "rule": rtext})

    new_test_status, new_examples, test_err = _run_examples_safely(modified_source, folder=folder, name=name)
    broken_tests = []
    if old_test_status is True and new_test_status is False and test_err:
        broken_tests.append({"line": None, "sentence": "", "detail": test_err})
    elif old_test_status is True and new_test_status is True:
        for ex in new_examples:
            if not ex.held and (ex.line, ex.sentence) in old_held_examples:
                broken_tests.append({
                    "line": ex.line,
                    "sentence": ex.sentence,
                    "detail": ex.fact or "Example no longer holds.",
                })
    examples_status = (
        "checked" if old_test_status is True and new_test_status is True
        else "failed" if old_test_status is False or new_test_status is False
        else "unchecked"
    )

    loosened = _loosened(old_compiler, new_compiler)
    changed_values = _changed_values(clean_source, modified_source, folder)
    incidents = _incidents_without(clean_source, modified_source, metadata, folder, name)
    different = [incident for incident in incidents if incident["change"]]

    if not (flipped_promises or flipped_rules or broken_tests or loosened or changed_values or different) and examples_status == "checked":
        summary = f"Removing lines {start_line}..{end_line} keeps compilation, proved promises, and example checks intact."
    else:
        parts = []
        for found, one, several in (
                (flipped_promises, "promise stops holding", "promises stop holding"),
                (flipped_rules, "rule is no longer proved", "rules are no longer proved"),
                (broken_tests, "example check fails", "example checks fail"),
                (loosened, "limit is lifted", "limits are lifted"),
                (changed_values, "worked-out value changes", "worked-out values change"),
                (different, "recorded incident goes differently", "recorded incidents go differently")):
            if found:
                parts.append(f"{len(found)} {one if len(found) == 1 else several}")
        if examples_status == "unchecked" and parts:
            parts.append("example checks were not run because the compiled operations are outside the inert replay subset")
        elif examples_status == "failed" and not broken_tests:
            parts.append("example checks could not complete")
        if parts:
            gone = f"line {start_line}" if start_line == end_line else f"lines {start_line} to {end_line}"
            summary = f"Without {gone}: " + "; ".join(parts) + "."
        elif examples_status == "unchecked":
            summary = (
                f"Removing lines {start_line}..{end_line} keeps compilation and proved promises intact; "
                "example checks were not run because the compiled operations are outside the inert replay subset."
            )
        else:
            summary = f"Removing lines {start_line}..{end_line} kept the proved promises intact; example checks were not run."

    return {
        "file": display_file,
        "removed_lines": [start_line, end_line],
        "removed_text": removed_text,
        "compiles": True,
        "compile_error": None,
        "error_line": None,
        "flipped_promises": flipped_promises,
        "flipped_rules": flipped_rules,
        "broken_tests": broken_tests,
        "examples_status": examples_status,
        "loosened": loosened,
        "changed_values": changed_values,
        "incidents": incidents,
        "summary": summary,
    }
