import asyncio
import unittest

from englishscript import EnglishError, compile_source, run_source


def _source(extra=()):
    lines = [
        "EnglishScript 1.25.",
        "Find x, y ∈ ℕ₀ where:",
        "  x + y ≤ 6.",
        "Maximize 3x + 2y.",
        'Guided by a judge estimating "which next value has more promise",',
        "  using at most 2 judge calls.",
        "If none exists:",
        '  Fail because "No solution.".',
        'Say "{x}, {y}.".',
    ]
    if extra:
        lines[5] = f"  using at most {extra[0]} judge calls."
    return "\n".join(lines)


class TestGuidedExactFind(unittest.TestCase):
    def test_guidance_reorders_candidates_but_keeps_exact_optimum(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append((question, state, list(choices)))
            return {choice: (1 if choice == max(choices, key=int) else 0) for choice in choices}

        out = []
        run_source(_source(), out=out.append, judge=judge)
        self.assertEqual(out, ["6, 0."])
        self.assertLessEqual(len(calls), 2)
        self.assertTrue(all("promise" in question for question, _, _ in calls))

    def test_malformed_judgement_falls_back_and_is_exact(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append(choices)
            return {"invented branch": 1}

        out = []
        run_source(_source(), out=out.append, judge=judge)
        self.assertEqual(out, ["6, 0."])
        self.assertGreater(len(calls), 0)

    def test_adversarial_valid_judgement_cannot_change_the_exact_optimum(self):
        def judge(question, state, choices, meanings):
            return {choice: (1 if choice == min(choices, key=int) else 0) for choice in choices}

        out = []
        run_source(_source(), out=out.append, judge=judge)
        self.assertEqual(out, ["6, 0."])

    def test_missing_judge_uses_deterministic_exact_search(self):
        out = []
        run_source(_source(), out=out.append)
        self.assertEqual(out, ["6, 0."])

    def test_call_cap_is_compile_time_and_bounded(self):
        calls = []

        def judge(question, state, choices, meanings):
            calls.append(choices)
            return {choice: 1 / len(choices) for choice in choices}

        out = []
        run_source(_source((1,)), out=out.append, judge=judge)
        self.assertEqual(out, ["6, 0."])
        self.assertLessEqual(len(calls), 1)
        for count in (0, 201):
            with self.assertRaises(EnglishError):
                run_source(_source((count,)), out=lambda _: None, judge=judge)

    def test_missing_call_cap_is_refused(self):
        source = _source().replace(
            'Guided by a judge estimating "which next value has more promise",',
            'Guided by a judge estimating "which next value has more promise".',
        )
        source = source.replace("  using at most 2 judge calls.\n", "")
        with self.assertRaises(EnglishError) as ctx:
            run_source(source, out=lambda _: None, judge=lambda *args: {})
        self.assertIn("using at most", ctx.exception.message)

    def test_private_guidance_is_refused_before_the_judge_is_called(self):
        source = "\n".join([
            "EnglishScript 1.25.",
            "A user has a private secret (text).",
            'There is a user called Ada whose secret is "hidden".',
            "Find x ∈ ℕ₀ where:",
            "  x is at most 1.",
            'Guided by a judge estimating "which choice suits {Ada\'s secret}",',
            "  using at most 1 judge calls.",
            'Say "{x}.".',
        ])
        with self.assertRaises(EnglishError) as ctx:
            run_source(source, out=lambda _: None, judge=lambda *args: {})
        self.assertIn("private", ctx.exception.message.lower())

    def test_private_find_constraints_cannot_be_sent_as_branch_state(self):
        source = "\n".join([
            "EnglishScript 1.25.",
            "A user has a private ceiling (number).",
            'There is a user called Ada whose ceiling is 2.',
            "Find whole numbers x at least 0 where:",
            "  x ≤ Ada's ceiling.",
            'Guided by a judge estimating "which next value has promise", using at most 1 judge calls.',
            "Say x.",
        ])
        with self.assertRaises(EnglishError) as ctx:
            run_source(source, out=lambda _: None, judge=lambda *args: {})
        self.assertIn("protected values", ctx.exception.message)

    def test_async_judge_is_closed_and_search_falls_back(self):
        async def judge(question, state, choices, meanings):
            return {choice: 1 for choice in choices}

        out = []
        asyncio.run(compile_source(_source()).run_async(out=out.append, judge=judge))
        self.assertEqual(out, ["6, 0."])


if __name__ == "__main__":
    unittest.main()
