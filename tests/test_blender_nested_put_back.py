"""SYNTAX 8.8 at every depth: each way of putting back inside each other one, run and built."""
import itertools
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript.native.build import _find_compiler
from tests.test_blender_built_kept import built

HEAD = """A dial has a reading (number) and a level (number).
Keep each dial's level as its reading * 2.
There is a dial called Gauge whose reading is 1 and whose level is 2.
Let count be 0.
Let mishaps be 0.
Let notes be an empty list of text.
Whenever a dial's reading changes:
  Add 1 to count.
A dial's reading is never more than 1,000.
To show the state:
  Say "{Gauge's reading} {count} {the number of items in notes} {the number of dials}".
"""
FIRST = "Add 1 to Gauge's reading.\nAdd \"a\" to notes.\n"
SECOND = ("Add 10 to Gauge's reading.\nAdd \"b\" to notes.\n"
          "There is a new dial whose reading is 5 and whose level is 10.\n")
SHOW = "Show the state.\n"
HANDLED = "If that fails:\n  Add 0 to mishaps.\n"
QUIET = {"together", "undo"}
PUT_BACK = {"try", "waiting try", "together", "attempts", "suppose", "undo", "lost"}
FORMS = ["try", "kept try", "waiting try", "together", "attempts", "suppose", "undo", "step", "lost", "won"]
NOT_TOGETHER_WITH = {"waiting try", "lost", "won"}


def indent(text, by=2):
    return "".join(" " * by + line + "\n" for line in text.splitlines())


def wrapped(form, body, tag):
    fail = 'Fail because "no".\n'
    if form == "try":
        return "Try:\n" + indent(body + fail) + HANDLED, ""
    if form == "kept try":
        return "Try:\n" + indent(body) + HANDLED, ""
    if form == "waiting try":
        return "Try:\n" + indent(body + "Wait for 1 second.\n" + fail) + HANDLED, ""
    if form == "together":
        return "Try:\n  Together as one change:\n" + indent(body + fail, 4) + HANDLED, ""
    if form == "attempts":
        return "Try up to 2 times:\n" + indent(body + fail) + HANDLED, ""
    if form == "suppose":
        return "Suppose:\n" + indent(body), ""
    if form == "undo":
        return f'Do as a step called "{tag}":\n' + indent(body) + f'Undo "{tag}".\n', ""
    if form == "step":
        return f'Do as a step called "{tag}":\n' + indent(body), ""
    verb = f"To run the {tag} part:\n" + indent(body + ("Wait for 50 seconds.\n" if form == "lost" else ""))
    seconds = 90 if form == "won" else 30 if tag == "outer" else 20
    return f"Whichever succeeds first:\n  Run the {tag} part.\n  Wait for {seconds} seconds.\n", verb


def allowed(outer, inner):
    if {outer, inner} <= {"undo", "step"}:
        return False
    if outer in ("undo", "step") and inner in ("waiting try", "lost", "won"):
        return False
    if outer == "together" and inner in NOT_TOGETHER_WITH:
        return False
    return not (outer == "suppose" and inner in NOT_TOGETHER_WITH)


def program(outer, inner):
    deep = "" if {outer, inner} & (QUIET | {"step"}) else SHOW
    mid = "" if outer in QUIET | {"step"} else SHOW
    inside, first_verb = wrapped(inner, SECOND + deep, "inner")
    outside, second_verb = wrapped(outer, FIRST + mid + inside + mid, "outer")
    return (HEAD + first_verb + second_verb + "Meanwhile:\n  Let idle be 0.\n" + SHOW + outside + SHOW
            + "Wait for 100 seconds.\nSay Gauge's level.\n")


def expected(outer, inner):
    def said(state):
        return " ".join(map(str, state))

    def step(state, reading, dials):
        return state[0] + reading, state[1] + 1, state[2] + 1, state[3] + dials

    deep = not {outer, inner} & (QUIET | {"step"})
    mid = outer not in QUIET | {"step"}
    state = (1, 0, 0, 1)
    out = [said(state)]
    for _ in range(2 if outer == "attempts" else 1):
        start = state
        state = step(state, 1, 0)
        out += [said(state)] * mid
        for _ in range(2 if inner == "attempts" else 1):
            at = state
            state = step(state, 10, 1)
            out += [said(state)] * deep
            if inner in PUT_BACK:
                state = at
        out += [said(state)] * mid
        if outer in PUT_BACK:
            state = start
    return out + [said(state), str(2 * state[0])]


def run(source):
    out = []
    compile_source(source).run(out=lambda text: out.append(str(text)), simulated=True, seed=1)
    return [line for line in out if line[:1].isdigit()]


PRIVATE_LOSER = """A safe has a private code (text).
There is a safe called Box whose code is "0".
To run the slow part:
  Wait for 50 seconds.
  Say "slow".
Whichever succeeds first:
  Run the slow part.
  Wait for 20 seconds.
Say "done".
"""


class Nested(unittest.TestCase):
    def test_each_way_inside_each_other_keeps_what_the_table_says(self):
        for outer, inner in itertools.product(FORMS, FORMS):
            with self.subTest(outer=outer, inner=inner):
                if allowed(outer, inner):
                    self.assertEqual(run(program(outer, inner)), expected(outer, inner))
                else:
                    with self.assertRaises(EnglishError):
                        run(program(outer, inner))


