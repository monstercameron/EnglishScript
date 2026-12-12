from __future__ import annotations

from collections import defaultdict
from decimal import Decimal
from fractions import Fraction
from html import escape
import hashlib
import hmac
import json
from pathlib import Path

from .runtime import fmt


def _normal(value):
    return " ".join(str(value).replace("_", " ").replace("-", " ").split()).casefold()


def _proc_for(program, name):
    compiler = program.compiler
    wanted = _normal(name)
    for key, proc in compiler.procs.items():
        heading = _normal(_line_text(proc.line).strip().rstrip(":"))
        if heading.startswith("to "):
            heading = heading[3:]
        if _normal(key) == wanted or _normal(proc.verb) == wanted or heading == wanted:
            return proc
    raise ValueError(f'No visible compiled verb named "{name}".')


def _line_text(line):
    source_map = getattr(line, "source_map", None)
    if source_map is not None:
        original_at = getattr(line, "original_at", None)
        if original_at is not None:
            try:
                origin = original_at(0, len(getattr(line, "text", "")))
            except (IndexError, TypeError, ValueError):
                origin = None
            if origin is not None:
                original = source_map.line_text(origin.line)
                if original is not None:
                    return original
            return getattr(line, "raw", None) or getattr(line, "text", "")
    return getattr(line, "raw", None) or getattr(line, "text", "")


def _source_position(line):
    original_at = getattr(line, "original_at", None)
    if getattr(line, "source_map", None) is not None and original_at is not None:
        try:
            origin = original_at(0, len(getattr(line, "text", "")))
        except (IndexError, TypeError, ValueError):
            origin = None
        if origin is not None:
            return origin.line, _line_text(line)
        return -abs(getattr(line, "number", 0)), _line_text(line)
    mapped = getattr(line, "physical_at", None)
    if mapped is not None:
        try:
            number, text, _, _ = mapped(0, 1)
            return number, text
        except (IndexError, TypeError, ValueError):
            pass
    return getattr(line, "number", 0), _line_text(line)


def _lines_for(proc):
    found = {}

    def add(line):
        if line is None:
            return
        unit = getattr(line, "unit", None)
        number, _ = _source_position(line)
        key = (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>",
               number)
        found.setdefault(key, line)
        for child in getattr(line, "children", ()) or ():
            add(child)

    for line in (proc.line, proc.pre_line, proc.fail_line, proc.post_line, proc.changes_line,
                 proc.never_fails_line, proc.no_external_line):
        add(line)
    for step in proc.body or ():
        add(getattr(step, "line", None))
    return found


def _visible_from_entry(compiler, proc):
    unit = getattr(proc, "unit", None)
    main = compiler.main
    if unit is None or unit is main:
        return True
    return unit in main.uses and unit.shares_name(proc.verb)


def _intent_for(compiler, proc):
    if not _visible_from_entry(compiler, proc):
        return None
    for key, candidate in compiler.procs.items():
        if candidate is not proc:
            continue
        intent = compiler.intents.get(key)
        if intent is None or intent.target != key:
            continue
        unit = getattr(intent.line, "unit", None)
        main = compiler.main
        if unit is main or (unit in main.uses and unit.shares_name(proc.verb)):
            return intent
    return None


def _proof_evidence(compiler, proc, items, source_status):
    if source_status != "current":
        return ()
    try:
        from .compiler import _collect_owner_line_map
        from .prover import ProofResult
        owner_by_line = _collect_owner_line_map(compiler)
        shapes = getattr(proc, "shapes", None) or (proc,)
        owners = {f"proc:{id(shape)}" for shape in shapes}
        source_lines = {id(line) for _, line in items}
        results = getattr(compiler, "proof_results", None)
        if not isinstance(results, (tuple, list)):
            return ()
        evidence = []
        seen = set()
        for result in results:
            if type(result) is not ProofResult or result.status not in ("holds", "fails", "unknown"):
                continue
            line = result.line
            if line is None or id(line) not in source_lines:
                continue
            if owner_by_line.get(id(line)) not in owners:
                continue
            status = result.status
            if status == "holds" and "never reached" in result.message:
                status = "never reached"
            elif status == "holds" and (result.assumptions or result.declassifications):
                status = "holds under stated assumptions or permissions"
            key = (id(line), status)
            if key not in seen:
                seen.add(key)
                evidence.append((status, line))
        return tuple(sorted(evidence, key=lambda item: (getattr(item[1], "number", 0), item[0])))
    except (AttributeError, KeyError, TypeError, ValueError):
        return ()


