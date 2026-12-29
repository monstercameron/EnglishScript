import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import prove_source
from englishscript.__main__ import main
from englishscript._loop_suggestions import suggest_loop_promises, written
from englishscript.server import Server

PACKING = """Let packed be 0.
Let remaining be 10.
While remaining is more than 0:
  Add 1 to packed.
  Subtract 1 from remaining.
In every case, packed + remaining is 10.
"""
TOTAL = "Each time round, packed + remaining is 10."
COUNTED = """To pack a count (number), giving (number):
  This verb works only when the count is at least 0 and the count is a whole number.
  By the end, the answer is the count.
  Let packed be 0.
  Let left be the count.
  While left is more than 0:
    Add 1 to packed.
    Subtract 1 from left.
  The answer is packed.
"""
NESTED = """Let left be 10.
Let done be 0.
While left is more than 0:
  Let batch be 0.
  While batch is less than 3:
    Add 1 to batch.
    Subtract 1 from left.
    Add 1 to done.
In every case, done + left is 10.
"""


def added(report):
    return [one["sentence"] for suggestion in report["suggestions"] for one in suggestion["add"]]


class LoopSuggestions(unittest.TestCase):
    def settles(self, source, *sentences):
        """The suggestion, checked again here on a copy with nothing but its sentences added."""
        report = suggest_loop_promises(source)
        self.assertEqual(report["unsettled"], [])
        if sentences:
            self.assertEqual(added(report), list(sentences))
        for suggestion in report["suggestions"]:
            self.assertEqual(suggestion["assumptions"], [])
            lines = source.split("\n")
            for one in sorted(suggestion["add"], key=lambda one: one["after_line"], reverse=True):
                lines.insert(one["after_line"], one["text"])
            left = list(lines)
            for one in suggestion["add"]:
                left.remove(one["text"])
            self.assertEqual("\n".join(left), source)
            results, _, _ = prove_source("\n".join(lines))
            self.assertEqual({one.status for one in results}, {"holds"})
        return report

    def unsettled(self, source):
        report = suggest_loop_promises(source)
        self.assertEqual(report["suggestions"], [])
        return report["unsettled"][0]

    def test_the_packing_example(self):
        report = self.settles(PACKING, TOTAL)
        self.assertEqual(report["suggestions"][0]["settles"],
                         [{"line": 6, "sentence": "In every case, packed + remaining is 10."}])
        self.assertEqual(report["suggestions"][0]["add"][0]["after_line"], 3)

    def test_adding_two_is_never_recommended_and_shows_the_round_that_breaks_it(self):
        found = self.unsettled(PACKING.replace("Add 1", "Add 2"))
        self.assertEqual(found["broken_round"], {
            "round": 1, "loop": {"line": 3, "sentence": "While remaining is more than 0:"},
            "values": [{"value": "packed", "before": "0", "after": "2"}, {"value": "remaining", "before": "10", "after": "9"}]})

    def test_loops_of_every_shape(self):
        self.settles(PACKING.replace("be 10", "be 0").replace("is 10", "is 0"))
        self.settles(PACKING.replace("  Add 1 to packed.\n", "  If packed is 4:\n    Stop repeating.\n  Add 1 to packed.\n"), TOTAL)
        self.settles("Let left be 9.\nLet red be 0.\nLet blue be 0.\nWhile left is more than 0:\n  If left is more than 4:\n"
                     "    Add 1 to red.\n  Otherwise:\n    Add 1 to blue.\n  Subtract 1 from left.\n"
                     "In every case, red + blue + left is 9.\n", "Each time round, red + blue + left is 9.")
        self.settles("Let cash be $10.\nLet spent be $0.\nRepeat 3 times:\n  Subtract $2 from cash.\n  Add $2 to spent.\n"
                     "In every case, cash + spent is $10.\n", "Each time round, cash + spent is $10.")
        self.settles("A crate has a load (number).\nThere is a crate called East whose load is 0.\nLet left be 10.\n"
                     "While left is more than 0:\n  Add 1 to East's load.\n  Subtract 1 from left.\n"
                     "In every case, East's load + left is 10.\n", "Each time round, East's load + left is 10.")
        self.settles(NESTED, "Each time round, done + left is 10.", "Each time round, done + left is 10.")

    def test_a_promise_about_an_answer(self):
        self.settles(COUNTED, "Each time round, packed + left is the count.", "Each time round, left is at least 0.",
                     "Each time round, left is a whole number.")

    def test_no_input_is_narrowed_to_make_it_work(self):
        found = self.unsettled(COUNTED.replace(" and the count is a whole number", ""))
        self.assertEqual(found["line"], 3)

    def test_names_written_with_the(self):
        self.settles(PACKING.replace("packed", "the packed").replace("remaining", "the spare").replace("+ the spare is", "is")
                     .replace("packed is 10", "packed is 10"))

    def test_a_loop_that_already_promises_something(self):
        source = PACKING.replace("  Add 1", "  Each time round, packed is at least 0.\n  Add 1")
        self.assertEqual(self.settles(source, TOTAL)["suggestions"][0]["add"][0]["after_line"], 4)

    def test_what_it_cannot_follow_is_named(self):
        found = self.unsettled("Let total be 1.\nLet k be 0.\nWhile k is less than 5:\n  Set total to total * total + k.\n"
                               "  Add 1 to k.\nIn every case, total is at most 3.\n")
        self.assertEqual(found["limits"][0]["line"], 4)
        self.assertIn("more than adding", found["limits"][0]["why"])
        self.assertEqual(found["broken_round"]["round"], 3)
        found = self.unsettled('Let total be 0.\nLet k be 0.\nWhile k is less than 5:\n'
                               '  Ask "How many?" and let n (number) be the reply.\n  Set total to n.\n  Add 1 to k.\n'
                               "In every case, total is 0.\n")
        self.assertEqual(found["limits"][0]["line"], 4)
        self.assertIsNone(found["broken_round"])

    def test_the_search_is_bounded_and_always_the_same(self):
        self.assertEqual(suggest_loop_promises(NESTED), suggest_loop_promises(NESTED))
        short = suggest_loop_promises(COUNTED, limit=1)
        self.assertEqual((short["proofs"], short["suggestions"]), (1, []))
        self.assertIn("limit", short["unsettled"][0]["reason"])
        cut = suggest_loop_promises(COUNTED, limit=5)
        self.assertLessEqual(cut["proofs"], 5)
        self.assertFalse(cut["suggestions"][0]["fewest"])
        self.assertIn("Fewer sentences may do", "\n".join(written(cut)))

    def test_the_command_prints_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "packing.english")
            path.write_text(PACKING, encoding="utf-8")
            text, data = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(text):
                self.assertEqual(main([str(path), "--suggest-invariants"]), 0)
            with contextlib.redirect_stdout(data):
                self.assertEqual(main([str(path), "--suggest-invariants", "--json"]), 0)
            self.assertIn(TOTAL, text.getvalue())
            self.assertEqual(added(json.loads(data.getvalue())["loops"]), [TOTAL])
            self.assertEqual(path.read_text(encoding="utf-8"), PACKING)
            self.assertEqual([one.name for one in Path(folder).iterdir()], ["packing.english"])


