"""Would the promises and examples notice a mistake? Small wrong changes, each tried on a copy held in memory."""

from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import dataclass
import hashlib
import itertools
import json
from pathlib import Path
import random
import re
import sys
import time

from . import _cases, _examples
from ._command_line import cannot_open
from ._proof_profile import profiling
from .lexer import EnglishError
from .runtime import NumberTooLong

VERSION = 1
FORMAT = "englishscript checked tests"
BY_PROMISE, BY_RULE, BY_EXAMPLE = "caught by a promise", "caught by a rule", "caught by an example"
SAME, SURVIVED, UNREACHED = "same behavior", "survived", "unreached"
INVALID, TIMEOUT, UNKNOWN = "invalid edit", "timeout", "unknown"
ORDER = (BY_PROMISE, BY_RULE, BY_EXAMPLE, SAME, SURVIVED, UNREACHED, INVALID, TIMEOUT, UNKNOWN)
CAUGHT = (BY_PROMISE, BY_RULE, BY_EXAMPLE)
MISSED = (SURVIVED, UNREACHED)
UNSETTLED = (TIMEOUT, UNKNOWN)
PROOF_WORK = 200_000
SECONDS = 60
CHANGES = 20
_CHECKS = re.compile(r"(by the end|on success|in every case|this (verb|value)|each time round|for example|expect|require|"
                     r"before (starting|it starts)|the (model|judge) replies)\b", re.I)
_CONDITION = re.compile(r"(if|otherwise,? if|while|until)\b", re.I)
_SWAPS = {("at", "least"): ("more than", "at most"), ("at", "most"): ("less than", "at least"),
          ("more", "than"): ("at least", "less than"), ("less", "than"): ("at most", "more than")}
_STAND_IN = "Let omitted step be 1."


class NoBaseline(ValueError):
    """The program can't be used as the version to compare with, or the edit isn't one of its edits."""


@dataclass(frozen=True)
class Edit:
    id: str
    kind: str
    owner: str
    line: int
    column: int
    before: str
    after: str
    sentence: str
    changed: str


class _Reach(_cases._Limit):
    def __init__(self, deadline):
        super().__init__()
        self.deadline, self.lines = deadline, set()

    def __call__(self, depth, file, number, sentence, cause=None):
        if self.left % 512 == 0 and time.monotonic() > self.deadline:
            self.left = 0
        super().__call__()
        if file is None:
            self.lines.add(number)


def _owners(c):
    found = [(f"{proc.verb}", shape, at) for proc in c.procs.values() for at, shape in enumerate(proc.shapes or [proc])]
    found += [(name, workout, 0) for name, workout in c.workouts.items()]
    return sorted((one for one in found if one[1].line is not None and one[1].line.unit is c.main and not one[1].line.library),
                  key=lambda one: one[1].line.number)


def _bodies(lines):
    for line in lines:
        if not _CHECKS.match(line.text.strip()):
            yield line, len(lines) == 1
            yield from _bodies(line.children)


def _raised(text):
    found = re.search(r"\d[\d,]*(\.\d+)?", text)
    if found is None:
        return None
    whole, dot, rest = found.group().partition(".")
    more = f"{int(whole.replace(',', '')) + 1:,}" if "," in whole else str(int(whole) + 1)
    return text[:found.start()] + more + dot + rest + text[found.end():]


