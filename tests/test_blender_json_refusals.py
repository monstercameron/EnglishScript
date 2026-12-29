import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript.__main__ import main

SHAPE = ["line", "col", "width", "kind", "message", "hint", "sentence", "file", "category", "rule", "see", "fix"]


def run(*args):
    out, said = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(said), mock.patch("sys.stdin", io.StringIO()):
        try:
            status = main([str(arg) for arg in args])
        except SystemExit as stop:
            status = stop.code
    return status, out.getvalue(), said.getvalue()


class RefusalsAsData(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.good = self.write("good.english", "Say 1.\n")
        self.bad = self.write("bad.english", 'Say "a.\n')

    def write(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def refused(self, *args, status=1):
        code, out, said = run(*args, "--json")
        self.assertEqual(code, status, out + said)
        found = json.loads(out)
        self.assertEqual([list(each) for each in found], [SHAPE] * len(found))
        return found

    def test_a_check_with_nothing_wrong_answers_an_empty_list(self):
        for option in ("--check", "--lint", "--prove"):
            with self.subTest(option):
                self.assertEqual(run(self.good, option, "--json")[:2], (0, "[]\n"))

    def test_every_way_of_reading_a_broken_program_answers_as_lint_does(self):
        linted = self.refused(self.bad, "--lint")[0]
        for args in ((self.bad,), (self.bad, "--check"), (self.bad, "--prove"), (self.bad, "--describe"),
                     (self.bad, "--outline"), (self.bad, "--questions"), ("record-run", self.bad, self.folder / "r.json"),
                     ("native", self.bad, "-o", self.folder / "program")):
            with self.subTest(args):
                self.assertEqual(self.refused(*args), [linted])
        self.assertEqual((linted["line"], linted["col"], linted["fix"]["text"]), (1, 4, 'Say "a."'))

    def test_a_file_or_an_option_that_is_wrong_is_data_too(self):
        missing = self.refused(self.folder / "none.english", "--check")[0]
        self.assertEqual((missing["category"], missing["line"]), ("refusal", None))
        self.assertIn("I couldn't open", missing["message"])
        option = self.refused(self.good, "--explain", status=2)[0]
        self.assertEqual(option["category"], "usage")
        self.assertIn("--json goes with", option["message"])
        self.assertEqual(self.refused(self.good, "--bogus", status=2)[0]["message"], "unrecognized arguments: --bogus")

    def test_a_problem_while_running_leaves_what_was_said_alone(self):
        program = self.write("boom.english", 'Say "Hi".\nLet x be 0.\nSay 1 divided by x.\n')
        code, out, said = run(program, "--json")
        self.assertEqual((code, out), (1, "Hi\n"))
        found = json.loads(said)[0]
        self.assertEqual((found["line"], found["category"], found["sentence"]), (3, "running", "Say 1 divided by x."))

    def test_a_promise_that_fails_is_a_problem_at_its_line(self):
        program = self.write("split.english", "To split a total (number) by a divisor (number), giving (number):\n"
                                              "  This verb never fails.\n  The answer is the total / the divisor.\n")
        found = self.refused(program, "--prove")
        self.assertEqual([(each["line"], each["kind"], each["category"]) for each in found], [(2, "error", "proof")])

    def test_a_partial_check_that_is_refused_carries_the_same_problems(self):
        code, out, _ = run(self.bad, "--check", "--partial", "--json")
        self.assertEqual((code, json.loads(out)["problems"]), (1, self.refused(self.bad, "--check")))


if __name__ == "__main__":
    unittest.main()
