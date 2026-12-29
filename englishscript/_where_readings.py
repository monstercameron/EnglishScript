"""Which thing "the goblin" means inside a filter over goblins, when a goblin is in view already."""

WORDS_FOR_ONE = ("other", "another", "candidate", "tried")
WORDS_FOR_THE_OUTER = ("chosen", "current", "outer")


def _free(c, words):
    return next((word for word in words if c.scope.find(word) is None and word not in c.names
                 and not c.value_named(word)), words[-1])


def _phrases(s, start, stop, word):
    """The places from start to stop where "the <word>" stands as a whole name."""
    parts = word.split()
    found = []
    for i in range(start, stop - len(parts)):
        if s.toks[i].is_word("the") and all(s.toks[i + 1 + k].is_word(part) for k, part in enumerate(parts)):
            found.append((i, i + len(parts)))
    return found


def _with(s, start, stop, places, first, later):
    text, at, said = s.line.text, s.toks[start].col, []
    for n, (i, last) in enumerate(places):
        said += [text[at:s.toks[i].col], later if n else first]
        at = s.toks[last].end
    return "".join(said) + text[at:s.toks[stop - 1].end]


def refuse_the_outer_thing(c, s, start, word, named):
    """After the condition of a "where" was read: refuses "the <word>", which could be the thing tried or the one in view."""
    stop = s.i
    places = _phrases(s, start, stop, word)
    if not places or named is not None and _phrases(s, start, stop, named):
        return
    outer, one = _free(c, WORDS_FOR_THE_OUTER), _free(c, WORDS_FOR_ONE)
    if named is not None:
        tried = f"where {_with(s, start, stop, places, f'the {named}', f'the {named}')}"
    elif places[0][0] == start:
        tried = f"where {_with(s, start, stop, places, f'each {one}', f'the {one}')}"
    else:
        tried = f'where each {one} ...", and then "the {one}'
    kept = f"where {_with(s, start, stop, places, f'the {outer}', f'the {outer}')}"
    first, last = places[0]
    s.fail_span(
        f'"the {word}" can be read two ways here: the one that "where" is trying, or the one already in view.',
        (s.toks[first].col, s.toks[last].end), teach="ambiguous_name",
        hint=f'  (1) each {word} tried: "{tried}"\n'
             f'  (2) the {word} in view: on a line before this one, "Let the {outer} be the {word}.", then "{kept}"\n'
             "Write the one you mean.")


PRONOUNS = ("it", "its", "they", "them", "their")


def _top(s, start, stop):
    """The places from start to stop outside brackets."""
    depth, found = 0, []
    for i in range(start, stop):
        if s.toks[i].is_punct(")"):
            depth -= 1
        if depth == 0:
            found.append(i)
        if s.toks[i].is_punct("("):
            depth += 1
    return found


def _text(s, start, stop):
    return s.line.text[s.toks[start].col:s.toks[stop - 1].end] if stop > start else ""


def _end_of_condition(s):
    """Where the condition being read ends: before a closing bracket, a comma, a colon or the end."""
    depth, i = 0, s.i
    while s.toks[i].kind != "END":
        if s.toks[i].is_punct("("):
            depth += 1
        elif s.toks[i].is_punct(")"):
            depth -= 1
            if depth < 0:
                break
        elif depth == 0 and s.toks[i].is_punct(",", ":"):
            break
        i += 1
    return i


def _two_ways(s, at, filter_word, whole, split):
    s.fail(f'This "{s.toks[at].text}" can be read two ways: as part of "{filter_word}", or as joining another condition to '
           "the whole.", s.toks[at], teach="and_or",
           hint=f"  (1) {whole}\n  (2) {split}\nWrite the one you mean.")


def refuse_a_doubtful_join(c, s, start, group, word, none):
    """After "there is a | no <group>" was read: refuses an "or" or "and" that may belong to its filter or not."""
    stop = s.i
    filters = [i for i in _top(s, group, stop) if s.toks[i].is_word("where", "whose", "that")]
    if not filters:
        return
    at = filters[-1]
    if not s.toks[at].is_word("where"):
        if s.at_word("or") and not s.at_words("or", "else") and not s.peek(1).is_word("there", "whose"):
            _refuse_after_whose(c, s, start, filters)
        return
    if s.toks[at + 1].is_word("each"):
        return
    joins = [i for i in _top(s, at + 1, stop) if _joins_conditions(s, at, i)]
    for i, end in zip(joins, joins[1:] + [stop]):
        if (none or s.toks[i].is_word("or")) and not _speaks_of_it(s, i + 1, end, word):
            _two_ways(s, i, "where", f"{_text(s, start, at)} where ({_text(s, at + 1, stop)})",
                      f"({_text(s, start, i)}) {s.toks[i].text} {_text(s, i + 1, stop)}")


