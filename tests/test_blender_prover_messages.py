import unittest

from englishscript import prove_source

BOX = ('A box has a load (number).\nA box\'s load is never more than 10.\nThere is a box called B whose load is 4.\n'
       'It is undecided how to work out the size (number) of a box:\n  By load, use the box\'s load.\n'
       '  By double, use the box\'s load * 2.\nUntil decided, if they disagree:\n  Set the box\'s load to 50.\n'
       'To grow a box:\n  If the size of the box is at least 1 and at most 4:\n    Say "big".\nGrow B.\n')

SHARE = ('A box has a load (number).\nThere is a box called B whose load is 4.\n'
         'It is undecided whether:\n  Doubles count.\nUntil decided:\n  Set the box\'s load to 50.\n'
         'To grow a box:\n  If doubles count:\n    Say "big".\nGrow B.\n'
         'To share a value (number):\n  This verb works only when the value is at most 10.\n  Say the value.\n'
         'Share B\'s load.\n')

PURSES = ('A purse has a tag (text).\nNo two purses may have the same tag.\n'
          'There is a purse called Red whose tag is "r".\nThere is a purse called Blue whose tag is "b".\n')


def results(source):
    return [result for result in prove_source(source)[0] if result.status != "holds"]


class ProofMessages(unittest.TestCase):
    def test_no_internal_names_for_the_steps_of_an_open_question(self):
        [found] = results(BOX)
        self.assertIn("is put back while a question is open, the box's load is 50", found.message)
        self.assertNotIn("\0", found.message)

    def test_a_refusal_after_an_open_question_names_its_line(self):
        [found] = results(SHARE)
        self.assertEqual(found.status, "unknown")
        self.assertEqual(found.line.text.strip(), "Share B's load.")

    def test_a_break_that_needs_a_timed_try_to_finish_is_not_claimed(self):
        [found] = results(PURSES + 'Try within 2 seconds:\n  Set Blue\'s tag to "q".\n  Wait for 5 seconds.\n'
                                   'If that fails:\n  Say "late".\nSet Red\'s tag to "q".\n')
        self.assertEqual(found.status, "unknown")
        self.assertIn("I can't tell", found.message)

    def test_a_timed_try_with_nothing_to_wait_for_still_breaks(self):
        [found] = results(PURSES + 'Try within 2 seconds:\n  Set Blue\'s tag to "q".\n'
                                   'If that fails:\n  Say "late".\nSet Red\'s tag to "q".\n')
        self.assertEqual(found.status, "fails")

    def test_one_break_is_said_once(self):
        found = results(PURSES + 'Ask "?" and let the word (text) be the reply.\nLet the step be 0.\n'
                                 'If the word is "y":\n  Set the step to 1.\nSet Red\'s tag to "b".\n')
        self.assertEqual(len(found), 1)


if __name__ == "__main__":
    unittest.main()
