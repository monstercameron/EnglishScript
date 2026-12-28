from __future__ import annotations

from dataclasses import dataclass, fields as dc_fields, is_dataclass
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
import hashlib
import math
import re
import textwrap
from typing import Callable


@dataclass(frozen=True)
class SealedContract:
    verb_id: str
    contract_sha256: str
    params: tuple[tuple[str, str, str], ...]
    return_type: str | None
    pre_texts: tuple[str, ...]
    post_texts: tuple[str, ...]
    changes_only: tuple[str, ...]
    never_fails: bool
    allowed_effects: frozenset[str]
    depends_only_on: frozenset[str] | None


@dataclass(frozen=True)
class VerifiedImpl:
    verb_id: str
    contract_sha256: str
    candidate_sha256: str
    source: str
    compiled_body: object
    proof_summary: dict
    backend: str


@dataclass
class VerbSlot:
    verb_id: str
    sealed_contract: SealedContract
    revisions: dict[int, dict]
    active_rev: int


@dataclass(frozen=True)
class VerifiedCalculation:
    calc_sha256: str
    source: str
    inputs: tuple[tuple[str, str], ...]
    return_type: str
    evaluator: Callable[[dict[str, object]], object]
    proof_summary: dict


_WORKOUT_PREPS = (
    "of", "with", "for", "from", "by", "on", "at", "to", "about",
    "over", "under", "into", "onto", "against", "through", "toward",
    "towards", "upon", "as",
)

_RELEASE_RE = re.compile(r"\brelease\b.+\bas\s+public\b", re.IGNORECASE)

_SMUGGLED_HEAD_RE = re.compile(
    r"^\s*(?:"
    r"this\s+(?:verb|value)\s+(?:works|changes|may|produces|never|uses|asks|writes|only|does)\b"
    r"|by\s+the\s+end\b"
    r"|on\s+(?:success|failure)\b"
    r"|each\s+recursive\s+call\b"
    r"|the\s+answer\s+depends\s+only\s+on\b"
    r"|to\s+"
    r"|use\s+the\s+"
    r")",
    re.IGNORECASE,
)

_BARE_SENTENCE_START_RE = re.compile(
    r"^(?:the\s+answer\s+is\b|choose\s+the\s+answer\b|if\b|let\b|set\b|depending\s+on\b|otherwise\b|while\b|repeat\b|for\s+each\b|try\b|fail\b|stop\b|say\b|ask\b|judge\b|release\b)",
    re.IGNORECASE,
)

