import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from englishscript import _try_verb
from englishscript.__main__ import main
from englishscript.compiler import compile_source
from englishscript.server import Server

BUDGET = '''Let the cap always be $13.
Let the tag be "x".
Ask "Who?" and let the visitor (text) be the reply.
Say "hello {the visitor}".
Write "started" to the file "started.txt".
A crate has a load (number).
There is a crate called Blue whose load is 2.
To budget a surplus (USD), giving (USD):
  This verb works only when the surplus is at least -$100.
  By the end, the answer is at most $13.
  If the surplus is less than $0:
    The answer is $0.
  If the surplus is more than the cap:
    The answer is the cap.
  The answer is the surplus.
To greet a count (number), giving (text):
  If the count is more than 3:
    The answer is the tag.
  The answer is "hi".
To tally a count (number), giving (number):
  The answer is the count + the number of crates.
To weigh a count (number), giving (number):
  The answer is the count + Blue's load.
To notify a count (number), giving (number):
  Say the count.
  The answer is the count.
To rate a note (text), giving (percent):
  Judge "Good?" about the note and let the odds (percent) be the chance.
  The answer is the odds.
To spin a count (number), giving (number):
  Let the size be the count.
  While the size is at least 1:
    Add 1 to the size.
  The answer is the size.
To work out the half (number) of a pool (number):
  The answer is the pool / 2.
'''
ROWS = [{"surplus": amount} for amount in ("−$1", "$0", "$13", "$14")]


def rows(verb, inputs, source=BUDGET):
    return _try_verb.attempt(source, verb, inputs, prove=False)["rows"]


class TryVerb(unittest.TestCase):
    def test_boundary_rows_give_answers_and_branches(self):
        report = _try_verb.attempt(BUDGET, "budget", ROWS)
        self.assertEqual([row["answer"]["shown"] for row in report["rows"]], ["$0", "$0", "$13", "$13"])
        self.assertEqual([row["branch"]["under"] for row in report["rows"]],
                         ["If the surplus is less than $0", None, None, "If the surplus is more than the cap"])
        self.assertEqual(report["verification"]["status"], "all hold")
        self.assertIn("does not show what other inputs give", report["note"])

    def test_answers_agree_with_ordinary_calls(self):
        body = BUDGET.split("There is a crate called Blue whose load is 2.\n")[1].split("To greet")[0]
        calls = "".join(f"Budget {amount} and let answer{word} be the result.\nSay answer{word}.\n"
                        for word, amount in zip("abcd", ("-$1", "$0", "$13", "$14")))
        said = []
        compile_source("Let the cap always be $13.\n" + body + calls.replace("answer", "outcome")).run(out=said.append)
        self.assertEqual(said, [row["answer"]["shown"] for row in rows("budget", ROWS)])

    def test_wrong_rows_are_told_apart_and_leave_the_others(self):
        found = rows("budget", [{"surplus": "€3"}, {"surplus": "-$200"}, {"surplus": "$1"}, {}, {"surplus": "$1", "x": 1}, 7])
        self.assertEqual([row["status"] for row in found],
                         ["invalid input", "precondition not met", "answered", "invalid input", "invalid input", "invalid input"])
        self.assertIn("dollars", found[0]["detail"])
        self.assertEqual(found[1]["detail"], "It works only when the surplus is at least -$100.")

    def test_the_programs_own_sentences_are_not_carried_out(self):
        with tempfile.TemporaryDirectory() as folder:
            asked = io.StringIO()
            with contextlib.redirect_stdout(asked):
                _try_verb.attempt(BUDGET, "budget", ROWS, folder=folder)
            self.assertEqual((asked.getvalue(), list(Path(folder).iterdir())), ("", []))

    def test_what_starting_the_program_makes_is_named(self):
        found = rows("greet", [{"count": 1}, {"count": 5}])
        self.assertEqual([row["status"] for row in found], ["answered", "unsupported"])
        self.assertIn("the tag", found[1]["detail"])
        self.assertIn("crate Blue", rows("weigh", [{"count": 1}])[0]["detail"])
        self.assertIn("crate", rows("tally", [{"count": 1}])[0]["detail"])

    def test_verbs_that_do_more_than_answer_are_refused(self):
        for verb, says in (("notify", "user"), ("rate", "judge"), ("missing", "no verb")):
            with self.subTest(verb=verb), self.assertRaisesRegex(_try_verb.CannotTry, says):
                rows(verb, [{"count": 1}])

    def test_an_endless_verb_is_stopped(self):
        found = rows("spin", [{"count": 0}, {"count": 1}])
        self.assertEqual([row["status"] for row in found], ["answered", "unfinished"])

    def test_a_worked_out_value_keeps_exact_fractions(self):
        self.assertEqual(rows("half", [{"pool": 0.1}])[0]["answer"]["value"], "1/20")

    def test_two_shapes_are_ambiguous(self):
        source = ("To pick a count (number), giving (number):\n  The answer is 1.\n"
                  "To pick a count (number) with a note (text), giving (number):\n  The answer is 2.\n")
        with self.assertRaisesRegex(_try_verb.CannotTry, "more than one way"):
            rows("pick", [{"count": 1}], source)

    def test_a_failed_promise_is_not_hidden_by_good_rows(self):
        source = BUDGET.replace("The answer is the cap.", "The answer is $14.")
        self.assertEqual(_try_verb.attempt(source, "budget", ROWS[:3])["verification"]["status"], "some fail")

    def test_an_expected_answer_becomes_a_test_that_catches_a_mistake(self):
        asking = BUDGET.replace("  By the end, the answer is at most $13.\n", "").replace('Write "started" to the file "started.txt".\n', "")
        self.assertIs(_try_verb.draft(asking, "budget", ROWS[3])["reached_by_test"], False)
        self.assertIsNone(_try_verb.draft(BUDGET, "budget", ROWS[3])["reached_by_test"])
        source = asking.replace('Ask "Who?" and let the visitor (text) be the reply.\nSay "hello {the visitor}".\n', "")
        kept = _try_verb.draft(source, "budget", ROWS[3], expected="$13", title="the cap")
        self.assertTrue(kept["reviewed"] and kept["agrees"])
        self.assertFalse(compile_source(kept["after"], prove=False).test_report(0).failed)
        wrong = kept["after"].replace("The answer is the cap.", "The answer is $14.")
        self.assertTrue(compile_source(wrong, prove=False).test_report(0).failed)

    def test_the_path_has_only_the_lines_of_a_verb_at_the_top_of_the_file(self):
        source = ("To budget a surplus (USD), giving (USD):\n  If the surplus is more than $13:\n    The answer is $13.\n"
                  "  The answer is the surplus.\n")
        rows = _try_verb.attempt(source, "budget", [{"surplus": "$14"}, {"surplus": "$1"}], prove=False)["rows"]
        self.assertEqual([[one["line"] for one in row["path"]] for row in rows], [[2, 3], [2, 4]])

    def test_a_copied_answer_is_marked_unreviewed(self):
        kept = _try_verb.draft(BUDGET, "budget", ROWS[3])
        self.assertFalse(kept["reviewed"])
        self.assertIn("(unreviewed)", kept["example"])
        self.assertFalse(_try_verb.draft(BUDGET, "budget", ROWS[3], expected="$12")["agrees"])


