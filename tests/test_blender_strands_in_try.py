import unittest

from englishscript import EnglishError, compile_source

X = "Let x be 0.\n"
GO = "To go:\n  Meanwhile:\n    Wait for 1 second.\n    Add 1 to x.\n"
DOCK = "A dock has a load (number).\nThere is a dock called East whose load is 0.\n"
STILL = DOCK + "Whenever a dock's load changes, after 2 seconds of stillness:\n  Add 1 to x.\n"
FAIL = "  Fail because \"no\".\n"
CAUGHT = "If that fails:\n  Say \"no\".\n"
END = "Say x.\nWait for 5 seconds.\nSay x.\n"


class StrandsInTryTests(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(source).run(out=out.append, simulated=True)
        return out

    def refused(self, source, *words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(source)
        self.assertEqual(caught.exception.key, "strand_place", caught.exception.message)
        for word in words:
            self.assertIn(word, caught.exception.message + (caught.exception.hint or ""))

    def test_the_message_says_why_and_what_to_write(self):
        self.refused(X + "Try:\n  Meanwhile:\n    Set x to 1.\n" + CAUGHT, "after the \"Try\" has ended", "At the same time:")
        self.refused(X + "Whichever succeeds first:\n  Wait for 2 seconds.\n  Meanwhile:\n    Add 1 to x.\n", "first to succeed")

    def test_work_a_failed_try_started_never_runs(self):
        self.assertEqual(self.said(X + GO + "Try:\n  Go.\n" + FAIL + CAUGHT + END), ["no", "0", "0"])
        self.assertEqual(self.said(X + GO + "Try up to 3 times:\n  Go.\n" + FAIL + CAUGHT + END), ["no", "0", "0"])
        react = DOCK + "Whenever a dock's load changes:\n  Meanwhile:\n    Wait for 1 second.\n    Add 1 to x.\n"
        self.assertEqual(self.said(X + react + "Try:\n  Set East's load to 1.\n" + FAIL + CAUGHT + END), ["no", "0", "0"])

    def test_work_a_try_that_ends_well_started_runs(self):
        for attempt in ("Try:\n  Go.\n", "Try within 2 seconds:\n  Go.\n"):
            self.assertEqual(self.said(X + GO + attempt + CAUGHT + END), ["0", "1"])

    def test_a_broken_rule_drops_what_was_set_off(self):
        rule = "A dock's load is never more than 5.\n"
        self.assertEqual(self.said(X + STILL.replace("Whenever", rule + "Whenever") + "Try:\n  Set East's load to 9.\n"
                                   + CAUGHT + END), ["no", "0", "0"])

    def test_a_try_that_waits_or_a_race_may_not_start_it(self):
        self.refused(X + GO + "Try:\n  Go.\n  Wait for 2 seconds.\n" + CAUGHT, '"go"', "line 3")
        self.refused(X + GO + "To rest:\n  Wait for 1 second.\nTry:\n  Go.\n  Rest.\n" + CAUGHT, '"go"')
        self.refused(X + GO + "Whichever succeeds first:\n  Go.\n  Wait for 3 seconds.\n", '"go"', "given up")

    def test_a_worker_still_may(self):
        worker = 'Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:\n'
        self.assertEqual(self.said(X + GO + worker + "  Go.\n  Wait for 2 seconds.\nWait for 4 seconds.\nSay x.\n"), ["1"])

    def test_a_reaction_to_an_undone_change_is_dropped(self):
        attempt = "Try:\n  Set East's load to 2.\n  Set East's load to 3.\n"
        self.assertEqual(self.said(X + STILL + attempt + FAIL + CAUGHT + END), ["no", "0", "0"])
        self.assertEqual(self.said(X + STILL + attempt + "  Wait for 1 second.\n" + FAIL + CAUGHT + END), ["no", "0", "0"])
        self.assertEqual(self.said(X + STILL + attempt + CAUGHT + END), ["0", "1"])

    def test_a_reaction_to_an_earlier_change_still_runs(self):
        early = "Set East's load to 1.\nWait for 1 second.\n"
        for wait in ("", "  Wait for 0.5 seconds.\n"):
            self.assertEqual(self.said(X + STILL + early + "Try:\n  Set East's load to 2.\n" + wait + FAIL + CAUGHT + END),
                             ["no", "0", "1"])

    def test_doing_things_together_inside_a_try(self):
        together = "Try:\n  At the same time:\n    Wait for 1 second.\n    Add 1 to x.\n"
        self.assertEqual(self.said(X + together + FAIL + CAUGHT + END), ["no", "0", "0"])
        self.assertEqual(self.said(X + together + CAUGHT + END), ["1", "1"])


if __name__ == "__main__":
    unittest.main()
