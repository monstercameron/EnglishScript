from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
import hashlib
from pathlib import Path
import re

from .compiler import prove_source
from .lexer import EnglishError
from .prover import SUnknown, Verifier, _CantTell


_HEADER = re.compile(r'^Compared with\s+"([^"\r\n]+)"\s*:$', re.IGNORECASE)
_CLAIM = re.compile(
    r"^the new (.+?) is (at least|more than|at most|less than|equal to|the same as) "
    r"the previous (.+?)\.?$",
    re.IGNORECASE,
)
_COMPARE_OPS = {
    "at least": (">=", "<"),
    "more than": (">", "<="),
    "at most": ("<=", ">"),
    "less than": ("<", ">="),
    "equal to": ("=", "!="),
    "the same as": ("=", "!="),
}


@dataclass(frozen=True)
class RegressionRole:
    name: str
    type: str | None


@dataclass(frozen=True)
class RegressionClaim:
    roles: tuple[RegressionRole, ...]
    new_workout: str
    previous_workout: str
    comparison: str
    role_prepositions: tuple[str, ...]
    line: int


@dataclass(frozen=True)
class ComparedWith:
    old_file: str
    claims: tuple[RegressionClaim, ...]
    line: int


def _line_parts(text):
    return [(n, line.rstrip()) for n, line in enumerate(text.splitlines(), 1)]


def _split_roles(text):
    parts = re.split(r"\s+and\s+", text.strip(), flags=re.IGNORECASE)
    roles = []
    for part in parts:
        item = re.fullmatch(r"([a-z][a-z0-9 _'-]*?)(?:\s*\(([^()]+)\))?\s*[,:.]?", part.strip(), re.IGNORECASE)
        if not item:
            roles = []
            break
        role_name, role_type = item.groups()
        roles.append(RegressionRole(role_name.strip().lower(), role_type.strip().lower() if role_type else None))
    roles = tuple(roles)
    if not roles or len({role.name for role in roles}) != len(roles):
        raise EnglishError(
            'Write each compatibility role as a distinct name followed by its type, '
            'such as "For every order (USD):".',
            stage="compile",
            teach="promise_unknown",
        )
    return roles


def parse_compared_with(source: str) -> tuple[ComparedWith, ...]:
    lines = _line_parts(source)
    blocks = []
    i = 0
    while i < len(lines):
        line_no, raw = lines[i]
        if raw.startswith((" ", "\t")):
            i += 1
            continue
        match = _HEADER.fullmatch(raw.strip())
        if not match:
            i += 1
            continue
        ref = match.group(1).strip()
        if not ref or Path(ref).is_absolute() or Path(ref).drive or ".." in Path(ref).parts:
            raise EnglishError(
                '"Compared with" must name a file inside this project, without absolute paths or "..".',
                stage="compile",
                teach="promise_unknown",
            )
        if Path(ref).suffix.casefold() != ".english":
            raise EnglishError('"Compared with" can name only a project-local .english file.',
                               stage="compile", teach="promise_unknown")
        i += 1
        body = []
        while i < len(lines):
            child_no, child = lines[i]
            if child and not child.startswith((" ", "\t")):
                break
            body.append((child_no, child.strip()))
            i += 1
        claims = []
        j = 0
        while j < len(body):
            qline, qtext = body[j]
            if not qtext:
                j += 1
                continue
            if not qtext.lower().startswith("for every "):
                raise EnglishError(
                    'A "Compared with" block needs a "For every ..." compatibility promise.',
                    stage="compile",
                    teach="promise_unknown",
                )
            query_text = qtext[len("For every "):].strip()
            inline_claim = None
            inline = re.search(r",\s+(?=the new\b)", query_text, re.IGNORECASE)
            if inline:
                role_text = query_text[:inline.start()].strip()
                inline_claim = query_text[inline.end():].strip()
            else:
                role_text = query_text.rstrip(":,.").strip()
            roles = _split_roles(role_text)
            j += 1
            claim_parts = [inline_claim] if inline_claim else []
            while j < len(body) and body[j][1] and not body[j][1].lower().startswith("for every "):
                claim_parts.append(body[j][1])
                j += 1
            claim_text = " ".join(claim_parts)
            parsed = _CLAIM.fullmatch(claim_text.strip())
            if not parsed:
                raise EnglishError(
                    'Write a compatibility promise as "the new <value> is at least the previous <value>."',
                    stage="compile",
                    teach="promise_unknown",
                )
            new_expression, comparison, old_expression = parsed.groups()
            new_name, new_roles = _expression_parts(new_expression)
            old_name, old_roles = _expression_parts(old_expression)
            if new_name.casefold() != old_name.casefold() or new_roles != old_roles:
                raise EnglishError(
                    'The new and previous sides of a compatibility promise must name the same worked-out value and roles.',
                    stage="compile",
                    teach="promise_unknown",
                )
            expected = tuple(role.name for role in roles)
            if tuple(name for _, name in new_roles) != expected:
                raise EnglishError(
                    'The values compared in a compatibility promise must use the roles listed after "For every" in order.',
                    stage="compile",
                    teach="promise_unknown",
                )
            claims.append(RegressionClaim(roles, new_name, old_name, comparison.lower(),
                                          tuple(prep for prep, _ in new_roles), qline))
        if not claims:
            raise EnglishError('A "Compared with" block needs at least one compatibility promise.',
                                stage="compile", teach="promise_unknown")
        blocks.append(ComparedWith(ref, tuple(claims), line_no))
    return tuple(blocks)


