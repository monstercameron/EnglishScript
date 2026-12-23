"""Deterministic, read-only candidate discovery from explicit JSONL traces."""

from __future__ import annotations

import json
from pathlib import Path
from decimal import Decimal, InvalidOperation
import re


MAX_INPUT_BYTES = 50 * 1024 * 1024
MAX_RECORDS = 1_000_000
MAX_FIELDS = 32
MAX_EVENTS = 64
MAX_INTERMEDIATE_CHECKS = 512
MAX_INTERMEDIATE_PROOF_BYTES = 50 * 1024 * 1024


class MiningInputError(ValueError):
    pass


def _pairs_no_duplicates(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f'duplicate JSON key "{key}"')
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"non-finite JSON number {value}")


def _parse_integer(value):
    if len(value.lstrip("-")) > 128:
        raise ValueError("integer exceeds the 128-digit limit")
    return int(value)


def _parse_decimal(value):
    if len(value) > 128:
        raise ValueError("decimal exceeds the 128-character limit")
    try:
        number = Decimal(value)
    except InvalidOperation:
        raise ValueError("invalid decimal number") from None
    if not number.is_finite() or abs(number.adjusted()) > 1000:
        raise ValueError("decimal is non-finite or exceeds the exponent limit")
    return number


def _read_records(path):
    source = Path(path)
    try:
        if source.stat().st_size > MAX_INPUT_BYTES:
            raise MiningInputError(f"Input exceeds the {MAX_INPUT_BYTES}-byte safety limit.")
        raw = source.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise MiningInputError(f"Couldn't read UTF-8 trace file {source}: {error}.") from None
    if not raw.strip():
        raise MiningInputError("Trace file is empty.")
    records = []
    for line_number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line, object_pairs_hook=_pairs_no_duplicates,
                              parse_constant=_reject_constant, parse_int=_parse_integer,
                              parse_float=_parse_decimal)
        except (ValueError, RecursionError) as error:
            raise MiningInputError(f"Line {line_number} is not valid strict JSON: {error}.") from None
        if not isinstance(item, dict):
            raise MiningInputError(f"Line {line_number} must be a JSON object.")
        if set(item) - {"cycle", "event", "state"}:
            raise MiningInputError(f"Line {line_number} has unknown keys; use only cycle, event, and state.")
        cycle, event, state = item.get("cycle"), item.get("event"), item.get("state")
        if (not isinstance(cycle, (str, int)) or isinstance(cycle, bool) or not str(cycle).strip()
                or isinstance(cycle, str) and (len(cycle) > 256 or any(ord(char) < 32 or ord(char) == 127 for char in cycle))):
            raise MiningInputError(f'Line {line_number} needs a non-empty string or integer "cycle".')
        if (not isinstance(event, str) or not event.strip() or len(event) > 256
                or any(ord(char) < 32 or ord(char) == 127 for char in event)):
            raise MiningInputError(f'Line {line_number} needs a non-empty string "event".')
        if not isinstance(state, dict):
            raise MiningInputError(f'Line {line_number} needs an object "state".')
        for name, value in state.items():
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                raise MiningInputError(f'Line {line_number} state field names must be simple identifiers.')
            if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
                raise MiningInputError(f'Line {line_number} state field "{name}" must be a finite number.')
        records.append({"cycle": (type(cycle).__name__, cycle), "event": event, "state": state})
        if len(records) > MAX_RECORDS:
            raise MiningInputError(f"Trace exceeds the {MAX_RECORDS}-record safety limit.")
    if not records:
        raise MiningInputError("Trace file has no records.")
    fields = sorted({name for row in records for name in row["state"]})
    if len(fields) > MAX_FIELDS:
        raise MiningInputError(f"Trace has {len(fields)} numeric fields; the limit is {MAX_FIELDS}.")
    if len({row["event"] for row in records}) > MAX_EVENTS:
        raise MiningInputError(f"Trace has more than {MAX_EVENTS} distinct events; the limit is {MAX_EVENTS}.")
    return records


def _candidate(rule, support, observations, basis, form):
    return {"rule": rule, "support": {"observed": support, "eligible": observations, "percent": 100},
            "observations": observations,
            "status": "candidate empirical pattern; not a guarantee", "basis": basis,
            "proof_check": "not checked: no program was supplied", "form": form}


