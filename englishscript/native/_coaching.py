"""Says how each loop of a program runs, what slows it, and what the writer could change."""
from __future__ import annotations

from dataclasses import dataclass, fields as dc_fields, is_dataclass
from fractions import Fraction


@dataclass(frozen=True)
class LoopSummary:
    """How one loop runs, and why."""
    line: int
    sentence: str
    execution: str
    notes: tuple[str, ...]
    suggestions: tuple[str, ...]


def _kinds_related(compiler, left, right):
    return left == right or compiler.is_subkind(left, right) or compiler.is_subkind(right, left)


def _walk_syms(node, visitor, seen=None):
    if seen is None:
        seen = set()
    if node is None or isinstance(node, (str, bytes, int, float, bool, Fraction)):
        return
    ident = id(node)
    if ident in seen:
        return
    seen.add(ident)
    visitor(node)
    if isinstance(node, (tuple, list, set, frozenset)):
        for item in node:
            _walk_syms(item, visitor, seen)
        return
    if is_dataclass(node):
        for field in dc_fields(node):
            _walk_syms(getattr(node, field.name), visitor, seen)


def _native_loop_info(module, line_number):
    if module is None:
        return None
    from .report import _control_flow_loop_headers

    for fn in module.functions:
        for block in fn.blocks:
            for ins in block.instructions:
                if ins.opcode == "parallel_sum" and ins.span.line == line_number:
                    workers = ins.operands[3].value if len(ins.operands) >= 4 else None
                    return ("parallel_sum", workers)
        for header in _control_flow_loop_headers(fn):
            if header.terminator.span.line == line_number:
                return ("scalar_loop", None)
    return None


def _reaction_body_syms(compiler, rx_line):
    for shared, body_syms, line in getattr(compiler, "reactions_sym", ()):
        if line is rx_line:
            return shared, body_syms
    return None, ()


def _reaction_reads_subject(shared_slot, body_syms):
    from ..prover import SVar

    if shared_slot is None:
        return False
    found = [False]

    def visit(node):
        if isinstance(node, SVar) and node.slot == shared_slot:
            found[0] = True

    _walk_syms(body_syms, visit)
    return found[0]


def _effect_place(key):
    if key[0] == "var":
        return ("var", getattr(key[1], "slot", id(key[1])))
    if key[0] in ("field", "mark"):
        return (key[0], key[1], key[2])
    return key


def _loop_read_places(loop):
    from ..prover import SField, SVar

    places = {_effect_place(key) for key, _ in loop["effects"].reads}

    def visit(node):
        if isinstance(node, SVar):
            places.add(("var", node.slot))
        elif isinstance(node, SField) and isinstance(node.target, SVar) and isinstance(node.target.type_, str):
            places.add(("field", node.target.type_.rstrip("?"), node.prop))

    for step in loop["body"]:
        _walk_syms(getattr(step, "sym", None), visit)
    return places


def _settled_preserves_meaning(compiler, loop, rx_eff, shared_slot, body_syms):
    from ..prover import SOpaque

    if (rx_eff.direct_effects or rx_eff.direct_waits is not None
            or rx_eff.direct_asks_user is not None or rx_eff.direct_ends is not None
            or getattr(rx_eff, "debounced", False)):
        return False, "it says, asks, waits or ends something for each item"
    if not body_syms or any(st is None or isinstance(st, SOpaque) for st in body_syms):
        return False, "I can't tell that running it once would give the same result"
    if _reaction_reads_subject(shared_slot, body_syms):
        return False, "it needs to know which item changed"
    rx_write_places = set()
    for key, way, _ in rx_eff.changes:
        if way == "add":
            return False, "it adds something for each item, so running it once would change the result"
        rx_write_places.add(_effect_place(key))
    rx_read_places = {_effect_place(key) for key, _ in rx_eff.reads}
    if rx_write_places & rx_read_places:
        return False, "it builds on its own last result, so running it once would change the result"
    if rx_write_places & _loop_read_places(loop):
        return False, "the loop reads something it changes, so running it later would change the result"
    return True, None


