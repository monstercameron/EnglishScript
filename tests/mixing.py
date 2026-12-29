"""Features of the language that each carry a number through unchanged, so that any of them can be put inside any other.

`python -m tests.mixing` runs every feature alone and every ordered pair, and prints each result that isn't listed
in tests/test_mixing.py.
`python -m tests.mixing --triples [--part 1/8]` runs triples, which takes much longer.
`python -m tests.mixing --check again|agree|chapter|example|private|beside [--triples] [--part 1/8] [--sample 100]` checks more about
the same programs: that each does the same every time and under another hash seed, that the compiler, the linter and
--check agree, that its definitions can stand in a chapter, that
its steps do the same in an Example, that a private number in it can't be told from outside, and that features which
have nothing to do with each other can stand side by side, where any refusal is a fault.
"""

from __future__ import annotations

import argparse
import atexit
import contextlib
import functools
import io
import itertools
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main as command_line
from englishscript.linter import lint


COLOURS = ("Red", "Blue", "Green")
ANSWER = "7"
LIMIT = 20
START = "A tray has an amount (number).\n"


@dataclass(frozen=True)
class Piece:
    """Sentences for the top of the program, steps, and a value that is 7 once the steps are done."""

    top: tuple = ()
    steps: tuple = ()
    value: str = ANSWER


FEATURES = {}


def feature(name):
    def keep(make):
        FEATURES[name] = make
        return make
    return keep


def indented(lines, by=1):
    return tuple("  " * by + line for line in lines)


def lines(text):
    return tuple(line for line in text.split("\n") if line.strip())


def around(name, before, *, top="", after="", depth=1):
    """A feature that runs its steps in a block. `before` ends with the line that opens the block."""
    @feature(name)
    def make(piece, colour):
        def said(text):
            return lines(text.replace("COLOUR", colour).replace("colour", colour.lower()))

        body = (*piece.steps, f"Set {colour} Tray's amount to {piece.value}.")
        return Piece((*piece.top, f"There is a tray called {colour} Tray whose amount is 0.", *said(top)),
                     (*said(before), *indented(body, depth), *said(after)), f"{colour} Tray's amount")


def valued(name, value, *, top="", steps=""):
    """A feature that takes a value and gives it back."""
    @feature(name)
    def make(piece, colour):
        def said(text):
            return text.replace("COLOUR", colour).replace("colour", colour.lower()).replace("VALUE", piece.value)

        return Piece((*piece.top, *lines(said(top))), (*piece.steps, *lines(said(steps))), said(value))


def defined(name, head, call, *, top="", after=""):
    """A feature that runs its steps in a verb, which the steps then use."""
    @feature(name)
    def make(piece, colour):
        def said(text):
            return lines(text.replace("COLOUR", colour).replace("colour", colour.lower()))

        body = (*piece.steps, f"Set {colour} Tray's amount to {piece.value}.")
        return Piece((*piece.top, f"There is a tray called {colour} Tray whose amount is 0.", *said(top), *said(head),
                      *indented(body), *said(after)), said(call), f"{colour} Tray's amount")


around("if", "If 2 is more than 1:")
around("otherwise", "If 1 is more than 2:\n  Fail because \"wrong branch\".\nOtherwise:")
around("try", "Try:", after='If that fails:\n  Fail because "wrong: the Try failed".')
around("recovery", 'Try:\n  Fail because "on purpose".\nIf that fails:')
around("step", 'Do as a step called "colour step":')
around("one change", "Together as one change:")
around("at the same time", "At the same time:\n  If 2 is more than 1:", depth=2)
around("race", "Whichever succeeds first:\n  If 2 is more than 1:", after="  Wait 1000 seconds.", depth=2)
around("every", "Let colour rounds be 0.\nEvery 1 second until colour rounds is 1:\n  Add 1 to colour rounds.")
around("wait", "Wait 1 second.\nIf 2 is more than 1:")
around("for each", "For each coloureach in colour ones:", top="Let colour ones be a list of 1.")
around("repeat", "Repeat 1 time:")
around("while", "Let colour left be 1.\nWhile colour left is more than 0:\n  Subtract 1 from colour left.")
around("depending on", 'Depending on "colour":\n  For "colour":', depth=2)
around("decided question", "If colour days count:", top="It is decided that colour days count.")
around("open question",
       'Try:\n  If colour weekends count:\n    Fail because "wrong branch".\nIf that fails because of an open question:',
       top='It is undecided whether:\n  COLOUR weekends count.\nUntil decided:\n  Fail because "wrong: nothing caught it".')
