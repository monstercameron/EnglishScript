"""What a waiting "Try" did to a list, a set or a map, kept as the edits themselves, so that they
are joined to what others did to it in the meantime. An edit that can't be joined is refused."""

MISSING = object()


class Unjoinable(Exception):
    pass


def _same(one, other):
    return one is other or one == other


def _alike(one, other):
    return len(one) == len(other) and all(map(_same, one, other))


def _dropped(old, new, taken):
    edits, kept = [], 0
    for item in old:
        if kept < len(new) and _same(item, new[kept]):
            kept += 1
        else:
            edits.append(("drop", item, taken, kept))
    return edits if kept == len(new) else None


def between(old, new, how):
    """The edits one sentence made: `how` is "take" for a removal by position, "add" for arithmetic."""
    from .runtime import ESMap, ESSet
    if isinstance(old, tuple) and isinstance(new, tuple):
        if len(new) > len(old) and _alike(new[:len(old)], old):
            return [("append", item) for item in new[len(old):]]
        if len(new) < len(old):
            return _dropped(old, new, how == "take")
        if len(new) == len(old):
            return [("at", at, old, item) for at, (was, item) in enumerate(zip(old, new)) if not _same(was, item)]
    elif isinstance(old, ESSet) and isinstance(new, ESSet):
        return ([("without", item) for item in old.items if item not in new]
                + [("with", item) for item in new.items if item not in old])
    elif isinstance(old, ESMap) and isinstance(new, ESMap):
        edits = [("delete", key, value) for key, value in old.pairs if key not in new]
        for key, value in new.pairs:
            if key not in old:
                edits.append(("put", key, MISSING, value))
                continue
            was = old.get(key)
            if _same(was, value):
                continue
            if isinstance(was, ESMap) and isinstance(value, ESMap):
                edits.append(("inner", key, between(was, value, how)))
            elif how == "add":
                edits.append(("bump", key, value - was))
            else:
                edits.append(("put", key, was, value))
        return edits
    return None


def recorded(old, new):
    """What was added to the end of a ledger, each with how many entries its holder had there before."""
    old = old or ()
    if not (isinstance(new, tuple) and len(new) >= len(old) and _alike(new[:len(old)], old)):
        return None
    return [("record", new[at], _held_by(new[:at], new[at])) for at in range(len(old), len(new))]


def _field(entry, name):
    return dict(getattr(entry, "fields", ()) if isinstance(getattr(entry, "fields", ()), tuple) else ()).get(name)


def _held_by(entries, entry):
    holder = _field(entry, "holder")
    return 0 if holder is None else sum(_field(each, "holder") is holder for each in entries)


def _record(entries, entry, known):
    """One entry added to a ledger that others may have added to: an obligation, an event or a historical value."""
    identity, holder = _field(entry, "identity"), _field(entry, "holder")
    if identity is not None:
        for each in entries:
            if _field(each, "identity") == identity:
                if each == entry:
                    return entries
                raise Unjoinable
            if _field(each, "order key") == _field(entry, "order key"):
                raise Unjoinable
    elif holder is not None and _held_by(entries, entry) != known:
        said = {name: value for name, value in entry.fields if name != "sequence"}
        if any({name: value for name, value in each.fields if name != "sequence"} == said for each in entries):
            return entries
        raise Unjoinable
    at = len(entries)
    serial = getattr(entry, "serial", None)
    while serial is not None and at and entries[at - 1].serial > serial:
        at -= 1
    return entries[:at] + (entry,) + entries[at:]


def holds(value, thing):
    from .runtime import ESMap, ESSet
    if isinstance(value, tuple):
        return any(each is thing for each in value)
    if isinstance(value, ESSet):
        return thing in value
    if isinstance(value, ESMap):
        return any(key is thing or each is thing for key, each in value.pairs)
    return False


def brought_in(edits):
    """The values these edits put into the collection."""
    for edit in edits:
        if edit[0] in ("append", "with"):
            yield edit[1]
        elif edit[0] in ("at", "put"):
            yield edit[-1]
        if edit[0] in ("put", "bump"):
            yield edit[1]
        elif edit[0] == "inner":
            yield from brought_in(edit[2])


def replay(edits, value):
    """These edits made to `value`, which others may have changed since they were first made."""
    from .runtime import RecordValue
    for edit in edits:
        what = edit[0]
        if what == "record":
            value = _record(value or (), edit[1], edit[2])
        elif what == "append":
            value = value + (edit[1],)
        elif what == "drop":
            _, item, taken, at = edit
            if not (at < len(value) and _same(value[at], item)):
                at = next((place for place, each in enumerate(value) if _same(each, item)), None)
            if at is not None:
                value = value[:at] + value[at + 1:]
            elif taken or isinstance(item, RecordValue):
                raise Unjoinable
        elif what == "at":
            _, at, seen, item = edit
            if len(value) < len(seen) or not (
                    _same(value[at], seen[at]) or _same(value[at], item)
                    or all(_same(value[place], seen[place]) for place in range(len(seen)) if place != at)):
                raise Unjoinable
            value = value[:at] + (item,) + value[at + 1:]
        elif what == "with":
            value = value.with_item(edit[1])
        elif what == "without":
            value = value.without_item(edit[1])
        elif what == "gone":
            value = (tuple(each for each in value if each is not edit[1]) if isinstance(value, tuple)
                     else value.without_thing(edit[1]))
        elif what == "delete":
            _, key, seen = edit
            if key in value:
                if not _same(value.get(key), seen):
                    raise Unjoinable
                value = value.without_entry(key)
        else:
            key = edit[1]
            if key not in value and (what != "put" or edit[2] is not MISSING):
                raise Unjoinable
            if what == "put":
                value = value.with_entry(key, edit[3])
            elif what == "bump":
                value = value.with_entry(key, value.get(key) + edit[2])
            else:
                value = value.with_entry(key, replay(edit[2], value.get(key)))
    return value
