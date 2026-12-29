import json
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _trials
from englishscript._completion import _Position, check, complete, with_sentence
from englishscript._trials import Checkpoint, Recompile
from englishscript.compiler import compile_source
from englishscript.lexer import EnglishError
from englishscript.server import Server

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
WORLD = ('A dragon has an age (number).\n'
         'A dragon is ancient when its age is at least 500.\n'
         'There is a dragon called Smaug whose age is 771.\n'
         'Let the total be 0.\n'
         'Let the motto be "hi".\n')
AT = len(WORLD.split("\n"))
BUDGET = {"seconds": 600, "compiles": 900}


BANK = ('An account has a balance (money), a reason (text) and a refund (money, if any).\n'
        'There is an account called Atlas whose balance is $10 and whose reason is "late".\n'
        'Let the approved amount be $5.\n'
        'Let the note be "ok".\n'
        'To charge an account by an amount (money):\n'
        "  Subtract the amount from the account's balance.\n"
        'To peek:\n'
        '  Let the secret amount be $3.\n'
        '  Say the secret amount.\n')
END = len(BANK.split("\n"))


def texts(found):
    return [entry["text"] for entry in found["suggestions"]]


class CompletionCase(unittest.TestCase):
    def assert_all_compile(self, source, found, folder=None, name=None):
        row = source.split("\n")[found["line"] - 1]
        for entry in found["suggestions"]:
            written = row[:entry["replace"]["start"] - 1] + entry["insert"]
            self.assertTrue(entry["lines"][0].startswith(written), (written, entry["lines"][0]))
            program = with_sentence(source, found["line"], entry["lines"], found["skipped_lines"])
            compile_source(program, folder, name)


class Continuations(CompletionCase):
    def test_a_value_slot_names_what_fits_it(self):
        source = WORLD + "Set the total to "
        found = complete(source, AT, **BUDGET)
        self.assert_all_compile(source, found)
        self.assertIn("7", texts(found))
        self.assertIn("total", texts(found))
        self.assertNotIn('"a"', texts(found))
        self.assertNotIn("motto", texts(found))

    def test_names_that_can_be_changed(self):
        source = WORLD + "Add 1 to the "
        found = complete(source, AT, **BUDGET)
        self.assert_all_compile(source, found)
        self.assertIn("total", texts(found))
        self.assertNotIn("motto", texts(found))
        self.assertNotIn("ancient", texts(found))

    def test_properties_after_a_possessive(self):
        source = WORLD + "Say Smaug's "
        found = complete(source, AT, **BUDGET)
        self.assert_all_compile(source, found)
        self.assertEqual(sorted(texts(found)), ["age", "name"])

    def test_a_word_begun_filters_the_suggestions(self):
        source = WORLD + "Set the total to tot"
        found = complete(source, AT, **BUDGET)
        self.assert_all_compile(source, found)
        self.assertEqual(found["partial"], "tot")
        self.assertEqual(texts(found), ["total"])

    def test_a_sentence_that_may_end_here(self):
        found = complete(WORLD + "Say the total", AT, len("Say the total") + 1, **BUDGET)
        self.assertEqual(found["suggestions"] and found["partial"], "total")
        self.assertEqual(complete(WORLD + "Say the total ", AT, **BUDGET)["can_end"], ".")

    def test_nothing_inside_quotes_or_comments(self):
        for tail in ('Say "Hello ', "Say 1. # a comment "):
            self.assertEqual(complete(WORLD + tail, AT)["suggestions"], [], tail)

    def test_another_mistaken_sentence_is_set_aside(self):
        source = WORLD + "Say the nonsense of nowhere.\nSay Smaug's "
        found = complete(source, AT + 1, **BUDGET)
        self.assertEqual(found["skipped_lines"], [AT])
        self.assert_all_compile(source, found)
        self.assertIn("age", texts(found))

    def test_examples(self):
        for file, sentence_start, typed in (("fizzbuzz.english", "Say ", 1), ("bank.english", "Say ", 1),
                                            ("hello.english", "Say ", 1)):
            path = EXAMPLES / file
            source = path.read_text(encoding="utf-8")
            rows = source.split("\n")
            number = next(i for i, row in enumerate(rows) if row.strip().startswith(sentence_start)) + 1
            column = len(rows[number - 1]) - len(rows[number - 1].lstrip()) + len(sentence_start) + typed
            found = complete(source, number, column - 1, folder=EXAMPLES, name=str(path), seconds=600, compiles=300)
            self.assertIsNone(found["error"], file)
            self.assertTrue(found["suggestions"], file)
            self.assert_all_compile(source, found, EXAMPLES, str(path))


