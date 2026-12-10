import unittest

from tests.features._helpers import (
    assert_clean_lint,
    assert_proves,
    assert_refused,
    assert_runtime_error,
    run_output,
)


class RecordsChoicesUnionsAndGenericsTests(unittest.TestCase):
    def test_value_records_single_line_block_copy_and_oxford_commas(self):
        src = """
A point is a record with an x (number) and a y (number).
A purchase order is a record with:
  a code (text).
  a qty (number).
  a note (text, if any).

Let p1 be a point whose x is 3 and whose y is 4.
Let p2 be a copy of p1 whose y is 9.
Let po1 be a purchase order whose code is "PO-1", whose qty is 5, and whose note is "rush".
Let po2 be a purchase order whose code is "PO-2" and whose qty is 1.
Let po3 be a copy of po1 whose note is nothing.
Let n1 be po1's note or else "none".
Let n2 be po2's note or else "none".
Let n3 be po3's note or else "none".
Say "{p1's x},{p1's y}|{p2's x},{p2's y}".
Say "{po1's code}:{po1's qty}:{n1}".
Say "{po2's code}:{n2}|{n3}".
"""
        self.assertEqual(
            run_output(src),
            ["3,4|3,9", "PO-1:5:rush", "PO-2:none|none"],
        )

    def test_value_record_structural_equality_hashing_and_collections(self):
        src = """
A pair key is a record with a left (text) and a right (number).
Let first key be a pair key whose left is "k" and whose right is 1.
Let second key be a pair key whose left is "k" and whose right is 1.
Let third key be a copy of first key whose right is 2.

If first key is second key and first key is not third key:
  Say "eq-ok".

Let xs be a list of first key and third key.
If second key is in xs:
  Say "in-ok".
Remove second key from xs.
Say the number of items in xs.

Let s be a set of first key, second key, and third key.
Say the number of items in s.

Let m be an empty map from pair key to text.
Set the entry for first key in m to "hit".
Say the entry for second key in m or else "miss".

Let chosen be first key.
Set chosen to second key, except:
  Use third key for first key.
Say chosen's right.
"""
        self.assertEqual(run_output(src), ["eq-ok", "in-ok", "1", "2", "hit", "2"])

        assert_refused(
            self,
            """
A bucket is a record with some items (list of numbers).
Let m be an empty map from bucket to number.
""",
        )

    def test_value_record_worked_out_props_adjectives_and_json(self):
        src = """
A box is a record with a width (number) and a height (number).
The area of a box is its width * its height.
A box is tall when its height is more than its width.

Let b1 be a box whose width is 3 and whose height is 10.
Let b2 be a box whose width is 8 and whose height is 2.
Say "{b1's area}|{whether b1 is tall}|{whether b2 is tall}".

Let raw be the json of b1.
Let back be raw from json as (box).
If back is not nothing:
  Say "{back's width}x{back's height}={back's area}".
"""
        self.assertEqual(run_output(src), ["30|yes|no", "3x10=30"])

    def test_value_record_nested_whose_and_all_entity_refusals(self):
        src = """
A point is a record with an x (number).
A segment is a record with a start (point) and a finish (point).
Let seg be a segment whose start is (a point whose x is 1) and whose finish is (a point whose x is 5).
Say "{seg's start's x}->{seg's finish's x}".
"""
        self.assertEqual(run_output(src), ["1->5"])

        for bad in (
            "A point is a record with an x (number).\nA segment is a record with a start (point) and a finish (point).\nLet seg be a segment whose start is a point whose x is 1 and whose finish is a point whose x is 5.\n",
            "A point is a record with an x (number).\nLet p be a point whose x is 1.\nSet p's x to 2.\n",
            "A point is a record with an x (number).\nThere is a point called Origin whose x is 0.\n",
            "A point is a record with an x (number).\nLet p be a new point whose x is 1.\n",
            "A point is a record with an x (number).\nLet p be a point whose x is 1.\nRemove p.\n",
            "A point is a record with an x (number).\nA point also has a y (number).\n",
            "A point is a record with an x (number).\nA point starts with an x of 0.\n",
            "A point is a record with an x (number).\nA point can be marked.\n",
            "A point is a record with a permanent x (number).\n",
            'A point is a record with an x (number).\nKeep each point\'s x as 1.\n',
            'A point is a record with an x (number).\nA point is big when its x is more than 5.\nWhenever a point becomes big:\n  Say "big".\n',
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_fixed_choice_sets_order_and_navigation(self):
        src = """
A traffic light is one of red, amber or green light.
Let cur (traffic light) be red.
Say "{cur}|{cur as a number}".
Let nxt be the next choice after cur or else red.
Say "{nxt}|{nxt as a number}".
Let nxt2 be the next choice after nxt or else red.
Say "{nxt2}|{nxt2 as a number}".
Say whether (the next choice after nxt2) is nothing.
Say whether (the choice before cur) is nothing.
Say the choice before nxt2 or else red.
Say 2 as a traffic light or else red.
Say whether (0 as a traffic light) is nothing.
Say whether (4 as a traffic light) is nothing.
Say whether (1.5 as a traffic light) is nothing.
Let maybe light (traffic light, if any) be nothing.
Say whether (maybe light as a number) is nothing.
Say whether (the next choice after maybe light) is nothing.
Say whether (the choice before maybe light) is nothing.
"""
        self.assertEqual(
            run_output(src),
            [
                "red|1",
                "amber|2",
                "green light|3",
                "yes",
                "yes",
                "amber",
                "amber",
                "yes",
                "yes",
                "yes",
                "yes",
                "yes",
                "yes",
            ],
        )

    def test_shared_choice_words_and_choice_refusals(self):
        src = """
A heat is one of low, medium or high.
A priority is one of low, normal or urgent.
Let h (heat) be low.
Let p (priority) be low.
Say "{h}:{h as a number}|{p}:{p as a number}".
Say "{the next choice after h or else high}|{the next choice after p or else urgent}".
"""
        self.assertEqual(run_output(src), ["low:1|low:1", "medium|normal"])

        assert_refused(self, "A heat is one of low or high.\nLet h (heat) be warm.\n")
        assert_refused(self, 'A heat is one of low or high.\nLet h (heat) be low.\nIf h is less than high:\n  Say "no".\n')
        assert_refused(self, 'A heat is one of low or high.\nLet h (heat) be low.\nIf h < high:\n  Say "no".\n')
        assert_refused(self, "A solo is one of only.\n")

    def test_tagged_unions_payloads_plural_and_irregular_plural(self):
        src = """
A leaf (plural leaves) is one of:
  empty.
  bundle with some tags (list of text) and a weight (number).

Let b1 (leaf) be bundle whose tags are a list of "a" and "b", and whose weight is 3.
Let b2 (leaf) be bundle whose tags are a list of "a" and "b", and whose weight is 3.
Let e (leaf) be empty.
Let pile (list of leaves) be a list of b1 and e.
Say the number of items in pile.
If b1 is b2 and b1 is not e:
  Say "union-eq".
Depending on b1:
  For empty:
    Say "empty".
  For bundle:
    Let tags joined be b1's tags joined with ",".
    Say "{tags joined}:{b1's weight}".
"""
        self.assertEqual(run_output(src), ["2", "union-eq", "a,b:3"])

        assert_refused(
            self,
            """
A bad is one of:
  empty.
  box with a variant (text).
""",
        )

    def test_tagged_union_narrowing_all_forms_and_refusals(self):
        src = """
A loadstate is one of:
  idle.
  ready with a count (number).
  failed with a reason (text).

To work out the code (number) for a st (loadstate):
  Choose the answer by the st:
    For idle, use 0.
    For ready, use the st's count.
    For failed, use -1.

To report a st (loadstate):
  If the st is not ready:
    Say "not-ready".
    Stop.
  Say "guarded:{the st's count}".

Let s1 (loadstate) be ready whose count is 7.
Let s2 (loadstate) be failed whose reason is "oops".
If s1 is ready:
  Say "if:{s1's count}".
If s2 is not failed:
  Say "skip".
Otherwise:
  Say "else:{s2's reason}".
Say "choose:{the code for s1},{the code for s2}".
Report s1.
Report s2.
Let inline1 be s1's count if s1 is ready, otherwise 0.
Let inline2 be 0 if s2 is not ready, otherwise s2's count.
Say "inline:{inline1},{inline2}".
"""
        self.assertEqual(
            run_output(src),
            [
                "if:7",
                "else:oops",
                "choose:7,-1",
                "guarded:7",
                "not-ready",
                "inline:7,0",
            ],
        )

        assert_refused(
            self,
            """
A loadstate is one of:
  idle.
  ready with a count (number).
Let s (loadstate) be idle.
Say s's count.
""",
        )
        assert_refused(
            self,
            """
A loadstate is one of:
  idle.
  ready with a count (number).
  failed with a reason (text).
Let s (loadstate) be ready whose count is 1.
If s is ready:
  Say s's reason.
""",
        )
        assert_refused(
            self,
            """
A loadstate is one of:
  idle.
  ready with a count (number).
Let s (loadstate) be ready.
""",
        )

    def test_recursive_and_mutually_recursive_records_and_unions(self):
        src = """
A chain node is a record with:
  a value (number).
  a rest (chain node, if any).

To work out the chain sum (number) of a node (chain node):
  If the node's rest is nothing:
    The answer is the node's value.
  The answer is the node's value + (the chain sum of (the node's rest)).

An expr is one of:
  num with a val (number).
  summed with a left (expr) and a right (expr).
  run with a body (stmt).

A stmt is one of:
  ret with an item (expr).
  zero.

To work out the eval (number) of an e (expr):
  Depending on the e:
    For num:
      The answer is the e's val.
    For summed:
      The answer is (the eval of (the e's left)) + (the eval of (the e's right)).
    For run:
      The answer is the run stmt of (the e's body).

To work out the run stmt (number) of a s (stmt):
  Depending on the s:
    For ret:
      The answer is the eval of (the s's item).
    For zero:
      The answer is 0.

Let c1 be a chain node whose value is 10.
Let c2 be a chain node whose value is 5 and whose rest is c1.
Say the chain sum of c2.

Let ast (expr) be summed whose left is (num whose val is 3) and whose right is (run whose body is (ret whose item is (num whose val is 9))).
Say the eval of ast.
"""
        self.assertEqual(run_output(src), ["15", "12"])

        tree_proof = """
A tree is one of:
  leaf with a val (number).
  fork with a left (tree) and a right (tree).

To work out the leaves count (number) of a t (tree):
  Each recursive call uses a smaller the t.
  By the end, the answer is at least 1.
  Depending on the t:
    For leaf:
      The answer is 1.
    For fork:
      The answer is (the leaves count of (the t's left)) + (the leaves count of (the t's right)).
"""
        assert_proves(self, tree_proof)

    def test_generic_records_and_choice_sets_single_and_multi_param(self):
        src = """
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A pair of any first type and any second type is a record with:
  a left (first type).
  a right (second type).

A page of any item type is a record with:
  some entries (list of that type).
  a cursor (text, if any).

Let r (result of text) be success whose value is "done".
Depending on r:
  For success:
    Say r's value.
  For failure:
    Say r's reason.

Let pr (pair of text and number) be a pair of text and number whose left is "age" and whose right is 42.
Say "{pr's left}={pr's right}".

Let pg (page of number) be a page of number whose entries are a list of 10 and 20, and whose cursor is "next".
Let cursor label be pg's cursor or else "end".
Say "{the number of items in (pg's entries)}:{cursor label}".
"""
        self.assertEqual(run_output(src), ["done", "age=42", "2:next"])

    def test_generic_nested_instantiations_optionals_and_hashing(self):
        src = """
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

A pair of any first type and any second type is a record with:
  a left (first type).
  a right (second type).

To build nested, giving (result of (pair of text and number)):
  Let p be a pair of text and number whose left is "ok" and whose right is 7.
  The answer is success whose value is p.

To build optional, giving (result of (text, if any)):
  The answer is success whose value is nothing.

Build nested and let r1 be the result.
Depending on r1:
  For success:
    Say "{r1's value's left}:{r1's value's right}".
  For failure:
    Say r1's reason.

Build optional and let r2 be the result.
Depending on r2:
  For success:
    Say r2's value or else "empty".
  For failure:
    Say r2's reason.

Let cache be an empty map from result of text to number.
Let k (result of text) be success whose value is "key".
Set the entry for k in cache to 99.
Say the entry for k in cache or else 0.

Let p1 be a pair of text and number whose left is "a" and whose right is 1.
Let p2 be a copy of p1 whose right is 9.
Let raw p2 be the json of p2.
Let back p2 be raw p2 from json as (pair of text and number).
If back p2 is not nothing:
  Say "{back p2's left}:{back p2's right}".
"""
        self.assertEqual(run_output(src), ["ok:7", "empty", "99", "a:9"])

    def test_generic_refusals(self):
        for bad in (
            """
A pair of any first type and any second type is a record with:
  a left (that type).
  a right (second type).
""",
            """
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).
Let r (result of text and number) be failure whose reason is "no".
""",
            """
A pair of any first type and any second type is a record with:
  a left (first type).
  a right (second type).
Let p (pair of text) be a pair whose left is "a".
""",
            """
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).
Let r (result of number) be success whose value is "not a number".
""",
            """
A box of any item type is a record with:
  a nested (box of (list of that type), if any).
""",
            """
A page of any item type is a record with:
  some entries (list of that type).
Let cache be an empty map from page of text to number.
""",
            """
To swap an item of any item type:
  Say "no".
""",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_constrained_numeric_types_all_forms(self):
        src = """
An age is a whole number between 0 and 150.
A score is a number that is at least 0 and at most 100.
A positive num is a number that is always positive.
A nonneg num is a number that is never negative.
A nonzero num is a number that is never zero.
A high num is a number that is more than 10.
A low num is a number that is less than 5.
An even num is a whole number that is divisible by 2.
A small choice is a whole number that is one of 1, 2 or 3.
A euro price is EUR that is never negative.
A discount is a percent between 0% and 100%.

Let age val (age) be 30.
Let s (score) be 99.5.
Let p (positive num) be 0.25.
Let nn (nonneg num) be 0.
Let nz (nonzero num) be -3.
Let hi (high num) be 11.
Let lo (low num) be 4.
Let ev (even num) be 8.
Let sc (small choice) be 2.
Let ep (euro price) be €12.50.
Let dc (discount) be 25%.
Say "{age val}|{s}|{p}|{nn}|{nz}|{hi}|{lo}|{ev}|{sc}|{ep}|{dc}".
"""
        self.assertEqual(
            run_output(src),
            ["30|99.5|0.25|0|-3|11|4|8|2|€12.50|25%"],
        )

    def test_constrained_text_date_and_chained_refinements(self):
        src = """
A code pattern looks like "#" and 3 digits.
A tag code is text matching a code pattern.
A non empty label is text that is never empty.
A short title is text whose length is between 2 and 5.
A fixed tier is text that is one of "gold", "silver" or "bronze".
A spring date is a date between the date "2026-03-01" and the date "2026-05-31".
An early date is a date that comes before the date "2026-06-01".
A late date is a date that comes after the date "2026-01-01".
An age is a whole number between 0 and 150.
An adult age is an age that is at least 18.

Let c (tag code) be "#123".
Let l (non empty label) be "hello".
Let sn (short title) be "Ada".
Let ft (fixed tier) be "gold".
Let sd (spring date) be the date "2026-04-15".
Let ed (early date) be the date "2026-02-01".
Let ld (late date) be the date "2026-07-04".
Let aa (adult age) be 25.
Say "{c}|{l}|{sn}|{ft}|{sd}|{ed}|{ld}|{aa}".
"""
        self.assertEqual(
            run_output(src),
            ["#123|hello|Ada|gold|2026-04-15|2026-02-01|2026-07-04|25"],
        )

    def test_constrained_types_compile_refusals_and_unsatisfiable(self):
        for bad in (
            "An age is a whole number between 0 and 150.\nLet age val (age) be 200.\n",
            "An age is a whole number between 0 and 150.\nLet age val (age) be 12.5.\n",
            "A pos is a number that is always positive.\nLet p (pos) be 0.\n",
            "A nz is a number that is never zero.\nLet z (nz) be 0.\n",
            "An even is a whole number that is divisible by 2.\nLet e (even) be 3.\n",
            'A label is text that is never empty.\nLet s (label) be "".\n',
            'A short is text whose length is between 2 and 4.\nLet s (short) be "a".\n',
            'A pat looks like "#" and 3 digits.\nA code is text matching a pat.\nLet c (code) be "#12".\n',
            'A spring is a date between the date "2026-03-01" and the date "2026-05-31".\nLet d (spring) be the date "2026-07-01".\n',
            "A broken range is a whole number between 10 and 5.\n",
            "An impossible is a number that is at least 10 and at most 5.\n",
            "A no integer is a whole number between 1.2 and 1.8.\n",
            "A bad len is text whose length is at least 5 and at most 2.\n",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_constrained_types_runtime_broken_rule_and_safe_conversion(self):
        src = """
An age is a whole number between 0 and 150.
Let age val (age) be 100.
Try:
  Add 60 to age val.
If that fails because of a broken rule:
  Say "caught:{age val}".

Let ok be 42 as an age.
Let bad1 be 200 as an age.
Let bad2 be 12.5 as an age.
If ok is not nothing:
  Say "{ok}|{whether bad1 is nothing}|{whether bad2 is nothing}".

If 25 can be read as an age and -5 cannot be read as an age:
  Say "read-check".
"""
        self.assertEqual(run_output(src), ["caught:100", "42|yes|yes", "read-check"])

        uncaught = """
An age is a whole number between 0 and 150.
Let raw be 200.
Let age val (age) be raw.
Say age val.
"""
        assert_runtime_error(self, uncaught)

    def test_constrained_type_or_else_with_valid_literal(self):
        src = """
An age is a whole number between 0 and 150.
Let ok be 42 as an age.
Say ok or else 0.
"""
        self.assertEqual(run_output(src), ["42"])

    def test_constrained_types_collection_invariance_and_exhaustiveness(self):
        assert_refused(
            self,
            """
An age is a whole number between 0 and 150.
To accept a nums (list of numbers):
  Say "ok".
Let ages be an empty list of ages.
Add 20 to ages.
Accept ages.
""",
        )

        src = """
A rating is a whole number between 1 and 5.
To work out the label (text) of a score (rating):
  Choose the answer by the score:
    For 1 to 2, use "low".
    For 3, use "mid".
    For 4 to 5, use "high".
Let r (rating) be 3.
Say the label of r.
"""
        self.assertEqual(run_output(src), ["mid"])

        assert_refused(
            self,
            """
A rating is a whole number between 1 and 5.
To work out the label (text) of a score (rating):
  Choose the answer by the score:
    For 1 to 2, use "low".
    For 4 to 5, use "high".
""",
        )

    def test_clean_lint_on_records_unions_generics_and_refinements(self):
        src = """
An age is a whole number between 0 and 150.
A person record is a record with a label (text) and an age (age).
A result of any value type is one of:
  success with a value of that type.
  failure with a reason (text).

Let p be a person record whose label is "Ada" and whose age is 36.
Let r (result of person record) be success whose value is p.
Depending on r:
  For success:
    Say "{r's value's label}:{r's value's age}".
  For failure:
    Say r's reason.
"""
        assert_clean_lint(self, src)
        self.assertEqual(run_output(src), ["Ada:36"])


if __name__ == "__main__":
    unittest.main()
