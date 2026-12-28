from __future__ import annotations

from . import _policy_syntax
from ._patch_proof import (
    PatchAtom,
    SPatchApply,
    SPatchValue,
    SSnapshotCapture,
    SSnapshotRead,
    SSnapshotRestore,
    SPatchWorldSame,
)

SNAPSHOT = "\0world snapshot"
PATCH = "\0world patch"


def expression_ahead(compiler, sentence):
    return bool(_expression_form(compiler, sentence))


def condition_ahead(compiler, sentence):
    return _expression_form(compiler, sentence) in ("same", "same_snapshots")


def expression(compiler, sentence):
    form = _expression_form(compiler, sentence)
    if form is None:
        return None
    from .compiler import Expr, SUnknown
    line = sentence.line
    world_id = _world_id(compiler)
    if form == "capture":
        for _ in range(5):
            sentence.next()
        expr = Expr(SNAPSHOT, lambda env: _capture(env.world))
        expr.sym = SSnapshotCapture(_capture_slot(compiler, line), world_id, line)
        expr.key = ("snapshot", _capture_slot(compiler, line))
        expr.text = "a snapshot of the world"
        return expr
    if form == "diff":
        _rewinds(compiler, line, "A patch can't be made")
        for _ in range(3):
            sentence.next()
        before = compiler.primary(sentence)
        if before.type != SNAPSHOT:
            sentence.fail(f"The differences start from a {SNAPSHOT}, not {compiler.describe(before.type)}.")
        sentence.expect_word("to")
        if sentence.at_words("the", "world"):
            sentence.expect_word("the")
            sentence.expect_word("world")
            before_fn = before.fn
            expr = Expr(PATCH, lambda env, before_fn=before_fn: _differences(before_fn(env), _capture(env.world)))
            expr.text = "the differences from " + before.text + " to the world"
        else:
            after = compiler.primary(sentence)
            _need_type(compiler, sentence, after, SNAPSHOT)
            before_fn, after_fn = before.fn, after.fn
            expr = Expr(PATCH, lambda env, before_fn=before_fn, after_fn=after_fn: _differences(before_fn(env), after_fn(env)))
            expr.text = "the differences from " + before.text + " to " + after.text
        expr.key = ("patch", _patch_slot(compiler, line))
        expr.sym = SPatchValue(expr.key[1], expr.key[1], world_id, None, True, line,
                               before.key[1] if before.key and before.key[0] == "var" else None)
        return expr
    if form == "summary":
        _reject_protected_world(compiler, sentence)
        for _ in range(3):
            sentence.next()
        patch = compiler.primary(sentence)
        _need_type(compiler, sentence, patch, PATCH)
        patch_fn = patch.fn
        expr = Expr("text", lambda env, patch_fn=patch_fn: _summary(patch_fn(env)))
        expr.sym = SUnknown("text", "a redacted patch summary")
        expr.text = "the summary of " + patch.text
        return expr
    if form == "same":
        _reject_protected_world(compiler, sentence)
        for _ in range(6):
            sentence.next()
        snapshot = compiler.primary(sentence)
        _need_type(compiler, sentence, snapshot, SNAPSHOT)
        snap_fn = snapshot.fn
        expr = Expr("yes or no", lambda env, snap_fn=snap_fn: _capture(env.world) == snap_fn(env))
        slot = snapshot.key[1] if snapshot.key and snapshot.key[0] == "var" else None
        expr.sym = SPatchWorldSame(world_id, slot, line)
        expr.text = "the world is the same as " + snapshot.text
        return expr
    if form == "same_snapshots":
        _reject_protected_world(compiler, sentence)
        left = compiler.primary(sentence)
        _need_type(compiler, sentence, left, SNAPSHOT)
        for word in ("is", "the", "same", "as"):
            sentence.expect_word(word)
        right = compiler.primary(sentence)
        _need_type(compiler, sentence, right, SNAPSHOT)
        left_fn, right_fn = left.fn, right.fn
        expr = Expr("yes or no", lambda env, left_fn=left_fn, right_fn=right_fn: left_fn(env) == right_fn(env))
        left_slot = left.key[1] if left.key and left.key[0] == "var" else None
        right_slot = right.key[1] if right.key and right.key[0] == "var" else None
        expr.sym = SPatchWorldSame(("held-world", left_slot), right_slot, line) if left_slot and right_slot else SUnknown("yes or no", "held world comparison")
        expr.text = left.text + " is the same as " + right.text
        return expr
    if form == "field":
        return _field_read(compiler, sentence)
    return None


