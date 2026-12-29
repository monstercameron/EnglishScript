import tempfile
import unittest
from pathlib import Path

from englishscript import _debug, compile_source, prove_source
from englishscript._context import context
from englishscript._debug_record import record
from englishscript._examples import run_all
from englishscript._merge_check import Tree, check_merge
from englishscript.describe import compute_ast_sha256
from englishscript.extract import ExtractRefused, extract
from englishscript.lexer import EnglishError
from englishscript.models import Transcript
from englishscript.server import Server
from tests.test_blender_change_boundaries import MORE, SHOP, TWENTY, check, edit

SAME = "Change how to work out the discount:\n  Keep everything else the same.\n"
NAMED = 'Example "fifty":\n  For example, the discount of $50 is $5.\n  Expect the discount of $50 to be $5.\n'


class NamedExamples(unittest.TestCase):
    def rows(self, report, status):
        return {row["requirement"]: row["detail"] for row in report["requirements"] if row["status"] == status}

    def test_a_new_one_is_run(self):
        self.assertEqual(check(SHOP + NAMED, SAME)["verdict"], "accepted")
        report = check(SHOP + NAMED.replace("$5.", "$6."), SAME)
        self.assertEqual(report["verdict"], "rejected")
        self.assertIn('Example "fifty":', self.rows(report, "broken"))

    def test_a_new_one_needs_the_boundaries_to_allow_it(self):
        old = edit(("  add examples.\n", ""))
        report = check(old + NAMED, SAME, old=old)
        self.assertEqual(self.rows(report, "broken"),
                         {'Example "fifty":': "The boundaries don't allow new examples."})

    def test_a_kept_one_that_goes_wrong_is_refused(self):
        report = check(edit(*TWENTY) + NAMED, old=SHOP + NAMED)
        self.assertEqual(report["verdict"], "rejected")
        self.assertIn('Example "fifty":', self.rows(report, "broken"))

    def test_one_can_be_retired_by_its_title(self):
        change = MORE + 'The example "fifty" no longer applies.\n'
        new = edit(*TWENTY) + NAMED.replace("$5.", "$10.")
        self.assertEqual(check(new, change, old=SHOP + NAMED)["verdict"], "accepted")
        self.assertEqual(check(new, old=SHOP + NAMED)["verdict"], "rejected")


RETRY = '''To quote, giving (number):
  Let got be 0.
  Try up to 3 times:
    Ask the model "Number?" and let note (number) be the reply.
    If note is less than 3:
      Fail because "small".
    Set got to note.
  If that fails:
    Ask the model "Number?" and let last (number) be the reply.
    Set got to last + 100.
  The answer is got.
Quote and let r be the result.
Say r.
Ask the model "Number?" and let later (number) be the reply.
Say later.
'''