def edits(source, c):
    """Every edit there is, in source order. An edit's id holds for this source only."""
    rows, pinned, found = source.split("\n"), _cases.pin(source), []

    def add(kind, owner, line, start, end, after):
        row = rows[line.number - 1]
        said = hashlib.sha256(json.dumps([pinned, kind, line.number, start, after]).encode()).hexdigest()[:12]
        found.append(Edit(said, kind, owner, line.number, start + 1, row[start:end], after, row.strip(),
                          (row[:start] + after + row[end:]).strip()))

    for owner, item, _ in _owners(c):
        for line, alone in _bodies(item.line.children):
            tokens = [token for token in line.tokens if token.kind != "END"]
            row = rows[line.number - 1]
            if any(row[token.col:token.end] != (token.source_text or token.text) for token in tokens) or line.end_number != line.number:
                continue
            words = [token.text.casefold() if token.kind == "WORD" else None for token in tokens]
            condition = _CONDITION.match(line.text.strip())
            for at, token in enumerate(tokens):
                if token.kind in ("NUMBER", "MONEY", "PERCENT"):
                    raised = _raised(token.text)
                    if raised is not None:
                        add("amount", owner, line, token.col, token.end, raised)
                pair = tuple(words[at:at + 2])
                for kind, after in zip(("boundary", "direction"), _SWAPS.get(pair, ())):
                    add(kind, owner, line, token.col, tokens[at + 1].end, after)
                if condition and words[at] in ("and", "or"):
                    add("condition", owner, line, token.col, token.end, "or" if words[at] == "and" else "and")
                if condition and pair == ("is", "not"):
                    add("condition", owner, line, token.col, tokens[at + 1].end, "is")
            if not line.children and line.terminator == "." and words[:2] != ["the", "answer"] and words[:1] != ["let"]:
                add("omission", owner, line, line.indent, len(row.rstrip()), _STAND_IN if alone else "")
    return found


def _apply(source, edit):
    rows = source.split("\n")
    row = rows[edit.line - 1]
    start = edit.column - 1
    rows[edit.line - 1] = row[:start] + edit.after + row[start + len(edit.before):]
    return "\n".join(rows)


@dataclass
class _Tests:
    failure: object
    lines: set
    settled: bool
    ran: int = 0


def _run_tests(program, deadline):
    """Everything --test would run, in simulated worlds, up to the first thing that goes wrong."""
    reached, ran = set(), 0

    def one(run):
        limit = _Reach(deadline)

        def watching(world):
            world.trace = limit
        try:
            outcomes, problem = run(watching)
        except (NumberTooLong, RecursionError):
            limit.reached, outcomes, problem = True, (), None
        reached.update(limit.lines)
        if limit.reached:
            return None, False
        wrong = next((found for found in outcomes if not found.held), None)
        if wrong is not None:
            return {"kind": "example", "line": wrong.line, "text": wrong.sentence, "message": wrong.fact}, True
        if problem is not None:
            return {"kind": "example", "line": _examples._problem(problem)["line"], "text": "", "message": problem.message}, True
        return None, True

    def base(watching):
        def watch(env):
            watching(env.world)
        watch.line = None
        ready = type(program)([watch, *program.steps], program.notes, program.compiler)
        try:
            return ready.test(0), None
        except EnglishError as error:
            return (), error

    failure, settled = one(base)
    if failure is not None or not settled:
        return _Tests(failure, reached, settled)
    for block in program.compiler.examples:
        try:
            tables = _examples._rows(program, block, 0)
        except EnglishError as error:
            return _Tests({"kind": "example", "line": block.line.number, "text": block.title, "message": error.message}, reached, True)
        for chosen in itertools.product(*tables):
            def row(watching, chosen=chosen, block=block):
                run = _examples.carry_out(program, block, chosen, 0, watching)
                if not run.started and run.problem is None:
                    return (), EnglishError("The program ended before this example began.", block.line, stage="run", teach="example")
                return run.outcomes, run.problem
            failure, settled = one(row)
            ran += 1
            if failure is not None:
                return _Tests({**failure, "example": block.title}, reached, True, ran)
            if not settled:
                return _Tests(None, reached, False, ran)
    return _Tests(None, reached, True, ran)


def _prove(source, folder, name):
    from .compiler import prove_source
    with profiling(PROOF_WORK) as profile:
        results, _, compiler = prove_source(source, folder=folder, name=name)
    return results, compiler, profile.is_stopped


def _key(result):
    unit = getattr(result.line, "unit", None)
    return (getattr(unit, "file", None) if getattr(unit, "kind", None) == "chapter" else None,
            getattr(result.line, "number", None), result.rule_text)


