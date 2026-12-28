"""Live upgrades for rewritable reactions, keepers, stored shapes, and whole chapters."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from fractions import Fraction
import copy
import os
from pathlib import Path
import re
import textwrap

from . import _list_limits, _upgrade_fit
from .lexer import EnglishError
from .pgre import SealedContract, VerbSlot, VerifiedImpl, _clean_clause, _format_type, _indent_body


@dataclass
class RewritableReactionSpec:
    name: str
    slot_id: str
    kind_name: str | None
    thing_key: str | None
    triggers: tuple
    header_text: str
    contract_changes: tuple
    post_texts: tuple
    body_source: str
    line: object
    contract: SealedContract | None = None
    prelude: str = ""
    initial_revision: VerifiedImpl | None = None
    subject_param: str = ""
    watched_pairs: tuple = ()


@dataclass
class RewritableKeeperSpec:
    name: str
    slot_id: str
    kind_name: str
    field_name: str
    thing_slot: str | None
    each: bool
    field_type: str
    header_text: str
    formula_text: str
    post_texts: tuple
    line: object
    contract: SealedContract | None = None
    prelude: str = ""
    initial_revision: VerifiedImpl | None = None


@dataclass(frozen=True)
class ShapeOp:
    op: str
    field_name: str
    new_name: str = ""
    field_type: str = ""
    plain_type: str = ""
    default_expr: str = ""
    cond_expr: str = ""
    else_expr: str = ""
    optional: bool = False
    is_private: bool = False
    is_permanent: bool = False
    is_forgettable: bool = False
    disposition: str = ""
    archive_var: str = ""
    line: object = None


@dataclass
class ShapeRevisionSpec:
    name: str
    kind_name: str
    ops: tuple
    line: object


@dataclass
class ShapeSlot:
    kind_name: str
    active_rev: int
    revisions: dict
    active_fields: set
    field_aliases: dict
    reverse_aliases: dict
    removed_fields: set
    field_types: dict
    private_fields: set
    permanent_fields: set
    forgettable_fields: set
    expiring_fields: set
    defaults: dict
    rev_snapshots: dict


@dataclass
class ChapterRevisionData:
    rev_id: int
    source: str
    folder: str | None
    program: object
    procs: dict
    workouts: dict
    reactions: tuple
    keepers: tuple
    rules_by_kind: dict
    unique_rules: tuple
    kind_shapes: dict
    added_fields: dict
    values: object = None


@dataclass
class ChapterSlot:
    chapter_key: str
    active_rev: int
    revisions: dict
    unit: object
    folder: str | None


@dataclass
class LiveUpgradeState:
    turn_pins: dict = field(default_factory=dict)
    shapes: dict = field(default_factory=dict)
    chapters: dict = field(default_factory=dict)
    pending_shapes: dict = field(default_factory=dict)
    pending_chapters: dict = field(default_factory=dict)
    pending_chapter_restores: dict = field(default_factory=dict)
    pending_shape_restores: dict = field(default_factory=dict)
    rollback_reasons: dict = field(default_factory=dict)
    reaction_specs: dict = field(default_factory=dict)
    keeper_specs: dict = field(default_factory=dict)
    keeper_eval_cache: dict = field(default_factory=dict)


def state_for(world) -> LiveUpgradeState:
    st = getattr(world, "live_upgrades", None)
    if st is None:
        st = LiveUpgradeState()
        world.live_upgrades = st
    return st


def snapshot_live_state(world):
    """Capture revision, rule, reaction, keeper, retention, and live-upgrade state for atomic rollback."""
    active_revs = {sid: slot.active_rev for sid, slot in world.revisions.items()}
    pending_swaps = dict(world.pending_swaps)
    revision_previous = dict(world.revision_previous)
    revision_trials = {
        sid: copy.copy(trial) for sid, trial in world.revision_trials.items()
    }
    revision_rollback_reasons = dict(world.revision_rollback_reasons)
    code_epoch = world.code_epoch
    rules_snap = {k: list(v) for k, v in world.rules.items()}
    reactions_snap = list(world.reactions)
    keepers_snap = list(world.keepers)
    unique_rules_snap = list(world.unique_rules)
    unique_index_snap = {k: dict(v) for k, v in world.unique_index.items()}
    ret_ffields = set(world._forgettable_fields) if hasattr(world, "_forgettable_fields") else None
    ret_fexp = dict(world._forgettable_expirations) if hasattr(world, "_forgettable_expirations") else None
    ret_tombs = set(world._retention_tombstones) if hasattr(world, "_retention_tombstones") else None
    ret_deadlines = dict(world._retention_expiry_deadlines) if hasattr(world, "_retention_expiry_deadlines") else None
    ret_tokens = dict(world._retention_expiry_tokens) if hasattr(world, "_retention_expiry_tokens") else None
    ret_origins = (
        {k: set(v) for k, v in world._retention_origins.items()}
        if hasattr(world, "_retention_origins") else None
    )
    live = getattr(world, "live_upgrades", None)
    live_snap = None
    if live is not None:
        shapes_snap = {
            k: ShapeSlot(
                kind_name=s.kind_name,
                active_rev=s.active_rev,
                revisions=dict(s.revisions),
                active_fields=set(s.active_fields),
                field_aliases=dict(s.field_aliases),
                reverse_aliases=dict(s.reverse_aliases),
                removed_fields=set(s.removed_fields),
                field_types=dict(s.field_types),
                private_fields=set(s.private_fields),
                permanent_fields=set(s.permanent_fields),
                forgettable_fields=set(s.forgettable_fields),
                expiring_fields=set(s.expiring_fields),
                defaults=dict(s.defaults),
                rev_snapshots=dict(s.rev_snapshots),
            )
            for k, s in live.shapes.items()
        }
        chapters_snap = {
            k: ChapterSlot(
                chapter_key=c.chapter_key,
                active_rev=c.active_rev,
                revisions=dict(c.revisions),
                unit=c.unit,
                folder=c.folder,
            )
            for k, c in live.chapters.items()
        }
        live_snap = (
            dict(live.turn_pins),
            shapes_snap,
            chapters_snap,
            dict(live.pending_shapes),
            dict(live.pending_chapters),
            dict(live.pending_chapter_restores),
            dict(live.pending_shape_restores),
            dict(live.rollback_reasons),
            dict(live.reaction_specs),
            dict(live.keeper_specs),
        )

    def restore():
        for sid, rev in active_revs.items():
            slot = world.revisions.get(sid)
            if slot is not None:
                slot.active_rev = rev
        world.pending_swaps.clear()
        world.pending_swaps.update(pending_swaps)
        world.revision_previous.clear()
        world.revision_previous.update(revision_previous)
        world.revision_trials.clear()
        world.revision_trials.update({sid: copy.copy(t) for sid, t in revision_trials.items()})
        world.revision_rollback_reasons.clear()
        world.revision_rollback_reasons.update(revision_rollback_reasons)
        world.code_epoch = code_epoch
        world.rules = {k: list(v) for k, v in rules_snap.items()}
        world.reactions[:] = reactions_snap
        world.keepers[:] = keepers_snap
        world.unique_rules[:] = unique_rules_snap
        world.unique_index = {k: dict(v) for k, v in unique_index_snap.items()}
        world.indexes = {}
        if ret_ffields is not None:
            world._forgettable_fields = set(ret_ffields)
        if ret_fexp is not None:
            world._forgettable_expirations = dict(ret_fexp)
        if ret_tombs is not None:
            world._retention_tombstones = set(ret_tombs)
        if ret_deadlines is not None:
            world._retention_expiry_deadlines = dict(ret_deadlines)
        if ret_tokens is not None:
            world._retention_expiry_tokens = dict(ret_tokens)
        if ret_origins is not None:
            world._retention_origins = {k: set(v) for k, v in ret_origins.items()}
        if live_snap is None:
            world.live_upgrades = None
        else:
            st = state_for(world)
            (
                st.turn_pins,
                st.shapes,
                st.chapters,
                st.pending_shapes,
                st.pending_chapters,
                st.pending_chapter_restores,
                st.pending_shape_restores,
                st.rollback_reasons,
                st.reaction_specs,
                st.keeper_specs,
            ) = (
                dict(live_snap[0]),
                {
                    k: ShapeSlot(
                        kind_name=s.kind_name,
                        active_rev=s.active_rev,
                        revisions=dict(s.revisions),
                        active_fields=set(s.active_fields),
                        field_aliases=dict(s.field_aliases),
                        reverse_aliases=dict(s.reverse_aliases),
                        removed_fields=set(s.removed_fields),
                        field_types=dict(s.field_types),
                        private_fields=set(s.private_fields),
                        permanent_fields=set(s.permanent_fields),
                        forgettable_fields=set(s.forgettable_fields),
                        expiring_fields=set(s.expiring_fields),
                        defaults=dict(s.defaults),
                        rev_snapshots=dict(s.rev_snapshots),
                    )
                    for k, s in live_snap[1].items()
                },
                {
                    k: ChapterSlot(
                        chapter_key=c.chapter_key,
                        active_rev=c.active_rev,
                        revisions=dict(c.revisions),
                        unit=c.unit,
                        folder=c.folder,
                    )
                    for k, c in live_snap[2].items()
                },
                dict(live_snap[3]),
                dict(live_snap[4]),
                dict(live_snap[5]),
                dict(live_snap[6]),
                dict(live_snap[7]),
                dict(live_snap[8]),
                dict(live_snap[9]),
            )

    return restore


@contextmanager
def turn_pin_scope(world):
    """Pin active reaction and keeper revisions for the duration of a turn under way."""
    live = getattr(world, "live_upgrades", None)
    if live is None:
        yield
        return
    if live.turn_pins:
        yield
        return
    pinned = {}
    for sid, slot in world.revisions.items():
        if sid in live.reaction_specs or sid in live.keeper_specs:
            pinned[sid] = slot.active_rev
    for ckey, cslot in live.chapters.items():
        pinned[("chapter", ckey)] = cslot.active_rev
    live.turn_pins = pinned
    try:
        yield
    finally:
        live.turn_pins = {}


def has_pending(world) -> bool:
    live = getattr(world, "live_upgrades", None)
    if live is None:
        return False
    return bool(
        live.pending_shapes
        or live.pending_chapters
        or live.pending_chapter_restores
        or live.pending_shape_restores
    )


def _private_field_names(world, kind_name: str) -> set:
    names = set()
    compiler = getattr(world, "revision_compiler", None)
    if compiler is not None and kind_name in compiler.kinds:
        names.update(compiler.kinds[kind_name].private_fields)
    live = getattr(world, "live_upgrades", None)
    if live is not None and kind_name in live.shapes:
        names.update(live.shapes[kind_name].private_fields)
    return names


def is_field_private(world, kind_name: str, field_name: str) -> bool:
    return field_name in _private_field_names(world, kind_name)


def sanitize_rule_error(error: EnglishError, *, is_private: bool = False) -> EnglishError:
    if not is_private:
        return error
    return EnglishError(
        error.message,
        error.line,
        stage=error.stage,
        recoverable=error.recoverable,
        hint="A private property cannot be shown in this error message.",
        teach=error.key or "rule_broken",
    )


def _line_tree_text(lines) -> str:
    out = []

    def visit(line):
        out.append(line.text)
        for child in getattr(line, "children", ()) or ():
            visit(child)

    for ln in lines:
        visit(ln)
    return textwrap.dedent("\n".join(out)).strip()


def _parse_contract_block(children, subject_word: str, line):
    rewritable = False
    changes_clause = None
    no_external = False
    never_fails = False
    post_texts = []
    body_lines = []
    for child in children:
        text = child.text.strip()
        low = text.casefold()
        if low == f"this {subject_word} may be rewritten.":
            rewritable = True
            continue
        if low == f"this {subject_word} changes nothing.":
            changes_clause = ()
            continue
        prefix = f"this {subject_word} changes only "
        if low.startswith(prefix) and text.endswith("."):
            changes_clause = (text[len(prefix):-1].strip(),)
            continue
        if low == f"this {subject_word} produces no external effects.":
            no_external = True
            continue
        if low == f"this {subject_word} never fails.":
            never_fails = True
            continue
        if low.startswith("by the end, ") and text.endswith("."):
            post_texts.append(text)
            continue
        body_lines.append(child)
    if not rewritable:
        return None
    if changes_clause is None:
        raise EnglishError(
            f'A rewritable {subject_word} must say what it may change with "This {subject_word} changes only ..." or "This {subject_word} changes nothing.".',
            line, stage="compile", teach="promise_form",
        )
    if not no_external:
        raise EnglishError(
            f'A rewritable {subject_word} must include "This {subject_word} produces no external effects.".',
            line, stage="compile", teach="promise_form",
        )
    if not never_fails:
        raise EnglishError(
            f'A rewritable {subject_word} must include "This {subject_word} never fails.".',
            line, stage="compile", teach="promise_form",
        )
    return {
        "changes": changes_clause,
        "post_texts": tuple(post_texts),
        "body_lines": body_lines,
        "body_source": _line_tree_text(body_lines),
    }


def _whole_name(name: str, names) -> str:
    longer = "".join(rf"(?!{re.escape(other[len(name):])}\b)" for other in names if other.startswith(name + " "))
    return rf"{re.escape(name)}\b{longer}"


def _extract_changed_pairs(compiler, body_source: str, kind_name: str | None) -> set:
    pairs = set()
    if not kind_name:
        return pairs
    K = compiler.kinds.get(kind_name)
    if K is None:
        return pairs
    low = body_source.casefold()
    for fname in K.fields:
        pat = re.compile(
            rf"\b(?:set\s+(?:the\s+)?(?:{re.escape(K.word)}|it)'s\s+{re.escape(fname)}\s+to|"
            rf"(?:add|subtract)\s+.+?\s+(?:to|from)\s+(?:the\s+)?(?:{re.escape(K.word)}|it)'s\s+{_whole_name(fname, (*K.fields, *K.props))}|"
            rf"(?:multiply|divide)\s+(?:the\s+)?(?:{re.escape(K.word)}|it)'s\s+{re.escape(fname)}\s+by)\b",
            re.I,
        )
        if pat.search(low):
            pairs.add((kind_name, "field", fname))
    for adj_name, _ in K.adjectives.every():
        pat = re.compile(rf"\bnow\s+(?:the\s+)?{re.escape(K.word)}\s+is\s+(?:not\s+)?{re.escape(adj_name)}\b", re.I)
        if pat.search(low):
            pairs.add((kind_name, "mark", adj_name))
    return pairs


def _extract_read_fields(compiler, formula_text: str, kind_name: str) -> set:
    reads = set()
    K = compiler.kinds.get(kind_name)
    if K is None:
        return reads
    low = formula_text.casefold()
    for fname in K.fields:
        pat = re.compile(rf"(?:its|{re.escape(K.word)}'s)\s+{_whole_name(fname, (*K.fields, *K.props))}", re.I)
        if pat.search(low):
            reads.add((kind_name, fname))
    return reads


def _parse_contract_change_pairs(compiler, changes_clause: tuple, kind_name: str | None) -> set:
    pairs = set()
    if not changes_clause or not kind_name:
        return pairs
    K = compiler.kinds.get(kind_name)
    if K is None:
        return pairs
    raw = changes_clause[0]
    for part in re.split(r"\s*,\s*|\s+and\s+", raw, flags=re.I):
        text = part.strip().casefold()
        for fname in K.fields:
            if text.endswith(f"'s {fname.casefold()}") or text == fname.casefold():
                pairs.add((kind_name, "field", fname))
        for adj_name, _ in K.adjectives.every():
            if text.endswith(f" {adj_name.casefold()}") or text == adj_name.casefold():
                pairs.add((kind_name, "mark", adj_name))
    return pairs


def _check_reactive_cycles(compiler, override_slot: str | None = None, override_changes: set | None = None,
                           override_keep_reads: set | None = None, extra_line=None):
    """Detect any self-trigger or cycle across all Whenever reactions and Keep keepers."""
    nodes = []
    node_lines = []
    watches = []
    changes = []

    rx_specs = getattr(compiler, "_live_reactions", {})
    rx_by_line = {id(spec.line): spec for spec in rx_specs.values()}
    for idx, (rkind, eff) in enumerate(getattr(compiler, "reaction_effects", ())):
        rline = getattr(eff, "line", None)
        spec = rx_by_line.get(id(rline))
        label = spec.name if spec is not None else f"reaction {idx + 1}"
        w_pairs = set()
        if spec is not None:
            w_pairs.update(spec.watched_pairs)
        else:
            for wk, wf in getattr(eff, "watched", ()):
                w_pairs.add((wk, "field", wf))
            if not w_pairs and rline is not None:
                ltxt = rline.text.strip().casefold()
                K = compiler.kinds.get(rkind)
                if K is not None:
                    for fname in K.fields:
                        if f"'s {fname.casefold()} changes" in ltxt:
                            w_pairs.add((rkind, "field", fname))
                    for adj_name, _ in K.adjectives.every():
                        if f"becomes {adj_name.casefold()}" in ltxt or f"becomes not {adj_name.casefold()}" in ltxt:
                            w_pairs.add((rkind, "mark", adj_name))
        if spec is not None and override_slot == spec.slot_id and override_changes is not None:
            c_pairs = set(override_changes)
        elif spec is not None:
            c_pairs = _parse_contract_change_pairs(compiler, spec.contract_changes, spec.kind_name) | _extract_changed_pairs(compiler, spec.body_source, spec.kind_name)
        else:
            c_pairs = set()
            for ch, _, _ in getattr(eff, "changes", ()):
                if isinstance(ch, tuple) and len(ch) >= 3:
                    c_pairs.add((ch[1], ch[0], ch[2]))
        nodes.append(label)
        node_lines.append(rline)
        watches.append(w_pairs)
        changes.append(c_pairs)

    kp_specs = getattr(compiler, "_live_keepers", {})
    kp_by_line = {id(spec.line): spec for spec in kp_specs.values()}
    for kkind, kfname, _slot, _sym, _want, _vtext, kline in getattr(compiler, "keepers_sym", ()):
        spec = kp_by_line.get(id(kline))
        label = spec.name if spec is not None else f"Keep {kkind}'s {kfname}"
        if spec is not None and override_slot == spec.slot_id and override_keep_reads is not None:
            r_pairs = {(k, "field", f) for k, f in override_keep_reads}
        else:
            src_text = spec.formula_text if spec is not None else _vtext
            r_pairs = {(k, "field", f) for k, f in _extract_read_fields(compiler, src_text, kkind)}
        c_pairs = {(kkind, "field", kfname)}
        if (kkind, "field", kfname) in r_pairs:
            raise EnglishError(
                f'"{label}" reads {kkind}\'s {kfname} while keeping it, which would set off a circle.',
                extra_line or kline, stage="compile", teach="keep_rounds", category="promises",
                hint="Work out the kept property from other properties so it cannot trigger itself.",
            )
        nodes.append(label)
        node_lines.append(kline)
        watches.append(r_pairs)
        changes.append(c_pairs)

    n = len(nodes)
    graph = [[] for _ in range(n)]
    for src in range(n):
        for dst in range(n):
            if changes[src] & watches[dst]:
                graph[src].append(dst)
    for idx in range(n):
        if idx in graph[idx]:
            raise EnglishError(
                f'"{nodes[idx]}" could set off itself in a circle.',
                extra_line or node_lines[idx], stage="compile", teach="depth", category="promises",
                hint="Change only properties that do not trigger this reaction or keeper again.",
            )
    color = [0] * n
    path = []

    def dfs(u):
        color[u] = 1
        path.append(u)
        for v in graph[u]:
            if color[v] == 1:
                cycle = path[path.index(v):] + [v]
                names = " -> ".join(f'"{nodes[i]}"' for i in cycle)
                raise EnglishError(
                    f"This change could set off a circle of reactions: {names}.",
                    extra_line or node_lines[v], stage="compile", teach="depth", category="promises",
                    hint="Break the circle so one reaction does not change what triggers another back to it.",
                )
            if color[v] == 0:
                dfs(v)
        path.pop()
        color[u] = 2

    for i in range(n):
        if color[i] == 0:
            dfs(i)


def _kind_prelude_for(compiler, kind_name: str, *, allow_kept: bool = False) -> str:
    from ._revision_prelude import _block_text
    K = compiler.kinds.get(kind_name)
    if K is None:
        return ""
    lines = {}
    for ln in (K.line, *(r.line for r in K.rules), *(a.line for _, a in K.adjectives.every())):
        if ln is not None:
            lines[id(ln)] = ln
    for ft in K.fields.values():
        from .compiler import base
        b = base(ft)
        if b in compiler.choice_sets and compiler.choice_sets[b].line is not None:
            lines[id(compiler.choice_sets[b].line)] = compiler.choice_sets[b].line
        if b in compiler.refinements and compiler.refinements[b].line is not None:
            lines[id(compiler.refinements[b].line)] = compiler.refinements[b].line
    return "\n".join(_block_text(ln) for ln in sorted(lines.values(), key=lambda x: x.number))


def _reaction_slot_id(name: str) -> str:
    return f"react {name}"


def _keeper_slot_id(name: str) -> str:
    return f"maintain {name}"


def slot_id_for_target(compiler, target_name: str) -> str:
    if target_name in getattr(compiler, "_live_reactions", {}):
        return compiler._live_reactions[target_name].slot_id
    if target_name in getattr(compiler, "_live_keepers", {}):
        return compiler._live_keepers[target_name].slot_id
    return target_name


def normalize_candidate_source(compiler, target_name: str, source: str) -> str:
    kp_specs = getattr(compiler, "_live_keepers", {})
    if target_name in kp_specs:
        spec = kp_specs[target_name]
        K = compiler.kinds[spec.kind_name]
        _, body = _keeper_formula_to_body(spec, source, K)
        return body
    return source


def _reaction_contract_and_verify(compiler, spec: RewritableReactionSpec, candidate_source: str, line):
    from ._revision import _valid_implementation, _verify_revision_candidate, seal_contract

    if spec.kind_name is None:
        raise EnglishError(
            "A rewritable reaction must watch a kind of thing.",
            line, stage="compile", teach="reaction_form",
        )
    K = compiler.kinds[spec.kind_name]
    contract = spec.contract
    if contract is None:
        verb_id = spec.slot_id
        params = (("", K.word.lower(), K.name),)
        post_texts = spec.post_texts or (f"By the end, 1 is at least 1.",)
        contract = seal_contract(
            verb_id,
            params,
            None,
            pre_texts=(),
            post_texts=post_texts,
            changes_only=spec.contract_changes,
            never_fails=True,
            allowed_effects=frozenset(),
            depends_only_on=None,
        )
        spec.contract = contract
        spec.subject_param = K.word.lower()
    prelude = _kind_prelude_for(compiler, spec.kind_name)
    spec.prelude = prelude
    slot = VerbSlot(contract.verb_id, contract, {}, 1)
    cleaned = textwrap.dedent(candidate_source).strip()
    impl, err = _verify_revision_candidate(slot, cleaned, type_prelude=prelude)
    if err is not None or impl is None or not _valid_implementation(slot, impl):
        raise EnglishError(
            err or f'The reaction revision for "{spec.name}" could not be proved.',
            line, stage="compile", teach="promise_broken",
            hint="Make sure the body respects every rule on the kind and changes only what the contract lists.",
        )
    cand_changes = _extract_changed_pairs(compiler, cleaned, spec.kind_name)
    _check_reactive_cycles(compiler, override_slot=spec.slot_id, override_changes=cand_changes, extra_line=line)
    return impl, prelude


def _keeper_formula_to_body(spec: RewritableKeeperSpec, raw_source: str, K) -> tuple[str, str]:
    cleaned = textwrap.dedent(raw_source).strip()
    m_keep = re.fullmatch(
        rf"Keep\s+(?:each|the)\s+{re.escape(K.word)}'s\s+{re.escape(spec.field_name)}\s+as\s+(.+)\.",
        cleaned,
        re.I,
    )
    if m_keep:
        formula = m_keep.group(1).strip()
        expr = re.sub(r"\bits\b", f"the {K.word}'s", formula, flags=re.I)
        return formula, f"Set the {K.word}'s {spec.field_name} to {expr}."
    m_ans = re.fullmatch(r"The\s+answer\s+is\s+(.+)\.", cleaned, re.I)
    if m_ans:
        formula = m_ans.group(1).strip()
        expr = re.sub(r"\bits\b", f"the {K.word}'s", formula, flags=re.I)
        return formula, f"Set the {K.word}'s {spec.field_name} to {expr}."
    if not cleaned.endswith("."):
        expr = re.sub(r"\bits\b", f"the {K.word}'s", cleaned, flags=re.I)
        return cleaned, f"Set the {K.word}'s {spec.field_name} to {expr}."
    return cleaned, cleaned


def _keeper_contract_and_verify(compiler, spec: RewritableKeeperSpec, raw_source: str, line):
    from ._revision import _valid_implementation, _verify_revision_candidate, seal_contract

    K = compiler.kinds[spec.kind_name]
    formula, body = _keeper_formula_to_body(spec, raw_source, K)
    reads = _extract_read_fields(compiler, formula, spec.kind_name)
    if spec.field_name not in K.private_fields:
        for _, rf in reads:
            if rf in K.private_fields:
                raise EnglishError(
                    f'A public kept property "{spec.field_name}" cannot read private property "{rf}".',
                    line, stage="compile", teach="privacy",
                    hint="Keep only public properties from public inputs.",
                )
    _check_reactive_cycles(compiler, override_slot=spec.slot_id, override_keep_reads=reads, extra_line=line)
    contract = spec.contract
    if contract is None:
        verb_id = spec.slot_id
        params = (("", K.word.lower(), K.name),)
        post_texts = spec.post_texts or ("By the end, 1 is at least 1.",)
        contract = seal_contract(
            verb_id,
            params,
            None,
            pre_texts=(),
            post_texts=post_texts,
            changes_only=(f"the {K.word}'s {spec.field_name}",),
            never_fails=True,
            allowed_effects=frozenset(),
            depends_only_on=None,
        )
        spec.contract = contract
    prelude = _kind_prelude_for(compiler, spec.kind_name, allow_kept=True)
    spec.prelude = prelude
    slot = VerbSlot(contract.verb_id, contract, {}, 1)
    impl, err = _verify_revision_candidate(slot, body, type_prelude=prelude)
    if err is not None or impl is None or not _valid_implementation(slot, impl):
        raise EnglishError(
            err or f'The keeper revision for "{spec.name}" could not be proved.',
            line, stage="compile", teach="promise_broken",
            hint="Make sure the kept value obeys every rule on the kind and has no external effects.",
        )
    return impl, prelude, body


def compile_rewritable_reaction(compiler, s, start, triggers, shared, scope, reaction_name: str):
    """Compile a Whenever block marked with 'called <name>:' and 'This reaction may be rewritten.'."""
    from .compiler import Effects, Proc
    from .prover import SNoop
    from .runtime import Reaction

    if compiler.comp_stack:
        s.fail("A rewritable reaction belongs at the top level, not inside a component.", start, teach="top_level")
    parsed = _parse_contract_block(s.line.children, "reaction", s.line)
    if parsed is None:
        s.fail('A named reaction with "called" must include "This reaction may be rewritten." and its contract.',
               start, teach="promise_form")
    if not parsed["body_lines"]:
        s.fail("Write the reaction body under its contract lines.", start, teach="empty_block")
    if shared is None:
        s.fail("A rewritable reaction must watch one kind of thing.", start, teach="reaction_form")
    rx_map = getattr(compiler, "_live_reactions", None)
    if rx_map is None:
        rx_map = compiler._live_reactions = {}
    if reaction_name in rx_map or reaction_name in getattr(compiler, "_live_keepers", {}):
        s.fail(f'The name "{reaction_name}" is already used for a rewritable reaction or keeper.', start, teach="taken")

    effects = Effects(scope)
    effects.line = s.line
    watched_pairs = []
    for K, _, adj, _, _, _ in triggers:
        if K.is_record:
            s.fail(f'"{K.word}" is a record, and records never change, so "Whenever" cannot watch it.', start, teach="reaction_form")
        compiler.reaction_effects.append((K.name, effects))
        if isinstance(adj.mark, str) and adj.mark.startswith("\0change:"):
            pf = adj.mark[len("\0change:"):]
            watched_pairs.append((K.name, "field", pf))
        elif isinstance(adj.mark, str) and adj.mark.startswith("\0prop:"):
            pf = adj.mark[len("\0prop:"):].split(":", 1)[0]
            watched_pairs.append((K.name, "field", pf))
        else:
            watched_pairs.append((K.name, "mark", adj.mark))
    saved_rx = compiler.current_reaction_effects
    compiler.current_reaction_effects = effects
    try:
        with compiler.fresh(verb=Proc("whenever", [], s.line)), compiler.recording(effects):
            body = compiler.block(parsed["body_lines"], scope)
    finally:
        compiler.current_reaction_effects = saved_rx
    compiler.reactions_sym.append((shared, tuple(getattr(st, "sym", None) for st in body), s.line))

    slot_id = _reaction_slot_id(reaction_name)
    thing_key = triggers[0][1] if len(triggers) == 1 else None
    spec = RewritableReactionSpec(
        name=reaction_name,
        slot_id=slot_id,
        kind_name=shared,
        thing_key=thing_key,
        triggers=tuple(triggers),
        header_text=s.line.text.strip().rstrip(":").strip(),
        contract_changes=parsed["changes"],
        post_texts=parsed["post_texts"],
        body_source=parsed["body_source"],
        line=s.line,
        watched_pairs=tuple(watched_pairs),
    )
    rx_map[reaction_name] = spec
    compiler.has_revisions = True
    compiler.has_promises = True

    text = spec.header_text
    line = s.line
    K_word = compiler.kinds[shared].word.lower()

    def run_live(world, thing):
        dispatch_live_reaction(world, spec, K_word, thing)

    def step(env):
        snap = env.world.snapshot_handlers()
        for K, tk, adj, negated, atok, _ in triggers:
            env.world.reactions.append(Reaction(
                K.name, adj.mark, adj.fn, None if negated is None else not negated, tk, run_live, text,
                adj.stored or adj.local, line, atok.low, handler_snapshot=snap,
            ))
        env.world.changed = True

    step.sym = SNoop()
    return step


def compile_rewritable_keeper(compiler, s, K, fname, thing_slot, each, want, formula_text: str, keeper_name: str):
    """Compile a Keep sentence marked with ', called <name> (rewritable).' or a contract block."""
    from .prover import SNoop

    post_texts = ()
    if s.line.children:
        parsed = _parse_contract_block(s.line.children, "keeper", s.line)
        if parsed is None:
            s.fail('A named Keep block must include "This keeper may be rewritten." and its contract.',
                   s.toks[0], teach="promise_form")
        post_texts = parsed["post_texts"]
    kp_map = getattr(compiler, "_live_keepers", None)
    if kp_map is None:
        kp_map = compiler._live_keepers = {}
    if keeper_name in kp_map or keeper_name in getattr(compiler, "_live_reactions", {}):
        s.fail(f'The name "{keeper_name}" is already used for a rewritable reaction or keeper.', s.toks[0], teach="taken")

    slot_id = _keeper_slot_id(keeper_name)
    spec = RewritableKeeperSpec(
        name=keeper_name,
        slot_id=slot_id,
        kind_name=K.name,
        field_name=fname,
        thing_slot=thing_slot,
        each=each,
        field_type=want,
        header_text=s.line.text.strip(),
        formula_text=formula_text,
        post_texts=post_texts,
        line=s.line,
    )
    kp_map[keeper_name] = spec
    compiler.has_revisions = True
    compiler.has_promises = True
    K_word = K.word.lower()
    line = s.line

    def keeper(world):
        return dispatch_live_keeper(world, spec, K_word)

    def step(env):
        env.world.keepers.append((line, keeper))
        env.world.changed = True

    step.sym = SNoop()
    return step


def _select_pinned_revision(world, slot_id: str, slot: VerbSlot) -> int:
    strand = world.strands.current if world.strands is not None else None
    if strand is not None:
        return strand.revision_pins.setdefault(slot_id, slot.active_rev)
    live = getattr(world, "live_upgrades", None)
    if live is not None and slot_id in live.turn_pins:
        return live.turn_pins[slot_id]
    return slot.active_rev


def dispatch_live_reaction(world, spec: RewritableReactionSpec, param_name: str, thing):
    from ._revision import _run_guarded_revision, dispatch_revision

    slot = world.revisions.get(spec.slot_id)
    if slot is None:
        raise EnglishError(
            f'No active revision is registered for reaction "{spec.name}".',
            spec.line, stage="run", recoverable=True, teach="promise_broken",
        )
    strand = world.strands.current if world.strands is not None else None
    live = getattr(world, "live_upgrades", None)
    if strand is None and live is not None and spec.slot_id in live.turn_pins and spec.slot_id not in world.revision_trials:
        rev = live.turn_pins[spec.slot_id]
        _run_guarded_revision(world, slot, spec.slot_id, rev, {param_name: thing}, nested=True, strand=None, is_trial=False)
        return
    dispatch_revision(world, spec.slot_id, {param_name: thing}, nested=True)


def dispatch_live_keeper(world, spec: RewritableKeeperSpec, param_name: str):
    from ._revision import _run_guarded_revision, dispatch_revision

    slot = world.revisions.get(spec.slot_id)
    if slot is None:
        return []
    targets = (
        [t for t in list(world.things.get(spec.kind_name, ())) if not t.removed]
        if spec.each
        else ([world.named[spec.thing_slot]] if spec.thing_slot in world.named and not world.named[spec.thing_slot].removed else [])
    )
    changed = []
    live = getattr(world, "live_upgrades", None)
    strand = world.strands.current if world.strands is not None else None
    trial = world.revision_trials.get(spec.slot_id)
    trial_rev = trial.trial_rev if trial is not None else 0
    for thing in targets:
        inputs_sig = (
            slot.active_rev,
            trial_rev,
            tuple((k, v) for k, v in sorted(thing.fields.items()) if k != spec.field_name),
        )
        cache_key = (spec.slot_id, thing.serial)
        if live is not None and live.keeper_eval_cache.get(cache_key) == inputs_sig:
            continue
        old = thing.fields.get(spec.field_name)
        if strand is None and live is not None and spec.slot_id in live.turn_pins and spec.slot_id not in world.revision_trials:
            rev = live.turn_pins[spec.slot_id]
            _run_guarded_revision(world, slot, spec.slot_id, rev, {param_name: thing}, nested=True, strand=None, is_trial=False)
        else:
            dispatch_revision(world, spec.slot_id, {param_name: thing}, nested=True)
        if live is not None:
            live.keeper_eval_cache[cache_key] = inputs_sig
        new = thing.fields.get(spec.field_name)
        if old != new:
            changed.append(f"{thing.name}'s {spec.field_name}")
    return changed


_ADD_PROP_RE = re.compile(
    r"^(?:add)\s+(?:a|an)\s+(?P<mods>(?:(?:private|permanent|forgettable)\s+)*)"
    r"(?P<name>[a-z][a-z0-9 ]*?)\s*\(\s*(?P<type>[^()]+?)\s*\)"
    r"(?:\s+starting\s+as\s+(?P<default>.+?))?\.$",
    re.I,
)
_RENAME_PROP_RE = re.compile(
    r"^rename\s+(?:the\s+)?(?P<old>[a-z][a-z0-9 ]*?)\s+to\s+(?:the\s+)?(?P<new>[a-z][a-z0-9 ]*?)\.$",
    re.I,
)
_REMOVE_PROP_RE = re.compile(
    r"^remove\s+(?:the\s+)?(?P<name>[a-z][a-z0-9 ]*?)"
    r"(?:,\s*(?P<disp>discarding\s+its\s+values|archiving\s+its\s+values\s+into\s+(?P<arch>[a-z][a-z0-9 ]*?)))?\.$",
    re.I,
)
_MAKE_REQ_RE = re.compile(
    r"^make\s+(?:the\s+)?(?P<name>[a-z][a-z0-9 ]*?)\s+required"
    r"(?:,\s*starting\s+as\s+(?P<default>.+?)\s+when\s+nothing)?\.$",
    re.I,
)
_NARROW_PROP_RE = re.compile(
    r"^(?:narrow|change)\s+(?:the\s+)?(?P<name>[a-z][a-z0-9 ]*?)\s+from\s+(?P<old>.+?)\s+to\s+(?P<new>.+?)\.$",
    re.I,
)


def _parse_shape_type(compiler, raw_type: str, line) -> tuple[str, bool]:
    text = raw_type.strip()
    optional = False
    if text.casefold().endswith(", if any"):
        optional = True
        text = text[:-len(", if any")].strip()
    low = text.casefold()
    type_map = {
        "number": "number",
        "money": "money",
        "usd": "money",
        "text": "text",
        "percent": "percent",
        "yes or no": "yes or no",
        "time": "time",
        "date": "date",
    }
    if low in type_map:
        base_t = type_map[low]
    elif low in compiler.kinds:
        base_t = low
    elif low in compiler.choice_sets:
        base_t = low
    elif low in compiler.refinements:
        base_t = low
    elif re.match(r"(?:append[- ]only )?(?:list|set|map) of ", low):
        raise EnglishError(
            f'A shape revision can\'t add a list, a set or a map: "{text}".',
            line, stage="compile", teach="types",
            hint='Describe it where the kind is described, as in "A door has some tags (list of text).", '
                 'and start the program again.',
        )
    else:
        raise EnglishError(
            f'I do not know the property type "{text}" in this shape revision.',
            line, stage="compile", teach="types",
            hint="Use number, money, text, percent, yes or no, or a kind or choice already described.",
        )
    return (f"{base_t}?" if optional else base_t), optional


def _fitting_literal(compiler, text: str, ftype: str, line):
    value = _parse_literal_value(text, compiler.base_prim(ftype), line)
    refinement = compiler.refinements.get(ftype.rstrip("?"))
    if refinement is not None and value is not None and not refinement.check(value):
        raise EnglishError(
            f"{text.strip()} does not fit {compiler.describe(ftype.rstrip('?'))}: {refinement.rule_text}.",
            line, stage="compile", teach="refinement",
        )
    return value


def _parse_literal_value(text: str, ftype: str, line):
    raw = text.strip()
    base_t = ftype.rstrip("?")
    if raw.casefold() == "nothing":
        if not ftype.endswith("?"):
            raise EnglishError(
                '"nothing" can only be used for an "if any" property.',
                line, stage="compile", teach="fit",
            )
        return None
    if base_t == "text":
        if len(raw) >= 2 and raw[0] == '"' and raw[-1] == '"':
            return raw[1:-1]
        raise EnglishError(
            f'A text starting value must be in quotes, not {raw}.',
            line, stage="compile", teach="quotes",
        )
    if base_t == "money":
        m = re.fullmatch(r"(-?)\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", raw)
        if m:
            sign = -1 if m.group(1) else 1
            return sign * Fraction(m.group(2).replace(",", ""))
        raise EnglishError(
            f'A money starting value looks like $0 or $10, not {raw}.',
            line, stage="compile", teach="fit",
        )
    if base_t == "number":
        cleaned = raw.replace(",", "")
        if re.fullmatch(r"-?[0-9]+(?:\.[0-9]+)?", cleaned):
            return Fraction(cleaned)
        raise EnglishError(
            f'A number starting value must be a number, not {raw}.',
            line, stage="compile", teach="fit",
        )
    if base_t == "percent":
        m = re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?)%", raw)
        if m:
            return Fraction(m.group(1)) / 100
        raise EnglishError(
            f'A percent starting value looks like 10%, not {raw}.',
            line, stage="compile", teach="fit",
        )
    if base_t == "yes or no":
        if raw.casefold() == "yes":
            return True
        if raw.casefold() == "no":
            return False
        raise EnglishError(
            f'A yes-or-no starting value must be "yes" or "no", not {raw}.',
            line, stage="compile", teach="fit",
        )
    return raw


def _rule_mentions_field(rule, field_name: str) -> bool:
    text = getattr(rule, "text", "") or ""
    return re.search(rf"\b{re.escape(field_name)}\b", text, re.I) is not None


def _is_lifecycle_field(compiler, kind_name: str, field_name: str) -> bool:
    from .compiler import base
    K = compiler.kinds.get(kind_name)
    if K is None:
        return False
    ftype = K.fields.get(field_name)
    if ftype and base(ftype) in getattr(compiler, "lifecycles", {}):
        return True
    if kind_name in getattr(compiler, "kind_lifecycles", {}):
        return True
    for hrule in getattr(K, "history_rules", ()):
        if getattr(hrule, "prop", None) == field_name:
            return True
    return False


def declare_shape_revision(compiler, s, name: str, kind_name: str, children):
    """Parse and validate 'A revision called <name> for <kind>:'."""
    K = compiler.kinds[kind_name]
    if K.is_record:
        s.fail(f'"{K.word}" is a record, not a stored kind of thing.', teach="fit")
    if not children:
        s.fail(f'Write at least one property change under the revision "{name}".', teach="empty_block")

    live_kinds = getattr(compiler, "_live_shape_kinds", None)
    if live_kinds is None:
        live_kinds = compiler._live_shape_kinds = set()
    prospective = getattr(compiler, "_live_shape_prospective", None)
    if prospective is None:
        prospective = compiler._live_shape_prospective = {}
    specs = getattr(compiler, "_live_shape_specs", None)
    if specs is None:
        specs = compiler._live_shape_specs = {}

    ops = []
    for child in children:
        text = child.text.strip()
        m_add = _ADD_PROP_RE.fullmatch(text)
        if m_add:
            mods = set(m_add.group("mods").casefold().split())
            fname = " ".join(m_add.group("name").strip().casefold().split())
            ftype, optional = _parse_shape_type(compiler, m_add.group("type"), child)
            default_raw = (m_add.group("default") or "").strip()
            cond_expr = ""
            else_expr = ""
            if not optional and not default_raw:
                raise EnglishError(
                    f'Adding required property "{fname}" to {K.word} needs a "starting as ..." value for existing things, or ", if any".',
                    child, stage="compile", teach="starts_form",
                    hint=f'Write: Add a {fname} ({ftype}) starting as ... . or Add a {fname} ({ftype}, if any).',
                )
            if fname in K.fields and (kind_name, fname) not in prospective:
                raise EnglishError(
                    f'{K.word.capitalize()} already has a property called "{fname}".',
                    child, stage="compile", teach="taken",
                )
            if default_raw:
                m_when = re.fullmatch(r"(.+?)\s+when\s+(.+?),\s*otherwise\s+(.+)", default_raw, re.I)
                if m_when:
                    default_raw = m_when.group(1).strip()
                    cond_expr = m_when.group(2).strip()
                    else_expr = m_when.group(3).strip()
                    _fitting_literal(compiler, default_raw, ftype, child)
                    _fitting_literal(compiler, else_expr, ftype, child)
                    _check_starting_condition(compiler, K, kind_name, fname, ftype, "private" in mods, cond_expr, child)
                else:
                    _fitting_literal(compiler, default_raw, ftype, child)
            op = ShapeOp(
                op="add",
                field_name=fname,
                field_type=ftype,
                plain_type=compiler.base_prim(ftype),
                default_expr=default_raw,
                cond_expr=cond_expr,
                else_expr=else_expr,
                optional=optional,
                is_private="private" in mods,
                is_permanent="permanent" in mods,
                is_forgettable="forgettable" in mods,
                line=child,
            )
            ops.append(op)
            K.fields[fname] = ftype
            if op.is_private:
                K.private_fields.add(fname)
            if op.is_permanent:
                K.permanent_fields.add(fname)
            if op.is_forgettable:
                if compiler.structured is None:
                    from ._structured import FrontEnd
                    compiler.structured = FrontEnd(compiler)
                compiler.structured.forgettable_fields.add((K.word.casefold(), fname))
            K.starts[fname] = None if optional else _fitting_literal(compiler, default_raw, ftype, child)
            prospective[(kind_name, fname)] = op
            live_kinds.add(kind_name)
            continue

        m_ren = _RENAME_PROP_RE.fullmatch(text)
        if m_ren:
            old_name = " ".join(m_ren.group("old").strip().casefold().split())
            new_name = " ".join(m_ren.group("new").strip().casefold().split())
            if old_name not in K.fields:
                raise EnglishError(
                    f'{K.word.capitalize()} has no property called "{old_name}" to rename.',
                    child, stage="compile", teach="unknown_property",
                )
            if new_name in K.fields and (kind_name, new_name) not in prospective:
                raise EnglishError(
                    f'{K.word.capitalize()} already has a property called "{new_name}".',
                    child, stage="compile", teach="taken",
                )
            klife = getattr(compiler, "kind_lifecycles", {}).get(kind_name)
            if (klife is not None and getattr(klife, "prop", None) == old_name) or any(
                getattr(hr, "prop", None) == old_name for hr in getattr(K, "history_rules", ())
            ):
                raise EnglishError(
                    f'"{old_name}" is protected by a one-way lifecycle or history rule on {K.word} and cannot be renamed.',
                    child, stage="compile", teach="history_rule",
                    hint="Keep the property name that the history or lifecycle rule watches.",
                )
            ftype = K.fields[old_name]
            op = ShapeOp(
                op="rename",
                field_name=old_name,
                new_name=new_name,
                field_type=ftype,
                plain_type=compiler.base_prim(ftype),
                is_private=old_name in K.private_fields,
                is_permanent=old_name in K.permanent_fields,
                is_forgettable=old_name in compiler.forgettable_fields(kind_name),
                line=child,
            )
            ops.append(op)
            K.fields[new_name] = ftype
            if old_name in K.private_fields:
                K.private_fields.add(new_name)
            if old_name in K.permanent_fields:
                K.permanent_fields.add(new_name)
            if old_name in compiler.forgettable_fields(kind_name):
                if compiler.structured is not None:
                    compiler.structured.forgettable_fields.add((K.word.casefold(), new_name))
            exp_map = compiler.expiring_fields(kind_name)
            if old_name in exp_map and compiler.structured is not None:
                compiler.structured.expiring_fields[(K.word.casefold(), new_name)] = exp_map[old_name]
            if old_name in K.starts:
                K.starts[new_name] = K.starts[old_name]
            else:
                K.starts[new_name] = None
                K.starts[old_name] = None
            prospective[(kind_name, new_name)] = op
            live_kinds.add(kind_name)
            continue

        m_rem = _REMOVE_PROP_RE.fullmatch(text)
        if m_rem:
            fname = " ".join(m_rem.group("name").strip().casefold().split())
            disp = (m_rem.group("disp") or "").strip().casefold()
            arch = " ".join((m_rem.group("arch") or "").strip().casefold().split())
            if fname not in K.fields:
                raise EnglishError(
                    f'{K.word.capitalize()} has no property called "{fname}" to remove.',
                    child, stage="compile", teach="unknown_property",
                )
            if not disp:
                raise EnglishError(
                    f'Removing "{fname}" from {K.word} would lose existing values silently.',
                    child, stage="compile", teach="permanent",
                    hint=f'Write "Remove {fname}, discarding its values." or "Remove {fname}, archiving its values into <list>.".',
                )
            if fname in K.permanent_fields:
                raise EnglishError(
                    f'"{fname}" is permanent on {K.word} and cannot be removed.',
                    child, stage="compile", teach="permanent",
                )
            if _is_lifecycle_field(compiler, kind_name, fname):
                raise EnglishError(
                    f'"{fname}" is protected by a lifecycle or history rule on {K.word} and cannot be removed.',
                    child, stage="compile", teach="history_rule",
                )
            if any(rule.kind == kind_name and rule.field == fname for rule in compiler.unique_rules):
                raise EnglishError(
                    f'"{fname}" has a uniqueness rule on {K.word} and cannot be removed.',
                    child, stage="compile", teach="rule_form",
                )
            if any(_rule_mentions_field(rule, fname) for rule in K.rules):
                raise EnglishError(
                    f'"{fname}" is used by a rule on {K.word} and cannot be removed.',
                    child, stage="compile", teach="rule_form",
                )
            if arch:
                if fname in K.private_fields:
                    raise EnglishError(
                        f'Private property "{fname}" cannot be archived into "{arch}".',
                        child, stage="compile", teach="privacy",
                    )
                binding = compiler.globals.find(arch)
                if binding is None:
                    raise EnglishError(
                        f'Archive list "{arch}" must be declared with "Let" before this revision.',
                        child, stage="compile", teach="unknown_variable",
                    )
            ops.append(ShapeOp(
                op="remove",
                field_name=fname,
                field_type=K.fields[fname],
                disposition="archive" if arch else "discard",
                archive_var=arch,
                line=child,
            ))
            live_kinds.add(kind_name)
            continue

        m_req = _MAKE_REQ_RE.fullmatch(text)
        if m_req:
            fname = " ".join(m_req.group("name").strip().casefold().split())
            default_raw = (m_req.group("default") or "").strip()
            if fname not in K.fields:
                raise EnglishError(
                    f'{K.word.capitalize()} has no property called "{fname}".',
                    child, stage="compile", teach="unknown_property",
                )
            if not K.fields[fname].endswith("?"):
                raise EnglishError(
                    f'"{fname}" is already required on {K.word}.',
                    child, stage="compile", teach="fit",
                )
            if fname in K.permanent_fields or _is_lifecycle_field(compiler, kind_name, fname):
                raise EnglishError(
                    f'"{fname}" is protected on {K.word} and cannot be narrowed.',
                    child, stage="compile", teach="permanent",
                )
            if not default_raw:
                raise EnglishError(
                    f'Narrowing "{fname}" to required could fail on existing things whose "{fname}" is nothing.',
                    child, stage="compile", teach="fit",
                    hint=f'Write: Make {fname} required, starting as <value> when nothing.',
                )
            target_type = K.fields[fname].rstrip("?")
            _fitting_literal(compiler, default_raw, target_type, child)
            ops.append(ShapeOp(
                op="narrow_required",
                field_name=fname,
                field_type=target_type,
                plain_type=compiler.base_prim(target_type),
                default_expr=default_raw,
                line=child,
            ))
            live_kinds.add(kind_name)
            continue

        m_nar = _NARROW_PROP_RE.fullmatch(text)
        if m_nar:
            fname = " ".join(m_nar.group("name").strip().casefold().split())
            raise EnglishError(
                f'Narrowing "{fname}" without saying what happens to existing values would lose data silently.',
                child, stage="compile", teach="fit",
                hint='Use "Add ...", "Rename ... to ...", or "Make <property> required, starting as <value> when nothing.".',
            )

        raise EnglishError(
            f'I could not read "{text}" as a shape change for {K.word}.',
            child, stage="compile", teach="kind_form",
            hint='Write "Add a <name> (<type>) starting as <value>.", "Add a <name> (<type>, if any).", or "Rename <old> to <new>.".',
        )

    spec = ShapeRevisionSpec(name=name, kind_name=kind_name, ops=tuple(ops), line=s.line)
    specs[name] = spec
    compiler.has_revisions = True
    compiler.has_promises = True
    return spec


_STARTING_CONDITION_RE = re.compile(
    r"(?:its|the\s+[a-z][a-z0-9 ]*?'s)\s+([a-z][a-z0-9 ]*?)\s+"
    r"(is at least|is at most|is more than|is less than|is not|is)\s+(.+)",
    re.I,
)


def _check_starting_condition(compiler, K, kind_name, fname, ftype, private, cond_expr, line):
    """A starting value chosen by another property tells about it, and must be chosen by one that can be read."""
    match = _STARTING_CONDITION_RE.fullmatch(cond_expr.strip())
    source = " ".join(match.group(1).casefold().split()) if match else None
    against = match.group(3).strip() if match else ""
    if source is None or source not in K.fields or not re.fullmatch(
            r'-?\$?\d[\d,]*(?:\.\d+)?%?|"[^"]*"|yes|no', against):
        raise EnglishError(
            f'I can\'t read the condition "{cond_expr}" on the starting value of "{fname}".',
            line, stage="compile", teach="starts_form",
            hint=f'Compare one property of the {K.word}, such as "starting as ... when its balance is at least $100, '
                 'otherwise ...".',
        )
    forgettable = source in compiler.forgettable_fields(kind_name)
    hidden = source in K.private_fields or compiler.type_contains_protected(K.fields[source])
    if forgettable or (hidden and not private):
        raise EnglishError(
            f'The starting value of "{fname}" would tell what the {K.word}\'s {source} is, which is '
            f'{"forgettable" if forgettable else "private"}.',
            line, stage="compile", teach="privacy",
            hint="Choose the starting value by a property anyone may see." if forgettable else
                 f"Add it as a private property: Add a private {fname} ({ftype}) starting as ... .",
        )
    _check_compared_value(compiler, K, source, match.group(2).casefold(), against, line)


_COMPARED_VALUES = {
    "number": (r"-?\d[^%]*", "5"),
    "money": (r"-?\$[^%]*", "$5"),
    "percent": (r"-?\d.*%", "5%"),
    "text": (r'".*"', '"x"'),
    "yes or no": ("yes|no", "yes"),
}


def _check_compared_value(compiler, K, source, comparison, against, line):
    """The value a starting condition names must be of the property's own type."""
    held = K.fields[source].rstrip("?")
    choices = compiler.choice_sets.get(held)
    form, example = _COMPARED_VALUES.get(compiler.base_prim(held), (None, None))
    if choices is not None:
        form, example = "|".join(re.escape(f'"{one}"') for one in choices.displays), f'"{choices.displays[0]}"'
    if form is None or not re.fullmatch(form, against):
        raise EnglishError(
            f"I can't compare the {K.word}'s {source} with {against}: the {source} is {compiler.describe(held)}.",
            line, stage="compile", teach="compare_kinds",
            hint=f"Compare it with a value such as {example}." if example else
                 "Choose the starting value by a property that is a number, money, a percent, text or a choice.",
        )
    if comparison not in ("is", "is not") and example not in ("5", "$5", "5%"):
        raise EnglishError(
            f"The {K.word}'s {source} is {compiler.describe(held)}, which can't be more or less than another value.",
            line, stage="compile", teach="compare_kinds",
            hint=f'Use "is" or "is not": its {source} is {example}.',
        )


