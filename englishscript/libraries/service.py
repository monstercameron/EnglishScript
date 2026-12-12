import json
from contextlib import contextmanager
from contextvars import ContextVar

from ..lexer import EnglishError
from ..runtime import from_json_text, read_reply, to_json_text

NAME = "service"
SOURCE = ""
_exchange = ContextVar("service_exchange", default=None)


@contextmanager
def exchange(**sources):
    outputs = []
    token = _exchange.set((sources, outputs))
    try:
        yield outputs
    except BaseException:
        outputs.clear()
        raise
    finally:
        _exchange.reset(token)


def current():
    channel = _exchange.get()
    if channel is None:
        raise EnglishError("This program needs a service host.", stage="run")
    return channel


def words(s, until=()):
    parts = []
    while s.peek().kind == "WORD" and s.peek().low not in until:
        parts.append(s.next().low)
    if not parts:
        s.fail("Give the name of the service field or destination here.")
    return "_".join(parts)


def inputs(compiler, s):
    from ..compiler import SAsk, SSeq, Sentence
    compiler.needs_block(s, True)
    s.next()
    s.eat_word("the")
    origin = words(s)
    compiler.end(s)
    fields = []
    symbols = []
    for line in s.line.children:
        row = Sentence(line)
        compiler.needs_block(row, False)
        start = row.i
        key = words(row, ("as",))
        if not row.eat_word("as"):
            row.i = start
        name, toks, kind, tok = compiler.reply_name(row, "Give a name and its type.", "ask_form", after="as")
        schema, definitions = compiler.json_type_spec_with_defs(row, kind)
        default = None
        if row.eat_word("or"):
            default = compiler.expr(row)
            compiler.need(row, default)
            if default.type != kind:
                row.fail("The default must have the same type as the field.", tok)
            compiler.check_disclosure_sink(row, default, "a service default")
        compiler.end(row)
        slot = compiler.bind_reply(row, name, toks, kind, source=origin, integrity="unverified", integrity_from=origin)
        fields.append((key, slot, kind, schema, definitions, default))
        symbols.append(SAsk(slot, name, "ask", kind, line))

    def step(env):
        sources, _ = current()
        if origin not in sources:
            raise EnglishError(f"Missing service source {origin}.", stage="run")
        source = sources[origin]
        for key, slot, kind, schema, definitions, default in fields:
            try:
                raw = source[key]
            except KeyError:
                if default is None:
                    raise EnglishError(f"Missing {key} in {origin}.", stage="run")
                env.vars[slot] = default.fn(env)
                continue
            if isinstance(raw, str) and kind in ("number", "money", "percent", "yes or no"):
                value = read_reply(raw, kind)
            else:
                value = from_json_text(json.dumps(raw, allow_nan=False), schema, definitions)
            if value is None:
                raise EnglishError(f"Check the type of {key} in {origin}.", stage="run")
            env.vars[slot] = value
    step.sym = SSeq(tuple(symbols))
    return step


def statement(compiler, s):
    from ..compiler import SOutput
    compiler.no_change_here(s, "use a service")
    compiler.record_effect("web", s.line)
    if s.at_word("from"):
        return inputs(compiler, s)
    compiler.needs_block(s, False)
    operation = s.next().low
    if operation == "reply":
        s.expect_word("with")
    value = compiler.expr(s)
    compiler.need(s, value)
    compiler.check_disclosure_sink(s, value, "the service")
    if operation in ("save", "submit"):
        record = compiler.kinds.get(value.type)
        if record is None or not record.is_record:
            s.fail_span("Save and Submit need a record.", value.span, teach="fit")
    destination = action = None
    if operation == "save":
        s.expect_word("in")
        destination = words(s)
    if operation == "submit":
        s.expect_word("to")
        destination = words(s, ("for",))
        s.expect_word("for")
        action = words(s)
    compiler.end(s)
    kind = compiler.runtime_type(value.type)
    schema, definitions = compiler.json_type_spec_with_defs(s, value.type)

    def step(env):
        _, outputs = current()
        payload = to_json_text(value.fn(env), kind, spec=schema, defs=definitions)
        outputs.append((operation, destination, action, json.loads(payload)))
    step.sym = SOutput(exprs=(value.sym,) if value.sym is not None else (), line=s.line, value_type=kind)
    return step
