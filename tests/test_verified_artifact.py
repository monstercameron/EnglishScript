import json
import unittest
from dataclasses import replace

from englishscript import compile_source
from englishscript._verified_calculation import VerifiedCalculation
from englishscript.lexer import EnglishError


class VerifiedArtifactTests(unittest.TestCase):
    def _source(self):
        return '''EnglishScript 1.19.
Ask the model for a verified calculation (number) called half for "half the amount":
  Inputs:
    The amount (number, at least 0).
  In every case, the answer is at most amount.
Let result be half with amount as 8.
Say result.
'''

    def test_public_model_path_keeps_canonical_ast_and_proof_digest(self):
        source = self._source()

        def model(*_args):
            return "The answer is amount divided by 2."

        output = []
        program = compile_source(source)
        world = program.run(output.append, model=model, testing=True)
        spec = program.compiler.verified_calculations["half"]
        artifact = world.globals.get(spec["slot"])

        self.assertIsInstance(artifact, VerifiedCalculation)
        ast = json.loads(artifact.canonical_ast)
        self.assertEqual(ast[0]["node"], "SReturn")
        self.assertEqual(ast[0]["fields"]["expr"]["node"], "SBin")
        self.assertEqual(len(artifact.proof_digest), 64)
        self.assertTrue(all(ch in "0123456789abcdef" for ch in artifact.proof_digest))
        self.assertEqual(output, ["4"])

    def test_piecewise_if_otherwise_is_in_the_closed_fragment(self):
        source = self._source()

        def model(*_args):
            return "If amount is more than 10:\n  The answer is 10.\nOtherwise:\n  The answer is amount."

        output = []
        compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["8"])

    def test_artifact_tampering_is_rejected_before_evaluation(self):
        def model(*_args):
            return "The answer is amount divided by 2."

        program = compile_source(self._source())
        world = program.run(lambda _text: None, model=model, testing=True)
        spec = program.compiler.verified_calculations["half"]
        artifact = world.globals.get(spec["slot"])
        object.__setattr__(artifact, "canonical_ast", "[]")

        with self.assertRaisesRegex(ValueError, "artifact has been changed"):
            artifact.evaluator({"amount": 8})

    def test_copied_artifact_fields_are_checked_against_the_copy(self):
        def model(*_args):
            return "The answer is amount divided by 2."

        program = compile_source(self._source())
        world = program.run(lambda _text: None, model=model, testing=True)
        spec = program.compiler.verified_calculations["half"]
        artifact = world.globals.get(spec["slot"])
        changed = replace(artifact, source="The answer is amount.")

        with self.assertRaisesRegex(ValueError, "artifact has been changed"):
            changed.evaluator({"amount": 8})
        self.assertEqual(artifact.evaluator({"amount": 8}), 4)

    def test_local_assignment_is_rejected_and_model_retries(self):
        calls = []

        def model(*_args):
            calls.append(1)
            return "Let half be amount divided by 2.\nThe answer is half."

        with self.assertRaises(EnglishError) as raised:
            compile_source(self._source()).run(
                lambda _text: None, model=model, testing=True
            )

        self.assertEqual(len(calls), 3)
        self.assertIn("only exact values, declared inputs, arithmetic, logic", raised.exception.message)


if __name__ == "__main__":
    unittest.main()
