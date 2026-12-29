import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import lint
from englishscript.__main__ import main
from englishscript._reading import read_at
from englishscript._scope_at import describe, scope_at
from englishscript.server import CONTENT_MODIFIED, Server

BRANCHES = ("An order has a cost (USD) and an owner (text, if any).\n"
            "There is an order called First whose cost is $5.\n"
            "Let the note (text, if any) be nothing.\n"
            "To check the desk:\n"
            "  Set the note to nothing.\n"
            "To review a picked order (order, if any):\n"
            "  If the picked order is not nothing:\n"
            "    Let the café fee be $4.\n"
            "    Say the café fee.\n"
            "\n"
            "  Otherwise:\n"
            "    Say 1.\n"
            "  Say 2.\n"
            "  If the picked order is nothing:\n"
            "    Stop.\n"
            "  Say the picked order's cost.\n"
            "Review First.\n"
            "If the note is not nothing:\n"
            "  Say the note.\n"
            "  Check the desk.\n"
            "  Say 3.\n"
            "If the note is not nothing:\n"
            "  Set the note to nothing.\n"
            "  Say 4.\n"
            "If First has an owner:\n"
            "  Say First's owner.\n"
            "Say 5.\n")
MODES = ("Let the balance be $100.\n"
         "To work out the double (USD) of a fee (USD):\n"
         "  Let the working be the fee * 2.\n"
         "  The answer is the working.\n"
         "Imagine ideal (USD):\n"
         "  Subtract $40 from the balance.\n"
         "  The answer is the double of the balance.\n"
         "Wish for changes:\n"
         "  Propose planned for the balance with weight 1.\n"
         "  Require planned is at least $7.\n"
         "Say planned.\n")


def binding(result, name):
    return next(item for item in result["bindings"] if item["name"] == name)


def names(result):
    return {item["name"] for item in result["bindings"]}


class Facts(unittest.TestCase):
    def known(self, line, name, source=BRANCHES):
        found = binding(scope_at(source, line), name)
        because = found["because"]
        return found["present"], found["certainty"], because and because["line"]

    def test_the_program_itself_is_sound(self):
        self.assertEqual([p.message for p in lint(BRANCHES) + lint(MODES) if p.kind == "error"], [])

    def test_a_guard_holds_in_its_own_branch_only(self):
        self.assertEqual(self.known(8, "picked order"), ("present", "checked on this path", 7))
        self.assertEqual(self.known(12, "picked order"), ("may be nothing", "unknown", None))
        self.assertEqual(self.known(13, "picked order"), ("may be nothing", "unknown", None))

    def test_a_guard_that_stops_holds_afterwards(self):
        self.assertEqual(self.known(16, "picked order"), ("present", "checked on this path", 14))

    def test_a_call_or_a_write_ends_a_fact(self):
        self.assertEqual(self.known(20, "note")[0], "present")
        self.assertEqual(self.known(21, "note")[0], "may be nothing")
        self.assertEqual(self.known(23, "note")[0], "present")
        self.assertEqual(self.known(24, "note")[0], "may be nothing")

    def test_a_fact_about_a_property_names_its_guard(self):
        fact, = scope_at(BRANCHES, 26)["facts"]
        self.assertEqual((fact["about"], fact["fact"], fact["because"]["line"]), ("First's owner", "present", 25))
        self.assertEqual(scope_at(BRANCHES, 27)["facts"], [])

    def test_a_value_that_was_just_given_is_inferred(self):
        source = "Let the fee (number, if any) be 3.\nTo greet:\n  Say 1.\nSay the fee.\n"
        self.assertEqual(self.known(4, "fee", source), ("present", "inferred", 1))

    def test_names_of_another_branch_are_not_shown(self):
        self.assertIn("café fee", names(scope_at(BRANCHES, 9)))
        self.assertNotIn("café fee", names(scope_at(BRANCHES, 12)))
        self.assertNotIn("picked order", names(scope_at(BRANCHES, 27)))