def _related_procs(compiler, root):
    outgoing = defaultdict(list)
    for caller, callee, _, _ in getattr(compiler, "call_edges", ()):
        outgoing[id(caller)].append(callee)
    related = []
    seen = {id(root)}
    pending = [root]
    while pending:
        caller = pending.pop(0)
        for shape in [caller, *getattr(caller, "shapes", ())]:
            for callee in outgoing.get(id(shape), ()):
                if id(callee) in seen:
                    continue
                seen.add(id(callee))
                if getattr(getattr(callee, "unit", None), "kind", None) == "library":
                    continue
                if _visible_from_entry(compiler, callee):
                    related.append(callee)
                    pending.append(callee)
    return related


def _source_lines(proc, related=()):
    found = _lines_for(proc)
    for other in related:
        found.update(_lines_for(other))
    return sorted(found.items(), key=lambda item: (item[0][0].casefold(), item[0][1]))


def _source_status(items):
    sources = {}
    checked = False
    unavailable = False
    for (file_name, number), line in items:
        unit = getattr(line, "unit", None)
        path = getattr(unit, "path", None)
        if not path:
            unavailable = True
            continue
        try:
            current = sources.get(str(path))
            if current is None:
                current = Path(path).read_text(encoding="utf-8").splitlines()
                sources[str(path)] = current
        except (OSError, UnicodeError):
            unavailable = True
            continue
        checked = True
        mapped_number, expected = _source_position(line)
        expected = expected.rstrip("\r\n")
        if mapped_number < 0:
            unavailable = True
            continue
        if mapped_number < 1 or mapped_number > len(current) or current[mapped_number - 1] != expected:
            return "stale"
    return "current" if checked and not unavailable else "unavailable"


def _location(line, file_name, number):
    number, _ = _source_position(line)
    if number < 0:
        return f"{file_name}:generated line {abs(number)} (source unmapped)"
    return f"{file_name}:{number}"


def _effects(proc):
    effects = getattr(proc, "actual_effects", None) or getattr(proc, "direct_effects", None) or {}
    if isinstance(effects, dict):
        values = sorted(str(key) for key, value in effects.items() if value)
    else:
        values = sorted(str(value) for value in effects)
    return values


def _effect_lines(proc):
    effects = getattr(proc, "actual_effects", None) or getattr(proc, "direct_effects", None) or {}
    found = []

    def collect(value, output):
        if hasattr(value, "number") and hasattr(value, "text"):
            output.append(value)
        elif isinstance(value, (tuple, list)):
            for item in value:
                collect(item, output)

    if isinstance(effects, dict):
        for category, value in sorted(effects.items(), key=lambda item: str(item[0])):
            lines = []
            collect(value, lines)
            found.extend((str(category), line) for line in lines)
    return found


def _sym_nodes(value, seen=None):
    if seen is None:
        seen = set()
    if value is None or id(value) in seen or isinstance(value, (str, int, float, bool, bytes)):
        return
    seen.add(id(value))
    if hasattr(value, "number") and hasattr(value, "text"):
        return
    if type(value).__name__.startswith("S"):
        yield value
    if isinstance(value, (tuple, list)):
        for item in value:
            yield from _sym_nodes(item, seen)
    elif hasattr(value, "__dict__"):
        for item in vars(value).values():
            yield from _sym_nodes(item, seen)


def _operation_lines(proc):
    records = {(category, id(line)): (category, line) for category, line in _effect_lines(proc)}
    categories = {"SJudge": "judge", "SAsk": None}
    for step in proc.body or ():
        for node in _sym_nodes(getattr(step, "sym", None)):
            name = type(node).__name__
            category = categories.get(name)
            if name == "SAsk":
                category = getattr(node, "source", "ask")
            line = getattr(node, "line", None)
            if category and line is not None:
                records.setdefault((category, id(line)), (category, line))
    return sorted(records.values(), key=lambda item: (getattr(item[1], "number", 0), item[0]))


def _boundary_decisions(proc):
    output = []
    for step in proc.body or ():
        tree = getattr(step, "sym", None)
        if type(tree).__name__ != "SIf" or len(getattr(tree, "branches", ())) != 1:
            continue
        condition, branch = tree.branches[0]
        if type(condition).__name__ != "SCmp" or condition.op not in (">", ">=", "<", "<=", "==", "!="):
            continue
        if type(condition.right).__name__ != "SConst" or type(condition.left).__name__ not in ("SVar", "SField"):
            continue
        value = condition.right.value
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal, Fraction)):
            continue
        label = fmt(value, getattr(condition.right, "type_", ""))
        exact_true = {
            ">": False, ">=": True, "<": False, "<=": True, "==": True, "!=": False,
        }[condition.op]
        above_true = condition.op in (">", ">=", "!=")
        below_true = condition.op in ("<", "<=", "!=")
        actions = [node.line for node in branch if type(node).__name__ != "SReturn" and getattr(node, "line", None)]
        stop_lines = [node.line for node in branch if type(node).__name__ == "SReturn"
                      and getattr(node, "is_stop", False) and getattr(node, "line", None)]
        line = getattr(tree, "line", None)
        later = []
        for category, effect_line in _operation_lines(proc):
            if line is not None and getattr(effect_line, "number", 0) > line.number:
                later.append((category, effect_line))
        output.append({"line": line, "label": label, "exact_true": exact_true, "above_true": above_true,
                       "below_true": below_true,
                       "actions": actions, "stop_lines": stop_lines, "stops": bool(stop_lines),
                       "continues": not getattr(tree, "else_steps", ()),
                       "later": sorted(later, key=lambda item: getattr(item[1], "number", 0))})
    return output


