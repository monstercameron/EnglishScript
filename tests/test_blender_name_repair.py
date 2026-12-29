import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import lint
from englishscript.__main__ import main
from englishscript._name_repair import apply_plan, plan_repair
from englishscript.rename import RenameRefused, rename
from englishscript.server import CONTENT_MODIFIED, Server

CREDIT = ('Ask "Accept a store credit?" and let open to credit (number) be the reply.\n'
          'If open to credit is 1:\n'
          '  Say "Store credit is available.".\n')


def errors(source):
    return [problem.message for problem in lint(source) if problem.kind == "error"]


def edited(plan):
    return [(item["line"], item["old"], item["new"]) for item in plan["edits"]]


def run(*argv):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main(list(argv))
    return code, out.getvalue(), err.getvalue()


class Plans(unittest.TestCase):
    def ready(self, source, line=1, new="credit welcome"):
        plan = plan_repair(source, line, new)
        self.assertEqual((plan["status"], plan["reason"]), ("ready", None))
        return plan, apply_plan(source, plan)

    def test_the_chosen_name_repairs_both_places_and_the_result_compiles(self):
        plan, changed = self.ready(CREDIT)
        self.assertEqual(edited(plan), [(1, "open to credit", "credit welcome"), (2, "open to credit", "credit welcome")])
        self.assertEqual(changed, CREDIT.replace("open to credit", "credit welcome"))
        self.assertEqual(errors(changed), [])
        self.assertEqual([entry["line"] for entry in plan["preview"]["resolved"]], [1, 2])
        self.assertEqual([item["text"] for item in plan["blocked"]], ["to"])

    def test_problems_that_were_there_already_do_not_hold_the_repair_back(self):
        plan, _ = self.ready("Let open to credit (number) be 1.\n")
        self.assertEqual(plan["preview"]["introduced"], [])
        self.assertIn("never used", plan["preview"]["uncovered"][0]["message"])
        plan, changed = self.ready("Let open to credit be 1.\nLet total be 3 + $2.\n"
                                   'Say "{open to credit} {total}".\n')
        self.assertEqual(changed.splitlines()[2], 'Say "{credit welcome} {total}".')
        self.assertIn("total", plan["preview"]["uncovered"][0]["message"])

    def test_quoted_text_stays_and_its_fill_in_is_repaired(self):
        source = "Let open to credit (number) be 3.\nSay \"open to credit: {open to credit}\".\n"
        self.assertEqual(self.ready(source)[1],
                         "Let credit welcome (number) be 3.\nSay \"open to credit: {credit welcome}\".\n")

    def test_the_same_words_in_another_scope_stay(self):
        source = ("To greet a guest (text):\n  Let open to credit (number) be 1.\n  Say open to credit.\n"
                  "To thank a guest (text):\n  Let open to credit (number) be 2.\n  Say open to credit.\n"
                  "Say open to credit.\n")
        plan, changed = self.ready(source, 2)
        self.assertEqual([item["line"] for item in plan["edits"]], [2, 3])
        self.assertEqual([item["line"] for item in plan["left"]], [5, 6, 7])
        self.assertEqual(changed.splitlines()[3:], source.splitlines()[3:])

    def test_a_to_between_verb_roles_stays(self):
        source = ("To send a parcel (number) to a town (number):\n  Say the parcel + the town.\n"
                  "Let open be 1.\nLet credit be 2.\nLet open to credit (number) be 3.\n"
                  "Send open to credit.\nSay open to credit.\n")
        plan, changed = self.ready(source, 5, "late fee")
        self.assertEqual([item["line"] for item in plan["edits"]], [5, 7])
        self.assertEqual(changed.splitlines()[5], "Send open to credit.")

    def test_a_sentence_with_both_meanings_is_repaired_only_where_one_way_reads(self):
        source = ("To send a parcel (number) to a town (number):\n  Say the parcel + the town.\n"
                  "Let open to credit (number) be 3.\nSend open to credit to 4.\n")
        self.assertEqual(self.ready(source, 3, "late fee")[1].splitlines()[3], "Send late fee to 4.")

    def test_a_name_with_more_than_one_reserved_word(self):
        source = "Let the cost of travel to work (USD) be $3.\nSay the cost of travel to work.\n"
        plan, changed = self.ready(source, 1, "commute cost")
        self.assertEqual([item["text"] for item in plan["blocked"]], ["of", "to"])
        self.assertEqual(changed, "Let the commute cost (USD) be $3.\nSay the commute cost.\n")

    def test_an_unrelated_error_stays_and_does_not_stop_the_repair(self):
        plan, changed = self.ready("Say the ghost.\n" + CREDIT, 2)
        self.assertEqual([entry["line"] for entry in plan["preview"]["remaining"]], [1])
        self.assertEqual(len(errors(changed)), 1)

    def test_a_suggestion_is_marked_as_one(self):
        plan = plan_repair(CREDIT, 1)
        self.assertEqual((plan["candidate"], plan["candidate_from"], plan["automatic"]), ("open credit", "suggestion", False))
        self.assertEqual(plan_repair("Let to be 3.\n", 1)["status"], "needs a name")

    def test_places_are_exact_after_wide_letters_and_with_other_line_endings(self):
        source = 'Let open to credit (number) be 3.\r\nSay "é𝄞 {open to credit}".\r\n'
        self.assertEqual(self.ready(source)[1], source.replace("open to credit", "credit welcome"))

    def test_an_ordinary_rename_still_works(self):
        self.assertEqual(rename("Let the fee be 3.\nSay the fee.\n", "fee", "cost"), "Let the cost be 3.\nSay the cost.\n")
        with self.assertRaisesRegex(RenameRefused, "already in use"):
            rename("Let the fee be 3.\nLet the cost be 4.\nSay the fee + the cost.\n", "fee", "cost")


