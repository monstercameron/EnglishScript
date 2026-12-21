from __future__ import annotations


def _tokens(line):
    return list(line.tokens[:-1])


def _marker(tokens, words, start=0):
    lows = [token.low if token.kind == "WORD" else None for token in tokens]
    size = len(words)
    return next((index for index in range(start, len(tokens) - size + 1)
                 if lows[index:index + size] == list(words)), None)


def _sentence(line, tokens):
    from .compiler import Sentence, Token

    end = tokens[-1].end if tokens else len(line.text.rstrip("."))
    return Sentence(line, list(tokens) + [Token("END", "", end)])


def _location(tokens):
    values = list(tokens)
    if values and values[0].is_word("the"):
        values = values[1:]
    if not values or any(token.kind != "WORD" for token in values):
        return None
    return " ".join(token.text.casefold() for token in values).strip()


def _kind(c, line, tokens):
    if not tokens:
        return None
    stream = _sentence(line, tokens)
    kind = c.read_kind(stream)
    if stream.peek().kind != "END":
        return None
    return kind


def declaration_ahead(c, s):
    tokens = _tokens(s.line)
    if s.line.terminator != "." or not tokens or not tokens[0].is_word("a", "an"):
        return False
    forms = (
        (("lives", "on"), ("for", "a", "transfer", "plan")),
        (("may", "never", "leave"), ("in", "a", "transfer", "plan")),
        (("may", "travel", "from"), ("in", "a", "transfer", "plan")),
    )
    for marker_words, suffix_words in forms:
        marker = _marker(tokens, marker_words)
        suffix = _scope_suffix(tokens, suffix_words)
        if marker is None or suffix is None or suffix <= marker + len(marker_words):
            continue
        if any(token.kind not in ("WORD", "STRING") for token in tokens[marker + len(marker_words):suffix]):
            continue
        try:
            if _kind(c, s.line, tokens[1:marker]) is not None:
                return True
        except Exception:
            continue
    return False


def transfer_ahead(s):
    return s.line.terminator == "." and s.at_words("the", "transfer", "plan", "for")


def _registry(c):
    registry = getattr(c, "residency_specs", None)
    if registry is None:
        registry = {}
        c.residency_specs = registry
    return registry


def _at_top_level(c, s, purpose):
    if c.scope is not c.globals or s.line.indent != 0:
        s.fail(f"A residency {purpose} must be at the top level; this checker does not model branches or user verbs.",
               s.peek())


def _scope_suffix(tokens, phrase):
    at = _marker(tokens, phrase)
    return at if at is not None and at + len(phrase) == len(tokens) else None


def declaration(c, s):
    _at_top_level(c, s, "declaration")
    tokens = _tokens(s.line)
    lives = _marker(tokens, ("lives", "on"))
    never = _marker(tokens, ("may", "never", "leave"))
    travel = _marker(tokens, ("may", "travel", "from"))
    marker = next((item for item in (lives, never, travel) if item is not None), None)
    kind = _kind(c, s.line, tokens[1:marker])
    if kind is None:
        s.fail("A residency declaration must name one known kind.", tokens[0])
    registry = _registry(c)
    if lives is not None:
        scope_at = _scope_suffix(tokens, ("for", "a", "transfer", "plan"))
        if scope_at is None:
            s.fail('Limit this declaration to transfer plans by ending it "for a transfer plan".', tokens[lives],)
        location = _location(tokens[lives + 2:scope_at])
        if location is None:
            s.fail('After "lives on" name one location.', tokens[lives + 2] if lives + 2 < scope_at else tokens[lives + 1])
        if kind.name in registry:
            s.fail(f'The kind "{c.word_of(kind.name)}" already has a residency declaration.', tokens[0])
        registry[kind.name] = {"location": location, "line": s.line, "never": False, "transfers": set()}
        return None
    spec = registry.get(kind.name)
    if spec is None:
        s.fail(f'Declare where "{c.word_of(kind.name)}" lives for a transfer plan before limiting or permitting transfers.', tokens[0])
    if never is not None:
        scope_at = _scope_suffix(tokens, ("in", "a", "transfer", "plan"))
        if scope_at is None:
            s.fail('Limit this no-leave rule to transfer plans by ending it "in a transfer plan".', tokens[never])
        location = _location(tokens[never + 3:scope_at])
        if location is None:
            s.fail('After "may never leave" name one location.', tokens[never + 3] if never + 3 < scope_at else tokens[never + 2])
        if location != spec["location"]:
            s.fail(f'The no-leave location must match where "{c.word_of(kind.name)}" lives.', tokens[never])
        if spec["never"]:
            s.fail(f'"{c.word_of(kind.name)}" already has a no-leave declaration.', tokens[never])
        if any(source != destination for source, destination in spec["transfers"]):
            s.fail(f'A no-leave rule conflicts with a transfer-plan permission for "{c.word_of(kind.name)}".', tokens[never])
        spec["never"] = True
        return None
    source_at = travel + 3
    to_at = _marker(tokens, ("to",), source_at + 1)
    scope_at = _scope_suffix(tokens, ("in", "a", "transfer", "plan"))
    if to_at is None or scope_at is None or to_at <= source_at or scope_at <= to_at + 1:
        s.fail('Write a permission as "may travel from one location to another in a transfer plan".', tokens[travel])
    source = _location(tokens[source_at:to_at])
    destination = _location(tokens[to_at + 1:scope_at])
    if source is None or destination is None:
        s.fail("A transfer-plan permission must name both locations.", tokens[travel])
    if source != spec["location"]:
        s.fail(f'A transfer-plan permission must start where "{c.word_of(kind.name)}" lives.', tokens[travel])
    if spec["never"] and source != destination:
        s.fail(f'"{c.word_of(kind.name)}" may never leave {spec["location"]} in a transfer plan.', tokens[travel])
    edge = (source, destination)
    if edge in spec["transfers"]:
        s.fail("This exact transfer-plan permission is already declared.", tokens[travel])
    spec["transfers"].add(edge)
    return None


