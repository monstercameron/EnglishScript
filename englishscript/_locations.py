from __future__ import annotations

import asyncio
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import date
from fractions import Fraction

from ._residency import (
    TransferAdapter,
    _check_schema_supported,
    _close_schema,
    _freeze_schema,
    _nested_kinds,
)
from . import _private_flow as private_flow
from . import _running_place, _tries
from .lexer import EnglishError
from .runtime import ESMap, ESSet, Env, Pause, RecordValue, TaggedValue, Thing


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


def _place_name(tokens):
    values = list(tokens)
    if values and values[0].is_word("the"):
        values = values[1:]
    if not values or any(token.kind != "WORD" for token in values):
        return None
    return " ".join(token.text.casefold() for token in values).strip()


def _resolve_kind(c, line, tokens):
    if not tokens:
        return None
    stream = _sentence(line, tokens)
    kind = c.read_kind(stream)
    if stream.peek().kind != "END":
        return None
    return kind


def _ends_with(tokens, words):
    if len(tokens) < len(words):
        return False
    return all(tok.kind == "WORD" and tok.low == word for tok, word in zip(tokens[-len(words):], words))


def _ensure_state(c):
    if not hasattr(c, "location_specs"):
        c.location_specs = {}
        c.location_crossing_syms = {}
        c.location_places = []
        c.location_stack = []
        c.location_crossing_stack = []
        c.location_crossings = []
        c.location_verb_touches = {}
        c.location_workout_touches = {}
        c.location_call_edges = []
        c.location_workout_edges = []
        c.location_open_calls = []
        c.location_open_blocks = {}
        c.location_open_crossings = []
        c.location_reaction_homes = {}
        c.location_blocks_met = []
        c.location_verb_last_place = {}
        c.location_verb_entry_place = {}
        c.location_verb_crosses = {}
        c.location_return_locks = {}
        c.location_expr_locks = {}
        c.location_binding_locks = {}
        c.try_outage_depth = 0
        c.location_crossing_seq = {}
        c.location_used = {}
        c.location_has_wait_crossings = False


def _register_place(c, place: str):
    _ensure_state(c)
    if place not in c.location_places:
        c.location_places.append(place)


def has_never_leave_rules(c) -> bool:
    specs = getattr(c, "location_specs", None)
    return bool(specs and any(spec["never_leave"] for spec in specs.values()))


def declaration_ahead(c, s) -> bool:
    tokens = _tokens(s.line)
    if s.line.terminator != "." or s.line.indent != 0 or c.scope is not c.globals:
        return False
    if not tokens or not tokens[0].is_word("a", "an"):
        return False
    if any(tok.is_word("when", "if", "unless") for tok in tokens):
        return False
    if _ends_with(tokens, ("for", "a", "transfer", "plan")) or _ends_with(tokens, ("in", "a", "transfer", "plan")):
        return False
    for marker_words in (("lives", "on"), ("may", "never", "leave")):
        at = _marker(tokens, marker_words)
        if at is None or at <= 1 or at + len(marker_words) >= len(tokens):
            continue
        place = _place_name(tokens[at + len(marker_words):])
        if place is None:
            continue
        try:
            if _resolve_kind(c, s.line, tokens[1:at]) is not None:
                return True
        except Exception:
            continue
    return False


def declaration(c, s):
    _ensure_state(c)
    tokens = _tokens(s.line)
    lives = _marker(tokens, ("lives", "on"))
    never = _marker(tokens, ("may", "never", "leave"))
    marker = lives if lives is not None else never
    kind = _resolve_kind(c, s.line, tokens[1:marker])
    if kind is None:
        s.fail("A location rule must name one known kind.", tokens[0])
    if lives is not None:
        place = _place_name(tokens[lives + 2:])
        if place is None:
            s.fail('After "lives on" name one place.', tokens[lives])
        existing = c.location_specs.get(kind.name)
        if existing is not None:
            if existing["place"] != place:
                s.fail(f'"{c.word_of(kind.name)}" already lives on the {existing["place"]}.', tokens[0])
            if existing["explicit_lives"]:
                s.fail(f'"{c.word_of(kind.name)}" already has a "lives on" declaration.', tokens[0])
            existing["explicit_lives"] = True
            return None
        for anc in c.ancestors(kind.name):
            if anc != kind.name and anc in c.location_specs and c.location_specs[anc]["place"] != place:
                s.fail(
                    f'"{c.word_of(kind.name)}" cannot live on {place} because its parent "{c.word_of(anc)}" lives on {c.location_specs[anc]["place"]}.',
                    tokens[0],
                )
        c.location_specs[kind.name] = {
            "place": place,
            "never_leave": False,
            "explicit_lives": True,
            "line": s.line,
        }
        _register_place(c, place)
        return None
    place = _place_name(tokens[never + 3:])
    if place is None:
        s.fail('After "may never leave" name one place.', tokens[never])
    _refuse_after_use(c, s, kind, tokens[never])
    existing = c.location_specs.get(kind.name)
    if existing is not None:
        if existing["place"] != place:
            s.fail(
                f'"{c.word_of(kind.name)}" lives on the {existing["place"]}, so "may never leave" must name the {existing["place"]}.',
                tokens[never],
            )
        if existing["never_leave"]:
            s.fail(f'"{c.word_of(kind.name)}" already has a "may never leave" rule.', tokens[never])
        existing["never_leave"] = True
    else:
        c.location_specs[kind.name] = {
            "place": place,
            "never_leave": True,
            "explicit_lives": False,
            "line": s.line,
        }
    _register_place(c, place)
    return None


def _note_type(c, type_key, line):
    """Remember where a kind of value is first used: what may never leave has to be said before that."""
    if getattr(c, "rule_for", None) is None or getattr(c, "location_stack", None):
        _ensure_state(c)
        c.location_used.setdefault(type_key, line)


def _kinds_within(c, type_key, seen=None):
    """The kinds of the things that a value of this type can lead to."""
    seen = set() if seen is None else seen
    for kind_name in _nested_kinds(c, type_key):
        if kind_name not in seen:
            seen.update(c.ancestors(kind_name))
            for each in c.ancestors(kind_name):
                for inner in (c.kinds[each].fields.values() if each in c.kinds else ()):
                    _kinds_within(c, inner, seen)
    return seen


def _refuse_after_use(c, s, kind, tok):
    from .compiler import article
    from .linter import chapter_file

    for type_key, line in c.location_used.items():
        if kind.name in _kinds_within(c, type_key):
            file = chapter_file(line)
            s.fail(
                f'This has to come before line {line.number}{f" of {file}" if file else ""}, which already uses '
                f'"{c.word_of(kind.name)}": what was written before the rule isn\'t held to it.', tok,
                hint=f'Put it right after the sentence that describes {article(c.word_of(kind.name))}.', teach="privacy")


def _held_back_among(c, kind_name: str):
    """The narrower kinds of this one that may never leave a place: a value of this kind may be one of them."""
    return [(name, spec["place"]) for name, spec in getattr(c, "location_specs", {}).items()
            if spec["never_leave"] and name != kind_name and kind_name in c.ancestors(name)]


def is_one_named_thing(expr) -> bool:
    """A thing said by its name is exactly of its own kind, never of a narrower one."""
    return expr.key is not None and expr.key[0] == "thing"


def _kind_residence(c, kind_name: str):
    specs = getattr(c, "location_specs", None)
    if not specs:
        return None, False
    place = None
    never_leave = False
    for anc in c.ancestors(kind_name):
        spec = specs.get(anc)
        if spec is not None:
            place = spec["place"]
            never_leave = never_leave or spec["never_leave"]
    return place, never_leave


def is_never_leave_kind(c, kind_name: str) -> bool:
    return never_leave_place(c, kind_name) is not None


def never_leave_place(c, kind_name: str, exact=False) -> str | None:
    """The place that a value of this kind, or a narrower kind it may be, may never leave. `exact` rules narrower
    kinds out."""
    place, never = _kind_residence(c, kind_name)
    if never or exact:
        return place if never else None
    return next((held for _, held in _held_back_among(c, kind_name)), None)