def _revision_status(compiler, items):
    status = _source_status(items)
    if status != "current":
        return status
    for unit in (compiler.main, *compiler.chapters.values()):
        if unit.kind == "library":
            continue
        if not unit.path or not isinstance(getattr(unit, "source", None), str):
            return "unavailable"
        try:
            text = Path(unit.path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            return "unavailable"
        if text != unit.source.replace("\r\n", "\n").replace("\r", "\n"):
            return "stale"
    return "current"


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _digest(value):
    return hashlib.sha256(_canonical_json(value).encode("utf-8")).hexdigest()


def _current_source_digest(compiler):
    sources = []
    for unit in (compiler.main, *compiler.chapters.values()):
        if unit.kind == "library":
            continue
        if not unit.path:
            return None
        try:
            source = Path(unit.path).read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError):
            return None
        if not isinstance(getattr(unit, "source", None), str):
            return None
        source = source.replace("\r\n", "\n").replace("\r", "\n")
        compiled_source = unit.source.replace("\r\n", "\n").replace("\r", "\n")
        if source != compiled_source:
            return None
        label = getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>"
        sources.append((str(label), source))
    return _digest(sorted(sources))


def _evidence_digest(proc, proof_evidence, declared_examples, scenario_evidence):
    def line_identity(line):
        unit = getattr(line, "unit", None)
        number, text = _source_position(line)
        return (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>",
                number, text.rstrip("\r\n"))

    evidence = {
        "decision": proc.verb,
        "proofs": [(status, line_identity(line)) for status, line in proof_evidence],
        "examples": [(line_identity(line), list(outcomes)) for line, outcomes in declared_examples],
        "scenarios": None if scenario_evidence is None else [
            (title, line_identity(line), list(outcomes)) for title, line, outcomes in scenario_evidence
        ],
    }
    return _digest(evidence)


def _review_payload(review):
    return {key: review[key] for key in
            ("reviewer", "decision", "reviewed_at", "source_digest", "evidence_digest")}


def _sign_human_review(review, key):
    key = key.encode("utf-8") if isinstance(key, str) else key
    if not isinstance(key, bytes) or len(key) < 32:
        raise ValueError("A trusted review signing key must contain at least 32 bytes.")
    payload = _review_payload(review)
    signature = hmac.new(key, _canonical_json(payload).encode("utf-8"), hashlib.sha256).hexdigest()
    return {**payload, "signature": signature}


def _verified_human_reviews(reviews, trusted_reviewers, decision, source_digest, evidence_digest):
    valid = []
    rejected = 0
    if not isinstance(reviews, (tuple, list)) or not isinstance(trusted_reviewers, dict):
        return (), 1
    expected = {"reviewer", "decision", "reviewed_at", "source_digest", "evidence_digest", "signature"}
    for review in reviews:
        if type(review) is not dict or set(review) != expected:
            rejected += 1
            continue
        if any(not isinstance(review[key], str) or not review[key] for key in expected):
            rejected += 1
            continue
        reviewer = review["reviewer"]
        key = trusted_reviewers.get(reviewer)
        if not isinstance(key, (str, bytes)):
            rejected += 1
            continue
        key_bytes = key.encode("utf-8") if isinstance(key, str) else key
        if len(key_bytes) < 32 or review["decision"] != decision:
            rejected += 1
            continue
        if (source_digest is None or evidence_digest is None
                or review["source_digest"] != source_digest
                or review["evidence_digest"] != evidence_digest):
            rejected += 1
            continue
        expected_signature = hmac.new(
            key_bytes, _canonical_json(_review_payload(review)).encode("utf-8"), hashlib.sha256
        ).hexdigest()
        if not hmac.compare_digest(review["signature"], expected_signature):
            rejected += 1
            continue
        valid.append(review)
    return tuple(valid), rejected