def _expression_parts(text):
    text = text.strip().rstrip(".").strip().casefold()
    role_start = re.search(r"\s+(?:of|for|to|with|from)\s+the\s+", text)
    if role_start is None:
        if not re.fullmatch(r"[a-z][a-z0-9 _'-]*", text):
            raise EnglishError('Name a worked-out value and its roles, such as "discount of the order".',
                                stage="compile", teach="promise_unknown")
        return text, ()
    name = text[:role_start.start()].strip()
    if not name:
        raise EnglishError(
            'Name a worked-out value and its roles, such as "discount of the order".',
            stage="compile",
            teach="promise_unknown",
        )
    tails = []
    rest = text[role_start.start():].strip()
    while rest:
        role_match = re.match(r"(of|for|to|with|from)\s+the\s+([a-z][a-z0-9 _'-]*?)(?=\s+(?:of|for|to|with|from)\s+the\s+|$)", rest)
        if not role_match:
            raise EnglishError('Each worked-out role must be written as a preposition followed by "the <role>".',
                                stage="compile", teach="promise_unknown")
        tails.append((role_match.group(1), role_match.group(2).strip()))
        rest = rest[role_match.end():].strip()
    return name, tuple(tails)


def strip_compared_with(source: str) -> str:
    lines = _line_parts(source)
    kept = []
    i = 0
    while i < len(lines):
        _, raw = lines[i]
        if not raw.startswith((" ", "\t")) and _HEADER.fullmatch(raw.strip()):
            i += 1
            while i < len(lines) and (not lines[i][1] or lines[i][1].startswith((" ", "\t"))):
                i += 1
            continue
        kept.append(raw)
        i += 1
    return "\n".join(kept) + ("\n" if source.endswith(("\n", "\r")) else "")


def _resolve_reference(folder, reference, *, read=None):
    if Path(reference).suffix.casefold() != ".english":
        raise EnglishError('"Compared with" can name only a project-local .english file.', stage="compile",
                           teach="promise_unknown")
    root = Path(folder).resolve()
    if read is None:
        candidate = (root / reference).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            raise EnglishError('"Compared with" must name a file inside this project.', stage="compile",
                               teach="promise_unknown")
    else:
        candidate = root / reference
    if read is None and not candidate.is_file():
        raise EnglishError(f'I couldn\'t find the earlier version "{reference}".', stage="compile",
                           teach="promise_unknown")
    return candidate