def type_locks(c, type_key: str, exact=False) -> frozenset[tuple[str, str, bool]]:
    specs = getattr(c, "location_specs", None)
    if not specs:
        return frozenset()
    found = set()
    seen = set()

    def walk(t):
        for kind_name in _nested_kinds(c, t):
            if kind_name in seen:
                continue
            seen.add(kind_name)
            place, never = _kind_residence(c, kind_name)
            K = c.kinds.get(kind_name)
            if place is not None:
                is_mutable = K is not None and not K.is_record
                if never or is_mutable:
                    found.add((kind_name, place, never))
            if not (exact and kind_name == type_key):
                found.update((name, held, True) for name, held in _held_back_among(c, kind_name))
            if K is not None:
                for anc in c.ancestors(kind_name):
                    AK = c.kinds.get(anc)
                    if AK is not None:
                        for ftype in AK.fields.values():
                            walk(ftype)

    walk(type_key)
    return frozenset(found)


def _check_lock_in_place(c, locks, place: str, line, what: str | None = None):
    for kind_name, lock_place, never_leave in sorted(locks):
        if lock_place != place:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            if never_leave:
                detail = (
                    f'"{what}" because it carries data from "{label}", which may never leave the {lock_place}'
                    if what
                    else f'"{label}", which may never leave the {lock_place}'
                )
            else:
                detail = (
                    f'"{what}" because it uses "{label}", which lives on the {lock_place}'
                    if what
                    else f'"{label}", which lives on the {lock_place}'
                )
            raise EnglishError(f"On the {place}, you cannot use {detail}.", line, teach="privacy")


def _check_no_place_never_leave(c, locks, line, what: str | None = None):
    for kind_name, lock_place, never_leave in sorted(locks):
        if never_leave:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            detail = f'"{what}" (from "{label}")' if what else f'"{label}"'
            raise EnglishError(
                f'Outside "On the {lock_place}:", you cannot use {detail} because "{label}" may never leave the {lock_place}.',
                line,
                teach="privacy",
            )


def _record_touch(c, locks, line):
    if not locks:
        return
    _ensure_state(c)
    if c.location_stack:
        _check_lock_in_place(c, locks, c.location_stack[-1], line)
        return
    if getattr(c, "rule_for", None) is not None:
        return
    if getattr(c, "current_reaction_effects", None) is not None:
        home = getattr(c.current_reaction_effects, "home", None)
        _check_no_place_never_leave(c, {lock for lock in locks if lock[1] != home}, line)
        return
    if c.verb is None and c.workout is None:
        _check_no_place_never_leave(c, locks, line)
        return
    if c.verb is not None:
        c.location_verb_touches.setdefault(id(c.verb), []).append((locks, line))
    elif c.workout is not None:
        c.location_workout_touches.setdefault(id(c.workout), []).append((locks, line))


def _get_expr_locks(c, expr) -> frozenset:
    entry = getattr(c, "location_expr_locks", {}).get(id(expr))
    if entry is not None and entry[0] is expr:
        return entry[1]
    return frozenset()


def _set_expr_locks(c, expr, locks: frozenset):
    _ensure_state(c)
    if locks:
        c.location_expr_locks[id(expr)] = (expr, locks)


def _get_binding_locks(c, binding) -> frozenset:
    entry = getattr(c, "location_binding_locks", {}).get(id(binding))
    if entry is not None and entry[0] is binding:
        return entry[1]
    return frozenset()


def _set_binding_locks(c, binding, locks: frozenset):
    _ensure_state(c)
    if locks:
        c.location_binding_locks[id(binding)] = (binding, locks)
    else:
        c.location_binding_locks.pop(id(binding), None)


def propagate_locks(c, target, sources):
    if not getattr(c, "location_specs", None):
        return
    locks = _get_expr_locks(c, target)
    for src in sources:
        if src is None:
            continue
        sl = _get_expr_locks(c, src)
        if sl:
            locks = locks | sl
    if locks:
        _set_expr_locks(c, target, locks)


def propagate_never_leave_locks(c, target, sources):
    if not getattr(c, "location_specs", None):
        return
    locks = _get_expr_locks(c, target)
    for src in sources:
        if src is None:
            continue
        sl = frozenset(item for item in _get_expr_locks(c, src) if item[2])
        if sl:
            locks = locks | sl
    if locks:
        _set_expr_locks(c, target, locks)


def note_expr(c, expr, line):
    _note_type(c, expr.type, line)
    if not getattr(c, "location_specs", None):
        return
    tlocks = type_locks(c, expr.type, is_one_named_thing(expr))
    existing = _get_expr_locks(c, expr)
    combined = existing | tlocks
    if combined:
        _set_expr_locks(c, expr, combined)
        _record_touch(c, combined, line)


def note_kind_use(c, kind_name: str, line):
    _note_type(c, kind_name, line)
    if not getattr(c, "location_specs", None):
        return
    locks = type_locks(c, kind_name)
    if locks:
        _record_touch(c, locks, line)


def check_sink(c, s, expr, sink_name: str, span=None):
    if expr is None or not has_never_leave_rules(c):
        return
    locks = _get_expr_locks(c, expr) | type_locks(c, expr.type)
    for kind_name, lock_place, never_leave in sorted(locks):
        if never_leave:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            s.fail_span(
                f'You cannot send "{label}" (which may never leave the {lock_place}) to {sink_name}.',
                span or expr.span,
                hint="Pass only non-private values instead of data that may never leave its place.",
                teach="privacy",
            )


def note_variable_read(c, binding, expr, line):
    if not getattr(c, "location_specs", None) and not getattr(c, "location_crossing_stack", None):
        return
    _ensure_state(c)
    bl = _get_binding_locks(c, binding) | type_locks(c, binding.type)
    if bl:
        _set_expr_locks(c, expr, _get_expr_locks(c, expr) | bl)
        if c.location_stack:
            _check_lock_in_place(c, bl, c.location_stack[-1], line, what=binding.name)
        else:
            _record_touch(c, bl, line)
    for frame in c.location_crossing_stack:
        if binding.slot in frame.outer_slots and binding.slot not in frame.local_slots:
            frame.reads[binding.slot] = binding


def note_let(c, binding, value_expr, line):
    if not getattr(c, "location_specs", None) and not getattr(c, "location_crossing_stack", None):
        return
    _ensure_state(c)
    locks = _get_expr_locks(c, value_expr) | type_locks(c, binding.type)
    if locks:
        _set_binding_locks(c, binding, locks)
    if c.location_crossing_stack:
        c.location_crossing_stack[-1].local_slots.add(binding.slot)


def note_assignment(c, target_expr, new_expr, value_expr, line):
    if not getattr(c, "location_specs", None) and not getattr(c, "location_crossing_stack", None):
        return
    _ensure_state(c)
    locks = _get_expr_locks(c, new_expr) | _get_expr_locks(c, value_expr)
    rt = target_expr
    while rt.target and rt.target[0] in ("entry", "item"):
        rt = rt.target[1]
    if rt.target and rt.target[0] == "var":
        slot = rt.target[1]
        binding = c.scope.find(slot)
        if binding is not None:
            if locks:
                _set_binding_locks(c, binding, _get_binding_locks(c, binding) | locks)
            for frame in c.location_crossing_stack:
                if slot in frame.outer_slots and slot not in frame.local_slots:
                    frame.writes[slot] = binding
                    for kind_name, lock_place, nl in sorted(locks):
                        if nl and lock_place != frame.from_place:
                            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                            raise EnglishError(
                                f'Cannot send "{binding.name}" back to the {frame.from_place} because it contains data from "{label}", which may never leave the {lock_place}.',
                                line,
                                teach="privacy",
                            )
    elif rt.target and rt.target[0] == "field":
        _, owner, _, K = rt.target
        klocks = type_locks(c, K.name, is_one_named_thing(owner))
        if klocks:
            _record_touch(c, klocks, line)


