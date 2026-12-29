import unittest

from englishscript import EnglishError, compile_source

ANN = '''A patient has a private stay (time), a private note (number) and a visits (number).
There is a patient called Ann whose stay is 5 seconds and whose note is 0 and whose visits is 0.
Let x be 0.
'''
SETTLED = "Whenever everything has settled:\n  Add 1 to x.\n"
JOT = "To jot down:\n  Set Ann's note to 5.\n"
SHORT = "If Ann's stay is 1 second:\n  "
NOTE = "Set Ann's note to 5.\n"
STRAND = "Meanwhile:\n  Wait for Ann's stay.\n  "


class PrivateTurnTests(unittest.TestCase):
    def counted(self, source, **given):
        """How often the settled block ran for a short stay, and for a long one."""
        return [compile_source(source.replace("5 seconds", stay), **given).run(out=lambda text: None, simulated=True)
                .globals.vars["x"] for stay in ("1 second", "9 seconds")]

    def refused(self, body, *words, settled=SETTLED, **given):
        with self.assertRaises(EnglishError) as caught:
            compile_source(ANN + settled + body, **given)
        self.assertEqual(caught.exception.key, "privacy", caught.exception.message)
        for word in ("everything has settled", *words):
            self.assertIn(word, caught.exception.message)

    def test_a_private_change_after_a_private_wait(self):
        self.refused(STRAND + NOTE + "Wait for 3 seconds.\n", "private stay", "Wait for Ann's stay")

    def test_a_private_change_after_a_private_wait_through_a_verb(self):
        self.refused(JOT + STRAND + "Jot down.\nWait for 3 seconds.\n", "private stay")
        self.refused("To rest for a gap (time):\n  Wait for the gap.\n  " + NOTE + "Meanwhile:\n  Rest for Ann's stay.\n", "gap")

    def test_a_private_change_after_a_private_wait_through_a_held_verb(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(ANN + SETTLED + JOT + "Let step be the verb jot down.\n" + STRAND + "Perform step.\n")
        self.assertEqual(caught.exception.key, "privacy")

    def test_a_timer_that_private_data_sets(self):
        self.refused("Meanwhile:\n  Every Ann's stay until Ann's note is 2:\n    Add 1 to Ann's note.\nWait for 1 second.\n",
                     "private stay")

    def test_a_reaction_that_waits_for_private_stillness(self):
        self.refused("Whenever a patient's visits changes, after Ann's stay of stillness:\n  " + NOTE
                     + "Add 1 to Ann's visits.\nWait for 3 seconds.\n", "private stay")

    def test_a_worker_after_a_private_wait(self):
        self.refused('Supervise worker "feed" with up to 1 restart in 10 seconds, waiting 1 second between attempts:\n'
                     "  Wait for Ann's stay.\n  " + NOTE, "private stay")

    def test_a_settled_block_from_a_chapter(self):
        chapter = {"tidy.english": "Let y be 0.\nWhenever everything has settled:\n  Add 1 to y.\n"}
        self.refused("Use the tidy chapter.\n" + SHORT + NOTE, "private stay", settled="",
                     read=lambda path: chapter.get(path.name))

    def test_a_settled_block_that_asks_a_model_through_a_verb(self):
        self.refused(SHORT + NOTE, "private stay", settled='To consult:\n  Ask the model "Hello" and let r (text) be the reply.\n'
                     "Whenever everything has settled:\n  Consult.\n")

    def test_the_program_waiting_while_a_strand_changes_things(self):
        self.refused("Meanwhile:\n  Every 1 second until Ann's visits is 3:\n    Add 1 to Ann's visits.\nWait for Ann's stay.\n",
                     "end of this sentence", "private stay")

    def test_a_change_only_private_data_decides(self):
        for body in (SHORT + NOTE, "For each patient whose stay is 1 second:\n  Set the patient's note to 1.\n",
                     "Try:\n  Set Ann's note to 1 / (Ann's stay / 1 second - 1).\nIf that fails:\n  Say \"no\".\n",
                     "To tidy:\n  If Ann's stay is 1 second:\n    Stop.\n  " + NOTE + "Tidy.\n",
                     "To tidy:\n  Let secret be Ann's stay.\n  If secret is 1 second:\n    " + NOTE + "Tidy.\n",
                     "To tidy a gap (time):\n  If the gap is 1 second:\n    " + NOTE + "Tidy Ann's stay.\n"):
            with self.subTest(body):
                self.refused(body)

    def test_a_turn_that_changes_something_in_every_case(self):
        tidy = "To tidy:\n  Add 1 to Ann's visits.\n  If Ann's stay is 1 second:\n    " + NOTE + "Tidy.\n"
        self.assertEqual(self.counted(ANN + SETTLED + tidy), [1, 1])

    def test_a_reaction_is_in_a_turn_that_has_changed_something(self):
        tidy = "To tidy:\n  If Ann's stay is 1 second:\n    " + NOTE
        react = "Whenever a patient's visits changes:\n  Tidy.\nAdd 1 to Ann's visits.\n"
        short, long = self.counted(ANN + SETTLED + tidy + react)
        self.assertEqual(short, long)
        self.refused(tidy + react + "Tidy.\n", "private stay")

    def test_what_tells_nothing_is_accepted(self):
        for body, times in ((SHORT + NOTE + SETTLED, 0), (SETTLED + "Wait for Ann's stay.\n" + NOTE, 1),
                            (SETTLED + "Suppose:\n  " + SHORT + "  " + NOTE, 0),
                            (SETTLED + "Meanwhile:\n  " + NOTE + "  Wait for Ann's stay.\nWait for 1 second.\n", 1),
                            ("Whenever everything has settled:\n  Say \"done\".\n  Set Ann's note to 1.\n" + SHORT + NOTE, 0)):
            with self.subTest(body):
                self.assertEqual(self.counted(ANN + body), [times, times])


if __name__ == "__main__":
    unittest.main()
