import contextlib
import io
import shutil
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.native.cli import main
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.native.lean_program import build_lean_program, emit_lean_program

HAS_LEAN = bool(shutil.which("lean") and shutil.which("lake"))

BANK = '''An account has a balance (number).
An account's balance is never less than 0.
To withdraw an amount (number) from an account:
  If the amount is at least 0 and the amount is at most the account's balance:
    Subtract the amount from the account's balance.
  Otherwise:
    Say "Refused {the amount}."
To grab an amount (number) from an account:
  Subtract the amount from the account's balance.
There is an account called Savings whose balance is 50.
There is an account called Travel whose balance is 5.
Withdraw 20 from Savings.
Withdraw 60 from Savings.
Repeat 3 times:
  Withdraw 1.5 from Travel.
Say "Savings {Savings's balance}, travel {Travel's balance}."
Grab 10 from Travel.
Say "Never said."
'''

TRANSFER = '''An account has a balance (money) and a limit (money).
An account can be frozen.
An account's balance is never less than $0.
An account's balance is never more than its limit.
To move an amount (money) from a giver (account) to a taker (account):
  This verb works only when the amount is at least $0.
  If the giver is frozen:
    Fail because "{the giver} is frozen".
  If the amount is more than the giver's balance:
    Say "Not enough."
    Stop.
  Subtract the amount from the giver's balance.
  Add the amount to the taker's balance.
There is an account called Ada whose balance is $50 and whose limit is $100.
There is an account called Bo whose balance is $5.25 and whose limit is $1,000.
Move $20 from Ada to Bo.
Move $20 from Ada to Ada.
Move $200 from Ada to Bo.
Let total be $0.
For each account:
  Add the account's balance to total.
Say total.
Now Ada is frozen.
Move $1 from Ada to Bo.
'''

MIXED = '''A mood is one of happy or sad.
A pet has a title (text), a mood (mood) and an age (number).
There is a pet called Rex whose title is "it's a \\\\ and a naïve name" and whose mood is sad and whose age is 12.
To work out the double (number) of an amount (number):
  The answer is the amount * 2.
To compare a first (number) with a second (number), giving (number):
  If the first is more than the second:
    The answer is the first - the second.
  The answer is the double of the second.
Compare 3 with 8 and let gap be the result.
Say gap.
Let n be 4.
While n is more than 0:
  Subtract 1 from n.
  If n is 2:
    Say "two".
  Otherwise if n is 1:
    Set Rex's age to Rex's age / 7.
    Set Rex's mood to happy.
Repeat n times:
  Say "never".
Say "{Rex} {Rex's title} {Rex's age} {Rex's mood}".
Say 5 / n.
'''