class InTheEditor(unittest.TestCase):
    URI = "file:///packing.english"

    def setUp(self):
        self.server = Server()
        self.server.handle({"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {"capabilities": {}}})

    def ask(self, method, **params):
        sent = self.server.handle({"jsonrpc": "2.0", "id": 1, "method": method,
                                   "params": {"textDocument": {"uri": self.URI}, **params}})
        return next(one for one in sent if one.get("id") == 1)

    def open(self, text):
        self.server.handle({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": self.URI, "languageId": "englishscript", "version": 1, "text": text}}})

    def actions(self, line, **context):
        place = {"line": line, "character": 0}
        return [one for one in self.ask("textDocument/codeAction", range={"start": place, "end": place},
                                        context={"diagnostics": [], **context})["result"] if one["title"].startswith("Add “Each")]

    def test_an_action_on_the_loop_and_on_the_promise(self):
        self.open(PACKING)
        for line in (2, 5):
            action, = self.actions(line)
            self.assertEqual(action["title"], f"Add “{TOTAL}”")
            self.assertEqual(action["edit"]["changes"][self.URI], [{
                "range": {"start": {"line": 3, "character": 0}, "end": {"line": 3, "character": 0}}, "newText": f"  {TOTAL}\n"}])
        self.assertEqual(self.actions(0), [])
        self.assertEqual(self.actions(5, triggerKind=2), [])

    def test_no_action_for_what_is_not_proved(self):
        self.open(PACKING.replace("Add 1", "Add 2"))
        self.assertEqual(self.actions(5), [])

    def test_a_program_that_does_not_compile_is_refused(self):
        self.open("Let packed be .\n")
        self.assertIn("error", self.ask("englishscript/suggestLoopPromises"))
        self.assertEqual(self.ask("englishscript/explainProof", line=1)["error"]["code"], -32803)


if __name__ == "__main__":
    unittest.main()
