from __future__ import annotations

from collections import deque
from fractions import Fraction
import re

from . import EnglishError, compile_source
from .prover import SBin, SBool, SCmp, SConst, SIf, SNot, SReturn, SVar, Verifier, _CantTell


_RULES = (
    "x + 0 = x", "0 + x = x", "x - 0 = x", "x * 1 = x", "1 * x = x",
)


def _term_key(node):
    if isinstance(node, SVar):
        return ("var", node.slot, node.name, node.type_)
    if isinstance(node, SConst):
        return ("const", node.value, node.type_)
    if isinstance(node, SBin):
        return (node.op, _term_key(node.left), _term_key(node.right), node.type_)
    raise TypeError("outside the exact arithmetic fragment")


def _term_size(node):
    if isinstance(node, SBin):
        return 1 + _term_size(node.left) + _term_size(node.right)
    return 1


def _is_number_leaf(node):
    return ((isinstance(node, SVar) and node.type_ == "number") or
            (isinstance(node, SConst) and node.type_ == "number" and
             isinstance(node.value, (int, Fraction)) and
             Fraction(node.value).denominator == 1))


def _supported_tree(node, parameter_slots):
    if isinstance(node, SVar):
        return node.type_ == "number" and node.slot in parameter_slots
    if isinstance(node, SConst):
        return _is_number_leaf(node)
    if isinstance(node, SBin):
        return (node.type_ == "number" and node.op in {"+", "-", "*"} and
                _supported_tree(node.left, parameter_slots) and
                _supported_tree(node.right, parameter_slots))
    return False


def _rewrite_once(node):
    if not isinstance(node, SBin) or node.type_ != "number":
        return
    for side in ("left", "right"):
        child = getattr(node, side)
        for replacement in _rewrite_once(child) or ():
            yield SBin(node.op,
                       replacement if side == "left" else node.left,
                       replacement if side == "right" else node.right,
                       node.type_)
    left, right = node.left, node.right
    left_zero = isinstance(left, SConst) and left.value == 0 and left.type_ == "number"
    right_zero = isinstance(right, SConst) and right.value == 0 and right.type_ == "number"
    left_one = isinstance(left, SConst) and left.value == 1 and left.type_ == "number"
    right_one = isinstance(right, SConst) and right.value == 1 and right.type_ == "number"
    if node.op == "+":
        if right_zero and _is_number_leaf(left):
            yield left
        if left_zero and _is_number_leaf(right):
            yield right
    elif node.op == "-" and right_zero and _is_number_leaf(left):
        yield left
    elif node.op == "*":
        if right_one and _is_number_leaf(left):
            yield left
        if left_one and _is_number_leaf(right):
            yield right


def _bounded_equivalents(root, budget):
    seen = {_term_key(root): root}
    todo = deque([root])
    truncated = False
    while todo:
        current = todo.popleft()
        for nxt in _rewrite_once(current) or ():
            key = _term_key(nxt)
            if key in seen:
                continue
            if len(seen) >= budget:
                truncated = True
                todo.clear()
                break
            seen[key] = nxt
            todo.append(nxt)
    ordered = sorted(seen.values(), key=lambda item: (_term_size(item), repr(_term_key(item))))
    return ordered, truncated


def _render(node):
    if isinstance(node, SVar):
        if not re.fullmatch(r"[a-z][a-z0-9_]*", node.name):
            return "the " + node.name
        return node.name
    if isinstance(node, SConst):
        value = Fraction(node.value)
        if value.denominator != 1:
            raise ValueError("fractional literals are outside the renderable subset")
        return str(value.numerator)
    if isinstance(node, SBin) and node.op in {"+", "-", "*"}:
        return f"({_render(node.left)} {node.op} {_render(node.right)})"
    raise ValueError("outside the renderable exact arithmetic subset")