class TryVerbCommand(unittest.TestCase):
    def cli(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["try-verb", *map(str, args)])
        return code, out.getvalue(), err.getvalue()

    def test_preview_writes_nothing_and_a_stale_review_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            program, inputs = Path(folder, "desk.english"), Path(folder, "in.json")
            program.write_text(BUDGET, encoding="utf-8")
            inputs.write_text(json.dumps(ROWS), encoding="utf-8")
            base = (program, "--verb", "budget", "--inputs", inputs)
            code, out, _ = self.cli(*base, "--json")
            self.assertEqual((code, len(json.loads(out)["rows"])), (0, 4))
            code, out, _ = self.cli(*base, "--draft", 4, "--expect", "$13")
            self.assertEqual((code, program.read_text(encoding="utf-8")), (0, BUDGET))
            review = re.search(r"--accept (\w{64})", out).group(1)
            self.assertIn('+Example "budget $14":', out)
            self.assertEqual(self.cli(*base, "--draft", 3, "--expect", "$13", "--accept", review)[0], 1)
            program.write_text(BUDGET + "\n", encoding="utf-8")
            self.assertEqual(self.cli(*base, "--draft", 4, "--expect", "$13", "--accept", review)[0], 1)
            program.write_text(BUDGET, encoding="utf-8")
            self.assertEqual(self.cli(*base, "--draft", 4, "--expect", "$13", "--accept", review)[0], 0)
            self.assertIn('Example "budget $14":', program.read_text(encoding="utf-8"))
            self.assertEqual(sorted(path.name for path in Path(folder).iterdir()), ["desk.english", "in.json"])
            inputs.write_text("{", encoding="utf-8")
            self.assertEqual(self.cli(*base)[0], 1)


class TryVerbInTheEditor(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.server.handle({"id": 1, "method": "initialize", "params": {"capabilities": {}}})
        self.uri = "file:///tmp/desk.english"
        self.server.handle({"method": "textDocument/didOpen", "params": {
            "textDocument": {"uri": self.uri, "version": 1, "text": BUDGET}}})

    def ask(self, method, version, **params):
        return self.server.handle({"id": 2, "method": f"englishscript/{method}", "params": {
            "textDocument": {"uri": self.uri, "version": version}, "verb": "budget", **params}})[-1]

    def test_an_unsaved_change_makes_answers_stale(self):
        first = self.ask("tryVerb", 1, inputs=ROWS)["result"]
        self.assertEqual(first["rows"], _try_verb.attempt(BUDGET, "budget", ROWS)["rows"])
        self.server.handle({"method": "textDocument/didChange", "params": {
            "textDocument": {"uri": self.uri, "version": 2},
            "contentChanges": [{"text": BUDGET.replace("always be $13", "always be $12")}]}})
        self.assertIn("error", self.ask("draftExample", 2, input=ROWS[3], source_sha256=first["source_sha256"]))
        self.assertIn("error", self.ask("tryVerb", 1, inputs=ROWS))
        again = self.ask("tryVerb", 2, inputs=ROWS, source_sha256=first["source_sha256"])["result"]
        self.assertTrue(again["earlier_answers_are_stale"])
        self.assertEqual(again["rows"][3]["answer"]["shown"], "$12")

    def test_a_draft_is_an_edit_for_the_editor_to_apply(self):
        pinned = self.ask("tryVerb", 1, inputs=ROWS)["result"]["source_sha256"]
        kept = self.ask("draftExample", 1, input=ROWS[3], expected="$13", source_sha256=pinned)["result"]
        change = kept["edit"]["changes"][self.uri][0]
        self.assertIn('Example "budget $14":', change["newText"])
        lines = BUDGET.rstrip().split("\n")
        self.assertEqual(change["range"]["start"], {"line": len(lines) - 1, "character": len(lines[-1])})


if __name__ == "__main__":
    unittest.main()
