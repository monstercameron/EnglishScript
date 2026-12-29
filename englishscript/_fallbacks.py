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
_READ = re.compile(
    r"^First,\s+read\s+(.+?)\s+as\s+(?:a|an)\s+(.+?)(?:\s+and\s+let\s+(?:the\s+)?(.+?)\s+be\s+the\s+result)?\.?$",
    re.IGNORECASE,
)
_ASK_USER = re.compile(
    r"^Ask\s+the\s+user\s+(.+?)\s+and\s+let\s+(?:the\s+)?(.+?)\s+\((.+?)\)\s+be\s+the\s+reply\.?$", re.IGNORECASE,
)
_ORIGINS = (
    ("was read directly", "exact_read"),
    ("was parsed", "exact_read"),
    ("was inferred", "model_inferred"),
    ("was confirmed", "user_confirmed"),
    ("was derived", "rule_derived"),
)


def init_fallback_state(compiler):
    compiler.fallbacks_enabled = True
    compiler.readings = []


def _origin_owner(env, slot):
    current = env
    while current is not None:
        if slot in current.vars:
            return current
        current = current.parent
    return env


def store_origin(env, slot, origin):
    known = _origin_owner(env, slot).provenance
    if origin is not None:
        known[("method", slot)] = origin
        env.world.has_origins = True
    elif known:
        known.pop(("method", slot), None)


def lookup_origin(env, slot):
    known = _origin_owner(env, slot).provenance
    return known.get(("method", slot)) if known else None


def origin_of(env, expr, value=...):
    """How the value of `expr` was obtained: one of _ORIGINS, or None when nothing is known of it."""
    if value is None:
        return None
    if expr.method_origin_slot is not None:
        return lookup_origin(env, expr.method_origin_slot)
    if not env.world.has_origins and all(
            part != "exact_read" if type(part) is str else part.asks_kind is None for part in expr.origin_parts):
        return expr.method_origin
    found = {_part_origin(env, part) for part in expr.origin_parts}
    if "model_inferred" in found:
        return "model_inferred"
    if expr.method_origin is not None:
        return expr.method_origin
    return "rule_derived" if found - {None} else None


def _part_origin(env, part):
    if part == "exact_read":
        return part
    if isinstance(part, str):
        return lookup_origin(env, part[1:])
    if part.asks_kind is not None:
        return "model_inferred"
    effects = getattr(part, "effects", None)
    if effects is None or not env.world.has_origins:
        return None
    root = env.world.globals
    read = {lookup_origin(root, key[1].slot) for key, _ in effects.reads
            if key[0] == "var" and key[1].slot in root.vars}
    return "model_inferred" if "model_inferred" in read else "rule_derived" if read - {None} else None


def propagate_origins(target, *sources):
    """`target` is worked out from `sources`. Collections and bindings carry no origin of their own."""
    if not hasattr(target, "origin_parts"):
        return
    parts = target.origin_parts
    for source in sources:
        if not hasattr(source, "origin_parts"):
            continue
        own = source.origin_parts
        if source.method_origin_slot is not None:
            own += ("$" + source.method_origin_slot,)
        if source.method_origin is not None:
            own += (source.method_origin,)
        parts += tuple(part for part in own if part not in parts)
    target.origin_parts = parts


def _traced(expr):
    return expr.method_origin_slot is not None or expr.method_origin is not None or bool(expr.origin_parts)


def handed_over(origin):
    """The origin a value keeps on its way into or out of a verb. A person confirmed the variable they were
    shown, not whatever another verb goes on to call by that value."""
    return "rule_derived" if origin == "user_confirmed" else origin


def traced_args(args):
    return tuple((name, value) for name, value in args.items() if _traced(value))


def pass_origins(env, frame, args):
    for name, value in args:
        origin = handed_over(origin_of(env, value, frame.vars[name]))
        if origin is not None:
            store_origin(frame, name, origin)


def mark_inferred(env, slot):
    store_origin(env, slot, None if env.vars[slot] is None else "model_inferred")


def inferred_sym(optional):
    from .prover import SMethodOrigin

    return SMethodOrigin(frozenset(("model_inferred", None) if optional else ("model_inferred",)))


def untraced_sym():
    from .prover import SMethodOrigin

    return SMethodOrigin(frozenset((None,)))


