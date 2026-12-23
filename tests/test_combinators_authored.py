import asyncio
import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source
from englishscript._confirmed_cache import CacheEntry


CACHE = '''EnglishScript 1.41.
A confirmed cache called Loyalty Discounts maps text to percent.
'''


class AuthoredMappingTests(unittest.TestCase):
    def test_authored_map_uses_cache_hits_and_runs_miss_block_in_order(self):
        source = CACHE + '''Save confirmed 10% for "gold" in Loyalty Discounts.
Save confirmed 20% for "platinum" in Loyalty Discounts.
Let tiers be a list of "gold", "silver" and "platinum".
Map each tier in tiers using Loyalty Discounts, at most 5 items, and let rates be the results:
  Ask the model "Suggest a discount." about tier and let rate (percent) be the reply.
  The answer is rate.
For each r in rates:
  Say r.
'''
        calls = []
        output = []

        def model(question, about, shape, complaint):
            calls.append(about)
            return "5%"

        world = compile_source(source).run(output.append, model=model, testing=True)
        self.assertEqual(output, ["10%", "5%", "20%"])
        self.assertEqual(calls, ["silver"])
        cache_entries = next(iter(world.confirmed_caches.values()))
        self.assertNotIn("silver", cache_entries)

    def test_authored_map_lookup_only_returns_entries_with_origin_in_order(self):
        source = CACHE + '''Save confirmed 10% for "gold" in Loyalty Discounts.
Let tiers be a list of "gold" and "silver".
Map each tier in tiers using Loyalty Discounts, at most 5 items, and let entries be the results.
For each entry in entries:
  If entry's value is nothing:
    Say "{entry's key}: {entry's origin}".
  Otherwise:
    Say "{entry's key}: {entry's value} ({entry's origin})".
'''
        output = []
        compile_source(source).run(output.append, testing=True)
        self.assertEqual(output, ["gold: 10% (confirmed_cache)", "silver: missing"])

    def test_authored_map_enforces_limit_before_any_miss_call(self):
        source = CACHE + '''Let tiers be a list of "a", "b" and "c".
Map each tier in tiers using Loyalty Discounts, at most 2 items, and let rates be the results:
  Ask the model "Suggest a discount." about tier and let rate (percent) be the reply.
  The answer is rate.
'''
        calls = []
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(
                lambda _: None,
                model=lambda q, about, *_: calls.append(about) or "5%",
                testing=True,
            )
        self.assertEqual(raised.exception.problem, "a scan limit")
        self.assertEqual(calls, [])

    def test_authored_map_refuses_unconfirmed_model_key_list_before_any_miss_call(self):
        source = CACHE + '''Ask the model "Which tier?" and let tier (text) be the reply.
Let tiers be a list of tier and "silver".
Map each item in tiers using Loyalty Discounts, at most 5 items, and let rates be the results:
  Ask the model "Suggest a discount." about item and let rate (percent) be the reply.
  The answer is rate.
'''
        calls = []
        replies = iter(("gold", "5%"))

        def model(question, about, shape, complaint):
            calls.append((question, about))
            return next(replies)

        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda _: None, model=model, testing=True)
        self.assertIn("confirmed with the user", str(raised.exception))
        self.assertEqual(len(calls), 1)

    def test_authored_map_accepts_list_built_from_user_confirmed_key(self):
        source = CACHE + '''Save confirmed 15% for "gold" in Loyalty Discounts.
Ask the model "Which tier?" and let tier (text) be the reply.
Confirm tier with the user.
Let tiers be a list of tier and "silver".
Map each item in tiers using Loyalty Discounts, at most 5 items, and let rates be the results:
  Ask the model "Suggest a discount." about item and let rate (percent) be the reply.
  The answer is rate.
For each r in rates:
  Say r.
'''
        calls = []
        output = []
        replies = iter(("gold", "5%"))

        def model(question, about, shape, complaint):
            calls.append(about)
            return next(replies)

        compile_source(source).run(output.append, model=model, ask=lambda _: "yes", testing=True)
        self.assertEqual(output, ["15%", "5%"])
        self.assertEqual(calls, [None, "silver"])

    def test_authored_map_works_asynchronously(self):
        source = CACHE + '''Save confirmed 10% for "gold" in Loyalty Discounts.
Let tiers be a list of "gold" and "silver".
Map each tier in tiers using Loyalty Discounts, at most 5 items, and let rates be the results:
  Ask the model "Suggest a discount." about tier and let rate (percent) be the reply.
  The answer is rate.
For each r in rates:
  Say r.
'''
        calls = []
        output = []

        async def model(question, about, shape, complaint):
            calls.append(about)
            await asyncio.sleep(0)
            return "5%"

        asyncio.run(compile_source(source).run_async(output.append, model=model))
        self.assertEqual(output, ["10%", "5%"])
        self.assertEqual(calls, ["silver"])

    def test_authored_map_rejects_protected_keys_and_protected_results(self):
        protected_keys = '''EnglishScript 1.41.
A confirmed cache called Loyalty Discounts maps text to percent.
Let secret (private text) be "gold".
Let tiers be a list of secret.
Map each tier in tiers using Loyalty Discounts, at most 5 items, and let rates be the results.
'''
        protected_result = '''EnglishScript 1.41.
A confirmed cache called Labels maps text to text.
Let secret (private text) be "hidden".
Let keys be a list of "a".
Map each k in keys using Labels, at most 5 items, and let out be the results:
  The answer is secret.
'''
        for source in (protected_keys, protected_result):
            with self.subTest(source=source), self.assertRaises(EnglishError):
                compile_source(source)


