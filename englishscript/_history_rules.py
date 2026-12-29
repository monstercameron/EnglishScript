"""Rules about what a thing was before: "may never decrease", "may never become ... before ..."."""

from __future__ import annotations

from dataclasses import dataclass

from . import _temporal
from .lexer import EnglishError
from .prover import SCmp, SField, SNoop, SVar

BEFORE = "\0before"
ORDERED = ("number", "money", "percent", "time", "date", "real")
SPENT = "\0spent"  # remembered after a restart of a private value that was not saved


@dataclass
class HistoryRule:
    text: str
    fn: object
    remember: object
    line: object
    prop: object = None
    sym: object = None
    owner_kind: object = None
    provably: bool = False
    has_private_dep: bool = False
    note: object = None  # (thing, memory, private) -> what a saved state has to add for this rule
    recall: object = None  # (world, thing, noted) -> the memory, once the saved values are back

    @property
    def props(self):
        return (self.prop,) if self.prop else ()


def _a(kind):
    from .compiler import article

    return article(kind.word)


def _may_never(s):
    words = [token.low if token.kind == "WORD" else None for token in s.toks]
    for index, word in enumerate(words):
        if word != "may":
            continue
        rest = [w for w in words[index + 1:index + 4] if w != "provably"]
        if rest[:1] == ["never"] and rest[1:2] and rest[1] in ("become", "decrease", "increase"):
            return rest[1]
    return None


def rule_ahead(s):
    return s.at_word("a", "an") and s.line.terminator == "." and _may_never(s) is not None


def once_ahead(c, s):
    if not (s.at_word("once") and s.peek(1).is_word("a", "an") and s.line.terminator == "."):
        return False
    return _may_never(s) is not None and not _names_lifecycle_states(c, s)


def _names_lifecycle_states(c, s):
    if not _temporal.once_ahead(s):
        return False
    noun = c.match_noun(s, offset=2, singular_only=True)
    if noun is None:
        return True
    kind = c.kinds[noun[2]]
    fields = {name.rstrip("?") for name in kind.fields.values()}
    states = {choice for name in fields if name in c.lifecycles
              for choice in c.choice_sets[c.lifecycles[name].choice_set].choices}
    words = [token.low if token.kind == "WORD" else token.text for token in s.toks[:-1]]
    if "," not in words or "become" not in words:
        return False
    named = " ".join(words[3 + noun[1]:words.index(",")]), " ".join(words[words.index("become") + 1:])
    return states.issuperset(named)


def define(c, s):
    s.next()
    kind = _read_kind(c, s)
    if s.at_word("may"):
        return _define_become(c, s, kind, None)
    s.next()
    return _define_change(c, s, kind, None)


def define_once(c, s):
    s.next()
    s.next()
    kind = _read_kind(c, s)
    s.expect_word("is", teach="history_rule")
    trigger = _adjective(c, s, kind)
    s.expect_punct(",")
    if s.at_word("it"):
        s.next()
        return _define_become(c, s, kind, trigger)
    if not s.eat_word("its"):
        s.expect_word("the", teach="history_rule")
        _read_kind(c, s, kind)
        s.next()
    return _define_change(c, s, kind, trigger)


def _read_kind(c, s, expected=None):
    first = s.peek()
    kind = c.read_kind(s)
    if kind.is_record:
        s.fail(f"{_a(kind).capitalize()} is an immutable record, so it has no history to keep.", first,
               teach="history_rule")
    if expected is not None and kind is not expected:
        s.fail(f'This rule is about {_a(expected)}, so say "the {expected.word}" or "its" here.', first,
               teach="history_rule")
    return kind


def _adjective(c, s, kind):
    token = s.next()
    adjective = kind.adjectives.get(token.low) if token.kind == "WORD" else None
    if adjective is None:
        c.hidden_adjective(s, token, kind)
        c.misspelt(s, token, list(kind.adjectives), "unknown_adjective")
        s.fail(f'I don\'t know what "{token.text}" means for {_a(kind)}.', token,
               hint=f'Say first: "{_a(kind).capitalize()} can be {token.text}."', teach="unknown_adjective")
    if adjective.roles or not (adjective.stored or adjective.local):
        s.fail(f'"{token.text}" depends on more than {_a(kind)} itself, so a rule cannot follow its history.',
               token, hint='Use an adjective described with "can be", or one worked out from the thing\'s own properties.',
               teach="history_rule")
    adjective.used = True
    return adjective