around("allowance", "Within an allowance of $5:")
around("generator", "For each coloureach in colourproduce:",
       top="To colourproduce, giving each (number):\n  Give the next value 1.")
defined("verb", "To colourfill:", "COLOURfill.")
defined("passed verb", "To colourload:", "COLOURhand the verb colourload.",
        after="To colourhand a job (verb taking nothing):\n  Perform the job.")
defined("held verb", "To colourstock:", "For each colour job in colour jobs:\n  Perform the colour job.",
        after="Let colour jobs be a list of the verb colourstock.")
defined("reaction", "Whenever COLOUR Chime becomes rung:", "Now COLOUR Chime is rung.",
        top="A colour bell has a tone (number).\nA colour bell can be rung.\nThere is a colour bell called COLOUR Chime whose tone is 0.")


@feature("each at the same time")
def each_at_the_same_time(piece, colour):
    small = colour.lower()
    return Piece((*piece.top, f"A {small} bowl has a level (number).",
                  f"There is a {small} bowl called {colour} Dish whose level is 0."),
                 (f"For each {small} bowl at the same time:",
                  *indented((*piece.steps, f"Set the {small} bowl's level to {piece.value}."))), f"{colour} Dish's level")


@feature("suppose")
def suppose(piece, colour):
    tray = f"{colour} Tray's amount"
    return Piece((*piece.top, f"There is a tray called {colour} Tray whose amount is 0."),
                 ("Suppose:", *indented((*piece.steps, f"Set {tray} to {piece.value}.", f"If {tray} is not 7:",
                                         '  Fail because "wrong inside the Suppose".'))), f"({tray} + 7)")


@feature("imagine")
def imagine(piece, colour):
    tray, guess = f"{colour} Tray's amount", f"{colour.lower()} guess"
    return Piece((*piece.top, f"There is a tray called {colour} Tray whose amount is 0."),
                 (f"Imagine {guess} (number):", *indented((*piece.steps, f"The answer is {piece.value}.")),
                  f"Adapt {guess} to reality using (the smaller of {guess} and 100) and let {colour.lower()} real be the result."),
                 f"({colour.lower()} real + {tray})")


@feature("look ahead")
def look_ahead(piece, colour):
    tray, small = f"{colour} Tray's amount", colour.lower()
    return Piece((*piece.top, f"There is a tray called {colour} Tray whose amount is 0."),
                 (f"Look 1 step ahead, giving the {small} action (text, if any) and the {small} score (number, if any):",
                  '  Option "wait" does nothing.', '  Option "go":',
                  *indented((*piece.steps, f"Set {tray} to {piece.value}."), 2),
                  f"  Score by {tray}.", "  Search at most 10 states."),
                 f"(the {small} score or else 0)")


valued("variable", "colour value", steps="Let colour value be VALUE.")
valued("arithmetic", "(VALUE * 2 - 7)")
valued("text", "the number of letters in colour word",
       steps='Let colour word be "abcdefg".\nIf VALUE is not 7:\n  Fail because "wrong value".')
valued("worked-out value", "(the colour figure for VALUE)",
       top="To work out the colour figure (number) for a sum (number):\n  The answer is the sum.")
valued("worked-out verb value", "(the result of colour rule with VALUE)",
       top="To work out the colour gauge (number) for a sum (number):\n  The answer is the sum.\n"
           "Let colour rule be the worked-out value colour gauge.")
