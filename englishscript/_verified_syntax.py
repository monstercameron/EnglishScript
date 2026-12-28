from __future__ import annotations

import re

from .lexer import EnglishError
from . import _verified_calculation


_HEADER = re.compile(
    r"^Ask the model for a verified (calculation\s*\((.+)\)|rule) called ([\w -]+?) for \"([^\"]+)\":$",
    re.IGNORECASE,
)
_INPUT = re.compile(r"^The ([\w -]+?) \((.+)\)\.$", re.IGNORECASE)
_INPUTS = re.compile(r"^Inputs:$", re.IGNORECASE)
_PROOF = re.compile(r"^In every case,\s*(.+)\.$", re.IGNORECASE)


class _VerifiedDefinition(dict):
    @property
    def unit(self):
        return self["unit"]


def init_verified_state(compiler):
    from .compiler import View

    compiler.verified_calculations = View(
        lambda key, spec: compiler.can_see(spec["unit"], key),
        compiler.index_words,
    )


def is_definition_ahead(sentence):
    return sentence.at_words("ask", "the", "model", "for", "a", "verified")


def call_ahead(compiler, sentence):
    if sentence.peek().kind != "WORD":
        return None
    for key, spec in compiler.verified_calculations.items():
        words = key.split()
        if all(sentence.peek(i).is_word(word) for i, word in enumerate(words)) and sentence.peek(len(words)).is_word("with"):
            return key, spec
    return None


def _line_text(line):
    return line.text.strip()


def _parse_input(line):
    match = _INPUT.fullmatch(_line_text(line))
    if not match:
        return None
    name, declaration = match.groups()
    if "," in declaration:
        type_name, bound = declaration.split(",", 1)
        bound = bound.strip()
        if bound.lower() == "if any":
            type_name += ", if any"
            bound = None
    else:
        type_name, bound = declaration, None
    return {"name": name.strip(), "type_text": type_name.strip(), "bound": bound,
            "type_col": line.text.find("(") + 1}


def _read_type(compiler, line, type_text, col):
    from .compiler import Sentence
    from .lexer import read_source

    fake = read_source(f"Let x ({type_text}).")[0]
    delta = col - fake.tokens[3].col
    tokens = [type(token)(token.kind, token.text, token.col + delta, token.value) for token in fake.tokens[2:]]
    sentence = Sentence(line, tokens)
    sentence.i = 1
    return compiler.bracket_type(sentence)


def _symbolic_contract(compiler, name, return_type, inputs, proofs, line):
    from .compiler import Binding, Param, Scope, Workout
    from .lexer import read_source
    from .pgre import _normalize_bound

    params = [Param(item["name"], item["type"], None) for item in inputs]
    workout = Workout(name, return_type, params, line)
    scope = Scope(compiler.scope)
    for param in params:
        slot = param.name.lower()
        scope.names[slot] = Binding(param.name, param.type, slot=slot)
    saved_workout = compiler.workout
    saved_has_promises = compiler.has_promises
    compiler.workout = workout
    try:
        contract_lines = []
        for item in inputs:
            bound = item.get("bound")
            condition = _normalize_bound(item["name"], bound) if bound else None
            if condition:
                contract_lines.extend(read_source(
                    f"This value works only when {condition}.", unit=compiler.unit
                ))
        for proof in proofs:
            contract_lines.extend(read_source(f"By the end, {proof}.", unit=compiler.unit))
        compiler.parse_contracts(contract_lines, scope, workout, is_workout=True)
    finally:
        compiler.workout = saved_workout
        compiler.has_promises = saved_has_promises
    return workout


