import unittest

from englishscript import EnglishError, compile_source, prove_source

HEADER = "EnglishScript 1.41.\n"
SCORE = """To score with a level (number):
  This verb works only when the level is at least 0 and the level is at most 10.
  Let chance be the sigmoid of the level.
"""


def run(source):
    output = []
    compile_source(HEADER + source).run(output.append)
    return output


def statuses(source):
    return [result.status for result in prove_source(HEADER + source)[0]]


class RealRangeTests(unittest.TestCase):
    def test_a_function_keeps_to_its_range_for_every_value(self):
        self.assertEqual(statuses("""To measure with a level (number):
  In every case, the sigmoid of the level is more than 0.
  In every case, the sigmoid of the level is less than 1.
  In every case, the exponential of the level is more than 0.
  In every case, the sine of the level is at least -1.
  In every case, the cosine of the level is at most 1.
"""), ["holds"] * 5)

    def test_the_ranges_hold_where_the_machine_would_round_onto_the_end(self):
        for claim in ("the sigmoid of 100 is less than 1", "the sigmoid of -1000 is more than 0",
                      "the exponential of -1000 is more than 0"):
            with self.subTest(claim):
                self.assertEqual(run(f"If {claim}:\n  Say \"yes\".\n"), ["yes"])

    def test_a_limited_input_limits_what_a_rising_function_gives(self):
        self.assertEqual(statuses(SCORE + """  In every case, chance is at least 0.49.
  In every case, chance is at most 0.99.
  In every case, 1 - chance is at most 0.51.
"""), ["holds", "unknown", "holds"])

    def test_the_square_root_of_a_limited_number_is_limited_exactly(self):
        self.assertEqual(statuses("""To measure with a side (number):
  This verb works only when the side is at least 0 and the side is at most 100.
  Let edge be the square root of the side.
  In every case, edge is at least 0.
  In every case, edge is at most 10.
  In every case, edge is less than 10.
"""), ["holds", "holds", "unknown"])

    def test_a_false_promise_about_an_approximate_value_is_never_proved(self):
        for promise in ("the sigmoid of the level is less than 0.9", "the sine of the level is less than 1",
                        "the exponential of the level is at most 100", "the tangent of the level is at most 1"):
            with self.subTest(promise):
                self.assertNotIn("holds", statuses(
                    f"To measure with a level (number):\n  In every case, {promise}.\n"))


class PerfectSquareTests(unittest.TestCase):
    def test_the_root_of_a_perfect_square_is_an_exact_number(self):
        self.assertEqual(run("""Let side (number) be the square root of 9.
Let half (number) be the square root of (1/4).
Say side.
Say half.
If side = 3:
  Say "exact".
In every case, side is 3.
"""), ["3", "0.5", "exact"])

    def test_another_root_is_approximate(self):
        with self.assertRaisesRegex(EnglishError, "cannot become an exact number without rounding"):
            compile_source(HEADER + "Let side (number) be the square root of 2.\n")


class ApproximateAmountTests(unittest.TestCase):
    def test_an_amount_is_rounded_back_to_exact_money(self):
        self.assertEqual(run("""Let level be 2.
Let price (money) be ($10 * the sigmoid of level) rounded to the nearest $0.01.
Say price.
Say ($10 * the sigmoid of level + $5) rounded up to the nearest $1.
Say (50% / the exponential of level) rounded to the nearest 0.1%.
"""), ["$8.81", "$14", "6.8%"])

    def test_an_unrounded_amount_is_refused_with_the_rounding_to_write(self):
        for sentence in ("Let price (money) be $10 * the sigmoid of level.", "Let price be $10 * the sigmoid of level.",
                         "Say $10 * the sigmoid of level.", "Let price be ($10 * the sigmoid of level)."):
            with self.subTest(sentence), self.assertRaises(EnglishError) as caught:
                compile_source(HEADER + f"Let level be 2.\n{sentence}\n")
            self.assertIn("cannot become exact money without rounding", caught.exception.message)
            self.assertIn("($10 * the sigmoid of level) rounded to the nearest $0.01", caught.exception.hint)

    def test_the_step_is_the_same_sort_as_the_amount(self):
        with self.assertRaisesRegex(EnglishError, "needs a step that is money"):
            compile_source(HEADER + "Say ($10 * the sigmoid of 2) rounded to the nearest 1.\n")

    def test_a_rounded_amount_keeps_the_range(self):
        self.assertEqual(statuses("""To charge for a level (number):
  Let chance be the sigmoid of the level.
  Let fee be ($50 * chance) rounded up to the nearest $0.05.
  In every case, fee is at least $0.
  In every case, fee is at most $50.
  In every case, fee is less than $50.
"""), ["holds", "holds", "unknown"])
        self.assertEqual(run("""Let fee be ($50 * the sigmoid of 100) rounded up to the nearest $0.05.
Say fee.
"""), ["$50"])


if __name__ == "__main__":
    unittest.main()
