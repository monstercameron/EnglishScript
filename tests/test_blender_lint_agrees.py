import unittest

from englishscript import EnglishError, compile_source, lint
from englishscript.linter import tally

UNPROVABLE = """Let n be 0.
While n is less than 5:
  Add 1 to n.
  In every case, n is at least 1.
"""

PALE = """Use the page library.
A palette called Daybook has:
  Surface is "#FFFFFF".
  Accent is "#477A62".
  Accent Ink is "#FFFFFF".
  In dark mode:
    Surface is "#181C19".
    Accent is "#8EC5A4".
    Accent Ink is "#FFFFFF".
Use the palette Daybook.
Every look meets WCAG AA contrast.
A look called Theme Button has:
  Background is accent.
  Text color is accent ink.
"""

UNWRITTEN = """To work out the freight (money) for a weight (number):
  Implement this to satisfy its purpose.

The purpose of the freight is to quote a delivery charge.
"""

LOOPED = """Repeat 2 times:
  Let rx be a prescription token whose patient code is "P-1".
  If 1 is 1:
    Stop repeating.
"""

NO_MEANWHILE = """A return has a calendar count (number) and a working count (number).
It is undecided how to work out the age (number) of a return:
    By calendar days, use the return's calendar count.
    By working days, use the return's working count.
"""

EMPTY_REVISION = """An account has a private balance (money).
There is an account called Main whose balance is $150.
A revision called tier field for account:
"""

UNPERMITTED = """A catalog is a kind of thing.
A catalog lives on the server for a transfer plan.
The transfer plan for Main from the server to the warehouse is permitted.
There is a catalog called Main.
"""


def errors(source):
    return [problem for problem in lint(source) if problem.kind == "error"]


class TheLinterRefusesWhatTheCompilerRefuses(unittest.TestCase):
    def check(self, source, *lines):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        found = errors(source)
        self.assertEqual([problem.line for problem in found], list(lines))
        self.assertFalse(any(problem.message.startswith("The linter could not read") for problem in found))
        return caught.exception.message, [problem.message for problem in found]

    def test_a_promise_nobody_can_tell_about(self):
        refused, found = self.check(UNPROVABLE, 4)
        self.assertTrue(found[0].startswith("I can't tell"))
        self.assertEqual(tally(lint(UNPROVABLE)),
                         "1 promise I can't tell about (the program won't run until it can be proved).")

    def test_a_stated_contrast_requirement(self):
        refused, found = self.check(PALE, 11)
        self.assertEqual(refused, found[0])

    def test_a_missing_label_is_refused_only_once_labels_are_required(self):
        source = 'Use the page library.\nThere is a field called Customer Reference whose hint is "Optional".\n'
        self.check(source.replace("library.\n", "library.\nEvery field has a label.\n"), 3)
        compile_source(source)
        self.assertEqual(errors(source), [])

    def test_steps_not_written_yet(self):
        refused, found = self.check(UNWRITTEN, 2)
        self.assertEqual(refused, found[0])

    def test_refusals_inside_a_loop_are_all_reported(self):
        self.check(LOOPED, 2)

    def test_an_undecided_question_without_a_meanwhile(self):
        refused, found = self.check(NO_MEANWHILE, 2)
        self.assertEqual(refused, found[0])

    def test_a_revision_with_nothing_under_it(self):
        self.check(EMPTY_REVISION, 3)

    def test_a_transfer_nobody_permitted(self):
        refused, found = self.check(UNPERMITTED, 3)
        self.assertEqual(refused, found[0])


if __name__ == "__main__":
    unittest.main()
