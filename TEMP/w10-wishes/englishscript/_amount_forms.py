from __future__ import annotations

import hashlib
import re

from .runtime import BUILTIN_CURRENCIES


_DECLARATION = re.compile(
    r"(?im)^[ \t]*(?:a|an)\s+([a-z][a-z ]*?\s+amount)\s+is\s+a\s+whole\s+number\s+of\s+([a-z][a-z ]*)\.[ \t]*$"
)
_CURRENCY_DECLARATION = re.compile(
    r"(?im)^\s*([A-Z]{2,5})(?:\s+\([^)]*\)|\s+with\s+\d+\s+decimal\s+places)?\s+is\s+a\s+currency\."
)
_NUMBER = r"(?:\d[\d,]*(?:\.\d+)?)"
_CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def _code_for(name: str, used: set[str]) -> str:
    alphabet_size = len(_CODE_ALPHABET)
    space = alphabet_size**5
    start = int.from_bytes(hashlib.sha256(name.casefold().encode("utf-8")).digest()[:8], "big") % space
    for offset in range(space):
        value = (start + offset) % space
        chars = []
        for _ in range(5):
            value, digit = divmod(value, alphabet_size)
            chars.append(_CODE_ALPHABET[digit])
        code = "".join(chars)
        if code not in used:
            used.add(code)
            return code
    raise ValueError("No unused five-letter unit code is available.")


def _map_unquoted(source: str, transform) -> str:
    parts = re.split(r'("(?:\\.|[^"\\])*")', source)
    out = []
    for part in parts:
        if not part.startswith('"'):
            out.append(transform(part))
            continue
        out.append(re.sub(r"\{([^{}]*)\}", lambda m: "{" + transform(m.group(1)) + "}", part))
    return "".join(out)


def _measure_codes(declarations: str, source: str = ""):
    found = []
    seen = set()
    for match in _DECLARATION.finditer(declarations):
        key = (match.group(1).strip().casefold(), match.group(2).strip().casefold())
        if key not in seen:
            seen.add(key)
            found.append(match)
    if not found:
        return []

    used = {code.upper() for code in BUILTIN_CURRENCIES}
    used.update(code.upper() for code in _CURRENCY_DECLARATION.findall(declarations))
    used.update(code.upper() for code in _CURRENCY_DECLARATION.findall(source))
    measures = []
    for match in found:
        name, unit = match.group(1).strip(), match.group(2).strip()
        code = _code_for(name, used)
        measures.append((name, unit, code))
    return measures


def codes(declarations: str) -> dict[str, str]:
    """Return generated native codes keyed by amount type name."""
    return {name: code for name, unit, code in _measure_codes(declarations)}


def lower(source: str, declarations: str) -> str:
    """Lower declared whole-number measures to isolated native currency units."""
    measures = _measure_codes(declarations, source)
    if not measures:
        return source

    def transform(text: str) -> str:
        out = text
        for name, unit, code in measures:
            out = re.sub(rf"\b{re.escape(name)}\b", code, out, flags=re.IGNORECASE)
        for _, unit, code in measures:
            unit_pattern = re.escape(unit)
            out = re.sub(
                rf"(?<![\w.])({_NUMBER})\s+{unit_pattern}\b",
                lambda m: f"{m.group(1)} {code}",
                out,
                flags=re.IGNORECASE,
            )
        return out

    lowered = source
    unique_matches = []
    seen = set()
    for match in _DECLARATION.finditer(declarations):
        key = (match.group(1).strip().casefold(), match.group(2).strip().casefold())
        if key not in seen:
            seen.add(key)
            unique_matches.append(match)
    for match, (name, unit, code) in zip(unique_matches, measures):
        declaration = re.compile(re.escape(match.group(0)), re.IGNORECASE)
        lowered = declaration.sub(f"{code} with 0 decimal places is a currency.", lowered, count=1)
    return _map_unquoted(lowered, transform)
