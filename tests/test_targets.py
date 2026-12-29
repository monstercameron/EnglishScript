import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import _targets, web_targets
from englishscript.__main__ import main
from englishscript.lexer import EnglishError
from englishscript.native import cli as native_cli
from englishscript.native.build import NativeBuildError
from englishscript.server import Server

HERE = Path(__file__).parent / "fixtures" / "targets"
EVERY = ("interpreter", "c11", "llvm", "web", "static")
FIXTURES = ("common", "labels", "chapter", "asks", "judged", "reacting")


def item(report, target):
    return next(found for found in report["targets"] if found["target"] == target)


class TargetCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, *arguments):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = main(["targets", *map(str, arguments)])
        return status, output.getvalue()


class Parity(TargetCase):
    def native_build(self, path, backend):
        output = io.StringIO()
        made = self.root / f"{path.stem}.{backend}"
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
            status = native_cli.main([str(path), "--backend", backend, "--emit-source", str(made)])
        return None if status == 0 else output.getvalue()

    def web_build(self, path, target):
        source = path.read_text(encoding="utf-8")
        try:
            if target == "static":
                web_targets.build_static_site(source, folder=str(path.parent), name=str(path))
            else:
                web_targets.build_web_app(source, folder=str(path.parent), name=str(path), ai_proxy="/provider")
        except EnglishError as error:
            return error
        return None

    def test_native_checks_agree_with_native_builds(self):
        verdicts = set()
        for name in FIXTURES:
            path = HERE / f"{name}.english"
            report = _targets.check(path, ("c11", "llvm"))
            for backend in ("c11", "llvm"):
                with self.subTest(name=name, backend=backend):
                    failure, found = self.native_build(path, backend), item(report, backend)
                    self.assertEqual(found["source_check"], "blocked" if failure else "passed", failure)
                    verdicts.add((backend, found["source_check"]))
                    if failure:
                        first = found["blockers"][0]
                        self.assertIn(first["message"].rstrip("."), failure)
                        self.assertRegex(failure, rf"(line |:){first['line']}\b")
        self.assertEqual(len(verdicts), 4, "each backend needs a program that fits and one that doesn't")

    def test_browser_checks_agree_with_browser_builds(self):
        verdicts = set()
        for name in FIXTURES:
            path = HERE / f"{name}.english"
            report = _targets.check(path, ("web", "static"), ai_proxy="/provider")
            for target in ("web", "static"):
                with self.subTest(name=name, target=target):
                    failure, found = self.web_build(path, target), item(report, target)
                    self.assertEqual(found["source_check"], "blocked" if failure else "passed", failure)
                    verdicts.add((target, found["source_check"]))
                    if failure:
                        first = found["blockers"][0]
                        self.assertEqual((first["message"], first["line"]), (failure.message, failure.line.number))
        self.assertEqual(len(verdicts), 4)

    def test_a_backend_that_stops_taking_something_is_noticed(self):
        path = HERE / "common.english"
        from englishscript.native.c11 import C11EmissionError
        with mock.patch.object(native_cli, "_emit", side_effect=C11EmissionError("no longer supported")):
            self.assertEqual(item(_targets.check(path, ("c11",)), "c11")["source_check"], "blocked")
            self.assertIn("no longer supported", self.native_build(path, "c11"))


class Blockers(TargetCase):
    def test_the_common_part_fits_every_target(self):
        status, text = self.cli(HERE / "common.english", "--for", ",".join(EVERY))
        self.assertEqual((status, text.count("source check passed")), (0, 5), text)

    def test_a_chapter_and_a_later_sentence_are_both_named(self):
        found = item(_targets.check(HERE / "chapter.english", ("llvm",)), "llvm")
        first, later = found["blockers"]
        self.assertEqual((first["file"], first["line"]), ("labels.english", 2))
        self.assertEqual([(used["file"], used["line"], used["sentence"]) for used in first["used_from"]],
                         [("chapter.english", 1, "Use the labels chapter.")])
        self.assertEqual((later["file"], later["sentence"]), ("chapter.english", "Wait for 1 second."))
        self.assertTrue(found["more_blockers_possible"])

    def test_two_separate_model_questions_are_found_natively(self):
        report = _targets.check(HERE / "judged.english", ("c11",))
        found = item(report, "c11")
        self.assertEqual([each["line"] for each in found["blockers"]], [2, 5])
        self.assertFalse(found["more_blockers_possible"])
        self.assertEqual(report["needs"], ["a model or judge"])
        self.assertEqual(_targets.check(HERE / "asks.english", ())["needs"], ["someone to answer questions"])

    def test_refused_english_blocks_every_target(self):
        report = _targets.check(HERE / "refused.english", EVERY)
        self.assertEqual({found["source_check"] for found in report["targets"]}, {"blocked"})
        self.assertEqual({found["blockers"][0]["line"] for found in report["targets"]}, {2})

    def test_a_model_in_a_page_needs_a_provider_and_is_not_a_blocker(self):
        found = item(_targets.check(HERE / "judged.english", ("web",)), "web")
        self.assertEqual((found["source_check"], found["configuration"][0]["line"]), ("passed", 2))
        given = item(_targets.check(HERE / "judged.english", ("web",), ai_proxy="/provider"), "web")
        self.assertEqual(given["configuration"], [])


