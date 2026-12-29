import itertools
import unittest

from englishscript import EnglishError, run_source

PLAN = '''Let ordinary limit be ${ordinary}.
Let emergency limit be ${emergency}.
Find a shipment (whole number between 0 and 1) and a credit (whole number between 0 and 1) where:
  ${courier} * shipment + $5 * credit is at most emergency limit.
  When credit is 1:
    ${courier} * shipment + $5 * credit is at most ordinary limit.
Maximize 14 * shipment + 4 * credit.
If none exists:
  Fail because "No affordable plan.".
Say "{{shipment}} {{credit}}".
'''
WHOLE = "whole number between 0 and 10"
RATIONAL = "number between 0 and 10"
FIRM = '''A town has a cap (money).
A firm has a budget (money) and a town (town).
There is a town called Rye whose cap is $6.
There is a firm called Acme whose budget is $9 and whose town is Rye.
'''


def search(rules, size=WHOLE, goal="Maximize size.\n", steps=""):
    lines = "".join(f"  {rule}\n" for rule in rules.splitlines())
    return (f"Find a size ({size}) and a lift (whole number between 0 and 1){steps} where:\n{lines}{goal}"
            'If none exists:\n  Say "none".\nSay "{size} {lift}".\n')


class FindWhenTests(unittest.TestCase):
    def said(self, source):
        out = []
        self.world = run_source(source, out=out.append)
        return out

    def applied(self):
        return [group["applied"] for group in self.world.find_certificates[0]["groups"]]

    def refused(self, source, part, line):
        with self.assertRaises(EnglishError) as caught:
            run_source(source, out=lambda _: None)
        self.assertIn(part, caught.exception.message)
        self.assertEqual(caught.exception.line.text.strip(), line)
        return caught.exception

    def test_the_courtesy_credit(self):
        for ordinary, emergency, courier, answer in ((7, 12, 8, "1 0"), (13, 13, 8, "1 1"), (7, 12, 12, "1 0")):
            with self.subTest(answer=answer, courier=courier):
                self.assertEqual(self.said(PLAN.format(ordinary=ordinary, emergency=emergency, courier=courier)), [answer])
                self.assertEqual(self.applied(), [answer == "1 1"])

    def test_meeting_the_limit_does_not_make_the_guard_true(self):
        self.assertEqual(self.said(search("When lift is 1:\n  size is at most 4.\nsize is at most 3.",
                                          goal="Maximize size - lift.\n")), ["3 0"])

    def test_the_same_answers_as_trying_every_plan(self):
        compare = {"is at most": int.__le__, "is at least": int.__ge__, "is": int.__eq__, "is not": int.__ne__,
                   "is less than": int.__lt__, "is more than": int.__gt__}
        for (guard, guards), at, (inner, holds) in itertools.product(compare.items(), (0, 1, 3), compare.items()):
            rules = f"size + 2 * lift is at least 1.\nWhen size is 3:\n  lift is 1.\nWhen size - lift {guard} {at}:\n" \
                    f"  2 * size + lift {inner} 5.\n  size is at most 2."
            good = [(size, lift) for size in range(4) for lift in range(2)
                    if size + 2 * lift >= 1 and (size != 3 or lift == 1)
                    and (not guards(size - lift, at) or holds(2 * size + lift, 5) and size <= 2)]
            with self.subTest(guard=guard, at=at, inner=inner):
                out = self.said(search(rules, "whole number between 0 and 3", "Maximize 2 * size - 3 * lift.\n"))
                if not good:
                    self.assertEqual(out[0], "none")
                    continue
                size, lift = map(int, out[0].split())
                self.assertIn((size, lift), good)
                self.assertEqual(2 * size - 3 * lift, max(2 * a - 3 * b for a, b in good))

    def test_a_continuous_range(self):
        rules = "When lift is 1:\n  size is at most 5 / 2."
        self.assertEqual(self.said(search(rules, RATIONAL, "Maximize size + 3 * lift.\n")), ["10 0"])
        self.assertEqual(self.said(search(rules, RATIONAL, "Maximize size + 30 * lift.\n")), ["2.5 1"])
        self.refused(search("When size is at least 5:\n  lift is 0.", RATIONAL), "continuous range", "lift is 0.")

    def test_a_guard_that_is_already_known(self):
        rules = "When open is yes:\n  size is at most 4."
        self.assertEqual(self.said("Let open be yes.\n" + search(rules))[0][:2], "4 ")
        self.assertEqual(self.said("Let open be no.\n" + search(rules))[0][:3], "10 ")

    def test_groups_with_loops_and_priorities(self):
        self.assertEqual(self.said("Let caps be a list of 2, 3 and 9.\n" + search(
            "When lift is 1:\n  For each cap in caps:\n    size is at most cap.\n"
            "For each cap in caps:\n  When lift is 0:\n    size is at most cap + 1.")), ["3 0"])
        self.assertEqual(self.said(search(
            "Priority room (must hold):\n  When lift is 0:\n    size is at most 4.\n"
            "Priority cost (weighted):\n  Minimize lift (weight 1).\nPriority size (weighted):\n  Maximize size (weight 1).",
            goal="")), ["4 0"])

    def test_no_plan_and_too_few_steps_are_told_apart(self):
        self.assertEqual(self.said(search("When lift is 1:\n  size is more than 10.\nlift is 1."))[0], "none")
        big = "whole number between 0 and 400"
        source = (f"Find an x ({big}), a y ({big}) and a z ({big}) within 50 steps where:\n"
                  "  When x is 200:\n    y is 3.\n  7 * x + 11 * y + 13 * z is 3001.\n  When y is at least 5:\n    z is not 7.\n"
                  "Maximize y - x + z.\nIf none exists:\n  Say \"none\".\nSay \"{x} {y} {z}\".\n")
        self.refused(source, "reached its limit of 50 steps", source.splitlines()[0])

    def test_refusals_even_where_the_guard_is_never_true(self):
        for guard in ("lift is 1", "1 is 2"):
            self.refused(search(f"When {guard}:\n  size * lift is at most 3."), "multiplying two unknown", "size * lift is at most 3.")
            self.refused(search(f"When {guard}:\n  $2 * size is at most 3."), "can't compare money", "$2 * size is at most 3.")
        self.refused(search("When size * lift is 1:\n  size is at most 3."), "multiplying two unknown", "When size * lift is 1:")
        self.refused(search("When lift is 1:\n  size and lift are all different."), "are all different", "When lift is 1:")
        self.refused(search("When lift is 1:\n  Say \"a\"."), "Only pure", 'Say "a".')
        self.refused(search("When lift is 1:\nsize is at most 3."), "nothing is indented", "When lift is 1:")

    def test_a_guard_that_reads_the_clock(self):
        with self.assertRaises(EnglishError) as caught:
            run_source("To work out the dated score (number) of a count (number):\n  Let d be today.\n  If d is today:\n"
                       "    The answer is count + 1.\n  The answer is count.\n"
                       + search("When the dated score of lift is 1:\n  size is at most 3."), out=lambda _: None)
        self.assertIn("Only pure System 0 rules", caught.exception.message)

    def test_wish_and_find_read_the_same_limits(self):
        for limit, answer in (("Acme's budget", "$9"), ("Acme's town's cap", "$6"), ("Acme's budget / 2", "$4.50"),
                              ("the smaller of Acme's budget and $4", "$4")):
            with self.subTest(limit):
                self.assertEqual(self.said(
                    FIRM + "Let price be $20.\nWish for changes:\n  Propose fair price for price with weight 1.\n"
                    f"  Require fair price is at most {limit}.\nSay fair price.\n"), [answer])
                self.assertEqual(self.said(
                    FIRM + f"Find a load (money between $0 and $20) where:\n  load is at most {limit}.\n"
                    "Maximize load.\nIf none exists:\n  Say \"none\".\nSay load.\n"), [answer])


if __name__ == "__main__":
    unittest.main()
