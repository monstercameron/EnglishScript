import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
    run_world,
)


class TestFeat11LoopsIndexedIterationAndExits(unittest.TestCase):
    def test_repeat_zero_positive_and_dynamic_expression(self):
        source = '''
Let total be 0.
Repeat 0 times:
  Add 100 to total.
Repeat 3 times:
  Add 2 to total.
Let left be 2.
Let right be 3.
Repeat (left + right) times:
  Add 1 to total.
Say total.
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["11"])

    def test_repeat_negative_and_fractional_raise_bad_count(self):
        caught_source = '''
Let results be an empty list of text.
Try:
  Repeat -2 times:
    Add "bad" to results.
If that fails because of a bad count:
  Add "neg" to results.
Try:
  Repeat 1.5 times:
    Add "bad" to results.
If that fails because of a bad count:
  Add "frac" to results.
Let n be -1.
Try:
  Repeat n times:
    Add "bad" to results.
If that fails because of a bad count:
  Add "dyn-neg" to results.
Let f be 5 / 2.
Try:
  Repeat f times:
    Add "bad" to results.
If that fails because of a bad count:
  Add "dyn-frac" to results.
Say (results joined with ",").
'''
        assert_clean_lint(self, caught_source)
        self.assertEqual(run_output(caught_source), ["neg,frac,dyn-neg,dyn-frac"])

        assert_runtime_error(self, 'Repeat -3 times:\n  Say "x".\n', "repeat")
        assert_runtime_error(self, 'Repeat 2.25 times:\n  Say "x".\n', "repeat")

    def test_while_normal_and_false_at_entry(self):
        source = '''
Let count be 0.
While count is more than 10:
  Add 1 to count.
Say "after-false={count}".
Let n be 4.
Let acc be 0.
While n is more than 0:
  Add n to acc.
  Subtract 1 from n.
Say "acc={acc} n={n}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["after-false=0", "acc=10 n=0"])

    def test_while_million_round_cap_is_unrecoverable(self):
        source = '''
Let ran be 0.
Try:
  While 1 is 1:
    Add 1 to ran.
If that fails:
  Say "recovered".
Either way:
  Say "either".
'''
        err, out = assert_runtime_error(self, source, "1,000,000")
        self.assertFalse(err.recoverable)
        self.assertEqual(out, [])

    def test_for_each_kind_adjectives_owner_and_whose_filters(self):
        source = '''
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
A treasure can be cursed.
A dragon is ancient when its age is at least 500.

There is a dragon called Smaug whose age is 771.
There is a dragon called Norbert whose age is 5.
There is a cursed treasure called Ring whose worth is $2,000 and whose owner is Smaug.
There is a treasure called Goblet whose worth is $3,000 and whose owner is Smaug.
There is a cursed treasure called Coin whose worth is $50 and whose owner is Smaug.
There is a cursed treasure called Pebble whose worth is $10 and whose owner is Norbert.

For each ancient dragon:
  Say "ancient:{it}".
For each cursed treasure of Smaug whose worth is at least $500 and whose worth is at most $2,500:
  Say "match:{its name}:{its worth}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["ancient:Smaug", "match:Ring:$2,000"])

    def test_for_each_named_over_group_list_and_set(self):
        source = '''
A dragon has an age (number).
There is a dragon called Smaug whose age is 771.
There is a dragon called Norbert whose age is 5.

To compare a dragon:
  For each rival in dragons whose age is more than 0:
    If the rival is not the dragon:
      Say "{the dragon}->{the rival}".

Compare Smaug.

Let words be a list of "alpha", "beta" and "gamma".
Let out be an empty list of text.
For each w in words:
  Add w to out.
Say (out joined with "-").

Let tags be a set of "red", "blue" and "red".
Let seen be an empty list of text.
For each tag in tags:
  Add tag to seen.