def _eval_default_cond(world, thing, cond_expr: str) -> bool:
    m = _STARTING_CONDITION_RE.fullmatch(cond_expr.strip())
    if not m:
        return False
    fname = " ".join(m.group(1).strip().casefold().split())
    op = m.group(2).strip().casefold()
    raw_rhs = m.group(3).strip()
    lhs = thing.fields.get(fname)
    if lhs is None:
        return False
    if raw_rhs.startswith('"') and raw_rhs.endswith('"'):
        rhs = raw_rhs[1:-1]
    elif raw_rhs.casefold() in ("yes", "no"):
        rhs = raw_rhs.casefold() == "yes"
    else:
        rhs = Fraction(re.sub(r"[$,%]", "", raw_rhs)) / (100 if raw_rhs.endswith("%") else 1)
    if op == "is at least":
        return lhs >= rhs
    if op == "is at most":
        return lhs <= rhs
    if op == "is more than":
        return lhs > rhs
    if op == "is less than":
        return lhs < rhs
    if op == "is not":
        return lhs != rhs
    return lhs == rhs


def _init_shape_slot(world, kind_name: str, compiler) -> ShapeSlot:
    live = state_for(world)
    if kind_name in live.shapes:
        return live.shapes[kind_name]
    K = compiler.kinds[kind_name]
    prospective = getattr(compiler, "_live_shape_prospective", {})
    initial_fields = {f for f in K.fields if (kind_name, f) not in prospective}
    slot = ShapeSlot(
        kind_name=kind_name,
        active_rev=1,
        revisions={1: None},
        active_fields=set(initial_fields),
        field_aliases={},
        reverse_aliases={},
        removed_fields=set(),
        field_types={f: K.fields[f] for f in initial_fields},
        private_fields={f for f in K.private_fields if f in initial_fields},
        permanent_fields={f for f in K.permanent_fields if f in initial_fields},
        forgettable_fields={f for f in compiler.forgettable_fields(kind_name) if f in initial_fields},
        expiring_fields={f for f in compiler.expiring_fields(kind_name) if f in initial_fields},
        defaults={},
        rev_snapshots={1: (frozenset(initial_fields), {}, frozenset())},
    )
    live.shapes[kind_name] = slot
    return slot


