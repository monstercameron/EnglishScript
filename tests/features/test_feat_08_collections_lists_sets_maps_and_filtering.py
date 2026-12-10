import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class CollectionsListsSetsMapsAndFilteringTests(unittest.TestCase):
    def test_list_creation_properties_and_refusals(self):
        src = """
A bag has some tags (list of text) and a label (text).
There is a bag called Pack whose label is "Travel".
Say the number of items in Pack's tags.
Add "map" to Pack's tags.
Let single be a list of 5.
Let empty nums be an empty list of numbers.
Say "{the number of items in Pack's tags}|{the number of items in single}|{the number of items in empty nums}".
"""
        self.assertEqual(run_output(src), ["0", "1|1|0"])

        assert_refused(self, 'Let xs be a list of 3, "eight" and 5.\n')
        assert_refused(self, "Say the number of items in a list of 1 and 2.\n")
        assert_refused(self, "Let xs be a list of 1 and 2.\nSay xs.\n")

    def test_nested_containers(self):
        src = """
Let matrix be an empty list of lists of numbers.
Let r1 be a list of 1 and 2.
Let r2 be a list of 3 and 4.
Add r1 to matrix.
Add r2 to matrix.
Let second row be item 2 of matrix.
If second row is not nothing:
  Say "{the number of items in matrix}|{item 1 of second row or else 0}".

Let tag groups be an empty list of sets of text.
Let s1 be a set of "a", "b", and "a".
Add s1 to tag groups.
Let first group be item 1 of tag groups.
If first group is not nothing:
  Say the number of items in first group.

Let tables be an empty list of maps from text to number.
Let m1 be an empty map from text to number.
Set the entry for "k" in m1 to 42.
Add m1 to tables.
Let first map be item 1 of tables.
If first map is not nothing:
  Say the entry for "k" in first map or else 0.
"""
        self.assertEqual(run_output(src), ["2|3", "2", "42"])

    def test_list_reading_and_aggregations(self):
        src = """
Let nums be a list of 9, 2, 5, 2, and 7.
Say the number of items in nums.
Say item 1 of nums or else 0.
Say item 5 of nums or else 0.
Say item 0 of nums or else -1.
Say item (-2) of nums or else -1.
Say item 6 of nums or else -1.
Say item 2.5 of nums or else -1.
Say ((items 2 to 4 of nums) joined with "-").
Say ((items 4 to 2 of nums) joined with "-").
Say the first of nums or else 0.
Say the last of nums or else 0.
Say the total of nums.
Say the smallest of nums or else 0.
Say the largest of nums or else 0.
Say the average of nums or else 0.
Say ((the unique items of nums) joined with ",").
"""
        self.assertEqual(
            run_output(src),
            [
                "5",
                "9",
                "7",
                "-1",
                "-1",
                "-1",
                "-1",
                "2-5-2",
                "",
                "9",
                "7",
                "25",
                "2",
                "9",
                "5",
                "9,2,5,7",
            ],
        )

    def test_item_unary_minus_before_or_else(self):
        src = "Let nums be a list of 1 and 2.\nSay item -2 of nums or else 0.\n"
        self.assertEqual(run_output(src), ["0"])

    def test_list_joined_membership_and_position(self):
        src = """
Let prices be a list of $1, $2.50, and $10.
Say prices joined with " + ".
Let pcts be a list of 10% and 25%.
Say pcts joined with " / ".
Let words be a list of "alpha", "beta", "alpha".
If "beta" is in words and "gamma" is not in words:
  Say "mem-ok".
Say the position of "alpha" in words or else 0.
Say the position of "gamma" in words or else 0.
"""
        self.assertEqual(run_output(src), ["$1 + $2.50 + $10", "10% / 25%", "mem-ok", "1", "0"])

        assert_refused(self, 'Let xs be a list of 1 and 2.\nLet x (number, if any) be nothing.\nIf x is in xs:\n  Say "no".\n')

    def test_list_mutations_missing_item_and_rollback(self):
        src = """
Let xs be a list of "a", "b", "c", "b", "d".
Add "e" to xs.
Remove "b" from xs.
Remove "missing" from xs.
Set item 1 of xs to "A".
Remove item 3 from xs.
Remove the first item from xs.
Remove the last item from xs.
Say xs joined with ",".

Try:
  Set item 9 of xs to "Z".
If that fails because of a missing item:
  Say "set-missing".

Try:
  Remove item 9 from xs.
If that fails because of a missing item:
  Say "remove-missing".

Let empty be an empty list of text.
Try:
  Remove the first item from empty.
If that fails because of a missing item:
  Say "first-missing".
Try:
  Remove the last item from empty.
If that fails because of a missing item:
  Say "last-missing".

Try:
  Add "temp" to xs.
  Fail because "undo".
If that fails:
  Say xs joined with ",".
"""
        self.assertEqual(
            run_output(src),
            [
                "c,d",
                "set-missing",
                "remove-missing",
                "first-missing",
                "last-missing",
                "c,d",
            ],
        )

    def test_for_each_snapshot_and_indexed_loops(self):
        src = """
Let xs be a list of 1, 2, and 3.
Let seen be an empty list of numbers.
For each x at pos in xs:
  Add (x * 10 + pos) to seen.
  Add 99 to xs.
Say seen joined with ",".
Say the number of items in xs.
"""
        self.assertEqual(run_output(src), ["11,22,33", "6"])

    def test_removing_thing_prunes_list_set_and_map_properties(self):
        src = """
A gem has a label (text).
A vault has some shelf (list of gems), some unique gems (set of gems), a prices (map from gem to money), and a slots (map from text to gem).
There is a gem called Ruby whose label is "ruby".
There is a gem called Opal whose label is "opal".
There is a vault called Bank.
Add Ruby to Bank's shelf.
Add Opal to Bank's shelf.
Add Ruby to Bank's unique gems.
Add Opal to Bank's unique gems.
Set the entry for Ruby in Bank's prices to $100.
Set the entry for Opal in Bank's prices to $50.
Set the entry for "top" in Bank's slots to Ruby.
Set the entry for "bottom" in Bank's slots to Opal.
Let local copy be a list of Ruby and Opal.
Remove Ruby.
Say "{the number of items in Bank's shelf}|{the number of items in Bank's unique gems}|{the number of entries in Bank's prices}|{the number of entries in Bank's slots}|{the number of items in local copy}".
"""
        self.assertEqual(run_output(src), ["1|1|1|1|2"])

    def test_set_operations_dedup_order_and_rollback(self):
        src = """
Let tags be a set of "zebra", "apple", "zebra", and "mango".
Add "apple" to tags.
Add "berry" to tags.
Say the number of items in tags.
If "mango" is in tags and "peach" is not in tags:
  Say "set-mem".
Let visited be an empty list of text.
For each t at i in tags:
  Add "{i}:{t}" to visited.
Say visited joined with ",".
Say ((tags in order) joined with ",").
Say ((tags in reverse order) joined with ",").
Try:
  Remove "zebra" from tags.
  Fail because "undo".
If that fails:
  Say the number of items in tags.
Remove "apple" from tags.
Remove "absent" from tags.
Say the number of items in tags.
"""
        self.assertEqual(
            run_output(src),
            [
                "4",
                "set-mem",
                "1:zebra,2:apple,3:mango,4:berry",
                "apple,berry,mango,zebra",
                "zebra,mango,berry,apple",
                "4",
                "3",
            ],
        )

        assert_refused(self, 'Let s be a set of 1 and "two".\n')

    def test_map_operations_keys_values_and_refusals(self):
        src = """
Let scores be an empty map from text to number.
Set the entry for "Alice" in scores to 10.
Set the entry for "Bob" in scores to 25.
Set the entry for "Alice" in scores to 15.
Say the number of entries in scores.
Say the entry for "Alice" in scores or else 0.
Say the entry for "Cara" in scores or else -1.
If "Bob" is in scores and "Cara" is not in scores:
  Say "map-mem".
Say (the keys of scores) joined with ",".
Say (the values of scores) joined with ",".
Remove the entry for "Bob" from scores.
Remove the entry for "Nobody" from scores.
Say the number of entries in scores.
"""
        self.assertEqual(
            run_output(src),
            ["2", "15", "-1", "map-mem", "Alice,Bob", "15,25", "1"],
        )

        assert_refused(self, 'Let m be an empty map from text to number.\nSet the entry for 5 in m to 1.\n')
        assert_refused(self, 'Let m be an empty map from text to number.\nSet the entry for "a" in m to "x".\n')
        assert_refused(self, 'Let m be an empty map from text to number.\nLet x (number) be the entry for "a" in m.\n')
        assert_refused(self, "Let m be an empty map from list of numbers to number.\n")

    def test_map_entry_mutations_and_missing_entry_error(self):
        src = """
Let counts be an empty map from text to number.
Set the entry for "a" in counts to 10.
Add 5 to the entry for "a" in counts.
Subtract 3 from the entry for "a" in counts.
Multiply the entry for "a" in counts by 4.
Divide the entry for "a" in counts by 6.
Say the entry for "a" in counts or else 0.

Let lists map be an empty map from text to list of text.
Let seed be a list of "x".
Set the entry for "k" in lists map to seed.
Add "y" to the entry for "k" in lists map.
Remove "x" from the entry for "k" in lists map.
Let empty be an empty list of text.
Say ((the entry for "k" in lists map or else empty) joined with ",").

Try:
  Add 1 to the entry for "missing" in counts.
If that fails because of a missing entry:
  Say "missing-add".
Try:
  Subtract 1 from the entry for "missing" in counts.
If that fails because of a missing entry:
  Say "missing-sub".
Try:
  Multiply the entry for "missing" in counts by 2.
If that fails because of a missing entry:
  Say "missing-mul".
Try:
  Divide the entry for "missing" in counts by 2.
If that fails because of a missing entry:
  Say "missing-div".
"""
        self.assertEqual(
            run_output(src),
            ["8", "y", "missing-add", "missing-sub", "missing-mul", "missing-div"],
        )

    def test_sorting_and_projection_on_things_and_records(self):
        src = """
A card has a label (text) and a rank (number).
There is a card called C1 whose label is "First" and whose rank is 3.
There is a card called C2 whose label is "Second" and whose rank is 1.
There is a card called C3 whose label is "Third" and whose rank is 3.
Let deck be a list of C1, C2, and C3.
Say ((the label of each card in (deck in order of rank)) joined with ",").
Say ((the label of each card in (deck in reverse order of rank)) joined with ",").

A point is a record with a tag (text) and a weight (number).
Let p1 be a point whose tag is "P1" and whose weight is 10.
Let p2 be a point whose tag is "P2" and whose weight is 2.
Let pts be a list of p1 and p2.
Say ((the tag of each point in (pts in order of weight)) joined with ",").
Say ((the tag of each point in (pts in reverse order of weight)) joined with ",").
"""
        self.assertEqual(
            run_output(src),
            ["Second,First,Third", "First,Third,Second", "P2,P1", "P1,P2"],
        )

    def test_declarative_filtering_where_forms(self):
        src = """
A product has a title (text) and a price (money).
There is a product called Mug whose title is "Mug" and whose price is $5.
There is a product called Kettle whose title is "Kettle" and whose price is $25.
There is a product called Teapot whose title is "Teapot" and whose price is $40.

Let pricey be all products where its price is at least $20.
Let cheap be all products where each item's price is less than $10.
Say ((the title of each product in pricey) joined with ",").
Say ((the title of each product in cheap) joined with ",").

Let nums be a list of 1, 8, 3, and 12.
Let big be nums where it is more than 5.
Let small be nums where each n is at most 5.
Say (big joined with ",").
Say (small joined with ",").

Let words be a set of "cat", "elephant", "dog", "tiger".
Let long words be words where each w is not "cat" and (the length of w) is at least 5.
Say ((long words in order) joined with ",").

Let collected be an empty list of numbers.
For each v in nums where each n is more than 2:
  Add v to collected.
Say (collected joined with ",").
"""
        self.assertEqual(
            run_output(src),
            ["Kettle,Teapot", "Mug", "8,12", "1,3", "elephant,tiger", "8,3,12"],
        )

    def test_declarative_filtering_refusals(self):
        assert_refused(
            self,
            """
A dog has an age (number).
There is a dog called Rex whose age is 4.
For each dog:
  Let nums be a list of 1, 2 and 3.
  Let big be nums where it is more than 1.
""",
            "where each",
        )
        assert_refused(
            self,
            """
Let nums be a list of 1, 2 and 3.
Say the number of items in nums where each n is more than 1.
""",
        )

    def test_typed_json_roundtrip_all_value_types(self):
        src = """
A point is a record with an x (number) and a y (number).
A note is one of:
  empty.
  filled with a body (text).

Let nums be a list of 1, 2, and 3.
Let back nums be (the json of nums) from json as (list of numbers).
If back nums is not nothing:
  Say (back nums joined with ",").

Let s be a set of "a" and "b".
Let back s be (the json of s) from json as (set of text).
If back s is not nothing:
  Say ((back s in order) joined with ",").

Let m be an empty map from text to number.
Set the entry for "k" in m to 7.
Let back m be (the json of m) from json as (map from text to number).
If back m is not nothing:
  Say (the entry for "k" in back m or else 0).

Let p be a point whose x is 3 and whose y is 4.
Let back p be (the json of p) from json as (point).
If back p is not nothing:
  Say "{back p's x},{back p's y}".

Let n (note) be filled whose body is "hi".
Let back n be (the json of n) from json as (note).
If back n is not nothing:
  Depending on back n:
    For empty:
      Say "empty".
    For filled:
      Say back n's body.

Let d be the date "2026-03-01".
Let back d be (the json of d) from json as (date).
Say back d or else the date "2000-01-01".

Let cash be $12.50.
Let back cash be (the json of cash) from json as (money).
Say back cash or else $0.
"""
        self.assertEqual(
            run_output(src),
            ["1,2,3", "a,b", "7", "3,4", "hi", "2026-03-01", "$12.50"],
        )

    def test_typed_json_malformed_and_type_mismatch_return_nothing(self):
        src = """
A point is a record with an x (number) and a y (number).
Let bad1 be "{{not json" from json as (map from text to number).
Let bad2 be "[1, ""two""]" from json as (list of numbers).
Let bad3 be "123" from json as (text).
Let bad4 be "{{}}" from json as (list of numbers).
Let bad5 be "{{""x"": 1}}" from json as (point).
Let bad6 be "NaN" from json as (number).
Let bad7 be "Infinity" from json as (number).
Let bad8 be "true" from json as (number).
Let bad9 be "1" from json as (yes or no).
Say "{whether bad1 is nothing}|{whether bad2 is nothing}|{whether bad3 is nothing}|{whether bad4 is nothing}|{whether bad5 is nothing}".
Say "{whether bad6 is nothing}|{whether bad7 is nothing}|{whether bad8 is nothing}|{whether bad9 is nothing}".
"""
        self.assertEqual(run_output(src), ["yes|yes|yes|yes|yes", "yes|yes|yes|yes"])

    def test_typed_json_refusals_entities_and_private_data(self):
        assert_refused(
            self,
            'A thingy has a label (text).\nLet x be "{{}}" from json as thingies.\n',
        )
        assert_refused(
            self,
            """
A member has a title (text) and a private secret (text).
There is a member called Ada whose title is "Ada" and whose secret is "pw".
Say the json of Ada.
""",
            "private",
        )
        assert_refused(
            self,
            """
A cred is a record with a user (text) and a confidential keycode (text).
Let c be a cred whose user is "u" and whose keycode is "tok".
Say the json of c.
""",
            "private",
        )

    def test_group_snapshot_semantics_and_empty_collections(self):
        src = """
A coin has a worth (money).
There is a coin called Penny whose worth is $1.
Let snap be all coins.
There is a new coin whose worth is $5.
Say "{the number of items in snap}|{the number of coins}".

Let empty nums be an empty list of numbers.
Let empty cash be an empty list of money.
Let empty joined be empty nums joined with ",".
Say "{the number of items in empty nums}|{the total of empty nums}|{the total of empty cash}".
Say "{whether (the first of empty nums) is nothing}|{whether (the last of empty nums) is nothing}".
Say "{whether (the smallest of empty nums) is nothing}|{whether (the largest of empty nums) is nothing}|{whether (the average of empty nums) is nothing}".
Say "[{empty joined}]".
"""
        self.assertEqual(
            run_output(src),
            ["1|2", "0|0|$0", "yes|yes", "yes|yes|yes", "[]"],
        )

    def test_clean_lint_on_collections(self):
        src = """
Let nums be a list of 4, 1, 3, and 1.
Let uniq be the unique items of nums.
Let big be uniq where each n is more than 1.
Let ordered be big in order.
Let tags be a set of "b" and "a".
Let m be an empty map from text to number.
Set the entry for "count" in m to (the number of items in ordered).
Let ordered joined be ordered joined with ",".
Let tags joined be (tags in order) joined with ",".
Let count val be the entry for "count" in m or else 0.
Say "{ordered joined}|{tags joined}|{count val}".
"""
        assert_clean_lint(self, src)
        self.assertEqual(run_output(src), ["3,4|a,b|2"])


if __name__ == "__main__":
    unittest.main()