def _checked_type_prelude(compiler, types):
    from .compiler import base

    declarations = []
    included = set()
    visiting = set()

    def include(type_):
        key = base(type_)
        if key in included:
            return
        if key in visiting:
            raise ValueError("A verified calculation's input types contain a cycle.")
        visiting.add(key)
        refinement = compiler.refinements.get(key)
        if refinement is not None:
            if refinement.base_type not in ("number", "money", "percent", "time"):
                visiting.remove(key)
                return
            if (refinement.line is None or refinement.line.children
                    or refinement.pattern_ref is not None or refinement.semantic_rules is not None):
                visiting.remove(key)
                return
            if refinement.parent:
                include(refinement.parent)
            declarations.append(refinement.line.text.strip())
            included.add(key)
            visiting.remove(key)
            return
        choice = compiler.choice_sets.get(key)
        if choice is not None:
            if (choice.line is None or choice.line.children or choice.payloads
                    or choice.meanings):
                visiting.remove(key)
                return
            declarations.append(choice.line.text.strip())
            included.add(key)
        visiting.remove(key)

    for type_ in types:
        include(type_)
    return "\n".join(declarations)


def parse_definition(compiler, lines, index):
    line = lines[index]
    if line.terminator != ":":
        raise EnglishError('A verified calculation opens a block with a colon.', line, teach="colon")
    match = _HEADER.fullmatch(_line_text(line))
    if not match:
        raise EnglishError(
            'Write "Ask the model for a verified calculation (<type>) called <name> for \"<purpose>\":".',
            line, teach="sentence_form",
        )
    form, return_type, name, purpose = match.groups()
    if form.lower() == "rule":
        return_type = "yes or no"
    else:
        return_type = _read_type(compiler, line, return_type, line.text.find("(") + 1)
    inputs = []
    proofs = []
    input_names = set()
    for child in line.children:
        text = _line_text(child)
        if _INPUTS.fullmatch(text):
            for item in child.children:
                parsed = _parse_input(item)
                if parsed is None:
                    raise EnglishError("Each input names a value, its type and optional bounds.", item,
                                       teach="sentence_form")
                parsed["type"] = _read_type(compiler, item, parsed.pop("type_text"), parsed.pop("type_col"))
                input_key = parsed["name"].lower()
                if input_key in input_names:
                    raise EnglishError(f'The input "{parsed["name"]}" is listed more than once.', item,
                                       teach="sentence_form")
                input_names.add(input_key)
                inputs.append(parsed)
        else:
            proof = _PROOF.fullmatch(text)
            if proof:
                proofs.append(proof.group(1).strip())
            else:
                raise EnglishError('A verified definition contains "Inputs:" or "In every case, ...".',
                                   child, teach="sentence_form")
    if not inputs:
        raise EnglishError('A verified calculation needs an "Inputs:" list.', line, teach="sentence_form")
    if not proofs:
        raise EnglishError('A verified calculation needs at least one "In every case" rule.', line,
                           teach="sentence_form")
    symbolic_workout = _symbolic_contract(compiler, name.strip(), return_type, inputs, proofs, line)
    type_prelude = _checked_type_prelude(
        compiler, [return_type, *(item["type"] for item in inputs)]
    )
    key = name.strip().lower()
    if key in compiler.verified_calculations:
        raise EnglishError(f'A verified calculation called "{name.strip()}" is already defined.', line,
                           teach="sentence_form")
    spec = _VerifiedDefinition({
        "name": name.strip(),
        "key": key,
        "purpose": purpose,
        "return_type": return_type.strip(),
        "inputs": tuple(inputs),
        "proofs": tuple(proofs),
        "line": line,
        "unit": compiler.unit,
        "slot": "\0verified calculation " + key,
        "symbolic_workout": symbolic_workout,
        "type_prelude": type_prelude,
    })
    compiler.verified_calculations[key] = spec
    compiler.asks = True
    compiler.record_effect("model", line)

    def step(env):
        artifact = request_verified_calculation(env.world, spec)
        env.vars[spec["slot"]] = artifact

    from .prover import SAsk
    step.sym = SAsk(spec["slot"], spec["name"], "model", "text", line, prompt=purpose)
    step.line = line
    from .compiler import asking
    return index + 1, asking(step)