def read_field(world, thing, kind_name: str, field_name: str, *, for_rule: bool = False):
    live = getattr(world, "live_upgrades", None)
    if live is not None and kind_name in live.shapes:
        slot = live.shapes[kind_name]
        if for_rule:
            target = slot.field_aliases.get(field_name, field_name)
            return thing.fields[target]
        if field_name in slot.field_aliases:
            new_name = slot.field_aliases[field_name]
            raise EnglishError(
                f'"{field_name}" was renamed to "{new_name}" on {kind_name}.',
                stage="run", recoverable=True, teach="unknown_property",
                hint=f'Use "{new_name}" instead of "{field_name}".',
            )
        if field_name in slot.removed_fields:
            raise EnglishError(
                f'"{field_name}" was removed from {kind_name}.',
                stage="run", recoverable=True, teach="unknown_property",
            )
        if field_name not in slot.active_fields:
            raise EnglishError(
                f'{kind_name.capitalize()} has no "{field_name}" yet; install the revision that adds it first.',
                stage="run", recoverable=True, teach="unknown_property",
            )
    if field_name not in thing.fields:
        raise EnglishError(
            f'{thing.name} has no "{field_name}" yet.',
            stage="run", recoverable=True, teach="unknown_property",
        )
    return thing.fields[field_name]