class Status(TargetCase):
    def test_a_missing_tool_is_not_a_language_limit(self):
        with mock.patch("englishscript.native.build._find_compiler", side_effect=NativeBuildError("No C compiler.")):
            fits = item(_targets.check(HERE / "common.english", ("c11",)), "c11")
            blocked = item(_targets.check(HERE / "labels.english", ("llvm",)), "llvm")
            _, text = self.cli(HERE / "common.english", "--for", "c11")
        self.assertEqual((fits["source_check"], fits["toolchain"]["status"]), ("passed", "unavailable"))
        self.assertEqual((blocked["source_check"], blocked["toolchain"]["status"]), ("blocked", "unavailable"))
        self.assertIn("source check passed · local toolchain unavailable", text)

    def test_an_unknown_target_is_unknown(self):
        status, text = self.cli(HERE / "common.english", "--for", "interpreter,wasm", "--json")
        found = item(json.loads(text), "wasm")
        self.assertEqual((status, found["source_check"], found["blockers"]), (0, "unknown", []))
        self.assertTrue(found["unchecked"])

    def test_a_fault_in_the_check_is_unknown_and_not_a_pass(self):
        with mock.patch.object(native_cli, "_lower", side_effect=RuntimeError):
            self.assertEqual(item(_targets.check(HERE / "common.english", ("c11",)), "c11")["source_check"], "unknown")

    def test_another_machine_is_never_said_to_have_run_it(self):
        report = _targets.check(HERE / "common.english", ("c11", "llvm"), triple="aarch64-linux-musl")
        self.assertEqual(report["cross_target"], "aarch64-linux-musl")
        for found in report["targets"]:
            self.assertEqual((found["built"], found["ran"]), (False, False))
            self.assertIn("aarch64-linux-musl", found["unchecked"][-1])


class ReadOnly(TargetCase):
    def test_nothing_is_written_run_or_asked(self):
        self.write("main.english", 'Use the system library.\nWrite "ran" to the file "ran.txt".\nSay "started".\n')
        self.write("project.english", "Project Shop.\nVersion 1.0.0.\nThe main program is main.\n")
        before, settings = {path: path.read_bytes() for path in self.root.iterdir()}, dict(os.environ)
        self.root.chmod(0o555)
        self.addCleanup(self.root.chmod, 0o755)
        refuse = AssertionError("the check reached outside")
        with mock.patch("socket.socket", side_effect=refuse), mock.patch("subprocess.Popen", side_effect=refuse):
            _, text = self.cli(self.root, "--for", ",".join(EVERY))
        self.assertNotIn("reached outside", text)
        self.assertNotIn("\nstarted", text)
        self.assertNotIn("unknown", text)
        self.assertEqual(before, {path: path.read_bytes() for path in self.root.iterdir()})
        self.assertEqual(settings, dict(os.environ))

    def test_the_editor_checks_the_unsaved_text(self):
        path = self.write("main.english", 'Say "saved".\n')
        server = Server(log=lambda text: None)
        server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"rootUri": self.root.as_uri(), "capabilities": {}}})
        server.handle({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": {
            "uri": path.as_uri(), "text": (HERE / "labels.english").read_text(encoding="utf-8"), "version": 1}}})
        answer = server.handle({"jsonrpc": "2.0", "id": 2, "method": "englishscript/targets",
                                "params": {"textDocument": {"uri": path.as_uri()}, "targets": ["llvm"]}})[-1]
        self.assertEqual(item(answer["result"], "llvm")["blockers"][0]["line"], 2)
        self.assertEqual(path.read_text(encoding="utf-8"), 'Say "saved".\n')


if __name__ == "__main__":
    unittest.main()
