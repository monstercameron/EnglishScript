"""Values kept in step by a formula that can also be worked backwards.

A link says that one property or variable is an exact affine formula of others.
Every change compiled after it writes the whole linked group at once, so the
group agrees after each change, and the prover sees the same writes the program
makes."""

import re
from dataclasses import dataclass
from fractions import Fraction

from .lexer import EnglishError
from .prover import SAssign, SBin, SConst, SField, SNeg, SPaired, SUnknown, SVar

EXACT = 'Use only addition, subtraction, multiplication by a constant, or division by a nonzero constant.'
MOVE = 'Move the two-way sentence above every verb and reaction that changes these values.'


class Unlinkable(Exception):
    """Why a formula can't be kept in both directions."""

    def __str__(self):
        return _said(super().__str__())


def _said(text):
    return re.sub(r'\x00\d+', '', text)


def _variables(compiler):
    found = {}
    for binding in list(compiler.globals.names.values()):
        seen = compiler.globals.find(binding.name)
        if seen is not None:
            found[binding.name] = seen
    return found


def _slot_of(compiler, owner, word):
    binding = compiler.globals.find(word) if owner is None and word is not None else None
    return word if binding is None else binding.slot


@dataclass(frozen=True)
class Link:
    owner: object
    name: str
    terms: tuple
    offset: Fraction
    adjust: object
    line: object


def affine(compiler, expression, place):
    """The formula as ({name: scale}, offset); `place` names the value a node reads, or gives None."""
    def walk(node):
        if isinstance(node, SVar) and node.slot in compiler.fixed_syms:
            return walk(compiler.fixed_syms[node.slot])
        if isinstance(node, SConst) and isinstance(node.value, (int, Fraction)) and not isinstance(node.value, bool):
            return {}, Fraction(node.value)
        name = place(node)
        if name is not None:
            return {name: Fraction(1)}, Fraction(0)
        if isinstance(node, SNeg):
            terms, offset = walk(node.inner)
            return {key: -scale for key, scale in terms.items()}, -offset
        if not isinstance(node, SBin):
            raise Unlinkable(EXACT)
        left, b = walk(node.left)
        right, d = walk(node.right)
        if node.op in '+-':
            sign = 1 if node.op == '+' else -1
            return _sum((left, 1), (right, sign)), b + sign * d
        if node.op == '*' and not (left and right):
            factor, terms, offset = (d, left, b) if left else (b, right, d)
            return {key: scale * factor for key, scale in terms.items()}, offset * factor
        if node.op == '/' and not right and d != 0:
            return {key: scale / d for key, scale in left.items()}, b / d
        raise Unlinkable(EXACT)

    terms, offset = walk(expression)
    return {key: scale for key, scale in terms.items() if scale}, offset


def _sum(*parts):
    total = {}
    for terms, factor in parts:
        for key, scale in terms.items():
            total[key] = total.get(key, Fraction(0)) + scale * factor
    return total


def field_place(owner):
    kind, key = owner

    def place(node):
        if isinstance(node, SField):
            target = node.target
            same = isinstance(target, SConst) and target.value == key if kind == 'thing' else (
                isinstance(target, SVar) and target.slot == key)
            if same:
                return node.prop
        return None
    return place


def variable_place(compiler):
    def place(node):
        return node.slot if isinstance(node, SVar) and node.slot in compiler.globals.names else None
    return place


def strip_suffix(sentence):
    """Take ", flowing in both directions" off a sentence: None, or (adjusted, preserved names)."""
    tokens = sentence.toks
    match = re.search(r',\s*flowing in both directions(?:,\s*adjusting (?P<adjust>.+?)'
                      r'(?:(?:,| and) preserving (?P<kept>.+?))?)?\s*\.$', sentence.line.text, re.IGNORECASE)
    if match is None:
        return None
    start = next((i for i, token in enumerate(tokens) if token.is_punct(',') and token.col >= match.start()), None)
    if start is None:
        return None
    sentence.toks = tokens[:start] + [tokens[-1]]
    return _bare(match['adjust'] or '') or None, names(match['kept'] or '')


def names(text):
    return tuple(_bare(part) for part in re.split(r',\s*(?:and\s+)?|\s+and\s+', text) if part.strip())