def _read_acyclic(path, root, active=(), seen=None, read=None):
    path = Path(path) if read is not None else Path(path).resolve()
    seen = seen if seen is not None else {}
    if path in active:
        chain = " → ".join(p.name for p in (*active, path))
        raise EnglishError(f'"Compared with" references form a cycle: {chain}.', stage="compile",
                           teach="promise_unknown")
    if path in seen:
        return seen[path]
    try:
        if read is not None:
            text = read(path)
            if text is None:
                raise OSError(f'The supplied source reader has no open version of "{path.name}".')
        else:
            text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise EnglishError(f'I couldn\'t read the earlier version "{path.name}": {error}.',
                           stage="compile", teach="promise_unknown")
    seen[path] = text
    for block in parse_compared_with(text):
        child = _resolve_reference(root, block.old_file, read=read)
        _read_acyclic(child, root, (*active, path), seen, read=read)
    return text


def _workout(compiler, name):
    matches = [w for _, w in compiler.workouts.every()
               if w.name.casefold() == name.casefold() and w.unit is not None
               and not getattr(w.line, "library", None)]
    return matches[0] if len(matches) == 1 else None


def _role_alignment(claim, old_w, new_w, old_compiler, new_compiler):
    if (tuple((p.prep, p.type) for p in old_w.params)
            != tuple((p.prep, p.type) for p in new_w.params)
            or len(claim.roles) != len(old_w.params)):
        return False
    for role, old_p, new_p in zip(claim.roles, old_w.params, new_w.params):
        type_matches = (role.type == old_p.type.casefold())
        if old_p.type == new_p.type == "money":
            type_matches = type_matches or (
                role.type.upper() in old_compiler.currencies
                and role.type.upper() in new_compiler.currencies
            )
        if (role.type is not None and not type_matches) or old_p.type != new_p.type:
            return False
        if old_p.prep is not None and old_p.prep not in ("of", "for", "to", "with", "from"):
            return False
    if tuple(p.prep for p in old_w.params) != claim.role_prepositions:
        return False
    return True


def _alias_params(state, old_params, new_params):
    new_state = state.copy()
    for old_p, new_p in zip(old_params, new_params):
        if old_p.name in new_state.env:
            new_state.env[new_p.name] = new_state.env[old_p.name]
            new_state.var_types[new_p.name] = new_p.type
    return new_state


def _claim_witness(state, model, old_w, old_value, new_value):
    from .describe import _eval_sym_val_in_model
    from .prover import _format_val

    inputs = {}
    for param in old_w.params:
        value = _eval_sym_val_in_model(state.env.get(param.name), model)
        if value is not None:
            inputs[param.name] = _format_val(value, param.type)
    old_concrete = _eval_sym_val_in_model(old_value, model)
    new_concrete = _eval_sym_val_in_model(new_value, model)
    return {
        "inputs": inputs,
        "old_value": _format_val(old_concrete, old_w.type) if old_concrete is not None else str(old_value),
        "new_value": _format_val(new_concrete, old_w.type) if new_concrete is not None else str(new_value),
    }


