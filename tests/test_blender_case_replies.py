import contextlib
import copy
import io
import json
import os
import tempfile
import unittest

from englishscript import _cases, compile_source
from englishscript.__main__ import main
from englishscript.compiler import prove_source

SEATS = 'Ask "How many seats?" and let seats (number) be the reply.\nIn every case, seats is at least 1.\n'
MENDED = SEATS.replace("In every", "If seats is less than 1:\n  Set seats to 1.\nIn every")
LIMIT = '''To check a limit (number):
  Ask "How many?" and let count (number) be the reply.
  In every case, count is at most the limit.
'''
BUDGET = '''Let the reserve be $5.
To debit an amount (USD):
  Subtract the amount from the reserve.
Ask "How much?" and let cost (USD) be the reply.
Debit cost.
In every case, the reserve is at least $0.
'''
JUDGED = '''Ask "How many?" and let count (number) be the reply.
Judge "Is it good?" about "the plan" and let hope (percent) be the chance.
If count is more than 3:
  In every case, hope is at least 50%.
'''
VAULT = '''A vault has a private code (number).
There is a vault called Main whose code is 3.
Ask "Which code?" and let entry (number) be the reply.
Set Main's code to entry.
In every case, entry is at least 77.
'''


def cases(source):
    results, _, compiler = prove_source(source)
    return _cases.collect(source, results, compiler)


def verdicts(source, data):
    return [(one["status"], one["detail"]) for one in _cases.recheck(source, data)["results"]]


def replies(data):
    return [(one.get("question"), one["value"]) for one in data["cases"][0]["transcript"] if "answer" not in one]


