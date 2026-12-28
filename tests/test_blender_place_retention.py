"""A place's part can't yet keep the promise to forget, so such a program is not built into parts."""

import unittest

from englishscript import EnglishError, compile_source
from englishscript._location_build import build_places

PROGRAM = '''A clerk has a desk (number) and NOTE (text, if any)EXPIRY.
A clerk lives on the server.
There is a clerk called Bob whose desk is 2 and whose note is "private".

To tidy a quantity (number):
  On the customer device:
    Try:
      On the server:
        Add the quantity to Bob's desk.
    If that fails because of a network outage:
      Say "offline".

Tidy 1.
'''
HEADERS = ("", "Use structured English.\n")


def program(header, note="a forgettable note", expiry=""):
    return header + PROGRAM.replace("NOTE", note).replace("EXPIRY", expiry)


class PlaceRetention(unittest.TestCase):
    def test_a_forgettable_or_expiring_property_stops_the_build(self):
        for header in HEADERS:
            for how, note, expiry in (("forgettable", "a forgettable note", ""),
                                      ("expiring", "a forgettable note", ", expiring after 5 minutes")):
                with self.subTest(header=header, how=how), self.assertRaises(EnglishError) as raised:
                    build_places(program(header, note, expiry))
                self.assertIn(f"a clerk's note is {how}", raised.exception.message)

    def test_the_program_still_runs_whole(self):
        for header in HEADERS:
            out = []
            compile_source(program(header) + "Say Bob's desk.\n").run(out=out.append)
            self.assertEqual(out, ["3"])

    def test_without_such_a_property_it_still_builds(self):
        for header in HEADERS:
            with self.subTest(header=header):
                built = build_places(program(header, note="a note"))
                self.assertIn("server/program.english", built.files)


if __name__ == "__main__":
    unittest.main()
