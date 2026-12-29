"""Transfer <amount> from <property> to <property>.

One change to two properties: what leaves one arrives at the other, or neither changes. Both owners and the
amount are worked out before anything changes, the rules are looked at once, after both changes, and the
reactions see the two together."""

import copy

from . import _lenses
from . import _locations
from . import _private_flow as private_flow
from .lexer import EnglishError, swap
from .prover import SAssign, SCmp, SConst, SFail, SField, SIf, SPaired, SSeq, SVar, detailed
from .runtime import alive, fmt

USAGE = 'For example: "Transfer 3 from Smaug\'s hoard to Nib\'s loot."'
BELOW = "The amount to transfer is below 0."
BELOW_HINT = "To move it the other way, swap the two properties."


def ahead(c, s, verbs, ambient=()):
    """Whether this is the sentence of the language, and not a verb "transfer" of the program."""
    if not s.at_words("transfer") or s.line.terminator != ".":
        return False
    own = [c.procs[words] for words, _ in verbs]
    own += [C.verbs[found[0]] for C, found in ambient]
    if not own:
        return True
    sides = _read(c, s)
    if sides is None:
        return False
    verb = next((proc for proc in own if _takes(c, proc, sides)), None)
    if verb is not None:
        s.fail(f'This could be your verb "{verb.verb}" or the sentence that moves an amount from one property to '
               "another. Rename the verb, so that the sentence reads one way.", s.toks[0],
               hint=f"The verb goes: {verb.usage()} The sentence goes: Transfer <amount> from <property> to <property>.",
               teach="ambiguous_name")
    return True


def _read(c, s):
    """The amount and the two properties, or None where the words are not that sentence."""
    trial = type(s)(s.line, s.toks)
    trial.i = s.i + 1
    notes = len(c.notes)
    try:
        with c.flow.aside():
            amount = c.expr(trial)
            if not trial.eat_word("from"):
                return None
            giving = c.primary(trial, keep=True)
            if not trial.eat_word("to"):
                return None
            taking = c.primary(trial, keep=True)
            c.end(trial)
    except EnglishError:
        return None
    finally:
        del c.notes[notes:]
    fits = all(side.target is not None and side.target[0] == "field" and c.fits(amount.type, side.declared)
               for side in (giving, taking))
    return (amount, giving, taking) if fits else None


def _takes(c, proc, sides):
    """Whether a verb of the program could be given these three values too."""
    amount, giving, taking = sides
    given = {None: amount.type, "from": giving.type, "to": taking.type}
    return any(len(shape.params) == 3 and {param.prep for param in shape.params} == set(given)
               and all(c.fits(given[param.prep], param.type) for param in shape.params)
               for shape in proc.shapes or [proc])


def _side(c, s):
    target = c.target(s)
    if target.target[0] != "field":
        s.fail_span(f'"Transfer" moves an amount from a property to a property, and {target.text} is not a property '
                    "of a thing.", target.span, teach="changeable",
                    hint='Write a "Subtract ... from ..." and an "Add ... to ..." instead.')
    if _lenses.group_of(c, target) if c.links else None:
        s.fail_span(f'{target.text[:1].upper()}{target.text[1:]} is linked to other values, so "Transfer" can\'t '
                    "change it.", target.span, hint='Change each side with "Set ... to ...".', teach="keep_form")
    c.need(s, target)
    return target


def _at_one_place(s, c, giving, taking):
    kinds = [side.target[3] for side in (giving, taking)]
    places = [_locations._kind_residence(c, K.name)[0] for K in kinds]
    if None not in places and places[0] != places[1]:
        s.fail_span(f"{kinds[0].word.capitalize()}s live on the {places[0]} and {kinds[1].word}s on the {places[1]}, "
                    "and one sentence can't change two places at once: one of them could be out of reach.",
                    taking.span, teach="changeable",
                    hint=f'Take it out in a block "On the {places[0]}:" and add it in a block "On the {places[1]}:", '
                    'and say in "If that fails because of a network outage:" what makes up for a lost answer.')


def _constant(amount):
    return amount.fn(None) if amount.literal else None


def _held(made, slot):
    """The same value, worked out once and kept under `slot` while the two properties change."""
    kept = copy.copy(made)
    kept.fn, kept.sym = (lambda env: env.vars[slot]), None if made.sym is None else SVar(slot, made.text, made.type)
    return kept


def _of_held_owner(target, slot):
    """The property `target` names, of the thing kept under `slot`."""
    _, owner, name, K = target.target
    if isinstance(owner.sym, (SConst, SVar)):
        return target, None
    kept = _held(owner, slot)
    out = copy.copy(target)
    out.target = ("field", kept, name, K)
    out.fn = lambda env: alive(env.vars[slot]).fields[name]
    if target.sym is not None and kept.sym is not None:
        out.sym = SField(kept.sym, name, target.sym.type_)
    return out, owner