def _bare(text):
    text = re.sub(r"^.*(?:'s|’s)\s+", '', text.strip().lower())
    return re.sub(r'^(?:the|its)\s+', '', text)


def expand(compiler, owner, name):
    """The formula of a linked value over the values that nothing else works out."""
    link = compiler.links.get((owner, name))
    if link is None:
        return {name: Fraction(1)}, Fraction(0)
    parts, offset = [], link.offset
    for source, scale in link.terms:
        terms, shift = expand(compiler, owner, source)
        parts.append((terms, scale))
        offset += scale * shift
    return {key: scale for key, scale in _sum(*parts).items() if scale}, offset


def reads(compiler, owner, name):
    """Everything a value is worked out from, near or far."""
    found, waiting = set(), [name]
    while waiting:
        rule = compiler.links.get((owner, waiting.pop()))
        for source, _ in rule.terms if rule is not None else ():
            if source not in found:
                found.add(source)
                waiting.append(source)
    return found


def followers(compiler, owner, base):
    """The linked values that change when `base` does, each after those it is worked out from."""
    found = []

    def visit(name):
        link = compiler.links.get((owner, name))
        if link is None or name in found:
            return
        for source, _ in link.terms:
            visit(source)
        if base in expand(compiler, owner, name)[0]:
            found.append(name)

    for key, name in list(compiler.links):
        if key == owner:
            visit(name)
    return found


def members(compiler, owner):
    found = set()
    for (key, name), link in compiler.links.items():
        if key == owner:
            found |= {name, *(source for source, _ in link.terms)}
    return found


def adjusted(compiler, owner, name):
    """The value that a change to `name` is worked back to."""
    while (link := compiler.links.get((owner, name))) is not None:
        name = link.adjust
    return name


def adopt(compiler, owner, name):
    """Bring a formula written with an ordinary Keep, and those it reads, into the linked group."""
    if (owner, name) in compiler.links:
        return
    formula = compiler.keep_formulas.get((owner, name))
    found_owner = owner
    if formula is None and owner is not None and owner[0] == 'thing':
        for kind in compiler.ancestors(_thing_kind(compiler, owner[1])):
            formula = compiler.keep_formulas.get((('kind', kind), name))
            if formula is not None:
                found_owner = ('kind', kind)
                break
    if formula is None:
        if _kept_line(compiler, owner, name) is not None:
            raise Unlinkable(f'"{name}" is kept as something that can\'t be worked backwards. {EXACT}')
        return
    terms, offset, line = formula
    compiler.links[(owner, name)] = Link(owner, name, tuple(terms.items()), offset, None, line)
    if owner is not None and found_owner == owner:
        kind = owner[1] if owner[0] == 'kind' else _thing_kind(compiler, owner[1])
        settles_at_once(compiler, kind, name, owner[0] == 'kind')
    for source in terms:
        adopt(compiler, owner, source)


def settles_at_once(compiler, kind, name, every):
    """These changes no longer wait for the end of the turn, except for a thing just made."""
    key = ('field', kind, name, None)
    if key in compiler.keep_and_settled_changes:
        compiler.keep_and_settled_changes.remove(key)
    if every:
        compiler.linked_kind_fields.add((kind, name))


def _thing_kind(compiler, slot):
    return next(entry[1] for _, entry in compiler.names.every() if entry.slot == slot)


def _kept_line(compiler, owner, name):
    if owner is None:
        return None
    if owner[0] == 'thing':
        kind = _thing_kind(compiler, owner[1])
        return compiler.kept_things.get((owner[1], name)) or compiler.kinds[kind].kept.get(name)
    return compiler.kinds[owner[1]].kept.get(name)


