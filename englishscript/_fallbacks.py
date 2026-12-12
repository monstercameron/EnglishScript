from __future__ import annotations

import re

from .lexer import EnglishError, read_source


_INTERPRET = re.compile(
    r"^Interpret\s+(.+?)\s+as\s+(?:a|an)\s+(.+?)\s+using\s+a\s+model\s+and\s+(let|set)\s+(?:the\s+)?(.+?)\s+(be|to)\s+the\s+result\.?$",
    re.IGNORECASE,
)
_INTERPRET_HINT = re.compile(
    r"^interpret\b.*\bas\s+(?:a|an)\b.*\busing\s+a\s+model\b.*\b(?:let|set)\b.*\bthe\s+result\.?$",
    re.IGNORECASE,
)
_ORIGINS = (
    ("was read directly", "exact_read"),
    ("was inferred", "model_inferred"),
    ("was confirmed", "user_confirmed"),
    ("was derived", "rule_derived"),
)


def init_fallback_state(compiler):
    compiler.fallbacks_enabled = True


def _origin_owner(env, slot):
    current = env
    while current is not None:
        if slot in current.vars:
            return current
        current = current.parent
    return env


def store_origin(env, slot, origin):
    owner = _origin_owner(env, slot)
    key = ("method", slot)
    if origin is None:
        owner.provenance.pop(key, None)
    else:
        owner.provenance[key] = origin


def lookup_origin(env, slot):
    return _origin_owner(env, slot).provenance.get(("method", slot))


def origin_of(env, expr, value=...):
    direct = getattr(expr, "method_origin", None)
    if callable(direct):
        return direct(env)
    if direct is not None:
        if direct != "exact_read" or value is ... or value is not None:
            return direct
    slot = getattr(expr, "method_origin_slot", None)
    if slot is not None:
        return lookup_origin(env, slot)
    return None


def _compile_line(compiler, text):
    line = read_source(text, unit=compiler.unit)[0]
    return line, compiler.statement(line)


def _tagged(step, slot, origin):
    from .compiler import asking

    def run(env):
        step(env)
        value = env.get(slot)
        store_origin(env, slot, None if value is None else origin)

    run.sym = getattr(step, "sym", None)
    run.changes = getattr(step, "changes", False)
    return asking(run)


def _parse_target_type(compiler, text, line):
    source = read_source(f"Let value ({text}).", unit=compiler.unit)[0]
    from .compiler import Sentence

    fake = Sentence(source)
    fake.i = 3
    try:
        return compiler.bracket_type(fake)
    except EnglishError as error:
        raise EnglishError(f'I cannot interpret a value as "{text}".', line,
                           error.col, error.width, hint=error.hint, teach="conversion") from error


def interpret_ahead(sentence):
    return sentence.at_word("interpret") and _INTERPRET_HINT.fullmatch(sentence.line.text.strip()) is not None


def interpret(compiler, sentence):
    match = _INTERPRET.fullmatch(sentence.line.text.strip())
    if not match:
        sentence.fail(
            'Write "Interpret <value> as a date using a model and let <name> be the result."',
            teach="sentence_form",
        )
    source_text, target_text, action, name, join = match.groups()
    if (action.lower() == "let") != (join.lower() == "be"):
        sentence.fail('Use "let ... be the result" or "set ... to the result".', teach="sentence_form")
    target_type = _parse_target_type(compiler, target_text, sentence.line)
    target_name = " ".join(name.lower().split())
    from .compiler import opt

    optional_type = opt(target_type)
    if action.lower() == "set":
        binding = compiler.scope.find(target_name)
        if binding is None:
            sentence.fail(f'There is no value called "{target_name}" to set.', teach="unknown_name")
        if not compiler.fits(optional_type, binding.type):
            sentence.fail(
                f'Interpreting this as {compiler.describe(target_type)} may give nothing, but "{target_name}" '
                f'is {compiler.describe(binding.type)}.', teach="fit",
            )
        temporary = f"fallbackresult{compiler.uid()}"
        ask_name = temporary
    else:
        ask_name = target_name
        compiler.name_is_new(sentence, ask_name, sentence.peek(), local=compiler.scope is not compiler.globals)

    ask_text = (
        f'Ask the model "Interpret this value as {target_text}." about {source_text} and let '
        f'the {ask_name} ({target_text}, if any) be the reply.'
    )
    old_line = compiler.line
    ask_line, ask_step = _compile_line(compiler, ask_text)
    compiler.line = old_line
    if action.lower() == "set":
        set_line, set_step = _compile_line(compiler, f"Set {target_name} to {temporary}.")
        compiler.line = old_line

        def combined(env):
            ask_step(env)
            set_step(env)

        combined.sym = getattr(ask_step, "sym", None)
        combined.changes = getattr(set_step, "changes", False)
        return _tagged(combined, binding.slot, "model_inferred")
    return _tagged(ask_step, compiler.scope.find(target_name).slot, "model_inferred")


