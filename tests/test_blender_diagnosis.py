import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import lint
from englishscript.__main__ import main
from englishscript._diagnosis import compare, group, preview, render, summary
from englishscript.server import CONTENT_MODIFIED, Server

CREDIT = ('Ask "Accept a store credit?" and let open to credit (number) be the reply.\n'
          'If open to credit is 1:\n'
          '  Say "Store credit is available.".\n'
          'If open to credit is 2:\n'
          '  Say "None.".\n'
          'Let the fee be $5.\n'
          'Set the fee to 3 seconds.\n'
          'Say the fee.\n')


def flat(source):
    return [problem.as_dict() for problem in lint(source)]


def plain(entries):
    return [{key: value for key, value in entry.items() if key not in ("id", "code")} for entry in entries]


def lines(entries):
    return [entry["line"] for entry in entries]


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = main(list(argv))
    return code, out.getvalue()


def by_root(report):
    entries = {entry["id"]: entry for entry in report["problems"] + report["left_out"]}
    return {entries[item["root"]]["line"]: [(entries[d["id"]]["line"], d["certainty"]) for d in item["dependents"]]
            for item in report["groups"]}


class Groups(unittest.TestCase):
    def test_later_uses_go_under_the_refused_declaration(self):
        report = group(CREDIT)
        self.assertEqual(by_root(report), {1: [(2, "likely"), (4, "likely")], 7: []})
        self.assertEqual(report["ungrouped"], [])

    def test_the_flat_list_is_unchanged(self):
        for source in (CREDIT, "Say 1\nSay the ghost.\n", "Say 1.\n", "", "If 1 is 1:\nSay 2.\n"):
            with self.subTest(source):
                self.assertEqual(plain(group(source)["problems"]), flat(source))

    def test_warnings_come_after_errors_and_stand_alone(self):
        report = group("Let the spare be 3.\nSay $5 + 5.\n")
        self.assertEqual(list(by_root(report)), [2, 1])

    def test_a_chain_of_refused_names_ends_at_its_first_cause(self):
        report = group("Let the first sum be $5 + 5.\nLet the second be the first sum.\nSay the second.\n")
        self.assertEqual(by_root(report), {1: [(2, "likely"), (3, "likely")]})

    def test_a_name_refused_twice_has_tentative_causes(self):
        report = group("Let the sum be $5 + 5.\nLet the sum be $6 + 6.\nSay the sum.\n")
        self.assertEqual(by_root(report), {1: [(3, "tentative")], 2: [(3, "tentative")]})

    def test_what_an_unread_file_may_define_is_tentative(self):
        report = group("Use the nowhere chapter.\nSay the rate.\nSay $5 + 5.\n", tempfile.gettempdir())
        self.assertEqual(by_root(report), {1: [(2, "tentative")], 3: []})

    def test_each_malformed_line_is_a_root(self):
        report = group('If 1 is 1:\nSay "a".\nLet x be 2.\n  Say x.\n')
        self.assertEqual(sorted(by_root(report)), [1, 4])

    def test_the_block_of_a_refused_sentence_is_said_to_be_unchecked(self):
        report = group("If $5 + 5 is 3:\n  Say 1.\n  Say the ghost.\nSay 2.\n")
        self.assertEqual(report["groups"][0]["unchecked_lines"], {"from": 2, "to": 3})
        self.assertIn("Lines 2 to 3 were not checked.", render(report))

    def test_chapters_that_use_each_other_end(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "one.english").write_text("Use the two chapter.\nLet a rate be 1.\n", encoding="utf-8")
            Path(folder, "two.english").write_text("Use the one chapter.\nSay a rate.\n", encoding="utf-8")
            source = "Use the one chapter.\nSay a rate.\n"
            report = group(source, folder, "main.english")
            self.assertEqual(report["exit_status"], 1)
            result = preview(source, {None: source + "Say 1.\n"}, folder, "main.english")
            self.assertEqual(result["status"], "checked")
            self.assertEqual(result["introduced"], [])


