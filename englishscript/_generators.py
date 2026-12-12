from __future__ import annotations

from fractions import Fraction

from .lexer import EnglishError
from .runtime import Env

MAX_GENERATOR_VALUES = 100_000
MAX_GENERATOR_STEPS = 10_000


class _YieldValue(BaseException):
    def __init__(self, value):
        self.value = value


class PullStream:
    def __init__(self, proc, frame, world):
        self.proc = proc
        self.frame = frame
        self.world = world
        self.index = 0
        self.values = 0
        self.steps = 0
        self.loop = None
        self.closed = False

    def __iter__(self):
        return self

    def __next__(self):
        if self.closed:
            raise StopIteration
        if self.loop is not None:
            try:
                value = self._pull_loop()
            except StopIteration:
                self.loop = None
            except BaseException:
                self.close()
                raise
            else:
                return self._gave(value)
        while self.index < len(self.proc.body):
            step = self.proc.body[self.index]
            self.index += 1
            if hasattr(step, "generator_loop"):
                self.loop = {"step": step, "items": None, "iterator": None, "index": 0}
                try:
                    value = self._pull_loop()
                except StopIteration:
                    self.loop = None
                    continue
                except BaseException:
                    self.close()
                    raise
                return self._gave(value)
            self.steps += 1
            if self.steps > MAX_GENERATOR_STEPS:
                self.close()
                raise EnglishError("This generator used too many steps before giving a value.", stage="run",
                                   recoverable=True, teach="loop_form")
            try:
                step(self.frame)
            except _YieldValue as yielded:
                return self._gave(yielded.value)
            except BaseException as error:
                from .compiler import _StopVerb
                if isinstance(error, _StopVerb):
                    self.close()
                    raise StopIteration
                self.close()
                raise
        self.close()
        raise StopIteration

    def _pull_loop(self):
        state = self.loop
        step = state["step"]
        if state["iterator"] is None:
            values = step.generator_loop["items"](self.frame)
            state["items"] = values
            state["iterator"] = iter(values)
        while True:
            self.steps += 1
            if self.steps > MAX_GENERATOR_STEPS:
                self.close()
                raise EnglishError("This generator used too many steps before giving a value.", stage="run",
                                   recoverable=True, teach="loop_form")
            try:
                item = next(state["iterator"])
            except StopIteration:
                close = getattr(state["items"], "close", None)
                if callable(close):
                    close()
                raise
            if step.generator_loop["group"] and getattr(item, "removed", False):
                continue
            state["index"] += 1
            if state["index"] > MAX_GENERATOR_VALUES:
                self.close()
                raise EnglishError("This generator gave too many values.", stage="run", recoverable=True,
                                   teach="loop_form")
            inner = Env(self.frame)
            inner.vars[step.generator_loop["name"]] = item
            if step.generator_loop.get("pos_name") is not None:
                inner.vars[step.generator_loop["pos_name"]] = Fraction(state["index"])
            try:
                step.generator_loop["give"](inner)
            except _YieldValue as yielded:
                return yielded.value
            except BaseException:
                self.close()
                raise

    def _gave(self, value):
        self.values += 1
        if self.values > MAX_GENERATOR_VALUES:
            self.close()
            raise EnglishError("This generator gave too many values.", stage="run", recoverable=True,
                               teach="loop_form")
        return value

    def close(self):
        if self.closed:
            return
        self.closed = True
        if self.loop is not None:
            source = self.loop.get("items")
            close = getattr(source, "close", None)
            if callable(close):
                close()
        self.loop = None
        self.frame = None
        self.proc = None
        self.world = None


def header_ahead(sentence):
    return sentence.peek().is_punct(",") and sentence.peek(1).is_word("giving") and sentence.peek(2).is_word("each")


def read_header(compiler, sentence):
    sentence.expect_punct(",")
    sentence.expect_word("giving", teach="verb_form")
    sentence.expect_word("each", hint='Write ", giving each (text):".', teach="verb_form")
    sentence.expect_punct("(")
    return compiler.bracket_type(sentence)


def give_ahead(sentence):
    return sentence.at_words("give", "the", "next", "value")


def give(compiler, sentence):
    proc = compiler.verb
    tok = sentence.peek()
    if proc is None or getattr(proc, "generator_type", None) is None:
        sentence.fail('"Give the next value" belongs inside a verb that says ", giving each (...)".',
                      tok, teach="loop_form")
    sentence.next()
    sentence.next()
    sentence.next()
    sentence.next()
    value = compiler.expr(sentence)
    compiler.need(sentence, value)
    wanted = proc.generator_type
    if not compiler.fits(value.type, wanted):
        sentence.fail_span(f'This generator gives {compiler.describe(wanted)}, but {value.text} is '
                           f'{compiler.describe(value.type)}.', value.span, teach="fit")
    value = compiler.settled(sentence, value, wanted)
    generator_loop = getattr(compiler, "_generator_loop_line", None)
    if sentence.line.indent != proc.line.indent + 2 and not (
        generator_loop is not None and sentence.line.indent == generator_loop.indent + 2
    ):
        sentence.fail('A generator gives a value directly in its body or directly inside one "For each".',
                      tok, teach="loop_form")
    compiler.end(sentence)
    proc.generator_yields = getattr(proc, "generator_yields", 0) + 1
    proc.generator_protected = getattr(proc, "generator_protected", False) or value.protected
    proc.generator_protected_from = getattr(proc, "generator_protected_from", None) or value.protected_from
    proc.generator_global_deps = frozenset(getattr(proc, "generator_global_deps", ())) | value.global_deps
    proc.generator_call_deps = frozenset(getattr(proc, "generator_call_deps", ())) | value.call_deps
    from .prover import SOpaque

    def step(env):
        raise _YieldValue(value.fn(env))

    step.generator_yield = True
    step.sym = SOpaque("a pull generator yield", sentence.line)
    return step