def mine_specs(path, *, min_support=3, against=None):
    """Mine fixed-template numeric and event-order patterns from strict JSONL."""
    if not isinstance(min_support, int) or isinstance(min_support, bool) or min_support < 1:
        raise MiningInputError("Minimum support must be a positive whole number.")
    records = _read_records(path)
    fields = sorted({name for row in records for name in row["state"]})
    candidates = []

    for field in fields:
        values = [row["state"][field] for row in records if field in row["state"]]
        if len(values) < min_support:
            continue
        lo, hi = min(values), max(values)
        candidates.append(_candidate(f'{field} >= {_number_text(lo)}', len(values), len(values),
                                     "observed numeric minimum", {"kind": "bound", "field": field,
                                     "operator": ">=", "value": _number_text(lo)}))
        candidates.append(_candidate(f'{field} <= {_number_text(hi)}', len(values), len(values),
                                     "observed numeric maximum", {"kind": "bound", "field": field,
                                     "operator": "<=", "value": _number_text(hi)}))

    for left_index, left in enumerate(fields):
        for right in fields[left_index + 1:]:
            pairs = [(row["state"][left], row["state"][right]) for row in records
                     if left in row["state"] and right in row["state"]]
            if len(pairs) < min_support:
                continue
            if all(a <= b for a, b in pairs):
                candidates.append(_candidate(f"{left} <= {right}", len(pairs), len(pairs),
                                             "all jointly observed row pairs",
                                             {"kind": "comparison", "left": left, "operator": "<=", "right": right}))
            if all(a >= b for a, b in pairs):
                candidates.append(_candidate(f"{left} >= {right}", len(pairs), len(pairs),
                                             "all jointly observed row pairs",
                                             {"kind": "comparison", "left": left, "operator": ">=", "right": right}))

    if len(fields) >= 3:
        for left_index, left in enumerate(fields):
            for right in fields[left_index + 1:]:
                for total in fields:
                    if total == left or total == right:
                        continue
                    count = 0
                    holds = True
                    for row in records:
                        state = row["state"]
                        if left in state and right in state and total in state:
                            if state[left] + state[right] != state[total]:
                                holds = False
                                break
                            count += 1
                    if holds and count >= min_support:
                        candidates.append(_candidate(
                            f"{left} + {right} == {total}", count, count,
                            "all jointly observed row triples",
                            {"kind": "sum_equality", "left": left, "right": right, "total": total},
                        ))

    cycles = {}
    for row in records:
        cycles.setdefault(row["cycle"], []).append(row["event"])
    events = sorted({event for sequence in cycles.values() for event in sequence})
    eligible_counts = {event: 0 for event in events}
    precedence_counts = {}
    for sequence in cycles.values():
        first_position = {}
        for index, event in enumerate(sequence):
            first_position.setdefault(event, index)
        for after, after_index in first_position.items():
            eligible_counts[after] += 1
            for before, before_index in first_position.items():
                if before_index < after_index:
                    key = (before, after)
                    precedence_counts[key] = precedence_counts.get(key, 0) + 1
    for before in events:
        for after in events:
            if before == after:
                continue
            eligible = eligible_counts[after]
            if eligible < min_support:
                continue
            if precedence_counts.get((before, after), 0) == eligible:
                candidates.append(_candidate(f'{json.dumps(before, ensure_ascii=False)} precedes {json.dumps(after, ensure_ascii=False)}', eligible,
                                             eligible, "cycles containing the later event",
                                             {"kind": "lifecycle"}))

    candidates.sort(key=lambda item: (item["rule"].casefold(), item["rule"]))
    report = {
        "kind": "englishscript.spec-mining",
        "version": 1,
        "records": len(records),
        "cycles": len(cycles),
        "minimum_support": min_support,
        "candidates": candidates,
        "evidence_limits": [
            "Patterns describe only the supplied finite trace and fixed templates.",
            "A 100% observed support rate is not a universal guarantee and may be spurious.",
            "No candidate was automatically installed, written to source, or promoted to a promise.",
        ],
    }
    if against is not None:
        _check_against_program(report, against)
    else:
        report["evidence_limits"].append(
            "Without --against, proof checks are not run because trace fields have no declared binding to program variables."
        )
    return report


