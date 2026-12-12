import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source
from englishscript._panels import PanelError, PanelJudgeBinding, parse_panel_definition


PANEL_SOURCE = '''A review panel has perspectives:
  "financial advisor" using "first reader".
  "customer advocate" using "second reader".
  "operations manager" using "third reader".
'''

PROGRAM_SOURCE = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor" using "first reader".
  "customer advocate" using "second reader".
  "operations manager" using "third reader".
Let the proposal be "a $10,000 marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus and let votes (list of text) be the breakdown.
'''


class PanelProviderTests(unittest.TestCase):
    def bindings(self, calls):
        def make(alias, choice):
            return PanelJudgeBinding(alias, alias + " family", lambda request: calls[alias].append(request) or choice)
        return {
            "first reader": make("first reader", "approve"),
            "second reader": make("second reader", "reject"),
            "third reader": make("third reader", "approve"),
        }

    def test_public_declaration_preserves_explicit_provider_alias(self):
        panel = parse_panel_definition(PANEL_SOURCE)
        self.assertEqual([item.name for item in panel.perspectives], [
            "financial advisor", "customer advocate", "operations manager",
        ])
        self.assertEqual([item.provider_spec for item in panel.perspectives], [
            "first reader", "second reader", "third reader",
        ])

    def test_capitalized_alias_votes_map_to_canonical_choice_and_keep_display(self):
        import asyncio

        source = PROGRAM_SOURCE.replace("approve or reject.", "Approve or Reject.")
        providers = {
            alias: PanelJudgeBinding(alias, alias + " family", lambda request: request.choices[0])
            for alias in ("first reader", "second reader", "third reader")
        }
        world = compile_source(source).run(lambda *_: None, panel_providers=providers, testing=True)
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(world.globals.vars["votes"], [
            "financial advisor: Approve", "customer advocate: Approve", "operations manager: Approve",
        ])

        async def response(request):
            return request.choices[0]
        async_providers = {
            alias: PanelJudgeBinding(alias, alias + " family", response)
            for alias in ("first reader", "second reader", "third reader")
        }
        async_world = asyncio.run(compile_source(source).run_async(
            lambda *_: None, panel_providers=async_providers,
        ))
        self.assertEqual(async_world.globals.vars["decision"], "approve")
        self.assertEqual(async_world.globals.vars["votes"], world.globals.vars["votes"])

        unaliased = source.replace(' using "first reader"', '').replace(
            ' using "second reader"', '').replace(' using "third reader"', '')
        def ordinary_judge(question, state, choices, meanings):
            return {choice: Fraction(1) if choice == "Approve" else Fraction(0) for choice in choices}
        normal_world = compile_source(unaliased).run(
            lambda *_: None, judge=ordinary_judge, testing=True,
        )
        self.assertEqual(normal_world.globals.vars["decision"], "approve")
        self.assertEqual(normal_world.globals.vars["votes"], world.globals.vars["votes"])

        async def ordinary_judges(requests):
            return [{choice: Fraction(1) if choice == "Approve" else Fraction(0)
                     for choice in request["choices"]} for request in requests]
        async_normal_world = asyncio.run(compile_source(unaliased).run_async(
            lambda *_: None, judges=ordinary_judges,
        ))
        self.assertEqual(async_normal_world.globals.vars["decision"], "approve")
        self.assertEqual(async_normal_world.globals.vars["votes"], world.globals.vars["votes"])

    def test_sync_program_routes_to_each_trusted_provider_and_isolates_cache(self):
        calls = {alias: [] for alias in ("first reader", "second reader", "third reader")}
        world = compile_source(PROGRAM_SOURCE).run(
            lambda *_: None, panel_providers=self.bindings(calls), testing=True,
        )
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(world.globals.vars["votes"], [
            "financial advisor: approve", "customer advocate: reject", "operations manager: approve",
        ])
        self.assertEqual([len(calls[alias]) for alias in calls], [1, 1, 1])
        self.assertEqual([calls[alias][0].provider_spec for alias in calls], list(calls))
        self.assertEqual(len({calls[alias][0].cache_key for alias in calls}), 3)

    def test_async_program_awaits_each_bound_provider(self):
        import asyncio

        calls = {alias: [] for alias in ("first reader", "second reader", "third reader")}
        def make(alias, choice):
            async def judge(request):
                calls[alias].append(request)
                return choice
            return PanelJudgeBinding(alias, alias + " family", judge)
        providers = {alias: make(alias, choice) for alias, choice in (
            ("first reader", "approve"), ("second reader", "reject"), ("third reader", "approve"),
        )}
        world = asyncio.run(compile_source(PROGRAM_SOURCE).run_async(
            lambda *_: None, panel_providers=providers,
        ))
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual([len(calls[alias]) for alias in calls], [1, 1, 1])

    def test_sync_provider_accepts_standard_distribution_and_abstention(self):
        calls = []
        def distribution(request):
            calls.append(request)
            if request.perspective == "customer advocate":
                return None
            return {choice: Fraction(1) if choice == "reject" else Fraction(0) for choice in request.choices}
        providers = {
            alias: PanelJudgeBinding(alias, alias + " family", distribution)
            for alias in ("first reader", "second reader", "third reader")
        }
        world = compile_source(PROGRAM_SOURCE).run(lambda *_: None, panel_providers=providers, testing=True)
        self.assertEqual(world.globals.vars["decision"], "reject")
        self.assertEqual(world.globals.vars["votes"], [
            "financial advisor: reject", "customer advocate: nothing", "operations manager: reject",
        ])
        self.assertEqual(len(calls), 3)

    def test_async_provider_accepts_distribution_and_rejects_tuple_like_sync(self):
        import asyncio

        async_calls = []
        async def distribution(request):
            async_calls.append(request)
            return {choice: Fraction(1) if choice == "reject" else Fraction(0) for choice in request.choices}
        providers = {
            alias: PanelJudgeBinding(alias, alias + " family", distribution)
            for alias in ("first reader", "second reader", "third reader")
        }
        world = asyncio.run(compile_source(PROGRAM_SOURCE).run_async(
            lambda *_: None, panel_providers=providers,
        ))
        self.assertEqual(world.globals.vars["decision"], "reject")
        self.assertEqual(len(async_calls), 3)

        def malformed(request):
            return ("approve", Fraction(1))
        bad = {
            alias: PanelJudgeBinding(alias, alias + " family", malformed)
            for alias in ("first reader", "second reader", "third reader")
        }
        with self.assertRaises(EnglishError):
            compile_source(PROGRAM_SOURCE).run(lambda *_: None, panel_providers=bad, testing=True)
        async def malformed_async(request):
            return ("approve", Fraction(1))
        bad_async = {
            alias: PanelJudgeBinding(alias, alias + " family", malformed_async)
            for alias in ("first reader", "second reader", "third reader")
        }
        with self.assertRaises(EnglishError):
            asyncio.run(compile_source(PROGRAM_SOURCE).run_async(
                lambda *_: None, panel_providers=bad_async,
            ))

        def incomplete_distribution(request):
            return {request.choices[0]: Fraction(1)}
        incomplete = {
            alias: PanelJudgeBinding(alias, alias + " family", incomplete_distribution)
            for alias in ("first reader", "second reader", "third reader")
        }
        with self.assertRaises(EnglishError):
            compile_source(PROGRAM_SOURCE).run(lambda *_: None, panel_providers=incomplete, testing=True)
        async def incomplete_async(request):
            return {request.choices[0]: Fraction(1)}
        incomplete_async_bindings = {
            alias: PanelJudgeBinding(alias, alias + " family", incomplete_async)
            for alias in ("first reader", "second reader", "third reader")
        }
        with self.assertRaises(EnglishError):
            asyncio.run(compile_source(PROGRAM_SOURCE).run_async(
                lambda *_: None, panel_providers=incomplete_async_bindings,
            ))

    def test_unknown_provider_refuses_before_any_dispatch(self):
        calls = {alias: [] for alias in ("first reader", "second reader", "third reader")}
        providers = self.bindings(calls)
        del providers["second reader"]
        with self.assertRaisesRegex(PanelError, "No trusted judge is bound"):
            compile_source(PROGRAM_SOURCE).run(lambda *_: None, panel_providers=providers, testing=True)
        self.assertEqual(sum(map(len, calls.values())), 0)

    def test_scoped_judge_handler_takes_precedence_over_panel_binding(self):
        import asyncio

        calls = []
        program = compile_source(PROGRAM_SOURCE.replace("approve or reject.", "Approve or Reject."))
        def install_mock(world):
            world.push_handler("judge", ("scoped mock", lambda q, state, choices, meanings: {
                choice: Fraction(1) if choice == "Approve" else Fraction(0) for choice in choices
            }))
        raw = self.bindings({"first reader": [], "second reader": [], "third reader": []})
        providers = {}
        for alias, binding in raw.items():
            original = binding.judge
            providers[alias] = PanelJudgeBinding(
                alias, binding.provider_family,
                lambda request, fn=original: calls.append(request) or fn(request),
            )
        world = asyncio.run(program.run_async(lambda *_: None, panel_providers=providers, on_world=install_mock))
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(world.globals.vars["votes"], [
            "financial advisor: Approve", "customer advocate: Approve", "operations manager: Approve",
        ])
        self.assertEqual(calls, [])

    def test_unaliased_panel_keeps_existing_homogeneous_batch_path(self):
        source = '''An approval is one of approve or reject.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus.
'''
        batches = []
        def judges(requests):
            batches.append(requests)
            return [{choice: Fraction(1) for choice in request["choices"]} for request in requests]
        world = compile_source(source).run(lambda *_: None, judges=judges, testing=True)
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(len(batches), 1)
        self.assertEqual(len(batches[0]), 3)

    def test_invalid_host_provider_mapping_is_rejected(self):
        with self.assertRaisesRegex(PanelError, "exact declared alias"):
            compile_source(PROGRAM_SOURCE).run(
                lambda *_: None,
                panel_providers={"third reader": PanelJudgeBinding("other alias", "f", lambda request: "approve")},
            )


if __name__ == "__main__":
    unittest.main()
