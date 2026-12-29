from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
import re

from .lexer import EnglishError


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


PLACEHOLDER = ("implement", "this", "to", "satisfy", "its", "purpose")
CONDITION_STARTS = {
    "the", "a", "an", "every", "each", "any", "all", "no", "not", "it", "its", "if", "there", "some",
    "at", "exactly", "more", "fewer", "both", "either", "neither", "one", "nothing",
}
CONDITION_SECONDS = {"is", "are", "has", "have", "was", "were", "contains", "starts", "ends", "appears"}
FORBIDDEN_EFFECTS = {
    "fail": "This verb never fails.",
    "use the network": "This verb uses no network.",
    "contact the web": "This verb uses no network.",
    "ask a judge": "This verb asks no judge.",
    "ask a model": "This verb asks no model.",
    "write files": "This verb writes no files.",
    "change anything": "This verb changes nothing.",
}


@dataclass
class Goals:
    """What a file says a verb has to achieve and avoid, kept until the verb is taught."""
    requires: object = None
    never: object = None
    taught: bool = False


def _goal_heading(line):
    """("requires" or "never", the words of the verb, the tokens after "of") for a goal heading."""
    tokens = [token for token in line.tokens if token.kind != "END"]
    if line.terminator != ":" or any(token.kind not in ("WORD", "POS") for token in tokens):
        return None
    words = [token.low for token in tokens]
    if words[:2] == ["a", "successful"] and words[-1] == "requires":
        kind, first, last = "requires", 2, -1
    elif words[-2:] == ["must", "never"] and words[0] not in CONDITION_STARTS:
        kind, first, last = "never", 0, -2
    else:
        return None
    named, words = tokens[first:last], words[first:last]
    split = next((index for index, word in enumerate(words)
                  if word == "of" and words[index + 1:index + 2] in (["a"], ["an"])), len(words))
    return (kind, " ".join(words[:split]), named[split + 1:]) if split else None


def gather(compiler, lines):
    goals = {}
    for line in lines:
        heading = _goal_heading(line)
        if heading is None:
            continue
        kind, verb, _ = heading
        found = goals.setdefault(verb, Goals())
        if getattr(found, kind) is not None:
            raise EnglishError(f'This list for "{verb}" is already written.', line,
                               hint="Add the sentence to the first list.", teach="intent")
        setattr(found, kind, line)
    compiler.unit_goals[id(compiler.unit)] = goals


def _nothing_to_do():
    from .prover import SSeq

    def step(env):
        return None
    step.sym = SSeq(())
    return step


def goal_ahead(sentence):
    return _goal_heading(sentence.line) is not None


def goal(compiler, sentence):
    """The list itself is read with the verb it is about."""
    return _nothing_to_do()


def _check_named_role(line, proc):
    _, verb, named = _goal_heading(line)
    if not named:
        return
    name = " ".join(token.low for token in named[1:])
    if name not in {param.name for param in proc.params}:
        raise EnglishError(f'"{verb.capitalize()}" is not taught with "{named[0].text} {name}".', line,
                           named[0].col, named[-1].end - named[0].col, teach="intent")


def _written(line, text):
    """The same place in the source, worded the way a reader of a proof should see it."""
    return replace(line, text=text, raw=None, children=[])


def _clause_text(line):
    return line.text.strip().rstrip(".")


def _is_condition(line):
    first, second = line.tokens[0], line.tokens[1]
    return first.kind != "WORD" or first.low in CONDITION_STARTS or second.kind == "POS" or (
        second.kind == "WORD" and second.low in CONDITION_SECONDS)


def _exact_condition(compiler, line, on_failure=False):
    from .compiler import Sentence
    from .prover import SUnknown

    sentence = Sentence(line)
    compiler.line = line
    compiler.needs_block(sentence, False)
    compiler.in_by_the_end, compiler.in_on_failure = True, on_failure
    try:
        condition = compiler.promise_condition(sentence)
        compiler.end(sentence)
    finally:
        compiler.in_by_the_end = compiler.in_on_failure = False
    return condition.sym if condition.sym is not None else SUnknown("truth", "I can't follow this condition yet")


def _both(clauses):
    from .prover import SBool

    return clauses[0][0] if len(clauses) == 1 else SBool("and", tuple(symbol for symbol, _ in clauses))


def _promise(proc, kind, clauses):
    if not clauses:
        return
    clauses = (*getattr(proc, f"{kind}_clauses"), *clauses)
    setattr(proc, f"{kind}_clauses", clauses)
    setattr(proc, f"{kind}_line", clauses[0][1])
    setattr(proc, f"{kind}_sym", _both(clauses))


def _review_note(compiler, proc, line, text):
    compiler.line = line
    compiler.note("only a person can check this, so it is listed as a review note")
    proc.review_notes += ((text, line),)


