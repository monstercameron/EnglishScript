"""Named examples: their cases, scripted replies, figures and reports."""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
import itertools
import json
import re
from pathlib import Path

from . import _expected, _shown, _undecided
from .lexer import EnglishError, Line
from .runtime import (
    Example, RecordValue, _MISSING_JSON, _from_json_typed, _lookup_json_field, _norm_field_key, fmt, read_file, said,
)

VERSION = 1
MOST_RUNS = 10_000
PUBLIC_CASES = "Use cases that anyone may see, such as made-up ones in a list."
CHANNELS = {"model": "The model replies:", "judge": "The judge replies:", "person": "The person replies:"}
FAULTS = {("nothing",): "nothing", ("a", "timeout"): "timeout", ("no", "model"): "no model"}


@dataclass(eq=False)
class Part:
    name: str
    type: str
    slot: str
    line: object
    values: tuple = ()
    path: str = ""
    items: object = None
    choices: bool = False
    sym: object = None


@dataclass(eq=False)
class Block:
    title: str
    unit: object
    line: object
    parts: list = field(default_factory=list)
    steps: list = field(default_factory=list)
    records: dict = field(default_factory=dict)
    scripts: dict = field(default_factory=dict)
    expected: list = field(default_factory=list)
    listens: bool = False

    @property
    def file(self):
        return self.unit.file if self.unit.kind == "chapter" else None


@dataclass(eq=False)
class Observation:
    line: int
    value: object


@dataclass(eq=False)
class Run:
    block: Block
    labels: tuple = ()
    outcomes: list = field(default_factory=list)
    observations: list = field(default_factory=list)
    problem: object = None
    started: bool = False
    calls: dict = field(default_factory=dict)

    @property
    def status(self):
        if self.problem is not None:
            return "stopped"
        if not self.started:
            return "not started"
        return "failed" if any(not one.held for one in self.outcomes) else "passed"

    @property
    def title(self):
        if not self.labels:
            return self.block.title
        return f"{self.block.title} — " + ", ".join(f"{name} {value}" for name, value in self.labels)


def scenarios(compiler):
    """{(file, title): steps} of each example without cases."""
    return {(block.unit.path or block.unit.name, block.title): block.steps
            for block in compiler.examples if not block.parts}


def heading(line):
    tokens = line.tokens
    return (line.terminator == ":" and len(tokens) > 2 and tokens[0].is_word("example")
            and tokens[1].kind == "STRING")


def take(lines):
    """(the other lines, the example blocks) of a file's top-level lines."""
    return [line for line in lines if not heading(line)], [line for line in lines if heading(line)]


def _title(line):
    return line.text[line.tokens[1].col + 1:line.tokens[1].end - 1].replace('""', '"')


def compile_blocks(c, lines):
    for line in lines:
        title = _title(line)
        if any(block.unit is c.unit and block.title == title for block in c.examples):
            raise EnglishError(f'Duplicate example "{title}".', line)
        if not line.children:
            raise EnglishError(f'Example "{title}" needs a body.', line)
        block = Block(title, c.unit, line)
        compile_body(c, block, line.children, line)


def compile_body(c, block, lines, line=None):
    from .compiler import Scope
    present = c.present
    outer = c.example_block, c.scope
    c.example_block, c.scope = block, c.globals
    scope = Scope(c.globals)
    try:
        if line is not None:
            _read_parts(c, block, line, scope)
        made = _expected.paired(c, lines)
        _undecided.starting(c, [*lines, *made])
        block.steps = c.block(made, scope)
    finally:
        c.example_block, c.scope = outer
        c.present = present
    c.examples.append(block)
    return block.steps


def _read_parts(c, block, line, scope):
    from .compiler import Sentence
    s = Sentence(line)
    s.next()
    s.next()
    if s.at_end():
        return
    usage = 'Write: Example "Refunds" for each order case in the order cases:'
    s.expect_word("for", hint=usage)
    depth, start, pieces = 0, s.i, []
    for at in range(s.i, len(s.toks) - 1):
        token = s.toks[at]
        depth += token.is_punct("(") - token.is_punct(")")
        if depth == 0 and at > start and token.is_word("and") and s.toks[at + 1].is_word("each"):
            pieces.append(s.toks[start:at])
            start = at + 1
    pieces.append(s.toks[start:-1])
    for tokens in pieces:
        part = _read_part(c, Sentence(line, [*tokens, s.toks[-1]]), scope)
        block.parts.append(part)