def _form_names(form):
    if form["kind"] == "bound":
        return [form["field"]]
    if form["kind"] == "sum_equality":
        return [form["left"], form["right"], form["total"]]
    return [form["left"], form["right"]]


def _insert_claim_at(source_lines, after_line, indent, claim):
    before = "".join(source_lines[:after_line])
    if before and not before.endswith(("\n", "\r")):
        before += "\n"
    after = "".join(source_lines[after_line:])
    return f"{before}{indent}{claim}\n{after}", after_line + 1


def _applicable_checkpoints(checkpoints, names):
    selected = []
    seen_initial = False
    seen_positions = set()
    for after_line, declared, indent, target in checkpoints:
        if not (names <= declared):
            continue
        if seen_initial and target is not None and target not in names:
            continue
        seen_initial = True
        pos = (after_line, indent)
        if pos in seen_positions:
            continue
        seen_positions.add(pos)
        selected.append(pos)
    return selected


def _check_against_program(report, path):
    from . import EnglishError, compile_source, prove_source

    source_path = Path(path)
    try:
        if source_path.stat().st_size > MAX_INPUT_BYTES:
            raise MiningInputError(f"Program exceeds the {MAX_INPUT_BYTES}-byte safety limit.")
        source = source_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise MiningInputError(f"Couldn't read UTF-8 program {source_path}: {error}.") from None
    folder = str(source_path.resolve().parent)
    try:
        compiled = compile_source(source, folder=folder, name=str(source_path))
    except EnglishError as error:
        raise MiningInputError(f"Couldn't check the supplied program: {error.message}") from None
    compiler = compiled.compiler
    refinements = getattr(compiler, "refinements", {})
    bindings = {}
    for name, binding in compiler.globals.names.items():
        if binding.unit is not compiler.unit or not binding.let:
            continue
        if binding.type == "number":
            numeric = True
        else:
            refinement = refinements.get(binding.type)
            numeric = bool(refinement and refinement.base_type == "number")
        if numeric:
            bindings[binding.name] = binding

    line_claims = []
    claims = []
    for item in report["candidates"]:
        form = item["form"]
        if form["kind"] == "lifecycle":
            item["proof_check"] = "unknown: lifecycle events have no numeric variable binding"
            continue
        names = _form_names(form)
        if any(name not in bindings or bindings[name].name != name for name in names):
            item["proof_check"] = "unknown: exact top-level numeric variable binding not found"
            continue
        if form["kind"] == "bound":
            direction = "at least" if form["operator"] == ">=" else "at most"
            claim = f"In every case, {form['field']} is {direction} {form['value']}."
        elif form["kind"] == "sum_equality":
            claim = f"In every case, {form['left']} + {form['right']} is {form['total']}."
        else:
            direction = "at least" if form["operator"] == ">=" else "at most"
            claim = f"In every case, {form['left']} is {direction} {form['right']}."
        claims.append(claim)
        line_claims.append(item)

    if claims:
        source_lines = source.splitlines(keepends=True)
        checkpoints, unsupported_reason = _proof_checkpoints(compiled, bindings, source_lines)
        final_state_needed = (
            not checkpoints or
            checkpoints[-1][0] != len(source_lines) or
            checkpoints[-1][2] != ""
        )
        per_item_points = [
            _applicable_checkpoints(checkpoints, set(_form_names(item["form"])))
            for item in line_claims
        ]
        check_count = sum(len(points) for points in per_item_points)
        if final_state_needed:
            check_count += len(claims)
        if check_count > MAX_INTERMEDIATE_CHECKS:
            unsupported_reason = f"more than {MAX_INTERMEDIATE_CHECKS} intermediate proof checks would be needed"
        if not checkpoints:
            unsupported_reason = unsupported_reason or "no compiled assignment checkpoints were available"

        if unsupported_reason is None:
            proof_bytes = 0
            for index, item in enumerate(line_claims):
                applicable = per_item_points[index]
                checks = []
                for after_line, indent in applicable:
                    claim_source, target_line = _insert_claim_at(
                        source_lines, after_line, indent, claims[index]
                    )
                    claim_bytes = len(claim_source.encode("utf-8"))
                    proof_bytes += claim_bytes
                    if claim_bytes > MAX_INPUT_BYTES or proof_bytes > MAX_INTERMEDIATE_PROOF_BYTES:
                        unsupported_reason = f"intermediate proof sources would exceed the {MAX_INTERMEDIATE_PROOF_BYTES}-byte aggregate safety limit"
                        break
                    try:
                        results, _, _ = prove_source(claim_source, folder=folder, name=str(source_path))
                        result = next((result for result in results if result.line is not None
                                       and result.line.number == target_line), None)
                        checks.append(result)
                    except EnglishError as error:
                        checks.append(error)
                if unsupported_reason is None and final_state_needed:
                    final_source = source if source.endswith(("\n", "\r")) else source + "\n"
                    claim_source = final_source + claims[index] + "\n"
                    target_line = len(final_source.splitlines()) + 1
                    claim_bytes = len(claim_source.encode("utf-8"))
                    proof_bytes += claim_bytes
                    if claim_bytes > MAX_INPUT_BYTES or proof_bytes > MAX_INTERMEDIATE_PROOF_BYTES:
                        unsupported_reason = f"intermediate proof sources would exceed the {MAX_INTERMEDIATE_PROOF_BYTES}-byte aggregate safety limit"
                    else:
                        try:
                            results, _, _ = prove_source(claim_source, folder=folder, name=str(source_path))
                            result = next((result for result in results if result.line is not None
                                           and result.line.number == target_line), None)
                            checks.append(result)
                        except EnglishError as error:
                            checks.append(error)
                if unsupported_reason is not None:
                    break
                if not applicable:
                    item["proof_check"] = "unknown: no compiled checkpoint followed all declared variables"
                elif any(isinstance(result, EnglishError) for result in checks):
                    error = next(result for result in checks if isinstance(result, EnglishError))
                    item["proof_check"] = f"unknown: prover could not check an intermediate source state ({error.message})"
                elif any(result is None for result in checks):
                    item["proof_check"] = "unknown: prover returned no result for an intermediate source state"
                elif any(result.status == "fails" for result in checks):
                    failed = next(result for result in checks if result.status == "fails")
                    if len(checks) == 1 and not final_state_needed:
                        item["proof_check"] = f"counterexample at the end of the supplied program only: {failed.message}"
                    else:
                        item["proof_check"] = f"counterexample at an intermediate source state: {failed.message}"
                elif all(result.status == "holds" for result in checks):
                    if len(checks) == 1 and not final_state_needed:
                        item["proof_check"] = "established by the prover at the end of the supplied program only"
                    else:
                        item["proof_check"] = "established by the prover at every checked source state"
                else:
                    unknown = next(result for result in checks if result.status != "holds")
                    item["proof_check"] = f"unknown at an intermediate source state: {unknown.message}"

        if unsupported_reason is not None:
            _check_final_state_claims(source, claims, line_claims, source_path, folder)
            report["evidence_limits"].append(
                f"Intermediate-state checking was skipped because {unsupported_reason}; numeric claims were checked only at the final program state."
            )
    report["program_scope"] = str(source_path)
    report["evidence_limits"].append(
        "--against checks each compiled assignment checkpoint (flat top-level Let or Set, augmented assignment, and If/Otherwise branches) and the final state when needed; these are static checks, not a runtime execution trace."
    )


