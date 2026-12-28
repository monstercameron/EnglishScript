from __future__ import annotations

from pathlib import Path
import hashlib
import json
import re

from .lexer import EnglishError, read_source

REPLAY_REFUSALS = {
    "web": "contacts the web",
    "files": "reads or writes files",
    "outside information": "reads the clock, chance or other outside information",
}
REPLAY_SENTENCES = 100_000


class _ReplayTooLong(Exception):
    pass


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


def read_with_reasons(source, unit=None):
    """The sentences of a file as written, and {line number: what its recorded reason says}."""
    clean, metadata = separate_rule_metadata(source)
    said = {number: json.dumps({name: value for name, value in record.items() if name != "source_line"},
                               ensure_ascii=False, sort_keys=True) for number, record in metadata.items()}
    return read_source(clean, unit=unit), said


def reasons_in(lines, said):
    """The recorded reasons of these sentences and what is below them, in order."""
    found = []
    for line in lines:
        if line.number in said:
            found.append(f"REASON:{said[line.number]}")
        found += reasons_in(line.children, said)
    return found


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

    compared = compare_examples(source, candidate_source, folder, str(pin["path"]), candidate_name)
    return {**compared, "historical": pin}


def _example_outcomes(text, folder, name):
    from .compiler import compile_source

    try:
        program = compile_source(text, folder=folder, name=name)
    except EnglishError as error:
        return None, error.message
    unsafe = replay_safety_reason(program)
    if unsafe:
        return None, unsafe
    run = replay(program)
    if run["status"] != "finished":
        return None, run["detail"]
    return [(example.sentence, bool(example.held), example.fact) for example in run["examples"]], None


def compare_examples(source, candidate_source, folder, name=None, candidate_name=None):
    """Compare the outcome of every explicit example in two versions of a program."""
    old, old_error = _example_outcomes(source, folder, name)
    new, new_error = _example_outcomes(candidate_source, folder, candidate_name)
    if old_error or new_error:
        return {"status": "unchecked",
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
    return {"status": "compared",
            "examples": {"historical_count": len(old), "candidate_count": len(new),
                         "regressions": regressions, "repairs": repairs, "unchanged": unchanged,
                         "removed": removed, "added": added},
            "detail": "Compared explicit examples with seed 0; this does not establish an unrecorded incident outcome."}


def replay_safety_reason(program):
    """Why running the program again could reach outside it, or None when it is closed."""
    compiler = program.compiler
    if compiler.libraries:
        return "The program loads a library, whose runtime effects are not isolated."
    if getattr(compiler, "project", None) is not None:
        return "The program uses project configuration whose runtime effects are not isolated."
    for barrier, does in REPLAY_REFUSALS.items():
        line = compiler.replay_barriers.get(barrier)
        if line is not None:
            return f"The program {does} (line {line.number}), which is outside the inert replay subset."
    return None


def replay(program, transcript=None, seed=0):
    """Run a closed program with nobody asked and nothing written, and report what it did."""
    output, sentences = [], 0
    examples = []

    def count(*_):
        nonlocal sentences
        sentences += 1
        if sentences > REPLAY_SENTENCES:
            raise _ReplayTooLong

    listeners = {} if transcript is None else {
        "model": transcript.model, "judge": transcript.judge, "judges": transcript.judges}
    report = {"status": "finished", "detail": None, "line": None}
    try:
        world = program.run(out=output.append, ask=lambda _question: None, trace=count, testing=True,
                            simulated=True, seed=seed, **listeners)
        examples = world.testing
    except _ReplayTooLong:
        report.update(status="unfinished", detail=f"The program did not finish within {REPLAY_SENTENCES:,} sentences.")
    except EnglishError as error:
        report.update(status="stopped", detail=error.message, line=error.line.number if error.line is not None else None)
    except Exception as error:
        report.update(status="stopped", detail=f"{type(error).__name__}: {error}")
    return {**report, "output": output, "examples": examples}


def replay_incident(source, folder, name, path):
    """Replay the answers recorded for an incident against one version of a program."""
    from .compiler import compile_source
    from .models import Transcript

    record = resolve_recorded_transcript(folder, path)
    resolved = record.pop("resolved", None)
    record["verified"] = False
    if record["status"] != "recorded":
        return record
    try:
        program = compile_source(separate_rule_metadata(source)[0], folder=folder, name=name, prove=False)
    except EnglishError as error:
        return {**record, "status": "failed", "detail": error.message}
    unsafe = replay_safety_reason(program)
    if unsafe:
        return {**record, "status": "unchecked", "detail": unsafe}
    transcript = Transcript(resolved)
    recorded = len(transcript.kept)
    if not recorded:
        return {**record, "status": "unchecked", "entries": 0,
                "detail": "The transcript has no recorded model or judge answers to replay."}
    run = replay(program, transcript)
    record.update(entries=recorded - len(transcript.kept), output=run["output"],
                  broken_examples=[example.sentence for example in run["examples"] if not example.held])
    if run["status"] != "finished":
        return {**record, "status": "failed", "detail": run["detail"], "stopped_at": run["line"]}
    if transcript.kept:
        return {**record, "status": "unchecked", "unused_entries": len(transcript.kept),
                "detail": "The program finished without using every recorded answer."}
    return {**record, "status": "replayed", "completed": True,
            "detail": "The program completed with the recorded answers. The transcript contains no expected outcome to verify."}


def incident_changes(before, after):
    """What differs between two replays of one incident, in words, or None when they agree."""
    def told(record):
        if record["status"] == "failed":
            return f"stops: {record['detail']}"
        said = "; ".join(record["output"])
        broken = "".join(f' This does not hold: "{sentence}"' for sentence in record["broken_examples"])
        return (f"finishes and says: {said}" if said else "finishes without saying anything") + broken

    ran = ("replayed", "failed", "unchecked")
    if before["status"] not in ran or after["status"] not in ran or "output" not in before or "output" not in after:
        return None
    was, now = told(before), told(after)
    return None if was == now else {"before": was, "after": now}


def previous_version(folder, blamed):
    """The file as it was before the commit that last changed a line, or None."""
    import subprocess

    if not blamed.get("previous"):
        return None
    commit, path = blamed["previous"]
    shown = subprocess.run(["git", "-C", str(folder), "show", f"{commit}:{path}"],
                           capture_output=True, timeout=5, check=False)
    if shown.returncode != 0:
        return None
    try:
        return shown.stdout.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        return None


def _uses_chapters(source):
    from .imports import import_parts

    imports = (import_parts(line.tokens[2:]) for line in read_source(separate_rule_metadata(source)[0])
               if len(line.tokens) > 2 and line.tokens[0].is_word("use") and line.tokens[1].is_word("the"))
    return any(found is not None and found[0].startswith("chapter") for found in imports)


def original_behavior(source, folder, name, blamed, transcript_path=None):
    """Compare the program with the version before a line was written: its examples and its incident."""
    old_source = previous_version(folder, blamed)
    if old_source is None:
        return None
    commit = blamed["previous"][0]
    if _uses_chapters(old_source) or _uses_chapters(source):
        return {"commit": commit, "status": "unchecked",
                "detail": "The program uses chapters, which may have changed since."}
    found = {"commit": commit, "status": "compared", "examples": compare_examples(
        separate_rule_metadata(old_source)[0], separate_rule_metadata(source)[0], folder, name, name)}
    if transcript_path:
        before = replay_incident(old_source, folder, name, transcript_path)
        after = replay_incident(source, folder, name, transcript_path)
        found["incident"] = {"before": before, "after": after, "change": incident_changes(before, after)}
    return found