def source_ahead(compiler, sentence):
    matches = compiler.verbs_ahead(sentence)
    found = [(key, count, shape) for key, count in matches for shape in compiler.procs[key].shapes
             if getattr(shape, "generator_type", None) is not None]
    return found


def source(compiler, sentence):
    from .compiler import Expr, LIST, SOpaque, article, join_words, where
    matches = source_ahead(compiler, sentence)
    if not matches:
        return None
    if len(matches) != 1:
        sentence.fail("This generator call fits more than one definition.", sentence.peek(), teach="ambiguous_name")
    key, count, proc = matches[0]
    if proc._prescanned and compiler.verb is None and compiler.workout is None:
        sentence.fail(f'"{proc.verb}" is defined later in this file ({where(proc.line)}).',
                      sentence.peek(), teach="unknown_verb")
    sentence.i += count
    args = {}
    by_prep = {param.prep: param for param in proc.params}

    def take(param):
        if sentence.at_end():
            sentence.fail(f'The generator call stops too soon: it needs {article(param.name)} here.',
                          teach="verb_roles")
        compiler.choice_expected(sentence, param.type)
        value = compiler.expr(sentence)
        compiler.need(sentence, value)
        value = compiler.settled(sentence, value, param.type)
        if not compiler.fits(value.type, param.type):
            sentence.fail_span(f'The generator needs {article(param.name)} of {compiler.describe(param.type)}, '
                               f'but {value.text} is {compiler.describe(value.type)}.', value.span, teach="fit")
        args[param.name] = value

    if None in by_prep:
        take(by_prep[None])
    while not sentence.at_end():
        token = sentence.next()
        param = by_prep.get(token.low) if token.kind == "WORD" else None
        if param is None:
            sentence.fail(f'I don\'t know how "{token.text}" fits with the generator "{proc.verb}".', token,
                          teach="verb_roles")
        if param.name in args:
            sentence.fail(f'"{token.text}" appears twice.', token, teach="verb_roles")
        take(param)
    missing = [param for param in proc.params if param.name not in args]
    if missing:
        sentence.fail('The generator call is missing: ' + join_words(param.prep + " " +
                      article(param.name) for param in missing) + '.', teach="verb_roles")
    proc.used = True
    proc_args = {name: value for name, value in args.items()}
    if getattr(proc, "effects", None) is not None:
        compiler.merge_effects(proc.effects, proc_args)
    owner = compiler.verb or compiler.workout
    if owner is not None and getattr(owner, "effects", None) is not None and getattr(proc, "effects", None) is not None:
        tags = {param.name: compiler.owner_tag(args[param.name]) for param in proc.params}
        compiler.call_edges.append((owner, proc, tags, sentence.line))
    compiler.record_callable_ref(proc)
    if compiler.current_reaction_effects is not None:
        compiler.current_reaction_effects.called_procs.append((proc, sentence.line))
    for atomic in compiler.atomic_stack:
        atomic.called_procs.append((proc, sentence.line))
    for test in compiler.property_test_stack:
        test.called_procs.append((proc, set(compiler._active_abilities()), compiler.verb or compiler.workout, sentence.line))
    from . import _counterfactual_syntax as counterfactual_syntax
    counterfactual_syntax.record_counterfactual_call(compiler, proc, sentence.line)
    compiler.end(sentence)
    item_type = proc.generator_type
    stream = Expr(LIST + item_type, lambda env: _open(proc, args, env))
    stream.text = f'the stream from "{proc.verb}"'
    stream.span = (sentence.toks[0].col, sentence.toks[-2].end)
    stream.protected = bool(getattr(proc, "generator_protected", False) or any(v.protected for v in args.values()))
    stream.protected_from = getattr(proc, "generator_protected_from", None) or next(
        (v.protected_from for v in args.values() if v.protected), None)
    stream.integrity = "unverified"
    stream.integrity_from = f'the pull generator "{proc.verb}"'
    stream.global_deps = frozenset(getattr(proc, "generator_global_deps", ())) | frozenset().union(
        *(value.global_deps for value in args.values()))
    stream.call_deps = frozenset({id(proc)}) | frozenset(getattr(proc, "generator_call_deps", ())) | frozenset().union(
        *(value.call_deps for value in args.values()))
    stream.role_deps = frozenset().union(*(value.role_deps for value in args.values()))
    stream.field_deps = frozenset().union(*(value.field_deps for value in args.values()))
    stream.source_deps = frozenset().union(*(value.source_deps for value in args.values()))
    stream.sym = SOpaque(f'a pull generator "{proc.verb}"', sentence.line)
    return stream


