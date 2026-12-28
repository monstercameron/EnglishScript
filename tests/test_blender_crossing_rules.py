import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from englishscript.__main__ import main
from englishscript.compiler import compile_source, prove_source
from englishscript.lexer import EnglishError

PROGRAM = """A tool has a worth (money), a count (number).
A tool's worth is provably never less than $0.
There is a tool called Ladder whose worth is $80 and whose count is 0.

To see:
  Let x be 1.
  On the hall:
    Try:
      On the shed:
        {far}
    If that fails because of a network outage:
      Set x to 3.
  Say x.

See.
"""


def rule(far):
    results = prove_source(PROGRAM.format(far=far))[0]
    return [one.status for one in results if one.rule_text is not None]


class RulesBesideACrossing(unittest.TestCase):
    def test_a_crossing_that_cannot_touch_a_rule_leaves_it_proved(self):
        for far in ("Set x to 2.", "Add 1 to Ladder's count."):
            with self.subTest(far):
                self.assertNotIn("unknown", rule(far))

    def test_a_crossing_that_could_break_a_rule_leaves_it_open(self):
        self.assertIn("unknown", rule("Subtract $100 from Ladder's worth."))


class ReleasesWithNothingToProve(unittest.TestCase):
    def test_what_was_released_is_listed_and_refused_by_strict_guarantees(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "codes.english")
            path.write_text("A member has a private pin (number).\nThere is a member called Ada whose pin is 1.\n"
                            'Let code be Ada\'s pin.\nRelease code as public because "asked".\n', encoding="utf-8")
            for flags, status in ((["--prove"], 0), (["--prove", "--strict-guarantees"], 1)):
                with self.subTest(flags=flags):
                    out = io.StringIO()
                    with redirect_stdout(out), redirect_stderr(io.StringIO()):
                        self.assertEqual(main([str(path), *flags]), status)
                    self.assertIn('released "code" because "asked"', out.getvalue())
            for flags in (["--strict-guarantees"], ["--check", "--strict-guarantees"], ["--test", "--strict-guarantees"]):
                with self.subTest(flags=flags):
                    out = io.StringIO()
                    with redirect_stdout(out), redirect_stderr(out), self.assertRaises(SystemExit) as stopped:
                        main([str(path), *flags])
                    self.assertEqual(stopped.exception.code, 2)
                    self.assertIn("goes with --prove or --certificate", out.getvalue())


REPLAYED = """To charge a delay (number), giving (money):
  This verb may be rewritten.
  This verb works only when the delay is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least $0.
  The answer is $1 * the delay.

A revision called half for charge:
  The answer is $0.50 * the delay.

To see:
  On the hall:
    Try:
      On the shed:
        Say "there".
    If that fails because of a network outage:
      Say "away".

See.
Charge 3 and let due be the result.
Install half only when, replaying the last 10 calls:
  Let the spend be the total of the answers.
  The spend is less than the old spend.
"""


class ReplayBesideACrossing(unittest.TestCase):
    def test_the_refusal_says_it_is_the_crossing(self):
        with self.assertRaisesRegex(EnglishError, "crosses to another place"):
            compile_source(REPLAYED)


if __name__ == "__main__":
    unittest.main()
