import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _context, _paired
from englishscript.__main__ import main
from englishscript.server import Server

BOOKS = '''A shop has a reserve (money).
There is a shop called Corner whose reserve is $100.
A shop's reserve is never less than $0.

To settle a shop:
  Subtract $1 from the shop's reserve.
'''
DESK = '''Use the books chapter.
A claim has a status (text).
A claim is approved when its status is "approved".
There is a claim called First whose status is "new".

To approve refund for a claim:
  Set the claim's status to "approved".

Whenever a claim becomes approved:
  Settle Corner.

Approve refund for First.
'''
GOLDEN = '''approve refund  [program/verb/approve refund(for:claim)]

What it sets off:
  changes the claim's status  (line 7, desk.english)
    is read by whether the claim is approved  (line 3, desk.english)
      triggers Whenever a claim becomes approved  (line 9, desk.english)
        calls settle  (line 10, desk.english)
          changes the shop's reserve  (line 6, books.english)
            is checked by A shop's reserve is never less than $0  (line 3, books.english)
            is read by settle  (line 6, books.english), shown above

What can set it off or feed it:
  is called by Approve refund for First  (line 12, desk.english)

These affect one another:
  chapter:books/property/shop.reserve, chapter:books/verb/settle(_:shop)'''
RULE = "chapter:books/rule/a shop's reserve is never less than $0"


class Desk(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name).resolve()
        (self.folder / "books.english").write_text(BOOKS, encoding="utf-8")
        (self.folder / "desk.english").write_text(DESK, encoding="utf-8")

    def ask(self, asked, source=DESK, **wanted):
        return _context.context(source, asked, folder=self.folder, name="desk.english", **wanted)

    def test_a_write_reaches_a_rule_in_another_chapter_and_back(self):
        result = self.ask("approve refund")
        self.assertEqual(_context.written(result), GOLDEN)
        self.assertTrue(result["complete"])
        back = self.ask(RULE, direction="reverse")
        self.assertEqual({(e["from"].split("/")[-1], e["type"], e["to"].split("/")[-1]) for e in back["edges"]}, {
            ("shop.reserve", "checks", "a shop's reserve is never less than $0"),
            ("settle(_:shop)", "writes", "shop.reserve"),
            ("shop.reserve", "reads", "settle(_:shop)"),
            ("whenever a claim becomes approved", "calls", "settle(_:shop)"),
            ("claim.approved", "triggers", "whenever a claim becomes approved"),
            ("claim.status", "reads", "claim.approved"),
            ("approve refund(for:claim)", "writes", "claim.status"),
            ("approve refund for first", "calls", "approve refund(for:claim)")})

    def test_two_chapters_given_the_same_alias_stay_apart(self):
        for name, said in (("flat", "flat"), ("tiered", "tiered")):
            (self.folder / f"{name}.english").write_text(f'To quote an amount (money):\n  Say "{said}".\n',
                                                         encoding="utf-8")
        (self.folder / "billing.english").write_text(
            "Use the tiered chapter as Rates.\n\nTo bill an amount (money):\n  In Rates, quote the amount.\n",
            encoding="utf-8")
        source = "Use the flat chapter as Rates.\nUse the billing chapter.\nIn Rates, quote $1.\nBill $2.\n"
        with self.assertRaisesRegex(ValueError, r"chapter:flat/verb/quote.*chapter:tiered/verb/quote"):
            self.ask("quote", source)
        for chapter, caller in (("flat", "program/start/in rates, quote $1"),
                                ("tiered", "chapter:billing/verb/bill(_:money)")):
            found = self.ask(f"chapter:{chapter}/verb/quote(_:money)", source, direction="reverse", depth=1)
            self.assertEqual([e["from"] for e in found["edges"]], [caller])

    def test_the_data_is_versioned_and_each_edge_has_its_sentence(self):
        result = self.ask("approve refund", direction="forward", depth=1)
        self.assertEqual(json.loads(json.dumps(result)), result)
        self.assertEqual((result["format"], result["version"], result["complete"]), ("englishscript.context", 1, False))
        self.assertEqual(result["edges"], [{
            "from": "program/verb/approve refund(for:claim)", "to": "program/property/claim.status", "type": "writes",
            "certain": True, "at": {"file": "desk.english", "line": 7, "column": 3}}])
        self.assertEqual([gap["reason"] for gap in result["gaps"]], ["the walk stopped 1 steps out"])

    def test_a_note_moves_places_and_no_identity_and_a_rename_is_told(self):
        before = self.ask("approve refund")
        noted = self.ask("approve refund", "# A note.\n\n" + DESK)
        self.assertEqual(noted["declarations"], before["declarations"])
        self.assertEqual([e["at"]["line"] for e in noted["edges"] if e["type"] == "writes"
                          and e["at"]["file"] == "desk.english"], [9])
        renamed = DESK.replace("approve refund", "grant refund").replace("Approve refund", "Grant refund")
        changes = self.ask("grant refund", renamed, since=before)["changes"]
        self.assertIn("program/verb/approve refund(for:claim)", changes["removed"])
        self.assertIn("program/verb/grant refund(for:claim)", changes["added"])
        with self.assertRaisesRegex(ValueError, "was removed or renamed"):
            self.ask("approve refund", renamed, since=before)

    def test_the_command_line_and_the_editor_give_the_same_result(self):
        saved = self.folder / "before.json"
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main([str(self.folder / "desk.english"), "--context", "approve refund", "--json"])
        self.assertEqual(code, 0)
        saved.write_text(out.getvalue(), encoding="utf-8")
        printed = json.loads(out.getvalue())
        server = Server()
        uri = (self.folder / "desk.english").as_uri()
        server.handle({"id": 1, "method": "initialize", "params": {}})
        server.handle({"method": "textDocument/didOpen",
                       "params": {"textDocument": {"uri": uri, "version": 3, "text": DESK}}})
        found = server.handle({"id": 2, "method": "englishscript/context", "params": {
            "textDocument": {"uri": uri}, "position": {"line": 6, "character": 4}}})[-1]["result"]
        self.assertEqual(found.pop("documentVersion"), 3)
        for key in ("start", "complete", "declarations"):
            self.assertEqual(found[key], printed[key])
        self.assertEqual([(e["from"], e["to"], e["type"]) for e in found["edges"]],
                         [(e["from"], e["to"], e["type"]) for e in printed["edges"]])


