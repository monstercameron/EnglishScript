"""A limit on what is charged stays where its sentence runs, and a permission left out of every part is reported."""

import unittest

from englishscript import EnglishError
from englishscript._location_build import build_places

CLERKS = '''A clerk has a desk (number).
A clerk lives on the server.
There is a clerk called Bob whose desk is 2.
To pay:
  This verb spends $40.
  Add 1 to Bob's desk.
'''
GO = '''
To go:
  On the customer device:
    Try:
      On the server:
BODY    If that fails because of a network outage:
      Say "offline".

'''


def program(body, after="Go.\n"):
    return CLERKS + GO.replace("BODY", "".join(f"        {line}\n" for line in body)) + after


class PlaceLimits(unittest.TestCase):
    def refused(self, source):
        with self.assertRaises(EnglishError) as raised:
            build_places(source)
        self.assertIn('limits what is charged and "pay" declares a charge', raised.exception.message)

    def test_an_allowance_around_a_crossing_that_charges_stops_the_build(self):
        self.refused(program(["Pay."], "Within an allowance of $50:\n  Go.\n  Go.\n"))

    def test_an_allowance_around_the_crossing_block_stops_the_build(self):
        self.refused(CLERKS + '''
To go:
  On the customer device:
    Within an allowance of $50:
      Try:
        On the server:
          Pay.
      If that fails because of a network outage:
        Say "offline".

Go.
''')

    def test_an_authorized_limit_with_a_crossing_that_charges_stops_the_build(self):
        people = '''A person is a kind of thing.
There is a person called Alice.
There is a person called Helper.
Alice may pay.
'''
        granted = "Authorize Helper on behalf of Alice to pay up to $50 until tomorrow.\nGo.\n"
        self.refused(people + program(["Acting as Helper:", "  Pay."], granted))

    def test_an_allowance_inside_the_far_side_still_builds(self):
        built = build_places(program(["Within an allowance of $50:", "  Pay."]))
        self.assertIn(b"Within an allowance of $50", built.files["server/program.english"])

    def test_an_allowance_around_no_charge_still_builds(self):
        build_places(program(["Add 1 to Bob's desk."], "Within an allowance of $50:\n  Go.\n"))

    def test_a_permission_left_out_is_reported(self):
        source = '''A manager is a kind of thing.
There is a manager called Boss.
To adjust:
  Set Bob's desk to 5.
Only a manager may adjust.
To wave:
  Say "hello".
Only a manager may wave.
'''
        built = build_places(CLERKS + source + GO.replace("BODY", "        Add 1 to Bob's desk.\n") + "Go.\n")
        self.assertTrue(any('"Only a manager may wave."' in note for note in built.notes), built.notes)
        self.assertIn(b"Only a manager may adjust.", built.files["server/program.english"])


if __name__ == "__main__":
    unittest.main()