valued("returning verb", "colour given",
       top="To colourfetch a sum (number), giving (number):\n  The answer is the sum.",
       steps="COLOURfetch VALUE and let colour given be the result.")
valued("contract provider", "(COLOUR Scale's colour weight for VALUE)",
       top="A colour scale must know how to:\n  work out the colour weight (number) for a sum (number).\n"
           "COLOUR Scale is a colour scale:\n  To work out the colour weight (number) for a sum (number):\n"
           "    The answer is the sum.")
valued("kept value", "COLOUR Gauge's copy",
       top="A colour meter has a reading (number) and a copy (number).\n"
           "There is a colour meter called COLOUR Gauge whose reading is 0 and whose copy is 0.\n"
           "Keep each colour meter's copy as the colour meter's reading.",
       steps="Set COLOUR Gauge's reading to VALUE.")
valued("dated property", "colour past",
       top="A colour worker has a historical pay (number).\n"
           "There is a colour worker called COLOUR Ann whose pay is 0.",
       steps='Set COLOUR Ann\'s pay to VALUE, effective on the date "2025-01-01", recorded on the date "2025-01-01".\n'
             'Let colour past be COLOUR Ann\'s pay as of the date "2025-01-05" or else 0.')
valued("private value", "COLOUR Safe's code",
       top="A colour vault has a private code (number).\nThere is a colour vault called COLOUR Safe whose code is 0.",
       steps="Set COLOUR Safe's code to VALUE.")
valued("opinion", "colour echo",
       steps='Ask the model "Echo {VALUE}" and let colour echo (number) be the reply.')
valued("approximate", "(colour root rounded to 0 decimal places)",
       steps="Let colour root be the square root of (VALUE * VALUE).")
valued("known value", "(the current value of colour fact)",
       steps='Let colour fact be known VALUE from "a report" for 1 day.')
valued("queue", "colour next",
       steps="Let colour line be an empty queue of numbers.\nAdd VALUE to the back of colour line.\n"
             "Take the first of colour line as colour next.")
valued("list", "(the total of colour numbers held)", steps="Let colour numbers held be a list of VALUE.")
valued("map", '(the entry for "a" in colour table or else 0)',
       steps='Let colour table be an empty map from text to number.\nSet the entry for "a" in colour table to VALUE.')
valued("record", "colour hand's points", top="A colour card is a record with a points (number).",
       steps="Let colour hand be a colour card whose points is VALUE.")
valued("find", "colour found",
       steps="Find a colour found (whole number between 0 and 10) where:\n  colour found is at most 7.\n"
             "Maximize colour found.\nIf none exists:\n  Fail because \"wrong: nothing found\".\n"
             "If VALUE is not 7:\n  Fail because \"wrong value\".")
valued("relation", "(the number of items in colour crew + 6)",
       top="A colour helper has a lead (colour helper, if any) and a grade (number).\n"
           "A colour junior (colour helper) follows a colour senior (colour helper) when:\n"
           "  the colour junior's lead is the colour senior.\n"
           "There is a colour helper called COLOUR Lead whose grade is 0.\n"
           "There is a colour helper called COLOUR Aide whose lead is COLOUR Lead and whose grade is 0.",
       steps="Set COLOUR Aide's grade to VALUE.\n"
             "Let colour crew be all colour helpers where each c follows COLOUR Lead.")
valued("undecided way", "(the colour age of COLOUR Folder)",
       top="A colour file has a first count (number) and a second count (number).\nA colour file can be parked.\n"
           "There is a colour file called COLOUR Folder whose first count is 0 and whose second count is 0.\n"
           "It is undecided how to work out the colour age (number) of a colour file:\n"
           "  By first days, use the colour file's first count.\n  By second days, use the colour file's second count.\n"
           "Until decided, if they disagree:\n  Now the colour file is parked.",
       steps="Set COLOUR Folder's first count to VALUE.\nSet COLOUR Folder's second count to VALUE.")