def transfer(c, s):
    s.next()
    amount = c.expr(s)
    c.linking(s, "transfer", "from")
    s.expect_word("from", hint=USAGE, teach="linking_word")
    giving = _side(c, s)
    c.linking(s, "transfer", "to")
    s.expect_word("to", hint=USAGE, teach="linking_word")
    taking = _side(c, s)
    c.end(s)
    c.need(s, amount)
    if giving.key is not None and giving.key == taking.key:
        s.fail_span(f"This would transfer from {giving.text} to {taking.text}, which is the same property, so nothing "
                    "would change.", taking.span, hint="Name the property that receives it.", teach="changeable")
    _at_one_place(s, c, giving, taking)
    constant = _constant(amount)
    if constant is not None and constant < 0:
        s.fail_span(BELOW, amount.span, hint=BELOW_HINT, teach="arith")
    names = tuple(f"\0transfer:{c.uid()}:{part}" for part in ("amount", "giver", "taker"))
    moved = amount if constant is not None else _held(amount, names[0])
    giving, giver = _of_held_owner(giving, names[1])
    taking, taker = _of_held_owner(taking, names[2])
    held = [(name, made) for name, made in zip(names, (amount if constant is None else None, giver, taker))
            if made is not None]
    if constant is None:
        _may_be_below(c, amount)
    steps = []
    c.pairing = True
    try:
        for target, op in ((giving, "-"), (taking, "+")):
            new = c.arith(s, op, target, moved)
            c.adding = True
            steps.append(c.finish_assignment(s, target, new, amount, expr_text=f"{target.text} {op} {amount.text}"))
    finally:
        c.pairing = c.adding = False
    if c.timing.turns.blocks:
        c.timing.turns.blocks[-1].append(c.timing.now)
    secret = c.is_value_protected(amount)
    types = [None if secret or c.is_value_protected(target) else c.runtime_type(target.declared)
             for target in (giving, taking)]
    step = _together(s.line, giving, taking, held, steps, constant is None, types)
    step.sym = _sym(s.line, held, names[0], amount, steps, constant is None)
    return c.changing(step)


def _may_be_below(c, amount):
    if not (c.is_value_protected(amount) and amount.sym is not None
            and private_flow.never(c, SCmp("<", amount.sym, SConst(0, amount.type)))):
        c.record_oracle_dep(amount)


def _sym(line, held, slot, amount, steps, checked):
    if any(made.sym is None for _, made in held):
        return None
    before = [SAssign("var", name, None, made.sym, line, name=made.text, val_type=made.type, expr_text=made.text)
              for name, made in held]
    if checked:
        below = SCmp("<", SVar(slot, amount.text, amount.type), SConst(0, amount.type))
        before.append(SIf(((below, (SFail(None, line, SConst(BELOW, "text")),)),), (), line))
    return SSeq((*before, detailed(SPaired(tuple(step.sym for step in steps)), sentence="transfer", line=line)))


def _together(line, giving, taking, held, steps, checked, types):
    owners = [(target.target[1].fn, target.target[2]) for target in (giving, taking)]

    def step(env):
        try:
            for name, made in held:
                env.vars[name] = made.fn(env)
            if checked and env.vars[held[0][0]] < 0:
                error = EnglishError(BELOW, stage="run", recoverable=True, hint=BELOW_HINT, teach="arith")
                error.as_written = True
                raise error
            _change(env, [(alive(of(env)), name) for of, name in owners], steps, types, line)
        finally:
            for name, _ in held:
                env.vars.pop(name, None)

    return step


def _what_it_was(before, thing, types):
    said = [f"{owner.name}'s {name} is {fmt(old, type_)} and would become {fmt(owner.fields[name], type_)}. "
            for (owner, name, old), type_ in zip(before, types) if owner is thing and type_ is not None]
    return f"({''.join(said)}Neither side of the transfer changed.)"


def _change(env, sides, steps, types, line):
    if sides[0] == sides[1]:
        return
    world = env.world
    before = [(thing, name, thing.fields[name]) for thing, name in sides]
    logs = [log for log in (world.hold or world.location_open, world.replay_log) if log is not None]
    outer, world.pairing = world.pairing, True
    try:
        for thing, name, old in before:
            world.check_and_update_unique(thing, name, old, None)
        for step in steps:
            step(env)
        for thing in dict.fromkeys(thing for thing, _ in sides):
            for rule in world.rules_for(thing.kind):
                if not rule.fn(world, thing):
                    raise EnglishError(f'That would break a rule: "{rule.text}"', stage="run", recoverable=True,
                                       hint=_what_it_was(before, thing, types), teach="rule_broken")
        world.pairing = outer
        if world.formal_assumptions:
            world.check_formal_assumptions(line)
    except EnglishError:
        for thing, name, _ in before:
            world.check_and_update_unique(thing, name, thing.fields[name], None)
        for thing, name, old in before:
            new = thing.fields[name]
            thing.fields[name] = old
            world.check_and_update_unique(thing, name, None, old)
            if new != old:
                if world.indexes:
                    world.changed_field(thing, name, new)
                for log in logs:
                    log.added((thing, name), old - new)
        raise
    finally:
        world.pairing = outer
    for thing in dict.fromkeys(thing for thing, _ in sides):
        world.remember(thing)


def moving(c, s):
    """The refusal of "Move 3 from Smaug's hoard to Nib's loot.", or None where that is not what it says."""
    first = s.peek()
    if not first.is_word("move", "give", "shift") or s.line.terminator != ".":
        return None
    trial = type(s)(s.line, s.toks)
    trial.i = s.i
    if _read(c, trial) is None:
        return None
    return ("An amount is moved from one property to another with \"Transfer\".", None, "unknown_verb",
            swap(s.line, first.col, first.end, "Transfer"))