def origin_sym(expr):
    """What the prover may assume about the origin of `expr`, or None for any origin."""
    from .compiler import is_opt
    from .prover import SMethodOrigin

    if expr.method_origin_slot is not None:
        return SMethodOrigin(copied=expr.method_origin_slot)
    if any(not isinstance(part, str) for part in expr.origin_parts):
        return None
    parts = tuple(SMethodOrigin(frozenset((part,))) if part == "exact_read" else SMethodOrigin(copied=part[1:])
                  for part in expr.origin_parts)
    if expr.method_origin is not None:
        if parts:
            return None
        return SMethodOrigin(frozenset((expr.method_origin, None)))
    return SMethodOrigin(parts=parts, optional=is_opt(expr.type)) if parts else untraced_sym()


def _compile_line(compiler, text, original):
    """Compile `text` in the place of the `original` sentence, with the block under it. A message shows the original."""
    line = _in_place(compiler, text, original)
    try:
        step = compiler.if_chain([line], 0)[1] if line.terminator == ":" else compiler.statement(line)
    except EnglishError as error:
        if error.line is line:
            error.line, error.col, error.width = original, original.indent, max(1, len(original.text.strip()))
        raise
    return line, step


def _in_place(compiler, text, original):
    opens = text.endswith(":")
    line = read_source(f"{text}\n  Stop." if opens else text, unit=compiler.unit)[0]
    line.number, line.end_number, line.indent = original.number, original.end_number, original.indent
    line.children = original.children
    return line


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


def interpret_ahead(compiler, sentence):
    return sentence.at_word("interpret") and _INTERPRET_HINT.fullmatch(_whole(compiler, sentence)) is not None


def _whole(compiler, sentence):
    """The sentence, with the value it fills in when it stands after "First, read ..."."""
    text = sentence.line.text.strip()
    if compiler.readings and re.search(r"\busing\s+a\s+model\.?$", text, re.I):
        return f"{text.rstrip('.')} and set {compiler.readings[-1][0]} to the result."
    return text


def reading_ahead(line):
    return line.tokens[0].is_word("first") and _READ.fullmatch(line.text.strip()) is not None


def reading_chain(compiler, lines, i):
    """First, read <value> as a <type>. If that fails: ... If the <type> remains unknown: ..."""
    from .compiler import Sentence, carry_out, may_wait
    from .prover import SNoop, SSeq

    line = lines[i]
    source_text, target_text, name = _READ.fullmatch(line.text.strip()).groups()
    name = " ".join((name or target_text).lower().split())
    compiler.line = line
    compiler.needs_block(Sentence(line), False)
    steps = [_compile_line(compiler, f"Let {name} ({target_text}, if any) be {source_text} as a {target_text}.", line)[1]]
    i += 1
    unknown = ["if", *name.split(), "remains", "unknown"]
    while i < len(lines):
        words = [tok.low for tok in lines[i].tokens if tok.kind == "WORD" and not tok.is_word("the")]
        if not compiler.is_if_fails(lines[i]) and words != unknown:
            break
        if compiler.is_if_fails(lines[i]) and (len(steps) > 1 or len(words) != 3):
            break
        compiler.line = lines[i]
        compiler.needs_block(Sentence(lines[i]), True)
        compiler.readings.append((name, target_text))
        try:
            steps.append(_compile_line(compiler, f"If {name} is nothing:", lines[i])[1])
        finally:
            compiler.readings.pop()
        i += 1

    def step(env):
        for each in steps:
            each(env)

    step.sym = SSeq(tuple(getattr(each, "sym", None) or SNoop(line=line) for each in steps))
    step.changes = any(getattr(each, "changes", False) for each in steps)
    if may_wait(steps):
        step.waits = lambda env: carry_out(steps, env)
    return i, step


def ask_user_ahead(compiler, sentence):
    return bool(compiler.readings) and _ASK_USER.fullmatch(sentence.line.text.strip()) is not None


def ask_user(compiler, sentence):
    """Ask the user <text> and let the <name> (<type>) be the reply, for the value being read."""
    question, name, type_text = _ASK_USER.fullmatch(sentence.line.text.strip()).groups()
    wanted = compiler.readings[-1][0]
    if " ".join(name.lower().split()) != wanted:
        sentence.fail(f'This reply fills in "{wanted}", so write "let the {wanted} ({type_text}) be the reply".',
                      teach="ask_form")
    line = sentence.line
    temporary = f"fallbackreply{compiler.uid()}"
    _, ask_step = _compile_line(compiler, f"Ask {question} and let {temporary} ({type_text}) be the reply.", line)
    _, set_step = _compile_line(compiler, f"Set {wanted} to {temporary}.", line)
    return _both(ask_step, set_step)


