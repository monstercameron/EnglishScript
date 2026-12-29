"""A part of a group or a list: "the first 3 of all goblins", "goblins except Nib"."""

from .lexer import EnglishError


def first_items(c, s, the):
    """After "the": "first 3 of <list>" and "last 3 of <list>". None, with nothing read, if it is something else."""
    from . import _dependencies as dependencies
    from .compiler import Expr, cap, fmt, is_list, is_set
    from .prover import SUnknown
    word = s.peek()
    if not word.is_word("first", "last") or s.peek(1).is_word("of"):
        return None
    start, mark = s.i, len(c.notes)
    k = 0
    while s.peek(k).kind == "WORD" and not s.peek(k).is_word("of"):
        k += 1
    name = " ".join(s.peek(j).low for j in range(k))
    if s.peek(k).is_word("of") and (name in c.member_names or name in c.workouts):
        return None
    s.next()
    try:
        count = c.unary(s)
    except EnglishError:
        count = None
    items = None
    if count is not None and s.eat_word("of"):
        items = c.listed_value(s)
    if items is None or not is_list(items.type):
        if items is not None and is_set(items.type):
            s.fail_span(f"{cap(items.text)} is a set, and a set has no order, so it has no {word.low} ones.", items.span,
                        teach="list")
        s.i = start
        del c.notes[mark:]
        return None
    c.need(s, count)
    c.need(s, items)
    items = c.stamp(s, c.scalar_list(s, items), items.span[0])
    if s.at_word("in") and any(s.toks[k].is_word("order") for k in range(s.i, min(s.i + 3, len(s.toks)))):
        whole = s.line.text[the.col:items.span[1]]
        order = s.line.text[s.peek().col:s.toks[-1].col].strip(" :.")
        s.fail_span(f'"{whole} in ... order ..." can be read two ways: put in order before the {word.low} ones are taken, '
                    "or after.", (the.col, items.span[1]), teach="value_order",
                    hint=f"  (1) {s.line.text[the.col:items.span[0]]}({items.text} {order})\n  (2) ({whole}) {order}\n"
                         "Write the one you mean.")
    if c.base_prim(count.type) != "number":
        s.fail_span(f"I need a plain number of items, but {count.text} is {c.describe(count.type)}.", count.span,
                    teach="count")
    cf, lf, shown, from_start = count.fn, items.fn, count.text, word.is_word("first")

    def fn(env):
        n, values = cf(env), lf(env)
        if n < 0 or n.denominator != 1:
            raise EnglishError(f"I can't take the {word.low} {fmt(n, 'number')} of a list.", stage="run",
                               recoverable=True, teach="count",
                               hint=f"{cap(shown)} was {fmt(n, 'number')}, and only a whole number that is not "
                                    "negative can count items.")
        n = int(n)
        return values[:n] if from_start else values[max(0, len(values) - n):]
    out = Expr(items.type, fn)
    c.flow.may_fail()
    out.sym = dependencies.recorded(SUnknown(items.type, "part of a list is worked out at run time"), count, items)
    c.propagate_privacy(out, count, items)
    c.record_oracle_dep(count)
    return out


def refuse_from_one(c, s, word, lo, hi, seq):
    """"items 1 to 3 of" is "the first 3 of"."""
    from .compiler import swap
    text = s.line.text
    if text[lo.span[0]:lo.span[1]] != "1":
        return
    until, of = text[hi.span[0]:hi.span[1]], text[hi.span[1]:seq.span[0]]
    if not (until.isdigit() or until.startswith("(") and until.endswith(")") or hi.key is not None):
        until = f"({until})"
    said = f"the first {until}{of}{text[seq.span[0]:seq.span[1]]}"
    s.fail_span(f'"Items 1 to {text[hi.span[0]:hi.span[1]]} of" is written "the first {until} of".',
                (word.col, seq.span[1]), hint=f"Write: {said}", teach="list",
                fix=swap(s.line, word.col, seq.span[1], said))


def except_one(c, s, K, each):
    """After "goblins except": the one left out, as a condition on each."""
    from .compiler import article, base
    s.next()
    first = s.peek()
    one = c.primary(s)
    kind = base(one.type)
    if kind not in c.kinds or not (c.fits(kind, K.name) or c.fits(K.name, kind)):
        s.fail_span(f'"Except" leaves out {article(K.word)}, but {one.text} is {c.describe(one.type)}.', one.span, teach="fit",
                    hint=f'Name one, as in "{K.plural} except the {K.word}". For anything else, use "whose" or "where".')
    after = s.peek(1)
    if s.at_word("and", "or") or s.peek().is_punct(","):
        for k in range(1, 4):
            if s.toks[s.i + k - 1].kind == "END":
                break
            known = c.match_words(s, c.names, k)
            if known and base(c.names[known[0]][1]) == K.name and _ends(s, k + known[1]):
                s.fail(f'"Except" leaves out one {K.word}.', after, teach="list",
                       hint=f'For more, write "where": {K.plural} where each other is not {one.text} and the other is not '
                            f'{c.names[known[0]][0]}.')
    return c.negate(c.compare(s, "=", each, c.stamp(s, one, first.col)))


def _ends(s, k):
    token = s.peek(k)
    return token.kind == "END" or token.is_punct(":", ",", ")", ".") or token.is_word("and", "or")