def link(compiler, s, tok, owner, name, terms, offset, adjust=None, preserved=()):
    """Make `name` settable: a change to it is worked back to one named value."""
    before = dict(compiler.links)
    try:
        for source in terms:
            adopt(compiler, owner, source)
        if any(source == name or name in reads(compiler, owner, source) for source in terms):
            raise Unlinkable('These values are worked out from each other in a circle.')
        compiler.links[(owner, name)] = Link(owner, name, tuple(terms.items()), offset, None, s.line)
        full = expand(compiler, owner, name)[0]
        chosen = _choose(compiler, owner, name, full, adjust)
        compiler.links[(owner, name)] = Link(owner, name, tuple(terms.items()), offset, chosen, s.line)
        root = adjusted(compiler, owner, name)
        if not full.get(root):
            raise Unlinkable(f'"{chosen}" can\'t be worked back from "{name}".')
        _check_preserved(compiler, owner, name, full, root, preserved)
        _check_earlier(compiler, owner)
    except Unlinkable as error:
        compiler.links.clear()
        compiler.links.update(before)
        s.fail(str(error), tok, hint=MOVE if str(error).startswith('Line ') else None, teach='keep_form')
    if owner is not None:
        kind = owner[1] if owner[0] == 'kind' else _thing_kind(compiler, owner[1])
        settles_at_once(compiler, kind, name, owner[0] == 'kind')


def _choose(compiler, owner, name, full, adjust):
    if not full:
        raise Unlinkable('A two-way formula needs a value to work back to.')
    if adjust is None:
        if len(full) > 1:
            first, *others = full
            raise Unlinkable(f'"{name}" is worked out from {_listed(full)}, so say which one changes, for example: '
                             f'"adjusting {first} and preserving {" and ".join(others)}".')
        return next(iter(full))
    if adjust not in reads(compiler, owner, name):
        raise Unlinkable(f'"{name}" is not worked out from "{adjust}".')
    return adjust


def _check_preserved(compiler, owner, name, full, root, preserved):
    held = {key for key in full if key != root}
    for word in preserved:
        if word in held:
            held.discard(word)
            continue
        ratio = word.removesuffix(' rate')
        terms, offset = expand(compiler, owner, ratio)
        if word != ratio and (owner, ratio) in compiler.links and set(terms) == {root} and not offset:
            continue
        held_value = compiler.globals.find(word) if owner is None else None
        if held_value is not None and held_value.fixed:
            continue
        if (owner, word) in compiler.links and root in expand(compiler, owner, word)[0]:
            raise Unlinkable(f'"{word}" changes with "{root}", so it can\'t be preserved. Its rate can: '
                             f'"preserving the {word} rate".')
        raise Unlinkable(f'"{word}" is not another value that "{name}" is worked out from.')
    if held:
        raise Unlinkable(f'Say that {_listed(sorted(held))} {"is" if len(held) == 1 else "are"} preserved: '
                         f'"adjusting {root} and preserving {", ".join(sorted(held))}".')


def _listed(items):
    items = [f'"{item}"' for item in items]
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def _check_earlier(compiler, owner):
    inside = members(compiler, owner)
    for kind, name, owner_key, line in compiler.nested_writes:
        if name in inside and (kind is None if owner is None else kind is not None and _covers(
                compiler, owner, kind, owner_key) is not False):
            raise Unlinkable(f'Line {line.number} changes "{name}" inside a verb or reaction written above this sentence.')


def _covers(compiler, owner, kind, owner_key):
    """Whether a thing of `kind` reached through `owner_key` is in the group: True, False, or None for perhaps."""
    if owner[0] == 'kind':
        return True if compiler.is_subkind(kind, owner[1]) else None if compiler.is_subkind(owner[1], kind) else False
    slot = owner[1]
    if isinstance(owner_key, tuple) and len(owner_key) >= 2 and owner_key[0] == 'thing':
        return owner_key[1] == slot
    mine = _thing_kind(compiler, slot)
    return None if compiler.is_subkind(kind, mine) or compiler.is_subkind(mine, kind) else False


def group_of(compiler, target):
    """(owner, name) when a change to this target belongs to a linked group, else None."""
    if target.target[0] == 'var':
        slot = target.target[1]
        mine = compiler.scope.find(slot) is compiler.globals.names.get(slot)
        return (None, slot) if mine and slot in members(compiler, None) else None
    if target.target[0] != 'field':
        return None
    _, thing, name, K = target.target
    for owner in dict.fromkeys(key[0] for key in compiler.links if key[0] is not None):
        if name not in members(compiler, owner):
            continue
        covered = _covers(compiler, owner, K.name, thing.key)
        if covered is None:
            raise EnglishError(f'{target.text[:1].upper()}{target.text[1:]} may be kept in both directions, and this '
                               'sentence does not say which thing it changes.', compiler.line,
                               hint=f'Name the thing, or keep it for every one: "Keep each {K.word}\'s ...".',
                               teach='keep_form')
        if covered:
            node = thing.sym
            while isinstance(node, SField):
                node = node.target
            if not isinstance(node, (SConst, SVar)):
                raise EnglishError('Find the thing first with "Let ... be ...", then change it.', compiler.line,
                                   teach='keep_form')
            return owner, name
    return None


