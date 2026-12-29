import unittest
import unittest.mock

from englishscript import EnglishError, compile_source
from englishscript._timing import Timing
from englishscript.compiler import Compiler

ANN = '''A patient has a private stay (time), a private illness (text) and a private dose (number).
There is a patient called Ann whose stay is 2 seconds and whose illness is "flu" and whose dose is 2.
'''
DOCK = '''A dock has a load (number).
There is a dock called East whose load is 0.
'''
GUESS = 'Imagine guess (number):\n  The answer is 2.\n'
STAY = 'Imagine stay (time):\n  The answer is 2 seconds.\n'
ASK = 'Ask the model "{x}" and let r (text) be the reply.\n'
X = "Let x be 0.\n"
TICKER = "Meanwhile:\n  Every 1 second until x is 5:\n    Add 1 to x.\n"
WORKER = 'Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:\n'
NOTE = "To note a mark (number) with a delay (time):\n  Wait for the delay.\n  Set x to the mark.\n"


class StrandMarkTests(unittest.TestCase):
    def refused(self, source, *words, key="privacy"):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, key, caught.exception.message)
        for word in words:
            self.assertIn(word, caught.exception.message)

    def imagined(self, source, *words):
        self.refused(source, "imagined value", *words, key="evidence")

    def said(self, source):
        out = []
        compile_source(source).run(out=out.append, model=lambda *a, **k: "ok", simulated=True)
        return out

    def test_every_until_a_private_value(self):
        self.refused(ANN + X + "Every 1 second until x is Ann's dose:\n  Add 1 to x.\n" + ASK, "private dose")

    def test_wait_until_a_private_value(self):
        self.refused(ANN + X + TICKER + "Wait until x is Ann's dose.\n" + ASK, "private dose", "Wait until")

    def test_a_private_wait_inside_a_limit(self):
        self.refused(ANN + X + "Try within 1 second:\n  Wait for Ann's stay.\nIf that fails:\n  Set x to 1.\n", "private stay")
        self.refused(ANN + X + "Try within 1 second:\n  Wait for Ann's stay.\nIf that fails:\n" + "  " + ASK, "private stay")
        self.refused(ANN + X + "Try within Ann's stay:\n  Wait for 1 second.\nIf that fails:\n  Set x to 1.\n", "private stay")
        self.refused(ANN + X + "To pause for a gap (time):\n  Wait for the gap.\n"
                     "Try within 1 second:\n  Pause for Ann's stay.\nIf that fails:\n  Set x to 1.\n", "private stay")

    def test_a_race_a_private_value_decides(self):
        self.refused(ANN + X + NOTE + "Whichever succeeds first:\n  Note 1 with Ann's stay.\n  Note 2 with 3 seconds.\n",
                     "private stay", "delay")
        self.refused(ANN + X + "To rest:\n  Wait for Ann's stay.\nTo mark:\n  Wait for 1 second.\n  Set x to 1.\n"
                     "Whichever succeeds first:\n  Rest.\n  Mark.\n", "private stay")

    def test_a_strand_after_a_private_wait(self):
        late = "Meanwhile:\n  Wait for Ann's stay.\n"
        self.refused(ANN + X + late + "  Set x to 1.\n", "private stay", "Wait for Ann's stay")
        self.refused(ANN + X + late + "  " + ASK, "private stay")
        self.refused(ANN + X + "To mark:\n  Set x to 1.\n" + late + "  Mark.\n", "private stay", "mark")
        self.refused(ANN + X + "Meanwhile:\n  If Ann's illness is \"flu\":\n    Wait for 3 seconds.\n  Set x to 1.\n",
                     "private illness")
        self.refused(ANN + X + "Meanwhile:\n  Repeat 3 times:\n    Set x to x + 1.\n    Wait for Ann's stay.\n",
                     "private stay")

    def test_the_order_strands_send_in(self):
        self.refused(ANN + X + 'To send a word (text) with a gap (time):\n  Wait for the gap.\n'
                     '  Ask the model "{the word}" and let r (text) be the reply.\n'
                     'At the same time:\n  Send "a" with Ann\'s stay.\n  Send "b" with 1 second.\n', "private stay")

    def test_a_worker_that_fails_on_a_private_value(self):
        failing = WORKER + '  Add 1 to x.\n  If Ann\'s illness is "flu":\n    Wait for -1 seconds.\n'
        self.refused(ANN + X + failing, "private illness")
        self.refused(ANN + X + WORKER + "  If Ann's illness is \"flu\":\n    Wait for -1 seconds.\n"
                     "  If the restarts run out:\n    Set x to 1.\n", "private illness")

    def test_pausing_a_worker_because_of_a_private_value(self):
        for verb in ("Pause", "Resume"):
            self.refused(ANN + X + WORKER + "  Every 1 second until x is 3:\n    Add 1 to x.\n"
                         f"If Ann's illness is \"flu\":\n  {verb} worker \"feed\".\n", "private illness", "worker")

    def test_ending_the_program_from_a_strand(self):
        self.refused(ANN + X + "Meanwhile:\n  If Ann's illness is \"flu\":\n    End the program.\nWait for 1 second.\n" + ASK,
                     "private illness", "Ending")
        self.assertEqual(self.said(ANN + X + "Meanwhile:\n  Wait for 1 second.\n  End the program.\nSay x.\nWait for 2 seconds.\nSay x.\n"),
                         ["0"])

    def test_a_private_pause_between_attempts(self):
        tries = ("  Try up to 2 times, waiting Ann's stay between attempts:\n    Wait for -1 seconds.\n"
                 "  If that fails:\n    Set x to 1.\n")
        self.refused(ANN + X + "Meanwhile:\n" + tries, "private stay")
        self.assertEqual(self.said(ANN + X + "If x is 0:\n" + tries + "Say x.\n"), ["1"])

    def test_private_loops_and_limits(self):
        self.refused(ANN + X + "Meanwhile:\n  Let n be 0.\n  While n is less than Ann's dose:\n    Wait for 1 second.\n"
                     "    Add 1 to n.\n  Set x to 1.\n", "private dose")
        self.refused(ANN + X + "Try while Ann's dose is 2:\n  Wait for 1 second.\nIf that fails:\n  Set x to 1.\n", "private dose")
        self.refused(ANN + X + "Meanwhile:\n  Every Ann's stay until x is 3:\n    Add 1 to x.\n", "private stay")
        self.assertEqual(self.said(ANN + X + "Try within 5 seconds:\n  Wait for Ann's stay.\nIf that fails:\n"
                                   "  Say \"late\".\nSay \"ok\".\n"), ["ok"])

    def test_a_reaction_after_a_private_stillness(self):
        self.refused(ANN + DOCK + X + "Whenever a dock's load changes, after Ann's stay of stillness:\n  Set x to 1.\n",
                     "private stay")

    def test_a_relation_described_later_keeps_private_data(self):
        self.refused(ANN + X + "A patient (p) outranks a patient (q) when p beats q.\n"
                     "A patient (p) beats a patient (q) when p's dose is more than q's dose.\n"
                     "If Ann outranks Ann:\n  Set x to 1.\n", "private")

    def test_imagined_failures(self):
        for body in ("  Let m be 1 / guess.\n", "  Set East's load to 5.\n  Let m be 1 / guess.\n"):
            self.imagined(DOCK + GUESS + "Try:\n" + body + "If that fails:\n  Set East's load to 9.\n", "guess")
        self.imagined(DOCK + GUESS + "Try:\n  Set East's load to 5.\n  Let m be 1 / guess.\n"
                      'If that fails:\n  Say "no".\n', "guess")

    def test_imagined_waits(self):
        self.imagined(DOCK + STAY + "Try within 1 second:\n  Wait for stay.\nIf that fails:\n  Set East's load to 9.\n", "stay")
        self.imagined(DOCK + GUESS + X + TICKER + "Wait until x is guess.\nSet East's load to x.\n", "guess")
        self.imagined(DOCK + STAY + "Meanwhile:\n  Wait for stay.\n  Set East's load to 9.\n", "stay")
        self.imagined(DOCK + STAY + "To fill:\n  Set East's load to 9.\nMeanwhile:\n  Wait for stay.\n  Fill.\n", "stay")

    def test_the_order_strands_send_in_after_an_imagined_wait(self):
        rest = "To rest:\n  Wait for stay.\n  " + ASK + "To tell:\n  Wait for 1 second.\n  " + ASK
        self.imagined(X + STAY + rest + "At the same time:\n  Rest.\n  Tell.\n", "stay")
        self.imagined(DOCK + X + STAY + "For each dock at the same time:\n  Wait for stay.\n  " + ASK, "stay")
        with unittest.mock.patch.object(Compiler, "real_wait", lambda *_: None), \
                unittest.mock.patch.object(Timing, "leaving", lambda *_: None):
            self.imagined(X + STAY + rest + "At the same time:\n  Rest.\n  Tell.\n", "stay", "sends", "Wait for stay")

    def test_every_pause_a_sentence_makes_is_a_real_wait(self):
        self.imagined(STAY + "Try up to 2 times, waiting stay between attempts:\n  Fail because \"a\".\n"
                      'If that fails:\n  Say "b".\n', "stay", "real wait")
        self.imagined(STAY + 'Supervise worker "w" with up to 1 restart in 10 seconds, waiting stay between attempts:\n'
                      '  Say "a".\n', "stay", "real wait")

    def test_a_try_counts_only_what_can_fail_on_an_imagined_value(self):
        handled = "If that fails:\n  Set East's load to 9.\nSay East's load.\n"
        safe = ('Say "guess {guess}".', 'Say "{guess / 2}".', "Let m be guess * 2 + 1.",
                "If guess is 2 and East's load is less than guess:\n    Say \"two\".")
        for sentence in safe:
            with self.subTest(sentence):
                self.assertEqual(self.said(DOCK + GUESS + f"Try:\n  Set East's load to 5.\n  {sentence}\n" + handled)[-1], "5")
        risky = ("Let m be 1 / guess.", 'Say "{1 / guess}".', 'If guess is 2:\n    Fail because "no".',
                 "If guess is 2:\n    Let m be 1 / East's load.", "Repeat guess times:\n    Say \"a\".",
                 "Check guess.", "Let tiny (size) be guess.", "Let m be the half of guess.", "If 1 / guess is 1:\n    Say \"a\".")
        more = ('A size is a number between 0 and 1.\nTo check a count (number):\n  If the count is 2:\n    Fail because "no".\n'
                "To work out the half (number) of a count (number):\n  The answer is 1 / the count.\n")
        for sentence in risky:
            with self.subTest(sentence):
                self.imagined(DOCK + GUESS + more + f"Try:\n  {sentence}\n" + handled)

    def test_a_try_round_a_whole_imagine_and_its_adapt(self):
        imagine = "  Imagine best (number):\n    Set East's load to 4.\n    The answer is 8 / East's load.\n"
        adapt = "  Adapt best to reality and let forecast be the result where:\n    Forecast is at least 0.\n"
        handled = 'If that fails:\n  Set East\'s load to 9.\nSay East\'s load.\n'
        self.assertEqual(self.said(DOCK + "Try:\n" + imagine + adapt + "  Set East's load to forecast.\n" + handled), ["2"])
        self.assertEqual(self.said(DOCK + "Try:\n" + imagine + adapt.replace("least 0", "least 5 and forecast is at most 4")
                                   + "  Set East's load to forecast.\n" + handled), ["9"])
        self.imagined(DOCK + "Try:\n" + imagine + "  Let m be 1 / best.\n" + handled, "best")

    def test_an_imagine_that_fails_on_a_value_imagined_before_it(self):
        fail = 'Fail because "no".'
        fill = "To fill a dock with an amount (number):\n  Set the dock's load to the amount.\n"
        half = "To work out the half (number) of a count (number):\n  The answer is 1 / the count.\n"
        probe = f"To probe a dock:\n  If guess is 2:\n    {fail}\n"
        test = "To test a dock:\n  Probe the dock.\n"
        handled = "To test a dock:\n  Try:\n    Probe the dock.\n  If that fails:\n    Say \"a\".\n"

        def program(body, before=""):
            return (DOCK + GUESS + before + "Try:\n  Imagine best (number):\n"
                    + "".join(f"    {line}\n" for line in body.splitlines())
                    + "  Adapt best to reality and let forecast be the result where:\n    Forecast is at least 0.\n"
                    "If that fails:\n  Set East's load to 9.\nSay East's load.\n")

        own = (("Set East's load to 4.\nThe answer is 8 / East's load.", ""),
               (f"Let m be East's load.\nIf m is 4:\n  {fail}\nThe answer is 1.", ""),
               ("Let m be guess + 1.\nThe answer is m.", ""),
               ("Fill East with 3.\nThe answer is 1 / East's load.", fill),
               ("Let m be East's load + 1.\nTry:\n  Set m to 1 / m.\nIf that fails:\n  Set m to 1.\nThe answer is 1 / m.", ""),
               ("Test East.\nThe answer is 1.", probe + handled))
        for body, before in own:
            with self.subTest(body):
                self.said(program(body, before))
        outer = ((f"If guess is 2:\n  {fail}\nThe answer is 1.", ""), ("The answer is 1 / guess.", ""),
                 (f"Let m be guess + 1.\nIf m is 3:\n  {fail}\nThe answer is 1.", ""),
                 ("Set East's load to guess.\nThe answer is 1 / East's load.", ""),
                 ("Fill East with guess.\nThe answer is 1 / East's load.", fill),
                 ("The answer is the half of guess.", half), ("Probe East.\nThe answer is 1.", probe),
                 ("Test East.\nThe answer is 1.", probe + test))
        for body, before in outer:
            with self.subTest(body):
                self.imagined(program(body, before), "guess", "fails")

    def test_a_verb_that_fails_on_an_imagined_value_it_reads_itself(self):
        after = "Try:\n  Probe East.\nIf that fails:\n  Set East's load to 9.\nSay East's load.\n"
        probe = "To probe a dock:\n  If guess is 2:\n    "
        self.imagined(DOCK + GUESS + probe + 'Fail because "no".\n' + after, "guess", 'whether "probe" fails')
        self.assertEqual(self.said(DOCK + GUESS + probe + 'Say "two".\n' + after), ["two", "0"])

    def test_an_imagined_race(self):
        self.imagined(DOCK + STAY + "To rest:\n  Wait for stay.\nTo fill:\n  Wait for 1 second.\n  Set East's load to 9.\n"
                      "Whichever succeeds first:\n  Rest.\n  Fill.\n", "stay")

    def test_imagined_workers(self):
        self.imagined(DOCK + GUESS + WORKER + "  Wait for 1 second.\n  If guess is 2:\n    Fail because \"no\".\n"
                      "  If the restarts run out:\n    Set East's load to 9.\n", "guess", "worker")
        self.imagined(DOCK + GUESS + X + WORKER + "  Wait for 1 second.\nIf guess is 2:\n  Pause worker \"feed\".\n")

    def test_an_imagined_relation(self):
        self.imagined(DOCK + GUESS + "A dock (p) beats a dock (q) when p's load is less than guess.\n"
                      "If East beats East:\n  Set East's load to 9.\n", "guess", "beats")

    def test_a_wait_nothing_else_can_see(self):
        self.assertEqual(self.said(ANN + X + "Wait for Ann's stay.\nSet x to 1.\n" + ASK + "Say r.\n"), ["ok"])
        self.assertEqual(self.said(ANN + X + "Every Ann's stay until x is 2:\n  Add 1 to x.\nSay x.\n"), ["2"])
        self.assertEqual(self.said(ANN + X + NOTE + "Note 1 with Ann's stay.\nSay x.\n"), ["1"])
        self.assertEqual(self.said(
            "A patient has a private stay (time) and a status (text).\n"
            'There is a patient called Ann whose stay is 2 seconds and whose status is "in".\n'
            "For each patient at the same time:\n  Wait for the patient's stay.\n  Set the patient's status to \"out\".\n"
            "Say Ann's status.\n"), ["out"])

    def test_public_and_real_strands(self):
        self.assertEqual(self.said(X + TICKER + "Wait until x is 3.\n" + ASK + "Say x.\n"), ["3"])
        self.assertEqual(self.said(X + "Try within 1 second:\n  Wait for 2 seconds.\nIf that fails:\n  Set x to 1.\nSay x.\n"), ["1"])
        self.assertEqual(self.said(X + NOTE + "Whichever succeeds first:\n  Note 1 with 2 seconds.\n"
                                   "  Note 2 with 3 seconds.\nSay x.\n"), ["1"])
        self.assertEqual(self.said(X + WORKER + "  Wait for -1 seconds.\n  If the restarts run out:\n    Set x to 1.\n"
                                   "Wait for 5 seconds.\nSay x.\n")[-1], "1")

    def test_private_strands_may_change_private_data_and_say(self):
        self.assertEqual(self.said(ANN + "Meanwhile:\n  Wait for Ann's stay.\n  Set Ann's dose to 3.\n  Say \"done\".\n"
                                   "Wait for 3 seconds.\nSay \"end\".\n"), ["done", "end"])

    def test_what_comes_before_a_private_wait_or_beside_it(self):
        self.assertEqual(self.said(ANN + X + "Meanwhile:\n  Set x to 1.\n  Wait for Ann's stay.\n  Say \"done\".\nWait for 1 second.\n"
                                   + ASK + "Say x.\n"), ["1", "done"])
        self.assertEqual(self.said(ANN + X + "Meanwhile:\n  If x is 1:\n    Wait for Ann's stay.\n  Otherwise:\n    Set x to 2.\n"
                                   "Wait for 1 second.\nSay x.\n"), ["2"])

    def test_a_try_that_only_says_an_imagined_failure(self):
        self.assertEqual(self.said(DOCK + "Imagine guess (number):\n  The answer is 0.\nTry:\n  Let m be 1 / guess.\n"
                                   'If that fails:\n  Say "no".\nSet East\'s load to 1.\nSay East\'s load.\n'), ["no", "1"])


if __name__ == "__main__":
    unittest.main()
