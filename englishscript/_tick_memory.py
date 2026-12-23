from dataclasses import dataclass

from .lexer import EnglishError
from .prover import SConst, SField, SUnknown, SVar, detailed
from .runtime import Thing


@dataclass(frozen=True)
class Snapshot:
    values: dict
    named: dict
    fields: dict


def capture(env):
    values = {}
    current = env
    while current is not None:
        for slot, value in current.vars.items():
            if slot not in values:
                values[slot] = value
        current = current.parent
    world = env.world
    fields = {}
    for group in world.things.values():
        for thing in group:
            if not thing.removed and id(thing) not in fields:
                fields[id(thing)] = dict(thing.fields)
    return Snapshot(values, dict(world.named), fields)


def _read(snapshot, symbol):
    if isinstance(symbol, SVar):
        if symbol.slot not in snapshot.values:
            raise EnglishError('That value did not exist at the start of this tick.', stage='run',
                               recoverable=True, teach='unknown')
        return snapshot.values[symbol.slot]
    if isinstance(symbol, SConst):
        if symbol.value not in snapshot.named:
            raise EnglishError('That thing did not exist at the start of this tick.', stage='run',
                               recoverable=True, teach='unknown')
        return snapshot.named[symbol.value]
    if isinstance(symbol, SField):
        thing = _read(snapshot, symbol.target)
        if not isinstance(thing, Thing) or id(thing) not in snapshot.fields:
            raise EnglishError('That thing did not exist at the start of this tick.', stage='run',
                               recoverable=True, teach='unknown')
        return snapshot.fields[id(thing)][symbol.prop]
    raise EnglishError('That value cannot be read from the start of a tick.', stage='run', teach='unknown')


def ahead(s):
    if not s.at_words('the', 'value', 'of'):
        return False
    suffix = ('at', 'the', 'start', 'of', 'this', 'tick')
    for index in range(4, len(s.toks) - s.i):
        if all(s.peek(index + offset).is_word(word) for offset, word in enumerate(suffix)):
            return True
        token = s.peek(index)
        if token.kind in ('END', 'PUNCT') or token.is_word('is', 'and', 'or'):
            return False
    return False


def primary(compiler, s):
    from .compiler import Expr, is_opt

    start = s.peek().col
    for _ in range(3):
        s.next()
    context = getattr(compiler, '_tick_context', None)
    if context is None:
        s.fail('A value at the start of this tick can be read only inside an Every block.', teach='time')
    value = compiler.primary(s)
    for word in ('at', 'the', 'start', 'of', 'this', 'tick'):
        s.expect_word(word, teach='time')
    compiler.need(s, value)
    if is_opt(value.declared):
        s.fail_span('A value at the start of this tick must have a non-optional type.', value.span, teach='time')
    def supported(symbol):
        if isinstance(symbol, SVar):
            return symbol.slot in context['slots']
        if isinstance(symbol, SConst):
            return symbol.type_ in compiler.kinds and not compiler.kinds[symbol.type_].is_record
        if isinstance(symbol, SField):
            owner_type = getattr(symbol.target, 'type_', None)
            return (owner_type in compiler.kinds and symbol.prop in compiler.kinds[owner_type].fields
                    and supported(symbol.target))
        return False
    if not supported(value.sym) or compiler.base_prim(value.type) not in (
            'number', 'money', 'percent', 'text', 'time', 'date', 'yes or no'):
        s.fail_span('Read a scalar variable or stored thing property that existed before this Every block.',
                    value.span, teach='time')
    key, symbol = context['key'], value.sym
    context['used'] = True
    result = Expr(value.type, lambda env: _read(env.get(key), symbol))
    compiler.propagate_privacy(result, value)
    result.sym = detailed(SUnknown(value.type, 'a value at the start of this tick'),
                          exact=('tick_start', (key, symbol)))
    return compiler.stamp(s, result, start)