def settable(compiler, target):
    group = group_of(compiler, target)
    if group is None:
        return True
    link_ = compiler.links.get(group)
    return link_ is None or link_.adjust is not None


def _member(compiler, target, name):
    """The value `name` of the same group as `target`, as an expression that can be written."""
    if target.target[0] == 'var':
        from .compiler import Expr
        binding = compiler.globals.names[name]
        value = Expr(binding.type, lambda env: env.get(name))
        value.key, value.target = ('var', name), ('var', name)
        value.sym = SVar(name, binding.name, binding.type)
        value.protected, value.protected_from = binding.protected, binding.protected_from
        value.integrity, value.integrity_from = binding.integrity, binding.integrity_from
        value.global_deps = binding.global_deps | {name}
        value.role_deps, value.call_deps = binding.role_deps, binding.call_deps
        value.field_deps, value.source_deps = binding.field_deps, binding.source_deps | {binding.name}
        value.text = f'the {binding.name}'
    else:
        thing = target.target[1]
        value = compiler.member_expr(thing, name)
        value.text = f"{thing.text}'s {name}"
    value.span = target.span
    return value


def _constant(target, value, type_):
    from .compiler import Expr
    out = Expr(type_, lambda env: value, literal=True)
    out.sym, out.span, out.text = SConst(value, type_), target.span, str(value)
    return out


def _calculated(compiler, s, target, start, terms, offset, factor=Fraction(1)):
    """factor * (start + the scaled terms + offset), as an expression of the target's type."""
    total = start
    plain = compiler.base_prim(target.declared)

    def combine(op, left, right):
        result = compiler.arith(s, op, left, right)
        result.span, result.text = target.span, target.text
        return result

    for name, scale in terms:
        piece = _member(compiler, target, name)
        if abs(scale) != 1:
            piece = combine('*', _constant(target, abs(scale), 'number'), piece)
        if total is None:
            total = piece if scale > 0 else combine('*', _constant(target, Fraction(-1), 'number'), piece)
        else:
            total = combine('+' if scale > 0 else '-', total, piece)
    if offset or total is None:
        amount = _constant(target, abs(offset), plain)
        total = amount if total is None else combine('+' if offset > 0 else '-', total, amount)
    return combine('/', total, _constant(target, factor, 'number')) if factor != 1 else total


def change(compiler, s, target, new, value, group, expr_text):
    """A change to one linked value, with the rest of its group."""
    owner, name = group
    compiler.assignment_fit(s, target, new, value)
    base = adjusted(compiler, owner, name)
    following = followers(compiler, owner, base)
    compiler.pairing = True
    try:
        if base == name:
            steps = [compiler.finish_assignment(s, target, new, value, expr_text=expr_text)]
        else:
            compiler.adding = False
            terms, offset = expand(compiler, owner, name)
            others = [(key, -scale) for key, scale in terms.items() if key != base]
            source = _member(compiler, target, base)
            back = _calculated(compiler, s, target, new, others, -offset, terms[base])
            steps = [compiler.finish_assignment(s, source, back, back, expr_text=expr_text)]
        steps += _worked_out(compiler, s, target, owner, following)
    finally:
        compiler.pairing = False
    return _together(compiler, target, steps, (base, *following))


def _worked_out(compiler, s, target, owner, linked_names):
    steps = []
    for name in linked_names:
        rule = compiler.links[(owner, name)]
        written = _member(compiler, target, name)
        formula = _calculated(compiler, s, written, None, rule.terms, rule.offset)
        steps.append(compiler.finish_assignment(s, written, formula, formula))
    return steps


def _together(compiler, target, steps, changed):
    if target.target[0] == 'field':
        thing_of, K, line = target.target[1].fn, target.target[3], compiler.line

        def step(env):
            _write_fields(env, thing_of(env), K, changed, steps, line)
        step.focus = thing_of
    else:
        def step(env):
            before = [env.get(name) for name in changed]
            try:
                for each in steps:
                    each(env)
            except EnglishError:
                for name, old in zip(changed, before):
                    env.set(name, old)
                raise
    step.sym = SPaired(tuple(each.sym for each in steps))
    return compiler.changing(step)


