import unittest
from fractions import Fraction

from englishscript import compile_source
from englishscript.lexer import EnglishError
from englishscript._confirmed_cache import CacheEntry


class ConfirmedCacheTests(unittest.TestCase):
    def compile(self, tail=""):
        return compile_source('''EnglishScript 1.41.
A confirmed cache called Loyalty Discounts maps text to percent.
''' + tail)

    def test_literal_values_save_and_lookup_as_optional(self):
        program = self.compile('''Let customer tier be "gold-tier".
Let discount be 10%.
Save confirmed discount for customer tier in Loyalty Discounts.
Look up "gold-tier" in Loyalty Discounts and let saved rate be the result.
''')
        world = program.run()
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), False))
        self.assertEqual(world.globals.vars["saved rate"], Fraction(1, 10))

    def test_lookup_miss_is_nothing(self):
        program = self.compile('''Look up "unknown" in Loyalty Discounts and let saved rate be the result.
''')
        world = program.run()
        self.assertIsNone(world.globals.vars["saved rate"])

    def test_model_value_requires_user_confirmation(self):
        program = self.compile('''Ask the model "What rate?" and let rate (percent) be the reply.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
''')
        with self.assertRaises(EnglishError):
            program.run(model=lambda *args: "10%", out=lambda *args: None)

    def test_confirmation_does_not_survive_reassignment(self):
        program = self.compile('''Ask the model "What rate?" and let rate (percent) be the reply.
Confirm rate with the user.
Ask the model "What replacement rate?" and let replacement (percent) be the reply.
Set rate to replacement.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
''')
        answers = iter(("yes",))
        proposals = iter(("10%", "11%"))
        with self.assertRaises(EnglishError):
            program.run(ask=lambda *args: next(answers), model=lambda *args: next(proposals), out=lambda *args: None)

    def test_confirmed_model_value_can_be_saved(self):
        program = self.compile('''Ask the model "What rate?" and let rate (percent) be the reply.
Confirm rate with the user.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
''')
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "10%", out=lambda *args: None)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), True))

    def test_user_confirmed_condition_can_guard_a_save(self):
        program = self.compile('''Ask the model "What rate?" and let rate (percent) be the reply.
Confirm rate with the user.
If rate was confirmed:
  Save confirmed rate for "gold-tier" in Loyalty Discounts.
''')
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "10%", out=lambda *args: None)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), True))

    def test_protected_key_or_value_is_refused(self):
        with self.assertRaises(EnglishError):
            self.compile('''Let secret (private text) be "gold-tier".
Save confirmed 10% for secret in Loyalty Discounts.
''')

    def test_unconfirmed_model_key_cannot_select_cached_value(self):
        program = self.compile('''Ask the model "Which tier?" and let tier (text) be the reply.
Look up tier in Loyalty Discounts and let saved rate be the result.
''')
        with self.assertRaises(EnglishError):
            program.run(model=lambda *args: "gold-tier", out=lambda *args: None)

    def test_confirmed_key_does_not_confirm_a_missing_result(self):
        program = self.compile('''Ask the model "Which account?" and let account (text) be the reply.
Confirm account with the user.
Look up account in Loyalty Discounts and let found be the result.
If found was confirmed:
  Say "approved".
''')
        output = []
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "missing", out=output.append)
        slot = program.compiler.globals.find("found").slot
        self.assertIsNone(world.globals.vars[slot])
        self.assertNotEqual(world.globals.provenance.get(("method", slot)), "user_confirmed")
        self.assertNotIn("approved", output)

    def test_confirmed_key_does_not_confirm_an_exact_cached_literal(self):
        program = self.compile('''Save confirmed 10% for "gold-tier" in Loyalty Discounts.
Ask the model "Which account?" and let account (text) be the reply.
Confirm account with the user.
Look up account in Loyalty Discounts and let found be the result.
If found was confirmed:
  Say "approved".
''')
        output = []
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "gold-tier", out=output.append)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), False))
        self.assertNotIn("approved", output)

    def test_approved_cache_value_remains_confirmed_on_lookup(self):
        program = self.compile('''Ask the model "Which rate?" and let rate (percent) be the reply.
Confirm rate with the user.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
Look up "gold-tier" in Loyalty Discounts and let found be the result.
If found was confirmed:
  Say "approved".
''')
        output = []
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "10%", out=output.append)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), True))
        self.assertIn("approved", output)

    def test_overwriting_approved_value_with_literal_clears_approval(self):
        program = self.compile('''Ask the model "Which rate?" and let rate (percent) be the reply.
Confirm rate with the user.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
Save confirmed 10% for "gold-tier" in Loyalty Discounts.
Look up "gold-tier" in Loyalty Discounts and let found be the result.
If found was confirmed:
  Say "approved".
''')
        output = []
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "15%", out=output.append)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), False))
        self.assertNotIn("approved", output)

    def test_try_rollback_restores_entry_value_and_approval(self):
        program = self.compile('''Ask the model "Which rate?" and let rate (percent) be the reply.
Confirm rate with the user.
Save confirmed rate for "gold-tier" in Loyalty Discounts.
Try:
  Save confirmed 10% for "gold-tier" in Loyalty Discounts.
  Fail because "undo the replacement".
If that fails:
  Say "rolled back".
Look up "gold-tier" in Loyalty Discounts and let found be the result.
If found was confirmed:
  Say "approved".
''')
        output = []
        world = program.run(ask=lambda *args: "yes", model=lambda *args: "15%", out=output.append)
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(3, 20), True))
        self.assertIn("approved", output)

    def test_opinion_condition_cannot_call_transitive_cache_writer(self):
        with self.assertRaisesRegex(EnglishError, "unverified condition"):
            self.compile('''To remember:
  Save confirmed 5% for "gold-tier" in Loyalty Discounts.
To record:
  Remember.
Ask the model "Which tier?" and let tier (text) be the reply.
If tier is "gold-tier":
  Record.
''')

    def test_private_condition_cannot_call_transitive_cache_writer(self):
        with self.assertRaises(EnglishError):
            compile_source('''EnglishScript 1.41.
A person has a confidential note (text).
A confirmed cache called Offers maps text to percent.
There is a person called Alice whose note is "gold-tier".
To remember:
  Save confirmed 5% for "gold-tier" in Offers.
If Alice's note is "gold-tier":
  Remember.
''')

    def test_cache_lookup_does_not_shadow_ordinary_verb(self):
        program = compile_source('''EnglishScript 1.41.
To look up:
  Say "ordinary".
Look up.
''')
        output = []
        program.run(out=output.append)
        self.assertIn("ordinary", output)

    def test_lookup_cannot_be_used_as_a_pure_workout(self):
        with self.assertRaisesRegex(EnglishError, "confirmed cache lookup"):
            self.compile('''To work out the saved rate (percent):
  Look up "gold-tier" in Loyalty Discounts and let saved rate be the result.
''')

    def test_cache_write_is_rolled_back_with_world_snapshot(self):
        program = self.compile('''Let discount be 10%.
Save confirmed discount for "gold-tier" in Loyalty Discounts.
''')
        world = program.run()
        cache_key = (program.compiler.unit.number, "loyalty discounts")
        restore = world.snapshot(world.globals)
        world.confirmed_caches[cache_key]["gold-tier"] = CacheEntry(Fraction(1, 4), False)
        restore()
        self.assertEqual(world.confirmed_caches[cache_key]["gold-tier"], CacheEntry(Fraction(1, 10), False))

if __name__ == "__main__":
    unittest.main()
