import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from englishscript import run_source
from englishscript.__main__ import main
from englishscript.describe import build_certificate, describe_program


GUIDED_MULTI_SOURCE = '''EnglishScript 1.25.
Find x, y, z ∈ ℕ₀ where:
  x ≤ 3.
  y ≤ 3.
  z ≤ 3.
  x + y + z = 7.
Maximize 3x + 2y + z.
Guided by a judge estimating "which next value has more promise",
  using at most 1 judge calls.
If none exists:
  Say "none".
Say "{x}, {y}, {z}.".
'''

TWO_GUIDED_SOURCE = '''EnglishScript 1.25.
To choose best level, giving (number):
  Find k ∈ ℕ₀ where:
    k ≤ 4.
  Maximize k.
  Guided by a judge estimating "which level fits best",
    using at most 2 judge calls.
  If none exists:
    The answer is 0.
  The answer is k.
Find x, y ∈ ℕ₀ where:
  x + y ≤ 6.
Maximize 3x + 2y.
Guided by a judge estimating "which next value has more promise",
  using at most 3 judge calls.
If none exists:
  Say "none".
Say "{x}, {y}.".
'''

UNGUIDED_SOURCE = '''EnglishScript 1.25.
Find x ∈ ℕ₀ where:
  x ≤ 3.
Maximize x.
If none exists:
  Say "none".
Say "{x}.".
'''


class GuidedFindGuaranteeReportTests(unittest.TestCase):
    def test_certificate_cli_lists_guided_find_exact_check_and_order_only_guidance(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "guided.english"
            path.write_text(GUIDED_MULTI_SOURCE, encoding="utf-8")

            md_out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(md_out), contextlib.redirect_stderr(err):
                code = main([str(path), "--certificate"])
            self.assertEqual(code, 0, err.getvalue())
            md = md_out.getvalue()
            self.assertIn("## Guided Searches", md)
            self.assertIn("Find x, y, z ∈ ℕ₀ where:", md)
            self.assertIn("checked exactly against every variable domain, hard constraint, and predicate", md)
            self.assertIn("judge only affected the order of the search", md)
            self.assertIn("at most 1 judge call", md)

            json_out = io.StringIO()
            with contextlib.redirect_stdout(json_out), contextlib.redirect_stderr(err):
                code_json = main([str(path), "--certificate", "--format", "json"])
            self.assertEqual(code_json, 0, err.getvalue())
            payload = json.loads(json_out.getvalue())
            self.assertEqual(len(payload["guided_finds"]), 1)
            entry = payload["guided_finds"][0]
            self.assertEqual(entry["line"], 2)
            self.assertEqual(entry["max_judge_calls"], 1)
            self.assertEqual(entry["solution_validity"], "exact")
            self.assertEqual(entry["guidance_scope"], "search order only")
            self.assertTrue(any(item["kind"] == "guided_find" for item in payload["unconditional"]))
            self.assertTrue(any(item["category"] == "guided_find_ordering" for item in payload["empirical"]))

    def test_multiple_guided_finds_including_inside_verbs_are_all_listed(self):
        cert = build_certificate(TWO_GUIDED_SOURCE, name="two.english")
        self.assertEqual(len(cert.guided_finds), 2)
        self.assertEqual([item["max_judge_calls"] for item in cert.guided_finds], [2, 3])
        self.assertEqual(len([u for u in cert.unconditional if u["kind"] == "guided_find"]), 2)
        self.assertEqual(len([e for e in cert.empirical if e["category"] == "guided_find_ordering"]), 2)

        described = describe_program(TWO_GUIDED_SOURCE, name="two.english")
        self.assertIn("## Guided Searches", described)
        self.assertIn("Find k ∈ ℕ₀ where:", described)
        self.assertIn("Find x, y ∈ ℕ₀ where:", described)

        unguided = build_certificate(UNGUIDED_SOURCE, name="unguided.english")
        self.assertEqual(unguided.guided_finds, [])

    def test_exhausting_judge_calls_falls_back_without_error(self):
        calls_cap1 = []

        def adversarial_judge(question, state, choices, meanings):
            calls_cap1.append(list(choices))
            return {choice: (1 if choice == min(choices, key=int) else 0) for choice in choices}

        out_cap1 = []
        world_cap1 = run_source(GUIDED_MULTI_SOURCE, out=out_cap1.append, judge=adversarial_judge)
        self.assertEqual(out_cap1, ["3, 3, 1."])
        self.assertEqual(len(calls_cap1), 1)
        self.assertEqual(world_cap1.find_certificates[0]["guidance"]["judge_calls"], 1)

        calls_cap10 = []
        wider_source = GUIDED_MULTI_SOURCE.replace("using at most 1 judge calls", "using at most 10 judge calls")

        def counting_judge(question, state, choices, meanings):
            calls_cap10.append(list(choices))
            return {choice: (1 if choice == min(choices, key=int) else 0) for choice in choices}

        out_cap10 = []
        run_source(wider_source, out=out_cap10.append, judge=counting_judge)
        self.assertEqual(out_cap10, ["3, 3, 1."])
        self.assertGreater(len(calls_cap10), 1)


if __name__ == "__main__":
    unittest.main()
