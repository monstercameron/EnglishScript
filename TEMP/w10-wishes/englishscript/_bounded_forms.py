"""Lower proposed collection declarations and validate their stored values."""

from __future__ import annotations

import re

from .lexer import EnglishError


_IDENTITY = re.compile(r"^\s*(?:A|An) ([a-z][a-z0-9 -]*) has its own identity\.\s*$", re.I)
_OWNER = re.compile(r"^\s*(?:A|An) ([a-z][a-z0-9 -]*) has:\s*$", re.I)
_INLINE_OWNER = re.compile(r"^\s*(?:A|An) ([a-z][a-z0-9 -]*) (?:also )?has\b", re.I)
_PROPERTY = re.compile(r"(?:\bhas\s+(?:some|a|an)|^\s{2,}(?:Some|A|An)) ([a-z][a-z0-9 -]*?) \(([^()]*)\)", re.I)
_BOUNDED = re.compile(r"^list of at most (\d+) (.+)$", re.I)
_DISTINCT = re.compile(r"^list of at most (\d+) distinct (.+)$", re.I)
_APPEND = re.compile(r"^append-only list of (.+?), unique by ([a-z][a-z0-9 ]*)$", re.I)


def _name(value: str) -> str:
    return " ".join(value.casefold().split())


def lower(source: str, bounds: dict | None = None) -> str:
    """Replace proposed list annotations with ordinary list types.

    Constraints are written into ``bounds`` under ``(kind, field)`` keys.
    Values are ``('max', n)``, ``('distinct_max', n)``, and
    ``('append_unique', key)``. The identity sentence is descriptive; existing
    EnglishScript things and records already have their usual identity.
    """
    collect_bounds = bounds is not None
    if bounds is None:
        bounds = {}
    current_owner: str | None = None
    lowered: list[str] = []
    for line in source.splitlines(keepends=True):
        ending = "\r\n" if line.endswith("\r\n") else "\n" if line.endswith("\n") else ""
        body = line[:-len(ending)] if ending else line

        identity = _IDENTITY.match(body)
        if identity:
            current_owner = _name(identity.group(1))
            lowered.append(ending)
            continue

        owner = _OWNER.match(body)
        if owner:
            current_owner = _name(owner.group(1))
        elif inline_owner := _INLINE_OWNER.match(body):
            current_owner = _name(inline_owner.group(1))
        elif body.startswith(("A ", "An ")) and body == body.lstrip():
            current_owner = None

        if not current_owner:
            lowered.append(body + ending)
            continue

        for prop in _PROPERTY.finditer(body):
            field = _name(prop.group(1))
            annotation = prop.group(2).strip()
            match = _DISTINCT.match(annotation)
            if match:
                bounds[(current_owner, field)] = ("distinct_max", int(match.group(1)))
            else:
                match = _BOUNDED.match(annotation)
                if match:
                    bounds[(current_owner, field)] = ("max", int(match.group(1)))
                else:
                    match = _APPEND.match(annotation)
                    if match:
                        bounds[(current_owner, field)] = ("append_unique", _name(match.group(2)))

        body = re.sub(r"\(list of at most \d+ distinct ([^()]+)\)", r"(list of \1)", body, flags=re.I)
        body = re.sub(r"\(list of at most \d+ ([^()]+)\)", r"(list of \1)", body, flags=re.I)
        body = re.sub(r"\(append-only list of ([^(),]+), unique by [^()]+\)", r"(list of \1)", body, flags=re.I)
        lowered.append(body + ending)
    if bounds and not collect_bounds:
        raise ValueError("Pass a bounds mapping to preserve the declared collection constraints.")
    return "".join(lowered)


def _fail(kind: str, field: str, message: str) -> None:
    raise EnglishError(f"{kind}'s {field} {message}", stage="run", recoverable=True, teach="rule_broken")


def _record_field(record, key: str, kind: str, field: str):
    fields = getattr(record, "fields", None)
    if isinstance(fields, dict) and key in fields:
        return fields[key]
    if fields is not None:
        for name, value in fields:
            if _name(name) == key:
                return value
    keys = getattr(record, "keys", None)
    if callable(keys):
        try:
            if key in keys():
                return record[key]
        except (KeyError, TypeError):
            pass
    _fail(kind, field, f"must contain records with a {key} field.")


def validate(bounds: dict, kind: str, field: str, old, value) -> None:
    """Check an updated immutable ES list value against its declaration."""
    constraint = bounds.get((_name(kind), _name(field)))
    if constraint is None:
        return
    if not isinstance(value, tuple):
        _fail(kind, field, "must be a list.")

    form, argument = constraint
    if form in ("max", "distinct_max") and len(value) > argument:
        _fail(kind, field, f"can contain at most {argument} items; this update would contain {len(value)}.")
    if form == "distinct_max":
        for index, item in enumerate(value):
            if any(item == earlier for earlier in value[:index]):
                _fail(kind, field, "must contain distinct items.")
    elif form == "append_unique":
        if not isinstance(old, tuple):
            _fail(kind, field, "must be an append-only list.")
        if len(value) < len(old) or value[:len(old)] != old or len(value) > len(old) + 1:
            _fail(kind, field, "is append-only; an update must keep its history and append at most one item.")
        seen = []
        for record in value:
            key_value = _record_field(record, argument, kind, field)
            if any(key_value == prior for prior in seen):
                _fail(kind, field, f"must be unique by {argument}.")
            seen.append(key_value)
