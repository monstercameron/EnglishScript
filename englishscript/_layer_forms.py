"""Read the forms first offered with "Use structured English." in every program.

The expansion runs on parsed lines once the program's verbs are known, so a
verb or name the program declares keeps its own sentences.
"""

import re
from dataclasses import replace

from . import (
    _amount_forms, _effect_bounds, _expect_forms, _finish_with, _giving_forms, _group_loops, _grouped_rows, _history, _outline, _position_forms,
    _question_forms, _queue_forms, _range_rows, _relationships, _resource_tables, _return_checks, _secondary_index, _structured,
    _tally_forms, _total_tables,
)
from ._source_map import SourceMap, SourceSpan
from .lexer import EnglishError, read_source


_QUEUE = re.compile(r"\bqueue of\b|\bto the back of\b|^\s*Take the first of\b", re.IGNORECASE)
_IDENTITY = re.compile(r"\s*An? [a-z][a-z0-9 -]* has its own identity\.\s*$", re.IGNORECASE)
_UNGUARDED = ("to", "a", "an", "while", "otherwise", "whenever")
_BLOCK = ("Finish with:", "On return:", "Change only ", "Directly change only ")


def _walk(lines):
    for line in lines:
        yield line
        yield from _walk(line.children)


def _text(line):
    own = " " * line.indent + line.text.strip()
    return "\n".join([own, *(_text(child) for child in line.children)])


def _as_written(source):
    """A source map of the lines a sentence was written on, for a file that no front end rewrote."""
    rows, places = {}, []
    for at in range(len(source.text)):
        number, row, column, _ = source.physical_at(at)
        rows[number] = row
        places.append(SourceSpan(number, column, 1))
    original = "\n".join(rows.get(number, "") for number in range(1, max(rows, default=0) + 1))
    return SourceMap(source.text, original, places)


def _stand_for(line, source):
    """Let a new line be reported where `source` was written, word for word where the two agree."""
    written, offsets, new, old = source.source_map, source.source_offsets, line.text, source.text
    if written is None:
        written, offsets = _as_written(source), range(len(old))
    if len(offsets) != len(old):
        return
    shared = min(len(new), len(old))
    start = next((at for at in range(shared) if new[at] != old[at]), shared)
    kept = next((at for at in range(shared - start) if new[-at - 1] != old[-at - 1]), shared - start)
    if new[:start].isspace() or not start:
        at = written.locate(offsets[source.indent]) if source.indent < len(offsets) and offsets[source.indent] is not None else None
        if at is not None:
            row = written.line_text(at.line)
            whole = SourceSpan(at.line, at.column, len(row.rstrip()) - at.column, True)
            line.source_map = SourceMap(new, written.original, [whole] * len(new))
            line.source_offsets = list(range(len(new)))
            return
    between = [None] * (len(new) - start - kept)
    line.source_map = written
    line.source_offsets = [*offsets[:start], *between, *offsets[len(old) - kept:]]


def _verbs(compiler, lines):
    words = {key.split()[0] for key in compiler.procs.all}
    for line in _walk(lines):
        tokens = line.tokens
        if len(tokens) > 2 and tokens[0].is_word("to") and not tokens[1].is_word("work"):
            words.add(tokens[1].low)
        if "must know how to" in line.text:
            words.update(child.tokens[0].low for child in line.children if child.tokens)
    return frozenset(words)


def _used(compiler):
    """The sentences of the files this one uses, and of the files they use."""
    found, waiting = [], [compiler.unit]
    while waiting:
        for unit in waiting.pop().uses:
            if unit not in found:
                found.append(unit)
                waiting.append(unit)
    lines = compiler.analogy_unit_lines
    return [line for unit in sorted(found, key=lambda unit: unit.number) for line in lines.get(unit, ())]


def declarations(compiler, lines):
    """The text of this file and of those it uses."""
    return "\n".join(_text(line) for line in (*_used(compiler), *lines))


