import unittest
import asyncio
from fractions import Fraction
from types import SimpleNamespace

from englishscript import EnglishError, compile_source, prove_source
from englishscript.runtime import World
from englishscript._semantic_types import (
    HardInvariant,
    SemanticRules,
    SoftGoal,
    attach,
    assess_soft,
    check_hard,
    hard_rule_text,
    symbolic_hard_rules,
    text_invariant,
)
from tests.features._helpers import run_output


class SemanticTypeTests(unittest.TestCase):
    def semantic_reply(self, initial='"Hello ORD-42."'):
        return f'''EnglishScript 1.13.
A customer response is text where:
  it must contain "ORD-42".
  the number of words in it must be at most 6.
  it should be respectful (at least 85%).
  it should address the customer's concern (at least 80%).
Let response (customer response) be {initial}.
'''

    def test_text_hard_invariants_reuse_c6_validators(self):
        preserve = text_invariant(
            "preserve quantities", "Ship 1,000 boxes for ACME.",
            preserve_numbers=True, terms=("ACME",),
        )
        self.assertTrue(preserve.check("Ship 1000 boxes for ACME."))
        self.assertFalse(preserve.check("Ship 1000 boxes for Acme."))
        self.assertFalse(preserve.check("Ship 1000 boxes for ACME with 2 vans."))

    def test_hard_check_composes_with_existing_refinement_check(self):
        rules = SemanticRules(hard=(
            HardInvariant("must be short", lambda value: len(value) <= 4),
        ), soft=(SoftGoal("be clear", "Is the text clear?", Fraction(17, 20)),))
        self.assertTrue(check_hard("good", rules, lambda value: value.isalpha()))
        self.assertFalse(check_hard("1234", rules, lambda value: value.isalpha()))
        self.assertFalse(check_hard("lengthy", rules, lambda value: value.isalpha()))
        self.assertEqual(hard_rule_text(rules, "must be text"), "must be text; must be short")

    def test_symbolic_hard_rules_exclude_soft_goals_and_fail_closed(self):
        first = object()
        second = object()
        rules = SemanticRules(hard=(
            HardInvariant("first", lambda value: True, lambda symbol: first),
            HardInvariant("second", lambda value: True, lambda symbol: second),
        ), soft=(SoftGoal("be kind", "Is the text kind?", Fraction(4, 5)),))
        predicate = symbolic_hard_rules(object(), rules)
        self.assertEqual(predicate.op, "and")
        self.assertEqual(predicate.parts, (first, second))
        unsupported = SemanticRules(hard=(HardInvariant("local fact", lambda value: True),))
        self.assertIsNone(symbolic_hard_rules(object(), unsupported))

    def test_attach_reuses_refinement_check_and_symbolic_proof_path(self):
        parent_symbol = object()
        hard_symbol = object()
        refinement = SimpleNamespace(
            check=lambda value: value != "bad",
            sym_fn=lambda symbol: parent_symbol,
            rule_text="existing rule",
        )
        rules = SemanticRules(hard=(
            HardInvariant("must be short", lambda value: len(value) < 8,
                          lambda symbol: hard_symbol),
        ), soft=(SoftGoal("be clear", "Is this clear?"),))
        attach(refinement, rules)
        self.assertTrue(refinement.check("good"))
        self.assertFalse(refinement.check("bad"))
        self.assertFalse(refinement.check("too lengthy"))
        self.assertIs(refinement.semantic_rules, rules)
        self.assertEqual(refinement.rule_text, "existing rule; must be short")
        symbolic = refinement.sym_fn(object())
        self.assertEqual(symbolic.parts, (parent_symbol, hard_symbol))

    def test_soft_assessment_requires_explicit_judge_and_never_returns_formal_proof(self):
        calls = []
        world = World()
        goal = SoftGoal("respectful", "Is this reply respectful?", Fraction(4, 5))
        with self.assertRaises(EnglishError) as caught:
            assess_soft(world, "A reply.", (goal,))
        self.assertIn("A judge is required", caught.exception.message)
        self.assertEqual(calls, [])

        world.judge = lambda *args: calls.append(args) or 0.8
        result = assess_soft(world, "A reply.", (goal,))
        self.assertEqual(result[0].score, Fraction(4, 5))
        self.assertFalse(result[0].formal)
        self.assertEqual(len(calls), 1)

    def test_soft_assessment_refuses_scores_below_threshold(self):
        world = World()
        world.judge = lambda *args: 0.79
        goal = SoftGoal("respectful", "Is this reply respectful?", Fraction(4, 5))
        with self.assertRaises(EnglishError) as caught:
            assess_soft(world, "A reply.", (goal,))
        self.assertIn("below its required", caught.exception.message)

    def test_existing_refinement_checks_literals_and_runtime_writes(self):
        source = '''EnglishScript 1.13.
A short label is text whose length is between 2 and 4.
Let raw be "within bounds".
Let label (short label) be "fine".
Set label to raw.
Say label.
'''
        program = compile_source(source)
        with self.assertRaises(EnglishError) as caught:
            program.run(lambda _: None)
        self.assertIn("does not fit", caught.exception.message)

        fields = compile_source(self.semantic_reply() + '''
A ticket has a response (customer response).
There is a ticket called Case whose response is "Hello ORD-42.".
Let incorrect wording be "Hello.".
Set Case's response to incorrect wording.
''')
        with self.assertRaises(EnglishError) as caught:
            fields.run(lambda _: None)
        self.assertIn("does not fit", caught.exception.message)

        self.assertEqual(run_output('''EnglishScript 1.13.
A short label is text whose length is between 2 and 4.
Let label (short label) be "fine".
Say label.
'''), ["fine"])

    def test_existing_refinement_still_compiles_in_proof_entry(self):
        source = '''EnglishScript 1.13.
An age is a whole number between 0 and 150.
To accept a raw (number):
  This verb never fails.
  Let years (age) be the raw.
  Say years.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(result.status == "fails" for result in results))

    def test_contextual_order_values_need_a_literal_or_compose_site(self):
        source = '''EnglishScript 1.13.