valued("paired", "the colour reading of COLOUR Vessel",
       top="A colour jar has a level (number) and a tag (text).\n"
           "To work out the colour reading (number) of a colour jar:\n"
           "  Changing only the colour jar's tag may never change the answer.\n"
           "  The answer is the colour jar's level.\n"
           "There is a colour jar called COLOUR Vessel whose level is 0 and whose tag is \"a\".",
       steps="Set COLOUR Vessel's level to VALUE.")
valued("estimate", "((colour habit's mean or else $0) / $1)",
       top="A colour order has a permanent sent day (date).\n"
           "A colour purchase has a permanent source (colour order) and a permanent day (date) and a permanent value (money).\n"
           'There is a colour order called COLOUR First whose sent day is the date "2025-01-01".',
       steps="Let colour bought be a new colour purchase whose source is COLOUR First and whose day is the date "
             '"2025-01-05" and whose value is (VALUE * $1).\n'
             'Let colour habit be an estimate, as known on the date "2025-06-01":\n'
             "  Follow each colour order for 90 days from its sent day, entered on its sent day.\n"
             "  Look for colour purchases whose source is the colour order, dated by their day and entered on their day.\n"
             "  Average the value of those colour purchases for each colour order.\n"
             '  The records are complete through the date "2025-06-01".\n  Require at least 1 case.')
FORECAST = """Imagine colour NAME over 30 days:
  Spend $0 today.
  Within 30 days, a return contributes (AMOUNT * $1).
  Consider these outcomes:
    100% have a return.
  Call the forecast colour NAME forecast.
"""
OUTLOOK = FORECAST.replace("NAME", "outlook").replace("AMOUNT", "VALUE")
valued("forecast", "(colour return / $1)",
       steps=OUTLOOK + "Adapt colour outlook forecast's expected contribution to reality using (the smaller of colour "
                       "outlook forecast's expected contribution and $100) and let colour return be the result.")
valued("comparison", "(colour length - the number of letters in \"colour outlook forecast\" + 7)",
       steps=OUTLOOK + FORECAST.replace("NAME", "rest").replace("AMOUNT", "6") + """
Compare colour outlook forecast and colour rest forecast over 30 days:
  Prefer the greatest expected contribution.
  When tied, prefer the lower cost today.
  Call the recommendation the colour advice.
Let colour letters be the number of letters in (the choice of the colour advice or else "none").
Adapt colour letters to reality using (the smaller of colour letters and 100) and let colour length be the result.""")
valued("forecasting verb", "colour planned",
       top="To colourplan a sum (number), giving (number):\n"
           + "".join(f"  {line}\n" for line in OUTLOOK.replace("VALUE", "the sum").splitlines())
           + "  Adapt colour outlook forecast's expected contribution to reality using (the smaller of colour outlook "
             "forecast's expected contribution and $100) and let colour sure be the result.\n"
             "  The answer is colour sure / $1.",
       steps="COLOURplan VALUE and let colour planned be the result.")
valued("dependency rule", "COLOUR Chest's load",
       top="A colour crate has a load (number).\nA colour rack has a depth (number).\n"
           "There is a colour crate called COLOUR Chest whose load is 0.\n"
           "There is a colour rack called COLOUR Stand whose depth is 3.\n"
           "A colour crate's load may never depend on a colour rack's depth.",
       steps="Set COLOUR Stand's depth to 4.\nSet COLOUR Chest's load to VALUE.")
valued("sandbox", "colour told", top="Lend the shelf \"SHELF\".",
       steps="Let colour figure sent be VALUE.\n"
             "Let colour script be \"Use the carrying chapter.{new line}Carry {colour figure sent} and let sent be the "
             "result.{new line}Say sent.\".\n"
             "Let colour told be ((the run output of colour script) as a number or else 0).")
valued("chapter verb", "colour carried", steps="Carry VALUE and let colour carried be the result.")


CHAPTER = '''This chapter shares only carry.
To pass on a sum (number), giving (number):
  The answer is the sum.
To carry a sum (number), giving (number):
  Pass on the sum and let kept be the result.
  The answer is kept.
'''


