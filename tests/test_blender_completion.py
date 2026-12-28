import json
import subprocess
import sys
import unittest
from pathlib import Path

from englishscript._completion import complete, with_sentence
from englishscript.compiler import compile_source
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


def texts(found):
    return [entry["text"] for entry in found["suggestions"]]


class CompletionCase(unittest.TestCase):
    def assert_all_compile(self, source, found, folder=None, name=None):
        for entry in found["suggestions"]:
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


if __name__ == "__main__":
    unittest.main()
