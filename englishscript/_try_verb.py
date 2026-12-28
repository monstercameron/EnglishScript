"""One verb or worked-out value tried on typed inputs, apart from the program's own sentences, and kept as an example."""

from __future__ import annotations

import argparse
import difflib
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

from . import _cases, _examples
from .lexer import EnglishError, read_source
from .runtime import Env, GoneName, NumberTooLong, _MISSING_JSON, _from_json_typed, _norm_field_key, as_recorded, fmt, read_reply

VERSION = 1
FORMAT = "englishscript tried verb"
ANSWERED, INVALID, UNMET, UNSUPPORTED = "answered", "invalid input", "precondition not met", "unsupported"
FAILED, UNFINISHED = "failed", "unfinished"
MOST_ROWS = 200
MOST_BITS = 100_000
NOTE = "Each answer is what one input gave. It does not show what other inputs give."


class CannotTry(ValueError):
    """The verb, or the file of inputs, can't be tried at all."""


class _Apart(EnglishError):
    def __init__(self, what):
        super().__init__(what, stage="run", teach="example", problem="unsupported")


class _NoThings(dict):
    """Stands for the program's things, which were never made."""

    def _refuse(self, kind=None, *_):
        raise _Apart(f"it looks at the program's things of the kind {kind}, which are made when the program starts"
                     if isinstance(kind, str) else "it looks at the program's things, which are made when the program starts")
    get = __getitem__ = __contains__ = __iter__ = items = values = keys = setdefault = _refuse


class _Trail(_cases._Limit):
    """Notes which of the callable's own sentences were carried out."""

    def __init__(self, lines, file):
        super().__init__()
        self.lines, self.file, self.on, self.seen = lines, file, False, []

    def __call__(self, depth, file, number, sentence, cause=None):
        super().__call__()
        if self.on and file == self.file and number in self.lines and sentence == self.lines[number][0].text.strip():
            self.seen.append(number)


def find(c, name):
    wanted = name.strip().casefold()
    named = []
    if wanted in c.procs:
        named += c.procs[wanted].shapes or [c.procs[wanted]]
    if wanted in c.workouts:
        named.append(c.workouts[wanted])
    if not named:
        known = sorted({*c.procs, *c.workouts})
        raise CannotTry(f'There is no verb or worked-out value called "{name}".'
                        + (f" There are: {', '.join(known)}." if known else ""))
    if len(named) > 1:
        said = "; ".join(f"line {one.line.number}: {one.line.text.strip().rstrip(':')}" for one in named)
        raise CannotTry(f'"{name}" is defined in more than one way, so I can\'t tell which to try: {said}.')
    return named[0]


def _plain(c, type_):
    from .compiler import base, is_opt
    plain = c.base_prim(base(type_)) if is_opt(type_) else c.base_prim(type_)
    choices = c.choice_sets.get(plain)
    return (plain in ("number", "percent", "money", "text", "yes or no") or plain in c.currencies
            or choices is not None and not any((choices.payloads or {}).values()))


def _check(c, item):
    from ._change_compare import answering
    name = getattr(item, "verb", None) or item.name
    gives = item.return_type if hasattr(item, "verb") else item.type
    if gives is None:
        raise CannotTry(f'"{name}" gives no answer. Only a verb that gives an answer, or a worked-out value, can be tried.')
    if answering(item) is None:
        done = ", ".join(sorted(item.actual_effects)) or "changes or reads something outside itself"
        raise CannotTry(f'"{name}" does more than answer ({done}), so it can\'t be tried apart from its program.')
    for role in item.params:
        if not _plain(c, role.type):
            raise CannotTry(f'"{name}" takes {c.describe(role.type)} as its {role.name}, and only numbers, money, percents, '
                            "text, yes or no, and choices can be given here.")
    for role in item.params:
        if getattr(role, "protected", False):
            raise CannotTry(f'"{name}" takes a private {role.name}, which is not shown.')
    if getattr(item, "returns_protected", False):
        raise CannotTry(f'"{name}" gives a private answer, which is not shown.')


def form(c, item):
    """What an editor needs to ask for the inputs."""
    owner = _cases.describe_owner(c, item)
    for role, param in zip(owner["roles"], item.params):
        role["described"] = _wanted(c, param.type)
        choices = c.choice_sets.get(c.base_prim(param.type))
        if choices is not None:
            role["choices"] = list(choices.displays)
    return {**owner, "line": item.line.number, "sentence": item.line.text.strip(),
            "works_only_when": [_condition(text) for _, text in item.pre_fns or ()]}


def _condition(text):
    return re.sub(r"^this (?:verb|value) works only when ", "", text.strip().rstrip("."), flags=re.I)