def statement_ahead(compiler, sentence):
    if sentence.at_words("restore", "the", "world", "to"):
        binding = _matching_binding(compiler, sentence, 4, SNAPSHOT)
        if binding is None:
            return "restore" not in compiler.procs
        return _ends_after(sentence, 4 + binding[1], ())
    if sentence.at_word("apply"):
        binding = _matching_binding(compiler, sentence, 1, PATCH)
        if binding is None:
            return False
        after_patch = 1 + binding[1]
        if _ends_after(sentence, after_patch, ("to", "the", "world")):
            return True
        if sentence.peek(after_patch).is_word("to"):
            target = _matching_binding(compiler, sentence, after_patch + 1, SNAPSHOT)
            return target is not None and _ends_after(sentence, after_patch + 1 + target[1], ())
        return False
    if sentence.at_word("reverse"):
        binding = _matching_binding(compiler, sentence, 1, PATCH)
        if binding is None:
            return False
        after_patch = 1 + binding[1]
        if _ends_after(sentence, after_patch, ("on", "the", "world")):
            return True
        if sentence.peek(after_patch).is_word("on"):
            target = _matching_binding(compiler, sentence, after_patch + 1, SNAPSHOT)
            return target is not None and _ends_after(sentence, after_patch + 1 + target[1], ())
        return False
    return False

def statement(compiler, sentence):
    line = sentence.line
    _policy_syntax.check_pc_mutation(compiler, sentence, False, "the world")
    if sentence.at_words("restore", "the", "world", "to"):
        _rewinds(compiler, line, "The world can't be restored")
        for _ in range(4):
            sentence.next()
        snapshot = compiler.primary(sentence)
        _need_type(compiler, sentence, snapshot, SNAPSHOT)
        compiler.end(sentence)
        _require_authority(compiler, sentence)
        snapshot_fn = snapshot.fn
        snapshot_slot = snapshot.key[1] if snapshot.key and snapshot.key[0] == "var" else None
        world_id = _world_id(compiler)
        authority_key = _authority_key(compiler)
        authorize_atom = _authorizer(compiler)

        def run(env):
            snap = snapshot_fn(env)
            from . import _snapshots
            from . import _retention
            _retention.validate_restore(env.world, snap.retention_guard)
            from . import _patches
            current = _snapshots.capture(env.world)
            changes = _patches.differences(snap, current)
            registry = dict(current._entity_refs)
            for serial, thing in snap._entity_refs:
                registry.setdefault(serial, thing)
            for change in changes.changes:
                reverse = _patches.Change(change.section, change.owner, change.key, change.after, change.before)
                action = "create" if reverse.before is _patches.MISSING else "remove" if reverse.after is _patches.MISSING else "set"
                if reverse.section == "removed":
                    action = "remove" if reverse.after else "create"
                target = registry.get(change.owner) if change.section in ("thing", "field", "mark", "removed") else env.world
                if not authorize_atom(env.world, target, (change.section, change.key), action, reverse):
                    return _restore_refused()
            _snapshots.restore(env.world, snap, authorize=lambda world: bool(_retention.validate_restore(world, snap.retention_guard) is None))

        step = compiler.changing(run)
        step.sym = SSnapshotRestore(snapshot_slot, world_id, authority_key, line)
        _invalidate_world_narrowing(compiler)
        _record_world_effects(compiler)
        return step
    if sentence.at_words("apply"):
        sentence.next()
        patch = compiler.primary(sentence)
        _need_type(compiler, sentence, patch, PATCH)
        sentence.expect_word("to")
        if sentence.at_words("the", "world"):
            sentence.expect_word("the")
            sentence.expect_word("world")
            compiler.end(sentence)
            _require_authority(compiler, sentence)
            return _patch_step(compiler, line, patch, inverse=False)
        target = compiler.primary(sentence)
        _need_type(compiler, sentence, target, SNAPSHOT)
        compiler.end(sentence)
        _require_authority(compiler, sentence)
        return _patch_step(compiler, line, patch, inverse=False, target_snapshot=target, sentence=sentence)
    if sentence.at_words("reverse"):
        sentence.next()
        patch = compiler.primary(sentence)
        _need_type(compiler, sentence, patch, PATCH)
        sentence.expect_word("on")
        if sentence.at_words("the", "world"):
            sentence.expect_word("the")
            sentence.expect_word("world")
            compiler.end(sentence)
            _require_authority(compiler, sentence)
            return _patch_step(compiler, line, patch, inverse=True)
        target = compiler.primary(sentence)
        _need_type(compiler, sentence, target, SNAPSHOT)
        compiler.end(sentence)
        _require_authority(compiler, sentence)
        return _patch_step(compiler, line, patch, inverse=True, target_snapshot=target, sentence=sentence)
    return None


