"""What a history rule has learned from an applied change is never forgotten, and what it learned from a dropped
change is: through a "Try:" that waits, a race, and a restored snapshot."""

import unittest

from englishscript import EnglishError, compile_source

ORDER = '''An order has a total (number).
There is an order called First whose total is 20.
'''
NEVER = "An order's total may never increase.\n"
ONCE = '''An order can be shipped.
An order can be cancelled.
Once an order is shipped, it may never become cancelled.
'''
BOOK = '''An entry has a permanent sequence (number).
A book has a needs (number) and some entries (append-only list of entries, unique by sequence).
There is an entry called First whose sequence is 1.
There is an entry called Second whose sequence is 2.
There is a book called Ledger whose needs is 1.
To file both:
  Add First to Ledger's entries.
  Add Second to Ledger's entries.
'''
FILED = "Say the number of items in Ledger's entries.\n"


def tried(*body):
    return ("Meanwhile:\n  Wait for 2 seconds.\nTry:\n" + "".join("  " + line + "\n" for line in body)
            + 'If that fails:\n  Say "failed".\n')


def ran(source):
    out = []
    compile_source("Use structured English.\n" + source).run(out=out.append, simulated=True)
    return out


class Refusals(unittest.TestCase):
    def refused(self, source, rule="may never", said=()):
        out = []
        with self.assertRaisesRegex(EnglishError, rule):
            compile_source("Use structured English.\n" + source).run(out=out.append, simulated=True)
        self.assertEqual(out, list(said))


class ATryThatWaits(Refusals):
    def test_it_remembers_across_a_wait(self):
        said = ran(ORDER + NEVER + tried("Set First's total to 5.", "Wait for 1 second.", "Set First's total to 15.")
                   + "Say First's total.\n")
        self.assertEqual(said, ["failed", "20"])
        said = ran(ORDER + ONCE + tried("Now First is shipped.", "Wait for 1 second.", "Now First is not shipped.",
                                        "Wait for 1 second.", "Now First is cancelled.")
                   + "Say whether First is cancelled.\n")
        self.assertEqual(said, ["failed", "no"])

    def test_what_it_applied_is_remembered_afterwards(self):
        self.refused(ORDER + NEVER + tried("Set First's total to 5.", "Wait for 1 second.") + "Set First's total to 15.\n")
        self.refused(ORDER + ONCE + tried("Now First is shipped.", "Wait for 1 second.", "Now First is not shipped.")
                     + "Now First is cancelled.\n")

    def test_what_it_dropped_is_forgotten(self):
        said = ran(ORDER + NEVER + tried("Set First's total to 5.", "Wait for 1 second.", 'Fail because "no".')
                   + "Set First's total to 15.\nSay First's total.\n")
        self.assertEqual(said, ["failed", "15"])

    def test_a_race_winner_is_remembered(self):
        self.refused(ORDER + ONCE + "Meanwhile:\n  Wait for 2 seconds.\nWhichever succeeds first:\n  Now First is shipped.\n"
                     "  Now First is not shipped.\n  Wait for 3 seconds.\nNow First is cancelled.\n")

    def test_valid_adds_one_at_a_time_are_kept(self):
        for block in ("Whichever succeeds first:\n  File both.\n  Wait for 3 seconds.\n",
                      tried("File both.", "Wait for 1 second."),
                      tried("Try:", "  File both.", "  Wait for 1 second.", "If that fails:", '  Say "inner".')):
            with self.subTest(block=block):
                self.assertEqual(ran(BOOK + block + FILED), ["2"])

    def test_an_item_cannot_be_swapped_out_after_a_wait(self):
        said = ran(BOOK + "Add First to Ledger's entries.\n"
                   + tried("Wait for 1 second.", "Set Ledger's entries to a list of Second.") + FILED)
        self.assertEqual(said, ["failed", "1"])


class ARestoredSnapshot(Refusals):
    SAVED = "Let saved be a snapshot of the world.\n"

    def test_it_obeys_the_rules_and_leaves_the_world_as_it_was(self):
        self.refused(ORDER + NEVER + self.SAVED + "Set First's total to 5.\nRestore the world to saved.\n",
                     "Restoring this snapshot would break a rule")
        said = ran(ORDER + NEVER + self.SAVED + "Set First's total to 5.\nTry:\n  Restore the world to saved.\n"
                   'If that fails:\n  Say "refused".\nSay First\'s total.\n')
        self.assertEqual(said, ["refused", "5"])
        self.refused(BOOK + self.SAVED + "Add First to Ledger's entries.\nRestore the world to saved.\n",
                     "Restoring this snapshot would break a rule")

    def test_it_does_not_let_a_later_change_past_them(self):
        self.refused(ORDER + ONCE + self.SAVED + "Now First is shipped.\nRestore the world to saved.\n"
                     "Now First is cancelled.\n")

    def test_one_that_keeps_the_rules_is_made(self):
        said = ran(ORDER + NEVER + "Set First's total to 10.\n" + self.SAVED
                   + "Restore the world to saved.\nSet First's total to 5.\nSay First's total.\n")
        self.assertEqual(said, ["5"])


if __name__ == "__main__":
    unittest.main()