def _comparable(owner, name):
    from types import SimpleNamespace
    from ._change_compare import answering
    return answering(owner) if hasattr(owner, "verb") else SimpleNamespace(**vars(owner)) if answering(owner) else None


def _same(before, after, edit):
    """Whether a proof shows the changed verb or value gives the same answer for every input it accepts."""
    from .describe import _symbolic_compare_workouts
    from .runtime import using_currencies
    pairs = [(old, new) for (name, old, at), (other, new, where) in zip(_owners(before), _owners(after))
             if name == other == edit.owner and at == where and old.line.number <= edit.line <= _last(old.line)]
    if len(pairs) != 1:
        return False
    old, new = (_comparable(one, edit.owner) for one in pairs[0])
    if old is None or new is None:
        return False
    with using_currencies(before.currencies):
        found = _symbolic_compare_workouts(before, after, old, new)
    return found is not None and found["status"] == "equivalent" and not found.get("empirical")


def _last(line):
    return max([line.number, *(_last(child) for child in line.children)])


def _judge(source, edit, baseline, folder, name, deadline):
    from .compiler import compile_source
    changed = _apply(source, edit)
    try:
        results, compiler, stopped = _prove(changed, folder, name)
    except EnglishError as error:
        return INVALID, {"kind": "compiler", "line": getattr(error.line, "number", None), "text": "", "message": error.message}
    known = {_key(one): one.status for one in baseline.results}
    for one in results:
        if one.status == "fails" and known.get(_key(one)) != "fails":
            return BY_RULE if one.rule_text is not None else BY_PROMISE, {
                "kind": "promise" if one.rule_text is None else "rule", "line": getattr(one.line, "number", None),
                "text": one.rule_text or one.line.text.strip(), "message": one.message}
    if time.monotonic() > deadline:
        return TIMEOUT, None
    if baseline.unsafe is None:
        tests = _run_tests(compile_source(changed, folder=folder, name=name, prove=False), deadline)
        if tests.failure is not None:
            return BY_EXAMPLE, tests.failure
        if not tests.settled:
            return TIMEOUT, None
    if stopped:
        return TIMEOUT, None
    unsure = next((one for one in results if one.status == "unknown" and known.get(_key(one)) != "unknown"), None)
    if unsure is not None:
        return UNKNOWN, {"kind": "promise", "line": getattr(unsure.line, "number", None),
                         "text": unsure.rule_text or unsure.line.text.strip(), "message": unsure.message}
    if _same(baseline.compiler, compiler, edit):
        return SAME, None
    if baseline.unsafe is not None:
        return UNKNOWN, {"kind": "example", "line": None, "text": "", "message": f"The examples were not run. {baseline.unsafe}"}
    return (SURVIVED if edit.line in baseline.reached else UNREACHED), None


@dataclass
class _Baseline:
    results: list
    compiler: object
    unsafe: object
    reached: set


def _baseline(source, folder, name, deadline):
    from ._memory import replay_safety_reason
    from .compiler import compile_source
    results, compiler, stopped = _prove(source, folder, name)
    promises = [one for one in results if one.rule_text is None]
    bad = next((one for one in promises if one.status != "holds"), None)
    if bad is not None:
        told = "could not be settled" if bad.status == "unknown" or stopped else "does not hold"
        raise NoBaseline(f"Line {bad.line.number} {told}, so there is no passing version to change: {bad.line.text.strip()}")
    program = compile_source(source, folder=folder, name=name, prove=False)
    unsafe = replay_safety_reason(program)
    reached = set()
    if unsafe is None:
        tests = _run_tests(program, deadline)
        if tests.failure is not None or not tests.settled:
            why = tests.failure["message"] or tests.failure["text"] if tests.failure else "the examples did not finish"
            raise NoBaseline(f"The program's own examples don't pass yet: {why}")
        reached = tests.lines
    return _Baseline(results, compiler, unsafe, reached)