def _read_part(c, s, scope):
    from .compiler import Binding, is_list, is_set, item_type, set_item_type
    s.expect_word("each", hint='Each part is "each <name> in <list>" or "each <set of choices>".')
    first = s.i
    while s.peek().kind == "WORD" and not s.at_word("in"):
        s.next()
    words = s.toks[first:s.i]
    if not words:
        s.fail('Name the case after "each".', s.peek(), teach="loop_form")
    group = _group(c, s, words)
    name = c.kinds[group.kind].word if group is not None else " ".join(token.low for token in words)
    if c.globals.find(name) or name in scope.names or name in c.names or name in c.workouts:
        s.fail(f'"{name}" already means something here, so "the {name}" would mean two things.', words[0],
               hint="Choose another name for the case.", teach="taken")
    declared = c.bracket_type(s) if s.eat_punct("(") else None
    part = Part(name, None, f"\0case {name}", s.line)
    source = None
    if group is not None:
        source, part.type = group, group.kind
        part.items = lambda env: list(group.fn(env))
        if group.protected:
            s.fail(f"The report names each {name}, and which ones there are is private.", words[0], teach="privacy",
                   hint=PUBLIC_CASES)
    elif s.at_end():
        chosen = declared or getattr(c.choice_names.get(name), "name", None)
        choices = c.choice_sets.get(chosen)
        if choices is None:
            s.fail(f'"{name}" is not a set of choices or a kind of thing, so say where its cases come from.', words[0],
                   hint=f'For example: "each {name} in the {name}s"', teach="unknown")
        if any((choices.payloads or {}).values()):
            s.fail(f'The choices of "{name}" have properties, so list the cases.', words[0], teach="types",
                   hint=f'Put them in a list, and write "each {name} in" and the list.')
        part.type, part.values, part.choices = chosen, tuple(choices.displays), True
    else:
        s.expect_word("in")
        if s.at_words("the", "file") and s.peek(2).kind == "STRING" and s.peek(3).kind == "END":
            _file_part(c, s, part, words, declared)
        else:
            source = c.whole_value(s)
            c.end(s)
            c.need(s, source)
            if not (is_list(source.type) or is_set(source.type)):
                s.fail_span(f"{source.text} is {c.describe(source.type)}, not a list or a set.", source.span,
                            teach="list", hint=f'For example: "each {name} in a list of 1, 2 and 3".')
            part.type = set_item_type(source.type) if is_set(source.type) else item_type(source.type)
            if declared is not None and declared != part.type:
                s.fail_span(f"{source.text} holds {c.describe(part.type)}, not {c.describe(declared)}.", source.span,
                            teach="fit")
            part.items, part.sym = source.fn, source.sym
            part.choices = part.type in c.choice_sets
    binding = Binding(name, part.type, focus=part.type in c.kinds, slot=part.slot)
    if source is not None:
        binding.marks = getattr(source, "marks", binding.marks)
        binding.integrity, binding.integrity_from = source.integrity, source.integrity_from
    if (source is not None and source.protected) or c.type_contains_protected(part.type):
        binding.protected = True
        binding.protected_from = c.reason_or_type(None, source is not None and c.is_value_protected(source), part.type)
        if part.type not in c.kinds or _identity(c, part.type) in c.kinds[part.type].private_fields:
            s.fail(f"The report names each {name}, and that would show private data.", words[0], teach="privacy",
                   hint=PUBLIC_CASES)
    scope.names[name] = binding
    return part


def _group(c, s, words):
    """The things of a kind, when the part ends with a kind and names no list: "each dragon", "each sleepy dragon",
    with a filter as in any other group."""
    from .compiler import Sentence
    cut = next((at for at, token in enumerate(words) if at and token.is_word("where", "whose", "that", "except")), None)
    if cut is None and not s.at_end():
        return None
    words, rest = words[:cut], [] if cut is None else [*words[cut:], *s.toks[s.i:-1]]
    nouns = [c.nouns.get(" ".join(token.low for token in words[at:])) for at in range(len(words))]
    noun = next((found for found in nouns if found is not None and not found[1]), None)
    if noun is None or noun[0] not in c.kinds:
        return None
    if c.kinds[noun[0]].is_record:
        s.fail(f'"{words[-1].low}" is a kind of record, and records are not kept, so say which list or file they are in.',
               words[0], teach="loop_form",
               hint=f'For example: "each {words[-1].low} in the file "{words[-1].low}s.json"".')
    asked = Sentence(s.line, [*words, *rest, s.toks[-1]])
    group = c.collection(asked, plural=False)
    c.end(asked)
    return group