_CONST_HEADER_RE = re.compile(r"^\s*this\s+chapter\s+is\s+a\s+constitution\s*\.\s*$", re.IGNORECASE)
_NO_MODEL_MAY_RE = re.compile(r"^\s*no\s+model\s+may\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_NOBODY_MAY_RE = re.compile(r"^\s*nobody\s+may\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_ONLY_MAY_RE = re.compile(r"^\s*only\s+(.+?)\s+may\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_BEGINS_AS_RE = re.compile(r"^\s*(?:an?|the)\s+(.+?)\s+begins\s+as\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_MAY_MOVE_RE = re.compile(r"^\s*(?:an?|the)\s+(.+?)\s+may\s+move\s+from\s+(.+?)\s+to\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_NEVER_REVEAL_RE = re.compile(r"^\s*(.+?)\s+may\s+never\s+reveal\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_DEPENDS_ONLY_RE = re.compile(r"^\s*(.+?)\s+depends\s+only\s+on\s+(.+?)\s*\.\s*$", re.IGNORECASE)
_VERSION_HEADER_RE = re.compile(r"^\s*EnglishScript\s+\d+\.\d+\.\s*$")
_PROC_HEADER_RE = re.compile(r"^\s*To\s+(.+)$", re.IGNORECASE)
_CONTRACT_LAW_RE = re.compile(
    r"^\s+(?:This\s+(?:verb|value)\s+(?:works\s+only\s+when|changes\s+(?:only|nothing)|never\s+fails|may\s+be\s+rewritten|provides\s+verified\s+evidence|spends|needs|depends\s+only\s+on)|By\s+the\s+end\b|On\s+(?:success|failure)\b|Each\s+recursive\s+call\s+uses\s+a\s+smaller\b)",
    re.IGNORECASE,
)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _article(word: str) -> str:
    from .compiler import article
    return article(word)


def _format_type(type_name: str) -> str:
    cleaned = type_name.strip()
    if cleaned.endswith("?"):
        return f"{cleaned[:-1]}, if any"
    return cleaned


def _clean_clause(text: str, prefixes: tuple[str, ...]) -> str:
    s = text.strip()
    low = s.lower()
    for pref in prefixes:
        if low.startswith(pref):
            s = s[len(pref):].strip()
            low = s.lower()
            break
    if s.endswith("."):
        s = s[:-1].strip()
    return s


def _normalize_bound(param_name: str, raw_bound: str) -> str:
    cleaned = _clean_clause(
        raw_bound,
        ("this value works only when ", "this verb works only when "),
    )
    if not cleaned:
        return ""
    low = cleaned.lower()
    pname = param_name.strip().lower()
    if low.startswith(f"the {pname} ") or low.startswith(f"{pname} "):
        return cleaned
    if re.match(r"^(?:is|are|has|have|does|do|can|cannot|was|were)\b", low):
        return f"the {param_name.strip()} {cleaned}"
    return f"the {param_name.strip()} is {cleaned}"


def _contains_declassification(text: str) -> bool:
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith("("):
            continue
        if _RELEASE_RE.search(stripped):
            return True
    return False


def _find_smuggled_head(text: str) -> str | None:
    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped:
            continue
        if _SMUGGLED_HEAD_RE.match(stripped):
            return stripped
    return None


class RewriteRefusal(str):
    def __new__(cls, error):
        said = super().__new__(cls, error.message)
        said.error = error
        return said


def _indent_body(body_text: str, spaces: int = 2) -> list[str]:
    dedented = textwrap.dedent(body_text).strip("\r\n")
    prefix = " " * spaces
    out = []
    for raw_line in dedented.splitlines():
        if raw_line.strip():
            out.append(prefix + raw_line.rstrip())
    return out


def _prepare_calculation_body(source: str) -> list[str]:
    dedented = textwrap.dedent(source).strip()
    if not dedented:
        return []
    lines = [ln.rstrip() for ln in dedented.splitlines() if ln.strip()]
    if len(lines) == 1:
        only = lines[0].strip()
        if not _BARE_SENTENCE_START_RE.match(only) and not only.endswith(":"):
            if only.endswith("."):
                only = only[:-1].strip()
            return [f"  The answer is {only}."]
    return _indent_body(dedented, 2)


def _walk_sym_nodes(root):
    stack = [root]
    visited = set()
    while stack:
        node = stack.pop()
        if node is None:
            continue
        nid = id(node)
        if nid in visited:
            continue
        if isinstance(node, (tuple, list, set, frozenset)):
            visited.add(nid)
            stack.extend(node)
            continue
        if isinstance(node, dict):
            visited.add(nid)
            stack.extend(node.values())
            continue
        if is_dataclass(node):
            cls_name = type(node).__name__
            if cls_name in ("Proc", "Workout", "Line", "Kind", "ChoiceSet", "Unit", "Param", "Refinement"):
                continue
            visited.add(nid)
            yield node
            for f in dc_fields(node):
                stack.append(getattr(node, f.name))


def _check_pure_calculation(workout, compiler) -> str | None:
    from .prover import (
        SAsk,
        SAssign,
        SAtomic,
        SAugAssign,
        SCall,
        SCreate,
        SDrawChance,
        SDrawInt,
        SIndirectCall,
        SJudge,
        SLoop,
        SMutate,
        SPick,
        SRemove,
        SSeedRandom,
        SSetAdj,
        SShuffle,
        SWorkout,
    )

    if getattr(compiler, "declassifications", ()):
        return "A verified calculation may not release private data as public."
    if workout.asks:
        return "A verified calculation may not ask a model or a judge."
    if workout.direct_effects or workout.actual_effects:
        return "A verified calculation may not produce external effects."
    if workout.direct_reads_external is not None or workout.actual_reads_external is not None:
        return "A verified calculation may not read external sources."
    if getattr(workout, "effects", None) is not None:
        if workout.effects.changes:
            return "A verified calculation may not change outside state."
        for key, _ in workout.effects.reads:
            if key[0] in ("things", "library", "file"):
                return "A verified calculation may not read world collections or outside libraries."

    visited_workouts = {workout.name}
    queue = [workout]
    while queue:
        cur = queue.pop()
        for node in _walk_sym_nodes(getattr(cur, "sym_body", ())):
            if isinstance(node, SLoop):
                return "A verified calculation may not contain loops."
            if isinstance(node, (SCall, SIndirectCall)):
                return "A verified calculation may not call outside verbs."
            if isinstance(node, (SJudge, SAsk)):
                return "A verified calculation may not ask a model or a judge."
            if isinstance(node, (SCreate, SRemove, SMutate, SSetAdj, SAtomic)):
                return "A verified calculation may not change outside state."
            if isinstance(node, (SSeedRandom, SDrawInt, SDrawChance, SPick, SShuffle)):
                return "A verified calculation must be deterministic and may not use randomness."
            if isinstance(node, (SAssign, SAugAssign)) and getattr(node, "kind", "var") != "var":
                return "A verified calculation may not modify properties of things."
            if isinstance(node, SWorkout):
                callee = node.workout
                if callee is None:
                    return "A verified calculation may not call an unknown value."
                if callee.name == workout.name or callee.name in visited_workouts:
                    return "A verified calculation may not use recursion."
                if callee.asks or callee.direct_effects or callee.actual_effects:
                    return "A verified calculation may not call a value with external effects."
                if callee.direct_reads_external is not None or callee.actual_reads_external is not None:
                    return "A verified calculation may not call a value that reads external sources."
                visited_workouts.add(callee.name)
                queue.append(callee)
    return None


def _extract_input_specs(inputs: list) -> tuple[list[tuple[str, str, list[str]]], str | None]:
    parsed = []
    seen = set()
    for item in inputs:
        if isinstance(item, dict):
            name = str(item.get("name", "")).strip()
            typ = str(item.get("type") or item.get("type_") or "number").strip()
            raw_b = (
                item.get("bound")
                if "bound" in item
                else item.get("bounds")
                if "bounds" in item
                else item.get("constraint")
                if "constraint" in item
                else item.get("condition")
                if "condition" in item
                else item.get("pre")
            )
            bounds = []
            if isinstance(raw_b, str) and raw_b.strip():
                bounds.append(raw_b.strip())
            elif isinstance(raw_b, (list, tuple)):
                bounds.extend(str(b).strip() for b in raw_b if str(b).strip())
        elif isinstance(item, (tuple, list)) and len(item) >= 2:
            name = str(item[0]).strip()
            typ = str(item[1]).strip()
            bounds = []
            if len(item) >= 3 and item[2]:
                if isinstance(item[2], str):
                    bounds.append(item[2].strip())
                elif isinstance(item[2], (list, tuple)):
                    bounds.extend(str(b).strip() for b in item[2] if str(b).strip())
        else:
            return [], "Each calculation input must name a parameter and its kind of value."
        if not name:
            return [], "Every calculation input needs a name."
        low = name.lower()
        if low in seen:
            return [], f'The input "{name}" is listed more than once.'
        seen.add(low)
        parsed.append((name, typ, bounds))
    return parsed, None


def _coerce_runtime_value(value, type_name: str, currencies: dict, compiler=None):
    optional = type_name.endswith("?")
    base_type = type_name[:-1] if optional else type_name
    if value is None:
        if optional:
            return None
        raise ValueError(f'A value of type "{base_type}" cannot be empty.')
    refinement = getattr(compiler, "refinements", {}).get(base_type)
    if refinement is not None:
        checked = _coerce_runtime_value(value, refinement.base_type, currencies, compiler)
        if refinement.check is None or not refinement.check(checked):
            raise ValueError(f'The value does not satisfy the rules for "{base_type}".')
        return checked
    if base_type in ("number", "money", "percent", "time") or base_type in currencies:
        if isinstance(value, bool):
            raise ValueError("A yes or no value cannot be used where a number is needed.")
        if isinstance(value, Fraction):
            return value
        if isinstance(value, int):
            return Fraction(value)
        if isinstance(value, Decimal):
            if not value.is_finite():
                raise ValueError("A finite numeric value is required.")
            return Fraction(value)
        if isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError("A finite numeric value is required.")
            return Fraction(str(value))
        raise ValueError("An exact numeric value is required.")
    if base_type == "yes or no":
        if isinstance(value, bool):
            return value
        raise ValueError('A yes or no value must be a Python boolean.')
    if base_type == "text":
        if isinstance(value, str):
            return value
        raise ValueError("A text value must be a string.")
    if base_type == "date":
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        raise ValueError("A date value must be a calendar date (datetime.date).")
    if base_type in getattr(compiler, "kinds", {}):
        from .runtime import Thing

        if isinstance(value, Thing) and value.kind == base_type and not value.removed:
            return value
        raise ValueError(f'A value of type "{base_type}" must be one that is still there.')
    choice_set = getattr(compiler, "choice_sets", {}).get(base_type) if compiler is not None else None
    if choice_set is not None:
        if not isinstance(value, str):
            raise ValueError(f'A value of type "{base_type}" must name one of its choices.')
        if getattr(choice_set, "payloads", {}):
            raise ValueError(f'Choice type "{base_type}" has structured values that cannot be supplied here.')
        displays = list(choice_set.displays or ())
        tokens = list(choice_set.choices or ())
        for index, display in enumerate(displays):
            token = tokens[index] if index < len(tokens) else display
            if value.strip().casefold() in {str(display).strip().casefold(), str(token).strip().casefold()}:
                return display
        raise ValueError(f'"{value}" is not one of the choices for "{base_type}".')
    raise ValueError(f'Values of type "{base_type}" are not supported as host inputs.')


def _format_proof_failure(results: list, source_lines: tuple[str, ...] = ()) -> str:
    messages = []
    for res in results:
        if res.status == "holds":
            continue
        msg = (res.message or "").strip()
        if not msg:
            msg = "This requirement could not be confirmed for every case."
        if res.counterexample and "when " not in msg.lower():
            parts = [f"{k} is {v}" for k, v in res.counterexample.items()]
            if parts:
                msg = f"When {', '.join(parts)}: {msg}"
        reason_sentences = []
        if source_lines:
            for match in re.finditer(r"\bline\s+([0-9]+)\b", msg, re.I):
                idx = int(match.group(1)) - 1
                if 0 <= idx < len(source_lines):
                    candidate_text = source_lines[idx].strip()
                    if candidate_text and candidate_text not in msg and candidate_text not in reason_sentences:
                        reason_sentences.append(candidate_text)
        line_text = getattr(res.line, "text", "").strip() if res.line is not None else ""
        prefix_parts = []
        if line_text and line_text not in msg:
            prefix_parts.append(f'At "{line_text}"')
        if reason_sentences:
            joined = '", "'.join(reason_sentences)
            prefix_parts.append(f'because of "{joined}"')
        if prefix_parts:
            msg = f'{" ".join(prefix_parts)}: {msg}'
        if msg not in messages:
            messages.append(msg)
    if not messages:
        return "Verification did not confirm all required rules."
    return " ".join(messages)


def _build_proof_summary(results: list, backend: str) -> dict:
    obligations = []
    for res in results:
        line_num = getattr(res.line, "number", None) if res.line is not None else None
        obligations.append({
            "line": line_num,
            "status": res.status,
            "message": res.message,
        })
    return {
        "status": "holds",
        "backend": backend,
        "checked": len(obligations),
        "obligations": obligations,
    }


def verify_candidate_calculation(
    source: str,
    inputs: list[dict],
    return_type: str,
    proof_conds: list[str],
    *,
    type_prelude: str = "",
) -> tuple[VerifiedCalculation | None, str | None]:
    if not isinstance(source, str) or not source.strip():
        return None, "The candidate calculation is empty."
    if _contains_declassification(source):
        return None, "A verified calculation may not release private data as public."
    smuggled = _find_smuggled_head(source)
    if smuggled is not None:
        return None, f'A candidate calculation body may not add its own heading or contract line ("{smuggled}").'

    specs, spec_err = _extract_input_specs(inputs)
    if spec_err is not None:
        return None, spec_err
    if len(specs) > len(_WORKOUT_PREPS):
        return None, f"At most {len(_WORKOUT_PREPS)} inputs are supported in a verified calculation."

    body_lines = _prepare_calculation_body(source)
    if not body_lines:
        return None, "The candidate calculation has no steps."

    param_phrases = []
    bound_lines = []
    for idx, (pname, ptype, bounds) in enumerate(specs):
        prep = _WORKOUT_PREPS[idx]
        param_phrases.append(f"{prep} {_article(pname)} ({_format_type(ptype)})")
        for b in bounds:
            cond = _normalize_bound(pname, b)
            if cond:
                bound_lines.append(f"  This value works only when {cond}.")

    header_parts = [f"To work out the candidate ({_format_type(return_type)})"]
    if param_phrases:
        header_parts.append(" ".join(param_phrases))
    heading = " ".join(header_parts) + ":"

    post_lines = []
    for raw_cond in proof_conds:
        cleaned = _clean_clause(
            str(raw_cond),
            ("in every case,", "in every case ", "by the end,", "by the end "),
        )
        if cleaned:
            post_lines.append(f"  By the end, {cleaned}.")

    program_lines = []
    prelude = type_prelude.strip()
    if prelude:
        program_lines.append(prelude)
        program_lines.append("")
    program_lines.append(heading)
    program_lines.extend(bound_lines)
    program_lines.append("  This value never fails.")
    program_lines.extend(post_lines)
    program_lines.extend(body_lines)
    program_source = "\n".join(program_lines) + "\n"

    from .compiler import _Answer, compile_source, prove_source
    from .lexer import EnglishError
    from .runtime import Env, World, no_digit_limit, using_currencies

    try:
        results, _proved_rules, compiler = prove_source(program_source)
    except EnglishError as err:
        return None, err.message

    workout = compiler.workouts.get("candidate")
    if workout is None or workout.body is None:
        return None, "The candidate calculation could not be built."

    purity_err = _check_pure_calculation(workout, compiler)
    if purity_err is not None:
        return None, purity_err

    if not results or any(r.status != "holds" for r in results):
        return None, _format_proof_failure(results)

    try:
        compiled_program = compile_source(program_source)
    except EnglishError as err:
        return None, err.message

    compiled_workout = compiled_program.compiler.workouts.get("candidate")
    if compiled_workout is None or compiled_workout.body is None:
        return None, "The candidate calculation could not be built."

    currencies = dict(compiled_program.compiler.currencies)
    superkinds = {
        k: K.parent
        for k, K in compiled_program.compiler.kinds.items()
        if K.parent is not None
    }
    prelude_steps = tuple(compiled_program.steps)
    workout_params = tuple(compiled_workout.params)
    workout_body = tuple(compiled_workout.body)
    runtime_compiler = compiled_program.compiler

    def evaluator(arg_dict: dict[str, object]) -> object:
        if not isinstance(arg_dict, dict):
            raise ValueError("Inputs must be supplied by name in a mapping.")
        lower_lookup = {str(k).strip().lower(): v for k, v in arg_dict.items()}
        missing = [p.name for p in workout_params if p.name not in arg_dict and p.name not in lower_lookup]
        if missing:
            raise ValueError(f'Missing values for: {", ".join(missing)}.')
        world = World(out=lambda _t: None, ask=lambda _q: None)
        world.currencies = dict(currencies)
        world.superkinds = dict(superkinds)
        with no_digit_limit(), using_currencies(world.currencies):
            for step in prelude_steps:
                step(world.globals)
            frame = Env(world.globals)
            for p in workout_params:
                raw_val = arg_dict[p.name] if p.name in arg_dict else lower_lookup[p.name]
                frame.vars[p.name] = _coerce_runtime_value(raw_val, p.type, world.currencies, runtime_compiler)
            try:
                for step in workout_body:
                    step(frame)
            except _Answer as ans:
                return ans.value
        raise RuntimeError("The verified calculation finished without producing an answer.")

    input_pairs = tuple((pname, ptype) for pname, ptype, _ in specs)
    calc_sha256 = _sha256_text(program_source)
    proof_summary = _build_proof_summary(results, "prover")
    return (
        VerifiedCalculation(
            calc_sha256=calc_sha256,
            source=source,
            inputs=input_pairs,
            return_type=return_type,
            evaluator=evaluator,
            proof_summary=proof_summary,
        ),
        None,
    )


def _normalize_dep_name(dep: str) -> str:
    s = dep.strip().lower()
    if s.startswith("the "):
        s = s[4:].strip()
    return s


def _check_depends_only_on(owner, allowed_deps: frozenset[str]) -> str | None:
    from .prover import SField, SOldField, SOldVar, SVar

    allowed = {_normalize_dep_name(d) for d in allowed_deps}
    role_names = {p.name.lower() for p in owner.params}
    for node in _walk_sym_nodes(getattr(owner, "sym_body", ())):
        if isinstance(node, (SField, SOldField)):
            target = node.target
            if isinstance(target, (SVar, SOldVar)):
                tname = target.slot.lower()
                if tname in role_names:
                    field_key = f"{tname}'s {node.prop.lower()}"
                    if tname not in allowed and field_key not in allowed:
                        return (
                            f'The answer reads "{field_key}", which is not listed in the allowed dependencies.'
                        )
        elif isinstance(node, (SVar, SOldVar)):
            vname = node.slot.lower()
            if vname in role_names:
                prefix = f"{vname}'s "
                has_field_allow = any(a.startswith(prefix) for a in allowed)
                if vname not in allowed and not has_field_allow:
                    return f'The answer reads "{vname}", which is not listed in the allowed dependencies.'
    return None


def _check_rewrite_effects_and_mutations(owner, contract: SealedContract, compiler, is_workout: bool) -> str | None:
    if getattr(compiler, "declassifications", ()):
        return "A candidate rewrite may not release private data as public."
    if is_workout:
        if owner.asks:
            return "A candidate rewrite may not ask a model or a judge."
        if owner.direct_effects or owner.actual_effects:
            return "A candidate rewrite may not produce external effects."
        if owner.direct_reads_external is not None or owner.actual_reads_external is not None:
            return "A candidate rewrite may not read external sources."
        if getattr(owner, "effects", None) is not None and owner.effects.changes:
            return "A candidate rewrite may not change outside state."
    else:
        allowed = contract.allowed_effects
        actual = set(owner.actual_effects.keys())
        disallowed = actual - allowed
        if disallowed:
            return f'A candidate rewrite may not perform disallowed effects: {", ".join(sorted(disallowed))}.'
        if not allowed:
            if owner.actual_reads_external is not None:
                return "A candidate rewrite may not read external sources."
            if owner.actual_waits is not None:
                return "A candidate rewrite may not wait or run concurrently."
            if owner.actual_ends is not None:
                return "A candidate rewrite may not end the program."
        if not contract.changes_only and getattr(owner, "effects", None) is not None:
            boundary = owner.effects.boundary
            scope_locals = set(boundary.names.values()) if boundary is not None else set()
            for key, _, _ in owner.effects.changes:
                if key[0] == "var" and key[1] in scope_locals:
                    continue
                return "A candidate rewrite may not change outside state."
    if contract.depends_only_on is not None:
        dep_err = _check_depends_only_on(owner, contract.depends_only_on)
        if dep_err is not None:
            return dep_err
    return None


def _format_verb_param(prep: str | None, name: str, typ: str) -> str:
    formatted = f"{_article(name)} ({_format_type(typ)})"
    if prep:
        return f"{prep.strip()} {formatted}"
    return formatted


def _escalate_to_lean(program, unknown_results: list) -> tuple[bool, str | None]:
    try:
        from .lean_backend import check_with_lean
    except ImportError:
        return False, None
    try:
        verdicts = check_with_lean(program)
    except Exception:
        return False, None
    if not verdicts:
        return False, None
    if all(getattr(v, "status", None) == "holds" for v in verdicts) and len(verdicts) >= len(unknown_results):
        return True, None
    reasons = [getattr(v, "diagnostic", "") for v in verdicts if getattr(v, "status", None) != "holds"]
    detail = " ".join(r for r in reasons if r).strip()
    return False, detail or None


def verify_candidate_rewrite(
    slot: VerbSlot,
    candidate_source: str,
    *,
    type_prelude: str = "",
    use_lean: bool = False,
) -> tuple[VerifiedImpl | None, str | None]:
    contract = slot.sealed_contract
    if not isinstance(candidate_source, str) or not candidate_source.strip():
        return None, "The candidate rewrite is empty."
    if _contains_declassification(candidate_source):
        return None, "A candidate rewrite may not release private data as public."
    smuggled = _find_smuggled_head(candidate_source)
    if smuggled is not None:
        return None, f'A candidate rewrite may not add its own heading or contract line ("{smuggled}").'

    body_lines = _indent_body(candidate_source, 2)
    if not body_lines:
        return None, "The candidate rewrite has no steps."

    verb_id = slot.verb_id.strip()
    is_workout = verb_id.lower().startswith("workout:")
    if is_workout:
        wname = verb_id.split(":", 1)[1].strip()
        if wname.lower().startswith("the "):
            wname = wname[4:].strip()
        ret_text = _format_type(contract.return_type or "number")
        param_parts = []
        for idx, (prep, pname, ptype) in enumerate(contract.params):
            use_prep = prep if prep else _WORKOUT_PREPS[idx % len(_WORKOUT_PREPS)]
            param_parts.append(_format_verb_param(use_prep, pname, ptype))
        head_pieces = [f"To work out the {wname} ({ret_text})"]
        if param_parts:
            head_pieces.append(" ".join(param_parts))
        heading = " ".join(head_pieces) + ":"
        subject_word = "value"
        lookup_key = wname.lower()
    else:
        param_parts = [_format_verb_param(prep, pname, ptype) for prep, pname, ptype in contract.params]
        head_pieces = [f"To {verb_id}"]
        if param_parts:
            head_pieces.append(" ".join(param_parts))
        heading = " ".join(head_pieces)
        if contract.return_type:
            heading += f", giving ({_format_type(contract.return_type)})"
        heading += ":"
        subject_word = "verb"
        lookup_key = verb_id.lower()

    program_lines = []
    prelude = type_prelude.strip()
    if prelude:
        program_lines.append(prelude)
        program_lines.append("")
    program_lines.append(heading)

    for raw_pre in contract.pre_texts:
        cleaned = _clean_clause(
            str(raw_pre),
            ("this verb works only when ", "this value works only when "),
        )
        if cleaned:
            program_lines.append(f"  This {subject_word} works only when {cleaned}.")

    if not is_workout:
        if not contract.changes_only:
            program_lines.append("  This verb changes nothing.")
        else:
            targets = ", ".join(contract.changes_only[:-1]) + (" and " if len(contract.changes_only) > 1 else "") + contract.changes_only[-1]
            program_lines.append(f"  This verb changes only {targets}.")
        if not contract.allowed_effects:
            program_lines.append("  This verb produces no external effects.")

    program_lines.append(f"  This {subject_word} never fails.")

    for raw_post in contract.post_texts:
        cleaned = _clean_clause(
            str(raw_post),
            ("by the end,", "by the end ", "on success,", "on success "),
        )
        if cleaned:
            program_lines.append(f"  By the end, {cleaned}.")

    program_lines.extend(body_lines)
    program_source = "\n".join(program_lines) + "\n"

    from .compiler import Program, compile_source, prove_source
    from .lexer import EnglishError

    try:
        results, _proved_rules, compiler = prove_source(program_source)
    except EnglishError as err:
        return None, RewriteRefusal(err)

    if is_workout:
        owner = compiler.workouts.get(lookup_key)
    else:
        owner = compiler.procs.get(lookup_key)
        if owner is not None and len(owner.shapes) > 1:
            want_preps = frozenset((prep or None) for prep, _, _ in contract.params)
            owner = next((sh for sh in owner.shapes if sh.prepositions() == want_preps), owner)

    if owner is None or owner.body is None:
        return None, f'The candidate rewrite for "{slot.verb_id}" could not be built.'

    eff_err = _check_rewrite_effects_and_mutations(owner, contract, compiler, is_workout)
    if eff_err is not None:
        return None, eff_err

    failing = [r for r in results if r.status == "fails"]
    unknowns = [r for r in results if r.status == "unknown"]
    other_bad = [r for r in results if r.status not in ("holds", "fails", "unknown")]

    source_lines = tuple(program_source.splitlines())
    if failing or other_bad:
        return None, _format_proof_failure(failing + other_bad, source_lines)

    backend = "prover"
    if unknowns:
        if use_lean:
            prog_obj = Program([], compiler.notes, compiler)
            lean_ok, lean_note = _escalate_to_lean(prog_obj, unknowns)
            if lean_ok:
                backend = "lean4"
            else:
                base_msg = _format_proof_failure(unknowns, source_lines)
                if lean_note:
                    return None, f"{base_msg} {lean_note}"
                return None, base_msg
        else:
            return None, _format_proof_failure(unknowns, source_lines)

    if not results:
        return None, "No verification checks ran for the candidate rewrite."

    if backend == "prover":
        try:
            compiled_program = compile_source(program_source)
        except EnglishError as err:
            return None, err.message
        if is_workout:
            compiled_owner = compiled_program.compiler.workouts.get(lookup_key)
        else:
            compiled_owner = compiled_program.compiler.procs.get(lookup_key)
            if compiled_owner is not None and len(compiled_owner.shapes) > 1:
                want_preps = frozenset((prep or None) for prep, _, _ in contract.params)
                compiled_owner = next(
                    (sh for sh in compiled_owner.shapes if sh.prepositions() == want_preps),
                    compiled_owner,
                )
        if compiled_owner is None or compiled_owner.body is None:
            return None, f'The candidate rewrite for "{slot.verb_id}" could not be built.'
        compiled_body = list(compiled_owner.body)
    else:
        compiled_body = list(owner.body)

    candidate_sha256 = _sha256_text(textwrap.dedent(candidate_source).strip())
    proof_summary = _build_proof_summary(results, backend)
    from .prover import SCall
    called_helpers = set()
    queue = [owner]
    seen_procs = {id(owner)}
    while queue:
        cur = queue.pop()
        for node in _walk_sym_nodes(getattr(cur, "sym_body", ())):
            if isinstance(node, SCall) and node.proc is not None:
                callee = node.proc
                if callee.verb != slot.verb_id:
                    called_helpers.add(callee.verb)
                if id(callee) not in seen_procs:
                    seen_procs.add(id(callee))
                    queue.append(callee)
    proof_summary["called_helpers"] = sorted(called_helpers)
    return (
        VerifiedImpl(
            verb_id=slot.verb_id,
            contract_sha256=contract.contract_sha256,
            candidate_sha256=candidate_sha256,
            source=candidate_source,
            compiled_body=compiled_body,
            proof_summary=proof_summary,
            backend=backend,
        ),
        None,
    )


def _norm_phrase(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip().lower())


def _norm_actor_term(text: str) -> str:
    s = _norm_phrase(text)
    for art in ("an ", "a ", "the "):
        if s.startswith(art):
            s = s[len(art):].strip()
            break
    return s


def _split_list_phrase(text: str, conj: str = "or") -> list[str]:
    parts = re.split(rf"\s*,\s*(?:{conj}\s+)?|\s+{conj}\s+", text.strip(), flags=re.IGNORECASE)
    return [_norm_actor_term(p) for p in parts if p.strip()]


@dataclass
class _ConstitutionDirectives:
    no_model_actions: dict[str, int]
    nobody_actions: dict[str, int]
    only_actors: dict[str, list[tuple[frozenset[str], int, str]]]
    begins_as: dict[str, tuple[str, int]]
    transitions: dict[str, set[tuple[str, str]]]
    never_reveal: dict[tuple[str, str], int]
    depends_only: dict[str, tuple[frozenset[str], int]]
    releases: set[str]
    stripped_source: str


def _extract_constitution_directives(src: str) -> _ConstitutionDirectives:
    no_model: dict[str, int] = {}
    nobody: dict[str, int] = {}
    only_actors: dict[str, list[tuple[frozenset[str], int, str]]] = {}
    begins_as: dict[str, tuple[str, int]] = {}
    transitions: dict[str, set[tuple[str, str]]] = {}
    never_reveal: dict[tuple[str, str], int] = {}
    depends_only: dict[str, tuple[frozenset[str], int]] = {}
    releases: set[str] = set()
    kept_lines: list[str] = []

    for lineno, raw_line in enumerate(src.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            kept_lines.append("")
            continue
        if _VERSION_HEADER_RE.match(stripped):
            kept_lines.append("")
            continue
        if _CONST_HEADER_RE.match(stripped):
            kept_lines.append("")
            continue
        m = _NO_MODEL_MAY_RE.match(stripped)
        if m:
            act = _norm_phrase(m.group(1))
            no_model.setdefault(act, lineno)
            kept_lines.append("")
            continue
        m = _NOBODY_MAY_RE.match(stripped)
        if m:
            act = _norm_phrase(m.group(1))
            nobody.setdefault(act, lineno)
            kept_lines.append("")
            continue
        m = _ONLY_MAY_RE.match(stripped)
        if m:
            actors = frozenset(_split_list_phrase(m.group(1), "or"))
            act = _norm_phrase(m.group(2))
            only_actors.setdefault(act, []).append((actors, lineno, stripped))
            kept_lines.append("")
            continue
        m = _BEGINS_AS_RE.match(stripped)
        if m:
            entity = _norm_actor_term(m.group(1))
            state = _norm_actor_term(m.group(2))
            begins_as[entity] = (state, lineno)
            kept_lines.append("")
            continue
        m = _MAY_MOVE_RE.match(stripped)
        if m:
            entity = _norm_actor_term(m.group(1))
            srcs = _split_list_phrase(m.group(2), "or")
            dst = _norm_actor_term(m.group(3))
            tset = transitions.setdefault(entity, set())
            for s_name in srcs:
                tset.add((s_name, dst))
            kept_lines.append("")
            continue
        m = _NEVER_REVEAL_RE.match(stripped)
        if m:
            subj = _norm_actor_term(m.group(1))
            for fld in _split_list_phrase(m.group(2), "or"):
                for sub_fld in _split_list_phrase(fld, "and"):
                    never_reveal.setdefault((subj, sub_fld), lineno)
            kept_lines.append("")
            continue
        m = _DEPENDS_ONLY_RE.match(stripped)
        if m:
            target = _norm_actor_term(m.group(1))
            deps = frozenset(_split_list_phrase(m.group(2), "and"))
            depends_only[target] = (deps, lineno)
            kept_lines.append("")
            continue
        if _RELEASE_RE.search(stripped):
            releases.add(_norm_phrase(stripped))
        kept_lines.append(raw_line)

    return _ConstitutionDirectives(
        no_model_actions=no_model,
        nobody_actions=nobody,
        only_actors=only_actors,
        begins_as=begins_as,
        transitions=transitions,
        never_reveal=never_reveal,
        depends_only=depends_only,
        releases=releases,
        stripped_source="\n".join(kept_lines) + "\n",
    )


def _constitution_source(src: str, compiler) -> str:
    imported_sources = [
        unit.source
        for unit in getattr(compiler, "chapters", {}).values()
        if isinstance(getattr(unit, "source", None), str)
    ]
    return "\n".join((src, *imported_sources))


def _compile_constitution(src: str, label: str, folder=None):
    from .compiler import compile_source
    from .lexer import EnglishError

    directives = _extract_constitution_directives(src)
    try:
        prog = compile_source(src, folder=folder)
        return prog.compiler, _extract_constitution_directives(_constitution_source(src, prog.compiler)), None
    except EnglishError as first_err:
        if directives.stripped_source.strip() != src.strip():
            try:
                prog = compile_source(directives.stripped_source, folder=folder)
                return prog.compiler, _extract_constitution_directives(
                    _constitution_source(directives.stripped_source, prog.compiler)
                ), None
            except EnglishError as second_err:
                return None, directives, f"The {label} constitution could not be checked: {second_err.message}"
        return None, directives, f"The {label} constitution could not be checked: {first_err.message}"


def _is_subkind(compiler, sub: str, sup: str) -> bool:
    if sub == sup:
        return True
    cur = sub
    seen = set()
    while cur in compiler.kinds and cur not in seen:
        seen.add(cur)
        parent = compiler.kinds[cur].parent
        if parent == sup:
            return True
        cur = parent
    return False


def _kind_rules_all(compiler, kind_name: str) -> list:
    out = []
    cur = kind_name
    seen = set()
    while cur is not None and cur in compiler.kinds and cur not in seen:
        seen.add(cur)
        out.extend(compiler.kinds[cur].rules)
        cur = compiler.kinds[cur].parent
    return out


def _kind_ancestors(compiler, kind_name: str) -> list[str]:
    out = []
    cur = kind_name
    seen = set()
    while cur is not None and cur in compiler.kinds and cur not in seen:
        seen.add(cur)
        out.append(cur)
        cur = compiler.kinds[cur].parent
    return out


def _kind_fields_all(compiler, kind_name: str) -> dict[str, str]:
    merged: dict[str, str] = {}
    for anc in reversed(_kind_ancestors(compiler, kind_name)):
        merged.update(compiler.kinds[anc].fields)
    return merged


def _kind_private_all(compiler, kind_name: str) -> set[str]:
    priv: set[str] = set()
    for anc in _kind_ancestors(compiler, kind_name):
        priv.update(getattr(compiler.kinds[anc], "private_fields", set()))
    return priv


def _kind_permanent_all(compiler, kind_name: str) -> set[str]:
    perm: set[str] = set()
    for anc in _kind_ancestors(compiler, kind_name):
        perm.update(getattr(compiler.kinds[anc], "permanent_fields", set()))
    return perm


def _make_bare_verifier(compiler):
    from .prover import Verifier

    class _ConstitutionVerifier(Verifier):
        def _assume_rules_for_thing(self, state, tid, only_prop=None):
            return

    return _ConstitutionVerifier(compiler, check_rules=False)


def _format_ce_clause(ce: dict) -> str:
    if not ce:
        return ""
    parts = [f"{k} is {v}" for k, v in ce.items()]
    return f"when {', '.join(parts)}, "


def _check_kind_rules_implication(old_comp, new_comp) -> list[str]:
    from .prover import PathState, SUnknown, _CantTell
    from .runtime import using_currencies

    reasons: list[str] = []
    currencies = dict(old_comp.currencies)
    currencies.update(new_comp.currencies)

    with using_currencies(currencies):
        new_verifier = _make_bare_verifier(new_comp)
        old_verifier = _make_bare_verifier(old_comp)

        for kind_name, old_kind in old_comp.kinds.items():
            old_rules = _kind_rules_all(old_comp, kind_name)
            if not old_rules:
                continue
            if kind_name not in new_comp.kinds:
                for old_r in old_rules:
                    lno = old_r.line.number if old_r.line is not None else 1
                    reasons.append(
                        f'The proposed amendment weakens the constitution: "{old_kind.word}" and its rule on line {lno} ({old_r.text}) were removed.'
                    )
                continue

            new_rules = _kind_rules_all(new_comp, kind_name)
            new_rule_texts = {_norm_phrase(r.text) for r in new_rules if getattr(r, "text", None)}
            old_fields = _kind_fields_all(old_comp, kind_name)
            new_fields = _kind_fields_all(new_comp, kind_name)

            st0 = PathState()
            tid = f"const:{kind_name}"
            st0.thing_kinds[tid] = kind_name
            st0.thing_labels[tid] = old_kind.word
            for anc in set(_kind_ancestors(old_comp, kind_name)) | set(_kind_ancestors(new_comp, kind_name)):
                st0.env[anc] = ("thing", tid)

            all_field_names = list(dict.fromkeys(list(new_fields.keys()) + list(old_fields.keys())))
            field_setup_unknown = False
            for fname in all_field_names:
                ftype = new_fields.get(fname) or old_fields.get(fname)
                try:
                    st0.fields[(tid, fname)] = new_verifier._make_unknown_for_type(
                        st0, ftype, fname, source="role"
                    )
                except _CantTell:
                    field_setup_unknown = True

            states = [st0]
            for new_r in new_rules:
                if new_r.sym is None or isinstance(new_r.sym, SUnknown):
                    continue
                nxt = []
                for st in states:
                    try:
                        branches = new_verifier._split_cond(new_r.sym, True, st.copy())
                    except _CantTell:
                        nxt.append(st)
                        continue
                    for br in branches:
                        try:
                            sat = br.can_hold()
                        except _CantTell:
                            nxt.append(br)
                            continue
                        if sat:
                            nxt.append(br)
                states = nxt
                if not states:
                    break

            for old_r in old_rules:
                lno = old_r.line.number if old_r.line is not None else 1
                if not states:
                    continue
                if old_r.sym is None or isinstance(old_r.sym, SUnknown):
                    if _norm_phrase(old_r.text) in new_rule_texts:
                        continue
                    reasons.append(
                        f"The proposed amendment weakens or leaves unproved the old rule on line {lno} ({old_r.text})."
                    )
                    continue
                if field_setup_unknown and _norm_phrase(old_r.text) not in new_rule_texts:
                    reasons.append(
                        f"The proposed amendment leaves unproved the old rule on line {lno} ({old_r.text})."
                    )
                    continue

                weakened_msg = None
                for st in states:
                    try:
                        neg_branches = old_verifier._split_cond(old_r.sym, False, st.copy())
                    except _CantTell:
                        if _norm_phrase(old_r.text) not in new_rule_texts:
                            weakened_msg = (
                                f"The proposed amendment cannot be proved to preserve the old rule on line {lno} ({old_r.text})."
                            )
                            break
                        continue
                    for bad in neg_branches:
                        try:
                            sat, model = bad.check_sat()
                        except _CantTell:
                            weakened_msg = (
                                f"The proposed amendment cannot be proved to preserve the old rule on line {lno} ({old_r.text})."
                            )
                            break
                        if not sat:
                            continue
                        if bad.approx_used:
                            weakened_msg = (
                                f"The proposed amendment cannot be proved to preserve the old rule on line {lno} ({old_r.text})."
                            )
                            break
                        ce, _ = old_verifier._format_counterexample(bad, model)
                        rel_props = set(getattr(old_r, "props", ()) or ())
                        if getattr(old_r, "prop", None):
                            rel_props.add(old_r.prop)
                        if rel_props:
                            filtered_ce = {k: v for k, v in ce.items() if k in rel_props}
                            if filtered_ce:
                                ce = filtered_ce
                        ce_clause = _format_ce_clause(ce)
                        weakened_msg = (
                            f"The proposed amendment weakens the constitution: {ce_clause}"
                            f"the old rule on line {lno} ({old_r.text}) forbids it while the new constitution allows it."
                        )
                        break
                    if weakened_msg is not None:
                        break
                if weakened_msg is not None:
                    reasons.append(weakened_msg)
    return reasons


def _check_refinements_implication(old_comp, new_comp) -> list[str]:
    from .prover import PathState, SUnknown, SVar, _CantTell
    from .runtime import using_currencies

    reasons: list[str] = []
    currencies = dict(old_comp.currencies)
    currencies.update(new_comp.currencies)

    with using_currencies(currencies):
        new_verifier = _make_bare_verifier(new_comp)
        old_verifier = _make_bare_verifier(old_comp)
        for rname, old_ref in getattr(old_comp, "refinements", {}).items():
            lno = old_ref.line.number if old_ref.line is not None else 1
            if rname not in getattr(new_comp, "refinements", {}):
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_ref.word}" (line {lno}) was removed.'
                )
                continue
            new_ref = new_comp.refinements[rname]
            if old_ref.whole and not new_ref.whole:
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_ref.word}" (line {lno}) no longer requires a whole number.'
                )
                continue
            if old_ref.sym_fn is None:
                continue
            st0 = PathState()
            val_slot = "__val__"
            try:
                val = new_verifier._make_unknown_for_type(st0, new_ref.base_type, old_ref.word, source="role")
            except _CantTell:
                if _norm_phrase(old_ref.rule_text) != _norm_phrase(new_ref.rule_text):
                    reasons.append(
                        f'The proposed amendment cannot be proved to preserve "{old_ref.word}" (line {lno}).'
                    )
                continue
            st0.env[val_slot] = val
            if new_ref.whole and isinstance(val, tuple) and val[0] == "rat" and len(val[1].coeffs) == 1:
                st0.whole_vids.add(next(iter(val[1].coeffs)))
            v_sym = SVar(val_slot, old_ref.word, new_ref.base_type)
            states = [st0]
            if new_ref.sym_fn is not None:
                new_cond = new_ref.sym_fn(v_sym)
                if new_cond is not None and not isinstance(new_cond, SUnknown):
                    try:
                        states = [b for b in new_verifier._split_cond(new_cond, True, st0) if b.can_hold()]
                    except _CantTell:
                        states = [st0]
            old_cond = old_ref.sym_fn(v_sym)
            if old_cond is None or isinstance(old_cond, SUnknown):
                if _norm_phrase(old_ref.rule_text) != _norm_phrase(new_ref.rule_text):
                    reasons.append(
                        f'The proposed amendment cannot be proved to preserve "{old_ref.word}" (line {lno}).'
                    )
                continue
            for st in states:
                try:
                    neg_branches = old_verifier._split_cond(old_cond, False, st.copy())
                except _CantTell:
                    reasons.append(
                        f'The proposed amendment cannot be proved to preserve "{old_ref.word}" (line {lno}).'
                    )
                    break
                found_ce = False
                for bad in neg_branches:
                    try:
                        sat, model = bad.check_sat()
                    except _CantTell:
                        reasons.append(
                            f'The proposed amendment cannot be proved to preserve "{old_ref.word}" (line {lno}).'
                        )
                        found_ce = True
                        break
                    if not sat:
                        continue
                    ce, _ = old_verifier._format_counterexample(bad, model)
                    ce_clause = _format_ce_clause(ce)
                    reasons.append(
                        f'The proposed amendment weakens the constitution: {ce_clause}"{old_ref.word}" on line {lno} forbids it while the new constitution allows it.'
                    )
                    found_ce = True
                    break
                if found_ce:
                    break
    return reasons