def _made_required(world, live, kind_name: str, field_name: str) -> bool:
    """Whether an installed revision made this property, which the program declares "if any", required."""
    for kind in world.ancestors(kind_name):
        slot = live.shapes.get(kind)
        declared = world.revision_compiler.kinds[kind].fields.get(field_name)
        if slot is not None and declared is not None and declared.endswith("?"):
            if not slot.field_types.get(field_name, "?").endswith("?"):
                return True
    return False


def check_field_writable(world, thing, kind_name: str, field_name: str, value=...):
    live = getattr(world, "live_upgrades", None)
    if live is not None and value is None and _made_required(world, live, kind_name, field_name):
        raise EnglishError(
            f'"{field_name}" is required on every {kind_name} since a revision made it so, so {thing.name}\'s '
            "cannot be nothing.",
            stage="run", recoverable=True, teach="fit",
        )
    if live is None or kind_name not in live.shapes:
        return
    slot = live.shapes[kind_name]
    if field_name in slot.field_aliases:
        new_name = slot.field_aliases[field_name]
        raise EnglishError(
            f'"{field_name}" was renamed to "{new_name}" on {kind_name}.',
            stage="run", recoverable=True, teach="unknown_property",
            hint=f'Change "{new_name}" instead of "{field_name}".',
        )
    if field_name in slot.removed_fields:
        raise EnglishError(
            f'"{field_name}" was removed from {kind_name}.',
            stage="run", recoverable=True, teach="unknown_property",
        )
    if field_name not in slot.active_fields:
        raise EnglishError(
            f'{kind_name.capitalize()} has no "{field_name}" yet; install the revision that adds it first.',
            stage="run", recoverable=True, teach="unknown_property",
        )
    if field_name in slot.permanent_fields:
        raise EnglishError(
            f'"{field_name}" is permanent on {kind_name} and cannot be changed.',
            stage="run", recoverable=True, teach="permanent",
        )


