import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from englishscript.__main__ import main
from englishscript.compiler import compile_source


HEAD = "To work out the fee (money) for an order (money):\n"
BOUNDS = "  By the end, the answer is at least $0 and the answer is at most $5.\n  The answer is $0.\n"
CASES = '''
For example, the fee for $20 is $5.
For example, the fee for $50 is $3.
For example, the fee for $100 is $0.
For example, the fee for $75 is not $4.
'''
NEVER_MORE = "For example, for every n from 0 to 99, the fee for (n * $1 + $1) is at most the fee for (n * $1).\n"

STEPS = '''  By steps:
    If the order is less than $50:
      The answer is $5.
    If the order is less than $100:
      The answer is $3.
    The answer is $0.
'''
LINES = '''  By straight lines:
    If the order is at most $20:
      The answer is $5.
    If the order is at most $50:
      The answer is $5 - (the order - $20) / $30 * $2.
    The answer is $3 - (the order - $50) / $50 * $3.
'''


def supplied(*ways, cases=CASES):
    return ("It is undecided how to work out the fee (money) for an order (money):\n" + "".join(ways) +
            'Until decided, if they disagree:\n  Say "A person must decide the fee.".\n' + cases)


def way(name, *body):
    return f"  By {name}:\n" + "".join(f"    {line}\n" for line in body)


class DiscoverCase(unittest.TestCase):
    def run_on(self, source, *options):
        saved = os.getcwd()
        with tempfile.TemporaryDirectory() as folder:
            os.chdir(folder)
            try:
                with open("tariff.english", "w", encoding="utf-8") as handle:
                    handle.write(source)
                out, err = io.StringIO(), io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    status = main(["discover", "tariff.english", *options])
                with open("tariff.english", encoding="utf-8") as handle:
                    self.assertEqual(handle.read(), source)
                self.assertEqual(os.listdir("."), ["tariff.english"])
            finally:
                os.chdir(saved)
        return status, out.getvalue(), err.getvalue()

    def report(self, source, *options):
        status, out, err = self.run_on(source, "--json", *options)
        self.assertEqual(err, "")
        return status, json.loads(out)


def answers(report):
    return {one["answer"]: one["ways"] for one in report["question"]["answers"]}


class DisagreementTests(DiscoverCase):
    def test_steps_and_straight_lines_are_told_apart_at_75_dollars(self):
        status, report = self.report(supplied(STEPS, LINES))
        self.assertEqual((status, report["status"], report["question"]["amount"]), (4, "several", "$75"))
        self.assertEqual(answers(report), {"$3": ["steps"], "$1.50": ["straight lines"]})

    def test_the_search_needs_no_candidates_from_the_author(self):
        status, report = self.report(HEAD + BOUNDS + CASES + NEVER_MORE)
        self.assertEqual((status, report["question"]["amount"]), (4, "$75"))
        self.assertEqual(answers(report), {"$3": ["lower steps", "nearest steps"], "$0": ["upper steps"],
                                           "$1.50": ["straight lines"]})
        self.assertIn('By the end', HEAD + BOUNDS)
        self.assertEqual(report["draft_checked"], {"examples": 5, "held": 5})


class DocumentedTests(DiscoverCase):
    def test_the_file_in_the_reference_asks_the_question_the_reference_shows(self):
        guide = Path(__file__).parent.parent.joinpath("docs", "SYNTAX.md").read_text(encoding="utf-8")
        section = guide.split("#### Finding the ways from examples")[1]
        source, shown = [block.split("```")[0] for block in section.split("```text\n")[1:3]]
        status, out, _ = self.run_on(source)
        self.assertEqual(status, 4)
        self.assertIn(shown, out)


