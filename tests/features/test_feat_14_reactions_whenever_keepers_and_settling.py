import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class TestFeat14ReactionsWheneverKeepersAndSettling(unittest.TestCase):
    def test_whenever_kind_and_named_thing_stored_and_worked_out(self):
        source = '''
A knight has a purse (money).
A knight can be sworn.
A knight is broke when its purse is $0.
There is a knight called Gawain whose purse is $30.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes broke:
  Say "broke:{the knight}".

Whenever a knight becomes not broke:
  Say "solvent:{it}".

Whenever Gawain becomes sworn:
  Say "gawain-sworn:{Gawain}".

Whenever Gawain becomes not sworn:
  Say "gawain-unsworn:{its name}".

Subtract $20 from Robin's purse.
Add $5 to Robin's purse.
Now Gawain is sworn.
Now Robin is sworn.
Now Gawain is not sworn.
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "broke:Robin",
                "solvent:Robin",
                "gawain-sworn:Gawain",
                "gawain-unsworn:Gawain",
            ],
        )

    def test_whenever_multi_trigger_or(self):
        source = '''
A knight has a purse (money).
A knight can be ready.
A knight can be alarmed.
There is a knight called Gawain whose purse is $30.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes ready or a knight becomes alarmed:
  Say "alert:{the knight}".

Whenever Gawain becomes not ready or Robin becomes not ready:
  Say "down:{it}".

Now Gawain is ready.
Now Robin is alarmed.
Now Gawain is not ready.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["alert:Gawain", "alert:Robin", "down:Gawain"])

    def test_whenever_silent_on_create_remove_prior_changes_and_idempotent_now(self):
        source = '''
A knight has a purse (money).
A knight can be sworn.
A knight is broke when its purse is $0.
There is a sworn knight called Gawain whose purse is $0.
There is a knight called Robin whose purse is $10.

Subtract $10 from Robin's purse.

Whenever a knight becomes broke:
  Say "broke:{the knight}".

Whenever a knight becomes not broke:
  Say "unbroke:{the knight}".

Whenever a knight becomes sworn:
  Say "sworn:{the knight}".

Now Gawain is sworn.
There is a new sworn knight called "Lancelot" whose purse is $0.
Remove Robin.
Say "done".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["done"])

    def test_whenever_deterministic_creation_declaration_and_nested_order(self):
        source = '''
Let poverty line be $10.
A knight has a purse (money).
A knight is poor when its purse is less than poverty line.
A knight can be pitied.
There is a knight called Gawain whose purse is $300.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes poor:
  Say "poor1:{the knight}".
  Now the knight is pitied.

Whenever a knight becomes pitied:
  Say "pitied:{the knight}".

Whenever a knight becomes poor:
  Say "poor2:{the knight}".

Set poverty line to $500.
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "poor1:Gawain",
                "pitied:Gawain",
                "poor2:Gawain",
                "poor1:Robin",
                "pitied:Robin",
                "poor2:Robin",
            ],
        )

    def test_whenever_all_matching_fire_even_if_earlier_flips_state_back(self):
        source = '''
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $10.

Whenever a knight becomes broke:
  Say "first:{the knight}".
  Add $5 to the knight's purse.

Whenever a knight becomes broke:
  Say "second:{the knight}:{the knight's purse}".

Set Robin's purse to $0.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["first:Robin", "second:Robin:$5"])

    def test_whenever_infinite_cycle_stops_at_depth_200_unrecoverable(self):
        source = '''
A lamp has a power (number).
A lamp can be lit.
There is a lamp called Torch whose power is 1.

Whenever Torch becomes lit:
  Now Torch is not lit.

Whenever Torch becomes not lit:
  Now Torch is lit.

Try:
  Now Torch is lit.
If that fails:
  Say "recovered".
Either way:
  Say "either".
'''
        err, out = assert_runtime_error(self, source, "200")
        self.assertFalse(err.recoverable)
        self.assertEqual(out, [])

    def test_whenever_problem_rolls_back_triggering_sentence_and_try_recovers(self):
        source = '''
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $20.
There is a knight called Gawain whose purse is $300.

Whenever a knight becomes broke:
  Say "seen:{the knight}".
  If the knight is Gawain:
    Fail because "Gawain refuses.".

Try:
  Set Robin's purse to $0.
  Set Gawain's purse to $0.
  Say "unreachable".
If that fails:
  Say "caught:{the problem}".