def except_from(c, s, source):
    """After a list or a set: "the team except Nib", "the scores except 0"."""
    from .compiler import Expr, base, is_set, item_type, set_item_type
    from .prover import SVar
    where = s.peek()
    c.need(s, source)
    if any(t.is_word("whose", "where", "that") for t in _own_words(s, source, where)):
        s.fail('"Except" comes straight after the list, before any filter.', where, teach="list",
               hint='Such as "the team except Nib whose loot is 7".')
    if any(t.is_word("each") for t in _own_words(s, source, where)):
        s.fail('It is not clear what "except" goes with here: the list gone through, or the values taken from it.', where,
               teach="value_order", hint="Put brackets round the list it goes with, such as "
               '"the loot of each goblin in (team except Nib)" or "(the loot of each goblin in team) except 0".')
    item = set_item_type(source.type) if is_set(source.type) else item_type(source.type)
    kind = c.kinds.get(base(item))
    slot = f"\0where_{c.uid()}"
    each = Expr(item, lambda env, sl=slot: env.get(sl))
    each.key = ("var", slot)
    each.span = (where.col, where.col)
    each.text = f"the {kind.word}" if kind is not None else "the item"
    each.sym = SVar(slot, each.text, item)
    if kind is not None and not kind.is_record:
        cond = except_one(c, s, kind, each)
    else:
        s.next()
        first = s.peek()
        one = c.settled(s, c.stamp(s, c.primary(s), first.col), item)
        if base(one.type) == "nothing" or not (c.fits(one.type, item) or c.fits(item, one.type)):
            s.fail_span(f'"Except" leaves out {c.describe(base(item))}, but {one.text} is {c.describe(one.type)}.', one.span,
                        teach="fit", hint='For anything else, write "where", as in "the scores where each score is more than 2".')
        after = s.peek()
        if after.is_punct("+", "-", "*", "/"):
            s.fail('It is not clear where "except" ends here.', after, teach="value_order",
                   hint=f'Put brackets round the list, "(... except {one.text})", or round the value left out.')
        more = s.peek(1)
        if (s.at_word("and", "or") or after.is_punct(",")) and more.kind in ("NUMBER", "STRING", "MONEY", "PERCENT") \
                and _ends(s, 2):
            s.fail('"Except" leaves out one value.', after, teach="list",
                   hint=f'For more, write "where": where each one is not {one.text} and the one is not {more.text}.')
        cond = c.negate(c.compare(s, "=", each, one))
    return c.keep_where(s, source, cond, slot)


def _own_words(s, source, end):
    """The words of this value that stand outside brackets."""
    depth = 0
    for token in s.toks:
        if token.col >= end.col:
            return
        if source.span is None or token.col < source.span[0]:
            continue
        depth += token.is_punct("(") - token.is_punct(")")
        if depth == 0:
            yield token


def refuse_where_not(c, s, source, item, start):
    """"goblins where it is not Nib" is "goblins except Nib", and so for a list."""
    from .compiler import base, swap
    end, i = s.i, start + 1
    toks = s.toks
    kind = c.kinds.get(base(item))
    if toks[i].is_word("each"):
        i += 2
    elif toks[i].is_word("it"):
        i += 1
    elif kind is not None and toks[i].is_word("the") and toks[i + 1].is_word(kind.word):
        i += 2
    else:
        return
    if i + 1 >= end or not (toks[i].is_word("is") and toks[i + 1].is_word("not")):
        return
    mark = len(c.notes)
    s.i = i + 2
    try:
        one = c.settled(s, c.primary(s), item)
        whole = s.i == end and base(one.type) != "nothing" and (c.fits(one.type, item) or c.fits(item, one.type))
    except EnglishError:
        whole = False
    finally:
        s.i = end
        del c.notes[mark:]
    if not whole:
        return
    name = s.line.text[toks[i + 2].col:toks[end - 1].end]
    before = toks[start - 1]
    nouns = () if kind is None else (kind.word.split(" ")[-1], kind.plural.split(" ")[-1])
    direct = not any(t.is_word("whose", "where", "that") for t in _own_words(s, source, toks[start]))
    said = kind.plural if before.low in nouns else source.text if direct and source.text else "the list"
    s.fail_span(f'"{s.line.text[toks[start].col:toks[end - 1].end]}" is written "except {name}".',
                (toks[start].col, toks[end - 1].end), teach="list",
                hint=f'It comes straight after the kind or the list: {said} except {name}',
                fix=swap(s.line, toks[start].col, toks[end - 1].end, f"except {name}") if direct else None)


def refuse_letters_from_one(c, s, word, lo, hi, seq):
    """"letters 1 to 3 of" is "the first 3 letters of"."""
    from .compiler import swap
    text = s.line.text
    if text[lo.span[0]:lo.span[1]] != "1":
        return
    until, of, whole = text[hi.span[0]:hi.span[1]], text[hi.span[1]:seq.span[0]], text[seq.span[0]:seq.span[1]]
    if until == "1":
        said, what = f'(letter 1{of}{whole} or else "")', "letter 1 of"
    else:
        if not (until.isdigit() or until.startswith("(") and until.endswith(")") or hi.key is not None):
            until = f"({until})"
        said, what = f"the first {until} letters{of}{whole}", f"the first {until} letters of"
    s.fail_span(f'"Letters 1 to {text[hi.span[0]:hi.span[1]]} of" is written "{what}".',
                (word.col, seq.span[1]), hint=f"Write: {said}", teach="list",
                fix=swap(s.line, word.col, seq.span[1], said))