def _scenario_candidates(compiler, proc):
    structured = getattr(compiler, "structured", None)
    scenarios = getattr(structured, "scenarios", None)
    if not isinstance(scenarios, dict):
        return ()
    found = []
    for key, steps in scenarios.items():
        if not isinstance(key, tuple) or len(key) != 2 or not isinstance(steps, (tuple, list)):
            continue
        title = key[1]
        if not isinstance(title, str) or not title.strip():
            continue
        lines = [getattr(step, "line", None) for step in steps]
        lines = [line for line in lines if line is not None]
        if not lines or any(getattr(line, "unit", None) is not compiler.main for line in lines):
            continue
        calls = []
        safe = True
        for step in steps:
            symbol = getattr(step, "sym", None)
            if symbol is None:
                safe = False
                break
            for node in _scenario_nodes(symbol):
                if type(node).__name__ == "SNoop" and any(
                        not _public_expression(expr, set()) for expr in getattr(node, "exprs", ())):
                    safe = False
                    break
                if type(node).__name__ == "SIf" and any(
                        not _public_expression(condition, set()) for condition, _ in getattr(node, "branches", ())):
                    safe = False
                    break
                if type(node).__name__ == "SCall":
                    called = getattr(node, "proc", None)
                    if (called is None or getattr(called, "uses_opaque_verb", False)
                            or getattr(called, "uses_contract_dispatch", False)
                            or getattr(called, "protected_oracle", False)
                            or getattr(called, "returns_protected", False)):
                        safe = False
                        break
                    if any(not _public_expression(arg, set()) for arg in getattr(node, "args", ())):
                        safe = False
                        break
                    effects = getattr(called, "actual_effects", None)
                    if effects is None:
                        effects = getattr(called, "direct_effects", None)
                    if effects is None:
                        safe = False
                        break
                    if isinstance(effects, dict):
                        categories = {str(category).casefold() for category, value in effects.items() if value}
                    else:
                        categories = {str(category).casefold() for category in effects}
                    if not categories.issubset({"user", "state"}):
                        safe = False
                        break
                    calls.append(called)
                elif type(node).__name__ not in {"SConst", "SVar", "SCmp", "SBin", "SNeg", "SBool", "SNoop", "SIf"}:
                    safe = False
                    break
            if not safe:
                break
        if not safe or not any(called is proc or proc in (getattr(called, "shapes", ()) or ()) for called in calls):
            continue
        if any(getattr(line, "unit", None) is not compiler.main for line in lines):
            continue
        found.append((title.strip(), tuple(lines), tuple(steps)))
    return tuple(found)


def _scenario_nodes(value, seen=None):
    if seen is None:
        seen = set()
    if value is None or id(value) in seen or isinstance(value, (str, int, float, bool, bytes)):
        return
    seen.add(id(value))
    if type(value).__name__.startswith("S"):
        yield value
        for key, item in vars(value).items():
            if key in {"proc", "line", "unit"}:
                continue
            yield from _scenario_nodes(item, seen)
    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from _scenario_nodes(item, seen)


def _scenario_items(candidates):
    found = {}
    for _, lines, _ in candidates:
        for line in lines:
            unit = getattr(line, "unit", None)
            number, _ = _source_position(line)
            key = (getattr(unit, "file", None) or getattr(unit, "name", None) or "<entry>", number)
            found.setdefault(key, line)
    return found


def _run_scenario_observations(program, candidates):
    if not candidates:
        return ()
    from .compiler import Program
    observations = []
    for title, lines, steps in candidates:
        try:
            scenario = Program([*program.steps, *steps], program.notes, program.compiler)
            results = scenario.test(seed=0)
            identities = set()
            for line in lines:
                if not getattr(line, "review_example_visible", False):
                    continue
                unit = getattr(line, "unit", None)
                file_name = getattr(unit, "file", None) if getattr(unit, "kind", None) == "chapter" else None
                identities.add((file_name, getattr(line, "number", None), getattr(line, "text", "").strip()))
            outcomes = []
            for item in results:
                identity = (getattr(item, "file", None), getattr(item, "line", None),
                            getattr(item, "sentence", "").strip())
                if identity in identities and type(getattr(item, "held", None)) is bool:
                    outcomes.append(item.held)
            observations.append((title, lines[0], tuple(outcomes)))
        except Exception:
            return None
    return tuple(observations)




def _public_expression(symbol, slots):
    allowed = {"SConst", "SVar", "SCmp", "SBin", "SNeg", "SBool"}
    nodes = tuple(_sym_nodes(symbol))
    if not nodes:
        return False
    return all(type(node).__name__ in allowed and
               (type(node).__name__ != "SVar" or node.slot in slots) for node in nodes)


