"""The names the compiler makes for a longer sentence are never shown: the author's words stand there."""
import contextlib
import io
import re
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source, lint
from englishscript.__main__ import main
from englishscript.compiler import prove_source
from englishscript.linter import names

GROUPS = '''A visit is a record with a place (text) and a cost (number).
To count a bucket (list of visits), giving (number):
  The answer is the number of items in the bucket.
Let logbook be an empty list of visits.
Let first visit be a visit whose place is "North" and whose cost is 3.
Add first visit to logbook.
For each group of logbook grouped by place:
'''
POSITIONS = "Let nums be a list of 5 and 6.\nFor each x in nums with their positions:\n"
PROGRAMS = {
    "good": GROUPS + "  Say the group's key.\n  Say the number of items in group's items.\n",
    "wrong type": GROUPS + "  Count group's items and let group's items be the result.\n",
    "taken": GROUPS + "  Let group's items be an empty list of visits.\n",
    "no property": GROUPS + "  Say group's items's weight.\n",
    "set": GROUPS + "  Set group's key to 5.\n",
    "proof": GROUPS + "  In every case, the number of items in group's items is at least 5.\n",
    "run": GROUPS + "  Say 1 divided by (the number of items in group's items - 1).\n",
    "position set": POSITIONS + "  Say x's value.\n  Set x's position to 4.\n",
    "position taken": POSITIONS + "  Let x's position be 5.\n",
}
FLAGS = [[], ["--check"], ["--lint"], ["--lint", "--json"], ["--prove"], ["--prove", "--json"],
         ["--prove", "--explain-proof", "8"], ["--prove", "--proof-profile"], ["--questions"],
         ["--explain"], ["--describe"], ["--outline"], ["--trace"], ["--challenge"], ["--test"], ["--why", "8"],
         ["--read-at", "8:5"], ["--scope-at", "8:5"], ["--continue-at", "8:5"], ["--strict-guarantees"]]
HIDDEN = re.compile(r"esgroup\w*|position (?:index|item)\b", re.IGNORECASE)


class HiddenNamesTests(unittest.TestCase):
    def test_no_command_shows_one(self):
        with tempfile.TemporaryDirectory() as folder:
            for name, source in PROGRAMS.items():
                path = Path(folder) / "program.english"
                path.write_text(source)
                for flags in FLAGS:
                    with self.subTest(program=name, flags=flags):
                        said = io.StringIO()
                        with contextlib.redirect_stdout(said), contextlib.redirect_stderr(said), \
                                contextlib.suppress(SystemExit):
                            main([str(path), *flags])
                        self.assertIsNone(HIDDEN.search(said.getvalue()), said.getvalue()[:400])

    def test_no_reader_shows_one(self):
        for read in (compile_source, prove_source):
            with self.subTest(read=read.__name__), self.assertRaises(EnglishError) as caught:
                read(PROGRAMS["no property"])
            self.assertEqual("Group's items is a list of visits, so it has no properties.", caught.exception.message)
            self.assertEqual(caught.exception.message, str(caught.exception))
        self.assertTrue([one for one in lint(PROGRAMS["taken"]) if "group's items" in one.message])
        self.assertFalse([one for one in names(PROGRAMS["good"])["names"] if HIDDEN.search(one["name"])])

    def test_a_problem_in_a_positions_loop_is_marked_on_its_own_line(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(PROGRAMS["position set"])
        self.assertIn("line 4", caught.exception.render())
        self.assertIn("X's position isn't something that can be changed", caught.exception.message)

    def test_a_group_loop_is_traced_as_it_is_written(self):
        traced = []
        compile_source(PROGRAMS["good"]).run(out=lambda said: None, trace=lambda *step: traced.append((step[2], step[3])))
        self.assertEqual([(8, "Say the group's key."), (9, "Say the number of items in group's items.")], traced[-2:])
        self.assertEqual({(7, "For each group of logbook grouped by place:")}, {step for step in traced if step[0] == 7})


if __name__ == "__main__":
    unittest.main()