class Entries(CompletionCase):
    def test_the_command_line_answers_in_json(self):
        path = EXAMPLES / "hello.english"
        done = subprocess.run([sys.executable, "-m", "englishscript", str(path), "--continue-at", "99", "--json"],
                              cwd=ROOT, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("suggestions", json.loads(done.stdout))

    def test_the_editor_uses_the_same_core_when_asked(self):
        server = Server(log=lambda message: None)
        server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"capabilities": {}, "initializationOptions": {"checkedCompletion": True}}})
        server.handle({"jsonrpc": "2.0", "method": "textDocument/didOpen",
                       "params": {"textDocument": {"uri": "untitled:a", "text": WORLD + "Say Smaug's "}}})
        answer = list(server.handle({"jsonrpc": "2.0", "id": 2, "method": "textDocument/completion", "params": {
            "textDocument": {"uri": "untitled:a"}, "position": {"line": AT - 1, "character": 12}}}))
        items = answer[-1]["result"]
        self.assertTrue(items)
        for item in items:
            compile_source(WORLD + item["detail"])


class MoneyFields(CompletionCase):
    def test_a_money_field_is_offered_money_that_is_in_view(self):
        source = BANK + "Set Atlas's balance to "
        found = complete(source, END, **BUDGET)
        self.assert_all_compile(source, found)
        offered = texts(found)
        for wanted in ("approved amount", "$1", "Atlas"):
            self.assertIn(wanted, offered)
        for unwanted in ('"a"', "note", "secret amount", "refund"):
            self.assertNotIn(unwanted, offered)
        self.assertEqual(texts(complete(BANK + "Set Atlas's balance to Atlas's ", END, **BUDGET)), ["balance"])

    def test_what_does_not_fit_yet_gives_the_reason_without_calling_it_invalid(self):
        for written, reason in (("Set Atlas's balance to the note", "money"),
                                ("Set Atlas's balance to Atlas's refund", "may be nothing"),
                                ("Set Atlas's balance to the secret amount", "lasts only until that block ends")):
            answer = check(BANK, END, 1, written, seconds=600)
            self.assertEqual(answer["status"], "unsupported", written)
            self.assertIn(reason, answer["explanation"], written)
        compile_source(BANK + "Set Atlas's balance to Atlas's refund or else $0.\n")


class Ranges(CompletionCase):
    def test_a_name_of_several_words_begun(self):
        found = complete(BANK + "Set Atlas's balance to the approved am", END, **BUDGET)
        self.assertEqual(texts(found), ["amount"])
        self.assertEqual(found["replace"], {"line": END, "start": 37, "end": 39})

    def test_a_role_of_several_words_begun(self):
        source = ('An account has a balance (money).\n'
                  'To charge an account by a late fee (money):\n'
                  "  Say the late f")
        found = complete(source, 3, **BUDGET)
        self.assertEqual(texts(found), ["fee"])
        self.assertEqual(found["replace"], {"line": 3, "start": 16, "end": 17})
        self.assert_all_compile(source, found)

    def test_a_name_in_another_alphabet(self):
        source = 'A dragon has an age (number).\nThere is a dragon called Fáfnir whose age is 9.\nSay the age of Fá'
        found = complete(source, 3, **BUDGET)
        self.assertEqual(texts(found), ["Fáfnir"])
        self.assertEqual(found["replace"], {"line": 3, "start": 16, "end": 18})
        self.assert_all_compile(source, found)

    def test_a_pronoun_with_nothing_to_refer_to(self):
        found = complete(BANK + "Say its ", END, **BUDGET)
        self.assertEqual((found["status"], found["suggestions"], found["refused_at"]), ("invalid", [], 5))
        self.assertIn('"its" doesn\'t refer to anything here', found["explanation"])


