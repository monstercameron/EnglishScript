import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main


KINDS = '''A policy is one of strict or generous.
An order is a record with an amount (USD) and a day (number).
A service case is a record with an id (text), an order (order), a refund due (USD) and a deadline (number, if any).
Let served be 0.
To work out the refund (USD) of an order (order) under a policy (policy):
  If the policy is strict and the order's day is more than 30:
    The answer is $0.
  The answer is the order's amount.
To serve:
  Add 1 to served.
'''
REFUNDS = KINDS + '''Example "Refunds" for each service case in the file "orders.json" and each policy:
  Serve.
  Expect served to be 1.
  Expect the refund of (the service case's order) under the policy to be at most the service case's refund due.
  Report the refund of (the service case's order) under the policy.
  If the service case's deadline is not nothing:
    Report whether the service case's order's day is at most the service case's deadline.
'''


def row(name, amount=10, day=3, due=None, deadline=None):
    found = {"id": name, "order": {"amount": amount, "day": day}, "refund due": amount if due is None else due}
    if deadline is not None:
        found["deadline"] = deadline
    return found


class Folder(unittest.TestCase):
    def setUp(self):
        kept = tempfile.TemporaryDirectory()
        self.addCleanup(kept.cleanup)
        self.folder = Path(kept.name).resolve()

    def rows(self, *rows, text=None):
        (self.folder / "orders.json").write_text(text if text is not None else json.dumps(list(rows)), encoding="utf-8")

    def report(self, source=REFUNDS, only=()):
        return compile_source(source, folder=self.folder).test_report(only=only)

    def cli(self, source, *args):
        path = self.folder / "desk.english"
        path.write_text(source, encoding="utf-8")
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main([str(path), "--test", *args])
        return code, out.getvalue(), err.getvalue()