def _replace_answer_line(source, line_number, rendered):
    lines = source.splitlines(keepends=True)
    index = line_number - 1
    if index < 0 or index >= len(lines):
        raise ValueError("return line is outside source")
    original = lines[index]
    if original.endswith("\r\n"):
        body, ending = original[:-2], "\r\n"
    elif original.endswith(("\n", "\r")):
        body, ending = original[:-1], original[-1]
    else:
        body, ending = original, ""
    match = re.match(r"^(\s*The answer is\s+)(.*)$", body, re.IGNORECASE)
    if not match:
        raise ValueError("return line is not a plain 'The answer is' statement")
    prefix, remainder = match.groups()
    tail = re.match(r"^(.*?)(\.\s*(?:#.*)?)$", remainder)
    if not tail:
        raise ValueError("return line has no final sentence period")
    suffix = tail.group(2)
    lines[index] = prefix + rendered + suffix + ending
    return "".join(lines)


def _eligible(workout, main_unit):
    if workout.unit is not main_unit:
        return "definition is not in the main source file"
    if workout.type != "number":
        return "result is not a number"
    if workout.asks:
        return "definition asks a model"
    if any(getattr(param, "type", None) != "number" for param in workout.params):
        return "every role must have type number"
    if len(workout.sym_body) != 1 or not isinstance(workout.sym_body[0], SReturn):
        return "body is not exactly one returning statement"
    answer = workout.sym_body[0]
    parameter_slots = {param.name for param in workout.params}
    if not _supported_tree(answer.expr, parameter_slots):
        return "return expression is outside the bounded arithmetic subset"
    try:
        _term_key(answer.expr)
        _render(answer.expr)
    except (TypeError, ValueError, ZeroDivisionError):
        return "return expression is outside the bounded arithmetic subset"
    if answer.is_stop:
        return "return is a stop rather than a value"
    return None


def _supported_condition(node, parameter_slots):
    if isinstance(node, SCmp):
        return (node.op in {"<", "<=", ">", ">=", "==", "!="} and
                _supported_tree(node.left, parameter_slots) and
                _supported_tree(node.right, parameter_slots))
    if isinstance(node, SBool):
        return node.op in {"and", "or"} and all(
            _supported_condition(part, parameter_slots) for part in node.parts)
    if isinstance(node, SNot):
        return _supported_condition(node.inner, parameter_slots)
    return False


