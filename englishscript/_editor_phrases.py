"""Phrases coloured by what they mean, and the roles of the verb being written, from the compiler's own readers."""
from . import rename as renaming
from ._observer import CALLS, Observer, declaration, declared_role, edges, observe
from ._reading import lines_of, read_line, unit_of
from ._trials import with_sentence
from .compiler import article

TYPES = ("function", "parameter", "variable", "property", "type", "class", "enum", "enumMember", "string", "number",
         "keyword", "comment")
MODIFIERS = ("declaration", "modification", "readonly")
OF_WHAT = {"verb": "function", "worked-out value": "function", "role": "parameter", "variable": "variable",
           "thing": "variable", "thing in view": "variable", "property": "property", "worked-out property": "property",
           "adjective": "property", "kind": "class", "record": "class", "contract": "class", "plural of a kind": "class",
           "plural of a record": "class", "choice": "enumMember", "set of choices": "enum"}
OF_PHRASE = {"verb": "function", "worked-out value": "function", "role link": "keyword", "grammar": "keyword",
             "property": "property", "adjective": "property", "kind": "class", "type": "type", "result": "variable",
             "name": "variable", "pronoun": "variable", "text": "string"}
ARTICLES = ("the ", "a ", "an ", "all ")
OPENS_A_BLOCK = {"if", "while", "otherwise", "for", "repeat", "whenever", "imagine"}


def _sort(entry):
    """(the token's type, its modifiers) for a phrase, or None for one that has no colour."""
    declared = entry["declaration"]
    if entry["as"] == "literal":
        first = entry["text"][:1]
        return ("string" if first in '"“' else "keyword" if first.isalpha() else "number"), ()
    if entry["as"] == "declares":
        sort = OF_WHAT.get(declared["what"] if declared else None, "variable")
        return sort, ("declaration",)
    sort = OF_WHAT.get(declared["what"]) if declared is not None and entry["as"] in ("name", "pronoun") else None
    sort = sort or OF_PHRASE.get(entry["as"])
    if sort is None:
        return None
    marks = ("modification",) if entry.get("writes") else ()
    if declared is not None and declared["what"] == "thing":
        marks = (*marks, "readonly")
    return sort, marks


def _plain(raw, tokens, whole):
    """[(start, end, sort)] of the quoted text, numbers and comment of a line, which need no compiler."""
    found, ends = [], 0
    for tok in tokens:
        if tok.kind == "string":
            found.append((tok.start, tok.end, "string"))
            found += [(a, b, None) for a, b in renaming.fill_ins(raw.translate(renaming._STRAIGHT), tok.start, tok.end)]
        elif tok.kind == "number" and whole:
            found.append((tok.start, tok.end, "number"))
        ends = max(ends, tok.end)
    rest = raw.find("#", ends)
    if rest >= 0:
        found.append((rest, len(raw), "comment"))
    return found


def tokens(source, folder=None, name=None, read=None):
    """[(line from 0, start, end, type, modifiers)] in order. No two overlap."""
    observer = Observer(wanted=lambda row: row.unit is None or row.unit.kind == "program")
    compiler, _ = observe(source, folder, name, read, observer)
    layout = renaming.Reading(source)
    phrases, refused = {}, set()
    for reading in compiler.observer.order:
        line = reading.line
        if line.unit is not compiler.main or line.library or not (reading.entered or reading.nodes):
            continue
        rows = lines_of(line)
        if reading.error is not None:
            refused |= rows
            continue
        for entry in read_line(compiler, reading)["phrases"]:
            phrases.setdefault(entry["line"], []).append(entry)
    constants = {(binding.name) for binding in compiler.globals.names.values() if binding.fixed}
    found = []
    for row in layout.lines:
        number, raw = row.number, row.raw
        paint = [None] * len(raw)
        read = number + 1 in phrases and number + 1 not in refused
        for start, end, sort in _plain(raw, row.tokens, not read):
            paint[start:end] = [(start, end, sort, ()) if sort else None] * (end - start)
        for entry in sorted(phrases.get(number + 1, ()) if read else (), key=lambda entry: -entry["width"]):
            sort = _sort(entry)
            if sort is None or entry["as"] == "text":
                continue
            start, end = entry["column"] - 1, min(entry["column"] - 1 + entry["width"], len(raw))
            sort, marks = sort
            if entry["as"] in ("name", "kind", "worked-out value", "property"):
                word = next((word for word in ARTICLES if raw[start:end].lower().startswith(word)), None)
                if word is not None:
                    paint[start:start + len(word) - 1] = [(start, 0, "keyword", ())] * (len(word) - 1)
                    paint[start + len(word) - 1] = None
                    start += len(word)
            declared = entry["declaration"]
            if declared is not None and declared["what"] == "variable" and declared["name"] in constants:
                marks = (*marks, "readonly")
            paint[start:end] = [(start, end, sort, marks)] * (end - start)
        at = 0
        while at < len(paint):
            end = at + 1
            while end < len(paint) and paint[end] == paint[at]:
                end += 1
            if paint[at] is not None:
                found.append((number, at, end, paint[at][2], paint[at][3]))
            at = end
    return found