def note_release(c, s, binding):
    if not getattr(c, "location_specs", None):
        return
    locks = _get_binding_locks(c, binding)
    if not locks:
        return
    current = c.location_stack[-1] if getattr(c, "location_stack", None) else None
    for kind_name, lock_place, never_leave in sorted(locks):
        if never_leave and current != lock_place:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            s.fail(
                f'You can only release a decision derived from "{label}" inside "On the {lock_place}:".',
                s.toks[0],
                teach="privacy",
            )
    _set_binding_locks(c, binding, frozenset())


def check_say(c, s, value_expr):
    if not has_never_leave_rules(c):
        return
    c.check_disclosure_sink(s, value_expr, "Say")


def note_proc_call(c, proc, line):
    _ensure_state(c)
    current = c.location_stack[-1] if c.location_stack else None
    in_reaction = getattr(c, "current_reaction_effects", None) is not None
    c.location_call_edges.append((c.verb, proc, current, c.try_outage_depth > 0, in_reaction, line))


def _note_open_call(c, targets, line):
    _ensure_state(c)
    current = c.location_stack[-1] if c.location_stack else None
    c.location_open_calls.append((c.verb, targets, current, c.try_outage_depth > 0, line))


def note_perform(c, value, line):
    """"Perform" of a verb that isn't known here: once every block is read, it may be any verb given to it."""
    from ._e5_integrity import _compatible_targets
    owner = c.workout or c.verb

    def targets():
        given = c.passed_verbs.ever_given(c, owner, value.verb_binding) if value.verb_binding is not None else ()
        return given or _compatible_targets(c, value.type)
    _note_open_call(c, targets, line)


def note_ability_call(c, ability, verb_name, line):
    _note_open_call(c, lambda: [provider.verbs[verb_name] for key, provider in c.providers.items()
                                if key[1] == ability and verb_name in provider.verbs], line)


def note_reaction(c, body_of, kind_names):
    """The place a reaction runs on: the home of what it watches."""
    homes = {_kind_residence(c, name)[0] for name in kind_names}
    home = homes.pop() if len(homes) == 1 else None
    if home is not None:
        _ensure_state(c)
        c.location_reaction_homes[id(body_of)] = home, body_of
    return home


def _all_calls(c):
    """Every call as (caller, callee, place of the call or None for the caller's own, in a "Try:", line)."""
    return [(caller, callee, place, tried, line)
            for caller, callee, place, tried, _, line in c.location_call_edges] + [
        (caller, callee, place, tried, line)
        for caller, targets, place, tried, line in c.location_open_calls for callee in targets()]


class _PlacesRead(Exception):
    def __init__(self, places):
        self.places = places


def _spot(line):
    return getattr(line.unit, "kind", None), getattr(line.unit, "name", None), line.number


def _called_from(c):
    """For each verb, by where it is written: the places it is called from, None being outside every place."""
    from .compiler import Proc

    calls = _all_calls(c)
    places = {key: {home} for key, (home, _) in c.location_reaction_homes.items()}
    owners = {key: body for key, (_, body) in c.location_reaction_homes.items()}
    changed = True
    while changed:
        changed = False
        for caller, callee, place, _, _ in calls:
            if place is not None:
                given = {place}
            elif caller is None or caller.verb in ("whenever", "whenever_async") and id(caller) not in owners:
                given = {None}
            else:
                given = places.get(id(caller), set())
            into = places.setdefault(id(callee), set())
            if isinstance(callee, Proc):
                owners.setdefault(id(callee), callee)
            if not given <= into:
                into |= given
                changed = True
    return {_spot(owner.line): frozenset(places.get(key, ())) for key, owner in owners.items()
            if owner.line is not None}


def _places_calling(c, verb):
    """Where this verb is called from, found by reading the whole program once before the first "On <place>:" of a
    verb is compiled."""
    from .compiler import Compiler, no_digit_limit

    if getattr(c, "location_reading_ahead", False):
        return frozenset()
    found = getattr(c, "location_called_from", None)
    if found is None:
        found = {}
        source = getattr(c.main, "source", None)
        if source is not None:
            ahead = Compiler(c.main.folder, c.main.name, c.read)
            ahead.location_reading_ahead = True
            try:
                with no_digit_limit():
                    ahead.program(ahead.read_main(source))
            except _PlacesRead as read:
                found = read.places
            except EnglishError:
                pass
        c.location_called_from = found
    home = c.location_reaction_homes.get(id(verb))
    if home is not None:
        return frozenset({home[0]})
    return found.get(_spot(verb.line), frozenset()) if verb.line is not None else frozenset()


def _check_calls_foreseen(c):
    """Refuse a verb whose "On <place>:" was compiled for other places than those it turns out to be called from."""
    if c.lint is not None:
        return
    places = _called_from(c)
    for verb, foreseen, place, line in c.location_blocks_met:
        found = places.get(_spot(verb.line), frozenset()) if verb.line is not None else frozenset()
        unforeseen = sorted(each for each in found - foreseen if each not in (None, place))
        if unforeseen:
            raise EnglishError(
                f'"{verb.verb}" is used on the {unforeseen[0]}, so this has to cross to the {place}, but here I can '
                f"only tell that after reading the whole program.", line, teach="place_values",
                hint="Run the whole program from its file.")


def _in_a_try(line, place):
    """How to write this sentence, with what it holds, inside a "Try:" that handles an outage."""
    def written(each, indent):
        yield f"{indent}{each.text.strip()}"
        for child in each.children:
            yield from written(child, indent + "  ")
    held = list(written(line, "    "))
    held = held if len(held) < 6 else [*held[:4], "      ..."]
    return "\n".join(["Write:", "  Try:", *held, "  If that fails because of a network outage:",
                      f'    Say "The {place} can\'t be reached.".'])


def note_workout_call(c, workout, expr, line):
    _ensure_state(c)
    current = c.location_stack[-1] if c.location_stack else None
    caller = c.verb if c.verb is not None else c.workout
    caller_kind = "verb" if c.verb is not None else ("workout" if c.workout is not None else "top")
    if getattr(c, "current_reaction_effects", None) is not None:
        caller_kind = "reaction"
    rlocks = c.location_return_locks.get(id(workout), frozenset())
    if rlocks:
        _set_expr_locks(c, expr, _get_expr_locks(c, expr) | rlocks)
    c.location_workout_edges.append((caller_kind, caller, workout, current, expr, line))


def note_return(c, value_expr, line):
    _ensure_state(c)
    owner = c.workout if c.workout is not None else c.verb
    if owner is None:
        return
    locks = _get_expr_locks(c, value_expr) | type_locks(c, value_expr.type)
    if locks:
        c.location_return_locks[id(owner)] = c.location_return_locks.get(id(owner), frozenset()) | locks


def try_covers_outage(c, lines, start_index: int) -> bool:
    k = start_index
    while k < len(lines) and c.is_if_fails(lines[k]):
        tokens = _tokens(lines[k])
        lows = [t.low if t.kind == "WORD" else "" for t in tokens]
        if len(lows) == 3 and lows == ["if", "that", "fails"]:
            return True
        for idx in range(len(lows) - 1):
            if lows[idx] == "network" and lows[idx + 1] == "outage":
                return True
        k += 1
    return False


def _on_block_ahead(c, s) -> bool:
    if s.line.terminator != ":":
        return False
    tokens = _tokens(s.line)
    if len(tokens) < 2 or not tokens[0].is_word("on"):
        return False
    if tokens[1].is_word("return") and len(tokens) == 2:
        return False
    if tokens[-1].is_word("screen"):
        return False
    if tokens[1].is_word("success", "failure"):
        return False
    if c.verb is None and _place_name(tokens[1:]) in {
            spec["place"] for spec in getattr(c, "location_specs", {}).values()}:
        s.fail(f'"{s.line.text.strip()}" goes inside a verb: put this under "To <do something>:".', tokens[0],
               teach="top_level")
    return c.verb is not None