@unittest.skipUnless(HAS_LEAN, "Lean 4 is required")
class LeanPrograms(unittest.TestCase):
    def build(self, source):
        program = compile_source(source)
        with tempfile.TemporaryDirectory() as folder:
            build = build_lean_program(program, Path(folder) / "program")
            result = subprocess.run([str(build.output)], capture_output=True, text=True, check=False)
        return build, result

    def interpreted(self, source):
        said = io.StringIO()
        problem = None
        with contextlib.redirect_stdout(said):
            try:
                compile_source(source).run()
            except EnglishError as error:
                problem = error
        return said.getvalue(), problem

    def assert_same(self, source, result):
        said, problem = self.interpreted(source)
        self.assertEqual(result.stdout, said)
        self.assertEqual(result.returncode, 0 if problem is None else 1)
        if problem is not None:
            self.assertIn(problem.message, result.stderr)

    def test_a_proved_rule_check_is_left_out_and_the_other_still_stops_the_program(self):
        build, result = self.build(BANK)
        checks = [(check.line, check.proved) for check in build.checks if check.kind == "rule"]
        self.assertEqual(checks, [(5, True), (9, False)])
        self.assertEqual(build.source.count("← must_hold"), 1)
        self.assertNotIn("sorry", build.source)
        self.assert_same(BANK, result)
        self.assertIn("(Travel's balance is 0.5 and would become -9.5.)", result.stderr)

    def test_what_a_verb_needs_and_two_names_for_one_thing(self):
        build, result = self.build(TRANSFER)
        rules = [check.proved for check in build.checks if check.kind == "rule"]
        self.assertEqual(rules, [True, True, True, False])
        self.assertTrue(all(check.proved for check in build.checks if check.kind == "needs"))
        self.assert_same(TRANSFER, result)

    def test_text_choices_answers_loops_and_dividing_by_zero(self):
        build, result = self.build(MIXED)
        self.assertEqual([check.proved for check in build.checks if check.kind == "zero"], [False])
        self.assert_same(MIXED, result)

    def test_values_are_written_as_the_interpreter_writes_them(self):
        lines = []
        for value in ("0", "-0.00004", "1234567.891", "-1000", "0.00005", "999999.99995"):
            lines += [f"Say {value}.", f"Say {value} / 3."]
        for value in ("$0.005", "-$0.004", "$1,234,567.8", "-$12.50", "$999.995"):
            lines += [f"Say {value}.", f"Say {value} / 7."]
        lines += ["Say 12.5%.", "Say 1% / 3."]
        source = "\n".join(lines) + "\n"
        self.assert_same(source, self.build(source)[1])

    def test_lean_refuses_a_check_left_out_without_a_proof(self):
        source, checks = emit_lean_program(compile_source(BANK))
        self.assertTrue(all(check.proved for check in checks))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "Program.lean"
            path.write_text(source, encoding="utf-8")
            result = subprocess.run(["lean", "-M", "4000", str(path)], capture_output=True, text=True, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("grind", result.stdout)

    def test_the_command_reports_every_check(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bank.english"
            path.write_text(BANK, encoding="utf-8")
            said = io.StringIO()
            with contextlib.redirect_stdout(said):
                code = main([str(path), "--backend", "lean", "-o", str(Path(folder) / "bank")])
            self.assertEqual(code, 0)
        self.assertIn("Lean proved 1 of 2 checks.", said.getvalue())
        self.assertIn("Line 5, rule check: left out, proved.", said.getvalue())
        self.assertIn("Line 9, rule check: still checked while it runs.", said.getvalue())


class Refusals(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(UnsupportedSemanticsError) as caught:
            emit_lean_program(compile_source(source))
        return str(caught.exception)

    def test_what_is_not_supported_is_named(self):
        box = "A box has a weight (number).\nThere is a box called Red whose weight is 1.\n"
        self.assertIn("reactions", self.refused(
            box + "Whenever a box's weight changes:\n  Say \"changed\".\nSet Red's weight to 2.\n"))
        self.assertIn("this sentence on line 3", self.refused(
            box + "Try:\n  Set Red's weight to 2.\nIf that fails:\n  Say \"no\".\n"))
        self.assertIn("after the program has started", self.refused(
            box + "Say 1.\nThere is a box called Blue whose weight is 1.\n"))
        self.assertIn("kinds of its own", self.refused(
            "A box has a weight (number).\nA crate is a kind of box.\nSay 1.\n"))
        self.assertIn("outside this verb", self.refused(
            "Let total be 1.\nTo grow:\n  Add 1 to total.\nGrow.\nSay total.\n"))
        self.assertIn("which uses itself", self.refused(
            "To count from a start (number):\n  If the start is more than 0:\n    Count from the start - 1.\nCount from 3.\n"))

    def test_a_loop_over_only_some_things_is_refused(self):
        world = ("A knight has an age (number) and a liege (knight, if any).\nA knight can be sworn.\n"
                 "There is a knight called Arthur whose age is 5.\nThere is a sworn knight called Bors whose age is 7.\n")
        for heading in ("For each knight whose age is 5", "For each other in knights whose age is 5",
                        "For each other at place in knights", "For each sworn knight", "For each knight of Arthur"):
            with self.subTest(heading):
                self.assertIn("this loop on line 5", self.refused(world + heading + ':\n    Say "here".\n'))

    def test_an_exact_fraction_is_written_exactly(self):
        source, _ = emit_lean_program(compile_source("Let x be 1 / 3.\nSay x.\n"))
        self.assertIn("(1 : Rat) / (3 : Rat)", source)
        self.assertEqual(Fraction(1, 3), compile_source("Let x be 1 / 3.\n").run(testing=True).globals.vars["x"])


if __name__ == "__main__":
    unittest.main()