def confirm_ahead(sentence):
    return sentence.at_words("confirm") and re.search(r"\bwith\s+the\s+user\.?$", sentence.line.text.strip(), re.I) is not None


def confirm(compiler, sentence):
    sentence.next()
    sentence.eat_word("the")
    tokens = []
    while sentence.peek().kind == "WORD" and not sentence.at_words("with", "the", "user"):
        tokens.append(sentence.next())
    if not tokens:
        sentence.fail('After "Confirm" comes the name of a value.', teach="sentence_form")
    name = " ".join(token.low for token in tokens)
    binding = compiler.scope.find(name)
    if binding is None:
        sentence.fail(f'There is no value called "{name}" to confirm.', tokens[0], teach="unknown_name")
    sentence.expect_word("with")
    sentence.expect_word("the")
    sentence.expect_word("user")
    compiler.end(sentence)
    from .compiler import Expr, is_opt

    value = Expr(binding.type, lambda env, slot=binding.slot: env.get(slot))
    value.text = name
    value.span = (tokens[0].col, tokens[-1].end - tokens[0].col)
    for attribute in (
        "protected", "protected_from", "role_deps", "global_deps", "source_deps", "call_deps",
    ):
        setattr(value, attribute, getattr(binding, attribute))
    compiler.check_disclosure_sink(sentence, value, "a user confirmation")
    confirmation_name = f"confirmation{compiler.uid()}"
    prompt = f'Ask "Do you confirm this value: {{{name}}}? Answer yes or no." and let the {confirmation_name} (yes or no) be the reply.'
    old_line = compiler.line
    _, step = _compile_line(compiler, prompt)
    compiler.line = old_line
    clear_step = None
    if is_opt(binding.type) and not binding.fixed:
        _, clear_step = _compile_line(compiler, f"Set {name} to nothing.")
        compiler.line = old_line
    confirmation_slot = compiler.scope.find(confirmation_name).slot
    slot = binding.slot

    def run(env):
        if env.get(slot) is None:
            store_origin(env, slot, None)
            return
        prior_origin = lookup_origin(env, slot)
        step(env)
        answer = env.get(confirmation_slot)
        if answer is True:
            store_origin(env, slot, "user_confirmed")
        else:
            if answer is False and clear_step is not None:
                clear_step(env)
                store_origin(env, slot, None)
            elif prior_origin == "user_confirmed":
                store_origin(env, slot, None)
            else:
                store_origin(env, slot, prior_origin)

    run.sym = getattr(step, "sym", None)
    if run.sym is not None:
        from .prover import SIf, SIsNone, SNot, SSeq, SVar

        actions = [run.sym]
        if clear_step is not None and clear_step.sym is not None:
            not_confirmed = SNot(SVar(confirmation_slot, confirmation_name, "yes or no"))
            actions.append(SIf(((not_confirmed, (clear_step.sym,)),), (), sentence.line))
        present = SNot(SIsNone(SVar(slot, name, binding.type)))
        run.sym = SIf(((present, tuple(actions)),), (), sentence.line)
    from .compiler import asking

    return asking(run)


def propagate_derived(result, *inputs):
    def derived(env):
        origins = tuple(origin_of(env, item) for item in inputs)
        origins = tuple(origin for origin in origins if origin is not None)
        if not origins:
            return None
        if "model_inferred" in origins:
            return "model_inferred"
        return "rule_derived"

    result.method_origin = derived
    from ._policy_syntax import propagate_integrity
    return propagate_integrity(result, *inputs)


def origin_condition(compiler, sentence):
    start = sentence.i
    if sentence.peek().is_word("the"):
        start += 1
    visible = compiler.scope.visible()
    names = sorted(visible.keys(), key=lambda name: len(name.split()), reverse=True)
    for name in names:
        words = name.split()
        for suffix, origin in _ORIGINS:
            tail = suffix.split()
            expected = words + tail
            if all(sentence.peek(start - sentence.i + offset).is_word(word) for offset, word in enumerate(expected)):
                binding = visible[name]
                start_token = sentence.peek(start - sentence.i)
                sentence.i = start + len(expected)
                from .compiler import Expr

                slot = binding.slot
                out = Expr("truth", lambda env: lookup_origin(env, slot) == origin)
                out.protected = binding.protected
                out.protected_from = binding.protected_from
                out.integrity = binding.integrity
                out.integrity_from = binding.integrity_from
                if origin == "user_confirmed":
                    out.integrity = "verified"
                    out.integrity_from = None
                out.role_deps = binding.role_deps
                out.global_deps = binding.global_deps
                out.source_deps = binding.source_deps
                return compiler.stamp(sentence, out, start_token.col)
    return None