def _cross_stmt_ahead(c, s) -> bool:
    if s.line.terminator != ".":
        return False
    tokens = _tokens(s.line)
    return len(tokens) >= 5 and tokens[0].is_word("cross") and tokens[1].is_word("to")


def block_ahead(c, s) -> bool:
    return _on_block_ahead(c, s) or _cross_stmt_ahead(c, s)


@dataclass
class CrossingFrame:
    crossing_id: str
    from_place: str | None
    to_place: str
    outer_slots: set[str]
    line: object
    local_slots: set[str] = field(default_factory=set)
    reads: dict[str, object] = field(default_factory=dict)
    writes: dict[str, object] = field(default_factory=dict)
    key_expr: object = None
    body_lines: tuple = ()
    effects: object = None
    verb_name: str = ""
    request_adapter: object = None
    reply_adapter: object = None
    input_specs: tuple = ()
    output_specs: tuple = ()
    parent_crossing_id: str | None = None
    entry_state: dict = field(default_factory=dict)
    from_places: tuple = ()
    called_from: tuple = ()


def _check_key(c, s, key_expr, place: str):
    """A request's key goes to the other place, which lists the keys it has answered to anyone who asks."""
    if key_expr is not None:
        c.check_disclosure_sink(s, key_expr, f"the {place} as the key of a request")


def _parse_on_header(c, s):
    tokens = _tokens(s.line)
    comma_at = next((idx for idx, tok in enumerate(tokens) if tok.text == ","), None)
    key_expr = None
    if comma_at is not None:
        place_tokens = tokens[1:comma_at]
        tail = tokens[comma_at + 1:]
        if len(tail) < 3 or not (tail[0].is_word("keyed") and tail[1].is_word("by")):
            s.fail('Write: "On <place>:" or "On <place>, keyed by <text>:".', tokens[comma_at])
        stream = _sentence(s.line, tail[2:])
        key_expr = c.expr(stream)
        c.need(stream, key_expr)
        if stream.peek().kind != "END":
            s.fail('Extra words after "keyed by <text>".', stream.peek())
        if c.base_prim(key_expr.type) != "text":
            s.fail('An idempotency key after "keyed by" must be text.', tail[2])
    else:
        place_tokens = tokens[1:]
    place = _place_name(place_tokens)
    if place is None:
        apart = next((tok for tok in place_tokens if tok.kind == "POS"), None)
        if apart is not None:
            s.fail('A place\'s name can\'t have an apostrophe, since "\'s" says whose something is.', apart,
                   hint='Name it in one piece, such as "On the bidder device:".')
        s.fail('After "On" name one place, such as "On the server:".', tokens[0])
    return place, key_expr


def _check_crossing_binding(c, binding, from_place: str, to_place: str, line, state=None):
    if c.type_contains_protected(binding.type):
        raise EnglishError(
            f'Cannot send protected data in "{binding.name}" between the {from_place} and the {to_place}.',
            line,
            teach="privacy",
        )
    if state is not None:
        prot, pfrom, bl = state
    else:
        prot = getattr(binding, "protected", False)
        pfrom = getattr(binding, "protected_from", None)
        bl = _get_binding_locks(c, binding)
    if prot:
        reason = pfrom or "a protected value"
        raise EnglishError(
            f'Cannot send "{binding.name}" from the {from_place} to the {to_place} because it depends on {reason}. '
            f'Use "Release {binding.name} as public because \\"<reason>\\"." on the {from_place} to disclose an explicit decision.',
            line,
            teach="privacy",
        )
    locks = bl | type_locks(c, binding.type)
    for kind_name, lock_place, never_leave in sorted(locks):
        if never_leave and lock_place != to_place:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            raise EnglishError(
                f'Cannot send "{binding.name}" from the {from_place} to the {to_place} because "{label}" may never leave the {lock_place}.',
                line,
                teach="privacy",
            )
        if not never_leave and lock_place != to_place:
            label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
            raise EnglishError(
                f'Cannot send "{binding.name}" from the {from_place} to the {to_place} because "{label}" lives on the {lock_place}.',
                line,
                teach="privacy",
            )


def _check_sendable(c, bindings, from_place: str, to_place: str, line):
    for binding in bindings:
        unsendable = _unsendable(c, binding.type)
        if unsendable is not None:
            what, instead = unsendable
            raise EnglishError(f'"{binding.name}" can\'t go between the {from_place} and the {to_place}, because '
                               f"{what} can't be sent.", line, hint=instead, teach="place_values")


def _make_crossing_adapter(c, crossing_id: str, direction: str, from_place: str, to_place: str,
                           bindings: list, line, entry_state=None):
    from .describe import _type_to_json_schema

    properties = {}
    required = []
    for binding in bindings:
        state = entry_state.get(binding.slot) if entry_state is not None else None
        _check_crossing_binding(c, binding, from_place, to_place, line, state=state)
        properties[binding.name] = _type_to_json_schema(c, binding.type, for_public_response=True)
        required.append(binding.name)
    raw_schema = {
        "type": "object",
        "properties": properties,
        "required": required,
        "additionalProperties": False,
    }
    schema = _close_schema(raw_schema)
    try:
        _check_schema_supported(schema)
    except ValueError as error:
        raise EnglishError(
            f"Cannot build a checked message schema for {crossing_id}: {error}.",
            line,
            teach="privacy",
        ) from error
    return TransferAdapter(f"{crossing_id}:{direction}", from_place, to_place, _freeze_schema(schema))


def _plain_type(compiler, type_key: str):
    from .compiler import base

    plain = base(type_key)
    ref = compiler.refinements.get(plain) if compiler is not None else None
    while ref is not None:
        plain = base(ref.base_type)
        ref = compiler.refinements.get(plain)
    return plain


def _payloads(compiler, plain: str):
    choices = compiler.choice_sets.get(plain) if compiler is not None else None
    return choices.payloads if choices is not None else {}


def _unsendable(c, type_key: str, seen=frozenset()):
    """What in a value of this type can't be sent to another place: (what it is, what to do), or None."""
    from .compiler import article, is_list, is_map, is_set, is_verb_type, item_type, set_item_type

    plain = _plain_type(c, type_key)
    if is_map(plain):
        return "a map", "Send its entries as a list of records."
    if is_verb_type(plain):
        return "a verb", "Send the values it works on, and use the verb there."
    if is_list(plain) or is_set(plain):
        return _unsendable(c, item_type(plain) if is_list(plain) else set_item_type(plain), seen)
    if plain in seen:
        return None
    inner = [type_ for fields in _payloads(c, plain).values() for type_ in fields.values()]
    kind = c.kinds.get(plain)
    if kind is not None:
        if not kind.is_record:
            return article(kind.word), "A thing stays where it is kept. Send the properties that are needed there."
        inner = kind.fields.values()
    return next(filter(None, (_unsendable(c, type_, seen | {plain}) for type_ in inner)), None)


def to_wire_value(compiler, value, type_key: str, refer=None):
    """Convert an EnglishScript runtime value to a strict JSON-compatible wire value.

    A thing can't be sent; where one may be named instead, `refer` says how."""
    from .compiler import is_list, is_map, is_set, item_type, map_types, set_item_type

    def inside(item, type_):
        return to_wire_value(compiler, item, type_, refer)

    if value is None:
        return None
    if refer is not None and isinstance(value, Thing):
        return refer(value)
    plain = _plain_type(compiler, type_key)
    payloads = _payloads(compiler, plain)
    if isinstance(value, Fraction):
        exact = f"{value.numerator}/{value.denominator}"
        if value.denominator == 1:
            return value.numerator if abs(value.numerator) < 2 ** 53 else exact
        try:
            near = float(value)
        except OverflowError:
            return exact
        return near if "e" not in str(near) and Fraction(str(near)) == value else exact
    if isinstance(value, (bool, float)):
        return value
    if isinstance(value, TaggedValue) or (payloads and isinstance(value, str)):
        fields = value.fields if isinstance(value, TaggedValue) else ()
        types = payloads.get(str(value).casefold(), {})
        return {"variant": str(value)} | {name: inside(item, types[name]) for name, item in fields}
    if isinstance(value, str):
        return value
    if is_set(plain):
        return [inside(item, set_item_type(plain)) for item in value]
    if is_map(plain):
        key_type, value_type = map_types(plain)
        return [[inside(key, key_type), inside(item, value_type)] for key, item in value.pairs]
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, RecordValue):
        K = compiler.kinds.get(value.kind) if compiler is not None else None
        out = {}
        for fname, fval in value.fields:
            ftype = K.fields[fname] if K is not None and fname in K.fields else "text"
            out[fname] = inside(fval, ftype)
        return out
    if is_list(plain) or isinstance(value, (list, tuple)):
        inner = item_type(plain) if is_list(plain) else "text"
        return [inside(item, inner) for item in value]
    raise ValueError(f"Unsupported value for wire message: {type(value).__name__}")