def _wanted(c, type_):
    plain = c.base_prim(type_)
    if plain == "money":
        return "an amount in dollars ($)"
    return f"an amount in {plain}" if plain in c.currencies else c.describe(type_)


def _inner(lines):
    for line in lines:
        yield line
        yield from _inner(line.children)


def _paths(item):
    """Each line of the definition, with the heading it stands under."""
    found = {}

    def walk(lines, over):
        for line in lines:
            found[line.number] = line, over
            walk(line.children, line)
    walk(item.line.children, None)
    return found


def _fixed_steps(program):
    """The sentences that name one written value for good, by name. They say the same however the program starts."""
    kept = {}
    for step in program.steps:
        line = getattr(step, "line", None)
        tokens = [token for token in getattr(line, "tokens", ()) if token.kind != "END"]
        words = [token.text.casefold() if token.kind == "WORD" else "" for token in tokens]
        if (len(words) > 4 and words[0] == "let" and words[-3:-1] == ["always", "be"]
                and tokens[-1].kind in ("NUMBER", "MONEY", "PERCENT")):
            kept[" ".join(word for word in words[1:-3] if word != "the")] = step
    return kept


def _from_words(c, type_, words):
    """What someone typed for a value of this type, as JSON would give it. Words that can't be read stay as they are."""
    from .compiler import base, is_opt
    if is_opt(type_):
        if not words.strip():
            return None
        type_ = base(type_)
    plain = c.base_prim(type_)
    if plain not in ("number", "yes or no"):
        return words if plain == "text" else words.strip()
    value = read_reply(words.replace("−", "-"), plain)
    if value is None or isinstance(value, bool):
        return words if value is None else value
    whole = int(value) if value.denominator == 1 else float(value)
    return whole if Fraction(str(whole)) == value else words


def triable(c):
    """The names of the program's own verbs and worked-out values that can be tried."""
    found = []
    for name in dict.fromkeys([*c.procs, *c.workouts]):
        try:
            item = find(c, name)
            _check(c, item)
        except CannotTry:
            continue
        if item.line.unit is c.main:
            found.append((item.line.number, name))
    return [name for _, name in sorted(found)]


def _read_row(c, item, raw):
    """(typed inputs, None) or (None, what is wrong with the row)."""
    if not isinstance(raw, dict):
        return None, "A row is written in braces, with a value for each role."
    given = {}
    for key, value in raw.items():
        plain = _norm_field_key(key)
        if plain in given:
            return None, f'"{key}" is given twice.'
        given[plain] = value
    line = read_source("Say 1.", unit=c.main)[0]
    from .compiler import Sentence
    found = {}
    for role in item.params:
        plain = _norm_field_key(role.name)
        if plain not in given:
            return None, f"The {role.name} is missing."
        value = given.pop(plain)
        if isinstance(value, str) and c.base_prim(role.type) != "text":
            value = value.replace("−", "-")
        spec, defs = c.json_type_spec_with_defs(Sentence(line), role.type)
        read = _from_json_typed(value, spec, defs)
        if read is _MISSING_JSON:
            return None, f"The {role.name} should be {_wanted(c, role.type)}, not {json.dumps(raw_value(raw, plain), ensure_ascii=False)}."
        found[role.name] = {"type": c.type_text(role.type), "value": read if read is None or isinstance(read, (str, bool)) else str(read)}
    if given:
        return None, f'There is no role called "{next(iter(given))}".'
    return found, None


def raw_value(raw, plain):
    return next(value for key, value in raw.items() if _norm_field_key(key) == plain)


def _value(c, value, type_):
    kept = value if value is None or isinstance(value, (str, bool)) else str(value)
    return {"type": c.type_text(type_), "value": kept, "shown": "nothing" if value is None else as_recorded(value, type_)}