@functools.cache
def shelf():
    """A folder with the chapter in it, to lend to a program that this one runs."""
    folder = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, folder, True)
    Path(folder, "carrying.english").write_text(CHAPTER, encoding="utf-8")
    return folder


def pieces_of(names, inside=Piece()):
    """What the features come to together, the last one innermost and around what is `inside`."""
    for name, colour in reversed(tuple(zip(names, COLOURS))):
        inside = FEATURES[name](inside, colour)
    return Piece(tuple(line.replace("SHELF", shelf()) for line in inside.top), inside.steps, inside.value)


def heading(names):
    head = "EnglishScript 1.41.\n" + ("Use structured English.\n" if "dated property" in names else "")
    return (head + ("Use the carrying chapter.\n" if "chapter verb" in names else "")
            + ("Use the sandbox library.\n" if "sandbox" in names else ""))


def program_of(names, table=False):
    """The program, or the program with its steps in an "Example" with two cases."""
    piece = pieces_of(names)
    steps = (*piece.steps, f"Say {piece.value}.")
    if table:
        replies = ("The model replies:", '  "7".') if "opinion" in names else ()
        steps = ("Let the tried cases be a list of 1, 2.", 'Example "Carried" for each tried case in the tried cases:',
                 *indented((*replies, *piece.steps, f"Expect {piece.value} to be 7.", f"Say {piece.value}.",
                            'Expect what is said to contain "7".', 'Fail because "mixed".',
                            'Expect that to fail because "mixed".')))
    return heading(names) + START + "\n".join((*piece.top, *steps)) + "\n"


def in_two_files(names):
    """(the program, its chapter): the same sentences, with what the features define in the chapter."""
    piece = pieces_of(names)
    chapter = heading(names) + START + "\n".join(piece.top) + "\n"
    return heading(names) + "Use the defining chapter.\n" + "\n".join((*piece.steps, f"Say {piece.value}.")) + "\n", chapter


class TooSlow(Exception):
    pass


def model(question, state, shape, complaint):
    return re.search(r"-?\d+", question).group()


def reading(**chapters):
    texts = {"carrying": CHAPTER, **chapters}
    return lambda path: texts.get(Path(str(path)).stem)


@contextmanager
def in_time():
    def late(*_):
        raise TooSlow

    before = signal.signal(signal.SIGALRM, late)
    signal.alarm(LIMIT)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)


def outcome_of(attempt):
    """What `attempt` gives back, or what went wrong: ("refused", message), ("crash", what) or ("slow", "")."""
    try:
        with in_time():
            return attempt()
    except EnglishError as error:
        return "refused", error.message
    except TooSlow:
        return "slow", f"still going after {LIMIT} seconds"
    except Exception as error:
        return "crash", f"{type(error).__name__}: {error}"


def compiled(source, **chapters):
    return compile_source(source, folder="/", name="/main.english", read=reading(**chapters))


def said_by(program, asked=model):
    said = []
    program.run(out=said.append, model=asked, testing=True)
    return said


def judged(said):
    return ("runs", "") if said == [ANSWER] else ("wrong", said)


def tabled(program):
    report = program.test_report()
    problem = report.base_problem or next((run.problem for run in report.runs if run.problem), None)
    if problem is not None:
        raise problem
    held = [run.status for run in report.runs] == ["passed"] * 2 and all(run.outcomes for run in report.runs)
    return ("runs", "") if held else ("wrong", [])


def result_of(names, table=False):
    """"runs", or what went wrong: ("refused", message), ("wrong", what it said), ("crash", what) or ("slow", "")."""
    def attempt():
        program = compiled(program_of(names, table))
        return tabled(program) if table else judged(said_by(program))

    return outcome_of(attempt)


