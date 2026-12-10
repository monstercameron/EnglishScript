import unittest

from englishscript import lint
from tests.features._helpers import (
    assert_clean_lint,
    assert_no_banned_words,
    assert_refused,
    run_output,
)


class ConditionsBranchingAndPatternMatchingTests(unittest.TestCase):
    def test_if_otherwise_if_otherwise_and_guard_narrowing(self):
        src = """
To classify a score (number):
  If the score is at least 90:
    Say "A".
  Otherwise if the score is at least 80:
    Say "B".
  Otherwise if the score is at least 70:
    Say "C".
  Otherwise:
    Say "F".

Classify 95.
Classify 85.
Classify 75.
Classify 50.

To double maybe an x (number, if any):
  If the x is nothing:
    Say "empty".
    Stop.
  Say the x * 2.

Double maybe nothing.
Double maybe 12.
"""
        self.assertEqual(run_output(src), ["A", "B", "C", "F", "empty", "24"])

    def test_boolean_mixing_and_not_and_whether_refusals(self):
        for bad in (
            'If 1 is 1 and 2 is 2 or 3 is 3:\n  Say "no".\n',
            'If 1 is 1 or 2 is 2 and 3 is 3:\n  Say "no".\n',
            'If not 1 is 2 and 2 is 2:\n  Say "no".\n',
            'If not 1 is 2 or 2 is 2:\n  Say "no".\n',
            "Let ok be whether 1 is 1 and 2 is 2.\n",
            "Let ok be whether 1 is 1 or 2 is 2.\n",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

        good = """
If (1 is 1 and 2 is 3) or 3 is 3:
  Say "bracket-or".
If 1 is 1 and not 2 is 3:
  Say "trailing-not".
If (not 1 is 2) and 2 is 2:
  Say "bracket-not".
If not (1 is 2 and 2 is 2):
  Say "negated-group".
Let w be whether (1 is 1 and 2 is 2).
Say w.
"""
        self.assertEqual(
            run_output(good),
            ["bracket-or", "trailing-not", "bracket-not", "negated-group", "yes"],
        )

    def test_short_circuit_prevents_div_zero_and_nothing_and_payload_errors(self):
        src = """
A horse has a speed (number).
A rider has a mount (horse, if any).
There is a rider called Tom.
A state is one of:
  idle.
  ready with a count (number).
Let st (state) be idle.

Let x be 0.
If x is not 0 and (10 / x) is 2:
  Say "bad1".
Otherwise:
  Say "sc-and-div0".

If x is 0 or (10 / x) is 2:
  Say "sc-or-div0".

If Tom has a mount and Tom's mount's speed is more than 10:
  Say "bad2".
Otherwise:
  Say "sc-and-nothing".

If Tom has no mount or Tom's mount's speed is more than 10:
  Say "sc-or-nothing".

If st is ready and st's count is 5:
  Say "bad3".
Otherwise:
  Say "sc-and-union".

If st is not ready or st's count is 5:
  Say "sc-or-union".
"""
        self.assertEqual(
            run_output(src),
            [
                "sc-and-div0",
                "sc-or-div0",
                "sc-and-nothing",
                "sc-or-nothing",
                "sc-and-union",
                "sc-or-union",
            ],
        )

    def test_all_comparison_operators_and_symbols(self):
        src = """
If 5 is 5 and 5 are 5 and 5 is not 6 and 5 = 5:
  Say "eq".
If 3 < 5 and 5 > 3 and 5 <= 5 and 5 >= 5:
  Say "sym".
If 3 is less than 5 and 5 is more than 3 and 5 is greater than 3:
  Say "words".
If 5 is at least 5 and 5 is at most 5:
  Say "bounds".
If $10 < $20 and €5 is at least €5 and 10% is less than 20%:
  Say "money-pct".
Let d1 be the date "2026-01-01".
Let d2 be the date "2026-12-31".
If d1 comes before d2 and d2 comes after d1 and d1 is not d2:
  Say "dates".
"""
        self.assertEqual(run_output(src), ["eq", "sym", "words", "bounds", "money-pct", "dates"])

    def test_between_inclusive_and_reversed_bounds(self):
        src = """
If 2 is between 2 and 5 and 5 is between 2 and 5 and 3 is between 2 and 5:
  Say "inclusive".
If 1 is not between 2 and 5 and 6 is not between 2 and 5:
  Say "outside".
If 3 is between 5 and 2:
  Say "bad-reversed".
Otherwise:
  Say "reversed-false".
If 3 is not between 5 and 2:
  Say "reversed-not-true".
If $15 is between $10 and $20 and 50% is between 0% and 100%:
  Say "money-pct-between".
Let d be the date "2026-04-01".
If d is between the date "2026-03-01" and the date "2026-05-01":
  Say "date-between".
If 4 is between 1 and 5 and 9 is 9:
  Say "chained-between".
"""
        self.assertEqual(
            run_output(src),
            [
                "inclusive",
                "outside",
                "reversed-false",
                "reversed-not-true",
                "money-pct-between",
                "date-between",
                "chained-between",
            ],
        )

    def test_divisible_by_and_zero_error(self):
        src = """
If 12 is divisible by 4 and 12 is not divisible by 5:
  Say "basic".
If 0 is divisible by 7 and -12 is divisible by 4 and 12 is divisible by -4:
  Say "zero-and-neg".
Try:
  If 12 is divisible by 0:
    Say "never".
If that fails because of a division by zero:
  Say "div0".
"""
        self.assertEqual(run_output(src), ["basic", "zero-and-neg", "div0"])

        assert_refused(self, 'If $12 is divisible by $4:\n  Say "no".\n')

    def test_is_one_of_and_has_a_has_no(self):
        src = """
A rank is one of bronze, silver or gold.
A horse has a speed (number).
A knight has a mount (horse, if any).
There is a horse called Star whose speed is 30.
There is a knight called Gawain whose mount is Star.
There is a knight called Robin.

If "Oak" is one of "Oak", "Misty" or "Brock":
  Say "text-in".
If "oak" is not one of "Oak", "Misty" or "Brock":
  Say "text-case".
Let r (rank) be silver.
If r is one of bronze or silver and r is not one of bronze or gold:
  Say "choice-in".
Let maybe label (text, if any) be nothing.
If maybe label is one of "a" or "b":
  Say "bad-nothing".
If maybe label is not one of "a" or "b":
  Say "nothing-not-one-of".
If Gawain has a mount and Robin has no mount:
  Say "has-check".
"""
        self.assertEqual(
            run_output(src),
            ["text-in", "text-case", "choice-in", "nothing-not-one-of", "has-check"],
        )

    def test_text_comparisons_and_negations(self):
        src = """
If "Smaug" contains "aug" and "Smaug" does not contain "AUG":
  Say "contains".
If "Smaug" starts with "Sm" and "Smaug" does not start with "sm":
  Say "starts".
If "Smaug" ends with "ug" and "Smaug" does not end with "UG":
  Say "ends".
If not "Smaug" contains "xyz":
  Say "not-contains".
If "apple" comes before "Banana" and "zebra" comes after "Mango":
  Say "alpha".
"""
        self.assertEqual(
            run_output(src),
            ["contains", "starts", "ends", "not-contains", "alpha"],
        )

    def test_quantified_conditions_over_world_kinds(self):
        src = """
An account has a balance (money) and a code (text).
An account can be frozen.
There is an account called A1 whose balance is $50 and whose code is "X1".
There is a frozen account called A2 whose balance is $0 and whose code is "X2".

If every account's balance is at least $0:
  Say "every-prop".
If no account's balance is less than $0:
  Say "no-prop".
If at least one account is frozen:
  Say "some-adj".
If the balance of every frozen account is $0:
  Say "prop-of-every".
If the balance of no frozen account is more than $0:
  Say "prop-of-no".
If the balance of at least one account is $50:
  Say "prop-of-some".
If there is an account whose code is "X1" and there is no account whose code is "Z9":
  Say "there-is".
"""
        self.assertEqual(
            run_output(src),
            [
                "every-prop",
                "no-prop",
                "some-adj",
                "prop-of-every",
                "prop-of-no",
                "prop-of-some",
                "there-is",
            ],
        )

        assert_refused(
            self,
            """
An account has a balance (money).
If no account's balance is not $0:
  Say "bad".
""",
            "double negation",
        )

    def test_quantified_conditions_lists_sets_and_vacuous_truth(self):
        src = """
A ghost has an age (number).
If every ghost's age is more than 100 and no ghost's age is 5 and there is no ghost:
  Say "empty-kind-vacuous".
If at least one ghost's age is 0:
  Say "bad-ghost".

Let nums be a list of 10, 20, and 30.
If every n in nums is at least 10 and no n in nums is more than 50 and at least one n in nums is 20:
  Say "list-quant".
If for every n in nums, n is at least 5 and n is at most 40:
  Say "for-every-list".
If for no n in nums, n is less than 0 or n is more than 100:
  Say "for-no-list".
If for at least one n in nums, n is more than 15 and n is less than 25:
  Say "for-some-list".

Let tags be a set of "alpha" and "beta".
If for every t in tags, (the length of t) is at least 4:
  Say "for-every-set".

Let empty nums be an empty list of numbers.
Let empty bag be an empty set of numbers.
If every x in empty nums is more than 99 and no x in empty nums is 0 and not (at least one x in empty nums is 0):
  Say "empty-list-vacuous".
If for every x in empty bag, x is 1:
  Say "empty-set-vacuous".
"""
        self.assertEqual(
            run_output(src),
            [
                "empty-kind-vacuous",
                "list-quant",
                "for-every-list",
                "for-no-list",
                "for-some-list",
                "for-every-set",
                "empty-list-vacuous",
                "empty-set-vacuous",
            ],
        )

    def test_inline_conditionals_short_circuit_narrowing_and_refusals(self):
        src = """
A mount has a speed (number).
A rider has a steed (mount, if any).
A person has an age (number).
A paladin is a kind of person.
A paladin has a title (text).
A loadstate is one of:
  idle.
  ready with a count (number).

There is a mount called Comet whose speed is 45.
There is a rider called Wat whose steed is Comet.
There is a rider called Tom.
There is a paladin called Roland whose age is 30 and whose title is "Marshal".

Let d be 0.
Let safe div be 0 if d is 0, otherwise (10 / d).
Let sp1 be Wat's steed's speed if Wat has a steed, otherwise 0.
Let sp2 be Tom's steed's speed if Tom has a steed, otherwise 0.
Let who (person) be Roland.
Let title be who's title if who is a paladin, otherwise "Guest".
Let s1 (loadstate) be ready whose count is 9.
Let s2 (loadstate) be idle.
Let c1 be s1's count if s1 is ready, otherwise 0.
Let c2 be 0 if s2 is not ready, otherwise s2's count.
Let nested be ("a" if d is 0, otherwise "b") if d is at least 0, otherwise "c".
Say "{safe div}|{sp1}|{sp2}|{title}|{c1}|{c2}|{nested}".
"""
        self.assertEqual(run_output(src), ["0|45|0|Marshal|9|0|a"])

        assert_refused(self, "Let x be 1 if 1 is 1, otherwise 2 if 2 is 2, otherwise 3.\n")
        assert_refused(self, 'Let x be 1 if 1 is 1, otherwise "two".\n')

    def test_depending_on_and_choose_choices_and_yes_no(self):
        src = """
A mood is one of sleepy, grumpy or cheerful.

To work out the greeting (text) for a m (mood):
  Choose the answer by the m:
    For sleepy or grumpy, use "Good morning".
    For cheerful, use "Hello!".

To work out the switch label (text) for a flag (yes or no):
  Depending on the flag:
    For yes:
      The answer is "ON".
    For no:
      The answer is "OFF".

Say "{the greeting for sleepy}|{the greeting for cheerful}".
Say "{the switch label for yes}|{the switch label for no}".
"""
        self.assertEqual(run_output(src), ["Good morning|Hello!", "ON|OFF"])

        assert_refused(
            self,
            """
A mood is one of sleepy, grumpy or cheerful.
To work out the greeting (text) for a m (mood):
  Choose the answer by the m:
    For sleepy, use "Hi".
""",
        )
        assert_refused(
            self,
            """
To work out the label (text) for a flag (yes or no):
  Choose the answer by the flag:
    For yes, use "ON".
""",
        )

    def test_depending_on_and_choose_payload_unions_and_guards(self):
        src = """
A parcel is one of:
  waiting.
  shipped with a code (text) and a weight (number).

To work out the tag (text) for a p (parcel):
  Choose the answer by the p:
    For shipped, when the p's weight is at least 10, use "HEAVY:{the p's code}".
    For shipped, use "STD:{the p's code}".
    For waiting, use "WAIT".

To describe a p (parcel):
  Depending on the p:
    For shipped, when the p's weight is more than 20:
      Say "FREIGHT:{the p's code}".
    For shipped:
      Say "BOX:{the p's code}".
    For waiting:
      Say "HOLD".

Let p1 (parcel) be shipped whose code is "A1" and whose weight is 25.
Let p2 (parcel) be shipped whose code is "A2" and whose weight is 12.
Let p3 (parcel) be shipped whose code is "A3" and whose weight is 3.
Let p4 (parcel) be waiting.
Say "{the tag for p1}|{the tag for p2}|{the tag for p3}|{the tag for p4}".
Describe p1.
Describe p3.
Describe p4.
"""
        self.assertEqual(
            run_output(src),
            ["HEAVY:A1|HEAVY:A2|STD:A3|WAIT", "FREIGHT:A1", "BOX:A3", "HOLD"],
        )

        assert_refused(
            self,
            """
A parcel is one of:
  waiting.
  shipped with a weight (number).
To work out the tag (text) for a p (parcel):
  Choose the answer by the p:
    For shipped, when the p's weight is at least 10, use "heavy".
    For waiting, use "wait".
""",
        )

    def test_depending_on_and_choose_numbers_money_percents_and_dates(self):
        src = """
To work out the tier (text) for a n (number):
  Choose the answer by the n:
    For less than 0, use "neg".
    For 0, use "zero".
    For 1 to 10, use "small".
    Otherwise, use "big".

To work out the price band (text) for a p (money):
  Choose the answer by the p:
    For less than $10, use "cheap".
    For $10 to $50, use "fair".
    Otherwise, use "dear".

To work out the pct band (text) for a r (percent):
  Choose the answer by the r:
    For at most 25%, use "low".
    For at least 75%, use "high".
    Otherwise, use "mid".

To work out the quarter (text) for a day (date):
  Choose the answer by the day:
    For before the date "2026-04-01", use "Q1".
    For the date "2026-04-01" to the date "2026-06-30", use "Q2".
    For after the date "2026-09-30", use "Q4".
    Otherwise, use "Q3".

Let d1 be the date "2026-02-01".
Let d2 be the date "2026-05-01".
Let d3 be the date "2026-08-01".
Let d4 be the date "2026-11-01".
Say "{the tier for -2}|{the tier for 0}|{the tier for 5}|{the tier for 20}".
Say "{the price band for $5}|{the price band for $50}|{the price band for $80}".
Say "{the pct band for 25%}|{the pct band for 50%}|{the pct band for 75%}".
Say "{the quarter for d1}|{the quarter for d2}|{the quarter for d3}|{the quarter for d4}".
"""
        self.assertEqual(
            run_output(src),
            [
                "neg|zero|small|big",
                "cheap|fair|dear",
                "low|mid|high",
                "Q1|Q2|Q3|Q4",
            ],
        )

        extra = """
BRL (written "R$") is a currency.
Let price be R$25.
Depending on price:
  For less than R$10:
    Say "low".
  For R$10 to R$50:
    Say "mid".
  Otherwise:
    Say "high".

Depending on -3:
  For -10 to -1:
    Say "neg-range".
  Otherwise:
    Say "other".

Let flag be no.
Depending on 5:
  For 1 to 10, when flag is yes:
    Say "guarded".
  For 5:
    Say "exact-5".
  Otherwise:
    Say "other".
"""
        self.assertEqual(run_output(extra), ["mid", "neg-range", "exact-5"])

    def test_depending_on_and_choose_text_and_patterns(self):
        src = """
An order code looks like "#" and 3 digits called the figures (number).
A room code looks like "R-" and 2 digits called the num (number).

To parse a line (text):
  Depending on the line:
    For "QUIT":
      Say "bye".
    For an order code, when the order code's figures is more than 500:
      Say "big-order:{the order code's figures}".
    For an order code:
      Say "order:{the order code's figures}".
    For a room code:
      Say "room:{the room code's num}".
    Otherwise:
      Say "other:{the line}".

To work out the kind label (text) for a line (text):
  Choose the answer by the line:
    For an order code or a room code, use "coded".
    Otherwise, use "plain".

Parse "QUIT".
Parse "#750".
Parse "#120".
Parse "R-42".
Parse "hello".
Let k1 be the kind label for "#120".
Let k2 be the kind label for "R-42".
Let k3 be the kind label for "hello".
Say "{k1}|{k2}|{k3}".
"""
        self.assertEqual(
            run_output(src),
            ["bye", "big-order:750", "order:120", "room:42", "other:hello", "coded|coded|plain"],
        )

        assert_refused(
            self,
            """
An order code looks like "#" and 3 digits called the figures (number).
A room code looks like "R-" and 2 digits called the num (number).
Depending on "#123":
  For an order code or a room code:
    Say the order code's figures.
""",
        )

    def test_multiple_subjects_and_anything_and_unbracketed_refusal(self):
        src = """
An outcome is one of win, loss or draw.

To report an o (outcome) against a foe (text):
  Depending on the o and the foe:
    For (win and "Brock") or (win and "Misty"):
      Say "badge".
    For win and anything:
      Say "plain-win".
    For anything and "Champion":
      Say "tough-foe".
    Otherwise:
      Say "other".

Report win against "Misty".
Report win against "Scout".
Report loss against "Champion".
Report draw against "Scout".

To work out the matrix (text) for a left (outcome) with a right (outcome):
  Choose the answer by the left and the right:
    For win and win, use "double-win".
    For anything and win, use "second-win".
    For win and anything, use "first-win".
    Otherwise, use "neither".

Say "{the matrix for win with win}|{the matrix for loss with win}|{the matrix for win with draw}|{the matrix for draw with loss}".
"""
        self.assertEqual(
            run_output(src),
            [
                "badge",
                "plain-win",
                "tough-foe",
                "other",
                "double-win|second-win|first-win|neither",
            ],
        )

        assert_refused(
            self,
            """
An outcome is one of win or loss.
Depending on win and "Brock":
  For win and "Brock" or win and "Misty":
    Say "ambig".
""",
        )

        literal_anything = """
A pick is one of alpha or anything.
Let p (pick) be alpha.
Depending on p:
  For anything:
    Say "matched-anything".
  For alpha:
    Say "matched-alpha".
"""
        self.assertEqual(run_output(literal_anything), ["matched-alpha"])

    def test_unreachable_and_duplicate_cases_refused(self):
        for bad in (
            """
Depending on 5:
  For 1 to 10:
    Say "a".
  For 5:
    Say "unreachable".
""",
            """
Depending on "a":
  For "a":
    Say "first".
  For "a":
    Say "dup".
""",
            """
Depending on "a":
  For anything:
    Say "all".
  For "a":
    Say "unreachable".
""",
            """
An order code looks like "#" and 3 digits.
Depending on "#123":
  For an order code:
    Say "pat".
  For "#123":
    Say "covered".
""",
            """
An order code looks like "#" and 3 digits.
Depending on "#123":
  For an order code:
    Say "first".
  For an order code:
    Say "second".
""",
            """
Depending on 5:
  Otherwise:
    Say "first".
  For 5:
    Say "after-otherwise".
""",
        ):
            with self.subTest(bad=bad.strip()):
                assert_refused(self, bad)

    def test_exhaustiveness_in_workout_and_returning_verbs(self):
        src = """
A mode is one of fast or safe.

To choose speed for a m (mode), giving (number):
  Depending on the m:
    For fast:
      The answer is 100.
    For safe:
      The answer is 40.

To work out the speed label (text) for a m (mode):
  Depending on the m:
    For fast:
      The answer is "rapid".
    For safe:
      The answer is "steady".

Choose speed for fast and let s1 be the result.
Choose speed for safe and let s2 be the result.
Say "{s1}:{the speed label for fast}|{s2}:{the speed label for safe}".
"""
        self.assertEqual(run_output(src), ["100:rapid|40:steady"])

        assert_refused(
            self,
            """
A mode is one of fast or safe.
To choose speed for a m (mode), giving (number):
  Depending on the m:
    For fast:
      The answer is 100.
""",
        )
        assert_refused(
            self,
            """
To work out the tag (text) for a n (number):
  Depending on the n:
    For 1:
      The answer is "one".
""",
        )

    def test_depending_on_evaluates_subject_once(self):
        src = """
Let x be 1.
Depending on x:
  For 1:
    Set x to 2.
    Say "matched-1".
  For 2:
    Say "should-not-run".
Say "final:{x}".
"""
        self.assertEqual(run_output(src), ["matched-1", "final:2"])

    def test_clean_lint_and_non_exhaustive_warning_is_clean(self):
        clean = """
A mode is one of fast or safe.
Let m (mode) be fast.
Depending on m:
  For fast:
    Say "fast".
  For safe:
    Say "safe".
"""
        assert_clean_lint(self, clean)

        non_exhaustive = """
A mode is one of fast or safe.
Let m (mode) be fast.
Depending on m:
  For fast:
    Say "fast".
"""
        problems = lint(non_exhaustive)
        warnings = [p for p in problems if p.kind == "warning"]
        self.assertTrue(warnings, f"Expected warning for missing choice, got {problems}")
        for p in problems:
            for part in (p.message, p.hint or "", p.rule or ""):
                assert_no_banned_words(self, part, "lint warning")


if __name__ == "__main__":
    unittest.main()