def _expression_form(compiler, sentence):
    if sentence.at_words("a", "snapshot", "of", "the", "world"):
        return "capture"
    if (sentence.at_words("the", "differences", "from") or
            sentence.at_words("the", "changes", "from")):
        offset = 3
        binding = _matching_binding(compiler, sentence, offset, SNAPSHOT)
        if binding is not None:
            after_first = offset + binding[1]
            if _ends_after(sentence, after_first, ("to", "the", "world")):
                return "diff"
            if sentence.peek(after_first).is_word("to"):
                second = _matching_binding(compiler, sentence, after_first + 1, SNAPSHOT)
                if second is not None and _ends_after(sentence, after_first + 1 + second[1], ()):
                    return "diff"
    if sentence.at_words("the", "summary", "of") and _matching_binding(compiler, sentence, 3, PATCH):
        return "summary"
    if sentence.at_words("the", "world", "is", "the", "same", "as") and _matching_binding(compiler, sentence, 6, SNAPSHOT):
        return "same"
    first_snap = _matching_binding(compiler, sentence, 0, SNAPSHOT)
    if first_snap is not None:
        after_left = first_snap[1]
        if all(sentence.peek(after_left + offset).is_word(word)
               for offset, word in enumerate(("is", "the", "same", "as"))):
            right_snap = _matching_binding(compiler, sentence, after_left + 4, SNAPSHOT)
            if right_snap is not None and _ends_after(sentence, after_left + 4 + right_snap[1], ()):
                return "same_snapshots"
    if sentence.at_word("the") and _field_phrase_ahead(compiler, sentence):
        return "field"
    return None


def _matching_binding(compiler, sentence, offset, expected):
    from .compiler import Sentence
    probe = Sentence(sentence.line, list(sentence.toks))
    probe.i = sentence.i
    match = compiler.match_words(probe, compiler.scope.visible(), offset)
    if match is None:
        return None
    binding = compiler.scope.find(match[0])
    if binding is None or binding.type != expected:
        return None
    return binding, match[1]


def _ends_after(sentence, offset, words):
    probe = sentence.i + offset
    actual = [token for token in sentence.toks[probe:] if token.kind == "WORD"]
    return tuple(token.low for token in actual) == words


def _field_phrase_ahead(compiler, sentence):
    tokens = sentence.toks
    start = sentence.i + 1
    of_index = next((i for i in range(start, len(tokens)) if tokens[i].is_word("of")), None)
    in_index = next((i for i in range((of_index or len(tokens)), len(tokens)) if tokens[i].is_word("in")), None)
    if of_index is None or in_index is None or of_index == start:
        return False
    probe = type(sentence)(sentence.line, list(tokens))
    probe.i = sentence.i
    match = _matching_binding(compiler, probe, in_index - sentence.i + 1, SNAPSHOT)
    return match is not None and _ends_after(probe, in_index - sentence.i + 1 + match[1], ())