Say (seen joined with ",").
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["Smaug->Norbert", "alpha-beta-gamma", "red,blue"])

    def test_indexed_loops_over_list_set_group_and_empty(self):
        source = '''
A knight has a courage (number).
There is a knight called Gawain whose courage is 8.
There is a knight called Robin whose courage is 3.

Let letters batch be a list of "a", "b" and "c".
For each elem at idx in letters batch:
  Say "L{idx}:{elem}".

Let tag bag be a set of "x", "y" and "x".
For each tag at pos in tag bag:
  Say "S{pos}:{tag}".

For each hero at rank in knights whose courage is more than 0:
  Say "G{rank}:{hero}".

Let empty nums be an empty list of numbers.
For each num at i in empty nums:
  Say "E{i}:{num}".

Let empty tags be an empty set of text.
For each s at j in empty tags:
  Say "ES{j}:{s}".

For each k at m in knights whose courage is more than 100:
  Say "EG{m}:{k}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["L1:a", "L2:b", "L3:c", "S1:x", "S2:y", "G1:Gawain", "G2:Robin"],
        )

    def test_indexed_loop_pos_is_immutable_and_scoped(self):
        assert_refused(
            self,
            '''
Let xs be a list of 1 and 2.
For each x at pos in xs:
  Set pos to 9.
''',
        )
        assert_refused(
            self,
            '''
Let xs be a list of 1 and 2.
For each x at pos in xs:
  Say "{pos}:{x}".
Say pos.
''',
        )

    def test_removing_current_and_later_thing_during_for_each(self):
        source = '''
A token has a code (number).
There is a token called One whose code is 1.
There is a token called Two whose code is 2.
There is a token called Three whose code is 3.
There is a token called Four whose code is 4.

Let visited be an empty list of text.
For each token:
  Add token's name to visited.
  If token's code is 1:
    Remove Two.
  If token's code is 3:
    Remove the token.
Say (visited joined with ",").
Say "left={the number of tokens}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["One,Three,Four", "left=2"])

    def test_adding_things_during_for_each_uses_start_snapshot(self):
        source = '''
A spark has a level (number).
There is a spark called First whose level is 1.
There is a spark called Second whose level is 2.

Let pass one be an empty list of text.
For each spark:
  Add spark's name to pass one.
  There is a new spark called "Child-{spark's level}" whose level is spark's level + 10.
Say (pass one joined with ",").
Say "after={the number of sparks}".
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["First,Second", "after=4"])

    def test_mutating_list_and_set_during_for_each_uses_snapshot(self):
        source = '''
Let nums be a list of 10, 20 and 30.
Let seen nums be an empty list of text.
For each n at idx in nums:
  Add "{idx}:{n}" to seen nums.
  If n is 10:
    Add 40 to nums.
    Remove 20 from nums.
    Set item 1 of nums to 99.
Say (seen nums joined with ",").
Say (nums joined with ",").

Let words be a set of "a", "b" and "c".
Let seen words be an empty list of text.
For each w in words:
  Add w to seen words.
  If w is "a":
    Add "d" to words.
    Remove "b" from words.
Say (seen words joined with ",").
Say ((words in order) joined with ",").
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["1:10,2:20,3:30", "99,30,40", "a,b,c", "a,c,d"],
        )

    def test_stop_repeating_and_skip_this_round_in_repeat_and_while(self):
        source = '''
Let rep out be an empty list of numbers.
Let i be 0.
Repeat 6 times:
  Add 1 to i.
  If i is 2:
    Skip this round.
  If i is 5:
    Stop repeating.
  Add i to rep out.
Say (rep out joined with ",").

Let loop out be an empty list of numbers.
Let j be 0.
While j is less than 6:
  Add 1 to j.
  If j is 3:
    Skip this round.
  If j is 5:
    Stop repeating.
  Add j to loop out.
Say (loop out joined with ",").
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["1,3,4", "1,2,4"])

    def test_stop_at_this_noun_and_skip_this_noun_in_nested_loops(self):
        source = '''
A dragon has an age (number).
A treasure has a worth (money) and an owner (dragon).
There is a dragon called Smaug whose age is 771.
There is a dragon called Fafnir whose age is 600.
There is a dragon called Norbert whose age is 2.
There is a treasure called Coin whose worth is $10 and whose owner is Smaug.
There is a treasure called Crown whose worth is $500 and whose owner is Smaug.
There is a treasure called Gem whose worth is $900 and whose owner is Fafnir.
There is a treasure called Cup whose worth is $50 and whose owner is Norbert.