def _write_fields(env, thing, K, changed, steps, line=None):
    world = env.world
    before = [(name, thing.fields[name]) for name in changed]
    world.pairing = True
    try:
        for step in steps:
            step(env)
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise EnglishError(f'That would break a rule: "{rule.text}"', stage='run', recoverable=True,
                                   hint=f"({thing.name}'s {_joined(changed)} change together.)", teach='rule_broken')
        world.pairing = False
        if world.formal_assumptions:
            world.check_formal_assumptions(line)
    except EnglishError:
        for name, old in reversed(before):
            new = thing.fields[name]
            if new != old:
                world.check_and_update_unique(thing, name, new, old)
                thing.fields[name] = old
                if world.indexes:
                    world.changed_field(thing, name, new)
        raise
    finally:
        world.pairing = False
    world.remember(thing)


def _joined(items):
    items = list(items)
    return items[0] if len(items) == 1 else ', '.join(items[:-1]) + ' and ' + items[-1]


def symbolic_start(compiler, owner, line):
    """What the prover learns when a two-way sentence takes effect: each named thing now agrees."""
    rules = _agreeing(compiler, owner)
    if owner is None:
        return SPaired(tuple(_formula_sym(compiler, owner, None, name, line) for name in rules))
    every = owner[0] == 'kind'
    steps = []
    for name in rules:
        if every:
            type_ = compiler.kinds[owner[1]].fields[name]
            steps.append(SAssign('field', SUnknown(owner[1], 'this sentence covers every one'), name,
                                 SUnknown(type_, 'a kept value may change it'), line,
                                 thing_kind=owner[1], val_type=type_))
        for _, entry in compiler.names.every():
            if compiler.is_subkind(entry[1], owner[1]) if every else entry.slot == owner[1]:
                steps.append(_formula_sym(compiler, owner, SConst(entry.slot, entry[1]), name, line))
    return SPaired(tuple(steps))


def _agreeing(compiler, owner):
    """Every linked name of the group, each after those it is worked out from."""
    found = []
    for base in sorted(members(compiler, owner)):
        found += [name for name in followers(compiler, owner, base) if name not in found]
    return sorted(found, key=lambda name: len(reads(compiler, owner, name)))


def _formula_sym(compiler, owner, thing, name, line):
    rule = compiler.links[(owner, name)]
    if thing is None:
        types = {key: compiler.globals.names[key].type for key in (name, *(source for source, _ in rule.terms))}
    else:
        fields = compiler.kinds[thing.type_].fields
        types = {key: fields[key] for key in (name, *(source for source, _ in rule.terms))}
    plain = compiler.base_prim(types[name])
    total = SConst(rule.offset, plain)
    for source, scale in rule.terms:
        value = SVar(source, source, types[source]) if thing is None else SField(thing, source, types[source])
        total = SBin('+', total, SBin('*', SConst(scale, 'number'), value, plain), plain)
    if thing is None:
        return SAssign('var', name, None, total, line, val_type=types[name], expr_text=line.text.strip())
    return SAssign('field', thing, name, total, line, thing_kind=thing.type_, val_type=types[name],
                   expr_text=line.text.strip())


def linked(compiler, owner, name):
    """Whether `name` already belongs to a linked group that covers some of the same things."""
    for other in {key[0] for key in compiler.links}:
        if name not in members(compiler, other):
            continue
        if other is None or owner is None:
            if other is owner:
                return True
            continue
        kind = owner[1] if owner[0] == 'kind' else _thing_kind(compiler, owner[1])
        if _covers(compiler, other, kind, owner if owner[0] == 'thing' else None) is not False:
            return True
    return False


def write_ahead(compiler, s):
    """Is this "Keep <variable> as ...", or "Keep the <kind>'s ... as ..."?"""
    after = 1 + bool(s.peek(1).is_word('the'))
    variable = compiler.match_words(s, _variables(compiler), after)
    if variable and s.peek(after + variable[1]).is_word('as'):
        return 'variable'
    noun = compiler.match_noun(s, offset=after, singular_only=True) if after == 2 else None
    if noun is not None and s.peek(after + noun[1]).kind == 'POS' and any(token.is_word('as') for token in s.toks):
        return 'kind'
    return None


