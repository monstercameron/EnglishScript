import tempfile
import unittest
from pathlib import Path

from englishscript._editor_phrases import MODIFIERS, TYPES, signatures, tokens
from englishscript.server import CONTENT_MODIFIED, Server

RESERVE = ("To reserve a fee (USD) for a duration (number) from a shop:\n"
           '  Say "Reserved {the fee}, the fee.".  # the fee\n'
           "A shop has a budget headroom (USD).\n"
           "There is a shop called Mill whose budget headroom is $5.\n"
           "To draw a size (number):\n"
           "  Say the size.\n"
           "To draw a size (number) with a label (text):\n"
           "  Say the size.\n"
           "  Say the label.\n"
           "To work out the levy (USD) on a fee (USD):\n"
           "  The answer is the fee.\n")
ABLE = {"textDocument": {"semanticTokens": {}, "signatureHelp": {"signatureInformation": {
    "documentationFormat": ["markdown"], "parameterInformation": {"labelOffsetSupport": True}}}},
    "workspace": {"semanticTokens": {"refreshSupport": True}}}


def words(source, line):
    row = source.splitlines()[line - 1]
    return [(row[start:end], sort, *marks) for number, start, end, sort, marks in tokens(source) if number == line - 1]


def ask(sentence, column=None):
    source = RESERVE + sentence + "\n"
    found = signatures(source, source.count("\n"), (len(sentence) if column is None else column) + 1)
    return [(item["label"].split(" (")[0], None if item["active"] is None else item["parameters"][item["active"]]["name"])
            for item in found]


class Colours(unittest.TestCase):
    def test_a_call_with_a_possessive_and_a_multiword_property(self):
        source = RESERVE + "Reserve Mill's budget headroom for 3 from Mill.\n"
        self.assertEqual(words(source, 12), [
            ("Reserve", "function"), ("Mill", "variable", "readonly"), ("budget headroom", "property"),
            ("for", "keyword"), ("3", "number"), ("from", "keyword"), ("Mill", "variable", "readonly")])

    def test_quoted_prose_and_a_comment_stay_text_and_a_fill_in_is_code(self):
        self.assertEqual(words(RESERVE, 2), [
            ("Say", "keyword"), ('"Reserved {', "string"), ("the", "keyword"), ("fee", "parameter"),
            ('}, the fee."', "string"), ("# the fee", "comment")])

    def test_declarations_writes_and_constants_are_marked(self):
        source = "Let the late fee be 1.\nLet the rate always be 3.\nSet the late fee to the rate.\n"
        self.assertIn(("late fee", "variable", "declaration"), words(source, 1))
        self.assertIn(("rate", "variable", "declaration", "readonly"), words(source, 2))
        self.assertIn(("late fee", "variable", "modification"), words(source, 3))
        self.assertIn(("rate", "variable", "readonly"), words(source, 3))

    def test_a_malformed_line_keeps_the_others_and_is_not_guessed(self):
        broken = RESERVE + 'Reserve the ghost, "a" for 3.\nDraw 3.\n'
        self.assertEqual([entry for entry in tokens(broken) if entry[0] < 11], tokens(RESERVE))
        self.assertEqual(words(broken, 12), [('"a"', "string"), ("3", "number")])
        self.assertEqual(words(broken, 13), [("Draw", "function"), ("3", "number")])

    def test_ranges_never_overlap(self):
        root = Path(__file__).resolve().parent.parent / "examples"
        for name in ("sorting.english", "caesar.english", "tienda_es.english", "tienda_en.english"):
            source = (root / name).read_text(encoding="utf-8")
            last = (0, 0)
            found = tokens(source, root, name)
            self.assertGreater(len(found), 100)
            for line, start, end, sort, marks in found:
                with self.subTest(name, line=line):
                    self.assertGreaterEqual((line, start), last)
                    self.assertGreater(end, start)
                    self.assertLessEqual(end, len(source.splitlines()[line]))
                last = (line, end)

    def test_spanish_words_that_were_kept_have_their_own_places(self):
        root = Path(__file__).resolve().parent.parent / "examples"
        source = (root / "tienda_es.english").read_text(encoding="utf-8")
        line = source.splitlines().index("La respuesta es resultado.".rjust(28)) + 1
        self.assertIn(("resultado", "variable"), words(source, line))


class Roles(unittest.TestCase):
    CALL = "Reserve Mill's budget headroom for 3 from Mill."

    def test_the_active_role_moves_on_at_each_link(self):
        for upto, role in (("Reserve Mill's budget", "fee"), ("Reserve Mill's budget headroom for", "duration"),
                           ("Reserve Mill's budget headroom for 3", "duration"),
                           ("Reserve Mill's budget headroom for 3 from ", "shop")):
            with self.subTest(upto):
                self.assertEqual(ask(self.CALL, len(upto)), [("Reserve a fee", role)])
        for typed, role in (("Reserve ", "fee"), ("Reserve Mill's budget headroom for ", "duration"),
                            ("Reserve Mill's budget headroom for 3 from ", "shop")):
            with self.subTest(typed):
                self.assertEqual(ask(typed), [("Reserve a fee", role)])

    def test_only_shapes_that_still_fit_are_shown(self):
        def labels(sentence, column=None):
            source = RESERVE + sentence + "\n"
            return [item["label"] for item in signatures(source, 12, (column or len(sentence)) + 1)]

        short, long = "Draw a size (number)", "Draw a size (number) with a label (text)"
        self.assertEqual(labels("Draw 3"), [short, long])
        self.assertEqual(labels("Draw 3 with "), [long])
        self.assertEqual(labels('Draw 3 with "a".', 6), [long])
        self.assertEqual(labels("Draw 3.", 6), [short])
        self.assertEqual(labels('Draw "a" '), [])

    def test_the_innermost_call_is_the_one_shown(self):
        self.assertEqual(ask("Reserve the levy on "), [("the levy on a fee", "fee")])
        self.assertEqual(ask('Say "x {the levy on '), [("the levy on a fee", "fee")])

    def test_nothing_is_guessed_in_prose_or_after_a_mistake(self):
        for sentence in ('Say "the levy on ', "# Draw ", "Reserve the ghost for 3 from ", "Say "):
            self.assertEqual(ask(sentence), [])


