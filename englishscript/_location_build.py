from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import contextmanager
from functools import lru_cache, partial
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
from pathlib import Path
import re
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request
import uuid

from . import _choices, _lasting, _retention, _shown, compile_source
from ._sets_off import read_by, related as _related
from ._locations import (
    _all_calls,
    _kind_residence,
    from_wire_value,
    to_wire_value,
)
from ._residency import (
    TransferAdapter,
    _check_schema_supported,
    _close_schema,
    _freeze_schema,
)
from ._expected import _guard
from ._place_needs import File, Needs, spot_of, spots
from .compiler import (KEYWORDS, Effects, article, base, carry_out, is_list, is_map, is_opt, is_set, item_type, join_words,
                       map_types, may_wait, set_item_type)
from .lexer import EnglishError, place as where_is, read_source
from .linter import _table
from .runtime import Env, Pause, _EndProgram, _Signal, fmt
from .web_targets import BuildArtifact, build_web_app


SECONDS_TO_WAIT_FOR_A_TURN = 30
MAIN_FILE = "program.english"
_CONDITION = re.compile(r"this verb works only when\b", re.I)


class StateFileError(Exception):
    """A --state-file that a place cannot start from. The file is left as it is."""


def _stored_adjectives(kind) -> set:
    return {name for name, adjective in kind.adjectives.items() if adjective.stored}


_PARAM_PREPS = (
    "with", "from", "for", "at", "by", "in", "on", "of",
    "as", "under", "over", "into", "onto", "through", "across", "about",
)
_DIGIT_WORDS = {
    "0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
    "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine",
}


def _place_slug(place: str) -> str:
    return "_".join(place.strip().casefold().split())


def _crossing_words(crossing_id: str, kinds=()) -> str:
    """Words for the verb that carries a crossing out. One that means something by itself is joined to its neighbour."""
    meaning = KEYWORDS | {word.casefold() for kind in kinds for said in (kind.word, kind.plural) for word in said.split()}
    words = []
    for part in crossing_id.replace("-", "_").split("_"):
        if not part:
            continue
        if part.isdigit():
            words.extend(_DIGIT_WORDS[ch] for ch in part)
        else:
            letters = "".join(ch for ch in part.casefold() if ch.isalpha())
            if letters and words and (letters in meaning or words[-1] in meaning):
                words[-1] += letters
            elif letters:
                words.append(letters)
    return " ".join(words) or "step"


def _article(word: str) -> str:
    return "an" if word[:1].lower() in "aeiou" else "a"


_PLACEHOLDERS = {"text": '""', "number": "0", "money": "$0", "percent": "0%", "yes or no": "no", "time": "0 seconds",
                 "date": 'the date "2000-01-01"'}


def _placeholder(compiler, name: str, type_key: str) -> str:
    """The sentence that makes a variable whose value is always set before it is read."""
    shown = compiler.type_text(type_key)
    if is_opt(type_key):
        value = "nothing"
    elif type_key in _PLACEHOLDERS:
        value = _PLACEHOLDERS[type_key]
    elif is_list(type_key):
        value = f"an empty {shown}"
    elif compiler.is_measure_type(type_key):
        value = f"0 {compiler.base_unit(type_key)}"
    elif compiler.is_currency(type_key):
        symbol = compiler.currencies.get(type_key, (None, 2))[0]
        value = f"{symbol}0" if symbol else f"{type_key} 0"
    else:
        shown, value = f"{shown}, if any", "nothing"
    return f"Let {name} ({shown}) be {value}."


def _unfreeze(obj):
    if hasattr(obj, "items"):
        return {k: _unfreeze(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_unfreeze(v) for v in obj]
    return obj


def _render_block_lines(line, indent_delta: int = 0) -> list[str]:
    pad = " " * max(0, line.indent + indent_delta)
    out = [pad + line.text.strip()]
    for child in line.children:
        out.extend(_render_block_lines(child, indent_delta))
    return out


def _render_cross_sentence(frame, indent: int) -> str:
    pad = " " * max(0, indent)
    parts = [f'Cross to the {frame.to_place} as "{frame.crossing_id}"']
    if frame.key_expr is not None:
        parts.append(f"keyed by {frame.key_expr.text}")
    if frame.input_specs:
        names = [name for name, _, _ in frame.input_specs]
        parts.append("sending " + _join_names(names))
    if frame.output_specs:
        names = [name for name, _, _ in frame.output_specs]
        parts.append("receiving " + _join_names(names))
    return pad + " ".join(parts) + "."


def _join_names(names: list[str]) -> str:
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} and {names[1]}"
    return ", ".join(names[:-1]) + f", and {names[-1]}"


def _render_with_crossings(line, crossing_at: dict, indent_delta: int = 0) -> list[str]:
    out = [" " * max(0, line.indent + indent_delta) + line.text.strip()]
    for child in line.children:
        if spot_of(child) in crossing_at:
            frame = crossing_at[spot_of(child)]
            out.append(_render_cross_sentence(frame, child.indent + indent_delta))
        else:
            out.extend(_render_with_crossings(child, crossing_at, indent_delta))
    return out


def _line_spans_by_kind(compiler):
    kind_places = {}
    never_leave_by_kind = {}
    for kname in compiler.kinds:
        place, never = _kind_residence(compiler, kname)
        if place is not None:
            kind_places[kname] = place
            if never:
                never_leave_by_kind[kname] = place
    return kind_places, never_leave_by_kind


def _transitive_touches(compiler):
    verb_touches = {}
    for vid, entries in getattr(compiler, "location_verb_touches", {}).items():
        acc = set()
        for locks, _ in entries:
            acc.update(locks)
        verb_touches[vid] = acc
    workout_touches = {}
    for wid, entries in getattr(compiler, "location_workout_touches", {}).items():
        acc = set()
        for locks, _ in entries:
            acc.update(locks)
        workout_touches[wid] = acc
    changed = True
    while changed:
        changed = False
        for caller_verb, callee_proc, current_place, _, in_reaction, _ in getattr(compiler, "location_call_edges", ()):
            if caller_verb is None or current_place is not None or in_reaction:
                continue
            extra = verb_touches.get(id(callee_proc), set())
            if extra:
                dst = verb_touches.setdefault(id(caller_verb), set())
                before = len(dst)
                dst.update(extra)
                if len(dst) > before:
                    changed = True
        for caller_kind, caller, workout, current_place, _, _ in getattr(compiler, "location_workout_edges", ()):
            if caller is None or current_place is not None or caller_kind in ("top", "reaction"):
                continue
            extra = workout_touches.get(id(workout), set())
            if extra:
                target = verb_touches if caller_kind == "verb" else workout_touches
                dst = target.setdefault(id(caller), set())
                before = len(dst)
                dst.update(extra)
                if len(dst) > before:
                    changed = True
    return verb_touches, workout_touches


def _only_place(touches, owner):
    """The place of a verb or worked-out value that works on the things of one place."""
    places = {place for _, place, _ in touches.get(id(owner), ())}
    return next(iter(places)) if len(places) == 1 else None


def _extract_forbidden_markers(compiler, files, never_leave_by_kind):
    markers_by_place: dict[str, set[str]] = {}
    for kname, place in never_leave_by_kind.items():
        K = compiler.kinds[kname]
        bucket = markers_by_place.setdefault(place, set())
        bucket.add(K.word)
        for line in (group.line for file in files if K.unit in (file.unit, *file.unit.uses, *file.unit.aliases.values())
                     for group in file.groups):
            low = line.text.strip().casefold()
            if re.match(rf"^there\s+is\s+(?:a|an)\s+{re.escape(K.word.casefold())}\b", low):
                m_call = re.search(r"\bcalled\s+([A-Za-z][A-Za-z ]*?)(?:\s+whose\b|\.)", line.text)
                if m_call:
                    bucket.add(m_call.group(1).strip())
                for m_str in re.finditer(r'"([^"\\]*(?:\\.[^"\\]*)*)"', line.text):
                    if len(m_str.group(1)) >= 3:
                        bucket.add(m_str.group(1))
    return markers_by_place


def _times_said(marker: str, text: str) -> int:
    """A name of one or two letters is part of many words, so it counts only where it stands alone."""
    if len(marker) > 2:
        return text.count(marker)
    return len(re.findall(rf"(?:(?<![^\W\d_])|(?<=\\[nrt])){re.escape(marker)}(?![^\W\d_])", text))