def _may(c, s, kind, provable):
    s.expect_word("may", teach="history_rule")
    promise = s.eat_word("provably")
    if promise is not None:
        if not provable:
            s.fail('Only a rule that a property may never decrease or increase, without "Once", can be proved ahead '
                   "of time.", promise, hint='Leave out "provably". The rule is then checked at every change.',
                   teach="promise_unknown")
        c.promise_comes_first(s, kind, promise)
    s.expect_word("never", teach="history_rule")
    return promise is not None


def _define_change(c, s, kind, trigger):
    match = c.match_member(s, kind.name)
    if not match:
        c.no_member(s, kind.name)
    prop, words = match[0], s.peek()
    if prop not in kind.fields:
        s.fail(f'A rule about history needs a stored property, and "{prop}" is worked out or fixed.',
               teach="history_rule")
    declared = kind.fields[prop]
    optional = declared.endswith("?")
    primitive = c.base_prim(declared.rstrip("?"))
    for _ in range(match[1]):
        s.next()
    if not (primitive in ORDERED or primitive in c.currencies or c.is_measure_type(primitive)):
        s.fail(f'{_a(kind).capitalize()}\'s {prop} is {c.describe(declared)}, which cannot decrease or increase.',
               words, teach="history_rule")
    provably = _may(c, s, kind, trigger is None and not optional)
    direction = s.next()
    if not direction.is_word("decrease", "increase"):
        s.fail('After "may never" comes "decrease" or "increase" here.', direction, teach="history_rule")
    c.end(s)
    falling = direction.low == "decrease"

    def holds(_world, thing, past):
        value = thing.fields[prop]
        if type(past) is str:
            return value is None
        return past is None or value is None or not (value < past if falling else value > past)

    def remember(world, thing, past):
        value = thing.fields[prop]
        if value is None or past is None and trigger is not None and not trigger.fn(world, thing):
            return past
        return value

    def note(thing, memory, private):
        if memory is None:
            return None
        if thing.fields[prop] is not None:
            return {"on": True}
        return {"spent": True} if private or type(memory) is str else {"value": memory}

    def recall(world, thing, noted):
        if noted:
            if "spent" in noted:
                return SPENT
            if "value" in noted:
                return noted["value"]
            if thing.fields[prop] is not None:
                return thing.fields[prop]
        return remember(world, thing, None)

    sym = None
    if trigger is None and not optional:
        subject = SField(SVar(kind.name, kind.word, kind.name), prop, declared)
        sym = SCmp(">=" if falling else "<=", subject, SVar(BEFORE, f"the {prop} as it was", declared))
    return _state(c, s, kind, holds, remember, prop=prop, sym=sym, provably=provably,
                  private=prop in kind.private_fields, note=note, recall=recall)


def _define_become(c, s, kind, trigger):
    _may(c, s, kind, False)
    s.expect_word("become", teach="history_rule")
    target = _adjective(c, s, kind)
    needed = None
    if trigger is None:
        s.expect_word("before", teach="history_rule")
        s.expect_word("it", teach="history_rule")
        s.expect_word("is", teach="history_rule")
        needed = _adjective(c, s, kind)
    c.end(s)
    known = trigger or needed
    if target is known:
        s.fail("The two adjectives in this rule must differ.", teach="history_rule")

    def holds(world, thing, past):
        reached, was = past or (False, False)
        if was or not target.fn(world, thing):
            return True
        return not reached if trigger is not None else reached or known.fn(world, thing)

    def remember(world, thing, past):
        return bool(past and past[0] or known.fn(world, thing)), bool(target.fn(world, thing))

    def note(thing, memory, private):
        return {"on": True} if memory and memory[0] else None

    def recall(world, thing, noted):
        reached, was = remember(world, thing, None)
        return reached or bool(noted), was

    return _state(c, s, kind, holds, remember, private=bool(target.protected or known.protected), note=note,
                  recall=recall)


def _state(c, s, kind, holds, remember, *, prop=None, sym=None, provably=False, private=False, note=None,
           recall=None):
    rule = HistoryRule(s.line.text.strip(), None, remember, s.line, prop, sym, kind.name, provably, private, note,
                       recall)
    rule.fn = lambda world, thing: holds(world, thing, world.past.get((id(rule), thing.serial)))
    kind.history_rules.append(rule)
    if provably:
        c.has_promises = c.has_provably_rules = True
        c.provably_rule_texts.add(rule.text)

    def step(env):
        world = env.world
        world.rules.setdefault(kind.name, []).append(rule)
        world.keeps_history = True
        for thing in world.things.get(kind.name, ()):
            if not thing.removed:
                if not rule.fn(world, thing):
                    raise EnglishError(f"{thing.name} already breaks this rule, so it can't be stated here.",
                                       stage="run", hint="State the rule before the thing is made.",
                                       teach="rule_broken")
                world.remember(thing)

    step.sym = SNoop()
    return step
