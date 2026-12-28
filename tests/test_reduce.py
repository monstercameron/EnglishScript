import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from englishscript import _reduce, _reduce_tree

FIXTURES = Path(__file__).parent / "fixtures" / "reduce"
PACKAGE = Path(_reduce.__file__).parent


class ReduceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, folder)
        cls.package = Path(folder) / "englishscript"
        shutil.copytree(PACKAGE, cls.package)
        environment = {key: value for key, value in os.environ.items() if key != "PYTHONDONTWRITEBYTECODE"}
        subprocess.run([sys.executable, "-c", "import englishscript._reduce_worker, englishscript.models, englishscript.compiler"],
                       cwd=folder, env=environment, check=True)

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)

    def program(self, source, name="main.english"):
        path = self.folder / name
        path.write_text(source, encoding="utf-8")
        return path

    def reduce(self, *arguments, package=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = _reduce.main([str(argument) for argument in arguments], package or self.package)
        return status, out.getvalue(), err.getvalue()

    def made(self, name="made"):
        folder = self.folder / name
        return {str(path.relative_to(folder)): path.read_text(encoding="utf-8")
                for path in folder.rglob("*") if path.is_file()}

    def report(self):
        return json.loads(self.made()["reduction.json"])

    def test_a_failed_named_example_keeps_both_features_and_drops_the_rest(self):
        before = {path.name: path.read_bytes() for path in FIXTURES.iterdir()}
        status, out, err = self.reduce(FIXTURES / "desk.english", "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        made = self.made()
        source = made["desk.english"]
        for kept in ("Whenever an account's balance changes:", "If the account's tally is more than 1:",
                     "Add the amount to the account's balance.", 'Example "Duplicate charge":'):
            self.assertIn(kept, source)
        self.assertEqual(source.count("Credit Ada by 5."), 2)
        for gone in ("area", "shout", "dock", "One charge", "chapter", "Bob"):
            self.assertNotIn(gone, source)
        self.assertEqual(set(made), {"desk.english", "failure.json", "reduction.json"})
        report = self.report()
        self.assertEqual(report["status"], "complete")
        self.assertNotIn("note", report)
        original = (FIXTURES / "desk.english").read_text().splitlines()
        for span, line in zip(report["spans"], source.splitlines(), strict=True):
            self.assertEqual(original[span["original_line"] - 1], line)
        self.assertEqual({path.name: path.read_bytes() for path in FIXTURES.iterdir()}, before)
        status, out, _ = self.reduce("--replay-folder", self.folder / "made")
        self.assertEqual(status, 0)
        self.assertIn("Reproduced", out)

    def test_a_diagnostic_keeps_the_sentences_that_cause_it(self):
        status, out, err = self.reduce(FIXTURES / "clinic.english", "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        self.assertIn("use --keep LINE for each line that makes the program right", out)
        self.assertIn(self.report()["note"], out)
        source = self.made()["clinic.english"]
        self.assertIn("private illness", source)
        self.assertIn("Add 1 to visits.", source)
        self.assertNotIn("area", source)
        self.assertNotIn("greet", source.lower())
        self.assertEqual(self.report()["command"], "python -m englishscript clinic.english --check")
        self.assertEqual(self.report()["dependencies"]["missing"], [])

    def test_no_live_model_is_asked(self):
        path = self.program('Ask the model "How is it?" and let r (text) be the reply.\nLet x be 1.\nSay r.\n')
        status, out, _ = self.reduce(path, "--phase", "run", "--output", self.folder / "made")
        self.assertEqual(status, 0)
        self.assertIn("No model is listening.", out)
        status, out, _ = self.reduce(path, "--sends", "How is it", "--reply", "fine", "--output", self.folder / "asked")
        self.assertEqual(status, 0)
        self.assertEqual(self.made("asked")["main.english"].count("\n"), 1)

    def test_recorded_answers_are_replayed_and_left_alone(self):
        path = self.program('Let x be 3.\nAsk the model "How is it?" and let r (text) be the reply.\nSay r.\n')
        entry = {"kind": "ask", "question": "How is it?", "state": None, "answer": "wrong"}
        answers = self.program(json.dumps(entry) + "\n", "answers.jsonl")
        before = answers.read_bytes()
        status, _, err = self.reduce(path, "--prints", "wrong", "--model", f"replay:{answers}", "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(self.made()["main.english"].splitlines(),
                         ['Ask the model "How is it?" and let r (text) be the reply.', "Say r."])
        self.assertEqual(self.made()["answers.jsonl"].encode(), before)
        self.assertEqual(answers.read_bytes(), before)

    def test_a_trial_that_only_loses_a_chapter_is_rejected(self):
        path = self.program("Use the rates chapter.\nLet total be the base rate / 0.\n")
        self.program("Let the base rate be 7.\nLet spare be 2.\n", "rates.english")
        status, _, err = self.reduce(path, "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        made = self.made()
        self.assertIn("Use the rates chapter.", made["main.english"])
        self.assertIn("base rate", made["rates.english"])
        self.assertNotIn("spare", made["rates.english"])

    def test_similar_failures_with_different_owners_stay_apart(self):
        source = ('Use structured English.\nLet n be 1.\nExample "First":\n  Let seen be n.\n  Expect seen to be 2.\n'
                  'Example "Second":\n  Let seen be n.\n  Expect seen to be 2.\n')
        path = self.program(source)
        status, _, _ = self.reduce(path, "--example", "Second", "--output", self.folder / "made")
        self.assertEqual(status, 0)
        self.assertIn('"Second"', self.made()["main.english"])
        self.assertNotIn('"First"', self.made()["main.english"])
        program, _ = _reduce_tree.Program.read({"main.english": source})
        found = [{"kind": "example", "phase": "test", "code": "example", "message": "In fact, seen is 1.", "callers": [],
                  "scenario": None, "at": {"file": None, "line": line, "sentence": "Expect seen to be 2.", "span": None}}
                 for line in (5, 8)]
        first, second = (_reduce.signature(item, program, "main.english") for item in found)
        self.assertNotEqual(first, second)

    def test_a_changing_result_is_refused_before_reducing(self):
        path = self.program("Use the random library.\nDraw a whole number from 1 to 1000000 and let n be the result.\n"
                            'Say "n is {n}".\n')
        status, _, err = self.reduce(path, "--prints", "n is", "--output", self.folder / "made")
        self.assertEqual(status, 1)
        self.assertIn("did not fail the same way", err)
        self.assertFalse((self.folder / "made").exists())
        status, _, _ = self.reduce(path, "--prints", "n is", "--seed", "4", "--output", self.folder / "made")
        self.assertEqual(status, 0)

    def test_the_limit_leaves_the_last_verified_program(self):
        status, out, _ = self.reduce(FIXTURES / "clinic.english", "--limit", "3", "--output", self.folder / "made")
        self.assertEqual(status, 0)
        self.assertIn("Incomplete", out)
        report = self.report()
        self.assertEqual((report["status"], report["trials"]), ("incomplete", 3))
        self.assertEqual(self.reduce("--replay-folder", self.folder / "made")[0], 0)

    def test_an_existing_output_is_left_alone(self):
        (self.folder / "made").mkdir()
        (self.folder / "made" / "mine.txt").write_text("mine")
        status, _, err = self.reduce(FIXTURES / "clinic.english", "--output", self.folder / "made")
        self.assertEqual(status, 1)
        self.assertIn("already exists", err)
        self.assertEqual(self.made(), {"mine.txt": "mine"})

    def test_a_missing_file_is_listed_and_an_outside_write_is_refused(self):
        outside = self.folder / "outside.txt"
        path = self.program(f'Try:\n  Write "x" to the file "{outside}".\nIf that fails:\n  Let spare be 1.\n'
                            'Let prices be the lines of the file "prices.txt".\nSay "ok".\n')
        status, out, err = self.reduce(path, "--phase", "run", "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""), out)
        self.assertFalse(outside.exists())
        self.assertEqual(self.report()["dependencies"]["missing"], ["prices.txt"])

    def test_a_crash_needs_its_own_mode(self):
        package = self.folder / "compiler" / "englishscript"
        shutil.copytree(self.package, package)
        compiler = package / "compiler.py"
        text = compiler.read_text(encoding="utf-8")
        place = "    def example(self, s):\n"
        self.assertEqual(text.count(place), 1)
        compiler.write_text(text.replace(place, place + "        if self.kinds.get('dock'):\n            {}['berth']\n"),
                            encoding="utf-8")
        path = self.program("Let x be 1.\nA dock has a load (number).\nTo wave:\n  Say x.\nFor example, x is 1.\nSay x.\n")
        status, _, err = self.reduce(path, "--output", self.folder / "made", package=package)
        self.assertEqual(status, 1)
        self.assertIn("--crash", err)
        status, _, err = self.reduce(path, "--crash", "--output", self.folder / "made", package=package)
        self.assertEqual((status, err), (0, ""))
        lines = self.made()["main.english"].splitlines()
        self.assertIn("A dock has a load (number).", lines)
        self.assertNotIn("To wave:", lines)
        failure = json.loads(self.made()["failure.json"])["failure"]
        self.assertEqual((failure["code"], failure["where"]), ("KeyError", "compiler.py, example"))

    def test_a_captured_failure_is_reduced_and_checked_against_its_source(self):
        path = self.program('Let x be 5.\nTo greet:\n  Say "hi".\nLet z be x / 0.\n')
        captured = self.folder / "selected.json"
        self.assertEqual(self.reduce(path, "--write-failure", captured)[0], 0)
        status, _, err = self.reduce(path, "--failure", captured, "--output", self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        self.assertEqual(len(self.made()["main.english"].splitlines()), 2)
        path.write_text("Let z be 1 / 0.\n")
        status, _, err = self.reduce(path, "--failure", captured, "--output", self.folder / "again")
        self.assertEqual(status, 1)
        self.assertIn("another version", err)

    def test_redacted_values_are_verified_again(self):
        path = self.program('Let owner be "Jo Smith".\nLet key be "sk-abcdefghijklmnop1234".\n'
                            'Say "{owner} {key}".\nLet z be 1 / 0.\n')
        status, _, err = self.reduce(path, "--keep", 3, "--limit", 1, "--redact", "Jo Smith", "--output",
                                     self.folder / "made")
        self.assertEqual((status, err), (0, ""))
        everything = "".join(self.made().values())
        self.assertNotIn("Jo Smith", everything)
        self.assertNotIn("sk-abc", everything)
        self.assertEqual(self.report()["redacted"], 2)
        self.assertEqual(self.reduce("--replay-folder", self.folder / "made")[0], 0)


if __name__ == "__main__":
    unittest.main()