def _field_read(compiler, sentence):
    from .compiler import Expr
    from ._patch_proof import PatchAtom, SSnapshotRead
    line = sentence.line
    sentence.next()
    field_tokens = []
    while not sentence.at_end() and not sentence.at_word("of"):
        field_tokens.append(sentence.next())
    if not field_tokens:
        sentence.fail("Name the stored field to read from the snapshot.")
    sentence.expect_word("of")
    owner = compiler.primary(sentence)
    if owner.type not in compiler.kinds:
        sentence.fail("A frozen field query names one world thing.")
    sentence.expect_word("in")
    snapshot = compiler.primary(sentence)
    _need_type(compiler, sentence, snapshot, SNAPSHOT)
    compiler.end(sentence)
    kind = compiler.kinds[owner.type]
    field_name = " ".join(token.low for token in field_tokens)
    if field_name not in kind.fields:
        sentence.fail(f'"{field_name}" is not a stored field of {kind.word}.')
    if field_name in kind.private_fields:
        sentence.fail(f'Snapshot reads of private {kind.word}\'s {field_name} are not allowed.')
    value_type = kind.fields[field_name]
    if (compiler.base_prim(value_type) not in ("number", "money", "text", "percent", "yes or no", "date", "time")
            and value_type not in compiler.choice_sets):
        sentence.fail(f'Snapshot reads of {compiler.describe(value_type)} are not supported yet.')
    expr = compiler.member_expr(owner, field_name)
    snapshot_fn, owner_fn = snapshot.fn, owner.fn
    expr.fn = lambda env, snapshot_fn=snapshot_fn, owner_fn=owner_fn, field_name=field_name: _read(
        snapshot_fn(env), owner_fn(env), field_name)
    expr.text = f'the {field_name} of {owner.text} in {snapshot.text}'
    expr.span = (field_tokens[0].col, sentence.prev_end(field_tokens[0].col))
    if expr.protected:
        sentence.fail_span("A snapshot field may contain protected information and cannot be read here.",
                            expr.span, teach="privacy")
    snapshot_slot = snapshot.key[1] if snapshot.key and snapshot.key[0] == "var" else None
    owner_id = owner.key[1] if owner.key and owner.key[0] == "thing" else None
    expr.sym = SSnapshotRead(snapshot_slot, PatchAtom("field", owner_id, field_name, None, None), line)
    return expr


def _reject_protected_world(compiler, sentence):
    if _world_has_protected_data(compiler):
        sentence.fail("Whole-world comparisons and summaries cannot be used when protected data may be present.",
                      teach="privacy")


def _world_has_protected_data(compiler):
    if getattr(getattr(compiler, "page_privacy", None), "potentially_sensitive", False):
        return True
    for kind_name, kind in compiler.kinds.items():
        if kind_name.startswith("\0"):
            continue
        if kind.private_fields or compiler.forgettable_fields(kind_name):
            return True
        if any(field_type not in (SNAPSHOT, PATCH) and compiler.type_contains_protected(field_type)
               for field_type in kind.fields.values()):
            return True
    for choice_name, choice_set in compiler.choice_sets.items():
        if any(choice_set.private_fields.values()) or compiler.type_contains_protected(choice_name):
            return True
    for binding in compiler.globals.names.values():
        if binding.type in (SNAPSHOT, PATCH):
            continue
        if binding.protected or compiler.type_contains_protected(binding.type):
            return True
    return False

def _need_type(compiler, sentence, value, expected):
    if value.type != expected:
        made = ('Take one with "Let saved be a snapshot of the world."' if expected == SNAPSHOT else
                'Make one with "Let patch be the differences from saved to the world."')
        sentence.fail(f'This sentence needs a {expected.lstrip(chr(0))}, but {value.text} is '
                      f'{compiler.describe(value.type)}.', hint=made)