def apply_shape_to_new_thing(world, kind_name: str, fields: dict):
    live = getattr(world, "live_upgrades", None)
    if live is None:
        return
    for k in world.ancestors(kind_name):
        slot = live.shapes.get(k)
        if slot is None:
            continue
        for old_name, new_name in slot.field_aliases.items():
            if new_name in fields and fields[new_name] is not None:
                fields.pop(old_name, None)
            elif old_name in fields and fields[old_name] is not None:
                fields[new_name] = fields.pop(old_name)
            elif old_name in fields:
                fields.pop(old_name, None)
        for rem in slot.removed_fields:
            fields.pop(rem, None)
        for fname in list(fields):
            if fname not in slot.active_fields and fname in getattr(world.revision_compiler.kinds[k], "fields", ()):
                fields.pop(fname, None)
        for fname, val_fn in slot.defaults.items():
            if fname in slot.active_fields and (fields.get(fname) is None and _made_required(world, live, k, fname)
                                                or fname not in fields):
                fields[fname] = val_fn(world, fields)


def _check_no_active_trial_for_kind(world, kind_name: str):
    if not world.revision_trials:
        return
    compiler = getattr(world, "revision_compiler", None)
    for slot_id in world.revision_trials:
        live = getattr(world, "live_upgrades", None)
        if live is not None:
            if slot_id in live.reaction_specs and live.reaction_specs[slot_id].kind_name == kind_name:
                raise EnglishError(
                    f'Cannot change the shape of {kind_name} while a trial rollout is running on "{live.reaction_specs[slot_id].name}".',
                    stage="run", recoverable=True, teach="promise_broken",
                    hint="Install or restore the trial before changing the kind's properties.",
                )
            if slot_id in live.keeper_specs and live.keeper_specs[slot_id].kind_name == kind_name:
                raise EnglishError(
                    f'Cannot change the shape of {kind_name} while a trial rollout is running on "{live.keeper_specs[slot_id].name}".',
                    stage="run", recoverable=True, teach="promise_broken",
                    hint="Install or restore the trial before changing the kind's properties.",
                )
        if compiler is not None and slot_id in compiler.procs:
            proc = compiler.procs[slot_id]
            shapes = getattr(proc, "shapes", ()) or (proc,)
            for p in shapes[0].params:
                if p.type.rstrip("?") == kind_name:
                    raise EnglishError(
                        f'Cannot change the shape of {kind_name} while a trial rollout is running on "{slot_id}".',
                        stage="run", recoverable=True, teach="promise_broken",
                        hint="Install or restore the trial before changing the kind's properties.",
                    )