class CaseTables(Folder):
    def test_three_orders_and_two_policies_make_six_runs(self):
        self.rows(row("A"), row("B"), row("C"))
        report = self.report()
        self.assertFalse(report.failed)
        self.assertEqual([dict(run.labels) for run in report.runs],
                         [{"service case": name, "policy": policy} for name in "ABC" for policy in ("strict", "generous")])

    def test_one_wrong_expectation_names_its_case_and_both_values(self):
        self.rows(row("A"), row("B", 7, due=6), row("C"))
        code, out, _ = self.cli(REFUNDS, "--json")
        found = json.loads(out)
        self.assertEqual(code, 1)
        failed = [run for run in found["runs"] if run["status"] == "failed"]
        self.assertEqual([run["case"]["policy"] for run in failed], ["strict", "generous"])
        self.assertEqual({run["case"]["service case"] for run in failed}, {"B"})
        wrong = next(one for one in failed[0]["outcomes"] if not one["held"])
        self.assertIn("is $7", wrong["fact"])
        self.assertIn("refund due is $6", wrong["fact"])
        self.assertEqual(len(found["runs"]), 6)

    def test_order_and_selection_do_not_change_a_case(self):
        rows = [row("A", 10, 40), row("B", 7, due=6), row("C", 3, 31)]

        def outcomes(report):
            return {run.labels: [(one.held, one.fact) for one in run.outcomes] for run in report.runs}
        self.rows(*rows)
        whole = outcomes(self.report())
        alone = outcomes(self.report(only=("b", "strict")))
        self.rows(*reversed(rows))
        self.assertEqual(outcomes(self.report()), whole)
        self.assertEqual(len(alone), 1)
        self.assertEqual(alone, {key: whole[key] for key in alone})

    def test_rates_count_only_the_cases_they_apply_to(self):
        self.rows(row("A", day=1, deadline=2), row("B", day=2, deadline=2), row("C", day=3, deadline=2),
                  row("D"), row("E"))
        code, out, _ = self.cli(REFUNDS, "--json")
        summary = json.loads(out)["summaries"][0]
        rate = summary["figures"][1]
        self.assertEqual((rate["rate"], rate["not_applicable"]), ("2/3", 2))
        _, text, _ = self.cli(REFUNDS)
        self.assertIn(": 2/3 (2 not applicable)", text)
        self.rows(row("D"))
        _, out, _ = self.cli(REFUNDS, "--json")
        self.assertIsNone(json.loads(out)["summaries"][0]["figures"][1]["rate"])
        _, text, _ = self.cli(REFUNDS)
        self.assertIn("no rate (1 not applicable)", text)

    def test_a_stopped_case_leaves_the_others_and_the_totals_exact(self):
        source = KINDS + '''Example "Split" for each service case in the file "orders.json":
  Let share be the service case's order's amount / the service case's order's day.
  Report share.
'''
        self.rows(row("A", 1, 3), row("B", 1, 0), row("C", 2, 3))
        code, out, _ = self.cli(source, "--json")
        found = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual([run["status"] for run in found["runs"]], ["passed", "stopped", "passed"])
        record = found["summaries"][0]["figures"][0]
        self.assertEqual((record["total"], record["count"], record["not_reached"]), ("1", 2, 1))

    def test_bad_files_name_the_file_and_the_row(self):
        cases = {
            "two cases are called": [row("A"), row("A")],
            "the refund due should be": [row("A"), row("B", due="€5")],
            "the order's day should be": [row("A"), row("B", day="soon")],
            'has no "colour"': [row("A"), {**row("B"), "colour": "red"}],
            "the id is missing": [row("A"), {key: value for key, value in row("B").items() if key != "id"}],
        }
        for message, rows in cases.items():
            with self.subTest(message=message):
                self.rows(text="[\n" + ",\n".join(json.dumps(one, ensure_ascii=False) for one in rows) + "\n]")
                report = self.report()
                self.assertTrue(report.failed)
                self.assertEqual(report.runs, [])
                self.assertIn(message, report.refused[0][1].message)
                self.assertIn("orders.json, row 2 (line 3)", report.refused[0][1].message)
                self.assertEqual(self.cli(REFUNDS, "--json")[0], 1)

    def test_files_stay_in_the_folder_and_are_read_only_by_tests(self):
        for path in ("../orders.json", "/etc/orders.json"):
            with self.assertRaises(EnglishError):
                compile_source(REFUNDS.replace("orders.json", path), folder=self.folder)
        compile_source(REFUNDS, folder=self.folder).run(out=lambda text: None)
        self.assertIn("couldn't read", self.report().refused[0][1].message)

    def test_fifty_six_cases_under_eight_policies(self):
        source = KINDS.replace("strict or generous", "strict, generous, p3, p4, p5, p6, p7 or p8") + '''
Example "Counter" for each service case in the file "orders.json" and each policy:
  Expect the refund of (the service case's order) under the policy to be at most the service case's refund due.
'''
        self.rows(*(row(f"C-{n}", n) for n in range(1, 57)))
        report = self.report(source)
        self.assertEqual((len(report.runs), report.failed), (448, False))

    def test_lists_choices_and_plain_examples_with_and_without_the_header(self):
        for header in ("", "Use structured English.\n"):
            with self.subTest(header=header):
                source = header + KINDS + '''Example "Listed" for each day in a list of 1 and 31 and each policy:
  Serve.
  Expect served to be 1.
Example "Plain":
  Serve.
  Expect served to be 1.
'''
                report = self.report(source)
                self.assertFalse(report.failed)
                self.assertEqual(sorted(run.title for run in report.runs), [
                    "Listed — day 1, policy generous", "Listed — day 1, policy strict",
                    "Listed — day 31, policy generous", "Listed — day 31, policy strict", "Plain"])
                found = compile_source(source).test_examples()
                self.assertEqual({title: len(cases) for (_, title), cases in found.items()}, {"Listed": 4, "Plain": 1})

    def test_test_only_sentences_and_private_cases_are_refused(self):
        refused = (
            "Report 5.",
            "To note:\n  Report 5.",
            'Example "A":\n  Record 5.',
            'The model replies:\n  "hi".',
            'To ask:\n  The judge replies:\n    50%.',
            'Example "A":\n  Report "words".',
            'A note is a record with a size (number).\nExample "A" for each note:\n  Say 1.',
            'Example "A" for each number in 5:\n  Say 1.',
            'Example "A" for each colour:\n  Say 1.',
            'Example "A":\n  Say 1.\nExample "A":\n  Say 2.',
        )
        for source in refused:
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source + "\n")
        private = (
            'A patient is a record with a private id (text).\nLet the roster be a list of a patient whose id is "Bo".\n'
            'Example "A" for each patient in the roster:\n  Say 1.',
            'A patient has a private age (number).\nA patient is old when its age is more than 60.\n'
            'There is a patient called Bo whose age is 70.\nExample "A" for each old patient:\n  Say 1.',
            'A patient has a private age (number).\nThere is a patient called Bo whose age is 5.\n'
            "Example \"A\":\n  Report Bo's age.",
        )
        for source in private:
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, "private"):
                compile_source(source + "\n")

    def test_a_verb_called_report_keeps_its_sentences(self):
        said = []
        compile_source('To report a note (text):\n  Say the note.\nReport "x".\n').run(out=said.append)
        self.assertEqual(said, ["x"])

    def test_every_thing_of_a_kind_is_a_case(self):
        source = '''A dragon has a size (number).
A dragon is big when its size is more than 5.
There is a dragon called Smaug whose size is 9.
There is a dragon called Norbert whose size is 1.
Example "Growth" for each dragon:
  Add 1 to the dragon's size.
  Expect the total size of all dragons to be 11.
  Report the dragon's size.
Example "Big" for each big dragon:
  Expect the dragon's size to be 9.
'''
        report = self.report(source)
        self.assertFalse(report.failed)
        self.assertEqual([run.title for run in report.runs],
                         ["Growth — dragon Smaug", "Growth — dragon Norbert", "Big — dragon Smaug"])
        self.assertEqual(len(self.report(source, only=("norbert",)).runs), 1)
        empty = self.report("A dragon has a size (number).\nExample \"None\" for each dragon:\n  Say 1.\n")
        self.assertTrue(empty.failed)

    def test_an_unknown_case_is_not_a_pass(self):
        self.rows(row("A"))
        self.assertEqual(self.cli(REFUNDS, "--case", "Z")[0], 1)
        code, out, _ = self.cli(REFUNDS, "--case", "A", "--case", "strict")
        self.assertEqual(code, 0)
        self.assertIn("1 were left out", out)