def encoded(found, measure):
    """The protocol's flat list. `measure(line, column)` gives a column in the client's units."""
    data, last_line, last_start = [], 0, 0
    for line, start, end, sort, marks in found:
        a, b = measure(line, start), measure(line, end)
        data += [line - last_line, a - last_start if line == last_line else a, b - a, TYPES.index(sort),
                 sum(1 << MODIFIERS.index(mark) for mark in marks)]
        last_line, last_start = line, a
    return data


class Call:
    """One verb or worked-out value being used, with the role the cursor is in."""

    def __init__(self, compiler, node, column):
        self.compiler, self.node = compiler, node
        self.callee = node.declaration[1]
        self.active = None
        params = self.callee.params
        for role in node.roles:
            start = role.link.col if role.link is not None else role.start
            at = None if start is None else edges(node.line, start)
            if at is not None and at[1] <= column:
                self.active = next((k for k, param in enumerate(params) if param is role.param), self.active)
        if self.active is None and params and params[0].prep is None:
            self.active = 0

    def as_data(self):
        compiler, callee = self.compiler, self.callee
        verb = hasattr(callee, "verb")
        label = callee.verb.capitalize() if verb else f"the {callee.name}"
        params = []
        for param in callee.params:
            unit = unit_of(compiler.type_text(param.type))
            text = f"{param.prep + ' ' if param.prep else ''}{article(param.name)} ({unit})"
            start = len(label) + 1
            label += " " + text
            params.append({"label": text, "start": start, "end": start + len(text), "name": param.name,
                           "type": unit, "declaration": declared_role(compiler, callee, param)})
        gives = callee.return_type if verb else callee.type
        if gives is not None:
            label += f", giving ({unit_of(compiler.type_text(gives))})"
        return {"label": label, "parameters": params, "active": self.active,
                "declaration": declaration(compiler, self.node.declaration)}


def _calls(reading):
    for top in reading.nodes:
        for node in top.nodes():
            if node.kind in CALLS and node.declaration is not None:
                yield node


def _mine(compiler, line):
    return [reading for reading in compiler.observer.order
            if reading.line.unit is compiler.main and not reading.line.library and line in lines_of(reading.line)
            and (reading.entered or reading.nodes)]


def _closed(text):
    """An unfinished sentence with the marks that let the compiler read as far as it goes, or None inside plain text."""
    row = renaming.Reading(text).lines[0] if text.strip() else None
    if row is None or not row.code:
        return None
    last = row.code[-1]
    closing = ""
    if last.kind == "string" and (len(last.text) < 2 or not last.text.endswith('"')):
        if last.text.rfind("{") <= last.text.rfind("}"):
            return None
        closing = '}"'
    if text.rfind("#") > last.end - 1:
        return None
    first = row.code[0].low
    return text.rstrip().rstrip(".:") + closing + (":" if first in OPENS_A_BLOCK else ".")


def signatures(source, line, column, folder=None, name=None, read=None, until=None):
    """The verbs that may still be meant at (line, column), both from 1, each with its active role."""
    rows = source.split("\n")
    raw = rows[line - 1] if 0 < line <= len(rows) else ""
    column -= 1
    observer = Observer(wanted=lambda row: line in lines_of(row) or row.source_map is not None)

    def stop(lines, i, after):
        return lines[i].source_map is None and any(
            max(lines_of(row), default=0) >= line for row in _family(lines[i]))

    code = renaming.scan(raw)
    ended = bool(code) and code[-1].text in (".", ":") or raw.rstrip().endswith('."')
    if ended and column < len(raw.rstrip()):
        compiler, _ = observe(source, folder, name, read, observer, stop, until)
        for reading in _mine(compiler, line):
            if reading.error is not None:
                continue
            around = []
            for node in _calls(reading):
                start, end = edges(node.line, node.start), edges(node.line, max(node.start, node.end - 1))
                if start is not None and end is not None and (start[0], start[1]) <= (line, column) <= (
                        end[0], end[2] + 1):
                    around.append(node)
            if around:
                return [Call(compiler, max(around, key=lambda node: node.start), column).as_data()]
            if reading.nodes:
                return []
    typed = raw[:column]
    for text in (typed, typed[:max(typed.rfind(" "), 0)] if typed[-1:].strip() else None):
        found = _unfinished(source, line, text, column, folder, name, read, until)
        if found:
            return found
    return []


def _family(line):
    yield line
    for child in line.children:
        yield from _family(child)


def _unfinished(source, line, typed, column, folder, name, read, until):
    closed = _closed(typed) if typed else None
    if closed is None:
        return []
    observer = Observer(wanted=lambda row: line in lines_of(row) or row.source_map is not None)
    planted = with_sentence(source, line, [closed])
    compiler, _ = observe(planted, folder, name, read, observer, None, until)
    end = len(closed) - (3 if closed[-3:-1] == '}"' else 1)
    viable = []
    for reading in _mine(compiler, line):
        if reading.error is None:
            viable += list(_calls(reading))
        for attempt in reading.attempts:
            if not attempt.calls or attempt.error.col is None:
                continue
            at = edges(reading.line, attempt.error.col)
            if (at[1] if at is not None else attempt.error.col) >= end:
                viable.append(attempt.calls[0])
    if not viable:
        return []
    innermost = max(node.start for node in viable)
    found, seen = [], set()
    for node in viable:
        if node.start == innermost and id(node.declaration[1]) not in seen:
            seen.add(id(node.declaration[1]))
            found.append(Call(compiler, node, column).as_data())
    return found
