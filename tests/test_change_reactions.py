import unittest

from englishscript import EnglishError, compile_source, prove_source

KNIGHTS = '''A knight has a purse (money) and a motto (text, if any).
There is a knight called Robin whose purse is $5.
There is a knight called Gawain whose purse is $5.
'''


class ChangeReactionTests(unittest.TestCase):
    def said(self, body):
        output = []
        compile_source(KNIGHTS + body).run(out=output.append)
        return output

    def test_any_change_of_a_property_sets_the_reaction_off(self):
        self.assertEqual(self.said('''Whenever a knight's purse changes:
  Say "{the knight} has {its purse}".
Add $5 to Robin's purse.
Set Robin's purse to $10.
Subtract $1 from Gawain's purse.
Set Gawain's motto to "Onward".
'''), ["Robin has $10", "Gawain has $4"])

    def test_one_thing_and_a_missing_value_can_be_watched(self):
        self.assertEqual(self.said('''Whenever Robin's motto changes:
  Say (Robin's motto or else "none").
Set Gawain's motto to "Onward".
Set Robin's motto to "Onward".
Set Robin's motto to nothing.
'''), ["Onward", "none"])

    def test_a_failed_try_undoes_the_reaction_too(self):
        self.assertEqual(self.said('''Whenever Robin's purse changes:
  Add $1 to Gawain's purse.
Try:
  Add $5 to Robin's purse.
  Fail because "no".
If that fails:
  Say Robin's purse.
  Say Gawain's purse.
'''), ["$5", "$5"])

    def test_a_pause_waits_for_the_last_change(self):
        source = KNIGHTS + '''Whenever a knight's purse changes, after 1 second of stillness, stopping any earlier run:
  Say "{the knight} has {its purse}".
Add $1 to Robin's purse.
Add $1 to Robin's purse.
Wait for 2 seconds.
'''
        output = []
        compile_source(source).run(out=output.append)
        self.assertEqual(output, ["Robin has $7"])

    def test_the_prover_expects_the_reaction(self):
        results = prove_source('''A knight has a purse (money) and a motto (text).
There is a knight called Robin whose purse is $5 and whose motto is "Onward".
Whenever a knight's purse changes:
  Set the knight's motto to "Rich".
Set Robin's purse to $10.
In every case, Robin's motto is "Onward".
''')[0]
        self.assertNotEqual(results[0].status, "holds")

    def test_becomes_explains_how_to_watch_a_plain_property(self):
        with self.assertRaises(EnglishError) as caught:
            compile_source(KNIGHTS + 'Whenever a knight\'s purse becomes $5:\n  Say "x".\n')
        self.assertIn("purse changes", caught.exception.hint)

    def test_only_a_change_of_the_watched_property_counts_against_a_promise(self):
        verb = """Let the count be 0.
Whenever a knight's motto changes:
  Add 1 to the count.
To pay a knight:
  This verb changes only the knight's purse.
  Add $1 to the knight's purse.
"""
        self.assertEqual(self.said(verb + "Pay Robin.\nSay the count.\n"), ["0"])
        with self.assertRaisesRegex(EnglishError, 'breaks "This verb changes only" in "pay"'):
            compile_source(KNIGHTS + verb.replace("a knight's motto changes", "a knight's purse changes"))


if __name__ == "__main__":
    unittest.main()
