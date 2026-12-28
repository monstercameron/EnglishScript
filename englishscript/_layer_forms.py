"""Read the forms first offered with "Use structured English." in every program.

The expansion runs on parsed lines once the program's verbs are known, so a
verb or name the program declares keeps its own sentences.
"""

import re

from . import (
    _effect_bounds, _expect_forms, _finish_with, _outline, _position_forms, _queue_forms,
    _return_checks, _structured,
)
from .lexer import EnglishError, read_source


_QUEUE = re.compile(r"\bqueue of\b|\bto the back of\b|^\s*Take the first of\b", re.IGNORECASE)
_RANGE = re.compile(r"\bfrom -?\d+ through \d+\.$|\bof at least \d+\.$", re.IGNORECASE)
_BLOCK = (
    ("Finish with:", "finish"),
    ("On return:", "on"),
    ("Change only ", "change"),
    ("Directly change only ", "directly"),
)


def _walk(lines):
    for line in lines:
        yield line
        yield from _walk(line.children)


def _text(line):
    own = " " * line.indent + line.text.strip()
    return "\n".join([own, *(_text(child) for child in line.children)])


def _verbs(compiler, lines):
    words = {key.split()[0] for key in compiler.procs.all}
    for line in _walk(lines):
        tokens = line.tokens
        if len(tokens) > 2 and tokens[0].is_word("to") and not tokens[1].is_word("work"):
            words.add(tokens[1].low)
        if "must know how to" in line.text:
            words.update(child.tokens[0].low for child in line.children if child.tokens)
    return frozenset(words)


class _Expansion:
    def __init__(self, compiler, lines):
        self.compiler = compiler
        self.verbs = _verbs(compiler, lines)
        self.declarations = "\n".join(_text(line) for line in lines)
        self.generic_queue = "A queue of any " in self.declarations
        self.keep_back = "back (" in self.declarations

    def parse(self, texts, trigger):
        """Lines for new sentences, standing where `trigger` stood."""
        unchanged = {}
        for line in _walk([trigger]):
            unchanged.setdefault((line.indent, line.text.strip()), []).append(line)
        try:
            made = read_source("\n".join(texts), unit=trigger.unit, math_symbols=trigger.math_symbols)
        except EnglishError:
            return None

        shift = trigger.indent - (made[0].indent if made else trigger.indent)
        written = {(line.indent + shift, line.text.strip()) for line in _walk(made)}
        rewritten = {}
        for line in _walk([trigger]):
            if (line.indent, line.text.strip()) not in written:
                rewritten.setdefault(line.indent, line.number)

        def place(line, by):
            line.indent += by
            old = unchanged.get((line.indent, line.text.strip()))
            line.number, line.library = rewritten.get(line.indent, trigger.number), trigger.library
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
            for child in line.children:
                place(child, by)

        for line in made:
            place(line, shift)
        return made

    def block_forms(self, line):
        """Forms that rearrange a whole top-level block, such as a verb."""
        inner = [child.text.strip() for child in _walk(line.children)]
        if not inner or any(text.endswith("these lines:") for text in inner):
            return None
        text = _text(line)
        if any(_structured.SHORT_EXIT.fullmatch(sentence) for sentence in inner):
            text = "\n".join(_structured.expand_exits(text.splitlines()))
            inner = [sentence.strip() for sentence in text.splitlines()[1:]]
        wanted = [mark for mark, word in _BLOCK
                  if word not in self.verbs and any(sentence.startswith(mark) for sentence in inner)]
        positions = any(sentence.endswith("with their positions:") for sentence in [line.text.strip(), *inner])
        try:
            if any("hange only " in mark for mark in wanted):
                text = _effect_bounds.lower(text, self.declarations)
            if "Finish with:" in wanted:
                text = _finish_with.lower(text)
            if "On return:" in wanted:
                text = _return_checks.lower(text)
            if positions:
                text = _position_forms.lower(text, self.declarations)
        except ValueError as error:
            raise EnglishError(str(error), line) from error
        return text.splitlines() if text != _text(line) else None

    def sentence_forms(self, line, following):
        text = line.text.strip()
        first = line.tokens[0].low if line.tokens else ""
        if not line.children and first == "if" and _structured.SHORT_EXIT.fullmatch(text):
            return list(_structured.expand_exits([text]))
        if _QUEUE.search(text) and not self.generic_queue:
            changed = _queue_forms.lower(text, self.verbs, self.keep_back)
            if changed != text:
                return changed.splitlines()
        if "only one of the" in text and first not in ("to", "a", "an", "while", "otherwise", "whenever"):
            rewritten, lists = _expect_forms.unique(text)
            if lists:
                guards = [guard for items in lists for guard in _expect_forms.unique_guard(items)]
                checks = _expect_forms.check_lines(rewritten, self.verbs)
                return guards + (checks or [rewritten])
        if first in ("expect", "require") and not line.children:
            if following is not None and following.tokens and following.tokens[0].is_word("otherwise"):
                return None
            return _expect_forms.check_lines(text, self.verbs)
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
        if not line.children and _RANGE.search(text):
            changed = _structured.refinements(text)
            if changed != text:
                return [changed]
        return None

    def expand(self, lines, top):
        result = []
        for index, line in enumerate(lines):
            if line.broken:
                result.append(line)
                continue
            texts = None
            if top:
                texts = self.declaration_forms(line)
                if texts is None:
                    texts = self.block_forms(line)
                if texts is not None:
                    made = self.parse(texts, line) if texts else []
                    if made is not None:
                        result.extend(self.expand(made, False))
                        continue
            following = lines[index + 1] if index + 1 < len(lines) else None
            texts = self.sentence_forms(line, following)
            made = self.parse(texts, line) if texts else None
            if made is not None:
                if line.children:
                    made[-1].children = line.children
                for new in made:
                    new.children = self.expand(new.children, False)
                result.extend(made)
                continue
            if line.children:
                line.children = self.expand(line.children, False)
            result.append(line)
        return result


def expand(compiler, lines):
    return _Expansion(compiler, lines).expand(lines, True)
