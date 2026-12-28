"""Limits on a kind's list property: its size, distinct items, and append-only history."""

from __future__ import annotations

import copy
from dataclasses import dataclass
from fractions import Fraction

from ._history_rules import HistoryRule
from .prover import SCmp, SCollLen, SConst, SField, SNoop, SVar


_EXAMPLE = 'For example: "A door has some visits (list of at most 3 text)."'
_COMPARISONS = ("at", "up", "between", "exactly", "fewer", "less", "more", "no")


@dataclass
class Limit:
    most: int | None = None
    distinct: bool = False
    append_only: bool = False


def _append_only(s):
    if not s.at_word("append"):
        return 0
    if s.peek(1).is_word("only") and s.peek(2).is_word("list"):
        return 2
    if s.peek(1).is_punct("-") and s.peek(2).is_word("only") and s.peek(3).is_word("list"):
        return 3
    return 0


def _limited(c, s, at=0):
    token = s.peek(at)
    return ((token.kind == "NUMBER" or token.is_word(*_COMPARISONS, "distinct", "unique"))
            and c.match_noun(s, at) is None)


def refuse_elsewhere(c, s):
    """Refuse a limit where only a plain type can stand, so that none is read past."""
    append = _append_only(s)
    collection = any(s.at_words(word, "of") for word in ("list", "lists", "set", "sets", "map", "maps"))
    here = bool(append) or _limited(c, s)
    if here or collection and _limited(c, s, 2):
        s.fail("A limit belongs to a list that is a property of a kind of thing, at the start of its brackets.",
               s.peek(0 if here else 2),
               hint=f'{_EXAMPLE}\nAnywhere else, write the plain type, such as "(list of text)".', teach="types")


def property_type(c, s, K, field, private, also):
    """The inside of a property's brackets, with any limit on its list stated as rules of the kind."""
    from .compiler import LIST, opt

    start = s.peek()
    append = _append_only(s)
    if not append and not (s.at_words("list", "of") and _limited(c, s, 2)):
        return c.bracket_type(s, also)
    if K.is_record:
        s.fail("A field of a record can't limit its list: a limit belongs to a property of a kind of thing.", start,
               hint='Write the plain type, such as "(list of text)", and check the list before making the record.',
               teach="types")
    for _ in range(append):
        s.next()
    limit = _read(c, s, bool(append))
    type_ = LIST + c.read_plural_item_type(s, "list of", also)
    key = _key(c, s, type_) if append else None
    if s.eat_punct(","):
        if not (s.eat_word("if") and s.eat_word("any")):
            s.fail('After the comma in brackets comes "if any", as in "(list of at most 3 text, if any)".',
                   teach="types")
        type_ = opt(type_)
    s.expect_punct(")")
    _state(c, s, K, field, limit, key, type_, private)
    return type_


def _read(c, s, append_only):
    limit = Limit(append_only=append_only)
    s.expect_word("list")
    s.expect_word("of")
    if s.at_words("at", "most"):
        s.next()
        s.next()
        number = s.next()
        if not number.text.isdigit():
            s.fail('After "at most" comes a whole number in digits.', number, hint=_EXAMPLE, teach="types")
        limit.most = int(number.text)
    if s.at_word("distinct") and c.match_noun(s) is None:
        s.next()
        limit.distinct = True
    if _limited(c, s):
        s.fail('A list can be limited with "at most" and a number, with "distinct", or with both in that order.',
               s.peek(), hint='For example: "(list of at most 3 distinct text)".', teach="types")
    return limit


def _key(c, s, type_):
    from .compiler import item_type

    if not (s.eat_punct(",") and s.eat_word("unique") and s.eat_word("by")):
        s.fail("An append-only list says what tells its items apart.", s.peek(),
               hint='For example: "(append-only list of entries, unique by sequence)".', teach="types")
    words = []
    while s.peek().kind == "WORD":
        words.append(s.next())
    if not words:
        s.fail('After "unique by" comes a property of the items.', s.peek(), teach="types")
    key = " ".join(word.low for word in words)
    items = c.kinds.get(item_type(type_))
    if items is None:
        s.fail(f'"unique by {key}" needs a list of things or records.', words[0], teach="types")
    c.list_keys.append((items, key, s, words[0]))
    return key


