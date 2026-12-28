"""Divides a program into what it teaches and every other sentence, so that two versions can be compared whole."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
import re

from ._memory import read_with_reasons, reasons_in
from .lexer import EnglishError

CONTRACT_STARTS = (("this", "verb"), ("this", "value"), ("by", "the", "end"), ("on", "success"), ("on", "failure"),
                   ("each", "recursive", "call"))

@dataclass
class Definition:
    key: tuple
    kind: str
    name: str
    item: object
    unit: str
    line: object
    text: tuple


@dataclass
class Sentence:
    unit: str
    line: object
    text: tuple


def flat(line):
    yield line
    for child in line.children:
        yield from flat(child)


def spellings(line):
    """The words of a sentence and its block as they are spelled. A capital that only starts a sentence is dropped."""
    found = []
    for inner in flat(line):
        words = [(at, token.text) for at, token in enumerate(inner.tokens) if token.kind == "WORD"]
        found += [word[:1].lower() + word[1:] if at == 0 else word for at, word in words]
    return found


def written(line):
    """What a sentence and its block say, whatever their spacing and comments."""
    from .describe import _serialize_lines

    chunks = []
    _serialize_lines([line], chunks)
    return (*chunks, *spellings(line))


def place(line):
    """The number, in the file as written, of a line the compiler read. It may have read a prepared copy."""
    from ._languages import remap_line_from_source_map
    return remap_line_from_source_map(line).number


def label_of(compiler, unit):
    return "" if unit is compiler.main else (unit.file or unit.name)


def units_of(compiler):
    seen = set()
    for unit in (compiler.main, *compiler.chapters.values(), *getattr(compiler, "constitutions", ())):
        if unit is not None and id(unit) not in seen:
            seen.add(id(unit))
            yield unit


def divide(compiler):
    """({key: Definition}, [Sentence], [Definition that a sentence of another sort brings with it])."""
    from . import _maintenance

    taught = {}
    for kind, item in _maintenance.own_items(compiler):
        taught.setdefault((id(item.unit), place(item.line)), []).append((kind, item))
    definitions, sentences, implied = {}, [], []
    for unit in units_of(compiler):
        label = label_of(compiler, unit)
        source = getattr(unit, "source", None)
        if source is None:
            raise EnglishError(f"I couldn't read {label or 'the program'} again to compare it.", teach="chapter")
        lines, said = read_with_reasons(source, unit)
        for line in lines:
            text = (*written(line), *reasons_in([line], said))
            items = taught.get((id(unit), line.number), ())
            steps = items and _maintenance.words_of(line)[:1] in (("to",), ("the",))
            for kind, item in items:
                name = item.name if kind == "value" else item.verb
                key = (kind, name, tuple(sorted(str(param.prep) for param in item.params)), label)
                while key in definitions:
                    key = (*key, "again")
                definition = Definition(key, kind, name, item, label, line, text)
                if steps:
                    definitions[key] = definition
                else:
                    implied.append(definition)
            if not steps:
                sentences.append(Sentence(label, line, text))
    return definitions, sentences, implied


def project_files(compiler):
    """The bytes of project.english and of each resource it names, or None outside a project."""
    project = getattr(compiler, "project", None)
    if project is None:
        return None
    files = {"project.english": project.root / "project.english", **project.resources}
    return {name: path.read_bytes() if path.is_file() else None for name, path in files.items()}


def _inputs(definition):
    return tuple((str(param.prep), str(param.type)) for param in definition.item.params)


_SAME_THING = (
    lambda one: (one.kind, one.name, one.unit, _inputs(one)),
    lambda one: (one.kind, one.name, one.unit, tuple(sorted(prep for prep, _ in _inputs(one)))),
    lambda one: (one.kind, one.name, _inputs(one)),
    lambda one: (one.kind, one.name, one.unit),
    lambda one: (one.kind, one.name),
)


def match(old, new):
    """(pairs, only in the old, only in the new). A pair is made only where there is one candidate on each side."""
    old, new, pairs = list(old), list(new), []
    for same in _SAME_THING:
        before, after = Counter(map(same, old)), Counter(map(same, new))
        later = {same(one): one for one in new}
        for one in list(old):
            key = same(one)
            if before[key] == after[key] == 1:
                pairs.append((one, later[key]))
                old.remove(one)
                new.remove(later[key])
    return sorted(pairs, key=lambda pair: (pair[0].kind != "value", pair[0].name, pair[0].unit, pair[0].line.number)), old, new


def names_shown(old, new):
    """id(definition) -> a name that tells it from the others that share its name."""
    shown = {}
    for side in (old, new):
        for one in side:
            twins = [[other for other in each if (other.kind, other.name) == (one.kind, one.name)] for each in (old, new)]
            text = one.name
            if any(len({_inputs(other) for other in each}) > 1 for each in twins):
                preps = [prep for prep, _ in _inputs(one) if prep and prep != "None"]
                text += f' ({", ".join(preps)})' if preps else " (no inputs)"
            if any(len({other.unit for other in each}) > 1 for each in twins):
                text += f' in {one.unit or "the main file"}'
            shown[id(one)] = text
    return shown


def _sort(compiler):
    """(unit, line number) -> what sort of sentence it is, for the sorts that have a name."""
    found = {}

    def add(line, sort):
        if line is not None:
            found[id(getattr(line, "unit", None)), place(line)] = sort

    for kind in compiler.kinds.values():
        add(kind.line, "description")
        for _, adjective in kind.adjectives.every():
            add(adjective.line, "adjective")
        for rule in (*kind.rules, *kind.history_rules):
            add(rule.line, "rule")
    for rule in compiler.unique_rules:
        add(rule.line, "rule")
    for rules in compiler.authority_rules.values():
        for rule in rules:
            add(rule.line, "permission")
    return found


def _block(line, whole):
    said = [" " * 2 * depth + inner.text.strip() for inner, depth in _depths(line)]
    return "\n".join(said) if whole else said[0]


def _depths(line, depth=0):
    yield line, depth
    for child in line.children:
        yield from _depths(child, depth + 1)


def _entry(sort, before, after):
    one = before or after
    whole = bool(before and after and before.line.text.strip() == after.line.text.strip())
    return {
        "sort": sort,
        "file": one.unit or None,
        "old_line": before.line.number if before else None,
        "new_line": after.line.number if after else None,
        "old": _block(before.line, whole) if before else None,
        "new": _block(after.line, whole) if after else None,
    }


def sentence_changes(old_compiler, old_sentences, new_compiler, new_sentences):
    """Each sentence outside the definitions that is not in both versions, or is in another place among the steps."""
    old_sorts, new_sorts = _sort(old_compiler), _sort(new_compiler)

    def sort_of(sentence, sorts):
        known = sorts.get((id(sentence.line.unit), sentence.line.number))
        if known is not None:
            return known
        return "example" if sentence.line.text.strip().lower().startswith("for example") else "sentence"

    changes = []
    for unit in dict.fromkeys(each.unit for each in (*old_sentences, *new_sentences)):
        before = [each for each in old_sentences if each.unit == unit]
        after = [each for each in new_sentences if each.unit == unit]
        gone = Counter(each.text for each in before) - Counter(each.text for each in after)
        come = Counter(each.text for each in after) - Counter(each.text for each in before)
        first = []

        def left(sentences, extra):
            kept = []
            for each in reversed(sentences):
                if extra[each.text]:
                    extra[each.text] -= 1
                    kept.append(each)
            return kept[::-1]

        removed, added = left(before, gone), left(after, come)
        for one in list(removed):
            near = [(SequenceMatcher(None, one.text, other.text, autojunk=False).ratio()
                     if one.line.text.split()[:1] != other.line.text.split()[:1] else
                     1 + SequenceMatcher(None, one.line.text, other.line.text, autojunk=False).ratio(), -at)
                    for at, other in enumerate(added)]
            if near and max(near)[0] >= 0.5:
                other = added[-max(near)[1]]
                added.remove(other)
                removed.remove(one)
                first.append(_entry(sort_of(one, old_sorts), one, other))
        first += [_entry(sort_of(one, old_sorts), one, None) for one in removed]
        first += [_entry(sort_of(one, new_sorts), None, one) for one in added]
        changes += sorted(first, key=lambda each: each["old_line"] or each["new_line"])
        changes += moved_sentences(before, after)
    return changes


def moved_sentences(before, after):
    """The first of the sentences both versions have that comes in another order, if any does.

    Every order counts. Of two broken rules, the failure names the one written first."""
    kept = [_shared(one, Counter(each.text for each in other)) for one, other in ((before, after), (after, before))]
    moved = next(((one, other) for one, other in zip(*kept) if one.text != other.text), None)
    return [{**_entry("order", moved[0], None), "new_line": moved[1].line.number,
             "new": moved[1].line.text.strip()}] if moved else []


def _shared(sentences, elsewhere):
    kept = []
    for each in sentences:
        if elsewhere[each.text]:
            elsewhere[each.text] -= 1
            kept.append(each)
    return kept


def shapes_moved(old, new):
    """Verbs and values of one name in another order. Which of them a sentence means can depend on it."""
    changes = []
    for key in dict.fromkeys((one.kind, one.name, one.unit) for one in old):
        both = [[Sentence(one.unit, one.line, _inputs(one)) for one in side if (one.kind, one.name, one.unit) == key]
                for side in (old, new)]
        changes += moved_sentences(*both)
    return changes


def file_changes(old_compiler, new_compiler):
    old, new = project_files(old_compiler) or {}, project_files(new_compiler) or {}
    return [{"sort": "project file", "file": name, "old_line": None, "new_line": None,
             "old": "present" if old.get(name) is not None else None,
             "new": "present" if new.get(name) is not None else None}
            for name in sorted(old.keys() | new.keys()) if old.get(name) != new.get(name)]


def outline(node, depth=0):
    """A sentence's meaning without where it was written, to see whether it is still read the same way."""
    from ._walk import is_node

    if depth > 60:
        return "..."
    if is_node(node):
        return (type(node).__name__, *((name, outline(getattr(node, name), depth + 1))
                                       for name in node.__dataclass_fields__ if name not in ("line", "col", "at")))
    if isinstance(node, (tuple, list)):
        return tuple(outline(item, depth + 1) for item in node)
    if isinstance(node, dict):
        return tuple((str(key), outline(item, depth + 1)) for key, item in node.items())
    if isinstance(node, (set, frozenset)):
        return tuple(sorted(map(repr, (outline(item, depth + 1) for item in node))))
    if hasattr(node, "verb"):
        return ("verb", node.verb, tuple(str(param.prep) for param in node.params))
    if hasattr(node, "params") and hasattr(node, "name"):
        return ("value", node.name, tuple(str(param.prep) for param in node.params))
    if isinstance(node, str) and "\x00" in node:
        return re.sub(r"\d+", "#", node)
    if callable(node):
        return "steps"
    if node is None or isinstance(node, (str, int, bool)) or type(node).__name__ in ("Fraction", "date", "Decimal"):
        return node
    return type(node).__name__