def keep_variable(compiler, s):
    """Keep <variable> as <formula>[, flowing in both directions ...]."""
    both = strip_suffix(s)
    s.next()
    s.eat_word('the')
    tok = s.peek()
    variables = _variables(compiler)
    name, count = compiler.match_words(s, variables)
    for _ in range(count):
        s.next()
    s.expect_word('as', teach='keep_form')
    binding = variables[name]
    slot = binding.slot
    if not binding.let:
        s.fail(f'"{binding.name}" never changes, so it can\'t be kept in step.', tok, teach='keep_form')
    if (None, slot) in compiler.links:
        s.fail(f'"{binding.name}" is already kept (line {compiler.links[(None, slot)].line.number}).', tok, teach='kept')
    with compiler.fresh():
        value = compiler.whole_value(s, binding.type)
        compiler.end(s)
    if not compiler.fits(value.type, binding.type):
        s.fail_span(f'"{binding.name}" is {compiler.describe(binding.type)}, but {value.text} is '
                    f'{compiler.describe(value.type)}.', value.span, teach='fit')
    try:
        terms, offset = affine(compiler, value.sym, variable_place(compiler))
    except Unlinkable as error:
        s.fail_span(str(error), value.span, teach='keep_form')
    if both is not None:
        adjusted, preserved = both
        link(compiler, s, tok, None, slot, terms, offset, _slot_of(compiler, None, adjusted),
             tuple(_slot_of(compiler, None, word) for word in preserved))
    else:
        follow(compiler, s, tok, None, slot, terms, offset)
    return start(compiler, s, None, slot, tok)


def follow(compiler, s, tok, owner, name, terms, offset):
    """Work `name` out again after every change to what it reads; it can't be set itself."""
    if any(source == name or name in reads(compiler, owner, source) for source in terms):
        s.fail('These values are worked out from each other in a circle.', tok, teach='keep_form')
    compiler.links[(owner, name)] = Link(owner, name, tuple(terms.items()), offset, None, s.line)
    try:
        _check_earlier(compiler, owner)
    except Unlinkable as error:
        del compiler.links[(owner, name)]
        s.fail(str(error), tok, hint=MOVE, teach='keep_form')


def start(compiler, s, owner, name, tok):
    """The step that makes the whole group agree when its sentence is reached."""
    from .compiler import Expr
    if owner is not None and owner[0] == 'kind':
        def step(env):
            env.world.changed = True
        step.sym = symbolic_start(compiler, owner, s.line)
        return step
    if owner is None:
        target = Expr(compiler.globals.names[name].type, None)
        target.target = ('var', name)
    else:
        slot, kind = owner[1], _thing_kind(compiler, owner[1])
        thing = Expr(kind, lambda env: env.world.named[slot])
        thing.key, thing.sym = ('thing', slot), SConst(slot, kind)
        thing.text = next(entry[0] for _, entry in compiler.names.every() if entry.slot == slot)
        target = Expr(compiler.kinds[kind].fields[name], None)
        target.target = ('field', thing, name, compiler.kinds[kind])
    target.span = (tok.col, tok.end)
    names_ = _agreeing(compiler, owner)
    compiler.pairing = True
    try:
        steps = _worked_out(compiler, s, target, owner, names_)
    finally:
        compiler.pairing = False
    return _together(compiler, target, steps, names_)


def change_ahead(s):
    return bool(re.match(r'when\b.+\bis changed:$', s.line.text.strip(), re.IGNORECASE))