def _branch_candidate(source, workout, compiler):
    main_unit = compiler.main
    if workout.unit is not main_unit or workout.type != "number" or workout.asks:
        return None, "definition is not a pure numeric function in the main source file"
    if any(getattr(param, "type", None) != "number" for param in workout.params):
        return None, "every role must have type number"
    if workout.pre_sym is not None or getattr(workout, "pre_clauses", ()):
        return None, "preconditions are outside the bounded branch-pruning subset"
    if len(workout.sym_body) != 1 or not isinstance(workout.sym_body[0], SIf):
        return None, "body is not exactly one conditional"
    conditional = workout.sym_body[0]
    if len(conditional.branches) != 1 or len(conditional.else_steps) != 1:
        return None, "conditional must have one If branch and one Otherwise branch"
    cond, yes_steps = conditional.branches[0]
    no_steps = conditional.else_steps
    if (not _supported_condition(cond, {param.name for param in workout.params}) or
            len(yes_steps) != 1 or len(no_steps) != 1 or
            not isinstance(yes_steps[0], SReturn) or not isinstance(no_steps[0], SReturn)):
        return None, "condition and both branches must be pure, supported numeric returns"
    yes_return, no_return = yes_steps[0], no_steps[0]
    if yes_return.is_stop or no_return.is_stop:
        return None, "stop branches are outside the bounded branch-pruning subset"
    if not (_supported_tree(yes_return.expr, {p.name for p in workout.params}) and
            _supported_tree(no_return.expr, {p.name for p in workout.params})):
        return None, "branch return is outside the bounded arithmetic subset"
    try:
        _render(yes_return.expr)
        _render(no_return.expr)
    except (TypeError, ValueError, ZeroDivisionError):
        return None, "branch return is outside the renderable exact arithmetic subset"

    repeated = _term_key(yes_return.expr) == _term_key(no_return.expr)
    if repeated:
        chosen = yes_return
    else:
        verifier = Verifier(compiler, check_rules=False)
        states = verifier._init_role_states(workout.params, None, None)
        try:
            yes_reachable = False
            no_reachable = False
            for state in states:
                if not state.check_sat()[0]:
                    continue
                yes_reachable |= bool(verifier._split_cond(cond, True, state.copy()))
                no_reachable |= bool(verifier._split_cond(cond, False, state.copy()))
        except _CantTell:
            return None, "the existing path prover cannot decide this condition"
        if yes_reachable == no_reachable:
            return None, "the path prover did not establish exactly one unreachable branch"
        chosen = no_return if not yes_reachable else yes_return
    source_lines = source.splitlines(keepends=True)
    first = conditional.line.number - 1
    last = no_return.line.number
    if first < 0 or last > len(source_lines) or first >= last:
        return None, "conditional source span is outside the source file"
    block = source_lines[first:last]
    header_match = re.match(r"^(\s*)If\b.*:\s*(?:#.*)?(?:\r?\n)?$", block[0], re.IGNORECASE)
    if not header_match:
        return None, "conditional source does not have a supported If header"
    indent = header_match.group(1)
    otherwise_indexes = [i for i, line in enumerate(block)
                         if re.match(r"^\s*Otherwise\s*:\s*(?:#.*)?(?:\r?\n)?$", line, re.IGNORECASE)]
    if len(otherwise_indexes) != 1:
        return None, "conditional source does not have one plain Otherwise header"
    otherwise_index = otherwise_indexes[0]
    yes_line = yes_return.line.number - 1
    no_line = no_return.line.number - 1
    if (yes_line <= first or no_line <= yes_line or no_line >= last or
            otherwise_index <= yes_line - first or otherwise_index >= no_line - first):
        return None, "conditional source layout is outside the supported shape"
    for index, line in enumerate(block):
        if index in (0, yes_line - first, otherwise_index, no_line - first):
            continue
        if line.strip():
            return None, "comments or additional sentences in conditional branches are preserved"
    try:
        chosen_text = _replace_answer_line(source, chosen.line.number, _render(chosen.expr))
    except ValueError as error:
        return None, str(error)
    chosen_line = chosen_text.splitlines(keepends=True)[chosen.line.number - 1]
    if chosen_line.endswith("\r\n"):
        ending = "\r\n"
    elif chosen_line.endswith(("\n", "\r")):
        ending = chosen_line[-1]
    else:
        ending = ""
    replacement = indent + chosen_line.lstrip(" \t").rstrip("\r\n") + ending
    return "".join(source_lines[:first] + [replacement] + source_lines[last:]), None


