"""What an option of "Look ahead" imagines stays inside it, unless the choice or the score rests on it."""

import unittest

from englishscript import EnglishError, compile_source


WORLD = '''EnglishScript 1.41.
A tray has an amount (number).
A tray can be full.
There is a tray called Tin whose amount is 0.
There is a tray called Pan whose amount is 0.
To fill with a n (number):
  Set Tin's amount to the n.
Imagine rumour (number):
  The answer is 3.
Look 1 step ahead, giving the act (text, if any) and the score (number, if any):
  Option "wait" does nothing.
  Option "go":
    Imagine guess (number):
      The answer is 3.
    Let near be guess + 1.
{}
Set Pan's amount to (the score or else 0).
Say Pan's amount.
'''
ROWS = "\n  Score by Tin's amount.\n  Search at most 10 states."


def indented(steps):
    return "\n".join("    " + line for line in steps.split("\n"))


class LookAheadImaginedTests(unittest.TestCase):
    def test_a_score_that_does_not_rest_on_it_is_real(self):
        for steps, score in (("Set Tin's amount to 3.", "3"),
                             ("Adapt near to reality using (the smaller of near and 5) and let real be the result.\n"
                              "Set Tin's amount to real.", "4")):
            with self.subTest(steps):
                said = []
                compile_source(WORLD.format(indented(steps) + ROWS)).run(out=said.append)
                self.assertEqual(said, [score])

    def test_a_score_or_a_choice_that_rests_on_it_is_imagined(self):
        plain = indented("Set Tin's amount to 3.")
        programs = [indented(steps) + ROWS for steps in (
            "Set Tin's amount to near.", "Set Tin's amount to rumour.", "Fill with near.",
            "Let job be the verb fill.\nPerform job with near.", "If near is 4:\n  Set Tin's amount to 3.",
            'If near is 4:\n  Fail because "no".', "Let share be 1 / (guess - 3).\nSet Tin's amount to 3.",
            "Let held be 0.\nSet held to near.\nSet Tin's amount to held.", "If near is 4:\n  Now Tin is full.")]
        programs += [plain + "\n  Stay safe when Tin's amount is less than rumour." + ROWS,
                     plain + "\n  Stop when rumour is 3." + ROWS, plain + ROWS.replace("amount.", "amount + rumour.")]
        for rest in programs:
            with self.subTest(rest), self.assertRaisesRegex(EnglishError, "Adapt it to reality first"):
                compile_source(WORLD.format(rest))

    def test_where_only_something_else_could_have_failed(self):
        steps = ("Adapt near to reality using (the smaller of near and 5) and let real be the result.\n"
                 "Set Tin's amount to real.")
        world = WORLD.format(indented(steps) + ROWS)
        at = world.index("Look 1 step")
        caught = 'Try:\n  Fail because "on purpose".\nIf that fails:\n'
        said = []
        compile_source(world[:at] + caught + "".join("  " + line + "\n" for line in world[at:].splitlines())).run(out=said.append)
        self.assertEqual(said, ["4"])

    def test_an_imagined_answer(self):
        world = WORLD.format(indented("Set Tin's amount to the wild guess for 1.") + ROWS)
        at = world.index("Look 1 step")
        guess = ("To work out the wild guess (number) for a n (number):\n  Imagine idea (number):\n    The answer is 3.\n"
                 "  The answer is idea.\n")
        with self.assertRaisesRegex(EnglishError, "Adapt it to reality first"):
            compile_source(world[:at] + guess + world[at:])


if __name__ == "__main__":
    unittest.main()
