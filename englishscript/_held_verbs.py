"""Which verbs a list, a table or a property may hold, so that each use is judged by all of them."""

from __future__ import annotations


class VerbPlace:
    """Somewhere verbs are kept: it may hold every verb that any sentence puts there."""

    def __init__(self, empty=False, property=False):
        self.verb_targets = ()
        self.verb_opaque = False
        self.verb_source_bindings = []
        self.empty = empty
        self.property = property


def held_verb_type(type_):
    """The type of the verbs that a value of this type holds, or None."""
    from .compiler import base, is_list, is_map, is_verb_type, item_type, map_types

    while isinstance(type_, str):
        type_ = base(type_)
        if is_list(type_):
            type_ = item_type(type_)
        elif is_map(type_):
            type_ = map_types(type_)[1]
        else:
            return type_ if is_verb_type(type_) else None
    return None


def holds_verbs(type_):
    return held_verb_type(type_) is not None


def take(place, value):
    """Everything this value may hold may now be in this place too."""
    if value.type == "nothing":
        place.verb_source_bindings.append(VerbPlace(empty=True))
        return
    if value.verb_opaque or not value.verb_targets and value.verb_binding is None:
        place.verb_opaque = True
        return
    place.verb_targets += tuple(verb for verb in value.verb_targets if all(verb is not other for other in place.verb_targets))
    if value.verb_binding is not None:
        place.verb_source_bindings.append(value.verb_binding)


def gather(out, *sources):
    """This value is made of these, so it may hold whatever they do."""
    if not holds_verbs(out.type):
        return out
    place = VerbPlace(empty=not sources)
    for source in sources:
        if source.type == "nothing" or holds_verbs(source.type):
            take(place, source)
    return read(out, place)


def read(out, place):
    out.verb_binding, out.verb_opaque = place, place.verb_opaque
    out.verb_targets = verbs_in(place) or ()
    return out


def sources_of(place):
    """This place and every other one its verbs come from."""
    seen, waiting = set(), [place]
    while waiting:
        current = waiting.pop()
        if id(current) not in seen:
            seen.add(id(current))
            yield current
            waiting.extend(current.verb_source_bindings)


def comes_from_store(place):
    """Whether its verbs come from a property, a list or a table, not only from variables that hold one verb."""
    from .compiler import is_verb_type, base

    return any(isinstance(each, VerbPlace) and each.property
               or isinstance(getattr(each, "type", None), str) and not is_verb_type(base(each.type))
               for each in sources_of(place))


def verbs_in(place):
    """Every verb this place is ever given, or None when one of them can't be known."""
    found = {}
    for current in sources_of(place):
        if getattr(current, "empty", False):
            continue
        if current.verb_opaque or not (current.verb_targets or current.verb_source_bindings):
            return None
        found.update((id(verb), verb) for verb in current.verb_targets)
    return tuple(found.values())


def verb_identity(verb, name):
    """What makes two verb values the same verb, also when one was made before its chapter was replaced."""
    return (type(verb).__name__, getattr(verb.unit, "path", None), name,
            tuple((role.prep, role.type) for role in verb.params))


def shared_verb_type(first, second):
    """The type of a list that holds both: what is true of either verb, or None when they aren't used the same way."""
    from .compiler import make_verb_type, verb_type_abilities, verb_type_info

    (args, answer, pure, forbid), (others, other_answer, other_pure, other_forbid) = map(verb_type_info, (first, second))
    if args != others or answer != other_answer:
        return None
    return make_verb_type(args, answer, pure and other_pure, forbid & other_forbid,
                          verb_type_abilities(first) | verb_type_abilities(second))


class HeldVerbs:
    """The places of a program's stored properties."""

    def __init__(self, compiler):
        self.compiler = compiler
        self.properties = {}
        self.columns = {}
        self.in_rows = {}

    def in_row(self, value):
        """A verb written in a row of a fact table: what the row holds."""
        held = value.fn(None)
        self.in_rows[id(held)] = value
        return held

    def column(self, kind, name, position, rows):
        place = self.columns[kind, name] = VerbPlace()
        waiting = [rows]
        while waiting:
            row = waiting.pop()
            if isinstance(row, dict):
                waiting.extend(row.values())
            else:
                take(place, self.in_rows[id(row.values[position])])

    def property(self, kind, name):
        owner = next(each for each in reversed(self.compiler.ancestors(kind)) if name in self.compiler.kinds[each].fields)
        return self.properties.setdefault((owner, name), VerbPlace(property=True))

    def put(self, kind, name, value):
        """A sentence gives a property this value; None when it isn't known what it gives."""
        if not holds_verbs(self.compiler.kinds[kind].fields[name]):
            return
        place = self.property(kind, name)
        if value is None:
            place.verb_opaque = True
        else:
            take(place, value)

    def written(self, target, value=None):
        """A sentence changes this target, or something in it, to this value; None when it isn't known what it gives."""
        while target.target[0] in ("item", "entry"):
            target = target.target[1]
        if not holds_verbs(target.declared):
            return
        if target.target[0] in ("field", "record_field"):
            self.put(target.target[3].name, target.target[2], value)
        elif target.target[0] == "var" and (binding := self.compiler.scope.find(target.target[1])) is not None:
            if value is None:
                binding.verb_opaque = True
            else:
                take(binding, value)