class Withheld(unittest.TestCase):
    def withheld(self, source, line, new, why):
        plan = plan_repair(source, line, new)
        self.assertEqual(plan["status"], "withheld")
        self.assertIn(why, plan["reason"])
        with self.assertRaises(RenameRefused):
            apply_plan(source, plan)

    def test_a_name_in_use(self):
        self.withheld("Let the fee be 2.\n" + CREDIT + "Say the fee.\n", 2, "fee", "already in use")

    def test_a_name_that_is_the_plural_of_a_kind(self):
        self.withheld("A shop has a till (USD).\n" + CREDIT, 2, "shops", "already in use")

    def test_another_reserved_word(self):
        self.withheld(CREDIT, 1, "ready for credit", '"for" already has a meaning')

    def test_a_name_declared_twice(self):
        self.withheld("Let open to credit be 1.\nLet open to credit be 2.\nSay open to credit.\n", 1, "late fee",
                      "again on line 2")

    def test_a_declaration_wrong_in_another_way_too(self):
        self.withheld("Let open to credit (number) be $3.\nSay open to credit.\n", 1, "late fee", "still refused")

    def test_a_line_without_a_refused_name(self):
        self.assertEqual(plan_repair("Say 1.\n", 1, "fee")["status"], "unavailable")


class Files(unittest.TestCase):
    def test_the_preview_and_the_linter_write_nothing_and_a_plan_fits_one_text_only(self):
        with tempfile.TemporaryDirectory() as folder:
            path, saved = Path(folder, "a.english"), Path(folder, "plan.json")
            path.write_text(CREDIT, encoding="utf-8")
            code, out, _ = run(str(path), "--repair-name", "1", "--new-name", "credit welcome", "--json")
            self.assertEqual((code, json.loads(out)["version"]), (0, 1))
            run(str(path), "--lint", "--group-causes")
            self.assertEqual(path.read_text(encoding="utf-8"), CREDIT)
            saved.write_text(out, encoding="utf-8")
            path.write_text(CREDIT + "Say 1.\n", encoding="utf-8")
            code, _, err = run(str(path), "--apply-plan", str(saved))
            self.assertEqual((code, path.read_text(encoding="utf-8")), (1, CREDIT + "Say 1.\n"))
            self.assertIn("has changed", err)
            path.write_text(CREDIT, encoding="utf-8")
            self.assertEqual(run(str(path), "--apply-plan", str(saved))[0], 0)
            self.assertEqual(path.read_text(encoding="utf-8"), CREDIT.replace("open to credit", "credit welcome"))

    def test_a_plan_changed_by_hand_is_refused(self):
        plan = plan_repair(CREDIT, 1, "credit welcome")
        plan["edits"].pop()
        with self.assertRaisesRegex(RenameRefused, "not the ones that were checked"):
            apply_plan(CREDIT, plan)


class Editor(unittest.TestCase):
    def setUp(self):
        self.server = Server()
        self.server.handle({"id": 1, "method": "initialize", "params": {"capabilities": {
            "workspace": {"workspaceEdit": {"documentChanges": True}}}}})
        self.uri = "file:///tmp/repair.english"
        self.server.handle({"method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": self.uri, "version": 7, "text": CREDIT}}})

    def ask(self, method, version=7, **more):
        return self.server.handle({"id": 2, "method": method, "params": {
            "textDocument": {"uri": self.uri, "version": version}, **more}})[-1]

    def test_the_editor_gets_the_same_preview_with_an_edit_for_one_version(self):
        at = {"line": 0, "character": 45}
        plan = self.ask("englishscript/repairName", position=at, newName="credit welcome")["result"]
        change = plan["edit"]["documentChanges"][0]
        self.assertEqual(change["textDocument"]["version"], 7)
        self.assertEqual([edit["range"]["start"] for edit in change["edits"]],
                         [{"line": 0, "character": 37}, {"line": 1, "character": 3}])
        self.assertEqual(self.ask("englishscript/repairName", 6, position=at)["error"]["code"], CONTENT_MODIFIED)

    def test_renaming_a_refused_name_repairs_it(self):
        at = {"line": 0, "character": 45}
        self.assertEqual(self.ask("textDocument/prepareRename", position=at)["result"]["placeholder"], "open to credit")
        edit = self.ask("textDocument/rename", position=at, newName="credit welcome")["result"]
        self.assertEqual(len(edit["documentChanges"][0]["edits"]), 2)
        self.assertIn("already has a meaning",
                      self.ask("textDocument/rename", position=at, newName="for me")["error"]["message"])

    def test_a_suggested_name_is_never_part_of_mend_all(self):
        self.server.handle({"method": "textDocument/didChange", "params": {
            "textDocument": {"uri": self.uri, "version": 8},
            "contentChanges": [{"text": CREDIT + "Say 1\nSay 2\n"}]}})
        everything = {"start": {"line": 0, "character": 0}, "end": {"line": 9, "character": 0}}
        actions = self.ask("textDocument/codeAction", 8, range=everything, context={"diagnostics": []})["result"]
        named = [action for action in actions if "open credit" in action["title"]]
        self.assertEqual([action["isPreferred"] for action in named], [False])
        everything = next(action for action in actions if action["title"].startswith("Mend all"))
        self.assertNotIn("open credit", json.dumps(everything["edit"]))


if __name__ == "__main__":
    unittest.main()
