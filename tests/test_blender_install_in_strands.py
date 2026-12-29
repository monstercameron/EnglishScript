"""A strand that installs or restores a revision uses it from the next sentence on.

Every other strand keeps the revision it first used, as section 18.9 says.
"""
import unittest

from englishscript import compile_source

STRAND = "Let spare be 0.\nMeanwhile:\n  Add 1 to spare.\n"
RACE = "Let spare be 0.\nWhichever succeeds first:\n  Set spare to 1.\n  Set spare to 2.\n"
WAIT = "Wait for 1 second.\n"
RATE = """To rate a price (number), giving (number):
  This verb may be rewritten.
  This verb works only when the price is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 2 * the price.
  By the end, the answer is at most 3 * the price.
  The answer is 2 * the price.
A revision called late for rate:
  The answer is 3 * the price.
"""


def rated(name, indent=""):
    return f"{indent}Rate 12 and let {name} be the result.\n{indent}Say {name}.\n"


def said(source):
    out = []
    compile_source(source).run(out=lambda text="": out.append(str(text)), simulated=True)
    return out


class InstallInStrands(unittest.TestCase):
    def says(self, body, expected, before=("", STRAND, RACE, WAIT)):
        for start in before:
            with self.subTest(before=start):
                self.assertEqual(said(start + body), expected)

    def test_a_used_verb_takes_the_revision_installed_and_the_one_restored(self):
        self.says(RATE + rated("early") + "Install late.\n" + rated("later")
                  + "Restore rate to the original.\n" + rated("again"), ["24", "36", "24"])

    def test_a_wait_before_or_after_the_install_changes_nothing(self):
        self.says(RATE + rated("early") + WAIT + "Install late.\n" + rated("later") + WAIT + rated("again")
                  + "Restore rate to the original.\n" + WAIT + rated("last"), ["24", "36", "36", "24"])

    def test_another_strand_keeps_what_it_used_and_a_new_one_takes_what_is_installed(self):
        self.assertEqual(said(RATE + "Meanwhile:\n" + rated("first", "  ") + "  Wait for 2 seconds.\n" + rated("second", "  ")
                              + "Wait for 1 second.\n" + rated("mine") + "Install late.\n" + rated("changed")
                              + "Meanwhile:\n" + rated("newcomer", "  ") + "Wait for 3 seconds.\n" + rated("mine still")),
                         ["24", "24", "36", "36", "24", "36"])

    def test_a_race_and_strands_side_by_side_take_the_installed_revision(self):
        work = ("Let best be 0.\nTo try a price (number) within a pause (time):\n  This verb works only when the price is at least 0.\n  Wait for the pause.\n"
                "  Rate the price and let found be the result.\n  Set best to found.\n")
        race = "Whichever succeeds first:\n  Try 12 within 1 second.\n  Try 1 within 2 seconds.\nSay best.\n"
        work, race = work.replace("To try", "To weigh"), race.replace("Try", "Weigh")
        self.assertEqual(said(RATE + work + race + "Install late.\n" + race + "Restore rate to the original.\n" + race),
                         ["24", "36", "24"])

    def test_try_and_suppose_after_an_install(self):
        self.says(RATE + rated("early") + "Install late.\nTry:\n" + rated("tried", "  ")
                  + '  Fail because "no".\nIf that fails:\n' + rated("caught", "  ")
                  + "Suppose:\n" + rated("supposed", "  ") + rated("after"), ["24", "36", "36", "36", "36"])

    def test_use_only_inside_try_and_suppose_before_an_install(self):
        self.says(RATE + "Try:\n" + rated("tried", "  ") + '  Fail because "no".\nIf that fails:\n  Say "caught".\n'
                  + "Suppose:\n" + rated("supposed", "  ") + "Install late.\n" + rated("after"),
                  ["24", "caught", "24", "36"])

    def test_undo_of_a_step_taken_before_the_install(self):
        self.says("Let total be 0.\n" + RATE + 'Do as a step called "sale":\n  Rate 12 and let sold be the result.\n'
                  "  Add sold to total.\nSay total.\nInstall late.\nUndo \"sale\".\nSay total.\n"
                  + rated("after"), ["24", "0", "36"])

    def test_a_verb_that_uses_the_changed_verb(self):
        self.says(RATE + """To quote a price (number), giving (number):
  This verb may be rewritten.
  This verb works only when the price is at least 0.
  This verb changes nothing.
  This verb produces no external effects.
  This verb never fails.
  By the end, the answer is at least 2 * the price.
  Rate the price and let found be the result.
  The answer is found.
Quote 12 and let early be the result.
Say early.
Install late.
Quote 12 and let later be the result.
Say later.
""", ["24", "36"])

    def test_a_keep_rule(self):
        self.says("""An account has a balance (money) and a bonus (money).
There is an account called Main whose balance is $100 and whose bonus is $0.
Keep each account's bonus as 5% of its balance, called bonus rule (rewritable).
A revision called bigger bonus for bonus rule:
  Keep each account's bonus as 10% of its balance.
Set Main's balance to $80.
Say Main's bonus.
Install bigger bonus.
Set Main's balance to $60.
Say Main's bonus.
Restore bonus rule to the original.
Set Main's balance to $40.
Say Main's bonus.
""", ["$4", "$6", "$2"])

    def test_a_reaction(self):
        self.says("""An account has a balance (money) and a fee (money).
There is an account called Main whose balance is $100 and whose fee is $0.
Whenever an account's balance changes, called balance fee:
  This reaction may be rewritten.
  This reaction changes only the account's fee.
  This reaction produces no external effects.
  This reaction never fails.
  Set the account's fee to $5.
A revision called higher fee for balance fee:
  Set the account's fee to $8.
Set Main's balance to $80.
Say Main's fee.
Install higher fee.
Set Main's balance to $60.
Say Main's fee.
""", ["$5", "$8"])

    def test_a_trial_picks_the_same_calls(self):
        self.says(RATE + rated("early") + "Install late for 50% of calls with seed 7.\nLet total be 0.\nRepeat 10 times:\n"
                  "  Rate 1 and let found be the result.\n  Add found to total.\n"
                  "Let tried be the trial calls of rate.\nSay \"{total} {tried}\".\n", ["24", "27 7"])


if __name__ == "__main__":
    unittest.main()
