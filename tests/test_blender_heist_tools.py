import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from englishscript import rename
from englishscript.__main__ import main
from englishscript._completion import complete

LAIR = ("A dragon has a hoard (number) and a temper (number).\n"
        "A dragon is awake when its temper is at least 3.\n"
        "A dragon's hoard is never less than 0.\n"
        "A goblin has a loot (number).\n"
        "There is a dragon called Smaug whose hoard is 20 and whose temper is 0.\n"
        "There is a goblin called Nib whose loot is 0.\n"
        "\n"
        "To pinch some coins (number) for a goblin:\n"
        "  Subtract the coins from Smaug's hoard.\n"
        "  Add the coins to the goblin's loot.\n")

TREASURY = ("This chapter shares only dragon, Smaug and raid.\n"
            "A dragon has a hoard (number).\n"
            "There is a dragon called Smaug whose hoard is 20.\n"
            "Let the tally be 0.\n"
            "To raid a dragon by some coins (number):\n"
            "  Subtract the coins from the dragon's hoard.\n"
            "  Add the coins to the tally.\n")


class Folder(unittest.TestCase):

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def write(self, name, text):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return str(path)

    def command(self, *args, typed=""):
        out, problems = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(problems), \
                mock.patch("sys.stdin", io.StringIO(typed)):
            try:
                status = main(list(args))
            except SystemExit as ended:
                status = ended.code
        return status, out.getvalue() + problems.getvalue()


class ToolsOnTheHeist(Folder):

    def test_a_pinch_is_explained_phrase_by_phrase(self):
        path = self.write("lair.english", LAIR + "Pinch 3 for Nib.\n")
        status, said = self.command(path, "--read-at", "11")
        self.assertEqual(status, 0, said)
        self.assertIn("calls “To pinch some coins (number) for a goblin”", said)
        self.assertIn("supplies goblin", said)

    def test_the_hoard_says_who_checks_and_changes_it(self):
        path = self.write("lair.english", LAIR + "Pinch 3 for Nib.\n")
        status, said = self.command(path, "--context", "a dragon's hoard")
        self.assertEqual(status, 0, said)
        self.assertIn("is checked by A dragon's hoard is never less than 0", said)
        self.assertIn("pinch", said)

    def test_what_may_follow_a_goblins_possessive(self):
        found = complete(LAIR + "Say Nib's \n", 11)
        self.assertEqual({entry["text"] for entry in found["suggestions"]}, {"name", "loot"})

    def test_a_dragon_among_two_is_not_guessed(self):
        path = self.write("two.english", "A dragon has a hoard (number).\n"
                          "There is a dragon called Smaug whose hoard is 20.\n"
                          "There is a dragon called Glaurung whose hoard is 5.\n"
                          "Say the dragon's hoard.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn('Which dragon? Nothing here says which one "the dragon" is.', said)

    def test_a_misspelt_hoard_comes_with_its_correction_as_data(self):
        path = self.write("typo.english", LAIR.replace("from Smaug's hoard", "from Smaug's horde"))
        status, said = self.command(path, "--lint", "--json")
        self.assertEqual(status, 1, said)
        problem = next(found for found in json.loads(said) if found["kind"] == "error")
        self.assertEqual(problem["category"], "spelling")
        self.assertEqual(problem["fix"]["text"].strip(), "Subtract the coins from Smaug's hoard.")

    def test_the_debugger_keeps_imagined_and_put_back_coins_apart(self):
        path = self.write("imagined.english", LAIR + "Suppose:\n  Pinch 3 for Nib.\n")
        status, said = self.command("debug", path, typed="Stop when Nib's loot changes.\nContinue.\n"
                                    "Continue.\nContinue.\nShow what changed.\nQuit.\n")
        self.assertEqual(status, 0, said)
        self.assertIn("(only imagined)", said)
        self.assertIn("(put back)", said)


class RenamingOnTheHeist(Folder):

    def test_renaming_loot_reaches_every_use(self):
        source = LAIR + 'Say "{Nib\'s loot} and {the total loot of goblins}".\n'
        renamed = rename.rename(source, "loot", "swag")
        self.assertNotIn("loot", renamed)
        self.assertIn("the total swag of goblins", renamed)


class ScaleOfTheHeist(Folder):

    def test_a_private_tally_does_not_clash_and_cannot_be_said(self):
        self.write("treasury.english", TREASURY)
        path = self.write("main.english", "Use the treasury chapter.\nLet the tally be 7.\n"
                          "Raid Smaug by 3.\nSay the tally.\nSay Smaug's hoard.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "7\n17\n"))

    def test_two_shared_raids_are_refused_and_aliases_keep_both(self):
        self.write("treasury.english", TREASURY)
        self.write("caves.english", "This chapter shares only raid.\nA cave has a depth (number).\n"
                   'To raid a cave:\n  Say "cave".\n')
        path = self.write("clash.english", "Use the treasury and caves chapters.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn('"raid" is also shared by the treasury chapter', said)
        path = self.write("alias.english", "Use the treasury chapter as Gold.\n"
                          "Use the caves chapter as Rock.\n"
                          "In Gold, raid Gold's Smaug by 3.\nSay Gold's Smaug's hoard.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "17\n"))

    def test_chapters_in_a_circle_are_refused_by_name(self):
        self.write("goblins.english", "Use the dragons chapter.\n")
        path = self.write("dragons.english", "Use the goblins chapter.\n")
        status, said = self.command(path, "--check")
        self.assertNotEqual(status, 0)
        self.assertIn("use each other in a circle", said)

    def test_a_worked_out_property_shortens_a_possessive_chain(self):
        path = self.write("chain.english", "A dragon has a hoard (number).\n"
                          "A lair has a dragon (dragon).\n"
                          "The wealth of a lair is its dragon's hoard.\n"
                          "There is a dragon called Smaug whose hoard is 20.\n"
                          "There is a lair called Den whose dragon is Smaug.\n"
                          "Say Den's wealth.\n")
        status, said = self.command(path)
        self.assertEqual((status, said), (0, "20\n"))


if __name__ == "__main__":
    unittest.main()