def _line_indent(source_lines, line_number):
    if 1 <= line_number <= len(source_lines):
        match = re.match(r"^([ \t]*)", source_lines[line_number - 1])
        if match:
            return match.group(1)
    return ""


def _walk_checkpoint_steps(sym_steps, bindings, source_lines, declared, checkpoints, *, at_top_level):
    from .prover import SAsk, SAssign, SAugAssign, SIf, SNoop, SPromise, SSeq

    current_declared = set(declared)
    for sym in sym_steps:
        if sym is None:
            continue
        if isinstance(sym, SSeq):
            updated, reason = _walk_checkpoint_steps(
                sym.steps, bindings, source_lines, current_declared, checkpoints,
                at_top_level=at_top_level,
            )
            if reason is not None:
                return current_declared, reason
            current_declared = updated
            continue
        if isinstance(sym, SAssign):
            line = getattr(sym, "line", None)
            if line is None or line.children:
                return current_declared, "an assignment statement has an unsupported nested block layout"
            if sym.target_kind != "var":
                continue
            if at_top_level and sym.target in bindings and line.tokens and line.tokens[0].is_word("let"):
                current_declared.add(sym.target)
            indent = _line_indent(source_lines, line.number)
            checkpoints.append((line.end_number, frozenset(current_declared), indent, sym.target))
            continue
        if isinstance(sym, SAugAssign):
            line = getattr(sym, "line", None)
            if line is None or line.children:
                return current_declared, "an assignment statement has an unsupported nested block layout"
            if sym.target_kind != "var":
                continue
            indent = _line_indent(source_lines, line.number)
            checkpoints.append((line.end_number, frozenset(current_declared), indent, sym.target))
            continue
        if isinstance(sym, SAsk):
            line = getattr(sym, "line", None)
            if line is None or line.children:
                return current_declared, "an ask statement has an unsupported nested block layout"
            if at_top_level and sym.slot in bindings:
                current_declared.add(sym.slot)
                indent = _line_indent(source_lines, line.number)
                checkpoints.append((line.end_number, frozenset(current_declared), indent, sym.slot))
            continue
        if isinstance(sym, SIf):
            for _, branch_steps in sym.branches:
                _, reason = _walk_checkpoint_steps(
                    branch_steps, bindings, source_lines, current_declared, checkpoints,
                    at_top_level=False,
                )
                if reason is not None:
                    return current_declared, reason
            if sym.else_steps:
                _, reason = _walk_checkpoint_steps(
                    sym.else_steps, bindings, source_lines, current_declared, checkpoints,
                    at_top_level=False,
                )
                if reason is not None:
                    return current_declared, reason
            continue
        if isinstance(sym, (SNoop, SPromise)) or type(sym).__name__ in ("SOutput", "SRefinementCheck"):
            continue
        return current_declared, "the program contains a loop, verb call, or unsupported step outside straight-line and If/Otherwise intermediate checking"
    return current_declared, None