Let log be an empty list of text.
For each dragon:
  For each treasure of the dragon:
    If the treasure's worth is $10:
      Skip this treasure.
    Add "{the dragon}:{the treasure}" to log.
    If the treasure's worth is $900:
      Stop at this dragon.
Say (log joined with "|").

Let pairs be an empty list of text.
Let rows be a list of 1, 2 and 3.
Let cols be a list of 10 and 20.
For each r in rows:
  For each c in cols:
    If r is 2 and c is 10:
      Skip this r.
    If r is 3 and c is 20:
      Stop at this r.
    Add "{r}-{c}" to pairs.
Say (pairs joined with "|").
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["Smaug:Crown|Fafnir:Gem", "1-10|1-20|3-10"],
        )

    def test_stop_at_this_noun_and_skip_run_either_way_inside_try(self):
        source = '''
Let log be an empty list of text.
Let xs be a list of 1, 2 and 3.
For each x in xs:
  Try:
    Add "start:{x}" to log.
    If x is 1:
      Skip this x.
    If x is 2:
      Stop at this x.
    Add "end:{x}" to log.
  If that fails:
    Add "fail:{x}" to log.
  Either way:
    Add "either:{x}" to log.
Say (log joined with "|").
'''
        assert_clean_lint(self, source)
        self.assertEqual(run_output(source), ["start:1|either:1|start:2|either:2"])

    def test_stop_in_verb_and_reaction_only(self):
        source = '''
A knight has a purse (money).
A knight is broke when its purse is $0.
There is a knight called Robin whose purse is $10.
There is a knight called Gawain whose purse is $50.

Whenever a knight becomes broke:
  Say "broke-start:{the knight}".
  If the knight is Robin:
    Stop.
  Say "broke-end:{the knight}".

To scan knights:
  For each knight:
    Say "visit:{the knight}".
    If the knight is Robin:
      Stop.
  Say "never".

Scan knights.
Set Robin's purse to $0.
Set Gawain's purse to $0.
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            ["visit:Robin", "broke-start:Robin", "broke-start:Gawain", "broke-end:Gawain"],
        )

    def test_stop_refused_at_top_level_and_in_worked_out(self):
        assert_refused(self, "Stop.\n")
        assert_refused(
            self,
            '''
To work out the num (number):
  Stop.
''',
        )
        assert_refused(
            self,
            '''
To get val, giving (number):
  Stop.
''',
        )

    def test_end_the_program_stops_immediately_and_skips_either_way(self):
        source = '''
Try:
  Say "before".
  End the program.
  Say "after".
If that fails:
  Say "fail".
Either way:
  Say "either".
Say "unreachable".
'''
        world, out, _ = run_world(source)
        self.assertEqual(out, ["before"])
        self.assertEqual(world.exit_status, 0)

    def test_end_the_program_with_status_valid_bounds(self):
        for status_expr, expected in [
            ("0", 0),
            ("42", 42),
            ("255", 255),
            ("20 + 7", 27),
        ]:
            source = f'Say "go".\nEnd the program with status {status_expr}.\nSay "no".\n'
            world, out, _ = run_world(source)
            self.assertEqual(out, ["go"])
            self.assertEqual(world.exit_status, expected)

    def test_end_the_program_with_status_out_of_range_and_fractional(self):
        for bad_expr in ("-1", "256", "1.5"):
            source = f'End the program with status {bad_expr}.\n'
            try:
                assert_runtime_error(self, source)
            except AssertionError:
                assert_refused(self, source)

        for dyn_val in ("-1", "256", "3 / 2"):
            source = f'Let code be {dyn_val}.\nEnd the program with status code.\n'
            assert_runtime_error(self, source)

        assert_refused(self, 'End the program with status "ok".\n')

    def test_refuse_stop_repeating_and_skip_this_round_in_nested_or_missing_loops(self):
        assert_refused(self, "Stop repeating.\n")
        assert_refused(self, "Skip this round.\n")
        assert_refused(
            self,
            '''