def read_alike(old, new):
    """Whether two definitions written alike also mean the same steps to the compiler."""
    return all(outline(getattr(old.item, name)) == outline(getattr(new.item, name))
               for name in ("sym_body", "pre_sym", "post_sym", "fail_sym"))


def _own_words(definition):
    """What a definition says besides its steps: its opening, promises, conditions and examples, by role and not name."""
    from ._maintenance import words_of

    roles = {tuple(param.name.split()): f"#{at}" for at, param in enumerate(definition.item.params)}
    contract = promise_lines(definition)
    said = [("opening", definition.line, _by_role([definition.line], roles))]
    for line in definition.line.children:
        for inner in flat(line):
            example = words_of(inner)[:2] == ("for", "example")
            if example or any(inner is each for each in contract):
                said.append(("example" if example else "promise", inner, _by_role(flat(inner), roles)))
    return said


def restated(old, new):
    """The promises the new version makes in the same words, apart from the names of its inputs."""
    again = {text for _, _, text in _own_words(new)}
    return {line.text.strip() for sort, line, text in _own_words(old) if sort == "promise" and text in again}


def changes_inside(old, new, shown):
    """Each promise, condition or example of a definition that is not in both versions, and a changed opening."""
    before, after = _own_words(old), _own_words(new)
    missing = Counter(text for _, _, text in before) - Counter(text for _, _, text in after)
    extra = Counter(text for _, _, text in after) - Counter(text for _, _, text in before)
    changes = []
    if before[0][2] != after[0][2]:
        changes.append(_entry("opening", Sentence(old.unit, old.line, ()), Sentence(new.unit, new.line, ())))
        changes[0].update(old=old.line.text.strip(), new=new.line.text.strip())
    for said, left, first in ((before[1:], missing, True), (after[1:], extra, False)):
        for sort, line, text in said:
            if left[text]:
                left[text] -= 1
                one = Sentence(old.unit if first else new.unit, line, ())
                changes.append(_entry(sort, one, None) if first else _entry(sort, None, one))
    kept = [[Sentence(one.unit, line, text) for _, line, text in said[1:]] for one, said in ((old, before), (new, after))]
    return [{**change, "of": shown} for change in (*changes, *moved_sentences(*kept))]