def check_keys(c):
    """Every "unique by" names a property its items have, now that all the kinds are described."""
    from .compiler import article, cap, is_opt

    for items, key, s, token in c.list_keys:
        named = cap(article(items.word))
        if key not in items.fields:
            s.fail(f'{named} has no "{key}" to be unique by.', token,
                   hint=f"{named} has: {', '.join(items.fields)}.", teach="unknown_property")
        if is_opt(items.fields[key]):
            s.fail(f"{named}'s {key} may be nothing, so it can't tell the items apart.", token, teach="types")
        if not items.is_record and key not in items.permanent_fields:
            s.fail(f"{named}'s {key} can be changed later, so it can't keep the items apart.", token,
                   hint=f'Make it permanent where {article(items.word)} is described: '
                        f'"a permanent {key} (...)".', teach="permanent")
    c.list_keys = []


def _state(c, s, K, field, limit, key, type_, private):
    from .compiler import Rule, article, cap, is_opt

    owner = f"{cap(article(K.word))}'s {field}"

    def rule(text, holds, sym=None):
        def fn(world, thing):
            items = _items(world, thing, K.name, field)
            return items is None or holds(items)
        made = Rule(fn, f"{owner} {text}.", prop=field, sym=None if is_opt(type_) else sym, owner_kind=K.name,
                    props=(field,), line=s.line, has_private_dep=private)
        made.unless_nothing = sym if is_opt(type_) else None
        made.limit = (field, f"{cap(article(K.word))}'s ", f" {text}.")
        made.reads = frozenset(((K.name, field),))
        made.reads_private = private
        K.rules.append(made)
        c.stated_limits.append((K.name, made))

    if limit.most is not None:
        most = limit.most
        subject = SField(SVar(K.name, K.word, K.name), field, type_)
        rule(f"can contain at most {most} item{'' if most == 1 else 's'}", lambda items: len(items) <= most,
             SCmp("<=", SCollLen(subject), SConst(Fraction(most), "number")))
    if limit.distinct:
        rule("must contain distinct items", _distinct)
    if key is not None:
        rule(f"must be unique by {key}", lambda items: _distinct([_value(item, key) for item in items]))
        _append(c, s, K, field, f"{owner} must keep every item it has, and takes one new item at a time.", private)


def renamed(world, kind, old, new):
    rules = world.rules.get(kind, [])
    for index, rule in enumerate(rules):
        limit = getattr(rule, "limit", None)
        if limit is not None and limit[0] == old:
            made = copy.copy(rule)
            made.limit = (new, *limit[1:])
            made.text = f"{limit[1]}{new}{limit[2]}"
            rules[index] = made


def _items(world, thing, kind, field):
    if world.live_upgrades is None:
        return thing.fields[field]
    from ._live_upgrades import read_field

    return read_field(world, thing, kind, field, for_rule=True)


def _distinct(items):
    return all(item != earlier for index, item in enumerate(items) for earlier in items[:index])


def _value(item, key):
    return item.fields[key] if isinstance(item.fields, dict) else item.field(key)


def _append(c, s, K, field, text, private):
    def remember(world, thing, past):
        return (_items(world, thing, K.name, field),)

    made = HistoryRule(text, None, remember, s.line, field, None, K.name, False, private)

    def fn(world, thing):
        past = world.past.get((id(made), thing.serial))
        before, now = (past[0] if past else None) or (), _items(world, thing, K.name, field) or ()
        return not past or now[:len(before)] == before and len(now) <= len(before) + 1

    made.fn = fn
    K.history_rules.append(made)
    K.append_only.add(field)
    c.stated_limits.append((K.name, made))


def stated(c):
    """The step that starts the rules of the limits just read, or None."""
    limits, c.stated_limits = c.stated_limits, []
    if not limits:
        return None

    def step(env):
        world = env.world
        for kind, rule in limits:
            world.rules.setdefault(kind, []).append(rule)
            if isinstance(rule, HistoryRule):
                world.keeps_history = True

    step.sym = SNoop()
    return step