class Restrictions(unittest.TestCase):
    def kinds(self, line, source=MODES):
        found = scope_at(source, line)
        return found, {item["what"]: item["because"]["line"] for item in found["restrictions"]}

    def refused(self, line, sentence):
        rows = MODES.splitlines()
        rows.insert(line - 1, sentence)
        return any(problem.line == line for problem in lint("\n".join(rows) + "\n") if problem.kind == "error")

    def test_a_pure_calculation(self):
        found, kinds = self.kinds(4)
        self.assertEqual(kinds, {"pure": 2})
        self.assertTrue(binding(found, "balance")["writes"].startswith("refused"))
        self.assertEqual(binding(found, "working")["writes"], "allowed")
        self.assertTrue(self.refused(4, "  Set the balance to $3."))
        self.assertFalse(self.refused(4, "  Set the working to $3."))

    def test_an_imagined_world(self):
        found, kinds = self.kinds(7)
        self.assertEqual(kinds, {"imagined": 5, "imagined effects": 5})
        self.assertEqual(binding(found, "balance")["writes"], "changes an imagined copy only")
        self.assertFalse(self.refused(7, "  Set the balance to $3."))
        self.assertTrue(self.refused(7, "  Wait for 3 seconds."))
        self.assertTrue(binding(scope_at(MODES, 8), "ideal")["hypothetical"])

    def test_a_proposal(self):
        found, kinds = self.kinds(10)
        self.assertEqual((found["status"], kinds), ("known", {"proposal": 8}))
        self.assertIn("proposal only", binding(found, "planned")["writes"])
        self.assertEqual(binding(found, "planned")["declaration"]["line"], 9)
        self.assertTrue(self.refused(10, "  Set the balance to $3."))

    def test_a_verb_that_promises_what_it_changes(self):
        source = ("Let the fee be 1.\nTo tidy:\n  This verb changes nothing.\n  Say the fee.\nTidy.\n")
        self.assertEqual(self.kinds(4, source)[1], {"changes only": 3})

    def test_the_open_program_has_none(self):
        self.assertEqual(self.kinds(11)[1], {})


