import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import linter
from englishscript.__main__ import main
from englishscript._observer import ObservedCompiler
from englishscript._reading import MOST_ALTERNATIVES, describe, read_at
from englishscript.compiler import Compiler
from englishscript.server import CONTENT_MODIFIED, Server

BUDGET = ("To budget a surplus (USD), giving (USD):\n"
          "  The answer is the surplus.\n"
          "\n"
          "A shop has a budget headroom (USD).\n"
          "There is a shop called Mill whose budget headroom is $5.\n"
          "Let the headroom be $13.\n"
          "Let the limit be $0.\n"
          "Budget the headroom and set the limit to the result.\n"
          "Budget Mill's budget headroom and set the limit to the result.\n"
          "For each shop:\n"
          "  Say its budget headroom.\n"
          "Say the limit.\n")
RESERVE = ("A shop has a till (EUR).\n"
           "There is a shop called Mill whose till is €3.\n"
           "To reserve a fee (USD) for a duration (number) from a shop:\n"
           "  Say the fee.\n"
           "Reserve $8 for 3 from Mill.\n"
           "Reserve Mill's till for 3 from Mill.\n"
           "Reserve $8 for 3 with Mill.\n")


def phrase(result, text):
    return next(entry for entry in result["phrases"] if entry["text"].lower() == text.lower())


def opened(server, path, text, version=1):
    return server.handle({"method": "textDocument/didOpen", "params": {"textDocument": {
        "uri": path.as_uri(), "version": version, "text": text}}})


def ask(server, path, line, character, version=1):
    return server.handle({"id": 9, "method": "englishscript/readAt", "params": {
        "textDocument": {"uri": path.as_uri(), "version": version},
        "position": {"line": line, "character": character}}})[-1]


def started():
    server = Server()
    server.handle({"id": 1, "method": "initialize", "params": {"capabilities": {}}})
    return server


class Read(unittest.TestCase):
    def test_a_call_maps_its_verb_role_argument_and_result(self):
        result = read_at(BUDGET, 8)
        self.assertEqual(result["status"], "read")
        verb = phrase(result, "Budget")
        self.assertEqual((verb["as"], verb["declaration"]["id"], verb["declaration"]["line"]),
                         ("verb", "program#verb:budget(money)", 1))
        value = phrase(result, "the headroom")
        self.assertEqual((value["role"], value["unit"], value["declaration"]["line"]), ("surplus", "USD", 6))
        limit = phrase(result, "the limit")
        self.assertEqual((limit["writes"], limit["unit"], limit["declaration"]["line"]), (True, "USD", 7))
        answer = phrase(result, "the result")
        self.assertEqual((answer["as"], answer["unit"], answer["refers_to"]["text"]), ("result", "USD", "Budget"))
        self.assertEqual(result["roles"][0]["declaration"]["id"], "program#verb:budget(money)/role:surplus")

    def test_a_possessive_and_a_multiword_property_name_their_own_bindings(self):
        result = read_at(BUDGET, 9)
        shop, member = phrase(result, "Mill"), next(e for e in result["phrases"] if e["as"] == "property")
        self.assertEqual(shop["declaration"]["line"], 5)
        self.assertEqual((member["declaration"]["name"], member["declaration"]["of"], member["declaration"]["line"]),
                         ("budget headroom", "shop", 4))

    def test_a_pronoun_names_what_it_stands_for(self):
        said = phrase(read_at(BUDGET, 11), "its")
        self.assertEqual((said["as"], said["type"], said["declaration"]["line"]), ("pronoun", "shop", 10))

    def test_an_ambiguous_pronoun_gets_every_candidate_and_no_binding(self):
        source = ("A shop has a till (USD).\nThere is a shop called Mill whose till is $1.\n"
                  "To compare a shop with a rival (shop):\n  Say its till.\n")
        result = read_at(source, 4)
        self.assertEqual(result["status"], "refused")
        self.assertEqual(sorted(item["name"] for item in result["refusal"]["candidates"]), ["rival", "shop"])
        self.assertFalse([entry for entry in result["phrases"] if entry["as"] == "pronoun"])

    def test_a_name_needs_no_article_to_be_found(self):
        source = ('A mood is one of calm or very cross.\nLet the late fee be 3.\nIf late fee is 1:\n  Say "{late fee}".\n'
                  "Set late fee to late fee + 1.\nLet the temper be very cross.\n")
        for line, count in ((3, 1), (4, 1), (5, 2)):
            found = [entry for entry in read_at(source, line)["phrases"] if entry["text"] == "late fee"]
            self.assertEqual([entry["declaration"]["line"] for entry in found], [2] * count)
        self.assertEqual(phrase(read_at(source, 6), "very cross")["declaration"]["id"], "program#choice:mood/very cross")

    def test_property_names_after_whose_are_explained(self):
        result = read_at(BUDGET, 5)
        self.assertEqual(phrase(result, "budget headroom")["declaration"]["line"], 4)
        self.assertFalse([entry for entry in result["phrases"] if entry["as"] == "not explained"])

    def test_nothing_is_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            read_at('Say "ran".\n', 1)
        self.assertEqual(out.getvalue(), "")