def check(source, *, most=CHANGES, seed=0, only=None, seconds=SECONDS, folder=None, name=None):
    """What each edit did. Nothing is written, sent or asked."""
    deadline = time.monotonic() + seconds
    baseline = _baseline(source, folder, name, deadline)
    every = edits(source, baseline.compiler)
    if only is not None:
        chosen = [one for one in every if one.id == only]
        if not chosen:
            raise NoBaseline(f"There is no edit {only} in this program. An edit belongs to the exact program it was made for, "
                             "so the program has changed or the name is wrong.")
    else:
        picked = random.Random(seed).sample(range(len(every)), min(most, len(every)))
        chosen = [every[at] for at in sorted(picked)]
    trials = []
    for edit in chosen:
        outcome, by = (TIMEOUT, None) if time.monotonic() > deadline else _judge(source, edit, baseline, folder, name, deadline)
        trials.append({**vars(edit), "outcome": outcome, "by": by})
    counts = Counter(one["outcome"] for one in trials)
    return {"format": FORMAT, "version": VERSION, "file": name, "source_sha256": _cases.pin(source), "seed": seed,
            "possible": len(every), "tried": len(trials), "not_tried": len(every) - len(trials),
            "counts": {outcome: counts[outcome] for outcome in ORDER}, "examples_run": baseline.unsafe is None,
            "examples_reason": baseline.unsafe, "trials": trials}


def exit_status(report):
    counts = report["counts"]
    if any(counts[one] for one in MISSED):
        return 1
    return 3 if any(counts[one] for one in UNSETTLED) or not any(counts[one] for one in CAUGHT) else 0


def format_report(report):
    out = []
    for one in report["trials"]:
        change = (f"Leave out: {one['sentence']}" if one["kind"] == "omission"
                  else f"{one['after']} instead of {one['before']}")
        out.append(f"{one['id']}  line {one['line']}  {change}\n    {one['outcome']}" + _by(one["by"]))
    counts = ", ".join(f"{count} {outcome}" for outcome, count in report["counts"].items() if count) or "nothing to try"
    out.append(("\n" if out else "") + f"{report['tried']} of {report['possible']} possible changes tried: {counts}.")
    if not report["examples_run"]:
        out.append(f"The examples were not run. {report['examples_reason']}")
    if any(report["counts"][one] for one in UNSETTLED) or report["not_tried"]:
        out.append("Changes that were not tried or not settled say nothing either way.")
    return "\n".join(out)


def _by(by):
    if by is None:
        return ""
    where = f" on line {by['line']}" if by["line"] else ""
    said = f": {by['text']}" if by["text"] else ""
    return f"{where}{said}" + (f"\n    {by['message']}" if by["message"] else "")


def main(argv):
    """0 when every tried change was caught or harmless, 1 when one was missed or none could be tried, 3 when unsettled."""
    parser = argparse.ArgumentParser(prog="python -m englishscript check-tests",
                                     description="Make small wrong changes to a copy in memory, and say which ones the "
                                                 "promises and examples notice. Changes no file.")
    parser.add_argument("file", metavar="FILE")
    parser.add_argument("--limit", type=int, default=CHANGES, metavar="N", help=f"try at most N changes ({CHANGES})")
    parser.add_argument("--max-seconds", type=int, default=SECONDS, metavar="N", help=f"stop after about N seconds ({SECONDS})")
    parser.add_argument("--only", metavar="ID", help="try only the change with this id again")
    parser.add_argument("--seed", default=0, help="the seed that chooses the changes")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    if args.limit < 1 or args.max_seconds < 1:
        parser.error("--limit and --max-seconds must be positive whole numbers")
    try:
        source = Path(args.file).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        print(cannot_open(args.file, error), file=sys.stderr)
        return 1
    try:
        report = check(source, most=args.limit, seed=args.seed, only=args.only, seconds=args.max_seconds,
                       folder=str(Path(args.file).parent), name=args.file)
    except NoBaseline as error:
        print(error, file=sys.stderr)
        return 1
    except EnglishError as error:
        print("\n" + error.render(args.file), file=sys.stderr)
        return 1
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else format_report(report))
    return exit_status(report)
