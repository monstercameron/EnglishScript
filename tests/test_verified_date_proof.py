import unittest

from englishscript import compile_source
from englishscript.lexer import EnglishError


class VerifiedDateProofTests(unittest.TestCase):
    def _source(self, proof, *, bound="", call_date="2026-03-01"):
        bound_text = f", {bound}" if bound else ""
        return f'''EnglishScript 1.19.
Ask the model for a verified calculation (date) called keep date for "date rule":
  Inputs:
    The start (date{bound_text}).
  In every case, {proof}.
Let kept be keep date with start as the date "{call_date}".
Say kept.
'''

    def test_public_path_proves_date_identity_and_constant(self):
        examples = (
            ("the answer is start", "The answer is start.", False),
            ('the answer is the date "2026-03-01"', 'The answer is the date "2026-03-01".', True),
        )
        for proof, body, has_date_literal in examples:
            with self.subTest(proof=proof):
                output = []
                program = compile_source(self._source(proof))
                world = program.run(output.append, model=lambda *_args: body, testing=True)
                spec = program.compiler.verified_calculations["keep date"]
                artifact = world.globals.get(spec["slot"])
                self.assertEqual(output, ["2026-03-01"])
                self.assertEqual(artifact.proof_summary["status"], "holds")
                if has_date_literal:
                    self.assertIn('"date":"2026-03-01"', artifact.canonical_ast)

    def test_date_order_comparison_uses_bounded_calendar_days(self):
        source = self._source(
            'the answer comes after the date "2025-12-31"',
            bound='between the date "2026-01-01" and the date "2026-12-31"',
        )
        output = []
        compile_source(source).run(output.append, model=lambda *_args: "The answer is start.", testing=True)
        self.assertEqual(output, ["2026-03-01"])

    def test_false_date_order_reports_a_real_date_counterexample_to_model(self):
        prompts = []
        source = self._source('the answer comes after start')

        def model(question, about, shape, complaint):
            prompts.append((about, complaint))
            return 'The answer is the date "2026-03-01".'

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda _text: None, model=model, testing=True)

        self.assertEqual(len(prompts), 3)
        self.assertIn("2026-03-01", prompts[1][0])
        self.assertIn("previous reply was rejected", prompts[1][0])
        self.assertIn("start starts at 2026-03-01", raised.exception.message)

    def test_calendar_difference_stays_unknown(self):
        source = '''EnglishScript 1.19.
Ask the model for a verified calculation (number) called days between for "calendar difference":
  Inputs:
    The start (date).
  In every case, the answer is at most 0.
Let days be days between with start as the date "2026-03-01".
'''
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(
                lambda _text: None,
                model=lambda *_args: 'The answer is the days from start to the date "2026-03-01".',
                testing=True,
            )
        self.assertIn("can't tell", raised.exception.message.lower())


if __name__ == "__main__":
    unittest.main()
