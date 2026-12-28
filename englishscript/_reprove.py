from __future__ import annotations

from collections import Counter
from pathlib import Path

from . import _inventory as inv
from .compiler import KEYWORDS
from .lexer import EnglishError, chapter_of
from ._proof_cache import no_kept_proofs

_FUNCTION_WORDS = {"a", "an", "the", "of", "to", "is", "are", "and", "or", "if", "then", "be", "by", "in", "on",
                   "at", "for", "with", "from", "it", "its", "their", "this", "that", "verb", "value", "when",
                   "only", "works", "answer", "end"}


def _declared_names(inventory):
    compiler = inventory.compiler
    names = set()
    for action in inventory.actions:
        names.update(action.name.split())
    for kind in inventory.kinds.values():
        for text in (kind.word, kind.plural, *kind.fields, *kind.props, *kind.adjectives):
            names.update(str(text).split())
    for binding in compiler.globals.names.values():
        names.update(str(binding.name).split())
    return {_stem(word.casefold()) for word in names}


def _stem(word):
    for ending, repair in (("ies", "y"), ("sses", "ss"), ("ches", "ch"), ("shes", "sh"), ("xes", "x"), ("s", "")):
        if word.endswith(ending) and len(word) > len(ending) + 1 and not word.endswith("ss"):
            return word[:-len(ending)] + repair
    return word


class Block:
    def __init__(self, file, line):
        self.file = file
        self.line = line.number
        self.header = line.text.strip()
        self.numbers = set()
        self.text = []
        self.words = set()

    def add(self, line):
        self.numbers.add(line.number)
        self.text.append((len(line.text) - len(line.text.lstrip(" ")),
                          " ".join(str(t.text) for t in line.tokens if t.kind != "END"), line.terminator))
        for token in line.tokens:
            if token.kind == "WORD":
                self.words.add(_stem(token.text.casefold()))
        for child in line.children or ():
            self.add(child)

    @property
    def key(self):
        return tuple(self.text)


def _top_lines(inventory, source):
    from .lexer import read_source
    compiler = inventory.compiler
    version = compiler.main.version_line
    yield inventory.name, read_source(source, unit=compiler.main, problems=[])
    for chapter in sorted(getattr(compiler, "chapters", {}).values(), key=lambda unit: str(unit.file)):
        if chapter.path is None or chapter.path == compiler.main.path:
            continue
        text = Path(chapter.path).read_text(encoding="utf-8")
        yield chapter.file, read_source(compiler.prepare_source(text, chapter), unit=chapter, problems=[],
                                        source_map=chapter.source_map, inherited_version=version)


def blocks_of(inventory, source):
    return [_block(file, line) for file, lines in _top_lines(inventory, source) for line in lines]


def _block(file, line):
    block = Block(file, line)
    block.add(line)
    return block


def reasons(old, new, old_names, new_names):
    before, after = Counter(block.key for block in old), Counter(block.key for block in new)
    changed = [block for block in new if after[block.key] > before[block.key]]
    removed = [block for block in old if before[block.key] > after[block.key]]
    names = (old_names | new_names) - {_stem(word) for word in _FUNCTION_WORDS}
    keywords = {_stem(word) for word in KEYWORDS} - names

    def linked(block):
        return (block.words & names) - keywords

    why = {}
    reached = {}
    for block in changed:
        why[id(block)] = "this block changed"
        for word in linked(block):
            reached.setdefault(word, f'the changed block "{block.header}"')
    for block in removed:
        for word in linked(block):
            reached.setdefault(word, f'the removed or earlier block "{block.header}"')
    waiting = [block for block in new if id(block) not in why]
    moved = True
    while moved:
        moved = False
        for block in list(waiting):
            shared = sorted(linked(block) & reached.keys())
            if not shared:
                continue
            why[id(block)] = f'it shares the name "{shared[0]}" with {reached[shared[0]]}'
            for word in linked(block):
                reached.setdefault(word, f'"{block.header}", which a change reaches')
            waiting.remove(block)
            moved = True
    return why, changed, removed


def guarantees(inventory):
    found = []
    for result in inventory.results:
        if result.rule_text is not None or result.line is None:
            continue
        status = result.status
        if status == "holds" and inv.qualified(result) != "proved":
            status = inv.qualified(result)
        found.append((result.line, result.line.text.strip(), "promise", status, result.message))
    for kind in inventory.kinds.values():
        for rule in [*kind.rules, *kind.history_rules]:
            if rule.line is None or rule.line.library:
                continue
            status = inv.rule_status(inventory, rule)
            status = {"proved": "holds", "broken": "fails"}.get(status, status)
            failure = next((r.message for r in inventory.results
                            if r.rule_text == rule.text and r.status != "holds"), None)
            found.append((rule.line, rule.text, "rule", status, failure))
    return found


def _where(inventory, blocks, line):
    file = inv.location(inventory.name, line)
    if chapter_of(line) is None:
        file = inventory.name
    return next((block for block in blocks if block.file == file and line.number in block.numbers), None)


def _keyed(inventory, blocks):
    found = {}
    for line, claim, kind, status, message in guarantees(inventory):
        block = _where(inventory, blocks, line)
        header = block.header if block else ""
        found[(kind, header, claim)] = (line, block, status, message)
    return found


def prove_changes_only(old_source, new_source, *, old_folder=None, new_folder=None, old_name=None, new_name=None):
    with no_kept_proofs():
        try:
            old = inv.load(old_source, folder=old_folder, name=old_name)
        except EnglishError as error:
            error.message = f"In the earlier version, {old_name or 'OLD'}: {error.message}"
            raise
        new = inv.load(new_source, folder=new_folder, name=new_name)
    old_blocks, new_blocks = blocks_of(old, old_source), blocks_of(new, new_source)
    why, changed, removed = reasons(old_blocks, new_blocks, _declared_names(old), _declared_names(new))
    earlier, later = _keyed(old, old_blocks), _keyed(new, new_blocks)
    entries = []
    for key, (line, block, status, message) in sorted(later.items(), key=lambda item: (
            inv.location(new.name, item[1][0]), item[1][0].number, item[0][2])):
        kind, _, claim = key
        if key not in earlier:
            reason = "it is new or was reworded"
        elif block is not None and id(block) in why:
            reason = why[id(block)]
        else:
            reason = ("no changed block shares a declared name with it; proved again anyway, "
                      "because nothing is skipped")
        entry = {"claim": claim, "kind": kind, "file": inv.location(new.name, line), "line": line.number,
                 "affected_by_change": key not in earlier or (block is not None and id(block) in why),
                 "why": reason, "how": "proved again", "before": earlier[key][2] if key in earlier else None,
                 "now": status}
        if message and status != "holds":
            entry["detail"] = message
        entries.append(entry)
    gone = [{"claim": claim, "kind": kind, "was": value[2]}
            for (kind, header, claim), value in sorted(earlier.items(), key=lambda item: item[0])
            if (kind, header, claim) not in later]
    return {
        "report": "prove-changes-only",
        "old": old.name,
        "new": new.name,
        "changed_blocks": [{"file": b.file, "line": b.line, "sentence": b.header} for b in changed],
        "removed_or_earlier_blocks": [{"file": b.file, "line": b.line, "sentence": b.header} for b in removed],
        "guarantees": entries,
        "no_longer_stated": gone,
        "totals": {"guarantees": len(entries),
                   "affected_by_change": sum(e["affected_by_change"] for e in entries),
                   "proved_again": len(entries), "taken_from_an_earlier_proof": 0,
                   "got_worse": sum(e["before"] == "holds" and e["now"] != "holds" for e in entries)},
    }