Repeat 2 times:
  Repeat 2 times:
    Stop repeating.
''',
        )
        assert_refused(
            self,
            '''
Let n be 2.
While n is more than 0:
  Repeat 2 times:
    Skip this round.
  Subtract 1 from n.
''',
        )
        assert_refused(
            self,
            '''
To bail:
  Stop repeating.
Repeat 3 times:
  Bail.
''',
        )

    def test_refuse_for_each_kind_when_kind_already_in_view(self):
        assert_refused(
            self,
            '''
A dragon has an age (number).
For each dragon:
  For each dragon:
    Say the dragon.
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
To greet a dragon:
  For each dragon:
    Say the dragon.
''',
        )
        assert_refused(
            self,
            '''
A dragon has an age (number).
To greet a dragon:
  For each dragon in dragons:
    Say the dragon.
''',
        )

    def test_refuse_mutating_for_each_loop_variable(self):
        assert_refused(
            self,
            '''
A knight has a courage (number).
There is a knight called Gawain whose courage is 8.
There is a knight called Robin whose courage is 2.
For each knight:
  Set the knight to Robin.
''',
        )
        assert_refused(
            self,
            '''
Let xs be a list of 1, 2 and 3.
For each x in xs:
  Set x to 9.
''',
        )
        assert_refused(
            self,
            '''
Let xs be a list of 1, 2 and 3.
For each x in xs:
  Add 1 to x.
''',
        )

    def test_indexed_loop_with_skip_stop_and_nested_try_either_way_order(self):
        source = '''
Let log be an empty list of text.
Let rows be a list of "r1" and "r2".
Let cols be a list of 10, 20 and 30.
For each row at rpos in rows:
  Try:
    For each col at cpos in cols:
      Try:
        If cpos is 1 and rpos is 1:
          Skip this col.
        Add "{rpos}:{row}-{cpos}:{col}" to log.
        If rpos is 2 and cpos is 2:
          Stop at this row.
      If that fails:
        Add "inner-fail" to log.
      Either way:
        Add "inner-ew:{rpos}-{cpos}" to log.
  If that fails:
    Add "outer-fail" to log.
  Either way:
    Add "outer-ew:{rpos}" to log.
Say (log joined with "|").
'''
        assert_clean_lint(self, source)
        self.assertEqual(
            run_output(source),
            [
                "inner-ew:1-1|1:r1-2:20|inner-ew:1-2|1:r1-3:30|inner-ew:1-3|outer-ew:1|2:r2-1:10|inner-ew:2-1|2:r2-2:20|inner-ew:2-2|outer-ew:2"
            ],
        )

    def test_refuse_unknown_loop_noun_non_number_repeat_and_duplicate_index_name(self):
        assert_refused(
            self,
            '''
Let xs be a list of 1 and 2.
For each x in xs:
  Stop at this ghost.
''',
        )
        assert_refused(
            self,
            '''
Let xs be a list of 1 and 2.
For each x in xs:
  Skip this ghost.
''',
        )
        assert_refused(self, 'Repeat "3" times:\n  Say "x".\n')
        assert_refused(self, 'Repeat $3 times:\n  Say "x".\n')
        assert_refused(
            self,
            '''
Let pos be 1.
Let xs be a list of 1 and 2.
For each x at pos in xs:
  Say "{pos}:{x}".
''',
        )
        assert_refused(
            self,
            '''
Let xs be a list of 1 and 2.
For each x at x in xs:
  Say x.
''',
        )

    def test_end_the_program_with_status_inside_try_skips_either_way(self):
        source = '''
Try:
  Say "start".
  End the program with status 77.
If that fails:
  Say "fail".
Either way:
  Say "either".
'''
        world, out, _ = run_world(source)
        self.assertEqual(out, ["start"])
        self.assertEqual(world.exit_status, 77)


if __name__ == "__main__":
    unittest.main()