def _both(first, second):
    from .compiler import asking
    from .prover import SNoop, SSeq

    def run(env):
        first(env)
        second(env)

    run.sym = SSeq(tuple(getattr(each, "sym", None) or SNoop() for each in (first, second)))
    run.changes = getattr(second, "changes", False)
    return asking(run)


def interpret(compiler, sentence):
    match = _INTERPRET.fullmatch(_whole(compiler, sentence))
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
        if binding is None and "'s " not in target_name:
            sentence.fail(f'There is no value called "{target_name}" to set.', teach="unknown_variable")
        if binding is not None and not compiler.fits(optional_type, binding.type):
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
    ask_line, ask_step = _compile_line(compiler, ask_text, sentence.line)
    compiler.line = old_line
    if action.lower() == "set":
        try:
            set_line, set_step = _compile_line(compiler, f"Set {name} to {temporary}.", sentence.line)
        except EnglishError as error:
            if temporary not in error.message.lower():
                raise
            compiler.line = old_line
            sentence.fail(f'Interpreting this as {compiler.describe(target_type)} may give nothing, so "{name}" '
                          'cannot hold it.', hint='Use "and let ... be the result", then check it for nothing.',
                          teach="fit")
        compiler.line = old_line

        return _both(ask_step, set_step)
    from .compiler import asking

    return asking(ask_step)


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
        sentence.fail(f'There is no value called "{name}" to confirm.', tokens[0], teach="unknown_variable")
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
    _, step = _compile_line(compiler, prompt, sentence.line)
    compiler.line = old_line
    clear_step = None
    if is_opt(binding.type) and not binding.fixed:
        _, clear_step = _compile_line(compiler, f"Set {name} to nothing.", sentence.line)
        compiler.line = old_line
    if not binding.fixed:
        compiler.affects("set", ("var", binding), binding)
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
        from .prover import SAssign, SCmp, SConst, SIf, SIsNone, SMethodOrigin, SNot, SSeq, SVar

        def keeping(origins):
            return SAssign("var", slot, None, SVar(slot, name, binding.type), sentence.line, name=name,
                           val_type=binding.type, expr_text=name, origin=origins)

        confirmed = SCmp("==", SVar(confirmation_slot, confirmation_name, "yes or no"), SConst(True, "yes or no"))
        refused = keeping(None) if clear_step is None or clear_step.sym is None else clear_step.sym
        actions = [run.sym, SIf(((SNot(confirmed), (refused,)),),
                                (keeping(SMethodOrigin(frozenset(("user_confirmed",)))),), sentence.line)]
        present = SNot(SIsNone(SVar(slot, name, binding.type)))
        run.sym = SIf(((present, tuple(actions)),), (), sentence.line)
    from .compiler import asking

    return asking(run)


def origin_condition(compiler, sentence):
    start = sentence.i
    if sentence.peek().is_word("the"):
        start += 1
    visible = compiler.scope.visible()
    names = sorted(visible.keys(), key=lambda name: len(name.split()), reverse=True)
    for name in names:
        words = name.split()
        for suffix, origin in _ORIGINS:
            verb, *tail = suffix.split()
            expected = next((form for form in (words + [verb] + tail, words + [verb, "not"] + tail)
                             if all(sentence.peek(start - sentence.i + offset).is_word(word)
                                    for offset, word in enumerate(form))), None)
            if expected is not None:
                binding = visible[name]
                start_token = sentence.peek(start - sentence.i)
                sentence.i = start + len(expected)
                from .compiler import Expr
                from .prover import SHasOrigin

                slot = binding.slot
                out = Expr("truth", lambda env: lookup_origin(env, slot) == origin)
                if not (binding.fixed and slot in compiler.globals.names):
                    out.sym = SHasOrigin(slot, origin)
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
                if "not" in expected[len(words):]:
                    out = compiler.negate(out)
                return compiler.stamp(sentence, out, start_token.col)
    return None