class Names(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.folder = Path(held.name)
        for name, unit in (("alpha", "USD"), ("beta", "EUR")):
            Path(self.folder, f"{name}.english").write_text(
                f"Let the total ({unit}) be {'$' if unit == 'USD' else '€'}3.\nA crate has a size (number).\n", encoding="utf-8")

    def test_an_alias_says_whose_name_it_is(self):
        source = "Use the alpha chapter as Alpha.\nUse the beta chapter as Beta.\nSay Alpha's total.\nSay Beta's total.\n"
        found = scope_at(source, 3, None, self.folder, "main.english")
        self.assertEqual([(item["alias"], item["chapter"], item["because"]["line"]) for item in found["chapters"]],
                         [("alpha", "alpha", 1), ("beta", "beta", 2)])
        crates = {item["said_as"]: item["declaration"]["file"] for item in found["names"] if item["what"] == "kind"}
        self.assertEqual(crates, {"Alpha's crate": "alpha.english", "Beta's crate": "beta.english"})
        totals = {item["said_as"]: (item["type"], item["declaration"]["file"]) for item in found["names"]
                  if item["name"] == "total"}
        self.assertEqual(totals, {"Alpha's total": ("USD", "alpha.english"), "Beta's total": ("EUR", "beta.english")})

    def test_a_missing_chapter_is_a_gap(self):
        gap, = scope_at("Use the gamma chapter.\nSay 1.\n", 2, None, self.folder, "main.english")["gaps"]
        self.assertEqual((gap["what"], gap["line"]), ("missing chapter or library", 1))

    def test_a_refused_name_is_a_gap_and_the_rest_is_still_known(self):
        found = scope_at("Let open to credit be 3.\nLet the fee be 1.\n\nSay the fee.\n", 3)
        self.assertEqual((found["status"], names(found)), ("known", {"fee"}))
        self.assertEqual([gap["line"] for gap in found["gaps"]], [1])

    def test_a_refused_block_gives_the_last_reliable_scope(self):
        found = scope_at("Let the fee be 1.\nIf the ghost is 1:\n  Say the fee.\n\nSay 2.\n", 3)
        self.assertEqual((found["status"], names(found)), ("last reliable", {"fee"}))
        self.assertEqual(found["untrusted"], {"from": 2, "to": 3})
        self.assertIn("line 2", describe(found).lower())

    def test_a_verb_defined_later_cannot_be_used_yet(self):
        source = "Say 1.\nTo greet:\n  Say 2.\nGreet.\n"
        self.assertEqual([[item["usable"] for item in scope_at(source, line)["names"]] for line in (1, 4)], [[False], [True]])


class Places(unittest.TestCase):
    def test_a_blank_line_takes_its_depth_from_the_cursor(self):
        source = "Let the fee be 1.\nIf the fee is 1:\n  Let the inner be 2.\n  Say the inner.\n\nSay 3.\n"
        self.assertEqual(scope_at(source, 5, 3)["indent"], 2)
        self.assertIn("inner", names(scope_at(source, 5, 3)))
        self.assertNotIn("inner", names(scope_at(source, 5, 1)))
        self.assertIn("inner", names(scope_at(source.replace("Say 3", "  Say 3"), 5, 1)))

    def test_an_empty_program_and_a_line_past_the_end(self):
        self.assertEqual((scope_at("", 1)["status"], scope_at("Let x be 1.", 90)["status"]), ("known", "known"))

    def test_the_command_and_the_editor_agree_and_nothing_runs(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "desk.english")
            path.write_text(BRANCHES, encoding="utf-8")
            server = Server()
            server.handle({"id": 1, "method": "initialize", "params": {"capabilities": {}}})
            where = {"uri": path.as_uri(), "version": 1}
            server.handle({"method": "textDocument/didOpen", "params": {"textDocument": {**where, "text": BRANCHES}}})

            def ask(line, character, version=1):
                return server.handle({"id": 2, "method": "englishscript/scopeAt", "params": {
                    "textDocument": {**where, "version": version}, "position": {"line": line, "character": character}}})[-1]

            for line, character in ((9, 0), (8, 6)):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), mock.patch("englishscript.compiler.Program.run",
                                                                 side_effect=AssertionError):
                    self.assertEqual(main([str(path), "--scope-at", f"{line + 1}:{character + 1}", "--json"]), 0)
                    said = json.loads(out.getvalue())
                    answer = ask(line, character)["result"]
                self.assertEqual("café fee" in names(said), line == 8)
                self.assertEqual([(b["name"], b["present"], b["declaration"]["id"]) for b in said["bindings"]],
                                 [(b["name"], b["present"], b["declaration"]["id"]) for b in answer["bindings"]])
                self.assertEqual(said["revision"], answer["revision"])
            server.handle({"method": "textDocument/didChange", "params": {
                "textDocument": {**where, "version": 2}, "contentChanges": [{"text": "Let the late fee be 1.\n\n"}]}})
            self.assertEqual(ask(1, 0)["error"]["code"], CONTENT_MODIFIED)
            self.assertEqual(names(ask(1, 0, 2)["result"]), {"late fee"})

    def test_a_program_refused_as_a_whole_says_why(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "project.english").write_text(
                "Project Desk.\nVersion 1.0.0.\nRequires EnglishScript 1.13.0 or later.\n\nSection Programs.\n\n"
                "The main program is Main.\n\nSection Dependencies.\n\nUse the Page library.\n", encoding="utf-8")
            Path(folder, "dependencies.lock").write_text('{"format": 1, "libraries": []}', encoding="utf-8")
            source = "Use structured English.\nLet the fee be $4.\nSay the fee.\n"
            path = Path(folder, "main.english")
            path.write_text(source, encoding="utf-8")
            for found in (scope_at(source, 3, None, folder, str(path)), read_at(source, 3, None, folder, str(path))):
                self.assertIn(found["status"], ("unavailable", "not read"))
                self.assertIn("The whole program was refused", found["reason"])
                self.assertIn("The dependencies.lock file is out of date", found["reason"])


if __name__ == "__main__":
    unittest.main()
