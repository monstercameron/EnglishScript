"""Ordered ``For each group`` loops.

A group loop takes a snapshot of its source collection, visits distinct text keys in first-seen order, and
exposes the matching source items for that key while its body runs. It stands for two ordinary loops, which the
prover recognises by the witness kept here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .compiler import article, is_hashable_type, plural_hint_for, pluralize
from .lexer import EnglishError


HEADER = re.compile(
    r"^For each (?P<name>[a-z][a-z ]*?) of (?P<source>.+?) grouped by (?P<field>.+):$", re.IGNORECASE,
)
_NAMES = ("values", "keys", "groups", "record", "key", "items", "found")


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


_KIND = re.compile(
    r"An? (?P<kind>[a-z][a-z ]*?)(?: \(plural (?P<plural>[a-z][a-z ]*)\))? "
    r"(?:is an? kind of (?P<parent>[a-z][a-z ]*)|(?:also )?(?:has|is a record with)(?::| (?P<properties>.+)))\.?",
    re.IGNORECASE)
_FIELD = re.compile(
    r"(?:(?:a|an|some) )?(?P<modifiers>(?:(?:private|confidential|permanent|historical|forgettable) )*)"
    r"(?P<field>[a-z][a-z ]*?) \((?P<type>[^()]+)\)\.?", re.IGNORECASE)
_LET = re.compile(r"Let (?P<name>[a-z][a-z ]*?) (?:\(list of (?P<typed>[a-z][a-z ]*)\) )?be (?P<value>.+)\.",
                  re.IGNORECASE)
_ROLE = re.compile(r"\b(?:a|an|the|some) (?P<name>[a-z][a-z ]*?) \(list of (?P<kind>[a-z][a-z ]*)\)", re.IGNORECASE)
_LIMITS = re.compile(r"(?:at most \d+ )?(?:distinct )?")


class _Declared:
    """What the program's text says of its kinds, their properties, and the lists that names hold."""

    def __init__(self, source, header):
        self.plurals = {}
        self.parents = {}
        self.fields = {}
        self.private = set()
        self.before, self.after = {}, {}
        described, reached = None, False
        for line in source.splitlines():
            text = line.strip()
            if not text:
                continue
            reached = reached or text == header
            match = _KIND.fullmatch(text)
            if match:
                described = self._describe(match)
            elif described and line[:1].isspace():
                self._properties(described, text)
            else:
                described = None
            names = self.after if reached else self.before
            for role in _ROLE.finditer(text):
                names[_name(role["name"])] = role["kind"]
            held = _LET.fullmatch(text)
            if held:
                names[_name(held["name"])] = held["typed"] or held["value"]

    def _describe(self, match):
        kind = _name(match["kind"])
        if match["plural"] or kind not in self.plurals:
            self.plurals[kind] = _name(match["plural"] or pluralize(kind))
        if match["parent"]:
            self.parents[kind] = _name(match["parent"])
        elif match["properties"]:
            self._properties(kind, match["properties"])
        else:
            return kind
        return None

    def _properties(self, kind, text):
        for part in _split_fields(text):
            found = _FIELD.fullmatch(part)
            if found:
                field = kind, _name(found["field"])
                self.fields[field] = _name(found["type"])
                if re.search("private|confidential", found["modifiers"], re.IGNORECASE):
                    self.private.add(field)

    def owner(self, kind, field):
        """The kind among this one and those it is a kind of that describes the property."""
        seen = set()
        while kind and kind not in seen and (kind, field) not in self.fields:
            seen.add(kind)
            kind = self.parents.get(kind)
        return kind if (kind, field) in self.fields else None

    def held_kind(self, expression, seen=()):
        """The kind of the things in a list, from the first name in its expression that says so."""
        expression = _name(re.sub(r'"[^"]*"', '""', expression))
        found = []
        for kind, plural in self.plurals.items():
            found.append((plural, lambda kind=kind: kind))
        for name in {*self.before, *self.after} - set(seen):
            value = self.before.get(name, self.after.get(name))
            found.append((name, lambda name=name, value=value: self.held_kind(value, (*seen, name))))
        for (_, field), type_ in self.fields.items():
            if type_.startswith("list of "):
                item = _LIMITS.sub("", type_.removeprefix("list of "), count=1)
                found.append((f"'s {field}", lambda item=item: self.held_kind(item, seen)))
        places = []
        for words, kind_of in found:
            place = re.search(rf"(?<!\w){re.escape(words)}(?!\w|'s)" if words[0] != "'" else
                              rf"{re.escape(words)}(?!\w|'s)", expression)
            if place:
                places.append((place.start(), -len(words), kind_of))
        kinds = (kind_of() for _, _, kind_of in sorted(places, key=lambda each: each[:2]))
        return next((kind for kind in kinds if kind), None)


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