class Statuses(CompletionCase):
    def test_the_four_answers(self):
        for written, status in (("Set Atlas's balance to ", "incomplete"),
                                ("Set Atlas's balance to the approved amount", "complete"),
                                ("Say its ", "invalid"), ('Say "Hel', "unsupported")):
            self.assertEqual(complete(BANK + written, END, **BUDGET)["status"], status, written)

    def test_a_complete_sentence_does_not_certify_the_program(self):
        source = BANK + "Say the nonsense of nowhere.\nSet Atlas's balance to the approved amount"
        found = complete(source, END + 1, **BUDGET)
        self.assertEqual(found["status"], "complete")
        self.assertEqual(found["skipped_lines"], [END])
        self.assertIn("Only this sentence was checked", found["explanation"])
        with self.assertRaises(EnglishError):
            compile_source(source + found["can_end"])


class Walk(CompletionCase):
    def test_every_word_of_a_sentence_can_be_reached(self):
        for sentence in ("Set Atlas's balance to the approved amount.", "Charge Atlas by $2.",
                         "If Atlas's balance is more than $1:", "Add $1 to Atlas's balance."):
            for token in re.finditer(r"'s|[\w$]+", sentence):
                head = sentence[:token.start()]
                left = complete(BANK + head, END, enough=1, **BUDGET)
                self.assertIn(left["status"], ("incomplete", "complete"), head)
                if token[0] == "'s":
                    continue
                slot = token[0].startswith("$")
                offered = texts(complete(BANK + head + ("" if slot else token[0][0]), END, **BUDGET))
                self.assertTrue(any(text.startswith("$") if slot else text.split()[0].split("'")[0] == token[0]
                                    for text in offered), (head, token[0], offered))
            self.assertEqual(complete(BANK + sentence[:-1], END, **BUDGET)["can_end"], sentence[-1], sentence)


@unittest.skipUnless(Checkpoint.possible(), "a saved state needs fork and a single thread")
class SavedState(unittest.TestCase):
    def test_trials_from_a_saved_state_answer_as_whole_compiles_do(self):
        source = WORLD + "Say the total.\n"
        sentences = ["Let the zork be 1.", "Say the zork.", "Set the total to 1.", "Set the total to the motto.",
                     "Say Smaug's age.", "Say Smaug's colour.", "There is a dragon called Norbert whose age is 1.",
                     "Say Norbert's age.", "Add 1 to the total", "Say the total."]

        def outcomes(oracle):
            return [oracle.trial([sentence]) for sentence in sentences]

        saved = Checkpoint(source, AT)
        whole = Recompile(source, AT)
        for sentence, one, other in zip(sentences, saved.session(outcomes), whole.session(outcomes)):
            self.assertEqual({key: one[key] for key in ("ok", "col", "row", "message")},
                             {key: other[key] for key in ("ok", "col", "row", "message")}, sentence)
        self.assertEqual(saved.forked, len(sentences))


class UnfinishedForms(unittest.TestCase):
    def test_a_form_it_cannot_finish_is_not_called_invalid(self):
        for name, line, written in (("hanoi.english", 37, "  The answer "), ("four_systems.english", 9, "  By ")):
            path = EXAMPLES / name
            rows = path.read_text(encoding="utf-8").split("\n")
            self.assertTrue(rows[line - 1].startswith(written), rows[line - 1])
            found = complete("\n".join(rows), line, len(written) + 1, folder=EXAMPLES, name=str(path), **BUDGET)
            self.assertNotEqual(found["status"], "invalid", (name, found["explanation"]))

    def test_the_block_around_the_cursor_is_never_blanked(self):
        source = ('To work out the double (number) of a value (number):\n'
                  '  The answer is the value * 2.\n'
                  'Say 1.')
        at = _Position(source, 2, None)
        self.assertIsNone(at.settle(None, None, None))
        self.assertEqual(at.skipped, [])