def _file_part(c, s, part, words, declared):
    if declared is None:
        noun = c.nouns.get(part.name)
        if noun is None or noun[1]:
            s.fail(f'"{part.name}" is not a kind of record, so I don\'t know what the file holds.', words[0],
                   hint=f'Give its kind in brackets: "each {part.name} (order) in the file ..."', teach="unknown_kind")
        declared = noun[0]
    if declared not in c.kinds or not c.kinds[declared].is_record:
        s.fail(f"A file of cases holds records, not {c.describe(declared)}.", words[0], teach="types")
    s.next()
    s.next()
    token = s.next()
    path = s.line.text[token.col + 1:token.end - 1]
    if not path or Path(path).is_absolute() or ".." in Path(path.replace("\\", "/")).parts:
        s.fail("A file of cases is named from this chapter's own folder.", token, teach="file",
               hint='Put the file in that folder, and write its name, such as "cases.json".')
    c.end(s)
    part.type, part.path = declared, path
    spec, defs = c.json_type_spec_with_defs(s, declared)
    folder = Path(c.unit.folder)
    part.items = lambda: _read_rows(c, folder / path, path, declared, spec, defs)


def _identity(c, type_):
    return "id" if type_ in c.kinds and "id" in c.kinds[type_].fields else None


class _Doubled(ValueError):
    pass


def _pairs(pairs):
    found = {}
    for key, value in pairs:
        if key in found:
            raise _Doubled(key)
        found[key] = value
    return found


def _wrong(path, where, message):
    return EnglishError(f"{path}, {where}: {message}", stage="run", teach="case_file")


def _read_rows(c, target, path, type_, spec, defs):
    root = target
    for _ in Path(path).parts:
        root = root.parent
    if not target.resolve().is_relative_to(root.resolve()):
        raise EnglishError(f"{path} is outside this chapter's own folder.", stage="run", teach="file")
    text = read_file(str(target))
    decoder = json.JSONDecoder(object_pairs_hook=_pairs)
    blank = " \t\r\n"

    def past(at):
        while at < len(text) and text[at] in blank:
            at += 1
        return at

    def line_at(at):
        return f"line {text.count(chr(10), 0, at) + 1}"

    at = past(0)
    if text[at:at + 1] != "[":
        raise _wrong(path, line_at(at), "the cases are written as a JSON list, starting with [.")
    at, rows = past(at + 1), []
    if text[at:at + 1] == "]":
        after = at + 1
    else:
        while True:
            where = f"row {len(rows) + 1} ({line_at(at)})"
            try:
                raw, after = decoder.raw_decode(text, at)
            except _Doubled as error:
                raise _wrong(path, where, f'"{error}" is given twice.') from None
            except (ValueError, RecursionError):
                raise _wrong(path, where, "this isn't JSON.") from None
            value = _from_json_typed(raw, spec, defs, 0)
            fault = _row_fault(c, raw, type_)
            if value is _MISSING_JSON or fault:
                raise _wrong(path, where, fault or f"this is not {c.describe(type_)}.")
            rows.append((value, where))
            after = past(after)
            mark = text[after:after + 1]
            after += 1
            if mark == "]":
                break
            if mark != ",":
                raise _wrong(path, line_at(after), "a comma or ] comes after a row.")
            at = past(after)
    if past(after) != len(text):
        raise _wrong(path, line_at(past(after)), "nothing may follow the list.")
    return rows


def _row_fault(c, raw, type_, within=""):
    from .compiler import base, is_opt
    kind = c.kinds[type_]
    if not isinstance(raw, dict):
        return f"{within or 'the row'} should be {c.describe(type_)}, written in braces."
    known = {_norm_field_key(name) for name in kind.fields}
    seen = set()
    for key in raw:
        plain = _norm_field_key(key)
        if plain not in known:
            return f'{c.describe(type_)} has no "{key}".'
        if plain in seen:
            return f'"{key}" is given twice.'
        seen.add(plain)
    for name, wanted in kind.fields.items():
        value = _lookup_json_field(raw, name)
        label = f"{within}'s {name}" if within else f"the {name}"
        if value is _MISSING_JSON:
            if is_opt(wanted):
                continue
            return f"{label} is missing."
        inner = base(wanted)
        if value is not None and inner in c.kinds and c.kinds[inner].is_record:
            fault = _row_fault(c, value, inner, label)
            if fault:
                return fault
        spec, defs = c.json_type_spec_with_defs(None, wanted)
        if _from_json_typed(value, spec, defs, 0) is _MISSING_JSON:
            return f"{label} should be {c.describe(wanted)}, not {json.dumps(value, ensure_ascii=False)}."
    return None


NAMED_LISTENER = re.compile(r"The (\S.*) replies:")


