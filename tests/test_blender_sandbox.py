import importlib
import json
import os
import re
import tempfile
import types
import unittest
from pathlib import Path

from englishscript import _sandbox
from englishscript.compiler import call_library, compile_source
from englishscript.lexer import EnglishError
from englishscript.libraries import sandbox
from englishscript.runtime import World


ROOT = Path(__file__).resolve().parents[1]
LIBRARIES = sorted(path.stem for path in (ROOT / "englishscript" / "libraries").glob("*.py")
                   if not path.stem.startswith("_"))


def operations(name):
    module = importlib.import_module(f"englishscript.libraries.{name}")
    return {attribute for attribute, value in vars(module).items()
            if attribute.startswith(("verb_", "value_")) and callable(value) and value.__module__ == module.__name__}


def lending(folder):
    return types.SimpleNamespace(sandbox_shelf=folder)


def run(source, world=None):
    return sandbox._run_text(source, world=world)


class SandboxWalkTests(unittest.TestCase):
    def test_every_library_operation_not_allowed_by_name_is_refused(self):
        world = World()
        world.sandboxed = True
        for library in LIBRARIES:
            for operation in sorted(operations(library) - _sandbox.ALLOWED.get(library, frozenset())):
                called = []

                def stand_in(world, called=called):
                    called.append(True)

                stand_in.__name__ = operation
                with self.subTest(f"{library}.{operation}"):
                    with self.assertRaisesRegex(EnglishError, "A program run by the sandbox cannot use"):
                        call_library(library, stand_in, world, {})
                    self.assertEqual(called, [])

    def test_a_new_operation_is_refused_until_it_is_allowed(self):
        world = World()
        world.sandboxed = True

        def value_the_newest_thing(world):
            return "reached"

        for library in LIBRARIES:
            with self.subTest(library), self.assertRaisesRegex(EnglishError, "cannot use"):
                call_library(library, value_the_newest_thing, world, {})

    def test_the_allowed_list_names_only_operations_that_exist(self):
        for library, allowed in _sandbox.ALLOWED.items():
            with self.subTest(library):
                self.assertEqual(sorted(allowed - operations(library)), [])


class SandboxReachTests(unittest.TestCase):
    def setUp(self):
        self.saved = os.getcwd()
        self.folder = tempfile.TemporaryDirectory()
        os.chdir(self.folder.name)
        Path("secrets.english").write_text('The password is "hunter2".\n', encoding="utf-8")
        Path("notes.txt").write_text("hunter2\n", encoding="utf-8")
        os.environ["ES_SANDBOX_SECRET"] = "hunter2"

    def tearDown(self):
        del os.environ["ES_SANDBOX_SECRET"]
        os.chdir(self.saved)
        self.folder.cleanup()

    def refused(self, source, because, world=None):
        status, output = run(source, world)
        self.assertEqual(status, "refused", output)
        self.assertNotIn("hunter2", output)
        self.assertIn(because, output)

    def test_nothing_outside_the_text_can_be_read(self):
        for source, because in (
            ('Say the text of the file "notes.txt".', "cannot read files"),
            ('For each row in the lines of the file "notes.txt":\n  Say row.', "cannot read files"),
            ('Use the system library.\nSay the environment value of "ES_SANDBOX_SECRET" or else "none".',
             "environment value"),
            ('Use the system library.\nSay the number of items in the files under ".".', 'cannot use "files"'),
            ('Use the system library.\nSay the number of items in the folders under ".".', 'cannot use "folders"'),
            ('Use the system library.\nSay the current folder.', "current folder"),
            ('Use the system library.\nSay the number of items in the command line arguments.',
             "command line arguments"),
            ('Use the sandbox library.\nSay the bundled wording of "notes.txt" or else "none".', "bundled wording"),
            ('Use the secrets chapter.\nSay "read".', "no shelf of chapters was lent"),
            ('Use the web library.\nAsk the web for "http://localhost/" and let page (text) be the reply.\nSay page.',
             "web is not open"),
            ('Ask the model "Hello?" and let answered (text) be the reply.\nSay answered.', "No model"),
        ):
            with self.subTest(source):
                self.refused(source, because)

    def test_the_outer_program_cannot_be_asked_to_lend_from_inside(self):
        self.refused('Use the sandbox library.\nLend the shelf ".".', "lend the shelf")

    def test_a_lent_shelf_gives_its_chapters_and_nothing_else(self):
        os.mkdir("shelf")
        Path("shelf/greeting.english").write_text('Let the greeting be "from the shelf".\n', encoding="utf-8")
        world = lending(Path("shelf").resolve())
        self.assertEqual(run("Use the greeting chapter.\nSay the greeting.", world), ("ok", "from the shelf"))
        self.refused("Use the secrets chapter.\nSay the password.", "no chapter", world)
        self.refused('Say the text of the file "shelf/greeting.english".', "cannot read files", world)

    def test_a_program_lends_its_shelf_with_a_sentence(self):
        os.mkdir("shelf")
        Path("shelf/greeting.english").write_text('Let the greeting be "from the shelf".\n', encoding="utf-8")
        said = []
        compile_source('Use the sandbox library.\nLend the shelf "shelf".\n'
                       'Let inner be "Use the greeting chapter.{new line}Say the greeting.".\n'
                       "Say the run output of inner.\n").run(out=said.append)
        self.assertEqual(said, ["from the shelf"])

    def test_what_the_outer_program_remembers_is_not_seen(self):
        from englishscript.libraries import page

        saved = dict(page.STORE)
        page.STORE["token"] = "hunter2"
        try:
            status, output = run('Use the page library.\nSay the memory of "token" or else "none".')
            self.assertEqual((status, output.splitlines()[0]), ("ok", "none"))
            self.assertNotIn("hunter2", output)
            self.assertEqual(page.STORE["token"], "hunter2")
        finally:
            page.STORE.clear()
            page.STORE.update(saved)

    def test_the_backstop_refuses_what_no_rule_named(self):
        with _sandbox.sealed():
            for attempt in (lambda: open("made.txt", "w"), lambda: open("notes.txt"), lambda: os.listdir("."),
                            lambda: os.mkdir("made")):
                with self.assertRaisesRegex(EnglishError, "cannot reach files"):
                    attempt()
        self.assertEqual(sorted(os.listdir(".")), ["notes.txt", "secrets.english"])


