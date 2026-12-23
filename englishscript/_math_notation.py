"""Read optional mathematical signs as their EnglishScript words.

This is a surface-normalization step only.  It does not choose the meaning of
an overloaded word such as ``in``; the compiler still resolves that from the
types and sentence being read.
"""
from __future__ import annotations

from dataclasses import dataclass

from .lexer import SUPERSCRIPTS


_WORDS = {
    "≠": ("is", "not"), "!=": ("is", "not"),
    "∧": ("and",), "∨": ("or",), "¬": ("not",),
    "∈": ("is", "in"), "∉": ("is", "not", "in"),
    "⊆": ("is", "a", "subset", "of"),
    "√": ("the", "square", "root", "of"),
    "∀": ("For", "every"), "∃": ("For", "at", "least", "one"),
    "forall": ("For", "every"), "exists": ("For", "at", "least", "one"),
}
_PUNCT = {"≤": ("is", "at", "most"), "≥": ("is", "at", "least"), "·": ("*",)}
_UNICODE = frozenset("≠∧∨¬∈∉⊆⇒⇔∀∃≤≥·√")
MATH_GLOSSES = {
    "·": ("·", "times"),
    "√": ("√", "the square root of"),
    "∀": ("∀", "for every"), r"\forall": ("∀", "for every"),
    "forall": ("∀", "for every"),
    "∃": ("∃", "for at least one"), r"\exists": ("∃", "for at least one"),
    "exists": ("∃", "for at least one"),
    "∈": ("∈", "is in"), r"\in": ("∈", "is in"),
    "∉": ("∉", "is not in"), r"\notin": ("∉", "is not in"),
    "≤": ("≤", "is at most"), "<=": ("≤", "is at most"), r"\le": ("≤", "is at most"),
    "≥": ("≥", "is at least"), ">=": ("≥", "is at least"), r"\ge": ("≥", "is at least"),
    "≠": ("≠", "is not"), "!=": ("≠", "is not"), r"\ne": ("≠", "is not"),
    "∧": ("∧", "and"), r"\and": ("∧", "and"),
    "∨": ("∨", "or"), r"\or": ("∨", "or"),
    "¬": ("¬", "not"), r"\not": ("¬", "not"),
    "⇒": ("⇒", "implies"), "=>": ("⇒", "implies"), r"\implies": ("⇒", "implies"),
    "⇔": ("⇔", "if and only if"), "<=>": ("⇔", "if and only if"), r"\iff": ("⇔", "if and only if"),
    "⊆": ("⊆", "is a subset of"), r"\subseteq": ("⊆", "is a subset of"),
}


def normalize(tokens):
    """Return parser tokens for math duals, keeping each replacement at its source span.

    ``tokens`` is normally a lexer token list. Strings are deliberately opaque:
    only tokens whose kind is ``MATH`` or the exact ASCII quantifier words are
    considered here.
    """
    out = []
    quantified_domain = False
    for index, token in enumerate(tokens):
        spelling = token.text
        if token.kind == "MATH" and spelling in _PUNCT:
            words = _PUNCT[spelling]
            kind = "PUNCT" if spelling == "·" else "WORD"
            out.extend(_copy(token, kind, word) for word in words)
        elif token.kind == "MATH" and spelling == "||":
            out.append(_copy(token, "MATH_OP", "||"))
        elif token.kind == "MATH" and spelling in ("⇒", "=>", "⇔", "<=>"):
            out.append(_copy(token, "MATH_OP", "implies" if spelling in ("⇒", "=>") else "iff"))
        elif token.kind == "MATH" and spelling in _WORDS:
            if spelling in ("∀", "∃"):
                quantified_domain = True
            if spelling == "∈" and quantified_domain:
                words = ("in",)
                quantified_domain = False
            else:
                words = _WORDS[spelling]
            out.extend(_copy(token, "WORD", word) for word in words)
        elif (token.kind == "WORD" and token.low in ("forall", "exists")
              and index + 2 < len(tokens) and tokens[index + 1].kind == "WORD"
              and tokens[index + 2].is_word("in")):
            quantified_domain = True
            out.extend(_copy(token, "WORD", word) for word in _WORDS[token.low])
        else:
            out.append(token)
            if token.kind == "PUNCT" and token.text in (",", ".", ":"):
                quantified_domain = False
    return out


def _copy(token, kind, text):
    """Make a normalized token without losing its original source extent."""
    from .lexer import Token
    return Token(kind, text, token.col, None, token.end, token.text)


@dataclass(frozen=True)
class StyleFinding:
    start: int
    end: int
    spelling: str
    replacement: str | None
    message: str


def style_findings(tokens, style="mixed"):
    """Return notation findings for ``mixed``, ``english-only`` or ``ascii-only``.

    The function is deliberately independent of the command line and linter so
    callers can attach findings to existing diagnostics without re-tokenizing.
    ``replacement`` is a safe, local spelling suggestion or ``None`` when a
    larger syntactic context is needed.
    """
    if style not in {"mixed", "english-only", "ascii-only"}:
        raise ValueError('style must be "mixed", "english-only" or "ascii-only"')
    if style == "mixed":
        return []
    found = []
    seen = set()
    for index, token in enumerate(tokens):
        spelling = token.source_text or (
            token.text if token.kind == "MATH" or token.kind == "PUNCT" and token.text in ("<=", ">=")
            else None
        )
        if (spelling is None and token.kind == "WORD" and token.low in ("forall", "exists")
                and index + 2 < len(tokens) and tokens[index + 1].kind == "WORD"
                and tokens[index + 2].is_word("in")):
            spelling = token.low
        if spelling is None:
            continue
        identity = (token.col, token.end, spelling)
        if identity in seen:
            continue
        seen.add(identity)
        if style == "english-only":
            replacement = _english_spelling(spelling)
            if replacement is not None:
                found.append(StyleFinding(token.col, token.end, spelling, replacement,
                                          f'Use English words in place of "{spelling}".'))
        elif spelling in _UNICODE or spelling[0] in SUPERSCRIPTS:
            replacement = _ascii_spelling(spelling)
            found.append(StyleFinding(token.col, token.end, spelling, replacement,
                                      f'Use ASCII notation in place of "{spelling}".'))
    return found


def _english_spelling(symbol):
    if symbol[0] in SUPERSCRIPTS:
        return " raised to the power of " + "".join(SUPERSCRIPTS[ch] for ch in symbol)
    return MATH_GLOSSES.get(symbol, (None, None))[1]


def _ascii_spelling(symbol):
    return {
        "≤": "<=", "≥": ">=", "≠": "!=", "∧": "and", "∨": "or", "¬": "not",
        "∈": "in", "∉": "not in", "⊆": "is a subset of", "⇒": "=>", "⇔": "<=>",
        "∀": "forall", "∃": "exists", "·": "*",
    }.get(symbol, _english_spelling(symbol))