def _named_listener(s):
    """The name in "The second reader replies:", or None."""
    found = NAMED_LISTENER.fullmatch(s.line.text.strip()) if s.line.terminator == ":" else None
    return None if found is None or found.group(0) in CHANNELS.values() else found.group(1)


def ahead(c, s):
    if s.line.terminator == ":" and s.line.text.strip() in CHANNELS.values():
        return True
    if c.example_block is not None and _named_listener(s) is not None:
        return True
    return _expected.ahead(s) or s.at_word("report") and not c.verbs_ahead(s)


def _only_in_example(c, s, what):
    if c.example_block is None:
        s.fail(f'{what} belongs in an "Example" block: it is only for tests.', s.toks[0], teach="example_block")


def statement(c, s):
    if s.at_word("report"):
        return _figure(c, s)
    if _expected.ahead(s):
        return _expected.statement(c, s)
    return _script(c, s)


def _figure(c, s):
    _only_in_example(c, s, '"Report"')
    c.needs_block(s, False)
    start = s.next()
    label = s.line.text[start.end:].strip().rstrip(".")
    if s.eat_word("whether"):
        value, type_ = c.condition(s), "yes or no"
        label = label.split(None, 1)[1]
    else:
        value = c.expr(s)
        type_ = value.type
        plain = c.base_prim(type_).rstrip("?")
        if plain not in ("number", "money", "yes or no") and plain not in c.currencies:
            s.fail_span(f"Report takes a number, an amount of money or whether something is so, but {value.text} is "
                        f"{c.describe(type_)}.", value.span, teach="types")
        type_ = plain
    c.end(s)
    c.check_disclosure_sink(s, value, "a test report")
    line, fn = s.line, value.fn
    c.example_block.records[line.number] = (label, type_)

    def step(env):
        found = fn(env)
        env.world.observations.append(Observation(line.number, bool(found) if type_ == "yes or no" and found is not None
                                                  else found))
    from .prover import SNoop
    step.sym = SNoop(exprs=(value.sym,) if value.sym is not None else ())
    return step


class Script:
    """The replies one Example lists for the model, the judge or the person, used in order."""

    def __init__(self, world, channel, line, replies):
        self.world, self.channel, self.line = world, channel, line
        self.replies = replies
        self.used = 0
        self.next_askers = set()
        self.faults = []
        self.turned_down = None
        self.reply = self.answer

    def fault(self, message, line):
        self.faults.append((message, line))
        return EnglishError(message, line, stage="run", teach="example")

    def unlisted(self, asked):
        if self.channel == "person":
            return (f'The person was asked "{asked}", but this example doesn\'t say what they reply. Add '
                    f'"{CHANNELS["person"]}" with one reply on each line.')
        listed = [name for name, script in self.world.scripts.items() if script.replies is not None]
        return (f"The {self.channel} was asked, but this example lists only what the "
                f"{' and the '.join(listed)} {'reply' if len(listed) > 1 else 'replies'}.")

    def answer(self, *asked):
        if self.channel == "person":
            self.world.asked_about("person", "asked")
        if self.replies is None:
            raise self.fault(self.unlisted(asked[0] if asked else ""), self.line)
        strand = self.world.strands.current if self.world.strands is not None else None
        if self.channel == "person":
            strand = self.world.asker
        if self.used and strand not in self.next_askers:
            raise self.fault(f"Two things done at once both asked the {self.channel}, so the order of its replies "
                             "isn't settled.", self.line)
        self.next_askers = {strand}
        if self.used == len(self.replies):
            count = len(self.replies)
            self.used += 1
            why = ""
            if self.turned_down is not None:
                reply, complaint = self.turned_down
                why = f' "{reply}" was not what the question needs ({complaint.rstrip(".")}), so it was asked again.'
            raise self.fault(f"The {self.channel} was asked {count + 1} times, but this example lists {count} "
                             f"{'reply' if count == 1 else 'replies'}.{why}", self.line)
        if self.used > len(self.replies):
            raise self.fault(f"The {self.channel} was asked again after its last listed reply.", self.line)
        kind, value, line = self.replies[self.used]
        self.used += 1
        if kind == "timeout":
            from .models import problem
            who = "writer" if self.channel == "model" else self.channel
            raise problem(f"The {who} could not answer (TimeoutError).")
        if kind == "no model":
            from .compiler import no_model
            raise no_model()
        return value

    def follows(self, before, after):
        """What `after` does from now on comes after all that `before` has done."""
        if before in self.next_askers:
            self.next_askers.add(after)

    def finish(self):
        for kind, value, line in (self.replies or ())[self.used:]:
            place = next(i for i, one in enumerate(self.replies, 1) if one[2] is line)
            self.faults.append((f"Reply {place} of the {self.channel} was never used.", line))
        return self.faults