class ApprovalReuseAcrossHelpersTests(unittest.TestCase):
    def test_scoped_confirmation_reuses_approval_across_multiple_and_nested_helpers(self):
        source = CACHE + '''To persist a rate (percent) for a tier (text):
  Reuse confirmation for the rate.
  Reuse confirmation for the tier.
  Save confirmed the rate for the tier in Loyalty Discounts.
To record a rate (percent) for a tier (text):
  Persist the rate for the tier.
To check a rate (percent):
  Reuse confirmation for the rate.
  If the rate was confirmed:
    Say "approved {the rate}".
Ask the model "Suggest a discount." and let rate (percent) be the reply.
Ask the model "Which tier?" and let tier (text) be the reply.
Confirm rate with the user.
Confirm tier with the user.
With confirmation of rate and tier:
  Record rate for tier.
  Check rate.
Look up "gold" in Loyalty Discounts and let found be the result.
If found is not nothing and found was confirmed:
  Say found.
'''
        output = []
        replies = iter(("15%", "gold"))
        answers = iter(("yes", "yes"))
        program = compile_source(source)
        world = program.run(
            output.append,
            model=lambda *_: next(replies),
            ask=lambda *_: next(answers),
            testing=True,
        )
        self.assertEqual(output, ["approved 15%", "15%"])
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold"], CacheEntry(Fraction(3, 20), True))

    def test_reuse_outside_confirmation_scope_is_refused(self):
        source = CACHE + '''To record a rate (percent):
  Reuse confirmation for the rate.
  Save confirmed the rate for "gold" in Loyalty Discounts.
Ask the model "Suggest a discount." and let rate (percent) be the reply.
Confirm rate with the user.
Record rate.
'''
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(
                lambda _: None,
                model=lambda *_: "15%",
                ask=lambda _: "yes",
                testing=True,
            )
        self.assertIn("No active user confirmation", str(raised.exception))

    def test_unconfirmed_model_guess_cannot_piggyback_on_same_value_approval(self):
        source = CACHE + '''To record a rate (percent):
  Reuse confirmation for the rate.
  Save confirmed the rate for "gold" in Loyalty Discounts.
Ask the model "First discount?" and let approved (percent) be the reply.
Ask the model "Second discount?" and let guess (percent) be the reply.
Confirm approved with the user.
With confirmation of approved:
  Record guess.
'''
        replies = iter(("15%", "15%"))
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(
                lambda _: None,
                model=lambda *_: next(replies),
                ask=lambda _: "yes",
                testing=True,
            )
        self.assertIn("inferred by a model", str(raised.exception))

    def test_reassigning_confirmed_value_invalidates_shared_confirmation(self):
        source = CACHE + '''To record a rate (percent):
  Reuse confirmation for the rate.
  Save confirmed the rate for "gold" in Loyalty Discounts.
Let rate be 15%.
Confirm rate with the user.
With confirmation of rate:
  Set rate to 20%.
  Record rate.
'''
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(lambda _: None, ask=lambda _: "yes", testing=True)
        self.assertIn("No active user confirmation", str(raised.exception))

    def test_sharing_unconfirmed_variable_fails_before_entering_block(self):
        source = CACHE + '''Ask the model "Suggest a discount." and let rate (percent) be the reply.
Confirm rate with the user.
With confirmation of rate:
  Say "should not run".
'''
        output = []
        with self.assertRaises(EnglishError) as raised:
            compile_source(source).run(output.append, model=lambda *_: "15%", ask=lambda _: "no", testing=True)
        self.assertIn("must be confirmed with the user", str(raised.exception))
        self.assertEqual(output, [])

    def test_approval_scope_cleans_up_after_exit_and_works_async(self):
        source = CACHE + '''To record a rate (percent):
  Reuse confirmation for the rate.
  Save confirmed the rate for "gold" in Loyalty Discounts.
Ask the model "Suggest a discount." and let rate (percent) be the reply.
Confirm rate with the user.
With confirmation of rate:
  Record rate.
Record rate.
'''
        async def model(*_):
            await asyncio.sleep(0)
            return "15%"

        with self.assertRaises(EnglishError) as raised:
            asyncio.run(compile_source(source).run_async(lambda _: None, model=model, ask=lambda _: "yes"))
        self.assertIn("No active user confirmation", str(raised.exception))