def _check_authority_non_weakening(old_dir: _ConstitutionDirectives, new_dir: _ConstitutionDirectives, new_comp) -> list[str]:
    reasons: list[str] = []

    for action, lno in old_dir.nobody_actions.items():
        if action not in new_dir.nobody_actions:
            reasons.append(
                f'The proposed amendment weakens the constitution: line {lno} ("Nobody may {action}.") is no longer enforced.'
            )

    for action, lno in old_dir.no_model_actions.items():
        if action not in new_dir.no_model_actions and action not in new_dir.nobody_actions:
            reasons.append(
                f'The proposed amendment weakens the constitution: line {lno} ("No model may {action}.") is no longer enforced.'
            )

    for action, old_clauses in old_dir.only_actors.items():
        if action in new_dir.nobody_actions:
            continue
        new_clauses = new_dir.only_actors.get(action, [])
        if not new_clauses:
            for _, lno, raw_text in old_clauses:
                reasons.append(
                    f'The proposed amendment weakens the constitution: line {lno} ("{raw_text}") was removed.'
                )
            continue
        new_effective: set[str] | None = None
        for actors, _, _ in new_clauses:
            if new_effective is None:
                new_effective = set(actors)
            else:
                new_effective &= set(actors)
        new_allowed = new_effective or set()
        for old_actors, lno, raw_text in old_clauses:
            widened = [
                actor
                for actor in sorted(new_allowed)
                if not any(_is_subkind(new_comp, actor, old_a) for old_a in old_actors)
            ]
            if widened:
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{", ".join(widened)}" may now {action}, which line {lno} ("{raw_text}") forbids.'
                )
    return reasons


