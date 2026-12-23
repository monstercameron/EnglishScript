"""A kind described by its difference from another: "A premium plan behaves like a standard plan, except that:"."""

from __future__ import annotations

from .lexer import EnglishError, read_source

USAGE = ('An exception is "it starts with a <property> of <value>.", "it is <adjective> when ...", '
         '"its <property> is ..." or "it also has a <property> (<type>)."')


def _header(line):
    """(the new kind's words, the other kind's words) of a "behaves like" sentence."""
    toks = line.tokens[:-1]
    at = next((i for i in range(len(toks) - 1) if toks[i].is_word("behaves") and toks[i + 1].is_word("like")), None)
    if at is None or at < 2 or not toks[0].is_word("a", "an"):
        return None
    end = len(toks)
    if line.terminator == ":":
        end -= 3
        if end < at or not (toks[end].is_punct(",") and toks[end + 1].is_word("except")
                            and toks[end + 2].is_word("that")):
            return None
    new, old = toks[1:at], toks[at + 3:end]
    if not old or not toks[at + 2].is_word("a", "an") or any(token.kind != "WORD" for token in (*new, *old)):
        return None
    return tuple(token.low for token in new), tuple(token.low for token in old)


def expand(lines):
    """Put the sentences that describe the new kind in the place of each "behaves like" sentence."""
    out = []
    for index, line in enumerate(lines):
        header = _header(line)
        if header is None:
            out.append(line)
        else:
            out.extend(_described(line, *header, out, lines[index + 1:]))
    return out


def _described(line, new, old, before, after):
    from .compiler import article

    subject, other = article(" ".join(new)), article(" ".join(old))
    copied = [(part, source) for source in before if (part := _part(source, old)) is not None]
    if not any(part[0] == "has" for part, _ in copied):
        _refuse(line, f"I don't know what {other} is like.",
                f'Describe it first in this file: "{_cap(other)} has ...".', "unknown_kind")
    late = next((source for source in after if _part(source, old) is not None), None)
    if late is not None:
        _refuse(line, f"{_cap(other)} is described further on line {late.number}.",
                "Move this sentence below everything that describes it.", "kind_form")
    changes = [(_exception(child), child) for child in line.children]
    known = {part for part, _ in copied}
    for part, child in changes:
        if part[0] in ("adjective", "property") and part not in known:
            _refuse(child, f'{_cap(other)} has no worked-out "{part[1]}", so there is nothing to replace.', None,
                    "unknown_property")
    first = [(_renamed(source, old, new), line) for part, source in copied if part[0] in ("kind", "has")]
    first += [(_said_of(subject, part, child), child) for part, child in changes if part[0] == "has"]
    starts = {}
    for part, source in (*copied, *changes):
        if part[0] == "starts":
            starts.update(_starting_values(source))
    if starts:
        said = [f"{article(name)} of {value}" for name, value in starts.items()]
        source = next((child for part, child in changes if part[0] == "starts"), line)
        first.append((f"{_cap(subject)} starts with {', '.join(said)}.", source))
    replacing = {}
    for part, child in changes:
        if part[0] not in ("has", "starts"):
            replacing.setdefault(part, []).append((_said_of(subject, part, child), child))
    rest = []
    for part, source in copied:
        if part in replacing:
            rest += replacing[part]
            replacing[part] = []
        elif part[0] not in ("kind", "has", "starts") and part not in {change for change, _ in changes}:
            rest.append((_renamed(source, old, new), line))
    rest += [sentence for sentences in replacing.values() for sentence in sentences]
    return [made for text, source in (*first, *rest) for made in _lines(text, line, source)]


def _refuse(line, message, hint, teach):
    raise EnglishError(message, line, line.indent, max(1, len(line.text.strip())), hint=hint, teach=teach)


def _cap(text):
    return text[:1].upper() + text[1:]


def _follows(toks, at, words):
    return all(at + i < len(toks) and toks[at + i].is_word(word) for i, word in enumerate(words))


def _words(toks, at, *stops):
    end = at
    while toks[end].kind == "WORD" and not toks[end].is_word(*stops):
        end += 1
    return " ".join(token.low for token in toks[at:end]), end