def _public_example_execution(program, proc):
    public_slots = set()
    called = False
    for step in program.steps:
        symbol = getattr(step, "sym", None)
        if type(symbol).__name__ == "SAssign" and symbol.target_kind == "var":
            binding = program.compiler.globals.names.get(symbol.target)
            if binding is None or binding.protected or not _public_expression(symbol.expr, public_slots):
                return False
            public_slots.add(symbol.target)
        elif type(symbol).__name__ == "SCall" and symbol.proc is proc:
            if any(not _public_expression(arg, public_slots) for arg in symbol.args):
                return False
            called = True
        else:
            return False
    if not called or not proc.body:
        return False
    slots = public_slots | {parameter.name for parameter in proc.params}

    def public_steps(steps):
        for step in steps:
            symbol = getattr(step, "sym", step)
            if type(symbol).__name__ == "SNoop":
                if any(not _public_expression(expr, slots) for expr in symbol.exprs):
                    return False
            elif type(symbol).__name__ == "SIf":
                if any(not _public_expression(condition, slots) or not public_steps(branch)
                       for condition, branch in symbol.branches):
                    return False
                if not public_steps(symbol.else_steps):
                    return False
            else:
                return False
        return True

    return public_steps(proc.body)


def _examples(program, proc, source_status):
    if source_status != "current" or not _visible_from_entry(program.compiler, proc):
        return ()
    from .runtime import Example
    examples = []
    observations = getattr(program, "_review_example_results", ()) if _public_example_execution(program, proc) else ()
    if not isinstance(observations, tuple):
        observations = ()
    for (_, _), line in sorted(_lines_for(proc).items()):
        if not getattr(line, "review_example_visible", False):
            continue
        unit = getattr(line, "unit", None)
        file_name = getattr(unit, "file", None) if getattr(unit, "kind", None) == "chapter" else None
        identity = (file_name, getattr(line, "number", None), getattr(line, "text", "").strip())
        same_identity = []
        for candidate in getattr(program.compiler, "review_example_lines", ()):
            owner = getattr(candidate, "unit", None)
            candidate_file = getattr(owner, "file", None) if getattr(owner, "kind", None) == "chapter" else None
            candidate_identity = (candidate_file, getattr(candidate, "number", None), getattr(candidate, "text", "").strip())
            if candidate_identity == identity:
                same_identity.append(candidate)
        matches = []
        if len(same_identity) != 1 or same_identity[0] is not line:
            examples.append((line, ()))
            continue
        for item, saved in observations:
            if type(item) is not Example or not isinstance(saved, tuple) or len(saved) != 5:
                continue
            current = (item.file, item.line, item.sentence, item.held, item.fact)
            if current != saved or type(item.held) is not bool:
                continue
            if current[:3] == identity:
                matches.append(item.held)
        examples.append((line, tuple(matches)))
    return tuple(examples)