class RetriesAskAgain(unittest.TestCase):
    def run_it(self, source, model):
        said = []
        compile_source(source).run(out=said.append, model=model)
        return [line.strip() for line in said]

    def test_each_attempt_gets_the_next_answer_and_the_last_one_is_used_after_it(self):
        for source in (RETRY, RETRY.replace("    If note", "    Wait for 1 second.\n    If note")):
            replies = iter(["1", "2", "7"])
            self.assertEqual(self.run_it(source, lambda *_: next(replies)), ["7", "7"])
            self.assertEqual(list(replies), [])
            replies = iter(["1", "2", "2"])
            self.assertEqual(self.run_it(source, lambda *_: next(replies)), ["102", "2"])

    def test_a_question_in_one_attempt_or_a_plain_try_is_asked_once(self):
        source = ('Try:\n  Ask the model "N?" and let first (number) be the reply.\n'
                  '  Ask the model "N?" and let second (number) be the reply.\n  Say first + second.\n'
                  '  Fail because "x".\nIf that fails:\n  Ask the model "N?" and let third (number) be the reply.\n'
                  '  Say third.\n')
        replies = iter(["8"])
        self.assertEqual(self.run_it(source, lambda *_: next(replies)), ["16", "8"])

    def test_nothing_is_proved_from_two_answers_that_a_retry_may_set_apart(self):
        judge = 'Judge "It is good." about "tea" and let {} (percent) be the chance.\n'
        retry = ("Try up to 3 times:\n    " + judge.format("second") + "    If second is less than 50%:\n"
                 '      Fail because "small".\n  If that fails:\n    Say "x".\n')
        test = ("{}To test, giving (percent):\n  By the end, the answer is 0%.\n  " + judge.format("first") + "  {}  "
                + judge.format("third") + "  The answer is third - first.\n")
        for before, between, status in (("", 'Say "x".\n', "holds"), ("", retry, "unknown"),
                                        ("To poll:\n  " + retry, "Poll.\n", "unknown")):
            with self.subTest(between):
                results, _, _ = prove_source(test.format(before, between))
                self.assertEqual([result.status for result in results], [status])
        replies = iter([0.1, 0.9])
        said = []
        source = test.format("", retry).replace("  By the end, the answer is 0%.\n", "")
        compile_source(source + "Test and let r be the result.\nSay r.\n").run(
            out=said.append, judge=lambda *_: next(replies))
        self.assertEqual("".join(said).strip(), "80%")

    def test_a_recording_gives_the_same_answers_and_an_older_one_still_replays(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(Path(folder, "answers.jsonl"))
            replies = iter(["1", "2", "7"])
            recorded = self.run_it(RETRY, Transcript(path, (lambda *_: next(replies), None)).model)
            self.assertEqual(self.run_it(RETRY, Transcript(path).model), recorded)
            lines = Path(path).read_text(encoding="utf-8").splitlines(keepends=True)
            self.assertEqual(len(lines), 3)
            Path(path).write_text(lines[0], encoding="utf-8")
            self.assertEqual(self.run_it(RETRY, Transcript(path).model), ["101", "1"])


PANEL = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate" using "second reader".
  "operations manager" using "third reader".
To settle a plan (text), giving (text):
  Assess the plan with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
  If decision is not nothing:
    The answer is "{decision}".
  Otherwise:
    The answer is "none".
Example "one":
'''
JUDGE = "  The judge replies:\n    100% approve and 0% reject.\n"
SECOND = "  The second reader replies:\n    100% approve and 0% reject.\n"
THIRD = '  The third reader replies:\n    "reject".\n'
END = '  Settle "spend" and let r be the result.\n  Expect r to be "approve".\n'


class NamedJudges(unittest.TestCase):
    def wrong(self, *parts):
        report = run_all(compile_source(PANEL + "".join(parts) + END))
        return [one.fact for run in report.runs for one in run.outcomes if not one.held]

    def test_each_named_judge_has_its_own_replies(self):
        self.assertEqual(self.wrong(JUDGE, SECOND, THIRD), [])
        self.assertEqual(self.wrong(THIRD, JUDGE, SECOND), [])

    def test_a_call_to_one_that_is_not_listed_fails(self):
        self.assertIn("The third reader was asked, but", self.wrong(JUDGE, SECOND)[0])
        self.assertIn("The judge was asked, but", self.wrong(SECOND, THIRD)[0])

    def test_an_unused_reply_fails(self):
        self.assertEqual(self.wrong(JUDGE, SECOND, THIRD, '    "approve".\n'),
                         ["Reply 2 of the third reader was never used."])

    def test_a_name_that_no_panel_uses_is_refused(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(PANEL + JUDGE + THIRD.replace("third", "fourth") + END)
        self.assertIn('uses a judge called "fourth reader"', caught.exception.message)


PRIVATE = '''An account has a balance (USD), a log (number) and a private pin (number).
There is an account called Atlas whose balance is $40 and whose log is 0 and whose pin is 4821.
Whenever an account's balance changes:
  Add 1 to the account's log.
An account's log is never more than 977.
Subtract $5 from Atlas's balance.
'''
FORECAST = '''Let odds (percent, if any) be nothing.
Imagine doing standard over 90 days:
  Spend $0 today.
  Within 7 days, each contact costs $5.
  Within 90 days, a return contributes $50.
  Consider these outcomes:
    odds return without a contact.
    60% have neither.
  Call the forecast standard.
Say standard.
'''


class SmallerFaults(unittest.TestCase):
    def test_an_extracted_role_has_the_right_article_and_a_free_name(self):
        source = ("Let given price be 9.\nLet quantity be 3.\nLet price be $4.\nLet total be price times quantity.\n"
                  'Add $1 to total.\nSay "{total} {given price}".\n')
        self.assertIn("a chosen price", extract(source, 4, 5)["edit"]["text"])
        self.assertIn("a unit cost", extract(source, 4, 5, None, {"price": "unit cost"})["edit"]["text"])
        with self.assertRaises(ExtractRefused) as caught:
            extract(source, 4, 5, None, {"price": "given price"})
        self.assertEqual(caught.exception.suggestion, "chosen price")

    def test_paired_promises_try_the_texts_of_a_chapter(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "rates.english").write_text(
                'This chapter shares only markup.\nTo work out the markup (USD) of a nickname (text):\n'
                '  If the nickname is "Bob", answer $5.\n  The answer is $1.\n', encoding="utf-8")
            results, _, _ = prove_source(
                "Use the rates chapter as Fees.\nA customer has a nickname (text) and a total (USD).\n"
                "To work out the price (USD) of a customer:\n"
                "  Changing only the customer's nickname may never change the answer.\n"
                "  The answer is the customer's total + Fees' markup of the customer's nickname.\n", folder=folder)
        self.assertEqual([result.status for result in results], ["fails"])

    def test_the_debugger_stops_in_a_reaction_of_a_program_with_private_data(self):
        debug = _debug.Session(record(compile_source(PRIVATE), None), show_private=False, entry="main.english")
        view = debug.command("Step into the next reaction.")
        self.assertEqual(view["at"]["line"], 3)
        self.assertEqual(debug.command("Step.")["at"]["line"], 4)
        self.assertNotIn("4821", str(view))

    def test_context_finds_a_rule_by_its_own_words_and_hides_its_number(self):
        found = context(PRIVATE, "an account's log is never more than 977", name="main.english")
        self.assertIn("never more than (private)", str(found))
        self.assertNotIn("977", str(found))

    def test_two_edits_of_one_line_are_told_as_such(self):
        sources = [Tree(f"Say {number}.\n", ".", "main.english") for number in (1, 2, 3)]
        with self.assertRaises(EnglishError) as caught:
            check_merge(*sources, pin="sha256:" + compute_ast_sha256("Say 1.\n"))
        self.assertIn("Both changes edit main.english at line 1", caught.exception.message)
        self.assertIn("combined by a person", caught.exception.rule)

    def test_a_missing_chance_makes_the_number_expected_unknown(self):
        said = []
        compile_source(FORECAST).run(out=said.append)
        self.assertIn("Return within 90 days: an unknown number expected, $50 each, unknown.", "".join(said))

    def test_an_editor_offers_to_extract_lines_that_add(self):
        source = 'Let price be $4.\nLet total be price times 3.\nAdd $1 to total.\nSay "{total}".\n'
        server = Server()
        server.handle({"id": 1, "method": "initialize", "params": {"capabilities": {}}})
        server.handle({"method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": "untitled:main", "languageId": "english", "version": 1, "text": source}}})
        chosen = {"start": {"line": 1, "character": 0}, "end": {"line": 2, "character": 16}}
        found = server.handle({"id": 2, "method": "textDocument/codeAction", "params": {
            "textDocument": {"uri": "untitled:main"}, "range": chosen, "context": {"diagnostics": []}}})[-1]["result"]
        self.assertIn("refactor.extract", [action["kind"] for action in found])
