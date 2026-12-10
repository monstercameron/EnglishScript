import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    run_output,
)


class TestFeat13GroupsIndexingAndFactTables(unittest.TestCase):
    def test_group_forms_adjectives_owner_and_chained_whose(self):
        source = '''
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
A treasure can be glowing.
A treasure can be ancient.

There is a dragon called Smaug whose age is 771.
There is a dragon called Norbert whose age is 2.
There is a glowing ancient treasure called Arkenstone whose worth is $5,000 and whose owner is Smaug.
There is a glowing treasure called Chalice whose worth is $1,200 and whose owner is Smaug.
There is a glowing ancient treasure called Shard whose worth is $80 and whose owner is Smaug.
There is a glowing ancient treasure called Spark whose worth is $3,000 and whose owner is Norbert.

Say the number of all treasures.
Say the number of glowing ancient treasures of Smaug.
Say the number of Smaug's glowing treasures whose worth is at least $1,000 and whose worth is at most $6,000.
For each dragon:
  Say "{it}:{the number of its glowing treasures}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["4", "2", "2", "Smaug:3", "Norbert:1"])

    def test_ownership_disambiguation_zero_and_two_properties_refused(self):
        assert_refused(
            self,
            '''
A dragon has an age (number).
A pebble has a weight (number).
There is a dragon called Smaug whose age is 700.
Say the number of pebbles of Smaug.
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A duel has a challenger (dragon) and a defender (dragon).
There is a dragon called Smaug whose age is 700.
Say the number of duels of Smaug.
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
A duel has a challenger (dragon) and a defender (dragon).
There is a dragon called Smaug whose age is 700.
Say the number of Smaug's duels.
''',
        )
        ok_source = '''
A dragon has an age (number).
A duel has a challenger (dragon) and a defender (dragon).
There is a dragon called Smaug whose age is 700.
There is a dragon called Norbert whose age is 2.
There is a duel called Clash whose challenger is Smaug and whose defender is Norbert.
Say the number of duels whose challenger is Smaug.
Say the number of duels whose defender is Smaug.
'''
        assert_clean_lint(self, ok_source)
        self.assertEqual(run_output(ok_source), ["1", "0"])

    def test_equality_index_exact_across_set_create_and_remove(self):
        source = '''
A cell has a zone (text) and a tag (text, if any).
There is a cell called First whose zone is "north" and whose tag is "gold".
There is a cell called Second whose zone is "south".
There is a cell called Third whose zone is "north" and whose tag is "gold".

To show north:
  Let names be an empty list of text.
  For each cell whose zone is "north":
    Add cell's name to names.
  Let n be the number of cells whose zone is "north".
  Let joined be names joined with ",".
  Say "{n}:{joined}".

Show north.
Set Second's zone to "north".
Show north.
Set First's zone to "east".
Show north.
There is a new cell called "Fourth" whose zone is "north".
Show north.
Remove Third.
Show north.
Let g1 be the number of cells whose tag is "gold".
Say "gold={g1}".
Set First's tag to nothing.
Let g2 be the number of cells whose tag is "gold".
Say "gold={g2}".
Set Second's tag to "gold".
Let g3 be the number of cells whose tag is "gold".
Say "gold={g3}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["2:First,Third", "3:First,Second,Third", "2:Second,Third", "3:Second,Third,Fourth", "2:Second,Fourth", "gold=1", "gold=0", "gold=1"],
        )

    def test_equality_index_exact_across_try_rollback(self):
        source = '''
A unit has a team (text).
There is a unit called U1 whose team is "red".
There is a unit called U2 whose team is "red".
There is a unit called U3 whose team is "blue".

To dump red:
  Let out be an empty list of text.
  For each unit whose team is "red":
    Add unit's name to out.
  Let cnt be the number of units whose team is "red".
  Let joined be out joined with ",".
  Say "{cnt}:{joined}".

Dump red.
Try:
  Set U1's team to "blue".
  Set U3's team to "red".
  There is a new unit called "U4" whose team is "red".
  Remove U2.
  Dump red.
  Fail because "abort".
If that fails:
  Say "rolled-back".
Dump red.
Let blues be the number of units whose team is "blue".
Say "blue={blues}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["2:U1,U2", "2:U3,U4", "rolled-back", "2:U1,U2", "blue=1"],
        )

    def test_equality_index_exact_across_atomic_rollback(self):
        source = '''
