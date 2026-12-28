import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import _check_tests
from englishscript.__main__ import main

PROMISE = "  By the end, the answer is at most $13.\n"
BUDGET = f'''To budget a surplus (USD), giving (USD):
{PROMISE}  If the surplus is less than $0:
    The answer is $0.
  If the surplus is more than $13:
    The answer is $13.
  The answer is the surplus.
Example "small":
  Budget $5 and let the outcome be the result.
  For example, the outcome is $5.
Example "negative":
  Budget -$5 and let the outcome be the result.
  For example, the outcome is $0.
'''
BOUNDARY = '''Example "large":
  Budget $14 and let the outcome be the result.
  For example, the outcome is $13.
'''
DESK = '''A handoff is one of none or waiting.
Let the desk (handoff) be none.
Let the total be $0.
To refund an amount (USD):
  Add the amount to the total.
  If the amount is more than $9 and the total is more than $1:
    Set the desk to waiting.
To close:
  Set the total to $0.
Example "refund":
  Refund $30.
  For example, the total is $30.
'''


def trial(report, kind, line, after=None):
    return next(one for one in report["trials"]
                if one["kind"] == kind and one["line"] == line and after in (None, one["after"]))


RANKS = '''This chapter shares only knight and promote.
A knight has a purse (USD) and a rank (number).
A knight is keen when its rank is at least 3.
To promote a knight:
  Add 1 to the knight's rank.
'''
KEEP = '''Use the ranks chapter.
A knight is broke when its purse is at most $0.
A knight's rank is never more than 5.
There is a knight called Tom whose purse is $4 and whose rank is 1.
Let the alarms be 0.
Whenever a knight becomes broke:
  If the alarms is less than 5:
    Add 1 to the alarms.
'''
KEEP_TESTS = '''Example "promotion":
  Promote Tom.
  For example, Tom's rank is 2.
Example "alarm":
  Set Tom's purse to $0.
  For example, the alarms is 1.
'''


class CheckEveryPart(unittest.TestCase):
    def check(self, source, ranks=RANKS, **more):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "ranks.english")
            path.write_text(ranks, encoding="utf-8")
            report = _check_tests.check(source, folder=folder, most=100, **more)
            self.assertEqual(path.read_text(encoding="utf-8"), ranks)
            self.assertEqual([one.name for one in Path(folder).iterdir()], ["ranks.english"])
        return report

    def test_a_chapter_is_changed_in_memory_and_its_file_is_named(self):
        found = trial(self.check(KEEP + KEEP_TESTS), "amount", 5)
        self.assertEqual((found["file"], found["part"], found["owner"], found["outcome"]),
                         ("ranks.english", "verb", "promote", "caught by an example"))
        lines = _check_tests.format_report(self.check(KEEP + KEEP_TESTS, only=found["id"]))
        self.assertIn("ranks.english line 5  2 instead of 1", lines)

    def test_a_named_program_is_not_also_taken_for_one_of_its_chapters(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "ranks.english").write_text(RANKS, encoding="utf-8")
            path = Path(folder, "keep.english")
            path.write_text(KEEP + KEEP_TESTS, encoding="utf-8")
            named = _check_tests.check(KEEP + KEEP_TESTS, folder=folder, name=str(path), most=1)
        self.assertEqual(named["possible"], self.check(KEEP + KEEP_TESTS)["possible"])
        self.assertEqual({one["file"] for one in named["trials"]} - {None, "ranks.english"}, set())

    def test_a_change_to_a_chapter_makes_an_old_id_stale(self):
        found = trial(self.check(KEEP + KEEP_TESTS), "amount", 5)
        with self.assertRaisesRegex(_check_tests.NoBaseline, "has changed"):
            self.check(KEEP + KEEP_TESTS, RANKS.replace("at least 3", "at least 4"), only=found["id"])

    def test_a_reaction_is_changed(self):
        with_tests, without = self.check(KEEP + KEEP_TESTS), self.check(KEEP)
        for kind, line in (("omission", 8), ("amount", 8)):
            self.assertEqual(trial(with_tests, kind, line)["part"], "reaction")
            self.assertEqual(trial(with_tests, kind, line)["outcome"], "caught by an example")
            self.assertEqual(trial(without, kind, line)["outcome"], "unreached")

    def test_an_adjective_is_changed(self):
        report = self.check(KEEP + KEEP_TESTS)
        boundary = trial(report, "boundary", 2)
        self.assertEqual((boundary["after"], boundary["part"], boundary["outcome"]),
                         ("less than", "adjective", "caught by an example"))
        kept = next(one for one in report["trials"] if one["file"] and one["part"] == "adjective")
        self.assertEqual(kept["outcome"], "survived")

    def test_a_rule_is_changed_or_left_out(self):
        found = {one["kind"]: one["outcome"] for one in self.check(KEEP + KEEP_TESTS)["trials"] if one["part"] == "rule"}
        self.assertEqual(found, {"boundary": "survived", "direction": "caught by a rule", "amount": "survived",
                                 "omission": "survived"})
        caught = KEEP + KEEP_TESTS + '''Example "too high":
  Set Tom's rank to 5.
  Let the attempt be "went through".
  Try:
    Promote Tom.
  If that fails:
    Set the attempt to "refused".
  For example, the attempt is "refused".
'''
        found = {one["kind"]: one["outcome"] for one in self.check(caught)["trials"] if one["part"] == "rule"}
        self.assertEqual(found["omission"], "caught by an example")


STRUCTURED = '''Use structured English.
Let the stock be 5.
To sell a count (number):
  This verb works only when the count is at least 1.
  On return:
    Expect the stock to be at most 5.
  If the count is at least 3:
    Subtract 1 from the stock.
  Subtract the count from the stock.

Example "one":
  Sell 1.
  Expect the stock to be 4.
'''