def _require(compiler, proc, line):
    from .compiler import Sentence

    sentence = Sentence(line)
    if sentence.at_words("a", "person", "should", "check", "that"):
        _review_note(compiler, proc, line, _clause_text(line))
        return []
    if not _is_condition(line):
        sentence.fail("A requirement is an exact condition, such as \"the order's total is more than 0\".",
                      sentence.toks[0], hint='Start it with "a person should check that" if only a person can tell.',
                      teach="intent")
    return [(_exact_condition(compiler, line), _written(line, f"On success, {_clause_text(line)}."))]


def _forbid(compiler, proc, line, scope):
    from .lexer import read_source

    text = _clause_text(line)
    if text.lower() in FORBIDDEN_EFFECTS:
        promise, = read_source(FORBIDDEN_EFFECTS[text.lower()], unit=line.unit)
        promise.number = line.number
        compiler.parse_contracts([promise], scope, proc)
        return [], []
    if not _is_condition(line):
        _review_note(compiler, proc, line, f"{proc.verb.capitalize()} must never {text}")
        return [], []
    succeeded = _never(line, text, "success", _exact_condition(compiler, line))
    if proc.never_fails_line is not None:
        return [succeeded], []
    try:
        return [succeeded], [_never(line, text, "failure", _exact_condition(compiler, line, on_failure=True))]
    except EnglishError:
        return [succeeded], []


def _never(line, text, outcome, condition):
    from .prover import SNot

    return SNot(condition), _written(line, f"On {outcome}, it is never true that {text}.")


def apply_goals(compiler, proc, scope):
    """Turn the lists written for this verb into promises it has to keep."""
    goals = compiler.unit_goals.get(id(compiler.unit), {}).get(proc.verb)
    if goals is None:
        return
    if goals.taught:
        raise EnglishError(f'"{proc.verb}" is taught in more than one shape, so its goals could mean either.',
                           goals.requires or goals.never, teach="intent")
    goals.taught = True
    saved = compiler.scope
    compiler.scope = scope
    succeeded, failed = [], []
    try:
        for heading in (goals.requires, goals.never):
            if heading is None:
                continue
            _check_named_role(heading, proc)
            for line in heading.children:
                if heading is goals.requires:
                    succeeded += _require(compiler, proc, line)
                else:
                    on_success, on_failure = _forbid(compiler, proc, line, scope)
                    succeeded += on_success
                    failed += on_failure
    finally:
        compiler.scope = saved
    _promise(proc, "post", succeeded)
    _promise(proc, "fail", failed)
    compiler.has_promises = compiler.has_promises or bool(succeeded)


def ahead(sentence):
    return sentence.at_words("the", "purpose", "of")


def declaration(compiler, sentence):
    for word in ("the", "purpose", "of"):
        sentence.expect_word(word)
    target = sentence.peek()
    if target.kind != "WORD":
        sentence.fail("Name the verb whose purpose this describes.", target)
    named = []
    while sentence.peek().kind == "WORD" and not (named and sentence.at_word("is")):
        named.append(sentence.next())
    key = " ".join(token.low for token in named)
    shown = " ".join(token.text for token in named)
    sentence.expect_word("is")
    if sentence.at_word("to"):
        text = _clause_text(sentence.line)[sentence.peek().col:]
        purpose = text[:1].upper() + text[1:] + "."
        while not sentence.at_end():
            sentence.next()
    else:
        quoted = sentence.next()
        if quoted.kind != "STRING" or not quoted.value.strip():
            sentence.fail('Say the purpose with "to", as in "is to complete a purchase", or as a quoted sentence.', quoted)
        purpose = quoted.value
    compiler.end(sentence)
    if key in compiler.intents:
        sentence.fail(f'The purpose of "{shown}" is already stated.', target)
    compiler.intents[key] = Intent(key, purpose, sentence.line)
    return _nothing_to_do()


def placeholder_ahead(compiler, sentence):
    return sentence.at_words(*PLACEHOLDER) and "implement" not in compiler.procs


def placeholder(compiler, sentence, proc):
    from .prover import SOpaque

    for _ in PLACEHOLDER:
        sentence.next()
    compiler.end(sentence)
    if proc is None:
        sentence.fail("Only a verb or a worked-out value can wait for its steps to be written.", sentence.toks[0],
                      teach="intent")
    if proc.body is None and proc.unfinished_line is not None:
        sentence.fail("This already says its steps are still to be written.", sentence.toks[0], teach="intent")
    proc.unfinished_line = sentence.line
    compiler.unfinished.append(proc)
    if proc is compiler.verb:
        for key, how in compiler._rewritable_frame_changes(proc):
            compiler.affects(how, key)

    def step(env):
        raise unfinished_error(proc)
    step.answers = True
    step.sym = SOpaque("its steps are not written yet", sentence.line)
    return step


