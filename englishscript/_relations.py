"""Relations between things, worked out from stored facts: "A clinician (a) reports to a clinician (b) when: ..."."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from . import _marks
from .lexer import EnglishError
from .prover import SCmp, SConst, SField, SNoop, SVar
from .runtime import ANSWERS

SEARCH = "\0search"
PAIR_LIMIT = 100_000
NOT_RELATIONS = {
    "is", "are", "was", "has", "have", "had", "also", "starts", "ends", "comes", "contains", "matches", "does",
    "stays", "stayed", "remains", "may", "means", "owes", "believes", "and", "or", "when", "where", "of",
}


@dataclass(eq=False)
class Relation:
    phrase: tuple
    left: str
    right: str
    names: tuple
    line: object
    test: object = None
    uses: list = field(default_factory=list)  # [(Relation, is it used in a way that needs a settled answer?)]
    component: frozenset = frozenset()
    own_lasting: bool = True
    lasting: bool = False
    protected: bool = False
    protected_from: object = None
    summary: object = field(default_factory=_marks.Summary)
    global_deps: frozenset = frozenset()
    call_deps: frozenset = frozenset()
    field_deps: frozenset = frozenset()

    @property
    def key(self):
        return f"\0relation:{id(self)}"

    @property
    def text(self):
        return " ".join(self.phrase)


@dataclass
class Role:
    name: str
    type: str


class Search:
    """The pairs one question needs, each worked out again only when a pair it relied on turns out true."""

    def __init__(self, relation, settled):
        self.relation = relation
        self.settled = settled
        self.answers = {}
        self.waiting = {}
        self.queue = deque()
        self.current = None

    def ask(self, pair):
        if pair in self.settled:
            return self.settled[pair]
        if pair not in self.answers:
            if len(self.answers) >= PAIR_LIMIT:
                raise EnglishError(f'"{self.relation.text}" needs more than {PAIR_LIMIT:,} pairs to be worked out.',
                                   stage="run", recoverable=True, teach="relation")
            self.answers[pair] = False
            self.queue.append(pair)
        if not self.answers[pair] and self.current is not None:
            self.waiting.setdefault(pair, {})[self.current] = True
        return self.answers[pair]

    def run(self, env, pair):
        self.ask(pair)
        while self.queue:
            self.current = self.queue.popleft()
            relation, left, right = self.current
            if not self.answers[self.current] and relation.test(env, left, right, self):
                self.answers[self.current] = True
                self.queue.extend(self.waiting.pop(self.current, ()))
        self.settled.update(self.answers)
        return self.answers[pair]


def holds(env, relation, left, right):
    world = env.world
    settled = world.indexes.setdefault(ANSWERS, {}) if relation.lasting else {}
    pair = (relation, left, right)
    if pair in settled:
        return settled[pair]
    if any(search.relation in relation.component for search in world.searches):
        raise EnglishError(f'Working out "{relation.text}" needs its own answer first.', stage="run",
                           recoverable=True, teach="relation")
    search = Search(relation, settled)
    world.searches.append(search)
    try:
        return search.run(world.globals, pair)
    finally:
        world.searches.pop()


def definition_ahead(c, s):
    return _header(c, s.line) is not None


def _header(c, line):
    """(left words, left brackets, phrase, right words, right brackets, where "when" is), as positions."""
    toks = line.tokens
    if len(toks) < 7 or not toks[0].is_word("a", "an"):
        return None
    left = _side(c, line, 0)
    if left is None:
        return None
    at = left[2]
    start = at
    while toks[at].kind == "WORD" and not toks[at].is_word("a", "an", "when"):
        at += 1
    phrase = tuple(token.low for token in toks[start:at])
    if not phrase or phrase[0] in NOT_RELATIONS or phrase[:2] == ("can", "be") or not toks[at].is_word("a", "an"):
        return None
    right = _side(c, line, at, until="when")
    if right is None or not toks[right[2]].is_word("when"):
        return None
    return left, phrase, right, right[2]


def _side(c, line, at, until=None):
    """(the words after "a", the words in brackets or None, the place after them)"""
    toks = line.tokens
    first = at + 1
    end = first
    while toks[end].kind == "WORD" and (until is None or toks[end].low != until):
        end += 1
    if toks[end].is_punct("(") and end > first and not any(t.is_word("a", "an", "when") for t in toks[first:end]):
        close = end + 1
        while toks[close].kind == "WORD":
            close += 1
        if not toks[close].is_punct(")") or close == end + 1:
            return None
        return (first, end), (end + 1, close), close + 1
    if until is None:
        from .compiler import Sentence

        noun = c.match_noun(Sentence(line), offset=first, singular_only=True)
        if noun is None:
            return None
        end = first + noun[1]
    return ((first, end), None, end) if end > first else None


def _role(c, s, side):
    """"a clinician (a)", "a junior (clinician)" or "a clinician": the name it goes by, and its type."""
    from .compiler import Sentence

    (first, end), inside, _ = side
    words = " ".join(token.low for token in s.toks[first:end])
    kind = c.kind_word(words)
    if inside is None:
        if kind is None:
            s.fail(f'I don\'t know the kind "{words}".', s.toks[first], hint=c.kinds_hint(), teach="unknown_kind")
        return Role(words, kind)
    within = " ".join(token.low for token in s.toks[inside[0]:inside[1]])
    if kind is not None and inside[1] - inside[0] == 1 and c.kind_word(within) is None and within not in c.choice_sets \
            and within not in ("text", "number", "money", "percent", "date", "time"):
        if within != "a":
            c.check_new_name(s, s.toks[inside[0]:inside[1]], "a name")
        return Role(within, kind)
    c.check_new_name(s, s.toks[first:end], "a name")
    reader = Sentence(s.line)
    reader.i = inside[0]
    return Role(words, c.bracket_type(reader))


def _declare(c, line, strict):
    from .compiler import Sentence

    known = c.relation_lines.get(id(line))
    if known is not None:
        return known
    header = _header(c, line)
    s = Sentence(line)
    try:
        left, right = _role(c, s, header[0]), _role(c, s, header[2])
        relation = _new(c, s, header, left, right)
    except EnglishError:
        if strict:
            raise
        return None
    c.relation_lines[id(line)] = relation
    return relation


def _new(c, s, header, left, right):
    phrase, first = header[1], s.toks[header[0][2]]
    if left.type not in c.kinds or c.kinds[left.type].is_record:
        s.fail(f'"{" ".join(phrase)}" starts from a thing, and {left.name} is {c.describe(left.type)}.', first,
               teach="relation")
    if right.type.endswith("?") or not c.is_hashable(right.type):
        s.fail(f'"{" ".join(phrase)}" cannot end with {c.describe(right.type)}.', s.toks[header[2][0][0]],
               hint="Use a thing, or a plain value such as text or a number.", teach="relation")
    if left.name == right.name:
        s.fail(f'Both sides are called "{left.name}", so "the {left.name}" would be ambiguous.', first,
               hint=f'Give each its own name: "a first one ({left.name})" and "a second one ({left.name})".',
               teach="ambiguous_name")
    for other in c.relations.get(phrase, ()):
        if c.is_subkind(left.type, other.left) or c.is_subkind(other.left, left.type):
            s.fail(f'"{" ".join(phrase)}" is already described on line {other.line.number}.', first,
                   hint='Put every way it can hold in one description, joined with "or".', teach="relation")
    relation = Relation(phrase, left.type, right.type, (left, right), s.line)
    c.relations.setdefault(phrase, []).append(relation)
    return relation


def define(c, s):
    from .compiler import Binding, Env, Scope, Sentence

    relation = _declare(c, s.line, True)
    for line in c.analogy_unit_lines[c.unit]:
        if line.number > s.line.number and _header(c, line) is not None:
            _declare(c, line, False)
    s.i = _header(c, s.line)[3] + 1
    slots = tuple(f"\0related_{c.uid()}" for _ in relation.names)
    scope = Scope(c.globals)
    for role, slot in zip(relation.names, slots):
        binding = scope.names[role.name] = Binding(role.name, role.type, focus=False, slot=slot)
        if c.type_contains_protected(role.type):
            binding.protected = True
            binding.protected_from = c._protected_reason_for_type(role.type)
    ways, log = [], len(c.timing.log)
    saved, c.scope = c.scope, scope
    try:
        with c.fresh(), c.flow.aside() as read:
            if s.line.terminator == ":":
                c.end(s)
                if not s.line.children:
                    s.fail("Write each way the relation can hold on its own line below.", teach="empty_block")
                for index, child in enumerate(s.line.children):
                    line = Sentence(child)
                    c.needs_block(line, False)
                    if index:
                        line.expect_word("or", hint="Begin every line after the first with \"or\".", teach="relation")
                    ways.append(_way(c, line, relation))
                    c.end(line)
            else:
                ways.append(_way(c, s, relation))
                while s.at_word("or") or s.peek().is_punct(",") and s.peek(1).is_word("or"):
                    s.eat_punct(",")
                    s.next()
                    ways.append(_way(c, s, relation))
                c.end(s)
    finally:
        c.scope = saved

    def test(env, left, right, search):
        inner = Env(env)
        inner.vars[slots[0]], inner.vars[slots[1]], inner.vars[SEARCH] = left, right, search
        return not getattr(left, "removed", False) and not getattr(right, "removed", False) \
            and any(way(inner) for way in ways)

    relation.test = test
    relation.summary.marks = read.marks
    c.dependencies.defined(relation.summary, relation.text, read, s.line)
    relation.summary.said = (c.timing.log[log:], f'whether "{relation.text}" holds, on line {s.line.number}')
    relation.own_lasting = _reads_only_stored_facts(c, s.line)
    _settle_order(c, s)

    def step(_env):
        return None

    step.sym = SNoop()
    return step


def _way(c, s, relation):
    """One way a relation can hold: conditions joined with "and", perhaps about some other thing."""
    from .compiler import Binding, Env, Scope

    outer, present, slot, kind = c.scope, c.present, None, None
    if s.at_words("there", "is") and s.peek(2).is_word("a", "an"):
        side = _side(c, s.line, s.i + 2, until="where")
        if side is not None and s.toks[side[2]].is_word("where"):
            role = _role(c, s, side)
            kind = role.type
            if kind not in c.kinds or c.kinds[kind].is_record:
                s.fail(f'"There is" looks through the things of a kind, and {role.name} is {c.describe(kind)}.',
                       s.toks[side[0][0]], teach="relation")
            if outer.find(role.name) is not None:
                s.fail(f'"{role.name}" already means something here.', s.toks[side[0][0]],
                       hint="Give this one its own name.", teach="taken")
            slot = f"\0related_{c.uid()}"
            c.scope = Scope(outer)
            c.scope.names[role.name] = Binding(role.name, kind, focus=False, slot=slot)
            s.i = side[2] + 1
    parts = []
    try:
        while True:
            condition = _part(c, s, relation)
            parts.append(condition)
            c.present = c.present | condition.nt
            if not s.eat_word("and"):
                break
    finally:
        c.scope, c.present = outer, present
    if slot is None:
        fns = [part.fn for part in parts]
        return lambda env: all(fn(env) for fn in fns)
    source = next((found for part in parts if (found := _source(part, slot)) is not None), None)
    fns = [part.fn for part in parts]

    def way(env):
        if source is not None:
            thing = source(env)
            things = () if thing is None or not env.world.is_kind(thing, kind) else (thing,)
        else:
            things = env.world.things.get(kind, ())
        for thing in list(things):
            if not thing.removed:
                inner = Env(env)
                inner.vars[slot] = thing
                if all(fn(inner) for fn in fns):
                    return True
        return False

    return way


def _source(part, slot):
    """In "a's supervisor is m", what gives m straight away."""
    if part.equal is None or not isinstance(part.sym, SCmp) or part.sym.op != "==":
        return None
    for value, other in (part.equal, part.equal[::-1]):
        target = other.sym.target if isinstance(other.sym, SField) else None
        if isinstance(value.sym, SVar) and value.sym.slot == slot and isinstance(target, SVar) and target.slot != slot:
            return other.fn
    return None


def _part(c, s, relation):
    start = len(c.relation_uses)
    first = s.peek()
    condition = c.cond_atom(s)
    used, c.relation_uses[start:] = c.relation_uses[start:], []
    if condition.integrity == "opinion":
        s.fail_span("A relation is worked out from stored facts, so it cannot depend on a judgment.",
                    (first.col, s.toks[s.i - 1].end), teach="relation")
    if condition.protected and not relation.protected:
        relation.protected, relation.protected_from = True, condition.protected_from
    relation.global_deps |= condition.global_deps
    relation.call_deps |= condition.call_deps
    relation.field_deps |= condition.field_deps
    direct = next((use for use in used if use.condition is condition and not use.negative), None)
    relation.uses.extend((use.relation, use is not direct) for use in used)
    if direct is not None:
        for value in direct.values:
            if not isinstance(value.sym, (SVar, SConst, SField)):
                s.fail_span(f'Inside a relation, "{direct.relation.text}" takes a name or a stored property, not a value '
                            "worked out on the spot.", value.span, teach="relation")
        left, right = (value.fn for value in direct.values)
        condition.fn = lambda env: env.get(SEARCH).ask((direct.relation, left(env), right(env)))
    return condition


def _reads_only_stored_facts(c, line):
    """May an answer be kept until something in the world changes?"""
    words = {token.low for child in (line, *line.children) for token in child.tokens if token.kind == "WORD"}
    if words & {"today", "tomorrow", "yesterday", "now", "random", "chance"}:
        return False
    for kind in c.kinds.values():
        if words & {word for name in kind.props for word in name.split()}:
            return False
        if any(name in words and not (adjective.stored or adjective.local) for name, adjective in kind.adjectives.items()):
            return False
    if any(word in words for name in c.workouts for word in name.split()):
        return False
    return not any(word in words for name, binding in c.globals.names.items() if not binding.fixed
                   for word in binding.name.split())


def _settle_order(c, s):
    """Which relations depend on each other, refusing any that would need its own settled answer."""
    relations = [relation for group in c.relations.values() for relation in group]
    reached = {}
    for relation in relations:
        seen, left = set(), [relation]
        while left:
            for used, _ in left.pop().uses:
                if used not in seen:
                    seen.add(used)
                    left.append(used)
        reached[relation] = seen
    for relation in relations:
        relation.component = frozenset({relation} | {other for other in reached[relation] if relation in reached[other]})
        relation.lasting = all(other.own_lasting for other in {relation} | reached[relation])
    for relation in relations:
        for used, settled in relation.uses:
            if settled and used in relation.component:
                if used is relation:
                    message = f'"{relation.text}" depends on its own opposite, so it has no single settled answer.'
                else:
                    message = (f'"{relation.text}" and "{used.text}" depend on each other\'s opposite, so there is no '
                               "single settled answer.")
                raise EnglishError(message, relation.line if relation.test else s.line, stage="compile",
                                   hint='A relation may depend on itself only directly, not through "not", "does not", '
                                        '"no" or a count.', teach="relation")


@dataclass(eq=False)
class Use:
    relation: Relation
    values: tuple
    negative: bool
    condition: object


def _opposites(phrase):
    first, rest = phrase[0], phrase[1:]
    if first == "can":
        return [("cannot", *rest), ("can", "not", *rest)]
    if first.endswith("ies"):
        plain = first[:-3] + "y"
    elif first.endswith(("sses", "xes", "zes", "ches", "shes")):
        plain = first[:-2]
    elif first.endswith("s"):
        plain = first[:-1]
    else:
        return []
    return [("does", "not", plain, *rest)]


def _match(c, s):
    found = None
    for phrase in c.relations:
        for words, negative in [(phrase, False), *((words, True) for words in _opposites(phrase))]:
            if s.at_words(*words) and (found is None or len(words) > len(found[1])):
                found = phrase, words, negative
    return found


def condition(c, s, left):
    """"Maya reports to Lin" and "Maya does not report to Lin", once Maya has been read."""
    from .compiler import Expr, base

    found = _match(c, s)
    if found is None:
        return None
    phrase, words, negative = found
    c.need(s, left)
    relation = next((r for r in c.relations[phrase] if c.is_subkind(base(left.type), r.left)), None)
    if relation is None:
        kinds = " or ".join(dict.fromkeys(c.describe(r.left) for r in c.relations[phrase]))
        s.fail_span(f'"{" ".join(phrase)}" is said of {kinds}, and {left.text} is {c.describe(left.type)}.', left.span,
                    teach="relation")
    for _ in words:
        s.next()
    right = c.expr(s)
    c.need(s, right)
    if not c.is_subkind(right.type, relation.right) and right.type != c.base_prim(relation.right):
        s.fail_span(f'"{relation.text}" needs {c.describe(relation.right)} here, and {right.text} is '
                    f"{c.describe(right.type)}.", right.span, teach="relation")
    right, _ = c.wrap_for_refinement(s, right, relation.right, s.line)
    lf, rf = left.fn, right.fn
    out = Expr("truth", lambda env: holds(env, relation, lf(env), rf(env)) != negative)
    c.propagate_privacy(out, left, right)
    if relation.protected:
        out.protected, out.protected_from = True, relation.protected_from
    for name in ("role_deps", "global_deps", "source_deps", "call_deps", "field_deps"):
        setattr(out, name, getattr(left, name) | getattr(right, name))
    out.global_deps |= {relation.key}
    out.sym = c.dependencies.made_of("truth", "whether a relation holds is searched for at run time", left, right)
    c.note_use(relation)
    c.affects(None, ("field", relation.left, "*", None))
    c.relation_uses.append(Use(relation, (left, right), negative, out))
    return out


def settle_privacy(c, tainted, callable_taint):
    """Mark the relations that private data decides, whichever order they were described in."""
    changed = False
    for relation in (each for group in c.relations.values() for each in group):
        if relation.key in tainted:
            continue
        why = (relation.protected_from or "a private value") if relation.protected else None
        why = why or next((tainted[name] for name in c.program_order(relation.global_deps) if name in tainted), None)
        why = why or next((said for call in c.program_order(relation.call_deps)
                           if (said := callable_taint(call)) is not None), None)
        if why is not None:
            tainted[relation.key] = why
            changed = True
    return changed


def letter_ahead(c, s):
    """Is "a" the name of a thing here, and not an article?"""
    if c.scope.find("a") is None:
        return False
    after = s.peek(1)
    if after.kind != "WORD" or after.is_word("is", "and", "or", "has"):
        return True
    ahead = type(s)(s.line)
    ahead.i = s.i + 1
    return _match(c, ahead) is not None