def _nested_kinds(c, type_):
    from .compiler import (
        base, is_known_type, is_list, is_map, is_set, is_verified_type, item_type,
        map_types, set_item_type, unwrap_known, unwrap_verified,
    )

    plain = base(type_)
    if is_known_type(plain):
        return _nested_kinds(c, unwrap_known(plain))
    if is_verified_type(plain):
        return _nested_kinds(c, unwrap_verified(plain))
    if is_list(plain):
        return _nested_kinds(c, item_type(plain))
    if is_set(plain):
        return _nested_kinds(c, set_item_type(plain))
    if is_map(plain):
        key_type, value_type = map_types(plain)
        return _nested_kinds(c, key_type) + _nested_kinds(c, value_type)
    refinement = getattr(c, "refinements", {}).get(plain)
    if refinement is not None:
        return _nested_kinds(c, refinement.base_type)
    return (plain,) if plain in c.kinds else ()


def _check_resident_type(c, kind, source, destination, line, seen, inspect_subtypes=False):
    state = (kind, inspect_subtypes)
    if state in seen:
        return
    seen.add(state)
    registry = _registry(c)
    chain = [ancestor for ancestor in c.ancestors(kind) if ancestor in registry]
    if not chain or kind not in registry:
        raise _residency_error(c, f'The exact kind "{c.word_of(kind)}" needs its own transfer-plan residency declaration.', line)
    locations = {registry[ancestor]["location"] for ancestor in chain}
    if len(locations) != 1:
        raise _residency_error(c, f'The inherited transfer-plan residences for "{c.word_of(kind)}" disagree.', line)
    if source not in locations:
        raise _residency_error(c, f'This thing lives on {next(iter(locations))}, not {source}.', line)
    if c.type_contains_protected(kind) and source != destination:
        raise _residency_error(c, f'The transfer plan cannot export protected data inside "{c.word_of(kind)}"; no declassification rule is implemented.', line)
    for ancestor in chain:
        spec = registry[ancestor]
        if source != destination:
            if spec["never"]:
                raise _residency_error(c, f'The kind "{c.word_of(ancestor)}" may never leave {source} in a transfer plan.', line)
            if (source, destination) not in spec["transfers"]:
                raise _residency_error(c, f'No explicit transfer-plan permission moves "{c.word_of(ancestor)}" from {source} to {destination}.', line)
    for ancestor in c.ancestors(kind):
        K = c.kinds.get(ancestor)
        if K is None:
            continue
        for field_type in K.fields.values():
            for nested in _nested_kinds(c, field_type):
                _check_resident_type(c, nested, source, destination, line, seen, True)
    K = c.kinds.get(kind)
    if inspect_subtypes and K is not None:
        for child in K.children:
            _check_resident_type(c, child, source, destination, line, seen, True)


def _residency_error(c, message, line):
    from .lexer import EnglishError

    raise EnglishError(message, getattr(line, "number", line) or 0, teach="privacy")


def transfer(c, s):
    _at_top_level(c, s, "transfer-plan check")
    tokens = _tokens(s.line)
    from_at = _marker(tokens, ("from",), 4)
    to_at = _marker(tokens, ("to",), (from_at or 0) + 1)
    if from_at is None or to_at is None or to_at <= from_at + 1:
        s.fail('Write "The transfer plan for <thing> from <source> to <destination> is permitted."', tokens[0])
    if _scope_suffix(tokens, ("is", "permitted")) is None:
        s.fail('End a transfer-plan check with "is permitted".', tokens[-1])
    if _location(tokens[from_at + 1:to_at]) is None or _location(tokens[to_at + 1:-2]) is None:
        s.fail("A transfer-plan check must name both locations.", tokens[from_at])
    pending = getattr(c, "residency_pending_plans", None)
    if pending is None:
        pending = []
        c.residency_pending_plans = pending
    pending.append((c.unit, s.line))
    return None


def _evaluate_plan(c, line):
    tokens = _tokens(line)
    from_at = _marker(tokens, ("from",), 4)
    to_at = _marker(tokens, ("to",), (from_at or 0) + 1)
    saved_scope, saved_line = c.scope, getattr(c, "line", None)
    saved_rule = getattr(c, "rule_for", None)
    try:
        c.scope = c.globals
        c.line = line
        c.rule_for = None
        stream = _sentence(line, tokens[4:from_at])
        value = c.expr(stream)
        if stream.peek().kind != "END" or not value.key or value.key[0] != "thing":
            raise _residency_error(c, "A transfer plan needs one directly named thing; computed values and control-flow joins are unsupported.", line)
        source = _location(tokens[from_at + 1:to_at])
        destination = _location(tokens[to_at + 1:-2])
        if source == destination:
            chain = [ancestor for ancestor in c.ancestors(value.type) if ancestor in _registry(c)]
            if not chain or value.type not in _registry(c):
                raise _residency_error(c, f'The exact kind "{c.word_of(value.type)}" needs its own transfer-plan residency declaration.', line)
            if {_registry(c)[ancestor]["location"] for ancestor in chain} != {source}:
                raise _residency_error(c, f'This thing does not live on {source}.', line)
        else:
            _check_resident_type(c, value.type, source, destination, line, set())
    finally:
        c.scope, c.line, c.rule_for = saved_scope, saved_line, saved_rule


def finalize(c):
    original_unit = c.unit
    try:
        for unit, line in getattr(c, "residency_pending_plans", ()):
            c.unit = unit
            _evaluate_plan(c, line)
    finally:
        c.unit = original_unit
