import unittest

from englishscript import EnglishError, compile_source, prove_source

BUDGET = """EnglishScript 1.41.
Let renovation be $8,000 to $12,000.
Let furniture be $2,000 to $3,000.
Let available budget be $16,000.
Let remaining be available budget - renovation - furniture.
"""

ROOF = """EnglishScript 1.41.
Ask the model "What will the roof cost?" and let estimate (interval of money) be the reply.
"""


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


def output(source, model=None):
    lines = []
    compile_source(source).run(lines.append, model=model)
    return lines


class UncertainRangeTests(unittest.TestCase):
    def test_a_range_can_be_written_with_to(self):
        source = BUDGET + """Say remaining.
In every case, remaining is always more than $0.
In every case, remaining is never negative.
If remaining could be less than $2,000:
  Say "Request firmer quotes.".
"""
        self.assertEqual(statuses(source), ["holds", "holds"])
        self.assertEqual(output(source), ["$1,000 to $6,000", "Request firmer quotes."])

    def test_a_plain_comparison_is_refused(self):
        with self.assertRaisesRegex(EnglishError, "is always"):
            compile_source(BUDGET + 'If remaining is less than $2,000:\n  Say "x".\n')

    def test_the_same_source_is_followed_through_a_percentage(self):
        source = """EnglishScript 1.41.
Let price be $100 to $200.
Let net be price - 10% of price.
In every case, net is always at least $90.
In every case, price - price is always at most $0.
Say net.
"""
        self.assertEqual(statuses(source), ["holds", "holds"])
        self.assertEqual(output(source), ["$90 to $180"])

    def test_multiplying_ranges_proves_only_what_the_ends_settle(self):
        source = """EnglishScript 1.41.
Let width be 2 to 3.
Let height be 4 to 5.
Let area be width * height.
In every case, area is always at least {least}.
"""
        self.assertEqual(statuses(source.format(least=8)), ["holds"])
        self.assertEqual(statuses(source.format(least=9)), ["unknown"])
        self.assertEqual(output("""EnglishScript 1.41.
Let width be 2 to 3.
Let height be 4 to 5.
Say width * height.
Say width / height.
"""), ["8 to 15", "0.4 to 0.75"])

    def test_a_model_can_reply_with_a_range(self):
        seen = []

        def model(question, about, shape, complaint):
            seen.append((shape["type"], complaint))
            return replies.pop(0)

        source = ROOF + "Say estimate.\n"
        replies = ["about 9", "$5 to $2", "$8,000 to $12,000"]
        self.assertEqual(output(source, model), ["$8,000 to $12,000"])
        self.assertEqual([kind for kind, _ in seen], ["interval of money"] * 3)
        self.assertIsNone(seen[0][1])
        self.assertIn("a range of amounts", seen[1][1])

    def test_a_check_on_a_model_range_is_relied_on(self):
        source = ROOF + """Let left be $20,000 - estimate.
If estimate is always at most $15,000:
  In every case, left is always at least ${least}.
"""
        self.assertEqual(statuses(source.format(least="5,000")), ["holds"])
        self.assertEqual(statuses(source.format(least="6,000")), ["unknown"])
        self.assertEqual(statuses(ROOF + "In every case, estimate is always at least $0.\n"), ["unknown"])

    def test_ruling_out_a_possibility_is_relied_on(self):
        source = ROOF + """If estimate could be more than $15,000:
  Say "Too much.".
Otherwise:
  In every case, estimate is always at most $15,000.
"""
        self.assertEqual(statuses(source), ["holds"])


if __name__ == "__main__":
    unittest.main()