def _prove_claim(old_compiler, new_compiler, claim, old_w, new_w):
    from .describe import _has_loop_or_opaque, _merge_path_states

    base_result = {"claim": claim.line, "workout": claim.new_workout, "comparison": claim.comparison}
    if (old_w.asks or new_w.asks or not old_w.sym_body or not new_w.sym_body
            or getattr(old_w, "direct_effects", None) or getattr(new_w, "direct_effects", None)
            or getattr(old_w, "direct_unmocked_effects", None) or getattr(new_w, "direct_unmocked_effects", None)
            or _has_loop_or_opaque(old_w.sym_body) or _has_loop_or_opaque(new_w.sym_body)):
        return {**base_result, "status": "unknown", "method": "symbolic",
                "note": "Only deterministic, loop-free symbolic worked-out values are proved here."}
    old_v = Verifier(old_compiler, check_rules=False)
    new_v = Verifier(new_compiler, check_rules=False)
    violating_op = _COMPARE_OPS[claim.comparison][1]
    try:
        old_states = old_v._init_role_states(old_w.params, old_w.pre_sym, old_w.pre_line,
                                             pre_clauses=getattr(old_w, "pre_clauses", ()))
        if not old_states:
            return {**base_result, "status": "unknown", "method": "symbolic",
                    "note": "No previous-version input is symbolically reachable."}
        for old_start in old_states:
            new_starts = [_alias_params(old_start, old_w.params, new_w.params)]
            clauses = getattr(new_w, "pre_clauses", ())
            if not clauses and new_w.pre_sym is not None:
                clauses = ((new_w.pre_sym, new_w.pre_line),)
            for cond, _ in clauses:
                if cond is None or isinstance(cond, SUnknown):
                    raise _CantTell("the new precondition cannot be followed symbolically")
                accepted = []
                for new_start in new_starts:
                    excluded = new_v._split_cond(cond, False, new_start.copy())
                    for probe in excluded:
                        ok, model = probe.check_sat()
                        if ok:
                            return {**base_result, "status": "fails", "method": "symbolic",
                                    "witness": {"inputs": _claim_witness(probe, model, old_w, None, None)["inputs"],
                                                "reason": "new precondition rejects an input accepted by the previous version"},
                                    "note": "The promise fails because the new version rejects an earlier supported input."}
                    accepted.extend(new_v._split_cond(cond, True, new_start))
                if not accepted:
                    raise _CantTell("the new version has no input accepted under the previous domain")
                new_starts = accepted
            old_returns, old_fails = [], []
            old_live = old_v._exec_steps(old_w.sym_body, [old_start.copy()],
                                         return_bucket=old_returns, fail_bucket=old_fails)
            if old_fails or old_live or not old_returns:
                raise _CantTell("the previous value does not return on every symbolic path")
            new_returns, new_fails = [], []
            for new_start in new_starts:
                new_live = new_v._exec_steps(new_w.sym_body, [new_start],
                                             return_bucket=new_returns, fail_bucket=new_fails)
                if new_fails or new_live:
                    raise _CantTell("the new value does not return on every symbolic path")
            if not new_returns:
                raise _CantTell("the new value has no symbolic result")
            for old_state, old_value in old_returns:
                if old_state.approx_used or (isinstance(old_value, tuple) and old_value and old_value[0] == "unknown"):
                    raise _CantTell("the previous value uses an unsupported symbolic result")
                for new_state, new_value in new_returns:
                    if new_state.approx_used or (isinstance(new_value, tuple) and new_value and new_value[0] == "unknown"):
                        raise _CantTell("the new value uses an unsupported symbolic result")
                    merged, ov, nv = _merge_path_states(len(old_start.metas), old_state, old_value,
                                                        new_state, new_value)
                    sat, _ = merged.check_sat()
                    if not sat:
                        continue
                    if (isinstance(ov, tuple) and ov[0] == "rat"
                            and isinstance(nv, tuple) and nv[0] == "rat"):
                        diff = nv[1] - ov[1]
                        if violating_op == "!=":
                            ok = False
                            for op in ("<", ">"):
                                probe = merged.copy()
                                probe.add_lin(diff, op, Fraction(0))
                                ok, model = probe.check_sat()
                                if ok:
                                    break
                        else:
                            probe = merged.copy()
                            probe.add_lin(diff, violating_op, 0)
                            ok, model = probe.check_sat()
                    elif (claim.comparison in ("equal to", "the same as")
                          and isinstance(ov, tuple) and ov[0] in ("lit", "sym")
                          and isinstance(nv, tuple) and nv[0] in ("lit", "sym")):
                        probe = merged.copy()
                        probe.add_neq(nv, ov)
                        ok, model = probe.check_sat()
                    else:
                        raise _CantTell("this return type or comparison is outside the exact numeric proof fragment")
                    if ok:
                        return {**base_result, "status": "fails", "method": "symbolic",
                                "witness": _claim_witness(probe, model, old_w, ov, nv),
                                "note": "A symbolic counterexample violates the compatibility promise."}
        return {**base_result, "status": "holds", "method": "symbolic",
                "note": "Proved for every input accepted by the previous version's precondition."}
    except _CantTell as error:
        return {**base_result, "status": "unknown", "method": "symbolic", "note": error.reason}


