from __future__ import annotations


import json
import unicodedata
from numbers import Number

from ._walk import identity, walk as walk_nodes, walk_statements
from .lexer import EnglishError
from .prover import SAssign, SAugAssign, SBin, SBool, SCmp, SConst, SFail, SFind, SIf, SNoop, SNot, SReturn, SSeq


_CRITIC_OMIT_KEYS = frozenset({
    "ast_sha256", "description", "detail", "evidence", "examples", "file", "line", "postconditions",
    "preconditions", "prompt", "question", "rule", "rule_text", "source", "text", "usage",
})
_CRITIC_QUESTION_LIMIT = 20
_CRITIC_QUESTION_LENGTH = 500


def _walk_lines(lines):
    for line in lines:
        yield line
        yield from _walk_lines(getattr(line, "children", ()))


def _line_file(line, default_file):
    if line is None:
        return default_file
    unit = getattr(line, "unit", None)
    return getattr(unit, "file", None) or default_file


def add_source_evidence(questions, parsed_lines, display_file):
    by_location = {}
    for line in _walk_lines(parsed_lines):
        by_location.setdefault((
            _line_file(line, display_file), getattr(line, "number", None)
        ), line)
    for question in questions:
        if question.get("source") != "static":
            continue
        line = by_location.get((question.get("file", display_file), question.get("line")))
        if line is not None:
            question["evidence"] = getattr(line, "text", "").strip()
    return questions


def web_mutation_questions(compiler, parsed_lines, display_file):
    if not compiler.uses_web():
        return []
    sends = [
        line for line in _walk_lines(parsed_lines)
        if getattr(line, "tokens", ()) and line.tokens[0].is_word("send")
        and any(token.is_word("to") for token in line.tokens[1:])
    ]
    if not sends:
        return []

    questions = []
    for line in sends:
        location = (_line_file(line, display_file), getattr(line, "number", None))
        questions.append({
            "check": "unguarded_web_mutation",
            "severity": "question",
            "file": location[0],
            "line": location[1],
            "question": 'Does the receiving server verify that the caller may submit this request?',
            "detail": 'This HTTP POST changes remote state. Local authority rules cannot prove that the receiving server checks the caller.',
            "source": "static",
            "advisory": False,
            "operation": "HTTP POST",
            "evidence": getattr(line, "text", "").strip(),
        })
    return questions


def time_limit_questions(compiler, parsed_lines, display_file):
    """One question for each timed profile used outside "Try:", since how long a reply takes can vary."""
    timed = {name for profiles in getattr(compiler, "execution_profiles", {}).values()
             for name, profile in profiles.items() if profile.max_seconds is not None}

    def unguarded(lines):
        for line in lines:
            text = line.text.strip().casefold()
            if text.startswith("try"):
                continue
            if text.startswith("with ") and " ".join(text[5:].rstrip(":").split()) in timed:
                yield line
            yield from unguarded(line.children)

    return [{
        "check": "time_limit_without_fallback",
        "severity": "question",
        "file": _line_file(line, display_file),
        "line": line.number,
        "question": "What should happen when the reply takes too long?",
        "detail": 'This profile has a time limit, and a slow reply raises a problem. Put it inside "Try:" with "If that fails:".',
        "source": "static",
        "advisory": False,
    } for line in unguarded(parsed_lines)]


def missing_find_policy_questions(find_nodes, display_file):
    questions = []
    seen = set()
    for node in find_nodes:
        if not isinstance(node, SFind) or node.has_none:
            continue
        line = node.line
        unit = getattr(line, "unit", None)
        file = getattr(unit, "file", None) or display_file
        number = getattr(line, "number", None)
        key = (file, number)
        if key in seen:
            continue
        seen.add(key)
        questions.append({
            "check": "unhandled_optional_or_find",
            "severity": "question",
            "file": file,
            "line": number,
            "question": "What should happen when no solution is found here?",
            "detail": 'Add an "If none exists:" fallback after this "Find" block.',
            "source": "static",
            "advisory": False,
        })
    return questions

def _critic_safe_summary(value):
    if isinstance(value, dict):
        if value.get("private") is True or value.get("disclosed") is False:
            return None
        result = {}
        for key, item in value.items():
            if key in _CRITIC_OMIT_KEYS:
                continue
            safe = _critic_safe_summary(item)
            if safe is not None:
                result[key] = safe
        return result
    if isinstance(value, list):
        result = []
        for item in value:
            safe = _critic_safe_summary(item)
            if safe is not None:
                result.append(safe)
        return result
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return None


def _has_unsafe_text(value):
    if isinstance(value, str):
        return any(unicodedata.category(character) in {"Cc", "Cf", "Cs"} for character in value)
    if isinstance(value, dict):
        return any(_has_unsafe_text(key) or _has_unsafe_text(item) for key, item in value.items())
    if isinstance(value, list):
        return any(_has_unsafe_text(item) for item in value)
    return False