A unit has a team (text).
There is a unit called U1 whose team is "red".
There is a unit called U2 whose team is "blue".

To mutate atomically:
  Together as one change:
    Set U1's team to "blue".
    Set U2's team to "red".
    There is a new unit called "U3" whose team is "red".
    Let inside red be the number of units whose team is "red".
    If inside red is 2:
      Fail because "trigger rollback".

Let before red be the number of units whose team is "red".
Say "before-red={before red}".
Try:
  Mutate atomically.
If that fails:
  Say "caught".
Let after red be the number of units whose team is "red".
Let after blue be the number of units whose team is "blue".
Say "after-red={after red}".
Say "after-blue={after blue}".
For each unit whose team is "red":
  Say "still-red:{it}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["before-red=1", "caught", "after-red=1", "after-blue=1", "still-red:U1"],
        )

    def test_equality_index_with_subkinds_and_chained_filters(self):
        source = '''
A unit has a team (text) and a power (number).
A captain is a kind of unit.
A captain has a banner (text).

There is a unit called Grunt whose team is "red" and whose power is 3.
There is a captain called Vega whose team is "red" and whose power is 9 and whose banner is "Sun".
There is a captain called Rook whose team is "blue" and whose power is 8 and whose banner is "Moon".

Say the number of units whose team is "red" and whose power is at least 5.
Set Rook's team to "red".
Say the number of units whose team is "red" and whose power is at least 5.
Try:
  Remove Vega.
  Fail because "undo".
If that fails:
  Say the number of units whose team is "red" and whose power is at least 5.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["1", "2", "2"])

    def test_group_precedence_traps_refused_and_bracketed_accepted(self):
        assert_refused(
            self,
            '''
A knight has a courage (number).
Say the number of knights whose courage is more than 5 + 1.
''',
        )
        assert_refused(
            self,
            '''
A squire has a wage (money) and a speed (number).
There is a squire called Wat whose wage is $3 and whose speed is 1.
There is a squire called Sum whose wage is the total wage of squires whose wage is more than $2 and whose speed is 2.
''',
        )
        source = '''
A knight has a courage (number).
There is a knight called Alpha whose courage is 6.
There is a knight called Beta whose courage is 7.
Say (the number of knights whose courage is more than 5) + 1.
Say the number of knights whose courage is more than (5 + 1).
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["3", "1"])

    def test_number_of_and_total_of_groups_including_empty_and_optional(self):
        source = '''
A crate has a weight (number, if any) and a value (money, if any) and a label (text).
There is a crate called C1 whose weight is 10 and whose value is $25 and whose label is "a".
There is a crate called C2 whose label is "b".
There is a crate called C3 whose weight is 5 and whose value is $15 and whose label is "c".

Say the number of crates.
Say the total weight of crates.
Say the total value of crates.
Say the total weight of crates whose label is "none".
Say the total value of crates whose label is "none".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["3", "15", "$40", "0", "$0"])

        assert_refused(
            self,
            '''
A crate has a label (text).
Say the total label of crates.
''',
        )

    def test_fact_table_compact_named_mixed_and_case_sensitive_lookup(self):
        source = '''
The base stats are health, category and speed, in that order:
  "Nidoran M" has 46, "poison" and 50.
  "Nidoran F" has:
    Speed is 41.
    Health is 55.
    Category is "poison".

Let m be the base stats for "Nidoran M".
Let f be the base stats for "Nidoran F".
Let miss be the base stats for "nidoran m".
Say "{m's health or else 0}|{f's speed or else 0}|{miss's health or else 99}".
If m is not nothing:
  Say "{m's name}:{m's category}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["46|41|99", "Nidoran M:poison"])

    def test_fact_table_choice_columns_unquoted_and_quoted_refused(self):
        source = '''
An element is one of fire, water or grass.
The starters are element (element) and power, in that order:
  "Charmander" has fire and 52.
  "Squirtle" has:
    Power is 48.
    Element is water.

Let s be the starters for "Charmander".
If s is not nothing:
  If s's element is fire:
    Say "{s's element}:{s's power}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["fire:52"])

        assert_refused(
            self,
            '''