def again(names):
    """The same program, run twice and compiled again, does the same."""
    def attempt():
        source = program_of(names)
        program = compiled(source)
        first = said_by(program)
        for other in (program, compiled(source)):
            if (then := said_by(other)) != first:
                return "differs", f"said {first}, and then {then}"
        return judged(first)

    kind, detail = result_of(names)
    found = outcome_of(attempt)
    return None if found == (kind, detail) else f"{kind} {detail}, and then {found[0]} {found[1]}"


def agree(names):
    """The compiler, the linter and --check refuse the same programs, for the same reason."""
    source = program_of(names)
    refusal = outcome_of(lambda: compiled(source) and None)
    problems = outcome_of(lambda: lint(source, folder="/", name="/main.english", read=reading()))
    if isinstance(problems, tuple):
        return f"the linter: {problems[0]} {problems[1]}"
    errors = [problem.message for problem in problems if problem.kind == "error"]
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "main.english").write_text(source, encoding="utf-8")
        Path(folder, "carrying.english").write_text(CHAPTER, encoding="utf-8")
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown), contextlib.redirect_stderr(shown):
            status = command_line(["--check", str(Path(folder, "main.english"))])
    if refusal is None:
        if errors or status:
            return f"compiles, but the linter says {errors[:1]} and --check gives {status}"
    elif refusal[0] != "refused" or refusal[1] not in errors or status != 1:
        return f"{refusal[0]} {refusal[1]}, but the linter says {errors[:2]} and --check gives {status}"
    return None


def without_places(detail):
    return re.sub(r"\bline \d+( of [\w./]+)?", "line N", str(detail))


def chapter(names):
    """What the features define can stand in a chapter."""
    source, defining = in_two_files(names)
    kind, detail = result_of(names)
    found = outcome_of(lambda: judged(said_by(compiled(source, defining=defining))))
    if found[0] == kind and (kind != "wrong" or found[1] == detail):
        return None
    return f"{kind} {without_places(detail)}, but with a chapter {found[0]} {without_places(found[1])}"


def example(names):
    """What runs in a program holds in both cases of an "Example", and what is refused is refused there too."""
    kind, detail = result_of(names)
    found = result_of(names, table=True)
    same = kind == found[0] and without_places(detail) == without_places(found[1])
    if kind == "wrong" or same or detail.startswith("wrong"):
        return None
    return f"{kind} {detail}, but in an Example {found[0]} {found[1]}"


def beside(names):
    """Features that have nothing to do with each other can stand in one program, in either order."""
    pieces = [FEATURES[name](Piece(), colour) for name, colour in zip(names, COLOURS)]
    top = [line.replace("SHELF", shelf()) for piece in pieces for line in piece.top]
    steps = [line for piece in pieces for line in piece.steps]
    said = [f"Say {piece.value}." for piece in pieces]
    source = heading(names) + START + "\n".join((*top, *steps, *said)) + "\n"
    found = outcome_of(lambda: ("runs", said_by(compiled(source))))
    return None if found == ("runs", [ANSWER] * len(names)) else f"{found[0]} {found[1]}"


SAFE = """A white vault has a private code (number) and a private tally (number).
There is a white vault called White Safe whose code is SECRET and whose tally is 0.
There is a tray called White Tray whose amount is 0."""
SECRETS = {
    "private change": "If White Safe's code is more than 5:\n  Set White Safe's tally to 9.",
    "wait": "If White Safe's code is more than 5:\n  Wait 1 second.",
    "failure": "Set White Safe's tally to 1 / (White Safe's code - 7).",
    "caught failure": "Try:\n  Set White Safe's tally to 1 / (White Safe's code - 7).\nIf that fails:\n"
                      "  Set White Safe's tally to 2.",
    "public change": "If White Safe's code is more than 5:\n  Set White Tray's amount to 1.",
}
SENDING = ("Say White Tray's amount.", 'Ask the model "Tell 1" and let white heard (number) be the reply.')


