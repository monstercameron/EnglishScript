from __future__ import annotations

from dataclasses import dataclass
from collections import Counter
import re


@dataclass(frozen=True)
class IntentSuccessCondition:
    target: str
    condition: object
    line: object


@dataclass(frozen=True)
class Intent:
    target: str
    purpose: str
    line: object
    success_conditions: tuple[IntentSuccessCondition, ...] = ()


@dataclass(frozen=True)
class CandidateCheck:
    proofs_hold: bool
    source: str
    proofs: tuple
    reasons: tuple[str, ...]


def ahead(sentence):
    return sentence.at_words("the", "purpose", "of")


def declaration(compiler, sentence):
    for word in ("the", "purpose", "of"):
        sentence.expect_word(word)
    target = sentence.next()
    if target.kind != "WORD":
        sentence.fail("Name the verb whose purpose this describes.", target)
    key = target.low
    sentence.expect_word("is")
    purpose = sentence.next()
    if purpose.kind != "STRING" or not purpose.value.strip():
        sentence.fail("Write the purpose as a quoted sentence.", purpose)
    compiler.end(sentence)
    if key not in compiler.procs:
        sentence.fail(f'The verb "{target.text}" must be defined before its purpose.', target)
    if key in compiler.intents:
        sentence.fail(f'The purpose of "{target.text}" is already stated.', target)
    proc = compiler.procs[key]
    shapes = getattr(proc, "shapes", None) or [proc]
    success_conditions = tuple(
        IntentSuccessCondition(key, condition, contract_line)
        for shape in shapes
        for condition, contract_line in (getattr(shape, "post_clauses", ()) or ())
    )
    compiler.intents[key] = Intent(key, purpose.value, sentence.line, success_conditions)
    return lambda env: None


def _body_span(source, proc, main_unit):
    if proc.unit is not main_unit or proc.line is None or not proc.body:
        raise ValueError("Only a verb in the main source with an existing body can be synthesized.")
    lines = source.splitlines()
    header_index = proc.line.number - 1
    header_indent = proc.line.indent
    body_line = getattr(proc.body[0], "line", None)
    if body_line is None:
        raise ValueError("The target verb's body boundary cannot be identified safely.")
    body_index = body_line.number - 1
    end_index = header_index + 1
    while end_index < len(lines):
        line = lines[end_index]
        if line.strip() and len(line) - len(line.lstrip(" ")) <= header_indent:
            break
        end_index += 1
    if (not 0 <= header_index < body_index < end_index <= len(lines)
            or lines[header_index].strip() != proc.line.text.strip()
            or lines[body_index].strip() != body_line.text.strip()):
        raise ValueError("The compiled verb cannot be matched to its original source lines.")
    return lines, header_index, body_index, end_index, body_line.indent


def _replace_body(source, proc, body, main_unit):
    lines, _, body_index, end_index, first_body_indent = _body_span(source, proc, main_unit)
    body_lines = body.splitlines()
    if not any(line.strip() for line in body_lines):
        raise ValueError("The candidate body is empty.")
    for line in body_lines:
        if not line.strip():
            continue
        if "\t" in line or len(line) - len(line.lstrip(" ")) < first_body_indent:
            raise ValueError("Candidate lines must stay inside the target verb's body indentation.")
    return "\n".join(lines[:body_index] + body_lines + lines[end_index:]) + ("\n" if source.endswith(("\n", "\r")) else "")


_CONTRACT_BODY_LINE = re.compile(
    r"^\s*(?:this\s+(?:verb|value)\s+(?:works|changes|may|produces|never|uses|asks|writes|only|does)\b"
    r"|by\s+the\s+end\b|on\s+(?:success|failure)\b|each\s+recursive\s+call\b"
    r"|(?:assume|assuming|suppose)\b)",
    re.IGNORECASE,
)


def _line_text(line):
    return line.text.strip() if line is not None and getattr(line, "text", None) is not None else None


def _clauses_text(clauses):
    return tuple(_line_text(line) for _, line in clauses)


def _effect_lines(lines):
    entries = []
    for key, value in (lines or {}).items():
        if isinstance(value, tuple) and len(value) == 2:
            entries.append((str(key), _line_text(value[0]), str(value[1])))
        else:
            entries.append((str(key), _line_text(value), None))
    return tuple(sorted(entries))


def _contract_shape(proc):
    return (
        tuple((param.name, param.type, param.prep, param.by_kind) for param in proc.params),
        proc.return_type,
        _clauses_text(getattr(proc, "pre_clauses", ())),
        _clauses_text(getattr(proc, "post_clauses", ())),
        _clauses_text(getattr(proc, "fail_clauses", ())),
        _line_text(getattr(proc, "never_fails_line", None)),
        _line_text(getattr(proc, "changes_line", None)),
        _line_text(getattr(proc, "no_external_line", None)),
        tuple(sorted(getattr(proc, "forbid_effects", ()) or ())),
        _effect_lines(getattr(proc, "may_lines", {})),
        _effect_lines(getattr(proc, "forbid_lines", {})),
    )


def _eligibility_reason(proc):
    shapes = getattr(proc, "shapes", None) or [proc]
    if len(shapes) != 1:
        return "Overloaded target verbs are not supported for synthesis checks."
    if not proc.post_clauses:
        return "The target has no success postcondition; refusing a vacuous check."
    if proc.never_fails_line is None:
        return "The target must promise that it never fails, so success proofs cannot be vacuous."
    if proc.changes_line is None or proc.no_external_line is None:
        return "The target needs explicit state and external effect bounds before synthesis can be checked."
    return None