def _open(proc, args, env):
    world = env.world
    frame = Env(world.globals)
    for param in proc.params:
        frame.vars[param.name] = args[param.name].fn(env)
    return PullStream(proc, frame, world)


def call_refusal(sentence, proc):
    if getattr(proc, "generator_type", None) is not None:
        sentence.fail(f'"{proc.verb.capitalize()}" gives a pull stream and can only be used in "For each".',
                      sentence.peek(), teach="loop_form")


def finish_check(sentence, proc):
    if getattr(proc, "generator_type", None) is None:
        return
    if not getattr(proc, "generator_yields", 0):
        sentence.fail(f'"{proc.verb.capitalize()}" must give at least one value.',
                      sentence.peek(), teach="loop_form")
    pending = list(proc.line.children)
    while pending:
        line = pending.pop()
        if line.text.strip().lower() == "before leaving:":
            sentence.fail('A pull generator cannot use "Before leaving:"; its cursor is cleaned up when it closes.',
                          sentence.toks[0], teach="loop_form")
        pending.extend(line.children)



def check_producers(compiler, linting=False):
    errors = []
    global_slots = set(compiler.globals.names)
    for proc in compiler._all_procs():
        if getattr(proc, "generator_type", None) is None:
            continue
        wait = getattr(proc, "actual_waits", None)
        if wait is not None:
            line, chain = wait
            via = " through " + " -> ".join(chain) if chain else ""
            errors.append(EnglishError(
                f'"{proc.verb.capitalize()}" is a pull generator and cannot wait for an answer{via}.',
                line or proc.line, stage="compile",
                hint="Move the wait outside the producer and give the resulting value as an input.",
                teach="loop_form",
            ))
            continue
        effects = getattr(proc, "actual_effects", {}) or {}
        if effects:
            category = next(iter(effects))
            if category in ("model", "judge"):
                line, chain = effects[category]
                via = " through " + " -> ".join(chain) if chain else ""
                errors.append(EnglishError(
                    f'"{proc.verb.capitalize()}" is a pull generator and cannot wait for an answer from a {category}{via}.',
                    line or proc.line, stage="compile",
                    hint="Move the wait outside the producer and give the resulting value as an input.",
                    teach="loop_form",
                ))
            else:
                line, chain = effects[category]
                via = " through " + " -> ".join(chain) if chain else ""
                errors.append(EnglishError(
                    f'"{proc.verb.capitalize()}" is a pull generator and cannot perform the external effect "{category}"{via}.',
                    line or proc.line, stage="compile",
                    hint="Keep the producer read-only; perform external actions in the consumer.",
                    teach="loop_form",
                ))
            continue
        if getattr(proc, "actual_asks_user", None) is not None or getattr(proc, "actual_ends", None) is not None:
            errors.append(EnglishError(
                f'"{proc.verb.capitalize()}" is a pull generator and cannot wait for user input or end the program.',
                proc.line, stage="compile",
                hint="Keep the producer read-only; perform interaction in the consumer.",
                teach="loop_form",
            ))
            continue
        boundary = proc.effects.boundary
        locals_ = set(boundary.names.values()) if boundary is not None else set()
        writes = []
        for key, _, line in proc.effects.changes:
            if key and key[0] == "var" and len(key) > 1:
                binding = key[1]
                slot = getattr(binding, "slot", None)
                if binding in locals_ or (slot is not None and slot not in global_slots):
                    continue
            writes.append((key, line))
        if writes:
            _, line = writes[0]
            errors.append(EnglishError(
                f'"{proc.verb.capitalize()}" is a pull generator and cannot change world state.',
                line or proc.line, stage="compile",
                hint="Move the change to the consumer after the value has been yielded.",
                teach="loop_form",
            ))
            continue
        pending = [proc]
        seen = set()
        opaque = None
        while pending and opaque is None:
            current = pending.pop()
            if id(current) in seen:
                continue
            seen.add(id(current))
            if getattr(current, "uses_opaque_verb", False) or getattr(current, "uses_contract_dispatch", False):
                opaque = current
                break
            effects = getattr(current, "effects", None)
            if effects is not None:
                pending.extend(callee for callee, _ in getattr(effects, "called_procs", ()))
                pending.extend(workout for workout, _ in getattr(effects, "called_workouts", ()))
            pending.extend(getattr(current, "referenced_callables", ()))
        if opaque is not None:
            errors.append(EnglishError(
                f'"{proc.verb.capitalize()}" is a pull generator and calls behavior whose effects cannot be checked.',
                proc.line, stage="compile",
                hint="Use only verbs and worked-out values with declared, checkable effects.",
                teach="loop_form",
            ))
    if errors:
        if linting and compiler.lint is not None:
            for error in errors:
                compiler.lint.add(error, "error")
        else:
            raise errors[0]
