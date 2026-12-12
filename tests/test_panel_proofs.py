import unittest
from fractions import Fraction

from englishscript import compile_source, prove_source
from englishscript._panels import PanelJudgeBinding
from englishscript.lexer import EnglishError


SOURCE = '''An approval is one of approve or reject or defer.
A review panel has perspectives:
  "financial advisor".
  "customer advocate".
  "operations manager".
Let the proposal be "a marketing spend".
Assess the proposal with the review panel requiring at least 2 of 3 in agreement and let decision (approval, if any) be the consensus and let totals (map from approval to number) be the vote counts.
'''


class PanelVoteProofTests(unittest.TestCase):
    def test_vote_counts_prove_consensus_and_no_winner_outcomes(self):
        source = SOURCE + '''In every case, if the entry for approve in totals or else 0 is at least 2, decision is approve.
In every case, if the entry for reject in totals or else 0 is at least 2, decision is reject.
In every case, if the entry for defer in totals or else 0 is at least 2, decision is defer.
In every case, if decision is nothing, the entry for approve in totals or else 0 is at most 1 and the entry for reject in totals or else 0 is at most 1 and the entry for defer in totals or else 0 is at most 1.
In every case, if the entry for approve in totals or else 0 is at most 1 and the entry for reject in totals or else 0 is at most 1 and the entry for defer in totals or else 0 is at most 1, decision is nothing.
'''
        results, _, _ = prove_source(source)
        self.assertEqual([result.status for result in results], ["holds"] * 5)

    def test_a_false_winner_claim_has_an_empirical_vote_counterexample(self):
        results, _, _ = prove_source(SOURCE + "In every case, decision is approve.\n")
        self.assertEqual(len(results), 1)
        result = results[0]
        self.assertEqual(result.status, "fails")
        self.assertEqual(len(result.transcript), 3)
        self.assertTrue(all(entry["kind"] == "judge" for entry in result.transcript))
        self.assertTrue(all(entry["display"] in {"approve", "reject", "defer"}
                            for entry in result.transcript))
        answers = {
            "financial advisor": result.counterexample["the financial advisor vote"],
            "customer advocate": result.counterexample["the customer advocate vote"],
            "operations manager": result.counterexample["the operations manager vote"],
        }

        def judge(question, _state, choices, _meanings):
            chosen = next(answer for role, answer in answers.items() if role in question)
            return {choice: Fraction(1) if choice == chosen else Fraction(0) for choice in choices}

        world = compile_source(SOURCE).run(lambda *_: None, judge=judge, testing=True)
        self.assertEqual(world.globals.vars["decision"], "reject")

    def test_runtime_vote_counts_include_choices_with_no_votes(self):
        world = compile_source(SOURCE).run(
            lambda *_: None,
            judge=lambda _question, _state, choices, _meanings: {
                choice: Fraction(1) if choice == "reject" else Fraction(0) for choice in choices
            },
            testing=True,
        )
        self.assertEqual(world.globals.vars["decision"], "reject")
        self.assertEqual(world.globals.vars["totals"], {"approve": 0, "reject": 3, "defer": 0})

    def test_provider_votes_may_abstain_and_are_excluded_from_proved_counts(self):
        source = SOURCE.replace('"financial advisor".', '"financial advisor" using "reader one".')
        source = source.replace('"customer advocate".', '"customer advocate" using "reader two".')
        source = source.replace('"operations manager".', '"operations manager" using "reader three".')
        results, _, _ = prove_source(source + '''In every case, if the entry for approve in totals or else 0 is at least 2, decision is approve.
In every case, if decision is nothing, the entry for approve in totals or else 0 is at most 1 and the entry for reject in totals or else 0 is at most 1 and the entry for defer in totals or else 0 is at most 1.
''')
        self.assertEqual([result.status for result in results], ["holds", "holds"])
        providers = {
            alias: PanelJudgeBinding(alias, "test family", lambda _request: None)
            for alias in ("reader one", "reader two", "reader three")
        }
        world = compile_source(source).run(lambda *_: None, panel_providers=providers, testing=True)
        self.assertEqual(world.globals.vars["decision"], None)
        self.assertEqual(world.globals.vars["totals"], {"approve": 0, "reject": 0, "defer": 0})

    def test_capitalized_choice_labels_prove_against_canonical_counts(self):
        source = SOURCE.replace("approve or reject or defer", "Approve or Reject or Defer")
        results, _, _ = prove_source(source +
                                    "In every case, if the entry for approve in totals or else 0 is at least 2, "
                                    "decision is approve.\n")
        self.assertEqual(results[0].status, "holds")
        world = compile_source(source).run(
            lambda *_: None,
            judge=lambda _question, _state, choices, _meanings: {
                choice: Fraction(1) if choice == "Approve" else Fraction(0) for choice in choices
            },
            testing=True,
        )
        self.assertEqual(world.globals.vars["decision"], "approve")
        self.assertEqual(world.globals.vars["totals"], {"approve": 3, "reject": 0, "defer": 0})

    def test_breakdown_and_counts_can_be_requested_in_either_order(self):
        decision = "and let decision (approval, if any) be the consensus"
        counts = "and let totals (map from approval to number) be the vote counts"
        breakdown = "and let votes (list of text) be the breakdown"
        for clauses in (f"{decision} {breakdown} {counts}", f"{decision} {counts} {breakdown}"):
            source = SOURCE.replace(f"{decision} {counts}", clauses)
            world = compile_source(source).run(
                lambda *_: None,
                judge=lambda _question, _state, choices, _meanings: {
                    choice: Fraction(1) if choice == "reject" else Fraction(0) for choice in choices
                },
                testing=True,
            )
            self.assertEqual(world.globals.vars["totals"], {"approve": 0, "reject": 3, "defer": 0})
            self.assertEqual(world.globals.vars["votes"], [
                "financial advisor: reject", "customer advocate: reject", "operations manager: reject",
            ])

    def test_counts_type_must_match_the_panel_choice_set(self):
        source = SOURCE.replace("map from approval to number", "map from text to number")
        with self.assertRaisesRegex(EnglishError, "vote counts are map from approval to number"):
            compile_source(source)

    def test_provider_abstentions_are_included_in_exact_count_state_proof(self):
        perspectives = "\n".join(f'  "reviewer {i}" using "reader".' for i in range(7))
        program = f'''An approval is one of approve or reject.
A review panel has perspectives:
{perspectives}
Let proposal be "Extend hours".
Assess proposal with the review panel requiring at least 4 of 7 in agreement and let decision (approval, if any) be the consensus and let totals (map from approval to number) be the vote counts.
'''
        properties = """In every case, if the entry for approve in totals or else 0 is at least 4, decision is approve.
In every case, if the entry for reject in totals or else 0 is at least 4, decision is reject.
In every case, if the entry for approve in totals or else 0 is 0 and the entry for reject in totals or else 0 is 0, decision is nothing.
"""
        results, _, _ = prove_source(program + properties)
        self.assertEqual([result.status for result in results], ["holds"] * 3)
        providers = {"reader": PanelJudgeBinding("reader", "test family", lambda _request: None)}
        world = compile_source(program.split("In every case")[0]).run(
            lambda *_: None, panel_providers=providers, testing=True,
        )
        self.assertIsNone(world.globals.vars["decision"])
        self.assertEqual(world.globals.vars["totals"], {"approve": 0, "reject": 0})

    def test_large_vote_spaces_use_exact_count_state_proofs(self):
        perspectives = "\n".join(f'  "advisor {index}".' for index in range(11))
        source = f'''An approval is one of approve or reject.
A review panel has perspectives:
{perspectives}
Let the proposal be "a marketing spend".
Assess the proposal with the review panel requiring at least 6 of 11 in agreement and let decision (approval, if any) be the consensus and let totals (map from approval to number) be the vote counts.
'''
        properties = """In every case, if the entry for approve in totals or else 0 is at least 6, decision is approve.
In every case, if the entry for reject in totals or else 0 is at least 6, decision is reject.
In every case, if the entry for approve in totals or else 0 is at most 5 and the entry for reject in totals or else 0 is at most 5, decision is nothing.
"""
        results, _, _ = prove_source(source + properties)
        self.assertEqual([result.status for result in results], ["holds"] * 3)
        world = compile_source(source).run(
            lambda *_: None,
            judge=lambda _question, _state, choices, _meanings: {
                choice: Fraction(1) if choice == "reject" else Fraction(0) for choice in choices
            },
            testing=True,
        )
        self.assertEqual(world.globals.vars["totals"], {"approve": 0, "reject": 11})
        self.assertEqual(world.globals.vars["decision"], "reject")

    def test_tied_panel_votes_have_no_consensus(self):
        perspectives = "\n".join(f'  "advisor {index}".' for index in range(4))
        source = f'''An approval is one of approve or reject.
A review panel has perspectives:
{perspectives}
Let proposal be "a marketing spend".
Assess proposal with the review panel requiring at least 3 of 4 in agreement and let decision (approval, if any) be the consensus and let totals (map from approval to number) be the vote counts.
'''
        properties = """In every case, if the entry for approve in totals or else 0 is 2 and the entry for reject in totals or else 0 is 2, decision is nothing.
In every case, if decision is approve, the entry for approve in totals or else 0 is at least 3.
In every case, if decision is reject, the entry for reject in totals or else 0 is at least 3.
"""
        results, _, _ = prove_source(source + properties)
        self.assertEqual([result.status for result in results], ["holds"] * 3)


if __name__ == "__main__":
    unittest.main()