def _target_context(source, compiler, intent, proc):
    lines, header_index, body_index, _, indent = _body_span(source, proc, compiler.main)
    contracts = [line for line in proc.line.children if line.number < body_index + 1]
    return {
        "target": proc.verb,
        "purpose": intent.purpose,
        "signature": lines[header_index].strip(),
        "contracts": [_line_text(line) for line in contracts],
        "body_indentation": str(indent),
        "response_format": (
            f"Return only replacement EnglishScript body lines. Begin at {indent} spaces and indent nested steps. "
            "Do not add assumptions, contracts, headings, or explanations."
        ),
    }


def synthesize_candidate(intent_source, target, proposer, *, folder=None, name=None):
    from .compiler import compile_source
    from .lexer import EnglishError

    try:
        original = compile_source(intent_source, folder=folder, name=name)
        intent = original.compiler.intents.get(str(target).casefold())
        if intent is None:
            return CandidateCheck(False, intent_source, (), (f'The source has no compiled purpose for "{target}".',))
        proc = original.compiler.procs.get(intent.target)
        if proc is None:
            return CandidateCheck(False, intent_source, (), (f'The intended verb "{intent.target}" is missing.',))
        eligibility = _eligibility_reason(proc)
        if eligibility is not None:
            return CandidateCheck(False, intent_source, (), (eligibility,))
        context = _target_context(intent_source, original.compiler, intent, proc)
    except (EnglishError, ValueError, TypeError):
        return CandidateCheck(False, intent_source, (), ("The authored target context could not be prepared safely.",))
    if not callable(proposer):
        return CandidateCheck(False, intent_source, (), ("A host-supplied proposer is required.",))
    try:
        body = proposer(dict(context))
    except Exception:
        return CandidateCheck(False, intent_source, (), ("The proposer could not return a candidate body.",))
    if not isinstance(body, str):
        return CandidateCheck(False, intent_source, (), ("The proposer must return candidate body text.",))
    return verify_candidate(intent_source, body, target, folder=folder, name=name)


def verify_candidate(intent_source, candidate_body, target, *, folder=None, name=None):
    from .compiler import _collect_owner_line_map, compile_source, prove_source
    from .lexer import EnglishError

    try:
        original = compile_source(intent_source, folder=folder, name=name)
        intent = original.compiler.intents.get(target.casefold())
        if intent is None:
            return CandidateCheck(False, intent_source, (), (f'The source has no compiled purpose for "{target}".',))
        proc = original.compiler.procs.get(intent.target)
        if proc is None:
            return CandidateCheck(False, intent_source, (), (f'The intended verb "{intent.target}" is missing.',))
        eligibility = _eligibility_reason(proc)
        if eligibility is not None:
            return CandidateCheck(False, intent_source, (), (eligibility,))
        if not isinstance(candidate_body, str) or not candidate_body.strip():
            return CandidateCheck(False, intent_source, (), ("The candidate body is empty.",))
        if any(_CONTRACT_BODY_LINE.match(line) for line in candidate_body.splitlines() if line.strip()):
            return CandidateCheck(False, intent_source, (), ("A candidate body may not add assumptions or contract clauses.",))
        candidate_source = _replace_body(intent_source, proc, candidate_body, original.compiler.main)
        compiled_candidate = compile_source(candidate_source, folder=folder, name=name)
        candidate_proc = compiled_candidate.compiler.procs.get(intent.target)
        candidate_shapes = getattr(candidate_proc, "shapes", None) or [candidate_proc]
        if candidate_proc is None or len(candidate_shapes) != 1:
            return CandidateCheck(False, intent_source, (), ("The candidate changed the target verb shape.",))
        if _contract_shape(proc) != _contract_shape(candidate_proc):
            return CandidateCheck(False, intent_source, (), ("The candidate changed the target signature or contracts.",))
        original_results, _, original_checker = prove_source(intent_source, folder=folder, name=name)
        results, _, checker = prove_source(candidate_source, folder=folder, name=name)
    except (EnglishError, ValueError) as error:
        return CandidateCheck(False, intent_source, (), (str(error),))

    def owned_results(all_results, proof_compiler):
        owner_by_line = _collect_owner_line_map(proof_compiler)
        proof_proc = proof_compiler.procs.get(intent.target)
        proof_shapes = getattr(proof_proc, "shapes", None) or ([proof_proc] if proof_proc is not None else [])
        owner_keys = {f"proc:{id(shape)}" for shape in proof_shapes}
        return tuple(result for result in all_results if result.line is not None
                     and owner_by_line.get(id(result.line)) in owner_keys)

    original_proofs = owned_results(original_results, original_checker)
    proofs = owned_results(results, checker)
    reasons = []
    if not original_proofs or not proofs:
        reasons.append("The intended verb has no formal proof obligations; refusing a vacuous check.")

    def obligations(records):
        return Counter((result.line.number, _line_text(result.line)) for result in records)

    if obligations(proofs) != obligations(original_proofs):
        reasons.append("The candidate did not preserve the complete set of target proof obligations.")
    if any(result.status != "holds" and result.line is None for result in results):
        reasons.append("A proof result could not be assigned to a source obligation.")
    for result in proofs:
        if result.status != "holds":
            reasons.append(result.message)
        if result.assumptions:
            reasons.append("A proof for the intended verb depends on assumptions.")
    return CandidateCheck(not reasons, candidate_source, proofs, tuple(dict.fromkeys(reasons)))


def synthesize(intent_source, candidate_body, target, **kwargs):
    return verify_candidate(intent_source, candidate_body, target, **kwargs)
