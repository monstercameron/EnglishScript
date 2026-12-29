import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from englishscript import EnglishError, _debug, _reduce, compile_source
from englishscript.__main__ import main
from englishscript._cases import pin
from englishscript._shown import words_without_values
from englishscript._debug_record import record
from englishscript._run_record import record as record_run
from englishscript.describe import compute_ast_sha256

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

    def test_a_record_does_not_say_it_stopped_when_private_data_can_decide_that(self):
        source = 'A guest has a private pin (number).\nThere is a guest called Ada whose pin is {pin}.\nLet share be 100 / Ada\'s pin.\n'
        self.assertIn('"ended": "not told"', self.alike(recorded, source, (4821, 0)))
        self.assertIn('"ended": "finished"', recorded(SHOP.format(pin=4821)))

    def test_test_data_does_not_say_a_case_stopped_when_private_data_can_decide_that(self):
        source = ("A guest has a private pin (number).\nThere is a guest called Ada whose pin is {pin}.\n"
                  'Example "x":\n  Let share be 100 / Ada\'s pin.\n  Expect 1 to be 2.\n')
        for value in (4821, 0):
            out = io.StringIO()
            with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(out):
                Path(folder, "main.english").write_text(source.format(pin=value), encoding="utf-8")
                main(["--test", "--json", str(Path(folder, "main.english"))])
            self.assertNotIn("stopped\"", out.getvalue().replace('"stopped": 0', ""))

    def test_no_digest_of_a_private_source_can_be_guessed_against(self):
        source = SHOP.format(pin=4821)
        self.assertNotEqual(compute_ast_sha256(source), hashlib.sha256(source.encode()).hexdigest())
        self.assertEqual(compute_ast_sha256(source), compute_ast_sha256(source))
        with mock.patch.dict(os.environ, {"ENGLISHSCRIPT_PROOF_SECRET": "a" * 40}):
            first = pin(source)
        with mock.patch.dict(os.environ, {"ENGLISHSCRIPT_PROOF_SECRET": "b" * 40}):
            self.assertNotEqual(pin(source), first)
        self.assertEqual(pin('Say "a".\n'), hashlib.sha256(b'Say "a".\n').hexdigest())

    def test_a_run_does_not_quote_a_private_value_in_its_problem_unless_asked(self):
        program = compile_source('A member has a private code (number).\nThere is a member called Ann whose code is 5173.\n'
                                 "Repeat Ann's code * -1 times:\n  Say \"x\".\n")
        for shown, value in ((False, "(private)"), (True, "-5,173")):
            program.compiler.show_private = shown
            with self.assertRaises(EnglishError) as caught:
                program.run(out=print)
            self.assertIn(value, caught.exception.message)

    def test_a_problem_keeps_names_sentences_and_lines_and_hides_values(self):
        compiler = compile_source('A user has a private pin (text).\nThere is a user called Ada whose pin is "4142".\n'
                                  'To log a note (text):\n  Say "noted".\n').compiler
        said = words_without_values(compiler, '"log" now asks on line 12: "Say \\"noted\\"."  "Log Ada\'s pin." "4142" "shingles" -5,173')
        for kept in ('"log" now', "line 12"):
            self.assertIn(kept, said)
        for hidden in ("4142", "shingles", "5,173"):
            self.assertNotIn(hidden, said)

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

    def test_a_proof_names_a_private_value_without_showing_it(self):
        source = ('A guest has a private pin (number) and a tab (number).\n'
                  'There is a guest called Ada whose pin is {pin} and whose tab is 0.\n'
                  "In every case, Ada's pin is at most 100.\n"
                  'To weigh a limit (number):\n'
                  "  If Ada's pin is more than 5000:\n"
                  '    In every case, the limit is at most 10.\n')

        def proved(pin, folder, *options):
            path, kept = Path(folder, "guest.english"), Path(folder, "cases.json")
            path.write_text(source.format(pin=pin), encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                main(["--prove", "--write-cases", str(kept), *options, str(path)])
            written = json.loads(kept.read_text(encoding="utf-8"))
            del written["source_sha256"]
            return out.getvalue().replace(folder, "DIR"), written

        with tempfile.TemporaryDirectory() as folder:
            one, two = (proved(pin, folder) for pin in PINS)
            self.assertEqual(one, two)
            self.assertIn("Here Ada's pin is (private).", one[0])
            self.assertIn("the limit is 100 and Ada's pin is (private)", one[0])
            self.assertIn("Here Ada's pin is 4821.", proved(4821, folder, "--show-private")[0])


if __name__ == "__main__":
    unittest.main()
