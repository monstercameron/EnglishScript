import json
import tempfile
import unittest
from pathlib import Path

from englishscript.describe import describe_program

TREASURY = ("This chapter shares only dragon, Smaug and raid.\n"
            "A dragon has a hoard (number).\n"
            "There is a dragon called Smaug whose hoard is 20.\n"
            "Let the tally be 0.\n"
            "To raid a dragon by some coins (number):\n"
            "  Subtract the coins from the dragon's hoard.\n"
            "  Count the coins.\n"
            "To count some coins (number):\n"
            "  Add the coins to the tally.\n")

HEIST = ("Use structured English.\n"
         "Use the treasury chapter.\n"
         "A goblin has a loot (number) and an owner (person, if any).\n"
         "A person has a label (text).\n"
         "A person owns a goblin when the person is the goblin's owner.\n"
         "A goblin is rich when its loot is more than 5.\n"
         "The share of a goblin is its loot / 2.\n"
         "There is a person called Alice whose label is \"A\".\n"
         "There is a goblin called Nib whose loot is 0 and whose owner is Alice.\n"
         "To pinch some coins (number) for a goblin:\n"
         "  Raid Smaug by the coins.\n"
         "  Add the coins to the goblin's loot.\n"
         "Pinch 3 for Nib.\n")


class WordsOfAProgram(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        (self.folder / "treasury.english").write_text(TREASURY, encoding="utf-8")

    def described(self, fmt, **options):
        return describe_program(HEIST, folder=str(self.folder), name="heist.english", fmt=fmt, **options)

    def test_every_word_says_where_it_is_and_what_a_verb_changes(self):
        said = self.described("markdown")
        for line in ("- `Smaug`: a dragon (treasury.english, line 3)",
                     "- `count`: a verb, written `Count <some coins>.` (treasury.english, line 8; "
                     "only that chapter can use it). Changes: the tally.",
                     "- `rich`: an adjective of a goblin (heist.english, line 6)",
                     "- `share`: a worked-out property of a goblin, number (heist.english, line 7)",
                     "- `pinch`: a verb, written `Pinch <some coins> for <a goblin>.` (heist.english, line 10). "
                     "Changes: Smaug's hoard, the goblin's loot, the tally.",
                     "- `A person owns a goblin`: a relationship (heist.english, line 5)"):
            with self.subTest(line):
                self.assertIn(line, said)
        self.assertNotIn("explanation", said)

    def test_reactions_say_what_they_change_and_set_off(self):
        source = ("A dragon is a kind of thing.\nA dragon can be awake.\nA dragon can be fed.\nLet the scares be 0.\n"
                  "To poke a dragon:\n  Now the dragon is awake.\n"
                  "Whenever a dragon becomes awake:\n  Now the dragon is fed.\n"
                  "Whenever a dragon becomes fed:\n  Add 1 to the scares.\n"
                  "Whenever a dragon becomes not awake:\n  Say \"hush\".\n")
        said = describe_program(source, name="den.english", fmt="markdown")
        for line in ("Changes: the dragon's awake. Can set off: `Whenever a dragon becomes awake`, "
                     "`Whenever a dragon becomes fed`.\n",
                     "- `Whenever a dragon becomes fed`: a reaction (den.english, line 9). Changes: the scares.\n",
                     "- `Whenever a dragon becomes not awake`: a reaction (den.english, line 11). "
                     "Changes nothing that is kept."):
            with self.subTest(line):
                self.assertIn(line, said)
        words = {word["name"]: word for word in json.loads(
            describe_program(source, name="den.english", fmt="json"))["words"]}
        self.assertEqual(words["Whenever a dragon becomes awake"]["sets_off"], ["Whenever a dragon becomes fed"])

    def test_the_words_are_data_too(self):
        words = {(word["what"], word["name"]): word for word in json.loads(self.described("json"))["words"]}
        self.assertEqual(words["verb", "raid"]["changes"], ["the dragon's hoard", "the tally"])
        self.assertEqual((words["variable", "tally"]["shared"], words["verb", "raid"]["shared"]), (False, True))
        self.assertNotIn(("role", "coins"), words)


if __name__ == "__main__":
    unittest.main()