def _by_role(lines, roles):
    from .describe import _normalize_piece

    out = []
    for inner in lines:
        tokens = [token for token in inner.tokens if token.kind != "END"]
        lows = [token.low if token.kind == "WORD" else None for token in tokens]
        at = 0
        while at < len(tokens):
            role = next((words for words in roles if tuple(lows[at:at + len(words)]) == words), None)
            if role:
                out.append(roles[role])
                at += len(role)
            else:
                word = tokens[at].kind == "WORD"
                article = word and lows[at] in ("a", "an")
                out.append("a" if article else tokens[at].text if word and at else _normalize_piece(tokens[at]))
                at += 1
        out.append(inner.terminator or ".")
    return tuple(out)


def promise_lines(definition):
    """The sentences of a definition that promise something, in order."""
    from ._maintenance import words_of
    from ._walk import walk_statements
    from .prover import SPromise

    marked = {place(line) for clauses in (definition.item.pre_clauses, definition.item.post_clauses,
                                         definition.item.fail_clauses) for _, line in clauses}

    def visit(step):
        if isinstance(step, SPromise) and step.line is not None:
            marked.add(place(step.line))

    walk_statements(definition.item.sym_body, visit)
    lines = []
    for line in flat(definition.line):
        words = words_of(line)
        top = line in definition.line.children
        if line is definition.line or words[:2] == ("for", "example"):
            continue
        if line.number in marked or words[:1] in (("assume",),) or (
                top and any(words[:len(start)] == start for start in CONTRACT_STARTS)):
            lines.append(line)
    return lines
