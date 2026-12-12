import unittest
from fractions import Fraction

from englishscript import EnglishError, compile_source, prove_source


CACHE = '''A confirmed cache called Discount Rates maps text to percent.
'''


class ConfirmedBoundaryTests(unittest.TestCase):
    def run_output(self, source, answers=(), model=None):
        output = []
        answers = iter(answers)
        world = compile_source(source).run(
            output.append,
            ask=lambda prompt: next(answers),
            model=model,
            testing=True,
        )
        return output, world

    def cache_entries(self, world):
        self.assertEqual(len(world.confirmed_caches), 1)
        (scope, name), entries = next(iter(world.confirmed_caches.items()))
        self.assertIsInstance(scope, int)
        self.assertEqual(name, "discount rates")
        return {key: entry.value for key, entry in entries.items()}

    def test_exact_save_and_lookup_round_trip(self):
        source = CACHE + '''Save confirmed 15% for "gold-tier" in Discount Rates.
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        output, world = self.run_output(source)
        self.assertEqual(output, ["15%"])
        self.assertEqual(self.cache_entries(world)["gold-tier"], Fraction(3, 20))

    def test_lookup_miss_is_optional(self):
        source = CACHE + '''Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        output, world = self.run_output(source)
        self.assertEqual(output, ["miss"])
        self.assertTrue(all(not entries for entries in world.confirmed_caches.values()))

    def test_user_confirmation_does_not_cross_a_procedure_parameter(self):
        source = CACHE + '''To remember a rate (percent):
  Save confirmed the rate for "gold-tier" in Discount Rates.
Let proposed rate be 15%.
Confirm proposed rate with the user.
If proposed rate was confirmed:
  Remember proposed rate.
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        with self.assertRaises(EnglishError) as caught:
            self.run_output(source, ["yes"])
        self.assertIn("confirmed with the user", str(caught.exception))

    def test_unconfirmed_model_value_cannot_be_cached(self):
        source = CACHE + '''Ask the model "Suggest a discount." and let proposed rate (percent) be the reply.
Save confirmed proposed rate for "gold-tier" in Discount Rates.
'''
        with self.assertRaises(EnglishError) as caught:
            self.run_output(source, model=lambda *args: "15%")
        self.assertIn("confirmed with the user", str(caught.exception))

    def test_user_confirmed_model_value_can_be_cached(self):
        source = CACHE + '''Ask the model "Suggest a discount." and let proposed rate (percent) be the reply.