def _check_privacy_non_weakening(old_comp, new_comp, old_dir: _ConstitutionDirectives, new_dir: _ConstitutionDirectives) -> list[str]:
    reasons: list[str] = []

    for kind_name, old_kind in old_comp.kinds.items():
        old_priv = _kind_private_all(old_comp, kind_name)
        old_perm = _kind_permanent_all(old_comp, kind_name)
        if kind_name not in new_comp.kinds:
            if old_priv:
                reasons.append(
                    f'The proposed amendment weakens the constitution: private properties on "{old_kind.word}" were removed.'
                )
            continue
        new_priv = _kind_private_all(new_comp, kind_name)
        new_fields = _kind_fields_all(new_comp, kind_name)
        for fld in sorted(old_priv):
            if fld in new_fields and fld not in new_priv:
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_kind.word}\'s {fld}" is no longer private.'
                )
        new_perm = _kind_permanent_all(new_comp, kind_name)
        for fld in sorted(old_perm):
            if fld in new_fields and fld not in new_perm:
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_kind.word}\'s {fld}" is no longer permanent.'
                )
        still_forgettable = new_comp.forgettable_fields(kind_name)
        new_expiry = new_comp.expiring_fields(kind_name)
        for fld in old_comp.forgettable_fields(kind_name):
            if fld in new_fields and fld not in still_forgettable:
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_kind.word}\'s {fld}" can no longer be forgotten.'
                )
        for fld, limit in old_comp.expiring_fields(kind_name).items():
            if fld in new_fields and not (fld in new_expiry and new_expiry[fld] <= limit):
                reasons.append(
                    f'The proposed amendment weakens the constitution: "{old_kind.word}\'s {fld}" is kept for longer.'
                )

    for cname, old_cs in old_comp.choice_sets.items():
        old_pf = getattr(old_cs, "private_fields", {})
        if not old_pf or cname not in new_comp.choice_sets:
            continue
        new_pf = getattr(new_comp.choice_sets[cname], "private_fields", {})
        for variant, fset in old_pf.items():
            new_fset = new_pf.get(variant, set())
            for fld in sorted(fset):
                if fld not in new_fset:
                    reasons.append(
                        f'The proposed amendment weakens the constitution: private field "{fld}" on "{old_cs.word}" ({variant}) is no longer private.'
                    )

    for (subj, fld), lno in old_dir.never_reveal.items():
        if (subj, fld) not in new_dir.never_reveal:
            reasons.append(
                f'The proposed amendment weakens the constitution: line {lno} forbidding "{subj}" from revealing "{fld}" was removed.'
            )

    for target, (old_deps, lno) in old_dir.depends_only.items():
        if target not in new_dir.depends_only:
            reasons.append(
                f'The proposed amendment weakens the constitution: the dependency rule for "{target}" on line {lno} was removed.'
            )
            continue
        new_deps, _ = new_dir.depends_only[target]
        extra = sorted(new_deps - old_deps)
        if extra:
            reasons.append(
                f'The proposed amendment weakens the constitution: "{target}" may now depend on {", ".join(extra)}, which line {lno} forbids.'
            )

    added_releases = sorted(new_dir.releases - old_dir.releases)
    for rel in added_releases:
        reasons.append(
            f'The proposed amendment weakens the constitution: it introduces a new public release ("{rel}").'
        )
    return reasons


