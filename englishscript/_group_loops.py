"""Lower ordered ``For each group`` loops into ordinary EnglishScript.

This is a deliberately small source-to-source pass.  A group loop takes a
snapshot of its source collection, visits distinct text keys in first-seen
order, and exposes the matching source items for that key while its body runs.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .compiler import is_hashable_type, pluralize
from .lexer import EnglishError


_HEADER = re.compile(
    r"^(?P<indent>[ \t]*)For each (?P<name>[a-z][a-z ]*?) of (?P<source>.+?) grouped by (?P<field>.+):[ \t]*$",
    re.IGNORECASE,
)
_AGGREGATE = re.compile(r"\bthe (?P<operation>total|average|largest|smallest) (?P<property>[a-z][a-z ]*?) of (?:the )?", re.I)


@dataclass(frozen=True)
class GroupLoopSpec:
    source_line: int
    source_text: str
    source_kind: str
    key_type: str
    field: str
    source_expression: str
    source_loop_line: int
    group_loop_line: int
    source_loop_header: str
    group_loop_header: str
    generated_names: tuple[str, ...]
    source_prelude: tuple[str, ...]
    source_loop_body: tuple[str, ...]
    group_loop_setup: tuple[str, ...]
    body_source: tuple[str, ...]
    generated_body: tuple[str, ...]
    unit: object = None


def _name(value):
    return " ".join(value.casefold().split())


def _split_fields(text):
    result = []
    start = depth = 0
    for index, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and (char == "," or text[index:index + 5].casefold() == " and "):
            result.append(text[start:index].strip())
            start = index + (5 if text[index:index + 5].casefold() == " and " else 1)
    result.append(text[start:].strip())
    return result


def _types(source):
    kinds = {}
    fields = {}
    variables = {}
    for line in source.splitlines():
        match = re.fullmatch(
            r"(?:A|An) (?P<kind>[a-z][a-z ]*?)(?: \(plural (?P<plural>[a-z][a-z ]*)\))? "
            r"(?:has (?P<properties>.+)|is a record with (?P<record>.+))\.",
            line.strip(), re.I,
        )
        if match:
            kind = _name(match["kind"])
            plural = _name(match["plural"] or pluralize(kind))
            kinds[plural] = kind
            declarations = match["properties"] or match["record"]
            for part in _split_fields(declarations):
                prop = re.fullmatch(
                    r"(?:(?:a|an|some) )?(?:private |confidential )?(?P<field>[a-z][a-z ]*?) "
                    r"\((?P<type>[^()]+)\)", part, re.I,
                )
                if prop:
                    fields[kind, _name(prop["field"])] = _name(prop["type"])
        list_var = re.fullmatch(
            r"Let (?P<name>[a-z][a-z ]*?) (?:\(list of (?P<typed>[a-z][a-z ]*)\) )?be "
            r"(?:an? empty list of|a list of|all) (?P<kind>[a-z][a-z ]*)\.", line.strip(), re.I,
        )
        if list_var:
            variables[_name(list_var["name"])] = _name(list_var["typed"] or list_var["kind"])
        for role in re.finditer(r"\b(?:a|an|the|some) (?P<name>[a-z][a-z ]*?) \(list of (?P<kind>[a-z][a-z ]*)\)",
                                line, re.I):
            variables[_name(role["name"])] = _name(role["kind"])
    return kinds, fields, variables


def _declares_private(source, kind, field):
    declared = re.compile(rf"(?:A|An) {re.escape(kind)}(?: \(plural [a-z][a-z ]*\))? (?:also )?(?:has|is a record with) "
                          r"(?P<properties>.+)\.", re.I)
    for line in source.splitlines():
        match = declared.fullmatch(line.strip())
        for part in _split_fields(match["properties"]) if match else ():
            if re.fullmatch(rf"(?:(?:a|an|some) )?(?:private|confidential) (?:historical )?{re.escape(field)} "
                            r"\([^()]+\)", part, re.I):
                return True
    return False


def _source_kind(expression, kinds, variables):
    expression = re.sub(r"^(?:the|all)\s+", "", expression.strip(), flags=re.I)
    folded = _name(expression)
    if folded in variables:
        return kinds.get(variables[folded])
    matches = [
        (plural, kind) for plural, kind in kinds.items()
        if re.search(rf"(?<![\w]){re.escape(plural)}(?![\w])", expression, re.I)
    ]
    return max(matches, key=lambda item: len(item[0]))[1] if matches else None


def _map_english(text, transform):
    output = []
    code_start = 0
    index = 0
    while index < len(text):
        if text[index] != '"':
            index += 1
            continue
        output.append(transform(text[code_start:index]))
        quote_start = index
        index += 1
        literal_start = index
        quoted = []
        while index < len(text):
            if text[index] == "\\":
                index += 2
                continue
            if text[index] == '"':
                quoted.append(text[literal_start:index])
                index += 1
                break
            if text[index] == "{":
                end = text.find("}", index + 1)
                if end != -1:
                    quoted.append(text[literal_start:index])
                    quoted.extend(("{", transform(text[index + 1:end]), "}"))
                    index = end + 1
                    literal_start = index
                    continue
            index += 1
        if index == len(text) and (not quoted or text[index - 1] != '"'):
            output.append(text[quote_start:])
            return "".join(output)
        output.append('"' + "".join(quoted) + '"')
        code_start = index
    output.append(transform(text[code_start:]))
    return "".join(output)


def lower(source: str, declarations: str = "", group_witnesses=None, namespace: str = "") -> str:
    """Expand ``For each group of ... grouped by ...:`` into list operations.

    Group keys are text and keep the order in which they first occur in the
    source collection.  The source is evaluated once; for each key, ``group's
    items`` is a filtered list in source order.  This pass only rewrites the
    loop form and leaves all surrounding source intact.
    """
    lines = source.splitlines()
    source_lines = list(lines)
    line_origins = list(range(1, len(lines) + 1))
    kinds, fields, variables = _types(declarations or source)
    index = 0
    serial = 0
    pending_witnesses = []
    used_words = {word.casefold() for word in re.findall(r"[a-z][a-z0-9_]*", source)}

    while index < len(lines):
        match = _HEADER.match(lines[index])
        if not match:
            index += 1
            continue

        base = match.group("indent")
        source_line = line_origins[index]
        source_text = source_lines[source_line - 1] if 0 < source_line <= len(source_lines) else lines[index]
        group_name = _name(match.group("name"))
        source_expr = match.group("source").strip()
        field = re.sub(r"^(?:the|a|an)\s+", "", match.group("field").strip(), flags=re.IGNORECASE)
        item_kind = _source_kind(source_expr, kinds, variables)
        key_type = fields.get((item_kind, _name(field))) if item_kind else None
        if item_kind and _declares_private(declarations or source, item_kind, _name(field)):
            error = EnglishError(
                f'Grouping by the private property "{field}" would reveal it: which group each {item_kind} is in '
                f'shows its {field}.', hint="Group by a property that is not private.", teach="privacy",
            )
            error.sentence = source_text.strip()
            raise error
        if key_type and (key_type.endswith(", if any") or not is_hashable_type(key_type)):
            raise EnglishError(
                f'The grouping property "{field}" has type "{key_type}", which cannot be used as a group key.'
            )
        body_end = index + 1
        while body_end < len(lines):
            line = lines[body_end]
            if line.strip() and len(line) - len(line.lstrip(" \t")) <= len(base):
                break
            body_end += 1
        body = lines[index + 1 : body_end]
        if not any(line.strip() for line in body):
            index += 1
            continue

        serial += 1
        stem = f"esgroup{namespace}{serial}"
        while any(f"{stem}{suffix}".casefold() in used_words for suffix in (
            "values", "keys", "groups", "record", "key", "items", "found"
        )):
            serial += 1
            stem = f"esgroup{namespace}{serial}"
        generated_names = tuple(stem + suffix for suffix in (
            "values", "keys", "groups", "record", "key", "items", "found"
        ))
        used_words.update(name.casefold() for name in generated_names)
        values = stem + "values"
        keys = stem + "keys"
        groups = stem + "groups"
        record = stem + "record"
        key = stem + "key"
        items = stem + "items"
        found = stem + "found"
        item_type = pluralize(item_kind) if item_kind else "text"
        unit = "  "
        first_body = next(line for line in body if line.strip())
        child_indent = first_body[: len(first_body) - len(first_body.lstrip(" \t"))]
        if child_indent.startswith(base) and len(child_indent) > len(base):
            unit = child_indent[len(base) :]

        group_ref = re.compile(
            rf"(?<![\w])(?:the[ \t]+)?{re.escape(group_name)}(?:'|’)s[ \t]+(?P<part>key|items)\b",
            re.IGNORECASE,
        )
        aggregate = re.compile(
            rf"\bthe (?P<operation>total|average|largest|smallest) (?P<property>[a-z][a-z ]*?) of "
            rf"(?:the )?{re.escape(group_name)}(?:'|’)s items\b",
            re.IGNORECASE,
        )

        def replace_group_refs(text: str) -> str:
            def transform(code):
                def aggregate_value(found):
                    if not item_kind:
                        raise EnglishError(
                            f'Cannot aggregate "{found["property"]}" for groups of "{source_expr}" because the source item type is unknown.'
                        )
                    projection = f'the {found["property"].strip()} of each {item_kind} in {items}'
                    return f'the {found["operation"].lower()} of ({projection})'

                code = aggregate.sub(aggregate_value, code)
                return group_ref.sub(
                    lambda found: key if found.group("part").lower() == "key" else items,
                    code,
                )
            return _map_english(text, transform)

        lowered_body = [replace_group_refs(line) for line in body]
        if item_kind is None:
            error = EnglishError(
                f'I can\'t tell what kind of thing "{source_expr}" holds, so I can\'t group it by {field}.',
                hint='Group a list whose kind is written, such as "all patients".', teach="types",
            )
            error.sentence = source_text.strip()
            raise error
        source_loop_header = f"{base}For each {record} in {values}:"
        group_loop_header = f"{base}For each {key} in the keys of {keys}:"
        source_prelude = [
            f"{base}Let {values} be {source_expr}.",
            f"{base}Let {keys} be an empty map from {key_type or 'text'} to number.",
            f"{base}Let {groups} be an empty map from {key_type or 'text'} to list of {item_type}.",
        ]
        source_loop_body = [
            f"{base}{unit}Let {key} be the {record}'s {field}.",
            f"{base}{unit}If the entry for {key} in {keys} is nothing:",
            f"{base}{unit}{unit}Set the entry for {key} in {keys} to 0.",
            f"{base}{unit}Let {items} be an empty list of {item_type}.",
            f"{base}{unit}Let {found} be the entry for {key} in {groups}.",
            f"{base}{unit}If {found} is not nothing:",
            f"{base}{unit}{unit}Set {items} to {found}.",
            f"{base}{unit}Add {record} to {items}.",
            f"{base}{unit}Set the entry for {key} in {groups} to {items}.",
        ]
        group_loop_setup = [
            f"{base}{unit}Let {items} be an empty list of {item_type}.",
            f"{base}{unit}Let {found} be the entry for {key} in {groups}.",
            f"{base}{unit}If {found} is not nothing:",
            f"{base}{unit}{unit}Set {items} to {found}.",
        ]
        replacement = [
            *source_prelude,
            source_loop_header,
            *source_loop_body,
            group_loop_header,
            *group_loop_setup,
            *lowered_body,
        ]
        body_offset = len(replacement) - len(lowered_body)
        replacement_origins = [source_line] * body_offset + line_origins[index + 1:body_end]
        if len(replacement_origins) < len(replacement):
            replacement_origins.extend([source_line] * (len(replacement) - len(replacement_origins)))
        pending_witnesses.append({
            "source_line": source_line,
            "source_text": source_text,
            "source_kind": item_kind or "",
            "key_type": key_type or "text",
            "field": field,
            "source_expression": source_expr,
            "source_loop_header": source_loop_header,
            "group_loop_header": group_loop_header,
            "generated_names": generated_names,
            "source_prelude": tuple(source_prelude),
            "source_loop_body": tuple(source_loop_body),
            "group_loop_setup": tuple(group_loop_setup),
            "body_source": tuple(body),
            "generated_body": tuple(lowered_body),
        })
        lines[index:body_end] = replacement
        line_origins[index:body_end] = replacement_origins
        index += 7

    result = "\n".join(lines)
    if group_witnesses is not None:
        for pending in pending_witnesses:
            pending["source_loop_line"] = lines.index(pending["source_loop_header"]) + 1
            pending["group_loop_line"] = lines.index(pending["group_loop_header"]) + 1
            group_witnesses.append(GroupLoopSpec(**pending))
    return result + ("\n" if source.endswith(("\n", "\r")) else "")