Confirm proposed rate with the user.
Save confirmed proposed rate for "gold-tier" in Discount Rates.
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        output, world = self.run_output(source, ["yes"], model=lambda *args: "15%")
        self.assertEqual(output, ["15%"])
        self.assertEqual(self.cache_entries(world)["gold-tier"], Fraction(3, 20))

    def test_confirmation_does_not_survive_reassignment(self):
        source = CACHE + '''Let proposed rate be 15%.
Confirm proposed rate with the user.
Ask the model "Suggest a replacement discount." and let replacement rate (percent) be the reply.
Set proposed rate to replacement rate.
Save confirmed proposed rate for "gold-tier" in Discount Rates.
'''
        with self.assertRaises(EnglishError) as caught:
            self.run_output(source, ["yes"], model=lambda *args: "20%")
        self.assertIn("confirmed", str(caught.exception))

    def test_protected_cache_keys_and_values_are_rejected(self):
        value_source = '''A confirmed cache called Discount Rates maps text to text.
A customer has a private secret (text).
There is a customer called Ada whose secret is "private".
Save confirmed Ada's secret for "gold-tier" in Discount Rates.
'''
        key_source = '''A confirmed cache called Discount Rates maps text to text.
A customer has a private secret (text).
There is a customer called Ada whose secret is "private".
Save confirmed "15%" for Ada's secret in Discount Rates.
'''
        for source in (value_source, key_source):
            with self.subTest(source=source), self.assertRaises(EnglishError) as caught:
                compile_source(source)
            self.assertIn(caught.exception.key, ("privacy", "integrity"))

    def test_try_rollback_removes_cache_write(self):
        source = CACHE + '''Try:
  Save confirmed 15% for "gold-tier" in Discount Rates.
  Fail because "rollback the cache write".
If that fails:
  Say "rolled back".
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "empty".
Otherwise:
  Say saved rate.
'''
        output, world = self.run_output(source)
        self.assertEqual(output, ["rolled back", "empty"])
        self.assertTrue(all(not entries for entries in world.confirmed_caches.values()))

    def test_suppose_cannot_leak_a_hypothetical_cache_write(self):
        source = CACHE + '''Suppose:
  Save confirmed 15% for "gold-tier" in Discount Rates.
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "empty".
Otherwise:
  Say saved rate.
'''
        try:
            output, world = self.run_output(source)
        except EnglishError:
            return
        self.assertEqual(output, ["empty"])
        self.assertTrue(all(not entries for entries in world.confirmed_caches.values()))

    def test_each_world_starts_without_a_prior_world_cache(self):
        source = CACHE + '''Let proposed rate be 15%.
Confirm proposed rate with the user.
If proposed rate was confirmed:
  Save confirmed proposed rate for "gold-tier" in Discount Rates.
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        program = compile_source(source)
        first = []
        first_world = program.run(first.append, ask=lambda _: "yes", testing=True)
        second = []
        second_world = program.run(second.append, ask=lambda _: "no", testing=True)
        self.assertEqual(first, ["15%"])
        self.assertEqual(second, ["miss"])
        self.assertEqual(self.cache_entries(first_world)["gold-tier"], Fraction(3, 20))
        self.assertTrue(all(not entries for entries in second_world.confirmed_caches.values()))

    def test_stale_snapshot_cannot_revert_a_newer_cache_entry(self):
        source = CACHE + '''Save confirmed 15% for "gold-tier" in Discount Rates.
Let saved world be a snapshot of the world.
Save confirmed 20% for "gold-tier" in Discount Rates.
Try:
  Restore the world to saved world.
If that fails:
  Say "stale snapshot refused".
Look up "gold-tier" in Discount Rates and let saved rate be the result.
If saved rate is nothing:
  Say "miss".
Otherwise:
  Say saved rate.
'''
        output, world = self.run_output(source)
        self.assertEqual(output, ["stale snapshot refused", "20%"])
        self.assertEqual(self.cache_entries(world)["gold-tier"], Fraction(1, 5))

    def test_cache_write_is_rejected_in_a_pure_decision(self):
        source = CACHE + '''To decide a value, giving (percent):
  Save confirmed 15% for "gold-tier" in Discount Rates.
  The answer is 15%.
Let answer be the value.
'''
        with self.assertRaises(EnglishError):
            compile_source(source)

    def test_symbolic_cache_operations_preserve_prior_proofs_and_do_not_prove_hits(self):
        source = '''A confirmed cache called Loyalty Discounts maps text to percent.
Propose until accepted, at most 3 times:
  Ask the model "Suggest a discount." and let discount (percent) be the reply.
Accept when:
  discount is at least 5%.
  discount is at most 25%.
Otherwise:
  Set discount to 10%.
In every case, discount is between 5% and 25%.
Confirm discount with the user.
Save confirmed discount for "gold-tier" in Loyalty Discounts.
Look up "gold-tier" in Loyalty Discounts and let saved rate be the result.
If saved rate is not nothing:
  Say saved rate.
  In every case, saved rate is between 5% and 25%.
'''
        output = []
        runtime_source = source.replace('  In every case, saved rate is between 5% and 25%.\n', '')
        compile_source(runtime_source).run(output.append, ask=lambda _: "yes", model=lambda *args: "10%", testing=True)
        self.assertEqual(output, ["10%"])
        results, _, _ = prove_source(source)
        by_text = {result.line.text.strip(): result for result in results if result.line is not None}
        self.assertEqual(by_text['In every case, discount is between 5% and 25%.'].status, "holds")
        self.assertNotEqual(by_text['In every case, saved rate is between 5% and 25%.'].status, "holds")


if __name__ == "__main__":
    unittest.main()
