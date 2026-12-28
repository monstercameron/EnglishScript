"""Lower compact effect bounds to native change promises."""

import re


_PROCEDURE = re.compile(r"^To .+:\s*$", re.IGNORECASE)
_CHANGE = re.compile(r"^(?P<indent>[ \t]*)(?P<direct>Directly )?Change only (?P<targets>.+?)\.(?P<tail>[ \t]*)$", re.IGNORECASE)
_FIELD_LINE = re.compile(r"^An? (?P<kind>.+?) (?:has|also has) (?P<properties>.+)$", re.IGNORECASE)
_PROPERTY = re.compile(
    r"(?:^|,\s*|\band\s+)(?:a|an|the|some|no)\s+(?P<field>[^(),]+?)\s+\(",
    re.IGNORECASE,
)
_INSTANCE = re.compile(
    r"\bThere is an? (?P<kind>.+?) called (?P<name>.+?)"
    r"(?=\s+(?:whose|with)\b|[.,]|$)",
    re.IGNORECASE,
)


def _key(value: str) -> str:
    return " ".join(value.casefold().split())


def _declarations(declarations: str) -> tuple[dict[str, list[str]], dict[str, str]]:
    fields: dict[str, list[str]] = {}
    for line in declarations.splitlines():
        match = _FIELD_LINE.match(line.strip())
        if match:
            kind = _key(match.group("kind"))
            fields.setdefault(kind, [])
            for property_match in _PROPERTY.finditer(match.group("properties")):
                field = " ".join(property_match.group("field").split())
                if _key(field) not in {_key(name) for name in fields[kind]}:
                    fields[kind].append(field)

    marked = {_key(name) for name in re.findall(r"^An? (.+?) can be ", declarations, re.M | re.I)}
    instances = {}
    for match in _INSTANCE.finditer(declarations):
        if _key(match.group("kind")) in marked:
            continue
        instances[_key(match.group("name"))] = (
            " ".join(match.group("name").split()), _key(match.group("kind"))
        )
    return fields, instances


def _targets(text: str) -> list[str]:
    targets = []
    start = 0
    quoted = False
    index = 0
    while index < len(text):
        if text[index] == '"':
            quoted = not quoted
            index += 1
            continue
        if not quoted and text[index] == ",":
            targets.append(text[start:index].strip())
            index += 1
            if text[index:index + 4].casefold() == " and ":
                index += 4
            start = index
            continue
        if not quoted and text[index:index + 5].casefold() == " and ":
            targets.append(text[start:index].strip())
            index += 5
            start = index
            continue
        index += 1
    targets.append(text[start:].strip())
    return [target for target in targets if target]


def _whole_object(target: str, fields: dict[str, list[str]], instances: dict[str, str]) -> list[str] | None:
    name = target.strip()
    if name.casefold().startswith(("the ", "a ", "an ")):
        name = name.split(None, 1)[1]
    instance = instances.get(_key(name))
    if instance:
        owner, kind = instance
        if fields.get(kind):
            return [f"{owner}'s {field}" for field in fields[kind]]
        return None
    kind = _key(name)
    if fields.get(kind):
        return [f"each {name}'s {field}" for field in fields[kind]]
    return None


def _lower_targets(targets: str, fields: dict[str, list[str]], instances: dict[str, str]) -> str:
    expanded = []
    for target in _targets(targets):
        whole = _whole_object(target, fields, instances)
        expanded.extend(whole if whole is not None else [target])
    unique = []
    seen = set()
    for target in expanded:
        if _key(target) not in seen:
            unique.append(target)
            seen.add(_key(target))
    if not unique:
        raise ValueError("Change only needs at least one stored target.")
    return ", ".join(unique)


def lower(source: str, declarations: str) -> str:
    """Move and lower each procedure's compact change bound to its header.

    Objects with stored adjectives keep the native whole-object bound.
    An object with fields alone expands to its stored fields. A
    target that names a declared kind expands to all instances' stored fields.
    Other targets pass through for the native compiler to validate.
    """
    if re.search(r"(?mi)^To change only\b", declarations):
        return source
    fields, instances = _declarations(declarations)
    lines = source.splitlines(keepends=True)
    starts = [i for i, line in enumerate(lines) if _PROCEDURE.fullmatch(line.rstrip("\r\n"))]
    if not starts:
        return source

    removals = set()
    insertions = {}
    for start_index, start in enumerate(starts):
        end = starts[start_index + 1] if start_index + 1 < len(starts) else len(lines)
        for i in range(start + 1, end):
            body = lines[i].rstrip("\r\n")
            if body and not body[:1].isspace():
                end = i
                break
        bounds = []
        for i in range(start + 1, end):
            match = _CHANGE.fullmatch(lines[i].rstrip("\r\n"))
            if match:
                bounds.append((i, match))
        if len(bounds) > 1:
            raise ValueError("A procedure may have only one Change only declaration.")
        if not bounds:
            continue
        index, match = bounds[0]
        header = "This verb changes only " + _lower_targets(match.group("targets"), fields, instances) + "."
        if match.group("direct"):
            header = "This verb changes only directly " + match.group("targets") + "."
        ending = "\r\n" if lines[index].endswith("\r\n") else "\n" if lines[index].endswith("\n") else ""
        insertions[start + 1] = match.group("indent") + header + ending
        removals.add(index)

    output = []
    for index, line in enumerate(lines):
        if index in insertions:
            output.append(insertions[index])
        if index not in removals:
            output.append(line)
    return "".join(output)