def _refuse_after_whose(c, s, start, filters):
    stop, at = s.i, filters[-1]
    other = _text(s, stop + 1, _end_of_condition(s))
    if len(filters) > 1 or not s.toks[at].is_word("whose"):
        whole = f"{_text(s, start, filters[0])} where (... or {other})"
    elif any(b.focus for b in c.scope.visible().values()):
        whole = f"{_text(s, start, at)} where each {_free(c, WORDS_FOR_ONE)}'s {_text(s, at + 1, stop)} or {other}"
    else:
        whole = f"{_text(s, start, at)} where (its {_text(s, at + 1, stop)} or {other})"
    _two_ways(s, stop, s.toks[at].text, whole, f"({_text(s, start, stop)}) or {other}")


def _joins_conditions(s, at, i):
    """Whether the "and" or "or" at i stands between two whole conditions, not inside a value or a range."""
    if not s.toks[i].is_word("and", "or"):
        return False
    k = i - 1
    while k > at and not s.toks[k].is_word("and", "or"):
        if s.toks[k].is_word("between"):
            return False
        k -= 1
    k = i + 1
    while s.toks[k].kind != "END" and not s.toks[k].is_word("and", "or"):
        if s.toks[k].is_word("is", "are", "has", "contains", "does", "starts", "ends", "comes") or s.toks[k].kind == "OP":
            return True
        k += 1
    return False


def _speaks_of_it(s, start, stop, word):
    return any(s.toks[k].is_word(*PRONOUNS) for k in range(start, stop)) or bool(_phrases(s, start, stop + 1, word))


def refuse_a_doubtful_pronoun(c, s, start, kind, name):
    """After the comparison of a "whose" was read: refuses "its" when it could be the thing tried or the one in view."""
    outer = [b for b in c.scope.visible().values() if b.focus]
    if len(outer) != 1:
        return
    K, seen = c.kinds[kind], outer[0].name
    for i in range(start, s.i):
        if not s.toks[i].is_word("its", "their"):
            continue
        after = " ".join(t.low for t in s.toks[i + 1:i + 9] if t.kind == "WORD") + " "
        owned = max((prop for prop in (*K.fields, *K.props) if after.startswith(prop + " ")), key=len, default=name)
        if owned == name:
            continue
        one, compared = _free(c, WORDS_FOR_ONE), _text(s, start, i)
        rest = _text(s, i + 1, s.i)
        s.fail(f'"{s.toks[i].text}" can be read two ways here: of each {K.word} tried, or of the {seen} already in view.',
               s.toks[i], teach="pronoun",
               hint=f"  (1) where each {one}'s {name} {compared} the {one}'s {rest}\n"
                    f"  (2) whose {name} {compared} the {seen}'s {rest}\nWrite the one you mean.")


def refuse_every_not(s, q, is_at):
    """After "every <thing> is not <so>" was read: it could mean none of them, or not all of them."""
    if q != "every" or not (s.toks[is_at].is_word("is", "are") and s.toks[is_at + 1].is_word("not")):
        return
    every = start = next(i for i in range(is_at, -1, -1) if s.toks[i].is_word("every"))
    if every and s.toks[every - 1].is_word("of"):
        start = next(i for i in range(every, -1, -1) if s.toks[i].is_word("the"))
    before, after = s.line.text[s.toks[start].col:s.toks[every].col], _text(s, every + 1, is_at + 1)
    rest = _text(s, is_at + 2, s.i)
    s.fail(f'"Every ... {s.toks[is_at].text} not" can be read two ways: none of them, or not all of them.', s.toks[is_at + 1],
           teach="and_or", hint=f"  (1) none: {before}no {after} {rest}\n"
                                f"  (2) not all: not {before}every {after} {rest}\nWrite the one you mean.")


def refuse_a_plain_value_beside(c, s, tok, meant):
    """"it" beside one thing in view and a role or a loop's item that is a text, a number or another plain value."""
    if not tok.is_word("it", "they", "them") or c.filtering:
        return
    beside = [b for b in c.scope.visible().values() if b.plain]
    if not beside or _only_of_a_thing(c, s, meant) or _only_fits(c, tok, meant, beside):
        return
    names = [meant.name] + [b.name for b in beside]
    readings = "\n".join(f"  ({k}) the {name}" for k, name in enumerate(names, 1))
    s.fail(f'"{tok.text}" can be read {len(names) if len(names) > 2 else "two"} ways here:', tok, teach="pronoun",
           hint=f'{readings}\nSay which one, such as "the {meant.name}".')


def _only_of_a_thing(c, s, meant):
    """Does "is [not] <adjective>" follow, with an adjective of the thing in view?"""
    if not s.peek().is_word("is", "are"):
        return False
    said = s.peek(2 if s.peek(1).is_word("not") else 1)
    kind = c.kinds.get(meant.type)
    return kind is not None and said.kind == "WORD" and said.low in kind.adjectives


def _only_fits(c, tok, meant, beside):
    """Is this the role of a verb that takes the thing in view and none of the plain values?"""
    if c.role_begun is None or c.role_begun[0] is not tok:
        return False
    want = c.role_begun[1]
    return c.fits(meant.type, want) and not any(c.fits(b.type, want) for b in beside)
