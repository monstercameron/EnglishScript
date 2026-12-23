import tempfile
import unittest
from pathlib import Path

from englishscript.describe import analyze_questions
from englishscript.eval_challenge import challenge_program
from englishscript import compile_file
from englishscript.lean_backend import emit_lean_source
from englishscript.native.c_program import emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class AnalysisReadsEveryKindOfProgram(unittest.TestCase):
    def test_structured_and_spanish_programs(self):
        for name in ("invoices.english", "tienda_es.english"):
            source = (EXAMPLES / name).read_text(encoding="utf-8")
            with self.subTest(name):
                self.assertTrue(challenge_program(source, folder=EXAMPLES, name=name, runs=5).immune_goals)
                self.assertTrue(emit_lean_source(source, folder=EXAMPLES, name=name)[1])
                analyze_questions(source, folder=EXAMPLES, name=name)

    def test_the_native_build_says_that_it_takes_no_spanish(self):
        with self.assertRaisesRegex(UnsupportedSemanticsError, "written in Spanish"):
            emit_c_program(compile_file(EXAMPLES / "tienda_es.english"))