class AuthoredCombinatorProofTests(unittest.TestCase):
    CACHE = "EnglishScript 1.41.\nA confirmed cache called Loyalty Discounts maps text to percent.\n"

    def statuses(self, body):
        return [result.status for result in prove_source(self.CACHE + body)[0]]

    def test_a_mapping_can_fail(self):
        self.assertEqual(self.statuses('''To rate a batch (list of text):
  This verb never fails.
  Map each item in the batch using Loyalty Discounts, at most 2 items, and let rates be the results:
    The answer is 5%.
  Say the number of items in rates.
'''), ["fails"])

    def test_what_a_missing_value_changes_is_not_overlooked(self):
        self.assertNotIn("holds", self.statuses('''Let tally be 0.
To rate a batch (list of text):
  By the end, tally is at most 0.
  Map each item in the batch using Loyalty Discounts, at most 2 items, and let rates be the results:
    Add 1 to tally.
    The answer is 5%.
  Say the number of items in rates.
'''))

    def test_sharing_and_reusing_a_confirmation_can_fail(self):
        for sentences in ("  Reuse confirmation for the tier.\n  Say the tier.\n",
                          "  With confirmation of the tier:\n    Say the tier.\n"):
            with self.subTest(sentences=sentences):
                self.assertEqual(self.statuses("To record a tier (text):\n  This verb never fails.\n" + sentences), ["fails"])

    def test_a_cache_can_be_looked_up_inside_a_verb(self):
        said = []
        compile_source(self.CACHE + '''To greet a customer (text):
  Look up "gold" in Loyalty Discounts and let found be the result.
  If found is nothing:
    Say "{the customer} has no discount".
Greet "Ada".
''').run(said.append)
        self.assertEqual(said, ["Ada has no discount"])


if __name__ == "__main__":
    unittest.main()
