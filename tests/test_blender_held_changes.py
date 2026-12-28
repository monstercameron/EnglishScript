import unittest

from englishscript import EnglishError, compile_source


def run_simulated(source):
    out = []
    world = compile_source(source).run(out=out.append, simulated=True)
    return out, world


class BlenderHeldChangesTests(unittest.TestCase):
    def test_bug16_timed_out_try_within_drops_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED".
  Set x to -1.
Try within 1 second:
  Do as a step called "slow":
    Bump.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Try:
  Undo the step called "slow".
If that fails:
  Say the problem.
Say "x={x}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["timed out", 'No step called "slow" has been recorded.', "x=0"])
        self.assertEqual(world.globals.vars["x"], 0)
        self.assertNotIn("slow", getattr(world, "undo_steps", {}))

    def test_bug16_sync_try_rollback_drops_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED".
  Set x to -1.
Try:
  Do as a step called "inner":
    Bump.
  Fail because "boom".
If that fails:
  Say "failed".
Try:
  Undo the step called "inner".
If that fails:
  Say the problem.
Say "x={x}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["failed", 'No step called "inner" has been recorded.', "x=0"])
        self.assertEqual(world.globals.vars["x"], 0)

    def test_bug16_succeeding_try_within_keeps_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED".
  Set x to -1.
Try within 5 seconds:
  Do as a step called "fast":
    Bump.
  Wait 1 second.
If that fails:
  Say "timed out".