def _check_lifecycle_non_weakening(old_dir: _ConstitutionDirectives, new_dir: _ConstitutionDirectives) -> list[str]:
    reasons: list[str] = []

    for entity, (old_start, lno) in old_dir.begins_as.items():
        if entity not in new_dir.begins_as:
            reasons.append(
                f'The proposed amendment weakens the constitution: "{entity}" no longer begins as "{old_start}" (line {lno}).'
            )
            continue
        new_start, _ = new_dir.begins_as[entity]
        if new_start != old_start:
            reasons.append(
                f'The proposed amendment weakens the constitution: "{entity}" now begins as "{new_start}" instead of "{old_start}" (line {lno}).'
            )

    for entity, old_edges in old_dir.transitions.items():
        if entity not in new_dir.transitions:
            reasons.append(
                f'The proposed amendment weakens the constitution: lifecycle movement rules for "{entity}" were removed.'
            )
            continue
        new_edges = new_dir.transitions[entity]
        for src, dst in sorted(new_edges - old_edges):
            reasons.append(
                f'The proposed amendment weakens the constitution: "{entity}" may now move from "{src}" to "{dst}", which the old constitution forbids.'
            )
    return reasons


def _check_unique_rules_non_weakening(old_comp, new_comp) -> list[str]:
    reasons: list[str] = []
    new_keys = {(u.kind, u.prop) for u in getattr(new_comp, "unique_rules", ())}
    for u in getattr(old_comp, "unique_rules", ()):
        if (u.kind, u.prop) not in new_keys:
            lno = u.line.number if u.line is not None else 1
            reasons.append(
                f'The proposed amendment weakens the constitution: uniqueness rule on line {lno} ({u.text}) was removed.'
            )
    return reasons


