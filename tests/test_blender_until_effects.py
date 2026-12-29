import unittest

from englishscript import EnglishError, compile_source

CRATE = """A crate has a weight (number), a mass (number), a count (number) and a tone (percent).
A crate can be sealed.
There is a crate called Amber whose weight is 5, whose mass is MASS, whose count is 0 and whose tone is 0%.
"""
RULE = "A crate's {} may never depend on the crate's mass.\n"
WEIGH = "Set the crate's weight to 1."
WAIT = 'Say "wait".'
ASK = """To check a crate:
  If the crate's mass is more than 5:
    If heavy crates count, say "y".
"""
CHECK = "Check Amber.\nSay Amber's weight.\nSay Amber's count.\n"
GUESS = "Imagine guess (number):\n  The answer is 9.\n"
JUDGED = """Try:
  Judge "Is it heavy?" about "stone" and let the hunch (percent) be the chance.
  Set Amber's tone to the hunch.
If that fails:
  Say "none".
"""
NO_OPINION = "No model's opinion alone may establish a crate's weight.\n"
TICKING = "Meanwhile:\n  Repeat 3 times:\n    Wait for 1 second.\n    Add 1 to Amber's count.\n"
COUNTED = "Wait for 5 seconds.\nSay Amber's count.\nSay Amber's weight.\n"


def whether(steps):
    return f"It is undecided whether:\n  Heavy crates count.\nUntil decided:\n  {steps}\n"


def ways(steps, other="the crate's mass"):
    return ("It is undecided how to work out the burden (number) for a crate:\n"
            f"  By the scale, use the crate's weight.\n  By the crane, use {other}.\n"
            f"Until decided, if they disagree:\n  {steps}\n")


class UntilEffects(unittest.TestCase):
    def refused(self, source, *words, mass=5):
        with self.assertRaises(EnglishError) as caught:
            compile_source((CRATE + source).replace("MASS", str(mass)))
        for word in words:
            self.assertIn(word, caught.exception.message)

    def runs(self, source, *expected):
        for mass, said in zip((5, 6), expected):
            out = []
            compile_source((CRATE + source).replace("MASS", str(mass))).run(out.append, simulated=True)
            self.assertEqual(out, said.split())

    def depends(self, source):
        self.refused(source, "may never depend on")


class WhyTheStepsRun(UntilEffects):
    def test_a_rule_sees_why_a_question_is_asked(self):
        rule = RULE.format("weight") + whether(WEIGH)
        self.depends(rule + ASK + CHECK)
        self.depends(rule + "To check a crate:\n  If the crate's mass is more than 5, stop.\n"
                     '  If heavy crates count, say "y".\n' + CHECK)
        self.depends(rule + "For each crate:\n  If the crate's mass is more than 5:\n"
                     '    If heavy crates count, say "y".\n')
        self.depends(rule + "Whenever a crate becomes sealed:\n  If the crate's mass is more than 5:\n"
                     '    If heavy crates count, say "y".\nNow Amber is sealed.\n')

    def test_a_rule_sees_why_ways_disagree(self):
        rule = RULE.format("weight") + ways(WEIGH)
        self.depends(rule + "Say the burden for Amber.\n")
        self.depends(rule + 'If the burden for Amber is at least 9, say "big".\n')
        self.depends(rule + "To check a crate:\n  Say the burden for the crate.\nCheck Amber.\n")

    def test_a_threshold_decides_whether_ways_disagree(self):
        self.depends(RULE.format("count") + ways("Set the crate's count to 1.", "the crate's weight + 1")
                     + 'If the burden for Amber is at least Amber\'s mass, say "big".\n')

    def test_the_steps_set_off_a_reaction(self):
        self.depends(RULE.format("weight") + whether("Now the crate is sealed.")
                     + "Whenever a crate becomes sealed:\n  Set the crate's weight to 1.\n" + ASK + CHECK)

    def test_other_things_may_still_change(self):
        self.runs(RULE.format("weight") + whether("Set the crate's count to 1.") + ASK + CHECK, "5 0", "5 1")
        self.runs(RULE.format("weight") + whether(WEIGH) + "It is undecided whether:\n  Small crates count.\n"
                  "Until decided:\n  Set the crate's count to 1.\n"
                  + ASK.replace("heavy", "small") + 'If Amber\'s count is 0:\n  Check Amber.\nSay Amber\'s count.\n',
                  "0", "1")

    def test_changing_only(self):
        same = ASK.replace(":\n", ":\n  Changing only the crate's mass may never change the crate's weight.\n", 1)
        self.refused(whether(WEIGH) + same + CHECK, "Changing only the crate's mass changes")
        self.runs(whether("Now the crate is sealed.") + same + CHECK, "5 0", "5 0")