def _script(c, s):
    line = s.line
    text = line.text.strip()
    named = _named_listener(s)
    if named is None:
        channel = kind = next(name for name, sentence in CHANNELS.items() if sentence == text)
    else:
        channel, kind = _declared_judge(c, s, named), "judge"
    _only_in_example(c, s, f'"{text}"')
    from .compiler import Scope, Sentence
    if c.scope.parent is not c.globals:
        s.fail(f'"{text}" is written straight under the example, not inside another block.', teach="example_block")
    if channel in c.example_block.scripts:
        s.fail(f'This example already says "{text}".', teach="example_block")
    if not line.children:
        s.fail("List at least one reply underneath, each on its own line.", teach="example_block")
    c.example_block.scripts[channel] = line
    said = []
    replies = [(*_reply(c, Sentence(child), kind, said), child) for child in line.children]
    c.line = line

    def step(env):
        world = env.world
        listed = [(how, fn(env) if fn else None, child) for how, fn, child in replies]
        world.scripts[channel] = script = Script(world, channel, line, listed)
        if named is None:
            _install(world, channel, script)
        for other in ("model", "judge"):
            if other not in world.scripts:
                _install(world, other, Script(world, other, line, None), world.scripts)
    from .prover import SNoop
    step.sym = SNoop(exprs=tuple(sym for sym in said if sym is not None))
    return step


def _declared_judge(c, s, named):
    """The alias, as a review panel declares it, of the judge that this example lists replies for."""
    aliases = sorted({each.provider_spec for _, panel, _ in c.panel_definitions for each in panel.perspectives
                      if each.provider_spec is not None})
    found = next((alias for alias in aliases if alias == named), None) or next(
        (alias for alias in aliases if alias.casefold() == named.casefold()), None)
    if found is None:
        hint = f'The review panels here use {" and ".join(chr(34) + alias + chr(34) for alias in aliases)}.' \
            if aliases else 'Write "The model replies:", "The judge replies:" or "The person replies:".'
        s.fail(f'No review panel here uses a judge called "{named}".', s.toks[0], hint=hint, teach="example_block")
    return found


def named_judge(world, alias):
    """What answers as the judge `alias` in an example that lists replies by a judge's name, or None."""
    active = world.active_handler("judge")
    if not (isinstance(active, tuple) and active[0] == "example:judge") or world.scripts.keys() <= CHANNELS.keys():
        return None
    if alias not in world.scripts:
        world.scripts[alias] = Script(world, alias, world.scripts["judge"].line, None)
    return world.scripts[alias]


def _install(world, channel, script, scripts=None):
    if channel == "person":
        world.ask = script.answer
    else:
        world.push_handler(channel, (f"example:{channel}", script.answer, None))
    if scripts is not None:
        scripts[channel] = script


def _reply(c, s, channel, said):
    c.line = s.line
    c.needs_block(s, False)
    words = tuple(token.low if token.kind == "WORD" else token.text for token in s.toks[:-1])
    if words in FAULTS:
        kind = FAULTS[words]
        if channel == "person" and kind != "nothing":
            s.fail('A person\'s reply is a text, or "Nothing." when there is nothing more to read.', s.toks[0],
                   teach="example_block")
        return ("reply", None) if kind == "nothing" else (kind, None)
    if channel == "judge" and s.peek().kind != "WORD" and s.toks[-2].kind == "WORD":
        return "reply", _chances(c, s, said)
    value = c.expr(s)
    c.end(s)
    plain = c.base_prim(value.type)
    allowed = ("text", "percent", "number") if channel == "judge" else ("text",)
    if plain.rstrip("?") not in allowed:
        hint = 'Write what the person types, in quotes, such as "3".' if channel == "person" else None
        s.fail_span(f"The {channel} replies with {' or '.join(allowed[:2])}, not {c.describe(value.type)}.", value.span,
                    hint=hint, teach="types")
    said.append(value.sym)
    return "reply", value.fn


def _chances(c, s, said):
    from .compiler import Sentence
    parts, start = [], 0
    for at, token in enumerate(s.toks[:-1]):
        if token.is_punct(",") or token.is_word("and"):
            if at > start:
                parts.append(s.toks[start:at])
            start = at + 1
    parts.append(s.toks[start:-1])
    found = []
    for tokens in parts:
        end = len(tokens)
        while end and tokens[end - 1].kind == "WORD":
            end -= 1
        choice = " ".join(token.text for token in tokens[end:])
        if not end or not choice:
            s.fail('Write a chance for each choice, such as "80% calm and 20% angry."', (tokens or s.toks)[0],
                   teach="types")
        inner = Sentence(s.line, [*tokens[:end], s.toks[-1]])
        value = c.expr(inner)
        c.end(inner)
        if c.base_prim(value.type) != "percent":
            s.fail_span(f"A chance is a percentage, not {c.describe(value.type)}.", value.span, teach="types")
        if any(choice.casefold() == other.casefold() for other, _ in found):
            s.fail(f'"{choice}" is given twice.', tokens[end], teach="types")
        found.append((choice, value.fn))
        said.append(value.sym)
    return lambda env: {choice: fn(env) for choice, fn in found}


