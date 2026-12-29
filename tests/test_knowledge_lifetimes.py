import unittest

from englishscript import EnglishError, compile_source, prove_source


CUSTOMERS = '''A customer has a debt status (known yes or no), considered current for 30 days, and an age (known number).
There is a customer called Ann whose debt status is known no from "first report" and whose age is known 40 from "form".
There is a customer called Bob whose debt status is unknown and whose age is unknown.
'''


class KnowledgeLifetimeTests(unittest.TestCase):
    def run_source(self, source):
        output = []
        compile_source(CUSTOMERS + source).run(output.append, testing=True)
        return output

    def test_a_property_gives_its_lifetime_to_values_that_state_none(self):
        self.assertEqual(self.run_source('''Wait for 29 days.
If Ann's debt status is current:
  Say "current".
Wait for 1 day.
If Ann's debt status is stale:
  Say "stale".
If Ann's age is current:
  Say "age is still current".
'''), ["current", "stale", "age is still current"])

    def test_a_stated_lifetime_wins(self):
        self.assertEqual(self.run_source('''Set Ann's debt status to known yes from "second report" for 1 day.
Wait for 2 days.
If Ann's debt status is stale:
  Say "stale".
'''), ["stale"])

    def test_a_value_kept_from_a_variable_takes_the_lifetime(self):
        source = '''Let found be known yes from "second report".
Set Bob's debt status to found.
Wait for 31 days.
If Bob's debt status is stale:
  Say "stale".
If found is current:
  Say "found is current".
'''
        self.assertEqual(self.run_source(source), ["stale", "found is current"])

    def test_the_lifetime_is_not_assumed_for_a_value_the_prover_cannot_see(self):
        promise = "In every case, Bob's debt status is current."
        results, _, _ = prove_source(CUSTOMERS + '''Let found be known yes from "second report".
Set Bob's debt status to found.
''' + promise + "\n")
        self.assertNotIn("holds", [result.status for result in results if result.line.text == promise])

    def test_a_reaction_watches_every_thing_of_a_kind(self):
        self.assertEqual(self.run_source('''Whenever a customer's debt status is no longer current:
  Say "Refresh {the customer's name}".
Set Bob's debt status to known yes from "report" for 10 days.
Wait for 12 days.
Set Ann's debt status to known no from "second report".
Wait for 20 days.
Say "day 32".
Wait for 11 days.
'''), ["Refresh Bob", "day 32", "Refresh Ann"])

    def test_a_reaction_can_watch_one_named_thing(self):
        self.assertEqual(self.run_source('''Whenever Ann's debt status is no longer current:
  Say "Refresh Ann".
Set Bob's debt status to known yes from "report" for 1 day.
Wait for 31 days.
'''), ["Refresh Ann"])

    def test_a_removed_thing_is_not_reported(self):
        self.assertEqual(self.run_source('''Whenever a customer's debt status is no longer current:
  Say "Refresh {the customer's name}".
Remove Ann.
Wait for 31 days.
'''), [])

    def test_only_knowledge_goes_out_of_date(self):
        for source, message in (
                ("A box has a width (number), considered current for 3 days.\n", 'Only a "known" property'),
                ("A box has a width (number).\nWhenever a box's width is no longer current:\n  Say 1.\n", "not knowledge"),
                ("Whenever the moon is no longer current:\n  Say 1.\n", "comes knowledge")):
            with self.subTest(source=source), self.assertRaisesRegex(EnglishError, message):
                compile_source(source)


if __name__ == "__main__":
    unittest.main()