Say "{Robin's purse}|{Gawain's purse}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["seen:Robin", "seen:Gawain", "caught:Gawain refuses.", "$20|$300"],
        )

    def test_whenever_problem_without_try_rolls_back_and_stops(self):
        source = '''
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes broke:
  Fail because "reaction boom".

Set Robin's purse to $0.
'''
        err, _ = assert_runtime_error(self, source, "reaction boom")
        self.assertTrue(err.recoverable)

    def test_whenever_stop_exits_only_current_reaction(self):
        source = '''
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $10.

Whenever a knight becomes broke:
  Say "r1-start".
  If the knight is Robin:
    Stop.
  Say "r1-end".

Whenever a knight becomes broke:
  Say "r2".

Set Robin's purse to $0.
Say "after".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["r1-start", "r2", "after"])

    def test_whenever_everything_has_settled_mutating_vs_non_mutating(self):
        source = '''
A knight has a purse (money).
There is a knight called Robin whose purse is $20.

Whenever everything has settled:
  Say "settled1:{Robin's purse}".

Whenever everything has settled:
  Say "settled2:{Robin's purse}".

Say "quiet".
If Robin's purse is $20:
  Say "still-quiet".
Add $5 to Robin's purse.
Repeat 3 times:
  Add $1 to Robin's purse.
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "quiet",
                "still-quiet",
                "settled1:$25",
                "settled2:$25",
                "settled1:$28",
                "settled2:$28",
            ],
        )

    def test_whenever_everything_has_settled_no_self_retrigger_but_fires_ordinary(self):
        source = '''
A knight has a purse (money).
A knight can be flagged.
There is a knight called Robin whose purse is $10.

Whenever a knight becomes flagged:
  Say "flagged:{the knight}".

Whenever everything has settled:
  Say "settled-run:{Robin's purse}".
  If Robin is not flagged:
    Add $1 to Robin's purse.
    Now Robin is flagged.

Add $5 to Robin's purse.
Say "final:{Robin's purse}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["settled-run:$15", "flagged:Robin", "final:$16"],
        )

    def test_whenever_everything_has_settled_error_not_caught_by_turn_try(self):
        source = '''
Let counter be 0.

Whenever everything has settled:
  Fail because "settled failure".

Try:
  Add 1 to counter.
If that fails:
  Say "should-not-catch".
'''
        _, out = assert_runtime_error(self, source, "settled")
        self.assertEqual(out, [])

    def test_keep_each_kind_property_and_named_thing_property(self):
        source = '''
A card has a wording (text) and a line (text).
There is a card called Milk whose wording is "milk" and whose line is "".
There is a card called Bread whose wording is "bread" and whose line is "".

Keep each card's line as "- {its wording}".
Say "{Milk's line}|{Bread's line}".
Set Milk's wording to "oats".
Say "{Milk's line}|{Bread's line}".
There is a new card called "Tea" whose wording is "tea" and whose line is "raw".
Let tea card be the card called "Tea".
If tea card is not nothing:
  Say tea card's line.

A meter has a raw (number) and a doubled (number).
There is a meter called Gauge whose raw is 3 and whose doubled is 0.
Keep Gauge's doubled as Gauge's raw * 2.
Say Gauge's doubled.
Set Gauge's raw to 7.
Say Gauge's doubled.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["- milk|- bread", "- oats|- bread", "- tea", "6", "14"])

    def test_keep_each_kind_stored_adjective_and_triggers_reactions(self):
        source = '''
A card has a title (text).
A card can be done.
A card can be open.
There is a card called Task whose title is "Ship".

Whenever a card becomes open:
  Say "opened:{the card}".

Whenever a card becomes not open:
  Say "closed:{the card}".

Keep each card open when the card is not done.
Say whether (Task is open).
Now Task is done.
Say whether (Task is open).
Now Task is not done.
Say whether (Task is open).
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["opened:Task", "yes", "closed:Task", "no", "opened:Task", "yes"],
        )

    def test_keep_runs_before_settled_and_respects_rules(self):
        order_source = '''
A meter has a raw (number) and a total (number).
There is a meter called M whose raw is 1 and whose total is 0.

Keep each meter's total as its raw * 10.

Whenever everything has settled:
  Say "settled:{M's total}".

Set M's raw to 4.
'''
        assert_clean_lint(self, order_source)
        self.assertEqual(run_output(order_source), ["settled:40"])

        rule_source = '''
A meter has a raw (number) and a total (number).
A meter's total is never less than 0.
There is a meter called M whose raw is 5 and whose total is 5.