def _triggered_reactions(compiler, loop_effects):
    mutated_kinds = {key[1] for key, _, _ in loop_effects.changes if key[0] in ("field", "mark")}
    mutated_fields = {(key[1], key[2]) for key, _, _ in loop_effects.changes if key[0] == "field"}
    touches_global = any(
        key[0] in ("var", "things", "file", "library", "beliefs") for key, _, _ in loop_effects.changes
    )
    nonlocal_ids = {id(e) for e in getattr(compiler, "nonlocal_reactions", ())}
    found = []
    seen = set()
    for reacting, rx_eff, adjs in getattr(compiler, "reaction_integrity_records", ()):
        if id(rx_eff) in seen:
            continue
        triggers = (touches_global and id(rx_eff) in nonlocal_ids) or any(
            _kinds_related(compiler, reacting, kind) for kind in mutated_kinds
        )
        if not triggers:
            continue
        field_match = False
        for adj in adjs:
            deps = getattr(adj, "field_deps", frozenset())
            if not deps or any(
                dep_field == m_field and _kinds_related(compiler, dep_kind, m_kind)
                for dep_kind, dep_field in deps
                for m_kind, m_field in mutated_fields
            ):
                field_match = True
                break
        if not field_match and not (touches_global and id(rx_eff) in nonlocal_ids):
            continue
        seen.add(id(rx_eff))
        rx_line = getattr(rx_eff, "line", None)
        shared_slot, body_syms = _reaction_body_syms(compiler, rx_line)
        found.append((rx_line, rx_eff, adjs, shared_slot, body_syms))
    return found


def _affected_keeps(compiler, loop_effects):
    mutated_fields = {(key[1], key[2]) for key, _, _ in loop_effects.changes if key[0] == "field"}
    if not mutated_fields:
        return []
    found = []
    seen = set()
    for keep_eff in getattr(compiler, "keeper_effects", ()):
        kline = getattr(keep_eff, "line", None)
        if kline is None or id(kline) in seen:
            continue
        deps = getattr(keep_eff, "field_deps", frozenset())
        if any(
            dep_field == m_field and _kinds_related(compiler, dep_kind, m_kind)
            for dep_kind, dep_field in deps
            for m_kind, m_field in mutated_fields
        ):
            seen.add(id(kline))
            found.append((kline, keep_eff))
    return found


def _refinement_is_nonzero(compiler, type_name):
    cur = type_name.rstrip("?") if isinstance(type_name, str) else None
    while cur in compiler.refinements:
        ref = compiler.refinements[cur]
        if ref.bounds is not None:
            lower, low_inc, upper, high_inc = ref.bounds
            if lower is not None and (lower > 0 or (lower == 0 and not low_inc)):
                return True
            if upper is not None and (upper < 0 or (upper == 0 and not high_inc)):
                return True
        cur = ref.parent
    return False


def _probe_proc_failures(compiler, proc):
    from ..prover import Verifier

    if proc is None:
        return None
    verifier = Verifier(compiler)
    saved = getattr(proc, "never_fails_line", None)
    proc.never_fails_line = proc.line
    try:
        verifier.verify_procedure(proc)
    finally:
        proc.never_fails_line = saved
    return list(verifier.results)


def _expr_label(sym):
    from ..prover import SField, SVar

    if isinstance(sym, SVar):
        return sym.name
    if isinstance(sym, SField):
        owner = _expr_label(sym.target)
        return f"{owner}'s {sym.prop}" if owner else sym.prop
    return None


def _loop_check_diagnostics(compiler, loop, proc_results):
    from .._positions import SItemAt
    from ..prover import SBin, SConst, SField, SRefinementCheck, SVar

    notes = []
    suggestions = []
    ref_checks = []
    divisions = []
    index_reads = []

    def visit(node):
        if isinstance(node, SRefinementCheck):
            ref_checks.append(node)
        elif isinstance(node, SBin) and node.op in ("/", "%"):
            divisions.append(node)
        elif isinstance(node, SItemAt):
            index_reads.append(node)

    for step in loop["body"]:
        _walk_syms(getattr(step, "sym", None), visit)

    proc = loop["proc"]
    param_names = {p.name for p in getattr(proc, "params", ())} if proc is not None else set()
    fail_messages = [r.message for r in (proc_results or ()) if r.status == "fails"]
    all_proved_safe = bool(proc_results) and all(r.status == "holds" for r in proc_results)

    for check in ref_checks:
        rule = check.rule_text
        notes.append(f'It checks "{check.expr_text}" on line {check.line.number} every time ({rule}).')
        ref = compiler.refinements.get(check.ref_name)
        if ref is None or ref.bounds is None:
            continue
        if isinstance(check.val_sym, SVar) and check.val_sym.name in param_names:
            suggestions.append(f'Declare "{check.val_sym.name}" as ({check.ref_name}), so it is checked once before the loop.')
        elif isinstance(check.val_sym, SField):
            suggestions.append(f'Declare the property "{check.val_sym.prop}" as ({check.ref_name}), so the loop need not check it.')

    may_divide_by_zero = any("divide by zero" in message.casefold() for message in fail_messages)
    for div in divisions:
        divisor = div.right
        if isinstance(divisor, SConst) and divisor.value != 0:
            continue
        label = _expr_label(divisor) or "a worked-out value"
        if _refinement_is_nonzero(compiler, getattr(divisor, "type_", None)) or all_proved_safe:
            notes.append(f'It divides by "{label}", which is proved never to be zero.')
            continue
        notes.append(f'It divides by "{label}", which {"can" if may_divide_by_zero else "might"} be zero.')
        if isinstance(divisor, SVar) and divisor.name in param_names:
            suggestions.append(f'Write "This verb works only when the {divisor.name} is at least 1." in the verb and '
                               f'"Each time round, the {divisor.name} is at least 1." in the loop, if that is always true.')
        elif isinstance(divisor, SField) and isinstance(divisor.target, SVar):
            kind = compiler.kinds.get(divisor.target.type_.rstrip("?")) if isinstance(divisor.target.type_, str) else None
            if kind is not None:
                suggestions.append(f'Write "A {kind.word}\'s {divisor.prop} is always at least 1." and, in the loop, '
                                   f'"Each time round, the {kind.word}\'s {divisor.prop} is at least 1.", if that is always true.')

    if index_reads:
        notes.append("It checks that each numbered position is inside its list.")

    return list(dict.fromkeys(notes)), list(dict.fromkeys(suggestions))