class Refused(unittest.TestCase):
    def test_the_link_word_that_blocked_a_name_is_named(self):
        result = read_at('Ask "Credit?" and let open to credit (number) be the reply.\n', 1)
        self.assertEqual(result["status"], "refused")
        blocked = result["refusal"]["blocked"]
        self.assertEqual([(item["text"], item["column"]) for item in blocked], [("to", 28)])
        self.assertIn("links the roles of verbs", blocked[0]["why"])

    def test_a_wrong_currency_names_both_units(self):
        refusal = read_at(RESERVE, 6)["refusal"]
        self.assertEqual((refusal["expected"], refusal["supplied"]), ("USD", "EUR"))

    def test_missing_indentation_points_to_the_parent_block(self):
        source = "Let the fee be 1.\nIf the fee is 1:\nSay 2.\n"
        for line in (2, 3):
            layout = read_at(source, line)["layout"]
            self.assertEqual((layout["parent"]["line"], layout["expected_column"]), (2, 3))

    def test_an_earlier_malformed_sentence_does_not_hide_a_later_one(self):
        result = read_at("Lett the ghost bee.\n" + BUDGET, 9)
        self.assertEqual(result["status"], "read")
        self.assertEqual(phrase(result, "the headroom")["declaration"]["line"], 7)

    def test_a_line_in_a_refused_block_says_which_sentence_was_refused(self):
        result = read_at("If the ghost is 1:\n  Say 2.\n", 2)
        self.assertEqual((result["status"], result["phrases"]), ("not read", []))
        self.assertIn("line 1", result["reason"])

    def test_a_shortened_list_of_alternatives_states_its_limit(self):
        names = ["", " with a label (text)", " from a start (number)", " for a cost (USD)", " into a slot (number)"]
        source = "".join(f"To draw a size (number){name}:\n  Say 1.\n" for name in names) + "Draw 3 with 4.\n"
        others = read_at(source, 11)["alternatives"]
        self.assertEqual((len(others["shown"]), others["limit"]), (MOST_ALTERNATIVES, MOST_ALTERNATIVES))
        self.assertGreater(others["not_shown"], 0)
        self.assertTrue(all(item["hypothetical"] and item["reason"] for item in others["shown"]))
        self.assertIn(f"{MOST_ALTERNATIVES} is the most shown", describe(read_at(source, 11)))

    def test_no_alternative_is_invented(self):
        self.assertEqual(read_at("Say the ghost.\n", 1)["alternatives"]["not_shown"], 0)