class WhatIsPutBack(UntilEffects):
    def test_what_the_sentence_changed_rests_on_it(self):
        rule = RULE.format("count") + whether(WAIT) + ASK
        self.depends(rule + "To run a crate:\n  Set the crate's count to 3.\n  Check the crate.\nRun Amber.\n")
        self.depends(rule + "To run a crate:\n  Check the crate.\n  Set the crate's count to 3.\nRun Amber.\n")
        self.depends("Whether a crate is sealed may never depend on the crate's mass.\n" + whether(WAIT)
                     + "Whenever a crate becomes sealed:\n  If the crate's mass is more than 5:\n"
                     '    If heavy crates count, say "y".\nNow Amber is sealed.\n')

    def test_other_sentences_do_not_rest_on_it(self):
        rule = RULE.format("count") + whether(WAIT) + ASK
        self.runs(rule + "Set Amber's count to 3.\n" + CHECK, "5 3", "wait 5 3")
        self.runs(rule + "Check Amber.\nSet Amber's count to 3.\nSay Amber's count.\n", "3", "wait 3")
        self.runs(rule + "For each crate:\n  Check the crate.\nSet Amber's count to 3.\nSay Amber's count.\n",
                  "3", "wait 3")

    def test_a_try_that_handles_the_question(self):
        handled = 'If that fails because of an open question:\n  Say "later".\n'
        self.runs(RULE.format("weight") + whether(WEIGH) + ASK + "Try:\n  Check Amber.\n" + handled
                  + "Set Amber's weight to 9.\nSay Amber's weight.\n", "9", "later 9")
        self.depends(RULE.format("count") + whether(WEIGH) + ASK
                     + "Try:\n  Set Amber's count to 3.\n  Check Amber.\n" + handled)


class ImaginedAndOpinions(UntilEffects):
    def test_an_imagined_value_decides(self):
        steps = whether("Set Amber's weight to 1.")
        asked = 'If guess is more than 5:\n  If heavy crates count, say "y".\n'
        self.refused(steps + GUESS + asked, "because of an imagined value")
        self.refused(steps + GUESS + "To check a level (number):\n  If the level is more than 5:\n"
                     '    If heavy crates count, say "y".\nCheck guess.\n', "because of an imagined value")
        self.refused(GUESS + ways("Set Amber's weight to 1.")
                     + 'If the burden for Amber is at least guess, say "big".\n', "because of an imagined value")
        self.runs(whether(WAIT) + GUESS + asked, "wait", "wait")
        self.runs(steps + GUESS + 'If heavy crates count, say "y".\nIf guess is 9, say "nine".\nSay Amber\'s weight.\n',
                  "nine 1", "nine 1")

    def test_an_imagined_value_puts_a_sentence_back(self):
        self.refused(whether(WAIT) + GUESS + "To peek:\n  If guess is more than 5:\n"
                     '    If heavy crates count, say "y".\nTo check:\n  Set Amber\'s count to 3.\n  Peek.\nCheck.\n',
                     "is put back", "imagined value")

    def test_an_opinion_decides(self):
        asked = 'If Amber\'s tone is at least 0%:\n  If heavy crates count, say "y".\n'
        steps = "Set Amber's weight to 1."
        self.refused(NO_OPINION + whether(steps) + JUDGED + asked, "an opinion")
        self.refused(NO_OPINION + "To mark a crate:\n  Set the crate's weight to 1.\n" + whether("Mark Amber.")
                     + JUDGED + asked, "an opinion")
        self.refused(NO_OPINION + JUDGED + ways(steps)
                     + 'If the burden for Amber is at least Amber\'s tone / 10%, say "big".\n', "an opinion")
        self.refused("A crate's weight may never depend on an unconfirmed opinion.\n" + whether(steps) + JUDGED
                     + asked, "may never depend on")
        self.runs(NO_OPINION + whether("Set Amber's count to 1.") + JUDGED + asked + "Say Amber's count.\n",
                  "none 1", "none 1")


