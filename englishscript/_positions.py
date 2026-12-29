"""Items of a list by their position, conditions on every position, and their proofs."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from fractions import Fraction
import math

from .lexer import EnglishError
from .solver import LinTerm


MAX_WRITTEN_POSITIONS = 64
MAX_KNOWN_ITEMS = 8


@dataclass(frozen=True)
class SItemAt:
    target: object
    index: object
    item_type: str
    line: object = None

    def parts(self):
        return self.target, self.index

    def map(self, change):
        return replace(self, target=change(self.target), index=change(self.index))


@dataclass(frozen=True)
class SPositions:
    quant: str
    low: object
    low_included: bool
    high: object
    high_included: bool
    var_slot: str
    label: str
    body: object
    line: object = None

    def parts(self):
        return self.low, self.high, self.body

    def map(self, change):
        return replace(self, low=change(self.low), high=change(self.high), body=change(self.body))


@dataclass(frozen=True)
class SIsPermutation:
    left: object
    right: object

    def parts(self):
        return self.left, self.right

    def map(self, change):
        return SIsPermutation(change(self.left), change(self.right))


POSITION_NODES = (SItemAt, SPositions, SIsPermutation)


@dataclass(frozen=True)
class PositionRule:
    """A condition known to hold at every position of a range, with where it reads each list."""
    fact: object
    low: LinTerm
    high: LinTerm
    offsets: tuple
    answer: object


def index_ahead(s, expr):
    return (s.line.math_symbols and s.peek().is_punct("[") and expr.span is not None
            and expr.span[1] == s.peek().col)


def parse_index(compiler, s, items):
    from .compiler import Expr, is_list, item_type

    if not is_list(items.type):
        s.fail_span(f"Only a list has numbered items, but {items.text} is {compiler.describe(items.type)}.",
                    items.span, teach="list")
    s.expect_punct("[")
    number = compiler.expr(s)
    compiler.need(s, number)
    if compiler.base_prim(number.type) != "number":
        s.fail_span(f"An item is found by its number, but {number.text} is {compiler.describe(number.type)}.",
                    number.span, teach="list")
    s.expect_punct("]")
    line, read_items, read_number = s.line, items.fn, number.fn
    said = compiler.may_be_said(line, items, number)

    def item(env):
        values, place = read_items(env), read_number(env)
        if place.denominator != 1 or not 1 <= place <= len(values):
            error = EnglishError(f"There is no item {place} in a list of {len(values)}.", line, stage="run",
                                 recoverable=True, teach="missing_item")
            error.as_written = said()
            raise error
        return values[int(place) - 1]

    out = Expr(item_type(items.type), item)
    compiler.propagate_privacy(out, items, number)
    if items.sym is not None and number.sym is not None:
        out.sym = SItemAt(items.sym, number.sym, out.type, line)
    return out


def eat_range_start(s):
    """Whether "from a to b" or "in [a, b)" comes next, rather than a collection; "in" is read."""
    if s.at_word("from"):
        return True
    if not s.line.math_symbols or not s.at_word("in") or not s.peek(1).is_punct("[", "("):
        return False
    depth = 0
    for offset in range(1, len(s.toks) - s.i):
        token = s.peek(offset)
        depth += token.is_punct("[", "(") - token.is_punct("]", ")")
        if depth == 1 and token.is_punct(","):
            s.next()
            return True
        if depth == 0:
            return False
    return False


def parse_range(compiler, s, quant, name, slot):
    from .compiler import Binding, Env, Expr, Scope

    def end():
        value = compiler.expr(s)
        compiler.need(s, value)
        if compiler.base_prim(value.type) != "number":
            s.fail_span(f"Positions run between two numbers, but {value.text} is {compiler.describe(value.type)}.",
                        value.span, teach="list")
        return value

    if s.eat_word("from"):
        low, low_included = end(), True
        s.expect_word("to")
        high, high_included = end(), True
    else:
        low_included = s.next().text == "["
        low = end()
        s.expect_punct(",")
        high = end()
        if not s.peek().is_punct("]", ")"):
            s.fail('A range ends with "]" or ")".', s.peek(), teach="list")
        high_included = s.next().text == "]"
    s.expect_punct(",")
    outer = compiler.scope
    compiler.scope = Scope(outer)
    compiler.scope.names[name.low] = Binding(name.low, "number", slot=slot)
    try:
        body = compiler.condition(s)
    finally:
        compiler.scope = outer
    read_low, read_high, test = low.fn, high.fn, body.fn

    def check(env):
        first, last = whole_ends(read_low(env), low_included, read_high(env), high_included)
        for place in range(first, last + 1):
            inner = Env(env)
            inner.vars[slot] = Fraction(place)
            if test(inner) == (quant != "every"):
                return quant == "some"
        return quant != "some"

    out = Expr("truth", check)
    compiler.propagate_privacy(out, low, high, body)
    if all(part.sym is not None for part in (low, high, body)):
        out.sym = SPositions(quant, low.sym, low_included, high.sym, high_included, slot, name.text, body.sym, s.line)
    return out


def whole_ends(low, low_included, high, high_included):
    first = math.ceil(low) if low_included else math.floor(low) + 1
    last = math.floor(high) if high_included else math.ceil(high) - 1
    return first, last


def permutation_ahead(s, left):
    from .compiler import is_list

    return is_list(left.type) and s.at_words("a", "permutation", "of")


def parse_permutation(compiler, s, left):
    from .compiler import Expr, is_list, item_type

    for _ in range(3):
        s.next()
    right = compiler.expr(s)
    compiler.need(s, left)
    compiler.need(s, right)
    if not is_list(right.type) or item_type(right.type) != item_type(left.type):
        s.fail_span(f"A permutation compares two lists of the same kind of value, but {left.text} is "
                    f"{compiler.describe(left.type)} and {right.text} is {compiler.describe(right.type)}.",
                    right.span, teach="compare_kinds")
    read_left, read_right = left.fn, right.fn
    out = Expr("truth", lambda env: same_items(read_left(env), read_right(env)))
    compiler.propagate_privacy(out, left, right)
    if left.sym is not None and right.sym is not None:
        out.sym = SIsPermutation(left.sym, right.sym)
    return out


def same_items(left, right):
    if len(left) != len(right):
        return False
    try:
        return Counter(left) == Counter(right)
    except TypeError:
        rest = list(right)
        for item in left:
            if item not in rest:
                return False
            rest.remove(item)
        return True


def _cannot_tell(reason, line=None):
    from .prover import _CantTell

    return _CantTell(reason, line)


def _where(state, left, op, right):
    branch = state.copy()
    branch.add_lin(left, op, right)
    return [branch] if branch.can_hold() else []


def _list_and_position(verifier, expr, state, answer_val):
    for first, items in verifier._eval_expr_branches(expr.target, state, answer_val):
        if not (isinstance(items, tuple) and items[0] == "coll" and items[1] in first.colls):
            raise _cannot_tell("I can't follow that list", expr.line)
        for second, place in verifier._eval_expr_branches(expr.index, first, answer_val):
            if place[0] != "rat" or not verifier._is_whole_term(second, place[1]):
                raise _cannot_tell("the position may not be a whole number", expr.line)
            yield second, items[1], place[1]


def eval_item(verifier, expr, state, answer_val=None):
    """The item at a position that is shown to be in the list."""
    out = []
    for branch, cid, place in _list_and_position(verifier, expr, state, answer_val):
        if (_where(branch, place, "<", LinTerm.num(1)) or _where(branch, place, ">", branch.colls[cid].len_term)):
            raise _cannot_tell("there may be no item at that position", expr.line)
        out.extend(_value_at(verifier, branch, cid, place, expr.item_type))
        if len(out) > verifier.path_budget:
            raise _cannot_tell("following the items of the list takes too many cases", expr.line)
    return out


def _known(value):
    if isinstance(value, tuple) and value[0] == "unknown":
        raise _cannot_tell(value[1])
    return value


def _value_at(verifier, state, cid, place, item_type):
    origin = state.list_origins.get(cid)
    if origin is not None and origin[0] == "written":
        return [(branch, _known(value)) for position, value in enumerate(origin[1], 1)
                for branch in _where(state, place, "==", LinTerm.num(position))]
    if origin is not None and origin[0] == "added":
        _, before, value = origin
        length = state.colls[before].len_term
        earlier = [pair for branch in _where(state, place, "<=", length)
                   for pair in _value_at(verifier, branch, before, place, item_type)]
        return earlier + [(branch, _known(value)) for branch in _where(state, place, ">", length)]
    if origin is not None and origin[0] == "set":
        _, before, changed, value = origin
        kept = [pair for op in ("<", ">") for branch in _where(state, place, op, changed)
                for pair in _value_at(verifier, branch, before, place, item_type)]
        return kept + [(branch, _known(value)) for branch in _where(state, place, "==", changed)]
    known = state.list_items.get(cid, ())
    if len(known) > MAX_KNOWN_ITEMS:
        raise _cannot_tell("the proof looks at too many positions of one list")
    out, others = [], [state]
    for position, value in known:
        out.extend((branch, value) for other in others for branch in _where(other, place, "==", position))
        others = [branch for other in others for op in ("<", ">") for branch in _where(other, place, op, position)]
    for other in others:
        out.extend(_new_item(verifier, other, cid, place, item_type))
    return out


def _new_item(verifier, state, cid, place, item_type):
    info = state.colls[cid]
    peers = [peer for peer in info.permutation_group if peer != cid]
    value = verifier._unknown_item(state, item_type)
    if (info.known_in or info.known_out or info.exact_members
            or any(peer in state.list_items or peer in state.list_origins for peer in peers)):
        state.approx_used = True
    states = verifier._assume_item_facts([state], info.item_facts, value)
    for branch in states:
        _keep_order(branch, info, cid, place, value)
        branch.list_items[cid] = (*branch.list_items.get(cid, ()), (place, value))
    states = [branch for branch in states if branch.can_hold()]
    if not verifier.placing_items:
        verifier.placing_items = True
        try:
            states = [after for branch in states for after in _use_rules(verifier, branch, cid, place)]
        finally:
            verifier.placing_items = False
    return [(branch, value) for branch in states]


def _keep_order(state, info, cid, place, value):
    if not info.order:
        return
    name, reverse, _ = info.order[0]
    if name is not None or value[0] != "rat":
        state.approx_used = True
        return
    for position, other in state.list_items.get(cid, ()):
        later = not _where(state, place, "<", position)
        state.add_lin(value[1], ">=" if later != reverse else "<=", other[1])


def _use_rules(verifier, state, cid, place):
    states = [state]
    for rule in state.position_rules:
        for read, offset in rule.offsets:
            if read == cid:
                states = [after for branch in states
                          for after in _use_rule(verifier, branch, rule, place - LinTerm.num(offset))]
    return states


def _use_rule(verifier, state, rule, position):
    outside = [*_where(state, position, "<", rule.low), *_where(state, position, ">", rule.high)]
    inside = [branch for lower in _where(state, position, ">=", rule.low)
              for branch in _where(lower, position, "<=", rule.high)]
    bindings = dict(rule.fact.bindings) | {rule.fact.slot: ("rat", position)}
    return outside + [after for branch in inside
                      for after in verifier._split_with_bindings(rule.fact.cond, branch, bindings, rule.answer)]


def _ends(verifier, cond, state, answer_val):
    for first, low in verifier._eval_expr_branches(cond.low, state, answer_val):
        for second, high in verifier._eval_expr_branches(cond.high, first, answer_val):
            if low[0] != "rat" or high[0] != "rat":
                raise _cannot_tell("I can't follow where the positions start and end", cond.line)
            yield second, _whole_end(verifier, second, low[1], cond.low_included, 1), \
                _whole_end(verifier, second, high[1], cond.high_included, -1)


def _whole_end(verifier, state, term, included, inward):
    if term.is_const():
        nearest = math.ceil(term.const) if inward == 1 else math.floor(term.const)
        return LinTerm.num(nearest + (0 if included or nearest != term.const else inward))
    if not verifier._is_whole_term(state, term):
        raise _cannot_tell("the positions may not start and end at whole numbers")
    return term if included else term + LinTerm.num(inward)


def split_positions(verifier, cond, truth, state, answer_val=None):
    from .prover import SNot

    if cond.quant == "no":
        cond = replace(cond, quant="every", body=SNot(cond.body))
    out = []
    for branch, low, high in _ends(verifier, cond, state, answer_val):
        if (cond.quant == "every") == truth:
            body = cond.body if truth else SNot(cond.body)
            out.extend(_assume_everywhere(verifier, cond, body, low, high, branch, answer_val))
        else:
            out.extend(_find_position(verifier, cond, low, high, branch, answer_val))
    return verifier._dedup_states(out)


def _find_position(verifier, cond, low, high, state, answer_val):
    from .prover import _MISSING

    branch = state.copy()
    place = LinTerm.var(branch.fresh_var("rat", "number", cond.label, source="var", whole=True))
    branch.add_lin(place, ">=", low)
    branch.add_lin(place, "<=", high)
    if not branch.can_hold():
        return []
    saved = branch.env.get(cond.var_slot, _MISSING)
    branch.env[cond.var_slot] = ("rat", place)
    out = verifier._split_cond(cond.body, cond.quant == "some", branch, answer_val)
    for found in out:
        found.quantifier_witnesses[cond.var_slot] = ("rat", place)
        if saved is _MISSING:
            found.env.pop(cond.var_slot, None)
        else:
            found.env[cond.var_slot] = saved
    return out


def _assume_everywhere(verifier, cond, body, low, high, state, answer_val):
    if low.is_const() and high.is_const() and high.const - low.const < MAX_WRITTEN_POSITIONS:
        states = [state]
        for position in range(int(low.const), int(high.const) + 1):
            bindings = {cond.var_slot: ("rat", LinTerm.num(position))}
            states = verifier._dedup_states([after for branch in states for after in
                                             verifier._split_with_bindings(body, branch, bindings, answer_val)])
            if len(states) > verifier.path_budget:
                raise _cannot_tell("checking every position takes too many cases", cond.line)
        return states
    branch = state.copy()
    branch.approx_used = True
    fact = verifier._item_fact(branch, cond.var_slot, body)
    if fact.reads_fields or fact.reads_world:
        return [branch]
    rule = PositionRule(fact, low, high, _offsets(verifier, body, cond.var_slot, branch, answer_val), answer_val)
    branch.position_rules = (*branch.position_rules, rule)
    states = [branch]
    for read, offset in rule.offsets:
        for place, _ in branch.list_items.get(read, ()):
            states = [after for each in states for after in _use_rule(verifier, each, rule, place - LinTerm.num(offset))]
    return states


def _offsets(verifier, body, slot, state, answer_val):
    from .prover import SBin, SConst, SVar, _CantTell, _sym_nodes

    found = []
    for node in _sym_nodes(body):
        if not isinstance(node, SItemAt):
            continue
        index, offset = node.index, 0
        if isinstance(index, SBin) and index.op in ("+", "-") and isinstance(index.right, SConst):
            index, offset = index.left, index.right.value if index.op == "+" else -index.right.value
        if not (isinstance(index, SVar) and index.slot == slot):
            continue
        try:
            items = verifier._eval_one_val(node.target, state.copy(), answer_val)
        except _CantTell:
            continue
        if isinstance(items, tuple) and items[0] == "coll" and (items[1], offset) not in found:
            found.append((items[1], offset))
    return tuple(found)


def split_permutation(verifier, cond, truth, state, answer_val=None):
    out = []
    for first, left in verifier._eval_expr_branches(cond.left, state, answer_val):
        for branch, right in verifier._eval_expr_branches(cond.right, first, answer_val):
            if not all(isinstance(value, tuple) and value[0] == "coll" and value[1] in branch.colls
                       for value in (left, right)):
                raise _cannot_tell("I can't follow both lists")
            answer = _is_permutation(verifier, branch, left[1], right[1])
            if answer is None and truth:
                known = branch.copy()
                known.approx_used = True
                known.add_lin(known.colls[left[1]].len_term, "==", known.colls[right[1]].len_term)
                if known.can_hold():
                    out.append(known)
            elif answer is None:
                raise _cannot_tell("I can't tell whether the two lists hold the same items")
            elif answer == truth:
                out.append(branch)
    return out


def _is_permutation(verifier, state, left, right):
    first, second = state.colls[left], state.colls[right]
    if left == right or right in first.permutation_group:
        return True
    if not _where(state, first.len_term, "==", second.len_term):
        return False
    one, other = state.list_origins.get(left), state.list_origins.get(right)
    if one and other and one[0] == other[0] == "added" and verifier._provably_eq_vals(state, one[2], other[2]):
        return _is_permutation(verifier, state, one[1], other[1])
    if all(info.exact_members and info.len_term.is_const() and info.len_term.const == len(info.known_in)
           for info in (first, second)):
        rest = list(second.known_in)
        for value in first.known_in:
            match = next((n for n, item in enumerate(rest) if verifier._provably_eq_vals(state, value, item)), None)
            if match is None:
                certain = all(verifier._provably_neq_vals(state, value, item) for item in rest)
                return False if certain else None
            rest.pop(match)
        return True
    return None