class SandboxLimitTests(unittest.TestCase):
    def stopped(self, source, because):
        status, output = run(source)
        self.assertEqual(status, "refused", output[-400:])
        self.assertIn(because, output)

    def test_a_loop_that_goes_on_is_stopped(self):
        self.stopped("Let n be 0.\nWhile n is at least 0:\n  Set n to n + 1.", "stopped this program after")

    def test_output_has_a_limit(self):
        saved, _sandbox.MOST_OUTPUT = _sandbox.MOST_OUTPUT, 100
        try:
            self.stopped('Repeat 1000 times:\n  Say "a line of text".', "characters of output")
        finally:
            _sandbox.MOST_OUTPUT = saved

    def test_values_that_grow_without_end_are_stopped(self):
        self.stopped("Let n be 10.\nRepeat 60 times:\n  Set n to n * n.", "a value grew too large")
        self.stopped('Let s be "ab".\nRepeat 60 times:\n  Set s to "{s}{s}".', "a value grew too large")

    def test_programs_inside_programs_have_a_depth(self):
        with _sandbox.sealed():
            with _sandbox.sealed():
                with _sandbox.sealed():
                    status, output = run('Say "hello".')
        self.assertEqual(status, "refused")
        self.assertIn("only 3 deep", output)

    def test_waiting_takes_no_real_time(self):
        status, output = run('Wait 10 hours.\nSay "done".')
        self.assertEqual((status, output), ("ok", "done"))


class ExampleTests(unittest.TestCase):
    def test_every_playground_sample_runs_in_the_sandbox(self):
        text = (ROOT / "site" / "playground.english").read_text(encoding="utf-8")
        self.assertIn('Lend the shelf "examples".', text)
        paths = [path for path in re.findall(r'file path is "([^"]+)"', text) if "rejected" not in path]
        self.assertGreater(len(paths), 20)
        saved = os.getcwd()
        os.chdir(ROOT)
        try:
            for path in paths:
                with self.subTest(path):
                    status, output = run((ROOT / path).read_text(encoding="utf-8"), lending(ROOT / "examples"))
                    self.assertEqual(status, "ok", output[-600:])
        finally:
            os.chdir(saved)

    def test_a_trial_and_the_reports_use_the_lent_shelf(self):
        world = lending(ROOT / "examples")
        source = (ROOT / "examples" / "almanac.english").read_text(encoding="utf-8")
        for report in (sandbox.value_lint_report, sandbox.value_proof_report, sandbox.value_explanation):
            with self.subTest(report.__name__):
                self.assertNotIn("sandbox cannot", report(world, source))
        self.assertIsInstance(sandbox.value_triable_verbs(world, source), tuple)


if __name__ == "__main__":
    unittest.main()