class Telling(unittest.TestCase):
    def ask(self, source, asked, **wanted):
        return _context.context("EnglishScript 1.41.\n" + source, asked, **wanted)

    def test_two_shapes_of_a_verb_and_a_pair_that_call_each_other(self):
        source = ('To greet a guest (text):\n  Say the guest.\n'
                  'To greet with a word (text):\n  Say the word.\n'
                  'To ping a count (number):\n  If the count is more than 0:\n    Pong the count - 1.\n'
                  'To pong a count (number):\n  Ping the count.\n'
                  'Ping 2.\n')
        with self.assertRaisesRegex(ValueError, r"names 2 things.*greet\(_:text\).*greet\(with:text\)"):
            self.ask(source, "greet")
        result = self.ask(source, "ping")
        ids = [node["id"] for node in result["nodes"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(["program/verb/ping(_:number)", "program/verb/pong(_:number)"], result["groups"])

    def test_what_cannot_be_followed_is_said_to_be_incomplete(self):
        source = ('A tally has a count (number).\nThere is a tally called Days whose count is 0.\n'
                  'To mark a tally:\n  Add 1 to the tally\'s count.\n'
                  'To run a job (verb taking (tally)):\n  Perform the job with Days.\n'
                  'Let act be the verb mark.\nRun act.\n')
        result = self.ask(source, "run")
        self.assertFalse(result["complete"])
        self.assertIn("which one is not followed", " ".join(gap["reason"] for gap in result["gaps"]))
        self.assertIn(("may call", False), {(e["type"], e["certain"]) for e in result["edges"]})
        self.assertIn("INCOMPLETE", _context.written(result))

    def test_nothing_private_is_shown_and_nothing_is_run(self):
        source = ('A patient has a ward (text), a private code (text) and a private copy (text).\n'
                  'There is a patient called Ann whose ward is "A", whose code is "XK-4417" and whose copy is "".\n'
                  'A patient\'s ward is never "XK-4417".\n'
                  'To move a patient:\n  Changing only the patient\'s code may never change the patient\'s ward.\n'
                  '  Set the patient\'s copy to the patient\'s code.\n'
                  'Move Ann.\n')
        said = io.StringIO()
        with mock.patch.object(_paired, "_search", side_effect=AssertionError("a pair was run")), \
                contextlib.redirect_stdout(said):
            code, ward = self.ask(source, "a patient's code"), self.ask(source, "a patient's ward")
        shown = json.dumps([code, ward]) + _context.written(code) + _context.written(ward)
        self.assertNotIn("XK-4417", shown + said.getvalue())
        self.assertIn('A patient\'s ward is never "(private)"', [node["name"] for node in ward["nodes"]])

    def test_an_unknown_name(self):
        with self.assertRaisesRegex(ValueError, 'Nothing in this program is called "nothing here"'):
            self.ask('Say "x".\n', "nothing here")
        out = io.StringIO()
        with contextlib.redirect_stderr(out), self.assertRaises(SystemExit):
            main(["desk.english", "--direction", "both"])
        self.assertIn("--direction goes with --context", out.getvalue())


if __name__ == "__main__":
    unittest.main()