def _require_authority(compiler, sentence):
    verb = compiler.verb
    if verb is None:
        return
    if verb.changes_only is None:
        sentence.fail('This verb needs "This verb changes only ..." before it can apply a patch.')
    for target in verb.changes_only:
        if target[0] != "field" or target[1] not in compiler.kinds or target[3] is not None:
            sentence.fail("Snapshot changes need an each-kind, public stored-field target.")
        kind = compiler.kinds[target[1]]
        if target[2] in kind.private_fields:
            sentence.fail("Snapshot changes cannot target a private field.")
        def fail_span(message, span=None, teach=None):
            sentence.fail(message, teach=teach or "promise_form")
        writer_kinds = tuple(compiler.kinds[name] for name in compiler.ancestors(kind.name)
                             if name in compiler.kinds)
        article = "an" if kind.word[:1].casefold() in "aeiou" else "a"
        compiler.writer_guard.authorize(writer_kinds, target[2], compiler.unit, verb,
                                        f"{article} {kind.word}'s {target[2]}", None, fail_span)


def _invalidate_world_narrowing(compiler):
    compiler.forget_after_verb()
    for slot, binding in compiler.globals.names.items():
        if not binding.fixed:
            compiler.forget(("var", slot))


def _record_world_effects(compiler):
    verb = compiler.verb
    targets = verb.changes_only if verb is not None else None
    if targets is None:
        targets = tuple(("field", kind_name, field_name, None)
                        for kind_name, kind in compiler.kinds.items()
                        if not kind_name.startswith("\0")
                        for field_name in kind.fields if field_name not in kind.private_fields)
    for target in targets:
        if target[0] == "field":
            compiler.affects("set", ("field", target[1], target[2], target[3]))
    if verb is None:
        for binding in compiler.globals.names.values():
            if binding.fixed or binding.type in (SNAPSHOT, PATCH):
                continue
            compiler.affects("set", ("var", binding), binding)

def _kind_has_private_fields(compiler, kind_name):
    for ancestor in compiler.ancestors(kind_name):
        kind = compiler.kinds.get(ancestor)
        if kind is not None and kind.private_fields:
            return True
    return bool(compiler.forgettable_fields(kind_name))


def _authorizer(compiler):
    guard = compiler.writer_guard
    unit = compiler.unit
    verb = compiler.verb

    def authorize(world, target, key, action, change):
        if world.model_tainted or world.actor_stack:
            return False
        if target is None or action not in ("set", "create", "remove") or not isinstance(key, tuple) or len(key) != 2:
            return False
        section, item_key = key
        from .runtime import Thing
        if section == "field":
            if not isinstance(target, Thing):
                return False
            kind = compiler.kinds.get(target.kind)
            if kind is None or item_key not in kind.fields or item_key in kind.private_fields:
                return False
            writer_kinds = tuple(compiler.kinds[name] for name in compiler.ancestors(kind.name)
                                 if name in compiler.kinds)
            if guard.check(writer_kinds, item_key, unit, verb) is not None:
                return False
            if verb is None:
                return True
            if verb.changes_only is None:
                return False
            return compiler._target_covers(verb.changes_only, ("field", target.kind, item_key, None))
        if verb is not None:
            return False
        if section in ("thing", "removed", "mark"):
            if not isinstance(target, Thing):
                return False
            if target.kind.startswith("\0") or target.kind not in compiler.kinds:
                return False
            if _kind_has_private_fields(compiler, target.kind):
                return False
            return True
        if section in ("order", "made"):
            if target is not world or not isinstance(item_key, str):
                return False
            if item_key.startswith("\0") or item_key not in compiler.kinds:
                return False
            return not _kind_has_private_fields(compiler, item_key)
        if section == "named":
            return target is world and isinstance(item_key, str) and not item_key.startswith("\0")
        if section == "globals":
            if target is not world or not isinstance(item_key, str) or item_key.startswith("\0"):
                return False
            binding = compiler.globals.names.get(item_key)
            if binding is not None and (binding.protected or compiler.type_contains_protected(binding.type)):
                return False
            return True
        return False

    return authorize


def _rewinds(compiler, line, refusal):
    if not hasattr(compiler, "snapshot_rewinds"):
        compiler.snapshot_rewinds = []
    compiler.snapshot_rewinds.append((line, refusal))