class Loop:
    """One group loop: the sentences it stands for, and how the sentences under it read."""

    def __init__(self, line, header, declarations, serial):
        declared = _Declared(declarations, line.text.strip())
        self.group = _name(header["name"])
        self.source = header["source"].strip()
        self.field = re.sub(r"^(?:the|a|an)\s+", "", header["field"].strip(), flags=re.IGNORECASE)
        self.kind = declared.held_kind(self.source)
        self.plural = declared.plurals.get(self.kind)
        self.plurals = dict(declared.plurals)
        key = declared.owner(self.kind, _name(self.field)), _name(self.field)
        key_type = declared.fields.get(key)
        if key in declared.private:
            raise EnglishError(
                f'Grouping by the private property "{self.field}" would reveal it: which group each {self.kind} is '
                f'in shows its {self.field}.', line, hint="Group by a property that is not private.", teach="privacy",
            )
        if key_type and (key_type.endswith(", if any") or not is_hashable_type(key_type)):
            raise EnglishError(
                f"The {self.field} may be nothing, so {article(self.kind)} without one would be in no group."
                if key_type.endswith(", if any") else
                f"A {self.field} can change after the groups are made, so things can't be grouped by it.",
                line, teach="types", hint="Group by a property that every "
                                          f"{self.kind} has, such as a text or a number.")
        self.key_type = key_type or "text"
        self.line = line
        self.names = tuple(f"esgroup{serial}{part}" for part in _NAMES)

    def stand_ins(self):
        """What the author would call each generated name."""
        items = f"{self.group}'s items"
        said = (self.source, "the groups", "the groups", "each item", f"{self.group}'s key", items, "the items found so far")
        return dict(zip(self.names, said))

    def sentences(self, unit):
        values, keys, groups, record, key, items, found = self.names
        if self.kind is None:
            words = self.source.lower().split()
            for start in range(1, len(words) if words[:1] == ["all"] else 0):
                named = " ".join(words[start:])
                hint = plural_hint_for(named, self.plurals.items())
                if hint:
                    raise EnglishError(f'I don\'t know the kind "{named}".', self.line, hint=hint,
                                       teach="unknown_kind")
            if words[:1] == ["all"] and len(words) == 2 and self.plurals:
                raise EnglishError(f'I don\'t know the kind "{words[1]}".', self.line,
                                   hint=f'A group is written in the plural: {", ".join(self.plurals.values())}.',
                                   teach="unknown_kind")
            raise EnglishError(
                f'I can\'t tell what kind of thing "{self.source}" holds, so I can\'t group it by {self.field}.',
                self.line, hint='Group a list whose kind is written, such as "all patients".', teach="types",
            )
        item_type = self.plural
        gather = [
            f"Let {items} be an empty list of {item_type}.",
            f"Let {found} be the entry for {key} in {groups}.",
            f"If {found} is not nothing:",
            f"{unit}Set {items} to {found}.",
        ]
        return [
            f"Let {values} be {self.source}.",
            f"Let {keys} be an empty map from {self.key_type} to number.",
            f"Let {groups} be an empty map from {self.key_type} to list of {item_type}.",
            f"For each {record} in {values}:",
            f"{unit}Let {key} be the {record}'s {self.field}.",
            f"{unit}If the entry for {key} in {keys} is nothing:",
            f"{unit}{unit}Set the entry for {key} in {keys} to 0.",
            *(unit + text for text in gather),
            f"{unit}Add {record} to {items}.",
            f"{unit}Set the entry for {key} in {groups} to {items}.",
            f"For each {key} in the keys of {keys}:",
            *(unit + text for text in gather),
        ]

    def read(self, text):
        """`text` with what it says of the group written as the names that hold it."""
        group = re.escape(self.group)
        key, items = self.names[4], self.names[5]
        aggregate = re.compile(
            rf"\bthe (?P<operation>total|average|largest|smallest) (?P<property>[a-z][a-z ]*?) of "
            rf"(?:the )?{group}(?:'|’)s items\b", re.IGNORECASE)
        reference = re.compile(rf"(?<![\w])(?:the[ \t]+)?{group}(?:'|’)s[ \t]+(?P<part>key|items)\b",
                               re.IGNORECASE)

        def transform(code):
            def value(found):
                projection = f'the {found["property"].strip()} of each {self.kind} in {items}'
                return f'the {found["operation"].lower()} of ({projection})'

            code = aggregate.sub(value, code)
            return reference.sub(lambda found: key if found["part"].lower() == "key" else items, code)

        return _map_english(text, transform)

    def witness(self, sentences, body, walk):
        """What the prover needs to know the two loops by: the sentences they should be, and the lines under them."""
        written = [" " * self.line.indent + sentence for sentence in sentences]
        author = self.line.original_at(None)
        first = next(i for i, sentence in enumerate(sentences) if sentence.startswith("For each "))
        second = next(i for i, sentence in enumerate(sentences) if i > first and sentence.startswith("For each "))
        return GroupLoopSpec(
            source_line=author.line if author else self.line.number, source_text=self.line.text, source_kind=self.kind, key_type=self.key_type,
            field=self.field, source_expression=self.source, source_loop_line=self.line.number,
            group_loop_line=self.line.number, source_loop_header=written[first], group_loop_header=written[second],
            generated_names=self.names, source_prelude=tuple(written[:first]),
            source_loop_body=tuple(written[first + 1:second]), group_loop_setup=tuple(written[second + 1:]),
            generated_body=tuple(each.text for each in walk(body)), unit=self.line.unit,
        )