def _assert_no_forbidden_leak(text: str, target_label: str, owner_place: str | None, forbidden_markers: dict,
                              fixed_text=lambda: "", own_names=lambda owner: ()):
    """`fixed_text` gives what this file says whatever the program is, so that its words aren't taken for private ones.
    `own_names` gives the names that places other than the owner define, since two files may use one word."""
    for other_place, markers in forbidden_markers.items():
        if other_place == owner_place:
            continue
        public = own_names(other_place)
        for marker in markers:
            if marker and marker.lower() not in public and _times_said(marker, text) > _times_said(marker, fixed_text()):
                raise EnglishError(
                    f'Residency build check failed: data "{marker}" from {other_place} appeared in {target_label}.',
                    stage="compile",
                    teach="privacy",
                )


def _forgettable(compiler):
    return compiler.structured.forgettable_fields if compiler.structured else ()


def _refuse_retention(compiler):
    expiring = sorted(compiler.structured.expiring_fields) if compiler.structured else []
    if not expiring:
        return
    kind, name = expiring[0]
    raise EnglishError(
        f"A program can't be split into places while {article(kind)}'s {name} is expiring: a served place's clock "
        f"stands still between requests, so it would keep the {name} past its time.",
        hint="Run the program as it is, which plays every place itself.",
        stage="compile",
    )


def _with_what_they_use(compiler, lines):
    """These sentences, those under them, and those of every verb or value they use, with the verb used."""
    used = {}
    for line, callee, *_ in compiler.dependencies.ran:
        if line is not None:
            used.setdefault((id(line.unit), line.number), []).append(callee)
    seen, waiting = set(), list(lines)
    while waiting:
        line = waiting.pop()
        waiting.extend(line.children)
        yield line, None
        for callee in used.get((id(line.unit), line.number), ()):
            yield line, callee
            if id(callee) not in seen and callee.line is not None:
                seen.add(id(callee))
                waiting.append(callee.line)


def _charge_among(compiler, lines):
    for line, callee in _with_what_they_use(compiler, lines):
        if callee is not None and getattr(callee, "spends_expr", None) is not None:
            return f'"{callee.verb}" declares a charge ({where_is(callee.line)})'
        if callee is None and re.search(r"\bask the model\b|\bjudge\b", line.text, re.I):
            return f"{where_is(line)} asks a model or a judge"
    return None


def _refuse_a_limit_left_behind(compiler, top_lines, crossings):
    """An allowance or a delegated limit stays where its sentence runs, so it can't hold back a charge made across."""
    across = {(id(frame.line.unit), frame.line.number): frame for frame in crossings}
    waiting = list(top_lines)
    while waiting:
        line = waiting.pop(0)
        waiting.extend(line.children)
        text = line.text.strip()
        delegated = re.match(r"authorize\b.*\bup to\b", text, re.I)
        if not delegated and not re.match(r"within an allowance\b", text, re.I):
            continue
        reached = [line] if not delegated else list(top_lines)
        frames = [across[key] for each, _ in _with_what_they_use(compiler, reached)
                  if (key := (id(each.unit), each.number)) in across]
        charge = next(filter(None, (_charge_among(compiler, frame.body_lines) for frame in frames)), None)
        if charge is not None:
            raise EnglishError(
                f'A program can\'t be split into places while {where_is(line)} ("{text.rstrip(":.")}") limits what is '
                f"charged and {charge} across a crossing: the limit stays where it is, so nothing would hold the charge "
                f"back at the other place.",
                hint="Put the limit inside the block at the other place, or run the program as it is.",
                stage="compile",
            )


def _without_an_actor_there(lines):
    for line in lines:
        if not re.match(r"acting as\b", line.text.strip(), re.I):
            yield line
            yield from _without_an_actor_there(line.children)


def _way_down(line, wanted):
    """The sentences from one down to another inside its block, or None."""
    if line is wanted:
        return [line]
    for child in line.children:
        way = _way_down(child, wanted)
        if way is not None:
            return [line, *way]
    return None


def _refuse_an_outage_left_to_another_place(crossings):
    """A "Try" at the place that asked can't catch what fails at the place that answers."""
    by_id = {frame.crossing_id: frame for frame in crossings}
    for frame in crossings:
        outer = by_id.get(frame.parent_crossing_id)
        way = _way_down(outer.line, frame.line) if outer is not None else None
        if way and not any(re.match(r"try\b", line.text.strip(), re.I) for line in way):
            raise EnglishError(
                f"The {frame.from_place} can fail to reach the {frame.to_place}, and the \"Try\" around this is carried "
                f"out by the {outer.from_place}.", frame.line,
                hint=f'Put this block inside a "Try:" of its own, under "On the {frame.from_place}:", with "If that '
                     f'fails because of a network outage:" after it.', stage="compile", teach="place_values")


def _refuse_an_actor_left_behind(compiler, crossings):
    """Who is acting is known where "Acting as" is carried out. A request can't say it, since anyone could claim it."""
    governed = {spot_of(line): proc.verb for proc, _, _, line, _ in compiler.authority_checks
                if compiler.authority_rules.get(proc.verb) or getattr(proc, "needs_actor", False)}
    for frame in crossings:
        for line in _without_an_actor_there(frame.body_lines):
            verb = governed.get(spot_of(line))
            if verb is not None:
                raise EnglishError(
                    f'"{verb}" needs to know who is acting, and that isn\'t sent from the {frame.from_place} to the '
                    f"{frame.to_place}: a request could claim to come from anyone.", line,
                    hint=f'Check who is acting on the {frame.from_place}, before the block for the {frame.to_place}, or '
                         f'write "Acting as <actor>:" inside that block for one who acts there.',
                    stage="compile", teach="authority")


def _all_it_sets_going(compiler, frame):
    """The sentences a request starts and what they change, through verbs, even later ones, and reactions."""
    lines, changed, read = list(frame.body_lines), list(frame.effects.changes), set()
    while True:
        for _, callee in _with_what_they_use(compiler, lines):
            if callee is not None and id(callee) not in read:
                read.add(id(callee))
                changed += getattr(getattr(callee, "effects", None), "changes", ())
        sentences, heard = Effects(), []
        sentences.changes = changed
        changes = compiler.with_reactions(sentences, heard).changes
        known = {spot_of(line) for line in lines}
        more = [each.body_of.line for each in heard
                if getattr(each, "body_of", None) is not None and spot_of(each.body_of.line) not in known]
        if not more:
            return lines, changes
        lines += more


def _for_whoever_reaches(compiler, frame):
    """What a request to the other place does that rests on who is asking, as (words, line)."""
    if frame.effects is None:
        return
    lines, changes = _all_it_sets_going(compiler, frame)
    rules = [(verb, rule) for verb, found in compiler.authority_rules.items() for rule in found]
    for line, callee in _with_what_they_use(compiler, lines):
        text = line.text.strip().rstrip(".:")
        if callee is not None:
            continue
        erased = compiler.erasing_sites.get(spot_of(line))
        if erased is not None:
            yield f"forget a {compiler.word_of(erased[0])}'s {erased[1]}", line
        if re.match(r"acting as\b", text, re.I):
            yield f"act as {text.split(None, 2)[2]}", line
        elif re.match(r"(authorize|revoke)\b", text, re.I):
            yield "lend or take back a permission", line
        elif re.match(r"undo\b", text, re.I) and rules:
            yield "undo a step", line
    for key, _, line in changes:
        if line is not None and re.match(r"undo\b", line.text.strip(), re.I):
            continue
        if (key[0] == "things" and line is not None and re.search(r"(?:^|,)\s*remove\b", line.text.strip(), re.I)
                and any(_related(compiler, key[1], kind) and compiler.forgettable_fields(kind)
                        for kind in compiler.kinds)):
            yield f"remove a {compiler.word_of(key[1])}, and with it what could be forgotten", line
        for verb, rule in rules:
            if _the_rule_asks(compiler, rule, key):
                yield f'change {_what_changes(compiler, key)}, which decides who may "{verb}"', line or frame.line


def _the_rule_asks(compiler, rule, change):
    """Whether a change can alter what a "may" rule's condition says."""
    if change[0] == "things":
        word = re.escape(compiler.word_of(change[1]))
        counted = r"(?:every|no|all|any|there is|there are|number of)"
        return bool(re.search(rf"\bwhen\b.*\b{counted}\b.*\b{word}s?\b", rule.line.text, re.I))
    for read, _ in getattr(rule.effects, "reads", ()):
        if change[0] not in ("field", "mark"):
            if read[0] == change[0] and (read[1] is change[1] if read[0] == "var" else read[1] == change[1]):
                return True
        elif read[0] in ("field", "mark") and _related(compiler, read[1], change[1]):
            asked = {(read[0], read[2])} if read[2] != "*" else _asked_by_adjectives(compiler, rule, read[1])
            if asked is None or change[2] == "*" or (change[0], str(getattr(change[2], "name", change[2]))) in asked:
                return True
    return False