def critic_request_state(program_summary, static_questions):
    summary = _critic_safe_summary(program_summary)
    if not isinstance(summary, dict):
        raise EnglishError("The critic could not prepare a safe program summary.", stage="run")
    safe_questions = []
    for question in static_questions:
        if not isinstance(question, dict):
            continue
        safe = {key: question[key] for key in ("check", "severity", "question", "advisory", "operation")
                if key in question}
        safe_questions.append(safe)
    payload = {"program": summary, "static_questions": safe_questions}
    if _has_unsafe_text(payload):
        raise EnglishError("The request contains a character I cannot send safely to the critic.", stage="run")
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def parse_critic_reply(reply):
    def refuse(message):
        raise EnglishError(message, stage="run", recoverable=True)

    if reply is None:
        refuse("The critic returned no reply.")
    if not isinstance(reply, str):
        refuse("The critic reply must be a JSON array of questions.")
    try:
        items = json.loads(reply)
    except (ValueError, RecursionError):
        refuse("The critic reply must be a JSON array of questions.")
    if not isinstance(items, list) or len(items) > _CRITIC_QUESTION_LIMIT:
        refuse(f"The critic reply must be an array of at most {_CRITIC_QUESTION_LIMIT} questions.")
    questions = []
    for item in items:
        if not isinstance(item, str):
            refuse("Every critic question must be plain text.")
        question = item.strip()
        if not question:
            refuse("The critic reply cannot contain an empty question.")
        if len(question) > _CRITIC_QUESTION_LENGTH:
            refuse(f"A critic question cannot exceed {_CRITIC_QUESTION_LENGTH} characters.")
        categories = {unicodedata.category(character) for character in question}
        if "Cs" in categories:
            refuse("A critic question contains invalid Unicode.")
        if categories & {"Cc", "Cf"}:
            refuse("A critic question contains console-control text.")
        questions.append(question)
    return questions


FLIPPED = {">=": "<", "<": ">=", ">": "<=", "<=": ">", "==": "!=", "!=": "=="}


def _facts(condition, holds=True):
    """What a condition says about the order of two values: {("at least", a, b), ("not zero", a)}."""
    if isinstance(condition, SNot):
        return _facts(condition.inner, not holds)
    if isinstance(condition, SBool) and condition.op == ("and" if holds else "or"):
        return frozenset().union(*(_facts(part, holds) for part in condition.parts))
    if not isinstance(condition, SCmp) or condition.op not in FLIPPED:
        return frozenset()
    op = condition.op if holds else FLIPPED[condition.op]
    left, right = condition.left, condition.right
    if op in ("<", "<="):
        left, right, op = right, left, op.replace("<", ">")
    found = {("at least", identity(left), identity(right))} if op in (">", ">=", "==") else set()
    for value, other, above in ((left, right, True), (right, left, False)):
        if not isinstance(other, SConst) or isinstance(other.value, bool) or not isinstance(other.value, Number):
            continue
        beyond = other.value > 0 if above else other.value < 0
        if (op == "!=" and other.value == 0 or op == ">" and (beyond or other.value == 0)
                or op == ">=" and beyond or op == "==" and other.value != 0):
            found.add(("not zero", identity(value)))
    return frozenset(found)


def _is_guarded(step, facts):
    risky = []
    walk_nodes(step.expr, lambda node: risky.append(node) if isinstance(node, SBin) and node.op in "-/" else None)
    return bool(risky) and all(
        ("at least", identity(node.left), identity(node.right)) in facts if node.op == "-"
        else ("not zero", identity(node.right)) in facts
        for node in risky if not (node.op == "/" and isinstance(node.right, SConst) and node.right.value))


def stated_facts(taught):
    """What "works only when" promises about the roles of a verb or a worked-out value."""
    return frozenset().union(*(_facts(condition) for condition, _ in taught.pre_clauses))


def _changes_nothing(step):
    seen = []
    walk_statements((step,), seen.append)
    return all(isinstance(inner, (SNoop, SReturn, SFail, SIf, SSeq)) for inner in seen)


def _leaves(body):
    return bool(body) and isinstance(body[-1], (SReturn, SFail))


def guarded_lines(steps, facts=frozenset()):
    """Lines whose subtractions and divisions a condition around or before them has made safe."""
    found = []
    for step in steps or ():
        if isinstance(step, SSeq):
            found += guarded_lines(step.steps, facts)
        elif isinstance(step, SIf):
            otherwise = facts
            for condition, body in step.branches:
                found += guarded_lines(body, otherwise | _facts(condition))
                otherwise = otherwise | _facts(condition, holds=False)
            found += guarded_lines(step.else_steps, otherwise)
        elif isinstance(step, (SAssign, SReturn)) and _is_guarded(step, facts):
            found.append(step.line)
        if step is not None and not _changes_nothing(step):
            facts = frozenset()
        elif isinstance(step, SIf) and not step.else_steps and all(_leaves(body) for _, body in step.branches):
            facts = otherwise
    return found