def check_compared_with(source: str, *, folder=None, name=None, read=None) -> list[dict]:
    blocks = parse_compared_with(source)
    if not blocks:
        return []
    if folder is None:
        raise EnglishError('A project folder is needed to resolve a "Compared with" file safely.',
                           stage="compile", teach="promise_unknown")
    root = Path(folder or Path.cwd()).resolve()
    seen = {}
    _, _, new_compiler = prove_source(strip_compared_with(source), folder=folder, name=name, read=read)
    output = []
    for block in blocks:
        old_path = _resolve_reference(root, block.old_file, read=read)
        if name is not None:
            current_name = Path(name)
            if read is not None:
                current_path = current_name if current_name.is_absolute() else (root / current_name)
            else:
                current_path = current_name.resolve() if current_name.is_absolute() else (root / current_name).resolve()
            if current_path == old_path:
                raise EnglishError(f'"Compared with" refers back to the current file "{old_path.name}".',
                                   stage="compile", teach="promise_unknown")
        old_source = _read_acyclic(old_path, root, seen=seen, read=read)
        _, _, old_compiler = prove_source(strip_compared_with(old_source), folder=old_path.parent,
                                          name=old_path.name, read=read)
        for claim in block.claims:
            old_w, new_w = _workout(old_compiler, claim.previous_workout), _workout(new_compiler, claim.new_workout)
            if old_w is None or new_w is None:
                output.append({"claim": claim.line, "workout": claim.new_workout, "status": "unknown",
                               "method": "symbolic", "note": "The named worked-out value is missing or ambiguous in one version."})
                continue
            if not _role_alignment(claim, old_w, new_w, old_compiler, new_compiler):
                output.append({"claim": claim.line, "workout": claim.new_workout, "status": "unknown",
                               "method": "symbolic", "note": "The versioned values do not have matching role names, types, and order."})
                continue
            output.append(_prove_claim(old_compiler, new_compiler, claim, old_w, new_w))
    return output


def proof_results(source: str, *, folder=None, name=None, read=None, lines=()):
    from .prover import ProofResult

    line_map = {}

    def collect(line):
        line_map.setdefault(line.number, line)
        for child in getattr(line, "children", ()) or ():
            collect(child)

    for line in lines:
        collect(line)
    converted = []
    for result in check_compared_with(source, folder=folder, name=name, read=read):
        status = result["status"]
        message = f'Compatibility promise for "{result["workout"]}" {status}: {result["note"]}'
        witness = result.get("witness")
        if witness:
            inputs = ", ".join(f"{key} = {value}" for key, value in witness.get("inputs", {}).items())
            if witness.get("old_value") is not None and witness.get("new_value") is not None:
                detail = f'previous value {witness["old_value"]}, new value {witness["new_value"]}'
            else:
                detail = witness.get("reason", "the versions differ")
            message += f" Counterexample: {inputs}; {detail}."
        converted.append(ProofResult(
            status=status,
            line=line_map.get(result.get("claim")),
            message=message,
            counterexample=witness,
            teach="promise_broken" if status == "fails" else "promise_unknown",
            is_top_level=True,
        ))
    return converted