DESK = '''A tone is one of calm or angry.
An order has a note (text).
There is an order called Late whose note is "late".
To draft the notice, giving (text):
  Try:
    Ask the model "How many days?" and let first (number) be the reply.
    The answer is "{first}".
  If that fails:
    The answer is "fallback".
To greet, giving (text):
  Try:
    Judge "How do they feel?" about Late and let mood (tone) be the verdict and sure (percent) be the likelihood.
    If sure is less than 60%:
      The answer is "unsure".
    The answer is "{mood}".
  If that fails because of no model:
    The answer is "nobody".
  If that fails because of a bad reply:
    The answer is "bad".
To rate, giving (text):
  Try:
    Judge "Is it late?" about Late and let odds (percent) be the chance.
    The answer is "{odds}".
  If that fails:
    The answer is "bad chance".
'''
DRAFT = "Draft the notice and let result be the result."


class ScriptedReplies(unittest.TestCase):
    def run_one(self, channel, replies, *steps, extra=""):
        lines = [f"  The {channel} replies:", *(f"    {one}" for one in replies), *(f"  {step}" for step in steps)]
        program = compile_source(DESK + extra + 'Example "One":\n' + "\n".join(lines) + "\n")
        with contextlib.redirect_stdout(io.StringIO()):
            return program.test_report().runs[0]

    def test_an_invalid_reply_then_a_valid_one(self):
        run = self.run_one("model", ['"soon".', '"7".'], DRAFT, 'Expect result to be "7".')
        self.assertEqual((run.status, run.calls["model"]["provider_calls"]), ("passed", 2))

    def test_unacceptable_replies_reach_the_fallback(self):
        run = self.run_one("model", ['"$9000".'] * 3, DRAFT, 'Expect result to be "fallback".')
        self.assertEqual((run.status, run.calls["model"]["provider_calls"]), ("passed", 3))

    def test_two_proposals_then_the_fallback(self):
        source = '''EnglishScript 1.41.
To propose the notice, giving (text):
  Propose until accepted, at most 2 times:
    Ask the model "Write it." about "the order" and let first (text) be the reply.
  Accept when:
    first is "You are due $10.".
  Otherwise:
    Set first to "A person will write to you.".
  The answer is first.
Example "Invented twice":
  The model replies:
    "Your $9000 refund is complete.".
    "Your $9000 refund is complete.".
  Propose the notice and let result be the result.
  Expect result to be "A person will write to you.".
Example "Right the second time":
  The model replies:
    "Your $9000 refund is complete.".
    "You are due $10.".
  Propose the notice and let result be the result.
  Expect result to be "You are due $10.".
'''
        runs = compile_source(source).test_report().runs
        self.assertEqual([(run.status, run.calls["model"]["provider_calls"]) for run in runs], [("passed", 2)] * 2,
                         [(run.problem, [one.fact for one in run.outcomes]) for run in runs])

    def test_a_retry_after_undone_work_takes_the_next_reply(self):
        extra = '''Let tries be 0.
To insist, giving (text):
  Try up to 2 times:
    Add 1 to tries.
    Ask the model "Write it." and let first (text) be the reply.
    The answer is first.
  If that fails:
    The answer is "gave up".
'''
        run = self.run_one("model", ["A timeout.", '"fine".'], "Insist and let result be the result.",
                           'Expect result to be "fine".', "Expect tries to be 1.", extra=extra)
        self.assertEqual((run.status, run.calls["model"]["provider_calls"]), ("passed", 2))

    def test_each_judge_path(self):
        for reply, step, wanted in (
            ("A timeout.", "Greet", "bad"), ("No model.", "Greet", "nobody"), ("Nothing.", "Greet", "bad"),
            ("55% calm and 45% angry.", "Greet", "unsure"), ("5% calm and 95% angry.", "Greet", "angry"),
            ("95% angry.", "Greet", "bad"), ('"calm, I think".', "Greet", "bad"),
            ("140%.", "Rate", "bad chance"), ("40%.", "Rate", "40%"),
        ):
            with self.subTest(reply=reply):
                run = self.run_one("judge", [reply], f"{step} and let result be the result.",
                                   f'Expect result to be "{wanted}".')
                self.assertEqual(run.status, "passed", [one.fact for one in run.outcomes])

    def test_a_repeated_question_is_asked_once(self):
        run = self.run_one("model", ['"7".'], DRAFT, "Draft the notice and let again be the result.",
                           'Expect again to be "7".')
        self.assertEqual(run.status, "passed")
        self.assertEqual(run.calls["model"], {"asked": 2, "cached": 1, "provider_calls": 1, "listed": 1})

    def test_faults_fail_the_example_even_when_the_program_catches_them(self):
        for replies, steps, fact in (
            (['"soon".'], (DRAFT,), "asked 2 times, but this example lists 1 reply"),
            (['"7".', '"8".'], (DRAFT,), "Reply 2 of the model was never used."),
            (['"7".'], (DRAFT, "Greet and let mood be the result."), "The judge was asked"),
        ):
            with self.subTest(fact=fact):
                run = self.run_one("model", replies, *steps)
                self.assertNotEqual(run.status, "passed")
                broken = [one for one in run.outcomes if not one.held]
                self.assertIn(fact, broken[0].fact)
                self.assertTrue(broken[0].line)
                self.assertNotIn("soon", broken[0].sentence + broken[0].fact)

    def test_replies_can_come_from_a_case(self):
        source = DESK + '''Example "Rows" for each word in a list of "7" and "8":
  The model replies:
    The word.
  Draft the notice and let result be the result.
  Expect result to be the word.
'''
        report = compile_source(source).test_report()
        self.assertEqual([run.status for run in report.runs], ["passed", "passed"])

    def test_a_script_does_not_reach_an_ordinary_run(self):
        source = DESK + ('Draft the notice and let first be the result.\nSay first.\nExample "One":\n'
                         '  The model replies:\n    "7".\n  Draft the notice and let second be the result.\n')
        said, asked = [], []

        def model(*question):
            asked.append(question)
            return "3"
        compile_source(source).run(out=said.append, model=model)
        self.assertEqual((said, len(asked)), (["3"], 1))


if __name__ == "__main__":
    unittest.main()
