"""Who may do what holds at the place that does it, whatever else that place needs."""

import unittest

from englishscript import EnglishError
from englishscript._location_build import build_places
from tests.test_blender_place_problems import asked, served, whole

STORE = '''A person has some errands (number).
A guest has some errands (number).
A keeper is a kind of person.
A shed has a stock (number).
A shed lives on the server.
There is a shed called Barn whose stock is 9.
There is a keeper called Wren whose errands is 0.
There is a person called Moss whose errands is 0.
There is a guest called Zed whose errands is 0.

To hand out an amount (number):
  Subtract the amount from Barn's stock.

Only a keeper may hand out.
Anyone who reaches the server may act there.

To go:
HEAD  Let seen be 0.
  On the phone:
    Try:
      On the server:
BODY
        Set seen to Barn's stock.
    If that fails because of an unauthorized action:
      Say the problem.
    If that fails because of a network outage:
      Say "outage".
  Say seen.

'''


def store(body, head="", begins="Go.\n"):
    return STORE.replace("BODY", body).replace("HEAD", head) + begins


def acting(someone):
    return f"        Acting as {someone}:\n          Hand out 1."


class Permissions(unittest.TestCase):
    def test_each_actor_may_do_there_what_it_may_do_in_the_whole_program(self):
        for someone, said in (("Wren", ["8"]), ("Moss", ["Moss is not allowed to hand out.", "0"]),
                              ("Zed", ["Zed is not allowed to hand out.", "0"])):
            source = store(acting(someone))
            with self.subTest(someone), served(source) as (folder, address, _):
                self.assertEqual(asked(folder, address), said)
                self.assertEqual(whole(source), said)

    def test_a_place_that_never_does_it_builds_without_the_permission(self):
        files = build_places(store(acting("Wren"), begins='To tell:\n  Say "hello".\nOnly a keeper may tell.\n'
                                                          'Acting as Wren:\n  Tell.\nGo.\n')).files
        phone, server = (files[f"{place}/program.english"].decode() for place in ("phone", "server"))
        self.assertIn("Only a keeper may hand out.", server)
        self.assertNotIn("may tell", server)
        self.assertIn("Only a keeper may tell.", phone)
        self.assertNotIn("may hand out", phone)

    def test_who_is_acting_is_not_taken_from_a_request(self):
        source = store("        Hand out 1.", "  This verb needs an actor.\n", "Acting as Wren:\n  Go.\n")
        self.assertEqual(whole(source), ["8"])
        with self.assertRaises(EnglishError) as raised:
            build_places(source)
        self.assertEqual(raised.exception.message, '"hand out" needs to know who is acting, and that isn\'t sent from the '
                                                   "phone to the server: a request could claim to come from anyone.")
        self.assertEqual(raised.exception.line.text.strip(), "Hand out 1.")


if __name__ == "__main__":
    unittest.main()