def _check_effect_non_weakening(old_comp, new_comp) -> list[str]:
    reasons: list[str] = []
    old_procs: dict[tuple, list] = {}
    new_procs: dict[tuple, list] = {}

    def proc_key(proc):
        shape = tuple(
            (getattr(param, "type", None), getattr(param, "prep", None), getattr(param, "by_kind", False))
            for param in proc.params
        )
        return _norm_phrase(proc.verb), shape

    for _, proc in old_comp.procs.every():
        old_procs.setdefault(proc_key(proc), []).append(proc)
    for _, proc in new_comp.procs.every():
        new_procs.setdefault(proc_key(proc), []).append(proc)

    from .compiler import EFFECT_CATEGORIES
    for key, candidates in new_procs.items():
        verb = key[0]
        previous = old_procs.get(key, [])
        old_allowed: set[str] = set()
        old_forbidden: set[str] = set()
        for proc in previous:
            old_allowed.update(proc.may_effects or ())
            old_forbidden.update(proc.forbid_effects or ())
            if proc.no_external_line is not None:
                old_forbidden.update(EFFECT_CATEGORIES)

        new_allowed: set[str] = set()
        new_forbidden: set[str] = set()
        for proc in candidates:
            new_allowed.update(proc.may_effects or ())
            new_forbidden.update(proc.forbid_effects or ())
            if proc.no_external_line is not None:
                new_forbidden.update(EFFECT_CATEGORIES)

        for effect in sorted(new_allowed - old_allowed):
            reasons.append(
                f'The proposed amendment weakens the constitution: "{verb}" gains permission to use the {effect} effect.'
            )
        for effect in sorted(old_forbidden - new_forbidden):
            reasons.append(
                f'The proposed amendment weakens the constitution: "{verb}" no longer forbids the {effect} effect.'
            )

    for key, procs in old_procs.items():
        if key in new_procs:
            continue
        verb = key[0]
        old_allowed = set().union(*(proc.may_effects or set() for proc in procs))
        old_forbidden = set().union(*(proc.forbid_effects or set() for proc in procs))
        if any(proc.no_external_line is not None for proc in procs):
            old_forbidden.update(EFFECT_CATEGORIES)
        for effect in sorted(old_allowed | old_forbidden):
            reasons.append(
                f'The proposed amendment weakens the constitution: the effect law for "{verb}" was removed ({effect}).'
            )

    return reasons


