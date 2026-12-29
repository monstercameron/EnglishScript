def canonical_sha256(source):
    from ._chapter_pin import canonical_chapter_pin
    return canonical_chapter_pin(source)


def pin_matches(source, pin):
    from ._chapter_pin import matches_chapter_pin
    return matches_chapter_pin(source, pin)


def constitution_reference_ahead(s):
    return s.at_words("as", "the", "constitution")


def read_constitution_reference(s):
    if not constitution_reference_ahead(s):
        return None
    s.next()
    s.next()
    s.next()
    s.expect_word("pinned", message='Write: "as the constitution pinned to \\"sha256:<64 hexadecimal digits>\\"."',
                  teach="chapter")
    s.expect_word("to", teach="chapter")
    token = s.peek()
    if token.kind != "STRING":
        s.fail('Pin the constitution with a quoted SHA-256 value, such as "sha256:<64 hexadecimal digits>".',
               token, teach="chapter")
    pin = s.next().value
    from ._chapter_pin import parse_pin
    parsed_pin = parse_pin(pin)
    if parsed_pin is None:
        s.fail('A constitution pin is "sha256:" followed by exactly 64 hexadecimal digits.', token,
               teach="chapter")
    return parsed_pin


def verify_root_source(source, pin):
    from ._chapter_pin import verify_chapter_pin
    return verify_chapter_pin(source, pin, display_name="constitution")


def mark_constitution(unit, source, pin):
    from ._chapter_pin import mark_pinned_unit
    mark_pinned_unit(unit, source, pin)
    unit.is_constitution = True
    unit.constitution_hash = pin
    unit.constitution_source = source
    unit.constitution_declared = False


def unpinned_message(name, source):
    return (f"A constitution has to pin every chapter it uses, because a change to one would change its laws. "
            f'Write: Use the {name} chapter (pinned "{canonical_sha256(source)}").')


def header_ahead(s):
    return s.at_words("this", "chapter", "is", "a", "constitution") and s.line.terminator == "."


def statement(c, s):
    if c.scope is not c.globals:
        s.fail('"This chapter is a constitution." belongs at the top level of the root chapter.',
               s.peek(), teach="chapter")
    unit = c.unit
    if not getattr(unit, "is_constitution", False):
        s.fail('Only a chapter imported as the pinned constitution can declare itself a constitution.',
               s.peek(), teach="chapter")
    if getattr(unit, "constitution_declared", False):
        s.fail("A constitution chapter declares this once.", s.peek(), teach="chapter")
    if s.line is not unit.first:
        s.fail('"This chapter is a constitution." has to be the first sentence of its file.',
               s.peek(), teach="chapter")
    s.next()
    s.next()
    s.next()
    s.next()
    s.next()
    c.end(s)
    unit.constitution_declared = True
    return None


def _unpinned_chapters(program):
    return [unpinned_message(unit.name, unit.source) for unit in program.compiler.chapters.values()
            if getattr(unit, "chapter_pin", None) is None]


