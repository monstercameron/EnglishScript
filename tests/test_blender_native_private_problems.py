"""A run that fails must not name private values, in the interpreter or in a native build."""

import shutil
import tempfile
import unittest
from pathlib import Path

from tests.test_native_program_text import compare_program

CLERKS = '''Use structured English.
A clerk has a tag (text) and a private pin (number).
A clerk's pin is never more than 5000.
There is a clerk called Ann whose tag is "t" and whose pin is 4321.
Let xs be a list of 1 and 2.
'''
FAILING = (
    "Repeat Ann's pin divided by 2 times:\n  Say \"x\".\n",
    "Say the square root of (0 minus Ann's pin).\n",
    "Set Ann's pin to 9999.\n",
)


@unittest.skipUnless(shutil.which("clang") or shutil.which("zig"), "needs a C compiler")
class NativePrivateProblems(unittest.TestCase):
    def outputs(self, source):
        with tempfile.TemporaryDirectory() as folder:
            interpreted, native = compare_program(source, Path(folder))
        self.assertEqual(native, interpreted)
        return interpreted

    def test_a_failure_hides_the_value(self):
        for sentence in FAILING:
            with self.subTest(sentence):
                _, problem, code = self.outputs(CLERKS + sentence)
                self.assertEqual(code, 1)
                self.assertNotRegex(problem.split("^\n\n")[-1].split("The rule")[0], r"4,?321|2,160|9,?999")

    def test_the_problem_a_program_catches_hides_it_too(self):
        for sentence in FAILING:
            with self.subTest(sentence):
                body = "".join(f"  {line}\n" for line in sentence.splitlines())
                said, _, code = self.outputs(f"{CLERKS}Try:\n{body}If that fails:\n  Say the problem.\n")
                self.assertEqual(code, 0)
                self.assertNotRegex(said, r"4,?321|2,160|9,?999")

    def test_what_the_program_words_itself_is_still_said(self):
        said, _, _ = self.outputs(CLERKS + 'Try:\n  Fail because "only 3 seats left".\n'
                                  "If that fails:\n  Say the problem.\n")
        self.assertEqual(said, "only 3 seats left\n")


if __name__ == "__main__":
    unittest.main()