def _try(program, item, inputs):
    c = program.compiler
    owner = _cases.describe_owner(c, item)
    case = {"owner": owner, "inputs": inputs, "facts": [], "transcript": [],
            "obligation": {"shape": "never fails", "text": "This verb never fails."}}
    text = _cases.example_text(c, case)
    head = read_source(text, unit=c.main, inherited_version=c.language_version())[0]
    lines, unit = _paths(item), item.line.unit
    trail = _Trail(lines, unit.file if unit is not None and unit.kind == "chapter" else None)
    kept, block, held = list(c.examples), _examples.Block("a try", c.main, head), {}

    def before(env):
        frame = Env(env)
        for role in item.params:
            frame.vars[role.name] = env.get(f"given {role.name}")
        unmet = next((said for holds, said in item.pre_fns or () if not holds(frame)), None)
        if unmet is not None:
            held["unmet"] = _condition(unmet)
            raise _Apart("unmet")
        trail.on = True

    def after(env):
        held["answer"] = env.get("given result")
    before.line = after.line = head

    def watching(world):
        world.trace, world.number_bits, world.things = trail, MOST_BITS, _NoThings()
    try:
        _examples.compile_body(c, block, head.children)
        steps = list(block.steps)
        block.steps = [*steps[:-1], before, steps[-1], after]
        bare = type(program)(list(_fixed_steps(program).values()), program.notes, c)
        run = _examples.carry_out(bare, block, (), 0, watching)
    except (NumberTooLong, RecursionError):
        run, trail.reached = None, True
    finally:
        c.examples[:] = kept
    row = {"path": [{"line": number, "sentence": lines[number][0].text.strip()} for number in trail.seen], "branch": None}
    if "answer" in held:
        gives = item.return_type if hasattr(item, "verb") else item.type
        row.update(status=ANSWERED, answer=_value(c, held["answer"], gives))
        if trail.seen:
            last, over = lines[trail.seen[-1]]
            row["branch"] = {"line": last.number, "sentence": last.text.strip(),
                             "under": None if over is None else over.text.strip().rstrip(":")}
        return row
    problem = None if run is None else run.problem
    if "unmet" in held:
        row.update(status=UNMET, detail=f"It works only when {held['unmet']}.")
    elif trail.reached:
        row.update(status=UNFINISHED, detail="It was stopped because it ran for too long or its numbers grew too large.")
    elif isinstance(problem, _Apart):
        row.update(status=UNSUPPORTED, detail=f"{problem.message[:1].upper()}{problem.message[1:]}.")
    elif isinstance(problem, GoneName):
        row.update(status=UNSUPPORTED, detail=_startup(program, item))
    else:
        row.update(status=FAILED, detail=problem.message if problem is not None else "It ended without an answer.")
    return row


def _startup(program, item):
    names = depends_on(program, item)
    return ("It uses " + " and ".join(names) + ", which the program sets when it starts." if names
            else "It uses something the program sets when it starts.")


def depends_on(program, item):
    """What it reads that only starting the program would make."""
    c, fixed, found = program.compiler, _fixed_steps(program), []
    for key, _ in item.effects.reads if item.effects is not None else ():
        said = None
        if key[0] == "var" and getattr(key[1], "name", None) and key[1].name not in fixed:
            said = f"the {key[1].name}"
        elif key[0] in ("field", "mark"):
            said = f"the {c.kinds[key[1]].word} {key[3][1].capitalize()}" if isinstance(key[3], tuple) and key[3][0] == "thing" \
                else f"the program's {key[1]} things"
        if said and said not in found:
            found.append(said)
    return found


def _promises(source, item, folder, name, read):
    """How the proofs of its own promises came out: this is about every input, unlike the rows."""
    from .compiler import prove_source
    try:
        results, _, _ = prove_source(source, folder=folder, name=name, read=read)
    except EnglishError as error:
        return {"status": "unavailable", "detail": error.message, "promises": []}
    lines = {item.line.number, *(line.number for line in _inner(item.line.children))}
    unit = getattr(item.line.unit, "path", None)
    own = [{"line": one.line.number, "text": one.line.text.strip(), "status": one.status} for one in results
           if one.line is not None and one.rule_text is None and one.line.number in lines
           and getattr(one.line.unit, "path", None) == unit]
    status = ("no promises" if not own else "some fail" if any(one["status"] == "fails" for one in own)
              else "some undecided" if any(one["status"] != "holds" for one in own) else "all hold")
    return {"status": status, "detail": None, "promises": own}


def attempt(source, verb, rows, *, folder=None, name=None, read=None, prove=True):
    """Every row tried on its own. Nothing of the program's own sentences is carried out."""
    from .compiler import compile_source
    if not isinstance(rows, list) or not rows:
        raise CannotTry("The inputs are a JSON list with a row for each try.")
    if len(rows) > MOST_ROWS:
        raise CannotTry(f"There are {len(rows):,} rows, and {MOST_ROWS} is the most.")
    program = compile_source(source, folder=folder, name=name, read=read, prove=False)
    c = program.compiler
    item = find(c, verb)
    _check(c, item)
    found = []
    for at, raw in enumerate(rows, 1):
        inputs, wrong = _read_row(c, item, raw)
        row = {"row": at, "inputs": raw, "answer": None, "detail": None}
        row.update({"status": INVALID, "detail": wrong, "path": [], "branch": None} if wrong else _try(program, item, inputs))
        found.append(row)
    return {"format": FORMAT, "version": VERSION, "file": name, "source_sha256": _cases.pin(source), "verb": form(c, item),
            "depends_on": depends_on(program, item), "rows": found, "note": NOTE,
            "verification": _promises(source, item, folder, name, read) if prove else
            {"status": "not checked", "detail": None, "promises": []}}


