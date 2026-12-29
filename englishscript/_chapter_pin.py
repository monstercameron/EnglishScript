from __future__ import annotations

import hashlib
import re

_PIN = re.compile(r"sha256:([0-9a-fA-F]{64})\Z")
_PIN_CLAUSE = re.compile(r"\s+\(\s*pinned\b[^)]*(?:\)|\Z)", re.I)
_DOMAIN = "EnglishScript chapter AST SHA-256 v1"


def parse_pin(value):
    match = _PIN.fullmatch(str(value).strip())
    if match is None:
        return None
    return "sha256:" + match.group(1).lower()


def canonical_chapter_pin(source, compiler_version=None):
    if compiler_version is None:
        from . import __version__
        compiler_version = __version__
    from ._memory import read_with_reasons, reasons_in
    from .describe import _serialize_lines

    chunks = [_DOMAIN, "compiler:" + str(compiler_version)]
    lines, said = read_with_reasons(source)
    _serialize_lines(lines, chunks)
    chunks += reasons_in(lines, said)
    payload = "\n".join(chunks).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def matches_chapter_pin(source, pin, compiler_version=None):
    canonical = parse_pin(pin)
    return canonical is not None and canonical_chapter_pin(source, compiler_version) == canonical


def verify_chapter_pin(source, pin, display_name="chapter", compiler_version=None):
    canonical = parse_pin(pin)
    if canonical is None:
        return False, 'A chapter pin is "sha256:" followed by exactly 64 hexadecimal digits.'
    current = canonical_chapter_pin(source, compiler_version)
    if current != canonical:
        return False, (f'The {display_name} chapter does not match its pinned content hash ({canonical}). '
                       f'Review what changed. The pin for the chapter as it is now is "{current}".')
    return True, None


def mark_pinned_unit(unit, source, pin):
    unit.source = source
    unit.chapter_pin = parse_pin(pin)


def read_reference(sentence):
    if not sentence.eat_punct("("):
        return None
    sentence.expect_word("pinned", teach="chapter")
    token = sentence.peek()
    if token.kind != "STRING":
        sentence.fail('Pin a chapter with a quoted SHA-256 value, such as "sha256:<64 hexadecimal digits>".',
                      token, teach="chapter")
    raw_pin = sentence.next().value
    pin = parse_pin(raw_pin)
    if pin is None:
        sentence.fail('A chapter pin is "sha256:" followed by exactly 64 hexadecimal digits.', token,
                      teach="chapter")
    sentence.expect_punct(")")
    return pin


def strip_pin_clause(line):
    return _PIN_CLAUSE.sub("", line, count=1)