def simplify_report(source, *, folder=None, name=None, budget=256):
    if not isinstance(source, str):
        raise ValueError("simplification input must be source text")
    if len(source.encode("utf-8")) > 1_000_000:
        raise ValueError("simplification input exceeds the 1,000,000-byte limit")
    if not isinstance(budget, int) or isinstance(budget, bool) or not 1 <= budget <= 4096:
        raise ValueError("simplification search budget must be from 1 through 4096")
    from ._book_imports import import_groups, lower_import
    if any(import_groups(lower_import(line)) for line in source.splitlines()):
        raise ValueError("simplification report refuses chapter imports; use a self-contained source file")
    program = compile_source(source, folder=folder, name=name)
    from .describe import semantic_diff

    report = {
        "status": "read_only_report",
        "method": "bounded_exact_identity_search_plus_symbolic_behavior_diff",
        "search_budget": budget,
        "rules": list(_RULES),
        "rewrites_source": False,
        "finite_samples_used": False,
        "finite_sample_cases_run": 0,
        "scope": "Pure numeric To work out definitions with numeric roles: one-return bodies use a bounded arithmetic identity search; one-If/Otherwise bodies may remove duplicate pure returns or a branch proved unreachable, and a symbolic behavior diff must prove the replacement equivalent.",
        "limitations": [
            "This searches a finite rule closure; it does not find a globally smallest program.",
            "Unsupported definitions are skipped. Stateful verbs, effects, calls, loops, preconditions, unsupported conditions, division, and proof-changing edits are outside this fragment.",
            "A candidate is shown only when the existing symbolic diff proves the matching function equivalent and reports no broken promise.",
            "This does not upgrade unknown or failed obligations into proofs.",
            "The result is a review suggestion, never an automatic rewrite or proof of arbitrary application equivalence.",
        ],
        "functions": [],
    }
    workouts = [w for _, w in program.compiler.workouts.every()
                if w.unit is program.compiler.main and not getattr(w.line, "library", None)]
    for workout in sorted(workouts, key=lambda item: item.name):
        reason = _eligible(workout, program.compiler.main)
        if reason:
            if reason == "body is not exactly one returning statement":
                branch_source, branch_reason = _branch_candidate(source, workout, program.compiler)
                if branch_source is not None:
                    try:
                        diff = semantic_diff(source, branch_source, old_folder=folder,
                                             new_folder=folder, samples=1, seed=0)
                    except EnglishError as error:
                        branch_reason = f"candidate could not be compiled ({error.message})"
                    else:
                        empirical_checks = [item for item in diff.get("compared", ())
                                            if item.get("method") == "empirical"]
                        report["finite_sample_cases_run"] += sum(
                            item.get("samples_run", 0) for item in empirical_checks)
                        report["finite_samples_used"] = report["finite_sample_cases_run"] > 0
                        comparison = next((item for item in diff.get("compared", ())
                                           if item.get("kind") == "workout" and
                                           item.get("name") == workout.name), None)
                        if (comparison and comparison.get("status") == "equivalent" and
                                comparison.get("method") == "symbolic" and
                                not diff.get("broken_promises") and not diff.get("unstated_promises") and
                                not diff.get("signature_changes")):
                            repeated = (_term_key(workout.sym_body[0].branches[0][1][0].expr) ==
                                        _term_key(workout.sym_body[0].else_steps[0].expr))
                            original_lines = source.splitlines()
                            candidate_lines = branch_source.splitlines()
                            differing = next((i for i, (old, new) in enumerate(
                                zip(original_lines, candidate_lines)) if old != new), 0)
                            report["functions"].append({
                                "name": workout.name,
                                "status": "candidate",
                                "before": original_lines[differing].strip(),
                                "proposed": candidate_lines[differing].strip(),
                                "verification": "symbolically_proved_by_existing_behavior_diff",
                                "proof_note": comparison.get("note"),
                                "broken_promises": [],
                                "obligation_note": ("Both branches return the same pure expression; symbolic behavior diff checked the proposed source and reported no broken promise."
                                                    if repeated else
                                                    "Unreachable branch proven by the existing path solver; symbolic behavior diff checked the proposed source and reported no broken promise."),
                                "candidate_checks": 1,
                                "transformation": ("proved_repeated_branch_removed" if repeated else
                                                    "proved_unreachable_branch_removed"),
                                "source_preview": branch_source,
                            })
                            continue
                        branch_reason = (comparison.get("note") if comparison else
                                         "the behavior comparison could not prove this function equivalent")
                        if diff.get("broken_promises"):
                            branch_reason = "candidate broke a previously proved promise"
                        elif diff.get("signature_changes"):
                            branch_reason = "candidate changed a function signature"
                if branch_source is None and branch_reason:
                    report["functions"].append({"name": workout.name, "status": "skipped",
                                                 "reason": branch_reason})
                else:
                    report["functions"].append({"name": workout.name,
                                                 "status": "no_proved_candidate",
                                                 "candidate_checks": 1,
                                                 "reason": branch_reason or
                                                 "the branch candidate did not pass symbolic equivalence checks"})
                continue
            report["functions"].append({"name": workout.name, "status": "skipped", "reason": reason})
            continue
        answer = workout.sym_body[0]
        original_expr = _render(answer.expr)
        try:
            _replace_answer_line(source, answer.line.number, original_expr)
        except ValueError as error:
            report["functions"].append({"name": workout.name, "status": "skipped",
                                       "reason": str(error)})
            continue
        equivalents, truncated = _bounded_equivalents(answer.expr, budget)
        smaller = [expr for expr in equivalents if _term_size(expr) < _term_size(answer.expr)]
        accepted = None
        attempted = 0
        refusal = None
        for expr in smaller:
            candidate_expr = _render(expr)
            try:
                candidate_source = _replace_answer_line(source, answer.line.number, candidate_expr)
            except ValueError as error:
                refusal = str(error)
                continue
            attempted += 1
            try:
                diff = semantic_diff(source, candidate_source, old_folder=folder, new_folder=folder,
                                     samples=1, seed=0)
            except EnglishError as error:
                refusal = f"candidate could not be compiled ({error.message})"
                continue
            empirical_checks = [item for item in diff.get("compared", ())
                                if item.get("method") == "empirical"]
            report["finite_sample_cases_run"] += sum(item.get("samples_run", 0) for item in empirical_checks)
            report["finite_samples_used"] = report["finite_sample_cases_run"] > 0
            comparison = next((item for item in diff.get("compared", ())
                               if item.get("kind") == "workout" and item.get("name") == workout.name), None)
            if (comparison and comparison.get("status") == "equivalent" and
                    comparison.get("method") == "symbolic" and
                    not diff.get("broken_promises") and not diff.get("unstated_promises") and not diff.get("signature_changes")):
                accepted = {
                    "before": answer.line.text.strip(),
                    "proposed": candidate_source.splitlines()[answer.line.number - 1].strip(),
                    "expression_before": original_expr,
                    "expression_proposed": candidate_expr,
                    "verification": "symbolically_proved_by_existing_behavior_diff",
                    "proof_note": comparison.get("note"),
                    "broken_promises": [],
                    "obligation_note": "No previously proved promise was reported broken; unknown or failed obligations remain unknown or failed.",
                    "candidate_checks": attempted,
                }
                break
            refusal = (comparison.get("note") if comparison else
                       "the behavior comparison could not prove this function equivalent")
        if accepted:
            report["functions"].append({"name": workout.name, "status": "candidate", **accepted,
                                       "search_truncated": truncated})
        elif smaller:
            report["functions"].append({"name": workout.name, "status": "no_proved_candidate",
                                       "expression": original_expr,
                                       "candidate_checks": attempted,
                                       "search_truncated": truncated,
                                       "reason": refusal or "no candidate passed the symbolic behavior and promise checks"})
        else:
            status = "search_truncated" if truncated else "already_minimal_under_rules"
            report["functions"].append({"name": workout.name, "status": status,
                                       "expression": original_expr,
                                       "search_truncated": truncated})
    return report


