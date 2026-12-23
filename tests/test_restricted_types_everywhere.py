"""A named restricted type works wherever the plain type it is made from works."""
import unittest

from englishscript import EnglishError, compile_source
from englishscript.libraries import page

TYPES = '''A tally is a whole number between 0 and 1000.
A label is text that is never empty.
'''


class RestrictedTypes(unittest.TestCase):
    def said(self, source):
        out = []
        compile_source(TYPES + source).run(out.append)
        return out

    def refusal(self, source):
        with self.assertRaises(EnglishError) as caught:
            compile_source(TYPES + source)
        return caught.exception.message

    def test_repeating(self):
        self.assertEqual(self.said('To cheer for a size (tally):\n  Repeat the size times:\n    Say "Hurrah".\n'
                                   "Cheer for 2.\n"), ["Hurrah", "Hurrah"])

    def test_going_through_things_in_order(self):
        source = '''A runner has a team (label).
There is a runner called Ada whose team is "Red".
There is a runner called Bo whose team is "Blue".
Let ranking be runners in order of team.
For each entrant in ranking:
  Say the entrant's name.
'''
        self.assertEqual(self.said(source), ["Bo", "Ada"])

    def test_keeping_a_page_in_order(self):
        source = """Use the page library.
A runner has a score (tally).
There is a runner called Ada whose score is 3.
There is a runner called Bo whose score is 9.
There is a panel called Board.
Inside Board:
  Keep a note for each runner in reverse order of score:
    wording is runner's name.
"""
        world = compile_source(source.replace("library.\n", "library.\n" + TYPES)).run(lambda text: None)
        texts = [n.textContent for n in page._state(world)["backend"].document.root.children[0].children[1].children]
        self.assertEqual(texts, ["Bo", "Ada"])

    def test_grouped_choices(self):
        source = '''Let mood (label) be "calm".
If mood is one of "calm" or "happy":
  Say "Good".
'''
        self.assertEqual(self.said(source), ["Good"])

    def test_fact_tables(self):
        table = '''The fares give a cost (tally) for a zone (label):
  "inner" gives 3.
  "outer" gives %s.
'''
        self.assertEqual(self.said(table % 7 + 'Say the cost of the fares for "outer".\n'), ["7"])
        self.assertIn("does not fit a tally", self.refusal(table % 7000))

    def test_relations(self):
        source = '''A clinician has some skills (set of text).
A clinician (c) can cover a specialty (label) when the specialty is in c's skills.
There is a clinician called Lin.
Add "ICU" to Lin's skills.
Say whether Lin can cover "ICU".
'''
        self.assertEqual(self.said(source), ["yes"])
        self.assertIn("does not fit a label", self.refusal(source.replace('cover "ICU"', 'cover ""')))

    def test_changing_the_shape_of_things_while_running(self):
        source = '''An account has a balance (money).
There is an account called Main whose balance is $150.
A revision called tier field for account:
  Add a tier (label) starting as %s.
Install tier field.
Say Main's tier.
'''
        self.assertEqual(self.said(source % '"vip"'), ["vip"])
        self.assertIn("does not fit a label", self.refusal(source % '""'))

    def test_promises_about_starting_values(self):
        source = '''A plan has a storage limit (tally).
A plan starts with a storage limit of %s.
A plan's storage limit is provably never less than 1.
There is a plan called Gold.
Say Gold's storage limit.
'''
        self.assertEqual(self.said(source % 10), ["10"])
        self.assertIn("never less than 1", self.refusal(source % 0))


if __name__ == "__main__":
    unittest.main()