def check_reactions(compiler):
    reactions = [effects for _, effects in compiler.reaction_effects]
    reactions += compiler.keeper_effects + compiler.settled_effects
    rewinds = getattr(compiler, "snapshot_rewinds", ())
    if not reactions or not rewinds:
        return
    from .lexer import EnglishError
    line, refusal = rewinds[0]
    declared = getattr(reactions[0], "line", None)
    where = f" (line {declared.number})" if declared is not None else ""
    raise EnglishError(
        f'{refusal} in a program with "Whenever" or "Keep"{where}: what those sentences keep up to date '
        "would no longer match the values put back.",
        line, teach="rewind", hint='To take back one action, do it as a step, "Do as a step called "pay":", and '
                                   'write "Undo the step called "pay"."',
    )


def _restore_refused():
    from .lexer import EnglishError
    raise EnglishError("This snapshot can't be put back here: what changed since includes something a sentence "
                       "written here may not change, such as a private property or one that only certain verbs "
                       "may change.", stage="run", recoverable=True, teach=None)


def _patch_step(compiler, line, patch, inverse, target_snapshot=None, sentence=None):
    from . import _patches
    _rewinds(compiler, line, "A patch can't be applied")
    patch_fn = patch.fn
    authorize = _authorizer(compiler)
    patch_slot = patch.key[1] if patch.key and patch.key[0] == "var" else patch.sym

    if target_snapshot is not None:
        if not (target_snapshot.key and target_snapshot.key[0] == "var"):
            sentence.fail("Name a held world snapshot variable to patch.", teach="names")
        target_slot = target_snapshot.key[1]
        target_binding = compiler.scope.find(target_snapshot.text) or compiler.scope.names.get(target_slot)
        if target_binding is not None and target_binding.fixed:
            sentence.fail(f'"{target_binding.name}" is fixed and cannot be patched in place.', teach="changeable")
        target_fn = target_snapshot.fn

        def run(env):
            value = patch_fn(env)
            selected = _patches.reverse(value) if inverse else value
            updated = _patches.apply_to_snapshot(env.world, target_fn(env), selected, authorize=authorize)
            env.set(target_slot, updated)

        step = compiler.changing(run)
        if target_binding is not None:
            compiler.affects("set", ("var", target_binding), target_binding)
        compiler.forget(("var", target_slot))
        step.sym = SPatchApply(patch_slot, ("held-world", target_slot), None, inverse, True, True,
                               _authority_key(compiler), "patch conflict", line)
        return step

    def run(env):
        value = patch_fn(env)
        selected = _patches.reverse(value) if inverse else value
        _patches.apply(env.world, selected, authorize=authorize)

    step = compiler.changing(run)
    step.sym = SPatchApply(patch_slot, _world_id(compiler), None, inverse, True, True,
                           _authority_key(compiler), "patch conflict", line)
    _invalidate_world_narrowing(compiler)
    _record_world_effects(compiler)
    return step


def _capture(world):
    from ._snapshots import capture
    return capture(world)

def _differences(before, after):
    from ._patches import differences
    return differences(before, after)


def _summary(patch):
    from ._patches import summary
    return summary(patch)


def _read(snapshot, owner, field):
    from ._snapshots import read
    return read(snapshot, owner, field)


def _world_id(compiler):
    path = getattr(compiler.main, "path", None) or getattr(compiler.main, "name", None)
    return ("program-world", str(path) if path is not None else "anonymous")


def _capture_slot(compiler, line):
    return ("snapshot-capture", _world_id(compiler), line.number)


def _patch_slot(compiler, line):
    return ("patch-value", _world_id(compiler), line.number)


def _authority_key(compiler):
    if compiler.structured is None and not compiler.writer_guard.rules:
        return None
    verb = getattr(compiler.verb, "verb", None) or "program"
    rules = tuple(sorted((rule.owner, rule.field, rule.verb, str(getattr(rule.unit, "name", "")))
                         for rule in compiler.writer_guard.rules.values()))
    proc = compiler.verb
    frame = tuple((target[0], target[1], target[2], repr(target[3])) for target in
                  (proc.changes_only or ())) if proc is not None else ()
    return ("writer-guard", str(getattr(compiler.unit, "path", None) or compiler.unit.name), verb, rules, frame)