def _at_the_same_time(compiler, loop):
    kind = compiler.kinds.get(loop["item_type"])
    limit = loop["concurrency_limit"]
    how = "It takes the items together, "
    how += "all at once" if limit is None else f"up to {limit} at a time" if isinstance(limit, int) else "a limited number at a time"
    how += ". They take turns while others wait, on one processor."
    notes, suggestions = [], []
    if kind is not None and loop["source_kind"] == "list":
        notes.append(f"It first checks the list for repeats, and goes in order if a {kind.word} is in it twice.")
        suggestions.append(f'Write "For each {kind.word} at the same time:" if you mean every {kind.word}. '
                           "Then there is nothing to check.")
    return how, notes, suggestions


def _how_it_runs(compiler, loop, native):
    if native is not None and native[0] == "parallel_sum":
        return f"It is compiled to machine code that shares the work between {native[1]} workers.", [], []
    if native is not None:
        return "It is compiled to machine code that goes round once at a time.", [], []
    if loop["together"]:
        return _at_the_same_time(compiler, loop)
    if loop["kind"] == "for_each":
        return "It goes through the items one at a time, in order.", [], []
    return "It goes round one time after another.", [], []


def analyze_loops(program, module=None):
    """How each loop of a compiled program runs, from what the compiler, the prover and a native build found."""
    compiler = program.compiler
    failures = {}
    summaries = []
    for loop in compiler.perf_loops:
        line, proc = loop["line"], loop["proc"]
        how, notes, suggestions = _how_it_runs(compiler, loop, _native_loop_info(module, line.number))
        for rx_line, rx_eff, _, shared_slot, body_syms in _triggered_reactions(compiler, loop["effects"]):
            reaction = f'"{rx_line.text.strip().rstrip(":")}" (line {rx_line.number})'
            notes.append(f"{reaction} runs again after each item it applies to.")
            movable, why_not = _settled_preserves_meaning(compiler, loop, rx_eff, shared_slot, body_syms)
            if movable:
                suggestions.append(f'Change {reaction} to "Whenever everything has settled:", so it runs once after the loop.')
            else:
                notes.append(f"That reaction has to stay as it is, because {why_not}.")
        for keep_line, _ in _affected_keeps(compiler, loop["effects"]):
            notes.append(f'"{keep_line.text.strip()}" (line {keep_line.number}) is worked out once, after the loop.')
        if proc is not None and id(proc) not in failures:
            failures[id(proc)] = _probe_proc_failures(compiler, proc)
        checks, fixes = _loop_check_diagnostics(compiler, loop, failures.get(id(proc)))
        summaries.append(LoopSummary(line.number, line.text.strip(), how, tuple(notes + checks), tuple(suggestions + fixes)))
    return tuple(sorted(summaries, key=lambda item: item.line))


def render_loops(program, module=None):
    summaries = analyze_loops(program, module)
    if not summaries:
        return ["The program has no loops."]
    lines = ["How the loops run"]
    for item in summaries:
        lines += ["", f"Line {item.line}: {item.sentence}", f"  {item.execution}"]
        lines += [f"  {note}" for note in item.notes]
        lines += [f"  Try this: {suggestion}" for suggestion in item.suggestions]
    return lines


def render_loop_report(program):
    return "\n".join([
        *render_loops(program), "",
        "The program was read, not run, so this report has no timings. It doesn't cover how lists are laid out in "
        "memory. For machine code, use: python -m englishscript native FILE --report-perf",
    ])
