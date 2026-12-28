import unittest

from englishscript import EnglishError, compile_source

THINGS = """A crate has a weight (number) and a mass (number).
There is a crate called Amber whose weight is 1 and whose mass is 2.
A box has a size (number) and a bulk (number).
There is a box called Tin whose size is 9 and whose bulk is 9.
"""
NEVER = "A crate's weight may never depend on the box's size.\n"
READ = "Set Amber's weight to (the problem as a number or else 1)."


class TheProblem(unittest.TestCase):
    """What a failure's text was made from is known of "the problem"."""

    def refused(self, source, says):
        with self.assertRaisesRegex(EnglishError, says):
            compile_source(source)

    def runs(self, source, *expected):
        out = []
        compile_source(source).run(out.append)
        self.assertEqual(out, list(expected))

    def test_its_text_is_followed(self):
        for shape in ('Try:\n  Fail because "{{{0}}}".\nIf that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails:\n    Fail again.\n'
                      'If that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails because of a timeout:\n    Say "late".\n'
                      'If that fails:\n  {1}\n',
                      'Try:\n  Try:\n    Fail because "{{{0}}}".\n  If that fails:\n    Fail because the problem.\n'
                      'If that fails:\n  {1}\n'):
            with self.subTest(shape):
                self.refused(THINGS + NEVER + shape.format("Tin's size", READ), "may never depend on")
                self.runs(THINGS + NEVER + shape.format("Tin's bulk", READ) + "Say Amber's weight.\n", "9")

    def test_an_unrelated_failure_inside_is_not_the_problem(self):
        self.runs(THINGS + NEVER + 'Try:\n  Try:\n    Fail because "{Tin\'s size}".\n  If that fails:\n    Say "x".\n'
                  '  Fail because "7".\nIf that fails:\n  ' + READ + "\nSay Amber's weight.\n", "x", "7")

    def test_a_report_in_it_is_no_evidence(self):
        crate = ("A crate has a verified heft (verified evidence of text, if any).\nThere is a crate called Amber.\n"
                 'Ask "Size?" and let the claim (self-reported evidence of text) be the reply.\n')
        self.refused(crate + 'Try:\n  Fail because "{the claim}".\nIf that fails:\n'
                     "  Establish Amber's verified heft using the problem.\n", "self-reported evidence")

    def test_a_list_of_reports_can_be_made(self):
        out = []
        compile_source('Ask "Size?" and let the claim (self-reported evidence of number) be the reply.\n'
                       "Let the bag be a list of the claim.\nSay the number of items in the bag.\n"
                       ).run(out.append, ask=lambda question: "9")
        self.assertEqual(out, ["1"])


if __name__ == "__main__":
    unittest.main()