def stage_shape_install(world, spec: ShapeRevisionSpec) -> str | None:
    if world.reacting:
        return "A shape revision cannot be installed while a reaction is running."
    if world.hold is not None:
        return "A revision cannot be changed while a transaction is held."
    live = state_for(world)
    if spec.kind_name in live.pending_shapes or spec.kind_name in live.pending_shape_restores:
        return f'A shape revision for "{spec.kind_name}" is already waiting for the end of this turn.'
    try:
        _check_no_active_trial_for_kind(world, spec.kind_name)
    except EnglishError as err:
        return err.message
    slot = _init_shape_slot(world, spec.kind_name, world.revision_compiler)
    next_rev = max(slot.revisions, default=1) + 1
    live.pending_shapes[spec.kind_name] = (next_rev, spec)
    return None


def stage_shape_restore(world, kind_name: str, target_rev: int) -> str | None:
    if world.reacting:
        return "A shape revision cannot be restored while a reaction is running."
    if world.hold is not None:
        return "A revision cannot be changed while a transaction is held."
    live = state_for(world)
    if kind_name in live.pending_shapes or kind_name in live.pending_shape_restores:
        return f'A shape revision for "{kind_name}" is already waiting for the end of this turn.'
    slot = live.shapes.get(kind_name)
    if slot is None or target_rev not in slot.revisions:
        return f'Revision {target_rev} does not exist for "{kind_name}".'
    if target_rev == slot.active_rev:
        return None
    target_fields, target_aliases, _ = slot.rev_snapshots[target_rev]
    dropped = sorted(f for f in slot.active_fields if slot.reverse_aliases.get(f, f) not in target_fields)
    if dropped:
        names = ", ".join(f'"{f}"' for f in dropped)
        return (
            f'Restoring "{kind_name}" to revision {target_rev} would drop {names} and lose existing values. '
            'Keep the newer shape or declare a revision that says what happens to those values.'
        )
    live.pending_shape_restores[kind_name] = target_rev
    return None


def _rename_retention_state(world, kind_name: str, old_name: str, new_name: str):
    klow = kind_name.casefold()
    olow = old_name.casefold()
    nlow = new_name.casefold()
    ffields = getattr(world, "_forgettable_fields", None)
    if ffields and (klow, olow) in ffields:
        world._forgettable_fields = frozenset(ffields) - {(klow, olow)} | {(klow, nlow)}
    fexp = getattr(world, "_forgettable_expirations", None)
    if isinstance(fexp, dict) and (klow, olow) in fexp:
        fexp[(klow, nlow)] = fexp.pop((klow, olow))
    tombstones = getattr(world, "_retention_tombstones", None)
    if isinstance(tombstones, set):
        world._retention_tombstones = {
            (s, k, nlow if (k == klow and f == olow) else f)
            for s, k, f in tombstones
        }
    for attr in ("_retention_expiry_deadlines", "_retention_expiry_tokens"):
        mapping = getattr(world, attr, None)
        if isinstance(mapping, dict):
            setattr(world, attr, {
                (s, k, nlow if (k == klow and f == olow) else f): val
                for (s, k, f), val in mapping.items()
            })
    origins = getattr(world, "_retention_origins", None)
    if isinstance(origins, dict):
        world._retention_origins = {
            (s, k, nlow if (k == klow and f == olow) else f): {
                (ss, sk, nlow if (sk == klow and sf == olow) else sf)
                for ss, sk, sf in srcs
            }
            for (s, k, f), srcs in origins.items()
        }


def _apply_shape_spec(world, slot: ShapeSlot, next_rev: int, spec: ShapeRevisionSpec):
    things = [t for t in world.things.get(spec.kind_name, ()) if not t.removed]
    for op in spec.ops:
        if op.op == "add":
            if op.field_name in slot.active_fields:
                raise EnglishError(
                    f'"{op.field_name}" is already on {spec.kind_name}.',
                    op.line, stage="run", recoverable=True, teach="taken",
                )
            default_val = None if op.optional else _parse_literal_value(op.default_expr, op.plain_type, op.line)
            else_val = _parse_literal_value(op.else_expr, op.plain_type, op.line) if op.else_expr else default_val
            for thing in things:
                if op.cond_expr:
                    val = default_val if _eval_default_cond(world, thing, op.cond_expr) else else_val
                else:
                    val = default_val
                thing.fields[op.field_name] = val
            slot.active_fields.add(op.field_name)
            slot.removed_fields.discard(op.field_name)
            slot.field_types[op.field_name] = op.field_type
            if op.is_private:
                slot.private_fields.add(op.field_name)
            if op.is_permanent:
                slot.permanent_fields.add(op.field_name)
            if op.is_forgettable:
                slot.forgettable_fields.add(op.field_name)
                world._forgettable_fields = frozenset(getattr(world, "_forgettable_fields", None) or ()) | {
                    (spec.kind_name.casefold(), op.field_name.casefold())}
            if op.cond_expr:
                slot.defaults[op.field_name] = (
                    lambda w, flds, dv=default_val, ev=else_val, ce=op.cond_expr: (
                        dv if _eval_default_cond(w, type("_T", (), {"fields": flds})(), ce) else ev
                    )
                )
            else:
                slot.defaults[op.field_name] = lambda _w, _f, dv=default_val: dv
        elif op.op == "rename":
            if op.field_name not in slot.active_fields:
                raise EnglishError(
                    f'"{op.field_name}" is not currently on {spec.kind_name} to rename.',
                    op.line, stage="run", recoverable=True, teach="unknown_property",
                )
            for thing in things:
                if op.field_name in thing.fields:
                    thing.fields[op.new_name] = thing.fields.pop(op.field_name)
            slot.active_fields.discard(op.field_name)
            slot.active_fields.add(op.new_name)
            orig = slot.reverse_aliases.pop(op.field_name, op.field_name)
            slot.field_aliases[orig] = op.new_name
            slot.field_aliases[op.field_name] = op.new_name
            slot.reverse_aliases[op.new_name] = orig
            if op.field_name in slot.field_types:
                slot.field_types[op.new_name] = slot.field_types[op.field_name]
            for flag_set in (slot.private_fields, slot.permanent_fields, slot.forgettable_fields, slot.expiring_fields):
                if op.field_name in flag_set:
                    flag_set.discard(op.field_name)
                    flag_set.add(op.new_name)
            if op.field_name in slot.defaults:
                slot.defaults[op.new_name] = slot.defaults.pop(op.field_name)
            for idx, urule in enumerate(list(world.unique_rules)):
                rk, rp, rtext, vtype = urule
                if rk == spec.kind_name and rp == op.field_name:
                    world.unique_rules[idx] = (rk, op.new_name, rtext, vtype)
                    old_key = (rk, op.field_name)
                    if old_key in world.unique_index:
                        world.unique_index[(rk, op.new_name)] = world.unique_index.pop(old_key)
            _rename_retention_state(world, spec.kind_name, op.field_name, op.new_name)
            _list_limits.renamed(world, spec.kind_name, op.field_name, op.new_name)
        elif op.op == "remove":
            if op.field_name not in slot.active_fields:
                raise EnglishError(
                    f'"{op.field_name}" is not currently on {spec.kind_name}.',
                    op.line, stage="run", recoverable=True, teach="unknown_property",
                )
            if op.disposition == "archive" and op.archive_var:
                cur_list = world.globals.vars.get(op.archive_var, ())
                archived = tuple(t.fields.get(op.field_name) for t in things)
                world.globals.vars[op.archive_var] = tuple(cur_list) + archived
            for thing in things:
                thing.fields.pop(op.field_name, None)
            slot.active_fields.discard(op.field_name)
            slot.removed_fields.add(op.field_name)
            slot.defaults.pop(op.field_name, None)
        elif op.op == "narrow_required":
            if op.field_name not in slot.active_fields:
                raise EnglishError(
                    f'"{op.field_name}" is not currently on {spec.kind_name}.',
                    op.line, stage="run", recoverable=True, teach="unknown_property",
                )
            fill = _parse_literal_value(op.default_expr, op.plain_type, op.line)
            for thing in things:
                if thing.fields.get(op.field_name) is None:
                    thing.fields[op.field_name] = fill
            slot.field_types[op.field_name] = op.field_type
            slot.defaults[op.field_name] = lambda _w, _f, dv=fill: dv

    world.indexes = {}
    world.unique_index = {}
    for rk, rp, rtext, _vtype in world.unique_rules:
        if rk == spec.kind_name:
            seen = {}
            for thing in things:
                val = thing.fields.get(rp)
                if val is None:
                    continue
                vkey = world._key(val)
                if vkey in seen:
                    msg = f'That would break a rule: "{rtext}"'
                    raise EnglishError(
                        msg, spec.line, stage="run", recoverable=True,
                        hint="Two existing things would end up with the same unique value.",
                        teach="rule_broken",
                    )
                seen[vkey] = thing
            world.unique_index[(rk, rp)] = seen
    for thing in things:
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise EnglishError(
                    f'That would break a rule: "{rule.text}"',
                    spec.line, stage="run", recoverable=True,
                    hint="No existing things were changed because one of them would break a kind rule.",
                    teach="rule_broken",
                )
    slot.active_rev = next_rev
    slot.revisions[next_rev] = spec
    slot.rev_snapshots[next_rev] = (
        frozenset(slot.active_fields),
        dict(slot.field_aliases),
        frozenset(slot.removed_fields),
    )


def _apply_shape_restore(world, slot: ShapeSlot, target_rev: int):
    target_fields, target_aliases, _ = slot.rev_snapshots[target_rev]
    things = [t for t in world.things.get(slot.kind_name, ()) if not t.removed]
    for cur_name, orig_name in list(slot.reverse_aliases.items()):
        want_name = target_aliases.get(orig_name, orig_name)
        if cur_name != want_name and cur_name in slot.active_fields:
            for thing in things:
                if cur_name in thing.fields:
                    thing.fields[want_name] = thing.fields.pop(cur_name)
            slot.active_fields.discard(cur_name)
            slot.active_fields.add(want_name)
            for flag_set in (slot.private_fields, slot.permanent_fields, slot.forgettable_fields, slot.expiring_fields):
                if cur_name in flag_set:
                    flag_set.discard(cur_name)
                    flag_set.add(want_name)
            for idx, urule in enumerate(list(world.unique_rules)):
                rk, rp, rtext, vtype = urule
                if rk == slot.kind_name and rp == cur_name:
                    world.unique_rules[idx] = (rk, want_name, rtext, vtype)
            _rename_retention_state(world, slot.kind_name, cur_name, want_name)
            _list_limits.renamed(world, slot.kind_name, cur_name, want_name)
    slot.field_aliases = dict(target_aliases)
    slot.reverse_aliases = {v: k for k, v in target_aliases.items()}
    slot.active_fields = set(target_fields)
    slot.active_rev = target_rev
    world.indexes = {}
    world.unique_index = {}
    for rk, rp, _rtext, _vtype in world.unique_rules:
        if rk == slot.kind_name:
            seen = {}
            for thing in things:
                val = thing.fields.get(rp)
                if val is not None:
                    seen[world._key(val)] = thing
            world.unique_index[(rk, rp)] = seen
    for thing in things:
        for rule in world.rules_for(thing.kind):
            if not rule.fn(world, thing):
                raise EnglishError(
                    f'That would break a rule: "{rule.text}"',
                    stage="run", recoverable=True, teach="rule_broken",
                )