def typed_row(source, verb, words, *, folder=None, name=None, read=None):
    """A row from what was typed for each role, in order."""
    from .compiler import compile_source
    c = compile_source(source, folder=folder, name=name, read=read, prove=False).compiler
    item = find(c, verb)
    _check(c, item)
    if len(words) != len(item.params):
        raise CannotTry(f'"{verb}" has other inputs now. Choose it again.')
    return {role.name: _from_words(c, role.type, said) for role, said in zip(item.params, words)}


def draft(source, verb, raw, *, expected=None, title=None, folder=None, name=None, read=None):
    """The program with one row kept as an example. An answer copied from the run is named as unreviewed."""
    from .compiler import compile_source
    report = attempt(source, verb, [raw], folder=folder, name=name, read=read, prove=False)
    row = report["rows"][0]
    if row["status"] != ANSWERED:
        raise CannotTry(f"This row gave no answer to keep: {row['detail']}")
    program = compile_source(source, folder=folder, name=name, read=read, prove=False)
    c = program.compiler
    item = find(c, verb)
    gives = item.return_type if hasattr(item, "verb") else item.type
    inputs, _ = _read_row(c, item, raw)
    wanted = row["answer"]
    if expected is not None:
        from .compiler import Sentence
        spec, defs = c.json_type_spec_with_defs(Sentence(read_source("Say 1.", unit=c.main)[0]), gives)
        value = _from_words(c, gives, expected) if isinstance(expected, str) else expected
        read_value = _from_json_typed(value.replace("−", "-") if isinstance(value, str) and c.base_prim(gives) != "text" else value,
                                      spec, defs)
        if read_value is _MISSING_JSON:
            raise CannotTry(f"The expected answer should be {c.describe(gives)}, not {json.dumps(expected, ensure_ascii=False)}.")
        wanted = _value(c, read_value, gives)
    writer = _cases._Writer(c, {"owner": _cases.describe_owner(c, item), "inputs": inputs, "facts": [], "transcript": [],
                                "obligation": {"shape": "never fails", "text": ""}})
    lines = writer.write()
    lines.append(f"For example, the given result is {writer.literal(wanted, 'result')}.")
    said = title or f"{report['verb']['name']} {' and '.join(_shown(c, one) for one in inputs.values())}".rstrip()
    if '"' in said or "{" in said or "\n" in said:
        said = said.replace('"', "'").replace("{", "(").replace("}", ")").replace("\n", " ")
    if expected is None:
        said += " (unreviewed)"
    new_line = "\r\n" if "\r\n" in source else "\n"
    text = new_line.join([f'Example "{said}":', *(f"  {line}" for line in lines)]) + new_line
    after = source.rstrip() + new_line * 2 + text
    reached = _reached(compile_source(after, folder=folder, name=name, read=read, prove=False))
    shown = name or "program.english"
    diff = "\n".join(difflib.unified_diff(source.splitlines(), after.splitlines(), shown, shown, lineterm="", n=2))
    return {"source_sha256": report["source_sha256"], "example": text, "after": after, "diff": diff,
            "reviewed": expected is not None, "agrees": wanted["value"] == row["answer"]["value"],
            "answer": row["answer"], "expected": wanted, "reached_by_test": reached,
            "review_sha256": hashlib.sha256(f"{_cases.pin(source)} {_cases.pin(after)}".encode()).hexdigest()}


def _reached(program):
    """Whether `--test` gets as far as the last example, or None when starting the program could reach outside it."""
    from ._memory import replay_safety_reason
    if replay_safety_reason(program) is not None:
        return None
    limit = _cases._Limit()

    def watching(world):
        world.trace = limit
    return _examples.carry_out(program, program.compiler.examples[-1], (), 0, watching).started


def _shown(c, item):
    value = item["value"]
    if value is None or isinstance(value, bool):
        return {None: "nothing", True: "yes", False: "no"}[value]
    plain = c.base_prim(_cases._type(c, item["type"]))
    return fmt(Fraction(value), plain) if plain in ("number", "percent", "money") or plain in c.currencies else str(value)


