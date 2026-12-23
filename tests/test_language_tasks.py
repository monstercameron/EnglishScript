import asyncio
import unittest

from englishscript import EnglishError, compile_source, prove_source
from englishscript._language_tasks import violations, word_count
from tests.features._helpers import run_output


class ConstrainedLanguageTaskTests(unittest.TestCase):
    def test_word_count_uses_space_separated_word_units(self):
        self.assertEqual(word_count("Well-made, don't stop: 2 apples."), 5)

    def test_number_normalization_keeps_currency_and_percentage(self):
        self.assertEqual(violations("Price €1.000 and 25%", "Price €1000 and 25%", preserve_numbers=True), ())
        self.assertTrue(violations("Price $1000", "Price €1.000", preserve_numbers=True))
        self.assertTrue(violations("Fee 24%", "Fee 25%", preserve_numbers=True))
        self.assertTrue(violations("Fee 25% and 25%", "Fee 25%", preserve_numbers=True))
        self.assertTrue(violations("Fee 25% and 30%", "Fee 25%", preserve_numbers=True))

    def test_date_terms_and_glossary_are_deterministic_constraints(self):
        failures = violations(
            "Schedule the visit for May 1, 2026.",
            "Schedule the visit for 2026-05-01.",
            preserve_dates=True,
        )
        self.assertEqual(failures, ())
        self.assertTrue(violations("Order 1,000 boxes", "Order 1,000 boxes for ACME", terms=("ACME",)))
        self.assertTrue(violations("hello", "hello", glossary={"hello": "hola"}))
        self.assertEqual(violations("hola", "hello", glossary={"hello": "hola"}), ())
        self.assertEqual(violations("Visit May 1, 2026", "Visit 2026-05-01", preserve_dates=True), ())

    def test_summary_enforces_word_limit_and_retries(self):
        source = '''EnglishScript 1.13.
Let glossary be an empty map from text to text.
Set the entry for "ACME" in glossary to "ACME".
Let conversation be "Ship 1,000 crates for ACME today.".
Summarize the conversation in at most 4 words preserving all numbers and product names using the glossary and let brief (text) be the result.
Say brief.
'''

        class Model:
            def __init__(self):
                self.calls = []

            def __call__(self, question, state, shape, complaint):
                self.calls.append((question, state, complaint))
                return "ACME plans 500 crates." if len(self.calls) == 1 else "ACME ships 1,000 crates."

        model = Model()
        self.assertEqual(run_output(source, model=model), ["ACME ships 1,000 crates."])
        self.assertEqual(len(model.calls), 2)
        self.assertIn("Ship 1,000 crates", model.calls[0][1])
        self.assertIsNotNone(model.calls[1][2])

    def test_summary_retries_when_model_adds_a_number(self):
        source = '''EnglishScript 1.13.
Let message be "Ship 1,000 crates today.".
Summarize the message preserving all numbers and let brief (text) be the result.
Say brief.
'''

        class Model:
            def __init__(self):
                self.calls = 0

            def __call__(self, question, state, shape, complaint):
                self.calls += 1
                return "Ship 1,000 crates for 500." if self.calls == 1 else "Ship 1,000 crates."

        model = Model()
        self.assertEqual(run_output(source, model=model), ["Ship 1,000 crates."])
        self.assertEqual(model.calls, 2)

    def test_the_prover_knows_the_word_limit(self):
        source = '''EnglishScript 1.13.
Let message be "Ship 1,000 crates today with every label on.".
Summarize the message in at most 5 words and let brief (text) be the result.
In every case, the number of items in the words of brief is at most 5.
In every case, the number of items in the words of brief is at most 4.
'''
        self.assertEqual([result.status for result in prove_source(source)[0]], ["holds", "fails"])

    def test_the_word_limit_is_forgotten_when_the_text_changes(self):
        source = '''EnglishScript 1.13.
Let message be "Ship 1,000 crates today with every label on.".
Summarize the message in at most 5 words and let brief (text) be the result.
Set brief to "{the message} {brief}".
In every case, the number of items in the words of brief is at most 5.
'''
        self.assertNotEqual(prove_source(source)[0][0].status, "holds")

    def test_the_words_of_known_text_are_counted_in_a_proof(self):
        source = '''EnglishScript 1.13.
Let motto be "  one two  three ".
In every case, the number of items in the words of motto is 3.
Let the limit (number) always be worked out before running:
  The answer is the number of items in the words of "a b".
Say the limit.
'''
        self.assertEqual(prove_source(source)[0][0].status, "holds")
        self.assertEqual(run_output(source), ["2"])

    def test_translation_applies_glossary_and_explicit_terms(self):
        source = '''EnglishScript 1.13.
Let glossary be an empty map from text to text.
Set the entry for "hello" in glossary to "hola".
Let instructions be "Say hello to ACME order 1,000.".
Translate the instructions into "Spanish" preserving all numbers and product names using the glossary and let translated (text) be the result.
Say translated.
'''

        class Model:
            def __call__(self, question, state, shape, complaint):
                self.question = question
                self.state = state
                return "Diga hola a ACME, pedido 1000."

        model = Model()
        self.assertEqual(run_output(source, model=model), ["Diga hola a ACME, pedido 1000."])
        self.assertIn("Spanish", model.question)
        self.assertIn("hello = hola", model.question)
        self.assertIn("ACME", model.state)

    def test_rewrite_and_async_model_listener(self):
        source = '''EnglishScript 1.13.
Let message be "The shipment arrives on 2026-05-01.".
Rewrite the message in "a calm, professional tone" preserving all dates and let rewritten (text) be the result.
Say rewritten.
'''

        class Model:
            async def __call__(self, question, state, shape, complaint):
                return "The shipment is scheduled for 2026-05-01."

        program = compile_source(source)
        output = []
        asyncio.run(program.run_async(output.append, model=Model()))
        self.assertEqual(output, ["The shipment is scheduled for 2026-05-01."])

    def test_private_source_is_not_sent_to_the_model(self):
        source = '''EnglishScript 1.13.
A customer has a private message (text).
There is a customer called Ada whose message is "Account 123".
Summarize Ada's message in at most 5 words and let brief (text) be the result.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private data", caught.exception.message)

    def test_semantic_meaning_is_only_empirically_judged(self):
        source = '''EnglishScript 1.13.