def _safe_chapter_path(base_folder: str | None, file_name: str, line) -> Path:
    if not file_name or not file_name.strip():
        raise EnglishError("Give the replacement chapter a file name in quotes.", line, stage="run", recoverable=True, teach="chapter")
    root = Path(base_folder or os.getcwd()).resolve()
    raw = Path(file_name)
    if raw.is_absolute():
        raise EnglishError("A replacement chapter file must be inside the program folder.", line, stage="run", recoverable=True, teach="chapter")
    candidate = root / raw
    current = root
    for part in raw.parts:
        if part in ("..", ""):
            raise EnglishError("A replacement chapter path cannot leave the program folder.", line, stage="run", recoverable=True, teach="chapter")
        current = current / part
        if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
            raise EnglishError("A replacement chapter path cannot follow links.", line, stage="run", recoverable=True, teach="chapter")
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        raise EnglishError(f'I could not find the replacement chapter "{file_name}". It is looked for beside the '
                           f'chapter it replaces, in the folder "{root.name}".', line, stage="run", recoverable=True,
                           teach="file")
    if root not in resolved.parents and resolved != root:
        raise EnglishError("A replacement chapter path cannot leave the program folder.", line, stage="run", recoverable=True, teach="chapter")
    if not resolved.is_file():
        raise EnglishError(f'"{file_name}" is not a regular chapter file.', line, stage="run", recoverable=True, teach="file")
    return resolved


def _chapter_exports(compiler, unit):
    shares = getattr(unit, "shares", None)
    procs = {}
    for vname, proc in compiler.procs.every():
        shapes = getattr(proc, "shapes", ()) or (proc,)
        for sh in shapes:
            if sh.unit is unit and (shares is None or vname in shares):
                procs[(vname, tuple(p.prep or "" for p in sh.params))] = sh
    workouts = {}
    for wname, w in compiler.workouts.every():
        if w.unit is unit and (shares is None or wname in shares):
            workouts[wname] = w
    kinds = {}
    for kname, K in compiler.kinds.items():
        if K.unit is unit and (shares is None or kname in shares or K.word.casefold() in shares):
            kinds[kname] = K
    return procs, workouts, kinds


def _check_chapter_compatibility(old_compiler, old_unit, new_compiler, new_unit, old_source: str, new_source: str,
                                 old_folder: str | None, new_folder: str | None, line):
    from ._constitution import check_constitution_non_weakening

    old_procs, old_workouts, old_kinds = _chapter_exports(old_compiler, old_unit)
    new_procs, new_workouts, new_kinds = _chapter_exports(new_compiler, new_unit)
    for key, op in old_procs.items():
        np = new_procs.get(key)
        if np is None:
            raise EnglishError(
                f'The replacement chapter no longer shares the verb "{op.verb}".',
                line, stage="run", recoverable=True, teach="shared",
                hint="Keep every shared verb and its roles in the replacement chapter.",
            )
        if len(op.params) != len(np.params) or op.return_type != np.return_type or any(
            a.type != b.type for a, b in zip(op.params, np.params)
        ):
            raise EnglishError(
                f'The replacement chapter changed the roles or answer type of "{op.verb}".',
                line, stage="run", recoverable=True, teach="verb_roles",
            )
    for wname, ow in old_workouts.items():
        nw = new_workouts.get(wname)
        if nw is None:
            raise EnglishError(
                f'The replacement chapter no longer shares the worked-out value "{wname}".',
                line, stage="run", recoverable=True, teach="shared",
            )
        if ow.type != nw.type or len(ow.params) != len(nw.params) or any(
            a.type != b.type for a, b in zip(ow.params, nw.params)
        ):
            raise EnglishError(
                f'The replacement chapter changed the inputs or answer type of "{wname}".',
                line, stage="run", recoverable=True, teach="fit",
            )
    added_fields = {}
    for kname, ok in old_kinds.items():
        nk = new_kinds.get(kname)
        if nk is None:
            raise EnglishError(
                f'The replacement chapter no longer shares the kind "{ok.word}".',
                line, stage="run", recoverable=True, teach="shared",
            )
        for fname, ftype in ok.fields.items():
            if fname not in nk.fields:
                raise EnglishError(
                    f'The replacement chapter removes "{fname}" from {ok.word}, which would lose existing values.',
                    line, stage="run", recoverable=True, teach="permanent",
                )
            if nk.fields[fname] != ftype:
                raise EnglishError(
                    f'The replacement chapter changes the type of "{fname}" on {ok.word} without a migration.',
                    line, stage="run", recoverable=True, teach="fit",
                )
            if fname in ok.private_fields and fname not in nk.private_fields:
                raise EnglishError(
                    f'The replacement chapter drops private protection from "{fname}" on {ok.word}.',
                    line, stage="run", recoverable=True, teach="privacy",
                )
            if fname in ok.permanent_fields and fname not in nk.permanent_fields:
                raise EnglishError(
                    f'The replacement chapter drops permanent protection from "{fname}" on {ok.word}.',
                    line, stage="run", recoverable=True, teach="permanent",
                )
            if fname in old_compiler.forgettable_fields(kname) and fname not in new_compiler.forgettable_fields(kname):
                raise EnglishError(
                    f'The replacement chapter drops forgettable protection from "{fname}" on {ok.word}.',
                    line, stage="run", recoverable=True, teach="privacy",
                )
            if fname in old_compiler.expiring_fields(kname) and fname not in new_compiler.expiring_fields(kname):
                raise EnglishError(
                    f'The replacement chapter drops expiry protection from "{fname}" on {ok.word}.',
                    line, stage="run", recoverable=True, teach="privacy",
                )
        for fname, ftype in nk.fields.items():
            if fname not in ok.fields:
                if not ftype.endswith("?") and fname not in nk.starts:
                    raise EnglishError(
                        f'The replacement chapter adds required property "{fname}" to {ok.word} without a "starts with" value.',
                        line, stage="run", recoverable=True, teach="starts_form",
                    )
                default_val = None if ftype.endswith("?") else nk.starts[fname]
                added_fields.setdefault(kname, {})[fname] = (ftype, default_val, fname in nk.private_fields, fname in nk.permanent_fields)

    accepted, reasons = check_constitution_non_weakening(old_source, new_source, (old_folder, new_folder))
    if not accepted:
        summary = "; ".join(reasons[:3]) if reasons else "it weakens an existing law"
        raise EnglishError(
            f"The replacement chapter did not pass the law check: {summary}",
            line, stage="run", recoverable=True, teach="promise_broken",
            hint="Keep every existing rule, permission, and property protection in the replacement chapter.",
        )

    _check_reactive_cycles(new_compiler, extra_line=line)
    return added_fields


def _build_chapter_revision_data(rev_id: int, source: str, folder: str | None, program, unit, added_fields: dict,
                                 chapter: ChapterSlot, line) -> ChapterRevisionData:
    compiler = program.compiler
    procs = {}
    for vname, proc in compiler.procs.every():
        for sh in (getattr(proc, "shapes", ()) or (proc,)):
            if sh.unit is unit:
                procs[(vname, tuple(p.prep or "" for p in sh.params))] = sh
    workouts = {wname: w for wname, w in compiler.workouts.every() if w.unit is unit}
    temp_out = []
    temp_world = program.run(out=temp_out.append, testing=True)
    reactions = tuple(r for r in temp_world.reactions if getattr(getattr(r, "line", None), "unit", None) is unit)
    keepers = tuple((ln, kp) for ln, kp in temp_world.keepers if getattr(ln, "unit", None) is unit)
    rules_by_kind = {}
    for kname, rlist in temp_world.rules.items():
        if kname in compiler.kinds and compiler.kinds[kname].unit is unit:
            rules_by_kind[kname] = tuple(rlist)
    unique_rules = tuple(
        u for u in temp_world.unique_rules
        if u[0] in compiler.kinds and compiler.kinds[u[0]].unit is unit
    )
    kind_shapes = {
        kname: frozenset(K.fields)
        for kname, K in compiler.kinds.items()
        if K.unit is unit
    }
    return ChapterRevisionData(
        rev_id=rev_id,
        source=source,
        folder=folder,
        program=program,
        procs=procs,
        workouts=workouts,
        reactions=reactions,
        keepers=keepers,
        rules_by_kind=rules_by_kind,
        unique_rules=unique_rules,
        kind_shapes=kind_shapes,
        added_fields=added_fields,
        values=_upgrade_fit.chapter_values(chapter, compiler, temp_world, line),
    )


def stage_chapter_replace(world, chapter_key: str, file_name: str, line) -> str | None:
    if world.reacting:
        return "A chapter cannot be replaced while a reaction is running."
    if world.hold is not None:
        return "A chapter cannot be replaced while a transaction is held."
    live = state_for(world)
    if chapter_key in live.pending_chapters or chapter_key in live.pending_chapter_restores:
        return f'A replacement for the "{chapter_key}" chapter is already waiting for the end of this turn.'
    cslot = live.chapters.get(chapter_key)
    if cslot is None:
        return f'No replaceable chapter named "{chapter_key}" is loaded.'
    if world.revision_trials:
        return f'Cannot replace the "{chapter_key}" chapter while a trial rollout is running.'
    from .compiler import compile_source
    try:
        path = _safe_chapter_path(cslot.folder, file_name, line)
        new_source = path.read_text(encoding="utf-8-sig")
        new_folder = str(path.parent)
        new_prog = compile_source(new_source, folder=new_folder, name=str(path),
                                  keeping=_upgrade_fit.KeptPlaces(cslot))
        cur_data = cslot.revisions[cslot.active_rev]
        old_compiler = cur_data.program.compiler
        old_unit = cslot.unit if cslot.active_rev == 1 else old_compiler.main
        added_fields = _check_chapter_compatibility(
            old_compiler, old_unit, new_prog.compiler, new_prog.compiler.main,
            cur_data.source, new_source, cur_data.folder, new_folder, line,
        )
        next_rev = max(cslot.revisions, default=1) + 1
        data = _build_chapter_revision_data(next_rev, new_source, new_folder, new_prog, new_prog.compiler.main, added_fields,
                                            cslot, line)
        _upgrade_fit.check_running_program(world, chapter_key, data)
    except EnglishError as err:
        if err.key == "file":
            raise
        return err.message
    except Exception as err:
        return f'The replacement chapter "{file_name}" could not be checked: {err}'
    live.pending_chapters[chapter_key] = (next_rev, data)
    return None


def stage_chapter_restore(world, chapter_key: str, target_rev: int) -> str | None:
    if world.reacting:
        return "A chapter cannot be restored while a reaction is running."
    if world.hold is not None:
        return "A chapter cannot be restored while a transaction is held."
    live = state_for(world)
    if chapter_key in live.pending_chapters or chapter_key in live.pending_chapter_restores:
        return f'A change to the "{chapter_key}" chapter is already waiting for the end of this turn.'
    cslot = live.chapters.get(chapter_key)
    if cslot is None or target_rev not in cslot.revisions:
        return f'Revision {target_rev} does not exist for the "{chapter_key}" chapter.'
    if target_rev == cslot.active_rev:
        return None
    cur_data = cslot.revisions[cslot.active_rev]
    want_data = cslot.revisions[target_rev]
    for kname, cur_fields in cur_data.kind_shapes.items():
        want_fields = want_data.kind_shapes.get(kname, frozenset())
        dropped = sorted(cur_fields - want_fields)
        if dropped:
            names = ", ".join(f'"{f}"' for f in dropped)
            return (
                f'Restoring the "{chapter_key}" chapter to revision {target_rev} would drop {names} '
                f'from {kname} and lose existing values.'
            )
    try:
        _upgrade_fit.check_running_program(world, chapter_key, want_data)
    except EnglishError as err:
        return err.message
    live.pending_chapter_restores[chapter_key] = target_rev
    return None


def _carry_history(world, old_rules, new_rules):
    """What the old rules about the past remember goes on to the same rules of the new revision."""
    new_ids = {rule.text: id(rule) for rule in new_rules if hasattr(rule, "remember")}
    carried = {id(rule): new_ids[rule.text] for rule in old_rules if rule.text in new_ids}
    world.past.update({(carried[rule_id], serial): past for (rule_id, serial), past in world.past.items()
                       if rule_id in carried})
    world.keeps_history = world.keeps_history or bool(new_ids)