def _said(c, value, type_):
    if isinstance(value, RecordValue) or type_ in c.kinds:
        name = _identity(c, type_)
        if name is None:
            return None if isinstance(value, RecordValue) else value.name
        found = value.field(name) if isinstance(value, RecordValue) else value.fields.get(name)
        return None if found is None else said(found, c.kinds[type_].fields[name])
    return said(value, type_)


def beginnings(c, block, steps):
    """What is carried out before `block`, likeliest first: `steps` are a program's own, or their meanings.

    A chapter's example follows only the chapters that it uses, and that chapter's own sentences. An example of
    the program follows all of them, or leaves out "When the program starts:" if that asks a person."""
    if block.unit.kind == "chapter":
        return [tuple(_carried(c, steps, c.main, _reached(block.unit)))]
    found = [tuple(steps)]
    if c.asks and c.start_steps:
        starting = {id(one) for step in c.start_steps for one in (step, getattr(step, "sym", None)) if one is not None}
        found.append(tuple(step for step in steps if id(step) not in starting))
    return found


def _reached(unit):
    found, waiting = set(), [unit]
    while waiting:
        one = waiting.pop()
        if one not in found:
            found.add(one)
            waiting += [*one.uses, *one.aliases.values()]
    return found


def _carried(c, steps, owner, wanted):
    for step in steps:
        meaning = getattr(step, "sym", step)
        unit, inside, _ = c.unit_steps.get(id(meaning), (owner, (), None))
        if unit in wanted or unit.kind == "library":
            yield step
        elif inside:
            yield from _carried(c, meaning.steps if meaning is step else inside, unit, wanted)


def _rows(program, block, seed):
    """For each part, its [(label, value, index)], all read before any case runs."""
    c = program.compiler
    listed = [part for part in block.parts if part.items is not None and not part.path]
    seen = {}
    if listed:
        def collect(env):
            for part in listed:
                seen[part.name] = tuple(part.items(env))
        collect.line = block.line
        for before in beginnings(c, block, program.steps):
            type(program)([*before, collect], program.notes, c).test(seed)
            if seen:
                break
        if len(seen) != len(listed):
            raise EnglishError("The program ended before this example began.", block.line, stage="run", teach="example")
    tables = []
    for part in block.parts:
        if part.path:
            values = part.items()
        else:
            values = [(value, None) for value in (part.values or seen.get(part.name, ()))]
        if not values:
            raise EnglishError(f"There are no cases for {part.name}.", block.line, stage="run", teach="example")
        rows, names = [], {}
        for index, (value, where) in enumerate(values):
            label = _said(c, value, part.type) or str(index + 1)
            if label in names and part.type in c.kinds and _identity(c, part.type) is None:
                label = f"{label} {index + 1}"
            if label in names:
                message = f'two cases are called "{label}".'
                if where:
                    raise _wrong(part.path, where, message)
                raise EnglishError(f'Among the {part.name} cases, {message}', block.line, stage="run", teach="example")
            names[label] = index
            rows.append((label, value, index))
        tables.append(rows)
    count = 1
    for rows in tables:
        count *= len(rows)
    if count > MOST_RUNS:
        raise EnglishError(f"This example makes {count:,} runs, and {MOST_RUNS:,} is the most.", block.line,
                           stage="run", teach="example")
    return tables


def _checks(line):
    """The lines under `line` that check something."""
    for child in line.children or ():
        words = [token.text.lower() for token in child.tokens[:2]]
        if words[:1] == ["expect"] or words == ["for", "example"]:
            yield child
        yield from _checks(child)


def carry_out(program, block, chosen, seed, watching=None):
    for before in beginnings(program.compiler, block, program.steps):
        run, asked = _carry_out(program, block, chosen, seed, watching, before)
        if run.started or run.problem is not None or asked is None:
            break
    return run


