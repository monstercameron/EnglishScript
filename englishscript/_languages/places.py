"""Where each word of the canonical English stands in the author's sentence.

The printer writes pieces of English, each with the span of the phrase it came from. A piece that is only part
of its phrase is placed here more exactly: a name at the author's name, a type at the type in brackets after it,
and the words between two placed pieces at the author's words between them. What cannot be placed for certain
keeps the span of its whole phrase.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

from .._source_map import SourceSpan
from ..compiler import pluralize
from .base import ES_DEF_TOKENS, ES_INDEF_TOKENS, es_adj_forms, es_pluralize

ARTICLE_KINDS = {*ES_DEF_TOKENS, *ES_INDEF_TOKENS, "of_def_ms", "to_def_ms", "the", "a"}
ARTICLE_BEFORE = re.compile(r"\b(?:the|an?) +\Z", re.IGNORECASE)
MARKS = {"(", ")", ".", ":", ","}
WORD = re.compile(r"(?<!')\b[^\W\d]+")
TYPE_AFTER = re.compile(r" \(([^()]+)\)")


def inside(inner, outer) -> bool:
    return (inner.line == outer.line and outer.column <= inner.column
            and inner.column + inner.width <= outer.column + outer.width)


@dataclass
class _Piece:
    start: int
    end: int
    region: SourceSpan
    span: SourceSpan | None = None


@dataclass
class _Chunk:
    start: int
    text: str
    region: SourceSpan
    pieces: list[_Piece] = field(default_factory=list)


def _over(first, last) -> SourceSpan:
    return SourceSpan(first.line, first.column, last.column + last.width - first.column, True)


class _Spellings:
    def __init__(self, language, glossary):
        self.language, self.glossary = language, glossary or {}
        self.known: dict[str, set[str]] = {}

    def of(self, word):
        low = word.casefold()
        if low not in self.known:
            found = {low}
            names = [low]
            for canonical, forms in self.glossary.items():
                if low in (canonical.casefold(), pluralize(canonical).casefold()):
                    shown = forms.get(self.language, canonical)
                    names.append(shown.casefold())
                    found.add(shown.casefold())
                    if self.language == "es" and "plural" in forms:
                        found.add(forms["plural"].casefold())
            for name in names:
                if self.language == "es":
                    found |= es_adj_forms(name) | {es_pluralize(name).casefold()}
                else:
                    found.add(pluralize(name).casefold())
            self.known[low] = found
        return self.known[low]

    def same(self, token, word):
        said = token.value.casefold()
        return said in self.of(word) or pluralize(said).casefold() == word.casefold()


def _type_group(tokens, k):
    """The indices of the tokens in the brackets that open just after tokens[k], or ()."""
    if k + 1 >= len(tokens) or tokens[k + 1].kind != "(":
        return ()
    for end in range(k + 2, len(tokens)):
        if tokens[end].kind == ")":
            return range(k + 2, end)
        if tokens[end].kind == "(":
            break
    return ()


def _place_names(chunk, tokens, free, spellings):
    """Split a chunk into the names, articles and types that are placed and the words that are left."""
    in_types = {n for k in free if tokens[k].kind == "word" for n in _type_group(tokens, k)}
    named = [k for k in free if tokens[k].kind == "word" and k not in in_types]
    placed: dict[tuple[int, int], SourceSpan] = {}
    brackets = [found.span(1) for found in TYPE_AFTER.finditer(chunk.text)]
    words = [found for found in WORD.finditer(chunk.text)
             if not any(start <= found.start() < end for start, end in brackets)]
    taken: dict[int, list] = {}
    for found in words:
        matches = [k for k in named if spellings.same(tokens[k], found[0])]
        if len(matches) == 1:
            taken.setdefault(matches[0], []).append(found)
    for k, matches in taken.items():
        if len(matches) != 1:
            continue
        found = matches[0]
        placed[found.span()] = _over(tokens[k], tokens[k])
        article = ARTICLE_BEFORE.search(chunk.text, 0, found.start())
        if article is not None:
            before = k - 1 if k - 1 in free and tokens[k - 1].kind in ARTICLE_KINDS else k
            placed[article.start(), article.end()] = _over(tokens[before], tokens[before])
        kind = TYPE_AFTER.match(chunk.text, found.end())
        group = [n for n in _type_group(tokens, k) if n in free]
        if kind is not None and group:
            placed[kind.span(1)] = _over(tokens[group[0]], tokens[group[-1]])
    at = 0
    for (start, end), span in sorted(placed.items()):
        if start < at:
            continue
        if chunk.text[at:start].strip():
            chunk.pieces.append(_Piece(at, start, chunk.region))
        chunk.pieces.append(_Piece(start, end, chunk.region, span))
        at = end
    if chunk.text[at:].strip():
        chunk.pieces.append(_Piece(at, len(chunk.text), chunk.region))


def _between(piece, before, after, text, tokens, free):
    region = piece.region
    low = before.column + before.width if before is not None else region.column
    high = after.column if after is not None else region.column + region.width
    if low > high and text.strip() == "'s":
        low, high, after = after.column + after.width, before.column, None
    runs: list[list[int]] = []
    for k in free:
        if tokens[k].column < low or tokens[k].column + tokens[k].width > high:
            continue
        if runs and runs[-1][-1] == k - 1:
            runs[-1].append(k)
        else:
            runs.append([k])
    if not runs:
        return None
    run = runs[0] if before is None or after is None else runs[-1]
    if before is None and len(run) > 1 and tokens[run[-1]].kind in ARTICLE_KINDS:
        run = run[:-1]
    said = [k for k in run if tokens[k].kind not in MARKS]
    if said:
        return _over(tokens[said[0]], tokens[said[-1]])
    if "".join(tokens[k].kind for k in run) == "".join(text.split()):
        return _over(tokens[run[0]], tokens[run[-1]])
    return None


def _settle_line(chunks, tokens, spellings, positions):
    regions = {chunk.region for chunk in chunks}
    free_in: dict[SourceSpan, list[int]] = {}
    for region in regions:
        children = [other for other in regions if other != region and inside(other, region)]
        free_in[region] = [
            k for k, token in enumerate(tokens)
            if inside(token, region) and not any(inside(token, child) for child in children)
        ]
    for chunk in chunks:
        free = free_in[chunk.region]
        if len(free) < 2 and not any(tokens[k].kind == "word" for k in free):
            whole = bool(free) and _over(tokens[free[0]], tokens[free[0]]) == chunk.region
            chunk.pieces = [_Piece(0, len(chunk.text), chunk.region, chunk.region if whole else None)]
        elif any(tokens[k].kind == "text" for k in free):
            chunk.pieces = [_Piece(0, len(chunk.text), chunk.region, chunk.region)]
        else:
            _place_names(chunk, tokens, free, spellings)
    pieces = [(chunk, piece) for chunk in chunks for piece in chunk.pieces]
    claimed: dict[SourceSpan, set] = {}
    for _chunk, piece in pieces:
        if piece.span is not None:
            claimed.setdefault(piece.region, set()).add(piece.span)

    def settled(piece, region):
        if piece.region != region:
            return piece.region if inside(piece.region, region) else None
        return piece.span

    found = []
    for k, (chunk, piece) in enumerate(pieces):
        if piece.span is not None:
            found.append((chunk, piece, piece.span))
            continue
        before = next((at for _, other in reversed(pieces[:k])
                       if (at := settled(other, piece.region)) is not None), None)
        after = next((at for _, other in pieces[k + 1:]
                      if (at := settled(other, piece.region)) is not None), None)
        free = [n for n in free_in[piece.region]
                if not any(inside(tokens[n], span) for span in claimed.get(piece.region, ()))]
        span = _between(piece, before, after, chunk.text[piece.start:piece.end], tokens, free)
        if span is not None:
            found.append((chunk, piece, span))
    for chunk, piece, span in found:
        for offset in range(chunk.start + piece.start, chunk.start + piece.end):
            positions[offset] = span


def settle(chunks, tokens, language, glossary=None):
    """One origin for each character of the chunks, [(text, span or None)], given the author's tokens."""
    positions: list[SourceSpan | None] = []
    lines: dict[int, list[_Chunk]] = {}
    for text, span in chunks:
        if span is not None and text.strip():
            lines.setdefault(span.line, []).append(_Chunk(len(positions), text, span))
        positions.extend([span] * len(text))
    if not tokens:
        return positions
    written: dict[int, list] = {}
    for token in tokens:
        if token.kind != "end":
            written.setdefault(token.line, []).append(token)
    spellings = _Spellings(language, glossary)
    for line, there in lines.items():
        _settle_line(there, sorted(written.get(line, ()), key=lambda token: (token.column, -token.width)),
                     spellings, positions)
    return positions
