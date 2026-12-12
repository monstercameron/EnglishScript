"""Lower the proposed ``Depending on ... in full`` form.

This is deliberately a source-to-source pass: finite domains are obtained from
declared types, never guessed from the arms.  It expands the checked finite
product to ordinary, single-valued cases understood by the current compiler.
"""

from __future__ import annotations

import itertools
import re


_ENUM = re.compile(r"^\s*An?\s+(.+?)\s+is one of\s+(.+?)\.\s*$", re.I)
_RANGE = re.compile(r"^\s*An?\s+(.+?)\s+is a whole number (?:from\s+(-?\d+)\s+through|between\s+(-?\d+)\s+and)\s+(-?\d+)\.\s*$", re.I)
_RECORD = re.compile(r"^\s*A\s+(.+?)\s+has:\s*$", re.I)
_FIELD = re.compile(r"\b(?:some|an?)\s+([a-z][a-z0-9 ]*?)\s+\(([^)]+)\)", re.I)
_RETURN = re.compile(r"^\s*To work out the (.+?)\s*\(([^)]+)\)(?:\s+.+)?:\s*$", re.I)
_OUT = re.compile(r"^\s*To (.+?),\s+giving (?:an?\s+)?(.+?)\s*\(([^)]+)\):\s*$", re.I)
_FULL = re.compile(r"^(\s*)Depending on (.+?)(?:, covering every case| in full):\s*$", re.I)
_LET = re.compile(r"^\s*Let the (.+?) be (.+?)\.\s*$|^\s*Let (.+?) be (.+?)\.\s*$", re.I)


def _split_choices(text: str) -> list[str]:
    text = re.sub(r"\s+or\s+", ",", text.strip(), flags=re.I)
    return [part.strip().strip('"') for part in text.split(",") if part.strip()]


def _domains(declarations: str) -> tuple[dict[str, tuple[str, ...]], dict[str, str]]:
    domains: dict[str, tuple[str, ...]] = {}
    fields: dict[str, str] = {}
    lines = re.sub(r",\s*\n[ \t]+", ", ", declarations).splitlines()
    for line in lines:
        match = _ENUM.match(line)
        if match:
            domains[match[1].strip().casefold()] = tuple(_split_choices(match[2]))
        match = _RANGE.match(line)
        if match:
            start, end = int(match[2] or match[3]), int(match[4])
            if end >= start and end - start <= 4096:
                domains[match[1].strip().casefold()] = tuple(map(str, range(start, end + 1)))
    in_record = False
    for line in lines:
        group = _RECORD.match(line)
        if group:
            in_record = True
            continue
        if line.strip() and not line[0].isspace():
            in_record = False
        field_line = re.sub(r"^\s*An?\s+.+?\s+(?:also\s+)?has\s+", "", line, flags=re.I)
        is_flat_record = field_line != line
        if not is_flat_record and not in_record:
            continue
        for match in _FIELD.finditer(field_line):
            name = match[1].strip().casefold()
            type_name = match[2].split(",", 1)[0].strip().casefold()
            previous = fields.get(name)
            if previous is None or previous not in domains or type_name in domains:
                fields[name] = type_name
    return domains, fields


def _type_aliases(declarations: str) -> tuple[dict[str, str], dict[str, str]]:
    returns: dict[str, str] = {}
    outputs: dict[str, str] = {}
    for line in declarations.splitlines():
        match = _RETURN.match(line)
        if match:
            returns[match[1].strip().casefold()] = match[2].strip().casefold()
        match = _OUT.match(line)
        if match:
            outputs[match[1].strip().casefold()] = match[3].strip().casefold()
    return returns, outputs


def _lookup_expr_type(expr: str, fields: dict[str, str], returns: dict[str, str],
                      outputs: dict[str, str]) -> str | None:
    expr = expr.strip().rstrip(".").casefold()
    prop = re.search(r"(?:'s|’s)\s+(?:the\s+)?([a-z][a-z0-9 ]*)$", expr)
    if prop:
        name = prop[1].strip()
        if name in fields:
            return fields[name]
    call = re.match(r"(?:the\s+)?(.+?)\s+of\s+.+$", expr)
    if call:
        phrase = call[1].strip()
        if phrase.startswith("the "):
            phrase = phrase[4:]
        if phrase in returns:
            return returns[phrase]
        for name, type_name in returns.items():
            if phrase.startswith(name + " "):
                return type_name
    for phrase, type_name in outputs.items():
        if expr == phrase or expr.startswith(phrase + " "):
            return type_name
    return None


def _local_types(source: str, fields: dict[str, str], returns: dict[str, str],
                 outputs: dict[str, str]) -> dict[str, str]:
    result: dict[str, str] = {}
    source_indent = None
    for line in source.splitlines():
        indent = len(line) - len(line.lstrip())
        if source_indent is not None and line.strip() and indent <= source_indent:
            source_indent = None
        if re.fullmatch(r"\s*From (?:the )?[a-z][a-z0-9 ]*:\s*", line, re.I):
            source_indent = indent
        elif source_indent is not None:
            field = re.fullmatch(r"\s*([a-z][a-z0-9 ]*?)\s*\(([^()]+)\)(?: or .+)?\.\s*", line, re.I)
            if field:
                name = field[1].casefold().split(" as ")[-1]
                result[name] = field[2].strip().casefold()
        if line.lstrip().casefold().startswith("to ") and line.rstrip().endswith(":"):
            for name, type_name in re.findall(r"\b(?:a|an|the|some)\s+([a-z][a-z0-9 ]*?)\s*\(([^)]+)\)", line, re.I):
                result[name.strip().casefold()] = type_name.split(",", 1)[0].strip().casefold()
        gives = re.match(r"^\s*(.+?),\s+giving (?:the\s+)?(.+?)\.\s*$", line, re.I)
        if gives:
            operation, name = gives.groups()
            operation = operation.strip().casefold()
            for phrase, type_name in outputs.items():
                if operation == phrase or operation.startswith(phrase + " "):
                    result[name.strip().casefold()] = type_name
        match = _LET.match(line)
        if match:
            name, expr = (match[1], match[2]) if match[1] is not None else (match[3], match[4])
            annotated = re.fullmatch(r"(.+?)\s+\(([^()]+)\)", name)
            if annotated:
                name, type_name = annotated.groups()
                type_name = type_name.strip().casefold()
            else:
                type_name = _lookup_expr_type(expr, fields, returns, outputs)
            if type_name:
                result[name.strip().casefold()] = type_name
    return result