def format_report(report):
    out = [f"Tried {report['verb']['name']}: {report['verb']['sentence'].rstrip(':')}", ""]
    for row in report["rows"]:
        given = ", ".join(f"{key} {value}" for key, value in row["inputs"].items()) if isinstance(row["inputs"], dict) else row["inputs"]
        if row["status"] == ANSWERED:
            branch = row["branch"]
            why = "" if branch is None else f"  (line {branch['line']}: {branch['under'] or branch['sentence']})"
            out.append(f"{row['row']}. {given}: {row['answer']['shown']}{why}")
        else:
            out.append(f"{row['row']}. {given}: {row['status']}. {row['detail']}")
    checked = report["verification"]
    out += ["", NOTE, f"Its own promises: {checked['status']}." + (f" {checked['detail']}" if checked["detail"] else "")]
    return "\n".join(out)


def _keep(path, before, after):
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", newline="", dir=path.parent, prefix=path.name + ".",
                                     suffix=".draft", delete=False) as handle:
        staged = Path(handle.name)
        handle.write(after)
    try:
        if path.read_bytes().decode("utf-8") != before:
            raise CannotTry("The program changed while the example was being written, so nothing was written.")
        os.chmod(staged, path.stat().st_mode & 0o777)
        os.replace(staged, path)
    finally:
        staged.unlink(missing_ok=True)


def main(argv):
    """0 when every row answered, 1 when one didn't or nothing could be tried."""
    parser = argparse.ArgumentParser(prog="python -m englishscript try-verb",
                                     description="Try one verb or worked-out value on typed inputs, without running the program.")
    parser.add_argument("file")
    parser.add_argument("--verb", required=True, metavar="NAME")
    parser.add_argument("--inputs", required=True, metavar="FILE", help="a JSON list with an object of roles for each try")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--draft", type=int, metavar="ROW", help="show this row as an example added to the program; writes nothing")
    parser.add_argument("--expect", metavar="ANSWER", help="with --draft: the answer you expect, worked out for yourself")
    parser.add_argument("--title", metavar="WORDS", help="with --draft: the name of the example")
    parser.add_argument("--accept", metavar="REVIEW", help="with --draft: write the example whose review code was shown")
    args = parser.parse_args(argv)
    if args.draft is None and (args.expect is not None or args.title is not None or args.accept is not None):
        used = [f"--{name}" for name in ("accept", "expect", "title") if getattr(args, name) is not None]
        parser.error(f"{used[0]} goes with --draft")
    path = Path(args.file)
    try:
        source = path.read_bytes().decode("utf-8")
        with open(args.inputs, encoding="utf-8") as handle:
            rows = json.load(handle, object_pairs_hook=_examples._pairs)
        folder = str(path.parent)
        if args.draft is None:
            report = attempt(source, args.verb, rows, folder=folder, name=args.file)
            print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
            return 0 if all(row["status"] == ANSWERED for row in report["rows"]) else 1
        if not isinstance(rows, list) or not 1 <= args.draft <= len(rows):
            raise CannotTry(f"There is no row {args.draft} in {args.inputs}.")
        kept = draft(source, args.verb, rows[args.draft - 1], expected=args.expect, title=args.title, folder=folder, name=args.file)
        if args.accept is not None and args.accept != kept["review_sha256"]:
            raise CannotTry("The program, the row or the expected answer changed since that review, so nothing was written.")
        if args.accept is not None:
            _keep(path, source, kept["after"])
        if args.json:
            print(json.dumps({**{key: value for key, value in kept.items() if key != "after"},
                              "written": args.accept is not None}, ensure_ascii=False, indent=2))
            return 0
        print(kept["diff"])
        if not kept["reviewed"]:
            print("\nThe expected answer was copied from the run, so the example is marked unreviewed. Give your own with --expect.")
        elif not kept["agrees"]:
            print(f"\nYou expect {kept['expected']['shown']}, and the verb gives {kept['answer']['shown']}, so this example fails for now.")
        if kept["reached_by_test"] is False:
            print("\nThe program ends or stops before its examples when it is tested, so --test won't run this one.")
        print(f"\nWrote the example to {args.file}." if args.accept is not None
              else f"\nNothing was written. To add it, repeat the command with --accept {kept['review_sha256']}")
        return 0
    except _examples._Doubled as error:
        print(f'{args.inputs} gives "{error}" twice in one row.', file=sys.stderr)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
        print(f"{args.inputs if Path(args.inputs).exists() else args.file} can't be read as text in JSON.", file=sys.stderr)
    except CannotTry as error:
        print(error, file=sys.stderr)
    except _cases.Unsupported as error:
        print(f"This can't be written as an example: {error}.", file=sys.stderr)
    except OSError as error:
        print(f"I couldn't use {error.filename}: {error.strerror}.", file=sys.stderr)
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
    return 1