def _carry_out(program, block, chosen, seed, watching, before):
    """The run, and the question that the sentences before the example asked a person, if any."""
    c = program.compiler
    labels = tuple((part.name, row[0]) for part, row in zip(block.parts, chosen))
    run = Run(block, labels)
    held = {}

    def watch(env):
        held["world"], ask = env.world, env.world.ask

        def heard(question):
            held.setdefault("asked", question)
            return ask(question)
        held["ask"] = heard
        if watching is not None:
            watching(env.world)
        if env.world.ask is ask:
            env.world.ask = heard

    def begin(env):
        run.started = True
        if block.listens:
            _expected.listen(env.world)
        if env.world.ask is held["ask"] and "person" not in block.scripts:
            _install(env.world, "person", Script(env.world, "person", block.line, None), env.world.scripts)
        for part, (_, value, index) in zip(block.parts, chosen):
            if part.items is not None and not part.path:
                value = tuple(part.items(env))[index]
            env.vars[part.slot] = value
    def reached(env):
        held["finished"] = True
    watch.line = begin.line = reached.line = block.line
    ready = type(program)([watch, *before, begin, *block.steps, reached], program.notes, c)
    try:
        with _expected.Guards(c, block):
            ready.test(seed)
    except EnglishError as error:
        run.problem = _shown.quiet(c, error)
    world = held.get("world")
    if world is None:
        return run, None
    run.outcomes = list(world.testing or ())
    run.observations = world.observations
    if not run.started and run.problem is None:
        why = "The program ended before this example began."
        if "asked" in held:
            why = (f'The program\'s own sentences ask a person "{held["asked"]}" before this example begins, and the '
                   "replies an example lists go only to what is under it, so the program ended first. "
                   'Put them under "When the program starts:", and examples begin before they ask.')
        run.outcomes.append(Example(block.file, block.line.number, block.line.text.strip(), False, why))
    elif run.problem is None and "finished" not in held:
        checked = {one.line for one in run.outcomes}
        for line in _checks(block.line):
            if line.number not in checked:
                run.outcomes.append(Example(block.file, line.number, line.text.strip(), False,
                                            "The program ended before the example came to this check."))
    for channel, script in world.scripts.items():
        broken = script.finish() if run.problem is None else script.faults
        for message, line in broken:
            run.outcomes.append(Example(block.file, line.number, script.line.text.strip(), False, message))
        if script.replies is not None:
            counts = world.questions_asked.get(channel, {})
            run.calls[channel] = {"asked": counts.get("asked", 0), "cached": counts.get("cached", 0),
                                  "provider_calls": script.used, "listed": len(script.replies)}
    return run, None if run.started else held.get("asked")


@dataclass
class Report:
    base: list = field(default_factory=list)
    base_problem: object = None
    runs: list = field(default_factory=list)
    refused: list = field(default_factory=list)
    skipped: int = 0
    seed: object = None

    @property
    def failed(self):
        return (self.base_problem is not None or bool(self.refused) or any(not one.held for one in self.base)
                or any(run.status in ("failed", "stopped") or (run.labels and not run.started) for run in self.runs))


def example_findings(program, block, seed, watching, outside=frozenset()):
    """What each check of an example found, as runtime.Example, or one for the whole example if it has no checks.
    `outside` has the (file, line, sentence) of the program's own checks, which a run may pass on its way."""
    def whole(held, fact=None):
        return Example(block.file, block.line.number, block.line.text.strip(), held, fact)

    try:
        runs, _ = run_block(program, block, seed, watching=watching)
    except EnglishError as error:
        return [whole(False, _shown.quiet(program.compiler, error).message)]
    found = []
    for run in runs:
        found += [one for one in run.outcomes if (one.file, one.line, one.sentence) not in outside]
        if run.problem is not None:
            found.append(whole(False, run.problem.message))
    return found or [whole(True)]


def run_block(program, block, seed=None, only=(), watching=None):
    """(the runs, how many were left out) of one example."""
    runs, skipped = [], 0
    for chosen in itertools.product(*_rows(program, block, seed)):
        names = {row[0].casefold() for row in chosen} | {block.title.casefold()}
        if any(word.casefold() not in names for word in only):
            skipped += 1
            continue
        runs.append(carry_out(program, block, chosen, seed, watching))
    return runs, skipped


def run_all(program, seed=None, only=()):
    report = Report(seed=seed)
    if not only:
        try:
            report.base = list(program.test(seed=seed))
        except EnglishError as error:
            report.base_problem = _shown.quiet(program.compiler, error)
            return report
    for block in program.compiler.examples:
        try:
            runs, skipped = run_block(program, block, seed, only)
        except EnglishError as error:
            if error.line is None:
                error.line = block.line
            report.refused.append((block, error))
            continue
        report.runs.extend(runs)
        report.skipped += skipped
    return report