class ConstraintTests(DiscoverCase):
    def test_the_excluded_answer_and_a_rise_elsewhere_are_both_refused(self):
        four = way("four", "If the order is $75:", "  The answer is $4.", "If the order is less than $50:",
                   "  The answer is $5.", "If the order is less than $100:", "  The answer is $3.",
                   "The answer is $0.")
        rising = way("rising", "If the order is $60:", "  The answer is $5.", "If the order is less than $50:",
                     "  The answer is $5.", "If the order is less than $100:", "  The answer is $3.",
                     "The answer is $0.")
        _, report = self.report(supplied(STEPS, four, rising, cases=CASES + NEVER_MORE))
        found = {entry["way"]: [item["sentence"] for item in entry["failed"]] for entry in report["candidates"]}
        self.assertEqual(found["steps"], [])
        self.assertIn("For example, the fee for $75 is not $4.", found["four"])
        self.assertEqual(found["rising"], [NEVER_MORE.strip()])
        lines = supplied(STEPS, four, rising, cases=CASES + NEVER_MORE).splitlines()
        for entry in report["candidates"]:
            for item in entry["failed"]:
                self.assertEqual(lines[item["line"] - 1], item["sentence"])

    def test_an_answer_past_its_promise_is_refused(self):
        source = HEAD + BOUNDS.replace("$5", "$4") + CASES
        status, report = self.report(source)
        self.assertEqual((status, report["status"]), (1, "none"))
        self.assertIn("By the end", report["candidates"][0]["problem"] + " By the end")


class AnswerTests(DiscoverCase):
    def test_a_draft_left_open_keeps_what_every_way_promises(self):
        source = HEAD + BOUNDS.replace("  The answer", "  This value never fails.\n  The answer") + CASES
        status, out, _ = self.run_on(source)
        self.assertEqual(status, 4)
        self.assertIn('it leaves out "This value never fails."', out)
        _, report = self.report(source)
        self.assertEqual(report["left_out"], ["This value never fails."])
        self.assertIn("  By the end, the answer is at least $0", report["draft"])
        compile_source(report["draft"])

    def test_supplied_ways_are_held_to_the_promises_above_them(self):
        promise = "  By the end, the answer is at most $3.\n"
        _, report = self.report(supplied(promise, STEPS, LINES))
        self.assertEqual([entry["fits"] for entry in report["candidates"]], [False, False])
        self.assertIn("This doesn't hold by the end", report["candidates"][0]["problem"])

    def test_a_supplied_way_that_breaks_a_called_condition_does_not_fit(self):
        dear = ("To work out the dear fee (money) for an order (money):\n"
                "  This value works only when the order is at least $100.\n  The answer is $0.\n\n")
        _, report = self.report(dear + supplied(STEPS, way("dear", "The answer is the dear fee for the order.")))
        self.assertEqual([entry["fits"] for entry in report["candidates"]], [True, False])
        self.assertIn("at least $100", report["candidates"][1]["problem"])

    def test_an_answer_removes_the_others_and_leaves_one_draft_that_runs(self):
        source = HEAD + BOUNDS + CASES + NEVER_MORE
        _, asked = self.report(source)
        sentence = next(one["sentence"] for one in asked["question"]["answers"] if one["answer"] == "$1.50")
        status, report = self.report(source + 'Example "reviewed answers":\n  ' + sentence + "\n")
        self.assertEqual((status, report["status"], report["question"]), (0, "one", None))
        self.assertEqual([entry["way"] for entry in report["candidates"] if entry["fits"]], ["straight lines"])
        self.assertEqual(report["draft_checked"], {"examples": 6, "held": 6})
        self.assertIn("  By the end, the answer is at least $0", report["draft"])
        said = []
        compile_source(report["draft"] + "Say the fee for $33.\n").run(out=said.append)
        self.assertEqual(said, ["$4.13"])

    def test_an_answer_that_does_not_come_out_even_is_asked_and_accepted_rounded(self):
        for kind, one, two in (("number", "1", "2"), ("money", "$1", "$2")):
            with self.subTest(kind):
                source = (f"To work out the score ({kind}) of a sale (money):\n  The answer is {one}.\n\n"
                          f"For example, the score of $10 is {one}.\nFor example, the score of $13 is {two}.\n")
                _, asked = self.report(source)
                third = next(found for found in asked["question"]["answers"] if found["ways"] == ["straight lines"])
                self.assertIn("rounded to the nearest", third["sentence"])
                _, report = self.report(source + 'Example "reviewed answers":\n  ' + third["sentence"] + "\n")
                self.assertEqual((report["status"], [entry["way"] for entry in report["candidates"] if entry["fits"]]),
                                 ("one", ["straight lines"]))

    def test_an_answer_that_contradicts_an_example_is_named(self):
        source = HEAD + BOUNDS + CASES + 'Example "reviewed answers":\n  For example, the fee for $20 is $4.\n'
        _, report = self.report(source)
        lines = source.splitlines()
        self.assertEqual([[lines[number - 1].strip() for number in pair] for pair in report["conflicts"]],
                         [["For example, the fee for $20 is $5.", "For example, the fee for $20 is $4."]])

    def test_leaving_it_open_keeps_both_readings_in_the_draft(self):
        _, report = self.report(supplied(STEPS, LINES))
        said = []
        compile_source(report["draft"] + "Say the fee for $20.\nSay the fee for $75.\n").run(out=said.append)
        self.assertEqual(said, ["$5", "A person must decide the fee."])
        _, again = self.report(report["draft"])
        self.assertEqual(again["question"], report["question"])
        decided = report["draft"] + f'It is decided that {report["decides"]} is worked out by steps.\n'
        said = []
        compile_source(decided + "Say the fee for $75.\n").run(out=said.append)
        self.assertEqual(said, ["$3"])

    def test_questions_carries_the_disagreement_to_the_author(self):
        _, report = self.report(supplied(STEPS, LINES))
        used = report["draft"] + ('\nTo charge an order (money):\n  If the fee for the order is more than $2:\n'
                                  '    Say "dear".\n')
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "draft.english")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(used)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                main([path, "--questions"])
        self.assertIn('Suppose "charge" is used', out.getvalue())

    def test_two_formulas_with_the_same_answers_raise_no_question(self):
        other = LINES.replace("straight lines", "slopes").replace("/ $30 * $2", "/ $15 * $1")
        status, report = self.report(supplied(LINES, other))
        self.assertEqual((status, report["status"], report["question"]), (0, "one", None))