def private(names):
    """No accepted program lets a private number be told from what is sent, or from what is said once it has ended."""
    faults = []
    for how, steps in SECRETS.items():
        seen = []
        for secret in ("3", "7"):
            sent = []

            def asked(question, *rest):
                sent.append(question)
                return model(question, *rest)

            piece = pieces_of(names, Piece(lines(SAFE.replace("SECRET", secret)), lines(steps)))
            source = heading(names) + START + "\n".join((*piece.top, *piece.steps, f"Say {piece.value}.", *SENDING)) + "\n"
            program = outcome_of(lambda: compiled(source))
            if isinstance(program, tuple):
                seen.append(("refused before it ran", program[0]))
                continue
            seen.append((outcome_of(lambda: ("ended", said_by(program, asked))), sent))
        if seen[0] != seen[1]:
            faults.append(f"{how}: {seen[0]} with 3 and {seen[1]} with 7")
    return "; ".join(faults) or None


CHECKS = {"again": again, "agree": agree, "chapter": chapter, "example": example, "private": private,
          "beside": beside}


def under_seeds(programs, seeds=("1", "2")):
    """The faults of `programs` that differ with the order Python gives a set."""
    asked = json.dumps([list(names) for names in programs])
    running = [subprocess.Popen([sys.executable, "-m", "tests.mixing", "--outcomes"], stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, text=True, env={**os.environ, "PYTHONHASHSEED": seed})
               for seed in seeds]
    with ThreadPoolExecutor(len(seeds)) as pool:
        first, *others = [json.loads(out) for out, _ in pool.map(lambda child: child.communicate(asked), running)]
    return [f"{' > '.join(names)}: {one}, and under another hash seed {then}"
            for other in others for names, one, then in zip(programs, first, other) if one != then]


def every_outcome():
    """For `under_seeds`: what each program given on standard input does."""
    found = [result_of(tuple(names)) for names in json.load(sys.stdin)]
    print(json.dumps([[kind, json.loads(json.dumps(detail).replace(shelf(), "SHELF"))] for kind, detail in found]))


def every(size):
    return itertools.product(FEATURES, repeat=size)


def sampled(size=None, triples=False):
    """Every program, or `size` of them spread over all, the same each time."""
    programs = [*every(3)] if triples else [*every(1), *every(2)]
    return programs if size is None else random.Random(1).sample(programs, size)


def main(arguments=None):
    reader = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    reader.add_argument("--triples", action="store_true")
    reader.add_argument("--part", default="1/1", help="which share of the programs to run, such as 2/8")
    reader.add_argument("--show", nargs="+", metavar="FEATURE", help="print one program and what it does")
    reader.add_argument("--check", choices=sorted(CHECKS), help="check more about each program than that it runs")
    reader.add_argument("--sample", type=int, metavar="N", help="run only N of the programs, always the same ones")
    reader.add_argument("--outcomes", action="store_true", help=argparse.SUPPRESS)
    chosen = reader.parse_args(arguments)
    if chosen.outcomes:
        every_outcome()
        return 0
    if chosen.show:
        print(program_of(chosen.show), result_of(chosen.show), sep="\n")
        return 0
    from tests.test_mixing import DEEPER, expected, given_later, stopped_while_running
    messages = expected()
    listed = re.compile("|".join(sorted({*messages.values(), *DEEPER})))
    part, parts = map(int, chosen.part.split("/"))
    began, bad = time.time(), 0
    programs = sampled(chosen.sample, chosen.triples)[part - 1::parts]
    for names in programs:
        if chosen.check:
            fault = CHECKS[chosen.check](names)
        else:
            kind, detail = result_of(names)
            fits = kind == "runs" or kind == "refused" and listed.search(detail) or given_later(names, kind, detail)
            fault = None if fits or stopped_while_running(names, kind, detail, messages) else f"{kind} | {detail}"
        if fault:
            bad += 1
            print(" > ".join(names), fault, sep=" | ", flush=True)
    if chosen.check == "again":
        for at in range(0, len(programs), 200):
            for fault in under_seeds(programs[at:at + 200]):
                bad += 1
                print(fault, flush=True)
    print(f"{bad} faults in {time.time() - began:.0f} seconds", file=sys.stderr)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