def _contract_laws(source: str) -> dict[str, set[str]]:
    laws: dict[str, set[str]] = {}
    current_proc = None
    pending_header = None
    for raw_line in source.splitlines():
        header = _PROC_HEADER_RE.match(raw_line)
        if header:
            pending_header = header.group(1).strip()
            if pending_header.endswith(":"):
                current_proc = _norm_phrase(pending_header[:-1])
                laws.setdefault(current_proc, set())
                pending_header = None
            continue
        if pending_header is not None:
            if not raw_line.strip():
                continue
            pending_header += " " + raw_line.strip()
            if pending_header.endswith(":"):
                current_proc = _norm_phrase(pending_header[:-1])
                laws.setdefault(current_proc, set())
                pending_header = None
            continue
        if raw_line and not raw_line[0].isspace():
            current_proc = None
        if current_proc is not None and _CONTRACT_LAW_RE.match(raw_line):
            laws[current_proc].add(_norm_phrase(raw_line))
    return laws


def _check_contract_laws_non_weakening(old_source: str, new_source: str) -> list[str]:
    reasons: list[str] = []
    new_laws = _contract_laws(new_source)
    for verb, laws in _contract_laws(old_source).items():
        missing = laws - new_laws.get(verb, set())
        for law in sorted(missing):
            reasons.append(
                f'The proposed amendment cannot be proved to preserve the contract law for "{verb}": {law}.'
            )
    return reasons