def from_wire_value(compiler, value, type_key: str, find=None):
    """Convert a validated JSON wire value back to an EnglishScript runtime value.

    `find` gives the thing that `refer` named in to_wire_value."""
    from .compiler import is_list, is_map, is_set, item_type, map_types, set_item_type

    def inside(item, type_):
        return from_wire_value(compiler, item, type_, find)

    if value is None:
        return None
    plain = _plain_type(compiler, type_key)
    if find is not None and plain in compiler.kinds and not compiler.kinds[plain].is_record:
        return find(value)
    if plain in ("number", "money", "percent", "time") or (
        compiler is not None and (compiler.is_currency(plain) or compiler.is_measure_type(plain))
    ):
        return Fraction(str(value))
    if plain == "yes or no":
        return bool(value)
    if plain == "text":
        return str(value)
    if plain == "date":
        return date.fromisoformat(str(value))
    if compiler is not None and plain in compiler.kinds and compiler.kinds[plain].is_record:
        K = compiler.kinds[plain]
        return RecordValue(
            K.name,
            tuple((fname, inside(value.get(fname), ftype)) for fname, ftype in K.fields.items()),
        )
    if is_list(plain):
        inner = item_type(plain)
        return tuple(inside(item, inner) for item in value)
    if is_set(plain):
        return ESSet([inside(item, set_item_type(plain)) for item in value])
    if is_map(plain):
        key_type, value_type = map_types(plain)
        return ESMap([(inside(key, key_type), inside(item, value_type)) for key, item in value])
    if isinstance(value, dict) and _payloads(compiler, plain):
        types = compiler.choice_sets[plain].payloads.get(value["variant"].casefold(), {})
        if not types:
            return value["variant"]
        return TaggedValue(value["variant"], tuple(
            (name, inside(value.get(name), type_)) for name, type_ in types.items()))
    return value


def _next_idempotency_key(world, crossing_id: str, explicit_key: str | None, request) -> str:
    if explicit_key is not None:
        return f"{crossing_id}:{explicit_key}"
    run = getattr(world.places, "run_id", "")
    tries = _tries.of_strand(world)
    if tries:
        return f"{run}try:{tries[-1].number(crossing_id, request)}"
    world.location_try_seq += 1
    return f"{run}call:{world.location_try_seq}:{crossing_id}"


class SimulatedPlaces:
    """In-process multi-place transport with simulated-clock waits, fault injection, and idempotency."""

    def __init__(self, faults=None, latency=0):
        self.faults = {k: list(v) for k, v in (faults or {}).items()}
        self.latency = latency
        self.messages: list[dict] = []
        self.executions: dict[str, int] = {}

    def _pop_fault(self, crossing_id: str, from_place: str, to_place: str):
        for key in (crossing_id, (from_place, to_place), to_place, "*"):
            queue = self.faults.get(key)
            if queue:
                return queue.pop(0)
        return None

    def _delay_for(self, crossing_id: str, from_place: str, to_place: str) -> Fraction:
        if isinstance(self.latency, dict):
            for key in (crossing_id, (from_place, to_place), to_place, "*"):
                if key in self.latency:
                    return Fraction(str(self.latency[key]))
            return Fraction(0)
        return Fraction(str(self.latency or 0))

    def _handle_pre_fault(self, fault, frame: CrossingFrame, from_place: str, to_place: str,
                          idempotency_key: str, encoded_request: dict):
        if fault in ("network outage", "fail_before"):
            self.messages.append({
                "crossing": frame.crossing_id,
                "from": from_place,
                "to": to_place,
                "idempotency_key": idempotency_key,
                "request": deepcopy(encoded_request),
                "reply": None,
                "cached": False,
                "fault": "network outage",
            })
            raise EnglishError(
                f"Could not reach {to_place} from {from_place} because of a network outage.",
                stage="run",
                recoverable=True,
                problem="network outage",
            )
        if fault in ("timeout", "timeout_before"):
            self.messages.append({
                "crossing": frame.crossing_id,
                "from": from_place,
                "to": to_place,
                "idempotency_key": idempotency_key,
                "request": deepcopy(encoded_request),
                "reply": None,
                "cached": False,
                "fault": "timeout",
            })
            raise EnglishError(
                f"The call to {to_place} timed out.",
                stage="run",
                recoverable=True,
                problem="timeout",
            )

    def _handle_post_fault(self, fault, frame: CrossingFrame, from_place: str, to_place: str,
                           idempotency_key: str, encoded_request: dict, encoded_reply: dict, cached: bool):
        if fault in ("lost reply", "lost_reply"):
            self.messages.append({
                "crossing": frame.crossing_id,
                "from": from_place,
                "to": to_place,
                "idempotency_key": idempotency_key,
                "request": deepcopy(encoded_request),
                "reply": None,
                "cached": cached,
                "fault": "lost reply",
            })
            raise EnglishError(
                f"The reply from {to_place} was lost in a network outage.",
                stage="run",
                recoverable=True,
                problem="network outage",
            )
        if fault in ("lost reply timeout", "lost_reply_timeout"):
            self.messages.append({
                "crossing": frame.crossing_id,
                "from": from_place,
                "to": to_place,
                "idempotency_key": idempotency_key,
                "request": deepcopy(encoded_request),
                "reply": None,
                "cached": cached,
                "fault": "lost reply timeout",
            })
            raise EnglishError(
                f"Waiting for the reply from {to_place} timed out.",
                stage="run",
                recoverable=True,
                problem="timeout",
            )
        decoded_reply = frame.reply_adapter.decode(encoded_reply)
        self.messages.append({
            "crossing": frame.crossing_id,
            "from": from_place,
            "to": to_place,
            "idempotency_key": idempotency_key,
            "request": deepcopy(encoded_request),
            "reply": deepcopy(encoded_reply),
            "cached": cached,
            "fault": None,
        })
        return decoded_reply

    def cross(self, world, compiler, frame: CrossingFrame, idempotency_key: str,
              encoded_request: dict, run_local_body):
        from_place = frame.from_place or "local"
        to_place = frame.to_place
        fault = self._pop_fault(frame.crossing_id, from_place, to_place)
        self._handle_pre_fault(fault, frame, from_place, to_place, idempotency_key, encoded_request)

        decoded_request = frame.request_adapter.decode(encoded_request)
        ledger = getattr(world, "location_ledger", None)
        if ledger is None:
            ledger = {}
            world.location_ledger = ledger

        if idempotency_key in ledger:
            encoded_reply = ledger[idempotency_key]
            cached = True
        else:
            self.executions[frame.crossing_id] = self.executions.get(frame.crossing_id, 0) + 1
            from ._crossings_done import open_crossing
            crossing = open_crossing(world, compiler, to_place)
            try:
                raw_reply = run_local_body(decoded_request)
                encoded_reply = frame.reply_adapter.encode(raw_reply)
                crossing.done()
            finally:
                crossing.close()
            ledger[idempotency_key] = encoded_reply
            cached = False

        return self._handle_post_fault(
            fault, frame, from_place, to_place, idempotency_key, encoded_request, encoded_reply, cached
        )

    async def cross_async(self, world, compiler, frame: CrossingFrame, idempotency_key: str,
                          encoded_request: dict, run_local_body_async):
        from_place = frame.from_place or "local"
        to_place = frame.to_place
        strands = getattr(world, "strands", None)
        delay = self._delay_for(frame.crossing_id, from_place, to_place)
        if strands is not None:
            await Pause(("time", strands.now() + delay))
        fault = self._pop_fault(frame.crossing_id, from_place, to_place)
        self._handle_pre_fault(fault, frame, from_place, to_place, idempotency_key, encoded_request)

        decoded_request = frame.request_adapter.decode(encoded_request)
        ledger = getattr(world, "location_ledger", None)
        if ledger is None:
            ledger = {}
            world.location_ledger = ledger

        if idempotency_key in ledger:
            encoded_reply = ledger[idempotency_key]
            cached = True
        else:
            self.executions[frame.crossing_id] = self.executions.get(frame.crossing_id, 0) + 1
            from ._crossings_done import open_crossing
            crossing = open_crossing(world, compiler, to_place)
            try:
                raw_reply = await run_local_body_async(decoded_request)
                encoded_reply = frame.reply_adapter.encode(raw_reply)
                crossing.done()
            finally:
                crossing.close()
            ledger[idempotency_key] = encoded_reply
            cached = False

        return self._handle_post_fault(
            fault, frame, from_place, to_place, idempotency_key, encoded_request, encoded_reply, cached
        )