class Marks(CompletionCase):
    def test_a_mark_that_touches_the_word_before_it(self):
        for source, line, mark in (("A knight has a courage (number) and a purse (money", 1, ")"),
                                   (WORLD + "Say Smaug", AT, "'s")):
            found = complete(source, line, **BUDGET)
            entry = next(entry for entry in found["suggestions"] if entry["text"] == mark)
            end = len(source.split("\n")[-1]) + 1
            self.assertEqual((entry["insert"], entry["replace"]["start"], entry["replace"]["end"]), (mark, end, end))
            self.assert_all_compile(source, found)

    def test_what_is_written_always_begins_the_sentence_that_compiles(self):
        for written in ("Say Smaug ", "Say Smaug's"):
            found = complete(WORLD + written, AT, **BUDGET)
            self.assertTrue(found["suggestions"], written)
            self.assert_all_compile(WORLD + written, found)


class InsideAVerb(CompletionCase):
    SOURCE = ('An account has a balance (money).\n'
              'To charge an account by a late fee (money):\n'
              '  ')

    def test_taking_from_what_the_verb_was_given(self):
        for written, wanted in (("Subtract the ", "late fee"), ("Subtract the late fee ", "from"),
                                ("Subtract the late fee from ", "account")):
            found = complete(self.SOURCE + written, 3, **BUDGET)
            self.assertIn(wanted, texts(found), written)
            self.assert_all_compile(self.SOURCE + written, found)


class Definitions(CompletionCase):
    def test_the_next_word_of_a_definition(self):
        for written, wanted in (("A customer ", "has"), ("A customer has a ", "gadget"), ("A mood is ", "one"),
                                ("To greet a ", "gadget")):
            found = complete(written, 1, **BUDGET)
            self.assertIn(wanted, texts(found), written)
            self.assert_all_compile(written, found)


class SlowTrials(unittest.TestCase):
    def test_a_sentence_that_takes_too_long_to_check_is_given_up(self):
        oracle = Recompile("Say 1.", 1)
        with mock.patch.object(_trials, "TRIAL_LIMIT", 0.5), \
                mock.patch.object(_trials.Compiler, "program", lambda compiler, rows: time.sleep(60)):
            began = time.monotonic()
            answer = oracle.trial(["Say 2."])
        self.assertLess(time.monotonic() - began, 20)
        self.assertEqual((answer["ok"], answer["col"], oracle.gave_up()), (False, 0, 1))


class DroppedText(unittest.TestCase):
    def test_lines_under_the_cursor_go_when_the_rest_of_the_file_is_dropped(self):
        def trial(oracle, lines, probe=False):
            ok = len(oracle.source.split("\n")) == 1
            return {"ok": ok, "col": None, "row": None, "message": "broken further on", "hint": ""}

        at = _Position("If yes is yes:\n  Say 1.\nSay 2.", 1, None)
        with mock.patch.object(Recompile, "trial", trial):
            self.assertIsNone(at.settle(None, None, None))
        self.assertEqual(at.skipped, [])


class CommandLine(unittest.TestCase):
    def test_continue_at_reports_the_same_scope_and_types_as_the_core(self):
        source = BANK + "Set Atlas's balance to the "
        column = len("Set Atlas's balance to the ") + 1
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bank.english"
            path.write_text(source, encoding="utf-8")
            done = subprocess.run([sys.executable, "-m", "englishscript", str(path), "--continue-at",
                                   f"{END}:{column}", "--json"], cwd=ROOT, capture_output=True, text=True, timeout=600)
            listed = subprocess.run([sys.executable, "-m", "englishscript", str(path), "--continue-at",
                                     f"{END}:{column}"], cwd=ROOT, capture_output=True, text=True, timeout=600)
        self.assertEqual(done.returncode, 0, done.stderr)
        answer = json.loads(done.stdout)
        here = complete(source, END, column, **BUDGET)
        self.assertEqual([(entry["text"], entry.get("type")) for entry in answer["suggestions"]],
                         [(entry["text"], entry.get("type")) for entry in here["suggestions"]])
        self.assertIn(("approved amount", "money"), [(e["text"], e.get("type")) for e in answer["suggestions"]])
        self.assertTrue(listed.stdout.startswith("incomplete: "), listed.stdout)


if __name__ == "__main__":
    unittest.main()