class CaseReplies(unittest.TestCase):
    def test_a_reply_is_kept_and_given_back(self):
        data = cases(SEATS)
        self.assertEqual(data["cases"][0]["status"], "reproduced")
        self.assertEqual(replies(data), [("How many seats?", "0")])
        self.assertEqual(verdicts(SEATS, data)[0][0], "still fails")
        self.assertEqual(verdicts(MENDED, data)[0][0], "holds")

    def test_every_type_of_reply_can_be_given_back(self):
        for type_, claim in (("yes or no", "found is yes"), ("USD", "found is at least $1.50"),
                             ("percent", "found is at least 12.5%"), ("text", 'found is not "say ""hi"""')):
            with self.subTest(type_):
                source = f'Ask "Well?" and let found ({type_}) be the reply.\nIn every case, {claim}.\n'
                self.assertEqual(verdicts(source, cases(source))[0][0], "still fails")

    def test_a_reply_goes_to_its_own_question(self):
        first = 'Ask "First?" and let one item (number) be the reply.\n'
        second = 'Ask "Second?" and let next item (number) be the reply.\n'
        promise = "In every case, one item is not 2 or next item is not 5.\n"
        data = cases(first + second + promise)
        self.assertEqual(replies(data), [("First?", "2"), ("Second?", "5")])
        self.assertEqual(verdicts(second + first + promise, data)[0][0], "still fails")

    def test_a_question_with_no_kept_reply_is_skipped(self):
        data = cases(SEATS)
        status, detail = verdicts('Ask "Which day?" and let day (text) be the reply.\n' + MENDED, data)[0]
        self.assertEqual(status, "skipped")
        self.assertIn("no reply", detail)

    def test_files_from_before_still_load(self):
        data = cases(SEATS)
        old = data["cases"][0]
        old["transcript"] = [{"kind": "ask", "label": "the seats", "value": "0"}]
        kept = copy.deepcopy(data)
        _cases.check(data)
        self.assertEqual(verdicts(SEATS, data)[0][0], "still fails")
        self.assertEqual(data, kept)
        old.update(status="symbolic only", reason="It has no setup that can be run: it needs answers that were not recorded")
        _cases.check(data)
        self.assertEqual(verdicts(SEATS, data)[0][0], "skipped")

    def test_a_verb_that_asks(self):
        for source in (LIMIT, 'Ask "Which shop?" and let shop (text) be the reply.\n' + LIMIT, LIMIT + "Check 3.\n"):
            with self.subTest(source):
                data = cases(source)
                self.assertEqual(data["cases"][0]["status"], "reproduced")
                mended = source.replace("  In every", "  If count is more than the limit:\n    Set count to the limit.\n  In every")
                self.assertEqual(verdicts(mended, data)[0][0], "holds")

    def test_the_reply_that_broke_the_promise_is_the_one_kept(self):
        data = cases(BUDGET)
        self.assertEqual(data["cases"][0]["status"], "reproduced")
        self.assertEqual(verdicts(BUDGET, data)[0][0], "still fails")
        self.assertIn(replies(data)[0][1].strip('"'), data["cases"][0]["message"])

    def test_a_judge_and_a_person_together(self):
        data = cases(JUDGED)
        self.assertEqual(data["cases"][0]["status"], "reproduced")
        self.assertEqual(verdicts(JUDGED, data)[0][0], "still fails")

    def test_a_model_reply_is_given_back_too(self):
        source = SEATS.replace("Ask ", "Ask the model ")
        self.assertEqual(verdicts(source, cases(source))[0][0], "still fails")

    def test_no_reply_is_kept_beside_private_data(self):
        data = cases(VAULT)
        case = data["cases"][0]
        self.assertEqual((case["status"], case["transcript"], case["shown"], case["message"]), ("private", [], {}, ""))
        self.assertIn("private data", case["reason"])
        self.assertEqual(verdicts(VAULT, data)[0], ("skipped", case["reason"]))

    def written(self, source):
        program = compile_source(source, prove=False)
        return _cases.example_text(program.compiler, cases(source)["cases"][0], program)

    def test_an_example_lists_a_persons_reply(self):
        quoted = 'To welcome:\n  Ask "Who?" and let guest (text) be the reply.\n  In every case, guest is not "say ""hi"" {{x}}".\n'
        for source, reply in ((LIMIT, '"0".'), (quoted, '"say ""hi"" {{x}}".')):
            with self.subTest(source):
                text = self.written(source)
                self.assertIn(f"  The person replies:\n    {reply}\n", text)
                found = compile_source(source + "\n" + text, prove=False).test_examples()
                self.assertEqual([outcome for cases_ in found.values() for outcome in cases_], [])

    def test_an_example_is_not_written_when_the_program_itself_asks_first(self):
        for source in (BUDGET, 'Ask "Which shop?" and let shop (text) be the reply.\n' + LIMIT):
            with self.subTest(source), self.assertRaisesRegex(_cases.Unsupported, "own sentences ask a person"):
                self.written(source)

    def test_the_commands(self):
        with tempfile.TemporaryDirectory() as folder:
            path, kept = os.path.join(folder, "seats.english"), os.path.join(folder, "cases.json")

            def said(source, *flags):
                with open(path, "w", encoding="utf-8") as handle:
                    handle.write(source)
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    return main([path, *flags]), out.getvalue()
            said(SEATS, "--prove", "--write-cases", kept)
            with open(kept, encoding="utf-8") as handle:
                self.assertEqual(json.load(handle)["version"], 1)
            self.assertEqual(said(SEATS, "--recheck-cases", kept)[0], 1)
            self.assertEqual(said(MENDED, "--recheck-cases", kept)[0], 0)
            code, text = said(SEATS, "--recheck-cases", kept, "--as-examples")
            self.assertEqual(code, 3)
            self.assertIn("no verb is called just before it", text)
            said(LIMIT, "--prove", "--write-cases", kept)
            code, text = said(LIMIT, "--recheck-cases", kept, "--as-examples")
            self.assertEqual(code, 0)
            self.assertIn("The person replies:", text)


if __name__ == "__main__":
    unittest.main()
