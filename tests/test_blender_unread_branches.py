import unittest

from englishscript.compiler import prove_source

DEN = """A dragon has a hoard (number) and a temper (number).
A dragon's temper is never more than 9.
There is a dragon called Smaug whose hoard is 20 and whose temper is 0.
Whenever a dragon's temper changes:
  Set the dragon's hoard to 7.
To poke a dragon:
  This verb never fails.
  Set the dragon's temper to 3.
"""
LENGTHS = ("A metre is a unit of length.\n" + DEN.replace("(number)", "(length)")
           .replace("more than 9.", "more than 9 metres.").replace("is 20 and", "is 20 metres and")
           .replace("temper is 0.", "temper is 0 metres.").replace("to 7.", "to 7 metres.")
           .replace("to 3.", "to 3 metres."))


def verdicts(source):
    return {result.status for result in prove_source(source)[0]}


class ABranchBehindAConditionThatCannotBeRead(unittest.TestCase):
    def test_what_it_would_break_is_not_called_broken_without_a_run_that_breaks_it(self):
        for never, body in (
                ("fails", '  If the dragon\'s hoard is at least {limit}:\n    Fail because "no".\n'),
                ("breaks a rule", "  If the dragon's hoard is at least {limit}:\n    Set the dragon's temper to {big}.\n")):
            with self.subTest(never, units="none"):
                self.assertEqual(verdicts(DEN + body.format(limit="8", big="20")), {"unknown"})
            with self.subTest(never, units="metres"):
                self.assertEqual(verdicts(LENGTHS + body.format(limit="8 metres", big="20 metres")), {"unknown"})

    def test_a_run_that_breaks_it_still_says_so(self):
        for body in ('  If the dragon\'s hoard is at least 6:\n    Fail because "no".\n',
                     "  If the dragon's hoard is at least 6:\n    Set the dragon's temper to 20.\n"):
            with self.subTest(body):
                self.assertIn("fails", verdicts(DEN + body))

    def test_a_failure_after_the_branch_is_still_proved(self):
        body = '  If the dragon\'s hoard is at least 6 metres:\n    Say "rich".\n  Fail because "always".\n'
        self.assertEqual(verdicts(LENGTHS + body), {"fails"})


if __name__ == "__main__":
    unittest.main()
