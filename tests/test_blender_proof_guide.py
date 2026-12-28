import contextlib
import io
import re
import shlex
import tempfile
import unittest
from pathlib import Path

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main
from englishscript._migrations import parse_upgrade
from englishscript.compiler import prove_source

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "PROOFS.md"
TEXT = GUIDE.read_text(encoding="utf-8")
FENCES = re.findall(r"^```([\w-]*)\n(.*?)^```", TEXT, re.M | re.S)
NEEDS_LEAN = "$ python -m englishscript native bank.english --backend lean"


def command(arguments):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
        try:
            code = main(arguments)
        except SystemExit as stopped:
            code = stopped.code
    return code, out.getvalue()


def programs(kind):
    return [body for language, body in FENCES if language == kind]


def starting(words, kind="englishscript"):
    return next(body for body in programs(kind) if body.startswith(words))


class ProofGuideTests(unittest.TestCase):
    def test_every_fence_has_a_known_kind(self):
        self.assertEqual(
            {language for language, _ in FENCES},
            {"englishscript", "refused", "text", "bash"},
        )
        self.assertGreater(len(programs("englishscript")), 20)

    def test_every_accepted_program_compiles_and_its_promises_hold(self):
        for body in programs("englishscript"):
            with self.subTest(body.splitlines()[0]):
                if body.startswith("Upgrade "):
                    parse_upgrade(body)
                    continue
                compile_source(body)
                for result in prove_source(body)[0]:
                    if result.status != "holds":
                        self.assertIn("never", result.message)

    def test_every_refused_program_is_refused(self):
        for body in programs("refused"):
            with self.subTest(body.splitlines()[0]):
                with self.assertRaises(EnglishError):
                    compile_source(body)

    def test_the_output_shown_is_the_output_given(self):
        shown = 0
        before = None
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "program.english"
            for language, body in FENCES:
                if language in ("englishscript", "refused"):
                    before = body
                if language != "text" or "<" in body or body.startswith(NEEDS_LEAN):
                    continue
                arguments = [str(path), "--prove"]
                if "Branch" in body:
                    before = starting("Ask \"How many seats?\"")
                    arguments += ["--explain-proof", "4"]
                path.write_text(before, encoding="utf-8")
                _, said = command(arguments)
                for line in body.splitlines():
                    self.assertIn(line.strip(), said)
                shown += 1
        self.assertEqual(shown, 4)

    def test_every_command_can_be_run(self):
        lines = [line for body in programs("bash") for line in body.splitlines()]
        self.assertGreaterEqual(len(lines), 5)
        with tempfile.TemporaryDirectory() as folder:
            seats = Path(folder) / "seats.english"
            seats.write_text(starting("Ask", "refused"), encoding="utf-8")
            with contextlib.chdir(folder):
                for line in lines:
                    if "--prover lean" in line:
                        continue
                    with self.subTest(line):
                        words = shlex.split(line)
                        self.assertEqual(words[:3], ["python", "-m", "englishscript"])
                        code, said = command(words[3:])
                        self.assertNotIn("Traceback", said)
                        self.assertNotIn("usage", said.lower())
                        self.assertEqual(code, 1, said)
                self.assertTrue(Path("failures.json").exists())
                self.assertTrue(Path("case.txt").exists())

    def test_a_kept_case_with_recorded_answers_is_run_again(self):
        broken = starting("An outcome is", "refused")
        mended = starting("An outcome is")
        with tempfile.TemporaryDirectory() as folder:
            path, cases = Path(folder) / "spam.english", str(Path(folder) / "cases.json")
            path.write_text(broken, encoding="utf-8")
            command([str(path), "--prove", "--write-cases", cases])
            self.assertEqual(command([str(path), "--recheck-cases", cases])[0], 1)
            path.write_text(mended, encoding="utf-8")
            code, said = command([str(path), "--recheck-cases", cases])
            self.assertEqual(code, 0, said)

    def test_a_judge_that_gives_every_choice_no_chance(self):
        said = []
        source = starting("A rating is one of")
        compile_source(source).run(out=said.append, judge=lambda q, state, choices, m: dict.fromkeys(choices, 0.0))
        self.assertEqual(said, ["0%"])

    def test_the_claims_made_in_the_text(self):
        square = "Let estimate be from -2 to 3.\nLet square be estimate * estimate.\n"
        for claim, status in (
            ("square is always at most 9", "holds"),
            ("square could be more than 8", "unknown"),
        ):
            with self.subTest(claim):
                results = prove_source(square + f"In every case, {claim}.\n")[0]
                self.assertEqual([r.status for r in results], [status])
        delay = starting("Use structured English.\nA priority").replace("at most 2", "at most 0")
        self.assertEqual(prove_source(delay)[0][-1].status, "fails")
        rate = starting("To calculate rate")
        exact = rate[: rate.rindex("In every case")] + "In every case, result is 10.\n"
        by_text = {r.line.text.strip(): r.status for r in prove_source(exact)[0]}
        self.assertEqual(by_text["In every case, result is 10."], "fails")
        fallback = starting("Propose until").replace("Set seats to 1", "Set seats to 0")
        self.assertEqual(prove_source(fallback)[0][-1].status, "fails")
        squares = next(p for p in programs("refused") if p.startswith("To combine"))
        self.assertEqual([r.status for r in prove_source(squares)[0]], ["unknown"])

    def test_links_and_headings(self):
        for heading in (
            "## What does reversing a patch prove?",
            "### What if the model never gives a usable answer?",
            "## What does Lean check?",
        ):
            self.assertIn(heading + "\n", TEXT)
        for target in re.findall(r"\]\(([^)#]+)", TEXT):
            if "://" not in target:
                self.assertTrue((ROOT / "docs" / target).exists(), target)


if __name__ == "__main__":
    unittest.main()
