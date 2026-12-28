import contextlib
import io
import os
import tempfile
import unittest

from englishscript import EnglishError, compile_source
from englishscript.__main__ import main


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
    def test_restoring_the_world_gives_the_charges_since_back_once(self):
        source = 'An allowance called Fund has a limit of $50.\n' + TILL + '''Let saved be a snapshot of the world.
Do as a step called "first":
  Within an allowance of $50 from Fund:
    Buy $40.
Restore the world to saved.
Say "{Main's sum} {Fund's remaining allowance}".
Undo the step called "first".
Say "{Main's sum} {Fund's remaining allowance}".
Within an allowance of $50 from Fund:
  Buy $40.
Say "{Fund's remaining allowance}".
'''
        self.assertEqual(ran(source), ["$100 $50", "$100 $50", "$10"])

    def test_restoring_the_world_gives_a_delegated_limit_back(self):
        source = DELEGATED + '''Let saved be a snapshot of the world.
Acting as Helper:
  Buy $40.
Restore the world to saved.
Acting as Helper:
  Buy $40.
Say Main's sum.
'''
        self.assertEqual(ran(source), ["$60"])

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


REWRITABLE = '''A till has a sum (money).
There is a till called Main whose sum is $100.
An allowance called Fund has a limit of $50.
To buy from a till (till) with a total (money):
  This verb may be rewritten.
  This verb works only when the total is at least $0 and the till's sum is at least the total.
  This verb changes only the till's sum.
  This verb produces no external effects.
  This verb never fails.
  By the end, the till's sum is at least $0.
  This verb spends the total.
  Subtract the total from the till's sum.
A revision called same for buy:
  Subtract the total from the till's sum.
'''

CALLS = '''Within an allowance of $50 from Fund:
  Buy from Main with $40.
  If Main's sum is at least $5:
    Buy from Main with $5.
'''

LEFT = 'Say Fund\'s remaining allowance.\nSay Main\'s sum.\n'


class ARewritableVerbIsChargedOncePerCall(unittest.TestCase):
    def test_with_and_without_a_revision_installed(self):
        for install in ("", "Install same.\n"):
            self.assertEqual(ran(REWRITABLE + install + CALLS + LEFT), ["$5", "$55"], install)

    def test_the_run_a_trial_compares_against_is_not_charged(self):
        source = REWRITABLE + "Install same for 99% of calls with seed 1.\n" + CALLS + \
            "Let tried be the trial calls of buy.\nSay tried.\n" + LEFT
        self.assertEqual(ran(source), ["2", "$5", "$55"])

    def test_a_replayed_install_is_not_charged(self):
        source = REWRITABLE + CALLS + '''Install same only when, replaying the last 10 calls:
  No promise is broken.
''' + LEFT
        self.assertEqual(ran(source), ["$5", "$55"])

    def test_replay_and_compare_from_the_command_line_are_not_charged(self):
        source = REWRITABLE + CALLS + '''Install same only when, replaying the last 10 calls:
  No promise is broken.
Within an allowance of $5 from Fund:
  If Main's sum is at least $5:
    Buy from Main with $5.
'''
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "till.english")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(source)
            for flag in ("--check-revisions", "--compare-revisions"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    self.assertEqual(main([path, flag]), 0, out.getvalue())

    def test_a_revision_cannot_declare_another_charge(self):
        source = REWRITABLE.replace("A revision called same for buy:\n",
                                    "A revision called same for buy:\n  This verb spends $1.\n")
        with self.assertRaisesRegex(EnglishError, "A revision keeps the charge"):
            compile_source(source)


class ActionsTriedInEveryRealityAreNotCharged(unittest.TestCase):
    def test_the_allowance_is_whole_afterwards(self):
        source = '''Use structured English.
A till has a sum (money).
There is a till called Main whose sum is $100.
To buy from a till (till) with a total (money):
  This verb spends the total.
  Subtract the total from the till's sum.
Let before be a snapshot of the world.
Let days be these realities:
  "Today" uses before.
Within an allowance of $50:
  Let choices be the actions appropriate in every reality in days:
    "Buy":
      Buy from Main with $40.
    Safe when Main's sum is at least $0.
  If no single action fits every reality:
    Say "none".
  For each choice in choices:
    Say choice.
  Buy from Main with $50.
Say Main's sum.
'''
        self.assertEqual(ran(source), ["Buy", "$50"])


if __name__ == "__main__":
    unittest.main()