def _asked_by_adjectives(compiler, rule, kind_name):
    """A condition naming an adjective is noted as reading any property. What the adjective reads says which."""
    K = compiler.kinds[kind_name]
    found = set()
    for word, adjective in K.adjectives.every():
        if re.search(rf"\b{re.escape(word)}\b", rule.line.text, re.I):
            reads = read_by(compiler, K, adjective)
            if reads is None:
                return None
            found |= reads
    return found or None


def _what_changes(compiler, key):
    if key[0] == "var":
        return f'"{key[1].name}"'
    if key[0] == "mark":
        return f"which {compiler.word_of(key[1])} is {key[2]}"
    if key[0] == "field":
        return f"a {compiler.word_of(key[1])}'s {key[2]}"
    if key[0] == "things":
        return f"which {compiler.word_of(key[1])} there is"
    return "what a rule reads"


_SAYS = re.compile(r"(?:^|,\s)(?:say|show|ask(?!\s+the\s+model))\b", re.I)


def _said_elsewhere(compiler, crossings):
    """A note on the sentences that show something at a place that serves requests."""
    said, carried_to = defaultdict(dict), {}
    for frame in sorted(crossings, key=lambda each: each.line.indent):
        carried_to.update(dict.fromkeys(spots(frame.line), frame.to_place))
    for frame in crossings:
        if frame.effects is not None:
            for line, _ in _with_what_they_use(compiler, _all_it_sets_going(compiler, frame)[0]):
                if carried_to.get(spot_of(line), frame.to_place) == frame.to_place and _SAYS.search(re.sub(r'"[^"]*"', '""', line.text.strip())):
                    said[frame.to_place][spot_of(line)] = line
    return [f"what the {place} says or asks is shown where the {place} runs: {_where_lines_are(list(lines.values()))}"
            for place, lines in sorted(said.items())]


def _who_may_reach(compiler, crossings):
    """A served place can't tell who is asking, so it does for others only what the program says anyone may."""
    trusted = {choice.place: choice for choice in _choices.chosen(compiler) if choice.shape == "reach"}
    found: dict[str, dict] = {}
    for frame in crossings:
        for words, line in _for_whoever_reaches(compiler, frame):
            found.setdefault(frame.to_place, {}).setdefault(words, line)

    def listed(place):
        return "; and ".join(f"{words} ({where_is(line)})" for words, line in found[place].items())

    for place in found:
        if place not in trusted:
            raise EnglishError(
                f"A served place can't tell who is asking, so anyone who reaches the {place} could have it "
                f"{listed(place)}.", next(iter(found[place].values())),
                hint=f'If that is all right, as on a network that only your own people can reach, write "Anyone who '
                     f'reaches the {place} may act there." at the top level.',
                stage="compile", teach="authority")
    return [f"anyone who reaches the {place} may act there ({where_is(choice.line)}), so a request can have it "
            f"{listed(place)}" if place in found else
            f"anyone who reaches the {place} may act there ({where_is(choice.line)}); no request rests on who asks"
            for place, choice in trusted.items()]