def _compile_on_block(c, s):
    from .compiler import Effects, Scope, carry_out, may_wait
    from .prover import SOpaque, SSeq, detailed

    _ensure_state(c)
    place, key_expr = _parse_on_header(c, s)
    _check_key(c, s, key_expr, place)
    c.needs_block(s, True)
    _register_place(c, place)

    verb_id = id(c.verb)
    enclosing_place = c.location_stack[-1] if c.location_stack else None
    prev_place = c.location_verb_last_place.get(verb_id)
    callers = _places_calling(c, c.verb) if enclosing_place is None else frozenset()
    always_at = next(iter(callers)) if len(callers) == 1 else None
    if verb_id not in c.location_verb_entry_place:
        c.location_verb_entry_place[verb_id] = always_at or place

    from_place = enclosing_place if enclosing_place is not None else (
        prev_place if prev_place is not None and prev_place != place and always_at is None else None
    )
    unplaced_from = from_place
    far = sorted(each for each in callers if each is not None and each != place)
    if from_place is None and far:
        from_place = far[0]
    is_crossing = from_place is not None and from_place != place
    reading_ahead = getattr(c, "location_reading_ahead", False)
    if enclosing_place is None:
        c.location_blocks_met.append((c.verb, callers, place, s.line))
    if enclosing_place is None and c.try_outage_depth == 0:
        c.location_open_blocks.setdefault(verb_id, []).append((place, s.line))

    if is_crossing:
        from . import _policy_syntax as policy_syntax
        policy_syntax.check_pc_sink(c, s, f"crossing to the {place}")
        c.location_verb_crosses.setdefault(verb_id, []).append((from_place, place, c.try_outage_depth > 0, s.line))
        if c.try_outage_depth == 0 and unplaced_from is not None and not reading_ahead:
            s.fail(
                f'Crossing from the {from_place} to the {place} can fail because of a network outage. '
                f'Put it inside a "Try:" block with an "If that fails because of a network outage:" handler.',
                s.toks[0],
                teach="try",
                hint=_in_a_try(s.line, place),
            )
        c.timed = True
        c.location_has_wait_crossings = True
        c.record_wait(s.line)

    way = "_".join(f"{c.verb.verb} {from_place or ''} {place}".split())
    several = far and (always_at is None or unplaced_from is not None)
    c.location_crossing_seq[way] = c.location_crossing_seq.get(way, 0) + 1
    crossing_id = f"{way}_{c.location_crossing_seq[way]}"

    outer_slots = set()
    entry_state = {}
    cur_scope = c.scope
    while cur_scope is not None and cur_scope is not c.globals:
        for b in cur_scope.names.values():
            outer_slots.add(b.slot)
            if b.slot not in entry_state:
                entry_state[b.slot] = (
                    getattr(b, "protected", False),
                    getattr(b, "protected_from", None),
                    _get_binding_locks(c, b),
                )
        cur_scope = cur_scope.parent

    parent_cid = c.location_crossing_stack[-1].crossing_id if c.location_crossing_stack else None
    frame = CrossingFrame(
        crossing_id=crossing_id,
        from_place=from_place,
        to_place=place,
        outer_slots=outer_slots,
        line=s.line,
        key_expr=key_expr,
        body_lines=tuple(s.line.children),
        effects=Effects(),
        verb_name=c.verb.verb,
        parent_crossing_id=parent_cid,
        entry_state=entry_state,
        from_places=tuple(sorted({*far, *([unplaced_from] if unplaced_from else [])})) if several else (),
        called_from=tuple(sorted(callers, key=lambda each: each or "")) if several else (),
    )

    c.location_stack.append(place)
    if is_crossing:
        c.location_crossing_stack.append(frame)
    try:
        with private_flow.answered(c, s.line, from_place, place) if is_crossing else nullcontext(), \
                c.recording(frame.effects) if is_crossing else nullcontext():
            inner_steps = c.block(s.line.children, Scope(c.scope))
    finally:
        if is_crossing:
            c.location_crossing_stack.pop()
        c.location_stack.pop()

    c.location_verb_last_place[verb_id] = place

    def local_step(env):
        child = Env(env)
        with _running_place.at(env.world, place):
            for st in inner_steps:
                st(child)

    async def local_waits(env):
        with _running_place.at(env.world, place):
            await carry_out(inner_steps, Env(env))

    if not is_crossing:
        if may_wait(inner_steps):
            local_step.waits = local_waits

        local_step.sym = SSeq(tuple(getattr(st, "sym", None) for st in inner_steps if getattr(st, "sym", None) is not None))
        return local_step

    input_bindings = [frame.reads[slot] for slot in sorted(frame.reads)]
    output_bindings = [frame.writes[slot] for slot in sorted(frame.writes)]
    frame.input_specs = tuple((b.name, b.slot, b.type) for b in input_bindings)
    frame.output_specs = tuple((b.name, b.slot, b.type) for b in output_bindings)
    frame.request_adapter = _make_crossing_adapter(
        c, crossing_id, "request", from_place, place, input_bindings, s.line, entry_state=frame.entry_state
    )
    frame.reply_adapter = _make_crossing_adapter(
        c, crossing_id, "reply", place, from_place, output_bindings, s.line
    )
    _check_sendable(c, input_bindings + output_bindings, from_place, place, s.line)
    c.location_crossings.append(frame)

    key_fn = key_expr.fn if key_expr is not None else None
    whole = frame
    leaving = {from_place: whole}

    def frame_here(world):
        """This crossing from where the verb runs now, or None if it is there already."""
        if enclosing_place is not None:
            return whole
        source = _running_place.now(world) or unplaced_from
        if source is None or source == place:
            return None
        if source not in leaving:
            leaving[source] = replace(whole, from_place=source)
        return leaving[source]

    def crossing_step(env):
        world = env.world
        frame = frame_here(world)
        if frame is None:
            local_step(env)
            return
        transport = getattr(world, "places", None)
        if transport is None:
            transport = SimulatedPlaces()
            world.places = transport
        explicit_key = str(key_fn(env)) if key_fn is not None else None
        raw_req = {
            name: to_wire_value(c, env.get(slot), type_key)
            for name, slot, type_key in frame.input_specs
        }
        encoded_req = frame.request_adapter.encode(raw_req)
        idem_key = _next_idempotency_key(world, frame.crossing_id, explicit_key, encoded_req)

        def run_local(decoded_req):
            remote_env = Env(world.globals)
            for name, slot, type_key in frame.input_specs:
                remote_env.vars[slot] = from_wire_value(c, decoded_req[name], type_key)
            for name, slot, type_key in frame.output_specs:
                if slot not in remote_env.vars:
                    remote_env.vars[slot] = env.get(slot)
            with _running_place.at(world, place):
                for st in inner_steps:
                    st(remote_env)
            return {
                name: to_wire_value(c, remote_env.get(slot), type_key)
                for name, slot, type_key in frame.output_specs
            }

        decoded_reply = transport.cross(world, c, frame, idem_key, encoded_req, run_local)
        for name, slot, type_key in frame.output_specs:
            env.set(slot, from_wire_value(c, decoded_reply[name], type_key))

    async def crossing_waits(env):
        world = env.world
        frame = frame_here(world)
        if frame is None:
            await local_waits(env)
            return
        transport = getattr(world, "places", None)
        if transport is None:
            transport = SimulatedPlaces()
            world.places = transport
        explicit_key = str(key_fn(env)) if key_fn is not None else None
        raw_req = {
            name: to_wire_value(c, env.get(slot), type_key)
            for name, slot, type_key in frame.input_specs
        }
        encoded_req = frame.request_adapter.encode(raw_req)
        idem_key = _next_idempotency_key(world, frame.crossing_id, explicit_key, encoded_req)

        async def run_local_async(decoded_req):
            remote_env = Env(world.globals)
            for name, slot, type_key in frame.input_specs:
                remote_env.vars[slot] = from_wire_value(c, decoded_req[name], type_key)
            for name, slot, type_key in frame.output_specs:
                if slot not in remote_env.vars:
                    remote_env.vars[slot] = env.get(slot)
            with _running_place.at(world, place):
                await carry_out(inner_steps, remote_env)
            return {
                name: to_wire_value(c, remote_env.get(slot), type_key)
                for name, slot, type_key in frame.output_specs
            }

        if hasattr(transport, "cross_async"):
            decoded_reply = await transport.cross_async(world, c, frame, idem_key, encoded_req, run_local_async)
        else:
            def run_sync(decoded_req):
                remote_env = Env(world.globals)
                for name, slot, type_key in frame.input_specs:
                    remote_env.vars[slot] = from_wire_value(c, decoded_req[name], type_key)
                for name, slot, type_key in frame.output_specs:
                    if slot not in remote_env.vars:
                        remote_env.vars[slot] = env.get(slot)
                with _running_place.at(world, place):
                    for st in inner_steps:
                        st(remote_env)
                return {
                    name: to_wire_value(c, remote_env.get(slot), type_key)
                    for name, slot, type_key in frame.output_specs
                }
            decoded_reply = transport.cross(world, c, frame, idem_key, encoded_req, run_sync)

        for name, slot, type_key in frame.output_specs:
            env.set(slot, from_wire_value(c, decoded_reply[name], type_key))

    crossing_step.waits = crossing_waits
    crossing_step.sym = detailed(SOpaque("place_crossing", s.line),
                                 far=SSeq(tuple(getattr(st, "sym", None) for st in inner_steps)))
    return crossing_step


