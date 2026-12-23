import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import compile_file, compile_source
from englishscript.native.build import NativeBuildError, _find_compiler
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError

ROOT = Path(__file__).resolve().parents[1]

THINGS = '''A knight has a courage (number) and a purse (money, if any).
A knight can be sworn.
A knight is rich when it has a purse and its purse is at least $100.
The worth of a knight is its courage * 2.
A knight's courage is never less than 0.
There is a sworn knight called Ann whose courage is 5 and whose purse is $120.
There is a knight called Bob whose courage is 7.
Say "{the number of sworn knights}, {the number of rich knights}, {the total purse of knights}".
For each knight whose courage is more than 5:
  Say "{the knight}: {the knight's worth}".
Remove Bob.
Say the number of knights.
Subtract 9 from Ann's courage.
'''

PROBLEMS = '''To share a sum (number) by a count (number):
  Say the sum / the count.

Let the round be 0.
Try:
  Add 1 to the round.
  Share 6 by 0.
If that fails because of a division by zero:
  Say "{the problem} The round is {the round}."
Either way:
  Say "after".
Try:
  Try:
    Fail because "inner".
  If that fails:
    Fail because "outer after {the problem}".
If that fails:
  Say "{the problem} {whether the problem is a failure}".
Share 6 by 0.
'''

NUMBERS = '''Let the big be 1.
Repeat 30 times:
  Multiply the big by 1,000,003.
Say the big.
Say (the big / 7) rounded to the nearest 1,000.
Say (1 / 3) + (1 / 6).
Say (-7 / 2) rounded down.
Say the remainder of -7 divided by 2.
Say $1,234.505.
Say 12.5%.
Say 354,224,848,179,261,915,075.
'''

LISTS = '''Let nums be a list of 3, 1 and 2.
Add 5 to nums.
Say nums joined with ", ".
Say "{the total of nums} {the average of nums or else 0} {the last of nums or else 0} {the largest of nums or else 0}".
For each num in nums:
  If the num is 1:
    Skip this num.
  If the num is 5:
    Stop repeating.
  Say the num.
'''

GROWING = '''Let the scores be a list of 1, 2 and 3.
For each score in the scores:
  Add the score to the scores.
Let the kept row be the scores.
Add 9 to the scores.
Say the number of items in the kept row.
Say the number of items in the scores.
Let the marks be a list of 0.
Repeat 4 times:
  Add 1 to the marks.
Say the number of items in the marks.
Try:
  Add 1 to the marks.
  Say 1 / (the number of items in the marks - 5).
  Say 1 / 0.
If that fails:
  Say the number of items in the marks.
'''

CLEANUP = '''Let the count be 0.
Before leaving:
  Say the count.
  Fail because "cleanup failed".
Add 1 to the count.
Fail because "primary failed".
'''

DEEP = '''To dive a n (number):
  Dive the n + 1.

Try:
  Dive 1.
If that fails:
  Say "recovered".
'''


def have_compiler():
    try:
        _find_compiler(None)
    except NativeBuildError:
        return False
    return True


class RefusalTests(unittest.TestCase):
    def test_a_program_that_asks_a_model_is_refused(self):
        program = compile_source('Ask the model "Hello?" and let the greeting (text) be the reply.\nSay the greeting.\n')
        with self.assertRaisesRegex(UnsupportedSemanticsError, "doesn't support"):
            emit_c_program(program)


@unittest.skipUnless(have_compiler(), "no C compiler")
class WholeProgramTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def assert_same(self, source=None, path=None):
        if path is None:
            path = self.folder / "program.english"
            path.write_text(source, encoding="utf-8")
        output = self.folder / "program"
        build_c_program(compile_file(path), output, source_name=str(path), optimize="O1")
        built = self.run_program([str(output)])
        told = self.run_program([sys.executable, "-m", "englishscript", str(path)])
        self.assertEqual((told.stdout, told.stderr, told.returncode), (built.stdout, built.stderr, built.returncode))
        return built

    def run_program(self, command):
        return subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              stdin=subprocess.DEVNULL, timeout=60)

    def test_things_rules_adjectives_and_groups(self):
        self.assertIn("That would break a rule", self.assert_same(THINGS).stderr)

    def test_problems_keep_their_text_and_undo_changes(self):
        built = self.assert_same(PROBLEMS)
        self.assertIn("The round is 0.", built.stdout)
        self.assertIn("(while doing", built.stderr)

    def test_exact_numbers_of_any_size(self):
        self.assertEqual(0, self.assert_same(NUMBERS).returncode)

    def test_lists_maps_and_loops(self):
        self.assertEqual("3, 1, 2, 5\n11 2.75 5 5\n3\n2\n", self.assert_same(LISTS).stdout)

    def test_a_growing_list_leaves_its_copies_alone(self):
        self.assertEqual("6\n7\n5\n1\n5\n", self.assert_same(GROWING).stdout)

    def test_strands_that_say_something_are_refused(self):
        program = compile_source(THINGS + "\nFor each knight at the same time:\n  Say the knight.\n")
        with self.assertRaisesRegex(UnsupportedSemanticsError, "at the same time"):
            emit_c_program(program)

    def test_cleanup_sees_the_changes_and_never_hides_the_problem(self):
        built = self.assert_same(CLEANUP)
        self.assertEqual("1\n", built.stdout)
        self.assertIn("primary failed", built.stderr)

    def test_a_verb_that_never_finishes_is_stopped(self):
        self.assertIn("keeps calling itself", self.assert_same(DEEP).stderr)

    def test_examples_from_the_repository(self):
        for name in ("dragons", "life", "hanoi", "primes", "invoices", "roots"):
            with self.subTest(name):
                self.assertEqual(0, self.assert_same(path=ROOT / "examples" / f"{name}.english").returncode)

    def test_a_problem_in_a_chapter_names_the_chapter(self):
        (self.folder / "tools").mkdir()
        (self.folder / "tools" / "sums.english").write_text(
            "This chapter shares only halve.\n\nTo halve a sum (number):\n  Say 1 / the sum.\n", encoding="utf-8")
        built = self.assert_same("Use the sums chapter of the tools book.\n\nHalve 0.\n")
        self.assertIn("The sums chapter is used at", built.stderr)

    def test_the_command_line_builds_a_program_with_things(self):
        path = self.folder / "program.english"
        path.write_text(THINGS, encoding="utf-8")
        made = self.run_program([sys.executable, "-m", "englishscript", "native", str(path), "-o", str(self.folder / "out")])
        self.assertEqual(0, made.returncode, made.stderr)
        self.assertIn("1, 1, $120", self.run_program([str(self.folder / "out")]).stdout)


if __name__ == "__main__":
    unittest.main()