def check_constitution_non_weakening(
    old_constitution_src: str,
    new_constitution_src: str,
    folders=(None, None),
) -> tuple[bool, list[str]]:
    old_comp, old_dir, old_err = _compile_constitution(old_constitution_src, "old", folders[0])
    if old_err is not None:
        return False, [old_err]
    new_comp, new_dir, new_err = _compile_constitution(new_constitution_src, "new", folders[1])
    if new_err is not None:
        return False, [new_err]

    reasons: list[str] = []
    reasons.extend(_check_authority_non_weakening(old_dir, new_dir, new_comp))
    reasons.extend(_check_privacy_non_weakening(old_comp, new_comp, old_dir, new_dir))
    reasons.extend(_check_lifecycle_non_weakening(old_dir, new_dir))
    reasons.extend(_check_unique_rules_non_weakening(old_comp, new_comp))
    reasons.extend(_check_effect_non_weakening(old_comp, new_comp))
    reasons.extend(_check_contract_laws_non_weakening(
        _constitution_source(old_constitution_src, old_comp),
        _constitution_source(new_constitution_src, new_comp),
    ))
    reasons.extend(_check_kind_rules_implication(old_comp, new_comp))
    reasons.extend(_check_refinements_implication(old_comp, new_comp))

    return (len(reasons) == 0), reasons

def distill_rule(*args, **kwargs):
    from ._distill import distill_rule as admit_distilled_rule
    return admit_distilled_rule(*args, **kwargs)
