"""A list may be named by the plural of a kind; "the treasures of Smaug" is refused where it could then be the list or the things."""


def _family(c, kind):
    names = set()
    K = c.kinds.get(kind)
    while K is not None and K.name not in names:
        names.add(K.name)
        K = c.kinds.get(K.parent)
    return names


def _links(c, T, kind):
    """The properties of a T that "of" such a thing follows, as in `relation`."""
    from .compiler import base
    return [name for name, type_ in T.fields.items() if base(type_) == kind]


def _holds_many(c, kind, name):
    """"list", "set" or "map" when a thing of this kind has one of this name, stored or worked out."""
    from .compiler import base, is_list, is_map, is_set
    got = c.getter(kind, name)
    type_ = got[0] if got else None
    worked = c.workouts.get(name)
    if type_ is None and worked is not None and [p.prep for p in worked.params] == ["of"] \
            and base(worked.params[0].type) in _family(c, kind):
        type_ = worked.type
    if type_ is None:
        return None
    type_ = base(type_)
    return "list" if is_list(type_) else "set" if is_set(type_) else "map" if is_map(type_) else None


def _refuse(c, s, T, links, held, owner, span):
    phrase = s.line.text[span[0]:span[1]]
    whose = f"{owner.text}'s {T.plural}"
    one = T.word != T.plural and phrase.startswith(T.word + " ")
    readings = [f"{T.word if one else T.plural} whose {link} is {owner.text}" for link in links]
    readings.append((f"{T.word} in " if one else "") + f"{whose}   (the {held})")
    lines = "\n".join(f"  ({k}) {reading}" for k, reading in enumerate(readings, 1))
    ways = {2: "two", 3: "three", 4: "four"}.get(len(readings), str(len(readings)))
    s.fail_span(f'"{phrase}" can be read {ways} ways, because {c.describe(owner.type)} has a {held} called '
                f'"{T.plural}" and {_article(T.word)} has {_article(links[0])}:',
                span, teach="ambiguous_name", hint=lines + "\nWrite the one you mean.")


def _article(word):
    from .compiler import article
    return article(word)


def refuse_the_things(c, s, T, owner, start):
    """After "treasures of Smaug" was read as the things that belong to the owner."""
    from .compiler import base
    kind = base(owner.type)
    held = None if T.is_record else _holds_many(c, kind, T.plural)
    if held is None:
        return
    links = _links(c, T, kind)
    span = (start, s.prev_end(start))
    if links:
        _refuse(c, s, T, links, held, owner, span)
    whose = f"{owner.text}'s {T.plural}"
    s.fail_span(f'"{T.plural}" is a {held} that {c.describe(owner.type)} has, so write "{whose}".', span,
                teach="of_link", hint=f'Such as "the number of {whose}" or "For each {T.word} in {whose}:".')


def refuse_the_list(c, s, name, owner, start=None):
    """After "the treasures of Smaug" was read as the owner's list."""
    from .compiler import base
    if start is None:
        start = max(s.line.text.lower().rfind(name, 0, owner.span[0]), 0)
    noun = c.nouns.get(name)
    if noun is None or not noun[1] or noun[0] not in c.kinds:
        return
    T, kind = c.kinds[noun[0]], base(owner.type)
    links = [] if T.is_record or kind not in c.kinds else _links(c, T, kind)
    held = _holds_many(c, kind, name) if links else None
    if held:
        _refuse(c, s, T, links, held, owner, (start, s.prev_end(start)))
