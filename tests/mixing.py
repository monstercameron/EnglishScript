"""Features of the language that each carry a number through unchanged, so that any of them can be put inside any other.

`python -m tests.mixing` runs every feature alone and every ordered pair, and prints each result that isn't listed
in tests/test_mixing.py.
`python -m tests.mixing --triples [--part 1/8]` runs triples, which takes much longer.
"""

from __future__ import annotations

import argparse
import atexit
import functools
import itertools
import re
import shutil
import signal
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from englishscript import EnglishError, compile_source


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


def program_of(names, table=False):
    """The program with the last feature innermost, or with its steps in an "Example" with two cases."""
    piece = Piece()
    for name, colour in reversed(tuple(zip(names, COLOURS))):
        piece = FEATURES[name](piece, colour)
    head = "EnglishScript 1.41.\n" + ("Use structured English.\n" if "dated property" in names else "")
    if "chapter verb" in names:
        head += "Use the carrying chapter.\n"
    if "sandbox" in names:
        head += "Use the sandbox library.\n"
    steps = (*piece.steps, f"Say {piece.value}.")
    if table:
        replies = ("The model replies:", '  "7".') if "opinion" in names else ()
        steps = ("Let the tried cases be a list of 1, 2.", 'Example "Carried" for each tried case in the tried cases:',
                 *indented((*replies, *piece.steps, f"Expect {piece.value} to be 7.")))
    text = "\n".join((*piece.top, *steps)).replace("SHELF", shelf())
    return head + START + text + "\n"


class TooSlow(Exception):
    pass


def model(question, state, shape, complaint):
    return re.search(r"-?\d+", question).group()


def result_of(names, table=False):
    """"runs", or what went wrong: ("refused", message), ("wrong", what it said), ("crash", what) or ("slow", "")."""
    said = []

    def late(*_):
        raise TooSlow

    before = signal.signal(signal.SIGALRM, late)
    signal.alarm(LIMIT)
    try:
        source = program_of(names, table)
        program = compile_source(source, folder="/", name="/main.english",
                                 read=lambda path: CHAPTER if str(path).endswith("carrying.english") else None)
        if table:
            report = program.test_report()
            problem = report.base_problem or next((run.problem for run in report.runs if run.problem), None)
            if problem is not None:
                raise problem
            if [run.status for run in report.runs] == ["passed"] * 2 and all(run.outcomes for run in report.runs):
                said = [ANSWER]
        else:
            program.run(out=said.append, model=model, testing=True)
    except EnglishError as error:
        return "refused", error.message
    except TooSlow:
        return "slow", f"still going after {LIMIT} seconds"
    except Exception as error:
        return "crash", f"{type(error).__name__}: {error}"
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, before)
    return ("runs", "") if said == [ANSWER] else ("wrong", said)


def every(size):
    return itertools.product(FEATURES, repeat=size)


def main(arguments=None):
    reader = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    reader.add_argument("--triples", action="store_true")
    reader.add_argument("--part", default="1/1", help="which share of the programs to run, such as 2/8")
    reader.add_argument("--show", nargs="+", metavar="FEATURE", help="print one program and what it does")
    chosen = reader.parse_args(arguments)
    if chosen.show:
        print(program_of(chosen.show), result_of(chosen.show), sep="\n")
        return 0
    from tests.test_mixing import DEEPER, expected, given_later, stopped_while_running
    messages = expected()
    listed = re.compile("|".join(sorted({*messages.values(), *DEEPER})))
    part, parts = map(int, chosen.part.split("/"))
    began, bad = time.time(), 0
    programs = every(3) if chosen.triples else itertools.chain(every(1), every(2))
    for number, names in enumerate(programs):
        if number % parts != part - 1:
            continue
        kind, detail = result_of(names)
        fits = kind == "runs" or kind == "refused" and listed.search(detail) or given_later(names, kind, detail)
        if not fits and not stopped_while_running(names, kind, detail, messages):
            bad += 1
            print(" > ".join(names), kind, detail, sep=" | ", flush=True)
    print(f"{bad} faults in {time.time() - began:.0f} seconds", file=sys.stderr)
    return bool(bad)


if __name__ == "__main__":
    sys.exit(main())
