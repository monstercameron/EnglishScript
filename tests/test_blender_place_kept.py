"""What a served place keeps, and what it reacts to, is up to date after each request."""

import unittest

from englishscript import EnglishError
from englishscript._location_build import build_places
from tests.test_blender_place_problems import asked, served, whole

BOX = '''A till has a sum (number) and a double (number).
A till can be full.
A till lives on the server.
There is a till called Box whose sum is 1 and whose double is 0.
There is a till called Log whose sum is 0 and whose double is 0.
Keep Box's double as Box's sum * 2.
Keep Box full when Box's sum is more than 2.
Whenever Box becomes full:
  Add 10 to Log's sum.

To put an amount (number):
  On the phone:
    Try:
      On the server:
        Add the amount to Box's sum.
    If that fails because of a network outage:
      Say "out".

To look:
  Let seen be 0.
  Let logged be 0.
  On the phone:
    Try:
      On the server:
        Set seen to Box's double.
        Set logged to Log's sum.
    If that fails because of a network outage:
      Say "out".
  Say "{seen} {logged}".

'''
CALLS = "Look.\nPut 1.\nLook.\nPut 1.\nLook.\n"


class Kept(unittest.TestCase):
    def test_kept_values_and_their_reactions(self):
        source = BOX + CALLS
        with served(source) as (folder, address, _):
            self.assertEqual(asked(folder, address), ["2 0", "4 0", "6 10"])
        self.assertEqual(whole(source), ["2 0", "4 0", "6 10"])

    def test_a_block_for_when_everything_has_settled_is_refused(self):
        for body in ("Add 1 to Log's sum.", 'Say "settled".'):
            with self.subTest(body), self.assertRaisesRegex(EnglishError, "no single place can tell"):
                build_places(BOX + f"Whenever everything has settled:\n  {body}\n" + CALLS)


if __name__ == "__main__":
    unittest.main()
