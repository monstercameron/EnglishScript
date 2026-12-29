import re
import time
from fractions import Fraction

from . import _shown
from ._debug_record import _guard
from .lexer import EnglishError

MOST_SENTENCES = 200_000
MOST_SECONDS = 30.0
MOST_ROWS = 10


class _Enough(BaseException):
    pass


class _Watch:
    def __init__(self):
        self.said, self.world, self.where, self.count, self.blocked = [], None, None, 0, None
        self.asked = False
        self.until = time.monotonic() + MOST_SECONDS

    def attach(self, world):
        self.world = world

    def __call__(self, depth, file, line, sentence, cause):
        self.count += 1
        if self.count > MOST_SENTENCES or (not self.count % 256 and time.monotonic() > self.until):
            raise _Enough()
        self.where = (file, line, sentence.strip())

    def say(self, text):
        self.said.append((str(text), self.where))

    def ask(self, question):
        self.asked = True
        return None

    def stop(self, reason):
        self.blocked = reason


def _value(value):
    if value is None:
        return "nothing"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, (int, Fraction)):
        return str(value.numerator) if value.denominator == 1 else str(float(value))
    if isinstance(value, dict):
        return "{" + ", ".join(sorted(f"{_value(key)}: {_value(item)}" for key, item in value.items())) + "}"
    if isinstance(value, (set, frozenset)):
        return "{" + ", ".join(sorted(map(_value, value))) + "}"
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(map(_value, value)) + "]"
    name = getattr(value, "name", None)
    if isinstance(name, str) and hasattr(value, "fields"):
        return name.split("\0")[0]
    return re.sub(r" at 0x[0-9a-f]+|\x00\d+", "", repr(value))


def _state(world):
    rows = {}
    for kind, things in world.things.items():
        for thing in things:
            name = thing.name.split("\0")[0]
            rows[f"the {kind.split(chr(0))[0]} {name}"] = "there"
            for field, value in thing.fields.items():
                rows[f"{name}'s {field.split(chr(0))[0]}"] = _value(value)
            for mark in thing.marks:
                rows[f"{name} is {str(mark).split(chr(0))[0]}"] = "so"
    for key, value in world.globals.vars.items():
        name = str(key).split("\0")[0]
        if name and not (hasattr(value, "fields") and getattr(value, "name", "").lower() == name.lower()):
            rows[f"the {name}"] = _value(value)
    return rows


def _run(source, folder, name, seed):
    from .compiler import compile_source
    program = compile_source(source, folder, name, prove=False)
    if program.compiler.keeps_going:
        return {"cannot": "one of them keeps going after its last sentence"}
    private = _shown.holds_private(program.compiler)
    watch = _Watch()
    guard = _guard(watch)
    problem, cut = None, False
    guard.checking = False
    try:
        program.run(out=watch.say, err=lambda text: None, ask=watch.ask, testing=True, simulated=True, seed=seed,
                    trace=watch)
    except EnglishError as error:
        problem = error.message
    except _Enough:
        cut = True
    except Exception as error:
        return {"cannot": watch.blocked or f"a run failed inside the tool ({type(error).__name__})"}
    finally:
        guard.checking = True
    if watch.blocked:
        return {"cannot": watch.blocked}
    return {"said": watch.said, "state": _state(watch.world), "problem": problem, "cut": cut,
            "asked": watch.asked, "private": private}


def _first_said(old, new):
    for index in range(max(len(old["said"]), len(new["said"]))):
        before = old["said"][index] if index < len(old["said"]) else None
        after = new["said"][index] if index < len(new["said"]) else None
        if before is None or after is None or before[0] != after[0]:
            if (before is None and old["cut"]) or (after is None and new["cut"]):
                return None
            where = (after or before)[1]
            return {"number": index + 1, "old": before and before[0], "new": after and after[0],
                    "file": where and where[0], "line": where and where[1], "sentence": where and where[2]}
    return None


def compare_behaviour(old, new, seed=0):
    result = {"status": "unknown", "seed": seed, "why": None, "said": None, "problem": None, "state": [],
              "private": False, "asked": False}
    try:
        before = _run(*old, seed)
        after = _run(*new, seed)
    except EnglishError as error:
        result["why"] = f"one of them can't be run: {error.message}"
        return result
    for side in (before, after):
        if "cannot" in side:
            result["why"] = side["cannot"]
            return result
    result["private"] = before["private"] or after["private"]
    result["asked"] = before["asked"] or after["asked"]
    said = _first_said(before, after)
    cut = before["cut"] or after["cut"]
    problem = None
    rows = []
    if not cut:
        if before["problem"] != after["problem"]:
            problem = {"old": before["problem"], "new": after["problem"]}
        labels = [*before["state"], *(label for label in after["state"] if label not in before["state"])]
        rows = [{"what": label, "old": before["state"].get(label), "new": after["state"].get(label)}
                for label in labels if before["state"].get(label) != after["state"].get(label)]
    if said or problem or rows:
        result["status"] = "differs"
        if not result["private"]:
            result.update(said=said, problem=problem, state=rows)
    elif cut:
        result["why"] = f"one of them was still running after {MOST_SENTENCES:,} sentences or {MOST_SECONDS:g} seconds"
    else:
        result["status"] = "same"
    return result


def lines(run):
    if run["status"] == "unknown":
        return [f"I couldn't compare them by running them: {run['why']}."]
    opening = f"Running both with no input and seed {run['seed']}"
    asked = " Both stop at the first question they ask." if run["asked"] else ""
    if run["status"] == "same":
        return [f"{opening} showed no difference. That is one run, not every case.{asked}"]
    if run["private"]:
        return [f"{opening}, they differ. They hold private information, so what differs isn't shown.{asked}"]
    out = [f"{opening}, they differ.{asked}"]
    said = run["said"]
    if said:
        where = f"line {said['line']}" + (f" of {said['file']}" if said["file"] else "")
        out.append(f"  The first different thing said is at {where}:")
        for label, text in (("before", said["old"]), ("now", said["new"])):
            out.append(f"    {label + ':':8}{'nothing more' if text is None else text}")
    if run["problem"]:
        was = run["problem"]["old"] or "it ran to the end"
        now = run["problem"]["new"] or "it runs to the end"
        out.append(f"  How it ends: before, {was}; now, {now}")
    for row in run["state"][:MOST_ROWS]:
        was = "not there" if row["old"] is None else row["old"]
        now = "not there" if row["new"] is None else row["new"]
        out.append(f"  At the end, {row['what']} was {was} and is {now}.")
    if len(run["state"]) > MOST_ROWS:
        out.append(f"  and {len(run['state']) - MOST_ROWS} more differences in what is kept.")
    return out