Let message be "The deadline is Friday.".
Rewrite the message without changing its meaning and let rewritten (text) be the result.
'''
        program = compile_source(source)
        binding = next(b for b in program.compiler.globals.names.values() if b.name == "rewritten")
        self.assertEqual(binding.integrity, "opinion")

    def test_meaning_check_uses_judge_and_keeps_opinion_provenance(self):
        source = '''EnglishScript 1.13.
Let message be "The deadline is Friday.".
Rewrite the message without changing its meaning and let rewritten (text) be the result.
Say rewritten.
'''
        seen = []

        def judge(question, state, choices, meanings):
            seen.append((question, state))
            return 0.8

        class Model:
            def __call__(self, question, state, shape, complaint):
                return "The deadline remains Friday."

        self.assertEqual(run_output(source, model=Model(), judge=judge), ["The deadline remains Friday."])
        self.assertIn("Candidate:", seen[0][1])

    def test_meaning_check_requires_judge_at_runtime(self):
        source = '''EnglishScript 1.13.
Let message be "The deadline is Friday.".
Rewrite the message without changing its meaning and let rewritten (text) be the result.
Say rewritten.
'''
        calls = []
        with self.assertRaises(EnglishError) as caught:
            run_output(source, model=lambda *args: calls.append(args) or "The deadline remains Friday.")
        self.assertIn("requires a judge", caught.exception.message)
        self.assertEqual(calls, [])

    def test_meaning_check_refuses_score_below_four_fifths(self):
        source = '''EnglishScript 1.13.
Let message be "The deadline is Friday.".
Rewrite the message without changing its meaning and let rewritten (text) be the result.
Say rewritten.
'''
        with self.assertRaises(EnglishError) as caught:
            run_output(source, model=lambda *args: "The deadline remains Friday.", judge=lambda *args: 0.79)
        self.assertIn("did not find enough evidence", caught.exception.message)

    def test_product_names_need_an_explicit_glossary(self):
        source = '''EnglishScript 1.13.
Let message be "Ship 3 boxes for Acme North today.".
Summarize the message preserving all product names and let brief (text) be the result.
Say brief.
'''
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("each product name as a key", caught.exception.message)

    def test_product_names_use_explicit_glossary_keys(self):
        source = '''EnglishScript 1.13.
Let glossary be an empty map from text to text.
Set the entry for "Acme North" in glossary to "Acme North".
Let message be "Ship 3 boxes for Acme North today.".
Summarize the message preserving all product names using the glossary and let brief (text) be the result.
Say brief.
'''

        class Model:
            def __init__(self):
                self.calls = 0

            def __call__(self, question, state, shape, complaint):
                self.calls += 1
                return "Ship for Acme today." if self.calls == 1 else "Ship for Acme North today."

        model = Model()
        self.assertEqual(run_output(source, model=model), ["Ship for Acme North today."])
        self.assertEqual(model.calls, 2)

    def test_unresolved_concerns_are_an_empirical_goal(self):
        source = '''EnglishScript 1.13.
Let message be "The launch is planned for May, but staffing is not confirmed.".
Summarize the message preserving all unresolved concerns and let brief (text) be the result.
Say brief.
'''
        seen = []

        def judge(question, state, choices, meanings):
            seen.append(question)
            return 0.85

        self.assertEqual(run_output(source, model=lambda *args: "The launch is in May; staffing is unconfirmed.",
                                    judge=judge), ["The launch is in May; staffing is unconfirmed."])
        self.assertIn("unresolved concern", seen[0])


if __name__ == "__main__":
    unittest.main()