def _subject_type(subject: str, domains: dict[str, tuple[str, ...]], fields: dict[str, str],
                  locals_: dict[str, str], returns: dict[str, str], outputs: dict[str, str]) -> str | None:
    text = subject.strip().casefold()
    annotation = re.search(r"\(([^()]+)\)\s*$", text)
    if annotation:
        return annotation[1].strip().casefold()
    local = text.removeprefix("the ").strip()
    if local in locals_:
        return locals_[local]
    expr_type = _lookup_expr_type(text, fields, returns, outputs)
    if expr_type:
        return expr_type
    prop = re.search(r"(?:'s|’s)\s+(?:the\s+)?([a-z][a-z0-9 ]*)$", text)
    if prop and prop[1].strip() in fields:
        return fields[prop[1].strip()]
    if local in domains:
        return local
    return None


def _case_values(text: str, domain: tuple[str, ...]) -> tuple[str, ...]:
    pieces = _split_choices(text)
    out: list[str] = []
    for piece in pieces:
        range_match = re.fullmatch(r"(-?\d+)\s+through\s+(-?\d+)", piece, re.I)
        if range_match:
            lo, hi = int(range_match[1]), int(range_match[2])
            out.extend(str(x) for x in range(lo, hi + 1))
        else:
            out.append(piece)
    normalized = {value.casefold(): value for value in domain}
    resolved = []
    for value in out:
        key = value.casefold()
        if key not in normalized:
            raise ValueError(f'Full choice arm names {value!r}, outside the declared domain {domain!r}.')
        resolved.append(normalized[key])
    return tuple(resolved)


def lower(source: str, declarations: str) -> str:
    """Expand full finite choice blocks to ordinary, exhaustive cases.

    ``source`` and ``declarations`` are chapter texts joined with newlines.
    Non-full text is returned unchanged.  Unknown domains, overlaps, and gaps
    are rejected before producing code.
    """
    domains, fields = _domains(declarations)
    returns, outputs = _type_aliases(declarations)
    locals_ = _local_types(source, fields, returns, outputs)
    lines = source.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        header = _FULL.match(lines[i])
        if not header:
            out.append(lines[i]); i += 1; continue
        indent, subjects_text = header.groups()
        subjects = [s.strip() for s in re.split(r"\s+and\s+", subjects_text, flags=re.I)]
        types = [_subject_type(s, domains, fields, locals_, returns, outputs) for s in subjects]
        if any(t is None or t not in domains for t in types):
            unresolved = [s for s, t in zip(subjects, types) if t is None or t not in domains]
            raise ValueError("Cannot establish declared finite type for full choice subject(s): " + ", ".join(unresolved))
        product = list(itertools.product(*(domains[t] for t in types)))
        block_indent = len(indent)
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or len(lines[j]) - len(lines[j].lstrip()) > block_indent):
            j += 1
        arms = []
        k = i + 1
        while k < j:
            raw = lines[k]
            if not raw.strip():
                k += 1; continue
            arm_indent = len(raw) - len(raw.lstrip())
            while raw.rstrip().endswith(",") and k + 1 < j:
                k += 1
                raw = raw.rstrip() + " " + lines[k].strip()
            if arm_indent != block_indent + 2 or not raw.lstrip().startswith("For ") or not raw.rstrip().endswith(":"):
                raise ValueError(f"Malformed full choice arm on line {k + 1}.")
            label = raw.strip()[4:-1]
            case_parts = re.split(r"\s+and\s+", label, flags=re.I)
            if len(case_parts) != len(subjects):
                raise ValueError(f"Full choice arm on line {k + 1} needs one value per subject.")
            selections = [_case_values(part, domains[t]) for part, t in zip(case_parts, types)]
            cells = list(itertools.product(*selections))
            body_start = k + 1
            body_end = body_start
            while body_end < j and (not lines[body_end].strip() or len(lines[body_end]) - len(lines[body_end].lstrip()) > arm_indent):
                body_end += 1
            body = lines[body_start:body_end]
            if not body or all(not line.strip() for line in body):
                raise ValueError(f"Full choice arm on line {k + 1} has no body.")
            arms.append((cells, body, arm_indent))
            k = body_end
        chosen: dict[tuple[str, ...], tuple[list[str], int]] = {}
        for cells, body, arm_indent in arms:
            for cell in cells:
                if cell in chosen:
                    raise ValueError(f"Full choice arms overlap at {cell!r}.")
                chosen[cell] = (body, arm_indent)
        missing = [cell for cell in product if cell not in chosen]
        if missing:
            raise ValueError(f"Full choice is missing declared combination(s): {missing!r}.")
        out.append(indent + "Depending on " + " and ".join(subjects) + ":")
        for cell in product:
            body, arm_indent = chosen[cell]
            labels = " and ".join(cell)
            out.append(" " * (block_indent + 2) + f"For {labels}:")
            out.extend(body)
        i = j
    return "\n".join(out) + ("\n" if source.endswith("\n") else "")
