import unittest

from englishscript import EnglishError, compile_source

GOBLIN = "A goblin has a loot (number) and a purse (money).\n"
NIB = "There is a goblin called Nib whose loot is 0 and whose purse is $1.\n"


def refusal(source):
    try:
        compile_source(source)
    except EnglishError as error:
        return error
    raise AssertionError("it compiled")


class MessagesAboutThings(unittest.TestCase):
    def test_a_missing_value_offers_a_starting_value(self):
        for given, missing, start in (('whose purse is $1', "loot", "0"), ("whose loot is 1", "purse", "$0")):
            said = refusal(f"{GOBLIN}There is a goblin called Nib {given}.\n")
            self.assertIn(f'"A goblin starts with a {missing} of {start}."', said.hint)
            compile_source(f"{GOBLIN}A goblin starts with a {missing} of {start}.\nThere is a goblin called Nib {given}.\n")

    def test_a_name_taken_by_a_thing_says_where(self):
        said = refusal(f"{GOBLIN}{NIB}{NIB}")
        self.assertEqual(said.message, "Nib is already a goblin, made on line 2. Give this one another name.")

    def test_a_fact_about_a_property_shows_set(self):
        said = refusal(f"{GOBLIN}{NIB}Nib's loot is 3.\n")
        self.assertIn("Set Nib's loot to 3.", said.hint)
        compile_source(f"{GOBLIN}{NIB}Set Nib's loot to 3.\n")


if __name__ == "__main__":
    unittest.main()