def _part(line, kind):
    """Which part of the description of `kind` a sentence gives, or None if it gives none."""
    toks = line.tokens
    if toks[0].is_word("once") and toks[1].is_word("a", "an") and _follows(toks, 2, kind):
        return "history", line.text.strip()
    if toks[0].is_word("no") and toks[1].is_word("two") and _follows(toks, 2, _plural(kind)):
        return "unique", line.text.strip()
    if toks[0].is_word("the"):
        name, end = _words(toks, 1, "of")
        if name and toks[end].is_word("of") and toks[end + 1].is_word("a", "an") and _follows(toks, end + 2, kind) \
                and toks[end + 2 + len(kind)].is_word("is"):
            return "property", name
        return None
    if not toks[0].is_word("a", "an") or not _follows(toks, 1, kind):
        return None
    at = 1 + len(kind)
    if toks[at].is_word("may"):
        return "history", line.text.strip()
    if _follows(toks, at, ("is", "a", "kind", "of")):
        return "kind", ""
    if toks[at].is_punct("(") and any(token.is_word("has") for token in toks):
        return "has", ""
    return _said(toks, at)


def _said(toks, at):
    """What the words after the kind's name, or after "it", say about it."""
    if toks[at].is_word("has") or _follows(toks, at, ("also", "has")):
        return "has", ""
    if _follows(toks, at, ("starts", "with")):
        return "starts", ""
    if _follows(toks, at, ("can", "be")):
        return "stored", toks[at + 2].low
    if toks[at].is_word("is") and toks[at + 1].kind == "WORD":
        return "adjective", toks[at + 1].low
    if toks[at].kind == "POS":
        name, end = _words(toks, at + 1, "is", "may")
        return "rule", name
    return None


def _exception(line):
    toks = line.tokens
    part = None
    if toks[0].is_word("it"):
        part = _said(toks, 1)
    elif toks[0].is_word("its"):
        name, end = _words(toks, 1, "is", "may")
        ruled = toks[end].is_word("may") or toks[end + 1].is_word("never", "always", "provably")
        part = ("rule" if ruled else "property", name) if name and not toks[end].kind == "END" else None
    if part is None:
        _refuse(line, "I can't tell what this exception changes.", USAGE, "kind_form")
    return part


def _said_of(subject, part, line):
    toks, text = line.tokens, line.text.strip()
    after = text[toks[0].end - toks[0].col:]
    if toks[0].is_word("it"):
        return _cap(subject) + after
    if part[0] == "property":
        name, end = _words(toks, 1, "is", "may")
        return f"The {name} of {subject} {text[toks[end].col - toks[0].col:]}"
    return f"{_cap(subject)}'s{after}"


def _starting_values(line):
    toks = line.tokens
    at = next(i for i, token in enumerate(toks) if token.is_word("starts")) + 2
    values = {}
    while toks[at].is_word("a", "an", "some"):
        name, end = _words(toks, at + 1, "of")
        stop = end + 1
        while toks[stop].kind != "END" and not _next_value(toks, stop):
            stop += 1
        values[name] = line.text[toks[end].end:toks[stop].col].strip().rstrip(".:")
        while toks[stop].is_punct(",") or toks[stop].is_word("and"):
            stop += 1
        at = stop
    return values


def _next_value(toks, at):
    if not (toks[at].is_punct(",") or toks[at].is_word("and")):
        return False
    while toks[at].is_punct(",") or toks[at].is_word("and"):
        at += 1
    return toks[at].is_word("a", "an", "some")


def _plural(kind):
    from .compiler import pluralize

    return tuple(pluralize(" ".join(kind)).split())


def _renamed(line, old, new):
    """The sentence with the new kind's name wherever the other kind is named."""
    from .compiler import article

    pieces = [_renamed_text(line, old, new, article)]
    pieces += ["  " + part for child in line.children for part in _renamed(child, old, new).split("\n")]
    return "\n".join(pieces)


def _renamed_text(line, old, new, article):
    toks, text = line.tokens, line.text
    edits = []
    at = 0
    while at < len(toks):
        for words, instead in ((old, new), (_plural(old), _plural(new))):
            if _follows(toks, at, words):
                before = toks[at - 1] if at else None
                if before is not None and before.is_word("a", "an"):
                    said = article(" ".join(instead)).split(" ", 1)[0]
                    edits.append((before.col, before.end, said.capitalize() if before.text[0].isupper() else said))
                edits.append((toks[at].col, toks[at + len(words) - 1].end, " ".join(instead)))
                at += len(words) - 1
                break
        at += 1
    for start, end, instead in reversed(edits):
        text = text[:start] + instead + text[end:]
    return text.strip()


def _lines(text, line, source):
    made = read_source(text + "\n", unit=line.unit)
    left = list(made)
    while left:
        part = left.pop()
        part.number = source.number
        part.carried = source is line
        part.library = line.library
        left += part.children
    return made