class CheckStructuredEnglish(unittest.TestCase):
    def test_edits_and_catches_name_the_lines_of_the_file(self):
        report = _check_tests.check(STRUCTURED, most=100)
        self.assertEqual({one["line"] for one in report["trials"]}, {7, 8, 9})
        self.assertEqual(trial(report, "boundary", 7)["outcome"], "survived")
        self.assertEqual(trial(report, "omission", 8)["outcome"], "unreached")
        caught = trial(report, "omission", 9)
        self.assertEqual((caught["outcome"], caught["by"]["line"]), ("caught by an example", 13))


class CheckTests(unittest.TestCase):
    def test_a_promise_catches_a_wrong_maximum_and_both_lines_are_named(self):
        found = trial(_check_tests.check(BUDGET), "amount", 6)
        self.assertEqual((found["before"], found["after"], found["outcome"]), ("$13", "$14", "caught by a promise"))
        self.assertEqual((found["line"], found["by"]["line"]), (6, 2))

    def test_without_the_promise_it_survives_until_a_boundary_example_is_added(self):
        weak = BUDGET.replace(PROMISE, "")
        before, after = _check_tests.check(weak), _check_tests.check(weak + BOUNDARY)
        self.assertEqual([trial(before, "amount", line)["outcome"] for line in (4, 5)], ["survived", "unreached"])
        self.assertEqual(_check_tests.exit_status(before), 1)
        for line in (4, 5):
            caught = trial(after, "amount", line)
            self.assertEqual((caught["outcome"], caught["by"]["example"]), ("caught by an example", "large"))

    def test_a_proved_equivalent_edit_is_not_a_miss(self):
        report = _check_tests.check(BUDGET)
        self.assertEqual(trial(report, "boundary", 3)["outcome"], "same behavior")
        self.assertEqual(trial(report, "boundary", 5)["outcome"], "same behavior")

    def test_a_missed_step_and_an_unreached_one(self):
        report = _check_tests.check(DESK)
        self.assertEqual(trial(report, "omission", 5)["outcome"], "caught by an example")
        self.assertEqual(trial(report, "omission", 7)["outcome"], "survived")
        self.assertEqual(trial(report, "omission", 9)["outcome"], "unreached")
        self.assertEqual(trial(report, "condition", 6)["after"], "or")

    def test_an_ill_typed_edit_is_invalid(self):
        source = ("A score is a number between 0 and 10.\nTo rate a count (number), giving (score):\n  The answer is 10.\n"
                  "Example \"ten\":\n  Rate 1 and let the outcome be the result.\n  For example, the outcome is 10.\n")
        self.assertEqual(trial(_check_tests.check(source), "amount", 3)["outcome"], "invalid edit")

    def test_an_edit_that_never_ends_is_a_timeout_and_not_a_catch(self):
        source = ("Let the size be 3.\nTo shrink:\n  While the size is more than 0:\n    Subtract 1 from the size.\n"
                  "Example \"shrink\":\n  Shrink.\n  For example, the size is 0.\n")
        report = _check_tests.check(source)
        self.assertEqual(trial(report, "omission", 4)["outcome"], "timeout")
        self.assertNotEqual(_check_tests.exit_status(report), 0)

    def test_ids_repeat_and_belong_to_one_source(self):
        first, again = _check_tests.check(BUDGET, most=3, seed=4), _check_tests.check(BUDGET, most=3, seed=4)
        self.assertEqual(first, again)
        self.assertEqual((first["tried"], first["not_tried"]), (3, first["possible"] - 3))
        chosen = first["trials"][0]
        self.assertEqual(_check_tests.check(BUDGET, only=chosen["id"])["trials"], [chosen])
        with self.assertRaisesRegex(_check_tests.NoBaseline, "changed"):
            _check_tests.check(BUDGET + "\n", only=chosen["id"])

    def test_a_failing_program_is_no_baseline(self):
        for wrong in (BUDGET.replace("The answer is $13.", "The answer is $14."), BUDGET.replace("outcome is $5", "outcome is $6")):
            with self.subTest(wrong=wrong), self.assertRaises(_check_tests.NoBaseline):
                _check_tests.check(wrong)

    def test_checks_and_test_data_are_never_changed(self):
        lines = {one["line"] for one in _check_tests.check(BUDGET, most=100)["trials"]}
        self.assertEqual(lines, {3, 4, 5, 6})

    def test_a_program_that_reaches_outside_is_not_run(self):
        report = _check_tests.check(BUDGET.replace(PROMISE, "") + 'Write "x" to the file "out.txt".\n')
        self.assertFalse(report["examples_run"])
        self.assertEqual(trial(report, "amount", 5)["outcome"], "unknown")
        self.assertEqual(_check_tests.exit_status(report), 3)

    def test_the_command_leaves_every_file_as_it_was(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "budget.english")
            path.write_text(BUDGET, encoding="utf-8")
            Path(folder, "notes.json").write_text("[]", encoding="utf-8")
            before = {one.name: (one.read_bytes(), one.stat().st_mtime_ns) for one in Path(folder).iterdir()}
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main(["check-tests", str(path), "--limit", "50", "--json"])
            report = json.loads(out.getvalue())
            self.assertEqual(code, _check_tests.exit_status(report))
            self.assertEqual(sum(report["counts"].values()), report["tried"])
            self.assertEqual(before, {one.name: (one.read_bytes(), one.stat().st_mtime_ns) for one in Path(folder).iterdir()})


if __name__ == "__main__":
    unittest.main()