def format_report(report):
    sample_note = (f"{report.get('finite_sample_cases_run', 0)} finite comparison sample(s) were run outside candidate proofs; samples never establish equivalence."
                   if report.get("finite_samples_used") else "No finite samples were used.")
    lines = ["Read-only simplification report", "No source was changed.", sample_note, ""]
    for item in report["functions"]:
        name = item["name"]
        status = item["status"]
        if status == "candidate":
            transformation = item.get("transformation")
            detail = ("proved unreachable branch removed" if transformation == "proved_unreachable_branch_removed"
                      else "duplicate pure branch removed" if transformation == "proved_repeated_branch_removed"
                      else "symbolic behavior diff proved equivalence")
            lines.extend([f"{name}: candidate; {detail}.",
                          f"  Before: {item['before']}", f"  Review: {item['proposed']}",
                          f"  Obligations: {item['obligation_note']}", ""])
        elif status == "skipped":
            lines.append(f"{name}: skipped ({item['reason']}).")
        elif status == "no_proved_candidate":
            lines.append(f"{name}: no candidate proved ({item['reason']}).")
        elif status == "search_truncated":
            lines.append(f"{name}: search budget reached before minimality under the bounded identities could be determined.")
        else:
            lines.append(f"{name}: no shorter result under the bounded identities.")
    lines.extend(["", "This bounded search does not establish global minimality or equivalence outside the checked returning expression and promises."])
    return "\n".join(lines)
