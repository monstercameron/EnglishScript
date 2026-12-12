from __future__ import annotations

from pathlib import Path
import hashlib
import re

_REPLAY_ALLOWED_OPERATIONS = frozenset({
    "Compiler.ask_model.<locals>.step",
    "Compiler.create_thing.<locals>.step",
    "Compiler.define_rule.<locals>.step",
    "Compiler.example.<locals>.step",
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
        historical_program = None
        historical_sha256 = None
        if rest:
            match = re.match(r'\[\s*verified\s+by\s+', rest, re.IGNORECASE)
            if match is not None:
                value_result = _read_string(rest, match.end())
                if value_result is None:
                    continue
                verified_by, after_value = value_result
                if rest[after_value:].strip() != "]":
                    continue
            else:
                match = re.match(r'\[\s*pinned\s+program\s+', rest, re.IGNORECASE)
                if match is None:
                    continue
                value_result = _read_string(rest, match.end())
                if value_result is None:
                    continue
                historical_program, after_path = value_result
                digest_match = re.match(r'\s+with\s+SHA-256\s+', rest[after_path:], re.IGNORECASE)
                if digest_match is None:
                    continue
                value_result = _read_string(rest[after_path + digest_match.end():], 0)
                if value_result is None:
                    continue
                historical_sha256, after_digest = value_result
                if rest[after_path + digest_match.end() + after_digest:].strip() != "]":
                    continue
        return because_start, reason, verified_by, historical_program, historical_sha256
    return None


def separate_rule_metadata(source):
    """Return parseable source and trailing rule metadata indexed by source line."""
    lines = source.splitlines()
    metadata = {}
    for number, line in enumerate(lines, 1):
        found = _metadata_suffix(line)
        if found is None:
            continue
        start, reason, verified_by, historical_program, historical_sha256 = found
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
        if historical_program is not None:
            metadata[number]["historical_program"] = historical_program
            metadata[number]["historical_sha256"] = historical_sha256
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


def resolve_pinned_program(folder, relative_path, sha256):
    """Read a project-local historical source only when its exact bytes match a pin."""
    if not isinstance(relative_path, str) or not relative_path.strip():
        return {"status": "refused", "detail": "Historical program path must be a non-empty project-relative path."}
    if not isinstance(sha256, str) or re.fullmatch(r"[0-9a-f]{64}", sha256) is None:
        return {"status": "refused", "detail": "Historical program pin must be a lowercase SHA-256 digest."}
    base = Path(folder).resolve()
    candidate = Path(relative_path)
    if candidate.is_absolute():
        return {"status": "refused", "path": relative_path,
                "detail": "Historical program path must stay inside the project folder."}
    resolved = (base / candidate).resolve()
    try:
        resolved.relative_to(base)
    except ValueError:
        return {"status": "refused", "path": relative_path,
                "detail": "Historical program path must stay inside the project folder."}
    try:
        contents = resolved.read_bytes()
    except FileNotFoundError:
        return {"status": "missing", "path": relative_path,
                "detail": f'Historical program "{relative_path}" was not found.'}
    except OSError as error:
        return {"status": "unreadable", "path": relative_path, "detail": str(error)}
    actual = hashlib.sha256(contents).hexdigest()
    if actual != sha256:
        return {"status": "mismatch", "path": relative_path, "expected_sha256": sha256,
                "actual_sha256": actual, "detail": "Historical program bytes do not match the recorded SHA-256 pin."}
    try:
        source = contents.decode("utf-8")
    except UnicodeDecodeError:
        return {"status": "unreadable", "path": relative_path,
                "detail": "Historical program is not UTF-8 text."}
    return {"status": "pinned", "path": relative_path, "sha256": actual,
            "resolved": resolved, "source": source}


def compare_pinned_examples(folder, relative_path, sha256, candidate_source, *, candidate_name=None):
    """Compare explicit deterministic examples in a pinned program and its candidate."""
    pin = resolve_pinned_program(folder, relative_path, sha256)
    source = pin.pop("source", None)
    pin.pop("resolved", None)
    if pin["status"] != "pinned":
        return {"status": pin["status"], "historical": pin, "examples": None,
                "detail": pin.get("detail")}

    from .compiler import compile_source
    from .lexer import EnglishError

    def outcomes(text, name):
        try:
            program = compile_source(text, folder=folder, name=name)
            safety = replay_safety_reason(program)
            if safety:
                return None, safety
            examples = program.test(seed=0)
            return [(example.sentence, bool(example.held), example.fact) for example in examples], None
        except EnglishError as error:
            return None, error.message
        except Exception as error:
            return None, f"Example run stopped: {type(error).__name__}: {error}"

    old, old_error = outcomes(source, str(pin["path"]))
    new, new_error = outcomes(candidate_source, candidate_name)
    if old_error or new_error:
        return {"status": "unchecked", "historical": pin,
                "historical_detail": old_error, "candidate_detail": new_error,
                "examples": None,
                "detail": "The comparison needs both programs to compile and run inside the inert deterministic subset."}

    # Preserve duplicate examples by matching their authored sentence in source order.
    from collections import defaultdict, deque
    old_by_sentence = defaultdict(deque)
    new_by_sentence = defaultdict(deque)
    for item in old:
        old_by_sentence[item[0]].append(item[1:])
    for item in new:
        new_by_sentence[item[0]].append(item[1:])
    regressions, repairs, unchanged, added, removed = [], [], [], [], []
    for sentence in dict.fromkeys([item[0] for item in old] + [item[0] for item in new]):
        before = old_by_sentence[sentence]
        after = new_by_sentence[sentence]
        while before and after:
            prior, current = before.popleft(), after.popleft()
            item = {"example": sentence, "historical_held": prior[0], "candidate_held": current[0]}
            if prior[0] and not current[0]:
                item["candidate_fact"] = current[1]
                regressions.append(item)
            elif not prior[0] and current[0]:
                repairs.append(item)
            else:
                unchanged.append(item)
        removed.extend({"example": sentence, "historical_held": result[0]} for result in before)
        added.extend({"example": sentence, "candidate_held": result[0], "candidate_fact": result[1]} for result in after)
    return {"status": "compared", "historical": pin,
            "examples": {"historical_count": len(old), "candidate_count": len(new),
                         "regressions": regressions, "repairs": repairs, "unchanged": unchanged,
                         "removed": removed, "added": added},
            "detail": "Compared explicit examples with seed 0; this does not establish an unrecorded incident outcome."}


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