class Expansion:
    def __init__(self, compiler, lines):
        self.compiler = compiler
        self.verbs = _verbs(compiler, lines)
        self.declarations = "\n".join(_text(line) for line in lines)
        compiler.amounts.update(_amount_forms.declared(self.declarations))
        self.generic_queue = "A queue of any " in self.declarations
        self.tallies = "A tally of any " not in self.declarations
        self.names = _tally_forms.Names(self.declarations)
        self.tables = _grouped_rows.declared(lines)
        self.enums = _total_tables.enumerations(lines)
        self.indexed = _secondary_index.Tables(lines, compiler.amounts)
        used = _used(compiler)
        self.all_declarations = declarations(compiler, lines)
        self.questions = _question_forms.Questions(lines, used)
        try:
            self.relations = _relationships.reader(self.all_declarations)
        except EnglishError as error:
            raise EnglishError(error.message, next(
                (line for line in lines if " when the " in line.text), None)) from error
        self.spans = _range_rows.Tables(lines)
        self.history = self.ledger(lines)
        self.history_made = False
        self.positions_made = "A positioned entry of any element type is a record with:" in self.all_declarations

    def ledger(self, lines):
        """The reader of this file's history sentences, if it has any."""
        written = list(_walk(lines))
        if not _history.uses_history(self.all_declarations, [line.text for line in written]):
            return None
        at = None
        try:
            ledger = _history.Ledger(self.all_declarations, [" " * line.indent + line.text.strip() for line in written])
            for at in written:
                ledger.check(" " * at.indent + at.text.strip())
        except EnglishError as error:
            error.line = at
            raise
        self.compiler.history_bindings.append((self.compiler.unit, ledger.name))
        return ledger

    def parse(self, texts, trigger):
        """Lines for new sentences, standing where `trigger` stood."""
        unchanged = {}
        for line in _walk([trigger]):
            unchanged.setdefault((line.indent, line.text.strip()), []).append(line)
        if trigger.children and texts[-1].endswith(":"):
            body = " " * (len(texts[-1]) - len(texts[-1].lstrip()) + 2) + "Stop."
            texts = [*texts, body]
        try:
            made = read_source("\n".join(texts), unit=trigger.unit, math_symbols=trigger.math_symbols)
        except EnglishError:
            return None

        shift = trigger.indent - (made[0].indent if made else trigger.indent)
        written = {(line.indent + shift, line.text.strip()) for line in _walk(made)}
        rewritten = {}
        for line in _walk([trigger]):
            if (line.indent, line.text.strip()) not in written:
                rewritten.setdefault(line.indent, line)
        before, after = list(_walk([trigger])), list(_walk(made))
        same_shape = [line.indent for line in before] == [line.indent + shift for line in after]
        stood = {id(new): old for new, old in zip(after, before)} if same_shape else {}

        def place(line, by):
            line.indent += by
            old = unchanged.get((line.indent, line.text.strip()))
            source = stood.get(id(line)) or rewritten.get(line.indent, trigger)
            line.number, line.library = source.number, trigger.library
            if old:
                original = old.pop(0)
                line.number, line.raw, line.segments = original.number, original.raw, original.segments
                line.source_map, line.source_offsets = original.source_map, original.source_offsets
                line.text, line.tokens = original.text, original.tokens
            else:
                line.raw = None
                if by:
                    line.text = " " * by + line.text
                    for token in line.tokens:
                        token.col += by
                        if token.span_end is not None:
                            token.span_end += by
                _stand_for(line, source)
            for child in line.children:
                place(child, by)

        for line in made:
            place(line, shift)
        return made

    def standing(self, sentences):
        """Lines for sentences that stand for what was written on their source lines."""
        first = sentences[0][1]
        made = read_source("\n".join(text for text, _ in sentences), unit=first.unit, math_symbols=first.math_symbols)
        for line, (_, source) in zip(_walk(made), sentences, strict=True):
            line.number, line.library, line.raw = source.number, source.library, None
            _stand_for(line, source)
        return made

    def group_loop(self, line, header):
        """The two loops a "For each group of" loop stands for."""
        self.compiler.group_serial += 1
        loop = _group_loops.Loop(line, header, self.all_declarations, self.compiler.group_serial)
        step = line.children[0].indent - line.indent
        sentences = loop.sentences(" " * step)
        made = self.parse(sentences, replace(line, children=[]))
        if made is None:
            return None
        self.compiler.stand_ins.update(loop.stand_ins())
        body = [self.group_body(each, loop) for each in line.children]
        loops, body = self.expand(made, False), self.expand(body, False)
        self.compiler.group_loop_specs += (loop.witness(sentences, body, _walk),)
        loops[-1].children += body
        return loops

    def group_body(self, line, loop):
        line.children = [self.group_body(child, loop) for child in line.children]
        written = line.text.strip()
        read = loop.read(written)
        if read == written:
            return line
        made = self.parse([read], line)
        if made is None:
            return line
        made[0].children = line.children
        return made[0]

    def table(self, line):
        """The lines a table or an index of one stands for, if `line` is one."""
        read = next((child for child in line.children if child.text.strip().startswith("Read from ")), None)
        if read:
            imported = self.imported(line, read)
            made = self.table(imported[0])
            return imported if made is None else made
        sentences = self.indexed.declaration(line)
        if sentences is None:
            sentences = self.spans.declaration(line)
        if sentences is not None:
            return self.standing(sentences) if sentences else []
        if not line.children:
            return None
        text = line.text.strip()
        header = _grouped_rows.HEADER.fullmatch(text)
        if header:
            return self.standing(_grouped_rows.build(line, header))
        header = _total_tables.HEADER.fullmatch(text)
        if header:
            return self.standing(_total_tables.build(line, header, self.enums))
        return None

    def imported(self, line, read):
        """A table whose rows come from a resource of the project, with the rows written out."""
        load = (self.compiler.structured or _structured.FrontEnd(self.compiler)).load
        source = "\n".join([line.text.strip(), *("  " + child.text.strip() for child in line.children)])
        types = self.all_declarations
        try:
            header, *rows = _resource_tables.expand_tables(source, load, types).splitlines()
        except EnglishError as error:
            raise EnglishError(error.message, read) from error
        return self.standing([(header, line), *((row, read) for row in rows)])

    def block_forms(self, line):
        """Forms that rearrange a whole top-level block, such as a verb."""
        inner = [child.text.strip() for child in _walk(line.children)]
        if not inner or any(text.endswith("these lines:") for text in inner):
            return None
        text = _text(line)
        finishes = any(sentence.startswith(_BLOCK) or sentence.endswith("finish with:") for sentence in inner)
        if finishes and any(_structured.SHORT_EXIT.fullmatch(sentence) for sentence in inner):
            text = "\n".join(_structured.expand_exits(text.splitlines()))
            inner = [sentence.strip() for sentence in text.splitlines()[1:]]
        wanted = [mark for mark in _BLOCK if any(sentence.startswith(mark) for sentence in inner)]
        positions = any(sentence.endswith("with their positions:") for sentence in [line.text.strip(), *inner])
        try:
            if any("hange only " in mark for mark in wanted):
                text = _effect_bounds.lower(text, self.declarations)
            if "Finish with:" in wanted:
                text = _finish_with.lower(text)
            if "On return:" in wanted:
                text = _return_checks.lower(text, self.all_declarations)
            if positions:
                text = self.positioned(text)
        except ValueError as error:
            raise EnglishError(str(error), line) from error
        return text.splitlines() if text != _text(line) else None

    def positioned(self, text):
        record = "\n".join(_position_forms.record_sentences())
        return _position_forms.lower(text, self.all_declarations, self.compiler.stand_ins).removeprefix(record + "\n")

    def sentence_forms(self, line):
        text = line.text.strip()
        if _position_forms.binds(text):
            try:
                return self.positioned(text).splitlines()
            except ValueError as error:
                raise EnglishError(str(error), line) from error
        if self.questions.calls:
            changed = self.questions.sentence(text)
            if changed != text:
                return [changed]
        if self.history:
            try:
                written = self.history.sentences(text)
            except EnglishError as error:
                error.line = line
                raise
            if written is not None:
                return written
        if self.relations:
            try:
                changed = self.relations(text)
            except EnglishError as error:
                raise EnglishError(error.message, line) from error
            if changed != text:
                return [changed] if changed else []
        changed = self.spans.sentence(text)
        if changed != text:
            return [changed]
        changed = self.indexed.sentence(text)
        if changed != text:
            return [changed]
        if self.tables:
            found = _grouped_rows.sentence(text, self.tables)
            if found:
                return found
        if _QUEUE.search(text) and not self.generic_queue:
            queues = _queue_forms.declares_queues(self.all_declarations)
            changed = _queue_forms.lower(text, frozenset() if queues else self.verbs,
                                         not queues and "back (" in self.all_declarations)
            if changed != text:
                return changed.splitlines()
        return None

    def declaration_forms(self, line):
        text = line.text.strip()
        heading = _outline.HEADING.fullmatch(text)
        if heading and heading[1] == "Section" and not line.children and "section" not in self.verbs:
            return []
        if line.children and line.terminator == ":":
            group = _structured.GROUP.fullmatch(text)
            if group and group[2] != "is a record with":
                entries = ["  " + child.text.strip() for child in line.children]
                return _structured.unfold("\n".join([text, *entries])).splitlines()
        return None

    def expand(self, lines, top):
        result = []
        for line in lines:
            if line.broken:
                result.append(line)
                continue
            if self.compiler.amounts:
                line = _amount_forms.joined(line, self.compiler.amounts)
            if self.tallies and "tally of " in line.text:
                line = _tally_forms.with_map_types(line)
            if ", giving the " in line.text:
                line = _giving_forms.call(line)
            group = line.children and _group_loops.HEADER.match(line.text.strip())
            if group:
                made = self.group_loop(line, group)
                if made is not None:
                    result.extend(made)
                    continue
            texts = None
            if top and not line.children and _IDENTITY.match(_text(line)):
                continue
            if top and not self.positions_made:
                if any(_position_forms.binds(each.text.strip()) for each in _walk([line])):
                    result.extend(self.standing([(text, line) for text in _position_forms.record_sentences()]))
                    self.positions_made = True
            if top and self.history and not self.history_made:
                if any(self.history.starts(each.text) for each in _walk([line])):
                    result.extend(self.standing([(text, line) for text in self.history.preamble]))
                    self.history_made = True
            if top:
                made = self.table(line)
                if made is not None:
                    result.extend(self.expand(made, False))
                    continue
                texts = self.declaration_forms(line)
                if texts is None:
                    texts = self.block_forms(line)
                if texts is not None:
                    made = self.parse(texts, line) if texts else []
                    if made is not None:
                        result.extend(self.expand(made, False))
                        continue
            if top and _question_forms.asks(line):
                made = self.parse([self.questions.header(line)], line)
                made[-1].children = self.expand(line.children[1:], False)
                result.extend(made)
                continue
            every = self.indexed.every(line.text.strip()) if line.children else None
            if every:
                made = self.parse(every, line)
                made[-1].children += self.expand(line.children, False)
                result.extend(made)
                continue
            texts = self.sentence_forms(line)
            if texts == []:
                continue
            made = self.parse(texts, line) if texts else _tally_forms.change(line, self.names)
            if made is not None and line.children:
                made[-1].children = line.children
            first = line.tokens[0].low if line.tokens else ""
            if made is None and "only one of the" in line.text and first not in _UNGUARDED:
                made = _expect_forms.unique(line)
            if made is not None:
                for new in made:
                    new.children = self.expand(new.children, False)
                result.extend(made)
                continue
            if line.children:
                line.children = self.expand(line.children, False)
            result.append(line)
        if top:
            return [_giving_forms.block(line) if ", giving a " in line.text else line for line in result]
        return result