class Editor(unittest.TestCase):
    def start(self, able):
        server = Server()
        answer = server.handle({"id": 1, "method": "initialize", "params": {"capabilities": able}})
        return server, answer[-1]["result"]["capabilities"]

    def opened(self, server, uri, text, version=1):
        server.handle({"method": "textDocument/didOpen",
                       "params": {"textDocument": {"uri": uri, "version": version, "text": text}}})

    def ask(self, server, method, uri, version=1, **more):
        return server.handle({"id": 2, "method": method,
                              "params": {"textDocument": {"uri": uri, "version": version}, **more}})[-1]

    def decoded(self, data):
        found, line, start = [], 0, 0
        for k in range(0, len(data), 5):
            line, start = line + data[k], data[k + 1] + (start if data[k] == 0 else 0)
            found.append((line, start, data[k + 2], TYPES[data[k + 3]],
                          [m for n, m in enumerate(MODIFIERS) if data[k + 4] >> n & 1]))
        return found

    def test_offsets_are_in_utf_16(self):
        server, can = self.start(ABLE)
        self.assertEqual(can["semanticTokensProvider"]["legend"]["tokenTypes"], list(TYPES))
        self.opened(server, "file:///tmp/a.english", 'Let the café fee be 3.\nSay "é𝄞 {the café fee}".\n')
        found = self.decoded(self.ask(server, "textDocument/semanticTokens/full", "file:///tmp/a.english")["result"]["data"])
        self.assertIn((1, 14, 8, "variable", []), found)
        self.assertIn((1, 4, 6, "string", []), found)

    def test_an_unsaved_chapter_changes_the_callers_help_and_colours(self):
        server, _ = self.start(ABLE)
        with tempfile.TemporaryDirectory() as folder:
            book, chapter = Path(folder, "main.english").as_uri(), Path(folder, "bills.english").as_uri()
            Path(folder, "bills.english").write_text("To settle a fee (USD):\n  Say the fee.\n", encoding="utf-8")
            self.opened(server, book, "Use the bills chapter.\nSettle $3.\n")
            at = {"line": 1, "character": 8}

            def label():
                return self.ask(server, "textDocument/signatureHelp", book, position=at)["result"]["signatures"][0]["label"]

            self.assertEqual(label(), "Settle a fee (USD)")
            self.ask(server, "textDocument/semanticTokens/full", book)
            self.opened(server, chapter, "To settle a fee (USD):\n  Say the fee.\n")
            self.ask(server, "textDocument/semanticTokens/full", book)
            out = server.handle({"method": "textDocument/didChange", "params": {
                "textDocument": {"uri": chapter, "version": 2},
                "contentChanges": [{"text": "To settle a bill (USD):\n  Say the bill.\n"}]}})
            self.assertEqual([m["method"] for m in out if "id" in m], ["workspace/semanticTokens/refresh"])
            self.assertEqual(label(), "Settle a bill (USD)")

    def test_help_marks_the_active_role_in_words_and_in_place(self):
        server, _ = self.start(ABLE)
        uri = "file:///tmp/a.english"
        self.opened(server, uri, RESERVE + "Reserve $8 for \n")
        help_ = self.ask(server, "textDocument/signatureHelp", uri, position={"line": 11, "character": 15})["result"]
        shown = help_["signatures"][0]
        start, end = shown["parameters"][help_["activeParameter"]]["label"]
        self.assertEqual(shown["label"][start:end], "for a duration (number)")
        self.assertIn("Now: for a duration (number).", shown["documentation"]["value"])
        self.assertIn(f"({uri}#L1)", shown["documentation"]["value"])
        self.assertEqual(self.ask(server, "textDocument/signatureHelp", uri, 9,
                                  position={"line": 11, "character": 15})["error"]["code"], CONTENT_MODIFIED)

    def test_an_editor_without_these_still_gets_plain_help_and_everything_else(self):
        server, can = self.start({})
        self.assertNotIn("semanticTokensProvider", can)
        self.assertNotIn("signatureHelpProvider", can)
        for name in ("hoverProvider", "completionProvider", "definitionProvider", "renameProvider"):
            self.assertTrue(name in can)
        server, can = self.start({"textDocument": {"signatureHelp": {}}})
        self.assertNotIn("semanticTokensProvider", can)
        uri = "file:///tmp/a.english"
        self.opened(server, uri, RESERVE + "Reserve $8 for \n")
        help_ = self.ask(server, "textDocument/signatureHelp", uri, position={"line": 11, "character": 15})["result"]
        shown = help_["signatures"][0]
        self.assertEqual(shown["documentation"], {"kind": "plaintext", "value": "Now: for a duration (number). Defined in line 1"})
        self.assertIn(shown["parameters"][1]["label"], shown["label"])


if __name__ == "__main__":
    unittest.main()
