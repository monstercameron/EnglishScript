"""Lower the proposed collection-position forms to ordinary EnglishScript.

This module intentionally stays outside the compiler's parse path until the
syntax proposal is accepted.  ``lower`` is a source-to-source helper so the
lowered result can be inspected and compiled with the existing compiler.
"""

from __future__ import annotations

import re

from ._expect_forms import map_code


_POSITIONED_ENTRY = (
    "A positioned entry of any element type is a record with:\n"
    "  a position (number).\n"
    "  a value of that type."
)


def _singular_type(plural: str) -> str:
    """Recover a simple item type from a list property declaration."""
    words = plural.strip().split()
    if not words:
        return plural.strip()
    word = words[-1]
    irregular = {"people": "person", "children": "child", "feet": "foot", "teeth": "tooth", "mice": "mouse"}
    if word.lower() in irregular:
        words[-1] = irregular[word.lower()]
    elif word.endswith("ies") and len(word) > 3:
        words[-1] = word[:-3] + "y"
    elif word.endswith("ses") and len(word) > 3:
        words[-1] = word[:-2]
    elif word.endswith("s") and not word.endswith("ss"):
        words[-1] = word[:-1]
    return " ".join(words)


def _item_type(declarations: str, collection: str) -> str:
    """Infer a collection's element type from its local declaration.

    Collection names in this form are usually typed properties (for example,
    ``Series's values``).  A variable annotation is also accepted. If neither
    is present, callers can add an explicit type annotation to the position
    form: ``... with their positions (number)``.
    """
    explicit = re.search(r"\s+\(([^()]+)\)\s*$", collection)
    if explicit:
        return explicit.group(1).strip()

    if "'s" in collection:
        property_name = collection.rsplit("'s", 1)[1].strip().lower()
        for line in declarations.splitlines():
            if not re.search(r"^\s*A\s+.+?\s+has\b", line, re.IGNORECASE):
                continue
            properties = re.split(r"\bhas\b", line, maxsplit=1, flags=re.IGNORECASE)[-1]
            for match in re.finditer(r"\b(?:some|a|an)\s+([^,(]+?)\s+\(list of\s+([^)]*)\)", properties, re.IGNORECASE):
                if match.group(1).strip().lower() == property_name:
                    item = re.sub(r"^(?:at most\s+\d+\s+|distinct\s+)+", "", match.group(2).strip(), flags=re.IGNORECASE)
                    return _singular_type(item)

    for match in re.finditer(r"\bLet\s+(?:the\s+)?(.+?)\s*\(list of\s+([^)]*)\)", declarations, re.IGNORECASE):
        if match.group(1).strip().lower() == collection.strip().lower():
            item = re.sub(r"^(?:at most\s+\d+\s+|distinct\s+)+", "", match.group(2).strip(), flags=re.IGNORECASE)
            return _singular_type(item)
    raise ValueError(
        f"Cannot infer the item type of {collection!r}; add an annotation, "
        "for example 'with their positions (number)'."
    )


def _fresh_name(source: str, base: str) -> str:
    name = base
    while re.search(rf"\b{re.escape(name)}\b", source, re.IGNORECASE):
        name = f"further {name}"
    return name


_BINDING = re.compile(
    r"(\s*)Let (?:the )?(.+?) be ((?:(?! for each ).)+?) with their positions(?:\s+\(([^()]+)\))?\.?\s*", re.IGNORECASE)


def binds(text):
    """Whether this sentence names a collection's items together with their positions."""
    return _BINDING.fullmatch(text) is not None


def record_sentences():
    return _POSITIONED_ENTRY.split("\n")


def lower(source: str, declarations: str | None = None, stand_ins: dict | None = None) -> str:
    """Lower the two proposed ``with their positions`` forms.

    Input may contain multiple chapters already joined with newlines.  The
    transformation preserves indentation and source order.  Filtering a
    positioned list acts on records, so each record keeps its original
    one-based position; ``first of`` therefore returns that same position.
    """
    inference_source = declarations if declarations is not None else source
    lines = source.splitlines()
    output: list[str] = []
    needs_record_type = False
    index = 0
    while index < len(lines):
        line = lines[index]
        indent = re.match(r"\s*", line).group(0)

        loop = re.fullmatch(
            r"(\s*)For each (.+?) in (.+?) with their positions:\s*", line
        )
        if loop:
            indent, alias, collection = loop.groups()
            occupied = source + "\n" + inference_source + "\n" + "\n".join(output)
            value_name = alias
            position_name = _fresh_name(occupied, "position index")
            if stand_ins is not None:
                stand_ins[position_name] = f"{alias}'s position"
            output.append(f"{indent}For each {value_name} at {position_name} in {collection.strip()}:")
            index += 1
            while index < len(lines):
                body_line = lines[index]
                body_indent = len(body_line) - len(body_line.lstrip())
                if body_line.strip() and body_indent <= len(indent):
                    break
                for part, name in (("value", value_name), ("position", position_name)):
                    body_line = map_code(body_line, lambda code: re.sub(
                        rf"\b{re.escape(alias)}'s\s+{part}\b", name, code, flags=re.IGNORECASE
                    ))
                output.append(body_line)
                index += 1
            continue

        binding = _BINDING.fullmatch(line)
        if binding:
            indent, variable, collection, annotation = binding.groups()
            item_type = annotation.strip() if annotation else _item_type(inference_source, collection.strip())
            entry_type = f"positioned entry of {item_type}"
            entries_type = f"positioned entries of {item_type}"
            output.extend(
                [
                    f"{indent}Let {variable} (list of {entries_type}) be an empty list of {entries_type}.",
                ]
            )
            occupied = source + "\n" + inference_source + "\n" + "\n".join(output)
            member = _fresh_name(occupied, "position item")
            position = _fresh_name(occupied + "\n" + member, "position index")
            if stand_ins is not None:
                stand_ins.update({member: "each item", position: "its position"})
            output.append(f"{indent}For each {member} at {position} in {collection.strip()}:")
            output.append(
                f"{indent}  Add (a {entry_type} whose position is {position} and whose value is {member}) to {variable}."
            )
            needs_record_type = True
            index += 1
            continue

        output.append(line)
        index += 1

    lowered = "\n".join(output)
    if needs_record_type and not re.search(r"^A positioned entry of any element type is a record with:", lowered, re.MULTILINE):
        first, sep, rest = lowered.partition("\n")
        if re.match(r"^(?:EnglishScript\s+\d|This chapter shares )", first):
            lowered = first + "\n" + _POSITIONED_ENTRY + ("\n" + rest if sep else "")
        else:
            lowered = _POSITIONED_ENTRY + ("\n" + lowered if lowered else "")
    return lowered