An element is one of fire, water or grass.
The starters are element (element) and power, in that order:
  "Charmander" has fire and 52.
  "Squirtle" has "water" and 48.
''',
        )

    def test_fact_table_read_only_and_structural_refusals(self):
        assert_refused(
            self,
            '''
The table are score, in that order:
  "a" has 1.
Let row be the table for "a".
If row is not nothing:
  Set row's score to 2.
''',
        )
        assert_refused(
            self,
            '''
The table are score, in that order:
  "a" has 1.
Let row be the table for "a".
If row is not nothing:
  Remove row.
''',
        )
        assert_refused(
            self,
            '''
The table are score and tag, in that order:
  "a" has 1 and "x".
  "a" has 2 and "y".
''',
        )
        assert_refused(
            self,
            '''
The table are score and tag, in that order:
  "a" has 1 and "x".
  "b" has "two" and "y".
''',
        )
        assert_refused(
            self,
            '''
Let x be "hi".
The table are label, in that order:
  "a" has "{x}".
''',
        )
        assert_refused(
            self,
            '''
The table are score and tag, in that order:
  "a" has:
    Score is 1.
''',
        )
        assert_refused(
            self,
            '''
The table are score and tag, in that order:
  "a" has:
    Score is 1.
    Score is 2.
    Tag is "x".
''',
        )
        assert_refused(
            self,
            '''
The table are score and tag, in that order:
  "a" has:
    Score is 1.
    Unknown is "x".
''',
        )

    def test_fact_table_thresholds_unsorted_and_boundaries(self):
        source = '''
The tiers are title and bonus, in that order:
  "Hero" from 30 has "Master" and $300.
  "Hero" from 10 has:
    Bonus is $100.
    Title is "Apprentice".
  "Hero" from 20.5 has "Veteran" and $200.
  "Hero" from -5 has "Novice" and $10.

Let t0 be the tiers for "Hero" at -10.
Let t1 be the tiers for "Hero" at -5.
Let t2 be the tiers for "Hero" at 10.
Let t3 be the tiers for "Hero" at 20.
Let t4 be the tiers for "Hero" at 20.5.
Let t5 be the tiers for "Hero" at 99.
Let t6 be the tiers for "Other" at 50.

Let r0 be t0's title or else "none".
Let r1 be t1's title or else "none".
Let r2 be t2's bonus or else $0.
Let r3 be t3's title or else "none".
Let r4 be t4's title or else "none".
Let r5 be t5's title or else "none".
Let r6 be t6's title or else "none".
Say "{r0}|{r1}|{r2}|{r3}|{r4}|{r5}|{r6}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["none|Novice|$100|Apprentice|Veteran|Master|none"],
        )

    def test_fact_table_threshold_refusals(self):
        assert_refused(
            self,
            '''
The tiers are title, in that order:
  "Hero" from 10 has "A".
  "Hero" has "B".
''',
        )
        assert_refused(
            self,
            '''
The tiers are title, in that order:
  "Hero" has "A".
  "Hero" from 10 has "B".
''',
        )
        assert_refused(
            self,
            '''
The tiers are title, in that order:
  "Hero" from 10 has "A".
  "Hero" from 10.0 has "B".
''',
        )
        assert_refused(
            self,
            '''
The tiers are title, in that order:
  "Hero" from 10 has "A".
Say the tiers for "Hero".
''',
        )
        assert_refused(
            self,
            '''
The tiers are title, in that order:
  "Hero" from 10 has "A".
Say the tiers for "Hero" at "ten".
''',
        )

    def test_multi_key_fact_table_compact_named_and_expressions(self):
        source = '''
An element is one of fire, water or grass.

The matchups give a factor (number) and a note (text) for an attacker (element) against a defender (element):
  fire against water gives 0.5 and "weak".
  water against fire gives:
    Note is "strong".
    Factor is 2.

The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" at 3 by 4 gives "Oak".
  "Town" at 1 by 2 gives:
    Occupant is "Guide".

Let m1 be the matchups for fire against water.
Let m2 be the matchups for water against fire.
Let m3 be the matchups for grass against fire.
Let c be 2.
Let g1 be the grid for "Lab" at (c + 1) by (2 * 2).
Let g2 be the grid for "Town" at 1 by 2.
Let g3 be the grid for "Town" at 9 by 9.

Let n1 be m1's note or else "none".
Let n2 be m2's note or else "none".
Let o1 be g1's occupant or else "empty".
Let o2 be g2's occupant or else "empty".
Let o3 be g3's occupant or else "empty".
Say "{m1's factor or else 1}:{n1}".
Say "{m2's factor or else 1}:{n2}".
Say "{m3's factor or else 1}".
Say "{o1}|{o2}|{o3}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["0.5:weak", "2:strong", "1", "Oak|Guide|empty"],
        )

    def test_multi_key_fact_table_refusals(self):
        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" by 4 at 3 gives "Oak".
''',
        )
        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" at 3 by 4 gives "Oak".
