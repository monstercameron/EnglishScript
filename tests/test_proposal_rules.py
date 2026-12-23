import unittest

from englishscript import EnglishError, compile_source, prove_source

REVISE = """EnglishScript 1.41.
Let draft be "ACME order 42 ships tomorrow".
Revise draft using "clarity" up to 3 rounds and let polished (text) be the result where polished contains "42" and the length of polished is at most 40.
"""
PLAN = """EnglishScript 1.41.
A delivery plan is a record with a load (number).
A truck has a load (number).
There is a truck called Volvo whose load is 0.
A clerk has a desk (text).
A dispatcher is a kind of clerk.
There is a clerk called Kim whose desk is "A".
There is a dispatcher called Lin whose desk is "B".
To load a truck (truck) with an amount (number):
  Set the truck's load to the amount.
Only a dispatcher may load.
Plan "Plan this delivery." and let schedule (delivery plan) be the result where schedule's load is at most 10.
In every case, schedule's load is at most 10.
"""


def run(source, *replies):
    output, asked, left = [], [], iter(replies)

    def model(question, *_):
        asked.append(question)
        return next(left)

    compile_source(source).run(out=output.append, model=model, testing=True)
    return output, asked


def statuses(source):
    return [result.status for result in prove_source(source)[0]]


class RevisionRuleTests(unittest.TestCase):
    def test_a_revision_keeps_a_condition_about_the_result(self):
        output, asked = run(REVISE + "Say polished.\n", "Name the day.", "ACME order 42 ships Friday", "Shorten it.",
                            "The order ships on Friday")
        self.assertEqual(output, ["ACME order 42 ships Friday"])
        self.assertIn('Keep this true: polished contains "42" and the length of polished is at most 40.', asked[1])

    def test_the_condition_can_be_relied_on_afterwards(self):
        self.assertEqual(statuses(REVISE + 'In every case, polished contains "42".\n'), ["holds"])
        self.assertNotEqual(statuses(REVISE + 'In every case, polished contains "ACME".\n'), ["holds"])

    def test_a_draft_that_breaks_the_condition_is_refused_before_asking(self):
        with self.assertRaisesRegex(EnglishError, "original draft does not meet the condition"):
            run(REVISE.replace("order 42", "order 43"))

    def test_a_score_chooses_among_the_drafts_that_keep_the_condition(self):
        source = REVISE.replace("at most 40.", "at most 40, scored by 0 - the length of polished.")
        output, _ = run(source + "Say polished.\n", "a", "Order 42 ships", "b", "42 ships", "c", "Ships")
        self.assertEqual(output, ["42 ships"])


class ProposalTests(unittest.TestCase):
    def test_the_number_of_proposals_is_known(self):
        for word in ("Propose", "Imagine"):
            with self.subTest(word):
                source = f'EnglishScript 1.41.\n{word} 3 "Names?" and let drafts (list of text) be the result.\n'
                self.assertEqual(statuses(source + "In every case, the number of items in drafts is 3.\n"), ["holds"])
                self.assertEqual(statuses(source + "In every case, the number of items in drafts is 2.\n"), ["fails"])

    def test_a_plan_changes_nothing_until_someone_who_may_carries_it_out(self):
        reply = '{"load": 8}'
        self.assertEqual(run(PLAN + "Say Volvo's load.\n", reply)[0], ["0"])
        carry = "Acting as {}:\n  Load Volvo with schedule's load.\nSay Volvo's load.\n"
        self.assertEqual(run(PLAN + carry.format("Lin"), reply)[0], ["8"])
        with self.assertRaises(EnglishError) as refused:
            run(PLAN + carry.format("Kim"), reply)
        self.assertIn("load", refused.exception.message)

    def test_a_plan_outside_its_limit_is_asked_for_again(self):
        self.assertEqual(run(PLAN + "Say schedule's load.\n", '{"load": 15}', '{"load": 9}')[0], ["9"])


if __name__ == "__main__":
    unittest.main()