A customer response is text where:
  it must contain the order number.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("quoted text after", caught.exception.message)
        self.assertIn('it must contain "ORD-42"', caught.exception.hint)

    def test_a_verb_of_the_program_named_compose_wins(self):
        source = 'To compose mail:\n  Say "Written.".\n\nCompose mail.\n'
        self.assertEqual(run_output(source), ["Written."])

    def test_semantic_type_checks_hard_rules_on_construction_and_write(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(self.semantic_reply('"Hello there."'))
        self.assertIn("does not fit", caught.exception.message)

        program = compile_source(self.semantic_reply() + '''
Let updated words be "Hello without the code".
Set response to updated words.
''')
        with self.assertRaises(EnglishError) as caught:
            program.run(lambda _: None)
        self.assertIn("does not fit", caught.exception.message)

    def test_soft_goals_do_not_call_a_judge_on_typed_writes(self):
        calls = []
        output = run_output(self.semantic_reply() + "Say response.\n",
                            judge=lambda *args: calls.append(args) or 0.99)
        self.assertEqual(output, ["Hello ORD-42."])
        self.assertEqual(calls, [])

    def test_explicit_assessment_returns_visible_confidence(self):
        seen = []
        source = self.semantic_reply() + '''
Assess the quality goals of response and let confidence (percent) be the result.
Say confidence.
'''
        output = run_output(source, judge=lambda question, state, choices, meanings:
                            seen.append((question, state)) or (0.9 if "respectful" in question else 0.83))
        self.assertEqual(output, ["83%"])
        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0][1], "Hello ORD-42.")
        self.assertIn("respectful", seen[0][0])

    def test_explicit_assessment_requires_judge_and_enforces_goal_threshold(self):
        source = self.semantic_reply() + '''
Assess the quality goals of response and let confidence (percent) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            run_output(source)
        self.assertIn("A judge is required", caught.exception.message)

        with self.assertRaises(EnglishError) as caught:
            run_output(source, judge=lambda *args: 0.84)
        self.assertIn("below its required", caught.exception.message)

    def test_explicit_assessment_supports_async_judges(self):
        source = self.semantic_reply() + '''
Assess the quality goals of response and let confidence (percent) be the result.
Say confidence.
'''

        async def judge(question, state, choices, meanings):
            return 0.9

        program = compile_source(source)
        output = []
        asyncio.run(program.run_async(output.append, judge=judge))
        self.assertEqual(output, ["90%"])

    def test_assessment_is_an_effect_in_never_fails_proofs(self):
        source = '''EnglishScript 1.13.
A customer response is text where:
  it should be respectful (at least 85%).
To assess a response (customer response):
  This verb never fails.
  Assess the quality goals of the response and let confidence (percent) be the result.
'''
        results, _, _ = prove_source(source)
        self.assertTrue(any(result.status == "fails" and "asking a judge can fail" in result.message
                            for result in results))


if __name__ == "__main__":
    unittest.main()
