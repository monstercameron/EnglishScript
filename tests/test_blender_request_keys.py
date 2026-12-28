"""The key of a request is sent to the other place, so private data can't be one."""

import unittest

from englishscript import EnglishError, compile_source
from englishscript._location_build import build_places

PEOPLE = '''A wallet has a private word (text) and a label (text).
A wallet lives on the customer device.
There is a wallet called Mine whose word is "swordfish" and whose label is "blue".
A clerk has a count (number).
A clerk lives on the server.
There is a clerk called Bob whose count is 0.
'''


def sends(key, before=""):
    return PEOPLE + f'''To go:
  On the customer device:
{before}    Try:
      On the server, keyed by {key}:
        Add 1 to Bob's count.
    If that fails because of a network outage:
      Say "offline".

Go.
'''


ROLE = PEOPLE + '''To charge a key (text):
  On the customer device:
    Try:
      On the server, keyed by the key:
        Add 1 to Bob's count.
    If that fails because of a network outage:
      Say "offline".

'''


class RequestKeys(unittest.TestCase):
    def refused(self, source):
        for build in (compile_source, build_places):
            with self.subTest(build=build.__name__), self.assertRaises(EnglishError) as raised:
                build(source)
            self.assertIn("private", raised.exception.message)

    def test_a_private_value_is_not_a_key(self):
        self.refused(sends("Mine's word"))

    def test_text_that_holds_a_private_value_is_not_a_key(self):
        self.refused(sends('"pay {Mine\'s word}"'))

    def test_a_private_value_handed_to_a_verb_is_not_its_key(self):
        self.refused(ROLE + "Charge Mine's word.\n")

    def test_a_key_chosen_under_a_private_check_is_not_sent(self):
        self.refused(sends("code", '    Let code be "a".\n    If Mine\'s word is "swordfish":\n      Set code to "b".\n'))

    def test_what_is_not_private_is_a_key(self):
        for source in (sends('"order-42"'), sends("Mine's label"), ROLE + 'Charge "order-42".\n'):
            said = []
            compile_source(source).run(out=said.append)
            self.assertEqual(said, [])
            build_places(source)


if __name__ == "__main__":
    unittest.main()
