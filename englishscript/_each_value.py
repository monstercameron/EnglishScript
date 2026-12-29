from __future__ import annotations

from dataclasses import replace
from fractions import Fraction


PICKS = ("largest", "smallest", "average", "median")
CLAIMED = ("set", "list", "total", "product")


def _name_end(s, start):
    """Where "in" follows the words of the item's name."""
    index = start
    while s.toks[index].kind == "WORD" and not s.toks[index].is_word("in") and index - start < 5:
        index += 1
    return index if index > start and s.toks[index].is_word("in") else None


def _header(s, start):
    depth, found = 0, []
    for index in range(start, len(s.toks) - 3):
        token = s.toks[index]
        if token.is_punct("("):
            depth += 1
        elif token.is_punct(")"):
            depth -= 1
        if depth < 0:
            break
        if depth == 0 and token.is_word("for") and s.toks[index + 1].is_word("each") and _name_end(s, index + 2):
            found.append(index)
    return found


def ahead(s):
    return s.at_word("the") and s.peek(1).is_word(*CLAIMED) and s.peek(2).is_word("of") and bool(_header(s, s.i + 3))


def pick_ahead(s):
    return s.at_word(*PICKS) and s.peek(1).is_word("of") and bool(_header(s, s.i + 2))


def _source(compiler, s):
    from .compiler import is_list, is_set
    from .prover import SThingGroup, detailed

    source = compiler.group_as_list(s)
    if source is None:
        source = compiler.primary(s)
        compiler.need(s, source)
    elif source.sym is None:
        source.sym = detailed(SThingGroup(source.type), chosen=not source.whole_kind)
    if not (is_list(source.type) or is_set(source.type)):
        s.fail_span(f"{source.text[:1].upper() + source.text[1:]} is {compiler.describe(source.type)}, "
                    "not a group of things, a list or a set.", source.span, teach="list")
    return source


def _item_scope(compiler, s, tokens, source):
    from .compiler import Scope, is_set, item_type, set_item_type

    compiler.check_new_name(s, tokens, "an item name")
    name = " ".join(token.low for token in tokens)
    if compiler.scope.find(name) is not None or name in compiler.names or name in compiler.choice_words \
            or compiler.value_named(name):
        s.fail(f'"{name}" is already in view here; choose another word after "for each".', tokens[0], teach="taken")
    type_ = set_item_type(source.type) if is_set(source.type) else item_type(source.type)
    scope = Scope(compiler.scope)
    binding = compiler.item_binding(name, source, type_, f"\0each_{compiler.uid()}", focus=False)
    scope.names[name] = binding
    return scope, binding


def _body(compiler, s, start, end):
    last = s.toks[end]
    body = type(s)(s.line, s.toks[:end] + [replace(s.toks[-1], col=last.col, span_end=None)])
    body.i = start
    value = compiler.expr(body)
    compiler.need(body, value)
    compiler.end(body)
    return value


def _result_type(compiler, s, form, body):
    from .compiler import LIST, SET, cap

    if form == "set":
        if not compiler.is_hashable(body.type):
            s.fail_span(f"A set cannot hold {compiler.describe(body.type)}.", body.span, teach="types")
        return SET + body.type
    if form == "list":
        if not compiler.can_be_listed(body.type):
            s.fail_span(f"A list cannot hold {compiler.describe(body.type)}.", body.span, teach="list")
        return LIST + body.type
    plain = compiler.base_prim(body.type)
    if form == "product" and plain not in ("number", "real"):
        s.fail_span(f"Only numbers can be multiplied together, but {body.text} is {compiler.describe(body.type)}.",
                    body.span, teach="arith")
    if plain not in ("number", "money", "percent", "real") and plain not in compiler.currencies and not compiler.is_amount(plain):
        s.fail_span(f"{cap(body.text)} is {compiler.describe(body.type)}, which can't be added up.", body.span, teach="arith")
    return plain


def _gatherer(form, type_):
    from ._real import as_real
    from .runtime import ESSet

    if form == "set":
        return ESSet
    if form == "list":
        return tuple
    start = Fraction(form == "product")
    if type_ == "real":
        start = as_real(start)

    def fold(values):
        result = start
        for value in values:
            result = result * value if form == "product" else result + value
        return result
    return fold


def primary(compiler, s):
    from .compiler import THE_ITEM, Env, Expr, facts_about
    from ._multiplicity import proves_nonempty
    from .prover import SEachValue, SFilter, SVar

    first = s.next()
    asked = s.next().low
    form = "list" if asked in PICKS else asked
    s.next()
    start = s.i
    headers = _header(s, start)
    if len(headers) > 1:
        s.fail('Put the inner "for each" and everything it belongs to in brackets.', s.toks[headers[1]], teach="list")
    s.i = _name_end(s, headers[0] + 2) + 1
    name = s.toks[headers[0] + 2:s.i - 1]
    in_a_block = 'Positions are taken in a "For each" block, such as "For each x at n in nums:".'
    place = next((token for token in name[1:] if token.is_word("at")), None)
    if place is not None:
        s.fail("A value for each item can't use the item's position.", place, hint=in_a_block, teach="working_out")
    compiler.group_keeps_where = False
    try:
        source = _source(compiler, s)
    finally:
        compiler.group_keeps_where = True
    if s.at_words("with", "their", "positions"):
        s.fail("A value for each item can't use the item's position.", s.peek(), hint=in_a_block, teach="working_out")
    kind =compiler.kind_listed_in(source)
    while compiler.that_is_ahead(s, kind):
        source = compiler.filter_that(s, source, kind)
    scope, binding = _item_scope(compiler, s, name, source)
    saved = compiler.scope, compiler.present, compiler.asking
    compiler.scope, compiler.asking = scope, False
    try:
        compiler.present = compiler.present | facts_about(source.shown, THE_ITEM, ("var", binding.slot))
        condition = compiler.condition(s) if s.eat_word("where") else None
        end = s.i
        if condition is not None:
            compiler.present = compiler.present | condition.nt
        body = _body(compiler, s, start, headers[0])
        if compiler.asking:
            s.fail_span("Working out a value for each item can't ask a model or a judge.", body.span,
                        hint='Ask inside a "For each" block and keep the answers.', teach="working_out")
    finally:
        compiler.scope, compiler.present, compiler.asking = saved
    s.i = end
    type_ = _result_type(compiler, s, form, body)
    slot, items, passes, work, gather = (
        binding.slot, source.fn, condition.fn if condition is not None else None, body.fn, _gatherer(form, type_),
    )

    def values(env):
        for item in items(env):
            inner = Env(env)
            inner.vars[slot] = item
            if passes is None or passes(inner):
                yield work(inner)

    out = Expr(type_, lambda env: gather(values(env)))
    compiler.propagate_privacy(out, source, condition, body)
    out.nonempty = condition is None and form in ("set", "list") and proves_nonempty(source)
    if source.sym is not None and body.sym is not None and (condition is None or condition.sym is not None):
        unchanged = isinstance(body.sym, SVar) and body.sym.slot == slot
        if condition is not None and unchanged and type_ == source.type:
            out.sym = SFilter(source.sym, slot, condition.sym, type_, s.line)
        else:
            out.sym = SEachValue(form, source.sym, slot, condition.sym if condition is not None else None,
                                 body.sym, type_, binding.type, s.line)
    out = compiler.stamp(s, out, first.col)
    return compiler.extreme(s, asked, out) if asked in PICKS else out