def _compile_cross_stmt(c, s):
    from .prover import SOpaque

    _ensure_state(c)
    s.next()
    s.expect_word("to")
    place_toks = []
    while s.peek().kind == "WORD" and not s.at_word("as"):
        place_toks.append(s.next())
    place = _place_name(place_toks)
    if place is None:
        s.fail('Write: Cross to <place> as "<crossing>" ...', s.peek())
    s.expect_word("as")
    id_tok = s.peek()
    if id_tok.kind != "STRING":
        s.fail('After "as" write a quoted crossing name.', id_tok)
    crossing_id = s.next().value

    key_expr = None
    if s.eat_word("keyed"):
        s.expect_word("by")
        key_expr = c.expr(s)
        c.need(s, key_expr)
        _check_key(c, s, key_expr, place)

    send_bindings = []
    if s.eat_word("sending"):
        while True:
            match = c.match_words(s, c.scope.visible())
            if not match:
                s.fail("Expected a variable name after sending.", s.peek())
            name, count = match
            for _ in range(count):
                s.next()
            b = c.scope.find(name)
            b.reads += 1
            send_bindings.append(b)
            if s.eat_punct(","):
                if s.at_word("receiving"):
                    break
                s.eat_word("and")
                continue
            if s.eat_word("and"):
                continue
            break

    recv_bindings = []
    if s.eat_word("receiving"):
        while True:
            match = c.match_words(s, c.scope.visible())
            if not match:
                s.fail("Expected a variable name after receiving.", s.peek())
            name, count = match
            for _ in range(count):
                s.next()
            b = c.scope.find(name)
            recv_bindings.append(b)
            if s.eat_punct(","):
                s.eat_word("and")
                continue
            if s.eat_word("and"):
                continue
            break

    c.end(s)
    from_place = c.location_stack[-1] if c.location_stack else "local"
    if c.try_outage_depth == 0 and not getattr(c, "location_reading_ahead", False):
        def refuse():
            s.fail(
                f'Crossing from the {from_place} to the {place} can fail because of a network outage. '
                f'Put it inside a "Try:" block with an "If that fails because of a network outage:" handler.',
                s.toks[0],
                teach="try",
                hint=_in_a_try(s.line, place),
            )
        if c.verb is None or c.location_stack:
            refuse()
        c.location_open_crossings.append((c.verb, refuse))
    c.timed = True
    c.location_has_wait_crossings = True
    c.record_wait(s.line)
    _register_place(c, place)
    frame = CrossingFrame(
        crossing_id=crossing_id,
        from_place=from_place,
        to_place=place,
        outer_slots=set(),
        line=s.line,
        key_expr=key_expr,
        input_specs=tuple((b.name, b.slot, b.type) for b in send_bindings),
        output_specs=tuple((b.name, b.slot, b.type) for b in recv_bindings),
    )
    frame.request_adapter = _make_crossing_adapter(
        c, crossing_id, "request", from_place, place, send_bindings, s.line
    )
    frame.reply_adapter = _make_crossing_adapter(
        c, crossing_id, "reply", place, from_place, recv_bindings, s.line
    )
    _check_sendable(c, [*send_bindings, *recv_bindings], from_place, place, s.line)
    c.location_crossings.append(frame)
    key_fn = key_expr.fn if key_expr is not None else None

    def cross_step(env):
        world = env.world
        transport = getattr(world, "places", None)
        if transport is None:
            raise EnglishError(
                f"No transport is connected to reach {place}.",
                stage="run",
                recoverable=True,
                problem="network outage",
            )
        explicit_key = str(key_fn(env)) if key_fn is not None else None
        raw_req = {
            name: to_wire_value(c, env.get(slot), type_key)
            for name, slot, type_key in frame.input_specs
        }
        encoded_req = frame.request_adapter.encode(raw_req)
        idem_key = _next_idempotency_key(world, frame.crossing_id, explicit_key, encoded_req)
        decoded_reply = transport.cross(world, c, frame, idem_key, encoded_req, None)
        for name, slot, type_key in frame.output_specs:
            env.set(slot, from_wire_value(c, decoded_reply[name], type_key))

    async def cross_waits(env):
        world = env.world
        transport = getattr(world, "places", None)
        if transport is None:
            raise EnglishError(
                f"No transport is connected to reach {place}.",
                stage="run",
                recoverable=True,
                problem="network outage",
            )
        explicit_key = str(key_fn(env)) if key_fn is not None else None
        raw_req = {
            name: to_wire_value(c, env.get(slot), type_key)
            for name, slot, type_key in frame.input_specs
        }
        encoded_req = frame.request_adapter.encode(raw_req)
        idem_key = _next_idempotency_key(world, frame.crossing_id, explicit_key, encoded_req)
        if hasattr(transport, "cross_async"):
            decoded_reply = await transport.cross_async(world, c, frame, idem_key, encoded_req, None)
        else:
            decoded_reply = transport.cross(world, c, frame, idem_key, encoded_req, None)
        for name, slot, type_key in frame.output_specs:
            env.set(slot, from_wire_value(c, decoded_reply[name], type_key))

    cross_step.waits = cross_waits
    sym = SOpaque("place_crossing", s.line)
    c.location_crossing_syms[id(sym)] = (
        sym,
        {
            "crossing_id": crossing_id,
            "to_place": place,
            "inputs": [(b.name, b.slot, b.type) for b in send_bindings],
            "outputs": [(b.name, b.slot, b.type) for b in recv_bindings],
            "key_sym": getattr(key_expr, "sym", None) if key_expr is not None else None,
        },
    )
    cross_step.sym = sym
    return cross_step


