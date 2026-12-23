from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from englishscript import compile_source
from englishscript.native.c_program import build_c_program, emit_c_program
from englishscript.native.ir import UnsupportedSemanticsError
from englishscript.prover import SAsk


class AskingNativeTests(unittest.TestCase):
    def compare(self, source, piped):
        with tempfile.TemporaryDirectory(prefix="es-asking-") as folder:
            script = Path(folder) / "program.english"
            binary = Path(folder) / "program"
            script.write_text(source, encoding="utf-8")
            program = compile_source(source, name=str(script))
            build_c_program(program, binary, source_name=str(script), optimize="O1")
            data = piped.encode("utf-8") if isinstance(piped, str) else piped
            expected = subprocess.run(
                [sys.executable, "-m", "englishscript", str(script)],
                input=data,
                capture_output=True,
                check=False,
                timeout=30,
            )
            actual = subprocess.run(
                [str(binary)],
                input=data,
                capture_output=True,
                check=False,
                timeout=30,
            )
            self.assertEqual(
                (actual.returncode, actual.stdout, actual.stderr),
                (expected.returncode, expected.stdout, expected.stderr),
            )
            return actual

    def test_long_and_short_forms_with_dynamic_prompt(self):
        source = (
            'Ask "Who?" and let the person (text) be the reply.\n'
            'Ask "Hi {person}, how old?" for age (number).\n'
            'Say "{person} is {age}.".\n'
        )
        result = self.compare(source, "Ada\n36\n")
        self.assertEqual(result.stdout, b"Who? Hi Ada, how old? Ada is 36.\n")

    def test_text_empty_accents_newlines_and_long_line(self):
        source = (
            'Ask "First?" for first (text).\n'
            'Ask "Second?" for second (text).\n'
            'Ask "Third?" for third (text).\n'
            'Ask "Fourth?" for fourth (text).\n'
            'Say "[{first}][{second}][{third}][{fourth}]".\n'
        )
        long_text = "é" * 5000
        self.compare(source, b"\ncaf\xc3\xa9\r\na\r\r\n" + long_text.encode("utf-8") + b"\n")
        self.compare('Ask "Line?" for line (text).\nSay "[{line}]".\n', b"a\rb\n")
        self.compare('Ask "Line?" for line (text).\nSay "[{line}]".\n', b"no newline")
        self.compare('Ask "Num?" for num (number).\nSay "{num}".\n', b"x" * 5000 + b"\n42\n")

    def test_numbers_valid_and_invalid(self):
        source = (
            'Ask "N1?" for n1 (number).\n'
            'Ask "N2?" for n2 (number).\n'
            'Ask "N3?" for n3 (number).\n'
            'Ask "N4?" for n4 (number).\n'
            'Ask "N5?" for n5 (number).\n'
            'Ask "N6?" for n6 (number).\n'
            'Say "{n1} | {n2} | {n3} | {n4} | {n5} | {n6}".\n'
        )
        inputs = "\n".join([
            "",
            "1e5",
            "0,123",
            "1,23",
            "1234,567",
            "1.",
            ".5",
            "+5",
            "1,234.50",
            "-3",
            "007",
            " 7 ",
            "-0",
            "\u00a012.25\u00a0",
        ]) + "\n"
        self.compare(source, inputs)

    def test_big_numbers_exact_arithmetic(self):
        source = (
            'Ask "Big?" for big (number).\n'
            'Let doubled be big * 2.\n'
            'Say "{big} -> {doubled}".\n'
            'Ask "Tiny?" for tiny (number).\n'
            'Let scaled be tiny * 100000000000000000000.\n'
            'Say "{scaled}".\n'
        )
        inputs = (
            "1234567890123456789012345678901234567890\n"
            "0.00000000000000000005\n"
        )
        self.compare(source, inputs)

    def test_money_valid_and_invalid(self):
        source = (
            'Ask "M1?" for m1 (money).\n'
            'Ask "M2?" for m2 (money).\n'
            'Ask "M3?" for m3 (money).\n'
            'Ask "M4?" for m4 (money).\n'
            'Ask "M5?" for m5 (money).\n'
            'Say "{m1} | {m2} | {m3} | {m4} | {m5}".\n'
        )
        inputs = "\n".join([
            "$-5",
            "--5",
            "$5 USD",
            "5 usd",
            "",
            "$5",
            "-$2.50",
            "- $ 2.50",
            "5 USD",
            "-5  USD",
        ]) + "\n"
        self.compare(source, inputs)

    def test_percent_and_yes_no(self):
        source = (
            'Ask "Rate?" for rate (percent).\n'
            'Ask "Neg?" for neg (percent).\n'
            'Ask "Ok?" for ok (yes or no).\n'
            'Ask "Decline?" for decline (yes or no).\n'
            'Say "{rate} | {neg} | {ok} | {decline}".\n'
        )
        inputs = "\n".join([
            "10",
            "%",
            "10%",
            "-2.5 %",
            "maybe",
            "",
            "YES",
            "n",
        ]) + "\n"
        self.compare(source, inputs)

    def test_end_of_input_and_examples(self):
        source = (
            'Let sample be 1.\n'
            'For example, sample is 1.\n'
            'Ask "First?" for first (number).\n'
            'Ask "Second?" for second (number).\n'
            'Say "{first} {second}".\n'
        )
        self.compare(source, b"")
        self.compare(source, b"bad\n")
        self.compare(source, b"5\n")
        self.compare(source, b"5\nbad\n")

    def test_unsupported_questions_are_refused(self):
        cases = [
            'Ask the model "Hello?" and let the greeting (text) be the reply.\n',
            'A score is a number that is at least 1.\nAsk "Score?" for s (score).\n',
            'A code looks like 3 digits.\nAsk "Code?" for c (code).\n',
            'Ask "Day?" for day (date).\n',
            'Ask "Scores?" for scores (list of numbers) as JSON.\n',
            'Ask "Cost?" for cost (EUR).\n',
        ]
        for source in cases:
            with self.subTest(source=source.splitlines()[0]):
                program = compile_source(source, name="refused.english")
                with self.assertRaises(UnsupportedSemanticsError):
                    emit_c_program(program, "refused.english")

    def test_sask_without_detail_or_unknown_source_is_refused(self):
        program = compile_source('Ask "Hi?" for hi (text).\n', name="detail.english")
        original = program.steps[0].sym
        program.steps[0].sym = SAsk(original.slot, original.name, "ask", original.type_, original.line)
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(program, "detail.english")
        program.steps[0].sym = SAsk(original.slot, original.name, "other", original.type_, original.line)
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(program, "detail.english")

    def test_judge_is_refused(self):
        source = (
            'Judge "Is the tone urgent?" about "Please reply today." and let the urgency (percent) be the chance.\n'
        )
        program = compile_source(source, name="judge.english")
        with self.assertRaises(UnsupportedSemanticsError):
            emit_c_program(program, "judge.english")


if __name__ == "__main__":
    unittest.main()
