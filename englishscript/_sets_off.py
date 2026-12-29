"""Which changes can set a "Whenever" off: only those to something its condition reads, where that can be told.

What a condition reads is taken from the compiler's own form of it (Adj.sym). Only the shapes listed here are
followed; anything else means it can't be told, and every change to the kind then counts."""


class Turns(str):
    """How a sentence changes a mark: "set", and whether it puts the adjective on or takes it off."""

    def __new__(cls, on):
        made = super().__new__(cls, "set")
        made.on = on
        return made


PAIRS = ("SBin", "SCmp", "STextTest", "SOrElse")
ONE = {"SNot": "inner", "SNeg": "inner", "SStrLen": "expr", "SIsNone": "target", "SWhether": "cond"}


def related(c, first, second):
    return first == second or c.is_subkind(first, second) or c.is_subkind(second, first)


def stored_in(c, K, adjective):
    """A stored adjective is also changed through a choice property: a lifecycle state, or a status."""
    found = {("mark", adjective.name), ("mark", adjective.mark)}
    return found | {("field", name) for name, type_ in K.fields.items() if type_ in c.choice_sets or name == "status"}


def read_by(c, K, adjective, seen=frozenset()):
    """{("field", property), ("mark", adjective)} that decide whether a thing fits, or None when that can't be told."""
    if any(other.adjectives.get(adjective.name, adjective) is not adjective and related(c, name, K.name)
           for name, other in c.kinds.items()) or ("adjective", adjective.name) in K.kept:
        return None
    if getattr(adjective.fn, "watches_value", False):
        names = {name for _, name in adjective.field_deps}
        if not names or any(name not in K.fields or name in K.kept for name in names):
            return None
        return {("field", name) for name in names}
    if adjective.stored:
        return stored_in(c, K, adjective)
    if not adjective.local or adjective.sym is None or adjective.name in seen:
        return None
    found = set()
    waiting = [adjective.sym]
    while waiting:
        sym = waiting.pop()
        shape = type(sym).__name__
        if shape in ("SConst", "SVar"):
            continue
        if shape == "SField":
            if type(sym.target).__name__ != "SVar" or sym.prop not in K.fields or sym.prop in K.kept:
                return None
            found.add(("field", sym.prop))
        elif shape == "SAdj":
            inner = K.adjectives.get(sym.adj)
            if inner is None or type(sym.target).__name__ != "SVar":
                return None
            deeper = read_by(c, K, inner, seen | {adjective.name})
            if deeper is None:
                return None
            found |= deeper
        elif shape in PAIRS:
            waiting += (sym.left, sym.right)
        elif shape in ONE:
            waiting.append(getattr(sym, ONE[shape]))
        elif shape == "SBool":
            waiting += sym.parts
        elif shape == "SBetween":
            waiting += (sym.val, sym.lo, sym.hi)
        else:
            return None
    if any(name not in K.fields or name in K.kept for _, name in adjective.field_deps):
        return None
    return (found | {("field", name) for _, name in adjective.field_deps}) or None


def watched_by(c, triggers):
    """What all of a reaction's triggers read together, or None when that can't be told of one of them."""
    found = set()
    for K, _, adjective, negated, _, _ in triggers:
        reads = read_by(c, K, adjective)
        if reads is None:
            return None
        if adjective.stored and negated is not None:
            own = {("mark", adjective.name), ("mark", adjective.mark)}
            reads = (reads - own) | {(*each, not negated) for each in own}
        found |= reads
    return found


def touches(effects, key, how):
    """Can the change `key`, to a thing of the reaction's kind, set off the reaction with these effects?"""
    watched = getattr(effects, "sets_off", None)
    if watched is None or key[0] not in ("field", "mark") or key[2] == "*":
        return True
    changed = (key[0], str(getattr(key[2], "name", key[2])))
    if changed in watched:
        return True
    on = getattr(how, "on", None)
    return any(each[:2] == changed and (on is None or each[2] == on) for each in watched if len(each) == 3)