def compile_block(c, s):
    if _on_block_ahead(c, s):
        return _compile_on_block(c, s)
    return _compile_cross_stmt(c, s)


def _check_outages(c):
    """A crossing that a verb or reaction makes needs a "Try:" there, or where it is called from the other place."""
    calls = _all_calls(c)
    onward = {}
    for caller, callee, place, tried, line in calls:
        if caller is not None and place is None and not tried:
            onward.setdefault(id(caller), []).append((callee, line))

    def exposed(owner, source, seen):
        for target, line in c.location_open_blocks.get(id(owner), ()):
            if target != source:
                return target, line
        seen.add(id(owner))
        for callee, line in onward.get(id(owner), ()):
            reached = exposed(callee, source, seen) if id(callee) not in seen else None
            if reached is not None:
                return reached[0], line
        return None

    def refuse(what, line, place):
        raise EnglishError(
            f'{what} can fail because of a network outage. '
            f'Put it inside a "Try:" block with an "If that fails because of a network outage:" handler.',
            line, teach="try", hint=_in_a_try(line, place))

    untried = {}
    called = {id(callee) for _, callee, _, _, _ in calls}
    for caller, callee, _, tried, _ in calls:
        if not tried:
            untried.setdefault(id(callee), []).append(caller)

    def always_tried(verb, seen):
        if id(verb) not in called:
            return False
        seen.add(id(verb))
        return all(caller is not None and (id(caller) in seen or always_tried(caller, seen))
                   for caller in untried.get(id(verb), ()))

    for verb, refuse_crossing in c.location_open_crossings:
        if not always_tried(verb, set()):
            refuse_crossing()
    for _, callee, place, tried, line in calls:
        reached = exposed(callee, place, set()) if place is not None and not tried else None
        if reached is not None:
            refuse(f'On the {place}, calling "{callee.verb}" crosses to the {reached[0]} and', line,
                   reached[0])
    for home, body in c.location_reaction_homes.values():
        reached = exposed(body, home, set())
        if reached is not None:
            refuse(f"This reaction runs on the {home}, where what it watches lives, so crossing to the "
                   f"{reached[0]}", reached[1], reached[0])


def finalize(c):
    """Propagate transitive location touches across verbs and workouts and enforce residency."""
    _ensure_state(c)
    if getattr(c, "location_reading_ahead", False):
        raise _PlacesRead(_called_from(c))
    _check_calls_foreseen(c)
    if not c.location_specs and not c.location_crossings:
        return

    verb_touches = {vid: set() for vid in c.location_verb_touches}
    verb_touch_lines = {}
    for vid, entries in c.location_verb_touches.items():
        for locks, line in entries:
            verb_touches[vid].update(locks)
            for item in locks:
                verb_touch_lines.setdefault((vid, item), line)

    workout_touches = {wid: set() for wid in c.location_workout_touches}
    for wid, entries in c.location_workout_touches.items():
        for locks, _ in entries:
            workout_touches[wid].update(locks)

    changed = True
    while changed:
        changed = False
        for caller_verb, callee_proc, current_place, _, in_reaction, _ in c.location_call_edges:
            if caller_verb is None or current_place is not None or in_reaction:
                continue
            cid = id(caller_verb)
            tid = id(callee_proc)
            extra = verb_touches.get(tid, set())
            if extra:
                target_set = verb_touches.setdefault(cid, set())
                before = len(target_set)
                target_set.update(extra)
                if len(target_set) > before:
                    changed = True
            rlocks = c.location_return_locks.get(tid)
            if rlocks:
                prev = c.location_return_locks.get(cid, frozenset())
                if not rlocks.issubset(prev):
                    c.location_return_locks[cid] = prev | rlocks
                    changed = True
        for caller_kind, caller, workout, current_place, _, _ in c.location_workout_edges:
            if caller is None or current_place is not None or caller_kind in ("top", "reaction"):
                continue
            wid = id(workout)
            extra = workout_touches.get(wid, set())
            if extra:
                target_map = verb_touches if caller_kind == "verb" else workout_touches
                target_set = target_map.setdefault(id(caller), set())
                before = len(target_set)
                target_set.update(extra)
                if len(target_set) > before:
                    changed = True
            rlocks = c.location_return_locks.get(wid)
            if rlocks and caller_kind == "workout":
                prev = c.location_return_locks.get(id(caller), frozenset())
                if not rlocks.issubset(prev):
                    c.location_return_locks[id(caller)] = prev | rlocks
                    changed = True

    for vid in c.location_verb_entry_place:
        for item in sorted(verb_touches.get(vid, ())):
            kind_name, lock_place, never_leave = item
            if never_leave:
                line = verb_touch_lines.get((vid, item))
                label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                raise EnglishError(
                    f'Outside "On the {lock_place}:", you cannot use "{label}", which may never leave the {lock_place}.',
                    line,
                    teach="privacy",
                )

    for caller_verb, callee_proc, current_place, in_try_outage, in_reaction, line in c.location_call_edges:
        tid = id(callee_proc)
        if current_place is None:
            no_place = caller_verb is None or in_reaction or id(caller_verb) in c.location_verb_entry_place
            if no_place:
                home = c.location_reaction_homes.get(id(caller_verb), (None,))[0] if in_reaction else None
                for kind_name, lock_place, never_leave in sorted(verb_touches.get(tid, ())):
                    if never_leave and lock_place != home:
                        label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                        raise EnglishError(
                            f'Outside "On the {lock_place}:", you cannot call "{callee_proc.verb}" because it uses "{label}", which may never leave the {lock_place}.',
                            line,
                            teach="privacy",
                        )
            continue
        for kind_name, lock_place, never_leave in sorted(verb_touches.get(tid, ())):
            if lock_place != current_place:
                label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                rule = f'may never leave the {lock_place}' if never_leave else f'lives on the {lock_place}'
                raise EnglishError(
                    f'On the {current_place}, you cannot call "{callee_proc.verb}" because it uses "{label}", which {rule}.',
                    line,
                    teach="privacy",
                )

    _check_outages(c)

    for caller_kind, caller, workout, current_place, expr, line in c.location_workout_edges:
        wid = id(workout)
        if current_place is None:
            no_place = caller_kind in ("top", "reaction") or (
                caller_kind == "verb" and id(caller) in c.location_verb_entry_place
            )
            if no_place:
                for kind_name, lock_place, never_leave in sorted(workout_touches.get(wid, ())):
                    if never_leave:
                        label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                        raise EnglishError(
                            f'Outside "On the {lock_place}:", you cannot use "{workout.name}" because it reads "{label}", which may never leave the {lock_place}.',
                            line,
                            teach="privacy",
                        )
            continue
        for kind_name, lock_place, never_leave in sorted(workout_touches.get(wid, ())):
            if lock_place != current_place:
                label = c.word_of(kind_name) if kind_name in c.kinds else kind_name
                rule = f'may never leave the {lock_place}' if never_leave else f'lives on the {lock_place}'
                raise EnglishError(
                    f'On the {current_place}, you cannot use "{workout.name}" because it reads "{label}", which {rule}.',
                    line,
                    teach="privacy",
                )

    for frame in c.location_crossings:
        for source in frame.from_places or (frame.from_place or "local",):
            for slot, binding in frame.reads.items():
                _check_crossing_binding(
                    c, binding, source, frame.to_place, frame.line, state=frame.entry_state.get(slot),
                )
            for slot, binding in frame.writes.items():
                _check_crossing_binding(c, binding, frame.to_place, source, frame.line)