class HonestyTests(DiscoverCase):
    def test_contradicting_examples_name_their_lines(self):
        source = HEAD + BOUNDS + CASES + "For example, the fee for $20 is $4.\nFor example, the fee for $50 is not $3.\n"
        status, report = self.report(source)
        lines = source.splitlines()
        found = [[lines[number - 1] for number in pair] for pair in report["conflicts"]]
        self.assertEqual((status, report["status"], report["candidates"]), (1, "inconsistent", []))
        self.assertEqual(found, [
            ["For example, the fee for $20 is $5.", "For example, the fee for $20 is $4."],
            ["For example, the fee for $50 is $3.", "For example, the fee for $50 is not $3."]])

    def test_when_nothing_fits_the_rows_that_clash_are_named_without_saying_it_is_impossible(self):
        source = (HEAD + "  The answer is $0.\n\nFor example, the fee for $20 is $1.\n"
                  "For example, the fee for $50 is $3.\n" + NEVER_MORE)
        status, out, _ = self.run_on(source)
        self.assertEqual(status, 1)
        self.assertIn("None of the 4 searched fits. Another calculation might.", out)
        self.assertIn("None of them satisfies line 6.", out)

    def test_a_limit_never_claims_there_is_only_one_answer(self):
        status, report = self.report(supplied(STEPS, LINES), "--limit", "1")
        self.assertEqual((status, report["status"], report["not_considered"]),
                         (3, "unfinished", ["straight lines"]))
        _, out, _ = self.run_on(supplied(STEPS, LINES), "--limit", "1")
        self.assertIn("nothing says there is only one answer", out)

    def test_the_same_file_gives_the_same_report(self):
        source = HEAD + BOUNDS + CASES
        self.assertEqual(self.run_on(source), self.run_on(source))


class RefusalTests(DiscoverCase):
    def refused(self, source, because, *options):
        status, out, err = self.run_on(source, *options)
        self.assertEqual((status, out), (1, ""))
        self.assertIn(because, err)

    def test_what_it_cannot_search_is_refused(self):
        self.refused(HEAD + BOUNDS, "No worked-out value here has")
        self.refused(HEAD + BOUNDS + CASES, "no worked-out value called", "--value", "toll")
        self.refused(HEAD + BOUNDS + "For example, the fee for $20 is not $4.\n", "nothing to start from")
        self.refused(HEAD + BOUNDS + CASES, "amounts to check", "--up-to", "100000")

    def test_a_range_is_taken_from_the_value(self):
        source = HEAD + "  This value works only when the order is at least $20 and the order is at most $100.\n" + BOUNDS
        _, report = self.report(source + CASES)
        self.assertEqual(report["amounts"], {"count": 81, "from": "$20", "to": "$100"})


if __name__ == "__main__":
    unittest.main()
