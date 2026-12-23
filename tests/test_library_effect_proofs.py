import unittest

from englishscript import prove_source

TRIP = """A trip has a distance (number).
A trip's distance is never less than 0.
There is a trip called Tour whose distance is 5.
"""
PAGE = "Use the page library.\n" + TRIP
PANEL = 'There is a panel called Side.\nThere is a note called Info whose wording is "a".\n'


def proved(source):
    _, rules, _ = prove_source(source)
    return any("trip" in rule or "pair" in rule for rule in rules)


class LibraryEffectProofTests(unittest.TestCase):
    def test_a_page_sentence_leaves_other_rules_settled(self):
        for sentence in (
            'Title the page "Walk".', 'Describe the page as "A walk".', 'Remember "x" under "a".', 'Forget "a".',
            'Go to "/map".', "Every picture is captioned or decorative.", 'Download "x" as "y.txt".',
        ):
            with self.subTest(sentence):
                self.assertTrue(proved(PAGE + sentence + "\nAdd 3 to Tour's distance.\n"))

    def test_what_a_library_sets_off_is_still_counted(self):
        moved = PAGE + """There is a router called Road.
Whenever Road is changed:
  Subtract 9 from Tour's distance.
Go to "/x".
"""
        settled = PAGE + """Whenever everything has settled:
  Subtract 9 from Tour's distance.
Remember "x" under "a".
"""
        self.assertFalse(proved(moved))
        self.assertFalse(proved(settled))

    def test_only_rules_that_unfollowed_sentences_could_break_are_unsettled(self):
        reading = "  Say the control's panel's title.\n"
        verb = 'There is a button called Go whose label is "Go".\nTo look at a control (button):\n'
        self.assertTrue(proved(PAGE + verb + reading + "Look at Go.\n"))
        for change in (
            "  Subtract 9 from Tour's distance.\n",
            "  For each trip:\n    Subtract 9 from the trip's distance.\n",
            "  There is a new trip whose distance is -4.\n",
        ):
            with self.subTest(change):
                self.assertFalse(proved(PAGE + verb + reading + change + "Look at Go.\n"))

    def test_a_change_inside_a_verb_used_there_is_counted(self):
        self.assertFalse(proved(PAGE + PANEL + """To cut a trip:
  Subtract 9 from the trip's distance.
To hurt a trip:
  Mount "Say 1." into Side.
  Cut the trip.
Hurt Tour.
"""))

    def test_a_request_to_the_web_changes_only_what_it_reads(self):
        web = "Use the web library.\n" + TRIP + "To fetch:\n"
        number = '  Ask the web for "https://example.com/a" and let the tally (number) be the reply.\n'
        thing = '  Ask the web for "https://example.com/a" and let the other (trip) be the reply.\n'
        self.assertTrue(proved(web + number + "  Say the tally.\nFetch.\n"))
        self.assertFalse(proved(web + number + "  Subtract the tally from Tour's distance.\nFetch.\n"))
        self.assertFalse(proved(web + thing + "  Say the other's distance.\nFetch.\n"))

    def test_divisible_by_a_written_number_is_followed(self):
        pair = "A pair has a size (number).\nA pair's size is always divisible by 2.\nThere is a pair called Duo whose size is 4.\n"
        self.assertTrue(proved(pair + "Add 2 to Duo's size.\n"))
        self.assertFalse(proved(pair + "Add 1 to Duo's size.\n"))
        self.assertFalse(proved(pair + "To grow a pair by an amount (number):\n  Add the amount to the pair's size.\nGrow Duo by 2.\n"))


if __name__ == "__main__":
    unittest.main()
