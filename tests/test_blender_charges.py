import unittest

from englishscript import EnglishError, compile_source


TILL = '''A till has a sum (money).
There is a till called Main whose sum is $100.
To buy a total (money):
  This verb spends the total.
  Subtract the total from Main's sum.
'''

DELEGATED = '''A person has a title (text).
There is a person called Alice whose title is "Lead".
There is a person called Helper whose title is "Bot".
''' + TILL + '''Alice may buy a total.
Authorize Helper on behalf of Alice to buy up to $50 until tomorrow.
'''


def ran(source, **kwargs):
    out = []
    compile_source(source).run(out=out.append, **kwargs)
    return out


class SimulationsLeaveTheRealAllowanceAlone(unittest.TestCase):
    def test_suppose_imagine_and_look_ahead_charges_are_not_real(self):
        blocks = (
            "  Suppose:\n    Buy $40.\n",
            "  Imagine rest (money):\n    Buy $40.\n    The answer is Main's sum.\n",
            '''  Look 1 step ahead, giving the first action (text, if any) and the outcome (money, if any):
    Option "buy":
      Buy $40.
    Option "wait" does nothing.
    Score by Main's sum.
    Search at most 10 states.
''',
        )
        for block in blocks:
            source = TILL + "Within an allowance of $50:\n" + block + "  Buy $50.\nSay Main's sum.\n"
            self.assertEqual(ran(source), ["$50"], block)

    def test_a_simulation_is_still_limited_by_what_remains(self):
        source = TILL + '''Within an allowance of $50:
  Buy $40.
  Imagine rest (money):
    Buy $20.
    The answer is Main's sum.
'''
        with self.assertRaisesRegex(EnglishError, r"only \$10\.00 remains"):
            ran(source)

    def test_the_possibility_carried_out_is_charged_and_no_other(self):
        source = "EnglishScript 1.12.\n" + TILL + '''An allowance called Fund has a limit of $50.
Within an allowance of $50 from Fund:
  Consider these possibilities:
    Possibility "Big":
      Buy $40.
    Possibility "Small":
      Buy $10.
  Carry out the possibility with the smallest Main's sum.
Say Main's sum.
Say Fund's remaining allowance.
'''
        self.assertEqual(ran(source), ["$60", "$10"])


class ChargesFollowTheWorkTheyPaidFor(unittest.TestCase):
    def test_a_failed_try_gives_the_charge_back(self):
        source = TILL + '''Within an allowance of $50:
  Try:
    Buy $40.
    Fail because "x".
  If that fails:
    Say the problem.
  Buy $50.
Say Main's sum.
'''
        self.assertEqual(ran(source), ["x", "$50"])

    def test_undo_gives_the_charge_back_once_even_after_a_failed_undo(self):
        source = TILL + '''Within an allowance of $50:
  Do as a step called "s":
    Buy $40.
  Try:
    Undo the step called "s".
    Fail because "no".
  If that fails:
    Say the problem.
  Undo the step called "s".
  Buy $50.
  Buy $1.
'''
        with self.assertRaisesRegex(EnglishError, r"only \$0\.00 remains"):
            ran(source)

    def test_work_that_cannot_be_undone_keeps_its_charge(self):
        source = DELEGATED + '''To order a total (money):
  This verb spends the total.
  Ask the model "order" and let note (text) be the reply.
  Subtract the total from Main's sum.
Alice may order a total.
Authorize Helper on behalf of Alice to order up to $50 until tomorrow.
Try:
  Acting as Helper:
    Order $40.
  Fail because "no".
If that fails:
  Say the problem.
Acting as Helper:
  Order $40.
'''
        with self.assertRaisesRegex(EnglishError, r"only \$10 remaining"):
            ran(source, model=lambda *_: "ok")


if __name__ == "__main__":
    unittest.main()