def build_places(source: str, *, folder=None, name=None, peer_urls: dict[str, str] | None = None) -> BuildArtifact:
    """Compile a multi-place program and emit one standalone program per place, browser bundle, and typed schemas."""
    program = compile_source(source, folder=folder, name=name)
    compiler = program.compiler
    places = sorted(getattr(compiler, "location_places", ()))
    if not places:
        raise EnglishError(
            'This program has no declared places. Declare places with "A <kind> lives on <place>." and "On <place>:".',
            stage="compile",
        )
    _refuse_retention(compiler)

    files_read = _files_of(compiler, source)
    several = len(files_read) > 1
    kind_places, never_leave_by_kind = _line_spans_by_kind(compiler)
    verb_touches, workout_touches = _transitive_touches(compiler)

    read_here = {file.unit for file in files_read}
    verb_at = {spot_of(shape.line): shape for _, proc in compiler.procs.every() for shape in proc.shapes
               if shape.unit in read_here and shape.line is not None}
    workout_at = {spot_of(workout.line): workout for _, workout in compiler.workouts.every()
                  if workout.unit in read_here and workout.line is not None}

    crossings = list(getattr(compiler, "location_crossings", ()))
    _refuse_an_actor_left_behind(compiler, compiler.location_crossings)
    _refuse_an_outage_left_to_another_place(compiler.location_crossings)
    _refuse_a_limit_left_behind(compiler, [line for file in files_read for group in file.groups for line in group.lines],
                                crossings)
    reach_notes = _who_may_reach(compiler, crossings) + _said_elsewhere(compiler, crossings)
    crossing_at = {spot_of(frame.line): frame for frame in crossings}

    _refuse_a_crossing_from_several_places(crossings)
    begins_at = getattr(compiler, "location_verb_entry_place", {})
    entry_place = _where_the_program_begins(compiler, crossings, begins_at) or places[0]
    _refuse_a_reaction_after_the_reply(compiler, entry_place)
    begins = {spot for spot, verb in verb_at.items() if id(verb) in begins_at}
    begins |= {spot_of(body.line) for _, body in getattr(compiler, "location_reaction_homes", {}).values()}
    owned = {spot: begins_at.get(id(verb)) or _only_place(verb_touches, verb) for spot, verb in verb_at.items()}
    owned |= {spot: _only_place(workout_touches, workout) for spot, workout in workout_at.items()}
    needs = Needs(compiler, files_read, crossings, kind_places, never_leave_by_kind, entry_place, program.steps)
    parts = needs.settle(owned)
    needs.refuse_a_revision_made_elsewhere(program.steps)

    def written(piece):
        if piece.said is not None:
            return [piece.said]
        return [text for line in piece.group.lines
                for text in (_render_with_crossings(line, crossing_at) if spot_of(line) in begins
                             else _render_block_lines(line))]

    handlers = {place: {} for place in places}
    manifest_crossings = {}
    own_kinds = [kind for kind in compiler.kinds.values() if kind.unit in read_here]
    for frame in crossings:
        cwords = _crossing_words(frame.crossing_id, own_kinds)
        handler_verb = f"handle crossing {cwords}"
        target_lines = handlers[frame.to_place].setdefault(frame.line.unit, [])
        target_lines.append("")

        reply_vars = {}
        for out_name, _, out_type in frame.output_specs:
            rvar = f"crossing response {cwords} {out_name}"
            reply_vars[out_name] = rvar
            target_lines.append(_placeholder(compiler, rvar, out_type))

        input_names = [name for name, _, _ in frame.input_specs]
        out_name_set = {name for name, _, _ in frame.output_specs}
        param_parts = []
        param_preps = []
        mutable_copies = []
        for idx, (in_name, _, in_type) in enumerate(frame.input_specs):
            t_text = compiler.type_text(in_type)
            param_name = f"incoming {in_name}" if in_name in out_name_set else in_name
            if in_name in out_name_set:
                mutable_copies.append((in_name, param_name, t_text))
            piece = f"{_article(param_name)} {param_name} ({t_text})"
            if idx == 0:
                param_parts.append(piece)
                param_preps.append(None)
            else:
                prep = _PARAM_PREPS[idx - 1]
                param_parts.append(f"{prep} {piece}")
                param_preps.append(prep)

        sig = " " + " ".join(param_parts) if param_parts else ""
        target_lines.append(f"To {handler_verb}{sig}:")
        target_lines += _conditions_on_what_is_sent(frame, files_read, verb_at, needs, set(input_names) - out_name_set)
        for local_name, param_name, t_text in mutable_copies:
            target_lines.append(f"  Let {local_name} ({t_text}) be {param_name}.")
        in_name_set = set(input_names)
        for out_name, _, out_type in frame.output_specs:
            if out_name not in in_name_set:
                target_lines.append("  " + _placeholder(compiler, out_name, out_type))

        body_lines = needs.as_written(frame.line).children
        deeper = 4 - min((ch.indent for ch in body_lines), default=4)
        target_lines.append(f"  On the {frame.to_place}:")
        for child in body_lines:
            if spot_of(child) in crossing_at:
                target_lines.append(_render_cross_sentence(crossing_at[spot_of(child)], child.indent + deeper))
            else:
                target_lines.extend(_render_with_crossings(child, crossing_at, indent_delta=deeper))
        for out_name, _, _ in frame.output_specs:
            target_lines.append(f"  Set {reply_vars[out_name]} to {out_name}.")

        manifest_crossings[frame.crossing_id] = {
            "from": frame.from_place,
            "to": frame.to_place,
            "parent": frame.parent_crossing_id,
            "handler_verb": handler_verb,
            "inputs": [
                {"name": in_name, "type": in_type, "type_text": compiler.type_text(in_type), "prep": prep}
                for (in_name, _, in_type), prep in zip(frame.input_specs, param_preps)
            ],
            "outputs": [
                {"name": out_name, "type": out_type, "type_text": compiler.type_text(out_type), "reply_var": reply_vars[out_name]}
                for out_name, _, out_type in frame.output_specs
            ],
            "request_schema": _unfreeze(frame.request_adapter.schema),
            "reply_schema": _unfreeze(frame.reply_adapter.schema),
        }

    place_files = {}
    web_places = {}
    web_notes: list[str] = []
    files: dict[str, bytes] = {}
    warnings: list[str] = []
    forbidden_markers = _extract_forbidden_markers(compiler, files_read, never_leave_by_kind)

    for place in places:
        slug = _place_slug(place)
        rel = f"{slug}/program.english"
        place_files[place] = rel
        own_names = partial(needs.names_at, place)
        with _part_folder(folder, several) as part_folder:
            part = _without_what_it_can_do_without(
                parts[place], lambda pieces: _write_part(files_read, pieces, written, handlers[place]),
                lambda texts: _compile_part(texts, part_folder, rel, several))
            parts[place], texts, compiled = part
            needs.refuse_other_names_for_kinds(place, compiled.compiler)
            program_text = texts[MAIN_FILE]
            for file_name, text in texts.items():
                _assert_no_forbidden_leak(text, f"{place}'s build", place, forbidden_markers, own_names=own_names)
                files[f"{slug}/{file_name}"] = text.encode("utf-8")

            if place == "customer device":
                peers_map = dict(peer_urls or {})
                for cid, spec in manifest_crossings.items():
                    if spec["from"] == place:
                        peers_map.setdefault(spec["to"], "")
                try:
                    web_art = build_web_app(
                        program_text,
                        folder=part_folder,
                        name=rel,
                        place_peers=peers_map,
                    )
                except EnglishError as err:
                    warnings.append(f"Browser build for {place} skipped: {err.message}")
                else:
                    web_prefix = f"{slug}/web"
                    web_places[place] = f"{web_prefix}/index.html"
                    web_notes += [f"{web_prefix}/{note}" for note in web_art.notes]
                    empty_page = lru_cache(lambda: build_web_app("", place_peers=peers_map).files)
                    for wrel, wbytes in web_art.files.items():
                        decoded = wbytes.decode("utf-8", errors="ignore")
                        _assert_no_forbidden_leak(decoded, f"{web_prefix}/{wrel}", place, forbidden_markers,
                                                  lambda: empty_page().get(wrel, b"").decode("utf-8", errors="ignore"), own_names)
                        files[f"{web_prefix}/{wrel}"] = wbytes

    manifest = {
        "format": "EnglishScript Places Build 1",
        "source": Path(name).name if name else "program.english",
        "entry_place": entry_place,
        "places": places,
        "place_files": place_files,
        "web_places": web_places,
        "crossings": manifest_crossings,
    }
    if _forgettable(compiler):
        manifest["values_in_logs"] = False
    manifest_text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _assert_no_forbidden_leak(manifest_text, "manifest.json", None, forbidden_markers,
                              own_names=needs.names_outside)
    files["manifest.json"] = manifest_text.encode("utf-8")
    for place in places:
        slug = _place_slug(place)
        text = json.dumps(_own_manifest(manifest, place), ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        _assert_no_forbidden_leak(text, f"{slug}/manifest.json", place, forbidden_markers,
                                  own_names=partial(needs.names_at, place))
        files[f"{slug}/manifest.json"] = text.encode("utf-8")

    notes = [f"{place}: {_where_lines_are([piece.group.line for piece in parts[place]])}" for place in places] + web_notes + reach_notes
    left_out = needs.left_out(parts)
    if left_out:
        notes.append(f"in no part, because no place needs it: {_where_lines_are(left_out)}")
    notes += [f'the permission on {where_is(line)} ("{line.text.strip()}") is in no part, since no part runs what it '
              f"governs" for line in left_out if re.match(r"only\b.*\bmay\b", line.text.strip(), re.I)]
    return BuildArtifact(
        files=files,
        routes=tuple(places),
        target="places",
        warnings=tuple(warnings),
        notes=tuple(notes),
    )


def _where_the_program_begins(compiler, crossings, begins_at):
    """The place of the first verb the program's own sentences call that has one, or else of the first crossing."""
    calls = {}
    for caller, callee, place, _, in_reaction, _ in getattr(compiler, "location_call_edges", ()):
        if place is None and not in_reaction:
            calls.setdefault(id(caller) if caller is not None else None, []).append(callee)
    seen, waiting = set(), list(calls.get(None, ()))
    while waiting:
        verb = waiting.pop(0)
        if id(verb) in begins_at:
            return begins_at[id(verb)]
        if id(verb) not in seen:
            seen.add(id(verb))
            waiting = calls.get(id(verb), []) + waiting
    crossed = (frame.from_place for frame in crossings if frame.parent_crossing_id is None and frame.from_place)
    return next(crossed, None) or next(iter(begins_at.values()), None)


def _conditions_on_what_is_sent(frame, files_read, verb_at, needs, sent) -> list[str]:
    """What the verb around a crossing needs of its roles, for the other place to check what reaches it."""
    file = next(file for file in files_read if file.unit is frame.line.unit)
    head = file.group_at[frame.line.number].line
    verb = verb_at.get(spot_of(head))
    if verb is None:
        return []
    kept_back = [param.name for param in verb.params if param.name not in sent]
    return [f"  {line.text.strip()}" for line in head.children
            if _CONDITION.match(line.text.strip()) and not line.children and not needs.used[spot_of(line)]
            and not any(re.search(rf"\b{re.escape(name)}\b", line.text, re.I) for name in kept_back)]


def _refuse_a_crossing_from_several_places(crossings):
    for frame in crossings:
        callers = getattr(frame, "called_from", ())
        if not callers:
            continue
        said = [f"the {place}" if place else "outside every place" for place in callers]
        raise EnglishError(
            f'"{frame.verb_name}" crosses to the {frame.to_place} here, and it is called from {join_words(said)}. '
            "The parts can't yet carry out one verb from different places.", frame.line,
            hint=f"Write a verb for each place that calls it, or put the call under "
                 f'"On the {frame.to_place}:" there and take that sentence out of the verb.',
            stage="compile", teach="place_values")


def _refuse_a_reaction_after_the_reply(compiler, entry_place):
    """A place that only answers requests carries nothing out between them."""
    homes = getattr(compiler, "location_reaction_homes", {})
    for _, effects in compiler.reaction_effects:
        home, _ = homes.get(id(effects.body_of), (None, None))
        if home is None or home == entry_place:
            continue
        if getattr(effects, "delayed", False):
            raise EnglishError(
                f"This reaction runs some time after the sentence that set it off, and the {home} carries nothing "
                "out once it has answered a request. It would never run there.", effects.line,
                hint='Let it run at once, with "becomes" or "changes" and no time.',
                stage="compile", teach="place_values")
        waits = _wait_in(compiler, effects.body_of)
        if waits is not None:
            raise EnglishError(
                f"This reaction waits for a time or a condition ({where_is(waits)}), and the sentence that sets it off "
                f"doesn't wait for the reaction. The {home} has answered the request by then, and it carries nothing "
                "out between requests.", effects.line,
                hint=f'Take "{waits.text.strip().rstrip(":")}" out of the reaction. The request can wait itself, in a '
                     f'sentence under "On the {home}:", before it does what sets the reaction off.',
                stage="compile", teach="place_values")


def _wait_in(compiler, body):
    """The first sentence that waits for a time or a condition in a reaction's body or in a verb it uses."""
    sleeps, uses = compiler.timing.sleeps, defaultdict(list)
    for caller, callee, *_ in _all_calls(compiler):
        uses[id(caller)].append(callee)
    seen, waiting = set(), [body]
    while waiting:
        verb = waiting.pop(0)
        if id(verb) in sleeps:
            return sleeps[id(verb)]
        if id(verb) not in seen:
            seen.add(id(verb))
            waiting += uses[id(verb)]
    return None


def _files_of(compiler, source) -> list:
    """The files of the program, itself first and then its chapters, in the order in which they are first used."""
    chapters = [unit for unit in compiler.chapters.values() if unit is not compiler.main]
    _refuse_chapters_it_cannot_divide(compiler, chapters)
    entries = {}
    said = [each for each in compiler.defined if each[1] not in compiler.stand_ins]
    for (_, _, _, line, *_), entry in zip(said, _table(compiler)["names"]):
        entries.setdefault(line.unit, []).append(entry)
    found = []
    compiler.retention_sources.clear()
    for unit in (compiler.main, *chapters):
        prepared = compiler.prepare_source(source if unit is compiler.main else unit.source, unit)
        prepared = _retention.with_the_promise(prepared, _forgettable(compiler))
        inherited = None if unit is compiler.main else compiler.main.version_line
        found.append(File(unit, prepared, read_source(prepared, unit=unit, inherited_version=inherited), compiler,
                          entries.get(unit, [])))
    return found


def _reads_for_itself(compiler, unit) -> bool:
    """Whether structured English, rather than ordinary sentences, is what this file is written in."""
    return compiler.structured is not None and compiler.structured.reads(unit.source, Path(unit.path) if unit.path else None)


def _refuse_chapters_it_cannot_divide(compiler, chapters):
    def refuse(message, unit, hint):
        raise EnglishError(message, unit.used_at, hint=hint, stage="compile", teach="chapter")

    for unit in chapters:
        if compiler.constitutions:
            refuse("A program with a constitution can't be built into a part for each place when it uses chapters.", unit,
                   "Run as it is, the program plays every place itself.")
        if compiler.project:
            refuse("A program with a project.english can't be built into a part for each place when it uses chapters.",
                   unit, "Run as it is, the program plays every place itself.")
        if any(getattr(each, "source_language", None) or _reads_for_itself(compiler, each) for each in (compiler.main, unit)):
            refuse("A program that uses chapters can be built into a part for each place only when it is written in "
                   "ordinary EnglishScript.", unit, "Run as it is, the program plays every place itself.")
        if getattr(unit, "chapter_pin", None):
            refuse(f"{unit.title[0].upper()}{unit.title[1:]} is pinned, and each place would get only some of its "
                   "sentences, which no longer match the pin.", unit,
                   "Take the pin out of the sentence to build the program.")
        file = Path(unit.file)
        if file.is_absolute() or ".." in file.parts or unit.file.lower() == MAIN_FILE:
            refuse(f"The program can't be built into parts with {unit.title}, because of where its file is.", unit,
                   f"Put it beside the program, in a file that isn't called {MAIN_FILE}.")


@contextmanager
def _part_folder(folder, several):
    """Where a part is compiled: beside the program, or, if it has chapters, in a folder with only its own files."""
    if not several:
        yield folder
        return
    with tempfile.TemporaryDirectory(prefix="englishscript-part-") as own:
        yield own


def _write_part(files_read, pieces, written, handlers) -> dict[str, str]:
    """{the name of a file: its text} for one place."""
    texts = {}
    for file in files_read:
        lines = [text for piece in pieces if piece.unit is file.unit for text in written(piece)]
        lines += handlers.get(file.unit, [])
        text = "\n".join(lines).strip() + "\n"
        if file.unit.kind != "chapter":
            texts[MAIN_FILE] = text if text.strip() else 'Let place ready be "yes".\n'
        elif text.strip():
            texts[file.unit.file] = text
    return texts


def _compile_part(texts, folder, name, several):
    if not several:
        return compile_source(texts[MAIN_FILE], folder=folder, name=name)
    for path in Path(folder).rglob("*.english"):
        path.unlink()
    for file_name, text in texts.items():
        path = Path(folder, file_name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return compile_source(texts[MAIN_FILE], folder=folder, name=MAIN_FILE)


def _without_what_it_can_do_without(pieces, write, compile_part):
    """(the pieces, {file: text}, the program) of a part, without the "Use" sentences that nothing there needs."""
    texts = write(pieces)
    compiled = compile_part(texts)
    doubts = [piece for piece in pieces if not piece.sure]
    for doubtful in doubts:
        fewer = [piece for piece in pieces if piece is not doubtful]
        fewer_texts = write(fewer)
        try:
            compile_part(fewer_texts)
        except EnglishError:
            continue
        pieces, texts = fewer, fewer_texts
    if doubts:
        compiled = compile_part(texts)
    return pieces, texts, compiled


def _own_manifest(manifest: dict, place: str) -> dict:
    """What one place has to know: its own program, and the crossings it sends or receives."""
    crossings = {}
    for cid, spec in manifest["crossings"].items():
        if spec["to"] == place:
            crossings[cid] = {key: value for key, value in spec.items() if key != "parent"}
        elif spec["from"] == place:
            crossings[cid] = {key: spec[key] for key in ("from", "to", "request_schema", "reply_schema")}
    own = {"format": manifest["format"], "place": place, "program": "program.english", "crossings": crossings}
    return own | {key: manifest[key] for key in ("values_in_logs",) if key in manifest}


def _logged(entry: dict, manifest: dict) -> dict:
    """A log outlives `Forget`, so in a program that forgets it says what was carried out but not with which values."""
    if manifest.get("values_in_logs", True):
        return entry
    return {key: value for key, value in entry.items() if key not in ("request", "reply")}


def _where_lines_are(lines) -> str:
    """ "lines 1 to 4; cards.english, line 2"."""
    by_file = {}
    for line in lines:
        by_file.setdefault(line.unit, []).append(line)
    if not by_file:
        return "nothing"
    return "; ".join((f"{unit.file}, " if unit.kind == "chapter" else "") + _line_numbers(own)
                     for unit, own in sorted(by_file.items(), key=lambda each: (each[0].kind == "chapter", each[0].file or "")))


def _line_numbers(lines) -> str:
    """ "lines 1 to 4 and 7"."""
    runs = []
    for number in sorted({line.number for line in lines}):
        if runs and number == runs[-1][1] + 1:
            runs[-1][1] = number
        else:
            runs.append([number, number])
    said = [str(first) if first == last else f"{first} to {last}" for first, last in runs]
    if not said:
        return "nothing"
    return ("line " if len(runs) == 1 and runs[0][0] == runs[0][1] else "lines ") + join_words(said)


def _open_place(build_dir: str | Path, place: str):
    """(the place's own folder, its manifest), from the whole build or from a copy of that folder alone."""
    root = Path(build_dir).resolve()
    for folder in (root / _place_slug(place), root):
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            continue
        if _place_slug(manifest.get("place", "")) == _place_slug(place):
            return folder, manifest
    raise ValueError(f'There is no part for "{place}" in {root}. Build the program again with --build-places.')


def _adapter_from_schema(name: str, src: str, dst: str, raw_schema: dict) -> TransferAdapter:
    closed = _close_schema(raw_schema)
    _check_schema_supported(closed)
    return TransferAdapter(name, src, dst, _freeze_schema(closed))


def _answer_of(opener, request, seconds) -> dict:
    """What the other place answered. Only an answer in its own form is one: anything else is an outage."""
    try:
        with opener.open(request, timeout=seconds) as answer:
            raw = answer.read()
    except urllib.error.HTTPError as error:
        with error:
            raw = error.read()
    try:
        body = json.loads(raw.decode("utf-8"))
    except ValueError as error:
        raise ConnectionError("no answer in the form of a place") from error
    if not isinstance(body, dict) or "ok" not in body:
        raise ConnectionError("no answer in the form of a place")
    return body


def _refused(compiler, error) -> dict:
    """The kind of a problem that a request met, by names that mean the same in the asking part."""
    own = next((kind for _, kind in compiler.problem_kinds.every() if kind.slot == error.own), None)
    return {
        "kind": error.kind if error.own is None else "failure",
        "own": None if own is None else [own.name, _chapter_name(own.unit)],
        "as_written": getattr(error, "as_written", None),
        "recoverable": error.recoverable,
    }


def _chapter_name(unit):
    return unit.title if getattr(unit, "kind", None) == "chapter" else None


def _refusal(compiler, body, place) -> EnglishError:
    """The problem a request met at the other place, as the whole program would have it here."""
    said, refused = str(body.get("error") or "It gave no reason."), body.get("refused")
    if not isinstance(refused, dict):
        return EnglishError(f"The {place} couldn't carry out the request: {said}", stage="run", recoverable=True,
                            problem="network outage")
    own = refused.get("own")
    slot = next((kind.slot for _, kind in compiler.problem_kinds.every()
                 if own == [kind.name, _chapter_name(kind.unit)]), None)
    error = EnglishError(said, stage="run", recoverable=refused.get("recoverable") is not False,
                         problem=own[0] if slot is not None else str(refused.get("kind")), own=slot)
    if isinstance(refused.get("as_written"), bool):
        error.as_written = refused["as_written"]
    return error


class HttpPlaces:
    """Real local-HTTP transport implementing the places crossing protocol."""

    def __init__(self, peers: dict[str, str], *, timeout_seconds: float = 5.0, log_path: str | Path | None = None,
                 manifest: dict | None = None):
        self.manifest = manifest or {}
        self.peers = {k.strip().casefold(): v.rstrip("/") for k, v in peers.items()}
        self.timeout_seconds = float(timeout_seconds)
        self.log_path = Path(log_path) if log_path else None
        self.messages: list[dict] = []
        self.run_id = f"{uuid.uuid4().hex}:"

    def _record(self, entry: dict):
        entry = _logged(entry, self.manifest)
        self.messages.append(entry)
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")

    def cross(self, world, compiler, frame, idempotency_key: str, encoded_request: dict, run_local_body=None):
        target = frame.to_place.casefold()
        base_url = self.peers.get(target) or self.peers.get(_place_slug(target))
        if not base_url:
            raise EnglishError(
                f"No peer address is configured for {frame.to_place}.",
                stage="run",
                recoverable=True,
                problem="network outage",
            )
        url = f"{base_url}/cross/{frame.crossing_id}"
        payload = json.dumps(
            {"idempotency_key": idempotency_key, "inputs": encoded_request},
            ensure_ascii=False,
            sort_keys=True,
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "Idempotency-Key": idempotency_key},
            method="POST",
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            body = _answer_of(opener, req, self.timeout_seconds)
        except (TimeoutError, socket.timeout) as error:
            self._record({
                "crossing": frame.crossing_id,
                "from": frame.from_place,
                "to": frame.to_place,
                "idempotency_key": idempotency_key,
                "request": encoded_request,
                "reply": None,
                "cached": False,
                "fault": "timeout",
            })
            raise EnglishError(
                f"The HTTP call to {frame.to_place} timed out.",
                stage="run",
                recoverable=True,
                problem="timeout",
            ) from error
        except (http.client.RemoteDisconnected, http.client.HTTPException, urllib.error.URLError,
                ConnectionError, OSError) as error:
            self._record({
                "crossing": frame.crossing_id,
                "from": frame.from_place,
                "to": frame.to_place,
                "idempotency_key": idempotency_key,
                "request": encoded_request,
                "reply": None,
                "cached": False,
                "fault": "network outage",
            })
            raise EnglishError(
                f"The HTTP call to {frame.to_place} failed because of a network outage.",
                stage="run",
                recoverable=True,
                problem="network outage",
            ) from error

        if not body.get("ok"):
            refusal = _refusal(compiler, body, frame.to_place)
            self._record({
                "crossing": frame.crossing_id,
                "from": frame.from_place,
                "to": frame.to_place,
                "idempotency_key": idempotency_key,
                "request": encoded_request,
                "reply": None,
                "cached": False,
                "fault": refusal.kind,
            })
            raise refusal
        outputs = frame.reply_adapter.decode(body["outputs"])
        self._record({
            "crossing": frame.crossing_id,
            "from": frame.from_place,
            "to": frame.to_place,
            "idempotency_key": idempotency_key,
            "request": encoded_request,
            "reply": body["outputs"],
            "cached": bool(body.get("cached", False)),
            "fault": None,
        })
        return outputs

    async def cross_async(self, world, compiler, frame, idempotency_key: str, encoded_request: dict, run_local_body_async=None):
        strands = getattr(world, "strands", None)
        if strands is not None and strands.loop is not None:
            import asyncio
            return await Pause((
                "ask",
                lambda now: asyncio.to_thread(self.cross, world, compiler, frame, idempotency_key, encoded_request, None),
            ))
        return self.cross(world, compiler, frame, idempotency_key, encoded_request, None)


def _say_here(text):
    """What a served place says is shown where it runs."""
    print(text, flush=True)


class PlaceServerState:
    """Live compiled world, disk-backed idempotency ledger, and typed crossing handlers for one place."""

    def __init__(
        self,
        build_dir: str | Path,
        place: str,
        *,
        drop_reply_once=(),
        log_path: str | Path | None = None,
        peers: dict[str, str] | None = None,
        state_path: str | Path | None = None,
    ):
        self.build_dir, self.manifest = _open_place(build_dir, place)
        self.place = self.manifest["place"]
        source_path = self.build_dir / self.manifest["program"]
        self.program = compile_source(source_path.read_text(encoding="utf-8"), folder=source_path.parent, name=str(source_path))
        self.compiler = self.program.compiler
        self.peer_transport = HttpPlaces(peers or {}, log_path=log_path, manifest=self.manifest) if peers else None
        self.world = self.program.run(out=_say_here, places=self.peer_transport)
        self.drop_reply_once = set(drop_reply_once)
        self.log_path = Path(log_path) if log_path else None
        self.state_path = Path(state_path).resolve() if state_path else None
        self.idempotency_store: dict[str, dict] = {}
        self.execution_counts: dict[str, int] = {}
        self.known_rules: set[tuple[str, str]] = set()
        self.noted: dict[tuple[str, str], dict] = {}
        self.turn = threading.Lock()
        self.crossings = {}
        for cid, spec in self.manifest["crossings"].items():
            if spec["to"] != self.place:
                continue
            proc = self._find_handler(spec["handler_verb"])
            req_adapter = _adapter_from_schema(f"{cid}:request", spec["from"], spec["to"], spec["request_schema"])
            rep_adapter = _adapter_from_schema(f"{cid}:reply", spec["to"], spec["from"], spec["reply_schema"])
            self.crossings[cid] = (spec, proc, req_adapter, rep_adapter)
        if self.state_path is None:
            return
        self._refuse_what_a_state_file_loses()
        self.kept_at_start = self._outside_the_state_file()
        if self.state_path.is_file():
            self._load_state()

    def _public_variables(self) -> dict:
        def said(binding):
            return f"{binding.name} of {binding.unit.title}" if getattr(binding.unit, "kind", None) == "chapter" else binding.name

        return {binding: said(binding) for binding in self.compiler.globals.names.values()
                if not binding.fixed and not binding.name.startswith("crossing response ")}

    def _a_state_file_holds(self, type_key: str) -> bool:
        compiler = self.compiler
        plain = base(type_key)
        while (ref := compiler.refinements.get(plain)) is not None:
            plain = base(ref.base_type)
        if is_list(plain):
            return self._a_state_file_holds(item_type(plain))
        if is_set(plain):
            return self._a_state_file_holds(set_item_type(plain))
        if is_map(plain):
            return all(self._a_state_file_holds(each) for each in map_types(plain))
        if plain in ("number", "money", "percent", "time", "yes or no", "text", "date"):
            return True
        if plain in compiler.choice_sets:
            return all(self._a_state_file_holds(each) for fields in (compiler.choice_sets[plain].payloads or {}).values()
                       for each in (fields or {}).values())
        if compiler.is_currency(plain):
            return True
        kind = compiler.kinds.get(plain)
        if kind is not None:
            return not kind.is_record or all(self._a_state_file_holds(each) for each in kind.fields.values())
        return compiler.is_measure_type(plain) and not plain.startswith("approximate ")

    def _refuse_what_a_state_file_loses(self):
        """The file keeps the properties and stored adjectives of the things the program starts with."""
        compiler = self.compiler
        effects = [proc.effects for _, proc, _, _ in self.crossings.values()]
        effects += [each for _, each in compiler.reaction_effects]
        changed = {key for each in effects for key, _, _ in each.changes}
        public = self._public_variables()
        lost = sorted(f"make or remove {_article(compiler.kinds[key[1]].word)} {compiler.kinds[key[1]].word}"
                      for key in changed if key[0] == "things" and key[1] in compiler.kinds)
        lost += sorted(f"change the variable {public[key[1]]}" for key in changed
                       if key[0] == "var" and key[1] in public)
        unheld = sorted(
            f"{_article(K.word)} {K.word}'s {name} ({compiler.type_text(type_key)})"
            for K in (compiler.kinds.get(kind) for kind, items in self.world.things.items() if items)
            if K is not None for name, type_key in K.fields.items() if not self._a_state_file_holds(type_key))
        reasons = []
        if lost:
            reasons.append(f"while serving, it can {', '.join(lost)}")
        if unheld:
            reasons.append(f"the file can't hold {', '.join(unheld)}")
        alike = sorted(kind for kind, items in self.world.things.items()
                       if kind in compiler.kinds and len({thing.name for thing in items}) < len(items))
        if alike:
            reasons.append(f"the file finds things by name, and two {compiler.kinds[alike[0]].plural} have the same name")
        if reasons:
            raise StateFileError(
                f"--state-file can't be used with this program: {', and '.join(reasons)}. The file keeps only the "
                f"properties and stored adjectives of the things the program starts with, so the server didn't start. "
                f"Serve it without --state-file.")

    def _outside_the_state_file(self) -> dict:
        world = self.world
        return {
            "things made or removed": sorted((kind, thing.serial) for kind, items in world.things.items()
                                             for thing in items if not thing.removed),
            "public variables": {name: world.globals.vars.get(binding.slot)
                                 for binding, name in self._public_variables().items()},
            "records of events and obligations": {slot: value for slot, value in world.globals.vars.items()
                                                  if isinstance(slot, str) and slot.startswith("\0")},
            "authorizations": [dict(grant) for grant in world.authorizations],
            "claims": dict(world.beliefs),
            "assumptions": dict(world.assumptions),
            "installed revisions": world.code_epoch,
        }

    def _saved(self, value, type_key):
        return to_wire_value(self.compiler, value, type_key, lambda thing: {"kind": thing.kind, "name": thing.name})

    def _restored(self, value, type_key):
        def find(saved):
            for thing in self.world.things.get(saved["kind"], ()):
                if thing.name == saved["name"] and not thing.removed:
                    return thing
            kind = self.compiler.kinds.get(saved["kind"])
            word = kind.word if kind is not None else saved["kind"]
            raise StateFileError(
                f"The saved state refers to {_article(word)} {word} called {saved['name']}, which the program no longer "
                f"makes, so the server didn't start. The state file {self.state_path} was not changed. Put the {word} "
                "back in the program and build it again, or start with another --state-file.")
        return from_wire_value(self.compiler, value, type_key, find)

    def _load_state(self):
        try:
            saved = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.idempotency_store = dict(saved.get("idempotency_store", {}))
            self.execution_counts = {k: int(v) for k, v in saved.get("execution_counts", {}).items()}
            self.known_rules = {(str(kind), str(rule)) for kind, rule in saved.get("rules", [])}
            restored = self._put_back_things(saved.get("things", {}))
            if "forgetting" in saved:
                _retention.take_up(self.world, saved["forgetting"])
        except (OSError, ValueError, TypeError, KeyError, AttributeError, ArithmeticError) as error:
            raise StateFileError(
                f"The state file {self.state_path} is damaged or only partly written, so the server didn't start. "
                f"The file was not changed. Put back a whole copy of it, or start with another --state-file. "
                f"({type(error).__name__}: {error})") from error
        self._relearn_rules(restored)

    def _put_back_things(self, saved_things):
        restored = []
        for kind_name, entries in saved_things.items():
            K = self.compiler.kinds.get(kind_name)
            if K is None:
                continue
            by_name = {t.name: t for t in self.world.things.get(kind_name, ())}
            for entry in entries:
                thing = by_name.get(entry["name"])
                if thing is None:
                    continue
                for fname, raw_val in entry.get("fields", {}).items():
                    if fname in K.fields:
                        thing.fields[fname] = self._restored(raw_val, K.fields[fname])
                if "marks" in entry:
                    stored = _stored_adjectives(K)
                    thing.marks = (thing.marks - stored) | (stored & set(entry["marks"]))
                noted = dict(entry.get("remembered", {}))
                self.noted[kind_name, thing.name] = noted
                restored.append((K, thing, noted))
        return restored

    def _relearn_rules(self, restored):
        """What the history rules learned from the program's starting values gives way to what they learn from
        the saved ones; then every rule must hold for the state that was loaded."""
        world, new_rules = self.world, {}
        world.indexes = {}
        for K, thing, noted in restored:
            _lasting.recall(world, thing, noted)
            rules = world.rules_for(thing.kind)
            try:
                for rule in rules:
                    if not hasattr(rule, "remember"):
                        continue
                    key = (id(rule), thing.serial)
                    world.past.pop(key, None)
                    if (rule.owner_kind, rule.text) in self.known_rules:
                        record = noted.get(rule.text)
                        if record and "value" in record:
                            record = {"value": self._restored(record["value"], K.fields[rule.prop])}
                        memory = (rule.recall(world, thing, record) if rule.recall
                                  else rule.remember(world, thing, None))
                    else:
                        new_rules[rule.text] = None
                        if not rule.fn(world, thing):
                            self._refuse(K, thing, rule)
                        memory = rule.remember(world, thing, None)
                    if memory is not None:
                        world.past[key] = memory
                for rule in rules:
                    if not rule.fn(world, thing):
                        self._refuse(K, thing, rule)
            except EnglishError as error:
                self._refuse(K, thing, rule, error.message)
        for unique in world.unique_rules:
            try:
                world.index_unique_rule(*unique)
            except EnglishError as error:
                raise StateFileError(f"The saved state breaks a rule, so the server didn't start. {error.message} "
                                     f"{self._ways_out()}") from error
        for text in new_rules:
            print(f'The state file has no record for the rule "{text}", so it starts from the saved values.',
                  file=sys.stderr)

    def _refuse(self, K, thing, rule, reason=""):
        hidden = self.compiler.type_contains_protected(K.name)
        props = [prop for prop in getattr(rule, "props", ()) if prop in thing.fields] or list(thing.fields)
        values = [f"{prop}: " + ("private" if hidden or prop in K.private_fields
                                 else fmt(thing.fields[prop], K.fields.get(prop, "text"))) for prop in props]
        marks = sorted(mark for mark in thing.marks & _stored_adjectives(K) if not K.adjectives[mark].protected)
        if marks and not hidden and not getattr(rule, "props", ()):
            values.append("it is " + ", ".join(marks))
        raise StateFileError(
            f'The saved state breaks a rule, so the server didn\'t start. Thing: {thing.name}. Rule: "{rule.text}" '
            f'Saved: {"; ".join(values) or "nothing"}. {reason + " " if reason else ""}{self._ways_out()}')

    def _ways_out(self):
        return (f"The state file {self.state_path} was not changed. Either change the rule in the program and build "
                "it again, or start with another --state-file.")

    def _remembered(self, K, thing):
        """What the rules about `thing` have learned that its saved values don't show."""
        rules = [rule for rule in self.world.rules_for(thing.kind) if hasattr(rule, "remember")]
        current = {rule.text for rule in rules}
        noted = {text: record for text, record in self.noted.get((K.name, thing.name), {}).items()
                 if text not in current}
        hidden = self.compiler.type_contains_protected(K.name)
        for rule in rules:
            self.known_rules.add((rule.owner_kind, rule.text))
            if rule.note is None:
                continue
            private = hidden or rule.prop in K.private_fields
            record = rule.note(thing, self.world.past.get((id(rule), thing.serial)), private)
            if record and "value" in record:
                record = {"value": self._saved(record["value"], K.fields[rule.prop])}
            if record:
                noted[rule.text] = record
        return noted | _lasting.ran(self.world, thing)

    def _save_state(self):
        if self.state_path is None:
            return
        now = self._outside_the_state_file()
        lost = [what for what, value in self.kept_at_start.items() if now[what] != value]
        if lost:
            raise ValueError(
                f"A --state-file can't keep a change to {' or to '.join(lost)}, so the request was refused and "
                f"nothing was changed. Serve it without --state-file to allow it.")
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        persisted_things = {}
        for kind_name, items in self.world.things.items():
            K = self.compiler.kinds.get(kind_name)
            if K is None:
                continue
            persisted_things[kind_name] = [
                {
                    "name": t.name,
                    "fields": {
                        fname: self._saved(fval, K.fields[fname])
                        for fname, fval in t.fields.items()
                        if fname in K.fields
                    },
                    "marks": sorted(t.marks & _stored_adjectives(K)),
                    "remembered": self._remembered(K, t),
                }
                for t in items
                if not t.removed
            ]
        payload = {
            "place": self.place,
            "idempotency_store": self.idempotency_store,
            "execution_counts": self.execution_counts,
            "rules": sorted(self.known_rules),
            "things": persisted_things,
        }
        if _forgettable(self.compiler):
            payload["forgetting"] = _retention.to_keep(self.world)
        text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        handle, temporary = tempfile.mkstemp(prefix=self.state_path.name + ".", suffix=".tmp",
                                             dir=self.state_path.parent)
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as out:
                out.write(text)
                out.flush()
                os.fsync(out.fileno())
            os.replace(temporary, self.state_path)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def _find_handler(self, verb_name: str):
        for _, proc in self.compiler.procs.every():
            for shape in proc.shapes:
                if shape.verb == verb_name:
                    return shape
        raise ValueError(f'Handler verb "{verb_name}" not found in {self.place}.')

    def _reply_variable(self, name: str):
        """The variable is private to its chapter if that chapter doesn't share it."""
        return next(binding for binding in self.compiler.globals.names.values() if binding.name == name)

    def _record(self, entry: dict):
        entry = _logged(entry, self.manifest)
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")

    @contextmanager
    def _turn(self):
        """One request at a time, so that undoing a refused one can't take another's changes with it."""
        if not self.turn.acquire(timeout=SECONDS_TO_WAIT_FOR_A_TURN):
            raise RuntimeError(f"{self.place} is still carrying out another request; nothing was changed.")
        try:
            yield
        finally:
            self.turn.release()

    def _carry_out_whole(self, crossing_id: str, idempotency_key: str, decoded_inputs: dict) -> dict:
        """Carry one request out, or leave the place as it was."""
        spec, proc, _, rep_adapter = self.crossings[crossing_id]
        world = self.world
        strands, ended, status = world.strands, world.ended, world.exit_status
        counts, forgotten = dict(self.execution_counts), _retention.epoch(world)
        put_back = world.snapshot(world.globals)
        try:
            call_env = Env(world.globals)
            for param, in_spec in zip(proc.params, spec["inputs"]):
                call_env.vars[param.name] = from_wire_value(
                    self.compiler, decoded_inputs[in_spec["name"]], in_spec["type"]
                )
            _guard(proc)(call_env)
            if may_wait(proc.body) or self.compiler.strands_started:
                self.program.strands(world, simulated=True)
                world.strands.keeps_going = False
                world.strands.begin(carry_out(proc.body, call_env))
                world.strands.drive()
                if world.ended and not ended:
                    raise _EndProgram(world.exit_status)
            else:
                for step in proc.body:
                    step(call_env)
            raw_outputs = {}
            for out_spec in spec["outputs"]:
                rvar = out_spec["reply_var"]
                slot = self._reply_variable(rvar).slot
                raw_outputs[out_spec["name"]] = to_wire_value(
                    self.compiler, world.globals.get(slot), out_spec["type"]
                )
            encoded_reply = rep_adapter.encode(raw_outputs)
            world.settle()
            self.idempotency_store[idempotency_key] = encoded_reply
            self.execution_counts[crossing_id] = counts.get(crossing_id, 0) + 1
            self._save_state()
        except Exception as problem:
            if world.strands is not strands:
                world.strands.close()
                world.strands = strands
            world.hold = None
            world.ended, world.exit_status = ended, status
            put_back()
            self.idempotency_store.pop(idempotency_key, None)
            self.execution_counts = counts
            if _retention.epoch(world) != forgotten:
                self._save_state()
            if isinstance(problem, _Signal):
                raise ValueError(
                    '"Stop." and "End the program." can\'t leave a request to a served place, so nothing was changed.'
                ) from None
            raise
        return encoded_reply

    def handle_crossing(self, crossing_id: str, idempotency_key: str, raw_inputs: dict) -> tuple[dict, bool, bool]:
        if crossing_id not in self.crossings:
            raise KeyError(f'Unknown crossing "{crossing_id}" for {self.place}.')
        decoded_inputs = self.crossings[crossing_id][2].decode(raw_inputs)
        with self._turn():
            cached = idempotency_key in self.idempotency_store
            if cached:
                encoded_reply = self.idempotency_store[idempotency_key]
            else:
                encoded_reply = self._carry_out_whole(crossing_id, idempotency_key, decoded_inputs)

        drop_now = crossing_id in self.drop_reply_once
        if drop_now:
            self.drop_reply_once.remove(crossing_id)

        self._record({
            "crossing": crossing_id,
            "place": self.place,
            "idempotency_key": idempotency_key,
            "request": raw_inputs,
            "reply": None if drop_now else encoded_reply,
            "cached": cached,
            "dropped_reply": drop_now,
            "executions": self.execution_counts.get(crossing_id, 0),
        })
        return encoded_reply, cached, drop_now

    def public_state(self) -> dict:
        with self._turn():
            return self._public_state()

    def _public_state(self) -> dict:
        things = {}
        for kind_name, items in self.world.things.items():
            _, never = _kind_residence(self.compiler, kind_name)
            if never or self.compiler.type_contains_protected(kind_name):
                continue
            K = self.compiler.kinds.get(kind_name)
            things[kind_name] = [
                {
                    "name": t.name,
                    "fields": {
                        fname: self._saved(fval, K.fields[fname])
                        for fname, fval in t.fields.items()
                        if K is not None and fname in K.fields and fname not in K.private_fields
                    },
                }
                for t in items
                if not t.removed
            ]
        return {
            "place": self.place,
            "execution_counts": dict(self.execution_counts),
            "things": things,
        }


def _is_its_own_reason(error) -> bool:
    """Whether the words are a reason the program gives with "Fail because", which may not hold private values."""
    return getattr(error, "as_written", None) is not None


def _told(compiler, error) -> str:
    """What a caller is told of a request that failed. The private values of the place are hidden here too,
    whatever the checks before this one let through."""
    if isinstance(error, EnglishError):
        return error.message if _is_its_own_reason(error) else _shown.quiet(compiler, error).message
    if isinstance(error, KeyError) or not _shown.holds_private(compiler):
        return str(error)
    return _shown.words_without_values(compiler, str(error))


def serve_place(
    build_dir: str | Path,
    place: str,
    *,
    host: str = "127.0.0.1",
    port: int = 0,
    drop_reply_once=(),
    log_path: str | Path | None = None,
    peers: dict[str, str] | None = None,
    state_path: str | Path | None = None,
):
    """Create a local ThreadingHTTPServer serving one built place with CORS and disk idempotency."""
    state = PlaceServerState(
        build_dir,
        place,
        drop_reply_once=drop_reply_once,
        log_path=log_path,
        peers=peers,
        state_path=state_path,
    )

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def _cors(self):
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type, Idempotency-Key")

        def do_OPTIONS(self):
            self.send_response(204)
            self._cors()
            self.end_headers()

        def do_GET(self):
            if self.path == "/state":
                body = json.dumps(state.public_state(), ensure_ascii=False, sort_keys=True).encode("utf-8")
                self.send_response(200)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self._cors()
            self.end_headers()

        def do_POST(self):
            if not self.path.startswith("/cross/"):
                self.send_response(404)
                self._cors()
                self.end_headers()
                return
            crossing_id = self.path[len("/cross/"):]
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length).decode("utf-8")
            try:
                data = json.loads(raw)
                idem_key = str(data.get("idempotency_key") or self.headers.get("Idempotency-Key") or "")
                if not idem_key:
                    raise ValueError("Missing idempotency_key.")
                outputs, cached, drop_now = state.handle_crossing(crossing_id, idem_key, data.get("inputs", {}))
            except Exception as error:
                answer = {"ok": False, "error": _told(state.compiler, error)}
                if isinstance(error, EnglishError) and error.stage == "run":
                    answer["refused"] = _refused(state.compiler, error)
                body = json.dumps(answer, ensure_ascii=False).encode("utf-8")
                self.send_response(400)
                self._cors()
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if drop_now:
                self.close_connection = True
                try:
                    self.connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            body = json.dumps(
                {"ok": True, "idempotency_key": idem_key, "cached": cached, "outputs": outputs},
                ensure_ascii=False,
                sort_keys=True,
            ).encode("utf-8")
            self.send_response(200)
            self._cors()
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer((host, port), Handler)
    return server, state


def run_place(build_dir: str | Path, place: str, *, peers: dict[str, str],
              timeout_seconds: float = 5.0, log_path: str | Path | None = None):
    """Run one built place program connected to peer places over local HTTP."""
    root, manifest = _open_place(build_dir, place)
    source_path = root / manifest["program"]
    program = compile_source(source_path.read_text(encoding="utf-8"), folder=source_path.parent, name=str(source_path))
    transport = HttpPlaces(peers, timeout_seconds=timeout_seconds, log_path=log_path, manifest=manifest)
    world = program.run(places=transport)
    return world, transport


def _parse_peers(raw_peers, parser) -> dict[str, str]:
    peers = {}
    for item in raw_peers:
        if "=" not in item:
            parser.error(f'Peer "{item}" must use place=url format.')
        k, v = item.split("=", 1)
        peers[k] = v
    return peers


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m englishscript._location_build")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_serve = sub.add_parser("serve")
    p_serve.add_argument("build_dir")
    p_serve.add_argument("--place", required=True)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=0)
    p_serve.add_argument("--drop-reply-once", action="append", default=[])
    p_serve.add_argument("--peer", action="append", default=[])
    p_serve.add_argument("--state-file", default=None)
    p_serve.add_argument("--log", default=None)

    p_run = sub.add_parser("run")
    p_run.add_argument("build_dir")
    p_run.add_argument("--place", required=True)
    p_run.add_argument("--peer", action="append", default=[])
    p_run.add_argument("--timeout", type=float, default=5.0)
    p_run.add_argument("--log", default=None)

    args = parser.parse_args(argv)
    if args.cmd == "serve":
        peers = _parse_peers(args.peer, parser)
        try:
            server, _ = serve_place(
                args.build_dir,
                args.place,
                host=args.host,
                port=args.port,
                drop_reply_once=args.drop_reply_once,
                log_path=args.log,
                peers=peers,
                state_path=args.state_file,
            )
        except StateFileError as error:
            print(error, file=sys.stderr)
            return 1
        host, port = server.server_address
        print(f"READY http://{host}:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.server_close()
        return 0

    peers = _parse_peers(args.peer, parser)
    run_place(args.build_dir, args.place, peers=peers, timeout_seconds=args.timeout, log_path=args.log)
    return 0


if __name__ == "__main__":
    sys.exit(main())