class StepsSayBeforeRunning(unittest.TestCase):
    def test_a_recorded_event_in_a_step(self):
        head = "A visit event is called visited with guest (text).\nThe visit history is complete.\n"
        record = ('Record a visit with identity "v", event time "2026-01-02T10:00:00Z", sequence 2, '
                  'guest "Alex".\n')
        step = 'Do as a step called "s":\n' + indent(record)
        for source in (head + step, head + "Try:\n" + indent(step) + "If that fails:\n  Say the problem.\n",
                       head + "To go:\n" + indent(step) + "Go.\n"):
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, "can't be undone"):
                compile_source(source)

    def test_a_step_written_inside_a_step(self):
        source = ('Let n be 0.\nTry:\n  Do as a step called "s":\n    Do as a step called "t":\n      Add 1 to n.\n'
                  'If that fails:\n  Say the problem.\n')
        with self.assertRaisesRegex(EnglishError, "inside another step"):
            compile_source(source)

    def test_a_variable_a_settled_block_also_changes(self):
        source = ('Let n be 0.\nWhenever everything has settled:\n  Add 100 to n.\n'
                  'Do as a step called "s":\n  Add 1 to n.\n')
        with self.assertRaisesRegex(EnglishError, "this step also changes"):
            compile_source(source)


class RestoreSaysWhatItCannotWrite(unittest.TestCase):
    def test_a_private_property_changed_since_the_snapshot(self):
        source = ('A safe has a private code (text).\nThere is a safe called Box whose code is "0".\n'
                  "Try:\n  Let saved be a snapshot of the world.\n  Set Box's code to \"b\".\n"
                  "  Restore the world to saved.\nIf that fails:\n  Say the problem.\n")
        out = []
        compile_source(source).run(out=out.append, simulated=True)
        self.assertEqual(len(out), 1)
        self.assertIn("such as a private property", out[0])


RACE = """Let count be 0.
To bump the count:
  Add 10 to count.
"""
LAST_IN_TRY = RACE + """Try:
  Whichever succeeds first:
    Bump the count.
    Wait for 90 seconds.
If that fails:
  Say the problem.
Say count.
"""
RACE_THEN = RACE + """Try:
  Whichever succeeds first:
    Bump the count.
    Wait for 90 seconds.
  {}
If that fails:
  Say the problem.
Say count.
"""
SLOW = """Let count be 0.
Let total be 0.
To run the slow part:
  Try:
    Add 1 to count.
    Try:
      Add 1 to total.
      Wait for 10 seconds.
    If that fails:
      Add 7 to total.
  If that fails:
    Add 7 to total.
To run the fast part:
  Wait for 1 second.
  Add 100 to count.
Meanwhile:
  Wait for 0.5 seconds.
  Add 5 to total.
"""
GIVEN_UP = """Whichever succeeds first:
  Run the slow part.
  Run the fast part.
Say "{count} {total}".
Wait for 60 seconds.
Say "{count} {total}".
"""
GIVEN_UP_IN_A_TRY = """Try:
  Add 1,000 to total.
  Whichever succeeds first:
    Run the slow part.
    Run the fast part.
  Wait for 1 second.
If that fails:
  Say the problem.
Say "{count} {total}".
"""
HELD_RACES = {
    "the last thing in a Try": LAST_IN_TRY,
    "a Try that then fails": RACE_THEN.format('Fail because "no".'),
    "a Try that then waits": RACE_THEN.format("Wait for 1 second."),
    "a Try that waits": RACE + """Try:
  Add 1 to count.
  Whichever succeeds first:
    Bump the count.
    Wait for 90 seconds.
  Fail because "no".
If that fails:
  Say the problem.
Say count.
""",
    "another race": RACE + """To run the outer part:
  Add 1 to count.
  Whichever succeeds first:
    Bump the count.
    Wait for 90 seconds.
Whichever succeeds first:
  Run the outer part.
  Wait for 200 seconds.
Say count.
""",
}
HELD_RACES["a waiting Try given up by the race"] = SLOW + GIVEN_UP
HELD_RACES["a waiting Try given up by a race inside a Try"] = SLOW + GIVEN_UP_IN_A_TRY


@unittest.skipUnless(_find_compiler(None), "A local C compiler is required for native programs")
class BuiltRaces(unittest.TestCase):
    def test_a_race_over_held_changes_is_built_as_it_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            for number, (name, source) in enumerate(HELD_RACES.items()):
                with self.subTest(over=name):
                    made = built(Path(folder), f"r{number}", source)
                    lines = [line for line in made.stdout.splitlines() if line[:1].isdigit()]
                    self.assertEqual((made.returncode, lines), (0, run(source)), made.stderr)

    def test_giving_up_a_wait_in_a_program_with_private_values_is_built(self):
        with tempfile.TemporaryDirectory() as folder:
            made = built(Path(folder), "private", PRIVATE_LOSER)
        self.assertEqual((made.returncode, made.stdout), (0, "done\n"), made.stderr)


if __name__ == "__main__":
    unittest.main()