Let x be the grid for "Lab" by 4 at 3.
''',
        )
        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" at 3 by 4 gives "Oak".
  "Lab" at 3 by 4 gives "Elm".
''',
        )
        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" at "three" by 4 gives "Oak".
''',
        )
        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number) by a row (number):
  "Lab" at 3 by 4 gives 99.
''',
        )

    def test_fact_table_name_collision_refused(self):
        assert_refused(
            self,
            '''
The scores are points, in that order:
  "Ada" has 10.
Let scores be 5.
''',
        )

    def test_equality_index_on_thing_and_choice_properties_across_rollback(self):
        source = '''
A mood is one of calm, wary or fierce.
A dragon has a mood (mood).
A treasure has an owner (dragon).

There is a dragon called Smaug whose mood is fierce.
There is a dragon called Norbert whose mood is calm.
There is a treasure called Gem whose owner is Smaug.
There is a treasure called Ring whose owner is Norbert.

Say "{the number of dragons whose mood is fierce}|{the number of treasures whose owner is Smaug}".
Try:
  Set Smaug's mood to calm.
  Set Norbert's mood to fierce.
  Set Ring's owner to Smaug.
  Say "{the number of dragons whose mood is fierce}|{the number of treasures whose owner is Smaug}".
  Fail because "revert".
If that fails:
  Say "reverted".
Say "{the number of dragons whose mood is fierce}|{the number of treasures whose owner is Smaug}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["1|1", "1|2", "reverted", "1|1"])

    def test_total_of_worked_out_property_and_percent_refused(self):
        source = '''
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
The hoard of a dragon is the total worth of its treasures.
There is a dragon called Smaug whose age is 700.
There is a dragon called Norbert whose age is 5.
There is a treasure called Cup whose worth is $500 and whose owner is Smaug.
There is a treasure called Coin whose worth is $200 and whose owner is Norbert.
Say the total hoard of dragons.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["$700"])

        assert_refused(
            self,
            '''
A discount has a rate (percent).
Say the total rate of discounts.
''',
        )

    def test_fact_table_money_percent_and_empty_or_wrong_keyword_refused(self):
        source = '''
The rates are fee and cut, in that order:
  "basic" has $5 and 10%.
  "pro" has $25 and 2.5%.

Let b be the rates for "basic".
Let p be the rates for "pro".
Say "{b's fee or else $0}:{b's cut or else 0%}|{p's fee or else $0}:{p's cut or else 0%}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["$5:10%|$25:2.5%"])

        assert_refused(
            self,
            '''
The grid gives an occupant (text) for a place (text) at a col (number):
  "Lab" at 1 has "Oak".
''',
        )
        assert_refused(
            self,
            '''
The empty table are score, in that order:
Say "done".
''',
        )


if __name__ == "__main__":
    unittest.main()
