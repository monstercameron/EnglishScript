from __future__ import annotations

from .prover import SIsOrdered, SOrdered


def read_keys(compiler, s, item, reverse):
    keys = []
    while True:
        name, type_, getter, is_text, prop = compiler.read_order_key(s, item)
        if any(name == key[0] for key in keys):
            s.fail(f'Order by "{name}" only once.', teach="compare_kinds")
        direction = s.eat_word("ascending", "descending")
        if keys and direction is None:
            s.fail('After each additional property write "ascending" or "descending".', teach="compare_kinds")
        if reverse and direction is not None:
            s.fail('Use either "reverse order" or an explicit direction, not both.', teach="compare_kinds")
        keys.append((name, type_, getter, is_text, prop, direction.is_word("descending") if direction else reverse))
        if direction is None or not s.eat_word("then"):
            return keys
        reverse = False


def _comparable(value, is_text):
    return (1, "") if value is None else (0, value.casefold() if is_text else value)


def key_reader(keys):
    return lambda env, thing: [_comparable(getter(env, thing), is_text) for _, _, getter, is_text, _, _ in keys]


def sorter(keys, by_age):
    """Puts things in the order of these keys. `by_age` puts equal things in the order they were made."""
    read = key_reader(keys)

    def ordered(env, things):
        entries = [(thing, read(env, thing)) for thing in things]
        if by_age:
            entries.sort(key=lambda entry: entry[0].serial)
        for index in reversed(range(len(keys))):
            entries.sort(key=lambda entry: entry[1][index], reverse=keys[index][5])
        return tuple(thing for thing, _ in entries)
    return ordered


def in_order(rows, descending):
    for before, after in zip(rows, rows[1:]):
        for first, second, down in zip(before, after, descending):
            if first != second:
                if (first > second) != down:
                    return False
                break
    return True


def symbolic_keys(compiler, item, keys):
    fields = compiler.kinds[item].fields
    return tuple((name, descending, name in fields) for name, _, _, _, _, descending in keys)


def condition(compiler, s, left):
    from .compiler import Expr, is_set, item_type

    s.next()
    reverse = bool(s.eat_word("reverse"))
    s.expect_word("order")
    if is_set(left.type):
        s.fail_span("A set has no first or last item, so it can't be in order.", left.span, teach="list")
    item, items = item_type(left.type), left.fn
    if s.eat_word("of"):
        if item not in compiler.kinds:
            s.fail_span(f'"In order of" needs a list of things, not {compiler.describe(left.type)}.', left.span, teach="list")
        keys = read_keys(compiler, s, item, reverse)
        read, descending = key_reader(keys), [key[5] for key in keys]
        compared = symbolic_keys(compiler, item, keys)
    else:
        compiler.need_orderable(s, left, item)
        is_text = compiler.base_prim(item) == "text"
        read, descending = lambda env, value: [_comparable(value, is_text)], [reverse]
        compared, keys = ((None, reverse, True),), ()
    out = Expr("truth", lambda env: in_order([read(env, value) for value in items(env)], descending))
    compiler.propagate_privacy(out, left)
    if keys:
        compiler.trace_order_keys(out, compiler.kinds[item], keys)
    if left.sym is not None:
        out.sym = SIsOrdered(left.sym, compared)
    return out


def symbolic(source, type_, keys):
    return SOrdered(source, type_, keys) if source is not None else None