def compare_pinned_baseline(old_source, new_source, baseline_pin, *, old_folder=None,
                            new_folder=None, samples=500, seed=0):
    """Verify the prior AST pin before reporting a behavioral comparison."""
    from ._chapter_pin import parse_pin
    from .describe import _serialize_lines, compute_ast_sha256, semantic_diff
    from .lexer import read_source

    if isinstance(samples, bool) or not isinstance(samples, int) or samples < 1:
        raise EnglishError('A pinned behavior comparison needs at least one empirical sample.',
                           stage="compile", teach="promise_unknown")

    pin = parse_pin(baseline_pin)
    if pin is None:
        raise EnglishError('A baseline pin is "sha256:" followed by exactly 64 hexadecimal digits.',
                           stage="compile", teach="promise_unknown")
    _, _, old_compiler = prove_source(old_source, folder=old_folder)
    old_hash = compute_ast_sha256(old_source, folder=old_folder, program=old_compiler)
    if old_hash != pin.removeprefix("sha256:"):
        raise EnglishError(
            f'The previous version does not match its pinned AST hash ({pin}).',
            stage="compile", teach="promise_unknown",
        )

    diff = semantic_diff(old_source, new_source, old_folder=old_folder,
                         new_folder=new_folder, samples=samples, seed=seed)
    _, _, new_compiler = prove_source(new_source, folder=new_folder)
    old_coverage = _uncompared_program_hash(old_compiler, _serialize_lines, read_source)
    new_coverage = _uncompared_program_hash(new_compiler, _serialize_lines, read_source)
    compared = diff["compared"]
    changed = comparison_changed(diff)
    empirical_equalities = any(item.get("method") == "empirical"
                               and item.get("status") == "no_difference_found"
                               for item in compared)
    unresolved = (not compared or empirical_equalities
                  or any(item.get("status") not in ("equivalent", "no_difference_found")
                         for item in compared)
                  or old_coverage != new_coverage)
    if changed:
        status = "behavior_changed"
    elif unresolved:
        status = "inconclusive"
    else:
        status = "no_behavior_change_found"
    return {
        "status": status,
        "baseline_pin": pin,
        "baseline_ast_sha256": "sha256:" + old_hash,
        "baseline_verified": True,
        "uncompared_source_unchanged": old_coverage == new_coverage,
        "behavior": diff,
        "note": {
            "behavior_changed": "The pinned baseline is intact; the comparison found a behavior or interface change.",
            "no_behavior_change_found": "The pinned baseline is intact; no change was found in the comparison scope.",
            "inconclusive": "The pinned baseline is intact; some behavior was not compared conclusively.",
        }[status],
    }


def comparison_changed(diff):
    return (any(item.get("status") == "changed" for item in diff.get("compared", []))
            or bool(diff.get("added_values") or diff.get("removed_values")
                    or diff.get("added_verbs") or diff.get("removed_verbs")
                    or diff.get("signature_changes") or diff.get("broken_promises")
                    or diff.get("unstated_promises") or diff.get("description_changes")))


def _uncompared_program_hash(compiler, serialize_lines, read_source):
    roots = {}
    for _, workout in compiler.workouts.every():
        if workout.unit is not None and not getattr(workout.line, "library", None):
            roots.setdefault(id(workout.unit), set()).add(workout.line.number)
    for _, proc in compiler.procs.every():
        for shape in proc.shapes:
            if shape.unit is not None and not getattr(shape.line, "library", None):
                roots.setdefault(id(shape.unit), set()).add(shape.line.number)

    units = []
    seen = set()
    candidates = [getattr(compiler, "main", None), *getattr(compiler, "chapters", {}).values(),
                  *getattr(compiler, "constitutions", ())]
    for unit in candidates:
        if unit is None or id(unit) in seen:
            continue
        seen.add(id(unit))
        source = getattr(unit, "source", None)
        if source is None:
            continue
        label = "<main>" if unit is compiler.main else (getattr(unit, "file", None)
                                                        or getattr(unit, "name", None) or "<chapter>")
        removed = roots.get(id(unit), set())

        def keep(lines):
            kept = []
            for line in lines:
                if line.number in removed:
                    continue
                if line.children:
                    from copy import copy
                    line = copy(line)
                    line.children = keep(line.children)
                kept.append(line)
            return kept

        chunks = [f"FILE:{label}"]
        serialize_lines(keep(read_source(source)), chunks)
        units.append((label, "\n".join(chunks)))
    payload = "\n".join(text for _, text in sorted(units)).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()