def called_name(owner):
    return owner.verb if hasattr(owner, "verb") else f"the {owner.name}"


def target_name(owner):
    return owner.verb if hasattr(owner, "verb") else owner.name


def unfinished_error(proc):
    said = called_name(proc)
    return EnglishError(
        f'"{said[:1].upper() + said[1:]}" has no steps yet, so this program cannot run.', proc.unfinished_line,
        hint=f'Write its steps, or propose them with --synthesize FILE --target "{target_name(proc)}". '
             "To check the rest meanwhile, use --check --partial.",
        teach="intent")


def unfinished_results(compiler):
    from .prover import ProofResult

    return [ProofResult("unknown", proc.unfinished_line,
                        f'"{called_name(proc)[:1].upper() + called_name(proc)[1:]}" has no steps yet, so nothing '
                        "about it is proved.", teach="intent") for proc in compiler.unfinished]


def _values(compiler):
    return {value.name: value for _, value in compiler.workouts.every()}


def _value_named(compiler, key):
    values = _values(compiler)
    return values.get(key) or values.get(key.removeprefix("the "))


def _shapes(compiler):
    seen = {}
    for _, proc in compiler.procs.every():
        for shape in getattr(proc, "shapes", None) or [proc]:
            seen[id(shape)] = shape
    return seen.values()


def review_notes(compiler):
    """Every goal that only a person can check: (the verb, what to check, its line)."""
    return [(proc.verb, text, line) for proc in _shapes(compiler) for text, line in proc.review_notes]


def goal_questions(compiler, file):
    """What the goals leave open: notes only a person can judge, and purposes without a requirement."""
    def question(line, text, detail):
        return {"check": "goal_review", "severity": "question", "file": file, "line": line.number,
                "question": text, "detail": detail, "source": "static", "advisory": False}

    found = [question(line, f"Who checks this: {note}?", "The compiler cannot tell. It is listed in the certificate as a review note.")
             for _, note, line in review_notes(compiler)]
    for key, intent in compiler.intents.items():
        if not intent.success_conditions:
            found.append(question(intent.line, f'What has to be true once "{key}" has succeeded?',
                                  f'List it under "A successful {key} requires:".'))
    return found


def finish(compiler):
    """Link each purpose to the promises that stand for it, once every verb is known."""
    for unit_goals in compiler.unit_goals.values():
        for verb, goals in unit_goals.items():
            if not goals.taught:
                raise EnglishError(f'This file does not teach a verb called "{verb}".', goals.requires or goals.never,
                                   teach="intent")
    for key, intent in compiler.intents.items():
        found = [proc for proc in _shapes(compiler) if proc.verb == key]
        own = [proc for proc in found if proc.unit is intent.line.unit]
        value = None if found else _value_named(compiler, key)
        if value is not None:
            found = [value]
        elif not own and key not in compiler.procs:
            raise EnglishError(f'"The purpose of {key}" needs a verb called "{key}".', intent.line, teach="intent")
        compiler.intents[key] = replace(intent, success_conditions=tuple(
            IntentSuccessCondition(key, condition, line)
            for shape in own or found for condition, line in shape.post_clauses))
    for proc in compiler.unfinished:
        named = target_name(proc)
        if named not in compiler.intents and f"the {named}" not in compiler.intents and not proc.post_clauses:
            raise EnglishError(f'"{called_name(proc).capitalize()}" has no purpose to satisfy.', proc.unfinished_line,
                               hint=f'Say "The purpose of {named} is to ...".', teach="intent")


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


def _goal_lines(proc):
    """The promises and review notes that came from the verb's goals, for a proposer to read."""
    taught = {id(line) for line in proc.line.children}
    clauses = [line for _, line in (*proc.post_clauses, *proc.fail_clauses) if id(line) not in taught]
    notes = getattr(proc, "review_notes", ())
    return [_line_text(line) for line in clauses] + [f"A person will check this: {note}." for note, _ in notes]