def _apply_chapter_data(world, cslot: ChapterSlot, data: ChapterRevisionData):
    old_data = cslot.revisions[cslot.active_rev]
    old_unit = cslot.unit
    if cslot.active_rev == 1 and not old_data.reactions and not old_data.keepers and not old_data.rules_by_kind:
        old_data.reactions = tuple(
            r for r in world.reactions if getattr(getattr(r, "line", None), "unit", None) is old_unit
        )
        old_data.keepers = tuple(
            (ln, kp) for ln, kp in world.keepers if getattr(ln, "unit", None) is old_unit
        )
        old_data.rules_by_kind = {
            kname: tuple(world.rules.get(kname, ())) for kname in old_data.kind_shapes
        }
        old_data.unique_rules = tuple(
            u for u in world.unique_rules if u[0] in old_data.kind_shapes
        )
    if old_data.values is None:
        old_data.values = _upgrade_fit.values_in_use(old_data.program.compiler, old_unit, world)
    if data.values is not None:
        _upgrade_fit.carry_on(world, data.values)
    old_rx_ids = {id(r) for r in old_data.reactions}
    old_kp_ids = {id(k) for _, k in old_data.keepers}

    for kname, field_map in data.added_fields.items():
        things = [t for t in world.things.get(kname, ()) if not t.removed]
        for fname, (ftype, default_val, is_priv, is_perm) in field_map.items():
            for thing in things:
                if fname not in thing.fields:
                    thing.fields[fname] = default_val
            if world.revision_compiler is not None and kname in world.revision_compiler.kinds:
                slot = _init_shape_slot(world, kname, world.revision_compiler)
                slot.active_fields.add(fname)
                slot.field_types[fname] = ftype
                if is_priv:
                    slot.private_fields.add(fname)
                if is_perm:
                    slot.permanent_fields.add(fname)
                slot.defaults[fname] = lambda _w, _f, dv=default_val: dv

    for kname, rules in data.rules_by_kind.items():
        _carry_history(world, world.rules.get(kname, ()), rules)
        world.rules[kname] = list(rules)
    chapter_kinds = set(data.kind_shapes)
    world.unique_rules = [u for u in world.unique_rules if u[0] not in chapter_kinds] + list(data.unique_rules)
    world.indexes = {}
    world.unique_index = {}
    for rk, rp, rtext, _vtype in world.unique_rules:
        if rk in chapter_kinds:
            seen = {}
            for thing in world.things.get(rk, ()):
                if thing.removed:
                    continue
                val = thing.fields.get(rp)
                if val is None:
                    continue
                vkey = world._key(val)
                if vkey in seen:
                    raise EnglishError(
                        f'That would break a rule: "{rtext}"',
                        stage="run", recoverable=True,
                        hint="Two existing things would share a unique value under the replacement chapter.",
                        teach="rule_broken",
                    )
                seen[vkey] = thing
            world.unique_index[(rk, rp)] = seen

    new_reactions = [
        r for r in world.reactions
        if id(r) not in old_rx_ids and getattr(getattr(r, "line", None), "unit", None) is not old_unit
    ]
    new_reactions.extend(data.reactions)
    world.reactions[:] = new_reactions

    new_keepers = [
        (ln, kp) for ln, kp in world.keepers
        if id(kp) not in old_kp_ids and getattr(ln, "unit", None) is not old_unit
    ]
    new_keepers.extend(data.keepers)
    world.keepers[:] = new_keepers

    for kname in chapter_kinds:
        for thing in world.things.get(kname, ()):
            if thing.removed:
                continue
            for rule in world.rules_for(thing.kind):
                if not rule.fn(world, thing):
                    raise EnglishError(
                        f'That would break a rule: "{rule.text}"',
                        stage="run", recoverable=True,
                        hint="None of the chapter's verbs, reactions, or shapes were switched because an existing thing broke a rule.",
                        teach="rule_broken",
                    )
            world.remember(thing)

    cslot.revisions[data.rev_id] = data
    cslot.active_rev = data.rev_id
    world.changed = True


def commit_pending(world):
    """Atomically apply all staged shape and chapter upgrades at the end of a turn."""
    live = getattr(world, "live_upgrades", None)
    if live is None or not has_pending(world):
        return
    restore_data, _ = world._snapshot(world.globals)
    restore_live = snapshot_live_state(world)
    pending_shapes = list(live.pending_shapes.items())
    pending_shape_restores = list(live.pending_shape_restores.items())
    pending_chapters = list(live.pending_chapters.items())
    pending_chapter_restores = list(live.pending_chapter_restores.items())
    live.pending_shapes.clear()
    live.pending_shape_restores.clear()
    live.pending_chapters.clear()
    live.pending_chapter_restores.clear()
    try:
        for kind_name, (next_rev, spec) in pending_shapes:
            slot = _init_shape_slot(world, kind_name, world.revision_compiler)
            _apply_shape_spec(world, slot, next_rev, spec)
        for kind_name, target_rev in pending_shape_restores:
            slot = live.shapes[kind_name]
            _apply_shape_restore(world, slot, target_rev)
        for chapter_key, (_next_rev, data) in pending_chapters:
            cslot = live.chapters[chapter_key]
            _apply_chapter_data(world, cslot, data)
        for chapter_key, target_rev in pending_chapter_restores:
            cslot = live.chapters[chapter_key]
            _apply_chapter_data(world, cslot, cslot.revisions[target_rev])
    except BaseException:
        restore_data()
        restore_live()
        live = state_for(world)
        live.pending_shapes.clear()
        live.pending_shape_restores.clear()
        live.pending_chapters.clear()
        live.pending_chapter_restores.clear()
        raise


def _active_chapter_data(world, unit) -> ChapterRevisionData | None:
    live = getattr(world, "live_upgrades", None)
    if live is None or not live.chapters:
        return None
    for ckey, cslot in live.chapters.items():
        if cslot.unit is unit:
            strand = world.strands.current if world.strands is not None else None
            if strand is not None:
                rev = strand.revision_pins.setdefault(("chapter", ckey), cslot.active_rev)
            elif ("chapter", ckey) in live.turn_pins:
                rev = live.turn_pins[("chapter", ckey)]
            else:
                rev = cslot.active_rev
            return cslot.revisions.get(rev)
    return None


def _replacement_steps(world, owner, frame):
    """The upgraded sentences of a chapter's verb or worked-out value, or None when it has not been upgraded."""
    data = _active_chapter_data(world, owner.unit)
    if data is None or data.rev_id == 1:
        return None
    if hasattr(owner, "verb"):
        target = data.procs.get((owner.verb, tuple(p.prep or "" for p in owner.params)))
    else:
        target = data.workouts.get(owner.name)
    if target is None or target.body is None:
        return None
    given = [frame.vars.get(param.name) for param in owner.params]
    for param, value in zip(target.params, given):
        frame.vars[param.name] = value
    return target.body


def steps_in_use(world, owner, frame):
    if world.live_upgrades is None:
        return owner.body
    steps = _replacement_steps(world, owner, frame)
    return owner.body if steps is None else steps


def dispatch_chapter_proc(world, proc, frame):
    steps = _replacement_steps(world, proc, frame)
    if steps is None:
        return None, False
    from .compiler import _Answer, _StopVerb
    try:
        for step in steps:
            world.consume_revision_step()
            step(frame)
    except _Answer as ans:
        return ans.value, True
    except _StopVerb:
        return None, True
    return None, True


def dispatch_chapter_workout(world, workout, frame):
    steps = _replacement_steps(world, workout, frame)
    if steps is None:
        return None, False
    from .compiler import _Answer
    try:
        for step in steps:
            world.consume_revision_step()
            step(frame)
    except _Answer as ans:
        return ans.value, True
    return None, False


def validate_compiled_program(compiler):
    """Prove all rewritable reactions and keepers and verify reactive cycle freedom."""
    rx_specs = getattr(compiler, "_live_reactions", {})
    kp_specs = getattr(compiler, "_live_keepers", {})
    if rx_specs or kp_specs:
        _check_reactive_cycles(compiler)
    for spec in rx_specs.values():
        if spec.initial_revision is None:
            impl, prelude = _reaction_contract_and_verify(compiler, spec, spec.body_source, spec.line)
            spec.initial_revision = impl
            spec.prelude = prelude
    for spec in kp_specs.values():
        if spec.initial_revision is None:
            impl, prelude, _body = _keeper_contract_and_verify(compiler, spec, spec.formula_text, spec.line)
            spec.initial_revision = impl
            spec.prelude = prelude


def verify_candidate_for_live_target(compiler, candidate) -> bool:
    """Verify a candidate targeting a rewritable reaction or keeper. Returns True if handled."""
    rx_specs = getattr(compiler, "_live_reactions", {})
    if candidate.target in rx_specs:
        spec = rx_specs[candidate.target]
        _reaction_contract_and_verify(compiler, spec, candidate.source, candidate.line)
        return True
    kp_specs = getattr(compiler, "_live_keepers", {})
    if candidate.target in kp_specs:
        spec = kp_specs[candidate.target]
        _keeper_contract_and_verify(compiler, spec, candidate.source, candidate.line)
        return True
    return False


def prepare_compiled_program(world, compiler):
    """Register initial revision slots for reactions, keepers, shapes, and replaceable chapters on world."""
    from ._revision import _runner_for, bind_revision_slot, register_verified_revision

    rx_specs = getattr(compiler, "_live_reactions", {})
    kp_specs = getattr(compiler, "_live_keepers", {})
    shape_kinds = getattr(compiler, "_live_shape_kinds", set())
    rep_chapters = getattr(compiler, "_replaceable_chapters", {})

    if not (rx_specs or kp_specs or shape_kinds or rep_chapters):
        return

    live = state_for(world)
    world.revision_compiler = compiler

    for spec in rx_specs.values():
        slot = VerbSlot(spec.slot_id, spec.contract, {}, 1)
        invoke = _runner_for(spec.contract, spec.initial_revision, spec.prelude)
        slot.revisions[1] = {
            "implementation": spec.initial_revision,
            "invoke": invoke,
            "type_prelude": spec.prelude,
        }
        world.revisions[spec.slot_id] = slot
        live.reaction_specs[spec.slot_id] = spec
        if not register_verified_revision(slot, 1, spec.initial_revision, invoke, type_prelude=spec.prelude):
            raise EnglishError(f'Could not certify reaction "{spec.name}".', spec.line, stage="run", teach="promise_broken")
        if not bind_revision_slot(world, slot):
            raise EnglishError(f'Could not bind reaction "{spec.name}" to the world.', spec.line, stage="run", teach="promise_broken")

    for spec in kp_specs.values():
        slot = VerbSlot(spec.slot_id, spec.contract, {}, 1)
        invoke = _runner_for(spec.contract, spec.initial_revision, spec.prelude)
        slot.revisions[1] = {
            "implementation": spec.initial_revision,
            "invoke": invoke,
            "type_prelude": spec.prelude,
        }
        world.revisions[spec.slot_id] = slot
        live.keeper_specs[spec.slot_id] = spec
        if not register_verified_revision(slot, 1, spec.initial_revision, invoke, type_prelude=spec.prelude):
            raise EnglishError(f'Could not certify keeper "{spec.name}".', spec.line, stage="run", teach="promise_broken")
        if not bind_revision_slot(world, slot):
            raise EnglishError(f'Could not bind keeper "{spec.name}" to the world.', spec.line, stage="run", teach="promise_broken")

    for kind_name in shape_kinds:
        _init_shape_slot(world, kind_name, compiler)

    for chapter_key, unit in rep_chapters.items():
        source = getattr(unit, "source", "")
        folder = str(Path(unit.path).parent) if getattr(unit, "path", None) else getattr(compiler, "folder", None)
        procs = {}
        for vname, proc in compiler.procs.every():
            for sh in (getattr(proc, "shapes", ()) or (proc,)):
                if sh.unit is unit:
                    procs[(vname, tuple(p.prep or "" for p in sh.params))] = sh
        workouts = {wname: w for wname, w in compiler.workouts.every() if w.unit is unit}
        kind_shapes = {
            kname: frozenset(K.fields)
            for kname, K in compiler.kinds.items()
            if K.unit is unit
        }
        rev1 = ChapterRevisionData(
            rev_id=1,
            source=source,
            folder=folder,
            program=type("_Prog", (), {"compiler": compiler})(),
            procs=procs,
            workouts=workouts,
            reactions=(),
            keepers=(),
            rules_by_kind={},
            unique_rules=(),
            kind_shapes=kind_shapes,
            added_fields={},
        )
        live.chapters[chapter_key] = ChapterSlot(
            chapter_key=chapter_key,
            active_rev=1,
            revisions={1: rev1},
            unit=unit,
            folder=folder,
        )