Say "before={x}".
Undo the step called "fast".
Say "after={x}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["before=99", "COMPENSATED", "after=-1"])
        self.assertEqual(world.globals.vars["x"], -1)

    def test_bug16_timed_out_try_within_keeps_step_with_external_effect(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To charge:
  Set x to 99.
  Say "CHARGED".
To compensate for charging:
  Say "COMPENSATED".
  Set x to -1.
Try within 1 second:
  Do as a step called "slow":
    Charge.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Undo the step called "slow".
Say "x={x}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["CHARGED", "timed out", "COMPENSATED", "x=-1"])
        self.assertEqual(world.globals.vars["x"], -1)

    def test_bug16_interrupted_try_while_drops_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let x be 0.
Let keep going (yes or no) be yes.
To bump:
  Set x to 99.
To compensate for bumping:
  Say "COMPENSATED".
  Set x to -1.
Meanwhile:
  Wait 1 second.
  Set keep going to no.
Try while keep going is yes:
  Do as a step called "guarded":
    Bump.
  Wait 5 seconds.
If that fails:
  Say "stopped".
Try:
  Undo the step called "guarded".
If that fails:
  Say the problem.
Say "x={x}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["stopped", 'No step called "guarded" has been recorded.', "x=0"])
        self.assertEqual(world.globals.vars["x"], 0)

    def test_bug16_nested_try_rollback_drops_only_inner_pure_compensated_step(self):
        source = '''EnglishScript 1.41.
Let alpha be 0.
Let beta be 0.
To raise alpha:
  Set alpha to 10.
To compensate for raising alpha:
  Say "COMP-A".
To raise beta:
  Set beta to 20.
To compensate for raising beta:
  Say "COMP-B".
Try within 10 seconds:
  Do as a step called "outer":
    Raise alpha.
  Try:
    Do as a step called "inner":
      Raise beta.
    Wait 1 second.
    Fail because "inner fail".
  If that fails:
    Say "inner failed".
  Wait 1 second.
If that fails:
  Say "outer failed".
Try:
  Undo the step called "inner".
If that fails:
  Say "no inner".
Undo the step called "outer".
Say "a={alpha} b={beta}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["inner failed", "no inner", "COMP-A", "a=0 b=0"])
        self.assertEqual(world.globals.vars["alpha"], 0)
        self.assertEqual(world.globals.vars["beta"], 0)

    def test_bug16_retry_same_step_name_after_timeout_succeeds(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To bump to a n (number):
  Set x to n.
To compensate for bumping to a n (number):
  Say "COMP-{n}".
To run attempt with a n (number) for a pause (number):
  Do as a step called "work":
    Bump to n.
  If pause is greater than 2:
    Wait 5 seconds.
Try within 1 second:
  Run attempt with 99 for 5.
If that fails:
  Say "timed out".
Run attempt with 42 for 0.
Say "mid={x}".
Undo the step called "work".
Say "end={x}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["timed out", "mid=42", "COMP-42", "end=0"])

    def test_bug16_sync_try_restores_earlier_undone_step_when_replacement_is_pure(self):
        source = '''EnglishScript 1.41.
Let x be 0.
To bump to a n (number):
  Set x to n.
To compensate for bumping to a n (number):
  Say "COMP-{n}".
To do work with a n (number):
  Do as a step called "work":
    Bump to n.
Do work with 10.
Undo the step called "work".
Try:
  Do work with 99.
  Fail because "boom".
If that fails:
  Say "rolled back".
Undo the step called "work".
'''
        with self.assertRaises(EnglishError) as ctx:
            run_simulated(source)
        self.assertIn("already undone", ctx.exception.message)

    def test_bug16_and_bug20_pure_step_saving_confirmed_cache_rolls_back_both(self):
        source = '''EnglishScript 1.41.
A confirmed cache called Discount Rates maps text to percent.
To store gold:
  Save confirmed 15% for "gold" in Discount Rates.
To compensate for storing gold:
  Say "COMP-CACHE".
Try within 1 second:
  Do as a step called "cache-step":
    Store gold.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let cached be the result.
Say "cached={cached or else 0%}".
Try:
  Undo the step called "cache-step".
If that fails:
  Say the problem.
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["timed out", "cached=0%", 'No step called "cache-step" has been recorded.'])

    def test_bug20_timed_out_try_within_rolls_back_confirmed_cache(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Try within 1 second:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let cached be the result.
Say "cached={cached or else 0%}".
'''
        out, world = run_simulated(source)
        self.assertEqual(out, ["timed out", "cached=0%"])
        self.assertTrue(all("gold" not in entries for entries in world.confirmed_caches.values()))

    def test_bug20_succeeding_try_within_commits_confirmed_cache(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Try within 5 seconds:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 1 second.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let cached be the result.
Say "cached={cached or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["cached=15%"])

    def test_bug20_timed_out_try_within_restores_overwritten_cache_entry(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Save confirmed 10% for "gold" in Discount Rates.
Try within 1 second:
  Save confirmed 25% for "gold" in Discount Rates.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let cached be the result.
Say "cached={cached or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["timed out", "cached=10%"])

    def test_bug20_interrupted_try_while_rolls_back_confirmed_cache(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Let keep going (yes or no) be yes.
Meanwhile:
  Wait 1 second.
  Set keep going to no.
Try while keep going is yes:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 5 seconds.
If that fails:
  Say "stopped".
Look up "gold" in Discount Rates and let cached be the result.
Say "cached={cached or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["stopped", "cached=0%"])

    def test_bug20_whichever_finishes_first_discards_loser_and_commits_winner_cache(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
To save gold:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 5 seconds.
To save silver:
  Save confirmed 20% for "silver" in Discount Rates.
  Wait 1 second.
Whichever finishes first:
  Save gold.
  Save silver.
Look up "gold" in Discount Rates and let gold rate be the result.
Look up "silver" in Discount Rates and let silver rate be the result.
Say "gold={gold rate or else 0%} silver={silver rate or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["gold=0% silver=20%"])

    def test_bug20_concurrent_strand_does_not_see_held_cache_write_and_both_commit(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Meanwhile:
  Wait 1 second.
  Look up "gold" in Discount Rates and let seen be the result.
  Say "during={seen or else 0%}".
  Save confirmed 20% for "silver" in Discount Rates.
Try within 5 seconds:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 2 seconds.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let gold rate be the result.
Look up "silver" in Discount Rates and let silver rate be the result.
Say "gold={gold rate or else 0%} silver={silver rate or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["during=0%", "gold=15% silver=20%"])

    def test_bug20_concurrent_overwrite_survives_timeout_rollback(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Meanwhile:
  Wait 1 second.
  Save confirmed 20% for "gold" in Discount Rates.
Try within 2 seconds:
  Save confirmed 15% for "gold" in Discount Rates.
  Wait 5 seconds.
If that fails:
  Say "timed out".
Look up "gold" in Discount Rates and let gold rate be the result.
Say "gold={gold rate or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["timed out", "gold=20%"])

    def test_bug20_nested_try_rollback_preserves_outer_cache_write(self):
        source = '''A confirmed cache called Discount Rates maps text to percent.
Try within 10 seconds:
  Save confirmed 10% for "gold" in Discount Rates.
  Try:
    Save confirmed 25% for "silver" in Discount Rates.
    Wait 1 second.
    Fail because "inner fail".
  If that fails:
    Say "inner failed".
  Wait 1 second.
If that fails:
  Say "outer failed".
Look up "gold" in Discount Rates and let gold rate be the result.
Look up "silver" in Discount Rates and let silver rate be the result.
Say "gold={gold rate or else 0%} silver={silver rate or else 0%}".
'''
        out, _ = run_simulated(source)
        self.assertEqual(out, ["inner failed", "gold=10% silver=0%"])


if __name__ == "__main__":
    unittest.main()