class HandedVerbs(UntilEffects):
    CARRY = "To carry out a job (verb taking (crate)) on a crate:\n  Perform the job with the crate.\n"

    def test_a_verb_that_asks_is_handed_over(self):
        rule = RULE.format("weight") + whether(WEIGH) + ASK + self.CARRY
        self.depends(rule + "Carry out the verb check on Amber.\n")
        self.runs(rule + 'To greet a crate:\n  Say "hi".\nCarry out the verb greet on Amber.\nSay Amber\'s weight.\n',
                  "hi 5", "hi 5")

    def test_it_can_not_be_used_where_asking_can_not(self):
        used = whether(WEIGH) + self.CARRY + ASK
        self.refused(used + "Suppose:\n  Carry out the verb check on Amber.\n", "nothing is real")
        private = 'To quiz a crate:\n  If heavy crates count, say "y".\n'
        source = (CRATE.replace("a mass", "a private mass") + whether(WEIGH) + self.CARRY + private
                  + "To run a crate:\n  If the crate's mass is more than 5:\n"
                  "    Carry out the verb quiz on the crate.\nRun Amber.\n").replace("MASS", "6")
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertIn("private", caught.exception.message)

    def test_an_imagined_value_decides_in_it(self):
        self.refused(GUESS + whether("Set Amber's weight to 1.") + self.CARRY
                     + 'To quiz a crate:\n  If guess is more than 5:\n    If heavy crates count, say "y".\n'
                     "Carry out the verb quiz on Amber.\n", "because of an imagined value")


class OtherWork(UntilEffects):
    def test_a_wait_before_the_question(self):
        rest = "To rest a crate:\n  Wait for 2 seconds.\n  Check the crate.\nRest Amber.\n"
        self.refused(whether(WEIGH) + ASK + TICKING + rest + COUNTED, "told apart")
        self.runs(whether(WEIGH) + ASK + rest + "Say Amber's weight.\n", "5", "1")
        self.runs(whether(WEIGH) + ASK + TICKING + "To rest a crate:\n  Check the crate.\n  Wait for 2 seconds.\n"
                  "Rest Amber.\n" + COUNTED, "3 5", "3 1")
        self.runs(whether(WEIGH) + ASK + TICKING + "Wait for 2 seconds.\nCheck Amber.\n" + COUNTED, "3 5", "3 1")

    def test_work_that_goes_on_by_itself(self):
        self.refused(whether(WEIGH) + ASK + "Meanwhile:\n  Check Amber.\nWait for 1 second.\n", "no sentence to put back")
        self.runs(whether(WEIGH) + ASK + "Meanwhile:\n  Wait for 1 second.\n  Try:\n    Check Amber.\n"
                  '  If that fails because of an open question:\n    Say "later".\nWait for 2 seconds.\n', "", "later")


class ChangePromises(UntilEffects):
    def test_the_note_says_what_is_not_counted(self):
        def note(answer):
            source = (CRATE.replace("MASS", "6") + answer
                      + "To look at a crate:\n  This verb changes nothing.\n"
                      '  If heavy crates count, say "y".\nLook at Amber.\n')
            return next(text for _, text in compile_source(source).notes if text.startswith("changes nothing"))
        self.assertIn('the steps under "Until decided" change is not counted', note(whether(WEIGH)))
        self.assertEqual(note("It is decided that heavy crates count.\n"), "changes nothing")


if __name__ == "__main__":
    unittest.main()