def render_decision(program, name, *, human_reviews=(), trusted_reviewers=None) -> str:
    """Render a read-only, source-linked review of one visible compiled verb."""
    proc = _proc_for(program, name)
    compiler = program.compiler
    related = _related_procs(compiler, proc)
    intent = _intent_for(compiler, proc)
    scenarios = _scenario_candidates(compiler, proc) if _visible_from_entry(compiler, proc) else ()
    core_items = [item for item in _source_lines(proc, related)
                  if getattr(item[1], "review_example_visible", True)]
    items = core_items
    scenario_items = _scenario_items(scenarios)
    items = sorted({**dict(items), **scenario_items}.items(),
                   key=lambda item: (item[0][0].casefold(), item[0][1]))
    reviewed = items
    if intent is not None and intent.line is not None:
        reviewed = [*items, ((getattr(getattr(intent.line, "unit", None), "file", None)
                                 or getattr(getattr(intent.line, "unit", None), "name", None) or "<entry>",
                                 _source_position(intent.line)[0]), intent.line)]
    source_status = _revision_status(compiler, reviewed)
    if source_status == "current" and reviewed is not items:
        items = sorted(reviewed, key=lambda item: (item[0][0].casefold(), item[0][1]))
    proof_evidence = _proof_evidence(compiler, proc, items, source_status)
    declared_examples = _examples(program, proc, source_status)
    scenario_evidence = _run_scenario_observations(program, scenarios) if source_status == "current" else ()
    source_digest = _current_source_digest(compiler) if source_status == "current" else None
    evidence_digest = (_evidence_digest(proc, proof_evidence, declared_examples, scenario_evidence)
                       if source_status == "current" else None)
    human_reviews, rejected_reviews = _verified_human_reviews(
        human_reviews, trusted_reviewers or {}, proc.verb, source_digest, evidence_digest
    )
    has_observations = any(outcomes for _, outcomes in declared_examples)
    call_lines = defaultdict(list)
    visible_callers = [proc, *related]
    for caller, callee, _, line in getattr(compiler, "call_edges", ()):
        if any(caller is visible or any(caller is shape for shape in getattr(visible, "shapes", ()))
               for visible in visible_callers):
            call_lines[id(line)].append((callee.verb, line))

    file_name = getattr(getattr(proc, "unit", None), "file", None) or "<entry>"
    heading = _line_text(proc.line).strip()
    body = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        f"<title>Decision review: {escape(proc.verb)}</title>",
        "<style>body{font:16px/1.5 system-ui,sans-serif;max-width:64rem;margin:2rem auto;padding:0 1rem;color:#17202a}"
        "details{border:1px solid #ccd3d8;border-radius:.4rem;padding:.65rem;margin:.7rem 0}"
        "summary{cursor:pointer;font-weight:650}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f7f8;"
        "padding:.7rem;border-radius:.3rem}.label{color:#415563;font-size:.9rem}.alert{color:#8a2c0d;font-weight:650}</style>",
        "</head><body>",
        f"<h1>Decision review: {escape(proc.verb)}</h1>",
        f'<p class="label">Compiled entry: {escape(file_name)} · source heading: {escape(heading)}</p>',
        "<p>The view shows compiled source and compiler-recorded relationships. It does not infer a business intent or claim that examples prove every outcome.</p>",
    ]
    if source_status == "stale":
        body.append('<p class="alert">Stale source detected. The program or a chapter has changed. Recompile before relying on this view.</p>')
    elif source_status == "current":
        if has_observations:
            body.append('<p class="label">Displayed lines match the current source files. Verified example observations are listed below.</p>')
        elif proof_evidence:
            body.append('<p class="label">Displayed lines match the current source files. Proof statuses below come from this compiled program and link to current source.</p>')
        else:
            body.append('<p class="label">Displayed lines match the current source files. No test, proof, or human review result is attached to this view.</p>')
    else:
        body.append('<p class="alert">Source freshness cannot be checked because the compiled lines have no readable on-disk source. This view shows the compiled program. No test or proof result is attached.</p>')

    body.append("<h2>Human review attribution</h2>")
    if source_status != "current":
        body.append('<p class="alert">Human reviews are withheld because the source is stale or unavailable.</p>')
    elif source_digest is None or evidence_digest is None:
        body.append('<p class="alert">Human reviews are withheld because a current source or evidence digest could not be established.</p>')
    else:
        body.append(f'<p>Source digest: <code>{source_digest}</code> · Evidence digest: <code>{evidence_digest}</code></p>')
    if source_status == "current" and source_digest is not None and evidence_digest is not None and human_reviews:
        body.append('<p class="label">Each attribution has a valid signature from a configured trusted reviewer and matches the current source and evidence digests.</p><ul>')
        for review in human_reviews:
            body.append(f'<li>{escape(review["reviewer"])} · reviewed {escape(review["reviewed_at"])}</li>')
        body.append("</ul>")
    elif source_status == "current" and source_digest is not None and evidence_digest is not None:
        body.append("<p>No verified human review attribution is attached.</p>")
    if rejected_reviews:
        body.append(f'<p class="alert">{rejected_reviews} review entr{"y was" if rejected_reviews == 1 else "ies were"} rejected because its signature, reviewer trust, decision, or source/evidence digest did not verify.</p>')

    body.append("<h2>Declared purpose</h2>")
    if intent is not None and source_status == "current":
        loc = _location(intent.line, getattr(getattr(intent.line, "unit", None), "file", None) or file_name,
                        getattr(intent.line, "number", 0))
        body.append(f'<p>{escape(intent.purpose)} · compiled declaration at '
                    f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>.</p>')
    elif intent is None:
        body.append("<p>No visible compiled purpose is declared for this verb.</p>")
    else:
        body.append('<p class="alert">A compiled purpose exists, but its source is stale or unavailable; the purpose is withheld.</p>')

    body.append("<h2>Compiler proof evidence</h2>")
    if source_status != "current":
        body.append('<p class="alert">Proof results are withheld because the compiled source is stale or unavailable.</p>')
    elif proof_evidence:
        body.append('<p class="label">These statuses are compiler results attached to this verb and exact current source lines. They describe only the linked proof obligations.</p><ul>')
        for status, proof_line in proof_evidence:
            loc = _location(proof_line, getattr(getattr(proof_line, "unit", None), "file", None) or file_name,
                            getattr(proof_line, "number", 0))
            body.append(f'<li>{escape(status)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    else:
        body.append("<p>No verb-owned compiler proof results are attached to this compiled program.</p>")

    body.append("<h2>Declared examples</h2>")
    if source_status != "current":
        body.append('<p class="alert">Examples are withheld because the compiled source is stale or unavailable.</p>')
    elif not declared_examples:
        body.append("<p>No visible verb-owned examples are available.</p>")
    else:
        body.append('<p class="label">Observed results are from a completed test of this compiled program, not universal guarantees.</p><ul>')
        for example_line, outcomes in declared_examples:
            loc = _location(example_line, getattr(getattr(example_line, "unit", None), "file", None) or file_name,
                            getattr(example_line, "number", 0))
            if not outcomes:
                status = "Declared; no verified observation"
            elif all(outcomes):
                status = "Observed: held"
            elif not any(outcomes):
                status = "Observed: did not hold"
            else:
                status = "Observed: held and did not hold on different evaluations"
            body.append(f'<li>{escape(status)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")

    body.append("<h2>Named scenario evidence</h2>")
    if source_status != "current":
        body.append('<p class="alert">Named scenario evidence is withheld because the compiled source is stale or unavailable.</p>')
    elif scenario_evidence is None:
        body.append('<p class="alert">A named scenario could not be attached because its simulated run did not complete; no scenario result is shown.</p>')
    elif scenario_evidence:
        body.append('<p class="label">Each result is an observation from one simulated run of a visible named scenario that directly calls this verb with public literal inputs. It is not a guarantee for other inputs or runs.</p><ul>')
        for title, scenario_line, outcomes in scenario_evidence:
            source_file = getattr(getattr(scenario_line, "unit", None), "file", None) or file_name
            loc = _location(scenario_line, source_file, getattr(scenario_line, "number", 0))
            link = f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>'
            if not outcomes:
                status = "Completed with no declared assertions"
            elif all(outcomes):
                status = f"Observed: {len(outcomes)} declared assertion{'s' if len(outcomes) != 1 else ''} held"
            else:
                held = sum(outcomes)
                status = f"Observed: {held} of {len(outcomes)} declared assertions held"
            body.append(f'<li>{escape(title)} · {status} · {link}</li>')
        body.append("</ul>")
    else:
        body.append("<p>No visible named scenario with public literal inputs and known effects directly calls this verb. Private inputs, opaque or contract-dispatched behavior, and indirect calls are not attached.</p>")

    decisions = _boundary_decisions(proc)
    body.append("<h2>Boundary consequences</h2>")
    if decisions:
        body.append('<p class="label">Mechanically derived from the compiled comparison and its branch steps. These are local path outcomes, not a proof of every possible program run.</p>')
        for decision in decisions:
            line = decision["line"]
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            href = f'#source-{escape(loc, quote=True)}'
            exact = "true" if decision["exact_true"] else "false"
            above = "true" if decision["above_true"] else "false"
            below = "true" if decision["below_true"] else "false"
            body.append(f'<p><strong>At exactly {escape(decision["label"])}</strong>, this condition is {exact} '
                        f'(<a href="{href}">{escape(loc)}</a>).')
            body.append(f'<br><strong>Below {escape(decision["label"])}</strong>, this condition is {below}.')
            body.append(f'<br><strong>Above {escape(decision["label"])}</strong>, this condition is {above}.')
            branch_links = []
            for action in decision["actions"]:
                action_loc = _location(action, getattr(getattr(action, "unit", None), "file", None) or file_name,
                                       getattr(action, "number", 0))
                written = _line_text(action).strip().rstrip(".")
                branch_links.append(f'<a href="#source-{escape(action_loc, quote=True)}">{escape(written)}</a>')
            if branch_links:
                body.append("When true, the branch runs " + " then ".join(branch_links) + ".")
            if decision["stops"]:
                stop = decision["stop_lines"][0]
                stop_loc = _location(stop, getattr(getattr(stop, "unit", None), "file", None) or file_name,
                                     getattr(stop, "number", 0))
                body.append(f'That path stops the verb at <a href="#source-{escape(stop_loc, quote=True)}">{escape(stop_loc)}</a>.')
                later = [(category, effect_line) for category, effect_line in decision["later"]
                         if getattr(getattr(effect_line, "unit", None), "kind", None) != "library"]
                if later:
                    cites = []
                    for category, effect_line in later:
                        effect_loc = _location(effect_line, getattr(getattr(effect_line, "unit", None), "file", None) or file_name,
                                               getattr(effect_line, "number", 0))
                        cites.append(f'{escape(category)} at <a href="#source-{escape(effect_loc, quote=True)}">{escape(effect_loc)}</a>')
                    body.append("Later compiler-recorded operations in this verb are skipped on that path: " + ", ".join(cites) + ".")
            else:
                body.append("No unconditional Stop in the true branch was established; later behavior remains unresolved here.")
            if decision["continues"]:
                body.append("When false, there is no else branch, so execution continues after this check.")
            else:
                body.append("An else branch exists; its specific consequences are shown only in the source below.")
            body.append("</p>")
    else:
        body.append("<p>No simple literal comparison is available for a mechanically derived boundary summary. Follow the source below.</p>")

    contracts = []
    for label, attr in (("Precondition", "pre_line"), ("Failure condition", "fail_line"),
                        ("Postcondition", "post_line"), ("Declared changes", "changes_line"),
                        ("Never fails", "never_fails_line"), ("No external effects", "no_external_line")):
        line = getattr(proc, attr, None)
        if line is not None:
            contracts.append((label, line))
    body.append("<h2>Compiler-recognized conditions</h2>")
    if contracts:
        body.append("<ul>")
        for label, line in contracts:
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            body.append(f'<li>{escape(label)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    else:
        body.append("<p>No separately declared precondition, failure condition, postcondition, or effect bound is recorded for this verb.</p>")

    effects = _effects(proc)
    body.append("<h2>Recorded effects and calls</h2>")
    if effects:
        body.append("<p>Compiler effect categories: " + ", ".join(escape(item) for item in effects) + ".</p>")
    else:
        body.append("<p>No effect categories are available on this compiled verb.</p>")
    external = _operation_lines(proc)
    if external:
        body.append("<p>Compiler-recorded operations, in source order:</p><ul>")
        for category, line in sorted(external, key=lambda entry: getattr(entry[1], "number", 0)):
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            body.append(f'<li>{escape(category)} · <a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a></li>')
        body.append("</ul>")
    elif getattr(proc, "uses_opaque_verb", False) or getattr(proc, "uses_contract_dispatch", False):
        body.append("<p class=\"alert\">Opaque or contract-dispatched behavior is recorded, but this compiler did not attach a source location.</p>")
    if call_lines:
        body.append("<ol>")
        ordered_calls = sorted((entry for values in call_lines.values() for entry in values),
                               key=lambda entry: getattr(entry[1], "number", 0))
        for called, line in ordered_calls:
            loc = _location(line, getattr(getattr(line, "unit", None), "file", None) or file_name,
                            getattr(line, "number", 0))
            edge = next((edge for edge in compiler.call_edges if edge[3] is line and edge[1].verb == called), None)
            callee = edge[1] if edge else None
            if callee is not None and _visible_from_entry(compiler, callee):
                target = _location(callee.line, getattr(getattr(callee, "unit", None), "file", None) or file_name,
                                   getattr(callee.line, "number", 0))
                body.append(f'<li>Calls <strong>{escape(called)}</strong> at '
                            f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>; open its shared definition at '
                            f'<a href="#source-{escape(target, quote=True)}">{escape(target)}</a>.</li>')
            else:
                body.append(f'<li>Calls a procedure whose source is not shared with this entry at '
                            f'<a href="#source-{escape(loc, quote=True)}">{escape(loc)}</a>.</li>')
        body.append("</ol>")
    else:
        body.append("<p>No statically recorded verb-call edges are available. Calls or effects expressed through opaque or external facilities may need separate review.</p>")
    if getattr(proc, "uses_opaque_verb", False) or getattr(proc, "uses_contract_dispatch", False):
        body.append("<p class=\"alert\">This verb uses opaque or contract-dispatched behavior; inspect the source and linked contracts.</p>")

    body.append("<h2>Source lines and spans</h2>")
    body.append("<p>Mapped lines open their original source sentence. Generated lines without a mapping are marked.</p>")
    if related:
        body.append("<p>Source from directly and indirectly called procedures is included only when the entry can see that procedure.</p>")
    if not items:
        body.append("<p>No source lines are attached to this compiled verb.</p>")
    scenario_source_ids = {id(line) for line in scenario_items.values()}
    core_source_ids = {id(line) for _, line in core_items}
    for (source_file, number), line in items:
        loc = _location(line, source_file, number)
        text = _line_text(line)
        call_note = ""
        if id(line) in call_lines:
            call_note = " · compiler-recorded call"
        summary = f"<summary>{escape(loc)}{call_note}</summary>"
        if id(line) in scenario_source_ids and id(line) not in core_source_ids:
            body.append(f'<details id="source-{escape(loc, quote=True)}">{summary}'
                        "<p>Scenario source is omitted from this view.</p></details>")
        else:
            body.append(f'<details id="source-{escape(loc, quote=True)}">{summary}'
                        f"<pre>{escape(text)}</pre></details>")
    body.extend(("</body></html>", ""))
    return "\n".join(body)