class Places(unittest.TestCase):
    ACCENTS = 'Let the café fund be $4.\nSay "é𝄞 {the café fund}".\n'

    def test_command_line_columns_count_characters(self):
        found = phrase(read_at(self.ACCENTS, 2, 12), "the café fund")
        self.assertEqual((found["column"], found["width"]), (10, 13))
        result = read_at(self.ACCENTS, 2, 12)
        self.assertEqual(result["phrases"][result["at_cursor"]]["text"], "the café fund")

    def test_editor_ranges_use_the_agreed_encoding(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "a.english")
            server = started()
            opened(server, path, self.ACCENTS)
            result = ask(server, path, 1, 12)["result"]
            self.assertEqual(result["phrases"][result["at_cursor"]]["range"],
                             {"start": {"line": 1, "character": 10}, "end": {"line": 1, "character": 23}})

    def test_an_imported_verb_is_found_in_its_own_file(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "bills.english").write_text("To settle a fee (USD):\n  Say the fee.\n", encoding="utf-8")
            result = read_at("Use the bills chapter.\nSettle $3.\n", 2, None, Path(folder), "main.english")
            declared = phrase(result, "Settle")["declaration"]
            self.assertEqual((Path(declared["file"]).name, declared["line"]), ("bills.english", 1))

    def test_the_editor_reads_an_unsaved_chapter_and_refuses_an_old_version(self):
        with tempfile.TemporaryDirectory() as folder:
            book, chapter = Path(folder, "main.english"), Path(folder, "bills.english")
            chapter.write_text("To settle a fee (USD):\n  Say the fee.\n", encoding="utf-8")
            server = started()
            opened(server, chapter, "\nTo settle a bill (EUR):\n  Say the bill.\n")
            opened(server, book, "Use the bills chapter.\nSettle €3.\n", 4)
            result = ask(server, book, 1, 2, 4)["result"]
            self.assertEqual((result["status"], result["documentVersion"]), ("read", 4))
            self.assertEqual(phrase(result, "Settle")["declaration"]["line"], 2)
            self.assertEqual(phrase(result, "€3")["role"], "bill")
            self.assertEqual(ask(server, book, 1, 2, 3)["error"]["code"], CONTENT_MODIFIED)

    def test_the_command_prints_the_same_answer_as_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "desk.english")
            path.write_text(BUDGET, encoding="utf-8")
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = main([str(path), "--read-at", "8:3", "--json"])
            said = json.loads(out.getvalue())
            self.assertEqual((code, said["format"], said["version"]), (0, "englishscript-reading", 1))
            self.assertEqual(said["phrases"], read_at(BUDGET, 8, 3, Path(folder), str(path))["phrases"])

    def test_a_sentence_from_a_structured_form_is_shown_as_written(self):
        source = ("A shop has a till (USD).\nThere is a shop called Mill whose till is $1.\n"
                  "For each shop:\n  Say:\n    - its till\n    - 4\n")
        rows = source.splitlines()
        for number in range(1, len(rows) + 1):
            for entry in read_at(source, number)["phrases"]:
                row = rows[entry["line"] - 1]
                self.assertEqual(row[entry["column"] - 1:entry["column"] - 1 + entry["width"]], entry["text"])


class NothingChanges(unittest.TestCase):
    def test_watching_changes_no_decision_and_no_message(self):
        class Plain(Compiler):
            def check_promises(self, *args, **more):
                return []

        here = Path(__file__).resolve().parent.parent / "examples"
        sources = [BUDGET, RESERVE, *((here / name).read_text(encoding="utf-8")
                                      for name in ("sorting.english", "caesar.english", "state_machine.english"))]
        for source in sources:
            plain, watched = Plain(here, None), ObservedCompiler(here, None)
            with self.subTest(source[:40]):
                one, _ = linter.examine(source, here, None, None, plain)
                two, _ = linter.examine(source, here, None, None, watched)
                self.assertEqual([p.as_dict() for p in one], [p.as_dict() for p in two])
                self.assertEqual(plain.notes, watched.notes)

    def test_a_sentence_read_as_another_names_only_words_that_are_written(self):
        source = ('Let waiting be an empty queue of text.\n'
                  'Add "Ada" to the back of waiting.\n'
                  'Take the first of waiting as person.\n'
                  'Let nums be a list of 1 and 2.\n'
                  'Let spare be an empty list of numbers.\n'
                  'Add each of nums to spare.\n'
                  'Remove each of nums from spare.\n')
        rows = source.splitlines()
        for line, named in ((3, {"waiting", "person"}), (6, {"nums", "spare"}), (7, {"nums", "spare"})):
            with self.subTest(rows[line - 1]):
                found = read_at(source, line)
                self.assertEqual(found["status"], "read")
                for phrase in found["phrases"]:
                    start = phrase["column"] - 1
                    self.assertEqual(rows[line - 1][start:start + phrase["width"]], phrase["text"])
                self.assertEqual(named, {p["text"] for p in found["phrases"] if p["as"] not in ("grammar",
                                                                                                "not explained")})

    def test_the_ordinary_linter_uses_no_observer(self):
        with mock.patch("englishscript._observer.Observer.__init__", side_effect=AssertionError):
            self.assertEqual(linter.lint("Say 1.\n"), [])


if __name__ == "__main__":
    unittest.main()
