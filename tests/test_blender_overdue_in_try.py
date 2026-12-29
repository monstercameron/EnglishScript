"""A deadline that passes while a "Try" waits is the clock's doing, not the block's: it stays when the block fails,
and the same way whether or not an unrelated strand is waiting."""

import unittest

from englishscript import compile_source

HEAD = '''A party has a title (text) and a late (number).
There is a party called Store whose title is "Shop" and whose late is 0.
There is a party called Alice whose title is "Alice" and whose late is 0.
Whenever an obligation becomes overdue:
  Say "due".
  Add 1 to Store's late.
Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.
'''
ELSEWHERE = "Meanwhile:\n  Wait for 90 seconds.\n"
AFTER = '''Say Store's late.
Say commitment's status.
Wait for 5 seconds.
Say Store's late.
'''


def tried(*body):
    return ("Try:\n" + "".join("  " + line + "\n" for line in body) + '  Fail because "again".\n'
            'If that fails:\n  Say "failed".\n')


def said(source):
    out = []
    compile_source(source).run(out=out.append, simulated=True, seed=1)
    return out


class OverdueWhileATryWaits(unittest.TestCase):
    def test_it_stays_overdue_with_and_without_another_strand(self):
        for body in (("Wait for 5 seconds.",), ("Wait for 5 seconds.", "Wait for 1 second.")):
            for elsewhere in ("", ELSEWHERE):
                with self.subTest(body=body, elsewhere=elsewhere):
                    self.assertEqual(said(HEAD + elsewhere + tried(*body) + AFTER),
                                     ["due", "failed", "1", "overdue", "1"])

    def test_the_block_s_own_changes_are_still_dropped(self):
        for elsewhere in ("", ELSEWHERE):
            with self.subTest(elsewhere=elsewhere):
                body = tried("Add 10 to Store's late.", "Wait for 5 seconds.")
                self.assertEqual(said(HEAD + elsewhere + body + AFTER), ["due", "failed", "1", "overdue", "1"])

    def test_an_obligation_the_block_makes_goes_with_it(self):
        head = HEAD.replace("Record that Store owes Alice a delivery within 2 seconds and let commitment be the obligation.\n", "")
        body = tried("Record that Store owes Alice a delivery within 2 seconds.", "Wait for 5 seconds.")
        for elsewhere in ("", ELSEWHERE):
            with self.subTest(elsewhere=elsewhere):
                self.assertEqual(said(head + elsewhere + body + "Wait for 5 seconds.\nSay Store's late.\n")[-2:],
                                 ["failed", "0"])


if __name__ == "__main__":
    unittest.main()