def _groups(block, runs):
    """The runs of an example by each combination of its choices, in order, then all together."""
    choices = [i for i, part in enumerate(block.parts) if part.choices]
    found = {}
    if choices:
        for run in runs:
            found.setdefault(tuple(run.labels[i] for i in choices), []).append(run)
    return [*found.items(), ((), runs)] if len(found) != 1 else list(found.items())


def _record_summary(line, label, type_, runs):
    values, missing, inapplicable, unreached = [], 0, 0, 0
    for run in runs:
        seen = [one.value for one in run.observations if one.line == line]
        missing += sum(value is None for value in seen)
        values += [value for value in seen if value is not None]
        if not seen:
            if run.status in ("stopped", "not started"):
                unreached += 1
            else:
                inapplicable += 1
    row = {"line": line, "label": label, "type": type_, "count": len(values), "missing": missing,
           "not_applicable": inapplicable, "not_reached": unreached}
    if type_ == "yes or no":
        yes = sum(values)
        row["yes"] = yes
        row["rate"] = f"{yes}/{len(values)}" if values else None
    else:
        total = sum(values, Fraction(0))
        row["total"] = str(total) if values else None
        row["total_said"] = fmt(total, type_) if values else None
    return row


def summaries(report):
    found = []
    blocks = {id(run.block): run.block for run in report.runs if run.labels or run.block.records}
    for block in blocks.values():
        runs = [run for run in report.runs if run.block is block]
        for key, group in _groups(block, runs):
            statuses = [run.status for run in group]
            checks = [one for run in group for one in run.outcomes]
            found.append({
                "example": block.title, "file": block.file, "line": block.line.number,
                "group": dict(key), "cases": len(group),
                "passed": statuses.count("passed"), "failed": statuses.count("failed"),
                "stopped": statuses.count("stopped"), "not_started": statuses.count("not started"),
                "expectations": len(checks), "expectations_failed": sum(not one.held for one in checks),
                "figures": [_record_summary(line, *details, group) for line, details in sorted(block.records.items())],
            })
    return found


def _outcome(one):
    return {"file": one.file, "line": one.line, "sentence": one.sentence, "held": one.held, "fact": one.fact}


def _problem(error, block=None):
    line = error.line
    unit = getattr(line, "unit", None)
    file = unit.file if unit is not None and unit.kind == "chapter" else None
    return {"message": error.message, "kind": error.kind, "file": file,
            "line": getattr(line, "number", None) if isinstance(line, Line) else line}


def as_data(report, filename=None):
    runs = [{
        "example": run.block.title, "file": run.block.file, "line": run.block.line.number,
        "case": dict(run.labels), "status": run.status, "outcomes": [_outcome(one) for one in run.outcomes],
        "figures": [{"line": one.line, "label": run.block.records[one.line][0],
                     "value": None if one.value is None else one.value if isinstance(one.value, bool)
                     else str(Fraction(one.value))} for one in run.observations],
        "calls": run.calls, "problem": _problem(run.problem) if run.problem else None,
    } for run in report.runs]
    return {
        "version": VERSION, "file": filename, "seed": report.seed, "complete": not report.skipped and not report.refused
        and report.base_problem is None, "left_out": report.skipped, "passed": not report.failed,
        "outcomes": [_outcome(one) for one in report.base],
        "problem": _problem(report.base_problem) if report.base_problem else None,
        "refused": [{"example": block.title, "line": block.line.number, "problem": _problem(error)}
                    for block, error in report.refused],
        "runs": runs, "summaries": summaries(report),
    }


def summary_lines(report):
    lines = []
    for row in summaries(report):
        group = ", ".join(f"{name} {value}" for name, value in row["group"].items()) or "all cases"
        parts = [f"{row['passed']} passed"]
        parts += [f"{row[key]} {word}" for key, word in (("failed", "failed"), ("stopped", "stopped"),
                                                          ("not_started", "never started")) if row[key]]
        noun = "case" if row["cases"] == 1 else "cases"
        lines.append(f"Summary: {row['example']} — {group}: {row['cases']} {noun}, {', '.join(parts)}; "
                     f"{row['expectations_failed']} of {row['expectations']} expectations failed")
        for record in row["figures"]:
            if record["type"] == "yes or no":
                value = record["rate"] or "no rate"
            else:
                value = record["total_said"] or "no total"
            notes = [f"{record[key]} {word}" for key, word in (("missing", "missing"),
                                                               ("not_applicable", "not applicable"),
                                                               ("not_reached", "not reached")) if record[key]]
            lines.append(f"  {record['label']}: {value}" + (f" ({', '.join(notes)})" if notes else ""))
    return lines