def _contract_shape(proc):
    return (
        tuple((param.name, param.type, param.prep, param.by_kind) for param in proc.params),
        getattr(proc, "return_type", None) or getattr(proc, "type", None),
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
    if hasattr(proc, "verb") and (proc.changes_line is None or proc.no_external_line is None):
        return "The target needs explicit state and external effect bounds before synthesis can be checked."
    return None


def _target_context(source, compiler, intent, proc):
    lines, header_index, body_index, _, indent = _body_span(source, proc, compiler.main)
    contracts = [line for line in proc.line.children if line.number < body_index + 1]
    return {
        "target": target_name(proc),
        "purpose": intent.purpose,
        "signature": lines[header_index].strip(),
        "contracts": [_line_text(line) for line in contracts] + _goal_lines(proc),
        "body_indentation": str(indent),
        "response_format": (
            f"Return only replacement EnglishScript body lines. Begin at {indent} spaces and indent nested steps. "
            "Do not add assumptions, contracts, headings, or explanations."
        ),
    }


def synthesize_candidate(intent_source, target, proposer, *, folder=None, name=None, tries=1):
    from .compiler import compile_source

    try:
        original = compile_source(intent_source, folder=folder, name=name, unfinished=True)
        intent, proc = _intended(original.compiler, target)
        if intent is None:
            return CandidateCheck(False, intent_source, (), (f'The source has no compiled purpose for "{target}".',))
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
    for _ in range(tries):
        try:
            body = proposer(dict(context))
        except Exception:
            return CandidateCheck(False, intent_source, (), ("The proposer could not return a candidate body.",))
        if not isinstance(body, str):
            return CandidateCheck(False, intent_source, (), ("The proposer must return candidate body text.",))
        checked = verify_candidate(intent_source, body, target, folder=folder, name=name)
        if checked.proofs_hold:
            break
        context["rejected"] = [*context.get("rejected", ()), {"body": body, "reasons": list(checked.reasons)}]
    return checked


def _target_key(target):
    return " ".join(str(target).casefold().split())


def _intended(compiler, target):
    """(the purpose, the verb or worked-out value it is about), either of them None when missing."""
    key = _target_key(target)
    intent = compiler.intents.get(key) or compiler.intents.get(f"the {key}")
    if intent is None:
        return None, None
    return intent, compiler.procs.get(intent.target) or _value_named(compiler, intent.target)


def verify_candidate(intent_source, candidate_body, target, *, folder=None, name=None):
    from .compiler import _collect_owner_line_map, compile_source, prove_source

    try:
        original = compile_source(intent_source, folder=folder, name=name, unfinished=True)
        intent, proc = _intended(original.compiler, target)
        if intent is None:
            return CandidateCheck(False, intent_source, (), (f'The source has no compiled purpose for "{target}".',))
        if proc is None:
            return CandidateCheck(False, intent_source, (), (f'The intended verb "{intent.target}" is missing.',))
        eligibility = _eligibility_reason(proc)
        if eligibility is not None:
            return CandidateCheck(False, intent_source, (), (eligibility,))
        if not isinstance(candidate_body, str) or not candidate_body.strip():
            return CandidateCheck(False, intent_source, (), ("The candidate body is empty.",))
        if any(_CONTRACT_BODY_LINE.match(line) for line in candidate_body.splitlines() if line.strip()):
            return CandidateCheck(False, intent_source, (), ("A candidate body may not add assumptions or contract clauses.",))
        waiting = proc.unfinished_line is not None
        candidate_source = _replace_body(intent_source, proc, candidate_body, original.compiler.main)
        compiled_candidate = compile_source(candidate_source, folder=folder, name=name, unfinished=True)
        candidate_proc = _intended(compiled_candidate.compiler, target)[1]
        candidate_shapes = getattr(candidate_proc, "shapes", None) or [candidate_proc]
        if candidate_proc is not None and candidate_proc.unfinished_line is not None:
            return CandidateCheck(False, intent_source, (), ("The candidate still leaves the steps unwritten.",))
        if candidate_proc is not None and not hasattr(candidate_proc, "verb") and (
                candidate_proc.asks or candidate_proc.direct_effects or candidate_proc.actual_effects):
            return CandidateCheck(False, intent_source, (), ("The candidate added an outside effect.",))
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
        proof_proc = _intended(proof_compiler, target)[1]
        proof_shapes = getattr(proof_proc, "shapes", None) or ([proof_proc] if proof_proc is not None else [])
        owner_keys = {f"{'proc' if hasattr(shape, 'verb') else 'workout'}:{id(shape)}" for shape in proof_shapes}
        return tuple(result for result in all_results if result.line is not None
                     and owner_by_line.get(id(result.line)) in owner_keys)

    original_proofs = owned_results(original_results, original_checker)
    proofs = owned_results(results, checker)
    reasons = []
    if not proofs or not (original_proofs or waiting):
        reasons.append("The intended verb has no formal proof obligations; refusing a vacuous check.")

    def obligations(records):
        return Counter((result.line.number, _line_text(result.line)) for result in records)

    if waiting:
        promised = {line.number for _, line in proc.post_clauses} | {proc.never_fails_line.number}
        kept = promised <= {result.line.number for result in proofs}
    else:
        kept = obligations(proofs) == obligations(original_proofs)
    if not kept:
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
