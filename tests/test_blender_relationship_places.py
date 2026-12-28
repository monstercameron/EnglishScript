import unittest

from englishscript import EnglishError, compile_source

START = """A person has a size (number).
A gadget has an owner (person) and a keeper (person, if any).
A person owns a gadget when the person is the gadget's owner.
A person looks after a gadget when the person is the gadget's keeper.
There is a person called Amber whose size is 1.
There is a person called Birch whose size is 2.
There is a gadget called Coral whose owner is Amber.
There is a gadget called Dune whose owner is Birch and whose keeper is Amber.
"""


def said(source):
    out = []
    compile_source(source).run(out.append)
    return out


class RelationshipPlaces(unittest.TestCase):
    def refused(self, rest, *parts):
        with self.assertRaises(EnglishError) as caught:
            compile_source(START + rest)
        message = " ".join(caught.exception.render().split())
        for part in parts:
            self.assertIn(part, message)

    def test_wherever_a_condition_stands(self):
        for rest, expected in (
            ("Say whether Amber owns Coral.", ["yes"]),
            ("Say whether Birch owns Coral.", ["no"]),
            ("Say whether Amber does not look after Coral.", ["yes"]),
            ("Say whether Birch does not own Dune.", ["no"]),
            ('If Amber owns Coral, say "x".', ["x"]),
            ('If not (Amber owns Dune), say "x".', ["x"]),
            ('Say "{whether Amber looks after Dune}".', ["yes"]),
            ("Say the number of gadgets where Amber owns it.", ["1"]),
            ("Let mine be all gadgets Amber owns.\nSay the number of items in mine.", ["1"]),
            ("While Amber owns Coral:\n  Set Coral's owner to Birch.\n  Say \"moved\".", ["moved"]),
            ("A gadget is minded when its owner looks after it.\nSay whether Coral is minded.", ["no"]),
        ):
            with self.subTest(rest=rest):
                self.assertEqual(said(START + rest + "\n"), expected)

    def test_a_promise_may_say_it(self):
        check = ("To check a person with a gadget:\n  This verb works only when the person owns the gadget.\n"
                 '  Say "ok".\n')
        self.assertEqual(said(START + check + "Check Birch with Dune.\n"), ["ok"])
        self.refused(check + "Check Birch with Coral.\n", "Check works only when the person owns the gadget")
        swap = "To swap a gadget:\n  By the end, Birch owns the gadget.\n  Set the gadget's owner to {}.\nSwap Coral.\n"
        self.assertEqual(said(START + swap.format("Birch")), [])
        self.refused(swap.format("Amber"), "doesn't hold by the end")

    def test_the_wrong_kind_after_it(self):
        self.refused("Say whether Coral owns Amber.\n", '"owns" needs a gadget after it, and Amber is a person')

    def test_a_second_test_is_written_in_full(self):
        self.refused('If Amber owns Coral or Dune, say "x".\n', "in full")

    def test_a_name_that_reads_like_the_relationship(self):
        self.refused("Let Amber owns Coral be no.\nSay whether Amber owns Coral.\n", "also a named thing or value")


class LongerNames(unittest.TestCase):
    def test_a_variable_that_begins_with_the_name_of_a_thing(self):
        self.assertEqual(said(
            "A worker has a rank (number).\nThere is a worker called Salary whose rank is 4.\nLet salary total be 7.\n"
            "Say salary total + 1.\nSay Salary's rank.\n"), ["8", "4"])

    def test_a_variable_that_begins_with_a_choice(self):
        self.assertEqual(said(
            "A mood is one of calm or wild.\nLet the feel (mood) be calm.\nLet calm water be 3.\nSay calm water.\n"
            "Say the feel.\n"), ["3", "calm"])

    def test_a_thing_named_like_its_historical_property(self):
        self.assertEqual(said(
            "A worker has a historical salary (number).\nThere is a worker called Salary whose salary is 0.\n"
            "Set Salary's salary to 80, effective on the date \"2025-01-01\", recorded on the date \"2025-01-01\".\n"
            "Say Salary's salary as of the date \"2025-01-05\".\n"), ["80"])


class FindLimits(unittest.TestCase):
    def test_a_limit_under_for_each_is_known_afterwards(self):
        source = """A crate has a weight (number).
There is a crate called Amber whose weight is 3.
There is a crate called Birch whose weight is 5.
Find a load (whole number between 0 and 10) where:
  {}
Maximize load.
If none exists:
  Fail because "No plan.".
In every case, load is at most {}.
Say load.
"""
        for limit in ("For each step in (a list of 1 and 2):\n    load is at most 6 - step.",
                      "For each crate in all crates:\n    load is at most crate's weight + 1."):
            with self.subTest(limit=limit):
                self.assertEqual(said(source.format(limit, 4)), ["4"])
                with self.assertRaises(EnglishError):
                    compile_source(source.format(limit, 3))


class EventRoles(unittest.TestCase):
    EVENT = """A visit event is called visited with {} (text).
The visit history is complete.
Record a visit with identity "v1", event time "2026-01-01T10:00:00Z", sequence 1, {} "Alex".
Say how many visit occurrences match {} "Alex".
"""

    def test_a_role_of_two_words(self):
        self.assertEqual(said(self.EVENT.replace("{}", "first guest")), ["1"])

    def test_a_role_named_like_what_is_recorded(self):
        with self.assertRaisesRegex(EnglishError, "recorded with its own event date"):
            compile_source(self.EVENT.replace("{}", "event date"))


if __name__ == "__main__":
    unittest.main()
