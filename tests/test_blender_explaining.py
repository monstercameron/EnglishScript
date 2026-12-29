import contextlib
import io
from pathlib import Path
import tempfile
import unittest

from englishscript import prover
from englishscript.__main__ import main
from englishscript._walk import EXPRESSIONS, walk, walk_statements


SET_BUILDER = """EnglishScript 1.25.
Let tags be a set of 1, 2 and 3.
Let big be {n ∈ tags | n > 1}.
Say the number of items in big.
"""

WORKED_OUT_COMPARISON = """To work out the floor (number) of an amount (number):
  The answer is 1.
To work out the spread (number) of an amount (number):
  If the amount is at least the floor of the amount:
    The answer is the amount minus the floor of the amount.
  The answer is 0.
Say the spread of 4.
"""

RECURSIVE_CHOICES = """An expr is one of:
  literal with a value (number).
  sum with a left (expr) and a right (expr).
To work out the size (number) of an expression (expr):
  The answer is 1.
Say the size of (literal whose value is 2).
"""

DATES_AND_RECORDS = """A span is a record with an opening (date) and a closing (date).
To work out the length (number) of a span (span):
  The answer is the days from the span's opening to the span's closing.
Say the length of (a span whose opening is the date "2026-01-01" and whose closing is the date "2026-01-03").
"""

ATTRIBUTED_ACCOUNTS = """A witness has a title (text).
A case has a status (text).
There is a witness called Ann whose title is "Ann".
There is a case called Theft whose status is "open".
According to Ann, Theft's status is "closed".
Say Theft's status.
"""


class ExplanationToolTests(unittest.TestCase):
    def tool(self, source, *flags):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "program.english")
            path.write_text(source, encoding="utf-8")
            args = [str(path) if flag == "FILE" else flag for flag in flags]
            output, errors = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                status = main(args)
        self.assertEqual(status, 0, errors.getvalue() + output.getvalue())
        return output.getvalue()

    def test_diff_shares_a_value_private_to_a_chapter(self):
        chapter = ('This chapter shares only sparing.\nLet the spare (text, if any) be nothing.\n'
                   'To work out the sparing (yes or no):\n  The answer is whether the spare is not nothing.\n')
        with tempfile.TemporaryDirectory() as folder:
            for version, body in (("old", chapter), ("new", chapter.replace("is not nothing", "is nothing"))):
                Path(folder, version).mkdir()
                Path(folder, version, "keeping.english").write_text(body, encoding="utf-8")
                Path(folder, version, "main.english").write_text('Use the keeping chapter.\nSay "ok".\n', encoding="utf-8")
            for new, status, verdict in (("old", 0, "Conclusion: equivalent"), ("new", 1, "Changed: sparing")):
                output = io.StringIO()
                with contextlib.redirect_stdout(output):
                    got = main(["--diff", str(Path(folder, "old", "main.english")), str(Path(folder, new, "main.english"))])
                self.assertEqual(got, status, output.getvalue())
                self.assertIn(verdict, output.getvalue())

    def test_set_builder_is_read_by_every_tool(self):
        for flags in (("--describe", "FILE"), ("--certificate", "FILE"), ("--questions", "FILE"),
                      ("--why", "3", "FILE"), ("--what-if-removed", "3", "FILE"), ("--diff", "FILE", "FILE")):
            with self.subTest(flags=flags):
                self.tool(SET_BUILDER, *flags)

    def test_questions_about_values_worked_out_inside_a_condition(self):
        self.tool(WORKED_OUT_COMPARISON, "--questions", "FILE")

    def test_recursive_choices_are_described_and_compared(self):
        self.tool(RECURSIVE_CHOICES, "--describe", "FILE")
        self.tool(RECURSIVE_CHOICES, "--diff", "FILE", "FILE")

    def test_sampled_inputs_have_the_types_asked_for(self):
        self.tool(DATES_AND_RECORDS, "--diff", "FILE", "FILE")

    def test_attributed_accounts_are_described(self):
        self.tool(ATTRIBUTED_ACCOUNTS, "--describe", "FILE")


class VisitorTests(unittest.TestCase):
    def test_walk_reaches_nodes_inside_statements_it_does_not_name(self):
        number = prover.SConst(1, "number")
        inner = prover.SFail("failure", None, None)
        tree = prover.SConsider([(inner,)], number, None, (prover.SDetached((inner,), None),), True, None)
        seen = []
        walk((tree,), seen.append)
        self.assertEqual(seen.count(inner), 2)
        self.assertIn(number, seen)
        statements = []
        walk_statements((tree,), statements.append)
        self.assertNotIn(number, statements)
        self.assertIn(inner, statements)

    def test_a_kind_of_node_that_is_not_listed_counts_as_a_statement(self):
        self.assertNotIn(prover.SAssign, EXPRESSIONS)
        self.assertNotIn(prover.SCollUpdate, EXPRESSIONS)


if __name__ == "__main__":
    unittest.main()