Keep each meter's total as its raw - 10.
'''
        assert_runtime_error(self, rule_source, "rule")

    def test_keep_oscillation_stops_after_10_rounds(self):
        source = '''
A dial has a reading (number).
There is a dial called Left whose reading is 0.
There is a dial called Right whose reading is 0.

Keep Left's reading as Right's reading + 1.
Keep Right's reading as Left's reading + 1.
'''
        assert_refused(self, source, "settle")
        assert_runtime_error(self, "EnglishScript 1.13.\n" + source, "settle")

    def test_keep_refuses_direct_mutation_on_kept_target(self):
        assert_refused(
            self,
            '''
A card has a line (text).
There is a card called Milk whose line is "".
Keep each card's line as "fixed".
Set Milk's line to "other".
''',
        )
        assert_refused(
            self,
            '''
A meter has a val (number).
There is a meter called M whose val is 1.
Keep M's val as 5.
Add 1 to M's val.
''',
        )
        assert_refused(
            self,
            '''
A card has a title (text).
A card can be done.
A card can be open.
There is a card called Milk whose title is "milk".
Keep each card open when the card is not done.
Now Milk is open.
''',
        )

    def test_whenever_and_keep_structural_refusals(self):
        assert_refused(
            self,
            '''
A dragon has an age (number).
A dragon is old when its age is at least 100.
If 1 is 1:
  Whenever a dragon becomes old:
    Say "hi".
''',
        )
        assert_refused(
            self,
            '''
If 1 is 1:
  Whenever everything has settled:
    Say "hi".
''',
        )
        assert_refused(
            self,
            '''
A card has a line (text).
If 1 is 1:
  Keep each card's line as "x".
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
Whenever a dragon becomes nonexistent:
  Say "hi".
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A dragon is ancient when its age is at least 500.
Whenever Ghost becomes ancient:
  Say "hi".
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A knight has a purse (money).
A dragon is ancient when its age is at least 500.
Whenever a knight becomes ancient:
  Say "hi".
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A dragon is ancient when its age is at least 500.
Keep each dragon ancient when its age is at least 10.
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A dragon is senior to a rival (dragon) when its age is more than the rival's age.
Whenever a dragon becomes senior:
  Say "hi".
''',
        )

    def test_whenever_worked_out_adjective_triggered_by_other_thing_change_and_removal(self):
        source = '''
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
A dragon is rich when its hoard is at least $1,000.

There is a dragon called Smaug whose age is 700.
There is a treasure called Cup whose worth is $600 and whose owner is Smaug.
There is a treasure called Gem whose worth is $500 and whose owner is Smaug.

Whenever a dragon becomes not rich:
  Say "poor:{the dragon}".

Whenever a dragon becomes rich:
  Say "rich:{the dragon}".

Remove Gem.
Set Cup's worth to $1,200.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["poor:Smaug", "rich:Smaug"])

    def test_whenever_skips_thing_removed_by_earlier_reaction(self):
        source = '''
Let line be $10.
A knight has a purse (money).
A knight is poor when its purse is less than line.
There is a knight called Gawain whose purse is $50.
There is a knight called Robin whose purse is $20.

Whenever a knight becomes poor:
  Say "poor:{the knight}".
  If the knight is Gawain:
    Remove Robin.

Set line to $100.
Say "left={the number of knights}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["poor:Gawain", "left=1"])

    def test_keep_chained_settling_and_indirect_named_keep_restored(self):
        source = '''
A box has a base (number), a doubled (number) and a quad (number).
There is a box called Chest whose base is 3 and whose doubled is 0 and whose quad is 0.

Keep each box's doubled as its base * 2.
Keep each box's quad as its doubled * 2.
Say "{Chest's doubled}|{Chest's quad}".
Set Chest's base to 5.
Say "{Chest's doubled}|{Chest's quad}".

A dial has a reading (number).
There is a dial called Main whose reading is 0.
Keep Main's reading as 77.
Let ref be Main.
Set ref's reading to 1.
Say Main's reading.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["6|12", "10|20", "77"])

    def test_whenever_everything_has_settled_silent_after_failed_try(self):
        source = '''
Let x be 0.

Whenever everything has settled:
  Say "settled:{x}".

Try:
  Set x to 5.
  Fail because "nope".
If that fails:
  Say "caught:{x}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["caught:0"])


if __name__ == "__main__":
    unittest.main()
