import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from englishscript import _debug, _reduce, compile_source
from englishscript._debug_record import record
from englishscript._run_record import record as record_run

SHOP = '''A guest has a label (text) and a private pin (number) and a private visits (number).
There is a guest called Ada whose label is "front" and whose pin is {pin} and whose visits is 0.
Let the count be 0.

To check a guest:
  If the guest's pin is more than 5000:
    Add 1 to the guest's visits.
    Say "big".
  Otherwise:
    Say "small".
  Add 1 to the count.

Repeat 2 times:
  If Ada's pin is 4821:
    Set Ada's pin to 4821.
    Say "found".
Check Ada.
Say Ada's pin.
Set Ada's label to "back".
Say "Welcome.".
'''
FAILING = '''A guest has a private pin (number).
There is a guest called Ada whose pin is {pin}.
Try:
  Let share be 100 / Ada's pin.
If that fails:
  Say "none".
Say "done".
'''
PINS = (4821, 7345)


def debugged(source):
    session = _debug.Session(record(compile_source(source)), entry="main.english")
    seen = [session.command(text) for text in
            ("Step.", "Step.", "Step over.", "Watch Ada's pin.", "Stop when Ada's pin changes.", "Stop at line 3.",
             "Continue.", "Show the state.", "Back one sentence.", "Continue.", "Continue.", "Show what changed.")]
    return json.dumps([seen, session.shown_watches(), session.exported(), len(session.sentences)])


def recorded(source):
    found = record_run(source, ".", "shop.english")
    found.pop("pin")
    return json.dumps(found)


def reduced(source, *options):
    with tempfile.TemporaryDirectory() as folder:
        Path(folder, "main.english").write_text(source, encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            status = _reduce.main([str(Path(folder, "main.english")), *options])
        return f"{status} {out.getvalue()}".replace(folder, "")


class PrivateToolTests(unittest.TestCase):
    def alike(self, tool, template, values=PINS):
        first, second = (tool(template.format(pin=value)) for value in values)
        self.assertEqual(first, second)
        for value in filter(None, values):
            self.assertNotIn(str(value), first)
        return first

    def test_the_debugger_shows_the_same_whatever_the_private_value_is(self):
        self.assertIn("back", self.alike(debugged, SHOP))
        self.alike(debugged, FAILING, (4821, 0))

    def test_a_recorded_run_is_the_same_whatever_the_private_value_is(self):
        shown = self.alike(recorded, SHOP)
        self.assertIn("Welcome.", shown)
        self.assertIn('"after": "back"', shown)
        self.alike(recorded, FAILING, (4821, 0))

    def test_reduce_does_not_run_a_program_with_private_information_unasked(self):
        failing = 'A guest has a private pin (number).\nThere is a guest called Ada whose pin is {pin}.\nLet share be 100 / Ada\'s pin.\n'
        for options in (("--list",), ("--list", "--phase", "run"), ("--list", "--prints", "x")):
            with self.subTest(options):
                shown = self.alike(lambda source: reduced(source, *options), failing, (4821, 0))
                self.assertIn("--show-private", shown)
        self.assertIn("divide by zero", reduced(failing.format(pin=0), "--list", "--show-private"))

    def test_a_test_report_shows_no_number_that_the_run_took_from_private_data(self):
        source = ('A member has a private code (number).\nThere is a member called Ann whose code is 5173.\n'
                  "Example \"x\":\n  Repeat Ann's code * -1 times:\n    Say \"x\".\n")
        problem = compile_source(source).test_report().runs[0].problem
        self.assertIsNotNone(problem)
        self.assertNotIn("5,173", problem.message)
        self.assertIn("repeat", problem.message)
        ruled = ("A member has a private balance (money).\nA member's balance is never less than $0.\n"
                 'There is a member called Ann whose balance is $5.\n'
                 "Example \"x\":\n  Subtract $9 from Ann's balance.\n")
        self.assertIn("never less than $0.", compile_source(ruled).test_report().runs[0].problem.message)


if __name__ == "__main__":
    unittest.main()