def _proof_checkpoints(compiled, bindings, source_lines):
    if len(compiled.compiler.chapters) > 1:
        return [], "program imports include additional chapters"
    sym_steps = [getattr(step, "sym", None) for step in compiled.steps]
    checkpoints = []
    _, reason = _walk_checkpoint_steps(
        sym_steps, bindings, source_lines, set(), checkpoints, at_top_level=True
    )
    if reason is not None:
        return [], reason
    return checkpoints, None


def _check_final_state_claims(source, claims, line_claims, source_path, folder):
    from . import EnglishError, prove_source

    prefix = source if source.endswith(("\n", "\r")) else source + "\n"
    claim_source = prefix + "\n".join(claims) + "\n"
    if len(claim_source.encode("utf-8")) > MAX_INPUT_BYTES:
        for item in line_claims:
            item["proof_check"] = f"unknown: final-state proof source exceeds the {MAX_INPUT_BYTES}-byte safety limit"
        return
    first_line = len(prefix.splitlines()) + 1
    try:
        results, _, _ = prove_source(claim_source, folder=folder, name=str(source_path))
    except EnglishError as error:
        for item in line_claims:
            item["proof_check"] = f"unknown: prover could not check the end-state claim ({error.message})"
        return
    by_line = {result.line.number: result for result in results if result.line is not None}
    for offset, item in enumerate(line_claims):
        result = by_line.get(first_line + offset)
        if result is None:
            item["proof_check"] = "unknown: prover returned no result for the end-state claim"
        elif result.status == "holds":
            item["proof_check"] = "established by the prover at the end of the supplied program only"
        elif result.status == "fails":
            item["proof_check"] = f"counterexample at the end of the supplied program only: {result.message}"
        else:
            item["proof_check"] = f"unknown at the end of the supplied program: {result.message}"


def _number_text(value):
    if isinstance(value, Decimal):
        return format(value, "f")
    return str(value)


def format_report(report):
    lines = [f"Observed {report['records']} records in {report['cycles']} cycles.",
             f"Minimum support: {report['minimum_support']} observations."]
    if not report["candidates"]:
        lines.append("No fixed-template patterns met the support threshold.")
    for item in report["candidates"]:
        lines.append(f"Candidate only ({item['observations']}/{item['observations']} observed): {item['rule']}")
        lines.append(f"  Proof check: {item['proof_check']}")
    lines.extend(("Evidence limits:", *(f"- {limit}" for limit in report["evidence_limits"])))
    return "\n".join(lines)
