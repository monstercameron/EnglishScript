"""A "Whenever" runs where what it watches lives, so it may use what may never leave that place, and nothing more."""

import unittest

from englishscript import EnglishError, compile_source
from englishscript._location_build import build_places

WORLD = '''A lot has a price (number) and a note (text).
A lot lives on the server.
There is a lot called Clock whose price is 5 and whose note is "".
A bidder has a limit (number) and some outbids (number).
A bidder may never leave the server.
There is a bidder called Ann whose limit is 7 and whose outbids is 0.
There is a bidder called Bob whose limit is 8 and whose outbids is 0.
'''

RAISE = '''To raise:
  On the customer device:
    Try:
      On the server:
        Add 5 to Clock's price.
    If that fails because of a network outage:
      Say "off".

Raise.
'''


def said(source):
    lines = []
    compile_source(source).run(out=lines.append, simulated=True)
    return lines


class Allowed(unittest.TestCase):
    def test_a_verb_that_uses_them_is_called_at_their_place(self):
        source = WORLD + ('To note a bidder (bidder):\n  Add 1 to the bidder\'s outbids.\n'
                          'Whenever Clock\'s price changes:\n  Note Ann.\n') + RAISE
        self.assertEqual(said(source + 'Say "{Clock\'s price}".\n'), ["10"])
        for path, data in build_places(source).files.items():
            if path.startswith("customer_device") and path.endswith(".english"):
                self.assertNotIn("Ann", data.decode())

    def test_their_own_count_changes_when_their_value_does(self):
        source = WORLD + ('Whenever Ann\'s limit changes:\n  Add 1 to Ann\'s outbids.\n'
                          'To cut:\n  On the server:\n    Set Ann\'s limit to Bob\'s limit.\n'
                          'Try:\n  Cut.\nIf that fails because of a network outage:\n  Say "off".\n')
        self.assertEqual(said(source), [])


class Refused(unittest.TestCase):
    def refused(self, reaction, words):
        with self.assertRaises(EnglishError) as caught:
            compile_source(WORLD + reaction + RAISE)
        self.assertIn(words, caught.exception.message)

    def test_what_a_reaction_sends_or_stores(self):
        for body in ('Say Ann\'s limit.', 'Write "{Ann\'s limit}" to the file "x.txt".',
                     'Set Clock\'s note to "{Ann\'s limit}".',
                     'If Ann\'s limit is less than Clock\'s price:\n    Set Clock\'s note to "over".',
                     'If Ann\'s limit is less than Clock\'s price:\n    Fail because "over".'):
            with self.subTest(body):
                self.refused(f"Whenever Clock's price changes:\n  {body}\n", "may never leave")

    def test_a_change_of_their_value_is_as_hidden_as_the_value(self):
        for trigger in ("Ann's limit changes", "a bidder's limit changes", "Ann's limit becomes more than 8"):
            for body in ('Add 1 to Clock\'s price.', 'Say "changed".'):
                with self.subTest(trigger=trigger, body=body):
                    self.refused(f"Whenever {trigger}:\n  {body}\n", "may never leave")


if __name__ == "__main__":
    unittest.main()