def parse_call(compiler, sentence, found):
    from .compiler import Expr, SUnknown, SWorkout

    key, spec = found
    start = sentence.peek().col
    for _ in key.split():
        sentence.next()
    sentence.expect_word("with")
    expressions = {}
    by_name = {item["name"].lower(): item for item in spec["inputs"]}
    while not sentence.at_end():
        item = None
        item_words = ()
        for name, candidate in by_name.items():
            words = tuple(name.split())
            if len(words) > len(item_words) and all(
                sentence.peek(i).is_word(word) for i, word in enumerate(words)
            ):
                item, item_words = candidate, words
        if item is None:
            sentence.fail(f'"{spec["name"]}" has no input called "{sentence.peek().text}".',
                          teach="sentence_form")
        for _ in item_words:
            sentence.next()
        sentence.expect_word("as")
        value = compiler.whole_value(sentence)
        wanted = item["type"]
        if not compiler.fits(value.type, wanted):
            sentence.fail_span(
                f'"{item["name"]}" is {compiler.describe(wanted)}, but {value.text} is {compiler.describe(value.type)}.',
                value.span, teach="fit",
            )
        name = item["name"].lower()
        if name in expressions:
            sentence.fail(f'"{item["name"]}" is given more than once.', teach="sentence_form")
        expressions[name] = value
        if not sentence.at_end():
            sentence.expect_word("and")
    missing = [item["name"] for item in spec["inputs"] if item["name"].lower() not in expressions]
    if missing:
        joined = " and ".join(missing)
        raise EnglishError(f'"{spec["name"]}" expects values for: {joined}.', sentence.line,
                           sentence.peek().col, 1, teach="fit")
    value_exprs = dict(expressions)
    result_type = spec["return_type"]

    def run(env):
        try:
            artifact = env.get(spec["slot"])
        except KeyError as error:
            raise EnglishError(f'The verified calculation "{spec["name"]}" has not been established yet.',
                               spec["line"], stage="run", recoverable=True, teach="rule_broken") from error
        values = {name: value.fn(env) for name, value in value_exprs.items()}
        try:
            return artifact.evaluator(values)
        except ValueError as error:
            raise EnglishError(str(error), sentence.line, stage="run", recoverable=True,
                               teach="rule_broken") from error

    out = Expr(result_type, run)
    compiler.propagate_privacy(out, *value_exprs.values())
    args = tuple(value_exprs[item["name"].lower()].sym for item in spec["inputs"])
    if all(arg is not None for arg in args):
        out.sym = SWorkout(spec["symbolic_workout"], args, sentence.line)
    else:
        out.sym = SUnknown(result_type, "a verified calculation's result is not followed")
    return compiler.stamp(sentence, out, start)


def request_verified_calculation(world, spec):
    from .compiler import ask_model, no_model

    if world.model is None and world.active_handler("model") is None:
        raise no_model()
    listed_inputs = "\n".join(
        f'- {item["name"]} ({item["type"]}{", " + item["bound"] if item.get("bound") else ""})'
        for item in spec["inputs"]
    )
    listed_proofs = "\n".join(f"- In every case, {rule}." for rule in spec["proofs"])
    request = (
        f'Write only the complete EnglishScript body for a pure verified calculation called "{spec["name"]}". '
        f'Its purpose is {spec["purpose"]!r}. It returns {spec["return_type"]}.\n'
        f"Inputs:\n{listed_inputs}\nRequired rules:\n{listed_proofs}\n"
        "Use only deterministic arithmetic, logic and piecewise If/Otherwise. Do not use loops, recursion, "
        "outside names, world reads, model or judge calls, or effects. Return the answer with "
        '"The answer is ...".'
    )
    complaint = None
    for attempt in range(3):
        about = f"{request}\n\nAttempt {attempt + 1} of 3."
        if complaint is not None:
            about += f"\nThe previous reply was rejected: {complaint}\nRevise it."
        candidate = ask_model(
            world,
            "Write a verified calculation body.",
            about,
            {"type": "text", "choices": None, "items": None, "optional": False},
        )
        artifact, error = _verified_calculation.verify_candidate_calculation(
            candidate,
            list(spec["inputs"]),
            spec["return_type"],
            list(spec["proofs"]),
            type_prelude=spec["type_prelude"],
        )
        if artifact is not None:
            return artifact
        complaint = error or "The calculation could not be verified."
    raise EnglishError(
        f'The model could not provide a verified calculation called "{spec["name"]}" after three attempts: {complaint}',
        spec["line"], stage="run", recoverable=True, teach="bad_reply",
    )
