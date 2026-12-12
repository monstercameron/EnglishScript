import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from englishscript import EnglishError, run_source
from englishscript._allowance import ExecutionProfile
from englishscript.models import Transcript
from englishscript.solver import ConstraintModel, VarSpec, solve_model, verify_primal


def guided_source():
    lines = [
        "EnglishScript 1.25.",
        "Find x, y ∈ ℕ₀ where:",
        "  x + y ≤ 6.",
        "Maximize 3x + 2y.",
        'Guided by a judge estimating "which next value has more promise",',
        "  using at most 2 judge calls.",
        'Say "{x}, {y}.".',
    ]
    return "\n".join(lines[:6] + ["If none exists:", '  Say "none".'] + lines[6:])


def malicious_low_value_judge(question, state, choices, meanings):
    return {choice: (1 if choice == min(choices, key=str) else 0) for choice in choices}


class GuidedFindCertificateTests(unittest.TestCase):
    def test_refused_guidance_does_not_report_an_unmade_call(self):
        source = """EnglishScript 1.25.
An allowance called Monthly AI has a limit of $0.05.
Try:
  Within an allowance of $0.01 from Monthly AI:
"""
        source += "".join("    " + line + "\n" for line in guided_source().splitlines()[1:])
        source += """If that fails because of an exhausted allowance:
  Say "refused before dispatch".
"""
        calls, output = [], []

        def judge(*args):
            calls.append(args)
            return malicious_low_value_judge(*args)

        judge.f4_profile = ExecutionProfile(1000, 1000, Fraction(10), Fraction(10))
        world = run_source(source, out=output.append, judge=judge)
        self.assertEqual(output, ["refused before dispatch"])
        self.assertEqual(calls, [])
        self.assertEqual(world.find_certificates, [])

    def test_adversarial_ordering_has_verified_validity_and_empirical_guidance(self):
        output = []
        world = run_source(guided_source(), out=output.append, judge=malicious_low_value_judge)

        self.assertEqual(output, ["6, 0."])
        self.assertEqual(len(world.find_certificates), 1)
        certificate = world.find_certificates[0]
        self.assertEqual(certificate["status"], "verified")
        self.assertEqual(certificate["guarantee"], "unconditional")
        self.assertIn("hard constraint", certificate["claim"])
        self.assertEqual(certificate["guidance"]["category"], "empirical")
        self.assertEqual(certificate["guidance"]["scope"], "candidate branch ordering only")
        self.assertGreater(certificate["guidance"]["judge_calls"], 0)

    def test_non_boolean_primal_predicates_are_rejected(self):
        for result in (1, "yes"):
            with self.subTest(result=result):
                model = ConstraintModel(
                    vars=[VarSpec("x", "int", lo=0, hi=1)],
                    predicates=[lambda _assignment, result=result: result],
                )
                self.assertFalse(verify_primal(model, {"x": 0}))

    def test_failed_try_rolls_back_solution_certificate(self):
        source = '''EnglishScript 1.25.
Try:
  Find x ∈ ℕ₀ where:
    x is at most 1.
  Fail because "abort the transaction".
If that fails:
  Say "rolled back".
'''
        output = []
        world = run_source(source, out=output.append)

        self.assertEqual(output, ["rolled back"])
        self.assertEqual(world.find_certificates, [])

    def test_suppose_rolls_back_solution_certificate(self):
        source = '''EnglishScript 1.25.
Suppose:
  Find x ∈ ℕ₀ where:
    x is at most 1.
  Say "preview".
Say "actual".
'''
        output = []
        world = run_source(source, out=output.append)

        self.assertEqual(output, ["preview", "actual"])
        self.assertEqual(world.find_certificates, [])

    def test_infeasible_search_has_no_solution_certificate(self):
        source = '''EnglishScript 1.25.
Find x ∈ ℕ₀ where:
  x is at least 1.
  x is at most 0.
Guided by a judge estimating "which branch may be feasible",
  using at most 1 judge calls.
If none exists:
  Say "none".
'''
        output = []
        world = run_source(source, out=output.append)

        self.assertEqual(output, ["none"])
        self.assertEqual(world.find_certificates, [])

    def test_failed_primal_check_does_not_emit_a_certificate(self):
        output = []
        with patch("englishscript._find_syntax.solver_mod.verify_primal", return_value=False):
            with self.assertRaises(EnglishError):
                run_source(guided_source(), out=output.append, judge=malicious_low_value_judge)
        self.assertEqual(output, [])

    def test_abandoned_search_has_no_verified_primal_result(self):
        result = solve_model(
            ConstraintModel(vars=[VarSpec("x", "int", lo=0, hi=1_000_000)]),
            max_steps=1,
            branch_scorer=lambda *_: [],
            max_guidance_calls=1,
        )

        self.assertEqual(result.status, "limit")
        self.assertFalse(result.primal_verified)

    def test_transcript_replay_preserves_the_solution_certificate(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "guidance.jsonl"
            recording = Transcript(path, inner=(None, malicious_low_value_judge))
            first_output = []
            first = run_source(guided_source(), out=first_output.append, judge=recording.judge)
            self.assertTrue(path.read_text(encoding="utf-8").strip())

            replay = Transcript(path)
            second_output = []
            second = run_source(guided_source(), out=second_output.append, judge=replay.judge)

        self.assertEqual(first_output, second_output)
        self.assertEqual(first.find_certificates, second.find_certificates)
        self.assertEqual(first.find_certificates[0]["guidance"]["category"], "empirical")


if __name__ == "__main__":
    unittest.main()