def check_constitution_non_weakening(old_source, new_source, folders=(None, None)):
    from .compiler import compile_source
    from .pgre import check_constitution_non_weakening as check
    from .lexer import EnglishError
    for label, source, folder in zip(("old", "new"), (old_source, new_source), folders):
        executable_source = "\n".join(
            line for line in source.splitlines()
            if line.strip().casefold() != "this chapter is a constitution."
        )
        try:
            unpinned = _unpinned_chapters(compile_source(executable_source, folder=folder))
        except EnglishError as error:
            return False, [f"The {label} constitution could not be checked: {error.message}"]
        if unpinned:
            return False, [f"The {label} constitution could not be checked: {message}" for message in unpinned]
    accepted, reasons = check(old_source, new_source, folders)
    if not accepted:
        return accepted, reasons
    from . import pgre
    old_comp, old_directives, old_error = pgre._compile_constitution(old_source, "old", folders[0])
    new_comp, new_directives, new_error = pgre._compile_constitution(new_source, "new", folders[1])
    if old_error is not None or new_error is not None:
        return False, [old_error or new_error]

    def same_hierarchy(kind):
        def ancestry(compiler):
            result = []
            current = kind
            seen = set()
            while current in compiler.kinds and current not in seen:
                seen.add(current)
                parent = compiler.kinds[current].parent
                result.append((current, parent))
                if parent is None:
                    break
                current = parent
            return tuple(result) if result else None
        return ancestry(old_comp) is not None and ancestry(old_comp) == ancestry(new_comp)

    for action, old_clauses in old_directives.only_actors.items():
        if action in new_directives.nobody_actions:
            continue
        new_clauses = new_directives.only_actors.get(action, ())
        old_actors = {actor for actors, _, _ in old_clauses for actor in actors}
        for actor in sorted(old_actors):
            if not same_hierarchy(actor):
                reasons.append(
                    f'The proposed amendment cannot be proved to preserve the actor hierarchy for "{actor}" '
                    f'used by the old authority rule on line {old_clauses[0][1]}.'
                )
        for actors, line, _ in new_clauses:
            for actor in sorted(actors):
                if not same_hierarchy(actor):
                    reasons.append(
                        f'The proposed amendment cannot be proved to preserve the actor hierarchy for "{actor}" '
                        f'used by the new authority rule on line {line}.'
                    )
                    continue
                if any(pgre._is_subkind(old_comp, actor, allowed) for allowed in old_actors):
                    continue
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{actor}" may now {action}, '
                    f'which the old constitution on line {old_clauses[0][1]} did not allow.'
                )
    for verb, old_rules in old_comp.authority_rules.items():
        old_allows = [rule for rule in old_rules if rule.kind == "allow"]
        old_only = [rule for rule in old_rules if rule.kind == "only"]
        new_rules = new_comp.authority_rules.get(verb, ())
        new_only = [rule for rule in new_rules if rule.kind == "only"]
        if old_only and not old_allows and verb not in new_directives.nobody_actions:
            for allow_rule in new_rules:
                if allow_rule.kind != "allow" or allow_rule.cond_text:
                    continue
                grant_kind = allow_rule.actor_kind
                if grant_kind is None and allow_rule.actor_name is not None:
                    named_actor = getattr(new_comp.names, "all", {}).get(allow_rule.actor_name)
                    if isinstance(named_actor, list):
                        named_actor = named_actor[0] if named_actor else None
                    if named_actor is not None:
                        grant_kind = named_actor[1]
                if grant_kind is None:
                    reasons.append(
                        f'The proposed amendment cannot be proved to preserve the authority ceiling for "{verb}"; the actor in its new allow rule has no checkable kind.'
                    )
                    continue
                newly_allowed = []
                candidates = (
                    [grant_kind]
                    if allow_rule.actor_name is not None
                    else [
                        actor_kind
                        for actor_kind in new_comp.kinds
                        if pgre._is_subkind(new_comp, actor_kind, grant_kind)
                    ]
                )
                for actor_kind in candidates:
                    if not pgre._is_subkind(new_comp, actor_kind, grant_kind):
                        continue
                    if not any(
                        pgre._is_subkind(new_comp, actor_kind, only_kind)
                        for only_rule in new_only
                        if not only_rule.cond_text
                        for only_kind in only_rule.actor_kinds
                    ):
                        continue
                    if any(
                        pgre._is_subkind(old_comp, actor_kind, only_kind)
                        for only_rule in old_only
                        if not only_rule.cond_text
                        for only_kind in only_rule.actor_kinds
                    ):
                        continue
                    newly_allowed.append(actor_kind)
                if newly_allowed:
                    actors = ", ".join(sorted(newly_allowed))
                    reasons.append(
                        f'The proposed amendment weakens the constitution: adding an allow rule for "{actors}" makes them eligible under the old "Only" ceiling for "{verb}".'
                    )
        if not old_allows or verb in new_directives.nobody_actions:
            continue
        for rule in new_rules:
            if rule.kind != "allow":
                continue
            preserved = False
            for old_rule in old_allows:
                if old_rule.actor_kind is not None and not same_hierarchy(old_rule.actor_kind):
                    continue
                if rule.text.strip().casefold() == old_rule.text.strip().casefold():
                    preserved = True
                    break
                if rule.cond_text != old_rule.cond_text:
                    continue
                if rule.actor_name is not None or old_rule.actor_name is not None:
                    continue
                if rule.actor_kind is None or old_rule.actor_kind is None:
                    continue
                if not same_hierarchy(rule.actor_kind):
                    continue
                if pgre._is_subkind(old_comp, rule.actor_kind, old_rule.actor_kind):
                    preserved = True
                    break
            if not preserved:
                reasons.append(
                    f'The proposed amendment cannot be proved to preserve the authority ceiling for "{verb}"; '
                    f'its rule on line {rule.line.number} adds or changes an allowed actor.'
                )
    return not reasons, reasons


def check_loaded_constitution(unit):
    if not getattr(unit, "is_constitution", False):
        return True, None
    if not getattr(unit, "constitution_declared", False):
        return False, 'The pinned root chapter must begin with "This chapter is a constitution.".'
    return True, None


def authority_extension_violations(rules, procedures=(), constitution_units=(), mutates_world=None):
    if not constitution_units:
        return []
    errors = []
    root_units = set(constitution_units)
    governed = {verb for verb, entries in rules.items()
                if any(getattr(rule, "is_constitution", False) for rule in entries)}
    for verb, entries in rules.items():
        root = [rule for rule in entries if getattr(rule, "is_constitution", False)]
        if not root:
            continue
        additions = [rule for rule in entries if not getattr(rule, "is_constitution", False)
                     and rule.kind in ("only", "allow")]
        if additions:
            rule = additions[0]
            errors.append((rule.line, f'The rule on line {rule.line.number} gives "{verb}" an additional authority outside the constitution.'))
    for proc in procedures:
        if proc.unit in root_units:
            continue
        changes_world = (mutates_world(proc) if mutates_world is not None
                         and hasattr(proc, "verb") else False)
        if not changes_world and getattr(proc, "may_be_rewritten", False):
            changes_world = bool(getattr(proc, "changes_only", None))
        has_external_effect = bool(proc.actual_effects) or bool(proc.actual_unmocked_effects)
        has_external_read = getattr(proc, "actual_reads_external", None) is not None
        can_wait = getattr(proc, "actual_waits", None) is not None
        can_end = getattr(proc, "actual_ends", None) is not None
        asks_user = getattr(proc, "actual_asks_user", None) is not None
        if not (has_external_effect or has_external_read or can_wait or can_end or asks_user or changes_world):
            continue
        action = getattr(proc, "verb", getattr(proc, "name", "unnamed calculation"))
        if action in governed:
            continue
        line = proc.line
        errors.append((line, f'"{action.capitalize()}" changes state or uses an external effect but has no authority rule in the constitution.'))
    return errors


def non_weakening(old_source, new_source):
    return check_constitution_non_weakening(old_source, new_source)
