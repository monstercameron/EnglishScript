from __future__ import annotations

from pathlib import Path
import re

_REPLAY_ALLOWED_OPERATIONS = frozenset({
    "Compiler.ask_model.<locals>.step",
    "Compiler.create_thing.<locals>.step",
    "Compiler.define_rule.<locals>.step",
    "Compiler.finish_assignment.<locals>.step",
    "Compiler.let.<locals>.step",
    "Compiler.say.<locals>.<lambda>",
})

def _read_string(text, start):
    if start >= len(text) or text[start] != '"':
        return None
    value = []
    pos = start + 1
    while pos < len(text):
        if text[pos] != '"':
            value.append(text[pos])
            pos += 1
        elif pos + 1 < len(text) and text[pos + 1] == '"':
            value.append('"')
            pos += 2
        else:
            return "".join(value), pos + 1
    return None


def _metadata_suffix(text):
    end = len(text)
    while end and text[end - 1].isspace():
        end -= 1
    if end and text[end - 1] == ".":
        end -= 1
        while end and text[end - 1].isspace():
            end -= 1
    suffix = text[:end]
    quote_ranges = []
    pos = 0
    while pos < len(suffix):
        if suffix[pos] != '"':
            pos += 1
            continue
        found = _read_string(suffix, pos)
        if found is None:
            return None
        _, after = found
        quote_ranges.append((pos, after))
        pos = after
    for begin, _ in reversed(quote_ranges):
        word_start = begin
        while word_start and suffix[word_start - 1].isspace():
            word_start -= 1
        because_start = word_start - len("because")
        if because_start < 0 or suffix[because_start:word_start].casefold() != "because":
            continue
        if because_start and (suffix[because_start - 1].isalnum() or suffix[because_start - 1] == "_"):
            continue
        reason_result = _read_string(suffix, begin)
        if reason_result is None:
            continue
        reason, after_reason = reason_result
        rest = suffix[after_reason:].strip()
        verified_by = None
        if rest:
            match = re.match(r'\[\s*verified\s+by\s+', rest, re.IGNORECASE)
            if match is None:
                continue
            value_result = _read_string(rest, match.end())
            if value_result is None:
                continue
            verified_by, after_value = value_result
            if rest[after_value:].strip() != "]":
                continue
        return because_start, reason, verified_by
    return None


def separate_rule_metadata(source):
    """Return parseable source and trailing rule metadata indexed by source line."""
    lines = source.splitlines()
    metadata = {}
    for number, line in enumerate(lines, 1):
        found = _metadata_suffix(line)
        if found is None:
            continue
        start, reason, verified_by = found
        if not reason.strip() or (verified_by is not None and not verified_by.strip()):
            continue
        sentence = line[:start].rstrip()
        if not sentence:
            continue
        normalized = sentence.casefold()
        if not (
            normalized.startswith(("in every case ", "in every case,"))
            or "provably" in normalized
            or "works only when" in normalized
            or normalized.startswith("by the end ")
            or (" may " in f" {normalized} ")
        ):
            continue
        lines[number - 1] = sentence + "." + " " * (len(line) - len(sentence) - 1)
        metadata[number] = {
            "reason": reason,
            "verified_by": verified_by,
            "source_line": number,
        }
    clean_source = "\n".join(lines)
    if source.endswith(("\n", "\r")):
        clean_source += "\n"
    return clean_source, metadata


def resolve_recorded_transcript(folder, relative_path):
    """Resolve an incident path inside its project and validate it as JSONL."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return {"status": "refused", "detail": "Replay path must be a non-empty project-relative path."}
    base = Path(folder).resolve()
    candidate = Path(relative_path)
    if candidate.is_absolute():
        return {"status": "refused", "path": relative_path,
                "detail": "Replay path must stay inside the project folder."}
    resolved = (base / candidate).resolve()
    try:
        resolved.relative_to(base)
    except ValueError:
        return {"status": "refused", "path": relative_path,
                "detail": "Replay path must stay inside the project folder."}
    if not resolved.is_file():
        return {"status": "missing", "path": relative_path,
                "detail": f'Replay file "{relative_path}" was not found.'}
    try:
        from .models import Transcript
        Transcript(resolved)
    except Exception as error:
        detail = getattr(error, "message", str(error))
        return {"status": "unreadable", "path": relative_path, "detail": detail}
    return {"status": "recorded", "path": relative_path, "resolved": resolved}


def replay_safety_reason(program, *, transcript=False):
    compiler = getattr(program, "compiler", None)
    if compiler is None:
        return "The compiled operation list is unavailable for a safety check."
    if getattr(compiler, "libraries", None):
        return "The program loads a library, whose runtime effects are not isolated."
    main = getattr(compiler, "main", None)
    if getattr(main, "uses", None):
        return "The program imports a chapter, whose runtime effects are not isolated."
    if getattr(compiler, "project", None) is not None:
        return "The program uses project configuration whose runtime effects are not isolated."
    if any(getattr(compiler, label, None) for label in ("reaction_effects", "settled_effects", "keeper_effects")):
        return "The program has reactions or ongoing work outside the inert replay subset."
    for label in ("procs", "workouts"):
        view = getattr(compiler, label, None)
        if view is not None and list(view.every()):
            return "The program defines callable code whose complete runtime effects are not isolated."
    for step in program.steps:
        closure = getattr(step, "__closure__", None) or ()
        operations = [cell.cell_contents for cell in closure if callable(cell.cell_contents)]
        allowed = _REPLAY_ALLOWED_OPERATIONS
        if transcript:
            allowed = allowed | {
                "Compiler.ask_model.<locals>.step",
                "Compiler.judge.<locals>.step",
            }
        if len(operations) != 1 or operations[0].__qualname__ not in allowed:
            return "The program has a compiled operation outside the inert replay subset."
    return None
