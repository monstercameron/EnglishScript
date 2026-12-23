import unittest

from englishscript import EnglishError, compile_source, lint

PLAN = """EnglishScript 1.41.
A standard plan has a storage limit (number), a support level (text) and a monthly price (USD).
A standard plan starts with a storage limit of 10, a support level of "email", and a monthly price of $0.
A standard plan can be paused.
A standard plan is roomy when its storage limit is at least 500.
A standard plan's storage limit is provably never less than 1.
The yearly price of a standard plan is 12 * its monthly price.
"""
PREMIUM = """A premium plan behaves like a standard plan, except that:
  it starts with a storage limit of 1,000,
    a support level of "phone",
    and a monthly price of $20.
There is a premium plan called Gold.
"""


class KindAnalogyTests(unittest.TestCase):
    def said(self, source):
        output = []
        compile_source(source).run(output.append)
        return output

    def refused(self, source, message):
        with self.assertRaisesRegex(EnglishError, message) as caught:
            self.said(source)
        return caught.exception

    def test_the_rest_of_the_description_carries_over(self):
        source = PLAN + PREMIUM + """There is a standard plan called Basic.
Now Gold is paused.
Say Gold's support level.
Say Gold's yearly price.
Say whether Gold is roomy.
Say whether Basic is roomy.
Say whether Gold is paused.
Say whether Basic is paused.
"""
        self.assertEqual(self.said(source), ["phone", "$240", "yes", "no", "yes", "no"])

    def test_each_part_can_be_replaced_and_added_to(self):
        source = PLAN + """An annual plan behaves like a standard plan, except that:
  it also has a renewal month (number).
  it starts with a renewal month of 6 and a monthly price of $5.
  it is roomy when its storage limit is at least 5.
  its yearly price is 10 * its monthly price.
  its monthly price is never more than $9.
An annual club plan behaves like an annual plan.
There is an annual club plan called Club.
Say Club's yearly price.
Say Club's renewal month.
Say whether Club is roomy.
Try:
  Set Club's monthly price to $10.
If that fails:
  Say the problem.
"""
        self.assertEqual(self.said(source), [
            "$50", "6", "yes", 'That would break a rule: "An annual club plan\'s monthly price is never more than $9."',
        ])

    def test_a_carried_guarantee_is_proved_again(self):
        kept = compile_source(PLAN + PREMIUM).compiler.proved_rules
        self.assertIn("A premium plan's storage limit is provably never less than 1.", kept)
        self.refused(PLAN + PREMIUM.replace("limit of 1,000", "limit of 0"),
                     "This can break \"A premium plan's storage limit is provably never less than 1\"")

    def test_the_new_kind_is_not_the_old_kind(self):
        self.refused(PLAN + PREMIUM + "To renew a standard plan:\n  Say \"renewed\".\nRenew Gold.\n", "standard plan")

    def test_carried_sentences_bring_no_lint_warnings(self):
        source = PLAN + PREMIUM + "Say Gold's storage limit.\n"
        plain = PLAN + "There is a standard plan called Gold.\nSay Gold's storage limit.\n"
        self.assertEqual(sorted(p.message.replace("premium", "standard") for p in lint(source)),
                         sorted(p.message for p in lint(plain)))

    def test_mistakes_are_explained(self):
        start = PLAN + "A premium plan behaves like a standard plan"
        self.refused(PLAN + "A premium plan behaves like a stand plan.\n", "I don't know what a stand plan is like")
        self.refused(start + ".\nA standard plan can be hidden.\n", "described further on line 9")
        error = self.refused(start + ", except that:\n  its weekly price is $1.\n", 'no worked-out "weekly price"')
        self.assertEqual(error.line.number, 9)
        self.refused(start + ", except that:\n  it shines.\n", "what this exception changes")


if __name__ == "__main__":
    unittest.main()