def define_change(compiler, s):
    """When <kept value> is changed: Adjust <value it is worked out from>, preserving <the others>."""
    s.next()
    tok = s.peek()
    owner, name = _place(compiler, s)
    for word in ('is', 'changed'):
        s.expect_word(word, hint='For example: "When the invoice\'s total is changed:".', teach='keep_form')
    compiler.end(s)
    children = s.line.children
    if len(children) != 1 or not children[0].tokens[0].is_word('adjust'):
        s.fail('Under this sentence comes one sentence that starts with "Adjust".', tok,
               hint='For example: "Adjust the invoice\'s subtotal, preserving the tax rate."', teach='keep_form')
    child = type(s)(children[0])
    child.next()
    child_tok = child.peek()
    other, adjust = _place(compiler, child, owner)
    if other != owner:
        child.fail('Adjust a value of the same thing.', child_tok, teach='keep_form')
    preserved = re.search(r',\s*preserving (.+?)\.$', children[0].text.strip(), re.IGNORECASE)
    if preserved is None:
        compiler.end(child)
    earlier = compiler.links.get((owner, name))
    if earlier is not None and earlier.adjust is not None:
        s.fail(_said(f'"{name}" already flows in both directions (line {earlier.line.number}).'), tok, teach='kept')
    try:
        adopt(compiler, owner, name)
    except Unlinkable as error:
        s.fail(str(error), tok, teach='keep_form')
    rule = compiler.links.get((owner, name))
    if rule is None:
        s.fail(_said(f'Say first how "{name}" is worked out, with "Keep ... as ...".'), tok, teach='keep_form')
    link(compiler, s, tok, owner, name, dict(rule.terms), rule.offset, adjust,
         tuple(_slot_of(compiler, owner, word) for word in names(preserved[1])) if preserved else ())
    return start(compiler, s, owner, name, tok)


def _place(compiler, s, subject=None):
    """(owner, name) for a variable, <Thing>'s <property> or the <kind>'s <property>."""
    usage = 'Name a number that is kept, such as "the invoice\'s total".'
    if subject is not None and s.eat_word('its'):
        owner = subject
    else:
        thing = compiler.match_words(s, compiler.names)
        if thing and s.peek(thing[1]).kind == 'POS':
            owner = ('thing', compiler.names[thing[0]].slot)
            for _ in range(thing[1] + 1):
                s.next()
        else:
            s.eat_word('the', 'a', 'an', 'each')
            variables = _variables(compiler)
            variable = compiler.match_words(s, variables)
            if variable and s.peek(variable[1]).kind != 'POS':
                for _ in range(variable[1]):
                    s.next()
                return None, variables[variable[0]].slot
            noun = compiler.match_noun(s, singular_only=True)
            if noun is None or s.peek(noun[1]).kind != 'POS':
                s.fail(usage, s.peek(), teach='keep_form')
            for _ in range(noun[1] + 1):
                s.next()
            owner = ('kind', noun[2])
    kind = owner[1] if owner[0] == 'kind' else _thing_kind(compiler, owner[1])
    member = compiler.match_member(s, kind)
    if not member:
        compiler.no_member(s, kind)
    for _ in range(member[1]):
        s.next()
    return owner, member[0]


def law_results(verifier):
    """Prove for every two-way sentence that setting a value and reading it back agree."""
    from .prover import PathState, ProofResult, SCmp
    compiler, results = verifier.compiler, []
    for (owner, name), rule in compiler.links.items():
        if rule.adjust is None:
            continue
        terms, offset = expand(compiler, owner, name)
        root = adjusted(compiler, owner, name)
        state = PathState()
        for key in (*terms, '\0set'):
            state.env[key] = verifier._make_unknown_for_type(state, 'number', key.strip('\0'), source='var')
        others = [(key, scale) for key, scale in terms.items() if key != root]

        def total(parts, shift, start_=None):
            out = start_ if start_ is not None else SConst(Fraction(0), 'number')
            for key, scale in parts:
                value = SVar(key, key, 'number') if isinstance(key, str) else key
                out = SBin('+', out, SBin('*', SConst(scale, 'number'), value, 'number'), 'number')
            return SBin('+', out, SConst(shift, 'number'), 'number')

        def back(value):
            return SBin('/', total([(key, -scale) for key, scale in others], -offset, value),
                        SConst(terms[root], 'number'), 'number')

        wanted = SVar('\0set', 'the new value', 'number')
        laws = (SCmp('==', back(total(terms.items(), offset)), SVar(root, root, 'number')),
                SCmp('==', total([(back(wanted), terms[root]), *others], offset), wanted))
        proved = all(not verifier._split_cond(law, False, state.copy()) for law in laws)
        results.append(ProofResult('holds' if proved else 'unknown', rule.line,
                                   'holds' if proved else "I can't prove that this can be read back."))
    return results