class Previews(unittest.TestCase):
    def test_a_repaired_name_leaves_the_independent_error(self):
        result = preview(CREDIT, {None: CREDIT.replace("open to credit", "credit welcome")})
        self.assertEqual(result["status"], "checked")
        self.assertEqual(lines(result["resolved"]), [1, 2, 4])
        self.assertEqual(lines(result["remaining"]), [7])
        self.assertEqual(summary(result), "3 errors resolve · 1 error remains · 0 new errors")

    def test_moving_lines_resolves_nothing(self):
        result = preview(CREDIT, {None: "# a note\n\nSay 1.\n" + CREDIT})
        self.assertEqual((result["resolved"], result["introduced"]), ([], []))
        self.assertEqual([(e["was_line"], e["line"]) for e in result["remaining"]], [(1, 4), (2, 5), (4, 7), (7, 10)])

    def test_an_error_the_edit_uncovers_is_new(self):
        source = "If $5 + 5 is 3:\n  Say the ghost.\n"
        result = preview(source, {None: source.replace("$5 + 5 is 3", "5 is 3")})
        self.assertEqual(lines(result["resolved"]), [1])
        self.assertEqual(lines(result["introduced"]), [2])

    def test_two_equal_errors_are_counted_apart(self):
        source = "Say the ghost.\nSay the ghost.\n"
        result = preview(source, {None: "Say 1.\nSay the ghost.\n"})
        self.assertEqual((lines(result["resolved"]), lines(result["remaining"])), ([1], [2]))

    def test_one_import_repair_reaches_several_chapters(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "rates.english").write_text("Let the rate always be 3.\n", encoding="utf-8")
            bills = Path(folder, "bills.english")
            bills.write_text("Use the ratez chapter.\nLet the bill be the rate + 1.\nSay the bilk.\n", encoding="utf-8")
            source = "Use the bills chapter.\nUse the ratez chapter.\nSay the rate + the bill.\nSay the taks.\n"
            fixed = bills.read_text(encoding="utf-8").replace("ratez", "rates")
            before = sorted((path.name, path.read_bytes()) for path in Path(folder).iterdir())
            result = preview(source, {None: source.replace("ratez", "rates"), bills: fixed}, folder, "main.english")
            self.assertEqual(sorted((path.name, path.read_bytes()) for path in Path(folder).iterdir()), before)
        name = str(bills.resolve())
        resolved = [(entry["file"] and str(Path(entry["file"]).resolve()), entry["line"]) for entry in result["resolved"]]
        remaining = [(entry["file"] and str(Path(entry["file"]).resolve()), entry["line"]) for entry in result["remaining"]]
        self.assertEqual(sorted(resolved, key=str), sorted([(None, 2), (None, 3), (name, 1), (name, 2)], key=str))
        self.assertIn((name, 3), remaining)
        self.assertIn((None, 4), remaining)
        self.assertEqual(result["introduced"], [])

    def test_no_time_and_an_old_text_give_no_verdict(self):
        late = preview("Say the ghost.\n", {None: "Say 1.\n"}, seconds=0)
        self.assertEqual((late["status"], late["resolved"]), ("unavailable", []))
        stale = preview("Say the ghost.\n", {None: "Say 1.\n"}, expected="another text")
        self.assertEqual((stale["status"], stale["resolved"]), ("stale", []))

    def test_comparing_keeps_what_moved_and_changed_its_words(self):
        entry = {"file": None, "kind": "error", "code": "unknown", "message": "One.", "sentence": "Say x.", "line": 1,
                 "col": 4}
        delta = compare([entry], [{**entry, "message": "Two.", "code": "names"}])
        self.assertEqual((delta["resolved"], delta["introduced"]), ([], []))
        self.assertEqual(delta["remaining"][0]["was_message"], "One.")


class Interfaces(unittest.TestCase):
    def test_grouped_and_flat_commands_agree(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "desk.english")
            for source, wanted in ((CREDIT, 1), ("Let the spare be 3.\n", 0), ("Say 1.\n", 0), ("Say 1\n", 1)):
                path.write_text(source, encoding="utf-8")
                code, out = run(str(path), "--lint", "--json")
                grouped_code, grouped = run(str(path), "--lint", "--group-causes", "--json")
                self.assertEqual((code, grouped_code), (wanted, wanted))
                self.assertEqual(plain(json.loads(grouped)["problems"]), json.loads(out))
                self.assertEqual(run(str(path), "--lint", "--group-causes")[0], wanted)
                self.assertEqual(path.read_text(encoding="utf-8"), source)

    def test_a_certain_correction_is_previewed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "desk.english")
            path.write_text("Let the total be 3.\nSay the totl.\nSay the ghost.\n", encoding="utf-8")
            code, out = run(str(path), "--lint", "--group-causes")
        self.assertEqual(code, 1)
        self.assertIn("Preview: Say the total.", out)
        self.assertIn("1 error resolves · 1 error remains · 0 new errors", out)

    def server(self, capabilities=None):
        server = Server(log=lambda text: None)
        server.handle({"id": 1, "method": "initialize", "params": {"capabilities": capabilities or {}}})
        return server

    def test_the_editor_reads_the_unsaved_text_and_refuses_an_old_version(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "desk.english")
            path.write_text("Say 1.\n", encoding="utf-8")
            server = self.server()
            server.handle({"method": "textDocument/didOpen",
                           "params": {"textDocument": {"uri": path.as_uri(), "version": 1, "text": "Say 1.\n"}}})
            server.handle({"method": "textDocument/didChange",
                           "params": {"textDocument": {"uri": path.as_uri(), "version": 2},
                                      "contentChanges": [{"text": CREDIT}]}})

            def ask(version):
                return server.handle({"id": 2, "method": "englishscript/groupedProblems",
                                      "params": {"textDocument": {"uri": path.as_uri(), "version": version}}})[-1]

            report = ask(2)["result"]
            self.assertEqual(by_root(report), {1: [(2, "likely"), (4, "likely")], 7: []})
            self.assertEqual(report["documentVersion"], 2)
            self.assertEqual(ask(1)["error"]["code"], CONTENT_MODIFIED)
            self.assertEqual(path.read_text(encoding="utf-8"), "Say 1.\n")

    def test_the_editor_links_later_errors_only_when_it_can_show_them(self):
        for able in (True, False):
            server = self.server({"textDocument": {"publishDiagnostics": {"relatedInformation": able}}})
            out = server.handle({"method": "textDocument/didOpen",
                                 "params": {"textDocument": {"uri": "file:///tmp/x.english", "version": 1,
                                                             "text": CREDIT}}})
            first = out[0]["params"]["diagnostics"][0]
            places = [info["location"]["range"]["start"]["line"] for info in first.get("relatedInformation", [])]
            self.assertEqual(places, [1, 3] if able else [])


if __name__ == "__main__":
    unittest.main()
